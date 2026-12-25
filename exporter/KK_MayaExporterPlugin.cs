using System;
using System.Collections;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Net;
using System.Net.Sockets;
using System.Reflection;
using System.Text;
using System.Threading;
using BepInEx;
using BepInEx.Configuration;
using BepInEx.Logging;
using UnityEngine;

namespace KK_MayaExporter
{
    [BepInPlugin(GUID, PluginName, Version)]
    public class KK_MayaExporterPlugin : BaseUnityPlugin
    {
        public const string GUID = "com.local.kk.mayaexporter";
        public const string PluginName = "KK_MayaExporter";
        public const string Version = "3.6.0";

        private ConfigEntry<int> _bridgePort;
        private TcpListener _bridgeListener;
        private Thread _bridgeThread;
        private volatile bool _bridgeRunning;
        private readonly Queue<Action> _bridgeQueue = new Queue<Action>();
        private readonly object _bridgeLock = new object();
        private string _lastBridgeExportDir = "";
        private string _lastBridgeExportError = "";

        // v3.6 In-game Intimate Debug Controller
        private bool _intimateDebugEnabled = false;
        private float _dbgVaginaOpen = 0f;
        private float _dbgCanalOpen = 0f;
        private float _dbgLabiaL = 0f;
        private float _dbgLabiaR = 0f;
        private float _dbgAnusOpen = 0f;
        private float _dbgNipplePush = 0f;
        private ChaControl _dbgTargetChara = null;
        private readonly Dictionary<Transform, Vector3> _dbgRestPos = new Dictionary<Transform, Vector3>();
        private readonly Dictionary<Transform, Vector3> _dbgRestScale = new Dictionary<Transform, Vector3>();
        private readonly List<Transform> _dbgVagL = new List<Transform>();
        private readonly List<Transform> _dbgVagR = new List<Transform>();
        private Transform _dbgVagF, _dbgVagB, _dbgVagRoot, _dbgKokan, _dbgAna, _dbgNipL, _dbgNipR;
        private readonly List<SkinnedMeshRenderer> _dbgBodySmrs = new List<SkinnedMeshRenderer>();

        internal static ManualLogSource Log;

        private ConfigEntry<KeyboardShortcut> _toggleHotkey;
        private ConfigEntry<string> _exportRootDir;
        private ConfigEntry<bool> _autoTPose;
        private ConfigEntry<bool> _resetExpression;
        private ConfigEntry<bool> _exportBlendShapes;
        private ConfigEntry<bool> _exportHalfOff;
        private ConfigEntry<bool> _exportPhysics;
        private ConfigEntry<bool> _exportTextures;
        private ConfigEntry<bool> _showOnStart;

        private bool _uiVisible;
        private bool _isExporting;
        private Rect _winRect = new Rect(40, 80, 480, 600);
        private string _statusMsg = "就绪：Live Bridge 已启动 (F7 开关调试面板)。v3.6 支持游戏端隐私部位实时开合对比与一键穿脱。";
        private string _lastExportDir = "";
        private Vector2 _slotScrollPos;
        private Vector2 _logScrollPos;

        private List<ChaControl> _sceneCharas = new List<ChaControl>();
        private int _selectedCharaIdx = 0;
        private ChaControl _cachedChara;
        private bool[] _selectedSlots = new bool[7];
        private string[] _slotNames = new string[7];

        private static readonly string[] DefaultSlotNames = new string[]
        {
            "School01 (校服)",
            "School02 (放学)",
            "Gym (体育服)",
            "Swim (泳装)",
            "Club (社团)",
            "Plain (便服)",
            "Pajamas (睡衣)"
        };

        private static readonly string[] ClothesKindKeys = new string[]
        {
            "top", "bot", "bra", "shorts", "gloves", "panst", "socks", "shoes_inner", "shoes_outer"
        };

        private static readonly string[] CommonTextureProps = new string[]
        {
            "_MainTex", "_BaseMap", "_overtex1", "_overtex2", "_overtex3",
            "_LineMask", "_NormalMap", "_NormalMapDetail", "_BumpMap", "_DetailNormalMap",
            "_AlphaMask", "_ColorMask", "_DetailMainTex", "_DetailAlbedoMap", "_DetailMask", "_MaskTex",
            "_HairGloss", "_expression",
            "_Texture2", "_Texture3", "_Texture4", "_Texture5", "_Texture6", "_Texture7",
            "_OverTex1", "_OverTex2", "_OverTex3",
            "_EmissionMap", "_MetallicGlossMap", "_OcclusionMap"
        };

        private void Awake()
        {
            Log = Logger;
            _toggleHotkey = Config.Bind("General", "ToggleHotkey", new KeyboardShortcut(KeyCode.F7), "开关 Maya 导出面板快捷键 (默认 F7)");
            _exportRootDir = Config.Bind("General", "ExportRootDir", @"F:\KK\KKGAME\Export_Maya", "Maya 导出根目录");
            _autoTPose = Config.Bind("Export", "AutoTPose", true, "导出前自动恢复 T-Pose (保留体型)");
            _resetExpression = Config.Bind("Export", "ResetExpression", true, "导出前恢复默认表情并正视前方");
            _exportBlendShapes = Config.Bind("Export", "ExportBlendShapes", true, "导出形态键 (BlendShape) 完整顶点增量");
            _exportHalfOff = Config.Bind("Export", "ExportHalfOff", true, "导出服装半脱状态 (State=1)");
            _exportPhysics = Config.Bind("Export", "ExportPhysics", true, "导出 DynamicBone 飘带骨骼链与碰撞体");
            _exportTextures = Config.Bind("Export", "ExportTextures", true, "导出贴图 (PNG) 与材质参数");
            _showOnStart = Config.Bind("UI", "ShowOnStart", false, "启动时自动显示面板");
            _bridgePort = Config.Bind("LiveBridge", "Port", 17890, "Maya Live Bridge 本地监听端口");
            _uiVisible = _showOnStart.Value;
            StartBridgeServer();
        }

        private void OnDestroy()
        {
            StopBridgeServer();
        }

        private void Update()
        {
            lock (_bridgeLock)
            {
                while (_bridgeQueue.Count > 0)
                {
                    Action act = _bridgeQueue.Dequeue();
                    if (act != null)
                    {
                        try { act(); }
                        catch (Exception ex) { Log.LogWarning("[LiveBridge] MainThread action error: " + ex.Message); }
                    }
                }
            }
            if (_toggleHotkey.Value.IsDown())
            {
                _uiVisible = !_uiVisible;
                if (_uiVisible) RefreshActiveCharacter();
            }
        }

        private void OnGUI()
        {
            if (!_uiVisible) return;
            _winRect = GUI.Window(98766, _winRect, DrawWindow, PluginName + " v" + Version + " (KK -> Maya)");
        }

        private void DrawWindow(int id)
        {
            GUILayout.BeginVertical();
            int port = _bridgePort != null ? _bridgePort.Value : 17890;
            GUILayout.Label("Live Bridge 运行中: http://127.0.0.1:" + port + " — 请在 Maya 面板直接拉取");

            GUILayout.BeginHorizontal();
            string sexTag = (_cachedChara != null) ? (_cachedChara.sex == 0 ? " [男]" : " [女]") : "";
            string countTag = _sceneCharas.Count > 1
                ? string.Format(CultureInfo.InvariantCulture, " ({0}/{1})", _selectedCharaIdx + 1, _sceneCharas.Count)
                : "";
            string charLabel = _cachedChara != null ? (GetCharacterName(_cachedChara) + sexTag + countTag) : "(未检测到角色)";
            GUILayout.Label("当前角色: " + charLabel);
            GUI.enabled = !_isExporting;
            if (_sceneCharas.Count > 1)
            {
                if (GUILayout.Button("<", GUILayout.Width(26))) SwitchCharacter(-1);
                if (GUILayout.Button(">", GUILayout.Width(26))) SwitchCharacter(1);
            }
            if (GUILayout.Button("刷新角色", GUILayout.Width(72))) RefreshActiveCharacter();
            GUI.enabled = true;
            GUILayout.EndHorizontal();

            GUILayout.Space(4);
            GUILayout.BeginHorizontal();
            GUI.enabled = (!_isExporting && _cachedChara != null);
            if (GUILayout.Button("全穿 (On)")) _cachedChara.SetClothesStateAll(0);
            if (GUILayout.Button("半脱 (Half)")) _cachedChara.SetClothesStateAll(1);
            if (GUILayout.Button("仅脱下装"))
            {
                _cachedChara.SetClothesState(1, 3, false);
                _cachedChara.SetClothesState(3, 3, false);
                _cachedChara.SetClothesState(4, 3, false);
            }
            if (GUILayout.Button("全脱裸体")) _cachedChara.SetClothesStateAll(3);
            GUI.enabled = true;
            GUILayout.EndHorizontal();

            GUILayout.Space(6);
            bool newDbg = GUILayout.Toggle(_intimateDebugEnabled, " 启用游戏端隐私部位实时调试 (用于对比 Maya)");
            if (newDbg != _intimateDebugEnabled)
            {
                _intimateDebugEnabled = newDbg;
                if (!_intimateDebugEnabled) ResetIntimateDebug(false);
            }

            GUI.enabled = (_intimateDebugEnabled && !_isExporting && _cachedChara != null);
            _dbgVaginaOpen = DrawDbgSlider("私处整体开合 (VaginaOpen)", _dbgVaginaOpen, 0f, 1f);
            _dbgCanalOpen = DrawDbgSlider("内部通道扩张 (Tongdao_Kaihe)", _dbgCanalOpen, 0f, 1f);
            _dbgLabiaL = DrawDbgSlider("左侧拨开 (LabiaSpreadL)", _dbgLabiaL, 0f, 1f);
            _dbgLabiaR = DrawDbgSlider("右侧拨开 (LabiaSpreadR)", _dbgLabiaR, 0f, 1f);
            _dbgAnusOpen = DrawDbgSlider("后庭开合 (AnusOpen)", _dbgAnusOpen, 0f, 1f);
            _dbgNipplePush = DrawDbgSlider("乳头挺立/内收 (NipplePush)", _dbgNipplePush, -1f, 1f);
            if (GUILayout.Button("全部归零并恢复骨骼", GUILayout.Height(26))) ResetIntimateDebug(true);
            GUI.enabled = true;

            GUILayout.Space(6);
            GUILayout.Label("Live Bridge / 调试日志:");
            _logScrollPos = GUILayout.BeginScrollView(_logScrollPos, GUILayout.Height(110));
            GUILayout.TextArea(_statusMsg, GUILayout.ExpandHeight(true));
            GUILayout.EndScrollView();

            GUILayout.EndVertical();
            GUI.DragWindow();
        }

        private static float DrawDbgSlider(string label, float val, float minV, float maxV)
        {
            GUILayout.BeginHorizontal();
            GUILayout.Label(label + ": " + val.ToString("F2", CultureInfo.InvariantCulture), GUILayout.Width(240));
            float res = GUILayout.HorizontalSlider(val, minV, maxV);
            GUILayout.EndHorizontal();
            return res;
        }

        private void LateUpdate()
        {
            if (!_intimateDebugEnabled || _isExporting || _cachedChara == null) return;
            if (_dbgTargetChara != _cachedChara) CacheIntimateDebugBones(_cachedChara);

            float[] bell = new float[] { 0.45f, 0.85f, 1.0f, 0.85f, 0.45f };
            float effL = Mathf.Clamp01(_dbgVaginaOpen + _dbgLabiaL);
            float effR = Mathf.Clamp01(_dbgVaginaOpen + _dbgLabiaR);
            for (int i = 0; i < _dbgVagL.Count && i < 5; i++)
            {
                Transform t = _dbgVagL[i];
                if (t != null && _dbgRestPos.ContainsKey(t))
                    t.localPosition = _dbgRestPos[t] + new Vector3(-0.0155f * bell[i] * effL, 0.0045f * bell[i] * effL, 0f);
            }
            for (int i = 0; i < _dbgVagR.Count && i < 5; i++)
            {
                Transform t = _dbgVagR[i];
                if (t != null && _dbgRestPos.ContainsKey(t))
                    t.localPosition = _dbgRestPos[t] + new Vector3(0.0155f * bell[i] * effR, 0.0045f * bell[i] * effR, 0f);
            }
            if (_dbgVagF != null && _dbgRestPos.ContainsKey(_dbgVagF))
                _dbgVagF.localPosition = _dbgRestPos[_dbgVagF] + new Vector3(0f, 0.003f * _dbgVaginaOpen, 0.007f * _dbgVaginaOpen);
            if (_dbgVagB != null && _dbgRestPos.ContainsKey(_dbgVagB))
                _dbgVagB.localPosition = _dbgRestPos[_dbgVagB] + new Vector3(0f, 0.003f * _dbgVaginaOpen, -0.007f * _dbgVaginaOpen);

            float canalEff = Mathf.Clamp01(_dbgVaginaOpen + _dbgCanalOpen);
            if (_dbgKokan != null && _dbgRestScale.ContainsKey(_dbgKokan))
                _dbgKokan.localScale = Vector3.Scale(_dbgRestScale[_dbgKokan], new Vector3(1f + 0.65f * canalEff, 1f, 1f + 0.45f * canalEff));
            if (_dbgVagRoot != null && _dbgRestScale.ContainsKey(_dbgVagRoot))
                _dbgVagRoot.localScale = Vector3.Scale(_dbgRestScale[_dbgVagRoot], new Vector3(1f + 0.25f * canalEff, 1f, 1f + 0.20f * canalEff));
            if (_dbgAna != null && _dbgRestScale.ContainsKey(_dbgAna))
                _dbgAna.localScale = Vector3.Scale(_dbgRestScale[_dbgAna], new Vector3(1f + 0.85f * _dbgAnusOpen, 1f + 0.85f * _dbgAnusOpen, 1f + 0.45f * _dbgAnusOpen));
            if (_dbgNipL != null && _dbgRestPos.ContainsKey(_dbgNipL))
                _dbgNipL.localPosition = _dbgRestPos[_dbgNipL] + new Vector3(-0.003f * _dbgNipplePush, 0f, 0.008f * _dbgNipplePush);
            if (_dbgNipR != null && _dbgRestPos.ContainsKey(_dbgNipR))
                _dbgNipR.localPosition = _dbgRestPos[_dbgNipR] + new Vector3(0.003f * _dbgNipplePush, 0f, 0.008f * _dbgNipplePush);

            for (int s = 0; s < _dbgBodySmrs.Count; s++)
            {
                SkinnedMeshRenderer smr = _dbgBodySmrs[s];
                if (smr == null || smr.sharedMesh == null) continue;
                int bcnt = smr.sharedMesh.blendShapeCount;
                for (int b = 0; b < bcnt; b++)
                {
                    string bn = smr.sharedMesh.GetBlendShapeName(b).ToLowerInvariant();
                    if (bn.Contains("vagina_open") || bn.Contains("vagina.open") || bn.Contains("kupa"))
                        smr.SetBlendShapeWeight(b, canalEff * 100f);
                }
            }
        }

        private void CacheIntimateDebugBones(ChaControl cha)
        {
            ResetIntimateDebug(false);
            _dbgTargetChara = cha;
            if (cha == null || cha.objBodyBone == null) return;
            Transform[] trs = cha.objBodyBone.GetComponentsInChildren<Transform>(true);
            Dictionary<string, Transform> map = new Dictionary<string, Transform>();
            for (int i = 0; i < trs.Length; i++)
            {
                if (trs[i] != null && !map.ContainsKey(trs[i].name)) map[trs[i].name] = trs[i];
            }
            for (int i = 1; i <= 5; i++)
            {
                Transform tl = null;
                if (map.TryGetValue("cf_J_Vagina_L.00" + i, out tl) || map.TryGetValue("cf_J_Vagina_L_00" + i, out tl))
                {
                    _dbgVagL.Add(tl); _dbgRestPos[tl] = tl.localPosition;
                }
                Transform tr = null;
                if (map.TryGetValue("cf_J_Vagina_R.00" + i, out tr) || map.TryGetValue("cf_J_Vagina_R_00" + i, out tr))
                {
                    _dbgVagR.Add(tr); _dbgRestPos[tr] = tr.localPosition;
                }
            }
            if (map.TryGetValue("cf_J_Vagina_F", out _dbgVagF)) _dbgRestPos[_dbgVagF] = _dbgVagF.localPosition;
            if (map.TryGetValue("cf_J_Vagina_B", out _dbgVagB)) _dbgRestPos[_dbgVagB] = _dbgVagB.localPosition;
            if (map.TryGetValue("cf_J_Vagina_root", out _dbgVagRoot)) _dbgRestScale[_dbgVagRoot] = _dbgVagRoot.localScale;
            if (map.TryGetValue("cf_j_kokan", out _dbgKokan) || map.TryGetValue("cf_s_kokan", out _dbgKokan)) _dbgRestScale[_dbgKokan] = _dbgKokan.localScale;
            if (map.TryGetValue("cf_s_ana", out _dbgAna) || map.TryGetValue("cf_j_ana", out _dbgAna)) _dbgRestScale[_dbgAna] = _dbgAna.localScale;
            if (map.TryGetValue("cf_d_bnip01_L", out _dbgNipL)) _dbgRestPos[_dbgNipL] = _dbgNipL.localPosition;
            if (map.TryGetValue("cf_d_bnip01_R", out _dbgNipR)) _dbgRestPos[_dbgNipR] = _dbgNipR.localPosition;
            if (cha.objBody != null) _dbgBodySmrs.AddRange(cha.objBody.GetComponentsInChildren<SkinnedMeshRenderer>(true));
        }

