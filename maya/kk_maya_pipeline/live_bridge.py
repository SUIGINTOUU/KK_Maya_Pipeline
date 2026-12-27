"""Local HTTP/1.1 Live Bridge v2 client (+ standalone CLI) for Koikatsu <-> Maya."""
from __future__ import annotations

import argparse
import json
from typing import Any, Dict, Optional
import urllib.error
import urllib.parse
import urllib.request


_NO_PROXY_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _request_json(
    path: str,
    method: str = "GET",
    port: int = 17890,
    timeout: float = 3.0,
) -> Dict[str, Any]:
    url = f"http://127.0.0.1:{int(port)}{path}"
    req = urllib.request.Request(url, method=method)
    if method == "POST":
        req.data = b""
    try:
        with _NO_PROXY_OPENER.open(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw) if raw else {"ok": False, "error": "empty response"}
    except urllib.error.URLError as exc:
        return {"ok": False, "error": f"connection failed: {exc.reason}"}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def check_health(port: int = 17890, timeout: float = 1.5) -> Dict[str, Any]:
    """Ping KK_MayaExporter Live Bridge /health endpoint."""
    return _request_json("/health", method="GET", port=port, timeout=timeout)


def get_status(port: int = 17890, timeout: float = 2.0) -> Dict[str, Any]:
    """Query current exporter busy state, phase, requestId, and last export directory."""
    return _request_json("/status", method="GET", port=port, timeout=timeout)


def get_scene(port: int = 17890, timeout: float = 5.0) -> Dict[str, Any]:
    """Query active characters and Studio props in the running Koikatsu game."""
    return _request_json("/scene", method="GET", port=port, timeout=timeout)


def get_scene_tree(port: int = 17890, timeout: float = 8.0) -> Dict[str, Any]:
    """Query full Studio hierarchy (characters, folders, items, parent links)."""
    return _request_json("/inspect/scene_tree", method="GET", port=port, timeout=timeout)


def inspect_prop(prop_id: int = 0, port: int = 17890, timeout: float = 10.0) -> Dict[str, Any]:
    """Read-only inspection of a prop's Studio metadata, renderers, materials, bones, and BlendShapes."""
    return _request_json(f"/inspect/prop?id={int(prop_id)}", method="GET", port=port, timeout=timeout)


def inspect_character(index: int = 0, port: int = 17890, timeout: float = 10.0) -> Dict[str, Any]:
    """Read-only inspection of a character's slots, clothes state, and all accessories/materials."""
    return _request_json(f"/inspect/character?index={int(index)}", method="GET", port=port, timeout=timeout)


def inspect_render(port: int = 17890, timeout: float = 10.0) -> Dict[str, Any]:
    """Read-only inspection of current Koikatsu global toon ramp, shadow, lights, and post settings."""
    return _request_json("/inspect/render", method="GET", port=port, timeout=timeout)


def export_render_profile(port: int = 17890, timeout: float = 30.0) -> Dict[str, Any]:
    """Export current Koikatsu render_profile.json + _RampG PNG into Export_Maya/_RenderPresets."""
    return _request_json("/export/render_profile", method="POST", port=port, timeout=timeout)


def inspect_camera(port: int = 17890, timeout: float = 8.0) -> Dict[str, Any]:
    return _request_json("/inspect/camera", method="GET", port=port, timeout=timeout)


def export_camera(port: int = 17890, timeout: float = 8.0) -> Dict[str, Any]:
    return _request_json("/export/camera", method="POST", port=port, timeout=timeout)


def inspect_layout(port: int = 17890, timeout: float = 8.0) -> Dict[str, Any]:
    return _request_json("/inspect/layout", method="GET", port=port, timeout=timeout)


def export_layout(port: int = 17890, timeout: float = 8.0) -> Dict[str, Any]:
    return _request_json("/export/layout", method="POST", port=port, timeout=timeout)


def list_animes(group: int = -1, category: int = -1, limit: int = 1000, port: int = 17890, timeout: float = 8.0) -> Dict[str, Any]:
    qs = urllib.parse.urlencode({"group": int(group), "category": int(category), "limit": int(limit)})
    return _request_json(f"/animes/list?{qs}", method="GET", port=port, timeout=timeout)


def export_anime_clip(
    index: int = 0,
    group: int = -1,
    category: int = -1,
    no: int = -1,
    fps: int = 30,
    max_frames: int = 120,
    start_norm: float = 0.0,
    end_norm: float = 1.0,
    speed: float = 0.0,
    pattern: int = -1,
    param1: float = -999.0,
    param2: float = -999.0,
    port: int = 17890,
    timeout: float = 180.0,
) -> Dict[str, Any]:
    params: Dict[str, Any] = {
        "index": int(index),
        "group": int(group),
        "category": int(category),
        "no": int(no),
        "fps": int(fps),
        "maxFrames": int(max_frames),
        "startNorm": round(float(start_norm), 4),
        "endNorm": round(float(end_norm), 4),
    }
    if float(speed) > 0.05:
        params["speed"] = round(float(speed), 3)
    if int(pattern) >= 0:
        params["pattern"] = int(pattern)
    if float(param1) > -100.0:
        params["param1"] = round(float(param1), 3)
    if float(param2) > -100.0:
        params["param2"] = round(float(param2), 3)
    qs = urllib.parse.urlencode(params)
    return _request_json(f"/export/anime_clip?{qs}", method="POST", port=port, timeout=timeout)


