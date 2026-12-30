"""Handheld cinema camera (DOF + pure-DG time-scaled sway) & clean HD playblast with Z-Depth pass.

Leaf module: imports only stdlib, Maya APIs, and `render_arnold` VP2 helpers at call time.
Zero expressions, zero scriptJobs, 24/30/60fps accurate pure-DG breathing sway.
"""
from __future__ import annotations

import datetime
import os
from typing import Dict, List, Optional, Tuple

import maya.cmds as cmds

_DEFAULT_DEPTH_SKIP_KEYWORDS: Tuple[str, ...] = (
    "eyeline",
    "mayuge",
    "noseline",
    "namida",
    "eyelash",
    "kage",
)


def _get_scene_fps() -> float:
    """Return active Maya scene FPS, accurately mapping standard and custom `<N>fps` time units."""
    preset_map = {
        "game": 15.0,
        "film": 24.0,
        "pal": 25.0,
        "ntsc": 30.0,
        "show": 48.0,
        "palf": 50.0,
        "ntscf": 60.0,
    }
    try:
        unit = str(cmds.currentUnit(q=True, time=True) or "").strip().lower()
        if unit in preset_map:
            return preset_map[unit]
        if unit.endswith("fps"):
            v = float(unit[:-3])
            if v > 0.0:
                return v
    except Exception:
        pass
    try:
        import maya.mel as mel
        fps = float(mel.eval("currentTimeUnitToFPS"))
        if fps > 0.0:
            return fps
    except Exception:
        pass
    return 24.0


def _unique_name(base: str) -> str:
    if not cmds.objExists(base):
        return base
    i = 1
    while cmds.objExists(f"{base}_{i:02d}"):
        i += 1
    return f"{base}_{i:02d}"


def _find_focus_target(target_node: Optional[str] = None, prefix: Optional[str] = None) -> Optional[str]:
    if target_node and cmds.objExists(target_node):
        return cmds.ls(target_node, long=True)[0]
    sel = cmds.ls(selection=True, type="transform", long=True) or []
    if sel:
        return sel[0]
    pats = []
    if prefix:
        pats.extend([f"{prefix}_*cf_j_head*", f"{prefix}_*cm_j_head*", f"{prefix}_FKHead_M", f"{prefix}_ADV:FKHead_M"])
    pats.extend(["*cf_j_head*", "*cm_j_head*", "*_FKHead_M"])
    for pat in pats:
        hits = cmds.ls(pat, type=("joint", "transform"), long=True) or []
        if hits:
            return hits[0]
    return None


def _build_oscillator_plug(base: str, time_sec_plug: str, freq_mul: float, phase_deg: float, rate_plug: str, use_sin_node: bool) -> Tuple[str, List[str]]:
    """Build a pure-DG sine oscillator returning (output_plug, created_nodes)."""
    nodes: List[str] = []
    md_f = cmds.createNode("multiplyDivide", name=f"{base}_freqMD")
    cmds.connectAttr(time_sec_plug, f"{md_f}.input1X", force=True)
    cmds.connectAttr(rate_plug, f"{md_f}.input2X", force=True)
    nodes.append(md_f)

    md_deg = cmds.createNode("multiplyDivide", name=f"{base}_degMD")
    cmds.connectAttr(f"{md_f}.outputX", f"{md_deg}.input1X", force=True)
    cmds.setAttr(f"{md_deg}.input2X", 360.0 * float(freq_mul))
    nodes.append(md_deg)

    pma = cmds.createNode("plusMinusAverage", name=f"{base}_phasePMA")
    cmds.connectAttr(f"{md_deg}.outputX", f"{pma}.input1D[0]", force=True)
    cmds.setAttr(f"{pma}.input1D[1]", float(phase_deg))
    nodes.append(pma)

    if use_sin_node:
        osc = cmds.createNode("sin", name=f"{base}_sin")
        cmds.connectAttr(f"{pma}.output1D", f"{osc}.input", force=True)
        nodes.append(osc)
        return f"{osc}.output", nodes

    # Fallback for older Maya versions lacking native `sin` DG node: smooth cyclic animCurveUU
    crv = cmds.createNode("animCurveUU", name=f"{base}_waveCRV")
    for deg_v, val_v in ((0.0, 0.0), (90.0, 1.0), (180.0, 0.0), (270.0, -1.0), (360.0, 0.0)):
        cmds.setKeyframe(crv, float=deg_v, value=val_v, inTangentType="auto", outTangentType="auto")
    try:
        cmds.setInfinity(crv, pri="cycle", poi="cycle")
    except Exception:
        pass
    cmds.connectAttr(f"{pma}.output1D", f"{crv}.input", force=True)
    nodes.append(crv)
    return f"{crv}.output", nodes


