"""Maya HumanIK (HIK) auto-characterization & Control Rig builder for Koikatsu skeletons.

Maps standard Koikatsu cf_j_* / cm_j_* joints to Maya's official HumanIK slot IDs,
locks the character definition in T-pose, and optionally generates a full HIK Control Rig.
"""

from typing import Dict, List, Optional, Tuple

import maya.cmds as cmds
import maya.mel as mel

from .materials import sanitize_maya_name


# Official Maya HumanIK slot ID -> candidate Koikatsu bone names (priority order)
KK_TO_HIK_MAP: List[Tuple[int, Tuple[str, ...]]] = [
    (0, ("cf_j_root", "cm_j_root")),
    (1, ("cf_j_hips", "cm_j_hips")),
    (2, ("cf_j_thigh00_L", "cm_j_thigh00_L")),
    (3, ("cf_j_leg01_L", "cm_j_leg01_L")),
    (4, ("cf_j_leg03_L", "cm_j_leg03_L", "cf_j_foot_L", "cm_j_foot_L")),
    (5, ("cf_j_thigh00_R", "cm_j_thigh00_R")),
    (6, ("cf_j_leg01_R", "cm_j_leg01_R")),
    (7, ("cf_j_leg03_R", "cm_j_leg03_R", "cf_j_foot_R", "cm_j_foot_R")),
    (8, ("cf_j_spine01", "cm_j_spine01")),
    (9, ("cf_j_arm00_L", "cm_j_arm00_L")),
    (10, ("cf_j_forearm01_L", "cm_j_forearm01_L")),
    (11, ("cf_j_hand_L", "cm_j_hand_L")),
    (12, ("cf_j_arm00_R", "cm_j_arm00_R")),
    (13, ("cf_j_forearm01_R", "cm_j_forearm01_R")),
    (14, ("cf_j_hand_R", "cm_j_hand_R")),
    (15, ("cf_j_head", "cm_j_head")),
    (16, ("cf_j_toes_L", "cm_j_toes_L")),
    (17, ("cf_j_toes_R", "cm_j_toes_R")),
    (18, ("cf_j_shoulder_L", "cm_j_shoulder_L")),
    (19, ("cf_j_shoulder_R", "cm_j_shoulder_R")),
    (20, ("cf_j_neck", "cm_j_neck")),
    (23, ("cf_j_spine02", "cm_j_spine02")),
    (24, ("cf_j_spine03", "cm_j_spine03")),
    # Left Fingers
    (50, ("cf_j_thumb01_L", "cm_j_thumb01_L")),
    (51, ("cf_j_thumb02_L", "cm_j_thumb02_L")),
    (52, ("cf_j_thumb03_L", "cm_j_thumb03_L")),
    (54, ("cf_j_index01_L", "cm_j_index01_L")),
    (55, ("cf_j_index02_L", "cm_j_index02_L")),
    (56, ("cf_j_index03_L", "cm_j_index03_L")),
    (58, ("cf_j_middle01_L", "cm_j_middle01_L")),
    (59, ("cf_j_middle02_L", "cm_j_middle02_L")),
    (60, ("cf_j_middle03_L", "cm_j_middle03_L")),
    (62, ("cf_j_ring01_L", "cm_j_ring01_L")),
    (63, ("cf_j_ring02_L", "cm_j_ring02_L")),
    (64, ("cf_j_ring03_L", "cm_j_ring03_L")),
    (66, ("cf_j_little01_L", "cm_j_little01_L")),
    (67, ("cf_j_little02_L", "cm_j_little02_L")),
    (68, ("cf_j_little03_L", "cm_j_little03_L")),
    # Right Fingers
    (74, ("cf_j_thumb01_R", "cm_j_thumb01_R")),
    (75, ("cf_j_thumb02_R", "cm_j_thumb02_R")),
    (76, ("cf_j_thumb03_R", "cm_j_thumb03_R")),
    (78, ("cf_j_index01_R", "cm_j_index01_R")),
    (79, ("cf_j_index02_R", "cm_j_index02_R")),
    (80, ("cf_j_index03_R", "cm_j_index03_R")),
    (82, ("cf_j_middle01_R", "cm_j_middle01_R")),
    (83, ("cf_j_middle02_R", "cm_j_middle02_R")),
    (84, ("cf_j_middle03_R", "cm_j_middle03_R")),
    (86, ("cf_j_ring01_R", "cm_j_ring01_R")),
    (87, ("cf_j_ring02_R", "cm_j_ring02_R")),
    (88, ("cf_j_ring03_R", "cm_j_ring03_R")),
    (90, ("cf_j_little01_R", "cm_j_little01_R")),
    (91, ("cf_j_little02_R", "cm_j_little02_R")),
    (92, ("cf_j_little03_R", "cm_j_little03_R")),
]


