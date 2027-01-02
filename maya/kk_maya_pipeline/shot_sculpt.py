"""One-click close-up shot sculpt (corrective BlendShape after skinCluster) for KK_Maya_Pipeline.

Animator-friendly two-step workflow:
1. `begin_shot_sculpt(mesh_tr=None, soft_radius=3.5)` — ensures `{mesh}_ShotSculpt_BS` after `skinCluster`,
   snapshots the current object-space deformed vertices, switches to vertex mode with Soft Select ON.
2. Drag vertices freely like clay in the viewport.
3. `finish_shot_sculpt(fade_in=6, fade_out=6)` — bakes exact per-vertex deltas straight into a new
   BlendShape target, clears mesh `pnts` tweaks to zero, keys smooth `0 -> 1 -> 0` clamped tangents,
   turns Soft Select OFF, and restores object selection mode.

Leaf module: imports only stdlib and Maya APIs (zero circular imports).
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

import maya.api.OpenMaya as om2
import maya.cmds as cmds

_ACTIVE_SESSION: Optional[Dict[str, Any]] = None
_BS_SUFFIX = "_ShotSculpt_BS"


def _safe_name(raw: str) -> str:
    cleaned = "".join(c if (c.isalnum() or c == "_") else "_" for c in str(raw or ""))
    return cleaned.strip("_") or "Mesh"


def _resolve_mesh_pair(mesh_tr: Optional[str] = None) -> Tuple[str, str]:
    """Return `(transform_fullpath, visible_mesh_shape_fullpath)` from explicit arg or selection."""
    cand = mesh_tr
    if not cand:
        sel = cmds.ls(sl=True, objectsOnly=True, long=True) or []
        if not sel:
            raise ValueError("请先选中一个需要修型的模型网格（身体、脸部或服装）。")
        cand = sel[0]
    if "." in cand:
        cand = cand.split(".", 1)[0]
    hits = cmds.ls(cand, long=True) or []
    if not hits:
        raise ValueError(f"找不到网格对象: {cand}")
    node = hits[0]
    if cmds.nodeType(node) == "mesh":
        pars = cmds.listRelatives(node, parent=True, fullPath=True) or []
        if not pars:
            raise ValueError(f"网格形状无父变换节点: {node}")
        tr = pars[0]
        if cmds.getAttr(f"{node}.intermediateObject"):
            shps = [
                s for s in (cmds.listRelatives(tr, shapes=True, type="mesh", fullPath=True) or [])
                if not cmds.getAttr(f"{s}.intermediateObject")
            ]
            if not shps:
                raise ValueError(f"对象不包含可见多边形网格形状: {tr}")
            shp = shps[0]
        else:
            shp = node
    else:
        tr = node
        shps = [
            s for s in (cmds.listRelatives(tr, shapes=True, type="mesh", fullPath=True) or [])
            if not cmds.getAttr(f"{s}.intermediateObject")
        ]
        if not shps:
            raise ValueError(f"对象不包含可见多边形网格形状: {tr}")
        shp = shps[0]
    return tr, shp


def _find_shot_sculpt_bs(shp: str) -> Optional[str]:
    for node in cmds.listHistory(shp, pruneDagObjects=True) or []:
        if cmds.nodeType(node) == "blendShape" and node.endswith(_BS_SUFFIX):
            return node
    return None


def _ensure_shot_sculpt_bs(tr: str, shp: str) -> str:
    """Reuse or create `{short}_ShotSculpt_BS` strictly AFTER `skinCluster` (frontOfChain=False)."""
    existing = _find_shot_sculpt_bs(shp)
    if existing:
        return existing
    short = _safe_name(tr.split("|")[-1])
    bs_name = f"{short}{_BS_SUFFIX}"
    # Avoid colliding with another mesh's BS node of identical short name
    if cmds.objExists(bs_name):
        idx = 1
        while cmds.objExists(f"{short}_{idx}{_BS_SUFFIX}"):
            idx += 1
        bs_name = f"{short}_{idx}{_BS_SUFFIX}"
    # `after=True` guarantees evaluation AFTER skinCluster and earlier deformers
    bs = cmds.blendShape(shp, name=bs_name, after=True)[0]
    return bs


def _alias_map(bs_node: str) -> Dict[str, int]:
    """Return `{alias_name: weight_index}` for a blendShape node."""
    out: Dict[str, int] = {}
    aliases = cmds.aliasAttr(bs_node, q=True) or []
    for i in range(0, len(aliases), 2):
        name, plug = aliases[i], aliases[i + 1]
        if "[" in plug and "]" in plug:
            try:
                out[str(name)] = int(plug.split("[")[-1].split("]")[0])
            except Exception:
                continue
    return out


def _next_target_index(bs_node: str) -> int:
    used = set(_alias_map(bs_node).values())
    w_indices = cmds.getAttr(f"{bs_node}.weight", multiIndices=True) or []
    used.update(int(i) for i in w_indices)
    idx = 0
    while idx in used:
        idx += 1
    return idx


def _unique_target_name(bs_node: str, frame: float) -> str:
    base = f"Shot_f{int(round(frame))}"
    existing = set(_alias_map(bs_node).keys())
    if base not in existing:
        return base
    k = 1
    while f"{base}_{k}" in existing:
        k += 1
    return f"{base}_{k}"


def _read_mesh_points_obj(shp: str) -> List[Tuple[float, float, float]]:
    sel = om2.MSelectionList()
    sel.add(shp)
    mpts = om2.MFnMesh(sel.getDagPath(0)).getPoints(om2.MSpace.kObject)
    return [(float(p.x), float(p.y), float(p.z)) for p in mpts]


def _read_pnts_tweaks(shp: str) -> Dict[int, Tuple[float, float, float]]:
    tweaks: Dict[int, Tuple[float, float, float]] = {}
    for mi in cmds.getAttr(f"{shp}.pnts", multiIndices=True) or []:
        val = cmds.getAttr(f"{shp}.pnts[{mi}]")[0]
        if abs(val[0]) > 1e-7 or abs(val[1]) > 1e-7 or abs(val[2]) > 1e-7:
            tweaks[int(mi)] = (float(val[0]), float(val[1]), float(val[2]))
    return tweaks


def _clear_pnts_tweaks(shp: str, indices: List[int]) -> None:
    for vi in indices:
        try:
            cmds.setAttr(f"{shp}.pnts[{vi}]", 0.0, 0.0, 0.0, type="double3")
        except Exception:
            pass


def _collect_lock_plugs(tr: str, shp: str) -> List[Dict[str, Any]]:
    """Capture locked displayLayer / Moxing_Suoding plugs affecting `tr`/`shp` before temp unlock."""
    parts = tr.split("|")
    ancestors = {"|".join(parts[:i]) for i in range(2, len(parts) + 1)}
    ancestors.add(shp)
    seen: set[str] = set()
    saved: List[Dict[str, Any]] = []

    def _capture(plug: str) -> None:
        if not plug or "." not in plug or not cmds.objExists(plug):
            return
        node_p, attr_p = plug.split(".", 1)
        hits = cmds.ls(node_p, long=True) or []
        if hits:
            plug = f"{hits[0]}.{attr_p}"
        if plug in seen:
            return
        try:
            if cmds.getAttr(plug, lock=True):
                return
            val = int(cmds.getAttr(plug))
        except Exception:
            return
        if val != 0:
            seen.add(plug)
            saved.append({"plug": plug, "value": val})

    for lyr in cmds.ls(type="displayLayer") or []:
        if lyr == "defaultLayer":
            continue
        try:
            members = set(cmds.editDisplayLayerMembers(lyr, q=True, fullNames=True) or [])
        except Exception:
            continue
        if not (members & ancestors):
            continue
        dt_plug = f"{lyr}.displayType"
        if not cmds.objExists(dt_plug):
            continue
        src = cmds.listConnections(dt_plug, s=True, d=False, plugs=True) or []
        if src:
            if not (cmds.listConnections(src[0], s=True, d=False) or []):
                _capture(src[0])
        else:
            _capture(dt_plug)

    for seg in parts:
        if seg.endswith("_ROOT"):
            pref = seg[:-5]
            for master in cmds.ls(f"{pref}_Touding_Zongkong", type="transform", long=True) or []:
                if cmds.attributeQuery("Moxing_Suoding", node=master, exists=True):
                    mp = f"{master}.Moxing_Suoding"
                    if not (cmds.listConnections(mp, s=True, d=False) or []):
                        _capture(mp)
            break
    return saved


def _unlock_plugs(saved: List[Dict[str, Any]]) -> List[str]:
    unlocked: List[str] = []
    for item in saved:
        try:
            cmds.setAttr(item["plug"], 0)
            unlocked.append(item["plug"])
        except Exception:
            pass
    return unlocked


def _restore_locks(saved: Optional[List[Dict[str, Any]]]) -> List[str]:
    restored: List[str] = []
    for item in saved or []:
        plug = item.get("plug", "")
        if plug and cmds.objExists(plug):
            try:
                if not cmds.getAttr(plug, lock=True):
                    cmds.setAttr(plug, int(item["value"]))
                    restored.append(plug)
            except Exception:
                pass
    return restored


def begin_shot_sculpt(mesh_tr: Optional[str] = None, soft_radius: float = 3.5) -> Dict[str, Any]:
    """Start a close-up corrective sculpt session on `mesh_tr` (or active selection).

    Temporarily unlocks any Reference/Template displayLayer (or `Moxing_Suoding`) covering the mesh,
    mounts or reuses `{mesh}_ShotSculpt_BS` after `skinCluster`, snapshots current vertex positions,
    enters vertex selection mode, and activates Maya Soft Select with `soft_radius`.
    """
    global _ACTIVE_SESSION
    if _ACTIVE_SESSION:
        _restore_locks(_ACTIVE_SESSION.get("saved_locks"))
        _ACTIVE_SESSION = None

    tr, shp = _resolve_mesh_pair(mesh_tr)
    saved_locks = _collect_lock_plugs(tr, shp)
    unlocked_layers = _unlock_plugs(saved_locks)

    try:
        bs_node = _ensure_shot_sculpt_bs(tr, shp)
        # Re-resolve live visible shape after blendShape insertion: on a mesh's very first deformer,
        # Maya converts the original shape into an intermediateObject and spawns a new visible output shape.
        tr, shp = _resolve_mesh_pair(tr)
        frame = float(cmds.currentTime(q=True))
        tgt_idx = _next_target_index(bs_node)
        tgt_name = _unique_target_name(bs_node, frame)
        base_pts = _read_mesh_points_obj(shp)
        base_tweaks = _read_pnts_tweaks(shp)
    except Exception:
        _restore_locks(saved_locks)
        raise

    _ACTIVE_SESSION = {
        "mesh_tr": tr,
        "mesh_shape": shp,
        "bs_node": bs_node,
        "frame": frame,
        "target_index": tgt_idx,
        "target_name": tgt_name,
        "base_pts": base_pts,
        "base_tweaks": base_tweaks,
        "soft_radius": max(0.05, float(soft_radius)),
        "saved_locks": saved_locks,
    }

    try:
        cmds.select(tr, replace=True)
        cmds.selectMode(component=True)
        cmds.selectType(vertex=True)
        cmds.softSelect(
            edit=True,
            softSelectEnabled=True,
            softSelectDistance=max(0.05, float(soft_radius)),
            softSelectFalloff=2,
        )
    except Exception:
        pass

    return {
        "ok": True,
        "mesh_tr": tr,
        "mesh_shape": shp,
        "bs_node": bs_node,
        "frame": frame,
        "target_index": tgt_idx,
        "target_name": tgt_name,
        "soft_radius": max(0.05, float(soft_radius)),
        "unlocked_layers": unlocked_layers,
    }


def _restore_object_mode(mesh_tr: Optional[str] = None) -> None:
    try:
        cmds.softSelect(edit=True, softSelectEnabled=False)
    except Exception:
        pass
    try:
        cmds.selectMode(object=True)
        if mesh_tr and cmds.objExists(mesh_tr):
            cmds.select(mesh_tr, replace=True)
    except Exception:
        pass


def finish_shot_sculpt(fade_in: int = 6, fade_out: int = 6) -> Dict[str, Any]:
    """Bake active sculpt vertex deltas into `ShotSculpt_BS`, key `0 -> 1 -> 0`, and restore layer locks."""
    global _ACTIVE_SESSION
    sess = _ACTIVE_SESSION
    if not sess:
        raise RuntimeError("当前没有进行中的修型会话，请先调用 begin_shot_sculpt()。")

    tr = sess["mesh_tr"]
    shp = sess["mesh_shape"]
    bs_node = sess["bs_node"]
    frame = float(sess["frame"])
    tgt_idx = int(sess["target_index"])
    tgt_name = str(sess["target_name"])
    base_pts: List[Tuple[float, float, float]] = sess["base_pts"]
    base_tweaks: Dict[int, Tuple[float, float, float]] = sess["base_tweaks"]
    saved_locks: List[Dict[str, Any]] = sess.get("saved_locks") or []
    restored_layers: List[str] = []

    cmds.undoInfo(openChunk=True, chunkName="KK_FinishShotSculpt")
    try:
        if cmds.objExists(tr) and (not cmds.objExists(shp) or cmds.getAttr(f"{shp}.intermediateObject")):
            tr, shp = _resolve_mesh_pair(tr)
        if not cmds.objExists(shp) or not cmds.objExists(bs_node):
            raise RuntimeError("修型目标网格或 BlendShape 节点已不存在，会话已重置。")

        # Re-evaluate at the sculpt frame before sampling if the user scrubbed away
        cur_frame = float(cmds.currentTime(q=True))
        if abs(cur_frame - frame) > 1e-4:
            cmds.currentTime(frame)

        new_pts = _read_mesh_points_obj(shp)
        if len(new_pts) != len(base_pts):
            raise RuntimeError("网格顶点数发生变化，无法烘焙单帧修型。")

        deltas: List[Tuple[float, float, float, float]] = []
        comps: List[str] = []
        moved_ids: List[int] = []
        max_disp = 0.0
        for i, (p0, p1) in enumerate(zip(base_pts, new_pts)):
            dx = p1[0] - p0[0]
            dy = p1[1] - p0[1]
            dz = p1[2] - p0[2]
            d2 = dx * dx + dy * dy + dz * dz
            if d2 > 1e-8:
                deltas.append((dx, dy, dz, 1.0))
                comps.append(f"vtx[{i}]")
                moved_ids.append(i)
                d = d2 ** 0.5
                if d > max_disp:
                    max_disp = d

        # Restore pnts tweaks to their pre-sculpt state (zeroing newly added vertex tweaks)
        cur_tweaks = _read_pnts_tweaks(shp)
        for vi in set(cur_tweaks.keys()) | set(moved_ids):
            old_t = base_tweaks.get(vi)
            if old_t is None:
                _clear_pnts_tweaks(shp, [vi])
            else:
                try:
                    cmds.setAttr(f"{shp}.pnts[{vi}]", old_t[0], old_t[1], old_t[2], type="double3")
                except Exception:
                    pass

        if not deltas:
            restored_layers = _restore_locks(saved_locks)
            saved_locks.clear()
            return {
                "ok": True,
                "mesh_tr": tr,
                "bs_node": bs_node,
                "target_name": "",
                "moved_verts": 0,
                "max_displacement": 0.0,
                "keyframes": [],
                "restored_layers": restored_layers,
            }

        # Write delta straight into ShotSculpt_BS target item 6000 (weight=1.0)
        item_plug = f"{bs_node}.inputTarget[0].inputTargetGroup[{tgt_idx}].inputTargetItem[6000]"
        cmds.setAttr(f"{item_plug}.inputPointsTarget", len(deltas), *deltas, type="pointArray")
        cmds.setAttr(f"{item_plug}.inputComponentsTarget", len(comps), *comps, type="componentList")
        cmds.setAttr(f"{bs_node}.weight[{tgt_idx}]", 0.0)
        cmds.aliasAttr(tgt_name, f"{bs_node}.weight[{tgt_idx}]")

        # Key smooth clamped 0 -> 1 -> 0 envelope
        w_plug = f"{bs_node}.{tgt_name}"
        fi = max(0, int(fade_in))
        fo = max(0, int(fade_out))
        key_pairs: List[Tuple[float, float]] = []
        if fi > 0:
            key_pairs.append((frame - fi, 0.0))
        key_pairs.append((frame, 1.0))
        if fo > 0:
            key_pairs.append((frame + fo, 0.0))

        for kf, val in key_pairs:
            cmds.setKeyframe(w_plug, time=kf, value=val, inTangentType="flat", outTangentType="flat")

        cmds.currentTime(frame)
        restored_layers = _restore_locks(saved_locks)
        saved_locks.clear()
        return {
            "ok": True,
            "mesh_tr": tr,
            "bs_node": bs_node,
            "target_name": tgt_name,
            "target_index": tgt_idx,
            "moved_verts": len(deltas),
            "max_displacement": round(max_disp, 4),
            "keyframes": [kf for kf, _ in key_pairs],
            "restored_layers": restored_layers,
        }
    finally:
        _ACTIVE_SESSION = None
        if saved_locks:
            _restore_locks(saved_locks)
        _restore_object_mode(tr)
        cmds.undoInfo(closeChunk=True)


def list_shot_sculpt_keys(mesh_tr: Optional[str] = None) -> List[Dict[str, Any]]:
    """List all corrective ShotSculpt targets & keyframes on `mesh_tr` (or all in scene if None)."""
    bs_nodes: List[str] = []
    if mesh_tr:
        _, shp = _resolve_mesh_pair(mesh_tr)
        bs = _find_shot_sculpt_bs(shp)
        if bs:
            bs_nodes.append(bs)
    else:
        for node in cmds.ls(type="blendShape") or []:
            if node.endswith(_BS_SUFFIX):
                bs_nodes.append(node)

    results: List[Dict[str, Any]] = []
    for bs in bs_nodes:
        amap = _alias_map(bs)
        for name, idx in sorted(amap.items(), key=lambda kv: kv[1]):
            plug = f"{bs}.{name}"
            val = float(cmds.getAttr(plug)) if cmds.objExists(plug) else 0.0
            kfs = cmds.keyframe(plug, q=True, timeChange=True) or []
            results.append({
                "bs_node": bs,
                "target_name": name,
                "index": idx,
                "weight": round(val, 4),
                "keyframes": [float(t) for t in kfs],
            })
    return results


def delete_shot_sculpt_target(bs_node: str, target_name: str) -> bool:
    """Delete a single ShotSculpt target, its alias, and its animation curve; remove BS if empty."""
    if not bs_node or not cmds.objExists(bs_node) or cmds.nodeType(bs_node) != "blendShape":
        return False
    amap = _alias_map(bs_node)
    if target_name not in amap:
        return False
    idx = amap[target_name]
    plug = f"{bs_node}.{target_name}"

    for anim_c in cmds.listConnections(plug, s=True, d=False, type="animCurve") or []:
        try:
            cmds.delete(anim_c)
        except Exception:
            pass
    try:
        cmds.removeMultiInstance(f"{bs_node}.inputTarget[0].inputTargetGroup[{idx}]", b=True)
    except Exception:
        pass
    try:
        cmds.aliasAttr(plug, rm=True)
    except Exception:
        pass
    try:
        cmds.removeMultiInstance(f"{bs_node}.weight[{idx}]", b=True)
    except Exception:
        pass

    # Drop empty ShotSculpt_BS node cleanly so mesh history has zero leftovers
    if not _alias_map(bs_node):
        try:
            cmds.delete(bs_node)
        except Exception:
            pass
    return True
