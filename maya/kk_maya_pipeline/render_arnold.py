"""Maya 2027 Arnold (mtoa) + RTX 4060 8GB Mihoyo-style aiToon render suite.

Key fixes over v4.1.0:
- Detects BOTH compound `.opacity` and child `.opacityR/.opacityG/.opacityB` plugs.
- Wraps `cf_m_body` and transparent clothing/hair shaders in a zero-BRDF `aiStandardSurface`
  emission wrapper (`base=0, specular=0, emission=1, emissionColor=aiToon, opacity=mask`)
  because Arnold 7.5.4 `aiToon` outputs `RGB` (not `CLOSURE`), which causes `aiMixShader` to
  downgrade to `mix_rgba` and turn masked areas into opaque black `(0,0,0,255)`.
- Forces `aiOpaque = 0` on all mesh shapes bound to transparent / static-alpha shaders
  (and `castsShadows = 0` on fully invisible cards such as untextured `noseline`).
- Fixes `baseRamp`/`specRamp` to `type = 0` (V Ramp) for crisp Mihoyo cel shading.
- Fixes `aiSkyDomeLight` rename/parent bug (shadingNode returns transform, not shape).
- Uses verified Arnold 7.5.4 attribute `AAAdaptiveThreshold`, disables `outputVarianceAOVs`
  for non-EXR drivers, disconnects all denoiser imagers (including Maya 2027's default
  `aiImagerDenoiserOidn`) in CPU contour mode, and adds 4 presets tuned for
  RTX 4060 Laptop (8GB VRAM) + Ryzen 7 8845H.
"""

from __future__ import annotations

import json
import math
import os
import re
import subprocess
import tempfile
from typing import Dict, List, Optional, Tuple

import maya.cmds as cmds


ARNOLD_PRESETS: Dict[str, dict] = {
    "toon_draft": {
        "label": "CPU Draft Contour (960x540, ultra-fast)",
        "device": 0,
        "width": 960,
        "height": 540,
        "aa": 2,
        "adaptive": 0,
        "aa_max": 2,
        "adaptive_threshold": 0.04,
        "gi_diffuse": 0,
        "gi_specular": 0,
        "gi_transmission": 0,
        "gi_sss": 0,
        "diff_depth": 0,
        "spec_depth": 1,
        "trans_depth": 4,
        "auto_trans_depth": 10,
        "filter": "contour",
        "filter_width": 1.2,
        "optix": False,
        "gpu_max_tex": 2048,
    },
    "toon_gpu": {
        "label": "GPU RTX 4060 Toon (1080p, no contour filter)",
        "device": 1,
        "width": 1920,
        "height": 1080,
        "aa": 3,
        "adaptive": 1,
        "aa_max": 5,
        "adaptive_threshold": 0.03,
        "gi_diffuse": 1,
        "gi_specular": 1,
        "gi_transmission": 0,
        "gi_sss": 0,
        "diff_depth": 1,
        "spec_depth": 1,
        "trans_depth": 6,
        "auto_trans_depth": 12,
        "filter": "gaussian",
        "filter_width": 1.8,
        "optix": True,
        "gpu_max_tex": 2048,
    },
    "toon_gpu_contour": {
        "label": "GPU RTX 4060 Toon + Contour (1080p, Arnold 7.5.4)",
        "device": 1,
        "width": 1920,
        "height": 1080,
        "aa": 3,
        "adaptive": 1,
        "aa_max": 5,
        "adaptive_threshold": 0.03,
        "gi_diffuse": 1,
        "gi_specular": 1,
        "gi_transmission": 0,
        "gi_sss": 0,
        "diff_depth": 1,
        "spec_depth": 1,
        "trans_depth": 6,
        "auto_trans_depth": 12,
        "filter": "contour",
        "filter_width": 1.4,
        "optix": False,
        "gpu_max_tex": 2048,
    },
    "toon_final": {
        "label": "CPU Final Contour (1080p, balanced GI)",
        "device": 0,
        "width": 1920,
        "height": 1080,
        "aa": 3,
        "adaptive": 1,
        "aa_max": 5,
        "adaptive_threshold": 0.025,
        "gi_diffuse": 1,
        "gi_specular": 1,
        "gi_transmission": 0,
        "gi_sss": 0,
        "diff_depth": 1,
        "spec_depth": 1,
        "trans_depth": 6,
        "auto_trans_depth": 12,
        "filter": "contour",
        "filter_width": 1.5,
        "optix": False,
        "gpu_max_tex": 2048,
    },
    "sss_gpu": {
        "label": "GPU RTX 4060 Realistic SSS (1080p)",
        "device": 1,
        "width": 1920,
        "height": 1080,
        "aa": 3,
        "adaptive": 1,
        "aa_max": 6,
        "adaptive_threshold": 0.025,
        "gi_diffuse": 2,
        "gi_specular": 2,
        "gi_transmission": 2,
        "gi_sss": 2,
        "diff_depth": 1,
        "spec_depth": 1,
        "trans_depth": 8,
        "auto_trans_depth": 12,
        "filter": "gaussian",
        "filter_width": 2.0,
        "optix": True,
        "gpu_max_tex": 2048,
    },
}

_SKIN_KEYWORDS = ("cf_m_body", "cf_m_face", "cm_m_body", "cm_m_face", "skin")
_HAIR_KEYWORDS = ("hair", "toufa", "kami")
_METAL_KEYWORDS = (
    "metal", "gold", "silver", "brass", "copper", "chrome", "iron", "steel",
    "armor", "armour", "buckle", "button", "ring", "chain", "gem", "jewel",
    "crystal", "diamond", "crown", "tiara", "brooch", "ornament", "earring", "necklace",
)
_LEATHER_KEYWORDS = ("leather", "vinyl", "latex", "pvc", "rubber", "patent", "boot", "heel", "shoe", "belt", "corset")
_SILK_KEYWORDS = ("silk", "satin", "ribbon", "velvet", "lace", "chiffon", "organza")
_SKIP_AITOON_KEYWORDS = ("eyeline", "mayuge", "namida", "sirome", "hitomi", "noseline", "gageye")
_OPTIX_IMAGER_NAME = "KK_OptixDenoiser"
_BLOOM_IMAGER_NAME = "KK_BloomLensEffects"
_DENOISER_IMAGER_TYPES = ("aiImagerDenoiserOptix", "aiImagerDenoiserOidn")
_MIN_GPU_VRAM_MB = 2500
_RENDER_PRESET_RIG_GRP = "KK_RenderPreset_LightRig_GRP"
_OWNED_ATTR = "kkRenderPresetOwned"
_OWNED_TAG_ATTR = "kkRenderPresetTag"
_FACE_SHADOW_ATTR = "kkFaceShadowOverridden"

RENDER_STYLE_PRESETS: Dict[str, str] = {
    "kk_native": "恋活原版渲染 (KK Game Native)",
    "mihoyo": "米哈游卡通渲染 (Arnold aiToon)",
    "sss": "写实皮肤渲染 (Arnold SSS)",
    "vp2": "VP2 视口清透预览 (清除预设灯光)",
}

# Auto-assigned per-material cel shading profiles (zero hardcoding per character!).
MATERIAL_PROFILES: Dict[str, dict] = {
    "cloth": {
        "specular": 0.0, "roughness": 0.75, "spec_mode": "none",
        "ind_diff": 0.08, "ind_spec": 0.0,
        "rim_width": 0.08, "rim_tint": (0.95, 0.94, 0.98),
        "edge_scale": 0.45, "edge_color": (0.14, 0.12, 0.18),
        "shadow_floor": 0.68, "shadow_ceil": 0.90, "default_shadow": (0.74, 0.75, 0.84),
        "ramp_pos": 0.44,
    },
    "silk": {
        "specular": 0.06, "roughness": 0.48, "spec_mode": "none",
        "ind_diff": 0.08, "ind_spec": 0.0,
        "rim_width": 0.12, "rim_tint": (0.98, 0.96, 1.0),
        "edge_scale": 0.44, "edge_color": (0.14, 0.12, 0.18),
        "shadow_floor": 0.64, "shadow_ceil": 0.90, "default_shadow": (0.72, 0.73, 0.82),
        "ramp_pos": 0.44,
    },
    "leather": {
        "specular": 0.18, "roughness": 0.34, "spec_mode": "soft",
        "spec_pos0": 0.62, "spec_pos1": 0.86, "spec_peak": 0.58,
        "ind_diff": 0.08, "ind_spec": 0.04,
        "rim_width": 0.15, "rim_tint": (0.96, 0.96, 1.0),
        "edge_scale": 0.48, "edge_color": (0.12, 0.10, 0.16),
        "shadow_floor": 0.58, "shadow_ceil": 0.86, "default_shadow": (0.66, 0.68, 0.78),
        "ramp_pos": 0.45,
    },
    "hair": {
        "specular": 0.14, "roughness": 0.36, "spec_mode": "soft",
        "spec_pos0": 0.60, "spec_pos1": 0.84, "spec_peak": 0.70,
        "ind_diff": 0.10, "ind_spec": 0.05,
        "rim_width": 0.16, "rim_tint": (0.98, 0.96, 1.0),
        "edge_scale": 0.40, "edge_color": (0.14, 0.11, 0.18),
        "shadow_floor": 0.62, "shadow_ceil": 0.86, "default_shadow": (0.74, 0.74, 0.84),
        "ramp_pos": 0.44,
    },
    "metal": {
        "specular": 0.55, "roughness": 0.18, "spec_mode": "hard",
        "spec_pos0": 0.0, "spec_pos1": 0.72, "spec_peak": 1.0,
        "ind_diff": 0.06, "ind_spec": 0.35,
        "rim_width": 0.24, "rim_tint": (1.0, 0.98, 0.94),
        "edge_scale": 0.50, "edge_color": (0.10, 0.09, 0.14),
        "shadow_floor": 0.52, "shadow_ceil": 0.82, "default_shadow": (0.60, 0.63, 0.74),
        "ramp_pos": 0.46,
    },
    "skin": {
        "specular": 0.06, "roughness": 0.45, "spec_mode": "none",
        "ind_diff": 0.08, "ind_spec": 0.0,
        "rim_width": 0.16, "rim_tint": (1.0, 0.94, 0.90),
        "edge_scale": 0.28, "edge_color": (0.28, 0.16, 0.16),
        "shadow_floor": 0.76, "shadow_ceil": 0.92, "default_shadow": (0.84, 0.68, 0.69),
        "ramp_pos": 0.42,
    },
}


def list_toon_profiles() -> List[str]:
    """Return supported profile keys for UI override dropdowns."""
    return ["auto", "cloth", "silk", "leather", "hair", "metal", "skin"]


def ensure_arnold_loaded() -> bool:
    """Load mtoa plugin if not already loaded and return True on success."""
    try:
        if not cmds.pluginInfo("mtoa", query=True, loaded=True):
            cmds.loadPlugin("mtoa", quiet=True)
        return bool(cmds.pluginInfo("mtoa", query=True, loaded=True))
    except Exception:
        return False


def _set_attr_safe(node: str, attr: str, value, attr_type: Optional[str] = None) -> bool:
    if not cmds.objExists(node) or not cmds.attributeQuery(attr, node=node, exists=True):
        return False
    try:
        if attr_type:
            cmds.setAttr(f"{node}.{attr}", value, type=attr_type)
        elif isinstance(value, tuple):
            cmds.setAttr(f"{node}.{attr}", *value, type="double3")
        else:
            cmds.setAttr(f"{node}.{attr}", value)
        return True
    except Exception:
        return False


def _is_skin_shader(shd: str) -> bool:
    low = shd.lower()
    return any(k in low for k in _SKIN_KEYWORDS)


def _is_exr_driver() -> bool:
    if not cmds.objExists("defaultArnoldDriver") or not cmds.attributeQuery("aiTranslator", node="defaultArnoldDriver", exists=True):
        return False
    try:
        return str(cmds.getAttr("defaultArnoldDriver.aiTranslator") or "").lower() == "exr"
    except Exception:
        return False


def _sync_optix_imager(enable: bool) -> None:
    opts = "defaultArnoldRenderOptions"
    if not cmds.objExists(opts) or not cmds.attributeQuery("imagers", node=opts, exists=True):
        return
    plug = f"{opts}.imagers[0]"
    existing = cmds.listConnections(plug, s=True, d=False, p=True) or []
    if enable:
        if "aiImagerDenoiserOptix" not in (cmds.allNodeTypes() or []):
            return
        if existing:
            return
        img = _OPTIX_IMAGER_NAME if cmds.objExists(_OPTIX_IMAGER_NAME) else cmds.createNode("aiImagerDenoiserOptix", name=_OPTIX_IMAGER_NAME, skipSelect=True)
        try:
            cmds.connectAttr(f"{img}.message", plug, force=True)
        except Exception:
            pass
    else:
        for src in existing:
            src_node = src.split(".")[0]
            try:
                ntype = cmds.nodeType(src_node)
            except Exception:
                ntype = ""
            if _OPTIX_IMAGER_NAME in src or ntype in _DENOISER_IMAGER_TYPES:
                try:
                    cmds.disconnectAttr(src, plug)
                except Exception:
                    pass


