"""Direct launcher script for Maya Script Editor (v5.2.1).

Run in Maya Script Editor (Python tab):
    exec(open(r"E:/work/工程/KK_Maya_Pipeline/maya/launch_kk_maya.py", encoding="utf-8").read())
"""

import importlib
import os
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else r"E:\work\工程\KK_Maya_Pipeline\maya"
sys.path = [p for p in sys.path if os.path.normcase(p) != os.path.normcase(SCRIPT_DIR)]
sys.path.insert(0, SCRIPT_DIR)

import kk_maya_pipeline
import kk_maya_pipeline.kmesh_io
import kk_maya_pipeline.materials
import kk_maya_pipeline.render_arnold
import kk_maya_pipeline.cam_playblast
import kk_maya_pipeline.rig_sizing
import kk_maya_pipeline.heel_fix
import kk_maya_pipeline.rig_adv_style
import kk_maya_pipeline.rig_prop
import kk_maya_pipeline.live_bridge
import kk_maya_pipeline.pose_library
import kk_maya_pipeline.auto_skin
import kk_maya_pipeline.canal_builder
import kk_maya_pipeline.anus_canal_geom
import kk_maya_pipeline.anus_canal_builder
import kk_maya_pipeline.ctrl_outfit
import kk_maya_pipeline.ctrl_intimate
import kk_maya_pipeline.face_contract_v5
import kk_maya_pipeline.face_adv_panel
import kk_maya_pipeline.ctrl_face
import kk_maya_pipeline.ctrl_facial_panel
import kk_maya_pipeline.ctrl_master
import kk_maya_pipeline.controllers
import kk_maya_pipeline.physics
import kk_maya_pipeline.ctrl_skirt_lift
import kk_maya_pipeline.shot_sculpt
import kk_maya_pipeline.contact_squish
import kk_maya_pipeline.cloth_undress
import kk_maya_pipeline.overlap_baker
import kk_maya_pipeline.anim_snap
import kk_maya_pipeline.importer
import kk_maya_pipeline.ui_animator_tools
import kk_maya_pipeline.ui

for _mod in (
    kk_maya_pipeline.kmesh_io,
    kk_maya_pipeline.materials,
    kk_maya_pipeline.render_arnold,
    kk_maya_pipeline.cam_playblast,
    kk_maya_pipeline.rig_sizing,
    kk_maya_pipeline.heel_fix,
    kk_maya_pipeline.rig_adv_style,
    kk_maya_pipeline.rig_prop,
    kk_maya_pipeline.live_bridge,
    kk_maya_pipeline.pose_library,
    kk_maya_pipeline.auto_skin,
    kk_maya_pipeline.canal_builder,
    kk_maya_pipeline.anus_canal_geom,
    kk_maya_pipeline.anus_canal_builder,
    kk_maya_pipeline.ctrl_outfit,
    kk_maya_pipeline.ctrl_intimate,
    kk_maya_pipeline.face_contract_v5,
    kk_maya_pipeline.face_adv_panel,
    kk_maya_pipeline.ctrl_face,
    kk_maya_pipeline.ctrl_facial_panel,
    kk_maya_pipeline.ctrl_master,
    kk_maya_pipeline.controllers,
    kk_maya_pipeline.physics,
    kk_maya_pipeline.ctrl_skirt_lift,
    kk_maya_pipeline.shot_sculpt,
    kk_maya_pipeline.contact_squish,
    kk_maya_pipeline.cloth_undress,
    kk_maya_pipeline.overlap_baker,
    kk_maya_pipeline.anim_snap,
    kk_maya_pipeline.importer,
    kk_maya_pipeline.ui_animator_tools,
    kk_maya_pipeline.ui,
    kk_maya_pipeline,
):
    importlib.reload(_mod)

try:
    kk_maya_pipeline.importer.disable_unsafe_deformer_evaluator()
except Exception:
    pass
kk_maya_pipeline.show_ui()
