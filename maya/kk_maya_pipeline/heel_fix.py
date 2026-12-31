"""High-heel auto-detection, anti-tearing skin guard, and reversible floor-grounding for KK_Maya_Pipeline.

v5.0.2:
- Prefers manifest heelMeta (KK_Stiletto static angles: heelPitchDeg + toeCounterDeg, NO game height).
- Grounds via {prefix}_Main.HeelHeightOffset -> {prefix}_Main_HeelLift_GRP.translateY; NEVER modifies
  {prefix}_Main.translateY so all 3 concentric ground rings stay flat at Y=0.
- Reversible toeCounterDeg wiring on both IK (toeTapDrv) and FK (FKToes_HeelToe) with cycles==0.
- Cleans/hides any purple ikHandle/guide artifacts exposed during heel_fix.
"""

from __future__ import annotations

import json
import math
from typing import Dict, List, Optional, Tuple

import maya.api.OpenMaya as om2
import maya.cmds as cmds


def _split_ns_prefix(prefix: str) -> Tuple[str, str]:
    p = str(prefix or "").strip()
    if ":" in p:
        ns, bare = p.rsplit(":", 1)
        return ns, bare
    return "", p


def _node_name(prefix: str, suffix: str) -> str:
    ns, bare = _split_ns_prefix(prefix)
    base = f"{bare}_{suffix}" if bare else suffix
    return f"{ns}:{base}" if ns else base


def _find_node(prefix: str, suffix: str) -> Optional[str]:
    cand = _node_name(prefix, suffix)
    hits = cmds.ls(cand, type="transform", long=True) or []
    if hits:
        return hits[0]
    return cand if cmds.objExists(cand) else None


def _visible_shoe_transforms(prefix: str) -> List[str]:
    outfits_grp = _find_node(prefix, "Outfits_GRP")
    if not outfits_grp:
        return []
    out: List[str] = []
    for tr in cmds.listRelatives(outfits_grp, allDescendents=True, type="transform", fullPath=True) or []:
        low = tr.lower()
        if ("shoe" not in low) or ("_half" in low):
            continue
        shps = [
            s for s in (cmds.listRelatives(tr, shapes=True, type="mesh", fullPath=True) or [])
            if not cmds.getAttr(f"{s}.intermediateObject")
        ]
        if not shps:
            continue
        cur = tr
        vis = True
        while cur and cur != outfits_grp:
            if cmds.attributeQuery("visibility", node=cur, exists=True) and not cmds.getAttr(f"{cur}.visibility"):
                vis = False
                break
            pars = cmds.listRelatives(cur, parent=True, fullPath=True) or []
            cur = pars[0] if pars else ""
        if vis:
            out.append(tr)
    return out


def measure_active_shoes_sole_y(prefix: str) -> Tuple[Optional[float], Optional[float], Optional[float]]:
    """Return (min_y_overall, heel_min_y, toe_min_y) of currently deformed visible shoe meshes."""
    shoes = _visible_shoe_transforms(prefix)
    if not shoes:
        return None, None, None
    pts_all: List[Tuple[float, float, float]] = []
    for tr in shoes:
        shps = [
            s for s in (cmds.listRelatives(tr, shapes=True, type="mesh", fullPath=True) or [])
            if not cmds.getAttr(f"{s}.intermediateObject")
        ]
        if not shps:
            continue
        sel = om2.MSelectionList()
        sel.add(shps[0])
        fn = om2.MFnMesh(sel.getDagPath(0))
        for p in fn.getPoints(om2.MSpace.kWorld):
            pts_all.append((float(p.x), float(p.y), float(p.z)))
    if not pts_all:
        return None, None, None
    side = [p for p in pts_all if p[0] > 0.0] or pts_all
    zmin = min(p[2] for p in side)
    zmax = max(p[2] for p in side)
    zspan = max(1e-4, zmax - zmin)
    back = [p for p in side if p[2] <= zmin + 0.35 * zspan]
    front = [p for p in side if p[2] >= zmin + 0.65 * zspan]
    min_y = min(p[1] for p in pts_all)
    heel_y = min(p[1] for p in back) if back else min_y
    toe_y = min(p[1] for p in front) if front else min_y
    return min_y, heel_y, toe_y


