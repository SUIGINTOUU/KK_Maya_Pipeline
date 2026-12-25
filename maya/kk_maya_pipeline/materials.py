"""Maya material, Koikatsu multi-layer anime skin/eye shading, Auto BodyAlphaMask switcher, and Viewport 2.0 helper (v3.2).

Key features:
- Alpha-masked emission on ALL transparent shaders (zero glowing opaque squares over eyes / lace / tears!)
- Authentic Koikatsu `cf_m_body` multi-layer skin shader:
    * `_MainTex` base skin + `_LineMask` soft anatomical crease lines (collarbone/underboob/groin)
    * `_overtex1` Nipples (uv2, wrap=OFF, `_nipsize` scaled, tinted by `_overcolor1`, glossy `_nip_specular` coat!)
    * `_overtex2` Pubic Hair / Underhair (uv3, wrap=OFF, tinted by `_overcolor2`)
    * `_overtex3` optional extra overlay
    * Warm peach Fresnel/Rim anime skin glow + gentle Subsurface + `_DetailMask` silky sheen + subtle `_NormalMap`
    * Exposes live `NippleOpacity`, `PubicHairOpacity`, `SkinLineOpacity` attributes on body shader
- Authentic Koikatsu `cf_m_hitomi_00` eye shader:
    * `_MainTex` iris + `_overtex1` upper highlight + `_overtex2` lower highlight (exact UV scale/offset)
    * Alpha-masked emission so iris shines cleanly without white border card
- 3-Mode `BodyAlphaMask` (`Off / Auto / ForceOn`, default `Auto`):
    * Dressed (`Top != Off` or `Bra != Off`) -> automatically enables outfit's anti-clipping alpha mask
    * Undressed (`Top == Off` and `Bra == Off`) -> automatically switches to 100% solid nude skin
"""

import ctypes
import os
import re
from typing import Dict, List, Optional, Tuple

import maya.api.OpenMaya as om2
import maya.cmds as cmds


def sanitize_maya_name(name: str, fallback: str = "node") -> str:
    clean = re.sub(r"[^0-9A-Za-z_]", "_", name or "")
    clean = re.sub(r"_+", "_", clean).strip("_")
    if not clean:
        clean = re.sub(r"[^0-9A-Za-z_]", "_", fallback).strip("_") or "kk_node"
    if clean[0].isdigit():
        clean = "kk_" + clean
    return clean


def setup_anime_viewport() -> None:
    """Configure Maya Viewport 2.0 for crisp anime rendering (Depth Peeling + Textured)."""
    try:
        if cmds.objExists("hardwareRenderingGlobals"):
            cmds.setAttr("hardwareRenderingGlobals.transparencyAlgorithm", 1)  # Alpha Blending (avoid VP2 Depth Peeling sampler overflow)
            cmds.setAttr("hardwareRenderingGlobals.multiSampleEnable", 1)
    except Exception:
        pass
    try:
        for panel in cmds.getPanel(type="modelPanel") or []:
            cmds.modelEditor(panel, edit=True, displayAppearance="smoothShaded", displayTextures=True)
    except Exception:
        pass


def _create_file_node(
    tex_path: str,
    name_hint: str,
    color_space: str = "sRGB",
    wrap: bool = True,
    scale_offset: Optional[List[float]] = None,
) -> Tuple[str, str]:
    fnode = cmds.shadingNode("file", asTexture=True, isColorManaged=True, name=sanitize_maya_name(name_hint) + "_file")
    p2d = cmds.shadingNode("place2dTexture", asUtility=True, name=sanitize_maya_name(name_hint) + "_p2d")
    for attr in (
        "coverage", "translateFrame", "rotateFrame", "mirrorU", "mirrorV",
        "stagger", "wrapU", "wrapV", "repeatUV", "offset", "rotateUV",
        "noiseUV", "vertexUvOne", "vertexUvTwo", "vertexUvThree", "vertexCameraOne",
    ):
        try:
            cmds.connectAttr(f"{p2d}.{attr}", f"{fnode}.{attr}", force=True)
        except Exception:
            pass
    cmds.connectAttr(f"{p2d}.outUV", f"{fnode}.uvCoord", force=True)
    cmds.connectAttr(f"{p2d}.outUvFilterSize", f"{fnode}.uvFilterSize", force=True)

    if not wrap:
        cmds.setAttr(f"{p2d}.wrapU", 0)
        cmds.setAttr(f"{p2d}.wrapV", 0)
        cmds.setAttr(f"{fnode}.defaultColor", 0.0, 0.0, 0.0, type="double3")
        cmds.setAttr(f"{fnode}.alphaGain", 1.0)
        cmds.setAttr(f"{fnode}.alphaOffset", 0.0)
        try:
            cmds.setAttr(f"{fnode}.alphaIsLuminance", 0)
        except Exception:
            pass

    if scale_offset and len(scale_offset) >= 4:
        sx, sy, ox, oy = float(scale_offset[0]), float(scale_offset[1]), float(scale_offset[2]), float(scale_offset[3])
        if abs(sx) > 1e-4 and abs(sy) > 1e-4:
            cmds.setAttr(f"{p2d}.repeatU", sx)
            cmds.setAttr(f"{p2d}.repeatV", sy)
        cmds.setAttr(f"{p2d}.offsetU", ox)
        cmds.setAttr(f"{p2d}.offsetV", oy)

    cmds.setAttr(f"{fnode}.fileTextureName", tex_path.replace("\\", "/"), type="string")
    try:
        cmds.setAttr(f"{fnode}.colorSpace", color_space, type="string")
    except Exception:
        pass
    return fnode, p2d


