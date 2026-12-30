using System;
using System.Collections;
using System.Collections.Generic;
using System.Globalization;
using System.Reflection;
using System.Text;
using UnityEngine;

namespace KK_MayaExporter
{
    public partial class KK_MayaExporterPlugin
    {
        // =====================================================================
        // v5.0.0 Schema Models, FallbackLedger, ABMX, Alpha Scanner & Summaries
        // Strict .NET 3.5 / C# 5 compatible (no $"", ?., nameof, out var, Tuple).
        // =====================================================================

        private class FallbackEntry
        {
            public string Code;
            public string Severity;
            public string Stage;
            public string Target;
            public string Message;
            public string FallbackAction;
            public bool Recoverable;
            public string DetailJson;
        }

        private class FallbackLedger
        {
            public const int MaxEntries = 256;
            private readonly List<FallbackEntry> _entries = new List<FallbackEntry>();
            private readonly HashSet<string> _dedupKeys = new HashSet<string>(StringComparer.Ordinal);

            public int Count { get { return _entries.Count; } }

            public void Add(string code, string severity, string target, string message, string fallbackAction, bool recoverable, string detailJson)
            {
                if (_entries.Count >= MaxEntries) return;
                string c = code ?? "EXP_UNKNOWN";
                string t = target ?? "";
                string dk = c + "|" + t;
                if (_dedupKeys.Contains(dk)) return;
                _dedupKeys.Add(dk);
                _entries.Add(new FallbackEntry
                {
                    Code = c,
                    Severity = string.IsNullOrEmpty(severity) ? "warn" : severity,
                    Stage = "exporter",
                    Target = t,
                    Message = message ?? "",
                    FallbackAction = fallbackAction ?? "",
                    Recoverable = recoverable,
                    DetailJson = string.IsNullOrEmpty(detailJson) ? "{}" : detailJson
                });
            }

            public string ToJsonArray(string indent)
            {
                if (_entries.Count == 0) return "[]";
                StringBuilder sb = new StringBuilder();
                sb.Append("[\n");
                for (int i = 0; i < _entries.Count; i++)
                {
                    FallbackEntry e = _entries[i];
                    sb.Append(indent).Append("  {\n");
                    sb.Append(indent).Append("    \"code\": \"").Append(EscapeJson(e.Code)).Append("\",\n");
                    sb.Append(indent).Append("    \"severity\": \"").Append(EscapeJson(e.Severity)).Append("\",\n");
                    sb.Append(indent).Append("    \"stage\": \"").Append(EscapeJson(e.Stage)).Append("\",\n");
                    sb.Append(indent).Append("    \"target\": \"").Append(EscapeJson(e.Target)).Append("\",\n");
                    sb.Append(indent).Append("    \"message\": \"").Append(EscapeJson(e.Message)).Append("\",\n");
                    sb.Append(indent).Append("    \"fallbackAction\": \"").Append(EscapeJson(e.FallbackAction)).Append("\",\n");
                    sb.Append(indent).Append("    \"recoverable\": ").Append(e.Recoverable ? "true" : "false").Append(",\n");
                    sb.Append(indent).Append("    \"detail\": ").Append(e.DetailJson).Append("\n");
                    sb.Append(indent).Append("  }");
                    if (i + 1 < _entries.Count) sb.Append(",");
                    sb.Append("\n");
                }
                sb.Append(indent).Append("]");
                return sb.ToString();
            }
        }

        private class SourceCardContext
        {
            public string CardPath = "";
            public string CardFileName = "";
            public string LoadedVia = "active_scene";
            public string BatchId = "";
        }

        private class SourceSlotMeta
        {
            public string Domain = "base_body"; // base_body | base_head | base_hair | clothes | accessory | prop
            public int SlotIndex = -1;
            public string SubSlot = "";
            public int HairSlotIndex = -1;      // -1 => null
            public bool IsMainHairSlot = false;
            public bool IsAccessorySlot = false;
            public string AttachSlotName = "";
            public int AccIndex = -1;           // -1 => null
            public bool IsHairLike = false;
            public string SemanticType = "";
        }

        private class NegativeScaleMeta
        {
            public bool IsMirrored = false;
            public Vector3 LossyScale = Vector3.one;
            public float WorldDeterminant = 1.0f;
            public bool WindingFlipped = false;
        }

        private class AbmxBoneModifierRecord
        {
            public string BoneName = "";
            public int BoneId = 0;
            public string BoneLocation = "";
            public bool CoordinateSpecific = false;
            public Vector3 ScaleModifier = Vector3.one;
            public float LengthModifier = 1.0f;
            public Vector3 PositionModifier = Vector3.zero;
            public Vector3 RotationModifier = Vector3.zero;
        }

        private struct TextureAlphaStats
        {
            public bool HasAlphaChannel;
            public string AlphaChannel; // "R" | "A" | "none"
            public int MinAlpha;        // -1 => null
            public int MinMaskR;        // -1 => null
            public bool HasNonOpaqueAlpha;
        }

        private class MaterialSummaryRecord
        {
            public int Index;
            public string Name = "";
            public string Shader = "";
            public bool Transparent = false;
            public string AlphaMode = "opaque";
            public string OverlayRole = "";
            public List<string> TextureSlots = new List<string>();
            public List<string> AlphaTextureSlots = new List<string>();
        }

        private class PhysicsColliderSummaryRecord
        {
            public int BoneId;
            public string BoneName = "";
            public Vector3 Center;
            public float Radius;
            public float Height;
            public int Direction;
            public string DirectionName = "X";
            public int Bound;
            public string BoundName = "Outside";
            public bool Enabled = true;
        }

        private class PhysicsChainSummaryRecord
        {
            public string Name = "";
            public string Type = "DynamicBone";
            public bool Enabled = true;
            public string Category = "clothes";
            public string OwnerScope = "clothes";
            public string Importance = "secondary";
            public bool IsFineStrand = false;
            public SourceSlotMeta SourceSlot = new SourceSlotMeta();
            public int RootBoneId;
            public string RootBoneName = "";
            public List<int> ExclusionBoneIds = new List<int>();
            public List<string> ExclusionBoneNames = new List<string>();
            public float Damping;
            public float Elasticity;
            public float Stiffness;
            public float Inert;
            public float Radius;
            public float EndLength;
            public Vector3 EndOffset;
            public string FreezeAxis = "None";
            public float UpdateRate = 60.0f;
            public Vector3 Gravity;
            public Vector3 Force;
            public List<PhysicsColliderSummaryRecord> Colliders = new List<PhysicsColliderSummaryRecord>();
        }

        private static string ResolveAssetClass(string category)
        {
            if (string.Equals(category, "Clothes", StringComparison.OrdinalIgnoreCase)) return "garment";
            if (string.Equals(category, "Accessory", StringComparison.OrdinalIgnoreCase)) return "accessory";
            if (string.Equals(category, "Prop", StringComparison.OrdinalIgnoreCase)) return "prop";
            return "character";
        }

        private static string ResolveHairSubSlot(int hairIndex)
        {
            if (hairIndex == 0) return "hair_back";
            if (hairIndex == 1) return "hair_front";
            if (hairIndex == 2) return "hair_side";
            if (hairIndex == 3) return "hair_ext";
            return "hair_other";
        }

