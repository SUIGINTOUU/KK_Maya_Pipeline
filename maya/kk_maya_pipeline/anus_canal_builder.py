"""Distinct rectal internal canal, BG3 sphincter twist, dynamic UV cutout & standalone APIs."""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

import maya.api.OpenMaya as om2
import maya.api.OpenMayaAnim as oma2
import maya.cmds as cmds

from .anus_canal_geom import (
    _create_tex_file_node,
    _disable_on_top,
    _find_body_mesh_shape,
    _find_body_skin_params,
    _mk,
    _norm_ctrl_plug,
    _scene_fps,
    build_anus_mesh_world,
    build_anus_surface_rig,
    cleanup_anus_surface_rig,
    detect_anus_uv_cutout,
    ensure_anus_ctrl_attrs,
    ensure_anus_textures,
    measure_anus_frame,
)
from .materials import sanitize_maya_name


def _wire_anus_cutout(
    prefix: str,
    ctrl: str,
    eff_plug: str,
    dilate_plug: Optional[str],
    ring0_auto_plug: Optional[str],
    cut_info: Optional[Dict[str, float]],
    body_shaders: Optional[List[str]],
    geo_group: Optional[str],
    mat: str,
) -> None:
    """Multiply dynamic-radius rear UV ellipse cutout onto body shaders without touching front cutout."""
    p = f"{prefix}_AnusCanal"
    o_conns = [(eff_plug, "input1D[0]")]
    if dilate_plug:
        o_conns.append((dilate_plug, f"input1D[{len(o_conns)}]"))
    if ring0_auto_plug:
        o_conns.append((ring0_auto_plug, f"input1D[{len(o_conns)}]"))
    osum = _mk("plusMinusAverage", f"{p}_CutOpenSum", conns=o_conns)
    ocl = _mk("clamp", f"{p}_CutOpenClp", attrs={"minR": 0.0, "maxR": 1.0}, conns=[(f"{osum}.output1D", "inputR")])
    gsr = _mk("setRange", f"{p}_GlowSR", attrs={"oldMinX": 0.03, "oldMaxX": 0.45, "minX": 0.25, "maxX": 1.0}, conns=[(f"{ocl}.outputR", "valueX")])
    if cmds.attributeQuery("AnusCanal_InnerGlow", node=ctrl, exists=True):
        gmd = _mk("multiplyDivide", f"{p}_GlowMD", conns=[(f"{ctrl}.AnusCanal_InnerGlow", "input1X"), (f"{gsr}.outValueX", "input2X")])
        cmds.connectAttr(f"{gmd}.outputX", f"{mat}.emission", force=True)
    else:
        cmds.connectAttr(f"{gsr}.outValueX", f"{mat}.emission", force=True)
    if not cut_info or not body_shaders:
        return
    mode_attr = "AnusCutout_Mode" if cmds.attributeQuery("AnusCutout_Mode", node=ctrl, exists=True) else "Canal_Cutout_Mode"
    if not cmds.attributeQuery(mode_attr, node=ctrl, exists=True):
        cmds.addAttr(ctrl, longName="AnusCutout_Mode", niceName="后庭自动挖空", attributeType="enum", enumName="Off:AutoOpen:AlwaysOpen", defaultValue=1, keyable=True)
        mode_attr = "AnusCutout_Mode"
    osr = _mk("setRange", f"{p}_CutOpenSR", attrs={"oldMinX": 0.03, "oldMaxX": 0.16, "minX": 0.0, "maxX": 1.0}, conns=[(f"{ocl}.outputR", "valueX")])
    ag = _mk("condition", f"{p}_CutAutoGate", attrs={"operation": 0, "secondTerm": 1.0, "colorIfFalseR": 0.0}, conns=[(f"{ctrl}.{mode_attr}", "firstTerm"), (f"{osr}.outValueX", "colorIfTrueR")])
    lg = _mk("condition", f"{p}_CutAlwaysGate", attrs={"operation": 0, "secondTerm": 2.0, "colorIfTrueR": 1.0, "colorIfFalseR": 0.0}, conns=[(f"{ctrl}.{mode_attr}", "firstTerm")])
    es = _mk("plusMinusAverage", f"{p}_CutEffSum", conns=[(f"{ag}.outColorR", "input1D[0]"), (f"{lg}.outColorR", "input1D[1]")])
    ec = _mk("clamp", f"{p}_CutEffClp", attrs={"minR": 0.0, "maxR": 1.0}, conns=[(f"{es}.output1D", "inputR")])

    si = cmds.shadingNode("samplerInfo", asUtility=True, name=f"{p}_CutUVSI")
    sub = _mk("plusMinusAverage", f"{p}_CutUVSub", util=True, attrs={"operation": 2, "input2D[1].input2Dx": float(cut_info["u_mid"]), "input2D[1].input2Dy": float(cut_info["v_mid"])}, conns=[(f"{si}.uvCoord.uCoord", "input2D[0].input2Dx"), (f"{si}.uvCoord.vCoord", "input2D[0].input2Dy")])
    nrm = _mk("multiplyDivide", f"{p}_CutUVNorm", util=True, attrs={"operation": 2, "input2X": max(1e-5, float(cut_info["du"])), "input2Y": max(1e-5, float(cut_info["dv"]))}, conns=[(f"{sub}.output2Dx", "input1X"), (f"{sub}.output2Dy", "input1Y")])
    sq = _mk("multiplyDivide", f"{p}_CutUVSq", util=True, conns=[(f"{nrm}.outputX", "input1X"), (f"{nrm}.outputX", "input2X"), (f"{nrm}.outputY", "input1Y"), (f"{nrm}.outputY", "input2Y")])
    rs = _mk("plusMinusAverage", f"{p}_CutUVRadSum", util=True, conns=[(f"{sq}.outputX", "input1D[0]"), (f"{sq}.outputY", "input1D[1]")])
    sr = _mk("setRange", f"{p}_CutUVSR", util=True, attrs={"oldMinX": 0.35, "oldMaxX": 0.98, "minX": 0.0, "maxX": 1.0}, conns=[(f"{rs}.output1D", "valueX")])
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
    tex = ensure_anus_textures(prefix, skin_rgb)
    mat = cmds.shadingNode("standardSurface", asShader=True, name=f"{p}_Mat")
    sg = cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name=f"{p}_Mat_SG")
    cmds.connectAttr(f"{mat}.outColor", f"{sg}.surfaceShader", force=True)
    cmds.setAttr(f"{mat}.base", 0.88); cmds.setAttr(f"{mat}.specular", 0.42)
    alb_f = _create_tex_file_node(tex["albedo"], f"{p}_Albedo", "sRGB", (0.36, 0.14, 0.15))
    nrm_f = _create_tex_file_node(tex["normal"], f"{p}_Normal", "Raw", (0.5, 0.5, 1.0))
    rgh_f = _create_tex_file_node(tex["roughness"], f"{p}_Rough", "Raw", (0.36, 0.36, 0.36))
    em_m = _mk("multiplyDivide", f"{p}_EmitFill", util=True, attrs={"input2": (0.95, 0.88, 0.86)}, conns=[(f"{alb_f}.outColor", "input1")])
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
        cmds.setAttr(f"{mat}.coat", 0.42); cmds.setAttr(f"{mat}.coatRoughness", 0.14)
    cmds.addAttr(mat, longName="kkToonProfileOverride", dataType="string")
    cmds.setAttr(f"{mat}.kkToonProfileOverride", "skin", type="string")
    cmds.addAttr(mat, longName="kkShadowColor", usedAsColor=True, attributeType="float3")
    for ch in ("R", "G", "B"):
        cmds.addAttr(mat, longName=f"kkShadowColor{ch}", attributeType="float", parent="kkShadowColor")
    cmds.setAttr(f"{mat}.kkShadowColor", 0.52, 0.22, 0.22, type="float3")
    cmds.sets(geo, e=True, forceElement=sg)
    return mat, tex


