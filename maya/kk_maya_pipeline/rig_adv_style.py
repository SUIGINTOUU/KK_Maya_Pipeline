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

from typing import Dict, List, Optional, Tuple

import maya.cmds as cmds

from .materials import sanitize_maya_name


# Maya overrideColor indices matching ADV convention
COL_CENTER = 17  # Yellow
COL_LEFT = 6     # Blue
COL_RIGHT = 13   # Red
COL_SWITCH = 18  # Cyan


def _set_color(node: str, color_idx: int, line_width: float = 2.0, on_top: bool = False) -> None:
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


def _make_circle(name: str, radius: float, normal: Tuple[float, float, float], color: int) -> str:
    crv = cmds.circle(name=name, radius=radius, normal=normal, ch=False)[0]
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


def _wrap_ctrl(ctrl: str, pos: Tuple[float, float, float], rot: Tuple[float, float, float] = (0, 0, 0), parent: Optional[str] = None, with_sdk: bool = False) -> Tuple[str, str, Optional[str]]:
    """Wrap ctrl in OFF (-> optional SDK) -> CTRL matched to world pos/rot so ctrl channels start at 0."""
    short = ctrl.split("|")[-1]
    off = cmds.group(empty=True, name=f"{short}_OFF")
    sdk = None
    if with_sdk:
        sdk = cmds.group(empty=True, name=f"{short}_SDK", parent=off)
        cmds.parent(ctrl, sdk)
    else:
        cmds.parent(ctrl, off)
    cmds.xform(off, ws=True, translation=pos)
    cmds.xform(off, ws=True, rotation=rot)
    if parent:
        off = cmds.ls(cmds.parent(off, parent)[0], long=True)[0]
    else:
        off = cmds.ls(off, long=True)[0]

    if with_sdk:
        sdk = f"{off}|{short}_SDK"
        ctrl_full = f"{sdk}|{short}"
    else:
        ctrl_full = f"{off}|{short}"
    return off, ctrl_full, sdk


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
    drv = cmds.ls(cmds.group(empty=True, name=f"{ctrl.split('|')[-1]}_Drv", parent=ctrl), long=True)[0]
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
) -> None:
    """Add commercial `Global (0..10)` orientation space switch onto FKHead_M / FKShoulder_L / FKShoulder_R.

    0 = follow local parent (Neck / Scapula), 10 = stay aligned with Main/World!
    """
    if not cmds.attributeQuery("Global", node=ctrl, exists=True):
        cmds.addAttr(ctrl, longName="Global", attributeType="double", min=0.0, max=10.0, defaultValue=0.0, keyable=True)

    # Create a space-switch group between ctrl_off and ctrl so ctrl's own channels stay 100% free!
    short = ctrl.split("|")[-1]
    glb_grp = cmds.group(empty=True, name=f"{short}_GlobalSpace", parent=ctrl_off)
    glb_full = f"{ctrl_off}|{glb_grp.split('|')[-1]}"
    cmds.setAttr(f"{glb_full}.translate", 0.0, 0.0, 0.0)
    cmds.setAttr(f"{glb_full}.rotate", 0.0, 0.0, 0.0)
    ctrl_new = cmds.ls(cmds.parent(ctrl, glb_full)[0], long=True)[0]

    oc = cmds.orientConstraint(local_parent, global_ref, glb_full, name=sanitize_maya_name(f"{prefix}_{tag}_glbOC"), maintainOffset=False)[0]
    cmds.setAttr(f"{oc}.interpType", 2)
    w_attrs = cmds.orientConstraint(oc, q=True, weightAliasList=True)

    uc = cmds.createNode("unitConversion", name=sanitize_maya_name(f"{prefix}_{tag}_glbUC"))
    cmds.setAttr(f"{uc}.conversionFactor", 0.1)
    cmds.connectAttr(f"{ctrl_new}.Global", f"{uc}.input", force=True)

    rev = cmds.createNode("reverse", name=sanitize_maya_name(f"{prefix}_{tag}_glbRev"))
    cmds.connectAttr(f"{uc}.output", f"{rev}.inputX", force=True)
    cmds.connectAttr(f"{rev}.outputX", f"{oc}.{w_attrs[0]}", force=True)
    cmds.connectAttr(f"{uc}.output", f"{oc}.{w_attrs[1]}", force=True)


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
            if abs(p[0] - pos[0]) < 2.5 and abs(p[1] - pos[1]) < 9.0 and abs(p[2] - pos[2]) < 9.0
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
        return None

    rig_grp = cmds.ls(cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_ADVStyle_Rig_GRP"), parent=root_group), long=True)[0]

    from .rig_sizing import measure_character_metrics, sample_body_mesh_points
    metrics = measure_character_metrics(bone_name_to_node, geo_group)
    hs = float(metrics.get("h_scale", 1.0))

    # 1. Main Master Controller (Ground Circle — height-adaptive proportions)
    main_raw = _make_arrow_circle(sanitize_maya_name(f"{prefix}_Main"), radius=35.0 * hs, color=COL_CENTER)
    main_ctrl = cmds.ls(cmds.parent(main_raw, rig_grp)[0], long=True)[0]
    cmds.addAttr(main_ctrl, longName="ShowSkeleton", attributeType="bool", defaultValue=False, keyable=True)
    cmds.connectAttr(f"{main_ctrl}.ShowSkeleton", f"{skel_group}.visibility", force=True)

    mech_grp = cmds.ls(cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_RigMech_GRP"), parent=main_ctrl), long=True)[0]
    cmds.setAttr(f"{mech_grp}.visibility", 0)

    # Dedicated BodyCtrls_GRP under Main so Overhead Master `Shenti_Kongzhiqi` toggles body controls cleanly
    # WITHOUT hiding Main, CTRL_Outfit, CTRL_Physics, EyeAim, Face Controls, or Touding_Zongkong!
    body_ctrls_grp = cmds.ls(cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_BodyCtrls_GRP"), parent=main_ctrl), long=True)[0]

    # Scale skeleton uniformly with Main controller
    cmds.scaleConstraint(main_ctrl, skel_group, maintainOffset=True)

    # Parent auxiliary CTRL_Outfit / CTRL_Physics under Main (skip Face, Intimate, Overhead which follow head/hips!)
    for aux in extra_ctrls_to_parent or []:
        if aux and cmds.objExists(aux):
            if any(k in aux for k in ("CTRL_Face", "FaceGUI", "CTRL_Intimate", "Lianbu_Kongzhiqi", "Touding_Zongkong")):
                continue
            try:
                cmds.parent(aux, main_ctrl)
            except Exception:
                pass

    # 2. RootX_M (COG at true pelvis!) + HipSwinger_M + Spine FK Chain
    geo_pts = sample_body_mesh_points(geo_group) if geo_group and cmds.objExists(geo_group) else _sample_geo_points(geo_group)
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

    r_hips = _local_torso_radius(geo_pts, pelvis_pos[1], 12.5, margin=2.8, max_r=16.0)
    rootx_raw = _make_box(sanitize_maya_name(f"{prefix}_RootX_M"), r_hips * 2.0, 4.5, r_hips * 1.5, COL_CENTER)
    _set_color(rootx_raw, COL_CENTER, line_width=2.0, on_top=True)
    _, rootx_ctrl, _ = _wrap_ctrl(rootx_raw, pelvis_pos, (0, 0, 0), parent=body_ctrls_grp)
    _lock_hide(rootx_ctrl, ("sx", "sy", "sz", "v"))
    _constrain_parent(rootx_ctrl, j_hips)

    hip_swinger = None
    if j_waist02:
        w2p = _wpos(j_waist02)
        r_sw = _local_torso_radius(geo_pts, w2p[1], 11.5, margin=2.2, max_r=14.8)
        sw_raw = _make_circle(sanitize_maya_name(f"{prefix}_HipSwinger_M"), r_sw, (0, 1, 0), COL_SWITCH)
        _set_color(sw_raw, COL_SWITCH, line_width=1.8, on_top=True)
        _, hip_swinger, _ = _wrap_ctrl(sw_raw, w2p, _wrot(j_waist02), parent=rootx_ctrl)
        _lock_hide(hip_swinger, ("tx", "ty", "tz", "sx", "sy", "sz", "v"))
        _constrain_orient(hip_swinger, j_waist02)

    # Spine chain: Spine1 -> Spine2 -> Chest (Spine3) -> Neck -> Head (Head gets Global 0..10!)
    spine_specs = [
        (j_sp1, "FKSpine1_M", 12.5, (0, 1, 0), 2.5, 15.5),
        (j_sp2, "FKSpine2_M", 11.5, (0, 1, 0), 2.5, 14.5),
        (j_sp3, "FKChest_M",  13.5, (0, 1, 0), 2.8, 16.5),
        (j_neck, "FKNeck_M",   6.5, (0, 1, 0), 2.0,  8.5),
        (j_head, "FKHead_M",  13.5, (0, 1, 0), 3.0, 16.0),
    ]
    prev_parent = rootx_ctrl
    ctrl_chest = rootx_ctrl
    ctrl_head = rootx_ctrl
    for jnt, label, min_rad, nrm, margin, max_r in spine_specs:
        if not jnt:
            continue
        jp = _wpos(jnt)
        if label == "FKHead_M":
            rad = _local_torso_radius(geo_pts, jp[1] + 9.0, min_rad, margin=margin, band=8.0, max_x=16.0, max_r=max_r)
        else:
            rad = _local_torso_radius(geo_pts, jp[1], min_rad, margin=margin, max_r=max_r)
        crv = _make_circle(sanitize_maya_name(f"{prefix}_{label}"), rad, nrm, COL_CENTER)
        _set_color(crv, COL_CENTER, line_width=2.0, on_top=(label in ("FKHead_M", "FKNeck_M", "FKChest_M", "FKSpine1_M", "FKSpine2_M")))
        if label == "FKHead_M":
            cmds.move(0.0, 10.0, 0.0, f"{crv}.cv[*]", r=True)
        off, ctrl, _ = _wrap_ctrl(crv, jp, _wrot(jnt), parent=prev_parent)
        _lock_hide(ctrl, ("tx", "ty", "tz", "sx", "sy", "sz", "v"))
        if label == "FKHead_M":
            _add_global_space_switch(prefix, "head", ctrl, off, prev_parent, main_ctrl)
            ctrl = cmds.ls(f"*|{sanitize_maya_name(f'{prefix}_{label}')}", long=True)[0]
        _constrain_orient(ctrl, jnt)
        prev_parent = ctrl
        if label == "FKChest_M":
            ctrl_chest = ctrl
        elif label == "FKHead_M":
            ctrl_head = ctrl

    # 3. Arms (Dual IK/FK + Scapula + AutoClavicle + Global on Upper Arm + Pole Vector + Fingers)
    if not cmds.attributeQuery("AutoClavicle", node=main_ctrl, exists=True):
        cmds.addAttr(main_ctrl, longName="AutoClavicle", niceName="抬臂自动带肩", attributeType="double", min=0.0, max=1.0, defaultValue=0.35, keyable=True)
    for side, col, sign_x in (("L", COL_LEFT, 1.0), ("R", COL_RIGHT, -1.0)):
        _build_arm_rig(prefix, side, col, sign_x, bone_name_to_node, ctrl_chest, main_ctrl, body_ctrls_grp, mech_grp, geo_pts)

    # 4. Legs (Dual IK/FK + Pole Vector + Reverse Foot Roll + HeelHeightOffset)
    foot_floor_y = float(metrics.get("foot_floor_y", 0.0))
    if not cmds.attributeQuery("HeelHeightOffset", node=main_ctrl, exists=True):
        cmds.addAttr(main_ctrl, longName="HeelHeightOffset", niceName="鞋跟高度补偿", attributeType="double", min=-5.0, max=15.0, defaultValue=0.0, keyable=True)
    if not cmds.attributeQuery("HeelPitch", node=main_ctrl, exists=True):
        cmds.addAttr(main_ctrl, longName="HeelPitch", niceName="高跟踮脚倾角", attributeType="double", min=-45.0, max=60.0, defaultValue=0.0, keyable=True)
    leg_parent = hip_swinger if hip_swinger else rootx_ctrl
    for side, col, sign_x in (("L", COL_LEFT, 1.0), ("R", COL_RIGHT, -1.0)):
        _build_leg_rig(prefix, side, col, sign_x, bone_name_to_node, leg_parent, main_ctrl, body_ctrls_grp, mech_grp, geo_pts, foot_floor_y=foot_floor_y)

    # 5. Eye Aim Look-At Controller (independent under Main + follows Head -> toggleable separately via Shixian_Kongzhiqi!)
    _build_eye_aim_rig(prefix, bone_name_to_node, ctrl_head, main_ctrl, geo_group=geo_group)
    _wire_limb_twist_drivers(prefix, bone_name_to_node)
    wire_pose_corrective_drivers(prefix, bone_name_to_node, main_ctrl)
    _add_external_targets(prefix)
    if geo_group and cmds.objExists(geo_group):
        try:
            from .auto_skin import upgrade_character_skin_deformation
            upgrade_character_skin_deformation(geo_group, bone_name_to_node, prefix=prefix, main_ctrl=main_ctrl)
        except Exception:
            pass
    return main_ctrl


def _build_arm_rig(
    prefix: str,
    side: str,
    color: int,
    sign_x: float,
    bmap: Dict[str, str],
    ctrl_chest: str,
    main_ctrl: str,
    body_ctrls_grp: str,
    mech_grp: str,
    geo_pts: List[Tuple[float, float, float]],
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
        _set_color(clav_crv, color, line_width=2.5, on_top=True)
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
    _set_color(sw_crv, COL_SWITCH, line_width=2.0, on_top=True)
    _, sw_ctrl, _ = _wrap_ctrl(sw_crv, sw_pos, (0, 0, 0), parent=arm_parent)
    _lock_hide(sw_ctrl, ("tx", "ty", "tz", "rx", "ry", "rz", "sx", "sy", "sz", "v"))
    cmds.addAttr(sw_ctrl, longName="IKFKBlend", attributeType="double", min=0.0, max=1.0, defaultValue=0.0, keyable=True)

    rev = cmds.createNode("reverse", name=sanitize_maya_name(f"{prefix}_armIKFKRev_{side}"))
    cmds.connectAttr(f"{sw_ctrl}.IKFKBlend", f"{rev}.inputX", force=True)

    # FK Chain Controls (sleek commercial radii + draw on top so sleeves never hide them + Global 0..10 on FKShoulder!)
    fk_grp = cmds.ls(cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_FKArm_{side}_GRP"), parent=arm_parent), long=True)[0]
    cmds.connectAttr(f"{rev}.outputX", f"{fk_grp}.visibility", force=True)

    p_fore = _wpos(j_fore)
    p_hand = _wpos(j_hand)
    r_shd = _local_limb_radius(geo_pts, p_arm, 5.5, axis="x", margin=1.8, max_r=7.2)
    r_elb = _local_limb_radius(geo_pts, p_fore, 4.8, axis="x", margin=1.6, max_r=6.2)
    r_wrs = _local_limb_radius(geo_pts, p_hand, 4.2, axis="x", margin=1.5, max_r=5.5)

    shd_rot = _mirror_rot_x180(_wrot(j_arm)) if side == "R" else _wrot(j_arm)
    elb_rot = _mirror_rot_x180(_wrot(j_fore)) if side == "R" else _wrot(j_fore)
    wrs_rot = _mirror_rot_x180(_wrot(j_hand)) if side == "R" else _wrot(j_hand)

    fk_shd_crv = _make_circle(sanitize_maya_name(f"{prefix}_FKShoulder_{side}"), r_shd, (1, 0, 0), color)
    _set_color(fk_shd_crv, color, line_width=2.0, on_top=True)
    fk_shd_off, fk_shd, _ = _wrap_ctrl(fk_shd_crv, p_arm, shd_rot, parent=fk_grp)
    _lock_hide(fk_shd, ("tx", "ty", "tz", "sx", "sy", "sz", "v"))
    _add_global_space_switch(prefix, f"arm_{side}", fk_shd, fk_shd_off, fk_grp, main_ctrl)
    fk_shd = cmds.ls(f"*|{sanitize_maya_name(f'{prefix}_FKShoulder_{side}')}", long=True)[0]

    fk_elb_crv = _make_circle(sanitize_maya_name(f"{prefix}_FKElbow_{side}"), r_elb, (1, 0, 0), color)
    _set_color(fk_elb_crv, color, line_width=1.8, on_top=True)
    _, fk_elb, _ = _wrap_ctrl(fk_elb_crv, p_fore, elb_rot, parent=fk_shd)
    _lock_hide(fk_elb, ("tx", "ty", "tz", "sx", "sy", "sz", "v"))

    fk_wrs_crv = _make_circle(sanitize_maya_name(f"{prefix}_FKWrist_{side}"), r_wrs, (1, 0, 0), color)
    _set_color(fk_wrs_crv, color, line_width=1.8, on_top=True)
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

    ik_arm_sz = 8.0
    ik_arm_crv = _make_box(sanitize_maya_name(f"{prefix}_IKArm_{side}"), ik_arm_sz, ik_arm_sz, ik_arm_sz, color)
    _set_color(ik_arm_crv, color, line_width=2.0, on_top=True)
    _, ik_arm_ctrl, _ = _wrap_ctrl(ik_arm_crv, p_hand, (0, 0, 0), parent=ik_ctrl_grp)
    _lock_hide(ik_arm_ctrl, ("sx", "sy", "sz", "v"))

    pole_pos = (p_fore[0], p_fore[1], p_fore[2] - 42.0)
    pole_crv = _make_diamond(sanitize_maya_name(f"{prefix}_PoleArm_{side}"), 4.0, color)
    _set_color(pole_crv, color, line_width=2.0, on_top=True)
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

    # Blend FK & IK onto Koikatsu deform joints
    fk_shd_drv = _make_drv_socket(fk_shd, j_arm) if side == "R" else fk_shd
    fk_elb_drv = _make_drv_socket(fk_elb, j_fore) if side == "R" else fk_elb
    fk_wrs_drv = _make_drv_socket(fk_wrs, j_hand) if side == "R" else fk_wrs
    for fk_src, ik_src, kk_jnt in ((fk_shd_drv, ik_j_arm, j_arm), (fk_elb_drv, ik_j_fore, j_fore), (fk_wrs_drv, ik_arm_ctrl, j_hand)):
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
            cmds.setAttr(f"{ik_md}.input2Y", 0.20)
            cmds.setAttr(f"{ik_md}.input2Z", 0.30)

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
    _set_color(f_master_crv, color, line_width=2.0, on_top=True)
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
            _set_color(crv, color, line_width=1.5, on_top=True)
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
    rootx_ctrl: str,
    main_ctrl: str,
    body_ctrls_grp: str,
    mech_grp: str,
    geo_pts: List[Tuple[float, float, float]],
    foot_floor_y: float = 0.0,
) -> None:
    j_hip = _find_bone(bmap, f"cf_j_thigh00_{side}", f"cm_j_thigh00_{side}")
    j_knee = _find_bone(bmap, f"cf_j_leg01_{side}", f"cm_j_leg01_{side}")
    j_ankle = _find_bone(bmap, f"cf_j_leg03_{side}", f"cm_j_leg03_{side}", f"cf_j_foot_{side}")
    j_toes = _find_bone(bmap, f"cf_j_toes_{side}", f"cm_j_toes_{side}", f"cf_j_foot_{side}")
    if not (j_hip and j_knee and j_ankle):
        return

    # Switch Control (default 1 = IK for legs; cleanly outside hips/skirt + draw on top!)
    p_hip = _wpos(j_hip)
    p_knee = _wpos(j_knee)
    p_ankle = _wpos(j_ankle)
    sw_crv = _make_diamond(sanitize_maya_name(f"{prefix}_FKIKLeg_{side}"), 3.5, COL_SWITCH)
    _set_color(sw_crv, COL_SWITCH, line_width=2.0, on_top=True)
    _, sw_ctrl, _ = _wrap_ctrl(sw_crv, (p_hip[0] + sign_x * 22.0, p_hip[1] - 4.0, p_hip[2]), (0, 0, 0), parent=rootx_ctrl)
    _lock_hide(sw_ctrl, ("tx", "ty", "tz", "rx", "ry", "rz", "sx", "sy", "sz", "v"))
    cmds.addAttr(sw_ctrl, longName="IKFKBlend", attributeType="double", min=0.0, max=1.0, defaultValue=1.0, keyable=True)

    rev = cmds.createNode("reverse", name=sanitize_maya_name(f"{prefix}_legIKFKRev_{side}"))
    cmds.connectAttr(f"{sw_ctrl}.IKFKBlend", f"{rev}.inputX", force=True)

    # FK Leg Controls (sleek commercial radii + draw on top!)
    fk_grp = cmds.ls(cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_FKLeg_{side}_GRP"), parent=rootx_ctrl), long=True)[0]
    cmds.connectAttr(f"{rev}.outputX", f"{fk_grp}.visibility", force=True)

    r_hip = _local_limb_radius(geo_pts, p_hip, 8.5, axis="y", margin=2.0, max_r=10.5)
    r_knee = _local_limb_radius(geo_pts, p_knee, 6.2, axis="y", margin=1.8, max_r=7.8)
    r_ank = _local_limb_radius(geo_pts, p_ankle, 5.2, axis="y", margin=1.6, max_r=6.8)

    hip_rot = _mirror_rot_x180(_wrot(j_hip)) if side == "R" else _wrot(j_hip)
    knee_rot = _mirror_rot_x180(_wrot(j_knee)) if side == "R" else _wrot(j_knee)
    ank_rot = _mirror_rot_x180(_wrot(j_ankle)) if side == "R" else _wrot(j_ankle)

    fk_hip_crv = _make_circle(sanitize_maya_name(f"{prefix}_FKHip_{side}"), r_hip, (0, 1, 0), color)
    _set_color(fk_hip_crv, color, line_width=1.8, on_top=True)
    _, fk_hip, _ = _wrap_ctrl(fk_hip_crv, p_hip, hip_rot, parent=fk_grp)
    _lock_hide(fk_hip, ("tx", "ty", "tz", "sx", "sy", "sz", "v"))

    fk_knee_crv = _make_circle(sanitize_maya_name(f"{prefix}_FKKnee_{side}"), r_knee, (0, 1, 0), color)
    _set_color(fk_knee_crv, color, line_width=1.8, on_top=True)
    _, fk_knee, _ = _wrap_ctrl(fk_knee_crv, p_knee, knee_rot, parent=fk_hip)
    _lock_hide(fk_knee, ("tx", "ty", "tz", "sx", "sy", "sz", "v"))

    fk_ank_crv = _make_circle(sanitize_maya_name(f"{prefix}_FKAnkle_{side}"), r_ank, (0, 1, 0), color)
    _set_color(fk_ank_crv, color, line_width=1.8, on_top=True)
    _, fk_ank, _ = _wrap_ctrl(fk_ank_crv, p_ankle, ank_rot, parent=fk_knee)
    _lock_hide(fk_ank, ("tx", "ty", "tz", "sx", "sy", "sz", "v"))

    fk_toe = None
    if j_toes and j_toes != j_ankle:
        toe_rot = _mirror_rot_x180(_wrot(j_toes)) if side == "R" else _wrot(j_toes)
        fk_toe_crv = _make_circle(sanitize_maya_name(f"{prefix}_FKToes_{side}"), 7.0, (0, 1, 0), color)
        _set_color(fk_toe_crv, color, line_width=1.8, on_top=True)
        _, fk_toe, _ = _wrap_ctrl(fk_toe_crv, _wpos(j_toes), toe_rot, parent=fk_ank)
        _lock_hide(fk_toe, ("tx", "ty", "tz", "sx", "sy", "sz", "v"))

    # IK Helper Joint Chain (tiny +0.35cm forward knee pre-bend; driven by rootx_ctrl so ZERO DG cycles!)
    ik_chain_grp = cmds.ls(cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_IKLegChain_{side}_GRP"), parent=mech_grp), long=True)[0]
    cmds.xform(ik_chain_grp, ws=True, translation=p_hip)
    cmds.parentConstraint(rootx_ctrl, ik_chain_grp, maintainOffset=True)

    p_knee_bend = (p_knee[0], p_knee[1], p_knee[2] + 0.35)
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
    fw, fh, fl, fcenter = measure_foot_bounds(geo_pts, p_ankle, p_toes, foot_floor_y, 1.0)
    foot_crv = _make_box(sanitize_maya_name(f"{prefix}_IKLeg_{side}"), fw, fh, fl, color)
    _, ik_leg_ctrl, _ = _wrap_ctrl(foot_crv, fcenter, (0, 0, 0), parent=ik_ctrl_grp)
    _lock_hide(ik_leg_ctrl, ("sx", "sy", "sz", "v"))

    cmds.addAttr(ik_leg_ctrl, longName="FootRoll", attributeType="double", min=-60.0, max=90.0, defaultValue=0.0, keyable=True)
    cmds.addAttr(ik_leg_ctrl, longName="ToeTap", attributeType="double", min=-45.0, max=60.0, defaultValue=0.0, keyable=True)
    cmds.addAttr(ik_leg_ctrl, longName="HeelPivot", attributeType="double", min=-60.0, max=60.0, defaultValue=0.0, keyable=True)
    cmds.addAttr(ik_leg_ctrl, longName="HeelHeightOffset", niceName="鞋跟高度补偿", attributeType="double", min=-5.0, max=15.0, defaultValue=0.0, keyable=True)
    cmds.addAttr(ik_leg_ctrl, longName="HeelPitch", niceName="高跟踮脚倾角", attributeType="double", min=-45.0, max=60.0, defaultValue=0.0, keyable=True)

    # Reverse Foot Pivots: ik_leg_ctrl -> heel_piv -> toe_piv -> ball_piv -> heel_adapt -> ankle_drv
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

    pma_hh = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_heelHeightSum_{side}"))
    cmds.connectAttr(f"{ik_leg_ctrl}.HeelHeightOffset", f"{pma_hh}.input1D[0]", force=True)
    if cmds.attributeQuery("HeelHeightOffset", node=main_ctrl, exists=True):
        cmds.connectAttr(f"{main_ctrl}.HeelHeightOffset", f"{pma_hh}.input1D[1]", force=True)
    cmds.connectAttr(f"{pma_hh}.output1D", f"{heel_adapt}.translateY", force=True)

    pma_hp = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_heelPitchSum_{side}"))
    cmds.connectAttr(f"{ik_leg_ctrl}.HeelPitch", f"{pma_hp}.input1D[0]", force=True)
    if cmds.attributeQuery("HeelPitch", node=main_ctrl, exists=True):
        cmds.connectAttr(f"{main_ctrl}.HeelPitch", f"{pma_hp}.input1D[1]", force=True)
    cmds.connectAttr(f"{pma_hp}.output1D", f"{heel_adapt}.rotateX", force=True)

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

    # Wire ToeTap
    md_tap = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_toeTapNeg_{side}"))
    cmds.connectAttr(f"{ik_leg_ctrl}.ToeTap", f"{md_tap}.input1X", force=True)
    cmds.setAttr(f"{md_tap}.input2X", -1.0)
    cmds.connectAttr(f"{md_tap}.outputX", f"{toe_tap_grp}.rotateX", force=True)

    # Knee Pole Vector (+Z in front of knees) with Global / Follow space switch (DEFAULT = Follow!)
    pole_pos = (p_knee[0], p_knee[1], p_knee[2] + 40.0)
    pole_crv = _make_diamond(sanitize_maya_name(f"{prefix}_PoleLeg_{side}"), 3.8, color)
    _set_color(pole_crv, color, line_width=2.0, on_top=True)
    pole_off, pole_ctrl, _ = _wrap_ctrl(pole_crv, pole_pos, (0, 0, 0), parent=ik_ctrl_grp)
    _lock_hide(pole_ctrl, ("rx", "ry", "rz", "sx", "sy", "sz", "v"))

    # Space switch: Follow = 0 (Global -> Main) | 1 (Follow -> IKLeg, default ON!)
    cmds.addAttr(pole_ctrl, longName="Follow", attributeType="enum", enumName="Global:Follow", defaultValue=1, keyable=True)
    pole_short = pole_ctrl.split("|")[-1]
    pole_space = cmds.group(empty=True, name=f"{pole_short}_FollowSpace", parent=pole_off)
    pole_space_full = f"{pole_off}|{pole_space.split('|')[-1]}"
    cmds.setAttr(f"{pole_space_full}.translate", 0.0, 0.0, 0.0)
    cmds.setAttr(f"{pole_space_full}.rotate", 0.0, 0.0, 0.0)
    pole_ctrl = cmds.ls(cmds.parent(pole_ctrl, pole_space_full)[0], long=True)[0]

    pc_pole = cmds.parentConstraint(
        main_ctrl, ik_leg_ctrl, pole_space_full,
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

    # Blend FK & IK onto Koikatsu leg joints
    fk_hip_drv = _make_drv_socket(fk_hip, j_hip) if side == "R" else fk_hip
    fk_knee_drv = _make_drv_socket(fk_knee, j_knee) if side == "R" else fk_knee
    fk_ank_drv = _make_drv_socket(fk_ank, j_ankle) if side == "R" else fk_ank
    pairs = [(fk_hip_drv, ik_j_hip, j_hip), (fk_knee_drv, ik_j_knee, j_knee), (fk_ank_drv, ankle_drv, j_ankle)]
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
    aim_z = max(cl[2], cr[2]) + max(35.0, ipd * 7.2)
    mid = ((cl[0] + cr[0]) * 0.5, (cl[1] + cr[1]) * 0.5, aim_z)

    aim_crv = _make_box(sanitize_maya_name(f"{prefix}_CTRL_EyeAim"), ipd * 2.1, max(3.5, ipd * 0.72), 0.5, COL_CENTER)
    _set_color(aim_crv, COL_CENTER, line_width=1.8, on_top=True)
    # Parent EyeAim_OFF under Main (NOT inside BodyCtrls_GRP) + follow head so Shixian_Kongzhiqi is 100% independent!
    aim_off, aim_ctrl, _ = _wrap_ctrl(aim_crv, mid, (0, 0, 0), parent=main_ctrl)
    _constrain_parent(ctrl_head, aim_off)
    _lock_hide(aim_ctrl, ("rx", "ry", "rz", "sx", "sy", "sz", "v"))

    sub_ctrls: Dict[str, str] = {}
    eye_constraints: Dict[str, str] = {}
    eye_joints = {"L": j_eye_l, "R": j_eye_r}
    for side, j_eye, eye_c, piv_pos, col in (("L", j_eye_l, cl, piv_l, COL_LEFT), ("R", j_eye_r, cr, piv_r, COL_RIGHT)):
        sub_crv = _make_circle(sanitize_maya_name(f"{prefix}_EyeAim_{side}"), 1.8, (0, 0, 1), col)
        _set_color(sub_crv, col, line_width=1.8, on_top=True)
        _, sub_ctrl, _ = _wrap_ctrl(sub_crv, (eye_c[0], eye_c[1], aim_z), (0, 0, 0), parent=aim_ctrl)
        _lock_hide(sub_ctrl, ("rx", "ry", "rz", "sx", "sy", "sz", "v"))
        sub_ctrls[side] = sub_ctrl

        # Fitted eyeball sphere pivot under head -> used in `Bone_3D` fallback mode (weight 0 in `UV_Game`!)
        piv_grp = cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_EyePivot_{side}"), parent=ctrl_head)
        piv_full = f"{ctrl_head}|{piv_grp.split('|')[-1]}"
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
        d_short = j_dst.split("|")[-1]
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


def _wire_limb_twist_drivers(prefix: str, bmap: Dict[str, str]) -> None:
    """Drive cf_d_arm01/02, cf_d_forearm02, cf_d_thigh01/02 with gimbal-free quaternion swing-twist."""
    _ensure_twist_plugins()
    for side in ("L", "R"):
        # Thigh: counter-twist child bones (-0.70, -0.35) so net twist = 30%, 65%, 100%
        j_thigh = _find_bone(bmap, f"cf_j_thigh00_{side}", f"cm_j_thigh00_{side}")
        j_leg = _find_bone(bmap, f"cf_j_leg01_{side}", f"cm_j_leg01_{side}")
        if j_thigh and j_leg:
            p0, p1 = _wpos(j_thigh), _wpos(j_leg)
            ax = (p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2])
            dsts = []
            for d_cand, r in (((f"cf_d_thigh01_{side}", f"cm_d_thigh01_{side}"), -0.70), ((f"cf_d_thigh02_{side}", f"cm_d_thigh02_{side}"), -0.35)):
                jd = _find_bone(bmap, *d_cand)
                if jd:
                    dsts.append((jd, r))
            if dsts:
                _wire_single_limb_swing_twist(prefix, f"thigh_{side}", j_thigh, ax, dsts)

        # Upper Arm: counter-twist child bones (-0.70, -0.35) so net twist = 30%, 65%, 100%
        j_arm = _find_bone(bmap, f"cf_j_arm00_{side}", f"cm_j_arm00_{side}")
        j_fore = _find_bone(bmap, f"cf_j_forearm01_{side}", f"cm_j_forearm01_{side}")
        if j_arm and j_fore:
            p0, p1 = _wpos(j_arm), _wpos(j_fore)
            ax = (p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2])
            dsts = []
            for d_cand, r in (((f"cf_d_arm01_{side}", f"cm_d_arm01_{side}"), -0.70), ((f"cf_d_arm02_{side}", f"cm_d_arm02_{side}"), -0.35)):
                jd = _find_bone(bmap, *d_cand)
                if jd:
                    dsts.append((jd, r))
            if dsts:
                _wire_single_limb_swing_twist(prefix, f"arm_{side}", j_arm, ax, dsts)

        # Forearm: follow-twist sibling (+0.55) from hand relative to forearm axis
        j_hand = _find_bone(bmap, f"cf_j_hand_{side}", f"cm_j_hand_{side}")
        j_f02 = _find_bone(bmap, f"cf_d_forearm02_{side}", f"cm_d_forearm02_{side}")
        if j_hand and j_f02 and j_fore:
            p0, p1 = _wpos(j_fore), _wpos(j_hand)
            ax = (p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2])
            _wire_single_limb_swing_twist(prefix, f"forearm_{side}", j_hand, ax, [(j_f02, 0.55)])


def wire_pose_corrective_drivers(prefix: str, bmap: Dict[str, str], main_ctrl: Optional[str]) -> None:
    """Wire AutoButtCorrective (cf_d_siri01) and AutoKneeElbowCorrective (knee/elbow helper bones)."""
    if not bmap or not main_ctrl or not cmds.objExists(main_ctrl):
        return
    if not cmds.attributeQuery("AutoButtCorrective", node=main_ctrl, exists=True):
        cmds.addAttr(main_ctrl, longName="AutoButtCorrective", niceName="抬腿臀部矫正", attributeType="double", min=0.0, max=1.0, defaultValue=1.0, keyable=True)
    if not cmds.attributeQuery("AutoKneeElbowCorrective", node=main_ctrl, exists=True):
        cmds.addAttr(main_ctrl, longName="AutoKneeElbowCorrective", niceName="膝肘辅助骨矫正", attributeType="double", min=0.0, max=1.0, defaultValue=1.0, keyable=True)

    for side, sign_x in (("L", 1.0), ("R", -1.0)):
        # 1. Buttock auto-lift / follow on cf_d_siri01_{side} (above cf_j_siri so CTRL_Butt & ButtJiggle stay 100% free!)
        j_thigh = _find_bone(bmap, f"cf_j_thigh00_{side}", f"cm_j_thigh00_{side}")
        j_siri_drv = _find_bone(bmap, f"cf_d_siri01_{side}", f"cm_d_siri01_{side}", f"cf_d_siri_{side}", f"cm_d_siri_{side}")
        if j_thigh and j_siri_drv and not cmds.listConnections(f"{j_siri_drv}.rotateX", s=True, d=False):
            try:
                rest_r = cmds.getAttr(f"{j_siri_drv}.rotate")[0]
                rest_t = cmds.getAttr(f"{j_siri_drv}.translate")[0]

                clp_lift = cmds.createNode("clamp", name=sanitize_maya_name(f"{prefix}_buttLiftClp_{side}"))
                cmds.setAttr(f"{clp_lift}.minR", -120.0)
                cmds.setAttr(f"{clp_lift}.maxR", 0.0)
                cmds.connectAttr(f"{j_thigh}.rotateX", f"{clp_lift}.inputR", force=True)

                clp_kick = cmds.createNode("clamp", name=sanitize_maya_name(f"{prefix}_buttKickClp_{side}"))
                cmds.setAttr(f"{clp_kick}.minR", 0.0)
                cmds.setAttr(f"{clp_kick}.maxR", 60.0)
                cmds.connectAttr(f"{j_thigh}.rotateX", f"{clp_kick}.inputR", force=True)

                clp_out = cmds.createNode("clamp", name=sanitize_maya_name(f"{prefix}_buttOutClp_{side}"))
                if sign_x > 0:
                    cmds.setAttr(f"{clp_out}.minR", 0.0)
                    cmds.setAttr(f"{clp_out}.maxR", 90.0)
                else:
                    cmds.setAttr(f"{clp_out}.minR", -90.0)
                    cmds.setAttr(f"{clp_out}.maxR", 0.0)
                cmds.connectAttr(f"{j_thigh}.rotateZ", f"{clp_out}.inputR", force=True)

                # rx = rest_rx + (0.26*lift + 0.12*kick) * AutoButtCorrective
                md_rx1 = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_buttRx1_{side}"))
                cmds.connectAttr(f"{clp_lift}.outputR", f"{md_rx1}.input1X", force=True)
                cmds.setAttr(f"{md_rx1}.input2X", 0.26)
                cmds.connectAttr(f"{clp_kick}.outputR", f"{md_rx1}.input1Y", force=True)
                cmds.setAttr(f"{md_rx1}.input2Y", 0.12)
                cmds.connectAttr(f"{clp_out}.outputR", f"{md_rx1}.input1Z", force=True)
                cmds.setAttr(f"{md_rx1}.input2Z", 0.16)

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

                # translate delta from lift (forward +Z toward lifted thigh)
                md_t = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_buttT_{side}"))
                cmds.connectAttr(f"{clp_lift}.outputR", f"{md_t}.input1Y", force=True)
                cmds.connectAttr(f"{clp_lift}.outputR", f"{md_t}.input1Z", force=True)
                cmds.setAttr(f"{md_t}.input2Y", 0.005)
                cmds.setAttr(f"{md_t}.input2Z", -0.011)
                md_tg = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_buttTGate_{side}"))
                cmds.connectAttr(f"{md_t}.output", f"{md_tg}.input1", force=True)
                cmds.connectAttr(f"{main_ctrl}.AutoButtCorrective", f"{md_tg}.input2Y", force=True)
                cmds.connectAttr(f"{main_ctrl}.AutoButtCorrective", f"{md_tg}.input2Z", force=True)
                pma_t = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_buttTSum_{side}"))
                cmds.setAttr(f"{pma_t}.input3D[0]", rest_t[0], rest_t[1], rest_t[2], type="double3")
                cmds.connectAttr(f"{md_tg}.output", f"{pma_t}.input3D[1]", force=True)
                cmds.connectAttr(f"{pma_t}.output3D", f"{j_siri_drv}.translate", force=True)
            except Exception:
                pass

        # 2. Knee helper bones (cf_d_kneeF, cf_s_kneeB)
        j_knee = _find_bone(bmap, f"cf_j_leg01_{side}", f"cm_j_leg01_{side}")
        j_kf = _find_bone(bmap, f"cf_d_kneeF_{side}", f"cm_d_kneeF_{side}")
        j_kb = _find_bone(bmap, f"cf_s_kneeB_{side}", f"cm_s_kneeB_{side}")
        if j_knee and (j_kf or j_kb):
            try:
                clp_k = cmds.createNode("clamp", name=sanitize_maya_name(f"{prefix}_kneeBendClp_{side}"))
                cmds.setAttr(f"{clp_k}.minR", 0.0)
                cmds.setAttr(f"{clp_k}.maxR", 145.0)
                cmds.connectAttr(f"{j_knee}.rotateX", f"{clp_k}.inputR", force=True)
                md_kg = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_kneeBendGate_{side}"))
                cmds.connectAttr(f"{clp_k}.outputR", f"{md_kg}.input1X", force=True)
                cmds.connectAttr(f"{main_ctrl}.AutoKneeElbowCorrective", f"{md_kg}.input2X", force=True)
                if j_kf and not cmds.listConnections(f"{j_kf}.rotateX", s=True, d=False):
                    rkf = cmds.getAttr(f"{j_kf}.rotate")[0]
                    tkf = cmds.getAttr(f"{j_kf}.translate")[0]
                    md_f = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_kneeF_md_{side}"))
                    cmds.connectAttr(f"{md_kg}.outputX", f"{md_f}.input1X", force=True)
                    cmds.connectAttr(f"{md_kg}.outputX", f"{md_f}.input1Z", force=True)
                    cmds.setAttr(f"{md_f}.input2X", -0.45)
                    cmds.setAttr(f"{md_f}.input2Z", 0.005)
                    pma_kr = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_kneeFR_{side}"))
                    cmds.setAttr(f"{pma_kr}.input1D[0]", rkf[0])
                    cmds.connectAttr(f"{md_f}.outputX", f"{pma_kr}.input1D[1]", force=True)
                    cmds.connectAttr(f"{pma_kr}.output1D", f"{j_kf}.rotateX", force=True)
                    pma_kt = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_kneeFT_{side}"))
                    cmds.setAttr(f"{pma_kt}.input1D[0]", tkf[2])
                    cmds.connectAttr(f"{md_f}.outputZ", f"{pma_kt}.input1D[1]", force=True)
                    cmds.connectAttr(f"{pma_kt}.output1D", f"{j_kf}.translateZ", force=True)
                if j_kb and not cmds.listConnections(f"{j_kb}.translateZ", s=True, d=False):
                    tkb = cmds.getAttr(f"{j_kb}.translate")[0]
                    md_b = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_kneeB_md_{side}"))
                    cmds.connectAttr(f"{md_kg}.outputX", f"{md_b}.input1Y", force=True)
                    cmds.connectAttr(f"{md_kg}.outputX", f"{md_b}.input1Z", force=True)
                    cmds.setAttr(f"{md_b}.input2Y", -0.003)
                    cmds.setAttr(f"{md_b}.input2Z", -0.004)
                    pma_kbt = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_kneeBT_{side}"))
                    cmds.setAttr(f"{pma_kbt}.input3D[0]", tkb[0], tkb[1], tkb[2], type="double3")
                    cmds.connectAttr(f"{md_b}.output", f"{pma_kbt}.input3D[1]", force=True)
                    cmds.connectAttr(f"{pma_kbt}.output3D", f"{j_kb}.translate", force=True)
            except Exception:
                pass

        # 3. Elbow helper bones (cf_s_elbo, cf_s_elboback)
        j_fore = _find_bone(bmap, f"cf_j_forearm01_{side}", f"cm_j_forearm01_{side}")
        j_el = _find_bone(bmap, f"cf_s_elbo_{side}", f"cm_s_elbo_{side}")
        if j_fore and j_el and not cmds.listConnections(f"{j_el}.rotateY", s=True, d=False):
            try:
                clp_e = cmds.createNode("clamp", name=sanitize_maya_name(f"{prefix}_elbBendClp_{side}"))
                if sign_x > 0:
                    cmds.setAttr(f"{clp_e}.minR", -145.0)
                    cmds.setAttr(f"{clp_e}.maxR", 0.0)
                else:
                    cmds.setAttr(f"{clp_e}.minR", 0.0)
                    cmds.setAttr(f"{clp_e}.maxR", 145.0)
                cmds.connectAttr(f"{j_fore}.rotateY", f"{clp_e}.inputR", force=True)
                md_eg = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_elbGate_{side}"))
                cmds.connectAttr(f"{clp_e}.outputR", f"{md_eg}.input1X", force=True)
                cmds.connectAttr(f"{main_ctrl}.AutoKneeElbowCorrective", f"{md_eg}.input2X", force=True)
                md_er = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_elbR_md_{side}"))
                cmds.connectAttr(f"{md_eg}.outputX", f"{md_er}.input1Y", force=True)
                cmds.setAttr(f"{md_er}.input2Y", -0.42)
                rel = cmds.getAttr(f"{j_el}.rotate")[0]
                pma_er = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_elbR_{side}"))
                cmds.setAttr(f"{pma_er}.input1D[0]", rel[1])
                cmds.connectAttr(f"{md_er}.outputY", f"{pma_er}.input1D[1]", force=True)
                cmds.connectAttr(f"{pma_er}.output1D", f"{j_el}.rotateY", force=True)
            except Exception:
                pass


def _add_external_targets(prefix: str) -> None:
    """Wrap IKArm/IKLeg/PoleArm/PoleLeg in ExternalTarget groups + 6-way Space switch."""
    main_c = sanitize_maya_name(f"{prefix}_Main")
    chest_c = sanitize_maya_name(f"{prefix}_FKChest_M")
    pelvis_c = sanitize_maya_name(f"{prefix}_RootX_M")
    head_c = sanitize_maya_name(f"{prefix}_FKHead_M")
    rig_grp = sanitize_maya_name(f"{prefix}_ADVStyle_Rig_GRP")
    world_ref = rig_grp if cmds.objExists(rig_grp) else (main_c if cmds.objExists(main_c) else None)

    for side in ("L", "R"):
        for base in ("IKArm", "IKLeg", "PoleArm", "PoleLeg"):
            ctrl = sanitize_maya_name(f"{prefix}_{base}_{side}")
            if not cmds.objExists(ctrl):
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


def snap_adv_style_fk_ik(prefix: str, limb_side: str) -> bool:
    """Snap FK/IK limbs bidirectionally in place without frame pop (limb_side e.g. 'Arm_L', 'Leg_R')."""
    sw = sanitize_maya_name(f"{prefix}_FKIK{limb_side}")
    if not cmds.objExists(sw) or not cmds.attributeQuery("IKFKBlend", node=sw, exists=True):
        return False
    cur = float(cmds.getAttr(f"{sw}.IKFKBlend"))
    side = limb_side.split("_")[-1]
    if limb_side.startswith("Arm_"):
        fk_s = sanitize_maya_name(f"{prefix}_FKShoulder_{side}")
        fk_e = sanitize_maya_name(f"{prefix}_FKElbow_{side}")
        fk_w = sanitize_maya_name(f"{prefix}_FKWrist_{side}")
        ik_w = sanitize_maya_name(f"{prefix}_IKArm_{side}")
        pole = sanitize_maya_name(f"{prefix}_PoleArm_{side}")
        if cur < 0.5 and cmds.objExists(fk_w) and cmds.objExists(ik_w):
            cmds.xform(ik_w, ws=True, matrix=cmds.xform(fk_w, q=True, ws=True, matrix=True))
            if cmds.objExists(pole) and cmds.objExists(fk_e):
                ep = _wpos(fk_e)
                cmds.xform(pole, ws=True, translation=(ep[0], ep[1], ep[2] - 12.0))
            cmds.setAttr(f"{sw}.IKFKBlend", 1.0)
            return True
        elif cur >= 0.5 and cmds.objExists(fk_s) and cmds.objExists(fk_e) and cmds.objExists(fk_w):
            for fk_c, kk_c in ((fk_s, f"cf_j_arm00_{side}"), (fk_e, f"cf_j_forearm01_{side}"), (fk_w, f"cf_j_hand_{side}")):
                hits = cmds.ls(f"*|{kk_c}", type="joint", long=True) or cmds.ls(f"*{kk_c}", type="joint", long=True) or []
                if hits:
                    rot = cmds.xform(hits[0], q=True, ws=True, rotation=True)
                    cmds.xform(fk_c, ws=True, rotation=rot)
            cmds.setAttr(f"{sw}.IKFKBlend", 0.0)
            return True
    elif limb_side.startswith("Leg_"):
        fk_h = sanitize_maya_name(f"{prefix}_FKHip_{side}")
        fk_k = sanitize_maya_name(f"{prefix}_FKKnee_{side}")
        fk_a = sanitize_maya_name(f"{prefix}_FKAnkle_{side}")
        ik_a = sanitize_maya_name(f"{prefix}_IKLeg_{side}")
        pole = sanitize_maya_name(f"{prefix}_PoleLeg_{side}")
        if cur < 0.5 and cmds.objExists(fk_a) and cmds.objExists(ik_a):
            cmds.xform(ik_a, ws=True, matrix=cmds.xform(fk_a, q=True, ws=True, matrix=True))
            if cmds.objExists(pole) and cmds.objExists(fk_k):
                kp = _wpos(fk_k)
                cmds.xform(pole, ws=True, translation=(kp[0], kp[1], kp[2] + 14.0))
            cmds.setAttr(f"{sw}.IKFKBlend", 1.0)
            return True
        elif cur >= 0.5 and cmds.objExists(fk_h) and cmds.objExists(fk_k) and cmds.objExists(fk_a):
            for fk_c, kk_c in ((fk_h, f"cf_j_thigh00_{side}"), (fk_k, f"cf_j_leg01_{side}"), (fk_a, f"cf_j_leg03_{side}")):
                hits = cmds.ls(f"*|{kk_c}", type="joint", long=True) or cmds.ls(f"*{kk_c}", type="joint", long=True) or []
                if hits:
                    rot = cmds.xform(hits[0], q=True, ws=True, rotation=True)
                    cmds.xform(fk_c, ws=True, rotation=rot)
            cmds.setAttr(f"{sw}.IKFKBlend", 0.0)
            return True
    return False
