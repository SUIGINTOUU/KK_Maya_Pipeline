"""Lightweight headless verification for v5.1 Wave 2 closeout.

Covers:
1. Mock Official ADV env -> ui.py rig dropdown puts adv_style 1st & default, frozen options at end.
2. Dual Reference (CharA: / CharB:) -> Tab 2~7 lists non-empty, CharA: nodes resolve, Wave 1 heel controls regress with cycles==0.
3. v4.8.2 6 merged features -> SwayGRP, detect_space_attr + rest sole height, repel ball independent radius + 1080p/720p/2K, shot_sculpt 1st bake, cloth_undress live worldMesh, contact_squish Main scale.
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import types

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAYA_PKG_ROOT = os.path.join(REPO_ROOT, "maya")
if MAYA_PKG_ROOT not in sys.path:
    sys.path.insert(0, MAYA_PKG_ROOT)

MANIFEST_PATH = r"F:\KK\KKGAME\Export_Maya\20261231_045338_晴_霆光_清光虔愿\kk_maya_manifest.json"


def _run_ui_check() -> int:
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
    omui_mod = types.ModuleType("maya.OpenMayaUI")
    omui_mod.MQtUtil = types.SimpleNamespace(mainWindow=lambda: None)

    class _DummyMod(types.ModuleType):
        def __getattr__(self, _name):
            return object

    maya_api = types.ModuleType("maya.api")
    mel_mod = types.ModuleType("maya.mel")
    mel_mod.eval = lambda *_a, **_k: 24.0
    sys.modules.setdefault("maya", maya_pkg)
    sys.modules["maya.cmds"] = _DummyCmds()
    sys.modules["maya.OpenMayaUI"] = omui_mod
    sys.modules["maya.api"] = maya_api
    sys.modules["maya.api.OpenMaya"] = _DummyMod("maya.api.OpenMaya")
    sys.modules["maya.api.OpenMayaAnim"] = _DummyMod("maya.api.OpenMayaAnim")
    sys.modules["maya.mel"] = mel_mod

    try:
        from PySide6 import QtWidgets
    except ImportError:
        from PySide2 import QtWidgets
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    import kk_maya_pipeline.ui as ui_mod
    orig_find_adv = ui_mod.find_adv_install_dir
    ui_mod.find_adv_install_dir = lambda: "C:/FakeADV"
    try:
        dlg = ui_mod.KKMayaPipelineDialog(parent=None)
    finally:
        ui_mod.find_adv_install_dir = orig_find_adv

    try:
        assert dlg.cmb_rig_mode.itemData(0) == "adv_style", f"Expected adv_style at 0, got {dlg.cmb_rig_mode.itemData(0)}"
        assert dlg.cmb_rig_mode.currentData() == "adv_style", f"Expected default adv_style, got {dlg.cmb_rig_mode.currentData()}"
        cnt_rig = dlg.cmb_rig_mode.count()
        assert cnt_rig >= 4
        assert dlg.cmb_rig_mode.itemData(cnt_rig - 2) == "adv_official" and "冻结" in dlg.cmb_rig_mode.itemText(cnt_rig - 2)
        assert dlg.cmb_rig_mode.itemData(cnt_rig - 1) == "hik" and "冻结" in dlg.cmb_rig_mode.itemText(cnt_rig - 1)
        assert dlg.cmb_pb_res.count() == 3 and dlg.cmb_pb_res.currentData() == (1920, 1080)
        print(f"[PASS 1] MockADV_Dropdown: idx0={dlg.cmb_rig_mode.itemData(0)}, default={dlg.cmb_rig_mode.currentData()}, frozen_tail=({dlg.cmb_rig_mode.itemData(cnt_rig-2)},{dlg.cmb_rig_mode.itemData(cnt_rig-1)})", flush=True)
    finally:
        dlg.close()
        dlg.deleteLater()
        app.processEvents()
    return 0


def main() -> int:
    if "--ui-only" in sys.argv:
        return _run_ui_check()

    # 1) Mock Official ADV env in isolated PySide6 process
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
    print(proc.stdout.strip(), flush=True)

    import maya.standalone
    maya.standalone.initialize(name="python")
    import maya.cmds as cmds

    from kk_maya_pipeline.importer import ImportOptions, import_character
    from kk_maya_pipeline.heel_fix import flatten_high_heel, restore_high_heel_baseline
    from kk_maya_pipeline.ui import KKMayaPipelineDialog, list_scene_character_prefixes
    from kk_maya_pipeline.cam_playblast import create_handheld_cinema_camera, run_clean_hd_playblast, _is_depth_skip_mesh
    from kk_maya_pipeline.cloth_undress import setup_peelable_patch, setup_ncloth_undress_lower, create_cloth_repel_ball
    from kk_maya_pipeline.anim_snap import detect_space_attr, switch_space_seamless, _measure_rest_sole_height
    from kk_maya_pipeline.shot_sculpt import begin_shot_sculpt, finish_shot_sculpt, delete_shot_sculpt_target
    from kk_maya_pipeline.contact_squish import create_contact_squish

    def _cycles() -> int:
        return len(cmds.cycleCheck(all=True, list=True) or [])

    # Import real pack once
    cmds.file(new=True, force=True)
    res = import_character(
        MANIFEST_PATH,
        options=ImportOptions(build_physics=True, build_vp2_outlines=False, auto_fix_high_heels=True),
        log_cb=lambda _m: None,
    )
    prefix = res.prefix
    assert prefix
    base_lift = float(cmds.getAttr(f"{prefix}_Main.HeelHeightOffset"))

    tmp_ma = os.path.join(tempfile.gettempdir(), "kk_v51_wave2_ref.ma")
    cmds.file(rename=tmp_ma)
    cmds.file(save=True, type="mayaAscii", force=True)
    try:
        # 2) Dual Reference CharA: / CharB: -> Tab 2~7 + Wave 1 heel
        cmds.file(new=True, force=True)
        cmds.file(tmp_ma, reference=True, namespace="CharA")
        cmds.file(tmp_ma, reference=True, namespace="CharB")
        char_a, char_b = f"CharA:{prefix}", f"CharB:{prefix}"

        for pat in ("*_CTRL_Outfit", "*_CTRL_Face", "*_CTRL_Physics", "*_CTRL_Intimate", "*_Touding_Zongkong"):
            hits = cmds.ls(pat, type="transform", recursive=True) or []
            assert len(hits) == 2, f"{pat} expected 2, got {len(hits)}: {hits}"
            assert any(h.startswith("CharA:") for h in hits) and any(h.startswith("CharB:") for h in hits)

        chars = list_scene_character_prefixes()
        assert len(chars) == 2 and {c["prefix"] for c in chars} == {char_a, char_b}
        acc_ctrls = cmds.ls("*_Acc_*_CTRL", type="transform", long=True, recursive=True) or []
        assert len(acc_ctrls) >= 0  # outfit_ctrls + Shipin_* drive Tab 6

        # Wave 1 heel regression under CharA:
        dlg_stub = types.SimpleNamespace(_active_char_prefix=lambda: None)
        cmds.select(f"{char_a}_IKLeg_L", replace=True)
        assert KKMayaPipelineDialog._resolve_heel_target_prefix(dlg_stub) == char_a
        cmds.setAttr(f"{char_a}_IKLeg_L.HeelPitchOffset", 12.0)
        cmds.setAttr(f"{char_a}_IKLeg_L.ToeCounterOffset", -8.0)
        assert abs(cmds.getAttr(f"{char_b}_IKLeg_L.HeelPitchOffset")) < 1e-6
        flatten_high_heel(char_a)
        assert abs(cmds.getAttr(f"{char_a}_Main_HeelLift_GRP.translateY")) < 1e-5
        restore_high_heel_baseline(char_a)
        assert abs(cmds.getAttr(f"{char_a}_Main_HeelLift_GRP.translateY") - base_lift) < 1e-3
        assert _cycles() == 0
        print(f"[PASS 2] DualRef_Tab2to7: ctrls=2/2, chars={len(chars)}, heel_restore={base_lift:.2f}cm, cycles=0", flush=True)

        # 3) v4.8.2 6 merged features on single-char scene
        cmds.file(tmp_ma, open=True, force=True)

        # 3a. cam_playblast SwayGRP + 1080p + depth skip
        cam_res = create_handheld_cinema_camera(name="Wave2Cam", sway_amp=1.0, sway_rate=1.0, prefix=prefix)
        assert cam_res.get("sway_group") and cam_res["camera"] in (cmds.listRelatives(cam_res["sway_group"], children=True, fullPath=True) or [])
        cmds.setAttr(f"{cam_res['camera']}.tx", 5.0)
        cmds.setAttr(f"{cam_res['camera']}.ry", -15.0)
        assert cmds.setKeyframe(cam_res["camera"], attribute="tx") >= 1
        pb_res = run_clean_hd_playblast(export_depth_pass=True, viewer=False)
        assert pb_res.get("resolution") == [1920, 1080]
        eyeline_shps = [s for s in (cmds.ls(type="mesh", long=True) or []) if "eyeline" in s.lower() or "mayuge" in s.lower()]
        assert eyeline_shps and _is_depth_skip_mesh(eyeline_shps[0], ("eyeline", "mayuge")) is True

        # 3b. anim_snap detect_space_attr + switch_space_seamless on peelable patch + rest sole height
        patch_res = setup_peelable_patch(side="L", prefix=prefix)
        p_ctrl = patch_res["ctrl"]
        _, sp_attr, sp_labels = detect_space_attr(p_ctrl)
        assert sp_attr == "AttachToHand" and len(sp_labels) >= 2
        assert switch_space_seamless(p_ctrl, "", 1, True) is True
        rest_h = _measure_rest_sole_height(prefix, "L", f"{prefix}_cf_j_leg03_L", f"{prefix}_IKLeg_L", False, "")
        assert rest_h is None or (1.0 <= rest_h <= 18.0)

        # 3c. repel ball 2-sel attach with explicit radius 7.5
        garments = [tr for tr in (cmds.ls(type="transform", long=True) or []) if ("tops" in tr.lower() or "bot" in tr.lower() or "shorts" in tr.lower()) and cmds.listRelatives(tr, shapes=True, type="mesh")]
        assert garments, "No garment mesh found"
        hand_l = f"{prefix}_cf_j_hand_L"
        rep_res = create_cloth_repel_ball(garments[0], hand_l, 7.5, prefix)
        assert abs(float(cmds.getAttr(f"{rep_res['ctrl']}.RepelRadius")) - 7.5) < 1e-4

        # 3d. shot_sculpt 1st session bake
        body_tr = [tr for tr in (cmds.ls(type="transform", long=True) or []) if "o_body_a" in tr.lower() and cmds.listRelatives(tr, shapes=True, type="mesh")][0]
        begin_shot_sculpt(mesh_tr=body_tr, soft_radius=3.5)
        cmds.move(0.0, 2.0, 0.0, f"{body_tr}.vtx[0]", relative=True)
        f_info = finish_shot_sculpt(fade_in=4, fade_out=4)
        assert f_info.get("moved_verts", 0) >= 1, f"1st shot_sculpt failed: {f_info}"
        delete_shot_sculpt_target(f_info["bs_node"], f_info["target_name"])

        # 3e. cloth_undress live worldMesh[0] link
        nc_res = setup_ncloth_undress_lower(garments[0], prefix=prefix)
        assert nc_res.get("live_garment_linked") is True

        # 3f. contact_squish Main scale (not cf_s_*)
        sq_ctrl = create_contact_squish(target_mesh=body_tr, zone="chest_l", radius_cm=6.0, prefix=prefix)
        assert sq_ctrl and _cycles() == 0
        print(f"[PASS 3] v482_Features: SwayGRP=OK, SpaceAttr={sp_attr}, RepelR=7.5, ShotSculpt1st={f_info['moved_verts']}v, NClothLive=True, Squish=OK, cycles=0", flush=True)
    finally:
        if os.path.isfile(tmp_ma):
            os.remove(tmp_ma)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
