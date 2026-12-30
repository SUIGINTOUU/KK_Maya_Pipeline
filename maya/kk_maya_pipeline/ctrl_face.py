"""Commercial 3D Viewport Face GUI Board, 15 On-Face Pinyin Controls, Fleshy Eyes & Material Expr Proxies."""
from __future__ import annotations

from typing import Dict, List, Optional, Tuple

import maya.api.OpenMaya as om2
import maya.cmds as cmds

from .materials import sanitize_maya_name
from .rig_sizing import (
    _add_template_label,
    _make_rect_curve,
    _sanitize_enum_label,
    _set_color,
    _world_delta_to_parent_local,
    measure_character_metrics,
    tag_char_display_name,
)


FACE_SLIDER_SPECS: List[Tuple[str, str, str, int, List[str], List[str]]] = [
    ("Brow_Angry", "Angry", "brow", 17, ["mayuge.mayu00_oko_op"], ["_oko_op", "browdown", "browangry"]),
    ("Brow_Sad", "Sad", "brow", 17, ["mayuge.mayu00_koma_op"], ["_koma_op", "browinnerup", "browsad", "browworry"]),
    ("Brow_Surp", "Surp", "brow", 17, ["mayuge.mayu00_odoro_op"], ["_odoro_op", "browouterup", "browsurprise", "browup"]),
    ("Brow_Smug", "Smug", "brow", 17, ["mayuge.mayu00_doya_op"], ["_doya_op", "browsmug"]),
    ("Brow_CurL", "CurL", "brow", 17, ["mayuge.mayu00_gimoL_op"], ["_gimol_op"]),
    ("Brow_CurR", "CurR", "brow", 17, ["mayuge.mayu00_gimoR_op"], ["_gimor_op"]),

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

    ("Lip_A", "A", "lip", 14, ["kuti_face.f00_a_l_op", "kuti_nose.nl00_a_l_op", "kuti_sita.t00_a_l_op"], ["_a_l_op", "jawopen", "vrc.v_aa", "mouth_a", "mth_a", "a"]),
    ("Lip_I", "I", "lip", 14, ["kuti_face.f00_i_l_op", "kuti_nose.nl00_i_l_op", "kuti_sita.t00_i_l_op"], ["_i_l_op", "vrc.v_ih", "mouth_i", "mth_i", "i"]),
    ("Lip_U", "U", "lip", 14, ["kuti_face.f00_u_l_op", "kuti_nose.nl00_u_l_op", "kuti_sita.t00_u_l_op"], ["_u_l_op", "mouthpucker", "vrc.v_ou", "mouth_u", "mth_u", "u"]),
    ("Lip_E", "E", "lip", 14, ["kuti_face.f00_e_l_op", "kuti_nose.nl00_e_l_op", "kuti_sita.t00_e_l_op"], ["_e_l_op", "vrc.v_e", "mouth_e", "mth_e", "e"]),
    ("Lip_O", "O", "lip", 14, ["kuti_face.f00_o_l_op", "kuti_nose.nl00_o_l_op", "kuti_sita.t00_o_l_op"], ["_o_l_op", "mouthfunnel", "vrc.v_oh", "mouth_o", "mth_o", "o"]),

    ("Mouth_Smile", "Smile", "mouth", 20, ["kuti_face.f00_egao_op", "kuti_nose.nl00_egao_op", "kuti_sita.t00_egao_op"], ["_egao_op", "mouthsmile", "smile"]),
    ("Mouth_Gentle", "Soft", "mouth", 20, ["kuti_face.f00_bisyou_op", "kuti_nose.nl00_bisyou_op", "kuti_sita.t00_bisyou_op"], ["_bisyou_op", "mouthgentle", "smirk"]),
    ("Mouth_Cat", "Cat", "mouth", 20, ["kuti_face.f00_neko_op", "kuti_nose.nl00_neko_op", "kuti_sita.t00_neko_op"], ["_neko_op", "mouthcat"]),
    ("Mouth_Angry", "Angry", "mouth", 20, ["kuti_face.f00_ikari_op", "kuti_nose.nl00_ikari_op", "kuti_sita.t00_ikari_op"], ["_ikari_op", "mouthangry"]),
    ("Mouth_Sad", "Sad", "mouth", 20, ["kuti_face.f00_sabisi_op", "kuti_nose.nl00_sabisi_op", "kuti_sita.t00_sabisi_op"], ["_sabisi_op", "mouthfrown", "mouthsad"]),
    ("Mouth_Surp", "Surp", "mouth", 20, ["kuti_face.f00_odoro_op", "kuti_nose.nl00_odoro_op", "kuti_sita.t00_odoro_op"], ["_odoro_op", "mouthsurprise"]),
    ("Mouth_Kiss", "Kiss", "mouth", 20, ["kuti_face.f00_kisu_op", "kuti_nose.nl00_kisu_op", "kuti_sita.t00_kisu_op"], ["_kisu_op", "mouthkiss", "mouthpucker"]),
    ("Mouth_Tongue", "Pero", "mouth", 20, ["kuti_face.f00_pero_cl", "kuti_nose.nl00_pero_cl", "kuti_sita.t00_pero_cl"], ["_pero_cl", "tongueout", "tongue"]),
]


