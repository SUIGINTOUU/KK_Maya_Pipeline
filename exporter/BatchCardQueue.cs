using System;
using System.Collections;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Reflection;
using System.Text;
using BepInEx;
using UnityEngine;

namespace KK_MayaExporter
{
    public partial class KK_MayaExporterPlugin
    {
        // =====================================================================
        // v5.0.0 Batch Character Card Queue Exporter (Studio + Maker + Bridge)
        // Strict .NET 3.5 / C# 5 compatible.
        // =====================================================================

        private bool _batchRunning = false;
        private bool _batchCancelRequested = false;
        private string _batchId = "";
        private string _batchOutRoot = "";
        private string _batchReportPath = "";
        private int _batchTotal = 0;
        private int _batchCurrentIdx = 0;
        private int _batchSuccessCount = 0;
        private int _batchFailCount = 0;
        private int _batchSkippedCount = 0;
        private string _batchCurrentCard = "";

        private bool _batchUiExpanded = false;
        private string _batchFolderInput = "";
        private string _batchResumeDirInput = "";
        private string _batchLimitInput = "20";
        private bool _batchAllSlots = false;
        private bool _batchResumeSkip = true;

        private readonly object _batchLock = new object();
        private SourceCardContext _activeSourceCardContext = null;
        private string _overrideNextExportDir = "";

        private class DiscoveredCardInfo
        {
            public string FilePath = "";
            public string FileName = "";
            public string CharacterName = "";
            public byte Sex = 1;
            public int CoordinateCount = 7;
        }

        private string GetDefaultBatchCardDir()
        {
            string root = Paths.GameRootPath;
            if (string.IsNullOrEmpty(root)) root = @"F:\KK\KKGAME";
            return Path.Combine(Path.Combine(Path.Combine(root, "UserData"), "chara"), "female");
        }

        private string ResolveBatchCardDir(string rawDir)
        {
            if (string.IsNullOrEmpty(rawDir) || rawDir.Trim().Length == 0)
                return GetDefaultBatchCardDir();
            string d = rawDir.Trim();
            if (!Path.IsPathRooted(d))
            {
                string root = Paths.GameRootPath;
                if (string.IsNullOrEmpty(root)) root = @"F:\KK\KKGAME";
                string sub = Path.Combine(Path.Combine(root, "UserData"), "chara");
                return Path.Combine(sub, d);
            }
            return d;
        }

        private static bool TryPeekCharaCard(string pngPath, out byte sex, out string fullName, out int coordinateCount)
        {
            sex = 1;
            fullName = "";
            coordinateCount = 7;
            if (string.IsNullOrEmpty(pngPath) || !File.Exists(pngPath)) return false;
            try
            {
                ChaFileControl cfc = new ChaFileControl();
                bool ok = cfc.LoadCharaFile(pngPath, 255, true, true);
                if (!ok || cfc.parameter == null || cfc.custom == null) return false;
                string fn = cfc.parameter.fullname;
                if (string.IsNullOrEmpty(fn) || fn.Trim().Length == 0)
                    fn = Path.GetFileNameWithoutExtension(pngPath);
                sex = cfc.parameter.sex;
                fullName = fn.Trim();
                coordinateCount = (cfc.coordinate != null && cfc.coordinate.Length > 0) ? cfc.coordinate.Length : 7;
                return true;
            }
            catch
            {
                return false;
            }
        }

        private List<DiscoveredCardInfo> DiscoverCharaCards(string dir, string sexFilter, int limit, int offset)
        {
            List<DiscoveredCardInfo> list = new List<DiscoveredCardInfo>();
            string resolvedDir = ResolveBatchCardDir(dir);
            if (!Directory.Exists(resolvedDir)) return list;

            string[] files = Directory.GetFiles(resolvedDir, "*.png", SearchOption.AllDirectories);
            Array.Sort(files, StringComparer.OrdinalIgnoreCase);

            string sf = (sexFilter ?? "all").Trim().ToLowerInvariant();
            int skipLeft = offset > 0 ? offset : 0;
            for (int i = 0; i < files.Length; i++)
            {
                if (limit > 0 && list.Count >= limit) break;
                byte sx;
                string cname;
                int coordCnt;
                if (!TryPeekCharaCard(files[i], out sx, out cname, out coordCnt)) continue;
                if (sf == "female" && sx != 1) continue;
                if (sf == "male" && sx != 0) continue;
                if (skipLeft > 0)
                {
                    skipLeft--;
                    continue;
                }
                list.Add(new DiscoveredCardInfo
                {
                    FilePath = files[i],
                    FileName = Path.GetFileName(files[i]),
                    CharacterName = cname,
                    Sex = sx,
                    CoordinateCount = coordCnt
                });
            }
            return list;
        }

