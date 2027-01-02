"""ADV ctrlBox-style 2D NURBS face panel helpers, unified v5.0.0 fallback ledger, and eye-brow anti-clip."""
from __future__ import annotations

import json
import os
import tempfile
from typing import Any, Dict, List, Optional, Tuple

import maya.cmds as cmds

from .face_contract_v5 import dedup_ledger_entries, is_body_part, measure_card_clearance, scan_adv_face_bones_scoped
from .materials import sanitize_maya_name
from .rig_sizing import _add_template_label, _make_rect_curve, _set_color


def _lock_xform_attrs(node: str, attrs: Tuple[str, ...]) -> None:
    for a in attrs:
        cmds.setAttr(f"{node}.{a}", lock=True, keyable=False, channelBox=False)


def _disable_on_top(node: str) -> None:
    if not node or not cmds.objExists(node):
        return
    shps = list(cmds.listRelatives(node, shapes=True, type="nurbsCurve", fullPath=True) or [])
    shps.extend(cmds.listRelatives(node, allDescendents=True, type="nurbsCurve", fullPath=True) or [])
    for shp in set(shps):
        try:
            cmds.setAttr(f"{shp}.alwaysDrawOnTop", 0)
        except Exception:
            pass


def _gate_anticlip(face_ctrl: str, name: str, true_plug: Any, false_plug: Any) -> str:
    cnd = cmds.createNode("condition", name=sanitize_maya_name(name))
    cmds.setAttr(f"{cnd}.operation", 0)
    cmds.setAttr(f"{cnd}.secondTerm", 1.0)
    if face_ctrl and cmds.attributeQuery("EyeBrowAntiClip", node=face_ctrl, exists=True):
        cmds.connectAttr(f"{face_ctrl}.EyeBrowAntiClip", f"{cnd}.firstTerm", force=True)
    else:
        cmds.setAttr(f"{cnd}.firstTerm", 1.0)
    cmds.connectAttr(true_plug, f"{cnd}.colorIfTrueR", force=True) if isinstance(true_plug, str) else cmds.setAttr(f"{cnd}.colorIfTrueR", float(true_plug))
    cmds.connectAttr(false_plug, f"{cnd}.colorIfFalseR", force=True) if isinstance(false_plug, str) else cmds.setAttr(f"{cnd}.colorIfFalseR", float(false_plug))
    return f"{cnd}.outColorR"


