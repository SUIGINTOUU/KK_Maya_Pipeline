"""Quantitative verification for full-mode Reset T-Pose (FK/IK/Pole/Roll/Override/HighHeel/Reference).

Scenario A: Legs IK (IKFKBlend=1.0) + Arms FK (IKFKBlend=0.0) + Global=10.0 + FootRoll/ToeTap/HeelPivot
            -> Apply Non-T-Pose on Override Layer -> reset_character_to_tpose(..., scope="auto")
Scenario B: Dual Reference (CharA:/CharB:), All 4 Limbs IK (IKFKBlend=1.0) + Global=10.0
            -> Apply Non-T-Pose on Override Layer at frame 25 -> reset_character_to_tpose("CharA:...", scope="full")

Asserts all 13 target joints pos_err < 0.1 cm, rot_err < 0.5 deg, IKFKBlend & Global preserved,
3 ground rings ty == 0.0, HeelHeightOffset/HeelPitch/Main_HeelLift_GRP unchanged, cycles == 0.
"""
from __future__ import annotations

import math
import os
import sys
import tempfile

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAYA_PKG_ROOT = os.path.join(REPO_ROOT, "maya")
if MAYA_PKG_ROOT not in sys.path:
    sys.path.insert(0, MAYA_PKG_ROOT)

import maya.standalone
maya.standalone.initialize(name="python")

import maya.api.OpenMaya as om2
import maya.cmds as cmds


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


def _find_hk416_manifest() -> str:
    root = r"F:\KK\KKGAME\Export_Maya"
    packs = sorted([d for d in os.listdir(root) if not d.startswith("_") and os.path.isfile(os.path.join(root, d, "kk_maya_manifest.json"))])
    pick = next((d for d in packs if "HK416" in d or "Clukay" in d), packs[0])
    return os.path.join(root, pick, "kk_maya_manifest.json")


def _sample_joints_ws(ns_prefix: str) -> dict[str, tuple[om2.MVector, om2.MMatrix]]:
    ns = ns_prefix.rsplit(":", 1)[0] if ":" in ns_prefix else ""
    out = {}
    for jn in TARGET_JOINTS:
        cand = f"{ns}:{jn}" if ns else jn
        hits = cmds.ls(cand, type="joint", long=True) or []
        if not hits:
            continue
        m = om2.MMatrix(cmds.xform(hits[0], q=True, ws=True, matrix=True))
        out[jn] = (om2.MVector(m[12], m[13], m[14]), m)
    return out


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


def _make_nontpose_clip() -> dict:
    delta_rot = {
        "cf_j_hips": _euler_to_quat(4.0, 18.0, -3.0),
        "cf_j_spine03": _euler_to_quat(6.0, 12.0, 4.0),
        "cf_j_head": _euler_to_quat(10.0, -15.0, -6.0),
        "cf_j_arm00_L": _euler_to_quat(-15.0, 25.0, 42.0),
        "cf_j_forearm01_L": _euler_to_quat(0.0, -55.0, 0.0),
        "cf_j_hand_L": _euler_to_quat(12.0, 15.0, -18.0),
        "cf_j_arm00_R": _euler_to_quat(18.0, -22.0, -38.0),
        "cf_j_forearm01_R": _euler_to_quat(0.0, 48.0, 0.0),
        "cf_j_thigh00_L": _euler_to_quat(-48.0, 12.0, 8.0),
        "cf_j_leg01_L": _euler_to_quat(68.0, 0.0, 0.0),
        "cf_j_thigh00_R": _euler_to_quat(-12.0, -6.0, -5.0),
        "cf_j_leg01_R": _euler_to_quat(18.0, 0.0, 0.0),
    }
    return {
        "kind": "anim",
        "name": "ResetTestClip",
        "data": {"format": "kk_maya_anim_v1", "fps": 30.0, "frames": [{"deltaRot": delta_rot, "hipsDeltaNorm": [0.02, -0.04, 0.03]}]},
    }


