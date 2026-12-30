"""Name-agnostic universal prop & articulated item auto-rigger for Maya 2025."""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple
import math

import maya.cmds as cmds


def _safe_name(name: str) -> str:
    out = "".join(c if (c.isalnum() or c == "_") else "_" for c in str(name))
    return out.strip("_") or "Prop"


def _make_circle_ctrl(name: str, radius: float = 1.0, normal: Tuple[float, float, float] = (0, 1, 0), color_idx: int = 17) -> str:
    ctrl = cmds.circle(name=name, nr=normal, r=max(0.05, radius), ch=False)[0]
    for shp in cmds.listRelatives(ctrl, shapes=True, fullPath=True) or []:
        cmds.setAttr(f"{shp}.overrideEnabled", 1)
        cmds.setAttr(f"{shp}.overrideColor", color_idx)
    return ctrl


def _wrap_offset(node: str, suffix: str = "OFF") -> str:
    short = node.split("|")[-1]
    off = cmds.group(empty=True, name=f"{short}_{suffix}")
    pos = cmds.xform(node, q=True, ws=True, t=True)
    rot = cmds.xform(node, q=True, ws=True, ro=True)
    cmds.xform(off, ws=True, t=pos)
    cmds.xform(off, ws=True, ro=rot)
    parent = cmds.listRelatives(node, parent=True, fullPath=True)
    if parent:
        cmds.parent(off, parent[0])
    cmds.parent(node, off)
    return off


def _snap_to(node: str, target: str) -> None:
    pos = cmds.xform(target, q=True, ws=True, t=True)
    rot = cmds.xform(target, q=True, ws=True, ro=True)
    cmds.xform(node, ws=True, t=pos)
    cmds.xform(node, ws=True, ro=rot)


def _dup_joint_chain(joints: List[str], suffix: str, parent_node: Optional[str] = None) -> List[str]:
    dup_list: List[str] = []
    prev: Optional[str] = parent_node
    for j in joints:
        short = j.split("|")[-1]
        cmds.select(clear=True)
        nj = cmds.joint(name=f"{short}_{suffix}")
        _snap_to(nj, j)
        cmds.makeIdentity(nj, apply=True, r=True, t=False, s=False)
        if prev:
            cmds.parent(nj, prev)
        prev = nj
        dup_list.append(nj)
    return dup_list


