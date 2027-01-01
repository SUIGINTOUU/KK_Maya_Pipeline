"""Point-and-pull garment undress FX suite for KK_Maya_Pipeline (v4.8.0).

All created nodes are tagged with `kkUndressOwned=True` and organized inside
`{prefix}_UndressFX_GRP`. Automatically records & disables `CTRL_Outfit.BodyAlphaMask`
and `CTRL_Outfit.AutoFitBody` on first setup and restores them on cleanup.
"""
from __future__ import annotations

import math
import os
import re
from typing import Dict, List, Optional, Tuple

import maya.api.OpenMaya as om2
import maya.api.OpenMayaAnim as oma2
import maya.cmds as cmds
import numpy as np

from .materials import sanitize_maya_name


def _safe_parent(node: str, target_parent: str) -> str:
    fp = (cmds.ls(node, long=True) or [node])[0]
    if cmds.nodeType(fp) != "transform":
        pars = cmds.listRelatives(fp, parent=True, fullPath=True) or []
        if not pars or cmds.nodeType(pars[0]) != "transform":
            return fp
        fp = pars[0]
    if target_parent and cmds.objExists(target_parent):
        tp = (cmds.ls(target_parent, long=True) or [target_parent])[0]
        cur_p = cmds.listRelatives(fp, parent=True, fullPath=True) or []
        if not cur_p or cur_p[0] != tp:
            res = cmds.parent(fp, tp)
            if res:
                fp = (cmds.ls(res[0], long=True) or [res[0]])[0]
    return fp


def _tag_owned(node: str, tag: str = "") -> None:
    if not node or not cmds.objExists(node):
        return
    try:
        if not cmds.attributeQuery("kkUndressOwned", node=node, exists=True):
            cmds.addAttr(node, longName="kkUndressOwned", attributeType="bool", defaultValue=True, keyable=False)
        cmds.setAttr(f"{node}.kkUndressOwned", True)
        if tag:
            if not cmds.attributeQuery("kkUndressTag", node=node, exists=True):
                cmds.addAttr(node, longName="kkUndressTag", dataType="string", keyable=False)
            cmds.setAttr(f"{node}.kkUndressTag", str(tag), type="string")
    except Exception:
        pass


def _infer_prefix(prefix: str = "", node: Optional[str] = None) -> str:
    if prefix:
        return prefix
    cands = [node] if node else []
    cands.extend(cmds.ls(selection=True, long=True) or [])
    for c in cands:
        if not c:
            continue
        fp = (cmds.ls(c, long=True) or [c])[0]
        for seg in fp.split("|"):
            if seg.endswith("_ROOT"):
                return seg[:-5]
    roots = cmds.ls("*_ROOT", type="transform", recursive=True) or []
    return roots[0].split("|")[-1][:-5] if roots else "KK"


def _split_ns_prefix(prefix: str) -> Tuple[str, str]:
    clean = (prefix or "").lstrip(":")
    if ":" in clean:
        ns, bare = clean.rsplit(":", 1)
        return ns, bare
    return "", clean


def _ns_node_name(prefix: str, suffix: str) -> str:
    ns, bare = _split_ns_prefix(prefix)
    short = f"{bare}_{suffix}" if bare else suffix
    return f"{ns}:{short}" if ns else short


def _ensure_fx_grp(prefix: str) -> str:
    root_grp = _ns_node_name(prefix, "ROOT")
    fx_name = sanitize_maya_name(f"{prefix}_UndressFX_GRP")
    if cmds.objExists(fx_name):
        return (cmds.ls(fx_name, long=True) or [fx_name])[0]
    can_parent = False
    if cmds.objExists(root_grp):
        try:
            can_parent = not bool(cmds.referenceQuery(root_grp, isNodeReferenced=True))
        except Exception:
            can_parent = True
    if can_parent:
        grp = cmds.group(empty=True, name=fx_name, parent=root_grp)
    else:
        grp = cmds.group(empty=True, name=fx_name)
    grp = (cmds.ls(grp, long=True) or [grp])[0]
    _tag_owned(grp, "ROOT_FX")
    return grp


def _find_outfit_ctrl(prefix: str) -> Optional[str]:
    ns, bare = _split_ns_prefix(prefix)
    oc_short = f"{bare}_CTRL_Outfit" if bare else "CTRL_Outfit"
    patterns = [f"{ns}:{oc_short}"] if ns else [oc_short, f"*:{oc_short}"]
    hits = cmds.ls(*patterns, type="transform", long=True) or []
    return hits[0] if hits else None


def _disable_body_masks_for_undress(prefix: str, fx_grp: str) -> None:
    """Save original BodyAlphaMask & AutoFitBody once, then disable both to expose clean bare skin."""
    oc = _find_outfit_ctrl(prefix)
    if not oc:
        return
    if not cmds.attributeQuery("kkSavedOutfitState", node=fx_grp, exists=True):
        orig_mask = int(cmds.getAttr(f"{oc}.BodyAlphaMask")) if cmds.attributeQuery("BodyAlphaMask", node=oc, exists=True) else 1
        orig_fit = bool(cmds.getAttr(f"{oc}.AutoFitBody")) if cmds.attributeQuery("AutoFitBody", node=oc, exists=True) else False
        cmds.addAttr(fx_grp, longName="kkOrigBodyAlphaMask", attributeType="long", defaultValue=orig_mask, keyable=False)
        cmds.addAttr(fx_grp, longName="kkOrigAutoFitBody", attributeType="bool", defaultValue=orig_fit, keyable=False)
        cmds.addAttr(fx_grp, longName="kkSavedOutfitState", attributeType="bool", defaultValue=True, keyable=False)
    if cmds.attributeQuery("BodyAlphaMask", node=oc, exists=True):
        cmds.setAttr(f"{oc}.BodyAlphaMask", 0)
    if cmds.attributeQuery("AutoFitBody", node=oc, exists=True):
        cmds.setAttr(f"{oc}.AutoFitBody", False)


def _restore_body_masks_after_cleanup(prefix: str, fx_grp: str) -> None:
    oc = _find_outfit_ctrl(prefix)
    if not oc or not cmds.objExists(fx_grp):
        return
    if cmds.attributeQuery("kkSavedOutfitState", node=fx_grp, exists=True) and cmds.getAttr(f"{fx_grp}.kkSavedOutfitState"):
        if cmds.attributeQuery("kkOrigBodyAlphaMask", node=fx_grp, exists=True) and cmds.attributeQuery("BodyAlphaMask", node=oc, exists=True):
            cmds.setAttr(f"{oc}.BodyAlphaMask", int(cmds.getAttr(f"{fx_grp}.kkOrigBodyAlphaMask")))
        if cmds.attributeQuery("kkOrigAutoFitBody", node=fx_grp, exists=True) and cmds.attributeQuery("AutoFitBody", node=oc, exists=True):
            cmds.setAttr(f"{oc}.AutoFitBody", bool(cmds.getAttr(f"{fx_grp}.kkOrigAutoFitBody")))


def _find_body_mesh(prefix: str) -> Optional[str]:
    from .rig_sizing import is_real_body_mesh
    root = _ns_node_name(prefix, "ROOT")
    cands = cmds.listRelatives(root, allDescendents=True, type="transform", fullPath=True) if cmds.objExists(root) else (cmds.ls(type="transform", long=True) or [])
    for tr in cands or []:
        if is_real_body_mesh(tr) and not tr.split("|")[-1].startswith("__"):
            shps = [s for s in (cmds.listRelatives(tr, shapes=True, type="mesh", fullPath=True) or []) if not cmds.getAttr(f"{s}.intermediateObject")]
            if shps:
                return tr
    return None


def _get_vis_shape(tr: str) -> Optional[str]:
    if not tr or not cmds.objExists(tr):
        return None
    if cmds.nodeType(tr) == "mesh":
        return tr
    shps = [s for s in (cmds.listRelatives(tr, shapes=True, type="mesh", fullPath=True) or []) if not cmds.getAttr(f"{s}.intermediateObject")]
    return shps[0] if shps else None


def _resolve_garment_mesh(mesh_tr: Optional[str], prefix: str, kw_prefs: Tuple[str, ...] = ()) -> str:
    if mesh_tr and cmds.objExists(mesh_tr):
        fp = (cmds.ls(mesh_tr, long=True) or [mesh_tr])[0]
        if cmds.nodeType(fp) == "mesh":
            fp = (cmds.listRelatives(fp, parent=True, fullPath=True) or [fp])[0]
        return fp
    for s in cmds.ls(selection=True, long=True) or []:
        base = s.split(".")[0]
        if cmds.nodeType(base) == "mesh":
            base = (cmds.listRelatives(base, parent=True, fullPath=True) or [base])[0]
        if _get_vis_shape(base) and "o_body" not in base.lower():
            return base
    root = _ns_node_name(prefix, "ROOT")
    if cmds.objExists(root) and kw_prefs:
        for kw in kw_prefs:
            for tr in cmds.listRelatives(root, allDescendents=True, type="transform", fullPath=True) or []:
                low = tr.split("|")[-1].lower()
                if kw in low and _get_vis_shape(tr) and "o_body" not in low:
                    if cmds.getAttr(f"{tr}.visibility"):
                        return tr
    raise RuntimeError("请先选中目标服装网格。")


