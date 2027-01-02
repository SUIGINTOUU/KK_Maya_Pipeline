"""Seamless space-switching, IK/FK matching, world pinning, and FK-legs-to-grounded-IK baker."""
from __future__ import annotations

from typing import Dict, List, Optional, Tuple

import maya.api.OpenMaya as om2
import maya.cmds as cmds

_SPACE_ATTR_CANDIDATES: Tuple[str, ...] = (
    "Space",
    "AttachToHand",
    "FollowAttach",
    "FollowSpace",
    "ParentSpace",
)


def detect_space_attr(ctrl: Optional[str] = None) -> Tuple[str, str, List[str]]:
    """Return `(ctrl_fullpath, attr_name, enum_labels)` for a controller's space-switch enum."""
    node = _first_selected_ctrl(ctrl)
    for cand in _SPACE_ATTR_CANDIDATES:
        if cmds.attributeQuery(cand, node=node, exists=True):
            try:
                if cmds.attributeQuery(cand, node=node, attributeType=True) == "enum":
                    enum_raw = cmds.attributeQuery(cand, node=node, listEnum=True) or []
                    labels = enum_raw[0].split(":") if enum_raw else []
                    return node, cand, labels
            except Exception:
                return node, cand, []
    for ua in cmds.listAttr(node, userDefined=True) or []:
        low = ua.lower()
        if any(k in low for k in ("space", "attach", "follow")):
            try:
                if cmds.attributeQuery(ua, node=node, attributeType=True) == "enum":
                    enum_raw = cmds.attributeQuery(ua, node=node, listEnum=True) or []
                    labels = enum_raw[0].split(":") if enum_raw else []
                    return node, ua, labels
            except Exception:
                continue
    return node, "", []


def _first_selected_ctrl(ctrl: Optional[str]) -> str:
    if ctrl and cmds.objExists(ctrl):
        return (cmds.ls(ctrl, long=True) or [ctrl])[0]
    sel = cmds.ls(selection=True, type="transform", long=True) or []
    if not sel:
        raise RuntimeError("请先选中需要操作的目标控制器。")
    return sel[0]


def _has_unlocked(node: str, attrs: Tuple[str, ...]) -> List[str]:
    return [
        a for a in attrs
        if cmds.attributeQuery(a, node=node, exists=True)
        and cmds.getAttr(f"{node}.{a}", keyable=True)
        and not cmds.getAttr(f"{node}.{a}", lock=True)
    ]


def _set_world_matrix_unlocked(ctrl: str, m_world: List[float]) -> None:
    """Set controller world transform respecting locked translate/rotate channels."""
    t_attrs = _has_unlocked(ctrl, ("translateX", "translateY", "translateZ"))
    r_attrs = _has_unlocked(ctrl, ("rotateX", "rotateY", "rotateZ"))
    tm = om2.MTransformationMatrix(om2.MMatrix(m_world))
    if t_attrs and r_attrs:
        cmds.xform(ctrl, ws=True, matrix=m_world)
    else:
        if t_attrs:
            tv = tm.translation(om2.MSpace.kWorld)
            cmds.xform(ctrl, ws=True, translation=(tv.x, tv.y, tv.z))
        if r_attrs:
            eu = tm.rotation(asQuaternion=False)
            cmds.xform(
                ctrl, ws=True,
                rotation=(om2.MAngle(eu.x).asDegrees(), om2.MAngle(eu.y).asDegrees(), om2.MAngle(eu.z).asDegrees()),
            )


def _key_tr(ctrl: str, t: float) -> None:
    for a in _has_unlocked(ctrl, ("translateX", "translateY", "translateZ", "rotateX", "rotateY", "rotateZ")):
        cmds.setKeyframe(ctrl, attribute=a, time=t)


