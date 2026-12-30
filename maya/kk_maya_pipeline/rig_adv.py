"""Official AdvancedSkeleton (AppVersion 9.x / ADV5 / ADV6) Auto-Detector, FitSkeleton Aligner & Binder.

Supports Autodesk App Store .msi installs:
  C:/ProgramData/Autodesk/ApplicationPlugins/AdvancedSkeleton/Contents/scripts
as well as manual Documents/maya/scripts installs.

Workflow:
1. Sources AdvancedSkeleton.mel (works even without restarting Maya after .msi install)
2. Imports AdvancedSkeletonFiles/fitSkeletons/biped.ma
3. Auto-detects which world X side biped.ma lives on (-X = KK _R in standard biped.ma)
4. Scales FitSkeleton & snaps EVERY Fit joint top-down (Root, Spine1, Chest, Neck, Head, HeadEnd,
   Eye, EyeEnd, Jaw, JawEnd, Scapula, Shoulder, Elbow, Wrist, Cup, all 5 fingers 1..4,
   Hip, Knee, Ankle, Heel, Toes, FootSideInner, FootSideOuter, ToesEnd) to Koikatsu T-Pose bones
5. Calls official MEL `asBuildAdvancedSkeleton`
6. Constrains Koikatsu's original `cf_j_*` + `cf_J_hitomi_tx_L/R` joints to ADV's `DeformationSystem`
   so 100% of original skin weights, body-shape bones, nHair physics, expressions, and outfit switches stay intact!
"""

import os
from typing import Dict, List, Optional, Set, Tuple

import maya.api.OpenMaya as om2
import maya.cmds as cmds
import maya.mel as mel


def find_adv_install_dir() -> Optional[str]:
    """Locate an official AdvancedSkeleton scripts directory on this machine."""
    # 1. Check MEL script locator if already sourced in Maya
    for proc in ("asScriptLocatorProc", "asBuildAdvancedSkeleton", "asInstallScriptLocator", "AdvancedSkeleton"):
        try:
            res = mel.eval(f"whatIs {proc};")
            if "Mel procedure found in:" in res:
                mel_path = res.split("Mel procedure found in:")[-1].strip()
                d = os.path.dirname(mel_path)
                if os.path.isdir(d):
                    return d
        except Exception:
            pass

    # 2. Check Autodesk App Store .msi bundle paths (Windows) + Maya user scripts paths
    candidates = [
        r"C:\ProgramData\Autodesk\ApplicationPlugins\AdvancedSkeleton\Contents\scripts",
        os.path.expandvars(r"%APPDATA%\Autodesk\ApplicationPlugins\AdvancedSkeleton\Contents\scripts"),
        r"C:\Program Files\Autodesk\ApplicationPlugins\AdvancedSkeleton\Contents\scripts",
    ]
    try:
        user_app_dir = cmds.internalVar(userAppDir=True)
    except Exception:
        user_app_dir = os.path.expanduser(r"~\Documents\maya")

    for sub in ("AdvancedSkeleton", "AdvancedSkeleton5", "AdvancedSkeleton6"):
        candidates.append(os.path.join(user_app_dir, "scripts", sub))
        for ver in ("2025", "2026", "2027", "2024", "2023", "2022"):
            candidates.append(os.path.join(user_app_dir, ver, "scripts", sub))

    for c in candidates:
        if os.path.isdir(c):
            for fname in ("AdvancedSkeleton.mel", "AdvancedSkeleton5.mel", "AdvancedSkeleton6.mel"):
                if os.path.isfile(os.path.join(c, fname)):
                    return c
    return None


def _find_biped_fit_file(adv_dir: str) -> Optional[str]:
    for sub in (
        os.path.join(adv_dir, "AdvancedSkeletonFiles", "fitSkeletons", "biped.ma"),
        os.path.join(adv_dir, "AdvancedSkeleton5Files", "fitSkeletons", "biped.ma"),
        os.path.join(adv_dir, "fitSkeletons", "biped.ma"),
    ):
        if os.path.isfile(sub):
            return sub
    for root, _, files in os.walk(adv_dir):
        for fn in files:
            if fn.lower() == "biped.ma":
                return os.path.join(root, fn)
    return None


def _find_bone(bmap: Dict[str, str], *names: str) -> Optional[str]:
    from .rig_sizing import find_bone_ci
    return find_bone_ci(bmap, *names)


def _wpos(node: str) -> Tuple[float, float, float]:
    p = cmds.xform(node, q=True, ws=True, translation=True)
    return (float(p[0]), float(p[1]), float(p[2]))


def _snap_fit_joint(fit_name: str, pos: Tuple[float, float, float]) -> None:
    if cmds.objExists(fit_name):
        cmds.xform(fit_name, ws=True, translation=pos)


def _lerp3(a: Tuple[float, float, float], b: Tuple[float, float, float], t: float) -> Tuple[float, float, float]:
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t)


def _snapshot_uuids() -> Set[str]:
    nodes = cmds.ls(long=True) or []
    if not nodes:
        return set()
    return set(cmds.ls(nodes, uuid=True) or [])


def _ensure_adv_plugins() -> None:
    """Ensure built-in Maya plugins required by official ADV (e.g. quatToEuler) are loaded."""
    for plug in ("quatNodes", "matrixNodes"):
        try:
            if not cmds.pluginInfo(plug, q=True, loaded=True):
                cmds.loadPlugin(plug, quiet=True)
        except Exception as exc:
            print(f"[KK_Maya] 加载 ADV 依赖插件 {plug} 失败: {exc}")


