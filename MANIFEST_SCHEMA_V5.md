# KK_Maya_Pipeline 清单契约规范 (`schemaVersion: "5.0.0"` · 导出器 `v5.0.2`)

本规范供【绑定蒙皮】【材质渲染】【表情通道】【游戏发版】四专窗统一对齐使用。
**向下兼容不变量**：完整保留既有 `format`（角色 `"kk_maya_v2"` / 道具 `"kk_maya_prop_v1"`）与全部历史键名；老 Mod / 缺失插件无法读取任意新字段时统一输出 `null` / `""` / `[]` / `false` 并记入 `fallback_ledger`，**严禁抛硬异常中断流水线**。

---

## 一、`kk_maya_manifest.json` 顶层字段

| 字段 | 类型 | 说明 |
| :--- | :--- | :--- |
| `format` | `string` | `"kk_maya_v2"`（角色）或 `"kk_maya_prop_v1"`（道具） |
| `schemaVersion` | `string` | `"5.0.0"` |
| `assetClass` | `string` | `"character"` \| `"prop"` |
| `exporter` | `string` | `"KK_MayaExporter v5.0.2"` |
| `hasMainHair` | `bool` | 是否存在有效原生主发部件（`isMainHairSlot==true && vertexCount>0`） |
| `sourceCard` | `object` | `{ cardPath, cardFileName, loadedVia("active_scene"\|"studio_change"\|"studio_add"\|"maker_reload"), batchId }` |
| `spaceAndScale` | `object` | `{ unitScaleToMayaCm: 100.0, matrixConvention: "unity_col_vector_row_major_meters", characterRootWorldMatrix[16], characterLossyScale[3], abmxPresent, abmxModifiedBoneCount, abmxModifiers[], negativeScalePartIds[], negativeScaleBoneNames[] }` |
| `physicsSummary` | `object` | `{ physicsFile, chainCount, colliderCount, chains[] }`（完整含 `enabled`、`exclusions`、`importance`、`isFineStrand`、`sourceSlot`、`params`、`colliders`） |
| `expressionSummary` | `object` | `{ expressionsFile, fbsAvailable:{eyebrow,eyes,mouth}, blendShapeParts:[{partId,meshName,blendShapeNames[]}] }` |
| `materialSummary` | `object` | `{ materialsFile, materialCount, materials:[{index,name,shader,transparent,alphaMode,overlayRole,textureSlots[],alphaTextureSlots[]}] }` |
| `intimateMeta` | `object\|null` | 角色 `{ hasVaginaBones, hasVaginaOpenBS, hasMaleGenitals }`；道具为 `null` |
| `accessoryStates` | `object` | `{ pluginPresent, ruleCount, slots: { "<slot>": AccessoryStateRule[] } }`（`KK_Accessory_States` 联动规则汇总，无插件时 `pluginPresent=false, ruleCount=0, slots={}`） |
| `fallback_ledger` | `array` | 统一 8 字段降级台账（见第四节） |

---

## 二、部件级字段（`baseParts[]` / `outfits[].clothes.*.on|half[]` / `outfits[].accessories[].parts[]` / 道具 `parts[]`）

在既有 `id / name / category / subCategory / meshFile / isSkinned / attachBoneId / active / vertexCount / blendShapeCount / shadowCasting / receiveShadows` 基础上新增：

| 字段 | 类型 | 说明 |
| :--- | :--- | :--- |
| `assetClass` | `string` | `"character"` \| `"garment"` \| `"accessory"` \| `"prop"` |
| `meshTopologyKind` | `string` | `"face_card"` \| `"eyebrow_card"` \| `"eyelash_card"` \| `"iris_card"` \| `"body"` \| `""`（供表情“借壳不借骨”直接分流） |
| `sourceSlot` | `object` | `{ domain, slotIndex, subSlot, hairSlotIndex(0..3\|null), isMainHairSlot, isAccessorySlot, attachSlotName, accIndex(int\|null), isHairLike, semanticType }` |
| `negativeScale` | `object` | `{ isMirrored, lossyScale[3], worldDeterminant, windingFlipped }`（负缩放 `-1` 镜像件标记） |
| `rootBoneId` / `rootBoneName` | `int\|null` / `string` | `smr.rootBone` 或刚体 `attachBone` |
| `skinInfluenceBoneIds` / `Names` | `int[]` / `string[]` | 蒙皮影响骨列表（与 `.kmesh` 骨索引同序，刚体为 `[]`） |
| `blendShapeNames` | `string[]` | 原生 BlendShape 名称列表（免拆 `.kmesh` 预检） |
| `materialIndices` / `uvChannels` | `int[]` / `int[]` | SubMesh 材质索引与实际 UV 通道号（如 `[1, 2, 3]`） |

