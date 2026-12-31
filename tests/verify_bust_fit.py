"""Targeted headless Maya 2027 verification for bust-fit root fix (feat/v5.2-bust-fit-rootfix).

Tests:
1. ClothedBodyFit sparse delta: waist/back == 0, chest alignment < 0.1 cm, residual-only AutoFitBody.
2. Top/Bra state switching & mutual exclusion (zero double-stacking across 2 slots).
3. 1:1 coplanar garment pulled apart >= 0.2 cm while exposed skin stays strictly == 0.0 cm.
4. _is_cutout_or_sheer_mesh: 50% UV-blank solid texture returns False; 50% UV-covered lace returns True.
"""
from __future__ import annotations

import contextlib
import io
import os
import struct
import sys
import tempfile
import traceback
import zlib
from typing import List, Tuple

import numpy as np

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAYA_ROOT = os.path.join(REPO_ROOT, "maya")
if MAYA_ROOT not in sys.path:
    sys.path.insert(0, MAYA_ROOT)


def _write_png_rgba(path: str, w: int, h: int, rows_rgba: List[bytes]) -> None:
    def _chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    raw = b"".join(b"\x00" + r for r in rows_rgba)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
        + _chunk(b"IDAT", zlib.compress(raw))
        + _chunk(b"IEND", b"")
    )
    with open(path, "wb") as f:
        f.write(png)


def _count_cycles(cmds) -> int:
    res = cmds.cycleCheck(all=True, list=True) or []
    if isinstance(res, bool):
        return 1 if res else 0
    return len(res)


def _make_grid_mesh(cmds, name: str, xs: np.ndarray, ys: np.ndarray, z_fn, flip_winding: bool = False) -> str:
    """Create a grid mesh whose vertices sit at (x, y, z_fn(x, y)) with +Z normals (or -Z if flipped)."""
    import maya.api.OpenMaya as om2

    nx, ny = len(xs), len(ys)
    pts = om2.MPointArray()
    for y in ys:
        for x in xs:
            pts.append(om2.MPoint(float(x), float(y), float(z_fn(float(x), float(y)))))
    poly_counts = []
    poly_connects = []
    for j in range(ny - 1):
        for i in range(nx - 1):
            v0 = j * nx + i
            v1 = v0 + 1
            v2 = v0 + nx + 1
            v3 = v0 + nx
            poly_counts.append(4)
            if flip_winding:
                poly_connects.extend((v0, v3, v2, v1))
            else:
                poly_connects.extend((v0, v1, v2, v3))
    fn = om2.MFnMesh()
    obj = fn.create(pts, poly_counts, poly_connects)
    tr = om2.MFnDagNode(obj).fullPathName()
    return cmds.ls(cmds.rename(tr, name), long=True)[0]


def _get_world_pts(om2, mesh_tr: str) -> np.ndarray:
    import maya.cmds as cmds

    shps = [
        s for s in (cmds.listRelatives(mesh_tr, shapes=True, type="mesh", fullPath=True) or [])
        if not cmds.getAttr(f"{s}.intermediateObject")
    ]
    sel = om2.MSelectionList()
    sel.add(shps[0])
    fn = om2.MFnMesh(sel.getDagPath(0))
    return np.array([[p.x, p.y, p.z] for p in fn.getPoints(om2.MSpace.kWorld)], dtype=np.float32)


def _inject_bs_target(cmds, mesh_tr: str, bs_name: str, alias: str, deltas_dict: dict) -> str:
    hist = [h for h in (cmds.listHistory(mesh_tr, pdo=True) or []) if cmds.nodeType(h) == "blendShape"]
    if hist:
        bs_node = hist[0]
        w_idxs = cmds.getAttr(f"{bs_node}.weight", multiIndices=True) or []
        idx = (max(int(i) for i in w_idxs) + 1) if w_idxs else 0
    else:
        bs_node = cmds.blendShape(mesh_tr, name=bs_name, frontOfChain=True)[0]
        idx = 0
    cmds.setAttr(f"{bs_node}.weight[{idx}]", 0.0)
    comps = [f"vtx[{vi}]" for vi in sorted(deltas_dict.keys())]
    pts = [
        (float(deltas_dict[vi][0]), float(deltas_dict[vi][1]), float(deltas_dict[vi][2]), 1.0)
        for vi in sorted(deltas_dict.keys())
    ]
    item_plug = f"{bs_node}.inputTarget[0].inputTargetGroup[{idx}].inputTargetItem[6000]"
    cmds.setAttr(f"{item_plug}.inputComponentsTarget", len(comps), *comps, type="componentList")
    cmds.setAttr(f"{item_plug}.inputPointsTarget", len(pts), *pts, type="pointArray")
    cmds.aliasAttr(alias, f"{bs_node}.weight[{idx}]")
    return bs_node