def make_expr_ledger_entry(
    code: str,
    target: str,
    message: str,
    fallback_action: str,
    severity: str = "info",
    recoverable: bool = True,
    detail: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Build a unified four-window v5.0.0 `fallback_ledger` entry (`stage='expression'`)."""
    return {
        "code": code,
        "severity": severity,
        "stage": "expression",
        "target": target,
        "message": message,
        "fallbackAction": fallback_action,
        "recoverable": bool(recoverable),
        "detail": dict(detail or {}),
    }


def create_remap_driver(
    src_plug: str,
    in_min: float,
    in_max: float,
    out_min: float,
    out_max: float,
    name: str,
) -> str:
    """Create a Maya `remapValue` node with explicit linear [0..1] ramp and return `outValue`."""
    rv = cmds.createNode("remapValue", name=sanitize_maya_name(name))
    cmds.setAttr(f"{rv}.inputMin", float(in_min)); cmds.setAttr(f"{rv}.inputMax", float(in_max))
    cmds.setAttr(f"{rv}.outputMin", float(out_min)); cmds.setAttr(f"{rv}.outputMax", float(out_max))
    for i, pos_val in ((0, 0.0), (1, 1.0)):
        cmds.setAttr(f"{rv}.value[{i}].value_Position", pos_val); cmds.setAttr(f"{rv}.value[{i}].value_FloatValue", pos_val); cmds.setAttr(f"{rv}.value[{i}].value_Interp", 1)
    cmds.connectAttr(src_plug, f"{rv}.inputValue", force=True)
    return f"{rv}.outValue"


def create_ctrlbox_2d_slider(
    name: str,
    label: str,
    pos_xy: Tuple[float, float],
    size: float,
    parent_ctrl: str,
    col_idx: int,
    mode: str = "quad",
) -> Dict[str, Any]:
    """Create an ADV ctrlBox / Osipa-style 2D NURBS slider with `remapValue` outputs."""
    half = float(size) * 0.5
    frm = _make_rect_curve(f"{name}_FRM", size, size, 16)
    frm = cmds.ls(cmds.parent(frm, parent_ctrl)[0], long=True)[0]
    cmds.setAttr(f"{frm}.translate", pos_xy[0], pos_xy[1], 0.0)
    for shp in cmds.listRelatives(frm, shapes=True, fullPath=True) or []:
        cmds.setAttr(f"{shp}.template", 1)
    for ax_pts, tag in (([(-half, 0.0, 0.0), (half, 0.0, 0.0)], "xh"), ([(0.0, -half, 0.0), (0.0, half, 0.0)], "yv")):
        g = cmds.ls(cmds.parent(cmds.curve(degree=1, point=ax_pts, name=f"{name}_{tag}"), frm)[0], long=True)[0]
        for shp in cmds.listRelatives(g, shapes=True, fullPath=True) or []:
            cmds.setAttr(f"{shp}.template", 1)
    _add_template_label(label, (0.0, half + 0.55, 0.0), 0.28, frm, f"{name}_lbl")
    hdl = cmds.circle(name=name, normal=(0, 0, 1), radius=max(0.38, size * 0.14), ch=False)[0]
    _set_color(hdl, col_idx, line_width=2.0, on_top=False)
    hdl = cmds.ls(cmds.parent(hdl, frm)[0], long=True)[0]
    cmds.setAttr(f"{hdl}.translate", 0.0, 0.0, 0.0)
    cmds.transformLimits(hdl, tx=(-half, half), etx=(True, True), ty=(-half, half), ety=(True, True), tz=(0.0, 0.0), etz=(True, True))
    _lock_xform_attrs(hdl, ("tz", "rx", "ry", "rz", "sx", "sy", "sz", "v"))
    _disable_on_top(frm)

    out: Dict[str, Any] = {"handle": hdl, "frame": frm, "half": half}
    if mode == "quad":
        out.update({
            "pos_x": create_remap_driver(f"{hdl}.translateX", 0.0, half, 0.0, 1.0, f"{name}_pxRV"),
            "neg_x": create_remap_driver(f"{hdl}.translateX", -half, 0.0, 1.0, 0.0, f"{name}_nxRV"),
            "pos_y": create_remap_driver(f"{hdl}.translateY", 0.0, half, 0.0, 1.0, f"{name}_pyRV"),
            "neg_y": create_remap_driver(f"{hdl}.translateY", -half, 0.0, 1.0, 0.0, f"{name}_nyRV"),
        })
    else:
        out["tx"], out["ty"] = f"{hdl}.translateX", f"{hdl}.translateY"
    return out


def create_ctrlbox_1d_slider(name: str, label: str, local_pos: Tuple[float, float, float], parent: str, col_idx: int, rail_height: float = 2.0, bipolar: bool = False) -> Dict[str, Any]:
    """Create an ADV ctrlBox 1D vertical NURBS rail slider driven by `remapValue`."""
    base_grp = cmds.group(empty=True, name=f"{name}_GRP", parent=parent)
    base_grp = f"{parent}|{base_grp.split('|')[-1]}"
    cmds.setAttr(f"{base_grp}.translate", local_pos[0], local_pos[1], local_pos[2])

    rail = cmds.ls(cmds.parent(_make_rect_curve(f"{name}_rail", 0.55, rail_height, 1), base_grp)[0], long=True)[0]
    cmds.setAttr(f"{rail}.translate", 0.0, 0.0 if bipolar else rail_height * 0.5, 0.0)
    cmds.setAttr(f"{rail}.rotate", 0.0, 0.0, 0.0)
    cmds.setAttr(f"{rail}.overrideEnabled", 1); cmds.setAttr(f"{rail}.overrideDisplayType", 1)

    hdl = cmds.circle(name=name, normal=(0, 0, 1), radius=0.42, ch=False)[0]
    _set_color(hdl, col_idx, line_width=2.0, on_top=False)
    hdl = cmds.ls(cmds.parent(hdl, base_grp)[0], long=True)[0]
    cmds.setAttr(f"{hdl}.translate", 0.0, 0.0, 0.0); cmds.setAttr(f"{hdl}.rotate", 0.0, 0.0, 0.0)
    half = rail_height * 0.5
    cmds.transformLimits(hdl, ty=(-half, half) if bipolar else (0.0, rail_height), ety=(True, True))
    _lock_xform_attrs(hdl, ("tx", "tz", "rx", "ry", "rz", "sx", "sy", "sz", "v"))
    _add_template_label(label, (0.0, -half - 0.75 if bipolar else -0.85, 0.0), 0.26, base_grp, name)
    _disable_on_top(base_grp)

    res: Dict[str, Any] = {"handle": hdl, "group": base_grp, "half": half}
    if bipolar:
        res.update({
            "pos_plug": create_remap_driver(f"{hdl}.translateY", 0.0, half, 0.0, 1.0, f"{name}_posRV"),
            "neg_plug": create_remap_driver(f"{hdl}.translateY", -half, 0.0, 1.0, 0.0, f"{name}_negRV"),
            "signed_plug": create_remap_driver(f"{hdl}.translateY", -half, half, -1.0, 1.0, f"{name}_sgnRV"),
        })
    else:
        res["out_plug"] = create_remap_driver(f"{hdl}.translateY", 0.0, rail_height, 0.0, 1.0, f"{name}_rv")
    return res


def measure_eye_brow_gap(bone_name_to_node: Optional[Dict[str, str]], geo_group: Optional[str], part_meta_map: Optional[Dict[str, dict]] = None) -> Dict[str, Any]:
    """Measure real world eye-to-brow vertical gap + `eyebrow_card`/`iris_card` front Z clearance."""
    bmap = bone_name_to_node or {}

    def _bpos(*names: str) -> Optional[Tuple[float, float, float]]:
        for n in names:
            j = bmap.get(n)
            if j and cmds.objExists(j):
                p = cmds.xform(j, q=True, ws=True, translation=True)
                return (float(p[0]), float(p[1]), float(p[2]))
        return None

    eye_l = _bpos("cf_J_hitomi_tx_L", "cm_J_hitomi_tx_L", "cf_J_Eye_rz_L", "cm_J_Eye_rz_L") or (3.1, 135.0, 3.6)
    eye_r = _bpos("cf_J_hitomi_tx_R", "cm_J_hitomi_tx_R", "cf_J_Eye_rz_R", "cm_J_Eye_rz_R") or (-3.1, 135.0, 3.6)
    eye_sep = max(3.2, min(12.0, abs(eye_l[0] - eye_r[0])))
    ref_gap = 0.62 * eye_sep

    clr = measure_card_clearance(geo_group, part_meta_map, eye_sep)
    mayu_mesh_min_y = clr["mayu_y_min"]
    z_ratio = clr["z_ratio"]

    out: Dict[str, Any] = {"eye_sep": round(eye_sep, 4), "z_gap": clr["z_gap"], "z_tight": bool(clr["z_tight"])}
    for side, ep, bnames in (
        ("L", eye_l, ("cf_J_Mayu_L", "cm_J_Mayu_L", "cf_J_Mayu_ty", "cm_J_Mayu_ty")),
        ("R", eye_r, ("cf_J_Mayu_R", "cm_J_Mayu_R", "cf_J_Mayu_ty", "cm_J_Mayu_ty")),
    ):
        bp = _bpos(*bnames)
        brow_y = bp[1] if bp else (ep[1] + ref_gap)
        if mayu_mesh_min_y is not None and (ep[1] + 0.5) < mayu_mesh_min_y < brow_y:
            brow_y = min(brow_y, mayu_mesh_min_y + 0.15)
        gap = max(1.0, brow_y - ep[1])
        y_ratio = max(0.45, min(1.15, gap / max(1.0, ref_gap)))
        out[side] = round(gap, 4)
        out[f"ratio_{side}"] = round(min(y_ratio, z_ratio) if z_ratio is not None else y_ratio, 4)
    return out


def wire_eye_size_sliders(prefix: str, ctrl: str, pos_l: Tuple[float, float, float], pos_r: Tuple[float, float, float], bone_name_to_node: Optional[Dict[str, str]], part_id_to_bs: Dict[str, Tuple[str, Dict[str, str]]], gap_info: Dict[str, float], target_drivers: Dict[str, List[str]]) -> Dict[str, str]:
    """Build bipolar `SLD_EyeSize_L/R` driving eye bones + any Mod eye-size BS with anti-clip."""
    if not cmds.attributeQuery("EyeBrowAntiClip", node=ctrl, exists=True):
        cmds.addAttr(ctrl, longName="EyeBrowAntiClip", niceName="眼眉防穿模钳位", attributeType="bool", defaultValue=True, keyable=True)
    bmap = bone_name_to_node or {}
    sl_l = create_ctrlbox_1d_slider(sanitize_maya_name(f"{prefix}_SLD_EyeSize_L"), "ESZ_L", pos_l, ctrl, 6, 2.2, bipolar=True)
    sl_r = create_ctrlbox_1d_slider(sanitize_maya_name(f"{prefix}_SLD_EyeSize_R"), "ESZ_R", pos_r, ctrl, 13, 2.2, bipolar=True)

    for side, sinfo in (("L", sl_l), ("R", sl_r)):
        # Two-piece mapping centered strictly at 0 -> 1.000: 1.0 + pos*up_gain - neg*0.22
        up_gain = _gate_anticlip(ctrl, f"{prefix}_eszUpGate_{side}", 0.22 * gap_info[f"ratio_{side}"], 0.30)
        md_d = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_eszDelta_{side}"))
        cmds.connectAttr(sinfo["pos_plug"], f"{md_d}.input1X", force=True); cmds.connectAttr(up_gain, f"{md_d}.input2X", force=True)
        cmds.connectAttr(sinfo["neg_plug"], f"{md_d}.input1Y", force=True); cmds.setAttr(f"{md_d}.input2Y", -0.22)
        pma_sc = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_eszSc_{side}"))
        cmds.setAttr(f"{pma_sc}.input1D[0]", 1.0); cmds.connectAttr(f"{md_d}.outputX", f"{pma_sc}.input1D[1]", force=True); cmds.connectAttr(f"{md_d}.outputY", f"{pma_sc}.input1D[2]", force=True)
        sc_plug = f"{pma_sc}.output1D"

        # Scale ONLY ONE eye bone per side (prefer eye orbit root, fallback to iris bone) on X/Y to prevent squared scaling & Z recession.
        for bname in (f"cf_J_Eye_rz_{side}", f"cm_J_Eye_rz_{side}", f"cf_J_hitomi_tx_{side}", f"cm_J_hitomi_tx_{side}"):
            jnt = bmap.get(bname)
            if not jnt or not cmds.objExists(jnt) or any(cmds.getAttr(f"{jnt}.{a}", lock=True) for a in ("sx", "sy")) or any(cmds.listConnections(f"{jnt}.{a}", s=True, d=False) for a in ("scale", "sx", "sy")):
                continue
            rest_s = cmds.getAttr(f"{jnt}.scale")[0]
            md = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_esz_{bname}"))
            for ax, ch, rv in (("X", "scaleX", rest_s[0]), ("Y", "scaleY", rest_s[1])):
                cmds.connectAttr(sc_plug, f"{md}.input1{ax}", force=True); cmds.setAttr(f"{md}.input2{ax}", float(rv))
                cmds.connectAttr(f"{md}.output{ax}", f"{jnt}.{ch}", force=True)
            break

        for _, (bs_node, name_map) in part_id_to_bs.items():
            for raw_n, alias in name_map.items():
                rl = raw_n.lower()
                side_ok = f"_{side.lower()}" in rl or not any(x in rl for x in ("_l", "_r"))
                if side_ok and any(k in rl for k in ("eyesize", "hitomi_big", "eye_big", "iris_big")):
                    if cmds.objExists(f"{bs_node}.{alias}"):
                        target_drivers.setdefault(f"{bs_node}.{alias}", []).append(sinfo["pos_plug"])
                elif side_ok and any(k in rl for k in ("hitomi_small", "eye_small", "iris_small")):
                    if cmds.objExists(f"{bs_node}.{alias}"):
                        target_drivers.setdefault(f"{bs_node}.{alias}", []).append(sinfo["neg_plug"])

    j_tz = bmap.get("cf_J_Eye_tz") or bmap.get("cm_J_Eye_tz")
    if j_tz and cmds.objExists(j_tz) and not cmds.getAttr(f"{j_tz}.tz", lock=True) and not (cmds.listConnections(f"{j_tz}.tz", s=True, d=False) or []):
        rz = float(cmds.getAttr(f"{j_tz}.translateZ"))
        min_gap = min(gap_info["L"], gap_info["R"])
        fwd_mult = 0.12 if gap_info.get("z_tight") else 0.22
        cmds.transformLimits(j_tz, tz=(rz - 0.35 * min_gap, rz + fwd_mult * min_gap), etz=(True, True))

    return {"SLD_EyeSize_L": sl_l["handle"], "SLD_EyeSize_R": sl_r["handle"]}


def build_mod_fallback_and_ledger(prefix: str, char_name: str, ctrl: str, part_id_to_bs: Dict[str, Tuple[str, Dict[str, str]]], spec_to_plugs: Dict[str, List[str]], wired_bs_plugs: set, missing_core: List[str], dedup_stats: Dict[str, int], gap_info: Dict[str, Any], fallback_pos: Tuple[float, float, float], max_fallback_attrs: int = 64, part_meta_map: Optional[Dict[str, dict]] = None, preflight_info: Optional[Dict[str, Any]] = None, root_group: str = "", extra_ledger_entries: Optional[List[Dict[str, Any]]] = None) -> Tuple[Optional[str], Dict[str, Any]]:
    """Route unmapped / non-standard Mod BlendShapes into a fallback control and emit v5.0.0 ledger."""
    fallback_entries: List[Dict[str, str]] = []
    skipped_non_face: List[str] = []

    for pid, (bs_node, name_map) in part_id_to_bs.items():
        if is_body_part(pid, part_meta_map, part_id_to_bs):
            skipped_non_face.append(pid)
            continue
        for raw_name, alias in name_map.items():
            if raw_name.lower().startswith(("k_f_", "cf_head_", "cm_head_", "vagina.")):
                continue
            plug = f"{bs_node}.{alias}"
            if plug not in wired_bs_plugs and cmds.objExists(plug):
                fallback_entries.append({"part_id": pid, "raw_name": raw_name, "plug": plug, "ctrl_attr": ""})

    fb_ctrl: Optional[str] = None
    added = 0
    if fallback_entries:
        fb_name = sanitize_maya_name(f"{prefix}_Face_ModFallback_CTRL")
        fb_ctrl = cmds.ls(cmds.parent(_make_rect_curve(fb_name, 3.4, 1.4, 17), ctrl)[0], long=True)[0]
        cmds.setAttr(f"{fb_ctrl}.translate", fallback_pos[0], fallback_pos[1], fallback_pos[2])
        _lock_xform_attrs(fb_ctrl, ("tx", "ty", "tz", "rx", "ry", "rz", "sx", "sy", "sz", "v"))
        _add_template_label("MOD FALLBACK", (0.0, -1.05, 0.0), 0.24, fb_ctrl, f"{fb_name}_lbl")
        _disable_on_top(fb_ctrl)

        for entry in fallback_entries:
            if added >= max_fallback_attrs:
                break
            plug = entry["plug"]
            if cmds.listConnections(plug, s=True, d=False):
                continue
            short = sanitize_maya_name(entry["raw_name"].split(".")[-1])[:24]
            aname = sanitize_maya_name(f"ModFB_{added:02d}_{short}")
            if cmds.attributeQuery(aname, node=fb_ctrl, exists=True):
                aname = f"{aname}_{added}"
            cmds.addAttr(fb_ctrl, longName=aname, niceName=entry["raw_name"][:32], attributeType="double", min=0.0, max=1.0, defaultValue=0.0, keyable=True)
            rv = create_remap_driver(f"{fb_ctrl}.{aname}", 0.0, 1.0, 0.0, 1.0, f"{prefix}_fbRV_{added:02d}")
            try:
                cmds.connectAttr(rv, plug, force=True)
                entry["ctrl_attr"] = aname
                added += 1
            except Exception:
                pass

    adv_face_joints = scan_adv_face_bones_scoped(root_group)
    fallback_ledger: List[Dict[str, Any]] = list(extra_ledger_entries or [])
    if missing_core:
        fallback_ledger.append(make_expr_ledger_entry("EXPR_CORE_BS_MISSING", ",".join(missing_core[:8]), f"缺失 {len(missing_core)} 个核心表情形态键，已跳过对应滑块接线。", "skip_missing_core_sliders", "warn", detail={"missing_core": list(missing_core)}))
    if fallback_entries:
        fb_t = fb_ctrl.split("|")[-1] if fb_ctrl else "ModFallback"
        fallback_ledger.append(make_expr_ledger_entry("EXPR_MOD_BS_FALLBACK", fb_t, f"已将 {len(fallback_entries)} 个非标/Mod 表情形态键归入兜底分组（挂载 {added} 个属性）。", "route_to_mod_fallback_ctrl", "info", detail={"count": len(fallback_entries), "wired_attrs": added, "sample": [e["raw_name"] for e in fallback_entries[:10]]}))
        if len(fallback_entries) > max_fallback_attrs:
            fallback_ledger.append(make_expr_ledger_entry("EXPR_MOD_BS_ATTR_CAP", fb_t, f"兜底形态键超出单控制器上限 {max_fallback_attrs}，剩余 {len(fallback_entries) - max_fallback_attrs} 项仅记入台账。", "record_overflow_in_ledger_only", "warn", detail={"overflow": len(fallback_entries) - max_fallback_attrs}))
    if dedup_stats.get("deduped", 0) > 0:
        fallback_ledger.append(make_expr_ledger_entry("EXPR_DUP_TARGET_DEDUPED", "expressions.json", f"已自动去重 {dedup_stats['deduped']} 条重复表情 target 映射。", "dedup_expression_target", "info", detail={"count": int(dedup_stats["deduped"])}))
    if dedup_stats.get("cross_prefix", 0) > 0:
        fallback_ledger.append(make_expr_ledger_entry("EXPR_CROSS_PREFIX_FILTERED", "expressions.json", f"已过滤 {dedup_stats['cross_prefix']} 条跨部位串前缀脏映射。", "filter_cross_prefix_target", "warn", detail={"count": int(dedup_stats["cross_prefix"])}))
    if min(gap_info.get("ratio_L", 1.0), gap_info.get("ratio_R", 1.0)) < 0.85 or gap_info.get("z_tight"):
        fallback_ledger.append(make_expr_ledger_entry("EXPR_EYE_BROW_CLAMP_ACTIVE", "CTRL_Face.EyeBrowAntiClip", "检测到眼眉间距偏窄或眉眼 Z 净空紧贴，已启用 EyeBrowAntiClip 防穿眉钳位。", "apply_eye_brow_gap_clamp", "info", detail={"eye_brow_gap_cm": gap_info}))
    if adv_face_joints:
        fallback_ledger.append(make_expr_ledger_entry("EXPR_ADV_FACE_BONE_GUARD", ",".join(adv_face_joints), "检测到意外的 ADV 面部骨骼节点，已保持原生 BlendShape 借壳驱动。", "keep_blendshape_shell_driver", "warn", detail={"unexpected_joints": adv_face_joints}))
    fallback_ledger = dedup_ledger_entries(fallback_ledger)

    ledger: Dict[str, Any] = {
        "schemaVersion": "5.0.0",
        "prefix": prefix,
        "char_name": char_name or prefix,
        "mapped_core_count": len(spec_to_plugs),
        "mapped_core": {k: list(v) for k, v in spec_to_plugs.items()},
        "missing_core": list(missing_core),
        "fallback_count": len(fallback_entries),
        "fallback_mod_shapes": fallback_entries,
        "skipped_non_face": skipped_non_face,
        "expressions_deduped": int(dedup_stats.get("deduped", 0)),
        "expressions_cross_prefix_filtered": int(dedup_stats.get("cross_prefix", 0)),
        "eye_brow_gap_cm": gap_info,
        "floating_card_parts": list((preflight_info or {}).get("floating_card_parts") or []),
        "adv_face_bone_guard": "ok" if not adv_face_joints else f"unexpected:{adv_face_joints}",
        "fallback_ledger": fallback_ledger,
    }
    try:
        base_cache = os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()
        ldir = os.path.join(base_cache, "KK_Maya_Pipeline", "face_ledgers")
        os.makedirs(ldir, exist_ok=True)
        lpath = os.path.join(ldir, f"{sanitize_maya_name(prefix)}_face_ledger.json")
        with open(lpath, "w", encoding="utf-8") as f:
            json.dump(ledger, f, ensure_ascii=False, indent=2)
        ledger["ledger_path"] = lpath
    except Exception:
        pass
    return fb_ctrl, ledger


def wire_panel_eye_aim_and_anticlip(prefix: str, face_ctrl: str, joy_eye_aim: Optional[str], joy_half: float, aim_ctrl: str, gap_info: Dict[str, float], brow_down_plugs: Dict[str, List[str]], fleshy_up_plug: str, eye_happy_plugs_by_side: Dict[str, List[str]], target_pmas: Dict[str, str], append_fn: Any) -> Dict[str, Any]:
    """Connect `JOY_EyeAim` additively to `EyeAim_PanelDRV` and clamp upward lid against brow."""
    panel_drv: Optional[str] = None
    if joy_eye_aim and cmds.objExists(joy_eye_aim) and cmds.objExists(aim_ctrl):
        drv_name = sanitize_maya_name(f"{prefix}_EyeAim_PanelDRV")
        if cmds.objExists(drv_name):
            panel_drv = cmds.ls(drv_name, long=True)[0]
        else:
            pars = cmds.listRelatives(aim_ctrl, parent=True, fullPath=True) or []
            if pars:
                panel_drv = cmds.group(empty=True, name=drv_name, parent=pars[0])
                cmds.setAttr(f"{panel_drv}.translate", 0.0, 0.0, 0.0); cmds.setAttr(f"{panel_drv}.rotate", 0.0, 0.0, 0.0)
                cmds.parent(aim_ctrl, panel_drv, relative=True)

        if panel_drv:
            up_clamped = 16.0 * (0.55 + 0.45 * min(gap_info.get("ratio_L", 1.0), gap_info.get("ratio_R", 1.0)))
            cmds.connectAttr(create_remap_driver(f"{joy_eye_aim}.translateX", -joy_half, joy_half, -18.0, 18.0, f"{prefix}_eyeAimPxRV"), f"{panel_drv}.translateX", force=True)
            rv_dn = create_remap_driver(f"{joy_eye_aim}.translateY", -joy_half, 0.0, -16.0, 0.0, f"{prefix}_eyeAimNyRV")
            rv_up_cl = create_remap_driver(f"{joy_eye_aim}.translateY", 0.0, joy_half, 0.0, up_clamped, f"{prefix}_eyeAimPyClRV")
            rv_up_fr = create_remap_driver(f"{joy_eye_aim}.translateY", 0.0, joy_half, 0.0, 16.0, f"{prefix}_eyeAimPyFrRV")
            up_plug = _gate_anticlip(face_ctrl, f"{prefix}_eyeAimUpGate", rv_up_cl, rv_up_fr)
            pma_y = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_eyeAimYSum"))
            cmds.connectAttr(rv_dn, f"{pma_y}.input1D[0]", force=True); cmds.connectAttr(up_plug, f"{pma_y}.input1D[1]", force=True)
            cmds.connectAttr(f"{pma_y}.output1D", f"{panel_drv}.translateY", force=True)

    clamped_plugs: List[str] = []
    for side in ("L", "R"):
        ratio_s = gap_info.get(f"ratio_{side}", 1.0)
        b_plugs = list(dict.fromkeys(brow_down_plugs.get(side) or []))
        lid_cap: Any = min(1.0, ratio_s)
        if b_plugs:
            pma_bd = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_browDnSum_{side}"))
            for i, bp in enumerate(b_plugs):
                if cmds.objExists(bp):
                    cmds.connectAttr(bp, f"{pma_bd}.input1D[{i}]", force=True)
            lid_cap = create_remap_driver(f"{pma_bd}.output1D", 0.0, 1.0, min(1.0, ratio_s), max(0.35, 0.55 * ratio_s), f"{prefix}_lidCapRV_{side}")

        eff_cap = _gate_anticlip(face_ctrl, f"{prefix}_lidCapGate_{side}", lid_cap, 1.0)
        md_fu = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_fleshyUpCap_{side}"))
        cmds.connectAttr(fleshy_up_plug, f"{md_fu}.input1X", force=True); cmds.connectAttr(eff_cap, f"{md_fu}.input2X", force=True)

        for dp in eye_happy_plugs_by_side.get(side) or []:
            if not cmds.objExists(dp):
                continue
            append_fn(dp, f"{md_fu}.outputX", target_pmas)
            src = cmds.listConnections(dp, s=True, d=False, plugs=False) or []
            if src and cmds.nodeType(src[0]) == "clamp":
                cmds.connectAttr(eff_cap, f"{src[0]}.maxR", force=True)
                clamped_plugs.append(dp)
            else:
                src_p = cmds.listConnections(dp, s=True, d=False, plugs=True) or []
                if src_p:
                    clp = cmds.createNode("clamp", name=sanitize_maya_name(f"{prefix}_ehCapClp_{side}_{len(clamped_plugs)}"))
                    cmds.setAttr(f"{clp}.minR", 0.0); cmds.connectAttr(eff_cap, f"{clp}.maxR", force=True)
                    cmds.connectAttr(src_p[0], f"{clp}.inputR", force=True); cmds.connectAttr(f"{clp}.outputR", dp, force=True)
                    clamped_plugs.append(dp)

    return {"panel_drv": panel_drv, "gap_info": gap_info, "clamped_plugs": clamped_plugs}
