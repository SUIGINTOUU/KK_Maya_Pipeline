"""Commercial-Grade Maya Outfit Switcher & 3D Viewport Facial GUI Board.

Both systems are 100% pure Maya Dependency Graph (DG) driven (zero scriptJobs needed at playback,
works identically if scene is opened on any Maya workstation without our plugin installed!):

1. CTRL_Outfit:
   - OutfitSlot enum (supports vanilla 7 slots + KK_MoreOutfits custom slots)
   - 9 garment slots with Off / Half / On enum switching
   - Accessories master visibility + BodyAlphaMask toggle (default False = solid nude body)

2. Commercial 3D Viewport Face GUI Board (`*_CTRL_Face`):
   - Framed 3D NURBS board next to head (with `FollowHead` space toggle)
   - Real draggable, clamped [0..1] 3D viewport sliders with clean curve labels:
       * Eyebrows: Angry, Sad, Surp, Smug, Curious
       * Eyes:     Blink_L, Blink_R, Blink, Smile, Happy, Angry, Sad, Tight (with auto f00_def_op fade-out -> ZERO double eyelid deformation!)
       * LipSync:  A, I, U, E, O (Japanese standard vowel shapes)
       * Mouth:    Smile, Gentle, Cat(:3), Angry, Sad, Surp, Kiss, Tongue
   - Full game preset dropdowns (EyebrowPattern / EyesPattern / MouthPattern + Openness) on CTRL_Face
   - Direct FX toggles: Tears_S / Tears_M / Tears_L, TongueVisible
"""

import math
from typing import Dict, List, Optional, Tuple

import maya.cmds as cmds

from .materials import sanitize_maya_name, wire_body_alpha_mask_switcher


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


# Commercial 3D Face GUI & On-Face slider definitions:
# (slider_id, short_label, row_group, color_idx, exact_kk_tokens, fallback_suffixes_or_arkit)
FACE_SLIDER_SPECS: List[Tuple[str, str, str, int, List[str], List[str]]] = [
    # Row 0: Eyebrows (Yellow/Gold = 17)
    ("Brow_Angry", "Angry", "brow", 17, ["mayuge.mayu00_oko_op"], ["_oko_op", "browdown", "browangry"]),
    ("Brow_Sad", "Sad", "brow", 17, ["mayuge.mayu00_koma_op"], ["_koma_op", "browinnerup", "browsad", "browworry"]),
    ("Brow_Surp", "Surp", "brow", 17, ["mayuge.mayu00_odoro_op"], ["_odoro_op", "browouterup", "browsurprise", "browup"]),
    ("Brow_Smug", "Smug", "brow", 17, ["mayuge.mayu00_doya_op"], ["_doya_op", "browsmug"]),
    ("Brow_CurL", "CurL", "brow", 17, ["mayuge.mayu00_gimoL_op"], ["_gimol_op"]),
    ("Brow_CurR", "CurR", "brow", 17, ["mayuge.mayu00_gimoR_op"], ["_gimor_op"]),

    # Row 1: Eyes (Cyan = 18; L=Blue 6, R=Red 13) — exact Unity BlendShape names + general/ARKit fallbacks
    ("Blink_L", "BnkL", "eye", 6,
     ["eye_face.f00_winkl_op", "eye_nose.nl00_winkl_op", "eye_naL.naL00_winkl_op", "eye_naM.naM00_winkl_op", "eye_naS.naS00_winkl_op"],
     ["_winkl_op", "eyeblinkleft", "eyeblink_l", "blink_l", "wink_l"]),
    ("Blink_R", "BnkR", "eye", 13,
     ["eye_face.f00_winkr_op", "eye_nose.nl00_winkr_op", "eye_naL.naL00_winkr_op", "eye_naM.naM00_winkr_op", "eye_naS.naS00_winkr_op"],
     ["_winkr_op", "eyeblinkright", "eyeblink_r", "blink_r", "wink_r"]),
    ("Blink_Both", "Blink", "eye", 18,
     ["eye_face.f00_def_cl", "eye_nose.nl00_def_cl", "eye_naL.naL00_def_cl", "eye_naM.naM00_def_cl", "eye_naS.naS00_def_cl"],
     ["_def_cl", "eyeblink", "blink"]),
    ("Eye_Smile", "Egao", "eye", 18,
     ["eye_face.f00_egao_cl", "eye_nose.nl00_egao_cl", "eye_naL.naL00_egao_cl", "eye_naM.naM00_egao_cl", "eye_naS.naS00_egao_cl"],
     ["_egao_cl", "eyesmile", "joy_eye", "eye_joy"]),
    ("Eye_Happy", "Happy", "eye", 18,
     ["eye_face.f00_egao_op", "eye_nose.nl00_egao_op", "eye_naL.naL00_egao_op", "eye_naM.naM00_egao_op", "eye_naS.naS00_egao_op"],
     ["_egao_op", "eyewide", "eyehappy"]),
    ("Eye_Angry", "Angry", "eye", 18,
     ["eye_face.f00_ikari_op", "eye_nose.nl00_ikari_op", "eye_naL.naL00_ikari_op", "eye_naM.naM00_ikari_op", "eye_naS.naS00_ikari_op"],
     ["_ikari_op", "eyeangry", "eyesquint"]),
    ("Eye_Sad", "Sad", "eye", 18,
     ["eye_face.f00_kanasi_op", "eye_nose.nl00_kanasi_op", "eye_naL.naL00_kanasi_op", "eye_naM.naM00_kanasi_op", "eye_naS.naS00_kanasi_op"],
     ["_kanasi_op", "eyesad"]),
    ("Eye_Tight", "Tight", "eye", 18,
     ["eye_face.f00_gyu_cl", "eye_nose.nl00_gyu_cl", "eye_naL.naL00_gyu_cl", "eye_naM.naM00_gyu_cl", "eye_naS.naS00_gyu_cl"],
     ["_gyu_cl", "eyetight"]),

    # Row 2: Lip-Sync Vowels A/I/U/E/O (Green = 14)
    ("Lip_A", "A", "lip", 14, ["kuti_face.f00_a_l_op", "kuti_nose.nl00_a_l_op", "kuti_sita.t00_a_l_op"], ["_a_l_op", "jawopen", "vrc.v_aa", "mouth_a", "mth_a", "a"]),
    ("Lip_I", "I", "lip", 14, ["kuti_face.f00_i_l_op", "kuti_nose.nl00_i_l_op", "kuti_sita.t00_i_l_op"], ["_i_l_op", "vrc.v_ih", "mouth_i", "mth_i", "i"]),
    ("Lip_U", "U", "lip", 14, ["kuti_face.f00_u_l_op", "kuti_nose.nl00_u_l_op", "kuti_sita.t00_u_l_op"], ["_u_l_op", "mouthpucker", "vrc.v_ou", "mouth_u", "mth_u", "u"]),
    ("Lip_E", "E", "lip", 14, ["kuti_face.f00_e_l_op", "kuti_nose.nl00_e_l_op", "kuti_sita.t00_e_l_op"], ["_e_l_op", "vrc.v_e", "mouth_e", "mth_e", "e"]),
    ("Lip_O", "O", "lip", 14, ["kuti_face.f00_o_l_op", "kuti_nose.nl00_o_l_op", "kuti_sita.t00_o_l_op"], ["_o_l_op", "mouthfunnel", "vrc.v_oh", "mouth_o", "mth_o", "o"]),

    # Row 3: Mouth Expressions (Pink = 20)
    ("Mouth_Smile", "Smile", "mouth", 20, ["kuti_face.f00_egao_op", "kuti_nose.nl00_egao_op", "kuti_sita.t00_egao_op"], ["_egao_op", "mouthsmile", "smile"]),
    ("Mouth_Gentle", "Soft", "mouth", 20, ["kuti_face.f00_bisyou_op", "kuti_nose.nl00_bisyou_op", "kuti_sita.t00_bisyou_op"], ["_bisyou_op", "mouthgentle", "smirk"]),
    ("Mouth_Cat", "Cat", "mouth", 20, ["kuti_face.f00_neko_op", "kuti_nose.nl00_neko_op", "kuti_sita.t00_neko_op"], ["_neko_op", "mouthcat"]),
    ("Mouth_Angry", "Angry", "mouth", 20, ["kuti_face.f00_ikari_op", "kuti_nose.nl00_ikari_op", "kuti_sita.t00_ikari_op"], ["_ikari_op", "mouthangry"]),
    ("Mouth_Sad", "Sad", "mouth", 20, ["kuti_face.f00_sabisi_op", "kuti_nose.nl00_sabisi_op", "kuti_sita.t00_sabisi_op"], ["_sabisi_op", "mouthfrown", "mouthsad"]),
    ("Mouth_Surp", "Surp", "mouth", 20, ["kuti_face.f00_odoro_op", "kuti_nose.nl00_odoro_op", "kuti_sita.t00_odoro_op"], ["_odoro_op", "mouthsurprise"]),
    ("Mouth_Kiss", "Kiss", "mouth", 20, ["kuti_face.f00_kisu_op", "kuti_nose.nl00_kisu_op", "kuti_sita.t00_kisu_op"], ["_kisu_op", "mouthkiss", "mouthpucker"]),
    ("Mouth_Tongue", "Pero", "mouth", 20, ["kuti_face.f00_pero_cl", "kuti_nose.nl00_pero_cl", "kuti_sita.t00_pero_cl"], ["_pero_cl", "tongueout", "tongue"]),
]


def measure_character_metrics(
    bone_name_to_node: Optional[Dict[str, str]] = None,
    geo_group: Optional[str] = None,
) -> Dict[str, float]:
    """Measure adaptive height, hip/head/shoulder metrics for ANY body (chibi, tall, female, male, custom)."""
    bmap = bone_name_to_node or {}

    def _jy(*names: str) -> Optional[float]:
        for n in names:
            j = bmap.get(n)
            if j and cmds.objExists(j):
                return float(cmds.xform(j, q=True, ws=True, translation=True)[1])
        return None

    def _jx(*names: str) -> Optional[float]:
        for n in names:
            j = bmap.get(n)
            if j and cmds.objExists(j):
                return float(cmds.xform(j, q=True, ws=True, translation=True)[0])
        return None

    head_y = _jy("cf_j_head", "cm_j_head", "Head", "head")
    hips_y = _jy("cf_j_hips", "cm_j_hips", "Root", "Hips", "hips")
    chest_y = _jy("cf_j_spine03", "cm_j_spine03", "Chest", "chest")
    foot_y = _jy("cf_j_toes_L", "cm_j_toes_L", "cf_j_leg03_L", "cm_j_leg03_L")
    shd_lx = _jx("cf_j_arm00_L", "cm_j_arm00_L", "Shoulder_L")
    shd_rx = _jx("cf_j_arm00_R", "cm_j_arm00_R", "Shoulder_R")

    geo_min_y, geo_max_y = None, None
    if geo_group and cmds.objExists(geo_group):
        try:
            bb = cmds.exactWorldBoundingBox(geo_group)
            if bb[4] > bb[1] + 20.0:
                geo_min_y, geo_max_y = float(bb[1]), float(bb[4])
        except Exception:
            pass

    base_y = foot_y if foot_y is not None else (geo_min_y if geo_min_y is not None else 0.0)
    if head_y is None:
        head_y = (geo_max_y - 18.0) if geo_max_y is not None else 142.0
    char_h = max(60.0, (head_y - base_y) * 1.15)
    h_scale = max(0.55, min(1.60, char_h / 158.0))

    if hips_y is None:
        hips_y = base_y + char_h * 0.56
    if chest_y is None:
        chest_y = base_y + char_h * 0.78

    # Measure true head/hair top Y safely (ignore ultra-tall weapons/wings by capping around head_y + 38*h_scale)
    head_top_y = head_y + 22.0 * h_scale
    if geo_group and cmds.objExists(geo_group):
        try:
            max_h_cand = head_top_y
            for shp in cmds.listRelatives(geo_group, allDescendents=True, type="mesh", fullPath=True) or []:
                if cmds.getAttr(f"{shp}.intermediateObject"):
                    continue
                par = cmds.listRelatives(shp, parent=True, fullPath=True)
                if not par:
                    continue
                low = par[0].split("|")[-1].lower()
                if any(k in low for k in ("face", "head", "hair", "kami", "toufa", "hat", "acs")):
                    mbb = cmds.exactWorldBoundingBox(shp)
                    if mbb[4] <= head_y + 38.0 * h_scale and mbb[4] > max_h_cand:
                        max_h_cand = float(mbb[4])
            head_top_y = max_h_cand
        except Exception:
            pass

    shd_half = abs(shd_lx - shd_rx) * 0.5 if (shd_lx is not None and shd_rx is not None) else (15.0 * h_scale)
    return {
        "height": char_h,
        "h_scale": h_scale,
        "base_y": base_y,
        "hips_y": hips_y,
        "chest_y": chest_y,
        "head_y": head_y,
        "head_top_y": head_top_y,
        "shd_half_w": max(8.0, shd_half),
    }


def _set_color(node: str, color_idx: int, line_width: float = 2.0, on_top: bool = True) -> None:
    for shp in cmds.listRelatives(node, shapes=True, fullPath=True) or []:
        cmds.setAttr(f"{shp}.overrideEnabled", 1)
        cmds.setAttr(f"{shp}.overrideColor", color_idx)
        try:
            cmds.setAttr(f"{shp}.lineWidth", line_width)
        except Exception:
            pass
        if on_top:
            try:
                cmds.setAttr(f"{shp}.alwaysDrawOnTop", 1)
            except Exception:
                pass


def _make_rect_curve(name: str, w: float, h: float, color_idx: int) -> str:
    hw, hh = w * 0.5, h * 0.5
    pts = [(-hw, -hh, 0), (hw, -hh, 0), (hw, hh, 0), (-hw, hh, 0), (-hw, -hh, 0)]
    crv = cmds.curve(degree=1, point=pts, name=name)
    _set_color(crv, color_idx)
    return crv


def _make_nurbs_box_ctrl(name: str, pos: Tuple[float, float, float], size: float = 8.0, color_idx: int = 17) -> str:
    ctrl = _make_rect_curve(name, size, size, color_idx)
    cmds.xform(ctrl, ws=True, translation=pos)
    for attr in ("sx", "sy", "sz", "v"):
        cmds.setAttr(f"{ctrl}.{attr}", lock=True, keyable=False, channelBox=False)
    return ctrl


def _sanitize_enum_label(raw: str, idx: int) -> str:
    clean = (raw or f"Item_{idx}").replace(":", "_").replace("=", "_").strip()
    return clean if clean else f"Item_{idx}"


def _add_template_label(text: str, pos: Tuple[float, float, float], scale: float, parent: str, name_hint: str) -> None:
    """Create crisp non-selectable viewport curve text inside a 3D GUI board."""
    try:
        res = cmds.textCurves(text=text, font="Arial", ch=False, name=sanitize_maya_name(name_hint + "_lbl"))
        txt_grp = res[0]
        # Center bounding box horizontally
        bb = cmds.exactWorldBoundingBox(txt_grp)
        cx = (bb[0] + bb[3]) * 0.5
        cy = (bb[1] + bb[4]) * 0.5
        cmds.move(-cx, -cy, 0, txt_grp, r=True)
        cmds.makeIdentity(txt_grp, apply=True, translate=True)
        txt_grp = cmds.ls(cmds.parent(txt_grp, parent)[0], long=True)[0]
        cmds.setAttr(f"{txt_grp}.translate", pos[0], pos[1], pos[2])
        cmds.setAttr(f"{txt_grp}.scale", scale, scale, scale)
        cmds.setAttr(f"{txt_grp}.overrideEnabled", 1)
        cmds.setAttr(f"{txt_grp}.overrideDisplayType", 1)  # Template (non-selectable)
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

    enum_labels = []
    seen_labels = set()
    for i, om in enumerate(outfits_meta):
        lbl = _sanitize_enum_label(om.get("name", f"Slot_{i}"), i)
        if lbl in seen_labels:
            lbl = f"{lbl}_{i}"
        seen_labels.add(lbl)
        enum_labels.append(lbl)

    cmds.addAttr(ctrl, longName="OutfitSlot", attributeType="enum", enumName=":".join(enum_labels), defaultValue=0, keyable=True)

    for _, attr_name in CLOTHES_ATTR_INFO:
        cmds.addAttr(ctrl, longName=attr_name, attributeType="enum", enumName="Off:Half:On", defaultValue=2, keyable=True)

    cmds.addAttr(ctrl, longName="Accessories", attributeType="bool", defaultValue=True, keyable=True)
    # 3-Mode BodyAlphaMask: 0=Off (solid nude), 1=Auto (ON when dressed, OFF when nude!), 2=ForceOn
    cmds.addAttr(ctrl, longName="BodyAlphaMask", attributeType="enum", enumName="Off:Auto:ForceOn", defaultValue=1, keyable=True)
    # Auto-flatten protruding nipple bones when wearing Top/Bra (matches Koikatsu DisableShapeNip!)
    cmds.addAttr(ctrl, longName="AutoFlattenNipple", attributeType="bool", defaultValue=True, keyable=True)

    outfit_masks: List[Tuple[int, str]] = []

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
            cmds.connectAttr(f"{ctrl}.Accessories", f"{acc_grp}.visibility", force=True)
            # Also expose individual per-accessory toggles on CTRL_Outfit (supports any number of modded/vanilla accessories!)
            for a_idx, a_name, a_node, a_vis in slot_data.get("acc_items", []):
                if not a_node or not cmds.objExists(a_node):
                    continue
                acc_attr = sanitize_maya_name(f"Shipin_{a_idx:02d}", f"Shipin_{a_idx:02d}")
                if not cmds.attributeQuery(acc_attr, node=ctrl, exists=True):
                    cmds.addAttr(ctrl, longName=acc_attr, attributeType="bool", defaultValue=bool(a_vis), keyable=True)
                try:
                    cmds.connectAttr(f"{ctrl}.{acc_attr}", f"{a_node}.visibility", force=True)
                except Exception:
                    pass

    if body_shaders and outfit_masks:
        try:
            wire_body_alpha_mask_switcher(body_shaders, outfit_masks, base_dir, ctrl, prefix)
        except Exception as exc:
            cmds.warning(f"[KK_Maya] Body Alpha Mask switcher warning: {exc}")

    return ctrl


