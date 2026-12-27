"""Outfit slot, garment Off/Half/On, and grabbable accessory controllers."""
from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

import maya.cmds as cmds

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


def build_outfit_controller(
    outfits_meta: List[dict],
    outfit_slot_groups: Dict[int, dict],
    body_shaders: List[str],
    base_dir: str,
    root_group: str,
    prefix: str,
    bone_name_to_node: Optional[Dict[str, str]] = None,
    char_name: str = "",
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
    cmds.addAttr(ctrl, longName="AutoFitBody", niceName="穿衣全身自动防穿模", attributeType="bool", defaultValue=True, keyable=True)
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
            acc_items = slot_data.get("acc_items", [])
            has_hair_acc = any(
                _classify_accessory_semantics(info_by_idx.get(int(a_idx), {"name": a_name}))[0]
                for a_idx, a_name, _, _ in acc_items
            )
            if not has_hair_acc:
                cmds.connectAttr(f"{ctrl}.Accessories", f"{acc_grp}.visibility", force=True)

            for a_idx, a_name, a_node, a_vis in acc_items:
                if not a_node or not cmds.objExists(a_node):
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
                    if has_hair_acc and not is_hair_like:
                        vis_md = cmds.createNode(
                            "multiplyDivide",
                            name=sanitize_maya_name(f"{prefix}_s{sel_idx}_acc{a_idx:02d}_visMD"),
                        )
                        cmds.connectAttr(f"{ctrl}.Accessories", f"{vis_md}.input1X", force=True)
                        cmds.connectAttr(f"{ctrl}.{acc_attr}", f"{vis_md}.input2X", force=True)
                        cmds.connectAttr(f"{vis_md}.outputX", f"{a_node}.visibility", force=True)
                    else:
                        cmds.connectAttr(f"{ctrl}.{acc_attr}", f"{a_node}.visibility", force=True)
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
    """Return (is_hair_like, semantic_type) using v4.2.1 metadata with attach_slot override & fallback."""
    sem_raw = str(acc_info.get("semantic_type", "") or "").lower()
    if bool(acc_info.get("is_hair_like", False)) or sem_raw == "hair_in_acc":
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


def build_accessory_grabbable_controllers(
    outfit_slot_groups: Dict[int, dict],
    bone_id_to_node: Dict[int, str],
    bone_name_to_node: Dict[str, str],
    root_group: str,
    prefix: str,
    outfit_ctrl: Optional[str] = None,
    slot_index_to_selector: Optional[Dict[int, int]] = None,
) -> List[str]:
    """Build grabbable accessory/headpiece controllers with FollowAttach/World/Hand_L/Hand_R Space switch."""
    acc_grp = cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_AccessoryCtrls_GRP"), parent=root_group)
    acc_grp = f"{root_group}|{acc_grp.split('|')[-1]}"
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
            part_meshes = [m for m in acc_info.get("part_meshes", []) if m and cmds.objExists(m)]
            if not part_meshes:
                continue

            is_hair_like, _ = _classify_accessory_semantics(acc_info, bone_id_to_node)
            if is_hair_like:
                continue

            (cx, cy, cz), (hx, hy, hz), ymax_primary = _measure_accessory_primary_bounds(part_meshes)
            drive_targets, attach_parent = _resolve_accessory_targets(
                acc_info, part_meshes, bone_id_to_node, head_j or root_group
            )
            drive_targets = [
                t for t in drive_targets
                if t and cmds.objExists(t)
                and not _mesh_has_skin_cluster(t)
                and not any(cmds.getAttr(f"{t}.{a}", lock=True) for a in ("tx", "ty", "tz", "rx", "ry", "rz"))
            ]
            if not drive_targets:
                continue

            acc_index = int(acc_info.get("acc_index", 0))
            clean_n = readable_ascii_name(acc_info.get("name", f"acc_{acc_index}"), f"acc_{acc_index}")
            cname = sanitize_maya_name(f"{prefix}_Acc_s{slot_idx}_{acc_index:02d}_{clean_n}_CTRL")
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
                    (0.0, y_ring, d_z + d_s),
                    (d_s, y_ring, d_z),
                    (0.0, y_ring, d_z - d_s),
                    (-d_s, y_ring, d_z),
                    (0.0, y_ring, d_z + d_s),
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
            created.append(ctrl)

    return created
