"""Zero-dependency Built-in ADV-Style Control Rig for Koikatsu skeletons in Maya.

Provides an industry-standard AdvancedSkeleton-style animation workflow out of the box
(no third-party plugin required), preserving 100% of Koikatsu's original skin weights,
cf_s_* body-shape bones, twist bones, physics chains, facial BlendShapes, and outfit switching:

- Main (global move/rotate/scale) + RootX_M (COG / Hips)
- Spine FK (Pelvis, Spine1, Spine2, Chest, Neck, Head) + Shoulders (Scapula L/R)
- Dual IK/FK Arms (L/R) with Pole Vectors & visibility switching (default FK)
- Dual IK/FK Legs (L/R) with Pole Vectors & Reverse Foot Roll (FootRoll, ToeTap, HeelPivot; default IK)
- Fingers Master (CTRL_Fingers_L/R: Fist, Curl per finger, Spread) + individual FK finger controls
- Eye Aim Look-At (CTRL_EyeAim + L/R targets) driving cf_J_hitomi_tx_L/R
"""

import math
from typing import Dict, List, Optional, Tuple

import maya.cmds as cmds

from .materials import sanitize_maya_name


# Maya overrideColor indices matching ADV convention
COL_CENTER = 17       # Yellow
COL_MAIN_MID = 21     # Warm orange-yellow
COL_MAIN_INNER = 22   # Light yellow-gold
COL_LEFT = 6          # Blue
COL_RIGHT = 13        # Red
COL_SWITCH = 18       # Cyan
COL_ACC_DIAMOND = 18  # Cyan-blue (rigid accessories/props)
COL_CLOTH_TRI = 23    # Emerald green (skirt/ribbon/tail secondary FK)
COL_HAIR_TRI = 30     # Purple (hair secondary FK)


def _set_color(node: str, color_idx: int, line_width: float = 2.0, on_top: bool = False) -> None:
    for shp in cmds.listRelatives(node, shapes=True, fullPath=True) or []:
        cmds.setAttr(f"{shp}.overrideEnabled", 1)
        cmds.setAttr(f"{shp}.overrideColor", color_idx)
        try:
            cmds.setAttr(f"{shp}.lineWidth", line_width)
        except Exception:
            pass
        if cmds.attributeQuery("alwaysDrawOnTop", node=shp, exists=True):
            try:
                if not cmds.getAttr(f"{shp}.alwaysDrawOnTop", lock=True):
                    cmds.setAttr(f"{shp}.alwaysDrawOnTop", 1 if on_top else 0)
            except Exception:
                pass


def _make_circle(name: str, radius: float, normal: Tuple[float, float, float], color: int) -> str:
    crv = cmds.circle(name=name, radius=radius, normal=normal, ch=False)[0]
    _set_color(crv, color)
    return crv


def _make_cross_circle(name: str, radius: float, color: int) -> str:
    """Create a circle with 4-way radial cross ticks for the middle concentric Main ring."""
    crv = cmds.circle(name=name, radius=radius, normal=(0, 1, 0), ch=False)[0]
    ticks = [
        [(radius * 0.86, 0, 0), (radius * 1.12, 0, 0)],
        [(-radius * 0.86, 0, 0), (-radius * 1.12, 0, 0)],
        [(0, 0, radius * 0.86), (0, 0, radius * 1.12)],
        [(0, 0, -radius * 0.86), (0, 0, -radius * 1.12)],
    ]
    for idx_t, pts in enumerate(ticks):
        t_crv = cmds.curve(degree=1, point=pts, name=f"{name}_tk{idx_t}")
        t_shp = cmds.listRelatives(t_crv, shapes=True, fullPath=True)[0]
        cmds.parent(t_shp, crv, shape=True, relative=True)
        cmds.delete(t_crv)
    _set_color(crv, color)
    return crv


def _make_box(name: str, sx: float, sy: float, sz: float, color: int) -> str:
    hx, hy, hz = sx * 0.5, sy * 0.5, sz * 0.5
    pts = [
        (-hx, -hy, -hz), (hx, -hy, -hz), (hx, -hy, hz), (-hx, -hy, hz), (-hx, -hy, -hz),
        (-hx, hy, -hz), (hx, hy, -hz), (hx, -hy, -hz),
        (hx, hy, -hz), (hx, hy, hz), (hx, -hy, hz),
        (hx, hy, hz), (-hx, hy, hz), (-hx, -hy, hz),
        (-hx, hy, hz), (-hx, hy, -hz),
    ]
    crv = cmds.curve(degree=1, point=pts, name=name)
    _set_color(crv, color)
    return crv


def _make_diamond(name: str, radius: float, color: int) -> str:
    r = radius
    pts = [
        (0, r, 0), (r, 0, 0), (0, -r, 0), (-r, 0, 0), (0, r, 0),
        (0, 0, r), (0, -r, 0), (0, 0, -r), (0, r, 0),
    ]
    crv = cmds.curve(degree=1, point=pts, name=name)
    _set_color(crv, color)
    return crv


def _make_square(
    name: str,
    half_size: float,
    normal: Tuple[float, float, float],
    color: int,
    line_width: float = 2.0,
) -> str:
    """Create a clean single-layer closed square wireframe (5 CVs, degree=1)."""
    h = float(half_size)
    nx, ny, nz = abs(normal[0]), abs(normal[1]), abs(normal[2])
    if ny >= nx and ny >= nz:
        pts = [(-h, 0.0, -h), (h, 0.0, -h), (h, 0.0, h), (-h, 0.0, h), (-h, 0.0, -h)]
    elif nz >= nx:
        pts = [(-h, -h, 0.0), (h, -h, 0.0), (h, h, 0.0), (-h, h, 0.0), (-h, -h, 0.0)]
    else:
        pts = [(0.0, -h, -h), (0.0, h, -h), (0.0, h, h), (0.0, -h, h), (0.0, -h, -h)]
    crv = cmds.curve(degree=1, point=pts, name=name)
    _set_color(crv, color, line_width=line_width, on_top=False)
    return crv


def _make_flat_diamond(
    name: str,
    radius: float,
    color: int,
    plane: str = "xy",
    line_width: float = 2.0,
) -> str:
    """Create a clean single-layer closed 4-corner diamond wireframe (5 CVs, degree=1)."""
    r = float(radius)
    if plane.lower() == "xz":
        pts = [(0.0, 0.0, r), (r, 0.0, 0.0), (0.0, 0.0, -r), (-r, 0.0, 0.0), (0.0, 0.0, r)]
    else:
        pts = [(0.0, r, 0.0), (r, 0.0, 0.0), (0.0, -r, 0.0), (-r, 0.0, 0.0), (0.0, r, 0.0)]
    crv = cmds.curve(degree=1, point=pts, name=name)
    _set_color(crv, color, line_width=line_width, on_top=False)
    return crv


def _make_triangle(
    name: str,
    radius: float,
    apex_dir: Tuple[float, float, float],
    normal_hint: Tuple[float, float, float],
    color: int,
    offset: Tuple[float, float, float] = (0.0, 0.0, 0.0),
    line_width: float = 1.8,
) -> str:
    """Create a clean single-layer closed triangle wireframe with sharp apex strictly along apex_dir."""
    def _norm(vec: Tuple[float, float, float]) -> Tuple[float, float, float]:
        ln = math.sqrt(vec[0] * vec[0] + vec[1] * vec[1] + vec[2] * vec[2])
        if ln < 1e-6:
            return (0.0, 0.0, 0.0)
        return (vec[0] / ln, vec[1] / ln, vec[2] / ln)

    def _cross(a: Tuple[float, float, float], b: Tuple[float, float, float]) -> Tuple[float, float, float]:
        return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])

    u = _norm(apex_dir)
    if u == (0.0, 0.0, 0.0):
        u = (0.0, 1.0, 0.0)

    w = (0.0, 0.0, 0.0)
    for cand in (normal_hint, (0.0, 0.0, 1.0), (1.0, 0.0, 0.0)):
        c_n = _norm(cand)
        if c_n == (0.0, 0.0, 0.0):
            continue
        dot_cu = c_n[0] * u[0] + c_n[1] * u[1] + c_n[2] * u[2]
        perp = (c_n[0] - u[0] * dot_cu, c_n[1] - u[1] * dot_cu, c_n[2] - u[2] * dot_cu)
        w = _norm(perp)
        if w != (0.0, 0.0, 0.0):
            break
    if w == (0.0, 0.0, 0.0):
        w = (0.0, 0.0, 1.0)
    v = _norm(_cross(w, u))
    if v == (0.0, 0.0, 0.0):
        v = (1.0, 0.0, 0.0)

    r = float(radius)
    ox, oy, oz = float(offset[0]), float(offset[1]), float(offset[2])
    p_apex = (ox + u[0] * (1.25 * r), oy + u[1] * (1.25 * r), oz + u[2] * (1.25 * r))
    p_bl = (ox - u[0] * (0.65 * r) + v[0] * (0.80 * r), oy - u[1] * (0.65 * r) + v[1] * (0.80 * r), oz - u[2] * (0.65 * r) + v[2] * (0.80 * r))
    p_br = (ox - u[0] * (0.65 * r) - v[0] * (0.80 * r), oy - u[1] * (0.65 * r) - v[1] * (0.80 * r), oz - u[2] * (0.65 * r) - v[2] * (0.80 * r))
    crv = cmds.curve(degree=1, point=[p_apex, p_bl, p_br, p_apex], name=name)
    _set_color(crv, color, line_width=line_width, on_top=False)
    return crv


def _replace_ctrl_curve_shape(ctrl: str, new_crv: str, color: int, line_width: float = 1.8) -> bool:
    """Replace existing NURBS curve shape(s) on ctrl with new_crv's shape(s), preserving visibility links."""
    if not ctrl or not cmds.objExists(ctrl) or not new_crv or not cmds.objExists(new_crv):
        return False
    old_shps = [
        s for s in (cmds.listRelatives(ctrl, shapes=True, type="nurbsCurve", fullPath=True) or [])
        if not (cmds.attributeQuery("intermediateObject", node=s, exists=True) and cmds.getAttr(f"{s}.intermediateObject"))
    ]
    new_shps = cmds.listRelatives(new_crv, shapes=True, type="nurbsCurve", fullPath=True) or []
    if not new_shps:
        cmds.delete(new_crv)
        return False

    saved_vis_src = None
    if old_shps:
        vis_con = cmds.listConnections(f"{old_shps[0]}.visibility", s=True, d=False, plugs=True) or []
        if vis_con:
            saved_vis_src = vis_con[0]

    parented: List[str] = []
    for nshp in new_shps:
        res = cmds.parent(nshp, ctrl, shape=True, relative=True) or []
        if res:
            parented.append(cmds.ls(res[0], long=True)[0])
    cmds.delete(new_crv)
    if old_shps:
        cmds.delete(old_shps)

    base_name = f"{_strip_ns(ctrl)}Shape"
    for idx_s, pshp in enumerate(parented):
        try:
            pshp = cmds.rename(pshp, base_name if idx_s == 0 else f"{base_name}{idx_s + 1}")
        except Exception:
            pass
        if saved_vis_src:
            try:
                cmds.connectAttr(saved_vis_src, f"{pshp}.visibility", force=True)
            except Exception:
                pass
    _set_color(ctrl, color, line_width=line_width, on_top=False)
    return True


def _restyle_minimal_scene_controllers(root_group: Optional[str], h_scale: float = 1.0) -> Dict[str, int]:
    """Restyle rigid accessory controls to cyan diamonds and secondary FK controls to directional triangles."""
    import maya.api.OpenMaya as om2

    stats: Dict[str, int] = {"acc_diamond": 0, "hair_tri": 0, "cloth_tri": 0}
    if not root_group or not cmds.objExists(root_group):
        return stats
    hs = max(0.45, min(1.65, float(h_scale)))

    def _shape_bbox_metrics(tr: str) -> Tuple[float, Tuple[float, float, float]]:
        xs: List[float] = []
        ys: List[float] = []
        zs: List[float] = []
        for shp in cmds.listRelatives(tr, shapes=True, type="nurbsCurve", fullPath=True) or []:
            if cmds.attributeQuery("intermediateObject", node=shp, exists=True) and cmds.getAttr(f"{shp}.intermediateObject"):
                continue
            try:
                sel = om2.MSelectionList()
                sel.add(shp)
                cvs = om2.MFnNurbsCurve(sel.getDagPath(0)).cvPositions(om2.MSpace.kObject)
                for p in cvs:
                    xs.append(float(p.x))
                    ys.append(float(p.y))
                    zs.append(float(p.z))
            except Exception:
                continue
        if not xs:
            return 3.0 * hs, (0.0, 0.0, 0.0)
        cx = 0.5 * (min(xs) + max(xs))
        cy = 0.5 * (min(ys) + max(ys))
        cz = 0.5 * (min(zs) + max(zs))
        cur_r = max(max(xs) - min(xs), max(ys) - min(ys), max(zs) - min(zs)) * 0.5
        return cur_r, (cx, cy, cz)

    def _find_driven_joint_dir_local(tr: str) -> Tuple[float, float, float]:
        skip_j_kw = ("cf_s_", "cm_s_", "hit_", "collider")
        driven_jnt: Optional[str] = None
        cons: List[str] = []
        for ctype in ("orientConstraint", "parentConstraint"):
            cons.extend(cmds.listConnections(tr, s=False, d=True, type=ctype) or [])
        seen_c = set()
        for cn in cons:
            if cn in seen_c:
                continue
            seen_c.add(cn)
            for out_attr in ("constraintRotateX", "constraintTranslateX", "constraintRotate"):
                if not cmds.attributeQuery(out_attr, node=cn, exists=True):
                    continue
                for dst in cmds.listConnections(f"{cn}.{out_attr}", s=False, d=True) or []:
                    if cmds.nodeType(dst) == "joint":
                        driven_jnt = (cmds.ls(dst, long=True) or [dst])[0]
                        break
                if driven_jnt:
                    break
            if driven_jnt:
                break

        vec_w: Optional[Tuple[float, float, float]] = None
        if driven_jnt and cmds.objExists(driven_jnt):
            p_cur = _wpos(driven_jnt)
            best_d = 1e-3
            best_v = None
            for ch in cmds.listRelatives(driven_jnt, children=True, type="joint", fullPath=True) or []:
                ch_low = _strip_ns(ch).lower()
                if any(k in ch_low for k in skip_j_kw):
                    continue
                p_ch = _wpos(ch)
                dv = (p_ch[0] - p_cur[0], p_ch[1] - p_cur[1], p_ch[2] - p_cur[2])
                dist = math.sqrt(dv[0] * dv[0] + dv[1] * dv[1] + dv[2] * dv[2])
                if dist > best_d:
                    best_d = dist
                    best_v = dv
            if best_v is not None:
                vec_w = best_v
            else:
                jpars = cmds.listRelatives(driven_jnt, parent=True, type="joint", fullPath=True) or []
                if jpars:
                    p_par = _wpos(jpars[0])
                    dv = (p_cur[0] - p_par[0], p_cur[1] - p_par[1], p_cur[2] - p_par[2])
                    if math.sqrt(dv[0] * dv[0] + dv[1] * dv[1] + dv[2] * dv[2]) > 1e-3:
                        vec_w = dv

        if vec_w is None:
            p_tr = _wpos(tr)
            for desc in cmds.listRelatives(tr, allDescendents=True, type="transform", fullPath=True) or []:
                if not cmds.listRelatives(desc, shapes=True, type="nurbsCurve", fullPath=True):
                    continue
                p_d = _wpos(desc)
                dv = (p_d[0] - p_tr[0], p_d[1] - p_tr[1], p_d[2] - p_tr[2])
                if math.sqrt(dv[0] * dv[0] + dv[1] * dv[1] + dv[2] * dv[2]) > 1e-3:
                    vec_w = dv
                    break

        if vec_w is None:
            return (0.0, 1.0, 0.0)
        m_inv = om2.MMatrix(cmds.xform(tr, q=True, ws=True, matrix=True)).inverse()
        v_loc = om2.MVector(*vec_w) * m_inv
        ln = v_loc.length()
        if ln < 1e-5:
            return (0.0, 1.0, 0.0)
        v_loc.normalize()
        return (float(v_loc.x), float(v_loc.y), float(v_loc.z))

    all_desc = cmds.listRelatives(root_group, allDescendents=True, type="transform", fullPath=True) or []

    # 1. Rigid accessories -> single-layer cyan-blue diamond
    for acc_grp in [n for n in all_desc if _strip_ns(n).endswith("_AccessoryCtrls_GRP")]:
        for tr in cmds.listRelatives(acc_grp, allDescendents=True, type="transform", fullPath=True) or []:
            shps = [
                s for s in (cmds.listRelatives(tr, shapes=True, type="nurbsCurve", fullPath=True) or [])
                if not (cmds.attributeQuery("intermediateObject", node=s, exists=True) and cmds.getAttr(f"{s}.intermediateObject"))
            ]
            if not shps:
                continue
            raw_r, offset = _shape_bbox_metrics(tr)
            rad = max(2.0 * hs, min(8.5 * hs, raw_r))
            tmp = _make_flat_diamond(f"{_strip_ns(tr)}_tmpDia", rad, COL_ACC_DIAMOND, plane="xy", line_width=1.8)
            if abs(offset[0]) > 1e-4 or abs(offset[1]) > 1e-4 or abs(offset[2]) > 1e-4:
                cmds.move(offset[0], offset[1], offset[2], f"{tmp}.cv[*]", r=True)
            if _replace_ctrl_curve_shape(tr, tmp, COL_ACC_DIAMOND, line_width=1.8):
                stats["acc_diamond"] += 1

    # 2. Secondary FK (hair=purple, skirt/ribbon/tail/cloth=emerald green) -> directional single-layer triangle
    hair_kw = ("hair", "kami", "bang", "twintail", "ponytail", "ahoge")
    skip_sec_kw = ("_fk_bust_grp|", "_fk_butt_grp|", "ctrl_bust", "ctrl_butt")
    for sec_grp in [n for n in all_desc if _strip_ns(n).endswith("_SecondaryFK_GRP")]:
        for tr in cmds.listRelatives(sec_grp, allDescendents=True, type="transform", fullPath=True) or []:
            full_low = tr.lower()
            short_low = _strip_ns(tr).lower()
            if any(k in full_low or k in short_low for k in skip_sec_kw):
                continue
            shps = [
                s for s in (cmds.listRelatives(tr, shapes=True, type="nurbsCurve", fullPath=True) or [])
                if not (cmds.attributeQuery("intermediateObject", node=s, exists=True) and cmds.getAttr(f"{s}.intermediateObject"))
            ]
            if not shps:
                continue
            is_hair = ("_fk_hair_grp|" in full_low) or any(k in short_low for k in hair_kw)
            col = COL_HAIR_TRI if is_hair else COL_CLOTH_TRI
            raw_r, offset = _shape_bbox_metrics(tr)
            rad = max(1.2 * hs, min(6.0 * hs, raw_r))
            apex_dir = _find_driven_joint_dir_local(tr)
            tmp = _make_triangle(
                f"{_strip_ns(tr)}_tmpTri",
                rad,
                apex_dir=apex_dir,
                normal_hint=(0.0, 0.0, 1.0),
                color=col,
                offset=offset,
                line_width=1.8,
            )
            if _replace_ctrl_curve_shape(tr, tmp, col, line_width=1.8):
                stats["hair_tri" if is_hair else "cloth_tri"] += 1

    return stats


