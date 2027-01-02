"""Core Maya OpenMaya v2 Importer for KK_MayaExporter v2 asset bundles.

Imports:
1. Skeleton (exact Unity->Maya world pos/rot, keyed by unique Unity InstanceID)
2. Materials & textures (standardSurface or lambert)
3. Base parts (Body, Head, Hair) + sparse BlendShapes + fast MFnSkinCluster weights
4. Multi-outfit slots (Clothes On/Half states + Skinned & Rigid Accessories)
5. Optional HumanIK (HIK) Characterization + Control Rig
6. Optional DG-driven Outfit Switcher (CTRL_Outfit) + Body Alpha Mask switching
7. Optional DG-driven Facial Expression Controller (CTRL_Face)
8. Optional DynamicBone -> Maya nHair / FK Physics Rig (CTRL_Physics)
"""

import json
import os
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple

import maya.api.OpenMaya as om2
import maya.api.OpenMayaAnim as oma2
import maya.cmds as cmds

from .auto_skin import (
    make_imp_ledger_entry,
    normalize_ledger_entry,
    sanitize_skeleton_and_skin_weights,
)
from .controllers import (
    build_accessory_grabbable_controllers,
    build_facial_controller,
    build_intimate_and_nipple_driver,
    build_outfit_controller,
    build_overhead_master_controller,
    build_tiered_prop_rig,
)
from .ctrl_facial_panel import build_facial_panel
from .ctrl_skirt_lift import build_skirt_auto_lift
from .kmesh_io import (
    DEFAULT_SCALE,
    KMeshData,
    extract_clean_trs_from_maya_matrix,
    quat_to_euler_xyz_deg,
    read_kmesh,
    unity_matrix16_to_maya,
    unity_pos_to_maya,
    unity_quat_to_maya,
)
from . import materials as _materials
from .materials import build_materials, name_to_maya_prefix, sanitize_maya_name, setup_anime_viewport
from .physics import build_secondary_and_physics_rig
from .rig_adv import build_official_adv_rig
from .rig_adv_style import build_adv_style_rig
from .rig_hik import build_humanik_rig


@dataclass
class ImportOptions:
    scale: float = DEFAULT_SCALE
    shader_type: str = "animeToon"  # 'animeToon', 'standardSurface', or 'lambert'
    rig_mode: str = "adv_style"  # 'adv_style', 'adv_official', 'hik', or 'none'
    build_hik: bool = False         # Legacy flag kept for backwards compatibility
    hik_control_rig: bool = True
    build_outfit_ctrl: bool = True
    build_face_ctrl: bool = True
    build_secondary_fk: bool = True
    enable_clothes_acc_physics: bool = False  # Main-chain load reduction: pure FK by default
    build_physics: bool = True               # Legacy alias
    build_internal_canal: bool = True        # Auto-attach 14cm dynamic skin-to-crimson canal
    physics_mode: str = "fk_plus_dyn"        # 'fk_only' or 'fk_plus_dyn'
    selected_slots: Optional[List[int]] = None  # None = import all slots in manifest
    smooth_face_normals: bool = True         # Cartoon smooth face normals before BS/SkinCluster
    apply_current_pose: bool = False         # Optional: apply exported current_pose.json after rig build
    auto_fix_high_heels: bool = True         # Auto-detect high heels and ground feet flat at Y=0
    iris_forward_push_cm: float = 0.03       # Gentle anti-Z-fighting offset (reduced from 0.12 to avoid pressing low eyebrows)
    use_namespace: bool = False              # Optional per-character namespace isolation (guarded with try..finally)
    build_vp2_outlines: bool = False         # Optional VP2 inverted-hull toon outlines after import
    vp2_outline_thickness: float = 0.08      # Default VP2 outline thickness when build_vp2_outlines=True
    build_skirt_auto_lift: bool = True       # Auto-lift skirt FK panels driven by thigh motion (pure DG)
    build_facial_panel: bool = True          # 3D wireframe-sphere slider facial panel (unified with Biaoqing_Mianban)


@dataclass
class ImportResult:
    root_group: str = ""
    char_name: str = ""
    prefix: str = ""
    rig_type: str = ""
    rig_main: Optional[str] = None
    hik_character: Optional[str] = None
    outfit_ctrl: Optional[str] = None
    face_ctrl: Optional[str] = None
    face_sliders: Dict[str, str] = field(default_factory=dict)
    on_face_grp: Optional[str] = None
    on_face_ctrls: Dict[str, str] = field(default_factory=dict)
    overhead_ctrl: Optional[str] = None
    intimate_ctrl: Optional[str] = None
    physics_ctrl: Optional[str] = None
    fk_chains: List[dict] = field(default_factory=list)
    bone_count: int = 0
    mesh_count: int = 0
    blendshape_meshes: int = 0
    warnings: List[str] = field(default_factory=list)
    extra: Dict[str, object] = field(default_factory=dict)


def _load_json(path: str) -> dict:
    if not path or not os.path.isfile(path):
        return {}
    with open(path, "r", encoding="utf-8-sig") as f:
        return json.load(f)


def _create_skeleton(
    skeleton_data: dict,
    skel_grp: str,
    prefix: str,
    scale: float,
    unit_scale: Optional[float] = None,
    out_ledger: Optional[List[dict]] = None,
) -> Tuple[Dict[int, str], Dict[str, str]]:
    """Build Maya joint hierarchy from skeleton.json (v5.0 worldMatrix + v4.7 wpos/wrot fallback)."""
    bones = skeleton_data.get("bones", [])
    bone_id_to_node: Dict[int, str] = {}
    bone_name_to_node: Dict[str, str] = {}
    eff_scale = float(unit_scale if unit_scale is not None else scale)

    for b in bones:
        bid = int(b["id"])
        pid = b.get("parentId")
        raw_name = str(b.get("name", f"bone_{bid}"))
        jnt_short = sanitize_maya_name(raw_name, "joint")

        parent_node = skel_grp
        if pid is not None and int(pid) in bone_id_to_node:
            parent_node = bone_id_to_node[int(pid)]

        cmds.select(parent_node, replace=True)
        cmds.joint(name=jnt_short)
        sel_now = cmds.ls(selection=True, long=True)
        if not sel_now:
            raise RuntimeError(f"Failed to create joint '{jnt_short}' under '{parent_node}'")
        jnt_full = sel_now[0]

        wm = b.get("worldMatrix")
        det_m = 1.0
        if isinstance(wm, (list, tuple)) and len(wm) == 16:
            m_maya, det_m = unity_matrix16_to_maya(wm, scale=eff_scale)
            pos, euler, _det_raw, is_sing = extract_clean_trs_from_maya_matrix(m_maya, lossy_scale=b.get("lossyScale"))
            if is_sing:
                pos = unity_pos_to_maya(b.get("wpos", [0.0, 0.0, 0.0]), eff_scale)
                euler = quat_to_euler_xyz_deg(unity_quat_to_maya(b.get("wrot", [0.0, 0.0, 0.0, 1.0])))
                if out_ledger is not None:
                    out_ledger.append(make_imp_ledger_entry(
                        "IMP_SKEL_SINGULAR_MATRIX", raw_name,
                        "骨骼 worldMatrix 奇异，回退使用 wpos/wrot", "fallback_wpos_wrot",
                        severity="warn", recoverable=True,
                    ))
        else:
            pos = unity_pos_to_maya(b.get("wpos", [0.0, 0.0, 0.0]), eff_scale)
            mquat = unity_quat_to_maya(b.get("wrot", [0.0, 0.0, 0.0, 1.0]))
            euler = quat_to_euler_xyz_deg(mquat)

        cmds.xform(jnt_full, ws=True, translation=pos)
        cmds.xform(jnt_full, ws=True, rotation=euler)
        # Keep unit scale and disable segmentScaleCompensate to prevent shear during animation
        cmds.setAttr(f"{jnt_full}.scale", 1.0, 1.0, 1.0)
        cmds.setAttr(f"{jnt_full}.segmentScaleCompensate", 0)
        cmds.setAttr(f"{jnt_full}.radius", 1.2)

        if bool(b.get("hasNegativeScale", False)) or det_m < -1e-6:
            try:
                cmds.addAttr(jnt_full, longName="kkNegativeScale", attributeType="bool", defaultValue=True, keyable=False)
                cmds.setAttr(f"{jnt_full}.kkNegativeScale", True)
                ls_val = b.get("lossyScale")
                if isinstance(ls_val, (list, tuple)) and len(ls_val) == 3:
                    cmds.addAttr(jnt_full, longName="kkLossyScale", attributeType="double3", keyable=False)
                    cmds.setAttr(f"{jnt_full}.kkLossyScale", float(ls_val[0]), float(ls_val[1]), float(ls_val[2]), type="double3")
            except Exception:
                pass
        if isinstance(b.get("abmx"), dict):
            try:
                cmds.addAttr(jnt_full, longName="kkHasAbmx", attributeType="bool", defaultValue=True, keyable=False)
                cmds.setAttr(f"{jnt_full}.kkHasAbmx", True)
            except Exception:
                pass

        bone_id_to_node[bid] = jnt_full
        if raw_name not in bone_name_to_node:
            bone_name_to_node[raw_name] = jnt_full

    return bone_id_to_node, bone_name_to_node


def _tag_part_v5_attrs(mesh_tr: str, part_meta: dict) -> None:
    """Tag v5.0 part metadata (assetClass, isMainHairSlot, negativeScale) onto Maya mesh transform."""
    if not mesh_tr or not cmds.objExists(mesh_tr):
        return
    try:
        pid = str(part_meta.get("id", part_meta.get("name", "")))
        if not cmds.attributeQuery("kkPartId", node=mesh_tr, exists=True):
            cmds.addAttr(mesh_tr, longName="kkPartId", dataType="string", keyable=False)
        cmds.setAttr(f"{mesh_tr}.kkPartId", pid, type="string")

        ac = str(part_meta.get("assetClass", "") or "")
        if ac:
            if not cmds.attributeQuery("kkAssetClass", node=mesh_tr, exists=True):
                cmds.addAttr(mesh_tr, longName="kkAssetClass", dataType="string", keyable=False)
            cmds.setAttr(f"{mesh_tr}.kkAssetClass", ac, type="string")

        ss = part_meta.get("sourceSlot") if isinstance(part_meta.get("sourceSlot"), dict) else {}
        if bool(ss.get("isMainHairSlot", False)):
            if not cmds.attributeQuery("kkIsMainHairSlot", node=mesh_tr, exists=True):
                cmds.addAttr(mesh_tr, longName="kkIsMainHairSlot", attributeType="bool", defaultValue=True, keyable=False)
            cmds.setAttr(f"{mesh_tr}.kkIsMainHairSlot", True)

        ns = part_meta.get("negativeScale") if isinstance(part_meta.get("negativeScale"), dict) else {}
        if bool(ns.get("isMirrored", False)):
            if not cmds.attributeQuery("kkNegativeScale", node=mesh_tr, exists=True):
                cmds.addAttr(mesh_tr, longName="kkNegativeScale", attributeType="bool", defaultValue=True, keyable=False)
            cmds.setAttr(f"{mesh_tr}.kkNegativeScale", True)
            if not cmds.attributeQuery("kkWindingFlipped", node=mesh_tr, exists=True):
                cmds.addAttr(mesh_tr, longName="kkWindingFlipped", attributeType="bool", defaultValue=False, keyable=False)
            cmds.setAttr(f"{mesh_tr}.kkWindingFlipped", bool(ns.get("windingFlipped", False)))
    except Exception:
        pass


def _apply_export_inactive_guard(mesh_tr: str, part_meta: dict) -> None:
    """Hide sub-meshes exported with active==False and tag kkExportInactive=True."""
    if not mesh_tr or not cmds.objExists(mesh_tr):
        return
    if not bool(part_meta.get("active", True)):
        cmds.setAttr(f"{mesh_tr}.visibility", 0)
        if not cmds.attributeQuery("kkExportInactive", node=mesh_tr, exists=True):
            cmds.addAttr(
                mesh_tr,
                longName="kkExportInactive",
                attributeType="bool",
                defaultValue=True,
                keyable=False,
            )
        cmds.setAttr(f"{mesh_tr}.kkExportInactive", True)


def _collect_winding_flipped_meshes(part_records: List[Tuple[dict, str]]) -> List[str]:
    """Collect deduplicated full DAG paths for meshes with `negativeScale.windingFlipped == True`."""
    out: List[str] = []
    seen = set()
    for p_meta, m_tr in part_records:
        if not m_tr or not cmds.objExists(m_tr):
            continue
        ns = p_meta.get("negativeScale") if isinstance(p_meta.get("negativeScale"), dict) else {}
        if not bool(ns.get("windingFlipped", False)):
            continue
        fp = (cmds.ls(m_tr, long=True) or [m_tr])[0]
        if fp not in seen:
            seen.add(fp)
            out.append(fp)
    return out


def build_imported_vp2_outlines(res: ImportResult, thickness: float = 0.08, **kwargs) -> dict:
    """Build VP2 toon outlines for an imported character/prop, forwarding winding_flipped_meshes & shader_map."""
    fn = getattr(_materials, "build_vp2_toon_outlines", None)
    if not callable(fn):
        return {}
    wfm = res.extra.get("winding_flipped_meshes") if isinstance(res.extra, dict) else None
    smap = res.extra.get("shader_map") if isinstance(res.extra, dict) else None
    return fn(
        res.prefix,
        thickness=thickness,
        winding_flipped_meshes=wfm,
        shader_map=smap,
        **kwargs,
    )