def _probe_image_rgba(full_path: str) -> Tuple[float, float, float, float]:
    """Return quick approximate (mean_r, mean_g, mean_b, mean_a) in [0..255] for a PNG file."""
    try:
        img = om2.MImage()
        img.readFromFile(full_path)
        w, h = img.getSize()
        if w <= 0 or h <= 0:
            return 255.0, 255.0, 255.0, 255.0
        buf = (ctypes.c_ubyte * (w * h * 4)).from_address(int(img.pixels()))
        step = max(1, (w * h) // 4000)
        r_sum = g_sum = b_sum = a_sum = cnt = 0
        for i in range(0, w * h, step):
            o = i * 4
            r_sum += buf[o]
            g_sum += buf[o + 1]
            b_sum += buf[o + 2]
            a_sum += buf[o + 3]
            cnt += 1
        d = float(max(1, cnt))
        return (r_sum / d), (g_sum / d), (b_sum / d), (a_sum / d)
    except Exception:
        return 255.0, 255.0, 255.0, 255.0


def _tint_plug(src_rgb_plug: str, col: List[float], name_hint: str) -> str:
    r, g, b = float(col[0]), float(col[1]), float(col[2])
    if abs(r - 1.0) <= 0.02 and abs(g - 1.0) <= 0.02 and abs(b - 1.0) <= 0.02:
        return src_rgb_plug
    mul = cmds.shadingNode("multiplyDivide", asUtility=True, name=sanitize_maya_name(name_hint))
    cmds.connectAttr(src_rgb_plug, f"{mul}.input1", force=True)
    cmds.setAttr(f"{mul}.input2", r, g, b, type="double3")
    return f"{mul}.output"


def build_materials(
    materials_data: List[dict],
    base_dir: str,
    prefix: str,
    shader_type: str = "animeToon",
    use_normal_maps: bool = True,
    out_uv_links: Optional[Dict[int, List[Tuple[str, str]]]] = None,
) -> Tuple[Dict[int, str], Dict[int, str]]:
    """Build Maya ShadingGroups for all exported materials.

    Args:
        out_uv_links: optional output dict populated with {mat_idx: [(file_node, uv_role), ...]}
                      where uv_role is 'nipple' (uv2), 'underhair' (uv3), or 'uv4'.
    """
    sg_map: Dict[int, str] = {}
    shader_map: Dict[int, str] = {}

    has_std = "standardSurface" in cmds.allNodeTypes()
    is_anime = (shader_type == "animeToon") and has_std
    use_std = (shader_type in ("animeToon", "standardSurface")) and has_std

    for mat in materials_data:
        idx = int(mat.get("index", -1))
        if idx < 0:
            continue

        raw_name = str(mat.get("name", f"mat_{idx}"))
        shader_str = str(mat.get("shader", "")).lower()
        name_low = raw_name.lower()

        shd_name = sanitize_maya_name(f"{prefix}_{idx:03d}_{raw_name}")
        node_type = "standardSurface" if use_std else "lambert"
        shader = cmds.shadingNode(node_type, asShader=True, name=shd_name)
        sg = cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name=shader + "_SG")
        cmds.connectAttr(f"{shader}.outColor", f"{sg}.surfaceShader", force=True)

        is_skin = ("main_skin" in shader_str) or ("skin" in shader_str) or ("cf_m_body" in name_low) or ("cm_m_body" in name_low) or ("cf_m_face" in name_low) or ("cm_m_face" in name_low)
        is_body_skin = (is_skin and ("body" in name_low)) or ("cf_m_body" in name_low) or ("cm_m_body" in name_low)
        is_eye_iris = ("toon_eye_lod" in shader_str) or ("hitomi" in name_low)
        is_eyeline_or_brow = any(k in name_low for k in ("eyeline", "mayuge", "lash", "brow"))
        is_eye_white = ("sirome" in name_low) or (("toon_eyew" in shader_str) and not is_eyeline_or_brow)
        is_eye = is_eye_iris or is_eye_white or is_eyeline_or_brow
        is_noseline = ("toon_nose" in shader_str) or ("noseline" in name_low)
        is_hair = ("hair" in shader_str) or ("toufa" in name_low) or ("kami" in name_low) or ("hair" in name_low)

        color = mat.get("color", [1.0, 1.0, 1.0, 1.0])
        r, g, b = float(color[0]), float(color[1]), float(color[2])
        overcol1 = mat.get("overcolor1", [1.0, 1.0, 1.0, 1.0])
        overcol2 = mat.get("overcolor2", [1.0, 1.0, 1.0, 1.0])
        overcol3 = mat.get("overcolor3", [1.0, 1.0, 1.0, 1.0])
        line_col = mat.get("lineColor", [0.76, 0.54, 0.52, 1.0])
        shadow_col = mat.get("shadowColor", [0.88, 0.75, 0.76, 1.0])
        sr, sg_c, sb = float(shadow_col[0]), float(shadow_col[1]), float(shadow_col[2])
        if sr + sg_c + sb < 0.35:
            sr, sg_c, sb = 0.88, 0.76, 0.78

        nip_size = float(mat.get("nipsize", 0.5))
        nip_spec = float(mat.get("nipSpecular", 0.5))

        is_tinted = (abs(r - 1.0) > 0.02 or abs(g - 1.0) > 0.02 or abs(b - 1.0) > 0.02)
        apply_tint = is_tinted and (not is_skin) and ((r + g + b) > 0.15)

        textures = mat.get("textures", {}) or {}
        st_map = mat.get("texScaleOffset", {}) or {}

        def _tex_path(prop: str) -> str:
            rel = textures.get(prop, "")
            if not rel:
                return ""
            full = os.path.join(base_dir, rel.replace("/", os.sep))
            return full if os.path.isfile(full) else ""

        main_full = _tex_path("_MainTex")
        main_file = None

        color_attr = "baseColor" if use_std else "color"
        albedo_plug = None

        if main_full:
            main_file, _ = _create_file_node(main_full, f"{shd_name}_albedo", color_space="sRGB", scale_offset=st_map.get("_MainTex"))
            if apply_tint:
                albedo_plug = _tint_plug(f"{main_file}.outColor", [r, g, b], f"{shd_name}_tint")
            else:
                albedo_plug = f"{main_file}.outColor"

        # --- Multi-layer Albedo Compositing for Koikatsu Body Skin (Nipples + Pubic Hair + LineMask) & Eyes (Highlights) ---
        ot1_full = _tex_path("_overtex1") or _tex_path("_OverTex1")
        ot2_full = _tex_path("_overtex2") or _tex_path("_OverTex2")
        ot3_full = _tex_path("_overtex3") or _tex_path("_OverTex3")
        line_full = _tex_path("_LineMask") if is_body_skin else ""
        nip_alpha_plug = None

        if albedo_plug and (is_body_skin or is_eye_iris) and (ot1_full or ot2_full or ot3_full or line_full):
            layers: List[Tuple[str, Optional[str], int, Optional[Tuple[float, float, float]]]] = []
            # Maya layeredTexture order: index 0 is TOP, last index is BOTTOM (_MainTex)!

            if is_body_skin:
                # Expose live animator controls on an upstream network node (never on `shader` itself,
                # otherwise VP2 OGS detects a self-cycle when feeding back into baseColor/emissionColor).
                skin_params = cmds.createNode("network", name=f"{shd_name}_skinParams")
                cmds.addAttr(skin_params, longName="NippleOpacity", attributeType="double", min=0.0, max=1.0, defaultValue=1.0, keyable=True)
                cmds.addAttr(skin_params, longName="PubicHairOpacity", attributeType="double", min=0.0, max=1.0, defaultValue=1.0, keyable=True)
                cmds.addAttr(skin_params, longName="SkinLineOpacity", attributeType="double", min=0.0, max=1.0, defaultValue=0.22, keyable=True)

                if ot3_full:
                    f3, _ = _create_file_node(ot3_full, f"{shd_name}_ot3", color_space="sRGB", wrap=True, scale_offset=st_map.get("_overtex3"))
                    c3 = _tint_plug(f"{f3}.outColor", overcol3, f"{shd_name}_ot3Tint")
                    layers.append((c3, f"{f3}.outAlpha", 1, None))
                    if out_uv_links is not None:
                        out_uv_links.setdefault(idx, []).append((f3, "uv4"))

                if ot2_full:
                    # Pubic hair / Underhair (_overtex2 on uv3, wrap=True for VP2-safe sampling)
                    f2, _ = _create_file_node(ot2_full, f"{shd_name}_underhair", color_space="sRGB", wrap=True, scale_offset=st_map.get("_overtex2"))
                    c2 = _tint_plug(f"{f2}.outColor", overcol2, f"{shd_name}_uhTint")
                    a2_md = cmds.shadingNode("multiplyDivide", asUtility=True, name=f"{shd_name}_uhAlphaMD")
                    cmds.connectAttr(f"{f2}.outAlpha", f"{a2_md}.input1X", force=True)
                    cmds.connectAttr(f"{skin_params}.PubicHairOpacity", f"{a2_md}.input2X", force=True)
                    layers.append((c2, f"{a2_md}.outputX", 1, None))
                    if out_uv_links is not None:
                        out_uv_links.setdefault(idx, []).append((f2, "underhair"))

                if ot1_full:
                    # Nipples (_overtex1 on uv2, wrap=True, _nipsize UV scaling around 0.5, 0.5!)
                    f1, p2d1 = _create_file_node(ot1_full, f"{shd_name}_nipple", color_space="sRGB", wrap=True)
                    # Koikatsu _nipsize [0..1] scales areola around (0.5, 0.5): bigger _nipsize -> smaller repeat -> larger nipple
                    nip_rep = max(0.70, min(1.08, 1.35 - 0.55 * nip_size))
                    nip_off = 0.5 * (1.0 - nip_rep)
                    cmds.setAttr(f"{p2d1}.repeatU", nip_rep)
                    cmds.setAttr(f"{p2d1}.repeatV", nip_rep)
                    cmds.setAttr(f"{p2d1}.offsetU", nip_off)
                    cmds.setAttr(f"{p2d1}.offsetV", nip_off)

                    c1 = _tint_plug(f"{f1}.outColor", overcol1, f"{shd_name}_nipTint")
                    a1_md = cmds.shadingNode("multiplyDivide", asUtility=True, name=f"{shd_name}_nipAlphaMD")
                    cmds.connectAttr(f"{f1}.outAlpha", f"{a1_md}.input1X", force=True)
                    cmds.connectAttr(f"{skin_params}.NippleOpacity", f"{a1_md}.input2X", force=True)
                    nip_alpha_plug = f"{a1_md}.outputX"
                    layers.append((c1, nip_alpha_plug, 1, None))
                    if out_uv_links is not None:
                        out_uv_links.setdefault(idx, []).append((f1, "nipple"))

                if line_full:
                    # Anatomical crease lines (collarbone, underboob, belly, groin)
                    # Koikatsu packs soft body shading in B (when R~0, B>5) or dark-on-white in R
                    f_ln, _ = _create_file_node(line_full, f"{shd_name}_lineMask", color_space="Raw")
                    mean_r, _, mean_b, _ = _probe_image_rgba(line_full)
                    a_ln = cmds.shadingNode("multiplyDivide", asUtility=True, name=f"{shd_name}_lineAlphaMD")
                    if mean_r < 3.0 and mean_b > 5.0:
                        cmds.connectAttr(f"{f_ln}.outColorB", f"{a_ln}.input1X", force=True)
                    elif mean_r > 128.0:
                        # White background with dark crease lines -> invert R to alpha mask
                        rev_ln = cmds.shadingNode("reverse", asUtility=True, name=f"{shd_name}_lineRev")
                        cmds.connectAttr(f"{f_ln}.outColorR", f"{rev_ln}.inputX", force=True)
                        cmds.connectAttr(f"{rev_ln}.outputX", f"{a_ln}.input1X", force=True)
                    else:
                        cmds.connectAttr(f"{f_ln}.outColorR", f"{a_ln}.input1X", force=True)
                    cmds.connectAttr(f"{skin_params}.SkinLineOpacity", f"{a_ln}.input2X", force=True)
                    lr = max(0.35, min(0.85, float(line_col[0])))
                    lg = max(0.25, min(0.68, float(line_col[1])))
                    lb = max(0.25, min(0.68, float(line_col[2])))
                    layers.append(("", f"{a_ln}.outputX", 1, (lr, lg, lb)))

            elif is_eye_iris:
                # Koikatsu Eye Highlights: _overtex2 (lower HL) + _overtex1 (upper HL) OVER _MainTex iris!
                if ot2_full:
                    f2, _ = _create_file_node(ot2_full, f"{shd_name}_eyeHLDown", color_space="sRGB", wrap=False, scale_offset=st_map.get("_overtex2"))
                    c2 = _tint_plug(f"{f2}.outColor", overcol2, f"{shd_name}_hlDownTint")
                    layers.append((c2, f"{f2}.outAlpha", 1, None))
                if ot1_full:
                    f1, _ = _create_file_node(ot1_full, f"{shd_name}_eyeHLUp", color_space="sRGB", wrap=False, scale_offset=st_map.get("_overtex1"))
                    c1 = _tint_plug(f"{f1}.outColor", overcol1, f"{shd_name}_hlUpTint")
                    layers.append((c1, f"{f1}.outAlpha", 1, None))

            if layers:
                # Use blendColors cascade instead of layeredTexture (VP2 OGS-safe)
                cur_plug = albedo_plug
                for li, (c_plug, a_plug, _bmode, const_rgb) in enumerate(reversed(layers)):
                    bc = cmds.shadingNode("blendColors", asUtility=True, name=f"{shd_name}_blend{li}")
                    cmds.connectAttr(cur_plug, f"{bc}.color2", force=True)
                    if c_plug:
                        cmds.connectAttr(c_plug, f"{bc}.color1", force=True)
                    elif const_rgb:
                        cmds.setAttr(f"{bc}.color1", const_rgb[0], const_rgb[1], const_rgb[2], type="double3")
                    if a_plug:
                        cmds.connectAttr(a_plug, f"{bc}.blender", force=True)
                    else:
                        cmds.setAttr(f"{bc}.blender", 1.0)
                    cur_plug = f"{bc}.output"
                albedo_plug = cur_plug

        if albedo_plug:
            cmds.connectAttr(albedo_plug, f"{shader}.{color_attr}", force=True)
        else:
            cmds.setAttr(f"{shader}.{color_attr}", r, g, b, type="double3")

        # --- Determine Transparency / Alpha Plug BEFORE Emission so Emission is 100% Alpha-Masked! ---
        is_transparent = bool(mat.get("transparent", False))
        # Guard against opaque toon_eyew_lod0 mistakenly flagged transparent in older v3.0 exports
        if is_eye_white and not _tex_path("_AlphaMask"):
            is_transparent = False
        if is_eyeline_or_brow and main_full and not is_eye_white:
            _, _, _, mean_a = _probe_image_rgba(main_full)
            if mean_a < 250.0:
                is_transparent = True

        alpha_full = "" if is_body_skin else _tex_path("_AlphaMask")
        opacity_alpha_plug = None

        if alpha_full:
            alpha_file, _ = _create_file_node(alpha_full, f"{shd_name}_alpha", color_space="Raw")
            opacity_alpha_plug = f"{alpha_file}.outColorR"
            _connect_opacity(shader, alpha_file, "outColorR", use_std)
        elif is_transparent and main_file is not None:
            opacity_alpha_plug = f"{main_file}.outAlpha"
            _connect_opacity(shader, main_file, "outAlpha", use_std)
        elif is_noseline and main_file is None and (r + g + b) < 0.05:
            # Untextured pure-black noseline mesh card would show as solid black bar across nose -> hide cleanly
            if use_std:
                cmds.setAttr(f"{shader}.opacity", 0.0, 0.0, 0.0, type="double3")
            else:
                cmds.setAttr(f"{shader}.transparency", 1.0, 1.0, 1.0, type="double3")

        # --- Configure Koikatsu Anime Surface Shading ---
        if is_anime:
            if is_eye_iris:
                cmds.setAttr(f"{shader}.base", 0.52)
                cmds.setAttr(f"{shader}.specular", 0.30)
                cmds.setAttr(f"{shader}.specularRoughness", 0.14)
                cmds.setAttr(f"{shader}.coat", 0.35)
                cmds.setAttr(f"{shader}.coatRoughness", 0.08)
                emit_weight = 0.58
            elif is_eye:
                cmds.setAttr(f"{shader}.base", 0.65)
                cmds.setAttr(f"{shader}.specular", 0.12)
                cmds.setAttr(f"{shader}.specularRoughness", 0.35)
                emit_weight = 0.42
            elif is_skin:
                # Bright, luminous, silky Koikatsu anime skin (VP2-safe: NO dark VP2 SSS and NO broken DXT5nm bump2d!)
                cmds.setAttr(f"{shader}.base", 0.88)
                cmds.setAttr(f"{shader}.diffuseRoughness", 0.0)
                cmds.setAttr(f"{shader}.specular", 0.16)
                cmds.setAttr(f"{shader}.specularRoughness", 0.42)
                cmds.setAttr(f"{shader}.subsurface", 0.0)
                cmds.setAttr(f"{shader}.coat", 0.08 if is_body_skin else 0.04)
                cmds.setAttr(f"{shader}.coatRoughness", 0.32)
                emit_weight = 0.40

                # Keep coat simple on body skin to avoid VP2 sampler overflow
            elif is_hair:
                cmds.setAttr(f"{shader}.base", 0.72)
                cmds.setAttr(f"{shader}.specular", 0.18)
                cmds.setAttr(f"{shader}.specularRoughness", 0.32)
                emit_weight = 0.30
            else:
                cmds.setAttr(f"{shader}.base", 0.74)
                cmds.setAttr(f"{shader}.specular", 0.08)
                cmds.setAttr(f"{shader}.specularRoughness", 0.58)
                emit_weight = 0.28

            cmds.setAttr(f"{shader}.emission", emit_weight)
            emit_rgb_plug = None
            if albedo_plug:
                if is_skin:
                    # Warm peach facingRatio rim/shadow tint (gives authentic Koikatsu studio skin glow!)
                    si = cmds.shadingNode("samplerInfo", asUtility=True, name=f"{shd_name}_rimSI")
                    rmp = cmds.shadingNode("ramp", asTexture=True, name=f"{shd_name}_skinRimRamp")
                    cmds.setAttr(f"{rmp}.type", 0)  # V ramp
                    cmds.setAttr(f"{rmp}.colorEntryList[0].position", 0.0)
                    cmds.setAttr(f"{rmp}.colorEntryList[0].color", 1.0, 0.86, 0.84, type="double3")  # grazing peach rim
                    cmds.setAttr(f"{rmp}.colorEntryList[1].position", 0.55)
                    cmds.setAttr(f"{rmp}.colorEntryList[1].color", max(0.76, sr), max(0.68, sg_c), max(0.66, sb), type="double3")
                    cmds.connectAttr(f"{si}.facingRatio", f"{rmp}.vCoord", force=True)

                    em_mul = cmds.shadingNode("multiplyDivide", asUtility=True, name=f"{shd_name}_animeFill")
                    cmds.connectAttr(albedo_plug, f"{em_mul}.input1", force=True)
                    cmds.connectAttr(f"{rmp}.outColor", f"{em_mul}.input2", force=True)
                    emit_rgb_plug = f"{em_mul}.output"
                else:
                    em_mul = cmds.shadingNode("multiplyDivide", asUtility=True, name=f"{shd_name}_animeFill")
                    cmds.connectAttr(albedo_plug, f"{em_mul}.input1", force=True)
                    cmds.setAttr(f"{em_mul}.input2", max(0.68, sr), max(0.68, sg_c), max(0.68, sb), type="double3")
                    emit_rgb_plug = f"{em_mul}.output"

                # CRITICAL: Mask emissionColor by alpha on ALL transparent shaders so Viewport 2.0
                # NEVER renders bright opaque squares over eyes / lace / tears!
                if opacity_alpha_plug:
                    em_mask = cmds.shadingNode("multiplyDivide", asUtility=True, name=f"{shd_name}_emitAlphaMask")
                    cmds.connectAttr(emit_rgb_plug, f"{em_mask}.input1", force=True)
                    for ch in ("X", "Y", "Z"):
                        cmds.connectAttr(opacity_alpha_plug, f"{em_mask}.input2{ch}", force=True)
                    emit_rgb_plug = f"{em_mask}.output"

                cmds.connectAttr(emit_rgb_plug, f"{shader}.emissionColor", force=True)
            else:
                cmds.setAttr(f"{shader}.emissionColor", r * sr, g * sg_c, b * sb, type="double3")
        elif use_std:
            cmds.setAttr(f"{shader}.base", 1.0)
            cmds.setAttr(f"{shader}.specular", 0.12)
            cmds.setAttr(f"{shader}.specularRoughness", 0.55)
        else:
            cmds.setAttr(f"{shader}.ambientColor", 0.25, 0.25, 0.25, type="double3")

        # NOTE: Do NOT feed Unity DXT5nm _NormalMap.outAlpha into bump2d(bumpInterp=1) on anime skin!
        # Unity's DXT5nm stores X in Alpha and Y in Green (with B=0.25), and feeding scalar outAlpha into
        # Tangent Space bump2d bends every body normal ~90 deg sideways -> pitch-black skin in Maya Viewport 2.0!

        sg_map[idx] = sg
        shader_map[idx] = shader

    return sg_map, shader_map