def _measure_foot_fallback_min_y(prefix: str) -> Optional[float]:
    """Fallback min_y when no visible shoe mesh exists (e.g. barefoot)."""
    ns, _ = _split_ns_prefix(prefix)
    pts_y: List[float] = []
    for jn in ("cf_j_foot_L", "cf_j_foot_R", "cf_j_toes_L", "cf_j_toes_R"):
        cand = f"{ns}:{jn}" if ns else jn
        hits = cmds.ls(cand, f"*:{jn}", type="joint", long=True) or []
        if hits:
            p = cmds.xform(hits[0], q=True, ws=True, translation=True)
            pts_y.append(float(p[1]))
    return min(pts_y) if pts_y else None


def _read_slot_heel_meta_from_root(prefix: str) -> Optional[dict]:
    """Read active outfit slot's heelMeta from {prefix}_ROOT.kkHeelMetaBySlot if stored."""
    root = _find_node(prefix, "ROOT")
    if not root or not cmds.attributeQuery("kkHeelMetaBySlot", node=root, exists=True):
        return None
    try:
        raw = str(cmds.getAttr(f"{root}.kkHeelMetaBySlot") or "").strip()
        if not raw:
            return None
        by_slot = json.loads(raw)
        if not isinstance(by_slot, dict) or not by_slot:
            return None
        slot_key = "0"
        outfit_ctrl = _find_node(prefix, "CTRL_Outfit")
        if outfit_ctrl and cmds.attributeQuery("OutfitSlot", node=outfit_ctrl, exists=True):
            slot_key = str(int(cmds.getAttr(f"{outfit_ctrl}.OutfitSlot")))
        if slot_key in by_slot and isinstance(by_slot[slot_key], dict):
            return by_slot[slot_key]
        first_k = sorted(by_slot.keys())[0]
        return by_slot[first_k] if isinstance(by_slot[first_k], dict) else None
    except Exception:
        return None


def detect_heel_meta_from_scene(prefix: str, manifest_heel_meta: Optional[dict] = None) -> dict:
    """Detect high-heel metadata: prefer Stiletto/manifest heelMeta, fallback to Maya shoe geometry."""
    if not isinstance(manifest_heel_meta, dict):
        manifest_heel_meta = _read_slot_heel_meta_from_root(prefix)

    if isinstance(manifest_heel_meta, dict) and "isHighHeel" in manifest_heel_meta:
        src = str(manifest_heel_meta.get("source", "") or "").lower()
        if src == "stiletto" or ("soleSlopeDeg" in manifest_heel_meta):
            out = dict(manifest_heel_meta)
            out.setdefault("hasShoes", True)
            out.setdefault("heelPitchDeg", 0.0)
            out.setdefault("toeCounterDeg", 0.0)
            out.setdefault("soleSlopeDeg", abs(float(out.get("heelPitchDeg", 0.0))))
            return out

    shoes = _visible_shoe_transforms(prefix)
    if not shoes:
        return {
            "hasShoes": False, "isHighHeel": False, "source": "none",
            "heelPitchDeg": 0.0, "toeCounterDeg": 0.0, "soleSlopeDeg": 0.0, "heelDropCm": 0.0,
        }

    pts_all: List[Tuple[float, float, float]] = []
    for tr in shoes:
        shps = [
            s for s in (cmds.listRelatives(tr, shapes=True, type="mesh", fullPath=True) or [])
            if not cmds.getAttr(f"{s}.intermediateObject")
        ]
        if not shps:
            continue
        sel = om2.MSelectionList()
        sel.add(shps[0])
        fn = om2.MFnMesh(sel.getDagPath(0))
        for p in fn.getPoints(om2.MSpace.kWorld):
            pts_all.append((float(p.x), float(p.y), float(p.z)))
    if not pts_all:
        return {
            "hasShoes": False, "isHighHeel": False, "source": "none",
            "heelPitchDeg": 0.0, "toeCounterDeg": 0.0, "soleSlopeDeg": 0.0, "heelDropCm": 0.0,
        }

    side = [p for p in pts_all if p[0] > 0.0] or pts_all
    zmin = min(p[2] for p in side)
    zmax = max(p[2] for p in side)
    zspan = max(1e-4, zmax - zmin)
    back = [p for p in side if p[2] <= zmin + 0.35 * zspan]
    front = [p for p in side if p[2] >= zmin + 0.65 * zspan]
    b_min = min(back, key=lambda p: p[1]) if back else (0.0, 0.0, zmin)
    f_min = min(front, key=lambda p: p[1]) if front else (0.0, 0.0, zmax)
    drop_cm = float(f_min[1] - b_min[1])
    slope_deg = math.degrees(math.atan2(drop_cm, max(1.0, float(f_min[2] - b_min[2]))))
    is_hh = (slope_deg >= 8.0 and drop_cm >= 1.5)
    pitch = max(0.0, min(52.0, slope_deg)) if is_hh else 0.0
    return {
        "hasShoes": True,
        "shoeName": shoes[0].split("|")[-1],
        "isHighHeel": is_hh,
        "source": "maya_geometry" if is_hh else "none",
        "heelPitchDeg": round(pitch, 2),
        "toeCounterDeg": round(-pitch, 2),
        "soleSlopeDeg": round(slope_deg, 2),
        "heelDropCm": round(drop_cm, 2),
        "heelMinY": round(b_min[1], 2),
        "toeMinY": round(f_min[1], 2),
    }