def _mk_group(name: str, parent: Optional[str] = None) -> str:
    if parent:
        g = cmds.group(empty=True, name=name, parent=parent)
        p_full = cmds.ls(parent, long=True)[0]
        return f"{p_full}|{g.split('|')[-1]}"
    g = cmds.group(empty=True, name=name)
    return cmds.ls(g, long=True)[0]


def _get_visible_mesh_shape_dag(mesh_tr: str) -> om2.MDagPath:
    """Return the non-intermediate mesh shape MDagPath beneath a transform."""
    sel = om2.MSelectionList()
    sel.add(mesh_tr)
    dag = sel.getDagPath(0)
    num_shapes = dag.numberOfShapesDirectlyBelow()
    for i in range(num_shapes):
        child = om2.MDagPath(dag)
        child.extendToShape(i)
        if not om2.MFnDagNode(child).isIntermediateObject:
            return child
    dag.extendToShape(0)
    return dag


def _create_maya_mesh(kmesh: KMeshData, mesh_name: str, parent_grp: str) -> Tuple[Optional[str], Optional[om2.MDagPath]]:
    """Create a Maya polygon mesh directly via OpenMaya v2 with exact vertex order."""
    poly_counts = om2.MIntArray()
    poly_connects = om2.MIntArray()
    for sm in kmesh.submeshes:
        tri_count = len(sm.indices) // 3
        for _ in range(tri_count):
            poly_counts.append(3)
        for idx in sm.indices:
            poly_connects.append(idx)

    if len(poly_counts) == 0:
        return None, None

    parent_full = cmds.ls(parent_grp, long=True)[0]
    xform = cmds.createNode("transform", name=sanitize_maya_name(mesh_name), parent=parent_full)
    xform_full = f"{parent_full}|{xform.split('|')[-1]}"

    sel = om2.MSelectionList()
    sel.add(xform_full)
    xform_mobj = sel.getDependNode(0)

    points = om2.MPointArray([om2.MPoint(v[0], v[1], v[2]) for v in kmesh.vertices])

    mesh_fn = om2.MFnMesh()
    shape_mobj = mesh_fn.create(points, poly_counts, poly_connects, parent=xform_mobj)
    mesh_fn.setName(xform.split("|")[-1] + "Shape")

    # Assign UVs (1:1 per vertex) — UV0 (map1) + v2 extra UV sets (uv2=nipples, uv3=underhair, uv4=extra)
    if kmesh.uvs and len(kmesh.uvs) == len(kmesh.vertices):
        u_arr = [uv[0] for uv in kmesh.uvs]
        v_arr = [uv[1] for uv in kmesh.uvs]
        mesh_fn.setUVs(u_arr, v_arr)
        mesh_fn.assignUVs(poly_counts, poly_connects)

    if kmesh.extra_uvs:
        for ch_idx, uv_list in sorted(kmesh.extra_uvs.items()):
            if len(uv_list) != len(kmesh.vertices):
                continue
            uv_set_name = f"uv{ch_idx}"
            try:
                mesh_fn.createUVSet(uv_set_name)
                u_arr = [uv[0] for uv in uv_list]
                v_arr = [uv[1] for uv in uv_list]
                mesh_fn.setUVs(u_arr, v_arr, uv_set_name)
                mesh_fn.assignUVs(poly_counts, poly_connects, uv_set_name)
            except Exception:
                pass

    # Assign smooth vertex normals
    if kmesh.normals and len(kmesh.normals) == len(kmesh.vertices):
        try:
            n_vecs = om2.MVectorArray([om2.MVector(n[0], n[1], n[2]) for n in kmesh.normals])
            v_ids = list(range(len(kmesh.vertices)))
            mesh_fn.setVertexNormals(n_vecs, v_ids)
        except Exception:
            pass

    mesh_fn.updateSurface()

    shape_dag = om2.MDagPath.getAPathTo(shape_mobj)
    return xform_full, shape_dag


def _assign_submesh_materials(
    mesh_tr: str,
    kmesh: KMeshData,
    sg_map: Dict[int, str],
) -> List[int]:
    """Assign Maya ShadingGroups per submesh face range. Returns used material indices."""
    used_mats: List[int] = []
    if not kmesh.submeshes:
        return used_mats

    if len(kmesh.submeshes) == 1:
        mi = kmesh.submeshes[0].material_index
        sg = sg_map.get(mi)
        if sg and cmds.objExists(sg):
            cmds.sets(mesh_tr, edit=True, forceElement=sg)
            used_mats.append(mi)
        return used_mats

    face_cursor = 0
    for sm in kmesh.submeshes:
        tri_cnt = len(sm.indices) // 3
        if tri_cnt <= 0:
            continue
        mi = sm.material_index
        sg = sg_map.get(mi)
        if sg and cmds.objExists(sg):
            end_f = face_cursor + tri_cnt - 1
            cmds.sets(f"{mesh_tr}.f[{face_cursor}:{end_f}]", edit=True, forceElement=sg)
            if mi not in used_mats:
                used_mats.append(mi)
        face_cursor += tri_cnt
    return used_mats


def _apply_blendshapes(
    mesh_tr: str,
    kmesh: KMeshData,
    prefix: str,
) -> Optional[Tuple[str, Dict[str, str]]]:
    """Create a Maya blendShape deformer by injecting sparse vertex deltas directly.

    Direct inputComponentsTarget + inputPointsTarget injection avoids live-connected
    temp mesh history (which can accidentally bake zero deltas on deletion) and is
    10x faster than duplicating target meshes.
    """
    if not kmesh.blendshapes:
        return None

    short = mesh_tr.split("|")[-1]
    bs_node = cmds.blendShape(mesh_tr, name=sanitize_maya_name(f"{short}_BS"), frontOfChain=True)[0]

    name_map: Dict[str, str] = {}
    used_aliases = set()
    v_cnt = len(kmesh.vertices)

    for idx, bs in enumerate(kmesh.blendshapes):
        # Register weight slot first
        cmds.setAttr(f"{bs_node}.weight[{idx}]", 0.0)

        # Inject sparse object-space deltas directly into target item 6000 (weight = 1.0)
        if bs.indices and bs.deltas:
            comp_list: List[str] = []
            pt_list: List[Tuple[float, float, float, float]] = []
            for vi, dv in zip(bs.indices, bs.deltas):
                if 0 <= vi < v_cnt:
                    comp_list.append(f"vtx[{vi}]")
                    pt_list.append((float(dv[0]), float(dv[1]), float(dv[2]), 1.0))
            if comp_list:
                item_plug = f"{bs_node}.inputTarget[0].inputTargetGroup[{idx}].inputTargetItem[6000]"
                cmds.setAttr(f"{item_plug}.inputComponentsTarget", len(comp_list), *comp_list, type="componentList")
                cmds.setAttr(f"{item_plug}.inputPointsTarget", len(pt_list), *pt_list, type="pointArray")

        # Assign clean full alias attribute name (preserving eye_/kuti_/mayu_ prefix)
        alias = sanitize_maya_name(bs.name, f"bs_{idx}")
        if alias in used_aliases:
            alias = f"{alias}_{idx}"
        used_aliases.add(alias)
        try:
            cmds.aliasAttr(alias, f"{bs_node}.weight[{idx}]")
            name_map[bs.name] = alias
        except Exception:
            name_map[bs.name] = f"weight[{idx}]"

    return bs_node, name_map


def _apply_skin_weights(
    mesh_tr: str,
    mesh_shape_dag: om2.MDagPath,
    kmesh: KMeshData,
    bone_id_to_node: Dict[int, str],
) -> Optional[str]:
    """Bind skinCluster and write exact weights in one MFnSkinCluster.setWeights call."""
    if not kmesh.bone_ids or not kmesh.weight_values:
        return None

    # Map kmesh bone index -> Maya joint full path (deduplicated)
    valid_joints: List[str] = []
    joint_seen = set()
    kidx_to_joint: Dict[int, str] = {}

    for ki, bid in enumerate(kmesh.bone_ids):
        jnt = bone_id_to_node.get(bid)
        if jnt and cmds.objExists(jnt):
            kidx_to_joint[ki] = jnt
            if jnt not in joint_seen:
                joint_seen.add(jnt)
                valid_joints.append(jnt)

    if not valid_joints:
        return None

    short = mesh_tr.split("|")[-1]
    skin_method = 2 if "o_body" in short.lower() else 0
    skin_node = cmds.skinCluster(
        valid_joints,
        mesh_tr,
        name=sanitize_maya_name(f"{short}_skinCluster"),
        toSelectedBones=True,
        bindMethod=0,
        skinMethod=skin_method,
        normalizeWeights=1,
        maximumInfluences=4,
        dropoffRate=4.0,
    )[0]

    sel = om2.MSelectionList()
    sel.add(skin_node)
    skin_mobj = sel.getDependNode(0)
    skin_fn = oma2.MFnSkinCluster(skin_mobj)

    # Query exact influence order inside the skinCluster
    inf_dags = skin_fn.influenceObjects()
    num_inf = len(inf_dags)
    jnt_path_to_inf_idx: Dict[str, int] = {}
    for i in range(num_inf):
        jnt_path_to_inf_idx[inf_dags[i].fullPathName()] = i

    kidx_to_inf_idx: Dict[int, int] = {}
    for ki, jnt in kidx_to_joint.items():
        if jnt in jnt_path_to_inf_idx:
            kidx_to_inf_idx[ki] = jnt_path_to_inf_idx[jnt]

    v_cnt = len(kmesh.vertices)
    import numpy as np
    bi_np = np.asarray(kmesh.weight_bone_indices, dtype=np.int32).reshape(v_cnt, 4)
    wv_np = np.asarray(kmesh.weight_values, dtype=np.float64).reshape(v_cnt, 4)
    max_ki = max(kidx_to_inf_idx.keys(), default=0)
    lut = np.full(max(max_ki + 1, int(bi_np.max()) + 1 if v_cnt > 0 else 1), -1, dtype=np.int32)
    for ki, inf_i in kidx_to_inf_idx.items():
        lut[ki] = inf_i

    mapped_inf = np.where((bi_np >= 0) & (bi_np < len(lut)), lut[np.clip(bi_np, 0, len(lut) - 1)], -1)
    valid_w = (wv_np > 1e-4) & (mapped_inf >= 0)
    W_np = np.zeros((v_cnt, num_inf), dtype=np.float64)
    rows = np.repeat(np.arange(v_cnt, dtype=np.int32), 4)[valid_w.ravel()]
    cols = mapped_inf.ravel()[valid_w.ravel()]
    vals = wv_np.ravel()[valid_w.ravel()]
    np.add.at(W_np, (rows, cols), vals)

    row_sums = W_np.sum(axis=1, keepdims=True)
    zero_rows = row_sums[:, 0] <= 1e-6
    if np.any(zero_rows):
        W_np[zero_rows, 0] = 1.0
        row_sums[zero_rows, 0] = 1.0
    W_np /= row_sums
    weights_flat = W_np.ravel().tolist()

    # Refresh visible (non-intermediate) shape DAG path after skinCluster/blendShape
    deformed_dag = _get_visible_mesh_shape_dag(mesh_tr)

    comp_fn = om2.MFnSingleIndexedComponent()
    vert_comp = comp_fn.create(om2.MFn.kMeshVertComponent)
    comp_fn.addElements(list(range(v_cnt)))

    inf_indices = om2.MIntArray(list(range(num_inf)))
    weights_arr = om2.MDoubleArray(weights_flat)
    skin_fn.setWeights(deformed_dag, vert_comp, inf_indices, weights_arr, normalize=True)

    if skin_method == 2:
        try:
            bend_kw = ("leg01", "forearm01", "arm00", "arm01", "thigh00", "thigh01", "shoulder")
            bend_inf_indices = []
            for i in range(num_inf):
                short_n = inf_dags[i].fullPathName().split("|")[-1].lower()
                # Explicitly exclude non-uniform scale body bones (cf_s_*/cm_s_*); allow only j/d joints
                if "cf_s_" in short_n or "cm_s_" in short_n:
                    continue
                if not any(tag in short_n for tag in ("cf_j_", "cm_j_", "cf_d_", "cm_d_")):
                    continue
                if any(k in short_n for k in bend_kw):
                    bend_inf_indices.append(i)
            if bend_inf_indices:
                dq_weights = om2.MDoubleArray(v_cnt, 0.0)
                for vi in range(v_cnt):
                    row_base = vi * num_inf
                    bsum = sum(weights_flat[row_base + bi] for bi in bend_inf_indices)
                    if bsum > 0.01:
                        dq_weights[vi] = min(0.85, 0.75 * bsum)
                skin_fn.setBlendWeights(deformed_dag, vert_comp, dq_weights)
        except Exception:
            pass

    return skin_node