def switch_space_seamless(
    ctrl: Optional[str] = None,
    space_attr: str = "",
    new_value: int = 0,
    key_before_after: bool = True,
) -> bool:
    """Switch a Space/AttachToHand/FollowAttach enum attribute seamlessly in place with zero world-pose pop."""
    node = _first_selected_ctrl(ctrl)
    resolved_attr = space_attr if (space_attr and cmds.attributeQuery(space_attr, node=node, exists=True)) else ""
    if not resolved_attr:
        _, resolved_attr, _ = detect_space_attr(node)
    if not resolved_attr:
        raise RuntimeError(f"节点 {node.split('|')[-1]} 不存在空间切换属性（如 Space / AttachToHand / FollowAttach）。")

    t_cur = float(cmds.currentTime(q=True))
    m_before = list(cmds.xform(node, q=True, ws=True, matrix=True))

    cmds.undoInfo(openChunk=True, chunkName="KK_SwitchSpaceSeamless")
    try:
        if key_before_after:
            # Key previous frame so interpolation doesn't drift across space switch
            cmds.setKeyframe(node, attribute=resolved_attr, time=t_cur - 1.0)
            _key_tr(node, t_cur - 1.0)

        cmds.setAttr(f"{node}.{resolved_attr}", int(new_value))
        _set_world_matrix_unlocked(node, m_before)

        if key_before_after:
            cmds.setKeyframe(node, attribute=resolved_attr, time=t_cur)
            _key_tr(node, t_cur)
        return True
    finally:
        cmds.undoInfo(closeChunk=True)


def _infer_prefix_from_sel() -> str:
    sel = cmds.ls(selection=True, long=True) or []
    for s in sel:
        for seg in s.split("|"):
            if seg.endswith("_ROOT"):
                return seg[:-5]
    roots = cmds.ls("*_ROOT", type="transform", recursive=True) or []
    if roots:
        return roots[0].split("|")[-1][:-5]
    return ""


def _official_adv_ik_offset(ns: str, side: str, is_arm: bool) -> Tuple[om2.MQuaternion, om2.MVector]:
    """Return invariant (q_rot_off, p_local_off) mapping end-joint pose -> world-aligned IKLeg/IKArm pose.

    Avoids lever-arm translation drift when clamping or translating the ankle:
      q_target = q_end * q_rot_off   (row-vector convention: R_target = R_end * R_off)
      p_target = p_end + p_local_off.rotateBy(q_end)
    """
    ik_c = f"{ns}:{'IKArm' if is_arm else 'IKLeg'}_{side}"
    ikx_j = f"{ns}:{'IKXWrist' if is_arm else 'IKXAnkle'}_{side}"
    if not cmds.objExists(ik_c):
        return om2.MQuaternion(), om2.MVector(0.0, 0.0, 0.0)
    ref_j = ikx_j if cmds.objExists(ikx_j) else f"{ns}:{'FKWrist' if is_arm else 'FKAnkle'}_{side}"
    if not cmds.objExists(ref_j):
        return om2.MQuaternion(), om2.MVector(0.0, 0.0, 0.0)

    tm_ik = om2.MTransformationMatrix(om2.MMatrix(cmds.xform(ik_c, q=True, ws=True, matrix=True)))
    tm_ref = om2.MTransformationMatrix(om2.MMatrix(cmds.xform(ref_j, q=True, ws=True, matrix=True)))
    q_ik = tm_ik.rotation(asQuaternion=True).normal()
    q_ref = tm_ref.rotation(asQuaternion=True).normal()
    # Maya MQuaternion product matches row-vector: q_ref * (q_ref^-1 * q_ik) == q_ik? Wait: verify OpenMaya quat order!
    # In OpenMaya MQuaternion, q_a * q_b applies q_a first, then q_b (same as MMatrix row-vector).
    q_rot_off = (q_ref.inverse() * q_ik).normal()

    p_ik = tm_ik.translation(om2.MSpace.kWorld)
    p_ref = tm_ref.translation(om2.MSpace.kWorld)
    world_gap = p_ik - p_ref
    if world_gap.length() > 0.5:
        ikhs = cmds.listRelatives(ik_c, allDescendents=True, type="ikHandle", fullPath=True) or []
        if ikhs:
            p_ikh = om2.MVector(*cmds.xform(ikhs[0], q=True, ws=True, rp=True))
            world_gap = p_ik - p_ikh
        else:
            world_gap = om2.MVector(0.0, 0.0, 0.0)
    p_local_off = world_gap.rotateBy(q_ref.inverse())
    return q_rot_off, p_local_off