def _save_render_outline_state(
    enabled: Optional[bool] = None,
    width: Optional[float] = None,
    width_scale: Optional[float] = None,
    color: Optional[Tuple[float, float, float]] = None,
    silhouette_only: Optional[bool] = None,
) -> None:
    if not cmds.objExists("defaultArnoldRenderOptions"):
        return
    opts = "defaultArnoldRenderOptions"
    if enabled is not None:
        if not cmds.attributeQuery("kkRenderOutlineEnabled", node=opts, exists=True):
            cmds.addAttr(opts, longName="kkRenderOutlineEnabled", attributeType="bool", defaultValue=bool(enabled))
        _set_attr_safe(opts, "kkRenderOutlineEnabled", bool(enabled))
    if width is not None:
        if not cmds.attributeQuery("kkRenderOutlineWidth", node=opts, exists=True):
            cmds.addAttr(opts, longName="kkRenderOutlineWidth", attributeType="double", min=0.1, max=8.0, defaultValue=float(width))
        _set_attr_safe(opts, "kkRenderOutlineWidth", max(0.1, min(8.0, float(width))))
    if width_scale is not None:
        if not cmds.attributeQuery("kkRenderOutlineWidthScale", node=opts, exists=True):
            cmds.addAttr(opts, longName="kkRenderOutlineWidthScale", attributeType="double", min=0.05, max=5.0, defaultValue=float(width_scale))
        _set_attr_safe(opts, "kkRenderOutlineWidthScale", max(0.05, min(5.0, float(width_scale))))
    if color is not None and len(color) >= 3:
        if not cmds.attributeQuery("kkRenderOutlineColor", node=opts, exists=True):
            cmds.addAttr(opts, longName="kkRenderOutlineColor", attributeType="double3")
            cmds.addAttr(opts, longName="kkRenderOutlineColorR", attributeType="double", parent="kkRenderOutlineColor")
            cmds.addAttr(opts, longName="kkRenderOutlineColorG", attributeType="double", parent="kkRenderOutlineColor")
            cmds.addAttr(opts, longName="kkRenderOutlineColorB", attributeType="double", parent="kkRenderOutlineColor")
        _set_attr_safe(opts, "kkRenderOutlineColor", (float(color[0]), float(color[1]), float(color[2])))
    if silhouette_only is not None:
        if not cmds.attributeQuery("kkRenderOutlineSilhouetteOnly", node=opts, exists=True):
            cmds.addAttr(opts, longName="kkRenderOutlineSilhouetteOnly", attributeType="bool", defaultValue=bool(silhouette_only))
        _set_attr_safe(opts, "kkRenderOutlineSilhouetteOnly", bool(silhouette_only))


def get_render_outline_options() -> dict:
    """Read persisted render-settings-only black outline options from `defaultArnoldRenderOptions`."""
    opts = "defaultArnoldRenderOptions"
    flt = "defaultArnoldFilter"
    flt_name = str(cmds.getAttr(f"{flt}.aiTranslator") or "") if (cmds.objExists(flt) and cmds.attributeQuery("aiTranslator", node=flt, exists=True)) else ""
    flt_w = float(cmds.getAttr(f"{flt}.width")) if (cmds.objExists(flt) and cmds.attributeQuery("width", node=flt, exists=True)) else 1.5

    enabled = bool(cmds.getAttr(f"{opts}.kkRenderOutlineEnabled")) if (cmds.objExists(opts) and cmds.attributeQuery("kkRenderOutlineEnabled", node=opts, exists=True)) else (flt_name == "contour")
    width = float(cmds.getAttr(f"{opts}.kkRenderOutlineWidth")) if (cmds.objExists(opts) and cmds.attributeQuery("kkRenderOutlineWidth", node=opts, exists=True)) else flt_w
    wscale = float(cmds.getAttr(f"{opts}.kkRenderOutlineWidthScale")) if (cmds.objExists(opts) and cmds.attributeQuery("kkRenderOutlineWidthScale", node=opts, exists=True)) else 1.0
    color = (0.02, 0.02, 0.03)
    if cmds.objExists(opts) and cmds.attributeQuery("kkRenderOutlineColor", node=opts, exists=True):
        try:
            cvals = cmds.getAttr(f"{opts}.kkRenderOutlineColor")[0]
            color = (float(cvals[0]), float(cvals[1]), float(cvals[2]))
        except Exception:
            pass
    sil_only = bool(cmds.getAttr(f"{opts}.kkRenderOutlineSilhouetteOnly")) if (cmds.objExists(opts) and cmds.attributeQuery("kkRenderOutlineSilhouetteOnly", node=opts, exists=True)) else True
    return {
        "enabled": enabled,
        "width": width,
        "width_scale": wscale,
        "color": color,
        "silhouette_only": sil_only,
        "filter": flt_name,
        "filter_width": flt_w,
    }


def _apply_aitoon_outline_settings(
    toon: str,
    shd: str,
    prof: dict,
    is_skin: bool,
    kk_profile: Optional[dict] = None,
    outline_opts: Optional[dict] = None,
) -> None:
    """Configure Arnold render-time `aiToon` silhouette/edge lines (never touches meshes or VP2 shaders)."""
    if outline_opts is not None and outline_opts.get("enabled") is not None:
        if not bool(outline_opts["enabled"]):
            _set_attr_safe(toon, "enableSilhouette", 0)
            _set_attr_safe(toon, "edgeWidthScale", 0.0)
            _set_attr_safe(toon, "silhouetteWidthScale", 0.0)
            return
        raw_col = outline_opts.get("color") or (0.02, 0.02, 0.03)
        ec = (float(raw_col[0]), float(raw_col[1]), float(raw_col[2]))
        wscale = max(0.05, float(outline_opts.get("width_scale", 1.0)))
        sil_only = bool(outline_opts.get("silhouette_only", True))
        sil_w = (max(0.55, prof["edge_scale"] * 1.8) if is_skin else max(0.50, prof["edge_scale"] * 1.25)) * wscale
        _set_attr_safe(toon, "enableSilhouette", 1)
        _set_attr_safe(toon, "silhouetteColor", ec)
        _set_attr_safe(toon, "silhouetteWidthScale", sil_w)
        if sil_only:
            _set_attr_safe(toon, "edgeWidthScale", 0.0)
        else:
            _set_attr_safe(toon, "edgeColor", ec)
            _set_attr_safe(toon, "edgeWidthScale", (0.22 if is_skin else prof["edge_scale"]) * wscale)
        return

    if kk_profile:
        toon_cfg = kk_profile.get("toon") or {}
        lw = float(toon_cfg.get("lineWidthG", 0.25))
        lc = toon_cfg.get("lineColor") or [0.22, 0.16, 0.20]
        ec = (float(lc[0]) * 0.6, float(lc[1]) * 0.6, float(lc[2]) * 0.6) if len(lc) >= 3 else prof["edge_color"]
        if lw <= 0.001:
            _set_attr_safe(toon, "enableSilhouette", 0)
            _set_attr_safe(toon, "edgeWidthScale", 0.0)
            _set_attr_safe(toon, "silhouetteWidthScale", 0.0)
        else:
            esc = max(0.18, min(0.85, lw * 1.3)) * (0.62 if is_skin else 1.0)
            _set_attr_safe(toon, "enableSilhouette", 1)
            _set_attr_safe(toon, "edgeColor", ec)
            _set_attr_safe(toon, "silhouetteColor", ec)
            _set_attr_safe(toon, "edgeWidthScale", esc)
            _set_attr_safe(toon, "silhouetteWidthScale", esc)
    else:
        _set_attr_safe(toon, "enableSilhouette", 1)
        ec = prof["edge_color"]
        _set_attr_safe(toon, "edgeColor", ec)
        _set_attr_safe(toon, "silhouetteColor", ec)
        _set_attr_safe(toon, "edgeWidthScale", prof["edge_scale"])
        _set_attr_safe(toon, "silhouetteWidthScale", prof["edge_scale"])


def _query_free_vram_mb() -> Optional[int]:
    """Query free NVIDIA GPU VRAM in MiB via nvidia-smi (no window flash, short timeout)."""
    try:
        kwargs = {"capture_output": True, "text": True, "timeout": 2.5}
        if os.name == "nt":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        proc = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
            **kwargs,
        )
        if proc.returncode != 0:
            return None
        for line in (proc.stdout or "").splitlines():
            val = line.strip()
            if val.isdigit():
                return int(val)
    except Exception:
        return None
    return None


def _get_autotx_cache_dir() -> str:
    """Return a writable user-temp directory for Arnold `.tx` files (never pollutes export dirs)."""
    cache_dir = os.path.join(tempfile.gettempdir(), "KK_ArnoldTxCache")
    try:
        os.makedirs(cache_dir, exist_ok=True)
    except Exception:
        return ""
    return cache_dir.replace("\\", "/")


def _pause_arnold_ipr_safe() -> None:
    """Best-effort pause of an active Arnold RenderView IPR session before deleting nodes."""
    try:
        if cmds.objExists("defaultArnoldRenderOptions") and cmds.pluginInfo("mtoa", q=True, loaded=True):
            cmds.arnoldRenderView(opt=("Run IPR", "False"))
    except Exception:
        pass


