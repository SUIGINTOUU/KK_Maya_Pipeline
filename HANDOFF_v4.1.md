# KK_Maya_Pipeline v4.1.0 专窗交接卡

- **当前基线**：`v4.1.0`（打包产物：`E:\work\工程\KK_Maya_Pipeline_v4.1.0.zip`）
- **环境基准**：Maya 2027.3 (`mayapy.exe`) + Arnold 7.5.4 + RTX 4060 Laptop 8GB / Ryzen 7 8845H
- **测试角色（只读）**：`F:\KK\KKGAME\Export_Maya\20261226_053352_茜特拉莉\kk_maya_manifest.json`（7 套服装槽位）
- **通用红线**：先讨论对齐方案，**未收到用户明确「开工」严禁改代码**；严禁写入 `F:\KK\KKGAME`；严禁擅自推 GitHub。

---

## 窗口 1：绑定蒙皮（独占：`rig_adv.py`, `rig_adv_style.py`, `rig_hik.py`, `rig_sizing.py`, `auto_skin.py`, `physics.py`, `ctrl_outfit.py`, `ctrl_master.py`, `skin_priors.json`）

- **已定位根因 1（大腿根与臀部蒙皮怪异）**：
  - `importer.py:422` (`_apply_skin_weights`) `bend_kw` 把带非均匀缩放的 `cf_s_thigh01` / `cf_s_arm01` / `cf_s_leg01` 误纳入 `skinMethod=2` DQ 混合，且大腿根与臀部 (`cf_s_siri` / `cf_s_waist02`) 之间 DQ 权重从 `0.75` 突降到 `0.0` 无平滑过渡；身体开 DQ 而紧身衣服仍用 LBS 易导致关节穿模。
- **已定位根因 2（四肢 Twist 过度拧转）**：
  - `rig_adv_style.py:859-864` 对子骨骼 `cf_d_thigh01/02`、`cf_d_arm01/02` 正向叠加 `+35%/+65%` 变成 `135%` 过度拧转，且 `decomposeMatrix` 欧拉角大角度会万向节翻转；`rig_adv.py:424-425` `parentConstraint` 易牵扯缩放骨。
- **待讨论增强**：抬腿自动臀部托起矫正 SDK（可开关）、抬臂自动带肩 `AutoClavicle`（可开关）、高跟/平底 `HeelHeightOffset`、`physics.py` `Dyn_joint1` 重复连接警告清零。

---

## 窗口 2：材质渲染（独占：`materials.py`, `render_arnold.py`）

- **已定位根因 1（穿衣 Arnold 身体发黑）**：
  - `o_body` 默认 `shape.aiOpaque = 1`，穿衣时 `BodyAlphaMask` 接入 `opacity` 后 Arnold 把透明遮罩面当黑体算阴影；
  - `render_arnold.py:139-141` 见 `opacity` 有连接直接跳过 `cf_m_body` 不挂 `aiToon`，导致身体比脸黑一截；另需排查多 UV (`uv2`/`uv3`) 在 Arnold 下的映射与 `layer_rgba` 警告。
- **已定位根因 2（画面过白、缺米哈游卡通味）**：
  - `render_arnold.py:163,178` 把 `baseTonemap` / `specularTonemap` 的 `ramp.type` 设成了 `1` (U Ramp) 而非 `0` (V Ramp)，导致卡通色阶锁死在纯白区失效；
  - `KeyLight=2.2` + `RimLight=1.35` + `SkyDome=0.45` 叠加过曝且 `indirectDiffuse=1.0` 洗白暗部。
- **方案方向**：所有透明/遮罩网格关 `aiOpaque=0`；`cf_m_body` 用 `aiMixShader(aiToon, transparent, BodyAlphaMask)` 统一头身卡通光影；修正 `ramp.type=0`、校准灯光与 `indirectDiffuse`，保留 VP2 / 米哈游 Toon / 写实 SSS 切换。

---

## 窗口 3：表情通道（独占：`ctrl_face.py`, `ctrl_intimate.py`, `canal_builder.py`, `rig_prop.py`）

- **已完成 v4.1.0**：LinkBOTW 风格 3D 表情板、8 个 `_SLD_Mouth_*` 滑块、拉 `Mouth_Tongue` 自动显示 `o_tang`。
- **已定位待升级（`canal_builder.py`）**：
  1. **位置与衔接**：`canal_builder.py:48-61,204-210` 目前为固定 `1.55cm` 圆柱、`rotateX=25°` 仅约束 `cf_j_hips`，未按当前角色 `cf_J_Vagina_L/R/F/B` 真实包围盒自适应椭圆口型与盆腔自然倾角，且入口环未蒙皮跟随外阴骨骼（撑开时易露缝）。
  2. **材质与贴图**：`canal_builder.py:12-23,86-116` 当前 `_sample_body_skin_rgb` 读 `baseColor` 未采样 `_MainTex` 真实下腹肤色像素，且仅用单调程序 `ramp`；需升级为自动采样真实肤色并程序生成 **Albedo + Normal(环形皱襞) + Roughness(由外干爽到内湿润)** 三联高精贴图（兼容自定义换图 + Arnold 暖红 SSS + 联动 `SweatGloss`）。

---

## 窗口 4：游戏发版（独占：`exporter/*`, `live_bridge.py`, `importer.py`, `ui.py`, `controllers.py`, `kmesh_io.py`, `__init__.py`, `launch_kk_maya.py`, `*.mel`, `README.md`, `使用教程.md`）

- **已完成 v4.1.0**：`KK_MayaExporter.dll` (C# 5 / .NET 3.5) 已修复 `slotIndex=-1` 过滤与每槽位独立 `HashSet<int>()`；`KK_Maya_Pipeline_v4.1.0.zip` 已验收打包。
- **固定职责**：维护 C# 游戏端导出器、`Live Bridge`、`importer.py` 总装配、`ui.py` 面板整合、多窗口改动合流后的统一 Maya 2027 回归验收、以及强 UTF-8 发版 ZIP 打包（默认不推 GitHub）。