        private static string FormatSourceSlotJson(SourceSlotMeta s)
        {
            if (s == null) s = new SourceSlotMeta();
            return string.Format(
                CultureInfo.InvariantCulture,
                "{{\"domain\":\"{0}\",\"slotIndex\":{1},\"subSlot\":\"{2}\",\"hairSlotIndex\":{3},\"isMainHairSlot\":{4},\"isAccessorySlot\":{5},\"attachSlotName\":\"{6}\",\"accIndex\":{7},\"isHairLike\":{8},\"semanticType\":\"{9}\"}}",
                EscapeJson(s.Domain),
                s.SlotIndex,
                EscapeJson(s.SubSlot),
                s.HairSlotIndex >= 0 ? s.HairSlotIndex.ToString(CultureInfo.InvariantCulture) : "null",
                s.IsMainHairSlot ? "true" : "false",
                s.IsAccessorySlot ? "true" : "false",
                EscapeJson(s.AttachSlotName),
                s.AccIndex >= 0 ? s.AccIndex.ToString(CultureInfo.InvariantCulture) : "null",
                s.IsHairLike ? "true" : "false",
                EscapeJson(s.SemanticType)
            );
        }

        private static float SafeFloat(float v, float fallback)
        {
            return (float.IsNaN(v) || float.IsInfinity(v)) ? fallback : v;
        }

        private static float SafeFloat(float v)
        {
            return (float.IsNaN(v) || float.IsInfinity(v)) ? 0.0f : v;
        }

        private static string FormatNegativeScaleJson(NegativeScaleMeta n)
        {
            if (n == null) n = new NegativeScaleMeta();
            return string.Format(
                CultureInfo.InvariantCulture,
                "{{\"isMirrored\":{0},\"lossyScale\":[{1:F6},{2:F6},{3:F6}],\"worldDeterminant\":{4:F6},\"windingFlipped\":{5}}}",
                n.IsMirrored ? "true" : "false",
                SafeFloat(n.LossyScale.x, 1.0f), SafeFloat(n.LossyScale.y, 1.0f), SafeFloat(n.LossyScale.z, 1.0f),
                SafeFloat(n.WorldDeterminant, 1.0f),
                n.WindingFlipped ? "true" : "false"
            );
        }

        private static float ComputeMatrix3x3Determinant(Matrix4x4 m)
        {
            return m.m00 * (m.m11 * m.m22 - m.m12 * m.m21)
                 - m.m01 * (m.m10 * m.m22 - m.m12 * m.m20)
                 + m.m02 * (m.m10 * m.m21 - m.m11 * m.m20);
        }

        private static NegativeScaleMeta ComputeNegativeScaleMeta(
            Transform tr, Matrix4x4 worldToRoot, bool windingFlipped, FallbackLedger ledger, string targetName)
        {
            NegativeScaleMeta meta = new NegativeScaleMeta();
            meta.WindingFlipped = windingFlipped;
            if (tr == null) return meta;
            try
            {
                Matrix4x4 m = worldToRoot * tr.localToWorldMatrix;
                float det = ComputeMatrix3x3Determinant(m);
                Vector3 ls = tr.lossyScale;
                meta.LossyScale = ls;
                meta.WorldDeterminant = det;
                meta.IsMirrored = (det < -1e-7f) || (ls.x * ls.y * ls.z < -1e-7f);
                if (Mathf.Abs(det) < 1e-8f && ledger != null)
                {
                    ledger.Add("EXP_SKEL_MATRIX_SINGULAR", "warn", targetName,
                        "检测到零缩放或奇异变换矩阵，法线矩阵已做安全回退", "identity_normal_fallback", true, "{}");
                }
                else if (meta.IsMirrored && ledger != null)
                {
                    ledger.Add("EXP_SKEL_NEGATIVE_SCALE_DETECTED", "info", targetName,
                        "检测到负缩放 (-1) 镜像变换，已记录镜像标记", "mark_negative_scale", true, "{}");
                }
            }
            catch { }
            return meta;
        }

        private static string FormatMatrix4x4RowMajorJson(Matrix4x4 m)
        {
            return string.Format(
                CultureInfo.InvariantCulture,
                "[{0:F6},{1:F6},{2:F6},{3:F6},{4:F6},{5:F6},{6:F6},{7:F6},{8:F6},{9:F6},{10:F6},{11:F6},{12:F6},{13:F6},{14:F6},{15:F6}]",
                SafeFloat(m.m00, 1.0f), SafeFloat(m.m01), SafeFloat(m.m02), SafeFloat(m.m03),
                SafeFloat(m.m10), SafeFloat(m.m11, 1.0f), SafeFloat(m.m12), SafeFloat(m.m13),
                SafeFloat(m.m20), SafeFloat(m.m21), SafeFloat(m.m22, 1.0f), SafeFloat(m.m23),
                SafeFloat(m.m30), SafeFloat(m.m31), SafeFloat(m.m32), SafeFloat(m.m33, 1.0f)
            );
        }

        private static string ClassifyMeshTopologyKind(ChaControl cha, Renderer rend, string category, Material[] mats)
        {
            if (rend == null) return "";
            string gn = (rend.gameObject.name ?? "").ToLowerInvariant();
            if (cha != null && rend == cha.rendBody) return "body";
            if (string.Equals(category, "Body", StringComparison.OrdinalIgnoreCase))
            {
                if (gn.Contains("o_body") && !gn.Contains("dankon")) return "body";
                return "";
            }
            if (string.Equals(category, "Head", StringComparison.OrdinalIgnoreCase))
            {
                if (gn.Contains("mayuge") || HasMatOrShaderHint(mats, "mayuge")) return "eyebrow_card";
                if (gn.Contains("eyeline") || gn.Contains("eyelash") || HasMatOrShaderHint(mats, "eyeline", "eyelash")) return "eyelash_card";
                if ((gn.Contains("hitomi") || HasMatOrShaderHint(mats, "toon_eye")) && !gn.Contains("sirome") && !HasMatOrShaderHint(mats, "toon_eyew")) return "iris_card";
                if ((cha != null && rend == cha.rendFace) || gn.Contains("o_face")) return "face_card";
            }
            return "";
        }

        private static bool HasMatOrShaderHint(Material[] mats, params string[] keys)
        {
            if (mats == null || keys == null) return false;
            for (int i = 0; i < mats.Length; i++)
            {
                Material m = mats[i];
                if (m == null) continue;
                string mn = (m.name ?? "").ToLowerInvariant();
                string sn = (m.shader != null && m.shader.name != null) ? m.shader.name.ToLowerInvariant() : "";
                for (int k = 0; k < keys.Length; k++)
                {
                    if (mn.Contains(keys[k]) || sn.Contains(keys[k])) return true;
                }
            }
            return false;
        }