def _find_char_bone(prefix: str, *names: str) -> Optional[str]:
    skel = _ns_node_name(prefix, "Skeleton_GRP")
    cands = cmds.listRelatives(skel, allDescendents=True, type="joint", fullPath=True) if cmds.objExists(skel) else (cmds.ls(type="joint", long=True) or [])
    by_short = {j.split("|")[-1].split(":")[-1]: j for j in (cands or [])}
    for n in names:
        if n in by_short:
            return by_short[n]
    return None


def _wire_space_switch(ctrl: str, off_grp: str, targets: List[str], attr_name: str = "Space", enum_names: str = "Body:Hand_L:Hand_R:World") -> None:
    if not cmds.attributeQuery(attr_name, node=ctrl, exists=True):
        cmds.addAttr(ctrl, longName=attr_name, niceName="跟随空间", attributeType="enum", enumName=enum_names, defaultValue=0, keyable=True)
    valid = [t for t in targets if t and cmds.objExists(t)]
    if not valid:
        return
    pc = cmds.parentConstraint(valid, off_grp, maintainOffset=True)[0]
    _tag_owned(pc, ctrl.split("|")[-1])
    w_aliases = cmds.parentConstraint(pc, q=True, weightAliasList=True) or []
    for wi, wa in enumerate(w_aliases):
        cnd = cmds.createNode("condition", name=sanitize_maya_name(f"{ctrl.split('|')[-1]}_sp{wi}"))
        _tag_owned(cnd, ctrl.split("|")[-1])
        cmds.setAttr(f"{cnd}.operation", 0)
        cmds.setAttr(f"{cnd}.secondTerm", wi)
        cmds.setAttr(f"{cnd}.colorIfTrueR", 1.0)
        cmds.setAttr(f"{cnd}.colorIfFalseR", 0.0)
        cmds.connectAttr(f"{ctrl}.{attr_name}", f"{cnd}.firstTerm", force=True)
        cmds.connectAttr(f"{cnd}.outColorR", f"{pc}.{wa}", force=True)


def _make_handle_ring(name: str, pos: Tuple[float, float, float], radius: float, color: int, parent: str, tag: str) -> Tuple[str, str]:
    off = cmds.group(empty=True, name=f"{name}_OFF", parent=parent)
    ctrl = cmds.circle(name=name, radius=radius, normal=(0, 0, 1), ch=False)[0]
    for shp in cmds.listRelatives(ctrl, shapes=True, fullPath=True) or []:
        cmds.setAttr(f"{shp}.overrideEnabled", 1)
        cmds.setAttr(f"{shp}.overrideColor", color)
        try:
            cmds.setAttr(f"{shp}.lineWidth", 2.4)
            cmds.setAttr(f"{shp}.alwaysDrawOnTop", 1)
        except Exception:
            pass
    ctrl = cmds.ls(cmds.parent(ctrl, off)[0], long=True)[0]
    cmds.xform(off, ws=True, translation=pos)
    _tag_owned(off, tag)
    _tag_owned(ctrl, tag)
    return (cmds.ls(off, long=True)[0], ctrl)


def _compute_soft_falloff_weights(mesh_tr: str, center_w: Tuple[float, float, float], radius_cm: float) -> Tuple[List[int], List[float], int]:
    """Compute cosine falloff vertex weights around center_w within radius_cm."""
    shp = _get_vis_shape(mesh_tr)
    sel = om2.MSelectionList()
    sel.add(shp)
    fn = om2.MFnMesh(sel.getDagPath(0))
    pts = fn.getPoints(om2.MSpace.kWorld)
    cx, cy, cz = center_w
    rad = max(1.0, float(radius_cm))
    indices: List[int] = []
    weights: List[float] = []
    for vi, p in enumerate(pts):
        d = math.sqrt((p.x - cx) ** 2 + (p.y - cy) ** 2 + (p.z - cz) ** 2)
        if d <= rad:
            u = d / rad
            w = 0.5 * (1.0 + math.cos(math.pi * u))
            indices.append(vi)
            weights.append(float(w))
    if not indices:
        dists = sorted(((math.sqrt((p.x - cx) ** 2 + (p.y - cy) ** 2 + (p.z - cz) ** 2), vi) for vi, p in enumerate(pts)))
        for d, vi in dists[:min(8, len(dists))]:
            indices.append(vi)
            weights.append(0.8)
    return indices, weights, len(pts)


def _soft_cluster_on_mesh(
    mesh_tr: str,
    center_w: Tuple[float, float, float],
    radius_cm: float,
    name: str,
    tag: str,
    allowed_verts: Optional[set] = None,
) -> Tuple[str, str, List[float]]:
    indices, weights, n_pts = _compute_soft_falloff_weights(mesh_tr, center_w, radius_cm)
    if allowed_verts is not None:
        filtered = [(vi, w) for vi, w in zip(indices, weights) if vi in allowed_verts]
        if filtered:
            indices = [vi for vi, _ in filtered]
            weights = [w for _, w in filtered]
        else:
            # Fallback to closest 6 allowed vertices so handle always moves its intended flap
            shp = _get_vis_shape(mesh_tr)
            sel = om2.MSelectionList()
            sel.add(shp)
            pts = om2.MFnMesh(sel.getDagPath(0)).getPoints(om2.MSpace.kWorld)
            cx, cy, cz = center_w
            dists = sorted(((math.sqrt((pts[vi].x - cx) ** 2 + (pts[vi].y - cy) ** 2 + (pts[vi].z - cz) ** 2), vi) for vi in allowed_verts))
            indices = [vi for _, vi in dists[:min(6, len(dists))]]
            weights = [0.85] * len(indices)

    vtx_list = [f"{mesh_tr}.vtx[{vi}]" for vi in indices]
    cl_def, cl_hdl = cmds.cluster(vtx_list, name=sanitize_maya_name(name), relative=True)
    cmds.xform(cl_hdl, ws=True, pivots=center_w)
    w_vals = [0.0] * n_pts
    for vi, w in zip(indices, weights):
        w_vals[vi] = w
    if indices:
        cmds.setAttr(f"{cl_def}.weightList[0].weights[0:{n_pts-1}]", *w_vals, size=n_pts)
    _tag_owned(cl_def, tag)
    _tag_owned(cl_hdl, tag)
    return cl_def, (cmds.ls(cl_hdl, long=True) or [cl_hdl])[0], w_vals


def _bind_cluster_to_ctrl(cl_def: str, cl_hdl: str, ctrl: str, off_grp: str, name: str, tag: str) -> str:
    """Bind cluster handle to ctrl via a zero-drift bindPreMatrix anchor under off_grp.

    Guarantees:
      - 0.000 cm vertex drift at rest (even when off_grp sits far from world origin);
      - 0.000 cm double-transform when off_grp follows chest/hand Space switches;
      - 1:1 vertex displacement when dragging ctrl OR driving an intermediate SDK group.
    """
    cmds.setAttr(f"{cl_def}.relative", False)
    m_hdl_init = cmds.xform(cl_hdl, q=True, ws=True, matrix=True)
    bpm = cmds.ls(cmds.group(empty=True, name=sanitize_maya_name(f"{name}_BPM"), parent=off_grp), long=True)[0]
    cmds.xform(bpm, ws=True, matrix=m_hdl_init)
    cl_hdl = _safe_parent(cl_hdl, bpm)
    cmds.connectAttr(f"{bpm}.worldInverseMatrix[0]", f"{cl_def}.bindPreMatrix", force=True)
    pc_cl = cmds.parentConstraint(ctrl, cl_hdl, maintainOffset=True)[0]
    cmds.setAttr(f"{cl_hdl}.visibility", 0)
    cmds.setAttr(f"{bpm}.visibility", 0)
    _tag_owned(bpm, tag)
    _tag_owned(pc_cl, tag)
    return cl_hdl


def _attach_localized_shrinkwrap(
    mesh_tr: str,
    prefix: str,
    name: str,
    w_vals: List[float],
    offset_cm: float,
    drive_attr: Optional[str],
    tag: str,
) -> Optional[str]:
    """Attach a shrinkWrap anti-poke shield strictly masked to w_vals so untouched cloth/folds stay 100% intact."""
    body_tr = _find_body_mesh(prefix)
    if not body_tr or not w_vals:
        return None
    try:
        sw_node = cmds.deformer(mesh_tr, type="shrinkWrap", name=sanitize_maya_name(name))[0]
        b_shp = _get_vis_shape(body_tr)
        cmds.connectAttr(f"{b_shp}.worldMesh[0]", f"{sw_node}.targetGeom", force=True)
        cmds.setAttr(f"{sw_node}.projection", 4)  # Closest
        cmds.setAttr(f"{sw_node}.closestIfNoIntersection", True)
        cmds.setAttr(f"{sw_node}.offset", float(offset_cm))
        # Restrict shrinkWrap exclusively to the pin's local cluster influence area!
        cmds.setAttr(f"{sw_node}.weightList[0].weights[0:{len(w_vals)-1}]", *w_vals, size=len(w_vals))
        if drive_attr:
            cmds.connectAttr(drive_attr, f"{sw_node}.envelope", force=True)
        else:
            cmds.setAttr(f"{sw_node}.envelope", 1.0)
        _tag_owned(sw_node, tag)
        return sw_node
    except Exception:
        return None