def _setup_bust_scene(cmds, om2, prefix: str, cbf_full_scale: float = 1.0):
    """Build synthetic torso (chest dome + waist + back panel) and lifted bra/top domes."""
    cmds.file(new=True, force=True)
    root = cmds.group(empty=True, name=f"{prefix}_ROOT")
    geo = cmds.group(empty=True, name=f"{prefix}_Geometry_GRP", parent=root)
    outfits_grp = cmds.group(empty=True, name=f"{prefix}_Outfits_GRP", parent=geo)

    # Bare front torso: x in [-10, 10], y in [90, 130] (waist y<=110, chest dome y in [115, 130])
    xs = np.linspace(-10.0, 10.0, 21)
    ys = np.linspace(90.0, 130.0, 21)

    def _bare_dome_z(x: float, y: float) -> float:
        r2 = (x / 5.0) ** 2 + ((y - 122.0) / 5.0) ** 2
        return 5.0 + (4.5 * max(0.0, 1.0 - r2) if r2 < 1.0 else 0.0)

    body_tr = _make_grid_mesh(cmds, f"{prefix}_o_body_a", xs, ys, _bare_dome_z)
    body_tr = cmds.ls(cmds.parent(body_tr, geo)[0], long=True)[0]
    bare_pts = _get_world_pts(om2, body_tr)

    # Back skin marker mesh verts merged conceptually: use lower waist band (y <= 110) as untouched zone
    waist_mask = bare_pts[:, 1] <= 110.0
    chest_mask = (bare_pts[:, 1] >= 117.0) & (bare_pts[:, 1] <= 127.0) & (np.abs(bare_pts[:, 0]) <= 5.0)

    # Full-clothed bust target (lifted & compressed -2.0 cm Z relative to bare bust peak)
    def _cbf_target_dz(x: float, y: float) -> float:
        r2 = (x / 5.0) ** 2 + ((y - 122.0) / 5.0) ** 2
        return -2.0 * max(0.0, 1.0 - r2) if r2 < 1.0 else 0.0

    # Top garment sits 0.5 cm outside full ClothedBodyFit surface (so residual pokethrough == 0 when scale==1.0,
    # and == 1.0 cm residual pokethrough when scale==0.5)
    def _top_garment_z(x: float, y: float) -> float:
        return _bare_dome_z(x, y) + _cbf_target_dz(x, y) + 0.5

    def _bra_garment_z(x: float, y: float) -> float:
        return _bare_dome_z(x, y) + _cbf_target_dz(x, y) * 0.75 + 0.45

    full_deltas = {}
    bra_deltas = {}
    for vi, p in enumerate(bare_pts):
        dz_full = _cbf_target_dz(float(p[0]), float(p[1])) * cbf_full_scale
        if abs(dz_full) > 0.02:
            full_deltas[vi] = (0.0, 0.0, dz_full)
        dz_bra = _cbf_target_dz(float(p[0]), float(p[1])) * 0.75
        if abs(dz_bra) > 0.02:
            bra_deltas[vi] = (0.0, 0.0, dz_bra)

    bs_node = _inject_bs_target(cmds, body_tr, f"{prefix}_o_body_a_BS", "ClothedBodyFit_s0_full", full_deltas)
    _inject_bs_target(cmds, body_tr, f"{prefix}_o_body_a_BS", "ClothedBodyFit_s0_bra", bra_deltas)

    # Slot 0: has Top + Bra (covering chest y in [115, 129])
    s0_grp = cmds.group(empty=True, name=f"{prefix}_Outfit_00", parent=outfits_grp)
    top_on = cmds.group(empty=True, name=f"{prefix}_s0_top_on", parent=s0_grp)
    bra_on = cmds.group(empty=True, name=f"{prefix}_s0_bra_on", parent=s0_grp)
    g_xs = np.linspace(-6.0, 6.0, 13)
    g_ys = np.linspace(116.0, 128.0, 13)
    top_m = _make_grid_mesh(cmds, f"{prefix}_s0_top_mesh", g_xs, g_ys, _top_garment_z)
    cmds.parent(top_m, top_on)
    bra_m = _make_grid_mesh(cmds, f"{prefix}_s0_bra_mesh", g_xs, g_ys, _bra_garment_z)
    cmds.parent(bra_m, bra_on)

    # Slot 1: empty outfit to verify slot switching turns off Slot 0 ClothedBodyFit
    s1_grp = cmds.group(empty=True, name=f"{prefix}_Outfit_01", parent=outfits_grp)

    # Head joint above torso so eligible_mask covers all torso verts
    head_j = cmds.joint(name="cf_j_head", position=(0.0, 150.0, 0.0))
    cmds.parent(head_j, root)

    outfits_meta = [
        {"slotIndex": 0, "name": "Wedding", "bodyAlphaMask": ""},
        {"slotIndex": 1, "name": "Casual", "bodyAlphaMask": ""},
    ]
    slot_groups = {
        0: {
            "root": s0_grp,
            "clothes": {
                "top": {"has_half": False, "on_grp": top_on, "half_grp": None},
                "bra": {"has_half": False, "on_grp": bra_on, "half_grp": None},
            },
            "acc_grp": None,
            "acc_items": [],
            "accessory_states": [],
        },
        1: {"root": s1_grp, "clothes": {}, "acc_grp": None, "acc_items": [], "accessory_states": []},
    }
    return root, geo, body_tr, bare_pts, waist_mask, chest_mask, bs_node, full_deltas, outfits_meta, slot_groups, head_j