        private void ResetIntimateDebug(bool zeroSliders)
        {
            foreach (KeyValuePair<Transform, Vector3> kv in _dbgRestPos)
                if (kv.Key != null) kv.Key.localPosition = kv.Value;
            foreach (KeyValuePair<Transform, Vector3> kv in _dbgRestScale)
                if (kv.Key != null) kv.Key.localScale = kv.Value;
            _dbgRestPos.Clear();
            _dbgRestScale.Clear();
            _dbgVagL.Clear();
            _dbgVagR.Clear();
            _dbgVagF = _dbgVagB = _dbgVagRoot = _dbgKokan = _dbgAna = _dbgNipL = _dbgNipR = null;
            _dbgBodySmrs.Clear();
            _dbgTargetChara = null;
            if (zeroSliders)
            {
                _dbgVaginaOpen = _dbgCanalOpen = _dbgLabiaL = _dbgLabiaR = _dbgAnusOpen = _dbgNipplePush = 0f;
            }
        }

        private void RefreshActiveCharacter()
        {
            _sceneCharas = FindAllActiveChaControls();
            if (_sceneCharas.Count == 0)
            {
                _cachedChara = null;
                _selectedCharaIdx = 0;
                SetStatus("未找到激活的角色 (ChaControl)，请先在 Maker 或 Studio 加载角色。");
                return;
            }
            if (_cachedChara != null)
            {
                int found = _sceneCharas.IndexOf(_cachedChara);
                _selectedCharaIdx = found >= 0 ? found : 0;
            }
            else
            {
                _selectedCharaIdx = 0;
            }
            SelectCharacterAtIndex(_selectedCharaIdx);
        }

        private void SwitchCharacter(int delta)
        {
            if (_sceneCharas.Count == 0) return;
            _selectedCharaIdx = (_selectedCharaIdx + delta + _sceneCharas.Count) % _sceneCharas.Count;
            SelectCharacterAtIndex(_selectedCharaIdx);
        }

        private void SelectCharacterAtIndex(int idx)
        {
            if (idx < 0 || idx >= _sceneCharas.Count) return;
            _selectedCharaIdx = idx;
            _cachedChara = _sceneCharas[idx];

            int slotCount = 7;
            if (_cachedChara.chaFile != null && _cachedChara.chaFile.coordinate != null && _cachedChara.chaFile.coordinate.Length > 0)
            {
                slotCount = _cachedChara.chaFile.coordinate.Length;
            }

            _selectedSlots = new bool[slotCount];
            _slotNames = new string[slotCount];
            int curSlot = _cachedChara.fileStatus != null ? _cachedChara.fileStatus.coordinateType : 0;
            for (int i = 0; i < slotCount; i++)
            {
                _slotNames[i] = ResolveSlotName(_cachedChara, i);
                _selectedSlots[i] = (i == curSlot);
            }
            List<AccessoryEntry> accs = CollectAllAccessories(_cachedChara);
            string sexLbl = _cachedChara.sex == 0 ? "男性" : "女性";
            SetStatus(string.Format(
                CultureInfo.InvariantCulture,
                "已选中角色 [{0}/{1}]: {2} ({3}，服装槽位: {4}，当前槽饰品: {5} 个)",
                _selectedCharaIdx + 1, _sceneCharas.Count, GetCharacterName(_cachedChara), sexLbl, slotCount, accs.Count
            ));
        }

        private void SelectOnlyCurrentSlot()
        {
            int cur = (_cachedChara != null && _cachedChara.fileStatus != null) ? _cachedChara.fileStatus.coordinateType : 0;
            for (int i = 0; i < _selectedSlots.Length; i++) _selectedSlots[i] = (i == cur);
        }

        private void SetAllSlots(bool val)
        {
            for (int i = 0; i < _selectedSlots.Length; i++) _selectedSlots[i] = val;
        }

        private void StartExport()
        {
            if (_isExporting) return;
            if (_cachedChara == null) RefreshActiveCharacter();
            if (_cachedChara == null)
            {
                SetStatus("未找到激活角色，无法导出。");
                return;
            }

            List<int> slotsToExport = new List<int>();
            for (int i = 0; i < _selectedSlots.Length; i++)
            {
                if (_selectedSlots[i]) slotsToExport.Add(i);
            }
            if (slotsToExport.Count == 0)
            {
                int cur = _cachedChara.fileStatus != null ? _cachedChara.fileStatus.coordinateType : 0;
                slotsToExport.Add(cur);
            }

            StartCoroutine(ExportRoutine(_cachedChara, slotsToExport));
        }

        // =====================================================================
        // State Snapshot & Restore
        // =====================================================================

        private class TransformSnapshot
        {
            public Transform Target;
            public Vector3 LocalPos;
            public Quaternion LocalRot;
            public Vector3 LocalScale;
        }

        private class CharacterSnapshot
        {
            public bool AnimEnabled;
            public bool NeckLookEnabled;
            public bool EyeLookEnabled;
            public bool ExpressionEnabled;
            public List<Behaviour> DisabledDynamicBones = new List<Behaviour>();
            public List<TransformSnapshot> Transforms = new List<TransformSnapshot>();

            public int CoordinateType;
            public byte[] ClothesState;
            public bool[] ShowAccessory;
            public int EyebrowPtn;
            public float EyebrowOpenMax;
            public int EyesPtn;
            public float EyesOpenMax;
            public bool EyesBlink;
            public bool EyesYure;
            public int MouthPtn;
            public float MouthOpenMax;
            public bool MouthFixed;
            public int EyesLookPtn;
            public int NeckLookPtn;
            public float HohoAkaRate;
            public byte TearsLv;
            public bool HideEyesHighlight;
        }

        private CharacterSnapshot CaptureSnapshot(ChaControl cha)
        {
            CharacterSnapshot snap = new CharacterSnapshot();
            if (cha.animBody != null) snap.AnimEnabled = cha.animBody.enabled;
            if (cha.neckLookCtrl != null) snap.NeckLookEnabled = cha.neckLookCtrl.enabled;
            if (cha.eyeLookCtrl != null) snap.EyeLookEnabled = cha.eyeLookCtrl.enabled;
            if (cha.expression != null) snap.ExpressionEnabled = cha.expression.enabled;

            Transform root = cha.objTop != null ? cha.objTop.transform : cha.transform;
            Transform[] allTrs = root.GetComponentsInChildren<Transform>(true);
            for (int i = 0; i < allTrs.Length; i++)
            {
                Transform t = allTrs[i];
                if (t == null) continue;
                snap.Transforms.Add(new TransformSnapshot
                {
                    Target = t,
                    LocalPos = t.localPosition,
                    LocalRot = t.localRotation,
                    LocalScale = t.localScale
                });
            }

            ChaFileStatus st = cha.fileStatus;
            if (st != null)
            {
                snap.CoordinateType = st.coordinateType;
                snap.ClothesState = st.clothesState != null ? (byte[])st.clothesState.Clone() : null;
                snap.ShowAccessory = st.showAccessory != null ? (bool[])st.showAccessory.Clone() : null;
                snap.EyebrowPtn = st.eyebrowPtn;
                snap.EyebrowOpenMax = st.eyebrowOpenMax;
                snap.EyesPtn = st.eyesPtn;
                snap.EyesOpenMax = st.eyesOpenMax;
                snap.EyesBlink = st.eyesBlink;
                snap.EyesYure = st.eyesYure;
                snap.MouthPtn = st.mouthPtn;
                snap.MouthOpenMax = st.mouthOpenMax;
                snap.MouthFixed = st.mouthFixed;
                snap.EyesLookPtn = st.eyesLookPtn;
                snap.NeckLookPtn = st.neckLookPtn;
                snap.HohoAkaRate = st.hohoAkaRate;
                snap.TearsLv = st.tearsLv;
                snap.HideEyesHighlight = st.hideEyesHighlight;
            }
            return snap;
        }

        private void DisableDynamicBones(ChaControl cha, CharacterSnapshot snap)
        {
            Transform root = cha.objTop != null ? cha.objTop.transform : cha.transform;
            MonoBehaviour[] mbs = root.GetComponentsInChildren<MonoBehaviour>(true);
            for (int i = 0; i < mbs.Length; i++)
            {
                MonoBehaviour mb = mbs[i];
                if (mb == null || !mb.enabled) continue;
                if (mb is DynamicBone || mb is DynamicBone_Ver01 || mb is DynamicBone_Ver02)
                {
                    mb.enabled = false;
                    if (!snap.DisabledDynamicBones.Contains(mb))
                        snap.DisabledDynamicBones.Add(mb);
                }
            }
        }

        private void ApplyDefaultExpression(ChaControl cha)
        {
            try
            {
                cha.ChangeEyesBlinkFlag(false);
                cha.ChangeEyesShaking(false);
                cha.ChangeEyebrowPtn(0, false);
                cha.ChangeEyebrowOpenMax(1f);
                cha.ChangeEyesPtn(0, false);
                cha.ChangeEyesOpenMax(1f);
                cha.ChangeMouthPtn(0, false);
                cha.ChangeMouthOpenMax(1f);
                cha.ChangeMouthFixed(false);
                cha.ChangeLookEyesPtn(0);
                cha.ChangeLookNeckPtn(0, 1f);
                cha.ChangeHohoAkaRate(0f);
                cha.tearsLv = 0;
            }
            catch (Exception ex)
            {
                Log.LogWarning("[KK_MayaExporter] ResetExpression warning: " + ex.Message);
            }
        }

        private void ApplyTPoseKeepBodyShape(ChaControl cha, CharacterSnapshot snap)
        {
            if (cha.animBody != null) cha.animBody.enabled = false;
            if (cha.neckLookCtrl != null) cha.neckLookCtrl.enabled = false;
            if (cha.eyeLookCtrl != null) cha.eyeLookCtrl.enabled = false;
            if (cha.expression != null) cha.expression.enabled = false;
            DisableDynamicBones(cha, snap);

            // Build bind-pose world rotation map from body & head SkinnedMeshRenderers
            Dictionary<Transform, Matrix4x4> bindMap = new Dictionary<Transform, Matrix4x4>();
            List<SkinnedMeshRenderer> refSmrs = new List<SkinnedMeshRenderer>();
            if (cha.rendBody is SkinnedMeshRenderer) refSmrs.Add((SkinnedMeshRenderer)cha.rendBody);
            if (cha.rendFace is SkinnedMeshRenderer) refSmrs.Add((SkinnedMeshRenderer)cha.rendFace);

            Transform rootTr = cha.objTop != null ? cha.objTop.transform : cha.transform;
            SkinnedMeshRenderer[] allSmrs = rootTr.GetComponentsInChildren<SkinnedMeshRenderer>(true);
            for (int i = 0; i < allSmrs.Length; i++)
            {
                if (allSmrs[i] != null && !refSmrs.Contains(allSmrs[i])) refSmrs.Add(allSmrs[i]);
            }

            for (int i = 0; i < refSmrs.Count; i++)
            {
                SkinnedMeshRenderer smr = refSmrs[i];
                if (smr == null || smr.sharedMesh == null || smr.bones == null) continue;
                Matrix4x4[] bps = smr.sharedMesh.bindposes;
                if (bps == null || bps.Length != smr.bones.Length) continue;
                for (int b = 0; b < smr.bones.Length; b++)
                {
                    Transform bone = smr.bones[b];
                    if (bone != null && !bindMap.ContainsKey(bone))
                    {
                        bindMap[bone] = bps[b];
                    }
                }
            }

            Quaternion charRot = rootTr.rotation;
            Transform bodyBoneRoot = cha.objBodyBone != null ? cha.objBodyBone.transform : rootTr;

            // Walk top-down so parent rotations are updated before children
            Queue<Transform> q = new Queue<Transform>();
            q.Enqueue(bodyBoneRoot);
            while (q.Count > 0)
            {
                Transform t = q.Dequeue();
                if (t == null) continue;

                string n = t.name;
                if (n == "cf_j_root" || n == "cm_j_root")
                {
                    t.localPosition = Vector3.zero;
                    t.localRotation = Quaternion.identity;
                }
                else if (n == "cf_j_hips" || n == "cm_j_hips")
                {
                    t.rotation = charRot;
                    if (bindMap.ContainsKey(t))
                    {
                        Matrix4x4 inv = bindMap[t].inverse;
                        Quaternion bindRot = ExtractRotation(inv);
                        t.rotation = charRot * bindRot;
                        // Keep hips centered on X/Z at bind standing Y
                        Vector3 lp = t.localPosition;
                        Vector3 bindPos = new Vector3(inv.m03, inv.m13, inv.m23);
                        if (Mathf.Abs(bindPos.y) > 0.05f)
                            t.localPosition = new Vector3(0f, bindPos.y, 0f);
                        else
                            t.localPosition = new Vector3(0f, lp.y, 0f);
                    }
                }
                else if (IsAnimationJointName(n))
                {
                    if (bindMap.ContainsKey(t))
                    {
                        Matrix4x4 inv = bindMap[t].inverse;
                        Quaternion bindRot = ExtractRotation(inv);
                        t.rotation = charRot * bindRot;
                    }
                    else
                    {
                        t.localRotation = Quaternion.identity;
                    }
                }

                for (int c = 0; c < t.childCount; c++)
                {
                    q.Enqueue(t.GetChild(c));
                }
            }

            // Re-apply Koikatsu body/face shape sliders (cf_s_* bones)
            try
            {
                cha.UpdateShapeBodyCalcForce();
                cha.UpdateShapeFace();
            }
            catch { }
        }

        // STRICT whitelist of humanoid animation pose joints to reset for T-Pose.
        // NEVER reset cf_J_Vagina_*, cf_j_kokan, cf_j_ana, cf_j_bust*, cf_j_siri*, cf_s_*, cf_d_*, cf_J_Eye*
        // or mod/uncensor bones (resetting those flips rest rotations and causes 50cm back mesh tearing!).
        private static readonly HashSet<string> HumanoidPoseJoints = BuildHumanoidWhitelist();

        private static HashSet<string> BuildHumanoidWhitelist()
        {
            HashSet<string> set = new HashSet<string>(StringComparer.Ordinal);
            string[] core = new string[]
            {
                "root", "hips", "waist01", "waist02",
                "spine01", "spine02", "spine03", "neck", "head",
                "shoulder_L", "arm00_L", "forearm01_L", "hand_L",
                "shoulder_R", "arm00_R", "forearm01_R", "hand_R",
                "thigh00_L", "leg01_L", "leg03_L", "foot_L", "toes_L",
                "thigh00_R", "leg01_R", "leg03_R", "foot_R", "toes_R"
            };
            string[] fingers = new string[] { "thumb", "index", "middle", "ring", "little" };
            string[] prefixes = new string[] { "cf_j_", "cm_j_" };
            for (int p = 0; p < prefixes.Length; p++)
            {
                for (int i = 0; i < core.Length; i++) set.Add(prefixes[p] + core[i]);
                for (int f = 0; f < fingers.Length; f++)
                {
                    for (int s = 1; s <= 4; s++)
                    {
                        set.Add(prefixes[p] + fingers[f] + "0" + s + "_L");
                        set.Add(prefixes[p] + fingers[f] + "0" + s + "_R");
                    }
                }
            }
            return set;
        }

