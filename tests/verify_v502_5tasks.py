"""Quantitative verification for v5.0.2 5 merged tasks in a single headless mayapy process.

Tests:
1. Mock heelMeta (Stiletto: heelPitchDeg=22.0, toeCounterDeg=-15.0) + heel_fix.py:
   - Main/Main_Mid/Main_Inner ty == 0.0
   - Main_HeelLift_GRP.ty > 0.0
   - abs(postFloorMinY) < 0.25
   - Main.HeelPitch == 22.0, Main.HeelToeCounter == -15.0, toeTapDrv_L.rx == -15.0
   - cycles == 0, visible ikHandles == 0
   - enable=False reverts cleanly; legacy heel_meta=None backward-compat
2. Mock accessoryStates + CTRL_Outfit:
   - Acc0 bound to top (On=True, Half=False, Off=False)
   - Acc1 bound to bot (On=True, Half=True, Off=False)
   - Toggle Top/Bottom 2/1/0 -> exact visibility truth table, cycles == 0
3. Dual Reference (CharA / CharB) + State-Aware Keying + Override AnimLayer:
   - Save imported char to temp .ma, reference twice as CharA & CharB
   - Set non-default IK/FK + Global states on CharA, cursor=25
   - apply_animation_clip(..., use_override_layer=True, fade_in=3, fade_out=3, thin_tolerance=0.05, euler_filter=True)
   - Assert IKFKBlend & Global preserved, override animLayer created, start_frame==25.0,
     IK limb keyed on IK ctrl, FK limb keyed on FK ctrl, layer weight fade curves exist, cycles==0
4. Tab 7 Reference character detection + explicit error reporting:
   - list_scene_character_prefixes() finds both CharA:<prefix> & CharB:<prefix>
   - _report_tab7_error surfaces error message to log & lbl_pose_status (never swallowed)
"""
from __future__ import annotations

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

import maya.cmds as cmds


def _find_manifest() -> str:
    export_root = r"F:\KK\KKGAME\Export_Maya"
    for name in sorted(os.listdir(export_root)):
        if name.startswith("_"):
            continue
        cand = os.path.join(export_root, name, "kk_maya_manifest.json")
        if os.path.isfile(cand):
            return cand
    raise RuntimeError("No test export manifest found in F:\\KK\\KKGAME\\Export_Maya")


