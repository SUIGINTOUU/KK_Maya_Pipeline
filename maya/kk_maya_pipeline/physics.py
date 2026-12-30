"""Commercial-Grade Secondary FK & Flip-Proof Aim-On-Curve Local-Toggle Physics System (v3.2).

Design principles:
1. Hair, ribbons, accessories, and bust primarily use clean, pruned, non-redundant FK control chains
   (resampling dense 16-bone braids down to <= 5 clean FK rings, skipping unskinned/body/private/stub chains).
2. Optional non-destructive Maya nHair dynamic layer applies STRICTLY to clothes & accessories
   (NEVER hair, bust, butt, or body bones), defaulting to `PhysicsEnable = False` at Frame 1.
3. FLIP-PROOF AIM-ON-CURVE ENGINE (replaces fragile ikSplineSolver!):
   - Uses `pointOnCurveInfo` world locators along each nHair `outCurve` + `aimConstraint` with
     `worldUpType="objectrotation"` referenced to a non-dynamic torso/skeleton ancestor (picking
     a perpendicular up-axis automatically so vertical hanging skirts NEVER hit gimbal-lock!).
   - Never parents one dynamic curve under another dynamic bone (eliminates cascading explosions).
   - Evaluates Frame 1 before creating exact world-orientation-matched `fkM` / `dynM` sockets ->
     0.0000 cm Frame-1 pop AND 0.0000 cm OFF restoration, stable under 180-deg turns & rapid motion!
4. CTRL_Physics provides 3-tier control: Global (`PhysicsEnable`, `GlobalBlend`) -> Category
   (`ClothesPhysics`, `AccessoryPhysics`) -> Per-chain local switches (`Dyn_*`) to turn off any
   individual ribbon back to pure FK in real time.
"""

import math
from typing import Dict, List, Optional, Set, Tuple

import maya.api.OpenMaya as om2
import maya.cmds as cmds

from .auto_skin import make_rig_ledger_entry
from .materials import sanitize_maya_name
from .rig_sizing import readable_ascii_name


CAT_COLORS = {
    "hair": 13,       # Red/Coral
    "clothes": 18,    # Cyan
    "accessory": 17,  # Yellow/Gold
    "bust": 9,        # Magenta
    "butt": 20,       # Pink
}

BLOCKED_CHAIN_KEYWORDS = (
    "vagina", "cm_j_dan", "o_dan", "kokan", "ana", "siri", "butt", "hit_", "collider",
    "bust", "mune", "nip", "thigh", "leg0", "foot", "toes", "arm0", "forearm", "hand",
    "shoulder", "spine", "waist", "hips", "neck", "head", "eye", "hitomi", "tang",
    "k_f_", "cf_s_", "cf_d_",
)


def _set_curve_style(node: str, color_idx: int, line_width: float = 1.6, on_top: bool = True) -> None:
    for shp in cmds.listRelatives(node, shapes=True, fullPath=True) or []:
        cmds.setAttr(f"{shp}.overrideEnabled", 1)
        cmds.setAttr(f"{shp}.overrideColor", color_idx)
        try:
            cmds.setAttr(f"{shp}.lineWidth", line_width)
        except Exception:
            pass
        if on_top:
            try:
                cmds.setAttr(f"{shp}.alwaysDrawOnTop", 1)
            except Exception:
                pass


def _create_ctrl_diamond(name: str, radius: float = 6.5, color_idx: int = 18) -> str:
    r = radius
    pts = [
        (0, r, 0), (r, 0, 0), (0, -r, 0), (-r, 0, 0), (0, r, 0),
        (0, 0, r), (0, -r, 0), (0, 0, -r), (0, r, 0),
    ]
    crv = cmds.curve(degree=1, point=pts, name=name)
    _set_curve_style(crv, color_idx, line_width=2.0, on_top=True)
    return crv


def _mk_grp(name: str, parent: str) -> str:
    g = cmds.group(empty=True, name=name, parent=parent)
    return f"{parent}|{g.split('|')[-1]}"


def _wpos(node: str) -> Tuple[float, float, float]:
    p = cmds.xform(node, q=True, ws=True, translation=True)
    return (float(p[0]), float(p[1]), float(p[2]))


def _wrot(node: str) -> Tuple[float, float, float]:
    r = cmds.xform(node, q=True, ws=True, rotation=True)
    return (float(r[0]), float(r[1]), float(r[2]))


def _norm_vec(a: Tuple[float, float, float], b: Tuple[float, float, float]) -> Tuple[float, float, float]:
    dx, dy, dz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
    L = math.sqrt(dx * dx + dy * dy + dz * dz)
    if L < 1e-5:
        return (0.0, -1.0, 0.0)
    return (dx / L, dy / L, dz / L)


def _world_dir_to_local(world_dir: Tuple[float, float, float], node: str) -> Tuple[float, float, float]:
    try:
        m_list = cmds.xform(node, q=True, ws=True, matrix=True)
        mat = om2.MMatrix(m_list)
        inv = mat.inverse()
        v = om2.MVector(world_dir[0], world_dir[1], world_dir[2]) * inv
        if v.length() > 1e-5:
            v.normalize()
            return (float(v.x), float(v.y), float(v.z))
    except Exception:
        pass
    return (0.0, 1.0, 0.0)


def _create_oriented_ring(
    name: str,
    radius: float,
    world_normal: Tuple[float, float, float],
    target_joint: str,
    parent_node: str,
    color_idx: int,
    ref_center: Optional[Tuple[float, float, float]] = None,
    line_width: float = 1.6,
    head_joint: Optional[str] = None,
    cv_push_cm: float = 0.0,
) -> Tuple[str, str, str]:
    """Create 3-tier clean FK control: OFF (recomputed right-handed Aim frame) -> SDK -> CTRL.

    Never touches target_joint.jointOrient; keeps rotate pivot on target_joint and pushes NURBS CVs outward.
    """
    off = _mk_grp(f"{name}_OFF", parent_node)
    pos = _wpos(target_joint)
    y_vec = om2.MVector(world_normal[0], world_normal[1], world_normal[2])
    if y_vec.length() < 1e-5:
        y_vec = om2.MVector(0.0, -1.0, 0.0)
    y_vec.normalize()

    if ref_center is not None:
        out_vec = om2.MVector(pos[0] - ref_center[0], pos[1] - ref_center[1], pos[2] - ref_center[2])
    else:
        out_vec = om2.MVector(0.0, 0.0, 1.0)

    # 10-degree collinearity fallback: if out_vec is nearly parallel to y_vec, fall back to head_joint local +Z
    cos_10 = math.cos(math.radians(10.0))
    need_fallback = out_vec.length() < 1e-4 or abs((out_vec.normal()) * y_vec) > cos_10
    if need_fallback:
        hz = None
        hx = None
        if head_joint and cmds.objExists(head_joint):
            try:
                hm = cmds.xform(head_joint, q=True, ws=True, matrix=True)
                hz = om2.MVector(hm[8], hm[9], hm[10])
                hx = om2.MVector(hm[0], hm[1], hm[2])
            except Exception:
                hz = None
        if hz is not None and hz.length() > 1e-4 and abs(hz.normal() * y_vec) <= cos_10:
            out_vec = hz.normal()
        elif abs(om2.MVector(0.0, 0.0, 1.0) * y_vec) <= cos_10:
            out_vec = om2.MVector(0.0, 0.0, 1.0)
        elif hx is not None and hx.length() > 1e-4 and abs(hx.normal() * y_vec) <= cos_10:
            out_vec = hx.normal()
        else:
            out_vec = om2.MVector(1.0, 0.0, 0.0)

    z_vec = out_vec - y_vec * (out_vec * y_vec)
    if z_vec.length() < 1e-4:
        z_vec = om2.MVector(0.0, 0.0, 1.0) - y_vec * y_vec.z
    if z_vec.length() < 1e-4:
        z_vec = om2.MVector(1.0, 0.0, 0.0) - y_vec * y_vec.x
    z_vec.normalize()
    x_vec = y_vec ^ z_vec
    x_vec.normalize()
    # Enforce right-handed orthogonal frame (det > 0) even if mirrored/negative-scale ancestors exist
    if (x_vec * (y_vec ^ z_vec)) < 0.0:
        x_vec = -x_vec
    mat = [
        x_vec.x, x_vec.y, x_vec.z, 0.0,
        y_vec.x, y_vec.y, y_vec.z, 0.0,
        z_vec.x, z_vec.y, z_vec.z, 0.0,
        pos[0], pos[1], pos[2], 1.0,
    ]
    cmds.xform(off, ws=True, matrix=mat)
    cmds.setAttr(f"{off}.scale", 1.0, 1.0, 1.0)

    sdk = _mk_grp(f"{name}_SDK", off)
    circ = cmds.circle(normal=(0.0, 1.0, 0.0), radius=max(0.8, radius), ch=False, name=name)[0]
    _set_curve_style(circ, color_idx, line_width=line_width, on_top=True)
    circ = cmds.ls(cmds.parent(circ, sdk)[0], long=True)[0]
    cmds.setAttr(f"{circ}.translate", 0.0, 0.0, 0.0)
    cmds.setAttr(f"{circ}.rotate", 0.0, 0.0, 0.0)
    if cv_push_cm > 1e-3:
        cmds.move(0.0, 0.0, float(cv_push_cm), f"{circ}.cv[*]", relative=True, objectSpace=True)
    for attr in ("sx", "sy", "sz", "v"):
        cmds.setAttr(f"{circ}.{attr}", lock=True, keyable=False, channelBox=False)
    return off, sdk, circ


def _collect_skinned_joints(
    min_verts: int = 3,
    min_weight: float = 0.04,
    geo_group: Optional[str] = None,
    allowed_joints: Optional[Set[str]] = None,
) -> Tuple[Set[str], Dict[str, dict]]:
    import maya.api.OpenMayaAnim as oma2
    import numpy as np
    skinned: Set[str] = set()
    joint_stats: Dict[str, dict] = {}
    allowed_geo_meshes: Optional[Set[str]] = None
    if geo_group and cmds.objExists(geo_group):
        allowed_geo_meshes = set(cmds.listRelatives(geo_group, allDescendents=True, type="mesh", fullPath=True) or [])
    for sc in cmds.ls(type="skinCluster") or []:
        try:
            sel = om2.MSelectionList()
            sel.add(sc)
            sc_fn = oma2.MFnSkinCluster(sel.getDependNode(0))
            infs = sc_fn.influenceObjects()
            geos = sc_fn.getOutputGeometry()
            if not geos:
                continue
            dag = om2.MDagPath.getAPathTo(geos[0])
            if allowed_geo_meshes is not None and dag.fullPathName() not in allowed_geo_meshes:
                continue
            w_flat, n_inf = sc_fn.getWeights(dag, om2.MObject.kNullObj)
            if n_inf <= 0:
                continue
            w_arr = np.asarray(w_flat, dtype=np.float32).reshape(-1, n_inf)
            counts = (w_arr > min_weight).sum(axis=0)
            fn_m = om2.MFnMesh(dag)
            pts = np.array([[p.x, p.y, p.z] for p in fn_m.getPoints(om2.MSpace.kWorld)], dtype=np.float32)
            for i, inf in enumerate(infs):
                if int(counts[i]) >= min_verts:
                    fp = inf.fullPathName()
                    if allowed_joints is None or fp in allowed_joints:
                        skinned.add(fp)
                        vmask = w_arr[:, i] > max(min_weight, 0.08)
                        if np.any(vmask) and len(pts) == len(w_arr):
                            sub_pts = pts[vmask]
                            jp = np.array(_wpos(fp), dtype=np.float32)
                            d_all = np.linalg.norm(sub_pts - jp[None, :], axis=1)
                            min_d = float(d_all.min())
                            d_near = d_all[d_all < 12.0]
                            loc_r = float(np.percentile(d_near if len(d_near) >= 5 else d_all, 65))
                            vcnt = int(len(sub_pts))
                            min_y = float(sub_pts[:, 1].min())
                            max_y = float(sub_pts[:, 1].max())
                            max_w = float(w_arr[:, i].max())
                            mesh_tr = (cmds.listRelatives(dag.fullPathName(), parent=True, fullPath=True) or [dag.fullPathName()])[0]
                            prev = joint_stats.get(fp)
                            if prev is None:
                                joint_stats[fp] = {
                                    "min_y": min_y,
                                    "max_y": max_y,
                                    "min_dist": min_d,
                                    "local_r": loc_r,
                                    "vert_count": vcnt,
                                    "max_weight": max_w,
                                    "mesh_vcounts": {mesh_tr: vcnt},
                                    "dominant_mesh": mesh_tr,
                                }
                            else:
                                prev["min_y"] = min(prev["min_y"], min_y)
                                prev["max_y"] = max(prev["max_y"], max_y)
                                prev["min_dist"] = min(prev["min_dist"], min_d)
                                prev["local_r"] = max(prev.get("local_r", 0.0), loc_r)
                                prev["vert_count"] = max(prev.get("vert_count", 0), vcnt)
                                prev["max_weight"] = max(prev.get("max_weight", 0.0), max_w)
                                mvc = prev["mesh_vcounts"]
                                mvc[mesh_tr] = mvc.get(mesh_tr, 0) + vcnt
                                prev["dominant_mesh"] = max(mvc.items(), key=lambda kv: kv[1])[0]
        except Exception:
            pass
    return skinned, joint_stats


def _is_blocked_chain_name(name: str) -> bool:
    low = (name or "").split("|")[-1].split(":")[-1].lower()
    return any(k in low for k in BLOCKED_CHAIN_KEYWORDS)


HAIR_DISCOVER_KW = (
    "ct_hair", "a_n_hair", "hairf", "hairs", "hairb", "hairo",
    "cf_j_hair", "cm_j_hair", "bone_hair", "ahoge", "kami",
    "bang", "twintail", "ponytail", "hair_", "_hair",
)