def _world_bbox_accurate(target: object) -> Tuple[float, float, float, float, float, float]:
    """Compute exact world bbox directly from deformed mesh vertices (never stale on multi-char rigs)."""
    items = [target] if isinstance(target, str) else list(target)
    if items and len(items) == 1 and "." not in items[0]:
        shp = _get_vis_shape(items[0])
        if shp:
            sel = om2.MSelectionList()
            sel.add(shp)
            pts = om2.MFnMesh(sel.getDagPath(0)).getPoints(om2.MSpace.kWorld)
            if pts:
                xs = [float(p.x) for p in pts if math.isfinite(p.x)]
                ys = [float(p.y) for p in pts if math.isfinite(p.y)]
                zs = [float(p.z) for p in pts if math.isfinite(p.z)]
                if xs:
                    return (min(xs), min(ys), min(zs), max(xs), max(ys), max(zs))
    bb = cmds.exactWorldBoundingBox(items)
    return tuple(float(v) for v in bb)


def create_surface_slide_pin(
    target_selection: Optional[object] = None,
    radius_cm: float = 6.0,
    offset_cm: float = 0.20,
    prefix: str = "",
) -> dict:
    """Create a 60fps surface-sliding garment pull pin with localized soft falloff & masked shrinkWrap shield.

    Note: `radius_cm` is applied at creation time to both the soft cluster and shrinkWrap weight mask
    (no static post-creation fake Radius attribute is added; recreate the pin to change radius).
    """
    raw = target_selection if target_selection else (cmds.ls(selection=True, long=True) or [])
    if isinstance(raw, str):
        raw = [raw]
    if not raw:
        raise RuntimeError("请先选中服装顶点/面/网格位置再创建贴皮滑动拉环。")

    first = raw[0]
    mesh_tr = first.split(".")[0]
    mesh_tr = (cmds.ls(mesh_tr, long=True) or [mesh_tr])[0]
    if cmds.nodeType(mesh_tr) == "mesh":
        mesh_tr = (cmds.listRelatives(mesh_tr, parent=True, fullPath=True) or [mesh_tr])[0]

    prefix = _infer_prefix(prefix, mesh_tr)
    fx_grp = _ensure_fx_grp(prefix)
    bb = _world_bbox_accurate(raw)
    center_w = ((bb[0] + bb[3]) * 0.5, (bb[1] + bb[4]) * 0.5, (bb[2] + bb[5]) * 0.5)

    cmds.undoInfo(openChunk=True, chunkName="KK_CreateSlidePin")
    try:
        _disable_body_masks_for_undress(prefix, fx_grp)
        idx = 1
        while cmds.objExists(sanitize_maya_name(f"{prefix}_SlidePin_{idx:02d}_CTRL")):
            idx += 1
        tag = f"SlidePin_{idx:02d}_{mesh_tr.split('|')[-1]}"
        cname = sanitize_maya_name(f"{prefix}_SlidePin_{idx:02d}_CTRL")
        off_grp, ctrl = _make_handle_ring(cname, center_w, max(1.8, float(radius_cm) * 0.35), 17, fx_grp, tag)

        cmds.addAttr(ctrl, longName="SlideTightness", niceName="贴皮护盾强度", attributeType="double", min=0.0, max=1.0, defaultValue=1.0, keyable=True)

        cl_def, cl_hdl, w_vals = _soft_cluster_on_mesh(mesh_tr, center_w, radius_cm, f"{prefix}_SlidePin_{idx:02d}_CL", tag)
        cl_hdl = _bind_cluster_to_ctrl(cl_def, cl_hdl, ctrl, off_grp, f"{prefix}_SlidePin_{idx:02d}", tag)

        sw_node = _attach_localized_shrinkwrap(
            mesh_tr=mesh_tr,
            prefix=prefix,
            name=f"{prefix}_SlidePin_{idx:02d}_SW",
            w_vals=w_vals,
            offset_cm=offset_cm,
            drive_attr=f"{ctrl}.SlideTightness",
            tag=tag,
        )

        chest_j = _find_char_bone(prefix, "cf_j_spine03", "cm_j_spine03", "cf_j_hips")
        hand_l = _find_char_bone(prefix, "cf_j_hand_L", "cm_j_hand_L")
        hand_r = _find_char_bone(prefix, "cf_j_hand_R", "cm_j_hand_R")
        root_g = _ns_node_name(prefix, "ROOT")
        _wire_space_switch(ctrl, off_grp, [chest_j or root_g, hand_l or root_g, hand_r or root_g, root_g])

        cmds.select(ctrl, replace=True)
        return {"ok": True, "ctrl": ctrl, "cluster": cl_def, "shrinkWrap": sw_node, "garment": mesh_tr, "radius_cm": float(radius_cm), "tag": tag}
    finally:
        cmds.undoInfo(closeChunk=True)


