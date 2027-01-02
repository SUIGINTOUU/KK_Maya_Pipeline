"""Outfit slot, garment Off/Half/On, and grabbable accessory controllers."""
from __future__ import annotations

import json
import math
import re
from typing import Dict, List, Optional, Tuple

import maya.cmds as cmds

from .auto_skin import make_rig_ledger_entry
from .materials import sanitize_maya_name, wire_body_alpha_mask_switcher
from .rig_sizing import (
    _add_template_label,
    _make_nurbs_box_ctrl,
    _sanitize_enum_label,
    _set_color,
    classify_anatomical_zone,
    measure_character_metrics,
    readable_ascii_name,
    tag_char_display_name,
)


CLOTHES_ATTR_INFO = [
    ("top", "Top"),
    ("bot", "Bottom"),
    ("bra", "Bra"),
    ("shorts", "Shorts"),
    ("gloves", "Gloves"),
    ("panst", "Pantyhose"),
    ("socks", "Socks"),
    ("shoes_inner", "ShoesInner"),
    ("shoes_outer", "ShoesOuter"),
]

_CLOTHES_NICE = {
    "Top": "上衣",
    "Bottom": "下装",
    "Bra": "内衣",
    "Shorts": "内裤",
    "Gloves": "手套",
    "Pantyhose": "丝袜",
    "Socks": "袜子",
    "ShoesInner": "室内鞋",
    "ShoesOuter": "室外鞋",
}


_BINDING_KIND_TO_CTRL_ATTR: Dict[str, str] = {k: v for k, v in CLOTHES_ATTR_INFO}


def _build_acc_state_gate_plug(
    ctrl: str,
    garment_attr: str,
    show_off: bool,
    show_half: bool,
    show_on: bool,
    node_prefix: str,
) -> Optional[str]:
    """Create 1 lightweight native condition node for CTRL_Outfit.<garment_attr> (0=Off,1=Half,2=On).

    Returns output plug string, 'CONST_0' if always hidden, or None if always visible.
    """
    if show_off and show_half and show_on:
        return None
    if not show_off and not show_half and not show_on:
        return "CONST_0"
    if not garment_attr or not cmds.attributeQuery(garment_attr, node=ctrl, exists=True):
        return None

    # Map (show_off, show_half, show_on) -> (operation, secondTerm)
    # Maya condition ops: 0=Equal, 1=NotEqual, 3=GreaterOrEqual, 5=LessOrEqual
    cfg_map = {
        (False, False, True): (0, 2),
        (False, True, True): (3, 1),
        (True, True, False): (5, 1),
        (True, False, False): (0, 0),
        (False, True, False): (0, 1),
        (True, False, True): (1, 1),
    }
    op_term = cfg_map.get((bool(show_off), bool(show_half), bool(show_on)))
    if op_term is None:
        return None
    cond = cmds.createNode("condition", name=sanitize_maya_name(f"{node_prefix}_accStateCond"))
    cmds.setAttr(f"{cond}.operation", op_term[0])
    cmds.setAttr(f"{cond}.secondTerm", op_term[1])
    cmds.setAttr(f"{cond}.colorIfTrueR", 1.0)
    cmds.setAttr(f"{cond}.colorIfFalseR", 0.0)
    cmds.connectAttr(f"{ctrl}.{garment_attr}", f"{cond}.firstTerm", force=True)
    return f"{cond}.outColorR"


def _find_body_mesh_in_root(root_group: str) -> Optional[str]:
    if not root_group or not cmds.objExists(root_group):
        return None
    for tr in cmds.listRelatives(root_group, allDescendents=True, type="transform", fullPath=True) or []:
        short = tr.split("|")[-1].split(":")[-1].lower()
        if "o_body" not in short:
            continue
        shps = [
            s for s in (cmds.listRelatives(tr, shapes=True, type="mesh", fullPath=True) or [])
            if not cmds.getAttr(f"{s}.intermediateObject")
        ]
        if shps:
            return tr
    return None


def wire_clothed_body_fit_drivers(
    outfit_ctrl: str,
    outfits_meta: List[dict],
    outfit_slot_groups: Dict[int, dict],
    body_tr: Optional[str],
    prefix: str,
    slot_conds: Optional[Dict[int, str]] = None,
) -> Dict[str, object]:
    """Wire o_body_a `ClothedBodyFit_s{slot}_{full|bra}` blendShape targets via pure DG nodes.

    When both `_full` and `_bra` exist on a slot, `Top=On` activates `_full` and mutually
    excludes `_bra` (zero double-stacking). Writes `kkClothedBodyFitMap` JSON on `outfit_ctrl`.
    """
    result: Dict[str, object] = {"wired": [], "slot_map": {}}
    if not outfit_ctrl or not cmds.objExists(outfit_ctrl) or not body_tr or not cmds.objExists(body_tr):
        return result

    bs_nodes = [h for h in (cmds.listHistory(body_tr, pdo=True) or []) if cmds.nodeType(h) == "blendShape"]
    if not bs_nodes:
        return result

    pat = re.compile(r"^ClothedBodyFit_s(\d+)_(full|bra)$")
    found: Dict[Tuple[int, str], Tuple[str, str]] = {}
    for bs in bs_nodes:
        pairs = cmds.aliasAttr(bs, q=True) or []
        for i in range(0, len(pairs) - 1, 2):
            alias = str(pairs[i])
            m = pat.match(alias)
            if m:
                found[(int(m.group(1)), m.group(2))] = (bs, alias)
    if not found:
        return result

    def _make_eq2_cond(attr_name: str, name_tag: str) -> str:
        c = cmds.createNode("condition", name=sanitize_maya_name(name_tag))
        cmds.setAttr(f"{c}.operation", 0)
        cmds.setAttr(f"{c}.secondTerm", 2.0)
        cmds.setAttr(f"{c}.colorIfTrueR", 1.0)
        cmds.setAttr(f"{c}.colorIfFalseR", 0.0)
        cmds.connectAttr(f"{outfit_ctrl}.{attr_name}", f"{c}.firstTerm", force=True)
        return c

    def _mul(plug_a: str, plug_b: str, name_tag: str) -> str:
        md = cmds.createNode("multiplyDivide", name=sanitize_maya_name(name_tag))
        cmds.connectAttr(plug_a, f"{md}.input1X", force=True)
        cmds.connectAttr(plug_b, f"{md}.input2X", force=True)
        return f"{md}.outputX"

    slot_map: Dict[str, dict] = {}
    wired_list: List[str] = []
    for sel_idx, om in enumerate(outfits_meta):
        slot_idx = int(om.get("slotIndex", sel_idx))
        full_e = found.get((slot_idx, "full"))
        bra_e = found.get((slot_idx, "bra"))
        if not full_e and not bra_e:
            continue

        sc = (slot_conds or {}).get(sel_idx)
        if sc and cmds.objExists(sc):
            slot_plug = f"{sc}.outColorR"
        else:
            sc = cmds.createNode("condition", name=sanitize_maya_name(f"{prefix}_cbf_s{sel_idx}_slotC"))
            cmds.setAttr(f"{sc}.operation", 0)
            cmds.setAttr(f"{sc}.secondTerm", float(sel_idx))
            cmds.setAttr(f"{sc}.colorIfTrueR", 1.0)
            cmds.setAttr(f"{sc}.colorIfFalseR", 0.0)
            cmds.connectAttr(f"{outfit_ctrl}.OutfitSlot", f"{sc}.firstTerm", force=True)
            slot_plug = f"{sc}.outColorR"

        clothes_map = (outfit_slot_groups.get(slot_idx) or {}).get("clothes") or {}
        has_top = bool(clothes_map.get("top"))
        has_bra = bool(clothes_map.get("bra"))

        top_target_name = ""
        bra_target_name = ""
        bs_name_used = ""

        if full_e and bra_e:
            c_top = _make_eq2_cond("Top", f"{prefix}_cbf_s{sel_idx}_topOnC")
            c_bra = _make_eq2_cond("Bra", f"{prefix}_cbf_s{sel_idx}_braOnC")
            full_out = _mul(slot_plug, f"{c_top}.outColorR", f"{prefix}_cbf_s{sel_idx}_fullMD")
            cmds.connectAttr(full_out, f"{full_e[0]}.{full_e[1]}", force=True)

            rev_top = cmds.createNode("reverse", name=sanitize_maya_name(f"{prefix}_cbf_s{sel_idx}_noTopR"))
            cmds.connectAttr(f"{c_top}.outColorR", f"{rev_top}.inputX", force=True)
            bra_gate = _mul(slot_plug, f"{c_bra}.outColorR", f"{prefix}_cbf_s{sel_idx}_braGateMD")
            bra_out = _mul(bra_gate, f"{rev_top}.outputX", f"{prefix}_cbf_s{sel_idx}_braExclMD")
            cmds.connectAttr(bra_out, f"{bra_e[0]}.{bra_e[1]}", force=True)

            bs_name_used = full_e[0]
            top_target_name = full_e[1]
            bra_target_name = bra_e[1]
            wired_list.extend([full_e[1], bra_e[1]])
        elif full_e:
            if has_bra and not has_top:
                c_bra = _make_eq2_cond("Bra", f"{prefix}_cbf_s{sel_idx}_braOnC")
                full_out = _mul(slot_plug, f"{c_bra}.outColorR", f"{prefix}_cbf_s{sel_idx}_fullMD")
                bra_target_name = full_e[1]
            else:
                c_top = _make_eq2_cond("Top", f"{prefix}_cbf_s{sel_idx}_topOnC")
                full_out = _mul(slot_plug, f"{c_top}.outColorR", f"{prefix}_cbf_s{sel_idx}_fullMD")
                top_target_name = full_e[1]
            cmds.connectAttr(full_out, f"{full_e[0]}.{full_e[1]}", force=True)
            bs_name_used = full_e[0]
            wired_list.append(full_e[1])
        elif bra_e:
            c_bra = _make_eq2_cond("Bra", f"{prefix}_cbf_s{sel_idx}_braOnC")
            bra_gate = _mul(slot_plug, f"{c_bra}.outColorR", f"{prefix}_cbf_s{sel_idx}_braGateMD")
            if has_top:
                c_top = _make_eq2_cond("Top", f"{prefix}_cbf_s{sel_idx}_topOnC")
                rev_top = cmds.createNode("reverse", name=sanitize_maya_name(f"{prefix}_cbf_s{sel_idx}_noTopR"))
                cmds.connectAttr(f"{c_top}.outColorR", f"{rev_top}.inputX", force=True)
                bra_out = _mul(bra_gate, f"{rev_top}.outputX", f"{prefix}_cbf_s{sel_idx}_braExclMD")
            else:
                bra_out = bra_gate
            cmds.connectAttr(bra_out, f"{bra_e[0]}.{bra_e[1]}", force=True)
            bs_name_used = bra_e[0]
            bra_target_name = bra_e[1]
            wired_list.append(bra_e[1])

        slot_map[str(sel_idx)] = {
            "slot_idx": slot_idx,
            "bs_node": bs_name_used,
            "top_target": top_target_name,
            "bra_target": bra_target_name,
        }

    if slot_map:
        if not cmds.attributeQuery("kkClothedBodyFitMap", node=outfit_ctrl, exists=True):
            cmds.addAttr(outfit_ctrl, longName="kkClothedBodyFitMap", dataType="string", keyable=False)
        cmds.setAttr(f"{outfit_ctrl}.kkClothedBodyFitMap", json.dumps(slot_map, ensure_ascii=False), type="string")

    result["wired"] = wired_list
    result["slot_map"] = slot_map
    return result


def _is_export_inactive(node: str) -> bool:
    """Return True if node carries kkExportInactive=True written by exporter/importer."""
    if not node or not cmds.objExists(node):
        return False
    if cmds.attributeQuery("kkExportInactive", node=node, exists=True):
        try:
            return bool(cmds.getAttr(f"{node}.kkExportInactive"))
        except Exception:
            return False
    return False


def _enforce_inactive_subtree_hidden(root_node: str) -> None:
    """Ensure any kkExportInactive=True transform/mesh stays visibility=0 with no incoming driver."""
    if not root_node or not cmds.objExists(root_node):
        return
    nodes = [root_node] + (cmds.listRelatives(root_node, allDescendents=True, type="transform", fullPath=True) or [])
    for n in nodes:
        if _is_export_inactive(n):
            try:
                vp = f"{n}.visibility"
                for src in cmds.listConnections(vp, s=True, d=False, plugs=True) or []:
                    cmds.disconnectAttr(src, vp)
                if cmds.getAttr(vp, lock=True):
                    cmds.setAttr(vp, lock=False)
                cmds.setAttr(vp, 0)
            except Exception:
                pass


