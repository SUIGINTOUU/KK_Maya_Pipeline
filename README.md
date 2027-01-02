# KK_Maya_Pipeline — 恋活 (Koikatsu) 到 Maya 角色导出与自动绑定工具 (v5.2.1)

一个面向 **个人学习与技术交流** 的工具集，用来把 **恋活 (Koikatsu)** 里的角色、衣服、饰品、贴图、表情和动作，方便干净地导进 **Autodesk Maya 2027**（兼容 Maya 2022–2027），并自动搭好一套可直接 K 帧做动画的控制系统。

> **当前主线说明**：目前仅维护免插件内置的 **ADV-Style** 绑定主线；官方 AdvancedSkeleton（`rig_adv.py`）与 HumanIK（`rig_hik.py`）分支已冻结，不再继续迭代。

---

## 这个插件能干什么？

1. **游戏端一键导出（`KK_MayaExporter.dll` v5.1.1.5）**
   - 在游戏 Maker 或 Studio 按 **`F7`** 即可导出当前角色（支持多服装槽位、场景内全角色按顺序批导、仅导出当前服装模式、IMGUI 防穿透防抢视角、MoreAccessories 20+ 扩展饰品、男/女体型、动态骨骼信息、表情形态键、多 UV 贴图，以及保留 Pushup 托胸形变的 `ClothedBodyFit` 与标准站立 `cf_j_hips` T-Pose 基准）。
   - 支持 **`KK_Stiletto`** 插件：自动读取鞋子预设里的高跟鞋俯仰角与脚趾回翘角（只导角度，不导游戏高度，避免和 Maya 单位换算冲突）。
   - 支持 **`KK_Accessory_States`** 插件：自动把“脱衣/半脱时联动隐藏配套饰品”的规则一起导出来。
   - 内置 **Live Bridge** 本地回环服务（默认端口 `17890`）：游戏开着时，Maya 可以直接连上来查看场景、抓姿势/手势、导出动作片段、同步机位和舞台布局。
   - 支持 `BatchCardQueue` 批量队列读卡导出与统一的 8 字段 `fallback_ledger` 降级台账（老 Mod 缺字段时自动记录并跳过，不崩流程）。

2. **Maya 端一键导入与自动绑定（`maya/kk_maya_pipeline` v5.2.1）**
   - **身体控制绑定（ADV-Style 主线）**：脚底三层同心大圈 `Main` / `Main_Mid` / `Main_Inner`、真盆骨重心 `RootX_M`、躯干/脊柱/头 FK、双臂双腿 IK/FK 自由切换、脚部滚动（`FootRoll` / `ToeTap` / `HeelPivot`）、极向量 `Follow` 跟随开关、头部与大臂 `Global` 全局空间切换、以及手指握拳/张开总控。
   - **高跟鞋自动贴地**：优先吃游戏导出的 `KK_Stiletto` 真实角度（老包自动回退鞋底几何估算）；通过隐藏组 `Main_HeelLift_GRP` 整体抬升角色和双脚 IK，三层地圈始终稳贴 `Y=0`，脚趾可逆回翘，并自动隐藏残留的紫色辅助线。
   - **衣服穿脱与饰品联动**：`CTRL_Outfit` 支持整套服装切换与 9 类部位的「穿 / 半脱 / 脱下」，穿衣自动启用防穿模遮罩与乳头收平，半脱/脱下自动恢复；若导出包带 `accessoryStates`，自动用轻量原生节点联动隐藏配套饰品。
   - **表情与私密细节控制**：3D 视口表情板 + Tab 3 Picker，左右眉/眼/嘴角完全独立不串扰；`CTRL_Intimate` 提供局部微调与呼吸蠕动控制（支持纯 DG 实时播放）。
   - **材质与渲染**：VP2 二次元清爽肤色（修复发黑/透明异常）、Arnold `aiToon` 自动材质分档与 RTX 4060 预设（低显存自动回退 CPU）、以及一键高清拍屏（含可选 Z-Depth 深度图输出，结束后自动还原轻量视口）。
   - **姿势/动作库与实用动画工具**：Tab 7 内置手势预设和常用全身 Pose（支持左右镜像、权重、中文显示、独立 Override 动画层、淡入淡出、抽稀与欧拉滤波）；Tab 8 集成一键捏穿模（ShotSculpt）、软肉压陷球（ContactSquish）、脱衣变形（cloth_undress）、惯性甩动烘焙（overlap_baker）、无缝空间/IK-FK 切换（anim_snap）与电影呼吸微晃相机（cam_playblast）。