def _get_body_dag(om2, cmds, body_tr: str):
    shps = [
        s for s in (cmds.listRelatives(body_tr, shapes=True, type="mesh", fullPath=True) or [])
        if not cmds.getAttr(f"{s}.intermediateObject")
    ]
    sel = om2.MSelectionList()
    sel.add(shps[0])
    return sel.getDagPath(0)


def test_1_clothed_body_fit_and_residual(cmds, om2) -> Tuple[bool, str]:
    from kk_maya_pipeline.auto_skin import wire_auto_fit_body
    from kk_maya_pipeline.ctrl_outfit import build_outfit_controller

    # Subcase A: ClothedBodyFit already puts chest 0.5 cm inside Top -> ZERO extra double-shrinking
    prefix = "BF1A"
    root, geo, body_tr, bare_pts, waist_mask, chest_mask, bs_node, full_deltas, outfits_meta, slot_groups, head_j = (
        _setup_bust_scene(cmds, om2, prefix, cbf_full_scale=1.0)
    )
    ctrl = build_outfit_controller(
        outfits_meta, slot_groups, [], "", root, prefix,
        bone_name_to_node={"cf_j_head": head_j}, body_tr=body_tr,
    )
    body_dag = _get_body_dag(om2, cmds, body_tr)
    bf_res = wire_auto_fit_body(geo, body_tr, body_dag, None, [], prefix=prefix, bone_name_to_node={"cf_j_head": head_j})

    cmds.setAttr(f"{ctrl}.OutfitSlot", 0)
    cmds.setAttr(f"{ctrl}.Top", 2)
    cmds.setAttr(f"{ctrl}.Bra", 2)
    cur_pts = _get_world_pts(om2, body_tr)

    waist_disp = float(np.linalg.norm(cur_pts[waist_mask] - bare_pts[waist_mask], axis=1).max())
    expected_chest = bare_pts.copy()
    for vi, d in full_deltas.items():
        expected_chest[vi] += np.array(d, dtype=np.float32)
    chest_err = float(np.linalg.norm(cur_pts[chest_mask] - expected_chest[chest_mask], axis=1).max())
    cycles_a = _count_cycles(cmds)

    # Subcase B: ClothedBodyFit only moves halfway (leaving ~0.5 cm residual pokethrough vs Top)
    prefix_b = "BF1B"
    root_b, geo_b, body_b, bare_b, waist_b, chest_b, bs_b, _, outfits_b, slots_b, head_b = (
        _setup_bust_scene(cmds, om2, prefix_b, cbf_full_scale=0.5)
    )
    ctrl_b = build_outfit_controller(
        outfits_b, slots_b, [], "", root_b, prefix_b,
        bone_name_to_node={"cf_j_head": head_b}, body_tr=body_b,
    )
    dag_b = _get_body_dag(om2, cmds, body_b)
    bf_res_b = wire_auto_fit_body(geo_b, body_b, dag_b, None, [], prefix=prefix_b, bone_name_to_node={"cf_j_head": head_b})
    cmds.setAttr(f"{ctrl_b}.OutfitSlot", 0)
    cmds.setAttr(f"{ctrl_b}.Top", 2)
    cmds.setAttr(f"{ctrl_b}.Bra", 2)
    pts_b = _get_world_pts(om2, body_b)
    # Peak chest vertex (x=0,y=122): bare z=9.5, top z=8.0, cbf_half z=8.5, desired inside top ~7.58 (NOT double-shrunk to ~6.5)
    peak_i = int(np.argmax(bare_b[:, 2]))
    peak_z_b = float(pts_b[peak_i, 2])
    waist_disp_b = float(np.linalg.norm(pts_b[waist_b] - bare_b[waist_b], axis=1).max())
    cycles_b = _count_cycles(cmds)

    ok = (
        waist_disp < 1e-5
        and chest_err < 0.1
        and len(bf_res.get("targets", [])) == 0
        and cycles_a == 0
        and waist_disp_b < 1e-5
        and 7.3 <= peak_z_b <= 7.85
        and len(bf_res_b.get("targets", [])) >= 1
        and cycles_b == 0
    )
    detail = (
        f"waist={waist_disp:.6f}cm chest_err={chest_err:.4f}cm auto_tgs_A={len(bf_res.get('targets', []))} "
        f"res_peak_z={peak_z_b:.3f}cm (target ~7.58) waist_B={waist_disp_b:.6f}cm cycles={cycles_a}/{cycles_b}"
    )
    return ok, detail