        private string BuildBatchCardsListJson(string dir, string sexFilter, int limit, int offset)
        {
            List<DiscoveredCardInfo> cards = DiscoverCharaCards(dir, sexFilter, limit, offset);
            List<string> items = new List<string>(cards.Count);
            for (int i = 0; i < cards.Count; i++)
            {
                DiscoveredCardInfo c = cards[i];
                items.Add(string.Format(
                    CultureInfo.InvariantCulture,
                    "{{\"path\":\"{0}\",\"fileName\":\"{1}\",\"characterName\":\"{2}\",\"sex\":\"{3}\",\"coordinateCount\":{4}}}",
                    EscapeJson(c.FilePath),
                    EscapeJson(c.FileName),
                    EscapeJson(c.CharacterName),
                    c.Sex == 0 ? "male" : "female",
                    c.CoordinateCount
                ));
            }
            return string.Format(
                CultureInfo.InvariantCulture,
                "{{\"ok\":true,\"dir\":\"{0}\",\"count\":{1},\"cards\":[{2}]}}",
                EscapeJson(ResolveBatchCardDir(dir)),
                cards.Count,
                string.Join(",", items.ToArray())
            );
        }

        private string BuildBatchStatusJson()
        {
            lock (_batchLock)
            {
                return string.Format(
                    CultureInfo.InvariantCulture,
                    "{{\"ok\":true,\"running\":{0},\"cancelRequested\":{1},\"batchId\":\"{2}\",\"outDir\":\"{3}\",\"reportPath\":\"{4}\",\"currentIndex\":{5},\"total\":{6},\"exported\":{7},\"skipped\":{8},\"failed\":{9},\"currentCard\":\"{10}\"}}",
                    _batchRunning ? "true" : "false",
                    _batchCancelRequested ? "true" : "false",
                    EscapeJson(_batchId),
                    EscapeJson(_batchOutRoot),
                    EscapeJson(_batchReportPath),
                    _batchCurrentIdx,
                    _batchTotal,
                    _batchSuccessCount,
                    _batchSkippedCount,
                    _batchFailCount,
                    EscapeJson(_batchCurrentCard)
                );
            }
        }

        private void DrawBatchExportSection()
        {
            if (string.IsNullOrEmpty(_batchFolderInput))
                _batchFolderInput = GetDefaultBatchCardDir();

            GUILayout.Space(4);
            string arrow = _batchUiExpanded ? "▼ " : "▶ ";
            if (GUILayout.Button(arrow + "批量读卡队列导出 (v5.0 标准样本生产)"))
                _batchUiExpanded = !_batchUiExpanded;

            if (!_batchUiExpanded) return;

            GUILayout.BeginVertical("box");
            GUILayout.BeginHorizontal();
            GUILayout.Label("卡包目录:", GUILayout.Width(64));
            _batchFolderInput = GUILayout.TextField(_batchFolderInput ?? "");
            GUILayout.EndHorizontal();

            GUILayout.BeginHorizontal();
            GUILayout.Label("数量上限:", GUILayout.Width(64));
            _batchLimitInput = GUILayout.TextField(_batchLimitInput ?? "20", GUILayout.Width(48));
            _batchAllSlots = GUILayout.Toggle(_batchAllSlots, "全服装槽位");
            _batchResumeSkip = GUILayout.Toggle(_batchResumeSkip, "跳过已导出");
            GUILayout.EndHorizontal();

            GUILayout.BeginHorizontal();
            GUILayout.Label("续传目录:", GUILayout.Width(64));
            _batchResumeDirInput = GUILayout.TextField(_batchResumeDirInput ?? "");
            GUILayout.EndHorizontal();

            GUILayout.BeginHorizontal();
            GUI.enabled = (!_batchRunning && !_isExporting);
            if (GUILayout.Button("开始批量导出", GUILayout.Height(24)))
            {
                int lim = 20;
                int.TryParse(_batchLimitInput, out lim);
                if (lim < 0) lim = 20;
                List<DiscoveredCardInfo> cards = DiscoverCharaCards(_batchFolderInput, "all", lim, 0);
                if (cards.Count == 0)
                    SetStatus("批量队列: 未在目录中发现有效人物卡: " + ResolveBatchCardDir(_batchFolderInput));
                else
                    StartBatchCardExport(cards, _batchAllSlots ? "all" : "current", _batchResumeSkip, _batchResumeDirInput);
            }
            GUI.enabled = _batchRunning;
            if (GUILayout.Button("停止队列", GUILayout.Height(24), GUILayout.Width(80)))
                _batchCancelRequested = true;
            GUI.enabled = true;
            GUILayout.EndHorizontal();

            if (_batchRunning || _batchTotal > 0)
            {
                GUILayout.Label(string.Format(
                    CultureInfo.InvariantCulture,
                    "队列进度 [{0}/{1}] 成功:{2} 跳过:{3} 失败:{4} | {5}",
                    _batchCurrentIdx, _batchTotal, _batchSuccessCount, _batchSkippedCount, _batchFailCount, _batchCurrentCard
                ));
            }
            GUILayout.EndVertical();
        }