def _import_single_part(
    part_meta: dict,
    base_dir: str,
    parent_grp: str,
    sg_map: Dict[int, str],
    bone_id_to_node: Dict[int, str],
    prefix: str,
    scale: float,
    part_id_to_bs: Dict[str, Tuple[str, Dict[str, str]]],
    bone_name_to_node: Optional[Dict[str, str]] = None,
    out_bone_ids: Optional[List[int]] = None,
    body_tr: Optional[str] = None,
    iris_forward_push_cm: float = 0.03,
) -> Tuple[Optional[str], List[int]]:
    rel_file = part_meta.get("meshFile", "")
    full_file = os.path.join(base_dir, rel_file.replace("/", os.sep)) if rel_file else ""
    if not full_file or not os.path.isfile(full_file):
        return None, []

    kmesh = read_kmesh(full_file, scale=scale)
    if not kmesh.vertices or not kmesh.submeshes:
        return None, []
    if out_bone_ids is not None and kmesh.bone_ids:
        out_bone_ids.extend(kmesh.bone_ids)

    part_id = str(part_meta.get("id", part_meta.get("name", "mesh")))
    mesh_tr, shape_dag = _create_maya_mesh(kmesh, part_id, parent_grp)
    if not mesh_tr or shape_dag is None:
        return None, []
    used_mats = _assign_submesh_materials(mesh_tr, kmesh, sg_map)

    pname_chk = (str(part_meta.get("name", "")) + " " + part_id).lower()
    if "ohitomi_l02" in pname_chk or "ohitomi_r02" in pname_chk:
        try:
            fn_m = om2.MFnMesh(shape_dag)
            pts = fn_m.getPoints(om2.MSpace.kObject)
            nrms = fn_m.getVertexNormals(False, om2.MSpace.kObject)
            new_pts = om2.MPointArray()
            for p_pt, n_vec in zip(pts, nrms):
                v = om2.MVector(n_vec.x * 0.65, n_vec.y * 0.65, n_vec.z * 0.65 + 0.35)
                if v.length() > 1e-5:
                    v.normalize()
                else:
                    v = om2.MVector(0.0, 0.0, 1.0)
                new_pts.append(om2.MPoint(p_pt.x + v.x * iris_forward_push_cm, p_pt.y + v.y * iris_forward_push_cm, p_pt.z + v.z * iris_forward_push_cm))
            fn_m.setPoints(new_pts, om2.MSpace.kObject)
        except Exception:
            pass
    if any(k in pname_chk for k in ("ohitomi_l02", "ohitomi_r02", "eyeline", "mayuge")):
        try:
            sh_full = shape_dag.fullPathName()
            cmds.setAttr(f"{sh_full}.castsShadows", 0)
            cmds.setAttr(f"{sh_full}.receiveShadows", 0)
        except Exception:
            pass

    # BlendShapes MUST be created before skinCluster so facial expressions deform pre-skin!
    if kmesh.blendshapes:
        bs_res = _apply_blendshapes(mesh_tr, kmesh, prefix)
        if bs_res is not None:
            part_id_to_bs[part_id] = bs_res

    is_skinned = bool(part_meta.get("isSkinned", False))
    skin_node = None
    if is_skinned and kmesh.bone_ids and kmesh.weight_values:
        skin_node = _apply_skin_weights(mesh_tr, shape_dag, kmesh, bone_id_to_node)

    if not skin_node and body_tr and cmds.objExists(body_tr) and str(part_meta.get("category", "")).lower() not in ("accessory", "acc", "head"):
        try:
            b_hist = cmds.listHistory(body_tr, pruneDagObjects=True) or []
            b_scs = cmds.ls(b_hist, type="skinCluster") or []
            if b_scs:
                b_infs = cmds.skinCluster(b_scs[0], q=True, influence=True) or []
                if b_infs:
                    skin_node = cmds.skinCluster(b_infs, mesh_tr, toSelectedBones=True, maximumInfluences=4, normalizeWeights=1)[0]
                    cmds.copySkinWeights(
                        body_tr,
                        mesh_tr,
                        noMirror=True,
                        surfaceAssociation="closestPoint",
                        influenceAssociation=("closestJoint", "oneToOne"),
                    )
        except Exception:
            pass

    if not skin_node:
        attach_bid = int(part_meta.get("attachBoneId", 0))
        attach_jnt = bone_id_to_node.get(attach_bid)

        # Head/Teeth Rigid-Attach Safety Fallback:
        # Custom/separate teeth, canines, tongue, or head parts exported unskinned (or with stale attachBoneId)
        # MUST follow cf_J_MouthCavity / cf_j_head so they never float detached when head or jaw moves!
        cat = str(part_meta.get("category", ""))
        pname_low = str(part_meta.get("name", "") or part_id).lower()
        is_tooth_like = any(k in pname_low for k in ("tooth", "teeth", "canine", "yaeba", "tang", "tongue", "mouth", "jaw", "_ha"))
        is_head_like = (cat == "Head") or is_tooth_like
        if is_head_like and bone_name_to_node:
            j_head = bone_name_to_node.get("cf_j_head") or bone_name_to_node.get("cm_j_head")
            in_head = bool(attach_jnt and cmds.objExists(attach_jnt) and j_head and (attach_jnt == j_head or f"{j_head}|" in attach_jnt))
            if not in_head:
                cands = []
                if is_tooth_like:
                    if any(k in pname_low for k in ("low", "down", "bot", "jaw")):
                        cands.extend(("cf_J_MouthLow", "cm_J_MouthLow", "cf_J_Chin_rs", "cm_J_Chin_rs"))
                    cands.extend(("cf_J_MouthCavity", "cm_J_MouthCavity", "cf_J_MouthMove", "cm_J_MouthMove"))
                cands.extend(("cf_j_head", "cm_j_head"))
                for cn in cands:
                    cand_j = bone_name_to_node.get(cn)
                    if cand_j and cmds.objExists(cand_j):
                        attach_jnt = cand_j
                        break

        if attach_jnt and cmds.objExists(attach_jnt):
            pc = cmds.parentConstraint(attach_jnt, mesh_tr, maintainOffset=True)[0]
            cmds.setAttr(f"{pc}.interpType", 2)
            try:
                cmds.scaleConstraint(attach_jnt, mesh_tr, maintainOffset=True)
            except Exception:
                pass

    return mesh_tr, used_mats


def _apply_cartoon_smooth_face_normals(face_mesh_tr: str, bone_name_to_node: Dict[str, str]) -> None:
    """Pure OpenMaya v2 pre-deformer cartoon smooth face normals (no construction history)."""
    try:
        dag = _get_visible_mesh_shape_dag(face_mesh_tr)
        fn = om2.MFnMesh(dag)
        pts = fn.getPoints(om2.MSpace.kObject)
        nrms = fn.getVertexNormals(False, om2.MSpace.kObject)
        if not pts or len(pts) != len(nrms):
            return
        j_head = bone_name_to_node.get("cf_j_head") or bone_name_to_node.get("cm_j_head")
        if j_head and cmds.objExists(j_head):
            hp = cmds.xform(j_head, q=True, ws=True, translation=True)
            cx, cy, cz = float(hp[0]), float(hp[1]) + 7.5, float(hp[2]) - 1.5
        else:
            bb = cmds.exactWorldBoundingBox(face_mesh_tr)
            cx = 0.5 * (bb[0] + bb[3])
            cy = 0.5 * (bb[1] + bb[4])
            cz = 0.5 * (bb[2] + bb[5]) - 1.5

        v_indices = om2.MIntArray()
        new_nrms = om2.MVectorArray()
        for vi, (pt, orig_n) in enumerate(zip(pts, nrms)):
            if pt.z > cz - 1.0 and orig_n.z > 0.1:
                rad_v = om2.MVector(pt.x - cx, (pt.y - cy) * 0.82, pt.z - cz)
                if rad_v.length() > 1e-4:
                    rad_v.normalize()
                    blended = rad_v * 0.80 + om2.MVector(orig_n.x, orig_n.y, orig_n.z) * 0.20
                    if blended.length() > 1e-4:
                        blended.normalize()
                        v_indices.append(vi)
                        new_nrms.append(blended)
        if len(v_indices) > 0:
            fn.setVertexNormals(new_nrms, v_indices, om2.MSpace.kObject)
    except Exception:
        pass


def _align_neck_seam_normals(body_tr: str, head_tr: str) -> None:
    """Average world normals on neck-seam boundary vertices within 0.20 cm."""
    try:
        import numpy as np
        b_dag = _get_visible_mesh_shape_dag(body_tr)
        h_dag = _get_visible_mesh_shape_dag(head_tr)
        b_fn = om2.MFnMesh(b_dag)
        h_fn = om2.MFnMesh(h_dag)
        b_pts = np.array([[p.x, p.y, p.z] for p in b_fn.getPoints(om2.MSpace.kWorld)], dtype=np.float32)
        h_pts = np.array([[p.x, p.y, p.z] for p in h_fn.getPoints(om2.MSpace.kWorld)], dtype=np.float32)
        if len(b_pts) == 0 or len(h_pts) == 0:
            return
        h_min_y = float(np.min(h_pts[:, 1]))
        h_idx = np.where(h_pts[:, 1] <= h_min_y + 2.5)[0]
        b_idx = np.where((b_pts[:, 1] >= h_min_y - 1.5) & (b_pts[:, 1] <= h_min_y + 2.5))[0]
        if len(h_idx) == 0 or len(b_idx) == 0:
            return
        b_nrms = b_fn.getVertexNormals(False, om2.MSpace.kWorld)
        h_nrms = h_fn.getVertexNormals(False, om2.MSpace.kWorld)
        d2 = np.sum((h_pts[h_idx, None, :] - b_pts[None, b_idx, :]) ** 2, axis=2)
        min_j = np.argmin(d2, axis=1)
        min_d2 = d2[np.arange(len(h_idx)), min_j]
        matched = np.where(min_d2 <= 0.04)[0]  # 0.20 cm^2
        if len(matched) == 0:
            return
        h_vi_arr = om2.MIntArray()
        h_nv_arr = om2.MVectorArray()
        b_vi_arr = om2.MIntArray()
        b_nv_arr = om2.MVectorArray()
        for m_i in matched:
            hi = int(h_idx[m_i])
            bi = int(b_idx[min_j[m_i]])
            avg = om2.MVector(h_nrms[hi].x + b_nrms[bi].x, h_nrms[hi].y + b_nrms[bi].y, h_nrms[hi].z + b_nrms[bi].z)
            if avg.length() > 1e-4:
                avg.normalize()
                h_vi_arr.append(hi)
                h_nv_arr.append(avg)
                b_vi_arr.append(bi)
                b_nv_arr.append(avg)
        if len(h_vi_arr) > 0:
            h_fn.setVertexNormals(h_nv_arr, h_vi_arr, om2.MSpace.kWorld)
            b_fn.setVertexNormals(b_nv_arr, b_vi_arr, om2.MSpace.kWorld)
    except Exception:
        pass


def _finalize_part_deformers(
    part_meta: dict,
    kmesh: KMeshData,
    mesh_tr: str,
    shape_dag: om2.MDagPath,
    bone_id_to_node: Dict[int, str],
    prefix: str,
    part_id_to_bs: Dict[str, Tuple[str, Dict[str, str]]],
    bone_name_to_node: Optional[Dict[str, str]] = None,
    body_tr: Optional[str] = None,
) -> None:
    part_id = str(part_meta.get("id", part_meta.get("name", "mesh")))
    if kmesh.blendshapes:
        bs_res = _apply_blendshapes(mesh_tr, kmesh, prefix)
        if bs_res is not None:
            part_id_to_bs[part_id] = bs_res

    is_skinned = bool(part_meta.get("isSkinned", False))
    skin_node = None
    if is_skinned and kmesh.bone_ids and kmesh.weight_values:
        skin_node = _apply_skin_weights(mesh_tr, shape_dag, kmesh, bone_id_to_node)

    if not skin_node and body_tr and cmds.objExists(body_tr) and str(part_meta.get("category", "")).lower() not in ("accessory", "acc", "head"):
        try:
            b_hist = cmds.listHistory(body_tr, pruneDagObjects=True) or []
            b_scs = cmds.ls(b_hist, type="skinCluster") or []
            if b_scs:
                b_infs = cmds.skinCluster(b_scs[0], q=True, influence=True) or []
                if b_infs:
                    skin_node = cmds.skinCluster(b_infs, mesh_tr, toSelectedBones=True, maximumInfluences=4, normalizeWeights=1)[0]
                    cmds.copySkinWeights(
                        body_tr,
                        mesh_tr,
                        noMirror=True,
                        surfaceAssociation="closestPoint",
                        influenceAssociation=("closestJoint", "oneToOne"),
                    )
        except Exception:
            pass

    if not skin_node:
        attach_bid = int(part_meta.get("attachBoneId", 0))
        attach_jnt = bone_id_to_node.get(attach_bid)
        cat = str(part_meta.get("category", ""))
        pname_low = str(part_meta.get("name", "") or part_id).lower()
        is_tooth_like = any(k in pname_low for k in ("tooth", "teeth", "canine", "yaeba", "tang", "tongue", "mouth", "jaw", "_ha"))
        is_head_like = (cat == "Head") or is_tooth_like
        if is_head_like and bone_name_to_node:
            j_head = bone_name_to_node.get("cf_j_head") or bone_name_to_node.get("cm_j_head")
            in_head = bool(attach_jnt and cmds.objExists(attach_jnt) and j_head and (attach_jnt == j_head or f"{j_head}|" in attach_jnt))
            if not in_head:
                cands = []
                if is_tooth_like:
                    if any(k in pname_low for k in ("low", "down", "bot", "jaw")):
                        cands.extend(("cf_J_MouthLow", "cm_J_MouthLow", "cf_J_Chin_rs", "cm_J_Chin_rs"))
                    cands.extend(("cf_J_MouthCavity", "cm_J_MouthCavity", "cf_J_MouthMove", "cm_J_MouthMove"))
                cands.extend(("cf_j_head", "cm_j_head"))
                for cn in cands:
                    cand_j = bone_name_to_node.get(cn)
                    if cand_j and cmds.objExists(cand_j):
                        attach_jnt = cand_j
                        break
        if attach_jnt and cmds.objExists(attach_jnt):
            pc = cmds.parentConstraint(attach_jnt, mesh_tr, maintainOffset=True)[0]
            cmds.setAttr(f"{pc}.interpType", 2)
            try:
                cmds.scaleConstraint(attach_jnt, mesh_tr, maintainOffset=True)
            except Exception:
                pass