def apply_rtx4060_arnold_settings(
    width: Optional[int] = None,
    height: Optional[int] = None,
    use_toon_contour: bool = True,
    preset: Optional[str] = None,
    allow_gpu_fallback: bool = True,
    enable_outline: Optional[bool] = None,
    outline_width: Optional[float] = None,
) -> dict:
    """Configure Arnold 7.5.4+ for RTX 4060 (8GB VRAM) / Ryzen 7 8845H.

    Backwards-compatible with `(width, height, use_toon_contour)` calls.
    Optional `preset`: `'toon_draft'`, `'toon_gpu'`, `'toon_final'`, or `'sss_gpu'`.
    Optional `enable_outline`: `True` forces Arnold `contour` filter (disables OptiX);
    `False` forces `gaussian` filter; `None` keeps preset default.
    Includes a live free-VRAM guard that falls back to CPU when free VRAM < 2500 MiB
    (prevents `ai.dll+0x1B04B6A` / `nvoptix.dll` allocation crash while games are open).
    """
    if not ensure_arnold_loaded():
        raise RuntimeError("Arnold (mtoa) plugin is not available in this Maya session.")

    preset_key = (preset or ("toon_final" if use_toon_contour else "sss_gpu")).strip().lower()
    if preset_key not in ARNOLD_PRESETS:
        preset_key = "toon_final" if use_toon_contour else "sss_gpu"
    cfg = ARNOLD_PRESETS[preset_key]

    eff_filter = str(cfg["filter"])
    eff_filter_width = float(cfg["filter_width"])
    eff_optix = bool(cfg["optix"])
    if enable_outline is True:
        eff_filter = "contour"
        eff_filter_width = float(outline_width) if outline_width is not None else (eff_filter_width if cfg["filter"] == "contour" else 1.6)
        eff_optix = False
    elif enable_outline is False:
        eff_filter = "gaussian"
        eff_filter_width = 1.8

    free_vram_mb = _query_free_vram_mb() if cfg["device"] == 1 else None
    eff_device = int(cfg["device"])
    vram_fallback = False
    if eff_device == 1 and allow_gpu_fallback and free_vram_mb is not None and free_vram_mb < _MIN_GPU_VRAM_MB:
        eff_device = 0
        eff_optix = False
        vram_fallback = True
        print(
            f"[KK_Maya] Arnold GPU free VRAM={free_vram_mb} MiB < {_MIN_GPU_VRAM_MB} MiB; "
            f"auto-switching '{preset_key}' to CPU & disabling OptiX to avoid ai.dll crash."
        )

    if eff_device == 1:
        tex_mem_mb = max(512, min(1536, int((free_vram_mb - 1500) * 0.5))) if free_vram_mb is not None else 1024
        gpu_max_tex = 1024 if (free_vram_mb is not None and free_vram_mb < 4096) else int(cfg["gpu_max_tex"])
    else:
        tex_mem_mb = 2560
        gpu_max_tex = int(cfg["gpu_max_tex"])

    autotx_enabled = 0 if preset_key == "toon_draft" else 1
    autotx_dir = _get_autotx_cache_dir()

    cmds.setAttr("defaultRenderGlobals.currentRenderer", "arnold", type="string")
    if not cmds.objExists("defaultArnoldRenderOptions"):
        cmds.createNode("aiOptions", name="defaultArnoldRenderOptions", skipSelect=True)
    if not cmds.objExists("defaultArnoldDriver"):
        cmds.createNode("aiAOVDriver", name="defaultArnoldDriver", skipSelect=True)
    if not cmds.objExists("defaultArnoldFilter"):
        cmds.createNode("aiAOVFilter", name="defaultArnoldFilter", skipSelect=True)

    w = int(width) if width is not None else int(cfg["width"])
    h = int(height) if height is not None else int(cfg["height"])
    opts = "defaultArnoldRenderOptions"
    for attr, val in (
        ("renderDevice", eff_device),
        ("render_device_fallback", 1),
        ("threads_autodetect", 1),
        ("AASamples", cfg["aa"]),
        ("enableAdaptiveSampling", cfg["adaptive"]),
        ("AASamplesMax", cfg["aa_max"]),
        ("AAAdaptiveThreshold", cfg["adaptive_threshold"]),
        ("GIDiffuseSamples", cfg["gi_diffuse"]),
        ("GISpecularSamples", cfg["gi_specular"]),
        ("GITransmissionSamples", cfg["gi_transmission"]),
        ("GISssSamples", cfg["gi_sss"]),
        ("GIDiffuseDepth", cfg["diff_depth"]),
        ("GISpecularDepth", cfg["spec_depth"]),
        ("GITransmissionDepth", cfg["trans_depth"]),
        ("autoTransparencyDepth", cfg["auto_trans_depth"]),
        ("use_existing_tiled_textures", 1),
        ("autotx", autotx_enabled),
        ("textureAutotile", 64),
        ("textureMaxMemoryMB", tex_mem_mb),
        ("gpu_max_texture_resolution", gpu_max_tex),
        # Variance AOVs error on non-EXR drivers in MtoA 5.6.4.
        ("outputVarianceAOVs", 1 if (eff_optix and _is_exr_driver()) else 0),
    ):
        _set_attr_safe(opts, attr, val)
    if autotx_dir:
        _set_attr_safe(opts, "textureAutoTxPath", autotx_dir, attr_type="string")

    _set_attr_safe("defaultResolution", "width", w)
    _set_attr_safe("defaultResolution", "height", h)
    _set_attr_safe("defaultResolution", "deviceAspectRatio", float(w) / float(max(1, h)))

    _set_attr_safe("defaultArnoldFilter", "aiTranslator", eff_filter, attr_type="string")
    _set_attr_safe("defaultArnoldFilter", "width", eff_filter_width)
    _sync_optix_imager(eff_optix)
    eff_outline_on = (eff_filter == "contour")
    _save_render_outline_state(enabled=eff_outline_on, width=eff_filter_width)

    return {
        "renderer": "arnold",
        "preset": preset_key,
        "device": f"{cfg['label']} [CPU Fallback]" if vram_fallback else cfg["label"],
        "effective_device": eff_device,
        "free_vram_mb": free_vram_mb,
        "vram_fallback": vram_fallback,
        "autotx": autotx_enabled,
        "autotx_dir": autotx_dir,
        "resolution": (w, h),
        "outline_enabled": eff_outline_on,
        "filter": eff_filter,
        "filter_width": eff_filter_width,
    }


def _rename_parent_light(node: str, new_name: str, rig_grp: str) -> Tuple[str, str]:
    """Normalize shadingNode/directionalLight return (shape OR transform) into (transform, shape)."""
    if cmds.nodeType(node) == "transform":
        tr = node
    else:
        parents = cmds.listRelatives(node, parent=True, fullPath=True) or []
        tr = parents[0] if parents else node
    tr = cmds.rename(tr, new_name)
    tr = cmds.parent(tr, rig_grp)[0]
    shapes = cmds.listRelatives(tr, shapes=True, fullPath=True) or []
    return tr, (shapes[0] if shapes else tr)


def _clean_prefix(prefix: Optional[str]) -> Optional[str]:
    if not prefix:
        return None
    s = str(prefix).split("|")[-1].strip().rstrip("_")
    return s or None


def _tag_owned(node: str, tag: str = "") -> None:
    if not node or not cmds.objExists(node):
        return
    try:
        if not cmds.attributeQuery(_OWNED_ATTR, node=node, exists=True):
            cmds.addAttr(node, longName=_OWNED_ATTR, attributeType="bool", defaultValue=True, keyable=False)
        cmds.setAttr(f"{node}.{_OWNED_ATTR}", 1)
        if tag:
            if not cmds.attributeQuery(_OWNED_TAG_ATTR, node=node, exists=True):
                cmds.addAttr(node, longName=_OWNED_TAG_ATTR, dataType="string", keyable=False)
            cmds.setAttr(f"{node}.{_OWNED_TAG_ATTR}", str(tag), type="string")
    except Exception:
        pass


def _unity_dir_to_maya_rot(wdir: Tuple[float, float, float]) -> Tuple[float, float, float]:
    """Convert Unity left-handed light forward (fx, fy, fz) to Maya directionalLight XYZ Euler (deg)."""
    dx, dy, dz = -float(wdir[0]), float(wdir[1]), float(wdir[2])
    mag = math.sqrt(dx * dx + dy * dy + dz * dz)
    if mag < 1e-8:
        return (-32.0, 36.0, 0.0)
    dx, dy, dz = dx / mag, dy / mag, dz / mag
    yaw = math.degrees(math.atan2(-dx, -dz))
    horiz = math.hypot(dx, dz)
    pitch = math.degrees(math.atan2(dy, horiz))
    return (pitch, yaw, 0.0)


def resolve_render_profile(prefix: Optional[str] = None, explicit_path: Optional[str] = None) -> Tuple[dict, str]:
    """Resolve render_profile.json from explicit path, character _ROOT attr, or built-in default."""
    clean_pref = _clean_prefix(prefix)
    cands: List[str] = []
    if explicit_path:
        cands.append(str(explicit_path))
    if clean_pref and cmds.objExists(f"{clean_pref}_ROOT"):
        root = f"{clean_pref}_ROOT"
        rp = _get_str_attr(root, "kkRenderProfilePath", "")
        if rp:
            cands.append(rp)
        exp_dir = _get_str_attr(root, "kkExportDir", "")
        if exp_dir:
            cands.append(os.path.join(exp_dir, "render_profile.json"))
    builtin_p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "presets", "render_presets", "kk_native_default.json")
    cands.append(builtin_p)
    for p in cands:
        if p and os.path.isfile(p):
            try:
                with open(p, "r", encoding="utf-8-sig") as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    return data, p
            except Exception:
                continue
    return {}, ""


def _collect_owned_nodes() -> List[str]:
    """Query plugin-owned render preset nodes directly by attribute (avoids full DAG scans)."""
    return cmds.ls(f"*.{_OWNED_ATTR}", objectsOnly=True, long=True) or []


def _collect_root_shaders(root_name: str) -> set:
    """Return `standardSurface` shaders assigned to any mesh beneath `root_name`."""
    found = set()
    if not root_name or not cmds.objExists(root_name):
        return found
    meshes = cmds.listRelatives(root_name, allDescendents=True, type="mesh", fullPath=True) or []
    sgs = set()
    for shp in meshes:
        for sg in cmds.listConnections(shp, type="shadingEngine") or []:
            sgs.add(sg)
    for sg in sgs:
        for shd in cmds.listConnections(f"{sg}.surfaceShader", s=True, d=False) or []:
            if cmds.nodeType(shd) == "standardSurface":
                found.add(shd)
    return found


def _shader_name_matches_prefix(node: str, clean_pref: str, target_shaders: set) -> bool:
    short = node.split("|")[-1]
    for shd in target_shaders:
        shd_short = shd.split("|")[-1]
        if short == shd_short or short.startswith(f"{shd_short}_"):
            return True
    # Guard against `CharA` matching `CharA_2_002_*` duplicate imports.
    return bool(short.startswith(f"{clean_pref}_") and re.match(rf"^{re.escape(clean_pref)}_(?!\d+_\d{{3}}_)", short))


def _has_other_active_arnold_chars(clean_pref: str, owned_nodes: List[str], target_set: set) -> bool:
    """Return True if any character other than `clean_pref` still has active `aiToon` nodes."""
    candidates = set()
    for n in owned_nodes:
        if cmds.objExists(n) and cmds.nodeType(n) == "aiToon":
            candidates.add(n)
    for n in cmds.ls(type="aiToon") or []:
        if cmds.objExists(n):
            candidates.add(n)
    for tn in candidates:
        if not _shader_name_matches_prefix(tn, clean_pref, target_set):
            return True
    return False


def cleanup_render_preset_nodes(
    prefix: Optional[str] = None,
    delete_lights: bool = True,
    delete_imagers: bool = True,
    delete_shaders: bool = True,
) -> dict:
    """Remove plugin-owned render preset lights, imagers, and aiToon nodes with strict prefix isolation.

    When `prefix` is specified and another character in the scene still holds active `aiToon`
    nodes, the shared preset light rig and Bloom imager are preserved automatically.
    """
    _pause_arnold_ipr_safe()
    clean_pref = _clean_prefix(prefix)
    del_lights = 0
    del_imagers = 0
    del_shaders = 0
    owned_nodes = _collect_owned_nodes()
    target_shds = _find_character_shaders(clean_pref) if (delete_shaders or clean_pref) else []
    target_set = set(target_shds)
    preserve_shared = bool(clean_pref) and (delete_lights or delete_imagers) and _has_other_active_arnold_chars(clean_pref, owned_nodes, target_set)
    eff_del_lights = bool(delete_lights) and not preserve_shared
    eff_del_imagers = bool(delete_imagers) and not preserve_shared

    if eff_del_lights:
        if cmds.objExists(_RENDER_PRESET_RIG_GRP):
            try:
                cmds.delete(_RENDER_PRESET_RIG_GRP)
                del_lights += 1
            except Exception:
                pass
        for grp in cmds.ls("*_LightRig_GRP*", type="transform", long=True) or []:
            if not cmds.objExists(grp):
                continue
            owned = cmds.attributeQuery(_OWNED_ATTR, node=grp, exists=True)
            children = cmds.listRelatives(grp, children=True, fullPath=True) or []
            has_kk_light = any(
                any(k in ch.split("|")[-1] for k in ("_KeyLight", "_RimLight", "_SkyDome", "_KKLight_"))
                for ch in children
            )
            if owned or has_kk_light:
                try:
                    cmds.delete(grp)
                    del_lights += 1
                except Exception:
                    pass
        for n in owned_nodes:
            if cmds.objExists(n) and cmds.objectType(n, isAType="dagNode"):
                try:
                    cmds.delete(n)
                    del_lights += 1
                except Exception:
                    pass

    if eff_del_imagers:
        opts = "defaultArnoldRenderOptions"
        if cmds.objExists(opts) and cmds.attributeQuery("imagers", node=opts, exists=True):
            for mi in cmds.getAttr(f"{opts}.imagers", multiIndices=True) or []:
                plug = f"{opts}.imagers[{mi}]"
                for src in cmds.listConnections(plug, s=True, d=False, p=True) or []:
                    sn = src.split(".")[0]
                    if sn in (_OPTIX_IMAGER_NAME, _BLOOM_IMAGER_NAME) or cmds.attributeQuery(_OWNED_ATTR, node=sn, exists=True):
                        try:
                            cmds.disconnectAttr(src, plug)
                        except Exception:
                            pass
        if cmds.objExists(_BLOOM_IMAGER_NAME):
            try:
                cmds.delete(_BLOOM_IMAGER_NAME)
                del_imagers += 1
            except Exception:
                pass
        for n in owned_nodes:
            if cmds.objExists(n) and cmds.nodeType(n) == "aiImagerLensEffects":
                try:
                    cmds.delete(n)
                    del_imagers += 1
                except Exception:
                    pass

    if delete_shaders:
        for shd in target_shds:
            sgs = cmds.listConnections(f"{shd}.outColor", s=False, d=True, type="shadingEngine") or []
            for sg in sgs:
                if cmds.attributeQuery("aiSurfaceShader", node=sg, exists=True):
                    for c in cmds.listConnections(f"{sg}.aiSurfaceShader", s=True, d=False, p=True) or []:
                        try:
                            cmds.disconnectAttr(c, f"{sg}.aiSurfaceShader")
                        except Exception:
                            pass
            for cand in (f"{shd}_aiToonOpacity", f"{shd}_aiToon", f"{shd}_aiToon_baseRamp", f"{shd}_aiToon_specRamp"):
                if cmds.objExists(cand):
                    try:
                        cmds.delete(cand)
                        del_shaders += 1
                    except Exception:
                        pass
        shader_cleanup_types = ("aiToon", "aiStandardSurface", "ramp", "samplerInfo", "setRange", "file", "multiplyDivide")
        for n in owned_nodes:
            if not cmds.objExists(n) or cmds.objectType(n, isAType="dagNode"):
                continue
            if cmds.nodeType(n) not in shader_cleanup_types:
                continue
            if clean_pref and not _shader_name_matches_prefix(n, clean_pref, target_set):
                continue
            try:
                cmds.delete(n)
                del_shaders += 1
            except Exception:
                pass
        root_tag = f"|{clean_pref}_ROOT|" if clean_pref else ""
        for shp in cmds.ls(f"*.{_FACE_SHADOW_ATTR}", objectsOnly=True, long=True) or []:
            if not cmds.objExists(shp) or cmds.nodeType(shp) != "mesh":
                continue
            if root_tag and root_tag not in shp:
                continue
            _set_attr_safe(shp, "aiSelfShadows", 1)
            try:
                cmds.deleteAttr(f"{shp}.{_FACE_SHADOW_ATTR}")
            except Exception:
                pass

    return {
        "deleted_lights": del_lights,
        "deleted_imagers": del_imagers,
        "deleted_shaders": del_shaders,
        "preserved_shared_rig": preserve_shared,
    }


