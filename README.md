# KK -> Maya 2025/2027 商用级全流程导出与 ADV 自动绑定方案 (v4.7.0)

一套针对 **恋活 (Koikatsu)** 到 **Autodesk Maya 2027**（兼容 Maya 2022–2027）的商用级多角色通用导出与自动绑定工具链（兼容不同身高体型、女/男性角色、各类 Mod 身体/服装/饰品、以及 Studio 道具）。

## v4.7.0 核心升级（四窗口正式合流版）
- **绑定与蒙皮冻结验收（窗口 1）**：
  - 眼神驱动升级为纯线性 DG 矩阵管线（`rig_sizing.py` / `rig_adv_style.py` / `rig_adv.py`），`EM=parallel/serial/off` 四向实时跟随且 `cycleCheck=0`；
  - `CTRL_Outfit` 新增全身自动防穿模 `AutoFitBody` / `BodyFitStrength` 与基于平滑外法线的 `ClothesOffset`（含分部位偏移滑条）；
  - `ctrl_master.py` 修复代理盒冷开残余显示；
  - `importer.py` 将硬编码虹膜前推 `+0.12 cm` 调整为可配参数 `iris_forward_push_cm`（默认 `0.03 cm`），消除低眉角色眼球压眉毛。
- **材质与渲染（窗口 2）**：支持面级 `.f[...]` 材质覆写、场景材质下拉定位、一键解锁 `Moxing_Suoding` 及 RTX 4060 低显存自动回退 CPU 提示；支持 `KKUTS` 蓝宝石 MatCap 球形反射还原。
- **私处与通道控制 UI 挂载（窗口 3）**：Tab 2 `CTRL_Intimate` 挂载 `BreathPulse_Enable` / `BreathPulse_Rate` / `BreathPulse_Amp` / `Canal_Cutout_Mode` / `Canal_InnerGlow` 并纳入同步与一键 K 帧。
- **游戏动画浏览器与时间轴 K 帧（窗口 4）**：
  - `KK_MayaExporter.dll` v4.7.0 升级 `/animes/list` 返回分组/分类/真实名称，`/export/anime_clip` 支持导出真实动画名及 `speed` / `pattern` / `isLoop` / `optionParam1` / `optionParam2` / `optionVisible` / 起止相位快照；
  - Tab 7 新增游戏动作浏览选择器与中文显示名映射，支持在当前时间轴游标（或选中时间范围）直接逐帧 K 帧，支持速度倍率、循环次数及曲线无限循环（`postInfinity=cycle`）；
  - 修复离线本地 JSON 导入器对 `camera.json`（`fieldOfView` / `wpos`）的识别一致性。
- **已知环境现象备注**：Maya 2027 通过外部脚本冷开多角色大场景后，偶发 `EM=parallel` 首次未向 VP2 刷新，切换一次 Evaluation Mode 即可恢复（非节点环问题）。

## v4.3.0 核心升级（四窗口合流正式版）
- **绑定与蒙皮全面升级**：真盆骨质心 `RootX_M` + `HipSwinger_M`、四元数无万向节翻转 Swing-Twist、纯 NumPy + OpenMaya v2 DQ 混合权重、短刘海与饰品伴生发链自适应 FK + 360° 径向裙撑、饰品栏头发与头饰分离及外置光环抓手控制器（`Shipin_Kongzhiqi`）。
- **Arnold `aiToon` 自动化材质与渲染管线**：自动分档（`cloth`/`silk`/`leather`/`hair`/`metal`/`skin`）、原卡 `shadowColor` 与 PBR 元数据（`metallic`/`smoothness`/`_MetallicGlossMap`/`_SpecGlossMap`）接收、RTX 4060 四档渲染预设（`toon_draft`/`toon_gpu`/`toon_final`/`sss_gpu`）、面板选中材质质感覆写、`aiOpaque` 自动同步及 `uv2`/`uv3` 身体叠层精准链接。
- **Live Bridge v3 + 道具装卸台 + 跨角色姿势与手势库**：
  - 本地 HTTP/1.1 回环服务（端口 `17890`）支持 Studio 场景树、隐藏变体道具、饰品语义分类与实时姿势/手势采样；
  - 新增 **「6. 道具装卸台」**（一键装备/卸下/切换挂点）与 **「7. 姿势与手势库」**（内置 21 套 Studio 手势预设 + 31 套通用全身 Pose，支持左右镜像、权重混合、局部范围、反向采集与 1 步 Undo）；
  - 新增 `maya/uninstall_kk_maya.mel` 一键洁净卸载工具架按钮与本地缓存。

## v3.5.0 核心升级
- **VP2 肤色零发黑/零过曝修复**：将 `NippleOpacity` / `PubicHairOpacity` / `SkinLineOpacity` 移至上游 `*_skinParams` network 节点消除 VP2 OGS 自环，身体叠层改用 `blendColors` 级联与 `Alpha Blending`，彻底解决身体发黑/过曝问题。
- **Live Bridge 直连运行中的恋活游戏**：游戏端内置本地 HTTP/1.1 回环服务（默认端口 `17890`），Maya 面板一键检测当前场景中的角色与 Studio 道具并直接拉取导入。
- **通用道具与多关节物品自动绑定器 (`rig_prop.py`)**：拓扑无关自动识别刚体（0/1 骨）、2-Bone RP-IK + FK（2–3 骨）、4+ 节 Spline IK + Stretch + Twist + FK（4+ 骨）及多分支骨架，并自动暴露全部 BlendShape 形态键。
- **`CTRL_Intimate` 私处近距自动开合与肌肤叠层滑杆**：新增 `Zidong_Kaihe` / `Chufa_BanJing` / `Chufa_Xianshi` 与 `Tongdao_Chufa_LOC` 近距触发器，并代理 `NippleOpacity` / `PubicHairOpacity` / `SkinLineOpacity` 实时滑杆。