def sanitize_high_heel_skin_weights(prefix: str, bone_name_to_node: Optional[Dict[str, str]] = None) -> int:
    """Transfer any stray cf_j_toes weight on the rigid heel post onto cf_j_foot via OpenMaya v2 batch API."""
    import maya.api.OpenMayaAnim as oma2
    fixed = 0
    for tr in _visible_shoe_transforms(prefix):
        hist = cmds.listHistory(tr, pruneDagObjects=True) or []
        scs = [h for h in hist if cmds.nodeType(h) == "skinCluster"]
        if not scs:
            continue
        sc = scs[0]
        shps = [
            s for s in (cmds.listRelatives(tr, shapes=True, type="mesh", fullPath=True) or [])
            if not cmds.getAttr(f"{s}.intermediateObject")
        ]
        if not shps:
            continue
        sel = om2.MSelectionList()
        sel.add(sc)
        sel.add(shps[0])
        sc_fn = oma2.MFnSkinCluster(sel.getDependNode(0))
        dag = sel.getDagPath(1)
        infs = sc_fn.influenceObjects()
        n_inf = len(infs)
        if n_inf == 0:
            continue
        inf_shorts = [inf.partialPathName().split("|")[-1].split(":")[-1] for inf in infs]

        pair_indices = []
        for sd in ("L", "R"):
            fi = next((idx for idx, sn in enumerate(inf_shorts) if sn.endswith(f"cf_j_foot_{sd}")), None)
            ti = next((idx for idx, sn in enumerate(inf_shorts) if sn.endswith(f"cf_j_toes_{sd}")), None)
            if fi is not None and ti is not None:
                pair_indices.append((sd, fi, ti))
        if not pair_indices:
            continue

        fn_m = om2.MFnMesh(dag)
        pts = fn_m.getPoints(om2.MSpace.kWorld)
        n_verts = len(pts)
        if n_verts == 0:
            continue
        w_flat, _ = sc_fn.getWeights(dag, om2.MObject.kNullObj)
        w_list = list(w_flat)
        changed_verts = 0

        for sd, fi, ti in pair_indices:
            side_idx = [i for i, p in enumerate(pts) if (p.x > 0.0 if sd == "L" else p.x < 0.0)]
            if not side_idx:
                continue
            zmin = min(pts[i].z for i in side_idx)
            zmax = max(pts[i].z for i in side_idx)
            heel_cut = zmin + 0.30 * max(1e-4, zmax - zmin)
            for vi in side_idx:
                if pts[vi].z > heel_cut or pts[vi].y > 1.5:
                    continue
                base = vi * n_inf
                tw = float(w_list[base + ti])
                if tw > 0.02:
                    w_list[base + fi] = float(w_list[base + fi]) + tw
                    w_list[base + ti] = 0.0
                    changed_verts += 1

        if changed_verts > 0:
            comp_fn = om2.MFnSingleIndexedComponent()
            v_comp = comp_fn.create(om2.MFn.kMeshVertComponent)
            comp_fn.addElements(list(range(n_verts)))
            inf_indices = om2.MIntArray(list(range(n_inf)))
            sc_fn.setWeights(dag, v_comp, inf_indices, om2.MDoubleArray(w_list), True)
            fixed += changed_verts
    return fixed


