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
from typing import Dict, List, Optional, Tuple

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
    for n in names:
        j = bmap.get(n)
        if j and cmds.objExists(j):
            return j
    return None


def _wpos(node: str) -> Tuple[float, float, float]:
    p = cmds.xform(node, q=True, ws=True, translation=True)
    return (float(p[0]), float(p[1]), float(p[2]))


def _snap_fit_joint(fit_name: str, pos: Tuple[float, float, float]) -> None:
    if cmds.objExists(fit_name):
        cmds.xform(fit_name, ws=True, translation=pos)


def _lerp3(a: Tuple[float, float, float], b: Tuple[float, float, float], t: float) -> Tuple[float, float, float]:
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t)


def build_official_adv_rig(
    prefix: str,
    bone_name_to_node: Dict[str, str],
    root_group: str,
    skel_group: str,
    extra_ctrls_to_parent: Optional[List[str]] = None,
    geo_group: Optional[str] = None,
) -> Optional[str]:
    """Auto-fit and build an official AdvancedSkeleton rig and bind Koikatsu skeleton to it."""
    adv_dir = find_adv_install_dir()
    if not adv_dir:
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
        cmds.warning(f"[KK_Maya] 在 {adv_dir} 中未找到 AdvancedSkeleton.mel")
        return None

    fit_file = _find_biped_fit_file(adv_dir)
    if not fit_file:
        cmds.warning(f"[KK_Maya] 找到 ADV 目录 ({adv_dir}) 但未找到 biped.ma FitSkeleton 模板。")
        return None

    # Clean any existing FitSkeleton / previous ADV Group to avoid name clashes
    for leftover in ("FitSkeleton",):
        if cmds.objExists(leftover):
            cmds.delete(leftover)

    cmds.file(fit_file, i=True, ignoreVersion=True, mergeNamespacesOnClash=False, options="v=0;")
    if not cmds.objExists("FitSkeleton") or not cmds.objExists("Root"):
        cmds.warning("[KK_Maya] 导入 biped.ma 后未找到 FitSkeleton/Root 节点。")
        return None

    # Pre-scale FitSkeleton proportionally to match character height (biped.ma default Root Y ~ 9.83 vs KK ~ 90-105 cm)
    j_hips = _find_bone(bone_name_to_node, "cf_j_hips", "cm_j_hips")
    if j_hips:
        kk_hip_y = _wpos(j_hips)[1]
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

    if j_hips:
        p = _wpos(j_hips)
        _snap_fit_joint("Root", (0.0, p[1], p[2]))
    if j_sp1 and j_sp2:
        p = _lerp3(_wpos(j_sp1), _wpos(j_sp2), 0.5)
        _snap_fit_joint("Spine1", (0.0, p[1], p[2]))
    elif j_sp1:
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

    # --- 2. Snap Eye (place Fit Eye at true eyeball sphere center behind iris surface!) ---
    j_eye = _find_bone(bone_name_to_node, f"cf_J_hitomi_tx_{fit_side}", f"cm_J_hitomi_tx_{fit_side}", f"cf_J_Eye_rz_{fit_side}", f"cm_J_Eye_rz_{fit_side}")
    if j_eye:
        ep = _wpos(j_eye)
        for pat in (f"*cf_Ohitomi_{fit_side}*", f"*cm_Ohitomi_{fit_side}*", f"*Ohitomi_{fit_side}*"):
            hits = cmds.ls(pat, type="transform", long=True) or []
            if hits:
                shps = [s for s in (cmds.listRelatives(hits[0], shapes=True, type="mesh", fullPath=True) or []) if not cmds.getAttr(f"{s}.intermediateObject")]
                if shps:
                    bb = cmds.exactWorldBoundingBox(shps[0])
                    ep = (0.5 * (bb[0] + bb[3]), 0.5 * (bb[1] + bb[4]), 0.5 * (bb[2] + bb[5]))
                    break
        eye_r = max(2.2, min(4.2, abs(ep[0]) * 1.0))
        _snap_fit_joint("Eye", (ep[0], ep[1], ep[2] - eye_r))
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
        _snap_fit_joint("Heel", (ap[0], 0.0, ap[2] - 4.5))
    if j_toe:
        tp = _wpos(j_toe)
        _snap_fit_joint("Toes", (tp[0], max(1.5, tp[1]), tp[2]))
        _snap_fit_joint("ToesEnd", (tp[0], 0.0, tp[2] + 5.5))
        _snap_fit_joint("FootSideInner", (tp[0] + inner_dir_x * 3.5, 0.0, tp[2]))
        _snap_fit_joint("FootSideOuter", (tp[0] - inner_dir_x * 3.5, 0.0, tp[2]))

    # --- 4.5 Enable Native Official ADV `Global (0..10)` Space Switch on Head & Upper Arms! ---
    # In AdvancedSkeleton.mel (L80434 & L81134), adding `.global` (0..10) on Fit joints Head and Shoulder
    # makes ADV natively build FKHead_M.Global and FKShoulder_L/R.Global with its full matrix space graph!
    for fit_global_jnt in ("Head", "Shoulder"):
        if cmds.objExists(fit_global_jnt):
            if not cmds.attributeQuery("global", node=fit_global_jnt, exists=True):
                cmds.addAttr(fit_global_jnt, longName="global", attributeType="double", min=0.0, max=10.0, defaultValue=0.0, keyable=True)
            else:
                cmds.setAttr(f"{fit_global_jnt}.global", 0.0)

    # --- 5. Build Official AdvancedSkeleton Rig ---
    cmds.select(clear=True)
    try:
        mel.eval("asBuildAdvancedSkeleton;")
    except Exception as exc:
        cmds.warning(f"[KK_Maya] asBuildAdvancedSkeleton 执行失败: {exc}")
        return None

    # --- 6. Constrain Koikatsu Skeleton to ADV DeformationSystem ---
    bound = 0

    def _bind(adv_jnt: str, kk_cands: Tuple[str, ...], parent_mode: bool = False) -> bool:
        nonlocal bound
        if not cmds.objExists(adv_jnt):
            return False
        kk_jnt = _find_bone(bone_name_to_node, *kk_cands)
        if not kk_jnt:
            return False
        try:
            if parent_mode:
                c = cmds.parentConstraint(adv_jnt, kk_jnt, maintainOffset=True)[0]
            else:
                c = cmds.orientConstraint(adv_jnt, kk_jnt, maintainOffset=True)[0]
            cmds.setAttr(f"{c}.interpType", 2)
            bound += 1
            return True
        except Exception:
            return False

    _bind("Root_M", ("cf_j_hips", "cm_j_hips"), parent_mode=True)
    _bind("Spine1_M", ("cf_j_spine01", "cm_j_spine01"))
    _bind("Chest_M", ("cf_j_spine03", "cm_j_spine03"))
    # Smoothly blend mid spine (cf_j_spine02) 50/50 between Spine1_M and Chest_M
    if cmds.objExists("Spine1_M") and cmds.objExists("Chest_M"):
        j_mid_sp = _find_bone(bone_name_to_node, "cf_j_spine02", "cm_j_spine02")
        if j_mid_sp:
            try:
                c = cmds.orientConstraint("Spine1_M", "Chest_M", j_mid_sp, maintainOffset=True)[0]
                cmds.setAttr(f"{c}.interpType", 2)
                bound += 1
            except Exception:
                pass

    _bind("Neck_M", ("cf_j_neck", "cm_j_neck"))
    _bind("Head_M", ("cf_j_head", "cm_j_head"))

    for side in ("L", "R"):
        _bind(f"Scapula_{side}", (f"cf_j_shoulder_{side}", f"cm_j_shoulder_{side}"))
        _bind(f"Shoulder_{side}", (f"cf_j_arm00_{side}", f"cm_j_arm00_{side}"))
        _bind(f"Elbow_{side}", (f"cf_j_forearm01_{side}", f"cm_j_forearm01_{side}"))
        _bind(f"Wrist_{side}", (f"cf_j_hand_{side}", f"cm_j_hand_{side}"))
        _bind(f"Hip_{side}", (f"cf_j_thigh00_{side}", f"cm_j_thigh00_{side}"))
        _bind(f"Knee_{side}", (f"cf_j_leg01_{side}", f"cm_j_leg01_{side}"))
        _bind(f"Ankle_{side}", (f"cf_j_leg03_{side}", f"cm_j_leg03_{side}", f"cf_j_foot_{side}"))
        _bind(f"Toes_{side}", (f"cf_j_toes_{side}", f"cm_j_toes_{side}"))
        # Use parent_mode=True on Eye so curved anime iris glides tangentially around eyeball sphere!
        _bind(f"Eye_{side}", (f"cf_J_hitomi_tx_{side}", f"cm_J_hitomi_tx_{side}", f"cf_J_Eye_rz_{side}", f"cm_J_Eye_rz_{side}"), parent_mode=True)

        # Commercial Twist Joint Binding (prevents shoulder/wrist/thigh candy-wrapper collapse!)
        # ADV generates ShoulderPart1/2, ElbowPart1/2, HipPart1/2 when bend/twist is enabled.
        _bind(f"ShoulderPart1_{side}", (f"cf_d_arm01_{side}", f"cm_d_arm01_{side}"))
        _bind(f"ShoulderPart2_{side}", (f"cf_d_arm02_{side}", f"cm_d_arm02_{side}"))
        if not _bind(f"ElbowPart1_{side}", (f"cf_d_forearm02_{side}", f"cm_d_forearm02_{side}")):
            # Fallback: smooth 50/50 twist blend between Elbow and Wrist
            j_f_tw = _find_bone(bone_name_to_node, f"cf_d_forearm02_{side}", f"cm_d_forearm02_{side}")
            if j_f_tw and cmds.objExists(f"Elbow_{side}") and cmds.objExists(f"Wrist_{side}"):
                try:
                    c = cmds.orientConstraint(f"Elbow_{side}", f"Wrist_{side}", j_f_tw, maintainOffset=True)[0]
                    cmds.setAttr(f"{c}.interpType", 2)
                    bound += 1
                except Exception:
                    pass
        _bind(f"HipPart1_{side}", (f"cf_d_thigh01_{side}", f"cm_d_thigh01_{side}"))
        _bind(f"HipPart2_{side}", (f"cf_d_thigh02_{side}", f"cm_d_thigh02_{side}"))
        for adv_f, kk_f in (
            ("ThumbFinger", "thumb"),
            ("IndexFinger", "index"),
            ("MiddleFinger", "middle"),
            ("RingFinger", "ring"),
            ("PinkyFinger", "little"),
        ):
            for seg in (1, 2, 3):
                _bind(f"{adv_f}{seg}_{side}", (f"cf_j_{kk_f}0{seg}_{side}", f"cm_j_{kk_f}0{seg}_{side}"))

    # Wire ADV Main global scale & parent auxiliary controllers under Main (skipping FaceGUI_OFF which already uses FollowHead constraint)
    if cmds.objExists("Main"):
        try:
            cmds.scaleConstraint("Main", skel_group, maintainOffset=True)
        except Exception:
            pass
        for aux in extra_ctrls_to_parent or []:
            if aux and cmds.objExists(aux):
                if any(k in aux for k in ("CTRL_Face", "FaceGUI", "CTRL_Intimate", "Lianbu_Kongzhiqi", "Touding_Zongkong")):
                    continue
                try:
                    cmds.parent(aux, "Main")
                except Exception:
                    pass

    # --- 6.5 Enable Knee Pole Vector Follow / Global Switch (DEFAULT = Follow ON!) ---
    for side in ("L", "R"):
        pole_n = f"PoleLeg_{side}"
        ik_n = f"IKLeg_{side}"
        if not cmds.objExists(pole_n):
            continue
        follow_attr = None
        for fa in ("followLeg", "follow", "Follow"):
            if cmds.attributeQuery(fa, node=pole_n, exists=True):
                follow_attr = fa
                break
        if follow_attr:
            # Official ADV native `followLeg` / `follow` (0..10): set default to 10 (Follow ON!)
            try:
                max_v = cmds.attributeQuery(follow_attr, node=pole_n, max=True)
                target_v = float(max_v[0]) if max_v else 10.0
                cmds.setAttr(f"{pole_n}.{follow_attr}", target_v)
            except Exception:
                pass
        elif cmds.objExists("Main") and cmds.objExists(ik_n):
            # Fallback if this ADV version didn't generate `.follow`: add clean Global:Follow space switch (default Follow)
            try:
                pars = cmds.listRelatives(pole_n, parent=True, fullPath=True) or []
                if pars:
                    cmds.addAttr(pole_n, longName="Follow", attributeType="enum", enumName="Global:Follow", defaultValue=1, keyable=True)
                    spc = cmds.group(empty=True, name=f"PoleLeg_{side}_FollowSpace", parent=pars[0])
                    spc_full = f"{pars[0]}|{spc.split('|')[-1]}"
                    cmds.xform(spc_full, ws=True, translation=_wpos(pole_n))
                    cmds.parent(pole_n, spc_full)
                    pc_p = cmds.parentConstraint("Main", ik_n, spc_full, name=f"PoleLeg_{side}_FollowPC", maintainOffset=True)[0]
                    cmds.setAttr(f"{pc_p}.interpType", 2)
                    w_p = cmds.parentConstraint(pc_p, q=True, weightAliasList=True)
                    rev_p = cmds.createNode("reverse", name=f"PoleLeg_{side}_FollowRev")
                    cmds.connectAttr(f"{pole_n}.Follow", f"{rev_p}.inputX", force=True)
                    cmds.connectAttr(f"{rev_p}.outputX", f"{pc_p}.{w_p[0]}", force=True)
                    cmds.connectAttr(f"{pole_n}.Follow", f"{pc_p}.{w_p[1]}", force=True)
            except Exception:
                pass

    # --- 7. Auto-fit ADV controller CVs outside character mesh (never buried!) ---
    if geo_group and cmds.objExists(geo_group):
        _fit_adv_ctrls_outside_mesh(geo_group)

    cmds.setAttr(f"{skel_group}.visibility", 0)
    print(f"[KK_Maya] Official AdvancedSkeleton built & bound ({bound} KK joints driven by DeformationSystem, fit_side={fit_side}).")
    return "Main" if cmds.objExists("Main") else "Group"


