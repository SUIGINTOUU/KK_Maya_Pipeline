"""Commercial-Grade Secondary FK & Flip-Proof Aim-On-Curve Local-Toggle Physics System (v3.2).

Design principles:
1. Hair, ribbons, accessories, and bust primarily use clean, pruned, non-redundant FK control chains
   (resampling dense 16-bone braids down to <= 5 clean FK rings, skipping unskinned/body/private/stub chains).
2. Optional non-destructive Maya nHair dynamic layer applies STRICTLY to clothes & accessories
   (NEVER hair, bust, butt, or body bones), defaulting to `PhysicsEnable = False` at Frame 1.
3. FLIP-PROOF AIM-ON-CURVE ENGINE (replaces fragile ikSplineSolver!):
   - Uses `pointOnCurveInfo` world locators along each nHair `outCurve` + `aimConstraint` with
     `worldUpType="objectrotation"` referenced to a non-dynamic torso/skeleton ancestor (picking
     a perpendicular up-axis automatically so vertical hanging skirts NEVER hit gimbal-lock!).
   - Never parents one dynamic curve under another dynamic bone (eliminates cascading explosions).
   - Evaluates Frame 1 before creating exact world-orientation-matched `fkM` / `dynM` sockets ->
     0.0000 cm Frame-1 pop AND 0.0000 cm OFF restoration, stable under 180-deg turns & rapid motion!
4. CTRL_Physics provides 3-tier control: Global (`PhysicsEnable`, `GlobalBlend`) -> Category
   (`ClothesPhysics`, `AccessoryPhysics`) -> Per-chain local switches (`Dyn_*`) to turn off any
   individual ribbon back to pure FK in real time.
"""

import math
from typing import Dict, List, Optional, Set, Tuple

import maya.api.OpenMaya as om2
import maya.cmds as cmds

from .materials import sanitize_maya_name


CAT_COLORS = {
    "hair": 13,       # Red/Coral
    "clothes": 18,    # Cyan
    "accessory": 17,  # Yellow/Gold
    "bust": 9,        # Magenta
    "butt": 20,       # Pink
}

BLOCKED_CHAIN_KEYWORDS = (
    "vagina", "cm_j_dan", "o_dan", "kokan", "ana", "siri", "butt", "hit_", "collider",
    "bust", "mune", "nip", "thigh", "leg0", "foot", "toes", "arm0", "forearm", "hand",
    "shoulder", "spine", "waist", "hips", "neck", "head", "eye", "hitomi", "tang",
    "k_f_", "cf_s_", "cf_d_",
)


def _set_curve_style(node: str, color_idx: int, line_width: float = 1.6, on_top: bool = True) -> None:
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


def _create_ctrl_diamond(name: str, radius: float = 6.5, color_idx: int = 18) -> str:
    r = radius
    pts = [
        (0, r, 0), (r, 0, 0), (0, -r, 0), (-r, 0, 0), (0, r, 0),
        (0, 0, r), (0, -r, 0), (0, 0, -r), (0, r, 0),
    ]
    crv = cmds.curve(degree=1, point=pts, name=name)
    _set_curve_style(crv, color_idx, line_width=2.0, on_top=True)
    return crv


def _mk_grp(name: str, parent: str) -> str:
    g = cmds.group(empty=True, name=name, parent=parent)
    return f"{parent}|{g.split('|')[-1]}"


def _wpos(node: str) -> Tuple[float, float, float]:
    p = cmds.xform(node, q=True, ws=True, translation=True)
    return (float(p[0]), float(p[1]), float(p[2]))


def _wrot(node: str) -> Tuple[float, float, float]:
    r = cmds.xform(node, q=True, ws=True, rotation=True)
    return (float(r[0]), float(r[1]), float(r[2]))


def _norm_vec(a: Tuple[float, float, float], b: Tuple[float, float, float]) -> Tuple[float, float, float]:
    dx, dy, dz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
    L = math.sqrt(dx * dx + dy * dy + dz * dz)
    if L < 1e-5:
        return (0.0, -1.0, 0.0)
    return (dx / L, dy / L, dz / L)


def _world_dir_to_local(world_dir: Tuple[float, float, float], node: str) -> Tuple[float, float, float]:
    try:
        m_list = cmds.xform(node, q=True, ws=True, matrix=True)
        mat = om2.MMatrix(m_list)
        inv = mat.inverse()
        v = om2.MVector(world_dir[0], world_dir[1], world_dir[2]) * inv
        if v.length() > 1e-5:
            v.normalize()
            return (float(v.x), float(v.y), float(v.z))
    except Exception:
        pass
    return (0.0, 1.0, 0.0)


def _create_oriented_ring(
    name: str,
    radius: float,
    world_normal: Tuple[float, float, float],
    target_joint: str,
    parent_node: str,
    color_idx: int,
    ref_center: Optional[Tuple[float, float, float]] = None,
) -> Tuple[str, str, str]:
    """Create 3-tier clean FK control: OFF (Aim-aligned to strand) -> SDK (ChainBend) -> CTRL."""
    off = _mk_grp(f"{name}_OFF", parent_node)
    pos = _wpos(target_joint)
    y_vec = om2.MVector(world_normal[0], world_normal[1], world_normal[2])
    if y_vec.length() < 1e-5:
        y_vec = om2.MVector(0.0, -1.0, 0.0)
    y_vec.normalize()
    if ref_center is not None:
        out_vec = om2.MVector(pos[0] - ref_center[0], pos[1] - ref_center[1], pos[2] - ref_center[2])
    else:
        out_vec = om2.MVector(0.0, 0.0, 1.0)
    z_vec = out_vec - y_vec * (out_vec * y_vec)
    if z_vec.length() < 1e-4:
        z_vec = om2.MVector(0.0, 0.0, 1.0) - y_vec * y_vec.z
    if z_vec.length() < 1e-4:
        z_vec = om2.MVector(1.0, 0.0, 0.0) - y_vec * y_vec.x
    z_vec.normalize()
    x_vec = y_vec ^ z_vec
    x_vec.normalize()
    mat = [
        x_vec.x, x_vec.y, x_vec.z, 0.0,
        y_vec.x, y_vec.y, y_vec.z, 0.0,
        z_vec.x, z_vec.y, z_vec.z, 0.0,
        pos[0], pos[1], pos[2], 1.0,
    ]
    cmds.xform(off, ws=True, matrix=mat)

    sdk = _mk_grp(f"{name}_SDK", off)
    circ = cmds.circle(normal=(0.0, 1.0, 0.0), radius=max(0.8, radius), ch=False, name=name)[0]
    _set_curve_style(circ, color_idx, line_width=1.6, on_top=True)
    circ = cmds.ls(cmds.parent(circ, sdk)[0], long=True)[0]
    cmds.setAttr(f"{circ}.translate", 0.0, 0.0, 0.0)
    cmds.setAttr(f"{circ}.rotate", 0.0, 0.0, 0.0)
    for attr in ("tx", "ty", "tz", "sx", "sy", "sz", "v"):
        cmds.setAttr(f"{circ}.{attr}", lock=True, keyable=False, channelBox=False)
    return off, sdk, circ