def create_mihoyo_anime_light_rig(prefix: str = "KK_Mihoyo") -> str:
    """Create a calibrated 3-point + subtle skydome anime lighting rig for Arnold (ACEScg-safe)."""
    ensure_arnold_loaded()
    clean_pref = _clean_prefix(prefix) or "KK_Mihoyo"
    cleanup_render_preset_nodes(prefix=None, delete_lights=True, delete_imagers=False, delete_shaders=False)
    rig_grp = cmds.group(empty=True, name=_RENDER_PRESET_RIG_GRP)
    _tag_owned(rig_grp, "mihoyo")

    key_node = cmds.directionalLight(intensity=1.35, rgb=(1.0, 0.96, 0.92))
    key_tr, key_shp = _rename_parent_light(key_node, f"{clean_pref}_KeyLight", rig_grp)
    cmds.setAttr(f"{key_tr}.rotate", -32.0, 36.0, 0.0, type="double3")
    _set_attr_safe(key_shp, "aiAngle", 1.8)
    _tag_owned(key_tr, "mihoyo")
    _tag_owned(key_shp, "mihoyo")

    rim_node = cmds.directionalLight(intensity=0.72, rgb=(0.78, 0.88, 1.0))
    rim_tr, rim_shp = _rename_parent_light(rim_node, f"{clean_pref}_RimLight", rig_grp)
    cmds.setAttr(f"{rim_tr}.rotate", -15.0, -145.0, 0.0, type="double3")
    _set_attr_safe(rim_shp, "aiAngle", 1.0)
    _tag_owned(rim_tr, "mihoyo")
    _tag_owned(rim_shp, "mihoyo")

    if "aiSkyDomeLight" in (cmds.allNodeTypes() or []):
        sky_node = cmds.shadingNode("aiSkyDomeLight", asLight=True)
        sky_tr, sky_shp = _rename_parent_light(sky_node, f"{clean_pref}_SkyDome", rig_grp)
        _set_attr_safe(sky_shp, "intensity", 0.22)
        _set_attr_safe(sky_shp, "color", (0.90, 0.94, 1.0))
        _set_attr_safe(sky_shp, "camera", 0)
        _set_attr_safe(sky_shp, "samples", 1)
        _tag_owned(sky_tr, "mihoyo")
        _tag_owned(sky_shp, "mihoyo")

    return rig_grp


def create_kk_native_light_rig(profile: dict, prefix: str = "KK_Native") -> Tuple[str, str]:
    """Create a 1:1 Koikatsu-calibrated Arnold light rig from render_profile.json."""
    ensure_arnold_loaded()
    clean_pref = _clean_prefix(prefix) or "KK_Native"
    cleanup_render_preset_nodes(prefix=None, delete_lights=True, delete_imagers=False, delete_shaders=False)
    rig_grp = cmds.group(empty=True, name=_RENDER_PRESET_RIG_GRP)
    _tag_owned(rig_grp, "kk_native")

    lights = list(profile.get("lights") or [])
    if not lights:
        lights = [{
            "name": "KK_CharaKeyLight", "role": "chara_key", "type": "Directional",
            "color": [1.0, 0.97, 0.95], "intensity": 1.0, "wdir": [-0.36, -0.37, 0.855],
            "shadows": True, "shadowStrength": 0.65,
        }]

    rim_shape = ""
    dir_count = 0
    for idx, ld in enumerate(lights):
        ltype = str(ld.get("type", "Directional"))
        col = ld.get("color") or [1.0, 0.97, 0.95]
        rgb = (float(col[0]), float(col[1]), float(col[2]))
        raw_int = float(ld.get("intensity", 1.0))
        wpos = ld.get("wpos") or [0.0, 1.6, 2.0]
        wdir = ld.get("wdir") or [-0.36, -0.37, 0.855]
        shadows = bool(ld.get("shadows", True))
        shd_str = float(ld.get("shadowStrength", 0.65))
        role = str(ld.get("role", "light"))
        lname = f"{clean_pref}_KKLight_{idx}_{role}"

        if ltype == "Point":
            ln = cmds.pointLight(intensity=max(10.0, raw_int * 800.0), rgb=rgb)
            tr, shp = _rename_parent_light(ln, lname, rig_grp)
            cmds.setAttr(f"{tr}.translate", -float(wpos[0]) * 100.0, float(wpos[1]) * 100.0, float(wpos[2]) * 100.0, type="double3")
            _set_attr_safe(shp, "decayRate", 2)
        elif ltype == "Spot":
            ln = cmds.spotLight(intensity=max(10.0, raw_int * 1000.0), rgb=rgb, coneAngle=float(ld.get("spotAngle", 35.0)))
            tr, shp = _rename_parent_light(ln, lname, rig_grp)
            cmds.setAttr(f"{tr}.translate", -float(wpos[0]) * 100.0, float(wpos[1]) * 100.0, float(wpos[2]) * 100.0, type="double3")
            rot = _unity_dir_to_maya_rot((float(wdir[0]), float(wdir[1]), float(wdir[2])))
            cmds.setAttr(f"{tr}.rotate", rot[0], rot[1], rot[2], type="double3")
        else:
            cal_int = max(0.35, min(2.2, raw_int * 1.15))
            ln = cmds.directionalLight(intensity=cal_int, rgb=rgb)
            tr, shp = _rename_parent_light(ln, lname, rig_grp)
            rot = _unity_dir_to_maya_rot((float(wdir[0]), float(wdir[1]), float(wdir[2])))
            cmds.setAttr(f"{tr}.rotate", rot[0], rot[1], rot[2], type="double3")
            _set_attr_safe(shp, "aiAngle", 1.2)
            _set_attr_safe(shp, "aiCastShadows", 1 if shadows else 0)
            _set_attr_safe(shp, "aiShadowDensity", max(0.2, min(1.0, shd_str)))
            dir_count += 1
            if role == "rim" or (dir_count > 1 and not rim_shape):
                rim_shape = shp
        _tag_owned(tr, "kk_native")
        _tag_owned(shp, "kk_native")

    if not rim_shape:
        rim_node = cmds.directionalLight(intensity=0.35, rgb=(0.85, 0.92, 1.0))
        rim_tr, rim_shape = _rename_parent_light(rim_node, f"{clean_pref}_RimLight", rig_grp)
        cmds.setAttr(f"{rim_tr}.rotate", -15.0, -145.0, 0.0, type="double3")
        _set_attr_safe(rim_shape, "aiAngle", 1.0)
        _set_attr_safe(rim_shape, "aiCastShadows", 0)
        _tag_owned(rim_tr, "kk_native")
        _tag_owned(rim_shape, "kk_native")

    if "aiSkyDomeLight" in (cmds.allNodeTypes() or []):
        amb = profile.get("ambient") or {}
        sc = amb.get("skyColor") or amb.get("lightColor") or [0.92, 0.94, 1.0]
        amb_int = float(amb.get("intensity", 1.0))
        sky_node = cmds.shadingNode("aiSkyDomeLight", asLight=True)
        sky_tr, sky_shp = _rename_parent_light(sky_node, f"{clean_pref}_SkyDome", rig_grp)
        _set_attr_safe(sky_shp, "intensity", max(0.14, min(0.45, amb_int * 0.24)))
        _set_attr_safe(sky_shp, "color", (float(sc[0]), float(sc[1]), float(sc[2])))
        _set_attr_safe(sky_shp, "camera", 0)
        _set_attr_safe(sky_shp, "samples", 1)
        _tag_owned(sky_tr, "kk_native")
        _tag_owned(sky_shp, "kk_native")

    return rig_grp, rim_shape


def create_sss_studio_light_rig(prefix: str = "KK_SSS") -> str:
    """Create a soft 3-point + skydome rig for realistic SSS skin rendering."""
    ensure_arnold_loaded()
    clean_pref = _clean_prefix(prefix) or "KK_SSS"
    cleanup_render_preset_nodes(prefix=None, delete_lights=True, delete_imagers=False, delete_shaders=False)
    rig_grp = cmds.group(empty=True, name=_RENDER_PRESET_RIG_GRP)
    _tag_owned(rig_grp, "sss")

    key_node = cmds.directionalLight(intensity=1.6, rgb=(1.0, 0.95, 0.90))
    key_tr, key_shp = _rename_parent_light(key_node, f"{clean_pref}_KeyLight", rig_grp)
    cmds.setAttr(f"{key_tr}.rotate", -35.0, 42.0, 0.0, type="double3")
    _set_attr_safe(key_shp, "aiAngle", 6.0)
    _tag_owned(key_tr, "sss")
    _tag_owned(key_shp, "sss")

    rim_node = cmds.directionalLight(intensity=0.85, rgb=(0.82, 0.90, 1.0))
    rim_tr, rim_shp = _rename_parent_light(rim_node, f"{clean_pref}_RimLight", rig_grp)
    cmds.setAttr(f"{rim_tr}.rotate", -18.0, -140.0, 0.0, type="double3")
    _set_attr_safe(rim_shp, "aiAngle", 4.0)
    _tag_owned(rim_tr, "sss")
    _tag_owned(rim_shp, "sss")

    if "aiSkyDomeLight" in (cmds.allNodeTypes() or []):
        sky_node = cmds.shadingNode("aiSkyDomeLight", asLight=True)
        sky_tr, sky_shp = _rename_parent_light(sky_node, f"{clean_pref}_SkyDome", rig_grp)
        _set_attr_safe(sky_shp, "intensity", 0.35)
        _set_attr_safe(sky_shp, "color", (0.94, 0.96, 1.0))
        _set_attr_safe(sky_shp, "camera", 0)
        _set_attr_safe(sky_shp, "samples", 2)
        _tag_owned(sky_tr, "sss")
        _tag_owned(sky_shp, "sss")

    return rig_grp


def _find_character_shaders(prefix: Optional[str] = None) -> List[str]:
    all_shds = cmds.ls(type="standardSurface") or []
    clean_pref = _clean_prefix(prefix)
    if not clean_pref:
        return all_shds
    root_name = f"{clean_pref}_ROOT"
    if cmds.objExists(root_name):
        assigned = _collect_root_shaders(root_name)
        if assigned:
            return sorted(assigned)
    # Guard against `CharA` matching `CharA_2_002_*` duplicate imports.
    pat = re.compile(rf"^{re.escape(clean_pref)}_(?!\d+_\d{{3}}_)")
    return [s for s in all_shds if s.startswith(f"{clean_pref}_") and pat.match(s)]


def _get_opacity_source_plug(shd: str) -> Optional[str]:
    """Return a scalar float plug driving `standardSurface.opacity` (compound OR R/G/B child)."""
    if not cmds.attributeQuery("opacity", node=shd, exists=True):
        return None
    for plug_name in ("opacity", "opacityR", "opacityG", "opacityB"):
        conns = cmds.listConnections(f"{shd}.{plug_name}", s=True, d=False, p=True) or []
        if not conns:
            continue
        src = conns[0]
        if plug_name == "opacity":
            node, _, attr = src.partition(".")
            if attr == "output" and cmds.attributeQuery("outputR", node=node, exists=True):
                return f"{node}.outputR"
            if attr == "outColor" and cmds.attributeQuery("outColorR", node=node, exists=True):
                return f"{node}.outColorR"
        return src
    return None