def build_outfit_controller(
    outfits_meta: List[dict],
    outfit_slot_groups: Dict[int, dict],
    body_shaders: List[str],
    base_dir: str,
    root_group: str,
    prefix: str,
    bone_name_to_node: Optional[Dict[str, str]] = None,
    char_name: str = "",
    body_tr: Optional[str] = None,
) -> Optional[str]:
    """Create CTRL_Outfit and wire OutfitSlot + Off/Half/On + Accessories + Auto BodyAlphaMask + AutoFlattenNipple."""
    if not outfits_meta:
        return None

    metrics = measure_character_metrics(bone_name_to_node)
    hs = metrics["h_scale"]
    ctrl_name = sanitize_maya_name(f"{prefix}_CTRL_Outfit")
    ctrl_x = max(34.0 * hs, metrics["shd_half_w"] + 28.0 * hs)
    ctrl = _make_nurbs_box_ctrl(ctrl_name, pos=(ctrl_x, metrics["hips_y"] + 4.0 * hs, 0.0), size=8.5 * hs, color_idx=17)
    ctrl = cmds.ls(cmds.parent(ctrl, root_group)[0], long=True)[0]
    _add_template_label("OUTFIT", (0.0, 5.4 * hs, 0.0), 0.62 * hs, ctrl, f"{prefix}_outfitLbl")
    if char_name:
        tag_char_display_name(ctrl, char_name)

    enum_labels = []
    seen_labels = set()
    for i, om in enumerate(outfits_meta):
        lbl = _sanitize_enum_label(om.get("name", f"Slot_{i}"), i)
        if lbl in seen_labels:
            lbl = f"{lbl}_{i}"
        seen_labels.add(lbl)
        enum_labels.append(lbl)

    cmds.addAttr(ctrl, longName="OutfitSlot", niceName="服装槽位", attributeType="enum", enumName=":".join(enum_labels), defaultValue=0, keyable=True)

    for _, attr_name in CLOTHES_ATTR_INFO:
        cmds.addAttr(
            ctrl,
            longName=attr_name,
            niceName=_CLOTHES_NICE.get(attr_name, attr_name),
            attributeType="enum",
            enumName="Off:Half:On",
            defaultValue=2,
            keyable=True,
        )

    cmds.addAttr(ctrl, longName="Accessories", niceName="显示饰品", attributeType="bool", defaultValue=True, keyable=True)
    cmds.addAttr(ctrl, longName="BodyAlphaMask", niceName="身体防穿模遮罩", attributeType="enum", enumName="Off:Auto:ForceOn", defaultValue=1, keyable=True)
    cmds.addAttr(ctrl, longName="AutoFlattenNipple", niceName="穿衣自动收平乳头", attributeType="bool", defaultValue=True, keyable=True)
    cmds.addAttr(ctrl, longName="AutoFitBody", niceName="穿衣全身自动防穿模", attributeType="bool", defaultValue=False, keyable=True)
    cmds.addAttr(ctrl, longName="BodyFitStrength", niceName="穿衣防穿模收缩强度", attributeType="double", min=0.0, max=2.0, defaultValue=1.0, keyable=True)
    cmds.addAttr(ctrl, longName="ClothesOffset", niceName="衣服整体外扩贴合", attributeType="double", min=-0.5, max=2.0, defaultValue=0.0, keyable=True)
    for _ln, _nn in (
        ("TopOffset", "上衣外扩"),
        ("BraOffset", "内衣外扩"),
        ("BotOffset", "下装外扩"),
        ("ShortsOffset", "内裤外扩"),
        ("LimbsOffset", "手袜鞋外扩"),
    ):
        cmds.addAttr(ctrl, longName=_ln, niceName=_nn, attributeType="double", min=-0.5, max=2.0, defaultValue=0.0, keyable=True)

    outfit_masks: List[Tuple[int, str]] = []
    slot_conds: Dict[int, str] = {}
    has_lower_garments = False

    for sel_idx, om in enumerate(outfits_meta):
        slot_idx = int(om.get("slotIndex", sel_idx))
        outfit_masks.append((sel_idx, om.get("bodyAlphaMask", "")))

        slot_data = outfit_slot_groups.get(slot_idx)
        if not slot_data:
            continue

        slot_cond = cmds.createNode("condition", name=sanitize_maya_name(f"{prefix}_slot{sel_idx}_cond"))
        cmds.setAttr(f"{slot_cond}.operation", 0)
        cmds.setAttr(f"{slot_cond}.secondTerm", sel_idx)
        cmds.setAttr(f"{slot_cond}.colorIfTrueR", 1.0)
        cmds.setAttr(f"{slot_cond}.colorIfFalseR", 0.0)
        cmds.connectAttr(f"{ctrl}.OutfitSlot", f"{slot_cond}.firstTerm", force=True)
        slot_conds[sel_idx] = slot_cond

        slot_root = slot_data.get("root")
        if slot_root and cmds.objExists(slot_root):
            cmds.connectAttr(f"{slot_cond}.outColorR", f"{slot_root}.visibility", force=True)

        clothes_map = slot_data.get("clothes", {})
        for kind_key, attr_name in CLOTHES_ATTR_INFO:
            cdata = clothes_map.get(kind_key)
            if not cdata:
                continue
            if kind_key in ("bot", "shorts"):
                has_lower_garments = True
            on_grp = cdata.get("on_grp")
            half_grp = cdata.get("half_grp")
            has_half = bool(cdata.get("has_half", False)) and bool(half_grp)

            if on_grp and cmds.objExists(on_grp):
                _enforce_inactive_subtree_hidden(on_grp)
                if _is_export_inactive(on_grp):
                    cmds.setAttr(f"{on_grp}.visibility", 0)
                else:
                    on_cond = cmds.createNode("condition", name=sanitize_maya_name(f"{prefix}_s{sel_idx}_{kind_key}_onCond"))
                    if has_half:
                        cmds.setAttr(f"{on_cond}.operation", 0)
                        cmds.setAttr(f"{on_cond}.secondTerm", 2)
                    else:
                        cmds.setAttr(f"{on_cond}.operation", 3)
                        cmds.setAttr(f"{on_cond}.secondTerm", 1)
                    cmds.setAttr(f"{on_cond}.colorIfTrueR", 1.0)
                    cmds.setAttr(f"{on_cond}.colorIfFalseR", 0.0)
                    cmds.connectAttr(f"{ctrl}.{attr_name}", f"{on_cond}.firstTerm", force=True)
                    cmds.connectAttr(f"{on_cond}.outColorR", f"{on_grp}.visibility", force=True)

            if has_half and half_grp and cmds.objExists(half_grp):
                _enforce_inactive_subtree_hidden(half_grp)
                if _is_export_inactive(half_grp):
                    cmds.setAttr(f"{half_grp}.visibility", 0)
                else:
                    half_cond = cmds.createNode("condition", name=sanitize_maya_name(f"{prefix}_s{sel_idx}_{kind_key}_halfCond"))
                    cmds.setAttr(f"{half_cond}.operation", 0)
                    cmds.setAttr(f"{half_cond}.secondTerm", 1)
                    cmds.setAttr(f"{half_cond}.colorIfTrueR", 1.0)
                    cmds.setAttr(f"{half_cond}.colorIfFalseR", 0.0)
                    cmds.connectAttr(f"{ctrl}.{attr_name}", f"{half_cond}.firstTerm", force=True)
                    cmds.connectAttr(f"{half_cond}.outColorR", f"{half_grp}.visibility", force=True)

        acc_grp = slot_data.get("acc_grp")
        if acc_grp and cmds.objExists(acc_grp):
            info_by_idx = {int(ai.get("acc_index", -1)): ai for ai in slot_data.get("accessories_info", [])}
            acc_state_by_idx: Dict[int, dict] = {}
            for st_rule in slot_data.get("accessory_states", []) or []:
                if isinstance(st_rule, dict) and "accIndex" in st_rule:
                    acc_state_by_idx[int(st_rule["accIndex"])] = st_rule
            acc_items = slot_data.get("acc_items", [])
            has_hair_acc = any(
                _classify_accessory_semantics(info_by_idx.get(int(a_idx), {"name": a_name}))[0]
                for a_idx, a_name, _, _ in acc_items
            )
            if not has_hair_acc and not _is_export_inactive(acc_grp):
                cmds.connectAttr(f"{ctrl}.Accessories", f"{acc_grp}.visibility", force=True)

            for a_idx, a_name, a_node, a_vis in acc_items:
                if not a_node or not cmds.objExists(a_node):
                    continue
                _enforce_inactive_subtree_hidden(a_node)
                if _is_export_inactive(a_node):
                    cmds.setAttr(f"{a_node}.visibility", 0)
                    continue
                ainfo = info_by_idx.get(int(a_idx), {"name": a_name, "acc_index": a_idx})
                is_hair_like, sem_type = _classify_accessory_semantics(ainfo)
                acc_attr = sanitize_maya_name(f"Shipin_{a_idx:02d}", f"Shipin_{a_idx:02d}")
                if not cmds.attributeQuery(acc_attr, node=ctrl, exists=True):
                    _sem_nice = {
                        "hair_ornament": "头饰",
                        "ear_horn_head": "头饰",
                        "ear_ornament": "耳饰",
                        "glasses_face": "面饰",
                        "neck_accessory": "颈饰",
                        "chest_back_accessory": "胸饰",
                        "waist_accessory": "腰饰",
                        "hand_prop": "手饰",
                        "leg_accessory": "腿饰",
                    }
                    if is_hair_like:
                        nice_acc = f"头发饰品_{a_idx:02d}"
                    else:
                        nice_acc = f"{_sem_nice.get(sem_type, '饰品')}_{a_idx:02d}"
                    cmds.addAttr(
                        ctrl,
                        longName=acc_attr,
                        niceName=nice_acc,
                        attributeType="bool",
                        defaultValue=bool(a_vis),
                        keyable=True,
                    )
                try:
                    factors: List[str] = [f"{ctrl}.{acc_attr}"]
                    if has_hair_acc and not is_hair_like:
                        factors.append(f"{ctrl}.Accessories")

                    st_rule = acc_state_by_idx.get(int(a_idx))
                    if st_rule:
                        b_kind = str(st_rule.get("bindingKind", "") or "")
                        g_attr = _BINDING_KIND_TO_CTRL_ATTR.get(b_kind, "")
                        gate_plug = _build_acc_state_gate_plug(
                            ctrl,
                            g_attr,
                            bool(st_rule.get("showOff", True)),
                            bool(st_rule.get("showHalf", True)),
                            bool(st_rule.get("showOn", True)),
                            f"{prefix}_s{sel_idx}_acc{a_idx:02d}",
                        )
                        if gate_plug == "CONST_0":
                            cmds.setAttr(f"{a_node}.visibility", 0)
                            factors = []
                        elif gate_plug:
                            factors.append(gate_plug)
                            try:
                                if not cmds.attributeQuery("kkAccStateBinding", node=a_node, exists=True):
                                    cmds.addAttr(a_node, longName="kkAccStateBinding", dataType="string", keyable=False)
                                cmds.setAttr(f"{a_node}.kkAccStateBinding", g_attr, type="string")
                            except Exception:
                                pass

                    if len(factors) == 1:
                        cmds.connectAttr(factors[0], f"{a_node}.visibility", force=True)
                    elif len(factors) == 2:
                        vis_md = cmds.createNode(
                            "multiplyDivide",
                            name=sanitize_maya_name(f"{prefix}_s{sel_idx}_acc{a_idx:02d}_visMD"),
                        )
                        cmds.connectAttr(factors[0], f"{vis_md}.input1X", force=True)
                        cmds.connectAttr(factors[1], f"{vis_md}.input2X", force=True)
                        cmds.connectAttr(f"{vis_md}.outputX", f"{a_node}.visibility", force=True)
                    elif len(factors) >= 3:
                        vis_md1 = cmds.createNode(
                            "multiplyDivide",
                            name=sanitize_maya_name(f"{prefix}_s{sel_idx}_acc{a_idx:02d}_visMD1"),
                        )
                        vis_md2 = cmds.createNode(
                            "multiplyDivide",
                            name=sanitize_maya_name(f"{prefix}_s{sel_idx}_acc{a_idx:02d}_visMD2"),
                        )
                        cmds.connectAttr(factors[0], f"{vis_md1}.input1X", force=True)
                        cmds.connectAttr(factors[1], f"{vis_md1}.input2X", force=True)
                        cmds.connectAttr(f"{vis_md1}.outputX", f"{vis_md2}.input1X", force=True)
                        cmds.connectAttr(factors[2], f"{vis_md2}.input2X", force=True)
                        cmds.connectAttr(f"{vis_md2}.outputX", f"{a_node}.visibility", force=True)
                except Exception:
                    pass

    if body_shaders and outfit_masks:
        try:
            wire_body_alpha_mask_switcher(
                body_shaders,
                outfit_masks,
                base_dir,
                ctrl,
                prefix,
                has_lower_garments=has_lower_garments,
            )
        except Exception as exc:
            cmds.warning(f"[KK_Maya] Body Alpha Mask switcher warning: {exc}")

    eff_body = body_tr if (body_tr and cmds.objExists(body_tr)) else _find_body_mesh_in_root(root_group)
    if eff_body:
        try:
            wire_clothed_body_fit_drivers(
                ctrl, outfits_meta, outfit_slot_groups, eff_body, prefix, slot_conds=slot_conds
            )
        except Exception as exc:
            cmds.warning(f"[KK_Maya] ClothedBodyFit driver warning: {exc}")

    return ctrl


_ORNAMENT_KW = (
    "fashi", "toushi", "kanzashi", "hairpin", "hairclip", "hairband", "headband",
    "ribbon", "bow", "crown", "tiara", "hat", "cap", "beret", "veil", "flower",
    "pin", "clip", "comb", "barrette", "ornament",
    "发饰", "头饰", "发卡", "发夹", "发箍", "髪飾", "蝴蝶结", "王冠", "帽", "花", "簪",
)
_HAIR_IN_ACC_KW = (
    "hair", "toufa", "kami", "bang", "ahoge", "twin", "pony", "braid",
    "头发", "发型", "刘海", "前髪", "後髪",
)
_CORE_SKELETON_PREFIXES = ("cf_j_", "cm_j_", "cf_s_", "cm_s_", "cf_d_", "cm_d_")


