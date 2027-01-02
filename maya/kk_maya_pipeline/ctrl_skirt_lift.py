"""Pure-DG, Zero-Expression, Zero-Cycle Automatic Skirt-Lift System for Maya.

Automatically detects skirt / long-hem SecondaryFK chain roots (excluding hair,
ear/head ornaments, head veils, bust/butt, sleeves, and private chains), inserts
a non-destructive `*_AutoLift_DRV` buffer transform between `*_SDK` and `FK_CTRL`
so manual FK keyframing stays 100% free and additive, and drives outward panel flare
using:

  1. Proximity weight (`distanceBetween` + `remapValue` against scale-safe rest ratio)
  2. Pelvis-relative thigh lift (`max(forward_lift, side_abduction)` clamped to `[0, 180]`)
  3. Dual-leg max trick (`clamp_R.outputR -> clamp_L.minR`, zero expression nodes)

Public API:
  - build_skirt_auto_lift(prefix, main_ctrl=None, thigh_l=None, thigh_r=None) -> Dict[str, Any]
  - cleanup_skirt_auto_lift(prefix) -> int
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Set, Tuple

import maya.api.OpenMaya as om2
import maya.cmds as cmds

from .materials import sanitize_maya_name

_TAG_OWNER = "kkSkirtAutoLiftOwner"
_TAG_ROLE = "kkSkirtAutoLiftRole"
_TAG_ATTRS = "kkSkirtAutoLiftAttrs"

_NAME_BLOCK_KW: Tuple[str, ...] = (
    "hair", "kami", "bang", "ahoge", "ear", "head", "face", "eye",
    "neck", "collar", "choker", "tie", "bust", "mune", "nip",
    "butt", "siri", "vagina", "kokan", "cm_j_dan", "o_dan", "ana",
    "sleeve", "sode", "cuff", "arm", "hand", "glove", "wing", "tail",
)

_ANCESTOR_BLOCK_PREFIXES: Tuple[str, ...] = (
    "cf_j_head", "cm_j_head", "cf_j_neck", "cm_j_neck",
    "cf_j_shoulder", "cm_j_shoulder", "cf_j_arm", "cm_j_arm",
    "cf_j_forearm", "cm_j_forearm", "cf_j_hand", "cm_j_hand",
    "cf_j_spine03", "cm_j_spine03",
    "a_n_head", "a_n_hair", "a_n_ear", "a_n_neck",
    "a_n_shoulder", "a_n_arm", "a_n_wrist", "a_n_hand",
)

_SKIRT_POS_KW: Tuple[str, ...] = (
    "sk_", "skirt", "hem", "dress", "apron", "sash",
    "cloth", "frill", "coat", "pleat", "yure",
)

_SKIP_SEC_SUBGROUPS: Tuple[str, ...] = (
    "_fk_hair_grp", "_fk_hair_fine_grp", "_fk_bust_grp", "_fk_butt_grp",
)


def _split_ns_prefix(prefix: str) -> Tuple[str, str]:
    clean = (prefix or "").lstrip(":")
    if ":" in clean:
        ns, bare = clean.rsplit(":", 1)
        return ns, bare
    return "", clean


def _strip_ns(node: str) -> str:
    return (node or "").split("|")[-1].split(":")[-1]


def _is_referenced(node: Optional[str]) -> bool:
    if not node or not cmds.objExists(node):
        return False
    try:
        return bool(cmds.referenceQuery(node, isNodeReferenced=True))
    except Exception:
        return False


def _ensure_matrix_plugin() -> None:
    try:
        if not cmds.pluginInfo("matrixNodes", q=True, loaded=True):
            cmds.loadPlugin("matrixNodes", quiet=True)
    except Exception:
        pass


def _tag_node(node: str, owner_key: str, role: str) -> None:
    if not node or not cmds.objExists(node) or _is_referenced(node):
        return
    if not cmds.attributeQuery(_TAG_OWNER, node=node, exists=True):
        cmds.addAttr(node, longName=_TAG_OWNER, dataType="string", keyable=False)
    cmds.setAttr(f"{node}.{_TAG_OWNER}", owner_key, type="string")
    if not cmds.attributeQuery(_TAG_ROLE, node=node, exists=True):
        cmds.addAttr(node, longName=_TAG_ROLE, dataType="string", keyable=False)
    cmds.setAttr(f"{node}.{_TAG_ROLE}", role, type="string")


def _wpos(node: str) -> Tuple[float, float, float]:
    p = cmds.xform(node, q=True, ws=True, translation=True)
    return (float(p[0]), float(p[1]), float(p[2]))


def _v_norm(v: Tuple[float, float, float]) -> Tuple[float, float, float]:
    ln = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    if ln < 1e-6:
        return (0.0, 0.0, 0.0)
    return (v[0] / ln, v[1] / ln, v[2] / ln)


def _v_cross(a: Tuple[float, float, float], b: Tuple[float, float, float]) -> Tuple[float, float, float]:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _v_dot(a: Tuple[float, float, float], b: Tuple[float, float, float]) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _dist(a: Tuple[float, float, float], b: Tuple[float, float, float]) -> float:
    return math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2)


def _find_root_group(prefix: str) -> Optional[str]:
    ns, bare = _split_ns_prefix(prefix)
    short = sanitize_maya_name(f"{bare}_ROOT")
    pats = [f"{ns}:{short}"] if ns else [short, f"*:{short}"]
    hits = cmds.ls(*pats, type="transform", long=True) or []
    return hits[0] if hits else None


def _find_node_in_subtree(root: str, suffix_names: Tuple[str, ...]) -> Optional[str]:
    if not root or not cmds.objExists(root):
        return None
    all_t = cmds.listRelatives(root, allDescendents=True, type="transform", fullPath=True) or []
    lookup: Dict[str, str] = {}
    for n in all_t:
        lookup.setdefault(_strip_ns(n).lower(), n)
    for nm in suffix_names:
        hit = lookup.get(nm.lower())
        if hit and cmds.objExists(hit):
            return hit
    return None


def _find_joint_in_skel(skel_grp: Optional[str], *names: str) -> Optional[str]:
    if not skel_grp or not cmds.objExists(skel_grp):
        return None
    lookup: Dict[str, str] = {}
    for j in cmds.listRelatives(skel_grp, allDescendents=True, type="joint", fullPath=True) or []:
        lookup.setdefault(_strip_ns(j).lower(), j)
    for nm in names:
        hit = lookup.get(nm.lower())
        if hit and cmds.objExists(hit):
            return hit
    return None


def _has_curve_shape(node: str) -> bool:
    for shp in cmds.listRelatives(node, shapes=True, type="nurbsCurve", fullPath=True) or []:
        if cmds.attributeQuery("intermediateObject", node=shp, exists=True) and cmds.getAttr(f"{shp}.intermediateObject"):
            continue
        return True
    return False


def _trace_driven_joint(fk_ctrl: str) -> Optional[str]:
    cons: List[str] = []
    for ctype in ("parentConstraint", "orientConstraint"):
        cons.extend(cmds.listConnections(fk_ctrl, s=False, d=True, type=ctype) or [])
    seen: Set[str] = set()
    for cn in cons:
        if cn in seen:
            continue
        seen.add(cn)
        for oa in ("constraintRotateX", "constraintTranslateX", "constraintRotate"):
            if not cmds.attributeQuery(oa, node=cn, exists=True):
                continue
            for dst in cmds.listConnections(f"{cn}.{oa}", s=False, d=True) or []:
                if cmds.nodeType(dst) == "joint":
                    return (cmds.ls(dst, long=True) or [dst])[0]
    return None


def _trace_attach_ancestor(fk_ctrl: str) -> Optional[str]:
    cur = fk_ctrl
    for _ in range(4):
        pars = cmds.listRelatives(cur, parent=True, fullPath=True) or []
        if not pars:
            break
        cur = pars[0]
        if _strip_ns(cur).endswith("_OFF"):
            for cn in cmds.listConnections(cur, s=True, d=False, type="parentConstraint") or []:
                tgts = cmds.parentConstraint(cn, q=True, targetList=True) or []
                if tgts:
                    return (cmds.ls(tgts[0], long=True) or [tgts[0]])[0]
            break
    return None


def _has_blocked_ancestor(node: Optional[str], skel_grp: Optional[str]) -> bool:
    cur = node
    visited: Set[str] = set()
    while cur and cur not in visited:
        visited.add(cur)
        if skel_grp and cur == skel_grp:
            break
        s_low = _strip_ns(cur).lower()
        if s_low.startswith(_ANCESTOR_BLOCK_PREFIXES):
            return True
        pars = cmds.listRelatives(cur, parent=True, fullPath=True) or []
        cur = pars[0] if pars else None
    return False


def _find_chain_down_dir(fk_ctrl: str, drv_jnt: Optional[str]) -> Tuple[float, float, float]:
    p0 = _wpos(fk_ctrl)
    for desc in cmds.listRelatives(fk_ctrl, allDescendents=True, type="transform", fullPath=True) or []:
        if not _has_curve_shape(desc):
            continue
        p1 = _wpos(desc)
        dv = _v_norm((p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]))
        if dv != (0.0, 0.0, 0.0):
            return dv

    if drv_jnt and cmds.objExists(drv_jnt):
        pj = _wpos(drv_jnt)
        best_d = 1e-3
        best_v = (0.0, 0.0, 0.0)
        for ch in cmds.listRelatives(drv_jnt, children=True, type="joint", fullPath=True) or []:
            cl = _strip_ns(ch).lower()
            if cl.startswith(("cf_s_", "cm_s_", "hit_", "collider")):
                continue
            pc = _wpos(ch)
            d = _dist(pj, pc)
            if d > best_d:
                best_d = d
                best_v = _v_norm((pc[0] - pj[0], pc[1] - pj[1], pc[2] - pj[2]))
        if best_v != (0.0, 0.0, 0.0):
            return best_v

    m = om2.MMatrix(cmds.xform(fk_ctrl, q=True, ws=True, matrix=True))
    v = om2.MVector(0.0, 1.0, 0.0) * m
    return _v_norm((float(v.x), float(v.y), float(v.z))) or (0.0, -1.0, 0.0)


def _discover_skirt_fk_roots(
    root_group: str,
    skel_grp: Optional[str],
    pelvis_pos: Tuple[float, float, float],
    y_thigh: float,
    y_knee: float,
    y_hips: float,
    y_chest: Optional[float],
    hs: float,
) -> List[Dict[str, Any]]:
    """Dynamically locate downward-hanging skirt/hem FK chain roots in the hip/pelvis band."""
    sec_fk_grp = None
    for n in cmds.listRelatives(root_group, allDescendents=True, type="transform", fullPath=True) or []:
        if _strip_ns(n).lower().endswith("_secondaryfk_grp"):
            sec_fk_grp = n
            break
    if not sec_fk_grp:
        return []

    y_min = y_knee - 6.0 * hs
    y_max = (y_hips + 12.0 * hs) if y_chest is None else min(y_chest - 3.0 * hs, y_hips + 12.0 * hs)
    r_max = 48.0 * hs
    r_min = 0.5 * hs

    found: List[Dict[str, Any]] = []
    subgrps = cmds.listRelatives(sec_fk_grp, children=True, type="transform", fullPath=True) or []
    for sg in subgrps:
        sg_low = _strip_ns(sg).lower()
        if any(sg_low.endswith(sk) for sk in _SKIP_SEC_SUBGROUPS):
            continue
        is_clothes = sg_low.endswith("_fk_clothes_grp")
        is_acc = sg_low.endswith("_fk_accessory_grp")
        if not (is_clothes or is_acc):
            continue

        all_desc = cmds.listRelatives(sg, allDescendents=True, type="transform", fullPath=True) or []
        for tr in all_desc:
            if not _has_curve_shape(tr):
                continue
            if _is_referenced(tr):
                continue

            # Chain-root filter: skip child segments whose ancestor under sec_fk_grp already has a curve
            is_child_seg = False
            cur_p = (cmds.listRelatives(tr, parent=True, fullPath=True) or [None])[0]
            while cur_p and cur_p != sg:
                if _has_curve_shape(cur_p):
                    is_child_seg = True
                    break
                cur_p = (cmds.listRelatives(cur_p, parent=True, fullPath=True) or [None])[0]
            if is_child_seg:
                continue

            drv_jnt = _trace_driven_joint(tr)
            att_jnt = _trace_attach_ancestor(tr)
            chain_grp = (cmds.listRelatives(tr, parent=True, fullPath=True) or [""])[0]
            check_text = " ".join([
                _strip_ns(tr).lower(),
                _strip_ns(drv_jnt or "").lower(),
                _strip_ns(chain_grp).lower(),
            ])
            if any(k in check_text for k in _NAME_BLOCK_KW):
                continue

            if _has_blocked_ancestor(drv_jnt, skel_grp) or _has_blocked_ancestor(att_jnt, skel_grp):
                continue

            p_root = _wpos(tr)
            if p_root[1] < y_min or p_root[1] > y_max:
                continue

            dx = p_root[0] - pelvis_pos[0]
            dz = p_root[2] - pelvis_pos[2]
            horiz_r = math.sqrt(dx * dx + dz * dz)
            if horiz_r < r_min or horiz_r > r_max:
                continue

            d_chain_w = _find_chain_down_dir(tr, drv_jnt)
            if d_chain_w[1] > 0.25:
                continue

            if is_acc:
                has_kw = any(k in check_text for k in _SKIRT_POS_KW)
                has_child_fk = any(
                    _has_curve_shape(d)
                    for d in (cmds.listRelatives(tr, allDescendents=True, type="transform", fullPath=True) or [])
                )
                has_child_jnt = bool(
                    drv_jnt and (cmds.listRelatives(drv_jnt, children=True, type="joint", fullPath=True) or [])
                )
                if not (has_kw or has_child_fk or has_child_jnt):
                    continue

            d_out_w = _v_norm((dx, 0.0, dz))
            if d_out_w == (0.0, 0.0, 0.0):
                continue

            az = math.degrees(math.atan2(dx, dz))
            found.append({
                "ctrl": tr,
                "name": _strip_ns(tr),
                "drv_jnt": drv_jnt or "",
                "pos": p_root,
                "d_out_w": d_out_w,
                "d_chain_w": d_chain_w,
                "azimuth_deg": round(az, 2),
                "horiz_r": round(horiz_r, 3),
                "source_group": "clothes" if is_clothes else "accessory",
            })

    found.sort(key=lambda item: (item["azimuth_deg"], item["name"]))
    return found


def _dominant_local_axis_sign(node: str, world_rot_axis: Tuple[float, float, float]) -> Tuple[str, float]:
    """Map a desired world-space rotation axis to the dominant local Euler axis ('X'|'Y'|'Z') & sign."""
    m_node = om2.MMatrix(cmds.xform(node, q=True, ws=True, matrix=True))
    m_inv = m_node.inverse()
    v_loc = om2.MVector(*world_rot_axis) * m_inv
    comps = [("X", float(v_loc.x)), ("Y", float(v_loc.y)), ("Z", float(v_loc.z))]
    ax, val = max(comps, key=lambda kv: abs(kv[1]))
    return ax, (1.0 if val >= 0.0 else -1.0)


def _compute_outward_lift_axis_local(
    drv_grp: str,
    d_chain_w: Tuple[float, float, float],
    d_out_w: Tuple[float, float, float],
) -> Tuple[Optional[str], float, Tuple[float, float, float]]:
    """Compute local rotation axis on drv_grp that rotates d_chain_w outward toward d_out_w.

    Returns (snapped_axis_or_None, sign, unit_local_vec).
    """
    axis_w = _v_norm(_v_cross(d_chain_w, d_out_w))
    if axis_w == (0.0, 0.0, 0.0):
        axis_w = _v_norm(_v_cross((0.0, -1.0, 0.0), d_out_w))
    # Guarantee positive rotation pushes hanging chain strictly toward d_out_w
    if _v_dot(_v_cross(axis_w, d_chain_w), d_out_w) < 0.0:
        axis_w = (-axis_w[0], -axis_w[1], -axis_w[2])

    m_drv_inv = om2.MMatrix(cmds.xform(drv_grp, q=True, ws=True, matrix=True)).inverse()
    v_loc = om2.MVector(*axis_w) * m_drv_inv
    loc_t = _v_norm((float(v_loc.x), float(v_loc.y), float(v_loc.z)))
    if loc_t == (0.0, 0.0, 0.0):
        return "X", 1.0, (1.0, 0.0, 0.0)

    comps = [("X", loc_t[0]), ("Y", loc_t[1]), ("Z", loc_t[2])]
    ax, val = max(comps, key=lambda kv: abs(kv[1]))
    if abs(val) >= 0.96:
        return ax, (1.0 if val >= 0.0 else -1.0), loc_t
    return None, 1.0, loc_t


def _ensure_animator_attrs(main_ctrl: str, owner_key: str) -> List[str]:
    added: List[str] = []
    specs = (
        ("SkirtAutoLift", "自动抬腿顶裙", 0.0, 1.0, 1.0),
        ("SkirtLiftGain", "顶裙外掀倍率", 0.0, 2.5, 1.0),
        ("SkirtLiftSensitivity", "顶裙触发灵敏度", 0.0, 2.0, 1.0),
    )
    for ln, nn, mn, mx, dv in specs:
        if not cmds.attributeQuery(ln, node=main_ctrl, exists=True):
            cmds.addAttr(main_ctrl, longName=ln, niceName=nn, attributeType="double", min=mn, max=mx, defaultValue=dv, keyable=True)
            added.append(ln)
    if added and not _is_referenced(main_ctrl):
        existing: List[str] = []
        if cmds.attributeQuery(_TAG_ATTRS, node=main_ctrl, exists=True):
            raw = cmds.getAttr(f"{main_ctrl}.{_TAG_ATTRS}") or ""
            existing = [s for s in str(raw).split(",") if s]
        else:
            cmds.addAttr(main_ctrl, longName=_TAG_ATTRS, dataType="string", keyable=False)
        merged = sorted(set(existing + added))
        cmds.setAttr(f"{main_ctrl}.{_TAG_ATTRS}", ",".join(merged), type="string")
        if not cmds.attributeQuery(_TAG_OWNER, node=main_ctrl, exists=True):
            cmds.addAttr(main_ctrl, longName=_TAG_OWNER, dataType="string", keyable=False)
    return added


def _insert_drv_buffer(fk_ctrl: str, name: str, owner_key: str) -> Tuple[str, str]:
    """Insert *_AutoLift_DRV directly above fk_ctrl while leaving fk_ctrl channels at 0 and free."""
    orig_par = (cmds.listRelatives(fk_ctrl, parent=True, fullPath=True) or [None])[0]
    if not orig_par:
        raise RuntimeError(f"裙摆控制器 {fk_ctrl} 缺少父节点，无法插入缓冲组。")
    off_node = orig_par
    if _strip_ns(orig_par).endswith("_SDK"):
        gpar = (cmds.listRelatives(orig_par, parent=True, fullPath=True) or [None])[0]
        if gpar:
            off_node = gpar

    ro = int(cmds.getAttr(f"{fk_ctrl}.rotateOrder"))
    drv = cmds.ls(cmds.group(empty=True, name=name, parent=orig_par), long=True)[0]
    cmds.setAttr(f"{drv}.rotateOrder", ro)
    cmds.setAttr(f"{drv}.translate", 0.0, 0.0, 0.0, type="double3")
    cmds.setAttr(f"{drv}.rotate", 0.0, 0.0, 0.0, type="double3")
    cmds.setAttr(f"{drv}.scale", 1.0, 1.0, 1.0, type="double3")
    _tag_node(drv, owner_key, "drv")

    # Save fk_ctrl local TRS before reparenting so rest values remain strictly clean
    fk_t = cmds.getAttr(f"{fk_ctrl}.translate")[0]
    fk_r = cmds.getAttr(f"{fk_ctrl}.rotate")[0]
    fk_new = cmds.ls(cmds.parent(fk_ctrl, drv)[0], long=True)[0]
    cmds.setAttr(f"{fk_new}.translate", *fk_t, type="double3")
    cmds.setAttr(f"{fk_new}.rotate", *fk_r, type="double3")
    return drv, off_node


def _create_tagged_dg(node_type: str, name: str, owner_key: str, role: str = "dg") -> str:
    n = cmds.createNode(node_type, name=name)
    _tag_node(n, owner_key, role)
    return n


def build_skirt_auto_lift(
    prefix: str,
    main_ctrl: Optional[str] = None,
    thigh_l: Optional[str] = None,
    thigh_r: Optional[str] = None,
) -> Dict[str, Any]:
    """Build pure-DG proximity × thigh-lift auto skirt-flare rig (zero expressions, zero cycles).

    Returns metadata dict describing wired skirt chains, animator attributes, and outward axes.
    """
    _ensure_matrix_plugin()
    ns, bare = _split_ns_prefix(prefix)
    owner_key = f"{ns}:{bare}" if ns else bare

    root_group = _find_root_group(prefix)
    if not root_group or not cmds.objExists(root_group):
        raise RuntimeError(f"未找到角色根节点：{bare}_ROOT")

    skel_grp = _find_node_in_subtree(root_group, (sanitize_maya_name(f"{bare}_Skeleton_GRP"),))
    if not thigh_l:
        thigh_l = _find_joint_in_skel(skel_grp, "cf_j_thigh00_L", "cm_j_thigh00_L")
    if not thigh_r:
        thigh_r = _find_joint_in_skel(skel_grp, "cf_j_thigh00_R", "cm_j_thigh00_R")
    if not thigh_l or not cmds.objExists(thigh_l) or not thigh_r or not cmds.objExists(thigh_r):
        raise RuntimeError(f"未找到左右大腿骨骼 (cf_j_thigh00_L/R)，prefix={prefix}")

    if not main_ctrl or not cmds.objExists(main_ctrl):
        main_ctrl = (
            _find_node_in_subtree(root_group, (sanitize_maya_name(f"{bare}_Main"),))
            or _find_node_in_subtree(root_group, (sanitize_maya_name(f"{bare}_CTRL_Physics"),))
            or _find_node_in_subtree(root_group, (sanitize_maya_name(f"{bare}_Touding_Zongkong"),))
            or root_group
        )
    else:
        main_ctrl = (cmds.ls(main_ctrl, long=True) or [main_ctrl])[0]

    # Idempotent rebuild: clear previous tagged nodes for this character first
    cleanup_skirt_auto_lift(prefix)

    knee_l = _find_joint_in_skel(skel_grp, "cf_j_leg01_L", "cm_j_leg01_L")
    knee_r = _find_joint_in_skel(skel_grp, "cf_j_leg01_R", "cm_j_leg01_R")
    hips_jnt = _find_joint_in_skel(skel_grp, "cf_j_hips", "cm_j_hips")
    waist_jnt = _find_joint_in_skel(skel_grp, "cf_j_waist02", "cm_j_waist02")
    chest_jnt = _find_joint_in_skel(skel_grp, "cf_j_spine03", "cm_j_spine03")

    p_th_l = _wpos(thigh_l)
    p_th_r = _wpos(thigh_r)
    y_thigh = 0.5 * (p_th_l[1] + p_th_r[1])
    if knee_l and knee_r:
        y_knee = 0.5 * (_wpos(knee_l)[1] + _wpos(knee_r)[1])
        L_th = 0.5 * (_dist(p_th_l, _wpos(knee_l)) + _dist(p_th_r, _wpos(knee_r)))
    else:
        L_th = 42.0
        y_knee = y_thigh - L_th
    hs = max(0.45, min(1.65, max(y_thigh - y_knee, 10.0) / 42.0))
    pelvis_jnt = waist_jnt or hips_jnt
    pelvis_pos = _wpos(pelvis_jnt) if pelvis_jnt else (0.5 * (p_th_l[0] + p_th_r[0]), y_thigh + 2.5 * hs, 0.5 * (p_th_l[2] + p_th_r[2]))
    y_hips = _wpos(hips_jnt)[1] if hips_jnt else (y_thigh + 14.0 * hs)
    y_chest = _wpos(chest_jnt)[1] if chest_jnt else None

    chains = _discover_skirt_fk_roots(root_group, skel_grp, pelvis_pos, y_thigh, y_knee, y_hips, y_chest, hs)
    if not chains:
        return {
            "ok": True,
            "prefix": owner_key,
            "main_ctrl": main_ctrl,
            "skirt_count": 0,
            "chains": [],
            "attrs_added": [],
        }

    # Pelvis forward axis (world horizontal)
    pelvis_fwd_w = (0.0, 0.0, 1.0)
    if pelvis_jnt and cmds.objExists(pelvis_jnt):
        mp = om2.MMatrix(cmds.xform(pelvis_jnt, q=True, ws=True, matrix=True))
        vf = om2.MVector(0.0, 0.0, 1.0) * mp
        pf = _v_norm((float(vf.x), 0.0, float(vf.z)))
        if pf != (0.0, 0.0, 0.0):
            pelvis_fwd_w = pf

    cmds.undoInfo(openChunk=True, chunkName="KK_BuildSkirtAutoLift")
    try:
        attrs_added = _ensure_animator_attrs(main_ctrl, owner_key)

        mech_grp = cmds.ls(cmds.group(empty=True, name=sanitize_maya_name(f"{bare}_SkirtAutoLift_GRP"), parent=root_group), long=True)[0]
        cmds.setAttr(f"{mech_grp}.visibility", 0)
        _tag_node(mech_grp, owner_key, "mech_grp")
        has_main_scale = cmds.attributeQuery("scaleY", node=main_ctrl, exists=True)
        if has_main_scale:
            sc_m = cmds.scaleConstraint(main_ctrl, mech_grp, name=sanitize_maya_name(f"{bare}_skLift_mechSC"), maintainOffset=True)[0]
            _tag_node(sc_m, owner_key, "dg")

        # Shared gain & sensitivity controls
        md_global = _create_tagged_dg("multiplyDivide", sanitize_maya_name(f"{bare}_skLift_globalMD"), owner_key)
        cmds.connectAttr(f"{main_ctrl}.SkirtAutoLift", f"{md_global}.input1X", force=True)
        cmds.connectAttr(f"{main_ctrl}.SkirtLiftGain", f"{md_global}.input2X", force=True)

        sr_sens = _create_tagged_dg("setRange", sanitize_maya_name(f"{bare}_skLift_sensSR"), owner_key)
        cmds.setAttr(f"{sr_sens}.oldMinX", 0.0)
        cmds.setAttr(f"{sr_sens}.oldMaxX", 2.0)
        cmds.setAttr(f"{sr_sens}.minX", 0.62)
        cmds.setAttr(f"{sr_sens}.maxX", 0.98)
        cmds.connectAttr(f"{main_ctrl}.SkirtLiftSensitivity", f"{sr_sens}.valueX", force=True)

        # Per-leg thigh probe & pelvis-relative lift extraction (max(fwd, side_abd) ∈ [0, 180])
        R_th = 0.48 * L_th
        R_probe = 1.12 * R_th
        leg_plugs: Dict[str, Tuple[str, str, Tuple[float, float, float]]] = {}
        for side, j_th, j_kn in (("L", thigh_l, knee_l), ("R", thigh_r, knee_r)):
            p_th = _wpos(j_th)
            th_down_w = _v_norm((_wpos(j_kn)[0] - p_th[0], _wpos(j_kn)[1] - p_th[1], _wpos(j_kn)[2] - p_th[2])) if j_kn else (0.0, -1.0, 0.0)
            if th_down_w == (0.0, 0.0, 0.0):
                th_down_w = (0.0, -1.0, 0.0)

            th_follow = cmds.ls(cmds.group(empty=True, name=sanitize_maya_name(f"{bare}_skLift_thighFollow_{side}"), parent=mech_grp), long=True)[0]
            cmds.xform(th_follow, ws=True, matrix=cmds.xform(j_th, q=True, ws=True, matrix=True))
            _tag_node(th_follow, owner_key, "thigh_follow")
            pc_th = cmds.parentConstraint(j_th, th_follow, name=sanitize_maya_name(f"{bare}_skLift_thighPC_{side}"), maintainOffset=False)[0]
            cmds.setAttr(f"{pc_th}.interpType", 2)
            _tag_node(pc_th, owner_key, "dg")

            p_th_probe = (p_th[0] + th_down_w[0] * R_th, p_th[1] + th_down_w[1] * R_th, p_th[2] + th_down_w[2] * R_th)
            th_probe = cmds.ls(cmds.group(empty=True, name=sanitize_maya_name(f"{bare}_skLift_thighProbe_{side}"), parent=th_follow), long=True)[0]
            cmds.xform(th_probe, ws=True, translation=p_th_probe)
            _tag_node(th_probe, owner_key, "thigh_probe")
            dm_th = _create_tagged_dg("decomposeMatrix", sanitize_maya_name(f"{bare}_skLift_thDM_{side}"), owner_key)
            cmds.connectAttr(f"{th_probe}.worldMatrix[0]", f"{dm_th}.inputMatrix", force=True)

            # Determine forward lift and outward abduction axes in j_th local Euler space
            fwd_rot_w = _v_norm(_v_cross(th_down_w, pelvis_fwd_w))
            if fwd_rot_w == (0.0, 0.0, 0.0):
                fwd_rot_w = (-1.0, 0.0, 0.0)
            fwd_ax, fwd_sign = _dominant_local_axis_sign(j_th, fwd_rot_w)

            side_out_w = _v_norm((p_th[0] - pelvis_pos[0], 0.0, p_th[2] - pelvis_pos[2]))
            if side_out_w == (0.0, 0.0, 0.0):
                side_out_w = (1.0 if side == "L" else -1.0, 0.0, 0.0)
            side_rot_w = _v_norm(_v_cross(th_down_w, side_out_w))
            side_ax, side_sign = _dominant_local_axis_sign(j_th, side_rot_w)

            rest_fwd = float(cmds.getAttr(f"{j_th}.rotate{fwd_ax}"))
            rest_side = float(cmds.getAttr(f"{j_th}.rotate{side_ax}"))

            pma_fwd = _create_tagged_dg("plusMinusAverage", sanitize_maya_name(f"{bare}_skLift_fwdSub_{side}"), owner_key)
            cmds.setAttr(f"{pma_fwd}.operation", 2)  # Subtract
            cmds.connectAttr(f"{j_th}.rotate{fwd_ax}", f"{pma_fwd}.input1D[0]", force=True)
            cmds.setAttr(f"{pma_fwd}.input1D[1]", rest_fwd)

            md_fwd = _create_tagged_dg("multiplyDivide", sanitize_maya_name(f"{bare}_skLift_fwdMD_{side}"), owner_key)
            cmds.connectAttr(f"{pma_fwd}.output1D", f"{md_fwd}.input1X", force=True)
            cmds.setAttr(f"{md_fwd}.input2X", fwd_sign * 0.85)

            pma_side = _create_tagged_dg("plusMinusAverage", sanitize_maya_name(f"{bare}_skLift_sideSub_{side}"), owner_key)
            cmds.setAttr(f"{pma_side}.operation", 2)
            cmds.connectAttr(f"{j_th}.rotate{side_ax}", f"{pma_side}.input1D[0]", force=True)
            cmds.setAttr(f"{pma_side}.input1D[1]", rest_side)

            md_side = _create_tagged_dg("multiplyDivide", sanitize_maya_name(f"{bare}_skLift_sideMD_{side}"), owner_key)
            cmds.connectAttr(f"{pma_side}.output1D", f"{md_side}.input1X", force=True)
            cmds.setAttr(f"{md_side}.input2X", side_sign * 0.85)

            clp_side = _create_tagged_dg("clamp", sanitize_maya_name(f"{bare}_skLift_sideClp_{side}"), owner_key)
            cmds.setAttr(f"{clp_side}.minR", 0.0)
            cmds.setAttr(f"{clp_side}.maxR", 180.0)
            cmds.connectAttr(f"{md_side}.outputX", f"{clp_side}.inputR", force=True)

            # Zero-cost max(fwd_lift, side_abduction) via Clamp.minR!
            clp_fwd = _create_tagged_dg("clamp", sanitize_maya_name(f"{bare}_skLift_legClp_{side}"), owner_key)
            cmds.setAttr(f"{clp_fwd}.maxR", 180.0)
            cmds.connectAttr(f"{md_fwd}.outputX", f"{clp_fwd}.inputR", force=True)
            cmds.connectAttr(f"{clp_side}.outputR", f"{clp_fwd}.minR", force=True)

            md_eff = _create_tagged_dg("multiplyDivide", sanitize_maya_name(f"{bare}_skLift_legEff_{side}"), owner_key)
            cmds.connectAttr(f"{clp_fwd}.outputR", f"{md_eff}.input1X", force=True)
            cmds.connectAttr(f"{md_global}.outputX", f"{md_eff}.input2X", force=True)

            leg_plugs[side] = (f"{dm_th}.outputTranslate", f"{md_eff}.outputX", p_th_probe)

        # Per-panel buffer insert + distance attenuation + dual-leg max
        wired_info: List[Dict[str, Any]] = []
        for idx, ch in enumerate(chains):
            fk_ctrl = ch["ctrl"]
            drv_name = sanitize_maya_name(f"{bare}_skLift_{idx:02d}_AutoLift_DRV")
            drv_grp, off_node = _insert_drv_buffer(fk_ctrl, drv_name, owner_key)

            snap_ax, snap_sign, loc_axis_vec = _compute_outward_lift_axis_local(drv_grp, ch["d_chain_w"], ch["d_out_w"])

            # Mount panelProbe above AutoLift_DRV & SDK (zero cycles, immune to ChainBend & AutoLift)
            d_out_w = ch["d_out_w"]
            p_probe = (
                pelvis_pos[0] + d_out_w[0] * R_probe,
                y_thigh,
                pelvis_pos[2] + d_out_w[2] * R_probe,
            )
            p_probe_tr = cmds.ls(cmds.group(empty=True, name=sanitize_maya_name(f"{bare}_skLift_{idx:02d}_panelProbe"), parent=off_node), long=True)[0]
            cmds.xform(p_probe_tr, ws=True, translation=p_probe)
            cmds.setAttr(f"{p_probe_tr}.visibility", 0)
            _tag_node(p_probe_tr, owner_key, "panel_probe")

            dm_p = _create_tagged_dg("decomposeMatrix", sanitize_maya_name(f"{bare}_skLift_{idx:02d}_pDM"), owner_key)
            cmds.connectAttr(f"{p_probe_tr}.worldMatrix[0]", f"{dm_p}.inputMatrix", force=True)

            clp_side_nodes: Dict[str, str] = {}
            for side in ("L", "R"):
                th_t_plug, leg_eff_plug, p_th_probe = leg_plugs[side]
                db = _create_tagged_dg("distanceBetween", sanitize_maya_name(f"{bare}_skLift_{idx:02d}_db_{side}"), owner_key)
                cmds.connectAttr(th_t_plug, f"{db}.point1", force=True)
                cmds.connectAttr(f"{dm_p}.outputTranslate", f"{db}.point2", force=True)

                d_rest = max(_dist(p_th_probe, p_probe), 1.0)
                md_ratio = _create_tagged_dg("multiplyDivide", sanitize_maya_name(f"{bare}_skLift_{idx:02d}_ratio_{side}"), owner_key)
                cmds.setAttr(f"{md_ratio}.operation", 2)  # Divide
                cmds.connectAttr(f"{db}.distance", f"{md_ratio}.input1X", force=True)
                if has_main_scale:
                    md_dr = _create_tagged_dg("multiplyDivide", sanitize_maya_name(f"{bare}_skLift_{idx:02d}_drest_{side}"), owner_key)
                    cmds.connectAttr(f"{main_ctrl}.scaleY", f"{md_dr}.input1X", force=True)
                    cmds.setAttr(f"{md_dr}.input2X", d_rest)
                    cmds.connectAttr(f"{md_dr}.outputX", f"{md_ratio}.input2X", force=True)
                else:
                    cmds.setAttr(f"{md_ratio}.input2X", d_rest)

                rv = _create_tagged_dg("remapValue", sanitize_maya_name(f"{bare}_skLift_{idx:02d}_proxRV_{side}"), owner_key)
                cmds.connectAttr(f"{md_ratio}.outputX", f"{rv}.inputValue", force=True)
                cmds.setAttr(f"{rv}.inputMin", 0.44)
                cmds.connectAttr(f"{sr_sens}.outValueX", f"{rv}.inputMax", force=True)
                cmds.setAttr(f"{rv}.outputMin", 0.0)
                cmds.setAttr(f"{rv}.outputMax", 1.0)
                cmds.setAttr(f"{rv}.value[0].value_Position", 0.0)
                cmds.setAttr(f"{rv}.value[0].value_FloatValue", 1.0)
                cmds.setAttr(f"{rv}.value[0].value_Interp", 2)
                cmds.setAttr(f"{rv}.value[1].value_Position", 1.0)
                cmds.setAttr(f"{rv}.value[1].value_FloatValue", 0.0)
                cmds.setAttr(f"{rv}.value[1].value_Interp", 2)

                md_w = _create_tagged_dg("multiplyDivide", sanitize_maya_name(f"{bare}_skLift_{idx:02d}_wMD_{side}"), owner_key)
                cmds.connectAttr(leg_eff_plug, f"{md_w}.input1X", force=True)
                cmds.connectAttr(f"{rv}.outValue", f"{md_w}.input2X", force=True)

                clp_p = _create_tagged_dg("clamp", sanitize_maya_name(f"{bare}_skLift_{idx:02d}_maxClp_{side}"), owner_key)
                cmds.setAttr(f"{clp_p}.minR", 0.0)
                cmds.setAttr(f"{clp_p}.maxR", 180.0)
                cmds.connectAttr(f"{md_w}.outputX", f"{clp_p}.inputR", force=True)
                clp_side_nodes[side] = clp_p

            # Dual-leg max (zero-cost): right output feeds left Clamp.minR -> max(L, R)!
            cmds.connectAttr(f"{clp_side_nodes['R']}.outputR", f"{clp_side_nodes['L']}.minR", force=True)
            final_angle_plug = f"{clp_side_nodes['L']}.outputR"

            if snap_ax is not None:
                if snap_sign < 0.0:
                    md_out = _create_tagged_dg("multiplyDivide", sanitize_maya_name(f"{bare}_skLift_{idx:02d}_signMD"), owner_key)
                    cmds.connectAttr(final_angle_plug, f"{md_out}.input1X", force=True)
                    cmds.setAttr(f"{md_out}.input2X", -1.0)
                    cmds.connectAttr(f"{md_out}.outputX", f"{drv_grp}.rotate{snap_ax}", force=True)
                else:
                    cmds.connectAttr(final_angle_plug, f"{drv_grp}.rotate{snap_ax}", force=True)
                axis_desc = f"{'+' if snap_sign >= 0 else '-'}{snap_ax}"
            else:
                md_out = _create_tagged_dg("multiplyDivide", sanitize_maya_name(f"{bare}_skLift_{idx:02d}_vecMD"), owner_key)
                cmds.setAttr(f"{md_out}.input2", loc_axis_vec[0], loc_axis_vec[1], loc_axis_vec[2], type="double3")
                for ax_ch in ("X", "Y", "Z"):
                    cmds.connectAttr(final_angle_plug, f"{md_out}.input1{ax_ch}", force=True)
                    cmds.connectAttr(f"{md_out}.output{ax_ch}", f"{drv_grp}.rotate{ax_ch}", force=True)
                axis_desc = f"vec({loc_axis_vec[0]:.2f},{loc_axis_vec[1]:.2f},{loc_axis_vec[2]:.2f})"

            wired_info.append({
                "index": idx,
                "ctrl": ch["name"],
                "drv_grp": _strip_ns(drv_grp),
                "drv_jnt": _strip_ns(ch["drv_jnt"]),
                "azimuth_deg": ch["azimuth_deg"],
                "lift_axis": axis_desc,
                "source_group": ch["source_group"],
            })

        return {
            "ok": True,
            "prefix": owner_key,
            "main_ctrl": main_ctrl,
            "skirt_count": len(wired_info),
            "chains": wired_info,
            "attrs_added": attrs_added,
        }
    finally:
        cmds.undoInfo(closeChunk=True)


def cleanup_skirt_auto_lift(prefix: str) -> int:
    """Cleanly remove all tagged SkirtAutoLift nodes, restoring FK_CTRL parents without residue."""
    ns, bare = _split_ns_prefix(prefix)
    owner_key = f"{ns}:{bare}" if ns else bare

    tagged_nodes: List[str] = []
    attr_holders: List[str] = []
    for n in cmds.ls(f"*.{_TAG_OWNER}", objectsOnly=True, long=True) or []:
        if not cmds.objExists(n) or _is_referenced(n):
            continue
        try:
            if cmds.getAttr(f"{n}.{_TAG_OWNER}") == owner_key:
                tagged_nodes.append(n)
        except Exception:
            continue
    for n in cmds.ls(f"*.{_TAG_ATTRS}", objectsOnly=True, long=True) or []:
        if not cmds.objExists(n) or _is_referenced(n):
            continue
        attr_holders.append(n)

    if not tagged_nodes and not attr_holders:
        return 0

    cmds.undoInfo(openChunk=True, chunkName="KK_CleanupSkirtAutoLift")
    try:
        # Step 1: restore all children of AutoLift_DRV groups back to their original parent
        for n in tagged_nodes:
            if not cmds.objExists(n):
                continue
            try:
                role = cmds.getAttr(f"{n}.{_TAG_ROLE}") if cmds.attributeQuery(_TAG_ROLE, node=n, exists=True) else ""
            except Exception:
                role = ""
            if role == "drv":
                pars = cmds.listRelatives(n, parent=True, fullPath=True) or []
                if pars:
                    orig_par = pars[0]
                    for ch in cmds.listRelatives(n, children=True, type="transform", fullPath=True) or []:
                        if _is_referenced(ch):
                            continue
                        t_loc = cmds.getAttr(f"{ch}.translate")[0]
                        r_loc = cmds.getAttr(f"{ch}.rotate")[0]
                        ch_new = cmds.ls(cmds.parent(ch, orig_par)[0], long=True)[0]
                        cmds.setAttr(f"{ch_new}.translate", *t_loc, type="double3")
                        cmds.setAttr(f"{ch_new}.rotate", *r_loc, type="double3")

        # Step 2: delete tagged DG nodes first, then DAG nodes (deepest first)
        dg_nodes = [n for n in tagged_nodes if cmds.objExists(n) and "dagNode" not in (cmds.nodeType(n, inherited=True) or [])]
        dag_nodes = [n for n in tagged_nodes if cmds.objExists(n) and "dagNode" in (cmds.nodeType(n, inherited=True) or [])]
        dag_nodes.sort(key=lambda p: p.count("|"), reverse=True)

        removed = 0
        for n in dg_nodes + dag_nodes:
            if cmds.objExists(n) and not _is_referenced(n):
                try:
                    cmds.delete(n)
                    removed += 1
                except Exception:
                    pass

        # Step 3: remove freshly added SkirtAutoLift attributes on main_ctrl (if empty/matching owner)
        for holder in attr_holders:
            if not cmds.objExists(holder) or _is_referenced(holder):
                continue
            root_match = _find_root_group(prefix)
            if root_match and not (holder == root_match or holder.startswith(root_match + "|")):
                continue
            try:
                raw = str(cmds.getAttr(f"{holder}.{_TAG_ATTRS}") or "")
                for ln in [s for s in raw.split(",") if s]:
                    if cmds.attributeQuery(ln, node=holder, exists=True):
                        cmds.deleteAttr(holder, attribute=ln)
                cmds.deleteAttr(holder, attribute=_TAG_ATTRS)
                if cmds.attributeQuery(_TAG_OWNER, node=holder, exists=True) and not cmds.getAttr(f"{holder}.{_TAG_OWNER}"):
                    cmds.deleteAttr(holder, attribute=_TAG_OWNER)
            except Exception:
                pass

        return removed
    finally:
        cmds.undoInfo(closeChunk=True)