def _ensure_heel_toe_counter_wired(prefix: str, main_ctrl: str) -> None:
    """Idempotently wire Main.HeelToeCounter into IK toeTapDrv_{L,R} and FKToes_{L,R} without cycles."""
    if not main_ctrl or not cmds.objExists(main_ctrl):
        return
    if cmds.referenceQuery(main_ctrl, isNodeReferenced=True):
        return
    if not cmds.attributeQuery("HeelToeCounter", node=main_ctrl, exists=True):
        cmds.addAttr(
            main_ctrl, longName="HeelToeCounter", niceName="高跟脚趾回翘角",
            attributeType="double", min=-60.0, max=60.0, defaultValue=0.0, keyable=True,
        )

    ns, bare = _split_ns_prefix(prefix)
    for sd in ("L", "R"):
        ik_leg = _find_node(prefix, f"IKLeg_{sd}")
        if ik_leg and not cmds.referenceQuery(ik_leg, isNodeReferenced=True):
            for ln, nn in (("HeelPitchOffset", "单脚高跟倾角偏移"), ("ToeCounterOffset", "单脚脚趾回翘偏移")):
                if not cmds.attributeQuery(ln, node=ik_leg, exists=True):
                    cmds.addAttr(
                        ik_leg, longName=ln, niceName=nn,
                        attributeType="double", min=-60.0, max=60.0, defaultValue=0.0, keyable=True,
                    )
            hp_sum = _node_name(prefix, f"heelPitchSum_{sd}")
            if cmds.objExists(hp_sum) and not cmds.referenceQuery(hp_sum, isNodeReferenced=True):
                if not (cmds.listConnections(f"{hp_sum}.input1D[2]", s=True, d=False) or []):
                    cmds.connectAttr(f"{ik_leg}.HeelPitchOffset", f"{hp_sum}.input1D[2]", force=True)

        # 1. IK toeTapDrv_{side}
        toe_drv = _find_node(prefix, f"toeTapDrv_{sd}")
        if toe_drv and not cmds.referenceQuery(toe_drv, isNodeReferenced=True):
            sum_name = f"{bare}_heelToeSum_{sd}" if bare else f"heelToeSum_{sd}"
            sum_node = _node_name(prefix, f"heelToeSum_{sd}")
            if not cmds.objExists(sum_node):
                src_plugs = cmds.listConnections(f"{toe_drv}.rotateX", s=True, d=False, plugs=True) or []
                pma = cmds.createNode("plusMinusAverage", name=sum_name)
                cmds.setAttr(f"{pma}.operation", 1)
                if src_plugs:
                    cmds.connectAttr(src_plugs[0], f"{pma}.input1D[0]", force=True)
                cmds.connectAttr(f"{main_ctrl}.HeelToeCounter", f"{pma}.input1D[1]", force=True)
                if ik_leg and cmds.attributeQuery("ToeCounterOffset", node=ik_leg, exists=True):
                    cmds.connectAttr(f"{ik_leg}.ToeCounterOffset", f"{pma}.input1D[2]", force=True)
                cmds.connectAttr(f"{pma}.output1D", f"{toe_drv}.rotateX", force=True)
            elif ik_leg and cmds.attributeQuery("ToeCounterOffset", node=ik_leg, exists=True) and not cmds.referenceQuery(sum_node, isNodeReferenced=True):
                if not (cmds.listConnections(f"{sum_node}.input1D[2]", s=True, d=False) or []):
                    cmds.connectAttr(f"{ik_leg}.ToeCounterOffset", f"{sum_node}.input1D[2]", force=True)

        # 2. FKToes_{side} reversible offset group
        fk_toe = _find_node(prefix, f"FKToes_{sd}")
        if fk_toe and not cmds.referenceQuery(fk_toe, isNodeReferenced=True):
            off_name = f"{bare}_FKToes_{sd}_HeelToe" if bare else f"FKToes_{sd}_HeelToe"
            if not cmds.objExists(_node_name(prefix, f"FKToes_{sd}_HeelToe")):
                pars = cmds.listRelatives(fk_toe, parent=True, fullPath=True) or []
                if pars:
                    off_grp = cmds.ls(cmds.group(empty=True, name=off_name, parent=pars[0]), long=True)[0]
                    cmds.setAttr(f"{off_grp}.translate", 0.0, 0.0, 0.0)
                    cmds.setAttr(f"{off_grp}.rotate", 0.0, 0.0, 0.0)
                    cmds.parent(fk_toe, off_grp)
                    if sd == "R":
                        md = cmds.createNode("multiplyDivide", name=f"{bare}_fkToeHeelNeg_{sd}" if bare else f"fkToeHeelNeg_{sd}")
                        cmds.connectAttr(f"{main_ctrl}.HeelToeCounter", f"{md}.input1X", force=True)
                        cmds.setAttr(f"{md}.input2X", -1.0)
                        cmds.connectAttr(f"{md}.outputX", f"{off_grp}.rotateX", force=True)
                    else:
                        cmds.connectAttr(f"{main_ctrl}.HeelToeCounter", f"{off_grp}.rotateX", force=True)


