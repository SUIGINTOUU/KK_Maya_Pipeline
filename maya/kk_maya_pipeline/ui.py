"""Commercial 5-Tab PySide6 / PySide2 Maya Picker & Importer GUI (v3.3).

Tabs:
1. 导入与绑定 (Import & Rig): Official ADV / ADV-Style / HIK, Secondary FK + Clothes/Acc-Only Local Physics, animeToon Shader
2. 服装切换与穿脱 (Outfit & Intimate): OutfitSlot, 9 garments Off/Half/On, Accessories, Auto BodyAlphaMask, AutoFlattenNipple, Intimate Driver
3. 商用表情 Picker (Face): Quick Mood Presets, Sliders (synced with Side Board + On-Face Pinyin Controls), FX toggles
4. 飘带FK与局部物理 (Secondary FK & Local Physics): Global + Category + Per-Chain Local Dyn_* Off switches & Select-Entire-Chain tools
5. 头顶总控开关 (Touding_Zongkong): Individual Pinyin visibility toggles for every controller/panel/FK/model lock!
"""

import json
import os
import traceback
from typing import Dict, List, Optional

import maya.cmds as cmds
import maya.OpenMayaUI as omui

try:
    from PySide6 import QtCore, QtWidgets
    from shiboken6 import wrapInstance
except ImportError:
    from PySide2 import QtCore, QtWidgets
    from shiboken2 import wrapInstance

from .controllers import CLOTHES_ATTR_INFO
from .importer import ImportOptions, import_character
from .materials import setup_anime_viewport
from .rig_adv import find_adv_install_dir


DEFAULT_EXPORT_DIR = r"F:\KK\KKGAME\Export_Maya"
WINDOW_OBJECT_NAME = "KKMayaPipelineWindow"
SLIDER_RAIL_HEIGHT = 2.6

# Commercial Quick Mood Presets -> {slider_id: value_0_to_1}
MOOD_PRESETS: List[tuple] = [
    ("默认", {}),
    ("微笑", {"Eye_Happy": 0.5, "Mouth_Gentle": 1.0}),
    ("大笑", {"Eye_Smile": 1.0, "Mouth_Smile": 1.0}),
    ("左眨眼", {"Blink_L": 1.0, "Mouth_Gentle": 0.7}),
    ("右眨眼", {"Blink_R": 1.0, "Mouth_Gentle": 0.7}),
    ("闭眼", {"Blink_Both": 1.0}),
    ("猫嘴 :3", {"Eye_Happy": 0.6, "Mouth_Cat": 1.0}),
    ("生气", {"Brow_Angry": 1.0, "Eye_Angry": 1.0, "Mouth_Angry": 0.8}),
    ("委屈", {"Brow_Sad": 1.0, "Eye_Sad": 1.0, "Mouth_Sad": 0.8}),
    ("惊讶", {"Brow_Surp": 1.0, "Mouth_Surp": 0.9}),
    ("亲亲", {"Blink_Both": 0.8, "Mouth_Kiss": 1.0}),
    ("吐舌", {"Blink_L": 1.0, "Mouth_Tongue": 1.0}),
]


def _get_maya_main_window():
    ptr = omui.MQtUtil.mainWindow()
    if ptr is not None:
        return wrapInstance(int(ptr), QtWidgets.QWidget)
    return None


def _find_latest_manifest(root_dir: str) -> str:
    if not root_dir or not os.path.isdir(root_dir):
        return ""
    best_path = ""
    best_mtime = -1.0
    try:
        for entry in os.listdir(root_dir):
            cand = os.path.join(root_dir, entry, "kk_maya_manifest.json")
            if os.path.isfile(cand):
                mt = os.path.getmtime(cand)
                if mt > best_mtime:
                    best_mtime = mt
                    best_path = cand
    except Exception:
        pass
    return best_path


def _parse_enum_names(node: str, attr: str) -> List[str]:
    try:
        raw = cmds.attributeQuery(attr, node=node, listEnum=True)
        if raw:
            return raw[0].split(":")
    except Exception:
        pass
    return []