def create_handheld_cinema_camera(
    name: str = "KK_CinemaCamera",
    focal_length: float = 50.0,
    sway_amp: float = 0.35,
    sway_rate: float = 0.25,
    enable_dof: bool = True,
    f_stop: float = 2.8,
    target_node: Optional[str] = None,
    prefix: Optional[str] = None,
) -> dict:
    """Create a handheld cinema camera with Focus Locator DOF & pure-DG real-time breathing sway."""
    cam_base = _unique_name(name)
    rig_grp = cmds.group(empty=True, name=_unique_name(f"{cam_base}_RIG"))
    sway_grp = cmds.group(empty=True, name=_unique_name(f"{cam_base}_SwayGRP"), parent=rig_grp)
    sway_grp = cmds.ls(sway_grp, long=True)[0]
    focus_loc = cmds.spaceLocator(name=_unique_name(f"{cam_base}_FocusLOC"))[0]
    cam_tr, cam_shp = cmds.camera(focalLength=max(10.0, float(focal_length)))
    cam_tr = cmds.rename(cam_tr, cam_base)
    cam_tr = cmds.parent(cam_tr, sway_grp)[0]
    cam_tr = cmds.ls(cam_tr, long=True)[0]
    cam_shps = cmds.listRelatives(cam_tr, shapes=True, type="camera", fullPath=True) or [cam_shp]
    cam_shp = cam_shps[0]

    tgt = _find_focus_target(target_node=target_node, prefix=prefix)
    tgt_pos = cmds.xform(tgt, q=True, ws=True, translation=True) if tgt else [0.0, 130.0, 0.0]
    cmds.xform(focus_loc, ws=True, translation=tgt_pos)
    cmds.xform(rig_grp, ws=True, translation=(tgt_pos[0], tgt_pos[1] - 4.0, tgt_pos[2] + 185.0))
    cmds.setAttr(f"{rig_grp}.rotate", 0.0, 0.0, 0.0, type="double3")
    cmds.setAttr(f"{sway_grp}.translate", 0.0, 0.0, 0.0, type="double3")
    cmds.setAttr(f"{sway_grp}.rotate", 0.0, 0.0, 0.0, type="double3")
    cmds.setAttr(f"{cam_tr}.translate", 0.0, 0.0, 0.0, type="double3")
    cmds.setAttr(f"{cam_tr}.rotate", 0.0, 0.0, 0.0, type="double3")
    for a, v in (("localScaleX", 6.0), ("localScaleY", 6.0), ("localScaleZ", 6.0)):
        loc_shp = (cmds.listRelatives(focus_loc, shapes=True, fullPath=True) or [None])[0]
        if loc_shp and cmds.attributeQuery(a, node=loc_shp, exists=True):
            cmds.setAttr(f"{loc_shp}.{a}", v)

    # Keyable artist controls directly on camera transform
    cmds.addAttr(cam_tr, longName="SwayEnable", niceName="呼吸微晃开关", attributeType="bool", defaultValue=True, keyable=True)
    cmds.addAttr(cam_tr, longName="SwayAmp", niceName="晃动幅度", attributeType="double", min=0.0, max=5.0, defaultValue=max(0.0, float(sway_amp)), keyable=True)
    cmds.addAttr(cam_tr, longName="SwayRate", niceName="呼吸频率(Hz)", attributeType="double", min=0.05, max=3.0, defaultValue=max(0.05, float(sway_rate)), keyable=True)
    cmds.addAttr(cam_tr, longName="FocusOffset", niceName="对焦微调(cm)", attributeType="double", min=-500.0, max=500.0, defaultValue=0.0, keyable=True)

    # Pure-DG real-time DOF distance link
    dist_node = cmds.createNode("distanceBetween", name=f"{cam_base}_focusDist")
    cmds.connectAttr(f"{cam_tr}.worldMatrix[0]", f"{dist_node}.inMatrix1", force=True)
    cmds.connectAttr(f"{focus_loc}.worldMatrix[0]", f"{dist_node}.inMatrix2", force=True)
    pma_f = cmds.createNode("plusMinusAverage", name=f"{cam_base}_focusAdd")
    cmds.connectAttr(f"{dist_node}.distance", f"{pma_f}.input1D[0]", force=True)
    cmds.connectAttr(f"{cam_tr}.FocusOffset", f"{pma_f}.input1D[1]", force=True)
    clamp_f = cmds.createNode("clamp", name=f"{cam_base}_focusClamp")
    cmds.setAttr(f"{clamp_f}.minR", 5.0)
    cmds.setAttr(f"{clamp_f}.maxR", 100000.0)
    cmds.connectAttr(f"{pma_f}.output1D", f"{clamp_f}.inputR", force=True)
    cmds.connectAttr(f"{clamp_f}.outputR", f"{cam_shp}.focusDistance", force=True)
    cmds.setAttr(f"{cam_shp}.depthOfField", 1 if enable_dof else 0)
    cmds.setAttr(f"{cam_shp}.fStop", max(0.7, min(32.0, float(f_stop))))
    cmds.setAttr(f"{cam_shp}.nearClipPlane", 1.0)
    cmds.setAttr(f"{cam_shp}.farClipPlane", 20000.0)

    # Pure-DG time-scaled breathing sway (matching Maya 2027 timeToUnitConversion contract: divide by build FPS)
    build_fps = _get_scene_fps()
    md_sec = cmds.createNode("multiplyDivide", name=f"{cam_base}_timeSecMD")
    cmds.setAttr(f"{md_sec}.operation", 2)  # divide
    cmds.connectAttr("time1.outTime", f"{md_sec}.input1X", force=True)
    cmds.setAttr(f"{md_sec}.input2X", build_fps)
    sec_plug = f"{md_sec}.outputX"

    use_sin = "sin" in (cmds.allNodeTypes() or [])
    sway_nodes: List[str] = [dist_node, pma_f, clamp_f, md_sec]

    # Gate: effAmp = SwayAmp * SwayEnable
    md_gate = cmds.createNode("multiplyDivide", name=f"{cam_base}_swayGateMD")
    cmds.connectAttr(f"{cam_tr}.SwayAmp", f"{md_gate}.input1X", force=True)
    cmds.connectAttr(f"{cam_tr}.SwayEnable", f"{md_gate}.input2X", force=True)
    sway_nodes.append(md_gate)
    gate_plug = f"{md_gate}.outputX"

    channels = (
        ("tx", 0.61, 0.0, 2.2),
        ("ty", 1.00, 90.0, 1.5),
        ("rx", 0.83, 35.0, 0.65),
        ("ry", 0.47, 140.0, 0.85),
        ("rz", 0.37, 210.0, 0.35),
    )
    for attr, freq_m, phase_d, gain in channels:
        osc_plug, c_nodes = _build_oscillator_plug(
            f"{cam_base}_{attr}", sec_plug, freq_m, phase_d, f"{cam_tr}.SwayRate", use_sin
        )
        md_gain = cmds.createNode("multiplyDivide", name=f"{cam_base}_{attr}_gainMD")
        cmds.connectAttr(osc_plug, f"{md_gain}.input1X", force=True)
        cmds.setAttr(f"{md_gain}.input2X", gain)
        md_out = cmds.createNode("multiplyDivide", name=f"{cam_base}_{attr}_outMD")
        cmds.connectAttr(f"{md_gain}.outputX", f"{md_out}.input1X", force=True)
        cmds.connectAttr(gate_plug, f"{md_out}.input2X", force=True)
        # Connect to sway_grp instead of cam_tr so artist viewport tumbling & keying stay 100% free!
        cmds.connectAttr(f"{md_out}.outputX", f"{sway_grp}.{attr}", force=True)
        sway_nodes.extend(c_nodes)
        sway_nodes.extend([md_gain, md_out])

    return {
        "ok": True,
        "rig_group": rig_grp,
        "sway_group": sway_grp,
        "camera": cam_tr,
        "shape": cam_shp,
        "focus_locator": focus_loc,
        "focus_target": tgt or "",
        "sway_nodes": sway_nodes,
        "fps_at_build": build_fps,
        "dof_enabled": bool(enable_dof),
        "oscillator": "sin" if use_sin else "animCurveUU",
    }


