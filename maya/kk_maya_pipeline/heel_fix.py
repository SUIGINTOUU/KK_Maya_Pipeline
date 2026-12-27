"""High-heel auto-detection, anti-tearing skin guard, and reversible floor-grounding for KK_Maya_Pipeline."""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

import maya.api.OpenMaya as om2
import maya.cmds as cmds


def _visible_shoe_transforms(prefix: str) -> List[str]:
    outfits_grp = f"{prefix}_Outfits_GRP"
    if not cmds.objExists(outfits_grp):
        return []
    out: List[str] = []
    for tr in cmds.listRelatives(outfits_grp, allDescendents=True, type="transform", fullPath=True) or []:
        low = tr.lower()
        if ("shoe" not in low) or ("_half" in low):
            continue
        shps = [s for s in (cmds.listRelatives(tr, shapes=True, type="mesh", fullPath=True) or []) if not cmds.getAttr(f"{s}.intermediateObject")]
        if not shps:
            continue
        # Check visibility up the hierarchy
        cur = tr
        vis = True
        while cur and cur != f"|{outfits_grp}":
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
        shps = [s for s in (cmds.listRelatives(tr, shapes=True, type="mesh", fullPath=True) or []) if not cmds.getAttr(f"{s}.intermediateObject")]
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


def detect_heel_meta_from_scene(prefix: str, manifest_heel_meta: Optional[dict] = None) -> dict:
    """Detect high-heel geometry from manifest heelMeta or live Maya shoe meshes."""
    if isinstance(manifest_heel_meta, dict) and "isHighHeel" in manifest_heel_meta and "soleSlopeDeg" in manifest_heel_meta:
        return dict(manifest_heel_meta)

    shoes = _visible_shoe_transforms(prefix)
    if not shoes:
        return {"hasShoes": False, "isHighHeel": False, "source": "none", "heelPitchDeg": 0.0, "soleSlopeDeg": 0.0, "heelDropCm": 0.0}

    pts_all: List[Tuple[float, float, float]] = []
    for tr in shoes:
        shps = [s for s in (cmds.listRelatives(tr, shapes=True, type="mesh", fullPath=True) or []) if not cmds.getAttr(f"{s}.intermediateObject")]
        if not shps:
            continue
        sel = om2.MSelectionList()
        sel.add(shps[0])
        fn = om2.MFnMesh(sel.getDagPath(0))
        for p in fn.getPoints(om2.MSpace.kWorld):
            pts_all.append((float(p.x), float(p.y), float(p.z)))
    if not pts_all:
        return {"hasShoes": False, "isHighHeel": False, "source": "none", "heelPitchDeg": 0.0, "soleSlopeDeg": 0.0, "heelDropCm": 0.0}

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
        "floorLiftCm": round(max(0.0, -b_min[1] * 0.7), 2) if is_hh else 0.0,
        "soleSlopeDeg": round(slope_deg, 2),
        "heelDropCm": round(drop_cm, 2),
        "heelMinY": round(b_min[1], 2),
        "toeMinY": round(f_min[1], 2),
    }