def _classify_accessory_semantics(
    acc_info: dict,
    bone_id_to_node: Optional[Dict[int, str]] = None,
) -> Tuple[bool, str]:
    """Return (is_hair_like, semantic_type) using v4.2.1/v5.0.1 metadata with attach_slot override & fallback."""
    src_slot = acc_info.get("source_slot") or acc_info.get("sourceSlot") or {}
    if not isinstance(src_slot, dict):
        src_slot = {}
    sem_raw = str(acc_info.get("semantic_type") or src_slot.get("semanticType") or "").lower()
    if bool(acc_info.get("is_hair_like", False)) or bool(src_slot.get("isHairLike", False)) or sem_raw == "hair_in_acc":
        return True, "hair_in_acc"

    attach_slot = str(acc_info.get("attach_slot", "") or "").lower()
    if attach_slot.startswith(("a_n_earrings",)):
        return False, "ear_ornament"
    if attach_slot.startswith(("a_n_megane", "a_n_nose", "a_n_mouth")):
        return False, "glasses_face"
    if attach_slot.startswith(("a_n_neck",)):
        return False, "neck_accessory"
    if attach_slot.startswith(("a_n_bust", "a_n_back", "a_n_shoulder")):
        return False, "chest_back_accessory"
    if attach_slot.startswith(("a_n_waist",)):
        return False, "waist_accessory"
    if attach_slot.startswith(("a_n_hand", "a_n_wrist", "a_n_arm", "a_n_index", "a_n_mid", "a_n_ring", "a_n_thumb", "a_n_little")):
        return False, "hand_prop"
    if attach_slot.startswith(("a_n_leg", "a_n_ankle", "a_n_foot")):
        return False, "leg_accessory"

    if sem_raw in ("hair_ornament", "ear_horn_head", "glasses_face", "tail_wing_back", "hand_prop"):
        return False, sem_raw

    name_low = str(acc_info.get("name", "") or "").lower()
    if any(k in name_low for k in _ORNAMENT_KW):
        return False, "hair_ornament"

    if any(k in name_low for k in _HAIR_IN_ACC_KW):
        part_meshes = [m for m in acc_info.get("part_meshes", []) if m and cmds.objExists(m)]
        total_verts = 0
        for m in part_meshes:
            try:
                total_verts += int(cmds.polyEvaluate(m, v=True) or 0)
            except Exception:
                pass
        if total_verts >= 1500 or len(part_meshes) >= 2 or len(acc_info.get("bone_ids", [])) >= 8:
            return True, "hair_in_acc"

    attach_slot = str(acc_info.get("attach_slot", "") or "").lower()
    if attach_slot.startswith(("a_n_head", "a_n_hair")):
        return False, "hair_ornament"
    if bone_id_to_node:
        for bid in acc_info.get("bone_ids", []):
            jn = bone_id_to_node.get(int(bid))
            if jn and any(k in jn.lower() for k in ("a_n_head", "a_n_hair", "cf_j_head", "cm_j_head")):
                return False, "hair_ornament"
    return False, "accessory"


def _measure_accessory_primary_bounds(
    part_meshes: List[str],
) -> Tuple[Tuple[float, float, float], Tuple[float, float, float], float]:
    """Return ((cx, cy, cz), (hx, hy, hz), ymax_all) focusing on the rigid/main body of skinned headpieces."""
    import maya.api.OpenMaya as om2
    import maya.api.OpenMayaAnim as oma2

    bbs = [cmds.exactWorldBoundingBox(m) for m in part_meshes]
    xmin_a = min(b[0] for b in bbs)
    ymin_a = min(b[1] for b in bbs)
    zmin_a = min(b[2] for b in bbs)
    xmax_a = max(b[3] for b in bbs)
    ymax_a = max(b[4] for b in bbs)
    zmax_a = max(b[5] for b in bbs)

    primary_pts: List[Tuple[float, float, float]] = []
    for m in part_meshes:
        shps = cmds.listRelatives(m, shapes=True, type="mesh", fullPath=True) or []
        if not shps:
            continue
        scs = [x for x in (cmds.listHistory(shps[0]) or []) if cmds.nodeType(x) == "skinCluster"]
        if not scs:
            continue
        try:
            sel = om2.MSelectionList()
            sel.add(scs[0])
            sel.add(shps[0])
            sc_fn = oma2.MFnSkinCluster(sel.getDependNode(0))
            dag = sel.getDagPath(1)
            infs = sc_fn.influenceObjects()
            if len(infs) < 2:
                continue
            w_flat, n_inf = sc_fn.getWeights(dag, om2.MObject.kNullObj)
            n_verts = len(w_flat) // max(1, n_inf)
            if n_verts <= 0:
                continue
            counts = [0] * n_inf
            for vi in range(n_verts):
                base = vi * n_inf
                for ii in range(n_inf):
                    if w_flat[base + ii] > 0.25:
                        counts[ii] += 1
            dangling_kw = (
                "haira_", "hairf", "cloth_", "erzhui", "tousha",
                "qunbai", "skirt", "ribbon", "piaodai", "bianzi", "liuhai",
            )
            best_ii = -1
            best_cnt = -1
            for ii, inf in enumerate(infs):
                sn = inf.partialPathName().split("|")[-1].lower()
                if any(k in sn for k in dangling_kw):
                    continue
                if counts[ii] > best_cnt:
                    best_cnt = counts[ii]
                    best_ii = ii
            if best_ii < 0:
                for ii in range(len(infs)):
                    if counts[ii] > best_cnt:
                        best_cnt = counts[ii]
                        best_ii = ii
            if best_ii >= 0 and best_cnt >= max(20, int(0.20 * n_verts)):
                mpts = om2.MFnMesh(dag).getPoints(om2.MSpace.kWorld)
                for vi in range(n_verts):
                    if w_flat[vi * n_inf + best_ii] > 0.25:
                        p = mpts[vi]
                        primary_pts.append((float(p.x), float(p.y), float(p.z)))
        except Exception:
            pass

    if primary_pts:
        xs = sorted(p[0] for p in primary_pts)
        ys = sorted(p[1] for p in primary_pts)
        zs = sorted(p[2] for p in primary_pts)
        if len(primary_pts) >= 40:
            lo = int(0.05 * (len(primary_pts) - 1))
            hi = int(0.95 * (len(primary_pts) - 1))
            xmin, xmax = xs[lo], xs[hi]
            ymin, ymax = ys[lo], ys[hi]
            zmin, zmax = zs[lo], zs[hi]
        else:
            xmin, xmax = xs[0], xs[-1]
            ymin, ymax = ys[0], ys[-1]
            zmin, zmax = zs[0], zs[-1]
        ymax_primary = ys[-1]
    else:
        xmin, ymin, zmin, xmax, ymax, zmax = xmin_a, ymin_a, zmin_a, xmax_a, ymax_a, zmax_a
        ymax_primary = ymax_a

    cx, cy, cz = (xmin + xmax) * 0.5, (ymin + ymax) * 0.5, (zmin + zmax) * 0.5
    hx, hy, hz = max(0.5, (xmax - xmin) * 0.5), max(0.5, (ymax - ymin) * 0.5), max(0.5, (zmax - zmin) * 0.5)
    return (cx, cy, cz), (hx, hy, hz), float(ymax_primary)


def _mesh_has_skin_cluster(node: str) -> bool:
    if not node or not cmds.objExists(node) or cmds.nodeType(node) != "transform":
        return False
    for shp in cmds.listRelatives(node, shapes=True, type="mesh", fullPath=True) or []:
        if any(cmds.nodeType(x) == "skinCluster" for x in (cmds.listHistory(shp) or [])):
            return True
    return False


def _resolve_accessory_targets(
    acc_info: dict,
    part_meshes: List[str],
    bone_id_to_node: Dict[int, str],
    fallback_parent: str,
) -> Tuple[List[str], str]:
    """Resolve (drive_targets, attach_parent) across ca_slot, non-core root joint, or rigid mesh fallback."""
    bone_nodes: List[str] = []
    for bid in acc_info.get("bone_ids", []):
        jn = bone_id_to_node.get(int(bid))
        if jn and cmds.objExists(jn) and jn not in bone_nodes:
            bone_nodes.append(jn)
    if not bone_nodes:
        for m in part_meshes:
            shps = cmds.listRelatives(m, shapes=True, type="mesh", fullPath=True) or []
            if not shps:
                continue
            for sc in [x for x in (cmds.listHistory(shps[0]) or []) if cmds.nodeType(x) == "skinCluster"]:
                for inf in cmds.skinCluster(sc, q=True, influence=True) or []:
                    fp = (cmds.ls(inf, long=True) or [inf])[0]
                    if fp and cmds.objExists(fp) and fp not in bone_nodes:
                        bone_nodes.append(fp)

    for jn in bone_nodes:
        cur = jn
        while cur and cmds.objExists(cur):
            short = cur.split("|")[-1]
            if "ca_slot" in short.lower():
                pars = cmds.listRelatives(cur, parent=True, fullPath=True) or []
                return [cur], (pars[0] if pars else fallback_parent)
            pars = cmds.listRelatives(cur, parent=True, fullPath=True) or []
            cur = pars[0] if pars else None

    for jn in bone_nodes:
        short = jn.split("|")[-1].lower()
        if short.startswith(_CORE_SKELETON_PREFIXES):
            continue
        highest = jn
        cur = jn
        while cur and cmds.objExists(cur):
            pars = cmds.listRelatives(cur, parent=True, fullPath=True) or []
            if not pars:
                break
            pnode = pars[0]
            pshort = pnode.split("|")[-1].lower()
            if pshort.startswith(_CORE_SKELETON_PREFIXES) or pshort.startswith(("a_n_", "p_cf_", "p_cm_")) or "skeleton_grp" in pshort:
                return [highest], pnode
            highest = pnode
            cur = pnode
        return [highest], fallback_parent

    rigid_meshes = [m for m in part_meshes if not _mesh_has_skin_cluster(m)]
    if not rigid_meshes:
        return [], fallback_parent

    attach_parent = fallback_parent
    for pc in cmds.listConnections(rigid_meshes[0], s=True, d=False, type="parentConstraint") or []:
        tlist = cmds.parentConstraint(pc, q=True, targetList=True) or []
        if tlist and cmds.objExists(tlist[0]):
            attach_parent = tlist[0]
            break
    return rigid_meshes, attach_parent


def _bbox_gap_cm(a: Tuple[float, ...], b: Tuple[float, ...]) -> float:
    dx = max(0.0, max(a[0] - b[3], b[0] - a[3]))
    dy = max(0.0, max(a[1] - b[4], b[1] - a[4]))
    dz = max(0.0, max(a[2] - b[5], b[2] - a[5]))
    return math.sqrt(dx * dx + dy * dy + dz * dz)


def _cluster_bboxes(bbs: List[Tuple[float, ...]], gap_cm: float) -> List[List[int]]:
    n = len(bbs)
    if n <= 1:
        return [[0]] if n == 1 else []
    par = list(range(n))

    def _find(x: int) -> int:
        while par[x] != x:
            par[x] = par[par[x]]
            x = par[x]
        return x

    for i in range(n):
        for j in range(i + 1, n):
            if _bbox_gap_cm(bbs[i], bbs[j]) <= gap_cm:
                ri, rj = _find(i), _find(j)
                if ri != rj:
                    par[rj] = ri
    groups: Dict[int, List[int]] = {}
    for i in range(n):
        groups.setdefault(_find(i), []).append(i)
    return list(groups.values())


def _detect_single_non_core_skin_bone(mesh_tr: str) -> Optional[str]:
    """Return the sole dominant non-core influence bone if >= 99% of mesh skin weight lies on it, else None."""
    import numpy as np
    import maya.api.OpenMaya as om2
    import maya.api.OpenMayaAnim as oma2

    shps = [s for s in (cmds.listRelatives(mesh_tr, shapes=True, type="mesh", fullPath=True) or []) if not cmds.getAttr(f"{s}.intermediateObject")]
    if not shps:
        return None
    scs = [h for h in (cmds.listHistory(shps[0], pdo=True) or []) if cmds.nodeType(h) == "skinCluster"]
    if not scs:
        return None
    try:
        sel = om2.MSelectionList()
        sel.add(scs[0])
        sel.add(shps[0])
        sc_fn = oma2.MFnSkinCluster(sel.getDependNode(0))
        dag = s_dag = sel.getDagPath(1)
        infs = [i.fullPathName() for i in sc_fn.influenceObjects()]
        if not infs:
            return None
        wf, n_inf = sc_fn.getWeights(s_dag, om2.MObject.kNullObj)
        if n_inf <= 0 or len(wf) == 0:
            return None
        w = np.asarray(wf, dtype=np.float32).reshape(-1, n_inf)
        col_means = w.mean(axis=0)
        best_i = int(np.argmax(col_means))
        if float(col_means[best_i]) < 0.99:
            return None
        # Also verify every vertex belongs almost exclusively to that bone (never split blended meshes!)
        if float(w[:, best_i].min()) < 0.95:
            return None
        bone_fp = infs[best_i]
        sn = bone_fp.split("|")[-1].lower()
        if sn.startswith(_CORE_SKELETON_PREFIXES):
            return None
        return bone_fp if cmds.objExists(bone_fp) else None
    except Exception:
        return None


