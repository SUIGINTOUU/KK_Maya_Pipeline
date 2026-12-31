"""Tab 8: Animator Tools UI (ShotSculpt, ContactSquish, ClothUndress, Overlap, AnimSnap, CinemaCam & Playblast).

Extracted from ui.py in v4.8.1 to keep ui.py lean. Zero dynamic style repolishing,
100% explicit hover ToolTip coverage.
"""
from __future__ import annotations

from typing import Optional

import maya.cmds as cmds

try:
    from PySide6 import QtCore, QtWidgets
except ImportError:
    from PySide2 import QtCore, QtWidgets

_SPACE_LABEL_CN = {
    "body": "跟随身体 (Body)",
    "bone": "跟随部位骨骼 (Bone)",
    "waist": "跟随腰部 (Waist)",
    "hand_l": "跟随左手 (Hand_L)",
    "hand_r": "跟随右手 (Hand_R)",
    "world": "留在世界原地 (World)",
    "followattach": "跟随原挂点 (FollowAttach)",
    "head": "跟随头部 (Head)",
}


def _pretty_space_label(raw: str, idx: int) -> str:
    clean = str(raw or "").split("=")[0].strip()
    mapped = _SPACE_LABEL_CN.get(clean.lower())
    return f"{idx}: {mapped}" if mapped else f"{idx}: {clean or f'选项 {idx}'}"


def _build_shot_sculpt_group(dlg, lay):
    sc_box = QtWidgets.QGroupBox("一键捏穿模 / 镜头修型 (ShotSculpt · 蒙皮后修正 BlendShape)")
    sc_v = QtWidgets.QVBoxLayout(sc_box)
    sr1 = QtWidgets.QHBoxLayout()
    sr1.addWidget(QtWidgets.QLabel("软选择半径 (cm):"))
    dlg.dsb_sculpt_radius = QtWidgets.QDoubleSpinBox()
    dlg.dsb_sculpt_radius.setRange(0.1, 30.0)
    dlg.dsb_sculpt_radius.setSingleStep(0.5)
    dlg.dsb_sculpt_radius.setValue(3.5)
    dlg.dsb_sculpt_radius.setToolTip("进入修型模式时自动启用的软选择影响半径 (cm)")
    sr1.addWidget(dlg.dsb_sculpt_radius)
    sr1.addWidget(QtWidgets.QLabel("淡入帧:"))
    dlg.spn_sculpt_fade_in = QtWidgets.QSpinBox()
    dlg.spn_sculpt_fade_in.setRange(0, 60)
    dlg.spn_sculpt_fade_in.setValue(6)
    dlg.spn_sculpt_fade_in.setToolTip("修型权重从 0 平滑淡入到 1 的帧数")
    sr1.addWidget(dlg.spn_sculpt_fade_in)
    sr1.addWidget(QtWidgets.QLabel("淡出帧:"))
    dlg.spn_sculpt_fade_out = QtWidgets.QSpinBox()
    dlg.spn_sculpt_fade_out.setRange(0, 60)
    dlg.spn_sculpt_fade_out.setValue(6)
    dlg.spn_sculpt_fade_out.setToolTip("修型权重从 1 平滑淡出到 0 的帧数")
    sr1.addWidget(dlg.spn_sculpt_fade_out)
    sc_v.addLayout(sr1)

    sr2 = QtWidgets.QHBoxLayout()
    dlg.btn_sculpt_begin = QtWidgets.QPushButton("开始修型 (当前选中网格)")
    dlg.btn_sculpt_begin.setMinimumHeight(32)
    dlg.btn_sculpt_begin.setToolTip("在选中网格的 skinCluster 之后挂载/复用 ShotSculpt_BS、自动解锁参考层并进入软选择顶点模式")
    dlg.btn_sculpt_begin.clicked.connect(lambda: on_begin_shot_sculpt(dlg))
    dlg.btn_sculpt_finish = QtWidgets.QPushButton("完成并 K 帧烘焙")
    dlg.btn_sculpt_finish.setMinimumHeight(32)
    dlg.btn_sculpt_finish.setEnabled(False)
    dlg.btn_sculpt_finish.setToolTip("将顶点位移烘焙为独立 BlendShape 目标并自动 K 出 0→1→0 平滑曲线，随后还原锁定层")
    dlg.btn_sculpt_finish.clicked.connect(lambda: on_finish_shot_sculpt(dlg))
    sr2.addWidget(dlg.btn_sculpt_begin)
    sr2.addWidget(dlg.btn_sculpt_finish)
    sc_v.addLayout(sr2)

    dlg.lbl_sculpt_status = QtWidgets.QLabel("状态：未开启修型会话（先在视口选中网格，再点『开始修型』）")
    sc_v.addWidget(dlg.lbl_sculpt_status)
    dlg.lst_sculpt_keys = QtWidgets.QListWidget()
    dlg.lst_sculpt_keys.setMinimumHeight(105)
    dlg.lst_sculpt_keys.setToolTip("场景中已烘焙的 ShotSculpt 修型目标列表（显示节点、目标名、当前权重与 K 帧）")
    sc_v.addWidget(dlg.lst_sculpt_keys, 1)

    sr3 = QtWidgets.QHBoxLayout()
    for lbl, tip, cb in (
        ("刷新修型列表", "重新扫描场景中所有 *_ShotSculpt_BS 修型目标", lambda: refresh_sculpt_keys_list(dlg)),
        ("选中 BlendShape", "选中列表中修型目标所属的 ShotSculpt_BS 节点", lambda: _on_select_sculpt_bs(dlg)),
        ("删除选中修型", "删除列表中选中的单个修型目标及其动画曲线（若已空则自动清理 BS 节点）", lambda: _on_delete_shot_sculpt(dlg)),
    ):
        btn = QtWidgets.QPushButton(lbl)
        btn.setToolTip(tip)
        btn.clicked.connect(cb)
        sr3.addWidget(btn)
    sc_v.addLayout(sr3)
    lay.addWidget(sc_box)


