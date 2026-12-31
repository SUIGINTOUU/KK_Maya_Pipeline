"""Real-time skin contact squish & bulge sphere deformer (pure core-Maya DG) for KK_Maya_Pipeline.

Uses Maya's native `softMod(relative=True)` placed AFTER `skinCluster` with a custom
indent + outer-flesh-bulge `falloffCurve`, driven dynamically by `vectorProduct` projection
onto the zone's live skin-surface anchor (60fps, zero expressions, zero scriptJobs, zero Undo dirt).

Leaf module: imports only stdlib and Maya APIs (zero circular imports).
"""
from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

import maya.api.OpenMaya as om2
import maya.cmds as cmds

_SQUISH_TAG_ATTR = "kkContactSquish"
_ZONE_ALIASES: Dict[str, str] = {
    "chest": "chest_l", "胸部": "chest_l", "胸": "chest_l", "bust": "chest_l",
    "chest_l": "chest_l", "bust_l": "chest_l", "左胸": "chest_l",
    "chest_r": "chest_r", "bust_r": "chest_r", "右胸": "chest_r",
    "butt": "butt_l", "臀部": "butt_l", "臀": "butt_l", "hip": "butt_l",
    "butt_l": "butt_l", "siri_l": "butt_l", "左臀": "butt_l",
    "butt_r": "butt_r", "siri_r": "butt_r", "右臀": "butt_r",
    "thigh": "thigh_l", "大腿": "thigh_l", "腿": "thigh_l",
    "thigh_l": "thigh_l", "左大腿": "thigh_l", "thigh_r": "thigh_r", "右大腿": "thigh_r",
    "belly": "belly", "腹部": "belly", "腹": "belly", "stomach": "belly", "waist": "belly",
    "custom": "custom", "自定义": "custom",
}
_ZONE_BONES: Dict[str, Tuple[str, ...]] = {
    "chest_l": ("cf_j_bust02_L", "cf_j_bust01_L", "cf_d_bnip01_L", "cf_j_spine03", "cm_j_spine03"),
    "chest_r": ("cf_j_bust02_R", "cf_j_bust01_R", "cf_d_bnip01_R", "cf_j_spine03", "cm_j_spine03"),
    "butt_l": ("cf_j_siri_L", "cf_j_thigh00_L", "cf_j_hips", "cm_j_hips", "cf_s_siri_L"),
    "butt_r": ("cf_j_siri_R", "cf_j_thigh00_R", "cf_j_hips", "cm_j_hips", "cf_s_siri_R"),
    "thigh_l": ("cf_j_thigh01_L", "cf_j_thigh00_L", "cm_j_thigh01_L", "cf_s_thigh01_L"),
    "thigh_r": ("cf_j_thigh01_R", "cf_j_thigh00_R", "cm_j_thigh01_R", "cf_s_thigh01_R"),
    "belly": ("cf_j_waist01", "cf_j_spine01", "cm_j_waist01", "cf_s_waist01"),
}
_ZONE_DEFAULT_NORMAL: Dict[str, Tuple[float, float, float]] = {
    "chest_l": (0.18, -0.08, 0.98), "chest_r": (-0.18, -0.08, 0.98),
    "butt_l": (0.20, -0.10, -0.97), "butt_r": (-0.20, -0.10, -0.97),
    "thigh_l": (0.35, 0.0, 0.93), "thigh_r": (-0.35, 0.0, 0.93),
    "belly": (0.0, 0.0, 1.0), "custom": (0.0, 0.0, 1.0),
}


def _safe_name(raw: str) -> str:
    return "".join(c if (c.isalnum() or c == "_") else "_" for c in str(raw or "")).strip("_") or "Squish"


def _norm_vec(v: Tuple[float, float, float]) -> Tuple[float, float, float]:
    l = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    return (0.0, 0.0, 1.0) if l < 1e-6 else (v[0] / l, v[1] / l, v[2] / l)


def _infer_prefix(prefix: str, target_mesh: Optional[str]) -> str:
    if prefix:
        return prefix
    if target_mesh:
        full = (cmds.ls(target_mesh, long=True) or [target_mesh])[0]
        for seg in full.split("|"):
            if seg.endswith("_ROOT"):
                return seg[:-5]
    roots = cmds.ls("*_ROOT", type="transform", recursive=True) or []
    return roots[0].split("|")[-1][:-5] if roots else "KK"