def _cluster_single_rigid_mesh_by_shells(mesh_tr: str, gap_cm: float, attach_bone: Optional[str] = None) -> List[str]:
    """Split a single rigid (or single-bone-skinned) multi-shell accessory mesh ONLY when shell clusters are > gap_cm apart."""
    import numpy as np
    import maya.api.OpenMaya as om2
    from .auto_skin import compute_connected_shells

    is_skinned = _mesh_has_skin_cluster(mesh_tr)
    if is_skinned and not attach_bone:
        return [mesh_tr]
    shps = [s for s in (cmds.listRelatives(mesh_tr, shapes=True, type="mesh", fullPath=True) or []) if not cmds.getAttr(f"{s}.intermediateObject")]
    if not shps:
        return [mesh_tr]
    sel = om2.MSelectionList()
    sel.add(shps[0])
    fn = om2.MFnMesh(sel.getDagPath(0))
    pts = np.array([[p.x, p.y, p.z] for p in fn.getPoints(om2.MSpace.kWorld)], dtype=np.float32)
    _, tv = fn.getTriangles()
    if len(pts) == 0 or not tv:
        return [mesh_tr]
    tris = np.array(tv, dtype=np.int32).reshape(-1, 3)
    shells = compute_connected_shells(len(pts), tris)
    if len(shells) <= 1:
        return [mesh_tr]

    sh_bbs = []
    for sh in shells:
        sp = pts[sh]
        sh_bbs.append((
            float(sp[:, 0].min()), float(sp[:, 1].min()), float(sp[:, 2].min()),
            float(sp[:, 0].max()), float(sp[:, 1].max()), float(sp[:, 2].max()),
        ))
    clusters = _cluster_bboxes(sh_bbs, gap_cm)
    if len(clusters) <= 1:
        return [mesh_tr]

    # Save parent constraints & original parent transform before separating
    orig_pars = cmds.listRelatives(mesh_tr, parent=True, fullPath=True) or []
    orig_parent = orig_pars[0] if orig_pars else None
    saved_targets: List[str] = []
    if is_skinned and attach_bone:
        saved_targets.append(attach_bone)
        # Bake clean geometry copy before removing skinCluster so world pose stays 100% identical
        dup_clean = cmds.ls(cmds.duplicate(mesh_tr, name=sanitize_maya_name(f"{mesh_tr.split('|')[-1]}_splitSrc"))[0], long=True)[0]
        cmds.delete(dup_clean, constructionHistory=True)
        for a in ("tx", "ty", "tz", "rx", "ry", "rz", "sx", "sy", "sz"):
            try:
                cmds.setAttr(f"{dup_clean}.{a}", lock=False)
            except Exception:
                pass
        if orig_parent and cmds.objExists(orig_parent):
            p_cur = cmds.listRelatives(dup_clean, parent=True, fullPath=True) or []
            if not p_cur or p_cur[0] != orig_parent:
                res_p = cmds.parent(dup_clean, orig_parent)
                if res_p:
                    dup_clean = cmds.ls(res_p[0], long=True)[0]
        work_mesh = dup_clean
    else:
        for pc in cmds.listConnections(mesh_tr, s=True, d=False, type="parentConstraint") or []:
            tlist = cmds.parentConstraint(pc, q=True, targetList=True) or []
            if tlist:
                saved_targets.append(tlist[0])
            try:
                cmds.delete(pc)
            except Exception:
                pass
        work_mesh = mesh_tr

    short_base = mesh_tr.split("|")[-1]
    try:
        sep = cmds.polySeparate(work_mesh, ch=False) or []
    except Exception:
        if work_mesh != mesh_tr and cmds.objExists(work_mesh):
            cmds.delete(work_mesh)
        return [mesh_tr]
    sep_trs = [x for x in (cmds.ls(sep, type="transform", long=True) or []) if cmds.listRelatives(x, shapes=True, type="mesh")]
    if len(sep_trs) <= 1:
        if work_mesh != mesh_tr:
            for st in sep_trs:
                if cmds.objExists(st):
                    cmds.delete(st)
            return [mesh_tr]
        return sep_trs or [mesh_tr]

    # Re-unite pieces belonging to the same bbox cluster so close pearls/bows stay with their main piece
    sep_bbs = [tuple(float(v) for v in cmds.exactWorldBoundingBox(t)) for t in sep_trs]
    sep_clusters = _cluster_bboxes(sep_bbs, gap_cm)
    if len(sep_clusters) <= 1:
        if work_mesh != mesh_tr:
            for st in sep_trs:
                if cmds.objExists(st):
                    cmds.delete(st)
            return [mesh_tr]
        # Re-merge back if somehow clustered back to 1
    out_meshes: List[str] = []
    for ci, idxs in enumerate(sep_clusters):
        members = [sep_trs[i] for i in idxs if cmds.objExists(sep_trs[i])]
        if not members:
            continue
        if len(members) > 1:
            merged = cmds.polyUnite(members, ch=False, mergeUVSets=True, name=sanitize_maya_name(f"{short_base}_grp{ci+1}"))[0]
            if orig_parent and cmds.objExists(orig_parent):
                p_cur = cmds.listRelatives(merged, parent=True, fullPath=True) or []
                if not p_cur or p_cur[0] != orig_parent:
                    res_p = cmds.parent(merged, orig_parent)
                    if res_p:
                        merged = res_p[0]
            node = cmds.ls(merged, long=True)[0]
        else:
            node = members[0]
            if orig_parent and cmds.objExists(orig_parent):
                p_cur = cmds.listRelatives(node, parent=True, fullPath=True) or []
                if not p_cur or p_cur[0] != orig_parent:
                    res_p = cmds.parent(node, orig_parent)
                    if res_p:
                        node = res_p[0]
            node = cmds.ls(cmds.rename(node, sanitize_maya_name(f"{short_base}_grp{ci+1}")), long=True)[0]
        if saved_targets and cmds.objExists(saved_targets[0]):
            pc = cmds.parentConstraint(saved_targets[0], node, maintainOffset=True)[0]
            cmds.setAttr(f"{pc}.interpType", 2)
        out_meshes.append(node)
    if is_skinned and attach_bone and len(out_meshes) > 1 and cmds.objExists(mesh_tr):
        # Delete original single-bone skinned mesh now that clean per-cluster meshes exist
        try:
            cmds.delete(mesh_tr)
        except Exception:
            try:
                cmds.setAttr(f"{mesh_tr}.visibility", False)
            except Exception:
                pass
    return out_meshes or [mesh_tr]


def _split_accessory_into_clusters(
    part_meshes: List[str],
    bone_id_to_node: Dict[int, str],
    acc_info: dict,
    hs: float,
) -> List[Tuple[str, List[str], List[str], str]]:
    """Return list of (suffix, cluster_meshes, cluster_drive_targets, cluster_attach_parent)."""
    gap_cm = 3.5 * max(0.3, hs)
    single_skin_bone: Optional[str] = None
    expanded: List[str] = []
    for m in part_meshes:
        if len(part_meshes) == 1:
            if not _mesh_has_skin_cluster(m):
                expanded.extend(_cluster_single_rigid_mesh_by_shells(m, gap_cm))
            else:
                dom_b = _detect_single_non_core_skin_bone(m)
                if dom_b:
                    split_out = _cluster_single_rigid_mesh_by_shells(m, gap_cm, attach_bone=dom_b)
                    if len(split_out) > 1:
                        single_skin_bone = dom_b
                    expanded.extend(split_out)
                else:
                    expanded.append(m)
        else:
            expanded.append(m)

    # Check if a multi-bone skinned mesh has distinct L/R or separated child bones we can drive independently
    if len(expanded) == 1 and _mesh_has_skin_cluster(expanded[0]):
        bone_nodes = []
        for bid in acc_info.get("bone_ids", []):
            jn = bone_id_to_node.get(int(bid))
            if jn and cmds.objExists(jn) and jn not in bone_nodes:
                bone_nodes.append(jn)
        non_core_roots = []
        for jn in bone_nodes:
            sn = jn.split("|")[-1].lower()
            if sn.startswith(_CORE_SKELETON_PREFIXES) or "ca_slot" in sn:
                continue
            pars = cmds.listRelatives(jn, parent=True, fullPath=True) or []
            if pars and any(k in pars[0].split("|")[-1].lower() for k in ("ca_slot", "a_n_", "p_cf_", "p_cm_")):
                if jn not in non_core_roots:
                    non_core_roots.append(jn)
        if len(non_core_roots) >= 2:
            b_bbs = []
            for jn in non_core_roots:
                jp = cmds.xform(jn, q=True, ws=True, t=True)
                b_bbs.append((jp[0], jp[1], jp[2], jp[0], jp[1], jp[2]))
            b_cl = _cluster_bboxes(b_bbs, gap_cm)
            if len(b_cl) >= 2:
                res = []
                b_xs = [sum(cmds.xform(non_core_roots[i], q=True, ws=True, t=True)[0] for i in cl) / len(cl) for cl in b_cl]
                for ci, cl in enumerate(b_cl):
                    tgts = [non_core_roots[i] for i in cl]
                    pars = cmds.listRelatives(tgts[0], parent=True, fullPath=True) or []
                    att = pars[0] if pars else ""
                    if len(b_cl) == 2 and b_xs[0] * b_xs[1] < 0 and abs(b_xs[0] - b_xs[1]) > gap_cm:
                        suf = "_L" if b_xs[ci] > 0 else "_R"
                    else:
                        suf = f"_{ci+1:02d}"
                    res.append((suf, expanded, tgts, att))
                return res

    if len(expanded) <= 1:
        return [("", expanded, [], "")]

    bbs = [tuple(float(v) for v in cmds.exactWorldBoundingBox(m)) for m in expanded]
    clusters = _cluster_bboxes(bbs, gap_cm)
    if len(clusters) <= 1:
        return [("", expanded, [], "")]

    centers_x = [sum((bbs[i][0] + bbs[i][3]) * 0.5 for i in cl) / len(cl) for cl in clusters]
    out: List[Tuple[str, List[str], List[str], str]] = []
    for ci, cl in enumerate(clusters):
        c_meshes = [expanded[i] for i in cl]
        if len(clusters) == 2 and centers_x[0] * centers_x[1] < 0 and abs(centers_x[0] - centers_x[1]) > gap_cm:
            suf = "_L" if centers_x[ci] > 0 else "_R"
        else:
            suf = f"_{ci+1:02d}"
        if single_skin_bone:
            out.append((suf, c_meshes, c_meshes, single_skin_bone))
        else:
            out.append((suf, c_meshes, [], ""))
    return out


def _build_single_acc_ctrl(
    cname: str,
    part_meshes: List[str],
    drive_targets: List[str],
    attach_parent: str,
    acc_info: dict,
    acc_grp: str,
    root_group: str,
    hand_l: Optional[str],
    hand_r: Optional[str],
    head_z: float,
    chest_z: float,
    pelvis_z: float,
    metrics: dict,
    hs: float,
    outfit_ctrl: Optional[str],
    slot_idx: int,
    acc_index: int,
    slot_index_to_selector: Optional[Dict[int, int]],
) -> Optional[str]:
    """Create one grabbable accessory controller for a mesh/bone cluster."""
    drive_targets = [
        t for t in drive_targets
        if t and cmds.objExists(t)
        and not _mesh_has_skin_cluster(t)
        and not any(cmds.getAttr(f"{t}.{a}", lock=True) for a in ("tx", "ty", "tz", "rx", "ry", "rz"))
    ]
    if not drive_targets:
        return None

    (cx, cy, cz), (hx, hy, hz), ymax_primary = _measure_accessory_primary_bounds(part_meshes)
    if cmds.objExists(drive_targets[0]) and cmds.nodeType(drive_targets[0]) == "joint" and len(part_meshes) == 1 and _mesh_has_skin_cluster(part_meshes[0]):
        jp = cmds.xform(drive_targets[0], q=True, ws=True, t=True)
        cx, cy, cz = float(jp[0]), float(jp[1]), float(jp[2])

    off = cmds.group(empty=True, name=f"{cname}_OFF", parent=acc_grp)
    cmds.xform(off, ws=True, t=(cx, cy, cz))

    zone = classify_anatomical_zone(str(acc_info.get("attach_slot", "")), attach_parent, (cx, cy, cz), metrics)
    if (
        zone == "head_crown"
        and abs(cx) < 4.5 * hs
        and max(hx, hz) >= 3.2 * hs
        and ymax_primary >= metrics["head_y"] - 2.0 * hs
    ):
        r_ring = max(4.5 * hs, min(12.5 * hs, max(hx, hz) + 1.4 * hs))
        y_ring = max(hy + 1.0 * hs, min((ymax_primary - cy) + 1.2 * hs, (metrics["head_top_y"] - cy) + 2.5 * hs))
        ctrl = cmds.circle(name=cname, normal=(0, 1, 0), radius=r_ring, ch=False)[0]
        cmds.move(0.0, y_ring, 0.0, f"{ctrl}.cv[*]", r=True, os=True)
        d_s = 1.8 * hs
        d_z = r_ring + 1.4 * hs
        tab_pts = [
            (0.0, y_ring, d_z + d_s), (d_s, y_ring, d_z), (0.0, y_ring, d_z - d_s),
            (-d_s, y_ring, d_z), (0.0, y_ring, d_z + d_s),
        ]
        tab_crv = cmds.curve(degree=1, point=tab_pts, name=f"{cname}_tab")
        tab_shp = cmds.listRelatives(tab_crv, shapes=True, fullPath=True)[0]
        cmds.parent(tab_shp, ctrl, shape=True, relative=True)
        cmds.delete(tab_crv)
        _set_color(ctrl, 17, line_width=2.4, on_top=True)
    elif zone == "ear":
        rad = max(1.4 * hs, min(3.0 * hs, max(hy, hz) + 0.7 * hs))
        ctrl = cmds.circle(name=cname, normal=(1, 0, 0), radius=rad, ch=False)[0]
        x_shift = (1.0 if cx >= 0.0 else -1.0) * (hx + 1.0 * hs)
        cmds.move(x_shift, 0.0, 0.0, f"{ctrl}.cv[*]", r=True, os=True)
        _set_color(ctrl, 17, line_width=2.0, on_top=True)
    elif zone == "head_side":
        nx, nz = cx, cz - head_z
        n_len = math.hypot(nx, nz)
        n_dir = (nx / n_len, 0.0, nz / n_len) if n_len > 1e-4 else (1.0 if cx >= 0.0 else -1.0, 0.0, 0.0)
        rad = max(1.8 * hs, min(4.8 * hs, max(hy, min(hx, hz)) + 0.9 * hs))
        ctrl = cmds.circle(name=cname, normal=n_dir, radius=rad, ch=False)[0]
        cmds.move(n_dir[0] * 1.2 * hs, 0.0, n_dir[2] * 1.2 * hs, f"{ctrl}.cv[*]", r=True, os=True)
        _set_color(ctrl, 17, line_width=2.0, on_top=True)
    elif zone == "face_front":
        rad = max(2.0 * hs, min(6.0 * hs, max(hx, hy) + 0.8 * hs))
        ctrl = cmds.circle(name=cname, normal=(0, 0, 1), radius=rad, ch=False)[0]
        cmds.move(0.0, 0.0, 1.2 * hs, f"{ctrl}.cv[*]", r=True, os=True)
        _set_color(ctrl, 22, line_width=2.0, on_top=True)
    elif zone == "neck":
        rad = max(3.5 * hs, min(9.0 * hs, max(hx, hz) + 1.2 * hs))
        ctrl = cmds.circle(name=cname, normal=(0, 1, 0), radius=rad, ch=False)[0]
        _set_color(ctrl, 22, line_width=2.2, on_top=True)
    elif zone == "chest_back":
        rad = max(2.2 * hs, min(6.8 * hs, max(hx, hy) + 1.0 * hs))
        ctrl = cmds.circle(name=cname, normal=(0, 0, 1), radius=rad, ch=False)[0]
        z_shift = (1.0 if cz >= chest_z else -1.0) * (hz + 1.0 * hs)
        cmds.move(0.0, 0.0, z_shift, f"{ctrl}.cv[*]", r=True, os=True)
        _set_color(ctrl, 22, line_width=2.2, on_top=True)
    elif zone == "waist_hip":
        nx, nz = cx, cz - pelvis_z
        n_len = math.hypot(nx, nz)
        n_dir = (nx / n_len, 0.0, nz / n_len) if n_len > 1e-4 else (0.0, 0.0, 1.0)
        rad = max(2.4 * hs, min(7.5 * hs, max(hx, hy, hz) + 0.9 * hs))
        ctrl = cmds.circle(name=cname, normal=n_dir, radius=rad, ch=False)[0]
        cmds.move(n_dir[0] * 1.2 * hs, 0.0, n_dir[2] * 1.2 * hs, f"{ctrl}.cv[*]", r=True, os=True)
        _set_color(ctrl, 22, line_width=2.2, on_top=True)
    elif zone == "hand_finger":
        max_h = max(hx, hy, hz)
        rad = max(1.4 * hs, min(2.8 * hs if max_h < 3.0 * hs else 6.0 * hs, max_h + 0.8 * hs))
        ctrl = cmds.circle(name=cname, normal=(1, 0, 0), radius=rad, ch=False)[0]
        _set_color(ctrl, 22, line_width=2.0, on_top=True)
    else:
        rad = max(2.0 * hs, min(8.5 * hs, max(hx, hy, hz) + 1.0 * hs))
        ctrl = cmds.circle(name=cname, normal=(0, 1, 0), radius=rad, ch=False)[0]
        _set_color(ctrl, 22, line_width=2.2, on_top=True)

    ctrl = cmds.ls(cmds.parent(ctrl, off)[0], long=True)[0]
    cmds.setAttr(f"{ctrl}.translate", 0.0, 0.0, 0.0)
    cmds.setAttr(f"{ctrl}.rotate", 0.0, 0.0, 0.0)
    try:
        cmds.setAttr(f"{off}.scale", 1.0, 1.0, 1.0)
    except Exception:
        pass

    cmds.addAttr(ctrl, longName="Space", niceName="跟随空间", attributeType="enum", enumName="FollowAttach:World:Hand_L:Hand_R", defaultValue=0, keyable=True)
    space_targets = [t for t in (attach_parent, root_group, hand_l, hand_r) if t and cmds.objExists(t)]
    if space_targets:
        pc_sp = cmds.parentConstraint(space_targets, off, maintainOffset=True)[0]
        w_attrs = cmds.parentConstraint(pc_sp, q=True, weightAliasList=True) or []
        for wi, wa in enumerate(w_attrs):
            cnd = cmds.createNode("condition", name=sanitize_maya_name(f"{cname}_spCnd{wi}"))
            cmds.setAttr(f"{cnd}.operation", 0)
            cmds.setAttr(f"{cnd}.secondTerm", wi)
            cmds.setAttr(f"{cnd}.colorIfTrueR", 1.0)
            cmds.setAttr(f"{cnd}.colorIfFalseR", 0.0)
            cmds.connectAttr(f"{ctrl}.Space", f"{cnd}.firstTerm", force=True)
            cmds.connectAttr(f"{cnd}.outColorR", f"{pc_sp}.{wa}", force=True)

    for tgt in drive_targets:
        for old_c in cmds.listConnections(tgt, s=True, d=False, type="constraint") or []:
            try:
                cmds.delete(old_c)
            except Exception:
                pass
        pc_t = cmds.parentConstraint(ctrl, tgt, maintainOffset=True)[0]
        cmds.setAttr(f"{pc_t}.interpType", 2)
        if not any(cmds.getAttr(f"{tgt}.{a}", lock=True) for a in ("sx", "sy", "sz")):
            cmds.scaleConstraint(ctrl, tgt, maintainOffset=True)

    if outfit_ctrl and cmds.objExists(outfit_ctrl) and cmds.attributeQuery("Accessories", node=outfit_ctrl, exists=True):
        try:
            vis_plug = f"{outfit_ctrl}.Accessories"
            if acc_index >= 0:
                acc_attr = sanitize_maya_name(f"Shipin_{acc_index:02d}", f"Shipin_{acc_index:02d}")
                if cmds.attributeQuery(acc_attr, node=outfit_ctrl, exists=True):
                    md_acc = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{cname}_accVisMD"))
                    cmds.connectAttr(vis_plug, f"{md_acc}.input1X", force=True)
                    cmds.connectAttr(f"{outfit_ctrl}.{acc_attr}", f"{md_acc}.input2X", force=True)
                    vis_plug = f"{md_acc}.outputX"

            if (
                slot_index_to_selector is not None
                and slot_idx in slot_index_to_selector
                and cmds.attributeQuery("OutfitSlot", node=outfit_ctrl, exists=True)
            ):
                sel_idx = int(slot_index_to_selector[slot_idx])
                scnd = cmds.createNode("condition", name=sanitize_maya_name(f"{cname}_slotCnd"))
                cmds.setAttr(f"{scnd}.operation", 0)
                cmds.setAttr(f"{scnd}.secondTerm", sel_idx)
                cmds.setAttr(f"{scnd}.colorIfTrueR", 1.0)
                cmds.setAttr(f"{scnd}.colorIfFalseR", 0.0)
                cmds.connectAttr(f"{outfit_ctrl}.OutfitSlot", f"{scnd}.firstTerm", force=True)

                mdl = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{cname}_visMD"))
                cmds.connectAttr(vis_plug, f"{mdl}.input1X", force=True)
                cmds.connectAttr(f"{scnd}.outColorR", f"{mdl}.input2X", force=True)
                cmds.connectAttr(f"{mdl}.outputX", f"{off}.visibility", force=True)
            else:
                cmds.connectAttr(vis_plug, f"{off}.visibility", force=True)
        except Exception:
            pass
    return ctrl


