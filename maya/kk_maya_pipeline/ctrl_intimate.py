"""Lower-body intimate, nipple anti-clip, micro-tweaker, and proximity trigger controller."""
from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

import maya.cmds as cmds

from .materials import sanitize_maya_name
from .rig_sizing import (
    _add_template_label,
    _set_color,
    _world_delta_to_parent_local,
    measure_character_metrics,
    tag_char_display_name,
)


def _solve_pivot_rot_delta(
    pivot: str,
    child: str,
    target_world_delta: Tuple[float, float, float],
    max_deg: float = 8.0,
) -> Optional[Tuple[float, float, float]]:
    """Solve a small damped-least-squares local Euler delta on `pivot` to move `child` along a natural arc."""
    if not pivot or not child or not cmds.objExists(pivot) or not cmds.objExists(child):
        return None
    if any(cmds.getAttr(f"{pivot}.{a}", lock=True) for a in ("rx", "ry", "rz")):
        return None
    if any(cmds.listConnections(f"{pivot}.{a}", s=True, d=False) for a in ("rotate", "rx", "ry", "rz")):
        return None

    p0 = cmds.xform(pivot, q=True, ws=True, translation=True)
    c0 = cmds.xform(child, q=True, ws=True, translation=True)
    arm_sq = (c0[0] - p0[0]) ** 2 + (c0[1] - p0[1]) ** 2 + (c0[2] - p0[2]) ** 2
    if arm_sq < 4.0:
        return None

    rest_r = list(cmds.getAttr(f"{pivot}.rotate")[0])
    step = 2.0
    cols: List[List[float]] = []
    try:
        for idx, ax in enumerate(("X", "Y", "Z")):
            cmds.setAttr(f"{pivot}.rotate{ax}", rest_r[idx] + step)
            c1 = cmds.xform(child, q=True, ws=True, translation=True)
            cols.append([(c1[0] - c0[0]) / step, (c1[1] - c0[1]) / step, (c1[2] - c0[2]) / step])
            cmds.setAttr(f"{pivot}.rotate{ax}", rest_r[idx])
    finally:
        for idx, ax in enumerate(("X", "Y", "Z")):
            cmds.setAttr(f"{pivot}.rotate{ax}", rest_r[idx])

    # 3x3 normal equations: (J^T J + lam * I) * dr = J^T * t
    lam = 0.04
    a_mat = [[0.0] * 3 for _ in range(3)]
    b_vec = [0.0] * 3
    for i in range(3):
        b_vec[i] = sum(cols[i][k] * target_world_delta[k] for k in range(3))
        for j in range(3):
            a_mat[i][j] = sum(cols[i][k] * cols[j][k] for k in range(3)) + (lam if i == j else 0.0)

    # Gaussian elimination with partial pivoting
    aug = [a_mat[i][:] + [b_vec[i]] for i in range(3)]
    for col in range(3):
        piv = max(range(col, 3), key=lambda r: abs(aug[r][col]))
        if abs(aug[piv][col]) < 1e-8:
            return None
        aug[col], aug[piv] = aug[piv], aug[col]
        div = aug[col][col]
        for c in range(col, 4):
            aug[col][c] /= div
        for r in range(3):
            if r != col:
                fac = aug[r][col]
                for c in range(col, 4):
                    aug[r][c] -= fac * aug[col][c]

    dr = tuple(max(-max_deg, min(max_deg, float(aug[i][3]))) for i in range(3))
    pred = [sum(cols[j][k] * dr[j] for j in range(3)) for k in range(3)]
    err_sq = sum((pred[k] - target_world_delta[k]) ** 2 for k in range(3))
    tgt_sq = sum(t * t for t in target_world_delta)
    if tgt_sq > 1e-6 and err_sq > 0.45 * tgt_sq:
        return None
    return dr


def _has_active_vagina_blendshape(part_id_to_bs: Optional[Dict[str, Tuple[str, Dict[str, str]]]]) -> bool:
    """Return True if any mapped `vagina.open` BlendShape target contains meaningful non-zero deltas."""
    if not part_id_to_bs:
        return False
    for _, (bs_node, name_map) in part_id_to_bs.items():
        if not bs_node or not cmds.objExists(bs_node):
            continue
        aliases = cmds.aliasAttr(bs_node, q=True) or []
        alias_to_idx: Dict[str, int] = {}
        for k in range(0, len(aliases), 2):
            nm, tgt = aliases[k], aliases[k + 1]
            if "[" in tgt and "]" in tgt:
                try:
                    alias_to_idx[nm] = int(tgt.split("[")[-1].split("]")[0])
                except Exception:
                    pass
        for raw_n, alias in name_map.items():
            rl = raw_n.lower()
            if not any(k in rl for k in ("vagina_open", "vagina.open", "vaginaopen", "canal_open", "kokan_open")):
                continue
            w_idx = alias_to_idx.get(alias)
            if w_idx is None:
                continue
            try:
                pts_t = cmds.getAttr(f"{bs_node}.inputTarget[0].inputTargetGroup[{w_idx}].inputTargetItem[6000].inputPointsTarget") or []
                nz = sum(1 for pt in pts_t if (pt[0] * pt[0] + pt[1] * pt[1] + pt[2] * pt[2]) > 1e-5)
                if nz >= 10:
                    return True
            except Exception:
                continue
    return False


def _world_axis_rot_to_local_euler(node: str, world_rot_vec: Tuple[float, float, float]) -> Tuple[float, float, float]:
    """Convert a small world-space angular displacement (deg) into `node`'s own local Euler delta."""
    try:
        import maya.api.OpenMaya as om2
        m_node = om2.MMatrix(cmds.xform(node, q=True, ws=True, matrix=True))
        v_loc = om2.MVector(world_rot_vec[0], world_rot_vec[1], world_rot_vec[2]) * m_node.inverse()
        return (float(v_loc.x), float(v_loc.y), float(v_loc.z))
    except Exception:
        d_loc = _world_delta_to_parent_local(world_rot_vec, node)
        return (float(d_loc[0]), float(d_loc[1]), float(d_loc[2]))


def _scene_fps() -> float:
    """Return active Maya scene frame rate (FPS), safely falling back to 24.0."""
    try:
        import maya.mel as mel
        fps = float(mel.eval("currentTimeUnitToFPS"))
        if fps > 0.0:
            return fps
    except Exception:
        pass
    return 24.0


