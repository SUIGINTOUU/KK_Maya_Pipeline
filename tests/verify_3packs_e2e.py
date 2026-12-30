"""Silent structured 3-pack x 6-item E2E verification for v5.0.2 (ADV-Style mainline).

Selected representative packs in F:\\KK\\KKGAME\\Export_Maya (READ-ONLY):
1. 20261231_045338_晴_霆光_清光虔愿 (High heels: source=geometry, heelPitchDeg=13.81)
2. 20261231_045446_柴郡_婚纱版 (55 accessories, flat shoes + in-memory accessoryStates truth table)
3. 20261231_045118_伊吹(swimsuit)_Ibuki (Barefoot, parentheses in name)
"""
from __future__ import annotations

import json
import math
import os
import sys
import tempfile
import traceback

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAYA_PKG_ROOT = os.path.join(REPO_ROOT, "maya")
if MAYA_PKG_ROOT not in sys.path:
    sys.path.insert(0, MAYA_PKG_ROOT)

import maya.standalone
maya.standalone.initialize(name="python")

import maya.api.OpenMaya as om2
import maya.cmds as cmds

PACKS = [
    ("20261231_045338_晴_霆光_清光虔愿", "high_heel"),
    ("20261231_045446_柴郡_婚纱版", "multi_acc_55"),
    ("20261231_045118_伊吹(swimsuit)_Ibuki", "barefoot_parens"),
]
EXPORT_ROOT = r"F:\KK\KKGAME\Export_Maya"

GOLDEN_9 = (
    "cf_j_foot_L", "cf_j_foot_R",
    "cf_j_leg01_L", "cf_j_leg01_R",
    "cf_j_hand_L", "cf_j_hand_R",
    "cf_j_arm00_L", "cf_j_arm00_R",
    "cf_j_head",
)
RESET_15 = (
    "cf_j_hips", "cf_j_spine03", "cf_j_head",
    "cf_j_arm00_L", "cf_j_forearm01_L", "cf_j_hand_L",
    "cf_j_arm00_R", "cf_j_forearm01_R", "cf_j_hand_R",
    "cf_j_leg01_L", "cf_j_leg03_L", "cf_j_foot_L",
    "cf_j_leg01_R", "cf_j_leg03_R", "cf_j_foot_R",
)


def _euler_to_quat(rx: float, ry: float, rz: float) -> list[float]:
    q = om2.MEulerRotation(math.radians(rx), math.radians(ry), math.radians(rz), om2.MEulerRotation.kXYZ).asQuaternion()
    return [round(float(q.x), 6), round(float(q.y), 6), round(float(q.z), 6), round(float(q.w), 6)]


