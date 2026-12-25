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
    for n in names:
        j = bmap.get(n)
        if j and cmds.objExists(j):
            return j
    return None


def _wpos(node: str) -> Tuple[float, float, float]:
    p = cmds.xform(node, q=True, ws=True, translation=True)
    return (float(p[0]), float(p[1]), float(p[2]))


def _wrot(node: str) -> Tuple[float, float, float]:
    r = cmds.xform(node, q=True, ws=True, rotation=True)
    return (float(r[0]), float(r[1]), float(r[2]))


def _constrain_orient(src: str, dst: str) -> str:
    oc = cmds.orientConstraint(src, dst, maintainOffset=True)[0]
    cmds.setAttr(f"{oc}.interpType", 2)  # Shortest
    return oc


def _constrain_parent(src: str, dst: str) -> str:
    pc = cmds.parentConstraint(src, dst, maintainOffset=True)[0]
    cmds.setAttr(f"{pc}.interpType", 2)  # Shortest
    return pc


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

    oc = cmds.orientConstraint(local_parent, global_ref, glb_full, name=sanitize_maya_name(f"{prefix}_{tag}_glbOC"), maintainOffset=True)[0]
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

    # 1. Main Master Controller (Ground Circle — sleek commercial proportions)
    main_raw = _make_arrow_circle(sanitize_maya_name(f"{prefix}_Main"), radius=35.0, color=COL_CENTER)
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

    # 2. RootX_M (COG) + Spine FK Chain (snug commercial proportions based on body skin only!)
    geo_pts = _sample_geo_points(geo_group)
    hips_pos = _wpos(j_hips)
    r_hips = _local_torso_radius(geo_pts, hips_pos[1], 12.5, margin=2.8, max_r=15.5)
    rootx_raw = _make_box(sanitize_maya_name(f"{prefix}_RootX_M"), r_hips * 2.0, 4.5, r_hips * 1.5, COL_CENTER)
    _set_color(rootx_raw, COL_CENTER, line_width=2.0, on_top=True)
    _, rootx_ctrl, _ = _wrap_ctrl(rootx_raw, hips_pos, (0, 0, 0), parent=body_ctrls_grp)
    _lock_hide(rootx_ctrl, ("sx", "sy", "sz", "v"))
    _constrain_parent(rootx_ctrl, j_hips)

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

    # 3. Arms (Dual IK/FK + Scapula + Global on Upper Arm + Pole Vector + Fingers)
    for side, col, sign_x in (("L", COL_LEFT, 1.0), ("R", COL_RIGHT, -1.0)):
        _build_arm_rig(prefix, side, col, sign_x, bone_name_to_node, ctrl_chest, main_ctrl, body_ctrls_grp, mech_grp, geo_pts)

    # 4. Legs (Dual IK/FK + Pole Vector + Reverse Foot Roll)
    for side, col, sign_x in (("L", COL_LEFT, 1.0), ("R", COL_RIGHT, -1.0)):
        _build_leg_rig(prefix, side, col, sign_x, bone_name_to_node, rootx_ctrl, main_ctrl, body_ctrls_grp, mech_grp, geo_pts)

    # 5. Eye Aim Look-At Controller (independent under Main + follows Head -> toggleable separately via Shixian_Kongzhiqi!)
    _build_eye_aim_rig(prefix, bone_name_to_node, ctrl_head, main_ctrl)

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
    if j_clav:
        clav_p = _wpos(j_clav)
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
        cmds.xform(clav_off, ws=True, rotation=_wrot(j_clav))
        clav_off = cmds.ls(cmds.parent(clav_off, ctrl_chest)[0], long=True)[0]
        clav_ctrl = cmds.ls(cmds.parent(clav_crv, clav_off)[0], long=True)[0]
        cmds.makeIdentity(clav_ctrl, apply=True, translate=True, rotate=True, scale=True)
        cmds.xform(clav_ctrl, ws=True, pivots=clav_p)
        _lock_hide(clav_ctrl, ("tx", "ty", "tz", "sx", "sy", "sz", "v"))
        _constrain_orient(clav_ctrl, j_clav)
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

    fk_shd_crv = _make_circle(sanitize_maya_name(f"{prefix}_FKShoulder_{side}"), r_shd, (1, 0, 0), color)
    _set_color(fk_shd_crv, color, line_width=2.0, on_top=True)
    fk_shd_off, fk_shd, _ = _wrap_ctrl(fk_shd_crv, p_arm, _wrot(j_arm), parent=fk_grp)
    _lock_hide(fk_shd, ("tx", "ty", "tz", "sx", "sy", "sz", "v"))
    _add_global_space_switch(prefix, f"arm_{side}", fk_shd, fk_shd_off, fk_grp, main_ctrl)
    fk_shd = cmds.ls(f"*|{sanitize_maya_name(f'{prefix}_FKShoulder_{side}')}", long=True)[0]

    fk_elb_crv = _make_circle(sanitize_maya_name(f"{prefix}_FKElbow_{side}"), r_elb, (1, 0, 0), color)
    _set_color(fk_elb_crv, color, line_width=1.8, on_top=True)
    _, fk_elb, _ = _wrap_ctrl(fk_elb_crv, p_fore, _wrot(j_fore), parent=fk_shd)
    _lock_hide(fk_elb, ("tx", "ty", "tz", "sx", "sy", "sz", "v"))

    fk_wrs_crv = _make_circle(sanitize_maya_name(f"{prefix}_FKWrist_{side}"), r_wrs, (1, 0, 0), color)
    _set_color(fk_wrs_crv, color, line_width=1.8, on_top=True)
    _, fk_wrs, _ = _wrap_ctrl(fk_wrs_crv, p_hand, _wrot(j_hand), parent=fk_elb)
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
    for fk_src, ik_src, kk_jnt in ((fk_shd, ik_j_arm, j_arm), (fk_elb, ik_j_fore, j_fore), (fk_wrs, ik_arm_ctrl, j_hand)):
        oc = cmds.orientConstraint(fk_src, ik_src, kk_jnt, maintainOffset=True)[0]
        cmds.setAttr(f"{oc}.interpType", 2)
        w_attrs = cmds.orientConstraint(oc, q=True, weightAliasList=True)
        cmds.connectAttr(f"{rev}.outputX", f"{oc}.{w_attrs[0]}", force=True)
        cmds.connectAttr(f"{sw_ctrl}.IKFKBlend", f"{oc}.{w_attrs[1]}", force=True)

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

    # Curl rotation axis: Left (+X hand, palm -Y) curls with -rz; Right (-X hand, palm -Y) curls with +rz
    curl_sign = -sign_x

    for fname, kk_key, spread_mul in finger_specs:
        parent_ctrl = fingers_grp
        for seg in (1, 2, 3):
            jnt = _find_bone(bmap, f"cf_j_{kk_key}0{seg}_{side}", f"cm_j_{kk_key}0{seg}_{side}")
            if not jnt:
                continue
            crv = _make_circle(sanitize_maya_name(f"{prefix}_FK{fname}{seg}_{side}"), 1.8 - seg * 0.2, (1, 0, 0), color)
            _set_color(crv, color, line_width=1.5, on_top=True)
            _, ctrl, sdk = _wrap_ctrl(crv, _wpos(jnt), _wrot(jnt), parent=parent_ctrl, with_sdk=True)
            _lock_hide(ctrl, ("tx", "ty", "tz", "sx", "sy", "sz", "v"))
            _constrain_orient(ctrl, jnt)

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
                cmds.setAttr(f"{md_sp}.input2X", spread_mul * 0.4 * sign_x)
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

    fk_hip_crv = _make_circle(sanitize_maya_name(f"{prefix}_FKHip_{side}"), r_hip, (0, 1, 0), color)
    _set_color(fk_hip_crv, color, line_width=1.8, on_top=True)
    _, fk_hip, _ = _wrap_ctrl(fk_hip_crv, p_hip, _wrot(j_hip), parent=fk_grp)
    _lock_hide(fk_hip, ("tx", "ty", "tz", "sx", "sy", "sz", "v"))

    fk_knee_crv = _make_circle(sanitize_maya_name(f"{prefix}_FKKnee_{side}"), r_knee, (0, 1, 0), color)
    _set_color(fk_knee_crv, color, line_width=1.8, on_top=True)
    _, fk_knee, _ = _wrap_ctrl(fk_knee_crv, p_knee, _wrot(j_knee), parent=fk_hip)
    _lock_hide(fk_knee, ("tx", "ty", "tz", "sx", "sy", "sz", "v"))

    fk_ank_crv = _make_circle(sanitize_maya_name(f"{prefix}_FKAnkle_{side}"), r_ank, (0, 1, 0), color)
    _set_color(fk_ank_crv, color, line_width=1.8, on_top=True)
    _, fk_ank, _ = _wrap_ctrl(fk_ank_crv, p_ankle, _wrot(j_ankle), parent=fk_knee)
    _lock_hide(fk_ank, ("tx", "ty", "tz", "sx", "sy", "sz", "v"))

    fk_toe = None
    if j_toes and j_toes != j_ankle:
        fk_toe_crv = _make_circle(sanitize_maya_name(f"{prefix}_FKToes_{side}"), 7.0, (0, 1, 0), color)
        _set_color(fk_toe_crv, color, line_width=1.8, on_top=True)
        _, fk_toe, _ = _wrap_ctrl(fk_toe_crv, _wpos(j_toes), _wrot(j_toes), parent=fk_ank)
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

    foot_crv = _make_box(sanitize_maya_name(f"{prefix}_IKLeg_{side}"), 11.5, 3.0, 22.0, color)
    _, ik_leg_ctrl, _ = _wrap_ctrl(foot_crv, (p_ankle[0], 0.0, p_ankle[2] + 4.0), (0, 0, 0), parent=ik_ctrl_grp)
    _lock_hide(ik_leg_ctrl, ("sx", "sy", "sz", "v"))

    cmds.addAttr(ik_leg_ctrl, longName="FootRoll", attributeType="double", min=-60.0, max=90.0, defaultValue=0.0, keyable=True)
    cmds.addAttr(ik_leg_ctrl, longName="ToeTap", attributeType="double", min=-45.0, max=60.0, defaultValue=0.0, keyable=True)
    cmds.addAttr(ik_leg_ctrl, longName="HeelPivot", attributeType="double", min=-60.0, max=60.0, defaultValue=0.0, keyable=True)

    # Reverse Foot Pivots: ik_leg_ctrl -> heel_piv -> toe_piv -> ball_piv -> ankle_drv
    heel_piv = cmds.ls(cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_heelPiv_{side}"), parent=ik_leg_ctrl), long=True)[0]
    cmds.xform(heel_piv, ws=True, translation=(p_ankle[0], 0.0, p_ankle[2] - 4.5))

    toe_piv = cmds.ls(cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_toePiv_{side}"), parent=heel_piv), long=True)[0]
    cmds.xform(toe_piv, ws=True, translation=(p_toes[0], 0.0, p_toes[2] + 5.0))

    ball_piv = cmds.ls(cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_ballPiv_{side}"), parent=toe_piv), long=True)[0]
    cmds.xform(ball_piv, ws=True, translation=p_toes)

    ankle_drv = cmds.ls(cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_ankleDrv_{side}"), parent=ball_piv), long=True)[0]
    cmds.xform(ankle_drv, ws=True, translation=p_ankle)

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
    pairs = [(fk_hip, ik_j_hip, j_hip), (fk_knee, ik_j_knee, j_knee), (fk_ank, ankle_drv, j_ankle)]
    if fk_toe and j_toes and j_toes != j_ankle:
        pairs.append((fk_toe, toe_tap_grp, j_toes))

    for fk_src, ik_src, kk_jnt in pairs:
        oc = cmds.orientConstraint(fk_src, ik_src, kk_jnt, maintainOffset=True)[0]
        cmds.setAttr(f"{oc}.interpType", 2)
        w_attrs = cmds.orientConstraint(oc, q=True, weightAliasList=True)
        cmds.connectAttr(f"{rev}.outputX", f"{oc}.{w_attrs[0]}", force=True)
        cmds.connectAttr(f"{sw_ctrl}.IKFKBlend", f"{oc}.{w_attrs[1]}", force=True)


def _find_iris_center(side: str, fallback: Tuple[float, float, float]) -> Tuple[float, float, float]:
    """Locate the actual world center of cf_Ohitomi_L02/R02 iris mesh (for true eyeball sphere pivot!)."""
    for pat in (f"*cf_Ohitomi_{side}*", f"*Ohitomi_{side}*"):
        hits = cmds.ls(pat, type="transform", long=True) or []
        for h in hits:
            shps = [s for s in (cmds.listRelatives(h, shapes=True, type="mesh", fullPath=True) or []) if not cmds.getAttr(f"{s}.intermediateObject")]
            if shps:
                bb = cmds.exactWorldBoundingBox(shps[0])
                return (0.5 * (bb[0] + bb[3]), 0.5 * (bb[1] + bb[4]), 0.5 * (bb[2] + bb[5]))
    return fallback


def _build_eye_aim_rig(prefix: str, bmap: Dict[str, str], ctrl_head: str, main_ctrl: str) -> Optional[str]:
    """Build adaptive anime-eyeball EyeAim rig pivoting behind iris surface so curved iris glides without clipping!"""
    j_eye_l = _find_bone(bmap, "cf_J_hitomi_tx_L", "cm_J_hitomi_tx_L", "cf_J_Eye_rz_L", "cm_J_Eye_rz_L")
    j_eye_r = _find_bone(bmap, "cf_J_hitomi_tx_R", "cm_J_hitomi_tx_R", "cf_J_Eye_rz_R", "cm_J_Eye_rz_R")
    if not (j_eye_l and j_eye_r):
        return None

    cl = _find_iris_center("L", _wpos(j_eye_l))
    cr = _find_iris_center("R", _wpos(j_eye_r))
    # Adaptive virtual eyeball curvature radius based on inter-pupillary distance (~3.2cm for standard KK head!)
    ipd = max(3.5, min(11.0, abs(cl[0] - cr[0])))
    eye_r = max(2.2, min(4.2, ipd * 0.50))
    piv_l = (cl[0], cl[1], cl[2] - eye_r)
    piv_r = (cr[0], cr[1], cr[2] - eye_r)
    aim_z = max(cl[2], cr[2]) + max(35.0, ipd * 7.2)
    mid = ((cl[0] + cr[0]) * 0.5, (cl[1] + cr[1]) * 0.5, aim_z)

    aim_crv = _make_box(sanitize_maya_name(f"{prefix}_CTRL_EyeAim"), ipd * 2.1, max(3.5, ipd * 0.72), 0.5, COL_CENTER)
    _set_color(aim_crv, COL_CENTER, line_width=1.8, on_top=True)
    # Parent EyeAim_OFF under Main (NOT inside BodyCtrls_GRP) + follow head so Shixian_Kongzhiqi is 100% independent!
    aim_off, aim_ctrl, _ = _wrap_ctrl(aim_crv, mid, (0, 0, 0), parent=main_ctrl)
    _constrain_parent(ctrl_head, aim_off)
    _lock_hide(aim_ctrl, ("rx", "ry", "rz", "sx", "sy", "sz", "v"))

    for side, j_eye, eye_c, piv_pos, col in (("L", j_eye_l, cl, piv_l, COL_LEFT), ("R", j_eye_r, cr, piv_r, COL_RIGHT)):
        sub_crv = _make_circle(sanitize_maya_name(f"{prefix}_EyeAim_{side}"), 1.8, (0, 0, 1), col)
        _set_color(sub_crv, col, line_width=1.8, on_top=True)
        _, sub_ctrl, _ = _wrap_ctrl(sub_crv, (eye_c[0], eye_c[1], aim_z), (0, 0, 0), parent=aim_ctrl)
        _lock_hide(sub_ctrl, ("rx", "ry", "rz", "sx", "sy", "sz", "v"))

        # Eyeball sphere pivot under head -> aims straight +Z at sub_ctrl (0.00 deg rest offset!)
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
        # Drive iris bone with parentConstraint from eyeball sphere center -> glides along sclera with ZERO clip!
        pc = cmds.parentConstraint(piv_full, j_eye, name=sanitize_maya_name(f"{prefix}_eyePC_{side}"), maintainOffset=True)[0]
        cmds.setAttr(f"{pc}.interpType", 2)
    return aim_ctrl
