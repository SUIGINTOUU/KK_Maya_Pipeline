"""Pure keyframe spring-damper overlap/follow-through baker onto a dedicated animLayer (60fps, non-destructive).

Drives secondary motion from each controller's **world-space motion** (parent/world angular rotation
plus linear translational acceleration projected onto local rotation axes), so chains follow through
and overshoot naturally even when the animator only keys the head, chest, or hips and leaves hair/
skirt/ribbon FK controllers completely unkeyed.
"""
from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

import maya.api.OpenMaya as om2
import maya.cmds as cmds
import numpy as np


def _order_chain_by_depth(ctrls: List[str]) -> List[Tuple[str, int]]:
    """Order controls top-down by ancestor depth within the provided list."""
    fp_list = [cmds.ls(c, long=True)[0] for c in ctrls if c and cmds.objExists(c)]
    fp_set = set(fp_list)
    out: List[Tuple[str, int]] = []
    for fp in fp_list:
        depth = 0
        cur = fp
        while cur:
            pars = cmds.listRelatives(cur, parent=True, fullPath=True) or []
            if not pars:
                break
            cur = pars[0]
            if cur in fp_set:
                depth += 1
        out.append((fp, depth))
    out.sort(key=lambda item: (item[1], item[0]))
    return out


def _spring_damper_follow_vec(
    targets: np.ndarray,
    lag_frames: float,
    overshoot: float,
) -> np.ndarray:
    """Integrate a second-order spring-damper tracking an (N, D) trajectory."""
    n = targets.shape[0]
    if n < 3:
        return targets.copy()

    lag = max(0.5, float(lag_frames))
    omega = 1.5707963 / lag
    ov = max(0.0, min(1.0, float(overshoot)))
    zeta = max(0.22, 1.0 - 0.72 * ov)

    pos = targets[0].astype(np.float64).copy()
    vel = np.zeros_like(pos)
    out = np.empty_like(targets, dtype=np.float64)
    out[0] = pos
    substeps = 4
    h = 1.0 / float(substeps)
    om2_val = omega * omega
    c_damp = 2.0 * zeta * omega
    for i in range(1, n):
        t1 = targets[i]
        t0 = targets[i - 1]
        dt_seg = t1 - t0
        for s in range(1, substeps + 1):
            t_cur = t0 + dt_seg * (float(s) / float(substeps))
            acc = om2_val * (t_cur - pos) - c_damp * vel
            vel += acc * h
            pos += vel * h
        out[i] = pos
    return out


def _spring_damper_impulse(
    drive: np.ndarray,
    lag_frames: float,
    overshoot: float,
) -> np.ndarray:
    """Integrate a damped harmonic oscillator excited by an external (N, 3) torque signal."""
    n = drive.shape[0]
    if n < 3:
        return np.zeros_like(drive, dtype=np.float64)

    lag = max(0.5, float(lag_frames))
    omega = 1.5707963 / lag
    ov = max(0.0, min(1.0, float(overshoot)))
    zeta = max(0.22, 1.0 - 0.72 * ov)

    pos = np.zeros(3, dtype=np.float64)
    vel = np.zeros(3, dtype=np.float64)
    out = np.zeros_like(drive, dtype=np.float64)
    substeps = 4
    h = 1.0 / float(substeps)
    om2_val = omega * omega
    c_damp = 2.0 * zeta * omega
    for i in range(1, n):
        d1 = drive[i]
        d0 = drive[i - 1]
        dd = d1 - d0
        for s in range(1, substeps + 1):
            d_cur = d0 + dd * (float(s) / float(substeps))
            acc = d_cur - om2_val * pos - c_damp * vel
            vel += acc * h
            pos += vel * h
        out[i] = pos
    return out


def _quat_to_rotvec_series(quats: List[om2.MQuaternion]) -> np.ndarray:
    """Unwrap world quaternions into a continuous (N, 3) cumulative rotation-vector curve (rad)."""
    n = len(quats)
    vecs = np.zeros((n, 3), dtype=np.float64)
    if n == 0:
        return vecs
    q_prev = om2.MQuaternion(quats[0]).normal()
    # Store relative cumulative tangent steps so multi-axis swings never suffer Euler flips
    q_ref_inv = q_prev.inverse()
    cur_vec = np.zeros(3, dtype=np.float64)
    for i in range(1, n):
        qi = om2.MQuaternion(quats[i]).normal()
        if q_prev.x * qi.x + q_prev.y * qi.y + q_prev.z * qi.z + q_prev.w * qi.w < 0.0:
            qi = om2.MQuaternion(-qi.x, -qi.y, -qi.z, -qi.w)
        # Incremental world rotation in initial reference frame: dQ = q_prev^-1 * qi (small step)
        dq = (qi * q_prev.inverse()).normal()
        w = max(-1.0, min(1.0, float(dq.w)))
        ang = 2.0 * math.acos(w)
        s = math.sqrt(max(0.0, 1.0 - w * w))
        if s > 1e-8 and ang > 1e-9:
            step = np.array([dq.x / s, dq.y / s, dq.z / s], dtype=np.float64) * ang
        else:
            step = np.zeros(3, dtype=np.float64)
        cur_vec = cur_vec + step
        vecs[i] = cur_vec
        q_prev = qi
    return vecs