---

## v5.2.1 更新内容（Maya 端 v5.2.1 / 游戏导出器 DLL v5.1.1.5）

- **7 角色全量回归基线（7/7 通过）**：使用 `v5.1.1.5` 导出包在 Maya 2027 无头批量回归通过 `7/7` 角色（耗时 `18.58s~47.45s`，总耗时 `209.14s`，`cycle_count == 0`），双 Reference（`CharA`/`CharB`）无缝对齐且底层资产零修改；全部 7 角色（含 `Axilya_Aragella`）小臂与手腕 T-Pose `0.00°`。
- **P0 稳定性与导出修复**：`rig_adv_style.py` IK 脊柱改用隐藏驱动骨 + `skinCluster` 根治 Parallel 求值下 `NurbsEngine.dll` 闪退；启动与导入时自动关闭当前会话 `deformer` 并行评估器防 Maya 2027.3 死循环卡死（不改 `userPrefs.mel`）；`KK_MayaExporter.dll` v5.1.1.5 修复 `ApplyTPoseKeepBodyShape` 被服装/饰品 Mod 脏 bindpose 拧歪小臂 `+90°` 的问题，采样动画前先关 Studio IK/FK 解决钢管舞四肢僵死，Live Bridge 拉取超时放宽至 `600s` 并修 `BridgeWaitHandle` 句柄释放异常。
- **P1 动画提速与界面完善**：`pose_library.py` 导入动画增加 `refresh(suspend=True)` + 静态拓扑/属性缓存 + 肩部收敛提前退出（实测提速 `2.1x~2.8x`、原始关键帧误差 `0.000000`），同步 `600` 帧上限、真实播放时长 FPS 换算与非实时提醒，补齐 `FKIKSpine_M` / 3 个 IK 脊柱控归零与单步撤销；`ui.py` 新增 Tab 1 单行角色描边控制、Tab 2 后庭独立驱动区（同步 `anus_canal_geom.py` 热重载）及 Tab 7 扩展库角落 `🗑` 删除按钮。

---

## v5.2.0 更新内容（Maya 端 v5.2.0 / 游戏导出器 DLL v5.1.1.3）

- **穿衣贴合根治与默认值调整**：导出端保留体型/托胸骨骼并等待 Pushup 刷新以采集 `ClothedBodyFit_s*_full/_bra`，Maya 端改为残余求解与 `active=false` 子网格 `kkExportInactive` 隐藏护栏；**`CTRL_Outfit.AutoFitBody`（几何内缩防穿模）默认改为 `False (0)`**（保留 `BodyFitStrength = 1.0` 与 `BodyAlphaMask = 1 Auto`，按需手动打开 `AutoFitBody=1` 即按原强度生效）。
- **游戏端 v5.1.1.3 增强**：新增场景全部角色按顺序批导、「仅导出当前服装」模式、IMGUI 窗口防点击穿透与视角锁定，并修复躺姿 `cf_j_hips` 未重置导致的动作导出基准偏移。
- **高跟、脊柱、裙摆与私密通道升级**：支持三节高跟鞋联动、脊柱 IK/FK 切换、自动掀裙模块（`ctrl_skirt_lift.py`）与双模后庭通道（`anus_canal_builder.py`）；新增真 FK 舌头、曲面 3D 线框表情面板（`ctrl_facial_panel.py`）与 `Touding_Zongkong.Biaoqing_Yangshi`（新版 3D / 旧版 2D）切换。
- **材质、视口与稳定性修复**：控制器默认关闭透视显示（统一由 `Touding_Zongkong.Kongzhiqi_Toushi` 按需开关）；通用 `_ColorMask` 头发着色、薄纱 VP2 透明/剔除与乳头红斑缓解；补齐并行求值（Parallel EM）防崩护栏与按真实时长/当前 FPS 同步动画导出导入。