        private static string ClassifyMaterialOverlayRole(Material mat)
        {
            if (mat == null) return "";
            string mn = (mat.name ?? "").ToLowerInvariant();
            string sn = (mat.shader != null && mat.shader.name != null) ? mat.shader.name.ToLowerInvariant() : "";
            string both = mn + " " + sn;
            if (both.Contains("namida")) return "namida";
            if (both.Contains("gageye")) return "gageye";
            if (both.Contains("mayuge")) return "mayuge";
            if (both.Contains("eyelash")) return "eyelash";
            if (both.Contains("eyeline")) return "eyeline";
            if (both.Contains("noseline") || both.Contains("toon_nose")) return "noseline";
            if (both.Contains("eyekage") || both.Contains("eye_kage") || mn.Contains("kage")) return "kage";
            if (both.Contains("sirome") || both.Contains("toon_eyew")) return "sirome";
            if (both.Contains("hitomi") || (sn.Contains("toon_eye") && !sn.Contains("toon_eyew"))) return "hitomi";
            return "";
        }

        private static string ResolveMaterialAlphaMode(bool isTransparent, string snLow, int blendMode, bool hasAlphaMaskSlot, float alphaTestRef)
        {
            if (!isTransparent) return "opaque";
            if (snLow.Contains("eyeline") || snLow.Contains("eyelash") || snLow.Contains("mayuge") || snLow.Contains("toon_nose"))
                return "cutout_soft";
            if (snLow.Contains("cutout") || blendMode == 1 ||
                (hasAlphaMaskSlot && !snLow.Contains("fade") && !snLow.Contains("transparent") &&
                 blendMode < 2 && alphaTestRef > 0f && !snLow.Contains("glasses") &&
                 !snLow.Contains("namida") && !snLow.Contains("toon_eye")))
                return "mask";
            return "blend";
        }

        private static TextureAlphaStats ScanTextureAlphaSafe(Texture2D copy, string propName, FallbackLedger ledger)
        {
            TextureAlphaStats st = new TextureAlphaStats();
            st.HasAlphaChannel = false;
            st.AlphaChannel = "none";
            st.MinAlpha = -1;
            st.MinMaskR = -1;
            st.HasNonOpaqueAlpha = false;
            if (copy == null) return st;

            try
            {
                Color32[] px = copy.GetPixels32();
                int minA = 255;
                int minR = 255;
                if (px != null && px.Length > 0)
                {
                    for (int i = 0; i < px.Length; i++)
                    {
                        if (px[i].a < minA) minA = px[i].a;
                        if (px[i].r < minR) minR = px[i].r;
                    }
                }
                st.HasAlphaChannel = true;
                st.MinAlpha = minA;
                if (propName == "_AlphaMask" || propName == "_AlphaTex")
                {
                    st.AlphaChannel = "R";
                    st.MinMaskR = minR;
                    st.HasNonOpaqueAlpha = (minR < 254);
                }
                else
                {
                    st.AlphaChannel = "A";
                    st.MinMaskR = -1;
                    st.HasNonOpaqueAlpha = (minA < 254);
                }
            }
            catch (Exception ex)
            {
                if (ledger != null)
                {
                    ledger.Add("EXP_MAT_ALPHA_SCAN_FAILED", "info", propName ?? "",
                        "贴图透明通道像素扫描失败: " + ex.Message, "default_alpha_false", true, "{}");
                }
            }
            return st;
        }

        private static List<AbmxBoneModifierRecord> ReadAbmxModifiersSafe(ChaControl cha, FallbackLedger ledger, out bool abmxPresent)
        {
            abmxPresent = false;
            List<AbmxBoneModifierRecord> list = new List<AbmxBoneModifierRecord>();
            if (cha == null) return list;

            try
            {
                Assembly abmxAsm = null;
                Assembly[] asms = AppDomain.CurrentDomain.GetAssemblies();
                for (int i = 0; i < asms.Length; i++)
                {
                    if (asms[i].GetName().Name == "KKABMX") { abmxAsm = asms[i]; break; }
                }
                if (abmxAsm == null)
                {
                    if (ledger != null)
                        ledger.Add("EXP_SKEL_ABMX_UNAVAILABLE", "info", "KKABMX",
                            "未检测到 KKABMX 插件，跳过 ABMX 骨骼缩放抓取", "abmx=null", true, "{}");
                    return list;
                }

                Type bcType = abmxAsm.GetType("KKABMX.Core.BoneController");
                if (bcType == null)
                {
                    if (ledger != null)
                        ledger.Add("EXP_SKEL_ABMX_UNAVAILABLE", "info", "KKABMX",
                            "未找到 KKABMX.Core.BoneController 类型", "abmx=null", true, "{}");
                    return list;
                }

                Component bc = cha.GetComponent(bcType);
                if (bc == null)
                {
                    if (ledger != null)
                        ledger.Add("EXP_SKEL_ABMX_UNAVAILABLE", "info", "KKABMX",
                            "当前角色未挂载 ABMX BoneController", "abmx=null", true, "{}");
                    return list;
                }

                abmxPresent = true;
                MethodInfo getAllMi = bcType.GetMethod("GetAllModifiers", Type.EmptyTypes);
                if (getAllMi == null) return list;
                IEnumerable mods = getAllMi.Invoke(bc, null) as IEnumerable;
                if (mods == null) return list;

                int coordIdx = (cha.fileStatus != null) ? cha.fileStatus.coordinateType : 0;
                ChaFileDefine.CoordinateType coordEnum = (ChaFileDefine.CoordinateType)coordIdx;

                foreach (object modObj in mods)
                {
                    if (modObj == null) continue;
                    try
                    {
                        Type mt = modObj.GetType();
                        string bName = GetMemberValue(mt, modObj, "BoneName") as string;
                        if (string.IsNullOrEmpty(bName)) continue;

                        Transform bTr = GetMemberValue(mt, modObj, "BoneTransform") as Transform;
                        object locObj = GetMemberValue(mt, modObj, "BoneLocation");
                        string bLoc = locObj != null ? locObj.ToString() : "";

                        bool isCoordSpec = false;
                        MethodInfo isSpecMi = mt.GetMethod("IsCoordinateSpecific", Type.EmptyTypes);
                        if (isSpecMi != null)
                        {
                            object sr = isSpecMi.Invoke(modObj, null);
                            if (sr is bool) isCoordSpec = (bool)sr;
                        }

                        MethodInfo getModMi = mt.GetMethod("GetModifier", new Type[] { typeof(ChaFileDefine.CoordinateType) });
                        if (getModMi == null) continue;
                        object dataObj = getModMi.Invoke(modObj, new object[] { coordEnum });
                        if (dataObj == null) continue;

                        Type dt = dataObj.GetType();
                        Vector3 scl = ReadVector3Field(dt, dataObj, "ScaleModifier", Vector3.one);
                        float lenMod = ReadFloatField(dt, dataObj, "LengthModifier", 1.0f);
                        Vector3 posMod = ReadVector3Field(dt, dataObj, "PositionModifier", Vector3.zero);
                        Vector3 rotMod = ReadVector3Field(dt, dataObj, "RotationModifier", Vector3.zero);

                        bool isNeutral = (scl - Vector3.one).sqrMagnitude < 1e-8f
                            && Mathf.Abs(lenMod - 1.0f) < 1e-6f
                            && posMod.sqrMagnitude < 1e-10f
                            && rotMod.sqrMagnitude < 1e-8f;
                        if (isNeutral) continue;

                        list.Add(new AbmxBoneModifierRecord
                        {
                            BoneName = bName,
                            BoneId = bTr != null ? bTr.GetInstanceID() : 0,
                            BoneLocation = bLoc,
                            CoordinateSpecific = isCoordSpec,
                            ScaleModifier = scl,
                            LengthModifier = lenMod,
                            PositionModifier = posMod,
                            RotationModifier = rotMod
                        });
                    }
                    catch (Exception exMod)
                    {
                        if (ledger != null)
                            ledger.Add("EXP_SKEL_ABMX_READ_FAILED", "warn", "ABMX_BoneModifier",
                                "读取单个 ABMX 骨骼修正失败: " + exMod.Message, "abmx=null", true, "{}");
                    }
                }
            }
            catch (Exception ex)
            {
                if (ledger != null)
                    ledger.Add("EXP_SKEL_ABMX_READ_FAILED", "warn", "KKABMX",
                        "读取 ABMX 控制器失败: " + ex.Message, "abmx=null", true, "{}");
            }
            return list;
        }