def cut_garment_center_zipper(mesh_tr: Optional[str] = None, prefix: str = "") -> dict:
    """Split garment along the **front center seam only** (keeps back 100% intact!) with ZipperOpen (0..1) & shielded L/R pull pins."""
    prefix = _infer_prefix(prefix, mesh_tr)
    garment = _resolve_garment_mesh(mesh_tr, prefix, ("top", "jacket", "coat", "shirt", "bra"))
    fx_grp = _ensure_fx_grp(prefix)
    orig_shp = _get_vis_shape(garment)
    if not orig_shp:
        raise RuntimeError("目标物体缺少可见网格。")

    cmds.undoInfo(openChunk=True, chunkName="KK_CutCenterZipper")
    try:
        _disable_body_masks_for_undress(prefix, fx_grp)
        g_short = garment.split("|")[-1]
        tag = f"Zipper_{g_short}"

        # Detect cut X plane & front threshold directly from actual deformed world vertices (avoids stale exactWorldBoundingBox on multi-char rigs!)
        sel_edges = cmds.filterExpand(sm=32, expand=True) or []
        sel_edge_ids: List[int] = []
        if sel_edges:
            for e_str in sel_edges:
                m_e = re.search(r"\.e\[(\d+)\]", e_str)
                if m_e:
                    sel_edge_ids.append(int(m_e.group(1)))

        orig_pars = cmds.listRelatives(garment, parent=True, fullPath=True) or []
        orig_par = orig_pars[0] if orig_pars else fx_grp

        # Snapshot original skin weights + influences before duplicating
        scs = [h for h in (cmds.listHistory(orig_shp, pdo=True) or []) if cmds.nodeType(h) == "skinCluster"]
        src_infs: List[str] = []
        src_pts = None
        src_w = None
        src_n_inf = 0
        if scs:
            s_sel = om2.MSelectionList()
            s_sel.add(scs[0])
            s_sel.add(orig_shp)
            sc_fn = oma2.MFnSkinCluster(s_sel.getDependNode(0))
            dag = s_sel.getDagPath(1)
            src_infs = [i.fullPathName() for i in sc_fn.influenceObjects()]
            src_pts = np.array([[p.x, p.y, p.z] for p in om2.MFnMesh(dag).getPoints(om2.MSpace.kWorld)], dtype=np.float32)
            wf, src_n_inf = sc_fn.getWeights(dag, om2.MObject.kNullObj)
            src_w = np.asarray(wf, dtype=np.float32).reshape(len(src_pts), src_n_inf)

        # Duplicate intact garment & split ONLY front-center seam edges so the back stays 100% fused!
        zip_mesh = cmds.duplicate(garment, name=sanitize_maya_name(f"{prefix}_{g_short}_ZipGeo"))[0]
        zip_mesh = _safe_parent(zip_mesh, orig_par)
        cmds.delete(zip_mesh, constructionHistory=True)
        z_shp = _get_vis_shape(zip_mesh)
        sel_z = om2.MSelectionList()
        sel_z.add(z_shp)
        fn_z = om2.MFnMesh(sel_z.getDagPath(0))
        pts_z = fn_z.getPoints(om2.MSpace.kWorld)
        xs_z = [float(p.x) for p in pts_z]
        ys_z = [float(p.y) for p in pts_z]
        zs_z = [float(p.z) for p in pts_z]
        gbb = (min(xs_z), min(ys_z), min(zs_z), max(xs_z), max(ys_z), max(zs_z))
        mid_z = (gbb[2] + gbb[5]) * 0.5
        if sel_edge_ids:
            ex_vals = []
            for eid in sel_edge_ids:
                if 0 <= eid < fn_z.numEdges:
                    ev0, ev1 = fn_z.getEdgeVertices(eid)
                    ex_vals.extend([float(pts_z[ev0].x), float(pts_z[ev1].x)])
            cut_x = (sum(ex_vals) / len(ex_vals)) if ex_vals else ((gbb[0] + gbb[3]) * 0.5)
        else:
            cut_x = (gbb[0] + gbb[3]) * 0.5

        seam_edges: List[int] = []
        if sel_edge_ids:
            seam_edges = sorted(set(e for e in sel_edge_ids if 0 <= e < fn_z.numEdges))
        else:
            # Partition front faces ONLY (cz_f >= mid_z) into left (cx_f >= cut_x) and right (cx_f < cut_x)
            front_left_faces = set()
            front_right_faces = set()
            for fi in range(fn_z.numPolygons):
                vids = fn_z.getPolygonVertices(fi)
                nv = max(1, len(vids))
                cx_f = sum(pts_z[v].x for v in vids) / nv
                cz_f = sum(pts_z[v].z for v in vids) / nv
                if cz_f >= mid_z:
                    if cx_f >= cut_x:
                        front_left_faces.add(fi)
                    else:
                        front_right_faces.add(fi)
            it_e = om2.MItMeshEdge(sel_z.getDagPath(0))
            while not it_e.isDone():
                c_faces = it_e.getConnectedFaces()
                has_l = any(int(f) in front_left_faces for f in c_faces)
                has_r = any(int(f) in front_right_faces for f in c_faces)
                if has_l and has_r:
                    seam_edges.append(int(it_e.index()))
                it_e.next()

        if seam_edges:
            cmds.polySplitEdge([f"{zip_mesh}.e[{ei}]" for ei in seam_edges], ch=False)
        else:
            raise RuntimeError("未能在衣服正面找到可剪开的中线边，请手动选中正面中线边后再试。")

        # Refresh mesh stats after polySplitEdge & classify front L/R vertices per face-side so flaps pull apart cleanly
        z_shp2 = _get_vis_shape(zip_mesh)
        sel_z2 = om2.MSelectionList()
        sel_z2.add(z_shp2)
        dag_z2 = sel_z2.getDagPath(0)
        fn_z2 = om2.MFnMesh(dag_z2)
        pts_z2 = fn_z2.getPoints(om2.MSpace.kWorld)
        left_verts = set()
        right_verts = set()
        for fi in range(fn_z2.numPolygons):
            vids = fn_z2.getPolygonVertices(fi)
            nv = max(1, len(vids))
            cx_f = sum(pts_z2[v].x for v in vids) / nv
            cz_f = sum(pts_z2[v].z for v in vids) / nv
            if cz_f >= mid_z:
                tgt_set = left_verts if cx_f >= cut_x else right_verts
                for v in vids:
                    tgt_set.add(int(v))
        # Ensure zero overlap at any remaining unsplit edge (e.g., seam bottom anchor vertex stays anchored)
        shared_seam = left_verts & right_verts
        left_verts -= shared_seam
        right_verts -= shared_seam

        # Rebind skinCluster copying exact nearest-vertex weights from original garment
        if src_infs and src_w is not None and src_pts is not None:
            sc_new = cmds.skinCluster(src_infs, zip_mesh, toSelectedBones=True, maximumInfluences=4, name=sanitize_maya_name(f"{prefix}_{g_short}_Zip_SC"))[0]
            s2 = om2.MSelectionList()
            s2.add(sc_new)
            s2.add(z_shp2)
            sc2_fn = oma2.MFnSkinCluster(s2.getDependNode(0))
            dag2 = s2.getDagPath(1)
            pts2 = np.array([[p.x, p.y, p.z] for p in om2.MFnMesh(dag2).getPoints(om2.MSpace.kWorld)], dtype=np.float32)
            w_out = np.zeros((len(pts2), src_n_inf), dtype=np.float64)
            st_v2 = np.sum(src_pts * src_pts, axis=1)
            s_t = src_pts.T
            for st_i in range(0, len(pts2), 512):
                en_i = min(len(pts2), st_i + 512)
                vc = pts2[st_i:en_i]
                d2 = np.sum(vc * vc, axis=1, keepdims=True) + st_v2[None, :] - 2.0 * (vc @ s_t)
                nn = np.argmin(d2, axis=1)
                w_out[st_i:en_i] = src_w[nn]
            infs2 = [i.fullPathName() for i in sc2_fn.influenceObjects()]
            col_map = {n: ci for ci, n in enumerate(src_infs)}
            w_aligned = np.zeros((len(pts2), len(infs2)), dtype=np.float64)
            for ci2, nm in enumerate(infs2):
                if nm in col_map:
                    w_aligned[:, ci2] = w_out[:, col_map[nm]]
            comp_fn = om2.MFnSingleIndexedComponent()
            v_comp = comp_fn.create(om2.MFn.kMeshVertComponent)
            comp_fn.addElements(list(range(len(pts2))))
            sc2_fn.setWeights(dag2, v_comp, om2.MIntArray(list(range(len(infs2)))), om2.MDoubleArray(w_aligned.ravel().tolist()), True)
            _tag_owned(sc_new, tag)

        _tag_owned(zip_mesh, tag)
        cmds.setAttr(f"{garment}.visibility", False)
        if not cmds.attributeQuery("kkZipOrigHidden", node=garment, exists=True):
            cmds.addAttr(garment, longName="kkZipOrigHidden", attributeType="bool", defaultValue=True, keyable=False)
        cmds.setAttr(f"{garment}.kkZipOrigHidden", True)

        def _flap_seam_center(vset: set, sign_x: float) -> Tuple[float, float, float]:
            if not vset:
                return (cut_x + 1.2 * sign_x, (gbb[1] + gbb[4]) * 0.5, gbb[5])
            near_seam = sorted(vset, key=lambda vi: abs(pts_z2[vi].x - cut_x))[:min(12, len(vset))]
            sx = sum(pts_z2[vi].x for vi in near_seam) / len(near_seam)
            sy = sum(pts_z2[vi].y for vi in near_seam) / len(near_seam)
            sz = max(pts_z2[vi].z for vi in near_seam)
            return (float(sx + 0.8 * sign_x), float(sy), float(sz))

        lc = _flap_seam_center(left_verts, 1.0)
        rc = _flap_seam_center(right_verts, -1.0)

        # Zipper master controller with ZipperOpen (0..1) + L/R peel handles (with localized shrinkWrap shield)
        zc_pos = (cut_x, (lc[1] + rc[1]) * 0.5, max(lc[2], rc[2]) + 3.0)
        z_off, z_ctrl = _make_handle_ring(sanitize_maya_name(f"{prefix}_{g_short}_Zipper_CTRL"), zc_pos, 3.2, 18, fx_grp, tag)
        cmds.addAttr(z_ctrl, longName="ZipperOpen", niceName="拉链拉开进度", attributeType="double", min=0.0, max=1.0, defaultValue=0.0, keyable=True)

        chest_j = _find_char_bone(prefix, "cf_j_spine03", "cm_j_spine03", "cf_j_hips")
        hand_l = _find_char_bone(prefix, "cf_j_hand_L", "cm_j_hand_L")
        hand_r = _find_char_bone(prefix, "cf_j_hand_R", "cm_j_hand_R")
        root_g = _ns_node_name(prefix, "ROOT")
        if chest_j:
            pc_z = cmds.parentConstraint(chest_j, z_off, maintainOffset=True)[0]
            _tag_owned(pc_z, tag)

        pull_ctrls = {}
        for side_s, allowed_vs, seam_pt, dir_x in (("L", left_verts, lc, 1.0), ("R", right_verts, rc, -1.0)):
            p_off, p_ctrl = _make_handle_ring(sanitize_maya_name(f"{prefix}_{g_short}_ZipPull_{side_s}_CTRL"), seam_pt, 2.2, 6 if side_s == "L" else 13, fx_grp, tag)
            cmds.addAttr(p_ctrl, longName="SlideTightness", niceName="贴皮护盾强度", attributeType="double", min=0.0, max=1.0, defaultValue=1.0, keyable=True)
            cl_d, cl_h, w_vals = _soft_cluster_on_mesh(
                zip_mesh, seam_pt, 9.0, f"{prefix}_{g_short}_Zip_{side_s}_CL", tag, allowed_verts=allowed_vs
            )
            _attach_localized_shrinkwrap(
                mesh_tr=zip_mesh,
                prefix=prefix,
                name=f"{prefix}_{g_short}_Zip_{side_s}_SW",
                w_vals=w_vals,
                offset_cm=0.20,
                drive_attr=f"{p_ctrl}.SlideTightness",
                tag=tag,
            )
            sdk_g = cmds.ls(cmds.group(empty=True, name=f"{p_ctrl.split('|')[-1]}_ZipSDK", parent=p_off), long=True)[0]
            cmds.xform(sdk_g, ws=True, translation=seam_pt)
            p_ctrl = cmds.ls(cmds.parent(p_ctrl, sdk_g)[0], long=True)[0]
            cl_h = _bind_cluster_to_ctrl(cl_d, cl_h, p_ctrl, p_off, f"{prefix}_{g_short}_Zip_{side_s}", tag)
            _tag_owned(sdk_g, tag)
            md_z = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_{g_short}_Zip_{side_s}_MD"))
            _tag_owned(md_z, tag)
            cmds.connectAttr(f"{z_ctrl}.ZipperOpen", f"{md_z}.input1X", force=True)
            cmds.setAttr(f"{md_z}.input2X", 6.5 * dir_x)
            cmds.connectAttr(f"{md_z}.outputX", f"{sdk_g}.translateX", force=True)
            _wire_space_switch(p_ctrl, p_off, [chest_j or root_g, hand_l or root_g, hand_r or root_g, root_g])
            pull_ctrls[side_s] = p_ctrl

        cmds.select(z_ctrl, replace=True)
        return {
            "ok": True,
            "zipper_ctrl": z_ctrl,
            "zip_mesh": zip_mesh,
            "left_mesh": zip_mesh,
            "right_mesh": zip_mesh,
            "split_edges": len(seam_edges),
            "pull_ctrls": pull_ctrls,
            "orig_hidden": garment,
            "tag": tag,
        }
    finally:
        cmds.undoInfo(closeChunk=True)