        private static bool IsAnimationJointName(string name)
        {
            if (string.IsNullOrEmpty(name)) return false;
            return HumanoidPoseJoints.Contains(name);
        }

        private static Quaternion ExtractRotation(Matrix4x4 m)
        {
            Vector3 forward = new Vector3(m.m02, m.m12, m.m22);
            Vector3 upwards = new Vector3(m.m01, m.m11, m.m21);
            if (forward.sqrMagnitude < 1e-8f || upwards.sqrMagnitude < 1e-8f)
                return Quaternion.identity;
            return Quaternion.LookRotation(forward.normalized, upwards.normalized);
        }

        private IEnumerator RestoreSnapshot(ChaControl cha, CharacterSnapshot snap)
        {
            if (cha == null || snap == null) yield break;
            try
            {
                if (cha.fileStatus != null && cha.fileStatus.coordinateType != snap.CoordinateType)
                {
                    cha.ChangeCoordinateTypeAndReload((ChaFileDefine.CoordinateType)snap.CoordinateType, false);
                }
            }
            catch { }
            yield return null;

            try
            {
                if (snap.ClothesState != null)
                {
                    for (int k = 0; k < snap.ClothesState.Length; k++)
                    {
                        cha.SetClothesState(k, snap.ClothesState[k], false);
                    }
                }
                if (snap.ShowAccessory != null)
                {
                    for (int a = 0; a < snap.ShowAccessory.Length; a++)
                    {
                        cha.SetAccessoryState(a, snap.ShowAccessory[a]);
                    }
                }
                cha.ChangeEyebrowPtn(snap.EyebrowPtn, false);
                cha.ChangeEyebrowOpenMax(snap.EyebrowOpenMax);
                cha.ChangeEyesPtn(snap.EyesPtn, false);
                cha.ChangeEyesOpenMax(snap.EyesOpenMax);
                cha.ChangeEyesBlinkFlag(snap.EyesBlink);
                cha.ChangeEyesShaking(snap.EyesYure);
                cha.ChangeMouthPtn(snap.MouthPtn, false);
                cha.ChangeMouthOpenMax(snap.MouthOpenMax);
                cha.ChangeMouthFixed(snap.MouthFixed);
                cha.ChangeLookEyesPtn(snap.EyesLookPtn);
                cha.ChangeLookNeckPtn(snap.NeckLookPtn, 1f);
                cha.ChangeHohoAkaRate(snap.HohoAkaRate);
                cha.tearsLv = snap.TearsLv;
                cha.HideEyeHighlight(snap.HideEyesHighlight);
            }
            catch { }

            for (int i = 0; i < snap.Transforms.Count; i++)
            {
                TransformSnapshot ts = snap.Transforms[i];
                if (ts.Target == null) continue;
                ts.Target.localPosition = ts.LocalPos;
                ts.Target.localRotation = ts.LocalRot;
                ts.Target.localScale = ts.LocalScale;
            }

            for (int i = 0; i < snap.DisabledDynamicBones.Count; i++)
            {
                if (snap.DisabledDynamicBones[i] != null)
                    snap.DisabledDynamicBones[i].enabled = true;
            }
            if (cha.animBody != null) cha.animBody.enabled = snap.AnimEnabled;
            if (cha.neckLookCtrl != null) cha.neckLookCtrl.enabled = snap.NeckLookEnabled;
            if (cha.eyeLookCtrl != null) cha.eyeLookCtrl.enabled = snap.EyeLookEnabled;
            if (cha.expression != null) cha.expression.enabled = snap.ExpressionEnabled;
        }

        // =====================================================================
        // Main Export Coroutine
        // =====================================================================

        private class MaterialRegistry
        {
            public Dictionary<int, int> IdToIndex = new Dictionary<int, int>();
            public List<string> MaterialJsonList = new List<string>();
            public Dictionary<int, string> ExportedTexById = new Dictionary<int, string>();
            public HashSet<string> ExportedTexPaths = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            public string OutDir;
            public bool ExportTextures;
        }

        private class BoneRecord
        {
            public int Id;
            public int ParentId;
            public bool HasParent;
            public string Name;
            public Vector3 Pos;
            public Quaternion Rot;
        }

        private class BoneCollector
        {
            public Dictionary<int, BoneRecord> Records = new Dictionary<int, BoneRecord>();
            public Transform TopRoot;
            public Matrix4x4 WorldToChar;
            public Quaternion InvCharRot;

            public void AddBoneWithAncestors(Transform b)
            {
                Transform t = b;
                while (t != null)
                {
                    int id = t.GetInstanceID();
                    if (Records.ContainsKey(id)) break;

                    bool hasParent = (t != TopRoot && t.parent != null);
                    Records[id] = new BoneRecord
                    {
                        Id = id,
                        ParentId = hasParent ? t.parent.GetInstanceID() : 0,
                        HasParent = hasParent,
                        Name = t.name,
                        Pos = WorldToChar.MultiplyPoint3x4(t.position),
                        Rot = InvCharRot * t.rotation
                    };
                    if (!hasParent) break;
                    t = t.parent;
                }
            }

            public bool Contains(Transform t)
            {
                return t != null && Records.ContainsKey(t.GetInstanceID());
            }

            public void AddSmrBones(SkinnedMeshRenderer smr)
            {
                if (smr == null) return;
                if (smr.rootBone != null) AddBoneWithAncestors(smr.rootBone);
                if (smr.bones != null)
                {
                    for (int i = 0; i < smr.bones.Length; i++)
                    {
                        if (smr.bones[i] != null) AddBoneWithAncestors(smr.bones[i]);
                    }
                }
            }
        }

        private class ExportedPartInfo
        {
            public string Id;
            public string Name;
            public string Category;       // Body, Head, Hair, Clothes, Accessory
            public string SubCategory;    // e.g., top, bot, bra, hair_back, acc_00
            public int SlotIndex = -1;    // -1 for base parts, >=0 for outfit slot
            public int ClothesState = -1; // 0=on, 1=half, -1=n/a
            public string MeshFile;       // relative path to .kmesh
            public bool IsSkinned;
            public int AttachBoneId;
            public bool Active;
            public int VertexCount;
            public int BlendShapeCount;
            public List<string> BlendShapeNames = new List<string>();
            public GameObject SourceObject;
        }

        private IEnumerator ExportRoutine(ChaControl cha, List<int> slotsToExport)
        {
            return ExportRoutine(cha, slotsToExport, null);
        }