def _active_model_panel() -> str:
    try:
        foc = cmds.getPanel(withFocus=True)
        if foc and cmds.getPanel(typeOf=foc) == "modelPanel":
            return foc
    except Exception:
        pass
    panels = cmds.getPanel(type="modelPanel") or []
    return panels[0] if panels else ""


def _create_zdepth_override(near_cm: float, far_cm: float) -> Tuple[str, List[str]]:
    """Build a temporary ComfyUI-compatible grayscale Z-Depth surfaceShader (near=white, far=black)."""
    surf = cmds.shadingNode("surfaceShader", asShader=True, name="_kk_tmp_zdepth_shd")
    sg = cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name="_kk_tmp_zdepth_SG")
    cmds.connectAttr(f"{surf}.outColor", f"{sg}.surfaceShader", force=True)
    samp = cmds.shadingNode("samplerInfo", asUtility=True, name="_kk_tmp_zdepth_samp")
    md_neg = cmds.createNode("multiplyDivide", name="_kk_tmp_zdepth_neg")
    cmds.connectAttr(f"{samp}.pointCameraZ", f"{md_neg}.input1X", force=True)
    cmds.setAttr(f"{md_neg}.input2X", -1.0)
    sr = cmds.createNode("setRange", name="_kk_tmp_zdepth_rng")
    n_c = max(0.1, float(near_cm))
    f_c = max(n_c + 1.0, float(far_cm))
    cmds.setAttr(f"{sr}.oldMinX", n_c)
    cmds.setAttr(f"{sr}.oldMaxX", f_c)
    cmds.setAttr(f"{sr}.minX", 1.0)
    cmds.setAttr(f"{sr}.maxX", 0.0)
    cmds.connectAttr(f"{md_neg}.outputX", f"{sr}.valueX", force=True)
    for ch in ("R", "G", "B"):
        cmds.connectAttr(f"{sr}.outValueX", f"{surf}.outColor{ch}", force=True)
    return sg, [sg, surf, samp, md_neg, sr]