def build_anus_internal_canal(
    bone_name_to_node: Optional[Dict[str, str]],
    body_shaders: Optional[List[str]],
    geo_group: Optional[str],
    root_group: Optional[str],
    prefix: str,
    intimate_ctrl: Optional[str] = None,
    skin_rgb: Optional[Tuple[float, float, float]] = None,
    standalone_demo: bool = False,
) -> Optional[Dict[str, Any]]:
    """Build lightweight 24x20 straight rectal canal with seamless UV cutout & real-FPS peristalsis."""
    cleanup_previous_anus_canal(prefix)
    p = f"{prefix}_AnusCanal"
    pg_root = root_group if (root_group and cmds.objExists(root_group)) else None
    if standalone_demo or not bone_name_to_node:
        hs, ox, len_c, tilt, frame = 1.0, (0.0, 0.0, 0.0), 8.8, 2.0, {"hs": 1.0, "ax": 0.0, "ay": 0.0, "az": 0.0, "origin_ws": (0.0, 0.0, 0.0), "rx_ent": 0.42, "rz_ent": 0.40, "rim_y_bins": None, "canal_len": 8.8, "tilt_back_deg": 2.0, "driver_jnt": None}
    else:
        frame = measure_anus_frame(bone_name_to_node, geo_group)
        if not frame:
            return None
        hs, ox, len_c, tilt = frame["hs"], frame["origin_ws"], frame["canal_len"], frame["tilt_back_deg"]

    grp = cmds.group(empty=True, name=f"{p}_GRP", parent=pg_root) if pg_root else cmds.group(empty=True, name=f"{p}_GRP")
    cmds.xform(grp, ws=True, translation=ox); cmds.xform(grp, ws=True, rotation=(-tilt, 0.0, 0.0))
    ctrl, probe = intimate_ctrl, None
    if standalone_demo or not (ctrl and cmds.objExists(ctrl)):
        ctrl = cmds.circle(name=f"{p}_CTRL", normal=(0, 0, 1), radius=2.6 * hs, ch=False)[0]
        ctrl = cmds.parent(ctrl, grp)[0]
        cmds.setAttr(f"{ctrl}.translate", 0.0, 4.0 * hs, 0.0)
        for shp in cmds.listRelatives(ctrl, shapes=True, fullPath=True) or []:
            cmds.setAttr(f"{shp}.overrideEnabled", 1); cmds.setAttr(f"{shp}.overrideColor", 20); cmds.setAttr(f"{shp}.alwaysDrawOnTop", 0)
        probe = cmds.sphere(name=f"{p}_Probe_CTRL", radius=0.9 * hs, ch=False)[0]
        probe = cmds.parent(probe, grp)[0]
        cmds.setAttr(f"{probe}.translate", 0.0, -3.5 * hs, 0.0)
        for shp in cmds.listRelatives(probe, shapes=True, fullPath=True) or []:
            cmds.setAttr(f"{shp}.overrideEnabled", 1); cmds.setAttr(f"{shp}.overrideColor", 17)
            if cmds.attributeQuery("alwaysDrawOnTop", node=shp, exists=True):
                cmds.setAttr(f"{shp}.alwaysDrawOnTop", 0)
        ensure_anus_ctrl_attrs(ctrl, hs)
        cmds.setAttr(f"{ctrl}.Anus_Zidong_Kaihe", 1)
    else:
        ensure_anus_ctrl_attrs(ctrl, hs)
        if not standalone_demo and bone_name_to_node and not cmds.objExists(f"{prefix}_AnusSurf_effClp"):
            build_anus_surface_rig(root_group or "", None, bone_name_to_node, geo_group, prefix, ctrl, hs)
        cand_c = f"{prefix}_Anus_Chufa_LOC"
        probe = cand_c if cmds.objExists(cand_c) else None

    n_u, n_v = 24, 20
    geo = build_anus_mesh_world(f"{p}_Geo", geo_group if (geo_group and cmds.objExists(geo_group)) else pg_root, om2.MMatrix(cmds.xform(grp, q=True, ws=True, matrix=True)), hs, frame["rx_ent"], frame["rz_ent"], len_c, tilt, n_u, n_v, rim_y_bins=frame.get("rim_y_bins"))
    mat, tex = _build_anus_material(prefix, p, geo, skin_rgb or (0.95, 0.80, 0.74))
    jnts, pos_grps = [], []
    for i in range(6):
        pg = cmds.group(empty=True, name=f"{p}_Pos_{i:02d}", parent=grp)
        cmds.setAttr(f"{pg}.translate", 0.0, (i / 5.0) * len_c, 0.0)
        cmds.select(clear=True)
        j = cmds.joint(name=f"{p}_Jnt_{i:02d}")
        cmds.parent(j, pg); cmds.setAttr(f"{j}.translate", 0.0, 0.0, 0.0)
        cmds.setAttr(f"{j}.segmentScaleCompensate", 0); cmds.setAttr(f"{j}.radius", 0.42 * hs)
        jnts.append(j); pos_grps.append(pg)
    sc = cmds.skinCluster(jnts, geo, toSelectedBones=True, maximumInfluences=2, normalizeWeights=1, name=f"{p}_SC")[0]
    cmds.setAttr(f"{geo}.inheritsTransform", 0)
    sel = om2.MSelectionList(); sel.add(sc); sel.add(geo)
    sfn, gdag = oma2.MFnSkinCluster(sel.getDependNode(0)), sel.getDagPath(1); gdag.extendToShape()
    vc, wf = n_v * n_u + 1, [0.0] * ((n_v * n_u + 1) * 6)
    for r in range(n_v):
        t = r / float(n_v); i0 = min(4, int(t * 5.0)); us = t * 5.0 - i0; s = us * us * (3.0 - 2.0 * us)
        for c in range(n_u):
            wf[(r * n_u + c) * 6 + i0], wf[(r * n_u + c) * 6 + i0 + 1] = 1.0 - s, s
    wf[(vc - 1) * 6 + 5] = 1.0
    cfn = om2.MFnSingleIndexedComponent(); vcomp = cfn.create(om2.MFn.kMeshVertComponent); cfn.addElements(list(range(vc)))
    sfn.setWeights(gdag, vcomp, om2.MIntArray(list(range(6))), om2.MDoubleArray(wf), normalize=True)

    cmds.connectAttr(f"{ctrl}.AnusCanal_Visible", f"{geo}.visibility", force=True)
    for ax in ("R", "G", "B"):
        cmds.connectAttr(f"{ctrl}.AnusCanal_Opacity", f"{mat}.opacity{ax}", force=True)
    anus_norm = _norm_ctrl_plug(prefix, ctrl, "AnusOpen", "Open") or f"{ctrl}.AnusOpen"
    dilate_norm = _norm_ctrl_plug(prefix, ctrl, "AnusCanal_Dilate", "Dilate")
    eff_plug = f"{prefix}_AnusSurf_effClp.outputR" if cmds.objExists(f"{prefix}_AnusSurf_effClp") else anus_norm

    w_rad = f"{prefix}_AnusSurf_waveRadMD.outputX" if cmds.objExists(f"{prefix}_AnusSurf_waveRadMD") else None
    w_gain = f"{prefix}_AnusSurf_waveGainMD.outputX" if cmds.objExists(f"{prefix}_AnusSurf_waveGainMD") else None
    if not (w_rad and w_gain) and "sin" in (cmds.allNodeTypes() or []):
        ps = _mk("multiplyDivide", f"{p}_PulseSecMD", attrs={"operation": 2, "input2X": _scene_fps()}, conns=[("time1.outTime", "input1X")])
        pf = _mk("multiplyDivide", f"{p}_PulseFreqMD", conns=[(f"{ps}.outputX", "input1X"), (f"{ctrl}.Anus_BreathPulse_Rate", "input2X")])
        pr = _mk("multiplyDivide", f"{p}_PulseRadMD", attrs={"input2X": 360.0}, conns=[(f"{pf}.outputX", "input1X")])
        pa = _mk("multiplyDivide", f"{p}_PulseAmpMD", attrs={"input2X": 0.14}, conns=[(f"{ctrl}.Anus_BreathPulse_Amp", "input1X")])
        pe = _mk("multiplyDivide", f"{p}_PulseEnMD", conns=[(f"{pa}.outputX", "input1X"), (f"{ctrl}.Anus_BreathPulse_Enable", "input2X")])
        w_rad, w_gain = f"{pr}.outputX", f"{pe}.outputX"

    ring_gains = (0.95, 0.90, 0.85, 0.80, 0.72, 0.45)
    depth_fall = (1.00, 0.92, 0.80, 0.68, 0.52, 0.32)
    wave_mults = (0.35, 0.85, 1.05, 1.10, 0.95, 0.60)
    ring0_auto: Optional[str] = None
    for i, (j, pos_g) in enumerate(zip(jnts, pos_grps)):
        r_auto: Optional[str] = None
        if probe and cmds.objExists(probe):
            db = _mk("distanceBetween", f"{p}_DB_{i:02d}", conns=[(f"{probe}.worldMatrix[0]", "inMatrix1"), (f"{pos_g}.worldMatrix[0]", "inMatrix2")])
            sr = _mk("setRange", f"{p}_SR_{i:02d}", attrs={"minX": 1.0, "maxX": 0.0, "oldMinX": 0.0}, conns=[(f"{ctrl}.Anus_Chufa_BanJing", "oldMaxX"), (f"{db}.distance", "valueX")])
            r_auto = f"{_mk('multiplyDivide', f'{p}_AutoMD_{i:02d}', conns=[(f'{sr}.outValueX', 'input1X'), (f'{ctrl}.Anus_Zidong_Kaihe', 'input2X')])}.outputX"
            if i == 0:
                ring0_auto = r_auto
        if i == 0:
            s_in = [(eff_plug, "input1D[0]")] + ([(r_auto, "input1D[1]")] if r_auto else [])
        else:
            om = _mk("multiplyDivide", f"{p}_OpenDepth_{i:02d}", attrs={"input2X": depth_fall[i]}, conns=[(anus_norm, "input1X")])
            s_in = [(f"{om}.outputX", "input1D[0]")]
            if dilate_norm:
                s_in.append((dilate_norm, f"input1D[{len(s_in)}]"))
            if r_auto:
                s_in.append((r_auto, f"input1D[{len(s_in)}]"))
        sum_r = _mk("plusMinusAverage", f"{p}_Sum_{i:02d}", conns=s_in)
        cl = _mk("clamp", f"{p}_Clp_{i:02d}", attrs={"minR": 0.0, "maxR": 1.0}, conns=[(f"{sum_r}.output1D", "inputR")])
        ms = _mk("multiplyDivide", f"{p}_ScMD_{i:02d}", attrs={"input2X": ring_gains[i]}, conns=[(f"{cl}.outputR", "input1X")])
        pma = _mk("plusMinusAverage", f"{p}_ScPMA_{i:02d}", attrs={"input1D[0]": 1.0}, conns=[(f"{ms}.outputX", "input1D[1]")])
        if w_rad and w_gain:
            pad = _mk("plusMinusAverage", f"{p}_PulseAdd_{i:02d}", attrs={"input1D[1]": -i * 55.0}, conns=[(w_rad, "input1D[0]")])
            sn = _mk("sin", f"{p}_PulseSin_{i:02d}", conns=[(f"{pad}.output1D", "input")])
            po = _mk("multiplyDivide", f"{p}_PulseOut_{i:02d}", conns=[(f"{sn}.output", "input1X"), (w_gain, "input2X")])
            pg_i = _mk("multiplyDivide", f"{p}_PulseGain_{i:02d}", attrs={"input2X": wave_mults[i]}, conns=[(f"{po}.outputX", "input1X")])
            cmds.connectAttr(f"{pg_i}.outputX", f"{pma}.input1D[2]", force=True)
        cmds.connectAttr(f"{pma}.output1D", f"{j}.scaleX", force=True)
        cmds.connectAttr(f"{pma}.output1D", f"{j}.scaleZ", force=True)

    # Couple 4-way rim tweakers subtly onto entrance collar joint `jnts[0]`
    twks = [t for t in (f"{prefix}_Anus_TWK_{d}" for d in ("L", "R", "F", "B")) if cmds.objExists(t)]
    if twks:
        ts = _mk("plusMinusAverage", f"{p}_TwkFollowSum", conns=[(f"{t}.translate", f"input3D[{k}]") for k, t in enumerate(twks)])
        fac = 0.35 / float(len(twks))
        tm = _mk("multiplyDivide", f"{p}_TwkFollowMD", attrs={"input2": (fac, fac, fac)}, conns=[(f"{ts}.output3D", "input1")])
        cmds.connectAttr(f"{tm}.output", f"{jnts[0]}.translate", force=True)

    cut_info = None if standalone_demo else detect_anus_uv_cutout(geo_group, frame["ax"], frame["ay"], frame["az"], hs)
    _wire_anus_cutout(prefix, ctrl, eff_plug, dilate_norm, ring0_auto, cut_info, body_shaders, geo_group, mat)
    if not standalone_demo and frame["driver_jnt"] and cmds.objExists(frame["driver_jnt"]):
        pc = cmds.parentConstraint(frame["driver_jnt"], grp, maintainOffset=True, name=f"{p}_PC")[0]
        cmds.setAttr(f"{pc}.interpType", 2)
        cmds.scaleConstraint(frame["driver_jnt"], grp, maintainOffset=True, name=f"{p}_ScaleC")
    _disable_on_top(grp)
    return {"group": grp, "geo": geo, "material": mat, "joints": jnts, "ctrl": ctrl, "probe": probe, "textures": tex, "cutout": cut_info, "metrics": frame}