def _ensure_adv_ui_initialized() -> bool:
    """Initialize official ADV UI controls in Maya GUI so asParentConstraint can query them.

    Official AdvancedSkeleton v6.940 unconditionally calls
    `checkBox -q -v asBodyOffsetParentMatrixCheckBox` inside `asParentConstraint` (L25369)
    and edits `optionMenu asAttributeType` during build. Simply sourcing AdvancedSkeleton.mel
    does not create those widgets.
    """
    try:
        has_opm = cmds.checkBox("asBodyOffsetParentMatrixCheckBox", q=True, exists=True)
        has_attr = cmds.optionMenu("asAttributeType", q=True, exists=True)
        if has_opm and has_attr:
            return True
    except Exception:
        pass

    try:
        cur_unit = cmds.currentUnit(q=True, fullName=True)
    except Exception:
        cur_unit = "centimeter"
    if cur_unit != "centimeter":
        cmds.warning(
            f"[KK_Maya] 当前场景线性单位为 '{cur_unit}'，官方 AdvancedSkeleton 初始化需要 'centimeter'，"
            "为避免弹出阻塞对话框，已跳过官方 ADV 构建。"
        )
        return False

    was_win_ex = False
    try:
        was_win_ex = bool(cmds.window("AdvancedSkeletonWindow", q=True, exists=True))
    except Exception:
        pass

    mel_errors: List[str] = []
    err_type = getattr(om2.MCommandMessage, "kError", 4)

    def _on_msg(msg: str, mtype: int, _data: object) -> None:
        if mtype == err_type and msg and msg.strip():
            mel_errors.append(msg.strip())

    cb_id = om2.MCommandMessage.addCommandOutputCallback(_on_msg)
    try:
        mel.eval("AdvancedSkeleton;")
    except Exception as exc:
        detail = "; ".join(mel_errors[-5:]) or str(exc)
        cmds.warning(f"[KK_Maya] 初始化官方 AdvancedSkeleton UI 失败: {detail}")
        return False
    finally:
        try:
            om2.MMessage.removeCallback(cb_id)
        except Exception:
            pass

    if not was_win_ex:
        try:
            if cmds.window("AdvancedSkeletonWindow", q=True, exists=True):
                cmds.window("AdvancedSkeletonWindow", e=True, visible=False)
        except Exception:
            pass

    try:
        ok = bool(cmds.checkBox("asBodyOffsetParentMatrixCheckBox", q=True, exists=True))
    except Exception:
        ok = False
    if not ok:
        detail = "; ".join(mel_errors[-5:]) or "缺少 asBodyOffsetParentMatrixCheckBox 控件"
        cmds.warning(f"[KK_Maya] 官方 AdvancedSkeleton UI 控件未就绪，已跳过构建: {detail}")
    return ok


def _rollback_new_nodes(
    before_uuids: Set[str],
    skip_uuids: Optional[Set[str]] = None,
    temp_existing_group: Optional[str] = None,
) -> int:
    """Delete all nodes created after `before_uuids` snapshot and restore any temp-renamed Group."""
    skip = set(skip_uuids or ())
    deleted = 0
    for _pass in range(2):
        new_uuids = [u for u in _snapshot_uuids() if u not in before_uuids and u not in skip]
        if not new_uuids:
            break
        new_nodes = cmds.ls(new_uuids, long=True) or []
        # Pass 0 deletes shallowest DAG parents first so subtrees go away cleanly;
        # Pass 1 catches any remaining DG nodes / objectSets.
        new_nodes.sort(key=lambda p: p.count("|"), reverse=(_pass > 0))
        for n in new_nodes:
            if not cmds.objExists(n):
                continue
            try:
                cmds.lockNode(n, lock=False)
            except Exception:
                pass
            try:
                cmds.delete(n)
                deleted += 1
            except Exception:
                pass

    # Safety sweep for well-known ADV top-level artifacts created during build
    for candidate in (
        "FitSkeleton",
        "|Group",
        "|iconsGroup",
        "asFitModeManualUpdateFromBuild",
        "MainScaleMultiplyDivide",
        "ControlSet",
        "DeformSet",
        "AllSet",
        "Sets",
    ):
        if not cmds.objExists(candidate):
            continue
        try:
            u_list = cmds.ls(candidate, uuid=True) or []
            if not u_list or any(u in before_uuids or u in skip for u in u_list):
                continue
            cmds.delete(candidate)
            deleted += 1
        except Exception:
            pass

    if temp_existing_group and cmds.objExists(temp_existing_group):
        try:
            cmds.rename(temp_existing_group, "Group")
        except Exception:
            pass
    return deleted