class KKMayaPipelineDialog(QtWidgets.QDialog):
    def __init__(self, parent=None):
        super().__init__(parent or _get_maya_main_window())
        self.setObjectName(WINDOW_OBJECT_NAME)
        self.setWindowTitle("KK -> Maya 2025 商用级 ADV 绑定与控制面板 v3.6")
        self.resize(555, 770)
        self.setWindowFlags(self.windowFlags() ^ QtCore.Qt.WindowContextHelpButtonHint)

        self._slot_checkboxes: List[tuple] = []
        self._updating_ui = False
        self._local_dyn_checks: Dict[str, QtWidgets.QCheckBox] = {}
        self._face_board_sliders: Dict[str, QtWidgets.QSlider] = {}
        self._intimate_sliders: Dict[str, QtWidgets.QSlider] = {}
        self._overhead_checks: Dict[str, QtWidgets.QCheckBox] = {}

        self._build_ui()
        latest = _find_latest_manifest(DEFAULT_EXPORT_DIR)
        if latest:
            self.edt_manifest.setText(latest)
            self._load_manifest_preview(latest)
        self._refresh_scene_controllers()

    def _build_ui(self):
        main_layout = QtWidgets.QVBoxLayout(self)
        self.tabs = QtWidgets.QTabWidget()
        main_layout.addWidget(self.tabs)

        self._build_import_tab()
        self._build_outfit_tab()
        self._build_face_tab()
        self._build_secondary_physics_tab()
        self._build_overhead_master_tab()

    # =========================================================================
    # Tab 1: Import & Rig
    # =========================================================================
    def _build_import_tab(self):
        tab = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(tab)

        # --- Live Bridge (Game <-> Maya) ---
        lb_grp = QtWidgets.QGroupBox("Live Bridge (直连运行中的恋活游戏)")
        lb_lay = QtWidgets.QHBoxLayout(lb_grp)
        self.spn_bridge_port = QtWidgets.QSpinBox()
        self.spn_bridge_port.setRange(1024, 65535)
        self.spn_bridge_port.setValue(17890)
        self.spn_bridge_port.setFixedWidth(72)
        self.cmb_bridge_items = QtWidgets.QComboBox()
        self.cmb_bridge_items.setMinimumWidth(160)
        btn_lb_refresh = QtWidgets.QPushButton("检测游戏场景")
        btn_lb_refresh.clicked.connect(self._on_bridge_refresh)
        btn_lb_pull = QtWidgets.QPushButton("一键拉取并导入")
        btn_lb_pull.clicked.connect(self._on_bridge_pull)
        self.lbl_bridge_status = QtWidgets.QLabel("未连接")
        lb_lay.addWidget(QtWidgets.QLabel("端口:"))
        lb_lay.addWidget(self.spn_bridge_port)
        lb_lay.addWidget(self.cmb_bridge_items, 1)
        lb_lay.addWidget(btn_lb_refresh)
        lb_lay.addWidget(btn_lb_pull)
        lb_lay.addWidget(self.lbl_bridge_status)
        lay.addWidget(lb_grp)

        row_m = QtWidgets.QHBoxLayout()
        row_m.addWidget(QtWidgets.QLabel("清单文件:"))
        self.edt_manifest = QtWidgets.QLineEdit()
        self.edt_manifest.setPlaceholderText("选择 kk_maya_manifest.json ...")
        btn_browse = QtWidgets.QPushButton("浏览...")
        btn_browse.clicked.connect(self._on_browse_manifest)
        row_m.addWidget(self.edt_manifest, 1)
        row_m.addWidget(btn_browse)
        lay.addLayout(row_m)

        self.lbl_char_info = QtWidgets.QLabel("未加载清单")
        lay.addWidget(self.lbl_char_info)

        slot_grp = QtWidgets.QGroupBox("选择要导入的服装槽位")
        slot_v = QtWidgets.QVBoxLayout(slot_grp)
        self.slot_scroll = QtWidgets.QScrollArea()
        self.slot_scroll.setWidgetResizable(True)
        self.slot_scroll.setMaximumHeight(95)
        self.slot_container = QtWidgets.QWidget()
        self.slot_container_lay = QtWidgets.QVBoxLayout(self.slot_container)
        self.slot_container_lay.setContentsMargins(4, 4, 4, 4)
        self.slot_scroll.setWidget(self.slot_container)
        slot_v.addWidget(self.slot_scroll)
        lay.addWidget(slot_grp)

        opt_grp = QtWidgets.QGroupBox("商用级自动绑定选项")
        opt_lay = QtWidgets.QVBoxLayout(opt_grp)

        row_rig = QtWidgets.QHBoxLayout()
        row_rig.addWidget(QtWidgets.QLabel("身体主绑定:"))
        self.cmb_rig_mode = QtWidgets.QComboBox()
        adv_found = find_adv_install_dir()
        if adv_found:
            self.cmb_rig_mode.addItem("官方 AdvancedSkeleton 自动拟合驱动 + 扭转骨 (已检测到本机 ADV，推荐)", "adv_official")
            self.cmb_rig_mode.addItem("ADV 风格内置控制绑定 (免插件备用)", "adv_style")
        else:
            self.cmb_rig_mode.addItem("ADV 风格内置控制绑定 (IK/FK/脚部滚转/手指/视线，免插件推荐)", "adv_style")
            self.cmb_rig_mode.addItem("官方 AdvancedSkeleton 自动拟合驱动 (未检测到 ADV，将自动回退内置)", "adv_official")
        self.cmb_rig_mode.addItem("Maya HumanIK (HIK 全身骨骼 + Control Rig)", "hik")
        self.cmb_rig_mode.addItem("仅保留原蒙皮骨骼 (无额外控制器)", "none")
        row_rig.addWidget(self.cmb_rig_mode, 1)

        self.chk_outfit_ctrl = QtWidgets.QCheckBox("创建服装槽位与穿/半/脱控制器 (CTRL_Outfit)")
        self.chk_outfit_ctrl.setChecked(True)
        self.chk_face_ctrl = QtWidgets.QCheckBox("创建商用 3D 视口表情滑块板 + 原生表情预设 (CTRL_Face)")
        self.chk_face_ctrl.setChecked(True)
        self.chk_sec_fk = QtWidgets.QCheckBox("为头发/饰品/裙摆/飘带/胸臀创建商用 FK 控制链 (含整体弯曲总控)")
        self.chk_sec_fk.setChecked(True)
        self.chk_cloth_dyn = QtWidgets.QCheckBox("额外为【仅服装与饰品】叠加无损 nHair 物理层 (默认关闭，支持单链局部开关)")
        self.chk_cloth_dyn.setChecked(True)

        row_shd = QtWidgets.QHBoxLayout()
        row_shd.addWidget(QtWidgets.QLabel("材质质感:"))
        self.cmb_shader = QtWidgets.QComboBox()
        self.cmb_shader.addItem("二次元动漫质感 (animeToon - 暖阴影+防发白，推荐)", "animeToon")
        self.cmb_shader.addItem("标准 PBR (standardSurface)", "standardSurface")
        self.cmb_shader.addItem("轻量视口 (lambert)", "lambert")
        row_shd.addWidget(self.cmb_shader, 1)

        opt_lay.addLayout(row_rig)
        for w in (self.chk_outfit_ctrl, self.chk_face_ctrl, self.chk_sec_fk, self.chk_cloth_dyn):
            opt_lay.addWidget(w)
        opt_lay.addLayout(row_shd)
        lay.addWidget(opt_grp)

        btn_row = QtWidgets.QHBoxLayout()
        self.btn_import = QtWidgets.QPushButton("一键导入角色并按商用标准绑定")
        self.btn_import.setMinimumHeight(38)
        self.btn_import.clicked.connect(self._on_run_import)
        btn_vp = QtWidgets.QPushButton("优化动漫视口")
        btn_vp.setMinimumHeight(38)
        btn_vp.clicked.connect(self._on_optimize_viewport)
        btn_row.addWidget(self.btn_import, 3)
        btn_row.addWidget(btn_vp, 1)
        lay.addLayout(btn_row)

        self.txt_log = QtWidgets.QPlainTextEdit()
        self.txt_log.setReadOnly(True)
        lay.addWidget(self.txt_log, 1)

        self.tabs.addTab(tab, "1. 导入与绑定")

    # =========================================================================
    # Tab 2: Outfit & Clothes Switcher
    # =========================================================================
    def _build_outfit_tab(self):
        tab = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(tab)

        top_row = QtWidgets.QHBoxLayout()
        top_row.addWidget(QtWidgets.QLabel("场景控制器:"))
        self.cmb_outfit_ctrl = QtWidgets.QComboBox()
        self.cmb_outfit_ctrl.currentIndexChanged.connect(self._sync_outfit_ui_from_scene)
        btn_ref = QtWidgets.QPushButton("刷新")
        btn_ref.clicked.connect(self._refresh_scene_controllers)
        btn_sel = QtWidgets.QPushButton("选中")
        btn_sel.clicked.connect(lambda: self._select_ctrl(self.cmb_outfit_ctrl.currentText()))
        top_row.addWidget(self.cmb_outfit_ctrl, 1)
        top_row.addWidget(btn_ref)
        top_row.addWidget(btn_sel)
        lay.addLayout(top_row)

        slot_row = QtWidgets.QHBoxLayout()
        slot_row.addWidget(QtWidgets.QLabel("当前服装槽位:"))
        self.cmb_outfit_slot = QtWidgets.QComboBox()
        self.cmb_outfit_slot.currentIndexChanged.connect(self._on_outfit_slot_changed)
        slot_row.addWidget(self.cmb_outfit_slot, 1)
        lay.addLayout(slot_row)

        q_row = QtWidgets.QHBoxLayout()
        for lbl, st in (("全部穿上 (On)", 2), ("全部半脱 (Half)", 1), ("全部脱下 (Off)", 0)):
            b = QtWidgets.QPushButton(lbl)
            b.clicked.connect(lambda _=False, s=st: self._set_all_clothes_state(s))
            q_row.addWidget(b)
        lay.addLayout(q_row)

        g_box = QtWidgets.QGroupBox("各部位穿脱状态 (支持直接 K 帧)")
        grid = QtWidgets.QGridLayout(g_box)
        self._garment_combos = {}
        cn_labels = {
            "Top": "上衣 (Top)", "Bottom": "下装 (Bottom)", "Bra": "内衣 (Bra)",
            "Shorts": "内裤 (Shorts)", "Gloves": "手套 (Gloves)", "Pantyhose": "丝袜 (Pantyhose)",
            "Socks": "袜子 (Socks)", "ShoesInner": "室内鞋 (ShoesIn)", "ShoesOuter": "室外鞋 (ShoesOut)",
        }
        for row_i, (_, attr_name) in enumerate(CLOTHES_ATTR_INFO):
            grid.addWidget(QtWidgets.QLabel(cn_labels.get(attr_name, attr_name)), row_i, 0)
            cmb = QtWidgets.QComboBox()
            cmb.addItems(["脱下 (Off)", "半脱 (Half)", "穿着 (On)"])
            cmb.setCurrentIndex(2)
            cmb.currentIndexChanged.connect(lambda idx, a=attr_name: self._on_garment_state_changed(a, idx))
            grid.addWidget(cmb, row_i, 1)
            self._garment_combos[attr_name] = cmb
        lay.addWidget(g_box)

        self.chk_acc_vis = QtWidgets.QCheckBox("显示当前槽位饰品 (Accessories)")
        self.chk_acc_vis.setChecked(True)
        self.chk_acc_vis.toggled.connect(self._on_acc_toggled)
        lay.addWidget(self.chk_acc_vis)

        mask_row = QtWidgets.QHBoxLayout()
        mask_row.addWidget(QtWidgets.QLabel("身体防穿模遮罩:"))
        self.cmb_body_mask = QtWidgets.QComboBox()
        self.cmb_body_mask.addItems(["关闭 (全实体裸体)", "穿衣自动防穿模 (推荐，脱衣自动恢复)", "强制开启"])
        self.cmb_body_mask.setCurrentIndex(1)
        self.cmb_body_mask.currentIndexChanged.connect(self._on_body_mask_changed)
        mask_row.addWidget(self.cmb_body_mask, 1)
        lay.addLayout(mask_row)

        self.chk_auto_nip = QtWidgets.QCheckBox("穿衣自动收平乳头防止穿模 (AutoFlattenNipple，脱衣自动恢复)")
        self.chk_auto_nip.setChecked(True)
        self.chk_auto_nip.toggled.connect(self._on_auto_nip_toggled)
        lay.addWidget(self.chk_auto_nip)

        btn_key = QtWidgets.QPushButton("为当前服装状态打关键帧 (Set Keyframe)")
        btn_key.clicked.connect(self._on_key_outfit)
        lay.addWidget(btn_key)

        # Lower-Body Intimate & Nipple Detail Driver Section
        int_box = QtWidgets.QGroupBox("私处开合与乳头微调驱动 (CTRL_Intimate，支持 K 帧)")
        int_v = QtWidgets.QVBoxLayout(int_box)
        int_top = QtWidgets.QHBoxLayout()
        self.cmb_intimate_ctrl = QtWidgets.QComboBox()
        self.cmb_intimate_ctrl.currentIndexChanged.connect(self._sync_intimate_ui_from_scene)
        btn_isel = QtWidgets.QPushButton("选中私处总控")
        btn_isel.clicked.connect(lambda: self._select_ctrl(self.cmb_intimate_ctrl.currentText()))
        btn_ikey = QtWidgets.QPushButton("打关键帧")
        btn_ikey.clicked.connect(self._on_key_intimate)
        int_top.addWidget(self.cmb_intimate_ctrl, 1)
        int_top.addWidget(btn_isel)
        int_top.addWidget(btn_ikey)
        int_v.addLayout(int_top)

        i_grid = QtWidgets.QGridLayout()
        intimate_specs = [
            ("私处整体开合 (VaginaOpen)", "VaginaOpen", 0, 100),
            ("内部通道扩张 (Tongdao_Kaihe)", "Tongdao_Kaihe", 0, 100),
            ("左侧单侧拨开 (LabiaL)", "LabiaSpreadL", 0, 100),
            ("右侧单侧拨开 (LabiaR)", "LabiaSpreadR", 0, 100),
            ("后庭开合 (AnusOpen)", "AnusOpen", 0, 100),
            ("乳头挺立/内收 (NipplePush)", "NipplePush", -100, 100),
            ("乳头贴图透明度 (NippleOpacity)", "NippleOpacity", 0, 100),
            ("阴毛贴图透明度 (PubicHairOpacity)", "PubicHairOpacity", 0, 100),
            ("肌肤线条透明度 (SkinLineOpacity)", "SkinLineOpacity", 0, 100),
        ]
        for row_i, (lbl, attr, rmin, rmax) in enumerate(intimate_specs):
            i_grid.addWidget(QtWidgets.QLabel(lbl), row_i, 0)
            sld = QtWidgets.QSlider(QtCore.Qt.Horizontal)
            sld.setRange(rmin, rmax)
            sld.setValue(0)
            sld.valueChanged.connect(lambda val, a=attr: self._on_intimate_slider_changed(a, val / 100.0))
            i_grid.addWidget(sld, row_i, 1)
            self._intimate_sliders[attr] = sld

        prox_row = QtWidgets.QHBoxLayout()
        self.chk_intimate_auto = QtWidgets.QCheckBox("近距自动开合 (Zidong_Kaihe)")
        self.chk_intimate_auto.toggled.connect(lambda v: self._on_intimate_slider_changed("Zidong_Kaihe", bool(v)))
        self.chk_intimate_vis = QtWidgets.QCheckBox("显示触发定位器 (Chufa_Xianshi)")
        self.chk_intimate_vis.toggled.connect(lambda v: self._on_intimate_slider_changed("Chufa_Xianshi", bool(v)))
        btn_sel_chufa = QtWidgets.QPushButton("选中触发器")
        btn_sel_chufa.clicked.connect(self._on_select_chufa_loc)
        prox_row.addWidget(self.chk_intimate_auto)
        prox_row.addWidget(self.chk_intimate_vis)
        prox_row.addWidget(btn_sel_chufa)
        int_v.addLayout(i_grid)
        int_v.addLayout(prox_row)

        rad_row = QtWidgets.QHBoxLayout()
        rad_row.addWidget(QtWidgets.QLabel("触发半径 (Chufa_BanJing):"))
        self.sld_intimate_radius = QtWidgets.QSlider(QtCore.Qt.Horizontal)
        self.sld_intimate_radius.setRange(10, 300)
        self.sld_intimate_radius.setValue(80)
        self.sld_intimate_radius.valueChanged.connect(lambda v: self._on_intimate_slider_changed("Chufa_BanJing", v / 10.0))
        rad_row.addWidget(self.sld_intimate_radius, 1)
        int_v.addLayout(rad_row)
        lay.addWidget(int_box)

        lay.addStretch(1)
        self.tabs.addTab(tab, "2. 服装与私处驱动")

    # =========================================================================
    # Tab 3: Commercial Facial Picker
    # =========================================================================
    def _build_face_tab(self):
        tab = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(tab)

        f_top = QtWidgets.QHBoxLayout()
        f_top.addWidget(QtWidgets.QLabel("表情滑块板:"))
        self.cmb_face_ctrl = QtWidgets.QComboBox()
        self.cmb_face_ctrl.currentIndexChanged.connect(self._sync_face_ui_from_scene)
        btn_fsel = QtWidgets.QPushButton("选中3D板")
        btn_fsel.clicked.connect(lambda: self._select_ctrl(self.cmb_face_ctrl.currentText()))
        btn_fref = QtWidgets.QPushButton("刷新")
        btn_fref.clicked.connect(self._refresh_scene_controllers)
        f_top.addWidget(self.cmb_face_ctrl, 1)
        f_top.addWidget(btn_fsel)
        f_top.addWidget(btn_fref)
        lay.addLayout(f_top)

        # Quick Commercial Mood Preset Grid (4x3)
        mood_box = QtWidgets.QGroupBox("一键快捷表情预设 (同步驱动视口 3D 滑块)")
        m_grid = QtWidgets.QGridLayout(mood_box)
        for i, (mlbl, mvals) in enumerate(MOOD_PRESETS):
            btn = QtWidgets.QPushButton(mlbl)
            btn.clicked.connect(lambda _=False, v=mvals: self._apply_mood_preset(v))
            m_grid.addWidget(btn, i // 4, i % 4)
        lay.addWidget(mood_box)

        # Direct Vowel Lip-Sync (A/I/U/E/O) + Independent Blink L/R sliders
        sld_box = QtWidgets.QGroupBox("口型 (A/I/U/E/O) 与 独立眨眼滑杆")
        s_grid = QtWidgets.QGridLayout(sld_box)
        quick_sliders = [
            ("左眨眼 (Blink_L)", "Blink_L"),
            ("右眨眼 (Blink_R)", "Blink_R"),
            ("双眨眼 (Blink)", "Blink_Both"),
            ("口型 A", "Lip_A"),
            ("口型 I", "Lip_I"),
            ("口型 U", "Lip_U"),
            ("口型 E", "Lip_E"),
            ("口型 O", "Lip_O"),
        ]
        for idx, (lbl, sid) in enumerate(quick_sliders):
            r = idx // 2
            c = (idx % 2) * 2
            s_grid.addWidget(QtWidgets.QLabel(lbl), r, c)
            sld = QtWidgets.QSlider(QtCore.Qt.Horizontal)
            sld.setRange(0, 100)
            sld.setValue(0)
            sld.valueChanged.connect(lambda val, s=sid: self._on_3d_slider_changed(s, val / 100.0))
            s_grid.addWidget(sld, r, c + 1)
            self._face_board_sliders[sid] = sld
        lay.addWidget(sld_box)

        # Full Koikatsu Native Preset Dropdowns
        face_box = QtWidgets.QGroupBox("恋活全套原生眉 / 眼 / 嘴预设与特效")
        f_grid = QtWidgets.QGridLayout(face_box)
        self._face_ptn_combos = {}
        self._face_open_sliders = {}
        face_rows = [
            ("眉毛预设", "EyebrowPattern", "EyebrowOpen", 100),
            ("眼睛预设", "EyesPattern", "EyesOpen", 100),
            ("嘴巴预设", "MouthPattern", "MouthOpen", 0),
        ]
        for i, (title, ptn_a, open_a, def_v) in enumerate(face_rows):
            f_grid.addWidget(QtWidgets.QLabel(title), i * 2, 0)
            cmb = QtWidgets.QComboBox()
            cmb.currentIndexChanged.connect(lambda idx, a=ptn_a: self._set_face_attr(a, idx))
            f_grid.addWidget(cmb, i * 2, 1)
            self._face_ptn_combos[ptn_a] = cmb

            f_grid.addWidget(QtWidgets.QLabel("  开合度:"), i * 2 + 1, 0)
            sld = QtWidgets.QSlider(QtCore.Qt.Horizontal)
            sld.setRange(0, 100)
            sld.setValue(def_v)
            sld.valueChanged.connect(lambda val, a=open_a: self._set_face_attr(a, val / 100.0))
            f_grid.addWidget(sld, i * 2 + 1, 1)
            self._face_open_sliders[open_a] = sld

        fx_row = QtWidgets.QHBoxLayout()
        self._face_fx_checks = {}
        for attr, lbl in (("Tears_S", "小泪"), ("Tears_M", "中泪"), ("Tears_L", "大泪"), ("TongueVisible", "舌头"), ("FollowHead", "面板跟头")):
            chk = QtWidgets.QCheckBox(lbl)
            chk.toggled.connect(lambda v, a=attr: self._set_face_attr(a, bool(v)))
            fx_row.addWidget(chk)
            self._face_fx_checks[attr] = chk

        btn_reset_face = QtWidgets.QPushButton("恢复默认表情 (全部归零)")
        btn_reset_face.clicked.connect(self._on_reset_face)
        btn_key_face = QtWidgets.QPushButton("为当前表情打关键帧")
        btn_key_face.clicked.connect(self._on_key_face)
        f_btn_row = QtWidgets.QHBoxLayout()
        f_btn_row.addWidget(btn_reset_face)
        f_btn_row.addWidget(btn_key_face)

        fv = QtWidgets.QVBoxLayout()
        fv.addLayout(f_grid)
        fv.addLayout(fx_row)
        fv.addLayout(f_btn_row)
        face_box.setLayout(fv)
        lay.addWidget(face_box)
        lay.addStretch(1)
        self.tabs.addTab(tab, "3. 商用表情 Picker")

    # =========================================================================
    # Tab 4: Secondary FK & Per-Chain Local Physics Control
    # =========================================================================
    def _build_secondary_physics_tab(self):
        tab = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(tab)

        p_top = QtWidgets.QHBoxLayout()
        p_top.addWidget(QtWidgets.QLabel("总控节点:"))
        self.cmb_phys_ctrl = QtWidgets.QComboBox()
        self.cmb_phys_ctrl.currentIndexChanged.connect(self._sync_phys_ui_from_scene)
        btn_psel = QtWidgets.QPushButton("选中总控")
        btn_psel.clicked.connect(lambda: self._select_ctrl(self.cmb_phys_ctrl.currentText()))
        btn_pref = QtWidgets.QPushButton("刷新")
        btn_pref.clicked.connect(self._refresh_scene_controllers)
        p_top.addWidget(self.cmb_phys_ctrl, 1)
        p_top.addWidget(btn_psel)
        p_top.addWidget(btn_pref)
        lay.addLayout(p_top)

        # Global & Category Switches
        g_box = QtWidgets.QGroupBox("全局控制（物理仅作用于服装/饰品，默认关闭不破坏初始 Pose）")
        g_grid = QtWidgets.QGridLayout(g_box)
        self._phys_checks = {}
        switches = [
            ("PhysicsEnable", "启用全局物理 (nucleus，默认关)", 0, 0),
            ("ClothesPhysics", "服装/裙摆物理总开", 0, 1),
            ("AccessoryPhysics", "饰品物理总开", 1, 0),
            ("ShowSecondaryFK", "显示全部次级 FK 环", 1, 1),
            ("ShowHairFK", "显示头发 FK", 2, 0),
            ("ShowClothesFK", "显示服装飘带 FK", 2, 1),
            ("ShowAccessoryFK", "显示饰品 FK", 3, 0),
            ("ShowBustFK", "显示胸部 FK", 3, 1),
        ]
        for attr, lbl, r, c in switches:
            chk = QtWidgets.QCheckBox(lbl)
            chk.toggled.connect(lambda v, a=attr: self._set_phys_attr(a, bool(v)))
            g_grid.addWidget(chk, r, c)
            self._phys_checks[attr] = chk
        lay.addWidget(g_box)

        # Per-Chain Local Physics Off Switches
        loc_box = QtWidgets.QGroupBox("局部单链物理开关（取消勾选 = 关掉该条飘带物理，切回纯 FK）")
        loc_v = QtWidgets.QVBoxLayout(loc_box)

        loc_btn_row = QtWidgets.QHBoxLayout()
        b_all_on = QtWidgets.QPushButton("局部全开")
        b_all_off = QtWidgets.QPushButton("局部全关 (全纯FK)")
        b_all_on.clicked.connect(lambda: self._set_all_local_dyn(1.0))
        b_all_off.clicked.connect(lambda: self._set_all_local_dyn(0.0))
        loc_btn_row.addWidget(b_all_on)
        loc_btn_row.addWidget(b_all_off)
        loc_v.addLayout(loc_btn_row)

        self.local_dyn_scroll = QtWidgets.QScrollArea()
        self.local_dyn_scroll.setWidgetResizable(True)
        self.local_dyn_container = QtWidgets.QWidget()
        self.local_dyn_lay = QtWidgets.QVBoxLayout(self.local_dyn_container)
        self.local_dyn_lay.setContentsMargins(4, 4, 4, 4)
        self.local_dyn_scroll.setWidget(self.local_dyn_container)
        loc_v.addWidget(self.local_dyn_scroll)
        lay.addWidget(loc_box, 1)

        # Quick FK Chain Tools
        fk_row = QtWidgets.QHBoxLayout()
        for lbl, cat in (("选中全部头发FK", "hair"), ("选中全部服装FK", "clothes"), ("选中全部饰品FK", "accessory")):
            b = QtWidgets.QPushButton(lbl)
            b.clicked.connect(lambda _=False, c=cat: self._select_fk_category(c))
            fk_row.addWidget(b)
        lay.addLayout(fk_row)

        btn_reset_fk = QtWidgets.QPushButton("一键归零全部次级 FK 控制器 (Reset Secondary FK)")
        btn_reset_fk.clicked.connect(self._reset_all_secondary_fk)
        lay.addWidget(btn_reset_fk)

        self.tabs.addTab(tab, "4. 飘带FK与局部物理")

    # =========================================================================
    # Tab 5: Overhead Pinyin Master Controller (Touding_Zongkong)
    # =========================================================================
    def _build_overhead_master_tab(self):
        tab = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(tab)

        o_top = QtWidgets.QHBoxLayout()
        o_top.addWidget(QtWidgets.QLabel("头顶总控:"))
        self.cmb_overhead_ctrl = QtWidgets.QComboBox()
        self.cmb_overhead_ctrl.currentIndexChanged.connect(self._sync_overhead_ui_from_scene)
        btn_osel = QtWidgets.QPushButton("选中头顶总控")
        btn_osel.clicked.connect(lambda: self._select_ctrl(self.cmb_overhead_ctrl.currentText()))
        btn_oref = QtWidgets.QPushButton("刷新")
        btn_oref.clicked.connect(self._refresh_scene_controllers)
        o_top.addWidget(self.cmb_overhead_ctrl, 1)
        o_top.addWidget(btn_osel)
        o_top.addWidget(btn_oref)
        lay.addLayout(o_top)

        g_ctrl = QtWidgets.QGroupBox("控制器与面板单独开关 (Touding_Zongkong)")
        gc_grid = QtWidgets.QGridLayout(g_ctrl)
        self._overhead_checks = {}
        ctrl_toggles = [
            ("Shenti_Kongzhiqi", "身体主控制器 (Shenti_Kongzhiqi)", 0, 0),
            ("Jianbang_Kongzhiqi", "肩膀锁骨控制 (Jianbang_Kongzhiqi)", 0, 1),
            ("Shixian_Kongzhiqi", "眼睛视线控制 (Shixian_Kongzhiqi)", 1, 0),
            ("Lianbu_Kongzhiqi", "脸部表情直控 (Lianbu_Kongzhiqi)", 1, 1),
            ("Biaoqing_Mianban", "侧边表情面板 (Biaoqing_Mianban)", 2, 0),
            ("Huanzhuang_Kongzhiqi", "换装穿脱图标 (Huanzhuang_Kongzhiqi)", 2, 1),
            ("Sichu_Kongzhiqi", "私处开合图标 (Sichu_Kongzhiqi)", 3, 0),
            ("Wuli_Kongzhiqi", "物理总控图标 (Wuli_Kongzhiqi)", 3, 1),
            ("Kongzhiqi_ZhiDing", "控制器穿透置顶显示 (alwaysDrawOnTop)", 4, 0),
        ]
        for attr, lbl, r, c in ctrl_toggles:
            chk = QtWidgets.QCheckBox(lbl)
            chk.toggled.connect(lambda v, a=attr: self._set_overhead_attr(a, bool(v)))
            gc_grid.addWidget(chk, r, c)
            self._overhead_checks[attr] = chk
        lay.addWidget(g_ctrl)

        g_fk = QtWidgets.QGroupBox("次级 FK 与物理代理开关 (Ciji_FK_Kaiguan)")
        gf_grid = QtWidgets.QGridLayout(g_fk)
        fk_toggles = [
            ("Toufa_FK", "头发 FK (Toufa_FK)", 0, 0),
            ("Yifu_FK", "衣服/裙摆 FK (Yifu_FK)", 0, 1),
            ("Shipin_FK", "饰品 FK (Shipin_FK)", 1, 0),
            ("Xiongbu_FK", "胸部 FK (Xiongbu_FK)", 1, 1),
            ("Wuli_Moni", "服装/饰品物理模拟 (Wuli_Moni)", 2, 0),
        ]
        for attr, lbl, r, c in fk_toggles:
            chk = QtWidgets.QCheckBox(lbl)
            chk.toggled.connect(lambda v, a=attr: self._set_overhead_attr(a, bool(v)))
            gf_grid.addWidget(chk, r, c)
            self._overhead_checks[attr] = chk
        lay.addWidget(g_fk)

        g_mod = QtWidgets.QGroupBox("模型显示、锁定与骨骼 (Moxing_Yu_Guge)")
        gm_lay = QtWidgets.QGridLayout(g_mod)
        for attr, lbl, r, c in (
            ("Moxing_Xianshi", "显示模型 (Moxing_Xianshi)", 0, 0),
            ("Guge_Xianshi", "显示原始骨骼 (Guge_Xianshi)", 0, 1),
        ):
            chk = QtWidgets.QCheckBox(lbl)
            chk.toggled.connect(lambda v, a=attr: self._set_overhead_attr(a, bool(v)))
            gm_lay.addWidget(chk, r, c)
            self._overhead_checks[attr] = chk
        gm_lay.addWidget(QtWidgets.QLabel("模型可选状态 (Moxing_Suoding):"), 1, 0)
        self.cmb_moxing_suoding = QtWidgets.QComboBox()
        self.cmb_moxing_suoding.addItems(["0 - Zhengchang (可选)", "1 - Moban (线框模板)", "2 - Cankao (锁定参考)"])
        self.cmb_moxing_suoding.currentIndexChanged.connect(lambda idx: self._set_overhead_attr("Moxing_Suoding", idx))
        gm_lay.addWidget(self.cmb_moxing_suoding, 1, 1)
        lay.addWidget(g_mod)

        # Quick preset buttons for animators
        q_row = QtWidgets.QHBoxLayout()
        btn_only_face = QtWidgets.QPushButton("仅留脸部表情控制")
        btn_only_face.clicked.connect(self._overhead_preset_face_only)
        btn_only_body = QtWidgets.QPushButton("仅留身体主控")
        btn_only_body.clicked.connect(self._overhead_preset_body_only)
        btn_all_show = QtWidgets.QPushButton("全部显示")
        btn_all_show.clicked.connect(self._overhead_preset_show_all)
        q_row.addWidget(btn_only_face)
        q_row.addWidget(btn_only_body)
        q_row.addWidget(btn_all_show)
        lay.addLayout(q_row)

        btn_sel_onface = QtWidgets.QPushButton("选中全部 15 个脸部直控 (眉/眉心/上下眼皮/鼻/颊/嘴/嘴角/下巴/舌头)")
        btn_sel_onface.clicked.connect(self._select_on_face_controls)
        lay.addWidget(btn_sel_onface)

        lay.addStretch(1)
        self.tabs.addTab(tab, "5. 头顶总控")

    # =========================================================================
    # Event Handlers
    # =========================================================================
    def _append_log(self, msg: str):
        self.txt_log.appendPlainText(msg)
        QtWidgets.QApplication.processEvents()

    def _on_optimize_viewport(self):
        setup_anime_viewport()
        self._append_log("已开启 Viewport 2.0 动漫最佳显示 (Depth Peeling 透明排序 + 贴图显示)。")

    def _on_browse_manifest(self):
        start_dir = os.path.dirname(self.edt_manifest.text()) if self.edt_manifest.text() else DEFAULT_EXPORT_DIR
        path, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "选择 kk_maya_manifest.json", start_dir, "KK Maya 清单 (kk_maya_manifest.json);;JSON (*.json)"
        )
        if path:
            self.edt_manifest.setText(path)
            self._load_manifest_preview(path)

    def _load_manifest_preview(self, path: str):
        while self.slot_container_lay.count():
            item = self.slot_container_lay.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()
        self._slot_checkboxes = []

        if not os.path.isfile(path):
            self.lbl_char_info.setText("文件不存在")
            return
        try:
            with open(path, "r", encoding="utf-8-sig") as f:
                data = json.load(f)
            cname = data.get("characterName", "Unknown")
            outfits = data.get("outfits", [])
            base_cnt = len(data.get("baseParts", []))
            self.lbl_char_info.setText(f"角色: {cname} | 基础部件: {base_cnt} | 服装槽位: {len(outfits)}")
            for om in outfits:
                s_idx = int(om.get("slotIndex", 0))
                s_name = str(om.get("name", f"Outfit_{s_idx}"))
                chk = QtWidgets.QCheckBox(f"[{s_idx}] {s_name}")
                chk.setChecked(True)
                self.slot_container_lay.addWidget(chk)
                self._slot_checkboxes.append((s_idx, chk))
        except Exception as exc:
            self.lbl_char_info.setText(f"读取清单失败: {exc}")

    def _on_run_import(self):
        mpath = self.edt_manifest.text().strip()
        if not mpath or not os.path.isfile(mpath):
            QtWidgets.QMessageBox.warning(self, "提示", "请先选择有效的 kk_maya_manifest.json 文件。")
            return

        selected_slots = [idx for idx, chk in self._slot_checkboxes if chk.isChecked()]
        opts = ImportOptions(
            shader_type=self.cmb_shader.currentData(),
            rig_mode=self.cmb_rig_mode.currentData(),
            build_outfit_ctrl=self.chk_outfit_ctrl.isChecked(),
            build_face_ctrl=self.chk_face_ctrl.isChecked(),
            build_secondary_fk=self.chk_sec_fk.isChecked(),
            enable_clothes_acc_physics=self.chk_cloth_dyn.isChecked(),
            build_physics=self.chk_sec_fk.isChecked(),
            physics_mode="fk_plus_dyn" if self.chk_cloth_dyn.isChecked() else "fk_only",
            selected_slots=selected_slots if self._slot_checkboxes else None,
        )

        self.txt_log.clear()
        self.btn_import.setEnabled(False)
        try:
            res = import_character(mpath, options=opts, log_cb=self._append_log)
            o_short = res.outfit_ctrl.split("|")[-1] if res.outfit_ctrl else None
            f_short = res.face_ctrl.split("|")[-1] if res.face_ctrl else None
            p_short = res.physics_ctrl.split("|")[-1] if res.physics_ctrl else None
            ov_short = res.overhead_ctrl.split("|")[-1] if res.overhead_ctrl else None
            self._refresh_scene_controllers(select_outfit=o_short, select_face=f_short, select_phys=p_short, select_overhead=ov_short)
            QtWidgets.QMessageBox.information(
                self, "导入完成",
                f"角色 {res.char_name} 已按商用标准导入！\n"
                f"骨骼: {res.bone_count} | 网格: {res.mesh_count}\n"
                f"主绑定: {res.rig_type}\n"
                f"头顶总控: {ov_short or 'N/A'} | 脸部直控: {len(res.on_face_ctrls)} 个\n"
                f"次级 FK 链: {len(res.fk_chains)} 条 | 3D 表情滑块: {len(res.face_sliders)} 个"
            )
        except Exception as exc:
            tb = traceback.format_exc()
            print(tb)
            self._append_log(f"[错误] {exc}\n{tb}")
            QtWidgets.QMessageBox.critical(self, "导入失败", f"{exc}\n\n详情见日志框与 Script Editor。")
        finally:
            self.btn_import.setEnabled(True)

    def _refresh_scene_controllers(
        self,
        select_outfit: Optional[str] = None,
        select_face: Optional[str] = None,
        select_phys: Optional[str] = None,
        select_overhead: Optional[str] = None,
    ):
        self._updating_ui = True
        try:
            outfit_ctrls = cmds.ls("*_CTRL_Outfit", type="transform") or []
            face_ctrls = cmds.ls("*_CTRL_Face", type="transform") or []
            phys_ctrls = cmds.ls("*_CTRL_Physics", type="transform") or []
            intimate_ctrls = cmds.ls("*_CTRL_Intimate", type="transform") or []
            overhead_ctrls = cmds.ls("*_Touding_Zongkong", type="transform") or []
            for cmb, items, target in (
                (self.cmb_outfit_ctrl, outfit_ctrls, select_outfit),
                (self.cmb_face_ctrl, face_ctrls, select_face),
                (self.cmb_phys_ctrl, phys_ctrls, select_phys),
                (self.cmb_intimate_ctrl, intimate_ctrls, None),
                (self.cmb_overhead_ctrl, overhead_ctrls, select_overhead),
            ):
                cmb.clear()
                cmb.addItems(items)
                if target and target in items:
                    cmb.setCurrentText(target)
        finally:
            self._updating_ui = False

        self._sync_outfit_ui_from_scene()
        self._sync_intimate_ui_from_scene()
        self._sync_face_ui_from_scene()
        self._sync_phys_ui_from_scene()
        self._sync_overhead_ui_from_scene()

    def _select_ctrl(self, node: str):
        if node and cmds.objExists(node):
            cmds.select(node, replace=True)

    # --- Outfit handlers ---
    def _sync_outfit_ui_from_scene(self):
        ctrl = self.cmb_outfit_ctrl.currentText()
        if not ctrl or not cmds.objExists(ctrl):
            return
        self._updating_ui = True
        try:
            self.cmb_outfit_slot.clear()
            slots = _parse_enum_names(ctrl, "OutfitSlot")
            self.cmb_outfit_slot.addItems(slots)
            if slots:
                self.cmb_outfit_slot.setCurrentIndex(int(cmds.getAttr(f"{ctrl}.OutfitSlot")))
            for attr_name, cmb in self._garment_combos.items():
                if cmds.attributeQuery(attr_name, node=ctrl, exists=True):
                    cmb.setCurrentIndex(int(cmds.getAttr(f"{ctrl}.{attr_name}")))
            if cmds.attributeQuery("Accessories", node=ctrl, exists=True):
                self.chk_acc_vis.setChecked(bool(cmds.getAttr(f"{ctrl}.Accessories")))
            if cmds.attributeQuery("BodyAlphaMask", node=ctrl, exists=True):
                self.cmb_body_mask.setCurrentIndex(int(cmds.getAttr(f"{ctrl}.BodyAlphaMask")))
            if cmds.attributeQuery("AutoFlattenNipple", node=ctrl, exists=True):
                self.chk_auto_nip.setChecked(bool(cmds.getAttr(f"{ctrl}.AutoFlattenNipple")))
        finally:
            self._updating_ui = False

    def _on_outfit_slot_changed(self, idx: int):
        if self._updating_ui or idx < 0:
            return
        ctrl = self.cmb_outfit_ctrl.currentText()
        if ctrl and cmds.objExists(ctrl):
            cmds.setAttr(f"{ctrl}.OutfitSlot", idx)

    def _on_garment_state_changed(self, attr_name: str, state_idx: int):
        if self._updating_ui:
            return
        ctrl = self.cmb_outfit_ctrl.currentText()
        if ctrl and cmds.objExists(ctrl) and cmds.attributeQuery(attr_name, node=ctrl, exists=True):
            cmds.setAttr(f"{ctrl}.{attr_name}", state_idx)

    def _set_all_clothes_state(self, state_idx: int):
        ctrl = self.cmb_outfit_ctrl.currentText()
        if not ctrl or not cmds.objExists(ctrl):
            return
        self._updating_ui = True
        try:
            for attr_name, cmb in self._garment_combos.items():
                if cmds.attributeQuery(attr_name, node=ctrl, exists=True):
                    cmds.setAttr(f"{ctrl}.{attr_name}", state_idx)
                    cmb.setCurrentIndex(state_idx)
        finally:
            self._updating_ui = False

    def _on_acc_toggled(self, checked: bool):
        if self._updating_ui:
            return
        ctrl = self.cmb_outfit_ctrl.currentText()
        if ctrl and cmds.objExists(ctrl) and cmds.attributeQuery("Accessories", node=ctrl, exists=True):
            cmds.setAttr(f"{ctrl}.Accessories", bool(checked))

    def _on_body_mask_changed(self, idx: int):
        if self._updating_ui or idx < 0:
            return
        ctrl = self.cmb_outfit_ctrl.currentText()
        if ctrl and cmds.objExists(ctrl) and cmds.attributeQuery("BodyAlphaMask", node=ctrl, exists=True):
            cmds.setAttr(f"{ctrl}.BodyAlphaMask", idx)

    def _on_auto_nip_toggled(self, checked: bool):
        if self._updating_ui:
            return
        ctrl = self.cmb_outfit_ctrl.currentText()
        if ctrl and cmds.objExists(ctrl) and cmds.attributeQuery("AutoFlattenNipple", node=ctrl, exists=True):
            cmds.setAttr(f"{ctrl}.AutoFlattenNipple", bool(checked))

    def _on_key_outfit(self):
        ctrl = self.cmb_outfit_ctrl.currentText()
        if not ctrl or not cmds.objExists(ctrl):
            return
        attrs = ["OutfitSlot", "Accessories", "BodyAlphaMask", "AutoFlattenNipple"] + [a for _, a in CLOTHES_ATTR_INFO]
        for a in attrs:
            if cmds.attributeQuery(a, node=ctrl, exists=True):
                cmds.setKeyframe(ctrl, attribute=a)

    # --- Intimate & Nipple Driver handlers ---
    def _sync_intimate_ui_from_scene(self):
        ctrl = self.cmb_intimate_ctrl.currentText()
        if not ctrl or not cmds.objExists(ctrl):
            return
        self._updating_ui = True
        try:
            for attr, sld in self._intimate_sliders.items():
                if cmds.attributeQuery(attr, node=ctrl, exists=True):
                    sld.setValue(int(round(float(cmds.getAttr(f"{ctrl}.{attr}")) * 100)))
            if hasattr(self, "chk_intimate_auto") and cmds.attributeQuery("Zidong_Kaihe", node=ctrl, exists=True):
                self.chk_intimate_auto.setChecked(bool(cmds.getAttr(f"{ctrl}.Zidong_Kaihe")))
            if hasattr(self, "chk_intimate_vis") and cmds.attributeQuery("Chufa_Xianshi", node=ctrl, exists=True):
                self.chk_intimate_vis.setChecked(bool(cmds.getAttr(f"{ctrl}.Chufa_Xianshi")))
            if hasattr(self, "sld_intimate_radius") and cmds.attributeQuery("Chufa_BanJing", node=ctrl, exists=True):
                self.sld_intimate_radius.setValue(int(round(float(cmds.getAttr(f"{ctrl}.Chufa_BanJing")) * 10.0)))
        finally:
            self._updating_ui = False

    def _on_select_chufa_loc(self):
        ctrl = self.cmb_intimate_ctrl.currentText()
        pref = ctrl[:-len("_CTRL_Intimate")] if ctrl.endswith("_CTRL_Intimate") else ""
        cand = f"{pref}_Tongdao_Chufa_LOC" if pref else "*_Tongdao_Chufa_LOC"
        hits = cmds.ls(cand, type="transform", long=True) or []
        if hits:
            cmds.select(hits[0], replace=True)

    def _on_intimate_slider_changed(self, attr: str, val: float):
        if self._updating_ui:
            return
        ctrl = self.cmb_intimate_ctrl.currentText()
        if ctrl and cmds.objExists(ctrl) and cmds.attributeQuery(attr, node=ctrl, exists=True):
            cmds.setAttr(f"{ctrl}.{attr}", val)

    def _on_key_intimate(self):
        ctrl = self.cmb_intimate_ctrl.currentText()
        if not ctrl or not cmds.objExists(ctrl):
            return
        for attr in list(self._intimate_sliders.keys()) + ["Zidong_Kaihe", "Chufa_BanJing", "Chufa_Xianshi"]:
            if cmds.attributeQuery(attr, node=ctrl, exists=True):
                cmds.setKeyframe(ctrl, attribute=attr)

    # --- Face handlers ---
    def _face_prefix(self) -> str:
        ctrl = self.cmb_face_ctrl.currentText()
        return ctrl[:-len("_CTRL_Face")] if ctrl.endswith("_CTRL_Face") else ""

    def _find_3d_slider(self, sid: str) -> Optional[str]:
        pref = self._face_prefix()
        cand = f"{pref}_SLD_{sid}" if pref else f"*_SLD_{sid}"
        hits = cmds.ls(cand, type="transform") or []
        return hits[0] if hits else None

    def _sync_face_ui_from_scene(self):
        ctrl = self.cmb_face_ctrl.currentText()
        if not ctrl or not cmds.objExists(ctrl):
            return
        self._updating_ui = True
        try:
            for ptn_a, cmb in self._face_ptn_combos.items():
                cmb.clear()
                if cmds.attributeQuery(ptn_a, node=ctrl, exists=True):
                    cmb.addItems(_parse_enum_names(ctrl, ptn_a))
                    cmb.setCurrentIndex(int(cmds.getAttr(f"{ctrl}.{ptn_a}")))
            for open_a, sld in self._face_open_sliders.items():
                if cmds.attributeQuery(open_a, node=ctrl, exists=True):
                    sld.setValue(int(round(float(cmds.getAttr(f"{ctrl}.{open_a}")) * 100)))
            for fx_a, chk in self._face_fx_checks.items():
                if cmds.attributeQuery(fx_a, node=ctrl, exists=True):
                    chk.setChecked(bool(cmds.getAttr(f"{ctrl}.{fx_a}")))
            for sid, sld in self._face_board_sliders.items():
                node = self._find_3d_slider(sid)
                if node:
                    ty = float(cmds.getAttr(f"{node}.translateY"))
                    sld.setValue(int(round((ty / SLIDER_RAIL_HEIGHT) * 100)))
        finally:
            self._updating_ui = False

    def _set_face_attr(self, attr: str, value):
        if self._updating_ui:
            return
        ctrl = self.cmb_face_ctrl.currentText()
        if ctrl and cmds.objExists(ctrl) and cmds.attributeQuery(attr, node=ctrl, exists=True):
            cmds.setAttr(f"{ctrl}.{attr}", value)

    def _on_3d_slider_changed(self, sid: str, norm_val: float):
        if self._updating_ui:
            return
        node = self._find_3d_slider(sid)
        if node and cmds.objExists(node):
            cmds.setAttr(f"{node}.translateY", max(0.0, min(1.0, norm_val)) * SLIDER_RAIL_HEIGHT)

    def _zero_all_3d_sliders(self):
        pref = self._face_prefix()
        pat = f"{pref}_SLD_*" if pref else "*_SLD_*"
        for n in cmds.ls(pat, type="transform") or []:
            if not n.endswith("_GRP") and not n.endswith("_rail") and not n.endswith("_lbl"):
                try:
                    cmds.setAttr(f"{n}.translateY", 0.0)
                except Exception:
                    pass
        # Also reset ALL 15 On-Face Pinyin controllers cleanly!
        for sfx in (
            "Meimao_L_CTRL", "Meimao_R_CTRL", "Meixin_CTRL",
            "Yanpi_L_CTRL", "Yanpi_R_CTRL", "XiaYanpi_L_CTRL", "XiaYanpi_R_CTRL",
            "Bizi_CTRL", "Lianjia_L_CTRL", "Lianjia_R_CTRL",
            "Zuiba_CTRL", "Zuijiao_L_CTRL", "Zuijiao_R_CTRL",
            "Xiaba_CTRL", "Shetou_CTRL",
        ):
            c_pat = f"{pref}_{sfx}" if pref else f"*_{sfx}"
            for cn in cmds.ls(c_pat, type="transform") or []:
                for a in ("tx", "ty", "tz"):
                    try:
                        if not cmds.getAttr(f"{cn}.{a}", lock=True):
                            cmds.setAttr(f"{cn}.{a}", 0.0)
                    except Exception:
                        pass
                for ua in cmds.listAttr(cn, userDefined=True, keyable=True) or []:
                    try:
                        if cmds.getAttr(f"{cn}.{ua}", type=True) in ("double", "float"):
                            cmds.setAttr(f"{cn}.{ua}", 0.0)
                    except Exception:
                        pass

    def _apply_mood_preset(self, values: Dict[str, float]):
        ctrl = self.cmb_face_ctrl.currentText()
        if not ctrl or not cmds.objExists(ctrl):
            return
        self._zero_all_3d_sliders()
        # Reset base patterns to neutral 0 so sliders operate cleanly on top
        for k, v in (("EyebrowPattern", 0), ("EyebrowOpen", 1.0), ("EyesPattern", 0), ("EyesOpen", 1.0), ("MouthPattern", 0), ("MouthOpen", 0.0)):
            if cmds.attributeQuery(k, node=ctrl, exists=True):
                cmds.setAttr(f"{ctrl}.{k}", v)
        for sid, val in values.items():
            node = self._find_3d_slider(sid)
            if node and cmds.objExists(node):
                cmds.setAttr(f"{node}.translateY", max(0.0, min(1.0, val)) * SLIDER_RAIL_HEIGHT)
        self._sync_face_ui_from_scene()

    def _on_reset_face(self):
        self._apply_mood_preset({})

    def _on_key_face(self):
        ctrl = self.cmb_face_ctrl.currentText()
        if not ctrl or not cmds.objExists(ctrl):
            return
        for a in ("EyebrowPattern", "EyebrowOpen", "EyesPattern", "EyesOpen", "MouthPattern", "MouthOpen", "Tears_S", "Tears_M", "Tears_L", "TongueVisible"):
            if cmds.attributeQuery(a, node=ctrl, exists=True):
                cmds.setKeyframe(ctrl, attribute=a)
        pref = self._face_prefix()
        for n in cmds.ls(f"{pref}_SLD_*" if pref else "*_SLD_*", type="transform") or []:
            if not n.endswith("_GRP") and not n.endswith("_rail") and not n.endswith("_lbl"):
                try:
                    cmds.setKeyframe(n, attribute="translateY")
                except Exception:
                    pass

    # --- Secondary FK & Local Physics handlers ---
    def _sync_phys_ui_from_scene(self):
        ctrl = self.cmb_phys_ctrl.currentText()
        while self.local_dyn_lay.count():
            item = self.local_dyn_lay.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()
        self._local_dyn_checks = {}

        if not ctrl or not cmds.objExists(ctrl):
            return
        self._updating_ui = True
        try:
            for attr, chk in self._phys_checks.items():
                exists = cmds.attributeQuery(attr, node=ctrl, exists=True)
                chk.setEnabled(exists)
                if exists:
                    chk.setChecked(bool(cmds.getAttr(f"{ctrl}.{attr}")))

            # Populate per-chain local Dyn_* checkboxes
            user_attrs = cmds.listAttr(ctrl, userDefined=True) or []
            dyn_attrs = [a for a in user_attrs if a.startswith("Dyn_")]
            if not dyn_attrs:
                self.local_dyn_lay.addWidget(QtWidgets.QLabel("（当前角色无局部服装/饰品物理链，全部为纯 FK 控制）"))
            else:
                for da in dyn_attrs:
                    val = float(cmds.getAttr(f"{ctrl}.{da}"))
                    chk = QtWidgets.QCheckBox(f"{da[4:]}  (局部物理)")
                    chk.setChecked(val > 0.5)
                    chk.toggled.connect(lambda v, a=da: self._set_phys_attr(a, 1.0 if v else 0.0))
                    self.local_dyn_lay.addWidget(chk)
                    self._local_dyn_checks[da] = chk
            self.local_dyn_lay.addStretch(1)
        finally:
            self._updating_ui = False

    def _set_phys_attr(self, attr: str, val):
        if self._updating_ui:
            return
        ctrl = self.cmb_phys_ctrl.currentText()
        if ctrl and cmds.objExists(ctrl) and cmds.attributeQuery(attr, node=ctrl, exists=True):
            cmds.setAttr(f"{ctrl}.{attr}", val)

    def _set_all_local_dyn(self, val: float):
        ctrl = self.cmb_phys_ctrl.currentText()
        if not ctrl or not cmds.objExists(ctrl):
            return
        self._updating_ui = True
        try:
            for da, chk in self._local_dyn_checks.items():
                if cmds.attributeQuery(da, node=ctrl, exists=True):
                    cmds.setAttr(f"{ctrl}.{da}", val)
                    chk.setChecked(val > 0.5)
        finally:
            self._updating_ui = False

    def _select_fk_category(self, cat: str):
        ctrl = self.cmb_phys_ctrl.currentText()
        pref = ctrl[:-len("_CTRL_Physics")] if ctrl.endswith("_CTRL_Physics") else ""
        grp_name = f"{pref}_FK_{cat}_GRP" if pref else f"*_FK_{cat}_GRP"
        grps = cmds.ls(grp_name, long=True) or []
        if not grps:
            return
        descs = cmds.listRelatives(grps[0], allDescendents=True, type="nurbsCurve", fullPath=True) or []
        ctrls = list(dict.fromkeys(
            cmds.listRelatives(s, parent=True, fullPath=True)[0]
            for s in descs if cmds.listRelatives(s, parent=True, fullPath=True)
        ))
        if ctrls:
            cmds.select(ctrls, replace=True)

    def _reset_all_secondary_fk(self):
        ctrl = self.cmb_phys_ctrl.currentText()
        pref = ctrl[:-len("_CTRL_Physics")] if ctrl.endswith("_CTRL_Physics") else ""
        grp_name = f"{pref}_SecondaryFK_GRP" if pref else "*_SecondaryFK_GRP"
        grps = cmds.ls(grp_name, long=True) or []
        if not grps:
            return
        descs = cmds.listRelatives(grps[0], allDescendents=True, type="nurbsCurve", fullPath=True) or []
        for s in descs:
            p = cmds.listRelatives(s, parent=True, fullPath=True)
            if not p:
                continue
            node = p[0]
            for a in ("rx", "ry", "rz", "ChainBendX", "ChainBendY", "ChainBendZ"):
                if cmds.attributeQuery(a, node=node, exists=True):
                    try:
                        cmds.setAttr(f"{node}.{a}", 0.0)
                    except Exception:
                        pass

    # --- Overhead Pinyin Master handlers ---
    def _sync_overhead_ui_from_scene(self):
        ctrl = self.cmb_overhead_ctrl.currentText()
        if not ctrl or not cmds.objExists(ctrl):
            return
        self._updating_ui = True
        try:
            for attr, chk in self._overhead_checks.items():
                exists = cmds.attributeQuery(attr, node=ctrl, exists=True)
                chk.setEnabled(exists)
                if exists:
                    chk.setChecked(bool(cmds.getAttr(f"{ctrl}.{attr}")))
            if cmds.attributeQuery("Moxing_Suoding", node=ctrl, exists=True):
                self.cmb_moxing_suoding.setCurrentIndex(int(cmds.getAttr(f"{ctrl}.Moxing_Suoding")))
        finally:
            self._updating_ui = False

    def _set_overhead_attr(self, attr: str, val):
        if self._updating_ui:
            return
        ctrl = self.cmb_overhead_ctrl.currentText()
        if ctrl and cmds.objExists(ctrl) and cmds.attributeQuery(attr, node=ctrl, exists=True):
            cmds.setAttr(f"{ctrl}.{attr}", val)

    def _apply_overhead_dict(self, mapping: Dict[str, bool]):
        ctrl = self.cmb_overhead_ctrl.currentText()
        if not ctrl or not cmds.objExists(ctrl):
            return
        for a, v in mapping.items():
            if cmds.attributeQuery(a, node=ctrl, exists=True):
                cmds.setAttr(f"{ctrl}.{a}", bool(v))
        self._sync_overhead_ui_from_scene()

    def _overhead_preset_face_only(self):
        self._apply_overhead_dict({
            "Shenti_Kongzhiqi": False, "Jianbang_Kongzhiqi": False,
            "Shixian_Kongzhiqi": True, "Lianbu_Kongzhiqi": True, "Biaoqing_Mianban": True,
            "Huanzhuang_Kongzhiqi": False, "Sichu_Kongzhiqi": False, "Wuli_Kongzhiqi": False,
            "Toufa_FK": False, "Yifu_FK": False, "Shipin_FK": False, "Xiongbu_FK": False,
        })

    def _overhead_preset_body_only(self):
        self._apply_overhead_dict({
            "Shenti_Kongzhiqi": True, "Jianbang_Kongzhiqi": True,
            "Shixian_Kongzhiqi": True, "Lianbu_Kongzhiqi": False, "Biaoqing_Mianban": False,
            "Huanzhuang_Kongzhiqi": False, "Sichu_Kongzhiqi": False, "Wuli_Kongzhiqi": False,
            "Toufa_FK": False, "Yifu_FK": False, "Shipin_FK": False, "Xiongbu_FK": False,
        })

    def _overhead_preset_show_all(self):
        self._apply_overhead_dict({
            "Shenti_Kongzhiqi": True, "Jianbang_Kongzhiqi": True,
            "Shixian_Kongzhiqi": True, "Lianbu_Kongzhiqi": True, "Biaoqing_Mianban": True,
            "Huanzhuang_Kongzhiqi": True, "Sichu_Kongzhiqi": True, "Wuli_Kongzhiqi": True,
            "Toufa_FK": True, "Yifu_FK": True, "Shipin_FK": True, "Xiongbu_FK": True,
        })

    def _select_on_face_controls(self):
        ctrl = self.cmb_overhead_ctrl.currentText()
        pref = ctrl[:-len("_Touding_Zongkong")] if ctrl.endswith("_Touding_Zongkong") else ""
        grp = f"{pref}_Lianbu_Kongzhiqi_GRP" if pref else "*_Lianbu_Kongzhiqi_GRP"
        hits = cmds.ls(grp, type="transform", long=True) or []
        if not hits:
            return
        ctrls = [n for n in (cmds.listRelatives(hits[0], allDescendents=True, type="transform", fullPath=True) or []) if n.endswith("_CTRL")]
        if ctrls:
            cmds.select(ctrls, replace=True)

    def _on_bridge_refresh(self):
        from . import live_bridge
        port = self.spn_bridge_port.value() if hasattr(self, "spn_bridge_port") else 17890
        self.cmb_bridge_items.clear()
        res = live_bridge.get_scene(port=port)
        if not res.get("ok"):
            if hasattr(self, "lbl_bridge_status"):
                self.lbl_bridge_status.setText("离线")
            self._append_log(f"[LiveBridge] 连接失败: {res.get('error', 'unknown')}")
            return
        for ch in res.get("characters", []):
            self.cmb_bridge_items.addItem(f"[角色] {ch.get('name', 'Char')}", ("character", int(ch.get("index", 0))))
        for pr in res.get("props", []):
            self.cmb_bridge_items.addItem(f"[道具] {pr.get('name', 'Prop')}", ("prop", int(pr.get("id", 0))))
        if hasattr(self, "lbl_bridge_status"):
            self.lbl_bridge_status.setText(f"已连接 ({self.cmb_bridge_items.count()})")
        self._append_log(f"[LiveBridge] 检测到 {self.cmb_bridge_items.count()} 个对象。")

    def _on_bridge_pull(self):
        from . import live_bridge
        from .importer import import_prop
        data = self.cmb_bridge_items.currentData()
        if not data:
            self._append_log("[LiveBridge] 请先点击『检测游戏场景』并选择一个对象。")
            return
        port = self.spn_bridge_port.value() if hasattr(self, "spn_bridge_port") else 17890
        kind, ident = data
        if kind == "character":
            res = live_bridge.pull_character(ident, port=port)
        else:
            res = live_bridge.pull_prop(ident, port=port)
        if not res.get("ok"):
            self._append_log(f"[LiveBridge] 拉取失败: {res.get('error', 'unknown')}")
            return
        exp_dir = res.get("exportDir", "")
        mpath = res.get("manifestPath") or os.path.join(exp_dir, "kk_maya_manifest.json")
        if not os.path.isfile(mpath):
            mpath = os.path.join(exp_dir, "manifest.json")
        if os.path.isfile(mpath):
            self.edt_manifest.setText(mpath)
            self._append_log(f"[LiveBridge] 已拉取: {mpath}")
            if kind == "character":
                if hasattr(self, "_load_manifest_preview"):
                    self._load_manifest_preview(mpath)
                self._on_run_import()
            else:
                import_prop(mpath, log_cb=self._append_log)
                self._refresh_scene_controllers()
        else:
            self._append_log(f"[LiveBridge] 已触发导出到 {exp_dir}，未找到清单文件。")


_DIALOG_INSTANCE = None


def show_ui():
    """Open (or raise) the KK -> Maya Commercial Pipeline GUI window."""
    global _DIALOG_INSTANCE
    if cmds.window(WINDOW_OBJECT_NAME, exists=True):
        cmds.deleteUI(WINDOW_OBJECT_NAME)
    _DIALOG_INSTANCE = KKMayaPipelineDialog()
    _DIALOG_INSTANCE.show()
    return _DIALOG_INSTANCE