        private string StartBatchCardExportFromBridge(
            string dir, string sexFilter, int offset, int limit, string slotsMode, bool resume, string batchDir, string bodyPaths)
        {
            if (_batchRunning || _isExporting) return "exporter busy";
            List<DiscoveredCardInfo> cards = new List<DiscoveredCardInfo>();

            if (!string.IsNullOrEmpty(bodyPaths) && bodyPaths.Trim().Length > 0)
            {
                string[] lines = bodyPaths.Split(new char[] { '\r', '\n' }, StringSplitOptions.RemoveEmptyEntries);
                for (int i = 0; i < lines.Length; i++)
                {
                    string p = lines[i].Trim().Trim('"');
                    if (string.IsNullOrEmpty(p)) continue;
                    byte sx;
                    string cn;
                    int cc;
                    if (TryPeekCharaCard(p, out sx, out cn, out cc))
                        cards.Add(new DiscoveredCardInfo { FilePath = p, FileName = Path.GetFileName(p), CharacterName = cn, Sex = sx, CoordinateCount = cc });
                    else
                        cards.Add(new DiscoveredCardInfo { FilePath = p, FileName = Path.GetFileName(p), CharacterName = Path.GetFileNameWithoutExtension(p), Sex = 1, CoordinateCount = 7 });
                }
            }
            else
            {
                cards = DiscoverCharaCards(dir, sexFilter, limit, offset);
            }

            if (cards.Count == 0) return "no valid character cards found";
            return StartBatchCardExport(cards, slotsMode, resume, batchDir);
        }

        private string StartBatchCardExport(List<DiscoveredCardInfo> cards, string slotsMode, bool resume, string reuseBatchDir)
        {
            if (_batchRunning || _isExporting) return "exporter busy";
            string batchId;
            string outRoot;
            string trimmedReuse = (reuseBatchDir ?? "").Trim();
            if (resume && !string.IsNullOrEmpty(trimmedReuse))
            {
                outRoot = Path.IsPathRooted(trimmedReuse) ? trimmedReuse : Path.Combine(_exportRootDir.Value, trimmedReuse);
                batchId = Path.GetFileName(outRoot.TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar));
                if (string.IsNullOrEmpty(batchId)) batchId = "Batch_Resume";
            }
            else if (resume && !string.IsNullOrEmpty(_batchOutRoot) && Directory.Exists(_batchOutRoot))
            {
                outRoot = _batchOutRoot;
                batchId = string.IsNullOrEmpty(_batchId) ? Path.GetFileName(outRoot) : _batchId;
            }
            else
            {
                string stamp = DateTime.Now.ToString("yyyyMMdd_HHmmss", CultureInfo.InvariantCulture);
                batchId = "Batch_" + stamp;
                outRoot = Path.Combine(_exportRootDir.Value, batchId);
            }
            Directory.CreateDirectory(outRoot);
            _batchResumeDirInput = outRoot;

            lock (_batchLock)
            {
                _batchRunning = true;
                _batchCancelRequested = false;
                _batchId = batchId;
                _batchOutRoot = outRoot;
                _batchReportPath = Path.Combine(outRoot, "batch_report.json");
                _batchTotal = cards.Count;
                _batchCurrentIdx = 0;
                _batchSuccessCount = 0;
                _batchFailCount = 0;
                _batchSkippedCount = 0;
                _batchCurrentCard = "";
            }
            StartCoroutine(RunBatchCardExportCoroutine(cards, outRoot, batchId, slotsMode, resume));
            return "";
        }