def test_2_top_bra_mutual_exclusion(cmds, om2) -> Tuple[bool, str]:
    from kk_maya_pipeline.ctrl_outfit import build_outfit_controller

    prefix = "BF2"
    root, geo, body_tr, bare_pts, _, _, bs_node, _, outfits_meta, slot_groups, head_j = (
        _setup_bust_scene(cmds, om2, prefix, cbf_full_scale=1.0)
    )
    ctrl = build_outfit_controller(
        outfits_meta, slot_groups, [], "", root, prefix,
        bone_name_to_node={"cf_j_head": head_j}, body_tr=body_tr,
    )
    cases = [
        (0, 2, 2, 1.0, 0.0),
        (0, 0, 2, 0.0, 1.0),
        (0, 1, 2, 0.0, 1.0),
        (0, 0, 0, 0.0, 0.0),
        (1, 2, 2, 0.0, 0.0),
    ]
    bad = []
    for sl, top, bra, exp_f, exp_b in cases:
        cmds.setAttr(f"{ctrl}.OutfitSlot", sl)
        cmds.setAttr(f"{ctrl}.Top", top)
        cmds.setAttr(f"{ctrl}.Bra", bra)
        wf = float(cmds.getAttr(f"{bs_node}.ClothedBodyFit_s0_full"))
        wb = float(cmds.getAttr(f"{bs_node}.ClothedBodyFit_s0_bra"))
        if abs(wf - exp_f) > 1e-4 or abs(wb - exp_b) > 1e-4:
            bad.append(f"(s={sl},t={top},b={bra}): got ({wf:.2f},{wb:.2f}) exp ({exp_f:.2f},{exp_b:.2f})")
        if (sl, top, bra) == (0, 0, 0):
            nude_err = float(np.linalg.norm(_get_world_pts(om2, body_tr) - bare_pts, axis=1).max())
            if nude_err > 1e-5:
                bad.append(f"nude_err={nude_err:.6f}")
    cycles = _count_cycles(cmds)
    ok = (not bad) and cycles == 0
    return ok, (f"5/5 truth-table matched cycles={cycles}" if ok else f"FAIL {bad} cycles={cycles}")