def disable_unsafe_deformer_evaluator(log_cb=None) -> bool:
    """Disable Maya's `deformer` parallel evaluator for the current session only (prevents Maya 2027.3 livelock).

    Never modifies userPrefs.mel and keeps Parallel skeleton evaluation enabled.
    """
    try:
        registered = cmds.evaluator(q=True) or []
        if "deformer" not in registered:
            return False
        if bool(cmds.evaluator(name="deformer", q=True, enable=True)):
            cmds.evaluator(name="deformer", enable=False)
            msg = "[KK_Maya] 已自动关闭当前会话的 deformer 并行变形评估器，以防 Maya 2027.3 死循环卡死（不影响骨架并行求值与全局偏好）。"
            if callable(log_cb):
                log_cb(msg)
            else:
                print(msg)
            return True
    except Exception:
        pass
    return False


def import_character(
    manifest_path: str,
    options: Optional[ImportOptions] = None,
    log_cb: Optional[Callable[[str], None]] = None,
) -> ImportResult:
    """Import a complete Koikatsu character bundle into Maya."""
    opts = options or ImportOptions()

    def log(msg: str) -> None:
        print(f"[KK_Maya] {msg}")
        if log_cb:
            log_cb(msg)

    if not manifest_path or not os.path.isfile(manifest_path):
        raise FileNotFoundError(f"Manifest not found: {manifest_path}")

    base_dir = os.path.dirname(manifest_path)
    manifest = _load_json(manifest_path)
    if manifest.get("format") != "kk_maya_v2":
        raise ValueError(f"Unsupported manifest format: {manifest.get('format')} (expected kk_maya_v2)")

    char_name = str(manifest.get("characterName", "KK_Character"))
    prefix = name_to_maya_prefix(char_name, "KK_Char")

    # Avoid name collisions if importing multiple characters in one Maya scene
    base_prefix = prefix
    suffix_n = 1
    while cmds.objExists(f"{prefix}_ROOT"):
        suffix_n += 1
        prefix = f"{base_prefix}_{suffix_n}"

    res = ImportResult(char_name=char_name, prefix=prefix)
    space_and_scale = manifest.get("spaceAndScale") if isinstance(manifest.get("spaceAndScale"), dict) else {}
    eff_scale = float(space_and_scale.get("unitScaleToMayaCm", opts.scale) or opts.scale) if opts.scale == DEFAULT_SCALE else float(opts.scale)

    unified_ledger: List[dict] = [
        normalize_ledger_entry(e, "exporter")
        for e in (manifest.get("fallback_ledger") or [])
        if isinstance(e, dict)
    ]
    part_meta_map: Dict[str, dict] = {}
    all_part_records: List[Tuple[dict, str]] = []

    active_ns = ":"
    if getattr(opts, "use_namespace", False):
        cmds.namespace(set=":")
        base_ns = sanitize_maya_name(char_name, "KK_Char")
        char_ns = base_ns
        ns_idx = 1
        while cmds.namespace(exists=f":{char_ns}"):
            ns_idx += 1
            char_ns = f"{base_ns}_{ns_idx}"
        cmds.namespace(addNamespace=char_ns)
        cmds.namespace(set=f":{char_ns}")
        active_ns = char_ns

    try:
        log(f"开始导入角色: {char_name} (前缀: {prefix}, 命名空间: {active_ns})")

        root_grp = _mk_group(f"{prefix}_ROOT")
        try:
            cmds.addAttr(root_grp, longName="kkExportDir", dataType="string", keyable=False)
            cmds.setAttr(f"{root_grp}.kkExportDir", os.path.abspath(base_dir), type="string")
            rp_rel = str(manifest.get("renderProfile", "render_profile.json") or "render_profile.json")
            rp_full = os.path.join(base_dir, rp_rel.replace("/", os.sep))
            cmds.addAttr(root_grp, longName="kkRenderProfilePath", dataType="string", keyable=False)
            cmds.setAttr(f"{root_grp}.kkRenderProfilePath", rp_full if os.path.isfile(rp_full) else "", type="string")
        except Exception:
            pass
        skel_grp = _mk_group(f"{prefix}_Skeleton_GRP", root_grp)
        geo_grp = _mk_group(f"{prefix}_Geo_GRP", root_grp)
        # Rigging standard: prevent skinned geometry from double-transforming if ROOT is moved
        cmds.setAttr(f"{geo_grp}.inheritsTransform", 0)
        base_grp = _mk_group(f"{prefix}_Base_GRP", geo_grp)
        outfits_grp = _mk_group(f"{prefix}_Outfits_GRP", geo_grp)
        res.root_group = root_grp

        # Create Display Layers
        def _mk_layer(lname: str, display_type: int = 0, visible: bool = True) -> str:
            name_clean = sanitize_maya_name(lname)
            if cmds.objExists(name_clean):
                return name_clean
            lyr = cmds.createDisplayLayer(name=name_clean, empty=True)
            cmds.setAttr(f"{lyr}.displayType", display_type)  # 0=Normal, 2=Reference
            cmds.setAttr(f"{lyr}.visibility", 1 if visible else 0)
            return lyr

        lyr_geo_body = _mk_layer(f"{prefix}_GEO_Body_Lyr", display_type=2, visible=True)
        lyr_geo_outfits = _mk_layer(f"{prefix}_GEO_Outfits_Lyr", display_type=2, visible=True)
        lyr_ctrl_fk = _mk_layer(f"{prefix}_CTRL_SecondaryFK_Lyr", display_type=0, visible=True)
        lyr_ctrl_face = _mk_layer(f"{prefix}_CTRL_Face_Lyr", display_type=0, visible=True)
        lyr_jnt_deform = _mk_layer(f"{prefix}_JNT_Deform_Lyr", display_type=0, visible=False)

        import time as _time
        _t_import_start = _time.perf_counter()
        _timings: Dict[str, float] = {}
        _gui_suspended = False
        _prev_undo_state = None
        _prev_em_mode = None
        if not cmds.about(batch=True):
            try:
                cmds.refresh(suspend=True)
                _gui_suspended = True
            except Exception:
                pass
            try:
                _prev_undo_state = bool(cmds.undoInfo(q=True, state=True))
                if _prev_undo_state:
                    cmds.undoInfo(stateWithoutFlush=False)
            except Exception:
                _prev_undo_state = None
            try:
                _prev_em_mode = (cmds.evaluationManager(q=True, mode=True) or ["off"])[0]
                if _prev_em_mode != "off":
                    cmds.evaluationManager(mode="off")
            except Exception:
                _prev_em_mode = None

        # 1. Skeleton (Transaction-isolated)
        _t0 = _time.perf_counter()
        log("1/7 重建完整骨架并保存标准 BindPose...")
        skel_data = _load_json(os.path.join(base_dir, manifest.get("skeleton", "skeleton.json")))
        bone_id_to_node: Dict[int, str] = {}
        bone_name_to_node: Dict[str, str] = {}
        try:
            bone_id_to_node, bone_name_to_node = _create_skeleton(
                skel_data, skel_grp, prefix, eff_scale, unit_scale=eff_scale, out_ledger=unified_ledger
            )
            res.bone_count = len(bone_id_to_node)
            if bone_id_to_node:
                try:
                    cmds.editDisplayLayerMembers(lyr_jnt_deform, [skel_grp], noRecurse=False)
                    bp_res = cmds.dagPose(list(bone_id_to_node.values()), save=True, bindPose=True)
                    bp_node = bp_res[0] if isinstance(bp_res, (list, tuple)) and bp_res else bp_res
                    if bp_node and cmds.objExists(bp_node):
                        cmds.rename(bp_node, sanitize_maya_name(f"{prefix}_bindPose"))
                except Exception:
                    pass
        except Exception as exc:
            unified_ledger.append(make_imp_ledger_entry(
                "IMP_SKEL_BUILD_FAILED", prefix,
                f"骨架重建异常：{exc}", "continue_with_partial_skeleton",
                severity="error", recoverable=True,
            ))
        log(f"   已创建 {res.bone_count} 根骨骼并生成标准 BindPose。")

        # 2. Materials (with optional multi-UV overlay linking + MAT_* ledger)
        _timings["skel"] = round(_time.perf_counter() - _t0, 3)
        _t0 = _time.perf_counter()
        log("2/7 创建材质与贴图节点...")
        mat_data = _load_json(os.path.join(base_dir, manifest.get("materials", "materials.json")))
        uv_link_jobs: Dict[int, List[Tuple[str, str]]] = {}
        mat_ledger: List[dict] = []
        sg_map: Dict[int, str] = {}
        shader_map: Dict[int, str] = {}
        try:
            try:
                sg_map, shader_map = build_materials(
                    mat_data.get("materials", []),
                    base_dir,
                    prefix,
                    opts.shader_type,
                    out_uv_links=uv_link_jobs,
                    hoho_aka_rate=float(manifest.get("hohoAkaRate", 0.0)),
                    out_fallback_ledger=mat_ledger,
                )
            except TypeError:
                sg_map, shader_map = build_materials(
                    mat_data.get("materials", []),
                    base_dir,
                    prefix,
                    opts.shader_type,
                    out_uv_links=uv_link_jobs,
                    hoho_aka_rate=float(manifest.get("hohoAkaRate", 0.0)),
                )
                get_fn = getattr(_materials, "get_last_fallback_ledger", None)
                if callable(get_fn):
                    mat_ledger = list(get_fn() or [])
        except Exception as exc:
            unified_ledger.append(make_imp_ledger_entry(
                "IMP_MAT_BUILD_FALLBACK", prefix,
                f"材质构建异常，回退默认材质：{exc}", "fallback_default_lambert",
                severity="error", recoverable=True,
            ))
        for me in mat_ledger:
            if isinstance(me, dict):
                unified_ledger.append(normalize_ledger_entry(me, "material"))
        log(f"   已创建 {len(sg_map)} 套材质。")

        # 3. Base Parts (Body, Head, Hair) + BlendShapes + Skinning (Per-part transaction isolation)
        _timings["materials"] = round(_time.perf_counter() - _t0, 3)
        _t0 = _time.perf_counter()
        log("3/7 导入身体、头部、形态键与头发并挂载蒙皮...")
        part_id_to_bs: Dict[str, Tuple[str, Dict[str, str]]] = {}
        body_shaders: List[str] = []
        fx_meshes: Dict[str, str] = {}

        cat_groups: Dict[str, str] = {}
        base_records: List[tuple] = []
        body_tr: Optional[str] = None
        face_tr: Optional[str] = None

        # Pass 3a: create raw meshes + assign submesh materials (reading .kmesh once)
        for p in manifest.get("baseParts", []):
            part_id = str(p.get("id", p.get("name", "mesh")))
            part_meta_map[part_id] = p
            cat = str(p.get("category", "Base"))
            if cat not in cat_groups:
                cat_groups[cat] = _mk_group(sanitize_maya_name(f"{prefix}_{cat}_GRP"), base_grp)
            rel_file = p.get("meshFile", "")
            full_file = os.path.join(base_dir, rel_file.replace("/", os.sep)) if rel_file else ""
            if not full_file or not os.path.isfile(full_file):
                continue
            mesh_tr = None
            try:
                kmesh = read_kmesh(full_file, scale=eff_scale)
                if not kmesh.vertices or not kmesh.submeshes:
                    continue
                mesh_tr, shape_dag = _create_maya_mesh(kmesh, part_id, cat_groups[cat])
                if not mesh_tr or shape_dag is None:
                    continue
                _tag_part_v5_attrs(mesh_tr, p)
                used_mats = _assign_submesh_materials(mesh_tr, kmesh, sg_map)
                all_part_records.append((p, mesh_tr))
                pname_chk = (str(p.get("name", "")) + " " + part_id).lower()
                if "ohitomi_l02" in pname_chk or "ohitomi_r02" in pname_chk:
                    try:
                        fn_m = om2.MFnMesh(shape_dag)
                        pts = fn_m.getPoints(om2.MSpace.kObject)
                        nrms = fn_m.getVertexNormals(False, om2.MSpace.kObject)
                        new_pts = om2.MPointArray()
                        for p_pt, n_vec in zip(pts, nrms):
                            v = om2.MVector(n_vec.x * 0.65, n_vec.y * 0.65, n_vec.z * 0.65 + 0.35)
                            v.normalize() if v.length() > 1e-5 else None
                            _ip = float(getattr(opts, "iris_forward_push_cm", 0.03))
                            new_pts.append(om2.MPoint(p_pt.x + v.x * _ip, p_pt.y + v.y * _ip, p_pt.z + v.z * _ip))
                        fn_m.setPoints(new_pts, om2.MSpace.kObject)
                    except Exception:
                        pass
                if any(k in pname_chk for k in ("ohitomi_l02", "ohitomi_r02", "eyeline", "mayuge")):
                    try:
                        sh_full = shape_dag.fullPathName()
                        cmds.setAttr(f"{sh_full}.castsShadows", 0)
                        cmds.setAttr(f"{sh_full}.receiveShadows", 0)
                    except Exception:
                        pass
                if "o_body" in pname_chk and body_tr is None:
                    body_tr = mesh_tr
                if "o_face" in pname_chk and face_tr is None:
                    face_tr = mesh_tr
                base_records.append((p, kmesh, mesh_tr, shape_dag, used_mats, cat))
            except Exception as exc:
                if mesh_tr and cmds.objExists(mesh_tr):
                    try:
                        cmds.delete(mesh_tr)
                    except Exception:
                        pass
                unified_ledger.append(make_imp_ledger_entry(
                    "IMP_BASE_PART_FALLBACK", part_id,
                    f"基础部件导入异常已回滚跳过：{exc}", "rollback_and_skip_part",
                    severity="warn", recoverable=True,
                ))

        # Pass 3b: pre-deformer normal quality (cartoon smooth face + neck seam)
        if getattr(opts, "smooth_face_normals", True) and face_tr:
            _apply_cartoon_smooth_face_normals(face_tr, bone_name_to_node)
        if body_tr and face_tr:
            _align_neck_seam_normals(body_tr, face_tr)

        # Pass 3c: BlendShapes + SkinCluster + UV overlay linking
        for p, kmesh, mesh_tr, shape_dag, used_mats, cat in base_records:
            part_id = str(p.get("id", p.get("name", "mesh")))
            try:
                _finalize_part_deformers(p, kmesh, mesh_tr, shape_dag, bone_id_to_node, prefix, part_id_to_bs, bone_name_to_node=bone_name_to_node, body_tr=body_tr)
                res.mesh_count += 1
                if not bool(p.get("active", True)):
                    cmds.setAttr(f"{mesh_tr}.visibility", 0)
                pname_low = str(p.get("name", "")).lower()
                if "namida_s" in pname_low:
                    fx_meshes["namida_s"] = mesh_tr
                elif "namida_m" in pname_low:
                    fx_meshes["namida_m"] = mesh_tr
                elif "namida_l" in pname_low:
                    fx_meshes["namida_l"] = mesh_tr
                elif pname_low == "o_tang":
                    fx_meshes["tang"] = mesh_tr
                elif "noseline" in pname_low:
                    fx_meshes["noseline"] = mesh_tr
                if (cat == "Body") and ("body" in pname_low or "skin" in pname_low or pname_low.startswith("o_body")):
                    for mi in used_mats:
                        shd = shader_map.get(mi)
                        if shd and shd not in body_shaders:
                            body_shaders.append(shd)
                        if mi in uv_link_jobs:
                            _link_body_overlay_uvs(mesh_tr, uv_link_jobs[mi], bone_name_to_node, warnings_out=res.warnings)
            except Exception as exc:
                unified_ledger.append(make_imp_ledger_entry(
                    "IMP_BASE_DEFORM_FALLBACK", part_id,
                    f"基础部件变形器挂载异常：{exc}", "keep_raw_mesh_skip_deformer",
                    severity="warn", recoverable=True,
                ))
        try:
            cmds.editDisplayLayerMembers(lyr_geo_body, [base_grp], noRecurse=False)
        except Exception:
            pass

        res.blendshape_meshes = len(part_id_to_bs)
        log(f"   基础部件导入完成，含形态键网格: {res.blendshape_meshes} 个。")

        # 4. Outfit Slots (Clothes On/Half + Accessories — per-item transaction isolation)
        _timings["base_geo"] = round(_time.perf_counter() - _t0, 3)
        _t0 = _time.perf_counter()
        log("4/7 导入服装槽位与穿/半脱状态网格...")
        all_outfits = manifest.get("outfits", [])
        if opts.selected_slots is not None:
            selected_set = set(opts.selected_slots)
            outfits_to_import = [o for o in all_outfits if int(o.get("slotIndex", -1)) in selected_set]
        else:
            outfits_to_import = all_outfits

        outfit_slot_groups: Dict[int, dict] = {}
        for om in outfits_to_import:
            slot_idx = int(om.get("slotIndex", 0))
            slot_name = str(om.get("name", f"Slot_{slot_idx}"))
            slot_grp = _mk_group(sanitize_maya_name(f"{prefix}_Outfit_{slot_idx:02d}_{slot_name}"), outfits_grp)
            acc_states = om.get("accessoryStates")
            if acc_states is None:
                acc_states = ((manifest.get("accessoryStates") or {}).get("slots") or {}).get(str(slot_idx), [])
            slot_entry = {
                "root": slot_grp,
                "clothes": {},
                "acc_grp": None,
                "acc_items": [],
                "accessory_states": list(acc_states or []),
            }

            # Clothes per kind (On & Half)
            clothes_dict = om.get("clothes") or {}
            for kind_key, kdata in clothes_dict.items():
                kind_grp = _mk_group(sanitize_maya_name(f"{prefix}_s{slot_idx}_{kind_key}_GRP"), slot_grp)
                try:
                    on_grp = None
                    half_grp = None

                    on_parts = kdata.get("on") or []
                    if on_parts:
                        on_grp = _mk_group(sanitize_maya_name(f"{prefix}_s{slot_idx}_{kind_key}_ON"), kind_grp)
                        for p in on_parts:
                            pid = str(p.get("id", p.get("name", "mesh")))
                            part_meta_map[pid] = p
                            mtr, _ = _import_single_part(
                                p, base_dir, on_grp, sg_map, bone_id_to_node, prefix, eff_scale, part_id_to_bs, body_tr=body_tr
                            )
                            if mtr:
                                _tag_part_v5_attrs(mtr, p)
                                _apply_export_inactive_guard(mtr, p)
                                all_part_records.append((p, mtr))
                                res.mesh_count += 1

                    half_parts = kdata.get("half") or []
                    if half_parts:
                        half_grp = _mk_group(sanitize_maya_name(f"{prefix}_s{slot_idx}_{kind_key}_HALF"), kind_grp)
                        for p in half_parts:
                            pid = str(p.get("id", p.get("name", "mesh")))
                            part_meta_map[pid] = p
                            mtr, _ = _import_single_part(
                                p, base_dir, half_grp, sg_map, bone_id_to_node, prefix, eff_scale, part_id_to_bs, body_tr=body_tr
                            )
                            if mtr:
                                _tag_part_v5_attrs(mtr, p)
                                _apply_export_inactive_guard(mtr, p)
                                all_part_records.append((p, mtr))
                                res.mesh_count += 1

                    slot_entry["clothes"][kind_key] = {
                        "has_half": bool(kdata.get("hasHalf", False)) and half_grp is not None,
                        "on_grp": on_grp,
                        "half_grp": half_grp,
                    }
                except Exception as exc:
                    if cmds.objExists(kind_grp):
                        try:
                            cmds.delete(kind_grp)
                        except Exception:
                            pass
                    unified_ledger.append(make_imp_ledger_entry(
                        "IMP_GARMENT_FALLBACK", f"s{slot_idx}_{kind_key}",
                        f"服装部件导入异常已回滚：{exc}", "rollback_and_skip_garment",
                        severity="warn", recoverable=True,
                    ))

            # Accessories (per-accessory transaction isolation)
            acc_list = om.get("accessories") or []
            if acc_list:
                acc_grp = _mk_group(sanitize_maya_name(f"{prefix}_s{slot_idx}_Accessories_GRP"), slot_grp)
                slot_entry["acc_grp"] = acc_grp
                for acc in acc_list:
                    a_idx = int(acc.get("accIndex", 0))
                    a_name = str(acc.get("name", f"Acc_{a_idx:02d}"))
                    a_vis = bool(acc.get("defaultVisible", True))
                    a_node = _mk_group(sanitize_maya_name(f"{prefix}_s{slot_idx}_Acc{a_idx:02d}_{a_name}"), acc_grp)
                    try:
                        a_src_slot = acc.get("sourceSlot") if isinstance(acc.get("sourceSlot"), dict) else {}
                        a_sem_type = str(acc.get("semanticType") or a_src_slot.get("semanticType") or "accessory")
                        a_is_hair = bool(acc.get("isHairLike", False) or a_src_slot.get("isHairLike", False))
                        try:
                            cmds.addAttr(a_node, longName="kkSemanticType", dataType="string", keyable=False)
                            cmds.setAttr(f"{a_node}.kkSemanticType", a_sem_type, type="string")
                            cmds.addAttr(a_node, longName="kkIsHairLike", attributeType="bool", defaultValue=a_is_hair, keyable=False)
                        except Exception:
                            pass
                        if not a_vis:
                            cmds.setAttr(f"{a_node}.visibility", 0)
                        part_meshes: List[str] = []
                        acc_bone_ids: List[int] = []
                        for p in acc.get("parts") or []:
                            pid = str(p.get("id", p.get("name", "mesh")))
                            part_meta_map[pid] = p
                            mtr, _ = _import_single_part(
                                p, base_dir, a_node, sg_map, bone_id_to_node, prefix, eff_scale, part_id_to_bs,
                                out_bone_ids=acc_bone_ids if p.get("isSkinned") else None,
                            )
                            if mtr:
                                _tag_part_v5_attrs(mtr, p)
                                _apply_export_inactive_guard(mtr, p)
                                all_part_records.append((p, mtr))
                                res.mesh_count += 1
                                part_meshes.append(mtr)
                        slot_entry["acc_items"].append((a_idx, a_name, a_node, a_vis))
                        acc_entry_info = {
                            "acc_index": a_idx, "name": a_name, "grp": a_node,
                            "part_meshes": part_meshes, "bone_ids": acc_bone_ids,
                            "semantic_type": a_sem_type, "is_hair_like": a_is_hair,
                            "has_hair_shader": bool(acc.get("hasHairShader", False)),
                            "has_overlay_pair": bool(acc.get("hasOverlayPair", False)),
                            "attach_slot": str(acc.get("attachSlotName") or a_src_slot.get("attachSlotName") or ""),
                            "is_rigid": bool(acc.get("isRigid", False)),
                            "hasDynamicBone": bool(acc.get("hasDynamicBone", False)),
                            "source_slot": a_src_slot,
                        }
                        if "isDuplicateHair" in acc:
                            acc_entry_info["is_duplicate_hair"] = bool(acc.get("isDuplicateHair", False))
                        slot_entry.setdefault("accessories_info", []).append(acc_entry_info)
                    except Exception as exc:
                        if cmds.objExists(a_node):
                            try:
                                cmds.delete(a_node)
                            except Exception:
                                pass
                        unified_ledger.append(make_imp_ledger_entry(
                            "IMP_ACC_IMPORT_FALLBACK", a_name,
                            f"饰品导入异常已回滚：{exc}", "rollback_and_skip_accessory",
                            severity="warn", recoverable=True,
                        ))

            outfit_slot_groups[slot_idx] = slot_entry

        try:
            cmds.editDisplayLayerMembers(lyr_geo_outfits, [outfits_grp], noRecurse=False)
        except Exception:
            pass

        # Sync Unity CullMode / doubleSided flags after all meshes have shadingEngines assigned
        winding_flipped_meshes = _collect_winding_flipped_meshes(all_part_records)
        res.extra["winding_flipped_meshes"] = winding_flipped_meshes
        res.extra["shader_map"] = dict(shader_map)
        try:
            cull_fn = getattr(_materials, "apply_material_cull_flags", None)
            if callable(cull_fn):
                res.extra["cull_sync"] = cull_fn(
                    prefix=prefix,
                    shader_map=shader_map,
                    winding_flipped_meshes=winding_flipped_meshes,
                )
        except Exception as exc:
            unified_ledger.append(make_imp_ledger_entry(
                "IMP_MAT_CULL_SYNC_WARN", prefix,
                f"材质双面/剔除标记同步异常：{exc}", "keep_default_cull_flags",
                severity="warn", recoverable=True,
            ))

        # Pre-rig dirty data sanitization (duplicate joints, negative scale, 0-weight / >4-influence repair)
        try:
            sanitize_skeleton_and_skin_weights(
                root_grp,
                skel_group=skel_grp,
                geo_group=geo_grp,
                max_influences=4,
                out_ledger=unified_ledger,
                space_and_scale=space_and_scale,
                part_records=all_part_records,
                bone_id_to_node=bone_id_to_node,
                bone_name_to_node=bone_name_to_node,
            )
        except Exception as exc:
            unified_ledger.append(make_imp_ledger_entry(
                "IMP_SAN_SKIPPED", prefix,
                f"导入前消毒异常：{exc}", "skip_sanitization",
                severity="warn", recoverable=True,
            ))

        slot_index_to_selector = {int(om.get("slotIndex", i)): i for i, om in enumerate(outfits_to_import)}

        # 5. Outfit Switcher, 3D Viewport Face GUI Board & Lower-Body Intimate/Nipple Driver
        _timings["outfits_geo"] = round(_time.perf_counter() - _t0, 3)
        _t0 = _time.perf_counter()
        log("5/7 构建服装穿脱控制器、3D 视口表情板与私处/防穿模驱动...")
        if opts.build_outfit_ctrl and outfits_to_import:
            try:
                res.outfit_ctrl = build_outfit_controller(
                    outfits_to_import, outfit_slot_groups, body_shaders, base_dir, root_grp, prefix,
                    bone_name_to_node=bone_name_to_node,
                    body_tr=body_tr,
                )
            except Exception as exc:
                unified_ledger.append(make_imp_ledger_entry(
                    "IMP_OUTFIT_CTRL_FALLBACK", prefix,
                    f"服装切换器构建异常：{exc}", "skip_outfit_ctrl",
                    severity="warn", recoverable=True,
                ))
        try:
            build_accessory_grabbable_controllers(
                outfit_slot_groups,
                bone_id_to_node,
                bone_name_to_node,
                root_grp,
                prefix,
                outfit_ctrl=res.outfit_ctrl,
                slot_index_to_selector=slot_index_to_selector,
                out_ledger=unified_ledger,
                has_main_hair=manifest.get("hasMainHair"),
            )
        except Exception as exc:
            unified_ledger.append(make_imp_ledger_entry(
                "IMP_ACC_CTRL_FALLBACK", prefix,
                f"饰品分级抓手构建异常：{exc}", "skip_acc_ctrls",
                severity="warn", recoverable=True,
            ))

        try:
            res.intimate_ctrl = build_intimate_and_nipple_driver(
                bone_name_to_node,
                root_grp,
                prefix,
                outfit_ctrl=res.outfit_ctrl,
                part_id_to_bs=part_id_to_bs,
            )
            if getattr(opts, "build_internal_canal", True) and res.intimate_ctrl:
                try:
                    from .canal_builder import build_auto_internal_canal
                    build_auto_internal_canal(
                        bone_name_to_node=bone_name_to_node,
                        body_shaders=body_shaders,
                        geo_group=geo_grp,
                        root_group=root_grp,
                        prefix=prefix,
                        intimate_ctrl=res.intimate_ctrl,
                    )
                except Exception:
                    pass
        except Exception as exc:
            unified_ledger.append(make_imp_ledger_entry(
                "IMP_INTIMATE_CTRL_FALLBACK", prefix,
                f"私处/乳头驱动构建异常：{exc}", "skip_intimate_ctrl",
                severity="warn", recoverable=True,
            ))

        on_face_info: Dict[str, object] = {}
        if opts.build_face_ctrl:
            try:
                expr_data = _load_json(os.path.join(base_dir, manifest.get("expressions", "expressions.json")))
                head_jnt = bone_name_to_node.get("cf_j_head") or bone_name_to_node.get("cm_j_head")
                try:
                    res.face_ctrl, res.face_sliders = build_facial_controller(
                        expr_data, part_id_to_bs, root_grp, prefix,
                        head_joint=head_jnt, fx_meshes=fx_meshes, face_ctrl_layer=lyr_ctrl_face,
                        bone_name_to_node=bone_name_to_node, geo_group=geo_grp, out_on_face=on_face_info,
                        char_name=char_name,
                        expression_summary=manifest.get("expressionSummary"),
                        part_meta_map=part_meta_map,
                        manifest=manifest,
                    )
                except TypeError:
                    res.face_ctrl, res.face_sliders = build_facial_controller(
                        expr_data, part_id_to_bs, root_grp, prefix,
                        head_joint=head_jnt, fx_meshes=fx_meshes, face_ctrl_layer=lyr_ctrl_face,
                        bone_name_to_node=bone_name_to_node, geo_group=geo_grp, out_on_face=on_face_info,
                    )
                res.on_face_grp = on_face_info.get("group") if isinstance(on_face_info.get("group"), str) else None
                res.on_face_ctrls = on_face_info.get("ctrls") if isinstance(on_face_info.get("ctrls"), dict) else {}
                for fe in (on_face_info.get("fallback_ledger") or []):
                    if isinstance(fe, dict):
                        unified_ledger.append(normalize_ledger_entry(fe, "expression"))
            except Exception as exc:
                unified_ledger.append(make_imp_ledger_entry(
                    "IMP_FACE_CTRL_FALLBACK", prefix,
                    f"表情控制器构建异常：{exc}", "skip_face_ctrl",
                    severity="warn", recoverable=True,
                ))

        _timings["face_intimate"] = round(_time.perf_counter() - _t0, 3)
        _t0 = _time.perf_counter()
        # 6. Secondary FK Chains (Hair/Clothes/Acc/Bust/Butt) + Optional Local-Toggle Physics (Clothes & Acc ONLY!)
        do_sec_fk = opts.build_secondary_fk or opts.build_physics
        if do_sec_fk:
            do_dyn = opts.enable_clothes_acc_physics and (opts.physics_mode != "fk_only")
            mode_desc = "次级 FK 链 + 服装/饰品局部可控无损物理层 (默认关闭)" if do_dyn else "纯次级 FK 控制链"
            log(f"6/7 构建头发/飘带/裙摆/饰品次级控制 ({mode_desc})...")
            phys_path = os.path.join(base_dir, manifest.get("physics", "physics.json"))
            phys_data = _load_json(phys_path)
            if not phys_data and manifest.get("physicsSummary"):
                unified_ledger.append(make_imp_ledger_entry(
                    "IMP_PHYS_FILE_MISSING", prefix,
                    "未找到 physics.json 文件，次级链将按骨骼深度兜底", "depth_fallback_fk",
                    severity="warn", recoverable=True,
                ))
            try:
                res.physics_ctrl, res.fk_chains = build_secondary_and_physics_rig(
                    phys_data,
                    bone_id_to_node,
                    root_grp,
                    prefix,
                    enable_clothes_acc_physics=do_dyn,
                    scale=eff_scale,
                    outfit_ctrl=res.outfit_ctrl,
                    slot_index_to_selector=slot_index_to_selector,
                    secondary_fk_layer=lyr_ctrl_fk,
                    bone_name_to_node=bone_name_to_node,
                    geo_group=geo_grp,
                    out_ledger=unified_ledger,
                )
            except Exception as exc:
                for cand_del in (f"{prefix}_Secondary_GRP", f"{prefix}_CTRL_Physics"):
                    for node_del in cmds.ls(cand_del, f"*:{cand_del}", type="transform", long=True) or []:
                        if cmds.objExists(node_del):
                            try:
                                cmds.delete(node_del)
                            except Exception:
                                pass
                unified_ledger.append(make_imp_ledger_entry(
                    "IMP_SECONDARY_RIG_FALLBACK", prefix,
                    f"次级 FK 构建异常已回滚：{exc}", "rollback_secondary_keep_deform_joints",
                    severity="warn", recoverable=True,
                ))
        else:
            log("6/7 已跳过次级 FK / 物理构建。")

        # 7. Character Animation Rig (ADV-Style / Official ADV / HumanIK / None)
        _timings["secondary_fk"] = round(_time.perf_counter() - _t0, 3)
        _t0 = _time.perf_counter()
        rig_mode = opts.rig_mode
        if rig_mode == "none" and opts.build_hik:
            rig_mode = "hik"

        aux_ctrls = [c for c in (res.outfit_ctrl, res.face_ctrl, res.physics_ctrl, res.intimate_ctrl) if c]

        _trunk_detail: Dict[str, float] = {}
        try:
            if rig_mode == "adv_official":
                log("7/7 检测官方 AdvancedSkeleton 并自动拟合 FitSkeleton 与驱动绑定 (含大臂/头 Global 全局属性)...")
                adv_main = build_official_adv_rig(
                    prefix, bone_name_to_node, root_grp, skel_grp,
                    extra_ctrls_to_parent=aux_ctrls, geo_group=geo_grp, out_ledger=unified_ledger,
                )
                if adv_main:
                    res.rig_type = "Official AdvancedSkeleton"
                    res.rig_main = adv_main
                else:
                    log("   官方 ADV 构建未完成，已自动回退内置绑定（详见 Script Editor [KK_Maya] 警告）...")
                    res.rig_main = build_adv_style_rig(
                        prefix, bone_name_to_node, root_grp, skel_grp,
                        extra_ctrls_to_parent=aux_ctrls, geo_group=geo_grp, out_ledger=unified_ledger,
                        out_timings=_trunk_detail,
                    )
                    res.rig_type = "ADV-Style Built-in (fallback)" if res.rig_main else "Skeleton Only (fallback)"
            elif rig_mode == "adv_style":
                log("7/7 构建 ADV 风格全身动画绑定 (Main/RootX/IK-FK/Global大臂与头/脚部滚转/手指/视线)...")
                res.rig_main = build_adv_style_rig(
                    prefix, bone_name_to_node, root_grp, skel_grp,
                    extra_ctrls_to_parent=aux_ctrls, geo_group=geo_grp, out_ledger=unified_ledger,
                    out_timings=_trunk_detail,
                )
                res.rig_type = "ADV-Style Built-in" if res.rig_main else "Skeleton Only (fallback)"
            elif rig_mode == "hik":
                log("7/7 自动映射 Maya HumanIK (HIK) 骨骼并生成控制绑定...")
                res.hik_character = build_humanik_rig(
                    prefix, bone_name_to_node, create_control_rig=opts.hik_control_rig, out_ledger=unified_ledger
                )
                res.rig_type = "Maya HumanIK" if res.hik_character else "Skeleton Only (fallback)"
            else:
                log("7/7 保留原始蒙皮骨骼（未创建额外身体控制器）。")
                res.rig_type = "Skeleton Only"
        except Exception as exc:
            res.rig_main = None
            res.hik_character = None
            res.rig_type = "Skeleton Only (fallback)"
            unified_ledger.append(make_imp_ledger_entry(
                "IMP_TRUNK_DEFORM_FALLBACK", prefix,
                f"躯干绑定异常，降级保留可 K 帧变形骨：{exc}", "preserve_keyable_deform_joints",
                severity="error", recoverable=True,
            ))

        if rig_mode != "none" and not res.rig_main and not res.hik_character:
            try:
                cmds.setAttr(f"{lyr_jnt_deform}.visibility", 1)
            except Exception:
                pass
            unified_ledger.append(make_imp_ledger_entry(
                "IMP_TRUNK_DEFORM_FALLBACK", prefix,
                "躯干控制器未生成，已保留干净可 K 帧变形骨并显示骨骼层", "preserve_keyable_deform_joints",
                severity="warn", recoverable=True,
            ))

        # Refresh reparented controller full paths so callers always have valid DAG paths
        if res.outfit_ctrl:
            oc_short = res.outfit_ctrl.split("|")[-1].split(":")[-1]
            hits = cmds.ls(res.outfit_ctrl, oc_short, f"*:{oc_short}", type="transform", long=True) or []
            if hits:
                res.outfit_ctrl = hits[0]
        if res.physics_ctrl:
            pc_short = res.physics_ctrl.split("|")[-1].split(":")[-1]
            hits = cmds.ls(res.physics_ctrl, pc_short, f"*:{pc_short}", type="transform", long=True) or []
            if hits:
                res.physics_ctrl = hits[0]

        # 7.5 Mount Auto Skirt-Lift (pure DG) & 3D Wireframe-Sphere Facial Panel BEFORE Overhead Master
        # so Kongzhiqi_Toushi covers all panel curves and Biaoqing_Mianban drives the new panel.
        if getattr(opts, "build_skirt_auto_lift", True) and res.rig_main:
            try:
                res.extra["skirt_auto_lift"] = build_skirt_auto_lift(prefix, main_ctrl=res.rig_main)
            except Exception as exc:
                unified_ledger.append(make_imp_ledger_entry(
                    "IMP_SKIRT_LIFT_WARN", prefix,
                    f"自动抬腿顶裙挂载异常：{exc}", "skip_skirt_auto_lift",
                    severity="warn", recoverable=True,
                ))

        old_face_board_off = on_face_info.get("board_off") if isinstance(on_face_info.get("board_off"), str) else None
        fp_panel_root: Optional[str] = None
        if getattr(opts, "build_facial_panel", True) and opts.build_face_ctrl and part_id_to_bs:
            try:
                face_mesh_list = [
                    m_tr for _, _, m_tr, _, _, cat in base_records
                    if str(cat).lower() == "head" and cmds.objExists(m_tr)
                ]
                if not face_mesh_list:
                    seen_fm = set()
                    for _, (bs_n, _) in part_id_to_bs.items():
                        for m_cand in cmds.listConnections(f"{bs_n}.outputGeometry", s=False, d=True) or []:
                            tr_hits = cmds.listRelatives(m_cand, parent=True, fullPath=True) or []
                            tr_n = tr_hits[0] if tr_hits else m_cand
                            if "o_body" not in tr_n.lower() and tr_n not in seen_fm and cmds.objExists(tr_n):
                                seen_fm.add(tr_n)
                                face_mesh_list.append(tr_n)
                head_jnt = bone_name_to_node.get("cf_j_head") or bone_name_to_node.get("cm_j_head")
                if "Official" in str(res.rig_type):
                    has_existing_eye_aim = True
                else:
                    bare_p = prefix.split(":")[-1]
                    ea_short = sanitize_maya_name(f"{bare_p}_CTRL_EyeAim")
                    ea_hits = cmds.ls(ea_short, f"*:{ea_short}", type="transform", long=True) or []
                    has_existing_eye_aim = any(h.startswith(root_grp + "|") for h in ea_hits) if root_grp else bool(ea_hits)
                fp_res = build_facial_panel(
                    prefix=prefix,
                    head_joint=head_jnt,
                    face_meshes=face_mesh_list,
                    main_ctrl=res.rig_main,
                    parent_group=root_grp,
                    enable_eye_aim=(not has_existing_eye_aim),
                    existing_target_pmas=on_face_info.get("target_pmas"),
                    def_fade_pmas=on_face_info.get("def_fade_pmas"),
                )
                res.extra["facial_panel"] = fp_res
                cand_root = fp_res.get("panel_root") if isinstance(fp_res, dict) else None
                if isinstance(cand_root, str) and cmds.objExists(cand_root):
                    fp_panel_root = cand_root
                    if old_face_board_off and cmds.objExists(old_face_board_off):
                        try:
                            cmds.setAttr(f"{old_face_board_off}.visibility", 0)
                        except Exception:
                            pass
            except Exception as exc:
                unified_ledger.append(make_imp_ledger_entry(
                    "IMP_FACIAL_PANEL_WARN", prefix,
                    f"3D 线条圆球表情面板挂载异常：{exc}", "keep_legacy_face_board",
                    severity="warn", recoverable=True,
                ))

        # 8. Overhead Pinyin Master Controller (`*_Touding_Zongkong`) above Head
        _timings["trunk_rig"] = round(_time.perf_counter() - _t0, 3)
        _t0 = _time.perf_counter()
        face_board_off = fp_panel_root if fp_panel_root else old_face_board_off
        try:
            res.overhead_ctrl = build_overhead_master_controller(
                prefix=prefix,
                root_group=root_grp,
                geo_group=geo_grp,
                skel_group=skel_grp,
                bone_name_to_node=bone_name_to_node,
                rig_main=res.rig_main,
                rig_type=res.rig_type,
                outfit_ctrl=res.outfit_ctrl,
                face_ctrl=res.face_ctrl,
                face_board_off=face_board_off,
                on_face_grp=res.on_face_grp,
                intimate_ctrl=res.intimate_ctrl,
                physics_ctrl=res.physics_ctrl,
                geo_layers=[lyr_geo_body, lyr_geo_outfits],
                jnt_layer=lyr_jnt_deform,
                char_name=char_name,
            )
            if fp_panel_root and res.overhead_ctrl and cmds.attributeQuery("Biaoqing_Mianban", node=res.overhead_ctrl, exists=True):
                cmds.setAttr(f"{res.overhead_ctrl}.Biaoqing_Mianban", True)
        except Exception as exc:
            unified_ledger.append(make_imp_ledger_entry(
                "IMP_OVERHEAD_CTRL_FALLBACK", prefix,
                f"头顶总控构建异常：{exc}", "skip_overhead_ctrl",
                severity="warn", recoverable=True,
            ))
        try:
            from .ctrl_face import proxy_material_expr_attrs, wire_fleshy_eyes
            from .ctrl_master import build_proxy_cage_rig, wire_breathing_rig
            wire_fleshy_eyes(prefix, bone_name_to_node, res.rig_main, res.rig_type, on_face_info)
            proxy_material_expr_attrs(prefix, res.face_ctrl, res.intimate_ctrl)
            wire_breathing_rig(prefix, bone_name_to_node, res.overhead_ctrl, res.rig_main)
            build_proxy_cage_rig(prefix, bone_name_to_node, root_grp, geo_grp, res.overhead_ctrl)
        except Exception as exc:
            res.warnings.append(f"Micro-performance / Proxy rig warning: {exc}")

        # Configure Viewport 2.0 for crisp anime textures & Depth Peeling transparency
        setup_anime_viewport()

        if getattr(opts, "build_vp2_outlines", False):
            try:
                out_fn = getattr(_materials, "build_vp2_toon_outlines", None)
                if callable(out_fn):
                    res.extra["vp2_outlines"] = out_fn(
                        prefix,
                        thickness=float(getattr(opts, "vp2_outline_thickness", 0.08)),
                        winding_flipped_meshes=winding_flipped_meshes,
                        shader_map=shader_map,
                    )
            except Exception as exc:
                unified_ledger.append(make_imp_ledger_entry(
                    "IMP_MAT_OUTLINE_WARN", prefix,
                    f"VP2 描边构建异常：{exc}", "skip_vp2_outlines",
                    severity="warn", recoverable=True,
                ))

        # Window 2 Arnold opacity flags (guarded: only when mtoa is already loaded)
        try:
            if cmds.pluginInfo("mtoa", q=True, loaded=True):
                from .render_arnold import sync_arnold_opacity_flags
                sync_arnold_opacity_flags(prefix=prefix)
        except Exception as exc:
            res.warnings.append(f"sync_arnold_opacity_flags warning: {exc}")

        # Auto-detect high heels & ground feet cleanly at Y=0 (zero effect on flat shoes/barefoot)
        try:
            from .heel_fix import apply_high_heel_grounding, detect_heel_meta_from_scene, write_root_heel_state
            heel_meta_by_slot: Dict[str, dict] = {}
            for o in manifest.get("outfits", []):
                if isinstance(o, dict) and isinstance(o.get("heelMeta"), dict):
                    heel_meta_by_slot[str(int(o.get("slotIndex", 0)))] = o["heelMeta"]
            if heel_meta_by_slot and cmds.objExists(root_grp):
                try:
                    if not cmds.attributeQuery("kkHeelMetaBySlot", node=root_grp, exists=True):
                        cmds.addAttr(root_grp, longName="kkHeelMetaBySlot", dataType="string", keyable=False)
                    cmds.setAttr(f"{root_grp}.kkHeelMetaBySlot", json.dumps(heel_meta_by_slot, ensure_ascii=False), type="string")
                except Exception:
                    pass
            slot_heel_meta = None
            for o in manifest.get("outfits", []):
                if int(o.get("slotIndex", -1)) in [int(s) for s in (opts.selected_slots or [0])]:
                    slot_heel_meta = o.get("heelMeta")
                    break
            if getattr(opts, "auto_fix_high_heels", True):
                h_res = apply_high_heel_grounding(
                    prefix, enable=True, heel_meta=slot_heel_meta, bone_name_to_node=bone_name_to_node, record_baseline=True
                )
                res.extra["heelMeta"] = h_res
                if h_res.get("isHighHeel"):
                    log(f"   检测到高跟鞋 (坡角 {h_res.get('soleSlopeDeg', 0):.1f}°)，已自动校正着地: HeelPitch={h_res.get('heelPitchDeg', 0):+.1f}°, 抬升 {h_res.get('floorLiftCm', 0):+.2f}cm")
            else:
                h_meta = detect_heel_meta_from_scene(prefix, slot_heel_meta)
                write_root_heel_state(prefix, h_meta, enabled=False)
                res.extra["heelMeta"] = h_meta
        except Exception as exc:
            res.warnings.append(f"high_heel_fix warning: {exc}")

        # Optional: apply exported current_pose.json if explicitly requested
        if getattr(opts, "apply_current_pose", False) and manifest.get("currentPose"):
            cur_pose_path = os.path.join(base_dir, str(manifest["currentPose"]).replace("/", os.sep))
            if os.path.isfile(cur_pose_path):
                try:
                    from .pose_library import apply_pose_entry
                    apply_pose_entry(prefix, {"kind": "pose", "file": cur_pose_path}, scope="full", weight=1.0)
                except Exception as exc:
                    res.warnings.append(f"apply_current_pose warning: {exc}")

        # Deduplicate unified 8-field fallback_ledger & persist on root_grp
        dedup_ledger: List[dict] = []
        seen_lkeys = set()
        for entry in unified_ledger:
            norm_e = normalize_ledger_entry(entry)
            lk = (norm_e["stage"], norm_e["code"], norm_e["target"], norm_e["fallbackAction"], norm_e["message"])
            if lk not in seen_lkeys:
                seen_lkeys.add(lk)
                dedup_ledger.append(norm_e)

        _timings["overhead_post"] = round(_time.perf_counter() - _t0, 3)
        _timings["total"] = round(_time.perf_counter() - _t_import_start, 3)
        if _trunk_detail:
            _timings["trunk_detail"] = _trunk_detail
        res.extra["timings"] = _timings
        res.extra["fallback_ledger"] = dedup_ledger
        res.extra["namespace"] = active_ns
        res.extra["schemaVersion"] = str(manifest.get("schemaVersion") or "")
        try:
            cmds.addAttr(root_grp, longName="kkFallbackLedger", dataType="string", keyable=False)
            cmds.setAttr(f"{root_grp}.kkFallbackLedger", json.dumps(dedup_ledger, ensure_ascii=False), type="string")
        except Exception:
            pass

        # Frame character nicely in viewport
        try:
            cmds.select(root_grp, replace=True)
            cmds.viewFit()
            cmds.select(clear=True)
        except Exception:
            pass

        _t_summary = " ".join(
            f"{k}={v:.2f}s" if isinstance(v, (int, float)) else f"{k}={v}"
            for k, v in _timings.items()
        )
        log(f"分阶段耗时: {_t_summary}")
        log(f"导入全部完成！骨骼: {res.bone_count}，网格: {res.mesh_count}，绑定: {res.rig_type}，台账: {len(dedup_ledger)} 条，根节点: {root_grp}")
        return res
    finally:
        disable_unsafe_deformer_evaluator(log_cb=log)
        if _prev_em_mode and _prev_em_mode != "off":
            try:
                cmds.evaluationManager(mode=_prev_em_mode)
            except Exception:
                pass
        if _prev_undo_state:
            try:
                cmds.undoInfo(stateWithoutFlush=True)
            except Exception:
                pass
        if _gui_suspended:
            try:
                cmds.refresh(suspend=False)
            except Exception:
                pass
        try:
            cmds.namespace(set=":")
        except Exception:
            pass


