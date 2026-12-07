import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Alert, ConfigProvider, Segmented, message as antdMessage } from 'antd';
import zhCN from 'antd/locale/zh_CN';
import TopBar from './components/TopBar';
import ProductDrawer from './components/ProductDrawer';
import EditorPane from './components/EditorPane';
import PreviewPane from './components/PreviewPane';
import {
  BackupModal,
  DeleteConfirmModal,
  ImportDiffModal,
  OcrModal,
  PrintModal,
  TrashModal,
} from './components/Modals';
import { apiRequest } from './utils/api';
import {
  CHINA_MAP,
  FIELD_LABELS,
  NUTRIENT_LABELS,
  clamped,
  componentField,
  componentRows,
  createEmptyProduct,
  defaultPlacement,
  dimensions,
  formatDiskBytes,
  getActiveComponent,
  getStyles,
  isCombo,
  missingFieldInputNames,
  missingRequiredFields,
  newComponent,
  orderedSelection,
  placement,
  previewPageSources,
  readablePrint,
  searchProducts,
  selectionKey,
  signature,
  splitField,
  styleKey,
} from './utils/productUtils';

const DEFAULT_SPLIT_RATIO = 0.56;

const ANT_THEME = {
  token: {
    colorPrimary: '#6d5ef0',
    colorLink: '#6d5ef0',
    colorInfo: '#6d5ef0',
    borderRadius: 6,
    fontFamily: "-apple-system, BlinkMacSystemFont, 'Segoe UI', 'Microsoft YaHei', Arial, sans-serif",
    fontSize: 13,
  },
};