def _resolve_intimate_ctrl_and_prefix(prefix: str = "", intimate_ctrl: Optional[str] = None) -> Tuple[str, str]:
    ic = intimate_ctrl if (intimate_ctrl and cmds.objExists(intimate_ctrl)) else ""
    if not ic and prefix:
        hits = cmds.ls(f"{prefix}_CTRL_Intimate", f"*:{prefix}_CTRL_Intimate", type="transform", long=True) or []
        ic = hits[0] if hits else ""
    if not ic:
        sel = cmds.ls(sl=True, type="transform", long=True) or []
        ic = next((n for n in sel if n.split("|")[-1].endswith("_CTRL_Intimate")), "")
    if not ic:
        hits = cmds.ls("*_CTRL_Intimate", type="transform", long=True, recursive=True) or []
        ic = hits[0] if hits else ""
    if not ic:
        raise RuntimeError("No *_CTRL_Intimate found in scene.")
    short = ic.split("|")[-1]
    pref = prefix or (short[:-len("_CTRL_Intimate")] if short.endswith("_CTRL_Intimate") else short)
    return pref, ic


def rebuild_anus_canal_for_character(prefix: str = "", intimate_ctrl: Optional[str] = None) -> Dict[str, Any]:
    """Standalone rebuild of refined rear surface rig + rectal canal (preserves front Canal_Geo!)."""
    pref, ic = _resolve_intimate_ctrl_and_prefix(prefix, intimate_ctrl)
    root_grp = (cmds.ls(f"{pref}_ROOT", type="transform", long=True) or [None])[0]
    geo_grp = (cmds.ls(f"{pref}_Geo_GRP", type="transform", long=True) or [None])[0]
    skel_grp = (cmds.ls(f"{pref}_Skeleton_GRP", type="transform", long=True) or [None])[0]
    bmap: Dict[str, str] = {}
    if skel_grp:
        for j in cmds.listRelatives(skel_grp, allDescendents=True, type="joint", fullPath=True) or []:
            bmap.setdefault(j.split("|")[-1].split(":")[-1], j)
    body_shds = [s for s in (cmds.ls(type="standardSurface") or []) if s.startswith(f"{pref}_") and ("cf_m_body" in s.lower() or "cm_m_body" in s.lower())]
    try:
        from .canal_builder import _sample_body_skin_rgb
        skin_rgb = _sample_body_skin_rgb(body_shds)
    except Exception:
        skin_rgb = (0.95, 0.80, 0.74)
    cleanup_previous_anus_canal(pref)
    cleanup_anus_surface_rig(pref)
    surf = build_anus_surface_rig(root_grp or "", None, bmap, geo_grp, pref, ic)
    canal = build_anus_internal_canal(bmap, body_shds, geo_grp, root_grp, pref, ic, skin_rgb=skin_rgb)
    return {"prefix": pref, "intimate_ctrl": ic, "surface": surf, "canal": canal}


