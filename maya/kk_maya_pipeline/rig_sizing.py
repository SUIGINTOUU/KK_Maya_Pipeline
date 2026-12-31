"""Adaptive character sizing, OpenMaya v2 mesh sampling, and curve/label helpers.

Leaf module: imports only stdlib, Maya APIs, and `sanitize_maya_name` from `.materials`.
"""
from __future__ import annotations

import ctypes
import math
import os
import re
from typing import Dict, List, Optional, Tuple

import maya.api.OpenMaya as om2
import maya.cmds as cmds

from .materials import name_to_maya_prefix, sanitize_maya_name


_TRAD_JP_LABEL_MAP: Dict[str, str] = {
    "髪": "Fa", "頭": "Tou", "飾": "Shi", "後": "Hou", "側": "Ce",
    "前": "Qian", "左": "Zuo", "右": "You", "鎖": "Suo", "錘": "Chui",
    "帶": "Dai", "裙": "Qun", "骨": "Gu", "骼": "Ge", "耳": "Er",
    "墜": "Zhui", "環": "Huan", "襟": "Jin", "袖": "Xiu", "結": "Jie",
    "花": "Hua", "冠": "Guan", "帽": "Mao", "紗": "Sha", "鏈": "Lian",
    "戒": "Jie", "指": "Zhi", "尾": "Wei", "翼": "Yi", "角": "Jiao",
    "剣": "Jian", "劍": "Jian", "槍": "Qiang", "鞘": "Qiao", "鈴": "Ling",
    "紐": "Niu",
}


def readable_ascii_name(raw: str, fallback: str = "node") -> str:
    """Convert CJK/Japanese/ASCII bone or accessory names into readable Maya ASCII identifiers."""
    mapped = "".join(_TRAD_JP_LABEL_MAP.get(ch, ch) for ch in (raw or ""))
    return sanitize_maya_name(name_to_maya_prefix(mapped, fallback=fallback), fallback=fallback)


def classify_anatomical_zone(
    attach_slot: str,
    attach_parent: str,
    center: Tuple[float, float, float],
    metrics: Dict[str, float],
) -> str:
    """Classify an accessory into an anatomical zone using attach_slot/parent first, then geometry."""
    hs = max(0.45, float(metrics.get("h_scale", 1.0)))
    cx, cy, _ = center
    slot_low = (attach_slot or "").lower()
    par_low = (attach_parent or "").lower()
    combined = f"{slot_low} {par_low}"

    if any(k in combined for k in ("a_n_earrings", "cf_j_ear", "cm_j_ear")):
        return "ear"
    if any(k in combined for k in ("a_n_megane", "a_n_nose", "a_n_mouth")):
        return "face_front"
    if any(k in combined for k in ("a_n_neck", "cf_j_neck", "cm_j_neck")):
        return "neck"
    if any(k in combined for k in ("a_n_bust", "a_n_back", "a_n_shoulder", "cf_j_spine02", "cf_j_spine03", "cm_j_spine02", "cm_j_spine03")):
        return "chest_back"
    if any(k in combined for k in ("a_n_waist", "a_n_hips", "cf_j_hips", "cm_j_hips", "cf_j_waist", "cm_j_waist")):
        return "waist_hip"
    if any(k in combined for k in (
        "a_n_hand", "a_n_wrist", "a_n_arm", "a_n_index", "a_n_mid",
        "a_n_ring", "a_n_thumb", "a_n_little", "cf_j_hand", "cm_j_hand",
        "cf_j_forearm", "cm_j_forearm",
    )):
        return "hand_finger"
    if any(k in combined for k in (
        "a_n_leg", "a_n_ankle", "a_n_foot", "cf_j_thigh", "cm_j_thigh",
        "cf_j_leg", "cm_j_leg", "cf_j_toes", "cm_j_toes",
    )):
        return "leg_foot"
    if any(k in combined for k in ("a_n_head", "a_n_hair", "cf_j_head", "cm_j_head")):
        return "head_side" if abs(cx) >= 4.5 * hs else "head_crown"

    head_y = float(metrics.get("head_y", 142.0))
    chest_y = float(metrics.get("chest_y", 118.0))
    hips_y = float(metrics.get("hips_y", 88.0))
    shd_half_w = float(metrics.get("shd_half_w", 15.0 * hs))

    if cy >= head_y - 4.0 * hs:
        return "head_side" if abs(cx) >= 4.5 * hs else "head_crown"
    if cy >= chest_y - 8.0 * hs:
        return "hand_finger" if abs(cx) > shd_half_w + 10.0 * hs else "chest_back"
    if cy >= hips_y - 12.0 * hs:
        return "waist_hip"
    return "leg_foot"


def is_real_body_mesh(tr_full_path: str) -> bool:
    """Return True only for the character's bare o_body mesh (never tights/bra/outfit meshes)."""
    if not tr_full_path:
        return False
    short_low = tr_full_path.split("|")[-1].split(":")[-1].lower()
    full_low = tr_full_path.lower()
    if "o_body" not in short_low:
        return False
    if any(bad in full_low for bad in ("_outfits_grp", "_half", "_clothes_")):
        return False
    garment_bad = (
        "tights", "allbody", "bra", "shorts", "panst", "socks", "top", "bot",
        "suit", "swim", "wear", "outfit", "acc", "cloth", "glove", "shoe",
    )
    if any(k in short_low for k in garment_bad):
        return False
    return True