export default function App() {
  const [schema, setSchema] = useState(null);
  const tokenRef = useRef('');
  const [startupErr, setStartupErr] = useState('');
  const [products, setProducts] = useState([]);
  const [currentIndex, setCurrentIndex] = useState(0);
  const [selectedKeys, setSelectedKeys] = useState(() => new Set());
  const [selectedComponents, setSelectedComponents] = useState(() => ({}));
  const [draftTrash, setDraftTrash] = useState([]);
  const savedSignaturesRef = useRef(new Map());

  // Layout & Plan 1 state
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [drawerPinned, setDrawerPinned] = useState(false);
  const [canPin, setCanPin] = useState(() => window.innerWidth >= 1280);
  const [splitRatio, setSplitRatio] = useState(DEFAULT_SPLIT_RATIO);
  const [isResizing, setIsResizing] = useState(false);
  const [mobileView, setMobileView] = useState('edit');

  // Library search & filter
  const [searchQuery, setSearchQuery] = useState('');
  const [libraryFilter, setLibraryFilter] = useState('all');

  // Editor state
  const [openSections, setOpenSections] = useState(['basic', 'combo', 'origin', 'nutrition']);
  const [savingState, setSavingState] = useState(null); // null | 'product' | 'draft'
  const [saveNotice, setSaveNotice] = useState(null); // { text, error, kind }
  const [conversionNote, setConversionNote] = useState('');
  const [highlightedField, setHighlightedField] = useState('');
  const [showMissingErrors, setShowMissingErrors] = useState(false);
  const editorBodyRef = useRef(null);

  // Preview state
  const [previewPages, setPreviewPages] = useState([]);
  const [previewPageIndex, setPreviewPageIndex] = useState(0);
  const [previewStale, setPreviewStale] = useState(false);
  const [previewMode, setPreviewMode] = useState('label');
  const [statusMessage, setStatusMessage] = useState({ text: '', error: false });
  const [styleTarget, setStyleTarget] = useState('ProductName');
  const [formatOpen, setFormatOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [exportLocation, setExportLocation] = useState(null);
  const [exportOpenStatus, setExportOpenStatus] = useState(null);

  // OCR session state keyed by product object reference via WeakMap + tick for re-render
  const ocrSessionsRef = useRef(new WeakMap());
  const [ocrTick, setOcrTick] = useState(0);
  const [activeSourceImageId, setActiveSourceImageId] = useState(null);
  const [activeOcrField, setActiveOcrField] = useState(null);
  const [sourceCaption, setSourceCaption] = useState('');

  // Modals state
  const [ocrModalOpen, setOcrModalOpen] = useState(false);
  const [ocrTargetComponentId, setOcrTargetComponentId] = useState(null);
  const [importDiffData, setImportDiffData] = useState(null);
  const [trashModalOpen, setTrashModalOpen] = useState(false);
  const [savedTrash, setSavedTrash] = useState([]);
  const [backupModalOpen, setBackupModalOpen] = useState(false);
  const [printModalData, setPrintModalData] = useState(null);
  const [deleteConfirmRows, setDeleteConfirmRows] = useState(null);
  const [deletingProducts, setDeletingProducts] = useState(false);

  // Workspace sync state
  const [workspaceDotState, setWorkspaceDotState] = useState('ok');
  const [workspaceDraftText, setWorkspaceDraftText] = useState('草稿：读取中…');
  const [workspaceDraftError, setWorkspaceDraftError] = useState(false);
  const [workspaceDraftTitle, setWorkspaceDraftTitle] = useState('');
  const [workspaceBackupText, setWorkspaceBackupText] = useState('自动备份：检查中…');
  const [workspaceBackupError, setWorkspaceBackupError] = useState(false);
  const [workspaceBackupTitle, setWorkspaceBackupTitle] = useState('');
  const [workspaceUsageText, setWorkspaceUsageText] = useState('硬盘占用：统计中…');
  const [workspaceUsageTitle, setWorkspaceUsageTitle] = useState('');
  const [backupBusy, setBackupBusy] = useState(false);
  const [migrationNotice, setMigrationNotice] = useState('');

  const wsRef = useRef({
    ready: false,
    revision: 0,
    preferences: {},
    draftExtra: {},
    pending: '',
    acknowledged: '',
    writePromise: null,
    writeTimer: null,
    conflict: false,
    conflictArchived: '',
    refreshTimer: null,
  });

  const productsRef = useRef(products);
  productsRef.current = products;
  const currentIndexRef = useRef(currentIndex);
  currentIndexRef.current = currentIndex;
  const selectedKeysRef = useRef(selectedKeys);
  selectedKeysRef.current = selectedKeys;
  const selectedComponentsRef = useRef(selectedComponents);
  selectedComponentsRef.current = selectedComponents;
  const draftTrashRef = useRef(draftTrash);
  draftTrashRef.current = draftTrash;
  const splitRatioRef = useRef(splitRatio);
  splitRatioRef.current = splitRatio;
  const drawerPinnedRef = useRef(drawerPinned);
  drawerPinnedRef.current = drawerPinned;

  const previewRevRef = useRef(0);
  const previewTimerRef = useRef(null);
  const splitAreaRef = useRef(null);
  const splitLeftRef = useRef(null);
  const skipNextPreviewRef = useRef(false);

  const apiPost = useCallback(
    (path, data, opts) => apiRequest(path, data, tokenRef, opts),
    []
  );

  // Responsive canPin check
  useEffect(() => {
    const onResize = () => setCanPin(window.innerWidth >= 1280);
    window.addEventListener('resize', onResize);
    return () => window.removeEventListener('resize', onResize);
  }, []);

  // Derived values
  const currentProduct = products[currentIndex] || null;
  const currentCompKey = currentProduct ? currentProduct._savedId || currentProduct.SKU : '';
  const selectedComponentId = currentCompKey ? selectedComponents[currentCompKey] : null;
  const currentOcrSession = useMemo(
    () => (currentProduct ? ocrSessionsRef.current.get(currentProduct) || null : null),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [currentProduct, ocrTick]
  );
  const ocrTargetComponent = useMemo(() => {
    if (!ocrTargetComponentId || !currentProduct || !isCombo(currentProduct)) return null;
    const comp = componentRows(currentProduct).find((c) => c.id === ocrTargetComponentId);
    if (!comp) return null;
    return {
      id: comp.id,
      name: comp.ComponentChineseName || comp.ComponentName || '未命名口味',
    };
  }, [ocrTargetComponentId, currentProduct]);

  const searchResult = useMemo(() => searchProducts(products, searchQuery), [products, searchQuery]);
  const visibleIndices = useMemo(
    () =>
      searchResult.indices.filter(
        (i) =>
          libraryFilter === 'all' ||
          (libraryFilter === 'draft'
            ? products[i]?.RecordStatus === 'draft'
            : products[i]?.RecordStatus !== 'draft')
      ),
    [searchResult.indices, libraryFilter, products]
  );

  const getSelectedProductRows = useCallback(
    () => orderedSelection(productsRef.current, searchProducts(productsRef.current, searchQuery).indices, selectedKeysRef.current),
    [searchQuery]
  );

  // Workspace status helpers
  const updateBackupUi = useCallback((backup = {}) => {
    const failed = backup.healthy === false || Boolean(backup.error);
    setWorkspaceBackupError(failed);
    if (failed) {
      setWorkspaceBackupText('自动备份异常');
      setWorkspaceBackupTitle(backup.error || '无法完成自动备份，请检查文件夹权限和硬盘空间');
      setWorkspaceDotState('error');
      return;
    }
    const date = backup.latestAt ? new Date(backup.latestAt) : null;
    const label =
      date && !Number.isNaN(date.getTime())
        ? new Intl.DateTimeFormat('zh-CN', {
            month: '2-digit',
            day: '2-digit',
            hour: '2-digit',
            minute: '2-digit',
            hour12: false,
            timeZone: 'Asia/Shanghai',
          }).format(date)
        : '';
    setWorkspaceBackupText(
      backup.enabled === false ? '自动备份未启用' : label ? `自动备份 · ${label}` : '自动备份准备中'
    );
    setWorkspaceBackupTitle(
      `自动备份保留最近 ${backup.retentionDays || 30} 天；手动备份单独保留。位置：桌面软件文件夹 / 备份${
        backup.count != null ? `；现有 ${backup.count} 份` : ''
      }`
    );
  }, []);

  const refreshWorkspace = useCallback(async () => {
    if (!tokenRef.current || document.hidden) return;
    try {
      const response = await fetch('/api/workspace');
      if (!response.ok) throw new Error('无法读取占用空间和备份状态');
      const info = await response.json();
      const usage = info.usage || {};
      setWorkspaceUsageText('占用空间 · ' + formatDiskBytes(usage.diskBytes ?? usage.bytes));
      setWorkspaceUsageTitle(info.workspaceRoot || '桌面 / KCG食品英文标签生成器');
      updateBackupUi(info.backup || {});
    } catch (err) {
      setWorkspaceUsageText('占用空间暂不可用');
      setWorkspaceUsageTitle(err.message);
      setWorkspaceBackupText('备份状态暂不可用');
      setWorkspaceBackupError(true);
    }
  }, [updateBackupUi]);

  const queueWorkspaceRefresh = useCallback(() => {
    clearTimeout(wsRef.current.refreshTimer);
    wsRef.current.refreshTimer = setTimeout(refreshWorkspace, 800);
  }, [refreshWorkspace]);

  const buildWorkspacePatch = useCallback(() => {
    const prods = productsRef.current;
    const idx = prods.length ? Math.max(0, Math.min(currentIndexRef.current, prods.length - 1)) : 0;
    return {
      draft: {
        ...wsRef.current.draftExtra,
        products: prods,
        current: idx,
        selectionKeys: Array.from(selectedKeysRef.current),
        componentSelection: {
          ...(wsRef.current.draftExtra?.componentSelection || {}),
          ...selectedComponentsRef.current,
        },
      },
      trash: draftTrashRef.current,
      preferences: {
        ...wsRef.current.preferences,
        splitRatio: splitRatioRef.current,
        drawerPinned: drawerPinnedRef.current,
      },
    };
  }, []);

  const setDraftUi = useCallback((text, error = false, pending = false) => {
    setWorkspaceDraftText(text);
    setWorkspaceDraftError(error);
    setWorkspaceDotState(error ? 'error' : pending ? 'pending' : 'ok');
    setWorkspaceDraftTitle(
      wsRef.current.conflict
        ? '当前窗口的草稿已单独保存在桌面文件夹；请刷新后核对其他窗口的新资料。'
        : error
        ? '页面中的修改仍保留着。点击此处重试；保存完成前请保持页面打开。'
        : '编辑草稿、回收站和界面设置保存在桌面软件文件夹；产品正式保存仍请点击“保存产品”。'
    );
  }, []);

  const flushWorkspace = useCallback(
    async ({ keepalive = false } = {}) => {
      const ws = wsRef.current;
      clearTimeout(ws.writeTimer);
      if (!ws.ready) return false;
      if (ws.writePromise) return ws.writePromise;
      if (!ws.conflict && ws.pending === ws.acknowledged) return true;
      if (ws.conflict && ws.pending === ws.conflictArchived) return false;

      ws.writePromise = (async () => {
        while (ws.conflict ? ws.pending !== ws.conflictArchived : ws.pending !== ws.acknowledged) {
          const submitted = ws.pending;
          const body = { patch: JSON.parse(submitted), revision: ws.revision };
          const canKeepalive = keepalive && new TextEncoder().encode(JSON.stringify(body)).byteLength < 60000;
          setDraftUi(ws.conflict ? '冲突草稿正在留档…' : '工作草稿保存中…', false, true);
          try {
            const state = await (
              await apiPost('/api/workspace/state', body, {
                fetchOptions: canKeepalive ? { keepalive: true } : {},
              })
            ).json();
            ws.revision = state.revision;
            ws.acknowledged = submitted;
            queueWorkspaceRefresh();
          } catch (error) {
            if (error.status === 409 && error.conflict && error.savedConflictTo) {
              ws.conflict = true;
              ws.conflictArchived = submitted;
              setDraftUi('版本冲突：草稿已留档，请刷新核对', true);
              setStatusMessage({
                text: `其他窗口已更新工作资料。当前窗口的修改已单独留档：${error.savedConflictTo}。请刷新后核对，避免覆盖新资料。`,
                error: true,
              });
              queueWorkspaceRefresh();
              continue;
            }
            setDraftUi('工作草稿保存失败，点击重试', true);
            setStatusMessage({
              text: `工作草稿尚未保存：${error.message}。请保持页面打开，右上角可点击重试。`,
              error: true,
            });
            return false;
          }
        }
        if (ws.conflict) {
          setDraftUi('版本冲突：草稿已留档，请刷新核对', true);
          return false;
        }
        setDraftUi('工作草稿已存入文件夹', false, false);
        return true;
      })();
      try {
        return await ws.writePromise;
      } finally {
        ws.writePromise = null;
      }
    },
    [apiPost, queueWorkspaceRefresh, setDraftUi]
  );

  const scheduleDraftSave = useCallback(() => {
    const ws = wsRef.current;
    if (!ws.ready) return;
    clearTimeout(ws.writeTimer);
    ws.writeTimer = setTimeout(() => {
      const next = JSON.stringify(buildWorkspacePatch());
      if (next === ws.pending) return;
      ws.pending = next;
      if (next === ws.acknowledged && !ws.conflict) {
        setDraftUi('工作草稿已存入文件夹', false, false);
        return;
      }
      setDraftUi(ws.conflict ? '冲突草稿正在留档…' : '工作草稿待保存…', false, true);
      flushWorkspace();
    }, 600);
  }, [buildWorkspacePatch, flushWorkspace, setDraftUi]);

  // Preview pipeline
  const runPreview = useCallback(
    async (rev, targetRow, compId) => {
      if (!targetRow) {
        setPreviewPages([]);
        setPreviewPageIndex(0);
        setPreviewStale(false);
        return;
      }
      try {
        let workingRow = structuredClone(targetRow);
        const targets = isCombo(workingRow) ? componentRows(workingRow) : [workingRow];
        let convertedAny = false;
        let latestNote = '';

        for (const record of targets.filter((item) => item.ChinaNutritionEnabled === 'YES')) {
          let conversion;
          try {
            conversion = await (await apiPost('/api/convert-nutrition', record)).json();
          } catch (e) {
            throw new Error((isCombo(workingRow) ? (record.ComponentChineseName || record.ComponentName) + ': ' : '') + e.message);
          }
          if (rev !== previewRevRef.current) return;
          convertedAny = true;
          if (isCombo(workingRow)) {
            const list = componentRows(workingRow);
            const found = list.find((c) => c.id === record.id);
            if (found) Object.assign(found, conversion.updates);
            workingRow.Components = JSON.stringify(list);
          } else {
            Object.assign(workingRow, conversion.updates);
          }
          if (!isCombo(workingRow) || getActiveComponent(workingRow, compId)?.id === record.id) {
            latestNote =
              `按 ${conversion.grams}g ${conversion.basis === 'package' ? '整包' : '每份'}换算，系数 ${
                conversion.grams / 100
              }。Calories = kJ ÷ 4.184 × 系数；已换算 ${conversion.converted.length} 项。` +
              (conversion.missing.length
                ? ' 以下项目使用英文区数值，空白按 0：' +
                  conversion.missing.map((k) => NUTRIENT_LABELS[k]).join('、') +
                  '。'
                : '') +
              ' 关闭自动换算后可手动调整。';
          }
        }

        if (convertedAny) {
          setConversionNote(latestNote);
          skipNextPreviewRef.current = true;
          setProducts((prev) =>
            prev.map((p, idx) => (idx === currentIndexRef.current ? workingRow : p))
          );
        } else {
          const activeRec = isCombo(workingRow) ? getActiveComponent(workingRow, compId) : workingRow;
          if (activeRec?.ChinaNutritionEnabled !== 'YES') {
            setConversionNote('自动换算已关闭，可以直接编辑英文数据。中国原始数值仍会随产品保存。');
          }
        }

        const result = await (await apiPost('/api/preview', workingRow)).json();
        if (rev !== previewRevRef.current) return;
        const pages = previewPageSources(result);
        setPreviewPages(pages);
        setPreviewPageIndex((idx) => Math.max(0, Math.min(idx, Math.max(0, pages.length - 1))));
        setPreviewStale(false);
        setStatusMessage({
          text: (result.warnings || []).join('\n') || '标签排版完成',
          error: false,
        });
      } catch (e) {
        if (rev !== previewRevRef.current) return;
        setConversionNote((prev) =>
          (isCombo(targetRow) ? getActiveComponent(targetRow, compId) : targetRow)?.ChinaNutritionEnabled === 'YES'
            ? '请检查换算依据和数值；' + e.message
            : prev
        );
        setPreviewPages([]);
        setPreviewPageIndex(0);
        setPreviewStale(false);
        setStatusMessage({ text: e.message, error: true });
      }
    },
    [apiPost]
  );

  const schedulePreview = useCallback(
    (targetRow, compId) => {
      clearTimeout(previewTimerRef.current);
      previewRevRef.current += 1;
      const rev = previewRevRef.current;
      previewTimerRef.current = setTimeout(() => {
        setPreviewStale(true);
        runPreview(rev, targetRow, compId);
      }, 220);
    },
    [runPreview]
  );

  // Trigger preview whenever active product reference or index changes
  useEffect(() => {
    if (!schema || !wsRef.current.ready) return;
    scheduleDraftSave();
    if (skipNextPreviewRef.current) {
      skipNextPreviewRef.current = false;
      return;
    }
    schedulePreview(currentProduct, selectedComponentId);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [currentProduct, currentIndex, schema]);

  // Keep styleTarget valid when switching product/mode
  useEffect(() => {
    if (!currentProduct) return;
    if (isCombo(currentProduct)) {
      const comp = getActiveComponent(currentProduct, selectedComponentId);
      if (comp && !styleTarget.startsWith('Components.')) {
        setStyleTarget(componentField(comp.id, 'ComponentName'));
      }
    } else if (styleTarget.startsWith('Components.')) {
      setStyleTarget('ProductName');
    }
  }, [currentIndex, currentProduct?.LabelMode, selectedComponentId]);

  // Reset preview mode & validation error reveal when switching products
  useEffect(() => {
    setShowMissingErrors(false);
    const sess = currentProduct ? ocrSessionsRef.current.get(currentProduct) : null;
    if (!sess) {
      setPreviewMode('label');
      setActiveOcrField(null);
      setActiveSourceImageId(null);
      setSourceCaption('');
    } else {
      setActiveSourceImageId(sess.images?.[0]?.id || null);
    }
  }, [currentIndex, currentProduct]);

  // Startup initialization
  useEffect(() => {
    if (window.location.protocol === 'file:') {
      setStartupErr(
        '请双击桌面「KCG食品英文标签生成器 / 启动软件.command」或「启动软件-Windows.bat」启动软件。此 HTML 文件不能单独运行。'
      );
      return;
    }

    let pollTimer;
    const init = async () => {
      const sRes = await fetch('/api/schema');
      if (!sRes.ok) throw new Error('本地服务未就绪');
      const sData = await sRes.json();
      tokenRef.current = sData.token;
      setSchema(sData);

      // Workspace state + legacy migration
      const wsRes = await fetch('/api/workspace/state');
      if (!wsRes.ok) throw new Error('无法读取桌面工作草稿和界面设置');
      let state = await wsRes.json();

      const legacy = {};
      const legacyRaw = new Map();
      for (const [key, kind] of [
        ['food-label-draft-v2', 'draft'],
        ['food-label-trash-v1', 'trash'],
        ['food-label-workspace-widths-v1', 'preferences'],
      ]) {
        let raw;
        try {
          raw = localStorage.getItem(key);
        } catch {
          continue;
        }
        if (raw == null) continue;
        legacyRaw.set(key, raw);
        let parsed;
        try {
          parsed = JSON.parse(raw);
        } catch {
          parsed = raw;
        }
        legacy[kind] = kind === 'preferences' ? { workspaceWidths: parsed } : parsed;
      }
      if (legacyRaw.size) {
        const migrated = await (await apiRequest('/api/workspace/migrate', { legacy }, tokenRef)).json();
        if (!migrated.state || !migrated.legacyArchive) {
          throw new Error('旧浏览器资料的留档尚未确认，已停止迁移以保护资料');
        }
        state = migrated.state;
        for (const [key, raw] of legacyRaw) {
          try {
            if (localStorage.getItem(key) === raw) localStorage.removeItem(key);
          } catch {}
        }
        if (migrated.warning) {
          setMigrationNotice(`${migrated.warning}；旧资料留档：${migrated.legacyArchive}`);
        }
      }

      const prefs = state.preferences && typeof state.preferences === 'object' ? state.preferences : {};
      wsRef.current.revision = state.revision || 0;
      wsRef.current.preferences = prefs;
      wsRef.current.draftExtra = state.draft && typeof state.draft === 'object' ? state.draft : {};
      if (typeof prefs.splitRatio === 'number' && prefs.splitRatio >= 0.3 && prefs.splitRatio <= 0.7) {
        setSplitRatio(prefs.splitRatio);
      }
      if (typeof prefs.drawerPinned === 'boolean') {
        setDrawerPinned(prefs.drawerPinned);
      }

      const initTrash = Array.isArray(state.trash) ? state.trash : [];
      setDraftTrash(initTrash);
      wsRef.current.acknowledged = JSON.stringify({
        draft: state.draft ?? null,
        trash: initTrash,
        preferences: prefs,
      });

      const pRes = await fetch('/api/products');
      if (!pRes.ok) throw new Error('已保存产品读取失败');
      const library = (await pRes.json()).products || [];

      const tRes = await fetch('/api/products/trash');
      if (!tRes.ok) throw new Error('回收站读取失败');
      const deleted = (await tRes.json()).products || [];
      const deletedIds = new Set(deleted.map((p) => p._savedId));
      const deletedSkus = new Set(deleted.map((p) => p.SKU));

      for (const row of library) {
        savedSignaturesRef.current.set(row._savedId, signature(row, sData));
      }

      let merged = [...library];
      let initCurrent = 0;
      const draft = state.draft;
      if (draft && Array.isArray(draft.products)) {
        const selected = draft.products[draft.current || 0];
        for (const row of draft.products) {
          if (deletedIds.has(row._savedId) || (!row._savedId && deletedSkus.has(row.SKU))) continue;
          const idx = merged.findIndex((p) => (row._savedId ? p._savedId === row._savedId : p.SKU === row.SKU));
          if (idx < 0) merged.push(row);
          else if (row._savedId && row._savedRevision === merged[idx]._savedRevision) merged[idx] = row;
        }
        initCurrent = Math.max(0, merged.findIndex((p) => p.SKU === selected?.SKU));
      }
      if (!merged.length && !draft && !deleted.length) {
        merged = [structuredClone(sData.sample)];
      }

      const initSel = new Set();
      if (Array.isArray(draft?.selectionKeys)) {
        for (const key of draft.selectionKeys) {
          if (typeof key === 'string') initSel.add(key);
        }
      }
      const initComps = {};
      for (const row of merged) {
        const cId = draft?.componentSelection?.[row._savedId || row.SKU];
        if (cId) initComps[row._savedId || row.SKU] = cId;
      }

      productsRef.current = merged;
      currentIndexRef.current = initCurrent;
      selectedKeysRef.current = initSel;
      selectedComponentsRef.current = initComps;

      setProducts(merged);
      setCurrentIndex(initCurrent);
      setSelectedKeys(initSel);
      setSelectedComponents(initComps);

      wsRef.current.ready = true;
      setDraftUi('工作草稿已存入文件夹', false, false);
      refreshWorkspace();
      pollTimer = setInterval(() => {
        if (!document.hidden) refreshWorkspace();
      }, 15000);
    };

    init().catch((e) => {
      setStartupErr(`无法加载产品资料：${e.message}。请检查本地服务后刷新页面；已保存的资料不会被清空。`);
    });

    const onVisibility = () => {
      if (document.hidden) {
        if (wsRef.current.ready) flushWorkspace({ keepalive: true });
      } else {
        refreshWorkspace();
        if (wsRef.current.pending !== wsRef.current.acknowledged && !wsRef.current.conflict) {
          flushWorkspace();
        }
      }
    };
    const onBeforeUnload = (event) => {
      if (!wsRef.current.ready) return;
      const unresolved = wsRef.current.conflict
        ? wsRef.current.pending !== wsRef.current.conflictArchived
        : wsRef.current.pending !== wsRef.current.acknowledged;
      if (unresolved || wsRef.current.writePromise) {
        flushWorkspace({ keepalive: true });
        event.preventDefault();
        event.returnValue = '';
      }
    };
    document.addEventListener('visibilitychange', onVisibility);
    window.addEventListener('beforeunload', onBeforeUnload);
    return () => {
      clearInterval(pollTimer);
      document.removeEventListener('visibilitychange', onVisibility);
      window.removeEventListener('beforeunload', onBeforeUnload);
    };
  }, [flushWorkspace, refreshWorkspace, setDraftUi]);

  // Keyboard shortcuts: Ctrl+S save, Alt+ArrowUp/Down switch product, Esc close popovers/drawer
  const saveCurrentProductRef = useRef(null);
  useEffect(() => {
    const onKeyDown = (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') {
        e.preventDefault();
        saveCurrentProductRef.current?.(false);
      } else if (e.altKey && e.key === 'ArrowUp') {
        e.preventDefault();
        setCurrentIndex((i) => Math.max(0, i - 1));
      } else if (e.altKey && e.key === 'ArrowDown') {
        e.preventDefault();
        setCurrentIndex((i) => Math.min(productsRef.current.length - 1, i + 1));
      } else if (e.key === 'Escape') {
        setFormatOpen(false);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  // Mutate current product helper
  const updateCurrentProduct = useCallback((updater) => {
    setProducts((prev) =>
      prev.map((row, idx) => {
        if (idx !== currentIndexRef.current) return row;
        const oldKey = selectionKey(row);
        const cloned = structuredClone(row);
        // Preserve OCR WeakMap association across immutable clone
        const existingOcr = ocrSessionsRef.current.get(row);
        updater(cloned);
        if (existingOcr) ocrSessionsRef.current.set(cloned, existingOcr);
        const newKey = selectionKey(cloned);
        if (oldKey !== newKey && selectedKeysRef.current.has(oldKey)) {
          setSelectedKeys((s) => {
            const next = new Set(s);
            next.delete(oldKey);
            next.add(newKey);
            return next;
          });
        }
        return cloned;
      })
    );
  }, []);

  const handleFieldChange = useCallback(
    (name, value) => {
      setSaveNotice((prev) => (prev && prev.kind !== 'missing' && prev.kind !== 'backup' ? null : prev));
      updateCurrentProduct((row) => {
        const { id, key } = splitField(name);
        if (id) {
          const list = componentRows(row);
          const item = list.find((c) => c.id === id);
          if (!item) return;
          const prevVal = item[key];
          item[key] = value;
          if (CHINA_MAP[key]) {
            item.ChinaNutritionEnabled = 'YES';
            if (value === '' && prevVal !== '' && prevVal != null) {
              const target = CHINA_MAP[key];
              item[target] = '';
              item[target + '_DV'] = '';
            }
          }
          row.Components = JSON.stringify(list);
        } else {
          const prevVal = row[key];
          row[key] = value;
          if (CHINA_MAP[key]) {
            row.ChinaNutritionEnabled = 'YES';
            if (value === '' && prevVal !== '' && prevVal != null) {
              const target = CHINA_MAP[key];
              row[target] = '';
              row[target + '_DV'] = '';
            }
          }
          const sess = ocrSessionsRef.current.get(row);
          const tr = sess?.translations?.find((t) => t.field === key);
          if (tr) tr.draftEn = String(value ?? '');
        }
      });
    },
    [updateCurrentProduct]
  );

  const handleSwitchLabelMode = useCallback(
    (nextMode) => {
      updateCurrentProduct((row) => {
        if ((row.LabelMode || 'single') === nextMode) return;
        row[isCombo(row) ? 'ComboProp65Placement' : 'SingleProp65Placement'] = JSON.stringify(placement(row, schema));
        if (nextMode === 'combo' && !componentRows(row).length) {
          row.Components = JSON.stringify([newComponent(schema, row, 1), newComponent(schema, {}, 2)]);
          row.ComboColumns = 'auto';
        }
        row.LabelMode = nextMode;
        let geometry = null;
        try {
          geometry = JSON.parse(row[nextMode === 'combo' ? 'ComboProp65Placement' : 'SingleProp65Placement'] || 'null');
        } catch {}
        if (!geometry) geometry = defaultPlacement(row, schema);
        row.Prop65X_mm = geometry.x;
        row.Prop65Y_mm = geometry.y;
        row.Prop65Width_mm = geometry.w;
      });
      if (nextMode === 'combo' && !openSections.includes('combo')) {
        setOpenSections((prev) => [...prev, 'combo']);
      }
    },
    [openSections, schema, updateCurrentProduct]
  );

  const handleSwitchPrintMode = useCallback(
    (name, value) => {
      handleFieldChange(name, value);
    },
    [handleFieldChange]
  );

  // Combo component operations
  const mutateComponents = useCallback(
    (fn) => {
      let nextSelectedId = null;
      updateCurrentProduct((row) => {
        const list = componentRows(row);
        nextSelectedId = fn(list, row);
        row.Components = JSON.stringify(list);
      });
      if (nextSelectedId && currentCompKey) {
        setSelectedComponents((prev) => ({ ...prev, [currentCompKey]: nextSelectedId }));
      }
    },
    [currentCompKey, updateCurrentProduct]
  );

  const handleAddComponent = () =>
    mutateComponents((list) => {
      if (list.length >= 16) return null;
      const item = newComponent(schema, {}, list.length + 1);
      list.push(item);
      return item.id;
    });

  const handleCopyComponent = () =>
    mutateComponents((list, row) => {
      if (list.length >= 16) return null;
      const curr = getActiveComponent(row, selectedComponentId);
      if (!curr) return null;
      const item = structuredClone(curr);
      item.id = crypto.randomUUID();
      const copyName = (key, suffix) => {
        const base = item[key] || 'Component';
        const used = new Set(list.map((c) => c[key]));
        let name = base + suffix;
        let n = 2;
        while (used.has(name)) name = `${base}${suffix} ${n++}`;
        return name;
      };
      item.ComponentName = copyName('ComponentName', ' Copy');
      if (item.ComponentChineseName) item.ComponentChineseName = copyName('ComponentChineseName', '（副本）');
      list.push(item);
      return item.id;
    });

  const handleMoveComponent = (dir) =>
    mutateComponents((list, row) => {
      const curr = getActiveComponent(row, selectedComponentId);
      const at = list.findIndex((c) => c.id === curr?.id);
      const target = at + dir;
      if (at < 0 || target < 0 || target >= list.length) return null;
      [list[at], list[target]] = [list[target], list[at]];
      return curr.id;
    });

  const handleDeleteComponent = () =>
    mutateComponents((list, row) => {
      if (list.length <= 1) return null;
      const curr = getActiveComponent(row, selectedComponentId);
      const at = list.findIndex((c) => c.id === curr?.id);
      if (at < 0) return null;
      list.splice(at, 1);
      return list[Math.min(at, list.length - 1)].id;
    });

  const handleRollupAllergens = () => {
    let summaryMsg = '';
    updateCurrentProduct((row) => {
      const list = componentRows(row);
      const mergeKey = (key) => {
        const seen = new Set();
        const out = [];
        for (const c of list) {
          for (const part of String(c[key] || '')
            .split(/[,，、;；]/)
            .map((s) => s.trim())
            .filter(Boolean)) {
            const norm = part.toLowerCase();
            if (!seen.has(norm)) {
              seen.add(norm);
              out.push(part);
            }
          }
        }
        return out.join(', ');
      };
      const contains = mergeKey('Contains');
      const mayContain = mergeKey('MayContain');
      row.Contains = contains;
      row.MayContain = mayContain;
      if (contains || mayContain) row.AllergenEnabled = 'YES';
      summaryMsg =
        contains || mayContain ? '已从各口味/料包汇总过敏源并开启过敏源提醒。' : '各口味/料包暂未填写过敏源。';
    });
    antdMessage.info(summaryMsg);
  };

  // Focus missing field
  const focusMissingField = useCallback(
    (cycle = false) => {
      const row = productsRef.current[currentIndexRef.current];
      const names = missingFieldInputNames(row, selectedComponentId);
      if (!names.length) return false;
      setShowMissingErrors(true);
      const activeName = document.activeElement?.getAttribute?.('name');
      const idx = cycle && activeName ? names.indexOf(activeName) : -1;
      const targetName = names[(idx + 1) % names.length];

      setOpenSections(['basic', 'combo', 'origin', 'allergen', 'nutrition', 'prop65']);
      setHighlightedField(targetName);
      setTimeout(() => setHighlightedField(''), 1800);
      requestAnimationFrame(() => {
        const el = editorBodyRef.current?.querySelector(`[data-field-name="${CSS.escape(targetName)}"]`);
        if (el) {
          el.scrollIntoView({ behavior: 'smooth', block: 'center' });
          el.querySelector('input,textarea,select')?.focus({ preventScroll: true });
        }
      });
      return true;
    },
    [selectedComponentId]
  );

  // Save product / draft
  const saveCurrentProduct = useCallback(
    async (draft = false) => {
      const row = productsRef.current[currentIndexRef.current];
      if (!row || !schema) return;
      if (!draft) {
        const missing = missingRequiredFields(row, selectedComponentId);
        if (missing.length) {
          setSaveNotice({
            text: `请先补齐必填项：${missing.map((m) => m.label).join('、')}（或点击「保存草稿」暂存）`,
            error: true,
            kind: 'missing',
          });
          focusMissingField(false);
          return;
        }
      }
      const submitted = structuredClone(row);
      const before = signature(row, schema);
      setSavingState(draft ? 'draft' : 'product');
      try {
        const result = await (
          await apiPost('/api/products/save', {
            row: submitted,
            product: submitted,
            id: submitted._savedId || null,
            revision: submitted._savedRevision ?? null,
            draft,
          })
        ).json();
        const saved = result.product;
        savedSignaturesRef.current.set(saved._savedId, signature(saved, schema));
        const existingOcr = ocrSessionsRef.current.get(row);
        if (existingOcr) ocrSessionsRef.current.set(saved, existingOcr);

        const idx = currentIndexRef.current;
        setProducts((prev) =>
          prev.map((item, i) => {
            if (i !== idx) return item;
            if (signature(item, schema) === before) return saved;
            return {
              ...item,
              RecordStatus: saved.RecordStatus,
              _savedId: saved._savedId,
              _savedRevision: saved._savedRevision,
              _savedAt: saved._savedAt,
            };
          })
        );

        const oldKey = selectionKey(row);
        const newKey = selectionKey(saved);
        if (oldKey !== newKey && selectedKeysRef.current.has(oldKey)) {
          setSelectedKeys((s) => {
            const next = new Set(s);
            next.delete(oldKey);
            next.add(newKey);
            return next;
          });
        }

        queueWorkspaceRefresh();
        updateBackupUi(result.backup || {});

        const baseText = draft
          ? `${saved.SKU} 草稿已保存（补齐必填项并点击「保存产品」后即可导出正式 PDF）`
          : `${saved.SKU} 已保存到本地资料库`;
        if (result.backup?.healthy === false) {
          setSaveNotice({ text: `${baseText}；自动备份失败：${result.backup.error}`, error: true, kind: 'backup' });
        } else {
          setSaveNotice({ text: baseText, error: false, kind: '' });
          antdMessage.success(draft ? '草稿已保存' : '产品已保存');
        }
      } catch (e) {
        setSaveNotice({ text: `${draft ? '保存草稿失败' : '保存失败'}：${e.message}`, error: true, kind: '' });
        if (!draft && missingRequiredFields(row, selectedComponentId).length) focusMissingField(false);
      } finally {
        setSavingState(null);
      }
    },
    [apiPost, focusMissingField, queueWorkspaceRefresh, schema, selectedComponentId, updateBackupUi]
  );
  saveCurrentProductRef.current = saveCurrentProduct;

  // Text style updates
  const handleUpdateTextStyle = (patch) => {
    const row = productsRef.current[currentIndexRef.current];
    if (!row) return;
    const min = readablePrint(row) ? 6 : 1;
    if (patch.size !== undefined && patch.size !== '') {
      const n = Number(patch.size);
      if (!Number.isFinite(n) || n < min || n > 72) {
        setStatusMessage({ text: `字号请输入 ${min}–72 pt`, error: true });
        return;
      }
    }
    updateCurrentProduct((draftRow) => {
      const { id, key } = splitField(styleTarget);
      const map = getStyles(draftRow, styleTarget);
      const curr = { ...(map[key] || { mode: 'multi' }) };
      if ('font' in patch) {
        if (patch.font) curr.font = patch.font;
        else delete curr.font;
      }
      if ('size' in patch) {
        if (patch.size !== '' && patch.size != null) curr.size = Number(patch.size);
        else delete curr.size;
      }
      if ('bold' in patch) {
        if (patch.bold === 'yes') curr.bold = true;
        else if (patch.bold === 'no') curr.bold = false;
        else delete curr.bold;
      }
      if ('mode' in patch) {
        curr.mode = patch.mode;
      }
      map[key] = curr;
      if (id) {
        const list = componentRows(draftRow);
        const item = list.find((c) => c.id === id);
        if (item) {
          item.TextStyles = JSON.stringify(map);
          draftRow.Components = JSON.stringify(list);
        }
      } else {
        draftRow.TextStyles = JSON.stringify(map);
      }
    });
  };

  const handleResetTextStyle = () => {
    updateCurrentProduct((draftRow) => {
      const { id, key } = splitField(styleTarget);
      const map = getStyles(draftRow, styleTarget);
      delete map[key];
      if (id) {
        const list = componentRows(draftRow);
        const item = list.find((c) => c.id === id);
        if (item) {
          item.TextStyles = JSON.stringify(map);
          draftRow.Components = JSON.stringify(list);
        }
      } else {
        draftRow.TextStyles = JSON.stringify(map);
      }
    });
  };

  const handleSelectPreviewField = (key) => {
    const { id } = splitField(key);
    if (id && isCombo(currentProduct) && currentCompKey) {
      setSelectedComponents((prev) => ({ ...prev, [currentCompKey]: id }));
    }
    setStyleTarget(styleKey(key));
    setFormatOpen(true);
    setOpenSections(['basic', 'combo', 'origin', 'allergen', 'nutrition', 'prop65']);
    setHighlightedField(key);
    setTimeout(() => setHighlightedField(''), 1800);
    requestAnimationFrame(() => {
      const el = editorBodyRef.current?.querySelector(`[data-field-name="${CSS.escape(key)}"]`);
      if (el) {
        el.scrollIntoView({ behavior: 'smooth', block: 'center' });
        el.querySelector('input,textarea,select')?.focus({ preventScroll: true });
      }
    });
  };

  // Label size & Prop 65 placement
  const handleApplySize = (w, h) => {
    if (!Number.isFinite(w) || !Number.isFinite(h) || w < 20 || h < 20 || w > 300 || h > 300) {
      setStatusMessage({ text: '标签宽高请输入 20–300 mm', error: true });
      return;
    }
    const aspect = schema?.prop65Aspect || 0.4;
    updateCurrentProduct((row) => {
      const old = dimensions(row);
      const g = placement(row, schema);
      const oldSide = Math.min(old.w, old.h);
      const side = Math.min(w, h);
      const ratio = side / oldSide;
      const resizeGeometry = (value) => {
        const next = { ...value };
        next.w = Math.min(next.w * ratio, w, h / aspect);
        next.x = clamped(((next.x - (old.w - oldSide) / 2) * ratio) + (w - side) / 2, 0, w - next.w);
        next.y = clamped(((next.y - (old.h - oldSide) / 2) * ratio) + (h - side) / 2, 0, h - next.w * aspect);
        return next;
      };
      for (const k of ['SingleProp65Placement', 'ComboProp65Placement']) {
        if (row[k]) {
          try {
            row[k] = JSON.stringify(resizeGeometry(JSON.parse(row[k])));
          } catch {}
        }
      }
      row.LabelWidth_mm = w;
      row.LabelHeight_mm = h;
      const nextG = resizeGeometry(g);
      row.Prop65X_mm = nextG.x;
      row.Prop65Y_mm = nextG.y;
      row.Prop65Width_mm = nextG.w;
    });
  };

  const handleChangeProp65 = (g) => {
    updateCurrentProduct((row) => {
      row.Prop65X_mm = g.x;
      row.Prop65Y_mm = g.y;
      row.Prop65Width_mm = g.w;
    });
  };

  const handleResetProp65 = () => {
    updateCurrentProduct((row) => {
      const d = defaultPlacement(row, schema);
      row.Prop65X_mm = d.x;
      row.Prop65Y_mm = d.y;
      row.Prop65Width_mm = d.w;
    });
  };

  // Export & Print
  const showExported = (result) => {
    const path = result.savedTo;
    const name = path.split(/[\\/]/).pop();
    setExportLocation({ path, name, isPdf: name.toLowerCase().endsWith('.pdf') });
    setExportOpenStatus(null);
  };

  const guardDraftExport = (rows) => {
    const drafts = rows.filter((r) => r && r.RecordStatus === 'draft');
    if (!drafts.length) return true;
    const msg = `存在草稿状态产品（${drafts
      .map((d) => d.SKU || '未命名')
      .slice(0, 5)
      .join('、')}），请先补齐必填项并点击「保存产品」转为正式版后再导出 PDF。`;
    setStatusMessage({ text: msg, error: true });
    antdMessage.warning(msg);
    return false;
  };

  const runDownload = async (format, rows) => {
    if (busy || !rows.length) return;
    setBusy(true);
    try {
      const result = await (await apiPost('/api/prepare', { format, rows })).json();
      if (!result.savedTo) throw new Error('本地导出留档尚未确认');
      showExported(result);
      setStatusMessage({ text: '导出完成，文件位置见下方。', error: false });
      antdMessage.success('导出完成');
      queueWorkspaceRefresh();
    } catch (e) {
      setStatusMessage({ text: e.message, error: true });
      antdMessage.error(e.message);
    } finally {
      setBusy(false);
    }
  };

  const handleOpenExportFile = async (path) => {
    try {
      const res = await (await apiPost('/api/workspace/open-export', { path })).json();
      setExportOpenStatus({ text: res.message || '已打开', error: false });
    } catch (e) {
      setExportOpenStatus({ text: e.message, error: true });
    }
  };

  const handleRevealExportFile = async (path) => {
    try {
      const res = await (await apiPost('/api/workspace/reveal-export', { path })).json();
      setExportOpenStatus({ text: res.message || '已打开文件夹', error: false });
    } catch (e) {
      setExportOpenStatus({ text: e.message, error: true });
    }
  };

  const handlePrintCurrent = async () => {
    if (busy || !currentProduct) return;
    if (!guardDraftExport([currentProduct])) return;
    setBusy(true);
    setStatusMessage({ text: '正在准备打印预览…', error: false });
    try {
      const row = structuredClone(currentProduct);
      const dim = dimensions(row);
      const [previewData, ticket] = await Promise.all([
        apiPost('/api/preview', row).then((r) => r.json()),
        apiPost('/api/prepare', { format: 'pdf', rows: [row] }).then((r) => r.json()),
      ]);
      const sources = previewPageSources(previewData);
      if (!sources.length) throw new Error('没有可打印的标签页面');
      if (ticket.savedTo) showExported(ticket);
      const printedPages = sources.map((source) => {
        const svg = new DOMParser().parseFromString(source, 'image/svg+xml');
        svg.querySelectorAll('#prop65-outline,#prop65-resize').forEach((node) => node.remove());
        return '<section class="print-label">' + new XMLSerializer().serializeToString(svg.documentElement) + '</section>';
      });
      const srcdoc =
        '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title>标签打印</title><link rel="stylesheet" href="/assets/fonts.css"><style>@page{size:' +
        dim.w +
        'mm ' +
        dim.h +
        'mm;margin:0}html,body{margin:0;padding:0;width:' +
        dim.w +
        'mm;background:white}.print-label{display:block;width:' +
        dim.w +
        'mm;height:' +
        dim.h +
        'mm;margin:0;padding:0;break-inside:avoid;page-break-inside:avoid;break-after:page;page-break-after:always}.print-label:last-child{break-after:auto;page-break-after:auto}svg{display:block;width:100%;height:100%}*{print-color-adjust:exact;-webkit-print-color-adjust:exact}</style></head><body>' +
        printedPages.join('') +
        '</body></html>';
      setPrintModalData({ dim, srcdoc, savedTo: ticket.savedTo });
      queueWorkspaceRefresh();
    } catch (e) {
      setStatusMessage({ text: '无法准备打印：' + e.message, error: true });
    } finally {
      setBusy(false);
    }
  };

  // Excel import & template
  const mergeIncoming = (rows) => {
    setProducts((prev) => {
      const map = new Map(prev.map((p) => [p.SKU, p]));
      for (const row of rows) {
        const existing = map.get(row.SKU);
        map.set(
          row.SKU,
          existing
            ? { ...row, _savedId: existing._savedId, _savedRevision: existing._savedRevision, _savedAt: existing._savedAt }
            : row
        );
      }
      const next = Array.from(map.values());
      const firstIdx = Math.max(0, next.findIndex((p) => p.SKU === rows[0]?.SKU));
      setCurrentIndex(firstIdx);
      return next;
    });
  };

  const handleImportFile = async (file) => {
    try {
      const kind = file.name.toLowerCase().endsWith('.csv') ? 'csv' : 'xlsx';
      const bytes = await file.arrayBuffer();
      const extraHeaders = { 'X-Import-FileName': encodeURIComponent(file.name) };
      let previewData = null;
      try {
        previewData = await (await apiPost('/api/import/preview/' + kind, bytes, { raw: true, extraHeaders })).json();
      } catch {
        previewData = null;
      }
      if (previewData && Array.isArray(previewData.items)) {
        setImportDiffData({ previewData, fileName: file.name });
      } else {
        const data = await (await apiPost('/api/import/' + kind, bytes, { raw: true, extraHeaders })).json();
        mergeIncoming(data.products || []);
        queueWorkspaceRefresh();
        antdMessage.success(`已导入 ${(data.products || []).length} 款产品`);
      }
    } catch (e) {
      antdMessage.error(e.message);
    }
  };

  const handleDownloadTemplate = async () => {
    if (busy) return;
    setBusy(true);
    try {
      const result = await (await apiPost('/api/workspace/export-template', {})).json();
      if (!result.savedTo) throw new Error('模板保存尚未确认');
      showExported(result);
      antdMessage.success('导入模板已保存');
      queueWorkspaceRefresh();
    } catch (e) {
      antdMessage.error(e.message);
    } finally {
      setBusy(false);
    }
  };

  // Add / Delete / Trash
  const handleAddProduct = () => {
    if (!schema) return;
    const p = createEmptyProduct(schema, 'NEW-' + (products.length + 1));
    setProducts((prev) => [...prev, p]);
    setCurrentIndex(products.length);
    setMobileView('edit');
  };

  const executeDelete = async (rows) => {
    if (deletingProducts || !rows.length) return;
    setDeletingProducts(true);
    setDeleteConfirmRows(null);
    try {
      const focus = productsRef.current[currentIndexRef.current];
      const errors = [];
      let deleted = 0;
      const toRemove = new Set();
      const addedDraftTrash = [];
      for (const row of rows) {
        try {
          if (row._savedId) {
            await apiPost('/api/products/delete', { id: row._savedId, revision: row._savedRevision });
          } else {
            addedDraftTrash.push(structuredClone(row));
          }
          toRemove.add(row);
          deleted++;
        } catch (e) {
          errors.push(`${row.SKU}：${e.message}`);
        }
      }
      if (addedDraftTrash.length) {
        setDraftTrash((prev) => [...prev, ...addedDraftTrash]);
      }
      const nextProducts = productsRef.current.filter((p) => !toRemove.has(p));
      setProducts(nextProducts);
      setSelectedKeys((prev) => {
        const next = new Set(prev);
        for (const r of toRemove) next.delete(selectionKey(r));
        return next;
      });
      const nextIdx = nextProducts.includes(focus)
        ? nextProducts.indexOf(focus)
        : Math.max(0, Math.min(currentIndexRef.current, nextProducts.length - 1));
      setCurrentIndex(nextIdx);
      queueWorkspaceRefresh();
      const msg =
        `已移至回收站 ${deleted} 款产品` +
        (errors.length ? `；删除失败的产品已保留。\n${errors.join('\n')}` : '');
      if (errors.length) antdMessage.warning(msg);
      else antdMessage.success(msg);
    } catch (e) {
      antdMessage.error('删除失败：' + e.message);
    } finally {
      setDeletingProducts(false);
    }
  };

  const handleOpenTrash = async () => {
    try {
      const res = await fetch('/api/products/trash');
      if (!res.ok) throw new Error('无法读取回收站');
      setSavedTrash((await res.json()).products || []);
      setTrashModalOpen(true);
    } catch (e) {
      antdMessage.error(e.message);
    }
  };

  const handleRestoreTrashItem = async (row) => {
    if (productsRef.current.some((p) => p.SKU === row.SKU)) {
      throw new Error('列表已有相同 SKU，请先修改其 SKU 后恢复');
    }
    let restored = row;
    if (row._savedId) {
      restored = (await (await apiPost('/api/products/restore', { id: row._savedId })).json()).product;
      savedSignaturesRef.current.set(restored._savedId, signature(restored, schema));
    } else {
      setDraftTrash((prev) => prev.filter((p) => p !== row));
    }
    setProducts((prev) => [...prev, restored]);
    setCurrentIndex(productsRef.current.length);
    setSearchQuery('');
    setTrashModalOpen(false);
    queueWorkspaceRefresh();
    antdMessage.success('产品已恢复');
  };

  // Backup actions
  const handleBackupNow = async () => {
    setBackupBusy(true);
    try {
      if (!(await flushWorkspace())) throw new Error('请先处理工作草稿的保存提示，再备份最新修改');
      const result = await (await apiPost('/api/workspace/backup', {})).json();
      updateBackupUi(result.backup || {});
      if (result.backup?.healthy === false || result.backup?.error) {
        throw new Error(result.backup.error || '备份未完成');
      }
      antdMessage.success('备份已保存到桌面软件文件夹 / 备份');
      await refreshWorkspace();
    } catch (e) {
      antdMessage.error('备份失败：' + e.message);
    } finally {
      setBackupBusy(false);
    }
  };

  const handleRestoreProductFromBackup = async (backupId, row) => {
    if (!(await flushWorkspace())) throw new Error('当前工作草稿尚未保存，请重试');
    const result = await (
      await apiPost('/api/workspace/restore-product', {
        id: backupId,
        productId: row._savedId,
        revision: row._currentRevision ?? null,
      })
    ).json();
    const saved = result.product;
    savedSignaturesRef.current.set(saved._savedId, signature(saved, schema));
    setProducts((prev) => {
      const idx = prev.findIndex((item) => item._savedId === saved._savedId || (!item._savedId && item.SKU === saved.SKU));
      if (idx >= 0) {
        setCurrentIndex(idx);
        return prev.map((item, i) => (i === idx ? saved : item));
      }
      setCurrentIndex(prev.length);
      return [...prev, saved];
    });
    updateBackupUi(result.backup || {});
    queueWorkspaceRefresh();
    return result.backup?.healthy === false
      ? `产品已恢复，但后续备份失败：${result.backup.error}`
      : result.message || '产品已恢复';
  };

  const handleRestoreDraftFromBackup = async (backupId) => {
    if (!(await flushWorkspace())) throw new Error('当前工作草稿尚未保存，请重试');
    const result = await (
      await apiPost('/api/workspace/restore-draft', { id: backupId, revision: wsRef.current.revision })
    ).json();
    const state = result.state;
    wsRef.current.revision = state.revision;
    wsRef.current.preferences = state.preferences || {};
    wsRef.current.draftExtra = state.draft || {};
    setDraftTrash(state.trash || []);
    const incoming = state.draft?.products || [];
    const mergedMap = new Map(productsRef.current.map((r) => [r._savedId ? 'id:' + r._savedId : 'sku:' + r.SKU, r]));
    for (const r of incoming) mergedMap.set(r._savedId ? 'id:' + r._savedId : 'sku:' + r.SKU, r);
    const nextProds = Array.from(mergedMap.values());
    setProducts(nextProds);
    const sel = incoming[state.draft?.current || 0];
    setCurrentIndex(Math.max(0, nextProds.findIndex((r) => r.SKU === sel?.SKU)));
    setSelectedKeys(new Set(state.draft?.selectionKeys || []));
    updateBackupUi(result.backup || {});
    queueWorkspaceRefresh();
    return result.backup?.healthy === false
      ? `草稿已恢复，但后续备份失败：${result.backup.error}`
      : result.message || '草稿已恢复';
  };

  // OCR application & translation review
  const handleApplyOcrResult = (
    result,
    photos = [],
    { mode = 'current', targetSku = null, fillBlankOnly = false } = {}
  ) => {
    if (!schema) return;

    if (ocrTargetComponentId) {
      const currentRow = productsRef.current[currentIndexRef.current];
      const targetComp = currentRow && isCombo(currentRow)
        ? componentRows(currentRow).find((c) => c.id === ocrTargetComponentId)
        : null;
      if (!targetComp) {
        setOcrModalOpen(false);
        setOcrTargetComponentId(null);
        return;
      }

      const COMPONENT_FIELD_MAP = {
        ProductName: 'ComponentName',
        ChineseName: 'ComponentChineseName',
        NetWeight: 'NetWeight',
        Ingredients: 'Ingredients',
        Contains: 'Contains',
        MayContain: 'MayContain',
      };
      const fields = result.fields || {};
      const rawTranslations = Array.isArray(result.translations) ? result.translations : [];
      const isBlankCompField = (compKey) => !String(targetComp[compKey] ?? '').trim();
      const updates = {};
      const updatedBasicKeys = new Set();
      const updatedNutrientKeys = new Set();
      let hasChinaNutrition = false;

      for (const [key, meta] of Object.entries(fields)) {
        if (!meta || meta.status === 'missing' || meta.value === null || meta.value === undefined) continue;
        const valStr = String(meta.value).trim();
        if (!valStr) continue;
        const compKey = COMPONENT_FIELD_MAP[key];
        if (compKey) {
          if (fillBlankOnly && !isBlankCompField(compKey)) continue;
          updates[compKey] = String(meta.value);
          updatedBasicKeys.add(compKey);
        } else if (CHINA_MAP[key]) {
          if (fillBlankOnly && !isBlankCompField(key)) continue;
          updates[key] = String(meta.value);
          hasChinaNutrition = true;
          updatedNutrientKeys.add(key);
        }
      }

      for (const t of rawTranslations) {
        const compKey = COMPONENT_FIELD_MAP[t.field];
        if (!compKey) continue;
        const suggested = String(t.suggestedEn ?? '').trim();
        const usable = Boolean(suggested) && !suggested.includes('[未译:');
        if (usable && (!fillBlankOnly || isBlankCompField(compKey))) {
          updates[compKey] = suggested;
          updatedBasicKeys.add(compKey);
        }
      }

      if (hasChinaNutrition) {
        updates.ChinaNutritionEnabled = 'YES';
        const nutrition = result.nutrition || {};
        const servingSize = nutrition.servingSize ?? nutrition.serving_size;
        if (
          nutrition.basis === 'per_serving' &&
          servingSize !== null &&
          servingSize !== undefined &&
          String(servingSize).trim() !== ''
        ) {
          updates.ChinaServingBasis = 'serving';
          if (!fillBlankOnly || isBlankCompField('ServingSize')) {
            updates.ServingSize = String(servingSize).trim();
          }
        } else if (!targetComp.ChinaServingBasis) {
          updates.ChinaServingBasis = 'package';
        }
      }

      const targetId = ocrTargetComponentId;
      if (Object.keys(updates).length > 0) {
        mutateComponents((list) => {
          const item = list.find((c) => c.id === targetId);
          if (!item) return null;
          Object.assign(item, updates);
          return item.id;
        });
      }

      const compLabel =
        updates.ComponentChineseName ||
        updates.ComponentName ||
        targetComp.ComponentChineseName ||
        targetComp.ComponentName ||
        '未命名口味';
      const totalUpdated = updatedBasicKeys.size + updatedNutrientKeys.size;
      const parts = [];
      if (updatedBasicKeys.size) parts.push(`${updatedBasicKeys.size} 项基础字段`);
      if (updatedNutrientKeys.size) parts.push(`${updatedNutrientKeys.size} 项营养成分`);
      antdMessage.success(
        totalUpdated > 0
          ? `已向口味「${compLabel}」${fillBlankOnly ? '补全' : '写入'} ${totalUpdated} 项字段（${parts.join('、')}）`
          : `口味「${compLabel}」未覆盖已有字段（均为非空或无新增项）`
      );
      setOcrModalOpen(false);
      setOcrTargetComponentId(null);
      return;
    }

    let targetIndex = currentIndexRef.current;
    let nextProducts = [...productsRef.current];
    let targetRow;
    let existingSession = null;

    if (mode === 'new') {
      targetRow = createEmptyProduct(schema, 'OCR-' + (nextProducts.length + 1));
      nextProducts.push(targetRow);
      targetIndex = nextProducts.length - 1;
    } else if (mode === 'sku' && targetSku) {
      const idx = nextProducts.findIndex((p) => p.SKU === targetSku);
      if (idx >= 0) targetIndex = idx;
      existingSession = ocrSessionsRef.current.get(nextProducts[targetIndex]) || null;
      targetRow = structuredClone(nextProducts[targetIndex]);
      nextProducts[targetIndex] = targetRow;
    } else {
      existingSession = ocrSessionsRef.current.get(nextProducts[targetIndex]) || null;
      targetRow = structuredClone(nextProducts[targetIndex]);
      nextProducts[targetIndex] = targetRow;
    }
    if (!targetRow) return;

    const fields = result.fields || {};
    let hasChinaNutrition = false;
    let updatedBasicCount = 0;
    let updatedNutrientCount = 0;
    const isBlankField = (key) => !String(targetRow[key] ?? '').trim();

    for (const [key, meta] of Object.entries(fields)) {
      if (!meta || meta.status === 'missing' || meta.value === null || meta.value === undefined) continue;
      const valStr = String(meta.value).trim();
      if (!valStr) continue;
      if (schema.fields.includes(key)) {
        if (fillBlankOnly && !isBlankField(key)) continue;
        targetRow[key] = String(meta.value);
        if (CHINA_MAP[key]) {
          hasChinaNutrition = true;
          updatedNutrientCount += 1;
        } else {
          updatedBasicCount += 1;
        }
      }
    }
    if (hasChinaNutrition) {
      targetRow.ChinaNutritionEnabled = 'YES';
      if (!targetRow.ChinaServingBasis) targetRow.ChinaServingBasis = 'package';
    }

    const incomingImages = (result.images || [])
      .map((info) => {
        const local = (photos || []).find((p) => p.id === info.id);
        return {
          ...info,
          dataUrl: info.uprightDataUrl || local?.dataUrl || info.dataUrl || '',
          appliedRotation: info.appliedRotation || 0,
        };
      })
      .filter((img) => Boolean(img.dataUrl));

    const mergedImages = incomingImages.length ? incomingImages : existingSession?.images || [];

    const rawTranslations = Array.isArray(result.translations) ? result.translations : [];
    const incomingTranslations = rawTranslations.map((t) => {
      const suggested = String(t.suggestedEn ?? '').trim();
      const usable = Boolean(suggested) && !suggested.includes('[未译:');
      if (usable && schema.fields.includes(t.field) && (!fillBlankOnly || isBlankField(t.field))) {
        targetRow[t.field] = suggested;
        if (t.field === 'Contains') targetRow.AllergenEnabled = 'YES';
        if (!fields[t.field]) updatedBasicCount += 1;
      }
      const currentVal = String(targetRow[t.field] ?? '').trim();
      return { ...t, draftEn: currentVal || suggested || '', confirmed: !t.needsReview && Boolean(currentVal) };
    });

    const mergedTransMap = new Map((existingSession?.translations || []).map((t) => [t.field, t]));
    for (const t of incomingTranslations) mergedTransMap.set(t.field, t);
    const translations = Array.from(mergedTransMap.values());

    const mergedFields = { ...(existingSession?.fields || {}), ...fields };

    ocrSessionsRef.current.set(targetRow, {
      images: mergedImages,
      fields: mergedFields,
      translations,
      nutrition: result.nutrition || existingSession?.nutrition || null,
      warnings: result.warnings || [],
    });
    setProducts(nextProducts);
    setCurrentIndex(targetIndex);
    setActiveSourceImageId(mergedImages[0]?.id || null);
    setActiveOcrField(null);
    setOcrTick((t) => t + 1);
    const needsReview = incomingTranslations.some((t) => t.needsReview);
    if (needsReview) setPreviewMode('translate');
    else if (incomingImages.length > 0) setPreviewMode('source');
    else if (incomingTranslations.length > 0) setPreviewMode('translate');
    else setPreviewMode('label');

    const parts = [];
    if (updatedBasicCount) parts.push(`${updatedBasicCount} 项基础字段`);
    if (updatedNutrientCount) parts.push(`${updatedNutrientCount} 项营养成分`);
    const summaryText = parts.length ? `已更新 ${parts.join('、')}` : '未覆盖已有字段（均为非空或无新增项）';
    antdMessage.success(
      needsReview
        ? `${summaryText}，可在右侧「中英对照」核对译稿`
        : `${fillBlankOnly ? '仅补空白完成' : '写入完成'}：${summaryText}`
    );
  };

  const handleApplyRegionOcr = (result, targetSection = 'all', sourceImageId = null) => {
    if (!schema || !result) return;
    const fields = result.fields || {};
    const rawTranslations = Array.isArray(result.translations) ? result.translations : [];
    let updatedBasicCount = 0;
    let updatedNutrientCount = 0;
    const touchedFields = new Set();

    updateCurrentProduct((row) => {
      let hasChinaNutrition = false;
      for (const [key, meta] of Object.entries(fields)) {
        if (!meta || meta.status === 'missing' || meta.value === null || meta.value === undefined) continue;
        const valStr = String(meta.value).trim();
        if (!valStr) continue;
        if (schema.fields.includes(key)) {
          row[key] = String(meta.value);
          touchedFields.add(key);
          if (CHINA_MAP[key]) {
            hasChinaNutrition = true;
            updatedNutrientCount += 1;
          } else {
            updatedBasicCount += 1;
          }
        }
      }
      if (hasChinaNutrition) {
        row.ChinaNutritionEnabled = 'YES';
        if (!row.ChinaServingBasis) row.ChinaServingBasis = 'package';
      }

      const existingSess = ocrSessionsRef.current.get(row) || {
        images: [],
        fields: {},
        translations: [],
        nutrition: null,
        warnings: [],
      };
      const mergedTransMap = new Map((existingSess.translations || []).map((t) => [t.field, t]));

      for (const t of rawTranslations) {
        const suggested = String(t.suggestedEn ?? '').trim();
        const usable = Boolean(suggested) && !suggested.includes('[未译:');
        if (usable && schema.fields.includes(t.field)) {
          row[t.field] = suggested;
          if (t.field === 'Contains') row.AllergenEnabled = 'YES';
          if (!touchedFields.has(t.field)) {
            touchedFields.add(t.field);
            updatedBasicCount += 1;
          }
        }
        const currentVal = String(row[t.field] ?? '').trim();
        mergedTransMap.set(t.field, {
          ...t,
          imageId: t.imageId || sourceImageId || undefined,
          draftEn: currentVal || suggested || '',
          confirmed: !t.needsReview && Boolean(currentVal),
        });
      }

      const mergedFields = { ...(existingSess.fields || {}) };
      for (const [k, meta] of Object.entries(fields)) {
        if (meta && meta.status !== 'missing') {
          mergedFields[k] = { ...meta, imageId: meta.imageId || sourceImageId || undefined };
        }
      }

      ocrSessionsRef.current.set(row, {
        ...existingSess,
        fields: mergedFields,
        translations: Array.from(mergedTransMap.values()),
        nutrition: result.nutrition || existingSess.nutrition || null,
        warnings: Array.isArray(result.warnings) ? result.warnings : existingSess.warnings || [],
      });
    });

    setOcrTick((t) => t + 1);
    const parts = [];
    if (updatedBasicCount) parts.push(`${updatedBasicCount} 项基础字段`);
    if (updatedNutrientCount) parts.push(`${updatedNutrientCount} 项营养成分`);
    if (parts.length) {
      const sectionNames = { nutrition: '营养成分表', ingredients: '配料表', basic: '基础信息', all: '所选区域' };
      antdMessage.success(`框选重识（${sectionNames[targetSection] || '所选区域'}）完成：已更新 ${parts.join('、')}`);
    } else {
      antdMessage.warning('框选区域未识别到可更新的字段，请尝试放大框选范围或旋转图片后重试');
    }
  };

  const handleHighlightOcr = (key) => {
    const sess = currentOcrSession;
    if (!sess || !sess.images?.length) return;
    const meta = sess.fields?.[key];
    if (!meta) return;
    setActiveOcrField(key);
    if (meta.imageId) setActiveSourceImageId(meta.imageId);
    setPreviewMode('source');
    const scoreText = typeof meta.score === 'number' ? `（置信度 ${Math.round(meta.score * 100)}%）` : '';
    const rawText = meta.raw ? ` · 原文：${meta.raw}` : '';
    const reasonText = meta.reason ? ` · ${meta.reason}` : '';
    setSourceCaption(`当前定位：${FIELD_LABELS[key] || key}${scoreText}${rawText}${reasonText}`);
  };

  const handleUpdateTranslation = (field, val) => {
    const sess = currentOcrSession;
    const item = sess?.translations?.find((t) => t.field === field);
    if (item) {
      item.draftEn = val;
      item.confirmed = false;
    }
    if (schema?.fields.includes(field)) {
      updateCurrentProduct((row) => {
        row[field] = val;
        if (field === 'Contains' && val.trim()) row.AllergenEnabled = 'YES';
      });
    }
    setOcrTick((t) => t + 1);
  };

  const handleConfirmTranslation = (field) => {
    const sess = currentOcrSession;
    const item = sess?.translations?.find((t) => t.field === field);
    if (!item) return;
    const val = String(item.draftEn ?? '').trim();
    item.confirmed = true;
    if (schema?.fields.includes(field)) {
      updateCurrentProduct((row) => {
        row[field] = val;
        if (field === 'Contains' && val) row.AllergenEnabled = 'YES';
      });
    }
    setOcrTick((t) => t + 1);
  };

  const handleApplyAllTranslations = () => {
    const sess = currentOcrSession;
    if (!sess?.translations?.length) return;
    updateCurrentProduct((row) => {
      for (const item of sess.translations) {
        const val = String(item.draftEn ?? '').trim();
        if (schema?.fields.includes(item.field)) {
          row[item.field] = val;
          if (item.field === 'Contains' && val) row.AllergenEnabled = 'YES';
        }
        item.confirmed = true;
      }
    });
    setOcrTick((t) => t + 1);
    setPreviewMode('label');
    antdMessage.success(`已将 ${sess.translations.length} 项英文译稿写入表单并更新标签预览`);
  };

  const handleLocateTranslation = (item) => {
    const sess = currentOcrSession;
    if (!sess) return;
    if (sess.fields && !sess.fields[item.field] && item.box) {
      sess.fields[item.field] = {
        raw: item.sourceText,
        imageId: item.imageId,
        box: item.box,
        score: item.confidence,
        status: item.needsReview ? 'review' : 'ok',
      };
    }
    setActiveOcrField(item.field);
    setActiveSourceImageId(item.imageId);
    setPreviewMode('source');
    setSourceCaption(`当前定位：${item.label || item.field} · 原文：${item.sourceText || ''}`);
  };

  // Resizable 2-column split divider (direct DOM update during drag, commit once on pointerup)
  const handleDividerPointerDown = (e) => {
    if (e.button !== 0 || !splitAreaRef.current) return;
    e.preventDefault();
    const rect = splitAreaRef.current.getBoundingClientRect();
    let latestRatio = splitRatioRef.current;
    setIsResizing(true);
    document.body.classList.add('kcg-resizing');

    const onMove = (ev) => {
      latestRatio = Math.max(0.32, Math.min(0.68, (ev.clientX - rect.left) / rect.width));
      if (splitLeftRef.current) {
        splitLeftRef.current.style.width = `calc(${(latestRatio * 100).toFixed(2)}% - 6px)`;
      }
    };
    const onUp = () => {
      setIsResizing(false);
      document.body.classList.remove('kcg-resizing');
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', onUp);
      setSplitRatio(latestRatio);
      scheduleDraftSave();
    };
    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', onUp);
  };

  return (
    <ConfigProvider locale={zhCN} theme={ANT_THEME}>
      <div className="kcg-app-shell">
        <TopBar
          productsCount={products.length}
          currentIndex={currentIndex}
          selectedCount={selectedKeys.size}
          drawerOpen={drawerOpen}
          drawerPinned={drawerPinned && canPin}
          onToggleDrawer={() => {
            if (drawerPinned && canPin) setDrawerPinned(false);
            else setDrawerOpen((o) => !o);
          }}
          onImportFile={handleImportFile}
          onDownloadTemplate={handleDownloadTemplate}
          onExportExcel={() =>
            runDownload('excel', selectedKeys.size ? getSelectedProductRows() : products)
          }
          onOpenOcr={() => {
            setOcrTargetComponentId(null);
            setOcrModalOpen(true);
          }}
          onAddProduct={handleAddProduct}
          workspaceDotState={workspaceDotState}
          workspaceDraftText={workspaceDraftText}
          workspaceDraftError={workspaceDraftError}
          workspaceDraftTitle={workspaceDraftTitle}
          onRetryDraft={() => flushWorkspace()}
          workspaceBackupText={workspaceBackupText}
          workspaceBackupError={workspaceBackupError}
          workspaceBackupTitle={workspaceBackupTitle}
          workspaceUsageText={workspaceUsageText}
          workspaceUsageTitle={workspaceUsageTitle}
          backupBusy={backupBusy}
          onBackupNow={handleBackupNow}
          onOpenBackupModal={async () => {
            if (!(await flushWorkspace())) {
              antdMessage.warning('请先处理工作草稿保存提示，再恢复备份');
              return;
            }
            setBackupModalOpen(true);
          }}
          onOpenWorkspaceFolder={async () => {
            try {
              const res = await (await apiPost('/api/workspace/open', {})).json();
              antdMessage.success(res.message || '已打开桌面软件文件夹');
            } catch (e) {
              antdMessage.error(e.message);
            }
          }}
        />

        {startupErr && (
          <Alert
            type="error"
            banner
            message={startupErr}
            action={
              <a href="http://127.0.0.1:8765/" style={{ fontSize: 12 }}>
                打开本地软件
              </a>
            }
          />
        )}

        {migrationNotice && (
          <Alert type="info" banner closable message={migrationNotice} onClose={() => setMigrationNotice('')} />
        )}

        {/* Mobile view toggle */}
        <div className="kcg-mobile-tabs">
          <Segmented
            block
            value={mobileView}
            onChange={setMobileView}
            options={[
              { label: '编辑资料', value: 'edit' },
              { label: '标签预览', value: 'preview' },
            ]}
          />
        </div>

        <main className="kcg-workspace">
          <ProductDrawer
            open={drawerOpen}
            isPinned={drawerPinned}
            canPin={canPin}
            onTogglePin={() => {
              setDrawerPinned((p) => {
                const next = !p;
                setDrawerOpen(false);
                setTimeout(scheduleDraftSave, 50);
                return next;
              });
            }}
            onClose={() => setDrawerOpen(false)}
            products={products}
            currentIndex={currentIndex}
            schema={schema}
            savedSignatures={savedSignaturesRef.current}
            searchQuery={searchQuery}
            onSearchChange={setSearchQuery}
            searchResult={searchResult}
            libraryFilter={libraryFilter}
            onFilterChange={setLibraryFilter}
            visibleIndices={visibleIndices}
            selectedKeys={selectedKeys}
            onToggleSelect={(p, checked) => {
              setSelectedKeys((prev) => {
                const next = new Set(prev);
                if (checked) next.add(selectionKey(p));
                else next.delete(selectionKey(p));
                return next;
              });
              setTimeout(scheduleDraftSave, 50);
            }}
            onToggleSelectVisible={(checked, indices) => {
              setSelectedKeys((prev) => {
                const next = new Set(prev);
                for (const i of indices) {
                  const k = selectionKey(products[i]);
                  if (checked) next.add(k);
                  else next.delete(k);
                }
                return next;
              });
              setTimeout(scheduleDraftSave, 50);
            }}
            onClearSelected={() => {
              setSelectedKeys(new Set());
              setTimeout(scheduleDraftSave, 50);
            }}
            onSelectProduct={(i) => {
              setCurrentIndex(i);
              if (!drawerPinned) setDrawerOpen(false);
            }}
            onExportSelected={() => {
              const rows = getSelectedProductRows();
              if (rows.length && guardDraftExport(rows)) runDownload('pdf', rows);
            }}
            onDeleteSelected={() => {
              const rows = getSelectedProductRows();
              if (rows.length) setDeleteConfirmRows(rows);
            }}
            onDeleteCurrent={() => {
              if (currentProduct) setDeleteConfirmRows([currentProduct]);
            }}
            onOpenTrash={handleOpenTrash}
            deletingProducts={deletingProducts}
          />

          <div className="kcg-split-area" ref={splitAreaRef} data-mobile-view={mobileView}>
            <div ref={splitLeftRef} className="kcg-split-left" style={{ width: `calc(${(splitRatio * 100).toFixed(2)}% - 6px)` }}>
              <EditorPane
                products={products}
                currentIndex={currentIndex}
                schema={schema}
                savedSignatures={savedSignaturesRef.current}
                selectedComponentId={selectedComponentId}
                onSelectComponent={(id, { style = false } = {}) => {
                  if (currentCompKey) {
                    setSelectedComponents((prev) => ({ ...prev, [currentCompKey]: id }));
                  }
                  if (style) setStyleTarget(componentField(id, 'ComponentName'));
                }}
                onAddComponent={handleAddComponent}
                onCopyComponent={handleCopyComponent}
                onMoveComponent={handleMoveComponent}
                onDeleteComponent={handleDeleteComponent}
                onOpenComponentOcr={(compId) => {
                  setOcrTargetComponentId(compId);
                  setOcrModalOpen(true);
                }}
                onRollupAllergens={handleRollupAllergens}
                onFieldChange={handleFieldChange}
                onSwitchLabelMode={handleSwitchLabelMode}
                onSwitchPrintMode={handleSwitchPrintMode}
                onSaveProduct={saveCurrentProduct}
                savingState={savingState}
                saveNotice={saveNotice}
                onDismissNotice={() => setSaveNotice(null)}
                conversionNote={conversionNote}
                ocrSession={currentOcrSession}
                onHighlightOcr={handleHighlightOcr}
                highlightedField={highlightedField}
                showMissingErrors={showMissingErrors}
                onFocusMissingField={focusMissingField}
                openSections={openSections}
                onOpenSectionsChange={setOpenSections}
                editorBodyRef={editorBodyRef}
                onOpenLibrary={() => setDrawerOpen(true)}
              />
            </div>

            <div
              className={`kcg-split-divider${isResizing ? ' is-dragging' : ''}`}
              role="separator"
              aria-orientation="vertical"
              aria-label="拖动调整编辑区与预览宽度，双击恢复默认"
              title="拖动调整宽度；双击恢复默认比例"
              onPointerDown={handleDividerPointerDown}
              onDoubleClick={() => {
                setSplitRatio(DEFAULT_SPLIT_RATIO);
                setTimeout(scheduleDraftSave, 50);
              }}
            />

            <div className="kcg-split-right">
              <PreviewPane
                row={currentProduct}
                schema={schema}
                productsCount={products.length}
                currentIndex={currentIndex}
                onPrevProduct={() => setCurrentIndex((i) => Math.max(0, i - 1))}
                onNextProduct={() => setCurrentIndex((i) => Math.min(products.length - 1, i + 1))}
                previewPages={previewPages}
                previewPageIndex={previewPageIndex}
                onChangePage={setPreviewPageIndex}
                previewStale={previewStale}
                previewMode={previewMode}
                onChangePreviewMode={setPreviewMode}
                ocrSession={currentOcrSession}
                activeSourceImageId={activeSourceImageId}
                onChangeSourceImage={setActiveSourceImageId}
                activeOcrField={activeOcrField}
                sourceCaption={sourceCaption}
                onLocateTranslation={handleLocateTranslation}
                onUpdateTranslation={handleUpdateTranslation}
                onConfirmTranslation={handleConfirmTranslation}
                onApplyAllTranslations={handleApplyAllTranslations}
                styleTarget={styleTarget}
                onChangeStyleTarget={(v) => {
                  setStyleTarget(v);
                  handleSelectPreviewField(v);
                }}
                formatOpen={formatOpen}
                onFormatOpenChange={setFormatOpen}
                onUpdateTextStyle={handleUpdateTextStyle}
                onResetTextStyle={handleResetTextStyle}
                onSelectPreviewField={handleSelectPreviewField}
                onApplySize={handleApplySize}
                onChangeProp65={handleChangeProp65}
                onResetProp65={handleResetProp65}
                statusMessage={statusMessage}
                onExportCurrentPdf={() => {
                  if (currentProduct && guardDraftExport([currentProduct])) runDownload('pdf', [currentProduct]);
                }}
                onExportBatchPdf={() => {
                  const rows = selectedKeys.size ? getSelectedProductRows() : products;
                  if (guardDraftExport(rows)) runDownload('pdf', rows);
                }}
                onPrintCurrent={handlePrintCurrent}
                selectedCount={selectedKeys.size}
                exportLocation={exportLocation}
                exportOpenStatus={exportOpenStatus}
                onOpenExportFile={handleOpenExportFile}
                onRevealExportFile={handleRevealExportFile}
                apiPost={apiPost}
                onApplyRegionOcr={handleApplyRegionOcr}
                busy={busy}
              />
            </div>
          </div>
        </main>

        <footer className="kcg-footer">
          <span>营养数值按每份填写 · %DV 支持自动计算 · Ctrl+S 保存 · Alt+↑/↓ 切换产品</span>
          <span>KCG食品标签工作台</span>
        </footer>

        <OcrModal
          open={ocrModalOpen}
          onClose={() => {
            setOcrModalOpen(false);
            setOcrTargetComponentId(null);
          }}
          apiPost={apiPost}
          onApplyResult={handleApplyOcrResult}
          targetComponent={ocrTargetComponent}
        />

        <ImportDiffModal
          data={importDiffData}
          onCancel={() => setImportDiffData(null)}
          onConfirm={() => {
            if (!importDiffData) return;
            const { previewData } = importDiffData;
            const incoming = previewData.items.map((item) => item.product || item.merged).filter(Boolean);
            const rows = incoming.length
              ? incoming
              : Array.isArray(previewData.products)
              ? previewData.products
              : [];
            if (rows.length) {
              mergeIncoming(rows);
              queueWorkspaceRefresh();
              antdMessage.success(`已导入 ${rows.length} 款产品`);
            }
            setImportDiffData(null);
          }}
        />

        <TrashModal
          open={trashModalOpen}
          onClose={() => setTrashModalOpen(false)}
          savedTrash={savedTrash}
          draftTrash={draftTrash}
          onRestore={handleRestoreTrashItem}
        />

        <BackupModal
          open={backupModalOpen}
          onClose={() => setBackupModalOpen(false)}
          onRestoreProduct={handleRestoreProductFromBackup}
          onRestoreDraft={handleRestoreDraftFromBackup}
        />

        <PrintModal
          printData={printModalData}
          onClose={() => setPrintModalData(null)}
          onOpenSavedPdf={async (path) => {
            const res = await (await apiPost('/api/workspace/open-export', { path })).json();
            return res.message || '已打开文件';
          }}
        />

        <DeleteConfirmModal
          rows={deleteConfirmRows}
          onCancel={() => setDeleteConfirmRows(null)}
          onConfirm={() => executeDelete(deleteConfirmRows)}
        />
      </div>
    </ConfigProvider>
  );
}
