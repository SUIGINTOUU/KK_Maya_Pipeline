"""Leaf module: refined rectal geometry, PBR tri-maps, UV cutout & pre-skin anus surface rig."""
from __future__ import annotations

import math, os, struct, tempfile, zlib
from typing import Any, Dict, List, Optional, Tuple

import maya.api.OpenMaya as om2
import maya.cmds as cmds
import numpy as np

from .materials import sanitize_maya_name
from .rig_sizing import _set_color, measure_character_metrics


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, float(v)))


def _smooth01(e0: float, e1: float, x: Any) -> Any:
    t = np.clip((x - e0) / max(1e-6, e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _ws_pos(node: str) -> Tuple[float, float, float]:
    p = cmds.xform(node, q=True, ws=True, translation=True)
    return (float(p[0]), float(p[1]), float(p[2]))


def _scene_fps() -> float:
    try:
        import maya.mel as mel
        fps = float(mel.eval("currentTimeUnitToFPS"))
        return fps if fps > 0.0 else 24.0
    except Exception:
        return 24.0


def _mk(ntype: str, name: str, util: bool = False, attrs: Optional[Dict[str, Any]] = None, conns: Optional[List[Tuple[str, str]]] = None) -> str:
    n = cmds.shadingNode(ntype, asUtility=True, name=name) if util else cmds.createNode(ntype, name=name)
    for k, val in (attrs or {}).items():
        if isinstance(val, tuple) and len(val) == 3:
            cmds.setAttr(f"{n}.{k}", *val, type="double3")
        else:
            cmds.setAttr(f"{n}.{k}", val)
    for src, dst in (conns or []):
        cmds.connectAttr(src, f"{n}.{dst}", force=True)
    return n


def _write_png_rgb(path: str, rgb_u8: np.ndarray) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    h, _, _ = rgb_u8.shape
    raw = b"".join(b"\x00" + np.ascontiguousarray(rgb_u8[y]).tobytes() for y in range(h))
    _ck = lambda ct, d: struct.pack(">I", len(d)) + ct + d + struct.pack(">I", zlib.crc32(ct + d) & 0xFFFFFFFF)
    with open(path, "wb") as fp:
        fp.write(b"\x89PNG\r\n\x1a\n" + _ck(b"IHDR", struct.pack(">IIBBBBB", rgb_u8.shape[1], h, 8, 2, 0, 0, 0)) + _ck(b"IDAT", zlib.compress(raw, 6)) + _ck(b"IEND", b""))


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


def _find_body_mesh_and_bs(root_group: Optional[str], part_id_to_bs: Optional[Dict[str, Tuple[str, Dict[str, str]]]] = None) -> Tuple[Optional[str], Optional[str]]:
    cands: List[Tuple[int, str, str]] = []
    if root_group and cmds.objExists(root_group):
        for tr in cmds.listRelatives(root_group, allDescendents=True, type="transform", fullPath=True) or []:
            sh = tr.split("|")[-1].lower()
            if "o_body" not in sh or "dankon" in sh or "dan_f" in sh:
                continue
            shps = [s for s in (cmds.listRelatives(tr, shapes=True, type="mesh", fullPath=True) or []) if not cmds.getAttr(f"{s}.intermediateObject")]
            if shps:
                cands.append((cmds.polyEvaluate(shps[0], vertex=True) or 0, tr, shps[0]))
    if not cands:
        return (None, None)
    _, body_tr, body_shp = max(cands, key=lambda it: it[0])
    skins = [n for n in (cmds.listHistory(body_shp, pruneDagObjects=True) or []) if cmds.nodeType(n) == "skinCluster"]
    hist = cmds.listHistory(skins[0], pruneDagObjects=True) if skins else (cmds.listHistory(body_shp, pruneDagObjects=True) or [])
    bs_nodes = [n for n in (hist or []) if cmds.nodeType(n) == "blendShape" and "shotsculpt" not in n.lower()]
    if bs_nodes:
        return (body_tr, bs_nodes[0])
    if part_id_to_bs:
        for _, (bs_node, _) in part_id_to_bs.items():
            if bs_node and cmds.objExists(bs_node) and "shotsculpt" not in bs_node.lower():
                for g in cmds.blendShape(bs_node, q=True, geometry=True) or []:
                    gf = (cmds.ls(g, long=True) or [g])[0]
                    if gf in (body_shp, body_tr):
                        return (body_tr, bs_node)
    return (body_tr, None)


def _find_body_mesh_shape(geo_group: Optional[str]) -> Optional[str]:
    if not geo_group or not cmds.objExists(geo_group):
        return None
    cands = []
    for tr in cmds.listRelatives(geo_group, allDescendents=True, type="transform", fullPath=True) or []:
        sh = tr.split("|")[-1].lower()
        if "o_body" not in sh or "dankon" in sh or "dan_f" in sh:
            continue
        shps = [s for s in (cmds.listRelatives(tr, shapes=True, type="mesh", fullPath=True) or []) if not cmds.getAttr(f"{s}.intermediateObject")]
        if shps:
            cands.append((cmds.polyEvaluate(shps[0], vertex=True) or 0, shps[0]))
    return max(cands, key=lambda it: it[0])[1] if cands else None


def _find_body_skin_params(prefix: str) -> Optional[str]:
    cands = [n for n in (cmds.ls(type="network") or []) if n.startswith(f"{prefix}_") and n.endswith("_skinParams") and cmds.attributeQuery("SweatGloss", node=n, exists=True)]
    return next((n for n in cands if "body" in n.lower()), cands[0] if cands else None)


def _norm_ctrl_plug(prefix: str, ctrl: str, attr: str, tag: str) -> Optional[str]:
    if not cmds.attributeQuery(attr, node=ctrl, exists=True):
        return None
    mx = float(cmds.addAttr(f"{ctrl}.{attr}", q=True, maxValue=True)) if cmds.addAttr(f"{ctrl}.{attr}", q=True, hasMaxValue=True) else 1.0
    if mx >= 5.0:
        nm = sanitize_maya_name(f"{prefix}_AnusCanal_{tag}NormMD")
        if cmds.objExists(nm):
            return f"{nm}.outputX"
        return f"{_mk('multiplyDivide', nm, attrs={'operation': 2, 'input2X': mx}, conns=[(f'{ctrl}.{attr}', 'input1X')])}.outputX"
    return f"{ctrl}.{attr}"


def _create_tex_file_node(tex_path: str, name_base: str, cs: str, def_rgb: Tuple[float, float, float]) -> str:
    fn = cmds.shadingNode("file", asTexture=True, isColorManaged=True, name=f"{name_base}_file")
    p2d = cmds.shadingNode("place2dTexture", asUtility=True, name=f"{name_base}_p2d")
    for a in ("coverage", "translateFrame", "rotateFrame", "mirrorU", "mirrorV", "stagger", "wrapU", "wrapV", "repeatUV", "offset", "rotateUV", "noiseUV", "vertexUvOne", "vertexUvTwo", "vertexUvThree", "vertexCameraOne"):
        if cmds.attributeQuery(a, node=fn, exists=True):
            cmds.connectAttr(f"{p2d}.{a}", f"{fn}.{a}", force=True)
    for sa, da in (("outUV", "uvCoord"), ("outUvFilterSize", "uvFilterSize")):
        cmds.connectAttr(f"{p2d}.{sa}", f"{fn}.{da}", force=True)
    cmds.setAttr(f"{fn}.defaultColor", *def_rgb, type="double3")
    if tex_path and os.path.isfile(tex_path):
        cmds.setAttr(f"{fn}.fileTextureName", tex_path.replace("\\", "/"), type="string")
    cmds.setAttr(f"{fn}.colorSpace", cs, type="string")
    return fn


def ensure_anus_ctrl_attrs(ctrl: str, hs: float = 1.0) -> None:
    """Idempotently ensure all refined rear-opening & animation attrs exist on `ctrl`."""
    if not ctrl or not cmds.objExists(ctrl):
        return
    specs: List[Tuple[str, str, Dict[str, Any]]] = [
        ("AnusOpen", "后庭开合", {"attributeType": "double", "min": 0.0, "max": 10.0, "defaultValue": 0.0}),
        ("AnusCanal_Dilate", "直肠内部扩张", {"attributeType": "double", "min": 0.0, "max": 10.0, "defaultValue": 0.0}),
        ("AnusEversion", "后庭外翻紧缩", {"attributeType": "double", "min": -1.0, "max": 1.0, "defaultValue": 0.0}),
        ("AnusOpenMode", "后庭开合模式", {"attributeType": "enum", "enumName": "SphincterTwist:Normal", "defaultValue": 0}),
        ("Anus_Zidong_Kaihe", "后庭近距自动开合", {"attributeType": "bool", "defaultValue": False}),
        ("Anus_Chufa_BanJing", "后庭触发半径", {"attributeType": "double", "min": 0.5, "max": 50.0, "defaultValue": round(6.5 * hs, 3)}),
        ("Anus_Chufa_Xianshi", "显示后庭触发器", {"attributeType": "bool", "defaultValue": False}),
        ("Anus_BreathPulse_Enable", "后庭独立蠕动", {"attributeType": "bool", "defaultValue": False}),
        ("Anus_BreathPulse_Rate", "后庭蠕动频率", {"attributeType": "double", "min": 0.1, "max": 4.0, "defaultValue": 0.85}),
        ("Anus_BreathPulse_Amp", "后庭蠕动幅度", {"attributeType": "double", "min": 0.0, "max": 1.0, "defaultValue": 0.40}),
        ("ShowAnusTweakers", "显示后庭微调控", {"attributeType": "bool", "defaultValue": False}),
        ("AnusCutout_Mode", "后庭自动挖空", {"attributeType": "enum", "enumName": "Off:AutoOpen:AlwaysOpen", "defaultValue": 1}),
        ("AnusCanal_Visible", "显示直肠通道", {"attributeType": "bool", "defaultValue": True}),
        ("AnusCanal_Opacity", "直肠通道透明度", {"attributeType": "double", "min": 0.15, "max": 1.0, "defaultValue": 1.0}),
        ("AnusCanal_InnerGlow", "直肠内壁柔光", {"attributeType": "double", "min": 0.0, "max": 1.0, "defaultValue": 0.72}),
    ]
    for ln, nn, kw in specs:
        if not cmds.attributeQuery(ln, node=ctrl, exists=True):
            cmds.addAttr(ctrl, longName=ln, niceName=nn, keyable=True, **kw)


def ensure_anus_textures(prefix: str, skin_rgb: Tuple[float, float, float]) -> Dict[str, str]:
    """Generate 512x512 seamless-in-U skin-matched rectal PBR tri-maps."""
    safe = sanitize_maya_name(prefix or "KK_Char")
    tdir = os.path.join(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir(), "KK_Maya_Pipeline", "canal_textures", safe)
    paths = {k: os.path.join(tdir, f"{safe}_anus_{k}.png") for k in ("albedo", "normal", "roughness")}
    sz = 512
    u = np.linspace(0.0, 1.0, sz, endpoint=False, dtype=np.float32)[None, :]
    v = np.linspace(0.0, 1.0, sz, dtype=np.float32)[:, None]
    th = 2.0 * np.pi * u
    ent = np.exp(-((v / 0.28) ** 2)).astype(np.float32)
    amp = _smooth01(0.22, 0.42, v) * (1.0 - 0.55 * _smooth01(0.78, 1.0, v))
    h = ent * (0.42 * np.cos(6.0 * th) + 0.20 * np.cos(12.0 * th + 0.12))
    h += amp * (0.34 * np.cos(5.0 * th + 0.22 * np.sin(2.0 * np.pi * v * 1.8)) + 0.28 * np.sin(2.0 * np.pi * v * 4.0 + 0.32 * np.cos(3.0 * th)))
    val = np.clip(-h, 0.0, 1.5)
    sr, sg, sb = skin_rgb
    c0 = np.array([_clamp(sr * 0.95, 0.28, 0.94), _clamp(sg * 0.86, 0.22, 0.84), _clamp(sb * 0.84, 0.22, 0.82)], dtype=np.float32)
    c1, c2, c3 = np.array([0.68, 0.34, 0.33], np.float32), np.array([0.48, 0.18, 0.20], np.float32), np.array([0.24, 0.06, 0.08], np.float32)
    t1, t2, t3 = _smooth01(0.06, 0.28, v)[..., None], _smooth01(0.26, 0.64, v)[..., None], _smooth01(0.62, 0.98, v)[..., None]
    alb = ((c0 * (1.0 - t1) + c1 * t1) * (1.0 - t2) + c2 * t2) * (1.0 - t3) + c3 * t3
    ao = 1.0 - 0.24 * np.clip(val * (0.65 * ent + 0.45 * amp), 0.0, 1.0)
    _write_png_rgb(paths["albedo"], np.flipud((np.clip(alb * ao[..., None], 0.0, 1.0) * 255.0).astype(np.uint8)))
    du, dv = 0.5 * (np.roll(h, -1, axis=1) - np.roll(h, 1, axis=1)) * 5.0, np.gradient(h, axis=0) * 5.0
    inv = 1.0 / np.sqrt(du * du + dv * dv + 1.0 + 1e-8)
    nrm = np.stack([-du * inv * 0.5 + 0.5, -dv * inv * 0.5 + 0.5, inv * 0.5 + 0.5], axis=-1)
    _write_png_rgb(paths["normal"], np.flipud(np.clip(nrm * 255.0, 0.0, 255.0).astype(np.uint8)))
    rgh = np.clip(0.48 * (1.0 - _smooth01(0.06, 0.62, v)) + 0.18 * _smooth01(0.06, 0.62, v) - 0.05 * np.clip(val, 0.0, 1.0), 0.12, 0.64)
    _write_png_rgb(paths["roughness"], np.flipud(np.repeat((rgh * 255.0).astype(np.uint8)[..., None], 3, axis=-1)))
    return paths


def _find_anus_plug_shell(fn: om2.MFnMesh, pts: Any, ax: float, ay: float, az: float, hs: float) -> Optional[List[int]]:
    """Find detached anus plug cap shell (10..120 verts) seated inside the main body rim."""
    n_pts = len(pts)
    p_cnts, p_vts = fn.getVertices()
    adj: List[List[int]] = [[] for _ in range(n_pts)]
    pos = 0
    for fc in p_cnts:
        fvs = [int(p_vts[pos + k]) for k in range(fc)]
        for k in range(fc):
            u, w = fvs[k], fvs[(k + 1) % fc]
            adj[u].append(w); adj[w].append(u)
        pos += fc
    seen = bytearray(n_pts)
    best: Optional[Tuple[int, List[int]]] = None
    for i in range(n_pts):
        if seen[i]:
            continue
        q, comp = [i], []
        seen[i] = 1
        while q:
            u = q.pop(); comp.append(u)
            for nb in adj[u]:
                if not seen[nb]:
                    seen[nb] = 1; q.append(nb)
        if 10 <= len(comp) <= 120:
            near_cnt = sum(1 for v in comp if math.hypot(pts[v].x - ax, pts[v].z - az) <= 0.45 * hs and abs(pts[v].y - ay) <= 0.8 * hs)
            if near_cnt >= 4 and (best is None or near_cnt > best[0]):
                best = (near_cnt, comp)
    return best[1] if best is not None else None


def _build_rim_y_bins(rim_pts: List[Tuple[float, float, float]], cx: float, oy: float, cz: float, n_bins: int = 16) -> List[float]:
    bins: List[List[float]] = [[] for _ in range(n_bins)]
    for x, y, z in rim_pts:
        ang = math.atan2(z - cz, x - cx)
        bi = int(((ang + math.pi) / (2.0 * math.pi)) * n_bins) % n_bins
        bins[bi].append(y - oy)
    vals: List[Optional[float]] = [max(b) if b else None for b in bins]
    valid = [i for i, v in enumerate(vals) if v is not None]
    if not valid:
        return [0.0] * n_bins
    out: List[float] = [0.0] * n_bins
    for i in range(n_bins):
        if vals[i] is not None:
            out[i] = float(vals[i])
        else:
            prev_i = next((i - k) % n_bins for k in range(1, n_bins + 1) if vals[(i - k) % n_bins] is not None)
            next_i = next((i + k) % n_bins for k in range(1, n_bins + 1) if vals[(i + k) % n_bins] is not None)
            dp = (i - prev_i) % n_bins
            dn = (next_i - i) % n_bins
            tot = max(1, dp + dn)
            out[i] = float(vals[prev_i]) * (dn / tot) + float(vals[next_i]) * (dp / tot)
    return [0.25 * out[(i - 1) % n_bins] + 0.5 * out[i] + 0.25 * out[(i + 1) % n_bins] for i in range(n_bins)]


def _sample_rim_y(rim_y_bins: Optional[List[float]], theta: float) -> float:
    if not rim_y_bins:
        return 0.0
    nb = len(rim_y_bins)
    ang = ((theta + math.pi) % (2.0 * math.pi))
    f = (ang / (2.0 * math.pi)) * nb
    i0 = int(f) % nb
    frac = f - int(f)
    return rim_y_bins[i0] * (1.0 - frac) + rim_y_bins[(i0 + 1) % nb] * frac


def detect_anus_uv_cutout(geo_group: Optional[str], ax: float, ay: float, az: float, hs: float) -> Optional[Dict[str, float]]:
    """Plug-scoped UV ellipse cutout strictly inside the anus plug rim so buttocks stay 100% opaque."""
    body_shp = _find_body_mesh_shape(geo_group)
    if not body_shp:
        return None
    sel = om2.MSelectionList(); sel.add(body_shp)
    fn = om2.MFnMesh(sel.getDagPath(0))
    pts, (u_arr, v_arr) = fn.getPoints(om2.MSpace.kWorld), fn.getUVs()
    if len(pts) == 0 or len(u_arr) == 0:
        return None
    (uv_cnts, uv_ids), (p_cnts, p_vts) = fn.getAssignedUVs(), fn.getVertices()
    vd = np.array([math.sqrt((p.x - ax) ** 2 + (p.y - ay) ** 2 + (p.z - az) ** 2) for p in pts], dtype=np.float64)
    rows: List[Tuple[int, float, float]] = []
    pos = 0
    for fc, uc in zip(p_cnts, uv_cnts):
        if uc == fc:
            for k in range(fc):
                ui = uv_ids[pos + k]
                if 0 <= ui < len(u_arr):
                    rows.append((int(p_vts[pos + k]), float(u_arr[ui]), float(v_arr[ui])))
        pos += fc
    plug_v = _find_anus_plug_shell(fn, pts, ax, ay, az, hs)
    if plug_v is not None:
        pset = set(plug_v)
        p_uvs = [(u, v) for vid, u, v in rows if vid in pset]
        if len(p_uvs) < 6:
            return None
        ui = np.array([c[0] for c in p_uvs]); vi = np.array([c[1] for c in p_uvs])
        u0, u1, v0, v1 = float(ui.min()), float(ui.max()), float(vi.min()), float(vi.max())
        u_mid, v_mid = 0.5 * (u0 + u1), 0.5 * (v0 + v1)
        du = _clamp(0.72 * 0.5 * (u1 - u0), 0.0022, 0.0062)
        dv = _clamp(0.72 * 0.5 * (v1 - v0), 0.0022, 0.0064)
        if any(((u - u_mid) / du) ** 2 + ((v - v_mid) / dv) ** 2 <= 1.05 for vid, u, v in rows if vd[vid] > 2.2 * hs):
            return None
        return {"u_mid": u_mid, "v_mid": v_mid, "du": du, "dv": dv, "inliers": float(len(plug_v)), "has_plug": 1.0}
    core = [(u, v) for vid, u, v in rows if math.hypot(pts[vid].x - ax, pts[vid].z - az) <= 0.34 * hs and abs(pts[vid].y - ay) <= 0.8 * hs]
    if len(core) < 6:
        return None
    us, vs = np.array([c[0] for c in core]), np.array([c[1] for c in core])
    keep = (np.abs(us - float(np.median(us))) < 0.020) & (np.abs(vs - float(np.median(vs))) < 0.020)
    if int(keep.sum()) < 4:
        return None
    ui, vi = us[keep], vs[keep]
    u0, u1, v0, v1 = float(ui.min()), float(ui.max()), float(vi.min()), float(vi.max())
    u_mid, v_mid = 0.5 * (u0 + u1), 0.5 * (v0 + v1)
    du, dv = _clamp(0.40 * (u1 - u0), 0.0018, 0.0055), _clamp(0.40 * (v1 - v0), 0.0018, 0.0055)
    if any(((u - u_mid) / du) ** 2 + ((v - v_mid) / dv) ** 2 <= 1.05 for vid, u, v in rows if vd[vid] > 2.2 * hs):
        return None
    return {"u_mid": u_mid, "v_mid": v_mid, "du": du, "dv": dv, "inliers": float(int(keep.sum())), "has_plug": 0.0}


def measure_anus_frame(bmap: Dict[str, str], geo_group: Optional[str]) -> Optional[Dict[str, Any]]:
    _fj = lambda *ns: next((bmap[n] for n in ns if bmap.get(n) and cmds.objExists(bmap[n])), None)
    j_skin = _fj("cf_s_ana", "cf_j_ana")
    if not j_skin:
        return None
    hs = measure_character_metrics(bmap)["h_scale"]
    ax, ay, az = _ws_pos(j_skin)
    vag_b = _fj("cf_J_Vagina_B")
    max_fwd = 1.05 * hs
    if vag_b and cmds.objExists(vag_b):
        max_fwd = _clamp(0.62 * max(0.0, _ws_pos(vag_b)[2] - az), 0.42 * hs, 1.05 * hs)
    canal_len, tilt_deg = 8.8 * hs, 2.0
    cx, oy, cz = ax, ay + 0.08 * hs, az
    r_rim_x, r_rim_z = 0.46 * hs, 0.44 * hs
    rx_ent, rz_ent = 0.42 * hs, 0.40 * hs
    rim_y_bins: Optional[List[float]] = None
    body_shp = _find_body_mesh_shape(geo_group)
    if body_shp:
        sel = om2.MSelectionList(); sel.add(body_shp)
        fn = om2.MFnMesh(sel.getDagPath(0))
        pts = fn.getPoints(om2.MSpace.kWorld)
        plug_v = _find_anus_plug_shell(fn, pts, ax, ay, az, hs)
        if plug_v is not None:
            p_rs = [(math.hypot(pts[v].x - ax, pts[v].z - az), v) for v in plug_v]
            max_r = max(r for r, _ in p_rs)
            rim_pts = [(pts[v].x, pts[v].y, pts[v].z) for r, v in p_rs if r >= 0.72 * max_r]
            if len(rim_pts) >= 4:
                cx = float(np.mean([p[0] for p in rim_pts]))
                cz = float(np.mean([p[2] for p in rim_pts]))
                oy = float(np.min([p[1] for p in rim_pts]))
                r_rim_x = max(abs(p[0] - cx) for p in rim_pts)
                r_rim_z = max(abs(p[2] - cz) for p in rim_pts)
                rx_ent = _clamp(0.90 * r_rim_x, 0.36 * hs, 0.46 * hs)
                rz_ent = _clamp(0.88 * r_rim_z, 0.34 * hs, 0.44 * hs)
                rim_y_bins = _build_rim_y_bins(rim_pts, cx, oy, cz, 16)
        else:
            rim_pts = [(p.x, p.y, p.z) for p in pts if 0.30 * hs <= math.hypot(p.x - ax, p.z - az) <= 0.55 * hs and abs(p.y - ay) <= 0.8 * hs]
            if rim_pts:
                oy = float(np.min([p[1] for p in rim_pts]))
                rim_y_bins = _build_rim_y_bins(rim_pts, cx, oy, cz, 16)
        # Body back-wall safety guard for super-thin characters (keep bore near vertical, zero cleft poke!)
        for y_rel in (2.0 * hs, 4.5 * hs, 7.0 * hs, canal_len):
            yv = oy + y_rel
            bzs = [p.z for p in pts if abs(p.x - cx) <= 1.8 * hs and abs(p.y - yv) <= 1.2 * hs]
            if bzs:
                z_min = float(min(bzs))
                z_axis = cz - y_rel * math.sin(math.radians(tilt_deg))
                if z_axis - z_min < 1.8 * hs:
                    sin_max = (cz - (z_min + 1.8 * hs)) / max(1e-4, y_rel)
                    tilt_deg = _clamp(min(tilt_deg, math.degrees(math.asin(_clamp(sin_max, -0.5, 0.5)))), 0.0, 5.0)
    return {
        "hs": hs, "ax": cx, "ay": oy, "az": cz, "origin_ws": (cx, oy, cz),
        "rx_ent": rx_ent, "rz_ent": rz_ent, "r_rim_x": r_rim_x, "r_rim_z": r_rim_z,
        "rim_y_bins": rim_y_bins, "canal_len": canal_len, "tilt_back_deg": tilt_deg,
        "max_fwd": max_fwd, "vag_b": vag_b, "j_skin": j_skin,
        "driver_jnt": _fj("cf_j_hips", "cm_j_hips", "cf_j_waist02", "cm_j_waist02"),
    }


def build_anus_mesh_world(name: str, parent_grp: Optional[str], m_grp: om2.MMatrix, hs: float, rx_e: float, rz_e: float, length: float, tilt_deg: float, n_u: int = 24, n_v: int = 20, rim_y_bins: Optional[List[float]] = None) -> str:
    """Build lightweight inward-facing 24x20 straight rectal tube with saddle-conformed collar."""
    pts = om2.MPointArray()
    rx_a, rz_a, sin_t = 0.62 * hs, 0.60 * hs, math.sin(math.radians(tilt_deg))
    tuck_y = (0.20 * hs) if rim_y_bins else 0.0
    for r in range(n_v):
        t = r / float(n_v)
        w = float(_smooth01(0.0, 0.16, t))
        neck = 1.0 - 0.06 * math.exp(-(((t - 0.10) / 0.08) ** 2))
        fundus = math.sqrt(max(0.05, 1.0 - ((t - 0.82) / 0.18) ** 2)) if t > 0.82 else 1.0
        rx, rz = (rx_e * (1.0 - w) + rx_a * w) * neck * fundus, (rz_e * (1.0 - w) + rz_a * w) * neck * fundus
        ve = float(_smooth01(0.24, 0.42, t)) * (1.0 - float(_smooth01(0.76, 0.90, t)))
        lvl = 1.0 - float(_smooth01(0.0, 0.22, t))
        ly = t * length
        for c in range(n_u):
            th = 2.0 * math.pi * c / float(n_u)
            mod = 1.0 - 0.025 * ve * (0.5 + 0.5 * math.sin(2.0 * np.pi * 2.5 * t + 0.4 * math.cos(2.0 * th)))
            lz = rz * mod * math.sin(th)
            rim_dy = (_sample_rim_y(rim_y_bins, th) + tuck_y) if rim_y_bins else 0.0
            pts.append(om2.MPoint(rx * mod * math.cos(th), ly + lvl * (rim_dy - lz * sin_t), lz) * m_grp)
    pts.append(om2.MPoint(0.0, length, 0.0) * m_grp)
    apex, pc, con, uvi = n_v * n_u, om2.MIntArray(), om2.MIntArray(), om2.MIntArray()
    u_arr = [c / float(n_u) for _ in range(n_v + 1) for c in range(n_u + 1)]
    v_arr = [r / float(n_v) for r in range(n_v + 1) for _ in range(n_u + 1)]
    for r in range(n_v - 1):
        for c in range(n_u):
            cn = (c + 1) % n_u; pc.append(4)
            for vi in (r * n_u + c, r * n_u + cn, (r + 1) * n_u + cn, (r + 1) * n_u + c): con.append(vi)
            for ui in (r * (n_u + 1) + c, r * (n_u + 1) + c + 1, (r + 1) * (n_u + 1) + c + 1, (r + 1) * (n_u + 1) + c): uvi.append(ui)
    for c in range(n_u):
        pc.append(3)
        for vi in ((n_v - 1) * n_u + c, (n_v - 1) * n_u + ((c + 1) % n_u), apex): con.append(vi)
        for ui in ((n_v - 1) * (n_u + 1) + c, (n_v - 1) * (n_u + 1) + c + 1, n_v * (n_u + 1) + c): uvi.append(ui)
    pf = cmds.ls(parent_grp, long=True)[0] if (parent_grp and cmds.objExists(parent_grp)) else None
    xf = cmds.createNode("transform", name=name, parent=pf) if pf else cmds.createNode("transform", name=name)
    xf_f = f"{pf}|{xf.split('|')[-1]}" if pf else f"|{xf.split('|')[-1]}"
    cmds.setAttr(f"{xf_f}.inheritsTransform", 0)
    sel = om2.MSelectionList(); sel.add(xf_f)
    mfn = om2.MFnMesh(); shp = mfn.create(pts, pc, con, parent=sel.getDependNode(0))
    mfn.setName(f"{name}Shape"); mfn.setUVs(u_arr, v_arr); mfn.assignUVs(pc, uvi); mfn.updateSurface()
    cmds.setAttr(f"{om2.MDagPath.getAPathTo(shp).fullPathName()}.doubleSided", 1)
    cmds.polySoftEdge(xf_f, angle=180, ch=False)
    return xf_f


def _get_clean_shape_orig_points(body_tr: str):
    shps = cmds.listRelatives(body_tr, shapes=True, type="mesh", fullPath=True) or []
    active = [s for s in shps if not cmds.getAttr(f"{s}.intermediateObject")]
    if not active:
        return None
    sel_a = om2.MSelectionList(); sel_a.add(active[0])
    fn_act = om2.MFnMesh(sel_a.getDagPath(0))
    inter = sorted([s for s in shps if cmds.getAttr(f"{s}.intermediateObject")], key=lambda s: (0 if (cmds.listConnections(f"{s}.outMesh", s=False, d=True) or cmds.listConnections(f"{s}.worldMesh", s=False, d=True)) else 1, 0 if "orig" in s.split("|")[-1].lower() else 1, s))
    for shp in inter:
        try:
            sel_o = om2.MSelectionList(); sel_o.add(shp)
            pts = om2.MFnMesh(sel_o.getDagPath(0)).getPoints(om2.MSpace.kObject)
            if len(pts) == fn_act.numVertices:
                return pts
        except Exception:
            continue
    return fn_act.getPoints(om2.MSpace.kObject)


def _inject_sparse_bs_target(bs_node: str, target_name: str, deltas_obj: List[Tuple[int, float, float, float]]) -> Optional[str]:
    if not deltas_obj:
        return None
    aliases = cmds.aliasAttr(bs_node, q=True) or []
    w_idx = next((int(aliases[k + 1].split("[")[-1].split("]")[0]) for k in range(0, len(aliases), 2) if aliases[k] == target_name and "[" in aliases[k + 1]), None)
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
    it = f"{bs_node}.inputTarget[0].inputTargetGroup[{w_idx}].inputTargetItem[6000]"
    cmds.setAttr(f"{it}.inputPointsTarget", len(deltas_obj), *[(dx, dy, dz, 1.0) for _, dx, dy, dz in deltas_obj], type="pointArray")
    cmds.setAttr(f"{it}.inputComponentsTarget", len(deltas_obj), *[f"vtx[{v}]" for v, _, _, _ in deltas_obj], type="componentList")
    return f"{bs_node}.{target_name}"


def _reorder_post_bs_pre_skin(mesh_tr: str, deformer: str) -> None:
    shps = [s for s in (cmds.listRelatives(mesh_tr, shapes=True, type="mesh", fullPath=True) or []) if not cmds.getAttr(f"{s}.intermediateObject")]
    if not shps:
        return
    hist = cmds.listHistory(shps[0], pruneDagObjects=True) or []
    skin_n = next((n for n in hist if cmds.nodeType(n) == "skinCluster"), None)
    bs_n = next((n for n in hist if cmds.nodeType(n) == "blendShape" and "shotsculpt" not in n.lower()), None)
    if bs_n and deformer in hist and hist.index(bs_n) < hist.index(deformer):
        cmds.reorderDeformers(deformer, bs_n, mesh_tr)
    if skin_n:
        cmds.reorderDeformers(skin_n, deformer, mesh_tr)
        h2 = cmds.listHistory(shps[0], pruneDagObjects=True) or []
        if deformer in h2 and skin_n in h2 and h2.index(deformer) < h2.index(skin_n):
            cmds.reorderDeformers(deformer, skin_n, mesh_tr)


def cleanup_anus_surface_rig(prefix: str) -> None:
    """Remove rear trigger, BreathPulse clock, tweakers & clusters without touching front canal."""
    for name in (f"{prefix}_Anus_Anchor_LOC", f"{prefix}_Anus_Chufa_LOC", f"{prefix}_AnusTweakers_GRP", f"{prefix}_AnusDeformers_GRP"):
        for hit in cmds.ls(name, long=True) or []:
            if cmds.objExists(hit):
                try:
                    cmds.delete(hit)
                except Exception:
                    pass
    for pat in (f"{prefix}_AnusSurf_*", f"{prefix}_Anus_TWK_*", f"{prefix}_anusMode*", f"{prefix}_anusEv*"):
        for n in cmds.ls(pat) or []:
            if cmds.objExists(n):
                try:
                    cmds.delete(n)
                except Exception:
                    pass


def build_anus_surface_rig(
    root_group: str,
    part_id_to_bs: Optional[Dict[str, Tuple[str, Dict[str, str]]]],
    bone_name_to_node: Dict[str, str],
    geo_group: Optional[str],
    prefix: str,
    ctrl: str,
    hs: float = 1.0,
) -> Dict[str, Any]:
    """Build rear proximity trigger, real-FPS BreathPulse, 4 pre-skin BS & 4 soft rim tweakers."""
    frame = measure_anus_frame(bone_name_to_node, geo_group)
    if not frame or not ctrl or not cmds.objExists(ctrl):
        return {"bs_ok": False, "tweakers": {}, "frame": frame}
    hs = frame["hs"]
    ensure_anus_ctrl_attrs(ctrl, hs)
    cleanup_anus_surface_rig(prefix)
    ax, ay, az = frame["ax"], frame["ay"], frame["az"]
    _, oy, _ = frame["origin_ws"]
    p = f"{prefix}_AnusSurf"
    pg_root = root_group if (root_group and cmds.objExists(root_group)) else None

    # 1. Rear proximity trigger (Anus_Anchor_LOC + selectable Anus_Chufa_LOC)
    anc = cmds.spaceLocator(name=sanitize_maya_name(f"{prefix}_Anus_Anchor_LOC"))[0]
    cmds.xform(anc, ws=True, t=(ax, oy, az))
    if pg_root:
        anc = cmds.parent(anc, pg_root)[0]
    if frame["driver_jnt"] and cmds.objExists(frame["driver_jnt"]):
        cmds.parentConstraint(frame["driver_jnt"], anc, maintainOffset=True)
    cmds.setAttr(f"{anc}.visibility", 0)
    chufa = cmds.spaceLocator(name=sanitize_maya_name(f"{prefix}_Anus_Chufa_LOC"))[0]
    _set_color(chufa, 9, line_width=2.0, on_top=False)
    cmds.xform(chufa, ws=True, t=(ax, oy - 3.5 * hs, az - 14.0 * hs))
    if pg_root:
        chufa = cmds.parent(chufa, pg_root)[0]
    cmds.connectAttr(f"{ctrl}.Anus_Chufa_Xianshi", f"{chufa}.visibility", force=True)
    _disable_on_top(chufa)
    db = _mk("distanceBetween", f"{p}_chufaDist", conns=[(f"{anc}.worldPosition[0]", "point1"), (f"{chufa}.worldPosition[0]", "point2")])
    sr = _mk("setRange", f"{p}_chufaSR", attrs={"minX": 1.0, "maxX": 0.0, "oldMinX": 0.0}, conns=[(f"{ctrl}.Anus_Chufa_BanJing", "oldMaxX"), (f"{db}.distance", "valueX")])
    auto_md = _mk("multiplyDivide", f"{p}_autoMD", conns=[(f"{sr}.outValueX", "input1X"), (f"{ctrl}.Anus_Zidong_Kaihe", "input2X")])
    auto_plug = f"{auto_md}.outputX"

    # 2. Pure-DG rear BreathPulse (independent OR follows global BreathPulse, real-FPS)
    surf_pulse_plug, wave_rad_plug, wave_gain_plug = None, None, None
    if "sin" in (cmds.allNodeTypes() or []):
        has_glob = cmds.attributeQuery("BreathPulse_Enable", node=ctrl, exists=True)
        en_sum = _mk("plusMinusAverage", f"{p}_enSum", conns=[(f"{ctrl}.Anus_BreathPulse_Enable", "input1D[0]")] + ([(f"{ctrl}.BreathPulse_Enable", "input1D[1]")] if has_glob else []))
        en_clp = _mk("clamp", f"{p}_enClp", attrs={"minR": 0.0, "maxR": 1.0}, conns=[(f"{en_sum}.output1D", "inputR")])
        r_cnd = _mk("condition", f"{p}_rateSel", attrs={"operation": 0, "secondTerm": 1.0}, conns=[(f"{ctrl}.Anus_BreathPulse_Enable", "firstTerm"), (f"{ctrl}.Anus_BreathPulse_Rate", "colorIfTrueR")])
        a_cnd = _mk("condition", f"{p}_ampSel", attrs={"operation": 0, "secondTerm": 1.0}, conns=[(f"{ctrl}.Anus_BreathPulse_Enable", "firstTerm"), (f"{ctrl}.Anus_BreathPulse_Amp", "colorIfTrueR")])
        if has_glob:
            cmds.connectAttr(f"{ctrl}.BreathPulse_Rate", f"{r_cnd}.colorIfFalseR", force=True)
            cmds.connectAttr(f"{ctrl}.BreathPulse_Amp", f"{a_cnd}.colorIfFalseR", force=True)
        else:
            cmds.setAttr(f"{r_cnd}.colorIfFalseR", 0.0); cmds.setAttr(f"{a_cnd}.colorIfFalseR", 0.0)
        psec = _mk("multiplyDivide", f"{p}_pSecMD", attrs={"operation": 2, "input2X": _scene_fps()}, conns=[("time1.outTime", "input1X")])
        pfrq = _mk("multiplyDivide", f"{p}_pFreqMD", conns=[(f"{psec}.outputX", "input1X"), (f"{r_cnd}.outColorR", "input2X")])
        wrad = _mk("multiplyDivide", f"{p}_waveRadMD", attrs={"input2X": 360.0}, conns=[(f"{pfrq}.outputX", "input1X")])
        psn = _mk("sin", f"{p}_pSin", conns=[(f"{wrad}.outputX", "input")])
        pnrm = _mk("plusMinusAverage", f"{p}_pNormPMA", attrs={"input1D[0]": 1.0}, conns=[(f"{psn}.output", "input1D[1]")])
        phlf = _mk("multiplyDivide", f"{p}_pHalfMD", attrs={"input2X": 0.5}, conns=[(f"{pnrm}.output1D", "input1X")])
        psq = _mk("multiplyDivide", f"{p}_pSqMD", conns=[(f"{phlf}.outputX", "input1X"), (f"{phlf}.outputX", "input2X")])
        pa = _mk("multiplyDivide", f"{p}_pAmpMD", conns=[(f"{psq}.outputX", "input1X"), (f"{a_cnd}.outColorR", "input2X")])
        pe = _mk("multiplyDivide", f"{p}_pEnMD", conns=[(f"{pa}.outputX", "input1X"), (f"{en_clp}.outputR", "input2X")])
        pg = _mk("multiplyDivide", f"{p}_pulseGainMD", attrs={"input2X": 0.22}, conns=[(f"{pe}.outputX", "input1X")])
        wga = _mk("multiplyDivide", f"{p}_wGainAmpMD", attrs={"input2X": 0.14}, conns=[(f"{a_cnd}.outColorR", "input1X")])
        wgn = _mk("multiplyDivide", f"{p}_waveGainMD", conns=[(f"{wga}.outputX", "input1X"), (f"{en_clp}.outputR", "input2X")])
        surf_pulse_plug, wave_rad_plug, wave_gain_plug = f"{pg}.outputX", f"{wrad}.outputX", f"{wgn}.outputX"

    anus_n = f"{_mk('multiplyDivide', f'{p}_openNormMD', attrs={'operation': 2, 'input2X': 10.0}, conns=[(f'{ctrl}.AnusOpen', 'input1X')])}.outputX"
    eff_sum = _mk("plusMinusAverage", f"{p}_effSum", conns=[(anus_n, "input1D[0]"), (auto_plug, "input1D[1]")] + ([(surf_pulse_plug, "input1D[2]")] if surf_pulse_plug else []))
    eff_clp = _mk("clamp", f"{p}_effClp", attrs={"minR": 0.0, "maxR": 1.0}, conns=[(f"{eff_sum}.output1D", "inputR")])
    eff_plug = f"{eff_clp}.outputR"

    # 3. Four ShapeOrig pre-skin BlendShapes (Sphincter / Normal / Eversion+ / Clench-)
    bs_ok, twk_map = False, {}
    body_tr, bs_node = _find_body_mesh_and_bs(root_group or geo_group, part_id_to_bs)
    pts_obj = _get_clean_shape_orig_points(body_tr) if body_tr else None
    if body_tr and pts_obj is not None and len(pts_obj) > 0:
        m_ws = om2.MMatrix(cmds.xform(body_tr, q=True, ws=True, matrix=True))
        m_inv = m_ws.inverse()
        r_rim_x = float(frame.get("r_rim_x", 0.46 * hs))
        r_rim_z = float(frame.get("r_rim_z", 0.44 * hs))
        r_lat = max(1.65 * hs, 3.2 * r_rim_x)
        r_back = max(1.65 * hs, 3.2 * r_rim_z)
        r_fwd = max(1.15 * hs, 2.35 * r_rim_z)
        d_norm, d_sph, d_evp, d_evn = [], [], [], []
        twk_w: Dict[str, List[Tuple[int, float]]] = {"L": [], "R": [], "F": [], "B": []}
        for vid, p_o in enumerate(pts_obj):
            pw = p_o * m_ws
            dx, dy, dz = pw.x - ax, pw.y - ay, pw.z - az
            if abs(dy - 0.22 * hs) >= 1.20 * hs:
                continue
            r_xz = math.hypot(dx, dz)
            w_fwd = 0.5 * (1.0 + (dz / max(r_xz, 1e-5)))
            r_z_eff = r_back * (1.0 - w_fwd) + r_fwd * w_fwd
            u = math.hypot(dx / r_lat, dz / r_z_eff)
            if u >= 1.15:
                continue
            y_off = abs(dy - 0.22 * hs)
            yf = 1.0 if y_off <= 0.65 * hs else (1.0 - _smooth01(0.65 * hs, 1.20 * hs, y_off))
            if yf <= 1e-4:
                continue
            ux, uz = (dx / r_xz, dz / r_xz) if r_xz > 1e-5 else (0.0, 0.0)
            for tag, d_x, d_z in (("L", 1.0, 0.0), ("R", -1.0, 0.0), ("F", 0.0, 1.0), ("B", 0.0, -1.0)):
                w_d = float(_smooth01(-0.15, 0.85, ux * d_x + uz * d_z)) * math.exp(-(((r_xz - 0.42 * hs) / (0.58 * hs)) ** 2)) * yf
                if w_d > 0.02:
                    twk_w[tag].append((vid, w_d))
            if u >= 1.0:
                continue
            # Strictly monotonic radial map: dr_new/dr >= 1 - 1.80/3 = +0.40 > 0 everywhere (zero flips/tearing!)
            one_m_u2 = (1.0 - u) * (1.0 - u)
            s_rad = 1.80 * one_m_u2 * yf
            dy_n = (0.16 * hs * (1.0 - _smooth01(0.0, 0.42, u)) - 0.03 * hs * math.sin(math.pi * _clamp((u - 0.28) / 0.45, 0.0, 1.0))) * yf
            vo_n = om2.MVector(dx * s_rad, dy_n, dz * s_rad) * m_inv
            d_norm.append((vid, float(vo_n.x), float(vo_n.y), float(vo_n.z)))
            th = math.atan2(dz, dx)
            s_sph = s_rad * (1.0 + 0.06 * math.cos(6.0 * th))
            vo_s = om2.MVector(dx * s_sph, dy_n, dz * s_sph) * m_inv
            d_sph.append((vid, float(vo_s.x), float(vo_s.y), float(vo_s.z)))
            rim_bell = math.sin(math.pi * _clamp((u - 0.22) / 0.52, 0.0, 1.0)) if 0.22 <= u <= 0.74 else 0.0
            ev_b = rim_bell * yf
            if ev_b > 1e-4:
                vo_p = om2.MVector(ux * 0.08 * hs * ev_b, -0.06 * hs * ev_b, uz * 0.08 * hs * ev_b) * m_inv
                d_evp.append((vid, float(vo_p.x), float(vo_p.y), float(vo_p.z)))
            cl_b = one_m_u2 * yf
            if cl_b > 1e-4:
                vo_c = om2.MVector(-0.38 * dx * cl_b, 0.10 * hs * cl_b, -0.38 * dz * cl_b) * m_inv
                d_evn.append((vid, float(vo_c.x), float(vo_c.y), float(vo_c.z)))

        if len(d_norm) >= 8 and len(d_sph) >= 8:
            if not bs_node:
                bs_node = cmds.blendShape(body_tr, frontOfChain=True, name=sanitize_maya_name(f"{prefix}_AnusOpen_BS"))[0]
            p_n = _inject_sparse_bs_target(bs_node, "AnusOpen_Normal", d_norm)
            p_s = _inject_sparse_bs_target(bs_node, "AnusOpen_Sphincter", d_sph)
            for mv, tg, tp in ((0.0, "Sph", p_s), (1.0, "Norm", p_n)):
                if tp:
                    cnd = _mk("condition", f"{prefix}_anusMode{tg}Cond", attrs={"operation": 0, "secondTerm": mv, "colorIfTrueR": 1.0, "colorIfFalseR": 0.0}, conns=[(f"{ctrl}.AnusOpenMode", "firstTerm")])
                    md = _mk("multiplyDivide", f"{prefix}_anusMode{tg}MD", conns=[(f"{cnd}.outColorR", "input1X"), (eff_plug, "input2X")])
                    cmds.connectAttr(f"{md}.outputX", tp, force=True)
            p_ep = _inject_sparse_bs_target(bs_node, "AnusEversion_Pos", d_evp)
            p_en = _inject_sparse_bs_target(bs_node, "AnusEversion_Neg", d_evn)
            if p_ep:
                cmds.connectAttr(f"{_mk('setRange', f'{prefix}_anusEvPosSR', attrs={'minX': 0.0, 'maxX': 1.0, 'oldMinX': 0.0, 'oldMaxX': 1.0}, conns=[(f'{ctrl}.AnusEversion', 'valueX')])}.outValueX", p_ep, force=True)
            if p_en:
                cmds.connectAttr(f"{_mk('setRange', f'{prefix}_anusEvNegSR', attrs={'minX': 1.0, 'maxX': 0.0, 'oldMinX': -1.0, 'oldMaxX': 0.0}, conns=[(f'{ctrl}.AnusEversion', 'valueX')])}.outValueX", p_en, force=True)
            bs_ok = True

        # 4. Four post-BS / pre-skin soft-weighted rim tweakers (Anus_TWK_L/R/F/B)
        twk_grp = cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_AnusTweakers_GRP"), parent=pg_root) if pg_root else cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_AnusTweakers_GRP"))
        def_grp = cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_AnusDeformers_GRP"), parent=pg_root) if pg_root else cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_AnusDeformers_GRP"))
        cmds.setAttr(f"{def_grp}.inheritsTransform", 0); cmds.setAttr(f"{def_grp}.visibility", 0)
        if frame["driver_jnt"] and cmds.objExists(frame["driver_jnt"]):
            cmds.setAttr(f"{cmds.parentConstraint(frame['driver_jnt'], twk_grp, maintainOffset=True)[0]}.interpType", 2)
        vis_srcs = [(f"{ctrl}.ShowAnusTweakers", "input1D[0]")]
        if cmds.attributeQuery("ShowTweakers", node=ctrl, exists=True):
            vis_srcs.append((f"{ctrl}.ShowTweakers", "input1D[1]"))
        vs = _mk("plusMinusAverage", f"{p}_twkVisSum", conns=vis_srcs)
        vc = _mk("clamp", f"{p}_twkVisClp", attrs={"minR": 0.0, "maxR": 1.0}, conns=[(f"{vs}.output1D", "inputR")])
        cmds.connectAttr(f"{vc}.outputR", f"{twk_grp}.visibility", force=True)
        for tag, d_x, d_z in (("L", 1.0, 0.0), ("R", -1.0, 0.0), ("F", 0.0, 1.0), ("B", 0.0, -1.0)):
            wl = twk_w[tag]
            if len(wl) < 2:
                continue
            pos = (ax + d_x * 0.55 * hs, oy - 0.15 * hs, az + d_z * 0.55 * hs)
            t_off = cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_Anus_TWK_{tag}_OFF"), parent=twk_grp)
            cmds.xform(t_off, ws=True, t=pos)
            t_c = cmds.circle(name=sanitize_maya_name(f"{prefix}_Anus_TWK_{tag}"), normal=(0, 1, 0), radius=0.30 * hs, ch=False)[0]
            _set_color(t_c, 20, line_width=1.4, on_top=False)
            t_c = cmds.ls(cmds.parent(t_c, t_off)[0], long=True)[0]
            cmds.setAttr(f"{t_c}.translate", 0.0, 0.0, 0.0)
            c_off = cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_Anus_TWK_{tag}_CL_OFF"), parent=def_grp)
            cmds.xform(c_off, ws=True, t=pos)
            c_drv = cmds.group(empty=True, name=sanitize_maya_name(f"{prefix}_Anus_TWK_{tag}_CL_DRV"), parent=c_off)
            cmds.setAttr(f"{c_drv}.translate", 0.0, 0.0, 0.0)
            cmds.select(clear=True)
            cl_n, _ = cmds.cluster([f"{body_tr}.vtx[{vid}]" for vid, _ in wl], name=sanitize_maya_name(f"{prefix}_Anus_TWK_{tag}_CL"), relative=True, weightedNode=(c_drv, c_drv), bindState=True)
            cmds.select(clear=True)
            _reorder_post_bs_pre_skin(body_tr, cl_n)
            for vid, wv in wl:
                cmds.setAttr(f"{cl_n}.weightList[0].weights[{vid}]", float(wv))
            cmds.connectAttr(f"{t_c}.translate", f"{c_drv}.translate", force=True)
            twk_map[tag] = t_c
        _disable_on_top(twk_grp)

    return {
        "bs_ok": bs_ok, "eff_plug": eff_plug, "auto_plug": auto_plug,
        "wave_rad_plug": wave_rad_plug, "wave_gain_plug": wave_gain_plug,
        "chufa_loc": chufa, "anchor_loc": anc, "tweakers": twk_map, "frame": frame,
    }