def _get_static_opacity_min(shd: str) -> float:
    if _get_opacity_source_plug(shd):
        return 1.0
    if not cmds.attributeQuery("opacity", node=shd, exists=True):
        return 1.0
    try:
        op = cmds.getAttr(f"{shd}.opacity")[0]
        return min(float(op[0]), float(op[1]), float(op[2]))
    except Exception:
        return 1.0


def _collect_shader_shapes(shd: str) -> Tuple[List[str], List[str]]:
    """Return (all_shapes, single_shader_shapes) bound to `shd`'s shadingGroups."""
    sgs = cmds.listConnections(f"{shd}.outColor", s=False, d=True, type="shadingEngine") or []
    all_shapes = set()
    whole_shapes = set()
    for sg in sgs:
        for member in cmds.sets(sg, q=True) or []:
            is_face = ".f[" in member
            base = member.split(".f[")[0]
            if not cmds.objExists(base):
                continue
            shapes = [base] if cmds.nodeType(base) == "mesh" else (cmds.listRelatives(base, shapes=True, fullPath=True) or [])
            for shp in shapes:
                if cmds.nodeType(shp) == "mesh":
                    all_shapes.add(shp)
                    if not is_face:
                        whole_shapes.add(shp)
    return sorted(all_shapes), sorted(whole_shapes)


def sync_arnold_opacity_flags(prefix: Optional[str] = None) -> int:
    """Disable `aiOpaque` on every mesh shape bound to an alpha-mapped or static-transparent shader."""
    updated = 0
    for shd in _find_character_shaders(prefix):
        has_conn = _get_opacity_source_plug(shd) is not None
        min_op = _get_static_opacity_min(shd)
        if not has_conn and min_op >= 0.999:
            continue
        all_shapes, whole_shapes = _collect_shader_shapes(shd)
        for shp in all_shapes:
            if _set_attr_safe(shp, "aiOpaque", 0):
                updated += 1
        if not has_conn and min_op <= 0.001:
            for shp in whole_shapes:
                _set_attr_safe(shp, "castsShadows", 0)
    return updated


def _should_skip_aitoon(shd: str) -> bool:
    """Skip only eye/brow/tear/noseline cards; NEVER skip body or transparent clothes."""
    low = shd.lower()
    return any(k in low for k in _SKIP_AITOON_KEYWORDS)


def _get_str_attr(node: str, attr: str, default: str = "") -> str:
    if not cmds.attributeQuery(attr, node=node, exists=True):
        return default
    try:
        return str(cmds.getAttr(f"{node}.{attr}") or default)
    except Exception:
        return default


def _get_num_attr(node: str, attr: str, default: float = -1.0) -> float:
    if not cmds.attributeQuery(attr, node=node, exists=True):
        return default
    try:
        return float(cmds.getAttr(f"{node}.{attr}"))
    except Exception:
        return default


def _classify_material_profile(shd: str) -> str:
    """Auto-classify any Koikatsu shader into cloth/silk/leather/hair/metal/skin."""
    override = _get_str_attr(shd, "kkToonProfileOverride", "").strip().lower()
    if override in MATERIAL_PROFILES:
        return override
    low = shd.lower()
    kk_shd = _get_str_attr(shd, "kkShader", "").lower()
    combined = f"{low} {kk_shd}"

    if _is_skin_shader(shd) or "main_skin" in kk_shd:
        return "skin"
    if any(k in combined for k in _HAIR_KEYWORDS):
        return "hair"

    metallic = _get_num_attr(shd, "kkMetallic", -1.0)
    smoothness = _get_num_attr(shd, "kkSmoothness", -1.0)
    spec_pow = _get_num_attr(shd, "kkSpecularPower", -1.0)

    if metallic >= 0.5 or any(k in combined for k in _METAL_KEYWORDS):
        return "metal"
    if spec_pow >= 0.0:
        if spec_pow > 0.40:
            return "metal"
        if spec_pow > 0.18 or smoothness >= 0.60 or any(k in combined for k in _LEATHER_KEYWORDS):
            return "leather"
        if spec_pow > 0.08 or any(k in combined for k in _SILK_KEYWORDS):
            return "silk"
        return "cloth"

    # Legacy scene fallback (imported before `kk*` metadata existed).
    if any(k in combined for k in _LEATHER_KEYWORDS):
        return "leather"
    if any(k in combined for k in _SILK_KEYWORDS):
        return "silk"
    return "cloth"


def _resolve_shadow_color(shd: str, prof: dict, is_skin: bool) -> Tuple[float, float, float]:
    """Derive cel shadow tint from the card's `kkShadowColor` with safe brightness bounds."""
    floor = float(prof["shadow_floor"])
    ceil = float(prof["shadow_ceil"])
    def_col = prof["default_shadow"]
    if not cmds.attributeQuery("kkShadowColor", node=shd, exists=True):
        return def_col
    try:
        r, g, b = cmds.getAttr(f"{shd}.kkShadowColor")[0]
        r, g, b = float(r), float(g), float(b)
    except Exception:
        return def_col
    if (r + g + b) < 0.35 or min(r, g, b) >= 0.95:
        return def_col
    sr = max(floor, min(ceil, r))
    sg = max(floor, min(ceil, g))
    sb = max(floor, min(ceil, b))
    if is_skin and sr < 0.80:
        sr = 0.80
    return (sr, sg, sb)


def _configure_cel_ramp(rmp: str, shadow_rgb: Tuple[float, float, float], ramp_pos: float) -> None:
    # Arnold aiToon samples tonemap ramps along V (`type = 0`), NOT U (`1`).
    _set_attr_safe(rmp, "type", 0)
    _set_attr_safe(rmp, "interpolation", 0)
    cmds.setAttr(f"{rmp}.colorEntryList[0].position", 0.0)
    cmds.setAttr(f"{rmp}.colorEntryList[0].color", shadow_rgb[0], shadow_rgb[1], shadow_rgb[2], type="double3")
    cmds.setAttr(f"{rmp}.colorEntryList[1].position", float(ramp_pos))
    cmds.setAttr(f"{rmp}.colorEntryList[1].color", 1.0, 1.0, 1.0, type="double3")


def _configure_spec_ramp(toon: str, shd: str, prof: dict) -> None:
    mode = prof["spec_mode"]
    dst = f"{toon}.specularTonemap"
    if mode == "none":
        for src in cmds.listConnections(dst, s=True, d=False, p=True) or []:
            try:
                cmds.disconnectAttr(src, dst)
            except Exception:
                pass
        return

    spec_rmp_name = f"{toon}_specRamp"
    spec_rmp = spec_rmp_name if cmds.objExists(spec_rmp_name) else cmds.shadingNode("ramp", asTexture=True, name=spec_rmp_name)
    _set_attr_safe(spec_rmp, "type", 0)  # V ramp
    peak = float(prof.get("spec_peak", 1.0))
    if mode == "soft":
        _set_attr_safe(spec_rmp, "interpolation", 1)  # linear soft sheen
        cmds.setAttr(f"{spec_rmp}.colorEntryList[0].position", 0.0)
        cmds.setAttr(f"{spec_rmp}.colorEntryList[0].color", 0.0, 0.0, 0.0, type="double3")
        cmds.setAttr(f"{spec_rmp}.colorEntryList[1].position", float(prof.get("spec_pos0", 0.60)))
        cmds.setAttr(f"{spec_rmp}.colorEntryList[1].color", 0.0, 0.0, 0.0, type="double3")
        cmds.setAttr(f"{spec_rmp}.colorEntryList[2].position", float(prof.get("spec_pos1", 0.85)))
        cmds.setAttr(f"{spec_rmp}.colorEntryList[2].color", peak, peak, peak, type="double3")
    else:
        _set_attr_safe(spec_rmp, "interpolation", 0)  # crisp metal/gem step
        try:
            cmds.removeMultiInstance(f"{spec_rmp}.colorEntryList[2]", b=True)
        except Exception:
            pass
        cmds.setAttr(f"{spec_rmp}.colorEntryList[0].position", 0.0)
        cmds.setAttr(f"{spec_rmp}.colorEntryList[0].color", 0.0, 0.0, 0.0, type="double3")
        cmds.setAttr(f"{spec_rmp}.colorEntryList[1].position", float(prof.get("spec_pos1", 0.72)))
        cmds.setAttr(f"{spec_rmp}.colorEntryList[1].color", peak, peak, peak, type="double3")
    if not cmds.isConnected(f"{spec_rmp}.outColor", dst):
        cmds.connectAttr(f"{spec_rmp}.outColor", dst, force=True)


def _configure_kk_native_cel_ramp(rmp: str, shadow_rgb: Tuple[float, float, float], ramp_samples: list) -> None:
    _set_attr_safe(rmp, "type", 0)
    valid_stops = [st for st in ramp_samples if isinstance(st, (list, tuple)) and len(st) >= 4]
    if len(valid_stops) < 2:
        _configure_cel_ramp(rmp, shadow_rgb, 0.45)
        return
    max_gb = max(max(float(st[2]), float(st[3])) for st in valid_stops)
    max_r = max(float(st[1]) for st in valid_stops)
    is_single_r = (max_gb < 0.02 and max_r > 0.2)

    lums: List[Tuple[float, float]] = []
    for st in valid_stops:
        pos = max(0.0, min(1.0, float(st[0])))
        lum = float(st[1]) if is_single_r else (0.299 * float(st[1]) + 0.587 * float(st[2]) + 0.114 * float(st[3]))
        lums.append((pos, max(0.0, min(1.0, lum))))

    first_hi = next((p for p, l in lums if l >= 0.90), 0.5)
    shift_steep = first_hi < 0.15

    _set_attr_safe(rmp, "interpolation", 1)
    for idx, (pos, lum) in enumerate(lums):
        pos_eff = min(1.0, pos * 3.5 + 0.25) if (shift_steep and pos > 0.0) else pos
        cr = shadow_rgb[0] + (1.0 - shadow_rgb[0]) * lum
        cg = shadow_rgb[1] + (1.0 - shadow_rgb[1]) * lum
        cb = shadow_rgb[2] + (1.0 - shadow_rgb[2]) * lum
        cmds.setAttr(f"{rmp}.colorEntryList[{idx}].position", pos_eff)
        cmds.setAttr(f"{rmp}.colorEntryList[{idx}].color", cr, cg, cb, type="double3")


