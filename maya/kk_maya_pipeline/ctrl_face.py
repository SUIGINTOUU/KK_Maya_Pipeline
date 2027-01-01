"""Commercial 3D Viewport Face GUI Board, 15 On-Face Pinyin Controls, Fleshy Eyes & Material Expr Proxies."""
from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional, Tuple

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


def _is_builtin_face_tongue_plug(dst_plug: str) -> bool:
    low = dst_plug.lower()
    if "o_tang" in low or "kuti_sita" in low:
        return False
    return any(tok in low for tok in ("pero", "tongue", "_name_op", "_name02_op"))


def _find_mesh_skin_and_bs(mesh_tr: str) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    if not mesh_tr or not cmds.objExists(mesh_tr):
        return None, None, None
    if cmds.nodeType(mesh_tr) == "mesh":
        shp = mesh_tr
    else:
        shps = [
            s for s in (cmds.listRelatives(mesh_tr, shapes=True, type="mesh", fullPath=True) or [])
            if not cmds.getAttr(f"{s}.intermediateObject")
        ]
        shp = shps[0] if shps else None
    if not shp:
        return None, None, None
    skin_n: Optional[str] = None
    bs_n: Optional[str] = None
    for h in cmds.listHistory(shp, pruneDagObjects=True) or []:
        nt = cmds.nodeType(h)
        if nt == "skinCluster" and skin_n is None:
            skin_n = h
        elif nt == "blendShape" and bs_n is None:
            bs_n = h
    return shp, skin_n, bs_n


def _find_tang_mesh(fx_meshes: Optional[Dict[str, str]], geo_group: Optional[str]) -> Optional[str]:
    cand = (fx_meshes or {}).get("tang")
    if cand and cmds.objExists(cand) and cmds.nodeType(cand) != "joint":
        return cand
    if geo_group and cmds.objExists(geo_group):
        for shp in cmds.listRelatives(geo_group, allDescendents=True, type="mesh", fullPath=True) or []:
            if cmds.getAttr(f"{shp}.intermediateObject"):
                continue
            par = cmds.listRelatives(shp, parent=True, fullPath=True)
            if not par:
                continue
            low = par[0].split("|")[-1].split(":")[-1].lower()
            if "o_tang" in low:
                return par[0]
    return None


def _resolve_primary_tang_chain(
    bone_name_to_node: Optional[Dict[str, str]],
    root_group: Optional[str],
    head_joint: Optional[str] = None,
    tang_mesh: Optional[str] = None,
) -> List[str]:
    """Resolve lowercase/uppercase `cf_j_tang_01..05` excluding duplicate `p_tang2` branch."""
    pat = re.compile(r"^(?:c[fm]_j_)?tang_0?([1-5])$")
    cands: List[str] = []
    seen_fp: set = set()

    def _add_jnt(j: str) -> None:
        if not j or not cmds.objExists(j) or cmds.nodeType(j) != "joint":
            return
        fp_hits = cmds.ls(j, long=True) or []
        if not fp_hits:
            return
        fp = fp_hits[0]
        if fp not in seen_fp:
            seen_fp.add(fp)
            cands.append(fp)

    for scope in (head_joint, root_group):
        if scope and cmds.objExists(scope):
            for j in cmds.listRelatives(scope, allDescendents=True, type="joint", fullPath=True) or []:
                _add_jnt(j)
    for j in (bone_name_to_node or {}).values():
        _add_jnt(j)

    skin_infs: set = set()
    if tang_mesh and cmds.objExists(tang_mesh):
        _, skin_n, _ = _find_mesh_skin_and_bs(tang_mesh)
        if skin_n:
            for inf in cmds.skinCluster(skin_n, q=True, influence=True) or []:
                for fp in cmds.ls(inf, long=True) or []:
                    skin_infs.add(fp)

    head_fp = ""
    if head_joint and cmds.objExists(head_joint):
        h_hits = cmds.ls(head_joint, long=True) or []
        head_fp = h_hits[0] if h_hits else ""

    by_idx: Dict[int, List[str]] = {}
    for fp in cands:
        segs = [s.split(":")[-1].lower() for s in fp.split("|") if s]
        if "p_tang2" in segs:
            continue
        m = pat.match(segs[-1])
        if not m:
            continue
        idx = int(m.group(1))
        by_idx.setdefault(idx, []).append(fp)

    ordered: List[str] = []
    for idx in sorted(by_idx.keys()):
        group = by_idx[idx]
        group.sort(key=lambda fp: (
            0 if fp in skin_infs else 1,
            0 if (head_fp and fp.startswith(head_fp + "|")) else 1,
            fp.count("|"),
            len(fp),
        ))
        ordered.append(group[0])
    return ordered


def _compress_vtx_components(mesh_tr: str, vtx_indices: List[int]) -> List[str]:
    if not vtx_indices:
        return []
    uniq = sorted(set(int(i) for i in vtx_indices if int(i) >= 0))
    if not uniq:
        return []
    comps: List[str] = []
    start = prev = uniq[0]
    for idx in uniq[1:]:
        if idx == prev + 1:
            prev = idx
        else:
            comps.append(f"{mesh_tr}.vtx[{start}]" if start == prev else f"{mesh_tr}.vtx[{start}:{prev}]")
            start = prev = idx
    comps.append(f"{mesh_tr}.vtx[{start}]" if start == prev else f"{mesh_tr}.vtx[{start}:{prev}]")
    return comps


def _place_deformer_post_bs_pre_skin(mesh_tr: str, deformer_node: str) -> None:
    """Reorder deformer stack so evaluation is `orig -> blendShape -> deformer_node -> skinCluster`."""
    shp, skin_n, bs_n = _find_mesh_skin_and_bs(mesh_tr)
    if not shp or not cmds.objExists(deformer_node):
        return
    if bs_n:
        try:
            hist = cmds.listHistory(shp, pruneDagObjects=True) or []
            if deformer_node in hist and bs_n in hist and hist.index(bs_n) < hist.index(deformer_node):
                cmds.reorderDeformers(deformer_node, bs_n, mesh_tr)
        except Exception:
            pass
    if skin_n:
        try:
            cmds.reorderDeformers(skin_n, deformer_node, mesh_tr)
            hist = cmds.listHistory(shp, pruneDagObjects=True) or []
            if deformer_node in hist and skin_n in hist and hist.index(deformer_node) < hist.index(skin_n):
                cmds.reorderDeformers(deformer_node, skin_n, mesh_tr)
        except Exception:
            pass


_ORAL_TAG_ATTR = "kkOralRigTag"


def _tag_oral_node(node: Optional[str], prefix: str) -> None:
    if not node or not cmds.objExists(node):
        return
    try:
        if not cmds.attributeQuery(_ORAL_TAG_ATTR, node=node, exists=True):
            cmds.addAttr(node, longName=_ORAL_TAG_ATTR, dataType="string", keyable=False)
        cmds.setAttr(f"{node}.{_ORAL_TAG_ATTR}", sanitize_maya_name(prefix or "KK"), type="string")
    except Exception:
        pass


def cleanup_oral_and_tongue_rig(prefix: str) -> int:
    """Remove all nodes created by oral/teeth/tongue rigging for `prefix`, keeping base BS/skin intact."""
    clean_p = sanitize_maya_name(prefix or "KK")
    tagged = [
        n for n in cmds.ls(f"*.{_ORAL_TAG_ATTR}", objectsOnly=True, long=True) or []
        if cmds.objExists(n) and str(cmds.getAttr(f"{n}.{_ORAL_TAG_ATTR}") or "") == clean_p
    ]
    if not tagged:
        return 0
    # Rescue Shetou_CTRL back under Shetou_CTRL_OFF before deleting Shetou_CTRL_EXT.
    rescued = False
    for n in list(tagged):
        if cmds.objExists(n) and n.split("|")[-1].split(":")[-1].endswith("_Shetou_CTRL_EXT"):
            pars = cmds.listRelatives(n, parent=True, fullPath=True) or []
            if pars:
                for ch in cmds.listRelatives(n, children=True, type="transform", fullPath=True) or []:
                    if ch.split("|")[-1].split(":")[-1].endswith("_Shetou_CTRL"):
                        try:
                            cmds.parent(ch, pars[0])
                            rescued = True
                        except Exception:
                            pass
    if rescued:
        tagged = [
            n for n in cmds.ls(f"*.{_ORAL_TAG_ATTR}", objectsOnly=True, long=True) or []
            if cmds.objExists(n) and str(cmds.getAttr(f"{n}.{_ORAL_TAG_ATTR}") or "") == clean_p
        ]

    def _del_key(node: str) -> Tuple[int, int]:
        nt = cmds.nodeType(node)
        if "Constraint" in nt:
            return (0, 0)
        if "dagNode" not in (cmds.nodeType(node, inherited=True) or []):
            return (1, 0)
        return (2, -node.count("|"))

    tagged.sort(key=_del_key)
    removed = 0
    for n in tagged:
        if cmds.objExists(n):
            try:
                cmds.delete(n)
                removed += 1
            except Exception:
                pass
    return removed