def _verify_scenario(pref: str, arm_ik: float, leg_ik: float, scope: str, label: str) -> tuple[float, float]:
    from kk_maya_pipeline.pose_library import apply_animation_clip, reset_character_to_tpose

    for s in ("Arm_L", "Arm_R"):
        cmds.setAttr(f"{pref}_FKIK{s}.IKFKBlend", arm_ik)
    for s in ("Leg_L", "Leg_R"):
        cmds.setAttr(f"{pref}_FKIK{s}.IKFKBlend", leg_ik)
    for g in ("FKHead_M", "FKShoulder_L", "FKShoulder_R"):
        cmds.setAttr(f"{pref}_{g}.Global", 10.0)

    cmds.currentTime(25, edit=True)
    rest_ws = _sample_joints_ws(pref)
    heel_off_0 = float(cmds.getAttr(f"{pref}_Main.HeelHeightOffset"))
    heel_pitch_0 = float(cmds.getAttr(f"{pref}_Main.HeelPitch"))
    lift_ty_0 = float(cmds.getAttr(f"{pref}_Main_HeelLift_GRP.translateY"))

    st_clip = {}
    apply_animation_clip(pref, _make_nontpose_clip(), scope="full", use_override_layer=True, layer_name=f"OV_{label}", fade_in=3.0, fade_out=3.0, stats_out=st_clip)
    cmds.setAttr(f"{pref}_IKLeg_L.FootRoll", 20.0)
    cmds.setAttr(f"{pref}_IKLeg_L.ToeTap", 15.0)
    cmds.setAttr(f"{pref}_IKLeg_L.HeelPivot", 10.0)

    st_rst = {}
    cnt = reset_character_to_tpose(pref, scope=scope, stats_out=st_rst)
    assert cnt > 0, f"[{label}] reset count == 0"
    cmds.currentTime(25, edit=True)
    post_ws = _sample_joints_ws(pref)

    max_pos = 0.0
    max_rot = 0.0
    for jn in TARGET_JOINTS:
        pe = float((rest_ws[jn][0] - post_ws[jn][0]).length())
        re = _rot_err_deg(rest_ws[jn][1], post_ws[jn][1])
        max_pos = max(max_pos, pe)
        max_rot = max(max_rot, re)
        assert pe < 0.1, f"[{label}] {jn} pos_err={pe:.4f}cm >= 0.1cm"
        assert re < 0.5, f"[{label}] {jn} rot_err={re:.4f}deg >= 0.5deg"

    for s in ("Arm_L", "Arm_R"):
        assert abs(cmds.getAttr(f"{pref}_FKIK{s}.IKFKBlend") - arm_ik) < 1e-5
    for s in ("Leg_L", "Leg_R"):
        assert abs(cmds.getAttr(f"{pref}_FKIK{s}.IKFKBlend") - leg_ik) < 1e-5
    for g in ("FKHead_M", "FKShoulder_L", "FKShoulder_R"):
        assert abs(cmds.getAttr(f"{pref}_{g}.Global") - 10.0) < 1e-5
    for fa in ("FootRoll", "ToeTap", "HeelPivot"):
        assert abs(cmds.getAttr(f"{pref}_IKLeg_L.{fa}")) < 1e-5
    for ring in ("Main", "Main_Mid", "Main_Inner"):
        assert abs(cmds.getAttr(f"{pref}_{ring}.translateY")) < 1e-5
    assert abs(cmds.getAttr(f"{pref}_Main.HeelHeightOffset") - heel_off_0) < 1e-5
    assert abs(cmds.getAttr(f"{pref}_Main.HeelPitch") - heel_pitch_0) < 1e-5
    assert abs(cmds.getAttr(f"{pref}_Main_HeelLift_GRP.translateY") - lift_ty_0) < 1e-5
    assert len(cmds.cycleCheck(all=True) or []) == 0
    print(f"[PASS] {label}: reset_cnt={cnt}, max_pos_err={max_pos:.5f}cm, max_rot_err={max_rot:.5f}deg, muted={len(st_rst.get('muted_layers', []))}, cycles=0")
    return max_pos, max_rot


def main() -> int:
    from kk_maya_pipeline.importer import ImportOptions, import_character

    cmds.file(new=True, force=True)
    res = import_character(
        _find_hk416_manifest(),
        options=ImportOptions(rig_mode="adv_style", build_physics=False, build_vp2_outlines=False, auto_fix_high_heels=True),
    )
    pref = res.prefix
    _verify_scenario(pref, arm_ik=0.0, leg_ik=1.0, scope="auto", label="ScenarioA_LegIK_ArmFK_Global10")

    tmp_ma = os.path.join(tempfile.gettempdir(), "kk_reset_tpose_ref.ma")
    cmds.file(rename=tmp_ma)
    cmds.file(save=True, type="mayaAscii", force=True)

    cmds.file(new=True, force=True)
    cmds.file(tmp_ma, reference=True, namespace="CharA")
    cmds.file(tmp_ma, reference=True, namespace="CharB")
    _verify_scenario(f"CharA:{pref}", arm_ik=1.0, leg_ik=1.0, scope="full", label="ScenarioB_RefCharA_AllIK_Global10")

    try:
        os.remove(tmp_ma)
    except Exception:
        pass
    print("RESET_TPOSE_ALL_PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