        private static object GetStudioInstanceSafe()
        {
            try
            {
                Assembly ac = typeof(ChaControl).Assembly;
                Type stType = ac.GetType("Studio.Studio");
                if (stType == null) return null;
                PropertyInfo instProp = stType.GetProperty("Instance", BindingFlags.Public | BindingFlags.Static | BindingFlags.FlattenHierarchy);
                if (instProp != null) return instProp.GetValue(null, null);
                Type singType = ac.GetType("Singleton`1");
                if (singType != null)
                {
                    Type gen = singType.MakeGenericType(stType);
                    PropertyInfo p = gen.GetProperty("Instance", BindingFlags.Public | BindingFlags.Static);
                    if (p != null) return p.GetValue(null, null);
                }
            }
            catch { }
            return null;
        }

        private ChaControl FindSceneCharaBySex(byte sex)
        {
            List<ChaControl> all = FindAllActiveChaControls();
            for (int i = 0; i < all.Count; i++)
            {
                if (all[i] != null && all[i].sex == sex) return all[i];
            }
            return null;
        }

        private IEnumerator RunBatchCardExportCoroutine(
            List<DiscoveredCardInfo> cards, string outRoot, string batchId, string slotsMode, bool resume)
        {
            string startedAt = DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss", CultureInfo.InvariantCulture);
            List<string> cardReportEntries = new List<string>();
            bool allSlots = string.Equals(slotsMode, "all", StringComparison.OrdinalIgnoreCase);

            for (int i = 0; i < cards.Count; i++)
            {
                if (_batchCancelRequested) break;
                DiscoveredCardInfo card = cards[i];
                lock (_batchLock)
                {
                    _batchCurrentIdx = i + 1;
                    _batchCurrentCard = card.FileName;
                }

                string cardFolder = string.Format(
                    CultureInfo.InvariantCulture,
                    "{0:D3}_{1}",
                    i + 1,
                    SanitizeFileName(Path.GetFileNameWithoutExtension(card.FileName))
                );
                string cardOutDir = Path.Combine(outRoot, cardFolder);
                string manifestPath = Path.Combine(cardOutDir, "kk_maya_manifest.json");

                if (resume && File.Exists(manifestPath))
                {
                    lock (_batchLock) { _batchSkippedCount++; }
                    cardReportEntries.Add(FormatBatchCardReportEntry(card, "skipped_existing", cardOutDir, manifestPath, "", ""));
                    WriteBatchReportFile(outRoot, batchId, startedAt, "running", cards.Count, cardReportEntries);
                    continue;
                }

                if (!File.Exists(card.FilePath))
                {
                    lock (_batchLock) { _batchFailCount++; }
                    cardReportEntries.Add(FormatBatchCardReportEntry(card, "failed", cardOutDir, "", "EXP_CARD_NOT_FOUND", "卡片文件不存在"));
                    WriteBatchReportFile(outRoot, batchId, startedAt, "running", cards.Count, cardReportEntries);
                    continue;
                }

                // Load card into Studio or Maker
                ChaControl targetCha = null;
                string loadedVia = "active_scene";
                string loadErrCode = "";
                string loadErrMsg = "";

                object studioInst = GetStudioInstanceSafe();
                if (studioInst != null)
                {
                    ChaControl existing = FindSceneCharaBySex(card.Sex);
                    object oci = existing != null ? FindStudioOciChar(existing) : null;
                    if (oci != null)
                    {
                        try
                        {
                            MethodInfo chgMi = oci.GetType().GetMethod("ChangeChara", new Type[] { typeof(string) });
                            if (chgMi != null)
                            {
                                chgMi.Invoke(oci, new object[] { card.FilePath });
                                targetCha = existing;
                                loadedVia = "studio_change";
                            }
                        }
                        catch (Exception ex) { loadErrCode = "EXP_CARD_LOAD_FAILED"; loadErrMsg = ex.Message; }
                    }
                    else
                    {
                        try
                        {
                            string addName = card.Sex == 0 ? "AddMale" : "AddFemale";
                            MethodInfo addMi = studioInst.GetType().GetMethod(addName, new Type[] { typeof(string) });
                            if (addMi != null)
                            {
                                addMi.Invoke(studioInst, new object[] { card.FilePath });
                                loadedVia = "studio_add";
                            }
                        }
                        catch (Exception ex) { loadErrCode = "EXP_CARD_LOAD_FAILED"; loadErrMsg = ex.Message; }
                        yield return null;
                        yield return null;
                        if (string.IsNullOrEmpty(loadErrCode))
                            targetCha = FindSceneCharaBySex(card.Sex);
                    }
                }
                else
                {
                    ChaControl activeCha = FindActiveChaControl();
                    if (activeCha == null)
                    {
                        loadErrCode = "EXP_CARD_LOAD_FAILED";
                        loadErrMsg = "未检测到 Studio 或 Maker 角色载体";
                    }
                    else if (activeCha.sex != card.Sex)
                    {
                        loadErrCode = "EXP_CARD_SEX_MISMATCH_SKIPPED";
                        loadErrMsg = "Maker 模式不支持跨性别热切换，已跳过";
                    }
                    else
                    {
                        try
                        {
                            bool ok = activeCha.chaFile.LoadCharaFile(card.FilePath, activeCha.sex, false, false);
                            if (ok)
                            {
                                activeCha.ChangeCoordinateType((ChaFileDefine.CoordinateType)0, true);
                                activeCha.Reload(false, false, false, false);
                                targetCha = activeCha;
                                loadedVia = "maker_reload";
                            }
                            else
                            {
                                loadErrCode = "EXP_CARD_LOAD_FAILED";
                                loadErrMsg = "LoadCharaFile 返回 false";
                            }
                        }
                        catch (Exception ex) { loadErrCode = "EXP_CARD_LOAD_FAILED"; loadErrMsg = ex.Message; }
                    }
                }

                if (!string.IsNullOrEmpty(loadErrCode) || targetCha == null)
                {
                    if (string.IsNullOrEmpty(loadErrCode)) { loadErrCode = "EXP_CARD_LOAD_FAILED"; loadErrMsg = "加载后未找到有效 ChaControl"; }
                    if (loadErrCode == "EXP_CARD_SEX_MISMATCH_SKIPPED")
                    {
                        lock (_batchLock) { _batchSkippedCount++; }
                        cardReportEntries.Add(FormatBatchCardReportEntry(card, "skipped_sex_mismatch", cardOutDir, "", loadErrCode, loadErrMsg));
                    }
                    else
                    {
                        lock (_batchLock) { _batchFailCount++; }
                        cardReportEntries.Add(FormatBatchCardReportEntry(card, "failed", cardOutDir, "", loadErrCode, loadErrMsg));
                    }
                    WriteBatchReportFile(outRoot, batchId, startedAt, "running", cards.Count, cardReportEntries);
                    continue;
                }

                // Wait 5 frames + poll ABMX baseline settle (max 25 extra frames)
                for (int f = 0; f < 5; f++) yield return null;
                for (int w = 0; w < 25; w++)
                {
                    if (!IsAbmxRefreshing(targetCha)) break;
                    yield return null;
                }
                yield return new WaitForEndOfFrame();

                int slotCount = (targetCha.chaFile != null && targetCha.chaFile.coordinate != null && targetCha.chaFile.coordinate.Length > 0)
                    ? targetCha.chaFile.coordinate.Length : 7;
                List<int> slots = new List<int>();
                if (allSlots)
                {
                    for (int s = 0; s < slotCount; s++) slots.Add(s);
                }
                else
                {
                    int curSlot = (targetCha.fileStatus != null) ? targetCha.fileStatus.coordinateType : 0;
                    if (curSlot < 0 || curSlot >= slotCount) curSlot = 0;
                    slots.Add(curSlot);
                }

                _activeSourceCardContext = new SourceCardContext
                {
                    CardPath = card.FilePath,
                    CardFileName = card.FileName,
                    LoadedVia = loadedVia,
                    BatchId = batchId
                };
                _overrideNextExportDir = cardOutDir;
                _lastBridgeExportError = "";

                IEnumerator expInner = ExportRoutine(targetCha, slots);
                string cardExpErr = "";
                while (true)
                {
                    bool hasNext = false;
                    object cur = null;
                    try
                    {
                        hasNext = expInner.MoveNext();
                        if (hasNext) cur = expInner.Current;
                    }
                    catch (Exception ex)
                    {
                        cardExpErr = ex.Message;
                        _isExporting = false;
                        break;
                    }
                    if (!hasNext) break;
                    yield return cur;
                }
                if (string.IsNullOrEmpty(cardExpErr)) cardExpErr = _lastBridgeExportError;

                if (string.IsNullOrEmpty(cardExpErr) && File.Exists(manifestPath))
                {
                    lock (_batchLock) { _batchSuccessCount++; }
                    cardReportEntries.Add(FormatBatchCardReportEntry(card, "exported", cardOutDir, manifestPath, "", ""));
                }
                else
                {
                    lock (_batchLock) { _batchFailCount++; }
                    cardReportEntries.Add(FormatBatchCardReportEntry(card, "failed", cardOutDir, "", "EXP_EXPORT_FAILED", cardExpErr));
                }

                WriteBatchReportFile(outRoot, batchId, startedAt, "running", cards.Count, cardReportEntries);

                // Memory cleanup between cards
                AsyncOperation unloadOp = null;
                try { unloadOp = Resources.UnloadUnusedAssets(); } catch { }
                if (unloadOp != null)
                {
                    for (int uf = 0; uf < 120 && !unloadOp.isDone; uf++) yield return null;
                }
                try { GC.Collect(); } catch { }
                yield return null;
            }

            string finalStatus = _batchCancelRequested ? "cancelled" : "completed";
            WriteBatchReportFile(outRoot, batchId, startedAt, finalStatus, cards.Count, cardReportEntries);
            lock (_batchLock)
            {
                _batchRunning = false;
                _batchCurrentCard = "";
            }
            SetStatus(string.Format(
                CultureInfo.InvariantCulture,
                "批量导出{0}！成功:{1} 跳过:{2} 失败:{3} -> {4}",
                _batchCancelRequested ? "已取消" : "完成",
                _batchSuccessCount, _batchSkippedCount, _batchFailCount, outRoot
            ));
        }