def _compose_world_with_offset(m_end: om2.MMatrix, q_rot_off: om2.MQuaternion, p_local_off: om2.MVector) -> List[float]:
    tm_end = om2.MTransformationMatrix(m_end)
    q_end = tm_end.rotation(asQuaternion=True).normal()
    p_end = tm_end.translation(om2.MSpace.kWorld)
    m_r_tgt = q_end.asMatrix() * q_rot_off.asMatrix()
    p_tgt = p_end + p_local_off.rotateBy(q_end)
    out = list(m_r_tgt)
    out[12], out[13], out[14] = float(p_tgt.x), float(p_tgt.y), float(p_tgt.z)
    out[15] = 1.0
    return out


def _match_official_adv_fk_ik(prefix: str, limb: str, to_ik: bool, keyframe: bool) -> bool:
    """Seamless IK/FK match for Official AdvancedSkeleton rigs ({prefix}_ADV:)."""
    ns = f"{prefix}_ADV"
    if not cmds.namespace(exists=ns):
        return False
    side = limb.split("_")[-1]
    is_arm = limb.startswith("Arm_")
    fkik_c = f"{ns}:FKIK{'Arm' if is_arm else 'Leg'}_{side}"
    if not cmds.objExists(fkik_c) or not cmds.attributeQuery("FKIKBlend", node=fkik_c, exists=True):
        return False

    t_cur = float(cmds.currentTime(q=True))
    cmds.undoInfo(openChunk=True, chunkName="KK_MatchAdvFKIK")
    try:
        if to_ik:
            end_j = f"{ns}:{'FKXWrist' if is_arm else 'FKXAnkle'}_{side}"
            if not cmds.objExists(end_j):
                end_j = f"{ns}:{'FKWrist' if is_arm else 'FKAnkle'}_{side}"
            mid_j = f"{ns}:{'FKXElbow' if is_arm else 'FKXKnee'}_{side}"
            if not cmds.objExists(mid_j):
                mid_j = f"{ns}:{'FKElbow' if is_arm else 'FKKnee'}_{side}"
            top_j = f"{ns}:{'FKXShoulder' if is_arm else 'FKXHip'}_{side}"
            if not cmds.objExists(top_j):
                top_j = f"{ns}:{'FKShoulder' if is_arm else 'FKHip'}_{side}"
            ik_c = f"{ns}:{'IKArm' if is_arm else 'IKLeg'}_{side}"
            pole_c = f"{ns}:{'PoleArm' if is_arm else 'PoleLeg'}_{side}"
            if not (cmds.objExists(end_j) and cmds.objExists(ik_c)):
                return False
            if keyframe:
                cmds.setKeyframe(fkik_c, attribute="FKIKBlend", time=t_cur - 1.0)
                _key_tr(ik_c, t_cur - 1.0)
            q_rot_off, p_loc_off = _official_adv_ik_offset(ns, side, is_arm=is_arm)
            m_end_fk = om2.MMatrix(cmds.xform(end_j, q=True, ws=True, matrix=True))
            _set_world_matrix_unlocked(ik_c, _compose_world_with_offset(m_end_fk, q_rot_off, p_loc_off))
            if cmds.objExists(pole_c) and cmds.objExists(top_j) and cmds.objExists(mid_j):
                from .rig_adv_style import _compute_pole_vector_pos, _wpos
                fb = (0.0, 0.0, -1.0 if is_arm else 1.0)
                pp = _compute_pole_vector_pos(_wpos(top_j), _wpos(mid_j), _wpos(end_j), fb, dist_ratio=1.10, min_dist=20.0)
                cmds.xform(pole_c, ws=True, translation=pp)
                if keyframe:
                    _key_tr(pole_c, t_cur)
            cmds.setAttr(f"{fkik_c}.FKIKBlend", 10.0)
            if keyframe:
                cmds.setKeyframe(fkik_c, attribute="FKIKBlend", time=t_cur)
                _key_tr(ik_c, t_cur)
            return True
        else:
            pairs = (
                ((f"{ns}:FKShoulder_{side}", f"{ns}:IKXShoulder_{side}"), (f"{ns}:FKElbow_{side}", f"{ns}:IKXElbow_{side}"), (f"{ns}:FKWrist_{side}", f"{ns}:IKXWrist_{side}"))
                if is_arm else
                ((f"{ns}:FKHip_{side}", f"{ns}:IKXHip_{side}"), (f"{ns}:FKKnee_{side}", f"{ns}:IKXKnee_{side}"), (f"{ns}:FKAnkle_{side}", f"{ns}:IKXAnkle_{side}"))
            )
            if keyframe:
                cmds.setKeyframe(fkik_c, attribute="FKIKBlend", time=t_cur - 1.0)
            for fkc, ikx in pairs:
                if cmds.objExists(fkc) and cmds.objExists(ikx):
                    if keyframe:
                        _key_tr(fkc, t_cur - 1.0)
                    _set_world_matrix_unlocked(fkc, list(cmds.xform(ikx, q=True, ws=True, matrix=True)))
                    if keyframe:
                        _key_tr(fkc, t_cur)
            cmds.setAttr(f"{fkik_c}.FKIKBlend", 0.0)
            if keyframe:
                cmds.setKeyframe(fkik_c, attribute="FKIKBlend", time=t_cur)
            return True
    finally:
        cmds.undoInfo(closeChunk=True)