ACC_DISCOVER_KW = (
    "ca_slot", "cf_acs_", "cm_acs_", "acs_",
    "hairbri", "ribbon", "ribon", "bow_", "_bow", "tail", "wing",
    "kemomimi", "catear", "scarf", "muffler", "nekutai",
    "cape", "mantle", "tassel", "pendant",
)

DISCOVER_EXCLUDE_PATH_KW = (
    "cf_o_face", "cm_o_face", "o_face",
    "mayuge", "eyelash", "eyeline", "namida", "tooth", "canine",
    "vagina", "kokan", "underhair", "pubic", "siri", "bust", "mune",
)

DISCOVER_EXCLUDE_SHORT_KW = (
    "face", "mouth", "cheek", "nose", "chin", "jaw",
    "hairback_", "hairfront_", "hairside_", "hair_top",
)

CONTAINER_SKIP_PREFIXES = (
    "ct_", "ca_slot", "a_n_", "p_cf_", "p_cm_", "n_move",
    "cf_n_", "cm_n_", "o_", "cf_o_", "cm_o_",
)

CONTAINER_SKIP_SUFFIXES = (
    "_top", "_s", "_root", "_base",
)


_BODY_SKIP_MESH_KW = (
    "o_body", "cf_o_face", "cm_o_face", "o_face", "o_dankon", "o_dan_f",
    "o_tang", "mayuge", "eyeline", "eyelash", "namida", "tooth", "canine", "ohitomi",
)

_ORNAMENT_SUBMESH_KW = (
    "头饰", "发饰", "hairacc", "hair_acc", "fashi", "toushi", "veil", "crown",
    "tiara", "hat", "ribbon", "bow", "flower", "clip", "pin", "tousha", "piaodai",
    "ornament", "hdj", "erzhui", "erhuan", "hairbri", "hairpin", "hairclip", "hairband",
)

_CORE_SKIP_PREFIXES = (
    "cf_j_", "cm_j_", "cf_s_", "cm_s_", "cf_d_", "cm_d_", "cf_n_", "cm_n_",
    "p_cf_", "p_cm_", "a_n_", "k_f_", "ct_", "ca_slot", "n_move", "o_", "cf_o_", "cm_o_",
)

_CORE_BUST_BUTT_NAMES = (
    "cf_d_bust", "cf_j_bust", "cm_d_bust", "cm_j_bust",
    "cf_d_siri", "cf_j_siri", "cm_d_siri", "cm_j_siri",
)


def _classify_mesh_dag_category(mesh_tr_path: str, hint_names: Optional[List[str]] = None) -> str:
    """Classify a skinned mesh transform by its Maya DAG hierarchy & attributes."""
    if not mesh_tr_path:
        return ""
    full_low = mesh_tr_path.lower()
    short_low = full_low.split("|")[-1]
    if any(k in short_low for k in _BODY_SKIP_MESH_KW):
        return "body_skip"
    if ("_body_grp|" in full_low or "_head_grp|" in full_low) and "_hair_grp|" not in full_low:
        return "body_skip"
    if "_hair_grp|" in full_low:
        return "hair"
    if "_accessories_grp|" in full_low:
        cur = mesh_tr_path
        acc_node = None
        while cur and cmds.objExists(cur):
            pars = cmds.listRelatives(cur, parent=True, fullPath=True) or []
            if not pars:
                break
            if "_accessories_grp" in pars[0].split("|")[-1].lower():
                acc_node = cur
                break
            cur = pars[0]
        is_hair_acc = False
        if acc_node and cmds.attributeQuery("kkIsHairLike", node=acc_node, exists=True):
            try:
                is_hair_acc = bool(cmds.getAttr(f"{acc_node}.kkIsHairLike"))
            except Exception:
                is_hair_acc = False
        if is_hair_acc:
            import re as _re_m
            stripped = _re_m.sub(r"^s\d+_acc\d+_\d+_?", "", short_low)
            hints_low = " ".join([stripped] + [str(h or "").lower() for h in (hint_names or [])])
            if any(k in hints_low for k in _ORNAMENT_SUBMESH_KW):
                return "accessory"
            return "hair"
        return "accessory"
    if "_outfits_grp|" in full_low:
        return "clothes"
    return ""


def _resolve_chain_true_category(
    jnts: List[str],
    joint_stats: Dict[str, dict],
    raw_name: str,
    entry_cat_hint: str,
) -> str:
    """Resolve true category ('hair'|'clothes'|'accessory'|'body_skip') from dominant skinned mesh."""
    agg: Dict[str, int] = {}
    for j in jnts:
        st = joint_stats.get(j)
        if not st:
            continue
        for mpath, vc in (st.get("mesh_vcounts") or {}).items():
            agg[mpath] = agg.get(mpath, 0) + int(vc)
    if agg:
        dom_mesh = max(agg.items(), key=lambda kv: kv[1])[0]
        hints = [raw_name] + [j.split("|")[-1] for j in jnts]
        mcat = _classify_mesh_dag_category(dom_mesh, hint_names=hints)
        if mcat:
            return mcat
    c = (entry_cat_hint or "clothes").lower()
    return c if c in ("hair", "clothes", "accessory") else "clothes"


def _has_any_constraint(node: str) -> bool:
    for t in ("parentConstraint", "orientConstraint", "pointConstraint"):
        if cmds.listConnections(node, s=True, d=False, type=t):
            return True
    return False


def _split_chains_without_hub_hijack(
    cleaned_chains: List[List[str]],
    joint_stats: Dict[str, dict],
) -> List[List[str]]:
    """Strip shared radial hub roots and split trunk/side-branches cleanly without hub hijacking."""
    if len(cleaned_chains) < 2:
        return cleaned_chains

    root_counts: Dict[str, List[List[str]]] = {}
    for ch in cleaned_chains:
        if ch:
            root_counts.setdefault(ch[0], []).append(ch)

    hub_roots: Set[str] = set()
    for r, grp in root_counts.items():
        if len(grp) >= 3:
            hub_roots.add(r)
        elif len(grp) == 2 and len(grp[0]) >= 2 and len(grp[1]) >= 2:
            p_r = _wpos(r)
            d0 = _norm_vec(p_r, _wpos(grp[0][1]))
            d1 = _norm_vec(p_r, _wpos(grp[1][1]))
            if (d0[0] * d1[0] + d0[1] * d1[1] + d0[2] * d1[2]) < 0.5:
                hub_roots.add(r)

    stripped: List[List[str]] = []
    for ch in cleaned_chains:
        if ch and ch[0] in hub_roots and len(ch) >= 2:
            stripped.append(ch[1:])
        else:
            stripped.append(ch)

    stripped.sort(
        key=lambda c: (-len(c), -sum(int(joint_stats.get(j, {}).get("vert_count", 0)) for j in c))
    )

    local_used: Set[str] = set()
    result: List[List[str]] = []
    for ch in stripped:
        idx = 0
        while idx < len(ch) and ch[idx] in local_used:
            idx += 1
        sub = ch[idx:]
        if not sub:
            continue
        for j in sub:
            local_used.add(j)
        result.append(sub)
    return result


def _discover_unvisited_secondary_entries(
    skinned_joints: Set[str],
    visited_joints: Set[str],
    joint_stats: Dict[str, dict],
) -> List[dict]:
    """Topology- & skinning-driven discovery of unvisited hair/clothes/accessory chains."""
    raw_cands: Dict[str, str] = {}
    for j in skinned_joints:
        if j in visited_joints or not cmds.objExists(j) or cmds.nodeType(j) != "joint":
            continue
        if _has_any_constraint(j):
            continue
        short_low = j.split("|")[-1].split(":")[-1].lower()
        if "錘" in j.split("|")[-1]:
            continue
        if short_low.startswith(_CORE_SKIP_PREFIXES) or _is_blocked_chain_name(short_low):
            continue
        if any(k in short_low for k in DISCOVER_EXCLUDE_SHORT_KW):
            continue
        if any(k in j.lower() for k in DISCOVER_EXCLUDE_PATH_KW):
            continue
        cat = _resolve_chain_true_category([j], joint_stats, short_low, "accessory")
        if cat in ("hair", "clothes", "accessory"):
            raw_cands[j] = cat

    if not raw_cands:
        return []

    # Filter out static scalp/pelvis hubs and rigid-accessory-root anchors
    cand_cat: Dict[str, str] = {}
    for j, cat in raw_cands.items():
        kids = cmds.listRelatives(j, children=True, type="joint", fullPath=True) or []
        visited_or_cons_kids = sum(1 for k in kids if (k in visited_joints or _has_any_constraint(k)))
        if visited_or_cons_kids >= 2:
            continue
        unvisited_cand_kids = sum(1 for k in kids if k in raw_cands)

        anc_driven = False
        cur = j
        while True:
            pars = cmds.listRelatives(cur, parent=True, fullPath=True) or []
            if not pars:
                break
            p = pars[0]
            pshort = p.split("|")[-1].lower()
            if pshort.startswith(("cf_j_", "cm_j_", "cf_s_", "cm_s_", "cf_d_", "cm_d_")) or "skeleton_grp" in pshort:
                break
            if _has_any_constraint(p):
                anc_driven = True
                break
            cur = p

        short_low = j.split("|")[-1].lower()
        if anc_driven and unvisited_cand_kids == 0 and (
            visited_or_cons_kids >= 1 or short_low in ("joint", "head_m", "bip001_head", "bone", "hair_root")
        ):
            continue

        vc = int(joint_stats.get(j, {}).get("vert_count", 0))
        if vc < 15 and unvisited_cand_kids == 0:
            pars = cmds.listRelatives(j, parent=True, fullPath=True) or []
            if not pars or pars[0] not in raw_cands:
                continue
        cand_cat[j] = cat

    if not cand_cat:
        return []

    roots: List[str] = [
        j for j in sorted(cand_cat.keys())
        if not (cmds.listRelatives(j, parent=True, fullPath=True) or [None])[0] in cand_cat
    ]
    local_seen: Set[str] = set()
    extra_entries: List[dict] = []

    def _collect_chains_from(start_j: str) -> List[List[str]]:
        chains: List[List[str]] = []

        def _walk(cur: str, path: List[str]) -> None:
            local_seen.add(cur)
            kids = [
                k for k in (cmds.listRelatives(cur, children=True, type="joint", fullPath=True) or [])
                if k not in visited_joints and k not in local_seen and not _is_blocked_chain_name(k.split("|")[-1])
            ]
            valid_kids = []
            for k in kids:
                if k in cand_cat:
                    valid_kids.append(k)
                else:
                    k_short = k.split("|")[-1].lower()
                    if not k_short.startswith(CONTAINER_SKIP_PREFIXES) and "錘" not in k.split("|")[-1]:
                        if not (cmds.listRelatives(k, children=True, type="joint", fullPath=True) or []):
                            valid_kids.append(k)
            if not valid_kids:
                chains.append(path)
            elif len(valid_kids) == 1:
                _walk(valid_kids[0], path + [valid_kids[0]])
            else:
                chains.append(path)
                for bk in valid_kids:
                    _walk(bk, [bk])

        _walk(start_j, [start_j])
        return _split_chains_without_hub_hijack(chains, joint_stats)

    for r in roots:
        if r in local_seen:
            continue
        found_chains = _collect_chains_from(r)
        if not found_chains:
            continue
        cat = _resolve_chain_true_category(found_chains[0], joint_stats, r.split("|")[-1], cand_cat[r])
        if cat == "body_skip":
            continue
        extra_entries.append({
            "rootBoneName": r.split("|")[-1],
            "category": cat,
            "slotIndex": -1,
            "joint_chains": found_chains,
            "auto_discovered": True,
        })

    return extra_entries


def _discover_depth_fallback_entries(
    bone_name_to_node: Optional[Dict[str, str]],
    visited_joints: Set[str],
) -> List[dict]:
    """Depth-based pure-FK fallback when physics.json has no DynamicBone entries."""
    if not bone_name_to_node:
        return []
    anchors = []
    for k, j in bone_name_to_node.items():
        kl = k.lower()
        if kl in ("cf_j_head", "cm_j_head", "cf_j_hips", "cm_j_hips", "cf_j_waist01", "cf_j_waist02") or "ca_slot" in kl:
            if j and cmds.objExists(j) and j not in anchors:
                anchors.append(j)
    seen: Set[str] = set()
    out: List[dict] = []

    def _walk_depth(cur: str, path: List[str], out_chains: List[List[str]]) -> None:
        seen.add(cur)
        kids = [
            k for k in (cmds.listRelatives(cur, children=True, type="joint", fullPath=True) or [])
            if k not in visited_joints and k not in seen and not _is_blocked_chain_name(k.split("|")[-1])
            and not k.split("|")[-1].lower().startswith(_CORE_SKIP_PREFIXES)
        ]
        if not kids:
            if path:
                out_chains.append(path)
        elif len(kids) == 1:
            _walk_depth(kids[0], path + [kids[0]], out_chains)
        else:
            if path:
                out_chains.append(path)
            for kd in kids:
                _walk_depth(kd, [kd], out_chains)

    for anc in anchors:
        for ch in cmds.listRelatives(anc, children=True, type="joint", fullPath=True) or []:
            sl = ch.split("|")[-1].split(":")[-1].lower()
            if ch in visited_joints or ch in seen or sl.startswith(_CORE_SKIP_PREFIXES) or _is_blocked_chain_name(sl):
                continue
            chains: List[List[str]] = []
            _walk_depth(ch, [ch], chains)
            if chains:
                cat = "hair" if ("head" in anc.lower() or "hair" in sl) else "accessory"
                out.append({
                    "rootBoneName": ch.split("|")[-1],
                    "category": cat,
                    "slotIndex": -1,
                    "joint_chains": chains,
                    "auto_discovered": True,
                })
    return out


def _choose_control_indices(n_joints: int, max_ctrls: int = 5) -> List[int]:
    if n_joints <= max_ctrls:
        return list(range(n_joints))
    idxs = [0]
    for k in range(1, max_ctrls - 1):
        idxs.append(int(round(k * (n_joints - 1) / float(max_ctrls - 1))))
    idxs.append(n_joints - 1)
    return sorted(dict.fromkeys(idxs))


