# KK_Maya_Pipeline 开发固化规则

1. **C# 插件编译红线**：`exporter/KK_MayaExporterPlugin.cs` 使用 .NET 3.5 / C# 5 (`csc.exe`) 编译，严禁使用 `$""` 字符串插值、`?.`、`nameof`、`out var` 或 `Task`。
2. **Maya VP2 肤色与眼部防发黑/防穿模**：
   - 身体材质 `NippleOpacity`/`PubicHairOpacity`/`SkinLineOpacity` 必须挂在上游 `*_skinParams` `network` 节点，严禁自环；身体叠层使用 `blendColors` 级联与 `Alpha Blending`。
   - 虹膜外推由 `ImportOptions.iris_forward_push_cm` 控制（默认 `0.03 cm`，消除低眉角色眼球压眉毛）；仅在 `eyeline`/`mayuge` 贴图含透明通道时开启透明。
3. **零虚空裙摆与头发对齐**：`physics.py` 必须通过 `MFnSkinCluster.getWeights` 统计有效蒙皮顶点（`>= 3` 顶点且权重 `> 0.04`）修剪虚空骨骼，头发环使用正交 Aim 标架对齐。
4. **Live Bridge 与自动蒙皮**：`live_bridge.py` 显式绕过系统代理直连 `127.0.0.1:17890`；`auto_skin.py` 保持纯 NumPy + OpenMaya v2（无 PyTorch/SciPy 运行时依赖）；`importer.py` 初始 DQ 混合权重必须排除 `cf_s_`/`cm_s_` 非均匀缩放体型骨，仅允许 `cf_j_`/`cm_j_`/`cf_d_`/`cm_d_`。
5. **纯 DG 实时性与高清拍屏**：呼吸蠕动（`BreathPulse`）、电影相机呼吸微晃（`cam_playblast.py`）均采用纯 DG 节点并按建图时场景 FPS 换算真实时间（严禁表达式/`scriptJob`）；高清拍屏必须通过 `restore_vp2_state(prev_state)` 自动还原轻量视口；`ui.py`/`ui_animator_tools.py` 严禁 `.style()`/`.unpolish()`/`.polish()` 且维持 100% ToolTip 覆盖。
6. **纯净打包与 GitHub**：发布 ZIP 必须剔除 `__pycache__`/`*.pyc`/`*.pyo`/`*.lnk`/临时截图日志，强制开启 UTF-8 标记（Local & Central 头均 `flag_bits |= 0x800`）并通过 `zipfile.testzip() is None` 校验；默认不自动发布 GitHub Release。
7. **四窗口专职分工与文件所有权**：严禁越界修改其他窗口独占文件（若需跨文件联调，仅输出接口需求并提示用户切到对应窗口处理）：
   - **绑定蒙皮专窗**：`rig_adv.py`, `rig_adv_style.py`, `rig_hik.py`, `rig_sizing.py`, `auto_skin.py`, `physics.py`, `ctrl_outfit.py`, `ctrl_master.py`, `skin_priors.json`, `cloth_undress.py`, `overlap_baker.py`, `anim_snap.py`, `shot_sculpt.py`, `contact_squish.py`（以及 Maya 版 `character-rig-craft` 质检脚本）
   - **材质渲染专窗**：`materials.py`, `render_arnold.py`
   - **表情通道专窗**：`ctrl_face.py`, `face_adv_panel.py`, `face_contract_v5.py`（v5.0.1 新增独立叶子模块，224 行）, `ctrl_intimate.py`, `canal_builder.py`, `rig_prop.py`
   - **游戏发版专窗**：`exporter/KK_MayaExporterPlugin.cs`, `exporter/ExporterSchemaV5.cs`, `exporter/BatchCardQueue.cs`, `exporter/build.ps1`, `MANIFEST_SCHEMA_V5.md`, `live_bridge.py`, `importer.py`, `pose_library.py`, `heel_fix.py`, `cam_playblast.py`, `ui.py`, `ui_animator_tools.py`, `controllers.py`, `kmesh_io.py`, `__init__.py`, `launch_kk_maya.py`, `drag_drop_install.mel`, `uninstall_kk_maya.mel`, `tests/smoke_test_maya.py`, `tests/batch_regression_maya.py`, `README.md`, `使用教程.md`
   - *(注：跨模块缺陷需在接口说明中写明精确签名与行为契约，禁止跨专窗并发修改。)*