def _is_depth_skip_mesh(shape_path: str, skip_keywords: Tuple[str, ...]) -> bool:
    """Return True for transparent facial overlay cards (eyeline/mayuge/noseline/namida/kage)."""
    if not skip_keywords:
        return False
    low_shp = shape_path.split("|")[-1].lower()
    pars = cmds.listRelatives(shape_path, parent=True, fullPath=True) or []
    low_par = pars[0].split("|")[-1].lower() if pars else ""
    for kw in skip_keywords:
        k = str(kw).strip().lower()
        if k and (k in low_shp or k in low_par):
            return True
    return False


def _snapshot_mesh_shading_groups(target_shapes: set) -> List[Tuple[str, List[str]]]:
    """Snapshot `(shadingEngine, assigned_members)` for meshes in `target_shapes`."""
    snap: List[Tuple[str, List[str]]] = []
    for sg in cmds.ls(type="shadingEngine") or []:
        members = cmds.sets(sg, q=True) or []
        if not members:
            continue
        matched: List[str] = []
        for m in members:
            obj = m.split(".", 1)[0]
            l_hits = cmds.ls(obj, long=True) or []
            if not l_hits:
                continue
            lp = l_hits[0]
            if lp in target_shapes:
                matched.append(m)
            elif cmds.nodeType(lp) == "transform":
                shps = cmds.listRelatives(lp, shapes=True, type="mesh", fullPath=True) or []
                if any(s in target_shapes for s in shps):
                    matched.append(m)
        if matched:
            snap.append((sg, matched))
    return snap


