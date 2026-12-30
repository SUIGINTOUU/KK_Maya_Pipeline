"""Lightweight 5-point headless verification for v5.1 Wave 1 (Heel Studio + Tail Cleanup).

Uses read-only real high-heel pack:
    F:\\KK\\KKGAME\\Export_Maya\\20261231_045338_晴_霆光_清光虔愿\\kk_maya_manifest.json
"""
from __future__ import annotations

import math
import os
import sys
import tempfile
from types import SimpleNamespace

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAYA_PKG_ROOT = os.path.join(REPO_ROOT, "maya")
if MAYA_PKG_ROOT not in sys.path:
    sys.path.insert(0, MAYA_PKG_ROOT)

import maya.standalone
maya.standalone.initialize(name="python")

import maya.api.OpenMaya as om2
import maya.cmds as cmds


MANIFEST_PATH = r"F:\KK\KKGAME\Export_Maya\20261231_045338_晴_霆光_清光虔愿\kk_maya_manifest.json"
TARGET_JOINTS = (
    "cf_j_hips", "cf_j_spine03", "cf_j_head",
    "cf_j_arm00_L", "cf_j_forearm01_L", "cf_j_hand_L",
    "cf_j_arm00_R", "cf_j_forearm01_R", "cf_j_hand_R",
    "cf_j_leg01_L", "cf_j_leg03_L", "cf_j_foot_L",
    "cf_j_leg01_R", "cf_j_leg03_R", "cf_j_foot_R",
)


def _euler_to_quat(rx_deg: float, ry_deg: float, rz_deg: float) -> list[float]:
    eu = om2.MEulerRotation(math.radians(rx_deg), math.radians(ry_deg), math.radians(rz_deg), om2.MEulerRotation.kXYZ)
    q = eu.asQuaternion()
    return [round(float(q.x), 6), round(float(q.y), 6), round(float(q.z), 6), round(float(q.w), 6)]


def _rot_err_deg(m1: om2.MMatrix, m2: om2.MMatrix) -> float:
    def _ortho(m: om2.MMatrix) -> om2.MMatrix:
        rows = [om2.MVector(m[r * 4], m[r * 4 + 1], m[r * 4 + 2]).normal() for r in range(3)]
        return om2.MMatrix([
            rows[0].x, rows[0].y, rows[0].z, 0.0,
            rows[1].x, rows[1].y, rows[1].z, 0.0,
            rows[2].x, rows[2].y, rows[2].z, 0.0,
            0.0, 0.0, 0.0, 1.0,
        ])
    rel = _ortho(m1) * _ortho(m2).inverse()
    tr = max(-1.0, min(3.0, float(rel[0] + rel[5] + rel[10])))
    return math.degrees(math.acos(max(-1.0, min(1.0, (tr - 1.0) * 0.5))))


def _sample_joints_ws(ns_prefix: str) -> dict[str, tuple[om2.MVector, om2.MMatrix]]:
    ns = ns_prefix.rsplit(":", 1)[0] if ":" in ns_prefix else ""
    out = {}
    for jn in TARGET_JOINTS:
        cand = f"{ns}:{jn}" if ns else jn
        hits = cmds.ls(cand, type="joint", long=True) or []
        if hits:
            m = om2.MMatrix(cmds.xform(hits[0], q=True, ws=True, matrix=True))
            out[jn] = (om2.MVector(m[12], m[13], m[14]), m)
    return out


def _joint_ws_mat(ns_prefix: str, jname: str) -> om2.MMatrix:
    ns = ns_prefix.rsplit(":", 1)[0] if ":" in ns_prefix else ""
    cand = f"{ns}:{jname}" if ns else jname
    return om2.MMatrix(cmds.xform(cand, q=True, ws=True, matrix=True))


def _make_nontpose_clip() -> dict:
    delta_rot = {
        "cf_j_hips": _euler_to_quat(4.0, 18.0, -3.0),
        "cf_j_spine03": _euler_to_quat(6.0, 12.0, 4.0),
        "cf_j_head": _euler_to_quat(10.0, -15.0, -6.0),
        "cf_j_arm00_L": _euler_to_quat(-15.0, 25.0, 42.0),
        "cf_j_forearm01_L": _euler_to_quat(0.0, -55.0, 0.0),
        "cf_j_thigh00_L": _euler_to_quat(-48.0, 12.0, 8.0),
        "cf_j_leg01_L": _euler_to_quat(68.0, 0.0, 0.0),
        "cf_j_thigh00_R": _euler_to_quat(-12.0, -6.0, -5.0),
        "cf_j_leg01_R": _euler_to_quat(18.0, 0.0, 0.0),
    }
    return {
        "kind": "anim",
        "name": "Wave1ResetClip",
        "data": {"format": "kk_maya_anim_v1", "fps": 30.0, "frames": [{"deltaRot": delta_rot, "hipsDeltaNorm": [0.02, -0.04, 0.03]}]},
    }