def _get_or_create_aitoon(
    shd: str,
    rim_shape: str = "",
    kk_profile: Optional[dict] = None,
    outline_opts: Optional[dict] = None,
) -> Optional[str]:
    toon_name = f"{shd}_aiToon"
    profile_key = _classify_material_profile(shd)
    prof = MATERIAL_PROFILES[profile_key]
    is_skin = profile_key == "skin"

    if cmds.objExists(toon_name) and cmds.nodeType(toon_name) == "aiToon":
        toon = toon_name
    else:
        if "aiToon" not in (cmds.allNodeTypes() or []):
            return None
        toon = cmds.shadingNode("aiToon", asShader=True, name=toon_name)
    _tag_owned(toon, "kk_native" if kk_profile else "mihoyo")

    bc_conns = cmds.listConnections(f"{shd}.baseColor", s=True, d=False, p=True) or []
    if bc_conns:
        if not cmds.isConnected(bc_conns[0], f"{toon}.baseColor"):
            cmds.connectAttr(bc_conns[0], f"{toon}.baseColor", force=True)
    else:
        rgb = cmds.getAttr(f"{shd}.baseColor")[0]
        _set_attr_safe(toon, "baseColor", (rgb[0], rgb[1], rgb[2]))

    _set_attr_safe(toon, "base", 1.0)
    _set_attr_safe(toon, "indirectDiffuse", prof["ind_diff"])
    _set_attr_safe(toon, "indirectSpecular", prof["ind_spec"])

    shadow_rgb = _resolve_shadow_color(shd, prof, is_skin=is_skin)
    base_rmp_name = f"{toon_name}_baseRamp"
    base_rmp = base_rmp_name if cmds.objExists(base_rmp_name) else cmds.shadingNode("ramp", asTexture=True, name=base_rmp_name)
    _tag_owned(base_rmp, "kk_native" if kk_profile else "mihoyo")
    if kk_profile:
        toon_cfg = kk_profile.get("toon") or {}
        amb_shd = toon_cfg.get("ambientShadow") or [0.76, 0.72, 0.80]
        if len(amb_shd) >= 3:
            ar, ag, ab = float(amb_shd[0]), float(amb_shd[1]), float(amb_shd[2])
            shadow_rgb = (
                max(prof["shadow_floor"], min(prof["shadow_ceil"], 0.65 * shadow_rgb[0] + 0.35 * ar)),
                max(prof["shadow_floor"], min(prof["shadow_ceil"], 0.65 * shadow_rgb[1] + 0.35 * ag)),
                max(prof["shadow_floor"], min(prof["shadow_ceil"], 0.65 * shadow_rgb[2] + 0.35 * ab)),
            )
        _configure_kk_native_cel_ramp(base_rmp, shadow_rgb, toon_cfg.get("rampSamples") or [])
    else:
        _configure_cel_ramp(base_rmp, shadow_rgb, prof["ramp_pos"])
    if not cmds.isConnected(f"{base_rmp}.outColor", f"{toon}.baseTonemap"):
        cmds.connectAttr(f"{base_rmp}.outColor", f"{toon}.baseTonemap", force=True)

    _set_attr_safe(toon, "specular", prof["specular"])
    _set_attr_safe(toon, "specularRoughness", prof["roughness"])
    if cmds.attributeQuery("kkSpecColor", node=shd, exists=True) and prof["spec_mode"] != "none":
        try:
            sc = cmds.getAttr(f"{shd}.kkSpecColor")[0]
            _set_attr_safe(toon, "specularColor", (float(sc[0]), float(sc[1]), float(sc[2])))
        except Exception:
            pass
    _configure_spec_ramp(toon, shd, prof)

    _apply_aitoon_outline_settings(toon, shd, prof, is_skin=is_skin, kk_profile=kk_profile, outline_opts=outline_opts)
    _set_attr_safe(toon, "rimLightWidth", prof["rim_width"])
    _set_attr_safe(toon, "rimLightColor", prof["rim_tint"])
    if rim_shape and cmds.objExists(rim_shape):
        _set_attr_safe(toon, "rimLight", rim_shape, attr_type="string")

    if not cmds.attributeQuery("kkToonProfileApplied", node=toon, exists=True):
        cmds.addAttr(toon, longName="kkToonProfileApplied", dataType="string")
    cmds.setAttr(f"{toon}.kkToonProfileApplied", profile_key, type="string")

    # KKUTS MatCap & Dark-MainTex Gemstone Restoration
    mc_enabled = _get_num_attr(shd, "kkMatCapEnabled", 0.0)
    mc_path = _get_str_attr(shd, "kkMatCapMapPath", "")
    dark_main = _get_num_attr(shd, "kkDarkMainTex", 0.0)
    tag = "kk_native" if kk_profile else "mihoyo"
    if mc_enabled > 0.5 and mc_path and os.path.isfile(mc_path):
        mc_si = f"{toon_name}_mcSI"
        mc_sr = f"{toon_name}_mcSR"
        mc_file = f"{toon_name}_mcFile"
        mc_tint = f"{toon_name}_mcTint"
        if not cmds.objExists(mc_si):
            mc_si = cmds.shadingNode("samplerInfo", asUtility=True, name=mc_si)
        if not cmds.objExists(mc_sr):
            mc_sr = cmds.shadingNode("setRange", asUtility=True, name=mc_sr)
        if not cmds.objExists(mc_file):
            mc_file = cmds.shadingNode("file", asTexture=True, isColorManaged=True, name=mc_file)
        if not cmds.objExists(mc_tint):
            mc_tint = cmds.shadingNode("multiplyDivide", asUtility=True, name=mc_tint)
        for nd in (mc_si, mc_sr, mc_file, mc_tint):
            _tag_owned(nd, tag)
        _set_attr_safe(mc_sr, "oldMin", (-1.0, -1.0, 0.0))
        _set_attr_safe(mc_sr, "oldMax", (1.0, 1.0, 0.0))
        _set_attr_safe(mc_sr, "min", (0.0, 0.0, 0.0))
        _set_attr_safe(mc_sr, "max", (1.0, 1.0, 0.0))
        _set_attr_safe(mc_file, "fileTextureName", mc_path.replace("\\", "/"), attr_type="string")
        _set_attr_safe(mc_file, "colorSpace", "sRGB", attr_type="string")
        _set_attr_safe(mc_file, "wrapU", 0)
        _set_attr_safe(mc_file, "wrapV", 0)
        mc_col = (1.0, 1.0, 1.0)
        if cmds.attributeQuery("kkMatCapColor", node=shd, exists=True):
            try:
                mc_col = cmds.getAttr(f"{shd}.kkMatCapColor")[0]
            except Exception:
                pass
        _set_attr_safe(mc_tint, "input2", (float(mc_col[0]), float(mc_col[1]), float(mc_col[2])))
        if not cmds.isConnected(f"{mc_si}.normalCameraX", f"{mc_sr}.valueX"):
            cmds.connectAttr(f"{mc_si}.normalCameraX", f"{mc_sr}.valueX", force=True)
        if not cmds.isConnected(f"{mc_si}.normalCameraY", f"{mc_sr}.valueY"):
            cmds.connectAttr(f"{mc_si}.normalCameraY", f"{mc_sr}.valueY", force=True)
        if not cmds.isConnected(f"{mc_sr}.outValueX", f"{mc_file}.uvCoord.uCoord"):
            cmds.connectAttr(f"{mc_sr}.outValueX", f"{mc_file}.uvCoord.uCoord", force=True)
        if not cmds.isConnected(f"{mc_sr}.outValueY", f"{mc_file}.uvCoord.vCoord"):
            cmds.connectAttr(f"{mc_sr}.outValueY", f"{mc_file}.uvCoord.vCoord", force=True)
        if not cmds.isConnected(f"{mc_file}.outColor", f"{mc_tint}.input1"):
            cmds.connectAttr(f"{mc_file}.outColor", f"{mc_tint}.input1", force=True)
        if not cmds.isConnected(f"{mc_tint}.output", f"{toon}.emissionColor"):
            cmds.connectAttr(f"{mc_tint}.output", f"{toon}.emissionColor", force=True)
        _set_attr_safe(toon, "emission", 0.85 if dark_main > 0.5 else 0.38)
        if dark_main > 0.5:
            if not cmds.isConnected(f"{mc_tint}.output", f"{toon}.baseColor"):
                cmds.connectAttr(f"{mc_tint}.output", f"{toon}.baseColor", force=True)
            _set_attr_safe(toon, "specular", 0.72)
            _set_attr_safe(toon, "specularRoughness", 0.14)
            _set_attr_safe(toon, "rimLightWidth", 0.28)
    elif dark_main > 0.5:
        em_src = cmds.listConnections(f"{shd}.emissionColor", s=True, d=False, p=True) or []
        if em_src:
            if not cmds.isConnected(em_src[0], f"{toon}.emissionColor"):
                cmds.connectAttr(em_src[0], f"{toon}.emissionColor", force=True)
            if not cmds.isConnected(em_src[0], f"{toon}.baseColor"):
                cmds.connectAttr(em_src[0], f"{toon}.baseColor", force=True)
            _set_attr_safe(toon, "emission", 0.72)
            _set_attr_safe(toon, "specular", 0.72)
            _set_attr_safe(toon, "specularRoughness", 0.14)

    return toon


_FACE_RANGE_RE = re.compile(r"\.f\[(\d+)(?::(\d+))?\]$")


def _parse_face_ranges(members: List[str]) -> Dict[str, List[Tuple[int, int]]]:
    """Group polygon face index intervals per mesh shape/transform name."""
    per_mesh: Dict[str, List[Tuple[int, int]]] = {}
    for mem in members:
        m = _FACE_RANGE_RE.search(mem)
        if not m:
            continue
        base = mem[:m.start()]
        lo = int(m.group(1))
        hi = int(m.group(2)) if m.group(2) is not None else lo
        if hi < lo:
            lo, hi = hi, lo
        per_mesh.setdefault(base, []).append((lo, hi))
    return per_mesh


def _ranges_overlap(a_list: List[Tuple[int, int]], b_list: List[Tuple[int, int]]) -> bool:
    for a0, a1 in a_list:
        for b0, b1 in b_list:
            if a0 <= b1 and b0 <= a1:
                return True
    return False


def _node_short_set(node: str) -> set:
    names = {node, node.split("|")[-1]}
    if cmds.objExists(node):
        if cmds.nodeType(node) == "mesh":
            for par in cmds.listRelatives(node, parent=True, fullPath=True) or []:
                names.add(par)
                names.add(par.split("|")[-1])
        elif cmds.nodeType(node) == "transform":
            for shp in cmds.listRelatives(node, shapes=True, fullPath=True) or []:
                names.add(shp)
                names.add(shp.split("|")[-1])
    return names


def _resolve_shader_name(node: str) -> Optional[str]:
    if not cmds.objExists(node):
        return None
    nt = cmds.nodeType(node)
    if nt == "standardSurface":
        return node
    if nt == "shadingEngine":
        for s in cmds.listConnections(f"{node}.surfaceShader", s=True, d=False) or []:
            if cmds.nodeType(s) == "standardSurface":
                return s
    if nt in ("aiToon", "aiStandardSurface"):
        for sfx in ("_aiToonOpacity", "_aiToon"):
            if node.endswith(sfx):
                cand = node[: -len(sfx)]
                if cmds.objExists(cand) and cmds.nodeType(cand) == "standardSurface":
                    return cand
    return None


def _shaders_from_maya_selection() -> List[str]:
    """Resolve current Maya selection (shaders, SGs, transforms, shapes, OR `.f[...]` faces) to exact shaders."""
    sel = cmds.ls(sl=True, long=True) or []
    targets: List[str] = []

    def _add(shd: Optional[str]) -> None:
        if shd and shd not in targets:
            targets.append(shd)

    face_sel = [s for s in sel if ".f[" in s]
    obj_sel = [s for s in sel if ".f[" not in s]

    for node in obj_sel:
        direct = _resolve_shader_name(node)
        if direct:
            _add(direct)
            continue
        base = node.split(".")[0]
        if not cmds.objExists(base):
            continue
        shapes = [base] if cmds.nodeType(base) == "mesh" else (cmds.listRelatives(base, shapes=True, fullPath=True) or [])
        for shp in shapes:
            if cmds.nodeType(shp) != "mesh":
                continue
            for sg in cmds.listConnections(shp, type="shadingEngine") or []:
                _add(_resolve_shader_name(sg))

    if face_sel:
        sel_ranges = _parse_face_ranges(face_sel)
        for base_path, want_ranges in sel_ranges.items():
            if not cmds.objExists(base_path):
                continue
            shapes = [base_path] if cmds.nodeType(base_path) == "mesh" else (cmds.listRelatives(base_path, shapes=True, fullPath=True) or [])
            match_keys = _node_short_set(base_path)
            for shp in shapes:
                if cmds.nodeType(shp) != "mesh":
                    continue
                match_keys.update(_node_short_set(shp))
                for sg in set(cmds.listConnections(shp, type="shadingEngine") or []):
                    shd = _resolve_shader_name(sg)
                    if not shd:
                        continue
                    members = cmds.sets(sg, q=True) or []
                    hit = False
                    sg_face_ranges: List[Tuple[int, int]] = []
                    for mem in members:
                        if ".f[" in mem:
                            m_base = mem.rsplit(".f[", 1)[0]
                            if m_base in match_keys or m_base.split("|")[-1] in match_keys:
                                parsed = _parse_face_ranges([mem]).get(m_base) or []
                                sg_face_ranges.extend(parsed)
                        else:
                            if mem in match_keys or mem.split("|")[-1] in match_keys:
                                hit = True
                                break
                    if hit or (sg_face_ranges and _ranges_overlap(want_ranges, sg_face_ranges)):
                        _add(shd)
    return targets


def list_character_materials(prefix: Optional[str] = None) -> List[dict]:
    """Return UI-friendly shader entries (no viewport unlock or Outliner hunting needed)."""
    clean_pref = _clean_prefix(prefix)
    items: List[dict] = []
    for shd in sorted(_find_character_shaders(clean_pref)):
        short_name = shd[len(clean_pref) + 1:] if (clean_pref and shd.startswith(f"{clean_pref}_")) else shd
        prof_key = _classify_material_profile(shd)
        override = _get_str_attr(shd, "kkToonProfileOverride", "")
        all_shps, _ = _collect_shader_shapes(shd)
        mesh_names = sorted({
            (cmds.listRelatives(s, parent=True, fullPath=False) or [s.split("|")[-1]])[0]
            for s in all_shps
        })
        mesh_hint = ", ".join(mesh_names[:2]) + (f" +{len(mesh_names) - 2}" if len(mesh_names) > 2 else "")
        tag = f"{prof_key}*" if override else prof_key
        items.append({
            "shader": shd,
            "short_name": short_name,
            "profile": prof_key,
            "override": override,
            "meshes": mesh_names,
            "transparent": _get_opacity_source_plug(shd) is not None,
            "skipped": _should_skip_aitoon(shd),
            "label": f"{short_name} [{tag}]" + (f" ({mesh_hint})" if mesh_hint else ""),
        })
    return items