def _create_viewport_slider(
    slider_name: str,
    label: str,
    local_pos: Tuple[float, float, float],
    parent: str,
    color_idx: int,
    rail_height: float = 2.6,
) -> Tuple[str, str]:
    base_grp = cmds.group(empty=True, name=f"{slider_name}_GRP", parent=parent)
    base_grp = f"{parent}|{base_grp.split('|')[-1]}"
    cmds.setAttr(f"{base_grp}.translate", local_pos[0], local_pos[1], local_pos[2])

    rail = _make_rect_curve(f"{slider_name}_rail", 0.55, rail_height, 1)
    rail = cmds.ls(cmds.parent(rail, base_grp)[0], long=True)[0]
    cmds.setAttr(f"{rail}.translate", 0.0, rail_height * 0.5, 0.0)
    cmds.setAttr(f"{rail}.rotate", 0.0, 0.0, 0.0)
    cmds.setAttr(f"{rail}.overrideEnabled", 1)
    cmds.setAttr(f"{rail}.overrideDisplayType", 1)

    handle = cmds.circle(name=slider_name, normal=(0, 0, 1), radius=0.45, ch=False)[0]
    _set_color(handle, color_idx, line_width=2.0, on_top=True)
    handle = cmds.ls(cmds.parent(handle, base_grp)[0], long=True)[0]
    cmds.setAttr(f"{handle}.translate", 0.0, 0.0, 0.0)
    cmds.setAttr(f"{handle}.rotate", 0.0, 0.0, 0.0)
    cmds.transformLimits(handle, ty=(0.0, rail_height), ety=(True, True))
    for attr in ("tx", "tz", "rx", "ry", "rz", "sx", "sy", "sz", "v"):
        cmds.setAttr(f"{handle}.{attr}", lock=True, keyable=False, channelBox=False)

    from .face_adv_panel import create_remap_driver
    out_plug = create_remap_driver(f"{handle}.translateY", 0.0, rail_height, 0.0, 1.0, f"{slider_name}_normRV")

    _add_template_label(label, (0.0, -0.85, 0.0), 0.28, base_grp, slider_name)
    return handle, out_plug


def _find_matching_bs_plugs(
    tokens: List[str],
    part_id_to_bs: Dict[str, Tuple[str, Dict[str, str]]],
    row_group: str = "",
    fallback_suffixes: Optional[List[str]] = None,
) -> List[str]:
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


def _init_bs_lr_split_context(bone_name_to_node: Optional[Dict[str, str]] = None) -> dict:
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
        "mesh_xs": {},
        "alias_to_idx": {},
        "next_idx": {},
        "split_cache": {},
    }