def _smooth01(t: float) -> float:
    x = max(0.0, min(1.0, float(t)))
    return x * x * (3.0 - 2.0 * x)


def _find_body_mesh_and_bs(
    root_group: str,
    part_id_to_bs: Optional[Dict[str, Tuple[str, Dict[str, str]]]],
) -> Tuple[Optional[str], Optional[str]]:
    """Locate bare `o_body` mesh transform and its pre-skin blendShape (if any)."""
    cands: List[Tuple[int, str, str]] = []
    if root_group and cmds.objExists(root_group):
        for tr in cmds.listRelatives(root_group, allDescendents=True, type="transform", fullPath=True) or []:
            short = tr.split("|")[-1].lower()
            if "o_body" not in short or "dankon" in short or "dan_f" in short:
                continue
            shps = [
                s for s in (cmds.listRelatives(tr, shapes=True, type="mesh", fullPath=True) or [])
                if not cmds.getAttr(f"{s}.intermediateObject")
            ]
            if shps:
                cands.append((cmds.polyEvaluate(shps[0], vertex=True) or 0, tr, shps[0]))
    if not cands:
        return (None, None)
    cands.sort(key=lambda it: -it[0])
    _, body_tr, body_shp = cands[0]

    # Prefer pre-skin blendShape upstream of skinCluster (never post-skin ShotSculpt_BS)
    skins = [n for n in (cmds.listHistory(body_shp, pruneDagObjects=True) or []) if cmds.nodeType(n) == "skinCluster"]
    hist = cmds.listHistory(skins[0], pruneDagObjects=True) if skins else (cmds.listHistory(body_shp, pruneDagObjects=True) or [])
    bs_nodes = [n for n in (hist or []) if cmds.nodeType(n) == "blendShape" and "shotsculpt" not in n.lower()]
    if bs_nodes:
        return (body_tr, bs_nodes[0])
    if part_id_to_bs:
        for _, (bs_node, _) in part_id_to_bs.items():
            if bs_node and cmds.objExists(bs_node) and "shotsculpt" not in bs_node.lower():
                geos = cmds.blendShape(bs_node, q=True, geometry=True) or []
                for g in geos:
                    g_full = (cmds.ls(g, long=True) or [g])[0]
                    if g_full == body_shp or g_full == body_tr:
                        return (body_tr, bs_node)
    return (body_tr, None)


def _get_clean_shape_orig_points(body_tr: str):
    """Read undeformed object-space vertices from the upstream intermediate ShapeOrig."""
    import maya.api.OpenMaya as om2
    shps = cmds.listRelatives(body_tr, shapes=True, type="mesh", fullPath=True) or []
    inter = [s for s in shps if cmds.getAttr(f"{s}.intermediateObject")]
    active = [s for s in shps if not cmds.getAttr(f"{s}.intermediateObject")]
    if not active:
        return None
    sel_a = om2.MSelectionList()
    sel_a.add(active[0])
    fn_act = om2.MFnMesh(sel_a.getDagPath(0))
    expected = fn_act.numVertices
    if inter:
        def _rank(shp: str) -> Tuple[int, int, str]:
            has_out = bool(
                cmds.listConnections(f"{shp}.outMesh", s=False, d=True)
                or cmds.listConnections(f"{shp}.worldMesh", s=False, d=True)
            )
            return (0 if has_out else 1, 0 if "orig" in shp.split("|")[-1].lower() else 1, shp)

        for shp in sorted(inter, key=_rank):
            try:
                sel_o = om2.MSelectionList()
                sel_o.add(shp)
                pts = om2.MFnMesh(sel_o.getDagPath(0)).getPoints(om2.MSpace.kObject)
                if len(pts) == expected:
                    return pts
            except Exception:
                continue
    return fn_act.getPoints(om2.MSpace.kObject)


def _inject_sparse_bs_target(
    bs_node: str,
    target_name: str,
    deltas_obj: List[Tuple[int, float, float, float]],
) -> Optional[str]:
    """Create or overwrite a sparse pre-skin blendShape target without duplicating meshes."""
    if not deltas_obj:
        return None
    aliases = cmds.aliasAttr(bs_node, q=True) or []
    w_idx: Optional[int] = None
    for k in range(0, len(aliases), 2):
        if aliases[k] == target_name and "[" in aliases[k + 1] and "]" in aliases[k + 1]:
            try:
                w_idx = int(aliases[k + 1].split("[")[-1].split("]")[0])
            except Exception:
                pass
    if w_idx is None:
        existing = cmds.getAttr(f"{bs_node}.weight", multiIndices=True) or []
        w_idx = (max(existing) + 1) if existing else 0
        cmds.setAttr(f"{bs_node}.weight[{w_idx}]", 0.0)
        cmds.aliasAttr(target_name, f"{bs_node}.w[{w_idx}]")
    else:
        for src in cmds.listConnections(f"{bs_node}.{target_name}", s=True, d=False, plugs=True) or []:
            try:
                cmds.disconnectAttr(src, f"{bs_node}.{target_name}")
            except Exception:
                pass
        cmds.setAttr(f"{bs_node}.{target_name}", 0.0)

    item = f"{bs_node}.inputTarget[0].inputTargetGroup[{w_idx}].inputTargetItem[6000]"
    pts_payload = [(dx, dy, dz, 1.0) for _, dx, dy, dz in deltas_obj]
    comp_payload = [f"vtx[{vid}]" for vid, _, _, _ in deltas_obj]
    cmds.setAttr(f"{item}.inputPointsTarget", len(pts_payload), *pts_payload, type="pointArray")
    cmds.setAttr(f"{item}.inputComponentsTarget", len(comp_payload), *comp_payload, type="componentList")
    return f"{bs_node}.{target_name}"


