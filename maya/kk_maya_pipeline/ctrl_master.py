"""Overhead Pinyin Master Controller, Breathing Rig, 60fps Proxy Cage, and Asset Publisher."""
from __future__ import annotations

import os
from typing import Dict, List, Optional

import maya.cmds as cmds

from .materials import sanitize_maya_name
from .rig_sizing import (
    _add_template_label,
    _add_viewport_nameplate,
    _set_color,
    measure_character_metrics,
    tag_char_display_name,
)


def _connect_vis_safe(src_plug: str, node: Optional[str]) -> bool:
    if not node or not cmds.objExists(node):
        return False
    try:
        cmds.setAttr(f"{node}.visibility", lock=False)
        cmds.connectAttr(src_plug, f"{node}.visibility", force=True)
        return True
    except Exception:
        return False


def _connect_shapes_vis_safe(src_plug: str, transform_nodes: List[str]) -> int:
    count = 0
    for tr in transform_nodes:
        if not tr or not cmds.objExists(tr):
            continue
        for shp in cmds.listRelatives(tr, shapes=True, type="nurbsCurve", fullPath=True) or []:
            if _connect_vis_safe(src_plug, shp):
                count += 1
    return count


def _wire_controller_xray_toggle(ctrl: str, roots_to_scan: List[Optional[str]]) -> int:
    """Disable alwaysDrawOnTop by default on every nurbsCurve shape and wire to Kongzhiqi_Toushi."""
    src_plug = f"{ctrl}.Kongzhiqi_Toushi"
    seen: set = set()
    wired = 0
    for node in roots_to_scan:
        if not node or not cmds.objExists(node):
            continue
        shapes = list(cmds.listRelatives(node, shapes=True, type="nurbsCurve", fullPath=True) or [])
        shapes.extend(cmds.listRelatives(node, allDescendents=True, type="nurbsCurve", fullPath=True) or [])
        for shp in shapes:
            if shp in seen:
                continue
            seen.add(shp)
            try:
                if cmds.attributeQuery("intermediateObject", node=shp, exists=True) and cmds.getAttr(f"{shp}.intermediateObject"):
                    continue
                if not cmds.attributeQuery("alwaysDrawOnTop", node=shp, exists=True):
                    continue
                if cmds.getAttr(f"{shp}.alwaysDrawOnTop", lock=True):
                    continue
                cmds.setAttr(f"{shp}.alwaysDrawOnTop", False)
                cmds.connectAttr(src_plug, f"{shp}.alwaysDrawOnTop", force=True)
                wired += 1
            except Exception:
                pass
    return wired


