# KK_Maya_Pipeline 开发固化规则

1. **C# 插件编译红线**：`exporter/KK_MayaExporterPlugin.cs` 使用 .NET 3.5 / C# 5 (`csc.exe`) 编译，严禁使用 `$""` 字符串插值、`?.`、`nameof`、`out var` 或 `Task`。
2. **Maya VP2 肤色与眼部防发黑/防穿模**：
   - 身体材质 `NippleOpacity`/`PubicHairOpacity`/`SkinLineOpacity` 必须挂在上游 `*_skinParams` `network` 节点，严禁自环；身体叠层使用 `blendColors` 级联与 `Alpha Blending`。
   - 瞳孔网格 (`ohitomi_l02`/`r02`) 蒙皮前外推 `+0.12 cm`；仅在 `eyeline`/`mayuge` 贴图含透明通道时开启透明。
3. **零虚空裙摆与头发对齐**：`physics.py` 必须通过 `MFnSkinCluster.getWeights` 统计有效蒙皮顶点（`>= 3` 顶点且权重 `> 0.04`）修剪虚空骨骼，头发环使用正交 Aim 标架对齐。
4. **Live Bridge 与自动蒙皮**：`live_bridge.py` 显式绕过系统代理直连 `127.0.0.1:17890`；`auto_skin.py` 保持纯 NumPy + OpenMaya v2（无 PyTorch/SciPy 运行时依赖）。
5. **纯净打包与 GitHub**：发布 ZIP 必须剔除 `__pycache__`/`*.pyc` 并开启 UTF-8 标记（`flag_bits |= 0x800`）；默认不自动发布 GitHub Release。
6. **四窗口专职分工与文件所有权**：严禁越界修改其他窗口独占文件（若需跨文件联调，仅输出接口需求并提示用户切到对应窗口处理）：
   - **绑定蒙皮专窗**：`rig_adv.py`, `rig_adv_style.py`, `rig_hik.py`, `rig_sizing.py`, `auto_skin.py`, `physics.py`, `ctrl_outfit.py`, `ctrl_master.py`, `skin_priors.json`
   - **材质渲染专窗**：`materials.py`, `render_arnold.py`
   - **表情通道专窗**：`ctrl_face.py`, `ctrl_intimate.py`, `canal_builder.py`, `rig_prop.py`
   - **游戏发版专窗**：`exporter/KK_MayaExporterPlugin.cs`, `exporter/build.ps1`, `live_bridge.py`, `importer.py`, `ui.py`, `controllers.py`, `kmesh_io.py`, `__init__.py`, `launch_kk_maya.py`, `drag_drop_install.mel`, `uninstall_kk_maya.mel`, `README.md`, `使用教程.md`
   - *(注：`importer.py` 中的蒙皮权重与 `aiOpaque` 钩子归属 `importer.py`；窗口 1/2/3 如需调整该处，需明确给出精确接口/补丁说明，或仅在用户于该窗口明确授权时单点修改，严禁与另一窗口并发改动。)*
7. **先讨论后开工红线**：默认先沟通对齐方案，**未经用户明确说「开工」严禁改代码**；严禁写入游戏目录 `F:\KK\KKGAME`；严禁擅自推送 GitHub 或创建 Release。
8. **环境基准**：主仓库 `E:\work\工程\KK_Maya_Pipeline`；当前基线 `v4.1.0` (`E:\work\工程\KK_Maya_Pipeline_v4.1.0.zip`)；Maya 2027.3 (`C:\Program Files\Autodesk\Maya2027\bin\mayapy.exe`) + Arnold 7.5.4 + RTX 4060 Laptop 8GB / Ryzen 7 8845H；测试角色（只读）：`F:\KK\KKGAME\Export_Maya\20261226_053352_茜特拉莉\kk_maya_manifest.json`（7 套服装槽位）；当前阶段聚焦女体极致打磨（暂不管男体）。
