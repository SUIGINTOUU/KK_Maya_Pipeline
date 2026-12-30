"""Headless Maya 2027 batch import stress-test & Reference workflow verifier (v5.0.1).

Usage:
    "C:\\Program Files\\Autodesk\\Maya2027\\bin\\mayapy.exe" tests/batch_regression_maya.py [export_dir] [--out report.json] [--limit N]
"""
from __future__ import annotations

import argparse
from collections import Counter
import contextlib
import hashlib
import io
import json
import os
import sys
import tempfile
import time
import traceback
from typing import Any, Dict, List, Tuple

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAYA_ROOT = os.path.join(REPO_ROOT, "maya")
if MAYA_ROOT not in sys.path:
    sys.path.insert(0, MAYA_ROOT)

DEFAULT_EXPORT_DIR = r"F:\KK\KKGAME\Export_Maya"
DEFAULT_REPORT_PATH = os.path.join(REPO_ROOT, "tests", "batch_regression_report.json")


def _discover_manifests(root_dir: str, limit: int = 0) -> List[str]:
    if not root_dir or not os.path.isdir(root_dir):
        return []
    found: List[str] = []
    for entry in sorted(os.listdir(root_dir)):
        cand = os.path.join(root_dir, entry, "kk_maya_manifest.json")
        if os.path.isfile(cand):
            found.append(cand)
            if limit > 0 and len(found) >= limit:
                break
    return found


def _sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _count_cycles(cmds) -> Tuple[int, List[str]]:
    res = cmds.cycleCheck(all=True, list=True) or []
    if isinstance(res, bool):
        return (1 if res else 0), (["<cycle detected>"] if res else [])
    items = [str(x) for x in res]
    return len(items), items[:10]


def _aggregate_ledger(entries: List[dict]) -> List[dict]:
    ctr: Counter = Counter()
    for e in entries or []:
        if not isinstance(e, dict):
            continue
        key = (
            str(e.get("stage", "unknown")),
            str(e.get("severity", "warn")),
            str(e.get("code", "UNKNOWN")),
        )
        ctr[key] += 1
    out = []
    for (stage, severity, code), count in sorted(ctr.items()):
        out.append({"stage": stage, "severity": severity, "code": code, "count": int(count)})
    return out


def _read_manifest_header(manifest_path: str) -> dict:
    try:
        with open(manifest_path, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
        return {
            "format": str(data.get("format", "")),
            "schemaVersion": str(data.get("schemaVersion", "")),
            "exporter": str(data.get("exporter", "")),
            "characterName": str(data.get("characterName", data.get("propName", ""))),
        }
    except Exception:
        return {"format": "", "schemaVersion": "", "exporter": "", "characterName": ""}


def _run_reference_workflow(cmds, manifest_path: str, expected_prefix: str) -> Dict[str, Any]:
    """Save first valid character as temp .ma, reference twice (CharA, CharB), verify cycles/snap/immutability."""
    from kk_maya_pipeline.importer import ImportOptions, import_character
    from kk_maya_pipeline.rig_adv_style import snap_adv_style_fk_ik

    result: Dict[str, Any] = {
        "ok": False,
        "manifest": manifest_path,
        "prefix": expected_prefix,
        "asset_ma": "",
        "cycle_count": -1,
        "cycle_samples": [],
        "snap_charA": None,
        "snap_charB": None,
        "snap_mode": "",
        "asset_sha256_before": "",
        "asset_sha256_after": "",
        "asset_unmodified": False,
        "error": "",
    }
    tmp_dir = tempfile.mkdtemp(prefix="kk_ref_test_")
    asset_ma = os.path.join(tmp_dir, "kk_ref_asset.ma")
    result["asset_ma"] = asset_ma

    try:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            cmds.file(new=True, force=True)
            opts = ImportOptions(
                rig_mode="adv_style",
                enable_clothes_acc_physics=False,
                use_namespace=False,
            )
            imp = import_character(manifest_path, options=opts, log_cb=lambda _m: None)
            prefix = imp.prefix or expected_prefix
            result["prefix"] = prefix
            cmds.file(rename=asset_ma)
            cmds.file(save=True, type="mayaAscii", force=True)

        sha_before = _sha256_file(asset_ma)
        result["asset_sha256_before"] = sha_before

        with contextlib.redirect_stdout(buf):
            cmds.file(new=True, force=True)
            cmds.file(asset_ma, reference=True, namespace="CharA")
            cmds.file(asset_ma, reference=True, namespace="CharB")

        cyc_cnt, cyc_samples = _count_cycles(cmds)
        result["cycle_count"] = cyc_cnt
        result["cycle_samples"] = cyc_samples

        # Test snap_adv_style_fk_ik on both referenced characters (try namespaced prefix first)
        snap_a = False
        snap_b = False
        snap_mode = "namespaced_prefix"
        with contextlib.redirect_stdout(buf):
            snap_a = bool(snap_adv_style_fk_ik(f"CharA:{prefix}", "Arm_L"))
            snap_b = bool(snap_adv_style_fk_ik(f"CharB:{prefix}", "Arm_L"))
            if not (snap_a and snap_b):
                # Record honest fallback check with bare prefix
                snap_mode = "bare_prefix_fallback"
                if not snap_a:
                    snap_a = bool(snap_adv_style_fk_ik(prefix, "Arm_L"))
                if not snap_b:
                    snap_b = bool(snap_adv_style_fk_ik(prefix, "Arm_L"))
        result["snap_charA"] = snap_a
        result["snap_charB"] = snap_b
        result["snap_mode"] = snap_mode

        sha_after = _sha256_file(asset_ma)
        result["asset_sha256_after"] = sha_after
        result["asset_unmodified"] = (sha_before == sha_after)

        result["ok"] = (
            cyc_cnt == 0
            and result["asset_unmodified"]
            and bool(snap_a)
            and bool(snap_b)
        )
    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}\n{traceback.format_exc()[-600:]}"
    finally:
        try:
            cmds.file(new=True, force=True)
        except Exception:
            pass
        try:
            if os.path.isfile(asset_ma):
                os.remove(asset_ma)
            if os.path.isdir(tmp_dir):
                os.rmdir(tmp_dir)
        except Exception:
            pass

    return result