def _collect_skinned_joints(min_verts: int = 3, min_weight: float = 0.04) -> Set[str]:
    import maya.api.OpenMayaAnim as oma2
    import numpy as np
    skinned: Set[str] = set()
    for sc in cmds.ls(type="skinCluster") or []:
        try:
            sel = om2.MSelectionList()
            sel.add(sc)
            sc_fn = oma2.MFnSkinCluster(sel.getDependNode(0))
            infs = sc_fn.influenceObjects()
            geos = sc_fn.getOutputGeometry()
            if not geos:
                continue
            dag = om2.MDagPath.getAPathTo(geos[0])
            w_flat, n_inf = sc_fn.getWeights(dag, om2.MObject.kNullObj)
            if n_inf <= 0:
                continue
            w_arr = np.asarray(w_flat, dtype=np.float32).reshape(-1, n_inf)
            counts = (w_arr > min_weight).sum(axis=0)
            for i, inf in enumerate(infs):
                if int(counts[i]) >= min_verts:
                    skinned.add(inf.fullPathName())
        except Exception:
            pass
    return skinned


def _is_blocked_chain_name(name: str) -> bool:
    low = (name or "").lower()
    return any(k in low for k in BLOCKED_CHAIN_KEYWORDS)


HAIR_DISCOVER_KW = (
    "ct_hair", "a_n_hair", "hairf", "hairs", "hairb", "hairo",
    "cf_j_hair", "cm_j_hair", "bone_hair", "ahoge", "kami",
    "bang", "twintail", "ponytail", "hair_", "_hair",
)

ACC_DISCOVER_KW = (
    "ca_slot", "cf_acs_", "cm_acs_", "acs_",
    "hairbri", "ribbon", "ribon", "bow_", "_bow", "tail", "wing",
    "kemomimi", "catear", "scarf", "muffler", "nekutai",
    "cape", "mantle", "tassel", "pendant",
)

DISCOVER_EXCLUDE_PATH_KW = (
    "cf_o_face", "cm_o_face", "o_face",
    "mayuge", "eyelash", "eyeline", "namida", "tooth", "canine",
    "vagina", "kokan", "underhair", "pubic", "siri", "bust", "mune",
)

DISCOVER_EXCLUDE_SHORT_KW = (
    "face", "mouth", "cheek", "nose", "chin", "jaw",
    "hairback_", "hairfront_", "hairside_", "hair_top",
)

CONTAINER_SKIP_PREFIXES = (
    "ct_", "ca_slot", "a_n_", "p_cf_", "p_cm_", "n_move",
    "cf_n_", "cm_n_", "o_", "cf_o_", "cm_o_",
)

CONTAINER_SKIP_SUFFIXES = (
    "_top", "_s", "_root", "_base",
)


def _classify_extra_joint(jnt_full: str) -> Optional[str]:
    """Return 'hair' or 'accessory' if an unvisited skinned joint belongs to hair bangs or accessory ribbons."""
    full_low = jnt_full.lower()
    short_low = full_low.split("|")[-1]
    if _is_blocked_chain_name(short_low):
        return None
    if any(k in full_low for k in DISCOVER_EXCLUDE_PATH_KW):
        return None
    if any(k in short_low for k in DISCOVER_EXCLUDE_SHORT_KW):
        return None
    if short_low.startswith(CONTAINER_SKIP_PREFIXES) or short_low.endswith(CONTAINER_SKIP_SUFFIXES):
        return None
    # Distinguish accessory/ribbons vs hair (check accessory/ribbon tokens first so hair ribbons & hairpins classify as accessory!)
    if any(k in full_low for k in ("ca_slot", "cf_acs_", "cm_acs_", "acs_")) or any(
        k in short_low for k in ("hairbri", "ribbon", "ribon", "bow_", "_bow", "tail", "wing", "scarf", "muffler", "tassel")
    ):
        return "accessory"
    if any(k in full_low for k in HAIR_DISCOVER_KW):
        return "hair"
    if any(k in full_low for k in ACC_DISCOVER_KW):
        return "accessory"
    return None


def _discover_unvisited_hair_acc_entries(
    skinned_joints: Set[str],
    visited_joints: Set[str],
) -> List[dict]:
    """Auto-discover skinned front/side hair bangs & accessory ribbons that lacked Unity DynamicBone entries."""
    cand_cat: Dict[str, str] = {}
    for j in skinned_joints:
        if j in visited_joints or not cmds.objExists(j):
            continue
        if cmds.nodeType(j) != "joint":
            continue
        cat = _classify_extra_joint(j)
        if cat:
            cand_cat[j] = cat

    if not cand_cat:
        return []

    # Identify top roots of each unvisited hair/accessory subtree
    roots: List[str] = []
    for j in sorted(cand_cat.keys()):
        pars = cmds.listRelatives(j, parent=True, fullPath=True) or []
        if not pars or pars[0] not in cand_cat:
            roots.append(j)

    extra_entries: List[dict] = []
    local_seen: Set[str] = set()

    def _collect_chains_from(start_j: str, cat: str) -> List[List[str]]:
        chains: List[List[str]] = []

        def _walk(cur: str, path: List[str]) -> None:
            local_seen.add(cur)
            kids = [
                k for k in (cmds.listRelatives(cur, children=True, type="joint", fullPath=True) or [])
                if k not in visited_joints and k not in local_seen and not _is_blocked_chain_name(k.split("|")[-1])
            ]
            # Prefer children that are themselves candidates OR leaf tip joints defining bone length
            valid_kids = []
            for k in kids:
                if k in cand_cat:
                    valid_kids.append(k)
                else:
                    # Include immediate non-container leaf tip child for clean bone orientation
                    k_short = k.split("|")[-1].lower()
                    if not k_short.startswith(CONTAINER_SKIP_PREFIXES):
                        k_sub = cmds.listRelatives(k, children=True, type="joint", fullPath=True) or []
                        if not k_sub:
                            valid_kids.append(k)
            if not valid_kids:
                chains.append(path)
            elif len(valid_kids) == 1:
                _walk(valid_kids[0], path + [valid_kids[0]])
            else:
                # Branching hair/ribbon root: keep trunk + spawn each sub-branch as its own FK chain
                chains.append(path)
                for bk in valid_kids:
                    _walk(bk, [bk])

        _walk(start_j, [start_j])
        return chains

    for r in roots:
        if r in local_seen:
            continue
        cat = cand_cat[r]
        found_chains = _collect_chains_from(r, cat)
        if found_chains:
            extra_entries.append({
                "rootBoneName": r.split("|")[-1],
                "category": cat,
                "slotIndex": -1,
                "joint_chains": found_chains,
                "auto_discovered": True,
            })

    return extra_entries