def match_ik_fk_seamless(
    prefix: str = "",
    limb: str = "Arm_L",
    to_ik: bool = True,
    keyframe: bool = True,
) -> bool:
    """Seamlessly match & switch IK<->FK for both adv_style and Official ADV rigs."""
    if not prefix:
        prefix = _infer_prefix_from_sel()
    if not prefix:
        raise RuntimeError("未找到角色前缀，请先选中角色控制器或传入 prefix。")

    if cmds.namespace(exists=f"{prefix}_ADV"):
        return _match_official_adv_fk_ik(prefix, limb, to_ik=to_ik, keyframe=keyframe)

    from .rig_adv_style import _find_char_ctrl, _split_ns_prefix, snap_adv_style_fk_ik
    _, bare_prefix = _split_ns_prefix(prefix)
    limb_norm = "Spine_M" if limb in ("Spine", "Spine_M") else limb
    sw = _find_char_ctrl(prefix, f"{bare_prefix}_FKIK{limb_norm}")
    if not sw or not cmds.attributeQuery("IKFKBlend", node=sw, exists=True):
        return False

    t_cur = float(cmds.currentTime(q=True))
    is_spine = limb_norm == "Spine_M"
    side = limb_norm.split("_")[-1]
    is_arm = limb_norm.startswith("Arm_")

    cmds.undoInfo(openChunk=True, chunkName="KK_MatchIKFKSeamless")
    try:
        if is_spine:
            ik_targets = [
                _find_char_ctrl(prefix, f"{bare_prefix}_{base}")
                for base in ("IKSpineHip_M", "IKSpineMid_M", "IKSpineChest_M")
            ]
            fk_targets = [
                _find_char_ctrl(prefix, f"{bare_prefix}_{base}")
                for base in ("RootX_M", "FKSpine1_M", "FKSpine2_M", "FKChest_M")
            ]
        else:
            ik_targets = [
                _find_char_ctrl(prefix, f"{bare_prefix}_{'IKArm' if is_arm else 'IKLeg'}_{side}"),
                _find_char_ctrl(prefix, f"{bare_prefix}_{'PoleArm' if is_arm else 'PoleLeg'}_{side}"),
            ]
            fk_names = ("FKShoulder", "FKElbow", "FKWrist") if is_arm else ("FKHip", "FKKnee", "FKAnkle")
            fk_targets = [_find_char_ctrl(prefix, f"{bare_prefix}_{base}_{side}") for base in fk_names]

        # Lock previous frame (t_cur - 1) before switching so pre-switch animation never drifts
        if keyframe:
            cmds.setKeyframe(sw, attribute="IKFKBlend", time=t_cur - 1.0)
            for n in (ik_targets if to_ik else fk_targets):
                if n:
                    _key_tr(n, t_cur - 1.0)

        # Force starting blend opposite to requested target so snap_adv_style_fk_ik matches requested direction
        if to_ik:
            cmds.setAttr(f"{sw}.IKFKBlend", 0.0)
            ok = snap_adv_style_fk_ik(prefix, limb_norm)
            if ok and keyframe:
                cmds.setKeyframe(sw, attribute="IKFKBlend", time=t_cur)
                for n in ik_targets:
                    if n:
                        _key_tr(n, t_cur)
            return ok
        else:
            cmds.setAttr(f"{sw}.IKFKBlend", 1.0)
            ok = snap_adv_style_fk_ik(prefix, limb_norm)
            if ok and keyframe:
                cmds.setKeyframe(sw, attribute="IKFKBlend", time=t_cur)
                for n in fk_targets:
                    if n:
                        _key_tr(n, t_cur)
            return ok
    finally:
        cmds.undoInfo(closeChunk=True)