        private static Vector3 ReadVector3Field(Type t, object obj, string name, Vector3 defVal)
        {
            object v = GetMemberValue(t, obj, name);
            return (v is Vector3) ? (Vector3)v : defVal;
        }

        private static float ReadFloatField(Type t, object obj, string name, float defVal)
        {
            object v = GetMemberValue(t, obj, name);
            return (v is float) ? (float)v : defVal;
        }

        private static string FormatAbmxRecordJson(AbmxBoneModifierRecord r)
        {
            if (r == null) return "null";
            return string.Format(
                CultureInfo.InvariantCulture,
                "{{\"boneName\":\"{0}\",\"boneId\":{1},\"boneLocation\":\"{2}\",\"coordinateSpecific\":{3},\"scaleModifier\":[{4:F5},{5:F5},{6:F5}],\"lengthModifier\":{7:F5},\"positionModifier\":[{8:F5},{9:F5},{10:F5}],\"rotationModifier\":[{11:F5},{12:F5},{13:F5}]}}",
                EscapeJson(r.BoneName),
                r.BoneId,
                EscapeJson(r.BoneLocation),
                r.CoordinateSpecific ? "true" : "false",
                SafeFloat(r.ScaleModifier.x, 1.0f), SafeFloat(r.ScaleModifier.y, 1.0f), SafeFloat(r.ScaleModifier.z, 1.0f),
                SafeFloat(r.LengthModifier, 1.0f),
                SafeFloat(r.PositionModifier.x), SafeFloat(r.PositionModifier.y), SafeFloat(r.PositionModifier.z),
                SafeFloat(r.RotationModifier.x), SafeFloat(r.RotationModifier.y), SafeFloat(r.RotationModifier.z)
            );
        }

        private static string BuildSourceCardJson(SourceCardContext ctx)
        {
            if (ctx == null) ctx = new SourceCardContext();
            return string.Format(
                CultureInfo.InvariantCulture,
                "{{\"cardPath\":\"{0}\",\"cardFileName\":\"{1}\",\"loadedVia\":\"{2}\",\"batchId\":\"{3}\"}}",
                EscapeJson(ctx.CardPath),
                EscapeJson(ctx.CardFileName),
                EscapeJson(ctx.LoadedVia),
                EscapeJson(ctx.BatchId)
            );
        }

        private static string BuildSpaceAndScaleJson(
            Transform rootTr, bool abmxPresent,
            List<AbmxBoneModifierRecord> abmxMods, List<string> negPartIds, List<string> negBoneNames)
        {
            Matrix4x4 rootMat = rootTr != null ? rootTr.localToWorldMatrix : Matrix4x4.identity;
            Vector3 ls = rootTr != null ? rootTr.lossyScale : Vector3.one;

            List<string> modJsons = new List<string>();
            if (abmxMods != null)
            {
                for (int i = 0; i < abmxMods.Count; i++)
                    modJsons.Add(FormatAbmxRecordJson(abmxMods[i]));
            }

            return string.Format(
                CultureInfo.InvariantCulture,
                "{{\n    \"unitScaleToMayaCm\": 100.0,\n    \"matrixConvention\": \"unity_col_vector_row_major_meters\",\n    \"characterRootWorldMatrix\": {0},\n    \"characterLossyScale\": [{1:F6},{2:F6},{3:F6}],\n    \"abmxPresent\": {4},\n    \"abmxModifiedBoneCount\": {5},\n    \"abmxModifiers\": [{6}],\n    \"negativeScalePartIds\": [{7}],\n    \"negativeScaleBoneNames\": [{8}]\n  }}",
                FormatMatrix4x4RowMajorJson(rootMat),
                SafeFloat(ls.x, 1.0f), SafeFloat(ls.y, 1.0f), SafeFloat(ls.z, 1.0f),
                abmxPresent ? "true" : "false",
                modJsons.Count,
                string.Join(",", modJsons.ToArray()),
                JoinQuotedStrings(negPartIds),
                JoinQuotedStrings(negBoneNames)
            );
        }