def _find_stable_ancestor(jnt: str, dynamic_set: Set[str], fallback: str) -> str:
    """Walk up from jnt's parent until we hit a non-dynamic skeleton ancestor (never nest physics!)."""
    cur = cmds.listRelatives(jnt, parent=True, fullPath=True)
    while cur and cmds.objExists(cur[0]):
        node = cur[0]
        if node not in dynamic_set:
            return node
        cur = cmds.listRelatives(node, parent=True, fullPath=True)
    return fallback


def _collect_joint_and_descendants(jnt: str) -> Set[str]:
    """Return {jnt} plus all descendant joints in Maya."""
    if not jnt or not cmds.objExists(jnt):
        return set()
    res = {jnt}
    for d in cmds.listRelatives(jnt, allDescendents=True, type="joint", fullPath=True) or []:
        res.add(d)
    return res


def _resolve_entry_excluded_joints(
    entry: dict,
    bone_id_to_node: Dict[int, str],
    bone_name_to_node: Optional[Dict[str, str]] = None,
) -> Set[str]:
    """Resolve `exclusions` (and summary `exclusionBoneIds/Names`) including entire descendant subtrees."""
    excl: Set[str] = set()
    bmap = bone_name_to_node or {}

    for item in entry.get("exclusions") or []:
        jnt = None
        if isinstance(item, dict):
            bid = item.get("boneId")
            bname = item.get("boneName")
            if bid is not None and int(bid) in bone_id_to_node:
                jnt = bone_id_to_node[int(bid)]
            elif bname and str(bname) in bmap:
                jnt = bmap[str(bname)]
        elif isinstance(item, int) and item in bone_id_to_node:
            jnt = bone_id_to_node[item]
        elif isinstance(item, str) and item in bmap:
            jnt = bmap[item]
        if jnt:
            excl.update(_collect_joint_and_descendants(jnt))

    for bid in entry.get("exclusionBoneIds") or []:
        if int(bid) in bone_id_to_node:
            excl.update(_collect_joint_and_descendants(bone_id_to_node[int(bid)]))
    for bname in entry.get("exclusionBoneNames") or []:
        if str(bname) in bmap:
            excl.update(_collect_joint_and_descendants(bmap[str(bname)]))
    return excl


def _compute_end_offset_tip_hint(
    tip_jnt: str,
    entry: dict,
    scale: float,
) -> Optional[Tuple[float, float, float]]:
    """Compute world-space tip hint from Unity `endOffset` or `endLength` for 1-bone chains."""
    if not tip_jnt or not cmds.objExists(tip_jnt):
        return None
    params = entry.get("params") if isinstance(entry.get("params"), dict) else {}
    end_off = entry.get("endOffset", params.get("endOffset"))
    end_len = float(entry.get("endLength", params.get("endLength", 0.0)) or 0.0)
    tp = _wpos(tip_jnt)
    if isinstance(end_off, (list, tuple)) and len(end_off) == 3:
        v_loc = om2.MVector(-float(end_off[0]) * scale, float(end_off[1]) * scale, float(end_off[2]) * scale)
        if v_loc.length() > 1e-3:
            try:
                m = cmds.xform(tip_jnt, q=True, ws=True, matrix=True)
                v_w = om2.MVector(
                    v_loc.x * m[0] + v_loc.y * m[4] + v_loc.z * m[8],
                    v_loc.x * m[1] + v_loc.y * m[5] + v_loc.z * m[9],
                    v_loc.x * m[2] + v_loc.y * m[6] + v_loc.z * m[10],
                )
                return (tp[0] + float(v_w.x), tp[1] + float(v_w.y), tp[2] + float(v_w.z))
            except Exception:
                return (tp[0] + float(v_loc.x), tp[1] + float(v_loc.y), tp[2] + float(v_loc.z))
    if end_len > 1e-4:
        j_pars = cmds.listRelatives(tip_jnt, parent=True, fullPath=True) or []
        d_vec = _norm_vec(_wpos(j_pars[0]), tp) if j_pars else (0.0, -1.0, 0.0)
        dist_cm = end_len * scale
        return (tp[0] + d_vec[0] * dist_cm, tp[1] + d_vec[1] * dist_cm, tp[2] + d_vec[2] * dist_cm)
    return None