def cleanup_heel_purple_guides(prefix: str) -> Dict[str, int]:
    """Hide any ikHandle/ikEffector purple lines and heel helper display handles/guides."""
    hidden_ik = 0
    cleaned_guides = 0
    roots = [n for n in (_find_node(prefix, "ADVStyle_Rig_GRP"), _find_node(prefix, "ROOT")) if n]
    for rg in roots:
        for ik_node in cmds.listRelatives(rg, allDescendents=True, type=("ikHandle", "ikEffector"), fullPath=True) or []:
            for attr in ("visibility", "lodVisibility", "template"):
                if cmds.attributeQuery(attr, node=ik_node, exists=True) and not cmds.getAttr(f"{ik_node}.{attr}", lock=True):
                    try:
                        if cmds.getAttr(f"{ik_node}.{attr}"):
                            cmds.setAttr(f"{ik_node}.{attr}", 0)
                            hidden_ik += 1
                    except Exception:
                        pass
        for tr in cmds.listRelatives(rg, allDescendents=True, type="transform", fullPath=True) or []:
            short = tr.split("|")[-1].split(":")[-1].lower()
            if any(k in short for k in ("heellift", "heeladapt", "heelpiv", "toepiv", "ballpiv", "ankledrv", "toetapdrv", "rigmech")):
                for attr in ("displayHandle", "displayLocalAxis"):
                    if cmds.attributeQuery(attr, node=tr, exists=True) and not cmds.getAttr(f"{tr}.{attr}", lock=True):
                        try:
                            if cmds.getAttr(f"{tr}.{attr}"):
                                cmds.setAttr(f"{tr}.{attr}", 0)
                                cleaned_guides += 1
                        except Exception:
                            pass
            for shp in cmds.listRelatives(tr, shapes=True, fullPath=True) or []:
                if cmds.nodeType(shp) in ("nurbsCurve", "annotationShape"):
                    try:
                        if cmds.getAttr(f"{shp}.overrideEnabled") and int(cmds.getAttr(f"{shp}.overrideColor")) in (9, 30, 31):
                            if ("fk_bust" not in short) and ("chufa" not in short):
                                if any(k in short for k in ("heel", "sole", "pole", "guide", "line")):
                                    if not cmds.getAttr(f"{tr}.visibility", lock=True):
                                        cmds.setAttr(f"{tr}.visibility", 0)
                                        cleaned_guides += 1
                    except Exception:
                        pass
    return {"hidden_ik_handles": hidden_ik, "cleaned_guides": cleaned_guides}


def write_root_heel_state(prefix: str, meta: dict, enabled: bool) -> None:
    root = _find_node(prefix, "ROOT")
    if not root or cmds.referenceQuery(root, isNodeReferenced=True):
        return
    for ln, at, dv in (
        ("kkHeelAutoFix", "bool", False),
        ("kkHeelIsHighHeel", "bool", False),
        ("kkHeelPitchDeg", "double", 0.0),
        ("kkHeelToeCounterDeg", "double", 0.0),
        ("kkHeelLiftCm", "double", 0.0),
    ):
        if not cmds.attributeQuery(ln, node=root, exists=True):
            cmds.addAttr(root, longName=ln, attributeType=at, defaultValue=dv, keyable=False)
    if not cmds.attributeQuery("kkHeelSource", node=root, exists=True):
        cmds.addAttr(root, longName="kkHeelSource", dataType="string", keyable=False)
    cmds.setAttr(f"{root}.kkHeelAutoFix", bool(enabled))
    cmds.setAttr(f"{root}.kkHeelIsHighHeel", bool(meta.get("isHighHeel", False)))
    cmds.setAttr(f"{root}.kkHeelPitchDeg", float(meta.get("heelPitchDeg", 0.0)))
    cmds.setAttr(f"{root}.kkHeelToeCounterDeg", float(meta.get("toeCounterDeg", 0.0)))
    cmds.setAttr(f"{root}.kkHeelLiftCm", float(meta.get("floorLiftCm", 0.0)))
    cmds.setAttr(f"{root}.kkHeelSource", str(meta.get("source", "none")), type="string")


def read_root_heel_state(prefix: str) -> dict:
    root = _find_node(prefix, "ROOT")
    if not root:
        return {"enabled": False, "is_high_heel": False, "pitch_deg": 0.0, "toe_counter_deg": 0.0, "lift_cm": 0.0}

    def _g(a, d):
        return cmds.getAttr(f"{root}.{a}") if cmds.attributeQuery(a, node=root, exists=True) else d

    return {
        "enabled": bool(_g("kkHeelAutoFix", False)),
        "is_high_heel": bool(_g("kkHeelIsHighHeel", False)),
        "pitch_deg": float(_g("kkHeelPitchDeg", 0.0)),
        "toe_counter_deg": float(_g("kkHeelToeCounterDeg", 0.0)),
        "lift_cm": float(_g("kkHeelLiftCm", 0.0)),
    }