def _split_ns_prefix(prefix: str) -> Tuple[str, str]:
    clean = (prefix or "").lstrip(":")
    if ":" in clean:
        ns, bare = clean.rsplit(":", 1)
        return ns, bare
    return "", clean


def _ns_node_name(prefix: str, suffix: str) -> str:
    ns, bare = _split_ns_prefix(prefix)
    short = f"{bare}_{suffix}" if bare else suffix
    return f"{ns}:{short}" if ns else short


def _find_char_scale_node(prefix: str, fallback: str) -> str:
    """Return the character's uniform global rig scaler (never a non-uniform cf_s_* body-shape bone)."""
    ns, bare = _split_ns_prefix(prefix)
    cands = (
        f"{ns}:{bare}_ADV:Main" if ns else f"{bare}_ADV:Main",
        _ns_node_name(prefix, "Main"),
        _ns_node_name(prefix, "Master_CTRL"),
        _ns_node_name(prefix, "ROOT"),
    )
    for cand in cands:
        hits = cmds.ls(cand, type="transform", long=True) or []
        if hits:
            return hits[0]
    return fallback


def _resolve_target_mesh(target_mesh: Optional[str], prefix: str) -> Tuple[str, str]:
    from .rig_sizing import is_real_body_mesh
    cands: List[str] = [target_mesh] if target_mesh else []
    if not cands:
        for grp in (_ns_node_name(prefix, "Body_GRP"), _ns_node_name(prefix, "Geo_GRP"), _ns_node_name(prefix, "ROOT")):
            if not cmds.objExists(grp):
                continue
            for shp in cmds.listRelatives(grp, ad=True, type="mesh", f=True) or []:
                if cmds.getAttr(f"{shp}.intermediateObject"):
                    continue
                par = cmds.listRelatives(shp, p=True, f=True) or []
                if par and is_real_body_mesh(par[0]):
                    cands.append(par[0]); break
            if cands:
                break
    if not cands:
        cands.extend(cmds.ls(sl=True, objectsOnly=True, long=True) or [])
    if not cands:
        for shp in cmds.ls(type="mesh", long=True) or []:
            if not cmds.getAttr(f"{shp}.intermediateObject"):
                par = cmds.listRelatives(shp, p=True, f=True) or []
                if par and is_real_body_mesh(par[0]):
                    cands.append(par[0]); break
    if not cands:
        raise ValueError("未找到可用的身体网格（请传 target_mesh 或先选中网格）。")
    hits = cmds.ls(cands[0], long=True) or []
    if not hits:
        raise ValueError(f"找不到目标网格: {cands[0]}")
    node = hits[0]
    if cmds.nodeType(node) == "mesh":
        return (cmds.listRelatives(node, p=True, f=True) or [node])[0], node
    shps = [s for s in (cmds.listRelatives(node, s=True, type="mesh", f=True) or []) if not cmds.getAttr(f"{s}.intermediateObject")]
    if not shps:
        raise ValueError(f"目标对象不包含多边形网格: {node}")
    return node, shps[0]


def _find_zone_bone(zone: str, prefix: str) -> Optional[str]:
    ns, _ = _split_ns_prefix(prefix)
    root_name = _ns_node_name(prefix, "ROOT")
    root_hits = cmds.ls(root_name, type="transform", long=True) or [] if prefix else []
    root_tag = (root_hits[0] + "|") if root_hits else ""
    for bn in _ZONE_BONES.get(zone, ()):
        if root_hits:
            for j in cmds.listRelatives(root_hits[0], ad=True, type="joint", f=True) or []:
                if j.split("|")[-1].split(":")[-1] == bn and j.startswith(root_tag):
                    return j
        else:
            patterns = [f"{ns}:{bn}"] if ns else [bn, f"*:{bn}"]
            hits = cmds.ls(*patterns, type="joint", long=True) or []
            if hits:
                return hits[0]
    return None