8. **先讨论后开工红线**：默认先沟通对齐方案，**未经用户明确说「开工」严禁改代码**；严禁写入游戏目录 `F:\KK\KKGAME`；严禁擅自推送 GitHub 或创建 Release。
9. **环境基准与主线策略**：主仓库 `E:\work\工程\KK_Maya_Pipeline`；**内置 ADV-Style（`rig_adv_style.py`）为唯一活跃主线，官方 ADV（`rig_adv.py`）与 HumanIK（`rig_hik.py`）已冻结（不读、不改、不测）**；Maya 端已统一至 **`v5.2.0`**（导出端 `exporter/bin/KK_MayaExporter.dll` 为 **`5.1.1.3`**，`schemaVersion: "5.0.0"`，契约见 `MANIFEST_SCHEMA_V5.md`；已接 `KK_Stiletto` 三节高跟、`KK_Accessory_States` 脱衣联动、场景顺序批导、仅当前服装导出、IMGUI 防穿透、`ClothedBodyFit` 托胸采集与站姿 `cf_j_hips` 基准；新增活跃模块 `ctrl_facial_panel.py` / `ctrl_skirt_lift.py` / `anus_canal_builder.py`；几何防穿模 `CTRL_Outfit.AutoFitBody` 默认改为 `False`（保留 `BodyFitStrength=1.0`、`BodyAlphaMask=1 Auto` 与 `AutoFlattenNipple=True`）；`heel_fix.py` 走 `Main_HeelLift_GRP` 保持三圈 `Y=0` 且清理紫线；`pose_library.py` 支持 Global/IK 状态感知落键、Override 动画层、全模式无损 `Reset T-Pose`、双 Reference 命名空间与真实时长 FPS 同步；`ui.py` Tab 7 显性报错与 Reference 角色识别）；Maya 2027.3 (`C:\Program Files\Autodesk\Maya2027\bin\mayapy.exe`) + Arnold 7.5.4 + RTX 4060 Laptop 8GB / Ryzen 7 8845H；测试角色目录（只读）：`F:\KK\KKGAME\Export_Maya`；自动质检：`tests/smoke_test_maya.py`（单角色全流程）、`tests/batch_regression_maya.py`（批量导入压测 + Reference 双引用实测）、`tests/verify_*.py`（专项定量验收）；当前阶段聚焦女体极致打磨（暂不管男体）。
10. **全自动化泛化铁律**：所有绑定、蒙皮、防穿模、控制器尺寸计算与次级控制算法均必须面向**全自动化与任意奇形怪状角色卡泛化**（覆盖 ABMX 极端体型缩放、Pushup 托胸/聚拢、半罩杯/蕾丝镂空服装、拖地长裙、多饰品拼装头纱/头发、多服装槽位与双 Reference 工作流）；**严禁针对单张测试卡写死特判、节点名或魔数坐标常量**；每次核心算法改动必须跨多张差异化角色卡做量化回归验证（含 `cycles == 0` 与极端边界检查）。
11. **控制器默认关闭透视显示**：所有角色控制器 NURBS 曲线（`nurbsCurve` Shape 节点）默认关闭透视显示（`alwaysDrawOnTop = False`），严禁在主线控制器构建中硬编码常开透视，统一由头顶总控 `Touding_Zongkong.Kongzhiqi_Toushi`（默认 `False`）纯原生直连按需临时切换（零循环）。