def _fit_adv_ctrls_outside_mesh(geo_group: str) -> None:
    """Keep official ADV controllers sleek & proportional while lifting Scapula & enabling crisp visibility!

    Measures ONLY bare body skin (o_body_a) with a tight 1.25x cap so billowing sleeves/skirts
    never turn ADV rings into giant hoops, and raises FKScapula_L/R clearly above shoulders!
    """
    try:
        mesh_shapes = cmds.listRelatives(geo_group, allDescendents=True, type="mesh", fullPath=True) or []
        sample_pts: List[Tuple[float, float, float]] = []
        fallback_pts: List[Tuple[float, float, float]] = []
        skip_kw = ("hair", "toufa", "kami", "namida", "tear", "eyelash", "eyeline", "mayuge", "tooth", "tang", "outfit", "acc")
        for shp in mesh_shapes:
            if cmds.getAttr(f"{shp}.intermediateObject"):
                continue
            par = cmds.listRelatives(shp, parent=True, fullPath=True)
            if not par:
                continue
            full_low = par[0].lower()
            short_low = full_low.split("|")[-1]
            is_bf = (
                ("o_body" in short_low)
                or ("cf_o_face" in short_low)
                or ("cm_o_face" in short_low)
                or ("o_face" in short_low)
                or ("_body_grp|" in full_low and not any(k in short_low for k in skip_kw))
                or ("_head_grp|" in full_low and "face" in short_low)
            )
            vc = cmds.polyEvaluate(par[0], v=True) or 0
            if vc <= 0:
                continue
            if is_bf:
                step = max(1, vc // 250)
                for vi in range(0, vc, step):
                    p = cmds.pointPosition(f"{par[0]}.vtx[{vi}]", w=True)
                    sample_pts.append((float(p[0]), float(p[1]), float(p[2])))
            elif not any(k in full_low for k in skip_kw):
                for vi in range(0, vc, max(1, vc // 100)):
                    p = cmds.pointPosition(f"{par[0]}.vtx[{vi}]", w=True)
                    fallback_pts.append((float(p[0]), float(p[1]), float(p[2])))
        if not sample_pts:
            sample_pts = fallback_pts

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
            for cn, mode, margin, max_r in targets:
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
        for cn, cap_r in limb_caps:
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
        for scap in ("FKScapula_L", "FKScapula_R"):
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
        for cn in on_top_ctrls:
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