def select_anus_trigger(intimate_ctrl: str) -> Optional[str]:
    """Select and return `{prefix}_Anus_Chufa_LOC` for `intimate_ctrl`."""
    if not intimate_ctrl or not cmds.objExists(intimate_ctrl):
        return None
    short = intimate_ctrl.split("|")[-1]
    pref = short[:-len("_CTRL_Intimate")] if short.endswith("_CTRL_Intimate") else ""
    hits = cmds.ls(f"{pref}_Anus_Chufa_LOC" if pref else "*_Anus_Chufa_LOC", type="transform", long=True, recursive=True) or []
    if not hits:
        return None
    cmds.select(hits[0], replace=True)
    return hits[0]


def snap_anus_trigger_to_target(intimate_ctrl: str, target_node: Optional[str] = None) -> bool:
    """Snap & parent-constrain `Anus_Chufa_LOC` to `target_node` (or selection) and enable auto-open."""
    if not intimate_ctrl or not cmds.objExists(intimate_ctrl):
        return False
    if not target_node:
        sel = cmds.ls(sl=True, type="transform", long=True) or []
        target_node = sel[0] if sel else ""
    if not target_node or not cmds.objExists(target_node):
        return False
    short = intimate_ctrl.split("|")[-1]
    pref = short[:-len("_CTRL_Intimate")] if short.endswith("_CTRL_Intimate") else ""
    hits = cmds.ls(f"{pref}_Anus_Chufa_LOC" if pref else "*_Anus_Chufa_LOC", type="transform", long=True, recursive=True) or []
    if not hits:
        return False
    chufa = hits[0]
    for old_c in cmds.listConnections(chufa, s=True, d=False, type="constraint") or []:
        try:
            cmds.delete(old_c)
        except Exception:
            pass
    cmds.xform(chufa, ws=True, translation=cmds.xform(target_node, q=True, ws=True, translation=True))
    cmds.parentConstraint(target_node, chufa, maintainOffset=True)
    for a in ("Anus_Zidong_Kaihe", "Anus_Chufa_Xianshi"):
        if cmds.attributeQuery(a, node=intimate_ctrl, exists=True):
            cmds.setAttr(f"{intimate_ctrl}.{a}", 1)
    return True