def _get_bs_mesh_world_xs(bs_node: str, ctx: dict) -> Optional[List[float]]:
    if bs_node in ctx["mesh_xs"]:
        return ctx["mesh_xs"][bs_node]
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
    brow_down_plugs: Optional[Dict[str, List[str]]] = None,
) -> Tuple[str, Dict[str, str]]:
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
        if brow_down_plugs is not None and spec_id in ("Brow_Angry", "Brow_Sad"):
            for s_key in (("L", "R") if side == "B" else (side,)):
                brow_down_plugs.setdefault(s_key, []).append(src_plug)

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

    # 1. Left & Right Independent Eyebrow Controllers
    for side, col, sign_x, anchor_key, cur_spec in (
        ("L", 6, 1.0, "brow_l", "Brow_CurL"),
        ("R", 13, -1.0, "brow_r", "Brow_CurR"),
    ):
        pts = [(-1.25 * fs, -0.16 * fs, 0.0), (-0.42 * fs, 0.20 * fs, 0.0), (0.42 * fs, 0.20 * fs, 0.0), (1.25 * fs, -0.16 * fs, 0.0)]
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

        for aname, sid in (("ShengQi", "Brow_Angry"), ("WeiQu", "Brow_Sad"), ("JingYa", "Brow_Surp"), ("DeYi", "Brow_Smug"), ("YiHuo", cur_spec)):
            cmds.addAttr(c, longName=aname, attributeType="double", min=0.0, max=1.0, defaultValue=0.0, keyable=True)
            _wire_spec(sid, f"{c}.{aname}", "eyebrow", side=side)
        created[f"Meimao_{side}"] = c

    # 2. Center Brow Master Controller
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

    # 3. Left & Right Independent Upper Eyelid Controllers
    for side, col, anchor_key, blink_spec in (("L", 6, "eye_l", "Blink_L"), ("R", 13, "eye_r", "Blink_R")):
        pts = [(-1.18 * fs, 0.14 * fs, 0.0), (-0.52 * fs, 0.58 * fs, 0.0), (0.52 * fs, 0.58 * fs, 0.0), (1.18 * fs, 0.14 * fs, 0.0)]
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

        for aname, sid in (("BiYan", blink_spec), ("XiaoYan", "Eye_Smile"), ("KaiXin", "Eye_Happy"), ("ShengQi", "Eye_Angry"), ("ShangXin", "Eye_Sad"), ("JinBi", "Eye_Tight")):
            cmds.addAttr(c, longName=aname, attributeType="double", min=0.0, max=1.0, defaultValue=0.0, keyable=True)
            _wire_spec(sid, f"{c}.{aname}", "eyes", side=side)
        created[f"Yanpi_{side}"] = c

    # 4. Left & Right Independent Lower Eyelid Controllers
    for side, col, sign_x, anchor_key in (("L", 18, 1.0, "low_eye_l"), ("R", 20, -1.0, "low_eye_r")):
        pts = [(-1.05 * fs, -0.05 * fs, 0.0), (-0.45 * fs, -0.40 * fs, 0.0), (0.45 * fs, -0.40 * fs, 0.0), (1.05 * fs, -0.05 * fs, 0.0)]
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

    # 5. Nose Controller
    rn = 0.48 * fs
    n_pts = [(-rn, -rn * 0.6, 0.0), (0.0, rn * 0.9, 0.0), (rn, -rn * 0.6, 0.0), (-rn, -rn * 0.6, 0.0)]
    n_crv = cmds.curve(degree=1, point=n_pts, name=sanitize_maya_name(f"{prefix}_Bizi_CTRL"))
    _, c_nose = _wrap_face_ctrl(n_crv, anchors["nose"], 17)
    span_n = 0.75 * fs
    cmds.transformLimits(c_nose, tx=(-span_n, span_n), etx=(True, True), ty=(-span_n, span_n), ety=(True, True), tz=(-span_n * 0.7, span_n * 0.7), etz=(True, True))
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

    # 6. Main Mouth Controller
    r_mx, r_my = 1.48 * fs, 0.60 * fs
    m_pts = [(0.0, r_my, 0.0), (r_mx, 0.0, 0.0), (0.0, -r_my, 0.0), (-r_mx, 0.0, 0.0), (0.0, r_my, 0.0)]
    m_crv = cmds.curve(degree=1, point=m_pts, name=sanitize_maya_name(f"{prefix}_Zuiba_CTRL"))
    _, c_mouth = _wrap_face_ctrl(m_crv, anchors["mouth"], 20)
    span_my_dn, span_my_up, span_mx = 1.6 * fs, 1.1 * fs, 1.4 * fs
    cmds.transformLimits(c_mouth, ty=(-span_my_dn, span_my_up), ety=(True, True), tx=(-span_mx, span_mx), etx=(True, True))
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

    # 7. Left & Right Independent Lip Corner Controllers
    for side, col, sign_x, anchor_key in (("L", 18, 1.0, "corner_l"), ("R", 18, -1.0, "corner_r")):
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

    # 8. Chin / Jaw Open Controller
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

    # 9. Direct Tongue Controller
    st_crv = cmds.circle(name=sanitize_maya_name(f"{prefix}_Shetou_CTRL"), normal=(0, 0, 1), radius=0.42 * fs, ch=False)[0]
    _, c_tang = _wrap_face_ctrl(st_crv, anchors["tongue"], 9)
    span_t = 1.2 * fs
    cmds.transformLimits(c_tang, tx=(-span_t, span_t), etx=(True, True), ty=(-span_t, span_t), ety=(True, True), tz=(0.0, span_t * 1.3), etz=(True, True))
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

    # 10. Left & Right Cheek / Facial FX Controllers
    for side, col, anchor_key in (("L", 20, "cheek_l"), ("R", 20, "cheek_r")):
        ck_crv = cmds.circle(name=sanitize_maya_name(f"{prefix}_Lianjia_{side}_CTRL"), normal=(0, 0, 1), radius=0.52 * fs, ch=False)[0]
        _, c_cheek = _wrap_face_ctrl(ck_crv, anchors[anchor_key], col)
        span_ck = 0.85 * fs
        cmds.transformLimits(c_cheek, tx=(-span_ck, span_ck), etx=(True, True), ty=(-span_ck, span_ck), ety=(True, True), tz=(-span_ck * 0.7, span_ck * 0.7), etz=(True, True))
        for a in ("rx", "ry", "rz", "sx", "sy", "sz", "v"):
            cmds.setAttr(f"{c_cheek}.{a}", lock=True, keyable=False, channelBox=False)
        j_ck = _find_fb(f"cf_J_CheekLow_{side}", f"cm_J_CheekLow_{side}", f"cf_J_CheekUp_{side}", f"cm_J_CheekUp_{side}")
        if j_ck:
            _add_bone_world_offset(j_ck, c_cheek, 0.50, 0.50, 0.50, f"lianjiaBone_{side}")
        for py_attr, orig_attr in (("LeiShui_S", "Tears_S"), ("LeiShui_M", "Tears_M"), ("LeiShui_L", "Tears_L"), ("SheTou_Xianshi", "TongueVisible")):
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
    char_name: str = "",
    expression_summary: Optional[dict] = None,
    part_meta_map: Optional[Dict[str, dict]] = None,
    manifest: Optional[dict] = None,
) -> Tuple[Optional[str], Dict[str, str]]:
    """Build Commercial 3D Viewport Face GUI Board (`*_CTRL_Face`) + 15 Direct On-Face Controls."""
    from .face_adv_panel import (
        build_mod_fallback_and_ledger,
        create_ctrlbox_2d_slider,
        make_expr_ledger_entry,
        measure_eye_brow_gap,
        wire_eye_size_sliders,
    )
    from .face_contract_v5 import build_part_meta_map, dedup_ledger_entries, preflight_expression_summary

    eff_summary = expression_summary if isinstance(expression_summary, dict) else (
        manifest.get("expressionSummary") if isinstance(manifest, dict) else None
    )
    eff_meta_map = part_meta_map if part_meta_map is not None else build_part_meta_map(manifest, eff_summary)
    preflight = preflight_expression_summary(eff_summary, eff_meta_map)
    preflight_entries: List[dict] = [
        make_expr_ledger_entry(
            "EXPR_CORE_BS_MISSING", f"fbsAvailable.{grp}",
            f"v5.0.1 预检显示 {grp} 通道 FBS 不可用，已安全跳过。",
            "skip_missing_core_sliders", "warn", detail={"channel": grp, "source": "expressionSummary"},
        )
        for grp in preflight.get("disabled_groups") or []
    ]

    if not part_id_to_bs:
        if out_on_face is not None and preflight_entries:
            out_on_face["fallback_ledger"] = dedup_ledger_entries(preflight_entries)
        return None, {}

    metrics = measure_character_metrics(bone_name_to_node, geo_group)
    hs = metrics["h_scale"]

    board_off = cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_FaceGUI_OFF"), parent=root_group)
    board_off = f"{root_group}|{board_off.split('|')[-1]}"
    head_y = metrics["head_y"] + 4.0 * hs
    if head_joint and cmds.objExists(head_joint):
        hp = cmds.xform(head_joint, q=True, ws=True, translation=True)
        head_y = float(hp[1]) + 4.0 * hs
    board_x = max(34.0 * hs, metrics["shd_half_w"] + 25.0 * hs)
    cmds.xform(board_off, ws=True, translation=(board_x, head_y, 0.0))

    board_w, board_h = 27.0, 31.0
    ctrl_name = sanitize_maya_name(f"{prefix}_CTRL_Face")
    ctrl = _make_rect_curve(ctrl_name, board_w, board_h, 14)
    ctrl = cmds.ls(cmds.parent(ctrl, board_off)[0], long=True)[0]
    cmds.setAttr(f"{ctrl}.translate", 0.0, 0.0, 0.0)
    cmds.setAttr(f"{ctrl}.rotate", 0.0, 0.0, 0.0)
    for attr in ("sx", "sy", "sz", "v"):
        cmds.setAttr(f"{ctrl}.{attr}", lock=True, keyable=False, channelBox=False)

    _add_template_label("FACE GUI", (0.0, board_h * 0.5 + 1.2, 0.0), 0.72, ctrl, f"{prefix}_faceTitle")
    if char_name:
        tag_char_display_name(ctrl, char_name)

    cmds.addAttr(ctrl, longName="FollowHead", niceName="面板跟头", attributeType="bool", defaultValue=True, keyable=True)
    if head_joint and cmds.objExists(head_joint):
        pc = cmds.parentConstraint(head_joint, root_group, board_off, maintainOffset=True)[0]
        cmds.setAttr(f"{pc}.interpType", 2)
        w_attrs = cmds.parentConstraint(pc, q=True, weightAliasList=True)
        rev_fh = cmds.createNode("reverse", name=sanitize_maya_name(f"{prefix}_faceFollowRev"))
        cmds.connectAttr(f"{ctrl}.FollowHead", f"{pc}.{w_attrs[0]}", force=True)
        cmds.connectAttr(f"{ctrl}.FollowHead", f"{rev_fh}.inputX", force=True)
        cmds.connectAttr(f"{rev_fh}.outputX", f"{pc}.{w_attrs[1]}", force=True)

    fx_meshes = fx_meshes or {}
    for attr_name, nice_n, key in (
        ("Tears_S", "小泪", "namida_s"),
        ("Tears_M", "中泪", "namida_m"),
        ("Tears_L", "大泪", "namida_l"),
        ("TongueVisible", "显示舌头", "tang"),
    ):
        cmds.addAttr(ctrl, longName=attr_name, niceName=nice_n, attributeType="bool", defaultValue=False, keyable=True)
        mnode = fx_meshes.get(key)
        if mnode and cmds.objExists(mnode):
            cmds.connectAttr(f"{ctrl}.{attr_name}", f"{mnode}.visibility", force=True)

    def _create_2d_joystick(jname: str, lbl: str, pos_xy: Tuple[float, float], size: float, parent_ctrl: str, col_idx: int):
        res = create_ctrlbox_2d_slider(jname, lbl, pos_xy, size, parent_ctrl, col_idx, mode="quad")
        return res["handle"], res["pos_x"], res["neg_x"], res["pos_y"], res["neg_y"]

    # LinkBOTW-style clean 3D facial board (ADV ctrlBox layout + EyeAim + EyeSize)
    _add_template_label("BROWS (L / R)", (0.0, 10.6, 0.0), 0.34, ctrl, f"{prefix}_lblBrows")
    _add_template_label("EYES (L / R) & AIM", (0.0, 7.6, 0.0), 0.34, ctrl, f"{prefix}_lblEyes")
    _add_template_label("VOWEL SYNC", (0.0, -7.8, 0.0), 0.34, ctrl, f"{prefix}_lblVowels")
    _add_template_label("MOUTH & TONGUE", (0.0, -11.6, 0.0), 0.34, ctrl, f"{prefix}_lblMouth")

    rows_grouped: Dict[str, List[tuple]] = {"brow": [], "eye": [], "lip": [], "mouth": []}
    spec_to_plugs: Dict[str, List[str]] = {}
    missing_core: List[str] = []
    wired_bs_plugs: set = set()
    disabled_grp_map = {"eyebrow": ("brow",), "eyes": ("eye",), "mouth": ("lip", "mouth")}
    disabled_row_grps = {rg for dg in (preflight.get("disabled_groups") or []) for rg in disabled_grp_map.get(dg, ())}
    for spec in FACE_SLIDER_SPECS:
        sid, _, rgrp, _, tokens, fallbacks = spec
        rows_grouped[rgrp].append(spec)
        matched = _find_matching_bs_plugs(tokens, part_id_to_bs, row_group=rgrp, fallback_suffixes=fallbacks)
        if matched:
            spec_to_plugs[sid] = matched
            wired_bs_plugs.update(matched)
        elif rgrp not in disabled_row_grps:
            missing_core.append(sid)

    target_drivers: Dict[str, List[str]] = {}
    slider_map: Dict[str, str] = {}
    split_ctx = _init_bs_lr_split_context(bone_name_to_node)
    brow_down_plugs: Dict[str, List[str]] = {"L": [], "R": []}
    group_slider_out_plugs: Dict[str, List[str]] = {
        "eyebrow_L": [], "eyebrow_R": [],
        "eyes_L": [], "eyes_R": [],
        "mouth_L": [], "mouth_R": [],
    }

    # Build ADV ctrlBox 2D Joysticks (plus centered JOY_EyeAim & flanking SLD_EyeSize_L/R)
    j_bl, bl_px, bl_nx, bl_py, bl_ny = _create_2d_joystick(sanitize_maya_name(f"{prefix}_JOY_Brow_L"), "BROW_L", (-4.2, 8.8), 2.2, ctrl, 6)
    j_br, br_px, br_nx, br_py, br_ny = _create_2d_joystick(sanitize_maya_name(f"{prefix}_JOY_Brow_R"), "BROW_R", (4.2, 8.8), 2.2, ctrl, 13)
    j_el, el_px, el_nx, el_py, el_ny = _create_2d_joystick(sanitize_maya_name(f"{prefix}_JOY_Eye_L"), "EYE_L", (-4.2, 5.8), 2.2, ctrl, 6)
    j_er, er_px, er_nx, er_py, er_ny = _create_2d_joystick(sanitize_maya_name(f"{prefix}_JOY_Eye_R"), "EYE_R", (4.2, 5.8), 2.2, ctrl, 13)
    eye_aim_box = create_ctrlbox_2d_slider(sanitize_maya_name(f"{prefix}_JOY_EyeAim"), "EYE AIM", (0.0, 5.8), 2.6, ctrl, 17, mode="signed_xy")
    j_eye_aim = eye_aim_box["handle"]
    j_mood, mood_px, mood_nx, mood_py, mood_ny = _create_2d_joystick(sanitize_maya_name(f"{prefix}_JOY_Mood"), "MOOD (H/A/S/U)", (-5.8, -4.8), 5.2, ctrl, 17)
    j_mouth, mth_px, mth_nx, mth_py, mth_ny = _create_2d_joystick(sanitize_maya_name(f"{prefix}_JOY_Mouth"), "MOUTH", (4.2, -4.8), 5.2, ctrl, 20)

    gap_info = measure_eye_brow_gap(bone_name_to_node, geo_group, part_meta_map=eff_meta_map)
    eye_sz_map = wire_eye_size_sliders(
        prefix, ctrl, (-9.2, 5.8, 0.0), (9.2, 5.8, 0.0),
        bone_name_to_node, part_id_to_bs, gap_info, target_drivers,
    )
    slider_map.update(eye_sz_map)

    def _wire_spec_driver(spec_id: str, src_plug: str, grp_key: str, side: str = "B") -> None:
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
        if spec_id in ("Brow_Angry", "Brow_Sad"):
            for s_key in (("L", "R") if side == "B" else (side,)):
                brow_down_plugs.setdefault(s_key, []).append(src_plug)

    _wire_spec_driver("Brow_Surp", bl_py, "eyebrow", "L")
    _wire_spec_driver("Brow_Angry", bl_ny, "eyebrow", "L")
    _wire_spec_driver("Brow_Smug", bl_px, "eyebrow", "L")
    _wire_spec_driver("Brow_Sad", bl_nx, "eyebrow", "L")

    _wire_spec_driver("Brow_Surp", br_py, "eyebrow", "R")
    _wire_spec_driver("Brow_Angry", br_ny, "eyebrow", "R")
    _wire_spec_driver("Brow_Smug", br_px, "eyebrow", "R")
    _wire_spec_driver("Brow_Sad", br_nx, "eyebrow", "R")

    _wire_spec_driver("Blink_L", el_ny, "eyes", "L")
    _wire_spec_driver("Eye_Happy", el_py, "eyes", "L")
    _wire_spec_driver("Eye_Smile", el_px, "eyes", "L")
    _wire_spec_driver("Eye_Angry", el_nx, "eyes", "L")

    _wire_spec_driver("Blink_R", er_ny, "eyes", "R")
    _wire_spec_driver("Eye_Happy", er_py, "eyes", "R")
    _wire_spec_driver("Eye_Smile", er_px, "eyes", "R")
    _wire_spec_driver("Eye_Angry", er_nx, "eyes", "R")

    _wire_spec_driver("Eye_Smile", mood_px, "eyes", "B")
    _wire_spec_driver("Mouth_Smile", mood_px, "mouth", "B")
    _wire_spec_driver("Brow_Angry", mood_nx, "eyebrow", "B")
    _wire_spec_driver("Eye_Angry", mood_nx, "eyes", "B")
    _wire_spec_driver("Mouth_Angry", mood_nx, "mouth", "B")
    _wire_spec_driver("Brow_Surp", mood_py, "eyebrow", "B")
    _wire_spec_driver("Eye_Happy", mood_py, "eyes", "B")
    _wire_spec_driver("Mouth_Surp", mood_py, "mouth", "B")
    _wire_spec_driver("Brow_Sad", mood_ny, "eyebrow", "B")
    _wire_spec_driver("Eye_Sad", mood_ny, "eyes", "B")
    _wire_spec_driver("Mouth_Sad", mood_ny, "mouth", "B")

    _wire_spec_driver("Lip_A", mth_ny, "mouth", "B")
    _wire_spec_driver("Mouth_Kiss", mth_py, "mouth", "B")
    _wire_spec_driver("Mouth_Smile", mth_px, "mouth", "B")
    _wire_spec_driver("Mouth_Sad", mth_nx, "mouth", "B")

    slider_map["JOY_Brow_L"] = j_bl
    slider_map["JOY_Brow_R"] = j_br
    slider_map["JOY_Eye_L"] = j_el
    slider_map["JOY_Eye_R"] = j_er
    slider_map["JOY_EyeAim"] = j_eye_aim
    slider_map["JOY_Mood"] = j_mood
    slider_map["JOY_Mouth"] = j_mouth

    lip_specs = rows_grouped.get("lip", [])
    lip_cnt = len(lip_specs)
    lip_spacing = min(3.0, (board_w - 3.0) / max(1, lip_cnt))
    lip_start_x = -0.5 * (lip_cnt - 1) * lip_spacing
    for idx, (sid, lbl, _, col_idx, _, _) in enumerate(lip_specs):
        matched_plugs = spec_to_plugs.get(sid) or []
        if not matched_plugs:
            continue
        sld_name = sanitize_maya_name(f"{prefix}_SLD_{sid}")
        handle, out_plug = _create_viewport_slider(sld_name, lbl, (lip_start_x + idx * lip_spacing, -10.0, 0.0), ctrl, col_idx, rail_height=2.0)
        slider_map[sid] = handle
        group_slider_out_plugs["mouth_L"].append(out_plug)
        group_slider_out_plugs["mouth_R"].append(out_plug)
        for dst_plug in _get_sided_bs_plugs(matched_plugs, "B", split_ctx):
            target_drivers.setdefault(dst_plug, []).append(out_plug)

    mouth_specs = rows_grouped.get("mouth", [])
    m_cnt = len(mouth_specs)
    m_spacing = min(3.0, (board_w - 2.5) / max(1, m_cnt))
    m_start_x = -0.5 * (m_cnt - 1) * m_spacing
    mouth_tongue_out_plug: Optional[str] = None
    for idx, (sid, lbl, _, col_idx, _, _) in enumerate(mouth_specs):
        matched_plugs = spec_to_plugs.get(sid) or []
        if not matched_plugs:
            continue
        sld_name = sanitize_maya_name(f"{prefix}_SLD_{sid}")
        handle, out_plug = _create_viewport_slider(sld_name, lbl, (m_start_x + idx * m_spacing, -14.2, 0.0), ctrl, col_idx, rail_height=2.0)
        slider_map[sid] = handle
        group_slider_out_plugs["mouth_L"].append(out_plug)
        group_slider_out_plugs["mouth_R"].append(out_plug)
        for dst_plug in _get_sided_bs_plugs(matched_plugs, "B", split_ctx):
            target_drivers.setdefault(dst_plug, []).append(out_plug)
        if sid == "Mouth_Tongue":
            mouth_tongue_out_plug = out_plug

    tang_mesh = fx_meshes.get("tang")
    if tang_mesh and cmds.objExists(tang_mesh) and mouth_tongue_out_plug:
        tang_cnd = cmds.createNode("condition", name=sanitize_maya_name(f"{prefix}_tangAutoCnd"))
        cmds.setAttr(f"{tang_cnd}.operation", 2)
        cmds.setAttr(f"{tang_cnd}.secondTerm", 0.05)
        cmds.setAttr(f"{tang_cnd}.colorIfTrueR", 1.0)
        cmds.setAttr(f"{tang_cnd}.colorIfFalseR", 0.0)
        cmds.connectAttr(mouth_tongue_out_plug, f"{tang_cnd}.firstTerm", force=True)

        tang_or = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_tangVisOR"))
        cmds.connectAttr(f"{ctrl}.TongueVisible", f"{tang_or}.input1D[0]", force=True)
        cmds.connectAttr(f"{tang_cnd}.outColorR", f"{tang_or}.input1D[1]", force=True)

        tang_clp = cmds.createNode("clamp", name=sanitize_maya_name(f"{prefix}_tangVisClp"))
        cmds.setAttr(f"{tang_clp}.minR", 0.0)
        cmds.setAttr(f"{tang_clp}.maxR", 1.0)
        cmds.connectAttr(f"{tang_or}.output1D", f"{tang_clp}.inputR", force=True)
        cmds.connectAttr(f"{tang_clp}.outputR", f"{tang_mesh}.visibility", force=True)

    # --- 1.5 Build 15 Direct ON-FACE Pinyin Expression Controllers ---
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
        brow_down_plugs=brow_down_plugs,
    )

    def_fade_plugs: Dict[str, str] = {}
    def_fade_pmas: Dict[str, str] = {}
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
        def_fade_pmas[gkey] = pma_ov

    # --- 2. Wire Full Koikatsu Game Preset Patterns ---
    mesh_name_to_bs: Dict[str, Tuple[str, Dict[str, str]]] = {}
    for pid, val in part_id_to_bs.items():
        parts = pid.split("_", 2)
        if len(parts) == 3:
            mesh_name_to_bs[parts[2]] = val

    groups = [
        ("eyebrow", "EyebrowPattern", "眉毛预设", "EyebrowOpen", "眉毛开合", 1.0),
        ("eyes", "EyesPattern", "眼睛预设", "EyesOpen", "眼睛开合", 1.0),
        ("mouth", "MouthPattern", "嘴巴预设", "MouthOpen", "嘴巴开合", 0.0),
    ]

    dedup_stats = {"deduped": 0, "cross_prefix": 0}
    for key, ptn_attr, ptn_nice, open_attr, open_nice, default_open in groups:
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

        cmds.addAttr(ctrl, longName=ptn_attr, niceName=ptn_nice, attributeType="enum", enumName=":".join(enum_labels), defaultValue=0, keyable=True)
        cmds.addAttr(ctrl, longName=open_attr, niceName=open_nice, attributeType="double", min=0.0, max=1.0, defaultValue=default_open, keyable=True)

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

            allowed_prefix = {"eyebrow": ("mayuge", "brow"), "eyes": ("eye_",), "mouth": ("kuti_",)}.get(key, ())
            seen_tgts = set()

            for t in targets:
                pid = t.get("partId", "")
                mname = t.get("meshName", "")
                raw_cl = t.get("closeShape", "") or ""
                raw_op = t.get("openShape", "") or ""
                t_key = (pid, mname, raw_cl, raw_op)
                if t_key in seen_tgts:
                    dedup_stats["deduped"] += 1
                    continue
                seen_tgts.add(t_key)
                bs_entry = part_id_to_bs.get(pid) or mesh_name_to_bs.get(mname)
                if not bs_entry:
                    continue
                bs_node, name_map = bs_entry
                if allowed_prefix:
                    if raw_cl and not raw_cl.lower().startswith(allowed_prefix):
                        dedup_stats["cross_prefix"] += 1
                        raw_cl = ""
                    if raw_op and not raw_op.lower().startswith(allowed_prefix):
                        dedup_stats["cross_prefix"] += 1
                        raw_op = ""
                close_alias = name_map.get(raw_cl) if raw_cl else None
                open_alias = name_map.get(raw_op) if raw_op else None
                if close_alias:
                    wired_bs_plugs.add(f"{bs_node}.{close_alias}")
                if open_alias:
                    wired_bs_plugs.add(f"{bs_node}.{open_alias}")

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

    target_pmas: Dict[str, str] = {}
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
            target_pmas[dst_plug] = pma
            try:
                cmds.connectAttr(f"{clp}.outputR", dst_plug, force=True)
            except Exception:
                pass

    fallback_ctrl, ledger = build_mod_fallback_and_ledger(
        prefix=prefix,
        char_name=char_name,
        ctrl=ctrl,
        part_id_to_bs=part_id_to_bs,
        spec_to_plugs=spec_to_plugs,
        wired_bs_plugs=wired_bs_plugs,
        missing_core=missing_core,
        dedup_stats=dedup_stats,
        gap_info=gap_info,
        fallback_pos=(10.2, -14.2, 0.0),
        part_meta_map=eff_meta_map,
        preflight_info=preflight,
        root_group=root_group,
        extra_ledger_entries=preflight_entries,
    )

    if out_on_face is not None:
        out_on_face["group"] = on_face_grp
        out_on_face["ctrls"] = on_face_ctrls
        out_on_face["board_off"] = board_off
        out_on_face["def_fade_pmas"] = def_fade_pmas
        out_on_face["target_pmas"] = target_pmas
        out_on_face["spec_to_plugs"] = spec_to_plugs
        out_on_face["split_ctx"] = split_ctx
        out_on_face["face_ctrl"] = ctrl
        out_on_face["joy_eye_aim"] = j_eye_aim
        out_on_face["joy_eye_aim_half"] = eye_aim_box["half"]
        out_on_face["brow_down_plugs"] = brow_down_plugs
        out_on_face["eye_brow_gap"] = gap_info
        out_on_face["fallback_ctrl"] = fallback_ctrl
        out_on_face["bs_ledger"] = ledger
        out_on_face["fallback_ledger"] = ledger.get("fallback_ledger", [])

    if face_ctrl_layer and cmds.objExists(face_ctrl_layer):
        try:
            lyr_nodes = [ctrl] + list(slider_map.values()) + ([fallback_ctrl] if fallback_ctrl else [])
            cmds.editDisplayLayerMembers(face_ctrl_layer, lyr_nodes, noRecurse=True)
        except Exception:
            pass

    print(f"[KK_Maya] Commercial 3D Face GUI Board built: {len(slider_map)} draggable sliders/joysticks + full presets.")
    return ctrl, slider_map


