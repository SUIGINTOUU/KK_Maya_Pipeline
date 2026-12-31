"""Distinct rectal internal canal, BG3 sphincter twist, PBR tri-maps & UV cutout."""
from __future__ import annotations

import math, os, struct, tempfile, zlib
from typing import Any, Dict, List, Optional, Tuple
import maya.api.OpenMaya as om2
import maya.api.OpenMayaAnim as oma2
import maya.cmds as cmds
import numpy as np
from .materials import sanitize_maya_name
from .rig_sizing import measure_character_metrics


def _clamp(v: float, lo: float, hi: float) -> float: return max(lo, min(hi, float(v)))
def _smooth01(e0: float, e1: float, x: np.ndarray | float) -> np.ndarray | float:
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
        cmds.setAttr(f"{n}.{k}", *val, type="double3") if isinstance(val, tuple) and len(val) == 3 else cmds.setAttr(f"{n}.{k}", val)
    for src, dst in (conns or []):
        cmds.connectAttr(src, f"{n}.{dst}", force=True)
    return n
def _write_png_rgb(path: str, rgb_u8: np.ndarray) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    h, w, _ = rgb_u8.shape
    raw = b"".join(b"\x00" + np.ascontiguousarray(rgb_u8[y]).tobytes() for y in range(h))
    _ck = lambda ct, d: struct.pack(">I", len(d)) + ct + d + struct.pack(">I", zlib.crc32(ct + d) & 0xFFFFFFFF)
    with open(path, "wb") as fp:
        fp.write(b"\x89PNG\r\n\x1a\n" + _ck(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + _ck(b"IDAT", zlib.compress(raw, 6)) + _ck(b"IEND", b""))
def _find_body_mesh_shape(geo_group: Optional[str]) -> Optional[str]:
    if not geo_group or not cmds.objExists(geo_group):
        return None
    cands = [(cmds.polyEvaluate(s[0], vertex=True) or 0, s[0]) for tr in (cmds.listRelatives(geo_group, allDescendents=True, type="transform", fullPath=True) or []) if "o_body" in (sh := tr.split("|")[-1].lower()) and "dankon" not in sh and "dan_f" not in sh and (s := [x for x in (cmds.listRelatives(tr, shapes=True, type="mesh", fullPath=True) or []) if not cmds.getAttr(f"{x}.intermediateObject")])]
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
        if cmds.objExists(nm): return f"{nm}.outputX"
        md = cmds.createNode("multiplyDivide", name=nm)
        cmds.setAttr(f"{md}.operation", 2); cmds.connectAttr(f"{ctrl}.{attr}", f"{md}.input1X", force=True); cmds.setAttr(f"{md}.input2X", mx)
        return f"{md}.outputX"
    return f"{ctrl}.{attr}"
def _create_tex_file_node(tex_path: str, name_base: str, cs: str, def_rgb: Tuple[float, float, float]) -> str:
    fn = cmds.shadingNode("file", asTexture=True, isColorManaged=True, name=f"{name_base}_file")
    p2d = cmds.shadingNode("place2dTexture", asUtility=True, name=f"{name_base}_p2d")
    for a in ("coverage", "translateFrame", "rotateFrame", "mirrorU", "mirrorV", "stagger", "wrapU", "wrapV", "repeatUV", "offset", "rotateUV", "noiseUV", "vertexUvOne", "vertexUvTwo", "vertexUvThree", "vertexCameraOne"):
        if cmds.attributeQuery(a, node=fn, exists=True): cmds.connectAttr(f"{p2d}.{a}", f"{fn}.{a}", force=True)
    for sa, da in (("outUV", "uvCoord"), ("outUvFilterSize", "uvFilterSize")): cmds.connectAttr(f"{p2d}.{sa}", f"{fn}.{da}", force=True)
    cmds.setAttr(f"{fn}.defaultColor", *def_rgb, type="double3")
    if tex_path and os.path.isfile(tex_path): cmds.setAttr(f"{fn}.fileTextureName", tex_path.replace("\\", "/"), type="string")
    cmds.setAttr(f"{fn}.colorSpace", cs, type="string")
    return fn
def _ensure_anus_textures(prefix: str, skin_rgb: Tuple[float, float, float]) -> Dict[str, str]:
    """Generate 512x512 seamless-in-U brownish-rose / burgundy rectal PBR tri-maps."""
    safe = sanitize_maya_name(prefix or "KK_Char")
    tdir = os.path.join(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir(), "KK_Maya_Pipeline", "canal_textures", safe)
    paths = {k: os.path.join(tdir, f"{safe}_anus_{k}.png") for k in ("albedo", "normal", "roughness")}
    sz = 512
    u = np.linspace(0.0, 1.0, sz, endpoint=False, dtype=np.float32)[None, :]
    v = np.linspace(0.0, 1.0, sz, endpoint=True, dtype=np.float32)[:, None]
    th = 2.0 * np.pi * u
    # Starburst radial sphincter pleats fading into sparse deep rectal folds
    ent = np.exp(-((v / 0.28) ** 2)).astype(np.float32)
    amp = _smooth01(0.22, 0.42, v) * (1.0 - 0.55 * _smooth01(0.78, 1.0, v))
    tw = 0.28 * np.sin(2.0 * np.pi * v * 1.4)
    h = ent * (0.58 * np.cos(6.0 * (th + tw)) + 0.28 * np.cos(12.0 * (th + 0.6 * tw + 0.15)) + 0.14 * np.cos(18.0 * th + 0.4 * np.sin(10.0 * v)))
    h += amp * (0.42 * np.cos(5.0 * th + 0.35 * np.sin(2.0 * np.pi * v * 2.0)) + 0.36 * np.sin(2.0 * np.pi * v * 4.5 + 0.45 * np.cos(3.0 * th)) + 0.08 * np.cos(9.0 * th + 4.0 * np.pi * v))
    val = np.clip(-h, 0.0, 1.5)
    sr, sg, sb = skin_rgb
    c0 = np.array([_clamp(sr * 0.68, 0.18, 0.68), _clamp(sg * 0.48, 0.12, 0.48), _clamp(sb * 0.44, 0.11, 0.44)], dtype=np.float32)
    c1, c2, c3 = np.array([0.48, 0.24, 0.23], np.float32), np.array([0.33, 0.11, 0.12], np.float32), np.array([0.11, 0.03, 0.04], np.float32)
    t1, t2, t3 = _smooth01(0.03, 0.28, v)[..., None], _smooth01(0.24, 0.62, v)[..., None], _smooth01(0.60, 0.98, v)[..., None]
    alb = ((c0 * (1.0 - t1) + c1 * t1) * (1.0 - t2) + c2 * t2) * (1.0 - t3) + c3 * t3
    ao = 1.0 - 0.34 * np.clip(val * (0.75 * ent + 0.55 * amp), 0.0, 1.0)
    _write_png_rgb(paths["albedo"], np.flipud((np.clip(alb * ao[..., None], 0.0, 1.0) * 255.0).astype(np.uint8)))
    du, dv = 0.5 * (np.roll(h, -1, axis=1) - np.roll(h, 1, axis=1)) * 6.0, np.gradient(h, axis=0) * 6.0
    inv = 1.0 / np.sqrt(du * du + dv * dv + 1.0 + 1e-8)
    nrm = np.stack([-du * inv * 0.5 + 0.5, -dv * inv * 0.5 + 0.5, inv * 0.5 + 0.5], axis=-1)
    _write_png_rgb(paths["normal"], np.flipud(np.clip(nrm * 255.0, 0.0, 255.0).astype(np.uint8)))
    rgh = np.clip(0.52 * (1.0 - _smooth01(0.04, 0.65, v)) + 0.20 * _smooth01(0.04, 0.65, v) - 0.06 * np.clip(val, 0.0, 1.0), 0.12, 0.68)
    _write_png_rgb(paths["roughness"], np.flipud(np.repeat((rgh * 255.0).astype(np.uint8)[..., None], 3, axis=-1)))
    return {"albedo": paths["albedo"], "normal": paths["normal"], "roughness": paths["roughness"]}
def _detect_anus_uv_cutout(geo_group: Optional[str], ax: float, ay: float, az: float, hs: float) -> Optional[Dict[str, float]]:
    """Median-filtered vector UV ellipse cutout (rejects stray UV-island outliers like HK416's 2 verts)."""
    body_shp = _find_body_mesh_shape(geo_group)
    if not body_shp:
        return None
    sel = om2.MSelectionList()
    sel.add(body_shp)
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
    core = next((c for rm in (0.55, 0.75) if len(c := [(u, v) for vid, u, v in rows if vd[vid] <= rm * hs]) >= 6), None)
    if not core:
        return None
    us, vs = np.array([c[0] for c in core]), np.array([c[1] for c in core])
    keep = (np.abs(us - float(np.median(us))) < 0.025) & (np.abs(vs - float(np.median(vs))) < 0.025)
    if int(keep.sum()) < 4:
        return None
    ui, vi = us[keep], vs[keep]
    u0, u1, v0, v1 = float(ui.min()), float(ui.max()), float(vi.min()), float(vi.max())
    u_mid, v_mid = 0.5 * (u0 + u1), 0.5 * (v0 + v1)
    du, dv = min(0.0085, max(0.0018, 0.44 * (u1 - u0))), min(0.0075, max(0.0018, 0.44 * (v1 - v0)))
    if any(((u - u_mid) / du) ** 2 + ((v - v_mid) / dv) ** 2 <= 1.05 for vid, u, v in rows if vd[vid] > 2.5 * hs):
        return None
    return {"u_mid": u_mid, "v_mid": v_mid, "du": du, "dv": dv, "inliers": float(int(keep.sum()))}


def _measure_anus_frame(bmap: Dict[str, str], geo_group: Optional[str]) -> Optional[Dict[str, Any]]:
    _fj = lambda *ns: next((bmap[n] for n in ns if bmap.get(n) and cmds.objExists(bmap[n])), None)
    j_skin = _fj("cf_s_ana", "cf_j_ana")
    if not j_skin:
        return None
    hs = measure_character_metrics(bmap)["h_scale"]
    ax, ay, az = _ws_pos(j_skin)
    canal_len, tilt_deg, oy = 10.2 * hs, 24.0, ay + 0.05 * hs
    body_shp = _find_body_mesh_shape(geo_group)
    if body_shp:
        sel = om2.MSelectionList()
        sel.add(body_shp)
        pts = om2.MFnMesh(sel.getDagPath(0)).getPoints(om2.MSpace.kWorld)
        dys = [p.y for p in pts if abs(p.x - ax) <= 0.35 * hs and abs(p.z - az) <= 0.35 * hs and ay - 0.5 * hs <= p.y <= ay + 1.0 * hs]
        if dys:
            oy = min(max(ay + 0.05 * hs, float(np.median(dys)) + 0.05 * hs), ay + 0.40 * hs)
        bzs = [p.z for p in pts if abs(p.x - ax) <= 3.5 * hs and ay + 0.65 * canal_len <= p.y <= ay + canal_len + 1.0 * hs]
        if bzs and (az - canal_len * math.sin(math.radians(tilt_deg))) - float(min(bzs)) < 1.8 * hs:
            sin_max = (az - (float(min(bzs)) + 1.8 * hs)) / max(1e-4, canal_len)
            tilt_deg = _clamp(math.degrees(math.asin(_clamp(sin_max, -0.5, 0.5))), 12.0, 30.0)
    return {"hs": hs, "ax": ax, "ay": ay, "az": az, "origin_ws": (ax, oy, az), "rx_ent": 0.46 * hs, "rz_ent": 0.44 * hs, "canal_len": canal_len, "tilt_back_deg": tilt_deg, "driver_jnt": _fj("cf_j_hips", "cm_j_hips", "cf_j_waist02", "cm_j_waist02")}


def _build_anus_mesh_world(name: str, parent_grp: Optional[str], m_grp: om2.MMatrix, hs: float, rx_e: float, rz_e: float, length: float, tilt_deg: float, n_u: int = 32, n_v: int = 32) -> str:
    """Build inward-facing rectal tube with sculpted 6-lobe sphincter neck widening into ampulla."""
    pts = om2.MPointArray()
    rx_a, rz_a, sin_t = 0.78 * hs, 0.74 * hs, math.sin(math.radians(tilt_deg))
    for r in range(n_v):
        t = r / float(n_v)
        neck = 1.0 - 0.14 * math.exp(-(((t - 0.08) / 0.10) ** 2))
        w = float(_smooth01(0.18, 0.62, t))
        fundus = math.sqrt(max(0.06, 1.0 - ((t - 0.78) / 0.24) ** 2)) if t > 0.78 else 1.0
        rx, rz = (rx_e * (1.0 - w) + rx_a * w) * neck * fundus, (rz_e * (1.0 - w) + rz_a * w) * neck * fundus
        le, ve, lvl = math.exp(-((t / 0.24) ** 2)), float(_smooth01(0.28, 0.44, t)) * (1.0 - float(_smooth01(0.84, 0.96, t))), 1.0 - float(_smooth01(0.0, 0.16, t))
        ly, zc = t * length, -0.30 * hs * math.sin(math.pi * t)
        for c in range(n_u):
            th = 2.0 * math.pi * c / float(n_u)
            mod = (1.0 - 0.16 * le * (0.5 + 0.5 * math.cos(6.0 * th))) * (1.0 - 0.06 * ve * (0.5 + 0.5 * math.sin(2.0 * math.pi * 3.0 * t + 0.6 * math.cos(2.0 * th))))
            lz = rz * mod * math.sin(th) + zc
            pts.append(om2.MPoint(rx * mod * math.cos(th), ly + lvl * (-lz * sin_t), lz) * m_grp)
    pts.append(om2.MPoint(0.0, length, 0.0) * m_grp)
    apex, pc, con, uvi = n_v * n_u, om2.MIntArray(), om2.MIntArray(), om2.MIntArray()
    u_arr = [c / float(n_u) for _ in range(n_v + 1) for c in range(n_u + 1)]
    v_arr = [r / float(n_v) for r in range(n_v + 1) for _ in range(n_u + 1)]
    for r in range(n_v - 1):
        for c in range(n_u):
            cn = (c + 1) % n_u
            pc.append(4)
            for v_i in (r * n_u + c, r * n_u + cn, (r + 1) * n_u + cn, (r + 1) * n_u + c): con.append(v_i)
            for u_i in (r * (n_u + 1) + c, r * (n_u + 1) + c + 1, (r + 1) * (n_u + 1) + c + 1, (r + 1) * (n_u + 1) + c): uvi.append(u_i)
    for c in range(n_u):
        pc.append(3)
        for v_i in ((n_v - 1) * n_u + c, (n_v - 1) * n_u + ((c + 1) % n_u), apex): con.append(v_i)
        for u_i in ((n_v - 1) * (n_u + 1) + c, (n_v - 1) * (n_u + 1) + c + 1, n_v * (n_u + 1) + c): uvi.append(u_i)
    pf = cmds.ls(parent_grp, long=True)[0] if (parent_grp and cmds.objExists(parent_grp)) else None
    xf = cmds.createNode("transform", name=name, parent=pf) if pf else cmds.createNode("transform", name=name)
    xf_f = f"{pf}|{xf.split('|')[-1]}" if pf else f"|{xf.split('|')[-1]}"
    cmds.setAttr(f"{xf_f}.inheritsTransform", 0)
    sel = om2.MSelectionList()
    sel.add(xf_f)
    mfn = om2.MFnMesh()
    shp = mfn.create(pts, pc, con, parent=sel.getDependNode(0))
    mfn.setName(f"{name}Shape")
    mfn.setUVs(u_arr, v_arr)
    mfn.assignUVs(pc, uvi)
    mfn.updateSurface()
    cmds.setAttr(f"{om2.MDagPath.getAPathTo(shp).fullPathName()}.doubleSided", 1)
    cmds.polySoftEdge(xf_f, angle=180, ch=False)
    return xf_f


def _wire_anus_cutout(prefix: str, ctrl: str, anus_norm: str, cut_info: Optional[Dict[str, float]], body_shaders: Optional[List[str]], geo_group: Optional[str], mat: str) -> None:
    """Multiply rear UV ellipse cutout cleanly onto body opacity/emission without disturbing front cutout."""
    p = f"{prefix}_AnusCanal"
    ocl = _mk("clamp", f"{p}_CutOpenClp", attrs={"minR": 0.0, "maxR": 1.0}, conns=[(anus_norm, "inputR")])
    gsr = _mk("setRange", f"{p}_GlowSR", attrs={"oldMinX": 0.05, "oldMaxX": 0.65, "minX": 0.06, "maxX": 0.32}, conns=[(f"{ocl}.outputR", "valueX")])
    cmds.connectAttr(f"{gsr}.outValueX", f"{mat}.emission", force=True)
    if not cut_info or not body_shaders:
        return
    if not cmds.attributeQuery("Canal_Cutout_Mode", node=ctrl, exists=True):
        cmds.addAttr(ctrl, longName="Canal_Cutout_Mode", niceName="开口自动挖空", attributeType="enum", enumName="Off:AutoOpen:AlwaysOpen", defaultValue=1, keyable=True)
    osr = _mk("setRange", f"{p}_CutOpenSR", attrs={"oldMinX": 0.02, "oldMaxX": 0.12, "minX": 0.0, "maxX": 1.0}, conns=[(f"{ocl}.outputR", "valueX")])
    ag = _mk("condition", f"{p}_CutAutoGate", attrs={"operation": 0, "secondTerm": 1.0, "colorIfFalseR": 0.0}, conns=[(f"{ctrl}.Canal_Cutout_Mode", "firstTerm"), (f"{osr}.outValueX", "colorIfTrueR")])
    lg = _mk("condition", f"{p}_CutAlwaysGate", attrs={"operation": 0, "secondTerm": 2.0, "colorIfTrueR": 1.0, "colorIfFalseR": 0.0}, conns=[(f"{ctrl}.Canal_Cutout_Mode", "firstTerm")])
    es = _mk("plusMinusAverage", f"{p}_CutEffSum", conns=[(f"{ag}.outColorR", "input1D[0]"), (f"{lg}.outColorR", "input1D[1]")])
    ec = _mk("clamp", f"{p}_CutEffClp", attrs={"minR": 0.0, "maxR": 1.0}, conns=[(f"{es}.output1D", "inputR")])
    si = cmds.shadingNode("samplerInfo", asUtility=True, name=f"{p}_CutUVSI")
    sub = _mk("plusMinusAverage", f"{p}_CutUVSub", util=True, attrs={"operation": 2, "input2D[1].input2Dx": float(cut_info["u_mid"]), "input2D[1].input2Dy": float(cut_info["v_mid"])}, conns=[(f"{si}.uvCoord.uCoord", "input2D[0].input2Dx"), (f"{si}.uvCoord.vCoord", "input2D[0].input2Dy")])
    nrm = _mk("multiplyDivide", f"{p}_CutUVNorm", util=True, attrs={"operation": 2, "input2X": max(1e-5, float(cut_info["du"])), "input2Y": max(1e-5, float(cut_info["dv"]))}, conns=[(f"{sub}.output2Dx", "input1X"), (f"{sub}.output2Dy", "input1Y")])
    sq = _mk("multiplyDivide", f"{p}_CutUVSq", util=True, conns=[(f"{nrm}.outputX", "input1X"), (f"{nrm}.outputX", "input2X"), (f"{nrm}.outputY", "input1Y"), (f"{nrm}.outputY", "input2Y")])
    rs = _mk("plusMinusAverage", f"{p}_CutUVRadSum", util=True, conns=[(f"{sq}.outputX", "input1D[0]"), (f"{sq}.outputY", "input1D[1]")])
    sr = _mk("setRange", f"{p}_CutUVSR", util=True, attrs={"oldMinX": 0.25, "oldMaxX": 1.05, "minX": 0.0, "maxX": 1.0}, conns=[(f"{rs}.output1D", "valueX")])
    uvc = _mk("clamp", f"{p}_CutUVClp", util=True, attrs={"minR": 0.0, "maxR": 1.0}, conns=[(f"{sr}.outValueX", "inputR")])
    cbc = _mk("blendColors", f"{p}_CutFactorBC", util=True, attrs={"color2": (1.0, 1.0, 1.0)}, conns=[(f"{uvc}.outputR", "color1R"), (f"{uvc}.outputR", "color1G"), (f"{uvc}.outputR", "color1B"), (f"{ec}.outputR", "blender")])
    for i, shd in enumerate(body_shaders):
        if not shd or not cmds.objExists(shd) or cmds.nodeType(shd) != "standardSurface":
            continue
        opc = cmds.listConnections(f"{shd}.opacity", s=True, d=False, plugs=True) or []
        if opc:
            om = _mk("multiplyDivide", f"{p}_BodyCutOpMul_{i}", util=True, conns=[(opc[0], "input1"), (f"{cbc}.output", "input2")])
            ob = _mk("blendColors", f"{p}_BodyCutOpBC_{i}", util=True, attrs={"color2": (1.0, 1.0, 1.0), "blender": 1.0}, conns=[(f"{om}.output", "color1")])
            cmds.connectAttr(f"{ob}.output", f"{shd}.opacity", force=True)
        else:
            cmds.connectAttr(f"{cbc}.output", f"{shd}.opacity", force=True)
        emc = cmds.listConnections(f"{shd}.emissionColor", s=True, d=False, plugs=True) or []
        if emc:
            em = _mk("multiplyDivide", f"{p}_BodyCutEmMul_{i}", util=True, conns=[(emc[0], "input1"), (f"{cbc}.output", "input2")])
            cmds.connectAttr(f"{em}.output", f"{shd}.emissionColor", force=True)
    bshp = _find_body_mesh_shape(geo_group)
    if bshp and cmds.attributeQuery("aiOpaque", node=bshp, exists=True):
        try:
            cmds.setAttr(f"{bshp}.aiOpaque", 0)
        except Exception:
            pass


def cleanup_previous_anus_canal(prefix: str) -> None:
    """LIFO-unwrap body shader cutouts and remove all `{prefix}_AnusCanal_*` DAG/DG nodes."""
    for shd in cmds.ls(type="standardSurface") or []:
        if not shd.startswith(f"{prefix}_"):
            continue
        opc = cmds.listConnections(f"{shd}.opacity", s=True, d=False, plugs=True) or []
        if opc and opc[0].split(".")[0].startswith(f"{prefix}_AnusCanal_BodyCutOpBC"):
            muls = cmds.listConnections(f"{opc[0].split('.')[0]}.color1", s=True, d=False) or []
            orig = (cmds.listConnections(f"{muls[0]}.input1", s=True, d=False, plugs=True) or [None])[0] if muls else None
            cmds.disconnectAttr(opc[0], f"{shd}.opacity")
            if orig and cmds.objExists(orig.split(".")[0]):
                cmds.connectAttr(orig, f"{shd}.opacity", force=True)
        elif opc and opc[0].split(".")[0].startswith(f"{prefix}_AnusCanal_CutFactorBC"):
            cmds.disconnectAttr(opc[0], f"{shd}.opacity")
            cmds.setAttr(f"{shd}.opacity", 1.0, 1.0, 1.0, type="double3")
        emc = cmds.listConnections(f"{shd}.emissionColor", s=True, d=False, plugs=True) or []
        if emc and emc[0].split(".")[0].startswith(f"{prefix}_AnusCanal_BodyCutEmMul"):
            orig = (cmds.listConnections(f"{emc[0].split('.')[0]}.input1", s=True, d=False, plugs=True) or [None])[0]
            cmds.disconnectAttr(emc[0], f"{shd}.emissionColor")
            if orig and cmds.objExists(orig.split(".")[0]):
                cmds.connectAttr(orig, f"{shd}.emissionColor", force=True)
    for g in (cmds.ls(f"{prefix}_AnusCanal_Geo", long=True) or []) + ([f"{prefix}_AnusCanal_GRP"] if cmds.objExists(f"{prefix}_AnusCanal_GRP") else []):
        if cmds.objExists(g):
            cmds.delete(g)
    for n in cmds.ls(f"{prefix}_AnusCanal_*") or []:
        if cmds.objExists(n):
            try:
                cmds.delete(n)
            except Exception:
                pass


def _build_anus_material(prefix: str, p: str, geo: str, skin_rgb: Tuple[float, float, float]) -> Tuple[str, Dict[str, str]]:
    tex = _ensure_anus_textures(prefix, skin_rgb)
    mat = cmds.shadingNode("standardSurface", asShader=True, name=f"{p}_Mat")
    sg = cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name=f"{p}_Mat_SG")
    cmds.connectAttr(f"{mat}.outColor", f"{sg}.surfaceShader", force=True)
    cmds.setAttr(f"{mat}.base", 0.88)
    cmds.setAttr(f"{mat}.specular", 0.42)
    alb_f = _create_tex_file_node(tex["albedo"], f"{p}_Albedo", "sRGB", (0.36, 0.14, 0.15))
    nrm_f = _create_tex_file_node(tex["normal"], f"{p}_Normal", "Raw", (0.5, 0.5, 1.0))
    rgh_f = _create_tex_file_node(tex["roughness"], f"{p}_Rough", "Raw", (0.36, 0.36, 0.36))
    em_m = _mk("multiplyDivide", f"{p}_EmitFill", util=True, attrs={"input2": (0.68, 0.58, 0.56)}, conns=[(f"{alb_f}.outColor", "input1")])
    b2d = _mk("bump2d", f"{p}_Normal_b2d", util=True, attrs={"bumpInterp": 1, "bumpDepth": 0.90}, conns=[(f"{nrm_f}.outAlpha", "bumpValue")])
    for src, dst in ((f"{alb_f}.outColor", "baseColor"), (f"{em_m}.output", "emissionColor"), (f"{b2d}.outNormal", "normalCamera")):
        cmds.connectAttr(src, f"{mat}.{dst}", force=True)
    sp = _find_body_skin_params(prefix)
    if sp:
        sw = _mk("setRange", f"{p}_SweatSR", util=True, attrs={"oldMin": (0.0, 0.0, 0.0), "oldMax": (1.0, 1.0, 1.0), "min": (1.0, 0.35, 0.16), "max": (0.52, 0.85, 0.05)}, conns=[(f"{sp}.SweatGloss", f"value{a}") for a in ("X", "Y", "Z")])
        rmd = _mk("multiplyDivide", f"{p}_RoughSweatMD", util=True, conns=[(f"{rgh_f}.outColorR", "input1X"), (f"{sw}.outValueX", "input2X")])
        for src, dst in ((f"{rmd}.outputX", "specularRoughness"), (f"{sw}.outValueY", "coat"), (f"{sw}.outValueZ", "coatRoughness")):
            cmds.connectAttr(src, f"{mat}.{dst}", force=True)
    else:
        cmds.connectAttr(f"{rgh_f}.outColorR", f"{mat}.specularRoughness", force=True)
        cmds.setAttr(f"{mat}.coat", 0.42)
        cmds.setAttr(f"{mat}.coatRoughness", 0.14)
    cmds.addAttr(mat, longName="kkToonProfileOverride", dataType="string")
    cmds.setAttr(f"{mat}.kkToonProfileOverride", "skin", type="string")
    cmds.addAttr(mat, longName="kkShadowColor", usedAsColor=True, attributeType="float3")
    for ch in ("R", "G", "B"):
        cmds.addAttr(mat, longName=f"kkShadowColor{ch}", attributeType="float", parent="kkShadowColor")
    cmds.setAttr(f"{mat}.kkShadowColor", 0.52, 0.22, 0.22, type="float3")
    cmds.sets(geo, e=True, forceElement=sg)
    return mat, tex


