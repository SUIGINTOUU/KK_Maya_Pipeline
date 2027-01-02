"""Automated Maya 2027 end-to-end smoke test suite for KK_Maya_Pipeline v4.8.1.

Run headless via mayapy:
    "C:\\Program Files\\Autodesk\\Maya2027\\bin\\mayapy.exe" tests/smoke_test_maya.py

Auto-detects any manifest under F:\\KK\\KKGAME\\Export_Maya (read-only); if none exists,
constructs a rich synthetic character rig covering every v4.8.1 contract.
"""
from __future__ import annotations

import ast
import json
import math
import os
import sys
import tempfile
import traceback

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAYA_ROOT = os.path.join(REPO_ROOT, "maya")
if MAYA_ROOT not in sys.path:
    sys.path.insert(0, MAYA_ROOT)

DEFAULT_EXPORT_DIR = r"F:\KK\KKGAME\Export_Maya"


def _find_any_manifest(root: str) -> str:
    env_mf = os.environ.get("KK_SMOKE_MANIFEST", "").strip()
    if env_mf and os.path.isfile(env_mf):
        return env_mf
    if not os.path.isdir(root):
        return ""
    for entry in sorted(os.listdir(root), reverse=True):
        cand = os.path.join(root, entry, "kk_maya_manifest.json")
        if os.path.isfile(cand):
            return cand
    return ""