def _create_viewport_slider(
    slider_name: str,
    label: str,
    local_pos: Tuple[float, float, float],
    parent: str,
    color_idx: int,
    rail_height: float = 2.6,
) -> Tuple[str, str]:
    """Create a studio-standard clamped [0..1] 3D viewport slider inside the Face GUI Board.

    Returns:
        (handle_ctrl_full_path, normalized_output_plug_0_to_1)
    """
    base_grp = cmds.group(empty=True, name=f"{slider_name}_GRP", parent=parent)
    base_grp = f"{parent}|{base_grp.split('|')[-1]}"
    cmds.setAttr(f"{base_grp}.translate", local_pos[0], local_pos[1], local_pos[2])

    # Non-selectable rail outline (MUST zero local tx/tz after parenting!)
    rail = _make_rect_curve(f"{slider_name}_rail", 0.55, rail_height, 1)
    rail = cmds.ls(cmds.parent(rail, base_grp)[0], long=True)[0]
    cmds.setAttr(f"{rail}.translate", 0.0, rail_height * 0.5, 0.0)
    cmds.setAttr(f"{rail}.rotate", 0.0, 0.0, 0.0)
    cmds.setAttr(f"{rail}.overrideEnabled", 1)
    cmds.setAttr(f"{rail}.overrideDisplayType", 1)  # Template

    # Draggable circle handle — CRITICAL: zero local translate BEFORE setting transformLimits
    # so negative-Y rows (lip/mouth) start at exact ty=0.0 instead of clamped max 2.6!
    handle = cmds.circle(name=slider_name, normal=(0, 0, 1), radius=0.45, ch=False)[0]
    _set_color(handle, color_idx, line_width=2.0, on_top=True)
    handle = cmds.ls(cmds.parent(handle, base_grp)[0], long=True)[0]
    cmds.setAttr(f"{handle}.translate", 0.0, 0.0, 0.0)
    cmds.setAttr(f"{handle}.rotate", 0.0, 0.0, 0.0)
    cmds.transformLimits(handle, ty=(0.0, rail_height), ety=(True, True))
    for attr in ("tx", "tz", "rx", "ry", "rz", "sx", "sy", "sz", "v"):
        cmds.setAttr(f"{handle}.{attr}", lock=True, keyable=False, channelBox=False)

    # Normalize ty [0..rail_height] -> [0..1]
    md = cmds.createNode("multiplyDivide", name=f"{slider_name}_norm")
    cmds.connectAttr(f"{handle}.translateY", f"{md}.input1X", force=True)
    cmds.setAttr(f"{md}.input2X", 1.0 / rail_height)

    _add_template_label(label, (0.0, -0.85, 0.0), 0.28, base_grp, slider_name)
    return handle, f"{md}.outputX"


def _find_matching_bs_plugs(
    tokens: List[str],
    part_id_to_bs: Dict[str, Tuple[str, Dict[str, str]]],
    row_group: str = "",
    fallback_suffixes: Optional[List[str]] = None,
) -> List[str]:
    """Find Maya blendShape.alias plugs across ALL head meshes (face, teeth, canines, eyelashes, sclera, tongue, ARKit).

    Tier 1 (Koikatsu native): Matches exact tokens PLUS ALL meshes sharing the same Koikatsu group prefix
      (`mayuge*`, `eye_*`, `kuti_*`) and exact Koikatsu suffix (e.g. `_a_l_op`, `_winkl_op`, `_oko_op`),
      automatically binding separate `cf_O_tooth` (`kuti_ha.*`), `cf_O_canine` (`kuti_yaeba.*`),
      `cf_O_eyeline`/`cf_O_eyeline_low` (`eye_line_u/l.*`), and `cf_Ohitomi_L/R` (`eye_siroL/R.*`)!
    Tier 2 (fallback if Tier 1 empty): Group-safe suffix or ARKit/VRM alias match (never triggers `k_f_` sculpt shapes!).
    """
    matches: List[str] = []
    seen = set()
    token_set = {t.lower() for t in tokens}
    kk_prefixes = {
        "brow": ("mayuge",),
        "eye": ("eye_",),
        "lip": ("kuti_",),
        "mouth": ("kuti_",),
    }.get(row_group, ())
    kk_suffixes = [s.lower() for s in (fallback_suffixes or []) if s.startswith("_")]

    for _, (bs_node, name_map) in part_id_to_bs.items():
        for raw_name, alias in name_map.items():
            rl = raw_name.lower()
            if rl.startswith("k_f_") or rl.startswith("cf_head_") or rl.startswith("cm_head_"):
                continue
            hit = rl in token_set
            if not hit and kk_prefixes and kk_suffixes:
                if rl.startswith(kk_prefixes) and any(rl.endswith(sfx) for sfx in kk_suffixes):
                    hit = True
            if hit:
                plug = f"{bs_node}.{alias}"
                if plug not in seen and cmds.objExists(plug):
                    seen.add(plug)
                    matches.append(plug)
    if matches or not fallback_suffixes:
        return matches

    # Tier 2: generalized matching for non-KK / ARKit / VRM / custom heads
    grp_hints = {
        "brow": ("mayu", "brow"),
        "eye": ("eye", "blink", "wink", "eyelid"),
        "lip": ("kuti", "mouth", "jaw", "vrc", "mth", "lip"),
        "mouth": ("kuti", "mouth", "jaw", "vrc", "mth", "lip", "smile", "tongue", "pero"),
    }.get(row_group, ())
    fb_low = [s.lower() for s in fallback_suffixes]

    for _, (bs_node, name_map) in part_id_to_bs.items():
        for raw_name, alias in name_map.items():
            rl = raw_name.lower()
            if rl.startswith("k_f_") or rl.startswith("cf_head_") or rl.startswith("cm_head_"):
                continue
            hit = False
            for fb in fb_low:
                if fb.startswith("_"):
                    if rl.endswith(fb) and (not grp_hints or any(h in rl for h in grp_hints)):
                        hit = True
                        break
                elif len(fb) <= 2:
                    if rl == fb or rl.endswith("." + fb) or rl.endswith("_" + fb):
                        hit = True
                        break
                else:
                    if rl == fb or rl.endswith("." + fb) or fb in rl:
                        if not grp_hints or any(h in rl for h in grp_hints) or any(h in fb for h in grp_hints):
                            hit = True
                            break
            if hit:
                plug = f"{bs_node}.{alias}"
                if plug not in seen and cmds.objExists(plug):
                    seen.add(plug)
                    matches.append(plug)
    return matches


def _init_bs_lr_split_context(
    bone_name_to_node: Optional[Dict[str, str]] = None,
) -> dict:
    """Create a cached context for exact per-vertex X-axis L/R BlendShape splitting."""
    bmap = bone_name_to_node or {}
    center_x = 0.0
    left_sign = 1.0
    try:
        j_head = bmap.get("cf_j_head") or bmap.get("cm_j_head")
        if j_head and cmds.objExists(j_head):
            center_x = float(cmds.xform(j_head, q=True, ws=True, translation=True)[0])
        j_l = (
            bmap.get("cf_J_hitomi_tx_L")
            or bmap.get("cm_J_hitomi_tx_L")
            or bmap.get("cf_j_arm00_L")
            or bmap.get("cm_j_arm00_L")
        )
        if j_l and cmds.objExists(j_l):
            lx = float(cmds.xform(j_l, q=True, ws=True, translation=True)[0]) - center_x
            if abs(lx) > 0.1:
                left_sign = 1.0 if lx > 0.0 else -1.0
    except Exception:
        pass
    return {
        "center_x": center_x,
        "left_sign": left_sign,
        "feather": 0.25,
        "mesh_xs": {},          # bs_node -> List[float] world X per vertex
        "alias_to_idx": {},     # bs_node -> {alias: int}
        "next_idx": {},         # bs_node -> int
        "split_cache": {},      # (bs_node, idx) -> (plug_L_or_None, plug_R_or_None)
    }


def _get_bs_mesh_world_xs(bs_node: str, ctx: dict) -> Optional[List[float]]:
    if bs_node in ctx["mesh_xs"]:
        return ctx["mesh_xs"][bs_node]
    import maya.api.OpenMaya as om2
    xs: Optional[List[float]] = None
    try:
        geoms = cmds.blendShape(bs_node, q=True, geometry=True) or []
        if geoms:
            sel = om2.MSelectionList()
            sel.add(geoms[0])
            dag = sel.getDagPath(0)
            fn = om2.MFnMesh(dag)
            pts = fn.getPoints(om2.MSpace.kWorld)
            xs = [float(p.x) for p in pts]
    except Exception:
        xs = None
    ctx["mesh_xs"][bs_node] = xs
    return xs


def _get_bs_alias_idx(bs_node: str, attr_name: str, ctx: dict) -> Optional[int]:
    amap = ctx["alias_to_idx"].get(bs_node)
    if amap is None:
        amap = {}
        try:
            pairs = cmds.aliasAttr(bs_node, q=True) or []
            for i in range(0, len(pairs) - 1, 2):
                al, wt = pairs[i], pairs[i + 1]
                if wt.startswith("weight[") and wt.endswith("]"):
                    amap[al] = int(wt[7:-1])
        except Exception:
            pass
        ctx["alias_to_idx"][bs_node] = amap
    if attr_name in amap:
        return amap[attr_name]
    if attr_name.startswith("weight[") and attr_name.endswith("]"):
        try:
            return int(attr_name[7:-1])
        except Exception:
            return None
    return None


def _alloc_bs_idx(bs_node: str, ctx: dict) -> int:
    if bs_node not in ctx["next_idx"]:
        idxs = cmds.getAttr(f"{bs_node}.weight", multiIndices=True) or []
        ctx["next_idx"][bs_node] = (max(idxs) + 1) if idxs else 0
    val = ctx["next_idx"][bs_node]
    ctx["next_idx"][bs_node] = val + 1
    return val


def _expand_vtx_components(raw_comps: List[str]) -> List[int]:
    out: List[int] = []
    for tok in raw_comps or []:
        lb = tok.find("[")
        rb = tok.find("]")
        if lb < 0 or rb < 0:
            continue
        inner = tok[lb + 1 : rb]
        if ":" in inner:
            a_s, b_s = inner.split(":", 1)
            out.extend(range(int(a_s), int(b_s) + 1))
        else:
            out.append(int(inner))
    return out


def _split_bs_plug_lr(plug: str, ctx: dict) -> Tuple[Optional[str], Optional[str]]:
    """Split a bilateral Maya blendShape plug into true L-only and R-only sparse targets with w_L + w_R == 1.0.

    - Single-sided meshes (e.g. cf_Ohitomi_L / cf_Ohitomi_R) or already-sided ARKit targets return
      `(orig_plug, None)` or `(None, orig_plug)` with zero redundant targets created.
    - Bilateral Koikatsu shapes create cached `_KK_L` and `_KK_R` sparse targets on `bs_node` so
      Left eyebrow/eye/mouth controls NEVER move the Right side (0.0000 cm cross-talk!).
    """
    if "." not in plug or not cmds.objExists(plug):
        return (plug, plug)
    bs_node, attr_name = plug.split(".", 1)
    src_idx = _get_bs_alias_idx(bs_node, attr_name, ctx)
    if src_idx is None:
        return (plug, plug)
    cache_key = (bs_node, src_idx)
    if cache_key in ctx["split_cache"]:
        return ctx["split_cache"][cache_key]

    world_xs = _get_bs_mesh_world_xs(bs_node, ctx)
    if not world_xs:
        ctx["split_cache"][cache_key] = (plug, plug)
        return (plug, plug)

    item_plug = f"{bs_node}.inputTarget[0].inputTargetGroup[{src_idx}].inputTargetItem[6000]"
    try:
        raw_comps = cmds.getAttr(f"{item_plug}.inputComponentsTarget") or []
        raw_pts = cmds.getAttr(f"{item_plug}.inputPointsTarget") or []
    except Exception:
        ctx["split_cache"][cache_key] = (plug, plug)
        return (plug, plug)

    v_ids = _expand_vtx_components(raw_comps)
    if not v_ids or len(v_ids) != len(raw_pts):
        # Empty delta target (e.g. neutral base) -> preserve symmetrically
        ctx["split_cache"][cache_key] = (plug, plug)
        return (plug, plug)

    cx = ctx["center_x"]
    lsign = ctx["left_sign"]
    feather = ctx["feather"]
    n_verts = len(world_xs)

    l_comps: List[str] = []
    l_pts: List[Tuple[float, float, float, float]] = []
    r_comps: List[str] = []
    r_pts: List[Tuple[float, float, float, float]] = []

    for vi, pt in zip(v_ids, raw_pts):
        if vi < 0 or vi >= n_verts:
            continue
        dx, dy, dz = float(pt[0]), float(pt[1]), float(pt[2])
        if abs(dx) + abs(dy) + abs(dz) <= 1e-7:
            continue
        sx = (world_xs[vi] - cx) * lsign
        if sx >= feather:
            w_l, w_r = 1.0, 0.0
        elif sx <= -feather:
            w_l, w_r = 0.0, 1.0
        else:
            t = (sx + feather) / (2.0 * feather)
            w_l = t * t * (3.0 - 2.0 * t)
            w_r = 1.0 - w_l

        if w_l > 1e-5:
            l_comps.append(f"vtx[{vi}]")
            l_pts.append((dx * w_l, dy * w_l, dz * w_l, 1.0))
        if w_r > 1e-5:
            r_comps.append(f"vtx[{vi}]")
            r_pts.append((dx * w_r, dy * w_r, dz * w_r, 1.0))

    if l_comps and not r_comps:
        res = (plug, None)
        ctx["split_cache"][cache_key] = res
        return res
    if r_comps and not l_comps:
        res = (None, plug)
        ctx["split_cache"][cache_key] = res
        return res
    if not l_comps and not r_comps:
        res = (None, None)
        ctx["split_cache"][cache_key] = res
        return res

    def _create_half_target(sfx: str, comps: List[str], pts: List[Tuple[float, float, float, float]]) -> str:
        nidx = _alloc_bs_idx(bs_node, ctx)
        cmds.setAttr(f"{bs_node}.weight[{nidx}]", 0.0)
        it_p = f"{bs_node}.inputTarget[0].inputTargetGroup[{nidx}].inputTargetItem[6000]"
        cmds.setAttr(f"{it_p}.inputComponentsTarget", len(comps), *comps, type="componentList")
        cmds.setAttr(f"{it_p}.inputPointsTarget", len(pts), *pts, type="pointArray")
        al = sanitize_maya_name(f"{attr_name}_{sfx}", f"bs_{nidx}_{sfx}")
        if cmds.attributeQuery(al, node=bs_node, exists=True):
            al = f"{al}_{nidx}"
        try:
            cmds.aliasAttr(al, f"{bs_node}.weight[{nidx}]")
            ctx["alias_to_idx"][bs_node][al] = nidx
            return f"{bs_node}.{al}"
        except Exception:
            return f"{bs_node}.weight[{nidx}]"

    p_l = _create_half_target("KK_L", l_comps, l_pts)
    p_r = _create_half_target("KK_R", r_comps, r_pts)
    res = (p_l, p_r)
    ctx["split_cache"][cache_key] = res
    return res


def _get_sided_bs_plugs(plugs: List[str], side: str, ctx: dict) -> List[str]:
    """Return L-only ('L'), R-only ('R'), or BOTH split halves ('B') for a list of blendShape plugs."""
    out: List[str] = []
    seen = set()
    for p in plugs:
        p_l, p_r = _split_bs_plug_lr(p, ctx)
        cands = (p_l,) if side == "L" else ((p_r,) if side == "R" else (p_l, p_r))
        for c in cands:
            if c and c not in seen:
                seen.add(c)
                out.append(c)
    return out


def _split_axis_pos_neg(
    ctrl: str,
    axis_attr: str,
    pos_span: float,
    neg_span: float,
    tag: str,
) -> Tuple[str, str]:
    """Split a draggable control axis into two clean clamped [0..1] plugs: (+axis, -axis)."""
    sr_pos = cmds.createNode("setRange", name=sanitize_maya_name(f"{tag}_posSR"))
    cmds.setAttr(f"{sr_pos}.minX", 0.0)
    cmds.setAttr(f"{sr_pos}.maxX", 1.0)
    cmds.setAttr(f"{sr_pos}.oldMinX", 0.0)
    cmds.setAttr(f"{sr_pos}.oldMaxX", max(0.05, pos_span))
    cmds.connectAttr(f"{ctrl}.{axis_attr}", f"{sr_pos}.valueX", force=True)

    sr_neg = cmds.createNode("setRange", name=sanitize_maya_name(f"{tag}_negSR"))
    cmds.setAttr(f"{sr_neg}.minX", 1.0)
    cmds.setAttr(f"{sr_neg}.maxX", 0.0)
    cmds.setAttr(f"{sr_neg}.oldMinX", -max(0.05, neg_span))
    cmds.setAttr(f"{sr_neg}.oldMaxX", 0.0)
    cmds.connectAttr(f"{ctrl}.{axis_attr}", f"{sr_neg}.valueX", force=True)
    return f"{sr_pos}.outValueX", f"{sr_neg}.outValueX"