def _zero_per_foot_heel_offsets(prefix: str) -> List[str]:
    """Zero IKLeg_L/R heel attributes (HeelPitch/HeelHeightOffset/HeelPitchOffset/ToeCounterOffset)."""
    zeroed: List[str] = []
    for sd in ("L", "R"):
        ik_leg = _find_node(prefix, f"IKLeg_{sd}")
        if not ik_leg or not cmds.objExists(ik_leg):
            continue
        for attr in ("HeelPitch", "HeelHeightOffset", "HeelPitchOffset", "ToeCounterOffset"):
            if cmds.attributeQuery(attr, node=ik_leg, exists=True) and not cmds.getAttr(f"{ik_leg}.{attr}", lock=True):
                cmds.setAttr(f"{ik_leg}.{attr}", 0.0)
                zeroed.append(f"{ik_leg}.{attr}")
    return zeroed


def write_root_heel_baseline(prefix: str, meta: dict, force: bool = False) -> None:
    """Record original import-time high-heel baseline on {prefix}_ROOT (never overwritten by flatten/disable)."""
    root = _find_node(prefix, "ROOT")
    if not root or cmds.referenceQuery(root, isNodeReferenced=True):
        return
    if (not force) and cmds.attributeQuery("kkHeelBaseRecorded", node=root, exists=True):
        if bool(cmds.getAttr(f"{root}.kkHeelBaseRecorded")):
            return
    for ln, at, dv in (
        ("kkHeelBaseRecorded", "bool", False),
        ("kkHeelBaseIsHighHeel", "bool", False),
        ("kkHeelBasePitchDeg", "double", 0.0),
        ("kkHeelBaseToeCounterDeg", "double", 0.0),
        ("kkHeelBaseLiftCm", "double", 0.0),
    ):
        if not cmds.attributeQuery(ln, node=root, exists=True):
            cmds.addAttr(root, longName=ln, attributeType=at, defaultValue=dv, keyable=False)
    is_hh = bool(meta.get("isHighHeel", False))
    cmds.setAttr(f"{root}.kkHeelBaseRecorded", True)
    cmds.setAttr(f"{root}.kkHeelBaseIsHighHeel", is_hh)
    cmds.setAttr(f"{root}.kkHeelBasePitchDeg", float(meta.get("heelPitchDeg", 0.0)) if is_hh else 0.0)
    cmds.setAttr(f"{root}.kkHeelBaseToeCounterDeg", float(meta.get("toeCounterDeg", 0.0)) if is_hh else 0.0)
    cmds.setAttr(f"{root}.kkHeelBaseLiftCm", float(meta.get("floorLiftCm", 0.0)) if is_hh else 0.0)


def read_root_heel_baseline(prefix: str) -> dict:
    """Read recorded import-time high-heel baseline from {prefix}_ROOT (works on Referenced rigs)."""
    root = _find_node(prefix, "ROOT")
    if not root:
        return {"recorded": False, "is_high_heel": False, "pitch_deg": 0.0, "toe_counter_deg": 0.0, "lift_cm": 0.0}

    def _g(a, d):
        return cmds.getAttr(f"{root}.{a}") if cmds.attributeQuery(a, node=root, exists=True) else d

    return {
        "recorded": bool(_g("kkHeelBaseRecorded", False)),
        "is_high_heel": bool(_g("kkHeelBaseIsHighHeel", False)),
        "pitch_deg": float(_g("kkHeelBasePitchDeg", 0.0)),
        "toe_counter_deg": float(_g("kkHeelBaseToeCounterDeg", 0.0)),
        "lift_cm": float(_g("kkHeelBaseLiftCm", 0.0)),
    }