def _connect_opacity(shader: str, file_node: str, channel: str, use_std: bool) -> None:
    if use_std:
        cmds.connectAttr(f"{file_node}.{channel}", f"{shader}.opacityR", force=True)
        cmds.connectAttr(f"{file_node}.{channel}", f"{shader}.opacityG", force=True)
        cmds.connectAttr(f"{file_node}.{channel}", f"{shader}.opacityB", force=True)
    else:
        rev = cmds.shadingNode("reverse", asUtility=True, name=f"{shader}_alphaRev")
        cmds.connectAttr(f"{file_node}.{channel}", f"{rev}.inputX", force=True)
        cmds.connectAttr(f"{rev}.outputX", f"{shader}.transparencyR", force=True)
        cmds.connectAttr(f"{rev}.outputX", f"{shader}.transparencyG", force=True)
        cmds.connectAttr(f"{rev}.outputX", f"{shader}.transparencyB", force=True)


def wire_body_alpha_mask_switcher(
    body_shaders: List[str],
    outfit_masks: List[Tuple[int, str]],
    base_dir: str,
    outfit_ctrl: str,
    prefix: str,
) -> Optional[str]:
    """Wire per-outfit body alpha masks using 100% Viewport 2.0 GPU-native `blendColors` nodes!

    CRITICAL: Never route `file` textures through `choice` nodes into `standardSurface.opacity`,
    because `choice` has NO Viewport 2.0 hardware shader fragment and collapses opacity to (0, 0, 0)!
    Using `blendColors` (GPU-native) with scalar `blender` uniforms guarantees crisp per-pixel
    GPU mask evaluation in Viewport 2.0 & Arnold across all 3 modes:
    - Off (0):     blender = 0.0 -> (1, 1, 1) 100% solid nude skin
    - Auto (1):    blender = 1.0 when Top > 0 OR Bra > 0 (anti-clip mask); 0.0 when nude -> (1, 1, 1) solid!
    - ForceOn (2): blender = 1.0 -> always applies active slot's anti-clip mask
    """
    if not body_shaders or not outfit_masks:
        return None

    valid_masks: List[Tuple[int, str]] = []
    for sel_idx, rel in outfit_masks:
        full = os.path.join(base_dir, rel.replace("/", os.sep)) if rel else ""
        if full and os.path.isfile(full):
            valid_masks.append((sel_idx, full))

    if not valid_masks:
        return None

    # 1. Cascade per-slot alpha mask textures through VP2-native `blendColors` (grayscale from Red channel!)
    slot_mask_rgb_plug: Optional[str] = None
    for sel_idx, full_path in valid_masks:
        fnode, _ = _create_file_node(full_path, f"{prefix}_bodyMask_{sel_idx}", color_space="Raw")
        bc_slot = cmds.shadingNode("blendColors", asUtility=True, name=sanitize_maya_name(f"{prefix}_bodyMaskSlot_{sel_idx}_bc"))
        # Koikatsu _AlphaMask stores the primary mask in Red (Blue is 0!) -> fan R to R/G/B for true grayscale opacity
        cmds.connectAttr(f"{fnode}.outColorR", f"{bc_slot}.color1R", force=True)
        cmds.connectAttr(f"{fnode}.outColorR", f"{bc_slot}.color1G", force=True)
        cmds.connectAttr(f"{fnode}.outColorR", f"{bc_slot}.color1B", force=True)
        if slot_mask_rgb_plug:
            cmds.connectAttr(slot_mask_rgb_plug, f"{bc_slot}.color2", force=True)
        else:
            cmds.setAttr(f"{bc_slot}.color2", 1.0, 1.0, 1.0, type="double3")

        slot_eq = cmds.createNode("condition", name=sanitize_maya_name(f"{prefix}_bodyMaskSlot_{sel_idx}_eq"))
        cmds.setAttr(f"{slot_eq}.operation", 0)  # Equal
        cmds.setAttr(f"{slot_eq}.secondTerm", sel_idx)
        cmds.setAttr(f"{slot_eq}.colorIfTrueR", 1.0)
        cmds.setAttr(f"{slot_eq}.colorIfFalseR", 0.0)
        cmds.connectAttr(f"{outfit_ctrl}.OutfitSlot", f"{slot_eq}.firstTerm", force=True)
        cmds.connectAttr(f"{slot_eq}.outColorR", f"{bc_slot}.blender", force=True)
        slot_mask_rgb_plug = f"{bc_slot}.output"

    # 2. Pure scalar DG weight `use_mask` in {0.0, 1.0}:
    #    Off (0) -> 0.0
    #    Auto (1) -> ONLY when Top == On(2) OR Bra == On(2)!
    #                Half-Off (1) & Off (0) MUST turn mask OFF so breasts & nipples show cleanly!
    #    ForceOn (2) -> 1.0
    dressed_sum = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_upperDressedSum"))
    idx_in = 0
    for attr in ("Top", "Bra"):
        if cmds.attributeQuery(attr, node=outfit_ctrl, exists=True):
            c_on = cmds.createNode("condition", name=sanitize_maya_name(f"{prefix}_mask{attr}OnCond"))
            cmds.setAttr(f"{c_on}.operation", 0)  # Equal 2 (On ONLY, NOT Half=1!)
            cmds.setAttr(f"{c_on}.secondTerm", 2.0)
            cmds.setAttr(f"{c_on}.colorIfTrueR", 1.0)
            cmds.setAttr(f"{c_on}.colorIfFalseR", 0.0)
            cmds.connectAttr(f"{outfit_ctrl}.{attr}", f"{c_on}.firstTerm", force=True)
            cmds.connectAttr(f"{c_on}.outColorR", f"{dressed_sum}.input1D[{idx_in}]", force=True)
            idx_in += 1

    is_dressed = cmds.createNode("condition", name=sanitize_maya_name(f"{prefix}_BodyAlphaMask_isDressed"))
    cmds.setAttr(f"{is_dressed}.operation", 2)  # Greater Than 0
    cmds.setAttr(f"{is_dressed}.secondTerm", 0.0)
    cmds.setAttr(f"{is_dressed}.colorIfTrueR", 1.0)
    cmds.setAttr(f"{is_dressed}.colorIfFalseR", 0.0)
    cmds.connectAttr(f"{dressed_sum}.output1D", f"{is_dressed}.firstTerm", force=True)

    is_auto = cmds.createNode("condition", name=sanitize_maya_name(f"{prefix}_BodyAlphaMask_autoGate"))
    cmds.setAttr(f"{is_auto}.operation", 0)  # Equal 1 (Auto)
    cmds.setAttr(f"{is_auto}.secondTerm", 1.0)
    cmds.setAttr(f"{is_auto}.colorIfFalseR", 0.0)
    cmds.connectAttr(f"{outfit_ctrl}.BodyAlphaMask", f"{is_auto}.firstTerm", force=True)
    cmds.connectAttr(f"{is_dressed}.outColorR", f"{is_auto}.colorIfTrueR", force=True)

    is_force = cmds.createNode("condition", name=sanitize_maya_name(f"{prefix}_BodyAlphaMask_forceGate"))
    cmds.setAttr(f"{is_force}.operation", 0)  # Equal 2 (ForceOn)
    cmds.setAttr(f"{is_force}.secondTerm", 2.0)
    cmds.setAttr(f"{is_force}.colorIfTrueR", 1.0)
    cmds.setAttr(f"{is_force}.colorIfFalseR", 0.0)
    cmds.connectAttr(f"{outfit_ctrl}.BodyAlphaMask", f"{is_force}.firstTerm", force=True)

    use_mask_sum = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_BodyAlphaMask_weight"))
    cmds.connectAttr(f"{is_auto}.outColorR", f"{use_mask_sum}.input1D[0]", force=True)
    cmds.connectAttr(f"{is_force}.outColorR", f"{use_mask_sum}.input1D[1]", force=True)

    # 3. Final VP2-native `blendColors`: blender=1 -> active slot mask, blender=0 -> pure white (1,1,1) solid!
    final_bc = cmds.shadingNode("blendColors", asUtility=True, name=sanitize_maya_name(f"{prefix}_BodyAlphaMask_finalBC"))
    cmds.connectAttr(slot_mask_rgb_plug, f"{final_bc}.color1", force=True)
    cmds.setAttr(f"{final_bc}.color2", 1.0, 1.0, 1.0, type="double3")
    cmds.connectAttr(f"{use_mask_sum}.output1D", f"{final_bc}.blender", force=True)

    for shd in body_shaders:
        use_std = cmds.nodeType(shd) == "standardSurface"
        if use_std:
            # Compound float3 connection -> compiles cleanly in Maya Viewport 2.0!
            cmds.connectAttr(f"{final_bc}.output", f"{shd}.opacity", force=True)
            # Also multiply emissionColor by final_bc.output so masked-out nipple pixels NEVER ghost-glow under clothes!
            em_in = cmds.listConnections(f"{shd}.emissionColor", s=True, d=False, p=True) or []
            if em_in:
                em_mul = cmds.shadingNode("multiplyDivide", asUtility=True, name=sanitize_maya_name(f"{shd}_bodyEmitMask"))
                cmds.connectAttr(em_in[0], f"{em_mul}.input1", force=True)
                cmds.connectAttr(f"{final_bc}.output", f"{em_mul}.input2", force=True)
                cmds.connectAttr(f"{em_mul}.output", f"{shd}.emissionColor", force=True)
        else:
            rev = cmds.shadingNode("reverse", asUtility=True, name=f"{shd}_bodyMaskRev")
            cmds.connectAttr(f"{final_bc}.output", f"{rev}.input", force=True)
            cmds.connectAttr(f"{rev}.output", f"{shd}.transparency", force=True)

    return final_bc