def _measure_face_anchors(
    bone_name_to_node: Optional[Dict[str, str]],
    head_joint: Optional[str],
    geo_group: Optional[str],
    metrics: Dict[str, float],
) -> Dict[str, Tuple[float, float, float]]:
    """Measure exact eye/brow/mouth/cheek world positions from actual head bones & face meshes (works for ANY head!)."""
    bmap = bone_name_to_node or {}
    hs = metrics["h_scale"]
    hp = (0.0, metrics["head_y"], 0.0)
    if head_joint and cmds.objExists(head_joint):
        p = cmds.xform(head_joint, q=True, ws=True, translation=True)
        hp = (float(p[0]), float(p[1]), float(p[2]))

    def _find_bpos(*names: str) -> Optional[Tuple[float, float, float]]:
        for n in names:
            j = bmap.get(n)
            if j and cmds.objExists(j):
                p = cmds.xform(j, q=True, ws=True, translation=True)
                return (float(p[0]), float(p[1]), float(p[2]))
        return None

    def _mesh_bb_center(*substrings: str) -> Optional[Tuple[float, float, float, float]]:
        if not geo_group or not cmds.objExists(geo_group):
            return None
        for shp in cmds.listRelatives(geo_group, allDescendents=True, type="mesh", fullPath=True) or []:
            if cmds.getAttr(f"{shp}.intermediateObject"):
                continue
            par = cmds.listRelatives(shp, parent=True, fullPath=True)
            if not par:
                continue
            low = par[0].split("|")[-1].lower()
            if any(sub in low for sub in substrings):
                bb = cmds.exactWorldBoundingBox(shp)
                return (0.5 * (bb[0] + bb[3]), 0.5 * (bb[1] + bb[4]), 0.5 * (bb[2] + bb[5]), float(bb[5]))
        return None

    eye_l = _find_bpos("cf_J_hitomi_tx_L", "cm_J_hitomi_tx_L", "cf_J_Eye_rz_L", "cm_J_Eye_rz_L")
    eye_r = _find_bpos("cf_J_hitomi_tx_R", "cm_J_hitomi_tx_R", "cf_J_Eye_rz_R", "cm_J_Eye_rz_R")
    if not eye_l:
        mc = _mesh_bb_center("ohitomi_l", "eye_l")
        eye_l = (mc[0], mc[1], mc[2]) if mc else (hp[0] + 3.2 * hs, hp[1] + 9.2 * hs, hp[2] + 9.5 * hs)
    if not eye_r:
        mc = _mesh_bb_center("ohitomi_r", "eye_r")
        eye_r = (mc[0], mc[1], mc[2]) if mc else (hp[0] - 3.2 * hs, hp[1] + 9.2 * hs, hp[2] + 9.5 * hs)

    eye_sep = max(3.2, min(12.0, abs(eye_l[0] - eye_r[0])))
    f_scale = eye_sep / 6.2
    eye_mid_x = 0.5 * (eye_l[0] + eye_r[0])
    eye_y = 0.5 * (eye_l[1] + eye_r[1])

    # Measure front-most Z of face skin so on-face controls sit cleanly in front of eyelashes/nose/bangs
    face_max_z = max(eye_l[2], eye_r[2]) + 1.4 * f_scale
    fc = _mesh_bb_center("o_face", "cf_o_face", "cm_o_face", "o_head")
    if fc and fc[3] > face_max_z:
        face_max_z = fc[3]
    front_z = face_max_z + 2.2 * f_scale

    brow_c = _mesh_bb_center("mayuge", "eyebrow", "brow")
    brow_y = brow_c[1] if brow_c else (eye_y + 0.44 * eye_sep)
    if brow_y < eye_y + 0.25 * eye_sep:
        brow_y = eye_y + 0.44 * eye_sep

    mouth_p = _find_bpos("cf_J_Tang_01", "cm_J_Tang_01", "cf_J_MouthMove", "cm_J_MouthMove")
    if not mouth_p:
        tc = _mesh_bb_center("o_tooth", "tooth", "o_tang")
        mouth_p = (tc[0], tc[1], tc[2]) if tc else (eye_mid_x, eye_y - 0.86 * eye_sep, front_z)
    mouth_y = mouth_p[1] if (eye_y - 1.4 * eye_sep) < mouth_p[1] < (eye_y - 0.35 * eye_sep) else (eye_y - 0.86 * eye_sep)

    nose_p = _find_bpos("cf_J_Nose_tip", "cm_J_Nose_tip", "cf_J_NoseBase_trs", "cm_J_NoseBase_trs")
    nose_y = nose_p[1] if nose_p else (0.55 * eye_y + 0.45 * mouth_y)
    chin_p = _find_bpos("cf_J_Chin_rs", "cm_J_Chin_rs", "cf_J_ChinLow", "cm_J_ChinLow")
    chin_y = chin_p[1] if (chin_p and chin_p[1] < mouth_y - 0.5 * f_scale) else (mouth_y - 0.42 * eye_sep)

    return {
        "eye_l": (eye_l[0], eye_l[1], front_z),
        "eye_r": (eye_r[0], eye_r[1], front_z),
        "low_eye_l": (eye_l[0], eye_l[1] - 0.68 * f_scale, front_z),
        "low_eye_r": (eye_r[0], eye_r[1] - 0.68 * f_scale, front_z),
        "brow_l": (eye_l[0], brow_y + 0.35 * f_scale, front_z + 0.3 * f_scale),
        "brow_r": (eye_r[0], brow_y + 0.35 * f_scale, front_z + 0.3 * f_scale),
        "brow_mid": (eye_mid_x, brow_y + 0.45 * f_scale, front_z + 0.4 * f_scale),
        "nose": (eye_mid_x, nose_y, front_z + 0.65 * f_scale),
        "mouth": (eye_mid_x, mouth_y, front_z + 0.25 * f_scale),
        "corner_l": (eye_mid_x + 0.54 * eye_sep, mouth_y, front_z),
        "corner_r": (eye_mid_x - 0.54 * eye_sep, mouth_y, front_z),
        "chin": (eye_mid_x, chin_y, front_z + 0.1 * f_scale),
        "tongue": (eye_mid_x, mouth_y - 0.18 * eye_sep, front_z + 1.05 * f_scale),
        "cheek_l": (eye_mid_x + 0.88 * eye_sep, 0.48 * eye_y + 0.52 * mouth_y, front_z - 0.3 * f_scale),
        "cheek_r": (eye_mid_x - 0.88 * eye_sep, 0.48 * eye_y + 0.52 * mouth_y, front_z - 0.3 * f_scale),
        "f_scale": (f_scale, eye_sep, front_z),
    }