def select_material_faces(shader: str) -> int:
    """Select exact mesh faces (or meshes) bound to `shader` for visual confirmation."""
    resolved = _resolve_shader_name(shader)
    if not resolved:
        return 0
    sgs = cmds.listConnections(f"{resolved}.outColor", s=False, d=True, type="shadingEngine") or []
    members: List[str] = []
    for sg in sgs:
        for m in cmds.sets(sg, q=True) or []:
            base = m.split(".f[")[0]
            if cmds.objExists(base):
                members.append(m)
    if not members:
        return 0
    cmds.select(members, replace=True)
    return len(members)


def set_material_toon_profile(shaders: Optional[List[str]] = None, profile: str = "auto") -> int:
    """Override the auto-classified toon profile on given shaders (or current Maya selection).

    Supports direct shaders, SGs, meshes, AND polygon face components (`.f[...]`) without
    affecting other materials on the same multi-material mesh. Preserves active `kk_native`
    render profile settings when updating existing `aiToon` shaders.
    """
    prof_l = (profile or "auto").strip().lower()
    if prof_l != "auto" and prof_l not in MATERIAL_PROFILES:
        raise ValueError(f"Unknown toon profile '{profile}'. Expected one of {list_toon_profiles()}.")

    if shaders is not None:
        targets = []
        for s in shaders:
            rs = _resolve_shader_name(s)
            if rs and rs not in targets:
                targets.append(rs)
    else:
        targets = _shaders_from_maya_selection()

    rim_cands = cmds.ls("*_RimLightShape", type="directionalLight") or []
    rim_shape = rim_cands[0] if rim_cands else ""
    kk_prof_cache: Dict[str, Optional[dict]] = {}
    updated = 0
    for shd in targets:
        if not cmds.attributeQuery("kkToonProfileOverride", node=shd, exists=True):
            cmds.addAttr(shd, longName="kkToonProfileOverride", dataType="string")
        cmds.setAttr(f"{shd}.kkToonProfileOverride", "" if prof_l == "auto" else prof_l, type="string")
        toon_node = f"{shd}_aiToon"
        if cmds.objExists(toon_node) and cmds.nodeType(toon_node) == "aiToon":
            kk_prof = None
            if _get_str_attr(toon_node, _OWNED_TAG_ATTR, "") == "kk_native":
                pref_hint = shd.split("_", 1)[0] if "_" in shd else ""
                if pref_hint not in kk_prof_cache:
                    loaded, _ = resolve_render_profile(prefix=pref_hint)
                    kk_prof_cache[pref_hint] = loaded or None
                kk_prof = kk_prof_cache[pref_hint]
            _get_or_create_aitoon(shd, rim_shape=rim_shape, kk_profile=kk_prof)
        updated += 1
    return updated


def _wrap_aitoon_with_opacity(shd: str, toon: str, opacity_plug: str, prefix: Optional[str]) -> Optional[str]:
    """Wrap RGB `aiToon` in a pure-emission `aiStandardSurface` closure so Arnold respects opacity.

    In Arnold 7.5.4, `aiToon` outputs RGB (type 5) while `standard_surface`/`mix_shader` output
    CLOSURE (type 16). Feeding `aiToon` into `aiMixShader` forces MtoA to downgrade it to
    `mix_rgba` and drop the transparent shader, turning alpha-masked regions opaque black.
    """
    if "aiStandardSurface" not in (cmds.allNodeTypes() or []):
        return None
    wrap_name = f"{shd}_aiToonOpacity"
    if cmds.objExists(wrap_name) and cmds.nodeType(wrap_name) == "aiStandardSurface":
        wrap = wrap_name
    else:
        wrap = cmds.shadingNode("aiStandardSurface", asShader=True, name=wrap_name)
    _tag_owned(wrap, "toon_wrap")
    for attr, val in (
        ("base", 0.0),
        ("specular", 0.0),
        ("coat", 0.0),
        ("subsurface", 0.0),
        ("transmission", 0.0),
        ("sheen", 0.0),
        ("emission", 1.0),
    ):
        _set_attr_safe(wrap, attr, val)
    if not cmds.isConnected(f"{toon}.outColor", f"{wrap}.emissionColor"):
        cmds.connectAttr(f"{toon}.outColor", f"{wrap}.emissionColor", force=True)
    # Disconnect stale compound/child opacity links before wiring the current plug.
    for op_dst in ("opacity", "opacityR", "opacityG", "opacityB"):
        for old_src in cmds.listConnections(f"{wrap}.{op_dst}", s=True, d=False, p=True) or []:
            if old_src != opacity_plug:
                try:
                    cmds.disconnectAttr(old_src, f"{wrap}.{op_dst}")
                except Exception:
                    pass
    for ch in ("opacityR", "opacityG", "opacityB"):
        if not cmds.isConnected(opacity_plug, f"{wrap}.{ch}"):
            cmds.connectAttr(opacity_plug, f"{wrap}.{ch}", force=True)
    return wrap


def _vp2_default_emission(shd: str) -> float:
    low = shd.lower()
    if "hitomi" in low:
        return 0.58
    if any(k in low for k in ("eyeline", "mayuge", "sirome")):
        return 0.42
    if _is_skin_shader(shd):
        return 0.40
    if any(k in low for k in ("hair", "toufa", "kami")):
        return 0.30
    return 0.28


def _apply_face_self_shadow(prefix: Optional[str], face_shadow: bool) -> None:
    if face_shadow:
        return
    clean_pref = _clean_prefix(prefix)
    root_tag = f"|{clean_pref}_ROOT|" if clean_pref else ""
    for shp in cmds.ls(type="mesh", long=True) or []:
        if root_tag and not shp.startswith(root_tag):
            continue
        if "o_face" not in shp.lower():
            continue
        _set_attr_safe(shp, "aiSelfShadows", 0)
        try:
            if not cmds.attributeQuery(_FACE_SHADOW_ATTR, node=shp, exists=True):
                cmds.addAttr(shp, longName=_FACE_SHADOW_ATTR, attributeType="bool", defaultValue=True, keyable=False)
            cmds.setAttr(f"{shp}.{_FACE_SHADOW_ATTR}", 1)
        except Exception:
            pass


def _sync_bloom_imager(post_cfg: dict, enable: bool = True) -> None:
    if not enable or not bool(post_cfg.get("enableBloom", False)):
        return
    b_int = float(post_cfg.get("bloomIntensity", 0.0))
    if b_int <= 0.05 or "aiImagerLensEffects" not in (cmds.allNodeTypes() or []):
        return
    opts = "defaultArnoldRenderOptions"
    if not cmds.objExists(opts) or not cmds.attributeQuery("imagers", node=opts, exists=True):
        return
    img = _BLOOM_IMAGER_NAME if cmds.objExists(_BLOOM_IMAGER_NAME) else cmds.createNode("aiImagerLensEffects", name=_BLOOM_IMAGER_NAME, skipSelect=True)
    _tag_owned(img, "kk_native")
    _set_attr_safe(img, "bloomStrength", min(0.35, b_int * 0.22))
    _set_attr_safe(img, "bloomThreshold", max(0.75, float(post_cfg.get("bloomThreshold", 0.85))))
    _set_attr_safe(img, "bloomRadius", 0.25)
    # Compact slot allocation: avoid leaving a sparse gap at imagers[0] when denoiser is off.
    slot_idx = 0
    for mi in sorted(cmds.getAttr(f"{opts}.imagers", multiIndices=True) or []):
        plug = f"{opts}.imagers[{mi}]"
        conns = cmds.listConnections(plug, s=True, d=False, p=True) or []
        for src in conns:
            if src.split(".")[0] == img:
                try:
                    cmds.disconnectAttr(src, plug)
                except Exception:
                    pass
    while cmds.listConnections(f"{opts}.imagers[{slot_idx}]", s=True, d=False):
        slot_idx += 1
    try:
        cmds.connectAttr(f"{img}.message", f"{opts}.imagers[{slot_idx}]", force=True)
    except Exception:
        pass


def switch_character_render_style(
    style: str = "mihoyo",
    prefix: Optional[str] = None,
    kk_profile: Optional[dict] = None,
    rim_shape: str = "",
    outline_opts: Optional[dict] = None,
) -> int:
    """Switch character materials between 'vp2', 'mihoyo' (SG.aiSurfaceShader + opacity closure), and 'sss'."""
    ensure_arnold_loaded()
    clean_pref = _clean_prefix(prefix)
    style_l = (style or "vp2").strip().lower()
    shaders = _find_character_shaders(clean_pref)

    if not rim_shape:
        if clean_pref and cmds.objExists(f"{clean_pref}_RimLightShape"):
            rim_shape = f"{clean_pref}_RimLightShape"
        else:
            rim_cands = cmds.ls("*_RimLightShape", type="directionalLight") or []
            if rim_cands:
                rim_shape = rim_cands[0]

    updated = 0
    for shd in shaders:
        is_skin = _is_skin_shader(shd)
        sgs = cmds.listConnections(f"{shd}.outColor", s=False, d=True, type="shadingEngine") or []

        if style_l in ("mihoyo", "kk_native"):
            if _should_skip_aitoon(shd):
                continue
            toon = _get_or_create_aitoon(shd, rim_shape=rim_shape, kk_profile=kk_profile, outline_opts=outline_opts)
            if not toon:
                continue
            opacity_plug = _get_opacity_source_plug(shd)
            out_shd = _wrap_aitoon_with_opacity(shd, toon, opacity_plug, clean_pref) if opacity_plug else toon
            if not out_shd:
                continue
            for sg in sgs:
                if cmds.attributeQuery("aiSurfaceShader", node=sg, exists=True):
                    cmds.connectAttr(f"{out_shd}.outColor", f"{sg}.aiSurfaceShader", force=True)
            updated += 1
        else:
            for sg in sgs:
                if cmds.attributeQuery("aiSurfaceShader", node=sg, exists=True):
                    for c in cmds.listConnections(f"{sg}.aiSurfaceShader", s=True, d=False, p=True) or []:
                        try:
                            cmds.disconnectAttr(c, f"{sg}.aiSurfaceShader")
                        except Exception:
                            pass
            if cmds.attributeQuery("emission", node=shd, exists=True) and not cmds.listConnections(f"{shd}.emission", s=True, d=False):
                _set_attr_safe(shd, "emission", (0.05 if is_skin else 0.0) if style_l == "sss" else _vp2_default_emission(shd))
            if is_skin and cmds.attributeQuery("subsurface", node=shd, exists=True):
                if style_l == "sss":
                    _set_attr_safe(shd, "subsurface", 0.35)
                    _set_attr_safe(shd, "subsurfaceColor", (1.0, 0.58, 0.48))
                    _set_attr_safe(shd, "subsurfaceRadius", (1.0, 0.35, 0.20))
                    _set_attr_safe(shd, "subsurfaceScale", 0.6)
                else:
                    _set_attr_safe(shd, "subsurface", 0.0)
                    if not cmds.listConnections(f"{shd}.specularRoughness", s=True, d=False):
                        _set_attr_safe(shd, "specularRoughness", 0.45)
            updated += 1

    if style_l in ("mihoyo", "kk_native", "sss"):
        sync_arnold_opacity_flags(prefix=clean_pref)

    return updated