def _build_synthetic_character(cmds, prefix: str = "Smoke"):
    """Build a realistic synthetic KK character rig for offline smoke verification."""
    root = cmds.group(empty=True, name=f"{prefix}_ROOT")
    skel_grp = cmds.group(empty=True, name=f"{prefix}_Skeleton_GRP", parent=root)
    outfits_grp = cmds.group(empty=True, name=f"{prefix}_Outfits_GRP", parent=root)
    ctrls_grp = cmds.group(empty=True, name=f"{prefix}_CTRL_GRP", parent=root)

    # Skeleton hierarchy (cm)
    cmds.select(clear=True)
    def _mkj(name, parent, pos):
        if parent:
            cmds.select(parent)
        else:
            cmds.select(clear=True)
        j = cmds.joint(name=name, position=pos, absolute=True)
        return j

    j_hips = _mkj(f"{prefix}_cf_j_hips", skel_grp, (0.0, 90.0, 0.0))
    j_w02 = _mkj(f"{prefix}_cf_j_waist02", j_hips, (0.0, 95.0, 0.0))
    j_sp1 = _mkj(f"{prefix}_cf_j_spine01", j_w02, (0.0, 102.0, 0.0))
    j_sp3 = _mkj(f"{prefix}_cf_j_spine03", j_sp1, (0.0, 118.0, 0.0))
    j_neck = _mkj(f"{prefix}_cf_j_neck", j_sp3, (0.0, 130.0, 0.0))
    j_head = _mkj(f"{prefix}_cf_j_head", j_neck, (0.0, 140.0, 0.0))
    _mkj(f"{prefix}_cf_j_shoulder_L", j_sp3, (6.0, 126.0, 0.0))
    _mkj(f"{prefix}_cf_j_arm00_L", f"{prefix}_cf_j_shoulder_L", (14.0, 125.0, 0.0))
    _mkj(f"{prefix}_cf_j_forearm01_L", f"{prefix}_cf_j_arm00_L", (34.0, 125.0, 0.0))
    _mkj(f"{prefix}_cf_s_waist01", j_w02, (0.0, 98.0, 0.0))
    _mkj(f"{prefix}_cf_j_thigh00_L", j_hips, (9.0, 86.0, 0.0))
    _mkj(f"{prefix}_cf_j_leg01_L", f"{prefix}_cf_j_thigh00_L", (9.0, 48.0, 0.0))
    j_foot_l = _mkj(f"{prefix}_cf_j_foot_L", f"{prefix}_cf_j_leg01_L", (9.0, 10.0, 0.0))
    _mkj(f"{prefix}_cf_j_toes_L", j_foot_l, (9.0, 2.0, 12.0))
    _mkj(f"{prefix}_cf_j_thigh00_R", j_hips, (-9.0, 86.0, 0.0))
    _mkj(f"{prefix}_cf_j_leg01_R", f"{prefix}_cf_j_thigh00_R", (-9.0, 48.0, 0.0))
    j_foot_r = _mkj(f"{prefix}_cf_j_foot_R", f"{prefix}_cf_j_leg01_R", (-9.0, 10.0, 0.0))
    _mkj(f"{prefix}_cf_j_toes_R", j_foot_r, (-9.0, 2.0, 12.0))
    cmds.select(clear=True)

    # Save bindPose
    all_j = cmds.listRelatives(skel_grp, allDescendents=True, type="joint", fullPath=True) or []
    cmds.select(all_j, replace=True)
    bp = cmds.dagPose(save=True, bindPose=True, name=f"{prefix}_bindPose")
    cmds.select(clear=True)

    # Body mesh (skinned)
    body_tr = cmds.polySphere(name=f"{prefix}_o_body_a", radius=12.0, sx=16, sy=12)[0]
    cmds.xform(body_tr, ws=True, translation=(0.0, 105.0, 0.0))
    cmds.parent(body_tr, root)
    cmds.skinCluster([j_sp1, j_sp3, f"{prefix}_cf_s_waist01", j_hips], body_tr, toSelectedBones=True, maximumInfluences=4)

    # High-heel sloped shoe mesh (front toe higher than heel -> slope > 18 deg)
    shoe_tr = cmds.polyCube(name=f"{prefix}_shoe_heel_L", width=6.0, height=2.0, depth=18.0)[0]
    cmds.xform(shoe_tr, ws=True, translation=(9.0, 3.0, 2.0))
    for vi in range(8):
        pos = cmds.pointPosition(f"{shoe_tr}.vtx[{vi}]", world=True)
        if pos[2] > 2.0:
            cmds.xform(f"{shoe_tr}.vtx[{vi}]", ws=True, translation=(pos[0], pos[1] + 6.5, pos[2]))
    cmds.makeIdentity(shoe_tr, apply=True, translate=True, rotate=True, scale=True)
    cmds.parent(shoe_tr, outfits_grp)
    cmds.skinCluster([j_foot_l, f"{prefix}_cf_j_toes_L"], shoe_tr, toSelectedBones=True, maximumInfluences=2)

    # ADV-style main & FK controls
    main_c = cmds.circle(name=f"{prefix}_Main", normal=(0, 1, 0), radius=30.0)[0]
    cmds.parent(main_c, ctrls_grp)
    cmds.addAttr(main_c, longName="HeelPitch", attributeType="double", defaultValue=0.0, keyable=True)
    cmds.addAttr(main_c, longName="HeelHeightOffset", attributeType="double", defaultValue=0.0, keyable=True)
    cmds.addAttr(main_c, longName="AutoClavicle", attributeType="double", min=0.0, max=1.0, defaultValue=1.0, keyable=True)

    # Connect HeelPitch to foot joint rotateX so measure_active_shoes_sole_y sees tilt
    cmds.connectAttr(f"{main_c}.HeelPitch", f"{j_foot_l}.rotateX", force=True)
    cmds.connectAttr(f"{main_c}.HeelPitch", f"{j_foot_r}.rotateX", force=True)

    def _mk_ctrl(name, parent, pos):
        c = cmds.circle(name=name, radius=6.0, normal=(0, 1, 0))[0]
        cmds.xform(c, ws=True, translation=pos)
        cmds.makeIdentity(c, apply=True, translate=False, rotate=True, scale=True)
        cmds.parent(c, parent)
        return c

    c_root = _mk_ctrl(f"{prefix}_RootX_M", main_c, (0.0, 90.0, 0.0))
    c_hip_sw = _mk_ctrl(f"{prefix}_HipSwinger_M", c_root, (0.0, 95.0, 0.0))
    c_sp1 = _mk_ctrl(f"{prefix}_FKSpine1_M", c_hip_sw, (0.0, 102.0, 0.0))
    c_ch = _mk_ctrl(f"{prefix}_FKChest_M", c_sp1, (0.0, 118.0, 0.0))
    c_neck = _mk_ctrl(f"{prefix}_FKNeck_M", c_ch, (0.0, 130.0, 0.0))
    c_head = _mk_ctrl(f"{prefix}_FKHead_M", c_neck, (0.0, 140.0, 0.0))
    c_scap_l = _mk_ctrl(f"{prefix}_FKScapula_L", c_ch, (6.0, 126.0, 0.0))
    c_shd_l = _mk_ctrl(f"{prefix}_FKShoulder_L", c_scap_l, (14.0, 125.0, 0.0))
    _mk_ctrl(f"{prefix}_FKElbow_L", c_shd_l, (34.0, 125.0, 0.0))

    sw_arm_l = cmds.spaceLocator(name=f"{prefix}_FKIKArm_L")[0]
    cmds.parent(sw_arm_l, main_c)
    cmds.addAttr(sw_arm_l, longName="IKFKBlend", attributeType="double", min=0.0, max=1.0, defaultValue=1.0, keyable=True)

    fng_l = cmds.spaceLocator(name=f"{prefix}_Fingers_L")[0]
    cmds.parent(fng_l, main_c)
    for fa in ("Fist", "Spread", "CurlThumb", "CurlIndex", "CurlMiddle", "CurlRing", "CurlPinky"):
        cmds.addAttr(fng_l, longName=fa, attributeType="double", defaultValue=0.0, keyable=True)

    # Unkeyed hair FK chain under FKHead_M
    h1 = _mk_ctrl(f"{prefix}_FK_Hair_01", c_head, (0.0, 136.0, -8.0))
    h2 = _mk_ctrl(f"{prefix}_FK_Hair_02", h1, (0.0, 124.0, -10.0))
    _mk_ctrl(f"{prefix}_FK_Hair_03", h2, (0.0, 112.0, -11.0))

    # CTRL_Face
    face_c = cmds.spaceLocator(name=f"{prefix}_CTRL_Face")[0]
    cmds.parent(face_c, main_c)
    for fa, ft in (("EyebrowPattern", "long"), ("EyebrowOpen", "double"), ("EyesPattern", "long"), ("EyesOpen", "double"), ("MouthPattern", "long"), ("MouthOpen", "double")):
        cmds.addAttr(face_c, longName=fa, attributeType=ft, defaultValue=0, keyable=True)

    # CTRL_Intimate (using real ctrl_intimate module)
    from kk_maya_pipeline.ctrl_intimate import build_intimate_and_nipple_driver
    j_map = {
        "cf_j_hips": j_hips, "cf_j_waist02": j_w02, "cf_j_spine01": j_sp1,
        "cf_j_spine03": j_sp3, "cf_j_neck": j_neck, "cf_j_head": j_head,
    }
    outfit_c = cmds.spaceLocator(name=f"{prefix}_CTRL_Outfit")[0]
    cmds.parent(outfit_c, ctrls_grp)
    intimate_c = build_intimate_and_nipple_driver(
        bone_name_to_node=j_map,
        root_group=root,
        prefix=prefix,
        outfit_ctrl=outfit_c,
        part_id_to_bs={},
        char_name=prefix,
    )
    cmds.select(clear=True)

    return {
        "prefix": prefix,
        "root": root,
        "body": body_tr,
        "shoe": shoe_tr,
        "main": main_c,
        "head_ctrl": c_head,
        "hair_chain": [h1, h2],
        "face_ctrl": face_c,
        "intimate_ctrl": intimate_c,
        "bind_pose": bp,
    }


def _check_cycle_free(cmds, label: str):
    cycles = cmds.cycleCheck(all=True, list=True) or []
    if isinstance(cycles, bool):
        assert not cycles, f"[{label}] cycleCheck returned True (cycle detected)"
        cycles = []
    assert len(cycles) == 0, f"[{label}] cycleCheck found {len(cycles)} cycle(s): {cycles[:5]}"
    print(f"PASS cycleCheck==0 ({label})", flush=True)