def test_3_coplanar_separation(cmds, om2) -> Tuple[bool, str]:
    from kk_maya_pipeline.auto_skin import wire_auto_fit_body
    from kk_maya_pipeline.ctrl_outfit import build_outfit_controller

    prefix = "BF3"
    cmds.file(new=True, force=True)
    root = cmds.group(empty=True, name=f"{prefix}_ROOT")
    geo = cmds.group(empty=True, name=f"{prefix}_Geometry_GRP", parent=root)
    outfits_grp = cmds.group(empty=True, name=f"{prefix}_Outfits_GRP", parent=geo)
    head_j = cmds.joint(name="cf_j_head", position=(0.0, 150.0, 0.0))
    cmds.parent(head_j, root)

    xs = np.linspace(-10.0, 10.0, 21)
    ys = np.linspace(95.0, 115.0, 21)
    body_tr = _make_grid_mesh(cmds, f"{prefix}_o_body_a", xs, ys, lambda _x, _y: 5.0)
    body_tr = cmds.ls(cmds.parent(body_tr, geo)[0], long=True)[0]
    bare_pts = _get_world_pts(om2, body_tr)

    # Exact 1:1 coplanar garment strip covering ONLY left side x in [-10, 0], leaving x in [2, 10] exposed
    s0_grp = cmds.group(empty=True, name=f"{prefix}_Outfit_00", parent=outfits_grp)
    top_on = cmds.group(empty=True, name=f"{prefix}_s0_top_on", parent=s0_grp)
    g_xs = np.linspace(-10.0, 0.0, 11)
    g_ys = np.linspace(95.0, 115.0, 21)
    top_m = _make_grid_mesh(cmds, f"{prefix}_s0_top_mesh", g_xs, g_ys, lambda _x, _y: 5.0)
    cmds.parent(top_m, top_on)

    outfits_meta = [{"slotIndex": 0, "name": "Coplanar", "bodyAlphaMask": ""}]
    slot_groups = {
        0: {
            "root": s0_grp,
            "clothes": {"top": {"has_half": False, "on_grp": top_on, "half_grp": None}},
            "acc_grp": None,
            "acc_items": [],
            "accessory_states": [],
        }
    }
    ctrl = build_outfit_controller(
        outfits_meta, slot_groups, [], "", root, prefix,
        bone_name_to_node={"cf_j_head": head_j}, body_tr=body_tr,
    )
    body_dag = _get_body_dag(om2, cmds, body_tr)
    wire_auto_fit_body(geo, body_tr, body_dag, None, [], prefix=prefix, bone_name_to_node={"cf_j_head": head_j})

    cmds.setAttr(f"{ctrl}.OutfitSlot", 0)
    cmds.setAttr(f"{ctrl}.Top", 2)
    cur_pts = _get_world_pts(om2, body_tr)
    dz = cur_pts[:, 2] - bare_pts[:, 2]

    cov_mask = (bare_pts[:, 0] >= -9.0) & (bare_pts[:, 0] <= -1.0) & (bare_pts[:, 1] >= 97.0) & (bare_pts[:, 1] <= 113.0)
    exp_mask = bare_pts[:, 0] >= 2.0
    min_sep = float((-dz[cov_mask]).min())
    avg_sep = float((-dz[cov_mask]).mean())
    max_exp = float(np.linalg.norm(cur_pts[exp_mask] - bare_pts[exp_mask], axis=1).max())
    cycles = _count_cycles(cmds)

    ok = (min_sep >= 0.2) and (max_exp < 1e-6) and (cycles == 0)
    return ok, f"covered_min_sep={min_sep:.3f}cm avg_sep={avg_sep:.3f}cm exposed_max={max_exp:.6f}cm cycles={cycles}"