        private static bool IsAbmxRefreshing(ChaControl cha)
        {
            if (cha == null) return false;
            try
            {
                Assembly[] asms = AppDomain.CurrentDomain.GetAssemblies();
                for (int i = 0; i < asms.Length; i++)
                {
                    if (asms[i].GetName().Name != "KKABMX") continue;
                    Type bcType = asms[i].GetType("KKABMX.Core.BoneController");
                    if (bcType == null) return false;
                    Component bc = cha.GetComponent(bcType);
                    if (bc == null) return false;
                    object nr = GetMemberValue(bcType, bc, "NeedsFullRefresh");
                    object nb = GetMemberValue(bcType, bc, "NeedsBaselineUpdate");
                    return (nr is bool && (bool)nr) || (nb is bool && (bool)nb);
                }
            }
            catch { }
            return false;
        }

        private static string FormatBatchCardReportEntry(
            DiscoveredCardInfo card, string status, string outDir, string manifestPath, string errCode, string errMsg)
        {
            return string.Format(
                CultureInfo.InvariantCulture,
                "    {{\"fileName\":\"{0}\",\"cardPath\":\"{1}\",\"characterName\":\"{2}\",\"sex\":\"{3}\",\"status\":\"{4}\",\"outDir\":\"{5}\",\"manifestPath\":\"{6}\",\"errorCode\":\"{7}\",\"errorMessage\":\"{8}\"}}",
                EscapeJson(card.FileName),
                EscapeJson(card.FilePath),
                EscapeJson(card.CharacterName),
                card.Sex == 0 ? "male" : "female",
                EscapeJson(status),
                EscapeJson(outDir),
                EscapeJson(manifestPath),
                EscapeJson(errCode),
                EscapeJson(errMsg)
            );
        }