def _sample_surface_anchor(
    shp: str, ref_pos: Tuple[float, float, float], pref_dir: Tuple[float, float, float]
) -> Tuple[Tuple[float, float, float], Tuple[float, float, float]]:
    sel = om2.MSelectionList(); sel.add(shp)
    fn = om2.MFnMesh(sel.getDagPath(0))
    pts = fn.getPoints(om2.MSpace.kWorld)
    nrms = fn.getVertexNormals(False, om2.MSpace.kWorld)
    rx, ry, rz = ref_pos
    dx0, dy0, dz0 = _norm_vec(pref_dir)
    best_score, best_idx = 1e18, 0
    for i, p in enumerate(pts):
        vx, vy, vz = p.x - rx, p.y - ry, p.z - rz
        dist = math.sqrt(vx * vx + vy * vy + vz * vz)
        if dist > 25.0:
            continue
        nv = nrms[i]
        align = nv.x * dx0 + nv.y * dy0 + nv.z * dz0
        fwd = vx * dx0 + vy * dy0 + vz * dz0
        score = dist - 0.65 * max(-4.0, min(8.0, fwd)) - 3.0 * max(-0.5, align)
        if score < best_score:
            best_score, best_idx = score, i
    if best_score >= 1e17:
        return ref_pos, (dx0, dy0, dz0)
    bp, bn = pts[best_idx], nrms[best_idx]
    n_out = _norm_vec((bn.x, bn.y, bn.z))
    if (n_out[0] * dx0 + n_out[1] * dy0 + n_out[2] * dz0) < 0.0:
        n_out = (dx0, dy0, dz0)
    return (float(bp.x), float(bp.y), float(bp.z)), n_out


def _basis_euler_z(z_dir: Tuple[float, float, float]) -> Tuple[float, float, float]:
    zx, zy, zz = _norm_vec(z_dir)
    up_ref = (0.0, 1.0, 0.0) if abs(zy) < 0.90 else (1.0, 0.0, 0.0)
    xx, xy, xz = _norm_vec((
        up_ref[1] * zz - up_ref[2] * zy,
        up_ref[2] * zx - up_ref[0] * zz,
        up_ref[0] * zy - up_ref[1] * zx,
    ))
    yx, yy, yz = zy * xz - zz * xy, zz * xx - zx * xz, zx * xy - zy * xx
    m = om2.MMatrix([[xx, xy, xz, 0.0], [yx, yy, yz, 0.0], [zx, zy, zz, 0.0], [0.0, 0.0, 0.0, 1.0]])
    eu = om2.MTransformationMatrix(m).rotation()
    return (math.degrees(eu.x), math.degrees(eu.y), math.degrees(eu.z))


def _tag_node(node: str, prefix: str, role: str) -> None:
    if node and cmds.objExists(node):
        try:
            if not cmds.attributeQuery(_SQUISH_TAG_ATTR, node=node, exists=True):
                cmds.addAttr(node, longName=_SQUISH_TAG_ATTR, dataType="string", keyable=False)
            cmds.setAttr(f"{node}.{_SQUISH_TAG_ATTR}", f"{prefix}:{role}", type="string")
        except Exception:
            pass


def _make_wire_sphere_ctrl(name: str, radius: float) -> Tuple[str, str]:
    ctrl = cmds.group(empty=True, name=name)
    vis_grp = cmds.group(empty=True, name=f"{name}_VisGRP", parent=ctrl)
    for nrm in ((1, 0, 0), (0, 1, 0), (0, 0, 1)):
        c = cmds.circle(normal=nrm, radius=1.0, ch=False, name=f"{name}_r")[0]
        for shp in cmds.listRelatives(c, shapes=True, fullPath=True) or []:
            cmds.setAttr(f"{shp}.overrideEnabled", 1)
            cmds.setAttr(f"{shp}.overrideColor", 14)
            cmds.setAttr(f"{shp}.alwaysDrawOnTop", 1)
            cmds.parent(shp, vis_grp, shape=True, relative=True)
        cmds.delete(c)
    cmds.setAttr(f"{vis_grp}.scale", radius, radius, radius, type="double3")
    return ctrl, vis_grp