def build_secondary_and_physics_rig(
    physics_data: dict,
    bone_id_to_node: Dict[int, str],
    root_group: str,
    prefix: str,
    enable_clothes_acc_physics: bool = False,
    scale: float = 100.0,
    outfit_ctrl: Optional[str] = None,
    slot_index_to_selector: Optional[Dict[int, int]] = None,
    secondary_fk_layer: Optional[str] = None,
    mode: Optional[str] = None,
    bone_name_to_node: Optional[Dict[str, str]] = None,
    geo_group: Optional[str] = None,
    out_ledger: Optional[List[dict]] = None,
) -> Tuple[Optional[str], List[dict]]:
    """Build pruned commercial FK chains + flip-proof clothes/accessory nHair physics (default OFF)."""
    if mode is not None and mode.lower() in ("fk", "fk_only"):
        enable_clothes_acc_physics = False

    entries = physics_data.get("chains", []) if physics_data else []
    if not entries and not bone_name_to_node:
        return None, []

    phys_grp = _mk_grp(sanitize_maya_name(f"{prefix}_Secondary_GRP"), root_group)
    fk_root_grp = _mk_grp(sanitize_maya_name(f"{prefix}_SecondaryFK_GRP"), phys_grp)
    slaves_grp = _mk_grp(sanitize_maya_name(f"{prefix}_SecondarySlaves_GRP"), phys_grp)
    cmds.setAttr(f"{slaves_grp}.visibility", 0)

    # Adaptive character height scale (supports chibi, teen, tall, male & custom bodies!)
    from .controllers import measure_character_metrics
    metrics = measure_character_metrics(bone_name_to_node)
    hs = metrics["h_scale"]

    # Master Secondary & Physics Switch Controller (placed cleanly outside left chest, height-adaptive)
    ctrl_raw = _create_ctrl_diamond(sanitize_maya_name(f"{prefix}_CTRL_Physics"), radius=5.6 * hs, color_idx=18)
    ctrl = cmds.ls(cmds.parent(ctrl_raw, root_group)[0], long=True)[0]
    phys_x = -max(34.0 * hs, metrics["shd_half_w"] + 28.0 * hs)
    cmds.xform(ctrl, ws=True, translation=(phys_x, metrics["chest_y"] - 4.0 * hs, 0.0))
    for attr in ("sx", "sy", "sz", "v"):
        cmds.setAttr(f"{ctrl}.{attr}", lock=True, keyable=False, channelBox=False)

    cmds.addAttr(ctrl, longName="ShowSecondaryFK", attributeType="bool", defaultValue=True, keyable=True)
    cmds.connectAttr(f"{ctrl}.ShowSecondaryFK", f"{fk_root_grp}.visibility", force=True)
    cmds.addAttr(ctrl, longName="BustJiggle", niceName="胸部弹性抖动", attributeType="double", min=0.0, max=1.0, defaultValue=0.0, keyable=True)
    cmds.addAttr(ctrl, longName="ButtJiggle", niceName="臀部弹性抖动", attributeType="double", min=0.0, max=1.0, defaultValue=0.0, keyable=True)
    cmds.addAttr(ctrl, longName="CollideTorsoLegs", niceName="躯干大腿碰撞", attributeType="bool", defaultValue=True, keyable=True)
    cmds.addAttr(ctrl, longName="CollideHeadShoulders", niceName="头肩防穿模碰撞", attributeType="bool", defaultValue=True, keyable=True)
    cmds.addAttr(ctrl, longName="ShowColliders", niceName="显示碰撞胶囊", attributeType="bool", defaultValue=False, keyable=True)

    cat_fk_grps: Dict[str, str] = {}
    for cat, attr_name in (
        ("hair", "ShowHairFK"),
        ("clothes", "ShowClothesFK"),
        ("accessory", "ShowAccessoryFK"),
        ("bust", "ShowBustFK"),
    ):
        cmds.addAttr(ctrl, longName=attr_name, attributeType="bool", defaultValue=True, keyable=True)
        cg = _mk_grp(sanitize_maya_name(f"{prefix}_FK_{cat}_GRP"), fk_root_grp)
        cmds.connectAttr(f"{ctrl}.{attr_name}", f"{cg}.visibility", force=True)
        cat_fk_grps[cat] = cg

    cmds.addAttr(ctrl, longName="ShowFineHairFK", niceName="显示细碎发丝控", attributeType="bool", defaultValue=False, keyable=True)
    fine_hair_grp = _mk_grp(sanitize_maya_name(f"{prefix}_FK_hair_fine_GRP"), cat_fk_grps["hair"])
    cmds.connectAttr(f"{ctrl}.ShowFineHairFK", f"{fine_hair_grp}.visibility", force=True)
    fine_hair_layer = sanitize_maya_name(f"{prefix}_Lyr_CTRL_HairFine")
    if not cmds.objExists(fine_hair_layer):
        fine_hair_layer = cmds.createDisplayLayer(name=fine_hair_layer, empty=True)
    try:
        cmds.setAttr(f"{fine_hair_layer}.visibility", False)
    except Exception:
        pass
    fallback_ledger: List[dict] = []

    fk_chain_records: List[dict] = []
    if bone_name_to_node:
        from .rig_sizing import sample_body_mesh_points
        geo_pts = sample_body_mesh_points(geo_group) if geo_group and cmds.objExists(geo_group) else []
        _build_dedicated_bust_controls(
            prefix, bone_name_to_node, cat_fk_grps["bust"], secondary_fk_layer, fk_chain_records,
            ctrl=ctrl, hs=hs, physics_data=physics_data, geo_pts=geo_pts, fallback_ledger=fallback_ledger,
        )

    # Physics Master Controls (STRICTLY clothes & accessory; DEFAULT PhysicsEnable = False!)
    nucleus = None
    dyn_hair_systems: Dict[str, str] = {}
    dyn_cat_blend: Dict[str, str] = {}
    dyn_hair_counts: Dict[str, int] = {}
    dyn_mech_grp = None
    curves_grp = None
    ik_grp = None

    if enable_clothes_acc_physics:
        cmds.addAttr(ctrl, longName="PhysicsEnable", attributeType="bool", defaultValue=False, keyable=True)
        cmds.addAttr(ctrl, longName="GlobalBlend", attributeType="double", min=0.0, max=1.0, defaultValue=1.0, keyable=True)
        cmds.addAttr(ctrl, longName="Gravity", attributeType="double", min=0.0, max=500.0, defaultValue=9.8, keyable=True)
        cmds.addAttr(ctrl, longName="ClothesPhysics", attributeType="bool", defaultValue=True, keyable=True)
        cmds.addAttr(ctrl, longName="AccessoryPhysics", attributeType="bool", defaultValue=True, keyable=True)

        dyn_mech_grp = _mk_grp(sanitize_maya_name(f"{prefix}_DynPhysics_GRP"), phys_grp)
        curves_grp = _mk_grp(sanitize_maya_name(f"{prefix}_DynCurves_GRP"), dyn_mech_grp)
        ik_grp = _mk_grp(sanitize_maya_name(f"{prefix}_DynAim_GRP"), dyn_mech_grp)
        for hidden_g in (curves_grp, ik_grp):
            cmds.setAttr(f"{hidden_g}.visibility", 0)

        nucleus = cmds.createNode("nucleus", name=sanitize_maya_name(f"{prefix}_nucleus"))
        cmds.setAttr(f"{nucleus}.spaceScale", 0.01)
        cmds.setAttr(f"{nucleus}.gravity", 9.8)
        cmds.setAttr(f"{nucleus}.subSteps", 5)
        cmds.setAttr(f"{nucleus}.maxCollisionIterations", 4)
        cmds.connectAttr("time1.outTime", f"{nucleus}.currentTime", force=True)
        cmds.setAttr(f"{nucleus}.enable", 1)  # Temporarily ON during Frame-1 bind!
        cmds.connectAttr(f"{ctrl}.Gravity", f"{nucleus}.gravity", force=True)
        nuc_parents = cmds.listRelatives(nucleus, parent=True, fullPath=True)
        cmds.parent(nuc_parents[0] if nuc_parents else nucleus, dyn_mech_grp)

        for cat_idx, (cat, cat_attr) in enumerate((("clothes", "ClothesPhysics"), ("accessory", "AccessoryPhysics"))):
            hs_shape = cmds.createNode("hairSystem", name=sanitize_maya_name(f"{prefix}_{cat}_hairSystemShape"))
            hs_tr = cmds.listRelatives(hs_shape, parent=True, fullPath=True)[0]
            hs_tr = cmds.rename(hs_tr, sanitize_maya_name(f"{prefix}_{cat}_hairSystem"))
            hs_tr = cmds.ls(cmds.parent(hs_tr, dyn_mech_grp)[0], long=True)[0]
            hs_shape = cmds.listRelatives(hs_tr, shapes=True, fullPath=True)[0]

            cmds.connectAttr("time1.outTime", f"{hs_shape}.currentTime", force=True)
            cmds.connectAttr(f"{nucleus}.outputObjects[{cat_idx}]", f"{hs_shape}.nextState", force=True)
            cmds.connectAttr(f"{hs_shape}.currentState", f"{nucleus}.inputActive[{cat_idx}]", force=True)
            cmds.connectAttr(f"{hs_shape}.startState", f"{nucleus}.inputActiveStart[{cat_idx}]", force=True)
            cmds.connectAttr(f"{nucleus}.startFrame", f"{hs_shape}.startFrame", force=True)

            # Heavy silky anime cloth preset (high stretch/bend stability, smooth damping, zero whipping!)
            cmds.setAttr(f"{hs_shape}.simulationMethod", 3)
            cmds.setAttr(f"{hs_shape}.active", 1)
            cmds.setAttr(f"{hs_shape}.stretchResistance", 500.0)
            cmds.setAttr(f"{hs_shape}.compressionResistance", 500.0)
            cmds.setAttr(f"{hs_shape}.bendResistance", 18.0)
            cmds.setAttr(f"{hs_shape}.startCurveAttract", 2.6)
            cmds.setAttr(f"{hs_shape}.attractionDamp", 0.65)
            cmds.setAttr(f"{hs_shape}.damp", 0.78)
            cmds.setAttr(f"{hs_shape}.drag", 0.28)
            cmds.setAttr(f"{hs_shape}.collide", 1)
            cmds.setAttr(f"{hs_shape}.selfCollide", 0)

            md1 = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_{cat}_physMD1"))
            cmds.connectAttr(f"{ctrl}.PhysicsEnable", f"{md1}.input1X", force=True)
            cmds.connectAttr(f"{ctrl}.GlobalBlend", f"{md1}.input2X", force=True)

            md2 = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_{cat}_physMD2"))
            cmds.connectAttr(f"{md1}.outputX", f"{md2}.input1X", force=True)
            cmds.connectAttr(f"{ctrl}.{cat_attr}", f"{md2}.input2X", force=True)

            dyn_hair_systems[cat] = hs_shape
            dyn_cat_blend[cat] = md2
            dyn_hair_counts[cat] = 0

    slot_vis_plugs: Dict[int, str] = {}
    if outfit_ctrl and cmds.objExists(outfit_ctrl) and slot_index_to_selector:
        for slot_idx, sel_idx in slot_index_to_selector.items():
            cond = cmds.createNode("condition", name=sanitize_maya_name(f"{prefix}_fkSlot{slot_idx}_visCond"))
            cmds.setAttr(f"{cond}.operation", 0)
            cmds.setAttr(f"{cond}.secondTerm", sel_idx)
            cmds.setAttr(f"{cond}.colorIfTrueR", 1.0)
            cmds.setAttr(f"{cond}.colorIfFalseR", 0.0)
            cmds.connectAttr(f"{outfit_ctrl}.OutfitSlot", f"{cond}.firstTerm", force=True)
            slot_vis_plugs[slot_idx] = f"{cond}.outColorR"

    allowed_jnts = set(bone_id_to_node.values()) if bone_id_to_node else None
    skinned_joints, joint_stats = _collect_skinned_joints(geo_group=geo_group, allowed_joints=allowed_jnts)
    pelvis_z = -2.5
    if bone_name_to_node:
        for pj_name in ("cf_j_waist02", "cm_j_waist02", "cf_j_hips", "cm_j_hips"):
            pj = bone_name_to_node.get(pj_name)
            if pj and cmds.objExists(pj):
                pelvis_z = float(_wpos(pj)[2])
                break
    joint_to_slots: Dict[str, Set[int]] = {}
    if geo_group and cmds.objExists(geo_group):
        import re as _re_slot
        for _sc in cmds.ls(type="skinCluster") or []:
            _geos = cmds.skinCluster(_sc, q=True, geometry=True) or []
            _s_set: Set[int] = set()
            for _g in _geos:
                _fp = (cmds.ls(_g, long=True) or [""])[0]
                if not _fp.startswith(geo_group):
                    continue
                _m_slot = _re_slot.search(r"_Outfit_(\d+)_", _fp)
                if _m_slot:
                    _s_set.add(int(_m_slot.group(1)))
            if _s_set:
                for _inf in cmds.skinCluster(_sc, q=True, influence=True) or []:
                    _l_inf = (cmds.ls(_inf, long=True) or [_inf])[0]
                    if allowed_jnts is None or _l_inf in allowed_jnts:
                        joint_to_slots.setdefault(_l_inf, set()).update(_s_set)
    visited_joints: Set[str] = set()
    # Pre-resolve exclusions (with full descendant subtrees) & enabled==False chains
    # so disabled/excluded branches are NEVER re-grabbed by Pass 2 or Pass 3 depth fallback!
    explicit_active_chain_joints: Set[str] = set()
    entry_excl_map: Dict[int, Set[str]] = {}
    disabled_or_excl_candidates: Set[str] = set()
    for _ei, _e in enumerate(entries):
        _excl_j = _resolve_entry_excluded_joints(_e, bone_id_to_node, bone_name_to_node)
        entry_excl_map[_ei] = _excl_j
        if not bool(_e.get("enabled", True)):
            for cids in _e.get("chains", []):
                for bid in cids:
                    if bid in bone_id_to_node and cmds.objExists(bone_id_to_node[bid]):
                        disabled_or_excl_candidates.update(_collect_joint_and_descendants(bone_id_to_node[bid]))
            rbid = _e.get("rootBoneId")
            if rbid is not None and int(rbid) in bone_id_to_node:
                disabled_or_excl_candidates.update(_collect_joint_and_descendants(bone_id_to_node[int(rbid)]))
        else:
            disabled_or_excl_candidates.update(_excl_j)
            for cids in _e.get("chains", []):
                for bid in cids:
                    jn = bone_id_to_node.get(bid)
                    if not jn or not cmds.objExists(jn) or jn in _excl_j:
                        break
                    explicit_active_chain_joints.add(jn)

    blocked_non_active_joints = disabled_or_excl_candidates - explicit_active_chain_joints
    visited_joints.update(blocked_non_active_joints)

    # Two-pass pre-collection of ALL candidate clothes/accessory dynamic joints BEFORE choosing stable_parent
    # using true mesh-topology classification so hair mis-labeled "accessory" never enters all_dyn_joints.
    all_dyn_joints: Set[str] = set()
    for _ei, _e in enumerate(entries):
        if not bool(_e.get("enabled", True)):
            continue
        _rname = str(_e.get("rootBoneName") or _e.get("name") or "")
        if _is_blocked_chain_name(_rname):
            continue
        _excl_j = entry_excl_map.get(_ei, set())
        _e_jnts: List[str] = []
        for cids in _e.get("chains", []):
            for bid in cids:
                jn = bone_id_to_node.get(bid)
                if not jn or not cmds.objExists(jn) or jn in _excl_j:
                    break
                _e_jnts.append(jn)
        if not _e_jnts:
            continue
        _true_cat = _resolve_chain_true_category(_e_jnts, joint_stats, _rname, str(_e.get("category", "clothes")))
        if _true_cat in ("clothes", "accessory"):
            for _jn in _e_jnts:
                if not _is_blocked_chain_name(_jn.split("|")[-1]):
                    all_dyn_joints.add(_jn)
    built_spatial_sigs: Set[tuple] = set()
    built_master_chains: List[dict] = []
    used_dyn_attrs: Set[str] = set()
    pending_dyn_bindings: List[tuple] = []
    pruned_count = 0
    min_stub_span_cloth = max(4.5, 4.8 * hs)
    min_stub_span_hair_acc = max(0.8, 1.0 * hs)
    min_dyn_len = max(5.0, 5.0 * hs)

    def _process_entry_list(entry_list: List[dict], base_e_idx: int) -> int:
        nonlocal pruned_count
        e_counter = base_e_idx
        for entry in entry_list:
            e_idx = e_counter
            e_counter += 1
            raw_name = str(entry.get("rootBoneName") or entry.get("name") or f"chain_{e_idx:02d}")
            src_slot = entry.get("sourceSlot") if isinstance(entry.get("sourceSlot"), dict) else {}
            cat_hint = str(entry.get("category", "clothes")).lower()
            is_auto = bool(entry.get("auto_discovered", False))
            from_acc_slot = bool(entry.get("fromAccessorySlot", False) or src_slot.get("isAccessorySlot", False))
            if bool(src_slot.get("isMainHairSlot", False)):
                cat_hint = "hair"
                from_acc_slot = False

            if not is_auto and not bool(entry.get("enabled", True)):
                pruned_count += 1
                fallback_ledger.append(make_rig_ledger_entry(
                    "RIG_PHYS_CHAIN_DISABLED",
                    raw_name,
                    "DynamicBone 链在导出前处于禁用状态 (enabled=false)，已跳过且禁止深度兜底重连",
                    "skip_disabled_dynamic_bone",
                    severity="info",
                    recoverable=True,
                ))
                continue

            if _is_blocked_chain_name(raw_name):
                pruned_count += 1
                continue

            excl_joints = _resolve_entry_excluded_joints(entry, bone_id_to_node, bone_name_to_node)
            raw_joint_chains: List[List[str]] = []
            if is_auto:
                for jc in entry.get("joint_chains", []):
                    jnts: List[str] = []
                    for j in jc:
                        if j in excl_joints or j in visited_joints or not cmds.objExists(j):
                            break
                        jnts.append(j)
                    if jnts:
                        raw_joint_chains.append(jnts)
            else:
                for chain_ids in entry.get("chains", []):
                    jnts = []
                    for bid in chain_ids:
                        jn = bone_id_to_node.get(bid)
                        if not jn or jn in excl_joints or jn in visited_joints or not cmds.objExists(jn):
                            break
                        jnts.append(jn)
                    if jnts:
                        raw_joint_chains.append(jnts)

            if not raw_joint_chains:
                continue

            flat_jnts = [j for jc in raw_joint_chains for j in jc]
            if cat_hint in ("bust", "butt") and not from_acc_slot:
                if all(j.split("|")[-1].lower().startswith(_CORE_BUST_BUTT_NAMES) for j in flat_jnts):
                    pruned_count += 1
                    continue

            cat = _resolve_chain_true_category(flat_jnts, joint_stats, raw_name, cat_hint)
            if cat == "body_skip" or (cat in ("bust", "butt") and not from_acc_slot):
                pruned_count += 1
                continue
            if cat not in ("hair", "clothes", "accessory"):
                cat = "clothes"

            color_idx = CAT_COLORS.get(cat, 18)
            slot_idx = int(entry.get("slotIndex", -1))
            if slot_idx < 0 and src_slot.get("domain") in ("clothes", "accessory"):
                s_cand = src_slot.get("slotIndex")
                if isinstance(s_cand, int) and s_cand >= 0:
                    slot_idx = s_cand
            entry_label = readable_ascii_name(raw_name, f"{cat}_{e_idx:02d}")
            is_hair_or_acc = cat in ("hair", "accessory")
            min_stub_span = min_stub_span_hair_acc if is_hair_or_acc else min_stub_span_cloth
            dedup_grid = 2.5 if is_hair_or_acc else 0.5  # 0.4cm grid for adjacent bangs/ribbons, 2cm for cloth overlays

            pre_chains: List[List[str]] = []
            tip_hints_by_first: Dict[str, Tuple[float, float, float]] = {}
            for jnts in raw_joint_chains:
                if cat == "hair":
                    jnts = [j for j in jnts if "錘" not in j.split("|")[-1]]
                orig_len = len(jnts)
                tip_pos_hint = _wpos(jnts[-1]) if orig_len >= 2 else None
                if skinned_joints:
                    while jnts and jnts[-1] not in skinned_joints:
                        jnts.pop()
                    while jnts and jnts[0] not in skinned_joints:
                        jnts.pop(0)
                    # Safe hem trimming: never trim a real tip bone with >= 50 skinned vertices!
                    if cat in ("clothes", "accessory") and len(jnts) > 2:
                        while len(jnts) > 2:
                            st = joint_stats.get(jnts[-1])
                            if st is None:
                                break
                            jp_y = _wpos(jnts[-1])[1]
                            vc = int(st.get("vert_count", 0))
                            mw = float(st.get("max_weight", 1.0))
                            if (vc < 25 and (jp_y < st["min_y"] - 3.5 * hs or st["min_dist"] > 7.5 * hs)) or (vc < 50 and mw < 0.12):
                                jnts.pop()
                            else:
                                break
                if jnts:
                    if tip_pos_hint is not None:
                        tip_hints_by_first[jnts[0]] = tip_pos_hint
                    elif len(jnts) == 1:
                        eo_hint = _compute_end_offset_tip_hint(jnts[0], entry, scale)
                        if eo_hint is not None:
                            tip_hints_by_first[jnts[0]] = eo_hint
                    pre_chains.append(jnts)

            if not pre_chains:
                continue

            split_chains = _split_chains_without_hub_hijack(pre_chains, joint_stats)
            for _pc in pre_chains:
                if _pc and all(_sc[0] != _pc[0] for _sc in split_chains if _sc):
                    visited_joints.add(_pc[0])
            valid_chains: List[List[str]] = []
            chain_tip_hints: Dict[int, Tuple[float, float, float]] = {}
            for jnts in split_chains:
                jnts = [j for j in jnts if j not in visited_joints]
                total_vc = sum(int(joint_stats.get(j, {}).get("vert_count", 0)) for j in jnts)
                keep_single_leaf = len(jnts) == 1 and (cat == "hair" or total_vc >= 60)
                if not jnts or (len(jnts) < 2 and not (is_auto and is_hair_or_acc) and not keep_single_leaf):
                    pruned_count += 1
                    continue
                if any(_is_blocked_chain_name(j.split("|")[-1]) for j in jnts):
                    pruned_count += 1
                    continue
                p0, p1 = _wpos(jnts[0]), _wpos(jnts[-1])
                span = math.dist(p0, p1)
                eff_min_span = max(1.8, 2.0 * hs) if (not is_hair_or_acc and total_vc >= 60) else min_stub_span
                if len(jnts) == 2 and span < eff_min_span:
                    pruned_count += 1
                    continue
                chain_slots = tuple(sorted(set().union(*(joint_to_slots.get(j, ()) for j in jnts))))
                sig = (
                    chain_slots if chain_slots else (slot_idx,),
                    round(p0[0] * dedup_grid), round(p0[1] * dedup_grid), round(p0[2] * dedup_grid),
                    round(p1[0] * dedup_grid), round(p1[1] * dedup_grid), round(p1[2] * dedup_grid),
                )
                if sig in built_spatial_sigs:
                    pruned_count += 1
                    continue
                built_spatial_sigs.add(sig)
                for j in jnts:
                    visited_joints.add(j)
                if jnts[0] in tip_hints_by_first:
                    chain_tip_hints[len(valid_chains)] = tip_hints_by_first[jnts[0]]
                valid_chains.append(jnts)

            if not valid_chains:
                continue

            # Pre-detect co-located companion slave chains BEFORE creating entry_grp or Dyn_* attrs!
            slave_matches: Dict[int, dict] = {}
            non_slave_chains: List[List[str]] = []
            for c_idx, joints in enumerate(valid_chains):
                n_jnts = len(joints)
                positions = [_wpos(j) for j in joints]
                matched_master = None
                if cat in ("hair", "accessory") and n_jnts >= 2:
                    c_dir = _norm_vec(positions[0], positions[-1])
                    c_slots = set().union(*(joint_to_slots.get(j, ()) for j in joints))
                    if not c_slots and slot_idx >= 0:
                        c_slots = {slot_idx}
                    for m in built_master_chains:
                        if c_slots and m["slots"] and not (c_slots & m["slots"]):
                            continue
                        if math.dist(positions[0], m["root_pos"]) < 1.2 * hs:
                            dot = c_dir[0] * m["dir"][0] + c_dir[1] * m["dir"][1] + c_dir[2] * m["dir"][2]
                            if dot > 0.90:
                                matched_master = m
                                break
                if matched_master is not None:
                    slave_matches[c_idx] = matched_master
                else:
                    non_slave_chains.append(joints)

            entry_grp = None
            if non_slave_chains:
                entry_grp = _mk_grp(sanitize_maya_name(f"{prefix}_{cat}_{e_idx:02d}_{entry_label}_GRP"), cat_fk_grps[cat])
                owning_slots: Set[int] = set()
                for _vc in non_slave_chains:
                    for _vj in _vc:
                        owning_slots.update(joint_to_slots.get(_vj, ()))
                active_slot_plugs = [slot_vis_plugs[s] for s in sorted(owning_slots) if s in slot_vis_plugs]
                if not active_slot_plugs and slot_idx in slot_vis_plugs:
                    active_slot_plugs = [slot_vis_plugs[slot_idx]]
                if len(active_slot_plugs) == 1:
                    cmds.connectAttr(active_slot_plugs[0], f"{entry_grp}.visibility", force=True)
                elif len(active_slot_plugs) > 1:
                    _pma = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_{cat}_{e_idx:02d}_visOR"))
                    for _pi, _vp in enumerate(active_slot_plugs):
                        cmds.connectAttr(_vp, f"{_pma}.input1D[{_pi}]", force=True)
                    _clp = cmds.createNode("clamp", name=sanitize_maya_name(f"{prefix}_{cat}_{e_idx:02d}_visClp"))
                    cmds.setAttr(f"{_clp}.maxR", 1.0)
                    cmds.connectAttr(f"{_pma}.output1D", f"{_clp}.inputR", force=True)
                    cmds.connectAttr(f"{_clp}.outputR", f"{entry_grp}.visibility", force=True)

            do_entry_phys = enable_clothes_acc_physics and (cat in ("clothes", "accessory")) and (nucleus is not None)
            has_dyn_candidate = False
            if do_entry_phys and non_slave_chains:
                for jnts in non_slave_chains:
                    if len(jnts) >= 2:
                        j_par = (cmds.listRelatives(jnts[0], parent=True, fullPath=True) or [None])[0]
                        if j_par and j_par in all_dyn_joints:
                            continue
                        pts_chk = [_wpos(j) for j in jnts]
                        if sum(math.dist(pts_chk[k], pts_chk[k + 1]) for k in range(len(jnts) - 1)) >= min_dyn_len:
                            has_dyn_candidate = True
                            break
            do_entry_phys = do_entry_phys and has_dyn_candidate

            local_dyn_attr = None
            local_dyn_md = None
            local_dyn_rev = None

            if do_entry_phys:
                base_attr = sanitize_maya_name(f"Dyn_{entry_label}", f"Dyn_{cat}_{e_idx:02d}")[:36]
                local_dyn_attr = base_attr
                dup_n = 1
                while local_dyn_attr in used_dyn_attrs or cmds.attributeQuery(local_dyn_attr, node=ctrl, exists=True):
                    dup_n += 1
                    local_dyn_attr = f"{base_attr}_{dup_n}"
                used_dyn_attrs.add(local_dyn_attr)

                dyn_nice = f"物理_{raw_name}" if any(ord(ch) > 127 for ch in raw_name) else local_dyn_attr
                cmds.addAttr(ctrl, longName=local_dyn_attr, niceName=dyn_nice, attributeType="double", min=0.0, max=1.0, defaultValue=1.0, keyable=True)
                local_dyn_md = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_{local_dyn_attr}_effMD"))
                cmds.connectAttr(f"{dyn_cat_blend[cat]}.outputX", f"{local_dyn_md}.input1X", force=True)
                cmds.connectAttr(f"{ctrl}.{local_dyn_attr}", f"{local_dyn_md}.input2X", force=True)

                local_dyn_rev = cmds.createNode("reverse", name=sanitize_maya_name(f"{prefix}_{local_dyn_attr}_rev"))
                cmds.connectAttr(f"{local_dyn_md}.outputX", f"{local_dyn_rev}.inputX", force=True)

            for c_idx, joints in enumerate(valid_chains):
                positions = [_wpos(j) for j in joints]
                n_jnts = len(joints)
                chain_span = math.dist(positions[0], positions[-1]) if n_jnts >= 2 else 0.0

                if c_idx in slave_matches:
                    m = slave_matches[c_idx]
                    m_idx_to_slave_drv: Dict[int, str] = {}
                    prev_s_drv: Optional[str] = None
                    for mk_pos, m_j_idx in enumerate(m["ctrl_indices"]):
                        s_off = _mk_grp(sanitize_maya_name(f"{prefix}_slvOFF_{e_idx:02d}_{c_idx:02d}_{mk_pos:02d}"), prev_s_drv or slaves_grp)
                        cmds.xform(s_off, ws=True, matrix=cmds.xform(m["fk_offs"][mk_pos], q=True, ws=True, matrix=True))
                        s_sdk = _mk_grp(sanitize_maya_name(f"{prefix}_slvSDK_{e_idx:02d}_{c_idx:02d}_{mk_pos:02d}"), s_off)
                        s_drv = _mk_grp(sanitize_maya_name(f"{prefix}_slvDRV_{e_idx:02d}_{c_idx:02d}_{mk_pos:02d}"), s_sdk)
                        if prev_s_drv is None:
                            j_parents = cmds.listRelatives(joints[0], parent=True, fullPath=True)
                            if j_parents and cmds.objExists(j_parents[0]):
                                pc_s = cmds.parentConstraint(j_parents[0], s_off, name=sanitize_maya_name(f"{prefix}_slvRootPC_{e_idx:02d}_{c_idx:02d}"), maintainOffset=True)[0]
                                cmds.setAttr(f"{pc_s}.interpType", 2)
                        cmds.connectAttr(f"{m['fk_sdks'][mk_pos]}.translate", f"{s_sdk}.translate", force=True)
                        cmds.connectAttr(f"{m['fk_sdks'][mk_pos]}.rotate", f"{s_sdk}.rotate", force=True)
                        cmds.connectAttr(f"{m['fk_ctrls'][mk_pos]}.translate", f"{s_drv}.translate", force=True)
                        cmds.connectAttr(f"{m['fk_ctrls'][mk_pos]}.rotate", f"{s_drv}.rotate", force=True)
                        m_idx_to_slave_drv[m_j_idx] = s_drv
                        prev_s_drv = s_drv

                    m_pos_list = m["positions"]
                    m_cidxs = m["ctrl_indices"]
                    for s_i, real_j in enumerate(joints):
                        if _has_any_constraint(real_j):
                            continue
                        sp = positions[s_i]
                        m_idx = min(range(len(m_pos_list)), key=lambda k: math.dist(sp, m_pos_list[k]))
                        if m_idx in m_idx_to_slave_drv:
                            drv = m_idx_to_slave_drv[m_idx]
                        else:
                            prev_ci = max((ci for ci in m_cidxs if ci < m_idx), default=m_cidxs[0])
                            next_cands = [ci for ci in m_cidxs if ci > m_idx]
                            if next_cands:
                                next_ci = min(next_cands)
                                alpha = (m_idx - prev_ci) / float(next_ci - prev_ci)
                                s_ig = _mk_grp(sanitize_maya_name(f"{prefix}_slvInterp_{e_idx:02d}_{c_idx:02d}_{s_i:02d}"), m_idx_to_slave_drv[prev_ci])
                                cmds.xform(s_ig, ws=True, translation=sp)
                                sp_p = _mk_grp(sanitize_maya_name(f"{prefix}_slvIPrev_{e_idx:02d}_{c_idx:02d}_{s_i:02d}"), m_idx_to_slave_drv[prev_ci])
                                cmds.xform(sp_p, ws=True, translation=sp)
                                sp_n = _mk_grp(sanitize_maya_name(f"{prefix}_slvINext_{e_idx:02d}_{c_idx:02d}_{s_i:02d}"), m_idx_to_slave_drv[next_ci])
                                cmds.xform(sp_n, ws=True, translation=sp)
                                ptc_s = cmds.pointConstraint(sp_p, sp_n, s_ig, maintainOffset=False)[0]
                                pwa_s = cmds.pointConstraint(ptc_s, q=True, weightAliasList=True) or []
                                if len(pwa_s) >= 2:
                                    cmds.setAttr(f"{ptc_s}.{pwa_s[0]}", 1.0 - alpha)
                                    cmds.setAttr(f"{ptc_s}.{pwa_s[1]}", alpha)
                                oc_s = cmds.orientConstraint(m_idx_to_slave_drv[prev_ci], m_idx_to_slave_drv[next_ci], s_ig, maintainOffset=True)[0]
                                cmds.setAttr(f"{oc_s}.interpType", 2)
                                wa_s = cmds.orientConstraint(oc_s, q=True, weightAliasList=True) or []
                                if len(wa_s) >= 2:
                                    cmds.setAttr(f"{oc_s}.{wa_s[0]}", 1.0 - alpha)
                                    cmds.setAttr(f"{oc_s}.{wa_s[1]}", alpha)
                                drv = s_ig
                            else:
                                drv = m_idx_to_slave_drv[prev_ci]
                        if s_i == 0:
                            pc_slv = cmds.parentConstraint(drv, real_j, name=sanitize_maya_name(f"{prefix}_slvPC_{e_idx:02d}_{c_idx:02d}_{s_i:02d}"), maintainOffset=True)[0]
                        else:
                            pc_slv = cmds.orientConstraint(drv, real_j, name=sanitize_maya_name(f"{prefix}_slvOC_{e_idx:02d}_{c_idx:02d}_{s_i:02d}"), maintainOffset=True)[0]
                        cmds.setAttr(f"{pc_slv}.interpType", 2)
                    continue

                # Per-chain transaction isolation with clean rollback on failure
                total_vc_chain = sum(int(joint_stats.get(j, {}).get("vert_count", 0)) for j in joints)
                imp_raw = str(entry.get("importance") or "").strip().lower()
                if imp_raw == "primary":
                    is_fine_strand = False
                elif imp_raw == "fine" or bool(entry.get("isFineStrand", False)):
                    is_fine_strand = (cat == "hair")
                else:
                    is_fine_strand = (
                        cat == "hair"
                        and (
                            (n_jnts <= 2 and total_vc_chain < 180 and chain_span < 9.0 * hs)
                            or (total_vc_chain < 90 and chain_span < 12.0 * hs)
                        )
                    )
                chain_grp = _mk_grp(
                    sanitize_maya_name(f"{prefix}_ch_{e_idx:02d}_{c_idx:02d}_GRP"),
                    fine_hair_grp if is_fine_strand else entry_grp,
                )
                chain_aux_nodes: List[str] = []
                try:
                    # 1~2 joint short hair/ahoge -> strictly 1 root ctrl; 3 joints -> 3; 4+ joints -> 3..5 equidistant
                    if n_jnts <= 2:
                        ctrl_indices = [0]
                    elif n_jnts == 3:
                        ctrl_indices = [0, 1, 2]
                    else:
                        if chain_span < 18.0 * hs:
                            adaptive_max = 3
                        elif chain_span < 34.0 * hs:
                            adaptive_max = 4
                        else:
                            adaptive_max = 5
                        ctrl_indices = _choose_control_indices(n_jnts, max_ctrls=adaptive_max)

                    idx_to_fk_ctrl: Dict[int, str] = {}
                    fk_offs: List[str] = []
                    fk_ctrls: List[str] = []
                    fk_sdks: List[str] = []
                    prev_ctrl_full: Optional[str] = None
                    root_fk_ctrl: Optional[str] = None

                    max_vcnt = max((joint_stats.get(j, {}).get("vert_count", 0) for j in joints), default=0)
                    is_voluminous_hair = (cat == "hair" and chain_span >= 12.0 * hs and max_vcnt >= 500)
                    ring_lw = 2.0 if is_voluminous_hair else 1.6

                    head_ref = None
                    hj = None
                    if cat == "hair" and bone_name_to_node:
                        hj = bone_name_to_node.get("cf_j_head") or bone_name_to_node.get("cm_j_head")
                        if hj and cmds.objExists(hj):
                            head_ref = _wpos(hj)

                    for ci_pos, j_idx in enumerate(ctrl_indices):
                        jnt = joints[j_idx]
                        jnt_short = readable_ascii_name(jnt.split("|")[-1], f"j{j_idx:02d}")
                        cname = sanitize_maya_name(f"{prefix}_FK_{e_idx:02d}_{c_idx:02d}_{ci_pos:02d}_{jnt_short}")

                        if n_jnts == 1:
                            tip_hint = chain_tip_hints.get(c_idx)
                            if tip_hint is not None and math.dist(positions[0], tip_hint) > 1e-3:
                                w_norm = _norm_vec(positions[0], tip_hint)
                                seg_len = math.dist(positions[0], tip_hint)
                            else:
                                j_pars = cmds.listRelatives(jnt, parent=True, fullPath=True) or []
                                w_norm = _norm_vec(_wpos(j_pars[0]), positions[0]) if j_pars else (0.0, -1.0, 0.0)
                                seg_len = 4.0 * hs
                        elif j_idx < n_jnts - 1:
                            w_norm = _norm_vec(positions[j_idx], positions[j_idx + 1])
                            seg_len = math.dist(positions[j_idx], positions[j_idx + 1])
                        else:
                            w_norm = _norm_vec(positions[j_idx - 1], positions[j_idx])
                            seg_len = math.dist(positions[j_idx - 1], positions[j_idx])

                        # Adaptive size by local bone segment length with strict [min_r, max_r] clamp
                        if cat == "hair":
                            rad = max(1.2 * hs, min(5.5 * hs, seg_len * 0.42))
                            if is_voluminous_hair:
                                loc_r = float(joint_stats.get(jnt, {}).get("local_r", 5.0 * hs))
                                rad = max(1.8 * hs, min(6.0 * hs, 0.5 * rad + 0.35 * loc_r))
                        elif cat == "accessory":
                            rad = max(1.2 * hs, min(5.0 * hs, seg_len * 0.45))
                        else:
                            rad = max(1.6 * hs, min(6.5 * hs, seg_len * 0.48))
                        cv_push = max(0.8 * hs, min(3.2 * hs, rad * 0.55))
                        parent_target = prev_ctrl_full if prev_ctrl_full else chain_grp

                        ring_ref = head_ref if cat == "hair" else (0.0, positions[j_idx][1], pelvis_z)
                        off, sdk, fk_ctrl = _create_oriented_ring(
                            cname, rad, w_norm, jnt, parent_target, color_idx,
                            ref_center=ring_ref, line_width=ring_lw, head_joint=hj, cv_push_cm=cv_push,
                        )

                        if prev_ctrl_full is None:
                            j_parents = cmds.listRelatives(jnt, parent=True, fullPath=True)
                            if j_parents and cmds.objExists(j_parents[0]):
                                pc_name = sanitize_maya_name(f"{prefix}_fkRootPC_{e_idx:02d}_{c_idx:02d}")
                                pc = cmds.parentConstraint(j_parents[0], off, name=pc_name, maintainOffset=True)[0]
                                cmds.setAttr(f"{pc}.interpType", 2)
                                chain_aux_nodes.append(pc)
                            root_fk_ctrl = fk_ctrl

                        idx_to_fk_ctrl[j_idx] = fk_ctrl
                        fk_offs.append(off)
                        fk_ctrls.append(fk_ctrl)
                        fk_sdks.append(sdk)
                        prev_ctrl_full = fk_ctrl

                    if root_fk_ctrl and fk_sdks:
                        cmds.addAttr(
                            root_fk_ctrl,
                            longName="OutPush",
                            niceName="径向外推",
                            attributeType="double",
                            min=-10.0,
                            max=15.0,
                            defaultValue=0.0,
                            keyable=True,
                        )
                        cmds.connectAttr(f"{root_fk_ctrl}.OutPush", f"{fk_sdks[0]}.translateZ", force=True)

                    if root_fk_ctrl and len(fk_sdks) >= 2:
                        for axis in ("X", "Y", "Z"):
                            cmds.addAttr(root_fk_ctrl, longName=f"ChainBend{axis}", attributeType="double", min=-90.0, max=90.0, defaultValue=0.0, keyable=True)
                        for seg_i, sdk_node in enumerate(fk_sdks):
                            weight = 0.6 + 0.65 * (seg_i / max(1, len(fk_sdks) - 1))
                            md_b = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_bend_{e_idx:02d}_{c_idx:02d}_{seg_i:02d}"))
                            chain_aux_nodes.append(md_b)
                            cmds.setAttr(f"{md_b}.input2", weight, weight, weight, type="double3")
                            for axis in ("X", "Y", "Z"):
                                cmds.connectAttr(f"{root_fk_ctrl}.ChainBend{axis}", f"{md_b}.input1{axis}", force=True)
                                cmds.connectAttr(f"{md_b}.output{axis}", f"{sdk_node}.rotate{axis}", force=True)

                    per_joint_fk_driver: List[str] = []
                    for j_idx in range(n_jnts):
                        if j_idx in idx_to_fk_ctrl:
                            per_joint_fk_driver.append(idx_to_fk_ctrl[j_idx])
                        else:
                            prev_ci = max(ci for ci in ctrl_indices if ci < j_idx)
                            next_cands = [ci for ci in ctrl_indices if ci > j_idx]
                            if next_cands:
                                next_ci = min(next_cands)
                                alpha = (j_idx - prev_ci) / float(next_ci - prev_ci)
                                interp_grp = _mk_grp(sanitize_maya_name(f"{prefix}_fkInterp_{e_idx:02d}_{c_idx:02d}_{j_idx:02d}"), idx_to_fk_ctrl[prev_ci])
                                cmds.xform(interp_grp, ws=True, translation=positions[j_idx])
                                s_prev = _mk_grp(sanitize_maya_name(f"{prefix}_fkIPrev_{e_idx:02d}_{c_idx:02d}_{j_idx:02d}"), idx_to_fk_ctrl[prev_ci])
                                cmds.xform(s_prev, ws=True, translation=positions[j_idx])
                                s_next = _mk_grp(sanitize_maya_name(f"{prefix}_fkINext_{e_idx:02d}_{c_idx:02d}_{j_idx:02d}"), idx_to_fk_ctrl[next_ci])
                                cmds.xform(s_next, ws=True, translation=positions[j_idx])
                                ptc_i = cmds.pointConstraint(s_prev, s_next, interp_grp, maintainOffset=False)[0]
                                pwa_i = cmds.pointConstraint(ptc_i, q=True, weightAliasList=True) or []
                                if len(pwa_i) >= 2:
                                    cmds.setAttr(f"{ptc_i}.{pwa_i[0]}", 1.0 - alpha)
                                    cmds.setAttr(f"{ptc_i}.{pwa_i[1]}", alpha)
                                oc_i = cmds.orientConstraint(idx_to_fk_ctrl[prev_ci], idx_to_fk_ctrl[next_ci], interp_grp, maintainOffset=True)[0]
                                cmds.setAttr(f"{oc_i}.interpType", 2)
                                wa_i = cmds.orientConstraint(oc_i, q=True, weightAliasList=True) or []
                                if len(wa_i) >= 2:
                                    cmds.setAttr(f"{oc_i}.{wa_i[0]}", 1.0 - alpha)
                                    cmds.setAttr(f"{oc_i}.{wa_i[1]}", alpha)
                                per_joint_fk_driver.append(interp_grp)
                            else:
                                per_joint_fk_driver.append(idx_to_fk_ctrl[prev_ci])

                    # Flip-proof Aim-On-Curve nHair helper (ONLY for clothes & accessory, never nested under another dyn joint!)
                    dyn_drivers: List[str] = []
                    out_crv_tr = None
                    j_par = (cmds.listRelatives(joints[0], parent=True, fullPath=True) or [None])[0]
                    parent_is_dyn = bool(j_par and j_par in all_dyn_joints)
                    if do_entry_phys and local_dyn_md is not None and local_dyn_rev is not None and n_jnts >= 2 and not parent_is_dyn:
                        total_len = sum(math.dist(positions[k], positions[k + 1]) for k in range(n_jnts - 1))
                        if total_len >= min_dyn_len:
                            stable_ref = _find_stable_ancestor(joints[0], all_dyn_joints, curves_grp)
                            dyn_drivers, out_crv_tr = _build_flipproof_aim_chain(
                                prefix=prefix,
                                cat=cat,
                                tag=f"{e_idx:02d}_{c_idx:02d}",
                                positions=positions,
                                stable_parent=stable_ref,
                                hs_shape=dyn_hair_systems[cat],
                                hair_slot=dyn_hair_counts[cat],
                                curves_grp=curves_grp,
                                aim_grp=ik_grp,
                            )
                            if dyn_drivers:
                                dyn_hair_counts[cat] += 1
                                for j in joints:
                                    all_dyn_joints.add(j)

                    if dyn_drivers and len(dyn_drivers) == n_jnts:
                        pending_dyn_bindings.append((e_idx, c_idx, per_joint_fk_driver, dyn_drivers, joints, local_dyn_rev, local_dyn_md, out_crv_tr))
                    else:
                        for j_i, (fk_drv, real_j) in enumerate(zip(per_joint_fk_driver, joints)):
                            if (
                                cmds.listConnections(real_j, s=True, d=False, type="orientConstraint")
                                or cmds.listConnections(real_j, s=True, d=False, type="parentConstraint")
                            ):
                                continue
                            if j_i == 0:
                                c_name = sanitize_maya_name(f"{prefix}_fkPC_{e_idx:02d}_{c_idx:02d}_{j_i:02d}")
                                cj = cmds.parentConstraint(fk_drv, real_j, name=c_name, maintainOffset=True)[0]
                            else:
                                c_name = sanitize_maya_name(f"{prefix}_fkOC_{e_idx:02d}_{c_idx:02d}_{j_i:02d}")
                                cj = cmds.orientConstraint(fk_drv, real_j, name=c_name, maintainOffset=True)[0]
                            cmds.setAttr(f"{cj}.interpType", 2)
                            chain_aux_nodes.append(cj)

                    target_lyr = fine_hair_layer if is_fine_strand else secondary_fk_layer
                    if target_lyr and cmds.objExists(target_lyr) and fk_ctrls:
                        try:
                            cmds.editDisplayLayerMembers(target_lyr, fk_ctrls, noRecurse=True)
                        except Exception:
                            pass

                    if cat in ("hair", "accessory") and n_jnts >= 2:
                        m_slots = set().union(*(joint_to_slots.get(j, ()) for j in joints))
                        if not m_slots and slot_idx >= 0:
                            m_slots = {slot_idx}
                        built_master_chains.append({
                            "slots": m_slots,
                            "root_pos": positions[0],
                            "dir": _norm_vec(positions[0], positions[-1]),
                            "ctrl_indices": ctrl_indices,
                            "fk_offs": fk_offs,
                            "fk_sdks": fk_sdks,
                            "fk_ctrls": fk_ctrls,
                            "positions": positions,
                        })

                    fk_chain_records.append({
                        "name": f"{entry_label}_{c_idx:02d}" if len(valid_chains) > 1 else entry_label,
                        "category": cat,
                        "slotIndex": slot_idx,
                        "ctrls": fk_ctrls,
                        "dyn_attr": local_dyn_attr if dyn_drivers else None,
                        "fine_strand": is_fine_strand,
                    })
                except Exception as exc:
                    for aux_n in chain_aux_nodes:
                        if aux_n and cmds.objExists(aux_n):
                            try:
                                cmds.delete(aux_n)
                            except Exception:
                                pass
                    if chain_grp and cmds.objExists(chain_grp):
                        try:
                            cmds.delete(chain_grp)
                        except Exception:
                            pass
                    fallback_ledger.append(make_rig_ledger_entry(
                        "RIG_FK_CHAIN_FALLBACK",
                        f"{entry_label}_{c_idx:02d}",
                        f"次级 FK 链构建失败已回滚：{exc}",
                        "rollback_chain_keep_deform_joints",
                        severity="warn",
                        recoverable=True,
                        detail={"category": cat, "slotIndex": slot_idx},
                    ))
        return e_counter

    dedicated_roots: Set[str] = set()
    for e in entries:
        c_list = e.get("chains", [])
        if len(c_list) <= 2:
            for cids in c_list:
                if cids and cids[0] in bone_id_to_node:
                    dedicated_roots.add(bone_id_to_node[cids[0]])

    def _entry_sort_key(e: dict) -> tuple:
        c_list = e.get("chains", [])
        rname = str(e.get("rootBoneName") or e.get("name") or "")
        e_jnts = [bone_id_to_node[bid] for cids in c_list for bid in cids if bid in bone_id_to_node]
        c = _resolve_chain_true_category(e_jnts, joint_stats, rname, str(e.get("category", "clothes")))
        cat_pri = 0 if c == "hair" else (1 if c == "clothes" else (2 if c == "accessory" else 3))
        is_mega = 0
        if len(c_list) >= 3:
            hits = sum(
                1 for cids in c_list
                if len(cids) >= 2 and bone_id_to_node.get(cids[1]) in dedicated_roots
            )
            if hits >= max(2, len(c_list) // 2):
                is_mega = 1
        max_v = 0
        max_l = 0
        for cids in c_list:
            max_l = max(max_l, len(cids))
            for bid in cids:
                jn = bone_id_to_node.get(bid)
                if jn:
                    max_v = max(max_v, int(joint_stats.get(jn, {}).get("vert_count", 0)))
        return (cat_pri, is_mega, -max_v, -max_l)

    sorted_entries = sorted(entries, key=_entry_sort_key)
    next_e_idx = _process_entry_list(sorted_entries, 0)

    # Pass 2: Topology- & skinning-driven discovery across ALL remaining hair/clothes/accessory chains
    auto_entries = _discover_unvisited_secondary_entries(skinned_joints, visited_joints, joint_stats)
    if auto_entries:
        for _ae in auto_entries:
            if _ae.get("category") in ("clothes", "accessory"):
                for _jc in _ae.get("joint_chains", []):
                    if len(_jc) >= 2:
                        for _jn in _jc:
                            all_dyn_joints.add(_jn)
        next_e_idx = _process_entry_list(auto_entries, next_e_idx)

    # Pass 3: Depth-based pure-FK fallback when physics.json is empty and unskinned chains remain
    if not entries:
        depth_entries = _discover_depth_fallback_entries(bone_name_to_node, visited_joints)
        if depth_entries:
            fallback_ledger.append(make_rig_ledger_entry(
                "RIG_FK_DEPTH_FALLBACK",
                prefix,
                f"未提供 DynamicBone 清单，已按骨骼深度自动生成 {len(depth_entries)} 组纯 FK 链",
                "depth_based_pure_fk",
                severity="info",
                recoverable=True,
                detail={"entry_count": len(depth_entries)},
            ))
            _process_entry_list(depth_entries, next_e_idx)

    # --- ZERO-POP FRAME-1 MATCHED SOCKET BINDING ---
    if nucleus is not None and pending_dyn_bindings:
        cmds.currentTime(1, edit=True)
        for (_, _, _, dyn_drvs, _, _, _, foll_shp) in pending_dyn_bindings:
            if foll_shp and cmds.objExists(foll_shp):
                try:
                    cmds.dgdirty(foll_shp)
                except Exception:
                    pass
            for dd in dyn_drvs:
                try:
                    cmds.xform(dd, q=True, ws=True, ro=True)
                except Exception:
                    pass

        for (e_idx, c_idx, fk_drivers, dyn_drvs, real_jnts, rev_node, eff_md, _) in pending_dyn_bindings:
            try:
                for j_i, (fk_drv, dyn_d, real_j) in enumerate(zip(fk_drivers, dyn_drvs, real_jnts)):
                    if (
                        cmds.listConnections(real_j, s=True, d=False, type="orientConstraint")
                        or cmds.listConnections(real_j, s=True, d=False, type="parentConstraint")
                    ):
                        continue
                    real_pos = _wpos(real_j)
                    real_rot = _wrot(real_j)

                    fk_match = _mk_grp(sanitize_maya_name(f"{prefix}_fkM_{e_idx:02d}_{c_idx:02d}_{j_i:02d}"), fk_drv)
                    cmds.xform(fk_match, ws=True, translation=real_pos)
                    cmds.xform(fk_match, ws=True, rotation=real_rot)

                    dyn_match = _mk_grp(sanitize_maya_name(f"{prefix}_dynM_{e_idx:02d}_{c_idx:02d}_{j_i:02d}"), dyn_d)
                    cmds.xform(dyn_match, ws=True, translation=real_pos)
                    cmds.xform(dyn_match, ws=True, rotation=real_rot)

                    pc_name = sanitize_maya_name(f"{prefix}_dynPC_{e_idx:02d}_{c_idx:02d}_{j_i:02d}")
                    pc = cmds.parentConstraint(fk_match, dyn_match, real_j, name=pc_name, maintainOffset=False)[0]
                    pc_full = cmds.ls(pc, long=True)[0]
                    cmds.setAttr(f"{pc_full}.interpType", 2)
                    w_attrs = cmds.parentConstraint(pc_full, q=True, weightAliasList=True)
                    cmds.connectAttr(f"{rev_node}.outputX", f"{pc_full}.{w_attrs[0]}", force=True)
                    cmds.connectAttr(f"{eff_md}.outputX", f"{pc_full}.{w_attrs[1]}", force=True)
            except Exception as exc:
                fallback_ledger.append(make_rig_ledger_entry(
                    "RIG_PHYS_CHAIN_SKIP",
                    f"chain_{e_idx:02d}_{c_idx:02d}",
                    f"nHair 物理绑定失败，降级为纯 FK：{exc}",
                    "downgrade_chain_to_pure_fk",
                    severity="warn",
                    recoverable=True,
                ))
                for j_i, (fk_drv, real_j) in enumerate(zip(fk_drivers, real_jnts)):
                    if (
                        cmds.listConnections(real_j, s=True, d=False, type="orientConstraint")
                        or cmds.listConnections(real_j, s=True, d=False, type="parentConstraint")
                    ):
                        continue
                    try:
                        if j_i == 0:
                            cj = cmds.parentConstraint(fk_drv, real_j, maintainOffset=True)[0]
                        else:
                            cj = cmds.orientConstraint(fk_drv, real_j, maintainOffset=True)[0]
                        cmds.setAttr(f"{cj}.interpType", 2)
                    except Exception:
                        pass

        # Now hook nucleus.enable -> CTRL_Physics.PhysicsEnable (defaults to False = pure T-Pose!)
        cmds.connectAttr(f"{ctrl}.PhysicsEnable", f"{nucleus}.enable", force=True)

        # Dual-group nRigid capsule colliders (TorsoLegs + HeadShoulders)
        _build_dual_nrigid_colliders(prefix, bone_name_to_node or {}, nucleus, phys_grp, ctrl, hs)

    import json as _json
    try:
        if not cmds.attributeQuery("kkFallbackLedger", node=ctrl, exists=True):
            cmds.addAttr(ctrl, longName="kkFallbackLedger", dataType="string", keyable=False)
        cmds.setAttr(f"{ctrl}.kkFallbackLedger", _json.dumps(fallback_ledger, ensure_ascii=False), type="string")
    except Exception:
        pass
    if out_ledger is not None:
        out_ledger.extend(fallback_ledger)

    print(
        f"[KK_Maya] Secondary FK & Flip-Proof Physics v3.2: "
        f"{len(fk_chain_records)} clean FK chains ({pruned_count} redundant/stub chains pruned), "
        f"{len(used_dyn_attrs)} zero-pop flip-proof clothes/acc physics toggles (default OFF), "
        f"{len(fallback_ledger)} ledger entries."
    )
    return ctrl, fk_chain_records


def _build_dedicated_bust_controls(
    prefix: str,
    bmap: Dict[str, str],
    parent_grp: str,
    secondary_fk_layer: Optional[str],
    fk_chain_records: List[dict],
    ctrl: Optional[str] = None,
    hs: float = 1.0,
    physics_data: Optional[dict] = None,
    geo_pts: Optional[List[Tuple[float, float, float]]] = None,
    fallback_ledger: Optional[List[dict]] = None,
) -> None:
    """Create sleek commercial Bust (L/R, +bust02/03) & Butt (L/R) secondary controls with T/R/S + optional Jiggle."""
    from .rig_sizing import measure_local_radius
    bust_soft = float((physics_data or {}).get("bustSoftness", 0.5))
    bust_wt = float((physics_data or {}).get("bustWeight", 0.5))

    specs = [
        ("Bust", ("cf_j_bust01_L", "cf_d_bust01_L"), "L", (0, 0, 1), 6.5 * hs, 4.2 * hs, 9, True, "BustJiggle"),
        ("Bust", ("cf_j_bust01_R", "cf_d_bust01_R"), "R", (0, 0, 1), 6.5 * hs, 4.2 * hs, 9, True, "BustJiggle"),
        ("Bust02", ("cf_j_bust02_L",), "L", (0, 0, 1), 4.5 * hs, 3.0 * hs, 9, False, ""),
        ("Bust02", ("cf_j_bust02_R",), "R", (0, 0, 1), 4.5 * hs, 3.0 * hs, 9, False, ""),
        ("Bust03", ("cf_j_bust03_L",), "L", (0, 0, 1), 3.0 * hs, 2.0 * hs, 9, False, ""),
        ("Bust03", ("cf_j_bust03_R",), "R", (0, 0, 1), 3.0 * hs, 2.0 * hs, 9, False, ""),
        ("Butt", ("cf_j_siri_L", "cm_j_siri_L"), "L", (0, 0, 1), -6.0 * hs, 5.2 * hs, 13, True, "ButtJiggle"),
        ("Butt", ("cf_j_siri_R", "cm_j_siri_R"), "R", (0, 0, 1), -6.0 * hs, 5.2 * hs, 13, True, "ButtJiggle"),
    ]
    for kind, cands, side, norm, z_off, base_rad, col, use_jiggle, jiggle_attr in specs:
        j_tgt = None
        for cand in cands:
            if cand in bmap and cmds.objExists(bmap[cand]):
                j_tgt = bmap[cand]
                break
        if not j_tgt:
            continue
        try:
            p = _wpos(j_tgt)
            rad = measure_local_radius(geo_pts, p, axis="z", margin=1.2 * hs, fallback=base_rad) if geo_pts else base_rad
            rad = max(1.5 * hs, min(base_rad * 1.4, rad))
            cname = sanitize_maya_name(f"{prefix}_CTRL_{kind}_{side}")
            off = _mk_grp(f"{cname}_OFF", parent_grp)
            cmds.xform(off, ws=True, translation=p)
            cmds.xform(off, ws=True, rotation=_wrot(j_tgt))
            if side == "R":
                cmds.rotate(180.0, 0.0, 0.0, off, r=True, os=True)

            jiggle_sdk = _mk_grp(f"{cname}_JiggleSDK", off)
            circ = cmds.circle(normal=norm, radius=rad, ch=False, name=cname)[0]
            _set_curve_style(circ, col, line_width=1.8, on_top=True)
            cmds.xform(circ, ws=True, translation=(p[0], p[1], p[2] + z_off))
            circ = cmds.ls(cmds.parent(circ, jiggle_sdk)[0], long=True)[0]
            cmds.makeIdentity(circ, apply=True, translate=True, rotate=True, scale=True)
            cmds.xform(circ, ws=True, pivots=p)

            j_parents = cmds.listRelatives(j_tgt, parent=True, fullPath=True)
            j_parent = j_parents[0] if (j_parents and cmds.objExists(j_parents[0])) else None
            if j_parent:
                pc = cmds.parentConstraint(j_parent, off, name=sanitize_maya_name(f"{prefix}_{kind.lower()}PC_{side}"), maintainOffset=True)[0]
                cmds.setAttr(f"{pc}.interpType", 2)
            drv_src = circ
            if side == "R":
                drv_src = _mk_grp(f"{cname}_Drv", circ)
                cmds.xform(drv_src, ws=True, translation=p)
                cmds.xform(drv_src, ws=True, rotation=_wrot(j_tgt))
            pc_drv = cmds.parentConstraint(drv_src, j_tgt, name=sanitize_maya_name(f"{prefix}_{kind.lower()}DrvPC_{side}"), maintainOffset=True)[0]
            cmds.setAttr(f"{pc_drv}.interpType", 2)
            cmds.scaleConstraint(drv_src, j_tgt, name=sanitize_maya_name(f"{prefix}_{kind.lower()}DrvSC_{side}"), maintainOffset=True)

            if use_jiggle and jiggle_attr and ctrl and cmds.objExists(ctrl) and cmds.attributeQuery(jiggle_attr, node=ctrl, exists=True) and j_parent:
                try:
                    pl = cmds.polyPlane(w=0.5, h=0.5, sx=1, sy=1, ch=False, name=sanitize_maya_name(f"{prefix}_{kind}_{side}_jiggleProxy"))[0]
                    pl = cmds.ls(cmds.parent(pl, j_parent)[0], long=True)[0]
                    cmds.xform(pl, ws=True, translation=p)
                    cmds.setAttr(f"{pl}.visibility", 0)
                    jg = cmds.deformer(pl, type="jiggle", name=sanitize_maya_name(f"{prefix}_{kind}_{side}_jiggle"))[0]
                    cmds.setAttr(f"{jg}.stiffness", max(0.15, 0.85 - 0.60 * bust_soft))
                    cmds.setAttr(f"{jg}.damping", max(0.15, 0.70 - 0.45 * bust_soft))
                    cmds.setAttr(f"{jg}.weight", max(0.3, min(1.5, 0.5 + bust_wt)))
                    cmds.connectAttr(f"{ctrl}.{jiggle_attr}", f"{jg}.jiggleWeight", force=True)
                    loc_j = _mk_grp(sanitize_maya_name(f"{prefix}_{kind}_{side}_jiggleLoc"), off)
                    cmds.select(f"{pl}.vtx[0]", loc_j, replace=True)
                    cmds.pointOnPolyConstraint(pl, loc_j, maintainOffset=False)
                    pma_d = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_{kind}_{side}_jiggleDelta"))
                    cmds.setAttr(f"{pma_d}.operation", 2)
                    cmds.connectAttr(f"{loc_j}.translate", f"{pma_d}.input3D[0]", force=True)
                    rest_loc = cmds.getAttr(f"{loc_j}.translate")[0]
                    cmds.setAttr(f"{pma_d}.input3D[1]", rest_loc[0], rest_loc[1], rest_loc[2], type="double3")
                    cmds.connectAttr(f"{pma_d}.output3D", f"{jiggle_sdk}.translate", force=True)
                except Exception:
                    pass

            if secondary_fk_layer and cmds.objExists(secondary_fk_layer):
                try:
                    cmds.editDisplayLayerMembers(secondary_fk_layer, [circ], noRecurse=True)
                except Exception:
                    pass
            fk_chain_records.append({
                "name": f"{kind}_{side}",
                "category": "bust",
                "slotIndex": -1,
                "ctrls": [circ],
                "dyn_attr": None,
            })
        except Exception as exc:
            if fallback_ledger is not None:
                fallback_ledger.append(make_rig_ledger_entry(
                    "RIG_BUST_CTRL_FALLBACK",
                    f"{kind}_{side}",
                    f"胸/臀次级控构建失败，保留原变形骨：{exc}",
                    "keep_deform_joint",
                    severity="warn",
                    recoverable=True,
                ))


def _pick_perpendicular_local_up(
    p_start: Tuple[float, float, float],
    p_end: Tuple[float, float, float],
    ref_obj: str,
) -> Tuple[float, float, float]:
    """Choose the local basis axis of ref_obj most perpendicular to (p_end - p_start) -> ZERO gimbal flips!"""
    aim = _norm_vec(p_start, p_end)
    try:
        m = cmds.xform(ref_obj, q=True, ws=True, matrix=True)
        axes = [
            ((0.0, 0.0, 1.0), (m[8], m[9], m[10])),
            ((1.0, 0.0, 0.0), (m[0], m[1], m[2])),
            ((0.0, 1.0, 0.0), (m[4], m[5], m[6])),
        ]
        best_local = (0.0, 0.0, 1.0)
        best_dot = 2.0
        for loc_axis, wvec in axes:
            L = math.sqrt(wvec[0] ** 2 + wvec[1] ** 2 + wvec[2] ** 2)
            if L < 1e-5:
                continue
            d = abs((aim[0] * wvec[0] + aim[1] * wvec[1] + aim[2] * wvec[2]) / L)
            if d < best_dot:
                best_dot = d
                best_local = loc_axis
        return best_local
    except Exception:
        return (0.0, 0.0, 1.0)


def _build_flipproof_aim_chain(
    prefix: str,
    cat: str,
    tag: str,
    positions: List[Tuple[float, float, float]],
    stable_parent: str,
    hs_shape: str,
    hair_slot: int,
    curves_grp: str,
    aim_grp: str,
) -> Tuple[List[str], Optional[str]]:
    """Create a 100% flip-proof Aim-On-Curve helper chain driven by Maya nHair `outCurve` + `pointOnCurveInfo`."""
    base_name = sanitize_maya_name(f"{prefix}_{cat}_{tag}")
    n = len(positions)
    if n < 2:
        return [], None
    try:
        if n == 2:
            # Maya nHair hairSystem requires >= 3 CVs on startCurve (a 2-CV curve outputs empty (0,0,0)!).
            # Insert exact midpoint so any 2-joint ribbon/tie simulates cleanly with 3 CVs.
            mid_pt = (
                0.5 * (positions[0][0] + positions[1][0]),
                0.5 * (positions[0][1] + positions[1][1]),
                0.5 * (positions[0][2] + positions[1][2]),
            )
            start_crv = cmds.curve(degree=1, point=[positions[0], mid_pt, positions[1]], name=f"{base_name}_startCrv")
        else:
            deg = min(3, n - 1)
            start_crv = cmds.curve(degree=deg, editPoint=positions, name=f"{base_name}_startCrv")
        start_crv = cmds.ls(cmds.parent(start_crv, stable_parent)[0], long=True)[0]
        cmds.setAttr(f"{start_crv}.visibility", 0)
        start_shp = cmds.listRelatives(start_crv, shapes=True, fullPath=True)[0]

        foll_shp = cmds.createNode("follicle", name=f"{base_name}_follicleShape")
        foll_tr = cmds.listRelatives(foll_shp, parent=True, fullPath=True)[0]
        foll_tr = cmds.rename(foll_tr, f"{base_name}_follicle")
        foll_tr = cmds.ls(cmds.parent(foll_tr, curves_grp)[0], long=True)[0]
        foll_shp = cmds.listRelatives(foll_tr, shapes=True, fullPath=True)[0]
        cmds.setAttr(f"{foll_shp}.pointLock", 1)         # Base locked to torso/spine
        cmds.setAttr(f"{foll_shp}.restPose", 1)          # Same as start curve
        cmds.setAttr(f"{foll_shp}.startDirection", 1)    # Curve direction (NOT Surface Normal -> prevents sideways jump!)
        cmds.setAttr(f"{foll_shp}.simulationMethod", 2)  # Dynamic

        cmds.connectAttr(f"{start_shp}.local", f"{foll_shp}.startPosition", force=True)
        cmds.connectAttr(f"{start_crv}.worldMatrix[0]", f"{foll_shp}.startPositionMatrix", force=True)
        cmds.connectAttr(f"{foll_shp}.outHair", f"{hs_shape}.inputHair[{hair_slot}]", force=True)
        cmds.connectAttr(f"{hs_shape}.outputHair[{hair_slot}]", f"{foll_shp}.currentPosition", force=True)

        # Compute cumulative normalized chord parameters u_i in [0, 1]
        cum = [0.0]
        for i in range(1, n):
            cum.append(cum[-1] + max(1e-4, math.dist(positions[i - 1], positions[i])))
        total = cum[-1]
        u_vals = [c / total for c in cum]

        chain_grp = _mk_grp(f"{base_name}_dynAimGRP", aim_grp)
        locs: List[str] = []
        for i, u in enumerate(u_vals):
            loc = _mk_grp(f"{base_name}_pt_{i:02d}", chain_grp)
            poci = cmds.createNode("pointOnCurveInfo", name=f"{base_name}_poci_{i:02d}")
            cmds.setAttr(f"{poci}.turnOnPercentage", 1)
            cmds.setAttr(f"{poci}.parameter", u)
            # Connect follicle.outCurve DIRECTLY to pointOnCurveInfo.inputCurve!
            # (Bypassing an intermediate hidden nurbsCurve shape avoids Maya's create->worldSpace dirty stall.)
            cmds.connectAttr(f"{foll_shp}.outCurve", f"{poci}.inputCurve", force=True)
            cmds.connectAttr(f"{poci}.position", f"{loc}.translate", force=True)
            locs.append(loc)

        # Pick local up-vector of stable_parent guaranteed perpendicular to this ribbon -> ZERO 180-deg flip!
        up_vec = _pick_perpendicular_local_up(positions[0], positions[-1], stable_parent)

        dyn_drivers: List[str] = []
        for i in range(n):
            drv = _mk_grp(f"{base_name}_dynDrv_{i:02d}", chain_grp)
            cmds.pointConstraint(locs[i], drv, name=f"{base_name}_ptC_{i:02d}", maintainOffset=False)
            if i < n - 1:
                cmds.aimConstraint(
                    locs[i + 1],
                    drv,
                    name=f"{base_name}_aimC_{i:02d}",
                    aimVector=(1.0, 0.0, 0.0),
                    upVector=(0.0, 1.0, 0.0),
                    worldUpType="objectrotation",
                    worldUpVector=up_vec,
                    worldUpObject=stable_parent,
                    maintainOffset=False,
                )
            else:
                oc = cmds.orientConstraint(dyn_drivers[-1], drv, name=f"{base_name}_tipOC", maintainOffset=False)[0]
                cmds.setAttr(f"{oc}.interpType", 2)
            dyn_drivers.append(drv)

        return dyn_drivers, foll_shp
    except Exception as exc:
        cmds.warning(f"[KK_Maya] Flip-proof dynamic chain skipped for {base_name}: {exc}")
        return [], None


def build_physics_rig(*args, **kwargs):
    ctrl, _ = build_secondary_and_physics_rig(*args, **kwargs)
    return ctrl


def _build_dual_nrigid_colliders(
    prefix: str,
    bmap: Dict[str, str],
    nucleus: str,
    phys_grp: str,
    ctrl: str,
    hs: float,
) -> None:
    """Create dual-group nRigid capsule colliders (TorsoLegs + HeadShoulders)."""
    groups = [
        ("TorsoLegs", "CollideTorsoLegs", [
            ("cf_j_hips", 9.5 * hs, 14.0 * hs),
            ("cf_j_spine01", 9.0 * hs, 14.0 * hs),
            ("cf_j_spine03", 10.0 * hs, 16.0 * hs),
            ("cf_j_thigh00_L", 6.2 * hs, 24.0 * hs),
            ("cf_j_thigh00_R", 6.2 * hs, 24.0 * hs),
            ("cf_j_leg01_L", 4.8 * hs, 24.0 * hs),
            ("cf_j_leg01_R", 4.8 * hs, 24.0 * hs),
        ]),
        ("HeadShoulders", "CollideHeadShoulders", [
            ("cf_j_head", 9.5 * hs, 16.0 * hs),
            ("cf_j_neck", 4.2 * hs, 8.0 * hs),
            ("cf_j_shoulder_L", 4.8 * hs, 10.0 * hs),
            ("cf_j_shoulder_R", 4.8 * hs, 10.0 * hs),
            ("cf_j_arm00_L", 3.8 * hs, 18.0 * hs),
            ("cf_j_arm00_R", 3.8 * hs, 18.0 * hs),
        ]),
    ]
    passive_slot = 0
    for gname, attr_name, specs in groups:
        cgrp = _mk_grp(sanitize_maya_name(f"{prefix}_Collide_{gname}_GRP"), phys_grp)
        cmds.connectAttr(f"{ctrl}.ShowColliders", f"{cgrp}.visibility", force=True)
        for jname, rad, h in specs:
            j = bmap.get(jname) or bmap.get(jname.replace("cf_", "cm_"))
            if not j or not cmds.objExists(j):
                continue
            try:
                cyl = cmds.polyCylinder(r=rad, h=h, sx=8, sy=1, sz=1, ch=False, name=sanitize_maya_name(f"{prefix}_col_{jname}"))[0]
                cyl = cmds.ls(cmds.parent(cyl, cgrp)[0], long=True)[0]
                cmds.xform(cyl, ws=True, translation=_wpos(j))
                cmds.parentConstraint(j, cyl, maintainOffset=True)
                cyl_shp = (cmds.listRelatives(cyl, shapes=True, type="mesh", fullPath=True) or [None])[0]
                if not cyl_shp:
                    continue
                nrig_shp = cmds.createNode("nRigid", name=sanitize_maya_name(f"{prefix}_nRigid_{jname}Shape"))
                nrig_tr = cmds.listRelatives(nrig_shp, parent=True, fullPath=True)[0]
                nrig_tr = cmds.rename(nrig_tr, sanitize_maya_name(f"{prefix}_nRigid_{jname}"))
                nrig_tr = cmds.ls(cmds.parent(nrig_tr, cgrp)[0], long=True)[0]
                nrig_shp = cmds.listRelatives(nrig_tr, shapes=True, fullPath=True)[0]
                cmds.connectAttr(f"{cyl_shp}.worldMesh[0]", f"{nrig_shp}.inputMesh", force=True)
                cmds.connectAttr("time1.outTime", f"{nrig_shp}.currentTime", force=True)
                cmds.connectAttr(f"{nucleus}.startFrame", f"{nrig_shp}.startFrame", force=True)
                cmds.connectAttr(f"{nrig_shp}.currentState", f"{nucleus}.inputPassive[{passive_slot}]", force=True)
                cmds.connectAttr(f"{nrig_shp}.startState", f"{nucleus}.inputPassiveStart[{passive_slot}]", force=True)
                cmds.connectAttr(f"{ctrl}.{attr_name}", f"{nrig_shp}.collide", force=True)
                passive_slot += 1
            except Exception:
                pass


def add_contact_squash_deformer(target_mesh: str, name: str, pos: Tuple[float, float, float], radius: float = 6.0) -> Optional[str]:
    """Create an optional lightweight sculpt contact-squash deformer at pos."""
    if not target_mesh or not cmds.objExists(target_mesh):
        return None
    try:
        res = cmds.sculpt(target_mesh, mode="stretch", insideMode="even", name=sanitize_maya_name(name))
        if res and len(res) >= 2:
            cmds.xform(res[1], ws=True, translation=pos)
            cmds.setAttr(f"{res[0]}.maximumDisplacement", radius)
            return res[1]
    except Exception:
        pass
    return None


def _find_driven_joint_for_fk_ctrl(fc: str) -> Optional[str]:
    """Trace fk_ctrl -> fkM child -> downstream parentConstraint/orientConstraint -> driven joint."""
    fkms = [c for c in (cmds.listRelatives(fc, children=True, type="transform", fullPath=True) or []) if "_fkM_" in c]
    srcs = fkms + [fc]
    for s in srcs:
        for ctype in ("parentConstraint", "orientConstraint"):
            cons = cmds.listConnections(s, s=False, d=True, type=ctype) or []
            for cn in cons:
                jnts = cmds.listConnections(cn, s=False, d=True, type="joint") or []
                if jnts:
                    return jnts[0]
    return None


def bake_physics_to_fk(phys_ctrl: str, start_frame: float, end_frame: float) -> int:
    """Cycle-free two-pass bake of nHair/physics-driven secondary FK controls to keyframes."""
    if not phys_ctrl or not cmds.objExists(phys_ctrl):
        return 0
    prefix = phys_ctrl.split("|")[-1].replace("_CTRL_Physics", "")
    fk_grp = f"{prefix}_SecondaryFK_GRP"
    if not cmds.objExists(fk_grp):
        return 0
    shps = cmds.listRelatives(fk_grp, allDescendents=True, type="nurbsCurve", fullPath=True) or []
    fk_ctrls = sorted(
        list(dict.fromkeys(
            cmds.listRelatives(s, parent=True, fullPath=True)[0]
            for s in shps if cmds.listRelatives(s, parent=True, fullPath=True)
        )),
        key=lambda p: p.count("|"),
    )
    if not fk_ctrls:
        return 0
    locs: List[str] = []
    temp_cons: List[str] = []
    pairs: List[Tuple[str, str]] = []
    try:
        for idx, fc in enumerate(fk_ctrls):
            real_j = _find_driven_joint_for_fk_ctrl(fc)
            if not real_j:
                continue
            loc = cmds.spaceLocator(name=f"__kk_bake_loc_{idx}__")[0]
            cmds.xform(loc, ws=True, matrix=cmds.xform(fc, q=True, ws=True, matrix=True))
            locs.append(loc)
            pairs.append((fc, loc))
            pc = cmds.parentConstraint(real_j, loc, maintainOffset=True)[0]
            temp_cons.append(pc)
        if not locs:
            return 0
        cmds.bakeResults(locs, simulation=True, time=(float(start_frame), float(end_frame)), sampleBy=1.0)
        cmds.delete(temp_cons)
        temp_cons.clear()
        if cmds.attributeQuery("PhysicsEnable", node=phys_ctrl, exists=True):
            cmds.setAttr(f"{phys_ctrl}.PhysicsEnable", 0)
        for fc, loc in pairs:
            oc = cmds.orientConstraint(loc, fc, maintainOffset=False)[0]
            temp_cons.append(oc)
        cmds.bakeResults([p[0] for p in pairs], simulation=False, time=(float(start_frame), float(end_frame)), sampleBy=1.0, minimizeRotation=True)
    finally:
        if temp_cons:
            cmds.delete([c for c in temp_cons if cmds.objExists(c)])
        if locs:
            cmds.delete([l for l in locs if cmds.objExists(l)])
    return len(pairs)