def _build_anus_preshin_blendshapes(
    root_group: str,
    part_id_to_bs: Optional[Dict[str, Tuple[str, Dict[str, str]]]],
    prefix: str,
    ctrl: str,
    anus_norm_plug: str,
    j_ana_pos: str,
    vag_b: Optional[str],
    hs: float,
) -> bool:
    """Build clean ShapeOrig pre-skin dual-mode anus BlendShapes (`Sphincter` & `Normal`)."""
    try:
        import maya.api.OpenMaya as om2
        body_tr, bs_node = _find_body_mesh_and_bs(root_group, part_id_to_bs)
        if not body_tr:
            return False
        pts_obj = _get_clean_shape_orig_points(body_tr)
        if pts_obj is None or len(pts_obj) == 0:
            return False
        m_ws = om2.MMatrix(cmds.xform(body_tr, q=True, ws=True, matrix=True))
        m_inv = m_ws.inverse()
        ap = cmds.xform(j_ana_pos, q=True, ws=True, translation=True)
        ax, ay, az = float(ap[0]), float(ap[1]), float(ap[2])

        r_lat = 0.95 * hs
        r_back = 0.95 * hs
        max_fwd = 0.85 * hs
        if vag_b and cmds.objExists(vag_b):
            vz_b = float(cmds.xform(vag_b, q=True, ws=True, translation=True)[2])
            max_fwd = max(0.38 * hs, min(0.85 * hs, 0.58 * max(0.0, vz_b - az)))

        deltas_norm: List[Tuple[int, float, float, float]] = []
        deltas_sph: List[Tuple[int, float, float, float]] = []
        for vid, p_o in enumerate(pts_obj):
            p_w = p_o * m_ws
            dx, dy, dz = p_w.x - ax, p_w.y - ay, p_w.z - az
            if abs(dy) >= 1.10 * hs:
                continue
            r_z = max_fwd if dz > 0.0 else r_back
            u = math.sqrt((dx / max(1e-5, r_lat)) ** 2 + (dz / max(1e-5, r_z)) ** 2)
            if u >= 1.0:
                continue
            y_off = abs(dy - 0.15 * hs)
            y_fall = 1.0 if y_off <= 0.55 * hs else (1.0 - _smooth01((y_off - 0.55 * hs) / (0.55 * hs)))
            if y_fall <= 1e-4:
                continue
            r_xz = math.sqrt(dx * dx + dz * dz)
            if r_xz > 1e-4:
                ux, uz = dx / r_xz, dz / r_xz
                pole_damp = min(1.0, r_xz / max(1e-4, 0.18 * hs))
            else:
                ux, uz, pole_damp = 0.0, 0.0, 0.0
            rad_env = (1.0 if u <= 0.12 else (1.0 - _smooth01((u - 0.12) / 0.88))) * y_fall * pole_damp
            rad_n = 0.42 * hs * rad_env
            dnx = ux * rad_n
            dnz = uz * rad_n
            dny = 0.10 * hs * (1.0 - _smooth01(u / 0.65)) * y_fall
            if dnx * dnx + dny * dny + dnz * dnz > 1e-10:
                v_obj = om2.MVector(dnx, dny, dnz) * m_inv
                deltas_norm.append((vid, float(v_obj.x), float(v_obj.y), float(v_obj.z)))

            # BG3-style rotational iris sphincter + gentle 6-lobe radial relief
            theta = math.atan2(dz, dx)
            lobe = 1.0 + 0.15 * math.cos(6.0 * theta)
            rad_s = 0.42 * hs * rad_env * lobe
            tw = math.radians(32.0) * math.sin(math.pi * u) * (1.0 - 0.35 * u) * y_fall
            px = dx + ux * rad_s
            pz = dz + uz * rad_s
            cs, sn = math.cos(tw), math.sin(tw)
            dsx = (px * cs - pz * sn) - dx
            dsz = (px * sn + pz * cs) - dz
            dsy = 0.13 * hs * (1.0 - _smooth01(u / 0.65)) * y_fall
            if dsx * dsx + dsy * dsy + dsz * dsz > 1e-10:
                v_obj_s = om2.MVector(dsx, dsy, dsz) * m_inv
                deltas_sph.append((vid, float(v_obj_s.x), float(v_obj_s.y), float(v_obj_s.z)))

        if len(deltas_norm) < 8 or len(deltas_sph) < 8:
            return False
        if not bs_node:
            bs_node = cmds.blendShape(body_tr, frontOfChain=True, name=sanitize_maya_name(f"{prefix}_AnusOpen_BS"))[0]
        p_norm = _inject_sparse_bs_target(bs_node, "AnusOpen_Normal", deltas_norm)
        p_sph = _inject_sparse_bs_target(bs_node, "AnusOpen_Sphincter", deltas_sph)
        if not p_norm or not p_sph:
            return False

        for mode_val, tag, tgt_plug in ((0.0, "Sph", p_sph), (1.0, "Norm", p_norm)):
            cnd = cmds.createNode("condition", name=sanitize_maya_name(f"{prefix}_anusMode{tag}Cond"))
            cmds.setAttr(f"{cnd}.operation", 0)
            cmds.setAttr(f"{cnd}.secondTerm", mode_val)
            cmds.setAttr(f"{cnd}.colorIfTrueR", 1.0)
            cmds.setAttr(f"{cnd}.colorIfFalseR", 0.0)
            cmds.connectAttr(f"{ctrl}.AnusOpenMode", f"{cnd}.firstTerm", force=True)
            md = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_anusMode{tag}MD"))
            cmds.connectAttr(f"{cnd}.outColorR", f"{md}.input1X", force=True)
            cmds.connectAttr(anus_norm_plug, f"{md}.input2X", force=True)
            cmds.connectAttr(f"{md}.outputX", tgt_plug, force=True)
        return True
    except Exception as exc:
        print(f"[KK_Maya] Anus pre-skin BlendShape skipped (fallback to bone): {exc}")
        return False