## 核心能力

### 1. 游戏端 BepInEx 插件 (`KK_MayaExporter.dll` v3.4.0)
- **多角色切换 + 男/女体型 + MoreAccessories (20+饰品) + MoreOutfits + 完整私处通道**：Studio/Maker 多角色同屏可直接 `< / >` 切换导出角色（自动识别男 `cm_` / 女 `cf_` T-Pose）；完整抓取 `MoreAccessories` 超过 20 个的扩展饰品槽；精准保留 Uncensor 内部私处通道网格（不再误删非马赛克 `o_mnpb` 或隐藏通道网格）；服装与 Mod 饰品同步导出形态键。
- **`.kmesh` v2 多 UV 导出 + 全通道贴图**：完整导出 `uv1`、`uv2`（乳头）、`uv3`（阴毛/体毛）、`uv4`，并按精确大小写导出 `_overtex1/2/3`（乳头/阴毛/眼睛上下高光）、`_LineMask`、`_NormalMapDetail`、`_BaseMap`、`_nipsize`、`_nip_specular` 与全部染色/UV 偏移参数。
- **无撕裂自动 T-Pose（保留体型）**：严格人形骨骼白名单恢复标准 T-Pose（支持女 `cf_j_*` 与男 `cm_j_*`），导出前自动脱衣导出完整裸体，导出完自动还原原状。

### 2. Maya 端商用通用导入与绑定插件 (`maya/kk_maya_pipeline` v3.4.0)
- **明亮清透 VP2 动漫肌肤质感 (`animeToon`) + 100% GPU 原生防透明**：彻底移除引发 VP2 发黑的 Unity DXT5nm 异常法线连接与暗沉 SSS，并将 `BodyAlphaMask` 替换为 VP2 原生 `blendColors` 管线，导进 Maya 即呈柔和透亮白皙动漫肤色且穿衣/半脱/脱衣均不透明；**半脱 (`Half`) 状态自动关闭遮罩并恢复完整立体乳头**。
- **15 个脸部拼音直控 + 真正左右完全独立 (0.0000 cm 串扰) + 独立牙齿/睫毛全同步**：
  - 通过逐顶点 X 轴稀疏形态键自动拆分 (`_KK_L` / `_KK_R`) 与左右独立 Pattern-0 反淡出，彻底解决左右眉毛、左右上下眼皮、左右嘴角互通问题；
  - 脸部直控升级至 **15 个**（`Meimao_L/R`、`Meixin`、`Yanpi_L/R`、`XiaYanpi_L/R`、`Bizi`、`Lianjia_L/R`、`Zuiba`、`Zuijiao_L/R`、`Xiaba`、`Shetou`），同时驱动面部形态键与鼻尖/脸颊/下巴/舌头骨骼；
  - 全网格形态键自动匹配 + 未蒙皮牙齿/虎牙自动刚体挂头兜底，**独立建模的牙齿 (`cf_O_tooth`)、虎牙 (`cf_O_canine`)、上下睫毛与巩膜**全程随头部旋转与张嘴/眨眼完美同步。
- **私处内部通道扩张 + 膝盖极向量全局/跟随切换**：
  - `CTRL_Intimate` 新增 **`Tongdao_Kaihe`**（并与 `VaginaOpen` 联动），驱动 `cf_j_kokan` 内部通道扩张、`cf_J_Vagina_L/R/F/B` 开合与 `vagina.open` 形态键；
  - 左右膝盖极向量 **`PoleLeg_L/R`** 新增 **`Follow` (`Global / Follow`)** 空间切换且**默认开启跟随**（官方 ADV 同步自动开启 `.follow`）。
- **前发 / 侧发 / 饰品飘带全覆盖 FK 控制链 + 局部防翻转物理 (`*_CTRL_Physics`)**：保留前发/侧发短刘海与小饰品飘带，并自动发现无 `DynamicBone` 的蒙皮头发与饰品飘带生成细腻 FK 环；防翻转 Aim-On-Curve 物理仅作用于服装与饰品且默认关闭。
- **头顶拼音总控 (`*_Touding_Zongkong`) + 5 标签页控制面板**：角色头顶悬浮独立总控，全拼音属性可单独开关每个控制器、表情面板、各类次级 FK、物理模拟与模型锁定状态。

---

## 快速上手

### 第一步：安装游戏端导出插件
将已编译的 DLL 复制到游戏插件目录：
```
exporter\bin\KK_MayaExporter.dll  -->  F:\KK\KKGAME\BepInEx\plugins\KK_MayaExporter.dll
```
1. 启动游戏，进入捏人界面 (Maker) 或工作室 (Studio) 并加载角色。
2. 按 **`F7`** 打开 `KK_MayaExporter` 面板，点击 **刷新角色**。
3. 勾选需要导出的服装槽位与选项，点击 **开始导出 Maya 资产包**。
4. 默认输出到 `F:\KK\KKGAME\Export_Maya\<时间戳>_<角色名>\kk_maya_manifest.json`。

### 第二步：在 Maya 2025 中运行导入器
任选其一：
- **最简单**：直接把 `maya\drag_drop_install.mel` 拖进 Maya 视口，会自动弹出控制面板并在当前工具架 (Shelf) 添加一个 `KK2Maya` 按钮。
- **Script Editor 运行**：在 Maya Python 标签页执行：
  ```python
  exec(open(r"E:/work/工程/KK_Maya_Pipeline/maya/launch_kk_maya.py", encoding="utf-8").read())
  ```

### 重新编译 C# 插件（如需自行修改）
```powershell
powershell -ExecutionPolicy Bypass -File .\exporter\build.ps1
```