def apply_high_heel_grounding(
    prefix: str,
    enable: bool = True,
    heel_meta: Optional[dict] = None,
    bone_name_to_node: Optional[Dict[str, str]] = None,
    record_baseline: bool = False,
) -> dict:
    """Apply or revert non-destructive high-heel ankle pitch, toe counter, and Main_HeelLift_GRP lift.

    NEVER modifies {prefix}_Main.translateY so all 3 concentric ground rings stay flat at Y=0.
    """
    main_ctrl = _find_node(prefix, "Main")
    is_adv_style = bool(main_ctrl and cmds.attributeQuery("HeelPitch", node=main_ctrl, exists=True))

    cmds.undoInfo(openChunk=True, chunkName="KK_HighHeelFix")
    try:
        if not enable:
            if is_adv_style and main_ctrl:
                for a in ("HeelPitch", "HeelToeCounter", "HeelHeightOffset"):
                    if cmds.attributeQuery(a, node=main_ctrl, exists=True) and not cmds.getAttr(f"{main_ctrl}.{a}", lock=True):
                        cmds.setAttr(f"{main_ctrl}.{a}", 0.0)
            meta = detect_heel_meta_from_scene(prefix, heel_meta)
            write_root_heel_state(prefix, meta, enabled=False)
            guide_info = cleanup_heel_purple_guides(prefix)
            return {"ok": True, "enabled": False, **meta, **guide_info}

        meta = detect_heel_meta_from_scene(prefix, heel_meta)
        if not meta.get("isHighHeel"):
            write_root_heel_state(prefix, meta, enabled=False)
            if record_baseline:
                write_root_heel_baseline(prefix, meta, force=True)
            guide_info = cleanup_heel_purple_guides(prefix)
            return {"ok": True, "enabled": False, **meta, **guide_info}

        sanitize_high_heel_skin_weights(prefix, bone_name_to_node)
        pitch = float(meta.get("heelPitchDeg", 0.0))
        toe_counter = float(meta.get("toeCounterDeg", -pitch))
        src = str(meta.get("source", "") or "").lower()

        if is_adv_style and main_ctrl:
            _ensure_heel_toe_counter_wired(prefix, main_ctrl)
            if cmds.attributeQuery("HeelHeightOffset", node=main_ctrl, exists=True):
                cmds.setAttr(f"{main_ctrl}.HeelHeightOffset", 0.0)
            cmds.setAttr(f"{main_ctrl}.HeelPitch", pitch)

            if src != "stiletto":
                min_y, hy, ty = measure_active_shoes_sole_y(prefix)
                if hy is not None and ty is not None:
                    err_pos = abs(hy - ty)
                    cmds.setAttr(f"{main_ctrl}.HeelPitch", -pitch)
                    min_y_neg, hy_neg, ty_neg = measure_active_shoes_sole_y(prefix)
                    if hy_neg is not None and ty_neg is not None and abs(hy_neg - ty_neg) < err_pos:
                        pitch = -pitch
                        toe_counter = float(meta.get("toeCounterDeg", -pitch))
                    else:
                        cmds.setAttr(f"{main_ctrl}.HeelPitch", pitch)

            if cmds.attributeQuery("HeelToeCounter", node=main_ctrl, exists=True) and not cmds.getAttr(f"{main_ctrl}.HeelToeCounter", lock=True):
                cmds.setAttr(f"{main_ctrl}.HeelToeCounter", toe_counter)

            min_y, _, _ = measure_active_shoes_sole_y(prefix)
            if min_y is None:
                min_y = _measure_foot_fallback_min_y(prefix)
            if min_y is not None and cmds.attributeQuery("HeelHeightOffset", node=main_ctrl, exists=True):
                lift = max(-5.0, -float(min_y))
                if lift > 15.0 and not cmds.referenceQuery(main_ctrl, isNodeReferenced=True):
                    try:
                        cmds.addAttr(f"{main_ctrl}.HeelHeightOffset", edit=True, maxValue=lift + 5.0)
                    except Exception:
                        lift = 15.0
                else:
                    lift = min(15.0, lift)
                cmds.setAttr(f"{main_ctrl}.HeelHeightOffset", lift)
                meta["floorLiftCm"] = round(lift, 3)

        post_min, post_h, post_t = measure_active_shoes_sole_y(prefix)
        meta["heelPitchDeg"] = round(pitch, 2)
        meta["toeCounterDeg"] = round(toe_counter, 2)
        meta["postFloorMinY"] = round(post_min, 3) if post_min is not None else 0.0
        meta["postHeelMinY"] = round(post_h, 3) if post_h is not None else 0.0
        meta["postToeMinY"] = round(post_t, 3) if post_t is not None else 0.0
        write_root_heel_state(prefix, meta, enabled=True)
        write_root_heel_baseline(prefix, meta, force=bool(record_baseline))
        guide_info = cleanup_heel_purple_guides(prefix)
        return {"ok": True, "enabled": True, **meta, **guide_info}
    finally:
        cmds.undoInfo(closeChunk=True)