def _ensure_squish_sys_grp(raw_prefix: str, safe_prefix: str) -> Tuple[str, str, str]:
    root_cand = f"{raw_prefix}_ROOT"
    root = None
    if cmds.objExists(root_cand):
        try:
            if not cmds.referenceQuery(root_cand, isNodeReferenced=True):
                root = root_cand
        except Exception:
            root = root_cand
    sys_name, ref_name, spc_name = f"{safe_prefix}_ContactSquish_GRP", f"{safe_prefix}_ContactSquish_Refs_GRP", f"{safe_prefix}_ContactSquish_Space_GRP"
    sys_hits = cmds.ls(f"{root}|{sys_name}" if root else f"|{sys_name}", long=True) or []
    sys_grp = sys_hits[0] if sys_hits else (
        cmds.group(empty=True, name=sys_name, parent=root) if root else cmds.group(empty=True, name=sys_name)
    )
    ref_hits = cmds.ls(f"{sys_grp}|{ref_name}", long=True) or []
    if ref_hits:
        ref_grp = ref_hits[0]
    else:
        ref_grp = cmds.group(empty=True, name=ref_name, parent=sys_grp)
        cmds.setAttr(f"{ref_grp}.inheritsTransform", 0)
        cmds.setAttr(f"{ref_grp}.visibility", 0)
    spc_hits = cmds.ls(f"{sys_grp}|{spc_name}", long=True) or []
    if spc_hits:
        spc_grp = spc_hits[0]
    else:
        spc_grp = cmds.group(empty=True, name=spc_name, parent=sys_grp)
        cmds.setAttr(f"{spc_grp}.inheritsTransform", 0)
    _tag_node(sys_grp, safe_prefix, "sys"); _tag_node(ref_grp, safe_prefix, "refs"); _tag_node(spc_grp, safe_prefix, "space")
    return sys_grp, ref_grp, spc_grp


def _next_squish_tag(pref: str, z_key: str) -> str:
    idx = 1
    while True:
        cand = f"{pref}_Squish_{z_key}_{idx:02d}"
        if not any(cmds.objExists(f"{cand}_{s}") for s in ("CTRL", "OFF", "Anchor", "SoftMod", "SoftModHandle")):
            return cand
        idx += 1


