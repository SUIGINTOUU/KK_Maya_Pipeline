"""Backward-compatible facade re-exporting modular controller builders."""
from __future__ import annotations

from .ctrl_face import (
    FACE_SLIDER_SPECS,
    build_facial_controller,
    proxy_material_expr_attrs,
    wire_fleshy_eyes,
)
from .ctrl_intimate import (
    build_intimate_and_nipple_driver,
    snap_intimate_trigger_to_target,
)
from .ctrl_master import (
    build_overhead_master_controller,
    build_proxy_cage_rig,
    publish_character_asset,
    wire_breathing_rig,
)
from .ctrl_outfit import (
    CLOTHES_ATTR_INFO,
    build_accessory_grabbable_controllers,
    build_outfit_controller,
    build_tiered_prop_rig,
)
from .rig_sizing import (
    get_char_display_name,
    measure_character_metrics,
    tag_char_display_name,
)

__all__ = [
    "CLOTHES_ATTR_INFO",
    "FACE_SLIDER_SPECS",
    "build_accessory_grabbable_controllers",
    "build_facial_controller",
    "build_intimate_and_nipple_driver",
    "build_overhead_master_controller",
    "build_outfit_controller",
    "build_proxy_cage_rig",
    "build_tiered_prop_rig",
    "get_char_display_name",
    "measure_character_metrics",
    "proxy_material_expr_attrs",
    "publish_character_asset",
    "snap_intimate_trigger_to_target",
    "tag_char_display_name",
    "wire_breathing_rig",
    "wire_fleshy_eyes",
]
