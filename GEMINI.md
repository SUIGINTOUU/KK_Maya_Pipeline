# KK_Maya_Pipeline 开发固化规则

1. **C# 插件编译红线**：`exporter/KK_MayaExporterPlugin.cs` 使用 .NET 3.5 / C# 5 (`csc.exe`) 编译，严禁使用 `$""` 字符串插值、`?.`、`nameof`、`out var` 或 `Task`。
2. **Maya VP2 肤色与眼部防发黑/防穿模**：
   - 身体材质 `NippleOpacity`/`PubicHairOpacity`/`SkinLineOpacity` 必须挂在上游 `*_skinParams` `network` 节点，严禁自环；身体叠层使用 `blendColors` 级联与 `Alpha Blending`。
   - 瞳孔网格 (`ohitomi_l02`/`r02`) 蒙皮前外推 `+0.12 cm`；仅在 `eyeline`/`mayuge` 贴图含透明通道时开启透明。
3. **零虚空裙摆与头发对齐**：`physics.py` 必须通过 `MFnSkinCluster.getWeights` 统计有效蒙皮顶点（`>= 3` 顶点且权重 `> 0.04`）修剪虚空骨骼，头发环使用正交 Aim 标架对齐。
4. **Live Bridge 与自动蒙皮**：`live_bridge.py` 显式绕过系统代理直连 `127.0.0.1:17890`；`auto_skin.py` 保持纯 NumPy + OpenMaya v2（无 PyTorch/SciPy 运行时依赖）。
5. **纯净打包与 GitHub**：发布 ZIP 必须剔除 `__pycache__`/`*.pyc` 并开启 UTF-8 标记（`flag_bits |= 0x800`）；默认不自动发布 GitHub Release。
