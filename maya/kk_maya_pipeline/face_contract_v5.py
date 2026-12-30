"""v5.0.1 manifest contract helpers for facial shell-without-bones gating & preflight."""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

import maya.cmds as cmds

FLOATING_CARD_KINDS = ("face_card", "eyebrow_card", "eyelash_card", "iris_card")
_ADV_FACE_BONE_NAMES = ("Jaw_M", "LidOuter_L", "LidOuter_R", "BrowOuter_L", "BrowOuter_R")


def strip_ns(name: str) -> str:
    """Strip DAG path and Maya namespace prefix (`a|ns:b` -> `b`)."""
    return str(name or "").split("|")[-1].split(":")[-1]


def build_part_meta_map(
    manifest: Optional[dict] = None,
    expression_summary: Optional[dict] = None,
) -> Dict[str, Dict[str, Any]]:
    """Build a multi-key lookup dict (`id`, `name`, ns-stripped lower) for part metadata."""
    out: Dict[str, Dict[str, Any]] = {}
    if isinstance(manifest, dict):
        parts: List[dict] = list(manifest.get("baseParts") or [])
        if isinstance(manifest.get("parts"), list):
            parts.extend(manifest["parts"])
        for p in parts:
            if not isinstance(p, dict):
                continue
            pid = str(p.get("id") or "")
            pnm = str(p.get("name") or "")
            entry = {
                "id": pid,
                "name": pnm,
                "meshTopologyKind": str(p.get("meshTopologyKind") or "").strip().lower(),
                "blendShapeNames": list(p.get("blendShapeNames") or []),
            }
            for k in (pid, pnm, strip_ns(pid), strip_ns(pnm)):
                if k:
                    out.setdefault(k, entry)
                    out.setdefault(k.lower(), entry)
    if isinstance(expression_summary, dict):
        for bp in expression_summary.get("blendShapeParts") or []:
            if not isinstance(bp, dict):
                continue
            pid = str(bp.get("partId") or "")
            pnm = str(bp.get("meshName") or "")
            bs_names = list(bp.get("blendShapeNames") or [])
            existing = out.get(pid) or out.get(strip_ns(pid).lower()) or out.get(pnm.lower())
            if existing is not None:
                if not existing["blendShapeNames"] and bs_names:
                    existing["blendShapeNames"] = bs_names
            else:
                entry = {"id": pid, "name": pnm, "meshTopologyKind": "", "blendShapeNames": bs_names}
                for k in (pid, pnm, strip_ns(pid), strip_ns(pnm)):
                    if k:
                        out.setdefault(k, entry)
                        out.setdefault(k.lower(), entry)
    return out


def resolve_part_meta(
    part_id: str,
    mesh_name: str = "",
    part_meta_map: Optional[Dict[str, dict]] = None,
    part_id_to_bs: Optional[Dict[str, Tuple[str, Dict[str, str]]]] = None,
) -> Dict[str, Any]:
    """Resolve part metadata stripping namespaces, matching prefixes, and reverse-checking BS geometry."""
    if not part_meta_map:
        return {}
    cands: List[str] = []
    for raw in (part_id, mesh_name):
        if not raw:
            continue
        sn = strip_ns(raw)
        cands.extend([raw, raw.lower(), sn, sn.lower()])
    # Reverse lookup via blendShape geometry transform when caller uses remapped part IDs
    if part_id_to_bs and part_id in part_id_to_bs:
        bs_node = part_id_to_bs[part_id][0]
        if bs_node and cmds.objExists(bs_node):
            try:
                for geom in cmds.blendShape(bs_node, q=True, geometry=True) or []:
                    gs = strip_ns(geom)
                    cands.extend([gs, gs.lower()])
            except Exception:
                pass
    for c in cands:
        if c in part_meta_map:
            return part_meta_map[c]
    # Prefix-stripped fallback (e.g. `CharPrefix_base_004_cf_O_face` matching `base_004_cf_O_face`)
    sn_low = strip_ns(mesh_name or part_id).lower()
    for k, val in part_meta_map.items():
        kl = k.lower()
        if len(kl) >= 6 and (sn_low.endswith(kl) or kl.endswith(sn_low)):
            return val
    return {}


def is_body_part(
    part_id: str,
    part_meta_map: Optional[Dict[str, dict]] = None,
    part_id_to_bs: Optional[Dict[str, Tuple[str, Dict[str, str]]]] = None,
) -> bool:
    """Identify body parts via `meshTopologyKind == 'body'` first, legacy substring fallback second."""
    meta = resolve_part_meta(part_id, "", part_meta_map, part_id_to_bs)
    topo = str(meta.get("meshTopologyKind") or "").lower()
    if topo:
        return topo == "body"
    low = strip_ns(part_id).lower()
    return any(k in low for k in ("o_body", "body_a", "vagina", "nipple"))