        private IEnumerator ExportRoutine(ChaControl cha, List<int> slotsToExport, ManualResetEvent doneSignal)
        {
            _isExporting = true;
            _lastBridgeExportError = "";
            ResetIntimateDebug(false);
            CharacterSnapshot snap = CaptureSnapshot(cha);
            string outDir = "";
            Exception exportError = null;

            string charName = GetCharacterName(cha);
            string safeName = SanitizeFileName(charName);
            string stamp = DateTime.Now.ToString("yyyyMMdd_HHmmss", CultureInfo.InvariantCulture);
            outDir = Path.Combine(_exportRootDir.Value, stamp + "_" + safeName);

            try
            {
                Directory.CreateDirectory(outDir);
                Directory.CreateDirectory(Path.Combine(outDir, "meshes"));
                Directory.CreateDirectory(Path.Combine(outDir, "textures"));

                SetStatus("1/6 准备角色姿态与表情...");
                if (_resetExpression.Value) ApplyDefaultExpression(cha);
                if (_autoTPose.Value) ApplyTPoseKeepBodyShape(cha, snap);
            }
            catch (Exception ex) { exportError = ex; }

            if (exportError == null)
            {
                yield return null;
                yield return new WaitForEndOfFrame();
            }

            Transform charRootTr = cha.objTop != null ? cha.objTop.transform : cha.transform;
            Matrix4x4 worldToChar = Matrix4x4.TRS(charRootTr.position, charRootTr.rotation, Vector3.one).inverse;
            Quaternion invCharRot = Quaternion.Inverse(charRootTr.rotation);

            MaterialRegistry matReg = new MaterialRegistry
            {
                OutDir = outDir,
                ExportTextures = _exportTextures.Value
            };

            BoneCollector boneCol = new BoneCollector
            {
                TopRoot = cha.objBodyBone != null ? cha.objBodyBone.transform : charRootTr,
                WorldToChar = worldToChar,
                InvCharRot = invCharRot
            };

            List<ExportedPartInfo> baseParts = new List<ExportedPartInfo>();
            Dictionary<GameObject, ExportedPartInfo> goToPartMap = new Dictionary<GameObject, ExportedPartInfo>();
            List<string> physicsJsonEntries = new List<string>();
            HashSet<int> exportedPhysicsRoots = new HashSet<int>();
            int meshCounter = 0;

            if (exportError == null)
            {
                // Strip clothes temporarily before exporting Base Parts so bare/nude body
                // (o_body_a + KK_UncensorSelector parts) is 100% active and unmasked.
                try
                {
                    SetStatus("2/6 脱衣准备完整裸体基础模型...");
                    cha.SetClothesStateAll(3);
                    if (_resetExpression.Value) ApplyDefaultExpression(cha);
                    if (_autoTPose.Value) ApplyTPoseKeepBodyShape(cha, snap);
                }
                catch (Exception ex) { exportError = ex; }

                if (exportError == null)
                {
                    yield return null;
                    yield return new WaitForEndOfFrame();
                }
            }

            if (exportError == null)
            {
                try
                {
                    // Seed all core body/head skeleton bones so HIK / ADV controllers always have full hierarchy
                    if (cha.objBodyBone != null)
                    {
                        Transform[] bodyBones = cha.objBodyBone.GetComponentsInChildren<Transform>(true);
                        for (int i = 0; i < bodyBones.Length; i++)
                        {
                            if (bodyBones[i] != null && IsCoreSkeletonTransform(bodyBones[i]))
                                boneCol.AddBoneWithAncestors(bodyBones[i]);
                        }
                    }

                    // 2/6 Base Parts: Body, Head, Hair + any uncensor/mod body renderers under objTop
                    SetStatus("2/6 导出基础裸体、头部、形态键与头发...");
                    List<KeyValuePair<string, GameObject>> baseRoots = new List<KeyValuePair<string, GameObject>>();
                    if (cha.objBody != null) baseRoots.Add(new KeyValuePair<string, GameObject>("Body", cha.objBody));
                    if (cha.objHead != null) baseRoots.Add(new KeyValuePair<string, GameObject>("Head", cha.objHead));
                    if (cha.objHair != null)
                    {
                        for (int h = 0; h < cha.objHair.Length; h++)
                        {
                            if (cha.objHair[h] != null)
                                baseRoots.Add(new KeyValuePair<string, GameObject>("Hair", cha.objHair[h]));
                        }
                    }

                    // Track clothes/accessory transforms (including MoreAccessories 20+ ca_slot*!) so base scan never grabs outfits
                    HashSet<Transform> outfitSubtrees = new HashSet<Transform>();
                    AddSubtreeTransforms(cha.objClothes, outfitSubtrees);
                    AddSubtreeTransforms(cha.objParts, outfitSubtrees);
                    AddSubtreeTransforms(cha.objAccessory, outfitSubtrees);
                    List<AccessoryEntry> initialAccs = CollectAllAccessories(cha);
                    for (int a = 0; a < initialAccs.Count; a++)
                    {
                        if (initialAccs[a].RootGo != null)
                            AddSingleSubtreeTransforms(initialAccs[a].RootGo, outfitSubtrees);
                    }

                    HashSet<Renderer> visitedBaseRenderers = new HashSet<Renderer>();
                    for (int r = 0; r < baseRoots.Count; r++)
                    {
                        string cat = baseRoots[r].Key;
                        GameObject rootGo = baseRoots[r].Value;
                        Renderer[] rends = rootGo.GetComponentsInChildren<Renderer>(true);
                        for (int i = 0; i < rends.Length; i++)
                        {
                            Renderer rend = rends[i];
                            if (rend == null || visitedBaseRenderers.Contains(rend)) continue;
                            if (ShouldSkipRenderer(rend)) continue;
                            // Keep inactive Head meshes (e.g. tears/tongue) AND inactive uncensor canal/inner meshes under Body,
                            // while skipping inactive male parts (e.g. o_dan on female) or hidden dummy meshes.
                            if (cat == "Body" && (!rend.enabled || !rend.gameObject.activeInHierarchy))
                            {
                                string rnLow = rend.gameObject.name.ToLowerInvariant();
                                bool isIntimateInner = rnLow.Contains("vagina") || rnLow.Contains("canal") || rnLow.Contains("kokan")
                                    || rnLow.Contains("inner") || rnLow.Contains("pussy") || rnLow.Contains("labia")
                                    || rnLow.Contains("clit") || rnLow.Contains("womb") || rnLow.Contains("anus");
                                if (!isIntimateInner) continue;
                            }
                            visitedBaseRenderers.Add(rend);

                            meshCounter++;
                            string partId = string.Format(CultureInfo.InvariantCulture, "base_{0:D3}_{1}", meshCounter, SanitizeFileName(rend.gameObject.name));
                            ExportedPartInfo info = ExportRenderer(
                                rend, partId, cat, cat.ToLowerInvariant(), -1, -1,
                                outDir, worldToChar, matReg, boneCol, _exportBlendShapes.Value
                            );
                            if (info != null)
                            {
                                baseParts.Add(info);
                                if (!goToPartMap.ContainsKey(rend.gameObject)) goToPartMap[rend.gameObject] = info;
                            }
                        }
                    }

                    // Fallback scan under objTop for any active uncensor / mod body / extra hair renderers
                    Renderer[] topRends = charRootTr.GetComponentsInChildren<Renderer>(true);
                    for (int i = 0; i < topRends.Length; i++)
                    {
                        Renderer rend = topRends[i];
                        if (rend == null || visitedBaseRenderers.Contains(rend)) continue;
                        if (outfitSubtrees.Contains(rend.transform)) continue;
                        if (!rend.enabled || !rend.gameObject.activeInHierarchy) continue;
                        if (ShouldSkipRenderer(rend)) continue;
                        visitedBaseRenderers.Add(rend);

                        meshCounter++;
                        string partId = string.Format(CultureInfo.InvariantCulture, "base_{0:D3}_{1}", meshCounter, SanitizeFileName(rend.gameObject.name));
                        ExportedPartInfo info = ExportRenderer(
                            rend, partId, "Body", "body_extra", -1, -1,
                            outDir, worldToChar, matReg, boneCol, _exportBlendShapes.Value
                        );
                        if (info != null)
                        {
                            baseParts.Add(info);
                            if (!goToPartMap.ContainsKey(rend.gameObject)) goToPartMap[rend.gameObject] = info;
                        }
                    }

                    // 3/6 Expression Presets
                    SetStatus("3/6 导出眉/眼/嘴表情预设表...");
                    string exprJson = BuildExpressionsJson(cha, goToPartMap);
                    File.WriteAllText(Path.Combine(outDir, "expressions.json"), exprJson, new UTF8Encoding(false));

                    // Collect base DynamicBones (hair, bust)
                    if (_exportPhysics.Value)
                    {
                        CollectDynamicBones(charRootTr, boneCol, exportedPhysicsRoots, physicsJsonEntries, -1);
                    }
                }
                catch (Exception ex) { exportError = ex; }
            }

            // 4/6 Outfit Slots (Clothes On/Half + Accessories + Body Alpha Mask)
            List<string> outfitSlotJsonEntries = new List<string>();
            for (int sIdx = 0; exportError == null && sIdx < slotsToExport.Count; sIdx++)
            {
                int slot = slotsToExport[sIdx];
                string slotName = ResolveSlotName(cha, slot);
                SetStatus(string.Format(CultureInfo.InvariantCulture, "4/6 导出服装槽位 ({0}/{1}): [{2}] {3}...", sIdx + 1, slotsToExport.Count, slot, slotName));

                bool switchedSlot = false;
                try
                {
                    if (cha.fileStatus != null && cha.fileStatus.coordinateType != slot)
                    {
                        cha.ChangeCoordinateTypeAndReload((ChaFileDefine.CoordinateType)slot, false);
                        switchedSlot = true;
                    }
                }
                catch (Exception ex) { exportError = ex; }

                if (exportError != null) break;
                if (switchedSlot)
                {
                    yield return null;
                    yield return null;
                }

                try
                {
                    cha.SetClothesStateAll(0);
                    if (_resetExpression.Value) ApplyDefaultExpression(cha);
                    if (_autoTPose.Value) ApplyTPoseKeepBodyShape(cha, snap);
                }
                catch (Exception ex) { exportError = ex; }

                if (exportError != null) break;
                yield return null;
                yield return new WaitForEndOfFrame();

                string bodyMaskRel = "";
                try
                {
                    Texture bodyMaskTex = GetBodyAlphaMask(cha);
                    if (_exportTextures.Value && bodyMaskTex != null)
                    {
                        bodyMaskRel = ExportTextureGeneric(bodyMaskTex, "_AlphaMask", "body_alpha_slot" + slot, outDir, matReg, true);
                    }
                }
                catch (Exception ex) { exportError = ex; }
                if (exportError != null) break;

                List<string> clothesKindsJson = new List<string>();
                for (int k = 0; exportError == null && k < ClothesKindKeys.Length; k++)
                {
                    bool hasClothes = false;
                    try { hasClothes = cha.IsClothes(k); }
                    catch (Exception ex) { exportError = ex; }
                    if (exportError != null || !hasClothes) continue;

                    string kindKey = ClothesKindKeys[k];

                    // State 0: On (Wearing)
                    try { cha.SetClothesState(k, 0, false); }
                    catch (Exception ex) { exportError = ex; }
                    if (exportError != null) break;
                    yield return null;

                    List<ExportedPartInfo> onParts = new List<ExportedPartInfo>();
                    try
                    {
                        onParts = ExportClothesKindRenderers(
                            cha, k, kindKey, slot, 0, outDir, worldToChar, matReg, boneCol, ref meshCounter
                        );
                    }
                    catch (Exception ex) { exportError = ex; }
                    if (exportError != null) break;

                    // State 1: Half-Off (if supported & enabled)
                    List<ExportedPartInfo> halfParts = new List<ExportedPartInfo>();
                    bool hasHalf = false;
                    bool canHalf = false;
                    try { canHalf = _exportHalfOff.Value && cha.IsClothesStateType(k, 1); }
                    catch { canHalf = false; }

                    if (canHalf)
                    {
                        try { cha.SetClothesState(k, 1, false); }
                        catch (Exception ex) { exportError = ex; }
                        if (exportError != null) break;
                        yield return null;

                        try
                        {
                            halfParts = ExportClothesKindRenderers(
                                cha, k, kindKey, slot, 1, outDir, worldToChar, matReg, boneCol, ref meshCounter
                            );
                            hasHalf = halfParts.Count > 0;
                            cha.SetClothesState(k, 0, false);
                        }
                        catch (Exception ex) { exportError = ex; }
                        if (exportError != null) break;
                        yield return null;
                    }

                    if (onParts.Count > 0 || halfParts.Count > 0)
                    {
                        clothesKindsJson.Add(string.Format(
                            CultureInfo.InvariantCulture,
                            "        \"{0}\": {{\n          \"hasHalf\": {1},\n          \"on\": [\n{2}\n          ],\n          \"half\": [\n{3}\n          ]\n        }}",
                            kindKey,
                            hasHalf ? "true" : "false",
                            string.Join(",\n", onParts.Select(p => PartInfoToJson(p, "            ")).ToArray()),
                            string.Join(",\n", halfParts.Select(p => PartInfoToJson(p, "            ")).ToArray())
                        ));
                    }
                }
                if (exportError != null) break;

                try
                {
                    // Export ALL Accessories for this slot (vanilla 0..19 + MoreAccessories 20..N!)
                    List<string> accJsonList = new List<string>();
                    List<AccessoryEntry> allAccs = CollectAllAccessories(cha);
                    for (int ai = 0; ai < allAccs.Count; ai++)
                    {
                        AccessoryEntry accEntry = allAccs[ai];
                        GameObject accGo = accEntry.RootGo;
                        if (accGo == null) continue;
                        int a = accEntry.Index;
                        bool accShown = accEntry.Visible;

                        Renderer[] accRends = accGo.GetComponentsInChildren<Renderer>(true);
                        List<ExportedPartInfo> accParts = new List<ExportedPartInfo>();
                        for (int r = 0; r < accRends.Length; r++)
                        {
                            Renderer rend = accRends[r];
                            if (rend == null || ShouldSkipRenderer(rend)) continue;
                            meshCounter++;
                            string partId = string.Format(CultureInfo.InvariantCulture, "s{0}_acc{1:D2}_{2:D3}_{3}", slot, a, meshCounter, SanitizeFileName(rend.gameObject.name));
                            ExportedPartInfo info = ExportRenderer(
                                rend, partId, "Accessory", "acc_" + a.ToString("D2", CultureInfo.InvariantCulture), slot, 0,
                                outDir, worldToChar, matReg, boneCol, _exportBlendShapes.Value
                            );
                            if (info != null) accParts.Add(info);
                        }

                        if (accParts.Count > 0)
                        {
                            string accDisplayName = !string.IsNullOrEmpty(accEntry.DisplayName) ? accEntry.DisplayName : accGo.name;
                            accJsonList.Add(string.Format(
                                CultureInfo.InvariantCulture,
                                "        {{\n          \"accIndex\": {0},\n          \"name\": \"{1}\",\n          \"defaultVisible\": {2},\n          \"parts\": [\n{3}\n          ]\n        }}",
                                a,
                                EscapeJson(accDisplayName),
                                accShown ? "true" : "false",
                                string.Join(",\n", accParts.Select(p => PartInfoToJson(p, "            ")).ToArray())
                            ));
                        }
                    }

                    if (_exportPhysics.Value)
                    {
                        CollectDynamicBones(charRootTr, boneCol, exportedPhysicsRoots, physicsJsonEntries, slot);
                    }

                    outfitSlotJsonEntries.Add(string.Format(
                        CultureInfo.InvariantCulture,
                        "    {{\n      \"slotIndex\": {0},\n      \"name\": \"{1}\",\n      \"bodyAlphaMask\": \"{2}\",\n      \"clothes\": {{\n{3}\n      }},\n      \"accessories\": [\n{4}\n      ]\n    }}",
                        slot,
                        EscapeJson(slotName),
                        EscapeJson(bodyMaskRel),
                        string.Join(",\n", clothesKindsJson.ToArray()),
                        string.Join(",\n", accJsonList.ToArray())
                    ));
                }
                catch (Exception ex) { exportError = ex; }
            }

            // 5/6 Write Skeleton, Materials, Physics, Manifest
            if (exportError == null)
            {
                try
                {
                    SetStatus("5/6 写入骨架、材质、物理与总清单...");

                    WriteSkeletonJson(boneCol, Path.Combine(outDir, "skeleton.json"));

                    string materialsJson = "{\n  \"materials\": [\n" + string.Join(",\n", matReg.MaterialJsonList.ToArray()) + "\n  ]\n}\n";
                    File.WriteAllText(Path.Combine(outDir, "materials.json"), materialsJson, new UTF8Encoding(false));

                    string physicsJson = "{\n  \"chains\": [\n" + string.Join(",\n", physicsJsonEntries.ToArray()) + "\n  ]\n}\n";
                    File.WriteAllText(Path.Combine(outDir, "physics.json"), physicsJson, new UTF8Encoding(false));

                    string manifestJson = string.Format(
                        CultureInfo.InvariantCulture,
                        "{{\n  \"format\": \"kk_maya_v2\",\n  \"exporter\": \"{0} v{1}\",\n  \"characterName\": \"{2}\",\n  \"sex\": \"{7}\",\n  \"exportedAt\": \"{3}\",\n  \"coordinateSpace\": \"unity_left_handed_y_up_meters\",\n  \"studioWorldTransform\": {{\"pos\":[{8},{9},{10}],\"rot\":[{11},{12},{13},{14}]}},\n  \"skeleton\": \"skeleton.json\",\n  \"materials\": \"materials.json\",\n  \"expressions\": \"expressions.json\",\n  \"physics\": \"physics.json\",\n  \"defaultSlotIndex\": {4},\n  \"baseParts\": [\n{5}\n  ],\n  \"outfits\": [\n{6}\n  ]\n}}\n",
                        EscapeJson(PluginName),
                        EscapeJson(Version),
                        EscapeJson(charName),
                        EscapeJson(DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss", CultureInfo.InvariantCulture)),
                        slotsToExport[0],
                        string.Join(",\n", baseParts.Select(p => PartInfoToJson(p, "    ")).ToArray()),
                        string.Join(",\n", outfitSlotJsonEntries.ToArray()),
                        cha.sex == 0 ? "male" : "female",
                        charRootTr.position.x.ToString("R", CultureInfo.InvariantCulture),
                        charRootTr.position.y.ToString("R", CultureInfo.InvariantCulture),
                        charRootTr.position.z.ToString("R", CultureInfo.InvariantCulture),
                        charRootTr.rotation.x.ToString("R", CultureInfo.InvariantCulture),
                        charRootTr.rotation.y.ToString("R", CultureInfo.InvariantCulture),
                        charRootTr.rotation.z.ToString("R", CultureInfo.InvariantCulture),
                        charRootTr.rotation.w.ToString("R", CultureInfo.InvariantCulture)
                    );
                    File.WriteAllText(Path.Combine(outDir, "kk_maya_manifest.json"), manifestJson, new UTF8Encoding(false));

                    _lastExportDir = outDir;
                    _lastBridgeExportDir = outDir;
                    SetStatus("6/6 导出完成，正在恢复角色原始状态...");
                }
                catch (Exception ex) { exportError = ex; }
            }

            if (exportError != null)
            {
                _lastBridgeExportError = exportError.Message;
                SetStatus("导出出错: " + exportError.Message + "\n" + exportError.StackTrace);
                Log.LogError("[KK_MayaExporter] Export failed: " + exportError);
            }

            // Always restore character to its pre-export pose, outfit, and expression
            yield return StartCoroutine(RestoreSnapshot(cha, snap));

            if (exportError == null && !string.IsNullOrEmpty(_lastExportDir))
            {
                SetStatus("导出成功！角色已恢复原状态。\n输出目录: " + _lastExportDir);
                Log.LogInfo("[KK_MayaExporter] Export completed: " + _lastExportDir);
            }
            _isExporting = false;
            if (doneSignal != null) doneSignal.Set();
        }

        private static Texture GetBodyAlphaMask(ChaControl cha)
        {
            if (cha == null) return null;
            try
            {
                if (cha.customMatBody != null && cha.customMatBody.HasProperty("_AlphaMask"))
                {
                    Texture t = cha.customMatBody.GetTexture("_AlphaMask");
                    if (t != null) return t;
                }
                PropertyInfo p = typeof(ChaControl).GetProperty("texBodyAlphaMask", BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic);
                if (p != null) return p.GetValue(cha, null) as Texture;
            }
            catch { }
            return null;
        }

        // =====================================================================
        // Renderer & Binary .kmesh Export
        // =====================================================================

        private List<ExportedPartInfo> ExportClothesKindRenderers(
            ChaControl cha, int kind, string kindKey, int slot, int state,
            string outDir, Matrix4x4 worldToChar, MaterialRegistry matReg, BoneCollector boneCol, ref int meshCounter)
        {
            List<ExportedPartInfo> list = new List<ExportedPartInfo>();
            List<GameObject> roots = new List<GameObject>();
            if (cha.objClothes != null && kind < cha.objClothes.Length && cha.objClothes[kind] != null)
                roots.Add(cha.objClothes[kind]);

            // Top clothes (kind == 0) may have sub-parts in objParts (sailor/jacket parts A/B/C)
            if (kind == 0 && cha.objParts != null)
            {
                for (int p = 0; p < cha.objParts.Length; p++)
                {
                    if (cha.objParts[p] != null) roots.Add(cha.objParts[p]);
                }
            }

            HashSet<Renderer> visited = new HashSet<Renderer>();
            for (int r = 0; r < roots.Count; r++)
            {
                Renderer[] rends = roots[r].GetComponentsInChildren<Renderer>(true);
                for (int i = 0; i < rends.Length; i++)
                {
                    Renderer rend = rends[i];
                    if (rend == null || visited.Contains(rend)) continue;
                    // For clothes states, only export renderers actually visible in this state
                    if (!rend.enabled || !rend.gameObject.activeInHierarchy) continue;
                    if (ShouldSkipRenderer(rend)) continue;
                    visited.Add(rend);

                    meshCounter++;
                    string partId = string.Format(
                        CultureInfo.InvariantCulture,
                        "s{0}_{1}_st{2}_{3:D3}_{4}",
                        slot, kindKey, state, meshCounter, SanitizeFileName(rend.gameObject.name)
                    );
                    ExportedPartInfo info = ExportRenderer(
                        rend, partId, "Clothes", kindKey, slot, state,
                        outDir, worldToChar, matReg, boneCol, _exportBlendShapes.Value
                    );
                    if (info != null) list.Add(info);
                }
            }
            return list;
        }

        private static void AddSubtreeTransforms(GameObject[] roots, HashSet<Transform> set)
        {
            if (roots == null) return;
            for (int i = 0; i < roots.Length; i++)
            {
                if (roots[i] == null) continue;
                AddSingleSubtreeTransforms(roots[i], set);
            }
        }

        private static void AddSingleSubtreeTransforms(GameObject root, HashSet<Transform> set)
        {
            if (root == null) return;
            Transform[] trs = root.GetComponentsInChildren<Transform>(true);
            for (int j = 0; j < trs.Length; j++)
            {
                if (trs[j] != null) set.Add(trs[j]);
            }
        }

        private static bool ShouldSkipRenderer(Renderer rend)
        {
            if (rend == null) return true;
            if (rend is ParticleSystemRenderer || rend is TrailRenderer || rend is LineRenderer) return true;
            string n = rend.gameObject.name.ToLowerInvariant();
            if (n.Contains("hit_") || n.Contains("collider") || n.Contains("o_simplebody") || n.Contains("o_moz")
                || n.Contains("shadowcast") || n.StartsWith("highlight_") || n.Contains("o_mask") || n == "o_mnpa")
                return true;

            Material[] mats = rend.sharedMaterials;
            if (mats != null && mats.Length > 0 && mats[0] != null && mats[0].shader != null)
            {
                string sn = mats[0].shader.name.ToLowerInvariant();
                if (sn.Contains("bonelyfans") || sn.Contains("shadowcast") || sn.Contains("alphamaskmultiply")
                    || sn.EndsWith("/mnpb") || sn.Contains("mosaic") || sn.Contains("censor"))
                    return true;
                // Only skip o_mnpb if it actually uses a mosaic/mnpb/hidden shader (preserve uncensor inner meshes!)
                if (n == "o_mnpb" && (sn.Contains("mnpb") || sn.Contains("moz") || sn.Contains("unlit")))
                    return true;
            }
            else if (n == "o_mnpb")
            {
                return true;
            }
            return false;
        }

        private ExportedPartInfo ExportRenderer(
            Renderer rend, string partId, string category, string subCategory, int slotIndex, int clothesState,
            string outDir, Matrix4x4 worldToChar, MaterialRegistry matReg, BoneCollector boneCol, bool exportBlendShapes)
        {
            SkinnedMeshRenderer smr = rend as SkinnedMeshRenderer;
            MeshFilter mf = rend.GetComponent<MeshFilter>();

            Mesh srcMesh = null;
            bool isSkinned = false;
            if (smr != null && smr.sharedMesh != null)
            {
                srcMesh = smr.sharedMesh;
                isSkinned = true;
            }
            else if (mf != null && mf.sharedMesh != null)
            {
                srcMesh = mf.sharedMesh;
                isSkinned = false;
            }
            if (srcMesh == null || srcMesh.vertexCount == 0) return null;

            string relMeshPath = "meshes/" + partId + ".kmesh";
            string fullMeshPath = Path.Combine(outDir, relMeshPath.Replace('/', Path.DirectorySeparatorChar));

            // Material indices for each submesh
            Material[] mats = rend.sharedMaterials;
            int subCount = srcMesh.subMeshCount;
            int[] subMatIndices = new int[subCount];
            for (int s = 0; s < subCount; s++)
            {
                Material m = (mats != null && s < mats.Length) ? mats[s] : null;
                subMatIndices[s] = RegisterMaterial(m, matReg);
            }

            Vector3[] verts;
            Vector3[] norms;
            Vector2[] uvs;
            int[][] subIndices = new int[subCount][];
            int[] boneIds = new int[0];
            BoneWeight[] weights = null;
            int attachBoneId = 0;

            List<string> bsNames = new List<string>();
            List<int[]> bsDeltaIndices = new List<int[]>();
            List<Vector3[]> bsDeltaVecs = new List<Vector3[]>();

            if (isSkinned)
            {
                boneCol.AddSmrBones(smr);

                // Record original active state before temporarily activating for BakeMesh
                bool origGoActive = smr.gameObject.activeSelf;
                bool origRendEnabled = smr.enabled;
                bool wasActiveInHierarchy = origRendEnabled && smr.gameObject.activeInHierarchy;

                // Unity 5.6 BakeMesh skips BlendShapes on inactive SMRs (e.g. o_tang, cf_O_namida_*),
                // so activate temporarily during base + BlendShape baking and restore immediately after.
                if (exportBlendShapes && srcMesh.blendShapeCount > 0 && !origGoActive)
                    smr.gameObject.SetActive(true);
                if (exportBlendShapes && srcMesh.blendShapeCount > 0 && !origRendEnabled)
                    smr.enabled = true;

                // Save and zero existing blendshape weights for clean base bake
                int bsCount = srcMesh.blendShapeCount;
                float[] prevWeights = new float[bsCount];
                for (int b = 0; b < bsCount; b++)
                {
                    prevWeights[b] = smr.GetBlendShapeWeight(b);
                    if (prevWeights[b] != 0f) smr.SetBlendShapeWeight(b, 0f);
                }

                // BakeMesh in Unity 5.6 includes Transform scale, so apply only position & rotation
                Matrix4x4 bakeToChar = worldToChar * Matrix4x4.TRS(smr.transform.position, smr.transform.rotation, Vector3.one);

                Mesh bakedBase = new Mesh();
                smr.BakeMesh(bakedBase);

                Vector3[] rawVerts = bakedBase.vertices;
                Vector3[] rawNorms = bakedBase.normals;
                uvs = bakedBase.uv;
                if (uvs == null || uvs.Length != rawVerts.Length) uvs = srcMesh.uv;

                verts = new Vector3[rawVerts.Length];
                for (int i = 0; i < rawVerts.Length; i++)
                    verts[i] = bakeToChar.MultiplyPoint3x4(rawVerts[i]);

                if (rawNorms != null && rawNorms.Length == rawVerts.Length)
                {
                    norms = new Vector3[rawNorms.Length];
                    for (int i = 0; i < rawNorms.Length; i++)
                        norms[i] = bakeToChar.MultiplyVector(rawNorms[i]).normalized;
                }
                else
                {
                    norms = new Vector3[0];
                }

                for (int s = 0; s < subCount; s++)
                    subIndices[s] = srcMesh.GetTriangles(s);

                Transform[] bones = smr.bones;
                if (bones != null && bones.Length > 0)
                {
                    boneIds = new int[bones.Length];
                    for (int b = 0; b < bones.Length; b++)
                        boneIds[b] = bones[b] != null ? bones[b].GetInstanceID() : 0;
                    weights = srcMesh.boneWeights;
                }
                else
                {
                    Transform anc = FindAttachBone(rend.transform, boneCol);
                    attachBoneId = anc != null ? anc.GetInstanceID() : 0;
                }

                // Extract sparse BlendShape vertex deltas using BakeMesh difference
                if (exportBlendShapes && bsCount > 0)
                {
                    Mesh bakedTarget = new Mesh();
                    for (int b = 0; b < bsCount; b++)
                    {
                        string bsName = srcMesh.GetBlendShapeName(b);
                        smr.SetBlendShapeWeight(b, 100f);
                        smr.BakeMesh(bakedTarget);
                        smr.SetBlendShapeWeight(b, 0f);

                        Vector3[] tVerts = bakedTarget.vertices;
                        List<int> dIdx = new List<int>();
                        List<Vector3> dVec = new List<Vector3>();
                        if (tVerts != null && tVerts.Length == rawVerts.Length)
                        {
                            for (int v = 0; v < rawVerts.Length; v++)
                            {
                                Vector3 rawDelta = tVerts[v] - rawVerts[v];
                                if (rawDelta.sqrMagnitude > 1e-10f)
                                {
                                    Vector3 charDelta = bakeToChar.MultiplyVector(rawDelta);
                                    if (charDelta.sqrMagnitude > 1e-10f)
                                    {
                                        dIdx.Add(v);
                                        dVec.Add(charDelta);
                                    }
                                }
                            }
                        }
                        bsNames.Add(bsName);
                        bsDeltaIndices.Add(dIdx.ToArray());
                        bsDeltaVecs.Add(dVec.ToArray());
                    }
                    UnityEngine.Object.Destroy(bakedTarget);
                }

                UnityEngine.Object.Destroy(bakedBase);

                // Restore blendshape weights and original active state
                for (int b = 0; b < bsCount; b++)
                {
                    if (prevWeights[b] != 0f) smr.SetBlendShapeWeight(b, prevWeights[b]);
                }
                if (smr.enabled != origRendEnabled) smr.enabled = origRendEnabled;
                if (smr.gameObject.activeSelf != origGoActive) smr.gameObject.SetActive(origGoActive);

                // Extract secondary UV channels (uv2=nipples, uv3=underhair/pubic, uv4=extra) directly from srcMesh
                List<KeyValuePair<int, Vector2[]>> extraUvs = CollectExtraUVs(srcMesh, verts.Length);

                // Preserve original active flag for manifest
                WriteBinaryKMesh(
                    fullMeshPath, verts, norms, uvs, subMatIndices, subIndices,
                    boneIds, weights, bsNames, bsDeltaIndices, bsDeltaVecs, extraUvs
                );
                return new ExportedPartInfo
                {
                    Id = partId,
                    Name = rend.gameObject.name,
                    Category = category,
                    SubCategory = subCategory,
                    SlotIndex = slotIndex,
                    ClothesState = clothesState,
                    MeshFile = relMeshPath,
                    IsSkinned = boneIds.Length > 0 && weights != null && weights.Length == verts.Length,
                    AttachBoneId = attachBoneId,
                    Active = wasActiveInHierarchy,
                    VertexCount = verts.Length,
                    BlendShapeCount = bsNames.Count,
                    BlendShapeNames = bsNames,
                    SourceObject = rend.gameObject
                };
            }
            else
            {
                // Rigid MeshRenderer (accessories / hair ornaments)
                Matrix4x4 objToChar = worldToChar * rend.transform.localToWorldMatrix;
                Vector3[] rawVerts = srcMesh.vertices;
                Vector3[] rawNorms = srcMesh.normals;
                uvs = srcMesh.uv;

                verts = new Vector3[rawVerts.Length];
                for (int i = 0; i < rawVerts.Length; i++)
                    verts[i] = objToChar.MultiplyPoint3x4(rawVerts[i]);

                if (rawNorms != null && rawNorms.Length == rawVerts.Length)
                {
                    norms = new Vector3[rawNorms.Length];
                    for (int i = 0; i < rawNorms.Length; i++)
                        norms[i] = objToChar.MultiplyVector(rawNorms[i]).normalized;
                }
                else
                {
                    norms = new Vector3[0];
                }

                for (int s = 0; s < subCount; s++)
                    subIndices[s] = srcMesh.GetTriangles(s);

                Transform anc = FindAttachBone(rend.transform, boneCol);
                if (anc != null)
                {
                    boneCol.AddBoneWithAncestors(anc);
                    attachBoneId = anc.GetInstanceID();
                }
            }

            List<KeyValuePair<int, Vector2[]>> rigidExtraUvs = CollectExtraUVs(srcMesh, verts.Length);
            WriteBinaryKMesh(
                fullMeshPath, verts, norms, uvs, subMatIndices, subIndices,
                boneIds, weights, bsNames, bsDeltaIndices, bsDeltaVecs, rigidExtraUvs
            );

            ExportedPartInfo info = new ExportedPartInfo
            {
                Id = partId,
                Name = rend.gameObject.name,
                Category = category,
                SubCategory = subCategory,
                SlotIndex = slotIndex,
                ClothesState = clothesState,
                MeshFile = relMeshPath,
                IsSkinned = isSkinned && boneIds.Length > 0 && weights != null && weights.Length == verts.Length,
                AttachBoneId = attachBoneId,
                Active = rend.enabled && rend.gameObject.activeInHierarchy,
                VertexCount = verts.Length,
                BlendShapeCount = bsNames.Count,
                BlendShapeNames = bsNames,
                SourceObject = rend.gameObject
            };
            return info;
        }

        private static Transform FindAttachBone(Transform t, BoneCollector boneCol)
        {
            Transform cur = t != null ? t.parent : null;
            while (cur != null)
            {
                if (boneCol.Contains(cur) || IsCoreSkeletonTransform(cur))
                    return cur;
                cur = cur.parent;
            }
            return t != null ? t.parent : null;
        }

        private static List<KeyValuePair<int, Vector2[]>> CollectExtraUVs(Mesh srcMesh, int expectedVerts)
        {
            List<KeyValuePair<int, Vector2[]>> list = new List<KeyValuePair<int, Vector2[]>>();
            if (srcMesh == null || expectedVerts <= 0) return list;
            Vector2[] u2 = srcMesh.uv2;
            if (u2 != null && u2.Length == expectedVerts) list.Add(new KeyValuePair<int, Vector2[]>(2, u2));
            Vector2[] u3 = srcMesh.uv3;
            if (u3 != null && u3.Length == expectedVerts) list.Add(new KeyValuePair<int, Vector2[]>(3, u3));
            Vector2[] u4 = srcMesh.uv4;
            if (u4 != null && u4.Length == expectedVerts) list.Add(new KeyValuePair<int, Vector2[]>(4, u4));
            return list;
        }

        private static void WriteBinaryKMesh(
            string path,
            Vector3[] verts,
            Vector3[] norms,
            Vector2[] uvs,
            int[] subMatIndices,
            int[][] subIndices,
            int[] boneIds,
            BoneWeight[] weights,
            List<string> bsNames,
            List<int[]> bsDeltaIndices,
            List<Vector3[]> bsDeltaVecs,
            List<KeyValuePair<int, Vector2[]>> extraUvs)
        {
            bool hasWeights = weights != null && weights.Length == verts.Length && boneIds != null && boneIds.Length > 0;
            using (FileStream fs = new FileStream(path, FileMode.Create, FileAccess.Write))
            using (BinaryWriter bw = new BinaryWriter(fs))
            {
                // Header (v2 adds optional extra UV sets uv2/uv3/uv4 after BlendShapes)
                bw.Write((byte)'K'); bw.Write((byte)'M'); bw.Write((byte)'S'); bw.Write((byte)'H');
                bw.Write((uint)2); // version 2
                bw.Write((uint)verts.Length);
                bw.Write((uint)(norms != null ? norms.Length : 0));
                bw.Write((uint)(uvs != null ? uvs.Length : 0));
                bw.Write((uint)subIndices.Length);
                bw.Write((uint)(boneIds != null ? boneIds.Length : 0));
                bw.Write((uint)(hasWeights ? 1 : 0));
                bw.Write((uint)bsNames.Count);

                // Vertices
                for (int i = 0; i < verts.Length; i++)
                {
                    bw.Write(verts[i].x); bw.Write(verts[i].y); bw.Write(verts[i].z);
                }

                // Normals
                if (norms != null)
                {
                    for (int i = 0; i < norms.Length; i++)
                    {
                        bw.Write(norms[i].x); bw.Write(norms[i].y); bw.Write(norms[i].z);
                    }
                }

                // UVs (UV0)
                if (uvs != null)
                {
                    for (int i = 0; i < uvs.Length; i++)
                    {
                        bw.Write(uvs[i].x); bw.Write(uvs[i].y);
                    }
                }

                // Submeshes
                for (int s = 0; s < subIndices.Length; s++)
                {
                    bw.Write(subMatIndices[s]);
                    int[] tris = subIndices[s];
                    bw.Write((uint)tris.Length);
                    for (int t = 0; t < tris.Length; t++)
                        bw.Write((uint)tris[t]);
                }

                // Bone IDs
                if (boneIds != null)
                {
                    for (int b = 0; b < boneIds.Length; b++)
                        bw.Write(boneIds[b]);
                }

                // Skin Weights (contiguous bone index array + contiguous weight array)
                if (hasWeights)
                {
                    for (int i = 0; i < weights.Length; i++)
                    {
                        BoneWeight w = weights[i];
                        bw.Write(w.boneIndex0); bw.Write(w.boneIndex1); bw.Write(w.boneIndex2); bw.Write(w.boneIndex3);
                    }
                    for (int i = 0; i < weights.Length; i++)
                    {
                        BoneWeight w = weights[i];
                        bw.Write(w.weight0); bw.Write(w.weight1); bw.Write(w.weight2); bw.Write(w.weight3);
                    }
                }

                // BlendShapes (sparse deltas)
                for (int b = 0; b < bsNames.Count; b++)
                {
                    byte[] nameBytes = Encoding.UTF8.GetBytes(bsNames[b] ?? "");
                    bw.Write((uint)nameBytes.Length);
                    bw.Write(nameBytes);

                    int[] idxArr = bsDeltaIndices[b];
                    Vector3[] vecArr = bsDeltaVecs[b];
                    bw.Write((uint)idxArr.Length);
                    for (int k = 0; k < idxArr.Length; k++) bw.Write((uint)idxArr[k]);
                    for (int k = 0; k < vecArr.Length; k++)
                    {
                        bw.Write(vecArr[k].x); bw.Write(vecArr[k].y); bw.Write(vecArr[k].z);
                    }
                }

                // Extra UV sets (v2: uv2=nipple, uv3=underhair, uv4=extra)
                int extraCount = extraUvs != null ? extraUvs.Count : 0;
                bw.Write((uint)extraCount);
                for (int e = 0; e < extraCount; e++)
                {
                    int chIdx = extraUvs[e].Key;
                    Vector2[] arr = extraUvs[e].Value;
                    bw.Write((uint)chIdx);
                    bw.Write((uint)arr.Length);
                    for (int i = 0; i < arr.Length; i++)
                    {
                        bw.Write(arr[i].x); bw.Write(arr[i].y);
                    }
                }
            }
        }

        // =====================================================================
        // Skeleton, Expressions, Physics, Materials Serialization
        // =====================================================================

        private static bool IsCoreSkeletonTransform(Transform t)
        {
            string n = t.name;
            return n.StartsWith("cf_") || n.StartsWith("cm_") || n.StartsWith("a_n_") || n.StartsWith("k_f_");
        }

        private static void WriteSkeletonJson(BoneCollector col, string outPath)
        {
            Dictionary<int, List<BoneRecord>> childrenMap = new Dictionary<int, List<BoneRecord>>();
            List<BoneRecord> roots = new List<BoneRecord>();

            foreach (BoneRecord rec in col.Records.Values)
            {
                if (!rec.HasParent || !col.Records.ContainsKey(rec.ParentId))
                {
                    roots.Add(rec);
                }
                else
                {
                    List<BoneRecord> kids;
                    if (!childrenMap.TryGetValue(rec.ParentId, out kids))
                    {
                        kids = new List<BoneRecord>();
                        childrenMap[rec.ParentId] = kids;
                    }
                    kids.Add(rec);
                }
            }

            roots.Sort((a, b) => string.CompareOrdinal(a.Name, b.Name));
            List<string> nodes = new List<string>();
            HashSet<int> visited = new HashSet<int>();
            for (int i = 0; i < roots.Count; i++)
                CollectSkeletonRecordRecursive(roots[i], col, childrenMap, visited, nodes);

            string json = "{\n  \"bones\": [\n" + string.Join(",\n", nodes.ToArray()) + "\n  ]\n}\n";
            File.WriteAllText(outPath, json, new UTF8Encoding(false));
        }

        private static void CollectSkeletonRecordRecursive(
            BoneRecord rec, BoneCollector col, Dictionary<int, List<BoneRecord>> childrenMap,
            HashSet<int> visited, List<string> outList)
        {
            if (rec == null || visited.Contains(rec.Id)) return;
            visited.Add(rec.Id);

            bool hasParent = rec.HasParent && col.Records.ContainsKey(rec.ParentId);
            outList.Add(string.Format(
                CultureInfo.InvariantCulture,
                "    {{\n      \"id\": {0},\n      \"parentId\": {1},\n      \"name\": \"{2}\",\n      \"wpos\": [{3:F6}, {4:F6}, {5:F6}],\n      \"wrot\": [{6:F6}, {7:F6}, {8:F6}, {9:F6}]\n    }}",
                rec.Id,
                hasParent ? rec.ParentId.ToString(CultureInfo.InvariantCulture) : "null",
                EscapeJson(rec.Name),
                rec.Pos.x, rec.Pos.y, rec.Pos.z,
                rec.Rot.x, rec.Rot.y, rec.Rot.z, rec.Rot.w
            ));

            List<BoneRecord> kids;
            if (childrenMap.TryGetValue(rec.Id, out kids))
            {
                kids.Sort((a, b) => string.CompareOrdinal(a.Name, b.Name));
                for (int i = 0; i < kids.Count; i++)
                    CollectSkeletonRecordRecursive(kids[i], col, childrenMap, visited, outList);
            }
        }

        private static string BuildExpressionsJson(ChaControl cha, Dictionary<GameObject, ExportedPartInfo> goToPartMap)
        {
            StringBuilder sb = new StringBuilder();
            sb.AppendLine("{");
            sb.AppendLine("  \"eyebrow\": " + SerializeFbsController(cha.eyebrowCtrl, goToPartMap) + ",");
            sb.AppendLine("  \"eyes\": " + SerializeFbsController(cha.eyesCtrl, goToPartMap) + ",");
            sb.AppendLine("  \"mouth\": " + SerializeFbsController(cha.mouthCtrl, goToPartMap));
            sb.AppendLine("}");
            return sb.ToString();
        }

        private static string SerializeFbsController(FBSBase ctrl, Dictionary<GameObject, ExportedPartInfo> goToPartMap)
        {
            if (ctrl == null || ctrl.FBSTarget == null || ctrl.FBSTarget.Length == 0)
                return "{ \"patternCount\": 0, \"patterns\": [] }";

            int maxPtn = 0;
            for (int t = 0; t < ctrl.FBSTarget.Length; t++)
            {
                FBSTargetInfo ti = ctrl.FBSTarget[t];
                if (ti != null && ti.PtnSet != null && ti.PtnSet.Length > maxPtn)
                    maxPtn = ti.PtnSet.Length;
            }

            List<string> ptnEntries = new List<string>();
            for (int p = 0; p < maxPtn; p++)
            {
                List<string> targetEntries = new List<string>();
                string labelGuess = "Pattern_" + p.ToString("D2", CultureInfo.InvariantCulture);

                for (int t = 0; t < ctrl.FBSTarget.Length; t++)
                {
                    FBSTargetInfo ti = ctrl.FBSTarget[t];
                    if (ti == null || ti.ObjTarget == null || ti.PtnSet == null || p >= ti.PtnSet.Length) continue;

                    SkinnedMeshRenderer smr = ti.ObjTarget.GetComponent<SkinnedMeshRenderer>();
                    if (smr == null || smr.sharedMesh == null) continue;
                    Mesh m = smr.sharedMesh;

                    ExportedPartInfo pInfo;
                    goToPartMap.TryGetValue(ti.ObjTarget, out pInfo);
                    string partId = pInfo != null ? pInfo.Id : ti.ObjTarget.name;

                    int closeIdx = ti.PtnSet[p].Close;
                    int openIdx = ti.PtnSet[p].Open;
                    string closeName = (closeIdx >= 0 && closeIdx < m.blendShapeCount) ? m.GetBlendShapeName(closeIdx) : "";
                    string openName = (openIdx >= 0 && openIdx < m.blendShapeCount) ? m.GetBlendShapeName(openIdx) : "";

                    if (labelGuess.StartsWith("Pattern_") && !string.IsNullOrEmpty(openName))
                        labelGuess = openName;
                    else if (labelGuess.StartsWith("Pattern_") && !string.IsNullOrEmpty(closeName))
                        labelGuess = closeName;

                    targetEntries.Add(string.Format(
                        CultureInfo.InvariantCulture,
                        "          {{ \"partId\": \"{0}\", \"meshName\": \"{1}\", \"closeShape\": \"{2}\", \"openShape\": \"{3}\" }}",
                        EscapeJson(partId),
                        EscapeJson(ti.ObjTarget.name),
                        EscapeJson(closeName),
                        EscapeJson(openName)
                    ));
                }

                ptnEntries.Add(string.Format(
                    CultureInfo.InvariantCulture,
                    "      {{\n        \"index\": {0},\n        \"label\": \"{1}\",\n        \"targets\": [\n{2}\n        ]\n      }}",
                    p,
                    EscapeJson(labelGuess),
                    string.Join(",\n", targetEntries.ToArray())
                ));
            }

            return string.Format(
                CultureInfo.InvariantCulture,
                "{{\n    \"patternCount\": {0},\n    \"patterns\": [\n{1}\n    ]\n  }}",
                maxPtn,
                string.Join(",\n", ptnEntries.ToArray())
            );
        }

        private void CollectDynamicBones(
            Transform charRoot, BoneCollector boneCol, HashSet<int> exportedRoots, List<string> outEntries, int slotIndex)
        {
            MonoBehaviour[] mbs = charRoot.GetComponentsInChildren<MonoBehaviour>(true);
            for (int i = 0; i < mbs.Length; i++)
            {
                MonoBehaviour mb = mbs[i];
                if (mb == null) continue;

                if (mb is DynamicBone)
                {
                    DynamicBone db = (DynamicBone)mb;
                    if (db.m_Root == null) continue;
                    int key = db.m_Root.GetInstanceID();
                    if (exportedRoots.Contains(key)) continue;
                    exportedRoots.Add(key);

                    List<List<int>> chains = ExtractBoneChains(db.m_Root, db.m_Exclusions, boneCol);
                    if (chains.Count == 0) continue;
                    outEntries.Add(FormatPhysicsJson(
                        db.gameObject.name + "_" + db.m_Root.name, "DynamicBone",
                        ClassifyPhysicsCategory(db.m_Root), slotIndex,
                        db.m_Root.GetInstanceID(), db.m_Root.name,
                        db.m_Damping, db.m_Elasticity, db.m_Stiffness, db.m_Inert, db.m_Radius,
                        db.m_Gravity, db.m_Force, chains, db.m_Colliders, boneCol
                    ));
                }
                else if (mb is DynamicBone_Ver01)
                {
                    DynamicBone_Ver01 db = (DynamicBone_Ver01)mb;
                    if (db.m_Root == null) continue;
                    int key = db.m_Root.GetInstanceID();
                    if (exportedRoots.Contains(key)) continue;
                    exportedRoots.Add(key);

                    List<List<int>> chains = ExtractBoneChains(db.m_Root, null, boneCol);
                    if (chains.Count == 0) continue;
                    outEntries.Add(FormatPhysicsJson(
                        string.IsNullOrEmpty(db.comment) ? db.m_Root.name : db.comment, "DynamicBone_Ver01",
                        ClassifyPhysicsCategory(db.m_Root), slotIndex,
                        db.m_Root.GetInstanceID(), db.m_Root.name,
                        db.m_Damping, db.m_Elasticity, db.m_Stiffness, db.m_Inert, db.m_Radius,
                        db.m_Gravity, db.m_Force, chains, db.m_Colliders, boneCol
                    ));
                }
                else if (mb is DynamicBone_Ver02)
                {
                    DynamicBone_Ver02 db = (DynamicBone_Ver02)mb;
                    Transform root = db.Root;
                    if (root == null && db.Bones != null && db.Bones.Count > 0) root = db.Bones[0];
                    if (root == null) continue;
                    int key = root.GetInstanceID();
                    if (exportedRoots.Contains(key)) continue;
                    exportedRoots.Add(key);

                    List<List<int>> chains = new List<List<int>>();
                    if (db.Bones != null && db.Bones.Count > 1)
                    {
                        List<int> chain = new List<int>();
                        for (int b = 0; b < db.Bones.Count; b++)
                        {
                            if (db.Bones[b] != null)
                            {
                                boneCol.AddBoneWithAncestors(db.Bones[b]);
                                chain.Add(db.Bones[b].GetInstanceID());
                            }
                        }
                        if (chain.Count > 1) chains.Add(chain);
                    }
                    else
                    {
                        chains = ExtractBoneChains(root, null, boneCol);
                    }
                    if (chains.Count == 0) continue;

                    outEntries.Add(FormatPhysicsJson(
                        string.IsNullOrEmpty(db.Comment) ? root.name : db.Comment, "DynamicBone_Ver02",
                        ClassifyPhysicsCategory(root), slotIndex,
                        root.GetInstanceID(), root.name,
                        0.15f, 0.25f, 0.1f, 0.1f, 0.05f,
                        db.Gravity, db.Force, chains, db.Colliders, boneCol
                    ));
                }
            }
        }

        private static List<List<int>> ExtractBoneChains(Transform root, List<Transform> exclusions, BoneCollector boneCol)
        {
            List<List<int>> result = new List<List<int>>();
            List<int> current = new List<int>();
            WalkChain(root, exclusions, boneCol, current, result);
            return result;
        }

        private static void WalkChain(
            Transform node, List<Transform> exclusions, BoneCollector boneCol,
            List<int> current, List<List<int>> result)
        {
            if (node == null) return;
            if (exclusions != null && exclusions.Contains(node)) return;

            boneCol.AddBoneWithAncestors(node);
            List<int> nextPath = new List<int>(current);
            nextPath.Add(node.GetInstanceID());

            int validChildren = 0;
            for (int i = 0; i < node.childCount; i++)
            {
                Transform c = node.GetChild(i);
                if (c != null && (exclusions == null || !exclusions.Contains(c)))
                {
                    validChildren++;
                    WalkChain(c, exclusions, boneCol, nextPath, result);
                }
            }
            if (validChildren == 0 && nextPath.Count >= 2)
            {
                result.Add(nextPath);
            }
        }

        private static string ClassifyPhysicsCategory(Transform root)
        {
            StringBuilder sb = new StringBuilder();
            Transform cur = root;
            int depth = 0;
            bool inHairRoot = false;
            bool inAccRoot = false;
            bool inClothesRoot = false;
            while (cur != null && depth < 12)
            {
                string low = cur.name.ToLowerInvariant();
                if (low.StartsWith("ct_hair") || low.Contains("p_cf_hair") || low.Contains("p_cm_hair")) inHairRoot = true;
                if (low.StartsWith("ca_slot") || low.StartsWith("p_acs_") || low.Contains("_acs_")) inAccRoot = true;
                if (low.StartsWith("ct_clothes") || low.StartsWith("ct_top") || low.StartsWith("ct_bot") || low.StartsWith("ct_bra") || low.StartsWith("ct_shorts")) inClothesRoot = true;
                if (depth < 5) sb.Append(' ').Append(low);
                if (low == "p_cf_body_00" || low == "p_cm_body_00" || low.StartsWith("chatop")) break;
                cur = cur.parent;
                depth++;
            }
            string s = sb.ToString();
            if (s.Contains("bust") || s.Contains("mune") || s.Contains("胸")) return "bust";
            if (s.Contains("siri") || s.Contains("尻") || s.Contains("butt")) return "butt";
            if (inAccRoot) return "accessory";
            if (inHairRoot) return "hair";
            if (inClothesRoot) return "clothes";
            if (s.Contains("hair") || s.Contains("toufa") || s.Contains("kami") || s.Contains("ahoge") || s.Contains("twin") || s.Contains("pony")) return "hair";
            if (s.Contains("ca_slot") || s.Contains("acs") || s.Contains("acc") || s.Contains("tail") || s.Contains("wing") || s.Contains("ear")) return "accessory";
            if (s.Contains("skirt") || s.Contains("sk_") || s.Contains("ribbon") || s.Contains("cape") || s.Contains("tie") || s.Contains("cloth") || s.Contains("yifu") || s.Contains("sleeve") || s.Contains("sode")) return "clothes";
            return "clothes";
        }

        private static string FormatPhysicsJson(
            string name, string type, string category, int slotIndex, int rootId, string rootName,
            float damping, float elasticity, float stiffness, float inert, float radius,
            Vector3 gravity, Vector3 force, List<List<int>> chains,
            List<DynamicBoneCollider> colliders, BoneCollector boneCol)
        {
            List<string> chainStrs = new List<string>();
            for (int i = 0; i < chains.Count; i++)
            {
                chainStrs.Add("[" + string.Join(", ", chains[i].Select(x => x.ToString(CultureInfo.InvariantCulture)).ToArray()) + "]");
            }

            List<string> colStrs = new List<string>();
            if (colliders != null)
            {
                for (int i = 0; i < colliders.Count; i++)
                {
                    DynamicBoneCollider c = colliders[i];
                    if (c == null) continue;
                    boneCol.AddBoneWithAncestors(c.transform);
                    colStrs.Add(string.Format(
                        CultureInfo.InvariantCulture,
                        "{{ \"boneId\": {0}, \"center\": [{1:F5},{2:F5},{3:F5}], \"radius\": {4:F5}, \"height\": {5:F5}, \"direction\": {6} }}",
                        c.transform.GetInstanceID(),
                        c.m_Center.x, c.m_Center.y, c.m_Center.z,
                        c.m_Radius, c.m_Height, (int)c.m_Direction
                    ));
                }
            }

            return string.Format(
                CultureInfo.InvariantCulture,
                "    {{\n      \"name\": \"{0}\",\n      \"type\": \"{1}\",\n      \"category\": \"{2}\",\n      \"slotIndex\": {3},\n      \"rootBoneId\": {4},\n      \"rootBoneName\": \"{5}\",\n      \"damping\": {6:F4},\n      \"elasticity\": {7:F4},\n      \"stiffness\": {8:F4},\n      \"inert\": {9:F4},\n      \"radius\": {10:F4},\n      \"gravity\": [{11:F4},{12:F4},{13:F4}],\n      \"force\": [{14:F4},{15:F4},{16:F4}],\n      \"chains\": [{17}],\n      \"colliders\": [{18}]\n    }}",
                EscapeJson(name), EscapeJson(type), EscapeJson(category), slotIndex,
                rootId, EscapeJson(rootName),
                damping, elasticity, stiffness, inert, radius,
                gravity.x, gravity.y, gravity.z,
                force.x, force.y, force.z,
                string.Join(", ", chainStrs.ToArray()),
                string.Join(", ", colStrs.ToArray())
            );
        }

        private int RegisterMaterial(Material mat, MaterialRegistry reg)
        {
            if (mat == null) return -1;
            int id = mat.GetInstanceID();
            int existing;
            if (reg.IdToIndex.TryGetValue(id, out existing)) return existing;

            int idx = reg.MaterialJsonList.Count;
            reg.IdToIndex[id] = idx;

            string shaderName = mat.shader != null ? mat.shader.name : "";
            string snLow = shaderName.ToLowerInvariant();
            string mnLow = (mat.name ?? "").ToLowerInvariant();

            Color col1 = mat.HasProperty("_Color") ? mat.GetColor("_Color") : Color.white;
            Color col2 = mat.HasProperty("_Color2") ? mat.GetColor("_Color2") : Color.white;
            Color col3 = mat.HasProperty("_Color3") ? mat.GetColor("_Color3") : Color.white;
            Color col4 = mat.HasProperty("_Color4") ? mat.GetColor("_Color4") : Color.white;
            Color overCol1 = mat.HasProperty("_overcolor1") ? mat.GetColor("_overcolor1") : Color.white;
            Color overCol2 = mat.HasProperty("_overcolor2") ? mat.GetColor("_overcolor2") : Color.white;
            Color overCol3 = mat.HasProperty("_overcolor3") ? mat.GetColor("_overcolor3") : Color.white;
            Color lineCol = mat.HasProperty("_LineColor") ? mat.GetColor("_LineColor")
                          : (mat.HasProperty("_LineColorG") ? mat.GetColor("_LineColorG") : new Color(0.75f, 0.52f, 0.50f, 1f));
            Color shadowCol = mat.HasProperty("_ShadowColor") ? mat.GetColor("_ShadowColor") : new Color(0.82f, 0.72f, 0.75f, 1f);
            float cutoff = mat.HasProperty("_Cutoff") ? mat.GetFloat("_Cutoff") : 0.5f;
            float nipSize = mat.HasProperty("_nipsize") ? mat.GetFloat("_nipsize") : 0.5f;
            float nipSpec = mat.HasProperty("_nip_specular") ? mat.GetFloat("_nip_specular") : 0.5f;
            float specPower = mat.HasProperty("_SpecularPower") ? mat.GetFloat("_SpecularPower") : 0.25f;
            float detailNormScale = mat.HasProperty("_DetailNormalMapScale") ? mat.GetFloat("_DetailNormalMapScale") : 0.3f;

            // Only mark genuinely transparent shaders (never main_opaque / main_skin / main_hair / toon_eyew)
            bool isOpaqueShader = snLow.Contains("opaque") || snLow.Contains("main_skin") || snLow.Contains("main_hair") || snLow.Contains("toon_eyew");
            bool isTransparent = !isOpaqueShader && (
                snLow.Contains("alpha") || snLow.Contains("glasses") || snLow.Contains("eyeline") ||
                snLow.Contains("eyelash") || snLow.Contains("toon_eye_") || snLow.EndsWith("toon_eye") || snLow.Contains("toon_nose") ||
                snLow.Contains("namida") || snLow.Contains("gageye") || snLow.Contains("transparent") ||
                snLow.Contains("cutout") || snLow.Contains("fade") || mat.renderQueue >= 3000
            );

            bool isBodySkinMat = (snLow.Contains("main_skin") || snLow.Contains("skin") || mnLow.Contains("cf_m_body") || mnLow.Contains("cm_m_body")) && mnLow.Contains("body");

            List<string> texPairs = new List<string>();
            List<string> stPairs = new List<string>();
            if (reg.ExportTextures)
            {
                for (int i = 0; i < CommonTextureProps.Length; i++)
                {
                    string prop = CommonTextureProps[i];
                    // Body _AlphaMask is exported per-outfit in outfits[].bodyAlphaMask (not baked onto bare body)
                    if (isBodySkinMat && prop == "_AlphaMask") continue;
                    if (!mat.HasProperty(prop)) continue;
                    Texture tex = mat.GetTexture(prop);
                    if (tex == null) continue;
                    string baseName = SanitizeFileName(string.IsNullOrEmpty(tex.name) ? (mat.name + "_" + idx + "_" + prop) : (tex.name + "_" + prop));
                    string rel = ExportTextureGeneric(tex, prop, baseName, reg.OutDir, reg, false);
                    if (!string.IsNullOrEmpty(rel))
                    {
                        texPairs.Add(string.Format(CultureInfo.InvariantCulture, "\"{0}\": \"{1}\"", EscapeJson(prop), EscapeJson(rel)));
                        try
                        {
                            Vector2 sc = mat.GetTextureScale(prop);
                            Vector2 of = mat.GetTextureOffset(prop);
                            stPairs.Add(string.Format(
                                CultureInfo.InvariantCulture,
                                "\"{0}\": [{1:F4},{2:F4},{3:F4},{4:F4}]",
                                EscapeJson(prop), sc.x, sc.y, of.x, of.y
                            ));
                        }
                        catch { }
                    }
                }
            }

            string json = string.Format(
                CultureInfo.InvariantCulture,
                "    {{\n      \"index\": {0},\n      \"name\": \"{1}\",\n      \"shader\": \"{2}\",\n      \"transparent\": {3},\n      \"cutoff\": {4:F3},\n      \"color\": [{5:F4},{6:F4},{7:F4},{8:F4}],\n      \"color2\": [{9:F4},{10:F4},{11:F4},{12:F4}],\n      \"color3\": [{13:F4},{14:F4},{15:F4},{16:F4}],\n      \"color4\": [{17:F4},{18:F4},{19:F4},{20:F4}],\n      \"overcolor1\": [{21:F4},{22:F4},{23:F4},{24:F4}],\n      \"overcolor2\": [{25:F4},{26:F4},{27:F4},{28:F4}],\n      \"overcolor3\": [{29:F4},{30:F4},{31:F4},{32:F4}],\n      \"lineColor\": [{33:F4},{34:F4},{35:F4},{36:F4}],\n      \"shadowColor\": [{37:F4},{38:F4},{39:F4},{40:F4}],\n      \"nipsize\": {41:F4},\n      \"nipSpecular\": {42:F4},\n      \"specularPower\": {43:F4},\n      \"detailNormalScale\": {44:F4},\n      \"textures\": {{ {45} }},\n      \"texScaleOffset\": {{ {46} }}\n    }}",
                idx,
                EscapeJson(mat.name),
                EscapeJson(shaderName),
                isTransparent ? "true" : "false",
                cutoff,
                col1.r, col1.g, col1.b, col1.a,
                col2.r, col2.g, col2.b, col2.a,
                col3.r, col3.g, col3.b, col3.a,
                col4.r, col4.g, col4.b, col4.a,
                overCol1.r, overCol1.g, overCol1.b, overCol1.a,
                overCol2.r, overCol2.g, overCol2.b, overCol2.a,
                overCol3.r, overCol3.g, overCol3.b, overCol3.a,
                lineCol.r, lineCol.g, lineCol.b, lineCol.a,
                shadowCol.r, shadowCol.g, shadowCol.b, shadowCol.a,
                nipSize, nipSpec, specPower, detailNormScale,
                string.Join(", ", texPairs.ToArray()),
                string.Join(", ", stPairs.ToArray())
            );
            reg.MaterialJsonList.Add(json);
            return idx;
        }

        private static bool IsLinearDataTextureProp(string propName)
        {
            if (string.IsNullOrEmpty(propName)) return false;
            return propName == "_NormalMap" || propName == "_NormalMapDetail" || propName == "_BumpMap"
                || propName == "_AlphaMask" || propName == "_ColorMask"
                || propName == "_DetailMask" || propName == "_LineMask"
                || propName == "_HairGloss" || propName == "_MetallicGlossMap";
        }

        private static string ExportTextureGeneric(Texture tex, string propName, string safeBaseName, string outDir, MaterialRegistry reg, bool forceUniqueName)
        {
            if (tex == null || tex.width <= 0 || tex.height <= 0) return "";
            int texId = tex.GetInstanceID();
            string cachedRel;
            if (!forceUniqueName && reg.ExportedTexById.TryGetValue(texId, out cachedRel))
                return cachedRel;

            string cleanBase = SanitizeFileName(safeBaseName);
            string rel = "textures/" + cleanBase + ".png";
            if (!forceUniqueName && reg.ExportedTexPaths.Contains(rel))
            {
                rel = "textures/" + cleanBase + "_" + Math.Abs(texId).ToString(CultureInfo.InvariantCulture) + ".png";
            }
            string full = Path.Combine(outDir, rel.Replace('/', Path.DirectorySeparatorChar));

            try
            {
                RenderTexture prev = RenderTexture.active;
                Texture2D copy = null;

                // 1. If already a RenderTexture (e.g. KK CustomTextureControl body/face/clothes RT),
                // read pixels directly with ZERO Graphics.Blit to avoid double-gamma washout!
                RenderTexture srcRt = tex as RenderTexture;
                if (srcRt != null && srcRt.antiAliasing <= 1)
                {
                    try
                    {
                        RenderTexture.active = srcRt;
                        copy = new Texture2D(srcRt.width, srcRt.height, TextureFormat.ARGB32, false, true);
                        copy.ReadPixels(new Rect(0, 0, srcRt.width, srcRt.height), 0, 0);
                        copy.Apply();
                    }
                    catch
                    {
                        if (copy != null) { UnityEngine.Object.Destroy(copy); copy = null; }
                    }
                }

                // 2. Fallback / Texture2D path: match exact color space (Linear for data maps, sRGB roundtrip for color Texture2D)
                if (copy == null)
                {
                    bool isData = IsLinearDataTextureProp(propName) || (srcRt != null && !srcRt.sRGB);
                    RenderTextureReadWrite rw = isData
                        ? RenderTextureReadWrite.Linear
                        : (QualitySettings.activeColorSpace == ColorSpace.Linear ? RenderTextureReadWrite.sRGB : RenderTextureReadWrite.Default);
                    RenderTexture rt = RenderTexture.GetTemporary(tex.width, tex.height, 0, RenderTextureFormat.ARGB32, rw);
                    Graphics.Blit(tex, rt);
                    RenderTexture.active = rt;
                    copy = new Texture2D(tex.width, tex.height, TextureFormat.ARGB32, false, true);
                    copy.ReadPixels(new Rect(0, 0, tex.width, tex.height), 0, 0);
                    copy.Apply();
                    RenderTexture.active = prev;
                    RenderTexture.ReleaseTemporary(rt);
                }
                else
                {
                    RenderTexture.active = prev;
                }

                Directory.CreateDirectory(Path.GetDirectoryName(full));
                File.WriteAllBytes(full, copy.EncodeToPNG());
                UnityEngine.Object.Destroy(copy);
                reg.ExportedTexPaths.Add(rel);
                if (!forceUniqueName) reg.ExportedTexById[texId] = rel;
                return rel;
            }
            catch
            {
                return "";
            }
        }

        private static string PartInfoToJson(ExportedPartInfo p, string indent)
        {
            return string.Format(
                CultureInfo.InvariantCulture,
                "{0}{{\n{0}  \"id\": \"{1}\",\n{0}  \"name\": \"{2}\",\n{0}  \"category\": \"{3}\",\n{0}  \"subCategory\": \"{4}\",\n{0}  \"meshFile\": \"{5}\",\n{0}  \"isSkinned\": {6},\n{0}  \"attachBoneId\": {7},\n{0}  \"active\": {8},\n{0}  \"vertexCount\": {9},\n{0}  \"blendShapeCount\": {10}\n{0}}}",
                indent,
                EscapeJson(p.Id),
                EscapeJson(p.Name),
                EscapeJson(p.Category),
                EscapeJson(p.SubCategory),
                EscapeJson(p.MeshFile),
                p.IsSkinned ? "true" : "false",
                p.AttachBoneId,
                p.Active ? "true" : "false",
                p.VertexCount,
                p.BlendShapeCount
            );
        }

        // =====================================================================
        // Helpers
        // =====================================================================

        private void SetStatus(string msg) { _statusMsg = msg; }

        private class AccessoryEntry
        {
            public int Index;
            public GameObject RootGo;
            public string DisplayName;
            public bool Visible;
        }

        private static List<AccessoryEntry> CollectAllAccessories(ChaControl cha)
        {
            List<AccessoryEntry> list = new List<AccessoryEntry>();
            if (cha == null) return list;
            HashSet<GameObject> seenGos = new HashSet<GameObject>();
            HashSet<int> seenIndices = new HashSet<int>();

            // 1. Vanilla slots 0..19 (cha.objAccessory)
            if (cha.objAccessory != null)
            {
                for (int a = 0; a < cha.objAccessory.Length; a++)
                {
                    GameObject go = cha.objAccessory[a];
                    if (go == null || seenGos.Contains(go)) continue;
                    seenGos.Add(go);
                    seenIndices.Add(a);
                    bool vis = true;
                    if (cha.fileStatus != null && cha.fileStatus.showAccessory != null && a < cha.fileStatus.showAccessory.Length)
                        vis = cha.fileStatus.showAccessory[a];
                    string dname = go.name;
                    if (cha.infoAccessory != null && a < cha.infoAccessory.Length && cha.infoAccessory[a] != null && !string.IsNullOrEmpty(cha.infoAccessory[a].Name))
                        dname = cha.infoAccessory[a].Name;
                    list.Add(new AccessoryEntry { Index = a, RootGo = go, DisplayName = dname, Visible = vis });
                }
            }

            // 2. MoreAccessories extra slots (20..N) via reflection (zero hard dependency!)
            try
            {
                Assembly maAsm = AppDomain.CurrentDomain.GetAssemblies()
                    .FirstOrDefault(asm => asm.GetName().Name == "MoreAccessories");
                if (maAsm != null && cha.chaFile != null)
                {
                    Type maType = maAsm.GetType("MoreAccessoriesKOI.MoreAccessories");
                    if (maType != null)
                    {
                        FieldInfo selfField = maType.GetField("_self", BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Static);
                        object maInst = selfField != null ? selfField.GetValue(null) : null;
                        if (maInst != null)
                        {
                            FieldInfo dictField = maType.GetField("_accessoriesByChar", BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance);
                            IDictionary dict = dictField != null ? (dictField.GetValue(maInst) as IDictionary) : null;
                            if (dict != null && dict.Contains(cha.chaFile))
                            {
                                object addData = dict[cha.chaFile];
                                if (addData != null)
                                {
                                    Type dType = addData.GetType();
                                    IList objList = GetMemberValue(dType, addData, "objAccessory") as IList;
                                    IList infoList = GetMemberValue(dType, addData, "infoAccessory") as IList;
                                    IList showList = GetMemberValue(dType, addData, "showAccessories") as IList;
                                    if (objList != null)
                                    {
                                        for (int j = 0; j < objList.Count; j++)
                                        {
                                            GameObject go = objList[j] as GameObject;
                                            if (go == null || seenGos.Contains(go)) continue;
                                            int slotNum = 20 + j;
                                            seenGos.Add(go);
                                            seenIndices.Add(slotNum);
                                            bool vis = (showList != null && j < showList.Count && showList[j] is bool) ? (bool)showList[j] : go.activeInHierarchy;
                                            string dname = go.name;
                                            if (infoList != null && j < infoList.Count && infoList[j] != null)
                                            {
                                                ListInfoBase lib = infoList[j] as ListInfoBase;
                                                if (lib != null && !string.IsNullOrEmpty(lib.Name)) dname = lib.Name;
                                            }
                                            list.Add(new AccessoryEntry { Index = slotNum, RootGo = go, DisplayName = dname, Visible = vis });
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
            catch { }

            // 3. Universal scene-tree fallback: catch any remaining ca_slotNN objects (works for any MoreAccessories fork / KKS!)
            try
            {
                Transform root = cha.objTop != null ? cha.objTop.transform : cha.transform;
                Transform[] trs = root.GetComponentsInChildren<Transform>(true);
                for (int i = 0; i < trs.Length; i++)
                {
                    Transform t = trs[i];
                    if (t == null || seenGos.Contains(t.gameObject)) continue;
                    string n = t.name;
                    if (n.StartsWith("ca_slot", StringComparison.OrdinalIgnoreCase))
                    {
                        int parsedIdx = list.Count + 20;
                        int num;
                        if (int.TryParse(n.Substring(7), out num)) parsedIdx = num;
                        while (seenIndices.Contains(parsedIdx)) parsedIdx++;
                        seenGos.Add(t.gameObject);
                        seenIndices.Add(parsedIdx);
                        list.Add(new AccessoryEntry
                        {
                            Index = parsedIdx,
                            RootGo = t.gameObject,
                            DisplayName = n,
                            Visible = t.gameObject.activeSelf
                        });
                    }
                }
            }
            catch { }

            list.Sort((a, b) => a.Index.CompareTo(b.Index));
            return list;
        }

        private static object GetMemberValue(Type t, object obj, string name)
        {
            FieldInfo fi = t.GetField(name, BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance);
            if (fi != null) return fi.GetValue(obj);
            PropertyInfo pi = t.GetProperty(name, BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance);
            if (pi != null) return pi.GetValue(obj, null);
            return null;
        }

        private static List<ChaControl> FindAllActiveChaControls()
        {
            List<ChaControl> result = new List<ChaControl>();
            ChaControl[] chars = UnityEngine.Object.FindObjectsOfType<ChaControl>();
            if (chars == null || chars.Length == 0) return result;
            for (int i = 0; i < chars.Length; i++)
            {
                if (chars[i] != null && chars[i].isActiveAndEnabled && chars[i].gameObject.activeInHierarchy)
                    result.Add(chars[i]);
            }
            if (result.Count == 0)
            {
                for (int i = 0; i < chars.Length; i++)
                {
                    if (chars[i] != null) result.Add(chars[i]);
                }
            }
            return result;
        }

        private static ChaControl FindActiveChaControl()
        {
            List<ChaControl> all = FindAllActiveChaControls();
            return all.Count > 0 ? all[0] : null;
        }

        private static string GetCharacterName(ChaControl cha)
        {
            try
            {
                if (cha != null && cha.fileParam != null && !string.IsNullOrEmpty(cha.fileParam.fullname))
                    return cha.fileParam.fullname;
            }
            catch { }
            return cha != null ? cha.gameObject.name : "Character";
        }

        private static string ResolveSlotName(ChaControl cha, int index)
        {
            // Try KK_MoreOutfits custom coordinate name via reflection
            try
            {
                Assembly moAsm = AppDomain.CurrentDomain.GetAssemblies()
                    .FirstOrDefault(a => a.GetName().Name == "KK_MoreOutfits");
                if (moAsm != null)
                {
                    Type pluginType = moAsm.GetType("KK_Plugins.MoreOutfits.Plugin");
                    if (pluginType != null)
                    {
                        MethodInfo mi = pluginType.GetMethod("GetCoodinateName", BindingFlags.Public | BindingFlags.Static);
                        if (mi != null)
                        {
                            string customName = mi.Invoke(null, new object[] { cha, index }) as string;
                            if (!string.IsNullOrEmpty(customName)) return customName;
                        }
                    }
                }
            }
            catch { }

            if (index >= 0 && index < DefaultSlotNames.Length)
                return DefaultSlotNames[index];
            return "Outfit_" + (index + 1).ToString("D2", CultureInfo.InvariantCulture);
        }

        private static string SanitizeFileName(string raw)
        {
            if (string.IsNullOrEmpty(raw)) return "Unnamed";
            char[] invalid = Path.GetInvalidFileNameChars();
            StringBuilder sb = new StringBuilder(raw.Length);
            for (int i = 0; i < raw.Length; i++)
            {
                char c = raw[i];
                sb.Append(invalid.Contains(c) || c == ' ' ? '_' : c);
            }
            return sb.ToString().Trim('_');
        }

        private static string EscapeJson(string s)
        {
            if (string.IsNullOrEmpty(s)) return "";
            return s.Replace("\\", "\\\\").Replace("\"", "\\\"").Replace("\r", "\\r").Replace("\n", "\\n");
        }

        #region Live Bridge HTTP Server (Loopback 127.0.0.1)

        private void StartBridgeServer()
        {
            try
            {
                int port = _bridgePort != null ? _bridgePort.Value : 17890;
                _bridgeListener = new TcpListener(IPAddress.Loopback, port);
                _bridgeListener.Start();
                _bridgeRunning = true;
                _bridgeThread = new Thread(BridgeAcceptLoop);
                _bridgeThread.IsBackground = true;
                _bridgeThread.Start();
                Log.LogInfo("[LiveBridge] Listening on http://127.0.0.1:" + port);
            }
            catch (Exception ex)
            {
                Log.LogWarning("[LiveBridge] Failed to start: " + ex.Message);
            }
        }

        private void StopBridgeServer()
        {
            _bridgeRunning = false;
            try { if (_bridgeListener != null) _bridgeListener.Stop(); } catch { }
            try { if (_bridgeThread != null && _bridgeThread.IsAlive) _bridgeThread.Join(300); } catch { }
        }

        private void BridgeAcceptLoop()
        {
            while (_bridgeRunning)
            {
                try
                {
                    TcpClient client = _bridgeListener.AcceptTcpClient();
                    ThreadPool.QueueUserWorkItem(HandleBridgeClient, client);
                }
                catch
                {
                    if (!_bridgeRunning) break;
                }
            }
        }

        private void HandleBridgeClient(object state)
        {
            TcpClient client = state as TcpClient;
            if (client == null) return;
            try
            {
                using (client)
                using (NetworkStream stream = client.GetStream())
                {
                    stream.ReadTimeout = 5000;
                    StreamReader reader = new StreamReader(stream, Encoding.UTF8);
                    string requestLine = reader.ReadLine();
                    if (string.IsNullOrEmpty(requestLine)) return;

                    string line;
                    while (!string.IsNullOrEmpty(line = reader.ReadLine())) { }

                    string[] parts = requestLine.Split(' ');
                    string method = parts.Length > 0 ? parts[0] : "GET";
                    string rawUrl = parts.Length > 1 ? parts[1] : "/";
                    string path = rawUrl.Split('?')[0];
                    string query = rawUrl.Contains("?") ? rawUrl.Substring(rawUrl.IndexOf('?') + 1) : "";

                    string respJson = "{\"ok\":false,\"error\":\"unknown endpoint\"}";
                    int statusCode = 200;

                    if (path == "/health")
                    {
                        respJson = "{\"ok\":true,\"plugin\":\"KK_MayaExporter\",\"version\":\"" + Version + "\"}";
                    }
                    else if (path == "/scene")
                    {
                        respJson = RunOnMainThreadSync(BuildSceneJson, 5000);
                    }
                    else if (method == "POST" && path == "/pull/character")
                    {
                        int idx = ParseQueryInt(query, "index", 0);
                        ManualResetEvent doneSignal = new ManualResetEvent(false);
                        string startErr = RunOnMainThreadSync(delegate() { return StartBridgeCharacterExport(idx, doneSignal); }, 10000);
                        if (!string.IsNullOrEmpty(startErr))
                        {
                            respJson = "{\"ok\":false,\"error\":\"" + EscapeJson(startErr) + "\"}";
                        }
                        else if (!doneSignal.WaitOne(120000))
                        {
                            respJson = "{\"ok\":false,\"error\":\"character export timeout\"}";
                        }
                        else if (!string.IsNullOrEmpty(_lastBridgeExportError))
                        {
                            respJson = "{\"ok\":false,\"error\":\"" + EscapeJson(_lastBridgeExportError) + "\"}";
                        }
                        else
                        {
                            string mp = Path.Combine(_lastBridgeExportDir, "kk_maya_manifest.json");
                            respJson = "{\"ok\":true,\"kind\":\"character\",\"exportDir\":\"" + EscapeJson(_lastBridgeExportDir) + "\",\"manifestPath\":\"" + EscapeJson(mp) + "\"}";
                        }
                        doneSignal.Close();
                    }
                    else if (method == "POST" && path == "/pull/prop")
                    {
                        int id = ParseQueryInt(query, "id", 0);
                        ManualResetEvent doneSignal = new ManualResetEvent(false);
                        string startErr = RunOnMainThreadSync(delegate() { return StartBridgePropExport(id, doneSignal); }, 10000);
                        if (!string.IsNullOrEmpty(startErr))
                        {
                            respJson = "{\"ok\":false,\"error\":\"" + EscapeJson(startErr) + "\"}";
                        }
                        else if (!doneSignal.WaitOne(120000))
                        {
                            respJson = "{\"ok\":false,\"error\":\"prop export timeout\"}";
                        }
                        else if (!string.IsNullOrEmpty(_lastBridgeExportError))
                        {
                            respJson = "{\"ok\":false,\"error\":\"" + EscapeJson(_lastBridgeExportError) + "\"}";
                        }
                        else
                        {
                            string mp = Path.Combine(_lastBridgeExportDir, "kk_maya_manifest.json");
                            respJson = "{\"ok\":true,\"kind\":\"prop\",\"exportDir\":\"" + EscapeJson(_lastBridgeExportDir) + "\",\"manifestPath\":\"" + EscapeJson(mp) + "\"}";
                        }
                        doneSignal.Close();
                    }
                    else
                    {
                        statusCode = 404;
                    }

                    byte[] body = Encoding.UTF8.GetBytes(respJson);
                    string header = "HTTP/1.1 " + statusCode + " OK\r\n"
                        + "Content-Type: application/json; charset=utf-8\r\n"
                        + "Content-Length: " + body.Length + "\r\n"
                        + "Connection: close\r\n\r\n";
                    byte[] hBytes = Encoding.UTF8.GetBytes(header);
                    stream.Write(hBytes, 0, hBytes.Length);
                    stream.Write(body, 0, body.Length);
                }
            }
            catch { }
        }

        private T RunOnMainThreadSync<T>(Func<T> fn, int timeoutMs)
        {
            T result = default(T);
            Exception captured = null;
            using (ManualResetEvent mre = new ManualResetEvent(false))
            {
                lock (_bridgeLock)
                {
                    _bridgeQueue.Enqueue(delegate()
                    {
                        try { result = fn(); }
                        catch (Exception ex) { captured = ex; }
                        finally { mre.Set(); }
                    });
                }
                if (!mre.WaitOne(timeoutMs))
                    throw new TimeoutException("MainThread timeout");
            }
            if (captured != null) throw captured;
            return result;
        }

        private static int ParseQueryInt(string query, string key, int defVal)
        {
            if (string.IsNullOrEmpty(query)) return defVal;
            string[] pairs = query.Split('&');
            for (int i = 0; i < pairs.Length; i++)
            {
                string[] kv = pairs[i].Split('=');
                if (kv.Length == 2 && kv[0] == key)
                {
                    int v;
                    if (int.TryParse(kv[1], out v)) return v;
                }
            }
            return defVal;
        }

        private string BuildSceneJson()
        {
            RefreshActiveCharacter();
            StringBuilder sb = new StringBuilder();
            sb.Append("{\"ok\":true,\"characters\":[");
            for (int i = 0; i < _sceneCharas.Count; i++)
            {
                ChaControl c = _sceneCharas[i];
                if (c == null) continue;
                if (i > 0) sb.Append(",");
                string cname = c.chaFile != null && c.chaFile.parameter != null ? c.chaFile.parameter.fullname : c.name;
                sb.Append("{\"index\":").Append(i)
                  .Append(",\"name\":\"").Append(EscapeJson(cname)).Append("\"")
                  .Append(",\"sex\":").Append(c.sex)
                  .Append(",\"isStudio\":false}");
            }
            sb.Append("],\"props\":[");
            List<GameObject> props = FindSceneProps();
            for (int i = 0; i < props.Count; i++)
            {
                GameObject p = props[i];
                if (i > 0) sb.Append(",");
                sb.Append("{\"id\":").Append(p.GetInstanceID())
                  .Append(",\"name\":\"").Append(EscapeJson(p.name)).Append("\"")
                  .Append(",\"studioWorldTransform\":[")
                  .Append(p.transform.position.x.ToString("R", CultureInfo.InvariantCulture)).Append(",")
                  .Append(p.transform.position.y.ToString("R", CultureInfo.InvariantCulture)).Append(",")
                  .Append(p.transform.position.z.ToString("R", CultureInfo.InvariantCulture)).Append("]}");
            }
            sb.Append("]}");
            return sb.ToString();
        }

        private List<GameObject> FindSceneProps()
        {
            List<GameObject> list = new List<GameObject>();
            try
            {
                GameObject[] all = UnityEngine.Object.FindObjectsOfType<GameObject>();
                for (int i = 0; i < all.Length; i++)
                {
                    GameObject go = all[i];
                    if (go == null || !go.activeInHierarchy) continue;
                    if (go.transform.parent != null) continue;
                    if (go.GetComponentInChildren<ChaControl>() != null) continue;
                    if (go.GetComponentInChildren<SkinnedMeshRenderer>() != null || go.GetComponentInChildren<MeshRenderer>() != null)
                    {
                        if (go.name.Contains("Studio") || go.name.Contains("item") || go.name.Contains("Item") || go.name.Contains("cha") == false)
                        {
                            if (!go.name.StartsWith("Main Camera") && !go.name.StartsWith("Directional") && !go.name.StartsWith("BepInEx"))
                                list.Add(go);
                        }
                    }
                }
            }
            catch { }
            return list;
        }

        private string StartBridgeCharacterExport(int index, ManualResetEvent doneSignal)
        {
            if (_isExporting) return "exporter busy";
            RefreshActiveCharacter();
            if (_sceneCharas.Count == 0) return "no character in scene";
            if (index < 0 || index >= _sceneCharas.Count) index = 0;
            _selectedCharaIdx = index;
            _cachedChara = _sceneCharas[index];
            List<int> slots = new List<int>();
            slots.Add(_cachedChara.fileStatus != null ? _cachedChara.fileStatus.coordinateType : 0);
            StartCoroutine(ExportRoutine(_cachedChara, slots, doneSignal));
            return "";
        }

        private string StartBridgePropExport(int instanceId, ManualResetEvent doneSignal)
        {
            if (_isExporting) return "exporter busy";
            List<GameObject> props = FindSceneProps();
            GameObject target = null;
            for (int i = 0; i < props.Count; i++)
            {
                if (props[i].GetInstanceID() == instanceId) { target = props[i]; break; }
            }
            if (target == null && props.Count > 0) target = props[0];
            if (target == null) return "prop not found";
            string outDir = Path.Combine(_exportRootDir.Value, DateTime.Now.ToString("yyyyMMdd_HHmmss", CultureInfo.InvariantCulture) + "_Prop_" + SanitizeFileName(target.name));
            Directory.CreateDirectory(outDir);
            StartCoroutine(ExportPropRoutine(target, outDir, doneSignal));
            return "";
        }

        private IEnumerator ExportPropRoutine(GameObject propObj, string outDir, ManualResetEvent doneSignal)
        {
            _isExporting = true;
            _lastBridgeExportError = "";
            yield return null;
            try
            {
                Directory.CreateDirectory(outDir);
                Directory.CreateDirectory(Path.Combine(outDir, "meshes"));
                Directory.CreateDirectory(Path.Combine(outDir, "textures"));

                Transform rootTr = propObj.transform;
                Matrix4x4 worldToProp = Matrix4x4.TRS(rootTr.position, rootTr.rotation, Vector3.one).inverse;
                Quaternion invPropRot = Quaternion.Inverse(rootTr.rotation);

                MaterialRegistry matReg = new MaterialRegistry
                {
                    OutDir = outDir,
                    ExportTextures = _exportTextures.Value
                };
                BoneCollector boneCol = new BoneCollector
                {
                    TopRoot = rootTr,
                    WorldToChar = worldToProp,
                    InvCharRot = invPropRot
                };

                Transform[] allTrs = propObj.GetComponentsInChildren<Transform>(true);
                for (int i = 0; i < allTrs.Length; i++)
                {
                    if (allTrs[i] != null) boneCol.AddBoneWithAncestors(allTrs[i]);
                }

                List<ExportedPartInfo> parts = new List<ExportedPartInfo>();
                Renderer[] rends = propObj.GetComponentsInChildren<Renderer>(true);
                int meshCounter = 0;
                for (int i = 0; i < rends.Length; i++)
                {
                    Renderer r = rends[i];
                    if (r == null || !r.enabled || !r.gameObject.activeInHierarchy) continue;
                    if (ShouldSkipRenderer(r)) continue;
                    meshCounter++;
                    string partId = string.Format(CultureInfo.InvariantCulture, "prop_{0:D3}_{1}", meshCounter, SanitizeFileName(r.gameObject.name));
                    ExportedPartInfo info = ExportRenderer(r, partId, "Prop", "item", -1, -1, outDir, worldToProp, matReg, boneCol, _exportBlendShapes.Value);
                    if (info != null) parts.Add(info);
                }

                WriteSkeletonJson(boneCol, Path.Combine(outDir, "skeleton.json"));
                string materialsJson = "{\n  \"materials\": [\n" + string.Join(",\n", matReg.MaterialJsonList.ToArray()) + "\n  ]\n}\n";
                File.WriteAllText(Path.Combine(outDir, "materials.json"), materialsJson, new UTF8Encoding(false));

                string manifestJson = string.Format(
                    CultureInfo.InvariantCulture,
                    "{{\n  \"format\": \"kk_maya_prop_v1\",\n  \"kind\": \"prop\",\n  \"exporter\": \"{0} v{1}\",\n  \"propName\": \"{2}\",\n  \"studioWorldTransform\": {{\"pos\":[{3},{4},{5}],\"rot\":[{6},{7},{8},{9}]}},\n  \"skeleton\": \"skeleton.json\",\n  \"materials\": \"materials.json\",\n  \"parts\": [\n{10}\n  ]\n}}\n",
                    EscapeJson(PluginName),
                    EscapeJson(Version),
                    EscapeJson(propObj.name),
                    rootTr.position.x.ToString("R", CultureInfo.InvariantCulture),
                    rootTr.position.y.ToString("R", CultureInfo.InvariantCulture),
                    rootTr.position.z.ToString("R", CultureInfo.InvariantCulture),
                    rootTr.rotation.x.ToString("R", CultureInfo.InvariantCulture),
                    rootTr.rotation.y.ToString("R", CultureInfo.InvariantCulture),
                    rootTr.rotation.z.ToString("R", CultureInfo.InvariantCulture),
                    rootTr.rotation.w.ToString("R", CultureInfo.InvariantCulture),
                    string.Join(",\n", parts.Select(p => PartInfoToJson(p, "    ")).ToArray())
                );
                File.WriteAllText(Path.Combine(outDir, "kk_maya_manifest.json"), manifestJson, new UTF8Encoding(false));
                _lastExportDir = outDir;
                _lastBridgeExportDir = outDir;
                _statusMsg = "LiveBridge Prop 导出完成: " + propObj.name;
            }
            catch (Exception ex)
            {
                _lastBridgeExportError = ex.Message;
                Log.LogError("[LiveBridge] Prop export failed: " + ex);
            }
            finally
            {
                _isExporting = false;
                if (doneSignal != null) doneSignal.Set();
            }
        }

        #endregion
    }
}