def _build_on_face_facial_controls(
    prefix: str,
    root_group: str,
    head_joint: Optional[str],
    face_ctrl: str,
    part_id_to_bs: Dict[str, Tuple[str, Dict[str, str]]],
    bone_name_to_node: Optional[Dict[str, str]],
    geo_group: Optional[str],
    metrics: Dict[str, float],
    spec_to_plugs: Dict[str, List[str]],
    target_drivers: Dict[str, List[str]],
    group_slider_out_plugs: Dict[str, List[str]],
    face_ctrl_layer: Optional[str],
    split_ctx: dict,
    fx_meshes: Optional[Dict[str, str]] = None,
) -> Tuple[str, Dict[str, str]]:
    """Build 15 Commercial Direct ON-FACE Pinyin facial controllers with TRUE L/R independence!

    Controls under `*_Lianbu_Kongzhiqi_GRP`:
      - `Meimao_L/R_CTRL` (L/R independent eyebrows) + `Meixin_CTRL` (center brow master)
      - `Yanpi_L/R_CTRL` (L/R independent upper eyelids) + `XiaYanpi_L/R_CTRL` (L/R independent lower eyelids)
      - `Bizi_CTRL` (nose tip bone + noseline visibility toggle)
      - `Lianjia_L/R_CTRL` (L/R cheek bone puff/lift + FX proxies)
      - `Zuiba_CTRL` (mouth master synced with teeth/canines/tongue) + `Zuijiao_L/R_CTRL` (L/R independent lip corners)
      - `Xiaba_CTRL` (chin/jaw open + chin bone) + `Shetou_CTRL` (direct tongue bone extension/curl/yaw)
    """
    on_face_grp = cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_Lianbu_Kongzhiqi_GRP"), parent=root_group)
    on_face_grp = f"{root_group}|{on_face_grp.split('|')[-1]}"

    anchors = _measure_face_anchors(bone_name_to_node, head_joint, geo_group, metrics)
    fs = anchors["f_scale"][0]
    bmap = bone_name_to_node or {}
    fx_meshes = fx_meshes or {}

    if head_joint and cmds.objExists(head_joint):
        hp = cmds.xform(head_joint, q=True, ws=True, translation=True)
        cmds.xform(on_face_grp, ws=True, translation=hp)
        pc = cmds.parentConstraint(head_joint, on_face_grp, name=sanitize_maya_name(f"{prefix}_lianbuHeadPC"), maintainOffset=True)[0]
        cmds.setAttr(f"{pc}.interpType", 2)

    def _find_fb(*names: str) -> Optional[str]:
        for n in names:
            j = bmap.get(n)
            if j and cmds.objExists(j):
                return j
        return None

    def _wire_spec(spec_id: str, src_plug: str, grp_key: str, side: str = "B") -> None:
        raw_dsts = spec_to_plugs.get(spec_id) or []
        if not raw_dsts:
            return
        dsts = _get_sided_bs_plugs(raw_dsts, side, split_ctx)
        if not dsts:
            return
        if side == "L":
            group_slider_out_plugs[f"{grp_key}_L"].append(src_plug)
        elif side == "R":
            group_slider_out_plugs[f"{grp_key}_R"].append(src_plug)
        else:
            group_slider_out_plugs[f"{grp_key}_L"].append(src_plug)
            group_slider_out_plugs[f"{grp_key}_R"].append(src_plug)
        for dp in dsts:
            target_drivers.setdefault(dp, []).append(src_plug)

    def _wrap_face_ctrl(crv: str, wpos: Tuple[float, float, float], color_idx: int) -> Tuple[str, str]:
        _set_color(crv, color_idx, line_width=1.9, on_top=True)
        short = crv.split("|")[-1]
        off = cmds.group(empty=True, name=f"{short}_OFF", parent=on_face_grp)
        off = f"{on_face_grp}|{off.split('|')[-1]}"
        cmds.xform(off, ws=True, translation=wpos)
        cmds.xform(off, ws=True, rotation=(0.0, 0.0, 0.0))
        c = cmds.ls(cmds.parent(crv, off)[0], long=True)[0]
        cmds.setAttr(f"{c}.translate", 0.0, 0.0, 0.0)
        cmds.setAttr(f"{c}.rotate", 0.0, 0.0, 0.0)
        return off, c

    def _add_bone_world_offset(jnt: str, ctrl: str, x_scale: float, y_scale: float, z_scale: float, tag: str) -> None:
        """Additively drive a facial bone's translate from a ctrl's tx/ty/tz in world-aligned cm (zero rest offset!)."""
        try:
            rest_t = cmds.getAttr(f"{jnt}.translate")[0]
            vx = _world_delta_to_parent_local((x_scale, 0.0, 0.0), jnt)
            vy = _world_delta_to_parent_local((0.0, y_scale, 0.0), jnt)
            vz = _world_delta_to_parent_local((0.0, 0.0, z_scale), jnt)
            pma = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_{tag}_pma"))
            cmds.setAttr(f"{pma}.input3D[0]", rest_t[0], rest_t[1], rest_t[2], type="double3")
            slot = 1
            for attr, vec, sc in (("translateX", vx, x_scale), ("translateY", vy, y_scale), ("translateZ", vz, z_scale)):
                if abs(sc) <= 1e-6:
                    continue
                md = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_{tag}_{attr}_md"))
                for ax, val in zip(("X", "Y", "Z"), vec):
                    cmds.connectAttr(f"{ctrl}.{attr}", f"{md}.input1{ax}", force=True)
                    cmds.setAttr(f"{md}.input2{ax}", val)
                cmds.connectAttr(f"{md}.output", f"{pma}.input3D[{slot}]", force=True)
                slot += 1
            cmds.connectAttr(f"{pma}.output3D", f"{jnt}.translate", force=True)
        except Exception:
            pass

    created: Dict[str, str] = {}

    # 1. Left & Right Independent Eyebrow Controllers (Meimao_L_CTRL / Meimao_R_CTRL)
    for side, col, sign_x, anchor_key, cur_spec in (
        ("L", 6, 1.0, "brow_l", "Brow_CurL"),
        ("R", 13, -1.0, "brow_r", "Brow_CurR"),
    ):
        pts = [
            (-1.25 * fs, -0.16 * fs, 0.0),
            (-0.42 * fs,  0.20 * fs, 0.0),
            ( 0.42 * fs,  0.20 * fs, 0.0),
            ( 1.25 * fs, -0.16 * fs, 0.0),
        ]
        crv = cmds.curve(degree=2, point=pts, name=sanitize_maya_name(f"{prefix}_Meimao_{side}_CTRL"))
        _, c = _wrap_face_ctrl(crv, anchors[anchor_key], col)
        span_y, span_x = 1.4 * fs, 1.1 * fs
        cmds.transformLimits(c, ty=(-span_y, span_y), ety=(True, True), tx=(-span_x, span_x), etx=(True, True))
        for a in ("tz", "rx", "ry", "rz", "sx", "sy", "sz", "v"):
            cmds.setAttr(f"{c}.{a}", lock=True, keyable=False, channelBox=False)

        up_p, dn_p = _split_axis_pos_neg(c, "translateY", span_y, span_y, f"{prefix}_mmY_{side}")
        pos_x, neg_x = _split_axis_pos_neg(c, "translateX", span_x, span_x, f"{prefix}_mmX_{side}")
        out_p, in_p = (pos_x, neg_x) if sign_x > 0 else (neg_x, pos_x)
        _wire_spec("Brow_Surp", up_p, "eyebrow", side=side)
        _wire_spec("Brow_Angry", dn_p, "eyebrow", side=side)
        _wire_spec("Brow_Sad", in_p, "eyebrow", side=side)
        _wire_spec(cur_spec, out_p, "eyebrow", side=side)

        for aname, sid in (
            ("ShengQi", "Brow_Angry"),
            ("WeiQu", "Brow_Sad"),
            ("JingYa", "Brow_Surp"),
            ("DeYi", "Brow_Smug"),
            ("YiHuo", cur_spec),
        ):
            cmds.addAttr(c, longName=aname, attributeType="double", min=0.0, max=1.0, defaultValue=0.0, keyable=True)
            _wire_spec(sid, f"{c}.{aname}", "eyebrow", side=side)
        created[f"Meimao_{side}"] = c

    # 2. Center Brow Master Controller (Meixin_CTRL — drives BOTH eyebrows together!)
    rmx = 0.58 * fs
    mx_pts = [(0.0, rmx, 0.0), (rmx, 0.0, 0.0), (0.0, -rmx, 0.0), (-rmx, 0.0, 0.0), (0.0, rmx, 0.0)]
    mx_crv = cmds.curve(degree=1, point=mx_pts, name=sanitize_maya_name(f"{prefix}_Meixin_CTRL"))
    _, c_mx = _wrap_face_ctrl(mx_crv, anchors["brow_mid"], 17)
    span_mxy, span_mxx = 1.4 * fs, 1.1 * fs
    cmds.transformLimits(c_mx, ty=(-span_mxy, span_mxy), ety=(True, True), tx=(-span_mxx, span_mxx), etx=(True, True))
    for a in ("tz", "rx", "ry", "rz", "sx", "sy", "sz", "v"):
        cmds.setAttr(f"{c_mx}.{a}", lock=True, keyable=False, channelBox=False)
    mx_up, mx_dn = _split_axis_pos_neg(c_mx, "translateY", span_mxy, span_mxy, f"{prefix}_mxY")
    mx_px, mx_nx = _split_axis_pos_neg(c_mx, "translateX", span_mxx, span_mxx, f"{prefix}_mxX")
    _wire_spec("Brow_Surp", mx_up, "eyebrow", side="B")
    _wire_spec("Brow_Angry", mx_dn, "eyebrow", side="B")
    _wire_spec("Brow_Smug", mx_px, "eyebrow", side="B")
    _wire_spec("Brow_Sad", mx_nx, "eyebrow", side="B")
    for aname, sid in (("ShengQi", "Brow_Angry"), ("WeiQu", "Brow_Sad"), ("JingYa", "Brow_Surp"), ("DeYi", "Brow_Smug")):
        cmds.addAttr(c_mx, longName=aname, attributeType="double", min=0.0, max=1.0, defaultValue=0.0, keyable=True)
        _wire_spec(sid, f"{c_mx}.{aname}", "eyebrow", side="B")
    created["Meixin"] = c_mx

    # 3. Left & Right Independent Upper Eyelid Controllers (Yanpi_L_CTRL / Yanpi_R_CTRL)
    for side, col, anchor_key, blink_spec in (
        ("L", 6, "eye_l", "Blink_L"),
        ("R", 13, "eye_r", "Blink_R"),
    ):
        pts = [
            (-1.18 * fs,  0.14 * fs, 0.0),
            (-0.52 * fs,  0.58 * fs, 0.0),
            ( 0.52 * fs,  0.58 * fs, 0.0),
            ( 1.18 * fs,  0.14 * fs, 0.0),
        ]
        crv = cmds.curve(degree=2, point=pts, name=sanitize_maya_name(f"{prefix}_Yanpi_{side}_CTRL"))
        ep = anchors[anchor_key]
        _, c = _wrap_face_ctrl(crv, (ep[0], ep[1] + 0.72 * fs, ep[2]), col)
        span_y = 1.4 * fs
        cmds.transformLimits(c, ty=(-span_y, span_y), ety=(True, True))
        for a in ("tx", "tz", "rx", "ry", "rz", "sx", "sy", "sz", "v"):
            cmds.setAttr(f"{c}.{a}", lock=True, keyable=False, channelBox=False)

        up_p, dn_p = _split_axis_pos_neg(c, "translateY", span_y, span_y, f"{prefix}_ypY_{side}")
        _wire_spec(blink_spec, dn_p, "eyes", side=side)
        _wire_spec("Eye_Happy", up_p, "eyes", side=side)

        for aname, sid in (
            ("BiYan", blink_spec),
            ("XiaoYan", "Eye_Smile"),
            ("KaiXin", "Eye_Happy"),
            ("ShengQi", "Eye_Angry"),
            ("ShangXin", "Eye_Sad"),
            ("JinBi", "Eye_Tight"),
        ):
            cmds.addAttr(c, longName=aname, attributeType="double", min=0.0, max=1.0, defaultValue=0.0, keyable=True)
            _wire_spec(sid, f"{c}.{aname}", "eyes", side=side)
        created[f"Yanpi_{side}"] = c

    # 4. Left & Right Independent Lower Eyelid Controllers (XiaYanpi_L_CTRL / XiaYanpi_R_CTRL)
    for side, col, sign_x, anchor_key in (
        ("L", 18, 1.0, "low_eye_l"),
        ("R", 20, -1.0, "low_eye_r"),
    ):
        pts = [
            (-1.05 * fs, -0.05 * fs, 0.0),
            (-0.45 * fs, -0.40 * fs, 0.0),
            ( 0.45 * fs, -0.40 * fs, 0.0),
            ( 1.05 * fs, -0.05 * fs, 0.0),
        ]
        crv = cmds.curve(degree=2, point=pts, name=sanitize_maya_name(f"{prefix}_XiaYanpi_{side}_CTRL"))
        _, c = _wrap_face_ctrl(crv, anchors[anchor_key], col)
        span_y, span_x = 1.15 * fs, 0.95 * fs
        cmds.transformLimits(c, ty=(-span_y, span_y), ety=(True, True), tx=(-span_x, span_x), etx=(True, True))
        for a in ("tz", "rx", "ry", "rz", "sx", "sy", "sz", "v"):
            cmds.setAttr(f"{c}.{a}", lock=True, keyable=False, channelBox=False)

        up_p, dn_p = _split_axis_pos_neg(c, "translateY", span_y, span_y, f"{prefix}_xypY_{side}")
        pos_x, neg_x = _split_axis_pos_neg(c, "translateX", span_x, span_x, f"{prefix}_xypX_{side}")
        _, in_p = (pos_x, neg_x) if sign_x > 0 else (neg_x, pos_x)
        _wire_spec("Eye_Smile", up_p, "eyes", side=side)
        _wire_spec("Eye_Happy", dn_p, "eyes", side=side)
        _wire_spec("Eye_Angry", in_p, "eyes", side=side)
        for aname, sid in (("XiaoYan", "Eye_Smile"), ("MiYan", "Eye_Angry"), ("ShangXin", "Eye_Sad"), ("JinBi", "Eye_Tight")):
            cmds.addAttr(c, longName=aname, attributeType="double", min=0.0, max=1.0, defaultValue=0.0, keyable=True)
            _wire_spec(sid, f"{c}.{aname}", "eyes", side=side)
        created[f"XiaYanpi_{side}"] = c

    # 5. Nose Controller (Bizi_CTRL — drives nose tip bone + noseline visibility toggle)
    rn = 0.48 * fs
    n_pts = [(-rn, -rn * 0.6, 0.0), (0.0, rn * 0.9, 0.0), (rn, -rn * 0.6, 0.0), (-rn, -rn * 0.6, 0.0)]
    n_crv = cmds.curve(degree=1, point=n_pts, name=sanitize_maya_name(f"{prefix}_Bizi_CTRL"))
    _, c_nose = _wrap_face_ctrl(n_crv, anchors["nose"], 17)
    span_n = 0.75 * fs
    cmds.transformLimits(
        c_nose,
        tx=(-span_n, span_n), etx=(True, True),
        ty=(-span_n, span_n), ety=(True, True),
        tz=(-span_n * 0.7, span_n * 0.7), etz=(True, True),
    )
    for a in ("rx", "ry", "rz", "sx", "sy", "sz", "v"):
        cmds.setAttr(f"{c_nose}.{a}", lock=True, keyable=False, channelBox=False)
    j_nose = _find_fb("cf_J_Nose_tip", "cm_J_Nose_tip", "cf_J_NoseBase_trs", "cm_J_NoseBase_trs")
    if j_nose:
        _add_bone_world_offset(j_nose, c_nose, 0.45, 0.45, 0.45, "biziBone")
    cmds.addAttr(c_nose, longName="BiXian_Xianshi", attributeType="bool", defaultValue=True, keyable=True)
    noseline_m = fx_meshes.get("noseline")
    if noseline_m and cmds.objExists(noseline_m):
        try:
            cmds.connectAttr(f"{c_nose}.BiXian_Xianshi", f"{noseline_m}.visibility", force=True)
        except Exception:
            pass
    created["Bizi"] = c_nose

    # 6. Main Mouth Controller (Zuiba_CTRL — bilateral master synced with teeth/canines/tongue!)
    r_mx, r_my = 1.48 * fs, 0.60 * fs
    m_pts = [
        (0.0, r_my, 0.0), (r_mx, 0.0, 0.0), (0.0, -r_my, 0.0), (-r_mx, 0.0, 0.0), (0.0, r_my, 0.0)
    ]
    m_crv = cmds.curve(degree=1, point=m_pts, name=sanitize_maya_name(f"{prefix}_Zuiba_CTRL"))
    _, c_mouth = _wrap_face_ctrl(m_crv, anchors["mouth"], 20)
    span_my_dn, span_my_up, span_mx = 1.6 * fs, 1.1 * fs, 1.4 * fs
    cmds.transformLimits(
        c_mouth,
        ty=(-span_my_dn, span_my_up), ety=(True, True),
        tx=(-span_mx, span_mx), etx=(True, True),
    )
    for a in ("tz", "rx", "ry", "rz", "sx", "sy", "sz", "v"):
        cmds.setAttr(f"{c_mouth}.{a}", lock=True, keyable=False, channelBox=False)

    m_up, m_dn = _split_axis_pos_neg(c_mouth, "translateY", span_my_up, span_my_dn, f"{prefix}_zbY")
    m_pos_x, m_neg_x = _split_axis_pos_neg(c_mouth, "translateX", span_mx, span_mx, f"{prefix}_zbX")
    _wire_spec("Lip_A", m_dn, "mouth", side="B")
    _wire_spec("Mouth_Kiss", m_up, "mouth", side="B")
    _wire_spec("Lip_I", m_pos_x, "mouth", side="B")
    _wire_spec("Lip_U", m_neg_x, "mouth", side="B")

    for aname, sid in (
        ("A", "Lip_A"), ("I", "Lip_I"), ("U", "Lip_U"), ("E", "Lip_E"), ("O", "Lip_O"),
        ("XiaoRong", "Mouth_Smile"), ("WenRou", "Mouth_Gentle"), ("MaoZui", "Mouth_Cat"),
        ("ShengQi", "Mouth_Angry"), ("ShangXin", "Mouth_Sad"), ("JingYa", "Mouth_Surp"),
        ("QinWen", "Mouth_Kiss"), ("TuShe", "Mouth_Tongue"),
    ):
        cmds.addAttr(c_mouth, longName=aname, attributeType="double", min=0.0, max=1.0, defaultValue=0.0, keyable=True)
        _wire_spec(sid, f"{c_mouth}.{aname}", "mouth", side="B")
    created["Zuiba"] = c_mouth

    # 7. Left & Right Independent Lip Corner Controllers (Zuijiao_L_CTRL / Zuijiao_R_CTRL)
    for side, col, sign_x, anchor_key in (
        ("L", 18, 1.0, "corner_l"),
        ("R", 18, -1.0, "corner_r"),
    ):
        rc = 0.48 * fs
        c_pts = [(0.0, rc, 0.0), (rc, 0.0, 0.0), (0.0, -rc, 0.0), (-rc, 0.0, 0.0), (0.0, rc, 0.0)]
        crv = cmds.curve(degree=1, point=c_pts, name=sanitize_maya_name(f"{prefix}_Zuijiao_{side}_CTRL"))
        _, c = _wrap_face_ctrl(crv, anchors[anchor_key], col)
        span_y, span_x = 1.15 * fs, 0.95 * fs
        cmds.transformLimits(c, ty=(-span_y, span_y), ety=(True, True), tx=(-span_x, span_x), etx=(True, True))
        for a in ("tz", "rx", "ry", "rz", "sx", "sy", "sz", "v"):
            cmds.setAttr(f"{c}.{a}", lock=True, keyable=False, channelBox=False)

        up_p, dn_p = _split_axis_pos_neg(c, "translateY", span_y, span_y, f"{prefix}_zjY_{side}")
        pos_x, neg_x = _split_axis_pos_neg(c, "translateX", span_x, span_x, f"{prefix}_zjX_{side}")
        out_p, in_p = (pos_x, neg_x) if sign_x > 0 else (neg_x, pos_x)
        _wire_spec("Mouth_Smile", up_p, "mouth", side=side)
        _wire_spec("Mouth_Sad", dn_p, "mouth", side=side)
        _wire_spec("Lip_E", out_p, "mouth", side=side)
        _wire_spec("Lip_O", in_p, "mouth", side=side)
        created[f"Zuijiao_{side}"] = c

    # 8. Chin / Jaw Open Controller (Xiaba_CTRL — opens jaw/mouth + shifts chin bone)
    ch_pts = [(-0.95 * fs, 0.15 * fs, 0.0), (-0.45 * fs, -0.35 * fs, 0.0), (0.45 * fs, -0.35 * fs, 0.0), (0.95 * fs, 0.15 * fs, 0.0)]
    ch_crv = cmds.curve(degree=2, point=ch_pts, name=sanitize_maya_name(f"{prefix}_Xiaba_CTRL"))
    _, c_chin = _wrap_face_ctrl(ch_crv, anchors["chin"], 17)
    span_cy, span_cx = 1.45 * fs, 0.85 * fs
    cmds.transformLimits(c_chin, ty=(-span_cy, span_cy * 0.45), ety=(True, True), tx=(-span_cx, span_cx), etx=(True, True))
    for a in ("tz", "rx", "ry", "rz", "sx", "sy", "sz", "v"):
        cmds.setAttr(f"{c_chin}.{a}", lock=True, keyable=False, channelBox=False)
    ch_up, ch_dn = _split_axis_pos_neg(c_chin, "translateY", span_cy * 0.45, span_cy, f"{prefix}_xbY")
    _wire_spec("Lip_A", ch_dn, "mouth", side="B")
    _wire_spec("Mouth_Angry", ch_up, "mouth", side="B")
    for aname, sid in (("ZhangZui", "Lip_A"), ("O_Xing", "Lip_O")):
        cmds.addAttr(c_chin, longName=aname, attributeType="double", min=0.0, max=1.0, defaultValue=0.0, keyable=True)
        _wire_spec(sid, f"{c_chin}.{aname}", "mouth", side="B")
    j_chin = _find_fb("cf_J_Chin_rs", "cm_J_Chin_rs", "cf_J_ChinLow", "cm_J_ChinLow")
    if j_chin:
        _add_bone_world_offset(j_chin, c_chin, 0.35, 0.30, 0.0, "xiabaBone")
    created["Xiaba"] = c_chin

    # 9. Direct Tongue Controller (Shetou_CTRL — extends & curls cf_J_Tang_01..04 + syncs with Zuiba.TuShe)
    st_crv = cmds.circle(name=sanitize_maya_name(f"{prefix}_Shetou_CTRL"), normal=(0, 0, 1), radius=0.42 * fs, ch=False)[0]
    _, c_tang = _wrap_face_ctrl(st_crv, anchors["tongue"], 9)
    span_t = 1.2 * fs
    cmds.transformLimits(
        c_tang,
        tx=(-span_t, span_t), etx=(True, True),
        ty=(-span_t, span_t), ety=(True, True),
        tz=(0.0, span_t * 1.3), etz=(True, True),
    )
    for a in ("rx", "ry", "rz", "sx", "sy", "sz", "v"):
        cmds.setAttr(f"{c_tang}.{a}", lock=True, keyable=False, channelBox=False)
    cmds.addAttr(c_tang, longName="ShenChu", attributeType="double", min=0.0, max=1.0, defaultValue=0.0, keyable=True)
    cmds.addAttr(c_tang, longName="WanQu_ShangXia", attributeType="double", min=-45.0, max=45.0, defaultValue=0.0, keyable=True)
    cmds.addAttr(c_tang, longName="BaiDong_ZuoYou", attributeType="double", min=-45.0, max=45.0, defaultValue=0.0, keyable=True)
    if face_ctrl and cmds.objExists(f"{face_ctrl}.TongueVisible"):
        try:
            cmds.addAttr(c_tang, longName="SheTou_Xianshi", proxy=f"{face_ctrl}.TongueVisible")
        except Exception:
            pass
    tz_pos, _ = _split_axis_pos_neg(c_tang, "translateZ", span_t * 1.3, 0.5, f"{prefix}_stZ")
    _wire_spec("Mouth_Tongue", f"{c_tang}.ShenChu", "mouth", side="B")
    _wire_spec("Mouth_Tongue", tz_pos, "mouth", side="B")

    # Combine Zuiba.TuShe + Shetou.ShenChu + Shetou.tz into cf_J_Tang_01 translation, and curl cf_J_Tang_02..04!
    tang_root = _find_fb("cf_J_Tang_01", "cm_J_Tang_01")
    if tang_root:
        try:
            pma_ext = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_tangExtSum"))
            cmds.connectAttr(f"{c_mouth}.TuShe", f"{pma_ext}.input1D[0]", force=True)
            cmds.connectAttr(f"{c_tang}.ShenChu", f"{pma_ext}.input1D[1]", force=True)
            cmds.connectAttr(tz_pos, f"{pma_ext}.input1D[2]", force=True)
            clp_ext = cmds.createNode("clamp", name=sanitize_maya_name(f"{prefix}_tangExtClp"))
            cmds.setAttr(f"{clp_ext}.minR", 0.0)
            cmds.setAttr(f"{clp_ext}.maxR", 1.2)
            cmds.connectAttr(f"{pma_ext}.output1D", f"{clp_ext}.inputR", force=True)

            d_loc = _world_delta_to_parent_local((0.0, -0.35 * fs, 1.25 * fs), tang_root)
            d_x = _world_delta_to_parent_local((0.45, 0.0, 0.0), tang_root)
            d_y = _world_delta_to_parent_local((0.0, 0.45, 0.0), tang_root)
            rest_t = cmds.getAttr(f"{tang_root}.translate")[0]

            pma_t = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_tangRoot_pma"))
            cmds.setAttr(f"{pma_t}.input3D[0]", rest_t[0], rest_t[1], rest_t[2], type="double3")

            for idx_s, (drv_p, vec, tag_s) in enumerate((
                (f"{clp_ext}.outputR", d_loc, "ext"),
                (f"{c_tang}.translateX", d_x, "tx"),
                (f"{c_tang}.translateY", d_y, "ty"),
            ), start=1):
                md_t = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_tang_{tag_s}_md"))
                for ax, val in zip(("X", "Y", "Z"), vec):
                    cmds.connectAttr(drv_p, f"{md_t}.input1{ax}", force=True)
                    cmds.setAttr(f"{md_t}.input2{ax}", val)
                cmds.connectAttr(f"{md_t}.output", f"{pma_t}.input3D[{idx_s}]", force=True)
            cmds.connectAttr(f"{pma_t}.output3D", f"{tang_root}.translate", force=True)
        except Exception:
            pass

    for seg_i in (2, 3, 4):
        jt = _find_fb(f"cf_J_Tang_0{seg_i}", f"cm_J_Tang_0{seg_i}")
        if not jt:
            continue
        try:
            rest_r = cmds.getAttr(f"{jt}.rotate")[0]
            pma_r = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_tangR{seg_i}_pma"))
            cmds.setAttr(f"{pma_r}.input3D[0]", rest_r[0], rest_r[1], rest_r[2], type="double3")
            md_r = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_tangR{seg_i}_md"))
            cmds.connectAttr(f"{c_tang}.WanQu_ShangXia", f"{md_r}.input1X", force=True)
            cmds.connectAttr(f"{c_tang}.BaiDong_ZuoYou", f"{md_r}.input1Y", force=True)
            cmds.setAttr(f"{md_r}.input2X", 0.55)
            cmds.setAttr(f"{md_r}.input2Y", 0.55)
            cmds.setAttr(f"{md_r}.input2Z", 0.0)
            cmds.connectAttr(f"{md_r}.output", f"{pma_r}.input3D[1]", force=True)
            cmds.connectAttr(f"{pma_r}.output3D", f"{jt}.rotate", force=True)
        except Exception:
            pass
    created["Shetou"] = c_tang

    # 10. Left & Right Cheek / Facial FX Controllers (Lianjia_L_CTRL / Lianjia_R_CTRL)
    for side, col, sign_x, anchor_key in (
        ("L", 20, 1.0, "cheek_l"),
        ("R", 20, -1.0, "cheek_r"),
    ):
        ck_crv = cmds.circle(name=sanitize_maya_name(f"{prefix}_Lianjia_{side}_CTRL"), normal=(0, 0, 1), radius=0.52 * fs, ch=False)[0]
        _, c_cheek = _wrap_face_ctrl(ck_crv, anchors[anchor_key], col)
        span_ck = 0.85 * fs
        cmds.transformLimits(
            c_cheek,
            tx=(-span_ck, span_ck), etx=(True, True),
            ty=(-span_ck, span_ck), ety=(True, True),
            tz=(-span_ck * 0.7, span_ck * 0.7), etz=(True, True),
        )
        for a in ("rx", "ry", "rz", "sx", "sy", "sz", "v"):
            cmds.setAttr(f"{c_cheek}.{a}", lock=True, keyable=False, channelBox=False)
        j_ck = _find_fb(f"cf_J_CheekLow_{side}", f"cm_J_CheekLow_{side}", f"cf_J_CheekUp_{side}", f"cm_J_CheekUp_{side}")
        if j_ck:
            _add_bone_world_offset(j_ck, c_cheek, 0.50, 0.50, 0.50, f"lianjiaBone_{side}")
        for py_attr, orig_attr in (
            ("LeiShui_S", "Tears_S"),
            ("LeiShui_M", "Tears_M"),
            ("LeiShui_L", "Tears_L"),
            ("SheTou_Xianshi", "TongueVisible"),
        ):
            if face_ctrl and cmds.objExists(f"{face_ctrl}.{orig_attr}"):
                try:
                    cmds.addAttr(c_cheek, longName=py_attr, proxy=f"{face_ctrl}.{orig_attr}")
                except Exception:
                    cmds.addAttr(c_cheek, longName=py_attr, attributeType="bool", defaultValue=False, keyable=True)
        created[f"Lianjia_{side}"] = c_cheek

    if face_ctrl_layer and cmds.objExists(face_ctrl_layer):
        try:
            cmds.editDisplayLayerMembers(face_ctrl_layer, list(created.values()), noRecurse=True)
        except Exception:
            pass

    print(f"[KK_Maya] On-Face Pinyin Facial Controllers built: {len(created)} controls (TRUE L/R split) under {on_face_grp}")
    return on_face_grp, created