def _rotvec_to_quat(v: np.ndarray) -> om2.MQuaternion:
    ang = float(np.linalg.norm(v))
    if ang < 1e-9:
        return om2.MQuaternion()
    axis = v / ang
    half = 0.5 * ang
    s = math.sin(half)
    return om2.MQuaternion(float(axis[0] * s), float(axis[1] * s), float(axis[2] * s), math.cos(half))


def _infer_bone_axis_local(fp: str) -> Tuple[np.ndarray, float]:
    """Estimate local hang direction & segment length (cm) from child transform or default -Y."""
    children = cmds.listRelatives(fp, children=True, type="transform", fullPath=True) or []
    best_v = None
    best_len = 0.0
    for ch in children:
        if ch.split("|")[-1].endswith(("_OFF", "_SDK", "_GRP")):
            sub = cmds.listRelatives(ch, children=True, type="transform", fullPath=True) or []
            if sub:
                ch = sub[0]
        try:
            t_loc = cmds.xform(ch, q=True, os=True, translation=True)
            v = np.array([float(t_loc[0]), float(t_loc[1]), float(t_loc[2])], dtype=np.float64)
            ln = float(np.linalg.norm(v))
            if ln > best_len and ln > 0.2:
                best_len = ln
                best_v = v / ln
        except Exception:
            pass
    if best_v is not None:
        return best_v, max(2.0, min(40.0, best_len))
    return np.array([0.0, -1.0, 0.0], dtype=np.float64), 10.0


def _ensure_anim_layer(layer_name: str, attrs: List[str]) -> str:
    if not cmds.objExists(layer_name) or cmds.nodeType(layer_name) != "animLayer":
        lyr = cmds.animLayer(layer_name, override=False, addSelectedObjects=False)
        try:
            # Component-additive Euler rotation accumulation for clean predictable deltas
            cmds.setAttr(f"{lyr}.rotationAccumulationMode", 0)
        except Exception:
            pass
    else:
        lyr = layer_name
    for full_attr in attrs:
        try:
            cmds.animLayer(lyr, edit=True, attribute=full_attr)
        except Exception:
            pass
    try:
        cmds.animLayer(lyr, edit=True, mute=False, weight=1.0)
    except Exception:
        pass
    return lyr


def _closest_euler_deg(
    q_local: om2.MQuaternion,
    rotate_order: int,
    ref_deg: np.ndarray,
) -> np.ndarray:
    eu = om2.MQuaternion(q_local).asEulerRotation()
    eu.reorderIt(int(rotate_order))
    ref_eu = om2.MEulerRotation(
        math.radians(float(ref_deg[0])),
        math.radians(float(ref_deg[1])),
        math.radians(float(ref_deg[2])),
        int(rotate_order),
    )
    eu.setToClosestSolution(ref_eu)
    return np.array([math.degrees(eu.x), math.degrees(eu.y), math.degrees(eu.z)], dtype=np.float64)


def _world_rotation_quat(m_world: List[float]) -> om2.MQuaternion:
    tm = om2.MTransformationMatrix(om2.MMatrix(m_world))
    return tm.rotation(asQuaternion=True).normal()


def _parent_world_matrix(fp: str) -> om2.MMatrix:
    pars = cmds.listRelatives(fp, parent=True, fullPath=True) or []
    if pars and cmds.objExists(pars[0]):
        return om2.MMatrix(cmds.xform(pars[0], q=True, ws=True, matrix=True))
    return om2.MMatrix()


