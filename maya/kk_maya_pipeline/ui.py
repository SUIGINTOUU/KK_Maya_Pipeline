"""8-Tab PySide6 / PySide2 Maya Picker & Importer GUI (v5.1.0).

Tabs:
1. 导入与绑定 (Import & Rig): Built-in ADV-Style (Mainline) + Frozen Official ADV / HIK, Secondary FK + Clothes/Acc-Only Local Physics, animeToon Shader
2. 服装切换与穿脱 (Outfit & Intimate): OutfitSlot, 9 garments Off/Half/On, Accessories, Auto BodyAlphaMask, AutoFlattenNipple, Intimate Driver
3. 表情 Picker (Face): Quick Mood Presets, Sliders (synced with Side Board + On-Face Pinyin Controls), FX toggles
4. 飘带FK与局部物理 (Secondary FK & Local Physics): Global + Category + Per-Chain Local Dyn_* Off switches & Select-Entire-Chain tools
5. 头顶总控开关 (Touding_Zongkong): Individual Pinyin visibility toggles for every controller/panel/FK/model lock!
"""

import json
import os
import time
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
OPTION_VAR_EXPORT_DIR = "KK_Maya_ExportDir"
WINDOW_OBJECT_NAME = "KKMayaPipelineWindow"
SLIDER_RAIL_HEIGHT = 2.6
_INTIMATE_SCALE10_ATTRS = frozenset({
    "VaginaOpen", "Tongdao_Kaihe", "LabiaSpreadL", "LabiaSpreadR",
    "AnusOpen", "AnusCanal_Dilate",
})


def list_scene_character_prefixes() -> List[Dict[str, object]]:
    """Return sorted scene KK character prefixes including namespaced Reference characters."""
    seen = set()
    items: List[Dict[str, object]] = []
    for pat, suf in (
        ("*_Skeleton_GRP", "_Skeleton_GRP"),
        ("*_Main", "_Main"),
    ):
        for grp in sorted(cmds.ls(pat, type="transform", recursive=True) or []):
            short = grp.split("|")[-1]
            if not short.endswith(suf) or short.endswith("_ADV:Main"):
                continue
            pref = short[:-len(suf)]
            if not pref or pref in seen:
                continue
            seen.add(pref)
            is_ref = False
            try:
                is_ref = bool(cmds.referenceQuery(grp, isNodeReferenced=True))
            except Exception:
                pass
            items.append({
                "prefix": pref,
                "label": f"[Ref] {pref}" if is_ref else pref,
                "is_referenced": is_ref,
            })
    items.sort(key=lambda d: str(d["prefix"]))
    return items