def _has_visible_base_hair(root_group: str) -> bool:
    """Return True if the character has non-accessory base hair meshes under Base_GRP."""
    if not root_group or not cmds.objExists(root_group):
        return False
    for tr in cmds.listRelatives(root_group, allDescendents=True, type="transform", fullPath=True) or []:
        if "outfits_grp" in tr.lower():
            continue
        low = tr.split("|")[-1].lower()
        if "hair" not in low or any(k in low for k in ("eyeline", "mayuge", "body", "face", "hitomi")):
            continue
        shps = [s for s in (cmds.listRelatives(tr, shapes=True, type="mesh", fullPath=True) or []) if not cmds.getAttr(f"{s}.intermediateObject")]
        if not shps:
            continue
        try:
            if cmds.getAttr(f"{tr}.visibility") and int(cmds.polyEvaluate(tr, v=True) or 0) >= 200:
                return True
        except Exception:
            pass
    return False


def _hair_mesh_signature(mesh_tr: str) -> Optional[Tuple[int, float, float, float, float, float, float]]:
    """Compute exact world-space (vert_count, cx, cy, cz, sx, sy, sz) for duplicate hair detection."""
    import maya.api.OpenMaya as om2
    shps = [s for s in (cmds.listRelatives(mesh_tr, shapes=True, type="mesh", fullPath=True) or []) if not cmds.getAttr(f"{s}.intermediateObject")]
    if not shps:
        return None
    try:
        sel = om2.MSelectionList()
        sel.add(shps[0])
        pts = om2.MFnMesh(sel.getDagPath(0)).getPoints(om2.MSpace.kWorld)
        if not pts:
            return None
        xs = [float(p.x) for p in pts]
        ys = [float(p.y) for p in pts]
        zs = [float(p.z) for p in pts]
        xmin, xmax = min(xs), max(xs)
        ymin, ymax = min(ys), max(ys)
        zmin, zmax = min(zs), max(zs)
        return (len(pts), (xmin + xmax) * 0.5, (ymin + ymax) * 0.5, (zmin + zmax) * 0.5, xmax - xmin, ymax - ymin, zmax - zmin)
    except Exception:
        return None


def _tag_hair_candidate(node: str, role: str = "") -> None:
    if not node or not cmds.objExists(node):
        return
    try:
        if not cmds.attributeQuery("accessory_hair_candidate", node=node, exists=True):
            cmds.addAttr(node, longName="accessory_hair_candidate", attributeType="bool", defaultValue=True, keyable=False)
        cmds.setAttr(f"{node}.accessory_hair_candidate", True)
        if role:
            if not cmds.attributeQuery("kkHairCandidateRole", node=node, exists=True):
                cmds.addAttr(node, longName="kkHairCandidateRole", dataType="string", keyable=False)
            cmds.setAttr(f"{node}.kkHairCandidateRole", role, type="string")
    except Exception:
        pass


def _isolate_node_to_hair_candidates(node: str, cand_grp: str) -> None:
    """Reparent node into Hair_Acc_Candidates without double-transforming skinned meshes."""
    if not node or not cmds.objExists(node) or not cmds.objExists(cand_grp):
        return
    # Check if node or any descendant mesh has a skinCluster; if so, disable inheritsTransform before reparenting
    has_skin = _mesh_has_skin_cluster(node)
    if not has_skin:
        for d in cmds.listRelatives(node, allDescendents=True, type="transform", fullPath=True) or []:
            if _mesh_has_skin_cluster(d):
                has_skin = True
                break
    if has_skin:
        try:
            cmds.setAttr(f"{node}.inheritsTransform", False)
        except Exception:
            pass
    cur_p = cmds.listRelatives(node, parent=True, fullPath=True) or []
    if not cur_p or cur_p[0] != cand_grp:
        cmds.parent(node, cand_grp)


def _classify_accessory_bone_tier(
    part_meshes: List[str],
    bone_id_to_node: Dict[int, str],
    acc_info: dict,
) -> Tuple[str, List[str], Dict[str, List[str]]]:
    """Classify non-hair accessory into 'rigid_0_1', 'single_chain', or 'multi_branch' (never IK)."""
    bone_nodes: List[str] = []
    for bid in acc_info.get("bone_ids", []):
        jn = bone_id_to_node.get(int(bid))
        if jn and cmds.objExists(jn) and jn not in bone_nodes:
            bone_nodes.append(jn)
    if not bone_nodes:
        for m in part_meshes:
            shps = cmds.listRelatives(m, shapes=True, type="mesh", fullPath=True) or []
            if not shps:
                continue
            for sc in [x for x in (cmds.listHistory(shps[0]) or []) if cmds.nodeType(x) == "skinCluster"]:
                for inf in cmds.skinCluster(sc, q=True, influence=True) or []:
                    fp = (cmds.ls(inf, long=True) or [inf])[0]
                    if fp and cmds.objExists(fp) and fp not in bone_nodes:
                        bone_nodes.append(fp)

    non_core = [j for j in bone_nodes if not j.split("|")[-1].lower().startswith(_CORE_SKELETON_PREFIXES)]
    if len(non_core) <= 1:
        return "rigid_0_1", non_core, {}

    nc_set = set(non_core)
    children_map: Dict[str, List[str]] = {j: [] for j in non_core}
    roots: List[str] = []
    for j in non_core:
        pars = cmds.listRelatives(j, parent=True, fullPath=True) or []
        if pars and pars[0] in nc_set:
            children_map[pars[0]].append(j)
        else:
            roots.append(j)

    has_branch = len(roots) > 1 or any(len(ch) > 1 for ch in children_map.values())
    tier = "multi_branch" if has_branch else "single_chain"
    return tier, roots, children_map


def _build_pure_fk_tree_for_accessory(
    root_ctrl: str,
    roots: List[str],
    children_map: Dict[str, List[str]],
    hs: float,
    cname_prefix: str,
) -> List[str]:
    """Build pure FK sub-controls for non-dynamic single_chain / multi_branch accessories (ZERO IK!)."""
    created: List[str] = []

    def _has_cons(j: str) -> bool:
        return bool(
            cmds.listConnections(j, s=True, d=False, type="orientConstraint")
            or cmds.listConnections(j, s=True, d=False, type="parentConstraint")
        )

    def _walk(jnt: str, parent_ctrl: str, idx: int) -> None:
        kids = children_map.get(jnt, [])
        if not _has_cons(jnt):
            pos = cmds.xform(jnt, q=True, ws=True, translation=True)
            off = cmds.group(empty=True, name=sanitize_maya_name(f"{cname_prefix}_fk{idx:02d}_OFF"), parent=parent_ctrl)
            cmds.xform(off, ws=True, translation=pos)
            sub_c = cmds.circle(name=sanitize_maya_name(f"{cname_prefix}_fk{idx:02d}_CTRL"), normal=(0, 1, 0), radius=max(1.2 * hs, 2.0 * hs), ch=False)[0]
            _set_color(sub_c, 18, line_width=1.6, on_top=True)
            sub_c = cmds.ls(cmds.parent(sub_c, off)[0], long=True)[0]
            cmds.setAttr(f"{sub_c}.translate", 0.0, 0.0, 0.0)
            cmds.setAttr(f"{sub_c}.rotate", 0.0, 0.0, 0.0)
            oc = cmds.orientConstraint(sub_c, jnt, maintainOffset=True)[0]
            cmds.setAttr(f"{oc}.interpType", 2)
            created.append(sub_c)
            next_par = sub_c
        else:
            next_par = parent_ctrl
        for ki, k in enumerate(kids):
            _walk(k, next_par, idx * 10 + ki + 1)

    for ri, rj in enumerate(roots):
        _walk(rj, root_ctrl, ri + 1)
    return created