def _append_bs_driver(dst_plug: str, src_plug: str, target_pmas: Dict[str, str]) -> None:
    """Safely add another additive driver onto an already-wired blendShape target."""
    if not cmds.objExists(dst_plug) or not cmds.objExists(src_plug):
        return
    pma = target_pmas.get(dst_plug)
    if pma and cmds.objExists(pma):
        next_i = len(cmds.getAttr(f"{pma}.input1D", multiIndices=True) or [])
        cmds.connectAttr(src_plug, f"{pma}.input1D[{next_i}]", force=True)
        return
    existing = cmds.listConnections(dst_plug, s=True, d=False, plugs=True) or []
    safe = sanitize_maya_name(dst_plug.replace(".", "_"))
    pma = cmds.createNode("plusMinusAverage", name=f"{safe}_fleshySum")
    slot = 0
    if existing:
        cmds.connectAttr(existing[0], f"{pma}.input1D[{slot}]", force=True)
        slot += 1
    cmds.connectAttr(src_plug, f"{pma}.input1D[{slot}]", force=True)
    clp = cmds.createNode("clamp", name=f"{safe}_fleshyClp")
    cmds.setAttr(f"{clp}.minR", 0.0)
    cmds.setAttr(f"{clp}.maxR", 1.0)
    cmds.connectAttr(f"{pma}.output1D", f"{clp}.inputR", force=True)
    cmds.connectAttr(f"{clp}.outputR", dst_plug, force=True)
    target_pmas[dst_plug] = pma