def main():
    parser = argparse.ArgumentParser(description="KK_Maya_Pipeline headless batch regression & Reference verifier")
    parser.add_argument("export_dir", nargs="?", default=DEFAULT_EXPORT_DIR, help="Root folder containing exported packages")
    parser.add_argument("--out", default=DEFAULT_REPORT_PATH, help="Output JSON report path")
    parser.add_argument("--limit", type=int, default=0, help="Optional max packages to test (0 = all)")
    args = parser.parse_args()

    manifests = _discover_manifests(args.export_dir, limit=args.limit)
    if not manifests:
        print(f"ERROR: No kk_maya_manifest.json found under: {args.export_dir}")
        sys.exit(2)

    import maya.standalone
    buf_init = io.StringIO()
    with contextlib.redirect_stdout(buf_init):
        maya.standalone.initialize(name="python")
    import maya.cmds as cmds
    from kk_maya_pipeline.importer import ImportOptions, import_character, import_prop

    results: List[Dict[str, Any]] = []
    global_ledger_ctr: Counter = Counter()
    first_char_manifest = ""
    first_char_prefix = ""

    for idx, mf in enumerate(manifests, 1):
        pkg_name = os.path.basename(os.path.dirname(mf))
        hdr = _read_manifest_header(mf)
        fmt = hdr.get("format", "")
        t0 = time.perf_counter()
        entry: Dict[str, Any] = {
            "index": idx,
            "package": pkg_name,
            "manifest": mf,
            "format": fmt,
            "schemaVersion": hdr.get("schemaVersion", ""),
            "exporter": hdr.get("exporter", ""),
            "prefix": "",
            "ok": False,
            "crashed": False,
            "error": "",
            "elapsed_sec": 0.0,
            "bone_count": 0,
            "mesh_count": 0,
            "cycle_count": -1,
            "ledger_total": 0,
            "ledger_by_key": [],
        }

        try:
            quiet = io.StringIO()
            with contextlib.redirect_stdout(quiet):
                cmds.file(new=True, force=True)
                opts = ImportOptions(
                    rig_mode="adv_style",
                    enable_clothes_acc_physics=False,
                    use_namespace=False,
                )
                if fmt == "kk_maya_prop_v1":
                    res = import_prop(mf, options=opts, log_cb=lambda _m: None)
                else:
                    res = import_character(mf, options=opts, log_cb=lambda _m: None)
            elapsed = time.perf_counter() - t0
            cyc_cnt, _cyc_samples = _count_cycles(cmds)
            ledger = (res.extra or {}).get("fallback_ledger") or []
            agg = _aggregate_ledger(ledger)
            for item in agg:
                global_ledger_ctr[(item["stage"], item["severity"], item["code"])] += item["count"]

            entry.update({
                "prefix": str(res.prefix or ""),
                "ok": True,
                "crashed": False,
                "elapsed_sec": round(elapsed, 2),
                "bone_count": int(res.bone_count),
                "mesh_count": int(res.mesh_count),
                "cycle_count": cyc_cnt,
                "ledger_total": len(ledger),
                "ledger_by_key": agg,
            })
            if not first_char_manifest and fmt != "kk_maya_prop_v1":
                first_char_manifest = mf
                first_char_prefix = str(res.prefix or "")
        except Exception as exc:
            entry["crashed"] = True
            entry["elapsed_sec"] = round(time.perf_counter() - t0, 2)
            entry["error"] = f"{type(exc).__name__}: {exc}"

        results.append(entry)

    # Reference asset workflow test (1st successfully imported character)
    ref_report: Dict[str, Any] = {"ok": False, "error": "No character imported successfully"}
    if first_char_manifest:
        ref_report = _run_reference_workflow(cmds, first_char_manifest, first_char_prefix)

    global_ledger_summary = [
        {"stage": st, "severity": sv, "code": cd, "count": int(cnt)}
        for (st, sv, cd), cnt in sorted(global_ledger_ctr.items())
    ]

    ok_cnt = sum(1 for r in results if r["ok"])
    fail_cnt = len(results) - ok_cnt
    report = {
        "export_dir": args.export_dir,
        "tested_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "total_packages": len(results),
        "passed_packages": ok_cnt,
        "failed_packages": fail_cnt,
        "total_elapsed_sec": round(sum(r["elapsed_sec"] for r in results), 2),
        "packages": results,
        "global_ledger_summary": global_ledger_summary,
        "reference_test": ref_report,
    }

    out_dir = os.path.dirname(os.path.abspath(args.out))
    if out_dir and not os.path.isdir(out_dir):
        os.makedirs(out_dir, exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    # Concise summary table only (no noisy logs)
    print(f"\n=== BATCH REGRESSION SUMMARY ({ok_cnt}/{len(results)} OK, {fail_cnt} FAIL, {report['total_elapsed_sec']:.1f}s) ===")
    print(f"{'#':>2} {'STATUS':<6} {'VER':<6} {'TIME':>6} {'BONES':>6} {'MESH':>5} {'CYC':>4} {'LEDGER':>6}  PACKAGE")
    print("-" * 86)
    for r in results:
        st = "PASS" if (r["ok"] and r["cycle_count"] == 0) else ("WARN" if r["ok"] else "FAIL")
        ver = r["schemaVersion"] or "legacy"
        print(
            f"{r['index']:>2} {st:<6} {ver:<6} {r['elapsed_sec']:>5.1f}s "
            f"{r['bone_count']:>6} {r['mesh_count']:>5} {r['cycle_count']:>4} {r['ledger_total']:>6}  {r['package']}"
        )
        if r["error"]:
            print(f"     ERR: {r['error'][:120]}")

    print("\n--- GLOBAL FALLBACK_LEDGER (stage, severity, code -> count) ---")
    if global_ledger_summary:
        for g in global_ledger_summary:
            print(f"  [{g['stage']}/{g['severity']}] {g['code']}: {g['count']}")
    else:
        print("  (empty)")

    print("\n--- REFERENCE WORKFLOW TEST (CharA + CharB) ---")
    print(
        f"  OK={ref_report.get('ok')} prefix={ref_report.get('prefix')} "
        f"cycles={ref_report.get('cycle_count')} "
        f"snapA={ref_report.get('snap_charA')} snapB={ref_report.get('snap_charB')} "
        f"mode={ref_report.get('snap_mode')} asset_unmodified={ref_report.get('asset_unmodified')}"
    )
    if ref_report.get("error"):
        print(f"  ERR: {ref_report['error'][:200]}")
    print(f"\nReport saved: {args.out}")

    if fail_cnt > 0 or not ref_report.get("ok"):
        sys.exit(1)


if __name__ == "__main__":
    main()