        private static string BuildPhysicsSummaryJson(List<PhysicsChainSummaryRecord> chains)
        {
            int colTotal = 0;
            List<string> items = new List<string>();
            if (chains != null)
            {
                for (int i = 0; i < chains.Count; i++)
                {
                    PhysicsChainSummaryRecord c = chains[i];
                    colTotal += (c.Colliders != null ? c.Colliders.Count : 0);

                    List<string> exIdStrs = new List<string>();
                    for (int ei = 0; ei < c.ExclusionBoneIds.Count; ei++)
                        exIdStrs.Add(c.ExclusionBoneIds[ei].ToString(CultureInfo.InvariantCulture));

                    List<string> colJsons = new List<string>();
                    for (int ci = 0; ci < c.Colliders.Count; ci++)
                    {
                        PhysicsColliderSummaryRecord col = c.Colliders[ci];
                        colJsons.Add(string.Format(
                            CultureInfo.InvariantCulture,
                            "{{\"boneId\":{0},\"boneName\":\"{1}\",\"center\":[{2:F5},{3:F5},{4:F5}],\"radius\":{5:F5},\"height\":{6:F5},\"direction\":{7},\"directionName\":\"{8}\",\"bound\":{9},\"boundName\":\"{10}\",\"enabled\":{11}}}",
                            col.BoneId, EscapeJson(col.BoneName),
                            SafeFloat(col.Center.x), SafeFloat(col.Center.y), SafeFloat(col.Center.z),
                            SafeFloat(col.Radius), SafeFloat(col.Height), col.Direction, EscapeJson(col.DirectionName),
                            col.Bound, EscapeJson(col.BoundName), col.Enabled ? "true" : "false"
                        ));
                    }

                    items.Add(string.Format(
                        CultureInfo.InvariantCulture,
                        "{{\"name\":\"{0}\",\"type\":\"{1}\",\"enabled\":{2},\"category\":\"{3}\",\"ownerScope\":\"{4}\",\"importance\":\"{5}\",\"isFineStrand\":{6},\"sourceSlot\":{7},\"rootBoneId\":{8},\"rootBoneName\":\"{9}\",\"exclusionBoneIds\":[{10}],\"exclusionBoneNames\":[{11}],\"params\":{{\"damping\":{12:F4},\"elasticity\":{13:F4},\"stiffness\":{14:F4},\"inert\":{15:F4},\"radius\":{16:F4},\"endLength\":{17:F4},\"endOffset\":[{18:F4},{19:F4},{20:F4}],\"freezeAxis\":\"{21}\",\"updateRate\":{22:F2},\"gravity\":[{23:F4},{24:F4},{25:F4}],\"force\":[{26:F4},{27:F4},{28:F4}]}},\"colliders\":[{29}]}}",
                        EscapeJson(c.Name), EscapeJson(c.Type), c.Enabled ? "true" : "false",
                        EscapeJson(c.Category), EscapeJson(c.OwnerScope), EscapeJson(c.Importance),
                        c.IsFineStrand ? "true" : "false",
                        FormatSourceSlotJson(c.SourceSlot),
                        c.RootBoneId, EscapeJson(c.RootBoneName),
                        string.Join(",", exIdStrs.ToArray()),
                        JoinQuotedStrings(c.ExclusionBoneNames),
                        SafeFloat(c.Damping), SafeFloat(c.Elasticity), SafeFloat(c.Stiffness), SafeFloat(c.Inert), SafeFloat(c.Radius), SafeFloat(c.EndLength),
                        SafeFloat(c.EndOffset.x), SafeFloat(c.EndOffset.y), SafeFloat(c.EndOffset.z),
                        EscapeJson(c.FreezeAxis), SafeFloat(c.UpdateRate, 60.0f),
                        SafeFloat(c.Gravity.x), SafeFloat(c.Gravity.y), SafeFloat(c.Gravity.z),
                        SafeFloat(c.Force.x), SafeFloat(c.Force.y), SafeFloat(c.Force.z),
                        string.Join(",", colJsons.ToArray())
                    ));
                }
            }

            return string.Format(
                CultureInfo.InvariantCulture,
                "{{\"physicsFile\":\"physics.json\",\"chainCount\":{0},\"colliderCount\":{1},\"chains\":[{2}]}}",
                items.Count,
                colTotal,
                string.Join(",", items.ToArray())
            );
        }

        private static string BuildExpressionSummaryJson(ChaControl cha, List<ExportedPartInfo> baseParts)
        {
            bool eb = cha != null && cha.eyebrowCtrl != null && cha.eyebrowCtrl.FBSTarget != null && cha.eyebrowCtrl.FBSTarget.Length > 0;
            bool ey = cha != null && cha.eyesCtrl != null && cha.eyesCtrl.FBSTarget != null && cha.eyesCtrl.FBSTarget.Length > 0;
            bool mo = cha != null && cha.mouthCtrl != null && cha.mouthCtrl.FBSTarget != null && cha.mouthCtrl.FBSTarget.Length > 0;

            List<string> bsParts = new List<string>();
            if (baseParts != null)
            {
                for (int i = 0; i < baseParts.Count; i++)
                {
                    ExportedPartInfo p = baseParts[i];
                    if (p == null || p.BlendShapeNames == null || p.BlendShapeNames.Count == 0) continue;
                    bsParts.Add(string.Format(
                        CultureInfo.InvariantCulture,
                        "{{\"partId\":\"{0}\",\"meshName\":\"{1}\",\"blendShapeNames\":[{2}]}}",
                        EscapeJson(p.Id),
                        EscapeJson(p.Name),
                        JoinQuotedStrings(p.BlendShapeNames)
                    ));
                }
            }

            return string.Format(
                CultureInfo.InvariantCulture,
                "{{\"expressionsFile\":\"expressions.json\",\"fbsAvailable\":{{\"eyebrow\":{0},\"eyes\":{1},\"mouth\":{2}}},\"blendShapeParts\":[{3}]}}",
                eb ? "true" : "false",
                ey ? "true" : "false",
                mo ? "true" : "false",
                string.Join(",", bsParts.ToArray())
            );
        }

        private static string BuildMaterialSummaryJson(List<MaterialSummaryRecord> summaries)
        {
            List<string> items = new List<string>();
            if (summaries != null)
            {
                for (int i = 0; i < summaries.Count; i++)
                {
                    MaterialSummaryRecord m = summaries[i];
                    items.Add(string.Format(
                        CultureInfo.InvariantCulture,
                        "{{\"index\":{0},\"name\":\"{1}\",\"shader\":\"{2}\",\"transparent\":{3},\"alphaMode\":\"{4}\",\"overlayRole\":\"{5}\",\"textureSlots\":[{6}],\"alphaTextureSlots\":[{7}]}}",
                        m.Index,
                        EscapeJson(m.Name),
                        EscapeJson(m.Shader),
                        m.Transparent ? "true" : "false",
                        EscapeJson(m.AlphaMode),
                        EscapeJson(m.OverlayRole),
                        JoinQuotedStrings(m.TextureSlots),
                        JoinQuotedStrings(m.AlphaTextureSlots)
                    ));
                }
            }
            return string.Format(
                CultureInfo.InvariantCulture,
                "{{\"materialsFile\":\"materials.json\",\"materialCount\":{0},\"materials\":[{1}]}}",
                items.Count,
                string.Join(",", items.ToArray())
            );
        }

        private static string BuildIntimateMetaJson(ChaControl cha, BoneCollector boneCol, List<ExportedPartInfo> baseParts)
        {
            if (cha == null) return "null";
            bool hasVagBones = false;
            bool hasVagBS = false;
            bool hasMale = false;

            if (boneCol != null && boneCol.Records != null)
            {
                foreach (BoneRecord br in boneCol.Records.Values)
                {
                    if (br == null || string.IsNullOrEmpty(br.Name)) continue;
                    string nl = br.Name.ToLowerInvariant();
                    if (nl.Contains("cf_j_vagina") || nl.Contains("vagina_l") || nl.Contains("vagina_r") || nl.Contains("vagina_root"))
                        hasVagBones = true;
                    if (nl.Contains("cm_j_dan") || nl.Contains("cf_j_dan") || nl.Contains("dan_f"))
                        hasMale = true;
                }
            }

            if (baseParts != null)
            {
                for (int i = 0; i < baseParts.Count; i++)
                {
                    ExportedPartInfo p = baseParts[i];
                    if (p == null) continue;
                    string pn = (p.Name ?? "").ToLowerInvariant();
                    if (p.Active && (pn.Contains("dankon") || pn.Contains("o_dan") || pn.Contains("penis") || pn.Contains("tama")))
                        hasMale = true;
                    if (p.BlendShapeNames != null)
                    {
                        for (int b = 0; b < p.BlendShapeNames.Count; b++)
                        {
                            string bn = (p.BlendShapeNames[b] ?? "").ToLowerInvariant();
                            if (bn.Contains("vagina_open") || bn.Contains("vagina.open") || bn.Contains("kupa"))
                                hasVagBS = true;
                        }
                    }
                }
            }

            return string.Format(
                CultureInfo.InvariantCulture,
                "{{\"hasVaginaBones\":{0},\"hasVaginaOpenBS\":{1},\"hasMaleGenitals\":{2}}}",
                hasVagBones ? "true" : "false",
                hasVagBS ? "true" : "false",
                hasMale ? "true" : "false"
            );
        }