def _smoothstep(edge0: float, edge1: float, x: float) -> float:
    u = max(0.0, min(1.0, (x - edge0) / max(1e-6, edge1 - edge0)))
    return u * u * (3.0 - 2.0 * u)


def _enforce_deformer_order(mesh_tr: str, ordered_eval_nodes: List[str]) -> None:
    """Enforce evaluation order `orig -> blendShape -> ordered_eval_nodes[0] -> ... -> [-1] -> skinCluster`."""
    shp, skin_n, bs_n = _find_mesh_skin_and_bs(mesh_tr)
    if not shp:
        return
    nodes = [n for n in ordered_eval_nodes if n and cmds.objExists(n)]
    for n in nodes:
        _place_deformer_post_bs_pre_skin(mesh_tr, n)
    if len(nodes) < 2:
        return

    # listHistory returns downstream (closest to output shape) at SMALLER indices.
    def _ensure_after(upstream: str, downstream: str) -> None:
        hist = cmds.listHistory(shp, pruneDagObjects=True) or []
        if upstream not in hist or downstream not in hist:
            return
        if hist.index(downstream) < hist.index(upstream):
            return
        for a, b in ((downstream, upstream), (upstream, downstream)):
            try:
                cmds.reorderDeformers(a, b, mesh_tr)
            except Exception:
                continue
            hist = cmds.listHistory(shp, pruneDagObjects=True) or []
            if upstream in hist and downstream in hist and hist.index(downstream) < hist.index(upstream):
                return

    for _pass in range(2):
        if bs_n:
            _ensure_after(bs_n, nodes[0])
        for i in range(len(nodes) - 1):
            _ensure_after(nodes[i], nodes[i + 1])
        if skin_n:
            _ensure_after(nodes[-1], skin_n)


def _create_post_bs_cluster(
    prefix: str,
    tag: str,
    mesh_tr: str,
    vtx_indices: List[int],
    deformer_root: str,
    ctrl: Optional[str] = None,
    pivot_pos: Optional[Tuple[float, float, float]] = None,
    vtx_weights: Optional[Dict[int, float]] = None,
    tag_prefix: str = "",
) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    """Create a post-BS, pre-skin relative cluster centered at `pivot_pos` (or vertex centroid) BEFORE bindState."""
    if vtx_weights is not None:
        eff_indices = [int(vi) for vi, w in vtx_weights.items() if float(w) > 1e-4]
    else:
        eff_indices = list(vtx_indices)
    comps = _compress_vtx_components(mesh_tr, eff_indices)
    if not comps:
        return None, None, None
    shp, _, _ = _find_mesh_skin_and_bs(mesh_tr)
    if not shp:
        return None, None, None
    sel = om2.MSelectionList(); sel.add(shp)
    pts = om2.MFnMesh(sel.getDagPath(0)).getPoints(om2.MSpace.kWorld)
    valid = [i for i in set(eff_indices) if 0 <= i < len(pts)]
    if not valid:
        return None, None, None
    if pivot_pos is not None:
        cx, cy, cz = float(pivot_pos[0]), float(pivot_pos[1]), float(pivot_pos[2])
    else:
        cx = sum(float(pts[i].x) for i in valid) / len(valid)
        cy = sum(float(pts[i].y) for i in valid) / len(valid)
        cz = sum(float(pts[i].z) for i in valid) / len(valid)

    off = cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_{tag}_CL_OFF"), parent=deformer_root)
    cmds.xform(off, ws=True, t=(cx, cy, cz), ro=(0.0, 0.0, 0.0))
    drv = cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_{tag}_CL_DRV"), parent=off)
    cmds.setAttr(f"{drv}.translate", 0.0, 0.0, 0.0)
    cmds.setAttr(f"{drv}.rotate", 0.0, 0.0, 0.0)
    cmds.setAttr(f"{drv}.scale", 1.0, 1.0, 1.0)
    cmds.select(clear=True)
    cl_node, _ = cmds.cluster(
        comps,
        name=sanitize_maya_name(f"{prefix}_{tag}_CL"),
        relative=False,
        weightedNode=(drv, drv),
        bindState=True,
    )
    cmds.select(clear=True)
    if vtx_weights is not None:
        for vi in valid:
            w = max(0.0, min(1.0, float(vtx_weights.get(vi, 0.0))))
            try:
                cmds.setAttr(f"{cl_node}.weightList[0].weights[{vi}]", w)
            except Exception:
                pass
    _place_deformer_post_bs_pre_skin(mesh_tr, cl_node)
    if ctrl and cmds.objExists(ctrl):
        cmds.connectAttr(f"{ctrl}.translate", f"{drv}.translate", force=True)
        cmds.connectAttr(f"{ctrl}.rotate", f"{drv}.rotate", force=True)
        cmds.connectAttr(f"{ctrl}.scale", f"{drv}.scale", force=True)
    if tag_prefix:
        for nd in (off, drv, cl_node):
            _tag_oral_node(nd, tag_prefix)
    return cl_node, off, drv


def _mesh_shells(mesh_tr: str) -> Tuple[List[Tuple[float, float, float]], List[List[int]]]:
    shp, _, _ = _find_mesh_skin_and_bs(mesh_tr)
    if not shp:
        return [], []
    sel = om2.MSelectionList(); sel.add(shp)
    fn = om2.MFnMesh(sel.getDagPath(0))
    mpts = fn.getPoints(om2.MSpace.kWorld)
    pts = [(float(p.x), float(p.y), float(p.z)) for p in mpts]
    n = len(pts)
    if n == 0:
        return [], []
    parent = list(range(n))

    def _find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for fi in range(fn.numPolygons):
        fvs = fn.getPolygonVertices(fi)
        if not fvs:
            continue
        r0 = _find(int(fvs[0]))
        for v in fvs[1:]:
            rv = _find(int(v))
            if rv != r0:
                parent[rv] = r0

    comps: Dict[int, List[int]] = {}
    for i in range(n):
        comps.setdefault(_find(i), []).append(i)
    shells = sorted(comps.values(), key=len, reverse=True)
    return pts, shells


def _read_bs_deltas(mesh_tr: str, token_substrings: Tuple[str, ...]) -> Dict[int, Tuple[float, float, float]]:
    _, _, bs_node = _find_mesh_skin_and_bs(mesh_tr)
    if not bs_node:
        return {}
    pairs = cmds.aliasAttr(bs_node, q=True) or []
    best_idx: Optional[int] = None
    best_rank = 999
    for i in range(0, len(pairs) - 1, 2):
        al, wt = pairs[i], pairs[i + 1]
        if not (wt.startswith("weight[") and wt.endswith("]")):
            continue
        low = al.lower()
        if low.endswith("_kk_l") or low.endswith("_kk_r"):
            continue
        for rank, tok in enumerate(token_substrings):
            if tok in low and rank < best_rank:
                best_rank = rank
                best_idx = int(wt[7:-1])
                break
    if best_idx is None:
        return {}
    item_plug = f"{bs_node}.inputTarget[0].inputTargetGroup[{best_idx}].inputTargetItem[6000]"
    try:
        raw_comps = cmds.getAttr(f"{item_plug}.inputComponentsTarget") or []
        raw_pts = cmds.getAttr(f"{item_plug}.inputPointsTarget") or []
    except Exception:
        return {}
    v_ids = _expand_vtx_components(raw_comps)
    if not v_ids or len(v_ids) != len(raw_pts):
        return {}
    return {vi: (float(pt[0]), float(pt[1]), float(pt[2])) for vi, pt in zip(v_ids, raw_pts)}