def preflight_expression_summary(
    expression_summary: Optional[dict],
    part_meta_map: Optional[Dict[str, dict]] = None,
) -> Dict[str, Any]:
    """Perform zero-.kmesh preflight using `expressionSummary` and `meshTopologyKind`."""
    fbs_avail: Dict[str, bool] = {}
    disabled_groups: List[str] = []
    declared_bs: Dict[str, List[str]] = {}
    if isinstance(expression_summary, dict):
        raw_fbs = expression_summary.get("fbsAvailable")
        if isinstance(raw_fbs, dict):
            for grp in ("eyebrow", "eyes", "mouth"):
                if grp in raw_fbs:
                    ok = bool(raw_fbs[grp])
                    fbs_avail[grp] = ok
                    if not ok:
                        disabled_groups.append(grp)
        for bp in expression_summary.get("blendShapeParts") or []:
            if isinstance(bp, dict) and bp.get("partId"):
                declared_bs[str(bp["partId"])] = list(bp.get("blendShapeNames") or [])

    floating_cards: List[str] = []
    seen_ids = set()
    for meta in (part_meta_map or {}).values():
        pid = str(meta.get("id") or meta.get("name") or "")
        if pid and pid not in seen_ids and meta.get("meshTopologyKind") in FLOATING_CARD_KINDS:
            seen_ids.add(pid)
            floating_cards.append(pid)

    return {
        "has_summary": isinstance(expression_summary, dict) and bool(expression_summary),
        "fbs_available": fbs_avail,
        "disabled_groups": disabled_groups,
        "declared_bs_parts": declared_bs,
        "floating_card_parts": floating_cards,
    }


def scan_adv_face_bones_scoped(root_group: str = "") -> List[str]:
    """Scan ONLY inside `root_group` for unexpected ADV facial bones (multi-character safe)."""
    if not root_group or not cmds.objExists(root_group):
        return []
    found: List[str] = []
    for j in cmds.listRelatives(root_group, allDescendents=True, type="joint", fullPath=True) or []:
        jn = strip_ns(j)
        if jn in _ADV_FACE_BONE_NAMES and jn not in found:
            found.append(jn)
    return found


def measure_card_clearance(
    geo_group: Optional[str],
    part_meta_map: Optional[Dict[str, dict]],
    eye_sep: float,
) -> Dict[str, Any]:
    """Measure eyebrow_card Y-min & front-edge Z clearance (`mayuge_zMax - iris_zMax`)."""
    mayu_y_min: Optional[float] = None
    mayu_z_max: Optional[float] = None
    iris_z_max: Optional[float] = None
    if geo_group and cmds.objExists(geo_group):
        for shp in cmds.listRelatives(geo_group, allDescendents=True, type="mesh", fullPath=True) or []:
            if cmds.getAttr(f"{shp}.intermediateObject"):
                continue
            par = cmds.listRelatives(shp, parent=True, fullPath=True) or []
            if not par:
                continue
            short = strip_ns(par[0])
            meta = resolve_part_meta(short, short, part_meta_map)
            topo = str(meta.get("meshTopologyKind") or "").lower()
            low = short.lower()
            is_brow = (topo == "eyebrow_card") or (not topo and "mayuge" in low)
            is_iris = (topo == "iris_card") or (not topo and ("ohitomi" in low or "iris" in low))
            if not (is_brow or is_iris):
                continue
            bb = cmds.exactWorldBoundingBox(shp)
            if is_brow:
                mayu_y_min = float(bb[1]) if mayu_y_min is None else min(mayu_y_min, float(bb[1]))
                mayu_z_max = float(bb[5]) if mayu_z_max is None else max(mayu_z_max, float(bb[5]))
            if is_iris:
                iris_z_max = float(bb[5]) if iris_z_max is None else max(iris_z_max, float(bb[5]))

    z_gap: Optional[float] = None
    z_ratio: Optional[float] = None
    z_tight = False
    if mayu_z_max is not None and iris_z_max is not None:
        raw_z = mayu_z_max - iris_z_max
        # Extreme anomalous ranges fall back to pure Y ratio; small negative values trigger tight clamp!
        if -3.0 <= raw_z <= max(2.5, eye_sep * 0.8):
            z_gap = round(raw_z, 4)
            z_tight = raw_z <= 0.35
            z_ratio = 0.45 if raw_z <= 0.0 else round(max(0.45, min(1.0, 0.45 + 0.55 * (raw_z / 1.5))), 4)
    return {
        "mayu_y_min": mayu_y_min,
        "mayu_z_max": mayu_z_max,
        "iris_z_max": iris_z_max,
        "z_gap": z_gap,
        "z_ratio": z_ratio,
        "z_tight": z_tight,
    }


def dedup_ledger_entries(entries: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Deduplicate unified 8-field `fallback_ledger` entries by `(code, target)`."""
    out: List[Dict[str, Any]] = []
    seen = set()
    for e in entries:
        key = (str(e.get("code") or ""), str(e.get("target") or ""))
        if key in seen:
            continue
        seen.add(key)
        out.append(e)
    return out