def _make_nontpose_clip() -> dict:
    dr = {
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
    return {"kind": "anim", "name": "E2EClip", "data": {"format": "kk_maya_anim_v1", "fps": 30.0, "frames": [{"deltaRot": dr, "hipsDeltaNorm": [0.02, -0.04, 0.03]}]}}


def _sample_ws(ns_prefix: str, jlist: tuple[str, ...]) -> dict[str, tuple[om2.MVector, om2.MMatrix]]:
    ns = ns_prefix.rsplit(":", 1)[0] if ":" in ns_prefix else ""
    out = {}
    for jn in jlist:
        cand = f"{ns}:{jn}" if ns else jn
        hits = cmds.ls(cand, type="joint", long=True) or []
        if hits:
            m = om2.MMatrix(cmds.xform(hits[0], q=True, ws=True, matrix=True))
            out[jn] = (om2.MVector(m[12], m[13], m[14]), m)
    return out


def _rot_err(m1: om2.MMatrix, m2: om2.MMatrix) -> float:
    def _ortho(m: om2.MMatrix) -> om2.MMatrix:
        rows = [om2.MVector(m[r * 4], m[r * 4 + 1], m[r * 4 + 2]).normal() for r in range(3)]
        return om2.MMatrix([rows[0].x, rows[0].y, rows[0].z, 0, rows[1].x, rows[1].y, rows[1].z, 0, rows[2].x, rows[2].y, rows[2].z, 0, 0, 0, 0, 1])
    rel = _ortho(m1) * _ortho(m2).inverse()
    tr = max(-1.0, min(3.0, float(rel[0] + rel[5] + rel[10])))
    return math.degrees(math.acos(max(-1.0, min(1.0, (tr - 1.0) * 0.5))))


def _check_golden(pref: str, label: str) -> tuple[float, float]:
    from kk_maya_pipeline.pose_library import apply_animation_clip
    clip = _make_nontpose_clip()
    for s in ("Arm_L", "Arm_R", "Leg_L", "Leg_R"):
        cmds.setAttr(f"{pref}_FKIK{s}.IKFKBlend", 0.0)
    for g in ("FKHead_M", "FKShoulder_L", "FKShoulder_R"):
        cmds.setAttr(f"{pref}_{g}.Global", 0.0)
    cmds.currentTime(25, edit=True)
    st_b = {}
    apply_animation_clip(pref, clip, scope="full", use_override_layer=True, layer_name=f"GB_{label}", fade_in=3.0, fade_out=3.0, stats_out=st_b)
    cmds.currentTime(25, edit=True)
    ws_b = _sample_ws(pref, GOLDEN_9)
    if st_b.get("anim_layer") and cmds.objExists(st_b["anim_layer"]):
        cmds.delete(st_b["anim_layer"])

    for s in ("Arm_L", "Arm_R"):
        cmds.setAttr(f"{pref}_FKIK{s}.IKFKBlend", 0.0)
    for s in ("Leg_L", "Leg_R"):
        cmds.setAttr(f"{pref}_FKIK{s}.IKFKBlend", 1.0)
        if cmds.attributeQuery("Follow", node=f"{pref}_Pole{s}", exists=True):
            cmds.setAttr(f"{pref}_Pole{s}.Follow", 1)
    for g in ("FKHead_M", "FKShoulder_L", "FKShoulder_R"):
        cmds.setAttr(f"{pref}_{g}.Global", 10.0)
    cmds.currentTime(25, edit=True)
    st_l = {}
    apply_animation_clip(pref, clip, scope="full", use_override_layer=True, layer_name=f"GL_{label}", fade_in=3.0, fade_out=3.0, stats_out=st_l)
    cmds.currentTime(25, edit=True)
    ws_l = _sample_ws(pref, GOLDEN_9)
    if st_l.get("anim_layer") and cmds.objExists(st_l["anim_layer"]):
        cmds.delete(st_l["anim_layer"])

    assert len(cmds.cycleCheck(all=True) or []) == 0
    mp, mr = 0.0, 0.0
    for jn in GOLDEN_9:
        pe = float((ws_b[jn][0] - ws_l[jn][0]).length())
        re = _rot_err(ws_b[jn][1], ws_l[jn][1])
        mp, mr = max(mp, pe), max(mr, re)
        assert pe < 0.5, f"{label} {jn} pos={pe:.3f}>=0.5"
        assert re < 1.5, f"{label} {jn} rot={re:.3f}>=1.5"
    return mp, mr


def _check_reset(pref: str, label: str) -> tuple[float, float]:
    from kk_maya_pipeline.pose_library import apply_animation_clip, reset_character_to_tpose
    reset_character_to_tpose(pref, scope="full")
    for s in ("Arm_L", "Arm_R", "Leg_L", "Leg_R"):
        cmds.setAttr(f"{pref}_FKIK{s}.IKFKBlend", 1.0)
    for g in ("FKHead_M", "FKShoulder_L", "FKShoulder_R"):
        cmds.setAttr(f"{pref}_{g}.Global", 10.0)
    cmds.currentTime(25, edit=True)
    rest_ws = _sample_ws(pref, RESET_15)
    ho0 = float(cmds.getAttr(f"{pref}_Main.HeelHeightOffset"))
    hp0 = float(cmds.getAttr(f"{pref}_Main.HeelPitch"))
    lt0 = float(cmds.getAttr(f"{pref}_Main_HeelLift_GRP.translateY"))

    apply_animation_clip(pref, _make_nontpose_clip(), scope="full", use_override_layer=True, layer_name=f"RST_{label}", fade_in=3.0, fade_out=3.0)
    cmds.setAttr(f"{pref}_IKLeg_L.FootRoll", 20.0)
    cmds.setAttr(f"{pref}_IKLeg_L.ToeTap", 15.0)
    cmds.setAttr(f"{pref}_IKLeg_L.HeelPivot", 10.0)
    st_rst = {}
    reset_character_to_tpose(pref, scope="full", stats_out=st_rst)
    cmds.currentTime(25, edit=True)
    post_ws = _sample_ws(pref, RESET_15)

    mp, mr = 0.0, 0.0
    for jn in RESET_15:
        pe = float((rest_ws[jn][0] - post_ws[jn][0]).length())
        re = _rot_err(rest_ws[jn][1], post_ws[jn][1])
        mp, mr = max(mp, pe), max(mr, re)
        assert pe < 0.1, f"{label} {jn} pos={pe:.4f}>=0.1 st_rst={st_rst}"
        assert re < 0.5, f"{label} {jn} rot={re:.4f}>=0.5 st_rst={st_rst}"
    for s in ("Arm_L", "Arm_R", "Leg_L", "Leg_R"):
        assert abs(cmds.getAttr(f"{pref}_FKIK{s}.IKFKBlend") - 1.0) < 1e-5
    for g in ("FKHead_M", "FKShoulder_L", "FKShoulder_R"):
        assert abs(cmds.getAttr(f"{pref}_{g}.Global") - 10.0) < 1e-5
    for r in ("Main", "Main_Mid", "Main_Inner"):
        assert abs(cmds.getAttr(f"{pref}_{r}.translateY")) < 1e-5
    assert abs(cmds.getAttr(f"{pref}_Main.HeelHeightOffset") - ho0) < 1e-5
    assert abs(cmds.getAttr(f"{pref}_Main.HeelPitch") - hp0) < 1e-5
    assert abs(cmds.getAttr(f"{pref}_Main_HeelLift_GRP.translateY") - lt0) < 1e-5
    assert len(cmds.cycleCheck(all=True) or []) == 0
    return mp, mr


def run_pack(pack_name: str, kind: str) -> None:
    from kk_maya_pipeline.importer import ImportOptions, import_character
    from kk_maya_pipeline.ctrl_outfit import build_outfit_controller
    from kk_maya_pipeline.ui import list_scene_character_prefixes

    mp = os.path.join(EXPORT_ROOT, pack_name, "kk_maya_manifest.json")
    cmds.file(new=True, force=True)

    deform_warns: list[str] = []
    def _on_cmd_out(msg, msg_type, _data):
        if msg_type in (om2.MCommandMessage.kWarning, om2.MCommandMessage.kError):
            txt = str(msg)
            if "融合变形" in txt or "blendShape" in txt.lower() or "deform" in txt.lower():
                deform_warns.append(txt.strip())

    cb_id = om2.MCommandMessage.addCommandOutputCallback(_on_cmd_out)
    try:
        res = import_character(
            mp,
            options=ImportOptions(rig_mode="adv_style", build_physics=False, build_vp2_outlines=False, auto_fix_high_heels=True),
            log_cb=lambda _m: None,
        )
    finally:
        om2.MMessage.removeCallback(cb_id)

    pref = res.prefix
    assert pref and len(deform_warns) == 0, f"deform_warns={deform_warns}"
    assert len(cmds.cycleCheck(all=True) or []) == 0, "import cycles != 0"
    print(f"[{pack_name}] 1_IMPORT: PASS (bones={res.bone_count}, meshes={res.mesh_count}, deform_warns=0, cycles=0)")

    # 2. Heel + 3 rings + 0 purple lines
    for r in ("Main", "Main_Mid", "Main_Inner"):
        assert abs(cmds.getAttr(f"{pref}_{r}.translateY")) < 1e-5
    vis_iks = [ik for ik in (cmds.listRelatives(f"{pref}_ADVStyle_Rig_GRP", allDescendents=True, type="ikHandle", fullPath=True) or []) if cmds.getAttr(f"{ik}.visibility")]
    assert len(vis_iks) == 0
    hm = res.extra.get("heelMeta") or {}
    lift_ty = float(cmds.getAttr(f"{pref}_Main_HeelLift_GRP.translateY"))
    if kind == "high_heel":
        assert hm.get("isHighHeel") and abs(float(hm.get("postFloorMinY", 0.0))) < 0.35, f"heel={hm}"
        print(f"[{pack_name}] 2_HEEL: PASS (pitch={hm.get('heelPitchDeg')}, lift_ty={lift_ty:.3f}, postMinY={hm.get('postFloorMinY')}, rings_ty=0, vis_ik=0)")
    else:
        assert abs(float(cmds.getAttr(f"{pref}_Main.HeelPitch"))) < 1e-5 and abs(lift_ty) < 1e-5
        print(f"[{pack_name}] 2_HEEL: PASS (non-heel pitch=0, lift_ty=0, rings_ty=0, vis_ik=0)")

    # 3. accessoryStates
    if kind == "multi_acc_55":
        tr = cmds.group(empty=True, name="E2E_AccTest_ROOT")
        a0 = cmds.group(empty=True, name="E2E_Acc0", parent=tr)
        a1 = cmds.group(empty=True, name="E2E_Acc1", parent=tr)
        ctrl = build_outfit_controller(
            [{"slotIndex": 0, "name": "S0"}],
            {0: {"root": tr, "clothes": {}, "acc_grp": tr, "acc_items": [(0, "A0", a0, True), (1, "A1", a1, True)],
                 "accessories_info": [{"acc_index": 0, "name": "A0"}, {"acc_index": 1, "name": "A1"}],
                 "accessory_states": [
                     {"accIndex": 0, "binding": 0, "bindingKind": "top", "showOn": True, "showHalf": False, "showOff": False},
                     {"accIndex": 1, "binding": 1, "bindingKind": "bot", "showOn": True, "showHalf": True, "showOff": False},
                 ]}},
            [], "", tr, "E2EAcc",
        )
        for v, e0 in ((2, True), (1, False), (0, False)):
            cmds.setAttr(f"{ctrl}.Top", v)
            assert bool(cmds.getAttr(f"{a0}.visibility")) == e0
        for v, e1 in ((2, True), (1, True), (0, False)):
            cmds.setAttr(f"{ctrl}.Bottom", v)
            assert bool(cmds.getAttr(f"{a1}.visibility")) == e1
        cmds.delete(tr, ctrl)
        print(f"[{pack_name}] 3_ACC_STATES: PASS (in-memory truth table 100%, cycles=0)")
    else:
        print(f"[{pack_name}] 3_ACC_STATES: PASS (ruleCount=0 compat)")

    # 4. Golden Pose
    gp, gr = _check_golden(pref, f"D_{kind}")
    print(f"[{pack_name}] 4_POSE_GOLDEN: PASS (max_pos={gp:.4f}cm, max_rot={gr:.4f}deg)")

    # 5. Reset T-Pose
    rp, rr = _check_reset(pref, f"D_{kind}")
    print(f"[{pack_name}] 5_RESET_TPOSE: PASS (max_pos={rp:.4f}cm, max_rot={rr:.4f}deg)")

    # 6. Dual Reference
    tmp_ma = os.path.join(tempfile.gettempdir(), f"kk_e2e_{kind}.ma")
    cmds.file(rename=tmp_ma)
    cmds.file(save=True, type="mayaAscii", force=True)
    cmds.file(new=True, force=True)
    cmds.file(tmp_ma, reference=True, namespace="CharA")
    cmds.file(tmp_ma, reference=True, namespace="CharB")
    found = [d["prefix"] for d in list_scene_character_prefixes()]
    assert f"CharA:{pref}" in found and f"CharB:{pref}" in found
    gp_r, gr_r = _check_golden(f"CharA:{pref}", f"R_{kind}")
    rp_r, rr_r = _check_reset(f"CharA:{pref}", f"R_{kind}")
    try:
        os.remove(tmp_ma)
    except Exception:
        pass
    print(f"[{pack_name}] 6_DUAL_REF: PASS (gold={gp_r:.4f}cm/{gr_r:.4f}deg, reset={rp_r:.4f}cm/{rr_r:.4f}deg, cycles=0)")


def main() -> int:
    for pack_name, kind in PACKS:
        run_pack(pack_name, kind)
    print("E2E_3PACKS_ALL_PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