        private static bool IsCrossPrefixShape(string groupKey, string shapeName)
        {
            if (string.IsNullOrEmpty(shapeName)) return false;
            string s = shapeName.ToLowerInvariant();
            if (groupKey == "mouth")
                return s.StartsWith("eye_") || s.StartsWith("mayuge.") || s.StartsWith("mayuge_");
            if (groupKey == "eyes")
                return s.StartsWith("kuti_") || s.StartsWith("mayuge.") || s.StartsWith("mayuge_");
            if (groupKey == "eyebrow")
                return s.StartsWith("kuti_") || s.StartsWith("eye_face.") || s.StartsWith("eye_siro") || s.StartsWith("eye_line") || s.StartsWith("eye_na");
            return false;
        }

        private class HairSignatureRecord
        {
            public string Sig = "";
            public Vector3 Center = Vector3.zero;
            public bool HasCenter = false;
        }

        private static Vector3 ComputeVerticesBoundsCenter(Vector3[] verts, out bool hasCenter)
        {
            hasCenter = false;
            if (verts == null || verts.Length == 0) return Vector3.zero;
            Vector3 mn = verts[0];
            Vector3 mx = verts[0];
            for (int i = 1; i < verts.Length; i++)
            {
                Vector3 v = verts[i];
                if (v.x < mn.x) mn.x = v.x;
                if (v.y < mn.y) mn.y = v.y;
                if (v.z < mn.z) mn.z = v.z;
                if (v.x > mx.x) mx.x = v.x;
                if (v.y > mx.y) mx.y = v.y;
                if (v.z > mx.z) mx.z = v.z;
            }
            hasCenter = true;
            return (mn + mx) * 0.5f;
        }

        private static HairSignatureRecord BuildHairSignatureRecord(List<ExportedPartInfo> parts)
        {
            string sig = BuildHairPartsSignature(parts);
            if (string.IsNullOrEmpty(sig)) return null;
            Vector3 acc = Vector3.zero;
            int cnt = 0;
            for (int i = 0; i < parts.Count; i++)
            {
                ExportedPartInfo p = parts[i];
                if (p != null && p.HasBoundsCenter)
                {
                    acc += p.BoundsCenter;
                    cnt++;
                }
            }
            return new HairSignatureRecord
            {
                Sig = sig,
                Center = cnt > 0 ? (acc / (float)cnt) : Vector3.zero,
                HasCenter = cnt > 0
            };
        }

        private static bool IsDuplicateHairRecord(HairSignatureRecord cand, List<HairSignatureRecord> seen, float maxCenterDistMeters)
        {
            if (cand == null || string.IsNullOrEmpty(cand.Sig) || seen == null) return false;
            float tolSq = maxCenterDistMeters * maxCenterDistMeters;
            for (int i = 0; i < seen.Count; i++)
            {
                HairSignatureRecord ex = seen[i];
                if (ex == null || ex.Sig != cand.Sig) continue;
                if (cand.HasCenter && ex.HasCenter)
                {
                    if ((cand.Center - ex.Center).sqrMagnitude <= tolSq)
                        return true;
                }
                else
                {
                    return true;
                }
            }
            return false;
        }

        private static string BuildHairPartsSignature(List<ExportedPartInfo> parts)
        {
            if (parts == null || parts.Count == 0) return "";
            List<int> vCounts = new List<int>();
            int total = 0;
            for (int i = 0; i < parts.Count; i++)
            {
                ExportedPartInfo p = parts[i];
                if (p == null || p.VertexCount <= 0) continue;
                vCounts.Add(p.VertexCount);
                total += p.VertexCount;
            }
            if (total < 120 || vCounts.Count == 0) return "";
            vCounts.Sort();
            List<string> segs = new List<string>(vCounts.Count);
            for (int i = 0; i < vCounts.Count; i++) segs.Add(vCounts[i].ToString(CultureInfo.InvariantCulture));
            return total.ToString(CultureInfo.InvariantCulture) + ":" + string.Join("+", segs.ToArray());
        }

        private static string JoinIntArray(int[] arr)
        {
            if (arr == null || arr.Length == 0) return "";
            List<string> s = new List<string>(arr.Length);
            for (int i = 0; i < arr.Length; i++) s.Add(arr[i].ToString(CultureInfo.InvariantCulture));
            return string.Join(",", s.ToArray());
        }

        private static string JoinIntList(List<int> arr)
        {
            if (arr == null || arr.Count == 0) return "";
            List<string> s = new List<string>(arr.Count);
            for (int i = 0; i < arr.Count; i++) s.Add(arr[i].ToString(CultureInfo.InvariantCulture));
            return string.Join(",", s.ToArray());
        }

        // =====================================================================
        // v5.0.2: KK_Stiletto (Angles Only, NO Height) & KK_Accessory_States
        // =====================================================================

        private class HeelMetaRecord
        {
            public bool HasShoes = false;
            public string ShoeName = "";
            public bool IsHighHeel = false;
            public string Source = "none";
            public float HeelPitchDeg = 0f;
            public float ToeCounterDeg = 0f;
            public float StilettoAnkleDeg = 0f;
            public float StilettoLegDeg = 0f;
            public float SoleSlopeDeg = 0f;
            public float HeelDropCm = 0f;
            public float HeelMinY = 0f;
            public float ToeMinY = 0f;
        }

        private static string FormatHeelMetaJson(HeelMetaRecord r)
        {
            if (r == null) r = new HeelMetaRecord();
            return string.Format(
                CultureInfo.InvariantCulture,
                "{{\"hasShoes\":{0},\"shoeName\":\"{1}\",\"isHighHeel\":{2},\"source\":\"{3}\",\"heelPitchDeg\":{4:F2},\"toeCounterDeg\":{5:F2},\"stilettoAnkleDeg\":{6:F2},\"stilettoLegDeg\":{7:F2},\"soleSlopeDeg\":{8:F2},\"heelDropCm\":{9:F2},\"heelMinY\":{10:F2},\"toeMinY\":{11:F2}}}",
                r.HasShoes ? "true" : "false",
                EscapeJson(r.ShoeName ?? ""),
                r.IsHighHeel ? "true" : "false",
                EscapeJson(r.Source ?? "none"),
                SafeFloat(r.HeelPitchDeg),
                SafeFloat(r.ToeCounterDeg),
                SafeFloat(r.StilettoAnkleDeg),
                SafeFloat(r.StilettoLegDeg),
                SafeFloat(r.SoleSlopeDeg),
                SafeFloat(r.HeelDropCm),
                SafeFloat(r.HeelMinY),
                SafeFloat(r.ToeMinY)
            );
        }