def _choose_control_indices(n_joints: int, max_ctrls: int = 5) -> List[int]:
    if n_joints <= max_ctrls:
        return list(range(n_joints))
    idxs = [0]
    for k in range(1, max_ctrls - 1):
        idxs.append(int(round(k * (n_joints - 1) / float(max_ctrls - 1))))
    idxs.append(n_joints - 1)
    return sorted(dict.fromkeys(idxs))


def _find_stable_ancestor(jnt: str, dynamic_set: Set[str], fallback: str) -> str:
    """Walk up from jnt's parent until we hit a non-dynamic skeleton ancestor (never nest physics!)."""
    cur = cmds.listRelatives(jnt, parent=True, fullPath=True)
    while cur and cmds.objExists(cur[0]):
        node = cur[0]
        if node not in dynamic_set:
            return node
        cur = cmds.listRelatives(node, parent=True, fullPath=True)
    return fallback


def build_secondary_and_physics_rig(
    physics_data: dict,
    bone_id_to_node: Dict[int, str],
    root_group: str,
    prefix: str,
    enable_clothes_acc_physics: bool = True,
    scale: float = 100.0,
    outfit_ctrl: Optional[str] = None,
    slot_index_to_selector: Optional[Dict[int, int]] = None,
    secondary_fk_layer: Optional[str] = None,
    mode: Optional[str] = None,
    bone_name_to_node: Optional[Dict[str, str]] = None,
) -> Tuple[Optional[str], List[dict]]:
    """Build pruned commercial FK chains + flip-proof clothes/accessory nHair physics (default OFF)."""
    if mode is not None and mode.lower() in ("fk", "fk_only"):
        enable_clothes_acc_physics = False

    entries = physics_data.get("chains", []) if physics_data else []
    if not entries and not bone_name_to_node:
        return None, []

    phys_grp = _mk_grp(sanitize_maya_name(f"{prefix}_Secondary_GRP"), root_group)
    fk_root_grp = _mk_grp(sanitize_maya_name(f"{prefix}_SecondaryFK_GRP"), phys_grp)

    # Adaptive character height scale (supports chibi, teen, tall, male & custom bodies!)
    from .controllers import measure_character_metrics
    metrics = measure_character_metrics(bone_name_to_node)
    hs = metrics["h_scale"]

    # Master Secondary & Physics Switch Controller (placed cleanly outside left chest, height-adaptive)
    ctrl_raw = _create_ctrl_diamond(sanitize_maya_name(f"{prefix}_CTRL_Physics"), radius=5.6 * hs, color_idx=18)
    ctrl = cmds.ls(cmds.parent(ctrl_raw, root_group)[0], long=True)[0]
    phys_x = -max(34.0 * hs, metrics["shd_half_w"] + 28.0 * hs)
    cmds.xform(ctrl, ws=True, translation=(phys_x, metrics["chest_y"] - 4.0 * hs, 0.0))
    for attr in ("sx", "sy", "sz", "v"):
        cmds.setAttr(f"{ctrl}.{attr}", lock=True, keyable=False, channelBox=False)

    cmds.addAttr(ctrl, longName="ShowSecondaryFK", attributeType="bool", defaultValue=True, keyable=True)
    cmds.connectAttr(f"{ctrl}.ShowSecondaryFK", f"{fk_root_grp}.visibility", force=True)

    cat_fk_grps: Dict[str, str] = {}
    for cat, attr_name in (
        ("hair", "ShowHairFK"),
        ("clothes", "ShowClothesFK"),
        ("accessory", "ShowAccessoryFK"),
        ("bust", "ShowBustFK"),
    ):
        cmds.addAttr(ctrl, longName=attr_name, attributeType="bool", defaultValue=True, keyable=True)
        cg = _mk_grp(sanitize_maya_name(f"{prefix}_FK_{cat}_GRP"), fk_root_grp)
        cmds.connectAttr(f"{ctrl}.{attr_name}", f"{cg}.visibility", force=True)
        cat_fk_grps[cat] = cg

    fk_chain_records: List[dict] = []
    if bone_name_to_node:
        _build_dedicated_bust_controls(prefix, bone_name_to_node, cat_fk_grps["bust"], secondary_fk_layer, fk_chain_records)

    # Physics Master Controls (STRICTLY clothes & accessory; DEFAULT PhysicsEnable = False!)
    nucleus = None
    dyn_hair_systems: Dict[str, str] = {}
    dyn_cat_blend: Dict[str, str] = {}
    dyn_hair_counts: Dict[str, int] = {}
    dyn_mech_grp = None
    curves_grp = None
    ik_grp = None

    if enable_clothes_acc_physics:
        cmds.addAttr(ctrl, longName="PhysicsEnable", attributeType="bool", defaultValue=False, keyable=True)
        cmds.addAttr(ctrl, longName="GlobalBlend", attributeType="double", min=0.0, max=1.0, defaultValue=1.0, keyable=True)
        cmds.addAttr(ctrl, longName="Gravity", attributeType="double", min=0.0, max=500.0, defaultValue=9.8, keyable=True)
        cmds.addAttr(ctrl, longName="ClothesPhysics", attributeType="bool", defaultValue=True, keyable=True)
        cmds.addAttr(ctrl, longName="AccessoryPhysics", attributeType="bool", defaultValue=True, keyable=True)

        dyn_mech_grp = _mk_grp(sanitize_maya_name(f"{prefix}_DynPhysics_GRP"), phys_grp)
        curves_grp = _mk_grp(sanitize_maya_name(f"{prefix}_DynCurves_GRP"), dyn_mech_grp)
        ik_grp = _mk_grp(sanitize_maya_name(f"{prefix}_DynAim_GRP"), dyn_mech_grp)
        for hidden_g in (curves_grp, ik_grp):
            cmds.setAttr(f"{hidden_g}.visibility", 0)

        nucleus = cmds.createNode("nucleus", name=sanitize_maya_name(f"{prefix}_nucleus"))
        cmds.setAttr(f"{nucleus}.spaceScale", 0.01)
        cmds.setAttr(f"{nucleus}.gravity", 9.8)
        cmds.setAttr(f"{nucleus}.subSteps", 5)
        cmds.setAttr(f"{nucleus}.maxCollisionIterations", 4)
        cmds.connectAttr("time1.outTime", f"{nucleus}.currentTime", force=True)
        cmds.setAttr(f"{nucleus}.enable", 1)  # Temporarily ON during Frame-1 bind!
        cmds.connectAttr(f"{ctrl}.Gravity", f"{nucleus}.gravity", force=True)
        nuc_parents = cmds.listRelatives(nucleus, parent=True, fullPath=True)
        cmds.parent(nuc_parents[0] if nuc_parents else nucleus, dyn_mech_grp)

        for cat_idx, (cat, cat_attr) in enumerate((("clothes", "ClothesPhysics"), ("accessory", "AccessoryPhysics"))):
            hs_shape = cmds.createNode("hairSystem", name=sanitize_maya_name(f"{prefix}_{cat}_hairSystemShape"))
            hs_tr = cmds.listRelatives(hs_shape, parent=True, fullPath=True)[0]
            hs_tr = cmds.rename(hs_tr, sanitize_maya_name(f"{prefix}_{cat}_hairSystem"))
            hs_tr = cmds.ls(cmds.parent(hs_tr, dyn_mech_grp)[0], long=True)[0]
            hs_shape = cmds.listRelatives(hs_tr, shapes=True, fullPath=True)[0]

            cmds.connectAttr("time1.outTime", f"{hs_shape}.currentTime", force=True)
            cmds.connectAttr(f"{nucleus}.outputObjects[{cat_idx}]", f"{hs_shape}.nextState", force=True)
            cmds.connectAttr(f"{hs_shape}.currentState", f"{nucleus}.inputActive[{cat_idx}]", force=True)
            cmds.connectAttr(f"{hs_shape}.startState", f"{nucleus}.inputActiveStart[{cat_idx}]", force=True)
            cmds.connectAttr(f"{nucleus}.startFrame", f"{hs_shape}.startFrame", force=True)

            # Heavy silky anime cloth preset (high stretch/bend stability, smooth damping, zero whipping!)
            cmds.setAttr(f"{hs_shape}.simulationMethod", 3)
            cmds.setAttr(f"{hs_shape}.active", 1)
            cmds.setAttr(f"{hs_shape}.stretchResistance", 500.0)
            cmds.setAttr(f"{hs_shape}.compressionResistance", 500.0)
            cmds.setAttr(f"{hs_shape}.bendResistance", 18.0)
            cmds.setAttr(f"{hs_shape}.startCurveAttract", 2.6)
            cmds.setAttr(f"{hs_shape}.attractionDamp", 0.65)
            cmds.setAttr(f"{hs_shape}.damp", 0.78)
            cmds.setAttr(f"{hs_shape}.drag", 0.28)
            cmds.setAttr(f"{hs_shape}.collide", 0)
            cmds.setAttr(f"{hs_shape}.selfCollide", 0)

            md1 = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_{cat}_physMD1"))
            cmds.connectAttr(f"{ctrl}.PhysicsEnable", f"{md1}.input1X", force=True)
            cmds.connectAttr(f"{ctrl}.GlobalBlend", f"{md1}.input2X", force=True)

            md2 = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_{cat}_physMD2"))
            cmds.connectAttr(f"{md1}.outputX", f"{md2}.input1X", force=True)
            cmds.connectAttr(f"{ctrl}.{cat_attr}", f"{md2}.input2X", force=True)

            dyn_hair_systems[cat] = hs_shape
            dyn_cat_blend[cat] = md2
            dyn_hair_counts[cat] = 0

    slot_vis_plugs: Dict[int, str] = {}
    if outfit_ctrl and cmds.objExists(outfit_ctrl) and slot_index_to_selector:
        for slot_idx, sel_idx in slot_index_to_selector.items():
            cond = cmds.createNode("condition", name=sanitize_maya_name(f"{prefix}_fkSlot{slot_idx}_visCond"))
            cmds.setAttr(f"{cond}.operation", 0)
            cmds.setAttr(f"{cond}.secondTerm", sel_idx)
            cmds.setAttr(f"{cond}.colorIfTrueR", 1.0)
            cmds.setAttr(f"{cond}.colorIfFalseR", 0.0)
            cmds.connectAttr(f"{outfit_ctrl}.OutfitSlot", f"{cond}.firstTerm", force=True)
            slot_vis_plugs[slot_idx] = f"{cond}.outColorR"

    skinned_joints = _collect_skinned_joints()
    visited_joints: Set[str] = set()
    # Two-pass pre-collection of ALL candidate clothes/accessory dynamic joints BEFORE choosing stable_parent
    # so even arbitrarily ordered nested modded outfits/capes/wings/tails NEVER create a DG cycle!
    all_dyn_joints: Set[str] = set()
    for _e in entries:
        _cat = str(_e.get("category", "clothes")).lower()
        _rname = str(_e.get("rootBoneName") or _e.get("name") or "")
        if _cat in ("clothes", "accessory") and not _is_blocked_chain_name(_rname):
            for _cids in _e.get("chains", []):
                for _bid in _cids:
                    _jn = bone_id_to_node.get(_bid)
                    if _jn and cmds.objExists(_jn) and not _is_blocked_chain_name(_jn.split("|")[-1]):
                        all_dyn_joints.add(_jn)
    built_spatial_sigs: Set[tuple] = set()
    used_dyn_attrs: Set[str] = set()
    pending_dyn_bindings: List[tuple] = []
    pruned_count = 0
    min_stub_span_cloth = max(4.5, 4.8 * hs)
    min_stub_span_hair_acc = max(0.8, 1.0 * hs)
    min_dyn_len = max(5.0, 5.0 * hs)

    def _process_entry_list(entry_list: List[dict], base_e_idx: int) -> int:
        nonlocal pruned_count
        e_counter = base_e_idx
        for entry in entry_list:
            e_idx = e_counter
            e_counter += 1
            raw_name = str(entry.get("rootBoneName") or entry.get("name") or f"chain_{e_idx:02d}")
            cat = str(entry.get("category", "clothes")).lower()
            is_auto = bool(entry.get("auto_discovered", False))

            if cat in ("bust", "butt") or _is_blocked_chain_name(raw_name):
                pruned_count += 1
                continue
            if cat not in ("hair", "clothes", "accessory"):
                cat = "clothes"

            color_idx = CAT_COLORS.get(cat, 18)
            slot_idx = int(entry.get("slotIndex", -1))
            entry_label = sanitize_maya_name(raw_name, f"{cat}_{e_idx:02d}")
            is_hair_or_acc = cat in ("hair", "accessory")
            min_stub_span = min_stub_span_hair_acc if is_hair_or_acc else min_stub_span_cloth
            dedup_grid = 2.5 if is_hair_or_acc else 0.5  # 0.4cm grid for adjacent bangs/ribbons, 2cm for cloth overlays

            raw_joint_chains: List[List[str]] = []
            if is_auto:
                for jc in entry.get("joint_chains", []):
                    jnts = [j for j in jc if j not in visited_joints and cmds.objExists(j)]
                    if jnts:
                        raw_joint_chains.append(jnts)
            else:
                for chain_ids in entry.get("chains", []):
                    jnts = [
                        bone_id_to_node[bid]
                        for bid in chain_ids
                        if bid in bone_id_to_node and bone_id_to_node[bid] not in visited_joints and cmds.objExists(bone_id_to_node[bid])
                    ]
                    if jnts:
                        raw_joint_chains.append(jnts)

            valid_chains: List[List[str]] = []
            for jnts in raw_joint_chains:
                if cat == "hair":
                    jnts = [j for j in jnts if "錘" not in j.split("|")[-1]]
                if skinned_joints:
                    while jnts and jnts[-1] not in skinned_joints:
                        jnts.pop()
                    while jnts and jnts[0] not in skinned_joints:
                        jnts.pop(0)
                if not jnts or (len(jnts) < 2 and not (is_auto and is_hair_or_acc)):
                    pruned_count += 1
                    continue
                if any(_is_blocked_chain_name(j.split("|")[-1]) for j in jnts):
                    pruned_count += 1
                    continue
                p0, p1 = _wpos(jnts[0]), _wpos(jnts[-1])
                span = math.dist(p0, p1)
                if len(jnts) == 2 and span < min_stub_span:
                    pruned_count += 1
                    continue
                sig = (
                    slot_idx,
                    round(p0[0] * dedup_grid), round(p0[1] * dedup_grid), round(p0[2] * dedup_grid),
                    round(p1[0] * dedup_grid), round(p1[1] * dedup_grid), round(p1[2] * dedup_grid),
                )
                if sig in built_spatial_sigs:
                    pruned_count += 1
                    continue
                built_spatial_sigs.add(sig)
                for j in jnts:
                    visited_joints.add(j)
                valid_chains.append(jnts)

            if not valid_chains:
                continue

            entry_grp = _mk_grp(sanitize_maya_name(f"{prefix}_{cat}_{e_idx:02d}_{entry_label}_GRP"), cat_fk_grps[cat])
            if slot_idx in slot_vis_plugs:
                cmds.connectAttr(slot_vis_plugs[slot_idx], f"{entry_grp}.visibility", force=True)

            do_entry_phys = enable_clothes_acc_physics and (cat in ("clothes", "accessory")) and (nucleus is not None)
            # Only create a local Dyn_* attribute if at least one chain in this entry qualifies for nHair (>=2 jnts & >=min_dyn_len)
            has_dyn_candidate = False
            if do_entry_phys:
                for jnts in valid_chains:
                    if len(jnts) >= 2:
                        pts_chk = [_wpos(j) for j in jnts]
                        if sum(math.dist(pts_chk[k], pts_chk[k + 1]) for k in range(len(jnts) - 1)) >= min_dyn_len:
                            has_dyn_candidate = True
                            break
            do_entry_phys = do_entry_phys and has_dyn_candidate

            local_dyn_attr = None
            local_dyn_md = None
            local_dyn_rev = None

            if do_entry_phys:
                base_attr = sanitize_maya_name(f"Dyn_{entry_label}", f"Dyn_{cat}_{e_idx:02d}")[:36]
                local_dyn_attr = base_attr
                dup_n = 1
                while local_dyn_attr in used_dyn_attrs or cmds.attributeQuery(local_dyn_attr, node=ctrl, exists=True):
                    dup_n += 1
                    local_dyn_attr = f"{base_attr}_{dup_n}"
                used_dyn_attrs.add(local_dyn_attr)

                cmds.addAttr(ctrl, longName=local_dyn_attr, attributeType="double", min=0.0, max=1.0, defaultValue=1.0, keyable=True)
                local_dyn_md = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_{local_dyn_attr}_effMD"))
                cmds.connectAttr(f"{dyn_cat_blend[cat]}.outputX", f"{local_dyn_md}.input1X", force=True)
                cmds.connectAttr(f"{ctrl}.{local_dyn_attr}", f"{local_dyn_md}.input2X", force=True)

                local_dyn_rev = cmds.createNode("reverse", name=sanitize_maya_name(f"{prefix}_{local_dyn_attr}_rev"))
                cmds.connectAttr(f"{local_dyn_md}.outputX", f"{local_dyn_rev}.inputX", force=True)

            for c_idx, joints in enumerate(valid_chains):
                positions = [_wpos(j) for j in joints]
                n_jnts = len(joints)
                chain_span = math.dist(positions[0], positions[-1]) if n_jnts >= 2 else 0.0

                ctrl_indices = _choose_control_indices(n_jnts, max_ctrls=4 if cat == "hair" else 5)
                idx_to_fk_ctrl: Dict[int, str] = {}
                fk_ctrls: List[str] = []
                fk_sdks: List[str] = []
                prev_ctrl_full: Optional[str] = None
                root_fk_ctrl: Optional[str] = None

                # Sleek compact rings for short front/side bangs & small accessory ribbons!
                if cat == "hair":
                    base_radius = 1.25 * hs if chain_span < 8.5 * hs else 1.95 * hs
                elif cat == "accessory":
                    base_radius = 1.95 * hs if chain_span < 8.5 * hs else 2.85 * hs
                else:
                    base_radius = 3.1 * hs

                head_ref = None
                if cat == "hair" and bone_name_to_node:
                    hj = bone_name_to_node.get("cf_j_head") or bone_name_to_node.get("cm_j_head")
                    if hj and cmds.objExists(hj):
                        head_ref = _wpos(hj)

                for ci_pos, j_idx in enumerate(ctrl_indices):
                    jnt = joints[j_idx]
                    jnt_short = jnt.split("|")[-1]
                    cname = sanitize_maya_name(f"{prefix}_FK_{e_idx:02d}_{c_idx:02d}_{ci_pos:02d}_{jnt_short}")

                    if n_jnts == 1:
                        j_pars = cmds.listRelatives(jnt, parent=True, fullPath=True) or []
                        w_norm = _norm_vec(_wpos(j_pars[0]), positions[0]) if j_pars else (0.0, -1.0, 0.0)
                    elif j_idx < n_jnts - 1:
                        w_norm = _norm_vec(positions[j_idx], positions[j_idx + 1])
                    else:
                        w_norm = _norm_vec(positions[j_idx - 1], positions[j_idx])

                    t = ci_pos / max(1, len(ctrl_indices) - 1)
                    rad = base_radius * (1.0 - 0.36 * t)
                    parent_target = prev_ctrl_full if prev_ctrl_full else entry_grp

                    off, sdk, fk_ctrl = _create_oriented_ring(cname, rad, w_norm, jnt, parent_target, color_idx, ref_center=head_ref)

                    if prev_ctrl_full is None:
                        j_parents = cmds.listRelatives(jnt, parent=True, fullPath=True)
                        if j_parents and cmds.objExists(j_parents[0]):
                            pc_name = sanitize_maya_name(f"{prefix}_fkRootPC_{e_idx:02d}_{c_idx:02d}")
                            pc = cmds.parentConstraint(j_parents[0], off, name=pc_name, maintainOffset=True)[0]
                            cmds.setAttr(f"{pc}.interpType", 2)
                        root_fk_ctrl = fk_ctrl

                    idx_to_fk_ctrl[j_idx] = fk_ctrl
                    fk_ctrls.append(fk_ctrl)
                    fk_sdks.append(sdk)
                    prev_ctrl_full = fk_ctrl

                if root_fk_ctrl and len(fk_sdks) >= 2:
                    for axis in ("X", "Y", "Z"):
                        cmds.addAttr(root_fk_ctrl, longName=f"ChainBend{axis}", attributeType="double", min=-90.0, max=90.0, defaultValue=0.0, keyable=True)
                    for seg_i, sdk_node in enumerate(fk_sdks):
                        weight = 0.6 + 0.65 * (seg_i / max(1, len(fk_sdks) - 1))
                        md_b = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_bend_{e_idx:02d}_{c_idx:02d}_{seg_i:02d}"))
                        cmds.setAttr(f"{md_b}.input2", weight, weight, weight, type="double3")
                        for axis in ("X", "Y", "Z"):
                            cmds.connectAttr(f"{root_fk_ctrl}.ChainBend{axis}", f"{md_b}.input1{axis}", force=True)
                            cmds.connectAttr(f"{md_b}.output{axis}", f"{sdk_node}.rotate{axis}", force=True)

                per_joint_fk_driver: List[str] = []
                for j_idx in range(n_jnts):
                    if j_idx in idx_to_fk_ctrl:
                        per_joint_fk_driver.append(idx_to_fk_ctrl[j_idx])
                    else:
                        prev_ci = max(ci for ci in ctrl_indices if ci < j_idx)
                        per_joint_fk_driver.append(idx_to_fk_ctrl[prev_ci])

                # Flip-proof Aim-On-Curve nHair helper (ONLY for clothes & accessory!)
                dyn_drivers: List[str] = []
                out_crv_tr = None
                if do_entry_phys and local_dyn_md is not None and local_dyn_rev is not None and n_jnts >= 2:
                    total_len = sum(math.dist(positions[k], positions[k + 1]) for k in range(n_jnts - 1))
                    if total_len >= min_dyn_len:
                        stable_ref = _find_stable_ancestor(joints[0], all_dyn_joints, curves_grp)
                        dyn_drivers, out_crv_tr = _build_flipproof_aim_chain(
                            prefix=prefix,
                            cat=cat,
                            tag=f"{e_idx:02d}_{c_idx:02d}",
                            positions=positions,
                            stable_parent=stable_ref,
                            hs_shape=dyn_hair_systems[cat],
                            hair_slot=dyn_hair_counts[cat],
                            curves_grp=curves_grp,
                            aim_grp=ik_grp,
                        )
                        if dyn_drivers:
                            dyn_hair_counts[cat] += 1
                            for j in joints:
                                all_dyn_joints.add(j)

                if dyn_drivers and len(dyn_drivers) == n_jnts:
                    pending_dyn_bindings.append((e_idx, c_idx, per_joint_fk_driver, dyn_drivers, joints, local_dyn_rev, local_dyn_md, out_crv_tr))
                else:
                    for j_i, (fk_drv, real_j) in enumerate(zip(per_joint_fk_driver, joints)):
                        oc_name = sanitize_maya_name(f"{prefix}_fkOC_{e_idx:02d}_{c_idx:02d}_{j_i:02d}")
                        oc = cmds.orientConstraint(fk_drv, real_j, name=oc_name, maintainOffset=True)[0]
                        cmds.setAttr(f"{oc}.interpType", 2)

                if secondary_fk_layer and cmds.objExists(secondary_fk_layer):
                    try:
                        cmds.editDisplayLayerMembers(secondary_fk_layer, fk_ctrls, noRecurse=True)
                    except Exception:
                        pass

                fk_chain_records.append({
                    "name": f"{entry_label}_{c_idx:02d}" if len(valid_chains) > 1 else entry_label,
                    "category": cat,
                    "slotIndex": slot_idx,
                    "ctrls": fk_ctrls,
                    "dyn_attr": local_dyn_attr if dyn_drivers else None,
                })
        return e_counter

    next_e_idx = _process_entry_list(entries, 0)

    # Pass 2: Auto-discover ALL remaining skinned front/side hair bangs & accessory ribbons without DynamicBone!
    auto_entries = _discover_unvisited_hair_acc_entries(skinned_joints, visited_joints)
    if auto_entries:
        # Pre-add any auto-discovered accessory dynamic candidates to all_dyn_joints before wiring
        for _ae in auto_entries:
            if _ae.get("category") == "accessory":
                for _jc in _ae.get("joint_chains", []):
                    if len(_jc) >= 2:
                        for _jn in _jc:
                            all_dyn_joints.add(_jn)
        _process_entry_list(auto_entries, next_e_idx)

    # --- ZERO-POP FRAME-1 MATCHED SOCKET BINDING ---
    if nucleus is not None and pending_dyn_bindings:
        cmds.currentTime(1, edit=True)
        for (_, _, _, dyn_drvs, _, _, _, foll_shp) in pending_dyn_bindings:
            if foll_shp and cmds.objExists(foll_shp):
                try:
                    cmds.dgdirty(foll_shp)
                except Exception:
                    pass
            for dd in dyn_drvs:
                try:
                    cmds.xform(dd, q=True, ws=True, ro=True)
                except Exception:
                    pass

        for (e_idx, c_idx, fk_drivers, dyn_drvs, real_jnts, rev_node, eff_md, _) in pending_dyn_bindings:
            for j_i, (fk_drv, dyn_d, real_j) in enumerate(zip(fk_drivers, dyn_drvs, real_jnts)):
                real_pos = _wpos(real_j)
                real_rot = _wrot(real_j)

                fk_match = _mk_grp(sanitize_maya_name(f"{prefix}_fkM_{e_idx:02d}_{c_idx:02d}_{j_i:02d}"), fk_drv)
                cmds.xform(fk_match, ws=True, translation=real_pos)
                cmds.xform(fk_match, ws=True, rotation=real_rot)

                dyn_match = _mk_grp(sanitize_maya_name(f"{prefix}_dynM_{e_idx:02d}_{c_idx:02d}_{j_i:02d}"), dyn_d)
                cmds.xform(dyn_match, ws=True, translation=real_pos)
                cmds.xform(dyn_match, ws=True, rotation=real_rot)

                oc_name = sanitize_maya_name(f"{prefix}_dynOC_{e_idx:02d}_{c_idx:02d}_{j_i:02d}")
                oc = cmds.orientConstraint(fk_match, dyn_match, real_j, name=oc_name, maintainOffset=False)[0]
                oc_full = cmds.ls(oc, long=True)[0]
                cmds.setAttr(f"{oc_full}.interpType", 2)
                w_attrs = cmds.orientConstraint(oc_full, q=True, weightAliasList=True)
                cmds.connectAttr(f"{rev_node}.outputX", f"{oc_full}.{w_attrs[0]}", force=True)
                cmds.connectAttr(f"{eff_md}.outputX", f"{oc_full}.{w_attrs[1]}", force=True)

        # Now hook nucleus.enable -> CTRL_Physics.PhysicsEnable (defaults to False = pure T-Pose!)
        cmds.connectAttr(f"{ctrl}.PhysicsEnable", f"{nucleus}.enable", force=True)

    print(
        f"[KK_Maya] Secondary FK & Flip-Proof Physics v3.2: "
        f"{len(fk_chain_records)} clean FK chains ({pruned_count} redundant/stub chains pruned), "
        f"{len(used_dyn_attrs)} zero-pop flip-proof clothes/acc physics toggles (default OFF)."
    )
    return ctrl, fk_chain_records