def _link_body_overlay_uvs(
    mesh_tr: str,
    jobs: List[Tuple[str, str]],
    bone_name_to_node: Optional[Dict[str, str]] = None,
    warnings_out: Optional[List[str]] = None,
) -> None:
    """Link Koikatsu body overlay textures (_overtex1=nipples, _overtex2=underhair) to exact Maya UV sets.

    Uses height-normalized body bounds & skeleton joints (works on ANY height/chibi/tall/male/female body!).
    """
    try:
        shape_dag = _get_visible_mesh_shape_dag(mesh_tr)
        shape_full = shape_dag.fullPathName()
        uv_sets = cmds.polyUVSet(shape_full, q=True, allUVSets=True) or ["map1"]
        if len(uv_sets) <= 1:
            return
        if "map1" in uv_sets:
            try:
                cmds.polyUVSet(shape_full, currentUVSet=True, uvSet="map1")
            except Exception:
                pass

        # Compute adaptive chest & groin Y bands from actual body vertices / joints (zero hardcoded Citlali Y!)
        fn = om2.MFnMesh(shape_dag)
        pts = fn.getPoints(om2.MSpace.kWorld)
        if not pts:
            return
        ys = [p.y for p in pts]
        min_y, max_y = min(ys), max(ys)
        body_h = max(40.0, max_y - min_y)
        bmap = bone_name_to_node or {}

        chest_y = min_y + body_h * 0.78
        groin_y = min_y + body_h * 0.56
        for cn in ("cf_d_bnip01_L", "cf_j_bust02_L", "cf_j_spine03", "cm_j_spine03"):
            j = bmap.get(cn)
            if j and cmds.objExists(j):
                chest_y = float(cmds.xform(j, q=True, ws=True, translation=True)[1])
                break
        for gn in ("cf_J_Vagina_F", "cf_j_kokan", "cf_j_hips", "cm_j_hips"):
            j = bmap.get(gn)
            if j and cmds.objExists(j):
                gy = float(cmds.xform(j, q=True, ws=True, translation=True)[1])
                groin_y = gy - (0.06 * body_h if "hips" in gn else 0.0)
                break

        band = max(4.5, body_h * 0.055)
        x_chest_min, x_chest_max = body_h * 0.025, body_h * 0.095
        x_groin_max = body_h * 0.055
        nip_vids = [i for i, p in enumerate(pts) if (chest_y - band) <= p.y <= (chest_y + band) and x_chest_min <= abs(p.x) <= x_chest_max and p.z > 1.5]
        pub_vids = [i for i, p in enumerate(pts) if (groin_y - band) <= p.y <= (groin_y + band) and abs(p.x) <= x_groin_max and p.z > 0.0]

        def _uv_set_score(uv_name: str, vids: List[int]) -> float:
            if not vids or uv_name not in uv_sets:
                return -1.0
            try:
                us, vs = fn.getUVs(uv_name)
                if len(us) == len(pts):
                    v_to_uv = {vi: (us[vi], vs[vi]) for vi in vids if vi < len(us)}
                else:
                    _, uv_ids = fn.getAssignedUVs(uv_name)
                    _, v_ids = fn.getVertices()
                    v_to_uv = {}
                    for fv_v, fv_uv in zip(v_ids, uv_ids):
                        if fv_v not in v_to_uv and 0 <= fv_uv < len(us):
                            v_to_uv[fv_v] = (us[fv_uv], vs[fv_uv])
                in_box = 0
                u_vals = []
                for vi in vids:
                    uvp = v_to_uv.get(vi)
                    if not uvp:
                        continue
                    u, v = uvp
                    if 0.02 < u < 0.98 and 0.02 < v < 0.98:
                        in_box += 1
                        u_vals.append(u)
                if in_box < 5:
                    return 0.0
                span = (max(u_vals) - min(u_vals)) if u_vals else 0.0
                return in_box * (0.2 + span)
            except Exception:
                return 0.0

        extra_sets = [s for s in uv_sets if s != "map1"]
        role_to_uv: Dict[str, str] = {}
        if extra_sets:
            # Default Koikatsu order: uv2 = nipple, uv3 = underhair; verify via vertex scores!
            best_nip = max(extra_sets, key=lambda s: _uv_set_score(s, nip_vids))
            role_to_uv["nipple"] = best_nip if _uv_set_score(best_nip, nip_vids) > 0 else ("uv2" if "uv2" in extra_sets else extra_sets[0])
            rem = [s for s in extra_sets if s != role_to_uv["nipple"]]
            if rem:
                best_pub = max(rem, key=lambda s: _uv_set_score(s, pub_vids))
                role_to_uv["underhair"] = best_pub if _uv_set_score(best_pub, pub_vids) > 0 else ("uv3" if "uv3" in rem else rem[0])
            else:
                role_to_uv["underhair"] = "map1"
            role_to_uv["uv4"] = "uv4" if "uv4" in extra_sets else "map1"

        uv_name_to_idx: Dict[str, int] = {}
        for mi in cmds.getAttr(f"{shape_full}.uvSet", multiIndices=True) or []:
            try:
                un = cmds.getAttr(f"{shape_full}.uvSet[{mi}].uvSetName")
                if un:
                    uv_name_to_idx[str(un)] = int(mi)
            except Exception:
                pass

        for file_node, role in jobs:
            target_uv = role_to_uv.get(role, "map1")
            if target_uv not in uv_sets or target_uv == "map1":
                continue
            uv_idx = uv_name_to_idx.get(target_uv, uv_sets.index(target_uv))
            uv_plug = f"{shape_full}.uvSet[{uv_idx}].uvSetName"
            try:
                cmds.uvLink(make=True, uvSet=uv_plug, texture=file_node)
                # Verify uvChooser actually wired; if not, wire uvChooser explicitly
                p2ds = cmds.listConnections(f"{file_node}.uvCoord", s=True, d=False) or []
                dst_node = p2ds[0] if p2ds else file_node
                uvcs = cmds.listConnections(f"{dst_node}.uvCoord", s=True, d=False, type="uvChooser") or []
                if not uvcs:
                    uvc = cmds.createNode("uvChooser", name=sanitize_maya_name(f"{file_node}_uvc"))
                    cmds.connectAttr(uv_plug, f"{uvc}.uvSets[0]", force=True)
                    cmds.connectAttr(f"{uvc}.outUv", f"{dst_node}.uvCoord", force=True)
                    for ua, da in (("outVertexUvOne", "vertexUvOne"), ("outVertexUvTwo", "vertexUvTwo"), ("outVertexUvThree", "vertexUvThree"), ("outVertexCameraOne", "vertexCameraOne")):
                        if cmds.attributeQuery(da, node=dst_node, exists=True):
                            cmds.connectAttr(f"{uvc}.{ua}", f"{dst_node}.{da}", force=True)
            except Exception as exc:
                if warnings_out is not None:
                    warnings_out.append(f"uvLink({file_node} -> {target_uv}) warning: {exc}")
    except Exception as exc:
        if warnings_out is not None:
            warnings_out.append(f"_link_body_overlay_uvs warning: {exc}")