def wire_fleshy_eyes(
    prefix: str,
    bone_name_to_node: Optional[Dict[str, str]],
    rig_main: Optional[str],
    rig_type: str,
    face_info: Optional[dict],
) -> Optional[str]:
    """Add pure-DG Fleshy Eyes (`EyelidFollow` 0..1, default 0.35) onto EyeAim controller."""
    if not face_info:
        return None
    bmap = bone_name_to_node or {}
    head_j = bmap.get("cf_j_head") or bmap.get("cm_j_head")
    if not head_j or not cmds.objExists(head_j):
        return None

    aim_ctrl = None
    if rig_main and ":" in rig_main:
        adv_ns = rig_main.split("|")[-1].rsplit(":", 1)[0]
        if cmds.objExists(f"{adv_ns}:AimEye_M"):
            aim_ctrl = f"{adv_ns}:AimEye_M"
    if not aim_ctrl:
        hits = cmds.ls(f"*|{sanitize_maya_name(f'{prefix}_CTRL_EyeAim')}", type="transform", long=True) or []
        if hits:
            aim_ctrl = hits[0]
    if not aim_ctrl or not cmds.objExists(aim_ctrl):
        return None

    if not cmds.attributeQuery("EyelidFollow", node=aim_ctrl, exists=True):
        cmds.addAttr(aim_ctrl, longName="EyelidFollow", niceName="眼皮跟随", attributeType="double", min=0.0, max=1.0, defaultValue=0.35, keyable=True)

    # Compute head-local vertical displacement of aim_ctrl relative to its rest pose
    mm_rel = cmds.createNode("multMatrix", name=sanitize_maya_name(f"{prefix}_fleshyEyeMM"))
    cmds.connectAttr(f"{aim_ctrl}.worldMatrix[0]", f"{mm_rel}.matrixIn[0]", force=True)
    cmds.connectAttr(f"{head_j}.worldInverseMatrix[0]", f"{mm_rel}.matrixIn[1]", force=True)
    dm_rel = cmds.createNode("decomposeMatrix", name=sanitize_maya_name(f"{prefix}_fleshyEyeDM"))
    cmds.connectAttr(f"{mm_rel}.matrixSum", f"{dm_rel}.inputMatrix", force=True)
    rest_y = float(cmds.getAttr(f"{dm_rel}.outputTranslateY"))

    pma_dy = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_fleshyEyeDY"))
    cmds.setAttr(f"{pma_dy}.operation", 2)  # Subtract
    cmds.connectAttr(f"{dm_rel}.outputTranslateY", f"{pma_dy}.input1D[0]", force=True)
    cmds.setAttr(f"{pma_dy}.input1D[1]", rest_y)

    from .face_adv_panel import create_remap_driver, wire_panel_eye_aim_and_anticlip

    # Downward gaze (dy < 0) -> Blink_L/R; Upward gaze (dy > 0) -> Eye_Happy (via remapValue)
    sr_dn_out = create_remap_driver(f"{pma_dy}.output1D", -18.0, 0.0, 0.75, 0.0, f"{prefix}_fleshyDnRV")
    sr_up_out = create_remap_driver(f"{pma_dy}.output1D", 0.0, 18.0, 0.0, 0.40, f"{prefix}_fleshyUpRV")

    md_follow = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_fleshyFollowMD"))
    cmds.connectAttr(sr_dn_out, f"{md_follow}.input1X", force=True)
    cmds.connectAttr(sr_up_out, f"{md_follow}.input1Y", force=True)
    cmds.connectAttr(f"{aim_ctrl}.EyelidFollow", f"{md_follow}.input2X", force=True)
    cmds.connectAttr(f"{aim_ctrl}.EyelidFollow", f"{md_follow}.input2Y", force=True)

    spec_to_plugs = face_info.get("spec_to_plugs") or {}
    split_ctx = face_info.get("split_ctx")
    target_pmas = face_info.get("target_pmas") or {}
    def_fade_pmas = face_info.get("def_fade_pmas") or {}

    if split_ctx is not None:
        for spec_id, side, src_p in (
            ("Blink_L", "L", f"{md_follow}.outputX"),
            ("Blink_R", "R", f"{md_follow}.outputX"),
        ):
            for dp in _get_sided_bs_plugs(spec_to_plugs.get(spec_id) or [], side, split_ctx):
                _append_bs_driver(dp, src_p, target_pmas)
            pma_ov = def_fade_pmas.get(f"eyes_{side}")
            if pma_ov and cmds.objExists(pma_ov):
                ni = len(cmds.getAttr(f"{pma_ov}.input1D", multiIndices=True) or [])
                cmds.connectAttr(src_p, f"{pma_ov}.input1D[{ni}]", force=True)

        eye_happy_by_side = {
            "L": _get_sided_bs_plugs(spec_to_plugs.get("Eye_Happy") or [], "L", split_ctx),
            "R": _get_sided_bs_plugs(spec_to_plugs.get("Eye_Happy") or [], "R", split_ctx),
        }
        face_ctrl_node = face_info.get("face_ctrl") or ""
        if face_ctrl_node and cmds.objExists(face_ctrl_node):
            wire_panel_eye_aim_and_anticlip(
                prefix=prefix,
                face_ctrl=face_ctrl_node,
                joy_eye_aim=face_info.get("joy_eye_aim"),
                joy_half=float(face_info.get("joy_eye_aim_half") or 1.3),
                aim_ctrl=aim_ctrl,
                gap_info=face_info.get("eye_brow_gap") or {"L": 3.5, "R": 3.5, "ratio_L": 1.0, "ratio_R": 1.0},
                brow_down_plugs=face_info.get("brow_down_plugs") or {"L": [], "R": []},
                fleshy_up_plug=f"{md_follow}.outputY",
                eye_happy_plugs_by_side=eye_happy_by_side,
                target_pmas=target_pmas,
                append_fn=_append_bs_driver,
            )

    return aim_ctrl


