"""Adaptive Pelvis-Aligned Internal Canal, Dynamic o_body Cutout & Procedural PBR Tri-Map Rig."""
from __future__ import annotations

import ctypes
import math
import os
import struct
import tempfile
import zlib
from collections import deque
from typing import Any, Dict, List, Optional, Tuple

import maya.api.OpenMaya as om2
import maya.api.OpenMayaAnim as oma2
import maya.cmds as cmds
import numpy as np

from .materials import sanitize_maya_name
from .rig_sizing import measure_character_metrics


def _clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, float(val)))


def _smoothstep(edge0: float, edge1: float, x: np.ndarray | float) -> np.ndarray | float:
    t = np.clip((x - edge0) / max(1e-6, edge1 - edge0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _restore_body_shader_connections(prefix: str) -> None:
    """Restore original `cf_m_body.opacity` and `emissionColor` plugs before deleting cutout nodes."""
    for shd in cmds.ls(type="standardSurface") or []:
        if not shd.startswith(f"{prefix}_"):
            continue
        # Restore opacity if driven by our BodyCutOpBC or CutFactorBC
        op_conns = cmds.listConnections(f"{shd}.opacity", s=True, d=False, plugs=True) or []
        if op_conns:
            src_node = op_conns[0].split(".")[0]
            if src_node.startswith(f"{prefix}_Canal_BodyCutOpBC"):
                mul_conns = cmds.listConnections(f"{src_node}.color1", s=True, d=False, plugs=False) or []
                orig_op = None
                if mul_conns:
                    c_in = cmds.listConnections(f"{mul_conns[0]}.input1", s=True, d=False, plugs=True) or []
                    if c_in:
                        orig_op = c_in[0]
                try:
                    cmds.disconnectAttr(op_conns[0], f"{shd}.opacity")
                except Exception:
                    pass
                if orig_op and cmds.objExists(orig_op.split(".")[0]):
                    try:
                        cmds.connectAttr(orig_op, f"{shd}.opacity", force=True)
                    except Exception:
                        pass
            elif src_node.startswith(f"{prefix}_Canal_CutFactorBC"):
                try:
                    cmds.disconnectAttr(op_conns[0], f"{shd}.opacity")
                    cmds.setAttr(f"{shd}.opacity", 1.0, 1.0, 1.0, type="double3")
                except Exception:
                    pass

        # Restore emissionColor if driven by our BodyCutEmMul
        em_conns = cmds.listConnections(f"{shd}.emissionColor", s=True, d=False, plugs=True) or []
        if em_conns:
            src_node = em_conns[0].split(".")[0]
            if src_node.startswith(f"{prefix}_Canal_BodyCutEmMul"):
                c_in = cmds.listConnections(f"{src_node}.input1", s=True, d=False, plugs=True) or []
                orig_em = c_in[0] if c_in else None
                try:
                    cmds.disconnectAttr(em_conns[0], f"{shd}.emissionColor")
                except Exception:
                    pass
                if orig_em and cmds.objExists(orig_em.split(".")[0]):
                    try:
                        cmds.connectAttr(orig_em, f"{shd}.emissionColor", force=True)
                    except Exception:
                        pass


def _cleanup_previous_canal(prefix: str) -> None:
    """Losslessly restore body shaders and delete any existing `{prefix}_Canal_*` DAG/DG nodes."""
    # LIFO unwrap rear anus canal cutout BEFORE restoring front canal cutout
    try:
        from .anus_canal_builder import cleanup_previous_anus_canal
        cleanup_previous_anus_canal(prefix)
    except Exception as exc:
        print(f"[KK_Maya] Anus canal cleanup skipped: {exc}")
    _restore_body_shader_connections(prefix)

    for geo_hit in cmds.ls(f"{prefix}_Canal_Geo", long=True) or []:
        if cmds.objExists(geo_hit):
            try:
                cmds.delete(geo_hit)
            except Exception:
                pass
    grp_name = f"{prefix}_Canal_GRP"
    if cmds.objExists(grp_name):
        try:
            cmds.delete(grp_name)
        except Exception:
            pass

    suffixes = [
        "Mat", "Mat_SG", "Albedo_file", "Albedo_p2d", "Normal_file", "Normal_p2d",
        "Normal_b2d", "Rough_file", "Rough_p2d", "SweatSR", "RoughSweatMD",
        "EmitFill", "ColorRamp", "SC", "PC", "ScaleC",
        "CutMask_file", "CutMask_p2d", "CutUVSI", "CutUVSub", "CutUVNorm",
        "CutUVSq", "CutUVRadSum", "CutUVSR", "CutUVClp", "CutFactorBC", "CutOpenSum", "CutOpenClp",
        "CutOpenSR", "CutAutoGate", "CutAlwaysGate", "CutEffSum", "CutEffClp",
        "GlowSR", "GlowMD", "PulseSecMD", "PulseFreqMD", "PulseRadMD", "PulseAmpMD", "PulseEnMD", "PulseGainMD",
        "VaginaOpenNormMD", "Tongdao_KaiheNormMD", "Open_AllNormMD", "Entrance_OpenNormMD",
    ]
    for i in range(6):
        suffixes.extend([
            f"Sum_{i:02d}", f"DB_{i:02d}", f"SR_{i:02d}", f"AutoMD_{i:02d}",
            f"Clp_{i:02d}", f"ScMD_{i:02d}", f"ScPMA_{i:02d}",
            f"PulseAdd_{i:02d}", f"PulseSin_{i:02d}", f"PulseOut_{i:02d}", f"PulseGain_{i:02d}",
        ])
    for sfx in suffixes:
        node = f"{prefix}_Canal_{sfx}"
        if cmds.objExists(node):
            try:
                cmds.delete(node)
            except Exception:
                pass
    for pat in (f"{prefix}_Canal_BodyCut*",):
        for n in cmds.ls(pat) or []:
            if cmds.objExists(n):
                try:
                    cmds.delete(n)
                except Exception:
                    pass


def _find_upstream_main_tex(shd: str) -> str:
    """BFS upstream from `shd.baseColor` to locate the primary body `_MainTex` file path."""
    if not cmds.attributeQuery("baseColor", node=shd, exists=True):
        return ""
    skip_kw = ("nipple", "underhair", "linemask", "ot3", "alpha", "blush", "eyeshadow")
    visited = set()
    q = deque([(f"{shd}.baseColor", 0)])
    while q:
        plug, depth = q.popleft()
        if depth > 8:
            continue
        conns = cmds.listConnections(plug, s=True, d=False, plugs=False) or []
        for src in conns:
            if src in visited:
                continue
            visited.add(src)
            ntype = cmds.nodeType(src)
            if ntype == "file":
                low = src.lower()
                if any(k in low for k in skip_kw):
                    continue
                if cmds.attributeQuery("fileTextureName", node=src, exists=True):
                    fpath = str(cmds.getAttr(f"{src}.fileTextureName") or "").strip()
                    if fpath and os.path.isfile(fpath):
                        return fpath
            for attr in ("input", "input1", "input2", "color1", "color2"):
                if cmds.attributeQuery(attr, node=src, exists=True):
                    q.append((f"{src}.{attr}", depth + 1))
    return ""


def _sample_body_skin_rgb(body_shaders: Optional[List[str]]) -> Tuple[float, float, float]:
    """Sample character's actual body skin RGB from `_MainTex` or shader, fallback warm anime skin."""
    default_rgb = (0.95, 0.80, 0.74)
    for shd in body_shaders or []:
        if not shd or not cmds.objExists(shd):
            continue
        tex_path = _find_upstream_main_tex(shd)
        if tex_path:
            try:
                img = om2.MImage()
                img.readFromFile(tex_path)
                w, h = img.getSize()
                if w > 0 and h > 0:
                    buf = (ctypes.c_ubyte * (w * h * 4)).from_address(int(img.pixels()))
                    arr = np.ctypeslib.as_array(buf).reshape(h, w, 4)
                    # Prefer actual slit-interior crease shade first so entrance color blends seamlessly with o_body shadow
                    for u, v_raw, mult in (
                        (0.156, 0.542, 0.90),
                        (0.156, 0.556, 0.88),
                        (0.155, 0.61, 0.78),
                        (0.25, 0.70, 0.78),
                    ):
                        for v in (v_raw, 1.0 - v_raw):
                            px = int(_clamp(u * w, 8, max(8, w - 9)))
                            py = int(_clamp(v * h, 8, max(8, h - 9)))
                            patch = arr[py - 8:py + 8, px - 8:px + 8]
                            alpha_mean = float(patch[:, :, 3].mean()) / 255.0
                            rgb_mean = patch[:, :, :3].mean(axis=(0, 1)) / 255.0
                            if alpha_mean > 0.5 and float(rgb_mean.sum()) > 0.35:
                                return (
                                    _clamp(rgb_mean[0] * mult * 1.02, 0.20, 0.92),
                                    _clamp(rgb_mean[1] * mult * 0.90, 0.16, 0.78),
                                    _clamp(rgb_mean[2] * mult * 0.92, 0.16, 0.76),
                                )
            except Exception:
                pass
        try:
            if not (cmds.listConnections(f"{shd}.baseColor", s=True, d=False) or []):
                col = cmds.getAttr(f"{shd}.baseColor")[0]
                if sum(col) > 0.25:
                    return (_clamp(col[0], 0.25, 1.0), _clamp(col[1], 0.25, 1.0), _clamp(col[2], 0.25, 1.0))
        except Exception:
            pass
    return default_rgb


def _write_png_rgb(path: str, rgb_u8: np.ndarray) -> None:
    """Write an 8-bit RGB NumPy array (H, W, 3) to PNG using stdlib zlib/struct."""
    h, w, _ = rgb_u8.shape
    raw = b"".join(b"\x00" + np.ascontiguousarray(rgb_u8[y]).tobytes() for y in range(h))

    def _chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", zlib.compress(raw, 6)) + _chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(png)


def _ensure_canal_textures(prefix: str, skin_rgb: Tuple[float, float, float]) -> Dict[str, str]:
    """Generate 512x512 seamless-in-U organic Albedo, Normal, and Roughness PNGs."""
    try:
        base_cache = os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()
        tex_dir = os.path.join(base_cache, "KK_Maya_Pipeline", "canal_textures", sanitize_maya_name(prefix))
        os.makedirs(tex_dir, exist_ok=True)

        albedo_p = os.path.join(tex_dir, f"{prefix}_canal_albedo.png")
        normal_p = os.path.join(tex_dir, f"{prefix}_canal_normal.png")
        rough_p = os.path.join(tex_dir, f"{prefix}_canal_roughness.png")

        res = 512
        u = np.linspace(0.0, 1.0, res, endpoint=False, dtype=np.float32)[None, :]
        # PNG row 0 is top (Maya UV v=1.0 deep fundus), bottom row is v=0.0 (entrance)
        v = np.linspace(1.0, 0.0, res, dtype=np.float32)[:, None]
        phi = 2.0 * math.pi * u

        # Non-uniform organic mucosal rugae height field H(u, v)
        env = _smoothstep(0.03, 0.14, v) * (1.0 - 0.65 * _smoothstep(0.86, 1.0, v))
        v_warp = v + 0.022 * np.sin(2.0 * phi + 0.6) + 0.014 * np.cos(5.0 * phi - 0.8) + 0.018 * np.sin(2.0 * math.pi * 2.5 * v)
        fold_a = np.sin(2.0 * math.pi * 7.5 * v_warp + 0.4 * np.cos(3.0 * phi))
        fold_b = 0.52 * np.sin(2.0 * math.pi * 14.0 * v_warp - 0.35 * np.sin(4.0 * phi))
        fold_c = 0.25 * np.sin(2.0 * math.pi * 24.0 * (v_warp + 0.008 * np.sin(6.0 * phi)))
        long_cols = 0.32 * np.cos(4.0 * phi + 0.3) + 0.18 * np.cos(7.0 * phi - 0.5)
        height = env * (0.48 * fold_a + 0.28 * fold_b + 0.14 * fold_c + 0.26 * long_cols)

        # 1. Albedo: 5-stop slit-shaded skin -> soft dusty rose -> rosy mucosa -> crimson -> deep fundus
        sr, sg, sb = skin_rgb
        stops = np.array([0.00, 0.16, 0.36, 0.66, 1.00], dtype=np.float32)
        cols = np.array([
            [sr, sg, sb],
            [_clamp(sr * 0.92, 0.0, 1.0), _clamp(sg * 0.72, 0.0, 1.0), _clamp(sb * 0.74, 0.0, 1.0)],
            [0.84, 0.38, 0.43],
            [0.70, 0.23, 0.28],
            [0.44, 0.11, 0.16],
        ], dtype=np.float32)
        albedo = np.zeros((res, res, 3), dtype=np.float32)
        for ch in range(3):
            albedo[:, :, ch] = np.interp(v[:, 0], stops, cols[:, ch])[:, None]
        # Subtle fleshy ridge warmth & crevice AO
        ridge_warm = np.clip(1.0 + 0.10 * height, 0.80, 1.16)[:, :, None]
        albedo = np.clip(albedo * ridge_warm, 0.0, 1.0)
        _write_png_rgb(albedo_p, (albedo * 255.0).astype(np.uint8))

        # 2. Tangent-space Normal (OpenGL +Y = +V)
        dh_du = (np.roll(height, -1, axis=1) - np.roll(height, 1, axis=1)) * (res * 0.5)
        dh_dv = -(np.roll(height, -1, axis=0) - np.roll(height, 1, axis=0)) * (res * 0.5)
        dh_dv[0, :] = 0.0
        dh_dv[-1, :] = 0.0
        strength = 0.036
        nx = -dh_du * strength
        ny = -dh_dv * strength
        nz = np.ones_like(nx)
        inv_len = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz + 1e-8)
        nrm = np.stack([nx * inv_len, ny * inv_len, nz * inv_len], axis=-1)
        nrm_u8 = np.clip((nrm * 0.5 + 0.5) * 255.0, 0.0, 255.0).astype(np.uint8)
        _write_png_rgb(normal_p, nrm_u8)

        # 3. Roughness: dry-velvet entrance (0.44) -> moist interior (0.11)
        r_stops = np.array([0.00, 0.22, 0.58, 1.00], dtype=np.float32)
        r_vals = np.array([0.44, 0.23, 0.14, 0.11], dtype=np.float32)
        rough = np.interp(v[:, 0], r_stops, r_vals)[:, None] - 0.035 * height
        rough = np.clip(rough, 0.07, 0.55)
        rough_rgb = np.repeat((rough * 255.0).astype(np.uint8)[:, :, None], 3, axis=2)
        _write_png_rgb(rough_p, rough_rgb)

        return {"albedo": albedo_p, "normal": normal_p, "roughness": rough_p}
    except Exception:
        return {}


def _find_bone(bmap: Dict[str, str], *names: str) -> Optional[str]:
    for n in names:
        j = bmap.get(n)
        if j and cmds.objExists(j):
            return j
    return None


def _ws_pos(node: str) -> Tuple[float, float, float]:
    p = cmds.xform(node, q=True, ws=True, translation=True)
    return (float(p[0]), float(p[1]), float(p[2]))


def _get_body_mesh_shape(geo_group: Optional[str]) -> Optional[str]:
    if not geo_group or not cmds.objExists(geo_group):
        return None
    for shp in cmds.listRelatives(geo_group, allDescendents=True, type="mesh", fullPath=True) or []:
        if cmds.getAttr(f"{shp}.intermediateObject"):
            continue
        par = cmds.listRelatives(shp, parent=True, fullPath=True)
        if par and "o_body" in par[0].split("|")[-1].lower():
            return shp
    return None


def _sample_body_mesh_world_pts(geo_group: Optional[str]) -> Optional[np.ndarray]:
    shp = _get_body_mesh_shape(geo_group)
    if not shp:
        return None
    try:
        sel = om2.MSelectionList()
        sel.add(shp)
        fn = om2.MFnMesh(sel.getDagPath(0))
        pts = fn.getPoints(om2.MSpace.kWorld)
        if pts:
            return np.array([[p.x, p.y, p.z] for p in pts], dtype=np.float64)
    except Exception:
        pass
    return None


def _get_mesh_uvs(fn: om2.MFnMesh, n_pts: int) -> np.ndarray:
    us, vs = fn.getUVs("map1")
    if len(us) == n_pts:
        return np.column_stack([us, vs]).astype(np.float64)
    _, uv_ids = fn.getAssignedUVs("map1")
    _, v_ids = fn.getVertices()
    uvs = np.zeros((n_pts, 2), dtype=np.float64)
    seen_v = np.zeros(n_pts, dtype=bool)
    for vi, uvi in zip(v_ids, uv_ids):
        if not seen_v[vi] and 0 <= uvi < len(us):
            uvs[vi] = (us[uvi], vs[uvi])
            seen_v[vi] = True
    return uvs


def _detect_vagina_bs_info(geo_group: Optional[str], hs: float) -> Optional[Dict[str, Any]]:
    """Read active `vagina.open` BlendShape deltas directly from DG without altering scene weights."""
    shp = _get_body_mesh_shape(geo_group)
    if not shp:
        return None
    try:
        bs_nodes = cmds.ls(cmds.listHistory(shp, pdo=True) or [], type="blendShape") or []
        if not bs_nodes:
            return None
        sel = om2.MSelectionList()
        sel.add(shp)
        fn = om2.MFnMesh(sel.getDagPath(0))
        mpts = fn.getPoints(om2.MSpace.kWorld)
        pts = np.array([[p.x, p.y, p.z] for p in mpts], dtype=np.float64)
        n_pts = len(pts)

        # Also pull rest positions from original/base shape when present so deformed poses don't skew center
        orig_shps = [
            s for s in (cmds.listRelatives(cmds.listRelatives(shp, parent=True, fullPath=True)[0], shapes=True, fullPath=True) or [])
            if cmds.getAttr(f"{s}.intermediateObject")
        ]
        if orig_shps:
            sel_o = om2.MSelectionList()
            sel_o.add(orig_shps[0])
            opts = om2.MFnMesh(sel_o.getDagPath(0)).getPoints(om2.MSpace.kWorld)
            if len(opts) == n_pts:
                pts = np.array([[p.x, p.y, p.z] for p in opts], dtype=np.float64)

        kw = ("vagina_open", "vagina.open", "vaginaopen", "canal_open", "kokan_open")
        for bs in bs_nodes:
            aliases = cmds.aliasAttr(bs, q=True) or []
            for k in range(0, len(aliases), 2):
                nm, tgt = aliases[k], aliases[k + 1]
                if not any(t in nm.lower() for t in kw):
                    continue
                if "[" not in tgt or "]" not in tgt:
                    continue
                w_idx = int(tgt.split("[")[-1].split("]")[0])
                pts_t = cmds.getAttr(f"{bs}.inputTarget[0].inputTargetGroup[{w_idx}].inputTargetItem[6000].inputPointsTarget") or []
                comp_t = cmds.getAttr(f"{bs}.inputTarget[0].inputTargetGroup[{w_idx}].inputTargetItem[6000].inputComponentsTarget") or []
                v_indices: List[int] = []
                for c in comp_t:
                    s = str(c)
                    if not s.startswith("vtx[") or not s.endswith("]"):
                        continue
                    inner = s[4:-1]
                    if ":" in inner:
                        lo_s, hi_s = inner.split(":", 1)
                        v_indices.extend(range(int(lo_s), int(hi_s) + 1))
                    elif inner != "*":
                        v_indices.append(int(inner))
                    else:
                        v_indices.extend(range(n_pts))
                if not pts_t or len(pts_t) != len(v_indices):
                    continue
                deltas = np.array([[float(p[0]), float(p[1]), float(p[2])] for p in pts_t], dtype=np.float64)
                mags = np.linalg.norm(deltas, axis=1)
                core_sel = mags > 0.35 * max(0.65, hs)
                if int(np.sum(core_sel)) < 20:
                    continue
                act_idx = np.array([v_indices[i] for i in range(len(v_indices)) if mags[i] > 0.05 * max(0.65, hs)], dtype=np.int64)
                core_idx = np.array([v_indices[i] for i in range(len(v_indices)) if core_sel[i]], dtype=np.int64)
                core_pts = pts[core_idx]
                y_cut = float(np.percentile(core_pts[:, 1], 70))
                roof_mask = (core_pts[:, 1] >= y_cut) & (np.abs(core_pts[:, 0] - float(core_pts[:, 0].mean())) < 0.65 * hs)
                roof_idx = core_idx[roof_mask]
                if len(roof_idx) < 8:
                    roof_idx = core_idx[core_pts[:, 1] >= y_cut]
                if len(roof_idx) < 8:
                    continue
                return {
                    "bs_node": bs,
                    "alias": nm,
                    "active_idx": act_idx,
                    "core_idx": core_idx,
                    "roof_idx": roof_idx,
                    "core_center": (
                        float(core_pts[:, 0].mean()),
                        float(core_pts[:, 1].mean()),
                        float(core_pts[:, 2].mean()),
                    ),
                    "core_roof_y": float(core_pts[roof_mask, 1].max() if np.any(roof_mask) else core_pts[:, 1].max()),
                    "core_min_y": float(core_pts[:, 1].min()),
                    "core_z_span": float(core_pts[:, 2].max() - core_pts[:, 2].min()),
                    "core_x_span": float(core_pts[:, 0].max() - core_pts[:, 0].min()),
                }
    except Exception:
        return None
    return None


def _generate_body_cutout_mask(
    prefix: str,
    geo_group: Optional[str],
    cx: float,
    cy_bone: float,
    cz: float,
    rz_ent: float,
    hs: float,
    archetype: str = "shallow",
    z_bounds: Optional[Tuple[float, float]] = None,
    bs_info: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    """Generate a high-DPI locally zoomed UV cutout mask + place2dTexture transform for `o_body`."""
    shp = _get_body_mesh_shape(geo_group)
    if not shp:
        return None
    try:
        sel = om2.MSelectionList()
        sel.add(shp)
        fn = om2.MFnMesh(sel.getDagPath(0))
        mpts = fn.getPoints(om2.MSpace.kWorld)
        pts = np.array([[p.x, p.y, p.z] for p in mpts], dtype=np.float64)
        uvs = _get_mesh_uvs(fn, len(pts))

        if archetype == "blendshape" and bs_info is not None:
            cap_idx = bs_info["roof_idx"]
            cap_uv = uvs[cap_idx]
            u0, u1 = float(cap_uv[:, 0].min()), float(cap_uv[:, 0].max())
            v0, v1 = float(cap_uv[:, 1].min()), float(cap_uv[:, 1].max())
            act_mask = np.zeros(len(pts), dtype=bool)
            act_mask[bs_info["active_idx"]] = True
            u_mid = 0.5 * (u0 + u1)
            v_mid = 0.5 * (v0 + v1)
            du = max(0.0024, 0.50 * (u1 - u0))
            dv = max(0.0074, 0.52 * (v1 - v0))
            in_core = (np.abs(uvs[:, 0] - u_mid) <= 0.90 * du) & (np.abs(uvs[:, 1] - v_mid) <= 0.90 * dv)
            if int(np.sum(in_core & (~act_mask))) > 4:
                return None
        else:
            if archetype == "deep_inner" and z_bounds is not None:
                z_lo, z_hi = z_bounds[0] - 0.45 * hs, z_bounds[1] + 0.45 * hs
                slit_m = (
                    (np.abs(pts[:, 0] - cx) < 0.48 * hs)
                    & (pts[:, 2] >= z_lo)
                    & (pts[:, 2] <= z_hi)
                    & (pts[:, 1] >= cy_bone - 2.0 * hs)
                    & (pts[:, 1] <= cy_bone + 3.8 * hs)
                )
                pct = 83.0
            else:
                slit_m = (
                    (np.abs(pts[:, 0] - cx) < 0.56 * hs)
                    & (np.abs(pts[:, 2] - cz) < max(1.0 * hs, rz_ent * 1.15))
                    & (pts[:, 1] >= cy_bone - 3.5 * hs)
                    & (pts[:, 1] <= cy_bone + 3.2 * hs)
                )
                pct = 82.0
            if int(np.sum(slit_m)) < 16:
                return None
            sv_y = pts[slit_m, 1]
            y_cut = float(np.percentile(sv_y, pct))
            cap_m = slit_m & (pts[:, 1] >= y_cut)
            if int(np.sum(cap_m)) < 8:
                return None
            cap_uv = uvs[cap_m]
            u0, u1 = float(cap_uv[:, 0].min()), float(cap_uv[:, 0].max())
            v0, v1 = float(cap_uv[:, 1].min()), float(cap_uv[:, 1].max())
            u_mid = 0.5 * (u0 + u1)
            v_mid = 0.5 * (v0 + v1)
            if archetype == "deep_inner":
                du = max(0.0020, 0.48 * (u1 - u0))
                dv = max(0.0070, 0.48 * (v1 - v0))
            else:
                du = max(0.0024, 0.50 * (u1 - u0))
                dv = max(0.0078, 0.52 * (v1 - v0))

            # Safety gate: never punch out if any non-crotch vertex shares the cutout UV core
            in_uv = (np.abs(uvs[:, 0] - u_mid) <= 0.95 * du) & (np.abs(uvs[:, 1] - v_mid) <= 0.95 * dv)
            far_pts = in_uv & (
                (np.abs(pts[:, 0] - cx) > 3.0 * hs)
                | (np.abs(pts[:, 1] - cy_bone) > 5.5 * hs)
                | (np.abs(pts[:, 2] - cz) > 4.2 * hs)
            )
            if np.any(far_pts):
                return None

        return {
            "mode": "procedural_uv",
            "u_mid": u_mid,
            "v_mid": v_mid,
            "du": du,
            "dv": dv,
            "uv_box": (u0, u1, v0, v1),
            "archetype": archetype,
        }
    except Exception:
        return None


def _measure_canal_frame(
    bmap: Dict[str, str],
    geo_group: Optional[str],
    standalone_demo: bool,
) -> Dict[str, Any]:
    """Measure adaptive pelvic entrance, orientation, dimensions, and rim bones."""
    hs = measure_character_metrics(bmap, geo_group)["h_scale"] if bmap else 1.0

    vag_l = [j for j in (_find_bone(bmap, f"cf_J_Vagina_L.00{i}", f"cf_J_Vagina_L_00{i}") for i in range(1, 6)) if j]
    vag_r = [j for j in (_find_bone(bmap, f"cf_J_Vagina_R.00{i}", f"cf_J_Vagina_R_00{i}") for i in range(1, 6)) if j]
    vag_f = _find_bone(bmap, "cf_J_Vagina_F")
    vag_b = _find_bone(bmap, "cf_J_Vagina_B")
    vag_root = _find_bone(bmap, "cf_J_Vagina_root")
    inner_f = _find_bone(bmap, "cf_J_Vagina_Inner_F")
    inner_b = _find_bone(bmap, "cf_J_Vagina_Inner_B")
    inner_fl = _find_bone(bmap, "cf_J_Vagina_Inner_F_L")
    inner_fr = _find_bone(bmap, "cf_J_Vagina_Inner_F_R")
    inner_bl = _find_bone(bmap, "cf_J_Vagina_Inner_B_L")
    inner_br = _find_bone(bmap, "cf_J_Vagina_Inner_B_R")
    j_kokan = _find_bone(bmap, "cf_j_kokan", "cf_s_kokan", "cf_d_kokan")
    j_ana = _find_bone(bmap, "cf_j_ana", "cf_s_ana")
    j_hips = _find_bone(bmap, "cf_j_hips", "cm_j_hips")
    driver_jnt = _find_bone(bmap, "cf_s_waist02", "cf_j_waist02", "cf_j_hips", "cm_j_hips", "cf_J_Vagina_root", "cf_j_kokan")

    bs_info = None if standalone_demo else _detect_vagina_bs_info(geo_group, hs)
    has_inner = any((inner_f, inner_b, inner_fl, inner_fr, inner_bl, inner_br))
    if has_inner and vag_l and vag_r and not standalone_demo:
        archetype = "deep_inner"
    elif bs_info is not None and not (vag_l and vag_r) and not standalone_demo:
        archetype = "blendshape"
    else:
        archetype = "shallow"

    z_bounds: Optional[Tuple[float, float]] = None
    if archetype == "deep_inner" and vag_l and vag_r and inner_f and inner_b:
        pif, pib = _ws_pos(inner_f), _ws_pos(inner_b)
        pl = [_ws_pos(j) for j in vag_l]
        pr = [_ws_pos(j) for j in vag_r]
        cx = 0.5 * (pif[0] + pib[0])
        cz = 0.5 * (pif[2] + pib[2])
        cy_bone = 0.5 * (pif[1] + pib[1])
        z_bounds = (min(pif[2], pib[2]), max(pif[2], pib[2]))
        rz_ent = _clamp(0.46 * abs(pif[2] - pib[2]), 0.90 * hs, 1.85 * hs)
        half_x = 0.5 * (max(p[0] for p in pl) - min(p[0] for p in pr))
        rx_ent = _clamp(0.58 * half_x, 0.60 * hs, 1.25 * hs)
    elif archetype == "blendshape" and bs_info is not None:
        cx, cy_bone, cz = bs_info["core_center"]
        rx_ent = _clamp(0.42 * bs_info["core_x_span"], 0.68 * hs, 1.15 * hs)
        rz_ent = _clamp(0.48 * bs_info["core_z_span"], 0.95 * hs, 1.75 * hs)
    elif vag_l and vag_r and vag_f and vag_b and not standalone_demo:
        pl = [_ws_pos(j) for j in vag_l]
        pr = [_ws_pos(j) for j in vag_r]
        pf = _ws_pos(vag_f)
        pb = _ws_pos(vag_b)
        cx = 0.5 * (sum(p[0] for p in pl) / len(pl) + sum(p[0] for p in pr) / len(pr))
        cz = 0.35 * pf[2] + 0.65 * pb[2]
        cy_bone = 0.5 * (sum(p[1] for p in pl) / len(pl) + sum(p[1] for p in pr) / len(pr))
        rz_ent = _clamp(0.24 * abs(pf[2] - pb[2]), 0.85 * hs, 1.80 * hs)
        half_x = 0.5 * (max(p[0] for p in pl) - min(p[0] for p in pr))
        rx_ent = _clamp(0.56 * half_x, 0.55 * hs, 1.25 * hs)
    elif j_kokan and j_ana and not standalone_demo:
        pk, pa = _ws_pos(j_kokan), _ws_pos(j_ana)
        cx = 0.5 * (pk[0] + pa[0])
        cz = pk[2] + 0.42 * (pa[2] - pk[2])
        cy_bone = 0.5 * (pk[1] + pa[1]) - 0.35 * hs
        rx_ent = 0.72 * hs
        rz_ent = _clamp(0.26 * abs(pk[2] - pa[2]), 0.85 * hs, 1.60 * hs)
    elif (vag_root or j_kokan or j_hips) and not standalone_demo:
        anc = vag_root or j_kokan or j_hips
        pa = _ws_pos(anc)
        cx = pa[0]
        if anc == j_hips:
            cy_bone = pa[1] - 18.5 * hs
            cz = pa[2] - 1.6 * hs
        else:
            cy_bone = pa[1]
            cz = pa[2]
        rx_ent = 0.75 * hs
        rz_ent = 1.30 * hs
    else:
        cx, cy_bone, cz = 0.0, 0.0, 0.0
        rx_ent = 0.75 * hs
        rz_ent = 1.30 * hs

    cy = cy_bone
    canal_len = 12.2 * hs
    tilt_back_deg = 15.0 if standalone_demo else 14.0

    body_pts = None if standalone_demo else _sample_body_mesh_world_pts(geo_group)
    if archetype == "blendshape" and bs_info is not None:
        cy = _clamp(bs_info["core_roof_y"] - 0.02 * hs, bs_info["core_min_y"] + 0.55 * hs, bs_info["core_roof_y"] + 0.15 * hs)
    elif body_pts is not None and len(body_pts) > 0:
        if archetype == "deep_inner" and z_bounds is not None:
            slit_m = (
                (np.abs(body_pts[:, 0] - cx) < 0.52 * hs)
                & (body_pts[:, 2] >= z_bounds[0] - 0.4 * hs)
                & (body_pts[:, 2] <= z_bounds[1] + 0.4 * hs)
                & (body_pts[:, 1] >= cy_bone - 2.0 * hs)
                & (body_pts[:, 1] <= cy_bone + 3.5 * hs)
            )
        else:
            slit_m = (
                (np.abs(body_pts[:, 0] - cx) < 0.75 * hs)
                & (np.abs(body_pts[:, 2] - cz) < rz_ent)
                & (body_pts[:, 1] >= cy_bone - 4.0 * hs)
                & (body_pts[:, 1] <= cy_bone + 3.0 * hs)
            )
        if np.any(slit_m):
            slit_min_y = float(body_pts[slit_m, 1].min())
            slit_ceil_y = float(np.percentile(body_pts[slit_m, 1], 95))
            off_y = 0.08 * hs if archetype == "deep_inner" else 0.02 * hs
            cy = _clamp(slit_ceil_y - off_y, slit_min_y + 0.55 * hs, slit_ceil_y + 0.15 * hs)

    if body_pts is not None and len(body_pts) > 0:
        y_mid = cy + 0.50 * canal_len
        mid_m = (np.abs(body_pts[:, 0] - cx) < 3.5 * hs) & (np.abs(body_pts[:, 1] - y_mid) < 2.0 * hs)
        if np.any(mid_m):
            z_mid = 0.5 * (float(body_pts[mid_m, 2].min()) + float(body_pts[mid_m, 2].max()))
            tilt_back_deg = _clamp(math.degrees(math.atan2(cz - z_mid, y_mid - cy)), 10.0, 22.0)

        y_top = cy + 0.92 * canal_len
        top_m = (np.abs(body_pts[:, 0] - cx) < 3.5 * hs) & (np.abs(body_pts[:, 1] - y_top) < 2.0 * hs)
        if np.any(top_m):
            z_min_w = float(body_pts[top_m, 2].min())
            z_max_w = float(body_pts[top_m, 2].max())
            z_top = cz - (y_top - cy) * math.tan(math.radians(tilt_back_deg))
            if (z_top - z_min_w) < 2.5 * hs or (z_max_w - z_top) < 2.5 * hs:
                z_top_mid = 0.5 * (z_min_w + z_max_w)
                tilt_back_deg = _clamp(math.degrees(math.atan2(cz - z_top_mid, y_top - cy)), 10.0, 22.0)
                z_top = cz - (y_top - cy) * math.tan(math.radians(tilt_back_deg))
                if (z_top - z_min_w) < 2.2 * hs or (z_max_w - z_top) < 2.2 * hs:
                    canal_len = max(8.5 * hs, canal_len * 0.80)

    rim_bones: List[str] = []
    if archetype == "deep_inner":
        cands = [inner_fl, inner_fr, inner_bl, inner_br, inner_f, inner_b]
    elif vag_l and vag_r and not standalone_demo:
        cands = [
            vag_l[1] if len(vag_l) > 1 else None,
            vag_l[2] if len(vag_l) > 2 else None,
            vag_l[3] if len(vag_l) > 3 else None,
            vag_r[1] if len(vag_r) > 1 else None,
            vag_r[2] if len(vag_r) > 2 else None,
            vag_r[3] if len(vag_r) > 3 else None,
            vag_f,
            vag_b,
        ]
    else:
        cands = []
    seen = set()
    for jb in cands:
        if jb and jb not in seen and cmds.objExists(jb):
            seen.add(jb)
            rim_bones.append(jb)

    return {
        "hs": hs,
        "origin_ws": (cx, cy, cz),
        "cy_bone": cy_bone,
        "rx_ent": rx_ent,
        "rz_ent": rz_ent,
        "canal_len": canal_len,
        "tilt_back_deg": tilt_back_deg,
        "driver_jnt": driver_jnt,
        "rim_bones": rim_bones,
        "archetype": archetype,
        "z_bounds": z_bounds,
        "bs_info": bs_info,
    }


def _build_canal_mesh_world(
    name: str,
    parent_grp: Optional[str],
    m_grp: om2.MMatrix,
    hs: float,
    rx_ent: float,
    rz_ent: float,
    canal_len: float,
    tilt_back_deg: float = 14.0,
    n_u: int = 32,
    n_v: int = 32,
) -> str:
    """Create inward-facing organic segmented canal mesh directly in world space with inheritsTransform=0."""
    rx_collar = rx_ent * 1.02
    rz_collar = rz_ent * 0.98
    rx_base = max(0.88 * hs, 1.15 * rx_ent)
    rz_base = max(0.92 * hs, 0.85 * rz_ent)

    prof_t = np.array([0.00, 0.14, 0.45, 0.78, 0.84], dtype=np.float64)
    prof_sx = np.array([rx_collar, rx_base * 0.84, rx_base * 0.98, rx_base * 1.14, rx_base * 1.05], dtype=np.float64)
    prof_sz = np.array([rz_collar, rz_base * 0.84, rz_base * 0.98, rz_base * 1.14, rz_base * 1.05], dtype=np.float64)

    pts = om2.MPointArray()
    for r in range(n_v):
        t = r / float(n_v)
        rx = float(np.interp(t, prof_t, prof_sx))
        rz = float(np.interp(t, prof_t, prof_sz))
        if t > 0.84:
            cap_u = (t - 0.84) / 0.16
            cap_s = math.sqrt(max(0.02, 1.0 - cap_u * cap_u))
            rx *= cap_s
            rz *= cap_s

        rugae_env = _smoothstep(0.05, 0.15, t) * (1.0 - _smoothstep(0.82, 0.92, t))
        z_curve = -0.38 * hs * math.sin(math.pi * t)
        ly = t * canal_len

        for c in range(n_u):
            theta = 2.0 * math.pi * c / float(n_u)
            t_w = t + 0.022 * math.sin(2.0 * theta + 0.6) + 0.014 * math.cos(5.0 * theta - 0.8)
            fold = 1.0 + 0.045 * rugae_env * (
                0.65 * math.sin(2.0 * math.pi * 7.5 * t_w + 0.4 * math.cos(3.0 * theta))
                + 0.35 * math.cos(4.0 * theta + 0.3)
            )
            lx = rx * fold * math.cos(theta)
            lz = rz * fold * math.sin(theta) + z_curve
            ly_eff = ly + (1.0 - float(_smoothstep(0.0, 0.16, t))) * (-lz * math.sin(math.radians(tilt_back_deg)))
            pts.append(om2.MPoint(lx, ly_eff, lz) * m_grp)

    pts.append(om2.MPoint(0.0, canal_len, -0.38 * hs * math.sin(math.pi)) * m_grp)
    apex_vid = n_v * n_u

    poly_counts = om2.MIntArray()
    poly_connects = om2.MIntArray()
    uv_indices = om2.MIntArray()

    u_arr = []
    v_arr = []
    for r in range(n_v + 1):
        vv = r / float(n_v)
        for c in range(n_u + 1):
            u_arr.append(c / float(n_u))
            v_arr.append(vv)

    def _uv_id(r_idx: int, c_idx: int) -> int:
        return r_idx * (n_u + 1) + c_idx

    for r in range(n_v - 1):
        for c in range(n_u):
            c_next = (c + 1) % n_u
            v00 = r * n_u + c
            v01 = r * n_u + c_next
            v11 = (r + 1) * n_u + c_next
            v10 = (r + 1) * n_u + c
            poly_counts.append(4)
            poly_connects.append(v00)
            poly_connects.append(v01)
            poly_connects.append(v11)
            poly_connects.append(v10)
            uv_indices.append(_uv_id(r, c))
            uv_indices.append(_uv_id(r, c + 1))
            uv_indices.append(_uv_id(r + 1, c + 1))
            uv_indices.append(_uv_id(r + 1, c))

    r_last = n_v - 1
    for c in range(n_u):
        c_next = (c + 1) % n_u
        v00 = r_last * n_u + c
        v01 = r_last * n_u + c_next
        poly_counts.append(3)
        poly_connects.append(v00)
        poly_connects.append(v01)
        poly_connects.append(apex_vid)
        uv_indices.append(_uv_id(r_last, c))
        uv_indices.append(_uv_id(r_last, c + 1))
        uv_indices.append(_uv_id(n_v, c))

    if parent_grp and cmds.objExists(parent_grp):
        parent_full = cmds.ls(parent_grp, long=True)[0]
        xform = cmds.createNode("transform", name=name, parent=parent_full)
        xform_full = f"{parent_full}|{xform.split('|')[-1]}"
    else:
        xform = cmds.createNode("transform", name=name)
        xform_full = f"|{xform.split('|')[-1]}"
    cmds.setAttr(f"{xform_full}.inheritsTransform", 0)

    sel = om2.MSelectionList()
    sel.add(xform_full)
    mesh_fn = om2.MFnMesh()
    shape_mobj = mesh_fn.create(pts, poly_counts, poly_connects, parent=sel.getDependNode(0))
    mesh_fn.setName(f"{name}Shape")
    mesh_fn.setUVs(u_arr, v_arr)
    mesh_fn.assignUVs(poly_counts, uv_indices)
    mesh_fn.updateSurface()

    shape_dag = om2.MDagPath.getAPathTo(shape_mobj)
    try:
        cmds.setAttr(f"{shape_dag.fullPathName()}.doubleSided", 1)
    except Exception:
        pass
    cmds.polySoftEdge(xform_full, angle=180, ch=False)
    return xform_full


def _create_tex_file_node(tex_path: str, name_base: str, color_space: str, default_rgb: Tuple[float, float, float]) -> str:
    fnode = cmds.shadingNode("file", asTexture=True, isColorManaged=True, name=f"{name_base}_file")
    p2d = cmds.shadingNode("place2dTexture", asUtility=True, name=f"{name_base}_p2d")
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
    cmds.setAttr(f"{fnode}.defaultColor", default_rgb[0], default_rgb[1], default_rgb[2], type="double3")
    if tex_path and os.path.isfile(tex_path):
        cmds.setAttr(f"{fnode}.fileTextureName", tex_path.replace("\\", "/"), type="string")
    try:
        cmds.setAttr(f"{fnode}.colorSpace", color_space, type="string")
    except Exception:
        pass
    return fnode


def _find_body_skin_params(prefix: str) -> Optional[str]:
    cands = [
        n for n in (cmds.ls(type="network") or [])
        if n.startswith(f"{prefix}_") and n.endswith("_skinParams") and cmds.attributeQuery("SweatGloss", node=n, exists=True)
    ]
    for n in cands:
        if "body" in n.lower():
            return n
    return cands[0] if cands else None


def _norm_ctrl_attr(prefix: str, ctrl: str, attr: str) -> Optional[str]:
    """Normalize a 0..10 animator slider to 0..1 while keeping legacy 0..1 sliders untouched."""
    if not cmds.attributeQuery(attr, node=ctrl, exists=True):
        return None
    has_max = False
    try:
        has_max = bool(cmds.addAttr(f"{ctrl}.{attr}", q=True, hasMaxValue=True))
    except Exception:
        has_max = False
    max_val = float(cmds.addAttr(f"{ctrl}.{attr}", q=True, maxValue=True)) if has_max else 1.0
    if max_val >= 5.0:
        md_name = f"{prefix}_Canal_{attr}NormMD"
        if not cmds.objExists(md_name):
            md = cmds.createNode("multiplyDivide", name=md_name)
            cmds.setAttr(f"{md}.operation", 2)
            cmds.connectAttr(f"{ctrl}.{attr}", f"{md}.input1X", force=True)
            cmds.setAttr(f"{md}.input2X", max_val)
        return f"{md_name}.outputX"
    return f"{ctrl}.{attr}"


def _wire_body_cutout(
    prefix: str,
    ctrl: str,
    cut_info: Optional[Dict[str, Any]],
    body_shaders: Optional[List[str]],
    geo_group: Optional[str],
    auto_md0_plug: Optional[str],
    canal_mat: Optional[str] = None,
) -> None:
    """Wire zero-destruction procedural vector UV cutout (zero PNG dependency, VP2 & Arnold 7.5.4 exact)."""
    if not cmds.attributeQuery("Canal_Cutout_Mode", node=ctrl, exists=True):
        cmds.addAttr(
            ctrl, longName="Canal_Cutout_Mode", niceName="开口自动挖空",
            attributeType="enum", enumName="Off:AutoOpen:AlwaysOpen", defaultValue=1, keyable=True,
        )
    if not isinstance(cut_info, dict) or not body_shaders:
        return
    if "u_mid" not in cut_info or "du" not in cut_info:
        return

    open_sum = cmds.createNode("plusMinusAverage", name=f"{prefix}_Canal_CutOpenSum")
    idx_in = 0
    for attr in ("VaginaOpen", "Tongdao_Kaihe"):
        plug_n = _norm_ctrl_attr(prefix, ctrl, attr)
        if plug_n:
            cmds.connectAttr(plug_n, f"{open_sum}.input1D[{idx_in}]", force=True)
            idx_in += 1
    if auto_md0_plug:
        cmds.connectAttr(auto_md0_plug, f"{open_sum}.input1D[{idx_in}]", force=True)
        idx_in += 1
    # Lock cutout trigger timing 1:1 with CTRL_Intimate's Anchor_LOC trigger even at small radii
    int_auto_node = f"{prefix}_chufaAutoMD"
    if cmds.objExists(int_auto_node) and auto_md0_plug != f"{int_auto_node}.outputX":
        cmds.connectAttr(f"{int_auto_node}.outputX", f"{open_sum}.input1D[{idx_in}]", force=True)

    open_clp = cmds.createNode("clamp", name=f"{prefix}_Canal_CutOpenClp")
    cmds.setAttr(f"{open_clp}.minR", 0.0)
    cmds.setAttr(f"{open_clp}.maxR", 1.0)
    cmds.connectAttr(f"{open_sum}.output1D", f"{open_clp}.inputR", force=True)

    open_sr = cmds.createNode("setRange", name=f"{prefix}_Canal_CutOpenSR")
    cmds.setAttr(f"{open_sr}.oldMinX", 0.02)
    cmds.setAttr(f"{open_sr}.oldMaxX", 0.12)
    cmds.setAttr(f"{open_sr}.minX", 0.0)
    cmds.setAttr(f"{open_sr}.maxX", 1.0)
    cmds.connectAttr(f"{open_clp}.outputR", f"{open_sr}.valueX", force=True)

    # Smoothly fade inner glow with opening amount so narrow cracks stay naturally shadowed (zero sudden red lamp)
    if canal_mat and cmds.objExists(canal_mat) and cmds.attributeQuery("Canal_InnerGlow", node=ctrl, exists=True):
        glow_sr = cmds.createNode("setRange", name=f"{prefix}_Canal_GlowSR")
        cmds.setAttr(f"{glow_sr}.oldMinX", 0.08)
        cmds.setAttr(f"{glow_sr}.oldMaxX", 0.58)
        cmds.setAttr(f"{glow_sr}.minX", 0.12)
        cmds.setAttr(f"{glow_sr}.maxX", 1.0)
        cmds.connectAttr(f"{open_clp}.outputR", f"{glow_sr}.valueX", force=True)
        glow_md = cmds.createNode("multiplyDivide", name=f"{prefix}_Canal_GlowMD")
        cmds.connectAttr(f"{ctrl}.Canal_InnerGlow", f"{glow_md}.input1X", force=True)
        cmds.connectAttr(f"{glow_sr}.outValueX", f"{glow_md}.input2X", force=True)
        cmds.connectAttr(f"{glow_md}.outputX", f"{canal_mat}.emission", force=True)

    auto_gate = cmds.createNode("condition", name=f"{prefix}_Canal_CutAutoGate")
    cmds.setAttr(f"{auto_gate}.operation", 0)
    cmds.setAttr(f"{auto_gate}.secondTerm", 1.0)
    cmds.setAttr(f"{auto_gate}.colorIfFalseR", 0.0)
    cmds.connectAttr(f"{ctrl}.Canal_Cutout_Mode", f"{auto_gate}.firstTerm", force=True)
    cmds.connectAttr(f"{open_sr}.outValueX", f"{auto_gate}.colorIfTrueR", force=True)

    always_gate = cmds.createNode("condition", name=f"{prefix}_Canal_CutAlwaysGate")
    cmds.setAttr(f"{always_gate}.operation", 0)
    cmds.setAttr(f"{always_gate}.secondTerm", 2.0)
    cmds.setAttr(f"{always_gate}.colorIfTrueR", 1.0)
    cmds.setAttr(f"{always_gate}.colorIfFalseR", 0.0)
    cmds.connectAttr(f"{ctrl}.Canal_Cutout_Mode", f"{always_gate}.firstTerm", force=True)

    eff_sum = cmds.createNode("plusMinusAverage", name=f"{prefix}_Canal_CutEffSum")
    cmds.connectAttr(f"{auto_gate}.outColorR", f"{eff_sum}.input1D[0]", force=True)
    cmds.connectAttr(f"{always_gate}.outColorR", f"{eff_sum}.input1D[1]", force=True)

    eff_clp = cmds.createNode("clamp", name=f"{prefix}_Canal_CutEffClp")
    cmds.setAttr(f"{eff_clp}.minR", 0.0)
    cmds.setAttr(f"{eff_clp}.maxR", 1.0)
    cmds.connectAttr(f"{eff_sum}.output1D", f"{eff_clp}.inputR", force=True)

    # Procedural vector ellipse: r^2 = ((u - u_mid)/du)^2 + ((v - v_mid)/dv)^2
    # Verified in Arnold 7.5.4 + Maya VP2: zero file dependency, infinite resolution, zero mipmap washout!
    si = cmds.shadingNode("samplerInfo", asUtility=True, name=f"{prefix}_Canal_CutUVSI")
    sub = cmds.shadingNode("plusMinusAverage", asUtility=True, name=f"{prefix}_Canal_CutUVSub")
    cmds.setAttr(f"{sub}.operation", 2)
    cmds.connectAttr(f"{si}.uvCoord.uCoord", f"{sub}.input2D[0].input2Dx", force=True)
    cmds.connectAttr(f"{si}.uvCoord.vCoord", f"{sub}.input2D[0].input2Dy", force=True)
    cmds.setAttr(f"{sub}.input2D[1].input2Dx", float(cut_info["u_mid"]))
    cmds.setAttr(f"{sub}.input2D[1].input2Dy", float(cut_info["v_mid"]))

    norm = cmds.shadingNode("multiplyDivide", asUtility=True, name=f"{prefix}_Canal_CutUVNorm")
    cmds.setAttr(f"{norm}.operation", 2)
    cmds.connectAttr(f"{sub}.output2Dx", f"{norm}.input1X", force=True)
    cmds.connectAttr(f"{sub}.output2Dy", f"{norm}.input1Y", force=True)
    cmds.setAttr(f"{norm}.input2X", max(1e-5, float(cut_info["du"])))
    cmds.setAttr(f"{norm}.input2Y", max(1e-5, float(cut_info["dv"])))

    sq = cmds.shadingNode("multiplyDivide", asUtility=True, name=f"{prefix}_Canal_CutUVSq")
    cmds.connectAttr(f"{norm}.outputX", f"{sq}.input1X", force=True)
    cmds.connectAttr(f"{norm}.outputX", f"{sq}.input2X", force=True)
    cmds.connectAttr(f"{norm}.outputY", f"{sq}.input1Y", force=True)
    cmds.connectAttr(f"{norm}.outputY", f"{sq}.input2Y", force=True)

    rsum = cmds.shadingNode("plusMinusAverage", asUtility=True, name=f"{prefix}_Canal_CutUVRadSum")
    cmds.connectAttr(f"{sq}.outputX", f"{rsum}.input1D[0]", force=True)
    cmds.connectAttr(f"{sq}.outputY", f"{rsum}.input1D[1]", force=True)

    sr = cmds.shadingNode("setRange", asUtility=True, name=f"{prefix}_Canal_CutUVSR")
    cmds.setAttr(f"{sr}.oldMinX", 0.25)
    cmds.setAttr(f"{sr}.oldMaxX", 1.05)
    cmds.setAttr(f"{sr}.minX", 0.0)
    cmds.setAttr(f"{sr}.maxX", 1.0)
    cmds.connectAttr(f"{rsum}.output1D", f"{sr}.valueX", force=True)

    # Hard-clamp to [0, 1] because Arnold's setRange translation can pass unclamped values >1 into emissionColor!
    uv_clp = cmds.shadingNode("clamp", asUtility=True, name=f"{prefix}_Canal_CutUVClp")
    cmds.setAttr(f"{uv_clp}.minR", 0.0)
    cmds.setAttr(f"{uv_clp}.maxR", 1.0)
    cmds.connectAttr(f"{sr}.outValueX", f"{uv_clp}.inputR", force=True)

    cut_bc = cmds.shadingNode("blendColors", asUtility=True, name=f"{prefix}_Canal_CutFactorBC")
    for ch in ("R", "G", "B"):
        cmds.connectAttr(f"{uv_clp}.outputR", f"{cut_bc}.color1{ch}", force=True)
    cmds.setAttr(f"{cut_bc}.color2", 1.0, 1.0, 1.0, type="double3")
    cmds.connectAttr(f"{eff_clp}.outputR", f"{cut_bc}.blender", force=True)

    for s_idx, shd in enumerate(body_shaders):
        if not shd or not cmds.objExists(shd) or cmds.nodeType(shd) != "standardSurface":
            continue
        orig_op = None
        for op_a in ("opacity", "opacityR"):
            conns = cmds.listConnections(f"{shd}.{op_a}", s=True, d=False, plugs=True) or []
            if conns:
                orig_op = conns[0]
                break
        if orig_op:
            op_mul = cmds.shadingNode("multiplyDivide", asUtility=True, name=f"{prefix}_Canal_BodyCutOpMul_{s_idx}")
            cmds.connectAttr(orig_op, f"{op_mul}.input1", force=True)
            cmds.connectAttr(f"{cut_bc}.output", f"{op_mul}.input2", force=True)
            # End on blendColors.output so render_arnold._get_opacity_source_plug resolves .outputR cleanly
            op_bc = cmds.shadingNode("blendColors", asUtility=True, name=f"{prefix}_Canal_BodyCutOpBC_{s_idx}")
            cmds.connectAttr(f"{op_mul}.output", f"{op_bc}.color1", force=True)
            cmds.setAttr(f"{op_bc}.color2", 1.0, 1.0, 1.0, type="double3")
            cmds.setAttr(f"{op_bc}.blender", 1.0)
            cmds.connectAttr(f"{op_bc}.output", f"{shd}.opacity", force=True)
        else:
            cmds.connectAttr(f"{cut_bc}.output", f"{shd}.opacity", force=True)

        em_conns = cmds.listConnections(f"{shd}.emissionColor", s=True, d=False, plugs=True) or []
        if em_conns:
            em_mul = cmds.shadingNode("multiplyDivide", asUtility=True, name=f"{prefix}_Canal_BodyCutEmMul_{s_idx}")
            cmds.connectAttr(em_conns[0], f"{em_mul}.input1", force=True)
            cmds.connectAttr(f"{cut_bc}.output", f"{em_mul}.input2", force=True)
            cmds.connectAttr(f"{em_mul}.output", f"{shd}.emissionColor", force=True)

    body_shp = _get_body_mesh_shape(geo_group)
    if body_shp and cmds.attributeQuery("aiOpaque", node=body_shp, exists=True):
        try:
            cmds.setAttr(f"{body_shp}.aiOpaque", 0)
        except Exception:
            pass


def build_auto_internal_canal(
    bone_name_to_node: Optional[Dict[str, str]] = None,
    body_shaders: Optional[List[str]] = None,
    geo_group: Optional[str] = None,
    root_group: Optional[str] = None,
    prefix: str = "KK_Char",
    intimate_ctrl: Optional[str] = None,
    standalone_demo: bool = False,
) -> Dict[str, Any]:
    """Build an adaptive pelvis-aligned internal canal with dynamic o_body cutout & PBR tri-maps."""
    _cleanup_previous_canal(prefix)

    bmap = bone_name_to_node or {}
    frame = _measure_canal_frame(bmap, geo_group, standalone_demo)
    hs = frame["hs"]
    origin_ws = frame["origin_ws"]
    rx_ent = frame["rx_ent"]
    rz_ent = frame["rz_ent"]
    canal_len = frame["canal_len"]
    tilt_back_deg = frame["tilt_back_deg"]
    driver_jnt = frame["driver_jnt"]
    rim_bones: List[str] = frame["rim_bones"]

    # 1. Create & position Canal_GRP FIRST (so skeleton & world-space mesh share exact bind pose)
    grp_name = f"{prefix}_Canal_GRP"
    parent_grp = root_group if (root_group and cmds.objExists(root_group)) else None
    grp = cmds.group(empty=True, name=grp_name, parent=parent_grp) if parent_grp else cmds.group(empty=True, name=grp_name)
    cmds.xform(grp, ws=True, translation=origin_ws)
    cmds.xform(grp, ws=True, rotation=(-tilt_back_deg, 0.0, 0.0))
    m_grp = om2.MMatrix(cmds.xform(grp, q=True, ws=True, matrix=True))

    # 2. Build inward-facing organic mesh directly in world space with inheritsTransform=0
    n_u, n_v = 32, 32
    mesh_parent = (
        geo_group if (geo_group and cmds.objExists(geo_group))
        else (root_group if (root_group and cmds.objExists(root_group)) else None)
    )
    geo = _build_canal_mesh_world(
        f"{prefix}_Canal_Geo", mesh_parent, m_grp, hs, rx_ent, rz_ent, canal_len,
        tilt_back_deg=tilt_back_deg, n_u=n_u, n_v=n_v,
    )

    # 3. Material & Procedural Albedo / Normal / Roughness Tri-Map
    skin_rgb = _sample_body_skin_rgb(body_shaders)
    tex_paths = _ensure_canal_textures(prefix, skin_rgb)
    sr_c, sg_c, sb_c = skin_rgb

    mat = cmds.shadingNode("standardSurface", asShader=True, name=f"{prefix}_Canal_Mat")
    sg = cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name=f"{prefix}_Canal_Mat_SG")
    cmds.connectAttr(f"{mat}.outColor", f"{sg}.surfaceShader", force=True)
    cmds.setAttr(f"{mat}.base", 0.90)
    cmds.setAttr(f"{mat}.specular", 0.45)
    cmds.setAttr(f"{mat}.subsurface", 0.0)
    cmds.setAttr(f"{mat}.subsurfaceColor", 0.95, 0.28, 0.30, type="double3")
    cmds.setAttr(f"{mat}.subsurfaceRadius", 1.0, 0.22, 0.18, type="double3")
    cmds.setAttr(f"{mat}.subsurfaceScale", 0.45)

    albedo_file = _create_tex_file_node(
        tex_paths.get("albedo", ""), f"{prefix}_Canal_Albedo", "sRGB",
        (_clamp(sr_c * 0.80, 0.2, 1.0), _clamp(sg_c * 0.36, 0.1, 1.0), _clamp(sb_c * 0.40, 0.1, 1.0)),
    )
    cmds.connectAttr(f"{albedo_file}.outColor", f"{mat}.baseColor", force=True)
    em_mul = cmds.shadingNode("multiplyDivide", asUtility=True, name=f"{prefix}_Canal_EmitFill")
    cmds.connectAttr(f"{albedo_file}.outColor", f"{em_mul}.input1", force=True)
    cmds.setAttr(f"{em_mul}.input2", 0.88, 0.80, 0.80, type="double3")
    cmds.connectAttr(f"{em_mul}.output", f"{mat}.emissionColor", force=True)

    normal_file = _create_tex_file_node(tex_paths.get("normal", ""), f"{prefix}_Canal_Normal", "Raw", (0.5, 0.5, 1.0))
    try:
        cmds.setAttr(f"{normal_file}.alphaIsLuminance", 0)
    except Exception:
        pass
    b2d = cmds.shadingNode("bump2d", asUtility=True, name=f"{prefix}_Canal_Normal_b2d")
    cmds.setAttr(f"{b2d}.bumpInterp", 1)
    cmds.setAttr(f"{b2d}.bumpDepth", 0.85)
    cmds.connectAttr(f"{normal_file}.outAlpha", f"{b2d}.bumpValue", force=True)
    cmds.connectAttr(f"{b2d}.outNormal", f"{mat}.normalCamera", force=True)

    rough_file = _create_tex_file_node(tex_paths.get("roughness", ""), f"{prefix}_Canal_Rough", "Raw", (0.28, 0.28, 0.28))
    skin_params = _find_body_skin_params(prefix)
    if skin_params:
        sr_sw = cmds.shadingNode("setRange", asUtility=True, name=f"{prefix}_Canal_SweatSR")
        cmds.setAttr(f"{sr_sw}.oldMin", 0.0, 0.0, 0.0, type="double3")
        cmds.setAttr(f"{sr_sw}.oldMax", 1.0, 1.0, 1.0, type="double3")
        cmds.setAttr(f"{sr_sw}.min", 1.0, 0.45, 0.14, type="double3")
        cmds.setAttr(f"{sr_sw}.max", 0.48, 0.92, 0.04, type="double3")
        for ax in ("X", "Y", "Z"):
            cmds.connectAttr(f"{skin_params}.SweatGloss", f"{sr_sw}.value{ax}", force=True)
        rmd = cmds.shadingNode("multiplyDivide", asUtility=True, name=f"{prefix}_Canal_RoughSweatMD")
        cmds.connectAttr(f"{rough_file}.outColorR", f"{rmd}.input1X", force=True)
        cmds.connectAttr(f"{sr_sw}.outValueX", f"{rmd}.input2X", force=True)
        cmds.connectAttr(f"{rmd}.outputX", f"{mat}.specularRoughness", force=True)
        cmds.connectAttr(f"{sr_sw}.outValueY", f"{mat}.coat", force=True)
        cmds.connectAttr(f"{sr_sw}.outValueZ", f"{mat}.coatRoughness", force=True)
    else:
        cmds.connectAttr(f"{rough_file}.outColorR", f"{mat}.specularRoughness", force=True)
        cmds.setAttr(f"{mat}.coat", 0.50)
        cmds.setAttr(f"{mat}.coatRoughness", 0.12)

    cmds.addAttr(mat, longName="kkToonProfileOverride", dataType="string")
    cmds.setAttr(f"{mat}.kkToonProfileOverride", "skin", type="string")
    cmds.addAttr(mat, longName="kkShadowColor", usedAsColor=True, attributeType="float3")
    for ch in ("R", "G", "B"):
        cmds.addAttr(mat, longName=f"kkShadowColor{ch}", attributeType="float", parent="kkShadowColor")
    cmds.setAttr(f"{mat}.kkShadowColor", 0.78, 0.34, 0.38, type="float3")

    cmds.sets(geo, e=True, forceElement=sg)

    # 4. Build 6-Segment Dilation Skeleton Already in Final Bind Pose
    jnts: List[str] = []
    pos_grps: List[str] = []
    for i in range(6):
        pos_g = cmds.group(empty=True, name=f"{prefix}_Canal_Pos_{i:02d}", parent=grp)
        cmds.setAttr(f"{pos_g}.translate", 0.0, (i / 5.0) * canal_len, 0.0)
        cmds.select(clear=True)
        j = cmds.joint(name=f"{prefix}_Canal_Jnt_{i:02d}")
        cmds.parent(j, pos_g)
        cmds.setAttr(f"{j}.translate", 0.0, 0.0, 0.0)
        cmds.setAttr(f"{j}.segmentScaleCompensate", 0)
        cmds.setAttr(f"{j}.radius", 0.6 * hs)
        jnts.append(j)
        pos_grps.append(pos_g)

    all_infs = jnts + rim_bones
    skin_node = cmds.skinCluster(all_infs, geo, toSelectedBones=True, maximumInfluences=4, normalizeWeights=1, name=f"{prefix}_Canal_SC")[0]
    cmds.setAttr(f"{geo}.inheritsTransform", 0)

    sel = om2.MSelectionList()
    sel.add(skin_node)
    sel.add(geo)
    skin_fn = oma2.MFnSkinCluster(sel.getDependNode(0))
    geo_dag = sel.getDagPath(1)
    geo_dag.extendToShape()
    inf_dags = skin_fn.influenceObjects()
    num_inf = len(inf_dags)
    inf_path_to_idx = {inf_dags[k].fullPathName(): k for k in range(num_inf)}
    jnt_inf_idx = [inf_path_to_idx[cmds.ls(j, long=True)[0]] for j in jnts]

    m_grp_inv = m_grp.inverse()
    rim_info: List[Tuple[int, float]] = []
    for rb in rim_bones:
        rp = _ws_pos(rb)
        rl = om2.MPoint(rp[0], rp[1], rp[2]) * m_grp_inv
        rim_info.append((inf_path_to_idx[cmds.ls(rb, long=True)[0]], math.atan2(rl.z, rl.x)))

    v_cnt = n_v * n_u + 1
    weights_flat = [0.0] * (v_cnt * num_inf)
    rim_blend_rings = {0: 0.85, 1: 0.60, 2: 0.32, 3: 0.12}

    for r in range(n_v):
        t = r / float(n_v)
        idx0 = min(4, int(t * 5.0))
        idx1 = idx0 + 1
        u_seg = t * 5.0 - idx0
        s = u_seg * u_seg * (3.0 - 2.0 * u_seg)
        w_rim = rim_blend_rings.get(r, 0.0) if rim_info else 0.0
        w_canal = 1.0 - w_rim

        for c in range(n_u):
            vi = r * n_u + c
            row_base = vi * num_inf
            weights_flat[row_base + jnt_inf_idx[idx0]] += w_canal * (1.0 - s)
            weights_flat[row_base + jnt_inf_idx[idx1]] += w_canal * s
            if w_rim > 0.0:
                theta = 2.0 * math.pi * c / float(n_u)
                scored = sorted(
                    ((max(0.0, math.cos(theta - ang)) ** 2 + 1e-4, r_idx) for r_idx, ang in rim_info),
                    key=lambda x: -x[0],
                )[:2]
                ssum = sum(sc for sc, _ in scored)
                for sc, r_idx in scored:
                    weights_flat[row_base + r_idx] += w_rim * (sc / ssum)

    weights_flat[(v_cnt - 1) * num_inf + jnt_inf_idx[5]] = 1.0

    comp_fn = om2.MFnSingleIndexedComponent()
    vert_comp = comp_fn.create(om2.MFn.kMeshVertComponent)
    comp_fn.addElements(list(range(v_cnt)))
    skin_fn.setWeights(geo_dag, vert_comp, om2.MIntArray(list(range(num_inf))), om2.MDoubleArray(weights_flat), normalize=True)

    # 5. Controller, InnerGlow & Probe Wiring
    ctrl = intimate_ctrl
    probe = None
    if standalone_demo or not (ctrl and cmds.objExists(ctrl)):
        ctrl = cmds.circle(name=f"{prefix}_Canal_CTRL", normal=(0, 0, 1), radius=3.2 * hs, ch=False)[0]
        cmds.parent(ctrl, grp)
        cmds.setAttr(f"{ctrl}.translate", 0.0, 4.5 * hs, 0.0)
        for shp in cmds.listRelatives(ctrl, shapes=True, fullPath=True) or []:
            cmds.setAttr(f"{shp}.overrideEnabled", 1)
            cmds.setAttr(f"{shp}.overrideColor", 20)
        cmds.addAttr(ctrl, longName="Open_All", attributeType="double", min=0.0, max=1.0, defaultValue=0.0, keyable=True)
        cmds.addAttr(ctrl, longName="Entrance_Open", attributeType="double", min=0.0, max=1.0, defaultValue=0.0, keyable=True)
        cmds.addAttr(ctrl, longName="Auto_Dilate", attributeType="bool", defaultValue=True, keyable=True)
        cmds.addAttr(ctrl, longName="Trigger_Radius", attributeType="double", min=1.0, max=15.0, defaultValue=5.5 * hs, keyable=True)
        cmds.addAttr(ctrl, longName="Cutaway_Opacity", attributeType="double", min=0.15, max=1.0, defaultValue=0.70, keyable=True)
        for ax in ("R", "G", "B"):
            cmds.connectAttr(f"{ctrl}.Cutaway_Opacity", f"{mat}.opacity{ax}", force=True)

        probe = cmds.sphere(name=f"{prefix}_Canal_Probe_CTRL", radius=1.2 * hs, ch=False)[0]
        cmds.parent(probe, grp)
        cmds.setAttr(f"{probe}.translate", 0.0, -4.0 * hs, 0.0)
        for shp in cmds.listRelatives(probe, shapes=True, fullPath=True) or []:
            cmds.setAttr(f"{shp}.overrideEnabled", 1)
            cmds.setAttr(f"{shp}.overrideColor", 17)
    else:
        if not cmds.attributeQuery("Canal_Visible", node=ctrl, exists=True):
            cmds.addAttr(ctrl, longName="Canal_Visible", attributeType="bool", defaultValue=True, keyable=True)
        cmds.connectAttr(f"{ctrl}.Canal_Visible", f"{geo}.visibility", force=True)
        if not cmds.attributeQuery("Canal_Opacity", node=ctrl, exists=True):
            cmds.addAttr(ctrl, longName="Canal_Opacity", attributeType="double", min=0.15, max=1.0, defaultValue=1.0, keyable=True)
        for ax in ("R", "G", "B"):
            cmds.connectAttr(f"{ctrl}.Canal_Opacity", f"{mat}.opacity{ax}", force=True)
        cand_chufa = f"{prefix}_Tongdao_Chufa_LOC"
        if cmds.objExists(cand_chufa):
            probe = cand_chufa

    if not cmds.attributeQuery("Canal_InnerGlow", node=ctrl, exists=True):
        cmds.addAttr(ctrl, longName="Canal_InnerGlow", niceName="内壁柔光亮度", attributeType="double", min=0.0, max=1.0, defaultValue=0.48, keyable=True)
    cmds.connectAttr(f"{ctrl}.Canal_InnerGlow", f"{mat}.emission", force=True)
    if not cmds.attributeQuery("BreathPulse_Enable", node=ctrl, exists=True):
        cmds.addAttr(ctrl, longName="BreathPulse_Enable", niceName="渴望呼吸蠕动", attributeType="bool", defaultValue=False, keyable=True)
    if not cmds.attributeQuery("BreathPulse_Rate", node=ctrl, exists=True):
        cmds.addAttr(ctrl, longName="BreathPulse_Rate", niceName="呼吸蠕动频率", attributeType="double", min=0.1, max=4.0, defaultValue=0.75, keyable=True)
    if not cmds.attributeQuery("BreathPulse_Amp", node=ctrl, exists=True):
        cmds.addAttr(ctrl, longName="BreathPulse_Amp", niceName="呼吸蠕动幅度", attributeType="double", min=0.0, max=1.0, defaultValue=0.35, keyable=True)

    # Pure-DG traveling-wave peristalsis (0.85 rad lag per ring, zero expressions/scriptJobs)
    wave_rad_plug: Optional[str] = None
    wave_gain_plug: Optional[str] = None
    if "sin" in (cmds.allNodeTypes() or []):
        try:
            import maya.mel as mel
            fps = float(mel.eval("currentTimeUnitToFPS"))
            if fps <= 0.0:
                fps = 24.0
        except Exception:
            fps = 24.0
        p_sec = cmds.createNode("multiplyDivide", name=f"{prefix}_Canal_PulseSecMD")
        cmds.setAttr(f"{p_sec}.operation", 2)
        cmds.connectAttr("time1.outTime", f"{p_sec}.input1X", force=True)
        cmds.setAttr(f"{p_sec}.input2X", fps)
        p_frq = cmds.createNode("multiplyDivide", name=f"{prefix}_Canal_PulseFreqMD")
        cmds.connectAttr(f"{p_sec}.outputX", f"{p_frq}.input1X", force=True)
        cmds.connectAttr(f"{ctrl}.BreathPulse_Rate", f"{p_frq}.input2X", force=True)
        p_rad = cmds.createNode("multiplyDivide", name=f"{prefix}_Canal_PulseRadMD")
        cmds.connectAttr(f"{p_frq}.outputX", f"{p_rad}.input1X", force=True)
        # Maya `sin.input` is `doubleAngle` (inserts deg->rad unitConversion); feed degrees per cycle!
        cmds.setAttr(f"{p_rad}.input2X", 360.0)
        p_amp = cmds.createNode("multiplyDivide", name=f"{prefix}_Canal_PulseAmpMD")
        cmds.connectAttr(f"{ctrl}.BreathPulse_Amp", f"{p_amp}.input1X", force=True)
        cmds.setAttr(f"{p_amp}.input2X", 0.22)
        p_en = cmds.createNode("multiplyDivide", name=f"{prefix}_Canal_PulseEnMD")
        cmds.connectAttr(f"{p_amp}.outputX", f"{p_en}.input1X", force=True)
        cmds.connectAttr(f"{ctrl}.BreathPulse_Enable", f"{p_en}.input2X", force=True)
        wave_rad_plug = f"{p_rad}.outputX"
        wave_gain_plug = f"{p_en}.outputX"
    ring_wave_mults = (0.35, 0.90, 1.05, 1.10, 1.00, 0.70)

    # 6. Progressive Per-Ring Radial Dilation (scaleX & scaleZ perpendicular to local +Y depth)
    open_attr = "Open_All" if cmds.attributeQuery("Open_All", node=ctrl, exists=True) else "Tongdao_Kaihe"
    ent_attr = "Entrance_Open" if cmds.attributeQuery("Entrance_Open", node=ctrl, exists=True) else "VaginaOpen"
    auto_attr = "Auto_Dilate" if cmds.attributeQuery("Auto_Dilate", node=ctrl, exists=True) else "Zidong_Kaihe"
    rad_attr = "Trigger_Radius" if cmds.attributeQuery("Trigger_Radius", node=ctrl, exists=True) else "Chufa_BanJing"
    ring_gains = (0.62, 0.90, 1.12, 1.12, 1.10, 0.75) if rim_info else (0.95, 1.05, 1.10, 1.10, 1.10, 0.75)

    auto_md0_plug: Optional[str] = None
    for i, (j, pos_g) in enumerate(zip(jnts, pos_grps)):
        pma = cmds.createNode("plusMinusAverage", name=f"{prefix}_Canal_Sum_{i:02d}")
        idx_in = 0
        if probe and cmds.objExists(probe) and cmds.attributeQuery(auto_attr, node=ctrl, exists=True):
            db = cmds.createNode("distanceBetween", name=f"{prefix}_Canal_DB_{i:02d}")
            cmds.connectAttr(f"{probe}.worldMatrix[0]", f"{db}.inMatrix1", force=True)
            cmds.connectAttr(f"{pos_g}.worldMatrix[0]", f"{db}.inMatrix2", force=True)
            sr = cmds.createNode("setRange", name=f"{prefix}_Canal_SR_{i:02d}")
            cmds.setAttr(f"{sr}.minX", 1.0)
            cmds.setAttr(f"{sr}.maxX", 0.0)
            cmds.setAttr(f"{sr}.oldMinX", 0.0)
            cmds.connectAttr(f"{ctrl}.{rad_attr}", f"{sr}.oldMaxX", force=True)
            cmds.connectAttr(f"{db}.distance", f"{sr}.valueX", force=True)
            md_auto = cmds.createNode("multiplyDivide", name=f"{prefix}_Canal_AutoMD_{i:02d}")
            cmds.connectAttr(f"{sr}.outValueX", f"{md_auto}.input1X", force=True)
            cmds.connectAttr(f"{ctrl}.{auto_attr}", f"{md_auto}.input2X", force=True)
            cmds.connectAttr(f"{md_auto}.outputX", f"{pma}.input1D[{idx_in}]", force=True)
            if i == 0:
                auto_md0_plug = f"{md_auto}.outputX"
            idx_in += 1
        open_n = _norm_ctrl_attr(prefix, ctrl, open_attr)
        if open_n:
            cmds.connectAttr(open_n, f"{pma}.input1D[{idx_in}]", force=True)
            idx_in += 1
        include_ent = (i == 1) if rim_info else (i <= 1)
        if include_ent:
            ent_n = _norm_ctrl_attr(prefix, ctrl, ent_attr)
            if ent_n:
                cmds.connectAttr(ent_n, f"{pma}.input1D[{idx_in}]", force=True)

        clp = cmds.createNode("clamp", name=f"{prefix}_Canal_Clp_{i:02d}")
        cmds.setAttr(f"{clp}.minR", 0.0)
        cmds.setAttr(f"{clp}.maxR", 1.0)
        cmds.connectAttr(f"{pma}.output1D", f"{clp}.inputR", force=True)
        md_sc = cmds.createNode("multiplyDivide", name=f"{prefix}_Canal_ScMD_{i:02d}")
        cmds.connectAttr(f"{clp}.outputR", f"{md_sc}.input1X", force=True)
        cmds.setAttr(f"{md_sc}.input2X", ring_gains[i])
        pma_sc = cmds.createNode("plusMinusAverage", name=f"{prefix}_Canal_ScPMA_{i:02d}")
        cmds.setAttr(f"{pma_sc}.input1D[0]", 1.0)
        cmds.connectAttr(f"{md_sc}.outputX", f"{pma_sc}.input1D[1]", force=True)
        if wave_rad_plug and wave_gain_plug:
            p_add = cmds.createNode("plusMinusAverage", name=f"{prefix}_Canal_PulseAdd_{i:02d}")
            cmds.connectAttr(wave_rad_plug, f"{p_add}.input1D[0]", force=True)
            # 0.85 rad lag per ring expressed in degrees for `sin.input` (doubleAngle)
            cmds.setAttr(f"{p_add}.input1D[1]", -i * 48.7014)
            p_sin = cmds.createNode("sin", name=f"{prefix}_Canal_PulseSin_{i:02d}")
            cmds.connectAttr(f"{p_add}.output1D", f"{p_sin}.input", force=True)
            p_out = cmds.createNode("multiplyDivide", name=f"{prefix}_Canal_PulseOut_{i:02d}")
            cmds.connectAttr(f"{p_sin}.output", f"{p_out}.input1X", force=True)
            cmds.connectAttr(wave_gain_plug, f"{p_out}.input2X", force=True)
            # Keep ring 0 gentle so closed-state stays zero poke-through even when BreathPulse is enabled
            md_rg = cmds.createNode("multiplyDivide", name=f"{prefix}_Canal_PulseGain_{i:02d}")
            cmds.connectAttr(f"{p_out}.outputX", f"{md_rg}.input1X", force=True)
            cmds.setAttr(f"{md_rg}.input2X", ring_wave_mults[i])
            cmds.connectAttr(f"{md_rg}.outputX", f"{pma_sc}.input1D[2]", force=True)
        cmds.connectAttr(f"{pma_sc}.output1D", f"{j}.scaleX", force=True)
        cmds.connectAttr(f"{pma_sc}.output1D", f"{j}.scaleZ", force=True)

    # 7. Zero-Destruction Dynamic Procedural Vector UV Opening Cutout (zero PNG dependency!)
    if not standalone_demo and geo_group and body_shaders:
        cut_info = _generate_body_cutout_mask(
            prefix,
            geo_group,
            origin_ws[0],
            frame["cy_bone"],
            origin_ws[2],
            rz_ent,
            hs,
            archetype=frame.get("archetype", "shallow"),
            z_bounds=frame.get("z_bounds"),
            bs_info=frame.get("bs_info"),
        )
        _wire_body_cutout(prefix, ctrl, cut_info, body_shaders, geo_group, auto_md0_plug, canal_mat=mat)
        if isinstance(cut_info, dict) and cut_info.get("mode"):
            tex_paths["cutout_mask"] = cut_info["mode"]
            tex_paths["cutout_info"] = cut_info

    # 8. Attach Pelvis Constraint AFTER Binding (zero double-transform!)
    if not standalone_demo and driver_jnt and cmds.objExists(driver_jnt):
        pc = cmds.parentConstraint(driver_jnt, grp, maintainOffset=True, name=f"{prefix}_Canal_PC")[0]
        cmds.setAttr(f"{pc}.interpType", 2)
        cmds.scaleConstraint(driver_jnt, grp, maintainOffset=True, name=f"{prefix}_Canal_ScaleC")
    elif standalone_demo:
        try:
            cmds.select(grp, replace=True)
            cmds.viewFit()
        except Exception:
            pass

    anus_res = None
    if not standalone_demo and bmap and ctrl and cmds.objExists(ctrl):
        try:
            from .anus_canal_builder import build_anus_internal_canal
            anus_res = build_anus_internal_canal(
                bone_name_to_node=bmap,
                body_shaders=body_shaders,
                geo_group=geo_group,
                root_group=root_group,
                prefix=prefix,
                intimate_ctrl=ctrl,
                skin_rgb=skin_rgb,
            )
        except Exception as exc:
            print(f"[KK_Maya] Anus canal build skipped: {exc}")

    return {
        "group": grp,
        "geo": geo,
        "material": mat,
        "joints": jnts,
        "ctrl": ctrl,
        "probe": probe,
        "textures": tex_paths,
        "metrics": frame,
        "anus_canal": anus_res,
    }