---

## v5.1.0 更新内容（Maya 端；导出器 DLL 保持 v5.0.2.0 无需重编）

- **单脚高跟微调与快捷操作**：左右脚 `IKLeg_L/R` 支持独立 `HeelPitchOffset` / `ToeCounterOffset` 微调；导入面板新增「按基准还原高跟」与「一键归零平脚」按钮，并支持 Reference 角色自动识别与无损 `Reset T-Pose`。
- **合入 v4.8.2 六项实用修复**：
  - `shot_sculpt.py`：修复首次捏穿模后烘焙误报「未检测到顶点位移」；
  - `cam_playblast.py`：呼吸微晃改绑外层 `SwayGRP`（相机本体可自由推拉 K 帧），Z-Depth 深度图自动隐藏 `eyeline`/`mayuge` 等透明贴片，默认分辨率升至 1080p；
  - `cloth_undress.py`：下装 nCloth 将原蒙皮 `worldMesh[0]` 实时连入输入端，脱衣前完整跟随动作；
  - `anim_snap.py`：补齐 `detect_space_attr`（兼容可撕乳贴 `AttachToHand` 等空间切换），并用 `bindPreMatrix` 读取站姿脚踝高度防悬空；
  - `contact_squish.py`：改从 `Main`/`ROOT` 读取统一缩放并优先选 `cf_j_*` 骨骼，避免丰满体型 `cf_s_*` 非均匀缩放干扰；
  - `ui_animator_tools.py`：修复「创建斥衣球」误读半径框问题，补齐双选挂载、空间切换中文下拉与 720p/1080p/2K 分辨率切换。
- **绑定下拉框与多角色 Reference 修复**：无论本机是否装有官方 AdvancedSkeleton，绑定模式下拉框首位与默认均固定为内置 `ADV-Style`（已冻结的官方 ADV 与 HumanIK 移至末尾标明兼容保留）；Tab 2~7 全面支持无命名空间、单层及多层 Reference 命名空间（如 `CharA:`）扫描与操作。
- **文档与日志清理**：统一去掉过时版本示例与不当措辞，补全目录说明。

---

## v5.0.2 主要修复了哪些 Bug？

- **修复开启 `Global`（全局空间）后套用 Pose 姿态跑偏**：之前先归零控制器再算旋转，导致开启 `Global=10` 时头部与大臂丢失上游脊柱/锁骨旋转，且 `AutoClavicle` 产生耦合偏差。现在改为按目标世界矩阵反算局部欧拉角，并对锁骨与大臂做 5 轮交替收敛，实测 `Global=0` 与 `Global=10` 误差压到 `0.0000 cm / 0.0000°`。
- **修复脚部 IK 模式下套用 Pose 脚位错位与膝盖极向量飞偏**：补齐了 `ankleDrv` 与 `ikLegH` 的位置偏移及 `orientConstraint.offset` 补偿；极向量改为「三点弯曲平面法向 + 膝/肘局部前向轴」混合防反折，并在 `IKLeg` 更新后重求值 `PoleLeg` 父空间再写入局部坐标（黄金对照脚踝/膝盖误差 `< 0.4 cm`、`< 0.6°`）。
- **修复「恢复 T-Pose」在 IK 模式和动画层下失效**：补全双脚/双臂 IK 控制器、极向量与脚部滚转属性（`FootRoll` / `ToeTap` / `HeelPivot`）的归零；修复 `animLayer` 返回长属性名（`translateX` / `rotateX`）导致旧 Override 动画层未被识别静音的问题；恢复时完整保留 `IKFKBlend`、`.Global` 与高跟三圈着地状态（实测恢复误差 `0.0000 cm / 0.0000°`）。
- **修复高跟鞋直接抬升 `Main.translateY` 导致地圈浮空**：改为统一走 `Main.HeelHeightOffset -> Main_HeelLift_GRP.translateY`，保持三层可见地圈稳贴 `Y=0`，并清理/隐藏残留紫色 `ikHandle` 辅助线。
- **修复 Tab 7 不识别 Reference 角色与静默吞错**：支持识别 `CharA:` 等带命名空间的 Maya Reference 角色；所有操作报错均在状态栏、日志与弹窗中显性提示。
- **修复导出 DLL 版本号显示为 `0.0.0.0` 与热重载漏模块**：给 C# 插件补上 `AssemblyVersion / FileVersion = 5.0.2.0`；在 `launch_kk_maya.py` 补齐 `face_contract_v5` 与 `face_adv_panel` 按依赖顺序热重载。
- **修复导出端与早期版本的已知缺陷**：统一 `schemaVersion: "5.0.0"` 与 8 字段 `fallback_ledger`；修复 `pose_library.py` 渲染 JSON 参数名拼写错误与动作多帧率同步问题；修复 `importer.py` 初始 DQ 蒙皮误把 `cf_s_` 缩放骨纳入混合的问题；修复贴图缓存丢失 `alphaStats`、多服装槽重复导动态骨、对称双马尾误判重复发片等问题。

