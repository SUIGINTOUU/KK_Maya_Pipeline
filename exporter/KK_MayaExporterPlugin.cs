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
using UnityEngine.SceneManagement;

[assembly: AssemblyTitle("KK_MayaExporter")]
[assembly: AssemblyProduct("KK_MayaExporter")]
[assembly: AssemblyVersion("5.1.1.5")]
[assembly: AssemblyFileVersion("5.1.1.5")]

namespace KK_MayaExporter
{
    [BepInPlugin(GUID, PluginName, Version)]
    public partial class KK_MayaExporterPlugin : BaseUnityPlugin
    {
        public const string GUID = "com.local.kk.mayaexporter";
        public const string PluginName = "KK_MayaExporter";
        public const string Version = "5.1.1.5";

        private ConfigEntry<int> _bridgePort;
        private TcpListener _bridgeListener;
        private Thread _bridgeThread;
        private volatile bool _bridgeRunning;
        private readonly Queue<Action> _bridgeQueue = new Queue<Action>();
        private readonly object _bridgeLock = new object();
        private readonly object _bridgeStateLock = new object();
        private string _lastBridgeExportDir = "";
        private string _lastBridgeExportError = "";
        private string _lastBridgeExportFile = "";
        private int _lastBridgeExportCount = 0;
        private string _lastBridgeExportMetaJson = "";
        private string _bridgeActiveTask = "";
        private string _bridgePhase = "idle";
        private string _bridgeActiveRequestId = "";
        private int _bridgeRequestSeq = 0;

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
        private ConfigEntry<bool> _exportInactiveVariants;
        private ConfigEntry<bool> _exportCurrentSlotOnly;
        private ConfigEntry<bool> _showOnStart;

        private bool _uiVisible;
        private bool _isExporting;
        private bool _sceneBatchRunning = false;
        private bool _isDestroyed = false;
        private bool _isMouseOverWindow = false;
        private bool _isDraggingWindow = false;
        private float _lastCamScanTime = -10f;
        private readonly List<CameraHookEntry> _hookedCameras = new List<CameraHookEntry>();
        private Rect _winRect = new Rect(40, 80, 510, 770);
        private string _statusMsg = "就绪：Live Bridge v3 已启动 (F7 开关调试面板)。v4.3 支持手势预设、Pose 采样、可选 PBR 参数与在线检视。";
        private string _lastExportDir = "";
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
            "_MainTex", "_BakedMainTex", "_MainTex2", "_MainTex3", "_BaseMap", "_overtex1", "_overtex2", "_overtex3",
            "_LineMask", "_NormalMap", "_NormalMapDetail", "_BumpMap", "_DetailNormalMap",
            "_AlphaMask", "_AlphaTex", "_ColorMask", "_DetailMainTex", "_DetailAlbedoMap", "_DetailTex",
            "_DetailMask", "_MaskTex", "_MaskMap", "_Mask", "_Mask1", "_Mask2",
            "_HairGloss", "_GlossMap", "_expression", "_MatCap", "_MatCapMask", "_Ramp", "_ShadowMap",
            "_PatternMask1", "_PatternMask2", "_PatternMask3", "_LiquidMask",
            "_HeightMap", "_ParallaxMap", "_SubsurfaceMask", "_TranslucencyMap", "_ReflectTex",
            "_Texture1", "_Texture2", "_Texture3", "_Texture4", "_Texture5", "_Texture6", "_Texture7",
            "_OverTex1", "_OverTex2", "_OverTex3",
            "_EmissionMap", "_MetallicGlossMap", "_SpecGlossMap", "_OcclusionMap", "_NoiseTex", "_DissolveTex",
            "_MatCap_Sampler", "_Set_MatcapMask", "_NormalMapForMatCap", "_Emissive_Tex",
            "_HighColor_Tex", "_Set_HighColorMask", "_Set_RimLightMask",
            "_1st_ShadeMap", "_2nd_ShadeMap", "_ShadingGradeMap", "_OutlineTex"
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
            _exportInactiveVariants = Config.Bind("Export", "ExportInactiveVariants", true, "导出道具隐藏变体/子件 (标记 active=false)");
            _exportCurrentSlotOnly = Config.Bind("Export", "ExportCurrentSlotOnly", false, "仅导出角色当前穿着的 1 个服装槽位 (单人导出与场景批量导出通用)");
            _showOnStart = Config.Bind("UI", "ShowOnStart", false, "启动时自动显示面板");
            _bridgePort = Config.Bind("LiveBridge", "Port", 17890, "Maya Live Bridge 本地监听端口");
            _uiVisible = _showOnStart.Value;
            SceneManager.sceneLoaded += OnSceneLoaded;
            SceneManager.sceneUnloaded += OnSceneUnloaded;
            SceneManager.activeSceneChanged += OnActiveSceneChanged;
            StartBridgeServer();
        }

        private void OnDisable()
        {
            _isMouseOverWindow = false;
            _isDraggingWindow = false;
            ReleaseAllCameraHooks();
        }

        private void OnDestroy()
        {
            _isDestroyed = true;
            _uiVisible = false;
            _isMouseOverWindow = false;
            _isDraggingWindow = false;
            SceneManager.sceneLoaded -= OnSceneLoaded;
            SceneManager.sceneUnloaded -= OnSceneUnloaded;
            SceneManager.activeSceneChanged -= OnActiveSceneChanged;
            ReleaseAllCameraHooks();
            StopBridgeServer();
        }

        private void OnSceneLoaded(Scene scene, LoadSceneMode mode)
        {
            _isMouseOverWindow = false;
            _isDraggingWindow = false;
            ReleaseAllCameraHooks();
        }

        private void OnSceneUnloaded(Scene scene)
        {
            _isMouseOverWindow = false;
            _isDraggingWindow = false;
            ReleaseAllCameraHooks();
        }

        private void OnActiveSceneChanged(Scene prevScene, Scene nextScene)
        {
            _isMouseOverWindow = false;
            _isDraggingWindow = false;
            ReleaseAllCameraHooks();
        }

        private bool IsExporterBusy()
        {
            return _isExporting || _batchRunning || _sceneBatchRunning;
        }

        private class CameraHookEntry
        {
            public UnityEngine.Object CameraObj;
            public BaseCameraControl BaseCam;
            public BaseCameraControl.NoCtrlFunc BaseOrigNo;
            public BaseCameraControl.NoCtrlFunc BaseOrigZoom;
            public BaseCameraControl.NoCtrlFunc BaseWrapNo;
            public BaseCameraControl.NoCtrlFunc BaseWrapZoom;

            public BaseCameraControl_Ver2 Ver2Cam;
            public BaseCameraControl_Ver2.NoCtrlFunc Ver2OrigNo;
            public BaseCameraControl_Ver2.NoCtrlFunc Ver2OrigZoom;
            public BaseCameraControl_Ver2.NoCtrlFunc Ver2WrapNo;
            public BaseCameraControl_Ver2.NoCtrlFunc Ver2WrapZoom;

            public Studio.CameraControl StudioCam;
            public Studio.CameraControl.NoCtrlFunc StudioOrigNo;
            public Studio.CameraControl.NoCtrlFunc StudioOrigZoom;
            public Studio.CameraControl.NoCtrlFunc StudioWrapNo;
            public Studio.CameraControl.NoCtrlFunc StudioWrapZoom;
        }

        private bool ShouldBlockCameraInput()
        {
            if (_isDestroyed || !_uiVisible) return false;
            if (!Input.GetMouseButton(0)) _isDraggingWindow = false;
            Vector2 guiMouse = new Vector2(Input.mousePosition.x, Screen.height - Input.mousePosition.y);
            bool overNow = _winRect.Contains(guiMouse);
            return overNow || _isDraggingWindow;
        }

        private bool HasCameraHook(UnityEngine.Object camObj)
        {
            for (int i = 0; i < _hookedCameras.Count; i++)
            {
                if (_hookedCameras[i].CameraObj == camObj) return true;
            }
            return false;
        }

        private void HookBaseCamera(BaseCameraControl cam)
        {
            if (cam == null || HasCameraHook(cam)) return;
            BaseCameraControl.NoCtrlFunc origNo = cam.NoCtrlCondition;
            BaseCameraControl.NoCtrlFunc origZoom = cam.ZoomCondition;
            BaseCameraControl.NoCtrlFunc wrapNo = delegate
            {
                return ShouldBlockCameraInput() || (origNo != null && origNo());
            };
            BaseCameraControl.NoCtrlFunc wrapZoom = delegate
            {
                return !ShouldBlockCameraInput() && (origZoom == null || origZoom());
            };
            cam.NoCtrlCondition = wrapNo;
            cam.ZoomCondition = wrapZoom;
            _hookedCameras.Add(new CameraHookEntry
            {
                CameraObj = cam,
                BaseCam = cam,
                BaseOrigNo = origNo,
                BaseOrigZoom = origZoom,
                BaseWrapNo = wrapNo,
                BaseWrapZoom = wrapZoom
            });
        }

        private void HookVer2Camera(BaseCameraControl_Ver2 cam)
        {
            if (cam == null || HasCameraHook(cam)) return;
            BaseCameraControl_Ver2.NoCtrlFunc origNo = cam.NoCtrlCondition;
            BaseCameraControl_Ver2.NoCtrlFunc origZoom = cam.ZoomCondition;
            BaseCameraControl_Ver2.NoCtrlFunc wrapNo = delegate
            {
                return ShouldBlockCameraInput() || (origNo != null && origNo());
            };
            BaseCameraControl_Ver2.NoCtrlFunc wrapZoom = delegate
            {
                return !ShouldBlockCameraInput() && (origZoom == null || origZoom());
            };
            cam.NoCtrlCondition = wrapNo;
            cam.ZoomCondition = wrapZoom;
            _hookedCameras.Add(new CameraHookEntry
            {
                CameraObj = cam,
                Ver2Cam = cam,
                Ver2OrigNo = origNo,
                Ver2OrigZoom = origZoom,
                Ver2WrapNo = wrapNo,
                Ver2WrapZoom = wrapZoom
            });
        }

        private void HookStudioCamera(Studio.CameraControl cam)
        {
            if (cam == null || HasCameraHook(cam)) return;
            Studio.CameraControl.NoCtrlFunc origNo = cam.noCtrlCondition;
            Studio.CameraControl.NoCtrlFunc origZoom = cam.zoomCondition;
            Studio.CameraControl.NoCtrlFunc wrapNo = delegate
            {
                return ShouldBlockCameraInput() || (origNo != null && origNo());
            };
            Studio.CameraControl.NoCtrlFunc wrapZoom = delegate
            {
                return !ShouldBlockCameraInput() && (origZoom == null || origZoom());
            };
            cam.noCtrlCondition = wrapNo;
            cam.zoomCondition = wrapZoom;
            _hookedCameras.Add(new CameraHookEntry
            {
                CameraObj = cam,
                StudioCam = cam,
                StudioOrigNo = origNo,
                StudioOrigZoom = origZoom,
                StudioWrapNo = wrapNo,
                StudioWrapZoom = wrapZoom
            });
        }

        private void EnsureCameraHooksInstalled()
        {
            for (int i = _hookedCameras.Count - 1; i >= 0; i--)
            {
                if (_hookedCameras[i].CameraObj == null)
                    _hookedCameras.RemoveAt(i);
            }

            try
            {
                if (Studio.Studio.IsInstance() && Studio.Studio.Instance != null && Studio.Studio.Instance.cameraCtrl != null)
                    HookStudioCamera(Studio.Studio.Instance.cameraCtrl);
            }
            catch { }

            try
            {
                Studio.CameraControl[] scs = UnityEngine.Object.FindObjectsOfType<Studio.CameraControl>();
                if (scs != null)
                {
                    for (int i = 0; i < scs.Length; i++) HookStudioCamera(scs[i]);
                }
            }
            catch { }

            try
            {
                BaseCameraControl_Ver2[] v2s = UnityEngine.Object.FindObjectsOfType<BaseCameraControl_Ver2>();
                if (v2s != null)
                {
                    for (int i = 0; i < v2s.Length; i++) HookVer2Camera(v2s[i]);
                }
            }
            catch { }

            try
            {
                BaseCameraControl[] bcs = UnityEngine.Object.FindObjectsOfType<BaseCameraControl>();
                if (bcs != null)
                {
                    for (int i = 0; i < bcs.Length; i++) HookBaseCamera(bcs[i]);
                }
            }
            catch { }
        }

        private void ReleaseAllCameraHooks()
        {
            for (int i = 0; i < _hookedCameras.Count; i++)
            {
                CameraHookEntry e = _hookedCameras[i];
                try
                {
                    if (e.BaseCam != null)
                    {
                        if (e.BaseCam.NoCtrlCondition == e.BaseWrapNo) e.BaseCam.NoCtrlCondition = e.BaseOrigNo;
                        if (e.BaseCam.ZoomCondition == e.BaseWrapZoom) e.BaseCam.ZoomCondition = e.BaseOrigZoom;
                    }
                    if (e.Ver2Cam != null)
                    {
                        if (e.Ver2Cam.NoCtrlCondition == e.Ver2WrapNo) e.Ver2Cam.NoCtrlCondition = e.Ver2OrigNo;
                        if (e.Ver2Cam.ZoomCondition == e.Ver2WrapZoom) e.Ver2Cam.ZoomCondition = e.Ver2OrigZoom;
                    }
                    if (e.StudioCam != null)
                    {
                        if (e.StudioCam.noCtrlCondition == e.StudioWrapNo) e.StudioCam.noCtrlCondition = e.StudioOrigNo;
                        if (e.StudioCam.zoomCondition == e.StudioWrapZoom) e.StudioCam.zoomCondition = e.StudioOrigZoom;
                    }
                }
                catch { }
            }
            _hookedCameras.Clear();
        }

        private static Rect ClampWindowRectToScreen(Rect r)
        {
            float sw = Mathf.Max(320f, Screen.width);
            float sh = Mathf.Max(240f, Screen.height);
            r.width = Mathf.Min(r.width, sw);
            r.height = Mathf.Min(r.height, sh);
            float maxX = Mathf.Max(0f, sw - r.width);
            float maxY = Mathf.Max(0f, sh - r.height);
            r.x = Mathf.Clamp(r.x, 0f, maxX);
            r.y = Mathf.Clamp(r.y, 0f, maxY);
            return r;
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
                if (_uiVisible)
                {
                    RefreshActiveCharacter();
                    _lastCamScanTime = -10f;
                    EnsureCameraHooksInstalled();
                }
                else
                {
                    _isMouseOverWindow = false;
                    _isDraggingWindow = false;
                    ReleaseAllCameraHooks();
                }
            }
            if (_uiVisible)
            {
                Vector2 guiMouse = new Vector2(Input.mousePosition.x, Screen.height - Input.mousePosition.y);
                _isMouseOverWindow = _winRect.Contains(guiMouse);
                if (!Input.GetMouseButton(0)) _isDraggingWindow = false;
                if ((_isMouseOverWindow || _isDraggingWindow)
                    && (_hookedCameras.Count == 0 || (Time.unscaledTime - _lastCamScanTime) > 0.5f))
                {
                    _lastCamScanTime = Time.unscaledTime;
                    EnsureCameraHooksInstalled();
                }
            }
            else if (_hookedCameras.Count > 0)
            {
                _isMouseOverWindow = false;
                _isDraggingWindow = false;
                ReleaseAllCameraHooks();
            }
        }

        private void OnGUI()
        {
            if (!_uiVisible) return;
            _winRect = ClampWindowRectToScreen(_winRect);
            _winRect = GUI.Window(98766, _winRect, DrawWindow, PluginName + " v" + Version + " (KK -> Maya)");
            _winRect = ClampWindowRectToScreen(_winRect);

            Event ev = Event.current;
            if (ev != null)
            {
                bool over = _winRect.Contains(ev.mousePosition);
                _isMouseOverWindow = over;
                Rect titleBar = new Rect(_winRect.x, _winRect.y, _winRect.width, 28f);
                if (ev.type == EventType.MouseDown && ev.button == 0 && titleBar.Contains(ev.mousePosition))
                    _isDraggingWindow = true;
                else if (ev.type == EventType.MouseUp)
                    _isDraggingWindow = false;

                if (over && (ev.type == EventType.ScrollWheel
                    || ev.type == EventType.MouseDown
                    || ev.type == EventType.MouseUp
                    || ev.type == EventType.MouseDrag))
                {
                    ev.Use();
                }
            }
        }

        private void DrawWindow(int id)
        {
            bool busy = IsExporterBusy();
            GUILayout.BeginVertical();
            int port = _bridgePort != null ? _bridgePort.Value : 17890;
            GUILayout.BeginHorizontal();
            GUILayout.Label("Live Bridge: http://127.0.0.1:" + port + " (F7 开关)");
            if (GUILayout.Button("关闭", GUILayout.Width(48)))
            {
                _uiVisible = false;
                _isMouseOverWindow = false;
                _isDraggingWindow = false;
                ReleaseAllCameraHooks();
            }
            GUILayout.EndHorizontal();

            GUILayout.BeginHorizontal();
            string sexTag = (_cachedChara != null) ? (_cachedChara.sex == 0 ? " [男]" : " [女]") : "";
            string countTag = string.Format(
                CultureInfo.InvariantCulture,
                " | 场景角色: {0} 人{1}",
                _sceneCharas.Count,
                _sceneCharas.Count > 0 ? string.Format(CultureInfo.InvariantCulture, " ({0}/{1})", _selectedCharaIdx + 1, _sceneCharas.Count) : ""
            );
            string charLabel = _cachedChara != null ? (GetCharacterName(_cachedChara) + sexTag + countTag) : ("(未检测到角色)" + countTag);
            GUILayout.Label("当前角色: " + charLabel);
            GUI.enabled = !busy;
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
            GUI.enabled = (!busy && _cachedChara != null);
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
            GUILayout.Label("手动导出 / 单独导出配置 (支持离线直接选文件):");
            bool curOnly = _exportCurrentSlotOnly != null && _exportCurrentSlotOnly.Value;
            GUI.enabled = !busy;
            bool newCurOnly = GUILayout.Toggle(curOnly, " 仅导出当前服装 (跳过其余服装槽位，单人与场景批导通用)");
            if (_exportCurrentSlotOnly != null && newCurOnly != _exportCurrentSlotOnly.Value)
                _exportCurrentSlotOnly.Value = newCurOnly;
            curOnly = newCurOnly;

            GUILayout.BeginHorizontal();
            GUI.enabled = (!busy && _cachedChara != null);
            string singleBtnLbl = curOnly ? "手动导出当前角色 (仅当前服装)" : "手动导出当前角色 (全槽位)";
            if (GUILayout.Button(singleBtnLbl, GUILayout.Height(26))) StartExport(null);
            if (GUILayout.Button("仅导出当前服装", GUILayout.Width(120), GUILayout.Height(26))) StartExport(true);
            GUI.enabled = true;
            GUILayout.EndHorizontal();

            GUI.enabled = (!busy && _sceneCharas.Count > 0);
            string allBtnLbl = string.Format(
                CultureInfo.InvariantCulture,
                "按顺序导出场景全部角色 ({0} 人 · {1})",
                _sceneCharas.Count,
                curOnly ? "仅当前服装" : "全槽位"
            );
            if (GUILayout.Button(allBtnLbl, GUILayout.Height(26))) StartExportAllSceneCharacters();
            GUI.enabled = (!busy && _cachedChara != null);
            GUILayout.BeginHorizontal();
            if (GUILayout.Button("导出渲染配置")) ManualExportRenderProfile();
            if (GUILayout.Button("导出当前姿势")) ManualExportCurrentPose();
            if (GUILayout.Button("导出全部手势")) ManualExportHandPresets();
            GUILayout.EndHorizontal();
            GUILayout.BeginHorizontal();
            if (GUILayout.Button("导出动作片段")) ManualExportAnimeClip();
            if (GUILayout.Button("导出当前机位")) ManualExportCamera();
            if (GUILayout.Button("导出整场布局")) ManualExportLayout();
            GUI.enabled = true;
            if (GUILayout.Button("打开导出目录")) OpenExportFolder();
            GUILayout.EndHorizontal();

            DrawBatchExportSection();

            GUILayout.Space(6);
            bool newDbg = GUILayout.Toggle(_intimateDebugEnabled, " 启用游戏端隐私部位实时调试 (用于对比 Maya)");
            if (newDbg != _intimateDebugEnabled)
            {
                _intimateDebugEnabled = newDbg;
                if (!_intimateDebugEnabled) ResetIntimateDebug(false);
            }

            GUI.enabled = (_intimateDebugEnabled && !busy && _cachedChara != null);
            _dbgVaginaOpen = DrawDbgSlider("私处整体开合 (VaginaOpen)", _dbgVaginaOpen, 0f, 1f);
            _dbgCanalOpen = DrawDbgSlider("内部通道扩张 (Tongdao_Kaihe)", _dbgCanalOpen, 0f, 1f);
            _dbgLabiaL = DrawDbgSlider("左侧拨开 (LabiaSpreadL)", _dbgLabiaL, 0f, 1f);
            _dbgLabiaR = DrawDbgSlider("右侧拨开 (LabiaSpreadR)", _dbgLabiaR, 0f, 1f);
            _dbgAnusOpen = DrawDbgSlider("后庭开合 (AnusOpen)", _dbgAnusOpen, 0f, 1f);
            _dbgNipplePush = DrawDbgSlider("乳头挺立/内收 (NipplePush)", _dbgNipplePush, -1f, 1f);
            if (GUILayout.Button("全部归零并恢复骨骼", GUILayout.Height(26))) ResetIntimateDebug(true);
            GUI.enabled = true;

            if (_exportInactiveVariants != null)
            {
                _exportInactiveVariants.Value = GUILayout.Toggle(_exportInactiveVariants.Value, " 导出道具隐藏变体/子件 (active=false)");
            }
            GUILayout.Space(4);
            GUILayout.Label("Live Bridge / 调试日志:");
            _logScrollPos = GUILayout.BeginScrollView(_logScrollPos, GUILayout.Height(110));
            GUILayout.TextArea(_statusMsg, GUILayout.ExpandHeight(true));
            GUILayout.EndScrollView();

            GUILayout.EndVertical();
            GUI.DragWindow(new Rect(0f, 0f, 10000f, 26f));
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
            if (!_intimateDebugEnabled || IsExporterBusy() || _cachedChara == null) return;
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
            for (int s = 0; s < _dbgBodySmrs.Count; s++)
            {
                SkinnedMeshRenderer smr = _dbgBodySmrs[s];
                if (smr == null || smr.sharedMesh == null) continue;
                int bcnt = smr.sharedMesh.blendShapeCount;
                for (int b = 0; b < bcnt; b++)
                {
                    string bn = smr.sharedMesh.GetBlendShapeName(b).ToLowerInvariant();
                    if (bn.Contains("vagina_open") || bn.Contains("vagina.open") || bn.Contains("kupa"))
                        smr.SetBlendShapeWeight(b, 0f);
                }
            }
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

        private static List<int> ResolveSlotsForCharacter(ChaControl cha, bool currentSlotOnly)
        {
            List<int> slots = new List<int>();
            int slotCount = 7;
            if (cha != null && cha.chaFile != null && cha.chaFile.coordinate != null && cha.chaFile.coordinate.Length > 0)
                slotCount = cha.chaFile.coordinate.Length;
            int curSlot = (cha != null && cha.fileStatus != null) ? cha.fileStatus.coordinateType : 0;
            if (curSlot < 0 || curSlot >= slotCount) curSlot = 0;

            if (currentSlotOnly)
            {
                slots.Add(curSlot);
                return slots;
            }
            for (int i = 0; i < slotCount; i++) slots.Add(i);
            return slots;
        }

        private void StartExport()
        {
            StartExport(null);
        }

        private void StartExport(bool? forceCurrentOnly)
        {
            if (IsExporterBusy()) return;
            if (_cachedChara == null) RefreshActiveCharacter();
            if (_cachedChara == null)
            {
                SetStatus("未找到激活角色，无法导出。");
                return;
            }

            bool onlyCur = forceCurrentOnly.HasValue
                ? forceCurrentOnly.Value
                : (_exportCurrentSlotOnly != null && _exportCurrentSlotOnly.Value);
            List<int> slotsToExport = ResolveSlotsForCharacter(_cachedChara, onlyCur);
            StartCoroutine(ExportRoutine(_cachedChara, slotsToExport));
        }

        private void StartExportAllSceneCharacters()
        {
            if (IsExporterBusy()) return;
            RefreshActiveCharacter();
            if (_sceneCharas.Count == 0)
            {
                SetStatus("场景中未检测到已初始化的有效角色，无法批量导出。");
                return;
            }
            List<ChaControl> targets = new List<ChaControl>(_sceneCharas);
            bool onlyCur = (_exportCurrentSlotOnly != null && _exportCurrentSlotOnly.Value);
            StartCoroutine(ExportAllSceneCharactersRoutine(targets, onlyCur));
        }

        private IEnumerator ExportAllSceneCharactersRoutine(List<ChaControl> targets, bool currentSlotOnly)
        {
            _sceneBatchRunning = true;
            int total = targets.Count;
            int okCount = 0;
            int failCount = 0;
            string stamp = DateTime.Now.ToString("yyyyMMdd_HHmmss", CultureInfo.InvariantCulture);
            string batchId = stamp + "_SceneAll_" + total.ToString(CultureInfo.InvariantCulture) + "Chars";
            string batchRoot = Path.Combine(_exportRootDir.Value, batchId);
            string modeDesc = currentSlotOnly ? "仅当前服装" : "全槽位";

            try
            {
                Directory.CreateDirectory(batchRoot);
                Log.LogInfo(string.Format(
                    CultureInfo.InvariantCulture,
                    "[KK_MayaExporter] 开始按顺序导出场景全部角色: 共 {0} 人 ({1}) -> {2}",
                    total, modeDesc, batchRoot
                ));

                for (int i = 0; i < total; i++)
                {
                    ChaControl cha = targets[i];
                    if (!IsValidInitializedChaControl(cha))
                    {
                        failCount++;
                        string skipMsg = string.Format(
                            CultureInfo.InvariantCulture,
                            "[{0}/{1}] 跳过无效/已销毁角色",
                            i + 1, total
                        );
                        SetStatus(skipMsg);
                        Log.LogWarning("[KK_MayaExporter] " + skipMsg);
                        continue;
                    }

                    string charName = GetCharacterName(cha);
                    string safeName = SanitizeFileName(charName);
                    string subDir = Path.Combine(
                        batchRoot,
                        string.Format(CultureInfo.InvariantCulture, "{0:D2}_{1}", i + 1, safeName)
                    );
                    List<int> slots = ResolveSlotsForCharacter(cha, currentSlotOnly);
                    string progMsg = string.Format(
                        CultureInfo.InvariantCulture,
                        "[{0}/{1}] 正在导出 {2} ({3}, {4} 个槽位)...",
                        i + 1, total, charName, modeDesc, slots.Count
                    );
                    SetStatus(progMsg);
                    Log.LogInfo("[KK_MayaExporter] " + progMsg);

                    CharacterSnapshot backupSnap = null;
                    try { backupSnap = CaptureSnapshot(cha); }
                    catch { backupSnap = null; }

                    _overrideNextExportDir = subDir;
                    _activeSourceCardContext = new SourceCardContext
                    {
                        LoadedVia = "scene_batch",
                        BatchId = batchId
                    };
                    _lastBridgeExportError = "";

                    bool threw = false;
                    string errMsg = "";
                    IEnumerator inner = ExportRoutine(cha, slots, null);
                    while (true)
                    {
                        bool hasNext = false;
                        object current = null;
                        try
                        {
                            hasNext = inner.MoveNext();
                            if (hasNext) current = inner.Current;
                        }
                        catch (Exception ex)
                        {
                            threw = true;
                            errMsg = ex.Message;
                            Log.LogError(string.Format(
                                CultureInfo.InvariantCulture,
                                "[KK_MayaExporter] [{0}/{1}] 导出异常 {2}: {3}",
                                i + 1, total, charName, ex
                            ));
                            break;
                        }
                        if (!hasNext) break;
                        yield return current;
                    }

                    if (threw)
                    {
                        _isExporting = false;
                        if (backupSnap != null && cha != null)
                        {
                            yield return StartCoroutine(RestoreSnapshot(cha, backupSnap));
                        }
                        failCount++;
                        SetStatus(string.Format(
                            CultureInfo.InvariantCulture,
                            "[{0}/{1}] 导出失败 {2}: {3}（已恢复角色状态，继续下一个）",
                            i + 1, total, charName, errMsg
                        ));
                    }
                    else if (!string.IsNullOrEmpty(_lastBridgeExportError))
                    {
                        failCount++;
                        Log.LogError(string.Format(
                            CultureInfo.InvariantCulture,
                            "[KK_MayaExporter] [{0}/{1}] 导出失败 {2}: {3}",
                            i + 1, total, charName, _lastBridgeExportError
                        ));
                    }
                    else
                    {
                        okCount++;
                        Log.LogInfo(string.Format(
                            CultureInfo.InvariantCulture,
                            "[KK_MayaExporter] [{0}/{1}] 导出成功 {2} -> {3}",
                            i + 1, total, charName, subDir
                        ));
                    }
                    yield return null;
                }
            }
            finally
            {
                _sceneBatchRunning = false;
                _isExporting = false;
                _overrideNextExportDir = "";
                _activeSourceCardContext = null;
            }

            _lastExportDir = batchRoot;
            string doneMsg = string.Format(
                CultureInfo.InvariantCulture,
                "场景全部角色导出完成: 成功 {0} / 失败 {1} (共 {2} 人, {3})\n输出目录: {4}",
                okCount, failCount, total, modeDesc, batchRoot
            );
            SetStatus(doneMsg);
            Log.LogInfo("[KK_MayaExporter] " + doneMsg.Replace("\n", " | "));
        }

        private void ManualExportRenderProfile()
        {
            try
            {
                string stamp = DateTime.Now.ToString("yyyyMMdd_HHmmss", CultureInfo.InvariantCulture);
                string outDir = Path.Combine(Path.Combine(_exportRootDir.Value, "_RenderPresets"), stamp + "_render_profile");
                Directory.CreateDirectory(Path.Combine(outDir, "textures"));
                MaterialRegistry tmpReg = new MaterialRegistry { OutDir = outDir, ExportTextures = true };
                string rpJson = BuildRenderProfileJson(outDir, tmpReg);
                string fp = Path.Combine(outDir, "render_profile.json");
                File.WriteAllText(fp, rpJson, new UTF8Encoding(false));
                _lastExportDir = outDir;
                SetStatus("已单独导出渲染配置: " + fp);
            }
            catch (Exception ex) { SetStatus("导出渲染配置失败: " + ex.Message); }
        }

        private void ManualExportCurrentPose()
        {
            string err = StartBridgePoseExport(_selectedCharaIdx, "current", "", 0, 30, -1, -1, -1, 0f, null, "ui_pose");
            SetStatus(string.IsNullOrEmpty(err) ? "已触发当前姿势导出 -> _PoseLibrary" : ("导出姿势失败: " + err));
        }

        private void ManualExportHandPresets()
        {
            string err = StartBridgeHandPresetsExport(_selectedCharaIdx, null, "ui_hands");
            SetStatus(string.IsNullOrEmpty(err) ? "已触发全套手势预设导出 -> _PoseLibrary" : ("导出手势失败: " + err));
        }

        private void ManualExportAnimeClip()
        {
            string err = StartBridgeAnimeClipExport(_selectedCharaIdx, -1, -1, -1, 30, 600, 0f, 1f, 0f, -1, -999f, -999f, null, "ui_anim");
            SetStatus(string.IsNullOrEmpty(err) ? "已触发当前动作片段导出 (30fps) -> _PoseLibrary" : ("导出动作失败: " + err));
        }

        private void ManualExportCamera()
        {
            try
            {
                string camDir = Path.Combine(Path.Combine(_exportRootDir.Value, "_PoseLibrary"), "cameras");
                Directory.CreateDirectory(camDir);
                string fp = Path.Combine(camDir, DateTime.Now.ToString("yyyyMMdd_HHmmss", CultureInfo.InvariantCulture) + "_camera.json");
                File.WriteAllText(fp, BuildCameraJson(), new UTF8Encoding(false));
                _lastExportDir = camDir;
                SetStatus("已单独导出当前机位: " + fp);
            }
            catch (Exception ex) { SetStatus("导出机位失败: " + ex.Message); }
        }

        private void ManualExportLayout()
        {
            try
            {
                string layDir = Path.Combine(Path.Combine(_exportRootDir.Value, "_PoseLibrary"), "layouts");
                Directory.CreateDirectory(layDir);
                string fp = Path.Combine(layDir, DateTime.Now.ToString("yyyyMMdd_HHmmss", CultureInfo.InvariantCulture) + "_layout.json");
                File.WriteAllText(fp, BuildLayoutJson(), new UTF8Encoding(false));
                _lastExportDir = layDir;
                SetStatus("已单独导出整场布局: " + fp);
            }
            catch (Exception ex) { SetStatus("导出布局失败: " + ex.Message); }
        }

        private void OpenExportFolder()
        {
            try
            {
                string target = (!string.IsNullOrEmpty(_lastExportDir) && Directory.Exists(_lastExportDir))
                    ? _lastExportDir
                    : _exportRootDir.Value;
                if (!Directory.Exists(target)) Directory.CreateDirectory(target);
                System.Diagnostics.Process.Start("explorer.exe", target);
            }
            catch (Exception ex) { SetStatus("打开目录失败: " + ex.Message); }
        }

        private static float NormalizeSignedAngleDeg(float deg)
        {
            float a = deg % 360f;
            if (a > 180f) a -= 360f;
            if (a < -180f) a += 360f;
            return a;
        }

        private string BuildHeelMetaJson(ChaControl cha, int slot, Matrix4x4 worldToChar, FallbackLedger ledger)
        {
            bool hasShoes = false;
            string shoeName = "";
            try
            {
                hasShoes = cha.IsClothes(7) || cha.IsClothes(8);
                if (cha.fileStatus != null && cha.fileStatus.clothesState != null && cha.fileStatus.clothesState.Length > 8)
                {
                    if (cha.fileStatus.clothesState[7] >= 3 && cha.fileStatus.clothesState[8] >= 3)
                        hasShoes = false;
                }
                if (hasShoes && cha.objClothes != null)
                {
                    GameObject sGo = (cha.objClothes.Length > 7 && cha.objClothes[7] != null) ? cha.objClothes[7]
                                   : ((cha.objClothes.Length > 8 && cha.objClothes[8] != null) ? cha.objClothes[8] : null);
                    if (sGo != null) shoeName = sGo.name;
                }
            }
            catch { }

            if (!hasShoes)
            {
                return FormatHeelMetaJson(new HeelMetaRecord());
            }

            // 1. Prefer KK_Stiletto static angles (angles ONLY, NO height!)
            HeelMetaRecord stilettoRec = ReadStilettoHeelMetaSafe(cha, slot, shoeName, ledger);
            if (stilettoRec != null && stilettoRec.IsHighHeel)
            {
                return FormatHeelMetaJson(stilettoRec);
            }

            float minZ = float.MaxValue, maxZ = float.MinValue;
            List<Vector3> leftPts = new List<Vector3>();
            List<Vector3> allPts = new List<Vector3>();
            try
            {
                int[] shoeKinds = new int[] { 7, 8 };
                for (int ki = 0; ki < shoeKinds.Length; ki++)
                {
                    int k = shoeKinds[ki];
                    if (cha.objClothes == null || k >= cha.objClothes.Length || cha.objClothes[k] == null) continue;
                    Renderer[] rends = cha.objClothes[k].GetComponentsInChildren<Renderer>(true);
                    for (int ri = 0; ri < rends.Length; ri++)
                    {
                        Renderer r = rends[ri];
                        if (r == null || !r.enabled || !r.gameObject.activeInHierarchy) continue;
                        Mesh m = null;
                        bool tempMesh = false;
                        if (r is SkinnedMeshRenderer)
                        {
                            m = new Mesh();
                            ((SkinnedMeshRenderer)r).BakeMesh(m);
                            tempMesh = true;
                        }
                        else if (r.GetComponent<MeshFilter>() != null)
                        {
                            m = r.GetComponent<MeshFilter>().sharedMesh;
                        }
                        if (m != null && m.vertexCount > 0)
                        {
                            Vector3[] verts = m.vertices;
                            Transform rt = r.transform;
                            for (int vi = 0; vi < verts.Length; vi++)
                            {
                                Vector3 cp = worldToChar.MultiplyPoint3x4(rt.TransformPoint(verts[vi])) * 100f;
                                allPts.Add(cp);
                                if (cp.x < 0f)
                                {
                                    leftPts.Add(cp);
                                    if (cp.z < minZ) minZ = cp.z;
                                    if (cp.z > maxZ) maxZ = cp.z;
                                }
                            }
                        }
                        if (tempMesh && m != null) UnityEngine.Object.DestroyImmediate(m);
                    }
                }
                if (leftPts.Count == 0 && allPts.Count > 0)
                {
                    leftPts = allPts;
                    for (int i = 0; i < leftPts.Count; i++)
                    {
                        if (leftPts[i].z < minZ) minZ = leftPts[i].z;
                        if (leftPts[i].z > maxZ) maxZ = leftPts[i].z;
                    }
                }
            }
            catch { }

            float heelMinY = 0f, heelMinZ = 0f, toeMinY = 0f, toeMinZ = 0f, soleSlopeDeg = 0f, heelDropCm = 0f;
            if (leftPts.Count > 0 && maxZ > minZ + 1f)
            {
                float zSpan = maxZ - minZ;
                float heelCut = minZ + 0.35f * zSpan;
                float toeCut = minZ + 0.65f * zSpan;
                heelMinY = float.MaxValue;
                toeMinY = float.MaxValue;
                for (int i = 0; i < leftPts.Count; i++)
                {
                    Vector3 p = leftPts[i];
                    if (p.z <= heelCut && p.y < heelMinY) { heelMinY = p.y; heelMinZ = p.z; }
                    if (p.z >= toeCut && p.y < toeMinY) { toeMinY = p.y; toeMinZ = p.z; }
                }
                if (heelMinY < float.MaxValue * 0.5f && toeMinY < float.MaxValue * 0.5f)
                {
                    heelDropCm = toeMinY - heelMinY;
                    soleSlopeDeg = Mathf.Atan2(heelDropCm, Mathf.Max(1f, toeMinZ - heelMinZ)) * Mathf.Rad2Deg;
                }
                else { heelMinY = 0f; toeMinY = 0f; }
            }

            bool isHighHeel = (soleSlopeDeg >= 8.0f && heelDropCm >= 1.5f);
            float pitchDeg = isHighHeel ? Mathf.Clamp(soleSlopeDeg, 0f, 52f) : 0f;
            HeelMetaRecord geoRec = new HeelMetaRecord();
            geoRec.HasShoes = true;
            geoRec.ShoeName = shoeName;
            geoRec.IsHighHeel = isHighHeel;
            geoRec.Source = isHighHeel ? "geometry" : "none";
            geoRec.HeelPitchDeg = pitchDeg;
            geoRec.ToeCounterDeg = -pitchDeg;
            geoRec.SoleSlopeDeg = soleSlopeDeg;
            geoRec.HeelDropCm = heelDropCm;
            geoRec.HeelMinY = heelMinY;
            geoRec.ToeMinY = toeMinY;
            return FormatHeelMetaJson(geoRec);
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
            ApplyTPoseKeepBodyShape(cha, snap, null);
        }

        private void ApplyTPoseKeepBodyShape(ChaControl cha, CharacterSnapshot snap, FallbackLedger ledger)
        {
            if (cha.animBody != null) cha.animBody.enabled = false;
            if (cha.neckLookCtrl != null) cha.neckLookCtrl.enabled = false;
            if (cha.eyeLookCtrl != null) cha.eyeLookCtrl.enabled = false;
            if (cha.expression != null) cha.expression.enabled = false;
            DisableDynamicBones(cha, snap);

            // Build bind-pose world rotation map STRICTLY from official body/face renderers.
            // NEVER merge clothes/gloves/shoes/accessory Mod SMRs into bindMap (dirty Mod bindposes
            // e.g. +90 deg glove/bracelet rigs would twist core forearm/hand T-Pose bones!).
            Dictionary<Transform, Matrix4x4> bindMap = new Dictionary<Transform, Matrix4x4>();
            List<SkinnedMeshRenderer> refSmrs = new List<SkinnedMeshRenderer>();
            if (cha.rendBody is SkinnedMeshRenderer)
            {
                refSmrs.Add((SkinnedMeshRenderer)cha.rendBody);
            }
            else if (cha.objBody != null)
            {
                SkinnedMeshRenderer[] bSmrs = cha.objBody.GetComponentsInChildren<SkinnedMeshRenderer>(true);
                for (int i = 0; i < bSmrs.Length; i++)
                {
                    SkinnedMeshRenderer smr = bSmrs[i];
                    if (smr == null) continue;
                    string sn = smr.name;
                    if (string.Equals(sn, "o_body_a", StringComparison.OrdinalIgnoreCase)
                        || string.Equals(sn, "o_body_cf", StringComparison.OrdinalIgnoreCase)
                        || string.Equals(sn, "o_body_cm", StringComparison.OrdinalIgnoreCase))
                    {
                        if (!refSmrs.Contains(smr)) refSmrs.Add(smr);
                    }
                }
            }
            if (cha.rendFace is SkinnedMeshRenderer)
            {
                refSmrs.Add((SkinnedMeshRenderer)cha.rendFace);
            }
            else if (cha.objHead != null)
            {
                SkinnedMeshRenderer[] hSmrs = cha.objHead.GetComponentsInChildren<SkinnedMeshRenderer>(true);
                for (int i = 0; i < hSmrs.Length; i++)
                {
                    SkinnedMeshRenderer smr = hSmrs[i];
                    if (smr == null) continue;
                    string sn = smr.name;
                    if (string.Equals(sn, "cf_O_face", StringComparison.OrdinalIgnoreCase)
                        || string.Equals(sn, "cm_O_face", StringComparison.OrdinalIgnoreCase))
                    {
                        if (!refSmrs.Contains(smr)) refSmrs.Add(smr);
                    }
                }
            }

            Transform rootTr = cha.objTop != null ? cha.objTop.transform : cha.transform;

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
            Transform hipsTr = null;
            HashSet<string> warnedSanity = new HashSet<string>(StringComparer.Ordinal);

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
                else if (n == "cf_J_eye_rs_L" || n == "cf_J_eye_rs_R" || n == "cm_J_eye_rs_L" || n == "cm_J_eye_rs_R")
                {
                    t.localRotation = Quaternion.identity;
                }
                else if (n == "cf_j_hips" || n == "cm_j_hips")
                {
                    hipsTr = t;
                    t.rotation = charRot;
                    if (bindMap.ContainsKey(t))
                    {
                        Matrix4x4 inv = bindMap[t].inverse;
                        Quaternion bindRot = ExtractRotation(inv);
                        float devDeg = Quaternion.Angle(Quaternion.identity, bindRot);
                        if (devDeg > 45f)
                        {
                            if (warnedSanity.Add(n))
                            {
                                string msg = string.Format(CultureInfo.InvariantCulture, "Body bindpose on {0} deviates {1:F2} deg from identity; fallback to identity T-Pose.", n, devDeg);
                                Log.LogWarning("[KK_MayaExporter] " + msg);
                                if (ledger != null)
                                    ledger.Add("EXP_SKEL_BINDPOSE_SANITY", "warn", n, msg, "fallback_identity_local_rotation", true, "{\"angleDeg\":" + devDeg.ToString("F2", CultureInfo.InvariantCulture) + "}");
                            }
                            t.rotation = charRot;
                        }
                        else
                        {
                            t.rotation = charRot * bindRot;
                        }
                    }
                }
                else if (IsAnimationJointName(n))
                {
                    if (bindMap.ContainsKey(t))
                    {
                        Matrix4x4 inv = bindMap[t].inverse;
                        Quaternion bindRot = ExtractRotation(inv);
                        // Exclude finger joints (e.g. cf_j_thumb01_L legitimately ~92.7 deg in official o_body_a).
                        if (!IsFingerJointName(n))
                        {
                            float devDeg = Quaternion.Angle(Quaternion.identity, bindRot);
                            if (devDeg > 45f)
                            {
                                if (warnedSanity.Add(n))
                                {
                                    string msg = string.Format(CultureInfo.InvariantCulture, "Body bindpose on {0} deviates {1:F2} deg from identity; fallback to identity T-Pose.", n, devDeg);
                                    Log.LogWarning("[KK_MayaExporter] " + msg);
                                    if (ledger != null)
                                        ledger.Add("EXP_SKEL_BINDPOSE_SANITY", "warn", n, msg, "fallback_identity_local_rotation", true, "{\"angleDeg\":" + devDeg.ToString("F2", CultureInfo.InvariantCulture) + "}");
                                }
                                t.localRotation = Quaternion.identity;
                                for (int c0 = 0; c0 < t.childCount; c0++) q.Enqueue(t.GetChild(c0));
                                continue;
                            }
                        }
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

            if (hipsTr != null)
            {
                ResetHipsLocalPositionToStandingBind(hipsTr, rootTr, cha, bindMap);
            }

            // Re-apply Koikatsu body/face shape sliders (cf_s_* bones)
            try
            {
                cha.UpdateShapeBodyCalcForce();
                cha.UpdateShapeFace();
            }
            catch { }
        }

        private static void ResetHipsLocalPositionToStandingBind(
            Transform hipsTr,
            Transform rootTr,
            ChaControl cha,
            Dictionary<Transform, Matrix4x4> bindMap)
        {
            if (hipsTr == null) return;

            float targetY = -1f;
            // Tier 1: direct hips entry in bindMap (if any SMR skinned directly to hips)
            Matrix4x4 hipsBind;
            if (bindMap != null && bindMap.TryGetValue(hipsTr, out hipsBind))
            {
                Matrix4x4 inv = hipsBind.inverse;
                if (inv.m13 > 0.40f && inv.m13 < 2.20f)
                    targetY = inv.m13;
            }

            // Tier 2: derive exact unscaled standing hips Y from a bound child in o_body_a bindposes
            // (cf_s_waist02 / cm_s_waist02 sits directly under cf_j_waist02 with zero leg/waist-Y drift,
            //  working identically across standing/lying poses, height sliders, ABMX, and male/female).
            if (targetY <= 0f && bindMap != null)
            {
                Dictionary<string, Transform> byName = new Dictionary<string, Transform>(StringComparer.Ordinal);
                Transform[] sub = hipsTr.GetComponentsInChildren<Transform>(true);
                for (int i = 0; i < sub.Length; i++)
                {
                    if (sub[i] != null && !byName.ContainsKey(sub[i].name))
                        byName[sub[i].name] = sub[i];
                }

                string[] cands = new string[]
                {
                    "cf_j_waist02", "cm_j_waist02",
                    "cf_s_waist02", "cm_s_waist02",
                    "cf_j_waist01", "cm_j_waist01",
                    "cf_s_waist01", "cm_s_waist01",
                    "cf_j_foot_L",  "cm_j_foot_L",
                    "cf_j_foot_R",  "cm_j_foot_R"
                };
                Transform refSpace = hipsTr.parent != null ? hipsTr.parent : rootTr;
                Vector3 curHipsInSpace = refSpace != null
                    ? refSpace.InverseTransformPoint(hipsTr.position)
                    : hipsTr.localPosition;

                for (int ci = 0; ci < cands.Length; ci++)
                {
                    Transform refTr;
                    Matrix4x4 refBind;
                    if (!byName.TryGetValue(cands[ci], out refTr) || refTr == null) continue;
                    if (!bindMap.TryGetValue(refTr, out refBind)) continue;

                    // For cf_s_waist* / cm_s_waist* shape bones, measure vertical span to their rigid cf_j_waist* parent
                    // so body-shape / ABMX local Y offsets on cf_s_* never skew hips Y.
                    Transform spanTr = refTr;
                    if ((cands[ci].StartsWith("cf_s_waist") || cands[ci].StartsWith("cm_s_waist"))
                        && refTr.parent != null
                        && (refTr.parent.name.StartsWith("cf_j_waist") || refTr.parent.name.StartsWith("cm_j_waist")))
                    {
                        spanTr = refTr.parent;
                    }

                    Matrix4x4 invRef = refBind.inverse;
                    Vector3 spanInSpace = refSpace != null
                        ? refSpace.InverseTransformPoint(spanTr.position)
                        : spanTr.position;
                    float deltaY = spanInSpace.y - curHipsInSpace.y;
                    float candY = invRef.m13 - deltaY;
                    if (candY > 0.40f && candY < 2.20f)
                    {
                        targetY = candY;
                        break;
                    }
                }
            }

            // Tier 3: Koikatsu standard prefab standing hips Y fallback (female 1.1435m / male 1.22m)
            if (targetY <= 0f)
            {
                bool isMale = (cha != null && cha.sex == 0) || hipsTr.name == "cm_j_hips";
                targetY = isMale ? 1.22f : 1.1435f;
            }

            hipsTr.localPosition = new Vector3(0f, targetY, 0f);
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
            public List<MaterialSummaryRecord> Summaries = new List<MaterialSummaryRecord>();
            public Dictionary<int, string> ExportedTexById = new Dictionary<int, string>();
            public Dictionary<string, TextureAlphaStats> ExportedAlphaByKey = new Dictionary<string, TextureAlphaStats>(StringComparer.Ordinal);
            public HashSet<string> ExportedTexPaths = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            public string OutDir;
            public bool ExportTextures;
            public FallbackLedger Ledger;
        }

        private class BoneRecord
        {
            public int Id;
            public int ParentId;
            public bool HasParent;
            public string Name;
            public string Role = "";
            public Vector3 Pos;
            public Quaternion Rot;
            public Vector3 LocalScale;
            public Matrix4x4 CharSpaceMatrix = Matrix4x4.identity;
            public Vector3 LossyScale = Vector3.one;
            public bool HasNegativeScale = false;
            public AbmxBoneModifierRecord Abmx = null;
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
                    Matrix4x4 cMat = WorldToChar * t.localToWorldMatrix;
                    float det = ComputeMatrix3x3Determinant(cMat);
                    Vector3 ls = t.lossyScale;
                    bool neg = (det < -1e-7f) || (ls.x * ls.y * ls.z < -1e-7f);
                    Records[id] = new BoneRecord
                    {
                        Id = id,
                        ParentId = hasParent ? t.parent.GetInstanceID() : 0,
                        HasParent = hasParent,
                        Name = t.name,
                        Pos = WorldToChar.MultiplyPoint3x4(t.position),
                        Rot = InvCharRot * t.rotation,
                        LocalScale = t.localScale,
                        CharSpaceMatrix = cMat,
                        LossyScale = ls,
                        HasNegativeScale = neg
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
            public string AssetClass = "character"; // character, garment, accessory, prop
            public string MeshTopologyKind = "";    // face_card, eyebrow_card, eyelash_card, iris_card, body, ""
            public SourceSlotMeta SourceSlot = new SourceSlotMeta();
            public NegativeScaleMeta NegativeScale = new NegativeScaleMeta();
            public int SlotIndex = -1;    // -1 for base parts, >=0 for outfit slot
            public int ClothesState = -1; // 0=on, 1=half, -1=n/a
            public string MeshFile;       // relative path to .kmesh
            public bool IsSkinned;
            public int AttachBoneId;
            public int RootBoneId = -1;
            public string RootBoneName = "";
            public int[] SkinInfluenceBoneIds = new int[0];
            public string[] SkinInfluenceBoneNames = new string[0];
            public int[] MaterialIndices = new int[0];
            public List<int> UvChannels = new List<int>();
            public bool Active;
            public int VertexCount;
            public int BlendShapeCount;
            public string ShadowCasting = "On";
            public bool ReceiveShadows = true;
            public List<string> BlendShapeNames = new List<string>();
            public Vector3 BoundsCenter = Vector3.zero;
            public bool HasBoundsCenter = false;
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
            Dictionary<string, Quaternion> liveRots = CaptureJointLocalRotations(cha, false);
            Vector3 liveHipsPos = CaptureHipsLocalPos(cha);
            string liveExprJson = CaptureExpressionStateJson(cha);
            Dictionary<string, Quaternion> restRots = null;
            Vector3 restHipsPos = Vector3.zero;
            string outDir = "";
            Exception exportError = null;

            string charName = GetCharacterName(cha);
            string safeName = SanitizeFileName(charName);
            string stamp = DateTime.Now.ToString("yyyyMMdd_HHmmss", CultureInfo.InvariantCulture);
            outDir = !string.IsNullOrEmpty(_overrideNextExportDir)
                ? _overrideNextExportDir
                : Path.Combine(_exportRootDir.Value, stamp + "_" + safeName);
            _overrideNextExportDir = "";
            SourceCardContext cardCtx = _activeSourceCardContext ?? new SourceCardContext();
            _activeSourceCardContext = null;
            FallbackLedger ledger = new FallbackLedger();

            try
            {
                Directory.CreateDirectory(outDir);
                Directory.CreateDirectory(Path.Combine(outDir, "meshes"));
                Directory.CreateDirectory(Path.Combine(outDir, "textures"));

                SetStatus("1/6 准备角色姿态与表情...");
                if (_resetExpression.Value) ApplyDefaultExpression(cha);
            }
            catch (Exception ex) { exportError = ex; }

            if (exportError == null)
            {
                yield return null;
                try
                {
                    if (_autoTPose.Value) ApplyTPoseKeepBodyShape(cha, snap, ledger);
                    restRots = CaptureJointLocalRotations(cha, false);
                    restHipsPos = CaptureHipsLocalPos(cha);
                }
                catch (Exception ex) { exportError = ex; }
                yield return null;
                yield return new WaitForEndOfFrame();
            }

            Transform charRootTr = cha.objTop != null ? cha.objTop.transform : cha.transform;
            Matrix4x4 worldToChar = Matrix4x4.TRS(charRootTr.position, charRootTr.rotation, Vector3.one).inverse;
            Quaternion invCharRot = Quaternion.Inverse(charRootTr.rotation);

            MaterialRegistry matReg = new MaterialRegistry
            {
                OutDir = outDir,
                ExportTextures = _exportTextures.Value,
                Ledger = ledger
            };

            BoneCollector boneCol = new BoneCollector
            {
                TopRoot = cha.objBodyBone != null ? cha.objBodyBone.transform : charRootTr,
                WorldToChar = worldToChar,
                InvCharRot = invCharRot
            };

            List<ExportedPartInfo> baseParts = new List<ExportedPartInfo>();
            List<ExportedPartInfo> allExportedParts = new List<ExportedPartInfo>();
            Dictionary<GameObject, ExportedPartInfo> goToPartMap = new Dictionary<GameObject, ExportedPartInfo>();
            List<string> physicsJsonEntries = new List<string>();
            List<PhysicsChainSummaryRecord> physicsSummaryRecords = new List<PhysicsChainSummaryRecord>();
            HashSet<int> exportedPhysicsRoots = new HashSet<int>();
            List<HairSignatureRecord> mainHairRecs = new List<HairSignatureRecord>();
            bool hasMainHair = false;
            int meshCounter = 0;

            SkinnedMeshRenderer bareBodySmr = null;
            ExportedPartInfo bareBodyPartInfo = null;
            CachedBodyKMesh bareBodyKmesh = null;
            Dictionary<Transform, KeyValuePair<Vector3, Quaternion>> barePoseJoints = null;
            Transform bareRootTr = null;
            Matrix4x4 bareRootInChar = Matrix4x4.identity;
            List<string> clothedFitNames = new List<string>();
            List<int[]> clothedFitIndices = new List<int[]>();
            List<Vector3[]> clothedFitDeltas = new List<Vector3[]>();

            if (exportError == null)
            {
                // Strip clothes temporarily before exporting Base Parts so bare/nude body
                // (o_body_a + KK_UncensorSelector parts) is 100% active and unmasked.
                try
                {
                    SetStatus("2/6 脱衣准备完整裸体基础模型...");
                    cha.SetClothesStateAll(3);
                    if (_resetExpression.Value) ApplyDefaultExpression(cha);
                }
                catch (Exception ex) { exportError = ex; }

                if (exportError == null)
                {
                    yield return null;
                    try
                    {
                        RefreshBodyShapeAndPushup(cha, snap);
                        if (_autoTPose.Value) ApplyTPoseKeepBodyShape(cha, snap, ledger);
                        DisableDynamicBones(cha, snap);
                    }
                    catch (Exception ex) { exportError = ex; }
                    yield return null;
                    yield return null;
                    yield return new WaitForEndOfFrame();
                    DisableDynamicBones(cha, snap);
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
                    List<int> baseHairIndices = new List<int>();
                    if (cha.objBody != null) { baseRoots.Add(new KeyValuePair<string, GameObject>("Body", cha.objBody)); baseHairIndices.Add(-1); }
                    if (cha.objHead != null) { baseRoots.Add(new KeyValuePair<string, GameObject>("Head", cha.objHead)); baseHairIndices.Add(-1); }
                    if (cha.objHair != null)
                    {
                        for (int h = 0; h < cha.objHair.Length; h++)
                        {
                            if (cha.objHair[h] != null)
                            {
                                baseRoots.Add(new KeyValuePair<string, GameObject>("Hair", cha.objHair[h]));
                                baseHairIndices.Add(h);
                            }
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
                        int hairIdx = baseHairIndices[r];
                        List<ExportedPartInfo> hairSlotParts = (cat == "Hair") ? new List<ExportedPartInfo>() : null;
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
                                    || rnLow.Contains("clit") || rnLow.Contains("womb") || rnLow.Contains("anus")
                                    || rnLow.Contains("dan") || rnLow.Contains("penis") || rnLow.Contains("tama")
                                    || rnLow.Contains("dick") || rnLow.Contains("balls") || rnLow.Contains("clitoris");
                                if (!isIntimateInner) continue;
                            }
                            visitedBaseRenderers.Add(rend);

                            meshCounter++;
                            string partId = string.Format(CultureInfo.InvariantCulture, "base_{0:D3}_{1}", meshCounter, SanitizeFileName(rend.gameObject.name));
                            string subCat = (cat == "Hair") ? ResolveHairSubSlot(hairIdx) : cat.ToLowerInvariant();
                            SourceSlotMeta sMeta = new SourceSlotMeta
                            {
                                Domain = (cat == "Hair") ? "base_hair" : ((cat == "Head") ? "base_head" : "base_body"),
                                SlotIndex = -1,
                                SubSlot = subCat,
                                HairSlotIndex = (cat == "Hair") ? hairIdx : -1,
                                IsMainHairSlot = (cat == "Hair"),
                                IsAccessorySlot = false,
                                IsHairLike = (cat == "Hair"),
                                SemanticType = (cat == "Hair") ? "base_hair" : cat.ToLowerInvariant()
                            };
                            bool isMainBody = (bareBodyKmesh == null)
                                && string.Equals(cat, "Body", StringComparison.OrdinalIgnoreCase)
                                && (rend is SkinnedMeshRenderer)
                                && ((cha.rendBody != null && rend == cha.rendBody)
                                    || string.Equals(rend.gameObject.name, "o_body_a", StringComparison.OrdinalIgnoreCase));
                            CachedBodyKMesh bodyCap = isMainBody ? new CachedBodyKMesh() : null;
                            ExportedPartInfo info = ExportRenderer(
                                rend, partId, cat, subCat, -1, -1,
                                outDir, worldToChar, matReg, boneCol, _exportBlendShapes.Value,
                                cha, sMeta, ledger, bodyCap
                            );
                            if (info != null)
                            {
                                if (isMainBody && bodyCap != null && bodyCap.Verts != null && bodyCap.Verts.Length > 0)
                                {
                                    bareBodySmr = (SkinnedMeshRenderer)rend;
                                    bareBodyPartInfo = info;
                                    bareBodyKmesh = bodyCap;
                                    barePoseJoints = CaptureHumanoidPoseJoints(cha);
                                    bareRootTr = FindBodyRootTransform(cha);
                                    if (bareRootTr != null)
                                        bareRootInChar = worldToChar * Matrix4x4.TRS(bareRootTr.position, bareRootTr.rotation, Vector3.one);
                                }
                                baseParts.Add(info);
                                allExportedParts.Add(info);
                                if (hairSlotParts != null && info.VertexCount > 0)
                                {
                                    hairSlotParts.Add(info);
                                    hasMainHair = true;
                                }
                                if (!goToPartMap.ContainsKey(rend.gameObject)) goToPartMap[rend.gameObject] = info;
                            }
                        }
                        if (hairSlotParts != null && hairSlotParts.Count > 0)
                        {
                            HairSignatureRecord hRec = BuildHairSignatureRecord(hairSlotParts);
                            if (hRec != null) mainHairRecs.Add(hRec);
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
                            outDir, worldToChar, matReg, boneCol, _exportBlendShapes.Value,
                            cha, new SourceSlotMeta { Domain = "base_body", SlotIndex = -1, SubSlot = "body_extra", SemanticType = "body_extra" }, ledger
                        );
                        if (info != null)
                        {
                            baseParts.Add(info);
                            allExportedParts.Add(info);
                            if (!goToPartMap.ContainsKey(rend.gameObject)) goToPartMap[rend.gameObject] = info;
                        }
                    }

                    // 3/6 Expression Presets
                    SetStatus("3/6 导出眉/眼/嘴表情预设表...");
                    string exprJson = BuildExpressionsJson(cha, goToPartMap, ledger);
                    File.WriteAllText(Path.Combine(outDir, "expressions.json"), exprJson, new UTF8Encoding(false));

                    // Collect base DynamicBones (hair, bust)
                    if (_exportPhysics.Value)
                    {
                        CollectDynamicBones(charRootTr, boneCol, exportedPhysicsRoots, physicsJsonEntries, -1, null, snap.DisabledDynamicBones, ledger, physicsSummaryRecords);
                    }
                }
                catch (Exception ex) { exportError = ex; }
            }

            // 4/6 Outfit Slots (Clothes On/Half + Accessories + Body Alpha Mask)
            List<string> outfitSlotJsonEntries = new List<string>();
            bool anyAccStatesPlugin = false;
            int totalAccStateRules = 0;
            List<string> topAccStateSlots = new List<string>();
            for (int sIdx = 0; exportError == null && sIdx < slotsToExport.Count; sIdx++)
            {
                int slot = slotsToExport[sIdx];
                string slotName = ResolveSlotName(cha, slot);
                SetStatus(string.Format(CultureInfo.InvariantCulture, "4/6 导出服装槽位 ({0}/{1}): [{2}] {3}...", sIdx + 1, slotsToExport.Count, slot, slotName));

                // Always reload the coordinate (even when slot == current coordinateType) so
                // slot 0 receives a full KK_Pushup / ABMX / shape-body refresh before baking.
                try
                {
                    cha.ChangeCoordinateTypeAndReload((ChaFileDefine.CoordinateType)slot, false);
                }
                catch (Exception ex) { exportError = ex; }

                if (exportError != null) break;
                yield return null;
                yield return null;

                try
                {
                    cha.SetClothesStateAll(0);
                    if (_resetExpression.Value) ApplyDefaultExpression(cha);
                }
                catch (Exception ex) { exportError = ex; }

                if (exportError != null) break;
                yield return null;
                try
                {
                    RefreshBodyShapeAndPushup(cha, snap);
                    if (_autoTPose.Value) ApplyTPoseKeepBodyShape(cha, snap, ledger);
                    DisableDynamicBones(cha, snap);
                }
                catch (Exception ex) { exportError = ex; }
                if (exportError != null) break;
                yield return null;
                yield return null;
                yield return new WaitForEndOfFrame();
                DisableDynamicBones(cha, snap);
                try
                {
                    restRots = CaptureJointLocalRotations(cha, false);
                    restHipsPos = CaptureHipsLocalPos(cha);
                }
                catch (Exception ex) { exportError = ex; }
                if (exportError != null) break;

                if (bareBodyKmesh != null)
                {
                    SkinnedMeshRenderer curBodySmr = (cha.rendBody as SkinnedMeshRenderer) ?? bareBodySmr;
                    try
                    {
                        int[] fullIdx;
                        Vector3[] fullVec;
                        float fullMaxDisp;
                        bool fullCaptured = CaptureClothedBodyFitDelta(
                            cha, curBodySmr, worldToChar, bareBodyKmesh.Verts, barePoseJoints,
                            bareRootTr, bareRootInChar, 0.0002f, out fullIdx, out fullVec, out fullMaxDisp
                        );
                        Log.LogInfo(string.Format(
                            CultureInfo.InvariantCulture,
                            "[KK_MayaExporter] ClothedBodyFit_s{0}_full: captured={1}, verts={2}, maxDisp={3:F2}mm",
                            slot, fullCaptured ? "true" : "false", fullIdx != null ? fullIdx.Length : 0, fullMaxDisp * 1000f
                        ));
                        if (fullCaptured)
                        {
                            clothedFitNames.Add("ClothedBodyFit_s" + slot.ToString(CultureInfo.InvariantCulture) + "_full");
                            clothedFitIndices.Add(fullIdx);
                            clothedFitDeltas.Add(fullVec);
                        }
                    }
                    catch (Exception exFit)
                    {
                        ledger.Add("EXP_MESH_BAKE_FAILED", "warn", "ClothedBodyFit_s" + slot.ToString(CultureInfo.InvariantCulture) + "_full",
                            "全穿态 ClothedBodyFit 采样失败: " + exFit.Message, "skip_clothed_body_fit", true, "{}");
                    }

                    bool hasTop = false;
                    bool hasBra = false;
                    try { hasTop = cha.IsClothes(0); hasBra = cha.IsClothes(2); } catch { }
                    if (hasTop && hasBra)
                    {
                        try
                        {
                            cha.SetClothesState(0, 3, false);
                            cha.SetClothesState(2, 0, false);
                        }
                        catch (Exception ex) { exportError = ex; }
                        if (exportError == null)
                        {
                            yield return null;
                            try
                            {
                                RefreshBodyShapeAndPushup(cha, snap);
                                if (_autoTPose.Value) ApplyTPoseKeepBodyShape(cha, snap, ledger);
                                DisableDynamicBones(cha, snap);
                            }
                            catch (Exception ex) { exportError = ex; }
                        }
                        if (exportError == null)
                        {
                            yield return null;
                            yield return null;
                            yield return new WaitForEndOfFrame();
                            DisableDynamicBones(cha, snap);
                            try
                            {
                                int[] braIdx;
                                Vector3[] braVec;
                                float braMaxDisp;
                                bool braCaptured = CaptureClothedBodyFitDelta(
                                    cha, curBodySmr, worldToChar, bareBodyKmesh.Verts, barePoseJoints,
                                    bareRootTr, bareRootInChar, 0.0002f, out braIdx, out braVec, out braMaxDisp
                                );
                                Log.LogInfo(string.Format(
                                    CultureInfo.InvariantCulture,
                                    "[KK_MayaExporter] ClothedBodyFit_s{0}_bra: captured={1}, verts={2}, maxDisp={3:F2}mm",
                                    slot, braCaptured ? "true" : "false", braIdx != null ? braIdx.Length : 0, braMaxDisp * 1000f
                                ));
                                if (braCaptured)
                                {
                                    clothedFitNames.Add("ClothedBodyFit_s" + slot.ToString(CultureInfo.InvariantCulture) + "_bra");
                                    clothedFitIndices.Add(braIdx);
                                    clothedFitDeltas.Add(braVec);
                                }
                            }
                            catch (Exception exBraFit)
                            {
                                ledger.Add("EXP_MESH_BAKE_FAILED", "warn", "ClothedBodyFit_s" + slot.ToString(CultureInfo.InvariantCulture) + "_bra",
                                    "内衣态 ClothedBodyFit 采样失败: " + exBraFit.Message, "skip_clothed_body_fit_bra", true, "{}");
                            }
                        }
                        if (exportError == null)
                        {
                            try { cha.SetClothesState(0, 0, false); }
                            catch (Exception ex) { exportError = ex; }
                        }
                        if (exportError == null)
                        {
                            yield return null;
                            try
                            {
                                RefreshBodyShapeAndPushup(cha, snap);
                                if (_autoTPose.Value) ApplyTPoseKeepBodyShape(cha, snap, ledger);
                                DisableDynamicBones(cha, snap);
                            }
                            catch (Exception ex) { exportError = ex; }
                        }
                        if (exportError == null)
                        {
                            yield return null;
                            yield return null;
                            yield return new WaitForEndOfFrame();
                            DisableDynamicBones(cha, snap);
                        }
                        if (exportError != null) break;
                    }
                }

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
                            cha, k, kindKey, slot, 0, outDir, worldToChar, matReg, boneCol, ref meshCounter, ledger
                        );
                        allExportedParts.AddRange(onParts);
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
                                cha, k, kindKey, slot, 1, outDir, worldToChar, matReg, boneCol, ref meshCounter, ledger
                            );
                            allExportedParts.AddRange(halfParts);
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
                    List<HairSignatureRecord> slotAccHairRecs = new List<HairSignatureRecord>();
                    List<AccessoryEntry> allAccs = CollectAllAccessories(cha);
                    for (int ai = 0; ai < allAccs.Count; ai++)
                    {
                        AccessoryEntry accEntry = allAccs[ai];
                        GameObject accGo = accEntry.RootGo;
                        if (accGo == null) continue;
                        int a = accEntry.Index;
                        bool accShown = accEntry.Visible;

                        string accDisplayName = !string.IsNullOrEmpty(accEntry.DisplayName) ? accEntry.DisplayName : accGo.name;
                        Transform accTr = accGo.transform;
                        Transform accPar = accTr != null ? accTr.parent : null;
                        string accParentBone = accPar != null ? accPar.name : "";
                        string attachSlotName = FindNearestAttachSlotName(accTr);
                        AccessorySemanticInfo sem = ClassifyAccessorySemantics(accGo, a, accDisplayName, attachSlotName);

                        Renderer[] accRends = accGo.GetComponentsInChildren<Renderer>(true);
                        List<ExportedPartInfo> accParts = new List<ExportedPartInfo>();
                        for (int r = 0; r < accRends.Length; r++)
                        {
                            Renderer rend = accRends[r];
                            if (rend == null || ShouldSkipRenderer(rend)) continue;
                            meshCounter++;
                            string partId = string.Format(CultureInfo.InvariantCulture, "s{0}_acc{1:D2}_{2:D3}_{3}", slot, a, meshCounter, SanitizeFileName(rend.gameObject.name));
                            SourceSlotMeta accSlotMeta = new SourceSlotMeta
                            {
                                Domain = "accessory",
                                SlotIndex = slot,
                                SubSlot = "acc_" + a.ToString("D2", CultureInfo.InvariantCulture),
                                HairSlotIndex = -1,
                                IsMainHairSlot = false,
                                IsAccessorySlot = true,
                                AttachSlotName = attachSlotName,
                                AccIndex = a,
                                IsHairLike = sem.IsHairLike,
                                SemanticType = sem.SemanticType
                            };
                            ExportedPartInfo info = ExportRenderer(
                                rend, partId, "Accessory", "acc_" + a.ToString("D2", CultureInfo.InvariantCulture), slot, 0,
                                outDir, worldToChar, matReg, boneCol, _exportBlendShapes.Value,
                                cha, accSlotMeta, ledger
                            );
                            if (info != null)
                            {
                                accParts.Add(info);
                                allExportedParts.Add(info);
                            }
                        }

                        if (accParts.Count > 0)
                        {
                            bool isDupHair = false;
                            if (sem.IsHairLike)
                            {
                                HairSignatureRecord aRec = BuildHairSignatureRecord(accParts);
                                if (aRec != null)
                                {
                                    if (IsDuplicateHairRecord(aRec, mainHairRecs, 0.03f) || IsDuplicateHairRecord(aRec, slotAccHairRecs, 0.03f))
                                        isDupHair = true;
                                    else
                                        slotAccHairRecs.Add(aRec);
                                }
                            }
                            bool accIsRigid = true;
                            for (int pi = 0; pi < accParts.Count; pi++)
                            {
                                if (accParts[pi].IsSkinned) accIsRigid = false;
                            }
                            Vector3 alp = accTr != null ? accTr.localPosition : Vector3.zero;
                            Quaternion alr = accTr != null ? accTr.localRotation : Quaternion.identity;
                            Vector3 als = accTr != null ? accTr.localScale : Vector3.one;
                            SourceSlotMeta accTopSlot = new SourceSlotMeta
                            {
                                Domain = "accessory",
                                SlotIndex = slot,
                                SubSlot = "acc_" + a.ToString("D2", CultureInfo.InvariantCulture),
                                HairSlotIndex = -1,
                                IsMainHairSlot = false,
                                IsAccessorySlot = true,
                                AttachSlotName = attachSlotName,
                                AccIndex = a,
                                IsHairLike = sem.IsHairLike,
                                SemanticType = sem.SemanticType
                            };
                            accJsonList.Add(string.Format(
                                CultureInfo.InvariantCulture,
                                "        {{\n          \"accIndex\": {0},\n          \"name\": \"{1}\",\n          \"defaultVisible\": {2},\n          \"parentBoneName\": \"{4}\",\n          \"attachSlotName\": \"{5}\",\n          \"slotTag\": \"{18}\",\n          \"semanticType\": \"{19}\",\n          \"isHairLike\": {20},\n          \"isDuplicateHair\": {25},\n          \"sourceSlot\": {26},\n          \"confidence\": {21:F2},\n          \"reasons\": [{22}],\n          \"hasHairShader\": {23},\n          \"hasOverlayPair\": {24},\n          \"isRigid\": {6},\n          \"hasDynamicBone\": {7},\n          \"localPos\": [{8:R},{9:R},{10:R}],\n          \"localRot\": [{11:R},{12:R},{13:R},{14:R}],\n          \"localScale\": [{15:R},{16:R},{17:R}],\n          \"parts\": [\n{3}\n          ]\n        }}",
                                a,
                                EscapeJson(accDisplayName),
                                accShown ? "true" : "false",
                                string.Join(",\n", accParts.Select(p => PartInfoToJson(p, "            ")).ToArray()),
                                EscapeJson(accParentBone),
                                EscapeJson(attachSlotName),
                                accIsRigid ? "true" : "false",
                                sem.HasDynamicBone ? "true" : "false",
                                alp.x, alp.y, alp.z,
                                alr.x, alr.y, alr.z, alr.w,
                                als.x, als.y, als.z,
                                EscapeJson(accGo.name),
                                EscapeJson(sem.SemanticType),
                                sem.IsHairLike ? "true" : "false",
                                sem.Confidence,
                                JoinQuotedStrings(sem.Reasons),
                                sem.HasHairShader ? "true" : "false",
                                sem.HasOverlayPair ? "true" : "false",
                                isDupHair ? "true" : "false",
                                FormatSourceSlotJson(accTopSlot)
                            ));
                        }
                    }

                    if (_exportPhysics.Value)
                    {
                        Dictionary<GameObject, string> accNameByGo = new Dictionary<GameObject, string>();
                        for (int ai = 0; ai < allAccs.Count; ai++)
                        {
                            if (allAccs[ai].RootGo != null && !string.IsNullOrEmpty(allAccs[ai].DisplayName))
                                accNameByGo[allAccs[ai].RootGo] = allAccs[ai].DisplayName;
                        }
                        HashSet<int> slotPhysicsSeen = new HashSet<int>(exportedPhysicsRoots);
                        CollectDynamicBones(charRootTr, boneCol, slotPhysicsSeen, physicsJsonEntries, slot, accNameByGo, snap.DisabledDynamicBones, ledger, physicsSummaryRecords);
                    }

                    string heelMetaJson = BuildHeelMetaJson(cha, slot, worldToChar, ledger);
                    bool slotAccPlugin = false;
                    List<AccessoryStateRuleRecord> slotAccRules = ReadAccessoryStatesForSlotSafe(cha, slot, ledger, out slotAccPlugin);
                    if (slotAccPlugin) anyAccStatesPlugin = true;
                    totalAccStateRules += slotAccRules.Count;
                    string accStatesSlotJson = FormatAccessoryStatesJsonArray(slotAccRules, "      ");
                    if (slotAccRules.Count > 0)
                    {
                        topAccStateSlots.Add(string.Format(
                            CultureInfo.InvariantCulture,
                            "      \"{0}\": {1}",
                            slot,
                            FormatAccessoryStatesJsonArray(slotAccRules, "      ")
                        ));
                    }
                    outfitSlotJsonEntries.Add(string.Format(
                        CultureInfo.InvariantCulture,
                        "    {{\n      \"slotIndex\": {0},\n      \"name\": \"{1}\",\n      \"bodyAlphaMask\": \"{2}\",\n      \"heelMeta\": {5},\n      \"accessoryStates\": {6},\n      \"clothes\": {{\n{3}\n      }},\n      \"accessories\": [\n{4}\n      ]\n    }}",
                        slot,
                        EscapeJson(slotName),
                        EscapeJson(bodyMaskRel),
                        string.Join(",\n", clothesKindsJson.ToArray()),
                        string.Join(",\n", accJsonList.ToArray()),
                        heelMetaJson,
                        accStatesSlotJson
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

                    if (bareBodyKmesh != null && bareBodyPartInfo != null && clothedFitNames.Count > 0)
                    {
                        for (int fi = 0; fi < clothedFitNames.Count; fi++)
                        {
                            bareBodyKmesh.BsNames.Add(clothedFitNames[fi]);
                            bareBodyKmesh.BsDeltaIndices.Add(clothedFitIndices[fi]);
                            bareBodyKmesh.BsDeltaVecs.Add(clothedFitDeltas[fi]);
                            bareBodyPartInfo.BlendShapeNames.Add(clothedFitNames[fi]);
                        }
                        bareBodyPartInfo.BlendShapeCount = bareBodyPartInfo.BlendShapeNames.Count;
                        WriteBinaryKMesh(
                            bareBodyKmesh.FullPath,
                            bareBodyKmesh.Verts,
                            bareBodyKmesh.Norms,
                            bareBodyKmesh.Uvs,
                            bareBodyKmesh.SubMatIndices,
                            bareBodyKmesh.SubIndices,
                            bareBodyKmesh.BoneIds,
                            bareBodyKmesh.Weights,
                            bareBodyKmesh.BsNames,
                            bareBodyKmesh.BsDeltaIndices,
                            bareBodyKmesh.BsDeltaVecs,
                            bareBodyKmesh.ExtraUvs
                        );
                    }

                    bool abmxPresent = false;
                    List<AbmxBoneModifierRecord> abmxMods = ReadAbmxModifiersSafe(cha, ledger, out abmxPresent);
                    Dictionary<int, AbmxBoneModifierRecord> abmxById = new Dictionary<int, AbmxBoneModifierRecord>();
                    Dictionary<string, AbmxBoneModifierRecord> abmxByName = new Dictionary<string, AbmxBoneModifierRecord>(StringComparer.Ordinal);
                    for (int ai = 0; ai < abmxMods.Count; ai++)
                    {
                        AbmxBoneModifierRecord am = abmxMods[ai];
                        if (am.BoneId != 0 && !abmxById.ContainsKey(am.BoneId)) abmxById[am.BoneId] = am;
                        if (!string.IsNullOrEmpty(am.BoneName) && !abmxByName.ContainsKey(am.BoneName)) abmxByName[am.BoneName] = am;
                    }
                    List<string> negBoneNames = new List<string>();
                    foreach (BoneRecord br in boneCol.Records.Values)
                    {
                        AbmxBoneModifierRecord matched = null;
                        if (!abmxById.TryGetValue(br.Id, out matched) && !string.IsNullOrEmpty(br.Name))
                            abmxByName.TryGetValue(br.Name, out matched);
                        br.Abmx = matched;
                        if (br.HasNegativeScale && !string.IsNullOrEmpty(br.Name) && !negBoneNames.Contains(br.Name))
                            negBoneNames.Add(br.Name);
                    }
                    List<string> negPartIds = new List<string>();
                    for (int pi = 0; pi < allExportedParts.Count; pi++)
                    {
                        ExportedPartInfo ep = allExportedParts[pi];
                        if (ep != null && ep.NegativeScale != null && ep.NegativeScale.IsMirrored && !negPartIds.Contains(ep.Id))
                            negPartIds.Add(ep.Id);
                    }

                    WriteSkeletonJson(boneCol, Path.Combine(outDir, "skeleton.json"));

                    string materialsJson = "{\n  \"materials\": [\n" + string.Join(",\n", matReg.MaterialJsonList.ToArray()) + "\n  ]\n}\n";
                    File.WriteAllText(Path.Combine(outDir, "materials.json"), materialsJson, new UTF8Encoding(false));

                    float bustSoft = 0.5f;
                    float bustWeight = 0.5f;
                    try
                    {
                        if (cha.fileBody != null)
                        {
                            bustSoft = cha.fileBody.bustSoftness;
                            bustWeight = cha.fileBody.bustWeight;
                        }
                    }
                    catch { }
                    string physicsJson = string.Format(
                        CultureInfo.InvariantCulture,
                        "{{\n  \"bustSoftness\": {0:F4},\n  \"bustWeight\": {1:F4},\n  \"chains\": [\n{2}\n  ]\n}}\n",
                        bustSoft, bustWeight, string.Join(",\n", physicsJsonEntries.ToArray())
                    );
                    File.WriteAllText(Path.Combine(outDir, "physics.json"), physicsJson, new UTF8Encoding(false));

                    float hohoRate = 0f;
                    try { if (cha.fileStatus != null) hohoRate = cha.fileStatus.hohoAkaRate; } catch { }
                    if (restRots != null && liveRots != null)
                    {
                        string curPoseJson = BuildSinglePoseJson(
                            charName + "_Current", "Current", cha.sex,
                            restRots, liveRots, restHipsPos, liveHipsPos, liveExprJson, new int[] { -1, -1 }
                        );
                        File.WriteAllText(Path.Combine(outDir, "current_pose.json"), curPoseJson, new UTF8Encoding(false));
                    }
                    try
                    {
                        string rpJson = BuildRenderProfileJson(outDir, matReg);
                        File.WriteAllText(Path.Combine(outDir, "render_profile.json"), rpJson, new UTF8Encoding(false));
                    }
                    catch { }
                    string spaceAndScaleJson = BuildSpaceAndScaleJson(charRootTr, abmxPresent, abmxMods, negPartIds, negBoneNames);
                    string physicsSummaryJson = BuildPhysicsSummaryJson(physicsSummaryRecords);
                    string exprSummaryJson = BuildExpressionSummaryJson(cha, baseParts);
                    string matSummaryJson = BuildMaterialSummaryJson(matReg.Summaries);
                    string intimateMetaJson = BuildIntimateMetaJson(cha, boneCol, baseParts);
                    string sourceCardJson = BuildSourceCardJson(cardCtx);

                    StringBuilder manSb = new StringBuilder();
                    manSb.Append("{\n");
                    manSb.Append("  \"format\": \"kk_maya_v2\",\n");
                    manSb.Append("  \"schemaVersion\": \"5.0.0\",\n");
                    manSb.Append("  \"assetClass\": \"character\",\n");
                    manSb.Append("  \"exporter\": \"").Append(EscapeJson(PluginName)).Append(" v").Append(EscapeJson(Version)).Append("\",\n");
                    manSb.Append("  \"characterName\": \"").Append(EscapeJson(charName)).Append("\",\n");
                    manSb.Append("  \"sex\": \"").Append(cha.sex == 0 ? "male" : "female").Append("\",\n");
                    manSb.Append("  \"hasMainHair\": ").Append(hasMainHair ? "true" : "false").Append(",\n");
                    manSb.AppendFormat(CultureInfo.InvariantCulture, "  \"hohoAkaRate\": {0:F4},\n", hohoRate);
                    manSb.Append("  \"exportedAt\": \"").Append(EscapeJson(DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss", CultureInfo.InvariantCulture))).Append("\",\n");
                    manSb.Append("  \"coordinateSpace\": \"unity_left_handed_y_up_meters\",\n");
                    manSb.Append("  \"sourceCard\": ").Append(sourceCardJson).Append(",\n");
                    manSb.AppendFormat(CultureInfo.InvariantCulture, "  \"studioWorldTransform\": {{\"pos\":[{0},{1},{2}],\"rot\":[{3},{4},{5},{6}]}},\n",
                        charRootTr.position.x.ToString("R", CultureInfo.InvariantCulture),
                        charRootTr.position.y.ToString("R", CultureInfo.InvariantCulture),
                        charRootTr.position.z.ToString("R", CultureInfo.InvariantCulture),
                        charRootTr.rotation.x.ToString("R", CultureInfo.InvariantCulture),
                        charRootTr.rotation.y.ToString("R", CultureInfo.InvariantCulture),
                        charRootTr.rotation.z.ToString("R", CultureInfo.InvariantCulture),
                        charRootTr.rotation.w.ToString("R", CultureInfo.InvariantCulture));
                    manSb.Append("  \"spaceAndScale\": ").Append(spaceAndScaleJson).Append(",\n");
                    manSb.AppendFormat(CultureInfo.InvariantCulture,
                        "  \"accessoryStates\": {{\n    \"pluginPresent\": {0},\n    \"ruleCount\": {1},\n    \"slots\": {{\n{2}\n    }}\n  }},\n",
                        anyAccStatesPlugin ? "true" : "false",
                        totalAccStateRules,
                        string.Join(",\n", topAccStateSlots.ToArray()));
                    manSb.Append("  \"physicsSummary\": ").Append(physicsSummaryJson).Append(",\n");
                    manSb.Append("  \"expressionSummary\": ").Append(exprSummaryJson).Append(",\n");
                    manSb.Append("  \"materialSummary\": ").Append(matSummaryJson).Append(",\n");
                    manSb.Append("  \"intimateMeta\": ").Append(intimateMetaJson).Append(",\n");
                    manSb.Append("  \"fallback_ledger\": ").Append(ledger.ToJsonArray("  ")).Append(",\n");
                    manSb.Append("  \"skeleton\": \"skeleton.json\",\n");
                    manSb.Append("  \"materials\": \"materials.json\",\n");
                    manSb.Append("  \"expressions\": \"expressions.json\",\n");
                    manSb.Append("  \"physics\": \"physics.json\",\n");
                    manSb.Append("  \"currentPose\": \"current_pose.json\",\n");
                    manSb.Append("  \"renderProfile\": \"render_profile.json\",\n");
                    manSb.AppendFormat(CultureInfo.InvariantCulture, "  \"defaultSlotIndex\": {0},\n", slotsToExport[0]);
                    manSb.Append("  \"baseParts\": [\n").Append(string.Join(",\n", baseParts.Select(p => PartInfoToJson(p, "    ")).ToArray())).Append("\n  ],\n");
                    manSb.Append("  \"outfits\": [\n").Append(string.Join(",\n", outfitSlotJsonEntries.ToArray())).Append("\n  ]\n");
                    manSb.Append("}\n");
                    File.WriteAllText(Path.Combine(outDir, "kk_maya_manifest.json"), manSb.ToString(), new UTF8Encoding(false));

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
            string outDir, Matrix4x4 worldToChar, MaterialRegistry matReg, BoneCollector boneCol, ref int meshCounter,
            FallbackLedger ledger = null)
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
                    SourceSlotMeta clothSlot = new SourceSlotMeta
                    {
                        Domain = "clothes",
                        SlotIndex = slot,
                        SubSlot = kindKey,
                        HairSlotIndex = -1,
                        IsMainHairSlot = false,
                        IsAccessorySlot = false,
                        SemanticType = "clothes"
                    };
                    ExportedPartInfo info = ExportRenderer(
                        rend, partId, "Clothes", kindKey, slot, state,
                        outDir, worldToChar, matReg, boneCol, _exportBlendShapes.Value,
                        cha, clothSlot, ledger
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
            bool isMnpb = (n == "o_mnpb");
            if (mats != null && mats.Length > 0)
            {
                int nonNullMats = 0;
                int skipMatCount = 0;
                for (int i = 0; i < mats.Length; i++)
                {
                    Material m = mats[i];
                    if (m == null || m.shader == null) continue;
                    nonNullMats++;
                    string sn = m.shader.name.ToLowerInvariant();
                    if (sn.Contains("bonelyfans") || sn.Contains("shadowcast") || sn.Contains("alphamaskmultiply")
                        || sn.EndsWith("/mnpb") || sn.Contains("mosaic") || sn.Contains("censor"))
                    {
                        skipMatCount++;
                    }
                    else if (isMnpb && (sn.Contains("mnpb") || sn.Contains("moz") || sn.Contains("unlit")))
                    {
                        return true;
                    }
                }
                if (nonNullMats > 0 && skipMatCount == nonNullMats)
                    return true;
                if (isMnpb && nonNullMats == 0)
                    return true;
            }
            else if (isMnpb)
            {
                return true;
            }
            return false;
        }

        private class CachedBodyKMesh
        {
            public string FullPath;
            public Vector3[] Verts;
            public Vector3[] Norms;
            public Vector2[] Uvs;
            public int[] SubMatIndices;
            public int[][] SubIndices;
            public int[] BoneIds;
            public BoneWeight[] Weights;
            public List<string> BsNames;
            public List<int[]> BsDeltaIndices;
            public List<Vector3[]> BsDeltaVecs;
            public List<KeyValuePair<int, Vector2[]>> ExtraUvs;
        }

        private static bool IsHeadOrFaceExpressionPart(string category, string topoKind, string goName)
        {
            if (string.Equals(category, "Head", StringComparison.OrdinalIgnoreCase))
                return true;
            if (!string.IsNullOrEmpty(topoKind))
            {
                string tk = topoKind.ToLowerInvariant();
                if (tk == "face_card" || tk == "eyebrow_card" || tk == "eyelash_card" || tk == "iris_card")
                    return true;
            }
            if (!string.IsNullOrEmpty(goName))
            {
                string gn = goName.ToLowerInvariant();
                if (gn.Contains("o_head") || gn.Contains("o_face") || gn.Contains("o_mayuge")
                    || gn.Contains("o_eyelash") || gn.Contains("o_eyeline") || gn.Contains("o_hitomi")
                    || gn.Contains("o_sirome") || gn.Contains("o_tooth") || gn.Contains("o_tang")
                    || gn.Contains("o_namida") || gn.Contains("cf_o_face") || gn.Contains("cm_o_face"))
                    return true;
            }
            return false;
        }

        private static bool _pushupReflectInit = false;
        private static Type _pushupPluginType = null;
        private static Type _pushupCtrlType = null;
        private static MethodInfo _pushupGetCtrlMi = null;
        private static MethodInfo _pushupRecalcMi = null;
        private static MethodInfo _pushupClothesEvtMi = null;

        private static bool IsBodyShapeOrBustJoint(string name)
        {
            if (string.IsNullOrEmpty(name)) return false;
            string n = name.ToLowerInvariant();
            return n.StartsWith("cf_s_") || n.StartsWith("cm_s_")
                || n.StartsWith("cf_d_bust") || n.StartsWith("cm_d_bust")
                || n.StartsWith("cf_j_bust") || n.StartsWith("cm_j_bust")
                || n.StartsWith("cf_j_bnip") || n.StartsWith("cm_j_bnip")
                || n.StartsWith("cf_d_bnip") || n.StartsWith("cm_d_bnip")
                || n.StartsWith("cf_s_bnip") || n.StartsWith("cm_s_bnip");
        }

        private static Transform FindBodyRootTransform(ChaControl cha)
        {
            if (cha == null) return null;
            Transform searchRoot = cha.objBodyBone != null ? cha.objBodyBone.transform : cha.transform;
            if (searchRoot != null)
            {
                Transform[] trs = searchRoot.GetComponentsInChildren<Transform>(true);
                for (int i = 0; i < trs.Length; i++)
                {
                    Transform t = trs[i];
                    if (t != null && (t.name == "cf_j_root" || t.name == "cm_j_root"))
                        return t;
                }
            }
            return searchRoot;
        }

        private static void EnsurePushupReflection()
        {
            if (_pushupReflectInit) return;
            _pushupReflectInit = true;
            try
            {
                Assembly[] asms = AppDomain.CurrentDomain.GetAssemblies();
                Assembly pushupAsm = null;
                for (int i = 0; i < asms.Length; i++)
                {
                    if (string.Equals(asms[i].GetName().Name, "KK_Pushup", StringComparison.OrdinalIgnoreCase))
                    {
                        pushupAsm = asms[i];
                        break;
                    }
                }
                if (pushupAsm == null) return;
                _pushupPluginType = pushupAsm.GetType("KK_Plugins.Pushup");
                _pushupCtrlType = pushupAsm.GetType("KK_Plugins.Pushup+PushupController");
                if (_pushupPluginType != null)
                    _pushupGetCtrlMi = _pushupPluginType.GetMethod("GetCharaController", BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Static, null, new Type[] { typeof(ChaControl) }, null);
                if (_pushupCtrlType != null)
                {
                    _pushupRecalcMi = _pushupCtrlType.GetMethod("RecalculateBody", BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance, null, new Type[] { typeof(bool), typeof(bool) }, null);
                    _pushupClothesEvtMi = _pushupCtrlType.GetMethod("ClothesStateChangeEvent", BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance, null, Type.EmptyTypes, null);
                }
            }
            catch { }
        }

        private void RefreshBodyShapeAndPushup(ChaControl cha, CharacterSnapshot snap)
        {
            if (cha == null) return;
            DisableDynamicBones(cha, snap);
            try
            {
                EnsurePushupReflection();
                if (_pushupCtrlType != null)
                {
                    object ctrl = null;
                    if (_pushupGetCtrlMi != null)
                        ctrl = _pushupGetCtrlMi.Invoke(null, new object[] { cha });
                    if (ctrl == null)
                        ctrl = cha.GetComponent(_pushupCtrlType);
                    if (ctrl != null)
                    {
                        if (_pushupRecalcMi != null)
                            _pushupRecalcMi.Invoke(ctrl, new object[] { true, false });
                        else if (_pushupClothesEvtMi != null)
                            _pushupClothesEvtMi.Invoke(ctrl, null);
                    }
                }
            }
            catch { }
            try { cha.UpdateShapeBody(); } catch { }
            try { cha.UpdateShapeBodyCalcForce(); } catch { }
            DisableDynamicBones(cha, snap);
        }

        private static Dictionary<Transform, KeyValuePair<Vector3, Quaternion>> CaptureHumanoidPoseJoints(ChaControl cha)
        {
            Dictionary<Transform, KeyValuePair<Vector3, Quaternion>> map = new Dictionary<Transform, KeyValuePair<Vector3, Quaternion>>();
            if (cha == null) return map;
            Transform root = cha.objBodyBone != null ? cha.objBodyBone.transform : cha.transform;
            if (root == null) return map;
            Transform[] trs = root.GetComponentsInChildren<Transform>(true);
            for (int i = 0; i < trs.Length; i++)
            {
                Transform t = trs[i];
                if (t == null) continue;
                string n = t.name;
                if (IsBodyShapeOrBustJoint(n) || n == "cf_j_root" || n == "cm_j_root")
                    continue;
                if (IsAnimationJointName(n))
                {
                    if (!map.ContainsKey(t))
                        map[t] = new KeyValuePair<Vector3, Quaternion>(t.localPosition, t.localRotation);
                }
            }
            return map;
        }

        private static bool CaptureClothedBodyFitDelta(
            ChaControl cha,
            SkinnedMeshRenderer smr,
            Matrix4x4 worldToChar,
            Vector3[] bareVerts,
            Dictionary<Transform, KeyValuePair<Vector3, Quaternion>> barePoseJoints,
            Transform bareRootTr,
            Matrix4x4 bareRootInChar,
            float thresholdMeters,
            out int[] outIndices,
            out Vector3[] outDeltas,
            out float outMaxDispMeters)
        {
            outIndices = null;
            outDeltas = null;
            outMaxDispMeters = 0f;
            if (smr == null || smr.sharedMesh == null || bareVerts == null) return false;
            if (smr.sharedMesh.vertexCount != bareVerts.Length) return false;

            bool origRendEnabled = smr.enabled;
            List<GameObject> activatedAncestors = new List<GameObject>();
            List<MonoBehaviour> tempDisabledDyn = new List<MonoBehaviour>();
            List<KeyValuePair<Transform, KeyValuePair<Vector3, Quaternion>>> savedPose = new List<KeyValuePair<Transform, KeyValuePair<Vector3, Quaternion>>>();
            Mesh baked = null;
            List<int> dIdx = new List<int>();
            List<Vector3> dVec = new List<Vector3>();
            float maxSq = 0f;

            try
            {
                Transform dynRoot = (cha != null && cha.objTop != null) ? cha.objTop.transform : (cha != null ? cha.transform : null);
                if (dynRoot != null)
                {
                    MonoBehaviour[] mbs = dynRoot.GetComponentsInChildren<MonoBehaviour>(true);
                    for (int i = 0; i < mbs.Length; i++)
                    {
                        MonoBehaviour mb = mbs[i];
                        if (mb == null || !mb.enabled) continue;
                        if (mb is DynamicBone || mb is DynamicBone_Ver01 || mb is DynamicBone_Ver02)
                        {
                            mb.enabled = false;
                            tempDisabledDyn.Add(mb);
                        }
                    }
                }

                Transform curAnc = smr.transform;
                while (curAnc != null)
                {
                    if (!curAnc.gameObject.activeSelf)
                        activatedAncestors.Add(curAnc.gameObject);
                    curAnc = curAnc.parent;
                }
                for (int ai = activatedAncestors.Count - 1; ai >= 0; ai--)
                    activatedAncestors[ai].SetActive(true);
                if (!origRendEnabled) smr.enabled = true;

                if (barePoseJoints != null)
                {
                    foreach (KeyValuePair<Transform, KeyValuePair<Vector3, Quaternion>> kv in barePoseJoints)
                    {
                        Transform t = kv.Key;
                        if (t == null || IsBodyShapeOrBustJoint(t.name)) continue;
                        savedPose.Add(new KeyValuePair<Transform, KeyValuePair<Vector3, Quaternion>>(
                            t, new KeyValuePair<Vector3, Quaternion>(t.localPosition, t.localRotation)));
                        t.localPosition = kv.Value.Key;
                        t.localRotation = kv.Value.Value;
                    }
                }

                Matrix4x4 alignToBareRoot = Matrix4x4.identity;
                if (bareRootTr != null)
                {
                    Matrix4x4 curRootInChar = worldToChar * Matrix4x4.TRS(bareRootTr.position, bareRootTr.rotation, Vector3.one);
                    alignToBareRoot = bareRootInChar * curRootInChar.inverse;
                }

                Matrix4x4 bakeToChar = worldToChar * Matrix4x4.TRS(smr.transform.position, smr.transform.rotation, Vector3.one);
                baked = new Mesh();
                smr.BakeMesh(baked);
                Vector3[] rawVerts = baked.vertices;
                if (rawVerts == null || rawVerts.Length != bareVerts.Length) return false;

                float threshSq = thresholdMeters * thresholdMeters;
                for (int v = 0; v < rawVerts.Length; v++)
                {
                    Vector3 charV = alignToBareRoot.MultiplyPoint3x4(bakeToChar.MultiplyPoint3x4(rawVerts[v]));
                    Vector3 d = charV - bareVerts[v];
                    float sq = d.sqrMagnitude;
                    if (sq > maxSq) maxSq = sq;
                    if (sq > threshSq)
                    {
                        dIdx.Add(v);
                        dVec.Add(d);
                    }
                }
                outMaxDispMeters = Mathf.Sqrt(maxSq);
            }
            finally
            {
                if (baked != null) UnityEngine.Object.Destroy(baked);
                for (int si = 0; si < savedPose.Count; si++)
                {
                    Transform t = savedPose[si].Key;
                    if (t != null)
                    {
                        t.localPosition = savedPose[si].Value.Key;
                        t.localRotation = savedPose[si].Value.Value;
                    }
                }
                for (int di = 0; di < tempDisabledDyn.Count; di++)
                {
                    if (tempDisabledDyn[di] != null)
                        tempDisabledDyn[di].enabled = true;
                }
                if (smr.enabled != origRendEnabled) smr.enabled = origRendEnabled;
                for (int ai = 0; ai < activatedAncestors.Count; ai++)
                    activatedAncestors[ai].SetActive(false);
            }

            if (dIdx.Count == 0) return false;
            outIndices = dIdx.ToArray();
            outDeltas = dVec.ToArray();
            return true;
        }

        private ExportedPartInfo ExportRenderer(
            Renderer rend, string partId, string category, string subCategory, int slotIndex, int clothesState,
            string outDir, Matrix4x4 worldToChar, MaterialRegistry matReg, BoneCollector boneCol, bool exportBlendShapes,
            ChaControl cha = null, SourceSlotMeta sourceSlot = null, FallbackLedger ledger = null,
            CachedBodyKMesh captureKmesh = null)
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
            if (srcMesh == null || srcMesh.vertexCount == 0)
            {
                if (ledger != null)
                    ledger.Add("EXP_MESH_EMPTY_OR_NULL", "warn", partId, "网格为空或顶点数为 0，已跳过导出", "skip_part", true, "{}");
                return null;
            }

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

            string assetClass = ResolveAssetClass(category);
            string topoKind = ClassifyMeshTopologyKind(cha, rend, category, mats);
            SourceSlotMeta effSlot = sourceSlot ?? new SourceSlotMeta
            {
                Domain = string.Equals(category, "Prop", StringComparison.OrdinalIgnoreCase) ? "prop" : "base_body",
                SlotIndex = slotIndex,
                SubSlot = subCategory ?? ""
            };

            Vector3[] verts;
            Vector3[] norms;
            Vector2[] uvs;
            int[][] subIndices = new int[subCount][];
            int[] boneIds = new int[0];
            string[] boneNames = new string[0];
            BoneWeight[] weights = null;
            int attachBoneId = 0;
            int rootBoneId = -1;
            string rootBoneName = "";

            List<string> bsNames = new List<string>();
            List<int[]> bsDeltaIndices = new List<int[]>();
            List<Vector3[]> bsDeltaVecs = new List<Vector3[]>();

            if (isSkinned)
            {
                boneCol.AddSmrBones(smr);
                if (smr.rootBone != null)
                {
                    rootBoneId = smr.rootBone.GetInstanceID();
                    rootBoneName = smr.rootBone.name;
                }
                NegativeScaleMeta negMeta = ComputeNegativeScaleMeta(rend.transform, worldToChar, false, ledger, partId);

                // Record original active state before temporarily activating for BakeMesh
                bool origGoActive = smr.gameObject.activeSelf;
                bool origRendEnabled = smr.enabled;
                bool wasActiveInHierarchy = origRendEnabled && smr.gameObject.activeInHierarchy;

                bool zeroAllForBase = IsHeadOrFaceExpressionPart(category, topoKind, rend.gameObject.name);
                int bsCount = srcMesh.blendShapeCount;
                float[] prevWeights = new float[bsCount];
                for (int b = 0; b < bsCount; b++)
                    prevWeights[b] = smr.GetBlendShapeWeight(b);

                List<GameObject> activatedAncestors = new List<GameObject>();
                try
                {
                    if (exportBlendShapes && bsCount > 0)
                    {
                        Transform curAnc = smr.transform;
                        while (curAnc != null)
                        {
                            if (!curAnc.gameObject.activeSelf)
                                activatedAncestors.Add(curAnc.gameObject);
                            curAnc = curAnc.parent;
                        }
                        for (int ai = activatedAncestors.Count - 1; ai >= 0; ai--)
                            activatedAncestors[ai].SetActive(true);
                    }
                    if (exportBlendShapes && bsCount > 0 && !origRendEnabled)
                        smr.enabled = true;

                    if (zeroAllForBase)
                    {
                        for (int b = 0; b < bsCount; b++)
                        {
                            if (prevWeights[b] != 0f) smr.SetBlendShapeWeight(b, 0f);
                        }
                    }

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
                        boneNames = new string[bones.Length];
                        bool hasNullBone = false;
                        for (int b = 0; b < bones.Length; b++)
                        {
                            if (bones[b] != null)
                            {
                                boneIds[b] = bones[b].GetInstanceID();
                                boneNames[b] = bones[b].name;
                            }
                            else
                            {
                                boneIds[b] = 0;
                                boneNames[b] = "";
                                hasNullBone = true;
                            }
                        }
                        if (hasNullBone && ledger != null)
                            ledger.Add("EXP_MESH_SKIN_BONES_MISSING", "warn", partId, "SMR 影响骨数组存在空引用，已填 0 兜底", "zero_missing_bone_id", true, "{}");
                        weights = srcMesh.boneWeights;
                    }
                    else
                    {
                        Transform anc = FindAttachBone(rend.transform, boneCol);
                        attachBoneId = anc != null ? anc.GetInstanceID() : 0;
                        if (anc != null && rootBoneId < 0) { rootBoneId = attachBoneId; rootBoneName = anc.name; }
                    }

                    if (exportBlendShapes && bsCount > 0)
                    {
                        Mesh bakedTarget = new Mesh();
                        for (int b = 0; b < bsCount; b++)
                        {
                            if (!zeroAllForBase && Mathf.Abs(prevWeights[b]) > 0.01f)
                                continue;
                            string bsName = srcMesh.GetBlendShapeName(b);
                            try
                            {
                                smr.SetBlendShapeWeight(b, 100f);
                                smr.BakeMesh(bakedTarget);
                                smr.SetBlendShapeWeight(b, zeroAllForBase ? 0f : prevWeights[b]);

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
                            catch (Exception exBs)
                            {
                                if (ledger != null)
                                    ledger.Add("EXP_EXPR_BLENDSHAPE_UNREADABLE", "warn", partId + ":" + bsName,
                                        "BlendShape BakeMesh 失败: " + exBs.Message, "skip_single_blendshape", true, "{}");
                            }
                        }
                        UnityEngine.Object.Destroy(bakedTarget);
                    }

                    UnityEngine.Object.Destroy(bakedBase);
                }
                catch (Exception exBake)
                {
                    if (ledger != null)
                        ledger.Add("EXP_MESH_BAKE_FAILED", "error", partId, "SMR BakeMesh 异常，已跳过该部件: " + exBake.Message, "skip_part", true, "{}");
                    return null;
                }
                finally
                {
                    for (int b = 0; b < bsCount; b++)
                        smr.SetBlendShapeWeight(b, prevWeights[b]);
                    if (smr.enabled != origRendEnabled) smr.enabled = origRendEnabled;
                    for (int ai = 0; ai < activatedAncestors.Count; ai++)
                        activatedAncestors[ai].SetActive(false);
                }

                List<KeyValuePair<int, Vector2[]>> extraUvs = CollectExtraUVs(srcMesh, verts.Length);
                List<int> uvChs = new List<int>();
                if (uvs != null && uvs.Length == verts.Length) uvChs.Add(1);
                for (int ui = 0; ui < extraUvs.Count; ui++) uvChs.Add(extraUvs[ui].Key);

                if (captureKmesh != null)
                {
                    captureKmesh.FullPath = fullMeshPath;
                    captureKmesh.Verts = verts;
                    captureKmesh.Norms = norms;
                    captureKmesh.Uvs = uvs;
                    captureKmesh.SubMatIndices = subMatIndices;
                    captureKmesh.SubIndices = subIndices;
                    captureKmesh.BoneIds = boneIds;
                    captureKmesh.Weights = weights;
                    captureKmesh.BsNames = new List<string>(bsNames);
                    captureKmesh.BsDeltaIndices = new List<int[]>(bsDeltaIndices);
                    captureKmesh.BsDeltaVecs = new List<Vector3[]>(bsDeltaVecs);
                    captureKmesh.ExtraUvs = extraUvs;
                }

                WriteBinaryKMesh(
                    fullMeshPath, verts, norms, uvs, subMatIndices, subIndices,
                    boneIds, weights, bsNames, bsDeltaIndices, bsDeltaVecs, extraUvs
                );
                bool hasSkCenter;
                Vector3 skCenter = ComputeVerticesBoundsCenter(verts, out hasSkCenter);
                return new ExportedPartInfo
                {
                    Id = partId,
                    Name = rend.gameObject.name,
                    Category = category,
                    SubCategory = subCategory,
                    AssetClass = assetClass,
                    MeshTopologyKind = topoKind,
                    SourceSlot = effSlot,
                    NegativeScale = negMeta,
                    SlotIndex = slotIndex,
                    ClothesState = clothesState,
                    MeshFile = relMeshPath,
                    IsSkinned = boneIds.Length > 0 && weights != null && weights.Length == verts.Length,
                    AttachBoneId = attachBoneId,
                    RootBoneId = rootBoneId,
                    RootBoneName = rootBoneName,
                    SkinInfluenceBoneIds = boneIds,
                    SkinInfluenceBoneNames = boneNames,
                    MaterialIndices = subMatIndices,
                    UvChannels = uvChs,
                    Active = wasActiveInHierarchy,
                    VertexCount = verts.Length,
                    BlendShapeCount = bsNames.Count,
                    ShadowCasting = rend.shadowCastingMode.ToString(),
                    ReceiveShadows = rend.receiveShadows,
                    BlendShapeNames = bsNames,
                    BoundsCenter = skCenter,
                    HasBoundsCenter = hasSkCenter,
                    SourceObject = rend.gameObject
                };
            }
            else
            {
                // Rigid MeshRenderer (accessories / hair ornaments)
                Matrix4x4 objToChar = worldToChar * rend.transform.localToWorldMatrix;
                float objDet = ComputeMatrix3x3Determinant(objToChar);
                Matrix4x4 normalMat = Mathf.Abs(objDet) < 1e-8f ? Matrix4x4.identity : objToChar.inverse.transpose;
                bool flipWinding = objDet < -1e-7f;
                NegativeScaleMeta rigidNegMeta = ComputeNegativeScaleMeta(rend.transform, worldToChar, flipWinding, ledger, partId);
                if (flipWinding && ledger != null)
                    ledger.Add("EXP_MESH_NEGATIVE_SCALE_FLIPPED", "info", partId, "负缩放刚体已自动翻转三角绕序", "winding_flipped", true, "{}");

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
                        norms[i] = normalMat.MultiplyVector(rawNorms[i]).normalized;
                }
                else
                {
                    norms = new Vector3[0];
                }

                for (int s = 0; s < subCount; s++)
                {
                    int[] tris = srcMesh.GetTriangles(s);
                    if (flipWinding && tris != null)
                    {
                        for (int ti = 0; ti + 2 < tris.Length; ti += 3)
                        {
                            int tmp = tris[ti + 1];
                            tris[ti + 1] = tris[ti + 2];
                            tris[ti + 2] = tmp;
                        }
                    }
                    subIndices[s] = tris;
                }

                Transform anc = FindAttachBone(rend.transform, boneCol);
                if (anc != null)
                {
                    boneCol.AddBoneWithAncestors(anc);
                    attachBoneId = anc.GetInstanceID();
                    rootBoneId = attachBoneId;
                    rootBoneName = anc.name;
                }

                List<KeyValuePair<int, Vector2[]>> rigidExtraUvs = CollectExtraUVs(srcMesh, verts.Length);
                List<int> rigidUvChs = new List<int>();
                if (uvs != null && uvs.Length == verts.Length) rigidUvChs.Add(1);
                for (int ui = 0; ui < rigidExtraUvs.Count; ui++) rigidUvChs.Add(rigidExtraUvs[ui].Key);

                WriteBinaryKMesh(
                    fullMeshPath, verts, norms, uvs, subMatIndices, subIndices,
                    boneIds, weights, bsNames, bsDeltaIndices, bsDeltaVecs, rigidExtraUvs
                );
                bool hasRgCenter;
                Vector3 rgCenter = ComputeVerticesBoundsCenter(verts, out hasRgCenter);

                return new ExportedPartInfo
                {
                    Id = partId,
                    Name = rend.gameObject.name,
                    Category = category,
                    SubCategory = subCategory,
                    AssetClass = assetClass,
                    MeshTopologyKind = topoKind,
                    SourceSlot = effSlot,
                    NegativeScale = rigidNegMeta,
                    SlotIndex = slotIndex,
                    ClothesState = clothesState,
                    MeshFile = relMeshPath,
                    IsSkinned = false,
                    AttachBoneId = attachBoneId,
                    RootBoneId = rootBoneId,
                    RootBoneName = rootBoneName,
                    SkinInfluenceBoneIds = boneIds,
                    SkinInfluenceBoneNames = boneNames,
                    MaterialIndices = subMatIndices,
                    UvChannels = rigidUvChs,
                    Active = rend.enabled && rend.gameObject.activeInHierarchy,
                    VertexCount = verts.Length,
                    BlendShapeCount = bsNames.Count,
                    ShadowCasting = rend.shadowCastingMode.ToString(),
                    ReceiveShadows = rend.receiveShadows,
                    BlendShapeNames = bsNames,
                    BoundsCenter = rgCenter,
                    HasBoundsCenter = hasRgCenter,
                    SourceObject = rend.gameObject
                };
            }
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
            string rolePart = string.IsNullOrEmpty(rec.Role)
                ? ""
                : string.Format(CultureInfo.InvariantCulture, ",\n      \"role\": \"{0}\"", EscapeJson(rec.Role));
            outList.Add(string.Format(
                CultureInfo.InvariantCulture,
                "    {{\n      \"id\": {0},\n      \"parentId\": {1},\n      \"name\": \"{2}\",\n      \"wpos\": [{3:F6}, {4:F6}, {5:F6}],\n      \"wrot\": [{6:F6}, {7:F6}, {8:F6}, {9:F6}],\n      \"lscale\": [{10:F6}, {11:F6}, {12:F6}],\n      \"worldMatrix\": {14},\n      \"lossyScale\": [{15:F6}, {16:F6}, {17:F6}],\n      \"hasNegativeScale\": {18},\n      \"abmx\": {19}{13}\n    }}",
                rec.Id,
                hasParent ? rec.ParentId.ToString(CultureInfo.InvariantCulture) : "null",
                EscapeJson(rec.Name),
                SafeFloat(rec.Pos.x), SafeFloat(rec.Pos.y), SafeFloat(rec.Pos.z),
                SafeFloat(rec.Rot.x), SafeFloat(rec.Rot.y), SafeFloat(rec.Rot.z), SafeFloat(rec.Rot.w, 1.0f),
                SafeFloat(rec.LocalScale.x, 1.0f), SafeFloat(rec.LocalScale.y, 1.0f), SafeFloat(rec.LocalScale.z, 1.0f),
                rolePart,
                FormatMatrix4x4RowMajorJson(rec.CharSpaceMatrix),
                SafeFloat(rec.LossyScale.x, 1.0f), SafeFloat(rec.LossyScale.y, 1.0f), SafeFloat(rec.LossyScale.z, 1.0f),
                rec.HasNegativeScale ? "true" : "false",
                FormatAbmxRecordJson(rec.Abmx)
            ));

            List<BoneRecord> kids;
            if (childrenMap.TryGetValue(rec.Id, out kids))
            {
                kids.Sort((a, b) => string.CompareOrdinal(a.Name, b.Name));
                for (int i = 0; i < kids.Count; i++)
                    CollectSkeletonRecordRecursive(kids[i], col, childrenMap, visited, outList);
            }
        }

        private static string BuildExpressionsJson(ChaControl cha, Dictionary<GameObject, ExportedPartInfo> goToPartMap, FallbackLedger ledger = null)
        {
            StringBuilder sb = new StringBuilder();
            sb.AppendLine("{");
            sb.AppendLine("  \"eyebrow\": " + SerializeFbsController(cha.eyebrowCtrl, "eyebrow", goToPartMap, ledger) + ",");
            sb.AppendLine("  \"eyes\": " + SerializeFbsController(cha.eyesCtrl, "eyes", goToPartMap, ledger) + ",");
            sb.AppendLine("  \"mouth\": " + SerializeFbsController(cha.mouthCtrl, "mouth", goToPartMap, ledger));
            sb.AppendLine("}");
            return sb.ToString();
        }

        private static string SerializeFbsController(
            FBSBase ctrl, string groupKey, Dictionary<GameObject, ExportedPartInfo> goToPartMap, FallbackLedger ledger)
        {
            if (ctrl == null || ctrl.FBSTarget == null || ctrl.FBSTarget.Length == 0)
            {
                if (ledger != null)
                    ledger.Add("EXP_EXPR_FBS_MISSING", "warn", groupKey ?? "fbs",
                        "角色缺少 " + (groupKey ?? "FBS") + " 表情控制器，已输出空预设表", "empty_fbs_patterns", true, "{}");
                return "{ \"patternCount\": 0, \"patterns\": [] }";
            }

            int maxPtn = 0;
            for (int t = 0; t < ctrl.FBSTarget.Length; t++)
            {
                FBSTargetInfo ti = ctrl.FBSTarget[t];
                if (ti != null && ti.PtnSet != null && ti.PtnSet.Length > maxPtn)
                    maxPtn = ti.PtnSet.Length;
            }

            int dupRemoved = 0;
            int crossFiltered = 0;
            List<string> ptnEntries = new List<string>();
            for (int p = 0; p < maxPtn; p++)
            {
                List<string> targetEntries = new List<string>();
                HashSet<string> seenTargets = new HashSet<string>(StringComparer.Ordinal);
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

                    bool hadAny = !string.IsNullOrEmpty(closeName) || !string.IsNullOrEmpty(openName);
                    if (IsCrossPrefixShape(groupKey, closeName)) { closeName = ""; crossFiltered++; }
                    if (IsCrossPrefixShape(groupKey, openName)) { openName = ""; crossFiltered++; }
                    if (hadAny && string.IsNullOrEmpty(closeName) && string.IsNullOrEmpty(openName)) continue;

                    string dedupKey = partId + "|" + closeName + "|" + openName;
                    if (seenTargets.Contains(dedupKey))
                    {
                        dupRemoved++;
                        continue;
                    }
                    seenTargets.Add(dedupKey);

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

            if (dupRemoved > 0 && ledger != null)
                ledger.Add("EXP_EXPR_DUP_TARGET_DEDUPED", "info", groupKey ?? "fbs",
                    "已清理 expressions.json 重复目标行", "dedup_expression_target", true,
                    string.Format(CultureInfo.InvariantCulture, "{{\"count\":{0}}}", dupRemoved));
            if (crossFiltered > 0 && ledger != null)
                ledger.Add("EXP_EXPR_CROSS_PREFIX_FILTERED", "warn", groupKey ?? "fbs",
                    "已过滤表情组内跨组串前缀脏映射", "filter_cross_prefix_target", true,
                    string.Format(CultureInfo.InvariantCulture, "{{\"count\":{0}}}", crossFiltered));

            return string.Format(
                CultureInfo.InvariantCulture,
                "{{\n    \"patternCount\": {0},\n    \"patterns\": [\n{1}\n    ]\n  }}",
                maxPtn,
                string.Join(",\n", ptnEntries.ToArray())
            );
        }

        private static bool IsSlotOutfitTransform(Transform t, Transform charRoot)
        {
            Transform cur = t;
            while (cur != null && cur != charRoot)
            {
                string n = cur.name;
                if (n.StartsWith("ct_", StringComparison.OrdinalIgnoreCase) ||
                    n.StartsWith("ca_slot", StringComparison.OrdinalIgnoreCase))
                    return true;
                cur = cur.parent;
            }
            return false;
        }

        private void CollectDynamicBones(
            Transform charRoot, BoneCollector boneCol, HashSet<int> exportedRoots, List<string> outEntries, int slotIndex,
            Dictionary<GameObject, string> accNameByGo = null,
            List<Behaviour> disabledByTPose = null,
            FallbackLedger ledger = null,
            List<PhysicsChainSummaryRecord> summaryOut = null)
        {
            HashSet<Behaviour> tposeDisabledSet = new HashSet<Behaviour>();
            if (disabledByTPose != null)
            {
                for (int di = 0; di < disabledByTPose.Count; di++)
                    if (disabledByTPose[di] != null) tposeDisabledSet.Add(disabledByTPose[di]);
            }

            MonoBehaviour[] mbs = charRoot.GetComponentsInChildren<MonoBehaviour>(true);
            for (int i = 0; i < mbs.Length; i++)
            {
                MonoBehaviour mb = mbs[i];
                if (mb == null) continue;
                bool wasEnabled = mb.enabled || tposeDisabledSet.Contains(mb);

                if (mb is DynamicBone)
                {
                    DynamicBone db = (DynamicBone)mb;
                    if (db.m_Root == null)
                    {
                        if (ledger != null)
                            ledger.Add("EXP_PHYS_ROOT_MISSING", "warn", db.gameObject.name, "DynamicBone.m_Root 为空，已跳过", "skip_physics_chain", true, "{}");
                        continue;
                    }
                    if (slotIndex < 0 && IsSlotOutfitTransform(db.m_Root, charRoot)) continue;
                    if (slotIndex >= 0 && !IsSlotOutfitTransform(db.m_Root, charRoot)) continue;
                    int key = db.m_Root.GetInstanceID();
                    if (exportedRoots.Contains(key)) continue;
                    exportedRoots.Add(key);

                    int prunedTips = 0;
                    List<List<int>> chains = ExtractBoneChains(db.m_Root, db.m_Exclusions, boneCol, out prunedTips);
                    if (chains.Count == 0) continue;
                    PhysicsMeta pm = ClassifyPhysicsMeta(db.m_Root, accNameByGo);
                    string pName = string.IsNullOrEmpty(pm.SlotTag)
                        ? (db.gameObject.name + "_" + db.m_Root.name)
                        : (pm.SlotTag + "_" + db.m_Root.name);
                    outEntries.Add(FormatPhysicsJson(
                        pName, "DynamicBone", pm, slotIndex, prunedTips,
                        db.m_Root.GetInstanceID(), db.m_Root.name,
                        db.m_Damping, db.m_Elasticity, db.m_Stiffness, db.m_Inert, db.m_Radius,
                        db.m_Gravity, db.m_Force, chains, db.m_Colliders, boneCol,
                        wasEnabled, db.m_Exclusions, db.m_EndLength, db.m_EndOffset, db.m_FreezeAxis.ToString(), db.m_UpdateRate,
                        ledger, summaryOut
                    ));
                }
                else if (mb is DynamicBone_Ver01)
                {
                    DynamicBone_Ver01 db = (DynamicBone_Ver01)mb;
                    if (db.m_Root == null)
                    {
                        if (ledger != null)
                            ledger.Add("EXP_PHYS_ROOT_MISSING", "warn", db.gameObject.name, "DynamicBone_Ver01.m_Root 为空，已跳过", "skip_physics_chain", true, "{}");
                        continue;
                    }
                    if (slotIndex < 0 && IsSlotOutfitTransform(db.m_Root, charRoot)) continue;
                    if (slotIndex >= 0 && !IsSlotOutfitTransform(db.m_Root, charRoot)) continue;
                    int key = db.m_Root.GetInstanceID();
                    if (exportedRoots.Contains(key)) continue;
                    exportedRoots.Add(key);

                    int prunedTips = 0;
                    List<List<int>> chains = ExtractBoneChains(db.m_Root, null, boneCol, out prunedTips);
                    if (chains.Count == 0) continue;
                    PhysicsMeta pm = ClassifyPhysicsMeta(db.m_Root, accNameByGo);
                    outEntries.Add(FormatPhysicsJson(
                        string.IsNullOrEmpty(db.comment) ? db.m_Root.name : db.comment, "DynamicBone_Ver01",
                        pm, slotIndex, prunedTips,
                        db.m_Root.GetInstanceID(), db.m_Root.name,
                        db.m_Damping, db.m_Elasticity, db.m_Stiffness, db.m_Inert, db.m_Radius,
                        db.m_Gravity, db.m_Force, chains, db.m_Colliders, boneCol,
                        wasEnabled, null, db.m_EndLength, db.m_EndOffset, "None", db.m_UpdateRate,
                        ledger, summaryOut
                    ));
                }
                else if (mb is DynamicBone_Ver02)
                {
                    DynamicBone_Ver02 db = (DynamicBone_Ver02)mb;
                    Transform root = db.Root;
                    if (root == null && db.Bones != null && db.Bones.Count > 0) root = db.Bones[0];
                    if (root == null)
                    {
                        if (ledger != null)
                            ledger.Add("EXP_PHYS_ROOT_MISSING", "warn", db.gameObject.name, "DynamicBone_Ver02.Root 为空，已跳过", "skip_physics_chain", true, "{}");
                        continue;
                    }
                    if (slotIndex < 0 && IsSlotOutfitTransform(root, charRoot)) continue;
                    if (slotIndex >= 0 && !IsSlotOutfitTransform(root, charRoot)) continue;
                    int key = root.GetInstanceID();
                    if (exportedRoots.Contains(key)) continue;
                    exportedRoots.Add(key);

                    int prunedTips = 0;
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
                        chains = ExtractBoneChains(root, null, boneCol, out prunedTips);
                    }
                    if (chains.Count == 0) continue;

                    float dmp, ela, stf, inr, rad;
                    ReadDbVer02Params(db, out dmp, out ela, out stf, out inr, out rad);
                    PhysicsMeta pm = ClassifyPhysicsMeta(root, accNameByGo);
                    outEntries.Add(FormatPhysicsJson(
                        string.IsNullOrEmpty(db.Comment) ? root.name : db.Comment, "DynamicBone_Ver02",
                        pm, slotIndex, prunedTips,
                        root.GetInstanceID(), root.name,
                        dmp, ela, stf, inr, rad,
                        db.Gravity, db.Force, chains, db.Colliders, boneCol,
                        wasEnabled, null, 0f, Vector3.zero, "None", db.UpdateRate,
                        ledger, summaryOut
                    ));
                }
            }
        }

        private static void ReadDbVer02Params(
            DynamicBone_Ver02 db, out float damping, out float elasticity, out float stiffness, out float inert, out float radius)
        {
            damping = 0.15f; elasticity = 0.25f; stiffness = 0.1f; inert = 0.1f; radius = 0.05f;
            if (db == null) return;
            try
            {
                Type t = db.GetType();
                object target = db;
                FieldInfo pField = t.GetField("PatternsParams", BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic);
                if (pField != null)
                {
                    IList list = pField.GetValue(db) as IList;
                    if (list != null && list.Count > 0 && list[0] != null) target = list[0];
                }
                damping = ReadFloatMember(target, t, damping, "Damping", "m_Damping");
                elasticity = ReadFloatMember(target, t, elasticity, "Elasticity", "m_Elasticity");
                stiffness = ReadFloatMember(target, t, stiffness, "Stiffness", "m_Stiffness");
                inert = ReadFloatMember(target, t, inert, "Inert", "m_Inert");
                radius = ReadFloatMember(target, t, radius, "Radius", "m_Radius", "NextBoneLength");
            }
            catch { }
        }

        private static float ReadFloatMember(object obj, Type fallbackType, float defVal, params string[] names)
        {
            Type ot = obj != null ? obj.GetType() : fallbackType;
            for (int i = 0; i < names.Length; i++)
            {
                FieldInfo fi = ot.GetField(names[i], BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic);
                if (fi != null && fi.FieldType == typeof(float)) return (float)fi.GetValue(obj);
                PropertyInfo pi = ot.GetProperty(names[i], BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic);
                if (pi != null && pi.PropertyType == typeof(float)) return (float)pi.GetValue(obj, null);
            }
            return defVal;
        }

        private class AccessorySemanticInfo
        {
            public string SemanticType = "accessory"; // base_hair, hair_in_acc, hair_ornament, glasses_face, ear_horn_head, hand_prop, tail_wing_back, accessory
            public bool IsHairLike = false;
            public float Confidence = 0.5f;
            public List<string> Reasons = new List<string>();
            public bool HasHairShader = false;
            public bool HasOverlayPair = false;
            public bool HasDynamicBone = false;
        }

        private class PhysicsMeta
        {
            public string Category = "clothes";      // hair, accessory, clothes, bust, butt
            public string OwnerScope = "clothes";    // base_hair, acc_hair, accessory, clothes, bust, butt
            public string SemanticType = "";
            public string SlotTag = "";
            public bool FromAccessorySlot = false;
            public string FullPath = "";
        }

        private static string JoinQuotedStrings(List<string> items)
        {
            if (items == null || items.Count == 0) return "";
            List<string> q = new List<string>(items.Count);
            for (int i = 0; i < items.Count; i++) q.Add("\"" + EscapeJson(items[i]) + "\"");
            return string.Join(",", q.ToArray());
        }

        private static bool ContainsAny(string text, params string[] keys)
        {
            if (string.IsNullOrEmpty(text)) return false;
            for (int i = 0; i < keys.Length; i++)
            {
                if (text.Contains(keys[i])) return true;
            }
            return false;
        }

        private static AccessorySemanticInfo ClassifyAccessorySemantics(GameObject accGo, int accIndex, string displayName, string attachSlotName)
        {
            AccessorySemanticInfo info = new AccessorySemanticInfo();
            if (accGo == null) return info;

            string slotLow = (attachSlotName ?? "").ToLowerInvariant();
            string nameLow = ((displayName ?? "") + " " + accGo.name).ToLowerInvariant();
            bool isHeadSlot = slotLow.StartsWith("a_n_head") || slotLow.StartsWith("a_n_hair") || slotLow == "cf_j_head" || slotLow == "cm_j_head";
            bool isFaceSlot = slotLow.Contains("megane") || slotLow.Contains("nose") || slotLow.Contains("mouth");
            bool isEarSlot = slotLow.Contains("ear");
            bool isHandSlot = slotLow.Contains("hand") || slotLow.Contains("wrist");
            bool isBackWaistSlot = slotLow.Contains("back") || slotLow.Contains("waist_b");

            info.HasDynamicBone = (accGo.GetComponentsInChildren<DynamicBone>(true).Length > 0
                || accGo.GetComponentsInChildren<DynamicBone_Ver01>(true).Length > 0
                || accGo.GetComponentsInChildren<DynamicBone_Ver02>(true).Length > 0);

            Renderer[] rends = accGo.GetComponentsInChildren<Renderer>(true);
            int totalVerts = 0;
            int maxBones = 0;
            Dictionary<string, int> vertBonePairs = new Dictionary<string, int>();
            for (int i = 0; i < rends.Length; i++)
            {
                Renderer r = rends[i];
                if (r == null) continue;
                SkinnedMeshRenderer smr = r as SkinnedMeshRenderer;
                MeshFilter mf = r.GetComponent<MeshFilter>();
                Mesh m = smr != null ? smr.sharedMesh : (mf != null ? mf.sharedMesh : null);
                int vc = m != null ? m.vertexCount : 0;
                int bc = (smr != null && smr.bones != null) ? smr.bones.Length : 0;
                totalVerts += vc;
                if (bc > maxBones) maxBones = bc;
                if (vc >= 200)
                {
                    string pairKey = vc.ToString(CultureInfo.InvariantCulture) + "_" + bc.ToString(CultureInfo.InvariantCulture);
                    if (vertBonePairs.ContainsKey(pairKey)) info.HasOverlayPair = true;
                    else vertBonePairs[pairKey] = 1;
                }
                Material[] mats = r.sharedMaterials;
                if (mats != null)
                {
                    for (int mi = 0; mi < mats.Length; mi++)
                    {
                        Material mat = mats[mi];
                        if (mat == null || mat.shader == null) continue;
                        string sn = mat.shader.name.ToLowerInvariant();
                        if (sn.Contains("main_hair") || sn.Contains("toon_hair") || sn.Contains("hair_front") || sn.Contains("hair_back"))
                            info.HasHairShader = true;
                    }
                }
            }

            bool hasHeadOnlyOrnamentName = ContainsAny(nameLow,
                "fashi", "toushi", "kanzashi", "hairpin", "hairclip", "hairband", "headband",
                "crown", "tiara", "hat", "cap", "beret", "veil", "comb", "barrette", "scrunchie",
                "hairacc", "hair_acc", "发饰", "头饰", "发卡", "发夹", "发箍", "髪飾", "王冠", "冠", "帽", "簪");
            bool hasGenericOrnamentName = ContainsAny(nameLow, "ribbon", "bow", "flower", "pin", "clip", "ornament", "蝴蝶结", "花");
            bool isOrnamentMatch = hasHeadOnlyOrnamentName || (isHeadSlot && hasGenericOrnamentName);
            bool hasHairName = ContainsAny(nameLow,
                "hair", "toufa", "kami", "bang", "ahoge", "twin", "pony", "braid", "side",
                "头发", "发型", "刘海", "前髪", "後髪", "横髪");
            bool hasGlassesName = ContainsAny(nameLow, "glasses", "megane", "goggle", "mask", "eyepatch", "眼镜", "护目镜", "面具", "眼罩");
            bool hasEarHornName = ContainsAny(nameLow, "horn", "antler", "ear", "halo", "neko", "fox", "bunny", "角", "耳", "光环", "头环");
            bool hasHandPropName = ContainsAny(nameLow, "weapon", "sword", "blade", "staff", "wand", "gun", "knife", "cup", "mug", "book", "fan", "bag", "umbrella", "prop", "item", "剑", "刀", "法杖", "枪", "杯", "书", "扇", "伞", "包");
            bool hasTailWingName = ContainsAny(nameLow, "tail", "wing", "cape", "cloak", "scarf", "尾", "翼", "翅膀", "披风", "斗篷", "围巾");

            if (isHandSlot || hasHandPropName)
            {
                info.SemanticType = "hand_prop";
                info.Confidence = isHandSlot ? 0.92f : 0.80f;
                if (isHandSlot) info.Reasons.Add("hand_slot");
                if (hasHandPropName) info.Reasons.Add("prop_name");
                return info;
            }
            if (isFaceSlot || hasGlassesName)
            {
                info.SemanticType = "glasses_face";
                info.Confidence = isFaceSlot ? 0.92f : 0.82f;
                if (isFaceSlot) info.Reasons.Add("face_slot");
                if (hasGlassesName) info.Reasons.Add("face_acc_name");
                return info;
            }
            if (isBackWaistSlot || hasTailWingName)
            {
                info.SemanticType = "tail_wing_back";
                info.Confidence = isBackWaistSlot ? 0.85f : 0.78f;
                if (isBackWaistSlot) info.Reasons.Add("back_waist_slot");
                if (hasTailWingName) info.Reasons.Add("tail_wing_name");
                return info;
            }
            if (isOrnamentMatch && !info.HasHairShader)
            {
                info.SemanticType = "hair_ornament";
                info.Confidence = isHeadSlot ? 0.92f : 0.82f;
                info.Reasons.Add("ornament_name");
                if (isHeadSlot) info.Reasons.Add("head_slot");
                info.Reasons.Add("non_hair_shader");
                return info;
            }
            if (info.HasHairShader)
            {
                info.SemanticType = "hair_in_acc";
                info.IsHairLike = true;
                info.Confidence = 0.95f;
                info.Reasons.Add("hair_shader");
                if (hasHairName) info.Reasons.Add("hair_name");
                if (isHeadSlot) info.Reasons.Add("head_slot");
                if (info.HasOverlayPair) info.Reasons.Add("overlay_pair");
                return info;
            }
            if (isHeadSlot && hasHairName && !isOrnamentMatch && (maxBones >= 10 || totalVerts >= 2000))
            {
                info.SemanticType = "hair_in_acc";
                info.IsHairLike = true;
                info.Confidence = 0.78f;
                info.Reasons.Add("head_slot");
                info.Reasons.Add("hair_name");
                info.Reasons.Add("dense_hair_mesh");
                return info;
            }
            if (isEarSlot || hasEarHornName)
            {
                info.SemanticType = "ear_horn_head";
                info.Confidence = isEarSlot ? 0.88f : 0.78f;
                if (isEarSlot) info.Reasons.Add("ear_slot");
                if (hasEarHornName) info.Reasons.Add("ear_horn_name");
                return info;
            }
            if (isHeadSlot)
            {
                info.SemanticType = "hair_ornament";
                info.Confidence = 0.65f;
                info.Reasons.Add("head_slot_fallback");
                return info;
            }
            info.Reasons.Add("default_accessory");
            return info;
        }

        private static bool IsMmdDummyTipBone(string name)
        {
            if (string.IsNullOrEmpty(name)) return false;
            return name.Contains("錘") || name.EndsWith("_end", StringComparison.OrdinalIgnoreCase)
                || name.EndsWith("_tip", StringComparison.OrdinalIgnoreCase)
                || name.EndsWith("_nub", StringComparison.OrdinalIgnoreCase)
                || name.EndsWith("先端", StringComparison.Ordinal);
        }

        private static List<List<int>> ExtractBoneChains(Transform root, List<Transform> exclusions, BoneCollector boneCol, out int prunedTips)
        {
            List<List<int>> result = new List<List<int>>();
            List<int> current = new List<int>();
            prunedTips = 0;
            WalkChain(root, exclusions, boneCol, current, result, ref prunedTips);
            return result;
        }

        private static void WalkChain(
            Transform node, List<Transform> exclusions, BoneCollector boneCol,
            List<int> current, List<List<int>> result, ref int prunedTips)
        {
            if (node == null) return;
            if (exclusions != null && exclusions.Contains(node)) return;

            boneCol.AddBoneWithAncestors(node);
            List<int> nextPath = new List<int>(current);
            nextPath.Add(node.GetInstanceID());

            // Collect non-excluded children first so we can safely prune MMD counterweight stub branches
            // ONLY when the parent also has at least 1 real (non-dummy) continuing child.
            List<Transform> rawKids = new List<Transform>();
            int realKidCount = 0;
            for (int i = 0; i < node.childCount; i++)
            {
                Transform c = node.GetChild(i);
                if (c == null || (exclusions != null && exclusions.Contains(c))) continue;
                rawKids.Add(c);
                bool isDummyLeaf = (c.childCount == 0 && IsMmdDummyTipBone(c.name));
                if (!isDummyLeaf) realKidCount++;
            }

            int validChildren = 0;
            for (int i = 0; i < rawKids.Count; i++)
            {
                Transform c = rawKids[i];
                bool isDummyLeaf = (c.childCount == 0 && IsMmdDummyTipBone(c.name));
                if (isDummyLeaf && realKidCount > 0)
                {
                    boneCol.AddBoneWithAncestors(c);
                    prunedTips++;
                    continue;
                }
                validChildren++;
                WalkChain(c, exclusions, boneCol, nextPath, result, ref prunedTips);
            }
            if (validChildren == 0 && nextPath.Count >= 2)
            {
                result.Add(nextPath);
            }
        }

        private static PhysicsMeta ClassifyPhysicsMeta(Transform root, Dictionary<GameObject, string> accNameByGo = null)
        {
            PhysicsMeta meta = new PhysicsMeta();
            StringBuilder sb = new StringBuilder();
            List<string> pathSegs = new List<string>();
            Transform cur = root;
            Transform accRootTr = null;
            Transform topCaSlotTr = null;
            int depth = 0;
            bool inHairRoot = false;
            bool inAccRoot = false;
            bool inClothesRoot = false;
            // Scan up to 40 levels so deeply nested MMD accessory rigs (e.g. 15 levels under ca_slot01) are NEVER truncated!
            while (cur != null && depth < 40)
            {
                string nm = cur.name;
                string low = nm.ToLowerInvariant();
                if (pathSegs.Count < 20) pathSegs.Add(nm);
                if (low.StartsWith("ct_hair") || low.Contains("p_cf_hair") || low.Contains("p_cm_hair"))
                {
                    inHairRoot = true;
                    if (string.IsNullOrEmpty(meta.SlotTag)) meta.SlotTag = nm;
                }
                if (low.StartsWith("ca_slot"))
                {
                    inAccRoot = true;
                    topCaSlotTr = cur;
                    meta.SlotTag = nm;
                }
                else if (low.StartsWith("p_acs_") || low.Contains("_acs_"))
                {
                    inAccRoot = true;
                    if (accRootTr == null) accRootTr = cur;
                    if (string.IsNullOrEmpty(meta.SlotTag)) meta.SlotTag = nm;
                }
                if (low.StartsWith("ct_clothes") || low.StartsWith("ct_top") || low.StartsWith("ct_bot") || low.StartsWith("ct_bra") || low.StartsWith("ct_shorts"))
                {
                    inClothesRoot = true;
                    if (string.IsNullOrEmpty(meta.SlotTag)) meta.SlotTag = nm;
                }
                if (depth < 5) sb.Append(' ').Append(low);
                if (low == "p_cf_body_00" || low == "p_cm_body_00" || low.StartsWith("chatop")) break;
                cur = cur.parent;
                depth++;
            }
            pathSegs.Reverse();
            meta.FullPath = string.Join("/", pathSegs.ToArray());

            Transform effAccRoot = topCaSlotTr != null ? topCaSlotTr : accRootTr;
            if (inAccRoot && effAccRoot != null)
            {
                meta.FromAccessorySlot = true;
                string attachSlot = FindNearestAttachSlotName(effAccRoot);
                string realName = effAccRoot.name;
                if (accNameByGo != null && accNameByGo.ContainsKey(effAccRoot.gameObject))
                    realName = accNameByGo[effAccRoot.gameObject];
                AccessorySemanticInfo sem = ClassifyAccessorySemantics(effAccRoot.gameObject, -1, realName, attachSlot);
                meta.SemanticType = sem.SemanticType;
                if (sem.IsHairLike)
                {
                    meta.Category = "hair";
                    meta.OwnerScope = "acc_hair";
                }
                else
                {
                    meta.Category = "accessory";
                    meta.OwnerScope = "accessory";
                }
                return meta;
            }
            string s = sb.ToString();
            if (s.Contains("bust") || s.Contains("mune") || s.Contains("胸"))
            {
                meta.Category = "bust"; meta.OwnerScope = "bust"; meta.SemanticType = "bust";
                return meta;
            }
            if (s.Contains("siri") || s.Contains("尻") || s.Contains("butt"))
            {
                meta.Category = "butt"; meta.OwnerScope = "butt"; meta.SemanticType = "butt";
                return meta;
            }
            if (inHairRoot)
            {
                meta.Category = "hair"; meta.OwnerScope = "base_hair"; meta.SemanticType = "base_hair";
                return meta;
            }
            if (inClothesRoot)
            {
                meta.Category = "clothes"; meta.OwnerScope = "clothes"; meta.SemanticType = "clothes";
                return meta;
            }
            if (s.Contains("hair") || s.Contains("toufa") || s.Contains("kami") || s.Contains("ahoge") || s.Contains("twin") || s.Contains("pony"))
            {
                meta.Category = "hair"; meta.OwnerScope = "base_hair"; meta.SemanticType = "hair_heuristic";
                return meta;
            }
            if (s.Contains("ca_slot") || s.Contains("acs") || s.Contains("acc") || s.Contains("tail") || s.Contains("wing") || s.Contains("ear"))
            {
                meta.Category = "accessory"; meta.OwnerScope = "accessory"; meta.SemanticType = "accessory";
                return meta;
            }
            meta.Category = "clothes"; meta.OwnerScope = "clothes"; meta.SemanticType = "clothes";
            return meta;
        }

        private static string FormatPhysicsJson(
            string name, string type, PhysicsMeta meta, int slotIndex, int prunedDummyTips, int rootId, string rootName,
            float damping, float elasticity, float stiffness, float inert, float radius,
            Vector3 gravity, Vector3 force, List<List<int>> chains,
            List<DynamicBoneCollider> colliders, BoneCollector boneCol,
            bool enabled = true, List<Transform> exclusions = null,
            float endLength = 0f, Vector3 endOffset = default(Vector3),
            string freezeAxis = "None", float updateRate = 60f,
            FallbackLedger ledger = null, List<PhysicsChainSummaryRecord> summaryOut = null)
        {
            List<string> chainStrs = new List<string>();
            int maxChainLen = 0;
            for (int i = 0; i < chains.Count; i++)
            {
                if (chains[i].Count > maxChainLen) maxChainLen = chains[i].Count;
                chainStrs.Add("[" + string.Join(", ", chains[i].Select(x => x.ToString(CultureInfo.InvariantCulture)).ToArray()) + "]");
            }

            List<string> exJsonStrs = new List<string>();
            List<int> exIds = new List<int>();
            List<string> exNames = new List<string>();
            if (exclusions != null)
            {
                for (int i = 0; i < exclusions.Count; i++)
                {
                    Transform exTr = exclusions[i];
                    if (exTr == null)
                    {
                        if (ledger != null)
                            ledger.Add("EXP_PHYS_EXCLUSION_UNRESOLVED", "info", name, "DynamicBone m_Exclusions 存在空引用，已过滤", "filter_null_exclusion", true, "{}");
                        continue;
                    }
                    int eid = exTr.GetInstanceID();
                    exIds.Add(eid);
                    exNames.Add(exTr.name);
                    exJsonStrs.Add(string.Format(CultureInfo.InvariantCulture, "{{ \"boneId\": {0}, \"boneName\": \"{1}\" }}", eid, EscapeJson(exTr.name)));
                }
            }

            List<string> colStrs = new List<string>();
            List<PhysicsColliderSummaryRecord> colSumms = new List<PhysicsColliderSummaryRecord>();
            if (colliders != null)
            {
                for (int i = 0; i < colliders.Count; i++)
                {
                    DynamicBoneCollider c = colliders[i];
                    if (c == null || c.transform == null)
                    {
                        if (ledger != null)
                            ledger.Add("EXP_PHYS_COLLIDER_MISSING_BONE", "warn", name, "DynamicBoneCollider 宿主 Transform 为空，已忽略", "skip_collider", true, "{}");
                        continue;
                    }
                    boneCol.AddBoneWithAncestors(c.transform);
                    int dirInt = (int)c.m_Direction;
                    string dirName = dirInt == 1 ? "Y" : (dirInt == 2 ? "Z" : "X");
                    int bndInt = (int)c.m_Bound;
                    string bndName = bndInt == 1 ? "Inside" : "Outside";
                    int cid = c.transform.GetInstanceID();
                    string cname = c.transform.name;
                    colStrs.Add(string.Format(
                        CultureInfo.InvariantCulture,
                        "{{ \"boneId\": {0}, \"boneName\": \"{7}\", \"center\": [{1:F5},{2:F5},{3:F5}], \"radius\": {4:F5}, \"height\": {5:F5}, \"direction\": {6}, \"directionName\": \"{8}\", \"bound\": {9}, \"boundName\": \"{10}\", \"enabled\": {11} }}",
                        cid, SafeFloat(c.m_Center.x), SafeFloat(c.m_Center.y), SafeFloat(c.m_Center.z),
                        SafeFloat(c.m_Radius), SafeFloat(c.m_Height), dirInt,
                        EscapeJson(cname), EscapeJson(dirName), bndInt, EscapeJson(bndName),
                        c.enabled ? "true" : "false"
                    ));
                    colSumms.Add(new PhysicsColliderSummaryRecord
                    {
                        BoneId = cid,
                        BoneName = cname,
                        Center = c.m_Center,
                        Radius = c.m_Radius,
                        Height = c.m_Height,
                        Direction = dirInt,
                        DirectionName = dirName,
                        Bound = bndInt,
                        BoundName = bndName,
                        Enabled = c.enabled
                    });
                }
            }

            string nameLow = (name ?? "").ToLowerInvariant();
            string importance = "secondary";
            bool isFine = false;
            if (meta.Category == "bust" || meta.Category == "butt")
            {
                importance = "primary";
            }
            else if (ContainsAny(nameLow, "ahoge", "呆毛", "wisp", "stray", "fine") || (maxChainLen <= 3 && radius < 0.025f && chains.Count == 1))
            {
                importance = "fine";
                isFine = true;
            }
            else if (chains.Count >= 3 || maxChainLen >= 5 || radius >= 0.04f)
            {
                importance = "primary";
            }

            SourceSlotMeta pSlot = new SourceSlotMeta
            {
                Domain = meta.FromAccessorySlot ? "accessory" : (meta.OwnerScope == "base_hair" ? "base_hair" : (meta.Category == "bust" || meta.Category == "butt" ? "base_body" : "clothes")),
                SlotIndex = slotIndex,
                SubSlot = meta.SlotTag ?? "",
                HairSlotIndex = -1,
                IsMainHairSlot = (meta.OwnerScope == "base_hair"),
                IsAccessorySlot = meta.FromAccessorySlot,
                AttachSlotName = "",
                AccIndex = -1,
                IsHairLike = (meta.Category == "hair"),
                SemanticType = meta.SemanticType ?? ""
            };

            if (summaryOut != null)
            {
                summaryOut.Add(new PhysicsChainSummaryRecord
                {
                    Name = name,
                    Type = type,
                    Enabled = enabled,
                    Category = meta.Category,
                    OwnerScope = meta.OwnerScope,
                    Importance = importance,
                    IsFineStrand = isFine,
                    SourceSlot = pSlot,
                    RootBoneId = rootId,
                    RootBoneName = rootName,
                    ExclusionBoneIds = exIds,
                    ExclusionBoneNames = exNames,
                    Damping = damping,
                    Elasticity = elasticity,
                    Stiffness = stiffness,
                    Inert = inert,
                    Radius = radius,
                    EndLength = endLength,
                    EndOffset = endOffset,
                    FreezeAxis = freezeAxis ?? "None",
                    UpdateRate = updateRate,
                    Gravity = gravity,
                    Force = force,
                    Colliders = colSumms
                });
            }

            StringBuilder sb = new StringBuilder();
            sb.Append("    {\n");
            sb.Append("      \"name\": \"").Append(EscapeJson(name)).Append("\",\n");
            sb.Append("      \"type\": \"").Append(EscapeJson(type)).Append("\",\n");
            sb.Append("      \"enabled\": ").Append(enabled ? "true" : "false").Append(",\n");
            sb.Append("      \"category\": \"").Append(EscapeJson(meta.Category)).Append("\",\n");
            sb.Append("      \"ownerScope\": \"").Append(EscapeJson(meta.OwnerScope)).Append("\",\n");
            sb.Append("      \"semanticType\": \"").Append(EscapeJson(meta.SemanticType)).Append("\",\n");
            sb.Append("      \"importance\": \"").Append(importance).Append("\",\n");
            sb.Append("      \"isFineStrand\": ").Append(isFine ? "true" : "false").Append(",\n");
            sb.Append("      \"sourceSlot\": ").Append(FormatSourceSlotJson(pSlot)).Append(",\n");
            sb.Append("      \"slotTag\": \"").Append(EscapeJson(meta.SlotTag)).Append("\",\n");
            sb.Append("      \"fromAccessorySlot\": ").Append(meta.FromAccessorySlot ? "true" : "false").Append(",\n");
            sb.Append("      \"fullPath\": \"").Append(EscapeJson(meta.FullPath)).Append("\",\n");
            sb.AppendFormat(CultureInfo.InvariantCulture, "      \"prunedDummyTips\": {0},\n", prunedDummyTips);
            sb.AppendFormat(CultureInfo.InvariantCulture, "      \"slotIndex\": {0},\n", slotIndex);
            sb.AppendFormat(CultureInfo.InvariantCulture, "      \"rootBoneId\": {0},\n", rootId);
            sb.Append("      \"rootBoneName\": \"").Append(EscapeJson(rootName)).Append("\",\n");
            sb.Append("      \"exclusions\": [").Append(string.Join(", ", exJsonStrs.ToArray())).Append("],\n");
            sb.AppendFormat(CultureInfo.InvariantCulture, "      \"damping\": {0:F4},\n", SafeFloat(damping));
            sb.AppendFormat(CultureInfo.InvariantCulture, "      \"elasticity\": {0:F4},\n", SafeFloat(elasticity));
            sb.AppendFormat(CultureInfo.InvariantCulture, "      \"stiffness\": {0:F4},\n", SafeFloat(stiffness));
            sb.AppendFormat(CultureInfo.InvariantCulture, "      \"inert\": {0:F4},\n", SafeFloat(inert));
            sb.AppendFormat(CultureInfo.InvariantCulture, "      \"radius\": {0:F4},\n", SafeFloat(radius));
            sb.AppendFormat(CultureInfo.InvariantCulture, "      \"endLength\": {0:F4},\n", SafeFloat(endLength));
            sb.AppendFormat(CultureInfo.InvariantCulture, "      \"endOffset\": [{0:F4},{1:F4},{2:F4}],\n", SafeFloat(endOffset.x), SafeFloat(endOffset.y), SafeFloat(endOffset.z));
            sb.Append("      \"freezeAxis\": \"").Append(EscapeJson(freezeAxis ?? "None")).Append("\",\n");
            sb.AppendFormat(CultureInfo.InvariantCulture, "      \"updateRate\": {0:F2},\n", SafeFloat(updateRate, 60.0f));
            sb.AppendFormat(CultureInfo.InvariantCulture, "      \"gravity\": [{0:F4},{1:F4},{2:F4}],\n", SafeFloat(gravity.x), SafeFloat(gravity.y), SafeFloat(gravity.z));
            sb.AppendFormat(CultureInfo.InvariantCulture, "      \"force\": [{0:F4},{1:F4},{2:F4}],\n", SafeFloat(force.x), SafeFloat(force.y), SafeFloat(force.z));
            sb.Append("      \"chains\": [").Append(string.Join(", ", chainStrs.ToArray())).Append("],\n");
            sb.Append("      \"colliders\": [").Append(string.Join(", ", colStrs.ToArray())).Append("]\n");
            sb.Append("    }");
            return sb.ToString();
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

            Color col1 = mat.HasProperty("_Color") ? mat.GetColor("_Color")
                       : (mat.HasProperty("_BaseColor") ? mat.GetColor("_BaseColor") : Color.white);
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
            Color specCol = mat.HasProperty("_SpecColor") ? mat.GetColor("_SpecColor") : Color.white;
            float rimPower = mat.HasProperty("_RimPower") ? mat.GetFloat("_RimPower") : 0f;
            float gloss = mat.HasProperty("_Gloss") ? mat.GetFloat("_Gloss") : 0.5f;
            bool hasMetallic = mat.HasProperty("_Metallic");
            string metallicJson = hasMetallic
                ? Mathf.Clamp01(mat.GetFloat("_Metallic")).ToString("F4", CultureInfo.InvariantCulture)
                : "null";
            bool hasSmoothness = mat.HasProperty("_Glossiness") || mat.HasProperty("_Smoothness");
            float rawSmooth = mat.HasProperty("_Glossiness")
                ? mat.GetFloat("_Glossiness")
                : (mat.HasProperty("_Smoothness") ? mat.GetFloat("_Smoothness") : 0f);
            string smoothnessJson = hasSmoothness
                ? Mathf.Clamp01(rawSmooth).ToString("F4", CultureInfo.InvariantCulture)
                : "null";
            float bumpScale = mat.HasProperty("_BumpScale") ? mat.GetFloat("_BumpScale") : 1.0f;
            float occlusionStrength = mat.HasProperty("_OcclusionStrength") ? mat.GetFloat("_OcclusionStrength") : 1.0f;
            Color emissionCol = mat.HasProperty("_EmissionColor") ? mat.GetColor("_EmissionColor")
                              : (mat.HasProperty("_Emissive_Color") ? mat.GetColor("_Emissive_Color") : Color.black);
            float emissionPower = mat.HasProperty("_EmissionPower") ? mat.GetFloat("_EmissionPower") : 0f;
            int blendMode = mat.HasProperty("_Mode") ? (int)Mathf.Round(mat.GetFloat("_Mode")) : -1;
            int srcBlend = mat.HasProperty("_SrcBlend") ? (int)Mathf.Round(mat.GetFloat("_SrcBlend")) : -1;
            int dstBlend = mat.HasProperty("_DstBlend") ? (int)Mathf.Round(mat.GetFloat("_DstBlend")) : -1;
            int zWrite = mat.HasProperty("_ZWrite") ? (int)Mathf.Round(mat.GetFloat("_ZWrite")) : -1;
            int cullMode = mat.HasProperty("_Cull") ? (int)Mathf.Round(mat.GetFloat("_Cull"))
                         : (mat.HasProperty("_CullMode") ? (int)Mathf.Round(mat.GetFloat("_CullMode")) : -1);
            bool doubleSided = (cullMode == 0)
                || (mat.HasProperty("_DoubleSide") && mat.GetFloat("_DoubleSide") > 0.5f)
                || (mat.HasProperty("_DoubleSided") && mat.GetFloat("_DoubleSided") > 0.5f)
                || snLow.Contains("doubleside");
            float shadowExtend = mat.HasProperty("_ShadowExtend") ? mat.GetFloat("_ShadowExtend") : -1f;
            float lineWidth = mat.HasProperty("_LineWidth") ? mat.GetFloat("_LineWidth")
                            : (mat.HasProperty("_OutlineWidth") ? mat.GetFloat("_OutlineWidth") : -1f);
            float alphaTestRef = mat.HasProperty("_AlphaTestRef") ? mat.GetFloat("_AlphaTestRef")
                               : (mat.HasProperty("_Cutoff") ? mat.GetFloat("_Cutoff") : -1f);
            string overlayRole = ClassifyMaterialOverlayRole(mat);
            string[] kwArr = mat.shaderKeywords != null ? mat.shaderKeywords : new string[0];
            List<string> kwJson = new List<string>();
            for (int ki = 0; ki < kwArr.Length; ki++)
            {
                if (!string.IsNullOrEmpty(kwArr[ki]))
                    kwJson.Add("\"" + EscapeJson(kwArr[ki]) + "\"");
            }

            // Only mark genuinely transparent shaders (never main_opaque / main_skin / main_hair / toon_eyew)
            bool isOpaqueShader = snLow.Contains("opaque") || snLow.Contains("main_skin") || snLow.Contains("main_hair") || snLow.Contains("toon_eyew");
            bool isTransparent = !isOpaqueShader && (
                snLow.Contains("alpha") || snLow.Contains("glasses") || snLow.Contains("eyeline") ||
                snLow.Contains("eyelash") || snLow.Contains("toon_eye_") || snLow.EndsWith("toon_eye") || snLow.Contains("toon_nose") ||
                snLow.Contains("namida") || snLow.Contains("gageye") || snLow.Contains("transparent") ||
                snLow.Contains("cutout") || snLow.Contains("fade") || blendMode >= 2 || mat.renderQueue >= 3000
            );

            bool isBodySkinMat = (snLow.Contains("main_skin") || snLow.Contains("skin") || mnLow.Contains("cf_m_body") || mnLow.Contains("cm_m_body")) && mnLow.Contains("body");

            List<string> texPairs = new List<string>();
            List<string> stPairs = new List<string>();
            List<string> texMetaPairs = new List<string>();
            List<string> texSlotList = new List<string>();
            List<string> alphaTexSlotList = new List<string>();
            bool hasAlphaMaskSlot = false;
            if (reg.ExportTextures)
            {
                for (int i = 0; i < CommonTextureProps.Length; i++)
                {
                    string prop = CommonTextureProps[i];
                    // Body _AlphaMask is exported per-outfit in outfits[].bodyAlphaMask (not baked onto bare body)
                    if (isBodySkinMat && prop == "_AlphaMask") continue;
                    // In KKUTS/UTS2 shaders _MatCap is a float toggle (0/1), not a Texture2D (_MatCap_Sampler is the texture)
                    if (prop == "_MatCap" && (snLow.Contains("kkuts") || snLow.Contains("uts"))) continue;
                    if (!mat.HasProperty(prop)) continue;
                    Texture tex = null;
                    try { tex = mat.GetTexture(prop); } catch { tex = null; }
                    if (tex == null) continue;
                    string baseName = SanitizeFileName(string.IsNullOrEmpty(tex.name) ? (mat.name + "_" + idx + "_" + prop) : (tex.name + "_" + prop));
                    TextureAlphaStats alphaStats;
                    string rel = ExportTextureGeneric(tex, prop, baseName, reg.OutDir, reg, false, out alphaStats);
                    if (!string.IsNullOrEmpty(rel))
                    {
                        texSlotList.Add(prop);
                        if (prop == "_AlphaMask" || prop == "_AlphaTex") hasAlphaMaskSlot = true;
                        if (alphaStats.HasNonOpaqueAlpha) alphaTexSlotList.Add(prop);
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
                        texMetaPairs.Add(string.Format(
                            CultureInfo.InvariantCulture,
                            "\"{0}\": {{ \"linear\": {1}, \"wrap\": \"{2}\", \"filter\": \"{3}\", \"uvHint\": \"{4}\", \"width\": {5}, \"height\": {6}, \"channelPacking\": \"{7}\", \"alphaChannel\": \"{8}\", \"hasAlphaChannel\": {9}, \"hasNonOpaqueAlpha\": {10}, \"minAlpha\": {11}, \"minMaskR\": {12} }}",
                            EscapeJson(prop),
                            IsLinearDataTextureProp(prop) ? "true" : "false",
                            EscapeJson(tex.wrapMode.ToString()),
                            EscapeJson(tex.filterMode.ToString()),
                            EscapeJson(GetUvHintForTextureProp(prop)),
                            tex.width,
                            tex.height,
                            EscapeJson(GetChannelPackingHint(prop)),
                            EscapeJson(alphaStats.AlphaChannel),
                            alphaStats.HasAlphaChannel ? "true" : "false",
                            alphaStats.HasNonOpaqueAlpha ? "true" : "false",
                            alphaStats.MinAlpha >= 0 ? alphaStats.MinAlpha.ToString(CultureInfo.InvariantCulture) : "null",
                            alphaStats.MinMaskR >= 0 ? alphaStats.MinMaskR.ToString(CultureInfo.InvariantCulture) : "null"
                        ));
                    }
                }
            }
            string alphaMode = ResolveMaterialAlphaMode(isTransparent, snLow, blendMode, hasAlphaMaskSlot, alphaTestRef);
            if (reg.Summaries != null)
            {
                reg.Summaries.Add(new MaterialSummaryRecord
                {
                    Index = idx,
                    Name = mat.name ?? "",
                    Shader = shaderName,
                    Transparent = isTransparent,
                    AlphaMode = alphaMode,
                    OverlayRole = overlayRole,
                    TextureSlots = texSlotList,
                    AlphaTextureSlots = alphaTexSlotList
                });
            }

            string json = string.Format(
                CultureInfo.InvariantCulture,
                "    {{\n      \"index\": {0},\n      \"name\": \"{1}\",\n      \"shader\": \"{2}\",\n      \"transparent\": {3},\n      \"alphaMode\": \"{75}\",\n      \"overlayRole\": \"{76}\",\n      \"doubleSided\": {53},\n      \"renderQueue\": {54},\n      \"blendMode\": {55},\n      \"srcBlend\": {56},\n      \"dstBlend\": {57},\n      \"zWrite\": {58},\n      \"cull\": {59},\n      \"cutoff\": {4:F3},\n      \"alphaTestRef\": {60:F4},\n      \"color\": [{5:F4},{6:F4},{7:F4},{8:F4}],\n      \"color2\": [{9:F4},{10:F4},{11:F4},{12:F4}],\n      \"color3\": [{13:F4},{14:F4},{15:F4},{16:F4}],\n      \"color4\": [{17:F4},{18:F4},{19:F4},{20:F4}],\n      \"overcolor1\": [{21:F4},{22:F4},{23:F4},{24:F4}],\n      \"overcolor2\": [{25:F4},{26:F4},{27:F4},{28:F4}],\n      \"overcolor3\": [{29:F4},{30:F4},{31:F4},{32:F4}],\n      \"lineColor\": [{33:F4},{34:F4},{35:F4},{36:F4}],\n      \"shadowColor\": [{37:F4},{38:F4},{39:F4},{40:F4}],\n      \"specColor\": [{47:F4},{48:F4},{49:F4},{50:F4}],\n      \"emissionColor\": [{61:F4},{62:F4},{63:F4},{64:F4}],\n      \"emissionPower\": {65:F4},\n      \"metallic\": {66},\n      \"smoothness\": {67},\n      \"bumpScale\": {68:F4},\n      \"occlusionStrength\": {69:F4},\n      \"shadowExtend\": {70:F4},\n      \"lineWidth\": {71:F4},\n      \"nipsize\": {41:F4},\n      \"nipSpecular\": {42:F4},\n      \"specularPower\": {43:F4},\n      \"detailNormalScale\": {44:F4},\n      \"rimPower\": {51:F4},\n      \"gloss\": {52:F4},\n      \"shaderKeywords\": [{72}],\n      \"textureSlots\": [{77}],\n      \"alphaTextureSlots\": [{78}],\n      \"textures\": {{ {45} }},\n      \"texScaleOffset\": {{ {46} }},\n      \"texMeta\": {{ {73} }},\n      \"kkShaderProps\": {74}\n    }}",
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
                string.Join(", ", stPairs.ToArray()),
                specCol.r, specCol.g, specCol.b, specCol.a,
                rimPower, gloss,
                doubleSided ? "true" : "false",
                mat.renderQueue,
                blendMode, srcBlend, dstBlend, zWrite, cullMode, alphaTestRef,
                emissionCol.r, emissionCol.g, emissionCol.b, emissionCol.a,
                emissionPower, metallicJson, smoothnessJson, bumpScale, occlusionStrength, shadowExtend, lineWidth,
                string.Join(", ", kwJson.ToArray()),
                string.Join(", ", texMetaPairs.ToArray()),
                BuildKkShaderPropsJson(mat),
                EscapeJson(alphaMode),
                EscapeJson(overlayRole),
                JoinQuotedStrings(texSlotList),
                JoinQuotedStrings(alphaTexSlotList)
            );
            reg.MaterialJsonList.Add(json);
            return idx;
        }

        private static readonly string[] KkFloatProps = new string[]
        {
            "_alpha_a", "_alpha_b", "_Alpha", "_alpha", "_RimPower", "_RimWidth", "_rimV", "_rimpower",
            "_SpecularPower", "_SpecularHeight", "_Shininess", "_Gloss", "_DetailBLineG",
            "_NotLine", "_DrawSimple", "_DoubleSide", "_DoubleSided", "_CullMode", "_EmissiveIntensity",
            "_OutlineWidth", "_ShadowExtend", "_LineWidth", "_Cutoff", "_DetailNormalMapScale",
            "_MatCap", "_Is_BlendAddToMatCap", "_Is_LightColor_MatCap", "_Is_NormalMapForMatCap",
            "_Tweak_MatcapMaskLevel", "_Inverse_MatcapMask", "_HighColor_Power", "_Is_SpecularToHighColor",
            "_Is_BlendAddToHiColor", "_RimLight", "_RimLight_Power", "_RimLight_InsideMask",
            "_Add_Antipodean_RimLight", "_Ap_RimLight_Power", "_EMISSIVE",
            "_1st_ShadeColor_Step", "_2nd_ShadeColor_Step", "_Use_BaseAs1st", "_Use_1stAs2nd",
            "_Unlit_Intensity", "_GI_Intensity"
        };

        private static readonly string[] KkColorProps = new string[]
        {
            "_Color", "_Color2", "_Color3", "_Color4", "_ShadowColor", "_LineColor", "_LineColorG",
            "_RimColor", "_OutlineColor", "_EmissiveColor", "_SpecColor",
            "_BaseColor", "_1st_ShadeColor", "_2nd_ShadeColor", "_Addcolor",
            "_MatCapColor", "_HighColor", "_RimLightColor", "_Ap_RimLightColor",
            "_Emissive_Color", "_SpecularColor"
        };

        private static string BuildKkShaderPropsJson(Material mat)
        {
            if (mat == null) return "{}";
            List<string> pairs = new List<string>();
            for (int i = 0; i < KkFloatProps.Length; i++)
            {
                string prop = KkFloatProps[i];
                if (!mat.HasProperty(prop)) continue;
                try
                {
                    float fv = mat.GetFloat(prop);
                    if (!float.IsNaN(fv) && !float.IsInfinity(fv))
                        pairs.Add(string.Format(CultureInfo.InvariantCulture, "\"{0}\": {1:F4}", EscapeJson(prop), fv));
                }
                catch { }
            }
            for (int i = 0; i < KkColorProps.Length; i++)
            {
                string prop = KkColorProps[i];
                if (!mat.HasProperty(prop)) continue;
                try
                {
                    Color cv = mat.GetColor(prop);
                    pairs.Add(string.Format(CultureInfo.InvariantCulture, "\"{0}\": {1}", EscapeJson(prop), FormatColorArrayJson(cv)));
                }
                catch { }
            }
            return "{ " + string.Join(", ", pairs.ToArray()) + " }";
        }

        private static string GetChannelPackingHint(string propName)
        {
            if (propName == "_AlphaMask" || propName == "_AlphaTex") return "R_mask";
            if (propName == "_MetallicGlossMap") return "R=metallic,A=smoothness";
            if (propName == "_SpecGlossMap") return "RGB=specular,A=smoothness";
            return "";
        }

        private static string GetUvHintForTextureProp(string propName)
        {
            if (propName == "_overtex1" || propName == "_OverTex1") return "uv2";
            if (propName == "_overtex2" || propName == "_OverTex2") return "uv3";
            if (propName == "_overtex3" || propName == "_OverTex3") return "uv1";
            return "uv1";
        }

        private static bool IsLinearDataTextureProp(string propName)
        {
            if (string.IsNullOrEmpty(propName)) return false;
            return propName == "_NormalMap" || propName == "_NormalMapDetail" || propName == "_DetailNormalMap"
                || propName == "_BumpMap" || propName == "_AlphaMask" || propName == "_ColorMask"
                || propName == "_DetailMask" || propName == "_LineMask" || propName == "_OcclusionMap"
                || propName == "_HairGloss" || propName == "_MetallicGlossMap" || propName == "_SpecGlossMap"
                || propName == "_MaskMap" || propName == "_MaskTex" || propName == "_Mask"
                || propName == "_Mask1" || propName == "_Mask2" || propName == "_PatternMask1"
                || propName == "_PatternMask2" || propName == "_PatternMask3" || propName == "_LiquidMask"
                || propName == "_HeightMap" || propName == "_ParallaxMap" || propName == "_SubsurfaceMask"
                || propName == "_GlossMap" || propName == "_NoiseTex" || propName == "_DissolveTex";
        }

        private static string ExportTextureGeneric(Texture tex, string propName, string safeBaseName, string outDir, MaterialRegistry reg, bool forceUniqueName)
        {
            TextureAlphaStats unusedStats;
            return ExportTextureGeneric(tex, propName, safeBaseName, outDir, reg, forceUniqueName, out unusedStats);
        }

        private static string ExportTextureGeneric(Texture tex, string propName, string safeBaseName, string outDir, MaterialRegistry reg, bool forceUniqueName, out TextureAlphaStats alphaStats)
        {
            alphaStats = new TextureAlphaStats();
            alphaStats.AlphaChannel = "none";
            alphaStats.MinAlpha = -1;
            alphaStats.MinMaskR = -1;
            if (tex == null || tex.width <= 0 || tex.height <= 0) return "";
            int texId = tex.GetInstanceID();
            bool isRt = (tex is RenderTexture);
            bool isMaskProp = (propName == "_AlphaMask" || propName == "_AlphaTex");
            string alphaCacheKey = texId.ToString(CultureInfo.InvariantCulture) + (isMaskProp ? "|R" : "|A");
            string cachedRel;
            TextureAlphaStats cachedAlpha;
            if (!forceUniqueName && !isRt && reg.ExportedTexById.TryGetValue(texId, out cachedRel)
                && reg.ExportedAlphaByKey.TryGetValue(alphaCacheKey, out cachedAlpha))
            {
                alphaStats = cachedAlpha;
                return cachedRel;
            }

            string cleanBase = SanitizeFileName(safeBaseName);
            string rel = "textures/" + cleanBase + ".png";
            if ((forceUniqueName || isRt || reg.ExportedTexPaths.Contains(rel)) && reg.ExportedTexPaths.Contains(rel))
            {
                int seq = 1;
                string cand = "textures/" + cleanBase + "_" + Math.Abs(texId).ToString(CultureInfo.InvariantCulture) + ".png";
                while (reg.ExportedTexPaths.Contains(cand))
                {
                    seq++;
                    cand = "textures/" + cleanBase + "_" + Math.Abs(texId).ToString(CultureInfo.InvariantCulture) + "_" + seq + ".png";
                }
                rel = cand;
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

                alphaStats = ScanTextureAlphaSafe(copy, propName, reg != null ? reg.Ledger : null);
                string existingRel;
                if (!forceUniqueName && !isRt && reg.ExportedTexById.TryGetValue(texId, out existingRel))
                {
                    UnityEngine.Object.Destroy(copy);
                    reg.ExportedAlphaByKey[alphaCacheKey] = alphaStats;
                    return existingRel;
                }
                Directory.CreateDirectory(Path.GetDirectoryName(full));
                File.WriteAllBytes(full, copy.EncodeToPNG());
                UnityEngine.Object.Destroy(copy);
                reg.ExportedTexPaths.Add(rel);
                if (!forceUniqueName)
                {
                    reg.ExportedTexById[texId] = rel;
                    reg.ExportedAlphaByKey[alphaCacheKey] = alphaStats;
                }
                return rel;
            }
            catch
            {
                return "";
            }
        }

        private static string PartInfoToJson(ExportedPartInfo p, string indent)
        {
            StringBuilder sb = new StringBuilder();
            sb.Append(indent).Append("{\n");
            sb.Append(indent).Append("  \"id\": \"").Append(EscapeJson(p.Id)).Append("\",\n");
            sb.Append(indent).Append("  \"name\": \"").Append(EscapeJson(p.Name)).Append("\",\n");
            sb.Append(indent).Append("  \"category\": \"").Append(EscapeJson(p.Category)).Append("\",\n");
            sb.Append(indent).Append("  \"subCategory\": \"").Append(EscapeJson(p.SubCategory)).Append("\",\n");
            sb.Append(indent).Append("  \"assetClass\": \"").Append(EscapeJson(p.AssetClass)).Append("\",\n");
            sb.Append(indent).Append("  \"meshTopologyKind\": \"").Append(EscapeJson(p.MeshTopologyKind)).Append("\",\n");
            sb.Append(indent).Append("  \"sourceSlot\": ").Append(FormatSourceSlotJson(p.SourceSlot)).Append(",\n");
            sb.Append(indent).Append("  \"negativeScale\": ").Append(FormatNegativeScaleJson(p.NegativeScale)).Append(",\n");
            sb.Append(indent).Append("  \"meshFile\": \"").Append(EscapeJson(p.MeshFile)).Append("\",\n");
            sb.Append(indent).Append("  \"isSkinned\": ").Append(p.IsSkinned ? "true" : "false").Append(",\n");
            sb.Append(indent).AppendFormat(CultureInfo.InvariantCulture, "  \"attachBoneId\": {0},\n", p.AttachBoneId);
            sb.Append(indent).Append("  \"rootBoneId\": ").Append(p.RootBoneId != -1 ? p.RootBoneId.ToString(CultureInfo.InvariantCulture) : "null").Append(",\n");
            sb.Append(indent).Append("  \"rootBoneName\": \"").Append(EscapeJson(p.RootBoneName)).Append("\",\n");
            sb.Append(indent).Append("  \"skinInfluenceBoneIds\": [").Append(JoinIntArray(p.SkinInfluenceBoneIds)).Append("],\n");
            sb.Append(indent).Append("  \"skinInfluenceBoneNames\": [").Append(JoinQuotedStrings(p.SkinInfluenceBoneNames != null ? new List<string>(p.SkinInfluenceBoneNames) : null)).Append("],\n");
            sb.Append(indent).Append("  \"blendShapeNames\": [").Append(JoinQuotedStrings(p.BlendShapeNames)).Append("],\n");
            sb.Append(indent).Append("  \"materialIndices\": [").Append(JoinIntArray(p.MaterialIndices)).Append("],\n");
            sb.Append(indent).Append("  \"uvChannels\": [").Append(JoinIntList(p.UvChannels)).Append("],\n");
            sb.Append(indent).Append("  \"active\": ").Append(p.Active ? "true" : "false").Append(",\n");
            sb.Append(indent).AppendFormat(CultureInfo.InvariantCulture, "  \"vertexCount\": {0},\n", p.VertexCount);
            sb.Append(indent).AppendFormat(CultureInfo.InvariantCulture, "  \"blendShapeCount\": {0},\n", p.BlendShapeCount);
            sb.Append(indent).Append("  \"shadowCasting\": \"").Append(EscapeJson(string.IsNullOrEmpty(p.ShadowCasting) ? "On" : p.ShadowCasting)).Append("\",\n");
            sb.Append(indent).Append("  \"receiveShadows\": ").Append(p.ReceiveShadows ? "true" : "false").Append("\n");
            sb.Append(indent).Append("}");
            return sb.ToString();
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

        private static bool IsValidInitializedChaControl(ChaControl cha)
        {
            if (cha == null || cha.gameObject == null) return false;
            if (!cha.isActiveAndEnabled || !cha.gameObject.activeInHierarchy) return false;
            try
            {
                return cha.loadEnd
                    && cha.objBody != null
                    && cha.objBodyBone != null
                    && cha.chaFile != null
                    && cha.fileStatus != null;
            }
            catch
            {
                return false;
            }
        }

        private static string BuildHierarchyOrderKey(Transform t)
        {
            if (t == null) return "";
            List<int> indices = new List<int>();
            Transform cur = t;
            while (cur != null)
            {
                indices.Add(cur.GetSiblingIndex());
                cur = cur.parent;
            }
            StringBuilder sb = new StringBuilder();
            for (int i = indices.Count - 1; i >= 0; i--)
            {
                if (sb.Length > 0) sb.Append('.');
                sb.Append(indices[i].ToString("D5", CultureInfo.InvariantCulture));
            }
            return sb.ToString();
        }

        private static List<ChaControl> FindAllActiveChaControls()
        {
            List<ChaControl> result = new List<ChaControl>();
            HashSet<ChaControl> seen = new HashSet<ChaControl>();

            // 1. Prefer CharaStudio scene object order (dicKey ascending) when Studio is active
            try
            {
                if (Studio.Studio.IsInstance() && Studio.Studio.Instance != null && Studio.Studio.Instance.dicObjectCtrl != null)
                {
                    List<KeyValuePair<int, Studio.OCIChar>> studioList = new List<KeyValuePair<int, Studio.OCIChar>>();
                    foreach (KeyValuePair<int, Studio.ObjectCtrlInfo> kv in Studio.Studio.Instance.dicObjectCtrl)
                    {
                        Studio.OCIChar oci = kv.Value as Studio.OCIChar;
                        if (oci != null && oci.charInfo != null)
                            studioList.Add(new KeyValuePair<int, Studio.OCIChar>(kv.Key, oci));
                    }
                    studioList.Sort(delegate(KeyValuePair<int, Studio.OCIChar> a, KeyValuePair<int, Studio.OCIChar> b)
                    {
                        return a.Key.CompareTo(b.Key);
                    });
                    for (int i = 0; i < studioList.Count; i++)
                    {
                        ChaControl c = studioList[i].Value.charInfo;
                        if (IsValidInitializedChaControl(c) && seen.Add(c))
                            result.Add(c);
                    }
                }
            }
            catch { }

            // 2. Append any remaining initialized ChaControls in deterministic hierarchy order
            ChaControl[] chars = UnityEngine.Object.FindObjectsOfType<ChaControl>();
            if (chars != null && chars.Length > 0)
            {
                List<KeyValuePair<string, ChaControl>> extra = new List<KeyValuePair<string, ChaControl>>();
                for (int i = 0; i < chars.Length; i++)
                {
                    ChaControl c = chars[i];
                    if (c == null || seen.Contains(c)) continue;
                    if (IsValidInitializedChaControl(c))
                        extra.Add(new KeyValuePair<string, ChaControl>(BuildHierarchyOrderKey(c.transform), c));
                }
                extra.Sort(delegate(KeyValuePair<string, ChaControl> a, KeyValuePair<string, ChaControl> b)
                {
                    int cmp = string.CompareOrdinal(a.Key, b.Key);
                    if (cmp != 0) return cmp;
                    return a.Value.GetInstanceID().CompareTo(b.Value.GetInstanceID());
                });
                for (int i = 0; i < extra.Count; i++)
                {
                    if (seen.Add(extra[i].Value))
                        result.Add(extra[i].Value);
                }

                // 3. Conservative fallback if loadEnd is false in a custom scene (still skip uninitialized objects)
                if (result.Count == 0)
                {
                    List<KeyValuePair<string, ChaControl>> fallback = new List<KeyValuePair<string, ChaControl>>();
                    for (int i = 0; i < chars.Length; i++)
                    {
                        ChaControl c = chars[i];
                        if (c == null || !c.isActiveAndEnabled || !c.gameObject.activeInHierarchy) continue;
                        if (c.objBody != null && c.objBodyBone != null && c.chaFile != null)
                            fallback.Add(new KeyValuePair<string, ChaControl>(BuildHierarchyOrderKey(c.transform), c));
                    }
                    fallback.Sort(delegate(KeyValuePair<string, ChaControl> a, KeyValuePair<string, ChaControl> b)
                    {
                        int cmp = string.CompareOrdinal(a.Key, b.Key);
                        if (cmp != 0) return cmp;
                        return a.Value.GetInstanceID().CompareTo(b.Value.GetInstanceID());
                    });
                    for (int i = 0; i < fallback.Count; i++)
                        result.Add(fallback[i].Value);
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
                {
                    string trimmed = cha.fileParam.fullname.Trim();
                    if (trimmed.Length > 0) return trimmed;
                }
            }
            catch { }
            return cha != null ? cha.gameObject.name.Trim() : "Character";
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

        private static string FindNearestAttachSlotName(Transform tr)
        {
            Transform cur = tr != null ? tr.parent : null;
            int guard = 0;
            while (cur != null && guard < 20)
            {
                string n = cur.name;
                if (n.StartsWith("a_n_") || n.StartsWith("k_f_") || n.StartsWith("cf_j_") || n.StartsWith("cm_j_"))
                    return n;
                cur = cur.parent;
                guard++;
            }
            return "";
        }

        private static string EscapeJson(string s)
        {
            if (string.IsNullOrEmpty(s)) return "";
            StringBuilder sb = new StringBuilder(s.Length + 8);
            for (int i = 0; i < s.Length; i++)
            {
                char c = s[i];
                if (c == '\\') sb.Append("\\\\");
                else if (c == '\"') sb.Append("\\\"");
                else if (c == '\r') sb.Append("\\r");
                else if (c == '\n') sb.Append("\\n");
                else if (c == '\t') sb.Append("\\t");
                else if (c == '\b') sb.Append("\\b");
                else if (c == '\f') sb.Append("\\f");
                else if (c < 0x20) sb.AppendFormat(CultureInfo.InvariantCulture, "\\u{0:x4}", (int)c);
                else sb.Append(c);
            }
            return sb.ToString();
        }

        #region Hand Presets & Pose Sampling (v4.3.0)

        private static bool IsFingerJointName(string name)
        {
            if (string.IsNullOrEmpty(name)) return false;
            if (!(name.StartsWith("cf_j_") || name.StartsWith("cm_j_"))) return false;
            string s = name.Substring(5);
            return s.StartsWith("thumb0") || s.StartsWith("index0") || s.StartsWith("middle0")
                || s.StartsWith("ring0") || s.StartsWith("little0");
        }

        private static string FingerSide(string name)
        {
            if (string.IsNullOrEmpty(name)) return "";
            if (name.EndsWith("_L")) return "L";
            if (name.EndsWith("_R")) return "R";
            return "";
        }

        private static Dictionary<string, Quaternion> CaptureJointLocalRotations(ChaControl cha, bool fingersOnly)
        {
            Dictionary<string, Quaternion> map = new Dictionary<string, Quaternion>(StringComparer.Ordinal);
            if (cha == null || cha.objBodyBone == null) return map;
            Transform[] trs = cha.objBodyBone.GetComponentsInChildren<Transform>(true);
            for (int i = 0; i < trs.Length; i++)
            {
                Transform t = trs[i];
                if (t == null) continue;
                string n = t.name;
                if (fingersOnly)
                {
                    if (!IsFingerJointName(n)) continue;
                }
                else
                {
                    if (!IsAnimationJointName(n)) continue;
                }
                if (!map.ContainsKey(n)) map[n] = t.localRotation;
            }
            return map;
        }

        private static Vector3 CaptureHipsLocalPos(ChaControl cha)
        {
            if (cha == null || cha.objBodyBone == null) return Vector3.zero;
            Transform refTr = cha.objTop != null ? cha.objTop.transform : cha.transform;
            Transform[] trs = cha.objBodyBone.GetComponentsInChildren<Transform>(true);
            for (int i = 0; i < trs.Length; i++)
            {
                Transform t = trs[i];
                if (t != null && (t.name == "cf_j_hips" || t.name == "cm_j_hips"))
                    return refTr != null ? refTr.InverseTransformPoint(t.position) : t.localPosition;
            }
            return Vector3.zero;
        }

        private static string CaptureExpressionStateJson(ChaControl cha)
        {
            if (cha == null || cha.fileStatus == null) return "{}";
            ChaFileStatus st = cha.fileStatus;
            return string.Format(
                CultureInfo.InvariantCulture,
                "{{\"eyebrowPtn\":{0},\"eyebrowOpenMax\":{1:F4},\"eyesPtn\":{2},\"eyesOpenMax\":{3:F4},\"mouthPtn\":{4},\"mouthOpenMax\":{5:F4},\"hohoAkaRate\":{6:F4},\"tearsLv\":{7}}}",
                st.eyebrowPtn, st.eyebrowOpenMax, st.eyesPtn, st.eyesOpenMax,
                st.mouthPtn, st.mouthOpenMax, st.hohoAkaRate, (int)st.tearsLv
            );
        }

        private static string BuildDeltaRotationsJson(
            Dictionary<string, Quaternion> restMap, Dictionary<string, Quaternion> posedMap,
            bool filterSide, string side)
        {
            List<string> keys = new List<string>(posedMap.Keys);
            keys.Sort(StringComparer.Ordinal);
            List<string> entries = new List<string>();
            for (int i = 0; i < keys.Count; i++)
            {
                string k = keys[i];
                if (filterSide && FingerSide(k) != side) continue;
                Quaternion restQ;
                if (!restMap.TryGetValue(k, out restQ)) continue;
                Quaternion posedQ = posedMap[k];
                Quaternion delta = Quaternion.Inverse(restQ) * posedQ;
                float mag = Mathf.Sqrt(delta.x * delta.x + delta.y * delta.y + delta.z * delta.z + delta.w * delta.w);
                if (mag > 1e-6f)
                {
                    float inv = 1.0f / mag;
                    delta = new Quaternion(delta.x * inv, delta.y * inv, delta.z * inv, delta.w * inv);
                }
                else
                {
                    delta = Quaternion.identity;
                }
                if (delta.w < 0f)
                    delta = new Quaternion(-delta.x, -delta.y, -delta.z, -delta.w);
                if (Quaternion.Angle(Quaternion.identity, delta) < 0.05f) continue;
                entries.Add(string.Format(
                    CultureInfo.InvariantCulture,
                    "\"{0}\":[{1:F6},{2:F6},{3:F6},{4:F6}]",
                    EscapeJson(k), delta.x, delta.y, delta.z, delta.w
                ));
            }
            return "{" + string.Join(",", entries.ToArray()) + "}";
        }

        private static string BuildSinglePoseJson(
            string name, string category, int sex,
            Dictionary<string, Quaternion> restRots, Dictionary<string, Quaternion> posedRots,
            Vector3 restHipsPos, Vector3 posedHipsPos, string exprJson, int[] handPtn)
        {
            float restY = Mathf.Abs(restHipsPos.y) > 0.05f ? restHipsPos.y : 0.72f;
            Vector3 hd = (posedHipsPos - restHipsPos) / restY;
            string dJson = BuildDeltaRotationsJson(restRots, posedRots, false, "");
            int hpL = (handPtn != null && handPtn.Length > 0) ? handPtn[0] : -1;
            int hpR = (handPtn != null && handPtn.Length > 1) ? handPtn[1] : -1;
            return string.Format(
                CultureInfo.InvariantCulture,
                "{{\n  \"format\": \"kk_maya_pose_v1\",\n  \"kind\": \"pose\",\n  \"name\": \"{0}\",\n  \"category\": \"{1}\",\n  \"sex\": \"{2}\",\n  \"coordinateSpace\": \"unity_left_handed_y_up_meters\",\n  \"restHipsY\": {3:F6},\n  \"hipsDeltaNorm\": [{4:F6},{5:F6},{6:F6}],\n  \"handPtn\": [{7},{8}],\n  \"expression\": {9},\n  \"deltaRot\": {10}\n}}\n",
                EscapeJson(name),
                EscapeJson(category),
                sex == 0 ? "male" : "female",
                restY,
                hd.x, hd.y, hd.z,
                hpL, hpR,
                string.IsNullOrEmpty(exprJson) ? "{}" : exprJson,
                dJson
            );
        }

        private static object FindStudioOciChar(ChaControl cha)
        {
            if (cha == null) return null;
            IDictionary dic = GetStudioDicObjectCtrl();
            if (dic == null) return null;
            foreach (object oci in dic.Values)
            {
                if (oci == null) continue;
                if (!oci.GetType().Name.Contains("OCIChar")) continue;
                ChaControl ci = GetMemberValue(oci.GetType(), oci, "charInfo") as ChaControl;
                if (ci == cha) return oci;
            }
            return null;
        }

        private static string GetStudioPoseRootDir()
        {
            string gameRoot = Paths.GameRootPath;
            return Path.Combine(Path.Combine(Path.Combine(gameRoot, "UserData"), "Studio"), "pose");
        }

        private static string SanitizeRelativeSubfolder(string folder)
        {
            if (string.IsNullOrEmpty(folder)) return "";
            string clean = folder.Replace('/', Path.DirectorySeparatorChar).Replace('\\', Path.DirectorySeparatorChar);
            string[] parts = clean.Split(new char[] { Path.DirectorySeparatorChar }, StringSplitOptions.RemoveEmptyEntries);
            List<string> safe = new List<string>();
            for (int i = 0; i < parts.Length; i++)
            {
                string p = parts[i].Trim();
                if (string.IsNullOrEmpty(p) || p == "." || p == "..") continue;
                safe.Add(p);
            }
            return string.Join(Path.DirectorySeparatorChar.ToString(), safe.ToArray());
        }

        private string BuildPosesListJson(string folder, int limit)
        {
            string poseRoot = GetStudioPoseRootDir();
            List<string> folderJson = new List<string>();
            List<string> filesJson = new List<string>();
            int lim = limit > 0 ? limit : 200;

            if (Directory.Exists(poseRoot))
            {
                string[] dirs = Directory.GetDirectories(poseRoot);
                Array.Sort(dirs, StringComparer.OrdinalIgnoreCase);
                for (int i = 0; i < dirs.Length; i++)
                {
                    string fn = Path.GetFileName(dirs[i]);
                    int cnt = 0;
                    try { cnt = Directory.GetFiles(dirs[i], "*.dat", SearchOption.AllDirectories).Length; } catch { }
                    folderJson.Add(string.Format(CultureInfo.InvariantCulture, "{{\"name\":\"{0}\",\"count\":{1}}}", EscapeJson(fn), cnt));
                }

                string sub = SanitizeRelativeSubfolder(folder);
                string targetDir = string.IsNullOrEmpty(sub) ? poseRoot : Path.Combine(poseRoot, sub);
                if (Directory.Exists(targetDir))
                {
                    string[] dats = Directory.GetFiles(targetDir, "*.dat", SearchOption.TopDirectoryOnly);
                    Array.Sort(dats, StringComparer.OrdinalIgnoreCase);
                    for (int i = 0; i < dats.Length && i < lim; i++)
                        filesJson.Add("\"" + EscapeJson(Path.GetFileName(dats[i])) + "\"");
                }
            }

            int studioHandCount = 0;
            bool inStudio = GetStudioDicObjectCtrl() != null;
            if (inStudio)
            {
                try
                {
                    Type siType = Type.GetType("Studio.Info, Assembly-CSharp");
                    if (siType != null)
                    {
                        PropertyInfo ip = siType.GetProperty("Instance", BindingFlags.Public | BindingFlags.Static | BindingFlags.FlattenHierarchy);
                        object siInst = ip != null ? ip.GetValue(null, null) : null;
                        if (siInst != null)
                        {
                            Array arr = GetMemberValue(siType, siInst, "dicHandAnime") as Array;
                            if (arr != null && arr.Length > 1)
                            {
                                IDictionary d = arr.GetValue(1) as IDictionary;
                                if (d != null) studioHandCount = d.Count;
                            }
                        }
                    }
                }
                catch { }
            }

            return string.Format(
                CultureInfo.InvariantCulture,
                "{{\"ok\":true,\"isStudio\":{0},\"poseRoot\":\"{1}\",\"studioHandCount\":{2},\"folders\":[{3}],\"files\":[{4}]}}",
                inStudio ? "true" : "false",
                EscapeJson(poseRoot),
                studioHandCount,
                string.Join(",", folderJson.ToArray()),
                string.Join(",", filesJson.ToArray())
            );
        }

        private string StartBridgeHandPresetsExport(int index, BridgeWaitHandle doneSignal, string reqId)
        {
            if (IsExporterBusy()) return "exporter busy";
            RefreshActiveCharacter();
            if (_sceneCharas.Count == 0) return "no character in scene";
            if (index < 0 || index >= _sceneCharas.Count) index = 0;
            _selectedCharaIdx = index;
            _cachedChara = _sceneCharas[index];
            string libDir = Path.Combine(Path.Combine(_exportRootDir.Value, "_PoseLibrary"), "hand_presets");
            Directory.CreateDirectory(libDir);
            string sexTag = _cachedChara.sex == 0 ? "male" : "female";
            string outFile = Path.Combine(libDir, "kk_hand_presets_" + sexTag + ".json");
            SetBridgeState(false, "", "starting", "hand_presets:" + sexTag, "", reqId);
            StartCoroutine(ExportHandPresetsRoutine(_cachedChara, outFile, doneSignal, reqId));
            return "";
        }

        private IEnumerator ExportHandPresetsRoutine(ChaControl cha, string outFile, BridgeWaitHandle doneSignal, string reqId)
        {
            _isExporting = true;
            Exception err = null;
            CharacterSnapshot snap = null;
            object ociChar = null;
            int origHandL = 0, origHandR = 0;
            bool hadStudioHand = false;
            Dictionary<string, Quaternion> restRots = null;
            List<string> presetEntries = new List<string>();
            string sourceMode = "maker";

            try
            {
                snap = CaptureSnapshot(cha);
                ociChar = FindStudioOciChar(cha);
                if (_autoTPose.Value) ApplyTPoseKeepBodyShape(cha, snap);
            }
            catch (Exception ex) { err = ex; }

            if (err == null)
            {
                yield return null;
                yield return new WaitForEndOfFrame();
                try { restRots = CaptureJointLocalRotations(cha, true); }
                catch (Exception ex) { err = ex; }
            }

            if (err == null && ociChar != null)
            {
                sourceMode = "studio";
                List<KeyValuePair<int, string>> handList = new List<KeyValuePair<int, string>>();
                try
                {
                    Type ocType = ociChar.GetType();
                    object oiInfo = GetMemberValue(ocType, ociChar, "oiCharInfo");
                    if (oiInfo != null)
                    {
                        int[] hp = GetMemberValue(oiInfo.GetType(), oiInfo, "handPtn") as int[];
                        if (hp != null && hp.Length >= 2) { origHandL = hp[0]; origHandR = hp[1]; hadStudioHand = true; }
                    }
                    // Disable Hand FK temporarily if active so ChangeHandAnime drives finger bones cleanly
                    Type bgType = Type.GetType("Studio.OIBoneInfo+BoneGroup, Assembly-CSharp");
                    MethodInfo actFk = ocType.GetMethod("ActiveFK", BindingFlags.Public | BindingFlags.Instance);
                    if (bgType != null && actFk != null)
                    {
                        actFk.Invoke(ociChar, new object[] { Enum.Parse(bgType, "LeftHand"), false, false });
                        actFk.Invoke(ociChar, new object[] { Enum.Parse(bgType, "RightHand"), false, false });
                    }
                    Type siType = Type.GetType("Studio.Info, Assembly-CSharp");
                    if (siType != null)
                    {
                        PropertyInfo ip = siType.GetProperty("Instance", BindingFlags.Public | BindingFlags.Static | BindingFlags.FlattenHierarchy);
                        object siInst = ip != null ? ip.GetValue(null, null) : null;
                        if (siInst != null)
                        {
                            Array arr = GetMemberValue(siType, siInst, "dicHandAnime") as Array;
                            if (arr != null && cha.sex >= 0 && cha.sex < arr.Length)
                            {
                                IDictionary d = arr.GetValue(cha.sex) as IDictionary;
                                if (d != null)
                                {
                                    foreach (DictionaryEntry de in d)
                                    {
                                        if (!(de.Key is int) || de.Value == null) continue;
                                        string hname = GetMemberValue(de.Value.GetType(), de.Value, "name") as string;
                                        handList.Add(new KeyValuePair<int, string>((int)de.Key, string.IsNullOrEmpty(hname) ? ("Hand_" + de.Key) : hname));
                                    }
                                }
                            }
                        }
                    }
                    if (handList.Count == 0)
                    {
                        Array hac = GetMemberValue(ocType, ociChar, "handAnimeCtrl") as Array;
                        int maxP = 30;
                        if (hac != null && hac.Length > 0 && hac.GetValue(0) != null)
                            maxP = GetIntMember(hac.GetValue(0).GetType(), hac.GetValue(0), "max", 30);
                        for (int k = 0; k < maxP; k++) handList.Add(new KeyValuePair<int, string>(k, "Hand_" + k.ToString("D2", CultureInfo.InvariantCulture)));
                    }
                    handList.Sort(delegate(KeyValuePair<int, string> a, KeyValuePair<int, string> b) { return a.Key.CompareTo(b.Key); });
                }
                catch (Exception ex) { err = ex; }

                MethodInfo chHand = ociChar.GetType().GetMethod("ChangeHandAnime", BindingFlags.Public | BindingFlags.Instance);
                for (int hi = 0; err == null && hi < handList.Count; hi++)
                {
                    int ptnId = handList[hi].Key;
                    string ptnName = handList[hi].Value;
                    try
                    {
                        if (chHand != null)
                        {
                            chHand.Invoke(ociChar, new object[] { 0, ptnId });
                            chHand.Invoke(ociChar, new object[] { 1, ptnId });
                        }
                    }
                    catch (Exception ex) { err = ex; break; }
                    yield return null;
                    yield return new WaitForEndOfFrame();
                    try
                    {
                        Dictionary<string, Quaternion> curRots = CaptureJointLocalRotations(cha, true);
                        string lj = BuildDeltaRotationsJson(restRots, curRots, true, "L");
                        string rj = BuildDeltaRotationsJson(restRots, curRots, true, "R");
                        presetEntries.Add(string.Format(
                            CultureInfo.InvariantCulture,
                            "    {{\"id\":{0},\"name\":\"{1}\",\"left\":{2},\"right\":{3}}}",
                            ptnId, EscapeJson(ptnName), lj, rj
                        ));
                    }
                    catch (Exception ex) { err = ex; break; }
                }
            }
            else if (err == null)
            {
                sourceMode = "maker";
                int keyCount = 31;
                try
                {
                    if (cha.sibHand != null) keyCount = cha.sibHand.GetKeyCount();
                    if (keyCount <= 0) keyCount = 31;
                    cha.SetEnableShapeHand(0, true);
                    cha.SetEnableShapeHand(1, true);
                }
                catch (Exception ex) { err = ex; }

                for (int k = 0; err == null && k < keyCount; k++)
                {
                    try
                    {
                        cha.SetShapeHandValue(0, k, k, 0f);
                        cha.SetShapeHandValue(1, k, k, 0f);
                        cha.UpdateAlwaysShapeHand();
                    }
                    catch (Exception ex) { err = ex; break; }
                    yield return null;
                    yield return new WaitForEndOfFrame();
                    try
                    {
                        Dictionary<string, Quaternion> curRots = CaptureJointLocalRotations(cha, true);
                        string lj = BuildDeltaRotationsJson(restRots, curRots, true, "L");
                        string rj = BuildDeltaRotationsJson(restRots, curRots, true, "R");
                        presetEntries.Add(string.Format(
                            CultureInfo.InvariantCulture,
                            "    {{\"id\":{0},\"name\":\"MakerHand_{1}\",\"left\":{2},\"right\":{3}}}",
                            k, k.ToString("D2", CultureInfo.InvariantCulture), lj, rj
                        ));
                    }
                    catch (Exception ex) { err = ex; break; }
                }
            }

            if (err == null)
            {
                try
                {
                    string json = string.Format(
                        CultureInfo.InvariantCulture,
                        "{{\n  \"format\": \"kk_maya_hand_presets_v1\",\n  \"sourceMode\": \"{0}\",\n  \"sex\": \"{1}\",\n  \"coordinateSpace\": \"unity_left_handed_y_up_meters\",\n  \"count\": {2},\n  \"presets\": [\n{3}\n  ]\n}}\n",
                        EscapeJson(sourceMode),
                        cha.sex == 0 ? "male" : "female",
                        presetEntries.Count,
                        string.Join(",\n", presetEntries.ToArray())
                    );
                    File.WriteAllText(outFile, json, new UTF8Encoding(false));
                    string meta = "{\"sourceMode\":\"" + EscapeJson(sourceMode) + "\"}";
                    SetBridgeExtendedResult(Path.GetDirectoryName(outFile), outFile, presetEntries.Count, meta, "", reqId);
                }
                catch (Exception ex) { err = ex; }
            }

            if (ociChar != null && hadStudioHand)
            {
                try
                {
                    MethodInfo chHand = ociChar.GetType().GetMethod("ChangeHandAnime", BindingFlags.Public | BindingFlags.Instance);
                    if (chHand != null)
                    {
                        chHand.Invoke(ociChar, new object[] { 0, origHandL });
                        chHand.Invoke(ociChar, new object[] { 1, origHandR });
                    }
                }
                catch { }
            }
            if (snap != null) yield return StartCoroutine(RestoreSnapshot(cha, snap));
            if (err != null) SetBridgeExtendedResult("", "", 0, "", err.Message, reqId);
            _isExporting = false;
            if (doneSignal != null) doneSignal.Signal();
        }

        private string StartBridgePoseExport(
            int index, string mode, string folder, int offset, int limit,
            int group, int category, int no, float normTime, BridgeWaitHandle doneSignal, string reqId)
        {
            if (IsExporterBusy()) return "exporter busy";
            RefreshActiveCharacter();
            if (_sceneCharas.Count == 0) return "no character in scene";
            if (index < 0 || index >= _sceneCharas.Count) index = 0;
            _selectedCharaIdx = index;
            _cachedChara = _sceneCharas[index];
            string m = (mode ?? "current").Trim().ToLowerInvariant();
            if (m != "current" && m != "dat" && m != "anime") m = "current";
            if ((m == "dat" || m == "anime") && FindStudioOciChar(_cachedChara) == null)
                return "mode '" + m + "' requires Studio mode";
            SetBridgeState(false, "", "starting", "pose:" + m, "", reqId);
            StartCoroutine(ExportPoseRoutine(_cachedChara, m, folder, offset, limit, group, category, no, normTime, doneSignal, reqId));
            return "";
        }

        private IEnumerator ExportPoseRoutine(
            ChaControl cha, string mode, string folder, int offset, int limit,
            int group, int category, int no, float normTime, BridgeWaitHandle doneSignal, string reqId)
        {
            _isExporting = true;
            Exception err = null;
            CharacterSnapshot snap = null;
            object ociChar = FindStudioOciChar(cha);
            Dictionary<string, Quaternion> liveRots = null;
            Vector3 liveHipsPos = Vector3.zero;
            string liveExpr = "{}";
            Dictionary<string, Quaternion> restRots = null;
            Vector3 restHipsPos = Vector3.zero;
            List<string> savedFiles = new List<string>();
            string basePoseDir = Path.Combine(Path.Combine(_exportRootDir.Value, "_PoseLibrary"), "poses");
            string targetOutDir = basePoseDir;

            try
            {
                snap = CaptureSnapshot(cha);
                if (mode == "current")
                {
                    liveRots = CaptureJointLocalRotations(cha, false);
                    liveHipsPos = CaptureHipsLocalPos(cha);
                    liveExpr = CaptureExpressionStateJson(cha);
                }
                if (_autoTPose.Value) ApplyTPoseKeepBodyShape(cha, snap);
            }
            catch (Exception ex) { err = ex; }

            if (err == null)
            {
                yield return null;
                yield return new WaitForEndOfFrame();
                try
                {
                    restRots = CaptureJointLocalRotations(cha, false);
                    restHipsPos = CaptureHipsLocalPos(cha);
                }
                catch (Exception ex) { err = ex; }
            }

            if (err == null && mode == "current")
            {
                try
                {
                    targetOutDir = Path.Combine(basePoseDir, "Current");
                    Directory.CreateDirectory(targetOutDir);
                    string cname = GetCharacterName(cha);
                    string stamp = DateTime.Now.ToString("yyyyMMdd_HHmmss", CultureInfo.InvariantCulture);
                    string fp = Path.Combine(targetOutDir, stamp + "_" + SanitizeFileName(cname) + ".json");
                    string pj = BuildSinglePoseJson(cname + "_Pose", "Current", cha.sex, restRots, liveRots, restHipsPos, liveHipsPos, liveExpr, new int[] { -1, -1 });
                    File.WriteAllText(fp, pj, new UTF8Encoding(false));
                    savedFiles.Add(fp);
                }
                catch (Exception ex) { err = ex; }
            }
            else if (err == null && mode == "dat" && ociChar != null)
            {
                List<string> datFiles = new List<string>();
                MethodInfo loadMi = null;
                MethodInfo loadNameMi = null;
                try
                {
                    string sub = SanitizeRelativeSubfolder(folder);
                    string srcDir = string.IsNullOrEmpty(sub) ? GetStudioPoseRootDir() : Path.Combine(GetStudioPoseRootDir(), sub);
                    targetOutDir = string.IsNullOrEmpty(sub) ? Path.Combine(basePoseDir, "StudioDat") : Path.Combine(basePoseDir, sub);
                    Directory.CreateDirectory(targetOutDir);
                    Type pcType = Type.GetType("Studio.PauseCtrl, Assembly-CSharp");
                    if (pcType != null)
                    {
                        loadMi = pcType.GetMethod("Load", BindingFlags.Public | BindingFlags.Static);
                        loadNameMi = pcType.GetMethod("LoadName", BindingFlags.Public | BindingFlags.Static);
                        MethodInfo chkMi = pcType.GetMethod("CheckIdentifyingCode", BindingFlags.Public | BindingFlags.Static);
                        if (Directory.Exists(srcDir))
                        {
                            string[] allDats = Directory.GetFiles(srcDir, "*.dat", SearchOption.TopDirectoryOnly);
                            Array.Sort(allDats, StringComparer.OrdinalIgnoreCase);
                            int off = offset > 0 ? offset : 0;
                            int lim = (limit > 0 && limit <= 100) ? limit : 30;
                            int matched = 0;
                            for (int i = 0; i < allDats.Length; i++)
                            {
                                if (chkMi != null)
                                {
                                    object ok = chkMi.Invoke(null, new object[] { allDats[i], cha.sex });
                                    if (ok is bool && !((bool)ok)) continue;
                                }
                                if (matched >= off && datFiles.Count < lim) datFiles.Add(allDats[i]);
                                matched++;
                                if (datFiles.Count >= lim) break;
                            }
                        }
                    }
                }
                catch (Exception ex) { err = ex; }

                for (int i = 0; err == null && i < datFiles.Count; i++)
                {
                    string datPath = datFiles[i];
                    try
                    {
                        if (loadMi != null) loadMi.Invoke(null, new object[] { ociChar, datPath });
                    }
                    catch (Exception ex) { err = ex; break; }
                    yield return null;
                    yield return new WaitForEndOfFrame();
                    try
                    {
                        string disp = Path.GetFileNameWithoutExtension(datPath);
                        if (loadNameMi != null)
                        {
                            string ln = loadNameMi.Invoke(null, new object[] { datPath }) as string;
                            if (!string.IsNullOrEmpty(ln)) disp = ln.Trim();
                        }
                        Dictionary<string, Quaternion> curRots = CaptureJointLocalRotations(cha, false);
                        Vector3 curHips = CaptureHipsLocalPos(cha);
                        string curExpr = CaptureExpressionStateJson(cha);
                        string catName = string.IsNullOrEmpty(folder) ? "StudioDat" : folder;
                        string outP = Path.Combine(targetOutDir, SanitizeFileName(disp) + ".json");
                        string pj = BuildSinglePoseJson(disp, catName, cha.sex, restRots, curRots, restHipsPos, curHips, curExpr, new int[] { -1, -1 });
                        File.WriteAllText(outP, pj, new UTF8Encoding(false));
                        savedFiles.Add(outP);
                    }
                    catch (Exception ex) { err = ex; break; }
                }
            }
            else if (err == null && mode == "anime" && ociChar != null && group >= 0 && category >= 0 && no >= 0)
            {
                try
                {
                    targetOutDir = Path.Combine(basePoseDir, "StudioAnime");
                    Directory.CreateDirectory(targetOutDir);
                    MethodInfo la = ociChar.GetType().GetMethod("LoadAnime", BindingFlags.Public | BindingFlags.Instance);
                    if (la != null) la.Invoke(ociChar, new object[] { group, category, no, normTime });
                }
                catch (Exception ex) { err = ex; }
                if (err == null)
                {
                    yield return null;
                    yield return new WaitForEndOfFrame();
                    try
                    {
                        Dictionary<string, Quaternion> curRots = CaptureJointLocalRotations(cha, false);
                        Vector3 curHips = CaptureHipsLocalPos(cha);
                        string curExpr = CaptureExpressionStateJson(cha);
                        string pname = string.Format(CultureInfo.InvariantCulture, "Anime_{0}_{1}_{2}", group, category, no);
                        string outP = Path.Combine(targetOutDir, pname + ".json");
                        string pj = BuildSinglePoseJson(pname, "StudioAnime", cha.sex, restRots, curRots, restHipsPos, curHips, curExpr, new int[] { -1, -1 });
                        File.WriteAllText(outP, pj, new UTF8Encoding(false));
                        savedFiles.Add(outP);
                    }
                    catch (Exception ex) { err = ex; }
                }
            }

            if (err == null)
            {
                List<string> qFiles = new List<string>(savedFiles.Count);
                for (int i = 0; i < savedFiles.Count; i++) qFiles.Add("\"" + EscapeJson(savedFiles[i]) + "\"");
                SetBridgeExtendedResult(targetOutDir, savedFiles.Count > 0 ? savedFiles[0] : "", savedFiles.Count, "[" + string.Join(",", qFiles.ToArray()) + "]", "", reqId);
            }

            if (snap != null) yield return StartCoroutine(RestoreSnapshot(cha, snap));
            if (err != null) SetBridgeExtendedResult("", "", 0, "[]", err.Message, reqId);
            _isExporting = false;
            if (doneSignal != null) doneSignal.Signal();
        }

        #endregion

        #region Render Profile Export (v4.4.0)

        private static string SampleRampCurveJson(Texture rampTex)
        {
            if (rampTex == null || rampTex.width <= 0 || rampTex.height <= 0) return "[]";
            RenderTexture prev = RenderTexture.active;
            RenderTexture rt = null;
            Texture2D copy = null;
            try
            {
                RenderTextureReadWrite rw = (QualitySettings.activeColorSpace == ColorSpace.Linear)
                    ? RenderTextureReadWrite.sRGB
                    : RenderTextureReadWrite.Default;
                rt = RenderTexture.GetTemporary(rampTex.width, rampTex.height, 0, RenderTextureFormat.ARGB32, rw);
                Graphics.Blit(rampTex, rt);
                RenderTexture.active = rt;
                copy = new Texture2D(rampTex.width, rampTex.height, TextureFormat.ARGB32, false, false);
                copy.ReadPixels(new Rect(0, 0, rampTex.width, rampTex.height), 0, 0);
                copy.Apply();
                int y = Math.Max(0, Math.Min(copy.height - 1, copy.height / 2));
                int n = 16;
                List<string> stops = new List<string>(n);
                for (int i = 0; i < n; i++)
                {
                    float u = (float)i / (float)(n - 1);
                    int x = Math.Max(0, Math.Min(copy.width - 1, Mathf.RoundToInt(u * (copy.width - 1))));
                    Color c = copy.GetPixel(x, y);
                    stops.Add(string.Format(
                        CultureInfo.InvariantCulture,
                        "[{0:F4},{1:F4},{2:F4},{3:F4}]",
                        u, c.r, c.g, c.b
                    ));
                }
                return "[" + string.Join(",", stops.ToArray()) + "]";
            }
            catch
            {
                return "[]";
            }
            finally
            {
                RenderTexture.active = prev;
                if (rt != null) RenderTexture.ReleaseTemporary(rt);
                if (copy != null) UnityEngine.Object.Destroy(copy);
            }
        }

        private static string AppendLightJson(Light l, string role)
        {
            Vector3 wp = l.transform.position;
            Quaternion wr = l.transform.rotation;
            Vector3 wd = l.transform.forward;
            Color c = l.color;
            return string.Format(
                CultureInfo.InvariantCulture,
                "{{\"name\":\"{0}\",\"role\":\"{1}\",\"type\":\"{2}\",\"color\":[{3:F4},{4:F4},{5:F4}],\"intensity\":{6:F4},\"wpos\":[{7:F4},{8:F4},{9:F4}],\"wrot\":[{10:F4},{11:F4},{12:F4},{13:F4}],\"wdir\":[{14:F4},{15:F4},{16:F4}],\"shadows\":{17},\"shadowStrength\":{18:F4},\"range\":{19:F4},\"spotAngle\":{20:F2}}}",
                EscapeJson(l.name),
                EscapeJson(role),
                EscapeJson(l.type.ToString()),
                c.r, c.g, c.b,
                l.intensity,
                wp.x, wp.y, wp.z,
                wr.x, wr.y, wr.z, wr.w,
                wd.x, wd.y, wd.z,
                (l.shadows != LightShadows.None) ? "true" : "false",
                l.shadowStrength,
                l.range,
                l.spotAngle
            );
        }

        private string BuildRenderProfileJson(string outDir, MaterialRegistry reg)
        {
            bool inStudio = GetStudioDicObjectCtrl() != null;
            int rampId = 0;
            float ambientShadowG = 0.35f;
            float shadowDepth = 0.35f;
            float lineColorG = 0.55f;
            float lineWidthG = 0.25f;
            bool enableShadow = true;
            bool faceNormal = true;
            bool faceShadow = false;
            Color ambientShadow = new Color(0.76f, 0.72f, 0.80f, 1f);
            Color lineColor = new Color(0.22f, 0.16f, 0.20f, 1f);

            bool enableBloom = false;
            float bloomIntensity = 0f;
            float bloomThreshold = 0.85f;
            float bloomBlur = 0.4f;
            int aceNo = 0;
            float aceBlend = 0f;
            bool enableAOE = false;
            bool enableVignette = false;
            bool enableFog = RenderSettings.fog;

            try
            {
                Color gc = Shader.GetGlobalColor("_ambientshadowG");
                if (gc.r + gc.g + gc.b > 0.01f) ambientShadow = gc;
                Color lc = Shader.GetGlobalColor("_LineColorG");
                if (lc.r + lc.g + lc.b > 0.01f) lineColor = lc;
                float lw = Shader.GetGlobalFloat("_linewidthG");
                if (lw > 0f) lineWidthG = lw;
            }
            catch { }

            object studioInst = null;
            object sceneInfo = null;
            try
            {
                Type stType = Type.GetType("Studio.Studio, Assembly-CSharp");
                if (stType != null)
                {
                    PropertyInfo ip = stType.GetProperty("Instance", BindingFlags.Public | BindingFlags.Static | BindingFlags.FlattenHierarchy);
                    studioInst = ip != null ? ip.GetValue(null, null) : null;
                    if (studioInst != null)
                        sceneInfo = GetMemberValue(stType, studioInst, "sceneInfo");
                }
            }
            catch { }

            if (sceneInfo != null)
            {
                Type siType = sceneInfo.GetType();
                rampId = GetIntMember(siType, sceneInfo, "rampG", rampId);
                ambientShadowG = GetFloatMember(siType, sceneInfo, "ambientShadowG", ambientShadowG);
                lineColorG = GetFloatMember(siType, sceneInfo, "lineColorG", lineColorG);
                lineWidthG = GetFloatMember(siType, sceneInfo, "lineWidthG", lineWidthG);
                enableShadow = GetBoolMember(siType, sceneInfo, "enableShadow", enableShadow);
                faceNormal = GetBoolMember(siType, sceneInfo, "faceNormal", faceNormal);
                faceShadow = GetBoolMember(siType, sceneInfo, "faceShadow", faceShadow);
                object ambObj = GetMemberValue(siType, sceneInfo, "ambientShadow");
                if (ambObj is Color) ambientShadow = (Color)ambObj;
                enableBloom = GetBoolMember(siType, sceneInfo, "enableBloom", enableBloom);
                bloomIntensity = GetFloatMember(siType, sceneInfo, "bloomIntensity", bloomIntensity);
                bloomThreshold = GetFloatMember(siType, sceneInfo, "bloomThreshold", bloomThreshold);
                bloomBlur = GetFloatMember(siType, sceneInfo, "bloomBlur", bloomBlur);
                aceNo = GetIntMember(siType, sceneInfo, "aceNo", aceNo);
                aceBlend = GetFloatMember(siType, sceneInfo, "aceBlend", aceBlend);
                enableAOE = GetBoolMember(siType, sceneInfo, "enableAOE", enableAOE);
                enableVignette = GetBoolMember(siType, sceneInfo, "enableVignette", enableVignette);
                enableFog = GetBoolMember(siType, sceneInfo, "enableFog", enableFog);
            }
            else
            {
                try
                {
                    Type cfgType = Type.GetType("Manager.Config, Assembly-CSharp");
                    if (cfgType != null)
                    {
                        PropertyInfo ep = cfgType.GetProperty("EtcData", BindingFlags.Public | BindingFlags.Static | BindingFlags.FlattenHierarchy);
                        object etc = ep != null ? ep.GetValue(null, null) : null;
                        if (etc != null)
                        {
                            Type et = etc.GetType();
                            rampId = GetIntMember(et, etc, "rampId", rampId);
                            shadowDepth = GetFloatMember(et, etc, "shadowDepth", shadowDepth);
                            lineColorG = GetFloatMember(et, etc, "lineDepth", lineColorG);
                            lineWidthG = GetFloatMember(et, etc, "lineWidth", lineWidthG);
                            enableShadow = GetBoolMember(et, etc, "SelfShadow", enableShadow);
                            enableBloom = GetBoolMember(et, etc, "Bloom", enableBloom);
                            enableFog = GetBoolMember(et, etc, "Fog", enableFog);
                        }
                    }
                }
                catch { }
            }

            Texture rampTex = null;
            try { rampTex = Shader.GetGlobalTexture("_RampG"); } catch { }
            string rampRel = "";
            if (!string.IsNullOrEmpty(outDir) && reg != null && rampTex != null)
            {
                rampRel = ExportTextureGeneric(rampTex, "_RampG", "kk_ramp_G", outDir, reg, false);
            }
            string rampSamples = SampleRampCurveJson(rampTex);

            List<string> lightsJson = new List<string>();
            HashSet<int> seenLightIds = new HashSet<int>();

            if (studioInst != null)
            {
                try
                {
                    object clc = GetMemberValue(studioInst.GetType(), studioInst, "cameraLightCtrl");
                    if (clc != null)
                    {
                        object lcalc = GetMemberValue(clc.GetType(), clc, "lightChara");
                        Light cl = lcalc != null ? GetMemberValue(lcalc.GetType(), lcalc, "light") as Light : null;
                        if (cl != null && seenLightIds.Add(cl.GetInstanceID()))
                            lightsJson.Add(AppendLightJson(cl, "chara_key"));
                    }
                }
                catch { }

                IDictionary dic = GetStudioDicObjectCtrl();
                if (dic != null)
                {
                    foreach (object oci in dic.Values)
                    {
                        if (oci == null || !oci.GetType().Name.Contains("OCILight")) continue;
                        Light sl = (GetMemberValue(oci.GetType(), oci, "light") ?? GetMemberValue(oci.GetType(), oci, "m_Light")) as Light;
                        if (sl != null && sl.enabled && sl.gameObject.activeInHierarchy && seenLightIds.Add(sl.GetInstanceID()))
                            lightsJson.Add(AppendLightJson(sl, "studio_light"));
                    }
                }
            }

            try
            {
                Light[] allLights = UnityEngine.Object.FindObjectsOfType(typeof(Light)) as Light[];
                if (allLights != null)
                {
                    for (int i = 0; i < allLights.Length; i++)
                    {
                        Light l = allLights[i];
                        if (l == null || !l.enabled || !l.gameObject.activeInHierarchy || l.intensity <= 0.001f) continue;
                        if (!seenLightIds.Add(l.GetInstanceID())) continue;
                        lightsJson.Add(AppendLightJson(l, "scene_light"));
                    }
                }
            }
            catch { }

            Color sky = RenderSettings.ambientSkyColor;
            Color amb = RenderSettings.ambientLight;
            Color fogC = RenderSettings.fogColor;
            return string.Format(
                CultureInfo.InvariantCulture,
                "{{\n  \"ok\": true,\n  \"format\": \"kk_maya_render_profile_v1\",\n  \"coordinateSpace\": \"unity_left_handed_y_up_meters\",\n  \"isStudio\": {0},\n  \"toon\": {{\n    \"rampId\": {1},\n    \"rampTexture\": \"{2}\",\n    \"rampSamples\": {3},\n    \"ambientShadow\": [{4:F4},{5:F4},{6:F4},{7:F4}],\n    \"ambientShadowG\": {8:F4},\n    \"shadowDepth\": {9:F4},\n    \"lineColor\": [{10:F4},{11:F4},{12:F4},{13:F4}],\n    \"lineColorG\": {14:F4},\n    \"lineWidthG\": {15:F4},\n    \"enableShadow\": {16},\n    \"faceNormal\": {17},\n    \"faceShadow\": {18}\n  }},\n  \"ambient\": {{\n    \"skyColor\": [{19:F4},{20:F4},{21:F4}],\n    \"lightColor\": [{22:F4},{23:F4},{24:F4}],\n    \"intensity\": {25:F4}\n  }},\n  \"lights\": [{26}],\n  \"post\": {{\n    \"enableBloom\": {27},\n    \"bloomIntensity\": {28:F4},\n    \"bloomThreshold\": {29:F4},\n    \"bloomBlur\": {30:F4},\n    \"aceNo\": {31},\n    \"aceBlend\": {32:F4},\n    \"enableAOE\": {33},\n    \"enableVignette\": {34},\n    \"enableFog\": {35},\n    \"fogColor\": [{36:F4},{37:F4},{38:F4}]\n  }}\n}}\n",
                inStudio ? "true" : "false",
                rampId,
                EscapeJson(rampRel),
                rampSamples,
                ambientShadow.r, ambientShadow.g, ambientShadow.b, ambientShadow.a,
                ambientShadowG,
                shadowDepth,
                lineColor.r, lineColor.g, lineColor.b, lineColor.a,
                lineColorG,
                lineWidthG,
                enableShadow ? "true" : "false",
                faceNormal ? "true" : "false",
                faceShadow ? "true" : "false",
                sky.r, sky.g, sky.b,
                amb.r, amb.g, amb.b,
                RenderSettings.ambientIntensity,
                string.Join(",", lightsJson.ToArray()),
                enableBloom ? "true" : "false",
                bloomIntensity,
                bloomThreshold,
                bloomBlur,
                aceNo,
                aceBlend,
                enableAOE ? "true" : "false",
                enableVignette ? "true" : "false",
                enableFog ? "true" : "false",
                fogC.r, fogC.g, fogC.b
            );
        }

        #endregion

        #region Studio Camera, Layout & Animation Clip Export (v4.5.0)

        private string BuildCameraJson()
        {
            Camera cam = Camera.main;
            Vector3 wp = cam != null ? cam.transform.position : new Vector3(0f, 1.4f, 2.0f);
            Quaternion wr = cam != null ? cam.transform.rotation : Quaternion.Euler(0f, 180f, 0f);
            Vector3 wf = cam != null ? cam.transform.forward : Vector3.back;
            float fov = cam != null ? cam.fieldOfView : 23f;
            float aspect = cam != null ? cam.aspect : (16f / 9f);
            float nearC = cam != null ? cam.nearClipPlane : 0.05f;
            float farC = cam != null ? cam.farClipPlane : 1000f;
            bool enDepth = false;
            float dFocal = 2.0f, dAper = 5.6f;
            try
            {
                Type stType = Type.GetType("Studio.Studio, Assembly-CSharp");
                if (stType != null)
                {
                    PropertyInfo ip = stType.GetProperty("Instance", BindingFlags.Public | BindingFlags.Static | BindingFlags.FlattenHierarchy);
                    object stInst = ip != null ? ip.GetValue(null, null) : null;
                    object si = stInst != null ? GetMemberValue(stType, stInst, "sceneInfo") : null;
                    if (si != null)
                    {
                        enDepth = GetBoolMember(si.GetType(), si, "enableDepth", false);
                        dFocal = GetFloatMember(si.GetType(), si, "depthFocalSize", 2.0f);
                        dAper = GetFloatMember(si.GetType(), si, "depthAperture", 5.6f);
                    }
                }
            }
            catch { }
            return string.Format(
                CultureInfo.InvariantCulture,
                "{{\"ok\":true,\"format\":\"kk_maya_camera_v1\",\"wpos\":[{0:R},{1:R},{2:R}],\"wrot\":[{3:R},{4:R},{5:R},{6:R}],\"wdir\":[{7:R},{8:R},{9:R}],\"fieldOfView\":{10:F3},\"aspect\":{11:F4},\"near\":{12:F4},\"far\":{13:F2},\"enableDepth\":{14},\"depthFocalSize\":{15:F4},\"depthAperture\":{16:F4}}}",
                wp.x, wp.y, wp.z, wr.x, wr.y, wr.z, wr.w, wf.x, wf.y, wf.z,
                fov, aspect, nearC, farC, enDepth ? "true" : "false", dFocal, dAper
            );
        }

        private string BuildLayoutJson()
        {
            RefreshActiveCharacter();
            List<string> charJsons = new List<string>();
            for (int i = 0; i < _sceneCharas.Count; i++)
            {
                ChaControl c = _sceneCharas[i];
                if (c == null) continue;
                Transform tr = c.objTop != null ? c.objTop.transform : c.transform;
                Vector3 wp = tr.position;
                Quaternion wr = tr.rotation;
                Vector3 ws = tr.lossyScale;
                charJsons.Add(string.Format(
                    CultureInfo.InvariantCulture,
                    "{{\"index\":{0},\"name\":\"{1}\",\"sex\":{2},\"wpos\":[{3:R},{4:R},{5:R}],\"wrot\":[{6:R},{7:R},{8:R},{9:R}],\"wscale\":[{10:R},{11:R},{12:R}],\"visible\":{13}}}",
                    i, EscapeJson(GetCharacterName(c)), c.sex,
                    wp.x, wp.y, wp.z, wr.x, wr.y, wr.z, wr.w, ws.x, ws.y, ws.z,
                    c.visibleAll ? "true" : "false"
                ));
            }
            return "{\"ok\":true,\"format\":\"kk_maya_layout_v1\",\"characters\":[" + string.Join(",", charJsons.ToArray()) + "],\"camera\":" + BuildCameraJson() + "}";
        }

        private string BuildAnimesListJson(int groupFilter, int catFilter, int limit)
        {
            List<string> groupsJson = new List<string>();
            List<string> itemsJson = new List<string>();
            Dictionary<int, string> groupNames = new Dictionary<int, string>();
            Dictionary<string, string> catNames = new Dictionary<string, string>();
            int lim = limit > 0 ? limit : 1000;
            try
            {
                Type siType = Type.GetType("Studio.Info, Assembly-CSharp");
                if (siType != null)
                {
                    PropertyInfo ip = siType.GetProperty("Instance", BindingFlags.Public | BindingFlags.Static | BindingFlags.FlattenHierarchy);
                    object siInst = ip != null ? ip.GetValue(null, null) : null;
                    if (siInst != null)
                    {
                        IDictionary gDic = GetMemberValue(siType, siInst, "dicAGroupCategory") as IDictionary;
                        if (gDic != null)
                        {
                            foreach (DictionaryEntry ge in gDic)
                            {
                                if (!(ge.Key is int) || ge.Value == null) continue;
                                int gk = (int)ge.Key;
                                string gn = GetMemberValue(ge.Value.GetType(), ge.Value, "name") as string;
                                gn = gn ?? "";
                                groupNames[gk] = gn;
                                groupsJson.Add(string.Format(CultureInfo.InvariantCulture, "{{\"group\":{0},\"name\":\"{1}\"}}", gk, EscapeJson(gn)));
                                IDictionary subCat = GetMemberValue(ge.Value.GetType(), ge.Value, "dicCategory") as IDictionary;
                                if (subCat != null)
                                {
                                    foreach (DictionaryEntry ce in subCat)
                                    {
                                        if (!(ce.Key is int) || ce.Value == null) continue;
                                        string cn = GetMemberValue(ce.Value.GetType(), ce.Value, "name") as string;
                                        if (cn == null) cn = ce.Value as string;
                                        catNames[gk + ":" + (int)ce.Key] = cn ?? "";
                                    }
                                }
                            }
                        }
                        IDictionary aDic = GetMemberValue(siType, siInst, "dicAnimeLoadInfo") as IDictionary;
                        if (aDic != null)
                        {
                            foreach (DictionaryEntry ge in aDic)
                            {
                                if (!(ge.Key is int)) continue;
                                int gk = (int)ge.Key;
                                if (groupFilter >= 0 && gk != groupFilter) continue;
                                IDictionary cDic = ge.Value as IDictionary;
                                if (cDic == null) continue;
                                string gn = groupNames.ContainsKey(gk) ? groupNames[gk] : "";
                                foreach (DictionaryEntry ce in cDic)
                                {
                                    if (!(ce.Key is int)) continue;
                                    int ck = (int)ce.Key;
                                    if (catFilter >= 0 && ck != catFilter) continue;
                                    IDictionary nDic = ce.Value as IDictionary;
                                    if (nDic == null) continue;
                                    string cKey = gk + ":" + ck;
                                    string cn = catNames.ContainsKey(cKey) ? catNames[cKey] : "";
                                    foreach (DictionaryEntry ne in nDic)
                                    {
                                        if (!(ne.Key is int) || ne.Value == null) continue;
                                        string an = GetMemberValue(ne.Value.GetType(), ne.Value, "name") as string;
                                        itemsJson.Add(string.Format(
                                            CultureInfo.InvariantCulture,
                                            "{{\"group\":{0},\"category\":{1},\"no\":{2},\"name\":\"{3}\",\"groupName\":\"{4}\",\"categoryName\":\"{5}\"}}",
                                            gk, ck, (int)ne.Key, EscapeJson(an ?? ""), EscapeJson(gn), EscapeJson(cn)
                                        ));
                                        if (itemsJson.Count >= lim) break;
                                    }
                                    if (itemsJson.Count >= lim) break;
                                }
                                if (itemsJson.Count >= lim) break;
                            }
                        }
                    }
                }
            }
            catch { }
            return "{\"ok\":true,\"groups\":[" + string.Join(",", groupsJson.ToArray()) + "],\"items\":[" + string.Join(",", itemsJson.ToArray()) + "]}";
        }

        private void LookupAnimeNames(int group, int category, int no, out string groupName, out string catName, out string clipName)
        {
            groupName = "";
            catName = "";
            clipName = "";
            if (group < 0 || category < 0 || no < 0) return;
            try
            {
                Type siType = Type.GetType("Studio.Info, Assembly-CSharp");
                if (siType == null) return;
                PropertyInfo ip = siType.GetProperty("Instance", BindingFlags.Public | BindingFlags.Static | BindingFlags.FlattenHierarchy);
                object siInst = ip != null ? ip.GetValue(null, null) : null;
                if (siInst == null) return;
                IDictionary gDic = GetMemberValue(siType, siInst, "dicAGroupCategory") as IDictionary;
                if (gDic != null && gDic.Contains(group) && gDic[group] != null)
                {
                    object gv = gDic[group];
                    groupName = (GetMemberValue(gv.GetType(), gv, "name") as string) ?? "";
                    IDictionary subCat = GetMemberValue(gv.GetType(), gv, "dicCategory") as IDictionary;
                    if (subCat != null && subCat.Contains(category) && subCat[category] != null)
                    {
                        object cv = subCat[category];
                        string cns = GetMemberValue(cv.GetType(), cv, "name") as string;
                        catName = cns ?? (cv as string) ?? "";
                    }
                }
                IDictionary aDic = GetMemberValue(siType, siInst, "dicAnimeLoadInfo") as IDictionary;
                if (aDic != null && aDic.Contains(group))
                {
                    IDictionary cDic = aDic[group] as IDictionary;
                    if (cDic != null && cDic.Contains(category))
                    {
                        IDictionary nDic = cDic[category] as IDictionary;
                        if (nDic != null && nDic.Contains(no) && nDic[no] != null)
                            clipName = (GetMemberValue(nDic[no].GetType(), nDic[no], "name") as string) ?? "";
                    }
                }
            }
            catch { }
        }

        private string StartBridgeAnimeClipExport(
            int index, int group, int category, int no, int fps, int maxFrames,
            float startNorm, float endNorm, float speedOverride, int patternOverride,
            float param1Override, float param2Override,
            BridgeWaitHandle doneSignal, string reqId)
        {
            if (IsExporterBusy()) return "exporter busy";
            RefreshActiveCharacter();
            if (_sceneCharas.Count == 0) return "no character in scene";
            if (index < 0 || index >= _sceneCharas.Count) index = 0;
            _selectedCharaIdx = index;
            _cachedChara = _sceneCharas[index];
            SetBridgeState(false, "", "starting", "anime_clip", "", reqId);
            StartCoroutine(ExportAnimeClipRoutine(
                _cachedChara, group, category, no,
                fps > 0 ? fps : 30, maxFrames > 0 ? maxFrames : 600,
                startNorm, endNorm, speedOverride, patternOverride, param1Override, param2Override,
                doneSignal, reqId
            ));
            return "";
        }

        private IEnumerator ExportAnimeClipRoutine(
            ChaControl cha, int group, int category, int no, int fps, int maxFrames,
            float startNorm, float endNorm, float speedOverride, int patternOverride,
            float param1Override, float param2Override,
            BridgeWaitHandle doneSignal, string reqId)
        {
            _isExporting = true;
            Exception err = null;
            CharacterSnapshot snap = null;
            object ociChar = FindStudioOciChar(cha);
            Dictionary<string, Quaternion> restRots = null;
            Vector3 restHipsPos = Vector3.zero;
            List<string> frameJsons = new List<string>();
            string outFile = "";
            int stateHash = 0;
            float clipLen = 1.5f;
            float stateSpeed = 1f;
            float animBodySpeed = 1f;
            float effectiveDuration = 1.5f;
            List<KeyValuePair<Behaviour, bool>> disabledStudioKins = new List<KeyValuePair<Behaviour, bool>>();

            // Read live Studio animation control parameters (and restore after sampling)
            float metaSpeed = 1f;
            int metaPattern = 0;
            bool metaForceLoop = false;
            float metaOpt1 = 0f;
            float metaOpt2 = 0f;
            bool metaOptVis = false;
            int effGroup = group;
            int effCat = category;
            int effNo = no;
            float origSpeed = 1f;
            int origPattern = 0;
            float origOpt1 = 0f;
            float origOpt2 = 0f;
            bool hasOciAnimeState = false;
            float sNorm = Mathf.Clamp01(startNorm);
            float eNorm = Mathf.Clamp01(endNorm);
            if (eNorm <= sNorm + 0.01f) { sNorm = 0f; eNorm = 1f; }

            if (ociChar != null)
            {
                try
                {
                    Type ocT = ociChar.GetType();
                    object aiObj = GetMemberValue(ocT, ociChar, "charInfo");
                    object oiChar = GetMemberValue(ocT, ociChar, "oiCharInfo");
                    object animeInfo = oiChar != null ? GetMemberValue(oiChar.GetType(), oiChar, "animeInfo") : null;
                    if (animeInfo != null)
                    {
                        Type aiT = animeInfo.GetType();
                        if (effGroup < 0)
                        {
                            object gV = GetMemberValue(aiT, animeInfo, "group");
                            object cV = GetMemberValue(aiT, animeInfo, "category");
                            object nV = GetMemberValue(aiT, animeInfo, "no");
                            if (gV is int) effGroup = (int)gV;
                            if (cV is int) effCat = (int)cV;
                            if (nV is int) effNo = (int)nV;
                        }
                        object spV = GetMemberValue(ocT, ociChar, "animeSpeed");
                        if (spV is float) { origSpeed = (float)spV; metaSpeed = origSpeed; }
                        object ptV = GetMemberValue(ocT, ociChar, "animePattern");
                        if (ptV is int) { origPattern = (int)ptV; metaPattern = origPattern; }
                        object flV = GetMemberValue(ocT, ociChar, "isAnimeForceLoop");
                        if (flV is bool) metaForceLoop = (bool)flV;
                        object p1V = GetMemberValue(ocT, ociChar, "animeOptionParam1");
                        if (p1V is float) { origOpt1 = (float)p1V; metaOpt1 = origOpt1; }
                        object p2V = GetMemberValue(ocT, ociChar, "animeOptionParam2");
                        if (p2V is float) { origOpt2 = (float)p2V; metaOpt2 = origOpt2; }
                        object ovV = GetMemberValue(ocT, ociChar, "animeOptionVisible");
                        if (ovV is bool) metaOptVis = (bool)ovV;
                        hasOciAnimeState = (aiObj != null || oiChar != null);
                    }
                }
                catch { }
            }

            string groupName, catName, resolvedClipName;
            LookupAnimeNames(effGroup, effCat, effNo, out groupName, out catName, out resolvedClipName);

            try
            {
                snap = CaptureSnapshot(cha);

                // Temporarily disable Studio FullBodyBipedIK / FKCtrl BEFORE T-Pose capture
                // so LateUpdate does not pull restRots or sampled frames back to IK targets.
                HashSet<Behaviour> seenKin = new HashSet<Behaviour>();
                Behaviour[] allBeh = cha.GetComponentsInChildren<Behaviour>(true);
                if (allBeh != null)
                {
                    for (int bi = 0; bi < allBeh.Length; bi++)
                    {
                        Behaviour b = allBeh[bi];
                        if (b == null || seenKin.Contains(b)) continue;
                        string tn = b.GetType().Name;
                        if (tn == "FullBodyBipedIK" || tn == "FKCtrl" || tn == "IKExecutionOrder")
                        {
                            seenKin.Add(b);
                            disabledStudioKins.Add(new KeyValuePair<Behaviour, bool>(b, b.enabled));
                            if (b.enabled) b.enabled = false;
                        }
                    }
                }
                if (ociChar != null)
                {
                    Type ocTk = ociChar.GetType();
                    string[] kinMembers = new string[] { "finalIK", "fkCtrl" };
                    for (int km = 0; km < kinMembers.Length; km++)
                    {
                        Behaviour kb = GetMemberValue(ocTk, ociChar, kinMembers[km]) as Behaviour;
                        if (kb != null && !seenKin.Contains(kb))
                        {
                            seenKin.Add(kb);
                            disabledStudioKins.Add(new KeyValuePair<Behaviour, bool>(kb, kb.enabled));
                            if (kb.enabled) kb.enabled = false;
                        }
                    }
                }

                if (_autoTPose.Value) ApplyTPoseKeepBodyShape(cha, snap);
            }
            catch (Exception ex) { err = ex; }

            if (err == null)
            {
                yield return null;
                yield return new WaitForEndOfFrame();
                try
                {
                    restRots = CaptureJointLocalRotations(cha, false);
                    restHipsPos = CaptureHipsLocalPos(cha);
                    if (cha.animBody != null) cha.animBody.enabled = true;
                    if (ociChar != null)
                    {
                        Type ocT = ociChar.GetType();
                        if (patternOverride >= 0)
                        {
                            PropertyInfo pp = ocT.GetProperty("animePattern", BindingFlags.Public | BindingFlags.Instance);
                            if (pp != null && pp.CanWrite) { pp.SetValue(ociChar, patternOverride, null); metaPattern = patternOverride; }
                        }
                        if (param1Override > -100f)
                        {
                            PropertyInfo p1p = ocT.GetProperty("animeOptionParam1", BindingFlags.Public | BindingFlags.Instance);
                            if (p1p != null && p1p.CanWrite) { p1p.SetValue(ociChar, param1Override, null); metaOpt1 = param1Override; }
                        }
                        if (param2Override > -100f)
                        {
                            PropertyInfo p2p = ocT.GetProperty("animeOptionParam2", BindingFlags.Public | BindingFlags.Instance);
                            if (p2p != null && p2p.CanWrite) { p2p.SetValue(ociChar, param2Override, null); metaOpt2 = param2Override; }
                        }
                        if (group >= 0 && category >= 0 && no >= 0)
                        {
                            MethodInfo la = ocT.GetMethod("LoadAnime", BindingFlags.Public | BindingFlags.Instance);
                            if (la != null) la.Invoke(ociChar, new object[] { group, category, no, sNorm });
                        }
                    }
                    for (int ki = 0; ki < disabledStudioKins.Count; ki++)
                    {
                        Behaviour kb = disabledStudioKins[ki].Key;
                        if (kb != null && kb.enabled) kb.enabled = false;
                    }
                }
                catch (Exception ex) { err = ex; }
            }

            if (err == null)
            {
                yield return null;
                try
                {
                    if (cha.animBody != null)
                    {
                        AnimatorStateInfo st = cha.animBody.GetCurrentAnimatorStateInfo(0);
                        stateHash = st.fullPathHash;
                        float stSpd = Mathf.Abs(st.speed * st.speedMultiplier);
                        if (stSpd > 0.01f && stSpd < 100f) stateSpeed = stSpd;
                        float abSpd = Mathf.Abs(cha.animBody.speed);
                        if (abSpd > 0.01f && abSpd < 100f) animBodySpeed = abSpd;
                        AnimatorClipInfo[] clips = cha.animBody.GetCurrentAnimatorClipInfo(0);
                        if (clips != null && clips.Length > 0 && clips[0].clip != null && clips[0].clip.length > 0.1f)
                            clipLen = Mathf.Clamp(clips[0].clip.length, 0.2f, 30.0f);
                    }
                }
                catch { }

                // Use the game's true playback speed (not UI speedOverride) to avoid double-scaling in Maya.
                float effAnimeSpd = hasOciAnimeState
                    ? ((origSpeed > 0.01f) ? origSpeed : 1f)
                    : ((animBodySpeed > 0.01f) ? animBodySpeed : 1f);
                metaSpeed = effAnimeSpd;
                float totalRate = Mathf.Clamp(stateSpeed * effAnimeSpd, 0.05f, 20.0f);
                effectiveDuration = Mathf.Clamp(clipLen / totalRate, 0.1f, 30.0f);
                float segLen = effectiveDuration * Mathf.Max(0.05f, eNorm - sNorm);
                int frameCount = Mathf.Clamp(Mathf.RoundToInt(segLen * fps), 6, maxFrames);
                float restY = Mathf.Abs(restHipsPos.y) > 0.05f ? restHipsPos.y : 0.72f;
                for (int fi = 0; err == null && fi < frameCount; fi++)
                {
                    float frac = (float)fi / (float)Mathf.Max(1, frameCount - 1);
                    float normT = Mathf.Lerp(sNorm, eNorm, frac);
                    try
                    {
                        if (ociChar != null && group >= 0 && category >= 0 && no >= 0)
                        {
                            MethodInfo la = ociChar.GetType().GetMethod("LoadAnime", BindingFlags.Public | BindingFlags.Instance);
                            if (la != null) la.Invoke(ociChar, new object[] { group, category, no, normT });
                        }
                        else if (cha.animBody != null && stateHash != 0)
                        {
                            cha.animBody.Play(stateHash, 0, normT);
                            cha.animBody.Update(0f);
                        }
                        for (int ki = 0; ki < disabledStudioKins.Count; ki++)
                        {
                            Behaviour kb = disabledStudioKins[ki].Key;
                            if (kb != null && kb.enabled) kb.enabled = false;
                        }
                    }
                    catch (Exception ex) { err = ex; break; }
                    yield return null;
                    try
                    {
                        Dictionary<string, Quaternion> curRots = CaptureJointLocalRotations(cha, false);
                        Vector3 curHips = CaptureHipsLocalPos(cha);
                        Vector3 hd = (curHips - restHipsPos) / restY;
                        string dJson = BuildDeltaRotationsJson(restRots, curRots, false, "");
                        frameJsons.Add(string.Format(
                            CultureInfo.InvariantCulture,
                            "    {{\"frame\":{0},\"hipsDeltaNorm\":[{1:F6},{2:F6},{3:F6}],\"deltaRot\":{4}}}",
                            fi, hd.x, hd.y, hd.z, dJson
                        ));
                    }
                    catch (Exception ex) { err = ex; break; }
                }
            }

            if (err == null)
            {
                try
                {
                    string animDir = Path.Combine(Path.Combine(_exportRootDir.Value, "_PoseLibrary"), "animations");
                    Directory.CreateDirectory(animDir);
                    string cname = GetCharacterName(cha);
                    string stamp = DateTime.Now.ToString("yyyyMMdd_HHmmss", CultureInfo.InvariantCulture);
                    string clipName = !string.IsNullOrEmpty(resolvedClipName)
                        ? resolvedClipName
                        : ((effGroup >= 0) ? string.Format(CultureInfo.InvariantCulture, "Anime_{0}_{1}_{2}", effGroup, effCat, effNo) : (cname + "_Clip"));
                    string catLabel = !string.IsNullOrEmpty(groupName) ? groupName : "游戏动作片段";
                    outFile = Path.Combine(animDir, stamp + "_" + SanitizeFileName(clipName) + ".json");
                    string metaJson = string.Format(
                        CultureInfo.InvariantCulture,
                        "{{\"group\":{0},\"category\":{1},\"no\":{2},\"groupName\":\"{3}\",\"categoryName\":\"{4}\",\"speed\":{5:F3},\"stateSpeed\":{6:F3},\"pattern\":{7},\"isLoop\":{8},\"optionParam1\":{9:F3},\"optionParam2\":{10:F3},\"optionVisible\":{11},\"startNorm\":{12:F3},\"endNorm\":{13:F3},\"clipLengthSec\":{14:F3},\"effectiveDurationSec\":{15:F3}}}",
                        effGroup, effCat, effNo, EscapeJson(groupName), EscapeJson(catName),
                        metaSpeed, stateSpeed, metaPattern, metaForceLoop ? "true" : "false",
                        metaOpt1, metaOpt2, metaOptVis ? "true" : "false",
                        sNorm, eNorm, clipLen, effectiveDuration
                    );
                    string json = string.Format(
                        CultureInfo.InvariantCulture,
                        "{{\n  \"format\": \"kk_maya_anim_v1\",\n  \"name\": \"{0}\",\n  \"category\": \"{1}\",\n  \"fps\": {2},\n  \"frameCount\": {3},\n  \"animeMeta\": {4},\n  \"frames\": [\n{5}\n  ]\n}}\n",
                        EscapeJson(clipName), EscapeJson(catLabel), fps, frameJsons.Count, metaJson, string.Join(",\n", frameJsons.ToArray())
                    );
                    File.WriteAllText(outFile, json, new UTF8Encoding(false));
                    SetBridgeExtendedResult(animDir, outFile, frameJsons.Count, metaJson, "", reqId);
                }
                catch (Exception ex) { err = ex; }
            }

            // Always restore temporarily disabled Studio IK/FK components before restoring snapshot
            for (int ki = 0; ki < disabledStudioKins.Count; ki++)
            {
                try
                {
                    if (disabledStudioKins[ki].Key != null)
                        disabledStudioKins[ki].Key.enabled = disabledStudioKins[ki].Value;
                }
                catch { }
            }

            if (hasOciAnimeState && ociChar != null)
            {
                try
                {
                    Type ocT = ociChar.GetType();
                    if (patternOverride >= 0) { PropertyInfo pp = ocT.GetProperty("animePattern", BindingFlags.Public | BindingFlags.Instance); if (pp != null && pp.CanWrite) pp.SetValue(ociChar, origPattern, null); }
                    if (param1Override > -100f) { PropertyInfo p1p = ocT.GetProperty("animeOptionParam1", BindingFlags.Public | BindingFlags.Instance); if (p1p != null && p1p.CanWrite) p1p.SetValue(ociChar, origOpt1, null); }
                    if (param2Override > -100f) { PropertyInfo p2p = ocT.GetProperty("animeOptionParam2", BindingFlags.Public | BindingFlags.Instance); if (p2p != null && p2p.CanWrite) p2p.SetValue(ociChar, origOpt2, null); }
                    if (speedOverride > 0.05f) { PropertyInfo sp = ocT.GetProperty("animeSpeed", BindingFlags.Public | BindingFlags.Instance); if (sp != null && sp.CanWrite) sp.SetValue(ociChar, origSpeed, null); }
                }
                catch { }
            }

            if (snap != null) yield return StartCoroutine(RestoreSnapshot(cha, snap));
            if (err != null) SetBridgeExtendedResult("", "", 0, "{}", err.Message, reqId);
            _isExporting = false;
            if (doneSignal != null) doneSignal.Signal();
        }

        #endregion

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

                    int contentLength = 0;
                    string line;
                    while (!string.IsNullOrEmpty(line = reader.ReadLine()))
                    {
                        if (line.StartsWith("Content-Length:", StringComparison.OrdinalIgnoreCase))
                        {
                            int clVal;
                            if (int.TryParse(line.Substring(15).Trim(), out clVal) && clVal > 0 && clVal <= 262144)
                                contentLength = clVal;
                        }
                    }

                    string reqBody = "";
                    if (contentLength > 0)
                    {
                        char[] cbuf = new char[contentLength];
                        int totalRead = 0;
                        while (totalRead < contentLength)
                        {
                            int n = reader.Read(cbuf, totalRead, contentLength - totalRead);
                            if (n <= 0) break;
                            totalRead += n;
                        }
                        reqBody = new string(cbuf, 0, totalRead);
                    }

                    string[] parts = requestLine.Split(' ');
                    string method = parts.Length > 0 ? parts[0] : "GET";
                    string rawUrl = parts.Length > 1 ? parts[1] : "/";
                    string path = rawUrl.Split('?')[0];
                    string query = rawUrl.Contains("?") ? rawUrl.Substring(rawUrl.IndexOf('?') + 1) : "";

                    string respJson = "{\"ok\":false,\"error\":\"unknown endpoint\"}";
                    int statusCode = 200;

                    if (path == "/health")
                    {
                        respJson = "{\"ok\":true,\"plugin\":\"KK_MayaExporter\",\"version\":\"" + Version + "\",\"schemaVersion\":\"5.0.0\",\"bridgeVersion\":4}";
                    }
                    else if (path == "/status")
                    {
                        respJson = BuildBridgeStatusJson();
                    }
                    else if (path == "/batch/cards")
                    {
                        string dirParam = ParseQueryString(query, "dir", "");
                        string sexParam = ParseQueryString(query, "sex", "all");
                        int offParam = ParseQueryInt(query, "offset", 0);
                        int limParam = ParseQueryInt(query, "limit", 200);
                        respJson = RunOnMainThreadSync(delegate() { return BuildBatchCardsListJson(dirParam, sexParam, limParam, offParam); }, 15000);
                    }
                    else if (method == "POST" && path == "/batch/export")
                    {
                        string dirParam = ParseQueryString(query, "dir", "");
                        string sexParam = ParseQueryString(query, "sex", "all");
                        int offParam = ParseQueryInt(query, "offset", 0);
                        int limParam = ParseQueryInt(query, "limit", 50);
                        string slotsParam = ParseQueryString(query, "slots", "current");
                        bool resumeParam = ParseQueryString(query, "resume", "1") != "0";
                        string batchDirParam = ParseQueryString(query, "batchDir", "");
                        string bodyCopy = reqBody;
                        string startErr = RunOnMainThreadSync(delegate()
                        {
                            return StartBatchCardExportFromBridge(dirParam, sexParam, offParam, limParam, slotsParam, resumeParam, batchDirParam, bodyCopy);
                        }, 15000);
                        if (!string.IsNullOrEmpty(startErr))
                            respJson = "{\"ok\":false,\"error\":\"" + EscapeJson(startErr) + "\"}";
                        else
                            respJson = BuildBatchStatusJson();
                    }
                    else if (path == "/batch/status")
                    {
                        respJson = BuildBatchStatusJson();
                    }
                    else if (method == "POST" && path == "/batch/cancel")
                    {
                        _batchCancelRequested = true;
                        respJson = "{\"ok\":true,\"cancelRequested\":true}";
                    }
                    else if (path == "/scene")
                    {
                        respJson = RunOnMainThreadSync(BuildSceneJson, 8000);
                    }
                    else if (path == "/poses/list")
                    {
                        string folderParam = ParseQueryString(query, "folder", "");
                        int limitParam = ParseQueryInt(query, "limit", 200);
                        respJson = RunOnMainThreadSync(delegate() { return BuildPosesListJson(folderParam, limitParam); }, 10000);
                    }
                    else if (method == "POST" && path == "/export/hand_presets")
                    {
                        int idx = ParseQueryInt(query, "index", 0);
                        string reqId = NextBridgeRequestId("hands");
                        BridgeWaitHandle doneSignal = new BridgeWaitHandle();
                        try
                        {
                            string startErr = RunOnMainThreadSync(delegate() { return StartBridgeHandPresetsExport(idx, doneSignal, reqId); }, 10000);
                            if (!string.IsNullOrEmpty(startErr))
                            {
                                respJson = "{\"ok\":false,\"requestId\":\"" + EscapeJson(reqId) + "\",\"error\":\"" + EscapeJson(startErr) + "\"}";
                            }
                            else if (!doneSignal.WaitOne(120000))
                            {
                                SetBridgeState(false, "", "timeout", "", "hand_presets export timeout", reqId);
                                respJson = "{\"ok\":false,\"requestId\":\"" + EscapeJson(reqId) + "\",\"error\":\"hand_presets export timeout\"}";
                            }
                            else
                            {
                                string expErr, expDir, expFile, expMeta;
                                int expCount;
                                ReadBridgeExtendedResult(out expDir, out expErr, out expFile, out expCount, out expMeta);
                                if (!string.IsNullOrEmpty(expErr))
                                    respJson = "{\"ok\":false,\"requestId\":\"" + EscapeJson(reqId) + "\",\"error\":\"" + EscapeJson(expErr) + "\"}";
                                else
                                    respJson = "{\"ok\":true,\"kind\":\"hand_presets\",\"requestId\":\"" + EscapeJson(reqId) + "\",\"filePath\":\"" + EscapeJson(expFile) + "\",\"count\":" + expCount + ",\"meta\":" + (string.IsNullOrEmpty(expMeta) ? "{}" : expMeta) + "}";
                            }
                        }
                        finally { doneSignal.CloseSafe(); }
                    }
                    else if (method == "POST" && path == "/export/pose")
                    {
                        int idx = ParseQueryInt(query, "index", 0);
                        string modeParam = ParseQueryString(query, "mode", "current");
                        string folderParam = ParseQueryString(query, "folder", "");
                        int offsetParam = ParseQueryInt(query, "offset", 0);
                        int limitParam = ParseQueryInt(query, "limit", 30);
                        int groupParam = ParseQueryInt(query, "group", -1);
                        int catParam = ParseQueryInt(query, "category", -1);
                        int noParam = ParseQueryInt(query, "no", -1);
                        float timeParam = ParseQueryFloat(query, "time", 0f);
                        string reqId = NextBridgeRequestId("pose");
                        BridgeWaitHandle doneSignal = new BridgeWaitHandle();
                        try
                        {
                            string startErr = RunOnMainThreadSync(delegate()
                            {
                                return StartBridgePoseExport(idx, modeParam, folderParam, offsetParam, limitParam, groupParam, catParam, noParam, timeParam, doneSignal, reqId);
                            }, 10000);
                            if (!string.IsNullOrEmpty(startErr))
                            {
                                respJson = "{\"ok\":false,\"requestId\":\"" + EscapeJson(reqId) + "\",\"error\":\"" + EscapeJson(startErr) + "\"}";
                            }
                            else if (!doneSignal.WaitOne(180000))
                            {
                                SetBridgeState(false, "", "timeout", "", "pose export timeout", reqId);
                                respJson = "{\"ok\":false,\"requestId\":\"" + EscapeJson(reqId) + "\",\"error\":\"pose export timeout\"}";
                            }
                            else
                            {
                                string expErr, expDir, expFile, expMeta;
                                int expCount;
                                ReadBridgeExtendedResult(out expDir, out expErr, out expFile, out expCount, out expMeta);
                                if (!string.IsNullOrEmpty(expErr))
                                    respJson = "{\"ok\":false,\"requestId\":\"" + EscapeJson(reqId) + "\",\"error\":\"" + EscapeJson(expErr) + "\"}";
                                else
                                    respJson = "{\"ok\":true,\"kind\":\"pose_batch\",\"requestId\":\"" + EscapeJson(reqId) + "\",\"outDir\":\"" + EscapeJson(expDir) + "\",\"count\":" + expCount + ",\"files\":" + (string.IsNullOrEmpty(expMeta) ? "[]" : expMeta) + "}";
                            }
                        }
                        finally { doneSignal.CloseSafe(); }
                    }
                    else if (path == "/inspect/scene_tree")
                    {
                        respJson = RunOnMainThreadSync(BuildSceneTreeJson, 10000);
                    }
                    else if (path == "/inspect/prop")
                    {
                        int id = ParseQueryInt(query, "id", 0);
                        respJson = RunOnMainThreadSync(delegate() { return BuildInspectPropJson(id); }, 10000);
                    }
                    else if (path == "/inspect/camera")
                    {
                        respJson = RunOnMainThreadSync(BuildCameraJson, 8000);
                    }
                    else if (method == "POST" && path == "/export/camera")
                    {
                        respJson = RunOnMainThreadSync(delegate()
                        {
                            try
                            {
                                string camDir = Path.Combine(Path.Combine(_exportRootDir.Value, "_PoseLibrary"), "cameras");
                                Directory.CreateDirectory(camDir);
                                string fp = Path.Combine(camDir, DateTime.Now.ToString("yyyyMMdd_HHmmss", CultureInfo.InvariantCulture) + "_camera.json");
                                string cj = BuildCameraJson();
                                File.WriteAllText(fp, cj, new UTF8Encoding(false));
                                return "{\"ok\":true,\"filePath\":\"" + EscapeJson(fp) + "\",\"camera\":" + cj + "}";
                            }
                            catch (Exception ex) { return "{\"ok\":false,\"error\":\"" + EscapeJson(ex.Message) + "\"}"; }
                        }, 8000);
                    }
                    else if (path == "/inspect/layout")
                    {
                        respJson = RunOnMainThreadSync(BuildLayoutJson, 8000);
                    }
                    else if (method == "POST" && path == "/export/layout")
                    {
                        respJson = RunOnMainThreadSync(delegate()
                        {
                            try
                            {
                                string layDir = Path.Combine(Path.Combine(_exportRootDir.Value, "_PoseLibrary"), "layouts");
                                Directory.CreateDirectory(layDir);
                                string fp = Path.Combine(layDir, DateTime.Now.ToString("yyyyMMdd_HHmmss", CultureInfo.InvariantCulture) + "_layout.json");
                                string lj = BuildLayoutJson();
                                File.WriteAllText(fp, lj, new UTF8Encoding(false));
                                return "{\"ok\":true,\"filePath\":\"" + EscapeJson(fp) + "\",\"layout\":" + lj + "}";
                            }
                            catch (Exception ex) { return "{\"ok\":false,\"error\":\"" + EscapeJson(ex.Message) + "\"}"; }
                        }, 8000);
                    }
                    else if (path == "/animes/list")
                    {
                        int grpF = ParseQueryInt(query, "group", -1);
                        int catF = ParseQueryInt(query, "category", -1);
                        int limF = ParseQueryInt(query, "limit", 1000);
                        respJson = RunOnMainThreadSync(delegate() { return BuildAnimesListJson(grpF, catF, limF); }, 8000);
                    }
                    else if (method == "POST" && path == "/export/anime_clip")
                    {
                        int idx = ParseQueryInt(query, "index", 0);
                        int grp = ParseQueryInt(query, "group", -1);
                        int cat = ParseQueryInt(query, "category", -1);
                        int no = ParseQueryInt(query, "no", -1);
                        int fps = ParseQueryInt(query, "fps", 30);
                        int maxF = ParseQueryInt(query, "maxFrames", 600);
                        float sNorm = ParseQueryFloat(query, "startNorm", 0f);
                        float eNorm = ParseQueryFloat(query, "endNorm", 1f);
                        float spd = ParseQueryFloat(query, "speed", 0f);
                        int pat = ParseQueryInt(query, "pattern", -1);
                        float p1 = ParseQueryFloat(query, "param1", -999f);
                        float p2 = ParseQueryFloat(query, "param2", -999f);
                        string reqId = NextBridgeRequestId("anim");
                        BridgeWaitHandle doneSignal = new BridgeWaitHandle();
                        try
                        {
                            string startErr = RunOnMainThreadSync(delegate() { return StartBridgeAnimeClipExport(idx, grp, cat, no, fps, maxF, sNorm, eNorm, spd, pat, p1, p2, doneSignal, reqId); }, 10000);
                            if (!string.IsNullOrEmpty(startErr))
                                respJson = "{\"ok\":false,\"requestId\":\"" + EscapeJson(reqId) + "\",\"error\":\"" + EscapeJson(startErr) + "\"}";
                            else if (!doneSignal.WaitOne(300000))
                                respJson = "{\"ok\":false,\"requestId\":\"" + EscapeJson(reqId) + "\",\"error\":\"anime export timeout\"}";
                            else
                            {
                                string expErr, expDir, expFile, expMeta;
                                int expCount;
                                ReadBridgeExtendedResult(out expDir, out expErr, out expFile, out expCount, out expMeta);
                                if (!string.IsNullOrEmpty(expErr))
                                    respJson = "{\"ok\":false,\"requestId\":\"" + EscapeJson(reqId) + "\",\"error\":\"" + EscapeJson(expErr) + "\"}";
                                else
                                    respJson = "{\"ok\":true,\"kind\":\"anime_clip\",\"requestId\":\"" + EscapeJson(reqId) + "\",\"filePath\":\"" + EscapeJson(expFile) + "\",\"count\":" + expCount + ",\"meta\":" + (string.IsNullOrEmpty(expMeta) ? "{}" : expMeta) + "}";
                            }
                        }
                        finally { doneSignal.CloseSafe(); }
                    }
                    else if (path == "/inspect/render")
                    {
                        respJson = RunOnMainThreadSync(delegate() { return BuildRenderProfileJson("", null); }, 10000);
                    }
                    else if (method == "POST" && path == "/export/render_profile")
                    {
                        respJson = RunOnMainThreadSync(delegate()
                        {
                            try
                            {
                                string stamp = DateTime.Now.ToString("yyyyMMdd_HHmmss", CultureInfo.InvariantCulture);
                                string outDir = Path.Combine(Path.Combine(_exportRootDir.Value, "_RenderPresets"), stamp + "_render_profile");
                                Directory.CreateDirectory(Path.Combine(outDir, "textures"));
                                MaterialRegistry tmpReg = new MaterialRegistry { OutDir = outDir, ExportTextures = true };
                                string rpJson = BuildRenderProfileJson(outDir, tmpReg);
                                string fp = Path.Combine(outDir, "render_profile.json");
                                File.WriteAllText(fp, rpJson, new UTF8Encoding(false));
                                return "{\"ok\":true,\"outDir\":\"" + EscapeJson(outDir) + "\",\"filePath\":\"" + EscapeJson(fp) + "\"}";
                            }
                            catch (Exception ex)
                            {
                                return "{\"ok\":false,\"error\":\"" + EscapeJson(ex.Message) + "\"}";
                            }
                        }, 15000);
                    }
                    else if (path == "/inspect/character")
                    {
                        int idx = ParseQueryInt(query, "index", 0);
                        respJson = RunOnMainThreadSync(delegate() { return BuildInspectCharacterJson(idx); }, 10000);
                    }
                    else if (method == "POST" && path == "/pull/character")
                    {
                        int idx = ParseQueryInt(query, "index", 0);
                        string slotsParam = ParseQueryString(query, "slots", "current");
                        string reqId = NextBridgeRequestId("char");
                        BridgeWaitHandle doneSignal = new BridgeWaitHandle();
                        try
                        {
                            string startErr = RunOnMainThreadSync(delegate() { return StartBridgeCharacterExport(idx, slotsParam, doneSignal, reqId); }, 30000);
                            if (!string.IsNullOrEmpty(startErr))
                            {
                                respJson = "{\"ok\":false,\"requestId\":\"" + EscapeJson(reqId) + "\",\"error\":\"" + EscapeJson(startErr) + "\"}";
                            }
                            else if (!doneSignal.WaitOne(600000))
                            {
                                SetBridgeState(false, "", "timeout", "", "character export timeout", reqId);
                                respJson = "{\"ok\":false,\"requestId\":\"" + EscapeJson(reqId) + "\",\"error\":\"character export timeout\"}";
                            }
                            else
                            {
                                string expErr;
                                string expDir;
                                ReadBridgeResult(out expDir, out expErr);
                                if (!string.IsNullOrEmpty(expErr))
                                {
                                    respJson = "{\"ok\":false,\"requestId\":\"" + EscapeJson(reqId) + "\",\"error\":\"" + EscapeJson(expErr) + "\"}";
                                }
                                else
                                {
                                    string mp = Path.Combine(expDir, "kk_maya_manifest.json");
                                    respJson = "{\"ok\":true,\"kind\":\"character\",\"requestId\":\"" + EscapeJson(reqId) + "\",\"exportDir\":\"" + EscapeJson(expDir) + "\",\"manifestPath\":\"" + EscapeJson(mp) + "\"}";
                                }
                            }
                        }
                        finally
                        {
                            doneSignal.CloseSafe();
                        }
                    }
                    else if (method == "POST" && path == "/pull/prop")
                    {
                        int id = ParseQueryInt(query, "id", 0);
                        string incRaw = ParseQueryString(query, "includeInactive", "");
                        bool includeInactive = (_exportInactiveVariants != null) ? _exportInactiveVariants.Value : true;
                        if (incRaw == "0" || string.Equals(incRaw, "false", StringComparison.OrdinalIgnoreCase)) includeInactive = false;
                        else if (incRaw == "1" || string.Equals(incRaw, "true", StringComparison.OrdinalIgnoreCase)) includeInactive = true;
                        string reqId = NextBridgeRequestId("prop");
                        BridgeWaitHandle doneSignal = new BridgeWaitHandle();
                        try
                        {
                            string startErr = RunOnMainThreadSync(delegate() { return StartBridgePropExport(id, doneSignal, reqId, includeInactive); }, 30000);
                            if (!string.IsNullOrEmpty(startErr))
                            {
                                respJson = "{\"ok\":false,\"requestId\":\"" + EscapeJson(reqId) + "\",\"error\":\"" + EscapeJson(startErr) + "\"}";
                            }
                            else if (!doneSignal.WaitOne(600000))
                            {
                                SetBridgeState(false, "", "timeout", "", "prop export timeout", reqId);
                                respJson = "{\"ok\":false,\"requestId\":\"" + EscapeJson(reqId) + "\",\"error\":\"prop export timeout\"}";
                            }
                            else
                            {
                                string expErr;
                                string expDir;
                                ReadBridgeResult(out expDir, out expErr);
                                if (!string.IsNullOrEmpty(expErr))
                                {
                                    respJson = "{\"ok\":false,\"requestId\":\"" + EscapeJson(reqId) + "\",\"error\":\"" + EscapeJson(expErr) + "\"}";
                                }
                                else
                                {
                                    string mp = Path.Combine(expDir, "kk_maya_manifest.json");
                                    respJson = "{\"ok\":true,\"kind\":\"prop\",\"requestId\":\"" + EscapeJson(reqId) + "\",\"exportDir\":\"" + EscapeJson(expDir) + "\",\"manifestPath\":\"" + EscapeJson(mp) + "\",\"includeInactive\":" + (includeInactive ? "true" : "false") + "}";
                                }
                            }
                        }
                        finally
                        {
                            doneSignal.CloseSafe();
                        }
                    }
                    else
                    {
                        statusCode = 404;
                    }

                    string reason = statusCode == 404 ? "Not Found" : "OK";
                    byte[] body = Encoding.UTF8.GetBytes(respJson);
                    string header = "HTTP/1.1 " + statusCode + " " + reason + "\r\n"
                        + "Content-Type: application/json; charset=utf-8\r\n"
                        + "Content-Length: " + body.Length + "\r\n"
                        + "Connection: close\r\n\r\n";
                    byte[] hBytes = Encoding.UTF8.GetBytes(header);
                    stream.Write(hBytes, 0, hBytes.Length);
                    stream.Write(body, 0, body.Length);
                }
            }
            catch (Exception ex)
            {
                try
                {
                    if (client != null && client.Connected)
                    {
                        byte[] errBody = Encoding.UTF8.GetBytes("{\"ok\":false,\"error\":\"" + EscapeJson(ex.Message) + "\"}");
                        string errHdr = "HTTP/1.1 500 Internal Server Error\r\nContent-Type: application/json; charset=utf-8\r\nContent-Length: " + errBody.Length + "\r\nConnection: close\r\n\r\n";
                        byte[] eh = Encoding.UTF8.GetBytes(errHdr);
                        NetworkStream ns = client.GetStream();
                        ns.Write(eh, 0, eh.Length);
                        ns.Write(errBody, 0, errBody.Length);
                    }
                }
                catch { }
            }
        }

        private string NextBridgeRequestId(string kind)
        {
            lock (_bridgeStateLock)
            {
                _bridgeRequestSeq++;
                return kind + "_" + _bridgeRequestSeq.ToString(CultureInfo.InvariantCulture);
            }
        }

        private void SetBridgeState(bool hasDir, string dir, string phase, string activeTask, string err, string reqId)
        {
            lock (_bridgeStateLock)
            {
                if (hasDir) _lastBridgeExportDir = dir ?? "";
                _bridgePhase = phase ?? "idle";
                _bridgeActiveTask = activeTask ?? "";
                _lastBridgeExportError = err ?? "";
                if (!string.IsNullOrEmpty(reqId)) _bridgeActiveRequestId = reqId;
            }
        }

        private void ReadBridgeResult(out string dir, out string err)
        {
            lock (_bridgeStateLock)
            {
                dir = _lastBridgeExportDir ?? "";
                err = _lastBridgeExportError ?? "";
            }
        }

        private void SetBridgeExtendedResult(string dir, string filePath, int count, string metaJson, string err, string reqId)
        {
            lock (_bridgeStateLock)
            {
                if (!string.IsNullOrEmpty(dir)) _lastBridgeExportDir = dir;
                _lastBridgeExportFile = filePath ?? "";
                _lastBridgeExportCount = count;
                _lastBridgeExportMetaJson = metaJson ?? "";
                _lastBridgeExportError = err ?? "";
                _bridgePhase = string.IsNullOrEmpty(err) ? "done" : "error";
                _bridgeActiveTask = "";
                if (!string.IsNullOrEmpty(reqId)) _bridgeActiveRequestId = reqId;
            }
        }

        private void ReadBridgeExtendedResult(out string dir, out string err, out string filePath, out int count, out string metaJson)
        {
            lock (_bridgeStateLock)
            {
                dir = _lastBridgeExportDir ?? "";
                err = _lastBridgeExportError ?? "";
                filePath = _lastBridgeExportFile ?? "";
                count = _lastBridgeExportCount;
                metaJson = _lastBridgeExportMetaJson ?? "";
            }
        }

        private static float ParseQueryFloat(string query, string key, float defVal)
        {
            string raw = ParseQueryString(query, key, "");
            if (string.IsNullOrEmpty(raw)) return defVal;
            float v;
            if (float.TryParse(raw, NumberStyles.Float, CultureInfo.InvariantCulture, out v)) return v;
            return defVal;
        }

        private string BuildBridgeStatusJson()
        {
            string activeTask, phase, lastDir, lastErr, reqId;
            lock (_bridgeStateLock)
            {
                activeTask = _bridgeActiveTask ?? "";
                phase = _bridgePhase ?? "idle";
                lastDir = _lastBridgeExportDir ?? "";
                lastErr = _lastBridgeExportError ?? "";
                reqId = _bridgeActiveRequestId ?? "";
            }
            int port = _bridgePort != null ? _bridgePort.Value : 17890;
            bool expInactive = _exportInactiveVariants != null ? _exportInactiveVariants.Value : true;
            return string.Format(
                CultureInfo.InvariantCulture,
                "{{\"ok\":true,\"plugin\":\"{0}\",\"version\":\"{1}\",\"schemaVersion\":\"5.0.0\",\"bridgeVersion\":4,\"port\":{2},\"busy\":{3},\"batchRunning\":{11},\"requestId\":\"{4}\",\"activeTask\":\"{5}\",\"phase\":\"{6}\",\"statusMsg\":\"{7}\",\"lastExportDir\":\"{8}\",\"lastError\":\"{9}\",\"exportInactiveVariants\":{10}}}",
                EscapeJson(PluginName),
                EscapeJson(Version),
                port,
                IsExporterBusy() ? "true" : "false",
                EscapeJson(reqId),
                EscapeJson(activeTask),
                EscapeJson(phase),
                EscapeJson(_statusMsg),
                EscapeJson(lastDir),
                EscapeJson(lastErr),
                expInactive ? "true" : "false",
                (_batchRunning || _sceneBatchRunning) ? "true" : "false"
            );
        }

        private T RunOnMainThreadSync<T>(Func<T> fn, int timeoutMs)
        {
            T result = default(T);
            Exception captured = null;
            BridgeWaitHandle wait = new BridgeWaitHandle();
            try
            {
                lock (_bridgeLock)
                {
                    _bridgeQueue.Enqueue(delegate()
                    {
                        try { result = fn(); }
                        catch (Exception ex) { captured = ex; }
                        finally { wait.Signal(); }
                    });
                }
                if (!wait.WaitOne(timeoutMs))
                    throw new TimeoutException("MainThread timeout");
            }
            finally
            {
                wait.CloseSafe();
            }
            if (captured != null) throw captured;
            return result;
        }

        private class BridgeWaitHandle
        {
            private readonly ManualResetEvent _ev = new ManualResetEvent(false);
            private readonly object _lk = new object();
            private bool _disposed = false;

            public bool WaitOne(int ms)
            {
                return _ev.WaitOne(ms);
            }

            public void Signal()
            {
                lock (_lk)
                {
                    if (!_disposed) { try { _ev.Set(); } catch { } }
                }
            }

            public void CloseSafe()
            {
                lock (_lk)
                {
                    if (!_disposed) { _disposed = true; try { _ev.Close(); } catch { } }
                }
            }
        }

        private static string ParseQueryString(string query, string key, string defVal)
        {
            if (string.IsNullOrEmpty(query)) return defVal;
            string[] pairs = query.Split('&');
            for (int i = 0; i < pairs.Length; i++)
            {
                int eq = pairs[i].IndexOf('=');
                if (eq <= 0) continue;
                string k = pairs[i].Substring(0, eq);
                if (k == key)
                {
                    string v = pairs[i].Substring(eq + 1).Replace("+", "%20");
                    return Uri.UnescapeDataString(v);
                }
            }
            return defVal;
        }

        private static int ParseQueryInt(string query, string key, int defVal)
        {
            if (string.IsNullOrEmpty(query)) return defVal;
            string[] pairs = query.Split('&');
            for (int i = 0; i < pairs.Length; i++)
            {
                int eq = pairs[i].IndexOf('=');
                if (eq <= 0) continue;
                if (pairs[i].Substring(0, eq) == key)
                {
                    int v;
                    if (int.TryParse(pairs[i].Substring(eq + 1), out v)) return v;
                }
            }
            return defVal;
        }

        private class StudioPropEntry
        {
            public int InstanceId;
            public int DicKey = -1;
            public int ParentDicKey = -1;
            public string Kind = "item"; // "item", "folder", "scene_obj"
            public string Name = "";
            public string DisplayName = "";
            public GameObject RootGo;
            public bool Visible = true;
            public bool IsStudio = false;
            public int ItemGroup = -1;
            public int ItemCategory = -1;
            public int ItemNo = -1;
            public bool IsFK = false;
            public bool EnableFK = false;
            public bool IsDynamicBone = false;
            public bool EnableDynamicBone = false;
            public bool IsChangeColor = false;
            public bool UsePattern = false;
            public bool CheckAlpha = false;
            public float Alpha = 1f;
            public bool CheckEmission = false;
            public Color EmissionColor = Color.black;
            public float EmissionPower = 0f;
            public List<Color> Colors = new List<Color>();
            public List<string> FkBoneNames = new List<string>();
            public HashSet<int> FkBoneIds = new HashSet<int>();
            public string ParentKind = "none"; // "none", "char", "item", "folder"
            public string ParentName = "";
            public string ParentBoneName = "";
        }

        private static IDictionary GetStudioDicObjectCtrl()
        {
            try
            {
                Type studioType = Type.GetType("Studio.Studio, Assembly-CSharp");
                if (studioType == null) return null;
                MethodInfo isInstMi = studioType.GetMethod("IsInstance", BindingFlags.Public | BindingFlags.Static | BindingFlags.FlattenHierarchy);
                if (isInstMi != null)
                {
                    object ok = isInstMi.Invoke(null, null);
                    if (ok is bool && !((bool)ok)) return null;
                }
                PropertyInfo instProp = studioType.GetProperty("Instance", BindingFlags.Public | BindingFlags.Static | BindingFlags.FlattenHierarchy);
                object studioInst = instProp != null ? instProp.GetValue(null, null) : null;
                if (studioInst == null) return null;
                FieldInfo dicField = studioType.GetField("dicObjectCtrl", BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance);
                return dicField != null ? (dicField.GetValue(studioInst) as IDictionary) : null;
            }
            catch
            {
                return null;
            }
        }

        private static string GetOciDisplayName(object oci, GameObject fallbackGo)
        {
            try
            {
                object tno = GetMemberValue(oci.GetType(), oci, "treeNodeObject");
                if (tno != null)
                {
                    string tn = GetMemberValue(tno.GetType(), tno, "textName") as string;
                    if (!string.IsNullOrEmpty(tn)) return tn;
                }
                string fn = GetMemberValue(oci.GetType(), oci, "name") as string;
                if (!string.IsNullOrEmpty(fn)) return fn;
            }
            catch { }
            return fallbackGo != null ? fallbackGo.name : "Object";
        }

        private static bool GetOciVisible(object oci, GameObject go)
        {
            try
            {
                object visObj = GetMemberValue(oci.GetType(), oci, "visible");
                if (visObj is bool) return (bool)visObj;
                object tno = GetMemberValue(oci.GetType(), oci, "treeNodeObject");
                if (tno != null)
                {
                    object tv = GetMemberValue(tno.GetType(), tno, "visible");
                    if (tv is bool) return (bool)tv;
                }
            }
            catch { }
            return go != null && go.activeInHierarchy;
        }

        private static bool GetBoolMember(Type t, object obj, string name, bool defVal)
        {
            object v = GetMemberValue(t, obj, name);
            return (v is bool) ? (bool)v : defVal;
        }

        private static int GetIntMember(Type t, object obj, string name, int defVal)
        {
            object v = GetMemberValue(t, obj, name);
            return (v is int) ? (int)v : defVal;
        }

        private static float GetFloatMember(Type t, object obj, string name, float defVal)
        {
            object v = GetMemberValue(t, obj, name);
            return (v is float) ? (float)v : defVal;
        }

        private List<StudioPropEntry> CollectStudioPropEntries()
        {
            List<StudioPropEntry> list = new List<StudioPropEntry>();
            IDictionary dic = GetStudioDicObjectCtrl();
            if (dic != null && dic.Count > 0)
            {
                Dictionary<object, int> ociToKey = new Dictionary<object, int>();
                foreach (DictionaryEntry de in dic)
                {
                    if (de.Value != null && de.Key is int)
                        ociToKey[de.Value] = (int)de.Key;
                }

                HashSet<int> seenIds = new HashSet<int>();
                foreach (DictionaryEntry de in dic)
                {
                    object oci = de.Value;
                    if (oci == null) continue;
                    int dicKey = (de.Key is int) ? (int)de.Key : -1;
                    Type oType = oci.GetType();
                    string tName = oType.Name;
                    bool isItem = tName.Contains("OCIItem");
                    bool isFolder = tName.Contains("OCIFolder");
                    if (!isItem && !isFolder) continue;

                    GameObject go = GetMemberValue(oType, oci, "objectItem") as GameObject;
                    if (go == null) continue;
                    // For folders, only expose folders that actually hold renderers under them
                    if (isFolder && go.GetComponentsInChildren<Renderer>(true).Length == 0) continue;

                    int gid = go.GetInstanceID();
                    if (seenIds.Contains(gid)) continue;
                    seenIds.Add(gid);

                    StudioPropEntry e = new StudioPropEntry();
                    e.InstanceId = gid;
                    e.DicKey = dicKey;
                    e.Kind = isItem ? "item" : "folder";
                    e.Name = go.name;
                    e.DisplayName = GetOciDisplayName(oci, go);
                    e.RootGo = go;
                    e.Visible = GetOciVisible(oci, go);
                    e.IsStudio = true;

                    // Parent hierarchy (character / bone / folder / item)
                    object parOci = GetMemberValue(oType, oci, "parentInfo");
                    if (parOci != null)
                    {
                        int pk;
                        if (ociToKey.TryGetValue(parOci, out pk)) e.ParentDicKey = pk;
                        Type pType = parOci.GetType();
                        if (pType.Name.Contains("OCIChar"))
                        {
                            e.ParentKind = "char";
                            ChaControl pCha = GetMemberValue(pType, parOci, "charInfo") as ChaControl;
                            e.ParentName = pCha != null ? GetCharacterName(pCha) : GetOciDisplayName(parOci, null);
                            e.ParentBoneName = FindNearestAttachSlotName(go.transform);
                        }
                        else if (pType.Name.Contains("OCIItem"))
                        {
                            e.ParentKind = "item";
                            GameObject pGo = GetMemberValue(pType, parOci, "objectItem") as GameObject;
                            e.ParentName = GetOciDisplayName(parOci, pGo);
                            e.ParentBoneName = go.transform.parent != null ? go.transform.parent.name : "";
                        }
                        else if (pType.Name.Contains("OCIFolder"))
                        {
                            e.ParentKind = "folder";
                            GameObject pGo = GetMemberValue(pType, parOci, "objectItem") as GameObject;
                            e.ParentName = GetOciDisplayName(parOci, pGo);
                        }
                    }
                    else if (go.transform.parent != null)
                    {
                        e.ParentBoneName = FindNearestAttachSlotName(go.transform);
                    }

                    if (isItem)
                    {
                        e.IsFK = GetBoolMember(oType, oci, "isFK", false);
                        e.IsDynamicBone = GetBoolMember(oType, oci, "isDynamicBone", false);
                        e.IsChangeColor = GetBoolMember(oType, oci, "isChangeColor", false);
                        e.UsePattern = GetBoolMember(oType, oci, "usePattern", false);
                        e.CheckAlpha = GetBoolMember(oType, oci, "checkAlpha", false);
                        e.CheckEmission = GetBoolMember(oType, oci, "checkEmission", false);

                        object itemInfo = GetMemberValue(oType, oci, "itemInfo");
                        if (itemInfo != null)
                        {
                            Type iiType = itemInfo.GetType();
                            e.ItemGroup = GetIntMember(iiType, itemInfo, "group", -1);
                            e.ItemCategory = GetIntMember(iiType, itemInfo, "category", -1);
                            e.ItemNo = GetIntMember(iiType, itemInfo, "no", -1);
                            e.EnableFK = GetBoolMember(iiType, itemInfo, "enableFK", false);
                            e.EnableDynamicBone = GetBoolMember(iiType, itemInfo, "enableDynamicBone", false);
                            e.Alpha = GetFloatMember(iiType, itemInfo, "alpha", 1f);
                            e.EmissionPower = GetFloatMember(iiType, itemInfo, "emissionPower", 0f);
                            object emColObj = GetMemberValue(iiType, itemInfo, "emissionColor");
                            if (emColObj is Color) e.EmissionColor = (Color)emColObj;
                            Color[] cols = GetMemberValue(iiType, itemInfo, "color") as Color[];
                            if (cols != null)
                            {
                                for (int ci = 0; ci < cols.Length; ci++) e.Colors.Add(cols[ci]);
                            }
                        }

                        IList boneList = GetMemberValue(oType, oci, "listBones") as IList;
                        if (boneList != null)
                        {
                            for (int bi = 0; bi < boneList.Count; bi++)
                            {
                                object boneInfo = boneList[bi];
                                if (boneInfo == null) continue;
                                GameObject bGo = GetMemberValue(boneInfo.GetType(), boneInfo, "gameObject") as GameObject;
                                if (bGo != null)
                                {
                                    e.FkBoneNames.Add(bGo.name);
                                    e.FkBoneIds.Add(bGo.transform.GetInstanceID());
                                }
                            }
                        }
                    }

                    list.Add(e);
                }
                if (list.Count > 0) return list;
            }

            // Fallback: non-Studio top-level scene objects
            try
            {
                GameObject[] all = UnityEngine.Object.FindObjectsOfType<GameObject>();
                for (int i = 0; i < all.Length; i++)
                {
                    GameObject go = all[i];
                    if (go == null || !go.activeInHierarchy) continue;
                    if (go.transform.parent != null) continue;
                    if (go.GetComponentInChildren<ChaControl>() != null) continue;
                    if (go.GetComponentInChildren<Camera>() != null || go.GetComponentInChildren<Light>() != null) continue;
                    if (go.GetComponentInChildren<Canvas>() != null) continue;
                    string n = go.name;
                    string nLow = n.ToLowerInvariant();
                    if (n.StartsWith("Main Camera") || n.StartsWith("Directional") || n.StartsWith("BepInEx")
                        || n.Contains("EventSystem") || n.Contains("Manager") || n.Contains("Stage")
                        || n.Contains("Map") || n.Contains("BackGround") || n.Contains("Sky")
                        || n.StartsWith("chaF") || n.StartsWith("chaM")
                        || nLow.Contains("floor bar indicator") || nLow.Contains("gizmo")
                        || nLow.Contains("indicator") || nLow.Contains("guideobject")
                        || nLow.Contains("dragdrop") || nLow.EndsWith("_axis"))
                        continue;
                    Renderer firstR = go.GetComponent<Renderer>();
                    if (firstR != null && firstR.sharedMaterial != null && firstR.sharedMaterial.shader != null)
                    {
                        string fsn = firstR.sharedMaterial.shader.name.ToLowerInvariant();
                        if (fsn.Contains("flatcolortransparent") || fsn.Contains("gizmo")) continue;
                    }
                    if (go.GetComponentInChildren<SkinnedMeshRenderer>() != null || go.GetComponentInChildren<MeshRenderer>() != null)
                    {
                        StudioPropEntry e = new StudioPropEntry();
                        e.InstanceId = go.GetInstanceID();
                        e.Kind = "scene_obj";
                        e.Name = go.name;
                        e.DisplayName = go.name;
                        e.RootGo = go;
                        e.Visible = go.activeInHierarchy;
                        e.IsStudio = false;
                        list.Add(e);
                    }
                }
            }
            catch { }
            return list;
        }

        private List<GameObject> FindSceneProps()
        {
            List<StudioPropEntry> entries = CollectStudioPropEntries();
            List<GameObject> list = new List<GameObject>();
            for (int i = 0; i < entries.Count; i++)
            {
                if (entries[i].RootGo != null) list.Add(entries[i].RootGo);
            }
            return list;
        }

        private static string FormatColorArrayJson(Color c)
        {
            return string.Format(CultureInfo.InvariantCulture, "[{0:F4},{1:F4},{2:F4},{3:F4}]", c.r, c.g, c.b, c.a);
        }

        private static string FormatVec3Json(Vector3 v)
        {
            return string.Format(CultureInfo.InvariantCulture, "[{0:R},{1:R},{2:R}]", SafeFloat(v.x), SafeFloat(v.y), SafeFloat(v.z));
        }

        private static string FormatQuatJson(Quaternion q)
        {
            return string.Format(CultureInfo.InvariantCulture, "[{0:R},{1:R},{2:R},{3:R}]", SafeFloat(q.x), SafeFloat(q.y), SafeFloat(q.z), SafeFloat(q.w, 1.0f));
        }

        private string BuildSceneJson()
        {
            RefreshActiveCharacter();
            StringBuilder sb = new StringBuilder();
            sb.Append("{\"ok\":true,\"bridgeVersion\":4,\"characters\":[");
            for (int i = 0; i < _sceneCharas.Count; i++)
            {
                ChaControl c = _sceneCharas[i];
                if (c == null) continue;
                if (i > 0) sb.Append(",");
                string cname = GetCharacterName(c);
                int curSlot = c.fileStatus != null ? c.fileStatus.coordinateType : 0;
                int slotCount = (c.chaFile != null && c.chaFile.coordinate != null) ? c.chaFile.coordinate.Length : 7;
                int accCnt = CollectAllAccessories(c).Count;
                sb.Append("{\"index\":").Append(i)
                  .Append(",\"name\":\"").Append(EscapeJson(cname)).Append("\"")
                  .Append(",\"sex\":").Append(c.sex)
                  .Append(",\"slotIndex\":").Append(curSlot)
                  .Append(",\"slotCount\":").Append(slotCount)
                  .Append(",\"accessoryCount\":").Append(accCnt)
                  .Append(",\"isStudio\":").Append(GetStudioDicObjectCtrl() != null ? "true" : "false").Append("}");
            }
            sb.Append("],\"props\":[");
            List<StudioPropEntry> props = CollectStudioPropEntries();
            for (int i = 0; i < props.Count; i++)
            {
                StudioPropEntry p = props[i];
                if (p.RootGo == null) continue;
                if (i > 0) sb.Append(",");
                Transform tr = p.RootGo.transform;
                sb.Append("{\"id\":").Append(p.InstanceId)
                  .Append(",\"dicKey\":").Append(p.DicKey)
                  .Append(",\"name\":\"").Append(EscapeJson(p.Name)).Append("\"")
                  .Append(",\"displayName\":\"").Append(EscapeJson(p.DisplayName)).Append("\"")
                  .Append(",\"kind\":\"").Append(EscapeJson(p.Kind)).Append("\"")
                  .Append(",\"visible\":").Append(p.Visible ? "true" : "false")
                  .Append(",\"isStudio\":").Append(p.IsStudio ? "true" : "false")
                  .Append(",\"parentKind\":\"").Append(EscapeJson(p.ParentKind)).Append("\"")
                  .Append(",\"parentName\":\"").Append(EscapeJson(p.ParentName)).Append("\"")
                  .Append(",\"parentBoneName\":\"").Append(EscapeJson(p.ParentBoneName)).Append("\"")
                  .Append(",\"isFK\":").Append(p.IsFK ? "true" : "false")
                  .Append(",\"enableFK\":").Append(p.EnableFK ? "true" : "false")
                  .Append(",\"isDynamicBone\":").Append(p.IsDynamicBone ? "true" : "false")
                  .Append(",\"lossyScale\":").Append(FormatVec3Json(tr.lossyScale))
                  .Append(",\"studioWorldTransform\":").Append(FormatVec3Json(tr.position)).Append("}");
            }
            sb.Append("]}");
            return sb.ToString();
        }

        private string BuildSceneTreeJson()
        {
            IDictionary dic = GetStudioDicObjectCtrl();
            if (dic == null || dic.Count == 0)
            {
                return BuildSceneJson();
            }
            Dictionary<object, int> ociToKey = new Dictionary<object, int>();
            foreach (DictionaryEntry de in dic)
            {
                if (de.Value != null && de.Key is int) ociToKey[de.Value] = (int)de.Key;
            }
            StringBuilder sb = new StringBuilder();
            sb.Append("{\"ok\":true,\"isStudio\":true,\"nodes\":[");
            int written = 0;
            foreach (DictionaryEntry de in dic)
            {
                object oci = de.Value;
                if (oci == null) continue;
                int dicKey = (de.Key is int) ? (int)de.Key : -1;
                Type oType = oci.GetType();
                string tName = oType.Name;
                string kind = tName.Contains("OCIChar") ? "character"
                    : (tName.Contains("OCIItem") ? "item"
                    : (tName.Contains("OCIFolder") ? "folder" : tName));
                GameObject go = GetMemberValue(oType, oci, "objectItem") as GameObject;
                if (go == null && kind == "character")
                {
                    ChaControl cha = GetMemberValue(oType, oci, "charInfo") as ChaControl;
                    if (cha != null) go = cha.gameObject;
                }
                int parentKey = -1;
                object parOci = GetMemberValue(oType, oci, "parentInfo");
                if (parOci != null)
                {
                    int pk;
                    if (ociToKey.TryGetValue(parOci, out pk)) parentKey = pk;
                }
                if (written > 0) sb.Append(",");
                written++;
                sb.Append("{\"dicKey\":").Append(dicKey)
                  .Append(",\"parentKey\":").Append(parentKey)
                  .Append(",\"instanceId\":").Append(go != null ? go.GetInstanceID() : 0)
                  .Append(",\"kind\":\"").Append(EscapeJson(kind)).Append("\"")
                  .Append(",\"displayName\":\"").Append(EscapeJson(GetOciDisplayName(oci, go))).Append("\"")
                  .Append(",\"name\":\"").Append(EscapeJson(go != null ? go.name : "")).Append("\"")
                  .Append(",\"visible\":").Append(GetOciVisible(oci, go) ? "true" : "false")
                  .Append(",\"parentBoneName\":\"").Append(EscapeJson(go != null ? FindNearestAttachSlotName(go.transform) : "")).Append("\"")
                  .Append(",\"rendererCount\":").Append(go != null ? go.GetComponentsInChildren<Renderer>(true).Length : 0)
                  .Append("}");
            }
            sb.Append("]}");
            return sb.ToString();
        }

        private string BuildInspectMaterialJson(Material mat)
        {
            if (mat == null) return "null";
            StringBuilder sb = new StringBuilder();
            string sName = mat.shader != null ? mat.shader.name : "";
            string snLow = sName.ToLowerInvariant();
            int blendMode = mat.HasProperty("_Mode") ? (int)Mathf.Round(mat.GetFloat("_Mode")) : -1;
            int cullMode = mat.HasProperty("_Cull") ? (int)Mathf.Round(mat.GetFloat("_Cull")) : -1;
            bool isOpaqueShader = snLow.Contains("opaque") || snLow.Contains("main_skin") || snLow.Contains("main_hair") || snLow.Contains("toon_eyew");
            bool isTrans = !isOpaqueShader && (
                snLow.Contains("alpha") || snLow.Contains("glasses") || snLow.Contains("eyeline") ||
                snLow.Contains("eyelash") || snLow.Contains("toon_eye") || snLow.Contains("transparent") ||
                snLow.Contains("cutout") || snLow.Contains("fade") || blendMode >= 2 || mat.renderQueue >= 3000
            );
            sb.Append("{\"name\":\"").Append(EscapeJson(mat.name)).Append("\"")
              .Append(",\"shader\":\"").Append(EscapeJson(sName)).Append("\"")
              .Append(",\"renderQueue\":").Append(mat.renderQueue)
              .Append(",\"transparent\":").Append(isTrans ? "true" : "false")
              .Append(",\"doubleSided\":").Append(cullMode == 0 ? "true" : "false")
              .Append(",\"cull\":").Append(cullMode)
              .Append(",\"blendMode\":").Append(blendMode)
              .Append(",\"zWrite\":").Append(mat.HasProperty("_ZWrite") ? (int)Mathf.Round(mat.GetFloat("_ZWrite")) : -1)
              .Append(",\"cutoff\":").Append((mat.HasProperty("_Cutoff") ? mat.GetFloat("_Cutoff") : 0.5f).ToString("F3", CultureInfo.InvariantCulture))
              .Append(",\"metallic\":").Append(mat.HasProperty("_Metallic") ? Mathf.Clamp01(mat.GetFloat("_Metallic")).ToString("F3", CultureInfo.InvariantCulture) : "null")
              .Append(",\"smoothness\":").Append((mat.HasProperty("_Glossiness") || mat.HasProperty("_Smoothness")) ? Mathf.Clamp01(mat.HasProperty("_Glossiness") ? mat.GetFloat("_Glossiness") : mat.GetFloat("_Smoothness")).ToString("F3", CultureInfo.InvariantCulture) : "null")
              .Append(",\"emissionPower\":").Append((mat.HasProperty("_EmissionPower") ? mat.GetFloat("_EmissionPower") : 0f).ToString("F3", CultureInfo.InvariantCulture))
              .Append(",\"color\":").Append(FormatColorArrayJson(mat.HasProperty("_Color") ? mat.GetColor("_Color") : Color.white))
              .Append(",\"emissionColor\":").Append(FormatColorArrayJson(mat.HasProperty("_EmissionColor") ? mat.GetColor("_EmissionColor") : Color.black))
              .Append(",\"keywords\":[");
            string[] kws = mat.shaderKeywords != null ? mat.shaderKeywords : new string[0];
            int kwOut = 0;
            for (int i = 0; i < kws.Length; i++)
            {
                if (string.IsNullOrEmpty(kws[i])) continue;
                if (kwOut > 0) sb.Append(",");
                kwOut++;
                sb.Append("\"").Append(EscapeJson(kws[i])).Append("\"");
            }
            sb.Append("],\"kkShaderProps\":").Append(BuildKkShaderPropsJson(mat))
              .Append(",\"textures\":[");
            int txOut = 0;
            for (int i = 0; i < CommonTextureProps.Length; i++)
            {
                string prop = CommonTextureProps[i];
                if (!mat.HasProperty(prop)) continue;
                Texture tex = mat.GetTexture(prop);
                if (tex == null) continue;
                if (txOut > 0) sb.Append(",");
                txOut++;
                sb.Append("{\"slot\":\"").Append(EscapeJson(prop)).Append("\"")
                  .Append(",\"name\":\"").Append(EscapeJson(tex.name ?? "")).Append("\"")
                  .Append(",\"width\":").Append(tex.width)
                  .Append(",\"height\":").Append(tex.height)
                  .Append(",\"isRT\":").Append((tex is RenderTexture) ? "true" : "false")
                  .Append(",\"linear\":").Append(IsLinearDataTextureProp(prop) ? "true" : "false")
                  .Append(",\"wrap\":\"").Append(EscapeJson(tex.wrapMode.ToString())).Append("\"")
                  .Append(",\"filter\":\"").Append(EscapeJson(tex.filterMode.ToString())).Append("\"")
                  .Append(",\"uvHint\":\"").Append(EscapeJson(GetUvHintForTextureProp(prop))).Append("\"")
                  .Append(",\"channelPacking\":\"").Append(EscapeJson(GetChannelPackingHint(prop))).Append("\"}");
            }
            sb.Append("]}");
            return sb.ToString();
        }

        private string BuildInspectRenderersJson(GameObject rootGo, int maxMaterials)
        {
            StringBuilder sb = new StringBuilder();
            sb.Append("[");
            if (rootGo != null)
            {
                Renderer[] rends = rootGo.GetComponentsInChildren<Renderer>(true);
                int rOut = 0;
                for (int i = 0; i < rends.Length; i++)
                {
                    Renderer r = rends[i];
                    if (r == null) continue;
                    if (rOut > 0) sb.Append(",");
                    rOut++;
                    SkinnedMeshRenderer smr = r as SkinnedMeshRenderer;
                    MeshFilter mf = r.GetComponent<MeshFilter>();
                    Mesh src = smr != null ? smr.sharedMesh : (mf != null ? mf.sharedMesh : null);
                    int vCnt = src != null ? src.vertexCount : 0;
                    int bsCnt = src != null ? src.blendShapeCount : 0;
                    int bCnt = (smr != null && smr.bones != null) ? smr.bones.Length : 0;
                    sb.Append("{\"name\":\"").Append(EscapeJson(r.gameObject.name)).Append("\"")
                      .Append(",\"type\":\"").Append(smr != null ? "SkinnedMeshRenderer" : r.GetType().Name).Append("\"")
                      .Append(",\"active\":").Append((r.enabled && r.gameObject.activeInHierarchy) ? "true" : "false")
                      .Append(",\"skipped\":").Append(ShouldSkipRenderer(r) ? "true" : "false")
                      .Append(",\"vertices\":").Append(vCnt)
                      .Append(",\"bones\":").Append(bCnt)
                      .Append(",\"blendShapeCount\":").Append(bsCnt)
                      .Append(",\"shadowCasting\":\"").Append(EscapeJson(r.shadowCastingMode.ToString())).Append("\"")
                      .Append(",\"receiveShadows\":").Append(r.receiveShadows ? "true" : "false")
                      .Append(",\"parent\":\"").Append(EscapeJson(r.transform.parent != null ? r.transform.parent.name : "")).Append("\"")
                      .Append(",\"blendShapes\":[");
                    if (src != null && bsCnt > 0)
                    {
                        int lim = bsCnt > 40 ? 40 : bsCnt;
                        for (int b = 0; b < lim; b++)
                        {
                            if (b > 0) sb.Append(",");
                            sb.Append("\"").Append(EscapeJson(src.GetBlendShapeName(b))).Append("\"");
                        }
                    }
                    sb.Append("],\"materials\":[");
                    Material[] mats = r.sharedMaterials;
                    if (mats != null)
                    {
                        int mLim = mats.Length > maxMaterials ? maxMaterials : mats.Length;
                        for (int m = 0; m < mLim; m++)
                        {
                            if (m > 0) sb.Append(",");
                            sb.Append(BuildInspectMaterialJson(mats[m]));
                        }
                    }
                    sb.Append("]}");
                }
            }
            sb.Append("]");
            return sb.ToString();
        }

        private string BuildInspectPropJson(int instanceId)
        {
            List<StudioPropEntry> props = CollectStudioPropEntries();
            StudioPropEntry target = null;
            for (int i = 0; i < props.Count; i++)
            {
                if (props[i].InstanceId == instanceId || (instanceId == 0 && i == 0))
                {
                    target = props[i];
                    break;
                }
            }
            if (target == null || target.RootGo == null)
                return "{\"ok\":false,\"error\":\"prop not found\"}";

            GameObject go = target.RootGo;
            Transform tr = go.transform;
            int dynCount = go.GetComponentsInChildren<DynamicBone>(true).Length
                + go.GetComponentsInChildren<DynamicBone_Ver01>(true).Length
                + go.GetComponentsInChildren<DynamicBone_Ver02>(true).Length;
            int totalTransforms = go.GetComponentsInChildren<Transform>(true).Length;

            StringBuilder sb = new StringBuilder();
            sb.Append("{\"ok\":true,\"id\":").Append(target.InstanceId)
              .Append(",\"dicKey\":").Append(target.DicKey)
              .Append(",\"parentDicKey\":").Append(target.ParentDicKey)
              .Append(",\"name\":\"").Append(EscapeJson(target.Name)).Append("\"")
              .Append(",\"displayName\":\"").Append(EscapeJson(target.DisplayName)).Append("\"")
              .Append(",\"kind\":\"").Append(EscapeJson(target.Kind)).Append("\"")
              .Append(",\"isStudio\":").Append(target.IsStudio ? "true" : "false")
              .Append(",\"visible\":").Append(target.Visible ? "true" : "false")
              .Append(",\"itemGroup\":").Append(target.ItemGroup)
              .Append(",\"itemCategory\":").Append(target.ItemCategory)
              .Append(",\"itemNo\":").Append(target.ItemNo)
              .Append(",\"parentKind\":\"").Append(EscapeJson(target.ParentKind)).Append("\"")
              .Append(",\"parentName\":\"").Append(EscapeJson(target.ParentName)).Append("\"")
              .Append(",\"parentBoneName\":\"").Append(EscapeJson(target.ParentBoneName)).Append("\"")
              .Append(",\"isFK\":").Append(target.IsFK ? "true" : "false")
              .Append(",\"enableFK\":").Append(target.EnableFK ? "true" : "false")
              .Append(",\"isDynamicBone\":").Append(target.IsDynamicBone ? "true" : "false")
              .Append(",\"enableDynamicBone\":").Append(target.EnableDynamicBone ? "true" : "false")
              .Append(",\"isChangeColor\":").Append(target.IsChangeColor ? "true" : "false")
              .Append(",\"usePattern\":").Append(target.UsePattern ? "true" : "false")
              .Append(",\"checkAlpha\":").Append(target.CheckAlpha ? "true" : "false")
              .Append(",\"alpha\":").Append(target.Alpha.ToString("F4", CultureInfo.InvariantCulture))
              .Append(",\"checkEmission\":").Append(target.CheckEmission ? "true" : "false")
              .Append(",\"emissionColor\":").Append(FormatColorArrayJson(target.EmissionColor))
              .Append(",\"emissionPower\":").Append(target.EmissionPower.ToString("F4", CultureInfo.InvariantCulture))
              .Append(",\"dynamicBoneComponents\":").Append(dynCount)
              .Append(",\"transformCount\":").Append(totalTransforms)
              .Append(",\"worldPos\":").Append(FormatVec3Json(tr.position))
              .Append(",\"worldRot\":").Append(FormatQuatJson(tr.rotation))
              .Append(",\"localScale\":").Append(FormatVec3Json(tr.localScale))
              .Append(",\"lossyScale\":").Append(FormatVec3Json(tr.lossyScale))
              .Append(",\"fkBoneNames\":[");
            for (int f = 0; f < target.FkBoneNames.Count; f++)
            {
                if (f > 0) sb.Append(",");
                sb.Append("\"").Append(EscapeJson(target.FkBoneNames[f])).Append("\"");
            }
            sb.Append("],\"colors\":[");
            for (int c = 0; c < target.Colors.Count; c++)
            {
                if (c > 0) sb.Append(",");
                sb.Append(FormatColorArrayJson(target.Colors[c]));
            }
            sb.Append("],\"renderers\":").Append(BuildInspectRenderersJson(go, 12)).Append("}");
            return sb.ToString();
        }

        private string BuildInspectCharacterJson(int index)
        {
            RefreshActiveCharacter();
            if (_sceneCharas.Count == 0) return "{\"ok\":false,\"error\":\"no character in scene\"}";
            if (index < 0 || index >= _sceneCharas.Count) index = 0;
            ChaControl cha = _sceneCharas[index];
            int curSlot = cha.fileStatus != null ? cha.fileStatus.coordinateType : 0;
            int slotCount = (cha.chaFile != null && cha.chaFile.coordinate != null) ? cha.chaFile.coordinate.Length : 7;

            StringBuilder sb = new StringBuilder();
            sb.Append("{\"ok\":true,\"index\":").Append(index)
              .Append(",\"name\":\"").Append(EscapeJson(GetCharacterName(cha))).Append("\"")
              .Append(",\"sex\":").Append(cha.sex)
              .Append(",\"currentSlot\":").Append(curSlot)
              .Append(",\"slotCount\":").Append(slotCount)
              .Append(",\"clothesState\":[");
            if (cha.fileStatus != null && cha.fileStatus.clothesState != null)
            {
                for (int k = 0; k < cha.fileStatus.clothesState.Length; k++)
                {
                    if (k > 0) sb.Append(",");
                    sb.Append((int)cha.fileStatus.clothesState[k]);
                }
            }
            sb.Append("],\"slotNames\":[");
            for (int s = 0; s < slotCount; s++)
            {
                if (s > 0) sb.Append(",");
                sb.Append("\"").Append(EscapeJson(ResolveSlotName(cha, s))).Append("\"");
            }
            sb.Append("],\"accessories\":[");
            List<AccessoryEntry> accs = CollectAllAccessories(cha);
            for (int ai = 0; ai < accs.Count; ai++)
            {
                AccessoryEntry ae = accs[ai];
                GameObject ago = ae.RootGo;
                if (ai > 0) sb.Append(",");
                Transform atr = ago != null ? ago.transform : null;
                string parBone = (atr != null && atr.parent != null) ? atr.parent.name : "";
                string slotName = atr != null ? FindNearestAttachSlotName(atr) : "";
                AccessorySemanticInfo sem = ClassifyAccessorySemantics(ago, ae.Index, ae.DisplayName, slotName);
                sb.Append("{\"accIndex\":").Append(ae.Index)
                  .Append(",\"name\":\"").Append(EscapeJson(ae.DisplayName)).Append("\"")
                  .Append(",\"objectName\":\"").Append(EscapeJson(ago != null ? ago.name : "")).Append("\"")
                  .Append(",\"visible\":").Append(ae.Visible ? "true" : "false")
                  .Append(",\"parentBoneName\":\"").Append(EscapeJson(parBone)).Append("\"")
                  .Append(",\"attachSlotName\":\"").Append(EscapeJson(slotName)).Append("\"")
                  .Append(",\"semanticType\":\"").Append(EscapeJson(sem.SemanticType)).Append("\"")
                  .Append(",\"isHairLike\":").Append(sem.IsHairLike ? "true" : "false")
                  .Append(",\"confidence\":").Append(sem.Confidence.ToString("F2", CultureInfo.InvariantCulture))
                  .Append(",\"reasons\":[").Append(JoinQuotedStrings(sem.Reasons)).Append("]")
                  .Append(",\"hasHairShader\":").Append(sem.HasHairShader ? "true" : "false")
                  .Append(",\"hasOverlayPair\":").Append(sem.HasOverlayPair ? "true" : "false")
                  .Append(",\"hasDynamicBone\":").Append(sem.HasDynamicBone ? "true" : "false")
                  .Append(",\"renderers\":").Append(BuildInspectRenderersJson(ago, 6)).Append("}");
            }
            sb.Append("]}");
            return sb.ToString();
        }

        private string StartBridgeCharacterExport(int index, string slotsParam, BridgeWaitHandle doneSignal, string reqId)
        {
            if (IsExporterBusy()) return "exporter busy";
            RefreshActiveCharacter();
            if (_sceneCharas.Count == 0) return "no character in scene";
            if (index < 0 || index >= _sceneCharas.Count) index = 0;
            _selectedCharaIdx = index;
            _cachedChara = _sceneCharas[index];
            int slotCount = (_cachedChara.chaFile != null && _cachedChara.chaFile.coordinate != null) ? _cachedChara.chaFile.coordinate.Length : 7;
            List<int> slots = new List<int>();
            string sp = (slotsParam ?? "current").Trim().ToLowerInvariant();
            if (sp == "all")
            {
                for (int i = 0; i < slotCount; i++) slots.Add(i);
            }
            else if (sp == "current" || string.IsNullOrEmpty(sp))
            {
                slots.Add(_cachedChara.fileStatus != null ? _cachedChara.fileStatus.coordinateType : 0);
            }
            else
            {
                string[] parts = sp.Split(',');
                for (int i = 0; i < parts.Length; i++)
                {
                    int sv;
                    if (int.TryParse(parts[i].Trim(), out sv) && sv >= 0 && sv < slotCount && !slots.Contains(sv))
                        slots.Add(sv);
                }
                if (slots.Count == 0)
                    slots.Add(_cachedChara.fileStatus != null ? _cachedChara.fileStatus.coordinateType : 0);
            }
            SetBridgeState(false, "", "starting", "character:" + GetCharacterName(_cachedChara), "", reqId);
            StartCoroutine(ExportRoutineBridge(_cachedChara, slots, doneSignal, reqId));
            return "";
        }

        private IEnumerator ExportRoutineBridge(ChaControl cha, List<int> slots, BridgeWaitHandle doneSignal, string reqId)
        {
            string errMsg = "";
            try
            {
                SetBridgeState(false, "", "exporting", "character:" + GetCharacterName(cha), "", reqId);
                IEnumerator inner = ExportRoutine(cha, slots);
                while (true)
                {
                    bool hasNext = false;
                    object current = null;
                    try
                    {
                        hasNext = inner.MoveNext();
                        if (hasNext) current = inner.Current;
                    }
                    catch (Exception ex)
                    {
                        errMsg = ex.Message;
                        break;
                    }
                    if (!hasNext) break;
                    yield return current;
                }
                if (string.IsNullOrEmpty(errMsg)) errMsg = _lastBridgeExportError;
                SetBridgeState(string.IsNullOrEmpty(errMsg), _lastExportDir, string.IsNullOrEmpty(errMsg) ? "done" : "error", "", errMsg, reqId);
            }
            finally
            {
                _isExporting = false;
                if (doneSignal != null) doneSignal.Signal();
            }
        }

        private string StartBridgePropExport(int instanceId, BridgeWaitHandle doneSignal, string reqId, bool includeInactive)
        {
            if (IsExporterBusy()) return "exporter busy";
            List<StudioPropEntry> props = CollectStudioPropEntries();
            StudioPropEntry target = null;
            for (int i = 0; i < props.Count; i++)
            {
                if (props[i].InstanceId == instanceId) { target = props[i]; break; }
            }
            if (target == null && instanceId == 0 && props.Count > 0) target = props[0];
            if (target == null || target.RootGo == null) return "prop not found";
            string outDir = Path.Combine(_exportRootDir.Value, DateTime.Now.ToString("yyyyMMdd_HHmmss", CultureInfo.InvariantCulture) + "_Prop_" + SanitizeFileName(target.DisplayName));
            Directory.CreateDirectory(outDir);
            SetBridgeState(false, "", "starting", "prop:" + target.DisplayName, "", reqId);
            StartCoroutine(ExportPropRoutine(target.RootGo, outDir, doneSignal, target, includeInactive, reqId));
            return "";
        }

        private static string ClassifyPropBoneRole(
            Transform tr, HashSet<int> deformIds, HashSet<int> dynIds, HashSet<int> fkIds, HashSet<int> pivotIds)
        {
            int id = tr.GetInstanceID();
            if (deformIds.Contains(id)) return "deform";
            if (dynIds.Contains(id)) return "dyn";
            if (fkIds.Contains(id)) return "fk";
            if (pivotIds.Contains(id)) return "pivot";
            return "helper";
        }

        private IEnumerator ExportPropRoutine(
            GameObject propObj, string outDir, BridgeWaitHandle doneSignal,
            StudioPropEntry studioEntry, bool includeInactive, string reqId)
        {
            _isExporting = true;
            SetBridgeState(false, "", "exporting", "prop:" + (studioEntry != null ? studioEntry.DisplayName : propObj.name), "", reqId);
            yield return null;
            try
            {
                Directory.CreateDirectory(outDir);
                Directory.CreateDirectory(Path.Combine(outDir, "meshes"));
                Directory.CreateDirectory(Path.Combine(outDir, "textures"));

                Transform rootTr = propObj.transform;
                // Unit-scale inverse: vertex bake already contains Studio lossyScale!
                Matrix4x4 worldToProp = Matrix4x4.TRS(rootTr.position, rootTr.rotation, Vector3.one).inverse;
                Quaternion invPropRot = Quaternion.Inverse(rootTr.rotation);

                FallbackLedger propLedger = new FallbackLedger();
                MaterialRegistry matReg = new MaterialRegistry
                {
                    OutDir = outDir,
                    ExportTextures = _exportTextures.Value,
                    Ledger = propLedger
                };
                BoneCollector boneCol = new BoneCollector
                {
                    TopRoot = rootTr,
                    WorldToChar = worldToProp,
                    InvCharRot = invPropRot
                };

                HashSet<int> deformIds = new HashSet<int>();
                HashSet<int> dynIds = new HashSet<int>();
                HashSet<int> fkIds = (studioEntry != null) ? new HashSet<int>(studioEntry.FkBoneIds) : new HashSet<int>();
                HashSet<int> pivotIds = new HashSet<int>();
                pivotIds.Add(rootTr.GetInstanceID());

                List<ExportedPartInfo> parts = new List<ExportedPartInfo>();
                Renderer[] rends = propObj.GetComponentsInChildren<Renderer>(true);
                int meshCounter = 0;
                for (int i = 0; i < rends.Length; i++)
                {
                    Renderer r = rends[i];
                    if (r == null) continue;
                    bool isActive = r.enabled && r.gameObject.activeInHierarchy;
                    if (!isActive && !includeInactive) continue;
                    if (ShouldSkipRenderer(r)) continue;

                    SkinnedMeshRenderer smr = r as SkinnedMeshRenderer;
                    if (smr != null && smr.bones != null)
                    {
                        for (int bi = 0; bi < smr.bones.Length; bi++)
                        {
                            if (smr.bones[bi] != null) deformIds.Add(smr.bones[bi].GetInstanceID());
                        }
                    }
                    else
                    {
                        pivotIds.Add(r.transform.GetInstanceID());
                        if (r.transform.parent != null && r.transform.parent != rootTr)
                            pivotIds.Add(r.transform.parent.GetInstanceID());
                    }

                    meshCounter++;
                    string partId = string.Format(CultureInfo.InvariantCulture, "prop_{0:D3}_{1}", meshCounter, SanitizeFileName(r.gameObject.name));
                    SourceSlotMeta pSlot = new SourceSlotMeta { Domain = "prop", SlotIndex = -1, SubSlot = "item", SemanticType = "prop" };
                    ExportedPartInfo info = ExportRenderer(r, partId, "Prop", "item", -1, -1, outDir, worldToProp, matReg, boneCol, _exportBlendShapes.Value, null, pSlot, propLedger);
                    if (info != null)
                    {
                        info.Active = isActive;
                        parts.Add(info);
                    }
                }

                // Collect DynamicBones on the prop
                List<string> physicsJsonEntries = new List<string>();
                List<PhysicsChainSummaryRecord> propPhysSummaries = new List<PhysicsChainSummaryRecord>();
                if (_exportPhysics.Value)
                {
                    CollectDynamicBones(rootTr, boneCol, new HashSet<int>(), physicsJsonEntries, -1, null, null, propLedger, propPhysSummaries);
                }
                DynamicBone[] dbs = propObj.GetComponentsInChildren<DynamicBone>(true);
                for (int di = 0; di < dbs.Length; di++)
                {
                    if (dbs[di] == null || dbs[di].m_Root == null) continue;
                    Transform[] dt = dbs[di].m_Root.GetComponentsInChildren<Transform>(true);
                    for (int k = 0; k < dt.Length; k++)
                    {
                        if (dt[k] != null) dynIds.Add(dt[k].GetInstanceID());
                    }
                }
                DynamicBone_Ver02[] dbs2 = propObj.GetComponentsInChildren<DynamicBone_Ver02>(true);
                for (int di = 0; di < dbs2.Length; di++)
                {
                    if (dbs2[di] == null || dbs2[di].Bones == null) continue;
                    for (int k = 0; k < dbs2[di].Bones.Count; k++)
                    {
                        if (dbs2[di].Bones[k] != null) dynIds.Add(dbs2[di].Bones[k].GetInstanceID());
                    }
                }

                // Register FK & pivot transforms + tag semantic roles on all collected skeleton bones
                Transform[] allTrs = propObj.GetComponentsInChildren<Transform>(true);
                Dictionary<int, Transform> idToTr = new Dictionary<int, Transform>();
                for (int i = 0; i < allTrs.Length; i++)
                {
                    Transform t = allTrs[i];
                    if (t == null) continue;
                    int tid = t.GetInstanceID();
                    idToTr[tid] = t;
                    if (deformIds.Contains(tid) || dynIds.Contains(tid) || fkIds.Contains(tid) || pivotIds.Contains(tid))
                        boneCol.AddBoneWithAncestors(t);
                }
                foreach (KeyValuePair<int, BoneRecord> kv in boneCol.Records)
                {
                    Transform trRef;
                    if (idToTr.TryGetValue(kv.Key, out trRef))
                        kv.Value.Role = ClassifyPropBoneRole(trRef, deformIds, dynIds, fkIds, pivotIds);
                }

                WriteSkeletonJson(boneCol, Path.Combine(outDir, "skeleton.json"));
                string materialsJson = "{\n  \"materials\": [\n" + string.Join(",\n", matReg.MaterialJsonList.ToArray()) + "\n  ]\n}\n";
                File.WriteAllText(Path.Combine(outDir, "materials.json"), materialsJson, new UTF8Encoding(false));
                string physicsJson = "{\n  \"chains\": [\n" + string.Join(",\n", physicsJsonEntries.ToArray()) + "\n  ]\n}\n";
                File.WriteAllText(Path.Combine(outDir, "physics.json"), physicsJson, new UTF8Encoding(false));

                string displayName = (studioEntry != null && !string.IsNullOrEmpty(studioEntry.DisplayName)) ? studioEntry.DisplayName : propObj.name;
                string attachMetaJson = BuildPropAttachmentMetaJson(studioEntry, rootTr);
                List<string> propNegParts = new List<string>();
                for (int pi = 0; pi < parts.Count; pi++)
                {
                    if (parts[pi] != null && parts[pi].NegativeScale != null && parts[pi].NegativeScale.IsMirrored)
                        propNegParts.Add(parts[pi].Id);
                }
                List<string> propNegBones = new List<string>();
                foreach (BoneRecord br in boneCol.Records.Values)
                {
                    if (br.HasNegativeScale && !string.IsNullOrEmpty(br.Name) && !propNegBones.Contains(br.Name))
                        propNegBones.Add(br.Name);
                }
                string propSpaceJson = BuildSpaceAndScaleJson(rootTr, false, null, propNegParts, propNegBones);
                string propPhysSummaryJson = BuildPhysicsSummaryJson(propPhysSummaries);
                string propMatSummaryJson = BuildMaterialSummaryJson(matReg.Summaries);

                string manifestJson = string.Format(
                    CultureInfo.InvariantCulture,
                    "{{\n  \"format\": \"kk_maya_prop_v1\",\n  \"schemaVersion\": \"5.0.0\",\n  \"assetClass\": \"prop\",\n  \"kind\": \"prop\",\n  \"exporter\": \"{0} v{1}\",\n  \"propName\": \"{2}\",\n  \"displayName\": \"{3}\",\n  \"studioWorldTransform\": {{\"pos\":{4},\"rot\":{5},\"origLossyScale\":{6},\"scaleBakedIntoMesh\":true}},\n  \"spaceAndScale\": {9},\n  \"physicsSummary\": {10},\n  \"materialSummary\": {11},\n  \"fallback_ledger\": {12},\n  \"skeleton\": \"skeleton.json\",\n  \"materials\": \"materials.json\",\n  \"physics\": \"physics.json\",\n  \"attachmentMeta\": {7},\n  \"parts\": [\n{8}\n  ]\n}}\n",
                    EscapeJson(PluginName),
                    EscapeJson(Version),
                    EscapeJson(propObj.name),
                    EscapeJson(displayName),
                    FormatVec3Json(rootTr.position),
                    FormatQuatJson(rootTr.rotation),
                    FormatVec3Json(rootTr.lossyScale),
                    attachMetaJson,
                    string.Join(",\n", parts.Select(p => PartInfoToJson(p, "    ")).ToArray()),
                    propSpaceJson,
                    propPhysSummaryJson,
                    propMatSummaryJson,
                    propLedger.ToJsonArray("  ")
                );
                File.WriteAllText(Path.Combine(outDir, "kk_maya_manifest.json"), manifestJson, new UTF8Encoding(false));
                _lastExportDir = outDir;
                SetBridgeState(true, outDir, "done", "", "", reqId);
                _statusMsg = "LiveBridge Prop 导出完成: " + displayName;
            }
            catch (Exception ex)
            {
                SetBridgeState(false, "", "error", "", ex.Message, reqId);
                Log.LogError("[LiveBridge] Prop export failed: " + ex);
            }
            finally
            {
                _isExporting = false;
                if (doneSignal != null) doneSignal.Signal();
            }
        }

        private static string BuildPropAttachmentMetaJson(StudioPropEntry e, Transform rootTr)
        {
            if (e == null)
            {
                return "{\"isStudio\":false,\"visible\":true,\"parentKind\":\"none\",\"parentName\":\"\",\"parentBoneName\":\"\"}";
            }
            List<string> colList = new List<string>();
            for (int i = 0; i < e.Colors.Count; i++) colList.Add(FormatColorArrayJson(e.Colors[i]));
            List<string> fkList = new List<string>();
            for (int i = 0; i < e.FkBoneNames.Count; i++) fkList.Add("\"" + EscapeJson(e.FkBoneNames[i]) + "\"");
            return string.Format(
                CultureInfo.InvariantCulture,
                "{{\"isStudio\":{0},\"dicKey\":{1},\"parentDicKey\":{2},\"propKind\":\"{3}\",\"displayName\":\"{4}\",\"visible\":{5},\"itemGroup\":{6},\"itemCategory\":{7},\"itemNo\":{8},\"parentKind\":\"{9}\",\"parentName\":\"{10}\",\"parentBoneName\":\"{11}\",\"isFK\":{12},\"enableFK\":{13},\"isDynamicBone\":{14},\"enableDynamicBone\":{15},\"alpha\":{16:F4},\"emissionPower\":{17:F4},\"emissionColor\":{18},\"localPos\":{19},\"localRot\":{20},\"localScale\":{21},\"colors\":[{22}],\"fkBoneNames\":[{23}]}}",
                e.IsStudio ? "true" : "false",
                e.DicKey,
                e.ParentDicKey,
                EscapeJson(e.Kind),
                EscapeJson(e.DisplayName),
                e.Visible ? "true" : "false",
                e.ItemGroup, e.ItemCategory, e.ItemNo,
                EscapeJson(e.ParentKind),
                EscapeJson(e.ParentName),
                EscapeJson(e.ParentBoneName),
                e.IsFK ? "true" : "false",
                e.EnableFK ? "true" : "false",
                e.IsDynamicBone ? "true" : "false",
                e.EnableDynamicBone ? "true" : "false",
                e.Alpha, e.EmissionPower,
                FormatColorArrayJson(e.EmissionColor),
                FormatVec3Json(rootTr.localPosition),
                FormatQuatJson(rootTr.localRotation),
                FormatVec3Json(rootTr.localScale),
                string.Join(",", colList.ToArray()),
                string.Join(",", fkList.ToArray())
            );
        }

        #endregion
    }
}