def sanitize_high_heel_skin_weights(prefix: str, bone_name_to_node: Optional[Dict[str, str]] = None) -> int:
    """Transfer any stray cf_j_toes weight on the rigid heel post onto cf_j_foot to prevent tearing."""
    fixed = 0
    for tr in _visible_shoe_transforms(prefix):
        hist = cmds.listHistory(tr, pruneDagObjects=True) or []
        scs = [h for h in hist if cmds.nodeType(h) == "skinCluster"]
        if not scs:
            continue
        sc = scs[0]
        infs = cmds.skinCluster(sc, q=True, influence=True) or []
        for sd in ("L", "R"):
            foot_inf = next((i for i in infs if i.split("|")[-1].endswith(f"cf_j_foot_{sd}")), None)
            toe_inf = next((i for i in infs if i.split("|")[-1].endswith(f"cf_j_toes_{sd}")), None)
            if not (foot_inf and toe_inf):
                continue
            shps = [s for s in (cmds.listRelatives(tr, shapes=True, type="mesh", fullPath=True) or []) if not cmds.getAttr(f"{s}.intermediateObject")]
            if not shps:
                continue
            sel = om2.MSelectionList()
            sel.add(shps[0])
            fn = om2.MFnMesh(sel.getDagPath(0))
            pts = fn.getPoints(om2.MSpace.kWorld)
            side_idx = [i for i, p in enumerate(pts) if (p.x > 0.0 if sd == "L" else p.x < 0.0)]
            if not side_idx:
                continue
            zmin = min(pts[i].z for i in side_idx)
            zmax = max(pts[i].z for i in side_idx)
            heel_cut = zmin + 0.30 * max(1e-4, zmax - zmin)
            for vi in side_idx:
                if pts[vi].z > heel_cut or pts[vi].y > 1.5:
                    continue
                tw = float(cmds.skinPercent(sc, f"{tr}.vtx[{vi}]", transform=toe_inf, q=True))
                if tw > 0.02:
                    fw = float(cmds.skinPercent(sc, f"{tr}.vtx[{vi}]", transform=foot_inf, q=True))
                    cmds.skinPercent(sc, f"{tr}.vtx[{vi}]", transformValue=[(toe_inf, 0.0), (foot_inf, fw + tw)])
                    fixed += 1
    return fixed


def write_root_heel_state(prefix: str, meta: dict, enabled: bool) -> None:
    root = f"{prefix}_ROOT"
    if not cmds.objExists(root):
        return
    for ln, at, dv in (
        ("kkHeelAutoFix", "bool", False),
        ("kkHeelIsHighHeel", "bool", False),
        ("kkHeelPitchDeg", "double", 0.0),
        ("kkHeelLiftCm", "double", 0.0),
    ):
        if not cmds.attributeQuery(ln, node=root, exists=True):
            cmds.addAttr(root, longName=ln, attributeType=at, defaultValue=dv, keyable=False)
    if not cmds.attributeQuery("kkHeelSource", node=root, exists=True):
        cmds.addAttr(root, longName="kkHeelSource", dataType="string", keyable=False)
    cmds.setAttr(f"{root}.kkHeelAutoFix", bool(enabled))
    cmds.setAttr(f"{root}.kkHeelIsHighHeel", bool(meta.get("isHighHeel", False)))
    cmds.setAttr(f"{root}.kkHeelPitchDeg", float(meta.get("heelPitchDeg", 0.0)))
    cmds.setAttr(f"{root}.kkHeelLiftCm", float(meta.get("floorLiftCm", 0.0)))
    cmds.setAttr(f"{root}.kkHeelSource", str(meta.get("source", "none")), type="string")


def read_root_heel_state(prefix: str) -> dict:
    root = f"{prefix}_ROOT"
    if not cmds.objExists(root):
        return {"enabled": False, "is_high_heel": False, "pitch_deg": 0.0, "lift_cm": 0.0}
    def _g(a, d):
        return cmds.getAttr(f"{root}.{a}") if cmds.attributeQuery(a, node=root, exists=True) else d
    return {
        "enabled": bool(_g("kkHeelAutoFix", False)),
        "is_high_heel": bool(_g("kkHeelIsHighHeel", False)),
        "pitch_deg": float(_g("kkHeelPitchDeg", 0.0)),
        "lift_cm": float(_g("kkHeelLiftCm", 0.0)),
    }