def build_overhead_master_controller(
    prefix: str,
    root_group: str,
    geo_group: str,
    skel_group: str,
    bone_name_to_node: Optional[Dict[str, str]] = None,
    rig_main: Optional[str] = None,
    rig_type: str = "",
    outfit_ctrl: Optional[str] = None,
    face_ctrl: Optional[str] = None,
    face_board_off: Optional[str] = None,
    on_face_grp: Optional[str] = None,
    intimate_ctrl: Optional[str] = None,
    physics_ctrl: Optional[str] = None,
    geo_layers: Optional[List[str]] = None,
    jnt_layer: Optional[str] = None,
    char_name: str = "",
) -> str:
    """Build Commercial Overhead Master Controller (`*_Touding_Zongkong`) with Chinese niceNames & namespace isolation."""
    metrics = measure_character_metrics(bone_name_to_node, geo_group)
    hs = metrics["h_scale"]
    bmap = bone_name_to_node or {}
    head_jnt = bmap.get("cf_j_head") or bmap.get("cm_j_head") or bmap.get("Head") or bmap.get("head")

    off_name = sanitize_maya_name(f"{prefix}_Touding_Zongkong_OFF")
    off = cmds.ls(cmds.group(empty=True, name=off_name, parent=root_group), long=True)[0]

    hover_y = metrics["head_top_y"] + 13.0 * hs
    hover_x, hover_z = 0.0, 0.0
    if head_jnt and cmds.objExists(head_jnt):
        hp = cmds.xform(head_jnt, q=True, ws=True, translation=True)
        hover_x, hover_z = float(hp[0]), float(hp[2])
    cmds.xform(off, ws=True, translation=(hover_x, hover_y, hover_z))

    if head_jnt and cmds.objExists(head_jnt):
        try:
            cmds.pointConstraint(head_jnt, off, name=sanitize_maya_name(f"{prefix}_toudingPtC"), maintainOffset=True)
        except Exception:
            pass
    if rig_main and cmds.objExists(rig_main):
        try:
            orient_src = rig_main
            inner_short = sanitize_maya_name(f"{prefix}_Main_Inner")
            inner_hits = cmds.ls(inner_short, f"*:{inner_short}", type="transform", long=True) or []
            if inner_hits:
                rig_root = rig_main.split("|")[1] if "|" in rig_main else ""
                for ih in inner_hits:
                    if not rig_root or (ih.split("|")[1] if "|" in ih else "") == rig_root:
                        orient_src = ih
                        break
            oc = cmds.orientConstraint(orient_src, off, name=sanitize_maya_name(f"{prefix}_toudingOrC"), maintainOffset=True)[0]
            cmds.setAttr(f"{oc}.interpType", 2)
        except Exception:
            pass

    ctrl_name = sanitize_maya_name(f"{prefix}_Touding_Zongkong")
    r_outer = 9.5 * hs
    r_inner = 4.2 * hs
    outer_ring = cmds.circle(name=ctrl_name, normal=(0, 1, 0), radius=r_outer, ch=False)[0]
    star_pts = [
        (0.0, 0.0, r_outer), (r_inner * 0.45, 0.0, r_inner * 0.45),
        (r_outer, 0.0, 0.0), (r_inner * 0.45, 0.0, -r_inner * 0.45),
        (0.0, 0.0, -r_outer), (-r_inner * 0.45, 0.0, -r_inner * 0.45),
        (-r_outer, 0.0, 0.0), (-r_inner * 0.45, 0.0, r_inner * 0.45),
        (0.0, 0.0, r_outer),
    ]
    star_crv = cmds.curve(degree=1, point=star_pts, name=ctrl_name + "_star")
    star_shp = cmds.listRelatives(star_crv, shapes=True, fullPath=True)[0]
    cmds.parent(star_shp, outer_ring, shape=True, relative=True)
    cmds.delete(star_crv)

    _set_color(outer_ring, 17, line_width=2.4, on_top=False)
    ctrl = cmds.ls(cmds.parent(outer_ring, off)[0], long=True)[0]
    cmds.setAttr(f"{ctrl}.translate", 0.0, 0.0, 0.0)
    cmds.setAttr(f"{ctrl}.rotate", 0.0, 0.0, 0.0)
    for a in ("tx", "ty", "tz", "rx", "ry", "rz", "sx", "sy", "sz", "v"):
        cmds.setAttr(f"{ctrl}.{a}", lock=True, keyable=False, channelBox=False)

    disp_name = char_name or prefix
    tag_char_display_name(ctrl, disp_name)
    _add_template_label("TOUDING ZONGKONG", (0.0, 2.2 * hs, 0.0), 0.48 * hs, ctrl, f"{prefix}_toudingLbl")
    _add_viewport_nameplate(disp_name, (0.0, 5.2 * hs, 0.0), ctrl, f"{prefix}_nameplate")

    def _add_divider(attr_name: str, nice_n: str, label: str) -> None:
        cmds.addAttr(ctrl, longName=attr_name, niceName=nice_n, attributeType="enum", enumName=label, keyable=False)
        cmds.setAttr(f"{ctrl}.{attr_name}", channelBox=True, lock=True)

    # Derive ADV namespace prefix if official ADV was built into {prefix}_ADV:
    adv_ns_prefix = ""
    if rig_main and ":" in rig_main:
        adv_ns_prefix = rig_main.split("|")[-1].rsplit(":", 1)[0] + ":"

    # --- Section 1: Controller Toggles (Clean Viewport Defaults) ---
    _add_divider("Kongzhiqi_Kaiguan", "=== 控制器开关 ===", "===_Kongzhiqi_===")
    for aname, nice_n, def_on in (
        ("Shenti_Kongzhiqi", "身体主控制器", True),
        ("Jianbang_Kongzhiqi", "肩膀控制", True),
        ("Shixian_Kongzhiqi", "视线控制", True),
        ("Lianbu_Kongzhiqi", "脸部直控", False),
        ("Biaoqing_Mianban", "表情面板", False),
        ("Huanzhuang_Kongzhiqi", "换装控制", True),
        ("Shipin_Kongzhiqi", "饰品抓取与FK", False),
        ("Ciji_FK_Kongzhiqi", "头发裙摆次级FK", False),
        ("Sichu_Kongzhiqi", "私处控制", False),
        ("Wuli_Kongzhiqi", "物理控制", False),
    ):
        cmds.addAttr(ctrl, longName=aname, niceName=nice_n, attributeType="bool", defaultValue=def_on, keyable=True)
        if aname == "Biaoqing_Mianban":
            cmds.addAttr(
                ctrl,
                longName="Biaoqing_Yangshi",
                niceName="表情面板样式",
                attributeType="enum",
                enumName="Xinban_3D:Jiuban",
                defaultValue=0,
                keyable=True,
            )

    def _gate_vis_mul(attr_plug: str, target_node: str, tag: str) -> None:
        if not target_node or not cmds.objExists(target_node):
            return
        vis_plug = f"{target_node}.visibility"
        try:
            if cmds.getAttr(vis_plug, lock=True):
                cmds.setAttr(vis_plug, lock=False)
            existing = cmds.listConnections(vis_plug, s=True, d=False, plugs=True) or []
            if not existing:
                cmds.connectAttr(attr_plug, vis_plug, force=True)
            else:
                md = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_{tag}_visGate"))
                cmds.connectAttr(existing[0], f"{md}.input1X", force=True)
                cmds.connectAttr(attr_plug, f"{md}.input2X", force=True)
                cmds.connectAttr(f"{md}.outputX", vis_plug, force=True)
        except Exception:
            pass

    root_desc = cmds.listRelatives(root_group, allDescendents=True, type="transform", fullPath=True) or []
    desc_map: Dict[str, List[str]] = {}
    for _dn in root_desc:
        desc_map.setdefault(_dn.split("|")[-1].split(":")[-1], []).append(_dn)

    body_ctrl_grp_hits = desc_map.get(sanitize_maya_name(f"{prefix}_BodyCtrls_GRP")) or []
    if body_ctrl_grp_hits:
        _connect_vis_safe(f"{ctrl}.Shenti_Kongzhiqi", body_ctrl_grp_hits[0])
    else:
        for adv_sys in (f"{adv_ns_prefix}FKSystem", f"{adv_ns_prefix}IKSystem", f"{adv_ns_prefix}BendSystem"):
            if cmds.objExists(adv_sys):
                _connect_vis_safe(f"{ctrl}.Shenti_Kongzhiqi", adv_sys)

    scap_nodes: List[str] = []
    for _sn in (sanitize_maya_name(f"{prefix}_FKScapula_L"), sanitize_maya_name(f"{prefix}_FKScapula_R")):
        for hit in desc_map.get(_sn, []):
            if hit not in scap_nodes:
                scap_nodes.append(hit)
    for pat in (f"{adv_ns_prefix}FKScapula_L", f"{adv_ns_prefix}FKScapula_R"):
        for hit in cmds.ls(pat, type="transform", long=True) or []:
            if hit not in scap_nodes:
                scap_nodes.append(hit)
    _connect_shapes_vis_safe(f"{ctrl}.Jianbang_Kongzhiqi", scap_nodes)

    eye_aim_off_hits = (
        desc_map.get(f"{sanitize_maya_name(f'{prefix}_CTRL_EyeAim')}_OFF")
        or desc_map.get(f"{sanitize_maya_name(f'{prefix}_EyeAim')}_OFF")
        or []
    )
    if eye_aim_off_hits:
        _connect_vis_safe(f"{ctrl}.Shixian_Kongzhiqi", eye_aim_off_hits[0])
    else:
        aim_nodes = [n for n in (f"{adv_ns_prefix}AimEye_M", f"{adv_ns_prefix}AimEye_L", f"{adv_ns_prefix}AimEye_R") if cmds.objExists(n)]
        if aim_nodes:
            _connect_shapes_vis_safe(f"{ctrl}.Shixian_Kongzhiqi", aim_nodes)
        elif cmds.objExists(f"{adv_ns_prefix}AimSystem"):
            _connect_vis_safe(f"{ctrl}.Shixian_Kongzhiqi", f"{adv_ns_prefix}AimSystem")

    if on_face_grp and cmds.objExists(on_face_grp):
        _connect_vis_safe(f"{ctrl}.Lianbu_Kongzhiqi", on_face_grp)

    def _resolve_long(node: Optional[str]) -> Optional[str]:
        if not node or not cmds.objExists(node):
            return None
        hits = cmds.ls(node, long=True) or []
        return hits[0] if hits else None

    bare_p = prefix.split(":")[-1]
    old_board: Optional[str] = None
    for cand_key in (sanitize_maya_name(f"{bare_p}_FaceGUI_OFF"), sanitize_maya_name(f"{prefix}_FaceGUI_OFF")):
        hits = desc_map.get(cand_key) or []
        if hits:
            old_board = _resolve_long(hits[0])
            if old_board:
                break
    if not old_board and face_ctrl and cmds.objExists(face_ctrl):
        fc_pars = cmds.listRelatives(face_ctrl, parent=True, fullPath=True) or []
        if fc_pars and fc_pars[0].split("|")[-1].split(":")[-1].endswith("_FaceGUI_OFF"):
            old_board = _resolve_long(fc_pars[0])
        else:
            old_board = _resolve_long(face_ctrl)

    new_board: Optional[str] = None
    fb_long = _resolve_long(face_board_off)
    if fb_long and fb_long != old_board:
        new_board = fb_long
    if not new_board:
        for cand_key in (sanitize_maya_name(f"{bare_p}_FacialPanel_GRP"), sanitize_maya_name(f"{prefix}_FacialPanel_GRP")):
            for hit in desc_map.get(cand_key) or []:
                h_long = _resolve_long(hit)
                if h_long and h_long != old_board:
                    new_board = h_long
                    break
            if new_board:
                break

    if new_board and old_board:
        cnd_new = cmds.createNode("condition", name=sanitize_maya_name(f"{prefix}_biaoqingNewCnd"))
        cmds.setAttr(f"{cnd_new}.operation", 0)
        cmds.setAttr(f"{cnd_new}.secondTerm", 0.0)
        cmds.setAttr(f"{cnd_new}.colorIfTrueR", 1.0)
        cmds.setAttr(f"{cnd_new}.colorIfFalseR", 0.0)
        cmds.connectAttr(f"{ctrl}.Biaoqing_Yangshi", f"{cnd_new}.firstTerm", force=True)

        md_new = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_biaoqingNewVisMD"))
        cmds.connectAttr(f"{ctrl}.Biaoqing_Mianban", f"{md_new}.input1X", force=True)
        cmds.connectAttr(f"{cnd_new}.outColorR", f"{md_new}.input2X", force=True)
        _connect_vis_safe(f"{md_new}.outputX", new_board)

        cnd_old = cmds.createNode("condition", name=sanitize_maya_name(f"{prefix}_biaoqingOldCnd"))
        cmds.setAttr(f"{cnd_old}.operation", 0)
        cmds.setAttr(f"{cnd_old}.secondTerm", 1.0)
        cmds.setAttr(f"{cnd_old}.colorIfTrueR", 1.0)
        cmds.setAttr(f"{cnd_old}.colorIfFalseR", 0.0)
        cmds.connectAttr(f"{ctrl}.Biaoqing_Yangshi", f"{cnd_old}.firstTerm", force=True)

        md_old = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_biaoqingOldVisMD"))
        cmds.connectAttr(f"{ctrl}.Biaoqing_Mianban", f"{md_old}.input1X", force=True)
        cmds.connectAttr(f"{cnd_old}.outColorR", f"{md_old}.input2X", force=True)
        _connect_vis_safe(f"{md_old}.outputX", old_board)
    else:
        single_board = new_board or old_board
        if single_board:
            _connect_vis_safe(f"{ctrl}.Biaoqing_Mianban", single_board)
            if old_board and not new_board:
                try:
                    cmds.setAttr(f"{ctrl}.Biaoqing_Yangshi", 1)
                except Exception:
                    pass

    if outfit_ctrl and cmds.objExists(outfit_ctrl):
        _connect_vis_safe(f"{ctrl}.Huanzhuang_Kongzhiqi", outfit_ctrl)

    acc_ctrl_grp_hits = desc_map.get(sanitize_maya_name(f"{prefix}_AccessoryCtrls_GRP")) or []
    if acc_ctrl_grp_hits:
        _gate_vis_mul(f"{ctrl}.Shipin_Kongzhiqi", acc_ctrl_grp_hits[0], "accGrab")
    fk_acc_hits = desc_map.get(sanitize_maya_name(f"{prefix}_FK_accessory_GRP")) or []
    for _i, _fa in enumerate(fk_acc_hits):
        _gate_vis_mul(f"{ctrl}.Shipin_Kongzhiqi", _fa, f"fkAcc{_i}")

    sec_fk_hits = desc_map.get(sanitize_maya_name(f"{prefix}_SecondaryFK_GRP")) or []
    acc_fk_short = sanitize_maya_name(f"{prefix}_FK_accessory_GRP")
    ciji_targets: List[str] = []
    for _sg in sec_fk_hits:
        for _ch in cmds.listRelatives(_sg, children=True, type="transform", fullPath=True) or []:
            _cs = _ch.split("|")[-1].split(":")[-1]
            if _cs == acc_fk_short or "fk_accessory" in _cs.lower():
                continue
            ciji_targets.append(_ch)
    if not ciji_targets:
        for _gn in ("FK_hair_GRP", "FK_clothes_GRP", "FK_bust_butt_GRP"):
            ciji_targets.extend(desc_map.get(sanitize_maya_name(f"{prefix}_{_gn}")) or [])
    for _i, _ct in enumerate(dict.fromkeys(ciji_targets)):
        _gate_vis_mul(f"{ctrl}.Ciji_FK_Kongzhiqi", _ct, f"cijiFK{_i}")

    if intimate_ctrl and cmds.objExists(intimate_ctrl):
        int_pars = cmds.listRelatives(intimate_ctrl, parent=True, fullPath=True) or []
        int_target = int_pars[0] if (int_pars and "CTRL_Intimate_OFF" in int_pars[0]) else intimate_ctrl
        _connect_vis_safe(f"{ctrl}.Sichu_Kongzhiqi", int_target)

    if physics_ctrl and cmds.objExists(physics_ctrl):
        _connect_vis_safe(f"{ctrl}.Wuli_Kongzhiqi", physics_ctrl)

    # --- Section 2: Secondary FK & Physics Proxies ---
    _add_divider("Ciji_FK_Kaiguan", "=== 次级FK与物理 ===", "===_Ciji_FK_===")
    for py_name, nice_n, src_attr, def_val in (
        ("Toufa_FK", "头发FK", "ShowHairFK", True),
        ("Yifu_FK", "衣服FK", "ShowClothesFK", True),
        ("Shipin_FK", "饰品FK", "ShowAccessoryFK", True),
        ("Xiongbu_FK", "胸部FK", "ShowBustFK", True),
        ("Wuli_Moni", "物理模拟", "PhysicsEnable", False),
    ):
        if physics_ctrl and cmds.objExists(f"{physics_ctrl}.{src_attr}"):
            try:
                cmds.addAttr(ctrl, longName=py_name, niceName=nice_n, proxy=f"{physics_ctrl}.{src_attr}")
                continue
            except Exception:
                pass
        cmds.addAttr(ctrl, longName=py_name, niceName=nice_n, attributeType="bool", defaultValue=def_val, keyable=True)

    # --- Section 3: Model Display, Proxy Mode & Breathing ---
    _add_divider("Moxing_Yu_Guge", "=== 模型与性能 ===", "===_Moxing_Guge_===")
    cmds.addAttr(ctrl, longName="Moxing_Xianshi", niceName="显示模型", attributeType="bool", defaultValue=True, keyable=True)
    if geo_group and cmds.objExists(geo_group):
        _connect_vis_safe(f"{ctrl}.Moxing_Xianshi", geo_group)

    cmds.addAttr(ctrl, longName="Daili_Moshi", niceName="代理模式60fps", attributeType="bool", defaultValue=False, keyable=True)

    cmds.addAttr(ctrl, longName="Moxing_Suoding", niceName="模型锁定", attributeType="enum", enumName="Zhengchang:Moban:Cankao", defaultValue=2, keyable=True)
    for lyr in geo_layers or []:
        if lyr and cmds.objExists(lyr):
            try:
                cmds.connectAttr(f"{ctrl}.Moxing_Suoding", f"{lyr}.displayType", force=True)
            except Exception:
                pass

    if rig_main and cmds.objExists(f"{rig_main}.ShowSkeleton"):
        try:
            cmds.addAttr(ctrl, longName="Guge_Xianshi", niceName="显示骨骼", proxy=f"{rig_main}.ShowSkeleton")
        except Exception:
            cmds.addAttr(ctrl, longName="Guge_Xianshi", niceName="显示骨骼", attributeType="bool", defaultValue=False, keyable=True)
            _connect_vis_safe(f"{ctrl}.Guge_Xianshi", skel_group)
    else:
        cmds.addAttr(ctrl, longName="Guge_Xianshi", niceName="显示骨骼", attributeType="bool", defaultValue=False, keyable=True)
        _connect_vis_safe(f"{ctrl}.Guge_Xianshi", skel_group)

    if jnt_layer and cmds.objExists(jnt_layer):
        try:
            src_sk = f"{rig_main}.ShowSkeleton" if (rig_main and cmds.objExists(f"{rig_main}.ShowSkeleton")) else f"{ctrl}.Guge_Xianshi"
            cmds.connectAttr(src_sk, f"{jnt_layer}.visibility", force=True)
        except Exception:
            pass

    cmds.addAttr(
        ctrl,
        longName="Kongzhiqi_Toushi",
        shortName="Kongzhiqi_ZhiDing",
        niceName="控制器透视显示",
        attributeType="bool",
        defaultValue=False,
        keyable=True,
    )
    _wire_controller_xray_toggle(
        ctrl,
        [
            root_group,
            ctrl,
            rig_main,
            outfit_ctrl,
            face_ctrl,
            face_board_off,
            new_board,
            old_board,
            on_face_grp,
            intimate_ctrl,
            physics_ctrl,
        ],
    )

    if rig_main and cmds.objExists(rig_main):
        def_proxies = [
            ("AutoShoulderCorrective", "抬臂肩腋矫正"),
            ("AutoButtCorrective", "抬腿臀部矫正"),
            ("AutoKneeElbowCorrective", "膝肘辅助骨矫正"),
            ("AutoClavicle", "抬臂自动带肩"),
            ("JointSmooth", "关节折痕柔化"),
            ("HeelHeightOffset", "鞋跟高度补偿"),
        ]
        avail = [(a, nn) for a, nn in def_proxies if cmds.attributeQuery(a, node=rig_main, exists=True)]
        if avail:
            _add_divider("Mengpi_Yu_Jiaozheng", "=== 蒙皮与矫正 ===", "===_Mengpi_Jiaozheng_===")
            for a, nn in avail:
                try:
                    if not cmds.attributeQuery(a, node=ctrl, exists=True):
                        cmds.addAttr(ctrl, longName=a, niceName=nn, proxy=f"{rig_main}.{a}")
                except Exception:
                    pass

    print(f"[KK_Maya] Overhead Master Controller built: {ctrl} (Y={hover_y:.1f}cm)")
    return ctrl