def build_intimate_and_nipple_driver(
    bone_name_to_node: Dict[str, str],
    root_group: str,
    prefix: str,
    outfit_ctrl: Optional[str] = None,
    part_id_to_bs: Optional[Dict[str, Tuple[str, Dict[str, str]]]] = None,
    char_name: str = "",
) -> Optional[str]:
    """Build commercial Lower-Body Intimate Open/Close & Nipple Anti-Clip / Push Driver (`*_CTRL_Intimate`)."""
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
    vag_inner_f = _find_j("cf_J_Vagina_Inner_F")
    vag_inner_b = _find_j("cf_J_Vagina_Inner_B")
    vag_inner_fl = _find_j("cf_J_Vagina_Inner_F_L")
    vag_inner_fr = _find_j("cf_J_Vagina_Inner_F_R")
    vag_inner_bl = _find_j("cf_J_Vagina_Inner_B_L")
    vag_inner_br = _find_j("cf_J_Vagina_Inner_B_R")
    vag_root = _find_j("cf_J_Vagina_root")
    j_kokan = _find_j("cf_j_kokan", "cf_s_kokan", "cf_d_kokan")
    j_ana_core = _find_j("cf_j_ana")
    j_ana_skin = _find_j("cf_s_ana", "cf_j_ana")
    j_hips = _find_j("cf_j_hips", "cm_j_hips")
    j_nip_l = _find_j("cf_d_bnip01_L", "cf_j_bnip02root_L", "cf_s_bnip02_L", "cf_j_bnip02_L")
    j_nip_r = _find_j("cf_d_bnip01_R", "cf_j_bnip02root_R", "cf_s_bnip02_R", "cf_j_bnip02_R")
    j_nip_tip_l = _find_j("cf_j_bnip02root_L", "cf_j_bnip02_L")
    j_nip_tip_r = _find_j("cf_j_bnip02root_R", "cf_j_bnip02_R")
    j_nip_sc_l = [j for j in (_find_j("cf_s_bnip02_L"), _find_j("cf_s_bnip025_L")) if j]
    j_nip_sc_r = [j for j in (_find_j("cf_s_bnip02_R"), _find_j("cf_s_bnip025_R")) if j]

    has_vag_lr = any(vag_l) or any(vag_r)
    has_inner = any((vag_inner_f, vag_inner_b, vag_inner_fl, vag_inner_fr, vag_inner_bl, vag_inner_br))
    has_active_bs = _has_active_vagina_blendshape(part_id_to_bs)
    has_vag = has_vag_lr or has_inner or bool(vag_f) or bool(vag_b) or bool(j_kokan)
    has_nip = bool(j_nip_l or j_nip_r)
    if not (has_vag or j_ana_skin or has_nip):
        return None

    metrics = measure_character_metrics(bone_name_to_node)
    hs = metrics["h_scale"]

    off_name = sanitize_maya_name(f"{prefix}_CTRL_Intimate_OFF")
    off = cmds.group(empty=True, name=off_name, parent=root_group)
    off = f"{root_group}|{off.split('|')[-1]}"
    pelvis_y = metrics["hips_y"] - 17.0 * hs
    cmds.xform(off, ws=True, translation=(0.0, pelvis_y, 17.5 * hs))
    if j_hips:
        pc = cmds.parentConstraint(j_hips, off, name=sanitize_maya_name(f"{prefix}_intimatePC"), maintainOffset=True)[0]
        cmds.setAttr(f"{pc}.interpType", 2)

    r_ic = 3.5 * hs
    pts = [(0, r_ic, 0), (r_ic * 0.85, 0, 0), (0, -r_ic, 0), (-r_ic * 0.85, 0, 0), (0, r_ic, 0)]
    ctrl_name = sanitize_maya_name(f"{prefix}_CTRL_Intimate")
    ctrl = cmds.curve(degree=1, point=pts, name=ctrl_name)
    _set_color(ctrl, 20, line_width=2.0, on_top=True)
    ctrl = cmds.ls(cmds.parent(ctrl, off)[0], long=True)[0]
    cmds.setAttr(f"{ctrl}.translate", 0.0, 0.0, 0.0)
    cmds.setAttr(f"{ctrl}.rotate", 0.0, 0.0, 0.0)
    for attr in ("tx", "ty", "tz", "rx", "ry", "rz", "sx", "sy", "sz", "v"):
        cmds.setAttr(f"{ctrl}.{attr}", lock=True, keyable=False, channelBox=False)
    _add_template_label("INTIMATE", (0.0, -r_ic - 1.2 * hs, 0.0), 0.35 * hs, ctrl, f"{prefix}_intimateLbl")
    if char_name:
        tag_char_display_name(ctrl, char_name)

    cmds.addAttr(ctrl, longName="VaginaOpen", niceName="私处整体开合", attributeType="double", min=0.0, max=10.0, defaultValue=0.0, keyable=True)
    cmds.addAttr(ctrl, longName="Tongdao_Kaihe", niceName="内部通道扩张", attributeType="double", min=0.0, max=10.0, defaultValue=0.0, keyable=True)
    cmds.addAttr(ctrl, longName="LabiaSpreadL", niceName="左侧单侧拨开", attributeType="double", min=0.0, max=10.0, defaultValue=0.0, keyable=True)
    cmds.addAttr(ctrl, longName="LabiaSpreadR", niceName="右侧单侧拨开", attributeType="double", min=0.0, max=10.0, defaultValue=0.0, keyable=True)
    cmds.addAttr(ctrl, longName="AnusOpen", niceName="后庭开合", attributeType="double", min=0.0, max=10.0, defaultValue=0.0, keyable=True)
    cmds.addAttr(ctrl, longName="AnusOpenMode", niceName="后庭开合模式", attributeType="enum", enumName="SphincterTwist:Normal", defaultValue=0, keyable=True)
    cmds.addAttr(ctrl, longName="NipplePush", niceName="乳头挺立内收", attributeType="double", min=-1.0, max=1.0, defaultValue=0.0, keyable=True)
    cmds.addAttr(ctrl, longName="ShowTweakers", niceName="显示私处微调控", attributeType="bool", defaultValue=False, keyable=True)

    def _norm01(attr: str, tag: str) -> str:
        md_n = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_{tag}_norm01MD"))
        cmds.setAttr(f"{md_n}.operation", 2)
        cmds.connectAttr(f"{ctrl}.{attr}", f"{md_n}.input1X", force=True)
        cmds.setAttr(f"{md_n}.input2X", 10.0)
        return f"{md_n}.outputX"

    vag_open_01 = _norm01("VaginaOpen", "vagOpen")
    tongdao_01 = _norm01("Tongdao_Kaihe", "tongdao")
    labia_l_01 = _norm01("LabiaSpreadL", "labiaL")
    labia_r_01 = _norm01("LabiaSpreadR", "labiaR")
    anus_01 = _norm01("AnusOpen", "anusOpen")

    tweak_grp = cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_IntimateTweakers_GRP"), parent=root_group)
    tweak_grp = f"{root_group}|{tweak_grp.split('|')[-1]}"
    if j_hips:
        pc_tw = cmds.parentConstraint(j_hips, tweak_grp, maintainOffset=True)[0]
        cmds.setAttr(f"{pc_tw}.interpType", 2)
    cmds.connectAttr(f"{ctrl}.ShowTweakers", f"{tweak_grp}.visibility", force=True)

    def _drive_bone_local_offset(
        jnt: str,
        drv_plug: str,
        world_delta: Tuple[float, float, float],
        tag: str,
        with_tweaker: bool = False,
        base_pma: Optional[str] = None,
    ) -> None:
        d_loc = _world_delta_to_parent_local(world_delta, jnt)
        rest_t = cmds.getAttr(f"{jnt}.translate")[0]
        md = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_{tag}_md"))
        for ax, val in zip(("X", "Y", "Z"), d_loc):
            cmds.connectAttr(drv_plug, f"{md}.input1{ax}", force=True)
            cmds.setAttr(f"{md}.input2{ax}", val)
        pma = base_pma or cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_{tag}_pma"))
        if base_pma is None:
            cmds.setAttr(f"{pma}.input3D[0]", rest_t[0], rest_t[1], rest_t[2], type="double3")
            cmds.connectAttr(f"{md}.output", f"{pma}.input3D[1]", force=True)
        else:
            next_i = len(cmds.getAttr(f"{pma}.input3D", multiIndices=True) or [])
            cmds.connectAttr(f"{md}.output", f"{pma}.input3D[{next_i}]", force=True)
        if with_tweaker:
            tw_off = cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_{tag}_TWK_OFF"), parent=tweak_grp)
            jpos = cmds.xform(jnt, q=True, ws=True, translation=True)
            cmds.xform(tw_off, ws=True, translation=jpos)
            tw_ctrl = cmds.circle(name=sanitize_maya_name(f"{prefix}_{tag}_TWK"), normal=(0, 0, 1), radius=0.45 * hs, ch=False)[0]
            _set_color(tw_ctrl, 20, line_width=1.4, on_top=True)
            tw_ctrl = cmds.ls(cmds.parent(tw_ctrl, tw_off)[0], long=True)[0]
            cmds.setAttr(f"{tw_ctrl}.translate", 0.0, 0.0, 0.0)
            cmds.connectAttr(f"{tw_ctrl}.translate", f"{pma}.input3D[2]", force=True)
        cmds.connectAttr(f"{pma}.output3D", f"{jnt}.translate", force=True)

    def _drive_bone_local_rot(
        jnt: str,
        drv_plug: str,
        local_rot_delta: Tuple[float, float, float],
        tag: str,
    ) -> None:
        rest_r = cmds.getAttr(f"{jnt}.rotate")[0]
        md = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_{tag}_rotMD"))
        for ax, val in zip(("X", "Y", "Z"), local_rot_delta):
            cmds.connectAttr(drv_plug, f"{md}.input1{ax}", force=True)
            cmds.setAttr(f"{md}.input2{ax}", val)
        pma = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_{tag}_rotPMA"))
        cmds.setAttr(f"{pma}.input3D[0]", rest_r[0], rest_r[1], rest_r[2], type="double3")
        cmds.connectAttr(f"{md}.output", f"{pma}.input3D[1]", force=True)
        cmds.connectAttr(f"{pma}.output3D", f"{jnt}.rotate", force=True)

    def _drive_tweaker_only(jnt: str, tag: str) -> None:
        rest_t = cmds.getAttr(f"{jnt}.translate")[0]
        pma = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_{tag}_twkPMA"))
        cmds.setAttr(f"{pma}.input3D[0]", rest_t[0], rest_t[1], rest_t[2], type="double3")
        tw_off = cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_{tag}_TWK_OFF"), parent=tweak_grp)
        jpos = cmds.xform(jnt, q=True, ws=True, translation=True)
        cmds.xform(tw_off, ws=True, translation=jpos)
        tw_ctrl = cmds.circle(name=sanitize_maya_name(f"{prefix}_{tag}_TWK"), normal=(0, 0, 1), radius=0.45 * hs, ch=False)[0]
        _set_color(tw_ctrl, 20, line_width=1.4, on_top=True)
        tw_ctrl = cmds.ls(cmds.parent(tw_ctrl, tw_off)[0], long=True)[0]
        cmds.setAttr(f"{tw_ctrl}.translate", 0.0, 0.0, 0.0)
        cmds.connectAttr(f"{tw_ctrl}.translate", f"{pma}.input3D[1]", force=True)
        cmds.connectAttr(f"{pma}.output3D", f"{jnt}.translate", force=True)

    def _find_vagina_pivot(leaf: str) -> Optional[str]:
        pars = cmds.listRelatives(leaf, parent=True, fullPath=True) or []
        if not pars:
            return None
        pshort = pars[0].split("|")[-1]
        return pars[0] if "vagina_pivot" in pshort.lower() else None

    def _drive_lip_hinged_or_offset(
        jnt: str,
        drv_plug: str,
        world_delta: Tuple[float, float, float],
        eversion_world_deg: Tuple[float, float, float],
        tag: str,
        with_tweaker: bool = True,
    ) -> None:
        piv = _find_vagina_pivot(jnt)
        dr = _solve_pivot_rot_delta(piv, jnt, world_delta, max_deg=7.5) if piv else None
        if piv and dr is not None:
            _drive_bone_local_rot(piv, drv_plug, dr, f"{tag}_piv")
            if with_tweaker:
                _drive_tweaker_only(jnt, tag)
        else:
            _drive_bone_local_offset(jnt, drv_plug, world_delta, tag, with_tweaker=with_tweaker)
        if any(abs(v) > 0.05 for v in eversion_world_deg):
            if not any(cmds.getAttr(f"{jnt}.{a}", lock=True) for a in ("rx", "ry", "rz")):
                loc_ev = _world_axis_rot_to_local_euler(jnt, eversion_world_deg)
                _drive_bone_local_rot(jnt, drv_plug, loc_ev, f"{tag}_ev")

    # 0. Proximity Auto-Open
    cmds.addAttr(ctrl, longName="Zidong_Kaihe", niceName="近距自动开合", attributeType="bool", defaultValue=False, keyable=True)
    cmds.addAttr(ctrl, longName="Chufa_BanJing", niceName="触发半径", attributeType="double", min=0.5, max=50.0, defaultValue=8.0 * hs, keyable=True)
    cmds.addAttr(ctrl, longName="Chufa_Xianshi", niceName="显示触发器", attributeType="bool", defaultValue=False, keyable=True)

    anchor_loc = cmds.spaceLocator(name=sanitize_maya_name(f"{prefix}_Tongdao_Anchor_LOC"))[0]
    anchor_target = vag_root or j_kokan or j_hips
    anchor_driver = bone_name_to_node.get("cf_j_waist02") or bone_name_to_node.get("cm_j_waist02") or j_hips
    if anchor_target and cmds.objExists(anchor_target):
        apos = cmds.xform(anchor_target, q=True, ws=True, t=True)
        cmds.xform(anchor_loc, ws=True, t=apos)
        cmds.parent(anchor_loc, root_group)
        if anchor_driver and cmds.objExists(anchor_driver):
            cmds.parentConstraint(anchor_driver, anchor_loc, maintainOffset=True)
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

    # 0.5 Pure-DG "BreathPulse" subtle rhythmic longing twitch (default OFF, zero expressions/scriptJobs)
    cmds.addAttr(ctrl, longName="BreathPulse_Enable", niceName="渴望呼吸蠕动", attributeType="bool", defaultValue=False, keyable=True)
    cmds.addAttr(ctrl, longName="BreathPulse_Rate", niceName="呼吸蠕动频率", attributeType="double", min=0.1, max=4.0, defaultValue=0.75, keyable=True)
    cmds.addAttr(ctrl, longName="BreathPulse_Amp", niceName="呼吸蠕动幅度", attributeType="double", min=0.0, max=1.0, defaultValue=0.35, keyable=True)
    lip_pulse_plug: Optional[str] = None
    if "sin" in (cmds.allNodeTypes() or []):
        # Maya `timeToUnitConversion` freezes connection-time FPS ticks per real second (verified 24/25/30/60fps
        # both at build time and after later scene FPS changes), so divide by build-time `_scene_fps()` — NOT hardcoded 24.0!
        md_psec = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_bpSecMD"))
        cmds.setAttr(f"{md_psec}.operation", 2)
        cmds.connectAttr("time1.outTime", f"{md_psec}.input1X", force=True)
        cmds.setAttr(f"{md_psec}.input2X", _scene_fps())
        md_pf = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_bpFreqMD"))
        cmds.connectAttr(f"{md_psec}.outputX", f"{md_pf}.input1X", force=True)
        cmds.connectAttr(f"{ctrl}.BreathPulse_Rate", f"{md_pf}.input2X", force=True)
        md_pr = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_bpRadMD"))
        cmds.connectAttr(f"{md_pf}.outputX", f"{md_pr}.input1X", force=True)
        # Maya `sin.input` is `doubleAngle` (inserts deg->rad unitConversion); feed degrees per cycle!
        cmds.setAttr(f"{md_pr}.input2X", 360.0)
        sin_p = cmds.createNode("sin", name=sanitize_maya_name(f"{prefix}_bpSin"))
        cmds.connectAttr(f"{md_pr}.outputX", f"{sin_p}.input", force=True)
        pma_n = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_bpNormPMA"))
        cmds.setAttr(f"{pma_n}.input1D[0]", 1.0)
        cmds.connectAttr(f"{sin_p}.output", f"{pma_n}.input1D[1]", force=True)
        md_half = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_bpHalfMD"))
        cmds.connectAttr(f"{pma_n}.output1D", f"{md_half}.input1X", force=True)
        cmds.setAttr(f"{md_half}.input2X", 0.5)
        # Square-shape [0..1] for organic linger-and-flutter rhythm instead of robotic metronome
        md_sq = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_bpShapeMD"))
        cmds.connectAttr(f"{md_half}.outputX", f"{md_sq}.input1X", force=True)
        cmds.connectAttr(f"{md_half}.outputX", f"{md_sq}.input2X", force=True)
        md_pa = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_bpAmpMD"))
        cmds.connectAttr(f"{md_sq}.outputX", f"{md_pa}.input1X", force=True)
        cmds.connectAttr(f"{ctrl}.BreathPulse_Amp", f"{md_pa}.input2X", force=True)
        md_pe = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_bpEnMD"))
        cmds.connectAttr(f"{md_pa}.outputX", f"{md_pe}.input1X", force=True)
        cmds.connectAttr(f"{ctrl}.BreathPulse_Enable", f"{md_pe}.input2X", force=True)
        md_pg = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_bpGainMD"))
        cmds.connectAttr(f"{md_pe}.outputX", f"{md_pg}.input1X", force=True)
        cmds.setAttr(f"{md_pg}.input2X", 0.18)
        lip_pulse_plug = f"{md_pg}.outputX"

    # 1. Left & Right Labia teardrop-profile hinged eversion via cf_J_Vagina_Pivot_* (keeps mons & perineum calm!)
    teardrop = [0.18, 0.78, 1.00, 0.82, 0.16]
    ev_roll = [1.5, 8.5, 11.5, 8.5, 1.5]
    side_eff_plugs: Dict[str, str] = {}
    for side, j_list, spread_plug, sign_x in (
        ("L", vag_l, labia_l_01, 1.0),
        ("R", vag_r, labia_r_01, -1.0),
    ):
        if not any(j_list):
            continue
        pma_s = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_vagSum_{side}"))
        cmds.connectAttr(vag_open_01, f"{pma_s}.input1D[0]", force=True)
        cmds.connectAttr(spread_plug, f"{pma_s}.input1D[1]", force=True)
        cmds.connectAttr(auto_open_plug, f"{pma_s}.input1D[2]", force=True)
        if lip_pulse_plug:
            cmds.connectAttr(lip_pulse_plug, f"{pma_s}.input1D[3]", force=True)
        clp_s = cmds.createNode("clamp", name=sanitize_maya_name(f"{prefix}_vagClp_{side}"))
        cmds.setAttr(f"{clp_s}.minR", 0.0)
        cmds.setAttr(f"{clp_s}.maxR", 1.0)
        cmds.connectAttr(f"{pma_s}.output1D", f"{clp_s}.inputR", force=True)
        eff_plug = f"{clp_s}.outputR"
        side_eff_plugs[side] = eff_plug

        for i, jnt in enumerate(j_list):
            if jnt:
                w = teardrop[i]
                _drive_lip_hinged_or_offset(
                    jnt, eff_plug,
                    (sign_x * 1.18 * hs * w, 0.28 * hs * w, 0.0),
                    (0.0, 0.0, sign_x * ev_roll[i]),
                    f"vag_{side}_{i+1}",
                    with_tweaker=True,
                )

    pma_fb = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_vagFBSum"))
    cmds.connectAttr(vag_open_01, f"{pma_fb}.input1D[0]", force=True)
    cmds.connectAttr(auto_open_plug, f"{pma_fb}.input1D[1]", force=True)
    if lip_pulse_plug:
        cmds.connectAttr(lip_pulse_plug, f"{pma_fb}.input1D[2]", force=True)
    clp_fb = cmds.createNode("clamp", name=sanitize_maya_name(f"{prefix}_vagFBClp"))
    cmds.setAttr(f"{clp_fb}.minR", 0.0)
    cmds.setAttr(f"{clp_fb}.maxR", 1.0)
    cmds.connectAttr(f"{pma_fb}.output1D", f"{clp_fb}.inputR", force=True)
    vag_fb_eff = f"{clp_fb}.outputR"

    if vag_f:
        _drive_lip_hinged_or_offset(
            vag_f, vag_fb_eff, (0.0, 0.20 * hs, 0.42 * hs), (-6.0, 0.0, 0.0), "vag_F", with_tweaker=True
        )
    if vag_b:
        _drive_lip_hinged_or_offset(
            vag_b, vag_fb_eff, (0.0, 0.18 * hs, -0.40 * hs), (5.5, 0.0, 0.0), "vag_B", with_tweaker=True
        )

    # 1.5 Internal Vaginal Canal Dilation & Deep-Pocket Inner_* Spread (opens 473 inner vertices on 9,727-vert bodies!)
    pma_c = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_canalSum"))
    cmds.connectAttr(vag_open_01, f"{pma_c}.input1D[0]", force=True)
    cmds.connectAttr(tongdao_01, f"{pma_c}.input1D[1]", force=True)
    cmds.connectAttr(auto_open_plug, f"{pma_c}.input1D[2]", force=True)
    if lip_pulse_plug:
        cmds.connectAttr(lip_pulse_plug, f"{pma_c}.input1D[3]", force=True)
    clp_c = cmds.createNode("clamp", name=sanitize_maya_name(f"{prefix}_canalClp"))
    cmds.setAttr(f"{clp_c}.minR", 0.0)
    cmds.setAttr(f"{clp_c}.maxR", 1.0)
    cmds.connectAttr(f"{pma_c}.output1D", f"{clp_c}.inputR", force=True)
    canal_eff = f"{clp_c}.outputR"

    if vag_inner_f:
        _drive_lip_hinged_or_offset(
            vag_inner_f, canal_eff, (0.0, 0.26 * hs, 0.58 * hs), (-8.0, 0.0, 0.0), "vag_InnerF", with_tweaker=False
        )
    if vag_inner_b:
        # Shares Pivot_B with vag_b when parented there, so drive local radial offset directly!
        _drive_bone_local_offset(vag_inner_b, canal_eff, (0.0, 0.24 * hs, -0.52 * hs), "vag_InnerB", with_tweaker=False)
    for tag_in, j_in, d_in in (
        ("vag_InnerFL", vag_inner_fl, (0.82 * hs, 0.26 * hs, 0.22 * hs)),
        ("vag_InnerFR", vag_inner_fr, (-0.82 * hs, 0.26 * hs, 0.22 * hs)),
        ("vag_InnerBL", vag_inner_bl, (0.76 * hs, 0.24 * hs, -0.20 * hs)),
        ("vag_InnerBR", vag_inner_br, (-0.76 * hs, 0.24 * hs, -0.20 * hs)),
    ):
        if j_in:
            drv_in = side_eff_plugs.get("L" if tag_in.endswith("L") else "R", canal_eff)
            _drive_bone_local_offset(j_in, drv_in, d_in, tag_in, with_tweaker=False)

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

    # Keep cf_j_kokan subtle when dedicated lip bones or vagina.open BlendShape exist (prevents 1.61x thigh blowout!)
    if j_kokan:
        if has_vag_lr:
            _drive_radial_dilation(j_kokan, canal_eff, 0.06, 0.04, "kokanCanal")
        elif has_active_bs:
            _drive_radial_dilation(j_kokan, canal_eff, 0.14, 0.10, "kokanCanal")
        else:
            _drive_radial_dilation(j_kokan, canal_eff, 0.30, 0.22, "kokanCanal")
    if vag_root and vag_root != j_kokan:
        _drive_radial_dilation(vag_root, canal_eff, 0.10, 0.08, "vagRootCanal")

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

    # 2. Anus dual-mode pre-skin ShapeOrig BlendShape (zero cf_j_ana/cf_s_ana scaling when BS succeeds,
    #    because cf_s_ana inherits scale from cf_j_ana and pulls butt cheeks out past 1.4cm!)
    if j_ana_skin:
        anus_bs_ok = _build_anus_preshin_blendshapes(
            root_group, part_id_to_bs, prefix, ctrl, anus_01, j_ana_skin, vag_b, hs
        )
        if not anus_bs_ok:
            rest_s = cmds.getAttr(f"{j_ana_skin}.scale")[0]
            md_a = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_anaScaleMD"))
            for ax, mult in (("X", 0.45), ("Y", 0.30), ("Z", 0.35)):
                cmds.connectAttr(anus_01, f"{md_a}.input1{ax}", force=True)
                cmds.setAttr(f"{md_a}.input2{ax}", mult)
            pma_a = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_anaScalePMA"))
            cmds.setAttr(f"{pma_a}.input3D[0]", rest_s[0], rest_s[1], rest_s[2], type="double3")
            cmds.connectAttr(f"{md_a}.output", f"{pma_a}.input3D[1]", force=True)
            cmds.connectAttr(f"{pma_a}.output3D", f"{j_ana_skin}.scale", force=True)

    # 3. Nipple Auto-Flatten
    auto_flat_plug = None
    if outfit_ctrl and cmds.objExists(outfit_ctrl) and cmds.attributeQuery("AutoFlattenNipple", node=outfit_ctrl, exists=True):
        sum_u = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_nipDressSum"))
        k_in = 0
        for a in ("Top", "Bra"):
            if cmds.attributeQuery(a, node=outfit_ctrl, exists=True):
                c_eq2 = cmds.createNode("condition", name=sanitize_maya_name(f"{prefix}_nip{a}OnCond"))
                cmds.setAttr(f"{c_eq2}.operation", 0)
                cmds.setAttr(f"{c_eq2}.secondTerm", 2.0)
                cmds.setAttr(f"{c_eq2}.colorIfTrueR", 1.0)
                cmds.setAttr(f"{c_eq2}.colorIfFalseR", 0.0)
                cmds.connectAttr(f"{outfit_ctrl}.{a}", f"{c_eq2}.firstTerm", force=True)
                cmds.connectAttr(f"{c_eq2}.outColorR", f"{sum_u}.input1D[{k_in}]", force=True)
                k_in += 1
        cnd_u = cmds.createNode("condition", name=sanitize_maya_name(f"{prefix}_nipDressCond"))
        cmds.setAttr(f"{cnd_u}.operation", 2)
        cmds.setAttr(f"{cnd_u}.secondTerm", 0.0)
        cmds.setAttr(f"{cnd_u}.colorIfTrueR", 1.0)
        cmds.setAttr(f"{cnd_u}.colorIfFalseR", 0.0)
        cmds.connectAttr(f"{sum_u}.output1D", f"{cnd_u}.firstTerm", force=True)

        md_af = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_nipAutoFlatMD"))
        cmds.connectAttr(f"{cnd_u}.outColorR", f"{md_af}.input1X", force=True)
        cmds.connectAttr(f"{outfit_ctrl}.AutoFlattenNipple", f"{md_af}.input2X", force=True)
        auto_flat_plug = f"{md_af}.outputX"

    pma_nip = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_nipNetPush"))
    md_man = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_nipManMD"))
    cmds.connectAttr(f"{ctrl}.NipplePush", f"{md_man}.input1X", force=True)
    cmds.setAttr(f"{md_man}.input2X", 0.85 * hs)
    cmds.connectAttr(f"{md_man}.outputX", f"{pma_nip}.input1D[0]", force=True)
    if auto_flat_plug:
        md_af_neg = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_nipAutoRetractMD"))
        cmds.connectAttr(auto_flat_plug, f"{md_af_neg}.input1X", force=True)
        cmds.setAttr(f"{md_af_neg}.input2X", -1.35 * hs)
        cmds.connectAttr(f"{md_af_neg}.outputX", f"{pma_nip}.input1D[1]", force=True)

    for side, j_nip, j_tip, j_scs, sign_x in (
        ("L", j_nip_l, j_nip_tip_l, j_nip_sc_l, 1.0),
        ("R", j_nip_r, j_nip_tip_r, j_nip_sc_r, -1.0),
    ):
        if j_nip:
            _drive_bone_local_offset(j_nip, f"{pma_nip}.output1D", (sign_x * 0.36, 0.0, 0.93), f"nipPush_{side}")
        if j_tip and j_tip != j_nip and auto_flat_plug:
            _drive_bone_local_offset(j_tip, auto_flat_plug, (-sign_x * 0.16 * hs, 0.0, -0.45 * hs), f"nipTipFlat_{side}")
        if auto_flat_plug:
            for sc_idx, j_sc in enumerate(j_scs):
                rest_sc = cmds.getAttr(f"{j_sc}.scale")[0]
                md_fl = cmds.createNode("multiplyDivide", name=sanitize_maya_name(f"{prefix}_nipFlatSc_{side}_{sc_idx}"))
                cmds.connectAttr(auto_flat_plug, f"{md_fl}.input1Z", force=True)
                cmds.setAttr(f"{md_fl}.input2Z", -0.75 * rest_sc[2])
                pma_fl = cmds.createNode("plusMinusAverage", name=sanitize_maya_name(f"{prefix}_nipFlatPMA_{side}_{sc_idx}"))
                cmds.setAttr(f"{pma_fl}.input3D[0]", rest_sc[0], rest_sc[1], rest_sc[2], type="double3")
                cmds.connectAttr(f"{md_fl}.output", f"{pma_fl}.input3D[1]", force=True)
                cmds.connectAttr(f"{pma_fl}.output3D", f"{j_sc}.scale", force=True)

    # 4. Proxy ONLY this character's skinParams onto CTRL_Intimate (never other characters!)
    skin_param_nodes = [
        n for n in (cmds.ls(type="network") or [])
        if n.startswith(f"{prefix}_") and n.endswith("_skinParams")
    ]
    for sp_attr, nice_n, sp_def in (
        ("NippleOpacity", "乳头透明度", 1.0),
        ("PubicHairOpacity", "阴毛透明度", 1.0),
        ("SkinLineOpacity", "肌肤线条", 0.22),
    ):
        if not cmds.attributeQuery(sp_attr, node=ctrl, exists=True):
            cmds.addAttr(ctrl, longName=sp_attr, niceName=nice_n, attributeType="double", min=0.0, max=1.0, defaultValue=sp_def, keyable=True)
        for sp_node in skin_param_nodes:
            if cmds.attributeQuery(sp_attr, node=sp_node, exists=True):
                cmds.connectAttr(f"{ctrl}.{sp_attr}", f"{sp_node}.{sp_attr}", force=True)

    print(f"[KK_Maya] Commercial Intimate & Auto-Nipple-Flatten Controller built: {ctrl}")
    return ctrl