def build_spline_ik_fk_chain(
    joints: List[str],
    prefix: str,
    chain_name: str,
    root_group: str,
    ctrl_scale: float = 1.0,
    parent_node: Optional[str] = None,
) -> Dict[str, Any]:
    """Build a hybrid Spline IK (with Stretch) + FK chain on 4+ joints."""
    if len(joints) < 4:
        return {}
    cname = _safe_name(chain_name)
    grp = cmds.group(empty=True, name=f"{prefix}_{cname}_SplineRig_GRP", parent=root_group)
    if parent_node and cmds.objExists(parent_node):
        cmds.parentConstraint(parent_node, grp, maintainOffset=True)

    fk_joints = _dup_joint_chain(joints, f"{cname}_FKJ", grp)
    ik_joints = _dup_joint_chain(joints, f"{cname}_IKJ", grp)

    # FK controls
    fk_ctrls: List[str] = []
    prev_ctrl: Optional[str] = grp
    for i, fj in enumerate(fk_joints):
        ctrl = _make_circle_ctrl(f"{prefix}_{cname}_FK_{i}_CTRL", radius=1.2 * ctrl_scale, normal=(1, 0, 0), color_idx=6)
        _snap_to(ctrl, fj)
        off = _wrap_offset(ctrl, "OFF")
        if prev_ctrl:
            cmds.parent(off, prev_ctrl)
        cmds.orientConstraint(ctrl, fj, maintainOffset=True)
        fk_ctrls.append(ctrl)
        prev_ctrl = ctrl

    # Spline IK
    ik_handle, effector, crv = cmds.ikHandle(
        name=f"{prefix}_{cname}_SplineIK",
        startJoint=ik_joints[0],
        endEffector=ik_joints[-1],
        solver="ikSplineSolver",
        createCurve=True,
        simplifyCurve=False,
    )
    cmds.setAttr(f"{ik_handle}.visibility", 0)
    cmds.setAttr(f"{crv}.visibility", 0)
    cmds.parent(ik_handle, grp)
    cmds.parent(crv, grp)

    # Cluster controls along spline CVs (Start, Mid, End)
    cvs = cmds.ls(f"{crv}.cv[*]", flatten=True) or []
    ik_ctrls: List[str] = []
    if cvs:
        n_cvs = len(cvs)
        buckets = [
            ("Start", cvs[: max(1, n_cvs // 3)]),
            ("Mid", cvs[max(1, n_cvs // 3) : max(2, (2 * n_cvs) // 3)]),
            ("End", cvs[max(2, (2 * n_cvs) // 3) :]),
        ]
        for bname, bcvs in buckets:
            if not bcvs:
                continue
            cl_handle = cmds.cluster(bcvs, name=f"{prefix}_{cname}_CL_{bname}")[1]
            cmds.setAttr(f"{cl_handle}.visibility", 0)
            try:
                from .rig_sizing import measure_chain_seg_length
                seg_r = max(0.5, min(4.0, measure_chain_seg_length(joints) * 0.45)) * ctrl_scale
            except Exception:
                seg_r = 1.6 * ctrl_scale
            ctrl = _make_circle_ctrl(f"{prefix}_{cname}_IK_{bname}_CTRL", radius=seg_r, normal=(0, 1, 0), color_idx=17)
            pos = cmds.xform(cl_handle, q=True, ws=True, rp=True)
            cmds.xform(ctrl, ws=True, t=pos)
            off = _wrap_offset(ctrl, "OFF")
            cmds.parent(off, grp)
            cmds.parent(cl_handle, ctrl)
            ik_ctrls.append(ctrl)

    # Switch & Stretch attribute on first FK/IK master or root
    sw_ctrl = ik_ctrls[0] if ik_ctrls else fk_ctrls[0]
    cmds.addAttr(sw_ctrl, longName="IKFK_Switch", attributeType="double", min=0.0, max=1.0, defaultValue=1.0, keyable=True)
    cmds.addAttr(sw_ctrl, longName="Stretch", attributeType="double", min=0.0, max=1.0, defaultValue=0.0, keyable=True)

    # Stretch via curveInfo (scale-compensated by grp.worldMatrix[0])
    cmds.setAttr(f"{crv}.inheritsTransform", 0)
    ci = cmds.shadingNode("curveInfo", asUtility=True, name=f"{prefix}_{cname}_CI")
    crv_shp = (cmds.listRelatives(crv, shapes=True, fullPath=True) or [crv])[0]
    cmds.connectAttr(f"{crv_shp}.worldSpace[0]", f"{ci}.inputCurve", force=True)
    rest_len = max(1e-4, float(cmds.getAttr(f"{ci}.arcLength")))

    dm_grp = cmds.createNode("decomposeMatrix", name=f"{prefix}_{cname}_GrpDM")
    cmds.connectAttr(f"{grp}.worldMatrix[0]", f"{dm_grp}.inputMatrix", force=True)
    md_norm = cmds.shadingNode("multiplyDivide", asUtility=True, name=f"{prefix}_{cname}_LenNormMD")
    cmds.setAttr(f"{md_norm}.operation", 2)
    cmds.connectAttr(f"{ci}.arcLength", f"{md_norm}.input1X", force=True)
    cmds.connectAttr(f"{dm_grp}.outputScaleX", f"{md_norm}.input2X", force=True)

    md_str = cmds.shadingNode("multiplyDivide", asUtility=True, name=f"{prefix}_{cname}_StretchMD")
    cmds.setAttr(f"{md_str}.operation", 2)
    cmds.connectAttr(f"{md_norm}.outputX", f"{md_str}.input1X", force=True)
    cmds.setAttr(f"{md_str}.input2X", rest_len)

    bl_str = cmds.shadingNode("blendColors", asUtility=True, name=f"{prefix}_{cname}_StretchBL")
    cmds.connectAttr(f"{sw_ctrl}.Stretch", f"{bl_str}.blender", force=True)
    cmds.connectAttr(f"{md_str}.outputX", f"{bl_str}.color1R", force=True)
    cmds.setAttr(f"{bl_str}.color2R", 1.0)

    cmds.addAttr(sw_ctrl, longName="VolumePreserve", attributeType="double", min=0.0, max=1.0, defaultValue=0.0, keyable=True)
    md_vp = cmds.shadingNode("multiplyDivide", asUtility=True, name=f"{prefix}_{cname}_VolPowMD")
    cmds.setAttr(f"{md_vp}.operation", 3)
    cmds.connectAttr(f"{bl_str}.outputR", f"{md_vp}.input1X", force=True)
    cmds.setAttr(f"{md_vp}.input2X", -0.5)
    bl_vp = cmds.shadingNode("blendColors", asUtility=True, name=f"{prefix}_{cname}_VolBL")
    cmds.connectAttr(f"{sw_ctrl}.VolumePreserve", f"{bl_vp}.blender", force=True)
    cmds.connectAttr(f"{md_vp}.outputX", f"{bl_vp}.color1R", force=True)
    cmds.setAttr(f"{bl_vp}.color2R", 1.0)

    for idx_j, ij in enumerate(ik_joints[1:]):
        rest_t = cmds.getAttr(f"{ij}.translate")[0]
        md_t = cmds.shadingNode("multiplyDivide", asUtility=True, name=f"{prefix}_{cname}_StrT_{idx_j}")
        for ax, rv in zip(("X", "Y", "Z"), rest_t):
            cmds.connectAttr(f"{bl_str}.outputR", f"{md_t}.input1{ax}", force=True)
            cmds.setAttr(f"{md_t}.input2{ax}", rv)
        cmds.connectAttr(f"{md_t}.output", f"{ij}.translate", force=True)
        cmds.connectAttr(f"{bl_vp}.outputR", f"{ij}.scaleX", force=True)
        cmds.connectAttr(f"{bl_vp}.outputR", f"{ij}.scaleZ", force=True)

    # End controller Space (Local:World:External) + ExternalTarget + alwaysDrawOnTop
    if ik_ctrls:
        end_c = ik_ctrls[-1]
        try:
            cmds.addAttr(end_c, longName="Space", attributeType="enum", enumName="Local:World:External", defaultValue=0, keyable=True)
            end_par = (cmds.listRelatives(end_c, parent=True, fullPath=True) or [grp])[0]
            m_end = cmds.xform(end_c, q=True, ws=True, matrix=True)
            ext_t = cmds.group(empty=True, name=f"{prefix}_{cname}_End_ExternalTarget", parent=end_par)
            cmds.xform(ext_t, ws=True, matrix=m_end)
            spc_t = cmds.group(empty=True, name=f"{prefix}_{cname}_End_SpaceGRP", parent=end_par)
            cmds.xform(spc_t, ws=True, matrix=m_end)
            cmds.parent(end_c, spc_t)
            root_full = cmds.ls(root_group, long=True)[0]
            ref_grp_short = f"{prefix}_StaticRefs_GRP"
            ref_hits = cmds.ls(f"{root_full}|{ref_grp_short}", long=True) or []
            if ref_hits:
                ref_grp = ref_hits[0]
            else:
                ref_grp = cmds.group(empty=True, name=ref_grp_short, parent=root_full)
                cmds.setAttr(f"{ref_grp}.inheritsTransform", 0)
                cmds.setAttr(f"{ref_grp}.visibility", 0)
            w_loc = cmds.group(empty=True, name=f"{prefix}_{cname}_End_WorldRef", parent=ref_grp)
            cmds.setAttr(f"{w_loc}.inheritsTransform", 0)
            cmds.xform(w_loc, ws=True, matrix=m_end)
            pc_spc = cmds.parentConstraint(grp, w_loc, ext_t, spc_t, name=f"{prefix}_{cname}_EndSpacePC", maintainOffset=True)[0]
            cmds.setAttr(f"{pc_spc}.interpType", 2)
            wa_list = cmds.parentConstraint(pc_spc, q=True, weightAliasList=True) or []
            for idx_s, wa in enumerate(wa_list):
                cnd = cmds.createNode("condition", name=f"{prefix}_{cname}_EndSpcCnd{idx_s}")
                cmds.setAttr(f"{cnd}.operation", 0)
                cmds.setAttr(f"{cnd}.secondTerm", idx_s)
                cmds.setAttr(f"{cnd}.colorIfTrueR", 1.0)
                cmds.setAttr(f"{cnd}.colorIfFalseR", 0.0)
                cmds.connectAttr(f"{end_c}.Space", f"{cnd}.firstTerm", force=True)
                cmds.connectAttr(f"{cnd}.outColorR", f"{pc_spc}.{wa}", force=True)
        except Exception:
            pass
    for c_all in ik_ctrls + fk_ctrls:
        for shp in cmds.listRelatives(c_all, shapes=True, type="nurbsCurve", fullPath=True) or []:
            try:
                cmds.setAttr(f"{shp}.alwaysDrawOnTop", 1)
            except Exception:
                pass

    if len(ik_ctrls) >= 2:
        try:
            cmds.setAttr(f"{ik_handle}.dTwistControlEnable", 1)
            cmds.setAttr(f"{ik_handle}.dWorldUpType", 4)
            cmds.connectAttr(f"{ik_ctrls[0]}.worldMatrix[0]", f"{ik_handle}.dWorldUpMatrix", force=True)
            cmds.connectAttr(f"{ik_ctrls[-1]}.worldMatrix[0]", f"{ik_handle}.dWorldUpMatrixEnd", force=True)
        except Exception:
            pass

    # Blend FK (1.0) & IK (VolumePreserve non-axis scale) directly into original skin joints (avoids scaleConstraint SSC compounding)
    rev = cmds.shadingNode("reverse", asUtility=True, name=f"{prefix}_{cname}_SWRev")
    cmds.connectAttr(f"{sw_ctrl}.IKFK_Switch", f"{rev}.inputX", force=True)
    bl_sc = cmds.shadingNode("blendColors", asUtility=True, name=f"{prefix}_{cname}_VolSWBL")
    cmds.connectAttr(f"{sw_ctrl}.IKFK_Switch", f"{bl_sc}.blender", force=True)
    cmds.connectAttr(f"{bl_vp}.outputR", f"{bl_sc}.color1R", force=True)
    cmds.setAttr(f"{bl_sc}.color2R", 1.0)
    for idx_j, (j, fj, ij) in enumerate(zip(joints, fk_joints, ik_joints)):
        pc = cmds.parentConstraint(fj, ij, j, maintainOffset=True)[0]
        w_attrs = cmds.parentConstraint(pc, q=True, weightAliasList=True) or []
        if len(w_attrs) >= 2:
            cmds.connectAttr(f"{rev}.outputX", f"{pc}.{w_attrs[0]}", force=True)
            cmds.connectAttr(f"{sw_ctrl}.IKFK_Switch", f"{pc}.{w_attrs[1]}", force=True)
        if idx_j == 0:
            continue
        scale_locked = any(cmds.getAttr(f"{j}.{a}", lock=True) for a in ("sx", "sz"))
        scale_driven = any(cmds.listConnections(f"{j}.{a}", s=True, d=False) for a in ("scale", "sx", "sz"))
        if scale_locked or scale_driven:
            continue
        # With SSC=0, applying vp on every joint would compound (vp^k); apply only on joint[1] in that case
        par_ssc = cmds.getAttr(f"{j}.segmentScaleCompensate") if cmds.attributeQuery("segmentScaleCompensate", node=j, exists=True) else True
        if not par_ssc and idx_j > 1:
            continue
        rest_s = cmds.getAttr(f"{j}.scale")[0]
        md_js = cmds.shadingNode("multiplyDivide", asUtility=True, name=f"{prefix}_{cname}_JVol_{idx_j}")
        cmds.connectAttr(f"{bl_sc}.outputR", f"{md_js}.input1X", force=True)
        cmds.connectAttr(f"{bl_sc}.outputR", f"{md_js}.input1Z", force=True)
        cmds.setAttr(f"{md_js}.input2X", float(rest_s[0]))
        cmds.setAttr(f"{md_js}.input2Z", float(rest_s[2]))
        cmds.connectAttr(f"{md_js}.outputX", f"{j}.scaleX", force=True)
        cmds.connectAttr(f"{md_js}.outputZ", f"{j}.scaleZ", force=True)

    for fc in fk_ctrls:
        cmds.connectAttr(f"{rev}.outputX", f"{fc}.visibility", force=True)
    for ic in ik_ctrls[1:]:
        cmds.connectAttr(f"{sw_ctrl}.IKFK_Switch", f"{ic}.visibility", force=True)

    return {"group": grp, "fk_ctrls": fk_ctrls, "ik_ctrls": ik_ctrls, "switch_ctrl": sw_ctrl}


def build_2bone_ik_fk_chain(
    joints: List[str],
    prefix: str,
    chain_name: str,
    root_group: str,
    ctrl_scale: float = 1.0,
    parent_node: Optional[str] = None,
) -> Dict[str, Any]:
    """Build a 2-Bone RP-IK (or 1-Bone SC-IK) + FK chain on 2-3 joints."""
    if len(joints) < 2:
        return {}
    cname = _safe_name(chain_name)
    grp = cmds.group(empty=True, name=f"{prefix}_{cname}_2BoneRig_GRP", parent=root_group)
    if parent_node and cmds.objExists(parent_node):
        cmds.parentConstraint(parent_node, grp, maintainOffset=True)

    fk_joints = _dup_joint_chain(joints, f"{cname}_FKJ", grp)
    ik_joints = _dup_joint_chain(joints, f"{cname}_IKJ", grp)

    fk_ctrls: List[str] = []
    prev_ctrl: Optional[str] = grp
    for i, fj in enumerate(fk_joints):
        ctrl = _make_circle_ctrl(f"{prefix}_{cname}_FK_{i}_CTRL", radius=1.2 * ctrl_scale, normal=(1, 0, 0), color_idx=6)
        _snap_to(ctrl, fj)
        off = _wrap_offset(ctrl, "OFF")
        if prev_ctrl:
            cmds.parent(off, prev_ctrl)
        cmds.orientConstraint(ctrl, fj, maintainOffset=True)
        fk_ctrls.append(ctrl)
        prev_ctrl = ctrl

    solver = "ikRPsolver" if len(ik_joints) >= 3 else "ikSCsolver"
    ik_handle, _ = cmds.ikHandle(
        name=f"{prefix}_{cname}_IK",
        startJoint=ik_joints[0],
        endEffector=ik_joints[-1],
        solver=solver,
    )
    cmds.setAttr(f"{ik_handle}.visibility", 0)
    ik_ctrl = _make_circle_ctrl(f"{prefix}_{cname}_IK_CTRL", radius=1.5 * ctrl_scale, normal=(0, 1, 0), color_idx=17)
    _snap_to(ik_ctrl, ik_joints[-1])
    ik_off = _wrap_offset(ik_ctrl, "OFF")
    cmds.parent(ik_off, grp)
    cmds.parent(ik_handle, ik_ctrl)

    ik_ctrls = [ik_ctrl]
    if solver == "ikRPsolver" and len(ik_joints) >= 3:
        pv_ctrl = _make_circle_ctrl(f"{prefix}_{cname}_PV_CTRL", radius=0.8 * ctrl_scale, normal=(0, 0, 1), color_idx=13)
        p0 = cmds.xform(ik_joints[0], q=True, ws=True, t=True)
        p1 = cmds.xform(ik_joints[1], q=True, ws=True, t=True)
        p2 = cmds.xform(ik_joints[2], q=True, ws=True, t=True)
        v02 = (p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2])
        len02_sq = v02[0] ** 2 + v02[1] ** 2 + v02[2] ** 2
        if len02_sq > 1e-6:
            t_proj = ((p1[0] - p0[0]) * v02[0] + (p1[1] - p0[1]) * v02[1] + (p1[2] - p0[2]) * v02[2]) / len02_sq
            proj = (p0[0] + v02[0] * t_proj, p0[1] + v02[1] * t_proj, p0[2] + v02[2] * t_proj)
            pv_vec = (p1[0] - proj[0], p1[1] - proj[1], p1[2] - proj[2])
            pv_len = math.sqrt(pv_vec[0] ** 2 + pv_vec[1] ** 2 + pv_vec[2] ** 2)
            pv_dir = (pv_vec[0] / pv_len, pv_vec[1] / pv_len, pv_vec[2] / pv_len) if pv_len > 1e-4 else (0.0, 0.0, 1.0)
        else:
            pv_dir = (0.0, 0.0, 1.0)
        dist = max(4.0, math.sqrt(len02_sq) * 0.6) * ctrl_scale
        cmds.xform(pv_ctrl, ws=True, t=(p1[0] + pv_dir[0] * dist, p1[1] + pv_dir[1] * dist, p1[2] + pv_dir[2] * dist))
        pv_off = _wrap_offset(pv_ctrl, "OFF")
        cmds.parent(pv_off, grp)
        cmds.poleVectorConstraint(pv_ctrl, ik_handle)
        ik_ctrls.append(pv_ctrl)

    cmds.addAttr(ik_ctrl, longName="IKFK_Switch", attributeType="double", min=0.0, max=1.0, defaultValue=1.0, keyable=True)
    rev = cmds.shadingNode("reverse", asUtility=True, name=f"{prefix}_{cname}_SWRev")
    cmds.connectAttr(f"{ik_ctrl}.IKFK_Switch", f"{rev}.inputX", force=True)

    for j, fj, ij in zip(joints, fk_joints, ik_joints):
        pc = cmds.parentConstraint(fj, ij, j, maintainOffset=True)[0]
        w_attrs = cmds.parentConstraint(pc, q=True, weightAliasList=True) or []
        if len(w_attrs) >= 2:
            cmds.connectAttr(f"{rev}.outputX", f"{pc}.{w_attrs[0]}", force=True)
            cmds.connectAttr(f"{ik_ctrl}.IKFK_Switch", f"{pc}.{w_attrs[1]}", force=True)

    for fc in fk_ctrls:
        cmds.connectAttr(f"{rev}.outputX", f"{fc}.visibility", force=True)

    return {"group": grp, "fk_ctrls": fk_ctrls, "ik_ctrls": ik_ctrls, "switch_ctrl": ik_ctrl}


def build_universal_prop_rig(
    joint_nodes: List[str],
    bs_nodes: Optional[List[str]],
    prefix: str,
    root_group: str,
    ctrl_scale: float = 1.0,
    geo_group: Optional[str] = None,
) -> Dict[str, Any]:
    """Name-agnostic topology decomposition & auto-rigging for any Koikatsu prop."""
    rig_grp = cmds.group(empty=True, name=f"{prefix}_PropRig_GRP", parent=root_group)
    master = _make_circle_ctrl(f"{prefix}_Prop_Master_CTRL", radius=6.0 * ctrl_scale, normal=(0, 1, 0), color_idx=17)
    sub = _make_circle_ctrl(f"{prefix}_Prop_Sub_CTRL", radius=4.5 * ctrl_scale, normal=(0, 1, 0), color_idx=18)
    cmds.parent(sub, master)
    cmds.parent(master, rig_grp)
    _wrap_offset(master, "OFF")

    valid_joints = [cmds.ls(j, long=True)[0] for j in joint_nodes if cmds.objExists(j) and cmds.nodeType(j) == "joint"]
    joint_set = set(valid_joints)

    # Find root joints (parents not in joint_set)
    roots: List[str] = []
    children_map: Dict[str, List[str]] = {j: [] for j in valid_joints}
    for j in valid_joints:
        p = (cmds.listRelatives(j, parent=True, fullPath=True) or [None])[0]
        if p and p in joint_set:
            children_map[p].append(j)
        else:
            roots.append(j)

    # Decompose into maximal unbranched chains
    chains: List[Tuple[Optional[str], List[str]]] = []

    def _walk(start_j: str, parent_j: Optional[str]) -> None:
        cur = start_j
        seg = [cur]
        while len(children_map.get(cur, [])) == 1:
            nxt = children_map[cur][0]
            seg.append(nxt)
            cur = nxt
        chains.append((parent_j, seg))
        for ch in children_map.get(cur, []):
            _walk(ch, cur)

    for r in roots:
        _walk(r, None)

    ik_chains: List[Dict[str, Any]] = []
    fk_ctrls: List[str] = []
    if not valid_joints and geo_group and cmds.objExists(geo_group):
        cmds.parentConstraint(sub, geo_group, maintainOffset=True)
        cmds.scaleConstraint(sub, geo_group, maintainOffset=True)
    for idx, (p_joint, seg) in enumerate(chains):
        cname = f"Chain{idx}_{_safe_name(seg[0].split('|')[-1])}"
        parent_drv = p_joint if p_joint else sub
        if len(seg) >= 4:
            ch = build_spline_ik_fk_chain(seg, prefix, cname, rig_grp, ctrl_scale, parent_drv)
            if ch.get("group") and not p_joint:
                cmds.scaleConstraint(sub, ch["group"], maintainOffset=True)
            ik_chains.append(ch)
        elif len(seg) >= 2:
            ch = build_2bone_ik_fk_chain(seg, prefix, cname, rig_grp, ctrl_scale, parent_drv)
            if ch.get("group") and not p_joint:
                cmds.scaleConstraint(sub, ch["group"], maintainOffset=True)
            ik_chains.append(ch)
        else:
            j = seg[0]
            ctrl = _make_circle_ctrl(f"{prefix}_{cname}_CTRL", radius=1.2 * ctrl_scale, normal=(0, 1, 0), color_idx=14)
            _snap_to(ctrl, j)
            off = _wrap_offset(ctrl, "OFF")
            cmds.parent(off, rig_grp)
            if parent_drv and cmds.objExists(parent_drv):
                cmds.parentConstraint(parent_drv, off, maintainOffset=True)
            cmds.parentConstraint(ctrl, j, maintainOffset=True)
            fk_ctrls.append(ctrl)

    # Expose BlendShape targets on Master CTRL
    bs_attrs: List[str] = []
    seen_attrs = set()
    for bs in bs_nodes or []:
        if not cmds.objExists(bs):
            continue
        aliases = cmds.aliasAttr(bs, q=True) or []
        targets = [aliases[i] for i in range(0, len(aliases), 2)]
        for tgt in targets:
            attr_name = _safe_name(f"BS_{tgt}")
            if attr_name in seen_attrs:
                continue
            seen_attrs.add(attr_name)
            try:
                cmds.addAttr(master, longName=attr_name, attributeType="double", min=0.0, max=1.0, defaultValue=0.0, keyable=True)
                cmds.connectAttr(f"{master}.{attr_name}", f"{bs}.{tgt}", force=True)
                bs_attrs.append(attr_name)
            except Exception:
                pass

    return {
        "rig_group": rig_grp,
        "master_ctrl": master,
        "sub_ctrl": sub,
        "ik_chains": ik_chains,
        "fk_ctrls": fk_ctrls,
        "blendshape_attrs": bs_attrs,
    }