_ANUS_ANIM_PRESETS: Dict[str, Dict[str, Any]] = {
    "off": {"AnusOpen": 0.0, "AnusCanal_Dilate": 0.0, "AnusEversion": 0.0, "Anus_BreathPulse_Enable": False, "Anus_Zidong_Kaihe": False},
    "idle_pulse": {"AnusOpen": 1.5, "AnusCanal_Dilate": 1.0, "AnusEversion": 0.15, "AnusOpenMode": 0, "Anus_BreathPulse_Enable": True, "Anus_BreathPulse_Rate": 0.85, "Anus_BreathPulse_Amp": 0.45, "Anus_Zidong_Kaihe": False},
    "clench_pulse": {"AnusOpen": 0.5, "AnusCanal_Dilate": 0.0, "AnusEversion": -0.65, "AnusOpenMode": 0, "Anus_BreathPulse_Enable": True, "Anus_BreathPulse_Rate": 1.35, "Anus_BreathPulse_Amp": 0.65, "Anus_Zidong_Kaihe": False},
    "wide_wave": {"AnusOpen": 8.5, "AnusCanal_Dilate": 8.0, "AnusEversion": 0.70, "AnusOpenMode": 0, "Anus_BreathPulse_Enable": True, "Anus_BreathPulse_Rate": 0.65, "Anus_BreathPulse_Amp": 0.55, "Anus_Zidong_Kaihe": False},
    "auto_trigger": {"AnusOpen": 0.0, "AnusCanal_Dilate": 0.0, "AnusEversion": 0.0, "AnusOpenMode": 0, "Anus_Zidong_Kaihe": True, "Anus_Chufa_Xianshi": True},
}


def set_anus_animation_preset(intimate_ctrl: str, preset: str = "idle_pulse") -> Dict[str, Any]:
    """Apply a named rear animation preset (`off`/`idle_pulse`/`clench_pulse`/`wide_wave`/`auto_trigger`)."""
    if not intimate_ctrl or not cmds.objExists(intimate_ctrl):
        raise RuntimeError(f"CTRL_Intimate not found: {intimate_ctrl}")
    key = str(preset or "idle_pulse").strip().lower()
    cfg = _ANUS_ANIM_PRESETS.get(key)
    if not cfg:
        raise ValueError(f"Unknown anus animation preset: {preset}. Valid: {sorted(_ANUS_ANIM_PRESETS)}")
    ensure_anus_ctrl_attrs(intimate_ctrl)
    applied: Dict[str, Any] = {}
    for attr, val in cfg.items():
        if cmds.attributeQuery(attr, node=intimate_ctrl, exists=True):
            cmds.setAttr(f"{intimate_ctrl}.{attr}", val)
            applied[attr] = val
    return {"preset": key, "applied": applied}