def import_prop(
    manifest_path: str,
    prefix: Optional[str] = None,
    scale: float = DEFAULT_SCALE,
    shader_type: str = "animeToon",
    log_cb: Optional[Callable[[str], None]] = None,
) -> ImportResult:
    """Import a Koikatsu Studio prop / item manifest and auto-rig it with rig_prop."""
    def _log(msg: str) -> None:
        if log_cb:
            log_cb(msg)
        else:
            print(f"[KK_Maya] {msg}")

    manifest = _load_json(manifest_path)
    base_dir = os.path.dirname(os.path.abspath(manifest_path))
    prop_name = manifest.get("propName") or manifest.get("name") or os.path.basename(base_dir)
    display_name = str(manifest.get("displayName") or prop_name)
    attach_meta = manifest.get("attachmentMeta") or {}
    if not isinstance(attach_meta, dict):
        attach_meta = {}

    res = ImportResult()
    res.char_name = display_name
    res.prefix = sanitize_maya_name(prefix or f"KK_Prop_{prop_name}")

    space_and_scale = manifest.get("spaceAndScale") if isinstance(manifest.get("spaceAndScale"), dict) else {}
    eff_scale = float(space_and_scale.get("unitScaleToMayaCm", scale) or scale) if scale == DEFAULT_SCALE else float(scale)
    unified_ledger: List[dict] = [
        normalize_ledger_entry(e, "exporter")
        for e in (manifest.get("fallback_ledger") or [])
        if isinstance(e, dict)
    ]

    root = cmds.group(empty=True, name=f"{res.prefix}_GRP")
    geo_grp = cmds.group(empty=True, name=f"{res.prefix}_GEO", parent=root)
    cmds.setAttr(f"{geo_grp}.inheritsTransform", 0)
    skel_grp = cmds.group(empty=True, name=f"{res.prefix}_SKEL", parent=root)
    rig_grp = cmds.group(empty=True, name=f"{res.prefix}_RIG", parent=root)
    res.root_group = root

    skel_data = _load_json(os.path.join(base_dir, manifest.get("skeleton", "skeleton.json")))
    if not skel_data.get("bones") and manifest.get("bones"):
        skel_data = {"bones": manifest.get("bones", [])}

    bone_id_to_node: Dict[int, str] = {}
    bone_name_to_node: Dict[str, str] = {}
    bone_id_to_role: Dict[int, str] = {}
    if skel_data.get("bones"):
        bone_id_to_node, bone_name_to_node = _create_skeleton(
            skel_data, skel_grp, res.prefix, eff_scale, unit_scale=eff_scale, out_ledger=unified_ledger
        )
        for b in skel_data.get("bones", []):
            try:
                bone_id_to_role[int(b.get("id", 0))] = str(b.get("role", "")).lower()
            except Exception:
                pass

    mat_data = _load_json(os.path.join(base_dir, manifest.get("materials", "materials.json")))
    sg_map: Dict[int, str] = {}
    shader_map: Dict[int, str] = {}
    mat_ledger: List[dict] = []
    if mat_data.get("materials"):
        try:
            sg_map, shader_map = build_materials(
                mat_data.get("materials", []), base_dir, res.prefix, shader_type=shader_type,
                out_fallback_ledger=mat_ledger,
            )
        except TypeError:
            sg_map, shader_map = build_materials(mat_data.get("materials", []), base_dir, res.prefix, shader_type=shader_type)
            get_fn = getattr(_materials, "get_last_fallback_ledger", None)
            if callable(get_fn):
                mat_ledger = list(get_fn() or [])
    for me in mat_ledger:
        if isinstance(me, dict):
            unified_ledger.append(normalize_ledger_entry(me, "material"))

    physics_rel = manifest.get("physics", "physics.json")
    physics_data = _load_json(os.path.join(base_dir, physics_rel)) if physics_rel else {}

    part_id_to_bs: Dict[str, Tuple[str, Dict[str, str]]] = {}
    imported_parts: List[Tuple[str, str, bool]] = []
    prop_part_records: List[Tuple[dict, str]] = []
    for part_meta in (manifest.get("parts") or manifest.get("baseParts") or []):
        mesh_tr, _ = _import_single_part(
            part_meta, base_dir, geo_grp, sg_map, bone_id_to_node,
            res.prefix, eff_scale, part_id_to_bs, bone_name_to_node=bone_name_to_node,
        )
        if mesh_tr:
            _tag_part_v5_attrs(mesh_tr, part_meta)
            prop_part_records.append((part_meta, mesh_tr))
            is_active = bool(part_meta.get("active", True))
            if not is_active:
                try:
                    cmds.setAttr(f"{mesh_tr}.visibility", 0)
                except Exception:
                    pass
            imported_parts.append((mesh_tr, str(part_meta.get("name", mesh_tr.split("|")[-1])), is_active))
            res.mesh_count += 1

    winding_flipped_meshes = _collect_winding_flipped_meshes(prop_part_records)
    cull_sync_res: dict = {}
    try:
        cull_fn = getattr(_materials, "apply_material_cull_flags", None)
        if callable(cull_fn):
            cull_sync_res = cull_fn(
                prefix=res.prefix,
                shader_map=shader_map,
                winding_flipped_meshes=winding_flipped_meshes,
            )
    except Exception as exc:
        unified_ledger.append(make_imp_ledger_entry(
            "IMP_MAT_CULL_SYNC_WARN", res.prefix,
            f"道具材质双面/剔除标记同步异常：{exc}", "keep_default_cull_flags",
            severity="warn", recoverable=True,
        ))

    try:
        sanitize_skeleton_and_skin_weights(
            root, skel_group=skel_grp, geo_group=geo_grp, max_influences=4,
            out_ledger=unified_ledger, space_and_scale=space_and_scale,
            part_records=prop_part_records, bone_id_to_node=bone_id_to_node, bone_name_to_node=bone_name_to_node,
        )
    except Exception:
        pass

    bs_nodes = [v[0] for v in part_id_to_bs.values() if v and v[0]]
    all_joints = list(bone_name_to_node.values())
    if bone_id_to_role:
        rig_joints = [
            node for bid, node in bone_id_to_node.items()
            if bone_id_to_role.get(bid, "") != "helper"
        ]
        joint_nodes = rig_joints if rig_joints else all_joints
    else:
        joint_nodes = all_joints

    prop_rig = build_tiered_prop_rig(
        joint_nodes, bs_nodes, res.prefix, rig_grp, ctrl_scale=1.0, geo_group=geo_grp, out_ledger=unified_ledger
    )

    wt = manifest.get("studioWorldTransform")
    master_ctrl = prop_rig.get("master_ctrl")
    if wt and master_ctrl and cmds.objExists(master_ctrl):
        if isinstance(wt, (list, tuple)) and len(wt) == 3:
            mp = unity_pos_to_maya((float(wt[0]), float(wt[1]), float(wt[2])), scale)
            cmds.xform(master_ctrl, ws=True, t=mp)
        elif isinstance(wt, dict):
            pos = wt.get("pos")
            rot = wt.get("rot")
            if isinstance(pos, (list, tuple)) and len(pos) == 3:
                mp = unity_pos_to_maya((float(pos[0]), float(pos[1]), float(pos[2])), scale)
                cmds.xform(master_ctrl, ws=True, t=mp)
            if isinstance(rot, (list, tuple)) and len(rot) == 4:
                mq = unity_quat_to_maya((float(rot[0]), float(rot[1]), float(rot[2]), float(rot[3])))
                cmds.xform(master_ctrl, ws=True, ro=quat_to_euler_xyz_deg(mq))
            # Never double-scale when vertices already baked Studio lossyScale.
            scale_baked = bool(wt.get("scaleBakedIntoMesh", True))
            orig_sc = wt.get("origLossyScale")
            if not scale_baked and isinstance(orig_sc, (list, tuple)) and len(orig_sc) == 3:
                try:
                    cmds.setAttr(f"{master_ctrl}.scale", float(orig_sc[0]), float(orig_sc[1]), float(orig_sc[2]))
                except Exception:
                    pass

    # Guard-add equip/variant controls and metadata on master_ctrl (compatible with future rig_prop upgrades)
    if master_ctrl and cmds.objExists(master_ctrl):
        try:
            default_eq = bool(attach_meta.get("visible", True))
            if not cmds.attributeQuery("Equipped", node=master_ctrl, exists=True):
                cmds.addAttr(master_ctrl, longName="Equipped", niceName="装上/卸下", attributeType="bool", defaultValue=default_eq, keyable=True)
                cmds.connectAttr(f"{master_ctrl}.Equipped", f"{geo_grp}.visibility", force=True)
            if len(imported_parts) >= 2 or any(not act for _, _, act in imported_parts):
                for p_idx, (p_tr, p_name, p_act) in enumerate(imported_parts):
                    pa = f"Part_{p_idx:02d}_Vis"
                    if not cmds.attributeQuery(pa, node=master_ctrl, exists=True):
                        cmds.addAttr(
                            master_ctrl,
                            longName=pa,
                            niceName=sanitize_maya_name(p_name, f"Part_{p_idx:02d}")[:28],
                            attributeType="bool",
                            defaultValue=p_act,
                            keyable=True,
                        )
                        cmds.connectAttr(f"{master_ctrl}.{pa}", f"{p_tr}.visibility", force=True)
            for s_attr, s_val in (
                ("kkAssetKind", "prop"),
                ("kkDisplayName", display_name),
                ("kkParentChar", str(attach_meta.get("parentName", ""))),
                ("kkParentBone", str(attach_meta.get("parentBoneName", ""))),
            ):
                if not cmds.attributeQuery(s_attr, node=master_ctrl, exists=True):
                    cmds.addAttr(master_ctrl, longName=s_attr, dataType="string", keyable=False)
                cmds.setAttr(f"{master_ctrl}.{s_attr}", s_val, type="string")
        except Exception as exc:
            res.warnings.append(f"Prop equip/meta attrs warning: {exc}")

    setup_anime_viewport()
    try:
        if cmds.pluginInfo("mtoa", q=True, loaded=True):
            from .render_arnold import sync_arnold_opacity_flags
            sync_arnold_opacity_flags(prefix=res.prefix)
    except Exception as exc:
        res.warnings.append(f"sync_arnold_opacity_flags warning: {exc}")
    res.bone_count = len(all_joints)
    res.blendshape_meshes = len(bs_nodes)
    res.rig_type = f"Tiered Prop Rig ({prop_rig.get('tier', 'rigid_0_1')})"
    res.rig_main = master_ctrl
    res.extra = {
        "prop_rig": prop_rig,
        "attachment_meta": attach_meta,
        "physics_data": physics_data,
        "prop_parts": imported_parts,
        "fallback_ledger": unified_ledger,
        "winding_flipped_meshes": winding_flipped_meshes,
        "shader_map": dict(shader_map),
        "cull_sync": cull_sync_res,
    }
    try:
        cmds.addAttr(root, longName="kkFallbackLedger", dataType="string", keyable=False)
        cmds.setAttr(f"{root}.kkFallbackLedger", json.dumps(unified_ledger, ensure_ascii=False), type="string")
    except Exception:
        pass
    _log(f"Prop imported & auto-rigged: {root} (bones={res.bone_count}, rigJoints={len(joint_nodes)}, meshes={res.mesh_count})")
    return res