def build_facial_controller(
    expressions_data: dict,
    part_id_to_bs: Dict[str, Tuple[str, Dict[str, str]]],
    root_group: str,
    prefix: str,
    head_joint: Optional[str] = None,
    fx_meshes: Optional[Dict[str, str]] = None,
    face_ctrl_layer: Optional[str] = None,
    bone_name_to_node: Optional[Dict[str, str]] = None,
    geo_group: Optional[str] = None,
    out_on_face: Optional[dict] = None,
) -> Tuple[Optional[str], Dict[str, str]]:
    """Build Commercial 3D Viewport Face GUI Board (`*_CTRL_Face`) + Direct On-Face Pinyin Controls (`*_Lianbu_Kongzhiqi_GRP`).

    Returns:
        (ctrl_face_full_path, slider_map) where slider_map = {slider_id: handle_full_path}
    """
    if not part_id_to_bs:
        return None, {}

    metrics = measure_character_metrics(bone_name_to_node, geo_group)
    hs = metrics["h_scale"]

    # Outer offset group (supports FollowHead space switch!)
    board_off = cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_FaceGUI_OFF"), parent=root_group)
    board_off = f"{root_group}|{board_off.split('|')[-1]}"
    head_y = metrics["head_y"] + 4.0 * hs
    if head_joint and cmds.objExists(head_joint):
        hp = cmds.xform(head_joint, q=True, ws=True, translation=True)
        head_y = float(hp[1]) + 4.0 * hs
    board_x = max(34.0 * hs, metrics["shd_half_w"] + 25.0 * hs)
    cmds.xform(board_off, ws=True, translation=(board_x, head_y, 0.0))

    # Main Face GUI Board frame controller
    board_w, board_h = 26.0, 22.0
    ctrl_name = sanitize_maya_name(f"{prefix}_CTRL_Face")
    ctrl = _make_rect_curve(ctrl_name, board_w, board_h, 14)
    ctrl = cmds.ls(cmds.parent(ctrl, board_off)[0], long=True)[0]
    cmds.setAttr(f"{ctrl}.translate", 0.0, 0.0, 0.0)
    cmds.setAttr(f"{ctrl}.rotate", 0.0, 0.0, 0.0)
    for attr in ("sx", "sy", "sz", "v"):
        cmds.setAttr(f"{ctrl}.{attr}", lock=True, keyable=False, channelBox=False)

    _add_template_label("FACE GUI", (0.0, board_h * 0.5 + 1.2, 0.0), 0.72, ctrl, f"{prefix}_faceTitle")

    # FollowHead space switch
    cmds.addAttr(ctrl, longName="FollowHead", attributeType="bool", defaultValue=True, keyable=True)
    if head_joint and cmds.objExists(head_joint):
        pc = cmds.parentConstraint(head_joint, root_group, board_off, maintainOffset=True)[0]
        cmds.setAttr(f"{pc}.interpType", 2)
        w_attrs = cmds.parentConstraint(pc, q=True, weightAliasList=True)
        rev_fh = cmds.createNode("reverse", name=sanitize_maya_name(f"{prefix}_faceFollowRev"))
        cmds.connectAttr(f"{ctrl}.FollowHead", f"{pc}.{w_attrs[0]}", force=True)
        cmds.connectAttr(f"{ctrl}.FollowHead", f"{rev_fh}.inputX", force=True)
        cmds.connectAttr(f"{rev_fh}.outputX", f"{pc}.{w_attrs[1]}", force=True)

    # FX mesh visibility toggles (Tears_S/M/L, TongueVisible)
    fx_meshes = fx_meshes or {}
    for attr_name, key in (("Tears_S", "namida_s"), ("Tears_M", "namida_m"), ("Tears_L", "namida_l"), ("TongueVisible", "tang")):
        cmds.addAttr(ctrl, longName=attr_name, attributeType="bool", defaultValue=False, keyable=True)
        mnode = fx_meshes.get(key)
        if mnode and cmds.objExists(mnode):
            cmds.connectAttr(f"{ctrl}.{attr_name}", f"{mnode}.visibility", force=True)

    # --- 1. Build Industry-Standard Smiley-Face + 2D Joystick Facial Board ---
    def _draw_smiley_face_art(parent_ctrl: str) -> None:
        # Face contour oval at (0, 5.5, 0)
        face_crv = cmds.circle(name=sanitize_maya_name(f"{prefix}_smileyFace"), normal=(0, 0, 1), radius=6.8, ch=False)[0]
        cmds.setAttr(f"{face_crv}.scale", 1.06, 1.0, 1.0, type="double3")
        cmds.setAttr(f"{face_crv}.translate", 0.0, 5.5, 0.0, type="double3")
        cmds.makeIdentity(face_crv, apply=True, t=True, r=True, s=True)
        for shp in cmds.listRelatives(face_crv, shapes=True, fullPath=True) or []:
            cmds.setAttr(f"{shp}.template", 1)
        cmds.parent(face_crv, parent_ctrl)
        # Smiling mouth arc
        m_crv = cmds.curve(degree=3, point=[(-2.8, 2.2, 0), (-1.4, 1.1, 0), (1.4, 1.1, 0), (2.8, 2.2, 0)], name=sanitize_maya_name(f"{prefix}_smileyMouth"))
        for shp in cmds.listRelatives(m_crv, shapes=True, fullPath=True) or []:
            cmds.setAttr(f"{shp}.template", 1)
        cmds.parent(m_crv, parent_ctrl)

    def _create_2d_joystick(jname: str, lbl: str, pos_xy: Tuple[float, float], size: float, parent_ctrl: str, col_idx: int):
        half = size * 0.5
        frm = _make_rect_curve(f"{jname}_FRM", size, size, 16)
        frm = cmds.ls(cmds.parent(frm, parent_ctrl)[0], long=True)[0]
        cmds.setAttr(f"{frm}.translate", pos_xy[0], pos_xy[1], 0.0)
        for shp in cmds.listRelatives(frm, shapes=True, fullPath=True) or []:
            cmds.setAttr(f"{shp}.template", 1)
        _add_template_label(lbl, (0.0, half + 0.55, 0.0), 0.28, frm, f"{jname}_lbl")

        h_rad = max(0.38, size * 0.14)
        hdl = cmds.circle(name=jname, normal=(0, 0, 1), radius=h_rad, ch=False)[0]
        _set_color(hdl, col_idx, line_width=2.0, on_top=True)
        hdl = cmds.ls(cmds.parent(hdl, frm)[0], long=True)[0]
        cmds.setAttr(f"{hdl}.translate", 0.0, 0.0, 0.0)
        cmds.transformLimits(hdl, tx=(-half, half), etx=(True, True), ty=(-half, half), ety=(True, True), tz=(0.0, 0.0), etz=(True, True))
        for a in ("tz", "rx", "ry", "rz", "sx", "sy", "sz", "v"):
            cmds.setAttr(f"{hdl}.{a}", lock=True, keyable=False, channelBox=False)

        # Normalize +X, -X, +Y, -Y into 0..1 plugs
        sr = cmds.createNode("setRange", name=sanitize_maya_name(f"{jname}_sr"))
        cmds.setAttr(f"{sr}.minX", 0.0); cmds.setAttr(f"{sr}.maxX", 1.0)
        cmds.setAttr(f"{sr}.oldMinX", 0.0); cmds.setAttr(f"{sr}.oldMaxX", half)
        cmds.connectAttr(f"{hdl}.translateX", f"{sr}.valueX", force=True)

        cmds.setAttr(f"{sr}.minY", 0.0); cmds.setAttr(f"{sr}.maxY", 1.0)
        cmds.setAttr(f"{sr}.oldMinY", 0.0); cmds.setAttr(f"{sr}.oldMaxY", half)
        cmds.connectAttr(f"{hdl}.translateY", f"{sr}.valueY", force=True)

        neg_md = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{jname}_negMD"))
        cmds.setAttr(f"{neg_md}.input2X", -1.0 / half)
        cmds.setAttr(f"{neg_md}.input2Y", -1.0 / half)
        cmds.connectAttr(f"{hdl}.translateX", f"{neg_md}.input1X", force=True)
        cmds.connectAttr(f"{hdl}.translateY", f"{neg_md}.input1Y", force=True)
        clp = cmds.createNode("clamp", name=sanitize_maya_name(f"{jname}_negClp"))
        cmds.setAttr(f"{clp}.minR", 0.0); cmds.setAttr(f"{clp}.maxR", 1.0)
        cmds.setAttr(f"{clp}.minG", 0.0); cmds.setAttr(f"{clp}.maxG", 1.0)
        cmds.connectAttr(f"{neg_md}.outputX", f"{clp}.inputR", force=True)
        cmds.connectAttr(f"{neg_md}.outputY", f"{clp}.inputG", force=True)
        return hdl, f"{sr}.outValueX", f"{clp}.outputR", f"{sr}.outValueY", f"{clp}.outputG"

    _draw_smiley_face_art(ctrl)

    rows_grouped: Dict[str, List[tuple]] = {"brow": [], "eye": [], "lip": [], "mouth": []}
    for spec in FACE_SLIDER_SPECS:
        rows_grouped[spec[2]].append(spec)

    target_drivers: Dict[str, List[str]] = {}
    slider_map: Dict[str, str] = {}
    spec_to_plugs: Dict[str, List[str]] = {}
    split_ctx = _init_bs_lr_split_context(bone_name_to_node)
    group_slider_out_plugs: Dict[str, List[str]] = {
        "eyebrow_L": [], "eyebrow_R": [],
        "eyes_L": [], "eyes_R": [],
        "mouth_L": [], "mouth_R": [],
    }
    sided_spec_map = {
        "Brow_CurL": "L", "Brow_CurR": "R",
        "Blink_L": "L", "Blink_R": "R",
    }

    # Build 2D Joysticks on & under the smiley face
    j_bl, bl_px, bl_nx, bl_py, bl_ny = _create_2d_joystick(sanitize_maya_name(f"{prefix}_JOY_Brow_L"), "BROW_L", (-3.2, 8.8), 2.2, ctrl, 6)
    j_br, br_px, br_nx, br_py, br_ny = _create_2d_joystick(sanitize_maya_name(f"{prefix}_JOY_Brow_R"), "BROW_R", (3.2, 8.8), 2.2, ctrl, 13)
    j_el, el_px, el_nx, el_py, el_ny = _create_2d_joystick(sanitize_maya_name(f"{prefix}_JOY_Eye_L"), "EYE_L", (-3.2, 5.8), 2.2, ctrl, 6)
    j_er, er_px, er_nx, er_py, er_ny = _create_2d_joystick(sanitize_maya_name(f"{prefix}_JOY_Eye_R"), "EYE_R", (3.2, 5.8), 2.2, ctrl, 13)
    j_mood, mood_px, mood_nx, mood_py, mood_ny = _create_2d_joystick(sanitize_maya_name(f"{prefix}_JOY_Mood"), "MOOD (H/A/S/U)", (-5.8, -4.8), 5.2, ctrl, 17)
    j_mouth, mth_px, mth_nx, mth_py, mth_ny = _create_2d_joystick(sanitize_maya_name(f"{prefix}_JOY_Mouth"), "MOUTH", (4.2, -4.8), 5.2, ctrl, 20)

    def _wire_joy_bs(tokens, row_g, side_m, plug):
        plugs = _find_matching_bs_plugs(tokens, part_id_to_bs, row_group=row_g)
        for dst in _get_sided_bs_plugs(plugs, side_m, split_ctx):
            target_drivers.setdefault(dst, []).append(plug)

    _wire_joy_bs(("k01", "smile", "egao", "happy"), "brow", "L", bl_py)
    _wire_joy_bs(("k02", "angry", "ikari"), "brow", "L", bl_ny)
    _wire_joy_bs(("k01", "smile", "egao", "happy"), "brow", "R", br_py)
    _wire_joy_bs(("k02", "angry", "ikari"), "brow", "R", br_ny)
    _wire_joy_bs(("close", "blink", "toji"), "eye", "L", el_ny)
    _wire_joy_bs(("smile", "egao", "happy"), "eye", "L", el_px)
    _wire_joy_bs(("close", "blink", "toji"), "eye", "R", er_ny)
    _wire_joy_bs(("smile", "egao", "happy"), "eye", "R", er_px)
    _wire_joy_bs(("smile", "egao", "happy"), "mouth", "B", mood_px)
    _wire_joy_bs(("angry", "ikari"), "mouth", "B", mood_nx)
    _wire_joy_bs(("sad", "komaru"), "mouth", "B", mood_ny)
    _wire_joy_bs(("k04", "a_", "open", "akuchi"), "mouth", "B", mth_py)
    _wire_joy_bs(("smile", "egao", "happy"), "mouth", "B", mth_px)
    _wire_joy_bs(("sad", "komaru", "angry"), "mouth", "B", mth_nx)

    slider_map["JOY_Mood"] = j_mood
    slider_map["JOY_Mouth"] = j_mouth
    slider_map["Blink_L"] = j_el
    slider_map["Blink_R"] = j_er

    # Compact Lip-Sync vowel row at Y = -9.5 so UI Picker Lip_A..O stays 100% compatible
    lip_specs = rows_grouped.get("lip", [])
    lip_cnt = len(lip_specs)
    lip_spacing = min(3.0, (board_w - 3.0) / max(1, lip_cnt))
    lip_start_x = -0.5 * (lip_cnt - 1) * lip_spacing
    for idx, (sid, lbl, _, col_idx, tokens, fallbacks) in enumerate(lip_specs):
        matched_plugs = _find_matching_bs_plugs(tokens, part_id_to_bs, row_group="lip", fallback_suffixes=fallbacks)
        if not matched_plugs:
            continue
        spec_to_plugs[sid] = matched_plugs
        sld_name = sanitize_maya_name(f"{prefix}_SLD_{sid}")
        handle, out_plug = _create_viewport_slider(sld_name, lbl, (lip_start_x + idx * lip_spacing, -9.6, 0.0), ctrl, col_idx)
        slider_map[sid] = handle
        group_slider_out_plugs["mouth_L"].append(out_plug)
        group_slider_out_plugs["mouth_R"].append(out_plug)
        for dst_plug in _get_sided_bs_plugs(matched_plugs, "B", split_ctx):
            target_drivers.setdefault(dst_plug, []).append(out_plug)

    # --- 1.5 Build 15 Direct ON-FACE Pinyin Expression Controllers (TRUE L/R independent!) ---
    on_face_grp, on_face_ctrls = _build_on_face_facial_controls(
        prefix=prefix,
        root_group=root_group,
        head_joint=head_joint,
        face_ctrl=ctrl,
        part_id_to_bs=part_id_to_bs,
        bone_name_to_node=bone_name_to_node,
        geo_group=geo_group,
        metrics=metrics,
        spec_to_plugs=spec_to_plugs,
        target_drivers=target_drivers,
        group_slider_out_plugs=group_slider_out_plugs,
        face_ctrl_layer=face_ctrl_layer,
        split_ctx=split_ctx,
        fx_meshes=fx_meshes,
    )
    if out_on_face is not None:
        out_on_face["group"] = on_face_grp
        out_on_face["ctrls"] = on_face_ctrls
        out_on_face["board_off"] = board_off

    # Compute independent L/R per-group slider override fades = 1 - clamp(sum(side sliders), 0, 1)
    # so moving Left brow/eyelid/lip-corner fades ONLY Left Pattern-0 default shape -> 0.0000 cm Right cross-talk!
    def_fade_plugs: Dict[str, str] = {}
    for gkey, plugs in group_slider_out_plugs.items():
        if not plugs:
            continue
        pma_ov = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_{gkey}SldOv_sum"))
        for i, sp in enumerate(plugs):
            cmds.connectAttr(sp, f"{pma_ov}.input1D[{i}]", force=True)
        clp_ov = cmds.createNode("clamp", name=sanitize_maya_name(f"{prefix}_{gkey}SldOv_clp"))
        cmds.setAttr(f"{clp_ov}.minR", 0.0)
        cmds.setAttr(f"{clp_ov}.maxR", 1.0)
        cmds.connectAttr(f"{pma_ov}.output1D", f"{clp_ov}.inputR", force=True)
        rev_ov = cmds.createNode("reverse", name=sanitize_maya_name(f"{prefix}_{gkey}SldOv_rev"))
        cmds.connectAttr(f"{clp_ov}.outputR", f"{rev_ov}.inputX", force=True)
        def_fade_plugs[gkey] = f"{rev_ov}.outputX"

    # --- 2. Wire Full Koikatsu Game Preset Patterns (Eyebrow / Eyes / Mouth) on CTRL_Face ---
    mesh_name_to_bs: Dict[str, Tuple[str, Dict[str, str]]] = {}
    for pid, val in part_id_to_bs.items():
        parts = pid.split("_", 2)
        if len(parts) == 3:
            mesh_name_to_bs[parts[2]] = val

    groups = [
        ("eyebrow", "EyebrowPattern", "EyebrowOpen", 1.0),
        ("eyes", "EyesPattern", "EyesOpen", 1.0),
        ("mouth", "MouthPattern", "MouthOpen", 0.0),
    ]

    for key, ptn_attr, open_attr, default_open in groups:
        gdata = (expressions_data or {}).get(key) or {}
        patterns = gdata.get("patterns") or []
        if not patterns:
            continue

        enum_labels = []
        seen = set()
        for p in patterns:
            p_idx = int(p.get("index", len(enum_labels)))
            raw_lbl = str(p.get("label", f"{key}_{p_idx:02d}"))
            short_lbl = raw_lbl.split(".")[-1]
            short_lbl = _sanitize_enum_label(f"{p_idx:02d}_{short_lbl}", p_idx)
            if short_lbl in seen:
                short_lbl = f"{short_lbl}_{p_idx}"
            seen.add(short_lbl)
            enum_labels.append(short_lbl)

        cmds.addAttr(ctrl, longName=ptn_attr, attributeType="enum", enumName=":".join(enum_labels), defaultValue=0, keyable=True)
        cmds.addAttr(ctrl, longName=open_attr, attributeType="double", min=0.0, max=1.0, defaultValue=default_open, keyable=True)

        rev_node = cmds.createNode("reverse", name=sanitize_maya_name(f"{prefix}_{key}_openRev"))
        cmds.connectAttr(f"{ctrl}.{open_attr}", f"{rev_node}.inputX", force=True)

        for p_idx, p in enumerate(patterns):
            targets = p.get("targets") or []
            if not targets:
                continue

            p_cond = cmds.createNode("condition", name=sanitize_maya_name(f"{prefix}_{key}_p{p_idx:02d}_cond"))
            cmds.setAttr(f"{p_cond}.operation", 0)
            cmds.setAttr(f"{p_cond}.secondTerm", p_idx)
            cmds.setAttr(f"{p_cond}.colorIfTrueR", 1.0)
            cmds.setAttr(f"{p_cond}.colorIfFalseR", 0.0)
            cmds.connectAttr(f"{ctrl}.{ptn_attr}", f"{p_cond}.firstTerm", force=True)

            md_open = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_{key}_p{p_idx:02d}_openMD"))
            cmds.connectAttr(f"{p_cond}.outColorR", f"{md_open}.input1X", force=True)
            cmds.connectAttr(f"{ctrl}.{open_attr}", f"{md_open}.input2X", force=True)

            md_close = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_{key}_p{p_idx:02d}_closeMD"))
            cmds.connectAttr(f"{p_cond}.outColorR", f"{md_close}.input1X", force=True)
            cmds.connectAttr(f"{rev_node}.outputX", f"{md_close}.input2X", force=True)

            # Fade out Pattern 0 default shapes independently per L/R side when ANY slider on that side is active!
            open_plug = f"{md_open}.outputX"
            close_plug = f"{md_close}.outputX"
            same_plug = f"{p_cond}.outColorR"
            fade_l = def_fade_plugs.get(f"{key}_L") if p_idx == 0 else None
            fade_r = def_fade_plugs.get(f"{key}_R") if p_idx == 0 else None
            sided_p0 = bool(p_idx == 0 and (fade_l or fade_r))

            if sided_p0:
                def _mk_side_fade(side_tag: str, f_plug: Optional[str]) -> Tuple[str, str, str]:
                    if not f_plug:
                        return open_plug, close_plug, same_plug
                    md_f = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_{key}DefFade_{side_tag}"))
                    cmds.connectAttr(open_plug, f"{md_f}.input1X", force=True)
                    cmds.connectAttr(close_plug, f"{md_f}.input1Y", force=True)
                    cmds.connectAttr(same_plug, f"{md_f}.input1Z", force=True)
                    cmds.connectAttr(f_plug, f"{md_f}.input2X", force=True)
                    cmds.connectAttr(f_plug, f"{md_f}.input2Y", force=True)
                    cmds.connectAttr(f_plug, f"{md_f}.input2Z", force=True)
                    return f"{md_f}.outputX", f"{md_f}.outputY", f"{md_f}.outputZ"

                op_l, cl_l, sm_l = _mk_side_fade("L", fade_l)
                op_r, cl_r, sm_r = _mk_side_fade("R", fade_r)

            # Enforce strict group prefix ownership so stray cross-group entries (e.g. eye_nose inside mouth) never corrupt!
            allowed_prefix = {"eyebrow": ("mayuge", "brow"), "eyes": ("eye_",), "mouth": ("kuti_",)}.get(key, ())

            for t in targets:
                pid = t.get("partId", "")
                mname = t.get("meshName", "")
                bs_entry = part_id_to_bs.get(pid) or mesh_name_to_bs.get(mname)
                if not bs_entry:
                    continue
                bs_node, name_map = bs_entry
                raw_cl = t.get("closeShape", "") or ""
                raw_op = t.get("openShape", "") or ""
                if allowed_prefix:
                    if raw_cl and not raw_cl.lower().startswith(allowed_prefix):
                        raw_cl = ""
                    if raw_op and not raw_op.lower().startswith(allowed_prefix):
                        raw_op = ""
                close_alias = name_map.get(raw_cl) if raw_cl else None
                open_alias = name_map.get(raw_op) if raw_op else None

                if sided_p0:
                    if close_alias and open_alias and close_alias == open_alias:
                        p_l, p_r = _split_bs_plug_lr(f"{bs_node}.{open_alias}", split_ctx)
                        if p_l:
                            target_drivers.setdefault(p_l, []).append(sm_l)
                        if p_r:
                            target_drivers.setdefault(p_r, []).append(sm_r)
                    else:
                        if close_alias:
                            p_l, p_r = _split_bs_plug_lr(f"{bs_node}.{close_alias}", split_ctx)
                            if p_l:
                                target_drivers.setdefault(p_l, []).append(cl_l)
                            if p_r:
                                target_drivers.setdefault(p_r, []).append(cl_r)
                        if open_alias:
                            p_l, p_r = _split_bs_plug_lr(f"{bs_node}.{open_alias}", split_ctx)
                            if p_l:
                                target_drivers.setdefault(p_l, []).append(op_l)
                            if p_r:
                                target_drivers.setdefault(p_r, []).append(op_r)
                else:
                    if close_alias and open_alias and close_alias == open_alias:
                        plug = f"{bs_node}.{open_alias}"
                        target_drivers.setdefault(plug, []).append(same_plug)
                    else:
                        if close_alias:
                            plug = f"{bs_node}.{close_alias}"
                            target_drivers.setdefault(plug, []).append(close_plug)
                        if open_alias:
                            plug = f"{bs_node}.{open_alias}"
                            target_drivers.setdefault(plug, []).append(open_plug)

    # Connect all drivers safely via plusMinusAverage + clamp [0, 1]
    for dst_plug, src_plugs in target_drivers.items():
        if not cmds.objExists(dst_plug):
            continue
        unique_srcs = list(dict.fromkeys(src_plugs))
        if len(unique_srcs) == 1:
            try:
                cmds.connectAttr(unique_srcs[0], dst_plug, force=True)
            except Exception:
                pass
        else:
            safe = sanitize_maya_name(dst_plug.replace(".", "_"))
            pma = cmds.createNode("plusMinusAverage", name=f"{safe}_sum")
            for idx, sp in enumerate(unique_srcs):
                cmds.connectAttr(sp, f"{pma}.input1D[{idx}]", force=True)
            clp = cmds.createNode("clamp", name=f"{safe}_clamp")
            cmds.setAttr(f"{clp}.minR", 0.0)
            cmds.setAttr(f"{clp}.maxR", 1.0)
            cmds.connectAttr(f"{pma}.output1D", f"{clp}.inputR", force=True)
            try:
                cmds.connectAttr(f"{clp}.outputR", dst_plug, force=True)
            except Exception:
                pass

    if face_ctrl_layer and cmds.objExists(face_ctrl_layer):
        try:
            cmds.editDisplayLayerMembers(face_ctrl_layer, [ctrl] + list(slider_map.values()), noRecurse=True)
        except Exception:
            pass

    print(f"[KK_Maya] Commercial 3D Face GUI Board built: {len(slider_map)} draggable sliders + full preset dropdowns.")
    return ctrl, slider_map