def main() -> int:
    from kk_maya_pipeline.importer import ImportOptions, import_character
    from kk_maya_pipeline.heel_fix import apply_high_heel_grounding
    from kk_maya_pipeline.ctrl_outfit import build_outfit_controller
    from kk_maya_pipeline.pose_library import apply_animation_clip
    from kk_maya_pipeline.ui import KKMayaPipelineDialog, list_scene_character_prefixes

    manifest_path = _find_manifest()
    print(f"[verify] Using manifest: {manifest_path}")
    cmds.file(new=True, force=True)
    res = import_character(
        manifest_path,
        options=ImportOptions(rig_mode="adv_style", build_physics=False, build_vp2_outlines=False, auto_fix_high_heels=False),
    )
    prefix = res.prefix
    assert prefix, "Import failed: empty prefix"
    assert len(cmds.cycleCheck(all=True) or []) == 0, "Initial import has DG cycles"

    # -------------------------------------------------------------------------
    # Task 1 & 3: Mock Stiletto heelMeta + heel_fix.py
    # -------------------------------------------------------------------------
    mock_heel = {
        "hasShoes": True,
        "shoeName": "TestStiletto",
        "isHighHeel": True,
        "source": "stiletto",
        "heelPitchDeg": 22.0,
        "toeCounterDeg": -15.0,
    }
    h_on = apply_high_heel_grounding(prefix, enable=True, heel_meta=mock_heel)
    assert h_on["ok"] and h_on["enabled"], f"heel_fix enable failed: {h_on}"
    for ring in (f"{prefix}_Main", f"{prefix}_Main_Mid", f"{prefix}_Main_Inner"):
        ty = cmds.getAttr(f"{ring}.translateY")
        assert abs(ty) < 1e-5, f"{ring}.translateY must be 0.0, got {ty}"
    lift_grp = f"{prefix}_Main_HeelLift_GRP"
    assert cmds.getAttr(f"{lift_grp}.translateY") > 0.0, "Main_HeelLift_GRP.translateY must be > 0"
    assert abs(cmds.getAttr(f"{prefix}_Main.HeelPitch") - 22.0) < 1e-4
    assert abs(cmds.getAttr(f"{prefix}_Main.HeelToeCounter") - (-15.0)) < 1e-4
    assert abs(cmds.getAttr(f"{prefix}_toeTapDrv_L.rotateX") - (-15.0)) < 1e-4
    assert abs(h_on.get("postFloorMinY", 0.0)) < 0.25, f"postFloorMinY not grounded: {h_on}"
    vis_iks = [
        ik for ik in (cmds.listRelatives(f"{prefix}_ADVStyle_Rig_GRP", allDescendents=True, type="ikHandle", fullPath=True) or [])
        if cmds.getAttr(f"{ik}.visibility")
    ]
    assert len(vis_iks) == 0, f"Visible ikHandles remain: {vis_iks}"
    assert len(cmds.cycleCheck(all=True) or []) == 0, "heel_fix introduced DG cycles"

    h_off = apply_high_heel_grounding(prefix, enable=False)
    assert not h_off["enabled"]
    assert abs(cmds.getAttr(f"{prefix}_Main.HeelPitch")) < 1e-5
    assert abs(cmds.getAttr(f"{prefix}_Main.HeelToeCounter")) < 1e-5
    assert abs(cmds.getAttr(f"{prefix}_Main.HeelHeightOffset")) < 1e-5
    # Legacy fallback (heel_meta=None)
    apply_high_heel_grounding(prefix, enable=True, heel_meta=None)
    print("[PASS] Task 1 & 3: Stiletto heelMeta + 3 rings Y=0 + HeelLift_GRP + toeCounterDeg + 0 purple ikHandles")

    # -------------------------------------------------------------------------
    # Task 2: Mock accessoryStates + CTRL_Outfit
    # -------------------------------------------------------------------------
    test_root = cmds.group(empty=True, name="AccStateTest_ROOT")
    acc0_grp = cmds.group(empty=True, name="AccStateTest_Acc0", parent=test_root)
    acc1_grp = cmds.group(empty=True, name="AccStateTest_Acc1", parent=test_root)
    slot_groups = {
        0: {
            "root": test_root,
            "clothes": {},
            "acc_grp": test_root,
            "acc_items": [(0, "Acc0", acc0_grp, True), (1, "Acc1", acc1_grp, True)],
            "accessories_info": [
                {"acc_index": 0, "name": "Acc0", "semantic_type": "accessory", "is_hair_like": False},
                {"acc_index": 1, "name": "Acc1", "semantic_type": "accessory", "is_hair_like": False},
            ],
            "accessory_states": [
                {"accIndex": 0, "binding": 0, "bindingKind": "top", "showOn": True, "showHalf": False, "showOff": False},
                {"accIndex": 1, "binding": 1, "bindingKind": "bot", "showOn": True, "showHalf": True, "showOff": False},
            ],
        }
    }
    ctrl_acc = build_outfit_controller(
        outfits_meta=[{"slotIndex": 0, "name": "TestSlot"}],
        outfit_slot_groups=slot_groups,
        body_shaders=[],
        base_dir="",
        root_group=test_root,
        prefix="AccStateTest",
    )
    assert ctrl_acc and cmds.objExists(ctrl_acc)
    for top_v, exp0 in ((2, True), (1, False), (0, False)):
        cmds.setAttr(f"{ctrl_acc}.Top", top_v)
        assert bool(cmds.getAttr(f"{acc0_grp}.visibility")) == exp0, f"Top={top_v} -> Acc0 expected {exp0}"
    for bot_v, exp1 in ((2, True), (1, True), (0, False)):
        cmds.setAttr(f"{ctrl_acc}.Bottom", bot_v)
        assert bool(cmds.getAttr(f"{acc1_grp}.visibility")) == exp1, f"Bottom={bot_v} -> Acc1 expected {exp1}"
    assert len(cmds.cycleCheck(all=True) or []) == 0, "accessoryStates introduced DG cycles"
    cmds.delete(test_root, ctrl_acc)
    print("[PASS] Task 2: accessoryStates condition/multiplyDivide wiring + cycles==0")

    # -------------------------------------------------------------------------
    # Task 4 & 5: Dual Reference + State-Aware Keying + Override Layer + Tab 7 UI
    # -------------------------------------------------------------------------
    tmp_ma = os.path.join(tempfile.gettempdir(), "kk_v502_ref_asset.ma")
    cmds.file(rename=tmp_ma)
    cmds.file(save=True, type="mayaAscii", force=True)

    cmds.file(new=True, force=True)
    cmds.file(tmp_ma, reference=True, namespace="CharA")
    cmds.file(tmp_ma, reference=True, namespace="CharB")
    assert len(cmds.cycleCheck(all=True) or []) == 0, "Dual Reference scene has DG cycles"

    char_a = f"CharA:{prefix}"
    char_b = f"CharB:{prefix}"
    found_prefs = [d["prefix"] for d in list_scene_character_prefixes()]
    assert char_a in found_prefs and char_b in found_prefs, f"Tab 7 missed Reference chars: {found_prefs}"

    # Non-default IK/FK + Global states on CharA
    cmds.setAttr(f"{char_a}_FKIKArm_L.IKFKBlend", 1.0)
    cmds.setAttr(f"{char_a}_FKIKArm_R.IKFKBlend", 0.0)
    cmds.setAttr(f"{char_a}_FKIKLeg_L.IKFKBlend", 1.0)
    cmds.setAttr(f"{char_a}_FKIKLeg_R.IKFKBlend", 0.0)
    cmds.setAttr(f"{char_a}_FKHead_M.Global", 10.0)
    cmds.setAttr(f"{char_a}_FKShoulder_R.Global", 5.0)
    cmds.currentTime(25, edit=True)

    mock_clip = {
        "kind": "anim",
        "name": "TestClip",
        "data": {
            "format": "kk_maya_anim_v1",
            "fps": 30.0,
            "frames": [
                {"deltaRot": {"cf_j_spine01": [0.05, 0.0, 0.0, 0.9987], "cf_j_arm00_L": [0.0, 0.2, 0.0, 0.9798], "cf_j_arm00_R": [0.0, -0.2, 0.0, 0.9798]}, "hipsDeltaNorm": [0.0, 0.0, 0.0]},
                {"deltaRot": {"cf_j_spine01": [0.10, 0.0, 0.0, 0.9950], "cf_j_arm00_L": [0.0, 0.3, 0.0, 0.9539], "cf_j_arm00_R": [0.0, -0.3, 0.0, 0.9539]}, "hipsDeltaNorm": [0.0, 0.01, 0.0]},
                {"deltaRot": {"cf_j_spine01": [0.05, 0.0, 0.0, 0.9987], "cf_j_arm00_L": [0.0, 0.2, 0.0, 0.9798], "cf_j_arm00_R": [0.0, -0.2, 0.0, 0.9798]}, "hipsDeltaNorm": [0.0, 0.0, 0.0]},
            ],
        },
    }
    st = {}
    fc = apply_animation_clip(
        char_a, mock_clip, scope="full", use_override_layer=True,
        fade_in=3.0, fade_out=3.0, thin_tolerance=0.05, euler_filter=True, stats_out=st,
    )
    assert fc == 3 and st["start_frame"] == 25.0, f"Unexpected clip stats: {st}"
    assert abs(cmds.getAttr(f"{char_a}_FKIKArm_L.IKFKBlend") - 1.0) < 1e-5
    assert abs(cmds.getAttr(f"{char_a}_FKIKArm_R.IKFKBlend") - 0.0) < 1e-5
    assert abs(cmds.getAttr(f"{char_a}_FKIKLeg_L.IKFKBlend") - 1.0) < 1e-5
    assert abs(cmds.getAttr(f"{char_a}_FKIKLeg_R.IKFKBlend") - 0.0) < 1e-5
    assert abs(cmds.getAttr(f"{char_a}_FKHead_M.Global") - 10.0) < 1e-5
    assert abs(cmds.getAttr(f"{char_a}_FKShoulder_R.Global") - 5.0) < 1e-5

    lyr = st["anim_layer"]
    assert lyr and cmds.objExists(lyr) and cmds.animLayer(lyr, q=True, override=True)
    assert cmds.keyframe(f"{char_a}_IKArm_L", attribute="tx", q=True, keyframeCount=True) > 0
    assert cmds.keyframe(f"{char_a}_FKShoulder_R", attribute="rx", q=True, keyframeCount=True) > 0
    assert cmds.keyframe(lyr, attribute="weight", q=True, keyframeCount=True) >= 4
    assert len(cmds.cycleCheck(all=True) or []) == 0, "Override animLayer introduced DG cycles"

    # Tab 7 explicit error reporting stub test
    logs = []
    status_box = SimpleNamespace(text="", setText=lambda t: setattr(status_box, "text", t))
    dlg_stub = SimpleNamespace(
        _append_log=lambda m: logs.append(m),
        lbl_pose_status=status_box,
    )
    KKMayaPipelineDialog._report_tab7_error(dlg_stub, "测试标题", "测试错误", RuntimeError("boom"))
    assert logs and "boom" in logs[-1] and "boom" in status_box.text

    try:
        os.remove(tmp_ma)
    except Exception:
        pass

    print("[PASS] Task 4 & 5: Dual Reference + State-Aware Keying + Override Layer + Tab 7 Explicit Error")
    print("ALL_5_TASKS_PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