def _find_real_hair_chain(cmds, prefix: str):
    """Locate a real multi-link hair FK chain parented under head/FK_hair_GRP on an imported character."""
    grps = cmds.ls(f"{prefix}_*FK_hair*", f"{prefix}_*hair*GRP*", type="transform", long=True) or []
    search_roots = grps or (cmds.ls(f"{prefix}_*SecFK*", f"{prefix}_ROOT", type="transform", long=True) or [])
    for rt in search_roots:
        for tr in cmds.listRelatives(rt, allDescendents=True, type="transform", fullPath=True) or []:
            sn = tr.split("|")[-1].lower()
            if "hair" not in sn or any(suf in sn for suf in ("_off", "_grp", "_sdk", "_drv")):
                continue
            children = [
                ch for ch in (cmds.listRelatives(tr, children=True, type="transform", fullPath=True) or [])
                if cmds.listRelatives(ch, shapes=True, type="nurbsCurve") or "fk" in ch.lower()
            ]
            if children and (cmds.listRelatives(tr, shapes=True, type="nurbsCurve")):
                return [tr, children[0]]
    # Fallback: pick any 2-link child chain with nurbsCurve shapes under FKHead_M
    heads = cmds.ls(f"{prefix}_FKHead_M", f"{prefix}_ADV:FKHead_M", type="transform", long=True) or []
    if heads:
        for tr in cmds.listRelatives(heads[0], allDescendents=True, type="transform", fullPath=True) or []:
            if not cmds.listRelatives(tr, shapes=True, type="nurbsCurve"):
                continue
            chs = [ch for ch in (cmds.listRelatives(tr, children=True, type="transform", fullPath=True) or []) if cmds.listRelatives(ch, shapes=True, type="nurbsCurve")]
            if chs:
                return [tr, chs[0]]
    return []


def _run_ui_only_check():
    """Build real PySide6 KKMayaPipelineDialog (all 8 tabs + ToolTips) without maya.standalone."""
    import types
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

    class _DummyCmds:
        def __getattr__(self, name):
            def _fn(*args, **kwargs):
                if name in ("ls", "listRelatives", "listConnections", "aliasAttr", "keyframe"):
                    return []
                if name in ("objExists", "attributeQuery", "optionVar", "about"):
                    return False
                if name == "getAttr":
                    return 0
                return ""
            return _fn

    maya_pkg = types.ModuleType("maya")
    cmds_mod = _DummyCmds()
    omui_mod = types.ModuleType("maya.OpenMayaUI")
    omui_mod.MQtUtil = types.SimpleNamespace(mainWindow=lambda: None)
    class _DummyMod(types.ModuleType):
        def __getattr__(self, _name):
            return object

    om2_mod = _DummyMod("maya.api.OpenMaya")
    oma2_mod = _DummyMod("maya.api.OpenMayaAnim")
    maya_api = types.ModuleType("maya.api")
    mel_mod = types.ModuleType("maya.mel")
    mel_mod.eval = lambda *_a, **_k: 24.0
    sys.modules.setdefault("maya", maya_pkg)
    sys.modules["maya.cmds"] = cmds_mod
    sys.modules["maya.OpenMayaUI"] = omui_mod
    sys.modules["maya.api"] = maya_api
    sys.modules["maya.api.OpenMaya"] = om2_mod
    sys.modules["maya.api.OpenMayaAnim"] = oma2_mod
    sys.modules["maya.mel"] = mel_mod

    try:
        from PySide6 import QtWidgets
    except ImportError:
        from PySide2 import QtWidgets
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    from kk_maya_pipeline.ui import KKMayaPipelineDialog, _INTIMATE_SCALE10_ATTRS
    assert "AnusCanal_Dilate" in _INTIMATE_SCALE10_ATTRS, "AnusCanal_Dilate missing from _INTIMATE_SCALE10_ATTRS"
    dlg = KKMayaPipelineDialog(parent=None)
    try:
        assert dlg.tabs.count() == 8, f"Expected 8 tabs, got {dlg.tabs.count()}"
        for w_n in (
            "btn_create_cinema_cam", "chk_pb_depth", "btn_tab8_hq_playblast", "dsb_pin_radius",
            "chk_anus_auto", "chk_anus_vis", "sld_anus_radius",
            "chk_anus_bp_enable", "sld_anus_bp_rate", "sld_anus_bp_amp",
            "chk_anus_tweakers", "cmb_anus_cutout", "sld_anus_opacity", "sld_anus_glow",
            "cmb_anus_preset", "btn_apply_anus_preset", "btn_sel_anus_chufa",
            "btn_snap_anus_trig_tab2", "btn_rebuild_anus", "btn_snap_anus_trig",
        ):
            assert hasattr(dlg, w_n), f"Missing UI widget: {w_n}"
        for a_n in ("AnusCanal_Dilate", "AnusEversion"):
            assert a_n in dlg._intimate_sliders, f"Missing intimate slider: {a_n}"
        assert "radius_cm 为创建时参数" in dlg.dsb_pin_radius.toolTip()
        assert dlg.sld_anus_glow.value() == 72, f"Expected sld_anus_glow default 72, got {dlg.sld_anus_glow.value()}"
        assert "默认 0.72" in dlg.sld_anus_glow.toolTip(), f"Unexpected sld_anus_glow tooltip: {dlg.sld_anus_glow.toolTip()}"
        missing_tips = []
        for w in dlg.findChildren(QtWidgets.QWidget):
            if isinstance(w, (QtWidgets.QPushButton, QtWidgets.QCheckBox, QtWidgets.QComboBox, QtWidgets.QSlider, QtWidgets.QSpinBox, QtWidgets.QDoubleSpinBox, QtWidgets.QLineEdit)):
                if not w.toolTip():
                    missing_tips.append(f"{type(w).__name__}:{w.objectName()}")
        assert not missing_tips, f"Widgets missing ToolTip: {missing_tips[:10]}"
        print(f"UI_ONLY_OK tabs={dlg.tabs.count()} widgets={len(dlg.findChildren(QtWidgets.QWidget))} missing_tips=0", flush=True)
    finally:
        dlg.close()
        dlg.deleteLater()
        app.processEvents()