def _ensure_hik_loaded() -> bool:
    try:
        if not cmds.pluginInfo("mayaHIK", query=True, loaded=True):
            cmds.loadPlugin("mayaHIK", quiet=True)
        mel.eval("hikInitGlobals;")
        return True
    except Exception:
        try:
            mel.eval("HIKCharacterControlsTool;")
            return True
        except Exception:
            return False


def build_humanik_rig(
    char_name: str,
    bone_name_to_node: Dict[str, str],
    create_control_rig: bool = True,
    out_ledger: Optional[List[dict]] = None,
) -> Optional[str]:
    """Create and lock a Maya HumanIK Character Definition for the imported KK skeleton.

    Args:
        char_name: Character base name.
        bone_name_to_node: Mapping from original Unity bone name (e.g. 'cf_j_hips') to Maya joint path.
        create_control_rig: If True, also generate the full Maya HIK Control Rig.

    Returns:
        The created HIK character node name, or None if HIK could not be initialized.
    """
    if not _ensure_hik_loaded():
        cmds.warning("[KK_Maya] Failed to load mayaHIK plugin; skipping HumanIK setup.")
        if out_ledger is not None:
            from .auto_skin import make_rig_ledger_entry
            out_ledger.append(make_rig_ledger_entry(
                "RIG_HIK_BUILD_FALLBACK", char_name,
                "无法加载 mayaHIK 插件，跳过 HumanIK 绑定并保留变形骨", "keep_clean_deform_joints",
                severity="warn", recoverable=True,
            ))
        return None

    hik_name = sanitize_maya_name(char_name + "_HIK")
    if cmds.objExists(hik_name):
        try:
            cmds.delete(hik_name)
        except Exception:
            pass

    try:
        char_node = mel.eval(f'hikCreateCharacter("{hik_name}");')
    except Exception as exc:
        cmds.warning(f"[KK_Maya] hikCreateCharacter failed: {exc}")
        if out_ledger is not None:
            from .auto_skin import make_rig_ledger_entry
            out_ledger.append(make_rig_ledger_entry(
                "RIG_HIK_BUILD_FALLBACK", char_name,
                f"hikCreateCharacter 失败，保留变形骨：{exc}", "keep_clean_deform_joints",
                severity="warn", recoverable=True,
            ))
        return None

    mapped = 0
    for hik_id, candidates in KK_TO_HIK_MAP:
        target_joint = None
        for cand in candidates:
            if cand in bone_name_to_node and cmds.objExists(bone_name_to_node[cand]):
                target_joint = bone_name_to_node[cand]
                break
        if target_joint:
            try:
                mel.eval(f'setCharacterObject("{target_joint}", "{char_node}", {hik_id}, 0);')
                mapped += 1
            except Exception as exc:
                cmds.warning(f"[KK_Maya] Failed mapping HIK slot {hik_id} -> {target_joint}: {exc}")

    if mapped < 15:
        cmds.warning(f"[KK_Maya] Only mapped {mapped} HumanIK joints; skeleton may be incomplete.")
        try:
            if cmds.objExists(char_node):
                cmds.delete(char_node)
        except Exception:
            pass
        if out_ledger is not None:
            from .auto_skin import make_rig_ledger_entry
            out_ledger.append(make_rig_ledger_entry(
                "RIG_HIK_BUILD_FALLBACK", char_name,
                f"仅映射 {mapped} 根 HIK 骨骼（<15），已回滚 HIK 并保留变形骨", "keep_clean_deform_joints",
                severity="warn", recoverable=True, detail={"mapped": mapped},
            ))
        return None

    # Set current HIK character & lock definition explicitly if unlocked
    try:
        mel.eval(f'hikSetCurrentCharacter("{char_node}");')
        is_locked = 0
        try:
            is_locked = int(mel.eval(f'hikIsDefinitionLocked("{char_node}");'))
        except Exception:
            is_locked = 0
        if not is_locked:
            mel.eval("hikToggleLockDefinition();")
    except Exception as exc:
        cmds.warning(f"[KK_Maya] Could not lock HIK definition (check T-pose): {exc}")
        return char_node

    if create_control_rig:
        try:
            mel.eval("hikCreateControlRig();")
            mel.eval(f'hikSetCurrentCharacter("{char_node}");')
            mel.eval("hikUpdateCurrentSourceFromUI();")
        except Exception as exc:
            cmds.warning(f"[KK_Maya] HIK Control Rig creation warning: {exc}")

    return char_node