# Quick Mood Presets -> {control_id: value_or_tuple}
# Supports: JOY_*=(nx, ny) in [-1..1], _SLD_*=0..1, or CTRL_Face attrs
MOOD_PRESETS: List[tuple] = [
    ("默认", {}),
    ("微笑", {"JOY_Eye_L": (0.45, 0.2), "JOY_Eye_R": (0.45, 0.2), "SLD_Mouth_Gentle": 0.9}),
    ("大笑", {"JOY_Mood": (1.0, 0.0), "SLD_Mouth_Smile": 1.0}),
    ("左眨眼", {"JOY_Eye_L": (0.0, -1.0), "SLD_Mouth_Smile": 0.7}),
    ("右眨眼", {"JOY_Eye_R": (0.0, -1.0), "SLD_Mouth_Smile": 0.7}),
    ("闭眼", {"JOY_Eye_L": (0.0, -1.0), "JOY_Eye_R": (0.0, -1.0)}),
    ("猫嘴 :3", {"JOY_Eye_L": (0.0, 0.6), "JOY_Eye_R": (0.0, 0.6), "SLD_Mouth_Cat": 1.0}),
    ("生气", {"JOY_Mood": (-1.0, 0.0), "SLD_Mouth_Angry": 1.0}),
    ("委屈", {"JOY_Mood": (0.0, -1.0), "SLD_Mouth_Sad": 1.0}),
    ("惊讶", {"JOY_Mood": (0.0, 1.0), "SLD_Mouth_Surp": 1.0}),
    ("亲亲", {"JOY_Eye_L": (0.0, -0.85), "JOY_Eye_R": (0.0, -0.85), "SLD_Mouth_Kiss": 1.0}),
    ("吐舌", {"JOY_Eye_L": (0.0, -1.0), "SLD_Mouth_Tongue": 1.0}),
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
        self.setWindowTitle("KK -> Maya ADV-Style 绑定与控制面板 v5.2.1")
        self.resize(575, 810)
        self.setWindowFlags(self.windowFlags() ^ QtCore.Qt.WindowContextHelpButtonHint)

        self._custom_render_profile_path: str = ""
        self._slot_checkboxes: List[tuple] = []
        self._pose_entries: List[dict] = []
        self._all_anime_items: List[dict] = []
        self._shot_sculpt_entries: List[dict] = []
        self._squish_ctrls: List[str] = []
        self._updating_ui = False
        self._local_dyn_checks: Dict[str, QtWidgets.QCheckBox] = {}
        self._acc_checks: Dict[str, QtWidgets.QCheckBox] = {}
        self._face_board_sliders: Dict[str, QtWidgets.QSlider] = {}
        self._perf_sliders: Dict[str, QtWidgets.QSlider] = {}
        self._phys_sliders: Dict[str, QtWidgets.QSlider] = {}
        self._intimate_sliders: Dict[str, QtWidgets.QSlider] = {}
        self._overhead_checks: Dict[str, QtWidgets.QCheckBox] = {}

        self._build_ui()
        saved_dir = DEFAULT_EXPORT_DIR
        try:
            if cmds.optionVar(exists=OPTION_VAR_EXPORT_DIR):
                cand = cmds.optionVar(q=OPTION_VAR_EXPORT_DIR)
                if cand and os.path.isdir(cand):
                    saved_dir = cand
        except Exception:
            pass
        latest = _find_latest_manifest(saved_dir)
        if latest:
            self.edt_manifest.setText(latest)
            self._load_manifest_preview(latest)
        self._refresh_scene_controllers()
        self._apply_default_tooltips()

    @staticmethod
    def _combo_node(cmb: QtWidgets.QComboBox) -> str:
        d = cmb.currentData()
        return str(d) if d else cmb.currentText()

    def _build_ui(self):
        main_layout = QtWidgets.QVBoxLayout(self)
        self.tabs = QtWidgets.QTabWidget()
        main_layout.addWidget(self.tabs)

        self._build_import_tab()
        self._build_outfit_tab()
        self._build_face_tab()
        self._build_secondary_physics_tab()
        self._build_overhead_master_tab()
        self._build_prop_bay_tab()
        self._build_pose_library_tab()
        from .ui_animator_tools import build_animator_tools_tab
        build_animator_tools_tab(self)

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
        self.cmb_bridge_items.setMinimumWidth(140)
        self.cmb_bridge_slots = QtWidgets.QComboBox()
        self.cmb_bridge_slots.addItem("全部服装槽位", "all")
        self.cmb_bridge_slots.addItem("仅当前穿着", "current")
        btn_lb_refresh = QtWidgets.QPushButton("检测游戏场景")
        btn_lb_refresh.clicked.connect(self._on_bridge_refresh)
        btn_lb_pull = QtWidgets.QPushButton("一键拉取并导入")
        btn_lb_pull.clicked.connect(self._on_bridge_pull)
        self.lbl_bridge_status = QtWidgets.QLabel("未连接")
        lb_lay.addWidget(QtWidgets.QLabel("端口:"))
        lb_lay.addWidget(self.spn_bridge_port)
        lb_lay.addWidget(self.cmb_bridge_items, 1)
        lb_lay.addWidget(self.cmb_bridge_slots)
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

        opt_grp = QtWidgets.QGroupBox("自动绑定选项")
        opt_lay = QtWidgets.QVBoxLayout(opt_grp)

        row_rig = QtWidgets.QHBoxLayout()
        row_rig.addWidget(QtWidgets.QLabel("身体主绑定:"))
        self.cmb_rig_mode = QtWidgets.QComboBox()
        self.cmb_rig_mode.setToolTip("选择身体主绑定模式：内置 ADV-Style 为唯一维护主线；官方 ADV 与 HumanIK 已冻结仅作兼容保留")
        adv_found = find_adv_install_dir()
        self.cmb_rig_mode.addItem("ADV 风格内置控制绑定 (主线默认 · IK/FK/高跟/手指/视线)", "adv_style")
        self.cmb_rig_mode.addItem("仅保留原蒙皮骨骼 (无额外控制器)", "none")
        if adv_found:
            self.cmb_rig_mode.addItem("官方 AdvancedSkeleton 自动拟合驱动 (已冻结/兼容保留 · 已检测到本机 ADV)", "adv_official")
        else:
            self.cmb_rig_mode.addItem("官方 AdvancedSkeleton 自动拟合驱动 (已冻结/兼容保留 · 未检测到 ADV 将回退内置)", "adv_official")
        self.cmb_rig_mode.addItem("Maya HumanIK 全身骨骼 + Control Rig (已冻结/兼容保留)", "hik")
        self.cmb_rig_mode.setCurrentIndex(0)
        row_rig.addWidget(self.cmb_rig_mode, 1)

        self.chk_outfit_ctrl = QtWidgets.QCheckBox("创建服装槽位与穿/半/脱控制器 (CTRL_Outfit)")
        self.chk_outfit_ctrl.setChecked(True)
        self.chk_face_ctrl = QtWidgets.QCheckBox("创建 3D 视口表情滑块板 + 原生表情预设 (CTRL_Face)")
        self.chk_face_ctrl.setChecked(True)
        self.chk_sec_fk = QtWidgets.QCheckBox("为头发/饰品/裙摆/飘带/胸臀创建 FK 控制链 (含整体弯曲总控)")
        self.chk_sec_fk.setChecked(True)
        self.chk_cloth_dyn = QtWidgets.QCheckBox("额外为【仅服装与饰品】叠加无损 nHair 物理层 (默认关闭，支持单链局部开关)")
        self.chk_cloth_dyn.setChecked(True)
        self.chk_smooth_face = QtWidgets.QCheckBox("脸部卡通平滑法线 (消除鼻影/三角暗影，推荐)")
        self.chk_smooth_face.setChecked(True)
        self.chk_auto_heel_fix = QtWidgets.QCheckBox("自动检测并修复高跟鞋着地姿态 (兼容平底/赤脚，推荐)")
        self.chk_auto_heel_fix.setChecked(True)
        self.chk_auto_heel_fix.setToolTip("导入时自动检测高跟鞋坡角并用脚踝倾斜与抬升让鞋底贴合地面 Y=0，平底鞋与赤脚不受影响")

        row_shd = QtWidgets.QHBoxLayout()
        row_shd.addWidget(QtWidgets.QLabel("材质质感:"))
        self.cmb_shader = QtWidgets.QComboBox()
        self.cmb_shader.addItem("二次元动漫质感 (animeToon - 暖阴影+防发白，推荐)", "animeToon")
        self.cmb_shader.addItem("标准 PBR (standardSurface)", "standardSurface")
        self.cmb_shader.addItem("轻量视口 (lambert)", "lambert")
        row_shd.addWidget(self.cmb_shader, 1)

        opt_lay.addLayout(row_rig)
        for w in (self.chk_outfit_ctrl, self.chk_face_ctrl, self.chk_sec_fk, self.chk_cloth_dyn, self.chk_smooth_face, self.chk_auto_heel_fix):
            opt_lay.addWidget(w)
        opt_lay.addLayout(row_shd)
        lay.addWidget(opt_grp)

        btn_row = QtWidgets.QHBoxLayout()
        self.btn_import = QtWidgets.QPushButton("一键导入角色并自动绑定")
        self.btn_import.setMinimumHeight(38)
        self.btn_import.clicked.connect(self._on_run_import)
        btn_vp = QtWidgets.QPushButton("优化动漫视口")
        btn_vp.setMinimumHeight(38)
        btn_vp.clicked.connect(self._on_optimize_viewport)
        btn_row.addWidget(self.btn_import, 3)
        btn_row.addWidget(btn_vp, 1)
        lay.addLayout(btn_row)

        util_row = QtWidgets.QHBoxLayout()
        btn_autoskin = QtWidgets.QPushButton("一键自动传递权重 (选中[目标, 参考])")
        btn_autoskin.setToolTip("先选目标网格，再加选参考网格，自动传递蒙皮权重")
        btn_autoskin.clicked.connect(self._on_auto_skin_transfer)
        btn_kk_native = QtWidgets.QPushButton("一键恋活原版渲染 (KK Native)")
        btn_kk_native.setToolTip("自动清理旧预设灯光与残留节点，并按游戏导出的 render_profile.json / 内置恋活色阶重建灯光与材质")
        btn_kk_native.clicked.connect(lambda: self._on_apply_render_style("kk_native"))
        util_row.addWidget(btn_autoskin)
        util_row.addWidget(btn_kk_native)
        lay.addLayout(util_row)

        heel_row = QtWidgets.QHBoxLayout()
        btn_heel_on = QtWidgets.QPushButton("高跟着地校正")
        btn_heel_on.setToolTip("检测当前角色高跟鞋并自动校正脚踝倾角与地面高度 (Y=0)")
        btn_heel_on.clicked.connect(lambda: self._on_apply_heel_fix(True))
        btn_heel_off = QtWidgets.QPushButton("恢复平底脚姿")
        btn_heel_off.setToolTip("清除高跟鞋脚踝补偿并恢复平底/赤脚零位姿态")
        btn_heel_off.clicked.connect(lambda: self._on_apply_heel_fix(False))
        heel_row.addWidget(btn_heel_on)
        heel_row.addWidget(btn_heel_off)
        lay.addLayout(heel_row)

        heel_quick_row = QtWidgets.QHBoxLayout()
        btn_heel_restore = QtWidgets.QPushButton("按基准还原高跟")
        btn_heel_restore.setToolTip("将选中角色（支持 Reference 命名空间）的 Main 高跟属性恢复为导入原始基准，并将左右脚 HeelPitchOffset / ToeCounterOffset 归零")
        btn_heel_restore.clicked.connect(self._on_restore_heel_baseline)
        btn_heel_flat = QtWidgets.QPushButton("一键归零平脚")
        btn_heel_flat.setToolTip("将选中角色（支持 Reference 命名空间）的 Main 高跟高度/角度及左右脚单脚 Offset 全部置 0（方便脱鞋与平脚站姿）")
        btn_heel_flat.clicked.connect(self._on_flatten_heel)
        heel_quick_row.addWidget(btn_heel_restore)
        heel_quick_row.addWidget(btn_heel_flat)
        lay.addLayout(heel_quick_row)

        arn_box = QtWidgets.QGroupBox("渲染风格与预设切换 (切换自动清旧，零残留)")
        arn_lay = QtWidgets.QVBoxLayout(arn_box)

        r_sty = QtWidgets.QHBoxLayout()
        r_sty.addWidget(QtWidgets.QLabel("渲染风格:"))
        self.cmb_render_style = QtWidgets.QComboBox()
        self.cmb_render_style.setToolTip("选择渲染风格预设，切换时自动清理上一套预设灯光与残留着色节点")
        try:
            from .render_arnold import RENDER_STYLE_PRESETS
            for skey, slbl in RENDER_STYLE_PRESETS.items():
                self.cmb_render_style.addItem(slbl, skey)
        except Exception:
            for skey, slbl in (
                ("kk_native", "恋活原版渲染 (KK Game Native)"),
                ("mihoyo", "米哈游卡通渲染 (Arnold aiToon)"),
                ("sss", "写实皮肤渲染 (Arnold SSS)"),
                ("vp2", "VP2 视口清透预览 (清除预设灯光)"),
            ):
                self.cmb_render_style.addItem(slbl, skey)
        btn_apply_sty = QtWidgets.QPushButton("应用渲染风格")
        btn_apply_sty.setToolTip("清理旧预设残留并应用所选渲染风格")
        btn_apply_sty.clicked.connect(lambda: self._on_apply_render_style())
        btn_clean_sty = QtWidgets.QPushButton("清理预设灯光")
        btn_clean_sty.setToolTip("删除所有由插件创建的预设灯光组与残留 aiToon/imager 节点（不删用户自建灯光）")
        btn_clean_sty.clicked.connect(self._on_cleanup_render_presets)
        r_sty.addWidget(self.cmb_render_style, 1)
        r_sty.addWidget(btn_apply_sty)
        r_sty.addWidget(btn_clean_sty)
        arn_lay.addLayout(r_sty)

        r_pre = QtWidgets.QHBoxLayout()
        r_pre.addWidget(QtWidgets.QLabel("渲染速度:"))
        self.cmb_arnold_preset = QtWidgets.QComboBox()
        self.cmb_arnold_preset.setToolTip("选择 RTX 4060 / CPU Arnold 渲染预设")
        try:
            from .render_arnold import ARNOLD_PRESETS
            for pkey, pcfg in ARNOLD_PRESETS.items():
                self.cmb_arnold_preset.addItem(f"{pkey} - {pcfg.get('label', pkey)}", pkey)
        except Exception:
            for pkey in ("toon_draft", "toon_gpu", "toon_gpu_contour", "toon_final", "sss_gpu"):
                self.cmb_arnold_preset.addItem(pkey, pkey)
        idx_def = self.cmb_arnold_preset.findData("toon_final")
        if idx_def >= 0:
            self.cmb_arnold_preset.setCurrentIndex(idx_def)
        btn_apply_pre = QtWidgets.QPushButton("应用预设")
        btn_apply_pre.setToolTip("应用所选 Arnold 采样与分辨率预设")
        btn_apply_pre.clicked.connect(self._on_apply_arnold_preset)
        r_pre.addWidget(self.cmb_arnold_preset, 1)
        r_pre.addWidget(btn_apply_pre)
        arn_lay.addLayout(r_pre)

        r_out = QtWidgets.QHBoxLayout()
        r_out.addWidget(QtWidgets.QLabel("角色描边:"))
        try:
            from .render_arnold import get_render_outline_options
            _out_opts = get_render_outline_options() or {}
        except Exception:
            _out_opts = {}
        self.chk_render_outline = QtWidgets.QCheckBox("启用描边")
        self.chk_render_outline.setToolTip("启用/关闭仅渲染设置生效的 Arnold 黑色角色描边（不改模型几何与 VP2 材质）")
        self.chk_render_outline.setChecked(bool(_out_opts.get("enabled", False)))
        self.chk_outline_silhouette = QtWidgets.QCheckBox("仅外轮廓")
        self.chk_outline_silhouette.setToolTip("仅绘制角色外轮廓线（silhouette_only），减少面部与衣服内部杂线")
        self.chk_outline_silhouette.setChecked(bool(_out_opts.get("silhouette_only", True)))
        self.dsb_outline_width = QtWidgets.QDoubleSpinBox()
        self.dsb_outline_width.setRange(0.1, 8.0)
        self.dsb_outline_width.setSingleStep(0.1)
        self.dsb_outline_width.setDecimals(2)
        self.dsb_outline_width.setFixedWidth(68)
        self.dsb_outline_width.setValue(float(_out_opts.get("width", 1.6)))
        self.dsb_outline_width.setToolTip("调节 Arnold 描边线宽 (0.10 ~ 8.00，改动即时生效)")
        self.chk_render_outline.toggled.connect(self._on_render_outline_changed)
        self.chk_outline_silhouette.toggled.connect(self._on_render_outline_changed)
        self.dsb_outline_width.valueChanged.connect(self._on_render_outline_changed)
        r_out.addWidget(self.chk_render_outline)
        r_out.addWidget(self.chk_outline_silhouette)
        r_out.addWidget(QtWidgets.QLabel("线宽:"))
        r_out.addWidget(self.dsb_outline_width)
        r_out.addStretch(1)
        arn_lay.addLayout(r_out)

        r_mat = QtWidgets.QHBoxLayout()
        r_mat.addWidget(QtWidgets.QLabel("目标材质:"))
        self.cmb_render_mat = QtWidgets.QComboBox()
        self.cmb_render_mat.setSizeAdjustPolicy(QtWidgets.QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.cmb_render_mat.setMinimumContentsLength(16)
        self.cmb_render_mat.setToolTip("直接选择角色场景材质（免翻大纲），或选『使用视口当前选中』以支持多材质网格点选面")
        self.cmb_render_mat.addItem("使用视口当前选中 (支持点选面)", "")
        btn_ref_mat = QtWidgets.QPushButton("刷新")
        btn_ref_mat.setToolTip("重新扫描当前角色的场景材质列表")
        btn_ref_mat.clicked.connect(self._refresh_material_combo)
        btn_sel_mat_faces = QtWidgets.QPushButton("选中该材质的面")
        btn_sel_mat_faces.setToolTip("在视口中选中目标材质对应的精确多边形面或网格，便于目视确认")
        btn_sel_mat_faces.clicked.connect(self._on_select_material_faces)
        self.btn_toggle_model_lock = QtWidgets.QPushButton("解锁可选面")
        self.btn_toggle_model_lock.setToolTip("一键切换头顶总控 Moxing_Suoding：0 (可选面) ↔ 2 (参考锁定)，免切 Tab 5")
        self.btn_toggle_model_lock.clicked.connect(self._on_toggle_model_lock)
        r_mat.addWidget(self.cmb_render_mat, 1)
        r_mat.addWidget(btn_ref_mat)
        r_mat.addWidget(btn_sel_mat_faces)
        r_mat.addWidget(self.btn_toggle_model_lock)
        arn_lay.addLayout(r_mat)

        r_prof = QtWidgets.QHBoxLayout()
        r_prof.addWidget(QtWidgets.QLabel("材质覆写:"))
        self.cmb_toon_profile = QtWidgets.QComboBox()
        self.cmb_toon_profile.setToolTip("为上方目标材质（或当前视口选中的网格/面）覆写卡通高光/阴影分档")
        prof_cn = {
            "auto": "auto (自动识别)", "cloth": "cloth (哑光布料)", "silk": "silk (丝绸)",
            "leather": "leather (皮革)", "hair": "hair (头发)", "metal": "metal (金属/宝石)", "skin": "skin (肌肤)",
        }
        try:
            from .render_arnold import list_toon_profiles
            profs = list_toon_profiles()
        except Exception:
            profs = ["auto", "cloth", "silk", "leather", "hair", "metal", "skin"]
        for pk in profs:
            self.cmb_toon_profile.addItem(prof_cn.get(pk, pk), pk)
        btn_apply_prof = QtWidgets.QPushButton("覆写选中材质质感")
        btn_apply_prof.setToolTip("优先覆写『目标材质』下拉框所选材质；若选『使用视口当前选中』则按视口选中物体/面覆写")
        btn_apply_prof.clicked.connect(self._on_apply_toon_profile)
        r_prof.addWidget(self.cmb_toon_profile, 1)
        r_prof.addWidget(btn_apply_prof)
        arn_lay.addLayout(r_prof)

        r_rp = QtWidgets.QHBoxLayout()
        btn_lb_rp = QtWidgets.QPushButton("从游戏拉取实时渲染配置 (Live Bridge)")
        btn_lb_rp.setToolTip("从运行中的恋活游戏实时导出当前 Ramp、阴影、灯光与后期配置并应用")
        btn_lb_rp.clicked.connect(self._on_bridge_pull_render_profile)
        btn_br_rp = QtWidgets.QPushButton("加载自定义 render_profile.json...")
        btn_br_rp.setToolTip("手动指定导出目录中的 render_profile.json 作为恋活原版渲染预设")
        btn_br_rp.clicked.connect(self._on_browse_render_profile)
        r_rp.addWidget(btn_lb_rp)
        r_rp.addWidget(btn_br_rp)
        arn_lay.addLayout(r_rp)

        btn_hq_playblast = QtWidgets.QPushButton("一键纯净高清拍屏 (VP2 AO + 8xMSAA + 柔影)")
        btn_hq_playblast.setToolTip("启用 VP2 屏幕空间 AO / 8xMSAA / 线抗锯齿 / 深度剥离透明，自动隐藏辅助物并拍屏，结束自动调用 restore_vp2_state 还原流畅视口")
        btn_hq_playblast.clicked.connect(self._on_hq_playblast)
        arn_lay.addWidget(btn_hq_playblast)
        lay.addWidget(arn_box)

        self.txt_log = QtWidgets.QPlainTextEdit()
        self.txt_log.setReadOnly(True)
        lay.addWidget(self.txt_log, 1)

        self.tabs.addTab(tab, "1. 导入与绑定")

    # =========================================================================
    # Tab 2: Outfit & Clothes Switcher
    # =========================================================================
    def _build_outfit_tab(self):
        tab = QtWidgets.QWidget()
        outer_lay = QtWidgets.QVBoxLayout(tab)
        outer_lay.setContentsMargins(0, 0, 0, 0)
        scroll = QtWidgets.QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QtWidgets.QFrame.NoFrame)
        inner_w = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(inner_w)

        top_row = QtWidgets.QHBoxLayout()
        top_row.addWidget(QtWidgets.QLabel("场景控制器:"))
        self.cmb_outfit_ctrl = QtWidgets.QComboBox()
        self.cmb_outfit_ctrl.currentIndexChanged.connect(self._sync_outfit_ui_from_scene)
        btn_ref = QtWidgets.QPushButton("刷新")
        btn_ref.clicked.connect(self._refresh_scene_controllers)
        btn_sel = QtWidgets.QPushButton("选中")
        btn_sel.clicked.connect(lambda: self._select_ctrl(self._combo_node(self.cmb_outfit_ctrl)))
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

        acc_box = QtWidgets.QGroupBox("饰品独立开关 (Shipin_*)")
        acc_v = QtWidgets.QVBoxLayout(acc_box)
        self.acc_scroll = QtWidgets.QScrollArea()
        self.acc_scroll.setWidgetResizable(True)
        self.acc_scroll.setMaximumHeight(68)
        self.acc_container = QtWidgets.QWidget()
        self.acc_lay = QtWidgets.QHBoxLayout(self.acc_container)
        self.acc_lay.setContentsMargins(4, 2, 4, 2)
        self.acc_scroll.setWidget(self.acc_container)
        acc_v.addWidget(self.acc_scroll)
        lay.addWidget(acc_box)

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
        btn_isel.setToolTip("选中当前角色的 CTRL_Intimate 控制器")
        btn_isel.clicked.connect(lambda: self._select_ctrl(self._combo_node(self.cmb_intimate_ctrl)))
        btn_iref = QtWidgets.QPushButton("刷新")
        btn_iref.setToolTip("刷新场景中的服装、私处、表情与总控列表")
        btn_iref.clicked.connect(self._refresh_scene_controllers)
        btn_ikey = QtWidgets.QPushButton("打关键帧")
        btn_ikey.setToolTip("为 CTRL_Intimate 全部开关与滑杆属性打关键帧")
        btn_ikey.clicked.connect(self._on_key_intimate)
        int_top.addWidget(self.cmb_intimate_ctrl, 1)
        int_top.addWidget(btn_iref)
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
            scale_div = 10.0 if attr in _INTIMATE_SCALE10_ATTRS else 100.0
            range_desc = f"{rmin / scale_div:.1f} ~ {rmax / scale_div:.1f}"
            sld.setToolTip(f"调节 CTRL_Intimate.{attr}（范围 {range_desc}，支持 K 帧）")
            sld.valueChanged.connect(lambda val, a=attr, d=scale_div: self._on_intimate_slider_changed(a, val / d))
            i_grid.addWidget(sld, row_i, 1)
            self._intimate_sliders[attr] = sld

        anus_mode_row = QtWidgets.QHBoxLayout()
        anus_mode_row.addWidget(QtWidgets.QLabel("后庭开合模式 (AnusOpenMode):"))
        self.cmb_anus_open_mode = QtWidgets.QComboBox()
        self.cmb_anus_open_mode.setToolTip("切换后庭开合变形模式：0 = 括约肌螺旋收缩扩张 (SphincterTwist)，1 = 常规径向扩张 (Normal)")
        self.cmb_anus_open_mode.addItems(["0 - 括约肌螺旋 (SphincterTwist)", "1 - 常规径向 (Normal)"])
        self.cmb_anus_open_mode.currentIndexChanged.connect(lambda idx: self._on_intimate_slider_changed("AnusOpenMode", int(idx)))
        anus_mode_row.addWidget(self.cmb_anus_open_mode, 1)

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
        int_v.addLayout(anus_mode_row)
        int_v.addLayout(prox_row)

        rad_row = QtWidgets.QHBoxLayout()
        rad_row.addWidget(QtWidgets.QLabel("触发半径 (Chufa_BanJing):"))
        self.sld_intimate_radius = QtWidgets.QSlider(QtCore.Qt.Horizontal)
        self.sld_intimate_radius.setRange(10, 300)
        self.sld_intimate_radius.setValue(80)
        self.sld_intimate_radius.valueChanged.connect(lambda v: self._on_intimate_slider_changed("Chufa_BanJing", v / 10.0))
        rad_row.addWidget(self.sld_intimate_radius, 1)
        int_v.addLayout(rad_row)

        # Window 3 (ctrl_intimate / canal_builder) new keyable controls
        bp_row = QtWidgets.QHBoxLayout()
        self.chk_breath_pulse = QtWidgets.QCheckBox("渴望呼吸蠕动 (BreathPulse_Enable)")
        self.chk_breath_pulse.setToolTip("开启/关闭纯 DG 驱动的渴望呼吸律动（默认关闭，支持 K 帧）")
        self.chk_breath_pulse.toggled.connect(lambda v: self._on_intimate_slider_changed("BreathPulse_Enable", bool(v)))
        bp_row.addWidget(self.chk_breath_pulse)
        bp_row.addWidget(QtWidgets.QLabel("开口自动挖空:"))
        self.cmb_canal_cutout = QtWidgets.QComboBox()
        self.cmb_canal_cutout.setToolTip("控制私处开口自动挖空模式 (Canal_Cutout_Mode: Off / AutoOpen / AlwaysOpen)")
        self.cmb_canal_cutout.addItems(["0 - 关闭 (Off)", "1 - 自动挖空 (AutoOpen)", "2 - 强制挖空 (AlwaysOpen)"])
        self.cmb_canal_cutout.setCurrentIndex(1)
        self.cmb_canal_cutout.currentIndexChanged.connect(lambda idx: self._on_intimate_slider_changed("Canal_Cutout_Mode", int(idx)))
        bp_row.addWidget(self.cmb_canal_cutout, 1)
        int_v.addLayout(bp_row)

        bp_grid = QtWidgets.QGridLayout()
        bp_grid.addWidget(QtWidgets.QLabel("呼吸蠕动频率 (Rate)"), 0, 0)
        self.sld_breath_pulse_rate = QtWidgets.QSlider(QtCore.Qt.Horizontal)
        self.sld_breath_pulse_rate.setRange(10, 400)
        self.sld_breath_pulse_rate.setValue(75)
        self.sld_breath_pulse_rate.setToolTip("调节渴望呼吸蠕动频率 (BreathPulse_Rate: 0.10 ~ 4.00)")
        self.sld_breath_pulse_rate.valueChanged.connect(lambda v: self._on_intimate_slider_changed("BreathPulse_Rate", v / 100.0))
        bp_grid.addWidget(self.sld_breath_pulse_rate, 0, 1)

        bp_grid.addWidget(QtWidgets.QLabel("呼吸蠕动幅度 (Amp)"), 1, 0)
        self.sld_breath_pulse_amp = QtWidgets.QSlider(QtCore.Qt.Horizontal)
        self.sld_breath_pulse_amp.setRange(0, 100)
        self.sld_breath_pulse_amp.setValue(35)
        self.sld_breath_pulse_amp.setToolTip("调节渴望呼吸蠕动幅度 (BreathPulse_Amp: 0.00 ~ 1.00)")
        self.sld_breath_pulse_amp.valueChanged.connect(lambda v: self._on_intimate_slider_changed("BreathPulse_Amp", v / 100.0))
        bp_grid.addWidget(self.sld_breath_pulse_amp, 1, 1)

        bp_grid.addWidget(QtWidgets.QLabel("内壁柔光亮度 (InnerGlow)"), 2, 0)
        self.sld_canal_glow = QtWidgets.QSlider(QtCore.Qt.Horizontal)
        self.sld_canal_glow.setRange(0, 100)
        self.sld_canal_glow.setValue(48)
        self.sld_canal_glow.setToolTip("调节内部通道内壁柔光自发光亮度 (Canal_InnerGlow: 0.00 ~ 1.00)")
        self.sld_canal_glow.valueChanged.connect(lambda v: self._on_intimate_slider_changed("Canal_InnerGlow", v / 100.0))
        bp_grid.addWidget(self.sld_canal_glow, 2, 1)
        int_v.addLayout(bp_grid)

        # Rear Anus independent driver & refinement controls (anus_canal_builder / ctrl_intimate)
        anus_box = QtWidgets.QGroupBox("后庭独立驱动与精修 (Anus)")
        anus_v = QtWidgets.QVBoxLayout(anus_box)

        anus_grid = QtWidgets.QGridLayout()
        anus_scale_specs = [
            ("后庭通道扩张 (AnusCanal_Dilate)", "AnusCanal_Dilate", 0, 100, 10.0, "调节 CTRL_Intimate.AnusCanal_Dilate（后庭内部通道扩张，范围 0.0 ~ 10.0，支持 K 帧）"),
            ("后庭外翻/紧缩 (AnusEversion)", "AnusEversion", -100, 100, 100.0, "调节 CTRL_Intimate.AnusEversion（正值外翻 / 负值紧缩，范围 -1.0 ~ 1.0，支持 K 帧）"),
        ]
        for r_i, (lbl, attr, rmin, rmax, scale_div, tip) in enumerate(anus_scale_specs):
            anus_grid.addWidget(QtWidgets.QLabel(lbl), r_i, 0)
            sld = QtWidgets.QSlider(QtCore.Qt.Horizontal)
            sld.setRange(rmin, rmax)
            sld.setValue(0)
            sld.setToolTip(tip)
            sld.valueChanged.connect(lambda val, a=attr, d=scale_div: self._on_intimate_slider_changed(a, val / d))
            anus_grid.addWidget(sld, r_i, 1)
            self._intimate_sliders[attr] = sld

        anus_extra_sliders = [
            ("后庭触发半径 (Anus_Chufa_BanJing)", "sld_anus_radius", "Anus_Chufa_BanJing", 5, 500, 65, 10.0, "调节后庭近距自动开合触发半径 (0.5 ~ 50.0，默认 6.5*hs)"),
            ("后庭蠕动频率 (Anus_BreathPulse_Rate)", "sld_anus_bp_rate", "Anus_BreathPulse_Rate", 10, 400, 85, 100.0, "调节后庭独立呼吸蠕动频率 (0.10 ~ 4.00，默认 0.85)"),
            ("后庭蠕动幅度 (Anus_BreathPulse_Amp)", "sld_anus_bp_amp", "Anus_BreathPulse_Amp", 0, 100, 40, 100.0, "调节后庭独立呼吸蠕动幅度 (0.00 ~ 1.00，默认 0.40)"),
            ("后庭通道不透明度 (AnusCanal_Opacity)", "sld_anus_opacity", "AnusCanal_Opacity", 15, 100, 100, 100.0, "调节后庭通道网格不透明度 (0.15 ~ 1.00，默认 1.00)"),
            ("后庭内壁柔光 (AnusCanal_InnerGlow)", "sld_anus_glow", "AnusCanal_InnerGlow", 0, 100, 72, 100.0, "调节后庭通道内壁柔光亮度 (0.00 ~ 1.00，默认 0.72)"),
        ]
        base_r = len(anus_scale_specs)
        for off_r, (lbl, w_attr, attr, rmin, rmax, def_v, scale_div, tip) in enumerate(anus_extra_sliders):
            anus_grid.addWidget(QtWidgets.QLabel(lbl), base_r + off_r, 0)
            sld = QtWidgets.QSlider(QtCore.Qt.Horizontal)
            sld.setRange(rmin, rmax)
            sld.setValue(def_v)
            sld.setToolTip(tip)
            sld.valueChanged.connect(lambda val, a=attr, d=scale_div: self._on_intimate_slider_changed(a, val / d))
            anus_grid.addWidget(sld, base_r + off_r, 1)
            setattr(self, w_attr, sld)
        anus_v.addLayout(anus_grid)

        anus_chk_grid = QtWidgets.QGridLayout()
        self.chk_anus_auto = QtWidgets.QCheckBox("后庭自动开合 (Anus_Zidong_Kaihe)")
        self.chk_anus_auto.setToolTip("开启/关闭后庭触发器近距自动开合 (CTRL_Intimate.Anus_Zidong_Kaihe，支持 K 帧)")
        self.chk_anus_auto.toggled.connect(lambda v: self._on_intimate_slider_changed("Anus_Zidong_Kaihe", bool(v)))
        self.chk_anus_vis = QtWidgets.QCheckBox("显示后庭触发器 (Anus_Chufa_Xianshi)")
        self.chk_anus_vis.setToolTip("显示/隐藏后庭触发定位器 Anus_Chufa_LOC (CTRL_Intimate.Anus_Chufa_Xianshi)")
        self.chk_anus_vis.toggled.connect(lambda v: self._on_intimate_slider_changed("Anus_Chufa_Xianshi", bool(v)))
        self.chk_anus_bp_enable = QtWidgets.QCheckBox("后庭独立呼吸蠕动 (关则跟全局)")
        self.chk_anus_bp_enable.setToolTip("开启后使用后庭独立频率与幅度；关闭时自动跟随全局 BreathPulse (Anus_BreathPulse_Enable)")
        self.chk_anus_bp_enable.toggled.connect(lambda v: self._on_intimate_slider_changed("Anus_BreathPulse_Enable", bool(v)))
        self.chk_anus_tweakers = QtWidgets.QCheckBox("显示后庭微调环 (ShowAnusTweakers)")
        self.chk_anus_tweakers.setToolTip("显示/隐藏后庭表面微调控制环 (CTRL_Intimate.ShowAnusTweakers)")
        self.chk_anus_tweakers.toggled.connect(lambda v: self._on_intimate_slider_changed("ShowAnusTweakers", bool(v)))
        anus_chk_grid.addWidget(self.chk_anus_auto, 0, 0)
        anus_chk_grid.addWidget(self.chk_anus_vis, 0, 1)
        anus_chk_grid.addWidget(self.chk_anus_bp_enable, 1, 0)
        anus_chk_grid.addWidget(self.chk_anus_tweakers, 1, 1)
        anus_v.addLayout(anus_chk_grid)

        anus_cut_row = QtWidgets.QHBoxLayout()
        anus_cut_row.addWidget(QtWidgets.QLabel("后庭自动挖空 (AnusCutout_Mode):"))
        self.cmb_anus_cutout = QtWidgets.QComboBox()
        self.cmb_anus_cutout.setToolTip("控制后庭开口自动挖空模式，与前通道 Canal_Cutout_Mode 相互独立 (Off / AutoOpen / AlwaysOpen)")
        self.cmb_anus_cutout.addItems(["0 - 关闭 (Off)", "1 - 自动挖空 (AutoOpen)", "2 - 强制挖空 (AlwaysOpen)"])
        self.cmb_anus_cutout.setCurrentIndex(1)
        self.cmb_anus_cutout.currentIndexChanged.connect(lambda idx: self._on_intimate_slider_changed("AnusCutout_Mode", int(idx)))
        anus_cut_row.addWidget(self.cmb_anus_cutout, 1)
        anus_v.addLayout(anus_cut_row)

        anus_preset_row = QtWidgets.QHBoxLayout()
        anus_preset_row.addWidget(QtWidgets.QLabel("动画预设:"))
        self.cmb_anus_preset = QtWidgets.QComboBox()
        self.cmb_anus_preset.setToolTip("选择后庭动画预设键 (off / idle_pulse / clench_pulse / wide_wave / auto_trigger)")
        for _lbl, _key in (
            ("关闭复位 (off)", "off"),
            ("待机轻蠕动 (idle_pulse)", "idle_pulse"),
            ("紧缩脉动 (clench_pulse)", "clench_pulse"),
            ("大开波浪 (wide_wave)", "wide_wave"),
            ("近距自动触发 (auto_trigger)", "auto_trigger"),
        ):
            self.cmb_anus_preset.addItem(_lbl, _key)
        self.cmb_anus_preset.setCurrentIndex(1)
        self.btn_apply_anus_preset = QtWidgets.QPushButton("应用后庭预设")
        self.btn_apply_anus_preset.setToolTip("调用 set_anus_animation_preset 应用当前选中的后庭动画预设")
        self.btn_apply_anus_preset.clicked.connect(self._on_apply_anus_preset)
        anus_preset_row.addWidget(self.cmb_anus_preset, 1)
        anus_preset_row.addWidget(self.btn_apply_anus_preset)
        anus_v.addLayout(anus_preset_row)

        anus_btn_row = QtWidgets.QHBoxLayout()
        self.btn_sel_anus_chufa = QtWidgets.QPushButton("选中后庭触发器")
        self.btn_sel_anus_chufa.setToolTip("选中当前角色的后庭触发定位器 Anus_Chufa_LOC (select_anus_trigger)")
        self.btn_sel_anus_chufa.clicked.connect(self._on_select_anus_trigger)
        self.btn_snap_anus_trig_tab2 = QtWidgets.QPushButton("后庭触发器吸附到选中物")
        self.btn_snap_anus_trig_tab2.setToolTip("将 Anus_Chufa_LOC 吸附约束到视口选中物并开启自动开合与显示 (snap_anus_trigger_to_target)")
        self.btn_snap_anus_trig_tab2.clicked.connect(self._on_snap_anus_trigger)
        self.btn_rebuild_anus = QtWidgets.QPushButton("一键重建后庭")
        self.btn_rebuild_anus.setToolTip("无损重建当前角色后庭表面与通道，保留前通道 Canal_Geo (rebuild_anus_canal_for_character)")
        self.btn_rebuild_anus.clicked.connect(self._on_rebuild_anus_canal)
        anus_btn_row.addWidget(self.btn_sel_anus_chufa)
        anus_btn_row.addWidget(self.btn_snap_anus_trig_tab2)
        anus_btn_row.addWidget(self.btn_rebuild_anus)
        anus_v.addLayout(anus_btn_row)
        int_v.addWidget(anus_box)
        lay.addWidget(int_box)

        lay.addStretch(1)
        scroll.setWidget(inner_w)
        outer_lay.addWidget(scroll)
        self.tabs.addTab(tab, "2. 服装与私处驱动")

    # =========================================================================
    # Tab 3: Facial Picker
    # =========================================================================
    def _build_face_tab(self):
        tab = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(tab)

        f_top = QtWidgets.QHBoxLayout()
        f_top.addWidget(QtWidgets.QLabel("表情滑块板:"))
        self.cmb_face_ctrl = QtWidgets.QComboBox()
        self.cmb_face_ctrl.currentIndexChanged.connect(self._sync_face_ui_from_scene)
        btn_fsel = QtWidgets.QPushButton("选中3D板")
        btn_fsel.clicked.connect(lambda: self._select_ctrl(self._combo_node(self.cmb_face_ctrl)))
        self.btn_toggle_biaoqing_yangshi = QtWidgets.QPushButton("面板: 新版3D")
        self.btn_toggle_biaoqing_yangshi.setToolTip("一键切换头顶总控表情面板样式 Touding_Zongkong.Biaoqing_Yangshi：0 (Xinban_3D 新版3D) ↔ 1 (Jiuban 旧版2D)")
        self.btn_toggle_biaoqing_yangshi.clicked.connect(self._on_toggle_biaoqing_yangshi)
        btn_fref = QtWidgets.QPushButton("刷新")
        btn_fref.clicked.connect(self._refresh_scene_controllers)
        f_top.addWidget(self.cmb_face_ctrl, 1)
        f_top.addWidget(btn_fsel)
        f_top.addWidget(self.btn_toggle_biaoqing_yangshi)
        f_top.addWidget(btn_fref)
        lay.addLayout(f_top)

        # Quick Mood Preset Grid (4x3)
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
            ("微笑 (Smile)", "Mouth_Smile"),
            ("猫嘴 (Cat)", "Mouth_Cat"),
            ("亲亲 (Kiss)", "Mouth_Kiss"),
            ("吐舌 (Pero)", "Mouth_Tongue"),
        ]
        for idx, (lbl, sid) in enumerate(quick_sliders):
            r = idx // 2
            c = (idx % 2) * 2
            s_grid.addWidget(QtWidgets.QLabel(lbl), r, c)
            sld = QtWidgets.QSlider(QtCore.Qt.Horizontal)
            sld.setRange(0, 100)
            sld.setValue(0)
            sld.setToolTip(f"实时驱动视口 3D 表情板 {sid}")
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

        perf_box = QtWidgets.QGroupBox("近景微表情演出与呼吸 (支持 K 帧)")
        p_grid = QtWidgets.QGridLayout(perf_box)
        for row_i, (lbl, attr, rmin, rmax, def_v) in enumerate((
            ("脸红叠加强度 (BlushIntensity)", "BlushIntensity", 0, 100, 0),
            ("汗湿油光 (SweatGloss)", "SweatGloss", 0, 100, 0),
            ("眼神光透明度 (EyeHighlightOpacity)", "EyeHighlightOpacity", 0, 100, 100),
            ("眼皮跟随眼球 (EyelidFollow)", "EyelidFollow", 0, 100, 35),
        )):
            p_grid.addWidget(QtWidgets.QLabel(lbl), row_i, 0)
            sld = QtWidgets.QSlider(QtCore.Qt.Horizontal)
            sld.setRange(rmin, rmax)
            sld.setValue(def_v)
            sld.valueChanged.connect(lambda v, a=attr: self._on_perf_slider_changed(a, v / 100.0))
            p_grid.addWidget(sld, row_i, 1)
            self._perf_sliders[attr] = sld
        br_row = QtWidgets.QHBoxLayout()
        self.chk_breath_en = QtWidgets.QCheckBox("程序化呼吸 (BreathEnable)")
        self.chk_breath_en.toggled.connect(lambda v: self._on_perf_slider_changed("BreathEnable", bool(v)))
        self.sld_breath_rate = QtWidgets.QSlider(QtCore.Qt.Horizontal)
        self.sld_breath_rate.setRange(10, 300)
        self.sld_breath_rate.setValue(35)
        self.sld_breath_rate.valueChanged.connect(lambda v: self._on_perf_slider_changed("BreathRate", v / 100.0))
        self.sld_breath_amp = QtWidgets.QSlider(QtCore.Qt.Horizontal)
        self.sld_breath_amp.setRange(0, 300)
        self.sld_breath_amp.setValue(100)
        self.sld_breath_amp.valueChanged.connect(lambda v: self._on_perf_slider_changed("BreathAmp", v / 100.0))
        br_row.addWidget(self.chk_breath_en)
        br_row.addWidget(QtWidgets.QLabel("频率:"))
        br_row.addWidget(self.sld_breath_rate)
        br_row.addWidget(QtWidgets.QLabel("幅度:"))
        br_row.addWidget(self.sld_breath_amp)
        p_grid.addLayout(br_row, 4, 0, 1, 2)
        lay.addWidget(perf_box)
        lay.addStretch(1)
        self.tabs.addTab(tab, "3. 表情 Picker")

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
        btn_psel.clicked.connect(lambda: self._select_ctrl(self._combo_node(self.cmb_phys_ctrl)))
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
            ("ShowBustFK", "显示胸臀 FK", 3, 1),
            ("CollideTorsoLegs", "躯干大腿碰撞", 4, 0),
            ("CollideHeadShoulders", "头肩防穿模碰撞", 4, 1),
            ("ShowColliders", "显示碰撞胶囊", 5, 0),
        ]
        for attr, lbl, r, c in switches:
            chk = QtWidgets.QCheckBox(lbl)
            chk.toggled.connect(lambda v, a=attr: self._set_phys_attr(a, bool(v)))
            g_grid.addWidget(chk, r, c)
            self._phys_checks[attr] = chk
        lay.addWidget(g_box)

        ps_box = QtWidgets.QGroupBox("物理强度与胸臀弹性抖动")
        ps_grid = QtWidgets.QGridLayout(ps_box)
        for row_i, (lbl, attr, rmin, rmax, div, def_v) in enumerate((
            ("全局物理混合 (GlobalBlend)", "GlobalBlend", 0, 100, 100.0, 100),
            ("重力 (Gravity)", "Gravity", 0, 300, 10.0, 98),
            ("胸部弹性抖动 (BustJiggle)", "BustJiggle", 0, 100, 100.0, 0),
            ("臀部弹性抖动 (ButtJiggle)", "ButtJiggle", 0, 100, 100.0, 0),
        )):
            ps_grid.addWidget(QtWidgets.QLabel(lbl), row_i, 0)
            sld = QtWidgets.QSlider(QtCore.Qt.Horizontal)
            sld.setRange(rmin, rmax)
            sld.setValue(def_v)
            sld.valueChanged.connect(lambda v, a=attr, d=div: self._set_phys_attr(a, v / d))
            ps_grid.addWidget(sld, row_i, 1)
            self._phys_sliders[attr] = sld
        lay.addWidget(ps_box)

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
        btn_bake_fk = QtWidgets.QPushButton("一键烘焙当前时间轴物理到 FK 关键帧 (Bake Physics -> FK)")
        btn_bake_fk.clicked.connect(self._on_bake_physics_to_fk)
        lay.addWidget(btn_reset_fk)
        lay.addWidget(btn_bake_fk)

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
        btn_osel.clicked.connect(lambda: self._select_ctrl(self._combo_node(self.cmb_overhead_ctrl)))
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
            ("Biaoqing_Mianban", "3D 表情面板 (Biaoqing_Mianban)", 2, 0),
            ("Huanzhuang_Kongzhiqi", "换装穿脱图标 (Huanzhuang_Kongzhiqi)", 2, 1),
            ("Sichu_Kongzhiqi", "私处开合图标 (Sichu_Kongzhiqi)", 3, 0),
            ("Wuli_Kongzhiqi", "物理总控图标 (Wuli_Kongzhiqi)", 3, 1),
            ("Kongzhiqi_ZhiDing", "控制器穿透置顶显示 (alwaysDrawOnTop)", 4, 0),
            ("Shipin_Kongzhiqi", "饰品抓取控制 (Shipin_Kongzhiqi)", 4, 1),
        ]
        for attr, lbl, r, c in ctrl_toggles:
            chk = QtWidgets.QCheckBox(lbl)
            if attr == "Biaoqing_Mianban":
                chk.setToolTip("显示/隐藏角色头侧 3D 线条圆球表情面板 (Touding_Zongkong.Biaoqing_Mianban)")
            chk.toggled.connect(lambda v, a=attr: self._set_overhead_attr(a, bool(v)))
            gc_grid.addWidget(chk, r, c)
            self._overhead_checks[attr] = chk
        lbl_bqy = QtWidgets.QLabel("表情面板样式 (Biaoqing_Yangshi):")
        lbl_bqy.setToolTip("切换角色头侧表情面板样式 (Touding_Zongkong.Biaoqing_Yangshi: Xinban_3D / Jiuban)")
        self.cmb_biaoqing_yangshi = QtWidgets.QComboBox()
        self.cmb_biaoqing_yangshi.addItems(["0 - Xinban_3D (新版3D)", "1 - Jiuban (旧版2D)"])
        self.cmb_biaoqing_yangshi.setToolTip("切换角色头侧表情面板样式 (Touding_Zongkong.Biaoqing_Yangshi: Xinban_3D / Jiuban)")
        self.cmb_biaoqing_yangshi.currentIndexChanged.connect(lambda idx: self._set_overhead_attr("Biaoqing_Yangshi", idx))
        gc_grid.addWidget(lbl_bqy, 5, 0)
        gc_grid.addWidget(self.cmb_biaoqing_yangshi, 5, 1)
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
        self.chk_skirt_auto_lift = QtWidgets.QCheckBox("自动抬腿顶裙 (SkirtAutoLift)")
        self.chk_skirt_auto_lift.setChecked(True)
        self.chk_skirt_auto_lift.setToolTip("开启/关闭纯 DG 抬腿自动顶裙系统 (直连 Main.SkirtAutoLift，支持 K 帧)")
        self.chk_skirt_auto_lift.toggled.connect(lambda v: self._set_main_attr("SkirtAutoLift", bool(v)))
        gf_grid.addWidget(self.chk_skirt_auto_lift, 2, 1)
        lay.addWidget(g_fk)

        g_mod = QtWidgets.QGroupBox("模型显示、锁定与骨骼 (Moxing_Yu_Guge)")
        gm_lay = QtWidgets.QGridLayout(g_mod)
        for attr, lbl, r, c in (
            ("Moxing_Xianshi", "显示模型 (Moxing_Xianshi)", 0, 0),
            ("Guge_Xianshi", "显示原始骨骼 (Guge_Xianshi)", 0, 1),
            ("Daili_Moshi", "代理模式 60fps (Daili_Moshi)", 2, 0),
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

        anim_box = QtWidgets.QGroupBox("动画师效率与双人互动工具箱")
        ag = QtWidgets.QGridLayout(anim_box)
        btn_snap_fkik = QtWidgets.QPushButton("一键 FK ↔ IK 无缝对齐")
        btn_snap_fkik.setToolTip("对当前角色四肢执行 FK ↔ IK 原地无缝对齐")
        btn_snap_fkik.clicked.connect(self._on_snap_fk_ik)
        btn_snap_spine = QtWidgets.QPushButton("脊柱 FK ↔ IK 无缝对齐")
        btn_snap_spine.setToolTip("在当前帧原地无缝对齐躯干脊柱 FK ↔ IK (snap_adv_style_fk_ik Spine_M)")
        btn_snap_spine.clicked.connect(self._on_snap_spine_fk_ik)
        btn_snap_trig = QtWidgets.QPushButton("私处触发器吸附到当前选中物")
        btn_snap_trig.clicked.connect(self._on_snap_intimate_trigger)
        self.btn_snap_anus_trig = QtWidgets.QPushButton("后庭触发器吸附到当前选中物")
        self.btn_snap_anus_trig.setToolTip("将当前角色后庭触发定位器 (Anus_Chufa_LOC) 吸附并约束到视口选中目标，并自动开启后庭自动开合与显示 (snap_anus_trigger_to_target)")
        self.btn_snap_anus_trig.clicked.connect(self._on_snap_anus_trigger)
        btn_snap_ext = QtWidgets.QPushButton("IK/视线控吸附到外部目标 (先选控再选目标)")
        btn_snap_ext.clicked.connect(self._on_snap_external_target)
        btn_publish = QtWidgets.QPushButton("一键发布标准动画资产 (.ma)")
        btn_publish.clicked.connect(self._on_publish_asset)
        ag.addWidget(btn_snap_fkik, 0, 0)
        ag.addWidget(btn_snap_spine, 0, 1)
        ag.addWidget(btn_snap_trig, 1, 0)
        ag.addWidget(self.btn_snap_anus_trig, 1, 1)
        ag.addWidget(btn_snap_ext, 2, 0, 1, 2)
        ag.addWidget(btn_publish, 3, 0, 1, 2)
        lay.addWidget(anim_box)

        lay.addStretch(1)
        self.tabs.addTab(tab, "5. 头顶总控")

    # =========================================================================
    # Event Handlers
    # =========================================================================
    def _append_log(self, msg: str):
        self.txt_log.appendPlainText(msg)
        if getattr(self, "_in_append_log", False):
            return
        now = time.monotonic()
        if (now - float(getattr(self, "_last_log_flush_t", 0.0))) < 0.15:
            return
        self._in_append_log = True
        try:
            self._last_log_flush_t = now
            self.txt_log.repaint()
        finally:
            self._in_append_log = False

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
            try:
                parent_d = os.path.dirname(os.path.dirname(os.path.abspath(path)))
                if os.path.isdir(parent_d):
                    cmds.optionVar(sv=(OPTION_VAR_EXPORT_DIR, parent_d))
            except Exception:
                pass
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
            smooth_face_normals=self.chk_smooth_face.isChecked(),
            auto_fix_high_heels=self.chk_auto_heel_fix.isChecked(),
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
                f"角色 {res.char_name} 已成功导入！\n"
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
            outfit_ctrls = cmds.ls("*_CTRL_Outfit", type="transform", recursive=True) or []
            face_ctrls = cmds.ls("*_CTRL_Face", type="transform", recursive=True) or []
            phys_ctrls = cmds.ls("*_CTRL_Physics", type="transform", recursive=True) or []
            intimate_ctrls = cmds.ls("*_CTRL_Intimate", type="transform", recursive=True) or []
            overhead_ctrls = cmds.ls("*_Touding_Zongkong", type="transform", recursive=True) or []
            from .rig_sizing import get_char_display_name
            for cmb, items, target in (
                (self.cmb_outfit_ctrl, outfit_ctrls, select_outfit),
                (self.cmb_face_ctrl, face_ctrls, select_face),
                (self.cmb_phys_ctrl, phys_ctrls, select_phys),
                (self.cmb_intimate_ctrl, intimate_ctrls, None),
                (self.cmb_overhead_ctrl, overhead_ctrls, select_overhead),
            ):
                prev_sel = target or cmb.currentData()
                cmb.clear()
                for n in sorted(items):
                    disp = get_char_display_name(n)
                    cmb.addItem(f"{disp} ({n})" if disp else n, n)
                if prev_sel:
                    idx = cmb.findData(prev_sel)
                    if idx < 0:
                        idx = next((i for i in range(cmb.count()) if str(cmb.itemData(i)).split("|")[-1] == str(prev_sel).split("|")[-1]), -1)
                    if idx >= 0:
                        cmb.setCurrentIndex(idx)
        finally:
            self._updating_ui = False

        self._sync_outfit_ui_from_scene()
        self._sync_intimate_ui_from_scene()
        self._sync_face_ui_from_scene()
        self._sync_phys_ui_from_scene()
        self._sync_overhead_ui_from_scene()
        self._refresh_material_combo()
        self._sync_model_lock_btn()
        self._refresh_prop_bay()
        self._refresh_pose_char_combo()
        if hasattr(self, "_refresh_sculpt_keys_list"):
            self._refresh_sculpt_keys_list()
        if hasattr(self, "_refresh_squish_list"):
            self._refresh_squish_list()

    def _select_ctrl(self, node: str):
        if node and cmds.objExists(node):
            cmds.select(node, replace=True)

    # --- Outfit handlers ---
    def _sync_outfit_ui_from_scene(self):
        ctrl = self._combo_node(self.cmb_outfit_ctrl)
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
            if hasattr(self, "acc_lay"):
                while self.acc_lay.count():
                    item = self.acc_lay.takeAt(0)
                    if item.widget():
                        item.widget().deleteLater()
                self._acc_checks = {}
                for ua in cmds.listAttr(ctrl, userDefined=True) or []:
                    if ua.startswith("Shipin_"):
                        nn = cmds.attributeQuery(ua, node=ctrl, niceName=True) or ua[7:]
                        chk = QtWidgets.QCheckBox(nn)
                        chk.setChecked(bool(cmds.getAttr(f"{ctrl}.{ua}")))
                        chk.setToolTip(f"单独开关饰品 {nn}")
                        chk.toggled.connect(lambda v, a=ua, c=ctrl: cmds.setAttr(f"{c}.{a}", bool(v)) if cmds.objExists(c) else None)
                        self.acc_lay.addWidget(chk)
                        self._acc_checks[ua] = chk
                self.acc_lay.addStretch(1)
        finally:
            self._updating_ui = False

    def _on_outfit_slot_changed(self, idx: int):
        if self._updating_ui or idx < 0:
            return
        ctrl = self._combo_node(self.cmb_outfit_ctrl)
        if ctrl and cmds.objExists(ctrl):
            cmds.setAttr(f"{ctrl}.OutfitSlot", idx)

    def _on_garment_state_changed(self, attr_name: str, state_idx: int):
        if self._updating_ui:
            return
        ctrl = self._combo_node(self.cmb_outfit_ctrl)
        if ctrl and cmds.objExists(ctrl) and cmds.attributeQuery(attr_name, node=ctrl, exists=True):
            cmds.setAttr(f"{ctrl}.{attr_name}", state_idx)

    def _set_all_clothes_state(self, state_idx: int):
        ctrl = self._combo_node(self.cmb_outfit_ctrl)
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
        ctrl = self._combo_node(self.cmb_outfit_ctrl)
        if ctrl and cmds.objExists(ctrl) and cmds.attributeQuery("Accessories", node=ctrl, exists=True):
            cmds.setAttr(f"{ctrl}.Accessories", bool(checked))

    def _on_body_mask_changed(self, idx: int):
        if self._updating_ui or idx < 0:
            return
        ctrl = self._combo_node(self.cmb_outfit_ctrl)
        if ctrl and cmds.objExists(ctrl) and cmds.attributeQuery("BodyAlphaMask", node=ctrl, exists=True):
            cmds.setAttr(f"{ctrl}.BodyAlphaMask", idx)

    def _on_auto_nip_toggled(self, checked: bool):
        if self._updating_ui:
            return
        ctrl = self._combo_node(self.cmb_outfit_ctrl)
        if ctrl and cmds.objExists(ctrl) and cmds.attributeQuery("AutoFlattenNipple", node=ctrl, exists=True):
            cmds.setAttr(f"{ctrl}.AutoFlattenNipple", bool(checked))

    def _on_key_outfit(self):
        ctrl = self._combo_node(self.cmb_outfit_ctrl)
        if not ctrl or not cmds.objExists(ctrl):
            return
        attrs = ["OutfitSlot", "Accessories", "BodyAlphaMask", "AutoFlattenNipple"] + [a for _, a in CLOTHES_ATTR_INFO]
        for a in attrs:
            if cmds.attributeQuery(a, node=ctrl, exists=True):
                cmds.setKeyframe(ctrl, attribute=a)

    # --- Intimate & Nipple Driver handlers ---
    def _sync_intimate_ui_from_scene(self):
        ctrl = self._combo_node(self.cmb_intimate_ctrl)
        if not ctrl or not cmds.objExists(ctrl):
            return
        self._updating_ui = True
        try:
            for attr, sld in self._intimate_sliders.items():
                if cmds.attributeQuery(attr, node=ctrl, exists=True):
                    scale_mul = 10.0 if attr in _INTIMATE_SCALE10_ATTRS else 100.0
                    sld.setValue(int(round(float(cmds.getAttr(f"{ctrl}.{attr}")) * scale_mul)))
            if hasattr(self, "cmb_anus_open_mode"):
                has_am = cmds.attributeQuery("AnusOpenMode", node=ctrl, exists=True)
                self.cmb_anus_open_mode.setEnabled(has_am)
                if has_am:
                    self.cmb_anus_open_mode.setCurrentIndex(int(cmds.getAttr(f"{ctrl}.AnusOpenMode")))
            if hasattr(self, "chk_intimate_auto") and cmds.attributeQuery("Zidong_Kaihe", node=ctrl, exists=True):
                self.chk_intimate_auto.setChecked(bool(cmds.getAttr(f"{ctrl}.Zidong_Kaihe")))
            if hasattr(self, "chk_intimate_vis") and cmds.attributeQuery("Chufa_Xianshi", node=ctrl, exists=True):
                self.chk_intimate_vis.setChecked(bool(cmds.getAttr(f"{ctrl}.Chufa_Xianshi")))
            if hasattr(self, "sld_intimate_radius") and cmds.attributeQuery("Chufa_BanJing", node=ctrl, exists=True):
                self.sld_intimate_radius.setValue(int(round(float(cmds.getAttr(f"{ctrl}.Chufa_BanJing")) * 10.0)))
            if hasattr(self, "chk_breath_pulse") and cmds.attributeQuery("BreathPulse_Enable", node=ctrl, exists=True):
                self.chk_breath_pulse.setChecked(bool(cmds.getAttr(f"{ctrl}.BreathPulse_Enable")))
            if hasattr(self, "sld_breath_pulse_rate") and cmds.attributeQuery("BreathPulse_Rate", node=ctrl, exists=True):
                self.sld_breath_pulse_rate.setValue(int(round(float(cmds.getAttr(f"{ctrl}.BreathPulse_Rate")) * 100.0)))
            if hasattr(self, "sld_breath_pulse_amp") and cmds.attributeQuery("BreathPulse_Amp", node=ctrl, exists=True):
                self.sld_breath_pulse_amp.setValue(int(round(float(cmds.getAttr(f"{ctrl}.BreathPulse_Amp")) * 100.0)))
            if hasattr(self, "cmb_canal_cutout") and cmds.attributeQuery("Canal_Cutout_Mode", node=ctrl, exists=True):
                self.cmb_canal_cutout.setCurrentIndex(int(cmds.getAttr(f"{ctrl}.Canal_Cutout_Mode")))
            if hasattr(self, "sld_canal_glow") and cmds.attributeQuery("Canal_InnerGlow", node=ctrl, exists=True):
                self.sld_canal_glow.setValue(int(round(float(cmds.getAttr(f"{ctrl}.Canal_InnerGlow")) * 100.0)))
            for w_name, attr_n, kind, mul in (
                ("chk_anus_auto", "Anus_Zidong_Kaihe", "bool", 1.0),
                ("chk_anus_vis", "Anus_Chufa_Xianshi", "bool", 1.0),
                ("sld_anus_radius", "Anus_Chufa_BanJing", "sld", 10.0),
                ("chk_anus_bp_enable", "Anus_BreathPulse_Enable", "bool", 1.0),
                ("sld_anus_bp_rate", "Anus_BreathPulse_Rate", "sld", 100.0),
                ("sld_anus_bp_amp", "Anus_BreathPulse_Amp", "sld", 100.0),
                ("chk_anus_tweakers", "ShowAnusTweakers", "bool", 1.0),
                ("cmb_anus_cutout", "AnusCutout_Mode", "cmb", 1.0),
                ("sld_anus_opacity", "AnusCanal_Opacity", "sld", 100.0),
                ("sld_anus_glow", "AnusCanal_InnerGlow", "sld", 100.0),
            ):
                if not hasattr(self, w_name):
                    continue
                w = getattr(self, w_name)
                has_a = cmds.attributeQuery(attr_n, node=ctrl, exists=True)
                w.setEnabled(has_a)
                if not has_a:
                    continue
                val = cmds.getAttr(f"{ctrl}.{attr_n}")
                if kind == "bool":
                    w.setChecked(bool(val))
                elif kind == "cmb":
                    w.setCurrentIndex(int(val))
                else:
                    w.setValue(int(round(float(val) * mul)))
        finally:
            self._updating_ui = False

    def _on_select_chufa_loc(self):
        c_short = self._combo_node(self.cmb_intimate_ctrl).split("|")[-1]
        pref = c_short[:-len("_CTRL_Intimate")] if c_short.endswith("_CTRL_Intimate") else ""
        cand = f"{pref}_Tongdao_Chufa_LOC" if pref else "*_Tongdao_Chufa_LOC"
        hits = cmds.ls(cand, type="transform", long=True, recursive=True) or []
        if hits:
            cmds.select(hits[0], replace=True)

    def _on_select_anus_trigger(self):
        from .ctrl_intimate import select_anus_trigger
        ictrl = self._combo_node(self.cmb_intimate_ctrl)
        if not ictrl or not cmds.objExists(ictrl):
            self._append_log("[后庭触发器] 未找到当前角色的 CTRL_Intimate。")
            return
        hit = select_anus_trigger(ictrl)
        if hit:
            self._append_log(f"[后庭触发器] 已选中 {hit}")
        else:
            self._append_log(f"[后庭触发器] 未找到 {ictrl} 对应的 Anus_Chufa_LOC。")

    def _on_apply_anus_preset(self):
        from .ctrl_intimate import set_anus_animation_preset
        ictrl = self._combo_node(self.cmb_intimate_ctrl)
        if not ictrl or not cmds.objExists(ictrl):
            QtWidgets.QMessageBox.information(self, "提示", "请先选择有效的 CTRL_Intimate 控制器。")
            return
        preset = str(self.cmb_anus_preset.currentData() or "idle_pulse")
        try:
            res = set_anus_animation_preset(ictrl, preset=preset)
            self._sync_intimate_ui_from_scene()
            self._append_log(f"[后庭预设] 已应用 {res.get('preset', preset)} ({len(res.get('applied') or {})} 项属性)。")
        except Exception as exc:
            self._append_log(f"[后庭预设] 应用失败: {exc}")
            QtWidgets.QMessageBox.warning(self, "后庭预设失败", str(exc))

    def _on_rebuild_anus_canal(self):
        from .ctrl_intimate import rebuild_anus_canal_for_character
        ictrl = self._combo_node(self.cmb_intimate_ctrl)
        if not ictrl or not cmds.objExists(ictrl):
            QtWidgets.QMessageBox.information(self, "提示", "请先选择有效的 CTRL_Intimate 控制器。")
            return
        try:
            res = rebuild_anus_canal_for_character(intimate_ctrl=ictrl)
            self._sync_intimate_ui_from_scene()
            self._append_log(f"[重建后庭] 已无损重建 {res.get('prefix', '')} 后庭表面与通道（前通道保留）。")
        except Exception as exc:
            self._append_log(f"[重建后庭] 失败: {exc}")
            QtWidgets.QMessageBox.warning(self, "重建后庭失败", str(exc))

    def _on_intimate_slider_changed(self, attr: str, val: float):
        if self._updating_ui:
            return
        ctrl = self._combo_node(self.cmb_intimate_ctrl)
        if ctrl and cmds.objExists(ctrl) and cmds.attributeQuery(attr, node=ctrl, exists=True):
            cmds.setAttr(f"{ctrl}.{attr}", val)

    def _on_key_intimate(self):
        ctrl = self._combo_node(self.cmb_intimate_ctrl)
        if not ctrl or not cmds.objExists(ctrl):
            return
        for attr in list(self._intimate_sliders.keys()) + [
            "AnusOpenMode", "AnusCanal_Visible",
            "Zidong_Kaihe", "Chufa_BanJing", "Chufa_Xianshi",
            "BreathPulse_Enable", "BreathPulse_Rate", "BreathPulse_Amp",
            "Canal_Cutout_Mode", "Canal_InnerGlow",
            "Anus_Zidong_Kaihe", "Anus_Chufa_BanJing", "Anus_Chufa_Xianshi",
            "Anus_BreathPulse_Enable", "Anus_BreathPulse_Rate", "Anus_BreathPulse_Amp",
            "ShowAnusTweakers", "AnusCutout_Mode",
            "AnusCanal_Opacity", "AnusCanal_InnerGlow",
        ]:
            if cmds.attributeQuery(attr, node=ctrl, exists=True):
                cmds.setKeyframe(ctrl, attribute=attr)

    # --- Face handlers ---
    def _face_prefix(self) -> str:
        c_short = self._combo_node(self.cmb_face_ctrl).split("|")[-1]
        return c_short[:-len("_CTRL_Face")] if c_short.endswith("_CTRL_Face") else ""

    def _find_3d_slider(self, sid: str) -> Optional[str]:
        pref = self._face_prefix()
        cand = f"{pref}_SLD_{sid}" if pref else f"*_SLD_{sid}"
        hits = cmds.ls(cand, type="transform", recursive=True) or []
        return hits[0] if hits else None

    def _find_joy_ctrl(self, jid: str) -> Optional[str]:
        pref = self._face_prefix()
        cand = f"{pref}_{jid}" if pref else f"*_{jid}"
        hits = cmds.ls(cand, type="transform", recursive=True) or []
        return hits[0] if hits else None

    def _sync_face_ui_from_scene(self):
        ctrl = self._combo_node(self.cmb_face_ctrl)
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
                if sid == "Blink_L":
                    j = self._find_joy_ctrl("JOY_Eye_L")
                    if j:
                        sld.setValue(int(round(max(0.0, -float(cmds.getAttr(f"{j}.translateY")) / 1.1) * 100)))
                elif sid == "Blink_R":
                    j = self._find_joy_ctrl("JOY_Eye_R")
                    if j:
                        sld.setValue(int(round(max(0.0, -float(cmds.getAttr(f"{j}.translateY")) / 1.1) * 100)))
                elif sid == "Blink_Both":
                    jl = self._find_joy_ctrl("JOY_Eye_L")
                    jr = self._find_joy_ctrl("JOY_Eye_R")
                    if jl and jr:
                        v = 0.5 * (-float(cmds.getAttr(f"{jl}.translateY")) - float(cmds.getAttr(f"{jr}.translateY"))) / 1.1
                        sld.setValue(int(round(max(0.0, v) * 100)))
                else:
                    node = self._find_3d_slider(sid)
                    if node:
                        ty = float(cmds.getAttr(f"{node}.translateY"))
                        sld.setValue(int(round((ty / SLIDER_RAIL_HEIGHT) * 100)))
            pref = self._face_prefix()
            for attr, sld in self._perf_sliders.items():
                if attr in ("BlushIntensity", "SweatGloss", "EyeHighlightOpacity") and cmds.attributeQuery(attr, node=ctrl, exists=True):
                    sld.setValue(int(round(float(cmds.getAttr(f"{ctrl}.{attr}")) * 100)))
                elif attr == "EyelidFollow":
                    for cand in (f"{pref}_ADV:AimEye_M", f"{pref}_CTRL_EyeAim"):
                        if cmds.objExists(cand) and cmds.attributeQuery(attr, node=cand, exists=True):
                            sld.setValue(int(round(float(cmds.getAttr(f"{cand}.{attr}")) * 100)))
                            break
            ov = f"{pref}_Touding_Zongkong" if pref else self._combo_node(self.cmb_overhead_ctrl)
            if ov and cmds.objExists(ov):
                if hasattr(self, "chk_breath_en") and cmds.attributeQuery("BreathEnable", node=ov, exists=True):
                    self.chk_breath_en.setChecked(bool(cmds.getAttr(f"{ov}.BreathEnable")))
                if hasattr(self, "sld_breath_rate") and cmds.attributeQuery("BreathRate", node=ov, exists=True):
                    self.sld_breath_rate.setValue(int(round(float(cmds.getAttr(f"{ov}.BreathRate")) * 100)))
                if hasattr(self, "sld_breath_amp") and cmds.attributeQuery("BreathAmp", node=ov, exists=True):
                    self.sld_breath_amp.setValue(int(round(float(cmds.getAttr(f"{ov}.BreathAmp")) * 100)))
        finally:
            self._updating_ui = False
        self._sync_biaoqing_yangshi_ui()

    def _set_face_attr(self, attr: str, value):
        if self._updating_ui:
            return
        ctrl = self._combo_node(self.cmb_face_ctrl)
        if ctrl and cmds.objExists(ctrl) and cmds.attributeQuery(attr, node=ctrl, exists=True):
            cmds.setAttr(f"{ctrl}.{attr}", value)

    def _on_3d_slider_changed(self, sid: str, norm_val: float):
        if self._updating_ui:
            return
        if sid == "Blink_L":
            j = self._find_joy_ctrl("JOY_Eye_L")
            if j:
                cmds.setAttr(f"{j}.translateY", -max(0.0, min(1.0, norm_val)) * 1.1)
            return
        if sid == "Blink_R":
            j = self._find_joy_ctrl("JOY_Eye_R")
            if j:
                cmds.setAttr(f"{j}.translateY", -max(0.0, min(1.0, norm_val)) * 1.1)
            return
        if sid == "Blink_Both":
            for jid in ("JOY_Eye_L", "JOY_Eye_R"):
                j = self._find_joy_ctrl(jid)
                if j:
                    cmds.setAttr(f"{j}.translateY", -max(0.0, min(1.0, norm_val)) * 1.1)
            return
        node = self._find_3d_slider(sid)
        if node and cmds.objExists(node):
            cmds.setAttr(f"{node}.translateY", max(0.0, min(1.0, norm_val)) * SLIDER_RAIL_HEIGHT)
        elif sid == "Lip_A":
            jm = self._find_joy_ctrl("JOY_Mouth")
            if jm:
                cmds.setAttr(f"{jm}.translateY", -max(0.0, min(1.0, norm_val)) * 2.6)

    def _zero_all_3d_sliders(self):
        pref = self._face_prefix()
        pat = f"{pref}_SLD_*" if pref else "*_SLD_*"
        for n in cmds.ls(pat, type="transform", recursive=True) or []:
            if not n.endswith("_GRP") and not n.endswith("_rail") and not n.endswith("_lbl"):
                try:
                    cmds.setAttr(f"{n}.translateY", 0.0)
                except Exception:
                    pass
        for jid in ("JOY_Brow_L", "JOY_Brow_R", "JOY_Eye_L", "JOY_Eye_R", "JOY_Mood", "JOY_Mouth"):
            j = self._find_joy_ctrl(jid)
            if j:
                for a in ("tx", "ty"):
                    try:
                        cmds.setAttr(f"{j}.{a}", 0.0)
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
            for cn in cmds.ls(c_pat, type="transform", recursive=True) or []:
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
        from .ctrl_facial_panel import reset_facial_panel_sliders
        reset_facial_panel_sliders(pref)

    def _apply_mood_preset(self, values: dict):
        ctrl = self._combo_node(self.cmb_face_ctrl)
        if not ctrl or not cmds.objExists(ctrl):
            return
        self._zero_all_3d_sliders()
        for k, v in (("EyebrowPattern", 0), ("EyebrowOpen", 1.0), ("EyesPattern", 0), ("EyesOpen", 1.0), ("MouthPattern", 0), ("MouthOpen", 0.0), ("TongueVisible", False)):
            if cmds.attributeQuery(k, node=ctrl, exists=True):
                cmds.setAttr(f"{ctrl}.{k}", v)
        for key, val in values.items():
            if key.startswith("JOY_") and isinstance(val, tuple):
                j = self._find_joy_ctrl(key)
                if j:
                    half = 1.1 if ("Brow" in key or "Eye" in key) else 2.6
                    cmds.setAttr(f"{j}.translateX", float(val[0]) * half)
                    cmds.setAttr(f"{j}.translateY", float(val[1]) * half)
            elif key.startswith("SLD_"):
                node = self._find_3d_slider(key[4:])
                if node:
                    cmds.setAttr(f"{node}.translateY", max(0.0, min(1.0, float(val))) * SLIDER_RAIL_HEIGHT)
            elif cmds.attributeQuery(key, node=ctrl, exists=True):
                cmds.setAttr(f"{ctrl}.{key}", val)
        self._sync_face_ui_from_scene()

    def _on_reset_face(self):
        self._apply_mood_preset({})

    def _on_key_face(self):
        ctrl = self._combo_node(self.cmb_face_ctrl)
        if not ctrl or not cmds.objExists(ctrl):
            return
        for a in ("EyebrowPattern", "EyebrowOpen", "EyesPattern", "EyesOpen", "MouthPattern", "MouthOpen",
                  "Tears_S", "Tears_M", "Tears_L", "TongueVisible", "BlushIntensity", "SweatGloss", "EyeHighlightOpacity"):
            if cmds.attributeQuery(a, node=ctrl, exists=True):
                cmds.setKeyframe(ctrl, attribute=a)
        pref = self._face_prefix()
        for jid in ("JOY_Brow_L", "JOY_Brow_R", "JOY_Eye_L", "JOY_Eye_R", "JOY_Mood", "JOY_Mouth"):
            j = self._find_joy_ctrl(jid)
            if j:
                cmds.setKeyframe(j, attribute=["translateX", "translateY"])
        for n in cmds.ls(f"{pref}_SLD_*" if pref else "*_SLD_*", type="transform", recursive=True) or []:
            if not n.endswith("_GRP") and not n.endswith("_rail") and not n.endswith("_lbl"):
                try:
                    cmds.setKeyframe(n, attribute="translateY")
                except Exception:
                    pass
        for sfx in (
            "Meimao_L_CTRL", "Meimao_R_CTRL", "Meixin_CTRL",
            "Yanpi_L_CTRL", "Yanpi_R_CTRL", "XiaYanpi_L_CTRL", "XiaYanpi_R_CTRL",
            "Bizi_CTRL", "Lianjia_L_CTRL", "Lianjia_R_CTRL",
            "Zuiba_CTRL", "Zuijiao_L_CTRL", "Zuijiao_R_CTRL",
            "Xiaba_CTRL", "Shetou_CTRL",
        ):
            for cn in cmds.ls(f"{pref}_{sfx}" if pref else f"*_{sfx}", type="transform", recursive=True) or []:
                for a in ("tx", "ty"):
                    try:
                        if not cmds.getAttr(f"{cn}.{a}", lock=True):
                            cmds.setKeyframe(cn, attribute=a)
                    except Exception:
                        pass
                for ua in cmds.listAttr(cn, userDefined=True, keyable=True) or []:
                    try:
                        if cmds.getAttr(f"{cn}.{ua}", type=True) in ("double", "float"):
                            cmds.setKeyframe(cn, attribute=ua)
                    except Exception:
                        pass
        from .ctrl_facial_panel import get_facial_panel_sliders
        for fp_sld in get_facial_panel_sliders(pref):
            try:
                if not cmds.getAttr(f"{fp_sld}.translateY", lock=True):
                    cmds.setKeyframe(fp_sld, attribute="translateY")
            except Exception:
                pass

    # --- Secondary FK & Local Physics handlers ---
    def _sync_phys_ui_from_scene(self):
        ctrl = self._combo_node(self.cmb_phys_ctrl)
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
            for attr, div in (("GlobalBlend", 100.0), ("Gravity", 10.0), ("BustJiggle", 100.0), ("ButtJiggle", 100.0)):
                if attr in self._phys_sliders and cmds.attributeQuery(attr, node=ctrl, exists=True):
                    self._phys_sliders[attr].setValue(int(round(float(cmds.getAttr(f"{ctrl}.{attr}")) * div)))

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
        ctrl = self._combo_node(self.cmb_phys_ctrl)
        if ctrl and cmds.objExists(ctrl) and cmds.attributeQuery(attr, node=ctrl, exists=True):
            cmds.setAttr(f"{ctrl}.{attr}", val)

    def _set_all_local_dyn(self, val: float):
        ctrl = self._combo_node(self.cmb_phys_ctrl)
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
        c_short = self._combo_node(self.cmb_phys_ctrl).split("|")[-1]
        pref = c_short[:-len("_CTRL_Physics")] if c_short.endswith("_CTRL_Physics") else ""
        grp_name = f"{pref}_FK_{cat}_GRP" if pref else f"*_FK_{cat}_GRP"
        grps = cmds.ls(grp_name, long=True, recursive=True) or []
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
        c_short = self._combo_node(self.cmb_phys_ctrl).split("|")[-1]
        pref = c_short[:-len("_CTRL_Physics")] if c_short.endswith("_CTRL_Physics") else ""
        grp_name = f"{pref}_SecondaryFK_GRP" if pref else "*_SecondaryFK_GRP"
        grps = cmds.ls(grp_name, long=True, recursive=True) or []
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
        ctrl = self._combo_node(self.cmb_overhead_ctrl)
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
            if hasattr(self, "chk_skirt_auto_lift"):
                main_c = self._find_active_main_ctrl()
                has_sl = bool(main_c and cmds.objExists(main_c) and cmds.attributeQuery("SkirtAutoLift", node=main_c, exists=True))
                self.chk_skirt_auto_lift.setEnabled(has_sl)
                if has_sl:
                    self.chk_skirt_auto_lift.setChecked(bool(cmds.getAttr(f"{main_c}.SkirtAutoLift")))
        finally:
            self._updating_ui = False
        self._sync_model_lock_btn()
        self._sync_biaoqing_yangshi_ui()

    def _resolve_biaoqing_overhead_ctrl(self) -> Optional[str]:
        ov = self._combo_node(self.cmb_overhead_ctrl) if hasattr(self, "cmb_overhead_ctrl") else ""
        if ov and cmds.objExists(ov):
            return ov
        pref = self._face_prefix() if hasattr(self, "cmb_face_ctrl") else ""
        if pref:
            cand = f"{pref}_Touding_Zongkong"
            if cmds.objExists(cand):
                return cand
        return self._active_overhead_ctrl()

    def _sync_biaoqing_yangshi_ui(self):
        ov = self._resolve_biaoqing_overhead_ctrl()
        has_attr = bool(ov and cmds.objExists(ov) and cmds.attributeQuery("Biaoqing_Yangshi", node=ov, exists=True))
        if has_attr:
            cur = 1 if int(cmds.getAttr(f"{ov}.Biaoqing_Yangshi")) != 0 else 0
            if hasattr(self, "cmb_biaoqing_yangshi"):
                self.cmb_biaoqing_yangshi.blockSignals(True)
                try:
                    self.cmb_biaoqing_yangshi.setEnabled(True)
                    self.cmb_biaoqing_yangshi.setCurrentIndex(cur)
                finally:
                    self.cmb_biaoqing_yangshi.blockSignals(False)
            if hasattr(self, "btn_toggle_biaoqing_yangshi"):
                self.btn_toggle_biaoqing_yangshi.setEnabled(True)
                self.btn_toggle_biaoqing_yangshi.setText("面板: 新版3D" if cur == 0 else "面板: 旧版2D")
        else:
            if hasattr(self, "cmb_biaoqing_yangshi"):
                self.cmb_biaoqing_yangshi.setEnabled(False)
            if hasattr(self, "btn_toggle_biaoqing_yangshi"):
                self.btn_toggle_biaoqing_yangshi.setEnabled(False)
                self.btn_toggle_biaoqing_yangshi.setText("面板: 未检测到")

    def _on_toggle_biaoqing_yangshi(self):
        ov = self._resolve_biaoqing_overhead_ctrl()
        if not ov or not cmds.objExists(ov) or not cmds.attributeQuery("Biaoqing_Yangshi", node=ov, exists=True):
            self._append_log("[表情样式] 当前角色头顶总控未检测到 Biaoqing_Yangshi 属性。")
            self._sync_biaoqing_yangshi_ui()
            return
        new_val = 1 if int(cmds.getAttr(f"{ov}.Biaoqing_Yangshi")) == 0 else 0
        cmds.setAttr(f"{ov}.Biaoqing_Yangshi", new_val)
        self._sync_biaoqing_yangshi_ui()
        label = "Xinban_3D 新版3D" if new_val == 0 else "Jiuban 旧版2D"
        self._append_log(f"[表情样式] {ov}.Biaoqing_Yangshi -> {new_val} ({label})。")

    def _active_overhead_prefix(self) -> str:
        node = self._combo_node(self.cmb_overhead_ctrl) or self._combo_node(self.cmb_outfit_ctrl)
        if not node:
            return ""
        c_short = node.split("|")[-1]
        if c_short.endswith("_Touding_Zongkong"):
            return c_short[:-len("_Touding_Zongkong")]
        return c_short.split("_Touding_")[0].split("_CTRL_")[0]

    def _find_active_main_ctrl(self) -> Optional[str]:
        pref = self._active_overhead_prefix()
        if not pref:
            return None
        from .rig_adv_style import _find_char_ctrl, _split_ns_prefix
        _, bare = _split_ns_prefix(pref)
        return _find_char_ctrl(pref, f"{bare}_Main")

    def _set_main_attr(self, attr: str, val):
        if self._updating_ui:
            return
        main_c = self._find_active_main_ctrl()
        if main_c and cmds.objExists(main_c) and cmds.attributeQuery(attr, node=main_c, exists=True):
            cmds.setAttr(f"{main_c}.{attr}", val)

    def _set_overhead_attr(self, attr: str, val):
        if self._updating_ui:
            return
        ctrl = self._combo_node(self.cmb_overhead_ctrl)
        if ctrl and cmds.objExists(ctrl) and cmds.attributeQuery(attr, node=ctrl, exists=True):
            cmds.setAttr(f"{ctrl}.{attr}", val)
            if attr == "Moxing_Suoding":
                self._sync_model_lock_btn()
            elif attr == "Biaoqing_Yangshi":
                self._sync_biaoqing_yangshi_ui()

    def _apply_overhead_dict(self, mapping: Dict[str, bool]):
        ctrl = self._combo_node(self.cmb_overhead_ctrl)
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
            "Huanzhuang_Kongzhiqi": False, "Shipin_Kongzhiqi": False, "Sichu_Kongzhiqi": False, "Wuli_Kongzhiqi": False,
            "Toufa_FK": False, "Yifu_FK": False, "Shipin_FK": False, "Xiongbu_FK": False,
        })

    def _overhead_preset_body_only(self):
        self._apply_overhead_dict({
            "Shenti_Kongzhiqi": True, "Jianbang_Kongzhiqi": True,
            "Shixian_Kongzhiqi": True, "Lianbu_Kongzhiqi": False, "Biaoqing_Mianban": False,
            "Huanzhuang_Kongzhiqi": False, "Shipin_Kongzhiqi": False, "Sichu_Kongzhiqi": False, "Wuli_Kongzhiqi": False,
            "Toufa_FK": False, "Yifu_FK": False, "Shipin_FK": False, "Xiongbu_FK": False,
        })

    def _overhead_preset_show_all(self):
        self._apply_overhead_dict({
            "Shenti_Kongzhiqi": True, "Jianbang_Kongzhiqi": True,
            "Shixian_Kongzhiqi": True, "Lianbu_Kongzhiqi": True, "Biaoqing_Mianban": True,
            "Huanzhuang_Kongzhiqi": True, "Shipin_Kongzhiqi": True, "Sichu_Kongzhiqi": True, "Wuli_Kongzhiqi": True,
            "Toufa_FK": True, "Yifu_FK": True, "Shipin_FK": True, "Xiongbu_FK": True,
        })

    def _select_on_face_controls(self):
        c_short = self._combo_node(self.cmb_overhead_ctrl).split("|")[-1]
        pref = c_short[:-len("_Touding_Zongkong")] if c_short.endswith("_Touding_Zongkong") else ""
        grp = f"{pref}_Lianbu_Kongzhiqi_GRP" if pref else "*_Lianbu_Kongzhiqi_GRP"
        hits = cmds.ls(grp, type="transform", long=True, recursive=True) or []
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
            disp = pr.get("displayName") or pr.get("name", "Prop")
            tags = []
            if pr.get("kind") == "folder":
                tags.append("组合")
            if pr.get("parentKind") == "char" and pr.get("parentName"):
                tags.append(f"挂于{pr.get('parentName')}")
            if pr.get("visible") is False:
                tags.append("隐藏")
            tag_str = f" ({'/'.join(tags)})" if tags else ""
            self.cmb_bridge_items.addItem(f"[道具] {disp}{tag_str}", ("prop", int(pr.get("id", 0))))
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
            slots_arg = self.cmb_bridge_slots.currentData() or "all"
            res = live_bridge.pull_character(ident, port=port, slots=slots_arg)
        else:
            res = live_bridge.pull_prop(ident, port=port, include_inactive=True)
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


    def _on_auto_skin_transfer(self):
        sel = cmds.ls(sl=True, type="transform", long=True) or []
        if len(sel) < 2:
            QtWidgets.QMessageBox.information(self, "提示", "请先在场景中依次选中：[1. 目标网格] [2. 参考已蒙皮网格]。")
            return
        from .auto_skin import apply_auto_skin_in_maya
        try:
            sc = apply_auto_skin_in_maya(sel[0], [], ref_mesh=sel[1])
            self._append_log(f"[AutoSkin] 已将 {sel[1]} 的权重传递到 {sel[0]} ({sc})。")
        except Exception as exc:
            self._append_log(f"[AutoSkin] 失败: {exc}")

    def _active_char_prefix(self) -> Optional[str]:
        ctrl = self._combo_node(self.cmb_outfit_ctrl) or self._combo_node(self.cmb_overhead_ctrl)
        if not ctrl and hasattr(self, "cmb_pose_char"):
            d = self.cmb_pose_char.currentData()
            if d:
                return str(d).split("|")[-1].strip() or None
        if not ctrl:
            return None
        short = str(ctrl).split("|")[-1]
        return short.split("_CTRL_")[0].split("_Touding_")[0] or None

    @staticmethod
    def _format_vram_note(cfg: Optional[dict]) -> str:
        if not isinstance(cfg, dict):
            return ""
        vram = cfg.get("free_vram_mb")
        eff_dev = cfg.get("effective_device")
        if cfg.get("vram_fallback"):
            return f" [低显存 <2500 MiB 已自动回退 CPU 防崩 | 可用显存:{vram} MiB | effective_device:{eff_dev}]"
        if vram is not None:
            return f" [可用显存:{vram} MiB | effective_device:{eff_dev}]"
        return ""

    def _active_overhead_ctrl(self) -> Optional[str]:
        pref = self._active_char_prefix()
        if pref and cmds.objExists(f"{pref}_Touding_Zongkong"):
            return f"{pref}_Touding_Zongkong"
        ctrl = self._combo_node(self.cmb_overhead_ctrl) if hasattr(self, "cmb_overhead_ctrl") else ""
        return ctrl if (ctrl and cmds.objExists(ctrl)) else None

    def _sync_model_lock_btn(self):
        if not hasattr(self, "btn_toggle_model_lock"):
            return
        ov = self._active_overhead_ctrl()
        if not ov or not cmds.attributeQuery("Moxing_Suoding", node=ov, exists=True):
            self.btn_toggle_model_lock.setText("解锁可选面")
            self.btn_toggle_model_lock.setEnabled(False)
            return
        self.btn_toggle_model_lock.setEnabled(True)
        cur_val = int(cmds.getAttr(f"{ov}.Moxing_Suoding"))
        self.btn_toggle_model_lock.setText("参考锁定" if cur_val == 0 else "解锁可选面")

    def _on_toggle_model_lock(self):
        ov = self._active_overhead_ctrl()
        if not ov or not cmds.attributeQuery("Moxing_Suoding", node=ov, exists=True):
            self._append_log("[模型锁定] 当前角色未检测到头顶总控 Moxing_Suoding 属性。")
            return
        cur_val = int(cmds.getAttr(f"{ov}.Moxing_Suoding"))
        new_val = 2 if cur_val == 0 else 0
        cmds.setAttr(f"{ov}.Moxing_Suoding", new_val)
        if hasattr(self, "cmb_moxing_suoding"):
            self._updating_ui = True
            try:
                self.cmb_moxing_suoding.setCurrentIndex(new_val)
            finally:
                self._updating_ui = False
        self._sync_model_lock_btn()
        desc = "可选面 (可在视口点选衣服面)" if new_val == 0 else "参考锁定"
        self._append_log(f"[模型锁定] {ov}.Moxing_Suoding -> {new_val} ({desc})。")

    def _refresh_material_combo(self):
        if not hasattr(self, "cmb_render_mat"):
            return
        cur = str(self.cmb_render_mat.currentData() or "")
        self.cmb_render_mat.blockSignals(True)
        try:
            self.cmb_render_mat.clear()
            self.cmb_render_mat.addItem("使用视口当前选中 (支持点选面)", "")
            try:
                from .render_arnold import list_character_materials
                items = list_character_materials(prefix=self._active_char_prefix())
            except Exception as exc:
                self._append_log(f"[材质列表] 扫描失败: {exc}")
                items = []
            for entry in items:
                self.cmb_render_mat.addItem(entry["label"], entry["shader"])
            if cur:
                idx = self.cmb_render_mat.findData(cur)
                if idx >= 0:
                    self.cmb_render_mat.setCurrentIndex(idx)
        finally:
            self.cmb_render_mat.blockSignals(False)

    def _on_select_material_faces(self):
        shd = str(self.cmb_render_mat.currentData() or "") if hasattr(self, "cmb_render_mat") else ""
        if not shd:
            self._append_log("[材质定位] 请先在『目标材质』下拉框选择一个具体材质。")
            return
        try:
            from .render_arnold import select_material_faces
            cnt = select_material_faces(shd)
            if cnt > 0:
                self._append_log(f"[材质定位] 已选中材质 {shd} 对应的 {cnt} 个面/网格项。")
            else:
                self._append_log(f"[材质定位] 未找到材质 {shd} 绑定的网格面。")
        except Exception as exc:
            self._append_log(f"[材质定位] 失败: {exc}")

    def _on_render_outline_changed(self, *_args):
        if self._updating_ui:
            return
        from .render_arnold import set_render_outline_options
        pref = self._active_char_prefix()
        enabled = bool(self.chk_render_outline.isChecked())
        sil_only = bool(self.chk_outline_silhouette.isChecked())
        width = float(self.dsb_outline_width.value())
        try:
            res = set_render_outline_options(
                enabled=enabled,
                prefix=pref,
                width=width,
                silhouette_only=sil_only,
            )
            self._append_log(
                f"[角色描边] 已{'开启' if res.get('enabled') else '关闭'}"
                f"（线宽:{res.get('width', width):.2f} 仅外轮廓:{'是' if res.get('silhouette_only', sil_only) else '否'} "
                f"更新材质:{res.get('shaders_updated', 0)}）。"
            )
        except Exception as exc:
            self._append_log(f"[角色描边] 更新失败: {exc}")

    def _on_apply_render_style(self, style_override: Optional[str] = None):
        from .render_arnold import apply_render_style_preset
        pref = self._active_char_prefix()
        style_key = style_override or (self.cmb_render_style.currentData() if hasattr(self, "cmb_render_style") else "kk_native")
        arn_key = self.cmb_arnold_preset.currentData() if hasattr(self, "cmb_arnold_preset") else "toon_final"
        rp_path = getattr(self, "_custom_render_profile_path", "") or None
        en_out = bool(self.chk_render_outline.isChecked()) if hasattr(self, "chk_render_outline") else None
        out_w = float(self.dsb_outline_width.value()) if hasattr(self, "dsb_outline_width") else None
        out_sil = bool(self.chk_outline_silhouette.isChecked()) if hasattr(self, "chk_outline_silhouette") else True
        try:
            res = apply_render_style_preset(
                style_key,
                prefix=pref,
                arnold_preset=arn_key,
                render_profile_path=rp_path,
                enable_outline=en_out,
                outline_width=out_w,
                outline_silhouette_only=out_sil,
            )
            self._render_style_mode = res.get("style", style_key)
            cln = res.get("cleaned") or {}
            vram_note = self._format_vram_note(res.get("arnold"))
            self._append_log(
                f"[渲染预设] 已切换至 {res.get('style')}（清理旧灯:{cln.get('deleted_lights', 0)} 旧材质:{cln.get('deleted_shaders', 0)}），"
                f"更新 {res.get('shaders_updated', 0)} 个材质，灯光组: {res.get('rig') or '无'}{vram_note}。"
            )
        except Exception as exc:
            self._append_log(f"[渲染预设] 切换失败: {exc}")

    def _on_cleanup_render_presets(self):
        from .render_arnold import cleanup_render_preset_nodes
        pref = self._active_char_prefix()
        res = cleanup_render_preset_nodes(prefix=pref)
        shared_note = "（已保留其他角色共享灯光）" if res.get("preserved_shared_rig") else ""
        self._append_log(f"[清理预设] 已清理旧灯光:{res['deleted_lights']}、旧着色:{res['deleted_shaders']}、旧Imager:{res['deleted_imagers']}{shared_note}。")

    def _on_bridge_pull_render_profile(self):
        from . import live_bridge
        port = self.spn_bridge_port.value() if hasattr(self, "spn_bridge_port") else 17890
        res = live_bridge.export_render_profile(port=port)
        if res.get("ok") and res.get("filePath"):
            self._custom_render_profile_path = str(res["filePath"])
            self._append_log(f"[LiveBridge] 已从游戏导出实时渲染配置 -> {self._custom_render_profile_path}")
            if hasattr(self, "cmb_render_style"):
                idx = self.cmb_render_style.findData("kk_native")
                if idx >= 0:
                    self.cmb_render_style.setCurrentIndex(idx)
            self._on_apply_render_style("kk_native")
        else:
            self._append_log(f"[LiveBridge] 拉取渲染配置失败: {res.get('error', 'unknown')}")

    def _on_browse_render_profile(self):
        p, _ = QtWidgets.QFileDialog.getOpenFileName(self, "选择 render_profile.json", "", "JSON (*.json)")
        if p:
            self._custom_render_profile_path = p
            self._append_log(f"[渲染预设] 已指定自定义 render_profile.json: {p}")

    def _on_toggle_render_preset(self):
        order = ("vp2", "kk_native", "mihoyo", "sss")
        cur = getattr(self, "_render_style_mode", "vp2")
        nxt = order[(order.index(cur) + 1) % len(order)] if cur in order else "kk_native"
        self._on_apply_render_style(nxt)

    def _on_apply_mihoyo_arnold(self):
        self._on_apply_render_style("mihoyo")

    def _on_apply_arnold_preset(self):
        from .render_arnold import apply_rtx4060_arnold_settings
        preset_key = self.cmb_arnold_preset.currentData() or "toon_final"
        try:
            cfg = apply_rtx4060_arnold_settings(preset=preset_key)
            vram_note = self._format_vram_note(cfg)
            self._append_log(f"[Arnold 预设] 已切换至 {cfg['preset']}: {cfg['device']} ({cfg['resolution'][0]}x{cfg['resolution'][1]}){vram_note}。")
        except Exception as exc:
            self._append_log(f"[Arnold 预设] 应用失败: {exc}")

    def _on_hq_playblast(self):
        from .ui_animator_tools import on_run_clean_playblast
        on_run_clean_playblast(self)

    def _on_apply_toon_profile(self):
        from .render_arnold import set_material_toon_profile
        prof_key = self.cmb_toon_profile.currentData() or "auto"
        sel_shd = str(self.cmb_render_mat.currentData() or "") if hasattr(self, "cmb_render_mat") else ""
        shaders_arg = [sel_shd] if sel_shd else None
        try:
            cnt = set_material_toon_profile(shaders=shaders_arg, profile=prof_key)
            target_desc = sel_shd if sel_shd else "视口选中"
            self._append_log(f"[材质覆写] 已将 {cnt} 个材质 ({target_desc}) 覆写为 {prof_key}。")
            self._refresh_material_combo()
        except Exception as exc:
            self._append_log(f"[材质覆写] 失败: {exc}")

    def _on_perf_slider_changed(self, attr: str, val):
        if self._updating_ui:
            return
        pref = self._face_prefix()
        if attr in ("BlushIntensity", "SweatGloss", "EyeHighlightOpacity"):
            ctrl = self._combo_node(self.cmb_face_ctrl)
            if ctrl and cmds.objExists(ctrl) and cmds.attributeQuery(attr, node=ctrl, exists=True):
                cmds.setAttr(f"{ctrl}.{attr}", val)
        elif attr == "EyelidFollow":
            for cand in (f"{pref}_ADV:AimEye_M", f"{pref}_CTRL_EyeAim"):
                if cmds.objExists(cand) and cmds.attributeQuery(attr, node=cand, exists=True):
                    cmds.setAttr(f"{cand}.{attr}", val)
        elif attr in ("BreathEnable", "BreathRate", "BreathAmp"):
            ov = f"{pref}_Touding_Zongkong" if pref else self._combo_node(self.cmb_overhead_ctrl)
            if ov and cmds.objExists(ov) and cmds.attributeQuery(attr, node=ov, exists=True):
                cmds.setAttr(f"{ov}.{attr}", val)

    def _on_bake_physics_to_fk(self):
        from .physics import bake_physics_to_fk
        ctrl = self._combo_node(self.cmb_phys_ctrl)
        if not ctrl or not cmds.objExists(ctrl):
            return
        st = float(cmds.playbackOptions(q=True, minTime=True))
        et = float(cmds.playbackOptions(q=True, maxTime=True))
        n = bake_physics_to_fk(ctrl, st, et)
        self._sync_phys_ui_from_scene()
        self._append_log(f"[物理烘焙] 已将 {n} 个次级 FK 控制器烘焙至第 {int(st)}-{int(et)} 帧，并自动关闭物理。")

    def _on_snap_fk_ik(self):
        ctrl = (self._combo_node(self.cmb_overhead_ctrl) or self._combo_node(self.cmb_outfit_ctrl)).split("|")[-1]
        pref = ctrl.split("_Touding_")[0].split("_CTRL_")[0] if ctrl else ""
        if not pref:
            return
        adv_ns = f"{pref}_ADV"
        for limb in ("Arm_L", "Arm_R", "Leg_L", "Leg_R"):
            if cmds.objExists(f"{adv_ns}:FKIK{limb}"):
                import maya.mel as mel
                try:
                    cur = float(cmds.getAttr(f"{adv_ns}:FKIK{limb}.FKIKBlend"))
                    proc = "asSwitchIK2FK" if cur >= 5.0 else "asSwitchFK2IK"
                    mel.eval(f'{proc} "{adv_ns}:" {{"FKIK{limb}"}};')
                except Exception:
                    pass
            else:
                from .rig_adv_style import snap_adv_style_fk_ik
                snap_adv_style_fk_ik(pref, limb)
        self._append_log(f"[FK/IK 对齐] 已对 {pref} 执行四肢 FK ↔ IK 无缝对齐。")

    def _on_snap_spine_fk_ik(self):
        pref = self._active_overhead_prefix()
        if not pref:
            return
        from .rig_adv_style import snap_adv_style_fk_ik
        ok = snap_adv_style_fk_ik(pref, "Spine_M")
        self._append_log(f"[脊柱 FK/IK 对齐] {pref}: {'成功' if ok else '未找到脊柱 IK/FK 切换器'}")

    def _on_snap_intimate_trigger(self):
        from .ctrl_intimate import snap_intimate_trigger_to_target
        ictrl = self._combo_node(self.cmb_intimate_ctrl)
        sel = cmds.ls(sl=True, type="transform", long=True) or []
        if not ictrl or not sel:
            QtWidgets.QMessageBox.information(self, "提示", "请先在场景中选中目标物体（如另一角色的手控或道具）。")
            return
        ok = snap_intimate_trigger_to_target(ictrl, sel[0])
        self._append_log(f"[双人交互] 私处触发器吸附{'成功' if ok else '失败'} -> {sel[0]}")

    def _on_snap_anus_trigger(self):
        from .ctrl_intimate import snap_anus_trigger_to_target
        ictrl = self._combo_node(self.cmb_intimate_ctrl)
        sel = cmds.ls(sl=True, type="transform", long=True) or []
        if not ictrl or not sel:
            QtWidgets.QMessageBox.information(self, "提示", "请先在场景中选中目标物体（如另一角色的手控或道具）。")
            return
        ok = snap_anus_trigger_to_target(ictrl, sel[0])
        self._sync_intimate_ui_from_scene()
        self._append_log(f"[双人交互] 后庭触发器吸附{'成功' if ok else '失败'} -> {sel[0]}")

    def _on_snap_external_target(self):
        sel = cmds.ls(sl=True, type="transform", long=True) or []
        if len(sel) < 2:
            QtWidgets.QMessageBox.information(self, "提示", "请先依次选中：[1. IK/视线控制器] [2. 外部目标]。")
            return
        ctrl_n, target_n = sel[0], sel[1]
        par = (cmds.listRelatives(ctrl_n, parent=True, fullPath=True) or [None])[0]
        dst = par if (par and "ExternalTarget" in par) else ctrl_n
        cmds.parentConstraint(target_n, dst, maintainOffset=True)
        if cmds.attributeQuery("Space", node=ctrl_n, exists=True):
            enums = _parse_enum_names(ctrl_n, "Space")
            if "External" in enums:
                cmds.setAttr(f"{ctrl_n}.Space", enums.index("External"))
        self._append_log(f"[外部吸附] 已将 {ctrl_n} 吸附至 {target_n}。")

    def _on_publish_asset(self):
        from .ctrl_master import publish_character_asset
        ctrl = (self._combo_node(self.cmb_overhead_ctrl) or self._combo_node(self.cmb_outfit_ctrl)).split("|")[-1]
        pref = ctrl.split("_Touding_")[0].split("_CTRL_")[0] if ctrl else "KK_Char"
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "发布标准动画资产 (.ma)", f"{pref}_rig.ma", "Maya ASCII (*.ma)")
        if path:
            out = publish_character_asset(pref, path)
            self._append_log(f"[资产发布] 已导出干净绑定资产: {out}")

    # =========================================================================
    # Tab 6: Prop & Accessory Equip / Attach Bay
    # =========================================================================
    def _build_prop_bay_tab(self):
        tab = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(tab)

        top_row = QtWidgets.QHBoxLayout()
        top_row.addWidget(QtWidgets.QLabel("道具与饰品装卸台（支持装上/卸下、子件变体切换、无缝挂载到角色）"))
        btn_ref = QtWidgets.QPushButton("刷新列表")
        btn_ref.setToolTip("重新扫描场景中的 Studio 道具与角色饰品")
        btn_ref.clicked.connect(self._refresh_prop_bay)
        top_row.addStretch(1)
        top_row.addWidget(btn_ref)
        lay.addLayout(top_row)

        prop_box = QtWidgets.QGroupBox("场景独立道具 (*_Prop_Master_CTRL)")
        pv = QtWidgets.QVBoxLayout(prop_box)
        self.prop_bay_scroll = QtWidgets.QScrollArea()
        self.prop_bay_scroll.setWidgetResizable(True)
        self.prop_bay_container = QtWidgets.QWidget()
        self.prop_bay_lay = QtWidgets.QVBoxLayout(self.prop_bay_container)
        self.prop_bay_lay.setContentsMargins(4, 4, 4, 4)
        self.prop_bay_scroll.setWidget(self.prop_bay_container)
        pv.addWidget(self.prop_bay_scroll)
        lay.addWidget(prop_box, 1)

        acc_box = QtWidgets.QGroupBox("角色饰品与挂件 (Shipin_* / *_Acc_*_CTRL)")
        av = QtWidgets.QVBoxLayout(acc_box)
        self.acc_bay_scroll = QtWidgets.QScrollArea()
        self.acc_bay_scroll.setWidgetResizable(True)
        self.acc_bay_container = QtWidgets.QWidget()
        self.acc_bay_lay = QtWidgets.QVBoxLayout(self.acc_bay_container)
        self.acc_bay_lay.setContentsMargins(4, 4, 4, 4)
        self.acc_bay_scroll.setWidget(self.acc_bay_container)
        av.addWidget(self.acc_bay_scroll)
        lay.addWidget(acc_box, 1)

        self.tabs.addTab(tab, "6. 道具装卸台")

    @staticmethod
    def _clear_layout(layout: QtWidgets.QLayout):
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()
            elif item.layout():
                KKMayaPipelineDialog._clear_layout(item.layout())

    def _collect_attach_targets(self, preferred_bone: str = "") -> List[tuple]:
        targets: List[tuple] = [("世界 (卸下/Detach)", "__WORLD__")]
        seen_nodes = set()
        if preferred_bone:
            for hit in cmds.ls(f"*{preferred_bone}", type="joint", long=True, recursive=True) or []:
                if hit not in seen_nodes:
                    seen_nodes.add(hit)
                    targets.append((f"原挂点: {preferred_bone}", hit))
        for label, names in (
            ("左手 (Hand_L)", ("cf_j_hand_L", "cm_j_hand_L")),
            ("右手 (Hand_R)", ("cf_j_hand_R", "cm_j_hand_R")),
            ("头部 (Head)", ("cf_j_head", "cm_j_head")),
            ("胯部 (Hips)", ("cf_j_hips", "cm_j_hips")),
        ):
            for jn in names:
                for hit in cmds.ls(jn, type="joint", long=True, recursive=True) or []:
                    if hit not in seen_nodes:
                        seen_nodes.add(hit)
                        short_root = hit.split("|")[1] if "|" in hit[1:] else hit.split("|")[-1]
                        targets.append((f"{short_root} -> {label}", hit))
        targets.append(("当前选中物体 (Selected)", "__SELECTED__"))
        return targets

    def _attach_prop_to_target(self, prop_ctrl: str, target_spec: str):
        if not prop_ctrl or not cmds.objExists(prop_ctrl):
            return
        par = (cmds.listRelatives(prop_ctrl, parent=True, fullPath=True) or [None])[0]
        drive_node = par if (par and par.endswith("_OFF")) else prop_ctrl
        cmds.undoInfo(openChunk=True, chunkName="KK_PropAttach")
        try:
            old_ws = cmds.xform(drive_node, q=True, ws=True, matrix=True)
            for c in cmds.listConnections(drive_node, s=True, d=False, type="parentConstraint") or []:
                if "KK_PropAttachPC" in c:
                    try:
                        cmds.delete(c)
                    except Exception:
                        pass
            if target_spec == "__WORLD__":
                cmds.xform(drive_node, ws=True, matrix=old_ws)
                self._append_log(f"[道具装卸] 已将 {prop_ctrl} 卸下回世界空间（保持当前位置）。")
                return
            target_node = target_spec
            if target_spec == "__SELECTED__":
                sel = [n for n in (cmds.ls(sl=True, type="transform", long=True) or []) if n != prop_ctrl and n != drive_node]
                if not sel:
                    self._append_log("[道具装卸] 请先在视口选中要挂载的目标物体。")
                    return
                target_node = sel[0]
            if not cmds.objExists(target_node):
                self._append_log(f"[道具装卸] 找不到目标节点: {target_node}")
                return
            pc_name = f"KK_PropAttachPC_{prop_ctrl.split('|')[-1].replace(':', '_')}"
            pc = cmds.parentConstraint(target_node, drive_node, name=pc_name, maintainOffset=True)[0]
            cmds.setAttr(f"{pc}.interpType", 2)
            self._append_log(f"[道具装卸] 已将 {prop_ctrl} 挂载到 {target_node}（保持位置）。")
        finally:
            cmds.undoInfo(closeChunk=True)

    def _refresh_prop_bay(self):
        if not hasattr(self, "prop_bay_lay") or not hasattr(self, "acc_bay_lay"):
            return
        self._clear_layout(self.prop_bay_lay)
        self._clear_layout(self.acc_bay_lay)

        # 1. Studio Props (*_Prop_Master_CTRL)
        prop_ctrls = sorted(cmds.ls("*_Prop_Master_CTRL", type="transform", long=True, recursive=True) or [])
        if not prop_ctrls:
            self.prop_bay_lay.addWidget(QtWidgets.QLabel("（当前场景暂无导入的 Studio 道具，可在第 1 页通过 Live Bridge 拉取）"))
        for pc in prop_ctrls:
            short = pc.split("|")[-1]
            disp = short
            pref_bone = ""
            if cmds.attributeQuery("kkDisplayName", node=pc, exists=True):
                try:
                    dv = cmds.getAttr(f"{pc}.kkDisplayName")
                    if dv:
                        disp = str(dv)
                except Exception:
                    pass
            if cmds.attributeQuery("kkParentBone", node=pc, exists=True):
                try:
                    pref_bone = str(cmds.getAttr(f"{pc}.kkParentBone") or "")
                except Exception:
                    pass
            card = QtWidgets.QGroupBox(f"{disp}  [{short}]")
            cv = QtWidgets.QVBoxLayout(card)
            r1 = QtWidgets.QHBoxLayout()
            chk_eq = QtWidgets.QCheckBox("装上/显隐 (Equipped)")
            chk_eq.setToolTip("勾选显示/装上道具，取消勾选隐藏/卸下道具")
            if cmds.attributeQuery("Equipped", node=pc, exists=True):
                chk_eq.setChecked(bool(cmds.getAttr(f"{pc}.Equipped")))
                chk_eq.toggled.connect(lambda v, n=pc: cmds.setAttr(f"{n}.Equipped", bool(v)) if cmds.objExists(n) else None)
            else:
                chk_eq.setChecked(bool(cmds.getAttr(f"{pc}.visibility")))
                chk_eq.toggled.connect(lambda v, n=pc: cmds.setAttr(f"{n}.visibility", bool(v)) if cmds.objExists(n) else None)
            cmb_t = QtWidgets.QComboBox()
            cmb_t.setToolTip("选择挂载目标（世界/角色左右手/头部/胯部/原挂点/当前选中）")
            for t_lbl, t_val in self._collect_attach_targets(pref_bone):
                cmb_t.addItem(t_lbl, t_val)
            btn_att = QtWidgets.QPushButton("挂载")
            btn_att.setToolTip("保持当前世界位置并挂载到所选目标")
            btn_att.clicked.connect(lambda _=False, n=pc, c=cmb_t: self._attach_prop_to_target(n, str(c.currentData())))
            btn_det = QtWidgets.QPushButton("卸下")
            btn_det.setToolTip("解除挂载并留在当前世界位置")
            btn_det.clicked.connect(lambda _=False, n=pc: self._attach_prop_to_target(n, "__WORLD__"))
            btn_sel = QtWidgets.QPushButton("选中")
            btn_sel.setToolTip("选中该道具主控制器")
            btn_sel.clicked.connect(lambda _=False, n=pc: self._select_ctrl(n))
            btn_key = QtWidgets.QPushButton("K帧")
            btn_key.setToolTip("为道具显隐与变体开关打关键帧")
            btn_key.clicked.connect(lambda _=False, n=pc: self._key_prop_ctrl(n))
            for w in (chk_eq, cmb_t, btn_att, btn_det, btn_sel, btn_key):
                r1.addWidget(w, 1 if w is cmb_t else 0)
            cv.addLayout(r1)

            part_attrs = [a for a in (cmds.listAttr(pc, userDefined=True) or []) if a.startswith("Part_") and a.endswith("_Vis")]
            if part_attrs:
                rp = QtWidgets.QHBoxLayout()
                rp.addWidget(QtWidgets.QLabel("子件:"))
                for pa in part_attrs:
                    nn = cmds.attributeQuery(pa, node=pc, niceName=True) or pa
                    cp = QtWidgets.QCheckBox(nn)
                    cp.setToolTip(f"单独显隐道具子件/变体: {nn}")
                    cp.setChecked(bool(cmds.getAttr(f"{pc}.{pa}")))
                    cp.toggled.connect(lambda v, n=pc, a=pa: cmds.setAttr(f"{n}.{a}", bool(v)) if cmds.objExists(n) else None)
                    rp.addWidget(cp)
                rp.addStretch(1)
                cv.addLayout(rp)
            self.prop_bay_lay.addWidget(card)
        self.prop_bay_lay.addStretch(1)

        # 2. Character Accessories (*_Acc_*_CTRL + Shipin_*)
        sem_labels = {
            "hair_in_acc": "饰品槽头发",
            "hair_ornament": "发饰/头饰",
            "glasses_face": "眼/面饰",
            "ear_horn_head": "耳/角/环",
            "hand_prop": "手持道具",
            "tail_wing_back": "尾/翼/披风",
            "accessory": "饰品",
        }
        acc_ctrls = sorted(cmds.ls("*_Acc_*_CTRL", type="transform", long=True, recursive=True) or [])
        outfit_ctrls = sorted(cmds.ls("*_CTRL_Outfit", type="transform", long=True, recursive=True) or [])
        shipin_rows = 0
        for oc in outfit_ctrls:
            o_short = oc.split("|")[-1]
            o_pref = o_short[:-len("_CTRL_Outfit")] if o_short.endswith("_CTRL_Outfit") else o_short
            for ua in cmds.listAttr(oc, userDefined=True) or []:
                if not ua.startswith("Shipin_"):
                    continue
                shipin_rows += 1
                idx_tag = ua[7:]
                nn = cmds.attributeQuery(ua, node=oc, niceName=True) or ua
                sem_tag = ""
                for a_grp in cmds.ls(f"{o_pref}_s*_Acc{idx_tag}_*", type="transform", long=True, recursive=True) or []:
                    if cmds.attributeQuery("kkSemanticType", node=a_grp, exists=True):
                        try:
                            st = str(cmds.getAttr(f"{a_grp}.kkSemanticType") or "")
                            sem_tag = sem_labels.get(st, st)
                            break
                        except Exception:
                            pass
                badge = f" [{sem_tag}]" if sem_tag else ""
                row = QtWidgets.QHBoxLayout()
                chk = QtWidgets.QCheckBox(f"{o_pref} / {nn}{badge}")
                chk.setToolTip(f"装上/卸下饰品 {nn}{badge} ({o_short}.{ua})")
                chk.setChecked(bool(cmds.getAttr(f"{oc}.{ua}")))
                chk.toggled.connect(lambda v, c=oc, a=ua: cmds.setAttr(f"{c}.{a}", bool(v)) if cmds.objExists(c) else None)
                row.addWidget(chk, 1)
                match_ctrl = next((ac for ac in acc_ctrls if f"{o_pref}_Acc_" in ac.split("|")[-1] and f"_{idx_tag}_" in ac.split("|")[-1]), "")
                if match_ctrl and cmds.attributeQuery("Space", node=match_ctrl, exists=True):
                    cmb_sp = QtWidgets.QComboBox()
                    cmb_sp.setToolTip("切换该饰品抓手跟随空间")
                    cmb_sp.addItems(_parse_enum_names(match_ctrl, "Space"))
                    cmb_sp.setCurrentIndex(int(cmds.getAttr(f"{match_ctrl}.Space")))
                    cmb_sp.currentIndexChanged.connect(lambda i, n=match_ctrl: cmds.setAttr(f"{n}.Space", i) if cmds.objExists(n) and i >= 0 else None)
                    row.addWidget(cmb_sp)
                btn_as = QtWidgets.QPushButton("选中")
                btn_as.setToolTip("选中该饰品控制器（若无抓手则选中服装总控）")
                btn_as.clicked.connect(lambda _=False, n=(match_ctrl or oc): self._select_ctrl(n))
                row.addWidget(btn_as)
                self.acc_bay_lay.addLayout(row)
        if shipin_rows == 0:
            self.acc_bay_lay.addWidget(QtWidgets.QLabel("（当前场景暂无角色饰品控制器）"))
        self.acc_bay_lay.addStretch(1)

    def _key_prop_ctrl(self, prop_ctrl: str):
        if not prop_ctrl or not cmds.objExists(prop_ctrl):
            return
        for a in ["Equipped", "visibility"] + [u for u in (cmds.listAttr(prop_ctrl, userDefined=True) or []) if u.startswith("Part_") and u.endswith("_Vis")]:
            if cmds.attributeQuery(a, node=prop_ctrl, exists=True):
                try:
                    cmds.setKeyframe(prop_ctrl, attribute=a)
                except Exception:
                    pass

    # =========================================================================
    # Tab 7: Cross-Character Pose & Hand Gesture Library
    # =========================================================================
    def _build_pose_library_tab(self):
        from .pose_library import get_user_library_dir
        tab = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(tab)

        r_char = QtWidgets.QHBoxLayout()
        r_char.addWidget(QtWidgets.QLabel("目标角色:"))
        self.cmb_pose_char = QtWidgets.QComboBox()
        self.cmb_pose_char.setToolTip("选择要套用或导出姿势的 Maya 角色前缀（支持 Reference 命名空间）")
        btn_ref = QtWidgets.QPushButton("刷新")
        btn_ref.setToolTip("刷新角色与姿势/手势库列表")
        btn_ref.clicked.connect(self._refresh_pose_library)
        r_char.addWidget(self.cmb_pose_char, 1)
        r_char.addWidget(btn_ref)
        lay.addLayout(r_char)

        self.lbl_pose_status = QtWidgets.QLabel("状态: 就绪")
        self.lbl_pose_status.setToolTip("显示 Tab 7 姿势/动作/高跟校正最近一次执行结果或详细报错信息")
        lay.addWidget(self.lbl_pose_status)

        r_flt = QtWidgets.QHBoxLayout()
        self.cmb_pose_src = QtWidgets.QComboBox()
        self.cmb_pose_src.addItem("全部来源", "all")
        self.cmb_pose_src.addItem("内置预设", "builtin")
        self.cmb_pose_src.addItem("外部扩展库", "user")
        self.cmb_pose_src.currentIndexChanged.connect(self._refresh_pose_library)
        self.cmb_pose_kind = QtWidgets.QComboBox()
        self.cmb_pose_kind.addItem("全部类型", "all")
        self.cmb_pose_kind.addItem("手势预设", "hand")
        self.cmb_pose_kind.addItem("全身 Pose", "pose")
        self.cmb_pose_kind.addItem("动作片段 (Anim)", "anim")
        self.cmb_pose_kind.currentIndexChanged.connect(self._refresh_pose_library)
        self.edt_pose_search = QtWidgets.QLineEdit()
        self.edt_pose_search.setPlaceholderText("搜索名称或分类...")
        self.edt_pose_search.textChanged.connect(self._refresh_pose_library)
        r_flt.addWidget(self.cmb_pose_src)
        r_flt.addWidget(self.cmb_pose_kind)
        r_flt.addWidget(self.edt_pose_search, 1)
        lay.addLayout(r_flt)

        r_dir = QtWidgets.QHBoxLayout()
        r_dir.addWidget(QtWidgets.QLabel("扩展库:"))
        self.edt_pose_user_dir = QtWidgets.QLineEdit(get_user_library_dir())
        self.edt_pose_user_dir.setToolTip("外部姿势/手势库目录（默认 Export_Maya\\_PoseLibrary）")
        btn_pdir = QtWidgets.QPushButton("浏览...")
        btn_pdir.setToolTip("选择外部姿势库目录")
        btn_pdir.clicked.connect(self._on_browse_pose_dir)
        self.btn_del_pose_entry = QtWidgets.QPushButton("🗑")
        self.btn_del_pose_entry.setFixedWidth(28)
        self.btn_del_pose_entry.setEnabled(False)
        self.btn_del_pose_entry.setToolTip("删除当前选中的外部扩展库姿势/动画/手势条目（内置预设受保护不可删除）")
        self.btn_del_pose_entry.clicked.connect(self._on_delete_selected_pose)
        r_dir.addWidget(self.edt_pose_user_dir, 1)
        r_dir.addWidget(btn_pdir)
        r_dir.addWidget(self.btn_del_pose_entry)
        lay.addLayout(r_dir)

        self.lst_poses = QtWidgets.QListWidget()
        self.lst_poses.setToolTip("双击或选中后点击下方『套用选中姿势/手势』")
        self.lst_poses.itemDoubleClicked.connect(lambda _: self._on_apply_selected_pose())
        self.lst_poses.currentRowChanged.connect(self._update_pose_delete_btn_state)
        lay.addWidget(self.lst_poses, 1)

        opt_box = QtWidgets.QGroupBox("套用选项")
        og = QtWidgets.QGridLayout(opt_box)
        og.addWidget(QtWidgets.QLabel("作用范围:"), 0, 0)
        self.cmb_pose_scope = QtWidgets.QComboBox()
        for slbl, sval in (("自动 (手势仅手/Pose全身)", "auto"), ("全身", "full"), ("仅上半身", "upper"), ("仅下半身", "lower"), ("仅左手", "hand_l"), ("仅右手", "hand_r"), ("双手", "hands")):
            self.cmb_pose_scope.addItem(slbl, sval)
        og.addWidget(self.cmb_pose_scope, 0, 1)

        og.addWidget(QtWidgets.QLabel("混合权重:"), 1, 0)
        self.sld_pose_weight = QtWidgets.QSlider(QtCore.Qt.Horizontal)
        self.sld_pose_weight.setRange(0, 100)
        self.sld_pose_weight.setValue(100)
        og.addWidget(self.sld_pose_weight, 1, 1)

        chk_row = QtWidgets.QHBoxLayout()
        self.chk_pose_mirror = QtWidgets.QCheckBox("左右镜像")
        self.chk_pose_expr = QtWidgets.QCheckBox("连带表情")
        self.chk_pose_key = QtWidgets.QCheckBox("自动打关键帧")
        self.chk_pose_override_layer = QtWidgets.QCheckBox("写入独立 Override 层")
        self.chk_pose_override_layer.setChecked(True)
        self.chk_pose_override_layer.setToolTip("从当前时间轴游标接续写入独立 Override 动画层，不破坏已有基础动画")
        for w in (self.chk_pose_mirror, self.chk_pose_expr, self.chk_pose_key, self.chk_pose_override_layer):
            chk_row.addWidget(w)
        og.addLayout(chk_row, 2, 0, 1, 2)
        lay.addWidget(opt_box)

        b_row = QtWidgets.QHBoxLayout()
        btn_app = QtWidgets.QPushButton("套用选中姿势/手势")
        btn_app.setMinimumHeight(34)
        btn_app.clicked.connect(self._on_apply_selected_pose)
        btn_rst = QtWidgets.QPushButton("恢复 T-Pose")
        btn_rst.setMinimumHeight(34)
        btn_rst.clicked.connect(self._on_reset_pose_tpose)
        btn_cap = QtWidgets.QPushButton("导出当前 Maya 姿势到库...")
        btn_cap.setMinimumHeight(34)
        btn_cap.clicked.connect(self._on_capture_maya_pose)
        for w in (btn_app, btn_rst, btn_cap):
            b_row.addWidget(w)
        lay.addLayout(b_row)

        lb_row = QtWidgets.QHBoxLayout()
        btn_lb_h = QtWidgets.QPushButton("从游戏拉取全套手势 (Live Bridge)")
        btn_lb_h.clicked.connect(self._on_bridge_export_hands)
        btn_lb_p = QtWidgets.QPushButton("从游戏拉取当前姿势 (Live Bridge)")
        btn_lb_p.clicked.connect(self._on_bridge_export_current_pose)
        lb_row.addWidget(btn_lb_h)
        lb_row.addWidget(btn_lb_p)
        lay.addLayout(lb_row)

        lb_row2 = QtWidgets.QHBoxLayout()
        btn_lb_a = QtWidgets.QPushButton("拉取当前动作片段")
        btn_lb_a.setToolTip("从运行中的恋活游戏按 30fps 烘焙导出当前动作循环片段（含控制参数快照）")
        btn_lb_a.clicked.connect(self._on_bridge_export_anime)
        btn_lb_c = QtWidgets.QPushButton("同步游戏机位摄影机 (Camera)")
        btn_lb_c.setToolTip("同步恋活当前机位、FOV 焦距与景深到 Maya 摄影机 KK_StudioCamera")
        btn_lb_c.clicked.connect(self._on_bridge_sync_camera)
        btn_lb_l = QtWidgets.QPushButton("同步工作室舞台布局 (Layout)")
        btn_lb_l.setToolTip("同步恋活工作室中所有匹配角色的世界坐标/朝向与摄影机")
        btn_lb_l.clicked.connect(self._on_bridge_sync_layout)
        for w in (btn_lb_a, btn_lb_c, btn_lb_l):
            lb_row2.addWidget(w)
        lay.addLayout(lb_row2)

        anim_box = QtWidgets.QGroupBox("游戏动作浏览与时间轴 K 帧参数 (中文显示)")
        av = QtWidgets.QVBoxLayout(anim_box)
        ar1 = QtWidgets.QHBoxLayout()
        self.cmb_anime_group = QtWidgets.QComboBox()
        self.cmb_anime_group.setSizeAdjustPolicy(QtWidgets.QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.cmb_anime_group.setMinimumContentsLength(10)
        self.cmb_anime_group.setToolTip("按游戏动作分组筛选（自动显示中文名）")
        self.cmb_anime_group.currentIndexChanged.connect(self._filter_anime_items)
        self.cmb_anime_item = QtWidgets.QComboBox()
        self.cmb_anime_item.setSizeAdjustPolicy(QtWidgets.QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.cmb_anime_item.setMinimumContentsLength(14)
        self.cmb_anime_item.setToolTip("选择要从游戏烘焙导出的动作片段")
        btn_load_animes = QtWidgets.QPushButton("读取动作列表")
        btn_load_animes.setToolTip("从运行中的恋活工作室读取全部 38+ 组预设动画目录")
        btn_load_animes.clicked.connect(self._on_bridge_load_animes)
        ar1.addWidget(self.cmb_anime_group, 1)
        ar1.addWidget(self.cmb_anime_item, 2)
        ar1.addWidget(btn_load_animes)
        av.addLayout(ar1)

        ar2 = QtWidgets.QHBoxLayout()
        ar2.addWidget(QtWidgets.QLabel("速度:"))
        self.dsb_anim_speed = QtWidgets.QDoubleSpinBox()
        self.dsb_anim_speed.setRange(0.1, 3.0)
        self.dsb_anim_speed.setSingleStep(0.1)
        self.dsb_anim_speed.setValue(1.0)
        self.dsb_anim_speed.setToolTip("套用动作时的播放速度倍率（对应游戏 animeSpeed）")
        ar2.addWidget(self.dsb_anim_speed)
        ar2.addWidget(QtWidgets.QLabel("循环:"))
        self.spn_anim_loops = QtWidgets.QSpinBox()
        self.spn_anim_loops.setRange(1, 20)
        self.spn_anim_loops.setValue(1)
        self.spn_anim_loops.setToolTip("套用动作时的重复循环次数（对应游戏 isAnimeForceLoop）")
        ar2.addWidget(self.spn_anim_loops)
        ar2.addWidget(QtWidgets.QLabel("相位:"))
        self.dsb_anim_start = QtWidgets.QDoubleSpinBox()
        self.dsb_anim_start.setRange(0.0, 0.95)
        self.dsb_anim_start.setSingleStep(0.05)
        self.dsb_anim_start.setValue(0.0)
        self.dsb_anim_start.setToolTip("导出动作片段起始归一化相位 (animeNormalizedTime)")
        self.dsb_anim_end = QtWidgets.QDoubleSpinBox()
        self.dsb_anim_end.setRange(0.05, 1.0)
        self.dsb_anim_end.setSingleStep(0.05)
        self.dsb_anim_end.setValue(1.0)
        self.dsb_anim_end.setToolTip("导出动作片段结束归一化相位 (animeNormalizedTime)")
        ar2.addWidget(self.dsb_anim_start)
        ar2.addWidget(self.dsb_anim_end)
        self.chk_anim_cycle = QtWidgets.QCheckBox("曲线循环")
        self.chk_anim_cycle.setToolTip("K 帧后在曲线后方启用 postInfinity=cycle 无限循环")
        ar2.addWidget(self.chk_anim_cycle)
        av.addLayout(ar2)

        ar2b = QtWidgets.QHBoxLayout()
        ar2b.addWidget(QtWidgets.QLabel("淡入帧:"))
        self.dsb_anim_fade_in = QtWidgets.QDoubleSpinBox()
        self.dsb_anim_fade_in.setRange(0.0, 120.0)
        self.dsb_anim_fade_in.setSingleStep(1.0)
        self.dsb_anim_fade_in.setValue(0.0)
        self.dsb_anim_fade_in.setToolTip("Override 动画层权重淡入帧数 (0=无淡入)")
        ar2b.addWidget(self.dsb_anim_fade_in)
        ar2b.addWidget(QtWidgets.QLabel("淡出帧:"))
        self.dsb_anim_fade_out = QtWidgets.QDoubleSpinBox()
        self.dsb_anim_fade_out.setRange(0.0, 120.0)
        self.dsb_anim_fade_out.setSingleStep(1.0)
        self.dsb_anim_fade_out.setValue(0.0)
        self.dsb_anim_fade_out.setToolTip("Override 动画层权重淡出帧数 (0=无淡出)")
        ar2b.addWidget(self.dsb_anim_fade_out)
        ar2b.addWidget(QtWidgets.QLabel("抽稀容差:"))
        self.dsb_anim_thin = QtWidgets.QDoubleSpinBox()
        self.dsb_anim_thin.setRange(0.0, 2.0)
        self.dsb_anim_thin.setSingleStep(0.02)
        self.dsb_anim_thin.setValue(0.0)
        self.dsb_anim_thin.setToolTip("可选额外抽稀容差（0=使用默认位移<0.05cm/旋转<0.25°保真阈值）")
        ar2b.addWidget(self.dsb_anim_thin)
        av.addLayout(ar2b)

        ar2c = QtWidgets.QHBoxLayout()
        self.chk_anim_simplify = QtWidgets.QCheckBox("精简关键帧（去逐帧红海）")
        self.chk_anim_simplify.setChecked(True)
        self.chk_anim_simplify.setToolTip("默认开启：按当前场景帧率对齐整数帧并先欧拉滤波，再按位移<0.05cm、旋转<0.25°保真抽稀并平滑切线；取消勾选可回退逐帧原始烘焙")
        ar2c.addWidget(self.chk_anim_simplify)
        self.chk_anim_euler_filter = QtWidgets.QCheckBox("欧拉滤波")
        self.chk_anim_euler_filter.setChecked(True)
        self.chk_anim_euler_filter.setToolTip("对写入的旋转曲线自动执行 Euler Filter 防止万向节翻转")
        ar2c.addWidget(self.chk_anim_euler_filter)
        ar2c.addStretch(1)
        av.addLayout(ar2c)

        ar3 = QtWidgets.QHBoxLayout()
        btn_exp_sel_anim = QtWidgets.QPushButton("导出选中动作入库")
        btn_exp_sel_anim.setToolTip("将上方选中的游戏动作按 30fps 与起止相位烘焙为中文命名的本地动作 JSON")
        btn_exp_sel_anim.clicked.connect(lambda: self._on_bridge_export_anime(use_selected=True))
        btn_apply_tl = QtWidgets.QPushButton("在选中时间轴 K 入动作")
        btn_apply_tl.setToolTip("将列表当前选中的动作片段从时间轴游标（或高亮拖选范围）起点直接逐帧 K 帧")
        btn_apply_tl.clicked.connect(self._on_apply_selected_pose)
        ar3.addWidget(btn_exp_sel_anim)
        ar3.addWidget(btn_apply_tl)
        av.addLayout(ar3)
        lay.addWidget(anim_box)

        btn_local_json = QtWidgets.QPushButton("手动导入本地 JSON 配置 (姿势/动作/机位/布局/渲染)...")
        btn_local_json.setToolTip("离线手选游戏单独导出的 JSON 配置文件并自动识别应用")
        btn_local_json.clicked.connect(self._on_browse_import_local_json)
        lay.addWidget(btn_local_json)

        self.tabs.addTab(tab, "7. 姿势与手势库")
        self._refresh_pose_library()

    def _report_tab7_error(self, title: str, message: str, exc: Optional[Exception] = None):
        full_msg = f"{message}: {exc}" if exc is not None else str(message)
        if hasattr(self, "_append_log"):
            self._append_log(f"[{title}] 错误: {full_msg}")
        if hasattr(self, "lbl_pose_status"):
            self.lbl_pose_status.setText(f"错误: {full_msg[:120]}")
        try:
            cmds.warning(f"[KK_Maya][{title}] {full_msg}")
        except Exception:
            pass
        try:
            if not cmds.about(batch=True):
                QtWidgets.QMessageBox.warning(self, title, full_msg)
        except Exception:
            pass

    def _refresh_pose_char_combo(self):
        if not hasattr(self, "cmb_pose_char"):
            return
        cur = self.cmb_pose_char.currentData()
        self.cmb_pose_char.clear()
        for item in list_scene_character_prefixes():
            self.cmb_pose_char.addItem(item["label"], item["prefix"])
        if cur:
            idx = self.cmb_pose_char.findData(cur)
            if idx >= 0:
                self.cmb_pose_char.setCurrentIndex(idx)

    def _on_browse_pose_dir(self):
        from .pose_library import set_user_library_dir
        d = QtWidgets.QFileDialog.getExistingDirectory(self, "选择外部姿势库目录", self.edt_pose_user_dir.text().strip())
        if d:
            self.edt_pose_user_dir.setText(d)
            set_user_library_dir(d)
            self._refresh_pose_library()

    def _refresh_pose_library(self):
        if not hasattr(self, "lst_poses"):
            return
        from .pose_library import get_display_name, list_library_entries
        self._refresh_pose_char_combo()
        src = self.cmb_pose_src.currentData() or "all"
        knd = self.cmb_pose_kind.currentData() or "all"
        q = (self.edt_pose_search.text() or "").strip().lower()
        udir = self.edt_pose_user_dir.text().strip() if hasattr(self, "edt_pose_user_dir") else None
        entries, warns = list_library_entries(kind=knd, source=src, user_dir=udir)
        self.lst_poses.clear()
        self._pose_entries = []
        for e in entries:
            disp = get_display_name(e["name"], e["kind"])
            label = f"[{'内置' if e['source'] == 'builtin' else '扩展'}][{e['category']}] {disp}"
            if q and q not in label.lower() and q not in str(e["name"]).lower():
                continue
            self._pose_entries.append(e)
            self.lst_poses.addItem(label)
        if warns:
            self._append_log(f"[姿势库] 跳过 {len(warns)} 个无效 JSON。")
        self._update_pose_delete_btn_state()

    def _update_pose_delete_btn_state(self, *_args):
        if not hasattr(self, "btn_del_pose_entry"):
            return
        row = self.lst_poses.currentRow() if hasattr(self, "lst_poses") else -1
        is_user = 0 <= row < len(self._pose_entries) and self._pose_entries[row].get("source") == "user"
        self.btn_del_pose_entry.setEnabled(bool(is_user))

    def _on_delete_selected_pose(self):
        from .pose_library import delete_user_library_entry, get_display_name
        row = self.lst_poses.currentRow() if hasattr(self, "lst_poses") else -1
        if row < 0 or row >= len(self._pose_entries):
            return
        entry = self._pose_entries[row]
        if entry.get("source") != "user":
            QtWidgets.QMessageBox.information(self, "提示", "内置预设受保护，仅支持删除外部扩展库条目。")
            return
        disp = get_display_name(entry.get("name", ""), entry.get("kind", "pose"))
        reply = QtWidgets.QMessageBox.question(
            self,
            "确认删除",
            f"确定删除外部扩展库中的 [{entry.get('category', '')}] {disp} 吗？\n文件: {entry.get('file', '')}",
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
            QtWidgets.QMessageBox.No,
        )
        if reply != QtWidgets.QMessageBox.Yes:
            return
        udir = self.edt_pose_user_dir.text().strip() if hasattr(self, "edt_pose_user_dir") else None
        try:
            res = delete_user_library_entry(entry, user_dir=udir)
            msg = f"已删除扩展条目: {disp} ({'移出合集项，剩余 ' + str(res['remaining']) if res.get('mode') == 'preset_item' else '已删文件'})"
            self._append_log(f"[姿势库] {msg}")
            if hasattr(self, "lbl_pose_status"):
                self.lbl_pose_status.setText(f"状态: {msg}")
            self._refresh_pose_library()
        except Exception as exc:
            self._report_tab7_error("删除扩展条目", str(exc))

    def _on_apply_selected_pose(self):
        from .pose_library import apply_animation_clip, apply_pose_entry
        pref = self.cmb_pose_char.currentData()
        row = self.lst_poses.currentRow()
        if not pref or row < 0 or row >= len(self._pose_entries):
            self._report_tab7_error("姿势库", "请先选择目标角色与姿势/手势条目。")
            return
        entry = self._pose_entries[row]
        stats: dict = {}
        use_ov = bool(self.chk_pose_override_layer.isChecked()) if hasattr(self, "chk_pose_override_layer") else True
        fi = float(self.dsb_anim_fade_in.value()) if hasattr(self, "dsb_anim_fade_in") else 0.0
        fo = float(self.dsb_anim_fade_out.value()) if hasattr(self, "dsb_anim_fade_out") else 0.0
        thin = float(self.dsb_anim_thin.value()) if hasattr(self, "dsb_anim_thin") else 0.0
        ef = bool(self.chk_anim_euler_filter.isChecked()) if hasattr(self, "chk_anim_euler_filter") else True
        simp = bool(self.chk_anim_simplify.isChecked()) if hasattr(self, "chk_anim_simplify") else True
        try:
            if entry.get("kind") == "anim":
                from .pose_library import get_display_name
                sc = self.cmb_pose_scope.currentData() or "full"
                if sc == "auto":
                    sc = "full"
                spd = float(self.dsb_anim_speed.value()) if hasattr(self, "dsb_anim_speed") else 1.0
                lps = int(self.spn_anim_loops.value()) if hasattr(self, "spn_anim_loops") else 1
                cyc = bool(self.chk_anim_cycle.isChecked()) if hasattr(self, "chk_anim_cycle") else False
                fc = apply_animation_clip(
                    pref, entry, scope=sc,
                    weight=self.sld_pose_weight.value() / 100.0,
                    mirror=self.chk_pose_mirror.isChecked(),
                    loops=lps,
                    speed=spd,
                    post_infinity_loop=cyc,
                    stats_out=stats,
                    use_override_layer=use_ov,
                    fade_in=fi,
                    fade_out=fo,
                    thin_tolerance=thin,
                    euler_filter=ef,
                    reset_before_apply=True,
                    align_integer_frames=True,
                    simplify_keys=simp,
                )
                disp = get_display_name(entry["name"], "anim")
                lyr_msg = f" [层: {stats.get('anim_layer')}]" if stats.get("anim_layer") else ""
                kb, ka = stats.get("keys_before", 0), stats.get("keys_after", 0)
                k_summary = f"精简 {kb}→{ka} 键" if simp else f"共 {ka} 键（原始逐帧）"
                msg = f"已对 {pref} K 入『{disp}』（{fc} 帧，范围 {stats.get('start_frame', 0):.0f}→{stats.get('end_frame', 0):.0f}，{k_summary}{lyr_msg}）"
                self._append_log(f"[动作片段] {msg}")
                if hasattr(self, "lbl_pose_status"):
                    self.lbl_pose_status.setText(f"状态: {msg[:100]}")
                return
            cnt = apply_pose_entry(
                pref,
                entry,
                scope=self.cmb_pose_scope.currentData() or "auto",
                weight=self.sld_pose_weight.value() / 100.0,
                mirror=self.chk_pose_mirror.isChecked(),
                apply_expression=self.chk_pose_expr.isChecked(),
                set_keyframe=self.chk_pose_key.isChecked(),
                stats_out=stats,
                use_override_layer=use_ov,
                fade_in=fi,
                fade_out=fo,
                euler_filter=ef,
                reset_before_apply=True,
            )
            k_msg = f"，已 K 帧 {stats.get('keyed', 0)} 个通道" if self.chk_pose_key.isChecked() else ""
            msg = f"已对 {pref} 套用『{entry['name']}』（驱动 {cnt} 个控制器/骨骼{k_msg}）"
            self._append_log(f"[姿势库] {msg}")
            if hasattr(self, "lbl_pose_status"):
                self.lbl_pose_status.setText(f"状态: {msg[:100]}")
            if stats.get("warnings"):
                self._append_log(f"[姿势库警告] {'; '.join(stats['warnings'][:3])}")
        except Exception as exc:
            self._report_tab7_error("姿势库套用失败", f"对 {pref} 套用『{entry.get('name', '')}』失败", exc)

    def _on_reset_pose_tpose(self):
        from .pose_library import reset_character_to_tpose
        pref = self.cmb_pose_char.currentData()
        if not pref:
            self._report_tab7_error("姿势库", "请先选择目标角色。")
            return
        try:
            sc = self.cmb_pose_scope.currentData() or "full"
            if sc == "auto":
                sc = "full"
            sk = bool(self.chk_pose_key.isChecked()) if hasattr(self, "chk_pose_key") else False
            stats: dict = {}
            cnt = reset_character_to_tpose(pref, scope=sc, set_keyframe=sk, stats_out=stats)
            lyr_notes = []
            if stats.get("muted_layers"):
                lyr_notes.append(f"静音层 {len(stats['muted_layers'])}")
            if stats.get("cleared_layers"):
                lyr_notes.append(f"归零层 {len(stats['cleared_layers'])}")
            extra = f"（{', '.join(lyr_notes)}）" if lyr_notes else ""
            self._append_log(f"[姿势库] 已恢复 {pref} T-Pose（重置 {cnt} 个控制器/骨骼{extra}）。")
            if hasattr(self, "lbl_pose_status"):
                self.lbl_pose_status.setText(f"状态: 已恢复 {pref} T-Pose{extra}")
        except Exception as exc:
            self._report_tab7_error("恢复 T-Pose 失败", f"恢复 {pref} T-Pose 失败", exc)

    def _on_capture_maya_pose(self):
        from .pose_library import capture_pose_from_maya
        pref = self.cmb_pose_char.currentData()
        if not pref:
            self._report_tab7_error("姿势库", "请先选择目标角色。")
            return
        name, ok = QtWidgets.QInputDialog.getText(self, "导出当前 Maya 姿势", "请输入姿势名称:", text=f"{pref}_Pose")
        if not ok or not name.strip():
            return
        try:
            out_p = capture_pose_from_maya(
                pref,
                name.strip(),
                scope=self.cmb_pose_scope.currentData() or "full",
                out_dir=self.edt_pose_user_dir.text().strip() or None,
                include_expression=True,
            )
            self._append_log(f"[姿势库] 已导出当前 Maya 姿势: {out_p}")
            self._refresh_pose_library()
        except Exception as exc:
            self._report_tab7_error("导出 Maya 姿势失败", f"导出 {pref} 姿势失败", exc)

    def _on_bridge_export_hands(self):
        from . import live_bridge
        port = self.spn_bridge_port.value() if hasattr(self, "spn_bridge_port") else 17890
        res = live_bridge.export_hand_presets(0, port=port)
        if res.get("ok"):
            self._append_log(f"[LiveBridge] 已从游戏导出 {res.get('count', 0)} 个手势预设 -> {res.get('filePath', '')}")
            self._refresh_pose_library()
        else:
            self._append_log(f"[LiveBridge] 导出手势失败: {res.get('error', 'unknown')}")

    def _on_bridge_export_current_pose(self):
        from . import live_bridge
        port = self.spn_bridge_port.value() if hasattr(self, "spn_bridge_port") else 17890
        res = live_bridge.export_pose(0, mode="current", port=port)
        if res.get("ok"):
            self._append_log(f"[LiveBridge] 已从游戏导出当前姿势 ({res.get('count', 0)} 个) -> {res.get('outDir', '')}")
            self._refresh_pose_library()
        else:
            self._append_log(f"[LiveBridge] 导出姿势失败: {res.get('error', 'unknown')}")

    def _on_bridge_load_animes(self):
        from . import live_bridge
        from .pose_library import translate_anim_text
        port = self.spn_bridge_port.value() if hasattr(self, "spn_bridge_port") else 17890
        res = live_bridge.list_animes(limit=1000, port=port)
        if not res.get("ok"):
            self._append_log(f"[动作列表] 读取失败: {res.get('error', 'unknown')}")
            return
        self._all_anime_items = list(res.get("items") or [])
        groups = list(res.get("groups") or [])
        self.cmb_anime_group.blockSignals(True)
        try:
            self.cmb_anime_group.clear()
            self.cmb_anime_group.addItem("全部动作分组", -1)
            for g in groups:
                gid = int(g.get("group", -1))
                gn = str(g.get("name", ""))
                tr = translate_anim_text(gn)
                lbl = f"{tr} ({gn})" if (tr and tr != gn) else gn
                self.cmb_anime_group.addItem(lbl, gid)
        finally:
            self.cmb_anime_group.blockSignals(False)
        self._filter_anime_items()
        self._append_log(f"[动作列表] 已读取 {len(groups)} 个分组、{len(self._all_anime_items)} 条游戏动画。")

    def _filter_anime_items(self):
        if not hasattr(self, "cmb_anime_item"):
            return
        from .pose_library import translate_anim_text
        gid = int(self.cmb_anime_group.currentData()) if (hasattr(self, "cmb_anime_group") and self.cmb_anime_group.currentData() is not None) else -1
        self.cmb_anime_item.clear()
        for it in getattr(self, "_all_anime_items", []):
            if gid >= 0 and int(it.get("group", -1)) != gid:
                continue
            raw_n = str(it.get("name", ""))
            tr = translate_anim_text(raw_n)
            lbl = f"{tr} ({raw_n})" if (tr and tr != raw_n) else raw_n
            self.cmb_anime_item.addItem(lbl, it)

    def _on_bridge_export_anime(self, use_selected: bool = False):
        from . import live_bridge
        from .pose_library import translate_anim_text
        port = self.spn_bridge_port.value() if hasattr(self, "spn_bridge_port") else 17890
        grp = cat = no = -1
        if use_selected and hasattr(self, "cmb_anime_item"):
            it = self.cmb_anime_item.currentData()
            if isinstance(it, dict):
                grp = int(it.get("group", -1))
                cat = int(it.get("category", -1))
                no = int(it.get("no", -1))
        s_norm = float(self.dsb_anim_start.value()) if hasattr(self, "dsb_anim_start") else 0.0
        e_norm = float(self.dsb_anim_end.value()) if hasattr(self, "dsb_anim_end") else 1.0
        spd = float(self.dsb_anim_speed.value()) if hasattr(self, "dsb_anim_speed") else 0.0
        res = live_bridge.export_anime_clip(
            0, group=grp, category=cat, no=no, start_norm=s_norm, end_norm=e_norm, speed=spd, port=port
        )
        if res.get("ok"):
            fp = str(res.get("filePath", ""))
            self._append_log(f"[LiveBridge] 已烘焙动作『{translate_anim_text(os.path.basename(fp))}』({res.get('count', 0)} 帧) -> {fp}")
            self._refresh_pose_library()
        else:
            self._append_log(f"[LiveBridge] 导出动作片段失败: {res.get('error', 'unknown')}")

    def _on_bridge_sync_camera(self):
        from . import live_bridge
        from .pose_library import import_studio_camera
        port = self.spn_bridge_port.value() if hasattr(self, "spn_bridge_port") else 17890
        res = live_bridge.inspect_camera(port=port)
        if res.get("ok"):
            cam = import_studio_camera(res)
            self._append_log(f"[LiveBridge] 已同步游戏机位到 Maya 摄影机: {cam}")
        else:
            self._append_log(f"[LiveBridge] 同步摄影机失败: {res.get('error', 'unknown')}")

    def _on_bridge_sync_layout(self):
        from . import live_bridge
        from .pose_library import apply_studio_layout
        port = self.spn_bridge_port.value() if hasattr(self, "spn_bridge_port") else 17890
        res = live_bridge.inspect_layout(port=port)
        if res.get("ok"):
            out = apply_studio_layout(res, import_camera=True)
            self._append_log(f"[LiveBridge] 已同步工作室舞台布局: 匹配 {out.get('matched_characters', 0)} 个角色，摄影机: {out.get('camera', '')}")
        else:
            self._append_log(f"[LiveBridge] 同步舞台布局失败: {res.get('error', 'unknown')}")

    def _resolve_heel_target_prefix(self) -> Optional[str]:
        chars = list_scene_character_prefixes()
        known = sorted([str(c["prefix"]) for c in chars], key=len, reverse=True)
        sel = cmds.ls(selection=True, long=True) or []
        for path in sel:
            segs = [s for s in str(path).split("|") if s]
            for seg in reversed(segs):
                ns, bare_seg = seg.rsplit(":", 1) if ":" in seg else ("", seg)
                for pref in known:
                    c_ns, c_bare = pref.rsplit(":", 1) if ":" in pref else ("", pref)
                    if ns == c_ns and (bare_seg == c_bare or bare_seg.startswith(c_bare + "_")):
                        return pref
                if ns:
                    ns_matches = [p for p in known if (":" in p and p.rsplit(":", 1)[0] == ns)]
                    if len(ns_matches) == 1:
                        return ns_matches[0]
        if hasattr(self, "cmb_pose_char"):
            d = self.cmb_pose_char.currentData()
            if d and (not known or str(d) in known):
                return str(d)
        return self._active_char_prefix() or (known[-1] if known else None)

    def _on_apply_heel_fix(self, enable: bool):
        from .heel_fix import apply_high_heel_grounding
        pref = self._resolve_heel_target_prefix()
        if not pref:
            self._report_tab7_error("高跟校正", "当前场景未检测到 KK 角色（含 Reference 命名空间）。")
            return
        try:
            res = apply_high_heel_grounding(pref, enable=enable)
            if enable:
                if res.get("isHighHeel"):
                    msg = f"{pref}: 坡角 {res.get('soleSlopeDeg', 0):.1f}° -> HeelPitch={res.get('heelPitchDeg', 0):+.1f}°, 抬升 {res.get('floorLiftCm', 0):+.2f}cm (脚跟Y={res.get('postHeelMinY', 0):.2f}, 前掌Y={res.get('postToeMinY', 0):.2f})"
                else:
                    msg = f"{pref}: 当前为平底鞋/赤脚，无需倾斜。"
            else:
                msg = f"{pref}: 已恢复平底零位脚姿。"
            self._append_log(f"[高跟校正] {msg}")
            if hasattr(self, "lbl_pose_status"):
                self.lbl_pose_status.setText(f"状态: {msg[:100]}")
        except Exception as exc:
            self._report_tab7_error("高跟校正失败", f"对 {pref} 执行高跟校正失败", exc)

    def _on_restore_heel_baseline(self):
        from .heel_fix import restore_high_heel_baseline
        pref = self._resolve_heel_target_prefix()
        if not pref:
            self._report_tab7_error("按基准还原高跟", "当前场景未检测到 KK 角色（含 Reference 命名空间）。")
            return
        try:
            res = restore_high_heel_baseline(pref)
            src = "导入基准" if res.get("source") == "baseline" else "自动检测兜底"
            msg = f"{pref}: 已按{src}还原高跟 (HeelPitch={res.get('heelPitchDeg', 0):+.1f}°, HeelToeCounter={res.get('toeCounterDeg', 0):+.1f}°, 抬升={res.get('floorLiftCm', 0):+.2f}cm)，单脚 Offset 已归零"
            self._append_log(f"[高跟校正] {msg}")
            if hasattr(self, "lbl_pose_status"):
                self.lbl_pose_status.setText(f"状态: {msg[:100]}")
        except Exception as exc:
            self._report_tab7_error("按基准还原高跟失败", f"对 {pref} 还原高跟基准失败", exc)

    def _on_flatten_heel(self):
        from .heel_fix import flatten_high_heel
        pref = self._resolve_heel_target_prefix()
        if not pref:
            self._report_tab7_error("一键归零平脚", "当前场景未检测到 KK 角色（含 Reference 命名空间）。")
            return
        try:
            flatten_high_heel(pref)
            msg = f"{pref}: 已一键归零平脚（Main 高跟与左右脚 Offset 均已置 0）。"
            self._append_log(f"[高跟校正] {msg}")
            if hasattr(self, "lbl_pose_status"):
                self.lbl_pose_status.setText(f"状态: {msg[:100]}")
        except Exception as exc:
            self._report_tab7_error("一键归零平脚失败", f"对 {pref} 执行一键归零平脚失败", exc)

    def _on_browse_import_local_json(self):
        from .pose_library import import_local_json_config
        start_dir = self.edt_pose_user_dir.text().strip() if hasattr(self, "edt_pose_user_dir") else DEFAULT_EXPORT_DIR
        fp, _ = QtWidgets.QFileDialog.getOpenFileName(self, "选择本地 KK JSON 配置文件", start_dir, "KK JSON 配置 (*.json)")
        if not fp:
            return
        pref = self.cmb_pose_char.currentData() if hasattr(self, "cmb_pose_char") else None
        simp = bool(self.chk_anim_simplify.isChecked()) if hasattr(self, "chk_anim_simplify") else True
        res = import_local_json_config(
            fp,
            prefix=pref,
            scope=self.cmb_pose_scope.currentData() or "auto",
            weight=self.sld_pose_weight.value() / 100.0,
            mirror=self.chk_pose_mirror.isChecked(),
            apply_expression=self.chk_pose_expr.isChecked(),
            set_keyframe=self.chk_pose_key.isChecked(),
            simplify_keys=simp,
            align_integer_frames=True,
        )
        if res.get("ok"):
            self._append_log(f"[本地配置] {res.get('summary', '')}")
            self._refresh_pose_library()
        else:
            self._append_log(f"[本地配置失败] {res.get('error', 'unknown')}")

    def _apply_default_tooltips(self):
        for w in self.findChildren(QtWidgets.QWidget):
            if isinstance(w, (QtWidgets.QPushButton, QtWidgets.QCheckBox, QtWidgets.QComboBox, QtWidgets.QSlider, QtWidgets.QSpinBox, QtWidgets.QLineEdit)):
                if not w.toolTip():
                    txt = w.text() if hasattr(w, "text") and callable(w.text) and w.text() else w.objectName() or "控制项"
                    w.setToolTip(f"KK_Maya 控件: {txt}")

_DIALOG_INSTANCE = None


def show_ui():
    """Open (or raise) the KK -> Maya ADV-Style Pipeline GUI window."""
    global _DIALOG_INSTANCE
    if cmds.window(WINDOW_OBJECT_NAME, exists=True):
        cmds.deleteUI(WINDOW_OBJECT_NAME)
    _DIALOG_INSTANCE = KKMayaPipelineDialog()
    _DIALOG_INSTANCE.show()
    return _DIALOG_INSTANCE