def pin_ctrl_world_range(
    ctrl: Optional[str] = None,
    start_frame: Optional[float] = None,
    end_frame: Optional[float] = None,
    target_node: Optional[str] = None,
) -> dict:
    """Pin selected IK hand/foot controller in world space (or to target_node) across [start_frame, end_frame]."""
    node = _first_selected_ctrl(ctrl)
    if start_frame is None:
        start_frame = float(cmds.currentTime(q=True))
    if end_frame is None:
        end_frame = float(cmds.playbackOptions(q=True, maxTime=True))
    sf = int(round(min(start_frame, end_frame)))
    ef = int(round(max(start_frame, end_frame)))
    if ef < sf:
        raise RuntimeError("结束帧不能小于开始帧。")

    orig_t = cmds.currentTime(q=True)
    cmds.undoInfo(openChunk=True, chunkName="KK_PinCtrlWorldRange")
    try:
        cmds.currentTime(sf, edit=True)
        m_pin = list(cmds.xform(node, q=True, ws=True, matrix=True))
        if target_node and cmds.objExists(target_node):
            # Capture initial local offset relative to target_node so pinned contact rides target cleanly
            m_rel = om2.MMatrix(m_pin) * om2.MMatrix(cmds.xform(target_node, q=True, ws=True, matrix=True)).inverse()
            for t in range(sf, ef + 1):
                cmds.currentTime(t, edit=True)
                m_tgt = om2.MMatrix(cmds.xform(target_node, q=True, ws=True, matrix=True))
                _set_world_matrix_unlocked(node, list(m_rel * m_tgt))
                _key_tr(node, t)
        else:
            for t in range(sf, ef + 1):
                cmds.currentTime(t, edit=True)
                _set_world_matrix_unlocked(node, m_pin)
                _key_tr(node, t)

        return {
            "ok": True,
            "ctrl": node.split("|")[-1],
            "range": [sf, ef],
            "target": target_node.split("|")[-1] if target_node else "WORLD",
        }
    finally:
        cmds.currentTime(orig_t, edit=True)
        cmds.undoInfo(closeChunk=True)


def _measure_rest_sole_height(prefix: str, side: str, j_a: str, ik_a: str, is_adv: bool, adv_ns: str) -> Optional[float]:
    """Measure pose-invariant rest ankle-to-sole height (cm) from skinCluster bindPreMatrix or rig rest offset.

    Immune to the current playhead frame being mid-air (jumping/kicking/lying down).
    """
    from .rig_adv_style import _find_char_joint

    kk_ank = _find_char_joint(prefix, f"cf_j_leg03_{side}") or _find_char_joint(prefix, f"cm_j_leg03_{side}")
    if kk_ank and cmds.objExists(kk_ank):
        root_scale = 1.0
        root_g = f"{prefix}_ROOT"
        if cmds.objExists(root_g):
            try:
                tm_r = om2.MTransformationMatrix(om2.MMatrix(cmds.xform(root_g, q=True, ws=True, matrix=True)))
                root_scale = max(0.05, float(tm_r.scale(om2.MSpace.kWorld)[1]))
            except Exception:
                root_scale = 1.0
        for plug in cmds.listConnections(f"{kk_ank}.worldMatrix[0]", s=False, d=True, plugs=True, type="skinCluster") or []:
            try:
                sc_node, attr_part = plug.split(".", 1)
                idx_s = attr_part.split("[")[-1].split("]")[0]
                bpm = cmds.getAttr(f"{sc_node}.bindPreMatrix[{idx_s}]")
                if bpm and len(bpm) == 16:
                    m_bind = om2.MMatrix(bpm).inverse()
                    bind_y = float(m_bind[13]) * root_scale
                    if 1.0 <= bind_y <= 18.0:
                        return bind_y
            except Exception:
                continue

    root_y = 0.0
    for r_cand in (f"{adv_ns}:Main" if is_adv else "", f"{prefix}_Main", f"{prefix}_ROOT"):
        if r_cand and cmds.objExists(r_cand):
            try:
                root_y = float(cmds.xform(r_cand, q=True, ws=True, translation=True)[1])
                break
            except Exception:
                pass
    par_cands = cmds.listRelatives(ik_a, parent=True, fullPath=True) or []
    for p_node in par_cands:
        try:
            py = float(cmds.xform(p_node, q=True, ws=True, translation=True)[1]) - root_y
            if 1.0 <= py <= 18.0:
                return py
        except Exception:
            pass
    return None


