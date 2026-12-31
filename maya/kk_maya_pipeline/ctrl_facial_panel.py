"""Standalone 3D solid-sphere slider facial panel & EyeAim rig for Koikatsu assets.

Zero-dependency leaf module (imports only stdlib, Maya APIs, and `sanitize_maya_name`).
Default `alwaysDrawOnTop` is OFF; single-step cleanup removes all tagged nodes cleanly.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

import maya.cmds as cmds

from .materials import sanitize_maya_name

_TAG_ATTR = "kkFacialPanelTag"
_SLIDER_HANDLE_ATTR = "kkFacialPanelSlider"
_RESTORE_SRC_ATTR = "kkFpRestoreSrc"
_RESTORE_DST_ATTR = "kkFpRestoreDst"

# (id, label, section, mode: 'uni'|'bi', color_idx, pos_tokens, neg_tokens)
PANEL_SLIDER_SPECS: List[Tuple[str, str, str, str, int, List[str], List[str]]] = [
    # Mouth: 5 unidirectional vowels + 3 bidirectional emotion/corner combos
    ("Mouth_A", "A", "mouth", "uni", 14, ["_a_l_op", "_a_s_op", "jawopen", "vrc.v_aa", "mouth_a"], []),
    ("Mouth_I", "I", "mouth", "uni", 14, ["_i_l_op", "_i_s_op", "vrc.v_ih", "mouth_i"], []),
    ("Mouth_U", "U", "mouth", "uni", 14, ["_u_l_op", "_u_s_op", "vrc.v_ou", "mouth_u"], []),
    ("Mouth_E", "E", "mouth", "uni", 14, ["_e_l_op", "_e_s_op", "vrc.v_e", "mouth_e"], []),
    ("Mouth_O", "O", "mouth", "uni", 14, ["_o_l_op", "_o_s_op", "vrc.v_oh", "mouth_o"], []),
    ("Mouth_SmileSad", "Sm/Sd", "mouth", "bi", 20, ["_egao_op", "_bisyou_op", "_niko_op", "mouthsmile", "smile"], ["_sabisi_op", "_kanasi_op", "mouthfrown", "mouthsad", "frown"]),
    ("Mouth_SurpKiss", "Sr/Ks", "mouth", "bi", 20, ["_odoro_op", "_uresi_op", "mouthsurprise"], ["_kisu_op", "_kiss", "mouthpucker", "pucker"]),
    ("Mouth_AngryCat", "An/Ct", "mouth", "bi", 20, ["_ikari_op", "mouthangry"], ["_neko_op", "mouthcat"]),
    # Eyes: unified + independent L/R
    ("Eye_Blink", "Blink", "eyes", "uni", 18, ["_def_cl", "eyeblink", "blink"], []),
    ("Eye_SmileSquint", "Sm/Sq", "eyes", "bi", 18, ["_egao_cl", "_egao_op", "eyesmile"], ["_gyu_cl", "_gyu02_cl", "eyesquint", "squint"]),
    ("Eye_WideSad", "Wd/Sd", "eyes", "bi", 18, ["_bisyou_op", "_doya_op", "eyewide"], ["_kanasi_op", "_setunai_op", "_naki_op", "eyesad"]),
    ("Eye_Blink_L", "BnkL", "eyes", "uni", 6, ["_winkl_op", "eyeblinkleft", "eyeblink_l", "blink_l", "wink_l"], []),
    ("Eye_Blink_R", "BnkR", "eyes", "uni", 13, ["_winkr_op", "eyeblinkright", "eyeblink_r", "blink_r", "wink_r"], []),
    ("Eye_Squint_L", "SqtL", "eyes", "uni", 6, ["_gyul_op", "_gyul02_op", "squint_l"], []),
    ("Eye_Squint_R", "SqtR", "eyes", "uni", 13, ["_gyur_op", "_gyur02_op", "squint_r"], []),
    # Brows: unified + independent L/R
    ("Brow_UpDown", "Up/Dn", "brows", "bi", 17, ["_odoro_op", "browup", "browouterup"], ["_oko_op", "browdown", "browangry"]),
    ("Brow_WorrySmug", "Wr/Sg", "brows", "bi", 17, ["_koma_op", "_huan_op", "_rakutan_op", "browsad", "browinnerup"], ["_doya_op", "_sinken_op", "browsmug"]),
    ("Brow_Fine_L", "BrwL", "brows", "bi", 6, ["_gimol_op", "_sianl_op"], ["_oko2l_op", "brow_l_down"]),
    ("Brow_Fine_R", "BrwR", "brows", "bi", 13, ["_gimor_op", "_sianr_op"], ["_oko2r_op", "brow_r_down"]),
    # Extras: tongue / blush / highlight / tear (auto-attached only when real matching BS exists)
    ("FX_Tongue", "Tong", "extras", "uni", 9, ["_pero_cl", "_name_op", "tongueout", "tongue"], []),
    ("FX_Blush", "Blsh", "extras", "uni", 9, ["blush", "hoho", "cheek_red"], []),
    ("FX_Highlight", "HiLt", "extras", "uni", 17, ["highlight", "kira", "star_eye", "heart_eye"], []),
    ("FX_Tear", "Tear", "extras", "uni", 6, ["namida", "tear"], []),
]

_SECTION_HINTS: Dict[str, Tuple[str, ...]] = {
    "mouth": ("kuti", "mouth", "jaw", "vrc", "mth", "lip", "smile", "frown", "kiss", "pucker", "cat"),
    "eyes": ("eye", "blink", "wink", "squint", "hitomi", "siro"),
    "brows": ("mayu", "brow"),
    "extras": ("tongue", "pero", "name", "blush", "hoho", "cheek", "highlight", "kira", "namida", "tear", "star", "heart"),
}

# Muted slot-frame RGB colors intentionally staggered against bright wireframe sphere handles.
_SLOT_RGB: Dict[str, Tuple[float, float, float]] = {
    "brows": (0.26, 0.38, 0.54),
    "eyes": (0.52, 0.38, 0.28),
    "mouth": (0.36, 0.32, 0.56),
    "extras": (0.30, 0.48, 0.48),
}
_ZERO_TICK_RGB: Tuple[float, float, float] = (0.65, 0.68, 0.72)


def _tag_node(node: str, prefix: str) -> None:
    if node and cmds.objExists(node):
        try:
            if not cmds.attributeQuery(_TAG_ATTR, node=node, exists=True):
                cmds.addAttr(node, longName=_TAG_ATTR, dataType="string", keyable=False)
            cmds.setAttr(f"{node}.{_TAG_ATTR}", prefix, type="string")
        except Exception:
            pass


def _style_curve(
    node: str,
    color_idx: int,
    line_width: float = 1.6,
    template: bool = False,
    rgb: Optional[Tuple[float, float, float]] = None,
) -> None:
    for shp in cmds.listRelatives(node, shapes=True, fullPath=True) or []:
        if template:
            cmds.setAttr(f"{shp}.template", 1)
        elif rgb is not None:
            cmds.setAttr(f"{shp}.overrideEnabled", 1)
            cmds.setAttr(f"{shp}.overrideRGBColors", 1)
            cmds.setAttr(f"{shp}.overrideColorRGB", rgb[0], rgb[1], rgb[2], type="double3")
            try:
                cmds.setAttr(f"{shp}.lineWidth", line_width)
            except Exception:
                pass
        else:
            cmds.setAttr(f"{shp}.overrideEnabled", 1)
            cmds.setAttr(f"{shp}.overrideRGBColors", 0)
            cmds.setAttr(f"{shp}.overrideColor", color_idx)
            try:
                cmds.setAttr(f"{shp}.lineWidth", line_width)
            except Exception:
                pass
        try:
            cmds.setAttr(f"{shp}.alwaysDrawOnTop", 0)
        except Exception:
            pass


def _wire_sphere_curve(name: str, radius: float, color_idx: int, line_width: float = 2.0) -> str:
    """Create a 3-ring orthogonal NURBS wireframe sphere controller (zero materials/SGs)."""
    c_xy = cmds.circle(name=name, normal=(0, 0, 1), radius=radius, sections=16, ch=False)[0]
    for norm in ((0, 1, 0), (1, 0, 0)):
        c_tmp = cmds.circle(normal=norm, radius=radius, sections=16, ch=False)[0]
        for shp in cmds.listRelatives(c_tmp, shapes=True, fullPath=True) or []:
            cmds.parent(shp, c_xy, shape=True, relative=True)
        cmds.delete(c_tmp)
    _style_curve(c_xy, color_idx, line_width=line_width)
    return c_xy


def _rect_curve(
    name: str,
    w: float,
    h: float,
    color_idx: int = 16,
    template: bool = False,
    rgb: Optional[Tuple[float, float, float]] = None,
    line_width: float = 1.6,
) -> str:
    hw, hh = w * 0.5, h * 0.5
    crv = cmds.curve(degree=1, point=[(-hw, -hh, 0), (hw, -hh, 0), (hw, hh, 0), (-hw, hh, 0), (-hw, -hh, 0)], name=name)
    _style_curve(crv, color_idx, line_width=line_width, template=template, rgb=rgb)
    return crv


def _add_label(text: str, pos: Tuple[float, float, float], scale: float, parent: str, name_hint: str, prefix: str) -> Optional[str]:
    try:
        res = cmds.textCurves(text=text, font="Arial", ch=False, name=sanitize_maya_name(f"{name_hint}_lbl"))
        grp = res[0]
        bb = cmds.exactWorldBoundingBox(grp)
        cmds.move(-0.5 * (bb[0] + bb[3]), -0.5 * (bb[1] + bb[4]), 0.0, grp, r=True)
        cmds.makeIdentity(grp, apply=True, translate=True)
        grp = cmds.ls(cmds.parent(grp, parent)[0], long=True)[0]
        cmds.setAttr(f"{grp}.translate", pos[0], pos[1], pos[2])
        cmds.setAttr(f"{grp}.scale", scale, scale, scale)
        cmds.setAttr(f"{grp}.overrideEnabled", 1); cmds.setAttr(f"{grp}.overrideDisplayType", 1)
        for shp in cmds.listRelatives(grp, allDescendents=True, type="nurbsCurve", fullPath=True) or []:
            try:
                cmds.setAttr(f"{shp}.alwaysDrawOnTop", 0)
            except Exception:
                pass
        _tag_node(grp, prefix)
        return grp
    except Exception:
        return None


def _lock_attrs(node: str, attrs: Tuple[str, ...]) -> None:
    for a in attrs:
        cmds.setAttr(f"{node}.{a}", lock=True, keyable=False, channelBox=False)


def _collect_blendshape_plugs(face_meshes: Optional[List[str]]) -> List[Tuple[str, str, str]]:
    """Collect `(raw_name_lower, bs_node, plug)` across all visible `face_meshes` blendShapes."""
    entries: List[Tuple[str, str, str]] = []
    seen_plugs: set = set()
    bs_seen: set = set()
    meshes = list(face_meshes or [])
    if not meshes:
        return entries

    for m in meshes:
        if not m or not cmds.objExists(m):
            continue
        shps = [m] if cmds.nodeType(m) == "mesh" else (
            [s for s in (cmds.listRelatives(m, allDescendents=True, type="mesh", fullPath=True) or [])
             if not cmds.getAttr(f"{s}.intermediateObject")]
        )
        for shp in shps:
            for bs in cmds.listHistory(shp, pruneDagObjects=True) or []:
                if cmds.nodeType(bs) != "blendShape" or bs in bs_seen:
                    continue
                bs_seen.add(bs)
                pairs = cmds.aliasAttr(bs, q=True) or []
                for i in range(0, len(pairs) - 1, 2):
                    al, wt = pairs[i], pairs[i + 1]
                    if not (wt.startswith("weight[") and wt.endswith("]")):
                        continue
                    plug = f"{bs}.{al}"
                    if plug not in seen_plugs and cmds.objExists(plug):
                        seen_plugs.add(plug)
                        entries.append((al.lower(), bs, plug))
    return entries


def _match_bs_plugs(tokens: List[str], section: str, bs_entries: List[Tuple[str, str, str]]) -> List[str]:
    """Match blendShape plugs priority-first: return all hits for the first matching token."""
    if not tokens or not bs_entries:
        return []
    hints = _SECTION_HINTS.get(section, ())
    skip_prefixes = ("k_f_", "cf_head_", "cm_head_", "vagina.", "vagina_", "sexfaces")
    for tok in tokens:
        tl = tok.lower()
        hits: List[str] = []
        seen: set = set()
        for low, _, plug in bs_entries:
            if low.startswith(skip_prefixes):
                continue
            if hints and not any(h in low for h in hints):
                continue
            if tl not in low:
                continue
            # Guard L/R tokens on eye/brow sections; mouth vowel *_l_op means "large open".
            if section != "mouth":
                if (tl.endswith("_l") or tl.endswith("_l_op")) and ("_r_" in low or low.endswith("_r")):
                    continue
                if (tl.endswith("_r") or tl.endswith("_r_op")) and ("_l_" in low or low.endswith("_l")):
                    continue
            if plug not in seen:
                seen.add(plug)
                hits.append(plug)
        if hits:
            return hits
    return []


def _create_sphere_slider(
    prefix: str,
    spec_id: str,
    label: str,
    mode: str,
    color_idx: int,
    pos_xy: Tuple[float, float],
    parent: str,
    section: str = "mouth",
) -> Dict[str, Any]:
    """Build a 3-ring wireframe NURBS sphere slider inside a contrasting colored slot frame (`[0,1]` or `[-1,1]`)."""
    tag = sanitize_maya_name(f"{prefix}_FP_{spec_id}")
    grp = cmds.group(empty=True, name=f"{tag}_GRP", parent=parent)
    grp = f"{parent}|{grp.split('|')[-1]}"
    cmds.setAttr(f"{grp}.translate", pos_xy[0], pos_xy[1], 0.0)

    is_bi = (mode == "bi")
    lo, hi = (-1.0, 1.0) if is_bi else (0.0, 1.0)
    slot_h = hi - lo + 0.36
    slot_rgb = _SLOT_RGB.get(section, (0.36, 0.38, 0.48))
    slot = cmds.ls(cmds.parent(_rect_curve(f"{tag}_SLOT", 0.52, slot_h, rgb=slot_rgb, line_width=1.0), grp)[0], long=True)[0]
    cmds.setAttr(f"{slot}.translate", 0.0, 0.5 * (lo + hi), -0.05)
    _lock_attrs(slot, ("tx", "ty", "tz", "rx", "ry", "rz", "sx", "sy", "sz", "v"))

    if is_bi:
        mid_tick = cmds.ls(cmds.parent(cmds.curve(degree=1, point=[(-0.34, 0.0, -0.04), (0.34, 0.0, -0.04)], name=f"{tag}_ZERO"), grp)[0], long=True)[0]
        _style_curve(mid_tick, 16, line_width=1.0, rgb=_ZERO_TICK_RGB)
        _lock_attrs(mid_tick, ("tx", "ty", "tz", "rx", "ry", "rz", "sx", "sy", "sz", "v"))
        _tag_node(mid_tick, prefix)

    hdl = cmds.ls(cmds.parent(_wire_sphere_curve(tag, radius=0.28, color_idx=color_idx, line_width=2.0), grp)[0], long=True)[0]
    cmds.setAttr(f"{hdl}.translate", 0.0, 0.0, 0.0)
    cmds.transformLimits(hdl, ty=(lo, hi), ety=(True, True))
    _lock_attrs(hdl, ("tx", "tz", "rx", "ry", "rz", "sx", "sy", "sz", "v"))
    cmds.addAttr(hdl, longName=_SLIDER_HANDLE_ATTR, attributeType="bool", defaultValue=True, keyable=False)
    cmds.setAttr(f"{hdl}.{_SLIDER_HANDLE_ATTR}", True)

    _add_label(label, (0.0, lo - 0.52, 0.0), 0.22, grp, tag, prefix)
    _tag_node(grp, prefix); _tag_node(slot, prefix); _tag_node(hdl, prefix)

    sr_pos = cmds.createNode("setRange", name=f"{tag}_posSR")
    cmds.setAttr(f"{sr_pos}.minX", 0.0); cmds.setAttr(f"{sr_pos}.maxX", 1.0)
    cmds.setAttr(f"{sr_pos}.oldMinX", 0.0); cmds.setAttr(f"{sr_pos}.oldMaxX", 1.0)
    cmds.connectAttr(f"{hdl}.translateY", f"{sr_pos}.valueX", force=True)
    _tag_node(sr_pos, prefix)

    out: Dict[str, Any] = {"handle": hdl, "group": grp, "pos_plug": f"{sr_pos}.outValueX", "neg_plug": None}
    if is_bi:
        sr_neg = cmds.createNode("setRange", name=f"{tag}_negSR")
        cmds.setAttr(f"{sr_neg}.minX", 1.0); cmds.setAttr(f"{sr_neg}.maxX", 0.0)
        cmds.setAttr(f"{sr_neg}.oldMinX", -1.0); cmds.setAttr(f"{sr_neg}.oldMaxX", 0.0)
        cmds.connectAttr(f"{hdl}.translateY", f"{sr_neg}.valueX", force=True)
        _tag_node(sr_neg, prefix)
        out["neg_plug"] = f"{sr_neg}.outValueX"
    return out


def _find_bone_any(head_joint: Optional[str], names: Tuple[str, ...]) -> Optional[str]:
    root_top = cmds.ls(head_joint, long=True)[0].split("|")[1] if (head_joint and cmds.objExists(head_joint) and "|" in cmds.ls(head_joint, long=True)[0]) else ""
    for n in names:
        hits = cmds.ls(f"*|{n}", type="joint", long=True) or cmds.ls(n, type="joint", long=True) or []
        if root_top:
            scoped = [h for h in hits if h.startswith(f"|{root_top}|")]
            if scoped:
                return scoped[0]
        if hits:
            return hits[0]
    return None


def _build_eye_aim_system(prefix: str, sys_root: str, head_joint: Optional[str]) -> Dict[str, Any]:
    """Build `AimEye_M` + `AimEye_L/R` with `follow` (0=World, 1=Head) driving KK eye bones."""
    j_l = _find_bone_any(head_joint, ("cf_J_hitomi_tx_L", "cm_J_hitomi_tx_L", "cf_J_Eye_rz_L", "cm_J_Eye_rz_L"))
    j_r = _find_bone_any(head_joint, ("cf_J_hitomi_tx_R", "cm_J_hitomi_tx_R", "cf_J_Eye_rz_R", "cm_J_Eye_rz_R"))
    if not (j_l and j_r):
        return {"status": "skipped_no_eye_bones", "aim_m": None, "aim_l": None, "aim_r": None}

    pl = cmds.xform(j_l, q=True, ws=True, t=True)
    pr = cmds.xform(j_r, q=True, ws=True, t=True)
    ipd = max(3.2, min(12.0, abs(pl[0] - pr[0])))
    aim_z = max(pl[2], pr[2]) + max(28.0, ipd * 5.8)
    mid = (0.5 * (pl[0] + pr[0]), 0.5 * (pl[1] + pr[1]), aim_z)

    aim_grp = cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_FP_AimEye_GRP"), parent=sys_root)
    aim_grp = f"{sys_root}|{aim_grp.split('|')[-1]}"
    cmds.setAttr(f"{aim_grp}.inheritsTransform", 0)
    w_ref = cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_FP_AimWorld_REF"), parent=aim_grp)
    cmds.setAttr(f"{w_ref}.inheritsTransform", 0)
    cmds.xform(w_ref, ws=True, t=mid)
    aim_off = cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_FP_AimEye_M_OFF"), parent=aim_grp)
    cmds.xform(aim_off, ws=True, t=mid)
    _tag_node(aim_grp, prefix); _tag_node(w_ref, prefix); _tag_node(aim_off, prefix)

    aim_m = cmds.ls(cmds.parent(_rect_curve(sanitize_maya_name(f"{prefix}_FP_AimEye_M"), ipd * 1.9, max(2.6, ipd * 0.65), 17), aim_off)[0], long=True)[0]
    cmds.setAttr(f"{aim_m}.translate", 0.0, 0.0, 0.0); cmds.setAttr(f"{aim_m}.rotate", 0.0, 0.0, 0.0)
    _lock_attrs(aim_m, ("rx", "ry", "rz", "sx", "sy", "sz", "v"))
    cmds.addAttr(aim_m, longName="follow", niceName="跟随头部(0世界/1头部)", attributeType="double", min=0.0, max=1.0, defaultValue=1.0, keyable=True)
    _tag_node(aim_m, prefix)

    if head_joint and cmds.objExists(head_joint):
        pc_a = cmds.parentConstraint(w_ref, head_joint, aim_off, name=sanitize_maya_name(f"{prefix}_fpAimFollowPC"), maintainOffset=True)[0]
        cmds.setAttr(f"{pc_a}.interpType", 2)
        wa = cmds.parentConstraint(pc_a, q=True, weightAliasList=True) or []
        if len(wa) >= 2:
            rev = cmds.createNode("reverse", name=sanitize_maya_name(f"{prefix}_fpAimFollowRev"))
            cmds.connectAttr(f"{aim_m}.follow", f"{rev}.inputX", force=True)
            cmds.connectAttr(f"{rev}.outputX", f"{pc_a}.{wa[0]}", force=True)
            cmds.connectAttr(f"{aim_m}.follow", f"{pc_a}.{wa[1]}", force=True)
            _tag_node(rev, prefix)
        _tag_node(pc_a, prefix)

    subs: Dict[str, str] = {}
    driven_count = 0
    for side, j_eye, pos, col in (("L", j_l, pl, 6), ("R", j_r, pr, 13)):
        s_off = cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_FP_AimEye_{side}_OFF"), parent=aim_m)
        cmds.xform(s_off, ws=True, t=(pos[0], pos[1], aim_z))
        sc = cmds.ls(cmds.parent(_wire_sphere_curve(sanitize_maya_name(f"{prefix}_FP_AimEye_{side}"), radius=max(0.55, ipd * 0.12), color_idx=col, line_width=2.0), s_off)[0], long=True)[0]
        cmds.setAttr(f"{sc}.translate", 0.0, 0.0, 0.0)
        _lock_attrs(sc, ("rx", "ry", "rz", "sx", "sy", "sz", "v"))
        _tag_node(s_off, prefix); _tag_node(sc, prefix)
        subs[side] = sc

        if any(cmds.listConnections(f"{j_eye}.{a}", s=True, d=False) for a in ("rotate", "rx", "ry", "rz")):
            continue
        piv_par = head_joint if (head_joint and cmds.objExists(head_joint)) else aim_grp
        piv = cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_FP_EyeAimPiv_{side}"), parent=piv_par)
        cmds.xform(piv, ws=True, t=pos, rotation=(0.0, 0.0, 0.0))
        _tag_node(piv, prefix)
        kw_up: Dict[str, Any] = {"worldUpType": "objectrotation", "worldUpVector": (0, 1, 0), "worldUpObject": head_joint} if (head_joint and cmds.objExists(head_joint)) else {"worldUpType": "scene"}
        ac = cmds.aimConstraint(sc, piv, name=sanitize_maya_name(f"{prefix}_fpEyeAimC_{side}"), aimVector=(0, 0, 1), upVector=(0, 1, 0), maintainOffset=False, **kw_up)[0]
        oc = cmds.orientConstraint(piv, j_eye, name=sanitize_maya_name(f"{prefix}_fpEyeOC_{side}"), maintainOffset=True)[0]
        cmds.setAttr(f"{oc}.interpType", 2)
        _tag_node(ac, prefix); _tag_node(oc, prefix)
        driven_count += 1

    return {"status": "ok" if driven_count == 2 else f"partial_{driven_count}", "aim_m": aim_m, "aim_l": subs.get("L"), "aim_r": subs.get("R"), "driven_bones": driven_count}


def _next_input1d_index(pma_node: str) -> int:
    idxs = cmds.getAttr(f"{pma_node}.input1D", multiIndices=True) or []
    return (max(int(i) for i in idxs) + 1) if idxs else 0


def _append_unique_input1d(pma_node: str, src_plugs: List[str]) -> int:
    existing = set(cmds.listConnections(f"{pma_node}.input1D", s=True, d=False, plugs=True) or [])
    next_i = _next_input1d_index(pma_node)
    added = 0
    for sp in src_plugs:
        if sp and sp not in existing and cmds.objExists(sp):
            cmds.connectAttr(sp, f"{pma_node}.input1D[{next_i}]", force=True)
            existing.add(sp)
            next_i += 1
            added += 1
    return added


def get_facial_panel_sliders(prefix: str = "") -> List[str]:
    """Return all facial panel wireframe-sphere slider handle transforms matching `prefix`."""
    clean_p = sanitize_maya_name(prefix) if prefix else ""
    bare_p = clean_p.split(":")[-1] if ":" in clean_p else clean_p
    hits: List[str] = []
    for n in cmds.ls(f"*.{_SLIDER_HANDLE_ATTR}", objectsOnly=True, long=True) or []:
        if not cmds.objExists(n):
            continue
        if clean_p:
            tag_val = ""
            if cmds.attributeQuery(_TAG_ATTR, node=n, exists=True):
                tag_val = str(cmds.getAttr(f"{n}.{_TAG_ATTR}") or "")
            if tag_val not in (clean_p, bare_p) and not n.split("|")[-1].startswith(f"{clean_p}_FP_"):
                continue
        hits.append(n)
    return hits


def reset_facial_panel_sliders(prefix: str = "") -> int:
    """Reset translateY=0.0 on every unlocked facial panel slider handle for `prefix`."""
    count = 0
    for hdl in get_facial_panel_sliders(prefix):
        try:
            if not cmds.getAttr(f"{hdl}.translateY", lock=True):
                cmds.setAttr(f"{hdl}.translateY", 0.0)
                count += 1
        except Exception:
            pass
    return count


def cleanup_facial_panel(prefix: str) -> int:
    """Delete all nodes tagged by `build_facial_panel` for `prefix` and restore spliced BS inputs."""
    clean_p = sanitize_maya_name(prefix)
    targets = [
        n for n in cmds.ls(f"*.{_TAG_ATTR}", objectsOnly=True, long=True) or []
        if cmds.objExists(n) and str(cmds.getAttr(f"{n}.{_TAG_ATTR}") or "") == clean_p
    ]
    # Restore any pre-existing direct blendShape connections before deleting splice clamps.
    for n in targets:
        if cmds.objExists(n) and cmds.attributeQuery(_RESTORE_SRC_ATTR, node=n, exists=True) and cmds.attributeQuery(_RESTORE_DST_ATTR, node=n, exists=True):
            r_src = str(cmds.getAttr(f"{n}.{_RESTORE_SRC_ATTR}") or "")
            r_dst = str(cmds.getAttr(f"{n}.{_RESTORE_DST_ATTR}") or "")
            if r_src and r_dst and cmds.objExists(r_src) and cmds.objExists(r_dst):
                try:
                    cmds.connectAttr(r_src, r_dst, force=True)
                except Exception:
                    pass

    def _del_key(node: str) -> Tuple[int, int]:
        nt = cmds.nodeType(node)
        if "Constraint" in nt:
            return (0, 0)
        if "dagNode" not in (cmds.nodeType(node, inherited=True) or []):
            return (1, 0)
        return (2, -node.count("|"))

    targets.sort(key=_del_key)
    removed = 0
    for n in targets:
        if cmds.objExists(n):
            try:
                cmds.delete(n); removed += 1
            except Exception:
                pass
    return removed


def build_facial_panel(
    prefix: str,
    head_joint: Optional[str],
    face_meshes: Optional[List[str]],
    main_ctrl: Optional[str] = None,
    side_offset: Tuple[float, float, float] = (22.0, 2.0, 0.0),
    panel_scale: float = 1.6,
    enable_eye_aim: bool = True,
    parent_group: Optional[str] = None,
    existing_target_pmas: Optional[Dict[str, str]] = None,
    def_fade_pmas: Optional[Dict[str, str]] = None,
    allow_additive_splice: bool = True,
) -> Dict[str, Any]:
    """Build a 3D wireframe-sphere slider facial panel with optional additive BS splicing."""
    pref = sanitize_maya_name(prefix or "KK_Face")
    cleanup_facial_panel(pref)

    sys_root = cmds.group(empty=True, name=f"{pref}_FacialPanel_GRP")
    if parent_group and cmds.objExists(parent_group):
        sys_root = cmds.ls(cmds.parent(sys_root, parent_group)[0], long=True)[0]
    else:
        sys_root = cmds.ls(sys_root, long=True)[0]
    _tag_node(sys_root, pref)

    head_pos = cmds.xform(head_joint, q=True, ws=True, t=True) if (head_joint and cmds.objExists(head_joint)) else [0.0, 140.0, 0.0]
    dock_pos = (float(head_pos[0]) + float(side_offset[0]), float(head_pos[1]) + float(side_offset[1]), float(head_pos[2]) + float(side_offset[2]))
    panel_off = cmds.group(empty=True, name=f"{pref}_FP_Board_OFF", parent=sys_root)
    cmds.xform(panel_off, ws=True, t=dock_pos)
    static_ref = cmds.group(empty=True, name=f"{pref}_FP_SideDock_REF", parent=sys_root)
    cmds.setAttr(f"{static_ref}.inheritsTransform", 0)
    cmds.xform(static_ref, ws=True, t=dock_pos)
    if main_ctrl and cmds.objExists(main_ctrl):
        pc_d = cmds.parentConstraint(main_ctrl, static_ref, maintainOffset=True)[0]
        cmds.setAttr(f"{pc_d}.interpType", 2); _tag_node(pc_d, pref)
    _tag_node(panel_off, pref); _tag_node(static_ref, pref)

    board_w, board_h = 12.6, 12.2
    board_ctrl = cmds.ls(cmds.parent(_rect_curve(f"{pref}_FP_Panel_CTRL", board_w, board_h, 17), panel_off)[0], long=True)[0]
    cmds.setAttr(f"{board_ctrl}.translate", 0.0, 0.0, 0.0); cmds.setAttr(f"{board_ctrl}.rotate", 0.0, 0.0, 0.0)
    sc_v = max(0.25, float(panel_scale))
    cmds.setAttr(f"{board_ctrl}.scale", sc_v, sc_v, sc_v)
    _lock_attrs(board_ctrl, ("v",))
    cmds.addAttr(board_ctrl, longName="FollowHead", niceName="跟随头部/停靠侧边", attributeType="bool", defaultValue=True, keyable=True)
    cmds.addAttr(board_ctrl, longName="ShowPanel", niceName="显示表情面板", attributeType="bool", defaultValue=True, keyable=True)
    _add_label("FACIAL PANEL", (0.0, board_h * 0.5 + 0.65, 0.0), 0.42, board_ctrl, f"{pref}_FP_Title", pref)
    _tag_node(board_ctrl, pref)

    if head_joint and cmds.objExists(head_joint):
        pc_b = cmds.parentConstraint(static_ref, head_joint, panel_off, name=f"{pref}_fpBoardFollowPC", maintainOffset=True)[0]
        cmds.setAttr(f"{pc_b}.interpType", 2)
        wa = cmds.parentConstraint(pc_b, q=True, weightAliasList=True) or []
        if len(wa) >= 2:
            rev_b = cmds.createNode("reverse", name=f"{pref}_fpBoardFollowRev")
            cmds.connectAttr(f"{board_ctrl}.FollowHead", f"{rev_b}.inputX", force=True)
            cmds.connectAttr(f"{rev_b}.outputX", f"{pc_b}.{wa[0]}", force=True)
            cmds.connectAttr(f"{board_ctrl}.FollowHead", f"{pc_b}.{wa[1]}", force=True)
            _tag_node(rev_b, pref)
        _tag_node(pc_b, pref)

    content_grp = cmds.group(empty=True, name=f"{pref}_FP_Content_GRP", parent=board_ctrl)
    cmds.connectAttr(f"{board_ctrl}.ShowPanel", f"{content_grp}.visibility", force=True)
    _tag_node(content_grp, pref)

    bs_entries = _collect_blendshape_plugs(face_meshes)
    section_rows = (("brows", "BROWS", 4.35), ("eyes", "EYES", 1.15), ("mouth", "MOUTH", -2.05), ("extras", "EXTRAS", -4.75))
    target_drivers: Dict[str, List[str]] = {}
    sliders: Dict[str, str] = {}
    section_counts: Dict[str, int] = {k: 0 for k, _, _ in section_rows}
    skipped_specs: List[str] = []

    for sec_key, sec_lbl, row_y in section_rows:
        specs = [s for s in PANEL_SLIDER_SPECS if s[2] == sec_key]
        active_specs = []
        for s in specs:
            pos_hits = _match_bs_plugs(s[5], sec_key, bs_entries)
            neg_hits = _match_bs_plugs(s[6], sec_key, bs_entries) if s[3] == "bi" else []
            if pos_hits or neg_hits:
                active_specs.append((s, pos_hits, neg_hits))
            else:
                skipped_specs.append(s[0])
        if not active_specs:
            continue
        _add_label(sec_lbl, (-board_w * 0.5 + 1.05, row_y + 1.32, 0.0), 0.24, content_grp, f"{pref}_FP_{sec_key}", pref)
        n = len(active_specs)
        dx = min(1.38, (board_w - 1.6) / max(1, n))
        x0 = -0.5 * (n - 1) * dx
        for i, ((sid, lbl, _, mode, col_idx, _, _), pos_hits, neg_hits) in enumerate(active_specs):
            s_out = _create_sphere_slider(pref, sid, lbl, mode, col_idx, (x0 + i * dx, row_y), content_grp, section=sec_key)
            sliders[sid] = s_out["handle"]
            section_counts[sec_key] += 1
            for dp in pos_hits:
                target_drivers.setdefault(dp, []).append(s_out["pos_plug"])
            if s_out["neg_plug"]:
                for dp in neg_hits:
                    target_drivers.setdefault(dp, []).append(s_out["neg_plug"])

            # Feed ctrl_face default-pattern fade PMAs so pulling a slider fades p00_def cleanly.
            if isinstance(def_fade_pmas, dict):
                fade_keys: Tuple[str, ...] = ()
                if sec_key == "brows":
                    fade_keys = ("eyebrow_L",) if sid.endswith("_L") else (("eyebrow_R",) if sid.endswith("_R") else ("eyebrow_L", "eyebrow_R"))
                elif sec_key == "eyes":
                    fade_keys = ("eyes_L",) if sid.endswith("_L") else (("eyes_R",) if sid.endswith("_R") else ("eyes_L", "eyes_R"))
                elif sec_key == "mouth" or sid == "FX_Tongue":
                    fade_keys = ("mouth_L", "mouth_R")
                src_list = [s_out["pos_plug"]] + ([s_out["neg_plug"]] if s_out["neg_plug"] else [])
                for gkey in fade_keys:
                    pma_ov = def_fade_pmas.get(gkey)
                    if pma_ov and cmds.objExists(pma_ov):
                        _append_unique_input1d(pma_ov, src_list)

    wired_plugs = 0
    for dst_plug, srcs in target_drivers.items():
        if not cmds.objExists(dst_plug):
            continue
        uniq = list(dict.fromkeys(srcs))
        existing_in = cmds.listConnections(dst_plug, s=True, d=False, plugs=True) or []
        if not existing_in:
            if len(uniq) == 1:
                cmds.connectAttr(uniq[0], dst_plug, force=True)
            else:
                pma = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{pref}_fp_{dst_plug.replace('.', '_')}_sum"))
                for idx, sp in enumerate(uniq):
                    cmds.connectAttr(sp, f"{pma}.input1D[{idx}]", force=True)
                clp = cmds.createNode("clamp", name=sanitize_maya_name(f"{pref}_fp_{dst_plug.replace('.', '_')}_clp"))
                cmds.setAttr(f"{clp}.minR", 0.0); cmds.setAttr(f"{clp}.maxR", 1.0)
                cmds.connectAttr(f"{pma}.output1D", f"{clp}.inputR", force=True)
                cmds.connectAttr(f"{clp}.outputR", dst_plug, force=True)
                _tag_node(pma, pref); _tag_node(clp, pref)
            wired_plugs += 1
        elif allow_additive_splice:
            pma_exist = existing_target_pmas.get(dst_plug) if isinstance(existing_target_pmas, dict) else None
            if pma_exist and cmds.objExists(pma_exist):
                _append_unique_input1d(pma_exist, uniq)
            else:
                safe = sanitize_maya_name(f"{pref}_fpSplice_{dst_plug.replace('.', '_')}")
                pma = cmds.createNode("plusMinusAverage", name=f"{safe}_sum")
                cmds.connectAttr(existing_in[0], f"{pma}.input1D[0]", force=True)
                for idx, sp in enumerate(uniq, start=1):
                    cmds.connectAttr(sp, f"{pma}.input1D[{idx}]", force=True)
                clp = cmds.createNode("clamp", name=f"{safe}_clp")
                cmds.setAttr(f"{clp}.minR", 0.0); cmds.setAttr(f"{clp}.maxR", 1.0)
                cmds.connectAttr(f"{pma}.output1D", f"{clp}.inputR", force=True)
                cmds.connectAttr(f"{clp}.outputR", dst_plug, force=True)
                cmds.addAttr(clp, longName=_RESTORE_SRC_ATTR, dataType="string", keyable=False)
                cmds.addAttr(clp, longName=_RESTORE_DST_ATTR, dataType="string", keyable=False)
                cmds.setAttr(f"{clp}.{_RESTORE_SRC_ATTR}", existing_in[0], type="string")
                cmds.setAttr(f"{clp}.{_RESTORE_DST_ATTR}", dst_plug, type="string")
                _tag_node(pma, pref); _tag_node(clp, pref)
            wired_plugs += 1

    eye_aim = _build_eye_aim_system(pref, sys_root, head_joint) if enable_eye_aim else {"status": "disabled"}
    return {
        "panel_root": sys_root,
        "panel_ctrl": board_ctrl,
        "sliders": sliders,
        "section_counts": section_counts,
        "slider_count": len(sliders),
        "wired_bs_plugs": wired_plugs,
        "skipped_specs": skipped_specs,
        "eye_aim": eye_aim,
    }