def _world_delta_to_parent_local(delta_w: Tuple[float, float, float], node: str) -> Tuple[float, float, float]:
    """Convert a world-space displacement vector (cm) into node's parent-space local vector."""
    import maya.api.OpenMaya as om2
    parents = cmds.listRelatives(node, parent=True, fullPath=True)
    if not parents:
        return delta_w
    try:
        m = om2.MMatrix(cmds.xform(parents[0], q=True, ws=True, matrix=True))
        inv = m.inverse()
        v = om2.MVector(delta_w[0], delta_w[1], delta_w[2]) * inv
        return (float(v.x), float(v.y), float(v.z))
    except Exception:
        return delta_w


def build_intimate_and_nipple_driver(
    bone_name_to_node: Dict[str, str],
    root_group: str,
    prefix: str,
    outfit_ctrl: Optional[str] = None,
    part_id_to_bs: Optional[Dict[str, Tuple[str, Dict[str, str]]]] = None,
) -> Optional[str]:
    """Build commercial Lower-Body Intimate Open/Close & Nipple Anti-Clip / Push Driver (`*_CTRL_Intimate`).

    Provides pure Maya DG controls (real-time & keyframeable offline):
    - `VaginaOpen (0..1)`: Smooth symmetric bell-curve spread on `cf_J_Vagina_L/R_001..005`, `F`, `B`
      + optional `o_body_a` `vagina_open` BlendShape.
    - `LabiaSpreadL (0..1)` / `LabiaSpreadR (0..1)`: Independent left/right labia spread.
    - `AnusOpen (0..1)`: Smooth dilation on `cf_s_ana` / `cf_j_ana`.
    - `NipplePush (-1..1)`: Manual nipple protrusion/retraction, cleanly blended with
      `CTRL_Outfit.AutoFlattenNipple` (which auto-retracts nipples when wearing Top/Bra!).
    """
    if not bone_name_to_node:
        return None

    def _find_j(*names: str) -> Optional[str]:
        for n in names:
            j = bone_name_to_node.get(n)
            if j and cmds.objExists(j):
                return j
        return None

    vag_l = [_find_j(f"cf_J_Vagina_L.00{i}", f"cf_J_Vagina_L_00{i}") for i in range(1, 6)]
    vag_r = [_find_j(f"cf_J_Vagina_R.00{i}", f"cf_J_Vagina_R_00{i}") for i in range(1, 6)]
    vag_f = _find_j("cf_J_Vagina_F")
    vag_b = _find_j("cf_J_Vagina_B")
    vag_root = _find_j("cf_J_Vagina_root")
    j_kokan = _find_j("cf_j_kokan", "cf_s_kokan", "cf_d_kokan")
    j_ana = _find_j("cf_s_ana", "cf_j_ana")
    j_hips = _find_j("cf_j_hips", "cm_j_hips")
    j_nip_l = _find_j("cf_d_bnip01_L", "cf_j_bnip02root_L", "cf_s_bnip02_L", "cf_j_bnip02_L")
    j_nip_r = _find_j("cf_d_bnip01_R", "cf_j_bnip02root_R", "cf_s_bnip02_R", "cf_j_bnip02_R")
    j_nip_tip_l = _find_j("cf_j_bnip02root_L", "cf_j_bnip02_L")
    j_nip_tip_r = _find_j("cf_j_bnip02root_R", "cf_j_bnip02_R")
    j_nip_sc_l = [j for j in (_find_j("cf_s_bnip02_L"), _find_j("cf_s_bnip025_L")) if j]
    j_nip_sc_r = [j for j in (_find_j("cf_s_bnip02_R"), _find_j("cf_s_bnip025_R")) if j]

    has_vag = any(vag_l) or any(vag_r) or bool(vag_f) or bool(vag_b) or bool(j_kokan)
    has_nip = bool(j_nip_l or j_nip_r)
    if not (has_vag or j_ana or has_nip):
        return None

    metrics = measure_character_metrics(bone_name_to_node)
    hs = metrics["h_scale"]

    # Create compact, clearly visible diamond/flower icon right in front of lower pelvis (height-adaptive, follows hips!)
    off_name = sanitize_maya_name(f"{prefix}_CTRL_Intimate_OFF")
    off = cmds.group(empty=True, name=off_name, parent=root_group)
    off = f"{root_group}|{off.split('|')[-1]}"
    pelvis_y = metrics["hips_y"] - 17.0 * hs
    cmds.xform(off, ws=True, translation=(0.0, pelvis_y, 17.5 * hs))
    if j_hips:
        pc = cmds.parentConstraint(j_hips, off, name=sanitize_maya_name(f"{prefix}_intimatePC"), maintainOffset=True)[0]
        cmds.setAttr(f"{pc}.interpType", 2)

    r_ic = 3.5 * hs
    pts = [
        (0, r_ic, 0), (r_ic * 0.85, 0, 0), (0, -r_ic, 0), (-r_ic * 0.85, 0, 0), (0, r_ic, 0),
    ]
    ctrl_name = sanitize_maya_name(f"{prefix}_CTRL_Intimate")
    ctrl = cmds.curve(degree=1, point=pts, name=ctrl_name)
    _set_color(ctrl, 20, line_width=2.0, on_top=True)  # Soft Pink
    ctrl = cmds.ls(cmds.parent(ctrl, off)[0], long=True)[0]
    cmds.setAttr(f"{ctrl}.translate", 0.0, 0.0, 0.0)
    cmds.setAttr(f"{ctrl}.rotate", 0.0, 0.0, 0.0)
    for attr in ("tx", "ty", "tz", "rx", "ry", "rz", "sx", "sy", "sz", "v"):
        cmds.setAttr(f"{ctrl}.{attr}", lock=True, keyable=False, channelBox=False)
    _add_template_label("INTIMATE", (0.0, -r_ic - 1.2, 0.0), 0.35, ctrl, f"{prefix}_intimateLbl")

    cmds.addAttr(ctrl, longName="VaginaOpen", attributeType="double", min=0.0, max=1.0, defaultValue=0.0, keyable=True)
    cmds.addAttr(ctrl, longName="Tongdao_Kaihe", attributeType="double", min=0.0, max=1.0, defaultValue=0.0, keyable=True)
    cmds.addAttr(ctrl, longName="LabiaSpreadL", attributeType="double", min=0.0, max=1.0, defaultValue=0.0, keyable=True)
    cmds.addAttr(ctrl, longName="LabiaSpreadR", attributeType="double", min=0.0, max=1.0, defaultValue=0.0, keyable=True)
    cmds.addAttr(ctrl, longName="AnusOpen", attributeType="double", min=0.0, max=1.0, defaultValue=0.0, keyable=True)
    cmds.addAttr(ctrl, longName="NipplePush", attributeType="double", min=-1.0, max=1.0, defaultValue=0.0, keyable=True)

    def _drive_bone_local_offset(jnt: str, drv_plug: str, world_delta: Tuple[float, float, float], tag: str) -> None:
        d_loc = _world_delta_to_parent_local(world_delta, jnt)
        rest_t = cmds.getAttr(f"{jnt}.translate")[0]
        md = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_{tag}_md"))
        for ax, val in zip(("X", "Y", "Z"), d_loc):
            cmds.connectAttr(drv_plug, f"{md}.input1{ax}", force=True)
            cmds.setAttr(f"{md}.input2{ax}", val)
        pma = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_{tag}_pma"))
        cmds.setAttr(f"{pma}.input3D[0]", rest_t[0], rest_t[1], rest_t[2], type="double3")
        cmds.connectAttr(f"{md}.output", f"{pma}.input3D[1]", force=True)
        cmds.connectAttr(f"{pma}.output3D", f"{jnt}.translate", force=True)

    # 0. Proximity Auto-Open (Zidong_Kaihe + Chufa_BanJing + Chufa_Xianshi + Tongdao_Anchor_LOC / Tongdao_Chufa_LOC)
    cmds.addAttr(ctrl, longName="Zidong_Kaihe", attributeType="bool", defaultValue=False, keyable=True)
    cmds.addAttr(ctrl, longName="Chufa_BanJing", attributeType="double", min=0.5, max=50.0, defaultValue=8.0 * hs, keyable=True)
    cmds.addAttr(ctrl, longName="Chufa_Xianshi", attributeType="bool", defaultValue=False, keyable=True)

    anchor_loc = cmds.spaceLocator(name=sanitize_maya_name(f"{prefix}_Tongdao_Anchor_LOC"))[0]
    anchor_target = vag_root or j_kokan or j_hips
    if anchor_target and cmds.objExists(anchor_target):
        apos = cmds.xform(anchor_target, q=True, ws=True, t=True)
        cmds.xform(anchor_loc, ws=True, t=apos)
        cmds.parent(anchor_loc, root_group)
        cmds.parentConstraint(anchor_target, anchor_loc, maintainOffset=True)
    else:
        cmds.xform(anchor_loc, ws=True, t=(0.0, pelvis_y, 0.0))
        cmds.parent(anchor_loc, root_group)
    cmds.setAttr(f"{anchor_loc}.visibility", 0)

    chufa_loc = cmds.spaceLocator(name=sanitize_maya_name(f"{prefix}_Tongdao_Chufa_LOC"))[0]
    _set_color(chufa_loc, 9, line_width=2.0, on_top=True)
    cmds.xform(chufa_loc, ws=True, t=(0.0, pelvis_y - 4.0 * hs, 18.0 * hs))
    cmds.parent(chufa_loc, root_group)
    cmds.connectAttr(f"{ctrl}.Chufa_Xianshi", f"{chufa_loc}.visibility", force=True)

    db = cmds.createNode("distanceBetween", name=sanitize_maya_name(f"{prefix}_chufaDist"))
    cmds.connectAttr(f"{anchor_loc}.worldPosition[0]", f"{db}.point1", force=True)
    cmds.connectAttr(f"{chufa_loc}.worldPosition[0]", f"{db}.point2", force=True)
    sr = cmds.createNode("setRange", name=sanitize_maya_name(f"{prefix}_chufaRange"))
    cmds.setAttr(f"{sr}.minX", 1.0)
    cmds.setAttr(f"{sr}.maxX", 0.0)
    cmds.setAttr(f"{sr}.oldMinX", 0.0)
    cmds.connectAttr(f"{ctrl}.Chufa_BanJing", f"{sr}.oldMaxX", force=True)
    cmds.connectAttr(f"{db}.distance", f"{sr}.valueX", force=True)
    md_auto = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_chufaAutoMD"))
    cmds.connectAttr(f"{sr}.outValueX", f"{md_auto}.input1X", force=True)
    cmds.connectAttr(f"{ctrl}.Zidong_Kaihe", f"{md_auto}.input2X", force=True)
    auto_open_plug = f"{md_auto}.outputX"

    # 1. Left & Right Labia smooth bell-curve spread (clamped sum of VaginaOpen + LabiaSpreadL/R + auto_open_plug)
    bell = [0.45, 0.85, 1.00, 0.85, 0.45]
    for side, j_list, spread_attr, sign_x in (
        ("L", vag_l, "LabiaSpreadL", 1.0),
        ("R", vag_r, "LabiaSpreadR", -1.0),
    ):
        if not any(j_list):
            continue
        pma_s = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_vagSum_{side}"))
        cmds.connectAttr(f"{ctrl}.VaginaOpen", f"{pma_s}.input1D[0]", force=True)
        cmds.connectAttr(f"{ctrl}.{spread_attr}", f"{pma_s}.input1D[1]", force=True)
        cmds.connectAttr(auto_open_plug, f"{pma_s}.input1D[2]", force=True)
        clp_s = cmds.createNode("clamp", name=sanitize_maya_name(f"{prefix}_vagClp_{side}"))
        cmds.setAttr(f"{clp_s}.minR", 0.0)
        cmds.setAttr(f"{clp_s}.maxR", 1.0)
        cmds.connectAttr(f"{pma_s}.output1D", f"{clp_s}.inputR", force=True)
        eff_plug = f"{clp_s}.outputR"

        for i, jnt in enumerate(j_list):
            if jnt:
                w = bell[i]
                _drive_bone_local_offset(jnt, eff_plug, (sign_x * 1.55 * w, 0.45 * w, 0.0), f"vag_{side}_{i+1}")

    pma_fb = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_vagFBSum"))
    cmds.connectAttr(f"{ctrl}.VaginaOpen", f"{pma_fb}.input1D[0]", force=True)
    cmds.connectAttr(auto_open_plug, f"{pma_fb}.input1D[1]", force=True)
    clp_fb = cmds.createNode("clamp", name=sanitize_maya_name(f"{prefix}_vagFBClp"))
    cmds.setAttr(f"{clp_fb}.minR", 0.0)
    cmds.setAttr(f"{clp_fb}.maxR", 1.0)
    cmds.connectAttr(f"{pma_fb}.output1D", f"{clp_fb}.inputR", force=True)
    vag_fb_eff = f"{clp_fb}.outputR"

    if vag_f:
        _drive_bone_local_offset(vag_f, vag_fb_eff, (0.0, 0.30, 0.70), "vag_F")
    if vag_b:
        _drive_bone_local_offset(vag_b, vag_fb_eff, (0.0, 0.30, -0.70), "vag_B")

    # 1.5 Internal Vaginal Canal Dilation (`Tongdao_Kaihe` + `VaginaOpen` + `auto_open_plug`) on `cf_j_kokan` & `cf_J_Vagina_root`
    pma_c = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_canalSum"))
    cmds.connectAttr(f"{ctrl}.VaginaOpen", f"{pma_c}.input1D[0]", force=True)
    cmds.connectAttr(f"{ctrl}.Tongdao_Kaihe", f"{pma_c}.input1D[1]", force=True)
    cmds.connectAttr(auto_open_plug, f"{pma_c}.input1D[2]", force=True)
    clp_c = cmds.createNode("clamp", name=sanitize_maya_name(f"{prefix}_canalClp"))
    cmds.setAttr(f"{clp_c}.minR", 0.0)
    cmds.setAttr(f"{clp_c}.maxR", 1.0)
    cmds.connectAttr(f"{pma_c}.output1D", f"{clp_c}.inputR", force=True)
    canal_eff = f"{clp_c}.outputR"

    def _drive_radial_dilation(jnt: str, drv_plug: str, dx_s: float, dz_s: float, tag: str) -> None:
        rest_s = cmds.getAttr(f"{jnt}.scale")[0]
        md_d = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_{tag}_md"))
        cmds.connectAttr(drv_plug, f"{md_d}.input1X", force=True)
        cmds.connectAttr(drv_plug, f"{md_d}.input1Z", force=True)
        cmds.setAttr(f"{md_d}.input2X", dx_s * rest_s[0])
        cmds.setAttr(f"{md_d}.input2Y", 0.0)
        cmds.setAttr(f"{md_d}.input2Z", dz_s * rest_s[2])
        pma_d = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_{tag}_pma"))
        cmds.setAttr(f"{pma_d}.input3D[0]", rest_s[0], rest_s[1], rest_s[2], type="double3")
        cmds.connectAttr(f"{md_d}.output", f"{pma_d}.input3D[1]", force=True)
        cmds.connectAttr(f"{pma_d}.output3D", f"{jnt}.scale", force=True)

    if j_kokan:
        _drive_radial_dilation(j_kokan, canal_eff, 0.65, 0.45, "kokanCanal")
    if vag_root and vag_root != j_kokan:
        _drive_radial_dilation(vag_root, canal_eff, 0.25, 0.20, "vagRootCanal")

    # Also drive o_body_a vagina.open / vagina_open / canal_open BlendShapes if present
    if part_id_to_bs:
        for _, (bs_node, name_map) in part_id_to_bs.items():
            for raw_n, alias in name_map.items():
                rl = raw_n.lower()
                if any(k in rl for k in ("vagina_open", "vagina.open", "vaginaopen", "canal_open", "kokan_open")):
                    plug = f"{bs_node}.{alias}"
                    if cmds.objExists(plug):
                        try:
                            cmds.connectAttr(canal_eff, plug, force=True)
                        except Exception:
                            pass

    # 2. Anus smooth dilation
    if j_ana:
        rest_s = cmds.getAttr(f"{j_ana}.scale")[0]
        md_a = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_anaScaleMD"))
        for ax, mult in (("X", 0.85), ("Y", 0.85), ("Z", 0.45)):
            cmds.connectAttr(f"{ctrl}.AnusOpen", f"{md_a}.input1{ax}", force=True)
            cmds.setAttr(f"{md_a}.input2{ax}", mult)
        pma_a = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_anaScalePMA"))
        cmds.setAttr(f"{pma_a}.input3D[0]", rest_s[0], rest_s[1], rest_s[2], type="double3")
        cmds.connectAttr(f"{md_a}.output", f"{pma_a}.input3D[1]", force=True)
        cmds.connectAttr(f"{pma_a}.output3D", f"{j_ana}.scale", force=True)

    # 3. Nipple Auto-Flatten (ONLY when Top == On(2) OR Bra == On(2) -> Half(1) & Off(0) restore full 3D nipples!)
    auto_flat_plug = None
    if outfit_ctrl and cmds.objExists(outfit_ctrl) and cmds.attributeQuery("AutoFlattenNipple", node=outfit_ctrl, exists=True):
        sum_u = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_nipDressSum"))
        k_in = 0
        for a in ("Top", "Bra"):
            if cmds.attributeQuery(a, node=outfit_ctrl, exists=True):
                c_eq2 = cmds.createNode("condition", name=sanitize_maya_name(f"{prefix}_nip{a}OnCond"))
                cmds.setAttr(f"{c_eq2}.operation", 0)  # Equal to 2 (On ONLY; Half=1 leaves nipples exposed!)
                cmds.setAttr(f"{c_eq2}.secondTerm", 2.0)
                cmds.setAttr(f"{c_eq2}.colorIfTrueR", 1.0)
                cmds.setAttr(f"{c_eq2}.colorIfFalseR", 0.0)
                cmds.connectAttr(f"{outfit_ctrl}.{a}", f"{c_eq2}.firstTerm", force=True)
                cmds.connectAttr(f"{c_eq2}.outColorR", f"{sum_u}.input1D[{k_in}]", force=True)
                k_in += 1
        cnd_u = cmds.createNode("condition", name=sanitize_maya_name(f"{prefix}_nipDressCond"))
        cmds.setAttr(f"{cnd_u}.operation", 2)  # Greater Than 0
        cmds.setAttr(f"{cnd_u}.secondTerm", 0.0)
        cmds.setAttr(f"{cnd_u}.colorIfTrueR", 1.0)
        cmds.setAttr(f"{cnd_u}.colorIfFalseR", 0.0)
        cmds.connectAttr(f"{sum_u}.output1D", f"{cnd_u}.firstTerm", force=True)

        md_af = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_nipAutoFlatMD"))
        cmds.connectAttr(f"{cnd_u}.outColorR", f"{md_af}.input1X", force=True)
        cmds.connectAttr(f"{outfit_ctrl}.AutoFlattenNipple", f"{md_af}.input2X", force=True)
        auto_flat_plug = f"{md_af}.outputX"

    # Combine auto_flat (-1.35cm base retract when dressed!) + manual NipplePush (±0.85cm)
    pma_nip = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_nipNetPush"))
    md_man = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_nipManMD"))
    cmds.connectAttr(f"{ctrl}.NipplePush", f"{md_man}.input1X", force=True)
    cmds.setAttr(f"{md_man}.input2X", 0.85)
    cmds.connectAttr(f"{md_man}.outputX", f"{pma_nip}.input1D[0]", force=True)
    if auto_flat_plug:
        md_af_neg = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_nipAutoRetractMD"))
        cmds.connectAttr(auto_flat_plug, f"{md_af_neg}.input1X", force=True)
        cmds.setAttr(f"{md_af_neg}.input2X", -1.35)
        cmds.connectAttr(f"{md_af_neg}.outputX", f"{pma_nip}.input1D[1]", force=True)

    for side, j_nip, j_tip, j_scs, sign_x in (
        ("L", j_nip_l, j_nip_tip_l, j_nip_sc_l, 1.0),
        ("R", j_nip_r, j_nip_tip_r, j_nip_sc_r, -1.0),
    ):
        if j_nip:
            # Retract/push along the breast-forward vector (slightly outward X + forward Z)
            _drive_bone_local_offset(j_nip, f"{pma_nip}.output1D", (sign_x * 0.36, 0.0, 0.93), f"nipPush_{side}")
        if j_tip and j_tip != j_nip and auto_flat_plug:
            # Extra local tip collapse (-0.45cm) so nipple tip sits cleanly flush inside bra/top!
            _drive_bone_local_offset(j_tip, auto_flat_plug, (-sign_x * 0.16, 0.0, -0.45), f"nipTipFlat_{side}")
        if auto_flat_plug:
            for sc_idx, j_sc in enumerate(j_scs):
                # Flatten skinned tip joints scaleZ from 1.0 -> 0.25 when AutoFlattenNipple is active
                rest_sc = cmds.getAttr(f"{j_sc}.scale")[0]
                md_fl = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_nipFlatSc_{side}_{sc_idx}"))
                cmds.connectAttr(auto_flat_plug, f"{md_fl}.input1Z", force=True)
                cmds.setAttr(f"{md_fl}.input2Z", -0.75 * rest_sc[2])
                pma_fl = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_nipFlatPMA_{side}_{sc_idx}"))
                cmds.setAttr(f"{pma_fl}.input3D[0]", rest_sc[0], rest_sc[1], rest_sc[2], type="double3")
                cmds.connectAttr(f"{md_fl}.output", f"{pma_fl}.input3D[1]", force=True)
                cmds.connectAttr(f"{pma_fl}.output3D", f"{j_sc}.scale", force=True)

    # 5. Multi-segment cm_J_dan* / cf_J_dan* Spline IK/FK support (only if linear parent-child chain >= 4)
    dan_joints = sorted(
        [j for bname, j in bone_name_to_node.items() if ("cm_j_dan" in bname.lower() or "cf_j_dan" in bname.lower()) and cmds.objExists(j)],
        key=lambda x: x.count("|"),
    )
    if len(dan_joints) >= 4:
        is_linear = all((cmds.listRelatives(dan_joints[i], parent=True, fullPath=True) or [None])[0] == dan_joints[i - 1] for i in range(1, len(dan_joints)))
        if is_linear:
            try:
                from .rig_prop import build_spline_ik_fk_chain
                build_spline_ik_fk_chain(dan_joints, prefix, "Dan", root_group, ctrl_scale=hs, parent_node=j_hips)
            except Exception:
                pass

    # 6. Proxy skinParams (NippleOpacity, PubicHairOpacity, SkinLineOpacity) onto CTRL_Intimate
    skin_param_nodes = [n for n in (cmds.ls(type="network") or []) if n.endswith("_skinParams")]
    for sp_attr, sp_def in (("NippleOpacity", 1.0), ("PubicHairOpacity", 1.0), ("SkinLineOpacity", 0.22)):
        if not cmds.attributeQuery(sp_attr, node=ctrl, exists=True):
            cmds.addAttr(ctrl, longName=sp_attr, attributeType="double", min=0.0, max=1.0, defaultValue=sp_def, keyable=True)
        for sp_node in skin_param_nodes:
            if cmds.attributeQuery(sp_attr, node=sp_node, exists=True):
                cmds.connectAttr(f"{ctrl}.{sp_attr}", f"{sp_node}.{sp_attr}", force=True)

    print(f"[KK_Maya] Commercial Intimate & Auto-Nipple-Flatten Controller built: {ctrl}")
    return ctrl


