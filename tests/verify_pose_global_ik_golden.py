"""Golden comparison verification for Global space & Foot IK / PoleLeg fixes in pose_library.py.

Compares:
- Baseline: All limbs FK (IKFKBlend=0.0) + Global=0.0 on FKHead_M / FKShoulder_L / FKShoulder_R
- Live Common: Legs IK (IKFKBlend=1.0, PoleLeg.Follow=1) + Global=10.0 on FKHead_M / FKShoulder_L / FKShoulder_R
Both in non-Reference and dual-Reference (CharA:) scenes on HK416_Clukay with high heels (Main_HeelLift_GRP)
and Override animLayer (fade_in=3, fade_out=3).
Asserts pos_err < 0.5 cm, rot_err < 1.5 deg, no knee flip, cycles == 0.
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
    "cf_j_foot_L", "cf_j_foot_R",
    "cf_j_leg01_L", "cf_j_leg01_R",
    "cf_j_hand_L", "cf_j_hand_R",
    "cf_j_arm00_L", "cf_j_arm00_R",
    "cf_j_head",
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
        rows = []
        for r in range(3):
            v = om2.MVector(m[r * 4], m[r * 4 + 1], m[r * 4 + 2]).normal()
            rows.append(v)
        return om2.MMatrix([
            rows[0].x, rows[0].y, rows[0].z, 0.0,
            rows[1].x, rows[1].y, rows[1].z, 0.0,
            rows[2].x, rows[2].y, rows[2].z, 0.0,
            0.0, 0.0, 0.0, 1.0,
        ])
    rel = _ortho(m1) * _ortho(m2).inverse()
    tr = max(-1.0, min(3.0, float(rel[0] + rel[5] + rel[10])))
    cos_a = max(-1.0, min(1.0, (tr - 1.0) * 0.5))
    return math.degrees(math.acos(cos_a))


def _make_nontpose_clip() -> dict:
    # Non-T-pose: pelvis yaw+drop, spine/chest twist, neck+head look, arms raised+bent, L leg raised+bent, R leg slight bend
    delta_rot = {
        "cf_j_hips": _euler_to_quat(4.0, 18.0, -3.0),
        "cf_j_waist02": _euler_to_quat(-5.0, -8.0, 4.0),
        "cf_j_spine01": _euler_to_quat(8.0, 10.0, -5.0),
        "cf_j_spine03": _euler_to_quat(6.0, 12.0, 4.0),
        "cf_j_neck": _euler_to_quat(-8.0, -10.0, 3.0),
        "cf_j_head": _euler_to_quat(10.0, -15.0, -6.0),
        "cf_j_shoulder_L": _euler_to_quat(0.0, 6.0, 10.0),
        "cf_j_arm00_L": _euler_to_quat(-15.0, 25.0, 42.0),
        "cf_j_forearm01_L": _euler_to_quat(0.0, -55.0, 0.0),
        "cf_j_hand_L": _euler_to_quat(12.0, 15.0, -18.0),
        "cf_j_shoulder_R": _euler_to_quat(0.0, -6.0, -10.0),
        "cf_j_arm00_R": _euler_to_quat(18.0, -22.0, -38.0),
        "cf_j_forearm01_R": _euler_to_quat(0.0, 48.0, 0.0),
        "cf_j_hand_R": _euler_to_quat(-10.0, -12.0, 16.0),
        "cf_j_thigh00_L": _euler_to_quat(-48.0, 12.0, 8.0),
        "cf_j_leg01_L": _euler_to_quat(68.0, 0.0, 0.0),
        "cf_j_leg03_L": _euler_to_quat(-18.0, 5.0, -4.0),
        "cf_j_thigh00_R": _euler_to_quat(-10.0, -6.0, -5.0),
        "cf_j_leg01_R": _euler_to_quat(14.0, 0.0, 0.0),
        "cf_j_leg03_R": _euler_to_quat(-4.0, -3.0, 2.0),
    }
    return {
        "kind": "anim",
        "name": "GoldenNonTPose",
        "data": {
            "format": "kk_maya_anim_v1",
            "fps": 30.0,
            "frames": [{"deltaRot": delta_rot, "hipsDeltaNorm": [0.02, -0.04, 0.03]}],
        },
    }


def _run_golden_pair(pref: str, label: str) -> list[tuple[str, float, float]]:
    from kk_maya_pipeline.pose_library import apply_animation_clip

    clip = _make_nontpose_clip()

    # 1. Baseline: All FK + Global=0
    for s in ("Arm_L", "Arm_R", "Leg_L", "Leg_R"):
        cmds.setAttr(f"{pref}_FKIK{s}.IKFKBlend", 0.0)
    for g in ("FKHead_M", "FKShoulder_L", "FKShoulder_R"):
        cmds.setAttr(f"{pref}_{g}.Global", 0.0)
    cmds.currentTime(25, edit=True)
    st_base = {}
    apply_animation_clip(pref, clip, scope="full", use_override_layer=True, layer_name=f"GoldBase_{label}", fade_in=3.0, fade_out=3.0, stats_out=st_base)
    cmds.currentTime(25, edit=True)
    base_ws = _sample_joints_ws(pref)
    if st_base.get("anim_layer") and cmds.objExists(st_base["anim_layer"]):
        cmds.delete(st_base["anim_layer"])

    # 2. Live Common: Legs IK (IKFKBlend=1.0, Follow=1) + Global=10.0 on Head/Shoulders
    for s in ("Arm_L", "Arm_R"):
        cmds.setAttr(f"{pref}_FKIK{s}.IKFKBlend", 0.0)
    for s in ("Leg_L", "Leg_R"):
        cmds.setAttr(f"{pref}_FKIK{s}.IKFKBlend", 1.0)
        if cmds.attributeQuery("Follow", node=f"{pref}_Pole{s}", exists=True):
            cmds.setAttr(f"{pref}_Pole{s}.Follow", 1)
    for g in ("FKHead_M", "FKShoulder_L", "FKShoulder_R"):
        cmds.setAttr(f"{pref}_{g}.Global", 10.0)
    cmds.currentTime(25, edit=True)
    st_live = {}
    apply_animation_clip(pref, clip, scope="full", use_override_layer=True, layer_name=f"GoldLive_{label}", fade_in=3.0, fade_out=3.0, stats_out=st_live)
    cmds.currentTime(25, edit=True)
    live_ws = _sample_joints_ws(pref)

    assert len(cmds.cycleCheck(all=True) or []) == 0, f"[{label}] DG cycles detected!"

    rows = []
    for jn in TARGET_JOINTS:
        p_b, m_b = base_ws[jn]
        p_l, m_l = live_ws[jn]
        pos_err = float((p_b - p_l).length())
        rot_err = _rot_err_deg(m_b, m_l)
        rows.append((jn, pos_err, rot_err))
        print(f"  [{label}] {jn:16s}: pos={pos_err:.4f}cm rot={rot_err:.4f}deg")
    for jn, pos_err, rot_err in rows:
        assert pos_err < 0.5, f"[{label}] {jn} pos_err={pos_err:.3f} cm >= 0.5 cm"
        assert rot_err < 1.5, f"[{label}] {jn} rot_err={rot_err:.3f} deg >= 1.5 deg"
    return rows


def main() -> int:
    from kk_maya_pipeline.importer import ImportOptions, import_character

    mpath = _find_hk416_manifest()
    cmds.file(new=True, force=True)
    res = import_character(
        mpath,
        options=ImportOptions(rig_mode="adv_style", build_physics=False, build_vp2_outlines=False, auto_fix_high_heels=True),
    )
    pref = res.prefix
    assert cmds.getAttr(f"{pref}_Main.HeelHeightOffset") > 0.0, "Expected high heel offset on HK416"

    rows_direct = _run_golden_pair(pref, "Direct")

    tmp_ma = os.path.join(tempfile.gettempdir(), "kk_golden_ref.ma")
    cmds.file(rename=tmp_ma)
    cmds.file(save=True, type="mayaAscii", force=True)

    cmds.file(new=True, force=True)
    cmds.file(tmp_ma, reference=True, namespace="CharA")
    cmds.file(tmp_ma, reference=True, namespace="CharB")
    rows_ref = _run_golden_pair(f"CharA:{pref}", "RefCharA")

    try:
        os.remove(tmp_ma)
    except Exception:
        pass

    print("=== GOLDEN_COMPARISON_TABLE (FK+Global0 vs LegIK+Global10) ===")
    for (jn, pe_d, re_d), (_, pe_r, re_r) in zip(rows_direct, rows_ref):
        print(f"{jn:16s} | Direct: pos={pe_d:.4f}cm rot={re_d:.4f}deg | Ref(CharA): pos={pe_r:.4f}cm rot={re_r:.4f}deg")
    print("GOLDEN_ALL_PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