        private void WriteBatchReportFile(
            string outRoot, string batchId, string startedAt, string status, int totalCards, List<string> cardEntries)
        {
            try
            {
                string finishedAt = DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss", CultureInfo.InvariantCulture);
                string json = string.Format(
                    CultureInfo.InvariantCulture,
                    "{{\n  \"format\": \"kk_maya_batch_report_v1\",\n  \"schemaVersion\": \"5.0.0\",\n  \"batchId\": \"{0}\",\n  \"startedAt\": \"{1}\",\n  \"finishedAt\": \"{2}\",\n  \"status\": \"{3}\",\n  \"totalCards\": {4},\n  \"exportedCount\": {5},\n  \"skippedCount\": {6},\n  \"failedCount\": {7},\n  \"cards\": [\n{8}\n  ]\n}}\n",
                    EscapeJson(batchId),
                    EscapeJson(startedAt),
                    EscapeJson(finishedAt),
                    EscapeJson(status),
                    totalCards,
                    _batchSuccessCount,
                    _batchSkippedCount,
                    _batchFailCount,
                    string.Join(",\n", cardEntries.ToArray())
                );
                File.WriteAllText(Path.Combine(outRoot, "batch_report.json"), json, new UTF8Encoding(false));
            }
            catch { }
        }
    }
}