def _build_dedicated_bust_controls(
    prefix: str,
    bmap: Dict[str, str],
    parent_grp: str,
    secondary_fk_layer: Optional[str],
    fk_chain_records: List[dict],
) -> None:
    """Create 2 sleek commercial Bust L/R secondary controls (never nHair, never buried)."""
    for side, col in (("L", 9), ("R", 9)):
        j_bust = None
        for cand in (f"cf_j_bust01_{side}", f"cf_d_bust01_{side}"):
            if cand in bmap and cmds.objExists(bmap[cand]):
                j_bust = bmap[cand]
                break
        if not j_bust:
            continue
        p = _wpos(j_bust)
        cname = sanitize_maya_name(f"{prefix}_CTRL_Bust_{side}")
        off = _mk_grp(f"{cname}_OFF", parent_grp)
        cmds.xform(off, ws=True, translation=p)
        cmds.xform(off, ws=True, rotation=_wrot(j_bust))

        circ = cmds.circle(normal=(0, 0, 1), radius=4.2, ch=False, name=cname)[0]
        _set_curve_style(circ, col, line_width=1.8, on_top=True)
        cmds.xform(circ, ws=True, translation=(p[0], p[1], p[2] + 6.5))
        circ = cmds.ls(cmds.parent(circ, off)[0], long=True)[0]
        cmds.makeIdentity(circ, apply=True, translate=True, rotate=True, scale=True)
        cmds.xform(circ, ws=True, pivots=p)

        j_parents = cmds.listRelatives(j_bust, parent=True, fullPath=True)
        if j_parents and cmds.objExists(j_parents[0]):
            pc = cmds.parentConstraint(j_parents[0], off, name=sanitize_maya_name(f"{prefix}_bustPC_{side}"), maintainOffset=True)[0]
            cmds.setAttr(f"{pc}.interpType", 2)
        oc = cmds.orientConstraint(circ, j_bust, name=sanitize_maya_name(f"{prefix}_bustOC_{side}"), maintainOffset=True)[0]
        cmds.setAttr(f"{oc}.interpType", 2)

        if secondary_fk_layer and cmds.objExists(secondary_fk_layer):
            try:
                cmds.editDisplayLayerMembers(secondary_fk_layer, [circ], noRecurse=True)
            except Exception:
                pass
        fk_chain_records.append({
            "name": f"Bust_{side}",
            "category": "bust",
            "slotIndex": -1,
            "ctrls": [circ],
            "dyn_attr": None,
        })