def _build_spine_ik_rig(
    prefix: str,
    j_hips: str,
    j_sp1: str,
    j_sp2: Optional[str],
    j_sp3: str,
    rootx_ctrl: str,
    fk_spine_grp: str,
    fk_sp1: str,
    fk_sp2: Optional[str],
    fk_chest: str,
    r_sp1: float,
    r_sp2: float,
    r_chest: float,
    main_ctrl: str,
    body_ctrls_grp: str,
    mech_grp: str,
    hip_swinger: Optional[str],
    clothed_pts: List[Tuple[float, float, float]],
    hs: float,
) -> Tuple[str, str]:
    """Build dual IK/FK spline spine with chest-hip separation, Advanced Twist, and zero-pop sockets.

    Uses separate orientConstraint + pointConstraint on cf_j_spine01/02/03 so ctrl_master.wire_breathing_rig
    remains 100% compatible with cf_j_spine03's orientConstraint.offsetX.

    Returns:
        (hips_drv_grp, chest_drv_grp, hip_swinger_updated) full DAG paths.
    """
    _ensure_twist_plugins()
    p0 = _wpos(j_sp1)
    p2 = _wpos(j_sp3)
    p_mid = _wpos(j_sp2) if j_sp2 else (
        0.5 * (p0[0] + p2[0]),
        0.5 * (p0[1] + p2[1]),
        0.5 * (p0[2] + p2[2]),
    )

    # 1. Spine FK/IK switch control (default 0 = FK for zero-loss game Pose/Anim import)
    waist_band_xs = [abs(p[0]) for p in clothed_pts if abs(p[1] - p_mid[1]) < 10.0 * hs and abs(p[0]) < 60.0 * hs]
    waist_band_xs.sort()
    waist_outer_x = waist_band_xs[int(0.95 * (len(waist_band_xs) - 1))] if waist_band_xs else 18.0 * hs
    sw_pos = (max(24.0 * hs, waist_outer_x + 7.5 * hs), p_mid[1], p0[2])
    sw_sp_crv = _make_flat_diamond(sanitize_maya_name(f"{prefix}_FKIKSpine_M"), 3.6 * hs, COL_SWITCH, plane="xy", line_width=2.0)
    sw_sp_off, sw_sp_ctrl, _ = _wrap_ctrl(sw_sp_crv, sw_pos, (0.0, 0.0, 0.0), parent=rootx_ctrl)
    _lock_hide(sw_sp_ctrl, ("tx", "ty", "tz", "rx", "ry", "rz", "sx", "sy", "sz", "v"))
    _lock_hide(sw_sp_off, ("tx", "ty", "tz", "rx", "ry", "rz", "sx", "sy", "sz", "v"))
    cmds.addAttr(sw_sp_ctrl, longName="IKFKBlend", attributeType="double", min=0.0, max=1.0, defaultValue=0.0, keyable=True)

    rev_sp = cmds.createNode("reverse", name=sanitize_maya_name(f"{prefix}_spineIKFKRev_M"))
    cmds.connectAttr(f"{sw_sp_ctrl}.IKFKBlend", f"{rev_sp}.inputX", force=True)
    cmds.connectAttr(f"{rev_sp}.outputX", f"{fk_spine_grp}.visibility", force=True)

    # 2. IK Spine controls (siblings under IKSpine_M_GRP for independent chest-hip separation)
    ik_spine_grp = cmds.ls(cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_IKSpine_M_GRP"), parent=rootx_ctrl), long=True)[0]
    cmds.connectAttr(f"{sw_sp_ctrl}.IKFKBlend", f"{ik_spine_grp}.visibility", force=True)

    ik_hip_crv = _make_square(sanitize_maya_name(f"{prefix}_IKSpineHip_M"), r_sp1 * 1.06, (0.0, 1.0, 0.0), COL_CENTER, line_width=2.0)
    _, ik_sp_hip, _ = _wrap_ctrl(ik_hip_crv, p0, (0.0, 0.0, 0.0), parent=ik_spine_grp)
    _lock_hide(ik_sp_hip, ("sx", "sy", "sz", "v"))

    ik_ch_crv = _make_square(sanitize_maya_name(f"{prefix}_IKSpineChest_M"), r_chest * 1.06, (0.0, 1.0, 0.0), COL_CENTER, line_width=2.0)
    _, ik_sp_chest, _ = _wrap_ctrl(ik_ch_crv, p2, (0.0, 0.0, 0.0), parent=ik_spine_grp)
    _lock_hide(ik_sp_chest, ("sx", "sy", "sz", "v"))

    ik_mid_crv = _make_square(sanitize_maya_name(f"{prefix}_IKSpineMid_M"), r_sp2 * 0.96, (0.0, 1.0, 0.0), COL_SWITCH, line_width=1.8)
    ik_mid_off, ik_sp_mid, _ = _wrap_ctrl(ik_mid_crv, p_mid, (0.0, 0.0, 0.0), parent=ik_spine_grp)
    _lock_hide(ik_sp_mid, ("sx", "sy", "sz", "v"))

    cmds.pointConstraint(ik_sp_hip, ik_sp_chest, ik_mid_off, name=sanitize_maya_name(f"{prefix}_ikSpMidPtC"), maintainOffset=True)
    oc_mid = cmds.orientConstraint(ik_sp_hip, ik_sp_chest, ik_mid_off, name=sanitize_maya_name(f"{prefix}_ikSpMidOrC"), maintainOffset=True)[0]
    cmds.setAttr(f"{oc_mid}.interpType", 2)

    # 3. Degree-2 3-CV spline curve (C(0.5) == p_mid exactly) driven by skinCluster
    # (Avoids direct controlPoints[] writes which crash Maya Parallel EM in NurbsEngine.dll)
    p1_ctrl = (
        2.0 * p_mid[0] - 0.5 * (p0[0] + p2[0]),
        2.0 * p_mid[1] - 0.5 * (p0[1] + p2[1]),
        2.0 * p_mid[2] - 0.5 * (p0[2] + p2[2]),
    )
    spline_crv = cmds.curve(
        degree=2,
        point=[p0, p1_ctrl, p2],
        knot=[0, 0, 1, 1],
        name=sanitize_maya_name(f"{prefix}_ikSpine_CRV"),
    )
    spline_crv = cmds.ls(cmds.parent(spline_crv, mech_grp)[0], long=True)[0]
    cmds.setAttr(f"{spline_crv}.inheritsTransform", 0)
    cmds.setAttr(f"{spline_crv}.visibility", 0)

    cv_locs: List[str] = []
    for idx_cv, (par_ctrl, cv_pos, cv_tag) in enumerate((
        (ik_sp_hip, p0, "cv0"),
        (ik_sp_mid, p1_ctrl, "cv1"),
        (ik_sp_chest, p2, "cv2"),
    )):
        cmds.select(clear=True)
        jnt = cmds.ls(
            cmds.joint(name=sanitize_maya_name(f"{prefix}_ikSpine_{cv_tag}_JNT"), position=cv_pos),
            long=True,
        )[0]
        jnt = cmds.ls(cmds.parent(jnt, par_ctrl)[0], long=True)[0]
        cmds.setAttr(f"{jnt}.drawStyle", 2)
        cmds.setAttr(f"{jnt}.radius", 0.2)
        cmds.setAttr(f"{jnt}.visibility", 0)
        cv_locs.append(jnt)

    sc_spline = cmds.skinCluster(
        cv_locs,
        spline_crv,
        toSelectedBones=True,
        maximumInfluences=1,
        dropoffRate=4.0,
        normalizeWeights=1,
        name=sanitize_maya_name(f"{prefix}_ikSpineCrv_SC"),
    )[0]
    for idx_cv, drv_jnt in enumerate(cv_locs):
        cmds.skinPercent(sc_spline, f"{spline_crv}.cv[{idx_cv}]", transformValue=[(drv_jnt, 1.0)])

    deformed_shapes = [
        s for s in (cmds.listRelatives(spline_crv, shapes=True, type="nurbsCurve", fullPath=True) or [])
        if not cmds.getAttr(f"{s}.intermediateObject")
    ]
    spline_shp = deformed_shapes[0] if deformed_shapes else cmds.listRelatives(
        spline_crv, shapes=True, type="nurbsCurve", fullPath=True
    )[0]
    if cmds.attributeQuery("alwaysDrawOnTop", node=spline_shp, exists=True):
        cmds.setAttr(f"{spline_shp}.alwaysDrawOnTop", 0)

    # 4. Helper IK spine chain inside RigMech_GRP oriented on Koikatsu +Y forward / +Z up axes
    ik_sp_chain_grp = cmds.ls(cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_IKSpineChain_M_GRP"), parent=mech_grp), long=True)[0]
    cmds.xform(ik_sp_chain_grp, ws=True, translation=p0)
    cmds.setAttr(f"{ik_sp_chain_grp}.visibility", 0)
    cmds.pointConstraint(cv_locs[0], ik_sp_chain_grp, name=sanitize_maya_name(f"{prefix}_ikSpChainPtC"), maintainOffset=False)

    cmds.select(ik_sp_chain_grp, replace=True)
    ik_sp1 = cmds.ls(cmds.joint(name=sanitize_maya_name(f"{prefix}_ikSpine1_M"), position=p0), long=True)[0]
    ik_sp2 = cmds.ls(cmds.joint(name=sanitize_maya_name(f"{prefix}_ikSpine2_M"), position=p_mid), long=True)[0]
    ik_sp3 = cmds.ls(cmds.joint(name=sanitize_maya_name(f"{prefix}_ikSpine3_M"), position=p2), long=True)[0]
    cmds.joint(ik_sp1, e=True, orientJoint="yzx", secondaryAxisOrient="zup", children=True, zso=True)
    cmds.setAttr(f"{ik_sp3}.jointOrient", 0.0, 0.0, 0.0, type="double3")

    rest_ty2 = float(cmds.getAttr(f"{ik_sp2}.translateY"))
    rest_ty3 = float(cmds.getAttr(f"{ik_sp3}.translateY"))

    ikh_sp = cmds.ikHandle(
        name=sanitize_maya_name(f"{prefix}_ikSpineH_M"),
        startJoint=ik_sp1,
        endEffector=ik_sp3,
        curve=spline_crv,
        solver="ikSplineSolver",
        createCurve=False,
        parentCurve=False,
        rootOnCurve=True,
    )[0]
    ikh_sp = cmds.ls(cmds.parent(ikh_sp, mech_grp)[0], long=True)[0]
    cmds.setAttr(f"{ikh_sp}.visibility", 0)

    # Advanced Twist (Maya 2027 verified: dWorldUpType=4 Object Rotation Up Start/End, dForwardAxis=2 +Y, dWorldUpAxis=6 +X)
    # Use lateral +X (not forward +Z) as up axis so sagittal forward/back bends (e.g. rx=85°) never hit +Y/+Z collinear flip!
    start_up_loc = cmds.ls(cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_ikSpine_startUp_LOC"), parent=ik_sp_hip), long=True)[0]
    cmds.xform(start_up_loc, ws=True, translation=p0, rotation=(0.0, 0.0, 0.0))
    cmds.setAttr(f"{start_up_loc}.visibility", 0)
    end_up_loc = cmds.ls(cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_ikSpine_endUp_LOC"), parent=ik_sp_chest), long=True)[0]
    cmds.xform(end_up_loc, ws=True, translation=p2, rotation=(0.0, 0.0, 0.0))
    cmds.setAttr(f"{end_up_loc}.visibility", 0)

    cmds.setAttr(f"{ikh_sp}.dTwistControlEnable", 1)
    cmds.setAttr(f"{ikh_sp}.dWorldUpType", 4)
    cmds.setAttr(f"{ikh_sp}.dForwardAxis", 2)
    cmds.setAttr(f"{ikh_sp}.dWorldUpAxis", 6)
    cmds.setAttr(f"{ikh_sp}.dWorldUpVector", 1.0, 0.0, 0.0, type="double3")
    cmds.setAttr(f"{ikh_sp}.dWorldUpVectorEnd", 1.0, 0.0, 0.0, type="double3")
    cmds.connectAttr(f"{start_up_loc}.worldMatrix[0]", f"{ikh_sp}.dWorldUpMatrix", force=True)
    cmds.connectAttr(f"{end_up_loc}.worldMatrix[0]", f"{ikh_sp}.dWorldUpMatrixEnd", force=True)

    # Pure-DG Main.scale-safe arc-length stretch
    cinfo = cmds.createNode("curveInfo", name=sanitize_maya_name(f"{prefix}_ikSpine_CI"))
    cmds.connectAttr(f"{spline_shp}.worldSpace[0]", f"{cinfo}.inputCurve", force=True)
    rest_arc = max(float(cmds.getAttr(f"{cinfo}.arcLength")), 1e-3)
    md_base = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_ikSpStretchBase_MD"))
    cmds.setAttr(f"{md_base}.operation", 1)
    cmds.connectAttr(f"{main_ctrl}.scaleY", f"{md_base}.input1X", force=True)
    cmds.setAttr(f"{md_base}.input2X", rest_arc)

    md_ratio = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_ikSpStretchRatio_MD"))
    cmds.setAttr(f"{md_ratio}.operation", 2)
    cmds.connectAttr(f"{cinfo}.arcLength", f"{md_ratio}.input1X", force=True)
    cmds.connectAttr(f"{md_base}.outputX", f"{md_ratio}.input2X", force=True)

    clp_str = cmds.createNode("clamp", name=sanitize_maya_name(f"{prefix}_ikSpStretch_CLP"))
    cmds.setAttr(f"{clp_str}.minR", 0.5)
    cmds.setAttr(f"{clp_str}.maxR", 2.0)
    cmds.connectAttr(f"{md_ratio}.outputX", f"{clp_str}.inputR", force=True)

    md_ty = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_ikSpStretchTY_MD"))
    cmds.connectAttr(f"{clp_str}.outputR", f"{md_ty}.input1X", force=True)
    cmds.setAttr(f"{md_ty}.input2X", rest_ty2)
    cmds.connectAttr(f"{clp_str}.outputR", f"{md_ty}.input1Y", force=True)
    cmds.setAttr(f"{md_ty}.input2Y", rest_ty3)
    cmds.connectAttr(f"{md_ty}.outputX", f"{ik_sp2}.translateY", force=True)
    cmds.connectAttr(f"{md_ty}.outputY", f"{ik_sp3}.translateY", force=True)

    # 5. Zero-pop matched sockets (created AFTER ikSplineSolver is active so rest poses are exact)
    def _mk_socket(name: str, parent: str, match_node: str) -> str:
        s = cmds.ls(cmds.group(empty=True, name=sanitize_maya_name(name), parent=parent), long=True)[0]
        cmds.xform(s, ws=True, translation=_wpos(match_node), rotation=_wrot(match_node))
        return s

    fk_hips_drv = _mk_socket(f"{prefix}_FKHips_Drv", rootx_ctrl, j_hips)
    ik_hips_drv = _mk_socket(f"{prefix}_IKHips_Drv", ik_sp_hip, j_hips)
    ik_sp1_drv = _mk_socket(f"{prefix}_ikSpine1_Drv", ik_sp1, j_sp1)
    ik_sp2_drv = _mk_socket(f"{prefix}_ikSpine2_Drv", ik_sp2, j_sp2) if j_sp2 else None
    ik_sp3_drv = _mk_socket(f"{prefix}_ikSpine3_Drv", ik_sp_chest, j_sp3)
    ik_hips_ref = _mk_socket(f"{prefix}_IKHipsRef_M", ik_sp_hip, rootx_ctrl)
    ik_chest_ref = _mk_socket(f"{prefix}_IKChestRef_M", ik_sp_chest, fk_chest)

    # 6. Driver groups under BodyCtrls_GRP so HipSwinger, Neck, and Arms follow FK & IK seamlessly
    hips_drv_grp = cmds.ls(cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_HipsDrv_GRP"), parent=body_ctrls_grp), long=True)[0]
    cmds.xform(hips_drv_grp, ws=True, translation=_wpos(rootx_ctrl), rotation=_wrot(rootx_ctrl))
    pc_hd = cmds.parentConstraint(rootx_ctrl, ik_hips_ref, hips_drv_grp, name=sanitize_maya_name(f"{prefix}_hipsDrvPC"), maintainOffset=False)[0]
    cmds.setAttr(f"{pc_hd}.interpType", 2)
    whd = cmds.parentConstraint(pc_hd, q=True, weightAliasList=True)
    cmds.connectAttr(f"{rev_sp}.outputX", f"{pc_hd}.{whd[0]}", force=True)
    cmds.connectAttr(f"{sw_sp_ctrl}.IKFKBlend", f"{pc_hd}.{whd[1]}", force=True)
    if hip_swinger and cmds.objExists(hip_swinger):
        sw_par = cmds.listRelatives(hip_swinger, parent=True, fullPath=True) or []
        if sw_par and cmds.objExists(sw_par[0]):
            new_sw_par = cmds.ls(cmds.parent(sw_par[0], hips_drv_grp)[0], long=True)[0]
            sw_kids = cmds.listRelatives(new_sw_par, children=True, type="transform", fullPath=True) or []
            if sw_kids:
                hip_swinger = sw_kids[0]

    chest_drv_grp = cmds.ls(cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_ChestDrv_GRP"), parent=body_ctrls_grp), long=True)[0]
    cmds.xform(chest_drv_grp, ws=True, translation=_wpos(fk_chest), rotation=_wrot(fk_chest))
    pc_cd = cmds.parentConstraint(fk_chest, ik_chest_ref, chest_drv_grp, name=sanitize_maya_name(f"{prefix}_chestDrvPC"), maintainOffset=False)[0]
    cmds.setAttr(f"{pc_cd}.interpType", 2)
    wcd = cmds.parentConstraint(pc_cd, q=True, weightAliasList=True)
    cmds.connectAttr(f"{rev_sp}.outputX", f"{pc_cd}.{wcd[0]}", force=True)
    cmds.connectAttr(f"{sw_sp_ctrl}.IKFKBlend", f"{pc_cd}.{wcd[1]}", force=True)

    # 7. Deform bone constraints: parentConstraint on hips, SEPARATE orientConstraint + pointConstraint on spine01/02/03
    pc_h = cmds.parentConstraint(fk_hips_drv, ik_hips_drv, j_hips, name=sanitize_maya_name(f"{prefix}_hipsBlendPC"), maintainOffset=False)[0]
    cmds.setAttr(f"{pc_h}.interpType", 2)
    wh = cmds.parentConstraint(pc_h, q=True, weightAliasList=True)
    cmds.connectAttr(f"{rev_sp}.outputX", f"{pc_h}.{wh[0]}", force=True)
    cmds.connectAttr(f"{sw_sp_ctrl}.IKFKBlend", f"{pc_h}.{wh[1]}", force=True)

    def _blend_orient_point(fk_src: str, ik_src: str, jnt: str, tag: str) -> None:
        oc = cmds.orientConstraint(fk_src, ik_src, jnt, name=sanitize_maya_name(f"{prefix}_{tag}_blendOC"), maintainOffset=False)[0]
        cmds.setAttr(f"{oc}.interpType", 2)
        wo = cmds.orientConstraint(oc, q=True, weightAliasList=True)
        cmds.connectAttr(f"{rev_sp}.outputX", f"{oc}.{wo[0]}", force=True)
        cmds.connectAttr(f"{sw_sp_ctrl}.IKFKBlend", f"{oc}.{wo[1]}", force=True)

        ptc = cmds.pointConstraint(fk_src, ik_src, jnt, name=sanitize_maya_name(f"{prefix}_{tag}_blendPtC"), maintainOffset=False)[0]
        wp = cmds.pointConstraint(ptc, q=True, weightAliasList=True)
        cmds.connectAttr(f"{rev_sp}.outputX", f"{ptc}.{wp[0]}", force=True)
        cmds.connectAttr(f"{sw_sp_ctrl}.IKFKBlend", f"{ptc}.{wp[1]}", force=True)

    _blend_orient_point(fk_sp1, ik_sp1_drv, j_sp1, "sp1")
    if j_sp2 and fk_sp2 and ik_sp2_drv:
        _blend_orient_point(fk_sp2, ik_sp2_drv, j_sp2, "sp2")
    _blend_orient_point(fk_chest, ik_sp3_drv, j_sp3, "sp3")

    return hips_drv_grp, chest_drv_grp, hip_swinger


def _make_arrow_circle(name: str, radius: float, color: int) -> str:
    crv = cmds.circle(name=name, radius=radius, normal=(0, 1, 0), ch=False)[0]
    # Add small front (+Z) pointer chevron
    pts = [(-radius * 0.25, 0, radius * 0.95), (0, 0, radius * 1.28), (radius * 0.25, 0, radius * 0.95)]
    arr = cmds.curve(degree=1, point=pts, name=name + "_ptr")
    arr_shp = cmds.listRelatives(arr, shapes=True, fullPath=True)[0]
    cmds.parent(arr_shp, crv, shape=True, relative=True)
    cmds.delete(arr)
    _set_color(crv, color)
    return crv


def _strip_ns(node_path: str) -> str:
    return (node_path or "").split("|")[-1].split(":")[-1]


def _wrap_ctrl(ctrl: str, pos: Tuple[float, float, float], rot: Tuple[float, float, float] = (0, 0, 0), parent: Optional[str] = None, with_sdk: bool = False) -> Tuple[str, str, Optional[str]]:
    """Wrap ctrl in OFF (-> optional SDK) -> CTRL matched to world pos/rot so ctrl channels start at 0."""
    local_short = _strip_ns(ctrl)
    off = cmds.group(empty=True, name=f"{local_short}_OFF")
    if with_sdk:
        sdk = cmds.group(empty=True, name=f"{local_short}_SDK", parent=off)
        cmds.parent(ctrl, sdk)
    else:
        cmds.parent(ctrl, off)
    cmds.xform(off, ws=True, translation=pos)
    cmds.xform(off, ws=True, rotation=rot)
    if parent:
        off = cmds.ls(cmds.parent(off, parent)[0], long=True)[0]
    else:
        off = cmds.ls(off, long=True)[0]

    kids_off = cmds.listRelatives(off, children=True, type="transform", fullPath=True) or []
    if with_sdk:
        sdk_full = kids_off[0]
        ctrl_full = (cmds.listRelatives(sdk_full, children=True, type="transform", fullPath=True) or [])[0]
        return off, ctrl_full, sdk_full
    ctrl_full = kids_off[0]
    return off, ctrl_full, None


def _lock_hide(node: str, attrs: Tuple[str, ...]) -> None:
    for a in attrs:
        try:
            cmds.setAttr(f"{node}.{a}", lock=True, keyable=False, channelBox=False)
        except Exception:
            pass


def _find_bone(bmap: Dict[str, str], *names: str) -> Optional[str]:
    from .rig_sizing import find_bone_ci
    return find_bone_ci(bmap, *names)


def _wpos(node: str) -> Tuple[float, float, float]:
    p = cmds.xform(node, q=True, ws=True, translation=True)
    return (float(p[0]), float(p[1]), float(p[2]))


def _wrot(node: str) -> Tuple[float, float, float]:
    r = cmds.xform(node, q=True, ws=True, rotation=True)
    return (float(r[0]), float(r[1]), float(r[2]))


def _mirror_rot_x180(rot: Tuple[float, float, float]) -> Tuple[float, float, float]:
    """Rotate an XYZ Euler orientation by 180 deg around local X for L/R mirror behavior (scale stays +1)."""
    import maya.api.OpenMaya as om2
    e = om2.MEulerRotation(
        om2.MAngle(rot[0], om2.MAngle.kDegrees).asRadians(),
        om2.MAngle(rot[1], om2.MAngle.kDegrees).asRadians(),
        om2.MAngle(rot[2], om2.MAngle.kDegrees).asRadians(),
        om2.MEulerRotation.kXYZ,
    )
    m_flip = om2.MEulerRotation(om2.MAngle(180.0, om2.MAngle.kDegrees).asRadians(), 0.0, 0.0, om2.MEulerRotation.kXYZ).asMatrix()
    m_res = m_flip * e.asMatrix()
    out_e = om2.MTransformationMatrix(m_res).rotation(asQuaternion=False)
    return (
        om2.MAngle(out_e.x).asDegrees(),
        om2.MAngle(out_e.y).asDegrees(),
        om2.MAngle(out_e.z).asDegrees(),
    )


def _constrain_orient(src: str, dst: str) -> str:
    oc = cmds.orientConstraint(src, dst, maintainOffset=True)[0]
    cmds.setAttr(f"{oc}.interpType", 2)  # Shortest
    return oc


def _constrain_parent(src: str, dst: str) -> str:
    pc = cmds.parentConstraint(src, dst, maintainOffset=True)[0]
    cmds.setAttr(f"{pc}.interpType", 2)  # Shortest
    return pc


def _make_drv_socket(ctrl: str, kk_jnt: str) -> str:
    """Create a child _Drv socket under a mirrored _R controller matched to kk_jnt's exact world rot (0-deg offset)."""
    drv = cmds.ls(cmds.group(empty=True, name=f"{_strip_ns(ctrl)}_Drv", parent=ctrl), long=True)[0]
    cmds.xform(drv, ws=True, translation=_wpos(kk_jnt))
    cmds.xform(drv, ws=True, rotation=_wrot(kk_jnt))
    return drv


def _add_global_space_switch(
    prefix: str,
    tag: str,
    ctrl: str,
    ctrl_off: str,
    local_parent: str,
    global_ref: str,
) -> str:
    """Add commercial `Global (0..10)` orientation space switch onto FKHead_M / FKShoulder_L / FKShoulder_R.

    0 = follow local parent (Neck / Scapula), 10 = stay aligned with Main/World!
    """
    if not cmds.attributeQuery("Global", node=ctrl, exists=True):
        cmds.addAttr(ctrl, longName="Global", attributeType="double", min=0.0, max=10.0, defaultValue=0.0, keyable=True)

    # Create a space-switch group between ctrl_off and ctrl so ctrl's own channels stay 100% free!
    local_short = _strip_ns(ctrl)
    glb_full = cmds.ls(cmds.group(empty=True, name=f"{local_short}_GlobalSpace", parent=ctrl_off), long=True)[0]
    cmds.setAttr(f"{glb_full}.translate", 0.0, 0.0, 0.0)
    cmds.setAttr(f"{glb_full}.rotate", 0.0, 0.0, 0.0)
    ctrl_new = cmds.ls(cmds.parent(ctrl, glb_full)[0], long=True)[0]

    # Align both Local and Global reference sockets to glb_full's exact rest world orientation (0-deg offset, no R-arm 180 flip!)
    m_rest = cmds.xform(glb_full, q=True, ws=True, matrix=True)
    loc_ref = cmds.ls(cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_{tag}_LocalSpaceRef"), parent=local_parent), long=True)[0]
    cmds.xform(loc_ref, ws=True, matrix=m_rest)
    glb_ref = cmds.ls(cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_{tag}_GlobalSpaceRef"), parent=global_ref), long=True)[0]
    cmds.xform(glb_ref, ws=True, matrix=m_rest)

    oc = cmds.orientConstraint(loc_ref, glb_ref, glb_full, name=sanitize_maya_name(f"{prefix}_{tag}_glbOC"), maintainOffset=False)[0]
    cmds.setAttr(f"{oc}.interpType", 2)
    w_attrs = cmds.orientConstraint(oc, q=True, weightAliasList=True)

    uc = cmds.createNode("unitConversion", name=sanitize_maya_name(f"{prefix}_{tag}_glbUC"))
    cmds.setAttr(f"{uc}.conversionFactor", 0.1)
    cmds.connectAttr(f"{ctrl_new}.Global", f"{uc}.input", force=True)

    rev = cmds.createNode("reverse", name=sanitize_maya_name(f"{prefix}_{tag}_glbRev"))
    cmds.connectAttr(f"{uc}.output", f"{rev}.inputX", force=True)
    cmds.connectAttr(f"{rev}.outputX", f"{oc}.{w_attrs[0]}", force=True)
    cmds.connectAttr(f"{uc}.output", f"{oc}.{w_attrs[1]}", force=True)
    return ctrl_new


def _sample_geo_points(geo_group: Optional[str]) -> List[Tuple[float, float, float]]:
    """Sample ONLY bare body/face skin vertices (female, male, or modded bodies) so loose clothes never inflate rings!"""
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
            ("o_body" in short_low)
            or ("cf_o_face" in short_low)
            or ("cm_o_face" in short_low)
            or ("o_face" in short_low)
            or ("_body_grp|" in full_low and not any(k in short_low for k in skip_kw))
            or ("_head_grp|" in full_low and "face" in short_low)
        )
        vc = cmds.polyEvaluate(par[0], v=True) or 0
        if vc <= 0:
            continue
        step = max(1, vc // 300)
        if is_body_or_face:
            for vi in range(0, vc, step):
                p = cmds.pointPosition(f"{par[0]}.vtx[{vi}]", w=True)
                pts.append((float(p[0]), float(p[1]), float(p[2])))
        elif not any(k in full_low for k in skip_kw):
            for vi in range(0, vc, max(1, vc // 120)):
                p = cmds.pointPosition(f"{par[0]}.vtx[{vi}]", w=True)
                fallback_pts.append((float(p[0]), float(p[1]), float(p[2])))
    return pts if pts else fallback_pts


def _local_torso_radius(
    pts: List[Tuple[float, float, float]],
    y_val: float,
    fallback: float,
    margin: float = 2.5,
    band: float = 2.8,
    max_x: float = 16.0,
    max_r: float = 17.5,
) -> float:
    if not pts:
        return fallback
    rads = [(p[0] ** 2 + p[2] ** 2) ** 0.5 for p in pts if abs(p[1] - y_val) < band and abs(p[0]) < max_x]
    if not rads:
        return fallback
    return max(fallback, min(max_r, max(rads) + margin))


def _local_limb_radius(
    pts: List[Tuple[float, float, float]],
    pos: Tuple[float, float, float],
    fallback: float,
    axis: str = "x",
    margin: float = 1.8,
    max_r: float = 9.5,
) -> float:
    """Measure true cross-sectional limb radius perpendicular to limb axis (X for arms, Y for legs)."""
    if not pts:
        return fallback
    if axis == "x":
        rads = [
            ((p[1] - pos[1]) ** 2 + (p[2] - pos[2]) ** 2) ** 0.5
            for p in pts
            if abs(p[0] - pos[0]) < 2.5 and abs(p[1] - pos[1]) < 7.5 and abs(p[2] - pos[2]) < 7.5
        ]
    else:
        rads = [
            ((p[0] - pos[0]) ** 2 + (p[2] - pos[2]) ** 2) ** 0.5
            for p in pts
            if abs(p[1] - pos[1]) < 2.5 and abs(p[0] - pos[0]) < 9.0 and abs(p[2] - pos[2]) < 9.0
        ]
    if not rads:
        return fallback
    return max(fallback, min(max_r, max(rads) + margin))


def build_adv_style_rig(
    prefix: str,
    bone_name_to_node: Dict[str, str],
    root_group: str,
    skel_group: str,
    extra_ctrls_to_parent: Optional[List[str]] = None,
    geo_group: Optional[str] = None,
    out_ledger: Optional[List[dict]] = None,
    out_timings: Optional[Dict[str, float]] = None,
) -> Optional[str]:
    """Build a complete ADV-style FK/IK/FootRoll/Fingers/EyeAim animation rig on top of KK skeleton.

    Returns:
        Full DAG path of Main controller (or None if essential bones are missing).
    """
    j_hips = _find_bone(bone_name_to_node, "cf_j_hips", "cm_j_hips")
    j_sp1 = _find_bone(bone_name_to_node, "cf_j_spine01", "cm_j_spine01")
    j_sp2 = _find_bone(bone_name_to_node, "cf_j_spine02", "cm_j_spine02")
    j_sp3 = _find_bone(bone_name_to_node, "cf_j_spine03", "cm_j_spine03")
    j_neck = _find_bone(bone_name_to_node, "cf_j_neck", "cm_j_neck")
    j_head = _find_bone(bone_name_to_node, "cf_j_head", "cm_j_head")

    if not j_hips or not j_sp1 or not j_head:
        cmds.warning("[KK_Maya] Missing core spine/hips/head bones; skipping ADV-Style rig.")
        if out_ledger is not None:
            from .auto_skin import make_rig_ledger_entry
            out_ledger.append(make_rig_ledger_entry(
                "RIG_TRUNK_CORE_BONES_MISSING",
                prefix,
                "缺少核心躯干骨骼 (hips/spine01/head)，跳过内置绑定并保留干净可 K 帧变形骨",
                "keep_clean_deform_joints",
                severity="warn",
                recoverable=True,
            ))
        return None

    rig_grp = cmds.ls(cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_ADVStyle_Rig_GRP"), parent=root_group), long=True)[0]
    try:
        import time as _time
        _tr_t0 = _time.perf_counter()
        from .rig_sizing import (
            clamp_ctrl_radius,
            measure_character_metrics,
            normalize_secondary_fk_ctrl_radii,
            sample_body_mesh_points,
            sample_clothed_surface_points,
        )
        metrics = measure_character_metrics(bone_name_to_node, geo_group)
        hs = float(metrics.get("h_scale", 1.0))

        # 1. 3-Tier Concentric Ground Master Rings + Hidden HeelLift Group (all at Y=0)
        main_raw = _make_arrow_circle(sanitize_maya_name(f"{prefix}_Main"), radius=40.0 * hs, color=COL_CENTER)
        _set_color(main_raw, COL_CENTER, line_width=2.4)
        main_ctrl = cmds.ls(cmds.parent(main_raw, rig_grp)[0], long=True)[0]
        cmds.addAttr(main_ctrl, longName="ShowSkeleton", attributeType="bool", defaultValue=False, keyable=True)
        cmds.connectAttr(f"{main_ctrl}.ShowSkeleton", f"{skel_group}.visibility", force=True)

        main_mid_raw = _make_cross_circle(sanitize_maya_name(f"{prefix}_Main_Mid"), radius=32.0 * hs, color=COL_MAIN_MID)
        _set_color(main_mid_raw, COL_MAIN_MID, line_width=2.0)
        main_mid_ctrl = cmds.ls(cmds.parent(main_mid_raw, main_ctrl)[0], long=True)[0]
        _lock_hide(main_mid_ctrl, ("sx", "sy", "sz", "v"))

        main_inner_raw = _make_circle(sanitize_maya_name(f"{prefix}_Main_Inner"), radius=24.0 * hs, normal=(0, 1, 0), color=COL_MAIN_INNER)
        _set_color(main_inner_raw, COL_MAIN_INNER, line_width=1.5)
        main_inner_ctrl = cmds.ls(cmds.parent(main_inner_raw, main_mid_ctrl)[0], long=True)[0]
        _lock_hide(main_inner_ctrl, ("sx", "sy", "sz", "v"))

        heel_lift_grp = cmds.ls(cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_Main_HeelLift_GRP"), parent=main_inner_ctrl), long=True)[0]
        _lock_hide(heel_lift_grp, ("tx", "tz", "rx", "ry", "rz", "sx", "sy", "sz"))

        cmds.addAttr(main_ctrl, longName="HeelHeightOffset", niceName="鞋跟高度补偿", attributeType="double", min=-5.0, max=15.0, defaultValue=0.0, keyable=True)
        cmds.addAttr(main_ctrl, longName="HeelAnkleAngle", niceName="高跟脚踝角度", attributeType="double", min=-60.0, max=60.0, defaultValue=0.0, keyable=True)
        cmds.addAttr(main_ctrl, longName="HeelLegAngle", niceName="高跟小腿角度", attributeType="double", min=-60.0, max=60.0, defaultValue=0.0, keyable=True)
        cmds.addAttr(main_ctrl, longName="HeelPitch", niceName="高跟踮脚倾角", attributeType="double", min=-45.0, max=60.0, defaultValue=0.0, keyable=True)
        cmds.addAttr(main_ctrl, longName="HeelToeCounter", niceName="高跟脚趾回翘角", attributeType="double", min=-60.0, max=60.0, defaultValue=0.0, keyable=True)
        cmds.connectAttr(f"{main_ctrl}.HeelHeightOffset", f"{heel_lift_grp}.translateY", force=True)
        cmds.addAttr(main_ctrl, longName="kkHeelLiftGroup", dataType="string", keyable=False)
        cmds.setAttr(f"{main_ctrl}.kkHeelLiftGroup", _strip_ns(heel_lift_grp), type="string")

        mech_grp = cmds.ls(cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_RigMech_GRP"), parent=heel_lift_grp), long=True)[0]
        cmds.setAttr(f"{mech_grp}.visibility", 0)

        # Dedicated BodyCtrls_GRP under Main_HeelLift_GRP so Overhead Master `Shenti_Kongzhiqi` toggles body controls cleanly
        body_ctrls_grp = cmds.ls(cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_BodyCtrls_GRP"), parent=heel_lift_grp), long=True)[0]

        # Scale skeleton uniformly with Main controller
        cmds.scaleConstraint(main_ctrl, skel_group, maintainOffset=True)

        # Parent auxiliary CTRL_Outfit / CTRL_Physics under Main_Inner (skip Face, Intimate, Overhead which follow head/hips!)
        for aux in extra_ctrls_to_parent or []:
            if aux and cmds.objExists(aux):
                if any(k in aux for k in ("CTRL_Face", "FaceGUI", "CTRL_Intimate", "Lianbu_Kongzhiqi", "Touding_Zongkong")):
                    continue
                try:
                    cmds.parent(aux, main_inner_ctrl)
                except Exception:
                    pass

        # 2. RootX_M (COG at true pelvis!) + HipSwinger_M + Spine FK Chain
        geo_pts = sample_body_mesh_points(geo_group) if geo_group and cmds.objExists(geo_group) else _sample_geo_points(geo_group)
        clothed_pts = sample_clothed_surface_points(geo_group) if geo_group and cmds.objExists(geo_group) else geo_pts
        j_waist02 = _find_bone(bone_name_to_node, "cf_j_waist02", "cm_j_waist02")
        j_thigh_l = _find_bone(bone_name_to_node, "cf_j_thigh00_L", "cm_j_thigh00_L")
        hips_pos = _wpos(j_hips)
        if j_waist02:
            w2p = _wpos(j_waist02)
            pelvis_pos = (0.0, w2p[1] + 2.2 * hs, w2p[2])
        elif j_thigh_l:
            tp = _wpos(j_thigh_l)
            pelvis_pos = (0.0, tp[1] + 4.5 * hs, hips_pos[2])
        else:
            pelvis_pos = hips_pos

        r_hips = clamp_ctrl_radius("torso_root", _local_torso_radius(clothed_pts, pelvis_pos[1], 17.5 * hs, margin=3.2 * hs, max_r=24.5 * hs), hs)
        rootx_raw = _make_box(sanitize_maya_name(f"{prefix}_RootX_M"), r_hips * 2.0, 4.5, r_hips * 1.5, COL_CENTER)
        _set_color(rootx_raw, COL_CENTER, line_width=2.0)
        _, rootx_ctrl, _ = _wrap_ctrl(rootx_raw, pelvis_pos, (0, 0, 0), parent=body_ctrls_grp)
        _lock_hide(rootx_ctrl, ("sx", "sy", "sz", "v"))

        hip_swinger = None
        if j_waist02:
            w2p = _wpos(j_waist02)
            r_sw = clamp_ctrl_radius("torso_hip", _local_torso_radius(clothed_pts, w2p[1], 16.0 * hs, margin=2.8 * hs, max_r=22.0 * hs), hs)
            sw_raw = _make_circle(sanitize_maya_name(f"{prefix}_HipSwinger_M"), r_sw, (0, 1, 0), COL_SWITCH)
            _set_color(sw_raw, COL_SWITCH, line_width=1.8)
            _, hip_swinger, _ = _wrap_ctrl(sw_raw, w2p, _wrot(j_waist02), parent=rootx_ctrl)
            _lock_hide(hip_swinger, ("tx", "ty", "tz", "sx", "sy", "sz", "v"))
            _constrain_orient(hip_swinger, j_waist02)

        # Spine FK chain (Spine1/2/Chest use clean single-layer squares; Neck/Head remain circles)
        use_spine_ik = bool(j_hips and j_sp1 and j_sp3)
        fk_spine_grp = cmds.ls(cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_FKSpine_M_GRP"), parent=rootx_ctrl), long=True)[0]
        body_spine_specs = [
            (j_sp1, "FKSpine1_M", "torso_spine1", 16.0 * hs, (0, 1, 0), 3.0 * hs, 22.0 * hs),
            (j_sp2, "FKSpine2_M", "torso_spine2", 15.5 * hs, (0, 1, 0), 3.0 * hs, 21.5 * hs),
            (j_sp3, "FKChest_M",  "torso_chest",  18.0 * hs, (0, 1, 0), 3.5 * hs, 24.5 * hs),
        ]
        prev_sp_parent = fk_spine_grp
        fk_sp_ctrls: Dict[str, str] = {}
        fk_sp_rads: Dict[str, float] = {}
        for jnt, label, clamp_cat, min_rad, nrm, margin, max_r in body_spine_specs:
            if not jnt:
                continue
            jp = _wpos(jnt)
            rad = clamp_ctrl_radius(clamp_cat, _local_torso_radius(clothed_pts, jp[1], min_rad, margin=margin, max_r=max_r), hs)
            crv = _make_square(sanitize_maya_name(f"{prefix}_{label}"), rad, nrm, COL_CENTER, line_width=2.0)
            _, ctrl, _ = _wrap_ctrl(crv, jp, _wrot(jnt), parent=prev_sp_parent)
            _lock_hide(ctrl, ("tx", "ty", "tz", "sx", "sy", "sz", "v"))
            fk_sp_ctrls[label] = ctrl
            fk_sp_rads[label] = rad
            prev_sp_parent = ctrl

        fk_sp1_ctrl = fk_sp_ctrls.get("FKSpine1_M")
        fk_sp2_ctrl = fk_sp_ctrls.get("FKSpine2_M")
        fk_chest_ctrl = fk_sp_ctrls.get("FKChest_M") or prev_sp_parent

        if use_spine_ik and fk_sp1_ctrl and fk_chest_ctrl != fk_spine_grp:
            _, ctrl_chest, hip_swinger = _build_spine_ik_rig(
                prefix=prefix,
                j_hips=j_hips,
                j_sp1=j_sp1,
                j_sp2=j_sp2,
                j_sp3=j_sp3,
                rootx_ctrl=rootx_ctrl,
                fk_spine_grp=fk_spine_grp,
                fk_sp1=fk_sp1_ctrl,
                fk_sp2=fk_sp2_ctrl,
                fk_chest=fk_chest_ctrl,
                r_sp1=fk_sp_rads.get("FKSpine1_M", 16.0 * hs),
                r_sp2=fk_sp_rads.get("FKSpine2_M", 15.5 * hs),
                r_chest=fk_sp_rads.get("FKChest_M", 18.0 * hs),
                main_ctrl=main_ctrl,
                body_ctrls_grp=body_ctrls_grp,
                mech_grp=mech_grp,
                hip_swinger=hip_swinger,
                clothed_pts=clothed_pts,
                hs=hs,
            )
        else:
            _constrain_parent(rootx_ctrl, j_hips)
            for jnt, label in ((j_sp1, "FKSpine1_M"), (j_sp2, "FKSpine2_M"), (j_sp3, "FKChest_M")):
                c_fb = fk_sp_ctrls.get(label)
                if jnt and c_fb:
                    _constrain_orient(c_fb, jnt)
            ctrl_chest = fk_chest_ctrl

        # Neck -> Head (Head gets Global 0..10!; parented under ChestDrv_GRP so it tracks both FK & IK spine)
        prev_nh_parent = ctrl_chest
        ctrl_head = ctrl_chest
        for jnt, label, clamp_cat, min_rad, nrm, margin, max_r in (
            (j_neck, "FKNeck_M", "torso_neck",  8.0 * hs, (0, 1, 0), 2.2 * hs, 11.5 * hs),
            (j_head, "FKHead_M", "torso_head", 14.5 * hs, (0, 1, 0), 3.0 * hs, 19.0 * hs),
        ):
            if not jnt:
                continue
            jp = _wpos(jnt)
            if label == "FKHead_M":
                rad = clamp_ctrl_radius(clamp_cat, _local_torso_radius(geo_pts, jp[1] + 9.0, min_rad, margin=margin, band=8.0, max_x=16.0, max_r=max_r), hs)
            else:
                rad = clamp_ctrl_radius(clamp_cat, _local_torso_radius(clothed_pts, jp[1], min_rad, margin=margin, max_r=max_r), hs)
            crv = _make_circle(sanitize_maya_name(f"{prefix}_{label}"), rad, nrm, COL_CENTER)
            _set_color(crv, COL_CENTER, line_width=2.0)
            if label == "FKHead_M":
                cmds.move(0.0, 10.0, 0.0, f"{crv}.cv[*]", r=True)
            off, ctrl, _ = _wrap_ctrl(crv, jp, _wrot(jnt), parent=prev_nh_parent)
            _lock_hide(ctrl, ("tx", "ty", "tz", "sx", "sy", "sz", "v"))
            if label == "FKHead_M":
                ctrl = _add_global_space_switch(prefix, "head", ctrl, off, prev_nh_parent, main_inner_ctrl)
            _constrain_orient(ctrl, jnt)
            prev_nh_parent = ctrl
            if label == "FKHead_M":
                ctrl_head = ctrl

        # 3. Arms (Dual IK/FK + Scapula + AutoClavicle + Global on Upper Arm + Pole Vector + Fingers)
        if not cmds.attributeQuery("AutoClavicle", node=main_ctrl, exists=True):
            cmds.addAttr(main_ctrl, longName="AutoClavicle", niceName="抬臂自动带肩", attributeType="double", min=0.0, max=1.0, defaultValue=0.35, keyable=True)
        for side, col, sign_x in (("L", COL_LEFT, 1.0), ("R", COL_RIGHT, -1.0)):
            _build_arm_rig(prefix, side, col, sign_x, bone_name_to_node, ctrl_chest, main_ctrl, main_inner_ctrl, body_ctrls_grp, mech_grp, geo_pts, hs=hs)

        # 4. Legs (Dual IK/FK + Pole Vector + Reverse Foot Roll + HeelHeightOffset)
        foot_floor_y = float(metrics.get("foot_floor_y", 0.0))
        leg_parent = hip_swinger if hip_swinger else rootx_ctrl
        for side, col, sign_x in (("L", COL_LEFT, 1.0), ("R", COL_RIGHT, -1.0)):
            _build_leg_rig(prefix, side, col, sign_x, bone_name_to_node, leg_parent, main_ctrl, body_ctrls_grp, mech_grp, geo_pts, foot_floor_y=foot_floor_y, hs=hs, space_ref=heel_lift_grp, clothed_pts=clothed_pts)

        # 5. Eye Aim Look-At Controller (independent under Main_Inner + follows Head -> toggleable separately via Shixian_Kongzhiqi!)
        _build_eye_aim_rig(prefix, bone_name_to_node, ctrl_head, main_inner_ctrl, geo_group=geo_group)
        if out_timings is not None:
            out_timings["adv_ctrls"] = round(_time.perf_counter() - _tr_t0, 3)

        _tr_t1 = _time.perf_counter()
        _wire_limb_twist_drivers(prefix, bone_name_to_node)
        if out_timings is not None:
            out_timings["limb_twist"] = round(_time.perf_counter() - _tr_t1, 3)

        _tr_t2 = _time.perf_counter()
        try:
            wire_pose_corrective_drivers(prefix, bone_name_to_node, main_ctrl)
        except Exception as _exc_rc:
            cmds.warning(f"[KK_Maya] wire_pose_corrective_drivers failed for {prefix}: {_exc_rc}")
            if out_ledger is not None:
                from .auto_skin import make_rig_ledger_entry
                out_ledger.append(make_rig_ledger_entry(
                    "RIG_CORRECTIVE_WIRE_FAILED", prefix,
                    f"RigCraft 矫正驱动挂载异常：{_exc_rc}", "skip_corrective_drivers",
                    severity="warn", recoverable=True,
                ))
        if out_timings is not None:
            out_timings["rig_craft"] = round(_time.perf_counter() - _tr_t2, 3)

        _tr_t3 = _time.perf_counter()
        try:
            _add_external_targets(prefix, rig_grp=rig_grp, main_space_ref=heel_lift_grp)
        except Exception as _exc_et:
            cmds.warning(f"[KK_Maya] _add_external_targets failed for {prefix}: {_exc_et}")
            if out_ledger is not None:
                from .auto_skin import make_rig_ledger_entry
                out_ledger.append(make_rig_ledger_entry(
                    "RIG_EXTERNAL_TARGET_FAILED", prefix,
                    f"外部跟随目标挂载异常：{_exc_et}", "keep_default_ik_parenting",
                    severity="warn", recoverable=True,
                ))
        if out_timings is not None:
            out_timings["ext_targets"] = round(_time.perf_counter() - _tr_t3, 3)

        _tr_t4 = _time.perf_counter()
        normalize_secondary_fk_ctrl_radii(root_group, hs)
        _restyle_minimal_scene_controllers(root_group, hs)
        if out_timings is not None:
            out_timings["ctrl_sizing"] = round(_time.perf_counter() - _tr_t4, 3)

        if geo_group and cmds.objExists(geo_group):
            try:
                from .auto_skin import upgrade_character_skin_deformation
                skin_stats = upgrade_character_skin_deformation(geo_group, bone_name_to_node, prefix=prefix, main_ctrl=main_ctrl, add_joint_smooth=True)
                if out_timings is not None and isinstance(skin_stats, dict) and isinstance(skin_stats.get("timings"), dict):
                    out_timings.update(skin_stats["timings"])
            except Exception as _exc_sk:
                cmds.warning(f"[KK_Maya] upgrade_character_skin_deformation failed for {prefix}: {_exc_sk}")
                if out_ledger is not None:
                    from .auto_skin import make_rig_ledger_entry
                    out_ledger.append(make_rig_ledger_entry(
                        "RIG_SKIN_UPGRADE_FAILED", prefix,
                        f"蒙皮升级/AutoFitBody 异常：{_exc_sk}", "keep_base_skin_cluster",
                        severity="warn", recoverable=True,
                    ))
        return main_ctrl
    except Exception as exc:
        for aux in extra_ctrls_to_parent or []:
            if aux and cmds.objExists(aux):
                try:
                    pars = cmds.listRelatives(aux, parent=True, fullPath=True) or []
                    if pars and rig_grp in pars[0]:
                        cmds.parent(aux, root_group)
                except Exception:
                    pass
        if cmds.objExists(rig_grp):
            try:
                cmds.delete(rig_grp)
            except Exception:
                pass
        if out_ledger is not None:
            from .auto_skin import make_rig_ledger_entry
            out_ledger.append(make_rig_ledger_entry(
                "RIG_ADV_STYLE_BUILD_FAILED",
                prefix,
                f"内置 ADV-Style 躯干绑定异常已回滚：{exc}",
                "rollback_adv_style_keep_deform_joints",
                severity="error",
                recoverable=True,
            ))
        return None


def _build_arm_rig(
    prefix: str,
    side: str,
    color: int,
    sign_x: float,
    bmap: Dict[str, str],
    ctrl_chest: str,
    main_ctrl: str,
    global_ref: str,
    body_ctrls_grp: str,
    mech_grp: str,
    geo_pts: List[Tuple[float, float, float]],
    hs: float = 1.0,
) -> None:
    j_clav = _find_bone(bmap, f"cf_j_shoulder_{side}", f"cm_j_shoulder_{side}")
    j_arm = _find_bone(bmap, f"cf_j_arm00_{side}", f"cm_j_arm00_{side}")
    j_fore = _find_bone(bmap, f"cf_j_forearm01_{side}", f"cm_j_forearm01_{side}")
    j_hand = _find_bone(bmap, f"cf_j_hand_{side}", f"cm_j_hand_{side}")
    if not (j_arm and j_fore and j_hand):
        return

    # Clavicle / Scapula FK — distinctive raised shoulder arch floating ABOVE collarbone in WORLD space!
    p_arm = _wpos(j_arm)
    arm_parent = ctrl_chest
    clav_auto_sdk = None
    clav_p = _wpos(j_clav) if j_clav else p_arm
    if j_clav:
        # Build clean arched shoulder-strap handle in world space centered above shoulder midpoint
        mid_x = (clav_p[0] + p_arm[0]) * 0.5 + sign_x * 1.5
        arch_y = max(clav_p[1], p_arm[1]) + 7.5
        arch_z = clav_p[2]
        w_pts = [
            (mid_x - sign_x * 4.0, arch_y - 1.2, arch_z + 2.8),
            (mid_x + sign_x * 4.0, arch_y + 1.0, arch_z + 2.8),
            (mid_x + sign_x * 4.0, arch_y + 1.0, arch_z - 2.8),
            (mid_x - sign_x * 4.0, arch_y - 1.2, arch_z - 2.8),
            (mid_x - sign_x * 4.0, arch_y - 1.2, arch_z + 2.8),
        ]
        clav_crv = cmds.curve(degree=1, point=w_pts, name=sanitize_maya_name(f"{prefix}_FKScapula_{side}"))
        _set_color(clav_crv, color, line_width=2.5)
        # Keep curve CVs at exact world arch position while matching OFF pivot to cf_j_shoulder!
        clav_off = cmds.group(empty=True, name=f"{sanitize_maya_name(f'{prefix}_FKScapula_{side}')}_OFF")
        cmds.xform(clav_off, ws=True, translation=clav_p)
        clav_rot = _mirror_rot_x180(_wrot(j_clav)) if side == "R" else _wrot(j_clav)
        cmds.xform(clav_off, ws=True, rotation=clav_rot)
        clav_off = cmds.ls(cmds.parent(clav_off, ctrl_chest)[0], long=True)[0]
        clav_auto_sdk = cmds.ls(cmds.group(empty=True, name=f"{sanitize_maya_name(f'{prefix}_FKScapula_{side}')}_AutoSDK", parent=clav_off), long=True)[0]
        cmds.setAttr(f"{clav_auto_sdk}.translate", 0.0, 0.0, 0.0)
        cmds.setAttr(f"{clav_auto_sdk}.rotate", 0.0, 0.0, 0.0)
        clav_ctrl = cmds.ls(cmds.parent(clav_crv, clav_auto_sdk)[0], long=True)[0]
        cmds.makeIdentity(clav_ctrl, apply=True, translate=True, rotate=True, scale=True)
        cmds.xform(clav_ctrl, ws=True, pivots=clav_p)
        _lock_hide(clav_ctrl, ("tx", "ty", "tz", "sx", "sy", "sz", "v"))
        _constrain_orient(_make_drv_socket(clav_ctrl, j_clav) if side == "R" else clav_ctrl, j_clav)
        arm_parent = clav_ctrl

    # IK/FK Switch Control (clearly outside shoulder + draw on top)
    sw_pos = (p_arm[0] + sign_x * 7.0, p_arm[1] + 12.5, p_arm[2] - 6.0)
    sw_crv = _make_diamond(sanitize_maya_name(f"{prefix}_FKIKArm_{side}"), 2.5, COL_SWITCH)
    _set_color(sw_crv, COL_SWITCH, line_width=2.0)
    _, sw_ctrl, _ = _wrap_ctrl(sw_crv, sw_pos, (0, 0, 0), parent=arm_parent)
    _lock_hide(sw_ctrl, ("tx", "ty", "tz", "rx", "ry", "rz", "sx", "sy", "sz", "v"))
    cmds.addAttr(sw_ctrl, longName="IKFKBlend", attributeType="double", min=0.0, max=1.0, defaultValue=0.0, keyable=True)

    rev = cmds.createNode("reverse", name=sanitize_maya_name(f"{prefix}_armIKFKRev_{side}"))
    cmds.connectAttr(f"{sw_ctrl}.IKFKBlend", f"{rev}.inputX", force=True)

    # FK Chain Controls (sleek commercial radii + draw on top so sleeves never hide them + Global 0..10 on FKShoulder!)
    fk_grp = cmds.ls(cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_FKArm_{side}_GRP"), parent=arm_parent), long=True)[0]
    cmds.connectAttr(f"{rev}.outputX", f"{fk_grp}.visibility", force=True)

    from .rig_sizing import clamp_ctrl_radius
    p_fore = _wpos(j_fore)
    p_hand = _wpos(j_hand)
    p_shd_sample = (
        p_arm[0] * 0.72 + p_fore[0] * 0.28,
        p_arm[1] * 0.72 + p_fore[1] * 0.28,
        p_arm[2] * 0.72 + p_fore[2] * 0.28,
    )
    r_shd = clamp_ctrl_radius("shoulder", _local_limb_radius(geo_pts, p_shd_sample, 5.8 * hs, axis="x", margin=1.8 * hs, max_r=8.2 * hs), hs)
    r_elb = clamp_ctrl_radius("elbow", _local_limb_radius(geo_pts, p_fore, 5.0 * hs, axis="x", margin=1.6 * hs, max_r=7.2 * hs), hs)
    r_wrs = clamp_ctrl_radius("wrist", _local_limb_radius(geo_pts, p_hand, 4.4 * hs, axis="x", margin=1.4 * hs, max_r=6.2 * hs), hs)

    shd_rot = _mirror_rot_x180(_wrot(j_arm)) if side == "R" else _wrot(j_arm)
    elb_rot = _mirror_rot_x180(_wrot(j_fore)) if side == "R" else _wrot(j_fore)
    wrs_rot = _mirror_rot_x180(_wrot(j_hand)) if side == "R" else _wrot(j_hand)

    fk_shd_crv = _make_circle(sanitize_maya_name(f"{prefix}_FKShoulder_{side}"), r_shd, (1, 0, 0), color)
    _set_color(fk_shd_crv, color, line_width=2.0)
    fk_shd_off, fk_shd, _ = _wrap_ctrl(fk_shd_crv, p_arm, shd_rot, parent=fk_grp)
    _lock_hide(fk_shd, ("tx", "ty", "tz", "sx", "sy", "sz", "v"))
    fk_shd = _add_global_space_switch(prefix, f"arm_{side}", fk_shd, fk_shd_off, fk_grp, global_ref)

    fk_elb_crv = _make_circle(sanitize_maya_name(f"{prefix}_FKElbow_{side}"), r_elb, (1, 0, 0), color)
    _set_color(fk_elb_crv, color, line_width=1.8)
    _, fk_elb, _ = _wrap_ctrl(fk_elb_crv, p_fore, elb_rot, parent=fk_shd)
    _lock_hide(fk_elb, ("tx", "ty", "tz", "sx", "sy", "sz", "v"))

    fk_wrs_crv = _make_circle(sanitize_maya_name(f"{prefix}_FKWrist_{side}"), r_wrs, (1, 0, 0), color)
    _set_color(fk_wrs_crv, color, line_width=1.8)
    _, fk_wrs, _ = _wrap_ctrl(fk_wrs_crv, p_hand, wrs_rot, parent=fk_elb)
    _lock_hide(fk_wrs, ("tx", "ty", "tz", "sx", "sy", "sz", "v"))

    # IK Helper Joint Chain (tiny -0.35cm backward elbow pre-bend; driven by arm_parent so ZERO DG cycles!)
    ik_chain_grp = cmds.ls(cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_IKArmChain_{side}_GRP"), parent=mech_grp), long=True)[0]
    cmds.xform(ik_chain_grp, ws=True, translation=p_arm)
    cmds.parentConstraint(arm_parent, ik_chain_grp, maintainOffset=True)

    p_fore_bend = (p_fore[0], p_fore[1], p_fore[2] - 0.35)

    cmds.select(ik_chain_grp, replace=True)
    ik_j_arm = cmds.ls(cmds.joint(name=sanitize_maya_name(f"{prefix}_ikArm_{side}"), position=p_arm), long=True)[0]
    ik_j_fore = cmds.ls(cmds.joint(name=sanitize_maya_name(f"{prefix}_ikFore_{side}"), position=p_fore_bend), long=True)[0]
    ik_j_hand = cmds.ls(cmds.joint(name=sanitize_maya_name(f"{prefix}_ikHand_{side}"), position=p_hand), long=True)[0]
    cmds.setAttr(f"{ik_j_fore}.preferredAngleY", -20.0 * sign_x)

    # IK Hand Control (sized outside sleeves!) & Pole Vector (42cm behind elbow)
    ik_ctrl_grp = cmds.ls(cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_IKArm_{side}_GRP"), parent=body_ctrls_grp), long=True)[0]
    cmds.connectAttr(f"{sw_ctrl}.IKFKBlend", f"{ik_ctrl_grp}.visibility", force=True)

    ik_arm_sz = clamp_ctrl_radius("ik_arm", r_wrs * 0.95, hs) * 2.0
    ik_arm_crv = _make_box(sanitize_maya_name(f"{prefix}_IKArm_{side}"), ik_arm_sz, ik_arm_sz, ik_arm_sz, color)
    _set_color(ik_arm_crv, color, line_width=2.0)
    _, ik_arm_ctrl, _ = _wrap_ctrl(ik_arm_crv, p_hand, (0, 0, 0), parent=ik_ctrl_grp)
    _lock_hide(ik_arm_ctrl, ("sx", "sy", "sz", "v"))

    pole_pos = (p_fore[0], p_fore[1], p_fore[2] - 42.0)
    pole_crv = _make_diamond(sanitize_maya_name(f"{prefix}_PoleArm_{side}"), 4.0, color)
    _set_color(pole_crv, color, line_width=2.0)
    _, pole_ctrl, _ = _wrap_ctrl(pole_crv, pole_pos, (0, 0, 0), parent=ik_ctrl_grp)
    _lock_hide(pole_ctrl, ("rx", "ry", "rz", "sx", "sy", "sz", "v"))

    ikh = cmds.ikHandle(
        name=sanitize_maya_name(f"{prefix}_ikArmH_{side}"),
        startJoint=ik_j_arm,
        endEffector=ik_j_hand,
        solver="ikRPsolver",
    )[0]
    cmds.parent(ikh, ik_arm_ctrl)
    cmds.setAttr(f"{ikh}.visibility", 0)
    cmds.poleVectorConstraint(pole_ctrl, ikh)

    # Child handDrv socket aligned to j_hand bind world pose so IK hand switching has 0-deg rotation offset
    hand_drv = cmds.ls(cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_handDrv_{side}"), parent=ik_arm_ctrl), long=True)[0]
    cmds.xform(hand_drv, ws=True, translation=_wpos(j_hand))
    cmds.xform(hand_drv, ws=True, rotation=_wrot(j_hand))

    # Blend FK & IK onto Koikatsu deform joints
    fk_shd_drv = _make_drv_socket(fk_shd, j_arm) if side == "R" else fk_shd
    fk_elb_drv = _make_drv_socket(fk_elb, j_fore) if side == "R" else fk_elb
    fk_wrs_drv = _make_drv_socket(fk_wrs, j_hand) if side == "R" else fk_wrs
    for fk_src, ik_src, kk_jnt in ((fk_shd_drv, ik_j_arm, j_arm), (fk_elb_drv, ik_j_fore, j_fore), (fk_wrs_drv, hand_drv, j_hand)):
        oc = cmds.orientConstraint(fk_src, ik_src, kk_jnt, maintainOffset=True)[0]
        cmds.setAttr(f"{oc}.interpType", 2)
        kr = cmds.getAttr(f"{kk_jnt}.rotate")[0]
        if any(abs(v) > 1.0 for v in kr):
            cmds.setAttr(f"{oc}.offset", 0.0, 0.0, 0.0, type="double3")
        w_attrs = cmds.orientConstraint(oc, q=True, weightAliasList=True)
        cmds.connectAttr(f"{rev}.outputX", f"{oc}.{w_attrs[0]}", force=True)
        cmds.connectAttr(f"{sw_ctrl}.IKFKBlend", f"{oc}.{w_attrs[1]}", force=True)

    # Cycle-free AutoClavicle (blends FK shoulder angle & IK aim under ctrl_chest -> clav_auto_sdk)
    if clav_auto_sdk and cmds.objExists(clav_auto_sdk) and cmds.attributeQuery("AutoClavicle", node=main_ctrl, exists=True):
        try:
            # FK path: with L/R mirror behavior, +rz lifts UP on BOTH L and R!
            fk_sr_z = cmds.createNode("setRange", name=sanitize_maya_name(f"{prefix}_clavFkZ_sr_{side}"))
            cmds.setAttr(f"{fk_sr_z}.oldMinX", 15.0)
            cmds.setAttr(f"{fk_sr_z}.oldMaxX", 110.0)
            cmds.setAttr(f"{fk_sr_z}.minX", 0.0)
            cmds.setAttr(f"{fk_sr_z}.maxX", 30.0)
            cmds.connectAttr(f"{fk_shd}.rotateZ", f"{fk_sr_z}.valueX", force=True)

            fk_clp_y = cmds.createNode("clamp", name=sanitize_maya_name(f"{prefix}_clavFkY_clp_{side}"))
            cmds.setAttr(f"{fk_clp_y}.minR", -90.0)
            cmds.setAttr(f"{fk_clp_y}.maxR", 90.0)
            cmds.connectAttr(f"{fk_shd}.rotateY", f"{fk_clp_y}.inputR", force=True)
            fk_md_y = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_clavFkY_md_{side}"))
            cmds.connectAttr(f"{fk_clp_y}.outputR", f"{fk_md_y}.input1X", force=True)
            cmds.setAttr(f"{fk_md_y}.input2X", 0.20)

            # IK path: independent aim group under ctrl_chest (NOT under clav_ctrl -> ZERO cycle!)
            aim_grp = cmds.ls(cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_autoClavAim_{side}"), parent=ctrl_chest), long=True)[0]
            cmds.xform(aim_grp, ws=True, translation=clav_p)
            cmds.aimConstraint(
                ik_arm_ctrl, aim_grp,
                name=sanitize_maya_name(f"{prefix}_autoClavAimC_{side}"),
                aimVector=(sign_x, 0.0, 0.0),
                upVector=(0.0, 1.0, 0.0),
                worldUpType="objectrotation",
                worldUpVector=(0.0, 1.0, 0.0),
                worldUpObject=ctrl_chest,
                maintainOffset=True,
            )
            ik_md = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_clavIk_md_{side}"))
            cmds.connectAttr(f"{aim_grp}.rotateY", f"{ik_md}.input1Y", force=True)
            cmds.connectAttr(f"{aim_grp}.rotateZ", f"{ik_md}.input1Z", force=True)
            cmds.setAttr(f"{ik_md}.input2Y", 0.20 * sign_x)
            cmds.setAttr(f"{ik_md}.input2Z", 0.30 * sign_x)

            bc = cmds.createNode("blendColors", name=sanitize_maya_name(f"{prefix}_clavBlend_{side}"))
            cmds.connectAttr(f"{sw_ctrl}.IKFKBlend", f"{bc}.blender", force=True)
            cmds.connectAttr(f"{ik_md}.outputY", f"{bc}.color1G", force=True)
            cmds.connectAttr(f"{ik_md}.outputZ", f"{bc}.color1B", force=True)
            cmds.connectAttr(f"{fk_md_y}.outputX", f"{bc}.color2G", force=True)
            cmds.connectAttr(f"{fk_sr_z}.outValueX", f"{bc}.color2B", force=True)

            md_auto = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_clavAutoScale_{side}"))
            cmds.connectAttr(f"{bc}.outputG", f"{md_auto}.input1Y", force=True)
            cmds.connectAttr(f"{bc}.outputB", f"{md_auto}.input1Z", force=True)
            cmds.connectAttr(f"{main_ctrl}.AutoClavicle", f"{md_auto}.input2Y", force=True)
            cmds.connectAttr(f"{main_ctrl}.AutoClavicle", f"{md_auto}.input2Z", force=True)
            cmds.connectAttr(f"{md_auto}.outputY", f"{clav_auto_sdk}.rotateY", force=True)
            cmds.connectAttr(f"{md_auto}.outputZ", f"{clav_auto_sdk}.rotateZ", force=True)
        except Exception:
            pass

    # Build Fingers (Master Fist/Curl/Spread + Individual FK)
    _build_fingers_rig(prefix, side, color, sign_x, bmap, j_hand, body_ctrls_grp)


def _build_fingers_rig(
    prefix: str,
    side: str,
    color: int,
    sign_x: float,
    bmap: Dict[str, str],
    j_hand: str,
    main_ctrl: str,
) -> None:
    finger_specs = [
        ("Thumb", "thumb", 0.0),
        ("Index", "index", 1.0),
        ("Middle", "middle", 0.0),
        ("Ring", "ring", -1.0),
        ("Pinky", "little", -2.0),
    ]

    # Master Finger Controller follows hand
    hand_pos = _wpos(j_hand)
    f_master_crv = _make_diamond(sanitize_maya_name(f"{prefix}_Fingers_{side}"), 2.8, color)
    _set_color(f_master_crv, color, line_width=2.0)
    f_master_off, f_master, _ = _wrap_ctrl(
        f_master_crv,
        (hand_pos[0] + sign_x * 4.0, hand_pos[1] + 5.5, hand_pos[2] - 4.0),
        (0, 0, 0),
        parent=main_ctrl,
    )
    cmds.parentConstraint(j_hand, f_master_off, maintainOffset=True)
    _lock_hide(f_master, ("tx", "ty", "tz", "rx", "ry", "rz", "sx", "sy", "sz", "v"))

    cmds.addAttr(f_master, longName="Fist", attributeType="double", min=-30.0, max=90.0, defaultValue=0.0, keyable=True)
    cmds.addAttr(f_master, longName="Spread", attributeType="double", min=-20.0, max=40.0, defaultValue=0.0, keyable=True)
    for fname, _, _ in finger_specs:
        cmds.addAttr(f_master, longName=f"Curl{fname}", attributeType="double", min=-30.0, max=90.0, defaultValue=0.0, keyable=True)

    fingers_grp = cmds.ls(cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_FingersFK_{side}_GRP"), parent=main_ctrl), long=True)[0]
    cmds.parentConstraint(j_hand, fingers_grp, maintainOffset=True)

    # With L/R mirror behavior (Rx180 on R), curl_sign is -1.0 on BOTH L and R!
    curl_sign = -1.0

    for fname, kk_key, spread_mul in finger_specs:
        parent_ctrl = fingers_grp
        for seg in (1, 2, 3):
            jnt = _find_bone(bmap, f"cf_j_{kk_key}0{seg}_{side}", f"cm_j_{kk_key}0{seg}_{side}")
            if not jnt:
                continue
            crv = _make_circle(sanitize_maya_name(f"{prefix}_FK{fname}{seg}_{side}"), 1.8 - seg * 0.2, (1, 0, 0), color)
            _set_color(crv, color, line_width=1.5)
            f_rot = _mirror_rot_x180(_wrot(jnt)) if side == "R" else _wrot(jnt)
            _, ctrl, sdk = _wrap_ctrl(crv, _wpos(jnt), f_rot, parent=parent_ctrl, with_sdk=True)
            _lock_hide(ctrl, ("tx", "ty", "tz", "sx", "sy", "sz", "v"))
            _constrain_orient(_make_drv_socket(ctrl, jnt) if side == "R" else ctrl, jnt)

            # Sum Fist + individual Curl attribute -> SDK rotateZ
            pma = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_{fname}{seg}_{side}_curlSum"))
            cmds.connectAttr(f"{f_master}.Fist", f"{pma}.input1D[0]", force=True)
            cmds.connectAttr(f"{f_master}.Curl{fname}", f"{pma}.input1D[1]", force=True)

            md = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_{fname}{seg}_{side}_curlSign"))
            cmds.connectAttr(f"{pma}.output1D", f"{md}.input1X", force=True)
            # Thumb curls slightly less and on Y/Z; other fingers curl cleanly around Z
            factor = (0.55 if fname == "Thumb" else 1.0) * curl_sign
            cmds.setAttr(f"{md}.input2X", factor)
            cmds.connectAttr(f"{md}.outputX", f"{sdk}.rotateZ", force=True)

            # Spread on knuckle segment 1 only (rotateY)
            if seg == 1 and abs(spread_mul) > 1e-4:
                md_sp = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_{fname}_{side}_spreadMD"))
                cmds.connectAttr(f"{f_master}.Spread", f"{md_sp}.input1X", force=True)
                cmds.setAttr(f"{md_sp}.input2X", spread_mul * 0.4)
                cmds.connectAttr(f"{md_sp}.outputX", f"{sdk}.rotateY", force=True)

            parent_ctrl = ctrl


def _build_leg_rig(
    prefix: str,
    side: str,
    color: int,
    sign_x: float,
    bmap: Dict[str, str],
    hip_parent_ctrl: str,
    main_ctrl: str,
    body_ctrls_grp: str,
    mech_grp: str,
    geo_pts: List[Tuple[float, float, float]],
    foot_floor_y: float = 0.0,
    hs: float = 1.0,
    space_ref: Optional[str] = None,
    clothed_pts: Optional[List[Tuple[float, float, float]]] = None,
) -> None:
    j_hip = _find_bone(bmap, f"cf_j_thigh00_{side}", f"cm_j_thigh00_{side}")
    j_knee = _find_bone(bmap, f"cf_j_leg01_{side}", f"cm_j_leg01_{side}")
    j_ankle = _find_bone(bmap, f"cf_j_leg03_{side}", f"cm_j_leg03_{side}", f"cf_j_foot_{side}")
    j_foot = _find_bone(bmap, f"cf_j_foot_{side}", f"cm_j_foot_{side}")
    j_toes = _find_bone(bmap, f"cf_j_toes_{side}", f"cm_j_toes_{side}")
    if not (j_hip and j_knee and j_ankle):
        return
    has_distinct_foot = bool(j_foot and j_foot != j_ankle and j_foot != j_toes)

    # Switch Control (default 1 = IK for legs; pushed outward beyond puffy skirt/dress + channels locked!)
    p_hip = _wpos(j_hip)
    p_knee = _wpos(j_knee)
    p_ankle = _wpos(j_ankle)
    pts_for_sw = clothed_pts if clothed_pts else geo_pts
    band_xs = [
        abs(p[0]) for p in pts_for_sw
        if (p_hip[1] - 28.0 * hs) <= p[1] <= (p_hip[1] + 8.0 * hs)
        and (p[0] * sign_x) > 0.0
        and abs(p[0]) < 75.0 * hs
    ]
    band_xs.sort()
    outer_x = band_xs[int(0.95 * (len(band_xs) - 1))] if band_xs else 0.0
    sw_abs_x = max(abs(p_hip[0]) + 30.0 * hs, min(65.0 * hs, outer_x + 9.0 * hs))
    sw_pos = (sign_x * sw_abs_x, p_hip[1] - 4.0 * hs, p_hip[2] + 4.0 * hs)
    sw_crv = _make_flat_diamond(sanitize_maya_name(f"{prefix}_FKIKLeg_{side}"), 3.8 * hs, COL_SWITCH, plane="xy", line_width=2.0)
    sw_off, sw_ctrl, _ = _wrap_ctrl(sw_crv, sw_pos, (0, 0, 0), parent=hip_parent_ctrl)
    _lock_hide(sw_ctrl, ("tx", "ty", "tz", "rx", "ry", "rz", "sx", "sy", "sz", "v"))
    _lock_hide(sw_off, ("tx", "ty", "tz", "rx", "ry", "rz", "sx", "sy", "sz", "v"))
    cmds.addAttr(sw_ctrl, longName="IKFKBlend", attributeType="double", min=0.0, max=1.0, defaultValue=1.0, keyable=True)

    rev = cmds.createNode("reverse", name=sanitize_maya_name(f"{prefix}_legIKFKRev_{side}"))
    cmds.connectAttr(f"{sw_ctrl}.IKFKBlend", f"{rev}.inputX", force=True)

    # FK Leg Controls (sleek commercial radii + default alwaysDrawOnTop=False!)
    fk_grp = cmds.ls(cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_FKLeg_{side}_GRP"), parent=hip_parent_ctrl), long=True)[0]
    cmds.connectAttr(f"{rev}.outputX", f"{fk_grp}.visibility", force=True)

    from .rig_sizing import clamp_ctrl_radius
    r_hip = clamp_ctrl_radius("hip", _local_limb_radius(geo_pts, p_hip, 10.5 * hs, axis="y", margin=2.2 * hs, max_r=14.5 * hs), hs)
    r_knee = clamp_ctrl_radius("knee", _local_limb_radius(geo_pts, p_knee, 8.0 * hs, axis="y", margin=2.0 * hs, max_r=11.5 * hs), hs)
    r_ank = clamp_ctrl_radius("ankle", _local_limb_radius(geo_pts, p_ankle, 6.8 * hs, axis="y", margin=1.8 * hs, max_r=9.8 * hs), hs)

    hip_rot = _mirror_rot_x180(_wrot(j_hip)) if side == "R" else _wrot(j_hip)
    knee_rot = _mirror_rot_x180(_wrot(j_knee)) if side == "R" else _wrot(j_knee)
    ank_rot = _mirror_rot_x180(_wrot(j_ankle)) if side == "R" else _wrot(j_ankle)

    fk_hip_crv = _make_circle(sanitize_maya_name(f"{prefix}_FKHip_{side}"), r_hip, (0, 1, 0), color)
    _set_color(fk_hip_crv, color, line_width=1.8)
    _, fk_hip, _ = _wrap_ctrl(fk_hip_crv, p_hip, hip_rot, parent=fk_grp)
    _lock_hide(fk_hip, ("tx", "ty", "tz", "sx", "sy", "sz", "v"))

    fk_knee_crv = _make_circle(sanitize_maya_name(f"{prefix}_FKKnee_{side}"), r_knee, (0, 1, 0), color)
    _set_color(fk_knee_crv, color, line_width=1.8)
    _, fk_knee, _ = _wrap_ctrl(fk_knee_crv, p_knee, knee_rot, parent=fk_hip)
    _lock_hide(fk_knee, ("tx", "ty", "tz", "sx", "sy", "sz", "v"))

    fk_ank_crv = _make_circle(sanitize_maya_name(f"{prefix}_FKAnkle_{side}"), r_ank, (0, 1, 0), color)
    _set_color(fk_ank_crv, color, line_width=1.8)
    _, fk_ank, _ = _wrap_ctrl(fk_ank_crv, p_ankle, ank_rot, parent=fk_knee)
    _lock_hide(fk_ank, ("tx", "ty", "tz", "sx", "sy", "sz", "v"))

    fk_ank_drv = _make_drv_socket(fk_ank, j_ankle) if side == "R" else fk_ank
    fk_foot_heel_drv = None
    if has_distinct_foot:
        fk_foot_heel_drv = cmds.ls(
            cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_FKFootHeelDrv_{side}"), parent=fk_ank_drv),
            long=True,
        )[0]
        cmds.xform(fk_foot_heel_drv, ws=True, translation=_wpos(j_foot), rotation=_wrot(j_foot))

    fk_toe = None
    fk_toe_heel_grp = None
    if j_toes and j_toes != j_ankle:
        toe_rot = _mirror_rot_x180(_wrot(j_toes)) if side == "R" else _wrot(j_toes)
        fk_toe_parent_base = fk_foot_heel_drv if fk_foot_heel_drv else fk_ank_drv
        fk_toe_crv = _make_circle(sanitize_maya_name(f"{prefix}_FKToes_{side}"), 7.0, (0, 1, 0), color)
        _set_color(fk_toe_crv, color, line_width=1.8)
        _, fk_toe, _ = _wrap_ctrl(fk_toe_crv, _wpos(j_toes), toe_rot, parent=fk_toe_parent_base)
        _lock_hide(fk_toe, ("tx", "ty", "tz", "sx", "sy", "sz", "v"))
        fk_toe_parent = (cmds.listRelatives(fk_toe, parent=True, fullPath=True) or [None])[0]
        if fk_toe_parent:
            fk_toe_heel_grp = cmds.ls(
                cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_FKToes_{side}_HeelToe"), parent=fk_toe_parent),
                long=True,
            )[0]
            cmds.setAttr(f"{fk_toe_heel_grp}.translate", 0.0, 0.0, 0.0)
            cmds.setAttr(f"{fk_toe_heel_grp}.rotate", 0.0, 0.0, 0.0)
            fk_toe = cmds.ls(cmds.parent(fk_toe, fk_toe_heel_grp)[0], long=True)[0]

    # IK Helper Joint Chain parented directly under HipSwinger_M (zero hip-swing/lying thigh-root drift!)
    ik_chain_grp = cmds.ls(cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_IKLegChain_{side}_GRP"), parent=hip_parent_ctrl), long=True)[0]
    cmds.xform(ik_chain_grp, ws=True, translation=p_hip)
    cmds.setAttr(f"{ik_chain_grp}.visibility", 0)
    _lock_hide(ik_chain_grp, ("tx", "ty", "tz", "rx", "ry", "rz", "sx", "sy", "sz", "v"))

    p_knee_bend = (p_knee[0], p_knee[1], p_knee[2] + 0.05)
    p_toes = _wpos(j_toes) if j_toes else (p_ankle[0], 2.0, p_ankle[2] + 9.0)

    cmds.select(ik_chain_grp, replace=True)
    ik_j_hip = cmds.ls(cmds.joint(name=sanitize_maya_name(f"{prefix}_ikHip_{side}"), position=p_hip), long=True)[0]
    ik_j_knee = cmds.ls(cmds.joint(name=sanitize_maya_name(f"{prefix}_ikKnee_{side}"), position=p_knee_bend), long=True)[0]
    ik_j_ank = cmds.ls(cmds.joint(name=sanitize_maya_name(f"{prefix}_ikAnkle_{side}"), position=p_ankle), long=True)[0]
    cmds.setAttr(f"{ik_j_knee}.preferredAngleX", 20.0)

    # IK Foot Control (wider than shoes!) + Reverse Foot Roll Hierarchy
    ik_ctrl_grp = cmds.ls(cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_IKLeg_{side}_GRP"), parent=body_ctrls_grp), long=True)[0]
    cmds.connectAttr(f"{sw_ctrl}.IKFKBlend", f"{ik_ctrl_grp}.visibility", force=True)

    from .rig_sizing import measure_foot_bounds
    fw, fh, fl, fcenter = measure_foot_bounds(geo_pts, p_ankle, p_toes, foot_floor_y, hs)
    foot_crv = _make_box(sanitize_maya_name(f"{prefix}_IKLeg_{side}"), fw, fh, fl, color)
    _, ik_leg_ctrl, _ = _wrap_ctrl(foot_crv, fcenter, (0, 0, 0), parent=ik_ctrl_grp)
    _lock_hide(ik_leg_ctrl, ("sx", "sy", "sz", "v"))

    cmds.addAttr(ik_leg_ctrl, longName="FootRoll", attributeType="double", min=-60.0, max=90.0, defaultValue=0.0, keyable=True)
    cmds.addAttr(ik_leg_ctrl, longName="ToeTap", attributeType="double", min=-45.0, max=60.0, defaultValue=0.0, keyable=True)
    cmds.addAttr(ik_leg_ctrl, longName="HeelPivot", attributeType="double", min=-60.0, max=60.0, defaultValue=0.0, keyable=True)
    # Clean Stiletto-aligned 3-joint heel controls (old HeelHeightOffset/HeelPitch removed from IKLeg)
    cmds.addAttr(ik_leg_ctrl, longName="HeelAnkleAngle", niceName="脚踝角度", attributeType="double", min=-60.0, max=60.0, defaultValue=0.0, keyable=True)
    cmds.addAttr(ik_leg_ctrl, longName="HeelLegAngle", niceName="小腿角度", attributeType="double", min=-60.0, max=60.0, defaultValue=0.0, keyable=True)
    cmds.addAttr(ik_leg_ctrl, longName="HeelToeAngle", niceName="脚尖角度", attributeType="double", min=-60.0, max=60.0, defaultValue=0.0, keyable=True)
    # Hidden legacy compatibility plugs (prevents heel_fix.py from re-adding visible duplicate attrs)
    cmds.addAttr(ik_leg_ctrl, longName="HeelPitchOffset", attributeType="double", min=-60.0, max=60.0, defaultValue=0.0, keyable=False)
    cmds.setAttr(f"{ik_leg_ctrl}.HeelPitchOffset", channelBox=False)
    cmds.addAttr(ik_leg_ctrl, longName="ToeCounterOffset", attributeType="double", min=-60.0, max=60.0, defaultValue=0.0, keyable=False)
    cmds.setAttr(f"{ik_leg_ctrl}.ToeCounterOffset", channelBox=False)

    # Reverse Foot Pivots: ik_leg_ctrl -> heel_piv -> toe_piv -> ball_piv -> heel_adapt -> ankle_drv (-> foot_heel_drv)
    heel_piv = cmds.ls(cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_heelPiv_{side}"), parent=ik_leg_ctrl), long=True)[0]
    cmds.xform(heel_piv, ws=True, translation=(p_ankle[0], foot_floor_y, p_ankle[2] - 4.5))

    toe_piv = cmds.ls(cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_toePiv_{side}"), parent=heel_piv), long=True)[0]
    cmds.xform(toe_piv, ws=True, translation=(p_toes[0], foot_floor_y, p_toes[2] + 5.0))

    ball_piv = cmds.ls(cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_ballPiv_{side}"), parent=toe_piv), long=True)[0]
    cmds.xform(ball_piv, ws=True, translation=p_toes)

    heel_adapt = cmds.ls(cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_heelAdapt_{side}"), parent=ball_piv), long=True)[0]
    cmds.xform(heel_adapt, ws=True, translation=p_ankle)

    ankle_drv = cmds.ls(cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_ankleDrv_{side}"), parent=heel_adapt), long=True)[0]
    cmds.xform(ankle_drv, ws=True, translation=p_ankle)

    foot_heel_drv = None
    if has_distinct_foot:
        foot_heel_drv = cmds.ls(
            cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_footHeelDrv_{side}"), parent=ankle_drv),
            long=True,
        )[0]
        cmds.xform(foot_heel_drv, ws=True, translation=_wpos(j_foot), rotation=(0.0, 0.0, 0.0))

    # 1. Leg ankle-hinge sum (Stiletto angleLeg -> cf_j_leg03)
    pma_leg = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_heelLegSum_{side}"))
    cmds.setAttr(f"{pma_leg}.operation", 1)
    cmds.connectAttr(f"{ik_leg_ctrl}.HeelLegAngle", f"{pma_leg}.input1D[0]", force=True)
    if cmds.attributeQuery("HeelLegAngle", node=main_ctrl, exists=True):
        cmds.connectAttr(f"{main_ctrl}.HeelLegAngle", f"{pma_leg}.input1D[1]", force=True)

    # 2. Mid-foot/instep pitch sum (Stiletto angleAnkle + legacy Main.HeelPitch -> cf_j_foot, zero ankle bulge!)
    pma_hp = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_heelPitchSum_{side}"))
    cmds.setAttr(f"{pma_hp}.operation", 1)
    cmds.connectAttr(f"{ik_leg_ctrl}.HeelAnkleAngle", f"{pma_hp}.input1D[0]", force=True)
    if cmds.attributeQuery("HeelPitch", node=main_ctrl, exists=True):
        cmds.connectAttr(f"{main_ctrl}.HeelPitch", f"{pma_hp}.input1D[1]", force=True)
    cmds.connectAttr(f"{ik_leg_ctrl}.HeelPitchOffset", f"{pma_hp}.input1D[2]", force=True)
    if cmds.attributeQuery("HeelAnkleAngle", node=main_ctrl, exists=True):
        cmds.connectAttr(f"{main_ctrl}.HeelAnkleAngle", f"{pma_hp}.input1D[3]", force=True)

    if has_distinct_foot and foot_heel_drv:
        cmds.connectAttr(f"{pma_leg}.output1D", f"{heel_adapt}.rotateX", force=True)
        cmds.connectAttr(f"{pma_hp}.output1D", f"{foot_heel_drv}.rotateX", force=True)
        if fk_foot_heel_drv:
            cmds.connectAttr(f"{pma_hp}.output1D", f"{fk_foot_heel_drv}.rotateX", force=True)
    else:
        pma_leg_fb = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_heelLegFallbackSum_{side}"))
        cmds.setAttr(f"{pma_leg_fb}.operation", 1)
        cmds.connectAttr(f"{pma_leg}.output1D", f"{pma_leg_fb}.input1D[0]", force=True)
        cmds.connectAttr(f"{pma_hp}.output1D", f"{pma_leg_fb}.input1D[1]", force=True)
        cmds.connectAttr(f"{pma_leg_fb}.output1D", f"{heel_adapt}.rotateX", force=True)

    toe_tap_grp = cmds.ls(cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_toeTapDrv_{side}"), parent=toe_piv), long=True)[0]
    cmds.xform(toe_tap_grp, ws=True, translation=p_toes)

    # Wire FootRoll: [-60..0] -> heel_piv.rx, [0..35] -> ball_piv.rx, [35..90] -> toe_piv.rx
    clp_heel = cmds.createNode("clamp", name=sanitize_maya_name(f"{prefix}_heelRoll_{side}"))
    cmds.setAttr(f"{clp_heel}.minR", -60.0)
    cmds.setAttr(f"{clp_heel}.maxR", 0.0)
    cmds.connectAttr(f"{ik_leg_ctrl}.FootRoll", f"{clp_heel}.inputR", force=True)
    cmds.connectAttr(f"{clp_heel}.outputR", f"{heel_piv}.rotateX", force=True)
    cmds.connectAttr(f"{ik_leg_ctrl}.HeelPivot", f"{heel_piv}.rotateY", force=True)

    clp_ball = cmds.createNode("clamp", name=sanitize_maya_name(f"{prefix}_ballRoll_{side}"))
    cmds.setAttr(f"{clp_ball}.minR", 0.0)
    cmds.setAttr(f"{clp_ball}.maxR", 35.0)
    cmds.connectAttr(f"{ik_leg_ctrl}.FootRoll", f"{clp_ball}.inputR", force=True)
    cmds.connectAttr(f"{clp_ball}.outputR", f"{ball_piv}.rotateX", force=True)

    sr_toe = cmds.createNode("setRange", name=sanitize_maya_name(f"{prefix}_toeRoll_{side}"))
    cmds.setAttr(f"{sr_toe}.oldMinX", 35.0)
    cmds.setAttr(f"{sr_toe}.oldMaxX", 90.0)
    cmds.setAttr(f"{sr_toe}.minX", 0.0)
    cmds.setAttr(f"{sr_toe}.maxX", 55.0)
    cmds.connectAttr(f"{ik_leg_ctrl}.FootRoll", f"{sr_toe}.valueX", force=True)
    cmds.connectAttr(f"{sr_toe}.outValueX", f"{toe_piv}.rotateX", force=True)

    # 3. Local-relative Toe sum (Stiletto angleToes + HeelToeCounter - ToeTap):
    # Add total_leg + total_ankle onto toe_tap_grp so Leg+Ankle+Toes==0 keeps toes DEAD FLAT on floor!
    md_tap = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_toeTapNeg_{side}"))
    cmds.connectAttr(f"{ik_leg_ctrl}.ToeTap", f"{md_tap}.input1X", force=True)
    cmds.setAttr(f"{md_tap}.input2X", -1.0)
    pma_ht = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_heelToeSum_{side}"))
    cmds.setAttr(f"{pma_ht}.operation", 1)
    cmds.connectAttr(f"{md_tap}.outputX", f"{pma_ht}.input1D[0]", force=True)
    if cmds.attributeQuery("HeelToeCounter", node=main_ctrl, exists=True):
        cmds.connectAttr(f"{main_ctrl}.HeelToeCounter", f"{pma_ht}.input1D[1]", force=True)
    cmds.connectAttr(f"{ik_leg_ctrl}.ToeCounterOffset", f"{pma_ht}.input1D[2]", force=True)
    cmds.connectAttr(f"{ik_leg_ctrl}.HeelToeAngle", f"{pma_ht}.input1D[3]", force=True)

    pma_toe_world = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_heelToeWorldSum_{side}"))
    cmds.setAttr(f"{pma_toe_world}.operation", 1)
    cmds.connectAttr(f"{pma_ht}.output1D", f"{pma_toe_world}.input1D[0]", force=True)
    cmds.connectAttr(f"{pma_leg}.output1D", f"{pma_toe_world}.input1D[1]", force=True)
    if has_distinct_foot:
        cmds.connectAttr(f"{pma_hp}.output1D", f"{pma_toe_world}.input1D[2]", force=True)
    cmds.connectAttr(f"{pma_toe_world}.output1D", f"{toe_tap_grp}.rotateX", force=True)

    if fk_toe_heel_grp:
        pma_fk_toe = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_fkToeHeelSum_{side}"))
        cmds.setAttr(f"{pma_fk_toe}.operation", 1)
        if cmds.attributeQuery("HeelToeCounter", node=main_ctrl, exists=True):
            cmds.connectAttr(f"{main_ctrl}.HeelToeCounter", f"{pma_fk_toe}.input1D[0]", force=True)
        cmds.connectAttr(f"{ik_leg_ctrl}.HeelToeAngle", f"{pma_fk_toe}.input1D[1]", force=True)
        cmds.connectAttr(f"{ik_leg_ctrl}.ToeCounterOffset", f"{pma_fk_toe}.input1D[2]", force=True)
        cmds.connectAttr(f"{pma_fk_toe}.output1D", f"{fk_toe_heel_grp}.rotateX", force=True)

    # Knee Pole Vector (+Z in front of knees) with Global / Follow space switch (DEFAULT = Follow!)
    pole_pos = (p_knee[0], p_knee[1], p_knee[2] + 40.0)
    pole_crv = _make_diamond(sanitize_maya_name(f"{prefix}_PoleLeg_{side}"), 3.8, color)
    _set_color(pole_crv, color, line_width=2.0)
    pole_off, pole_ctrl, _ = _wrap_ctrl(pole_crv, pole_pos, (0, 0, 0), parent=ik_ctrl_grp)
    _lock_hide(pole_ctrl, ("rx", "ry", "rz", "sx", "sy", "sz", "v"))

    # Space switch: Follow = 0 (Global -> Main) | 1 (Follow -> IKLeg, default ON!)
    cmds.addAttr(pole_ctrl, longName="Follow", attributeType="enum", enumName="Global:Follow", defaultValue=1, keyable=True)
    pole_short = _strip_ns(pole_ctrl)
    pole_space_full = cmds.ls(cmds.group(empty=True, name=f"{pole_short}_FollowSpace", parent=pole_off), long=True)[0]
    cmds.setAttr(f"{pole_space_full}.translate", 0.0, 0.0, 0.0)
    cmds.setAttr(f"{pole_space_full}.rotate", 0.0, 0.0, 0.0)
    pole_ctrl = cmds.ls(cmds.parent(pole_ctrl, pole_space_full)[0], long=True)[0]

    pc_pole = cmds.parentConstraint(
        space_ref if (space_ref and cmds.objExists(space_ref)) else main_ctrl, ik_leg_ctrl, pole_space_full,
        name=sanitize_maya_name(f"{prefix}_poleLegFollowPC_{side}"),
        maintainOffset=True,
    )[0]
    cmds.setAttr(f"{pc_pole}.interpType", 2)
    w_pole = cmds.parentConstraint(pc_pole, q=True, weightAliasList=True)
    rev_pole = cmds.createNode("reverse", name=sanitize_maya_name(f"{prefix}_poleLegFollowRev_{side}"))
    cmds.connectAttr(f"{pole_ctrl}.Follow", f"{rev_pole}.inputX", force=True)
    cmds.connectAttr(f"{rev_pole}.outputX", f"{pc_pole}.{w_pole[0]}", force=True)
    cmds.connectAttr(f"{pole_ctrl}.Follow", f"{pc_pole}.{w_pole[1]}", force=True)

    ikh = cmds.ikHandle(
        name=sanitize_maya_name(f"{prefix}_ikLegH_{side}"),
        startJoint=ik_j_hip,
        endEffector=ik_j_ank,
        solver="ikRPsolver",
    )[0]
    cmds.parent(ikh, ankle_drv)
    cmds.setAttr(f"{ikh}.visibility", 0)
    cmds.poleVectorConstraint(pole_ctrl, ikh)

    # Blend FK & IK onto Koikatsu leg joints (including cf_j_foot for zero ankle bulge!)
    fk_hip_drv = _make_drv_socket(fk_hip, j_hip) if side == "R" else fk_hip
    fk_knee_drv = _make_drv_socket(fk_knee, j_knee) if side == "R" else fk_knee
    pairs = [(fk_hip_drv, ik_j_hip, j_hip), (fk_knee_drv, ik_j_knee, j_knee), (fk_ank_drv, ankle_drv, j_ankle)]
    if has_distinct_foot and fk_foot_heel_drv and foot_heel_drv:
        pairs.append((fk_foot_heel_drv, foot_heel_drv, j_foot))
    if fk_toe and j_toes and j_toes != j_ankle:
        fk_toe_drv = _make_drv_socket(fk_toe, j_toes) if side == "R" else fk_toe
        pairs.append((fk_toe_drv, toe_tap_grp, j_toes))

    for fk_src, ik_src, kk_jnt in pairs:
        oc = cmds.orientConstraint(fk_src, ik_src, kk_jnt, maintainOffset=True)[0]
        cmds.setAttr(f"{oc}.interpType", 2)
        kr = cmds.getAttr(f"{kk_jnt}.rotate")[0]
        if any(abs(v) > 1.0 for v in kr):
            cmds.setAttr(f"{oc}.offset", 0.0, 0.0, 0.0, type="double3")
        w_attrs = cmds.orientConstraint(oc, q=True, weightAliasList=True)
        cmds.connectAttr(f"{rev}.outputX", f"{oc}.{w_attrs[0]}", force=True)
        cmds.connectAttr(f"{sw_ctrl}.IKFKBlend", f"{oc}.{w_attrs[1]}", force=True)


def _find_iris_center(side: str, fallback: Tuple[float, float, float], geo_group: Optional[str] = None) -> Tuple[float, float, float]:
    """Locate the actual world center of cf_Ohitomi_L02/R02 iris mesh (for true eyeball sphere pivot!)."""
    if geo_group and cmds.objExists(geo_group):
        hits = cmds.listRelatives(geo_group, allDescendents=True, type="transform", fullPath=True) or []
        side_tag = f"ohitomi_{side.lower()}"
        for h in hits:
            if side_tag in h.split("|")[-1].lower():
                shps = [s for s in (cmds.listRelatives(h, shapes=True, type="mesh", fullPath=True) or []) if not cmds.getAttr(f"{s}.intermediateObject")]
                if shps:
                    bb = cmds.exactWorldBoundingBox(shps[0])
                    return (0.5 * (bb[0] + bb[3]), 0.5 * (bb[1] + bb[4]), 0.5 * (bb[2] + bb[5]))
        return fallback
    for pat in (f"*cf_Ohitomi_{side}*", f"*Ohitomi_{side}*"):
        hits = cmds.ls(pat, type="transform", long=True) or []
        for h in hits:
            shps = [s for s in (cmds.listRelatives(h, shapes=True, type="mesh", fullPath=True) or []) if not cmds.getAttr(f"{s}.intermediateObject")]
            if shps:
                bb = cmds.exactWorldBoundingBox(shps[0])
                return (0.5 * (bb[0] + bb[3]), 0.5 * (bb[1] + bb[4]), 0.5 * (bb[2] + bb[5]))
    return fallback


def _build_eye_aim_rig(prefix: str, bmap: Dict[str, str], ctrl_head: str, main_ctrl: str, geo_group: Optional[str] = None) -> Optional[str]:
    """Build universal dual-mode EyeAim rig (`UV_Game` UV-sliding default + least-squares `Bone_3D` fallback)."""
    from .rig_sizing import find_iris_decal_info, wire_dual_mode_eye_gaze

    j_eye_l = _find_bone(bmap, "cf_J_hitomi_tx_L", "cm_J_hitomi_tx_L", "cf_J_Eye_rz_L", "cm_J_Eye_rz_L")
    j_eye_r = _find_bone(bmap, "cf_J_hitomi_tx_R", "cm_J_hitomi_tx_R", "cf_J_Eye_rz_R", "cm_J_Eye_rz_R")
    if not (j_eye_l and j_eye_r):
        return None

    info_l = find_iris_decal_info("L", geo_group=geo_group, fallback_pos=_wpos(j_eye_l))
    info_r = find_iris_decal_info("R", geo_group=geo_group, fallback_pos=_wpos(j_eye_r))
    cl = info_l["world_center"] if info_l else _find_iris_center("L", _wpos(j_eye_l), geo_group=geo_group)
    cr = info_r["world_center"] if info_r else _find_iris_center("R", _wpos(j_eye_r), geo_group=geo_group)
    ipd = max(3.5, min(11.0, abs(cl[0] - cr[0])))
    piv_l = info_l["sphere_center"] if info_l else (cl[0], cl[1], cl[2] - max(2.2, min(4.2, ipd * 0.50)))
    piv_r = info_r["sphere_center"] if info_r else (cr[0], cr[1], cr[2] - max(2.2, min(4.2, ipd * 0.50)))
    aim_z = max(cl[2], cr[2]) + max(24.0, ipd * 4.2)
    mid = ((cl[0] + cr[0]) * 0.5, (cl[1] + cr[1]) * 0.5, aim_z)

    aim_crv = _make_box(sanitize_maya_name(f"{prefix}_CTRL_EyeAim"), ipd * 2.1, max(3.5, ipd * 0.72), 0.5, COL_CENTER)
    _set_color(aim_crv, COL_CENTER, line_width=1.8)
    # Parent EyeAim_OFF under Main (NOT inside BodyCtrls_GRP) + follow head so Shixian_Kongzhiqi is 100% independent!
    aim_off, aim_ctrl, _ = _wrap_ctrl(aim_crv, mid, (0, 0, 0), parent=main_ctrl)
    _constrain_parent(ctrl_head, aim_off)
    _lock_hide(aim_ctrl, ("rx", "ry", "rz", "sx", "sy", "sz", "v"))

    sub_ctrls: Dict[str, str] = {}
    eye_constraints: Dict[str, str] = {}
    eye_joints = {"L": j_eye_l, "R": j_eye_r}
    for side, j_eye, eye_c, piv_pos, col in (("L", j_eye_l, cl, piv_l, COL_LEFT), ("R", j_eye_r, cr, piv_r, COL_RIGHT)):
        sub_crv = _make_circle(sanitize_maya_name(f"{prefix}_EyeAim_{side}"), 1.8, (0, 0, 1), col)
        _set_color(sub_crv, col, line_width=1.8)
        _, sub_ctrl, _ = _wrap_ctrl(sub_crv, (eye_c[0], eye_c[1], aim_z), (0, 0, 0), parent=aim_ctrl)
        _lock_hide(sub_ctrl, ("rx", "ry", "rz", "sx", "sy", "sz", "v"))
        sub_ctrls[side] = sub_ctrl

        # Fitted eyeball sphere pivot under head -> used in `Bone_3D` fallback mode (weight 0 in `UV_Game`!)
        piv_full = cmds.ls(cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_EyePivot_{side}"), parent=ctrl_head), long=True)[0]
        cmds.xform(piv_full, ws=True, translation=piv_pos)
        cmds.xform(piv_full, ws=True, rotation=(0.0, 0.0, 0.0))

        cmds.aimConstraint(
            sub_ctrl,
            piv_full,
            name=sanitize_maya_name(f"{prefix}_eyeAimC_{side}"),
            aimVector=(0, 0, 1),
            upVector=(0, 1, 0),
            worldUpType="objectrotation",
            worldUpVector=(0, 1, 0),
            worldUpObject=ctrl_head,
            maintainOffset=False,
        )
        pc = cmds.parentConstraint(piv_full, j_eye, name=sanitize_maya_name(f"{prefix}_eyePC_{side}"), maintainOffset=True)[0]
        cmds.setAttr(f"{pc}.interpType", 2)
        eye_constraints[side] = pc

    eye_infos = {}
    if info_l:
        eye_infos["L"] = info_l
    if info_r:
        eye_infos["R"] = info_r
    wire_dual_mode_eye_gaze(
        prefix=prefix,
        aim_ctrl=aim_ctrl,
        sub_ctrls=sub_ctrls,
        head_ref=ctrl_head,
        eye_constraints=eye_constraints,
        eye_joints=eye_joints,
        geo_group=geo_group,
        eye_infos=eye_infos,
    )
    return aim_ctrl


def _ensure_twist_plugins() -> None:
    for pl in ("quatNodes", "matrixNodes"):
        try:
            if not cmds.pluginInfo(pl, q=True, loaded=True):
                cmds.loadPlugin(pl, quiet=True)
        except Exception:
            pass


def _build_canonical_basis(axis_local: Tuple[float, float, float]) -> List[float]:
    """Build a 4x4 orthonormal row-basis matrix whose X-axis (row 0) aligns with axis_local."""
    import maya.api.OpenMaya as om2
    u = om2.MVector(axis_local[0], axis_local[1], axis_local[2])
    if u.length() < 1e-6:
        u = om2.MVector(1.0, 0.0, 0.0)
    u.normalize()
    ref = om2.MVector(0.0, 0.0, 1.0) if abs(u.z) < 0.9 else om2.MVector(0.0, 1.0, 0.0)
    v = (ref ^ u)
    v.normalize()
    w = (u ^ v)
    w.normalize()
    return [
        u.x, u.y, u.z, 0.0,
        v.x, v.y, v.z, 0.0,
        w.x, w.y, w.z, 0.0,
        0.0, 0.0, 0.0, 1.0,
    ]


def _wire_single_limb_swing_twist(
    prefix: str,
    tag: str,
    j_src: str,
    axis_world: Tuple[float, float, float],
    dst_specs: List[Tuple[str, float]],
) -> None:
    """Drive twist joints using gimbal-free quaternion swing-twist extraction & rest-preserving output."""
    import maya.api.OpenMaya as om2
    if not dst_specs:
        return
    m_src_w_inv = om2.MMatrix(cmds.xform(j_src, q=True, ws=True, matrix=True)).inverse()
    u_src_v = om2.MVector(axis_world[0], axis_world[1], axis_world[2]) * m_src_w_inv
    B_src = om2.MMatrix(_build_canonical_basis((u_src_v.x, u_src_v.y, u_src_v.z)))
    B_src_inv = B_src.inverse()

    m_src_bind = om2.MMatrix(cmds.getAttr(f"{j_src}.matrix"))
    m_src_bind[12], m_src_bind[13], m_src_bind[14] = 0.0, 0.0, 0.0
    r_src_bind_inv = m_src_bind.inverse()

    # M_canon_delta = B_src * R_src_cur * R_src_bind_inv * B_src_inv
    mm_ext = cmds.createNode("multMatrix", name=sanitize_maya_name(f"{prefix}_tw_{tag}_extMM"))
    cmds.setAttr(f"{mm_ext}.matrixIn[0]", list(B_src), type="matrix")
    cmds.connectAttr(f"{j_src}.matrix", f"{mm_ext}.matrixIn[1]", force=True)
    cmds.setAttr(f"{mm_ext}.matrixIn[2]", list(r_src_bind_inv * B_src_inv), type="matrix")

    dm_ext = cmds.createNode("decomposeMatrix", name=sanitize_maya_name(f"{prefix}_tw_{tag}_extDM"))
    cmds.connectAttr(f"{mm_ext}.matrixSum", f"{dm_ext}.inputMatrix", force=True)

    qn = cmds.createNode("quatNormalize", name=sanitize_maya_name(f"{prefix}_tw_{tag}_qn"))
    cmds.connectAttr(f"{dm_ext}.outputQuatX", f"{qn}.inputQuatX", force=True)
    cmds.setAttr(f"{qn}.inputQuatY", 0.0)
    cmds.setAttr(f"{qn}.inputQuatZ", 0.0)
    cmds.connectAttr(f"{dm_ext}.outputQuatW", f"{qn}.inputQuatW", force=True)

    qte = cmds.createNode("quatToEuler", name=sanitize_maya_name(f"{prefix}_tw_{tag}_qte"))
    cmds.setAttr(f"{qte}.inputRotateOrder", 0)
    cmds.connectAttr(f"{qn}.outputQuat", f"{qte}.inputQuat", force=True)

    for j_dst, ratio in dst_specs:
        d_short = _strip_ns(j_dst)
        md = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_tw_md_{d_short}"))
        cmds.connectAttr(f"{qte}.outputRotateX", f"{md}.input1X", force=True)
        cmds.setAttr(f"{md}.input2X", float(ratio))

        m_dst_w_inv = om2.MMatrix(cmds.xform(j_dst, q=True, ws=True, matrix=True)).inverse()
        u_dst_v = om2.MVector(axis_world[0], axis_world[1], axis_world[2]) * m_dst_w_inv
        B_dst = om2.MMatrix(_build_canonical_basis((u_dst_v.x, u_dst_v.y, u_dst_v.z)))
        B_dst_inv = B_dst.inverse()
        m_dst_bind = om2.MMatrix(cmds.getAttr(f"{j_dst}.matrix"))
        m_dst_bind[12], m_dst_bind[13], m_dst_bind[14] = 0.0, 0.0, 0.0

        cm = cmds.createNode("composeMatrix", name=sanitize_maya_name(f"{prefix}_tw_cm_{d_short}"))
        cmds.connectAttr(f"{md}.outputX", f"{cm}.inputRotateX", force=True)

        mm_out = cmds.createNode("multMatrix", name=sanitize_maya_name(f"{prefix}_tw_outMM_{d_short}"))
        cmds.setAttr(f"{mm_out}.matrixIn[0]", list(B_dst_inv), type="matrix")
        cmds.connectAttr(f"{cm}.outputMatrix", f"{mm_out}.matrixIn[1]", force=True)
        cmds.setAttr(f"{mm_out}.matrixIn[2]", list(B_dst * m_dst_bind), type="matrix")

        dm_out = cmds.createNode("decomposeMatrix", name=sanitize_maya_name(f"{prefix}_tw_outDM_{d_short}"))
        cmds.setAttr(f"{dm_out}.inputRotateOrder", cmds.getAttr(f"{j_dst}.rotateOrder"))
        cmds.connectAttr(f"{mm_out}.matrixSum", f"{dm_out}.inputMatrix", force=True)
        cmds.connectAttr(f"{dm_out}.outputRotate", f"{j_dst}.rotate", force=True)


def _load_rig_craft_cfg() -> dict:
    """Read calibrated RigCraft v4.8 parameters from skin_priors.json with safe defaults."""
    try:
        from .auto_skin import load_skin_priors
        cfg = load_skin_priors().get("rig_craft_v48", {})
        if isinstance(cfg, dict):
            return cfg
    except Exception:
        pass
    return {}


def _wire_limb_twist_drivers(prefix: str, bmap: Dict[str, str]) -> None:
    """Drive cf_d_arm01/02, cf_d_forearm02, cf_d_thigh01/02 with gimbal-free quaternion swing-twist."""
    _ensure_twist_plugins()
    tw_cfg = _load_rig_craft_cfg().get("twist_ratios", {})
    th_r = list(tw_cfg.get("thigh", (-0.72, -0.36)))
    ar_r = list(tw_cfg.get("arm", (-0.74, -0.37)))
    fa_r = list(tw_cfg.get("forearm", (0.55,)))
    th_r1, th_r2 = (float(th_r[0]), float(th_r[1])) if len(th_r) >= 2 else (-0.72, -0.36)
    ar_r1, ar_r2 = (float(ar_r[0]), float(ar_r[1])) if len(ar_r) >= 2 else (-0.74, -0.37)
    fa_r1 = float(fa_r[0]) if len(fa_r) >= 1 else 0.55

    for side in ("L", "R"):
        # Thigh: counter-twist child bones driven by skin_priors.json
        j_thigh = _find_bone(bmap, f"cf_j_thigh00_{side}", f"cm_j_thigh00_{side}")
        j_leg = _find_bone(bmap, f"cf_j_leg01_{side}", f"cm_j_leg01_{side}")
        if j_thigh and j_leg:
            p0, p1 = _wpos(j_thigh), _wpos(j_leg)
            ax = (p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2])
            dsts = []
            for d_cand, r in (((f"cf_d_thigh01_{side}", f"cm_d_thigh01_{side}"), th_r1), ((f"cf_d_thigh02_{side}", f"cm_d_thigh02_{side}"), th_r2)):
                jd = _find_bone(bmap, *d_cand)
                if jd:
                    dsts.append((jd, r))
            if dsts:
                _wire_single_limb_swing_twist(prefix, f"thigh_{side}", j_thigh, ax, dsts)

        # Upper Arm: counter-twist child bones driven by skin_priors.json
        j_arm = _find_bone(bmap, f"cf_j_arm00_{side}", f"cm_j_arm00_{side}")
        j_fore = _find_bone(bmap, f"cf_j_forearm01_{side}", f"cm_j_forearm01_{side}")
        if j_arm and j_fore:
            p0, p1 = _wpos(j_arm), _wpos(j_fore)
            ax = (p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2])
            dsts = []
            for d_cand, r in (((f"cf_d_arm01_{side}", f"cm_d_arm01_{side}"), ar_r1), ((f"cf_d_arm02_{side}", f"cm_d_arm02_{side}"), ar_r2)):
                jd = _find_bone(bmap, *d_cand)
                if jd:
                    dsts.append((jd, r))
            if dsts:
                _wire_single_limb_swing_twist(prefix, f"arm_{side}", j_arm, ax, dsts)

        # Forearm: follow-twist sibling driven by skin_priors.json
        j_hand = _find_bone(bmap, f"cf_j_hand_{side}", f"cm_j_hand_{side}")
        j_f02 = _find_bone(bmap, f"cf_d_forearm02_{side}", f"cm_d_forearm02_{side}")
        if j_hand and j_f02 and j_fore:
            p0, p1 = _wpos(j_fore), _wpos(j_hand)
            ax = (p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2])
            _wire_single_limb_swing_twist(prefix, f"forearm_{side}", j_hand, ax, [(j_f02, fa_r1)])


def _wire_local_dir_probe(
    prefix: str,
    tag: str,
    j_src: str,
    j_child: Optional[str],
    fallback_local: Tuple[float, float, float] = (1.0, 0.0, 0.0),
) -> Tuple[str, Tuple[float, float, float]]:
    """Probe j_src's limb direction in its parent space (twist-free & rotateOrder-invariant)."""
    import maya.api.OpenMaya as om2
    if j_child and cmds.objExists(j_child):
        m_src_w_inv = om2.MMatrix(cmds.xform(j_src, q=True, ws=True, matrix=True)).inverse()
        p0 = _wpos(j_src)
        p1 = _wpos(j_child)
        u_v = om2.MVector(p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]) * m_src_w_inv
        if u_v.length() > 1e-5:
            u_v.normalize()
        else:
            u_v = om2.MVector(*fallback_local)
    else:
        u_v = om2.MVector(*fallback_local)
    vp = cmds.createNode("vectorProduct", name=sanitize_maya_name(f"{prefix}_{tag}_dirVP"))
    cmds.setAttr(f"{vp}.operation", 3)
    cmds.setAttr(f"{vp}.normalizeOutput", True)
    cmds.setAttr(f"{vp}.input1", u_v.x, u_v.y, u_v.z, type="double3")
    cmds.connectAttr(f"{j_src}.matrix", f"{vp}.matrix", force=True)
    v_rest = cmds.getAttr(f"{vp}.output")[0]
    return vp, (float(v_rest[0]), float(v_rest[1]), float(v_rest[2]))


def _ortho_proj_basis(
    v_down: Tuple[float, float, float],
    ref_vec: Tuple[float, float, float],
) -> Tuple[float, float, float]:
    """Return unit vector of ref_vec orthogonalized against v_down."""
    import maya.api.OpenMaya as om2
    d = om2.MVector(*v_down)
    if d.length() > 1e-6:
        d.normalize()
    r = om2.MVector(*ref_vec)
    p = r - d * (r * d)
    if p.length() < 1e-6:
        return (ref_vec[0], ref_vec[1], ref_vec[2])
    p.normalize()
    return (float(p.x), float(p.y), float(p.z))


def _parent_ref_vec(j_src: str, world_vec: Tuple[float, float, float]) -> Tuple[float, float, float]:
    """Transform a world-space reference axis into j_src's parent local space (compatible with tilted Mod clavicles/hips)."""
    import maya.api.OpenMaya as om2
    v = om2.MVector(*world_vec)
    pars = cmds.listRelatives(j_src, parent=True, fullPath=True) or []
    if pars and cmds.objExists(pars[0]):
        try:
            m_par_inv = om2.MMatrix(cmds.xform(pars[0], q=True, ws=True, matrix=True)).inverse()
            v = v * m_par_inv
        except Exception:
            pass
    if v.length() > 1e-6:
        v.normalize()
    else:
        v = om2.MVector(*world_vec)
    return (float(v.x), float(v.y), float(v.z))


def _wire_dot_proj(prefix: str, tag: str, vp_dir: str, basis_vec: Tuple[float, float, float]) -> str:
    """Create a vectorProduct dot-product node projecting vp_dir.output onto basis_vec."""
    dp = cmds.createNode("vectorProduct", name=sanitize_maya_name(f"{prefix}_{tag}_dot"))
    cmds.setAttr(f"{dp}.operation", 1)
    cmds.setAttr(f"{dp}.normalizeOutput", False)
    cmds.connectAttr(f"{vp_dir}.output", f"{dp}.input1", force=True)
    cmds.setAttr(f"{dp}.input2", basis_vec[0], basis_vec[1], basis_vec[2], type="double3")
    return dp


def wire_pose_corrective_drivers(prefix: str, bmap: Dict[str, str], main_ctrl: Optional[str]) -> None:
    """Wire RigCraft v4.8 twist-free, rotateOrder-invariant corrective drivers:
    - AutoShoulderCorrective (cf_d_shoulder02)
    - AutoButtCorrective (cf_d_siri01)
    - AutoKneeElbowCorrective (cf_d_kneeF, cf_s_kneeB, cf_s_elbo, cf_s_elboback)
    """
    import math
    import maya.api.OpenMaya as om2
    if not bmap or not main_ctrl or not cmds.objExists(main_ctrl):
        return
    _ensure_twist_plugins()
    dz_cfg = _load_rig_craft_cfg().get("deadzone_deg", {})
    shd_dz = float(dz_cfg.get("shoulder", 9.0))
    hip_dz = float(dz_cfg.get("hip", 8.0))
    knee_dz = float(dz_cfg.get("knee", 10.0))
    elb_dz = float(dz_cfg.get("elbow", 10.0))
    hip_sin_dz = math.sin(math.radians(max(0.0, min(40.0, hip_dz))))
    shd_sin_dz = math.sin(math.radians(max(0.0, min(40.0, shd_dz))))

    if not cmds.attributeQuery("AutoShoulderCorrective", node=main_ctrl, exists=True):
        cmds.addAttr(main_ctrl, longName="AutoShoulderCorrective", niceName="抬臂肩腋矫正", attributeType="double", min=0.0, max=1.0, defaultValue=1.0, keyable=True)
    if not cmds.attributeQuery("AutoButtCorrective", node=main_ctrl, exists=True):
        cmds.addAttr(main_ctrl, longName="AutoButtCorrective", niceName="抬腿臀部矫正", attributeType="double", min=0.0, max=1.0, defaultValue=1.0, keyable=True)
    if not cmds.attributeQuery("AutoKneeElbowCorrective", node=main_ctrl, exists=True):
        cmds.addAttr(main_ctrl, longName="AutoKneeElbowCorrective", niceName="膝肘辅助骨矫正", attributeType="double", min=0.0, max=1.0, defaultValue=1.0, keyable=True)

    for side, sign_x in (("L", 1.0), ("R", -1.0)):
        # 0. Shoulder / Deltoid / Axilla corrective on cf_d_shoulder02_{side}
        j_arm = _find_bone(bmap, f"cf_j_arm00_{side}", f"cm_j_arm00_{side}")
        j_fore = _find_bone(bmap, f"cf_j_forearm01_{side}", f"cm_j_forearm01_{side}")
        j_shd02 = _find_bone(bmap, f"cf_d_shoulder02_{side}", f"cm_d_shoulder02_{side}")
        if j_arm and j_shd02 and not cmds.listConnections(f"{j_shd02}.rotate", s=True, d=False):
            try:
                vp_arm, v_rest_arm = _wire_local_dir_probe(prefix, f"shdArm_{side}", j_arm, j_fore, (sign_x, 0.0, 0.0))
                shd_up_par = _parent_ref_vec(j_arm, (0.0, 1.0, 0.0))
                shd_fwd_par = _parent_ref_vec(j_arm, (0.0, 0.0, 1.0))
                dp_shd_up = _wire_dot_proj(prefix, f"shdUp_{side}", vp_arm, shd_up_par)
                dp_shd_fwd = _wire_dot_proj(prefix, f"shdFwd_{side}", vp_arm, shd_fwd_par)

                ab_shd = cmds.createNode("angleBetween", name=sanitize_maya_name(f"{prefix}_shdSwAB_{side}"))
                cmds.setAttr(f"{ab_shd}.vector1", *v_rest_arm, type="double3")
                cmds.connectAttr(f"{vp_arm}.output", f"{ab_shd}.vector2", force=True)

                etq_shd = cmds.createNode("eulerToQuat", name=sanitize_maya_name(f"{prefix}_shdSwETQ_{side}"))
                cmds.connectAttr(f"{ab_shd}.euler", f"{etq_shd}.inputRotate", force=True)

                # Shoulder deadzone gate (skin_priors.json deadzone_deg.shoulder, default 9 deg)
                sr_shd_dz = cmds.createNode("setRange", name=sanitize_maya_name(f"{prefix}_shdSwDZ_{side}"))
                cmds.setAttr(f"{sr_shd_dz}.oldMinX", shd_dz)
                cmds.setAttr(f"{sr_shd_dz}.oldMaxX", max(shd_dz + 15.0, 28.0))
                cmds.setAttr(f"{sr_shd_dz}.minX", 0.0)
                cmds.setAttr(f"{sr_shd_dz}.maxX", 1.0)
                cmds.connectAttr(f"{ab_shd}.angle", f"{sr_shd_dz}.valueX", force=True)

                md_sw_dz = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_shdSwDZGate_{side}"))
                cmds.connectAttr(f"{sr_shd_dz}.outValueX", f"{md_sw_dz}.input1X", force=True)
                cmds.connectAttr(f"{main_ctrl}.AutoShoulderCorrective", f"{md_sw_dz}.input2X", force=True)

                md_sw = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_shdSwGate_{side}"))
                cmds.setAttr(f"{md_sw}.input1X", 0.28)
                cmds.connectAttr(f"{md_sw_dz}.outputX", f"{md_sw}.input2X", force=True)

                qs_shd = cmds.createNode("quatSlerp", name=sanitize_maya_name(f"{prefix}_shdSwQS_{side}"))
                cmds.setAttr(f"{qs_shd}.angleInterpolation", 0)
                cmds.setAttr(f"{qs_shd}.input1Quat", 0.0, 0.0, 0.0, 1.0, type="double4")
                cmds.connectAttr(f"{etq_shd}.outputQuat", f"{qs_shd}.input2Quat", force=True)
                cmds.connectAttr(f"{md_sw}.outputX", f"{qs_shd}.inputT", force=True)

                qte_shd = cmds.createNode("quatToEuler", name=sanitize_maya_name(f"{prefix}_shdSwQTE_{side}"))
                cmds.connectAttr(f"{qs_shd}.outputQuat", f"{qte_shd}.inputQuat", force=True)

                cm_shd = cmds.createNode("composeMatrix", name=sanitize_maya_name(f"{prefix}_shdSwCM_{side}"))
                cmds.connectAttr(f"{qte_shd}.outputRotate", f"{cm_shd}.inputRotate", force=True)

                m_bind_shd = om2.MMatrix(cmds.getAttr(f"{j_shd02}.matrix"))
                m_bind_shd[12], m_bind_shd[13], m_bind_shd[14] = 0.0, 0.0, 0.0
                mm_shd = cmds.createNode("multMatrix", name=sanitize_maya_name(f"{prefix}_shdSwMM_{side}"))
                cmds.setAttr(f"{mm_shd}.matrixIn[0]", list(m_bind_shd), type="matrix")
                cmds.connectAttr(f"{cm_shd}.outputMatrix", f"{mm_shd}.matrixIn[1]", force=True)

                dm_shd = cmds.createNode("decomposeMatrix", name=sanitize_maya_name(f"{prefix}_shdSwDM_{side}"))
                cmds.setAttr(f"{dm_shd}.inputRotateOrder", cmds.getAttr(f"{j_shd02}.rotateOrder"))
                cmds.connectAttr(f"{mm_shd}.matrixSum", f"{dm_shd}.inputMatrix", force=True)
                cmds.connectAttr(f"{dm_shd}.outputRotate", f"{j_shd02}.rotate", force=True)

                # Directional deltoid/axilla volume cushion using parent-local projections + deadzones
                if not cmds.listConnections(f"{j_shd02}.translate", s=True, d=False):
                    rest_t_shd = cmds.getAttr(f"{j_shd02}.translate")[0]
                    sr_shd = cmds.createNode("setRange", name=sanitize_maya_name(f"{prefix}_shdVolSR_{side}"))
                    # X: elevation (parent-local up dot in [sin(dz)..0.98] -> [0..1])
                    cmds.setAttr(f"{sr_shd}.oldMinX", max(0.05, shd_sin_dz))
                    cmds.setAttr(f"{sr_shd}.oldMaxX", 0.98)
                    cmds.setAttr(f"{sr_shd}.minX", 0.0)
                    cmds.setAttr(f"{sr_shd}.maxX", 1.0)
                    cmds.connectAttr(f"{dp_shd_up}.outputX", f"{sr_shd}.valueX", force=True)
                    # Y: cross-chest adduction (parent-local fwd dot in [sin(dz)+0.02..0.95] -> [0..1])
                    cmds.setAttr(f"{sr_shd}.oldMinY", max(0.08, shd_sin_dz + 0.02))
                    cmds.setAttr(f"{sr_shd}.oldMaxY", 0.95)
                    cmds.setAttr(f"{sr_shd}.minY", 0.0)
                    cmds.setAttr(f"{sr_shd}.maxY", 1.0)
                    cmds.connectAttr(f"{dp_shd_fwd}.outputX", f"{sr_shd}.valueY", force=True)
                    # Z: arm-down (parent-local up dot in [-0.95..-0.22] -> [1..0])
                    cmds.setAttr(f"{sr_shd}.oldMinZ", -0.95)
                    cmds.setAttr(f"{sr_shd}.oldMaxZ", -0.22)
                    cmds.setAttr(f"{sr_shd}.minZ", 1.0)
                    cmds.setAttr(f"{sr_shd}.maxZ", 0.0)
                    cmds.connectAttr(f"{dp_shd_up}.outputX", f"{sr_shd}.valueZ", force=True)

                    md_st = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_shdVolMD_{side}"))
                    cmds.connectAttr(f"{sr_shd}.outValueX", f"{md_st}.input1X", force=True)
                    cmds.setAttr(f"{md_st}.input2X", -0.08 * sign_x)
                    cmds.connectAttr(f"{sr_shd}.outValueZ", f"{md_st}.input1Y", force=True)
                    cmds.setAttr(f"{md_st}.input2Y", -0.15)
                    cmds.connectAttr(f"{sr_shd}.outValueY", f"{md_st}.input1Z", force=True)
                    cmds.setAttr(f"{md_st}.input2Z", 0.08)

                    md_ey = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_shdElevY_{side}"))
                    cmds.connectAttr(f"{sr_shd}.outValueX", f"{md_ey}.input1X", force=True)
                    cmds.setAttr(f"{md_ey}.input2X", 0.18)

                    pma_sy = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_shdSumY_{side}"))
                    cmds.connectAttr(f"{md_ey}.outputX", f"{pma_sy}.input1D[0]", force=True)
                    cmds.connectAttr(f"{md_st}.outputY", f"{pma_sy}.input1D[1]", force=True)

                    md_stg = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_shdVolGate_{side}"))
                    cmds.connectAttr(f"{md_st}.outputX", f"{md_stg}.input1X", force=True)
                    cmds.connectAttr(f"{pma_sy}.output1D", f"{md_stg}.input1Y", force=True)
                    cmds.connectAttr(f"{md_st}.outputZ", f"{md_stg}.input1Z", force=True)
                    cmds.connectAttr(f"{main_ctrl}.AutoShoulderCorrective", f"{md_stg}.input2X", force=True)
                    cmds.connectAttr(f"{main_ctrl}.AutoShoulderCorrective", f"{md_stg}.input2Y", force=True)
                    cmds.connectAttr(f"{main_ctrl}.AutoShoulderCorrective", f"{md_stg}.input2Z", force=True)

                    pma_st = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_shdTSum_{side}"))
                    cmds.setAttr(f"{pma_st}.input3D[0]", rest_t_shd[0], rest_t_shd[1], rest_t_shd[2], type="double3")
                    cmds.connectAttr(f"{md_stg}.output", f"{pma_st}.input3D[1]", force=True)
                    cmds.connectAttr(f"{pma_st}.output3D", f"{j_shd02}.translate", force=True)
            except Exception:
                pass

        # 1. Buttock auto-lift / follow on cf_d_siri01_{side} (twist-free parent-local vector projection)
        j_thigh = _find_bone(bmap, f"cf_j_thigh00_{side}", f"cm_j_thigh00_{side}")
        j_leg_for_hip = _find_bone(bmap, f"cf_j_leg01_{side}", f"cm_j_leg01_{side}")
        j_siri_drv = _find_bone(bmap, f"cf_d_siri01_{side}", f"cm_d_siri01_{side}", f"cf_d_siri_{side}", f"cm_d_siri_{side}")
        if j_thigh and j_siri_drv and not cmds.listConnections(f"{j_siri_drv}.rotateX", s=True, d=False):
            try:
                rest_r = cmds.getAttr(f"{j_siri_drv}.rotate")[0]
                rest_t = cmds.getAttr(f"{j_siri_drv}.translate")[0]
                vp_th, v_down = _wire_local_dir_probe(prefix, f"hipThigh_{side}", j_thigh, j_leg_for_hip, (0.0, -1.0, 0.0))
                e_fwd = _ortho_proj_basis(v_down, _parent_ref_vec(j_thigh, (0.0, 0.0, 1.0)))
                e_out = _ortho_proj_basis(v_down, _parent_ref_vec(j_thigh, (sign_x, 0.0, 0.0)))
                dp_down = _wire_dot_proj(prefix, f"hipDown_{side}", vp_th, v_down)
                dp_fwd = _wire_dot_proj(prefix, f"hipFwd_{side}", vp_th, e_fwd)
                dp_out = _wire_dot_proj(prefix, f"hipOut_{side}", vp_th, e_out)

                # Monotonic lift past 90 deg: clamp(s_fwd, 0, 1) + above_h * (s_fwd >= -0.10)
                clp_fwd = cmds.createNode("clamp", name=sanitize_maya_name(f"{prefix}_hipFwdClp_{side}"))
                cmds.setAttr(f"{clp_fwd}.minR", 0.0)
                cmds.setAttr(f"{clp_fwd}.maxR", 1.0)
                cmds.connectAttr(f"{dp_fwd}.outputX", f"{clp_fwd}.inputR", force=True)

                sr_above = cmds.createNode("setRange", name=sanitize_maya_name(f"{prefix}_hipAbvSR_{side}"))
                cmds.setAttr(f"{sr_above}.oldMinX", -1.0)
                cmds.setAttr(f"{sr_above}.oldMaxX", 0.0)
                cmds.setAttr(f"{sr_above}.minX", 0.85)
                cmds.setAttr(f"{sr_above}.maxX", 0.0)
                cmds.connectAttr(f"{dp_down}.outputX", f"{sr_above}.valueX", force=True)

                cnd_fwd = cmds.createNode("condition", name=sanitize_maya_name(f"{prefix}_hipFwdCnd_{side}"))
                cmds.setAttr(f"{cnd_fwd}.operation", 3)  # >=
                cmds.setAttr(f"{cnd_fwd}.secondTerm", -0.10)
                cmds.setAttr(f"{cnd_fwd}.colorIfTrueR", 1.0)
                cmds.setAttr(f"{cnd_fwd}.colorIfFalseR", 0.0)
                cmds.connectAttr(f"{dp_fwd}.outputX", f"{cnd_fwd}.firstTerm", force=True)

                md_abv = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_hipAbvMD_{side}"))
                cmds.connectAttr(f"{sr_above}.outValueX", f"{md_abv}.input1X", force=True)
                cmds.connectAttr(f"{cnd_fwd}.outColorR", f"{md_abv}.input2X", force=True)

                pma_lraw = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_hipLiftRaw_{side}"))
                cmds.connectAttr(f"{clp_fwd}.outputR", f"{pma_lraw}.input1D[0]", force=True)
                cmds.connectAttr(f"{md_abv}.outputX", f"{pma_lraw}.input1D[1]", force=True)

                sr_hip = cmds.createNode("setRange", name=sanitize_maya_name(f"{prefix}_hipSR_{side}"))
                # X: lift_n (deadzone from skin_priors.json)
                cmds.setAttr(f"{sr_hip}.oldMinX", hip_sin_dz)
                cmds.setAttr(f"{sr_hip}.oldMaxX", 1.55)
                cmds.setAttr(f"{sr_hip}.minX", 0.0)
                cmds.setAttr(f"{sr_hip}.maxX", 1.0)
                cmds.connectAttr(f"{pma_lraw}.output1D", f"{sr_hip}.valueX", force=True)
                # Y: kick_n
                cmds.setAttr(f"{sr_hip}.oldMinY", -0.85)
                cmds.setAttr(f"{sr_hip}.oldMaxY", -hip_sin_dz)
                cmds.setAttr(f"{sr_hip}.minY", 1.0)
                cmds.setAttr(f"{sr_hip}.maxY", 0.0)
                cmds.connectAttr(f"{dp_fwd}.outputX", f"{sr_hip}.valueY", force=True)
                # Z: out_n
                cmds.setAttr(f"{sr_hip}.oldMinZ", hip_sin_dz)
                cmds.setAttr(f"{sr_hip}.oldMaxZ", 0.95)
                cmds.setAttr(f"{sr_hip}.minZ", 0.0)
                cmds.setAttr(f"{sr_hip}.maxZ", 1.0)
                cmds.connectAttr(f"{dp_out}.outputX", f"{sr_hip}.valueZ", force=True)

                md_rx1 = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_buttRx1_{side}"))
                cmds.connectAttr(f"{sr_hip}.outValueX", f"{md_rx1}.input1X", force=True)
                cmds.setAttr(f"{md_rx1}.input2X", -27.0)
                cmds.connectAttr(f"{sr_hip}.outValueY", f"{md_rx1}.input1Y", force=True)
                cmds.setAttr(f"{md_rx1}.input2Y", 7.0)
                cmds.connectAttr(f"{sr_hip}.outValueZ", f"{md_rx1}.input1Z", force=True)
                cmds.setAttr(f"{md_rx1}.input2Z", 14.0 * sign_x)

                pma_rx = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_buttRxSum_{side}"))
                cmds.connectAttr(f"{md_rx1}.outputX", f"{pma_rx}.input1D[0]", force=True)
                cmds.connectAttr(f"{md_rx1}.outputY", f"{pma_rx}.input1D[1]", force=True)

                md_gate = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_buttRGate_{side}"))
                cmds.connectAttr(f"{pma_rx}.output1D", f"{md_gate}.input1X", force=True)
                cmds.connectAttr(f"{md_rx1}.outputZ", f"{md_gate}.input1Z", force=True)
                cmds.connectAttr(f"{main_ctrl}.AutoButtCorrective", f"{md_gate}.input2X", force=True)
                cmds.connectAttr(f"{main_ctrl}.AutoButtCorrective", f"{md_gate}.input2Z", force=True)

                pma_r = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_buttR_{side}"))
                cmds.setAttr(f"{pma_r}.input3D[0]", rest_r[0], rest_r[1], rest_r[2], type="double3")
                cmds.connectAttr(f"{md_gate}.outputX", f"{pma_r}.input3D[1].input3Dx", force=True)
                cmds.connectAttr(f"{md_gate}.outputZ", f"{pma_r}.input3D[1].input3Dz", force=True)
                cmds.connectAttr(f"{pma_r}.output3D", f"{j_siri_drv}.rotate", force=True)

                md_t = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_buttT_{side}"))
                cmds.connectAttr(f"{sr_hip}.outValueZ", f"{md_t}.input1X", force=True)
                cmds.connectAttr(f"{sr_hip}.outValueX", f"{md_t}.input1Y", force=True)
                cmds.connectAttr(f"{sr_hip}.outValueX", f"{md_t}.input1Z", force=True)
                cmds.setAttr(f"{md_t}.input2X", 0.0)
                cmds.setAttr(f"{md_t}.input2Y", -0.45)
                cmds.setAttr(f"{md_t}.input2Z", 1.10)

                md_tg = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_buttTGate_{side}"))
                cmds.connectAttr(f"{md_t}.output", f"{md_tg}.input1", force=True)
                cmds.connectAttr(f"{main_ctrl}.AutoButtCorrective", f"{md_tg}.input2X", force=True)
                cmds.connectAttr(f"{main_ctrl}.AutoButtCorrective", f"{md_tg}.input2Y", force=True)
                cmds.connectAttr(f"{main_ctrl}.AutoButtCorrective", f"{md_tg}.input2Z", force=True)

                pma_t = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_buttTSum_{side}"))
                cmds.setAttr(f"{pma_t}.input3D[0]", rest_t[0], rest_t[1], rest_t[2], type="double3")
                cmds.connectAttr(f"{md_tg}.output", f"{pma_t}.input3D[1]", force=True)
                cmds.connectAttr(f"{pma_t}.output3D", f"{j_siri_drv}.translate", force=True)
            except Exception:
                pass

        # 2. Knee helper bones (cf_d_kneeF, cf_s_kneeB) — twist-free bend angle + 10 deg deadzone
        j_knee = _find_bone(bmap, f"cf_j_leg01_{side}", f"cm_j_leg01_{side}")
        j_ankle = _find_bone(bmap, f"cf_j_leg03_{side}", f"cm_j_leg03_{side}")
        j_kf = _find_bone(bmap, f"cf_d_kneeF_{side}", f"cm_d_kneeF_{side}")
        j_kb = _find_bone(bmap, f"cf_s_kneeB_{side}", f"cm_s_kneeB_{side}")
        if j_knee and (j_kf or j_kb):
            try:
                vp_kn, v_k_rest = _wire_local_dir_probe(prefix, f"knee_{side}", j_knee, j_ankle, (0.0, -1.0, 0.0))
                ab_kn = cmds.createNode("angleBetween", name=sanitize_maya_name(f"{prefix}_kneeAB_{side}"))
                cmds.setAttr(f"{ab_kn}.vector1", *v_k_rest, type="double3")
                cmds.connectAttr(f"{vp_kn}.output", f"{ab_kn}.vector2", force=True)

                e_kback = _ortho_proj_basis(v_k_rest, _parent_ref_vec(j_knee, (0.0, 0.0, -1.0)))
                dp_kb = _wire_dot_proj(prefix, f"kneeBack_{side}", vp_kn, e_kback)
                cnd_kb = cmds.createNode("condition", name=sanitize_maya_name(f"{prefix}_kneeBackCnd_{side}"))
                cmds.setAttr(f"{cnd_kb}.operation", 2)  # >
                cmds.setAttr(f"{cnd_kb}.secondTerm", 0.0)
                cmds.setAttr(f"{cnd_kb}.colorIfTrueR", 1.0)
                cmds.setAttr(f"{cnd_kb}.colorIfFalseR", 0.0)
                cmds.connectAttr(f"{dp_kb}.outputX", f"{cnd_kb}.firstTerm", force=True)

                md_kang = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_kneeAngGate_{side}"))
                cmds.connectAttr(f"{ab_kn}.angle", f"{md_kang}.input1X", force=True)
                cmds.connectAttr(f"{cnd_kb}.outColorR", f"{md_kang}.input2X", force=True)

                sr_kn = cmds.createNode("setRange", name=sanitize_maya_name(f"{prefix}_kneeSR_{side}"))
                cmds.setAttr(f"{sr_kn}.oldMinX", knee_dz)
                cmds.setAttr(f"{sr_kn}.oldMaxX", 145.0)
                cmds.setAttr(f"{sr_kn}.minX", 0.0)
                cmds.setAttr(f"{sr_kn}.maxX", 1.0)
                cmds.connectAttr(f"{md_kang}.outputX", f"{sr_kn}.valueX", force=True)

                md_kg = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_kneeBendGate_{side}"))
                cmds.connectAttr(f"{sr_kn}.outValueX", f"{md_kg}.input1X", force=True)
                cmds.connectAttr(f"{main_ctrl}.AutoKneeElbowCorrective", f"{md_kg}.input2X", force=True)

                if j_kf and not cmds.listConnections(f"{j_kf}.rotateX", s=True, d=False):
                    rkf = cmds.getAttr(f"{j_kf}.rotate")[0]
                    tkf = cmds.getAttr(f"{j_kf}.translate")[0]
                    md_f = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_kneeF_md_{side}"))
                    cmds.connectAttr(f"{md_kg}.outputX", f"{md_f}.input1X", force=True)
                    cmds.connectAttr(f"{md_kg}.outputX", f"{md_f}.input1Y", force=True)
                    cmds.connectAttr(f"{md_kg}.outputX", f"{md_f}.input1Z", force=True)
                    cmds.setAttr(f"{md_f}.input2X", -58.0)
                    cmds.setAttr(f"{md_f}.input2Y", 0.55)
                    cmds.setAttr(f"{md_f}.input2Z", 0.35)

                    pma_kr = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_kneeFR_{side}"))
                    cmds.setAttr(f"{pma_kr}.input1D[0]", rkf[0])
                    cmds.connectAttr(f"{md_f}.outputX", f"{pma_kr}.input1D[1]", force=True)
                    cmds.connectAttr(f"{pma_kr}.output1D", f"{j_kf}.rotateX", force=True)

                    pma_kt = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_kneeFT_{side}"))
                    cmds.setAttr(f"{pma_kt}.input3D[0]", tkf[0], tkf[1], tkf[2], type="double3")
                    cmds.connectAttr(f"{md_f}.outputY", f"{pma_kt}.input3D[1].input3Dy", force=True)
                    cmds.connectAttr(f"{md_f}.outputZ", f"{pma_kt}.input3D[1].input3Dz", force=True)
                    cmds.connectAttr(f"{pma_kt}.output3D", f"{j_kf}.translate", force=True)

                if j_kb and not cmds.listConnections(f"{j_kb}.translateZ", s=True, d=False):
                    tkb = cmds.getAttr(f"{j_kb}.translate")[0]
                    md_b = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_kneeB_md_{side}"))
                    cmds.connectAttr(f"{md_kg}.outputX", f"{md_b}.input1X", force=True)
                    cmds.connectAttr(f"{md_kg}.outputX", f"{md_b}.input1Y", force=True)
                    cmds.connectAttr(f"{md_kg}.outputX", f"{md_b}.input1Z", force=True)
                    cmds.setAttr(f"{md_b}.input2X", -24.0)
                    cmds.setAttr(f"{md_b}.input2Y", -0.20)
                    cmds.setAttr(f"{md_b}.input2Z", -0.15)
                    if not cmds.listConnections(f"{j_kb}.rotateX", s=True, d=False):
                        rkb = cmds.getAttr(f"{j_kb}.rotate")[0]
                        pma_kbr = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_kneeBR_{side}"))
                        cmds.setAttr(f"{pma_kbr}.input1D[0]", rkb[0])
                        cmds.connectAttr(f"{md_b}.outputX", f"{pma_kbr}.input1D[1]", force=True)
                        cmds.connectAttr(f"{pma_kbr}.output1D", f"{j_kb}.rotateX", force=True)
                    pma_kbt = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_kneeBT_{side}"))
                    cmds.setAttr(f"{pma_kbt}.input3D[0]", tkb[0], tkb[1], tkb[2], type="double3")
                    cmds.connectAttr(f"{md_b}.outputY", f"{pma_kbt}.input3D[1].input3Dy", force=True)
                    cmds.connectAttr(f"{md_b}.outputZ", f"{pma_kbt}.input3D[1].input3Dz", force=True)
                    cmds.connectAttr(f"{pma_kbt}.output3D", f"{j_kb}.translate", force=True)
            except Exception:
                pass

        # 3. Elbow helper bones (cf_s_elbo outer tip + cf_s_elboback inner crease)
        j_fore_e = _find_bone(bmap, f"cf_j_forearm01_{side}", f"cm_j_forearm01_{side}")
        j_hand_e = _find_bone(bmap, f"cf_j_hand_{side}", f"cm_j_hand_{side}")
        j_el = _find_bone(bmap, f"cf_s_elbo_{side}", f"cm_s_elbo_{side}")
        j_elb = _find_bone(bmap, f"cf_s_elboback_{side}", f"cm_s_elboback_{side}")
        if j_fore_e and (j_el or j_elb):
            try:
                vp_el, v_e_rest = _wire_local_dir_probe(prefix, f"elb_{side}", j_fore_e, j_hand_e, (sign_x, 0.0, 0.0))
                ab_el = cmds.createNode("angleBetween", name=sanitize_maya_name(f"{prefix}_elbAB_{side}"))
                cmds.setAttr(f"{ab_el}.vector1", *v_e_rest, type="double3")
                cmds.connectAttr(f"{vp_el}.output", f"{ab_el}.vector2", force=True)

                e_efwd = _ortho_proj_basis(v_e_rest, _parent_ref_vec(j_fore_e, (0.0, 0.0, 1.0)))
                dp_ef = _wire_dot_proj(prefix, f"elbFwd_{side}", vp_el, e_efwd)
                cnd_ef = cmds.createNode("condition", name=sanitize_maya_name(f"{prefix}_elbFwdCnd_{side}"))
                cmds.setAttr(f"{cnd_ef}.operation", 2)  # >
                cmds.setAttr(f"{cnd_ef}.secondTerm", 0.0)
                cmds.setAttr(f"{cnd_ef}.colorIfTrueR", 1.0)
                cmds.setAttr(f"{cnd_ef}.colorIfFalseR", 0.0)
                cmds.connectAttr(f"{dp_ef}.outputX", f"{cnd_ef}.firstTerm", force=True)

                md_eang = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_elbAngGate_{side}"))
                cmds.connectAttr(f"{ab_el}.angle", f"{md_eang}.input1X", force=True)
                cmds.connectAttr(f"{cnd_ef}.outColorR", f"{md_eang}.input2X", force=True)

                sr_el = cmds.createNode("setRange", name=sanitize_maya_name(f"{prefix}_elbSR_{side}"))
                cmds.setAttr(f"{sr_el}.oldMinX", elb_dz)
                cmds.setAttr(f"{sr_el}.oldMaxX", 145.0)
                cmds.setAttr(f"{sr_el}.minX", 0.0)
                cmds.setAttr(f"{sr_el}.maxX", 1.0)
                cmds.connectAttr(f"{md_eang}.outputX", f"{sr_el}.valueX", force=True)

                md_eg = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_elbGate_{side}"))
                cmds.connectAttr(f"{sr_el}.outValueX", f"{md_eg}.input1X", force=True)
                cmds.connectAttr(f"{main_ctrl}.AutoKneeElbowCorrective", f"{md_eg}.input2X", force=True)

                if j_el and not cmds.listConnections(f"{j_el}.rotateY", s=True, d=False):
                    rel = cmds.getAttr(f"{j_el}.rotate")[0]
                    tel = cmds.getAttr(f"{j_el}.translate")[0]
                    md_er = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_elbR_md_{side}"))
                    cmds.connectAttr(f"{md_eg}.outputX", f"{md_er}.input1Y", force=True)
                    cmds.connectAttr(f"{md_eg}.outputX", f"{md_er}.input1Z", force=True)
                    cmds.setAttr(f"{md_er}.input2Y", 62.0 * sign_x)
                    cmds.setAttr(f"{md_er}.input2Z", -0.35)
                    pma_er = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_elbR_{side}"))
                    cmds.setAttr(f"{pma_er}.input1D[0]", rel[1])
                    cmds.connectAttr(f"{md_er}.outputY", f"{pma_er}.input1D[1]", force=True)
                    cmds.connectAttr(f"{pma_er}.output1D", f"{j_el}.rotateY", force=True)
                    if not cmds.listConnections(f"{j_el}.translateZ", s=True, d=False):
                        pma_et = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_elbT_{side}"))
                        cmds.setAttr(f"{pma_et}.input1D[0]", tel[2])
                        cmds.connectAttr(f"{md_er}.outputZ", f"{pma_et}.input1D[1]", force=True)
                        cmds.connectAttr(f"{pma_et}.output1D", f"{j_el}.translateZ", force=True)

                if j_elb and not cmds.listConnections(f"{j_elb}.rotateY", s=True, d=False):
                    relb = cmds.getAttr(f"{j_elb}.rotate")[0]
                    telb = cmds.getAttr(f"{j_elb}.translate")[0]
                    md_eb = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_elbBack_md_{side}"))
                    cmds.connectAttr(f"{md_eg}.outputX", f"{md_eb}.input1Y", force=True)
                    cmds.connectAttr(f"{md_eg}.outputX", f"{md_eb}.input1Z", force=True)
                    cmds.setAttr(f"{md_eb}.input2Y", 55.0 * sign_x)
                    cmds.setAttr(f"{md_eb}.input2Z", -0.25)
                    pma_ebr = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_elbBackR_{side}"))
                    cmds.setAttr(f"{pma_ebr}.input1D[0]", relb[1])
                    cmds.connectAttr(f"{md_eb}.outputY", f"{pma_ebr}.input1D[1]", force=True)
                    cmds.connectAttr(f"{pma_ebr}.output1D", f"{j_elb}.rotateY", force=True)
                    if not cmds.listConnections(f"{j_elb}.translateZ", s=True, d=False):
                        pma_ebt = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_elbBackT_{side}"))
                        cmds.setAttr(f"{pma_ebt}.input1D[0]", telb[2])
                        cmds.connectAttr(f"{md_eb}.outputZ", f"{pma_ebt}.input1D[1]", force=True)
                        cmds.connectAttr(f"{pma_ebt}.output1D", f"{j_elb}.translateZ", force=True)
            except Exception:
                pass

    print(f"[KK_Maya] RigCraft v4.8 corrective drivers wired on {main_ctrl}")


def _add_external_targets(prefix: str, rig_grp: Optional[str] = None, main_space_ref: Optional[str] = None) -> None:
    """Wrap IKArm/IKLeg/PoleArm/PoleLeg in ExternalTarget groups + 6-way Space switch."""
    rg_short = sanitize_maya_name(f"{prefix}_ADVStyle_Rig_GRP")
    if not rig_grp or not cmds.objExists(rig_grp):
        rg_hits = cmds.ls(rg_short, f"*:{rg_short}", type="transform", long=True) or []
        rig_grp = rg_hits[0] if rg_hits else None

    ctrl_map: Dict[str, str] = {}
    if rig_grp and cmds.objExists(rig_grp):
        for n in cmds.listRelatives(rig_grp, allDescendents=True, type="transform", fullPath=True) or []:
            ctrl_map.setdefault(_strip_ns(n), n)

    main_c = (
        main_space_ref
        if (main_space_ref and cmds.objExists(main_space_ref))
        else (
            ctrl_map.get(sanitize_maya_name(f"{prefix}_Main_Inner"))
            or ctrl_map.get(sanitize_maya_name(f"{prefix}_Main"))
            or sanitize_maya_name(f"{prefix}_Main")
        )
    )
    chest_c = (
        ctrl_map.get(sanitize_maya_name(f"{prefix}_ChestDrv_GRP"))
        or ctrl_map.get(sanitize_maya_name(f"{prefix}_FKChest_M"))
        or sanitize_maya_name(f"{prefix}_FKChest_M")
    )
    pelvis_c = (
        ctrl_map.get(sanitize_maya_name(f"{prefix}_HipsDrv_GRP"))
        or ctrl_map.get(sanitize_maya_name(f"{prefix}_RootX_M"))
        or sanitize_maya_name(f"{prefix}_RootX_M")
    )
    head_c = ctrl_map.get(sanitize_maya_name(f"{prefix}_FKHead_M")) or sanitize_maya_name(f"{prefix}_FKHead_M")
    world_ref = rig_grp if (rig_grp and cmds.objExists(rig_grp)) else (main_c if cmds.objExists(main_c) else None)

    for side in ("L", "R"):
        for base in ("IKArm", "IKLeg", "PoleArm", "PoleLeg"):
            c_short = sanitize_maya_name(f"{prefix}_{base}_{side}")
            ctrl = ctrl_map.get(c_short) or (c_short if cmds.objExists(c_short) else None)
            if not ctrl or not cmds.objExists(ctrl):
                continue
            try:
                pars = cmds.listRelatives(ctrl, parent=True, fullPath=True) or []
                if not pars:
                    continue
                ext = cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_{base}_{side}_ExternalTarget"), parent=pars[0])
                m = cmds.xform(ctrl, q=True, ws=True, matrix=True)
                cmds.xform(ext, ws=True, matrix=m)
                cmds.parent(ctrl, ext)
                if not cmds.attributeQuery("Space", node=ctrl, exists=True):
                    cmds.addAttr(ctrl, longName="Space", attributeType="enum", enumName="Main:World:Chest:Pelvis:Head:External", defaultValue=0, keyable=True)
                targets = [
                    main_c if cmds.objExists(main_c) else pars[0],
                    world_ref if world_ref and cmds.objExists(world_ref) else pars[0],
                    chest_c if cmds.objExists(chest_c) else pars[0],
                    pelvis_c if cmds.objExists(pelvis_c) else pars[0],
                    head_c if cmds.objExists(head_c) else pars[0],
                    ext,
                ]
                spc_grp = cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_{base}_{side}_SpaceGRP"), parent=pars[0])
                cmds.xform(spc_grp, ws=True, matrix=m)
                cmds.parent(ext, spc_grp)
                # Wire Main/World/Chest/Pelvis/Head via parentConstraint (External = no constraint weight -> free)
                pc = cmds.parentConstraint(targets[:5], spc_grp, name=sanitize_maya_name(f"{prefix}_{base}_{side}_SpacePC"), maintainOffset=True)[0]
                cmds.setAttr(f"{pc}.interpType", 2)
                w_aliases = cmds.parentConstraint(pc, q=True, weightAliasList=True) or []
                for idx_w, wa in enumerate(w_aliases):
                    cond = cmds.createNode("condition", name=sanitize_maya_name(f"{prefix}_{base}_{side}_SpcCond{idx_w}"))
                    cmds.setAttr(f"{cond}.operation", 0)
                    cmds.setAttr(f"{cond}.secondTerm", idx_w)
                    cmds.setAttr(f"{cond}.colorIfTrueR", 1.0)
                    cmds.setAttr(f"{cond}.colorIfFalseR", 0.0)
                    cmds.connectAttr(f"{ctrl}.Space", f"{cond}.firstTerm", force=True)
                    cmds.connectAttr(f"{cond}.outColorR", f"{pc}.{wa}", force=True)
            except Exception:
                pass


def _split_ns_prefix(prefix: str) -> Tuple[str, str]:
    """Split 'ns:bare_prefix' into (ns, bare_prefix); returns ('', prefix) if unnamespaced."""
    clean = (prefix or "").lstrip(":")
    if ":" in clean:
        ns, bare = clean.rsplit(":", 1)
        return ns, bare
    return "", clean


def _find_char_joint(prefix: str, short_name: str, bone_name_to_node: Optional[Dict[str, str]] = None) -> Optional[str]:
    """Find a joint strictly inside {prefix}_Skeleton_GRP (prevents multi-character cross-wiring)."""
    ns, bare_prefix = _split_ns_prefix(prefix)
    if bone_name_to_node:
        hit = _find_bone(bone_name_to_node, short_name)
        if hit and cmds.objExists(hit):
            return hit
    sg_short = sanitize_maya_name(f"{bare_prefix}_Skeleton_GRP")
    sg_patterns = [f"{ns}:{sg_short}"] if ns else [sg_short, f"*:{sg_short}"]
    for sg in cmds.ls(*sg_patterns, type="transform", long=True) or []:
        for j in cmds.listRelatives(sg, allDescendents=True, type="joint", fullPath=True) or []:
            if _strip_ns(j) == short_name:
                return j
    return None


def _compute_pole_vector_pos(
    p_start: Tuple[float, float, float],
    p_mid: Tuple[float, float, float],
    p_end: Tuple[float, float, float],
    fallback_dir: Tuple[float, float, float],
    dist_ratio: float = 1.15,
    min_dist: float = 18.0,
) -> Tuple[float, float, float]:
    """Compute pole vector position along the 3-point limb bend plane bisector (safe when straight)."""
    import maya.api.OpenMaya as om2
    a = om2.MVector(*p_start)
    b = om2.MVector(*p_mid)
    c = om2.MVector(*p_end)
    v1 = a - b
    v2 = c - b
    l1 = v1.length()
    l2 = v2.length()
    limb_scale = max(min_dist, (l1 + l2) * 0.5 * dist_ratio)
    if l1 > 1e-4 and l2 > 1e-4:
        v1.normalize()
        v2.normalize()
        # Midpoint direction toward exterior of bend angle is -(v1 + v2)
        bis = -(v1 + v2)
        if bis.length() > 0.08:
            bis.normalize()
            pos = b + bis * limb_scale
            return (float(pos.x), float(pos.y), float(pos.z))
    fb = om2.MVector(*fallback_dir)
    if fb.length() > 1e-4:
        fb.normalize()
    pos = b + fb * limb_scale
    return (float(pos.x), float(pos.y), float(pos.z))


def _match_fk_ctrl_to_joint(
    fk_ctrl: str,
    kk_jnt: str,
    side: str,
    snap_mat: Optional[List[float]] = None,
) -> None:
    """Align fk_ctrl (including mirrored _R controllers using _Drv or _mirror_rot_x180) to kk_jnt world pose."""
    import maya.api.OpenMaya as om2
    m_kk = om2.MMatrix(snap_mat if snap_mat is not None else cmds.xform(kk_jnt, q=True, ws=True, matrix=True))
    m_kk_rot = om2.MMatrix(m_kk)
    m_kk_rot[12], m_kk_rot[13], m_kk_rot[14] = 0.0, 0.0, 0.0

    m_target_w = m_kk_rot
    if side == "R":
        drvs = [
            ch for ch in (cmds.listRelatives(fk_ctrl, children=True, type="transform", fullPath=True) or [])
            if ch.split("|")[-1].endswith("_Drv")
        ]
        if drvs:
            m_drv_local = om2.MMatrix(cmds.getAttr(f"{drvs[0]}.matrix"))
            m_drv_local[12], m_drv_local[13], m_drv_local[14] = 0.0, 0.0, 0.0
            m_target_w = m_drv_local.inverse() * m_kk_rot
        else:
            if snap_mat is not None:
                eu = om2.MTransformationMatrix(m_kk_rot).rotation(asQuaternion=False)
                rot_raw = (
                    om2.MAngle(eu.x).asDegrees(),
                    om2.MAngle(eu.y).asDegrees(),
                    om2.MAngle(eu.z).asDegrees(),
                )
            else:
                rot_raw = _wrot(kk_jnt)
            cmds.xform(fk_ctrl, ws=True, rotation=_mirror_rot_x180(rot_raw))
            return

    pars = cmds.listRelatives(fk_ctrl, parent=True, fullPath=True) or []
    if pars:
        m_par = om2.MMatrix(cmds.xform(pars[0], q=True, ws=True, matrix=True))
        m_par[12], m_par[13], m_par[14] = 0.0, 0.0, 0.0
        m_loc = m_target_w * m_par.inverse()
    else:
        m_loc = m_target_w

    cur_r = cmds.getAttr(f"{fk_ctrl}.rotate")[0]
    ro = int(cmds.getAttr(f"{fk_ctrl}.rotateOrder"))
    eu_cur = om2.MEulerRotation(
        math.radians(cur_r[0]), math.radians(cur_r[1]), math.radians(cur_r[2]), ro
    ) if "math" in globals() else om2.MEulerRotation(
        om2.MAngle(cur_r[0], om2.MAngle.kDegrees).asRadians(),
        om2.MAngle(cur_r[1], om2.MAngle.kDegrees).asRadians(),
        om2.MAngle(cur_r[2], om2.MAngle.kDegrees).asRadians(),
        ro,
    )
    eu_tgt = om2.MTransformationMatrix(m_loc).rotation(asQuaternion=False)
    eu_tgt.reorderIt(ro)
    eu_tgt.setToClosestSolution(eu_cur)
    cmds.setAttr(
        f"{fk_ctrl}.rotate",
        om2.MAngle(eu_tgt.x).asDegrees(),
        om2.MAngle(eu_tgt.y).asDegrees(),
        om2.MAngle(eu_tgt.z).asDegrees(),
    )


def _find_char_ctrl(prefix: str, short_name: str) -> Optional[str]:
    ns, bare_prefix = _split_ns_prefix(prefix)
    rg_short = sanitize_maya_name(f"{bare_prefix}_ADVStyle_Rig_GRP")
    if ns:
        direct = f"{ns}:{short_name}"
        hits = cmds.ls(direct, type="transform", long=True) or []
        if hits:
            return hits[0]
        for rg in cmds.ls(f"{ns}:{rg_short}", type="transform", long=True) or []:
            for n in cmds.listRelatives(rg, allDescendents=True, type="transform", fullPath=True) or []:
                if _strip_ns(n) == short_name:
                    return n
        return None
    for rg in cmds.ls(rg_short, f"*:{rg_short}", type="transform", long=True) or []:
        for n in cmds.listRelatives(rg, allDescendents=True, type="transform", fullPath=True) or []:
            if _strip_ns(n) == short_name:
                return n
    return short_name if cmds.objExists(short_name) else None


def snap_adv_style_fk_ik(prefix: str, limb_side: str, bone_name_to_node: Optional[Dict[str, str]] = None) -> bool:
    """Snap FK/IK limbs (and dual spline Spine_M) bidirectionally in place without frame pop, R-side flip, or multi-char leak."""
    import maya.api.OpenMaya as om2
    _, bare_prefix = _split_ns_prefix(prefix)
    limb_key = "Spine_M" if limb_side in ("Spine", "Spine_M") else limb_side
    sw = _find_char_ctrl(prefix, sanitize_maya_name(f"{bare_prefix}_FKIK{limb_key}"))
    if not sw or not cmds.attributeQuery("IKFKBlend", node=sw, exists=True):
        return False
    cur = float(cmds.getAttr(f"{sw}.IKFKBlend"))
    side = limb_key.split("_")[-1]
    main_c = _find_char_ctrl(prefix, sanitize_maya_name(f"{bare_prefix}_Main"))

    def _world_dir_from_char(local_axis: Tuple[float, float, float]) -> Tuple[float, float, float]:
        if main_c and cmds.objExists(main_c):
            m = om2.MMatrix(cmds.xform(main_c, q=True, ws=True, matrix=True))
            v = om2.MVector(*local_axis) * m
            if v.length() > 1e-5:
                v.normalize()
                return (float(v.x), float(v.y), float(v.z))
        return local_axis

    if limb_key == "Spine_M":
        rootx = _find_char_ctrl(prefix, sanitize_maya_name(f"{bare_prefix}_RootX_M"))
        fk_sp1 = _find_char_ctrl(prefix, sanitize_maya_name(f"{bare_prefix}_FKSpine1_M"))
        fk_sp2 = _find_char_ctrl(prefix, sanitize_maya_name(f"{bare_prefix}_FKSpine2_M"))
        fk_ch = _find_char_ctrl(prefix, sanitize_maya_name(f"{bare_prefix}_FKChest_M"))
        ik_hip = _find_char_ctrl(prefix, sanitize_maya_name(f"{bare_prefix}_IKSpineHip_M"))
        ik_mid = _find_char_ctrl(prefix, sanitize_maya_name(f"{bare_prefix}_IKSpineMid_M"))
        ik_ch = _find_char_ctrl(prefix, sanitize_maya_name(f"{bare_prefix}_IKSpineChest_M"))
        j_hips = _find_char_joint(prefix, "cf_j_hips", bone_name_to_node) or _find_char_joint(prefix, "cm_j_hips", bone_name_to_node)
        j_sp1 = _find_char_joint(prefix, "cf_j_spine01", bone_name_to_node) or _find_char_joint(prefix, "cm_j_spine01", bone_name_to_node)
        j_sp2 = _find_char_joint(prefix, "cf_j_spine02", bone_name_to_node) or _find_char_joint(prefix, "cm_j_spine02", bone_name_to_node)
        j_sp3 = _find_char_joint(prefix, "cf_j_spine03", bone_name_to_node) or _find_char_joint(prefix, "cm_j_spine03", bone_name_to_node)
        if not (j_hips and j_sp1 and j_sp3):
            return False

        def _find_child_suffix(parent_node: Optional[str], suffix: str) -> Optional[str]:
            if not parent_node or not cmds.objExists(parent_node):
                return None
            for ch in cmds.listRelatives(parent_node, children=True, type="transform", fullPath=True) or []:
                if _strip_ns(ch).endswith(suffix):
                    return ch
            return None

        if cur < 0.5 and ik_hip and ik_ch:
            m_hips = list(cmds.xform(j_hips, q=True, ws=True, matrix=True))
            m_sp1 = list(cmds.xform(j_sp1, q=True, ws=True, matrix=True))
            m_sp2 = list(cmds.xform(j_sp2, q=True, ws=True, matrix=True)) if j_sp2 else None
            m_sp3 = list(cmds.xform(j_sp3, q=True, ws=True, matrix=True))
            p_sp2_tgt = _wpos(j_sp2) if j_sp2 else None

            ik_hips_drv = _find_child_suffix(ik_hip, "_IKHips_Drv")
            if ik_hips_drv:
                m_off = om2.MMatrix(cmds.xform(ik_hip, q=True, ws=True, matrix=True)) * om2.MMatrix(cmds.xform(ik_hips_drv, q=True, ws=True, matrix=True)).inverse()
                cmds.xform(ik_hip, ws=True, matrix=list(m_off * om2.MMatrix(m_hips)))
            else:
                cmds.xform(ik_hip, ws=True, translation=(m_sp1[12], m_sp1[13], m_sp1[14]))

            ik_sp3_drv = _find_child_suffix(ik_ch, "_ikSpine3_Drv")
            if ik_sp3_drv:
                m_off = om2.MMatrix(cmds.xform(ik_ch, q=True, ws=True, matrix=True)) * om2.MMatrix(cmds.xform(ik_sp3_drv, q=True, ws=True, matrix=True)).inverse()
                cmds.xform(ik_ch, ws=True, matrix=list(m_off * om2.MMatrix(m_sp3)))
            else:
                cmds.xform(ik_ch, ws=True, translation=(m_sp3[12], m_sp3[13], m_sp3[14]))

            cv0_loc = _find_child_suffix(ik_hip, "_ikSpine_cv0_LOC")
            cv1_loc = _find_child_suffix(ik_mid, "_ikSpine_cv1_LOC")
            cv2_loc = _find_child_suffix(ik_ch, "_ikSpine_cv2_LOC")
            if ik_mid and p_sp2_tgt is not None and cv0_loc and cv1_loc and cv2_loc:
                cmds.setAttr(f"{ik_mid}.translate", 0.0, 0.0, 0.0, type="double3")
                cmds.setAttr(f"{ik_mid}.rotate", 0.0, 0.0, 0.0, type="double3")
                p_cv0 = _wpos(cv0_loc)
                p_cv2 = _wpos(cv2_loc)
                p1_tgt = (
                    2.0 * p_sp2_tgt[0] - 0.5 * (p_cv0[0] + p_cv2[0]),
                    2.0 * p_sp2_tgt[1] - 0.5 * (p_cv0[1] + p_cv2[1]),
                    2.0 * p_sp2_tgt[2] - 0.5 * (p_cv0[2] + p_cv2[2]),
                )
                p_cv1_now = _wpos(cv1_loc)
                p_mid_now = _wpos(ik_mid)
                cmds.xform(ik_mid, ws=True, translation=(
                    p_mid_now[0] + (p1_tgt[0] - p_cv1_now[0]),
                    p_mid_now[1] + (p1_tgt[1] - p_cv1_now[1]),
                    p_mid_now[2] + (p1_tgt[2] - p_cv1_now[2]),
                ))

            cmds.setAttr(f"{sw}.IKFKBlend", 1.0)
            if ik_mid and j_sp2 and p_sp2_tgt is not None and m_sp2 is not None:
                for _ in range(2):
                    p_now = _wpos(j_sp2)
                    p_mid_now = _wpos(ik_mid)
                    err = (p_sp2_tgt[0] - p_now[0], p_sp2_tgt[1] - p_now[1], p_sp2_tgt[2] - p_now[2])
                    if math.sqrt(err[0] * err[0] + err[1] * err[1] + err[2] * err[2]) < 1e-4:
                        break
                    cmds.xform(ik_mid, ws=True, translation=(
                        p_mid_now[0] + 2.0 * err[0],
                        p_mid_now[1] + 2.0 * err[1],
                        p_mid_now[2] + 2.0 * err[2],
                    ))
            return True
        elif cur >= 0.5 and rootx and fk_sp1 and fk_ch:
            m_hips = list(cmds.xform(j_hips, q=True, ws=True, matrix=True))
            snap_pairs = [(fk_sp1, j_sp1, list(cmds.xform(j_sp1, q=True, ws=True, matrix=True)))]
            if fk_sp2 and j_sp2:
                snap_pairs.append((fk_sp2, j_sp2, list(cmds.xform(j_sp2, q=True, ws=True, matrix=True))))
            snap_pairs.append((fk_ch, j_sp3, list(cmds.xform(j_sp3, q=True, ws=True, matrix=True))))

            fk_hips_drv = _find_child_suffix(rootx, "_FKHips_Drv")
            if fk_hips_drv:
                m_off = om2.MMatrix(cmds.xform(rootx, q=True, ws=True, matrix=True)) * om2.MMatrix(cmds.xform(fk_hips_drv, q=True, ws=True, matrix=True)).inverse()
                cmds.xform(rootx, ws=True, matrix=list(m_off * om2.MMatrix(m_hips)))
            for fk_c, jn, m_j in snap_pairs:
                _match_fk_ctrl_to_joint(fk_c, jn, "M", snap_mat=m_j)
            cmds.setAttr(f"{sw}.IKFKBlend", 0.0)
            for fk_c, jn, m_j in snap_pairs:
                _match_fk_ctrl_to_joint(fk_c, jn, "M", snap_mat=m_j)
            return True
        return False

    if limb_key.startswith("Arm_"):
        fk_s = _find_char_ctrl(prefix, sanitize_maya_name(f"{bare_prefix}_FKShoulder_{side}"))
        fk_e = _find_char_ctrl(prefix, sanitize_maya_name(f"{bare_prefix}_FKElbow_{side}"))
        fk_w = _find_char_ctrl(prefix, sanitize_maya_name(f"{bare_prefix}_FKWrist_{side}"))
        ik_w = _find_char_ctrl(prefix, sanitize_maya_name(f"{bare_prefix}_IKArm_{side}"))
        pole = _find_char_ctrl(prefix, sanitize_maya_name(f"{bare_prefix}_PoleArm_{side}"))
        j_s = _find_char_joint(prefix, f"cf_j_arm00_{side}", bone_name_to_node) or _find_char_joint(prefix, f"cm_j_arm00_{side}", bone_name_to_node)
        j_e = _find_char_joint(prefix, f"cf_j_forearm01_{side}", bone_name_to_node) or _find_char_joint(prefix, f"cm_j_forearm01_{side}", bone_name_to_node)
        j_w = _find_char_joint(prefix, f"cf_j_hand_{side}", bone_name_to_node) or _find_char_joint(prefix, f"cm_j_hand_{side}", bone_name_to_node)
        if cur < 0.5 and j_w and ik_w:
            # Match IK wrist control via handDrv offset (identical to Leg ankleDrv; 0-deg jump!)
            hand_drvs = [
                ch for ch in (cmds.listRelatives(ik_w, allDescendents=True, type="transform", fullPath=True) or [])
                if _strip_ns(ch).endswith(f"_handDrv_{side}")
            ]
            ikhs = cmds.listRelatives(ik_w, allDescendents=True, type="ikHandle", fullPath=True) or []
            if hand_drvs:
                m_ref_cur = om2.MMatrix(cmds.xform(hand_drvs[0], q=True, ws=True, matrix=True))
                if ikhs:
                    ip = _wpos(ikhs[0])
                    m_ref_cur[12], m_ref_cur[13], m_ref_cur[14] = ip[0], ip[1], ip[2]
                m_ik_cur = om2.MMatrix(cmds.xform(ik_w, q=True, ws=True, matrix=True))
                m_offset = m_ik_cur * m_ref_cur.inverse()
                m_jw = om2.MMatrix(cmds.xform(j_w, q=True, ws=True, matrix=True))
                m_target = m_offset * m_jw
                cmds.xform(ik_w, ws=True, matrix=list(m_target))
            else:
                # Legacy rig fallback: subtract orientConstraint offset on j_w
                m_jw = om2.MMatrix(cmds.xform(j_w, q=True, ws=True, matrix=True))
                ocs = cmds.listConnections(j_w, s=True, d=False, type="orientConstraint") or []
                if ocs:
                    off_r = cmds.getAttr(f"{ocs[0]}.offset")[0]
                    m_off_r = om2.MEulerRotation(
                        om2.MAngle(off_r[0], om2.MAngle.kDegrees).asRadians(),
                        om2.MAngle(off_r[1], om2.MAngle.kDegrees).asRadians(),
                        om2.MAngle(off_r[2], om2.MAngle.kDegrees).asRadians(),
                    ).asMatrix()
                    m_rot_tgt = m_off_r.inverse() * m_jw
                    m_rot_tgt[12], m_rot_tgt[13], m_rot_tgt[14] = m_jw[12], m_jw[13], m_jw[14]
                    cmds.xform(ik_w, ws=True, matrix=list(m_rot_tgt))
                else:
                    cmds.xform(ik_w, ws=True, translation=_wpos(j_w))
                    cmds.xform(ik_w, ws=True, rotation=_wrot(j_w))
            if pole and j_s and j_e:
                fb = _world_dir_from_char((0.0, 0.0, -1.0))
                p_pos = _compute_pole_vector_pos(_wpos(j_s), _wpos(j_e), _wpos(j_w), fb, dist_ratio=1.15, min_dist=20.0)
                cmds.xform(pole, ws=True, translation=p_pos)
            cmds.setAttr(f"{sw}.IKFKBlend", 1.0)
            return True
        elif cur >= 0.5 and fk_s and fk_e and fk_w:
            # Snapshot world matrices of all 3 joints BEFORE touching FK (prevents AutoClavicle feedback!)
            snap_mats = []
            for fk_c, jn in ((fk_s, j_s), (fk_e, j_e), (fk_w, j_w)):
                if jn:
                    m_j = list(cmds.xform(jn, q=True, ws=True, matrix=True))
                    snap_mats.append((fk_c, jn, m_j))
            for fk_c, jn, m_j in snap_mats:
                _match_fk_ctrl_to_joint(fk_c, jn, side, snap_mat=m_j)
            cmds.setAttr(f"{sw}.IKFKBlend", 0.0)
            # Re-match against snap_mats after AutoClavicle blends from IK aim to FK drive
            for _ in range(2):
                for fk_c, jn, m_j in snap_mats:
                    _match_fk_ctrl_to_joint(fk_c, jn, side, snap_mat=m_j)
            return True
    elif limb_key.startswith("Leg_"):
        fk_h = _find_char_ctrl(prefix, sanitize_maya_name(f"{bare_prefix}_FKHip_{side}"))
        fk_k = _find_char_ctrl(prefix, sanitize_maya_name(f"{bare_prefix}_FKKnee_{side}"))
        fk_a = _find_char_ctrl(prefix, sanitize_maya_name(f"{bare_prefix}_FKAnkle_{side}"))
        ik_a = _find_char_ctrl(prefix, sanitize_maya_name(f"{bare_prefix}_IKLeg_{side}"))
        pole = _find_char_ctrl(prefix, sanitize_maya_name(f"{bare_prefix}_PoleLeg_{side}"))
        j_h = _find_char_joint(prefix, f"cf_j_thigh00_{side}", bone_name_to_node) or _find_char_joint(prefix, f"cm_j_thigh00_{side}", bone_name_to_node)
        j_k = _find_char_joint(prefix, f"cf_j_leg01_{side}", bone_name_to_node) or _find_char_joint(prefix, f"cm_j_leg01_{side}", bone_name_to_node)
        j_a = _find_char_joint(prefix, f"cf_j_leg03_{side}", bone_name_to_node) or _find_char_joint(prefix, f"cm_j_leg03_{side}", bone_name_to_node)
        if cur < 0.5 and j_a and ik_a:
            # Match IK foot control so its ikHandle position & ankleDrv orientation land directly on j_a
            ank_drvs = [
                ch for ch in (cmds.listRelatives(ik_a, allDescendents=True, type="transform", fullPath=True) or [])
                if _strip_ns(ch).endswith(f"_ankleDrv_{side}")
            ]
            ikhs = cmds.listRelatives(ik_a, allDescendents=True, type="ikHandle", fullPath=True) or []
            if ank_drvs:
                m_ref_cur = om2.MMatrix(cmds.xform(ank_drvs[0], q=True, ws=True, matrix=True))
                if ikhs:
                    ip = _wpos(ikhs[0])
                    m_ref_cur[12], m_ref_cur[13], m_ref_cur[14] = ip[0], ip[1], ip[2]
                m_ik_cur = om2.MMatrix(cmds.xform(ik_a, q=True, ws=True, matrix=True))
                m_offset = m_ik_cur * m_ref_cur.inverse()
                m_ja = om2.MMatrix(cmds.xform(j_a, q=True, ws=True, matrix=True))
                m_target = m_offset * m_ja
                cmds.xform(ik_a, ws=True, matrix=list(m_target))
            else:
                cmds.xform(ik_a, ws=True, translation=_wpos(j_a))
                cmds.xform(ik_a, ws=True, rotation=_wrot(j_a))
            if pole and j_h and j_k:
                fb = _world_dir_from_char((0.0, 0.0, 1.0))
                p_pos = _compute_pole_vector_pos(_wpos(j_h), _wpos(j_k), _wpos(j_a), fb, dist_ratio=1.10, min_dist=25.0)
                cmds.xform(pole, ws=True, translation=p_pos)
            cmds.setAttr(f"{sw}.IKFKBlend", 1.0)
            return True
        elif cur >= 0.5 and fk_h and fk_k and fk_a:
            for fk_c, jn in ((fk_h, j_h), (fk_k, j_k), (fk_a, j_a)):
                if jn:
                    _match_fk_ctrl_to_joint(fk_c, jn, side)
            cmds.setAttr(f"{sw}.IKFKBlend", 0.0)
            return True
    return False