def bake_fk_legs_to_grounded_ik(
    prefix: str = "",
    start_frame: Optional[float] = None,
    end_frame: Optional[float] = None,
    floor_y: float = 0.0,
) -> dict:
    """Bake FK leg motion onto grounded anti-sliding IK feet clamped against floor_y (supports adv_style & Official ADV)."""
    if not prefix:
        prefix = _infer_prefix_from_sel()
    if not prefix:
        raise RuntimeError("未找到角色前缀，请先选中角色控制器或传入 prefix。")
    if start_frame is None:
        start_frame = float(cmds.playbackOptions(q=True, minTime=True))
    if end_frame is None:
        end_frame = float(cmds.playbackOptions(q=True, maxTime=True))
    sf = int(round(min(start_frame, end_frame)))
    ef = int(round(max(start_frame, end_frame)))

    from .rig_adv_style import _compute_pole_vector_pos, _find_char_ctrl, _find_char_joint, _wpos
    adv_ns = f"{prefix}_ADV"
    is_adv = cmds.namespace(exists=adv_ns)
    ik_blend_val = 10.0 if is_adv else 1.0

    orig_t = cmds.currentTime(q=True)
    cmds.undoInfo(openChunk=True, chunkName="KK_BakeFKLegsGroundedIK")
    try:
        # Pre-measure rest ankle-to-sole vertical offset so grounded ankle never sinks sole below floor_y
        leg_data: Dict[str, dict] = {}
        for side in ("L", "R"):
            if is_adv:
                j_h = f"{adv_ns}:FKXHip_{side}" if cmds.objExists(f"{adv_ns}:FKXHip_{side}") else (_find_char_joint(prefix, f"cf_j_thigh00_{side}") or _find_char_joint(prefix, f"cm_j_thigh00_{side}"))
                j_k = f"{adv_ns}:FKXKnee_{side}" if cmds.objExists(f"{adv_ns}:FKXKnee_{side}") else (_find_char_joint(prefix, f"cf_j_leg01_{side}") or _find_char_joint(prefix, f"cm_j_leg01_{side}"))
                j_a = f"{adv_ns}:FKXAnkle_{side}" if cmds.objExists(f"{adv_ns}:FKXAnkle_{side}") else (_find_char_joint(prefix, f"cf_j_leg03_{side}") or _find_char_joint(prefix, f"cm_j_leg03_{side}"))
                ik_a = f"{adv_ns}:IKLeg_{side}" if cmds.objExists(f"{adv_ns}:IKLeg_{side}") else None
                pole = f"{adv_ns}:PoleLeg_{side}" if cmds.objExists(f"{adv_ns}:PoleLeg_{side}") else None
                sw = f"{adv_ns}:FKIKLeg_{side}" if cmds.objExists(f"{adv_ns}:FKIKLeg_{side}") else None
                if not (j_h and j_k and j_a and ik_a and sw):
                    continue
                rest_h = _measure_rest_sole_height(prefix, side, j_a, ik_a, is_adv=True, adv_ns=adv_ns)
                q_rot_off, p_loc_off = _official_adv_ik_offset(adv_ns, side, is_arm=False)
            else:
                j_h = _find_char_joint(prefix, f"cf_j_thigh00_{side}") or _find_char_joint(prefix, f"cm_j_thigh00_{side}")
                j_k = _find_char_joint(prefix, f"cf_j_leg01_{side}") or _find_char_joint(prefix, f"cm_j_leg01_{side}")
                j_a = _find_char_joint(prefix, f"cf_j_leg03_{side}") or _find_char_joint(prefix, f"cm_j_leg03_{side}")
                ik_a = _find_char_ctrl(prefix, f"{prefix}_IKLeg_{side}")
                pole = _find_char_ctrl(prefix, f"{prefix}_PoleLeg_{side}")
                sw = _find_char_ctrl(prefix, f"{prefix}_FKIKLeg_{side}")
                if not (j_h and j_k and j_a and ik_a and sw):
                    continue
                ank_drvs = [
                    ch for ch in (cmds.listRelatives(ik_a, allDescendents=True, type="transform", fullPath=True) or [])
                    if ch.split("|")[-1].endswith(f"_ankleDrv_{side}")
                ]
                ikhs = cmds.listRelatives(ik_a, allDescendents=True, type="ikHandle", fullPath=True) or []
                rest_h = _measure_rest_sole_height(prefix, side, j_a, ik_a, is_adv=False, adv_ns=adv_ns)
                if ank_drvs:
                    tm_ik = om2.MTransformationMatrix(om2.MMatrix(cmds.xform(ik_a, q=True, ws=True, matrix=True)))
                    tm_ref = om2.MTransformationMatrix(om2.MMatrix(cmds.xform(ank_drvs[0], q=True, ws=True, matrix=True)))
                    q_ref = tm_ref.rotation(asQuaternion=True).normal()
                    q_rot_off = (q_ref.inverse() * tm_ik.rotation(asQuaternion=True).normal()).normal()
                    p_ref = om2.MVector(*_wpos(ikhs[0])) if ikhs else tm_ref.translation(om2.MSpace.kWorld)
                    p_loc_off = (tm_ik.translation(om2.MSpace.kWorld) - p_ref).rotateBy(q_ref.inverse())
                else:
                    q_rot_off, p_loc_off = om2.MQuaternion(), om2.MVector(0.0, 0.0, 0.0)
            leg_data[side] = {
                "j_h": j_h, "j_k": j_k, "j_a": j_a,
                "ik_a": ik_a, "pole": pole, "sw": sw,
                "q_rot_off": q_rot_off, "p_loc_off": p_loc_off, "rest_h": rest_h,
                "poses": [],
            }

        if not leg_data:
            raise RuntimeError(f"角色 {prefix} 未找到完整的 FK/IK 双腿骨骼与控制器。")

        # Pass 1: sample FK deformed joints across frames
        for t in range(sf, ef + 1):
            cmds.currentTime(t, edit=True)
            for side, ld in leg_data.items():
                ld["poses"].append((
                    t,
                    _wpos(ld["j_h"]),
                    _wpos(ld["j_k"]),
                    _wpos(ld["j_a"]),
                    list(cmds.xform(ld["j_a"], q=True, ws=True, matrix=True)),
                ))

        # Pass 2: drive IK foot (clamped above floor_y + pose-invariant sole_h) + pole vector & key FKIKBlend
        for side, ld in leg_data.items():
            if ld["rest_h"] is not None:
                sole_h = float(ld["rest_h"])
            else:
                min_sampled = min((pa[1] for _, _, _, pa, _ in ld["poses"]), default=float(floor_y) + 7.5)
                est = max(0.0, float(min_sampled) - float(floor_y))
                sole_h = est if est <= 14.0 else 7.5
            min_y_clamp = float(floor_y) + sole_h
            blend_attr = "FKIKBlend" if cmds.attributeQuery("FKIKBlend", node=ld["sw"], exists=True) else "IKFKBlend"
            for t, ph, pk, pa, m_ja in ld["poses"]:
                cmds.currentTime(t, edit=True)
                m_ja_c = om2.MMatrix(m_ja)
                if m_ja_c[13] < min_y_clamp:
                    m_ja_c[13] = min_y_clamp
                m_tgt = _compose_world_with_offset(m_ja_c, ld["q_rot_off"], ld["p_loc_off"])
                _set_world_matrix_unlocked(ld["ik_a"], m_tgt)
                _key_tr(ld["ik_a"], t)
                if ld["pole"]:
                    pp = _compute_pole_vector_pos(ph, pk, pa, (0.0, 0.0, 1.0), dist_ratio=1.10, min_dist=25.0)
                    cmds.xform(ld["pole"], ws=True, translation=pp)
                    _key_tr(ld["pole"], t)
                cmds.setAttr(f"{ld['sw']}.{blend_attr}", ik_blend_val)
                cmds.setKeyframe(ld["sw"], attribute=blend_attr, time=t)

        return {
            "ok": True,
            "prefix": prefix,
            "rig_mode": "official_adv" if is_adv else "adv_style",
            "legs": sorted(leg_data.keys()),
            "range": [sf, ef],
            "floor_y": float(floor_y),
        }
    finally:
        cmds.currentTime(orig_t, edit=True)
        cmds.undoInfo(closeChunk=True)