        private static HeelMetaRecord ReadStilettoHeelMetaSafe(ChaControl cha, int slot, string shoeName, FallbackLedger ledger)
        {
            if (cha == null) return null;
            try
            {
                Assembly stAsm = null;
                Assembly[] asms = AppDomain.CurrentDomain.GetAssemblies();
                for (int i = 0; i < asms.Length; i++)
                {
                    string an = asms[i].GetName().Name;
                    if (string.Equals(an, "KK_Stiletto", StringComparison.OrdinalIgnoreCase))
                    {
                        stAsm = asms[i];
                        break;
                    }
                }
                if (stAsm == null)
                {
                    if (ledger != null)
                        ledger.Add("EXP_HEEL_STILETTO_UNAVAILABLE", "info", "KK_Stiletto",
                            "未检测到 KK_Stiletto 插件，高跟鞋回退几何斜率估算", "fallback_geometry_heel", true, "{}");
                    return null;
                }

                Type hiType = stAsm.GetType("Stiletto.HeelInfo");
                Type ctxType = stAsm.GetType("Stiletto.StilettoContext");
                string heelName = "";
                object heelInfoObj = null;

                if (hiType != null)
                {
                    heelInfoObj = cha.GetComponent(hiType);
                    if (heelInfoObj == null && ctxType != null)
                    {
                        IEnumerable infos = GetMemberValue(ctxType, null, "HeelInfos") as IEnumerable;
                        if (infos != null)
                        {
                            foreach (object item in infos)
                            {
                                if (item == null) continue;
                                ChaControl itemCha = GetMemberValue(hiType, item, "chaControl") as ChaControl;
                                if (itemCha == cha) { heelInfoObj = item; break; }
                            }
                        }
                    }
                    if (heelInfoObj != null)
                        heelName = (GetMemberValue(hiType, heelInfoObj, "heelName") as string) ?? "";
                }

                // Fallback: read shoe item name from infoClothes[7]/[8]
                if (string.IsNullOrEmpty(heelName) && cha.infoClothes != null)
                {
                    int[] shoeKinds = new int[] { 7, 8 };
                    for (int ki = 0; ki < shoeKinds.Length; ki++)
                    {
                        int k = shoeKinds[ki];
                        if (k < cha.infoClothes.Length && cha.infoClothes[k] != null)
                        {
                            string nm = cha.infoClothes[k].Name;
                            if (!string.IsNullOrEmpty(nm)) { heelName = nm; break; }
                        }
                    }
                }

                float ankleDeg = 0f;
                float legDeg = 0f;
                float toesDeg = 0f;
                bool gotStatic = false;

                // Prefer static CustomHeelProvider.Load(heelName) so Studio pose/CustomPose is NEVER mixed
                if (ctxType != null && !string.IsNullOrEmpty(heelName))
                {
                    object provider = GetMemberValue(ctxType, null, "CustomHeelProvider");
                    if (provider != null)
                    {
                        MethodInfo loadMi = provider.GetType().GetMethod("Load", new Type[] { typeof(string) });
                        if (loadMi != null)
                        {
                            object customHeel = loadMi.Invoke(provider, new object[] { heelName });
                            if (customHeel != null)
                            {
                                Type chType = customHeel.GetType();
                                ankleDeg = NormalizeSignedAngleDeg(ReadFloatField(chType, customHeel, "AnkleAngle", 0f));
                                legDeg = NormalizeSignedAngleDeg(ReadFloatField(chType, customHeel, "LegAngle", 0f));
                                toesDeg = NormalizeSignedAngleDeg(ReadFloatField(chType, customHeel, "ToesAngle", 0f));
                                gotStatic = true;
                            }
                        }
                    }
                }

                // Fallback: read static angles directly from HeelInfo (never read Height!)
                if (!gotStatic && heelInfoObj != null && hiType != null)
                {
                    ankleDeg = NormalizeSignedAngleDeg(ReadFloatField(hiType, heelInfoObj, "AnkleAngle", 0f));
                    legDeg = NormalizeSignedAngleDeg(ReadFloatField(hiType, heelInfoObj, "LegAngle", 0f));
                    toesDeg = NormalizeSignedAngleDeg(ReadFloatField(hiType, heelInfoObj, "ToesAngle", 0f));
                    gotStatic = true;
                }

                if (!gotStatic) return null;

                float pitchDeg = ankleDeg + legDeg;
                bool isHighHeel = (Mathf.Abs(pitchDeg) >= 1.0f || Mathf.Abs(toesDeg) >= 1.0f);
                if (!isHighHeel) return null;

                HeelMetaRecord rec = new HeelMetaRecord();
                rec.HasShoes = true;
                rec.ShoeName = !string.IsNullOrEmpty(heelName) ? heelName : (shoeName ?? "");
                rec.IsHighHeel = true;
                rec.Source = "stiletto";
                rec.HeelPitchDeg = pitchDeg;
                rec.ToeCounterDeg = toesDeg;
                rec.StilettoAnkleDeg = ankleDeg;
                rec.StilettoLegDeg = legDeg;
                return rec;
            }
            catch (Exception ex)
            {
                if (ledger != null)
                    ledger.Add("EXP_HEEL_STILETTO_READ_FAILED", "warn", "slot_" + slot.ToString(CultureInfo.InvariantCulture),
                        "KK_Stiletto 反射读取失败，回退几何估算: " + ex.Message, "fallback_geometry_heel", true, "{}");
                return null;
            }
        }

        private class AccessoryStateRuleRecord
        {
            public int AccIndex;
            public int Binding;
            public string BindingKind = "";
            public string GroupName = "";
            public bool ShowOn = true;
            public bool ShowHalf = true;
            public bool ShowOff = true;
            public bool[] ShowByKkState = new bool[] { true, true, true, true };
            public List<int[]> StatesRaw = new List<int[]>();
            public byte ShoeType;
            public bool Parented;
        }

        private static string MapAccStatesBindingKind(int binding)
        {
            switch (binding)
            {
                case 0: return "top";
                case 1: return "bot";
                case 2: return "bra";
                case 3: return "shorts";
                case 4: return "gloves";
                case 5: return "panst";
                case 6: return "socks";
                case 7: return "shoes_inner";
                case 8: return "shoes_outer";
                default: return binding >= 9 ? ("custom_" + binding.ToString(CultureInfo.InvariantCulture)) : "none";
            }
        }

        private static bool EvalAccStateShow(int kkState, List<int[]> ranges)
        {
            if (ranges == null || ranges.Count == 0) return true;
            for (int i = 0; i < ranges.Count; i++)
            {
                int[] r = ranges[i];
                if (r != null && r.Length >= 2 && kkState >= r[0] && kkState <= r[1])
                    return true;
            }
            return false;
        }