def build_accessory_grabbable_controllers(
    outfit_slot_groups: Dict[int, dict],
    bone_id_to_node: Dict[int, str],
    bone_name_to_node: Dict[str, str],
    root_group: str,
    prefix: str,
    outfit_ctrl: Optional[str] = None,
    slot_index_to_selector: Optional[Dict[int, int]] = None,
    out_ledger: Optional[List[dict]] = None,
    has_main_hair: Optional[bool] = None,
) -> List[str]:
    """Build tiered grabbable accessory/prop controllers with Hair_Acc_Candidates dedup & per-item rollback."""
    import json as _json

    acc_grp = cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_AccessoryCtrls_GRP"), parent=root_group)
    acc_grp = f"{root_group}|{acc_grp.split('|')[-1]}"

    # Namespace-safe lookup for Hair_Acc_Candidates isolation group (default hidden, zero deletion!)
    outfits_parent = root_group
    for _tr in cmds.listRelatives(root_group, allDescendents=True, type="transform", fullPath=True) or []:
        if _tr.split("|")[-1].endswith(f"{prefix}_Outfits_GRP"):
            outfits_parent = _tr
            break
    cand_grp = cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_Hair_Acc_Candidates"), parent=outfits_parent)
    cand_grp = cmds.ls(cand_grp, long=True)[0]
    cmds.setAttr(f"{cand_grp}.visibility", False)
    if outfit_ctrl and cmds.objExists(outfit_ctrl):
        try:
            if not cmds.attributeQuery("ShowHairAccCandidates", node=outfit_ctrl, exists=True):
                cmds.addAttr(outfit_ctrl, longName="ShowHairAccCandidates", niceName="显示头饰发片隔离组", attributeType="bool", defaultValue=False, keyable=True)
            cmds.connectAttr(f"{outfit_ctrl}.ShowHairAccCandidates", f"{cand_grp}.visibility", force=True)
        except Exception:
            pass

    has_base_hair = bool(has_main_hair) if has_main_hair is not None else _has_visible_base_hair(root_group)
    seen_hair_sigs: Dict[int, List[Tuple[int, float, float, float, float, float, float]]] = {}
    kept_primary_hair_count: Dict[int, int] = {}
    fallback_ledger: List[dict] = []

    hand_l = bone_name_to_node.get("cf_j_hand_L") or bone_name_to_node.get("cm_j_hand_L")
    hand_r = bone_name_to_node.get("cf_j_hand_R") or bone_name_to_node.get("cm_j_hand_R")
    head_j = bone_name_to_node.get("cf_j_head") or bone_name_to_node.get("cm_j_head")
    chest_j = bone_name_to_node.get("cf_j_spine03") or bone_name_to_node.get("cm_j_spine03")
    pelvis_j = bone_name_to_node.get("cf_j_waist02") or bone_name_to_node.get("cm_j_waist02") or bone_name_to_node.get("cf_j_hips") or bone_name_to_node.get("cm_j_hips")
    head_z = float(cmds.xform(head_j, q=True, ws=True, t=True)[2]) if head_j and cmds.objExists(head_j) else 0.0
    chest_z = float(cmds.xform(chest_j, q=True, ws=True, t=True)[2]) if chest_j and cmds.objExists(chest_j) else 0.0
    pelvis_z = float(cmds.xform(pelvis_j, q=True, ws=True, t=True)[2]) if pelvis_j and cmds.objExists(pelvis_j) else 0.0
    metrics = measure_character_metrics(bone_name_to_node)
    hs = metrics["h_scale"]

    created: List[str] = []
    for slot_idx, slot_entry in sorted(outfit_slot_groups.items()):
        for acc_info in slot_entry.get("accessories_info", []):
            part_meshes = [m for m in acc_info.get("part_meshes", []) if m and cmds.objExists(m) and not _is_export_inactive(m)]
            if not part_meshes:
                continue

            acc_index = int(acc_info.get("acc_index", 0))
            a_name = str(acc_info.get("name", f"acc_{acc_index}"))
            is_hair_like, _ = _classify_accessory_semantics(acc_info, bone_id_to_node)
            if is_hair_like:
                acc_node_grp = acc_info.get("grp")
                if acc_node_grp and cmds.objExists(acc_node_grp):
                    _tag_hair_candidate(acc_node_grp)
                for pm in part_meshes:
                    _tag_hair_candidate(pm)

                if has_base_hair:
                    target_iso = acc_node_grp if (acc_node_grp and cmds.objExists(acc_node_grp)) else part_meshes[0]
                    _isolate_node_to_hair_candidates(target_iso, cand_grp)
                    fallback_ledger.append(make_rig_ledger_entry(
                        "RIG_HAIR_DEDUP_HIDDEN",
                        a_name,
                        "检测到本体主发，已将头饰发片打标并隔离至 Hair_Acc_Candidates 默认隐藏",
                        "isolate_to_Hair_Acc_Candidates_hidden",
                        severity="info",
                        recoverable=True,
                        detail={"slotIndex": slot_idx, "accIndex": acc_index},
                    ))
                else:
                    sigs = seen_hair_sigs.setdefault(slot_idx, [])
                    has_v5_dup = ("is_duplicate_hair" in acc_info) or ("isDuplicateHair" in acc_info)
                    explicit_dup = bool(acc_info.get("is_duplicate_hair", acc_info.get("isDuplicateHair", False)))
                    acc_sigs = [s for s in (_hair_mesh_signature(pm) for pm in part_meshes) if s is not None]
                    geom_dup = False
                    if not has_v5_dup:
                        for sig in acc_sigs:
                            for s0 in sigs:
                                if (
                                    s0[0] == sig[0]
                                    and math.dist(s0[1:4], sig[1:4]) < 3.0 * hs
                                    and max(abs(s0[4] - sig[4]), abs(s0[5] - sig[5]), abs(s0[6] - sig[6])) < 1.5 * hs
                                ):
                                    geom_dup = True
                                    break
                            if geom_dup:
                                break
                    is_dup_acc = explicit_dup or geom_dup
                    # Anti-baldness guard: if hasMainHair==False and no primary mod hair has been kept yet,
                    # check if any other hair-like accessory in this slot is non-duplicate; if none, keep this one!
                    if is_dup_acc and kept_primary_hair_count.get(slot_idx, 0) == 0:
                        other_non_dup = False
                        for _other in slot_entry.get("accessories_info", []):
                            if _other is acc_info:
                                continue
                            _oh, _ = _classify_accessory_semantics(_other, bone_id_to_node)
                            if _oh and not bool(_other.get("is_duplicate_hair", _other.get("isDuplicateHair", False))):
                                other_non_dup = True
                                break
                        if not other_non_dup:
                            is_dup_acc = False

                    if is_dup_acc:
                        target_iso = acc_node_grp if (acc_node_grp and cmds.objExists(acc_node_grp)) else part_meshes[0]
                        for pm in part_meshes:
                            _tag_hair_candidate(pm, role="duplicate_hair")
                        _isolate_node_to_hair_candidates(target_iso, cand_grp)
                        fallback_ledger.append(make_rig_ledger_entry(
                            "RIG_HAIR_DUP_HIDDEN",
                            a_name,
                            "检测到重复头饰发片，已隔离至 Hair_Acc_Candidates 默认隐藏（零物理删除）",
                            "isolate_duplicate_to_Hair_Acc_Candidates",
                            severity="info",
                            recoverable=True,
                            detail={"slotIndex": slot_idx, "accIndex": acc_index, "explicit": explicit_dup},
                        ))
                    else:
                        kept_primary_hair_count[slot_idx] = kept_primary_hair_count.get(slot_idx, 0) + 1
                        sigs.extend(acc_sigs)
                        for pm in part_meshes:
                            _tag_hair_candidate(pm, role="primary_mod_hair")
                        fallback_ledger.append(make_rig_ledger_entry(
                            "RIG_HAIR_PRIMARY_KEPT",
                            a_name,
                            "无本体主发（Mod 角色），保留唯一头饰主发可见并打标 accessory_hair_candidate",
                            "keep_primary_mod_hair_visible",
                            severity="info",
                            recoverable=True,
                            detail={"slotIndex": slot_idx, "accIndex": acc_index},
                        ))
                continue

            clean_n = readable_ascii_name(a_name, f"acc_{acc_index}")
            before_children = set(cmds.listRelatives(acc_grp, children=True, fullPath=True) or [])
            hint_tier = str(acc_info.get("rig_tier") or acc_info.get("rigTier") or "")
            try:
                tier, tier_roots, tier_children = _classify_accessory_bone_tier(part_meshes, bone_id_to_node, acc_info)
                clusters = _split_accessory_into_clusters(part_meshes, bone_id_to_node, acc_info, hs)
                for suf, c_meshes, c_tgts, c_att in clusters:
                    if c_tgts:
                        drive_targets = c_tgts
                        attach_parent = c_att or head_j or root_group
                    else:
                        drive_targets, attach_parent = _resolve_accessory_targets(
                            acc_info, c_meshes, bone_id_to_node, head_j or root_group
                        )
                    cname = sanitize_maya_name(f"{prefix}_Acc_s{slot_idx}_{acc_index:02d}_{clean_n}{suf}_CTRL")
                    ctrl = _build_single_acc_ctrl(
                        cname=cname,
                        part_meshes=c_meshes,
                        drive_targets=drive_targets,
                        attach_parent=attach_parent,
                        acc_info=acc_info,
                        acc_grp=acc_grp,
                        root_group=root_group,
                        hand_l=hand_l,
                        hand_r=hand_r,
                        head_z=head_z,
                        chest_z=chest_z,
                        pelvis_z=pelvis_z,
                        metrics=metrics,
                        hs=hs,
                        outfit_ctrl=outfit_ctrl,
                        slot_idx=slot_idx,
                        acc_index=acc_index,
                        slot_index_to_selector=slot_index_to_selector,
                    )
                    if ctrl:
                        try:
                            cmds.addAttr(ctrl, longName="kkAccRigTier", dataType="string", keyable=False)
                            cmds.setAttr(f"{ctrl}.kkAccRigTier", tier, type="string")
                        except Exception:
                            pass
                        created.append(ctrl)
                        if tier in ("single_chain", "multi_branch") and not bool(acc_info.get("hasDynamicBone", False)) and len(clusters) == 1:
                            sub_fks = _build_pure_fk_tree_for_accessory(ctrl, tier_roots, tier_children, hs, cname)
                            created.extend(sub_fks)
            except Exception as exc:
                after_children = set(cmds.listRelatives(acc_grp, children=True, fullPath=True) or [])
                for new_child in sorted(after_children - before_children):
                    if cmds.objExists(new_child):
                        try:
                            cmds.delete(new_child)
                        except Exception:
                            pass
                # Safe fallback parentConstraint to head/root for rigid pieces
                for pm in part_meshes:
                    if not _mesh_has_skin_cluster(pm) and not (cmds.listConnections(pm, s=True, d=False, type="parentConstraint") or []):
                        try:
                            pc_fb = cmds.parentConstraint(head_j or root_group, pm, maintainOffset=True)[0]
                            cmds.setAttr(f"{pc_fb}.interpType", 2)
                        except Exception:
                            pass
                fallback_ledger.append(make_rig_ledger_entry(
                    "RIG_ACC_TIER_FALLBACK",
                    a_name,
                    f"饰品建控失败已回滚并降级：{exc}",
                    "rollback_ctrl_and_parentConstraint_fallback",
                    severity="warn",
                    recoverable=True,
                    detail={"slotIndex": slot_idx, "accIndex": acc_index, "hintTier": hint_tier},
                ))

    try:
        cmds.addAttr(acc_grp, longName="kkFallbackLedger", dataType="string", keyable=False)
        cmds.setAttr(f"{acc_grp}.kkFallbackLedger", _json.dumps(fallback_ledger, ensure_ascii=False), type="string")
    except Exception:
        pass
    if out_ledger is not None:
        out_ledger.extend(fallback_ledger)

    return created