def _wire_squish_dg(
    tag: str, ctrl: str, anchor: str, sdef: str, s_hdl: str, eff_rad_plug: str, mesh_scale_plug: str
) -> List[str]:
    """Wire pure-DG live penetration projection, lateral fade, and world-normal push vector."""
    dm_ball = cmds.createNode("decomposeMatrix", name=f"{tag}_BallDM")
    cmds.connectAttr(f"{ctrl}.worldMatrix[0]", f"{dm_ball}.inputMatrix", force=True)

    vp_loc = cmds.createNode("vectorProduct", name=f"{tag}_BallLocalVP")
    cmds.setAttr(f"{vp_loc}.operation", 4)
    cmds.connectAttr(f"{dm_ball}.outputTranslate", f"{vp_loc}.input1", force=True)
    cmds.connectAttr(f"{anchor}.worldInverseMatrix[0]", f"{vp_loc}.matrix", force=True)

    vp_fc = cmds.createNode("vectorProduct", name=f"{tag}_FalloffFCVP")
    cmds.setAttr(f"{vp_fc}.operation", 4)
    cmds.connectAttr(f"{vp_loc}.outputX", f"{vp_fc}.input1X", force=True)
    cmds.connectAttr(f"{vp_loc}.outputY", f"{vp_fc}.input1Y", force=True)
    cmds.setAttr(f"{vp_fc}.input1Z", 0.0)
    cmds.connectAttr(f"{anchor}.worldMatrix[0]", f"{vp_fc}.matrix", force=True)
    cmds.connectAttr(f"{vp_fc}.output", f"{sdef}.falloffCenter", force=True)

    pma_dep = cmds.createNode("plusMinusAverage", name=f"{tag}_DepthSub")
    cmds.setAttr(f"{pma_dep}.operation", 2)
    cmds.connectAttr(eff_rad_plug, f"{pma_dep}.input1D[0]", force=True)
    cmds.connectAttr(f"{vp_loc}.outputZ", f"{pma_dep}.input1D[1]", force=True)

    md_cap = cmds.createNode("multiplyDivide", name=f"{tag}_MaxCapMD")
    cmds.connectAttr(eff_rad_plug, f"{md_cap}.input1X", force=True)
    cmds.setAttr(f"{md_cap}.input2X", 0.85)

    clp_dep = cmds.createNode("clamp", name=f"{tag}_DepthClp")
    cmds.setAttr(f"{clp_dep}.minR", 0.0)
    cmds.connectAttr(f"{md_cap}.outputX", f"{clp_dep}.maxR", force=True)
    cmds.connectAttr(f"{pma_dep}.output1D", f"{clp_dep}.inputR", force=True)

    md_xy = cmds.createNode("multiplyDivide", name=f"{tag}_LatSqMD")
    for ax in ("X", "Y"):
        cmds.connectAttr(f"{vp_loc}.output{ax}", f"{md_xy}.input1{ax}", force=True)
        cmds.connectAttr(f"{vp_loc}.output{ax}", f"{md_xy}.input2{ax}", force=True)
    pma_r2 = cmds.createNode("plusMinusAverage", name=f"{tag}_LatR2")
    cmds.connectAttr(f"{md_xy}.outputX", f"{pma_r2}.input1D[0]", force=True)
    cmds.connectAttr(f"{md_xy}.outputY", f"{pma_r2}.input1D[1]", force=True)
    md_r2max = cmds.createNode("multiplyDivide", name=f"{tag}_LatR2Max")
    cmds.connectAttr(eff_rad_plug, f"{md_r2max}.input1X", force=True)
    cmds.connectAttr(eff_rad_plug, f"{md_r2max}.input2X", force=True)
    md_r2scale = cmds.createNode("multiplyDivide", name=f"{tag}_LatR2Scale")
    cmds.connectAttr(f"{md_r2max}.outputX", f"{md_r2scale}.input1X", force=True)
    cmds.setAttr(f"{md_r2scale}.input2X", 2.56)
    sr_lat = cmds.createNode("setRange", name=f"{tag}_LatFadeSR")
    cmds.setAttr(f"{sr_lat}.minX", 1.0); cmds.setAttr(f"{sr_lat}.maxX", 0.0)
    cmds.setAttr(f"{sr_lat}.oldMinX", 0.0)
    cmds.connectAttr(f"{md_r2scale}.outputX", f"{sr_lat}.oldMaxX", force=True)
    cmds.connectAttr(f"{pma_r2}.output1D", f"{sr_lat}.valueX", force=True)

    md_str = cmds.createNode("multiplyDivide", name=f"{tag}_StrMD")
    cmds.connectAttr(f"{clp_dep}.outputR", f"{md_str}.input1X", force=True)
    cmds.connectAttr(f"{ctrl}.SquishStrength", f"{md_str}.input2X", force=True)
    md_lat = cmds.createNode("multiplyDivide", name=f"{tag}_LatMulMD")
    cmds.connectAttr(f"{md_str}.outputX", f"{md_lat}.input1X", force=True)
    cmds.connectAttr(f"{sr_lat}.outValueX", f"{md_lat}.input2X", force=True)
    # Divide by mesh_scale because softMod(relative=True) applies handle delta in mesh local space
    md_unsc = cmds.createNode("multiplyDivide", name=f"{tag}_LocalDispMD")
    cmds.setAttr(f"{md_unsc}.operation", 2)
    cmds.connectAttr(f"{md_lat}.outputX", f"{md_unsc}.input1X", force=True)
    cmds.connectAttr(mesh_scale_plug, f"{md_unsc}.input2X", force=True)
    md_neg = cmds.createNode("multiplyDivide", name=f"{tag}_NegZMD")
    cmds.connectAttr(f"{md_unsc}.outputX", f"{md_neg}.input1X", force=True)
    cmds.setAttr(f"{md_neg}.input2X", -1.0)

    vp_dir = cmds.createNode("vectorProduct", name=f"{tag}_PushWorldVP")
    cmds.setAttr(f"{vp_dir}.operation", 3)
    cmds.setAttr(f"{vp_dir}.input1X", 0.0); cmds.setAttr(f"{vp_dir}.input1Y", 0.0)
    cmds.connectAttr(f"{md_neg}.outputX", f"{vp_dir}.input1Z", force=True)
    cmds.connectAttr(f"{anchor}.worldMatrix[0]", f"{vp_dir}.matrix", force=True)
    cmds.connectAttr(f"{vp_dir}.output", f"{s_hdl}.translate", force=True)

    return [dm_ball, vp_loc, vp_fc, pma_dep, md_cap, clp_dep, md_xy, pma_r2, md_r2max,
            md_r2scale, sr_lat, md_str, md_lat, md_unsc, md_neg, vp_dir]