def build_official_adv_rig(
    prefix: str,
    bone_name_to_node: Dict[str, str],
    root_group: str,
    skel_group: str,
    extra_ctrls_to_parent: Optional[List[str]] = None,
    geo_group: Optional[str] = None,
    out_ledger: Optional[List[dict]] = None,
) -> Optional[str]:
    """Auto-fit and build an official AdvancedSkeleton rig and bind Koikatsu skeleton to it."""
    def _rec(code: str, msg: str, action: str = "fallback_to_adv_style", sev: str = "warn", detail: Optional[dict] = None) -> None:
        if out_ledger is None:
            return
        try:
            from .auto_skin import make_rig_ledger_entry
            out_ledger.append(make_rig_ledger_entry(code, prefix, msg, action, severity=sev, recoverable=True, detail=detail))
        except Exception:
            pass

    adv_dir = find_adv_install_dir()
    if not adv_dir:
        _rec("RIG_ADV_FALLBACK", "未检测到官方 AdvancedSkeleton 插件，回退内置 ADV 风格绑定", detail={"reason": "not_installed"})
        cmds.warning(
            "[KK_Maya] 未检测到官方 AdvancedSkeleton 插件。\n"
            "请安装官方 AdvancedSkeleton 后重试，或选择「ADV 风格内置绑定 (免插件)」。"
        )
        return None

    # Source official AdvancedSkeleton.mel (initializes asScriptLocatorProc + asBuildAdvancedSkeleton)
    sourced = False
    for fname in ("AdvancedSkeleton.mel", "AdvancedSkeleton5.mel", "AdvancedSkeleton6.mel"):
        mel_file = os.path.join(adv_dir, fname)
        if os.path.isfile(mel_file):
            mel_fwd = mel_file.replace("\\", "/")
            mel.eval(f'source "{mel_fwd}";')
            sourced = True
            break
    if not sourced:
        _rec("RIG_ADV_FALLBACK", f"在 {adv_dir} 中未找到 AdvancedSkeleton.mel，回退内置绑定", detail={"reason": "missing_mel"})
        cmds.warning(f"[KK_Maya] 在 {adv_dir} 中未找到 AdvancedSkeleton.mel")
        return None

    fit_file = _find_biped_fit_file(adv_dir)
    if not fit_file:
        _rec("RIG_ADV_FALLBACK", f"在 {adv_dir} 中未找到 biped.ma FitSkeleton，回退内置绑定", detail={"reason": "missing_biped_ma"})
        cmds.warning(f"[KK_Maya] 找到 ADV 目录 ({adv_dir}) 但未找到 biped.ma FitSkeleton 模板。")
        return None

    # Official ADV v6.940 calls GUI-only commands (`scriptJob -ex`, `stringArrayIntersector`,
    # `checkBox -q -v`) during `asBuildAdvancedSkeleton`, so headless batch builds cannot succeed.
    if cmds.about(batch=True):
        _rec("RIG_ADV_FALLBACK", "批处理无头模式下官方 ADV 构建依赖 GUI 命令，已跳过并回退内置绑定", detail={"reason": "headless_batch"})
        cmds.warning(
            "[KK_Maya] 当前为无头/批处理模式 (batch/mayapy)，官方 AdvancedSkeleton 构建流程"
            "依赖 GUI 命令 (scriptJob / stringArrayIntersector / checkBox)，已跳过构建且未残留任何节点。"
        )
        return None

    _ensure_adv_plugins()
    if not _ensure_adv_ui_initialized():
        _rec("RIG_ADV_FALLBACK", "官方 ADV UI 初始化失败，回退内置绑定", detail={"reason": "ui_init_failed"})
        return None

    # Clean any existing FitSkeleton; temporarily isolate any root-namespace "Group" so ADV doesn't clash
    for leftover in ("FitSkeleton",):
        if cmds.objExists(leftover):
            cmds.delete(leftover)
    _temp_existing_group = None
    _skip_uuids: Set[str] = set()
    if cmds.objExists("|Group"):
        _temp_existing_group = cmds.rename("|Group", "__KK_TEMP_EXISTING_ADV_GROUP__")
        _skip_uuids.update(cmds.ls(_temp_existing_group, uuid=True) or [])

    # Snapshot BEFORE importing biped.ma so rollback removes 100% of created nodes on any failure.
    before_uuids = _snapshot_uuids()
    try:
        cmds.file(fit_file, i=True, ignoreVersion=True, mergeNamespacesOnClash=False, options="v=0;")
        if not cmds.objExists("FitSkeleton") or not cmds.objExists("Root"):
            _rollback_new_nodes(before_uuids, skip_uuids=_skip_uuids, temp_existing_group=_temp_existing_group)
            _rec("RIG_ADV_FALLBACK", "导入 biped.ma 后未找到 FitSkeleton/Root 节点，已清理并回退", detail={"reason": "missing_fit_root"})
            cmds.warning("[KK_Maya] 导入 biped.ma 后未找到 FitSkeleton/Root 节点，已清理残留节点。")
            return None

        # Pre-scale FitSkeleton proportionally to match character true pelvis height
        j_hips = _find_bone(bone_name_to_node, "cf_j_hips", "cm_j_hips")
        j_waist02 = _find_bone(bone_name_to_node, "cf_j_waist02", "cm_j_waist02")
        pelvis_pos = None
        if j_waist02:
            w2p = _wpos(j_waist02)
            pelvis_pos = (0.0, w2p[1] + 2.2, w2p[2])
        elif j_hips:
            pelvis_pos = _wpos(j_hips)
        if pelvis_pos is not None:
            kk_hip_y = pelvis_pos[1]
            adv_hip_y = _wpos("Root")[1]
            if adv_hip_y > 1e-4 and kk_hip_y > 10.0:
                s_ratio = kk_hip_y / adv_hip_y
                cmds.setAttr("FitSkeleton.scale", s_ratio, s_ratio, s_ratio)
                cmds.makeIdentity("FitSkeleton", apply=True, translate=False, rotate=False, scale=True)

        # Auto-detect which world X side biped.ma's single-side limbs live on:
        # In official biped.ma, Hip is on -X (Right side -> KK '_R', which is at -X in Maya after X-mirror!).
        hip_x = _wpos("Hip")[0] if cmds.objExists("Hip") else -1.0
        fit_side = "R" if hip_x < 0.0 else "L"
        inner_dir_x = 1.0 if hip_x < 0.0 else -1.0  # Points from foot toward center X=0

        # --- 1. Snap Spine & Head (exact top-down parent -> child order!) ---
        j_sp1 = _find_bone(bone_name_to_node, "cf_j_spine01", "cm_j_spine01")
        j_sp2 = _find_bone(bone_name_to_node, "cf_j_spine02", "cm_j_spine02")
        j_sp3 = _find_bone(bone_name_to_node, "cf_j_spine03", "cm_j_spine03")
        j_neck = _find_bone(bone_name_to_node, "cf_j_neck", "cm_j_neck")
        j_head = _find_bone(bone_name_to_node, "cf_j_head", "cm_j_head")

        if pelvis_pos is not None:
            _snap_fit_joint("Root", pelvis_pos)
        elif j_hips:
            p = _wpos(j_hips)
            _snap_fit_joint("Root", (0.0, p[1], p[2]))
        if j_sp1:
            p = _wpos(j_sp1)
            _snap_fit_joint("Spine1", (0.0, p[1], p[2]))
        if j_sp3:
            p = _wpos(j_sp3)
            _snap_fit_joint("Chest", (0.0, p[1], p[2]))
        if j_neck:
            p = _wpos(j_neck)
            _snap_fit_joint("Neck", (0.0, p[1], p[2]))
        if j_head:
            hp = _wpos(j_head)
            _snap_fit_joint("Head", (0.0, hp[1], hp[2]))
            _snap_fit_joint("HeadEnd", (0.0, hp[1] + 22.0, hp[2]))
            # Place Jaw cleanly inside lower face (not bound to KK since KK uses BlendShapes for mouth)
            _snap_fit_joint("Jaw", (0.0, hp[1] + 2.5, hp[2] + 3.0))
            _snap_fit_joint("JawEnd", (0.0, hp[1] + 1.0, hp[2] + 9.5))

        # --- 2. Snap Eye (place Fit Eye at least-squares eyeball sphere center behind iris surface!) ---
        j_eye = _find_bone(bone_name_to_node, f"cf_J_hitomi_tx_{fit_side}", f"cm_J_hitomi_tx_{fit_side}", f"cf_J_Eye_rz_{fit_side}", f"cm_J_Eye_rz_{fit_side}")
        if j_eye:
            ep = _wpos(j_eye)
            piv = (ep[0], ep[1], ep[2] - max(2.2, min(4.2, abs(ep[0]) * 1.0)))
            try:
                from .rig_sizing import find_iris_decal_info
                einfo = find_iris_decal_info(fit_side, geo_group=geo_group, fallback_pos=ep)
                if einfo:
                    ep = einfo["world_center"]
                    piv = einfo["sphere_center"]
            except Exception:
                pass
            _snap_fit_joint("Eye", piv)
            _snap_fit_joint("EyeEnd", (ep[0], ep[1], ep[2] + 1.5))

        # --- 3. Snap Arm & Fingers on fit_side ---
        j_clav = _find_bone(bone_name_to_node, f"cf_j_shoulder_{fit_side}", f"cm_j_shoulder_{fit_side}")
        j_shd = _find_bone(bone_name_to_node, f"cf_j_arm00_{fit_side}", f"cm_j_arm00_{fit_side}")
        j_elb = _find_bone(bone_name_to_node, f"cf_j_forearm01_{fit_side}", f"cm_j_forearm01_{fit_side}")
        j_wrs = _find_bone(bone_name_to_node, f"cf_j_hand_{fit_side}", f"cm_j_hand_{fit_side}")

        if j_clav:
            _snap_fit_joint("Scapula", _wpos(j_clav))
        if j_shd:
            _snap_fit_joint("Shoulder", _wpos(j_shd))
        if j_elb:
            ep = _wpos(j_elb)
            # Tiny -0.4 cm backward elbow hint so ADV automatically places PoleArm behind the elbow!
            _snap_fit_joint("Elbow", (ep[0], ep[1], ep[2] - 0.4))
        if j_wrs:
            wp = _wpos(j_wrs)
            _snap_fit_joint("Wrist", wp)
            j_ring1 = _find_bone(bone_name_to_node, f"cf_j_ring01_{fit_side}", f"cm_j_ring01_{fit_side}")
            if j_ring1:
                _snap_fit_joint("Cup", _lerp3(wp, _wpos(j_ring1), 0.35))

        for adv_f, kk_f in (
            ("ThumbFinger", "thumb"),
            ("IndexFinger", "index"),
            ("MiddleFinger", "middle"),
            ("RingFinger", "ring"),
            ("PinkyFinger", "little"),
        ):
            for seg in (1, 2, 3, 4):
                jf = _find_bone(bone_name_to_node, f"cf_j_{kk_f}0{seg}_{fit_side}", f"cm_j_{kk_f}0{seg}_{fit_side}")
                if jf:
                    _snap_fit_joint(f"{adv_f}{seg}", _wpos(jf))

        # --- 4. Snap Leg & Foot (including Heel, FootSideInner/Outer, ToesEnd) ---
        foot_floor_y = 0.0
        if geo_group and cmds.objExists(geo_group):
            try:
                from .rig_sizing import measure_character_metrics
                foot_floor_y = float(measure_character_metrics(bone_name_to_node, geo_group).get("foot_floor_y", 0.0))
            except Exception:
                foot_floor_y = 0.0

        j_hip = _find_bone(bone_name_to_node, f"cf_j_thigh00_{fit_side}", f"cm_j_thigh00_{fit_side}")
        j_knee = _find_bone(bone_name_to_node, f"cf_j_leg01_{fit_side}", f"cm_j_leg01_{fit_side}")
        j_ank = _find_bone(bone_name_to_node, f"cf_j_leg03_{fit_side}", f"cm_j_leg03_{fit_side}", f"cf_j_foot_{fit_side}")
        j_toe = _find_bone(bone_name_to_node, f"cf_j_toes_{fit_side}", f"cm_j_toes_{fit_side}")

        if j_hip:
            _snap_fit_joint("Hip", _wpos(j_hip))
        if j_knee:
            kp = _wpos(j_knee)
            # Tiny +0.4 cm forward knee hint so ADV automatically places PoleLeg in front of the knee!
            _snap_fit_joint("Knee", (kp[0], kp[1], kp[2] + 0.4))
        if j_ank:
            ap = _wpos(j_ank)
            _snap_fit_joint("Ankle", ap)
            _snap_fit_joint("Heel", (ap[0], foot_floor_y, ap[2] - 4.5))
        if j_toe:
            tp = _wpos(j_toe)
            _snap_fit_joint("Toes", (tp[0], max(foot_floor_y + 1.5, tp[1]), tp[2]))
            _snap_fit_joint("ToesEnd", (tp[0], foot_floor_y, tp[2] + 5.5))
            _snap_fit_joint("FootSideInner", (tp[0] + inner_dir_x * 3.5, foot_floor_y, tp[2]))
            _snap_fit_joint("FootSideOuter", (tp[0] - inner_dir_x * 3.5, foot_floor_y, tp[2]))

        # --- 4.5 Enable Native Official ADV Features (Twist, Bendy, HipSwinger, Global) ---
        for jnt_name in ("Shoulder", "Elbow", "Hip", "Knee"):
            if cmds.objExists(jnt_name):
                if not cmds.attributeQuery("twistJoints", node=jnt_name, exists=True):
                    cmds.addAttr(jnt_name, longName="twistJoints", attributeType="long", min=0, max=5, defaultValue=2, keyable=True)
                else:
                    cmds.setAttr(f"{jnt_name}.twistJoints", 2)
                if not cmds.attributeQuery("bendyCtrls", node=jnt_name, exists=True):
                    cmds.addAttr(jnt_name, longName="bendyCtrls", attributeType="long", min=0, defaultValue=1, keyable=True)
                else:
                    cmds.setAttr(f"{jnt_name}.bendyCtrls", 1)

        for jnt_name in ("Root", "Spine1"):
            if cmds.objExists(jnt_name):
                if not cmds.attributeQuery("hipSwinger", node=jnt_name, exists=True):
                    cmds.addAttr(jnt_name, longName="hipSwinger", attributeType="bool", defaultValue=True, keyable=True)
                else:
                    cmds.setAttr(f"{jnt_name}.hipSwinger", 1)

        for fit_follow_jnt in ("Wrist", "Ankle", "Elbow", "Knee"):
            if cmds.objExists(fit_follow_jnt):
                if not cmds.attributeQuery("followWorld", node=fit_follow_jnt, exists=True):
                    cmds.addAttr(fit_follow_jnt, longName="followWorld", attributeType="bool", defaultValue=True, keyable=True)
                else:
                    cmds.setAttr(f"{fit_follow_jnt}.followWorld", 1)

        for fit_global_jnt in ("Head", "Shoulder"):
            if cmds.objExists(fit_global_jnt):
                if not cmds.attributeQuery("global", node=fit_global_jnt, exists=True):
                    cmds.addAttr(fit_global_jnt, longName="global", attributeType="double", min=0.0, max=10.0, defaultValue=0.0, keyable=True)
                else:
                    cmds.setAttr(f"{fit_global_jnt}.global", 0.0)

        # --- 5. Build Official AdvancedSkeleton Rig (with real MEL error capture & rollback) ---
        cmds.select(clear=True)
        mel_errors: List[str] = []
        err_type = getattr(om2.MCommandMessage, "kError", 4)

        def _on_build_msg(msg: str, mtype: int, _data: object) -> None:
            if mtype == err_type and msg and msg.strip():
                mel_errors.append(msg.strip())

        cb_id = om2.MCommandMessage.addCommandOutputCallback(_on_build_msg)
        try:
            mel.eval("asBuildAdvancedSkeleton;")
        finally:
            try:
                om2.MMessage.removeCallback(cb_id)
            except Exception:
                pass

        if not cmds.objExists("Main") or not cmds.objExists("DeformationSystem"):
            detail = "; ".join(mel_errors[-5:]) or "asBuildAdvancedSkeleton 未生成 Main / DeformationSystem（可能被取消或中途报错）"
            cleaned = _rollback_new_nodes(before_uuids, skip_uuids=_skip_uuids, temp_existing_group=_temp_existing_group)
            _rec("RIG_ADV_FALLBACK", f"asBuildAdvancedSkeleton 未完成构建，已回滚 {cleaned} 个节点并回退", detail={"mel_errors": detail, "rolled_back": cleaned})
            cmds.warning(f"[KK_Maya] asBuildAdvancedSkeleton 未完成构建，已回滚清理 {cleaned} 个残留节点: {detail}")
            return None
    except Exception as exc:
        detail = "; ".join(locals().get("mel_errors", [])[-5:]) or str(exc)
        cleaned = _rollback_new_nodes(before_uuids, skip_uuids=_skip_uuids, temp_existing_group=_temp_existing_group)
        _rec("RIG_ADV_FALLBACK", f"asBuildAdvancedSkeleton 执行失败，已回滚 {cleaned} 个节点并回退", detail={"error": detail, "rolled_back": cleaned})
        cmds.warning(f"[KK_Maya] asBuildAdvancedSkeleton 执行失败，已回滚清理 {cleaned} 个残留节点: {detail}")
        return None

    # Isolate all newly created ADV nodes into {prefix}_ADV: namespace
    adv_ns = f"{prefix}_ADV"
    if not cmds.namespace(exists=adv_ns):
        cmds.namespace(add=adv_ns)

    new_uuids = [u for u in _snapshot_uuids() if u not in before_uuids and u not in _skip_uuids]
    new_nodes = cmds.ls(new_uuids, long=True) or []
    # Rename deepest-first so parent paths stay valid
    new_nodes.sort(key=lambda p: p.count("|"), reverse=True)
    for n in new_nodes:
        if not cmds.objExists(n):
            continue
        short = n.split("|")[-1]
        if ":" in short:
            continue
        try:
            cmds.rename(n, f"{adv_ns}:{short}")
        except Exception:
            pass

    if _temp_existing_group and cmds.objExists(_temp_existing_group):
        try:
            cmds.rename(_temp_existing_group, "Group")
        except Exception:
            pass

    adv_group = f"{adv_ns}:Group"
    if cmds.objExists(adv_group) and root_group and cmds.objExists(root_group):
        try:
            cmds.parent(adv_group, root_group)
        except Exception:
            pass

    # --- 6. Constrain Koikatsu Skeleton to ADV DeformationSystem ---
    bound = 0
    eye_constraints: Dict[str, str] = {}
    eye_joints: Dict[str, str] = {}

    def _n(short: str) -> str:
        return f"{adv_ns}:{short}"

    def _bind(adv_jnt: str, kk_cands: Tuple[str, ...], parent_mode: bool = False) -> Optional[str]:
        nonlocal bound
        full_adv = _n(adv_jnt)
        if not cmds.objExists(full_adv):
            return None
        kk_jnt = _find_bone(bone_name_to_node, *kk_cands)
        if not kk_jnt:
            return None
        try:
            if parent_mode:
                c = cmds.parentConstraint(full_adv, kk_jnt, maintainOffset=True)[0]
            else:
                c = cmds.orientConstraint(full_adv, kk_jnt, maintainOffset=True)[0]
            cmds.setAttr(f"{c}.interpType", 2)
            bound += 1
            return c
        except Exception:
            return None

    _bind("Root_M", ("cf_j_hips", "cm_j_hips"), parent_mode=True)
    _bind("Spine1_M", ("cf_j_spine01", "cm_j_spine01"))
    _bind("Chest_M", ("cf_j_spine03", "cm_j_spine03"))
    # Smoothly blend mid spine (cf_j_spine02) 50/50 between Spine1_M and Chest_M
    if cmds.objExists(_n("Spine1_M")) and cmds.objExists(_n("Chest_M")):
        j_mid_sp = _find_bone(bone_name_to_node, "cf_j_spine02", "cm_j_spine02")
        if j_mid_sp:
            try:
                c = cmds.orientConstraint(_n("Spine1_M"), _n("Chest_M"), j_mid_sp, maintainOffset=True)[0]
                cmds.setAttr(f"{c}.interpType", 2)
                bound += 1
            except Exception:
                pass

    _bind("Neck_M", ("cf_j_neck", "cm_j_neck"))
    _bind("Head_M", ("cf_j_head", "cm_j_head"))

    for side in ("L", "R"):
        _bind(f"Scapula_{side}", (f"cf_j_shoulder_{side}", f"cm_j_shoulder_{side}"))
        _bind(f"Shoulder_{side}", (f"cf_j_arm00_{side}", f"cm_j_arm00_{side}"), parent_mode=True)
        _bind(f"Elbow_{side}", (f"cf_j_forearm01_{side}", f"cm_j_forearm01_{side}"), parent_mode=True)
        _bind(f"Wrist_{side}", (f"cf_j_hand_{side}", f"cm_j_hand_{side}"), parent_mode=True)
        _bind(f"Hip_{side}", (f"cf_j_thigh00_{side}", f"cm_j_thigh00_{side}"), parent_mode=True)
        _bind(f"Knee_{side}", (f"cf_j_leg01_{side}", f"cm_j_leg01_{side}"), parent_mode=True)
        _bind(f"Ankle_{side}", (f"cf_j_leg03_{side}", f"cm_j_leg03_{side}", f"cf_j_foot_{side}"), parent_mode=True)
        _bind(f"Toes_{side}", (f"cf_j_toes_{side}", f"cm_j_toes_{side}"))
        # Use parent_mode=True on Eye for Bone_3D fallback; UV_Game mode gates constraint weight to 0!
        j_eye_kk = _find_bone(bone_name_to_node, f"cf_J_hitomi_tx_{side}", f"cm_J_hitomi_tx_{side}", f"cf_J_Eye_rz_{side}", f"cm_J_Eye_rz_{side}")
        eye_c = _bind(f"Eye_{side}", (f"cf_J_hitomi_tx_{side}", f"cm_J_hitomi_tx_{side}", f"cf_J_Eye_rz_{side}", f"cm_J_Eye_rz_{side}"), parent_mode=True)
        if eye_c:
            eye_constraints[side] = eye_c
        if j_eye_kk:
            eye_joints[side] = j_eye_kk

        # Commercial Twist Joint Binding (orientConstraint ONLY — never parentConstraint lever-arm!)
        _bind(f"ShoulderPart1_{side}", (f"cf_d_arm01_{side}", f"cm_d_arm01_{side}"), parent_mode=False)
        _bind(f"ShoulderPart2_{side}", (f"cf_d_arm02_{side}", f"cm_d_arm02_{side}"), parent_mode=False)
        j_a3 = _find_bone(bone_name_to_node, f"cf_d_arm03_{side}", f"cm_d_arm03_{side}")
        if j_a3 and cmds.objExists(_n(f"ShoulderPart2_{side}")) and cmds.objExists(_n(f"Elbow_{side}")):
            try:
                c = cmds.orientConstraint(_n(f"ShoulderPart2_{side}"), _n(f"Elbow_{side}"), j_a3, maintainOffset=True)[0]
                cmds.setAttr(f"{c}.interpType", 2)
                bound += 1
            except Exception:
                pass
        if not _bind(f"ElbowPart1_{side}", (f"cf_d_forearm02_{side}", f"cm_d_forearm02_{side}"), parent_mode=False):
            j_f_tw = _find_bone(bone_name_to_node, f"cf_d_forearm02_{side}", f"cm_d_forearm02_{side}")
            if j_f_tw and cmds.objExists(_n(f"Elbow_{side}")) and cmds.objExists(_n(f"Wrist_{side}")):
                try:
                    c = cmds.orientConstraint(_n(f"Elbow_{side}"), _n(f"Wrist_{side}"), j_f_tw, maintainOffset=True)[0]
                    cmds.setAttr(f"{c}.interpType", 2)
                    bound += 1
                except Exception:
                    pass
        _bind(f"HipPart1_{side}", (f"cf_d_thigh01_{side}", f"cm_d_thigh01_{side}"), parent_mode=False)
        _bind(f"HipPart2_{side}", (f"cf_d_thigh02_{side}", f"cm_d_thigh02_{side}"), parent_mode=False)
        j_t3 = _find_bone(bone_name_to_node, f"cf_d_thigh03_{side}", f"cm_d_thigh03_{side}")
        if j_t3 and cmds.objExists(_n(f"HipPart2_{side}")) and cmds.objExists(_n(f"Knee_{side}")):
            try:
                c = cmds.orientConstraint(_n(f"HipPart2_{side}"), _n(f"Knee_{side}"), j_t3, maintainOffset=True)[0]
                cmds.setAttr(f"{c}.interpType", 2)
                bound += 1
            except Exception:
                pass
        for adv_f, kk_f in (
            ("ThumbFinger", "thumb"),
            ("IndexFinger", "index"),
            ("MiddleFinger", "middle"),
            ("RingFinger", "ring"),
            ("PinkyFinger", "little"),
        ):
            for seg in (1, 2, 3):
                _bind(f"{adv_f}{seg}_{side}", (f"cf_j_{kk_f}0{seg}_{side}", f"cm_j_{kk_f}0{seg}_{side}"))

    # Wire ADV Main global scale & parent auxiliary controllers under Main
    adv_main = _n("Main")
    if cmds.objExists(adv_main):
        try:
            cmds.scaleConstraint(adv_main, skel_group, maintainOffset=True)
        except Exception:
            pass
        for aux in extra_ctrls_to_parent or []:
            if aux and cmds.objExists(aux):
                if any(k in aux for k in ("CTRL_Face", "FaceGUI", "CTRL_Intimate", "Lianbu_Kongzhiqi", "Touding_Zongkong")):
                    continue
                try:
                    cmds.parent(aux, adv_main)
                except Exception:
                    pass

    # --- 6.5 Enable Bendy, AntiPop, Multi-Space & ExternalTarget ---
    if cmds.objExists(adv_main) and cmds.attributeQuery("bendVis", node=adv_main, exists=True):
        try:
            cmds.setAttr(f"{adv_main}.bendVis", 1)
        except Exception:
            pass

    for side in ("L", "R"):
        for ik_short, j_short in ((f"IKArm_{side}", f"Wrist_{side}"), (f"IKLeg_{side}", f"Ankle_{side}")):
            ik_ap = _n(ik_short)
            if cmds.objExists(ik_ap) and cmds.attributeQuery("antiPop", node=ik_ap, exists=True):
                try:
                    j_check = _n(j_short)
                    p_before = _wpos(j_check) if cmds.objExists(j_check) else None
                    cmds.setAttr(f"{ik_ap}.antiPop", 2.0)
                    if p_before:
                        p_after = _wpos(j_check)
                        delta = ((p_after[0] - p_before[0]) ** 2 + (p_after[1] - p_before[1]) ** 2 + (p_after[2] - p_before[2]) ** 2) ** 0.5
                        if delta > 0.02:
                            cmds.setAttr(f"{ik_ap}.antiPop", 0.0)
                except Exception:
                    pass

        for ctrl_short in (f"IKArm_{side}", f"IKLeg_{side}", f"PoleArm_{side}", f"PoleLeg_{side}"):
            ctrl_n = _n(ctrl_short)
            if not cmds.objExists(ctrl_n):
                continue
            # Add ExternalTarget group for two-character interaction snapping
            try:
                pars = cmds.listRelatives(ctrl_n, parent=True, fullPath=True) or []
                if pars:
                    ext_name = f"{ctrl_short}_ExternalTarget"
                    ext_grp = cmds.group(empty=True, name=f"{adv_ns}:{ext_name}", parent=pars[0])
                    m = cmds.xform(ctrl_n, q=True, ws=True, matrix=True)
                    cmds.xform(ext_grp, ws=True, matrix=m)
                    cmds.parent(ctrl_n, ext_grp)
            except Exception:
                pass

        pole_n = _n(f"PoleLeg_{side}")
        ik_n = _n(f"IKLeg_{side}")
        if cmds.objExists(pole_n):
            follow_attr = None
            for fa in ("followLeg", "follow", "Follow"):
                if cmds.attributeQuery(fa, node=pole_n, exists=True):
                    follow_attr = fa
                    break
            if follow_attr:
                try:
                    max_v = cmds.attributeQuery(follow_attr, node=pole_n, max=True)
                    target_v = float(max_v[0]) if max_v else 10.0
                    cmds.setAttr(f"{pole_n}.{follow_attr}", target_v)
                except Exception:
                    pass
            elif cmds.objExists(adv_main) and cmds.objExists(ik_n):
                try:
                    pars = cmds.listRelatives(pole_n, parent=True, fullPath=True) or []
                    if pars:
                        cmds.addAttr(pole_n, longName="Follow", attributeType="enum", enumName="Global:Follow", defaultValue=1, keyable=True)
                        spc = cmds.group(empty=True, name=f"{adv_ns}:PoleLeg_{side}_FollowSpace", parent=pars[0])
                        spc_full = f"{pars[0]}|{spc.split('|')[-1]}"
                        cmds.xform(spc_full, ws=True, translation=_wpos(pole_n))
                        cmds.parent(pole_n, spc_full)
                        pc_p = cmds.parentConstraint(adv_main, ik_n, spc_full, name=f"{adv_ns}:PoleLeg_{side}_FollowPC", maintainOffset=True)[0]
                        cmds.setAttr(f"{pc_p}.interpType", 2)
                        w_p = cmds.parentConstraint(pc_p, q=True, weightAliasList=True)
                        rev_p = cmds.createNode("reverse", name=f"{adv_ns}:PoleLeg_{side}_FollowRev")
                        cmds.connectAttr(f"{pole_n}.Follow", f"{rev_p}.inputX", force=True)
                        cmds.connectAttr(f"{rev_p}.outputX", f"{pc_p}.{w_p[0]}", force=True)
                        cmds.connectAttr(f"{pole_n}.Follow", f"{pc_p}.{w_p[1]}", force=True)
                except Exception:
                    pass

    # --- 7. Auto-fit ADV controller CVs outside character mesh (never buried!) ---
    if geo_group and cmds.objExists(geo_group):
        _fit_adv_ctrls_outside_mesh(geo_group, adv_ns=adv_ns)

    if cmds.objExists(adv_main):
        aim_m = _n("AimEye_M")
        head_m = _n("Head_M")
        if cmds.objExists(aim_m) and cmds.objExists(head_m):
            try:
                from .rig_sizing import wire_dual_mode_eye_gaze
                sub_map = {
                    "L": _n("AimEye_L") if cmds.objExists(_n("AimEye_L")) else aim_m,
                    "R": _n("AimEye_R") if cmds.objExists(_n("AimEye_R")) else aim_m,
                }
                wire_dual_mode_eye_gaze(
                    prefix=prefix,
                    aim_ctrl=aim_m,
                    sub_ctrls=sub_map,
                    head_ref=head_m,
                    eye_constraints=eye_constraints,
                    eye_joints=eye_joints,
                    geo_group=geo_group,
                )
            except Exception as exc:
                _rec("RIG_ADV_POSTHOOK_WARN", f"官方 ADV UV 眼动接线失败（保持 Bone_3D）：{exc}", action="keep_bone_3d_eye")
                print(f"[KK_Maya] 官方 ADV UV 眼动接线失败（保持 Bone_3D）: {exc}")
        try:
            from .rig_adv_style import wire_pose_corrective_drivers
            wire_pose_corrective_drivers(prefix, bone_name_to_node, adv_main)
        except Exception as exc:
            _rec("RIG_ADV_POSTHOOK_WARN", f"官方 ADV 姿态矫正驱动接线警告：{exc}", action="skip_pose_corrective")
        if geo_group and cmds.objExists(geo_group):
            try:
                from .auto_skin import upgrade_character_skin_deformation
                upgrade_character_skin_deformation(geo_group, bone_name_to_node, prefix=prefix, main_ctrl=adv_main, add_joint_smooth=True)
            except Exception as exc:
                _rec("RIG_ADV_POSTHOOK_WARN", f"官方 ADV 蒙皮增强警告：{exc}", action="skip_skin_upgrade")

    cmds.setAttr(f"{skel_group}.visibility", 0)
    print(f"[KK_Maya] Official AdvancedSkeleton built & bound ({bound} KK joints driven by {adv_ns}:DeformationSystem, fit_side={fit_side}).")
    return adv_main if cmds.objExists(adv_main) else adv_group