def pull_character(index: int = 0, port: int = 17890, timeout: float = 120.0, slots: str = "all") -> Dict[str, Any]:
    """Trigger immediate character export from running game and return exportDir."""
    qs = urllib.parse.urlencode({"index": int(index), "slots": str(slots)})
    return _request_json(f"/pull/character?{qs}", method="POST", port=port, timeout=timeout)


def pull_prop(
    prop_id: int = 0,
    port: int = 17890,
    timeout: float = 120.0,
    include_inactive: Optional[bool] = None,
) -> Dict[str, Any]:
    """Trigger immediate prop export from running game and return exportDir."""
    params: Dict[str, Any] = {"id": int(prop_id)}
    if include_inactive is not None:
        params["includeInactive"] = "1" if include_inactive else "0"
    qs = urllib.parse.urlencode(params)
    return _request_json(f"/pull/prop?{qs}", method="POST", port=port, timeout=timeout)


def list_poses(
    port: int = 17890,
    folder: str = "",
    limit: int = 200,
    timeout: float = 10.0,
) -> Dict[str, Any]:
    """List UserData/Studio/pose folders & .dat files from running game."""
    qs = urllib.parse.urlencode({"folder": str(folder), "limit": int(limit)})
    return _request_json(f"/poses/list?{qs}", method="GET", port=port, timeout=timeout)


def export_hand_presets(
    index: int = 0,
    port: int = 17890,
    timeout: float = 120.0,
) -> Dict[str, Any]:
    """Sample & export all Studio/Maker hand gesture presets to _PoseLibrary/hand_presets."""
    return _request_json(f"/export/hand_presets?index={int(index)}", method="POST", port=port, timeout=timeout)


def export_pose(
    index: int = 0,
    mode: str = "current",
    folder: str = "",
    offset: int = 0,
    limit: int = 30,
    group: int = -1,
    category: int = -1,
    no: int = -1,
    normalized_time: float = 0.0,
    port: int = 17890,
    timeout: float = 180.0,
) -> Dict[str, Any]:
    """Sample & export current, .dat batch, or Studio anime pose to _PoseLibrary/poses."""
    qs = urllib.parse.urlencode({
        "index": int(index),
        "mode": str(mode),
        "folder": str(folder),
        "offset": int(offset),
        "limit": int(limit),
        "group": int(group),
        "category": int(category),
        "no": int(no),
        "time": float(normalized_time),
    })
    return _request_json(f"/export/pose?{qs}", method="POST", port=port, timeout=timeout)


def _cli_main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(description="KK_MayaExporter Live Bridge v3 CLI")
    parser.add_argument(
        "cmd",
        choices=("health", "status", "scene", "tree", "prop", "char", "render", "export-render", "camera", "export-camera", "layout", "export-layout", "animes-list", "export-anime", "pull-prop", "pull-char", "poses-list", "export-hands", "export-pose"),
    )
    parser.add_argument("target", nargs="?", type=int, default=0, help="Prop instanceId or character index")
    parser.add_argument("--port", type=int, default=17890)
    parser.add_argument("--slots", type=str, default="current")
    parser.add_argument("--no-inactive", action="store_true")
    parser.add_argument("--folder", type=str, default="")
    parser.add_argument("--mode", type=str, default="current")
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--limit", type=int, default=30)
    parser.add_argument("--group", type=int, default=-1)
    parser.add_argument("--category", type=int, default=-1)
    parser.add_argument("--no", type=int, default=-1)
    parser.add_argument("--time", type=float, default=0.0)
    parser.add_argument("--out", type=str, default="", help="Optional JSON output file path")
    args = parser.parse_args(argv)

    if args.cmd == "health":
        res = check_health(port=args.port)
    elif args.cmd == "status":
        res = get_status(port=args.port)
    elif args.cmd == "scene":
        res = get_scene(port=args.port)
    elif args.cmd == "tree":
        res = get_scene_tree(port=args.port)
    elif args.cmd == "prop":
        res = inspect_prop(args.target, port=args.port)
    elif args.cmd == "char":
        res = inspect_character(args.target, port=args.port)
    elif args.cmd == "render":
        res = inspect_render(port=args.port)
    elif args.cmd == "export-render":
        res = export_render_profile(port=args.port)
    elif args.cmd == "camera":
        res = inspect_camera(port=args.port)
    elif args.cmd == "export-camera":
        res = export_camera(port=args.port)
    elif args.cmd == "layout":
        res = inspect_layout(port=args.port)
    elif args.cmd == "export-layout":
        res = export_layout(port=args.port)
    elif args.cmd == "animes-list":
        res = list_animes(group=args.group, category=args.category, limit=args.limit, port=args.port)
    elif args.cmd == "export-anime":
        res = export_anime_clip(args.target, group=args.group, category=args.category, no=args.no, port=args.port)
    elif args.cmd == "pull-prop":
        inc = False if args.no_inactive else True
        res = pull_prop(args.target, port=args.port, include_inactive=inc)
    elif args.cmd == "poses-list":
        res = list_poses(port=args.port, folder=args.folder, limit=args.limit)
    elif args.cmd == "export-hands":
        res = export_hand_presets(args.target, port=args.port)
    elif args.cmd == "export-pose":
        res = export_pose(
            args.target, mode=args.mode, folder=args.folder, offset=args.offset,
            limit=args.limit, group=args.group, category=args.category, no=args.no,
            normalized_time=args.time, port=args.port,
        )
    else:
        res = pull_character(args.target, port=args.port, slots=args.slots)

    text = json.dumps(res, ensure_ascii=False, indent=2)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text)
    print(text)
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(_cli_main())
