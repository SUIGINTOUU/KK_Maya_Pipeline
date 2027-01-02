"""KK -> Maya 2025/2027 Pipeline Package (v5.2.1).

Provides:
- Binary .kmesh reader & Unity->Maya coordinate conversion
- Fast OpenMaya v2 skeleton, mesh, skinCluster, and sparse BlendShape import
- Maya HumanIK (HIK) auto-characterization & Control Rig
- DynamicBone -> Maya nHair dynamic IK spline / FK ribbon rig
- DG-driven Outfit Slot & Clothes State (Off/Half/On) controller
- DG-driven Facial Expression (Eyebrow/Eyes/Mouth patterns + Openness) controller
- PySide6 / PySide2 GUI window with live Outfit & Expression picker
"""

def show_ui():
    try:
        from .importer import disable_unsafe_deformer_evaluator
        disable_unsafe_deformer_evaluator()
    except Exception:
        pass
    from .ui import show_ui as _show_ui
    return _show_ui()


def import_character(*args, **kwargs):
    from .importer import import_character as _import_character
    return _import_character(*args, **kwargs)


def import_prop(*args, **kwargs):
    from .importer import import_prop as _import_prop
    return _import_prop(*args, **kwargs)


__all__ = ["show_ui", "import_character", "import_prop"]
__version__ = "5.2.1"