def split_selected_faces_to_accessory_ctrl(prefix: str = "") -> str:
    """Split selected polygon faces (.f[...]) into an independent mesh & create a FollowAttach/World/Hand_L/Hand_R ctrl."""
    import re
    import maya.api.OpenMaya as om2
    import maya.api.OpenMayaAnim as oma2

    faces = cmds.filterExpand(sm=34, expand=True) or []
    if not faces:
        raise RuntimeError("请先框选需要拆出的饰品局部面（Polygon Faces / .f[...]）！")

    src_mesh = faces[0].split(".f[")[0]
    src_tr = (cmds.ls(src_mesh, long=True) or [src_mesh])[0]
    if cmds.nodeType(src_tr) == "mesh":
        src_tr = (cmds.listRelatives(src_tr, parent=True, fullPath=True) or [src_tr])[0]
    if not prefix:
        parts = [p for p in src_tr.split("|") if p]
        root_hit = next((p for p in parts if p.endswith("_ROOT")), "")
        prefix = root_hit[:-5] if root_hit else "KK"

    root_group = sanitize_maya_name(f"{prefix}_ROOT")
    if not cmds.objExists(root_group):
        roots = cmds.ls("*_ROOT", type="transform") or []
        root_group = roots[0] if roots else src_tr
    acc_grp = sanitize_maya_name(f"{prefix}_AccessoryCtrls_GRP")
    if not cmds.objExists(acc_grp):
        acc_grp = cmds.group(empty=True, name=acc_grp, parent=root_group)
    acc_grp = (cmds.ls(acc_grp, long=True) or [acc_grp])[0]

    # Detect dominant bone & attach parent before detaching faces
    face_ids = []
    for f in faces:
        m = re.search(r"\.f\[(\d+)\]", f)
        if m:
            face_ids.append(int(m.group(1)))
    src_shp = [s for s in (cmds.listRelatives(src_tr, shapes=True, type="mesh", fullPath=True) or []) if not cmds.getAttr(f"{s}.intermediateObject")][0]
    attach_parent = root_group
    skel_grp = sanitize_maya_name(f"{prefix}_Skeleton_GRP")
    bone_map: Dict[str, str] = {}
    if cmds.objExists(skel_grp):
        for j in cmds.listRelatives(skel_grp, allDescendents=True, type="joint", fullPath=True) or []:
            bone_map[j.split("|")[-1]] = j
    hand_l = bone_map.get("cf_j_hand_L") or bone_map.get("cm_j_hand_L")
    hand_r = bone_map.get("cf_j_hand_R") or bone_map.get("cm_j_hand_R")
    head_j = bone_map.get("cf_j_head") or bone_map.get("cm_j_head")
    chest_j = bone_map.get("cf_j_spine03") or bone_map.get("cm_j_spine03")
    pelvis_j = bone_map.get("cf_j_waist02") or bone_map.get("cm_j_waist02") or bone_map.get("cf_j_hips") or bone_map.get("cm_j_hips")

    scs = [h for h in (cmds.listHistory(src_shp, pdo=True) or []) if cmds.nodeType(h) == "skinCluster"]
    if scs:
        try:
            sel = om2.MSelectionList()
            sel.add(scs[0])
            sel.add(src_shp)
            sc_fn = oma2.MFnSkinCluster(sel.getDependNode(0))
            dag = sel.getDagPath(1)
            fn_m = om2.MFnMesh(dag)
            vset = set()
            for fi in face_ids:
                for vi in fn_m.getPolygonVertices(fi):
                    vset.add(int(vi))
            infs = sc_fn.influenceObjects()
            w_flat, n_inf = sc_fn.getWeights(dag, om2.MObject.kNullObj)
            sums = [0.0] * n_inf
            for vi in vset:
                base = vi * n_inf
                for ii in range(n_inf):
                    sums[ii] += float(w_flat[base + ii])
            if sums:
                best_ii = max(range(n_inf), key=lambda k: sums[k])
                cand_j = infs[best_ii].fullPathName()
                if cmds.objExists(cand_j):
                    attach_parent = cand_j
        except Exception:
            pass
    else:
        for pc in cmds.listConnections(src_tr, s=True, d=False, type="parentConstraint") or []:
            tlist = cmds.parentConstraint(pc, q=True, targetList=True) or []
            if tlist and cmds.objExists(tlist[0]):
                attach_parent = tlist[0]
                break
        if attach_parent == root_group and head_j:
            attach_parent = head_j

    cmds.undoInfo(openChunk=True, chunkName="KK_SplitAccFaces")
    try:
        orig_pars = cmds.listRelatives(src_tr, parent=True, fullPath=True) or []
        orig_parent = orig_pars[0] if orig_pars else root_group
        bb_faces = cmds.exactWorldBoundingBox(faces)
        fc = ((bb_faces[0] + bb_faces[3]) * 0.5, (bb_faces[1] + bb_faces[4]) * 0.5, (bb_faces[2] + bb_faces[5]) * 0.5)

        # Duplicate & keep only selected faces on the split copy; delete selected faces on source
        idx_tag = 1
        while cmds.objExists(sanitize_maya_name(f"{prefix}_AccSplit_{idx_tag:02d}_CTRL")):
            idx_tag += 1
        split_name = sanitize_maya_name(f"{prefix}_AccSplit_{idx_tag:02d}_Geo")
        dup = cmds.ls(cmds.duplicate(src_tr, name=split_name)[0], long=True)[0]
        if orig_parent and cmds.objExists(orig_parent):
            dup_pars = cmds.listRelatives(dup, parent=True, fullPath=True) or []
            if not dup_pars or dup_pars[0] != orig_parent:
                res_p = cmds.parent(dup, orig_parent)
                if res_p:
                    dup = cmds.ls(res_p[0], long=True)[0]
        # Clean constraints / history on duplicate
        for c in cmds.listConnections(dup, s=True, d=False, type="constraint") or []:
            try:
                cmds.delete(c)
            except Exception:
                pass
        cmds.delete(dup, constructionHistory=True)
        for a in ("tx", "ty", "tz", "rx", "ry", "rz", "sx", "sy", "sz"):
            try:
                cmds.setAttr(f"{dup}.{a}", lock=False)
            except Exception:
                pass

        n_faces_total = int(cmds.polyEvaluate(dup, face=True) or 0)
        sel_set = set(face_ids)
        del_on_dup = [f"{dup}.f[{i}]" for i in range(n_faces_total) if i not in sel_set]
        if del_on_dup:
            cmds.delete(del_on_dup)
        if len(sel_set) < n_faces_total:
            cmds.delete(faces)
        cmds.xform(dup, ws=True, pivots=fc)

        metrics = measure_character_metrics(bone_map)
        hs = metrics["h_scale"]
        head_z = float(cmds.xform(head_j, q=True, ws=True, t=True)[2]) if head_j and cmds.objExists(head_j) else 0.0
        chest_z = float(cmds.xform(chest_j, q=True, ws=True, t=True)[2]) if chest_j and cmds.objExists(chest_j) else 0.0
        pelvis_z = float(cmds.xform(pelvis_j, q=True, ws=True, t=True)[2]) if pelvis_j and cmds.objExists(pelvis_j) else 0.0
        outfit_ctrl_hits = cmds.ls(f"{prefix}_CTRL_Outfit", f"*:{prefix}_CTRL_Outfit", type="transform", long=True) or []
        outfit_ctrl = outfit_ctrl_hits[0] if outfit_ctrl_hits else None

        cname = sanitize_maya_name(f"{prefix}_AccSplit_{idx_tag:02d}_CTRL")
        ctrl = _build_single_acc_ctrl(
            cname=cname,
            part_meshes=[dup],
            drive_targets=[dup],
            attach_parent=attach_parent,
            acc_info={"name": f"split_{idx_tag:02d}", "attach_slot": ""},
            acc_grp=acc_grp,
            root_group=root_group,
            hand_l=hand_l,
            hand_r=hand_r,
            head_z=head_z,
            chest_z=chest_z,
            pelvis_z=pelvis_z,
            metrics=metrics,
            hs=hs,
            outfit_ctrl=outfit_ctrl,
            slot_idx=-1,
            acc_index=-1,
            slot_index_to_selector=None,
        )
        if not ctrl:
            raise RuntimeError("未能创建拆块抓手控制器！")
        cmds.select(ctrl, replace=True)
        return ctrl
    finally:
        cmds.undoInfo(closeChunk=True)


def build_tiered_prop_rig(
    joint_nodes: List[str],
    bs_nodes: List[str],
    prefix: str,
    rig_grp: str,
    ctrl_scale: float = 1.0,
    geo_group: Optional[str] = None,
    out_ledger: Optional[List[dict]] = None,
) -> Dict[str, object]:
    """Tiered zero-IK prop rigger: 0~1 bone -> rigid+Space; single chain -> thinned FK; multi-branch -> pure FK tree."""
    from .physics import _choose_control_indices, _create_oriented_ring, _norm_vec, _wpos

    cx, floor_y, cz, diag = 0.0, 0.0, 0.0, 20.0
    if geo_group and cmds.objExists(geo_group):
        try:
            bb = cmds.exactWorldBoundingBox(geo_group)
            if bb and len(bb) == 6 and bb[3] > bb[0] - 1e5:
                cx = 0.5 * (float(bb[0]) + float(bb[3]))
                floor_y = float(bb[1])
                cz = 0.5 * (float(bb[2]) + float(bb[5]))
                diag = max(6.0, math.sqrt((bb[3] - bb[0]) ** 2 + (bb[4] - bb[1]) ** 2 + (bb[5] - bb[2]) ** 2))
        except Exception:
            pass
    elif joint_nodes:
        pts = [cmds.xform(j, q=True, ws=True, translation=True) for j in joint_nodes if cmds.objExists(j)]
        if pts:
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            zs = [p[2] for p in pts]
            cx, floor_y, cz = 0.5 * (min(xs) + max(xs)), min(ys), 0.5 * (min(zs) + max(zs))
            diag = max(6.0, math.sqrt((max(xs) - min(xs)) ** 2 + (max(ys) - min(ys)) ** 2 + (max(zs) - min(zs)) ** 2))

    r_master = max(6.0, min(45.0, diag * 0.45)) * float(ctrl_scale)
    master_off = cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_Master_OFF"), parent=rig_grp)
    cmds.xform(master_off, ws=True, translation=(cx, floor_y, cz))
    master_ctrl = cmds.circle(name=sanitize_maya_name(f"{prefix}_Master_CTRL"), normal=(0, 1, 0), radius=r_master, ch=False)[0]
    _set_color(master_ctrl, 17, line_width=2.2, on_top=True)
    master_ctrl = cmds.ls(cmds.parent(master_ctrl, master_off)[0], long=True)[0]
    cmds.setAttr(f"{master_ctrl}.translate", 0.0, 0.0, 0.0)
    cmds.setAttr(f"{master_ctrl}.rotate", 0.0, 0.0, 0.0)

    sub_off = cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_Sub_OFF"), parent=master_ctrl)
    sub_ctrl = cmds.circle(name=sanitize_maya_name(f"{prefix}_Sub_CTRL"), normal=(0, 1, 0), radius=r_master * 0.72, ch=False)[0]
    _set_color(sub_ctrl, 18, line_width=1.8, on_top=True)
    sub_ctrl = cmds.ls(cmds.parent(sub_ctrl, sub_off)[0], long=True)[0]
    cmds.setAttr(f"{sub_ctrl}.translate", 0.0, 0.0, 0.0)
    cmds.setAttr(f"{sub_ctrl}.rotate", 0.0, 0.0, 0.0)

    cmds.addAttr(master_ctrl, longName="Sub_Ctrl_Vis", niceName="显示次级总控", attributeType="bool", defaultValue=True, keyable=True)
    cmds.connectAttr(f"{master_ctrl}.Sub_Ctrl_Vis", f"{sub_off}.visibility", force=True)
    cmds.addAttr(master_ctrl, longName="Space", niceName="空间", attributeType="enum", enumName="World:Origin", defaultValue=0, keyable=True)

    for bs in bs_nodes or []:
        if not bs or not cmds.objExists(bs):
            continue
        for alias in cmds.listAttr(f"{bs}.w", multi=True) or []:
            attr_n = sanitize_maya_name(f"BS_{alias}")[:36]
            if not cmds.attributeQuery(attr_n, node=master_ctrl, exists=True):
                try:
                    cmds.addAttr(master_ctrl, longName=attr_n, attributeType="double", min=0.0, max=1.0, defaultValue=0.0, keyable=True)
                    cmds.connectAttr(f"{master_ctrl}.{attr_n}", f"{bs}.{alias}", force=True)
                except Exception:
                    pass

    valid_joints = [j for j in joint_nodes if j and cmds.objExists(j)]
    fk_ctrls: List[str] = []
    tier = "rigid_0_1"
    before_children = set(cmds.listRelatives(sub_ctrl, children=True, fullPath=True) or [])

    try:
        if len(valid_joints) <= 1:
            tier = "rigid_0_1"
            if len(valid_joints) == 1:
                j0 = valid_joints[0]
                pc = cmds.parentConstraint(sub_ctrl, j0, maintainOffset=True)[0]
                cmds.setAttr(f"{pc}.interpType", 2)
                cmds.scaleConstraint(sub_ctrl, j0, maintainOffset=True)
            if geo_group and cmds.objExists(geo_group):
                for tr in cmds.listRelatives(geo_group, allDescendents=True, type="transform", fullPath=True) or []:
                    if not cmds.listRelatives(tr, shapes=True, type="mesh", fullPath=True):
                        continue
                    if _mesh_has_skin_cluster(tr):
                        continue
                    if cmds.listConnections(tr, s=True, d=False, type="parentConstraint"):
                        continue
                    pc = cmds.parentConstraint(sub_ctrl, tr, maintainOffset=True)[0]
                    cmds.setAttr(f"{pc}.interpType", 2)
                    cmds.scaleConstraint(sub_ctrl, tr, maintainOffset=True)
        else:
            j_set = set(valid_joints)
            children_map: Dict[str, List[str]] = {j: [] for j in valid_joints}
            roots: List[str] = []
            for j in valid_joints:
                pars = cmds.listRelatives(j, parent=True, fullPath=True) or []
                if pars and pars[0] in j_set:
                    children_map[pars[0]].append(j)
                else:
                    roots.append(j)

            has_branch = len(roots) > 1 or any(len(ch) > 1 for ch in children_map.values())
            if not has_branch:
                tier = "single_chain"
                chain: List[str] = []
                cur = roots[0]
                while cur and cur not in chain:
                    chain.append(cur)
                    kids = children_map.get(cur, [])
                    cur = kids[0] if kids else None
                n_j = len(chain)
                if n_j <= 2:
                    c_idxs = [0]
                elif n_j == 3:
                    c_idxs = [0, 1, 2]
                else:
                    c_idxs = _choose_control_indices(n_j, max_ctrls=5)
                positions = [_wpos(j) for j in chain]
                prev_par = sub_ctrl
                idx_to_ctrl: Dict[int, str] = {}
                for ci_pos, j_idx in enumerate(c_idxs):
                    jnt = chain[j_idx]
                    w_norm = _norm_vec(positions[j_idx], positions[j_idx + 1]) if j_idx < n_j - 1 else _norm_vec(positions[j_idx - 1], positions[j_idx])
                    seg_len = math.dist(positions[j_idx], positions[j_idx + 1]) if j_idx < n_j - 1 else math.dist(positions[j_idx - 1], positions[j_idx])
                    rad = max(1.5 * ctrl_scale, min(6.5 * ctrl_scale, seg_len * 0.45))
                    _, _, fkc = _create_oriented_ring(
                        sanitize_maya_name(f"{prefix}_PropFK_{ci_pos:02d}"),
                        rad, w_norm, jnt, prev_par, 18, line_width=1.8, cv_push_cm=rad * 0.4,
                    )
                    idx_to_ctrl[j_idx] = fkc
                    fk_ctrls.append(fkc)
                    prev_par = fkc

                for j_idx, real_j in enumerate(chain):
                    if j_idx in idx_to_ctrl:
                        drv = idx_to_ctrl[j_idx]
                        if j_idx == 0:
                            cj = cmds.parentConstraint(drv, real_j, maintainOffset=True)[0]
                        else:
                            cj = cmds.orientConstraint(drv, real_j, maintainOffset=True)[0]
                        cmds.setAttr(f"{cj}.interpType", 2)
                    else:
                        prev_ci = max(ci for ci in c_idxs if ci < j_idx)
                        next_cands = [ci for ci in c_idxs if ci > j_idx]
                        if next_cands:
                            next_ci = min(next_cands)
                            alpha = (j_idx - prev_ci) / float(next_ci - prev_ci)
                            oc = cmds.orientConstraint(idx_to_ctrl[prev_ci], idx_to_ctrl[next_ci], real_j, maintainOffset=True)[0]
                            cmds.setAttr(f"{oc}.interpType", 2)
                            wa = cmds.orientConstraint(oc, q=True, weightAliasList=True) or []
                            if len(wa) >= 2:
                                cmds.setAttr(f"{oc}.{wa[0]}", 1.0 - alpha)
                                cmds.setAttr(f"{oc}.{wa[1]}", alpha)
                        else:
                            oc = cmds.orientConstraint(idx_to_ctrl[prev_ci], real_j, maintainOffset=True)[0]
                            cmds.setAttr(f"{oc}.interpType", 2)
            else:
                tier = "multi_branch"
                for rj in roots:
                    ptc = cmds.pointConstraint(sub_ctrl, rj, maintainOffset=True)[0]
                    cmds.setAttr(f"{ptc}.constraintTranslate", 0.0, 0.0, 0.0, type="double3") if False else None
                fk_ctrls = _build_pure_fk_tree_for_accessory(sub_ctrl, roots, children_map, hs=max(0.5, float(ctrl_scale)), cname_prefix=f"{prefix}_Prop")
    except Exception as exc:
        after_children = set(cmds.listRelatives(sub_ctrl, children=True, fullPath=True) or [])
        for nc in sorted(after_children - before_children):
            if cmds.objExists(nc):
                try:
                    cmds.delete(nc)
                except Exception:
                    pass
        if valid_joints:
            for rj in valid_joints[:1]:
                try:
                    pc = cmds.parentConstraint(master_ctrl, rj, maintainOffset=True)[0]
                    cmds.setAttr(f"{pc}.interpType", 2)
                except Exception:
                    pass
        if out_ledger is not None:
            out_ledger.append(make_rig_ledger_entry(
                "RIG_PROP_TIER_FALLBACK",
                prefix,
                f"道具分级建控异常已回滚并降级为刚体主控：{exc}",
                "fallback_master_rigid_parentConstraint",
                severity="warn",
                recoverable=True,
                detail={"tier": tier},
            ))

    return {
        "master_ctrl": master_ctrl,
        "sub_ctrl": sub_ctrl,
        "fk_ctrls": fk_ctrls,
        "tier": tier,
    }