def _build_contact_squish_group(dlg, lay):
    sq_box = QtWidgets.QGroupBox("皮肤自动压陷软肉球 (ContactSquish · 纯核心 DG 实时 60fps)")
    sq_v = QtWidgets.QVBoxLayout(sq_box)
    qr1 = QtWidgets.QHBoxLayout()
    qr1.addWidget(QtWidgets.QLabel("压陷区域:"))
    dlg.cmb_squish_zone = QtWidgets.QComboBox()
    dlg.cmb_squish_zone.setToolTip("选择压陷球自动吸附并跟随的身体区域（无选中网格时默认作用于当前角色身体）")
    for z_lbl, z_key in (
        ("胸部 (chest)", "chest"), ("左胸 (chest_l)", "chest_l"), ("右胸 (chest_r)", "chest_r"),
        ("臀部 (butt)", "butt"), ("左臀 (butt_l)", "butt_l"), ("右臀 (butt_r)", "butt_r"),
        ("大腿 (thigh)", "thigh"), ("左大腿 (thigh_l)", "thigh_l"), ("右大腿 (thigh_r)", "thigh_r"),
        ("腹部 (belly)", "belly"), ("自定义 (custom)", "custom"),
    ):
        dlg.cmb_squish_zone.addItem(z_lbl, z_key)
    qr1.addWidget(dlg.cmb_squish_zone, 1)
    qr1.addWidget(QtWidgets.QLabel("半径 (cm):"))
    dlg.dsb_squish_radius = QtWidgets.QDoubleSpinBox()
    dlg.dsb_squish_radius.setRange(0.5, 40.0)
    dlg.dsb_squish_radius.setSingleStep(0.5)
    dlg.dsb_squish_radius.setValue(6.5)
    dlg.dsb_squish_radius.setToolTip("新建压陷软肉球的初始作用半径 (cm)")
    qr1.addWidget(dlg.dsb_squish_radius)
    btn_sq_create = QtWidgets.QPushButton("创建压陷球")
    btn_sq_create.setToolTip("在当前角色身体（或选中网格）上创建实时压陷与外鼓软肉球")
    btn_sq_create.clicked.connect(lambda: _on_create_contact_squish(dlg))
    qr1.addWidget(btn_sq_create)
    sq_v.addLayout(qr1)

    dlg.lst_squish_ctrls = QtWidgets.QListWidget()
    dlg.lst_squish_ctrls.setMinimumHeight(90)
    dlg.lst_squish_ctrls.setToolTip("当前场景中的压陷软肉球控制器列表")
    dlg.lst_squish_ctrls.currentRowChanged.connect(lambda *_a: _sync_squish_ui(dlg))
    sq_v.addWidget(dlg.lst_squish_ctrls, 1)

    qr2 = QtWidgets.QHBoxLayout()
    for lbl, tip, cb in (
        ("刷新压陷球", "重新扫描场景中的压陷球控制器", lambda: refresh_squish_list(dlg)),
        ("选中控制器", "在视口中选中当前列表高亮的压陷球控制器", lambda: _on_select_squish_ctrl(dlg)),
        ("吸附到视口选中目标", "将压陷球吸附并父子约束到视口当前选中的手/道具/骨骼/平面", lambda: _on_snap_squish(dlg)),
        ("清理当前角色压陷球", "删除当前角色名下的全部压陷球变形器、控制器与辅助节点", lambda: _on_cleanup_squish(dlg)),
    ):
        btn = QtWidgets.QPushButton(lbl)
        btn.setToolTip(tip)
        btn.clicked.connect(cb)
        qr2.addWidget(btn)
    sq_v.addLayout(qr2)

    q_grid = QtWidgets.QGridLayout()
    dlg.chk_squish_en = QtWidgets.QCheckBox("启用压陷 (SquishEnable)")
    dlg.chk_squish_en.setChecked(True)
    dlg.chk_squish_en.setToolTip("开关选中压陷球的 softMod 变形器 (支持 K 帧)")
    dlg.chk_squish_en.toggled.connect(lambda v: _on_squish_attr(dlg, "SquishEnable", bool(v)))
    dlg.chk_squish_show = QtWidgets.QCheckBox("显示压陷球 (ShowBall)")
    dlg.chk_squish_show.setChecked(True)
    dlg.chk_squish_show.setToolTip("显示/隐藏视口中的绿色压陷球线框 (支持 K 帧)")
    dlg.chk_squish_show.toggled.connect(lambda v: _on_squish_attr(dlg, "ShowBall", bool(v)))
    q_grid.addWidget(dlg.chk_squish_en, 0, 0)
    q_grid.addWidget(dlg.chk_squish_show, 0, 1)

    q_grid.addWidget(QtWidgets.QLabel("压陷强度 (SquishStrength)"), 1, 0)
    dlg.sld_squish_strength = QtWidgets.QSlider(QtCore.Qt.Horizontal)
    dlg.sld_squish_strength.setRange(0, 300)
    dlg.sld_squish_strength.setValue(100)
    dlg.sld_squish_strength.setToolTip("调节选中压陷球的压陷/外鼓强度 (0.00 ~ 3.00)")
    dlg.sld_squish_strength.valueChanged.connect(lambda v: _on_squish_attr(dlg, "SquishStrength", v / 100.0))
    q_grid.addWidget(dlg.sld_squish_strength, 1, 1)

    q_grid.addWidget(QtWidgets.QLabel("压陷半径 (SquishRadius)"), 2, 0)
    dlg.sld_squish_rad = QtWidgets.QSlider(QtCore.Qt.Horizontal)
    dlg.sld_squish_rad.setRange(5, 400)
    dlg.sld_squish_rad.setValue(65)
    dlg.sld_squish_rad.setToolTip("调节选中压陷球的实时影响半径 (0.5 ~ 40.0 cm)")
    dlg.sld_squish_rad.valueChanged.connect(lambda v: _on_squish_attr(dlg, "SquishRadius", v / 10.0))
    q_grid.addWidget(dlg.sld_squish_rad, 2, 1)
    sq_v.addLayout(q_grid)
    lay.addWidget(sq_box)