def _check_single_foot_independence(pref: str) -> tuple[float, float, float]:
    ha_l0 = float(cmds.getAttr(f"{pref}_heelAdapt_L.rotateX"))
    tt_l0 = float(cmds.getAttr(f"{pref}_toeTapDrv_L.rotateX"))
    ha_r0 = float(cmds.getAttr(f"{pref}_heelAdapt_R.rotateX"))
    tt_r0 = float(cmds.getAttr(f"{pref}_toeTapDrv_R.rotateX"))
    foot_l0 = _joint_ws_mat(pref, "cf_j_foot_L")
    toes_l0 = _joint_ws_mat(pref, "cf_j_toes_L")
    foot_r0 = _joint_ws_mat(pref, "cf_j_foot_R")
    toes_r0 = _joint_ws_mat(pref, "cf_j_toes_R")

    cmds.setAttr(f"{pref}_IKLeg_L.HeelPitchOffset", 15.0)
    cmds.setAttr(f"{pref}_IKLeg_L.ToeCounterOffset", -10.0)

    d_ha_l = float(cmds.getAttr(f"{pref}_heelAdapt_L.rotateX")) - ha_l0
    d_tt_l = float(cmds.getAttr(f"{pref}_toeTapDrv_L.rotateX")) - tt_l0
    d_ha_r = float(cmds.getAttr(f"{pref}_heelAdapt_R.rotateX")) - ha_r0
    d_tt_r = float(cmds.getAttr(f"{pref}_toeTapDrv_R.rotateX")) - tt_r0

    foot_l_err = abs(_rot_err_deg(foot_l0, _joint_ws_mat(pref, "cf_j_foot_L")) - 15.0)
    toes_l_err = abs(_rot_err_deg(toes_l0, _joint_ws_mat(pref, "cf_j_toes_L")) - 10.0)
    right_drift = max(
        _rot_err_deg(foot_r0, _joint_ws_mat(pref, "cf_j_foot_R")),
        _rot_err_deg(toes_r0, _joint_ws_mat(pref, "cf_j_toes_R")),
    )

    assert abs(d_ha_l - 15.0) < 1e-4 and foot_l_err < 0.05, f"Left heelPitch delta mismatch: {d_ha_l}, {foot_l_err}"
    assert abs(d_tt_l - (-10.0)) < 1e-4 and toes_l_err < 0.05, f"Left toeCounter delta mismatch: {d_tt_l}, {toes_l_err}"
    assert abs(d_ha_r) < 1e-5 and abs(d_tt_r) < 1e-5 and right_drift < 0.001, f"Right foot drifted: {d_ha_r}, {d_tt_r}, {right_drift}"
    for tr_a in ("tx", "ty", "tz", "rx", "ry", "rz"):
        assert abs(cmds.getAttr(f"{pref}_IKLeg_L.{tr_a}")) < 1e-6, f"IKLeg_L.{tr_a} polluted"
    assert len(cmds.cycleCheck(all=True) or []) == 0, "Single-foot offset introduced DG cycles"
    cmds.setAttr(f"{pref}_IKLeg_L.HeelPitchOffset", 0.0)
    cmds.setAttr(f"{pref}_IKLeg_L.ToeCounterOffset", 0.0)
    return d_ha_l, d_tt_l, right_drift