> `outfits[].accessories[]` 同步新增 `"sourceSlot"` 与 `"isDuplicateHair"`（采用「顶点数签名一致 + 角色空间包围盒中心距离 `< 3cm`」双重判重，避免左右对称双马尾误判）。
> `outfits[].heelMeta`（v5.0.2）：优先从 `KK_Stiletto` 静态配置（`CustomHeelProvider.Load`）读取 `{ hasShoes, shoeName, isHighHeel, source("stiletto"|"geometry"|"none"), heelPitchDeg, toeCounterDeg, stilettoAnkleDeg, stilettoLegDeg }`；**严禁导出游戏高度值（无 `height`/`floorLiftCm`）**，由 Maya 侧实测形变鞋底最低点抬升 `Main_HeelLift_GRP`。
> `outfits[].accessoryStates[]`（v5.0.2）：每个元素为 `{ accIndex, binding, bindingKind, groupName, showOn, showHalf, showOff, showByKkState[4], statesRaw[][2], shoeType, parented }`。

---

## 三、副表契约与防翻号公式

### 3.1 `skeleton.json`（`bones[]` 新增）
- `worldMatrix[16]`：**Unity 左手系角色局部空间** `M_unity = worldToChar * bone.localToWorldMatrix` 的列向量行主序 16 浮点；`lossyScale[3]`、`hasNegativeScale`（`det < 0`）、`abmx`（`null` 或 `{ boneName, boneId, boneLocation, coordinateSpecific, scaleModifier, lengthModifier, positionModifier, rotationModifier }`）。
- **转 Maya 行向量矩阵公式（防符号双反转）**：设 `S = diag(-1, 1, 1)`，先做双侧相似变换 `M_rh = S * M_unity * S`（平移 `m03..m23` 乘 `100.0`），再转置为 Maya 行向量 `M_maya = M_rh^T`。满足 `det(M_maya) == det(M_unity)`，严禁单侧左乘 `S`。
- 顶层 `spaceAndScale.characterRootWorldMatrix` 导出角色根节点在 Unity 世界中的真实 `rootTr.localToWorldMatrix`。

### 3.2 `physics.json`（`chains[]` 与 `colliders[]` 新增）
- 链级新增：`enabled`（T-Pose 禁用前真值）、`exclusions[{boneId,boneName}]`、`endLength`、`endOffset[3]`、`freezeAxis`、`updateRate`、`sourceSlot`、`importance("primary"|"secondary"|"fine")`、`isFineStrand`；多服装槽不再重复导出基础主发/胸/臀链。
- 碰撞体新增：`boneName`、`directionName("X"|"Y"|"Z")`、`bound`、`boundName("Outside"|"Inside")`、`enabled`。

### 3.3 `materials.json`（`materials[]` 与 `texMeta[slot]` 新增）
- 材质新增：`alphaMode("opaque"|"cutout_soft"|"mask"|"blend")`、`overlayRole("sirome"|"hitomi"|"kage"|"noseline"|"eyeline"|"eyelash"|"mayuge"|"gageye"|"namida"|"")`、`textureSlots[]`、`alphaTextureSlots[]`；占位字段 `cull` / `doubleSided` / `alphaTestRef` / `lineWidth` 多别名填实；预留 `_BakedMainTex` 固定槽位名。
- `texMeta[slot]` 新增：`channelPacking`（`_AlphaMask`/`_AlphaTex` 固定 `"R_mask"`）、`alphaChannel("R"|"A"|"none")`、`hasAlphaChannel`、`hasNonOpaqueAlpha`、`minAlpha(0..255|null)`、`minMaskR(0..255|null)`；`alphaTextureSlots[]` 固定收纳所有 `hasNonOpaqueAlpha == true` 的槽位（含起效的 `R_mask` 与 A 通道透明图）。

### 3.4 `expressions.json`
- 导出期按 `(partId, closeShape, openShape)` 单 pattern 去重，并过滤跨组串前缀脏映射（如 `mouth` 中的 `eye_*` / `mayuge.*`），命中即记入 `fallback_ledger`。

---

## 四、统一 `fallback_ledger` 8 字段规范与错误码表