def _scene_fps() -> float:
    """Return active Maya scene frame rate (FPS), safely falling back to 24.0."""
    try:
        import maya.mel as mel
        fps = float(mel.eval("currentTimeUnitToFPS"))
        if fps > 0.0:
            return fps
    except Exception:
        pass
    return 24.0


def wire_breathing_rig(
    prefix: str,
    bone_name_to_node: Optional[Dict[str, str]],
    overhead_ctrl: Optional[str],
    rig_main: Optional[str] = None,
) -> None:
    """Pure core-Maya DG procedural breathing (`sin` sine wave, zero scriptJobs)."""
    if not overhead_ctrl or not cmds.objExists(overhead_ctrl) or not bone_name_to_node:
        return
    bmap = bone_name_to_node
    j_chest = bmap.get("cf_j_spine03") or bmap.get("cm_j_spine03")
    if not j_chest or not cmds.objExists(j_chest):
        return

    cmds.addAttr(overhead_ctrl, longName="BreathEnable", niceName="呼吸开关", attributeType="bool", defaultValue=False, keyable=True)
    cmds.addAttr(overhead_ctrl, longName="BreathRate", niceName="呼吸频率", attributeType="double", min=0.1, max=5.0, defaultValue=0.35, keyable=True)
    cmds.addAttr(overhead_ctrl, longName="BreathAmp", niceName="呼吸幅度", attributeType="double", min=0.0, max=3.0, defaultValue=1.0, keyable=True)

    # Maya's auto-inserted `timeToUnitConversion` freezes the conversion factor at connection time
    # (`build_fps` ticks/sec, even if scene FPS changes later), so divide by build-time `_scene_fps()`!
    build_fps = _scene_fps()
    md_sec = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_breathSecMD"))
    cmds.setAttr(f"{md_sec}.operation", 2)  # Divide
    cmds.connectAttr("time1.outTime", f"{md_sec}.input1X", force=True)
    cmds.setAttr(f"{md_sec}.input2X", build_fps)

    # time_sec -> angle_deg = time_sec * BreathRate * 360.0 -> sin.input -> sin.output
    md_freq = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_breathFreqMD"))
    cmds.connectAttr(f"{md_sec}.outputX", f"{md_freq}.input1X", force=True)
    cmds.connectAttr(f"{overhead_ctrl}.BreathRate", f"{md_freq}.input2X", force=True)

    md_rad = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_breathRadMD"))
    cmds.connectAttr(f"{md_freq}.outputX", f"{md_rad}.input1X", force=True)
    # Maya DG `sin` node expects angle degrees (360 deg per full cycle) when driven by a double plug
    cmds.setAttr(f"{md_rad}.input2X", 360.0)

    sin_n = cmds.createNode("sin", name=sanitize_maya_name(f"{prefix}_breathSin"))
    cmds.connectAttr(f"{md_rad}.outputX", f"{sin_n}.input", force=True)

    md_amp = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_breathAmpMD"))
    cmds.connectAttr(f"{sin_n}.output", f"{md_amp}.input1X", force=True)
    cmds.connectAttr(f"{overhead_ctrl}.BreathAmp", f"{md_amp}.input2X", force=True)

    md_en = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_breathEnableMD"))
    cmds.connectAttr(f"{md_amp}.outputX", f"{md_en}.input1X", force=True)
    cmds.connectAttr(f"{overhead_ctrl}.BreathEnable", f"{md_en}.input2X", force=True)
    breath_wave = f"{md_en}.outputX"

    def _add_oc_offset(jnt: Optional[str], axis: str, amp_deg: float, tag: str) -> None:
        if not jnt or not cmds.objExists(jnt):
            return
        ocs = cmds.listConnections(jnt, s=True, d=False, type="orientConstraint") or []
        if not ocs:
            return
        oc = ocs[0]
        rest_off = float(cmds.getAttr(f"{oc}.offset{axis}"))
        md_o = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_br_{tag}_md"))
        cmds.connectAttr(breath_wave, f"{md_o}.input1X", force=True)
        cmds.setAttr(f"{md_o}.input2X", amp_deg)
        pma_o = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_br_{tag}_pma"))
        cmds.setAttr(f"{pma_o}.input1D[0]", rest_off)
        cmds.connectAttr(f"{md_o}.outputX", f"{pma_o}.input1D[1]", force=True)
        cmds.connectAttr(f"{pma_o}.output1D", f"{oc}.offset{axis}", force=True)

    _add_oc_offset(j_chest, "X", 1.8, "chest")
    _add_oc_offset(bmap.get("cf_j_shoulder_L") or bmap.get("cm_j_shoulder_L"), "Z", 1.2, "clavL")
    _add_oc_offset(bmap.get("cf_j_shoulder_R") or bmap.get("cm_j_shoulder_R"), "Z", -1.2, "clavR")

    # Subtle chest & belly scale expansion on unconstrained cf_s_* bones
    for sbone, axes, amp_s, tag in (
        (bmap.get("cf_s_spine03") or bmap.get("cm_s_spine03"), ("X", "Z"), 0.028, "sChest"),
        (bmap.get("cf_s_waist01") or bmap.get("cm_s_waist01"), ("Z",), 0.032, "sBelly"),
    ):
        if not sbone or not cmds.objExists(sbone):
            continue
        for ax in axes:
            if cmds.listConnections(f"{sbone}.scale{ax}", s=True, d=False):
                continue
            rest_s = float(cmds.getAttr(f"{sbone}.scale{ax}"))
            md_s = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_br_{tag}{ax}_md"))
            cmds.connectAttr(breath_wave, f"{md_s}.input1X", force=True)
            cmds.setAttr(f"{md_s}.input2X", amp_s * rest_s)
            pma_s = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_br_{tag}{ax}_pma"))
            cmds.setAttr(f"{pma_s}.input1D[0]", rest_s)
            cmds.connectAttr(f"{md_s}.outputX", f"{pma_s}.input1D[1]", force=True)
            cmds.connectAttr(f"{pma_s}.output1D", f"{sbone}.scale{ax}", force=True)

    # Proxy onto FKChest_M if present
    chest_ctrl = None
    if rig_main and ":" in rig_main:
        adv_ns = rig_main.split("|")[-1].rsplit(":", 1)[0]
        if cmds.objExists(f"{adv_ns}:FKChest_M"):
            chest_ctrl = f"{adv_ns}:FKChest_M"
    if not chest_ctrl:
        ch_short = sanitize_maya_name(f"{prefix}_FKChest_M")
        hits = cmds.ls(ch_short, f"*:{ch_short}", type="transform", long=True) or []
        if hits:
            chest_ctrl = hits[0]
    if chest_ctrl and cmds.objExists(chest_ctrl):
        for attr, nice_n in (("BreathEnable", "呼吸开关"), ("BreathRate", "呼吸频率"), ("BreathAmp", "呼吸幅度")):
            try:
                if not cmds.attributeQuery(attr, node=chest_ctrl, exists=True):
                    cmds.addAttr(chest_ctrl, longName=attr, niceName=nice_n, proxy=f"{overhead_ctrl}.{attr}")
            except Exception:
                pass