def _connect_vis_safe(src_plug: str, node: Optional[str]) -> bool:
    """Safely unlock and connect a visibility boolean plug onto a transform or shape node."""
    if not node or not cmds.objExists(node):
        return False
    try:
        cmds.setAttr(f"{node}.visibility", lock=False)
        cmds.connectAttr(src_plug, f"{node}.visibility", force=True)
        return True
    except Exception:
        return False


def _connect_shapes_vis_safe(src_plug: str, transform_nodes: List[str]) -> int:
    """Connect visibility ONLY to NURBS curve shapes so child controls remain unaffected!"""
    count = 0
    for tr in transform_nodes:
        if not tr or not cmds.objExists(tr):
            continue
        for shp in cmds.listRelatives(tr, shapes=True, type="nurbsCurve", fullPath=True) or []:
            if _connect_vis_safe(src_plug, shp):
                count += 1
    return count


def build_overhead_master_controller(
    prefix: str,
    root_group: str,
    geo_group: str,
    skel_group: str,
    bone_name_to_node: Optional[Dict[str, str]] = None,
    rig_main: Optional[str] = None,
    rig_type: str = "",
    outfit_ctrl: Optional[str] = None,
    face_ctrl: Optional[str] = None,
    face_board_off: Optional[str] = None,
    on_face_grp: Optional[str] = None,
    intimate_ctrl: Optional[str] = None,
    physics_ctrl: Optional[str] = None,
    geo_layers: Optional[List[str]] = None,
    jnt_layer: Optional[str] = None,
) -> str:
    """Build Commercial Overhead Master Display/Visibility Controller (`*_Touding_Zongkong`) in Pinyin!

    Floats cleanly upright above the character's head (following head position & Main orientation)
    and allows toggling EVERY controller group, facial panel, secondary FK category, physics switch,
    and model lock state individually right from the Channel Box!
    """
    metrics = measure_character_metrics(bone_name_to_node, geo_group)
    hs = metrics["h_scale"]
    bmap = bone_name_to_node or {}
    head_jnt = bmap.get("cf_j_head") or bmap.get("cm_j_head") or bmap.get("Head") or bmap.get("head")

    off_name = sanitize_maya_name(f"{prefix}_Touding_Zongkong_OFF")
    off = cmds.group(empty=True, name=off_name, parent=root_group)
    off = f"{root_group}|{off.split('|')[-1]}"

    # Place cleanly above the highest point of head/hair/hat (height-adaptive!)
    hover_y = metrics["head_top_y"] + 13.0 * hs
    hover_x, hover_z = 0.0, 0.0
    if head_jnt and cmds.objExists(head_jnt):
        hp = cmds.xform(head_jnt, q=True, ws=True, translation=True)
        hover_x, hover_z = float(hp[0]), float(hp[2])
    cmds.xform(off, ws=True, translation=(hover_x, hover_y, hover_z))

    # Keep overhead controller floating upright above head whenever character moves/crouches/turns!
    if head_jnt and cmds.objExists(head_jnt):
        try:
            cmds.pointConstraint(head_jnt, off, name=sanitize_maya_name(f"{prefix}_toudingPtC"), maintainOffset=True)
        except Exception:
            pass
    if rig_main and cmds.objExists(rig_main):
        try:
            oc = cmds.orientConstraint(rig_main, off, name=sanitize_maya_name(f"{prefix}_toudingOrC"), maintainOffset=True)[0]
            cmds.setAttr(f"{oc}.interpType", 2)
        except Exception:
            pass

    # Iconic golden crown-halo + 4-point star shape (alwaysDrawOnTop, sleek & unmistakable!)
    ctrl_name = sanitize_maya_name(f"{prefix}_Touding_Zongkong")
    r_outer = 9.5 * hs
    r_inner = 4.2 * hs
    outer_ring = cmds.circle(name=ctrl_name, normal=(0, 1, 0), radius=r_outer, ch=False)[0]
    star_pts = [
        (0.0, 0.0, r_outer), (r_inner * 0.45, 0.0, r_inner * 0.45),
        (r_outer, 0.0, 0.0), (r_inner * 0.45, 0.0, -r_inner * 0.45),
        (0.0, 0.0, -r_outer), (-r_inner * 0.45, 0.0, -r_inner * 0.45),
        (-r_outer, 0.0, 0.0), (-r_inner * 0.45, 0.0, r_inner * 0.45),
        (0.0, 0.0, r_outer),
    ]
    star_crv = cmds.curve(degree=1, point=star_pts, name=ctrl_name + "_star")
    star_shp = cmds.listRelatives(star_crv, shapes=True, fullPath=True)[0]
    cmds.parent(star_shp, outer_ring, shape=True, relative=True)
    cmds.delete(star_crv)

    _set_color(outer_ring, 17, line_width=2.4, on_top=True)  # Gold
    ctrl = cmds.ls(cmds.parent(outer_ring, off)[0], long=True)[0]
    cmds.setAttr(f"{ctrl}.translate", 0.0, 0.0, 0.0)
    cmds.setAttr(f"{ctrl}.rotate", 0.0, 0.0, 0.0)
    for a in ("tx", "ty", "tz", "rx", "ry", "rz", "sx", "sy", "sz", "v"):
        cmds.setAttr(f"{ctrl}.{a}", lock=True, keyable=False, channelBox=False)
    _add_template_label("TOUDING ZONGKONG", (0.0, 2.2 * hs, 0.0), 0.48 * hs, ctrl, f"{prefix}_toudingLbl")

    def _add_divider(attr_name: str, label: str) -> None:
        cmds.addAttr(ctrl, longName=attr_name, attributeType="enum", enumName=label, keyable=False)
        cmds.setAttr(f"{ctrl}.{attr_name}", channelBox=True, lock=True)

    # --- Section 1: Kongzhiqi_Kaiguan (Individual Controller & Panel Toggles) ---
    _add_divider("Kongzhiqi_Kaiguan", "===_Kongzhiqi_===")
    for aname in (
        "Shenti_Kongzhiqi",
        "Jianbang_Kongzhiqi",
        "Shixian_Kongzhiqi",
        "Lianbu_Kongzhiqi",
        "Biaoqing_Mianban",
        "Huanzhuang_Kongzhiqi",
        "Sichu_Kongzhiqi",
        "Wuli_Kongzhiqi",
    ):
        cmds.addAttr(ctrl, longName=aname, attributeType="bool", defaultValue=True, keyable=True)

    # 1a. Shenti_Kongzhiqi -> Body rig controls (keeps Main & Touding_Zongkong visible!)
    body_ctrl_grp_hits = cmds.ls(f"*|{sanitize_maya_name(f'{prefix}_BodyCtrls_GRP')}", type="transform", long=True) or []
    if body_ctrl_grp_hits:
        _connect_vis_safe(f"{ctrl}.Shenti_Kongzhiqi", body_ctrl_grp_hits[0])
    else:
        # Official AdvancedSkeleton groups (FKSystem, IKSystem, BendSystem — never hides Main or DeformationSystem!)
        for adv_sys in ("FKSystem", "IKSystem", "BendSystem"):
            if cmds.objExists(adv_sys):
                _connect_vis_safe(f"{ctrl}.Shenti_Kongzhiqi", adv_sys)

    # 1b. Jianbang_Kongzhiqi -> NURBS shapes of FKScapula_L/R ONLY (never hides child arms!)
    scap_nodes: List[str] = []
    for pat in (f"*|{sanitize_maya_name(f'{prefix}_FKScapula_L')}", f"*|{sanitize_maya_name(f'{prefix}_FKScapula_R')}", "FKScapula_L", "FKScapula_R"):
        for hit in cmds.ls(pat, type="transform", long=True) or []:
            if hit not in scap_nodes:
                scap_nodes.append(hit)
    _connect_shapes_vis_safe(f"{ctrl}.Jianbang_Kongzhiqi", scap_nodes)

    # 1c. Shixian_Kongzhiqi -> CTRL_EyeAim_OFF (ADV-Style) or AimEye_M/L/R shapes (Official ADV)
    eye_aim_off_hits = (
        cmds.ls(f"*|{sanitize_maya_name(f'{prefix}_CTRL_EyeAim')}_OFF", type="transform", long=True)
        or cmds.ls(f"*|{sanitize_maya_name(f'{prefix}_EyeAim')}_OFF", type="transform", long=True)
        or []
    )
    if eye_aim_off_hits:
        _connect_vis_safe(f"{ctrl}.Shixian_Kongzhiqi", eye_aim_off_hits[0])
    else:
        aim_nodes = [n for n in ("AimEye_M", "AimEye_L", "AimEye_R") if cmds.objExists(n)]
        if aim_nodes:
            _connect_shapes_vis_safe(f"{ctrl}.Shixian_Kongzhiqi", aim_nodes)
        elif cmds.objExists("AimSystem"):
            _connect_vis_safe(f"{ctrl}.Shixian_Kongzhiqi", "AimSystem")

    # 1d. Lianbu_Kongzhiqi -> On-face direct expression controllers group
    if on_face_grp and cmds.objExists(on_face_grp):
        _connect_vis_safe(f"{ctrl}.Lianbu_Kongzhiqi", on_face_grp)

    # 1e. Biaoqing_Mianban -> Side 3D Face GUI board
    board_target = face_board_off if (face_board_off and cmds.objExists(face_board_off)) else face_ctrl
    if board_target and cmds.objExists(board_target):
        _connect_vis_safe(f"{ctrl}.Biaoqing_Mianban", board_target)

    # 1f. Huanzhuang_Kongzhiqi -> CTRL_Outfit
    if outfit_ctrl and cmds.objExists(outfit_ctrl):
        _connect_vis_safe(f"{ctrl}.Huanzhuang_Kongzhiqi", outfit_ctrl)

    # 1g. Sichu_Kongzhiqi -> CTRL_Intimate_OFF (or CTRL_Intimate)
    if intimate_ctrl and cmds.objExists(intimate_ctrl):
        int_pars = cmds.listRelatives(intimate_ctrl, parent=True, fullPath=True) or []
        int_target = int_pars[0] if (int_pars and "CTRL_Intimate_OFF" in int_pars[0]) else intimate_ctrl
        _connect_vis_safe(f"{ctrl}.Sichu_Kongzhiqi", int_target)

    # 1h. Wuli_Kongzhiqi -> CTRL_Physics diamond icon
    if physics_ctrl and cmds.objExists(physics_ctrl):
        _connect_vis_safe(f"{ctrl}.Wuli_Kongzhiqi", physics_ctrl)

    # --- Section 2: Ciji_FK_Kaiguan (Secondary FK & Physics Proxy Switches) ---
    _add_divider("Ciji_FK_Kaiguan", "===_Ciji_FK_===")
    for py_name, src_attr, def_val in (
        ("Toufa_FK", "ShowHairFK", True),
        ("Yifu_FK", "ShowClothesFK", True),
        ("Shipin_FK", "ShowAccessoryFK", True),
        ("Xiongbu_FK", "ShowBustFK", True),
        ("Wuli_Moni", "PhysicsEnable", False),
    ):
        if physics_ctrl and cmds.objExists(f"{physics_ctrl}.{src_attr}"):
            try:
                cmds.addAttr(ctrl, longName=py_name, proxy=f"{physics_ctrl}.{src_attr}")
                continue
            except Exception:
                pass
        cmds.addAttr(ctrl, longName=py_name, attributeType="bool", defaultValue=def_val, keyable=True)

    # --- Section 3: Moxing_Yu_Guge (Model Display, Reference Lock & Skeleton) ---
    _add_divider("Moxing_Yu_Guge", "===_Moxing_Guge_===")
    cmds.addAttr(ctrl, longName="Moxing_Xianshi", attributeType="bool", defaultValue=True, keyable=True)
    if geo_group and cmds.objExists(geo_group):
        _connect_vis_safe(f"{ctrl}.Moxing_Xianshi", geo_group)

    cmds.addAttr(ctrl, longName="Moxing_Suoding", attributeType="enum", enumName="Zhengchang:Moban:Cankao", defaultValue=2, keyable=True)
    for lyr in geo_layers or []:
        if lyr and cmds.objExists(lyr):
            try:
                cmds.connectAttr(f"{ctrl}.Moxing_Suoding", f"{lyr}.displayType", force=True)
            except Exception:
                pass

    # Guge_Xianshi: proxy to Main.ShowSkeleton if present, else direct to Skeleton_GRP & JNT layer
    if rig_main and cmds.objExists(f"{rig_main}.ShowSkeleton"):
        try:
            cmds.addAttr(ctrl, longName="Guge_Xianshi", proxy=f"{rig_main}.ShowSkeleton")
        except Exception:
            cmds.addAttr(ctrl, longName="Guge_Xianshi", attributeType="bool", defaultValue=False, keyable=True)
            _connect_vis_safe(f"{ctrl}.Guge_Xianshi", skel_group)
    else:
        cmds.addAttr(ctrl, longName="Guge_Xianshi", attributeType="bool", defaultValue=False, keyable=True)
        _connect_vis_safe(f"{ctrl}.Guge_Xianshi", skel_group)
    if jnt_layer and cmds.objExists(jnt_layer):
        try:
            src_sk = f"{rig_main}.ShowSkeleton" if (rig_main and cmds.objExists(f"{rig_main}.ShowSkeleton")) else f"{ctrl}.Guge_Xianshi"
            cmds.connectAttr(src_sk, f"{jnt_layer}.visibility", force=True)
        except Exception:
            pass

    # Kongzhiqi_ZhiDing: global alwaysDrawOnTop (X-Ray) toggle for all controller curves under root_group
    cmds.addAttr(ctrl, longName="Kongzhiqi_ZhiDing", attributeType="bool", defaultValue=True, keyable=True)
    for shp in cmds.listRelatives(root_group, allDescendents=True, type="nurbsCurve", fullPath=True) or []:
        try:
            if cmds.getAttr(f"{shp}.template"):
                continue
            cmds.connectAttr(f"{ctrl}.Kongzhiqi_ZhiDing", f"{shp}.alwaysDrawOnTop", force=True)
        except Exception:
            pass

    print(f"[KK_Maya] Overhead Pinyin Master Controller built: {ctrl} (Y={hover_y:.1f}cm)")
    return ctrl