def snap_intimate_trigger_to_target(intimate_ctrl: str, target_node: str) -> bool:
    """Snap & parent-constrain `Tongdao_Chufa_LOC` to `target_node` and enable auto-open."""
    if not intimate_ctrl or not cmds.objExists(intimate_ctrl) or not target_node or not cmds.objExists(target_node):
        return False
    short = intimate_ctrl.split("|")[-1]
    pref = short[:-len("_CTRL_Intimate")] if short.endswith("_CTRL_Intimate") else ""
    cand = f"{pref}_Tongdao_Chufa_LOC" if pref else "*_Tongdao_Chufa_LOC"
    hits = cmds.ls(cand, type="transform", long=True) or []
    if not hits:
        return False
    chufa = hits[0]
    for old_c in cmds.listConnections(chufa, s=True, d=False, type="constraint") or []:
        try:
            cmds.delete(old_c)
        except Exception:
            pass
    tpos = cmds.xform(target_node, q=True, ws=True, translation=True)
    cmds.xform(chufa, ws=True, translation=tpos)
    cmds.parentConstraint(target_node, chufa, maintainOffset=True)
    for a in ("Zidong_Kaihe", "Chufa_Xianshi"):
        if cmds.attributeQuery(a, node=intimate_ctrl, exists=True):
            cmds.setAttr(f"{intimate_ctrl}.{a}", 1)
    return True