def flatten_high_heel(prefix: str) -> dict:
    """Zero Main high-heel height/angles and both IKLeg_L/R per-foot offsets in one undo chunk."""
    main_ctrl = _find_node(prefix, "Main")
    cmds.undoInfo(openChunk=True, chunkName="KK_FlattenHighHeel")
    try:
        if main_ctrl:
            for a in ("HeelHeightOffset", "HeelPitch", "HeelToeCounter"):
                if cmds.attributeQuery(a, node=main_ctrl, exists=True) and not cmds.getAttr(f"{main_ctrl}.{a}", lock=True):
                    cmds.setAttr(f"{main_ctrl}.{a}", 0.0)
        zeroed = _zero_per_foot_heel_offsets(prefix)
        root = _find_node(prefix, "ROOT")
        if root and not cmds.referenceQuery(root, isNodeReferenced=True):
            if cmds.attributeQuery("kkHeelAutoFix", node=root, exists=True):
                cmds.setAttr(f"{root}.kkHeelAutoFix", False)
        guide_info = cleanup_heel_purple_guides(prefix)
        return {
            "ok": True, "enabled": False,
            "heelPitchDeg": 0.0, "toeCounterDeg": 0.0, "floorLiftCm": 0.0,
            "zeroedOffsets": zeroed, **guide_info,
        }
    finally:
        cmds.undoInfo(closeChunk=True)


def restore_high_heel_baseline(prefix: str) -> dict:
    """Restore Main high-heel attributes to import baseline (or safe fallback) and zero per-foot offsets."""
    cmds.undoInfo(openChunk=True, chunkName="KK_RestoreHighHeelBaseline")
    try:
        zeroed = _zero_per_foot_heel_offsets(prefix)
        base = read_root_heel_baseline(prefix)
        if base.get("recorded"):
            is_hh = bool(base.get("is_high_heel", False))
            pitch = float(base.get("pitch_deg", 0.0)) if is_hh else 0.0
            toe = float(base.get("toe_counter_deg", 0.0)) if is_hh else 0.0
            lift = float(base.get("lift_cm", 0.0)) if is_hh else 0.0

            main_ctrl = _find_node(prefix, "Main")
            if main_ctrl and cmds.attributeQuery("HeelPitch", node=main_ctrl, exists=True):
                _ensure_heel_toe_counter_wired(prefix, main_ctrl)
                if not cmds.getAttr(f"{main_ctrl}.HeelPitch", lock=True):
                    cmds.setAttr(f"{main_ctrl}.HeelPitch", pitch)
                if cmds.attributeQuery("HeelToeCounter", node=main_ctrl, exists=True) and not cmds.getAttr(f"{main_ctrl}.HeelToeCounter", lock=True):
                    cmds.setAttr(f"{main_ctrl}.HeelToeCounter", toe)
                if cmds.attributeQuery("HeelHeightOffset", node=main_ctrl, exists=True) and not cmds.getAttr(f"{main_ctrl}.HeelHeightOffset", lock=True):
                    if lift > 15.0 and not cmds.referenceQuery(main_ctrl, isNodeReferenced=True):
                        try:
                            cmds.addAttr(f"{main_ctrl}.HeelHeightOffset", edit=True, maxValue=lift + 5.0)
                        except Exception:
                            lift = 15.0
                    cmds.setAttr(f"{main_ctrl}.HeelHeightOffset", lift)

            root = _find_node(prefix, "ROOT")
            if root and not cmds.referenceQuery(root, isNodeReferenced=True):
                if cmds.attributeQuery("kkHeelAutoFix", node=root, exists=True):
                    cmds.setAttr(f"{root}.kkHeelAutoFix", is_hh)

            post_min, post_h, post_t = measure_active_shoes_sole_y(prefix)
            guide_info = cleanup_heel_purple_guides(prefix)
            return {
                "ok": True, "enabled": is_hh, "isHighHeel": is_hh, "source": "baseline",
                "heelPitchDeg": round(pitch, 2), "toeCounterDeg": round(toe, 2), "floorLiftCm": round(lift, 3),
                "postFloorMinY": round(post_min, 3) if post_min is not None else 0.0,
                "postHeelMinY": round(post_h, 3) if post_h is not None else 0.0,
                "postToeMinY": round(post_t, 3) if post_t is not None else 0.0,
                "zeroedOffsets": zeroed, **guide_info,
            }

        res = apply_high_heel_grounding(prefix, enable=True)
        return {**res, "source": "fallback", "zeroedOffsets": zeroed}
    finally:
        cmds.undoInfo(closeChunk=True)