def create_cloth_repel_ball(
    garment_mesh: Optional[str] = None,
    attach_to: Optional[str] = None,
    radius_cm: float = 8.0,
    prefix: str = "",
) -> dict:
    """Create a 60fps directional cloth-repel sphere using a Maya sculpt deformer."""
    prefix = _infer_prefix(prefix, garment_mesh)
    garment = _resolve_garment_mesh(garment_mesh, prefix, ("bot", "skirt", "top", "dress"))
    fx_grp = _ensure_fx_grp(prefix)

    cmds.undoInfo(openChunk=True, chunkName="KK_CreateRepelBall")
    try:
        idx = 1
        while cmds.objExists(sanitize_maya_name(f"{prefix}_RepelBall_{idx:02d}_CTRL")):
            idx += 1
        g_short = garment.split("|")[-1]
        tag = f"RepelBall_{idx:02d}_{g_short}"

        bb = _world_bbox_accurate(garment)
        pos = ((bb[0] + bb[3]) * 0.5, (bb[1] + bb[4]) * 0.5, (bb[2] + bb[5]) * 0.5)
        if attach_to and cmds.objExists(attach_to):
            pos = tuple(float(v) for v in cmds.xform(attach_to, q=True, ws=True, translation=True))

        cname = sanitize_maya_name(f"{prefix}_RepelBall_{idx:02d}_CTRL")
        off_grp, ctrl = _make_handle_ring(cname, pos, max(2.0, float(radius_cm) * 0.5), 14, fx_grp, tag)
        cmds.addAttr(ctrl, longName="RepelEnable", niceName="排斥开关", attributeType="bool", defaultValue=True, keyable=True)
        cmds.addAttr(ctrl, longName="RepelStrength", niceName="拨开强度", attributeType="double", min=0.0, max=20.0, defaultValue=3.5, keyable=True)
        cmds.addAttr(ctrl, longName="RepelRadius", niceName="影响半径", attributeType="double", min=1.0, max=40.0, defaultValue=float(radius_cm), keyable=True)
        for ax in ("X", "Y", "Z"):
            cmds.addAttr(ctrl, longName=f"BiasDir{ax}", niceName=f"偏移方向{ax}", attributeType="double", min=-10.0, max=10.0, defaultValue=(0.0 if ax != "Z" else 0.0), keyable=True)

        # Build core-Maya sculpt deformer (mode="flip", zero Python callbacks)
        sc_res = cmds.sculpt(garment, mode="flip", insideMode="even", maxDisplacement=3.5, dropoffDistance=float(radius_cm), name=sanitize_maya_name(f"{prefix}_RepelBall_{idx:02d}_SCU"))
        sc_def, sc_sph, sc_ori = sc_res[0], sc_res[1], sc_res[2]
        bias_grp = cmds.group(empty=True, name=f"{cname}_BiasGRP", parent=ctrl)
        cmds.connectAttr(f"{ctrl}.BiasDirX", f"{bias_grp}.translateX", force=True)
        cmds.connectAttr(f"{ctrl}.BiasDirY", f"{bias_grp}.translateY", force=True)
        cmds.connectAttr(f"{ctrl}.BiasDirZ", f"{bias_grp}.translateZ", force=True)
        p_sc = cmds.parent(sc_sph, sc_ori, bias_grp)
        sc_sph = cmds.ls(p_sc[0], long=True)[0]
        sc_ori = cmds.ls(p_sc[1], long=True)[0]
        cmds.setAttr(f"{sc_sph}.visibility", 0)
        cmds.setAttr(f"{sc_ori}.visibility", 0)

        cmds.connectAttr(f"{ctrl}.RepelEnable", f"{sc_def}.envelope", force=True)
        disp_attr = "maximumDisplacement" if cmds.attributeQuery("maximumDisplacement", node=sc_def, exists=True) else "maxDisplacement"
        cmds.connectAttr(f"{ctrl}.RepelStrength", f"{sc_def}.{disp_attr}", force=True)
        drop_attr = "dropoffDistance" if cmds.attributeQuery("dropoffDistance", node=sc_def, exists=True) else "dropoff"
        cmds.connectAttr(f"{ctrl}.RepelRadius", f"{sc_def}.{drop_attr}", force=True)
        for nm in (bias_grp, sc_def, sc_sph, sc_ori):
            _tag_owned(nm, tag)

        if attach_to and cmds.objExists(attach_to):
            pc = cmds.parentConstraint(attach_to, off_grp, maintainOffset=True)[0]
            _tag_owned(pc, tag)

        cmds.select(ctrl, replace=True)
        return {"ok": True, "ctrl": ctrl, "sculpt": sc_def, "garment": garment, "tag": tag}
    finally:
        cmds.undoInfo(closeChunk=True)