def set_render_outline_options(
    enabled: bool = True,
    prefix: Optional[str] = None,
    color: Tuple[float, float, float] = (0.02, 0.02, 0.03),
    width: float = 1.6,
    width_scale: float = 1.0,
    silhouette_only: bool = True,
) -> dict:
    """Toggle render-settings-only black body/edge outline via Arnold `contour` filter & `aiToon`.

    Never creates geometry shells, never modifies skinned meshes, and never touches VP2 `standardSurface`.
    """
    if not ensure_arnold_loaded():
        raise RuntimeError("Arnold (mtoa) plugin is not available in this Maya session.")

    if not cmds.objExists("defaultArnoldRenderOptions"):
        cmds.createNode("aiOptions", name="defaultArnoldRenderOptions", skipSelect=True)
    if not cmds.objExists("defaultArnoldFilter"):
        cmds.createNode("aiAOVFilter", name="defaultArnoldFilter", skipSelect=True)

    eff_enabled = bool(enabled)
    eff_width = max(0.1, min(8.0, float(width)))
    eff_wscale = max(0.05, min(5.0, float(width_scale)))
    eff_color = (float(color[0]), float(color[1]), float(color[2]))
    eff_sil_only = bool(silhouette_only)
    eff_filter = "contour" if eff_enabled else "gaussian"
    eff_flt_width = eff_width if eff_enabled else 1.8

    _set_attr_safe("defaultArnoldFilter", "aiTranslator", eff_filter, attr_type="string")
    _set_attr_safe("defaultArnoldFilter", "width", eff_flt_width)
    if eff_enabled:
        _sync_optix_imager(False)
        _set_attr_safe("defaultArnoldRenderOptions", "outputVarianceAOVs", 0)

    _save_render_outline_state(
        enabled=eff_enabled,
        width=eff_width,
        width_scale=eff_wscale,
        color=eff_color,
        silhouette_only=eff_sil_only,
    )

    outline_opts = {
        "enabled": eff_enabled,
        "width": eff_width,
        "width_scale": eff_wscale,
        "color": eff_color,
        "silhouette_only": eff_sil_only,
    }
    clean_pref = _clean_prefix(prefix)
    updated = 0
    seen_toons: set = set()
    for shd in _find_character_shaders(clean_pref):
        toon = f"{shd}_aiToon"
        if cmds.objExists(toon) and cmds.nodeType(toon) == "aiToon" and toon not in seen_toons:
            seen_toons.add(toon)
            prof_key = _classify_material_profile(shd)
            prof = MATERIAL_PROFILES[prof_key]
            _apply_aitoon_outline_settings(toon, shd, prof, is_skin=(prof_key == "skin"), kk_profile=None, outline_opts=outline_opts)
            updated += 1
    if clean_pref is None:
        for nd in _collect_owned_nodes():
            if cmds.objExists(nd) and cmds.nodeType(nd) == "aiToon" and nd not in seen_toons:
                seen_toons.add(nd)
                base_shd = nd[:-7] if nd.endswith("_aiToon") and cmds.objExists(nd[:-7]) else nd
                prof_key = _classify_material_profile(base_shd)
                prof = MATERIAL_PROFILES[prof_key]
                _apply_aitoon_outline_settings(nd, base_shd, prof, is_skin=(prof_key == "skin"), kk_profile=None, outline_opts=outline_opts)
                updated += 1

    return {
        "enabled": eff_enabled,
        "filter": eff_filter,
        "filter_width": eff_flt_width,
        "width": eff_width,
        "width_scale": eff_wscale,
        "color": eff_color,
        "silhouette_only": eff_sil_only,
        "shaders_updated": updated,
    }


def apply_render_style_preset(
    style_key: str,
    prefix: Optional[str] = None,
    arnold_preset: Optional[str] = None,
    render_profile_path: Optional[str] = None,
    enable_outline: Optional[bool] = None,
    outline_color: Tuple[float, float, float] = (0.02, 0.02, 0.03),
    outline_width: Optional[float] = None,
    outline_width_scale: float = 1.0,
    outline_silhouette_only: bool = True,
) -> dict:
    """Unified zero-residue render preset switcher ('kk_native' / 'mihoyo' / 'sss' / 'vp2')."""
    clean_pref = _clean_prefix(prefix)
    sk = (style_key or "kk_native").strip().lower()
    if sk not in RENDER_STYLE_PRESETS:
        sk = "kk_native"

    outline_opts = None
    if enable_outline is not None:
        outline_opts = {
            "enabled": bool(enable_outline),
            "color": (float(outline_color[0]), float(outline_color[1]), float(outline_color[2])),
            "width": float(outline_width) if outline_width is not None else 1.6,
            "width_scale": max(0.05, float(outline_width_scale)),
            "silhouette_only": bool(outline_silhouette_only),
        }

    cleaned = cleanup_render_preset_nodes(prefix=clean_pref)

    if sk == "vp2":
        cnt = switch_character_render_style("vp2", prefix=clean_pref)
        try:
            from .materials import setup_anime_viewport
            setup_anime_viewport()
        except Exception:
            pass
        return {"style": "vp2", "rig": "", "shaders_updated": cnt, "cleaned": cleaned, "profile_source": ""}

    if sk == "kk_native":
        profile, src_path = resolve_render_profile(clean_pref, render_profile_path)
        cfg = apply_rtx4060_arnold_settings(
            use_toon_contour=True,
            preset=arnold_preset or "toon_final",
            enable_outline=enable_outline,
            outline_width=outline_width,
        )
        if outline_opts is not None:
            _save_render_outline_state(
                enabled=outline_opts["enabled"],
                width=cfg.get("filter_width"),
                width_scale=outline_opts["width_scale"],
                color=outline_opts["color"],
                silhouette_only=outline_opts["silhouette_only"],
            )
        rig_grp, rim_shp = create_kk_native_light_rig(profile, prefix=clean_pref or "KK_Native")
        cnt = switch_character_render_style("kk_native", prefix=clean_pref, kk_profile=profile, rim_shape=rim_shp, outline_opts=outline_opts)
        _apply_face_self_shadow(clean_pref, bool((profile.get("toon") or {}).get("faceShadow", False)))
        _sync_bloom_imager(profile.get("post") or {}, enable=(cfg.get("preset") != "toon_draft"))
        return {"style": "kk_native", "rig": rig_grp, "shaders_updated": cnt, "cleaned": cleaned, "profile_source": src_path, "arnold": cfg}

    if sk == "mihoyo":
        cfg = apply_rtx4060_arnold_settings(
            use_toon_contour=True,
            preset=arnold_preset or "toon_final",
            enable_outline=enable_outline,
            outline_width=outline_width,
        )
        if outline_opts is not None:
            _save_render_outline_state(
                enabled=outline_opts["enabled"],
                width=cfg.get("filter_width"),
                width_scale=outline_opts["width_scale"],
                color=outline_opts["color"],
                silhouette_only=outline_opts["silhouette_only"],
            )
        rig_grp = create_mihoyo_anime_light_rig(prefix=clean_pref or "KK_Mihoyo")
        cnt = switch_character_render_style("mihoyo", prefix=clean_pref, outline_opts=outline_opts)
        return {"style": "mihoyo", "rig": rig_grp, "shaders_updated": cnt, "cleaned": cleaned, "profile_source": "", "arnold": cfg}

    cfg = apply_rtx4060_arnold_settings(
        use_toon_contour=False,
        preset=arnold_preset or "sss_gpu",
        enable_outline=enable_outline,
        outline_width=outline_width,
    )
    if outline_opts is not None:
        _save_render_outline_state(
            enabled=outline_opts["enabled"],
            width=cfg.get("filter_width"),
            width_scale=outline_opts["width_scale"],
            color=outline_opts["color"],
            silhouette_only=outline_opts["silhouette_only"],
        )
    rig_grp = create_sss_studio_light_rig(prefix=clean_pref or "KK_SSS")
    cnt = switch_character_render_style("sss", prefix=clean_pref)
    res_dict = {"style": "sss", "rig": rig_grp, "shaders_updated": cnt, "cleaned": cleaned, "profile_source": "", "arnold": cfg}
    if enable_outline is True:
        res_dict["outline_note"] = "SSS 模式使用 standardSurface/aiStandardSurface，Arnold contour 滤镜不会为其原生绘制黑描边；如需渲染期黑描边请切换至 kk_native 或 mihoyo（不改蒙皮与 VP2 材质）。"
    return res_dict


_VP2_SNAPSHOT_ATTRS = (
    "transparencyAlgorithm",
    "transparencyQuality",
    "floatingPointRTEnable",
    "ssaoEnable",
    "ssaoAmount",
    "ssaoRadius",
    "ssaoFilterRadius",
    "ssaoSamples",
    "multiSampleEnable",
    "multiSampleCount",
    "lineAAEnable",
    "transparentShadow",
)


def _snapshot_vp2_state() -> dict:
    """Capture current `hardwareRenderingGlobals` and `modelPanel` display settings."""
    hw = "hardwareRenderingGlobals"
    hw_state: Dict[str, object] = {}
    if cmds.objExists(hw):
        for attr in _VP2_SNAPSHOT_ATTRS:
            if cmds.attributeQuery(attr, node=hw, exists=True):
                try:
                    hw_state[attr] = cmds.getAttr(f"{hw}.{attr}")
                except Exception:
                    pass
    panel_state: Dict[str, dict] = {}
    for panel in cmds.getPanel(type="modelPanel") or []:
        try:
            panel_state[panel] = {
                "displayAppearance": cmds.modelEditor(panel, query=True, displayAppearance=True),
                "displayTextures": bool(cmds.modelEditor(panel, query=True, displayTextures=True)),
                "displayLights": cmds.modelEditor(panel, query=True, displayLights=True),
                "shadows": bool(cmds.modelEditor(panel, query=True, shadows=True)),
            }
        except Exception:
            pass
    return {"hw": hw_state, "panels": panel_state}


def restore_vp2_state(prev_state: dict) -> bool:
    """Restore Viewport 2.0 globals and `modelPanel` settings from `configure_vp2_hq_playblast()['prev_state']`."""
    if not isinstance(prev_state, dict) or not prev_state:
        return False
    hw = "hardwareRenderingGlobals"
    hw_state = prev_state.get("hw") or {}
    panel_state = prev_state.get("panels") or {}
    restored = 0
    failed = 0

    if cmds.objExists(hw) and isinstance(hw_state, dict):
        for attr, val in hw_state.items():
            if _set_attr_safe(hw, attr, val):
                restored += 1
            else:
                failed += 1

    active_panels = set(cmds.getPanel(type="modelPanel") or [])
    if isinstance(panel_state, dict):
        for panel, pcfg in panel_state.items():
            if panel not in active_panels or not isinstance(pcfg, dict):
                continue
            try:
                kwargs = {k: pcfg[k] for k in ("displayAppearance", "displayTextures", "displayLights", "shadows") if k in pcfg}
                if kwargs:
                    cmds.modelEditor(panel, edit=True, **kwargs)
                    restored += 1
            except Exception:
                failed += 1

    return restored > 0 and failed == 0


def configure_vp2_hq_playblast(
    enable_ao: bool = True,
    enable_aa: bool = True,
    enable_shadows: bool = True,
    aa_samples: int = 8,
    transparency_quality: float = 1.0,
) -> dict:
    """Switch Maya Viewport 2.0 into crisp HD hardware playblast state.

    Captures pre-change globals and `modelPanel` settings in `"prev_state"` so callers
    can pass it straight back to `restore_vp2_state(prev_state)` after playblasting.
    """
    prev_state = _snapshot_vp2_state()
    applied_attrs: Dict[str, object] = {}
    hw = "hardwareRenderingGlobals"
    valid_aa = (1, 2, 4, 8, 16)
    clamped_aa = min(valid_aa, key=lambda s: abs(s - int(aa_samples))) if enable_aa else 1
    clamped_tq = max(0.0, min(1.0, float(transparency_quality)))
    if cmds.objExists(hw):
        settings = [
            ("transparencyAlgorithm", 3),  # Depth Peeling
            ("transparencyQuality", clamped_tq),
            ("floatingPointRTEnable", True),
            ("ssaoEnable", bool(enable_ao)),
            ("multiSampleEnable", bool(enable_aa)),
            ("lineAAEnable", bool(enable_aa)),
            ("transparentShadow", bool(enable_shadows)),
        ]
        if enable_ao:
            settings.extend([
                ("ssaoAmount", 0.65),
                ("ssaoRadius", 16),
                ("ssaoFilterRadius", 16),
                ("ssaoSamples", 16),
            ])
        if enable_aa:
            settings.append(("multiSampleCount", clamped_aa))
        for attr, val in settings:
            if _set_attr_safe(hw, attr, val):
                applied_attrs[attr] = val

    panels_updated = 0
    for panel in cmds.getPanel(type="modelPanel") or []:
        try:
            cmds.modelEditor(
                panel,
                edit=True,
                displayAppearance="smoothShaded",
                displayTextures=True,
                displayLights="all",
                shadows=bool(enable_shadows),
            )
            panels_updated += 1
        except Exception:
            pass

    return {
        "ao": bool(enable_ao),
        "aa": bool(enable_aa),
        "aa_samples": clamped_aa,
        "transparency_quality": clamped_tq,
        "shadows": bool(enable_shadows),
        "transparency": "depth_peeling",
        "panels_updated": panels_updated,
        "applied_attrs": applied_attrs,
        "prev_state": prev_state,
    }