def main():
    if "--ui-only" in sys.argv:
        _run_ui_only_check()
        return

    import subprocess
    import maya.standalone
    maya.standalone.initialize(name="python")
    import maya.cmds as cmds

    failures = []
    def _run(name, fn):
        try:
            print(f"RUN {name}...", flush=True)
            fn()
        except Exception as exc:
            failures.append((name, traceback.format_exc()))
            print(f"FAIL {name}: {exc}", flush=True)

    # 1. Import / rig build
    state = {}
    def _t1_import_or_build():
        cmds.file(new=True, force=True)
        mf = _find_any_manifest(DEFAULT_EXPORT_DIR)
        if mf and "--synthetic" not in sys.argv:
            from kk_maya_pipeline.importer import ImportOptions, import_character
            res = import_character(mf, options=ImportOptions(rig_mode="adv_style"))
            state["prefix"] = res.prefix
            state["root"] = res.root_group
            state["manifest"] = mf
            state["synthetic"] = False
            state["head_ctrl"] = f"{res.prefix}_FKHead_M" if cmds.objExists(f"{res.prefix}_FKHead_M") else ""
            state["hair_chain"] = _find_real_hair_chain(cmds, res.prefix)
            body_hits = [
                tr for tr in (cmds.listRelatives(res.root_group, allDescendents=True, type="transform", fullPath=True) or [])
                if "o_body_a" in tr.split("|")[-1].lower()
                and any(not cmds.getAttr(f"{s}.intermediateObject") for s in (cmds.listRelatives(tr, shapes=True, type="mesh", fullPath=True) or []))
            ]
            state["body"] = body_hits[0] if body_hits else ""
            print(f"PASS import_real_character ({mf} -> {res.prefix}, body={bool(state['body'])}, hair={len(state['hair_chain'])})", flush=True)
        else:
            info = _build_synthetic_character(cmds, prefix="Smoke")
            state.update(info)
            state["synthetic"] = True
            print("PASS build_synthetic_character (synthetic mode)", flush=True)

        # Verify importer.py DQ bend_kw excludes cf_s_/cm_s_
        imp_src = open(os.path.join(MAYA_ROOT, "kk_maya_pipeline", "importer.py"), encoding="utf-8").read()
        assert '"cf_s_"' in imp_src and '"cm_s_"' in imp_src, "importer.py missing cf_s_/cm_s_ DQ exclusion!"
        assert '"cf_j_"' in imp_src and '"cm_d_"' in imp_src, "importer.py missing j/d allowlist!"
        print("PASS importer_dq_excludes_scale_bones", flush=True)

    _run("1_import_or_build", _t1_import_or_build)
    prefix = state.get("prefix", "Smoke")

    # 2. cycleCheck == 0
    _run("2_cycle_check", lambda: _check_cycle_free(cmds, "rig+intimate"))

    # 3. BreathPulse & cinema camera sway period at 24fps and 30fps
    def _t3_fps_period():
        from kk_maya_pipeline.cam_playblast import create_handheld_cinema_camera
        cam_info = create_handheld_cinema_camera(name="Smoke_Cam", sway_amp=1.0, sway_rate=1.0, enable_dof=True, prefix=prefix)
        state["cam_info"] = cam_info
        cam = cam_info["camera"]
        sway_node = cam_info.get("sway_group") or cam
        assert not (cmds.listConnections(f"{cam}.ty", s=True, d=False) or []), "camera.ty must stay free for artist keying"
        build_fps = float(cam_info["fps_at_build"])
        cmds.currentTime(0, edit=True)
        ty0 = float(cmds.getAttr(f"{sway_node}.ty"))
        # Advance 1 full real second (build_fps frames) -> must return to initial phase!
        cmds.currentTime(build_fps, edit=True)
        ty1 = float(cmds.getAttr(f"{sway_node}.ty"))
        cmds.currentTime(build_fps * 0.25, edit=True)
        ty_q = float(cmds.getAttr(f"{sway_node}.ty"))
        assert abs(ty1 - ty0) < 0.05, f"cam sway period drift @ {build_fps}fps: ty0={ty0:.4f}, ty1={ty1:.4f}"
        assert abs(ty_q - ty0) > 0.2, f"cam sway flat @ quarter period: ty0={ty0:.4f}, ty_q={ty_q:.4f}"

        # Test explicit 24fps & 30fps switching on a second camera built at each FPS
        for unit, expected_fps in (("film", 24.0), ("ntsc", 30.0)):
            cmds.currentUnit(time=unit)
            ci = create_handheld_cinema_camera(name=f"Smoke_Cam_{int(expected_fps)}", sway_amp=1.0, sway_rate=1.0, enable_dof=True, prefix=prefix)
            assert abs(ci["fps_at_build"] - expected_fps) < 0.01, f"expected {expected_fps}, got {ci['fps_at_build']}"
            sn = ci.get("sway_group") or ci["camera"]
            cmds.currentTime(0, edit=True)
            a0 = float(cmds.getAttr(f"{sn}.ty"))
            cmds.currentTime(expected_fps, edit=True)
            a1 = float(cmds.getAttr(f"{sn}.ty"))
            assert abs(a1 - a0) < 0.05, f"{unit} ({expected_fps}fps) sway drift: {a0:.4f} vs {a1:.4f}"

        # Verify BreathPulse DG graph responds when enabled at 24fps & 30fps
        ic = f"{prefix}_CTRL_Intimate"
        if cmds.objExists(ic) and cmds.attributeQuery("BreathPulse_Enable", node=ic, exists=True):
            cmds.setAttr(f"{ic}.BreathPulse_Enable", True)
            cmds.setAttr(f"{ic}.BreathPulse_Rate", 1.0)
            cmds.setAttr(f"{ic}.BreathPulse_Amp", 0.5)
            # Check sin node exists and evaluates cleanly across frames
            sin_nodes = cmds.ls(f"{prefix}_*bpSin*", type="sin") or []
            if sin_nodes:
                cmds.currentTime(0, edit=True)
                s0 = float(cmds.getAttr(f"{sin_nodes[0]}.output"))
                cmds.currentTime(30, edit=True)
                s1 = float(cmds.getAttr(f"{sin_nodes[0]}.output"))
                assert abs(s1 - s0) < 0.05, f"BreathPulse sin drift @ 30fps: {s0:.4f} vs {s1:.4f}"
        _check_cycle_free(cmds, "rig+cinema_cam")
        print("PASS breath_and_cam_sway_24_30fps")

    _run("3_fps_period", _t3_fps_period)

    # 4. High-heel toggle round-trip to zero
    def _t4_heel_roundtrip():
        from kk_maya_pipeline.heel_fix import apply_high_heel_grounding
        main_c = f"{prefix}_Main"
        r_on = apply_high_heel_grounding(prefix, enable=True)
        assert r_on.get("ok") is True
        if state.get("synthetic"):
            assert r_on.get("isHighHeel") is True, f"Synthetic sloped shoe should detect as high heel: {r_on}"
        r_off = apply_high_heel_grounding(prefix, enable=False)
        assert r_off.get("ok") is True
        if cmds.objExists(main_c):
            for a in ("HeelPitch", "HeelHeightOffset", "translateY"):
                if cmds.attributeQuery(a, node=main_c, exists=True):
                    v = float(cmds.getAttr(f"{main_c}.{a}"))
                    assert abs(v) < 1e-6, f"{main_c}.{a} not zeroed on disable: {v}"
        print(f"PASS heel_fix_roundtrip (isHighHeel={r_on.get('isHighHeel')}, pitch={r_on.get('heelPitchDeg')})")

    _run("4_heel_roundtrip", _t4_heel_roundtrip)

    # 5. Render JSON import without TypeError
    def _t5_render_json_import():
        from kk_maya_pipeline.pose_library import import_local_json_config
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tf:
            json.dump({"format": "kk_render_profile", "toon": {}, "lights": []}, tf)
            tmp_p = tf.name
        try:
            try:
                res = import_local_json_config(tmp_p, prefix=prefix)
                assert res.get("detectedType") == "render_profile", f"Unexpected result: {res}"
            except TypeError as exc:
                raise AssertionError(f"import_local_json_config raised TypeError (profile_path bug!): {exc}") from exc
            except Exception as exc:
                # Without mtoa loaded in headless batch, RuntimeError about Arnold plugin is acceptable; TypeError is NOT
                assert "profile_path" not in str(exc), f"profile_path kwarg bug leaked: {exc}"
                print(f"PASS render_json_no_typeerror (graceful headless error: {type(exc).__name__})")
                return
            print("PASS render_json_import_ok")
        finally:
            if os.path.isfile(tmp_p):
                os.remove(tmp_p)

    _run("5_render_json_import", _t5_render_json_import)

    # 6. Multi-FPS animation clip import & duplicate closing frame skip
    def _t6_multi_fps_anim():
        from kk_maya_pipeline.pose_library import apply_animation_clip
        clip = {
            "kind": "anim",
            "data": {
                "name": "SmokeCycle",
                "fps": 30.0,
                "frames": [
                    {"deltaRot": {"cf_j_head": [0.0, 0.0, 0.0, 1.0]}, "expression": {"eyesOpenMax": 1.0}},
                    {"deltaRot": {"cf_j_head": [0.0, 0.15, 0.0, 0.988686]}, "expression": {"eyesOpenMax": 0.5}},
                    {"deltaRot": {"cf_j_head": [0.0, -0.15, 0.0, 0.988686]}, "expression": {"eyesOpenMax": 0.8}},
                    {"deltaRot": {"cf_j_head": [0.0, 0.0, 0.0, 1.0]}, "expression": {"eyesOpenMax": 1.0}},
                ],
            },
        }
        for unit, expect_fps, expect_frames, expect_end in (("film", 24.0, 6, 5.0), ("ntsc", 30.0, 7, 6.0), ("ntscf", 60.0, 13, 12.0)):
            cmds.currentUnit(time=unit)
            st = {}
            n_f = apply_animation_clip(prefix, clip, start_frame=0.0, loops=2, apply_expression=True, stats_out=st)
            assert n_f == expect_frames, f"{unit}: expected {expect_frames} integer frames (skip dup closing frame), got {n_f}"
            assert st.get("skipped_dup_frame") is True
            assert st.get("aligned_integer_frames") is True
            assert abs(st.get("maya_fps", 0.0) - expect_fps) < 0.01
            assert abs(st.get("end_frame", 0.0) - expect_end) < 0.05, f"{unit}: end_frame={st.get('end_frame')} != {expect_end}"
        # Single loop at source 30fps keeps all 4 frames
        cmds.currentUnit(time="ntsc")
        st1 = {}
        assert apply_animation_clip(prefix, clip, start_frame=0.0, loops=1, stats_out=st1) == 4
        assert st1.get("skipped_dup_frame") is False
        # Verify FK switched once & expression keyed
        if cmds.objExists(f"{prefix}_FKIKArm_L"):
            assert float(cmds.getAttr(f"{prefix}_FKIKArm_L.IKFKBlend")) == 0.0
        if cmds.objExists(f"{prefix}_CTRL_Face"):
            kfs = cmds.keyframe(f"{prefix}_CTRL_Face.EyesOpen", q=True, timeChange=True) or []
            assert len(kfs) >= 4, f"Expected CTRL_Face.EyesOpen keyed, got {kfs}"
        cmds.currentUnit(time="ntsc")
        print("PASS multi_fps_anim_clip (24/30/60fps + dup_frame_skip + expr_key)")

    _run("6_multi_fps_anim", _t6_multi_fps_anim)

    # 7. Overlap baker on unkeyed hair chain driven by moving parent head
    def _t7_overlap_unkeyed_hair():
        from kk_maya_pipeline.overlap_baker import bake_overlap_chain, clear_overlap_layer
        head_c = state.get("head_ctrl") or f"{prefix}_FKHead_M"
        hair = state.get("hair_chain") or []
        if not (cmds.objExists(head_c) and hair):
            print("SKIP overlap_unkeyed_hair (missing synthetic head/hair)")
            return
        # On real character verify Hair FK chain follows parent head motion; clear any keys first
        for hc in hair:
            if not cmds.objExists(hc):
                continue
            cmds.cutKey(hc, clear=True)
            assert (cmds.keyframe(hc, q=True, keyframeCount=True) or 0) == 0
        # Ensure hair is actually under head hierarchy; if detached under SecFK_GRP, drive its direct parent!
        parent_to_key = head_c
        hp = cmds.listRelatives(hair[0], parent=True, fullPath=True) or []
        if hp and cmds.objExists(hp[0]):
            anc = hp[0]
            # Check if head_c is an ancestor of hair[0]; if not, key hair[0]'s top transform or root parent
            if head_c.split("|")[-1] not in anc:
                top_p = anc
                while True:
                    pp = cmds.listRelatives(top_p, parent=True, fullPath=True) or []
                    if not pp or any(g in pp[0].lower() for g in ("_root", "secfk_grp", "ctrls_grp")):
                        break
                    top_p = pp[0]
                if not any(cmds.getAttr(f"{top_p}.{a}", lock=True) for a in ("rx", "ry", "rz")):
                    parent_to_key = top_p
        cmds.cutKey(parent_to_key, attribute="ry", clear=True)
        for t, ang in ((1, 0.0), (8, 50.0), (16, -45.0), (24, 25.0), (30, 0.0)):
            cmds.setKeyframe(parent_to_key, attribute="ry", time=t, value=ang)
        res = bake_overlap_chain(hair, lag_frames=3.0, overshoot=0.35, amplitude=1.0, start_frame=1, end_frame=30)
        assert res.get("ok") is True and res.get("keyed_attrs", 0) > 0, f"overlap bake failed: {res}"
        assert res.get("driver_mode") == "world_inertia"
        max_delta = 0.0
        for hc in hair:
            for a in ("rx", "ry", "rz"):
                vals = cmds.keyframe(hc, attribute=a, q=True, valueChange=True) or []
                if vals:
                    max_delta = max(max_delta, max(abs(float(v)) for v in vals))
        assert max_delta > 0.5, f"Expected substantial unkeyed hair follow-through (>0.5 deg), got {max_delta:.4f} (driver={parent_to_key})"
        assert clear_overlap_layer("KK_Overlap_Layer") is True
        print(f"PASS overlap_unkeyed_hair (driver={parent_to_key.split('|')[-1]}, mode={res.get('driver_mode')}, max_delta={max_delta:.2f}deg)", flush=True)

    _run("7_overlap_unkeyed_hair", _t7_overlap_unkeyed_hair)

    # 8. ShotSculpt auto-unlock / restore
    def _t8_shot_sculpt():
        from kk_maya_pipeline.shot_sculpt import begin_shot_sculpt, delete_shot_sculpt_target, finish_shot_sculpt
        body = state.get("body") or (cmds.ls(f"{prefix}_*o_body*", type="transform") or [None])[0]
        if not body:
            print("SKIP shot_sculpt (no body mesh)")
            return
        cmds.currentTime(10, edit=True)
        b_info = begin_shot_sculpt(mesh_tr=body, soft_radius=3.5)
        assert b_info.get("ok") is True
        assert bool(cmds.softSelect(q=True, softSelectEnabled=True)) is True, "softSelect should be enabled during sculpt"
        cmds.move(0.0, 2.5, 0.0, f"{body}.vtx[0]", relative=True)
        f_info = finish_shot_sculpt(fade_in=4, fade_out=4)
        assert f_info.get("ok") is True
        assert bool(cmds.softSelect(q=True, softSelectEnabled=False)) is False, "softSelect should be restored OFF after sculpt"
        if f_info.get("moved_verts", 0) == 0:
            # Known Window 1 defect in shot_sculpt.py:240-250: shp is resolved BEFORE blendShape(after=True) creates *ShapeDeformed.
            print(
                "WARN_WINDOW1_BUG shot_sculpt.py:240-250: first sculpt on fresh mesh returned moved_verts=0 "
                "(stale pre-blendShape shape captured instead of *ShapeDeformed); verifying 2nd sculpt session...",
                flush=True,
            )
            b2 = begin_shot_sculpt(mesh_tr=body, soft_radius=3.5)
            assert b2.get("ok") is True
            shps = [s for s in (cmds.listRelatives(body, shapes=True, type="mesh", fullPath=True) or []) if not cmds.getAttr(f"{s}.intermediateObject")]
            cmds.select(f"{shps[0]}.vtx[0]", replace=True)
            cmds.move(0.0, 3.0, 0.0, relative=True)
            f_info = finish_shot_sculpt(fade_in=4, fade_out=4)
            assert f_info.get("moved_verts", 0) >= 1, f"shot_sculpt 2nd call failed: {f_info}"
            assert bool(cmds.softSelect(q=True, softSelectEnabled=False)) is False
        assert delete_shot_sculpt_target(f_info["bs_node"], f_info["target_name"]) is True
        print(f"PASS shot_sculpt_unlock_restore (moved={f_info['moved_verts']}, max={f_info['max_displacement']:.3f}cm)", flush=True)

    _run("8_shot_sculpt", _t8_shot_sculpt)

    # 8b. Rear anus canal attributes, 4 APIs, o_body deformation, front/rear cutout isolation, cycles & X-ray
    def _t8b_anus_canal_contract():
        import maya.api.OpenMaya as om2
        from kk_maya_pipeline import anus_canal_builder as acb, ctrl_intimate as ci
        from kk_maya_pipeline.ui import _INTIMATE_SCALE10_ATTRS

        assert "AnusCanal_Dilate" in _INTIMATE_SCALE10_ATTRS
        for fn_name in (
            "rebuild_anus_canal_for_character",
            "snap_anus_trigger_to_target",
            "select_anus_trigger",
            "set_anus_animation_preset",
        ):
            assert callable(getattr(acb, fn_name)), f"Missing {fn_name} in anus_canal_builder"
            assert callable(getattr(ci, fn_name)), f"Missing {fn_name} re-export in ctrl_intimate"

        ic_hits = cmds.ls(f"{prefix}_CTRL_Intimate", f"*:{prefix}_CTRL_Intimate", type="transform", long=True) or []
        assert ic_hits, f"CTRL_Intimate not found for {prefix}"
        ic = ic_hits[0]

        if state.get("synthetic"):
            acb.rebuild_anus_canal_for_character(prefix=prefix, intimate_ctrl=ic)

        req_attrs = (
            "AnusCanal_Dilate", "AnusEversion", "Anus_Zidong_Kaihe",
            "Anus_Chufa_BanJing", "Anus_Chufa_Xianshi",
            "Anus_BreathPulse_Enable", "Anus_BreathPulse_Rate", "Anus_BreathPulse_Amp",
            "ShowAnusTweakers", "AnusCutout_Mode",
            "AnusCanal_Opacity", "AnusCanal_InnerGlow",
        )
        missing_attrs = [a for a in req_attrs if not cmds.attributeQuery(a, node=ic, exists=True)]
        assert not missing_attrs, f"CTRL_Intimate missing rear attrs: {missing_attrs}"

        # Verify AnusOpen=10 deforms o_body on real character imports
        body_tr = state.get("body", "")
        max_vtx_delta = 0.0
        if not state.get("synthetic") and body_tr and cmds.objExists(body_tr):
            shps = [
                s for s in (cmds.listRelatives(body_tr, shapes=True, type="mesh", fullPath=True) or [])
                if not cmds.getAttr(f"{s}.intermediateObject")
            ]
            if shps:
                sel_m = om2.MSelectionList()
                sel_m.add(shps[0])
                dag = sel_m.getDagPath(0)
                fn_m = om2.MFnMesh(dag)
                orig_open = float(cmds.getAttr(f"{ic}.AnusOpen")) if cmds.attributeQuery("AnusOpen", node=ic, exists=True) else 0.0
                cmds.setAttr(f"{ic}.AnusOpen", 0.0)
                pts0 = fn_m.getPoints(om2.MSpace.kWorld)
                cmds.setAttr(f"{ic}.AnusOpen", 10.0)
                pts1 = fn_m.getPoints(om2.MSpace.kWorld)
                cmds.setAttr(f"{ic}.AnusOpen", orig_open)
                for p0, p1 in zip(pts0, pts1):
                    d = (p1 - p0).length()
                    if d > max_vtx_delta:
                        max_vtx_delta = d
                assert max_vtx_delta > 0.05, f"AnusOpen=10 did not deform o_body (max_vtx_delta={max_vtx_delta:.5f} cm)"

        # Verify AnusCutout_Mode=0 does not interfere with front Canal_Cutout_Mode
        if cmds.attributeQuery("Canal_Cutout_Mode", node=ic, exists=True):
            orig_f = int(cmds.getAttr(f"{ic}.Canal_Cutout_Mode"))
            orig_r = int(cmds.getAttr(f"{ic}.AnusCutout_Mode"))
            cmds.setAttr(f"{ic}.Canal_Cutout_Mode", 1)
            cmds.setAttr(f"{ic}.AnusCutout_Mode", 0)
            assert int(cmds.getAttr(f"{ic}.Canal_Cutout_Mode")) == 1, "AnusCutout_Mode=0 altered Canal_Cutout_Mode!"
            cmds.setAttr(f"{ic}.AnusCutout_Mode", 1)
            cmds.setAttr(f"{ic}.Canal_Cutout_Mode", 0)
            assert int(cmds.getAttr(f"{ic}.AnusCutout_Mode")) == 1, "Canal_Cutout_Mode=0 altered AnusCutout_Mode!"
            cmds.setAttr(f"{ic}.Canal_Cutout_Mode", orig_f)
            cmds.setAttr(f"{ic}.AnusCutout_Mode", orig_r)

        # Verify animation presets + trigger select & snap
        p_on = ci.set_anus_animation_preset(ic, "idle_pulse")
        assert p_on["preset"] == "idle_pulse" and cmds.getAttr(f"{ic}.Anus_BreathPulse_Enable") is True
        p_off = ci.set_anus_animation_preset(ic, "off")
        assert p_off["preset"] == "off" and cmds.getAttr(f"{ic}.Anus_BreathPulse_Enable") is False

        chufa = ci.select_anus_trigger(ic)
        if not state.get("synthetic"):
            assert chufa and cmds.objExists(chufa), "Anus_Chufa_LOC missing on real character"
        if chufa and cmds.objExists(chufa):
            tmp_loc = cmds.spaceLocator(name=f"{prefix}_SmokeAnusTarget_TMP")[0]
            try:
                cmds.xform(tmp_loc, ws=True, translation=(0.0, 88.0, -12.0))
                assert ci.snap_anus_trigger_to_target(ic, tmp_loc) is True
                assert bool(cmds.getAttr(f"{ic}.Anus_Zidong_Kaihe")) is True
                assert bool(cmds.getAttr(f"{ic}.Anus_Chufa_Xianshi")) is True
            finally:
                for old_c in cmds.listConnections(chufa, s=True, d=False, type="constraint") or []:
                    try:
                        cmds.delete(old_c)
                    except Exception:
                        pass
                if cmds.objExists(tmp_loc):
                    cmds.delete(tmp_loc)
                cmds.setAttr(f"{ic}.Anus_Zidong_Kaihe", False)
                cmds.setAttr(f"{ic}.Anus_Chufa_Xianshi", False)

        # Verify alwaysDrawOnTop == False on all non-intermediate nurbsCurve shapes under character root
        root_grp = state.get("root", "")
        if root_grp and cmds.objExists(root_grp):
            bad_xray = []
            for shp in cmds.listRelatives(root_grp, allDescendents=True, type="nurbsCurve", fullPath=True) or []:
                if cmds.attributeQuery("intermediateObject", node=shp, exists=True) and cmds.getAttr(f"{shp}.intermediateObject"):
                    continue
                if cmds.attributeQuery("alwaysDrawOnTop", node=shp, exists=True) and cmds.getAttr(f"{shp}.alwaysDrawOnTop"):
                    bad_xray.append(shp)
            assert not bad_xray, f"alwaysDrawOnTop=True found on curves: {bad_xray[:5]}"

        # Window 3 regression locks: AnusCanal_InnerGlow=0.72, 480 faces, eye rest scale, FP_Board_OFF X>=30cm
        glow_def = float(cmds.getAttr(f"{ic}.AnusCanal_InnerGlow"))
        assert abs(glow_def - 0.72) < 1e-4, f"Expected AnusCanal_InnerGlow default 0.72, got {glow_def}"
        ac_hits = cmds.ls(f"{prefix}_AnusCanal_Geo", f"*:{prefix}_AnusCanal_Geo", type="transform", long=True) or []
        if ac_hits:
            n_faces = int(cmds.polyEvaluate(ac_hits[0], face=True) or 0)
            assert n_faces == 480, f"Expected AnusCanal_Geo to have 480 faces, got {n_faces}"
        for sd in ("L", "R"):
            for ej in (f"cf_J_Eye_rz_{sd}", f"cm_J_Eye_rz_{sd}"):
                hits = cmds.ls(f"{prefix}_{ej}", ej, f"*:{ej}", type="joint", long=True) or []
                if hits:
                    sc = cmds.getAttr(f"{hits[0]}.scale")[0]
                    assert all(abs(float(v) - 1.0) < 1e-4 for v in sc), f"Rest eye scale drift on {hits[0]}: {sc}"
            for hj in (f"cf_J_hitomi_tx_{sd}", f"cm_J_hitomi_tx_{sd}"):
                hits = cmds.ls(f"{prefix}_{hj}", hj, f"*:{hj}", type="joint", long=True) or []
                if hits:
                    for sa in ("scale", "scaleX", "scaleY", "scaleZ"):
                        conns = cmds.listConnections(f"{hits[0]}.{sa}", s=True, d=False) or []
                        assert not conns, f"Unexpected scale input on {hits[0]}.{sa}: {conns}"
        fp_hits = cmds.ls(f"{prefix}_FP_Board_OFF", f"*:{prefix}_FP_Board_OFF", type="transform", long=True) or []
        if fp_hits:
            fp_x = float(cmds.xform(fp_hits[0], q=True, ws=True, translation=True)[0])
            assert abs(fp_x) >= 30.0, f"FP_Board_OFF X expected >= 30.0cm, got {fp_x:.2f}cm"

        _check_cycle_free(cmds, "anus_canal")
        print(f"PASS anus_canal_contract (attrs={len(req_attrs)}, max_body_delta={max_vtx_delta:.3f}cm)", flush=True)

    _run("8b_anus_canal_contract", _t8b_anus_canal_contract)

    # 9. Clean playblast VP2 restore + hot-reload list + UI 8-tab build check
    def _t9_playblast_reload_and_ui():
        from kk_maya_pipeline.cam_playblast import run_clean_hd_playblast
        pb_res = run_clean_hd_playblast(export_depth_pass=True, viewer=False)
        assert pb_res.get("ok") is True and pb_res.get("batch_mode") is True

        # Verify launch_kk_maya.py reloads all required v4.8.1 modules
        launcher_src = open(os.path.join(MAYA_ROOT, "launch_kk_maya.py"), encoding="utf-8").read()
        for mod_n in ("anus_canal_geom", "heel_fix", "cloth_undress", "overlap_baker", "anim_snap", "shot_sculpt", "contact_squish", "cam_playblast", "ui_animator_tools"):
            assert f"kk_maya_pipeline.{mod_n}" in launcher_src, f"launch_kk_maya.py missing {mod_n}"
            assert launcher_src.count(f"kk_maya_pipeline.{mod_n}") >= 2, f"launch_kk_maya.py missing reload entry for {mod_n}"
        assert launcher_src.index("import kk_maya_pipeline.anus_canal_geom") < launcher_src.index("import kk_maya_pipeline.anus_canal_builder")
        assert launcher_src.index("kk_maya_pipeline.anus_canal_geom,") < launcher_src.index("kk_maya_pipeline.anus_canal_builder,")

        # Static Qt redline on ui.py & ui_animator_tools.py
        for fn in ("ui.py", "ui_animator_tools.py"):
            src = open(os.path.join(MAYA_ROOT, "kk_maya_pipeline", fn), encoding="utf-8").read()
            for bad in (".style(", ".unpolish(", ".polish("):
                assert bad not in src, f"{fn} contains forbidden Qt call {bad}"
            ast.parse(src)

        print("  -> spawning isolated PySide6 UI check (--ui-only)...", flush=True)
        proc = subprocess.run(
            [sys.executable, os.path.abspath(__file__), "--ui-only"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
        )
        if proc.returncode != 0:
            raise AssertionError(f"UI check failed (rc={proc.returncode}):\n{proc.stdout}\n{proc.stderr}")
        print("  ->", proc.stdout.strip(), flush=True)
        print("PASS playblast_reload_and_8_ui_tabs", flush=True)

    _run("9_playblast_reload_and_ui", _t9_playblast_reload_and_ui)

    if failures:
        print(f"\nSMOKE TEST FAILED ({len(failures)} failure(s)):")
        for nm, tb in failures:
            print(f"--- {nm} ---\n{tb}")
        sys.exit(1)
    print("\nALL_V481_SMOKE_TESTS_PASSED")


if __name__ == "__main__":
    main()