def bake_overlap_chain(
    ctrls: Optional[List[str]] = None,
    lag_frames: float = 3.0,
    overshoot: float = 0.35,
    amplitude: float = 1.0,
    start_frame: Optional[float] = None,
    end_frame: Optional[float] = None,
    layer_name: str = "KK_Overlap_Layer",
) -> dict:
    """Bake world-inertia spring-damper follow-through & overshoot deltas onto a non-destructive animLayer.

    Samples each controller's world rotation (including ancestor head/chest/hip motion) and world-space
    linear acceleration projected onto local rotation axes, layered on top of any existing local animation.
    Returns summary dict: {ok, layer, ctrls, range, keyed_attrs, driver_mode}.
    """
    if ctrls is None:
        ctrls = cmds.ls(selection=True, type="transform", long=True) or []
    ordered = _order_chain_by_depth(ctrls)
    if not ordered:
        raise RuntimeError("请先选中需要烘焙惯性甩动的 FK 控制器链！")

    if start_frame is None:
        start_frame = float(cmds.playbackOptions(q=True, minTime=True))
    if end_frame is None:
        end_frame = float(cmds.playbackOptions(q=True, maxTime=True))
    sf = int(round(min(start_frame, end_frame)))
    ef = int(round(max(start_frame, end_frame)))
    if ef - sf < 2:
        raise RuntimeError(f"帧范围过短（{sf}..{ef}），至少需要 3 帧。")

    orig_t = cmds.currentTime(q=True)
    frames = list(range(sf, ef + 1))
    n_f = len(frames)

    meta: Dict[str, dict] = {}
    all_attrs: List[str] = []
    for fp, depth in ordered:
        rot_attrs = [
            a for a in ("rotateX", "rotateY", "rotateZ")
            if cmds.attributeQuery(a, node=fp, exists=True)
            and cmds.getAttr(f"{fp}.{a}", keyable=True)
            and not cmds.getAttr(f"{fp}.{a}", lock=True)
        ]
        if not rot_attrs:
            continue
        u_loc, seg_len = _infer_bone_axis_local(fp)
        ro = int(cmds.getAttr(f"{fp}.rotateOrder")) if cmds.attributeQuery("rotateOrder", node=fp, exists=True) else 0
        meta[fp] = {
            "depth": depth,
            "rot_attrs": rot_attrs,
            "rotate_order": ro,
            "u_local": u_loc,
            "seg_len": seg_len,
            "base_euler": np.zeros((n_f, 3), dtype=np.float64),
            "world_pos": np.zeros((n_f, 3), dtype=np.float64),
            "world_quats": [],
            "parent_quats": [],
        }
        for a in rot_attrs:
            all_attrs.append(f"{fp}.{a}")

    if not all_attrs:
        raise RuntimeError("选中控制器没有可 K 帧的旋转通道。")

    # Mute target layer while sampling base motion so re-baking is 100% idempotent
    had_layer = cmds.objExists(layer_name) and cmds.nodeType(layer_name) == "animLayer"
    if had_layer:
        try:
            cmds.animLayer(layer_name, edit=True, mute=True)
        except Exception:
            pass

    try:
        for fi, t in enumerate(frames):
            cmds.currentTime(t, edit=True)
            for fp, md in meta.items():
                m_w = list(cmds.xform(fp, q=True, ws=True, matrix=True))
                m_p = _parent_world_matrix(fp)
                md["base_euler"][fi] = (
                    float(cmds.getAttr(f"{fp}.rotateX")),
                    float(cmds.getAttr(f"{fp}.rotateY")),
                    float(cmds.getAttr(f"{fp}.rotateZ")),
                )
                md["world_pos"][fi] = (float(m_w[12]), float(m_w[13]), float(m_w[14]))
                md["world_quats"].append(_world_rotation_quat(m_w))
                md["parent_quats"].append(_world_rotation_quat(list(m_p)))

        cmds.undoInfo(openChunk=True, chunkName="KK_BakeOverlapChain")
        try:
            lyr = _ensure_anim_layer(layer_name, all_attrs)
            keyed_attrs = 0
            n_ctrls = len(meta)
            axis_idx_map = {"rotateX": 0, "rotateY": 1, "rotateZ": 2}
            depth_prev_lag_vec: Dict[int, np.ndarray] = {}

            # Process top-down so child bones receive incremental follow-through rather than excessive stacking
            for fp, depth in ordered:
                md = meta.get(fp)
                if not md:
                    continue
                eff_lag = float(lag_frames) * (1.0 + 0.45 * float(depth))
                eff_amp = float(amplitude) * (1.0 if n_ctrls == 1 else (0.72 + 0.08 * min(depth, 3)))

                # 1) World rotational lag (captures head/chest/hip turning EVEN if ctrl itself has zero local keys!)
                rv_target = _quat_to_rotvec_series(md["world_quats"])
                rv_follow = _spring_damper_follow_vec(rv_target, eff_lag, overshoot)
                rv_delta = (rv_follow - rv_target) * eff_amp
                # If an ancestor in the same selection already carries lag, subtract part of its lag so chains don't over-whip
                if depth > 0 and (depth - 1) in depth_prev_lag_vec:
                    rv_delta = rv_delta - 0.55 * depth_prev_lag_vec[depth - 1]
                depth_prev_lag_vec[depth] = (rv_follow - rv_target) * eff_amp

                # 2) World linear acceleration projected onto local rotation axes (captures bobbing / walking / swaying)
                w_pos = md["world_pos"]
                vel_w = np.gradient(w_pos, axis=0)
                acc_w = np.gradient(vel_w, axis=0)
                # Clamp extreme teleport spikes (> 80 cm/frame^2)
                acc_norm = np.linalg.norm(acc_w, axis=1, keepdims=True)
                scale_clamp = np.minimum(1.0, 80.0 / np.maximum(acc_norm, 1e-6))
                acc_w = acc_w * scale_clamp

                u_loc = md["u_local"]
                torque_lin = np.zeros((n_f, 3), dtype=np.float64)
                # D'Alembert inertial torque tau = u x (-a_loc) / seg_len (rad/frame^2)
                inv_len = 1.0 / max(2.0, md["seg_len"])
                for fi in range(n_f):
                    q_w_inv = md["world_quats"][fi].inverse()
                    a_vec = om2.MVector(-float(acc_w[fi, 0]), -float(acc_w[fi, 1]), -float(acc_w[fi, 2]))
                    a_loc_mv = a_vec.rotateBy(q_w_inv)
                    a_loc = np.array([a_loc_mv.x, a_loc_mv.y, a_loc_mv.z], dtype=np.float64)
                    torque_lin[fi] = np.cross(u_loc, a_loc) * (inv_len * 0.45 * float(amplitude))
                lin_ang_rad = _spring_damper_impulse(torque_lin, eff_lag, overshoot)

                # Combine rotational world-lag & linear inertia into local Euler deltas
                deltas_deg = np.zeros((n_f, 3), dtype=np.float64)
                ro = md["rotate_order"]
                q_w0 = md["world_quats"][0]
                for fi in range(n_f):
                    base_e = md["base_euler"][fi]
                    q_base_w = md["world_quats"][fi]
                    # Apply world-space lag delta onto un-delayed world rotation
                    q_lag_w = _rotvec_to_quat(rv_delta[fi])
                    q_desired_w = (q_lag_w * q_base_w).normal()
                    # Row-vector Maya convention: R_local_new * R_parent = R_desired_w
                    q_p_inv = md["parent_quats"][fi].inverse()
                    q_loc_rot = (q_desired_w * q_p_inv).normal()
                    # Apply local linear inertia swing around local axes
                    q_lin = _rotvec_to_quat(lin_ang_rad[fi])
                    q_loc_final = (q_lin * q_loc_rot).normal()
                    # Unwrap Euler close to base local Euler so deltas stay smooth and zero at rest
                    new_e = _closest_euler_deg(q_loc_final, ro, base_e)
                    deltas_deg[fi] = np.clip(new_e - base_e, -55.0, 55.0)
                    # Guard unused initial ref
                    _ = q_w0

                for a in md["rot_attrs"]:
                    ai = axis_idx_map[a]
                    vals = deltas_deg[:, ai]
                    if float(np.max(np.abs(vals))) < 1e-3:
                        continue
                    for fi, t in enumerate(frames):
                        cmds.setKeyframe(
                            fp,
                            attribute=a,
                            time=t,
                            value=float(vals[fi]),
                            animLayer=lyr,
                        )
                    keyed_attrs += 1

            return {
                "ok": True,
                "layer": lyr,
                "ctrls": [fp.split("|")[-1] for fp, _ in ordered],
                "range": [sf, ef],
                "keyed_attrs": keyed_attrs,
                "driver_mode": "world_inertia",
            }
        finally:
            cmds.undoInfo(closeChunk=True)
    finally:
        cmds.currentTime(orig_t, edit=True)


def clear_overlap_layer(layer_name: str = "KK_Overlap_Layer") -> bool:
    """Delete the dedicated overlap animLayer cleanly without disturbing base animation."""
    if not layer_name or not cmds.objExists(layer_name) or cmds.nodeType(layer_name) != "animLayer":
        return False
    cmds.undoInfo(openChunk=True, chunkName="KK_ClearOverlapLayer")
    try:
        cmds.delete(layer_name)
        return True
    finally:
        cmds.undoInfo(closeChunk=True)
