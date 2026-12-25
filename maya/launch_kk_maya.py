"""Direct launcher script for Maya 2025 Script Editor.

Run in Maya Script Editor (Python tab):
    exec(open(r"E:/work/工程/KK_Maya_Pipeline/maya/launch_kk_maya.py", encoding="utf-8").read())
"""

import importlib
import os
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else r"E:\work\工程\KK_Maya_Pipeline\maya"
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import kk_maya_pipeline
import kk_maya_pipeline.kmesh_io
import kk_maya_pipeline.materials
import kk_maya_pipeline.rig_hik
import kk_maya_pipeline.rig_adv
import kk_maya_pipeline.rig_adv_style
import kk_maya_pipeline.rig_prop
import kk_maya_pipeline.live_bridge
import kk_maya_pipeline.auto_skin
import kk_maya_pipeline.physics
import kk_maya_pipeline.controllers
import kk_maya_pipeline.importer
import kk_maya_pipeline.ui

for _mod in (
    kk_maya_pipeline.kmesh_io,
    kk_maya_pipeline.materials,
    kk_maya_pipeline.rig_hik,
    kk_maya_pipeline.rig_adv,
    kk_maya_pipeline.rig_adv_style,
    kk_maya_pipeline.rig_prop,
    kk_maya_pipeline.live_bridge,
    kk_maya_pipeline.auto_skin,
    kk_maya_pipeline.physics,
    kk_maya_pipeline.controllers,
    kk_maya_pipeline.importer,
    kk_maya_pipeline.ui,
    kk_maya_pipeline,
):
    importlib.reload(_mod)

kk_maya_pipeline.show_ui()