def _split_ns_prefix_safe(prefix: str) -> Tuple[str, str]:
    clean = (prefix or "").lstrip(":")
    if ":" in clean:
        ns, bare = clean.rsplit(":", 1)
        return ns, bare
    return "", clean


def _ns_join(ns: str, short: str) -> str:
    return f"{ns}:{short}" if ns else short


def delete_part_and_rig_clean(
    prefix: str = "",
    target_nodes: Optional[List[str]] = None,
) -> Dict[str, object]:
    """Safely delete selected garment/accessory/prop nodes together with their exclusive rig controls & FK chains.

    - Strictly refuses to delete Referenced nodes (returns ok=False with blocked_referenced list & Chinese message).
    - Preserves core skeleton and any joints shared with surviving meshes.
    - Guarantees single-step Ctrl+Z undo via undoInfo chunk and checks cycleCheck == 0.
    """
    result: Dict[str, object] = {
        "ok": False,
        "prefix": str(prefix or ""),
        "deleted_meshes": [],
        "deleted_ctrls": [],
        "deleted_fk_chains": [],
        "deleted_aux": [],
        "blocked_referenced": [],
        "cycles": 0,
        "message": "",
    }
    raw_targets = list(target_nodes) if target_nodes is not None else (cmds.ls(selection=True, long=True) or [])
    if not raw_targets:
        result["message"] = "未指定要删除的道具/饰品节点。"
        return result

    resolved_targets: List[str] = []
    seen_t = set()
    for item in raw_targets:
        if not item:
            continue
        hits = cmds.ls(item, long=True) or []
        for fp in hits:
            if fp not in seen_t:
                seen_t.add(fp)
                resolved_targets.append(fp)

    if not resolved_targets:
        result["message"] = "指定的道具/饰品节点在当前场景中不存在。"
        return result

    # Infer prefix if omitted
    if not prefix:
        for seg in resolved_targets[0].split("|"):
            if seg.endswith("_ROOT"):
                prefix = seg[:-5]
                break
        result["prefix"] = str(prefix or "")

    # Reference safety barrier: NEVER force-delete referenced nodes or subtrees containing referenced nodes
    blocked: List[str] = []
    for t in resolved_targets:
        is_ref = False
        try:
            if cmds.referenceQuery(t, isNodeReferenced=True):
                is_ref = True
        except Exception:
            pass
        if not is_ref:
            for d in cmds.listRelatives(t, allDescendents=True, fullPath=True) or []:
                try:
                    if cmds.referenceQuery(d, isNodeReferenced=True):
                        is_ref = True
                        break
                except Exception:
                    pass
        if is_ref:
            blocked.append(t)

    if blocked:
        result["blocked_referenced"] = blocked
        result["message"] = (
            f"检测到 {len(blocked)} 个节点属于 Reference 引用角色，已安全拦截删除；"
            "请打开源资产文件编辑，或在界面中仅隐藏该节点。"
        )
        return result

    ns, bare = _split_ns_prefix_safe(prefix)
    root_name = _ns_join(ns, f"{bare}_ROOT") if bare else ""
    root_hits = cmds.ls(root_name, type="transform", long=True) or [] if root_name else []
    root_grp = root_hits[0] if root_hits else ""

    # Gather target transforms + mesh shapes
    target_set = set(resolved_targets)
    del_mesh_trs = set()
    del_mesh_shps = set()
    for t in resolved_targets:
        if cmds.nodeType(t) == "mesh":
            del_mesh_shps.add(t)
            pars = cmds.listRelatives(t, parent=True, fullPath=True) or []
            if pars:
                del_mesh_trs.add(pars[0])
        else:
            target_set.update(cmds.listRelatives(t, allDescendents=True, type="transform", fullPath=True) or [])
            for shp in cmds.listRelatives(t, allDescendents=True, type="mesh", fullPath=True) or []:
                del_mesh_shps.add(shp)
                pars = cmds.listRelatives(shp, parent=True, fullPath=True) or []
                if pars:
                    del_mesh_trs.add(pars[0])
            for shp in cmds.listRelatives(t, shapes=True, type="mesh", fullPath=True) or []:
                del_mesh_shps.add(shp)
                del_mesh_trs.add(t)

    # Identify joints skinned ONLY to deleted meshes (protect core bones & shared joints)
    core_tokens = (
        "cf_j_hips", "cm_j_hips", "cf_j_waist", "cm_j_waist", "cf_j_spine", "cm_j_spine",
        "cf_j_neck", "cm_j_neck", "cf_j_head", "cm_j_head", "cf_j_shoulder", "cm_j_shoulder",
        "cf_j_arm", "cm_j_arm", "cf_j_forearm", "cm_j_forearm", "cf_j_hand", "cm_j_hand",
        "cf_j_thigh", "cm_j_thigh", "cf_j_leg", "cm_j_leg", "cf_j_foot", "cm_j_foot",
        "cf_j_toes", "cm_j_toes", "cf_j_bust", "cf_j_siri", "cf_j_eye", "cf_j_hitomi",
    )
    del_joints = set()
    surviving_joints = set()
    scope_meshes = (
        cmds.listRelatives(root_grp, allDescendents=True, type="mesh", fullPath=True)
        if root_grp else cmds.ls(type="mesh", long=True)
    ) or []
    for shp in scope_meshes:
        if cmds.getAttr(f"{shp}.intermediateObject"):
            continue
        scs = [h for h in (cmds.listHistory(shp, pdo=True) or []) if cmds.nodeType(h) == "skinCluster"]
        if not scs:
            continue
        infs = cmds.skinCluster(scs[0], q=True, influence=True) or []
        inf_fps = {((cmds.ls(j, long=True) or [j])[0]) for j in infs}
        if shp in del_mesh_shps:
            del_joints.update(inf_fps)
        else:
            surviving_joints.update(inf_fps)

    exclusive_joints = set()
    for j in del_joints - surviving_joints:
        jl = j.split("|")[-1].split(":")[-1].lower()
        if any(jl.startswith(tok) for tok in core_tokens):
            continue
        exclusive_joints.add(j)

    # Also treat any descendant joints physically inside target_set as exclusive (if not referenced)
    for j in target_set:
        if cmds.objExists(j) and cmds.nodeType(j) == "joint":
            exclusive_joints.add(j)

    driven_targets = target_set | del_mesh_trs | exclusive_joints

    # Collect linked grab controllers under {prefix}_AccessoryCtrls_GRP
    ctrls_to_del = set()
    acc_ctrl_grps = (
        cmds.ls(_ns_join(ns, f"{bare}_AccessoryCtrls_GRP"), type="transform", long=True)
        if bare else []
    ) or []
    if root_grp and not acc_ctrl_grps:
        acc_ctrl_grps = [
            n for n in (cmds.listRelatives(root_grp, allDescendents=True, type="transform", fullPath=True) or [])
            if n.split("|")[-1].endswith("_AccessoryCtrls_GRP")
        ]
    for agrp in acc_ctrl_grps:
        for top_off in cmds.listRelatives(agrp, children=True, type="transform", fullPath=True) or []:
            sub_nodes = [top_off] + (cmds.listRelatives(top_off, allDescendents=True, type="transform", fullPath=True) or [])
            drives_target = False
            drives_survivor = False
            for sn in sub_nodes:
                for dst in cmds.listConnections(sn, s=False, d=True) or []:
                    if cmds.nodeType(dst) in ("parentConstraint", "orientConstraint", "pointConstraint", "scaleConstraint"):
                        for c_out in cmds.listConnections(dst, s=False, d=True) or []:
                            c_fp = (cmds.ls(c_out, long=True) or [c_out])[0]
                            if c_fp in driven_targets:
                                drives_target = True
                            elif cmds.nodeType(c_out) in ("transform", "joint") and not c_fp.startswith(top_off + "|") and c_fp != top_off:
                                # Ignore self-constraints and constraints targeting unrelated non-rig nodes
                                if c_fp.startswith((root_grp + "|") if root_grp else "|"):
                                    drives_survivor = True
            if drives_target and not drives_survivor:
                ctrls_to_del.add(top_off)

    # Collect exclusive secondary FK chain groups under {prefix}_SecondaryFK_GRP
    fk_chains_to_del = set()
    sec_grps = (
        cmds.ls(_ns_join(ns, f"{bare}_SecondaryFK_GRP"), type="transform", long=True)
        if bare else []
    ) or []
    if root_grp and not sec_grps:
        sec_grps = [
            n for n in (cmds.listRelatives(root_grp, allDescendents=True, type="transform", fullPath=True) or [])
            if n.split("|")[-1].endswith("_SecondaryFK_GRP")
        ]
    for sgrp in sec_grps:
        for cat_grp in cmds.listRelatives(sgrp, children=True, type="transform", fullPath=True) or []:
            for e_grp in cmds.listRelatives(cat_grp, children=True, type="transform", fullPath=True) or []:
                ch_grps = cmds.listRelatives(e_grp, children=True, type="transform", fullPath=True) or []
                for ch_g in ch_grps:
                    sub_nodes = [ch_g] + (cmds.listRelatives(ch_g, allDescendents=True, type="transform", fullPath=True) or [])
                    d_tgt = False
                    d_surv = False
                    for sn in sub_nodes:
                        for dst in cmds.listConnections(sn, s=False, d=True) or []:
                            if cmds.nodeType(dst) in ("parentConstraint", "orientConstraint", "pointConstraint"):
                                for c_out in cmds.listConnections(dst, s=False, d=True) or []:
                                    if cmds.nodeType(c_out) != "joint":
                                        continue
                                    c_fp = (cmds.ls(c_out, long=True) or [c_out])[0]
                                    if c_fp in exclusive_joints:
                                        d_tgt = True
                                    else:
                                        d_surv = True
                    if d_tgt and not d_surv:
                        fk_chains_to_del.add(ch_g)

    # Collect exclusive deformers & constraints linked strictly to deleted items
    aux_to_del = set()
    for shp in del_mesh_shps:
        for h in cmds.listHistory(shp, pdo=True) or []:
            if cmds.nodeType(h) in ("skinCluster", "blendShape", "deltaMush", "shrinkWrap", "cluster", "softMod"):
                try:
                    if not cmds.referenceQuery(h, isNodeReferenced=True):
                        aux_to_del.add(h)
                except Exception:
                    pass
    for n in driven_targets | ctrls_to_del | fk_chains_to_del:
        if not cmds.objExists(n):
            continue
        for c_node in cmds.listConnections(n, s=True, d=False) or []:
            if cmds.nodeType(c_node) in ("parentConstraint", "orientConstraint", "pointConstraint", "scaleConstraint"):
                try:
                    if not cmds.referenceQuery(c_node, isNodeReferenced=True):
                        aux_to_del.add(c_node)
                except Exception:
                    pass

    cmds.undoInfo(openChunk=True, chunkName="KK_DeletePartAndRig")
    try:
        del_aux_list: List[str] = []
        for n in sorted(aux_to_del):
            if cmds.objExists(n):
                try:
                    cmds.delete(n)
                    del_aux_list.append(n)
                except Exception:
                    pass

        del_fk_list: List[str] = []
        for n in sorted(fk_chains_to_del, key=lambda x: -x.count("|")):
            if cmds.objExists(n):
                try:
                    cmds.delete(n)
                    del_fk_list.append(n)
                except Exception:
                    pass

        del_ctrl_list: List[str] = []
        for n in sorted(ctrls_to_del, key=lambda x: -x.count("|")):
            if cmds.objExists(n):
                try:
                    cmds.delete(n)
                    del_ctrl_list.append(n)
                except Exception:
                    pass

        del_mesh_list: List[str] = []
        for n in sorted(resolved_targets, key=lambda x: -x.count("|")):
            if cmds.objExists(n):
                try:
                    cmds.delete(n)
                    del_mesh_list.append(n)
                except Exception:
                    pass

        cycles = cmds.cycleCheck(all=True, list=True) or []
        cyc_cnt = 1 if cycles is True else len(cycles)
        result.update({
            "ok": True,
            "deleted_meshes": del_mesh_list,
            "deleted_ctrls": del_ctrl_list,
            "deleted_fk_chains": del_fk_list,
            "deleted_aux": del_aux_list,
            "cycles": cyc_cnt,
            "message": f"已清理 {len(del_mesh_list)} 个部件、{len(del_ctrl_list)} 个抓手控、{len(del_fk_list)} 条次级 FK 链（cycles={cyc_cnt}）。",
        })
        return result
    finally:
        cmds.undoInfo(closeChunk=True)