---

## 未来展望（规划方向）

1. **实机样本覆盖扩展**：收集并压测更多带真实 `KK_Stiletto` `.txt` 预设和 `KK_Accessory_States` 复杂规则的角色卡，继续完善特殊 Mod 的自动识别率。
2. **导出与绑定提速**：进一步优化大骨骼角色（3000+ 骨）导入时的 `auto_skin` / `AutoFitBody` / `ClothesOffset` 计算耗时，缩短从游戏到 Maya 的等待时间。
3. **表情与动捕体验打磨**：持续优化不同画风 Mod 脸模的眼眉防穿、口型衔接与跨角色表情迁移稳定性。
4. **文档与社区协作**：完善常见问题排查与新手示例，欢迎通过 Issue 反馈具体报错日志或异常角色特征。

---

## 快速上手

1. **安装导出端**：把 `exporter/bin/KK_MayaExporter.dll` 复制到 `<游戏目录>\BepInEx\plugins\KK_MayaExporter.dll`，进游戏按 **`F7`** 导出角色到 `F:\KK\KKGAME\Export_Maya\`。
2. **启动 Maya 端**：把 `maya/drag_drop_install.mel` 直接拖进 Maya 视口（或在 Python Script Editor 执行 `exec(open(r"E:/work/工程/KK_Maya_Pipeline/maya/launch_kk_maya.py", encoding="utf-8").read())`）。
3. **详细说明**：见同目录下的 [使用教程.md](使用教程.md) 与清单契约 [MANIFEST_SCHEMA_V5.md](MANIFEST_SCHEMA_V5.md)。
4. **自行编译导出端**：
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\exporter\build.ps1
   ```
5. **自动化质检（单角色冒烟 / 多卡批量回归）**：
   ```powershell
   & "C:\Program Files\Autodesk\Maya2027\bin\mayapy.exe" ".\tests\smoke_test_maya.py"
   & "C:\Program Files\Autodesk\Maya2027\bin\mayapy.exe" ".\tests\batch_regression_maya.py" "F:\KK\KKGAME\Export_Maya"
   ```

---

## 免责声明（请务必阅读）

1. **仅限个人学习与技术交流**：本项目及其全部源代码、脚本与文档，仅供 3D 绑定、动画管线、图形学与插件开发方面的 **个人学习与技术交流使用**，**严禁用于任何商业用途、收费服务或二次打包售卖**。
2. **成人内容提示（18+）**：由于工具适配的游戏及部分第三方 Mod 可能涉及成人/NSFW 角色与私密结构（如 `CTRL_Intimate` 相关功能），请仅在您已年满 18 周岁（或符合所在地法定成年年龄）且处于个人本地环境时使用；严禁用于制作、传播任何违法违规或侵犯他人权益的内容。
3. **正版授权与版权归属**：本仓库 **不包含** 任何游戏本体、角色卡、模型、贴图、音频或第三方 Mod 资产。使用者需自行拥有正版游戏软件及对应资产的合法使用权，并自行遵守游戏厂商条款、Mod 作者许可及所在地法律法规。
4. **无担保声明**：本项目按「现状（AS IS）」提供，作者不对任何因使用本工具导致的数据丢失、工程损坏、软件崩溃、游戏封禁或法律纠纷承担任何责任，使用前请务必备份好自己的角色卡和 Maya 工程文件。