```json
{
  "code": "EXP_SKEL_ABMX_UNAVAILABLE",
  "severity": "info | warn | error",
  "stage": "exporter | importer | rig | expression | material",
  "target": "对象名/partId/boneName/cardPath",
  "message": "中文原因说明",
  "fallbackAction": "实际降级动作",
  "recoverable": true,
  "detail": {}
}
```

| 阶段 / 命名空间 | 标准错误码 | 级别 | 含义与降级策略 |
| :--- | :--- | :--- | :--- |
| 批量队列 (`EXP_CARD_*` / `EXP_EXPORT_*`) | `EXP_CARD_NOT_FOUND` / `EXP_CARD_LOAD_FAILED` | `error` | 卡片缺失或读卡失败 → 记入 `batch_report.json` 跳下一张 |
| | `EXP_CARD_SEX_MISMATCH_SKIPPED` | `warn` | Maker 跨性别卡无法热切 → 跳过并记账 |
| | `EXP_EXPORT_FAILED` | `error` | 读卡成功但导出过程异常 → 记入报告并清理内存继续下一张 |
| 骨架/ABMX (`EXP_SKEL_*`) | `EXP_SKEL_ABMX_UNAVAILABLE` / `EXP_SKEL_ABMX_READ_FAILED` | `info`/`warn` | 无 KKABMX 或单骨反射失败 → `abmx=null` |
| | `EXP_SKEL_NEGATIVE_SCALE_DETECTED` | `info` | 行列式 `< 0` 镜像件 → 标记 `isMirrored=true` |
| | `EXP_SKEL_MATRIX_SINGULAR` | `warn` | `\|det\| < 1e-8` 奇异矩阵 → 刚体法线阵回退 `Matrix4x4.identity` |
| 网格 (`EXP_MESH_*`) | `EXP_MESH_EMPTY_OR_NULL` / `EXP_MESH_BAKE_FAILED` | `warn`/`error` | 空网格或 `BakeMesh` 异常 → 跳过该部件并还原显隐 |
| | `EXP_MESH_SKIN_BONES_MISSING` / `EXP_MESH_NEGATIVE_SCALE_FLIPPED` | `warn`/`info` | 缺失影响骨填 `0` / 刚体负缩放已翻绕序 |
| 物理 (`EXP_PHYS_*`) | `EXP_PHYS_ROOT_MISSING` / `EXP_PHYS_EXCLUSION_UNRESOLVED` / `EXP_PHYS_COLLIDER_MISSING_BONE` | `warn`/`info` | 忽略空根骨、空排除引用与空碰撞体 |
| 表情 (`EXP_EXPR_*`) | `EXP_EXPR_FBS_MISSING` / `EXP_EXPR_BLENDSHAPE_UNREADABLE` | `warn` | 缺 FBS 写空表 / 跳过坏形态键 |
| | `EXP_EXPR_DUP_TARGET_DEDUPED` / `EXP_EXPR_CROSS_PREFIX_FILTERED` | `info`/`warn` | 导出期去重与跨组串前缀过滤汇总 |
| 材质 (`EXP_MAT_*`) | `EXP_MAT_ALPHA_SCAN_FAILED` | `info` | 像素扫描异常 → `hasNonOpaqueAlpha=false` |
| 表情专窗 (`EXPR_*`) | `EXPR_CORE_BS_MISSING` / `EXPR_MOD_BS_FALLBACK` / `EXPR_MOD_BS_ATTR_CAP` / `EXPR_DUP_TARGET_DEDUPED` / `EXPR_CROSS_PREFIX_FILTERED` / `EXPR_EYE_BROW_CLAMP_ACTIVE` / `EXPR_ADV_FACE_BONE_GUARD` | `info`/`warn` | Maya 表情专窗已落地同结构台账 |
| `EXP_HEEL_STILETTO_UNAVAILABLE` / `EXP_HEEL_STILETTO_READ_FAILED` | `info`/`warn` | 未装 `KK_Stiletto` 或反射失败 → 回退几何斜率估算 |
| `EXP_ACCSTATES_UNAVAILABLE` / `EXP_ACCSTATES_READ_FAILED` | `info`/`warn` | 未装 `KK_Accessory_States` 或反射失败 → `accessoryStates=[]` |
| 下游预留 | `IMP_*` / `RIG_*` / `MAT_*` | `info`/`warn`/`error` | 供导入器、绑定蒙皮与材质渲染按同一 8 字段结构追加 |