def setup_ncloth_undress_lower(garment_mesh: Optional[str] = None, prefix: str = "") -> dict:
    """Convert lower garment (shorts/skirt) into low-friction nCloth over bare body nRigid collider."""
    import maya.mel as mel
    prefix = _infer_prefix(prefix, garment_mesh)
    garment = _resolve_garment_mesh(garment_mesh, prefix, ("shorts", "bot", "skirt"))
    body_tr = _find_body_mesh(prefix)
    if not body_tr:
        raise RuntimeError(f"未找到角色 {prefix} 的裸体网格 o_body。")
    fx_grp = _ensure_fx_grp(prefix)

    cmds.undoInfo(openChunk=True, chunkName="KK_SetupNClothUndress")
    try:
        _disable_body_masks_for_undress(prefix, fx_grp)
        g_short = garment.split("|")[-1]
        tag = f"NCloth_{g_short}"

        # Create a live-deforming bare-body nRigid collider (worldMesh -> inMesh with inheritsTransform=False)
        # so the collider follows 100% of body bending, leg splits, and root motion with zero double-transform!
        b_shp = _get_vis_shape(body_tr)
        col_mesh = cmds.duplicate(body_tr, name=sanitize_maya_name(f"{prefix}_{g_short}_BodyCollider"))[0]
        col_mesh = _safe_parent(col_mesh, fx_grp)
        cmds.delete(col_mesh, constructionHistory=True)
        for a in ("tx", "ty", "tz", "rx", "ry", "rz", "sx", "sy", "sz", "inheritsTransform"):
            try:
                cmds.setAttr(f"{col_mesh}.{a}", lock=False)
            except Exception:
                pass
        cmds.setAttr(f"{col_mesh}.inheritsTransform", False)
        cmds.setAttr(f"{col_mesh}.translate", 0.0, 0.0, 0.0)
        cmds.setAttr(f"{col_mesh}.rotate", 0.0, 0.0, 0.0)
        cmds.setAttr(f"{col_mesh}.scale", 1.0, 1.0, 1.0)
        col_shp = _get_vis_shape(col_mesh)
        if b_shp and col_shp:
            # Remove any extra intermediate shapes left by duplicate
            for extra_s in cmds.listRelatives(col_mesh, shapes=True, type="mesh", fullPath=True) or []:
                if extra_s != col_shp:
                    try:
                        cmds.delete(extra_s)
                    except Exception:
                        pass
            try:
                cmds.sets(col_mesh, edit=True, forceElement="initialShadingGroup")
            except Exception:
                pass
            cmds.connectAttr(f"{b_shp}.worldMesh[0]", f"{col_shp}.inMesh", force=True)
        cmds.setAttr(f"{col_mesh}.visibility", False)
        _tag_owned(col_mesh, tag)
        cmds.select(col_mesh, replace=True)
        rigid_nodes = mel.eval("makeCollideNCloth;") or []
        for rn in rigid_nodes:
            r_shp = rn if cmds.nodeType(rn) == "nRigid" else ((cmds.listRelatives(rn, shapes=True, type="nRigid", fullPath=True) or [None])[0])
            if r_shp:
                cmds.setAttr(f"{r_shp}.friction", 0.08)
                cmds.setAttr(f"{r_shp}.stickiness", 0.0)
                cmds.setAttr(f"{r_shp}.thickness", 0.25)
                _tag_owned(r_shp, tag)
            _tag_owned(rn, tag)

        # 2. Live-following working duplicate of garment converted to nCloth
        # Wire garment.worldMesh[0] -> sim_mesh.inMesh (inheritsTransform=False, identity TRS) so
        # inputMeshAttract tracks 100% of live skinned body motion before UndressRelease is animated!
        g_shp = _get_vis_shape(garment)
        sim_mesh = cmds.duplicate(garment, name=sanitize_maya_name(f"{prefix}_{g_short}_SimCloth"))[0]
        sim_mesh = _safe_parent(sim_mesh, fx_grp)
        cmds.delete(sim_mesh, constructionHistory=True)
        for a in ("tx", "ty", "tz", "rx", "ry", "rz", "sx", "sy", "sz", "inheritsTransform"):
            try:
                cmds.setAttr(f"{sim_mesh}.{a}", lock=False)
            except Exception:
                pass
        cmds.setAttr(f"{sim_mesh}.inheritsTransform", False)
        cmds.setAttr(f"{sim_mesh}.translate", 0.0, 0.0, 0.0)
        cmds.setAttr(f"{sim_mesh}.rotate", 0.0, 0.0, 0.0)
        cmds.setAttr(f"{sim_mesh}.scale", 1.0, 1.0, 1.0)
        sim_in_shp = _get_vis_shape(sim_mesh)
        if g_shp and sim_in_shp:
            for extra_s in cmds.listRelatives(sim_mesh, shapes=True, type="mesh", fullPath=True) or []:
                if extra_s != sim_in_shp:
                    try:
                        cmds.delete(extra_s)
                    except Exception:
                        pass
            cmds.connectAttr(f"{g_shp}.worldMesh[0]", f"{sim_in_shp}.inMesh", force=True)

        cmds.setAttr(f"{garment}.visibility", False)
        if not cmds.attributeQuery("kkSimOrigHidden", node=garment, exists=True):
            cmds.addAttr(garment, longName="kkSimOrigHidden", attributeType="bool", defaultValue=True, keyable=False)
        cmds.setAttr(f"{garment}.kkSimOrigHidden", True)
        _tag_owned(sim_mesh, tag)

        cmds.select(sim_mesh, replace=True)
        ncloth_nodes = mel.eval("createNCloth 0;") or []
        nc_shp = None
        for nn in ncloth_nodes:
            _tag_owned(nn, tag)
            if cmds.nodeType(nn) == "nCloth":
                nc_shp = nn
            else:
                sh = cmds.listRelatives(nn, shapes=True, type="nCloth", fullPath=True) or []
                if sh:
                    nc_shp = sh[0]
        if not nc_shp:
            raise RuntimeError("createNCloth 未返回有效 nCloth 节点。")
        _tag_owned(nc_shp, tag)

        # Guarantee live upstream garment mesh drives nCloth.inputMesh (even if createNCloth spawned a fresh Orig shape)
        if g_shp:
            in_plugs = cmds.listConnections(f"{nc_shp}.inputMesh", s=True, d=False, plugs=True) or []
            live_wired = False
            if in_plugs:
                in_node = (cmds.ls(in_plugs[0].split(".", 1)[0], long=True) or [in_plugs[0].split(".", 1)[0]])[0]
                if in_node == g_shp:
                    live_wired = True
                elif cmds.attributeQuery("inMesh", node=in_node, exists=True):
                    up = cmds.listConnections(f"{in_node}.inMesh", s=True, d=False, plugs=True) or []
                    up_node = (cmds.ls(up[0].split(".", 1)[0], long=True) or [""])[0] if up else ""
                    if up_node == g_shp:
                        live_wired = True
                    else:
                        try:
                            cmds.connectAttr(f"{g_shp}.worldMesh[0]", f"{in_node}.inMesh", force=True)
                            live_wired = True
                        except Exception:
                            pass
            if not live_wired:
                try:
                    cmds.connectAttr(f"{g_shp}.worldMesh[0]", f"{nc_shp}.inputMesh", force=True)
                except Exception:
                    pass

        cmds.setAttr(f"{nc_shp}.friction", 0.08)
        cmds.setAttr(f"{nc_shp}.selfCollide", True)
        cmds.setAttr(f"{nc_shp}.thickness", 0.15)
        # Raise nucleus solver precision to eliminate fast-motion cloth poke-through
        for nuc in list(dict.fromkeys(cmds.listConnections(nc_shp, type="nucleus") or [])):
            try:
                cmds.setAttr(f"{nuc}.subSteps", 10)
                cmds.setAttr(f"{nuc}.maxCollisionIterations", 16)
            except Exception:
                pass

        # Master UndressRelease (0..1) -> inputMeshAttract = (1 - UndressRelease)
        bb = _world_bbox_accurate(sim_mesh)
        top_y = bb[4] - 0.5
        c_pos = ((bb[0] + bb[3]) * 0.5, top_y + 3.0, bb[5] + 4.0)
        u_off, u_ctrl = _make_handle_ring(sanitize_maya_name(f"{prefix}_{g_short}_Undress_CTRL"), c_pos, 3.0, 22, fx_grp, tag)
        cmds.addAttr(u_ctrl, longName="UndressRelease", niceName="褪下释放进度", attributeType="double", min=0.0, max=1.0, defaultValue=0.0, keyable=True)
        rev = cmds.createNode("reverse", name=sanitize_maya_name(f"{prefix}_{g_short}_AttRev"))
        _tag_owned(rev, tag)
        cmds.connectAttr(f"{u_ctrl}.UndressRelease", f"{rev}.inputX", force=True)
        cmds.connectAttr(f"{rev}.outputX", f"{nc_shp}.inputMeshAttract", force=True)

        # L/R waist grab handles bound with dynamic transform constraints
        waist_j = _find_char_bone(prefix, "cf_j_waist02", "cm_j_waist02", "cf_j_hips")
        hand_l = _find_char_bone(prefix, "cf_j_hand_L", "cm_j_hand_L")
        hand_r = _find_char_bone(prefix, "cf_j_hand_R", "cm_j_hand_R")
        root_g = _ns_node_name(prefix, "ROOT")
        s_shp = _get_vis_shape(sim_mesh)
        sel_s = om2.MSelectionList()
        sel_s.add(s_shp)
        pts_s = om2.MFnMesh(sel_s.getDagPath(0)).getPoints(om2.MSpace.kWorld)
        handles = {}
        for side_s, x_tgt in (("L", bb[3]), ("R", bb[0])):
            pt_w = (x_tgt, top_y, (bb[2] + bb[5]) * 0.5)
            h_off, h_ctrl = _make_handle_ring(sanitize_maya_name(f"{prefix}_{g_short}_WaistGrab_{side_s}_CTRL"), pt_w, 2.2, 6 if side_s == "L" else 13, fx_grp, tag)
            dists = sorted(((math.sqrt((p.x - pt_w[0]) ** 2 + (p.y - pt_w[1]) ** 2 + (p.z - pt_w[2]) ** 2), vi) for vi, p in enumerate(pts_s)))
            v_sel = [f"{sim_mesh}.vtx[{vi}]" for _, vi in dists[:min(6, len(dists))]]
            cmds.select(v_sel, replace=True)
            dyn_c = mel.eval("createNConstraint transform 0;") or []
            for dn in dyn_c:
                dn = _safe_parent(dn, h_ctrl)
                _tag_owned(dn, tag)
            _wire_space_switch(h_ctrl, h_off, [waist_j or root_g, root_g, hand_l or root_g, hand_r or root_g], enum_names="Waist:World:Hand_L:Hand_R")
            handles[side_s] = h_ctrl

        if waist_j:
            pc_u = cmds.parentConstraint(waist_j, u_off, maintainOffset=True)[0]
            _tag_owned(pc_u, tag)

        cmds.select(u_ctrl, replace=True)
        return {"ok": True, "undress_ctrl": u_ctrl, "ncloth": nc_shp, "sim_mesh": sim_mesh, "collider": col_mesh, "waist_handles": handles, "live_garment_linked": True, "tag": tag}
    finally:
        cmds.undoInfo(closeChunk=True)