def _check_quick_buttons(pref: str, base_lift: float, base_pitch: float, base_toe: float) -> None:
    from kk_maya_pipeline.heel_fix import flatten_high_heel, restore_high_heel_baseline

    flatten_high_heel(pref)
    for a in ("HeelHeightOffset", "HeelPitch", "HeelToeCounter"):
        assert abs(cmds.getAttr(f"{pref}_Main.{a}")) < 1e-5, f"flatten failed on Main.{a}"
    for sd in ("L", "R"):
        for a in ("HeelPitchOffset", "ToeCounterOffset"):
            assert abs(cmds.getAttr(f"{pref}_IKLeg_{sd}.{a}")) < 1e-5, f"flatten failed on IKLeg_{sd}.{a}"
    assert abs(cmds.getAttr(f"{pref}_Main_HeelLift_GRP.translateY")) < 1e-5, "Main_HeelLift_GRP.ty != 0 after flatten"
    for ring in ("Main", "Main_Mid", "Main_Inner"):
        assert abs(cmds.getAttr(f"{pref}_{ring}.translateY")) < 1e-5

    cmds.setAttr(f"{pref}_IKLeg_R.HeelPitchOffset", 9.0)
    cmds.setAttr(f"{pref}_IKLeg_R.ToeCounterOffset", -5.0)
    restore_high_heel_baseline(pref)
    assert abs(cmds.getAttr(f"{pref}_Main.HeelHeightOffset") - base_lift) < 1e-3
    assert abs(cmds.getAttr(f"{pref}_Main.HeelPitch") - base_pitch) < 1e-2
    assert abs(cmds.getAttr(f"{pref}_Main.HeelToeCounter") - base_toe) < 1e-2
    assert abs(cmds.getAttr(f"{pref}_Main_HeelLift_GRP.translateY") - base_lift) < 1e-3
    for sd in ("L", "R"):
        for a in ("HeelPitchOffset", "ToeCounterOffset"):
            assert abs(cmds.getAttr(f"{pref}_IKLeg_{sd}.{a}")) < 1e-5
    for ring in ("Main", "Main_Mid", "Main_Inner"):
        assert abs(cmds.getAttr(f"{pref}_{ring}.translateY")) < 1e-5
    assert len(cmds.cycleCheck(all=True) or []) == 0


def _check_pose_and_reset(pref: str, base_lift: float, base_pitch: float, base_toe: float, label: str) -> tuple[float, float]:
    from kk_maya_pipeline.pose_library import apply_animation_clip, reset_character_to_tpose

    cmds.currentTime(25, edit=True)
    rest_ws = _sample_joints_ws(pref)
    cmds.setAttr(f"{pref}_IKLeg_L.HeelPitchOffset", 15.0)
    cmds.setAttr(f"{pref}_IKLeg_L.ToeCounterOffset", -10.0)
    cmds.setAttr(f"{pref}_IKLeg_R.HeelPitchOffset", -8.0)
    cmds.setAttr(f"{pref}_IKLeg_R.ToeCounterOffset", 6.0)
    apply_animation_clip(pref, _make_nontpose_clip(), scope="full", use_override_layer=True, layer_name=f"OV_{label}")

    cnt = reset_character_to_tpose(pref, scope="full")
    assert cnt > 0, f"[{label}] reset_character_to_tpose returned 0"
    cmds.currentTime(25, edit=True)
    post_ws = _sample_joints_ws(pref)

    max_pos, max_rot = 0.0, 0.0
    for jn in TARGET_JOINTS:
        pe = float((rest_ws[jn][0] - post_ws[jn][0]).length())
        re = _rot_err_deg(rest_ws[jn][1], post_ws[jn][1])
        max_pos = max(max_pos, pe)
        max_rot = max(max_rot, re)
        assert pe < 0.1, f"[{label}] {jn} pos_err={pe:.4f}cm >= 0.1cm"
        assert re < 0.5, f"[{label}] {jn} rot_err={re:.4f}deg >= 0.5deg"

    for sd in ("L", "R"):
        for a in ("HeelPitchOffset", "ToeCounterOffset"):
            assert abs(cmds.getAttr(f"{pref}_IKLeg_{sd}.{a}")) < 1e-5, f"[{label}] IKLeg_{sd}.{a} not zeroed"
    assert abs(cmds.getAttr(f"{pref}_Main.HeelHeightOffset") - base_lift) < 1e-3
    assert abs(cmds.getAttr(f"{pref}_Main.HeelPitch") - base_pitch) < 1e-2
    assert abs(cmds.getAttr(f"{pref}_Main.HeelToeCounter") - base_toe) < 1e-2
    assert abs(cmds.getAttr(f"{pref}_Main_HeelLift_GRP.translateY") - base_lift) < 1e-3
    for ring in ("Main", "Main_Mid", "Main_Inner"):
        assert abs(cmds.getAttr(f"{pref}_{ring}.translateY")) < 1e-5
    assert len(cmds.cycleCheck(all=True) or []) == 0
    return max_pos, max_rot