def build_accessory_grabbable_controllers(
    outfit_slot_groups: Dict[int, dict],
    bone_id_to_node: Dict[int, str],
    bone_name_to_node: Dict[str, str],
    root_group: str,
    prefix: str,
    outfit_ctrl: Optional[str] = None,
) -> List[str]:
    """Build grabbable accessory/headpiece controllers with FollowAttach/World/Hand_L/Hand_R Space switch."""
    acc_grp = cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_AccessoryCtrls_GRP"), parent=root_group)
    acc_grp = f"{root_group}|{acc_grp.split('|')[-1]}"
    hand_l = bone_name_to_node.get("cf_j_hand_L") or bone_name_to_node.get("cm_j_hand_L")
    hand_r = bone_name_to_node.get("cf_j_hand_R") or bone_name_to_node.get("cm_j_hand_R")
    head_j = bone_name_to_node.get("cf_j_head") or bone_name_to_node.get("cm_j_head")
    core_bones = set(bone_name_to_node.values())

    created: List[str] = []
    for slot_idx, slot_entry in sorted(outfit_slot_groups.items()):
        for acc_info in slot_entry.get("accessories_info", []):
            part_meshes = [m for m in acc_info.get("part_meshes", []) if m and cmds.objExists(m)]
            if not part_meshes:
                continue
            bbs = [cmds.exactWorldBoundingBox(m) for m in part_meshes]
            xmin = min(b[0] for b in bbs); ymin = min(b[1] for b in bbs); zmin = min(b[2] for b in bbs)
            xmax = max(b[3] for b in bbs); ymax = max(b[4] for b in bbs); zmax = max(b[5] for b in bbs)
            cx, cy, cz = (xmin + xmax) * 0.5, (ymin + ymax) * 0.5, (zmin + zmax) * 0.5
            diag = math.sqrt((xmax - xmin) ** 2 + (ymax - ymin) ** 2 + (zmax - zmin) ** 2)
            rad = max(2.2, min(6.5, diag * 0.32))

            # Find topmost ca_slot* joint if skinned, else accessory group
            target = acc_info.get("grp")
            attach_parent = head_j or root_group
            for bid in acc_info.get("bone_ids", []):
                jn = bone_id_to_node.get(int(bid))
                if not jn or not cmds.objExists(jn):
                    continue
                cur = jn
                while cur and cmds.objExists(cur):
                    short = cur.split("|")[-1]
                    if "ca_slot" in short.lower() and cur not in core_bones:
                        target = cur
                        pars = cmds.listRelatives(cur, parent=True, fullPath=True) or []
                        if pars:
                            attach_parent = pars[0]
                        break
                    pars = cmds.listRelatives(cur, parent=True, fullPath=True) or []
                    cur = pars[0] if pars else None
                if target != acc_info.get("grp"):
                    break

            if not target or not cmds.objExists(target):
                continue

            clean_n = sanitize_maya_name(acc_info.get("name", f"acc_{acc_info.get('acc_index', 0)}"))
            cname = sanitize_maya_name(f"{prefix}_Acc_s{slot_idx}_{int(acc_info.get('acc_index', 0)):02d}_{clean_n}_CTRL")
            off = cmds.group(empty=True, name=f"{cname}_OFF", parent=acc_grp)
            cmds.xform(off, ws=True, t=(cx, cy, cz))
            ctrl = cmds.circle(name=cname, normal=(0, 1, 0), radius=rad, ch=False)[0]
            _set_color(ctrl, 22, line_width=2.0, on_top=True)
            ctrl = cmds.ls(cmds.parent(ctrl, off)[0], long=True)[0]
            cmds.setAttr(f"{ctrl}.translate", 0.0, 0.0, 0.0)
            cmds.setAttr(f"{ctrl}.rotate", 0.0, 0.0, 0.0)

            cmds.addAttr(ctrl, longName="Space", attributeType="enum", enumName="FollowAttach:World:Hand_L:Hand_R", defaultValue=0, keyable=True)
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

            # Break any existing incoming constraint on target before driving
            for old_c in cmds.listConnections(target, s=True, d=False, type="constraint") or []:
                try:
                    cmds.delete(old_c)
                except Exception:
                    pass
            cmds.parentConstraint(ctrl, target, maintainOffset=True)
            cmds.scaleConstraint(ctrl, target, maintainOffset=True)

            if outfit_ctrl and cmds.objExists(outfit_ctrl) and cmds.attributeQuery("Accessories", node=outfit_ctrl, exists=True):
                try:
                    cmds.connectAttr(f"{outfit_ctrl}.Accessories", f"{off}.visibility", force=True)
                except Exception:
                    pass
            created.append(ctrl)

    return created