def bake_undress_ncloth_to_cache(
    garment_mesh: Optional[str] = None,
    start_frame: Optional[float] = None,
    end_frame: Optional[float] = None,
) -> str:
    """Bake nCloth simulation to an nCache file so playback returns to 60fps."""
    import maya.mel as mel
    if not garment_mesh:
        sel = cmds.ls(selection=True, long=True) or []
        garment_mesh = sel[0] if sel else ""
    if not garment_mesh or not cmds.objExists(garment_mesh):
        raise RuntimeError("请先选中 SimCloth 网格或 nCloth 节点。")

    nc_list = [h for h in (cmds.listHistory(garment_mesh, future=True) or []) + (cmds.listHistory(garment_mesh, future=False) or []) if cmds.nodeType(h) == "nCloth"]
    if not nc_list:
        for shp in cmds.listRelatives(garment_mesh, shapes=True, fullPath=True) or []:
            nc_list.extend(cmds.listConnections(shp, type="nCloth") or [])
    if cmds.nodeType(garment_mesh) == "nCloth":
        nc_list = [garment_mesh]
    nc_list = list(dict.fromkeys(nc_list))
    if not nc_list:
        raise RuntimeError(f"{garment_mesh} 上未找到 nCloth 节点。")
    nc = nc_list[0]

    sf = int(round(start_frame if start_frame is not None else cmds.playbackOptions(q=True, minTime=True)))
    ef = int(round(end_frame if end_frame is not None else cmds.playbackOptions(q=True, maxTime=True)))
    scene_dir = os.path.dirname(cmds.file(q=True, sceneName=True) or "")
    if not scene_dir or not os.path.isdir(scene_dir):
        scene_dir = os.path.join(cmds.internalVar(userTmpDir=True), "kk_ncache")
    cache_dir = os.path.join(scene_dir, "kk_ncache").replace("\\", "/")
    os.makedirs(cache_dir, exist_ok=True)
    cache_name = sanitize_maya_name(f"{nc.split('|')[-1]}_cache")
    cmds.select(nc, replace=True)
    mel.eval(f'doCreateNclothCache 5 {{ "2", "{sf}", "{ef}", "OneFile", "1", "{cache_dir}", "0", "{cache_name}", "0", "add", "0", "1", "1", "0", "1", "mcx" }};')
    cache_xml = os.path.join(cache_dir, f"{cache_name}.xml").replace("\\", "/")
    # Explicitly verify & lock playback to the baked nCache so Maya stops re-solving live
    cf_nodes = list(dict.fromkeys(cmds.listConnections(nc, type="cacheFile") or []))
    for cf in cf_nodes:
        try:
            if cmds.attributeQuery("enable", node=cf, exists=True):
                cmds.setAttr(f"{cf}.enable", True)
        except Exception:
            pass
    if cmds.attributeQuery("playFromCache", node=nc, exists=True):
        try:
            cmds.setAttr(f"{nc}.playFromCache", True)
        except Exception:
            pass
    if not cf_nodes or not os.path.exists(cache_xml):
        raise RuntimeError(f"nCache 烘焙未生成有效缓存文件或节点：{cache_xml}")
    return cache_xml


def duplicate_garment_as_handheld_cloth(garment_mesh: Optional[str] = None, prefix: str = "") -> dict:
    """Duplicate garment at current pose as an independent handheld cloth with grab handle & pinned nCloth."""
    import maya.mel as mel
    prefix = _infer_prefix(prefix, garment_mesh)
    garment = _resolve_garment_mesh(garment_mesh, prefix, ("shorts", "bra", "top", "skirt"))
    fx_grp = _ensure_fx_grp(prefix)

    cmds.undoInfo(openChunk=True, chunkName="KK_HandheldCloth")
    try:
        g_short = garment.split("|")[-1]
        tag = f"Handheld_{g_short}"
        dup = cmds.duplicate(garment, name=sanitize_maya_name(f"{prefix}_{g_short}_Handheld"))[0]
        dup = _safe_parent(dup, fx_grp)
        cmds.delete(dup, constructionHistory=True)
        for a in ("tx", "ty", "tz", "rx", "ry", "rz", "sx", "sy", "sz", "v"):
            try:
                cmds.setAttr(f"{dup}.{a}", lock=False)
            except Exception:
                pass
        cmds.setAttr(f"{dup}.visibility", True)
        _tag_owned(dup, tag)

        bb = _world_bbox_accurate(dup)
        grab_pt = ((bb[0] + bb[3]) * 0.5, bb[4], (bb[2] + bb[5]) * 0.5)
        h_off, h_ctrl = _make_handle_ring(sanitize_maya_name(f"{prefix}_{g_short}_Handheld_CTRL"), grab_pt, 3.0, 17, fx_grp, tag)

        cmds.select(dup, replace=True)
        nc_res = mel.eval("createNCloth 0;") or []
        nc_shp = None
        for nn in nc_res:
            _tag_owned(nn, tag)
            if cmds.nodeType(nn) == "nCloth":
                nc_shp = nn
            else:
                sh = cmds.listRelatives(nn, shapes=True, type="nCloth", fullPath=True) or []
                if sh:
                    nc_shp = sh[0]
        if nc_shp:
            _tag_owned(nc_shp, tag)
            cmds.setAttr(f"{nc_shp}.inputMeshAttract", 0.0)
            cmds.setAttr(f"{nc_shp}.selfCollide", True)

        # Pin top center vertices to handheld grab controller
        s_shp = _get_vis_shape(dup)
        sel_s = om2.MSelectionList()
        sel_s.add(s_shp)
        pts = om2.MFnMesh(sel_s.getDagPath(0)).getPoints(om2.MSpace.kWorld)
        dists = sorted(((math.sqrt((p.x - grab_pt[0]) ** 2 + (p.y - grab_pt[1]) ** 2 + (p.z - grab_pt[2]) ** 2), vi) for vi, p in enumerate(pts)))
        cmds.select([f"{dup}.vtx[{vi}]" for _, vi in dists[:min(6, len(dists))]], replace=True)
        dyn_c = mel.eval("createNConstraint transform 0;") or []
        for dn in dyn_c:
            dn = _safe_parent(dn, h_ctrl)
            _tag_owned(dn, tag)

        hand_l = _find_char_bone(prefix, "cf_j_hand_L", "cm_j_hand_L")
        hand_r = _find_char_bone(prefix, "cf_j_hand_R", "cm_j_hand_R")
        root_g = _ns_node_name(prefix, "ROOT")
        _wire_space_switch(h_ctrl, h_off, [hand_l or root_g, hand_r or root_g, root_g], enum_names="Hand_L:Hand_R:World")
        cmds.select(h_ctrl, replace=True)
        return {"ok": True, "ctrl": h_ctrl, "mesh": dup, "ncloth": nc_shp, "tag": tag}
    finally:
        cmds.undoInfo(closeChunk=True)