def sample_body_mesh_points(geo_group: Optional[str]) -> List[Tuple[float, float, float]]:
    """Sample bare body/face skin vertices in world space via OpenMaya v2 MFnMesh.getPoints."""
    if not geo_group or not cmds.objExists(geo_group):
        return []
    pts: List[Tuple[float, float, float]] = []
    fallback_pts: List[Tuple[float, float, float]] = []
    skip_kw = ("hair", "toufa", "kami", "namida", "tear", "eyelash", "eyeline", "mayuge", "tooth", "tang", "outfit", "acc")

    for shp in cmds.listRelatives(geo_group, allDescendents=True, type="mesh", fullPath=True) or []:
        if cmds.getAttr(f"{shp}.intermediateObject"):
            continue
        par = cmds.listRelatives(shp, parent=True, fullPath=True)
        if not par:
            continue
        full_low = par[0].lower()
        short_low = full_low.split("|")[-1]
        is_body_or_face = (
            is_real_body_mesh(par[0])
            or ("cf_o_face" in short_low)
            or ("cm_o_face" in short_low)
            or ("o_face" in short_low)
            or ("_body_grp|" in full_low and not any(k in short_low for k in skip_kw))
            or ("_head_grp|" in full_low and "face" in short_low)
        )
        try:
            sel = om2.MSelectionList()
            sel.add(shp)
            dag = sel.getDagPath(0)
            fn = om2.MFnMesh(dag)
            mpts = fn.getPoints(om2.MSpace.kWorld)
        except Exception:
            continue
        vc = len(mpts)
        if vc <= 0:
            continue
        if is_body_or_face:
            step = max(1, vc // 350)
            for vi in range(0, vc, step):
                p = mpts[vi]
                pts.append((float(p.x), float(p.y), float(p.z)))
        elif not any(k in full_low for k in skip_kw):
            step = max(1, vc // 120)
            for vi in range(0, vc, step):
                p = mpts[vi]
                fallback_pts.append((float(p.x), float(p.y), float(p.z)))
    return pts if pts else fallback_pts


CTRL_RADIUS_CLAMPS: Dict[str, Tuple[float, float]] = {
    "hair": (1.0, 3.2),
    "skirt": (1.2, 2.8),
    "accessory": (1.0, 3.2),
    "torso_root": (17.5, 24.5),
    "torso_hip": (16.0, 22.0),
    "torso_spine1": (16.0, 22.0),
    "torso_spine2": (15.5, 21.5),
    "torso_chest": (18.0, 24.5),
    "torso_neck": (8.0, 11.5),
    "torso_head": (14.5, 19.0),
    "shoulder": (8.5, 12.5),
    "elbow": (7.0, 10.5),
    "wrist": (6.0, 9.0),
    "ik_arm": (5.2, 7.0),
    "hip": (10.5, 14.5),
    "knee": (8.0, 11.5),
    "ankle": (6.8, 9.8),
}


def clamp_ctrl_radius(category: str, raw_r: float, h_scale: float = 1.0) -> float:
    """Clamp controller radius using height-proportional [min, max] bounds."""
    hs = max(0.45, min(1.65, float(h_scale)))
    lo, hi = CTRL_RADIUS_CLAMPS.get(category, (1.5, 15.0))
    return max(lo * hs, min(hi * hs, float(raw_r)))


def sample_clothed_surface_points(geo_group: Optional[str]) -> List[Tuple[float, float, float]]:
    """Sample visible o_body + active visible garment meshes so torso/arm rings clear clothes."""
    if not geo_group or not cmds.objExists(geo_group):
        return []
    pts: List[Tuple[float, float, float]] = []
    skip_kw = (
        "hair", "toufa", "kami", "namida", "tear", "eyelash", "eyeline", "mayuge",
        "tooth", "tang", "acc", "_half", "shoe", "heel", "boot", "sandal", "slipper",
    )
    for shp in cmds.listRelatives(geo_group, allDescendents=True, type="mesh", fullPath=True) or []:
        if cmds.getAttr(f"{shp}.intermediateObject"):
            continue
        par = cmds.listRelatives(shp, parent=True, fullPath=True)
        if not par:
            continue
        tr = par[0]
        full_low = tr.lower()
        short_low = full_low.split("|")[-1]
        if any(k in short_low for k in skip_kw) or "_half" in full_low:
            continue
        # Check visibility up to geo_group
        cur = tr
        vis = True
        while cur and cur != geo_group:
            if cmds.attributeQuery("visibility", node=cur, exists=True) and not cmds.getAttr(f"{cur}.visibility"):
                vis = False
                break
            pars = cmds.listRelatives(cur, parent=True, fullPath=True) or []
            cur = pars[0] if pars else ""
        if not vis:
            continue
        try:
            sel = om2.MSelectionList()
            sel.add(shp)
            fn = om2.MFnMesh(sel.getDagPath(0))
            mpts = fn.getPoints(om2.MSpace.kWorld)
        except Exception:
            continue
        vc = len(mpts)
        if vc <= 0:
            continue
        step = max(1, vc // 250)
        for vi in range(0, vc, step):
            p = mpts[vi]
            pts.append((float(p.x), float(p.y), float(p.z)))
    return pts if pts else sample_body_mesh_points(geo_group)


def normalize_secondary_fk_ctrl_radii(root_group: Optional[str], h_scale: float = 1.0) -> Dict[str, int]:
    """Clamp oversized hair/skirt secondary FK curve CVs in object space without touching transforms."""
    stats: Dict[str, int] = {"hair": 0, "skirt": 0}
    if not root_group or not cmds.objExists(root_group):
        return stats
    hs = max(0.45, min(1.65, float(h_scale)))
    sec_grps = [
        n for n in (cmds.listRelatives(root_group, allDescendents=True, type="transform", fullPath=True) or [])
        if n.split("|")[-1].endswith("_SecondaryFK_GRP")
    ]
    if not sec_grps:
        return stats

    skirt_kw = ("skirt", "_sk_", "cloth", "ribbon", "backsk", "frontsk", "sidesk", "sode", "frill", "cape")
    for sgrp in sec_grps:
        for tr in cmds.listRelatives(sgrp, allDescendents=True, type="transform", fullPath=True) or []:
            shps = cmds.listRelatives(tr, shapes=True, type="nurbsCurve", fullPath=True) or []
            if not shps:
                continue
            full_low = tr.lower()
            short_low = full_low.split("|")[-1]
            if "_fk_hair_grp|" in full_low or "hair" in short_low:
                cat = "hair"
            elif "_fk_clothes_grp|" in full_low or any(k in short_low for k in skirt_kw):
                cat = "skirt"
            else:
                continue

            for shp in shps:
                try:
                    sel = om2.MSelectionList()
                    sel.add(shp)
                    fn_c = om2.MFnNurbsCurve(sel.getDagPath(0))
                    cvs = fn_c.cvPositions(om2.MSpace.kObject)
                    if not cvs or len(cvs) < 4:
                        continue
                    xs = [p.x for p in cvs]
                    ys = [p.y for p in cvs]
                    zs = [p.z for p in cvs]
                    cx = 0.5 * (min(xs) + max(xs))
                    cy = 0.5 * (min(ys) + max(ys))
                    cz = 0.5 * (min(zs) + max(zs))
                    cur_r = max(max(xs) - min(xs), max(ys) - min(ys), max(zs) - min(zs)) * 0.5
                    if cur_r < 1e-4:
                        continue
                    tgt_r = clamp_ctrl_radius(cat, cur_r, hs)
                    scale_f = tgt_r / cur_r

                    # Also keep CV centroid snug to joint pivot
                    c_len = math.sqrt(cx * cx + cy * cy + cz * cz)
                    max_c = 2.2 * hs
                    if c_len > max_c:
                        c_fac = max_c / c_len
                        ncx, ncy, ncz = cx * c_fac, cy * c_fac, cz * c_fac
                    else:
                        ncx, ncy, ncz = cx, cy, cz

                    if abs(scale_f - 1.0) < 0.02 and c_len <= max_c:
                        continue
                    new_cvs = om2.MPointArray()
                    for p in cvs:
                        new_cvs.append(om2.MPoint(
                            ncx + (p.x - cx) * scale_f,
                            ncy + (p.y - cy) * scale_f,
                            ncz + (p.z - cz) * scale_f,
                            p.w,
                        ))
                    fn_c.setCVPositions(new_cvs, om2.MSpace.kObject)
                    fn_c.updateCurve()
                    stats[cat] += 1
                except Exception:
                    pass
    return stats


def measure_character_metrics(
    bone_name_to_node: Optional[Dict[str, str]] = None,
    geo_group: Optional[str] = None,
) -> Dict[str, float]:
    """Measure adaptive height, floor Y (for heels/barefoot), and key joint heights."""
    bmap = bone_name_to_node or {}

    def _jy(*names: str) -> Optional[float]:
        for n in names:
            j = bmap.get(n)
            if j and cmds.objExists(j):
                return float(cmds.xform(j, q=True, ws=True, translation=True)[1])
        return None

    def _jx(*names: str) -> Optional[float]:
        for n in names:
            j = bmap.get(n)
            if j and cmds.objExists(j):
                return float(cmds.xform(j, q=True, ws=True, translation=True)[0])
        return None

    head_y = _jy("cf_j_head", "cm_j_head", "Head", "head")
    hips_y = _jy("cf_j_hips", "cm_j_hips", "Root", "Hips", "hips")
    chest_y = _jy("cf_j_spine03", "cm_j_spine03", "Chest", "chest")
    ankle_y = _jy("cf_j_leg03_L", "cm_j_leg03_L", "cf_j_leg03_R", "cm_j_leg03_R")
    foot_j_y = _jy("cf_j_foot_L", "cm_j_foot_L", "cf_j_foot_R", "cm_j_foot_R")
    toes_j_y = _jy("cf_j_toes_L", "cm_j_toes_L", "cf_j_toes_R", "cm_j_toes_R")
    foot_y = toes_j_y if toes_j_y is not None else (foot_j_y if foot_j_y is not None else ankle_y)
    shd_lx = _jx("cf_j_arm00_L", "cm_j_arm00_L", "Shoulder_L")
    shd_rx = _jx("cf_j_arm00_R", "cm_j_arm00_R", "Shoulder_R")

    # Compute foot_floor_y strictly from bare o_body foot vertices + visible active shoes (NEVER whole Geo_GRP bbox!)
    foot_floor_y = None
    geo_max_y = None
    if geo_group and cmds.objExists(geo_group):
        cand_min_ys: List[float] = []
        shoe_kw = ("shoe", "heel", "boot", "sandal", "slipper")
        for shp in cmds.listRelatives(geo_group, allDescendents=True, type="mesh", fullPath=True) or []:
            try:
                if cmds.getAttr(f"{shp}.intermediateObject"):
                    continue
                pars = cmds.listRelatives(shp, parent=True, fullPath=True) or []
                if not pars:
                    continue
                tr = pars[0]
                full_low = tr.lower()
                short_low = full_low.split("|")[-1].split(":")[-1]
                is_body = is_real_body_mesh(tr)
                is_shoe = ("_outfits_grp" in full_low) and ("_half" not in full_low) and any(k in short_low for k in shoe_kw)
                if not (is_body or is_shoe):
                    continue
                if is_shoe:
                    cur = tr
                    vis = True
                    while cur and cur != geo_group:
                        if cmds.attributeQuery("visibility", node=cur, exists=True) and not cmds.getAttr(f"{cur}.visibility"):
                            vis = False
                            break
                        ps = cmds.listRelatives(cur, parent=True, fullPath=True) or []
                        cur = ps[0] if ps else ""
                    if not vis:
                        continue
                sel = om2.MSelectionList()
                sel.add(shp)
                fn_m = om2.MFnMesh(sel.getDagPath(0))
                mpts = fn_m.getPoints(om2.MSpace.kWorld)
                if not mpts:
                    continue
                if is_body:
                    max_y_b = max(float(p.y) for p in mpts)
                    geo_max_y = max(geo_max_y, max_y_b) if geo_max_y is not None else max_y_b
                if ankle_y is not None:
                    lo_b = ankle_y - 18.0
                    band_ys = [float(p.y) for p in mpts if lo_b <= float(p.y) <= ankle_y + 2.0]
                    if band_ys:
                        cand_min_ys.append(min(band_ys))
                else:
                    cand_min_ys.append(min(float(p.y) for p in mpts))
            except Exception:
                pass
        if cand_min_ys:
            raw_floor = min(cand_min_ys)
            if ankle_y is not None:
                foot_floor_y = max(ankle_y - 18.0, min(ankle_y, raw_floor))
            else:
                foot_floor_y = raw_floor

    if foot_floor_y is None:
        ref_vals = [v for v in (foot_j_y, toes_j_y) if v is not None]
        if ref_vals:
            foot_floor_y = min(ref_vals) - 1.5
        elif ankle_y is not None:
            foot_floor_y = ankle_y - 6.0
        else:
            foot_floor_y = 0.0

    base_y = foot_floor_y
    if head_y is None:
        head_y = (geo_max_y - 18.0) if geo_max_y is not None else 142.0
    char_h = max(60.0, (head_y - base_y) * 1.15)
    h_scale = max(0.45, min(1.65, char_h / 158.0))

    if hips_y is None:
        hips_y = base_y + char_h * 0.56
    if chest_y is None:
        chest_y = base_y + char_h * 0.78

    head_top_y = head_y + 22.0 * h_scale
    if geo_group and cmds.objExists(geo_group):
        try:
            max_h_cand = head_top_y
            for shp in cmds.listRelatives(geo_group, allDescendents=True, type="mesh", fullPath=True) or []:
                if cmds.getAttr(f"{shp}.intermediateObject"):
                    continue
                par = cmds.listRelatives(shp, parent=True, fullPath=True)
                if not par:
                    continue
                low = par[0].split("|")[-1].lower()
                if any(k in low for k in ("face", "head", "hair", "kami", "toufa", "hat", "acs")):
                    mbb = cmds.exactWorldBoundingBox(shp)
                    if head_y + 38.0 * h_scale >= mbb[4] > max_h_cand:
                        max_h_cand = float(mbb[4])
            head_top_y = max_h_cand
        except Exception:
            pass

    shd_half = abs(shd_lx - shd_rx) * 0.5 if (shd_lx is not None and shd_rx is not None) else (15.0 * h_scale)
    return {
        "height": char_h,
        "h_scale": h_scale,
        "base_y": base_y,
        "foot_floor_y": foot_floor_y,
        "hips_y": hips_y,
        "chest_y": chest_y,
        "head_y": head_y,
        "head_top_y": head_top_y,
        "shd_half_w": max(6.0, shd_half),
    }


def measure_local_radius(
    pts: List[Tuple[float, float, float]],
    pos: Tuple[float, float, float],
    axis: str = "y",
    band: float = 2.5,
    max_perp: float = 16.0,
    margin: float = 1.5,
    min_r: float = 1.0,
    max_r: float = 18.0,
    fallback: float = 5.0,
) -> float:
    """Measure true cross-sectional radius around `pos` without blocking small-body shrinkage."""
    if not pts:
        return max(min_r, min(max_r, fallback))
    px, py, pz = pos
    if axis == "x":
        rads = [
            ((p[1] - py) ** 2 + (p[2] - pz) ** 2) ** 0.5
            for p in pts
            if abs(p[0] - px) < band and abs(p[1] - py) < max_perp and abs(p[2] - pz) < max_perp
        ]
    else:
        rads = [
            ((p[0] - px) ** 2 + (p[2] - pz) ** 2) ** 0.5
            for p in pts
            if abs(p[1] - py) < band and abs(p[0] - px) < max_perp and abs(p[2] - pz) < max_perp
        ]
    if not rads:
        return max(min_r, min(max_r, fallback))
    return max(min_r, min(max_r, max(rads) + margin))


def measure_foot_bounds(
    pts: List[Tuple[float, float, float]],
    ankle_pos: Tuple[float, float, float],
    toes_pos: Tuple[float, float, float],
    foot_floor_y: float,
    h_scale: float,
) -> Tuple[float, float, float, Tuple[float, float, float]]:
    """Measure adaptive foot box (width, height, length, world_center) from local foot vertices."""
    ax, ay, az = ankle_pos
    tx, _, tz = toes_pos
    cx_est = 0.5 * (ax + tx)
    cz_est = 0.5 * (az + tz)
    foot_pts = [
        p for p in pts
        if abs(p[0] - cx_est) < 9.0 * h_scale
        and (foot_floor_y - 1.0) <= p[1] <= (ay + 4.0 * h_scale)
        and (az - 10.0 * h_scale) <= p[2] <= (tz + 12.0 * h_scale)
    ]
    if len(foot_pts) >= 8:
        xs = [p[0] for p in foot_pts]
        zs = [p[2] for p in foot_pts]
        w = max(5.5 * h_scale, (max(xs) - min(xs)) + 2.4 * h_scale)
        l = max(12.0 * h_scale, (max(zs) - min(zs)) + 2.8 * h_scale)
        cx = 0.5 * (min(xs) + max(xs))
        cz = 0.5 * (min(zs) + max(zs))
    else:
        w = 10.5 * h_scale
        l = max(14.0 * h_scale, abs(tz - az) + 11.0 * h_scale)
        cx = ax
        cz = az + 4.0 * h_scale
    h = 2.6 * h_scale
    return w, h, l, (cx, foot_floor_y, cz)


def measure_chain_seg_length(joints: List[str], fallback: float = 4.0) -> float:
    """Compute average segment length along a joint chain."""
    if len(joints) < 2:
        return fallback
    dists = []
    for i in range(len(joints) - 1):
        if cmds.objExists(joints[i]) and cmds.objExists(joints[i + 1]):
            p0 = cmds.xform(joints[i], q=True, ws=True, translation=True)
            p1 = cmds.xform(joints[i + 1], q=True, ws=True, translation=True)
            dists.append(math.dist(p0, p1))
    return (sum(dists) / len(dists)) if dists else fallback


def _set_color(node: str, color_idx: int, line_width: float = 2.0, on_top: bool = True) -> None:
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


def _make_rect_curve(name: str, w: float, h: float, color_idx: int) -> str:
    hw, hh = w * 0.5, h * 0.5
    pts = [(-hw, -hh, 0), (hw, -hh, 0), (hw, hh, 0), (-hw, hh, 0), (-hw, -hh, 0)]
    crv = cmds.curve(degree=1, point=pts, name=name)
    _set_color(crv, color_idx)
    return crv


def _make_nurbs_box_ctrl(name: str, pos: Tuple[float, float, float], size: float = 8.0, color_idx: int = 17) -> str:
    ctrl = _make_rect_curve(name, size, size, color_idx)
    cmds.xform(ctrl, ws=True, translation=pos)
    for attr in ("sx", "sy", "sz", "v"):
        cmds.setAttr(f"{ctrl}.{attr}", lock=True, keyable=False, channelBox=False)
    return ctrl


def _sanitize_enum_label(raw: str, idx: int) -> str:
    clean = (raw or f"Item_{idx}").replace(":", "_").replace("=", "_").strip()
    return clean if clean else f"Item_{idx}"


def _add_template_label(text: str, pos: Tuple[float, float, float], scale: float, parent: str, name_hint: str) -> None:
    """Create crisp non-selectable viewport curve text inside a 3D GUI board."""
    try:
        res = cmds.textCurves(text=text, font="Arial", ch=False, name=sanitize_maya_name(name_hint + "_lbl"))
        txt_grp = res[0]
        bb = cmds.exactWorldBoundingBox(txt_grp)
        cx = (bb[0] + bb[3]) * 0.5
        cy = (bb[1] + bb[4]) * 0.5
        cmds.move(-cx, -cy, 0, txt_grp, r=True)
        cmds.makeIdentity(txt_grp, apply=True, translate=True)
        txt_grp = cmds.ls(cmds.parent(txt_grp, parent)[0], long=True)[0]
        cmds.setAttr(f"{txt_grp}.translate", pos[0], pos[1], pos[2])
        cmds.setAttr(f"{txt_grp}.scale", scale, scale, scale)
        cmds.setAttr(f"{txt_grp}.overrideEnabled", 1)
        cmds.setAttr(f"{txt_grp}.overrideDisplayType", 1)
    except Exception:
        pass


def _add_viewport_nameplate(text: str, local_pos: Tuple[float, float, float], parent: str, name_hint: str) -> Optional[str]:
    """Create a non-selectable 3D viewport annotation showing UTF-8 Chinese character name."""
    try:
        loc = cmds.spaceLocator(name=sanitize_maya_name(name_hint + "_loc"))[0]
        loc = cmds.ls(cmds.parent(loc, parent)[0], long=True)[0]
        cmds.setAttr(f"{loc}.translate", 0.0, 0.0, 0.0)
        for shp in cmds.listRelatives(loc, shapes=True, fullPath=True) or []:
            cmds.setAttr(f"{shp}.visibility", 0)
        ann_shp = cmds.annotate(loc, tx=text, p=local_pos)
        ann_tr = cmds.listRelatives(ann_shp, parent=True, fullPath=True)[0]
        ann_tr = cmds.rename(ann_tr, sanitize_maya_name(name_hint))
        ann_tr = cmds.ls(cmds.parent(ann_tr, parent)[0], long=True)[0]
        ann_shp = cmds.listRelatives(ann_tr, shapes=True, fullPath=True)[0]
        cmds.setAttr(f"{ann_shp}.displayArrow", 0)
        cmds.setAttr(f"{ann_shp}.overrideEnabled", 1)
        cmds.setAttr(f"{ann_shp}.overrideDisplayType", 2)  # Reference (non-selectable)
        return ann_tr
    except Exception:
        return None


def _world_delta_to_parent_local(delta_w: Tuple[float, float, float], node: str) -> Tuple[float, float, float]:
    """Convert a world-space displacement vector (cm) into node's parent-space local vector."""
    parents = cmds.listRelatives(node, parent=True, fullPath=True)
    if not parents:
        return delta_w
    try:
        m = om2.MMatrix(cmds.xform(parents[0], q=True, ws=True, matrix=True))
        inv = m.inverse()
        v = om2.MVector(delta_w[0], delta_w[1], delta_w[2]) * inv
        return (float(v.x), float(v.y), float(v.z))
    except Exception:
        return delta_w


def tag_char_display_name(node: str, char_name: str) -> None:
    """Store the original UTF-8 character name on a Maya node for UI display."""
    if not node or not cmds.objExists(node) or not char_name:
        return
    try:
        if not cmds.attributeQuery("kkCharName", node=node, exists=True):
            cmds.addAttr(node, longName="kkCharName", dataType="string")
        cmds.setAttr(f"{node}.kkCharName", str(char_name), type="string")
    except Exception:
        pass


def get_char_display_name(node: str) -> str:
    """Read stored UTF-8 character name from a Maya node, or fallback to short name."""
    if node and cmds.objExists(node) and cmds.attributeQuery("kkCharName", node=node, exists=True):
        try:
            val = cmds.getAttr(f"{node}.kkCharName")
            if val:
                return str(val)
        except Exception:
            pass
    return node.split("|")[-1] if node else ""


def fit_sphere_least_squares(
    points: List[Tuple[float, float, float]],
    min_r: float = 0.8,
    max_r: float = 12.0,
) -> Optional[Tuple[Tuple[float, float, float], float]]:
    """Algebraic least-squares sphere fit in pure Python (no numpy dependency)."""
    if not points or len(points) < 8:
        return None
    mx = sum(p[0] for p in points) / len(points)
    my = sum(p[1] for p in points) / len(points)
    mz = sum(p[2] for p in points) / len(points)

    # Solve 4x4 normal equations for [2*cx, 2*cy, 2*cz, d] in centered coordinates
    ata = [[0.0] * 4 for _ in range(4)]
    atb = [0.0] * 4
    for px, py, pz in points:
        x, y, z = px - mx, py - my, pz - mz
        row = (2.0 * x, 2.0 * y, 2.0 * z, 1.0)
        rhs = x * x + y * y + z * z
        for i in range(4):
            ri = row[i]
            atb[i] += ri * rhs
            for j in range(4):
                ata[i][j] += ri * row[j]
    for i in range(4):
        ata[i][i] += 1e-8

    # Gauss-Jordan elimination with partial pivoting
    aug = [ata[i][:] + [atb[i]] for i in range(4)]
    for col in range(4):
        piv = max(range(col, 4), key=lambda r: abs(aug[r][col]))
        if abs(aug[piv][col]) < 1e-10:
            return None
        if piv != col:
            aug[col], aug[piv] = aug[piv], aug[col]
        dv = aug[col][col]
        for j in range(col, 5):
            aug[col][j] /= dv
        for r in range(4):
            if r != col:
                fac = aug[r][col]
                for j in range(col, 5):
                    aug[r][j] -= fac * aug[col][j]

    cx, cy, cz, d = aug[0][4], aug[1][4], aug[2][4], aug[3][4]
    r_sq = cx * cx + cy * cy + cz * cz + d
    if r_sq <= 1e-6:
        return None
    rad = math.sqrt(r_sq)
    if rad < min_r or rad > max_r:
        return None
    return (cx + mx, cy + my, cz + mz), rad


def _probe_tex_alpha_bbox(tex_path: str) -> Optional[Tuple[float, float, float, float]]:
    """Return opaque pixel bounding box (u_min, u_max, v_min, v_max) in [0, 1] (V=0 bottom)."""
    if not tex_path or not os.path.isfile(tex_path):
        return None
    try:
        img = om2.MImage()
        img.readFromFile(tex_path)
        w, h = img.getSize()
        if w <= 0 or h <= 0:
            return None
        buf = (ctypes.c_ubyte * (w * h * 4)).from_address(int(img.pixels()))
        step_x = max(1, w // 128)
        step_y = max(1, h // 128)
        min_x, max_x, min_y, max_y = w, -1, h, -1
        for y in range(0, h, step_y):
            row_off = y * w
            for x in range(0, w, step_x):
                if buf[(row_off + x) * 4 + 3] > 20:
                    if x < min_x:
                        min_x = x
                    if x > max_x:
                        max_x = x
                    if y < min_y:
                        min_y = y
                    if y > max_y:
                        max_y = y
        if max_x < 0:
            return None
        return (min_x / float(w), (max_x + 1) / float(w), min_y / float(h), (max_y + 1) / float(h))
    except Exception:
        return None


def _fit_uv_jacobian(
    u_vals: List[float],
    v_vals: List[float],
    x_vals: List[float],
    y_vals: List[float],
) -> Optional[Tuple[float, float, float, float]]:
    """Fit linear Jacobian (du/dx, du/dy, dv/dx, dv/dy) from world XY to mesh UV."""
    n = len(u_vals)
    if n < 4:
        return None
    mx = sum(x_vals) / n
    my = sum(y_vals) / n
    mu = sum(u_vals) / n
    mv = sum(v_vals) / n
    sxx = sxy = syy = sxu = syu = sxv = syv = 0.0
    for x, y, u, v in zip(x_vals, y_vals, u_vals, v_vals):
        dx, dy = x - mx, y - my
        du, dv = u - mu, v - mv
        sxx += dx * dx
        sxy += dx * dy
        syy += dy * dy
        sxu += dx * du
        syu += dy * du
        sxv += dx * dv
        syv += dy * dv
    det = sxx * syy - sxy * sxy
    if abs(det) < 1e-10:
        return None
    du_dx = (syy * sxu - sxy * syu) / det
    du_dy = (-sxy * sxu + sxx * syu) / det
    dv_dx = (syy * sxv - sxy * syv) / det
    dv_dy = (-sxy * sxv + sxx * syv) / det
    if abs(du_dx * dv_dy - du_dy * dv_dx) < 1e-5:
        return None
    return (du_dx, du_dy, dv_dx, dv_dy)


def find_bone_ci(bmap: Dict[str, str], *names: str) -> Optional[str]:
    """Lookup a bone in `bmap` with exact match first, then case-insensitive fallback."""
    if not bmap:
        return None
    for n in names:
        j = bmap.get(n)
        if j and cmds.objExists(j):
            return j
    lower_map = {str(k).lower(): v for k, v in bmap.items()}
    for n in names:
        j = lower_map.get(str(n).lower())
        if j and cmds.objExists(j):
            return j
    return None


def _find_iris_mesh_and_shader(side: str, geo_group: Optional[str]) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    """Locate the iris decal mesh (never sclera `sirome`/`alpha_hit`) and its best matching shader."""
    s_low = side.lower()
    if geo_group and cmds.objExists(geo_group):
        xforms = cmds.listRelatives(geo_group, allDescendents=True, type="transform", fullPath=True) or []
    else:
        xforms = cmds.ls("*Ohitomi*", "*ohitomi*", "*hitomi*", "*iris*", type="transform", long=True) or []

    candidates: List[Tuple[int, str, str, str]] = []
    for xf in xforms:
        short_low = xf.split("|")[-1].lower()
        shps = [
            s for s in (cmds.listRelatives(xf, shapes=True, type="mesh", fullPath=True) or [])
            if not cmds.getAttr(f"{s}.intermediateObject")
        ]
        if not shps:
            continue
        shp = shps[0]
        sgs = list(dict.fromkeys(cmds.listConnections(shp, type="shadingEngine") or []))
        shds: List[str] = []
        for sg in sgs:
            shds.extend(cmds.listConnections(f"{sg}.surfaceShader", s=True, d=False) or [])
        shds = list(dict.fromkeys(shds))
        # Multi-material SG: prefer shader explicitly named for iris (`hitomi`/`kkutseye`/`toon_eye_lod`)
        best_shd = ""
        best_rank = 99
        for cand_s in shds:
            sl = cand_s.lower()
            if "sirome" in sl or "alpha_hit" in sl:
                continue
            if any(k in sl for k in ("hitomi", "kkutseye", "toon_eye_lod")):
                rk = 0
            elif "eyew" in sl and ("hitomi" not in short_low and "iris" not in short_low):
                continue
            else:
                rk = 1
            if rk < best_rank:
                best_rank = rk
                best_shd = cand_s
        if not best_shd:
            continue
        shd_low = best_shd.lower()

        if f"ohitomi_{s_low}02" in short_low:
            candidates.append((0, xf, shp, best_shd))
        elif f"ohitomi_{s_low}" in short_low and ("hitomi" in shd_low or "kkutseye" in shd_low or "toon_eye_lod" in shd_low):
            candidates.append((1, xf, shp, best_shd))
        elif ("hitomi" in short_low or "iris" in short_low) and (
            f"_{s_low}" in short_low or short_low.endswith(s_low) or f"{s_low}_" in short_low
        ):
            candidates.append((2, xf, shp, best_shd))
    if not candidates:
        return None, None, None
    candidates.sort(key=lambda item: item[0])
    _, xf, shp, shd = candidates[0]
    return xf, shp, shd


def find_iris_decal_info(
    side: str,
    geo_group: Optional[str] = None,
    fallback_pos: Optional[Tuple[float, float, float]] = None,
) -> Optional[dict]:
    """Inspect iris mesh, sphere-fit fallback center, UV Jacobian, shader place2dTexture & safe limits."""
    xf, shp, shd = _find_iris_mesh_and_shader(side, geo_group)
    if not shp:
        if fallback_pos is None:
            return None
        return {
            "side": side, "mesh_transform": None, "mesh_shape": None, "shader": None,
            "world_center": fallback_pos, "sphere_center": (fallback_pos[0], fallback_pos[1], fallback_pos[2] - 3.2),
            "sphere_radius": 3.2, "is_uv_capable": False, "uv_fail_reason": "no_iris_mesh",
        }

    sel = om2.MSelectionList()
    sel.add(shp)
    fn = om2.MFnMesh(sel.getDagPath(0))
    mpts = fn.getPoints(om2.MSpace.kWorld)
    pts = [(float(p.x), float(p.y), float(p.z)) for p in mpts]
    bb = cmds.exactWorldBoundingBox(shp)
    wc = (0.5 * (bb[0] + bb[3]), 0.5 * (bb[1] + bb[4]), 0.5 * (bb[2] + bb[5]))

    fit = fit_sphere_least_squares(pts)
    if fit is not None:
        sph_c, sph_r = fit
        # Ensure sphere center sits behind the iris surface (-Z relative to character front)
        if sph_c[2] > wc[2]:
            sph_c = (wc[0], wc[1], wc[2] - min(4.2, max(2.2, sph_r)))
    else:
        sph_r = 3.2
        sph_c = (wc[0], wc[1], wc[2] - sph_r)

    info: dict = {
        "side": side, "mesh_transform": xf, "mesh_shape": shp, "shader": shd,
        "world_center": wc, "sphere_center": sph_c, "sphere_radius": sph_r,
        "is_uv_capable": False, "uv_fail_reason": "",
    }
    if not shd or not cmds.objExists(shd):
        info["uv_fail_reason"] = "no_shader"
        return info

    us, vs = fn.getUVs()
    u_vals: List[float] = []
    v_vals: List[float] = []
    x_vals: List[float] = []
    y_vals: List[float] = []
    for fi in range(fn.numPolygons):
        fv = fn.getPolygonVertices(fi)
        for li in range(len(fv)):
            vi = fv[li]
            uid = fn.getPolygonUVid(fi, li)
            u_vals.append(float(us[uid]))
            v_vals.append(float(vs[uid]))
            x_vals.append(pts[vi][0])
            y_vals.append(pts[vi][1])
    if not u_vals:
        info["uv_fail_reason"] = "no_uvs"
        return info

    uv_u_min, uv_u_max = min(u_vals), max(u_vals)
    uv_v_min, uv_v_max = min(v_vals), max(v_vals)
    jac = _fit_uv_jacobian(u_vals, v_vals, x_vals, y_vals)
    if jac is None:
        info["uv_fail_reason"] = "degenerate_jacobian"
        return info

    hist = cmds.listHistory(shd, pruneDagObjects=True) or []
    files = list(dict.fromkeys(n for n in hist if cmds.nodeType(n) == "file"))
    # Handle Maya auto-suffixed duplicate file nodes (`_albedo_file1`, etc.) and direct opacity/color links
    albedo_file = next((n for n in files if re.search(r"_albedo_file\d*$", n)), None)
    if not albedo_file:
        for attr_c in ("baseColor", "color", "opacityR", "opacity"):
            if not cmds.attributeQuery(attr_c, node=shd, exists=True):
                continue
            sub_h = cmds.listHistory(f"{shd}.{attr_c}", pruneDagObjects=True) or []
            cand_f = next(
                (n for n in sub_h if cmds.nodeType(n) == "file" and not re.search(r"_(eyeHL|hl|alpha|line|blush|nipple|underhair)", n, re.I)),
                None,
            )
            if cand_f:
                albedo_file = cand_f
                break
    if not albedo_file:
        info["uv_fail_reason"] = "no_albedo_file"
        return info
    p2ds = list(dict.fromkeys(cmds.listConnections(f"{albedo_file}.uvCoord", s=True, d=False, type="place2dTexture") or []))
    if not p2ds:
        info["uv_fail_reason"] = f"no_p2d({albedo_file})"
        return info
    albedo_p2d = p2ds[0]
    tex_path = str(cmds.getAttr(f"{albedo_file}.fileTextureName") or "")
    abbox = _probe_tex_alpha_bbox(tex_path)
    if abbox is None:
        info["uv_fail_reason"] = f"no_alpha_bbox({os.path.basename(tex_path)})"
        return info
    a_umin, a_umax, a_vmin, a_vmax = abbox
    # Accept narrower transparent borders down to 2% (still rejects opaque full-square `sirome`)
    if not (a_umin >= 0.02 and a_umax <= 0.98 and a_vmin >= 0.02 and a_vmax <= 0.98):
        info["uv_fail_reason"] = f"no_alpha_padding(abbox={tuple(round(v,3) for v in abbox)})"
        return info

    ru = float(cmds.getAttr(f"{albedo_p2d}.repeatU"))
    rv = float(cmds.getAttr(f"{albedo_p2d}.repeatV"))
    ou = float(cmds.getAttr(f"{albedo_p2d}.offsetU"))
    ov = float(cmds.getAttr(f"{albedo_p2d}.offsetV"))
    if abs(ru) < 1e-4 or abs(rv) < 1e-4:
        info["uv_fail_reason"] = f"zero_repeat({ru},{rv})"
        return info

    # Wrap-free bounds for offsetU/V when wrapU/V=1 (prevents opposite iris edge from wrapping back in)
    tex_u_min = min(uv_u_min * ru + ou, uv_u_max * ru + ou)
    tex_u_max = max(uv_u_min * ru + ou, uv_u_max * ru + ou)
    tex_v_min = min(uv_v_min * rv + ov, uv_v_max * rv + ov)
    tex_v_max = max(uv_v_min * rv + ov, uv_v_max * rv + ov)
    pad_u = min(0.02, 0.25 * (a_umin + (1.0 - a_umax)))
    pad_v = min(0.02, 0.25 * (a_vmin + (1.0 - a_vmax)))
    safe_du_min = (a_umax - 1.0 + pad_u) - tex_u_min
    safe_du_max = (a_umin + 1.0 - pad_u) - tex_u_max
    safe_dv_min = (a_vmax - 1.0 + pad_v) - tex_v_min
    safe_dv_max = (a_vmin + 1.0 - pad_v) - tex_v_max
    if safe_du_min > safe_du_max or safe_dv_min > safe_dv_max:
        info["uv_fail_reason"] = f"wrap_bounds_invalid(u=[{safe_du_min:.3f},{safe_du_max:.3f}],v=[{safe_dv_min:.3f},{safe_dv_max:.3f}])"
        return info

    hl_nodes: List[dict] = []
    for hl_file in files:
        if not re.search(r"_eyeHL(Up|Down)_file\d*$", hl_file):
            continue
        hp2ds = list(dict.fromkeys(cmds.listConnections(f"{hl_file}.uvCoord", s=True, d=False, type="place2dTexture") or []))
        if not hp2ds:
            continue
        hp2d = hp2ds[0]
        pma_u_con = cmds.listConnections(f"{hp2d}.offsetU", s=True, d=False, type="plusMinusAverage") or []
        pma_v_con = cmds.listConnections(f"{hp2d}.offsetV", s=True, d=False, type="plusMinusAverage") or []
        hl_nodes.append({
            "file": hl_file,
            "p2d": hp2d,
            "pma_u": pma_u_con[0] if pma_u_con else None,
            "pma_v": pma_v_con[0] if pma_v_con else None,
            "repeat": (float(cmds.getAttr(f"{hp2d}.repeatU")), float(cmds.getAttr(f"{hp2d}.repeatV"))),
            "base_offset": (float(cmds.getAttr(f"{hp2d}.offsetU")), float(cmds.getAttr(f"{hp2d}.offsetV"))),
        })

    info.update({
        "is_uv_capable": True,
        "uv_bounds": (uv_u_min, uv_u_max, uv_v_min, uv_v_max),
        "alpha_bbox": abbox,
        "jacobian": jac,
        "albedo_file": albedo_file,
        "albedo_p2d": albedo_p2d,
        "albedo_repeat": (ru, rv),
        "albedo_base_offset": (ou, ov),
        "safe_du_bounds": (safe_du_min, safe_du_max),
        "safe_dv_bounds": (safe_dv_min, safe_dv_max),
        "travel_u_mesh": 0.28 * (uv_u_max - uv_u_min),
        "travel_v_mesh": 0.22 * (uv_v_max - uv_v_min),
        "hl_nodes": hl_nodes,
    })
    return info


def _connect_pma_additive(pma_node: str, src_plug: str) -> None:
    """Append `src_plug` to the next free input1D slot on a plusMinusAverage node."""
    used = set(cmds.getAttr(f"{pma_node}.input1D", multiIndices=True) or [])
    slot = 2 if (0 in used or 1 in used) else 0
    while slot in used:
        slot += 1
    cmds.connectAttr(src_plug, f"{pma_node}.input1D[{slot}]", force=True)


def _wire_p2d_offset_plug(
    prefix: str,
    side: str,
    tag: str,
    p2d: str,
    existing_pma_u: Optional[str],
    existing_pma_v: Optional[str],
    base_ou: float,
    base_ov: float,
    du_plug: str,
    dv_plug: str,
) -> None:
    """Add gaze UV offset without overwriting base offset or EyeHighlightOffsetU/V."""
    for axis, attr_name, existing_pma, base_val, src_plug in (
        ("U", "offsetU", existing_pma_u, base_ou, du_plug),
        ("V", "offsetV", existing_pma_v, base_ov, dv_plug),
    ):
        if existing_pma and cmds.objExists(existing_pma):
            _connect_pma_additive(existing_pma, src_plug)
        else:
            pma = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_{tag}_off{axis}_{side}"))
            cmds.setAttr(f"{pma}.input1D[0]", base_val)
            cmds.connectAttr(src_plug, f"{pma}.input1D[1]", force=True)
            cmds.connectAttr(f"{pma}.output1D", f"{p2d}.{attr_name}", force=True)


def wire_dual_mode_eye_gaze(
    prefix: str,
    aim_ctrl: str,
    sub_ctrls: Dict[str, str],
    head_ref: str,
    eye_constraints: Optional[Dict[str, str]] = None,
    eye_joints: Optional[Dict[str, str]] = None,
    geo_group: Optional[str] = None,
    eye_infos: Optional[Dict[str, dict]] = None,
) -> Dict[str, object]:
    """Wire game-style UV-sliding gaze (`UV_Game`) with least-squares 3D bone fallback (`Bone_3D`).

    Preserves `aim_ctrl`, `sub_ctrls`, `EyelidFollow`, and `{shd_name}_eyeParams.EyeHighlightOffsetU/V`.
    """
    infos = dict(eye_infos or {})
    for side in ("L", "R"):
        if side not in infos:
            fallback = None
            jnt = (eye_joints or {}).get(side)
            if jnt and cmds.objExists(jnt):
                p = cmds.xform(jnt, q=True, ws=True, translation=True)
                fallback = (float(p[0]), float(p[1]), float(p[2]))
            found = find_iris_decal_info(side, geo_group=geo_group, fallback_pos=fallback)
            if found:
                infos[side] = found

    uv_sides = [s for s in ("L", "R") if infos.get(s, {}).get("is_uv_capable")]
    for side in ("L", "R"):
        if side not in uv_sides:
            info_s = infos.get(side) or {}
            reason = info_s.get("uv_fail_reason") or "not_found"
            m_name = str(info_s.get("mesh_transform") or "").split("|")[-1]
            s_name = str(info_s.get("shader") or "")
            jnt = (eye_joints or {}).get(side)
            j_warn = ""
            if info_s.get("mesh_shape") and jnt and cmds.objExists(jnt):
                sks = [h for h in (cmds.listHistory(info_s["mesh_shape"], pruneDagObjects=True) or []) if cmds.nodeType(h) == "skinCluster"]
                if sks:
                    infs = [i.split("|")[-1].lower() for i in (cmds.skinCluster(sks[0], q=True, influence=True) or [])]
                    if jnt.split("|")[-1].lower() not in infs:
                        j_warn = f" | 警告: 虹膜未蒙皮到眼骨 {jnt.split('|')[-1]} (infs={infs[:4]})，Bone_3D 也将无效!"
            cmds.warning(f"[KK_Maya] {prefix} {side} 眼未启用 UV_Game，已回退 Bone_3D (mesh={m_name}, shd={s_name}, reason={reason}){j_warn}")
    default_mode = 0 if uv_sides else 1

    if not cmds.attributeQuery("EyeMode", node=aim_ctrl, exists=True):
        cmds.addAttr(aim_ctrl, longName="EyeMode", niceName="视线驱动模式", attributeType="enum", enumName="UV_Game:Bone_3D", defaultValue=default_mode, keyable=True)
    if not cmds.attributeQuery("EyeRangeH", node=aim_ctrl, exists=True):
        cmds.addAttr(aim_ctrl, longName="EyeRangeH", niceName="水平视线范围", attributeType="double", min=5.0, max=75.0, defaultValue=35.0, keyable=True)
    if not cmds.attributeQuery("EyeRangeV", node=aim_ctrl, exists=True):
        cmds.addAttr(aim_ctrl, longName="EyeRangeV", niceName="垂直视线范围", attributeType="double", min=5.0, max=60.0, defaultValue=28.0, keyable=True)
    if not cmds.attributeQuery("EyeSensitivity", node=aim_ctrl, exists=True):
        cmds.addAttr(aim_ctrl, longName="EyeSensitivity", niceName="视线灵敏度", attributeType="double", min=0.1, max=3.0, defaultValue=1.0, keyable=True)

    if not uv_sides:
        return {"uv_sides": [], "default_mode": default_mode, "gaze_refs": {}}

    # Mode gates: is_uv = (EyeMode == 0), is_bone = 1 - is_uv
    cond_uv = cmds.createNode("condition", name=sanitize_maya_name(f"{prefix}_eyeModeIsUV"))
    cmds.setAttr(f"{cond_uv}.operation", 0)
    cmds.setAttr(f"{cond_uv}.secondTerm", 0.0)
    cmds.setAttr(f"{cond_uv}.colorIfTrueR", 1.0)
    cmds.setAttr(f"{cond_uv}.colorIfFalseR", 0.0)
    cmds.connectAttr(f"{aim_ctrl}.EyeMode", f"{cond_uv}.firstTerm", force=True)

    rev_bone = cmds.createNode("reverse", name=sanitize_maya_name(f"{prefix}_eyeModeIsBone"))
    cmds.connectAttr(f"{cond_uv}.outColorR", f"{rev_bone}.inputX", force=True)

    # Gate bone rotation constraints so UV_Game keeps iris bones cleanly at rest (0-clipping, works on 0-weight meshes!)
    for side, pc in (eye_constraints or {}).items():
        if not pc or not cmds.objExists(pc):
            continue
        jnt = (eye_joints or {}).get(side)
        if jnt and cmds.objExists(jnt):
            try:
                rt = cmds.getAttr(f"{jnt}.translate")[0]
                rr = cmds.getAttr(f"{jnt}.rotate")[0]
                cmds.setAttr(f"{pc}.restTranslate", rt[0], rt[1], rt[2], type="double3")
                cmds.setAttr(f"{pc}.restRotate", rr[0], rr[1], rr[2], type="double3")
                cmds.setAttr(f"{pc}.enableRestPosition", 1)
            except Exception:
                pass
        w_aliases = cmds.parentConstraint(pc, q=True, weightAliasList=True) or []
        for wa in w_aliases:
            try:
                cmds.connectAttr(f"{rev_bone}.outputX", f"{pc}.{wa}", force=True)
            except Exception:
                pass

    gaze_refs: Dict[str, str] = {}
    for side in uv_sides:
        info = infos[side]
        sub_c = sub_ctrls.get(side) or aim_ctrl
        if not cmds.objExists(sub_c) or not cmds.objExists(head_ref):
            continue
        wc = info["world_center"]
        g_zero = cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_EyeGazeZero_{side}"), parent=head_ref)
        g_zero = cmds.ls(g_zero, long=True)[0]
        cmds.xform(g_zero, ws=True, translation=wc)
        cmds.xform(g_zero, ws=True, rotation=(0.0, 0.0, 0.0))
        gaze_refs[side] = g_zero

        # Pure DG matrix gaze vector (zero aimConstraint / unitConversion so Maya 2027 VP2 stays live!)
        mm_g = cmds.createNode("multMatrix", name=sanitize_maya_name(f"{prefix}_eyeGazeMM_{side}"))
        cmds.connectAttr(f"{sub_c}.worldMatrix[0]", f"{mm_g}.matrixIn[0]", force=True)
        cmds.connectAttr(f"{g_zero}.worldInverseMatrix[0]", f"{mm_g}.matrixIn[1]", force=True)
        dm_g = cmds.createNode("decomposeMatrix", name=sanitize_maya_name(f"{prefix}_eyeGazeDM_{side}"))
        cmds.connectAttr(f"{mm_g}.matrixSum", f"{dm_g}.inputMatrix", force=True)

        rest_x = float(cmds.getAttr(f"{dm_g}.outputTranslateX"))
        rest_y = float(cmds.getAttr(f"{dm_g}.outputTranslateY"))
        rest_z = float(cmds.getAttr(f"{dm_g}.outputTranslateZ"))
        dist_z = max(10.0, abs(rest_z))

        pma_dx = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_eyeGazeDX_{side}"))
        cmds.setAttr(f"{pma_dx}.operation", 2)
        cmds.connectAttr(f"{dm_g}.outputTranslateX", f"{pma_dx}.input1D[0]", force=True)
        cmds.setAttr(f"{pma_dx}.input1D[1]", rest_x)

        pma_dy = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_eyeGazeDY_{side}"))
        cmds.setAttr(f"{pma_dy}.operation", 2)
        cmds.connectAttr(f"{dm_g}.outputTranslateY", f"{pma_dy}.input1D[0]", force=True)
        cmds.setAttr(f"{pma_dy}.input1D[1]", rest_y)

        # Convert EyeRangeH/V degrees to head-local span at rest_z (matches tan(35)=0.70, tan(28)=0.532)
        md_span = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_eyeGazeSpan_{side}"))
        cmds.connectAttr(f"{aim_ctrl}.EyeRangeH", f"{md_span}.input1X", force=True)
        cmds.connectAttr(f"{aim_ctrl}.EyeRangeV", f"{md_span}.input1Y", force=True)
        cmds.setAttr(f"{md_span}.input2X", dist_z * 0.020)
        cmds.setAttr(f"{md_span}.input2Y", dist_z * 0.019)

        md_norm = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_eyeGazeNorm_{side}"))
        cmds.setAttr(f"{md_norm}.operation", 2)
        cmds.connectAttr(f"{pma_dx}.output1D", f"{md_norm}.input1X", force=True)
        cmds.connectAttr(f"{pma_dy}.output1D", f"{md_norm}.input1Y", force=True)
        cmds.connectAttr(f"{md_span}.outputX", f"{md_norm}.input2X", force=True)
        cmds.connectAttr(f"{md_span}.outputY", f"{md_norm}.input2Y", force=True)

        md_sens = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_eyeGazeSens_{side}"))
        cmds.connectAttr(f"{md_norm}.outputX", f"{md_sens}.input1X", force=True)
        cmds.connectAttr(f"{md_norm}.outputY", f"{md_sens}.input1Y", force=True)
        cmds.connectAttr(f"{aim_ctrl}.EyeSensitivity", f"{md_sens}.input2X", force=True)
        cmds.connectAttr(f"{aim_ctrl}.EyeSensitivity", f"{md_sens}.input2Y", force=True)

        clp_n = cmds.createNode("clamp", name=sanitize_maya_name(f"{prefix}_eyeGazeNormClp_{side}"))
        cmds.setAttr(f"{clp_n}.minR", -1.0); cmds.setAttr(f"{clp_n}.maxR", 1.0)
        cmds.setAttr(f"{clp_n}.minG", -1.0); cmds.setAttr(f"{clp_n}.maxG", 1.0)
        cmds.connectAttr(f"{md_sens}.outputX", f"{clp_n}.inputR", force=True)
        cmds.connectAttr(f"{md_sens}.outputY", f"{clp_n}.inputG", force=True)

        md_gate = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_eyeGazeGate_{side}"))
        cmds.connectAttr(f"{clp_n}.outputR", f"{md_gate}.input1X", force=True)
        cmds.connectAttr(f"{clp_n}.outputG", f"{md_gate}.input1Y", force=True)
        cmds.connectAttr(f"{cond_uv}.outColorR", f"{md_gate}.input2X", force=True)
        cmds.connectAttr(f"{cond_uv}.outColorR", f"{md_gate}.input2Y", force=True)

        # Convert normalized (-1..1) gaze -> mesh UV shift via true 2D Jacobian (handles mirrored/rotated UVs!)
        du_dx, du_dy, dv_dx, dv_dy = info["jacobian"]
        sx = info["travel_u_mesh"] / max(1e-4, math.hypot(du_dx, dv_dx))
        sy = info["travel_v_mesh"] / max(1e-4, math.hypot(du_dy, dv_dy))
        k_uh, k_uv_v = -du_dx * sx, -du_dy * sy
        k_vh, k_vv = -dv_dx * sx, -dv_dy * sy

        md_mesh_u = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_eyeMeshDU_{side}"))
        cmds.connectAttr(f"{md_gate}.outputX", f"{md_mesh_u}.input1X", force=True)
        cmds.connectAttr(f"{md_gate}.outputY", f"{md_mesh_u}.input1Y", force=True)
        cmds.setAttr(f"{md_mesh_u}.input2X", k_uh)
        cmds.setAttr(f"{md_mesh_u}.input2Y", k_uv_v)
        pma_mesh_u = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_eyeMeshDUSum_{side}"))
        cmds.connectAttr(f"{md_mesh_u}.outputX", f"{pma_mesh_u}.input1D[0]", force=True)
        cmds.connectAttr(f"{md_mesh_u}.outputY", f"{pma_mesh_u}.input1D[1]", force=True)

        md_mesh_v = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_eyeMeshDV_{side}"))
        cmds.connectAttr(f"{md_gate}.outputX", f"{md_mesh_v}.input1X", force=True)
        cmds.connectAttr(f"{md_gate}.outputY", f"{md_mesh_v}.input1Y", force=True)
        cmds.setAttr(f"{md_mesh_v}.input2X", k_vh)
        cmds.setAttr(f"{md_mesh_v}.input2Y", k_vv)
        pma_mesh_v = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_eyeMeshDVSum_{side}"))
        cmds.connectAttr(f"{md_mesh_v}.outputX", f"{pma_mesh_v}.input1D[0]", force=True)
        cmds.connectAttr(f"{md_mesh_v}.outputY", f"{pma_mesh_v}.input1D[1]", force=True)

        # Albedo layer (clamped strictly inside wrap-free transparent border)
        ru, rv = info["albedo_repeat"]
        bou, bov = info["albedo_base_offset"]
        s_umin, s_umax = info["safe_du_bounds"]
        s_vmin, s_vmax = info["safe_dv_bounds"]

        md_al = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_eyeAlbDO_{side}"))
        cmds.connectAttr(f"{pma_mesh_u}.output1D", f"{md_al}.input1X", force=True)
        cmds.connectAttr(f"{pma_mesh_v}.output1D", f"{md_al}.input1Y", force=True)
        cmds.setAttr(f"{md_al}.input2X", ru)
        cmds.setAttr(f"{md_al}.input2Y", rv)

        clp_al = cmds.createNode("clamp", name=sanitize_maya_name(f"{prefix}_eyeAlbDOClp_{side}"))
        cmds.setAttr(f"{clp_al}.minR", s_umin); cmds.setAttr(f"{clp_al}.maxR", s_umax)
        cmds.setAttr(f"{clp_al}.minG", s_vmin); cmds.setAttr(f"{clp_al}.maxG", s_vmax)
        cmds.connectAttr(f"{md_al}.outputX", f"{clp_al}.inputR", force=True)
        cmds.connectAttr(f"{md_al}.outputY", f"{clp_al}.inputG", force=True)

        _wire_p2d_offset_plug(
            prefix, side, "eyeAlb", info["albedo_p2d"], None, None,
            bou, bov, f"{clp_al}.outputR", f"{clp_al}.outputG",
        )

        # Highlight layers (`_eyeHLUp`, `_eyeHLDown`): sum cleanly onto existing hlU/hlD plusMinusAverage nodes!
        for idx_hl, hl in enumerate(info.get("hl_nodes") or []):
            hru, hrv = hl["repeat"]
            hbou, hbov = hl["base_offset"]
            if abs(hru - ru) < 1e-4 and abs(hrv - rv) < 1e-4:
                du_p, dv_p = f"{clp_al}.outputR", f"{clp_al}.outputG"
            else:
                md_hl = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_eyeHL{idx_hl}DO_{side}"))
                cmds.connectAttr(f"{pma_mesh_u}.output1D", f"{md_hl}.input1X", force=True)
                cmds.connectAttr(f"{pma_mesh_v}.output1D", f"{md_hl}.input1Y", force=True)
                cmds.setAttr(f"{md_hl}.input2X", hru)
                cmds.setAttr(f"{md_hl}.input2Y", hrv)
                du_p, dv_p = f"{md_hl}.outputX", f"{md_hl}.outputY"
            _wire_p2d_offset_plug(
                prefix, side, f"eyeHL{idx_hl}", hl["p2d"], hl["pma_u"], hl["pma_v"],
                hbou, hbov, du_p, dv_p,
            )

    return {"uv_sides": uv_sides, "default_mode": default_mode, "gaze_refs": gaze_refs}