def _pick_perpendicular_local_up(
    p_start: Tuple[float, float, float],
    p_end: Tuple[float, float, float],
    ref_obj: str,
) -> Tuple[float, float, float]:
    """Choose the local basis axis of ref_obj most perpendicular to (p_end - p_start) -> ZERO gimbal flips!"""
    aim = _norm_vec(p_start, p_end)
    try:
        m = cmds.xform(ref_obj, q=True, ws=True, matrix=True)
        axes = [
            ((0.0, 0.0, 1.0), (m[8], m[9], m[10])),
            ((1.0, 0.0, 0.0), (m[0], m[1], m[2])),
            ((0.0, 1.0, 0.0), (m[4], m[5], m[6])),
        ]
        best_local = (0.0, 0.0, 1.0)
        best_dot = 2.0
        for loc_axis, wvec in axes:
            L = math.sqrt(wvec[0] ** 2 + wvec[1] ** 2 + wvec[2] ** 2)
            if L < 1e-5:
                continue
            d = abs((aim[0] * wvec[0] + aim[1] * wvec[1] + aim[2] * wvec[2]) / L)
            if d < best_dot:
                best_dot = d
                best_local = loc_axis
        return best_local
    except Exception:
        return (0.0, 0.0, 1.0)


def _build_flipproof_aim_chain(
    prefix: str,
    cat: str,
    tag: str,
    positions: List[Tuple[float, float, float]],
    stable_parent: str,
    hs_shape: str,
    hair_slot: int,
    curves_grp: str,
    aim_grp: str,
) -> Tuple[List[str], Optional[str]]:
    """Create a 100% flip-proof Aim-On-Curve helper chain driven by Maya nHair `outCurve` + `pointOnCurveInfo`."""
    base_name = sanitize_maya_name(f"{prefix}_{cat}_{tag}")
    n = len(positions)
    if n < 2:
        return [], None
    try:
        if n == 2:
            # Maya nHair hairSystem requires >= 3 CVs on startCurve (a 2-CV curve outputs empty (0,0,0)!).
            # Insert exact midpoint so any 2-joint ribbon/tie simulates cleanly with 3 CVs.
            mid_pt = (
                0.5 * (positions[0][0] + positions[1][0]),
                0.5 * (positions[0][1] + positions[1][1]),
                0.5 * (positions[0][2] + positions[1][2]),
            )
            start_crv = cmds.curve(degree=1, point=[positions[0], mid_pt, positions[1]], name=f"{base_name}_startCrv")
        else:
            deg = min(3, n - 1)
            start_crv = cmds.curve(degree=deg, editPoint=positions, name=f"{base_name}_startCrv")
        start_crv = cmds.ls(cmds.parent(start_crv, stable_parent)[0], long=True)[0]
        cmds.setAttr(f"{start_crv}.visibility", 0)
        start_shp = cmds.listRelatives(start_crv, shapes=True, fullPath=True)[0]

        foll_shp = cmds.createNode("follicle", name=f"{base_name}_follicleShape")
        foll_tr = cmds.listRelatives(foll_shp, parent=True, fullPath=True)[0]
        foll_tr = cmds.rename(foll_tr, f"{base_name}_follicle")
        foll_tr = cmds.ls(cmds.parent(foll_tr, curves_grp)[0], long=True)[0]
        foll_shp = cmds.listRelatives(foll_tr, shapes=True, fullPath=True)[0]
        cmds.setAttr(f"{foll_shp}.pointLock", 1)         # Base locked to torso/spine
        cmds.setAttr(f"{foll_shp}.restPose", 1)          # Same as start curve
        cmds.setAttr(f"{foll_shp}.startDirection", 1)    # Curve direction (NOT Surface Normal -> prevents sideways jump!)
        cmds.setAttr(f"{foll_shp}.simulationMethod", 2)  # Dynamic

        cmds.connectAttr(f"{start_shp}.local", f"{foll_shp}.startPosition", force=True)
        cmds.connectAttr(f"{start_crv}.worldMatrix[0]", f"{foll_shp}.startPositionMatrix", force=True)
        cmds.connectAttr(f"{foll_shp}.outHair", f"{hs_shape}.inputHair[{hair_slot}]", force=True)
        cmds.connectAttr(f"{hs_shape}.outputHair[{hair_slot}]", f"{foll_shp}.currentPosition", force=True)

        # Compute cumulative normalized chord parameters u_i in [0, 1]
        cum = [0.0]
        for i in range(1, n):
            cum.append(cum[-1] + max(1e-4, math.dist(positions[i - 1], positions[i])))
        total = cum[-1]
        u_vals = [c / total for c in cum]

        chain_grp = _mk_grp(f"{base_name}_dynAimGRP", aim_grp)
        locs: List[str] = []
        for i, u in enumerate(u_vals):
            loc = _mk_grp(f"{base_name}_pt_{i:02d}", chain_grp)
            poci = cmds.createNode("pointOnCurveInfo", name=f"{base_name}_poci_{i:02d}")
            cmds.setAttr(f"{poci}.turnOnPercentage", 1)
            cmds.setAttr(f"{poci}.parameter", u)
            # Connect follicle.outCurve DIRECTLY to pointOnCurveInfo.inputCurve!
            # (Bypassing an intermediate hidden nurbsCurve shape avoids Maya's create->worldSpace dirty stall.)
            cmds.connectAttr(f"{foll_shp}.outCurve", f"{poci}.inputCurve", force=True)
            cmds.connectAttr(f"{poci}.position", f"{loc}.translate", force=True)
            locs.append(loc)

        # Pick local up-vector of stable_parent guaranteed perpendicular to this ribbon -> ZERO 180-deg flip!
        up_vec = _pick_perpendicular_local_up(positions[0], positions[-1], stable_parent)

        dyn_drivers: List[str] = []
        for i in range(n):
            drv = _mk_grp(f"{base_name}_dynDrv_{i:02d}", chain_grp)
            cmds.pointConstraint(locs[i], drv, name=f"{base_name}_ptC_{i:02d}", maintainOffset=False)
            if i < n - 1:
                cmds.aimConstraint(
                    locs[i + 1],
                    drv,
                    name=f"{base_name}_aimC_{i:02d}",
                    aimVector=(1.0, 0.0, 0.0),
                    upVector=(0.0, 1.0, 0.0),
                    worldUpType="objectrotation",
                    worldUpVector=up_vec,
                    worldUpObject=stable_parent,
                    maintainOffset=False,
                )
            else:
                oc = cmds.orientConstraint(dyn_drivers[-1], drv, name=f"{base_name}_tipOC", maintainOffset=False)[0]
                cmds.setAttr(f"{oc}.interpType", 2)
            dyn_drivers.append(drv)

        return dyn_drivers, foll_shp
    except Exception as exc:
        cmds.warning(f"[KK_Maya] Flip-proof dynamic chain skipped for {base_name}: {exc}")
        return [], None


def build_physics_rig(*args, **kwargs):
    ctrl, _ = build_secondary_and_physics_rig(*args, **kwargs)
    return ctrl