def setup_peelable_patch(
    patch_mesh: Optional[str] = None,
    side: str = "L",
    create_default_if_none: bool = True,
    prefix: str = "",
) -> dict:
    """Create a physics-free bend-curling peelable pasty / bandage patch (60fps)."""
    prefix = _infer_prefix(prefix, patch_mesh)
    fx_grp = _ensure_fx_grp(prefix)
    sd = "R" if str(side).upper().startswith("R") else "L"
    tag = f"PeelPatch_{sd}"

    cmds.undoInfo(openChunk=True, chunkName="KK_SetupPeelablePatch")
    try:
        # Locate target nipple position for auto-placement
        nip_j = _find_char_bone(prefix, f"cf_s_bnip025_{sd}", f"cf_j_bnip02_{sd}", f"cf_s_bust03_{sd}", f"cf_j_bust03_{sd}")
        if nip_j:
            np_pos = cmds.xform(nip_j, q=True, ws=True, translation=True)
            p_pos = (float(np_pos[0]), float(np_pos[1]), float(np_pos[2]) + 1.2)
        else:
            p_pos = (6.0 if sd == "L" else -6.0, 112.0, 10.0)

        if patch_mesh and cmds.objExists(patch_mesh):
            mesh = (cmds.ls(patch_mesh, long=True) or [patch_mesh])[0]
            bb = _world_bbox_accurate(mesh)
            p_pos = ((bb[0] + bb[3]) * 0.5, (bb[1] + bb[4]) * 0.5, bb[5])
        elif create_default_if_none:
            mesh = cmds.polyPlane(name=sanitize_maya_name(f"{prefix}_PeelPatch_{sd}_Geo"), w=3.6, h=3.6, sx=8, sy=8, ax=(0, 0, 1), ch=False)[0]
            mesh = _safe_parent(mesh, fx_grp)
            cmds.xform(mesh, ws=True, translation=p_pos)
            # Soft pink/beige standard lambert shader so it's immediately visible
            shd_n = sanitize_maya_name(f"{prefix}_PeelPatch_{sd}_MAT")
            if not cmds.objExists(shd_n):
                shd_n = cmds.shadingNode("lambert", asShader=True, name=shd_n)
                cmds.setAttr(f"{shd_n}.color", 0.96, 0.72, 0.76, type="double3")
                sg_n = cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name=f"{shd_n}_SG")
                cmds.connectAttr(f"{shd_n}.outColor", f"{sg_n}.surfaceShader", force=True)
                _tag_owned(shd_n, tag)
                _tag_owned(sg_n, tag)
            else:
                sg_n = f"{shd_n}_SG"
            cmds.sets(mesh, edit=True, forceElement=sg_n)
            _tag_owned(mesh, tag)
        else:
            raise RuntimeError("请先选中可撕贴片网格。")

        # Controller + moving-crease Bend nonLinear deformer (zero physics, pure 60fps surface-anchored curl!)
        cname = sanitize_maya_name(f"{prefix}_PeelPatch_{sd}_CTRL")
        off_grp, ctrl = _make_handle_ring(cname, p_pos, 2.4, 20 if sd == "L" else 13, fx_grp, tag)
        cmds.addAttr(ctrl, longName="PeelProgress", niceName="撕开卷曲进度", attributeType="double", min=0.0, max=1.0, defaultValue=0.0, keyable=True)
        cmds.addAttr(ctrl, longName="CurlAmount", niceName="卷曲幅度", attributeType="double", min=0.0, max=3.0, defaultValue=1.4, keyable=True)
        cmds.addAttr(ctrl, longName="PeelAngle", niceName="撕开角度", attributeType="double", min=-180.0, max=180.0, defaultValue=0.0, keyable=True)

        bb_p = _world_bbox_accurate(mesh)
        patch_span = max(0.8, float(max(bb_p[4] - bb_p[1], bb_p[3] - bb_p[0])))
        half_span = patch_span * 0.5

        # Wrap patch in peel_grp (only lifts off at the final 0.85 -> 1.0 tail of PeelProgress!)
        peel_grp = cmds.ls(cmds.group(empty=True, name=f"{cname}_PeelSDK", parent=ctrl), long=True)[0]
        cmds.xform(peel_grp, ws=True, translation=p_pos)
        mesh = _safe_parent(mesh, peel_grp)
        _tag_owned(peel_grp, tag)

        # Rotate dir_grp by PeelAngle so crease sweep stays perpendicular to the peel direction
        dir_grp = cmds.ls(cmds.group(empty=True, name=f"{cname}_BendDir", parent=peel_grp), long=True)[0]
        cmds.xform(dir_grp, ws=True, translation=p_pos)
        cmds.connectAttr(f"{ctrl}.PeelAngle", f"{dir_grp}.rotateZ", force=True)
        _tag_owned(dir_grp, tag)

        # Bend handle uses lowBound=0.0, highBound=2.0: region BELOW crease (y <= 0 in bend space) stays 100% FLAT & GLUED to skin!
        bend_def, bend_hdl = cmds.nonLinear(mesh, type="bend", lowBound=0.0, highBound=2.0, curvature=0.0, name=sanitize_maya_name(f"{prefix}_PeelPatch_{sd}_Bend"))
        bend_hdl = cmds.ls(cmds.parent(bend_hdl, dir_grp)[0], long=True)[0]
        cmds.setAttr(f"{bend_hdl}.translate", 0.0, half_span, 0.0)
        cmds.setAttr(f"{bend_hdl}.rotate", 0.0, 90.0, 0.0)
        cmds.setAttr(f"{bend_hdl}.visibility", 0)
        _tag_owned(bend_def, tag)
        _tag_owned(bend_hdl, tag)

        # Sweep crease line from peeling edge (+half_span) to anchored edge (-half_span) over PeelProgress [0 .. 0.90]
        sr_crease = cmds.createNode("setRange", name=sanitize_maya_name(f"{prefix}_PeelCreaseSR_{sd}"))
        cmds.setAttr(f"{sr_crease}.oldMinX", 0.0)
        cmds.setAttr(f"{sr_crease}.oldMaxX", 0.90)
        cmds.setAttr(f"{sr_crease}.minX", half_span)
        cmds.setAttr(f"{sr_crease}.maxX", -half_span)
        cmds.connectAttr(f"{ctrl}.PeelProgress", f"{sr_crease}.valueX", force=True)
        cmds.connectAttr(f"{sr_crease}.outValueX", f"{bend_hdl}.translateY", force=True)

        # curvature = PeelProgress * CurlAmount * -95 deg (with bend_hdl.rotateY=90, negative curvature peels +Z away from skin!)
        md_c1 = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_PeelCurl1_{sd}"))
        cmds.connectAttr(f"{ctrl}.PeelProgress", f"{md_c1}.input1X", force=True)
        cmds.connectAttr(f"{ctrl}.CurlAmount", f"{md_c1}.input2X", force=True)
        md_c2 = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_PeelCurl2_{sd}"))
        cmds.connectAttr(f"{md_c1}.outputX", f"{md_c2}.input1X", force=True)
        cmds.setAttr(f"{md_c2}.input2X", -95.0)
        cmds.connectAttr(f"{md_c2}.outputX", f"{bend_def}.curvature", force=True)

        # Keep anchored edge strictly glued (dz=0) until PeelProgress > 0.85, then gently detach outward (+Z) at 0.85 -> 1.0
        sr_lift = cmds.createNode("setRange", name=sanitize_maya_name(f"{prefix}_PeelLiftSR_{sd}"))
        cmds.setAttr(f"{sr_lift}.oldMinX", 0.85)
        cmds.setAttr(f"{sr_lift}.oldMaxX", 1.0)
        cmds.setAttr(f"{sr_lift}.minX", 0.0)
        cmds.setAttr(f"{sr_lift}.maxX", 2.2)
        cmds.setAttr(f"{sr_lift}.oldMinY", 0.85)
        cmds.setAttr(f"{sr_lift}.oldMaxY", 1.0)
        cmds.setAttr(f"{sr_lift}.minY", 0.0)
        cmds.setAttr(f"{sr_lift}.maxY", -0.5)
        cmds.connectAttr(f"{ctrl}.PeelProgress", f"{sr_lift}.valueX", force=True)
        cmds.connectAttr(f"{ctrl}.PeelProgress", f"{sr_lift}.valueY", force=True)
        cmds.connectAttr(f"{sr_lift}.outValueX", f"{peel_grp}.translateZ", force=True)
        cmds.connectAttr(f"{sr_lift}.outValueY", f"{peel_grp}.translateY", force=True)
        for nm in (sr_crease, md_c1, md_c2, sr_lift):
            _tag_owned(nm, tag)

        bust_j = _find_char_bone(prefix, f"cf_s_bust03_{sd}", f"cf_j_bust03_{sd}", "cf_j_spine03", "cm_j_spine03")
        hand_l = _find_char_bone(prefix, "cf_j_hand_L", "cm_j_hand_L")
        hand_r = _find_char_bone(prefix, "cf_j_hand_R", "cm_j_hand_R")
        root_g = _ns_node_name(prefix, "ROOT")
        _wire_space_switch(ctrl, off_grp, [bust_j or root_g, hand_l or root_g, hand_r or root_g, root_g], attr_name="AttachToHand")

        cmds.select(ctrl, replace=True)
        return {"ok": True, "ctrl": ctrl, "mesh": mesh, "bend": bend_def, "tag": tag}
    finally:
        cmds.undoInfo(closeChunk=True)


def cleanup_undress_fx(prefix: str = "", garment_mesh: Optional[str] = None) -> dict:
    """Remove all kkUndressOwned FX nodes (optionally scoped to garment_mesh) and restore BodyAlphaMask/AutoFitBody."""
    prefix = _infer_prefix(prefix, garment_mesh)
    fx_grp = sanitize_maya_name(f"{prefix}_UndressFX_GRP")
    removed = 0
    restored_masks = False
    target_key = garment_mesh.split("|")[-1] if garment_mesh else ""

    cmds.undoInfo(openChunk=True, chunkName="KK_CleanupUndressFX")
    try:
        # Delete matching tagged nodes (skip ROOT_FX group until full cleanup)
        all_tagged = []
        for n in cmds.ls(long=True) or []:
            if cmds.attributeQuery("kkUndressOwned", node=n, exists=True) and cmds.getAttr(f"{n}.kkUndressOwned"):
                tag_val = cmds.getAttr(f"{n}.kkUndressTag") if cmds.attributeQuery("kkUndressTag", node=n, exists=True) else ""
                if tag_val == "ROOT_FX":
                    continue
                if target_key and target_key not in str(tag_val):
                    continue
                all_tagged.append(n)

        # Delete constraints & deformers first, then transforms/shapes
        for n in sorted(all_tagged, key=lambda x: (0 if cmds.nodeType(x) in ("parentConstraint", "orientConstraint", "scaleConstraint", "shrinkWrap", "cluster", "sculpt", "nonLinear", "nCloth", "nRigid", "dynamicConstraint") else 1)):
            if cmds.objExists(n):
                try:
                    cmds.delete(n)
                    removed += 1
                except Exception:
                    pass

        # Unhide any originals hidden by zipper or nCloth setup
        for tr in cmds.ls(type="transform", long=True) or []:
            for flag in ("kkZipOrigHidden", "kkSimOrigHidden"):
                if cmds.attributeQuery(flag, node=tr, exists=True) and cmds.getAttr(f"{tr}.{flag}"):
                    if target_key and target_key not in tr:
                        continue
                    try:
                        cmds.setAttr(f"{tr}.visibility", True)
                        cmds.deleteAttr(f"{tr}.{flag}")
                    except Exception:
                        pass

        # If no FX children remain under UndressFX_GRP, restore BodyAlphaMask & AutoFitBody and delete group
        if cmds.objExists(fx_grp):
            rem = cmds.listRelatives(fx_grp, children=True) or []
            if not target_key or not rem:
                _restore_body_masks_after_cleanup(prefix, fx_grp)
                restored_masks = True
                cmds.delete(fx_grp)
                removed += 1

        return {"ok": True, "prefix": prefix, "removed_nodes": removed, "restored_masks": restored_masks}
    finally:
        cmds.undoInfo(closeChunk=True)