def create_contact_squish(
    target_mesh: Optional[str] = None,
    zone: str = "chest",
    attach_to: Optional[str] = None,
    radius_cm: float = 6.5,
    prefix: str = "",
) -> str:
    """Create a real-time 60fps skin squish/bulge ball deformer AFTER `skinCluster` and return its controller."""
    raw_pref = _infer_prefix(prefix, target_mesh)
    pref = _safe_name(raw_pref)
    tr, shp = _resolve_target_mesh(target_mesh, raw_pref)
    z_key = _ZONE_ALIASES.get(str(zone or "chest").strip().lower(), "custom")
    rad = max(0.5, min(40.0, float(radius_cm)))

    sys_grp, ref_grp, spc_grp = _ensure_squish_sys_grp(raw_pref, pref)
    tag = _next_squish_tag(pref, z_key)

    zone_bone = _find_zone_bone(z_key, raw_pref) if z_key != "custom" else None
    pref_dir = _ZONE_DEFAULT_NORMAL.get(z_key, (0.0, 0.0, 1.0))
    if attach_to and cmds.objExists(attach_to) and z_key == "custom":
        ref_pos = tuple(float(v) for v in cmds.xform(attach_to, q=True, ws=True, t=True))
    elif zone_bone:
        ref_pos = tuple(float(v) for v in cmds.xform(zone_bone, q=True, ws=True, t=True))
    else:
        bb = cmds.exactWorldBoundingBox(tr)
        ref_pos = (0.5 * (bb[0] + bb[3]), 0.5 * (bb[1] + bb[4]), bb[5])
    surf_pos, n_out = _sample_surface_anchor(shp, ref_pos, pref_dir)
    anchor_rot = _basis_euler_z(n_out)

    # Keep anchor & worldRef under hidden inheritsTransform=0 refs group so anchor stays orthonormal (scale=1)
    anchor = cmds.group(empty=True, name=f"{tag}_Anchor", parent=ref_grp)
    cmds.setAttr(f"{anchor}.inheritsTransform", 0)
    cmds.xform(anchor, ws=True, translation=surf_pos, rotation=anchor_rot)
    w_ref = cmds.group(empty=True, name=f"{tag}_WorldRef", parent=ref_grp)
    cmds.setAttr(f"{w_ref}.inheritsTransform", 0)
    cmds.xform(w_ref, ws=True, translation=surf_pos, rotation=anchor_rot)
    off = cmds.group(empty=True, name=f"{tag}_OFF", parent=spc_grp)
    cmds.setAttr(f"{off}.inheritsTransform", 0)
    cmds.xform(off, ws=True, translation=surf_pos, rotation=anchor_rot)
    rest_off = cmds.group(empty=True, name=f"{tag}_RestOFF", parent=off)
    cmds.setAttr(f"{rest_off}.translate", 0.0, 0.0, rad + 0.25)

    follow_drv = zone_bone if zone_bone else sys_grp
    if zone_bone:
        pc_a = cmds.parentConstraint(zone_bone, anchor, maintainOffset=True)[0]
        cmds.setAttr(f"{pc_a}.interpType", 2)

    ctrl, vis_grp = _make_wire_sphere_ctrl(f"{tag}_CTRL", rad)
    ctrl = cmds.ls(cmds.parent(ctrl, rest_off)[0], long=True)[0]
    cmds.setAttr(f"{ctrl}.translate", 0.0, 0.0, 0.0)
    cmds.setAttr(f"{ctrl}.rotate", 0.0, 0.0, 0.0)
    for attr, nice_n, atype, kw in (
        ("SquishEnable", "压陷开关", "bool", {"defaultValue": True}),
        ("SquishStrength", "压陷强度", "double", {"min": 0.0, "max": 3.0, "defaultValue": 1.0}),
        ("SquishRadius", "压陷半径", "double", {"min": 0.5, "max": 40.0, "defaultValue": rad}),
        ("ShowBall", "显示压陷球", "bool", {"defaultValue": True}),
        ("Space", "跟随空间", "enum", {"enumName": "Bone:World", "defaultValue": 0 if zone_bone else 1}),
    ):
        cmds.addAttr(ctrl, longName=attr, niceName=nice_n, attributeType=atype, keyable=True, **kw)

    # Space switch (Bone vs World) on off group
    pc_spc = cmds.parentConstraint(follow_drv, w_ref, off, name=f"{tag}_SpacePC", maintainOffset=True)[0]
    cmds.setAttr(f"{pc_spc}.interpType", 2)
    wa_list = cmds.parentConstraint(pc_spc, q=True, weightAliasList=True) or []
    spc_nodes: List[str] = []
    for idx_s, wa in enumerate(wa_list[:2]):
        cnd = cmds.createNode("condition", name=f"{tag}_SpaceCnd{idx_s}")
        cmds.setAttr(f"{cnd}.operation", 0)
        cmds.setAttr(f"{cnd}.secondTerm", idx_s)
        cmds.setAttr(f"{cnd}.colorIfTrueR", 1.0)
        cmds.setAttr(f"{cnd}.colorIfFalseR", 0.0)
        cmds.connectAttr(f"{ctrl}.Space", f"{cnd}.firstTerm", force=True)
        cmds.connectAttr(f"{cnd}.outColorR", f"{pc_spc}.{wa}", force=True)
        spc_nodes.append(cnd)

    # Read uniform character global scale from Main / ROOT (NEVER non-uniform cf_s_* body-shape bones!)
    scale_src = _find_char_scale_node(raw_pref, sys_grp)
    dm_sc = cmds.createNode("decomposeMatrix", name=f"{tag}_CharScaleDM")
    cmds.connectAttr(f"{scale_src}.worldMatrix[0]", f"{dm_sc}.inputMatrix", force=True)
    md_er = cmds.createNode("multiplyDivide", name=f"{tag}_EffRadMD")
    cmds.connectAttr(f"{ctrl}.SquishRadius", f"{md_er}.input1X", force=True)
    cmds.connectAttr(f"{dm_sc}.outputScaleX", f"{md_er}.input2X", force=True)
    eff_rad_plug = f"{md_er}.outputX"

    # Separate mesh local-space scale for softMod handle delta compensation
    dm_mesh_sc = cmds.createNode("decomposeMatrix", name=f"{tag}_MeshScaleDM")
    cmds.connectAttr(f"{tr}.worldMatrix[0]", f"{dm_mesh_sc}.inputMatrix", force=True)

    # Keep idle standoff distance scaled with character so global scaling causes zero false penetration
    pma_ro = cmds.createNode("plusMinusAverage", name=f"{tag}_RestOffPMA")
    cmds.connectAttr(eff_rad_plug, f"{pma_ro}.input1D[0]", force=True)
    md_pad = cmds.createNode("multiplyDivide", name=f"{tag}_RestPadMD")
    cmds.setAttr(f"{md_pad}.input1X", 0.25)
    cmds.connectAttr(f"{dm_sc}.outputScaleX", f"{md_pad}.input2X", force=True)
    cmds.connectAttr(f"{md_pad}.outputX", f"{pma_ro}.input1D[1]", force=True)
    cmds.connectAttr(f"{pma_ro}.output1D", f"{rest_off}.translateZ", force=True)

    for ax in ("X", "Y", "Z"):
        cmds.connectAttr(eff_rad_plug, f"{vis_grp}.scale{ax}", force=True)
    cmds.connectAttr(f"{ctrl}.ShowBall", f"{vis_grp}.visibility", force=True)

    sdef, s_hdl = cmds.softMod(shp, falloffMode=0, falloffAroundSelection=0, falloffMasking=0, relative=True, name=f"{tag}_SoftMod")
    # Keep Maya's paired `{tag}_SoftModHandle` name — renaming the handle renames/desyncs `sdef` in Maya 2027!
    s_hdl = cmds.ls(cmds.parent(s_hdl, ref_grp)[0], long=True)[0]
    cmds.setAttr(f"{s_hdl}.inheritsTransform", 0)
    cmds.setAttr(f"{s_hdl}.translate", 0.0, 0.0, 0.0); cmds.setAttr(f"{s_hdl}.rotate", 0.0, 0.0, 0.0)
    for idx, (pos, val) in enumerate(((0.0, 1.0), (0.52, 0.18), (0.76, -0.22), (1.0, 0.0))):
        cmds.setAttr(f"{sdef}.falloffCurve[{idx}].falloffCurve_Position", pos)
        cmds.setAttr(f"{sdef}.falloffCurve[{idx}].falloffCurve_FloatValue", val)
        cmds.setAttr(f"{sdef}.falloffCurve[{idx}].falloffCurve_Interp", 2)
    cmds.connectAttr(f"{ctrl}.SquishEnable", f"{sdef}.envelope", force=True)
    cmds.connectAttr(eff_rad_plug, f"{sdef}.falloffRadius", force=True)

    dg_nodes = _wire_squish_dg(tag, ctrl, anchor, sdef, s_hdl, eff_rad_plug, f"{dm_mesh_sc}.outputScaleX")
    extra_nodes = [w_ref, rest_off, dm_sc, dm_mesh_sc, md_er, pma_ro, md_pad] + spc_nodes
    for nd in [anchor, off, ctrl, vis_grp, sdef, s_hdl] + extra_nodes + dg_nodes:
        _tag_node(nd, pref, tag)
    if attach_to and cmds.objExists(attach_to):
        snap_squish_ball_to_target(ctrl, attach_to)
    return ctrl