def test_4_cutout_uv_sampling(cmds) -> Tuple[bool, str]:
    from kk_maya_pipeline.auto_skin import _is_cutout_or_sheer_mesh

    cmds.file(new=True, force=True)
    tmp_dir = tempfile.mkdtemp(prefix="kk_cutout_test_")
    p_solid = os.path.join(tmp_dir, "solid_50blank.png")
    p_lace = os.path.join(tmp_dir, "lace_50hole.png")
    try:
        w, h = 64, 64
        solid_rows = []
        lace_rows = []
        for y in range(h):
            sr = bytearray()
            lr = bytearray()
            for x in range(w):
                if x < 32:
                    sr.extend((255, 255, 255, 255))
                    if ((x // 4) + (y // 4)) % 2 == 0:
                        lr.extend((255, 255, 255, 255))
                    else:
                        lr.extend((0, 0, 0, 0))
                else:
                    sr.extend((0, 0, 0, 0))
                    lr.extend((0, 0, 0, 0))
            solid_rows.append(bytes(sr))
            lace_rows.append(bytes(lr))
        _write_png_rgba(p_solid, w, h, solid_rows)
        _write_png_rgba(p_lace, w, h, lace_rows)

        def _build_plane(name: str, tex_path: str) -> str:
            tr = cmds.polyPlane(name=name, w=10, h=10, sx=2, sy=2, ch=False)[0]
            cmds.polyEditUV(f"{tr}.map[*]", scaleU=0.46, scaleV=0.96, pu=0.0, pv=0.0)
            cmds.polyEditUV(f"{tr}.map[*]", u=0.02, v=0.02)
            shd = cmds.shadingNode("standardSurface", asShader=True, name=f"{name}_shd")
            sg = cmds.sets(renderable=True, noSurfaceShader=True, empty=True, name=f"{name}_SG")
            cmds.connectAttr(f"{shd}.outColor", f"{sg}.surfaceShader", force=True)
            fnode = cmds.shadingNode("file", asTexture=True, name=f"{name}_file")
            cmds.setAttr(f"{fnode}.fileTextureName", tex_path, type="string")
            cmds.connectAttr(f"{fnode}.outAlpha", f"{shd}.opacityR", force=True)
            cmds.sets(tr, edit=True, forceElement=sg)
            return cmds.listRelatives(tr, shapes=True, type="mesh", fullPath=True)[0]

        solid_shp = _build_plane("solid_plane", p_solid)
        lace_shp = _build_plane("lace_plane", p_lace)
        r_solid = bool(_is_cutout_or_sheer_mesh(solid_shp))
        r_lace = bool(_is_cutout_or_sheer_mesh(lace_shp))
        ok = (r_solid is False) and (r_lace is True)
        return ok, f"solid_50blank={r_solid} (exp False) lace_50hole={r_lace} (exp True)"
    finally:
        for fp in (p_solid, p_lace):
            if os.path.isfile(fp):
                os.remove(fp)
        if os.path.isdir(tmp_dir):
            os.rmdir(tmp_dir)


def main() -> int:
    import maya.standalone

    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        maya.standalone.initialize(name="python")
    import maya.api.OpenMaya as om2
    import maya.cmds as cmds

    tests = [
        ("T1_ClothedBodyFit_ResidualOnly", lambda: test_1_clothed_body_fit_and_residual(cmds, om2)),
        ("T2_TopBra_MutualExclusion", lambda: test_2_top_bra_mutual_exclusion(cmds, om2)),
        ("T3_Coplanar_Separation_ExposedZero", lambda: test_3_coplanar_separation(cmds, om2)),
        ("T4_Cutout_UV_Triangle_Sampling", lambda: test_4_cutout_uv_sampling(cmds)),
    ]
    all_ok = True
    for name, fn in tests:
        try:
            with contextlib.redirect_stdout(buf):
                ok, detail = fn()
            print(f"{'PASS' if ok else 'FAIL'} {name}: {detail}")
            if not ok:
                all_ok = False
        except Exception:
            all_ok = False
            print(f"FAIL {name}: EXCEPTION\n{traceback.format_exc()}")
    print("BUST_FIT_ALL_PASSED" if all_ok else "BUST_FIT_FAILED")
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