        private static List<AccessoryStateRuleRecord> ReadAccessoryStatesForSlotSafe(
            ChaControl cha, int slot, FallbackLedger ledger, out bool pluginPresent)
        {
            pluginPresent = false;
            List<AccessoryStateRuleRecord> rules = new List<AccessoryStateRuleRecord>();
            if (cha == null) return rules;

            try
            {
                Assembly accAsm = null;
                Assembly[] asms = AppDomain.CurrentDomain.GetAssemblies();
                for (int i = 0; i < asms.Length; i++)
                {
                    if (string.Equals(asms[i].GetName().Name, "KK_Accessory_States", StringComparison.OrdinalIgnoreCase))
                    {
                        accAsm = asms[i];
                        break;
                    }
                }
                if (accAsm == null)
                {
                    if (ledger != null)
                        ledger.Add("EXP_ACCSTATES_UNAVAILABLE", "info", "KK_Accessory_States",
                            "未检测到 KK_Accessory_States 插件，跳过饰品状态联动导出", "accessoryStates=[]", true, "{}");
                    return rules;
                }

                Type ceType = accAsm.GetType("Accessory_States.CharaEvent");
                if (ceType == null) return rules;
                Component ce = cha.GetComponent(ceType);
                if (ce == null) return rules;
                pluginPresent = true;

                object coordObj = null;
                IDictionary coordDict = GetMemberValue(ceType, ce, "Coordinate") as IDictionary;
                if (coordDict != null && coordDict.Contains(slot))
                    coordObj = coordDict[slot];
                if (coordObj == null && cha.fileStatus != null && cha.fileStatus.coordinateType == slot)
                    coordObj = GetMemberValue(ceType, ce, "NowCoordinate");
                if (coordObj == null) return rules;

                Type cdType = coordObj.GetType();
                IDictionary slotInfo = GetMemberValue(cdType, coordObj, "Slotinfo") as IDictionary;
                IDictionary namesDict = GetMemberValue(cdType, coordObj, "Names") as IDictionary;
                if (slotInfo == null || slotInfo.Count == 0) return rules;

                foreach (DictionaryEntry kv in slotInfo)
                {
                    int accIdx;
                    try { accIdx = Convert.ToInt32(kv.Key, CultureInfo.InvariantCulture); }
                    catch { continue; }
                    object sdObj = kv.Value;
                    if (sdObj == null) continue;
                    Type sdType = sdObj.GetType();

                    int binding = -1;
                    try { binding = Convert.ToInt32(GetMemberValue(sdType, sdObj, "Binding"), CultureInfo.InvariantCulture); }
                    catch { continue; }
                    if (binding < 0) continue;

                    List<int[]> ranges = new List<int[]>();
                    IEnumerable rawStates = GetMemberValue(sdType, sdObj, "States") as IEnumerable;
                    if (rawStates != null)
                    {
                        foreach (object rObj in rawStates)
                        {
                            int[] arr = rObj as int[];
                            if (arr != null && arr.Length >= 2)
                                ranges.Add(new int[] { arr[0], arr[1] });
                        }
                    }
                    if (ranges.Count == 0) continue;

                    string groupName = "";
                    if (binding >= 9 && namesDict != null && namesDict.Contains(binding))
                    {
                        object ndObj = namesDict[binding];
                        if (ndObj != null)
                            groupName = (GetMemberValue(ndObj.GetType(), ndObj, "Name") as string) ?? "";
                    }

                    byte shoeType = 0;
                    try { shoeType = Convert.ToByte(GetMemberValue(sdType, sdObj, "Shoetype"), CultureInfo.InvariantCulture); }
                    catch { }
                    bool parented = false;
                    try { parented = Convert.ToBoolean(GetMemberValue(sdType, sdObj, "Parented"), CultureInfo.InvariantCulture); }
                    catch { }

                    bool s0 = EvalAccStateShow(0, ranges);
                    bool s1 = EvalAccStateShow(1, ranges);
                    bool s2 = EvalAccStateShow(2, ranges);
                    bool s3 = EvalAccStateShow(3, ranges);

                    AccessoryStateRuleRecord rec = new AccessoryStateRuleRecord();
                    rec.AccIndex = accIdx;
                    rec.Binding = binding;
                    rec.BindingKind = MapAccStatesBindingKind(binding);
                    rec.GroupName = groupName;
                    rec.ShowOn = s0;
                    rec.ShowHalf = s1 || s2;
                    rec.ShowOff = s3;
                    rec.ShowByKkState = new bool[] { s0, s1, s2, s3 };
                    rec.StatesRaw = ranges;
                    rec.ShoeType = shoeType;
                    rec.Parented = parented;
                    rules.Add(rec);
                }
            }
            catch (Exception ex)
            {
                if (ledger != null)
                    ledger.Add("EXP_ACCSTATES_READ_FAILED", "warn", "slot_" + slot.ToString(CultureInfo.InvariantCulture),
                        "KK_Accessory_States 反射读取失败: " + ex.Message, "accessoryStates=[]", true, "{}");
            }
            return rules;
        }

        private static string FormatAccessoryStatesJsonArray(List<AccessoryStateRuleRecord> rules, string indent)
        {
            if (rules == null || rules.Count == 0) return "[]";
            StringBuilder sb = new StringBuilder();
            sb.Append("[\n");
            for (int i = 0; i < rules.Count; i++)
            {
                AccessoryStateRuleRecord r = rules[i];
                List<string> rawSegs = new List<string>(r.StatesRaw.Count);
                for (int j = 0; j < r.StatesRaw.Count; j++)
                {
                    int[] pair = r.StatesRaw[j];
                    rawSegs.Add("[" + pair[0].ToString(CultureInfo.InvariantCulture) + "," + pair[1].ToString(CultureInfo.InvariantCulture) + "]");
                }
                sb.Append(indent).Append("  {\n");
                sb.Append(indent).Append("    \"accIndex\": ").Append(r.AccIndex.ToString(CultureInfo.InvariantCulture)).Append(",\n");
                sb.Append(indent).Append("    \"binding\": ").Append(r.Binding.ToString(CultureInfo.InvariantCulture)).Append(",\n");
                sb.Append(indent).Append("    \"bindingKind\": \"").Append(EscapeJson(r.BindingKind)).Append("\",\n");
                sb.Append(indent).Append("    \"groupName\": \"").Append(EscapeJson(r.GroupName)).Append("\",\n");
                sb.Append(indent).Append("    \"showOn\": ").Append(r.ShowOn ? "true" : "false").Append(",\n");
                sb.Append(indent).Append("    \"showHalf\": ").Append(r.ShowHalf ? "true" : "false").Append(",\n");
                sb.Append(indent).Append("    \"showOff\": ").Append(r.ShowOff ? "true" : "false").Append(",\n");
                sb.Append(indent).Append("    \"showByKkState\": [")
                    .Append(r.ShowByKkState[0] ? "true" : "false").Append(",")
                    .Append(r.ShowByKkState[1] ? "true" : "false").Append(",")
                    .Append(r.ShowByKkState[2] ? "true" : "false").Append(",")
                    .Append(r.ShowByKkState[3] ? "true" : "false").Append("],\n");
                sb.Append(indent).Append("    \"statesRaw\": [").Append(string.Join(",", rawSegs.ToArray())).Append("],\n");
                sb.Append(indent).Append("    \"shoeType\": ").Append(r.ShoeType.ToString(CultureInfo.InvariantCulture)).Append(",\n");
                sb.Append(indent).Append("    \"parented\": ").Append(r.Parented ? "true" : "false").Append("\n");
                sb.Append(indent).Append("  }");
                if (i + 1 < rules.Count) sb.Append(",");
                sb.Append("\n");
            }
            sb.Append(indent).Append("]");
            return sb.ToString();
        }
    }
}