def snap_squish_ball_to_target(squish_ctrl: str, target_node: str) -> bool:
    """Snap and parent-constrain `squish_ctrl`'s offset group to any hand, prop, character bone, or plane."""
    if not squish_ctrl or not cmds.objExists(squish_ctrl) or not target_node or not cmds.objExists(target_node):
        return False
    pars = cmds.listRelatives(squish_ctrl, parent=True, fullPath=True) or []
    if not pars:
        return False
    off = pars[0]
    if off.split("|")[-1].endswith("_RestOFF"):
        # Zero auto standoff so the ball center lands directly on target_node
        for c in cmds.listConnections(f"{off}.translateZ", s=True, d=False, plugs=True) or []:
            try:
                cmds.disconnectAttr(c, f"{off}.translateZ")
            except Exception:
                pass
        cmds.setAttr(f"{off}.translate", 0.0, 0.0, 0.0)
        gp = cmds.listRelatives(off, parent=True, fullPath=True) or []
        if gp:
            off = gp[0]
    for old_c in cmds.listConnections(off, s=True, d=False, type="constraint") or []:
        try:
            cmds.delete(old_c)
        except Exception:
            pass
    cmds.xform(off, ws=True, translation=cmds.xform(target_node, q=True, ws=True, t=True))
    cmds.setAttr(f"{squish_ctrl}.translate", 0.0, 0.0, 0.0)
    cmds.setAttr(f"{cmds.parentConstraint(target_node, off, maintainOffset=True)[0]}.interpType", 2)
    return True


def cleanup_contact_squish(prefix: str = "") -> int:
    """Delete all contact squish deformers, handles, controls, and utility nodes for `prefix` (or all)."""
    clean_pref = _safe_name(prefix) if prefix else ""
    to_delete = [
        n for n in cmds.ls(long=True) or []
        if cmds.objExists(n) and cmds.attributeQuery(_SQUISH_TAG_ATTR, node=n, exists=True)
        and (not clean_pref or str(cmds.getAttr(f"{n}.{_SQUISH_TAG_ATTR}") or "").startswith(f"{clean_pref}:"))
    ]
    to_delete.sort(key=lambda n: 0 if cmds.nodeType(n) == "softMod" else (1 if "|" in n else 2))
    deleted = 0
    for node in to_delete:
        if cmds.objExists(node):
            try:
                cmds.delete(node); deleted += 1
            except Exception:
                pass
    return deleted