def proxy_material_expr_attrs(
    prefix: str,
    face_ctrl: Optional[str],
    intimate_ctrl: Optional[str] = None,
) -> None:
    """Proxy per-character `skinParams` & `eyeParams` onto CTRL_Face (and Blush/Sweat onto CTRL_Intimate)."""
    net_nodes = cmds.ls(type="network") or []
    skin_nodes = [n for n in net_nodes if n.startswith(f"{prefix}_") and n.endswith("_skinParams")]
    eye_nodes = [n for n in net_nodes if n.startswith(f"{prefix}_") and n.endswith("_eyeParams")]

    if face_ctrl and cmds.objExists(face_ctrl):
        for attr, nice_n, mn, mx, dv, nodes in (
            ("BlushIntensity", "脸红强度", 0.0, 1.0, 0.0, skin_nodes),
            ("SweatGloss", "汗湿油光", 0.0, 1.0, 0.0, skin_nodes),
            ("EyeHighlightOpacity", "眼神光透明度", 0.0, 1.0, 1.0, eye_nodes),
            ("EyeHighlightOffsetU", "眼神光偏移U", -0.5, 0.5, 0.0, eye_nodes),
            ("EyeHighlightOffsetV", "眼神光偏移V", -0.5, 0.5, 0.0, eye_nodes),
        ):
            if not nodes:
                continue
            # Preserve face blush default if hohoAkaRate was non-zero
            eff_dv = dv
            if attr == "BlushIntensity":
                for sn in nodes:
                    if "face" in sn.lower() and cmds.attributeQuery(attr, node=sn, exists=True):
                        eff_dv = float(cmds.getAttr(f"{sn}.{attr}"))
                        break
            if not cmds.attributeQuery(attr, node=face_ctrl, exists=True):
                cmds.addAttr(face_ctrl, longName=attr, niceName=nice_n, attributeType="double", min=mn, max=mx, defaultValue=eff_dv, keyable=True)
            for nd in nodes:
                if cmds.attributeQuery(attr, node=nd, exists=True):
                    cmds.connectAttr(f"{face_ctrl}.{attr}", f"{nd}.{attr}", force=True)

    if intimate_ctrl and cmds.objExists(intimate_ctrl) and skin_nodes:
        for attr, nice_n in (("BlushIntensity", "脸红强度"), ("SweatGloss", "汗湿油光")):
            if face_ctrl and cmds.objExists(f"{face_ctrl}.{attr}"):
                try:
                    if not cmds.attributeQuery(attr, node=intimate_ctrl, exists=True):
                        cmds.addAttr(intimate_ctrl, longName=attr, niceName=nice_n, proxy=f"{face_ctrl}.{attr}")
                except Exception:
                    pass