def build_proxy_cage_rig(
    prefix: str,
    bone_name_to_node: Optional[Dict[str, str]],
    root_group: str,
    geo_group: str,
    overhead_ctrl: Optional[str],
) -> Optional[str]:
    """Build ultra-lightweight 60fps rigid proxy cage parent-constrained to core bones."""
    if not bone_name_to_node or not overhead_ctrl or not cmds.objExists(overhead_ctrl):
        return None
    bmap = bone_name_to_node
    proxy_grp = cmds.ls(cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_ProxyCage_GRP"), parent=root_group), long=True)[0]

    specs = [
        ("cf_j_head", "Head", (13.0, 16.0, 14.0)),
        ("cf_j_neck", "Neck", (7.0, 7.0, 7.0)),
        ("cf_j_spine03", "Chest", (20.0, 18.0, 14.0)),
        ("cf_j_spine01", "Waist", (16.0, 12.0, 12.0)),
        ("cf_j_hips", "Hips", (20.0, 12.0, 14.0)),
        ("cf_j_arm00_L", "ArmL", (16.0, 6.5, 6.5)),
        ("cf_j_forearm01_L", "ForeL", (16.0, 5.5, 5.5)),
        ("cf_j_hand_L", "HandL", (8.0, 3.0, 6.0)),
        ("cf_j_arm00_R", "ArmR", (16.0, 6.5, 6.5)),
        ("cf_j_forearm01_R", "ForeR", (16.0, 5.5, 5.5)),
        ("cf_j_hand_R", "HandR", (8.0, 3.0, 6.0)),
        ("cf_j_thigh00_L", "ThighL", (10.0, 28.0, 10.0)),
        ("cf_j_leg01_L", "ShinL", (7.5, 28.0, 7.5)),
        ("cf_j_leg03_L", "FootL", (7.5, 5.0, 15.0)),
        ("cf_j_thigh00_R", "ThighR", (10.0, 28.0, 10.0)),
        ("cf_j_leg01_R", "ShinR", (7.5, 28.0, 7.5)),
        ("cf_j_leg03_R", "FootR", (7.5, 5.0, 15.0)),
    ]
    created = 0
    for bname, tag, (w, h, d) in specs:
        jnt = bmap.get(bname) or bmap.get(bname.replace("cf_", "cm_"))
        if not jnt or not cmds.objExists(jnt):
            continue
        box = cmds.polyCube(name=sanitize_maya_name(f"{prefix}_Proxy_{tag}"), w=w, h=h, d=d, ch=False)[0]
        jpos = cmds.xform(jnt, q=True, ws=True, translation=True)
        cmds.xform(box, ws=True, translation=jpos)
        box = cmds.ls(cmds.parent(box, proxy_grp)[0], long=True)[0]
        cmds.parentConstraint(jnt, box, maintainOffset=True)
        cmds.setAttr(f"{box}.visibility", False)
        cmds.connectAttr(f"{overhead_ctrl}.Daili_Moshi", f"{box}.visibility", force=True)
        created += 1

    if created == 0:
        cmds.delete(proxy_grp)
        return None

    cmds.setAttr(f"{proxy_grp}.visibility", False)
    cmds.connectAttr(f"{overhead_ctrl}.Daili_Moshi", f"{proxy_grp}.visibility", force=True)
    if geo_group and cmds.objExists(geo_group):
        rev_p = cmds.createNode("reverse", name=sanitize_maya_name(f"{prefix}_proxyHideGeoRev"))
        cmds.connectAttr(f"{overhead_ctrl}.Daili_Moshi", f"{rev_p}.inputX", force=True)
        md_v = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_geoVisGateMD"))
        cmds.connectAttr(f"{overhead_ctrl}.Moxing_Xianshi", f"{md_v}.input1X", force=True)
        cmds.connectAttr(f"{rev_p}.outputX", f"{md_v}.input2X", force=True)
        cmds.connectAttr(f"{md_v}.outputX", f"{geo_group}.visibility", force=True)
    return proxy_grp


def publish_character_asset(prefix: str, out_path: str) -> str:
    """Clean, organize Selection Sets (StudioLibrary/animBot ready), and export a clean .ma asset."""
    root_grp = f"{prefix}_ROOT"
    if not cmds.objExists(root_grp):
        raise RuntimeError(f"Character root not found: {root_grp}")

    # Create clean animator Selection Sets
    main_set = sanitize_maya_name(f"{prefix}_AnimCtrls_SET")
    body_set = sanitize_maya_name(f"{prefix}_BodyCtrls_SET")
    face_set = sanitize_maya_name(f"{prefix}_FaceCtrls_SET")
    sec_set = sanitize_maya_name(f"{prefix}_SecondaryCtrls_SET")
    for s in (main_set, body_set, face_set, sec_set):
        if cmds.objExists(s):
            cmds.delete(s)

    body_ctrls: List[str] = []
    face_ctrls: List[str] = []
    sec_ctrls: List[str] = []

    for shp in cmds.listRelatives(root_grp, allDescendents=True, type="nurbsCurve", fullPath=True) or []:
        if cmds.getAttr(f"{shp}.template"):
            continue
        pars = cmds.listRelatives(shp, parent=True, fullPath=True) or []
        if not pars:
            continue
        tr = pars[0]
        short = tr.split("|")[-1]
        if any(k in short for k in ("_SLD_", "_JOY_", "CTRL_Face", "Meimao", "Meixin", "Yanpi", "XiaYanpi", "Bizi", "Lianjia", "Zuiba", "Zuijiao", "Xiaba", "Shetou")):
            face_ctrls.append(tr)
        elif any(k in short for k in ("_FK_", "_Acc_s", "CTRL_Bust", "CTRL_Butt", "CTRL_Physics", "CTRL_Outfit", "CTRL_Intimate", "Anus_TWK", "Anus_Chufa")):
            sec_ctrls.append(tr)
        else:
            body_ctrls.append(tr)

    for shp in cmds.listRelatives(root_grp, allDescendents=True, type="locator", fullPath=True) or []:
        if cmds.getAttr(f"{shp}.template"):
            continue
        pars = cmds.listRelatives(shp, parent=True, fullPath=True) or []
        if not pars:
            continue
        tr = pars[0]
        short = tr.split("|")[-1]
        if "Anus_Chufa" in short:
            sec_ctrls.append(tr)

    b_s = cmds.sets(list(dict.fromkeys(body_ctrls)), name=body_set)
    f_s = cmds.sets(list(dict.fromkeys(face_ctrls)), name=face_set)
    s_s = cmds.sets(list(dict.fromkeys(sec_ctrls)), name=sec_set)
    m_s = cmds.sets([b_s, f_s, s_s], name=main_set)

    out_dir = os.path.dirname(os.path.abspath(out_path))
    if out_dir and not os.path.isdir(out_dir):
        os.makedirs(out_dir, exist_ok=True)

    unknowns = cmds.ls(type="unknown") or []
    if unknowns:
        try:
            cmds.delete(unknowns)
        except Exception:
            pass

    cmds.select([root_grp, m_s], replace=True, noExpand=True)
    cmds.file(out_path, force=True, options="v=0;", type="mayaAscii", exportSelected=True)
    cmds.select(clear=True)
    return out_path