def run_clean_hd_playblast(
    output_dir: Optional[str] = None,
    width: int = 1920,
    height: int = 1080,
    start_frame: Optional[float] = None,
    end_frame: Optional[float] = None,
    export_depth_pass: bool = False,
    depth_near_cm: float = 40.0,
    depth_far_cm: float = 500.0,
    viewer: bool = True,
    depth_skip_keywords: Tuple[str, ...] = _DEFAULT_DEPTH_SKIP_KEYWORDS,
) -> dict:
    """Run clean VP2 HD playblast (+ optional ComfyUI Z-Depth PNG sequence) and auto-restore VP2 state."""
    from .render_arnold import configure_vp2_hq_playblast, restore_vp2_state

    vp_info = configure_vp2_hq_playblast(enable_ao=True, enable_aa=True, enable_shadows=True)
    prev_state = vp_info.get("prev_state") or {}
    batch_mode = bool(cmds.about(batch=True))
    beauty_path = ""
    depth_path = ""
    skipped_depth_cards: List[str] = []
    restored = False
    panel = _active_model_panel() if not batch_mode else ""
    hide_flags = ("nurbsCurves", "locators", "joints", "grid", "handles", "ikHandles", "cameras", "lights", "hud")
    saved_flags: Dict[str, bool] = {}

    try:
        if not batch_mode and panel:
            for fl in hide_flags:
                try:
                    saved_flags[fl] = bool(cmds.modelEditor(panel, q=True, **{fl: True}))
                    cmds.modelEditor(panel, edit=True, **{fl: False})
                except Exception:
                    pass

            out_root = output_dir or os.path.join(os.path.expanduser("~"), "Documents", "KK_Maya_Playblasts")
            os.makedirs(out_root, exist_ok=True)
            stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            pb_kwargs = {
                "filename": os.path.join(out_root, f"kk_hq_{stamp}"),
                "percent": 100,
                "quality": 100,
                "widthHeight": (int(width), int(height)),
                "showOrnaments": False,
                "viewer": bool(viewer),
                "clearCache": True,
            }
            if start_frame is not None:
                pb_kwargs["startTime"] = float(start_frame)
            if end_frame is not None:
                pb_kwargs["endTime"] = float(end_frame)
            beauty_path = str(cmds.playblast(**pb_kwargs) or "")

            if export_depth_pass:
                all_vis_meshes = [
                    s for s in (cmds.ls(type="mesh", long=True) or [])
                    if not cmds.getAttr(f"{s}.intermediateObject")
                ]
                depth_meshes: List[str] = []
                hidden_cards: List[Tuple[str, bool]] = []
                for s in all_vis_meshes:
                    if _is_depth_skip_mesh(s, depth_skip_keywords):
                        skipped_depth_cards.append(s)
                        try:
                            if not cmds.getAttr(f"{s}.visibility", lock=True) and not (cmds.listConnections(f"{s}.visibility", s=True, d=False) or []):
                                old_v = bool(cmds.getAttr(f"{s}.visibility"))
                                if old_v:
                                    cmds.setAttr(f"{s}.visibility", False)
                                    hidden_cards.append((s, old_v))
                        except Exception:
                            pass
                    else:
                        depth_meshes.append(s)

                sg_snap = _snapshot_mesh_shading_groups(set(depth_meshes))
                z_sg, tmp_nodes = _create_zdepth_override(depth_near_cm, depth_far_cm)
                try:
                    if depth_meshes:
                        cmds.sets(depth_meshes, edit=True, forceElement=z_sg)
                    d_kwargs = {
                        "filename": os.path.join(out_root, f"kk_depth_{stamp}"),
                        "format": "image",
                        "compression": "png",
                        "percent": 100,
                        "quality": 100,
                        "widthHeight": (int(width), int(height)),
                        "showOrnaments": False,
                        "viewer": False,
                        "clearCache": True,
                    }
                    if start_frame is not None:
                        d_kwargs["startTime"] = float(start_frame)
                    if end_frame is not None:
                        d_kwargs["endTime"] = float(end_frame)
                    depth_path = str(cmds.playblast(**d_kwargs) or "")
                finally:
                    for orig_sg, members in sg_snap:
                        if cmds.objExists(orig_sg):
                            try:
                                cmds.sets(members, edit=True, forceElement=orig_sg)
                            except Exception:
                                pass
                    for s_node, old_v in hidden_cards:
                        if cmds.objExists(s_node):
                            try:
                                cmds.setAttr(f"{s_node}.visibility", old_v)
                            except Exception:
                                pass
                    for n in tmp_nodes:
                        if cmds.objExists(n):
                            try:
                                cmds.delete(n)
                            except Exception:
                                pass
    finally:
        for fl, old_v in saved_flags.items():
            try:
                cmds.modelEditor(panel, edit=True, **{fl: old_v})
            except Exception:
                pass
        restored = bool(restore_vp2_state(prev_state))

    return {
        "ok": True,
        "vp2_info": vp_info,
        "beauty_path": beauty_path,
        "depth_path": depth_path,
        "skipped_depth_cards": len(skipped_depth_cards),
        "resolution": [int(width), int(height)],
        "restored_vp2": restored,
        "batch_mode": batch_mode,
        "panel": panel,
    }