def apply_high_heel_grounding(
    prefix: str,
    enable: bool = True,
    heel_meta: Optional[dict] = None,
    bone_name_to_node: Optional[Dict[str, str]] = None,
) -> dict:
    """Apply or revert non-destructive high-heel ankle pitch & floor-level lift."""
    main_ctrl = f"{prefix}_Main"
    adv_main = f"{prefix}_ADV:Main"
    is_adv_style = cmds.objExists(main_ctrl) and cmds.attributeQuery("HeelPitch", node=main_ctrl, exists=True)

    cmds.undoInfo(openChunk=True, chunkName="KK_HighHeelFix")
    try:
        if not enable:
            if is_adv_style:
                for a in ("HeelPitch", "HeelHeightOffset", "translateY"):
                    if cmds.attributeQuery(a, node=main_ctrl, exists=True) and not cmds.getAttr(f"{main_ctrl}.{a}", lock=True):
                        cmds.setAttr(f"{main_ctrl}.{a}", 0.0)
            elif cmds.objExists(adv_main) and not cmds.getAttr(f"{adv_main}.translateY", lock=True):
                cmds.setAttr(f"{adv_main}.translateY", 0.0)
            meta = detect_heel_meta_from_scene(prefix, heel_meta)
            write_root_heel_state(prefix, meta, enabled=False)
            return {"ok": True, "enabled": False, **meta}

        meta = detect_heel_meta_from_scene(prefix, heel_meta)
        if not meta.get("isHighHeel"):
            write_root_heel_state(prefix, meta, enabled=False)
            return {"ok": True, "enabled": False, **meta}

        sanitize_high_heel_skin_weights(prefix, bone_name_to_node)
        pitch = float(meta.get("heelPitchDeg", 0.0))

        if is_adv_style:
            if cmds.attributeQuery("HeelHeightOffset", node=main_ctrl, exists=True):
                cmds.setAttr(f"{main_ctrl}.HeelHeightOffset", 0.0)
            cmds.setAttr(f"{main_ctrl}.HeelPitch", pitch)
            min_y, hy, ty = measure_active_shoes_sole_y(prefix)
            if hy is not None and ty is not None:
                err_pos = abs(hy - ty)
                cmds.setAttr(f"{main_ctrl}.HeelPitch", -pitch)
                min_y_neg, hy_neg, ty_neg = measure_active_shoes_sole_y(prefix)
                if hy_neg is not None and ty_neg is not None and abs(hy_neg - ty_neg) < err_pos:
                    pitch = -pitch
                    min_y, hy, ty = min_y_neg, hy_neg, ty_neg
                else:
                    cmds.setAttr(f"{main_ctrl}.HeelPitch", pitch)
            if min_y is not None and not cmds.getAttr(f"{main_ctrl}.translateY", lock=True):
                cur_ty = float(cmds.getAttr(f"{main_ctrl}.translateY"))
                cmds.setAttr(f"{main_ctrl}.translateY", cur_ty - min_y)
                meta["floorLiftCm"] = round(cur_ty - min_y, 2)
        elif cmds.objExists(adv_main):
            for sd in ("L", "R"):
                ik_c = f"{prefix}_ADV:IKLeg_{sd}"
                if cmds.objExists(ik_c) and not cmds.getAttr(f"{ik_c}.rotateX", lock=True):
                    cmds.setAttr(f"{ik_c}.rotateX", pitch)
            min_y, _, _ = measure_active_shoes_sole_y(prefix)
            if min_y is not None and not cmds.getAttr(f"{adv_main}.translateY", lock=True):
                cur_ty = float(cmds.getAttr(f"{adv_main}.translateY"))
                cmds.setAttr(f"{adv_main}.translateY", cur_ty - min_y)
                meta["floorLiftCm"] = round(cur_ty - min_y, 2)

        post_min, post_h, post_t = measure_active_shoes_sole_y(prefix)
        meta["heelPitchDeg"] = round(pitch, 2)
        meta["postFloorMinY"] = round(post_min, 2) if post_min is not None else 0.0
        meta["postHeelMinY"] = round(post_h, 2) if post_h is not None else 0.0
        meta["postToeMinY"] = round(post_t, 2) if post_t is not None else 0.0
        write_root_heel_state(prefix, meta, enabled=True)
        return {"ok": True, "enabled": True, **meta}
    finally:
        cmds.undoInfo(closeChunk=True)