def _classify_oral_and_teeth_verts(
    geo_group: Optional[str],
    bone_name_to_node: Optional[Dict[str, str]],
    part_id_to_bs: Dict[str, Tuple[str, Dict[str, str]]],
    anchors: Dict[str, Tuple[float, float, float]],
    tang_chain: List[str],
) -> Dict[str, Any]:
    """Auto-classify upper teeth, lower teeth, and oral cavity shells for vanilla or merged Mod heads."""
    bmap = bone_name_to_node or {}
    fs, eye_sep, _ = anchors["f_scale"]
    eye_y = 0.5 * (anchors["eye_l"][1] + anchors["eye_r"][1])

    def _bpos_opt(*names: str) -> Optional[Tuple[float, float, float]]:
        for n in names:
            j = bmap.get(n)
            if j and cmds.objExists(j):
                p = cmds.xform(j, q=True, ws=True, t=True)
                return (float(p[0]), float(p[1]), float(p[2]))
        return None

    eye_l_j = _bpos_opt("cf_J_hitomi_tx_L", "cm_J_hitomi_tx_L", "cf_J_Eye_rz_L", "cm_J_Eye_rz_L")
    eye_r_j = _bpos_opt("cf_J_hitomi_tx_R", "cm_J_hitomi_tx_R", "cf_J_Eye_rz_R", "cm_J_Eye_rz_R")
    eye_z = 0.5 * (eye_l_j[2] + eye_r_j[2]) if (eye_l_j and eye_r_j) else (anchors["mouth"][2] - 4.0 * fs)
    mc_pos = _bpos_opt("cf_J_MouthCavity", "cm_J_MouthCavity", "cf_J_MouthBase_rx", "cm_J_MouthBase_rx", "cf_J_MouthMove", "cm_J_MouthMove")
    if not mc_pos and tang_chain:
        tp = cmds.xform(tang_chain[0], q=True, ws=True, t=True)
        mc_pos = (float(tp[0]), float(tp[1]), float(tp[2]))
    if not mc_pos:
        mc_pos = (anchors["mouth"][0], anchors["mouth"][1], eye_z)
    mc_x, mc_y, mc_z = mc_pos

    mesh_trs: List[str] = []
    if geo_group and cmds.objExists(geo_group):
        for shp in cmds.listRelatives(geo_group, allDescendents=True, type="mesh", fullPath=True) or []:
            if cmds.getAttr(f"{shp}.intermediateObject"):
                continue
            par = cmds.listRelatives(shp, parent=True, fullPath=True)
            if par and par[0] not in mesh_trs:
                mesh_trs.append(par[0])

    tooth_mesh = next((m for m in mesh_trs if any(k in m.split("|")[-1].split(":")[-1].lower() for k in ("o_tooth", "cf_o_tooth", "cm_o_tooth", "tooth", "teeth")) and "o_tang" not in m.lower() and "o_face" not in m.lower()), None)
    oral_mesh = next((m for m in mesh_trs if any(k in m.split("|")[-1].split(":")[-1].lower() for k in ("o_mouth", "mouth_inner", "oral")) and "o_tang" not in m.lower() and "o_face" not in m.lower()), None)
    face_mesh = next((m for m in mesh_trs if any(k in m.split("|")[-1].split(":")[-1].lower() for k in ("cf_o_face", "cm_o_face", "o_face"))), None)
    if not face_mesh:
        for _, (bs_n, nmap) in part_id_to_bs.items():
            if any("kuti_face" in rn.lower() for rn in nmap):
                geoms = cmds.blendShape(bs_n, q=True, geometry=True) or []
                if geoms:
                    par = cmds.listRelatives(geoms[0], parent=True, fullPath=True)
                    face_mesh = par[0] if par else geoms[0]
                    break

    result: Dict[str, Any] = {
        "mode": "standalone_tooth" if tooth_mesh else ("merged_face" if face_mesh else "none"),
        "upper_mesh": None, "upper_verts": [],
        "lower_mesh": None, "lower_verts": [],
        "oral_mesh": None, "oral_verts": [],
        "oral_bone": bmap.get("cf_J_MouthCavity") or bmap.get("cm_J_MouthCavity"),
        "builtin_tongue_shell_verts": [],
    }

    def _probe_deep_oral_in_face() -> List[int]:
        if not face_mesh:
            return []
        f_pts, f_shells = _mesh_shells(face_mesh)
        if len(f_shells) <= 1:
            return []
        pero_d = _read_bs_deltas(face_mesh, ("_pero_cl", "_name_op", "tongue"))
        oral_cands: List[Tuple[List[int], float, float, float]] = []
        for sh in f_shells[1:]:
            if len(sh) < 6:
                continue
            xs = [f_pts[i][0] for i in sh]; ys = [f_pts[i][1] for i in sh]; zs = [f_pts[i][2] for i in sh]
            cx, cy, cz = sum(xs) / len(sh), sum(ys) / len(sh), sum(zs) / len(sh)
            if abs(cx - mc_x) > 0.72 * eye_sep or cy > eye_y - 0.35 * eye_sep or cy < mc_y - 0.78 * eye_sep or cz < mc_z - 1.25 * eye_sep:
                continue
            if (max(xs) - min(xs)) > 0.85 * eye_sep:
                continue
            if pero_d:
                max_p = max((abs(pero_d[i][0]) + abs(pero_d[i][1]) + abs(pero_d[i][2]) for i in sh if i in pero_d), default=0.0)
                if max_p > 0.55 * fs:
                    continue
            oral_cands.append((sh, max(zs) - min(zs), min(zs), max(ys) - min(ys)))
        if not oral_cands:
            return []
        z_mins = sorted(c[2] for c in oral_cands)
        z_med = z_mins[len(z_mins) // 2]
        out_v: List[int] = []
        for sh, z_sp, z_mn, y_sp in oral_cands:
            if z_sp > 0.35 * eye_sep or (z_mn < z_med - 0.25 * eye_sep and y_sp > 0.20 * eye_sep):
                out_v.extend(sh)
        return out_v

    if tooth_mesh:
        pts, shells = _mesh_shells(tooth_mesh)
        a_deltas = _read_bs_deltas(tooth_mesh, ("_a_l_op", "_o_l_op", "jawopen"))
        if shells:
            if len(shells) == 1:
                ys = [pts[i][1] for i in shells[0]]
                mid_y = 0.5 * (min(ys) + max(ys))
                if a_deltas and any(a_deltas.get(i, (0, 0, 0))[1] <= -0.15 * fs for i in shells[0]):
                    up = [i for i in shells[0] if a_deltas.get(i, (0, 0, 0))[1] > -0.15 * fs]
                    lo = [i for i in shells[0] if a_deltas.get(i, (0, 0, 0))[1] <= -0.15 * fs]
                else:
                    up = [i for i in shells[0] if pts[i][1] >= mid_y]
                    lo = [i for i in shells[0] if pts[i][1] < mid_y]
            else:
                sh_info = []
                for sh in shells:
                    cy = sum(pts[i][1] for i in sh) / len(sh)
                    dy = sum(a_deltas.get(i, (0.0, 0.0, 0.0))[1] for i in sh) / len(sh)
                    sh_info.append((sh, cy, dy))
                use_bs = bool(a_deltas) and any(d <= -0.15 * fs for _, _, d in sh_info) and any(d > -0.15 * fs for _, _, d in sh_info)
                mid_y = 0.5 * (min(c for _, c, _ in sh_info) + max(c for _, c, _ in sh_info))
                up, lo = [], []
                for sh, cy, dy in sh_info:
                    (lo if (dy <= -0.15 * fs if use_bs else cy < mid_y) else up).extend(sh)
            result["upper_mesh"], result["upper_verts"] = tooth_mesh, up
            result["lower_mesh"], result["lower_verts"] = tooth_mesh, lo
        if oral_mesh:
            _, o_shells = _mesh_shells(oral_mesh)
            result["oral_mesh"] = oral_mesh
            result["oral_verts"] = [i for sh in o_shells for i in sh]
        else:
            ov = _probe_deep_oral_in_face()
            if ov and face_mesh:
                result["oral_mesh"], result["oral_verts"] = face_mesh, ov
        return result

    if face_mesh:
        f_pts, f_shells = _mesh_shells(face_mesh)
        if len(f_shells) > 1:
            a_deltas = _read_bs_deltas(face_mesh, ("_a_l_op", "_o_l_op", "jawopen"))
            pero_deltas = _read_bs_deltas(face_mesh, ("_pero_cl", "_name_op", "tongue"))
            cands = []
            for sh in f_shells[1:]:
                if len(sh) < 6:
                    continue
                xs = [f_pts[i][0] for i in sh]; ys = [f_pts[i][1] for i in sh]; zs = [f_pts[i][2] for i in sh]
                cx, cy, cz = sum(xs) / len(sh), sum(ys) / len(sh), sum(zs) / len(sh)
                if abs(cx - mc_x) > 0.72 * eye_sep or (max(xs) - min(xs)) > 0.85 * eye_sep:
                    continue
                if cy > eye_y - 0.35 * eye_sep or cy < mc_y - 0.78 * eye_sep:
                    continue
                if cz < mc_z - 1.25 * eye_sep:
                    continue
                if pero_deltas:
                    max_p = max((abs(pero_deltas[i][0]) + abs(pero_deltas[i][1]) + abs(pero_deltas[i][2]) for i in sh if i in pero_deltas), default=0.0)
                    if max_p > 0.55 * fs:
                        result["builtin_tongue_shell_verts"].extend(sh)
                        continue
                avg_dy = sum(a_deltas.get(i, (0.0, 0.0, 0.0))[1] for i in sh) / len(sh)
                cands.append((sh, cy, avg_dy, max(zs) - min(zs), min(zs), max(ys) - min(ys)))
            if cands:
                z_mins = sorted(c[4] for c in cands)
                z_med = z_mins[len(z_mins) // 2]
                oral_v: List[int] = []
                teeth_cands = []
                for item in cands:
                    sh, cy, avg_dy, z_sp, z_mn, y_sp = item
                    if z_sp > 0.35 * eye_sep or (z_mn < z_med - 0.25 * eye_sep and y_sp > 0.20 * eye_sep):
                        oral_v.extend(sh)
                    else:
                        teeth_cands.append(item)
                if oral_v:
                    result["oral_mesh"], result["oral_verts"] = face_mesh, oral_v
                if teeth_cands:
                    use_bs = bool(a_deltas) and any(c[2] <= -0.18 * fs for c in teeth_cands) and any(c[2] > -0.18 * fs for c in teeth_cands)
                    mid_y = 0.5 * (min(c[1] for c in teeth_cands) + max(c[1] for c in teeth_cands))
                    up, lo = [], []
                    for sh, cy, avg_dy, _, _, _ in teeth_cands:
                        (lo if (avg_dy <= -0.18 * fs if use_bs else cy < mid_y) else up).extend(sh)
                    result["upper_mesh"], result["upper_verts"] = face_mesh, up
                    result["lower_mesh"], result["lower_verts"] = face_mesh, lo
    return result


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
    _set_color(handle, color_idx, line_width=2.0, on_top=False)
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


def _find_face_surface_mesh(
    geo_group: Optional[str],
    part_id_to_bs: Optional[Dict[str, Tuple[str, Dict[str, str]]]] = None,
) -> Optional[str]:
    if geo_group and cmds.objExists(geo_group):
        for shp in cmds.listRelatives(geo_group, allDescendents=True, type="mesh", fullPath=True) or []:
            if cmds.getAttr(f"{shp}.intermediateObject"):
                continue
            par = cmds.listRelatives(shp, parent=True, fullPath=True)
            if not par:
                continue
            low = par[0].split("|")[-1].split(":")[-1].lower()
            if any(k in low for k in ("cf_o_face", "cm_o_face", "o_face")):
                return par[0]
    if part_id_to_bs:
        for _, (bs_n, nmap) in part_id_to_bs.items():
            if any("kuti_face" in rn.lower() for rn in nmap):
                geoms = cmds.blendShape(bs_n, q=True, geometry=True) or []
                if geoms:
                    par = cmds.listRelatives(geoms[0], parent=True, fullPath=True)
                    return par[0] if par else geoms[0]
    return None


def _build_face_surface_context(
    face_mesh: Optional[str],
    eye_mid_x: float,
    eye_y: float,
    eye_sep: float,
    fs: float,
) -> Optional[Dict[str, Any]]:
    if not face_mesh or not cmds.objExists(face_mesh):
        return None
    shp, _, _ = _find_mesh_skin_and_bs(face_mesh)
    if not shp:
        return None
    sel = om2.MSelectionList(); sel.add(shp)
    fn = om2.MFnMesh(sel.getDagPath(0))
    pts, shells = _mesh_shells(face_mesh)
    if not pts or not shells:
        return None
    bb_max_z = max(p[2] for p in pts)
    largest_len = len(shells[0])
    skin_vtx: set = set()
    interior_vtx: set = set()
    for si, sh in enumerate(shells):
        if si == 0 or len(sh) >= max(40, int(0.25 * largest_len)):
            skin_vtx.update(sh)
        else:
            cx = sum(pts[i][0] for i in sh) / len(sh)
            cy = sum(pts[i][1] for i in sh) / len(sh)
            cz = sum(pts[i][2] for i in sh) / len(sh)
            if abs(cx - eye_mid_x) <= 0.72 * eye_sep and cy <= eye_y - 0.35 * eye_sep and cz < bb_max_z - 0.6 * fs:
                interior_vtx.update(sh)
    skin_polys: set = set()
    ext_polys: set = set()
    for fi in range(fn.numPolygons):
        fvs = fn.getPolygonVertices(fi)
        if not fvs:
            continue
        if all(int(v) not in interior_vtx for v in fvs):
            ext_polys.add(fi)
        if any(int(v) in skin_vtx for v in fvs):
            skin_polys.add(fi)
    return {
        "mesh": face_mesh,
        "shape": shp,
        "fn": fn,
        "bb_max_z": bb_max_z,
        "skin_polys": skin_polys,
        "ext_polys": ext_polys,
        "eye_mid_x": eye_mid_x,
        "fs": fs,
    }


def _project_anchor_to_face_surface(
    surf_ctx: Optional[Dict[str, Any]],
    x: float,
    y: float,
    gap_cm: float,
    center_lock: bool = False,
    fallback_z: float = 0.0,
) -> Tuple[Tuple[float, float, float], Tuple[float, float, float]]:
    if surf_ctx is None:
        return (x, y, fallback_z), (0.0, 0.0, 0.0)
    fn: om2.MFnMesh = surf_ctx["fn"]
    bb_max_z = float(surf_ctx["bb_max_z"])
    skin_polys: set = surf_ctx["skin_polys"]
    ext_polys: set = surf_ctx["ext_polys"]
    mid_x = float(surf_ctx["eye_mid_x"])
    ray_dir = om2.MFloatVector(0.0, 0.0, -1.0)
    accel = fn.autoUniformGridParams()

    def _ray_best(rx: float, ry: float):
        src = om2.MFloatPoint(rx, ry, bb_max_z + 15.0)
        try:
            res = fn.allIntersections(src, ray_dir, om2.MSpace.kWorld, 50.0, False, accelParams=accel)
        except Exception:
            return None, None
        if not res or not res[0]:
            return None, None
        hit_pts, _, hit_faces, _, _, _ = res
        best_ext = None
        best_skin = None
        for hp, fi in zip(hit_pts, hit_faces):
            fi_i = int(fi)
            if fi_i not in ext_polys:
                continue
            try:
                nv = fn.getPolygonNormal(fi_i, om2.MSpace.kWorld)
                nv.normalize()
            except Exception:
                continue
            if nv.z <= 0.15:
                continue
            hz = float(hp.z)
            if best_ext is None or hz > best_ext[0]:
                best_ext = (hz, (float(hp.x), float(hp.y), hz), (float(nv.x), float(nv.y), float(nv.z)))
            if fi_i in skin_polys and (best_skin is None or hz > best_skin[0]):
                best_skin = (hz, (float(hp.x), float(hp.y), hz), (float(nv.x), float(nv.y), float(nv.z)))
        if best_skin is not None:
            return best_skin[1], best_skin[2]
        if best_ext is not None:
            return best_ext[1], best_ext[2]
        return None, None

    p_hit, n_hit = None, None
    for shrink in (1.0, 0.90, 0.80, 0.65):
        rx = mid_x + (x - mid_x) * shrink
        p_hit, n_hit = _ray_best(rx, y)
        if p_hit is not None:
            break
    if p_hit is None:
        cp, cn, _ = fn.getClosestPointAndNormal(om2.MPoint(x, y, bb_max_z), om2.MSpace.kWorld)
        cn.normalize()
        p_hit = (float(cp.x), float(cp.y), float(cp.z))
        n_hit = (float(cn.x), float(cn.y), float(cn.z))

    nx, ny, nz = 0.75 * n_hit[0], 0.75 * n_hit[1], 0.75 * n_hit[2] + 0.25
    nlen = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
    nx, ny, nz = nx / nlen, ny / nlen, nz / nlen
    px, py, pz = p_hit[0] + nx * gap_cm, p_hit[1] + ny * gap_cm, p_hit[2] + nz * gap_cm

    # Guard final world clearance against FULL cf_O_face (never clip eyelashes/skin/lips).
    for _ in range(3):
        cp, cn, _ = fn.getClosestPointAndNormal(om2.MPoint(px, py, pz), om2.MSpace.kWorld)
        dx, dy, dz = px - float(cp.x), py - float(cp.y), pz - float(cp.z)
        d = math.sqrt(dx * dx + dy * dy + dz * dz)
        dot_out = dx * nx + dy * ny + dz * nz
        if d < 0.45 or dot_out <= 0.0 or pz < float(cp.z) - 0.15:
            push = max(0.60 - d, 0.28)
            px, py, pz = float(cp.x) + nx * (d + push), float(cp.y) + ny * (d + push), float(cp.z) + nz * (d + push)
        elif d > 1.15:
            inv = 0.78 / d
            px, py, pz = float(cp.x) + dx * inv, float(cp.y) + dy * inv, float(cp.z) + dz * inv
        else:
            break

    if center_lock:
        yaw_deg = 0.0
    else:
        yaw_deg = max(-35.0, min(35.0, math.degrees(math.atan2(nx, nz))))
    pitch_deg = max(-12.0, min(12.0, -math.degrees(math.atan2(ny, math.hypot(nx, nz)))))
    return (px, py, pz), (pitch_deg, yaw_deg, 0.0)


def _wrap_curve_cvs_off_face(ctrl: str, off: str, surf_ctx: Optional[Dict[str, Any]], min_clear: float = 0.38, target_clear: float = 0.50) -> None:
    """Nudge any CV of a wide on-face curve outward along the controller local +Z axis so ends never bury into skin."""
    if surf_ctx is None or not ctrl or not cmds.objExists(ctrl):
        return
    fn: om2.MFnMesh = surf_ctx["fn"]
    mat = cmds.xform(off, q=True, ws=True, matrix=True)
    zx, zy, zz = float(mat[8]), float(mat[9]), float(mat[10])
    zlen = math.sqrt(zx * zx + zy * zy + zz * zz) or 1.0
    zx, zy, zz = zx / zlen, zy / zlen, zz / zlen

    for shp in cmds.listRelatives(ctrl, shapes=True, type="nurbsCurve", fullPath=True) or []:
        if cmds.attributeQuery("intermediateObject", node=shp, exists=True) and cmds.getAttr(f"{shp}.intermediateObject"):
            continue
        form = int(cmds.getAttr(f"{shp}.form"))
        spans = int(cmds.getAttr(f"{shp}.spans"))
        degree = int(cmds.getAttr(f"{shp}.degree"))
        cv_count = spans if form == 2 else (spans + degree)
        for ci in range(cv_count):
            cv_p = f"{shp}.cv[{ci}]"
            for _ in range(3):
                pt = cmds.pointPosition(cv_p, world=True)
                cp, cn, _ = fn.getClosestPointAndNormal(om2.MPoint(pt[0], pt[1], pt[2]), om2.MSpace.kWorld)
                cn.normalize()
                dx, dy, dz = pt[0] - float(cp.x), pt[1] - float(cp.y), pt[2] - float(cp.z)
                d = math.sqrt(dx * dx + dy * dy + dz * dz)
                dot_n = dx * float(cn.x) + dy * float(cn.y) + dz * float(cn.z)
                if d >= min_clear and dot_n > 0.0:
                    break
                nudge = max(target_clear - d, 0.22) if dot_n > 0.0 else (d + target_clear)
                cmds.move(zx * nudge, zy * nudge, zz * nudge, cv_p, ws=True, r=True)


def _measure_face_anchors(
    bone_name_to_node: Optional[Dict[str, str]],
    head_joint: Optional[str],
    geo_group: Optional[str],
    metrics: Dict[str, float],
    part_id_to_bs: Optional[Dict[str, Tuple[str, Dict[str, str]]]] = None,
) -> Dict[str, Any]:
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

    primary_tang = _resolve_primary_tang_chain(bone_name_to_node, None, head_joint=head_joint)
    mouth_p = None
    if primary_tang:
        tp = cmds.xform(primary_tang[0], q=True, ws=True, translation=True)
        mouth_p = (float(tp[0]), float(tp[1]), float(tp[2]))
    if not mouth_p:
        mouth_p = _find_bpos("cf_J_MouthCavity", "cm_J_MouthCavity", "cf_J_MouthBase_rx", "cm_J_MouthBase_rx", "cf_J_MouthMove", "cm_J_MouthMove")
    if not mouth_p:
        tc = _mesh_bb_center("o_tooth", "tooth", "o_tang")
        mouth_p = (tc[0], tc[1], tc[2]) if tc else (eye_mid_x, eye_y - 0.86 * eye_sep, front_z)
    mouth_y = mouth_p[1] if (eye_y - 1.4 * eye_sep) < mouth_p[1] < (eye_y - 0.35 * eye_sep) else (eye_y - 0.86 * eye_sep)

    nose_p = _find_bpos("cf_J_Nose_tip", "cm_J_Nose_tip", "cf_J_NoseBase_trs", "cm_J_NoseBase_trs")
    nose_y = nose_p[1] if nose_p else (0.55 * eye_y + 0.45 * mouth_y)
    chin_p = _find_bpos("cf_J_Chin_rs", "cm_J_Chin_rs", "cf_J_ChinLow", "cm_J_ChinLow")
    chin_y = chin_p[1] if (chin_p and chin_p[1] < mouth_y - 0.5 * f_scale) else (mouth_y - 0.42 * eye_sep)

    face_mesh = _find_face_surface_mesh(geo_group, part_id_to_bs)
    surf_ctx = _build_face_surface_context(face_mesh, eye_mid_x, eye_y, eye_sep, f_scale)
    gap_cm = max(0.55, min(0.85, 0.68 * f_scale))

    raw_specs = {
        "eye_l": (eye_l[0], eye_l[1] + 0.72 * f_scale, False, front_z),
        "eye_r": (eye_r[0], eye_r[1] + 0.72 * f_scale, False, front_z),
        "low_eye_l": (eye_l[0], eye_l[1] - 0.68 * f_scale, False, front_z),
        "low_eye_r": (eye_r[0], eye_r[1] - 0.68 * f_scale, False, front_z),
        "brow_l": (eye_l[0], brow_y + 0.35 * f_scale, False, front_z + 0.3 * f_scale),
        "brow_r": (eye_r[0], brow_y + 0.35 * f_scale, False, front_z + 0.3 * f_scale),
        "brow_mid": (eye_mid_x, brow_y + 0.45 * f_scale, True, front_z + 0.4 * f_scale),
        "nose": (eye_mid_x, nose_y, True, front_z + 0.65 * f_scale),
        "mouth": (eye_mid_x, mouth_y, True, front_z + 0.25 * f_scale),
        "corner_l": (eye_mid_x + 0.54 * eye_sep, mouth_y, False, front_z),
        "corner_r": (eye_mid_x - 0.54 * eye_sep, mouth_y, False, front_z),
        "chin": (eye_mid_x, chin_y, True, front_z + 0.1 * f_scale),
        "cheek_l": (eye_mid_x + 0.88 * eye_sep, 0.48 * eye_y + 0.52 * mouth_y, False, front_z - 0.3 * f_scale),
        "cheek_r": (eye_mid_x - 0.88 * eye_sep, 0.48 * eye_y + 0.52 * mouth_y, False, front_z - 0.3 * f_scale),
    }

    anchors: Dict[str, Any] = {}
    rotations: Dict[str, Tuple[float, float, float]] = {}
    for k, (sx, sy, c_lock, fb_z) in raw_specs.items():
        pos, rot = _project_anchor_to_face_surface(surf_ctx, sx, sy, gap_cm, center_lock=c_lock, fallback_z=fb_z)
        anchors[k] = pos
        rotations[k] = rot

    anchors["tongue"] = (eye_mid_x, mouth_y - 0.18 * eye_sep, face_max_z - 2.0 * f_scale)
    rotations["tongue"] = (0.0, 0.0, 0.0)
    anchors["rotations"] = rotations
    anchors["surf_ctx"] = surf_ctx
    anchors["f_scale"] = (f_scale, eye_sep, front_z)
    return anchors


def _build_oral_teeth_and_tongue_controls(
    prefix: str,
    root_group: str,
    on_face_grp: str,
    head_joint: Optional[str],
    face_ctrl: str,
    c_mouth: str,
    c_tang: str,
    tz_pos: str,
    anchors: Dict[str, Any],
    part_id_to_bs: Dict[str, Tuple[str, Dict[str, str]]],
    bone_name_to_node: Optional[Dict[str, str]],
    geo_group: Optional[str],
    fx_meshes: Optional[Dict[str, str]],
    wrap_fn: Any,
    bone_offset_fn: Any,
) -> Tuple[Dict[str, str], Dict[str, Any]]:
    """Build universal ShangYa/XiaYa/Kouqiang post-BS clusters + true-FK tongue (constraints or 4-stage cascaded clusters)."""
    fs = anchors["f_scale"][0]
    mx, my, mz = anchors["mouth"]
    surf_ctx = anchors.get("surf_ctx")
    bmap = bone_name_to_node or {}
    tang_mesh = _find_tang_mesh(fx_meshes, geo_group)
    tang_chain = _resolve_primary_tang_chain(bmap, root_group, head_joint=head_joint, tang_mesh=tang_mesh)
    oral_info = _classify_oral_and_teeth_verts(geo_group, bmap, part_id_to_bs, anchors, tang_chain)

    def_root = cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_OralDeformers_GRP"), parent=root_group)
    def_root = f"{root_group}|{def_root.split('|')[-1]}"
    cmds.setAttr(f"{def_root}.inheritsTransform", 0)
    cmds.setAttr(f"{def_root}.visibility", 0)
    _tag_oral_node(def_root, prefix)

    extra_ctrls: Dict[str, str] = {}
    summary: Dict[str, Any] = {
        "mode": oral_info["mode"],
        "upper_verts": len(oral_info["upper_verts"]),
        "lower_verts": len(oral_info["lower_verts"]),
        "oral_verts": len(oral_info["oral_verts"]),
        "tang_mesh": tang_mesh,
        "tang_chain": tang_chain,
        "tang_mode": "none",
    }

    def _mk_dental_arch(name: str, sign_y: float) -> str:
        pts = [(-0.92 * fs, -0.18 * fs * sign_y, 0.0), (-0.42 * fs, 0.22 * fs * sign_y, 0.0), (0.42 * fs, 0.22 * fs * sign_y, 0.0), (0.92 * fs, -0.18 * fs * sign_y, 0.0)]
        return cmds.curve(degree=2, point=pts, name=sanitize_maya_name(name))

    oral_gap = max(0.60, min(0.90, 0.75 * fs))
    up_pos, _ = _project_anchor_to_face_surface(surf_ctx, mx, my + 0.85 * fs, oral_gap, center_lock=True, fallback_z=mz + 0.25 * fs)
    lo_pos, _ = _project_anchor_to_face_surface(surf_ctx, mx, my - 0.72 * fs, oral_gap, center_lock=True, fallback_z=mz + 0.25 * fs)
    kq_pos, _ = _project_anchor_to_face_surface(surf_ctx, mx + 2.10 * fs, my - 0.95 * fs, oral_gap, center_lock=True, fallback_z=mz + 0.30 * fs)

    # Upper Teeth Controller (`ShangYa_CTRL`) — keep world axes (0,0,0) aligned with CL_OFF centroid.
    _, c_up = wrap_fn(_mk_dental_arch(f"{prefix}_ShangYa_CTRL", 1.0), up_pos, 16, wrot=(0.0, 0.0, 0.0), project_cvs=True)
    cmds.setAttr(f"{c_up}.v", lock=True, keyable=False, channelBox=False)
    extra_ctrls["ShangYa"] = c_up
    if oral_info["upper_mesh"] and oral_info["upper_verts"]:
        cl_u, _, _ = _create_post_bs_cluster(prefix, "ShangYa", oral_info["upper_mesh"], oral_info["upper_verts"], def_root, c_up, tag_prefix=prefix)
        summary["upper_cluster"] = cl_u

    # Lower Teeth Controller (`XiaYa_CTRL`)
    _, c_lo = wrap_fn(_mk_dental_arch(f"{prefix}_XiaYa_CTRL", -1.0), lo_pos, 16, wrot=(0.0, 0.0, 0.0), project_cvs=True)
    cmds.setAttr(f"{c_lo}.v", lock=True, keyable=False, channelBox=False)
    extra_ctrls["XiaYa"] = c_lo
    if oral_info["lower_mesh"] and oral_info["lower_verts"]:
        cl_l, _, _ = _create_post_bs_cluster(prefix, "XiaYa", oral_info["lower_mesh"], oral_info["lower_verts"], def_root, c_lo, tag_prefix=prefix)
        summary["lower_cluster"] = cl_l

    # Oral Cavity Inner Wall Controller (`Kouqiang_CTRL`)
    kq_pts = [(0.68 * fs, 0.0, 0.0), (0.0, 0.44 * fs, 0.0), (-0.68 * fs, 0.0, 0.0), (0.0, -0.44 * fs, 0.0), (0.68 * fs, 0.0, 0.0)]
    kq_crv = cmds.curve(degree=1, point=kq_pts, name=sanitize_maya_name(f"{prefix}_Kouqiang_CTRL"))
    _, c_kq = wrap_fn(kq_crv, kq_pos, 21, wrot=(0.0, 0.0, 0.0), project_cvs=True)
    cmds.setAttr(f"{c_kq}.v", lock=True, keyable=False, channelBox=False)
    extra_ctrls["Kouqiang"] = c_kq
    if oral_info["oral_mesh"] and oral_info["oral_verts"]:
        cl_o, _, _ = _create_post_bs_cluster(prefix, "Kouqiang", oral_info["oral_mesh"], oral_info["oral_verts"], def_root, c_kq, tag_prefix=prefix)
        summary["oral_cluster"] = cl_o
    elif oral_info.get("oral_bone") and cmds.objExists(oral_info["oral_bone"]):
        bone_offset_fn(oral_info["oral_bone"], c_kq, 1.0, 1.0, 1.0, "kouqiangBone")
        summary["oral_bone_fallback"] = oral_info["oral_bone"]

    # Determine tongue mode (multi-bone vs single-bone) and exact centerline stations p0..p3.
    t_shp: Optional[str] = None
    t_skin: Optional[str] = None
    t_pts: List[Tuple[float, float, float]] = []
    tang_inf_count = 0
    if tang_mesh and cmds.objExists(tang_mesh):
        t_shp, t_skin, _ = _find_mesh_skin_and_bs(tang_mesh)
        t_infs: set = set()
        if t_skin:
            for inf in cmds.skinCluster(t_skin, q=True, influence=True) or []:
                for fp in cmds.ls(inf, long=True) or []:
                    t_infs.add(fp)
        tang_inf_count = sum(1 for j in tang_chain if j in t_infs)
        if t_shp:
            sel_t = om2.MSelectionList(); sel_t.add(t_shp)
            mpts = om2.MFnMesh(sel_t.getDagPath(0)).getPoints(om2.MSpace.kWorld)
            t_pts = [(float(p.x), float(p.y), float(p.z)) for p in mpts]

    is_multi_bone = (tang_inf_count >= 2) or (not tang_mesh and len(tang_chain) >= 2)
    summary["tang_mode"] = "multi_bone" if is_multi_bone else ("single_bone" if (tang_mesh and t_pts) else "none")

    def _slice_radius(px: float, py: float, pz: float, half_z: float, fallback_r: float) -> float:
        if not t_pts:
            return fallback_r
        sub = [p for p in t_pts if abs(p[2] - pz) <= half_z]
        if len(sub) < 4:
            sub = sorted(t_pts, key=lambda p: abs(p[2] - pz))[:12]
        max_r = max((math.hypot(p[0] - px, p[1] - py) for p in sub), default=0.0)
        return max(0.35 * fs, min(1.45 * fs, max_r * 1.22 if max_r > 0.05 else fallback_r))

    stations: List[Tuple[float, float, float]] = []
    radii: List[float] = []
    z_min = z_max = L_z = 0.0
    if t_pts:
        z_min = min(p[2] for p in t_pts)
        z_max = max(p[2] for p in t_pts)
        L_z = max(0.8, z_max - z_min)

    if is_multi_bone and tang_chain:
        for bi in range(min(4, len(tang_chain))):
            bp = cmds.xform(tang_chain[bi], q=True, ws=True, t=True)
            stations.append((float(bp[0]), float(bp[1]), float(bp[2])))
        while len(stations) < 4:
            if len(stations) >= 2:
                a, b = stations[-2], stations[-1]
                stations.append((b[0] + (b[0] - a[0]), b[1] + (b[1] - a[1]), b[2] + (b[2] - a[2])))
            else:
                a = stations[0]
                stations.append((a[0], a[1], a[2] + 0.8 * fs))
        base_r = (0.55 * fs, 0.46 * fs, 0.38 * fs, 0.30 * fs)
        for si, (sx, sy, sz) in enumerate(stations):
            radii.append(_slice_radius(sx, sy, sz, 0.35 * fs, base_r[si]))
    elif t_pts:
        fracs = (0.04, 0.28, 0.52, 0.76)
        root_sub = [p for p in t_pts if (p[2] - z_min) / L_z <= 0.08]
        if not root_sub:
            root_sub = sorted(t_pts, key=lambda p: p[2])[:12]
        r0_pos = (
            sum(p[0] for p in root_sub) / len(root_sub),
            sum(p[1] for p in root_sub) / len(root_sub),
            sum(p[2] for p in root_sub) / len(root_sub),
        )
        stations.append(r0_pos)
        radii.append(_slice_radius(r0_pos[0], r0_pos[1], r0_pos[2], 0.10 * L_z, 0.55 * fs))
        for frac in fracs[1:]:
            zt = z_min + frac * L_z
            sub = [p for p in t_pts if abs((p[2] - z_min) / L_z - frac) <= 0.10]
            if len(sub) < 6:
                sub = sorted(t_pts, key=lambda p: abs(p[2] - zt))[:12]
            cx = sum(p[0] for p in sub) / len(sub)
            cy = sum(p[1] for p in sub) / len(sub)
            stations.append((cx, cy, zt))
            radii.append(_slice_radius(cx, cy, zt, 0.10 * L_z, 0.45 * fs))
    else:
        p0 = anchors["tongue"]
        stations = [(p0[0], p0[1], p0[2] + i * 0.65 * fs) for i in range(4)]
        radii = [0.55 * fs, 0.46 * fs, 0.38 * fs, 0.30 * fs]

    summary["tang_stations"] = stations

    # Reposition Shetou_CTRL_OFF directly at tongue root `stations[0]`, insert Shetou_CTRL_EXT.
    tang_pars = cmds.listRelatives(c_tang, parent=True, fullPath=True) or []
    tang_off = tang_pars[0] if tang_pars else on_face_grp
    cmds.xform(tang_off, ws=True, t=stations[0], ro=(0.0, 0.0, 0.0))
    tang_ext = cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_Shetou_CTRL_EXT"), parent=tang_off)
    cmds.setAttr(f"{tang_ext}.translate", 0.0, 0.0, 0.0)
    cmds.setAttr(f"{tang_ext}.rotate", 0.0, 0.0, 0.0)
    _tag_oral_node(tang_ext, prefix)
    c_tang = cmds.ls(cmds.parent(c_tang, tang_ext)[0], long=True)[0]
    for ra in ("rx", "ry", "rz"):
        cmds.setAttr(f"{c_tang}.{ra}", lock=False, keyable=True, channelBox=True)
    cmds.setAttr(f"{c_tang}.translate", 0.0, 0.0, 0.0)
    cmds.setAttr(f"{c_tang}.rotate", 0.0, 0.0, 0.0)

    # Reshape Shetou_CTRL ring to hug tongue root (preserving transform & existing plug connections).
    for old_shp in cmds.listRelatives(c_tang, shapes=True, type="nurbsCurve", fullPath=True) or []:
        cmds.delete(old_shp)
    tmp_r0 = cmds.circle(normal=(0, 0, 1), radius=radii[0], ch=False)[0]
    for new_shp in cmds.listRelatives(tmp_r0, shapes=True, fullPath=True) or []:
        cmds.parent(new_shp, c_tang, shape=True, relative=True)
    cmds.delete(tmp_r0)
    _set_color(c_tang, 9, line_width=2.0, on_top=False)

    span_t = 1.2 * fs
    cmds.transformLimits(c_tang, tx=(-span_t, span_t), etx=(True, True), ty=(-span_t, span_t), ety=(True, True), tz=(-0.5 * fs, span_t * 2.0), etz=(True, True))
    cmds.transformLimits(c_tang, rx=(-60.0, 60.0), erx=(True, True), ry=(-60.0, 60.0), ery=(True, True), rz=(-60.0, 60.0), erz=(True, True))
    if not cmds.attributeQuery("ShowFKChain", node=c_tang, exists=True):
        cmds.addAttr(c_tang, longName="ShowFKChain", niceName="显示舌链控制器", attributeType="bool", defaultValue=True, keyable=True)

    # Extension driver (`Zuiba.TuShe + Shetou.ShenChu`) feeds Shetou_CTRL_EXT (zero cycles).
    pma_ext3d = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_tangExtSum"))
    cmds.connectAttr(f"{c_mouth}.TuShe", f"{pma_ext3d}.input1D[0]", force=True)
    cmds.connectAttr(f"{c_tang}.ShenChu", f"{pma_ext3d}.input1D[1]", force=True)
    clp_ext3d = cmds.createNode("clamp", name=sanitize_maya_name(f"{prefix}_tangExtClp"))
    cmds.setAttr(f"{clp_ext3d}.minR", 0.0); cmds.setAttr(f"{clp_ext3d}.maxR", 1.2)
    cmds.connectAttr(f"{pma_ext3d}.output1D", f"{clp_ext3d}.inputR", force=True)
    md_ext3d = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_tangExtVecMD"))
    for ax, val in (("X", 0.0), ("Y", -0.35 * fs), ("Z", 1.25 * fs)):
        cmds.connectAttr(f"{clp_ext3d}.outputR", f"{md_ext3d}.input1{ax}", force=True)
        cmds.setAttr(f"{md_ext3d}.input2{ax}", val)
    cmds.connectAttr(f"{md_ext3d}.output", f"{tang_ext}.translate", force=True)
    for nd in (pma_ext3d, clp_ext3d, md_ext3d):
        _tag_oral_node(nd, prefix)

    # Strict nested FK hierarchy: Shetou_CTRL -> Shetou_01 -> Shetou_02 -> Shetou_03
    fk_autos: List[str] = []
    fk_ctrls: List[str] = []
    fk_par = c_tang
    for fi in (1, 2, 3):
        fk_off = cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_Shetou_0{fi}_OFF"), parent=fk_par)
        cmds.xform(fk_off, ws=True, t=stations[fi], ro=(0.0, 0.0, 0.0))
        fk_auto = cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_Shetou_0{fi}_AUTO"), parent=fk_off)
        cmds.setAttr(f"{fk_auto}.translate", 0.0, 0.0, 0.0)
        cmds.setAttr(f"{fk_auto}.rotate", 0.0, 0.0, 0.0)

        md_auto = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_stAuto_{fi}_MD"))
        cmds.connectAttr(f"{c_tang}.WanQu_ShangXia", f"{md_auto}.input1X", force=True)
        cmds.connectAttr(f"{c_tang}.BaiDong_ZuoYou", f"{md_auto}.input1Y", force=True)
        cmds.setAttr(f"{md_auto}.input2X", 0.35)
        cmds.setAttr(f"{md_auto}.input2Y", 0.35)
        cmds.setAttr(f"{md_auto}.input2Z", 0.0)
        cmds.connectAttr(f"{md_auto}.outputX", f"{fk_auto}.rotateX", force=True)
        cmds.connectAttr(f"{md_auto}.outputY", f"{fk_auto}.rotateY", force=True)

        fk_crv = cmds.circle(name=sanitize_maya_name(f"{prefix}_Shetou_0{fi}_CTRL"), normal=(0, 0, 1), radius=radii[fi], ch=False)[0]
        _set_color(fk_crv, 9, line_width=1.6, on_top=False)
        fc = cmds.ls(cmds.parent(fk_crv, fk_auto)[0], long=True)[0]
        cmds.setAttr(f"{fc}.translate", 0.0, 0.0, 0.0)
        cmds.setAttr(f"{fc}.rotate", 0.0, 0.0, 0.0)
        for la in ("tx", "ty", "tz", "sx", "sy", "sz", "v"):
            cmds.setAttr(f"{fc}.{la}", lock=True, keyable=False, channelBox=False)
        cmds.transformLimits(fc, rx=(-60.0, 60.0), erx=(True, True), ry=(-60.0, 60.0), ery=(True, True), rz=(-60.0, 60.0), erz=(True, True))

        if fi == 1:
            if face_ctrl and cmds.objExists(f"{face_ctrl}.TongueVisible"):
                md_vis = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_stFkVisMD"))
                cmds.connectAttr(f"{face_ctrl}.TongueVisible", f"{md_vis}.input1X", force=True)
                cmds.connectAttr(f"{c_tang}.ShowFKChain", f"{md_vis}.input2X", force=True)
                cmds.connectAttr(f"{md_vis}.outputX", f"{fk_off}.visibility", force=True)
                _tag_oral_node(md_vis, prefix)
            else:
                cmds.connectAttr(f"{c_tang}.ShowFKChain", f"{fk_off}.visibility", force=True)
        for nd in (fk_off, fk_auto, md_auto, fc):
            _tag_oral_node(nd, prefix)
        fk_autos.append(fk_auto)
        fk_ctrls.append(fc)
        extra_ctrls[f"Shetou_0{fi}"] = fc
        fk_par = fc

    # Mode A: Multi-bone true FK via constraints (immune to jointOrient).
    if is_multi_bone and tang_chain:
        try:
            pc0 = cmds.parentConstraint(c_tang, tang_chain[0], name=sanitize_maya_name(f"{prefix}_tangRoot_PC"), maintainOffset=True)[0]
            cmds.setAttr(f"{pc0}.interpType", 2)
            _tag_oral_node(pc0, prefix)
        except Exception as exc:
            summary["tang_multi_bone_error"] = str(exc)
        for i, jt in enumerate(tang_chain[1:4]):
            try:
                oc = cmds.orientConstraint(fk_ctrls[i], jt, name=sanitize_maya_name(f"{prefix}_tangSeg{i + 1}_OC"), maintainOffset=True)[0]
                cmds.setAttr(f"{oc}.interpType", 2)
                _tag_oral_node(oc, prefix)
            except Exception as exc:
                summary["tang_multi_bone_error"] = str(exc)

    # Mode B: Single-bone 4-stage cascaded relative clusters (`cl3 -> cl2 -> cl1 -> cl0`).
    elif tang_mesh and t_pts:
        try:
            n_v = len(t_pts)
            w0 = {vi: 1.0 for vi in range(n_v)}
            w1 = {vi: _smoothstep(0.10, 0.42, (t_pts[vi][2] - z_min) / L_z) for vi in range(n_v)}
            w2 = {vi: _smoothstep(0.35, 0.67, (t_pts[vi][2] - z_min) / L_z) for vi in range(n_v)}
            w3 = {vi: _smoothstep(0.60, 0.88, (t_pts[vi][2] - z_min) / L_z) for vi in range(n_v)}

            cl_nodes: Dict[int, str] = {}
            cl_drvs: Dict[int, str] = {}
            for k, wk in ((3, w3), (2, w2), (1, w1), (0, w0)):
                cl_n, _, drv_n = _create_post_bs_cluster(
                    prefix, f"tangSeg{k}", tang_mesh, list(range(n_v)), def_root,
                    ctrl=None, pivot_pos=stations[k], vtx_weights=wk, tag_prefix=prefix,
                )
                if cl_n and drv_n:
                    cl_nodes[k] = cl_n
                    cl_drvs[k] = drv_n

            if 0 in cl_drvs:
                pma_t0 = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_tangSeg0_T_pma"))
                cmds.connectAttr(f"{c_tang}.translate", f"{pma_t0}.input3D[0]", force=True)
                cmds.connectAttr(f"{tang_ext}.translate", f"{pma_t0}.input3D[1]", force=True)
                cmds.connectAttr(f"{pma_t0}.output3D", f"{cl_drvs[0]}.translate", force=True)
                cmds.connectAttr(f"{c_tang}.rotate", f"{cl_drvs[0]}.rotate", force=True)
                _tag_oral_node(pma_t0, prefix)

            for k in (1, 2, 3):
                if k not in cl_drvs:
                    continue
                pma_rk = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_tangSeg{k}_R_pma"))
                cmds.connectAttr(f"{fk_autos[k - 1]}.rotate", f"{pma_rk}.input3D[0]", force=True)
                cmds.connectAttr(f"{fk_ctrls[k - 1]}.rotate", f"{pma_rk}.input3D[1]", force=True)
                cmds.connectAttr(f"{pma_rk}.output3D", f"{cl_drvs[k]}.rotate", force=True)
                _tag_oral_node(pma_rk, prefix)

            eval_seq = [cl_nodes[k] for k in (3, 2, 1, 0) if k in cl_nodes]
            _enforce_deformer_order(tang_mesh, eval_seq)
            summary["tang_clusters"] = [cl_nodes.get(k) for k in (0, 1, 2, 3) if k in cl_nodes]
        except Exception as exc:
            summary["tang_single_bone_error"] = str(exc)

    extra_ctrls["Shetou"] = c_tang
    return extra_ctrls, summary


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
    out_oral_summary: Optional[dict] = None,
) -> Tuple[str, Dict[str, str]]:
    on_face_grp = cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_Lianbu_Kongzhiqi_GRP"), parent=root_group)
    on_face_grp = f"{root_group}|{on_face_grp.split('|')[-1]}"

    anchors = _measure_face_anchors(bone_name_to_node, head_joint, geo_group, metrics, part_id_to_bs=part_id_to_bs)
    fs = anchors["f_scale"][0]
    anchor_rots: Dict[str, Tuple[float, float, float]] = anchors.get("rotations") or {}
    surf_ctx = anchors.get("surf_ctx")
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

    def _wrap_face_ctrl(
        crv: str,
        wpos: Tuple[float, float, float],
        color_idx: int,
        wrot: Tuple[float, float, float] = (0.0, 0.0, 0.0),
        project_cvs: bool = True,
    ) -> Tuple[str, str]:
        _set_color(crv, color_idx, line_width=1.9, on_top=False)
        short = crv.split("|")[-1]
        off = cmds.group(empty=True, name=f"{short}_OFF", parent=on_face_grp)
        off = f"{on_face_grp}|{off.split('|')[-1]}"
        cmds.xform(off, ws=True, translation=wpos, rotation=wrot)
        c = cmds.ls(cmds.parent(crv, off)[0], long=True)[0]
        cmds.setAttr(f"{c}.translate", 0.0, 0.0, 0.0)
        cmds.setAttr(f"{c}.rotate", 0.0, 0.0, 0.0)
        if project_cvs:
            _wrap_curve_cvs_off_face(c, off, surf_ctx)
        return off, c

    def _add_bone_world_offset(jnt: str, ctrl: str, x_scale: float, y_scale: float, z_scale: float, tag: str) -> None:
        try:
            rest_t = cmds.getAttr(f"{jnt}.translate")[0]
            pars = cmds.listRelatives(ctrl, parent=True, fullPath=True) or []
            if pars:
                mat = cmds.xform(pars[0], q=True, ws=True, matrix=True)
                def _unit(vx0: float, vy0: float, vz0: float) -> Tuple[float, float, float]:
                    ln = math.sqrt(vx0 * vx0 + vy0 * vy0 + vz0 * vz0) or 1.0
                    return (vx0 / ln, vy0 / ln, vz0 / ln)
                ax_x = _unit(mat[0], mat[1], mat[2])
                ax_y = _unit(mat[4], mat[5], mat[6])
                ax_z = _unit(mat[8], mat[9], mat[10])
            else:
                ax_x, ax_y, ax_z = (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)
            vx = _world_delta_to_parent_local((ax_x[0] * x_scale, ax_x[1] * x_scale, ax_x[2] * x_scale), jnt)
            vy = _world_delta_to_parent_local((ax_y[0] * y_scale, ax_y[1] * y_scale, ax_y[2] * y_scale), jnt)
            vz = _world_delta_to_parent_local((ax_z[0] * z_scale, ax_z[1] * z_scale, ax_z[2] * z_scale), jnt)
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
        _, c = _wrap_face_ctrl(crv, anchors[anchor_key], col, wrot=anchor_rots.get(anchor_key, (0.0, 0.0, 0.0)))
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
    _, c_mx = _wrap_face_ctrl(mx_crv, anchors["brow_mid"], 17, wrot=anchor_rots.get("brow_mid", (0.0, 0.0, 0.0)))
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
        _, c = _wrap_face_ctrl(crv, anchors[anchor_key], col, wrot=anchor_rots.get(anchor_key, (0.0, 0.0, 0.0)))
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
        _, c = _wrap_face_ctrl(crv, anchors[anchor_key], col, wrot=anchor_rots.get(anchor_key, (0.0, 0.0, 0.0)))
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
    _, c_nose = _wrap_face_ctrl(n_crv, anchors["nose"], 17, wrot=anchor_rots.get("nose", (0.0, 0.0, 0.0)))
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
    _, c_mouth = _wrap_face_ctrl(m_crv, anchors["mouth"], 20, wrot=anchor_rots.get("mouth", (0.0, 0.0, 0.0)))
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
        _, c = _wrap_face_ctrl(crv, anchors[anchor_key], col, wrot=anchor_rots.get(anchor_key, (0.0, 0.0, 0.0)))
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
    _, c_chin = _wrap_face_ctrl(ch_crv, anchors["chin"], 17, wrot=anchor_rots.get("chin", (0.0, 0.0, 0.0)))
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

    # 9. Direct Tongue Controller (re-anchored & reshaped inside mouth in Step 9.5)
    st_crv = cmds.circle(name=sanitize_maya_name(f"{prefix}_Shetou_CTRL"), normal=(0, 0, 1), radius=0.42 * fs, ch=False)[0]
    _, c_tang = _wrap_face_ctrl(st_crv, anchors["tongue"], 9, wrot=(0.0, 0.0, 0.0), project_cvs=False)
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
    created["Shetou"] = c_tang

    # 9.5 Universal Upper/Lower Teeth, Oral Cavity & Dual-Mode Tongue Chain/Bend Controllers
    old_c_tang = c_tang
    oral_ctrls, oral_summary = _build_oral_teeth_and_tongue_controls(
        prefix=prefix,
        root_group=root_group,
        on_face_grp=on_face_grp,
        head_joint=head_joint,
        face_ctrl=face_ctrl,
        c_mouth=c_mouth,
        c_tang=c_tang,
        tz_pos=tz_pos,
        anchors=anchors,
        part_id_to_bs=part_id_to_bs,
        bone_name_to_node=bone_name_to_node,
        geo_group=geo_group,
        fx_meshes=fx_meshes,
        wrap_fn=_wrap_face_ctrl,
        bone_offset_fn=_add_bone_world_offset,
    )
    new_c_tang = oral_ctrls.get("Shetou")
    if new_c_tang and new_c_tang != old_c_tang:
        c_tang = new_c_tang
        created["Shetou"] = new_c_tang
        old_pref = old_c_tang + "."
        for _plist in list(target_drivers.values()) + list(group_slider_out_plugs.values()):
            for _pi, _sp in enumerate(_plist):
                if isinstance(_sp, str) and _sp.startswith(old_pref):
                    _plist[_pi] = new_c_tang + _sp[len(old_c_tang):]
    created.update(oral_ctrls)
    if out_oral_summary is not None:
        out_oral_summary.update(oral_summary)

    # 10. Left & Right Cheek / Facial FX Controllers
    for side, col, anchor_key in (("L", 20, "cheek_l"), ("R", 20, "cheek_r")):
        ck_crv = cmds.circle(name=sanitize_maya_name(f"{prefix}_Lianjia_{side}_CTRL"), normal=(0, 0, 1), radius=0.52 * fs, ch=False)[0]
        _, c_cheek = _wrap_face_ctrl(ck_crv, anchors[anchor_key], col, wrot=anchor_rots.get(anchor_key, (0.0, 0.0, 0.0)))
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
    tang_mesh_resolved = _find_tang_mesh(fx_meshes, geo_group)
    for attr_name, nice_n, key in (
        ("Tears_S", "小泪", "namida_s"),
        ("Tears_M", "中泪", "namida_m"),
        ("Tears_L", "大泪", "namida_l"),
        ("TongueVisible", "3D独立舌头(互斥)", "tang"),
    ):
        cmds.addAttr(ctrl, longName=attr_name, niceName=nice_n, attributeType="bool", defaultValue=False, keyable=True)
        mnode = tang_mesh_resolved if key == "tang" else fx_meshes.get(key)
        if mnode and cmds.objExists(mnode):
            cmds.connectAttr(f"{ctrl}.{attr_name}", f"{mnode}.visibility", force=True)

    rev_tang_mut = cmds.createNode("reverse", name=sanitize_maya_name(f"{prefix}_tangMutexRev"))
    cmds.connectAttr(f"{ctrl}.TongueVisible", f"{rev_tang_mut}.inputX", force=True)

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

    # --- 1.5 Build Direct ON-FACE Pinyin Expression + Oral/Teeth/Tongue Controllers ---
    oral_rig_summary: Dict[str, Any] = {}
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
        out_oral_summary=oral_rig_summary,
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
        is_bt_tongue = _is_builtin_face_tongue_plug(dst_plug)
        if len(unique_srcs) == 1 and not is_bt_tongue:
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
            out_plug = f"{clp}.outputR"
            if is_bt_tongue:
                md_mut = cmds.createNode("multiplyDivide", name=f"{safe}_mutMD")
                cmds.connectAttr(out_plug, f"{md_mut}.input1X", force=True)
                cmds.connectAttr(f"{rev_tang_mut}.outputX", f"{md_mut}.input2X", force=True)
                out_plug = f"{md_mut}.outputX"
            try:
                cmds.connectAttr(out_plug, dst_plug, force=True)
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
        out_on_face["oral_rig"] = oral_rig_summary

    _disable_on_top(board_off)
    _disable_on_top(on_face_grp)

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