def _build_undress_group(dlg, lay):
    un_box = QtWidgets.QGroupBox("互动脱衣与衣物变形 (cloth_undress · 先选服装网格/顶点)")
    un_v = QtWidgets.QVBoxLayout(un_box)
    ur_p = QtWidgets.QHBoxLayout()
    ur_p.addWidget(QtWidgets.QLabel("拉环/斥衣球半径:"))
    dlg.dsb_pin_radius = QtWidgets.QDoubleSpinBox()
    dlg.dsb_pin_radius.setRange(0.5, 40.0)
    dlg.dsb_pin_radius.setSingleStep(0.5)
    dlg.dsb_pin_radius.setValue(6.0)
    dlg.dsb_pin_radius.setToolTip("贴皮拉环或斥衣球创建时的作用半径 (cm，radius_cm 为创建时参数，拉环创建后如需修改范围请删除重建)")
    ur_p.addWidget(dlg.dsb_pin_radius)
    ur_p.addWidget(QtWidgets.QLabel("贴肤偏移:"))
    dlg.dsb_pin_offset = QtWidgets.QDoubleSpinBox()
    dlg.dsb_pin_offset.setRange(0.0, 5.0)
    dlg.dsb_pin_offset.setSingleStep(0.1)
    dlg.dsb_pin_offset.setValue(0.2)
    dlg.dsb_pin_offset.setToolTip("拉衣图钉相对身体表面的外法线防穿模偏移 (cm)")
    ur_p.addWidget(dlg.dsb_pin_offset)
    ur_p.addWidget(QtWidgets.QLabel("贴片侧:"))
    dlg.cmb_patch_side = QtWidgets.QComboBox()
    dlg.cmb_patch_side.setToolTip("选择可揭贴片/创可贴的左右侧 (L/R)")
    dlg.cmb_patch_side.addItem("左侧 (L)", "L")
    dlg.cmb_patch_side.addItem("右侧 (R)", "R")
    ur_p.addWidget(dlg.cmb_patch_side)
    un_v.addLayout(ur_p)

    lbl_pin_note = QtWidgets.QLabel("提示：贴皮拉环半径为创建时参数；创建斥衣球时先选服装、再加选目标手/腿可直接挂载。")
    un_v.addWidget(lbl_pin_note)

    ug = QtWidgets.QGridLayout()
    btns = (
        ("创建贴滑拉衣图钉", "基于选中服装顶点或网格创建 60fps 贴滑拉衣图钉（使用本区『拉环/斥衣球半径』）", lambda: _on_undress_pin(dlg)),
        ("切开居中拉链 (保权重)", "沿正前方中线剪开选中上衣（后背完整保留）并生成 ZipperOpen 控制器与左右拉环", lambda: _on_undress_zip(dlg)),
        ("创建斥衣球", "为选中服装创建 60fps 推开布料球（使用本区半径；同时选第 2 个物体可直接挂到该手/腿上）", lambda: _on_undress_repel(dlg)),
        ("下装转 nCloth 脱下", "将选中裙/内裤转为跟随身体的低摩擦 nCloth 下落模拟（脱衣前 100% 跟随动作）", lambda: _on_undress_ncloth(dlg)),
        ("烘焙 nCloth 缓存", "将当前脱衣 nCloth 烘焙为 nCache 恢复 60fps (bake_undress_ncloth_to_cache)", lambda: _on_undress_bake(dlg)),
        ("复制为手持衣物", "按当前姿态复制服装为可抓取的手持布料 (duplicate_garment_as_handheld_cloth)", lambda: _on_undress_handheld(dlg)),
        ("创建可揭贴片", "创建无物理卷边可揭胸贴/绷带贴片 (setup_peelable_patch)", lambda: _on_undress_patch(dlg)),
        ("清理全部脱衣 FX", "清除当前角色 kkUndressOwned 脱衣节点并恢复遮罩/防穿模 (cleanup_undress_fx)", lambda: _on_undress_clean(dlg)),
    )
    for idx, (lbl, tip, cb) in enumerate(btns):
        b = QtWidgets.QPushButton(lbl)
        b.setToolTip(tip)
        b.clicked.connect(cb)
        ug.addWidget(b, idx // 2, idx % 2)
    un_v.addLayout(ug)
    lay.addWidget(un_box)


def _build_overlap_and_snap_groups(dlg, lay):
    ov_box = QtWidgets.QGroupBox("FK 惯性甩动烘焙 (overlap_baker · 非破坏动画层)")
    ov_v = QtWidgets.QVBoxLayout(ov_box)
    or1 = QtWidgets.QHBoxLayout()
    or1.addWidget(QtWidgets.QLabel("滞后帧:"))
    dlg.dsb_ov_lag = QtWidgets.QDoubleSpinBox()
    dlg.dsb_ov_lag.setRange(0.2, 20.0)
    dlg.dsb_ov_lag.setSingleStep(0.5)
    dlg.dsb_ov_lag.setValue(3.0)
    dlg.dsb_ov_lag.setToolTip("链条惯性滞后帧数 (lag_frames)")
    or1.addWidget(dlg.dsb_ov_lag)
    or1.addWidget(QtWidgets.QLabel("过冲:"))
    dlg.dsb_ov_over = QtWidgets.QDoubleSpinBox()
    dlg.dsb_ov_over.setRange(0.0, 1.5)
    dlg.dsb_ov_over.setSingleStep(0.05)
    dlg.dsb_ov_over.setValue(0.35)
    dlg.dsb_ov_over.setToolTip("弹性阻尼过冲系数 (overshoot)")
    or1.addWidget(dlg.dsb_ov_over)
    or1.addWidget(QtWidgets.QLabel("幅度:"))
    dlg.dsb_ov_amp = QtWidgets.QDoubleSpinBox()
    dlg.dsb_ov_amp.setRange(0.0, 3.0)
    dlg.dsb_ov_amp.setSingleStep(0.1)
    dlg.dsb_ov_amp.setValue(1.0)
    dlg.dsb_ov_amp.setToolTip("惯性甩动幅度缩放 (amplitude)")
    or1.addWidget(dlg.dsb_ov_amp)
    ov_v.addLayout(or1)

    or2 = QtWidgets.QHBoxLayout()
    for lbl, tip, cb in (
        ("烘焙选中 FK 链甩动", "基于世界空间角运动与线加速度对选中 FK 链烘焙弹性惯性到 KK_Overlap_Layer（头发无基础帧也能跟随甩动）", lambda: _on_overlap_bake(dlg)),
        ("清除惯性动画层", "删除 KK_Overlap_Layer 动画层且不损伤基础动作", lambda: _on_overlap_clear(dlg)),
    ):
        btn = QtWidgets.QPushButton(lbl)
        btn.setToolTip(tip)
        btn.clicked.connect(cb)
        or2.addWidget(btn)
    ov_v.addLayout(or2)
    lay.addWidget(ov_box)

    an_box = QtWidgets.QGroupBox("无缝空间 / IK-FK 切换 / 钉帧与饰品拆分")
    an_v = QtWidgets.QVBoxLayout(an_box)
    ar_sp = QtWidgets.QHBoxLayout()
    ar_sp.addWidget(QtWidgets.QLabel("目标跟随:"))
    dlg.cmb_space_val = QtWidgets.QComboBox()
    dlg.cmb_space_val.setToolTip("选择要无缝切换到的目标跟随空间（点『读取选中』可自动加载当前控制器的真实中文选项，支持 Space / AttachToHand / FollowAttach）")
    for idx_d, raw_d in enumerate(("Body", "Hand_L", "Hand_R", "World")):
        dlg.cmb_space_val.addItem(_pretty_space_label(raw_d, idx_d), idx_d)
    ar_sp.addWidget(dlg.cmb_space_val, 1)
    btn_sp_read = QtWidgets.QPushButton("读取选中")
    btn_sp_read.setToolTip("自动检测视口选中控制器的 Space / AttachToHand / FollowAttach 属性并刷新下拉菜单")
    btn_sp_read.clicked.connect(lambda: _on_refresh_space_options(dlg))
    ar_sp.addWidget(btn_sp_read)
    btn_sp_sw = QtWidgets.QPushButton("无缝切换空间")
    btn_sp_sw.setToolTip("保持当前世界姿态原地不动并切换跟随空间（自动兼容贴皮拉环、饰品、软肉球与可撕乳贴）")
    btn_sp_sw.clicked.connect(lambda: _on_anim_switch_space(dlg))
    ar_sp.addWidget(btn_sp_sw)
    an_v.addLayout(ar_sp)
    dlg._detected_space_attr = ""

    ar_ik = QtWidgets.QHBoxLayout()
    ar_ik.addWidget(QtWidgets.QLabel("肢体:"))
    dlg.cmb_snap_limb = QtWidgets.QComboBox()
    dlg.cmb_snap_limb.setToolTip("选择需要无缝匹配 IK/FK 的四肢或躯干脊柱")
    for l_lbl, l_val in (
        ("左臂 (Arm_L)", "Arm_L"),
        ("右臂 (Arm_R)", "Arm_R"),
        ("左腿 (Leg_L)", "Leg_L"),
        ("右腿 (Leg_R)", "Leg_R"),
        ("躯干脊柱 (Spine_M)", "Spine_M"),
    ):
        dlg.cmb_snap_limb.addItem(l_lbl, l_val)
    ar_ik.addWidget(dlg.cmb_snap_limb)
    for lbl, tip, to_ik in (
        ("无缝切 IK", "将选定肢体从 FK 无缝匹配切换到 IK (match_ik_fk_seamless to_ik=True)", True),
        ("无缝切 FK", "将选定肢体从 IK 无缝匹配切换到 FK (match_ik_fk_seamless to_ik=False)", False),
    ):
        b = QtWidgets.QPushButton(lbl)
        b.setToolTip(tip)
        b.clicked.connect(lambda _c=False, flag=to_ik: _on_anim_match_ik_fk(dlg, flag))
        ar_ik.addWidget(b)
    an_v.addLayout(ar_ik)

    ar_fl = QtWidgets.QHBoxLayout()
    ar_fl.addWidget(QtWidgets.QLabel("地面 Y (cm):"))
    dlg.dsb_floor_y = QtWidgets.QDoubleSpinBox()
    dlg.dsb_floor_y.setRange(-200.0, 200.0)
    dlg.dsb_floor_y.setSingleStep(1.0)
    dlg.dsb_floor_y.setValue(0.0)
    dlg.dsb_floor_y.setToolTip("FK 腿部烘焙到防滑 IK 时的地面高度 clamp (floor_y)")
    ar_fl.addWidget(dlg.dsb_floor_y)
    for lbl, tip, cb in (
        ("钉死手脚 (原地/贴物体)", "选 1 个控制器=钉死在当前世界原地；先选控制器再加选床/道具/另一角色部位=钉死在第 2 个物体上 (当前帧→结束帧)", lambda: _on_anim_pin_world(dlg)),
        ("FK腿烘焙贴地IK", "将当前角色 FK 双腿烘焙为贴地防滑 IK（按绑定站姿脚踝高度贴地，中途悬空帧点也不漂浮）", lambda: _on_anim_bake_legs_ik(dlg)),
    ):
        b = QtWidgets.QPushButton(lbl)
        b.setToolTip(tip)
        b.clicked.connect(cb)
        ar_fl.addWidget(b)
    an_v.addLayout(ar_fl)

    btn_split = QtWidgets.QPushButton("选中面拆分为独立饰品控制器")
    btn_split.setToolTip("将视口选中的多边形面 (.f[...]) 拆出并创建 FollowAttach/World/Hand 控制器 (split_selected_faces_to_accessory_ctrl)")
    btn_split.clicked.connect(lambda: _on_split_faces_to_acc(dlg))
    an_v.addWidget(btn_split)
    lay.addWidget(an_box)


def _build_camera_playblast_group(dlg, lay):
    cam_box = QtWidgets.QGroupBox("电影晃动相机 & 高清拍屏 (cam_playblast · ComfyUI Z-Depth)")
    cv = QtWidgets.QVBoxLayout(cam_box)
    r1 = QtWidgets.QHBoxLayout()
    r1.addWidget(QtWidgets.QLabel("焦距 (mm):"))
    dlg.dsb_cam_focal = QtWidgets.QDoubleSpinBox()
    dlg.dsb_cam_focal.setRange(12.0, 200.0)
    dlg.dsb_cam_focal.setValue(50.0)
    dlg.dsb_cam_focal.setToolTip("新建电影相机镜头焦距 (mm)")
    r1.addWidget(dlg.dsb_cam_focal)
    r1.addWidget(QtWidgets.QLabel("幅度:"))
    dlg.dsb_cam_sway_amp = QtWidgets.QDoubleSpinBox()
    dlg.dsb_cam_sway_amp.setRange(0.0, 5.0)
    dlg.dsb_cam_sway_amp.setSingleStep(0.05)
    dlg.dsb_cam_sway_amp.setValue(0.35)
    dlg.dsb_cam_sway_amp.setToolTip("纯 DG 呼吸微晃幅度系数 (SwayAmp)")
    r1.addWidget(dlg.dsb_cam_sway_amp)
    r1.addWidget(QtWidgets.QLabel("频率 (Hz):"))
    dlg.dsb_cam_sway_rate = QtWidgets.QDoubleSpinBox()
    dlg.dsb_cam_sway_rate.setRange(0.05, 3.0)
    dlg.dsb_cam_sway_rate.setSingleStep(0.05)
    dlg.dsb_cam_sway_rate.setValue(0.25)
    dlg.dsb_cam_sway_rate.setToolTip("呼吸微晃真实时间频率 Hz（24/30/60fps 自动精准换算）")
    r1.addWidget(dlg.dsb_cam_sway_rate)
    cv.addLayout(r1)

    r2 = QtWidgets.QHBoxLayout()
    dlg.chk_cam_dof = QtWidgets.QCheckBox("启用景深 DOF")
    dlg.chk_cam_dof.setChecked(True)
    dlg.chk_cam_dof.setToolTip("自动创建对焦定位器并按真实距离联动相机 focusDistance")
    r2.addWidget(dlg.chk_cam_dof)
    r2.addWidget(QtWidgets.QLabel("光圈 f/:"))
    dlg.dsb_cam_fstop = QtWidgets.QDoubleSpinBox()
    dlg.dsb_cam_fstop.setRange(0.7, 32.0)
    dlg.dsb_cam_fstop.setSingleStep(0.4)
    dlg.dsb_cam_fstop.setValue(2.8)
    dlg.dsb_cam_fstop.setToolTip("电影相机景深光圈值 fStop")
    r2.addWidget(dlg.dsb_cam_fstop)
    dlg.btn_create_cinema_cam = QtWidgets.QPushButton("新建电影晃动相机")
    dlg.btn_create_cinema_cam.setToolTip("创建带外层晃动组的电影摄影机（可直接 Alt 自由转视角构图与打帧，微晃自动叠加）")
    dlg.btn_create_cinema_cam.clicked.connect(lambda: _on_create_cinema_camera(dlg))
    r2.addWidget(dlg.btn_create_cinema_cam, 1)
    cv.addLayout(r2)

    r3 = QtWidgets.QHBoxLayout()
    r3.addWidget(QtWidgets.QLabel("分辨率:"))
    dlg.cmb_pb_res = QtWidgets.QComboBox()
    dlg.cmb_pb_res.setToolTip("选择纯净高清拍屏与深度图的输出分辨率（默认 1080p）")
    for res_lbl, res_wh in (("1920×1080 (1080p)", (1920, 1080)), ("1280×720 (720p)", (1280, 720)), ("2560×1440 (2K)", (2560, 1440))):
        dlg.cmb_pb_res.addItem(res_lbl, res_wh)
    r3.addWidget(dlg.cmb_pb_res)
    dlg.chk_pb_depth = QtWidgets.QCheckBox("同时输出 ComfyUI 深度图")
    dlg.chk_pb_depth.setChecked(False)
    dlg.chk_pb_depth.setToolTip("勾选后同步导出近白远黑 Z-Depth 灰度序列（自动跳过眼线/眉毛/鼻线/泪滴片防成实心砖）")
    r3.addWidget(dlg.chk_pb_depth)
    cv.addLayout(r3)

    r4 = QtWidgets.QHBoxLayout()
    r4.addWidget(QtWidgets.QLabel("深度近距 (cm):"))
    dlg.dsb_pb_near = QtWidgets.QDoubleSpinBox()
    dlg.dsb_pb_near.setRange(1.0, 2000.0)
    dlg.dsb_pb_near.setValue(40.0)
    dlg.dsb_pb_near.setToolTip("Z-Depth 映射为纯白 (1.0) 的最近相机距离 (cm)")
    r4.addWidget(dlg.dsb_pb_near)
    r4.addWidget(QtWidgets.QLabel("深度远距 (cm):"))
    dlg.dsb_pb_far = QtWidgets.QDoubleSpinBox()
    dlg.dsb_pb_far.setRange(10.0, 10000.0)
    dlg.dsb_pb_far.setValue(500.0)
    dlg.dsb_pb_far.setToolTip("Z-Depth 映射为纯黑 (0.0) 的最远相机距离 (cm)")
    r4.addWidget(dlg.dsb_pb_far)
    cv.addLayout(r4)

    dlg.btn_tab8_hq_playblast = QtWidgets.QPushButton("高清拍屏 (VP2 AO/8xMSAA · 拍完自动还原流畅视口)")
    dlg.btn_tab8_hq_playblast.setMinimumHeight(32)
    dlg.btn_tab8_hq_playblast.setToolTip("调用 configure_vp2_hq_playblast 拍屏（可选同步导出纯净 ComfyUI 深度图），结束自动调用 restore_vp2_state 还原轻量视口")
    dlg.btn_tab8_hq_playblast.clicked.connect(lambda: on_run_clean_playblast(dlg))
    cv.addWidget(dlg.btn_tab8_hq_playblast)
    lay.addWidget(cam_box)


def build_animator_tools_tab(dlg):
    """Build Tab 8 inside `dlg.tabs` and attach refresh hooks for `_refresh_scene_controllers`."""
    tab = QtWidgets.QWidget()
    outer_lay = QtWidgets.QVBoxLayout(tab)
    outer_lay.setContentsMargins(0, 0, 0, 0)
    scroll = QtWidgets.QScrollArea()
    scroll.setWidgetResizable(True)
    inner = QtWidgets.QWidget()
    lay = QtWidgets.QVBoxLayout(inner)
    scroll.setWidget(inner)
    outer_lay.addWidget(scroll)

    _build_shot_sculpt_group(dlg, lay)
    _build_contact_squish_group(dlg, lay)
    _build_undress_group(dlg, lay)
    _build_overlap_and_snap_groups(dlg, lay)
    _build_camera_playblast_group(dlg, lay)
    lay.addStretch(1)
    dlg.tabs.addTab(tab, "8. 修型/脱衣/动画")

    dlg._refresh_sculpt_keys_list = lambda: refresh_sculpt_keys_list(dlg)
    dlg._refresh_squish_list = lambda select_ctrl=None: refresh_squish_list(dlg, select_ctrl=select_ctrl)


def on_begin_shot_sculpt(dlg):
    from .shot_sculpt import begin_shot_sculpt
    try:
        rad = float(dlg.dsb_sculpt_radius.value())
        info = begin_shot_sculpt(mesh_tr=None, soft_radius=rad)
        if info.get("ok"):
            dlg.btn_sculpt_finish.setEnabled(True)
            dlg.lbl_sculpt_status.setText(f"修型中：{info.get('target_name')} @ f{info.get('frame', 0):.0f}（软选择半径 {info.get('soft_radius', rad):.1f}cm）")
            dlg._append_log(f"[镜头修型] 已开启 {info.get('mesh_tr')} -> {info.get('bs_node')}.{info.get('target_name')}（请自由拖动顶点后点『完成并 K 帧烘焙』）。")
    except Exception as exc:
        dlg._append_log(f"[镜头修型] 开启失败: {exc}")


def on_finish_shot_sculpt(dlg):
    from .shot_sculpt import finish_shot_sculpt
    try:
        info = finish_shot_sculpt(fade_in=int(dlg.spn_sculpt_fade_in.value()), fade_out=int(dlg.spn_sculpt_fade_out.value()))
        dlg.btn_sculpt_finish.setEnabled(False)
        moved = int(info.get("moved_verts", 0))
        if moved > 0:
            dlg.lbl_sculpt_status.setText(f"已烘焙：{info.get('target_name')}（{moved} 顶点，最大 {info.get('max_displacement', 0):.3f}cm）")
            dlg._append_log(f"[镜头修型] 已烘焙 {info.get('bs_node')}.{info.get('target_name')}（位移 {moved} 顶点，最大 {info.get('max_displacement', 0):.4f}cm，K帧 {info.get('keyframes')}）。")
        else:
            dlg.lbl_sculpt_status.setText("状态：未检测到顶点位移，已退出修型会话")
            dlg._append_log("[镜头修型] 未检测到顶点位移，未写入空目标。")
        refresh_sculpt_keys_list(dlg)
    except Exception as exc:
        dlg.btn_sculpt_finish.setEnabled(False)
        dlg._append_log(f"[镜头修型] 烘焙失败: {exc}")


def refresh_sculpt_keys_list(dlg):
    if not hasattr(dlg, "lst_sculpt_keys"):
        return
    try:
        from .shot_sculpt import list_shot_sculpt_keys
        entries = list_shot_sculpt_keys(mesh_tr=None)
    except Exception as exc:
        dlg._append_log(f"[镜头修型] 扫描列表失败: {exc}")
        entries = []
    dlg._shot_sculpt_entries = list(entries)
    dlg.lst_sculpt_keys.clear()
    for e in entries:
        kfs = ",".join(f"{t:g}" for t in (e.get("keyframes") or []))
        dlg.lst_sculpt_keys.addItem(f"[{e['bs_node']}] {e['target_name']} | 权重={e.get('weight', 0):.2f} | K帧=[{kfs}]")


def _on_select_sculpt_bs(dlg):
    row = dlg.lst_sculpt_keys.currentRow()
    if 0 <= row < len(dlg._shot_sculpt_entries):
        dlg._select_ctrl(dlg._shot_sculpt_entries[row].get("bs_node", ""))


def _on_delete_shot_sculpt(dlg):
    from .shot_sculpt import delete_shot_sculpt_target
    row = dlg.lst_sculpt_keys.currentRow()
    if not (0 <= row < len(dlg._shot_sculpt_entries)):
        dlg._append_log("[镜头修型] 请先在列表中选择要删除的修型目标。")
        return
    e = dlg._shot_sculpt_entries[row]
    ok = delete_shot_sculpt_target(str(e["bs_node"]), str(e["target_name"]))
    dlg._append_log(f"[镜头修型] {'已删除' if ok else '未找到或删除失败'}: {e['bs_node']}.{e['target_name']}。")
    refresh_sculpt_keys_list(dlg)


def _on_create_contact_squish(dlg):
    from .contact_squish import create_contact_squish
    try:
        zone, rad = str(dlg.cmb_squish_zone.currentData() or "chest"), float(dlg.dsb_squish_radius.value())
        ctrl = create_contact_squish(target_mesh=None, zone=zone, attach_to=None, radius_cm=rad, prefix=dlg._active_char_prefix() or "")
        dlg._append_log(f"[压陷软肉] 已创建 ({zone}, R={rad:.1f}cm): {ctrl}")
        refresh_squish_list(dlg, select_ctrl=ctrl)
    except Exception as exc:
        dlg._append_log(f"[压陷软肉] 创建失败: {exc}")


def refresh_squish_list(dlg, select_ctrl: Optional[str] = None):
    if not hasattr(dlg, "lst_squish_ctrls"):
        return
    ctrls = sorted(cmds.ls("*_Squish_*_CTRL", type="transform", long=True, recursive=True) or [])
    dlg._squish_ctrls = list(ctrls)
    dlg.lst_squish_ctrls.blockSignals(True)
    try:
        dlg.lst_squish_ctrls.clear()
        sel_row = -1
        for i, c in enumerate(ctrls):
            dlg.lst_squish_ctrls.addItem(c.split("|")[-1])
            if select_ctrl and (c == select_ctrl or c.split("|")[-1] == select_ctrl.split("|")[-1]):
                sel_row = i
        if sel_row >= 0:
            dlg.lst_squish_ctrls.setCurrentRow(sel_row)
        elif ctrls:
            dlg.lst_squish_ctrls.setCurrentRow(0)
    finally:
        dlg.lst_squish_ctrls.blockSignals(False)
    _sync_squish_ui(dlg)


def _current_squish_ctrl(dlg) -> Optional[str]:
    row = dlg.lst_squish_ctrls.currentRow() if hasattr(dlg, "lst_squish_ctrls") else -1
    if 0 <= row < len(dlg._squish_ctrls):
        c = dlg._squish_ctrls[row]
        return c if cmds.objExists(c) else None
    return None


def _sync_squish_ui(dlg):
    ctrl = _current_squish_ctrl(dlg)
    for w_n in ("chk_squish_en", "chk_squish_show", "sld_squish_strength", "sld_squish_rad"):
        if hasattr(dlg, w_n):
            getattr(dlg, w_n).setEnabled(bool(ctrl))
    if not ctrl:
        return
    dlg._updating_ui = True
    try:
        if cmds.attributeQuery("SquishEnable", node=ctrl, exists=True):
            dlg.chk_squish_en.setChecked(bool(cmds.getAttr(f"{ctrl}.SquishEnable")))
        if cmds.attributeQuery("ShowBall", node=ctrl, exists=True):
            dlg.chk_squish_show.setChecked(bool(cmds.getAttr(f"{ctrl}.ShowBall")))
        if cmds.attributeQuery("SquishStrength", node=ctrl, exists=True):
            dlg.sld_squish_strength.setValue(int(round(float(cmds.getAttr(f"{ctrl}.SquishStrength")) * 100.0)))
        if cmds.attributeQuery("SquishRadius", node=ctrl, exists=True):
            dlg.sld_squish_rad.setValue(int(round(float(cmds.getAttr(f"{ctrl}.SquishRadius")) * 10.0)))
    finally:
        dlg._updating_ui = False


def _on_squish_attr(dlg, attr: str, val):
    if dlg._updating_ui:
        return
    ctrl = _current_squish_ctrl(dlg)
    if ctrl and cmds.attributeQuery(attr, node=ctrl, exists=True):
        cmds.setAttr(f"{ctrl}.{attr}", val)


def _on_select_squish_ctrl(dlg):
    ctrl = _current_squish_ctrl(dlg)
    dlg._select_ctrl(ctrl) if ctrl else dlg._append_log("[压陷软肉] 请先在列表中选择一个压陷球控制器。")


def _on_snap_squish(dlg):
    from .contact_squish import snap_squish_ball_to_target
    ctrl = _current_squish_ctrl(dlg)
    if not ctrl:
        dlg._append_log("[压陷软肉] 请先在列表中选择一个压陷球控制器。")
        return
    sel = [s for s in (cmds.ls(sl=True, long=True) or []) if s != ctrl and s.split("|")[-1] != ctrl.split("|")[-1]]
    if not sel:
        dlg._append_log("[压陷软肉] 请先在视口选中要吸附的目标物体。")
        return
    ok = snap_squish_ball_to_target(ctrl, sel[0])
    dlg._append_log(f"[压陷软肉] {'已吸附并约束' if ok else '吸附失败'}: {ctrl.split('|')[-1]} → {sel[0].split('|')[-1]}。")


def _on_cleanup_squish(dlg):
    from .contact_squish import cleanup_contact_squish
    pref = dlg._active_char_prefix() or ""
    dlg._append_log(f"[压陷软肉] 已清理 {cleanup_contact_squish(prefix=pref)} 个节点（前缀: {pref or '全部'}）。")
    refresh_squish_list(dlg)


def _on_undress_pin(dlg):
    from .cloth_undress import create_surface_slide_pin
    try:
        res = create_surface_slide_pin(None, float(dlg.dsb_pin_radius.value()), float(dlg.dsb_pin_offset.value()), dlg._active_char_prefix() or "")
        dlg._append_log(f"[拉衣图钉] 已创建: {res.get('ctrl', '')} (服装: {res.get('garment', '')}；半径 {res.get('radius_cm', 0):.1f}cm)")
    except Exception as exc:
        dlg._append_log(f"[拉衣图钉] 失败: {exc}")


def _on_undress_zip(dlg):
    from .cloth_undress import cut_garment_center_zipper
    try:
        res = cut_garment_center_zipper(None, dlg._active_char_prefix() or "")
        dlg._append_log(f"[居中拉链] 已切开: {res.get('zipper_ctrl', '')} (左右瓣已保留权重)")
    except Exception as exc:
        dlg._append_log(f"[居中拉链] 失败: {exc}")


def _on_undress_repel(dlg):
    from .cloth_undress import create_cloth_repel_ball
    try:
        sel = cmds.ls(selection=True, type="transform", long=True) or []
        garment = sel[0] if len(sel) >= 1 else None
        attach_to = sel[1] if len(sel) >= 2 else None
        rad = float(dlg.dsb_pin_radius.value())
        res = create_cloth_repel_ball(garment, attach_to, rad, dlg._active_char_prefix() or "")
        ext = f"，已挂载到 {attach_to.split('|')[-1]}" if attach_to else ""
        dlg._append_log(f"[斥衣球] 已创建: {res.get('ctrl', '')} (服装: {res.get('garment', '')}，半径 {rad:.1f}cm{ext})")
    except Exception as exc:
        dlg._append_log(f"[斥衣球] 失败: {exc}")


def _on_undress_ncloth(dlg):
    from .cloth_undress import setup_ncloth_undress_lower
    try:
        res = setup_ncloth_undress_lower(None, dlg._active_char_prefix() or "")
        dlg._append_log(f"[nCloth脱衣] 已建立: {res.get('undress_ctrl', '')} / {res.get('ncloth', '')}（已联动实时蒙皮服装）")
    except Exception as exc:
        dlg._append_log(f"[nCloth脱衣] 失败: {exc}")


def _on_undress_bake(dlg):
    from .cloth_undress import bake_undress_ncloth_to_cache
    try:
        dlg._append_log(f"[nCache烘焙] 已输出缓存: {bake_undress_ncloth_to_cache(None, None, None)}")
    except Exception as exc:
        dlg._append_log(f"[nCache烘焙] 失败: {exc}")


def _on_undress_handheld(dlg):
    from .cloth_undress import duplicate_garment_as_handheld_cloth
    try:
        res = duplicate_garment_as_handheld_cloth(None, dlg._active_char_prefix() or "")
        dlg._append_log(f"[手持衣物] 已复制: {res.get('ctrl', '')} / {res.get('mesh', '')}")
    except Exception as exc:
        dlg._append_log(f"[手持衣物] 失败: {exc}")


def _on_undress_patch(dlg):
    from .cloth_undress import setup_peelable_patch
    try:
        side = str(dlg.cmb_patch_side.currentData() or "L")
        res = setup_peelable_patch(None, side, True, dlg._active_char_prefix() or "")
        dlg._append_log(f"[可揭贴片] 已创建 ({side}): {res.get('ctrl', '')}")
    except Exception as exc:
        dlg._append_log(f"[可揭贴片] 失败: {exc}")


def _on_undress_clean(dlg):
    from .cloth_undress import cleanup_undress_fx
    try:
        res = cleanup_undress_fx(dlg._active_char_prefix() or "", None)
        dlg._append_log(f"[脱衣清理] 已移除 {res.get('removed_nodes', 0)} 个节点，恢复遮罩: {res.get('restored_masks', 0)}")
    except Exception as exc:
        dlg._append_log(f"[脱衣清理] 失败: {exc}")


def _on_overlap_bake(dlg):
    from .overlap_baker import bake_overlap_chain
    try:
        res = bake_overlap_chain(None, float(dlg.dsb_ov_lag.value()), float(dlg.dsb_ov_over.value()), float(dlg.dsb_ov_amp.value()), None, None, "KK_Overlap_Layer")
        dlg._append_log(f"[惯性烘焙] 已写入动画层 {res.get('layer')}（控制器 {len(res.get('ctrls', []))} 个，属性 {res.get('keyed_attrs', 0)} 个，帧 {res.get('range')}，模式 {res.get('driver_mode', 'local')}）。")
    except Exception as exc:
        dlg._append_log(f"[惯性烘焙] 失败: {exc}")


def _on_overlap_clear(dlg):
    from .overlap_baker import clear_overlap_layer
    dlg._append_log("[惯性烘焙] 已删除 KK_Overlap_Layer。" if clear_overlap_layer("KK_Overlap_Layer") else "[惯性烘焙] 当前场景无 KK_Overlap_Layer。")


def _on_refresh_space_options(dlg):
    from .anim_snap import detect_space_attr
    try:
        node, attr_name, labels = detect_space_attr(None)
        if not attr_name or not labels:
            dlg._detected_space_attr = ""
            dlg._append_log(f"[空间切换] {node.split('|')[-1]} 未检测到 Space / AttachToHand / FollowAttach 枚举属性。")
            return
        dlg._detected_space_attr = attr_name
        cur_val = int(cmds.getAttr(f"{node}.{attr_name}"))
        dlg.cmb_space_val.blockSignals(True)
        try:
            dlg.cmb_space_val.clear()
            for idx_e, raw_e in enumerate(labels):
                dlg.cmb_space_val.addItem(_pretty_space_label(raw_e, idx_e), idx_e)
            if 0 <= cur_val < dlg.cmb_space_val.count():
                dlg.cmb_space_val.setCurrentIndex(cur_val)
        finally:
            dlg.cmb_space_val.blockSignals(False)
        dlg._append_log(f"[空间切换] 已读取 {node.split('|')[-1]}.{attr_name}（当前={cur_val}，共 {len(labels)} 项）。")
    except Exception as exc:
        dlg._append_log(f"[空间切换] 读取失败: {exc}")


def _on_anim_switch_space(dlg):
    from .anim_snap import detect_space_attr, switch_space_seamless
    try:
        node, attr_name, labels = detect_space_attr(None)
        if not attr_name:
            raise RuntimeError(f"节点 {node.split('|')[-1]} 不存在空间切换属性（Space / AttachToHand / FollowAttach）。")
        raw_idx = dlg.cmb_space_val.currentData()
        target_idx = int(raw_idx) if raw_idx is not None else int(dlg.cmb_space_val.currentIndex())
        if labels and target_idx >= len(labels):
            target_idx = len(labels) - 1
        ok = switch_space_seamless(node, attr_name, target_idx, True)
        lbl_txt = _pretty_space_label(labels[target_idx], target_idx) if (labels and 0 <= target_idx < len(labels)) else str(target_idx)
        dlg._append_log(f"[空间切换] {'已无缝切换 ' + node.split('|')[-1] + '.' + attr_name + ' -> ' + lbl_txt if ok else '切换未生效'}")
    except Exception as exc:
        dlg._append_log(f"[空间切换] 失败: {exc}")


def _on_anim_match_ik_fk(dlg, to_ik: bool):
    from .anim_snap import match_ik_fk_seamless
    try:
        limb = str(dlg.cmb_snap_limb.currentData() or "Arm_L")
        ok = match_ik_fk_seamless(dlg._active_char_prefix() or "", limb, bool(to_ik), True)
        dlg._append_log(f"[IK/FK切换] {limb} -> {'IK' if to_ik else 'FK'}: {'成功' if ok else '未找到对应控制器'}")
    except Exception as exc:
        dlg._append_log(f"[IK/FK切换] 失败: {exc}")


def _on_anim_pin_world(dlg):
    from .anim_snap import pin_ctrl_world_range
    try:
        sel = cmds.ls(selection=True, type="transform", long=True) or []
        ctrl = sel[0] if len(sel) >= 1 else None
        target = sel[1] if len(sel) >= 2 else None
        res = pin_ctrl_world_range(ctrl, None, None, target)
        dlg._append_log(f"[钉死手脚] 已钉死 {res.get('ctrl')} 帧范围 {res.get('range')} -> {res.get('target')}")
    except Exception as exc:
        dlg._append_log(f"[钉死手脚] 失败: {exc}")


def _on_anim_bake_legs_ik(dlg):
    from .anim_snap import bake_fk_legs_to_grounded_ik
    try:
        res = bake_fk_legs_to_grounded_ik(dlg._active_char_prefix() or "", None, None, float(dlg.dsb_floor_y.value()))
        dlg._append_log(f"[贴地IK烘焙] 已完成 {res}")
    except Exception as exc:
        dlg._append_log(f"[贴地IK烘焙] 失败: {exc}")


def _on_split_faces_to_acc(dlg):
    from .ctrl_outfit import split_selected_faces_to_accessory_ctrl
    try:
        ctrl = split_selected_faces_to_accessory_ctrl(prefix=dlg._active_char_prefix() or "")
        dlg._append_log(f"[拆分饰品] 已创建独立饰品控制器: {ctrl}")
        dlg._refresh_scene_controllers()
    except Exception as exc:
        dlg._append_log(f"[拆分饰品] 失败: {exc}")


def _on_create_cinema_camera(dlg):
    from .cam_playblast import create_handheld_cinema_camera
    try:
        res = create_handheld_cinema_camera(
            focal_length=float(dlg.dsb_cam_focal.value()),
            sway_amp=float(dlg.dsb_cam_sway_amp.value()),
            sway_rate=float(dlg.dsb_cam_sway_rate.value()),
            enable_dof=bool(dlg.chk_cam_dof.isChecked()),
            f_stop=float(dlg.dsb_cam_fstop.value()),
            prefix=dlg._active_char_prefix() or None,
        )
        dlg._append_log(
            f"[电影相机] 已创建 {res.get('camera')}（晃动父组 {res.get('sway_group')}，对焦器 {res.get('focus_locator')}，"
            f"DOF={res.get('dof_enabled')}，微晃节点={res.get('oscillator')} @ {res.get('fps_at_build'):g}fps；相机本体可自由推拉旋转）。"
        )
    except Exception as exc:
        dlg._append_log(f"[电影相机] 创建失败: {exc}")


def on_run_clean_playblast(dlg):
    from .cam_playblast import run_clean_hd_playblast
    export_depth = bool(dlg.chk_pb_depth.isChecked()) if hasattr(dlg, "chk_pb_depth") else False
    near_cm = float(dlg.dsb_pb_near.value()) if hasattr(dlg, "dsb_pb_near") else 40.0
    far_cm = float(dlg.dsb_pb_far.value()) if hasattr(dlg, "dsb_pb_far") else 500.0
    res_wh = dlg.cmb_pb_res.currentData() if hasattr(dlg, "cmb_pb_res") else (1920, 1080)
    w, h = res_wh if (isinstance(res_wh, (tuple, list)) and len(res_wh) == 2) else (1920, 1080)
    try:
        res = run_clean_hd_playblast(
            width=int(w),
            height=int(h),
            export_depth_pass=export_depth,
            depth_near_cm=near_cm,
            depth_far_cm=far_cm,
            viewer=True,
        )
        vp = res.get("vp2_info") or {}
        dlg._append_log(
            f"[高清拍屏] {w}x{h} | VP2={vp.get('transparency')}/{vp.get('aa_samples')}xMSAA, "
            f"Beauty={res.get('beauty_path') or '(batch)'}, "
            f"Depth={res.get('depth_path') or ('未勾选' if not export_depth else '(batch)')} "
            f"(已自动跳过 {res.get('skipped_depth_cards', 0)} 个透明面片), "
            f"已还原视口={res.get('restored_vp2')}。"
        )
    except Exception as exc:
        dlg._append_log(f"[高清拍屏] 失败: {exc}")