def build_anus_internal_canal(bone_name_to_node: Dict[str, str], body_shaders: Optional[List[str]], geo_group: Optional[str], root_group: Optional[str], prefix: str, intimate_ctrl: str, skin_rgb: Optional[Tuple[float, float, float]] = None) -> Optional[Dict[str, Any]]:
    """Build distinct rectal internal canal (`AnusCanal_Geo`) with BG3 sphincter twist & PBR maps."""
    cleanup_previous_anus_canal(prefix)
    frame = _measure_anus_frame(bone_name_to_node, geo_group) if (bone_name_to_node and intimate_ctrl and cmds.objExists(intimate_ctrl)) else None
    if not frame:
        return None
    p, hs, ox, len_c, tilt = f"{prefix}_AnusCanal", frame["hs"], frame["origin_ws"], frame["canal_len"], frame["tilt_back_deg"]
    pg_root = root_group if (root_group and cmds.objExists(root_group)) else None
    grp = cmds.group(empty=True, name=f"{p}_GRP", parent=pg_root) if pg_root else cmds.group(empty=True, name=f"{p}_GRP")
    cmds.xform(grp, ws=True, translation=ox)
    cmds.xform(grp, ws=True, rotation=(-tilt, 0.0, 0.0))
    n_u, n_v = 32, 32
    geo = _build_anus_mesh_world(f"{p}_Geo", geo_group if (geo_group and cmds.objExists(geo_group)) else pg_root, om2.MMatrix(cmds.xform(grp, q=True, ws=True, matrix=True)), hs, frame["rx_ent"], frame["rz_ent"], len_c, tilt, n_u, n_v)
    mat, tex = _build_anus_material(prefix, p, geo, skin_rgb or (0.95, 0.80, 0.74))
    jnts: List[str] = []
    for i in range(6):
        pg = cmds.group(empty=True, name=f"{p}_Pos_{i:02d}", parent=grp)
        cmds.setAttr(f"{pg}.translate", 0.0, (i / 5.0) * len_c, 0.0)
        cmds.select(clear=True)
        j = cmds.joint(name=f"{p}_Jnt_{i:02d}")
        cmds.parent(j, pg)
        cmds.setAttr(f"{j}.translate", 0.0, 0.0, 0.0)
        cmds.setAttr(f"{j}.segmentScaleCompensate", 0)
        cmds.setAttr(f"{j}.radius", 0.45 * hs)
        jnts.append(j)
    sc = cmds.skinCluster(jnts, geo, toSelectedBones=True, maximumInfluences=2, normalizeWeights=1, name=f"{p}_SC")[0]
    cmds.setAttr(f"{geo}.inheritsTransform", 0)
    sel = om2.MSelectionList()
    sel.add(sc); sel.add(geo)
    sfn, gdag = oma2.MFnSkinCluster(sel.getDependNode(0)), sel.getDagPath(1)
    gdag.extendToShape()
    vc, wf = n_v * n_u + 1, [0.0] * ((n_v * n_u + 1) * 6)
    for r in range(n_v):
        t = r / float(n_v); i0 = min(4, int(t * 5.0)); us = t * 5.0 - i0; s = us * us * (3.0 - 2.0 * us)
        for c in range(n_u):
            wf[(r * n_u + c) * 6 + i0], wf[(r * n_u + c) * 6 + i0 + 1] = 1.0 - s, s
    wf[(vc - 1) * 6 + 5] = 1.0
    cfn = om2.MFnSingleIndexedComponent(); vcomp = cfn.create(om2.MFn.kMeshVertComponent); cfn.addElements(list(range(vc)))
    sfn.setWeights(gdag, vcomp, om2.MIntArray(list(range(6))), om2.MDoubleArray(wf), normalize=True)

    if not cmds.attributeQuery("AnusCanal_Visible", node=intimate_ctrl, exists=True):
        cmds.addAttr(intimate_ctrl, longName="AnusCanal_Visible", niceName="显示直肠通道", attributeType="bool", defaultValue=True, keyable=True)
    cmds.connectAttr(f"{intimate_ctrl}.AnusCanal_Visible", f"{geo}.visibility", force=True)
    if cmds.attributeQuery("Canal_Opacity", node=intimate_ctrl, exists=True):
        for ax in ("R", "G", "B"):
            cmds.connectAttr(f"{intimate_ctrl}.Canal_Opacity", f"{mat}.opacity{ax}", force=True)
    anus_norm = _norm_ctrl_plug(prefix, intimate_ctrl, "AnusOpen", "Open") or f"{intimate_ctrl}.AnusOpen"
    if not cmds.attributeQuery("AnusOpenMode", node=intimate_ctrl, exists=True):
        cmds.addAttr(intimate_ctrl, longName="AnusOpenMode", niceName="后庭开合模式", attributeType="enum", enumName="SphincterTwist:Normal", defaultValue=0, keyable=True)
    tc = _mk("condition", f"{p}_TwistCond", attrs={"operation": 0, "secondTerm": 0.0, "colorIfTrueR": 1.0, "colorIfFalseR": 0.0}, conns=[(f"{intimate_ctrl}.AnusOpenMode", "firstTerm")])
    te = _mk("multiplyDivide", f"{p}_TwistEffMD", conns=[(f"{tc}.outColorR", "input1X"), (anus_norm, "input2X")])
    for idx, deg in ((0, 55.0), (1, 32.0), (2, 12.0)):
        cmds.connectAttr(f"{_mk('multiplyDivide', f'{p}_TwistMD_{idx:02d}', attrs={'input2X': deg}, conns=[(f'{te}.outputX', 'input1X')])}.outputX", f"{jnts[idx]}.rotateY", force=True)
    w_rad, w_gain = None, None
    if "sin" in (cmds.allNodeTypes() or []) and cmds.attributeQuery("BreathPulse_Enable", node=intimate_ctrl, exists=True):
        ps = _mk("multiplyDivide", f"{p}_PulseSecMD", attrs={"operation": 2, "input2X": _scene_fps()}, conns=[("time1.outTime", "input1X")])
        pf = _mk("multiplyDivide", f"{p}_PulseFreqMD", conns=[(f"{ps}.outputX", "input1X"), (f"{intimate_ctrl}.BreathPulse_Rate", "input2X")])
        pr = _mk("multiplyDivide", f"{p}_PulseRadMD", attrs={"input2X": 360.0}, conns=[(f"{pf}.outputX", "input1X")])
        pa = _mk("multiplyDivide", f"{p}_PulseAmpMD", attrs={"input2X": 0.10}, conns=[(f"{intimate_ctrl}.BreathPulse_Amp", "input1X")])
        pe = _mk("multiplyDivide", f"{p}_PulseEnMD", conns=[(f"{pa}.outputX", "input1X"), (f"{intimate_ctrl}.BreathPulse_Enable", "input2X")])
        w_rad, w_gain = f"{pr}.outputX", f"{pe}.outputX"
    for i, (j, gain, wm) in enumerate(zip(jnts, (1.15, 1.05, 0.95, 0.85, 0.75, 0.50), (0.25, 0.70, 0.90, 0.95, 0.85, 0.50))):
        cl = _mk("clamp", f"{p}_Clp_{i:02d}", attrs={"minR": 0.0, "maxR": 1.0}, conns=[(anus_norm, "inputR")])
        ms = _mk("multiplyDivide", f"{p}_ScMD_{i:02d}", attrs={"input2X": gain}, conns=[(f"{cl}.outputR", "input1X")])
        pma = _mk("plusMinusAverage", f"{p}_ScPMA_{i:02d}", attrs={"input1D[0]": 1.0}, conns=[(f"{ms}.outputX", "input1D[1]")])
        if w_rad and w_gain:
            pad = _mk("plusMinusAverage", f"{p}_PulseAdd_{i:02d}", attrs={"input1D[1]": -i * 55.0}, conns=[(w_rad, "input1D[0]")])
            sn = _mk("sin", f"{p}_PulseSin_{i:02d}", conns=[(f"{pad}.output1D", "input")])
            po = _mk("multiplyDivide", f"{p}_PulseOut_{i:02d}", conns=[(f"{sn}.output", "input1X"), (w_gain, "input2X")])
            cmds.connectAttr(f"{_mk('multiplyDivide', f'{p}_PulseGain_{i:02d}', attrs={'input2X': wm}, conns=[(f'{po}.outputX', 'input1X')])}.outputX", f"{pma}.input1D[2]", force=True)
        cmds.connectAttr(f"{pma}.output1D", f"{j}.scaleX", force=True); cmds.connectAttr(f"{pma}.output1D", f"{j}.scaleZ", force=True)
    cut_info = _detect_anus_uv_cutout(geo_group, frame["ax"], frame["ay"], frame["az"], hs)
    _wire_anus_cutout(prefix, intimate_ctrl, anus_norm, cut_info, body_shaders, geo_group, mat)
    if frame["driver_jnt"] and cmds.objExists(frame["driver_jnt"]):
        pc = cmds.parentConstraint(frame["driver_jnt"], grp, maintainOffset=True, name=f"{p}_PC")[0]
        cmds.setAttr(f"{pc}.interpType", 2)
        cmds.scaleConstraint(frame["driver_jnt"], grp, maintainOffset=True, name=f"{p}_ScaleC")
    return {"group": grp, "geo": geo, "material": mat, "joints": jnts, "textures": tex, "cutout": cut_info, "metrics": frame}