def _fit_adv_ctrls_outside_mesh(geo_group: str, adv_ns: str = "") -> None:
    """Keep official ADV controllers sleek & proportional while lifting Scapula & enabling crisp visibility!"""
    def _n(short: str) -> str:
        return f"{adv_ns}:{short}" if adv_ns else short
    try:
        from .rig_sizing import sample_body_mesh_points
        sample_pts = sample_body_mesh_points(geo_group)
        if sample_pts:
            # Bidirectional sleek anime tailoring against bare body skin ONLY:
            # - Never blow up rings from loose sleeves/skirts (cap UP at 1.20x)
            # - Shrink oversized Western-proportion ADV default hoops down to sleek anime sizes!
            targets = [
                ("RootX_M", "torso", 2.2, 14.5),
                ("FKSpine1_M", "torso", 2.0, 14.0),
                ("FKChest_M", "torso", 2.2, 15.0),
                ("FKNeck_M", "neck", 1.5, 8.5),
                ("FKHead_M", "head", 2.0, 14.0),
            ]
            for cn_short, mode, margin, max_r in targets:
                cn = _n(cn_short)
                if not cmds.objExists(cn):
                    continue
                shps = cmds.listRelatives(cn, shapes=True, type="nurbsCurve", fullPath=True) or []
                if not shps:
                    continue
                pos = cmds.xform(cn, q=True, ws=True, translation=True)
                bb = cmds.exactWorldBoundingBox(shps[0])
                cur_r = max((bb[3] - bb[0]) * 0.5, (bb[5] - bb[2]) * 0.5, 1.0)
                if mode == "head":
                    rads = [((p[0] - pos[0]) ** 2 + (p[2] - pos[2]) ** 2) ** 0.5 for p in sample_pts if (pos[1] - 2.0) <= p[1] <= (pos[1] + 18.0) and abs(p[0]) < 16.0]
                else:
                    rads = [((p[0] - pos[0]) ** 2 + (p[2] - pos[2]) ** 2) ** 0.5 for p in sample_pts if abs(p[1] - pos[1]) < 3.0 and abs(p[0]) < 16.0]
                req_r = min(max_r, (max(rads) + margin)) if rads else min(max_r, cur_r)
                s = None
                if req_r > cur_r * 1.05:
                    s = min(1.20, req_r / cur_r)
                elif cur_r > req_r * 1.15:
                    s = max(0.50, req_r / cur_r)
                if s is not None:
                    for shp in shps:
                        cmds.scale(s, s, s, f"{shp}.cv[*]", objectCenterPivot=True)

        # Also cap oversized limb/IK controllers on slender anime limbs
        limb_caps = (
            ("FKShoulder_L", 7.2), ("FKShoulder_R", 7.2),
            ("FKElbow_L", 5.2), ("FKElbow_R", 5.2),
            ("FKWrist_L", 4.5), ("FKWrist_R", 4.5),
            ("IKArm_L", 6.5), ("IKArm_R", 6.5),
            ("FKHip_L", 10.5), ("FKHip_R", 10.5),
            ("FKKnee_L", 6.8), ("FKKnee_R", 6.8),
            ("FKAnkle_L", 6.8), ("FKAnkle_R", 6.8),
        )
        for cn_short, cap_r in limb_caps:
            cn = _n(cn_short)
            if not cmds.objExists(cn):
                continue
            shps = cmds.listRelatives(cn, shapes=True, type="nurbsCurve", fullPath=True) or []
            if not shps:
                continue
            bb = cmds.exactWorldBoundingBox(shps[0])
            cur_r = max((bb[3] - bb[0]) * 0.5, (bb[4] - bb[1]) * 0.5, (bb[5] - bb[2]) * 0.5, 1.0)
            if cur_r > cap_r * 1.12:
                s = max(0.45, cap_r / cur_r)
                for shp in shps:
                    cmds.scale(s, s, s, f"{shp}.cv[*]", objectCenterPivot=True)

        # Lift FKScapula_L/R CVs UP +6.5cm in world Y (pivot stays at Scapula joint!) so shoulders are instantly visible!
        for scap_short in ("FKScapula_L", "FKScapula_R"):
            scap = _n(scap_short)
            if not cmds.objExists(scap):
                continue
            for shp in cmds.listRelatives(scap, shapes=True, type="nurbsCurve", fullPath=True) or []:
                try:
                    cmds.move(0.0, 6.5, 0.0, f"{shp}.cv[*]", r=True, ws=True)
                    cmds.setAttr(f"{shp}.lineWidth", 2.5)
                    cmds.setAttr(f"{shp}.alwaysDrawOnTop", 1)
                except Exception:
                    pass

        # Crisp draw-on-top visibility for sleek body/limb/switch controls (so thick hair/sleeves never hide them!)
        on_top_ctrls = (
            "RootX_M", "FKSpine1_M", "FKChest_M", "FKNeck_M", "FKHead_M",
            "FKShoulder_L", "FKShoulder_R", "FKElbow_L", "FKElbow_R", "FKWrist_L", "FKWrist_R",
            "IKArm_L", "IKArm_R", "FKHip_L", "FKHip_R", "FKKnee_L", "FKKnee_R", "FKAnkle_L", "FKAnkle_R",
            "FKIKArm_L", "FKIKArm_R", "FKIKLeg_L", "FKIKLeg_R", "Fingers_L", "Fingers_R",
        )
        for cn_short in on_top_ctrls:
            cn = _n(cn_short)
            if not cmds.objExists(cn):
                continue
            for shp in cmds.listRelatives(cn, shapes=True, type="nurbsCurve", fullPath=True) or []:
                try:
                    cmds.setAttr(f"{shp}.lineWidth", 1.8)
                    cmds.setAttr(f"{shp}.alwaysDrawOnTop", 1)
                except Exception:
                    pass
    except Exception:
        pass