def main() -> int:
    from kk_maya_pipeline.importer import ImportOptions, import_character
    from kk_maya_pipeline.heel_fix import read_root_heel_baseline
    from kk_maya_pipeline.ui import KKMayaPipelineDialog

    assert ImportOptions().rig_mode == "adv_style", "ImportOptions.rig_mode default must be adv_style"
    cmds.file(new=True, force=True)
    res = import_character(
        MANIFEST_PATH,
        options=ImportOptions(build_physics=False, build_vp2_outlines=False, auto_fix_high_heels=True),
        log_cb=lambda _m: None,
    )
    prefix = res.prefix
    assert prefix, "Import failed: empty prefix"

    # 1) Default import
    for sd in ("L", "R"):
        assert abs(cmds.getAttr(f"{prefix}_IKLeg_{sd}.HeelPitchOffset")) < 1e-6
        assert abs(cmds.getAttr(f"{prefix}_IKLeg_{sd}.ToeCounterOffset")) < 1e-6
    for ring in ("Main", "Main_Mid", "Main_Inner"):
        assert abs(cmds.getAttr(f"{prefix}_{ring}.translateY")) < 1e-5
    base_lift = float(cmds.getAttr(f"{prefix}_Main.HeelHeightOffset"))
    base_pitch = float(cmds.getAttr(f"{prefix}_Main.HeelPitch"))
    base_toe = float(cmds.getAttr(f"{prefix}_Main.HeelToeCounter"))
    assert abs(float(cmds.getAttr(f"{prefix}_Main_HeelLift_GRP.translateY")) - base_lift) < 1e-4 and abs(base_lift) > 0.0
    assert read_root_heel_baseline(prefix)["recorded"] is True
    assert len(cmds.cycleCheck(all=True) or []) == 0
    print(f"[PASS 1] DefaultImport: lift={base_lift:.2f}cm, pitch={base_pitch:+.2f}deg, toe={base_toe:+.2f}deg, 3rings_ty=0.0, cycles=0")

    # 2) Single-foot independence
    d_ha_l, d_tt_l, right_drift = _check_single_foot_independence(prefix)
    print(f"[PASS 2] SingleFoot: dHeelAdapt_L={d_ha_l:+.2f}deg, dToeTap_L={d_tt_l:+.2f}deg, right_drift={right_drift:.6f}deg, cycles=0")

    # 3) Quick buttons
    _check_quick_buttons(prefix, base_lift, base_pitch, base_toe)
    print(f"[PASS 3] QuickButtons: flatten=0.0/0.0, restore={base_lift:.2f}cm/{base_pitch:+.2f}deg/{base_toe:+.2f}deg, cycles=0")

    # 4) Pose + Reset T-Pose
    max_pos, max_rot = _check_pose_and_reset(prefix, base_lift, base_pitch, base_toe, "Single")
    print(f"[PASS 4] ResetTPose: offsets=0.0, max_pos_err={max_pos:.4f}cm, max_rot_err={max_rot:.4f}deg, cycles=0")

    # 5) Dual Reference CharA: / CharB:
    tmp_ma = os.path.join(tempfile.gettempdir(), "kk_v51_wave1_ref.ma")
    cmds.file(rename=tmp_ma)
    cmds.file(save=True, type="mayaAscii", force=True)
    try:
        cmds.file(new=True, force=True)
        cmds.file(tmp_ma, reference=True, namespace="CharA")
        cmds.file(tmp_ma, reference=True, namespace="CharB")
        char_a = f"CharA:{prefix}"
        char_b = f"CharB:{prefix}"

        dlg_stub = SimpleNamespace(_active_char_prefix=lambda: None)
        cmds.select(f"{char_a}_IKLeg_L", replace=True)
        assert KKMayaPipelineDialog._resolve_heel_target_prefix(dlg_stub) == char_a
        cmds.select(f"{char_b}_IKLeg_R", replace=True)
        assert KKMayaPipelineDialog._resolve_heel_target_prefix(dlg_stub) == char_b

        ref_ha, ref_tt, ref_drift = _check_single_foot_independence(char_a)
        _check_quick_buttons(char_a, base_lift, base_pitch, base_toe)
        ref_pos, ref_rot = _check_pose_and_reset(char_a, base_lift, base_pitch, base_toe, "CharA")
        assert len(cmds.cycleCheck(all=True) or []) == 0
        print(f"[PASS 5] DualRef(CharA:): dHeel={ref_ha:+.2f}deg, dToe={ref_tt:+.2f}deg, right_drift={ref_drift:.6f}deg, reset_err={ref_pos:.4f}cm/{ref_rot:.4f}deg, cycles=0")
    finally:
        try:
            os.remove(tmp_ma)
        except Exception:
            pass

    print("ALL_5_CHECKS_PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
