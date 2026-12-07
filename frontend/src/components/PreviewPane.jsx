import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Button, Dropdown, Input, InputNumber, Popover, Segmented, Select, Slider, Space, Spin, Tag, Tooltip, message as antdMessage } from 'antd';
import {
  ExpandOutlined,
  DragOutlined,
  FontSizeOutlined,
  ColumnWidthOutlined,
  WarningOutlined,
  FilePdfOutlined,
  PrinterOutlined,
  FolderOpenOutlined,
  FileOutlined,
  CheckOutlined,
  EyeOutlined,
  LeftOutlined,
  RightOutlined,
  UndoOutlined,
  RotateRightOutlined,
  ScanOutlined,
} from '@ant-design/icons';
import {
  FIELD_LABELS,
  LABEL_PRESETS,
  aggregatePrint,
  buildStyleTargetOptions,
  clamped,
  dimensions,
  getStyles,
  placement,
  readablePrint,
  rotateDataUrl,
  singleVectorPrint,
  splitField,
  styleKey,
  vectorProp65Print,
} from '../utils/productUtils';

const { TextArea } = Input;

const REGION_TARGET_OPTIONS = [
  { value: 'nutrition', label: '营养成分表' },
  { value: 'ingredients', label: '配料表' },
  { value: 'basic', label: '基础信息' },
  { value: 'all', label: '全部识别' },
];

const SvgHost = React.memo(function SvgHost({ html }) {
  return <div style={{ width: '100%', height: '100%' }} dangerouslySetInnerHTML={{ __html: html }} />;
});

export default React.memo(function PreviewPane({
  row,
  schema,
  productsCount,
  currentIndex,
  onPrevProduct,
  onNextProduct,
  previewPages,
  previewPageIndex,
  onChangePage,
  previewStale,
  previewMode,
  onChangePreviewMode,
  ocrSession,
  activeSourceImageId,
  onChangeSourceImage,
  activeOcrField,
  sourceCaption,
  onLocateTranslation,
  onUpdateTranslation,
  onConfirmTranslation,
  onApplyAllTranslations,
  styleTarget,
  onChangeStyleTarget,
  formatOpen,
  onFormatOpenChange,
  onUpdateTextStyle,
  onResetTextStyle,
  onSelectPreviewField,
  onApplySize,
  onChangeProp65,
  onResetProp65,
  statusMessage,
  onExportCurrentPdf,
  onExportBatchPdf,
  onPrintCurrent,
  selectedCount,
  exportLocation,
  exportOpenStatus,
  onOpenExportFile,
  onRevealExportFile,
  apiPost,
  onApplyRegionOcr,
  busy,
}) {
  const stageRef = useRef(null);
  const labelRef = useRef(null);
  const sourceCanvasRef = useRef(null);
  const sourceImgRef = useRef(null);
  const regionDragRef = useRef(null);

  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const [baseSize, setBaseSize] = useState({ width: 320, height: 320 });
  const [panMode, setPanMode] = useState(false);
  const [sizePopoverOpen, setSizePopoverOpen] = useState(false);
  const [propPopoverOpen, setPropPopoverOpen] = useState(false);
  const [actualFontFeedback, setActualFontFeedback] = useState('');

  // Source image rotation & box-select region re-OCR state
  const [sourceRotations, setSourceRotations] = useState({});
  const [rotatedDataUrls, setRotatedDataUrls] = useState({});
  const [regionTarget, setRegionTarget] = useState('nutrition');
  const [boxSelectMode, setBoxSelectMode] = useState(false);
  const [dragBox, setDragBox] = useState(null);
  const [regionLoading, setRegionLoading] = useState(false);

  const dim = dimensions(row);
  const [customW, setCustomW] = useState(dim.w);
  const [customH, setCustomH] = useState(dim.h);

  useEffect(() => {
    setCustomW(dim.w);
    setCustomH(dim.h);
  }, [dim.w, dim.h]);

  const designKey = `${row?.SKU || ''}|${dim.w}|${dim.h}|${row?.LabelMode || 'single'}|${row?.SinglePrintMode || 'standard'}|${row?.ComboPrintMode || 'panels'}`;
  useEffect(() => {
    setZoom(1);
    setPan({ x: 0, y: 0 });
  }, [designKey]);

  const fitPreview = () => {
    const stage = stageRef.current;
    if (!stage || !stage.clientWidth || !stage.clientHeight) return;
    const css = getComputedStyle(stage);
    const w = stage.clientWidth - parseFloat(css.paddingLeft) - parseFloat(css.paddingRight);
    const h = stage.clientHeight - parseFloat(css.paddingTop) - parseFloat(css.paddingBottom) - 34;
    const ratio = dim.w / dim.h;
    const width = Math.max(1, Math.min(w, Math.max(80, h) * ratio));
    const height = width / ratio;
    setBaseSize((prev) =>
      Math.abs(prev.width - width) < 0.5 && Math.abs(prev.height - height) < 0.5
        ? prev
        : { width, height }
    );
  };

  useEffect(() => {
    const stage = stageRef.current;
    if (!stage) return;
    fitPreview();
    let frame;
    const obs = new ResizeObserver(() => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(fitPreview);
    });
    obs.observe(stage);
    return () => {
      cancelAnimationFrame(frame);
      obs.disconnect();
    };
  }, [dim.w, dim.h, previewMode]);

  const currentSvg = previewPages[previewPageIndex] || '';

  useEffect(() => {
    if (!labelRef.current || !currentSvg) {
      setActualFontFeedback('');
      return;
    }
    const sizes = Array.from(labelRef.current.querySelectorAll('text[data-field]'))
      .filter((n) => styleKey(n.dataset.field) === styleTarget)
      .map((n) => Number(n.getAttribute('font-size')))
      .filter((n) => Number.isFinite(n));
    if (sizes.length) {
      const min = Math.min(...sizes);
      const max = Math.max(...sizes);
      setActualFontFeedback(
        `当前实际字号 ${min.toFixed(2)}${max - min > 0.05 ? `–${max.toFixed(2)}` : ''} pt（含自动适配）`
      );
    } else {
      setActualFontFeedback('');
    }
  }, [currentSvg, styleTarget]);

  useEffect(() => {
    const stage = stageRef.current;
    if (!stage) return;
    const onWheel = (e) => {
      if (!labelRef.current?.querySelector('svg')) return;
      e.preventDefault();
      const delta = e.deltaY * (e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? stage.clientHeight : 1);
      const rect = stage.getBoundingClientRect();
      const x = e.clientX - rect.left - rect.width / 2;
      const y = e.clientY - rect.top - rect.height / 2;
      setZoom((prevZoom) => {
        const next = Math.max(0.35, Math.min(8, prevZoom * Math.exp(-Math.max(-120, Math.min(120, delta)) * 0.0025)));
        const ratio = next / prevZoom;
        setPan((prevPan) => ({
          x: x - (x - prevPan.x) * ratio,
          y: y - (y - prevPan.y) * ratio,
        }));
        return next;
      });
    };
    stage.addEventListener('wheel', onWheel, { passive: false });
    return () => stage.removeEventListener('wheel', onWheel);
  }, []);

  const panDragRef = useRef(null);
  const propDragRef = useRef(null);

  const handleStagePointerDown = (e) => {
    if (!panMode || e.button !== 0 || e.target.closest?.('.kcg-canvas-pill')) return;
    e.preventDefault();
    panDragRef.current = {
      id: e.pointerId,
      x: e.clientX,
      y: e.clientY,
      pan: { ...pan },
      field: e.target.closest?.('text[data-field]')?.dataset?.field,
      moved: false,
    };
    stageRef.current?.setPointerCapture(e.pointerId);
  };

  const handleStagePointerMove = (e) => {
    const d = panDragRef.current;
    if (!d || d.id !== e.pointerId) return;
    e.preventDefault();
    const dx = e.clientX - d.x;
    const dy = e.clientY - d.y;
    if (!d.moved && Math.hypot(dx, dy) < 4) return;
    d.moved = true;
    setPan({ x: d.pan.x + dx, y: d.pan.y + dy });
  };

  const handleStagePointerUp = (e) => {
    const d = panDragRef.current;
    if (!d || d.id !== e.pointerId) return;
    panDragRef.current = null;
    if (e.type === 'pointerup' && !d.moved && d.field) {
      onSelectPreviewField(d.field);
    }
  };

  const autoProp = vectorProp65Print(row);
  const propGeom = placement(row, schema);
  const aspect = schema?.prop65Aspect || 0.4;

  const svgPoint = (e) => {
    const r = labelRef.current.getBoundingClientRect();
    return {
      x: ((e.clientX - r.left) / r.width) * dim.w,
      y: ((e.clientY - r.top) / r.height) * dim.h,
    };
  };

  const paintPropOnSvg = (g) => {
    const s = 72 / 25.4;
    const x = g.x * s;
    const y = g.y * s;
    const w = g.w * s;
    const h = w * aspect;
    for (const id of ['prop65-image', 'prop65-outline']) {
      const node = labelRef.current?.querySelector(`#${id}`);
      if (node) {
        node.setAttribute('x', x);
        node.setAttribute('y', y);
        node.setAttribute('width', w);
        node.setAttribute('height', h);
      }
    }
    const handle = labelRef.current?.querySelector('#prop65-resize');
    if (handle) {
      handle.setAttribute('x', x + w - 3);
      handle.setAttribute('y', y + h - 3);
    }
  };

  const handleLabelPointerDown = (e) => {
    if (panMode || autoProp || previewStale) return;
    if (!['prop65-image', 'prop65-resize'].includes(e.target?.id)) return;
    e.preventDefault();
    propDragRef.current = {
      pointer: e.pointerId,
      resize: e.target.id === 'prop65-resize',
      start: svgPoint(e),
      geometry: { ...propGeom },
      latest: { ...propGeom },
    };
    labelRef.current?.setPointerCapture(e.pointerId);
  };

  const handleLabelPointerMove = (e) => {
    const d = propDragRef.current;
    if (!d || e.pointerId !== d.pointer) return;
    const p = svgPoint(e);
    const g = { ...d.geometry };
    if (d.resize) {
      const delta = (p.x - d.start.x + aspect * (p.y - d.start.y)) / (1 + aspect * aspect);
      g.w = clamped(g.w + delta, 2, Math.min(dim.w - g.x, (dim.h - g.y) / aspect));
    } else {
      g.x = clamped(g.x + p.x - d.start.x, 0, dim.w - g.w);
      g.y = clamped(g.y + p.y - d.start.y, 0, dim.h - g.w * aspect);
    }
    d.latest = g;
    paintPropOnSvg(g);
  };

  const handleLabelPointerUp = (e) => {
    const d = propDragRef.current;
    if (!d || e.pointerId !== d.pointer) return;
    propDragRef.current = null;
    onChangeProp65(d.latest);
  };

  const handleLabelClick = (e) => {
    if (panMode) return;
    const key = e.target.closest?.('text[data-field]')?.dataset?.field;
    if (key) onSelectPreviewField(key);
  };

  const recommendedSize = useMemo(() => {
    if (!statusMessage?.error || !statusMessage?.text) return null;
    const match = String(statusMessage.text).match(/需要约\s*(\d+(?:\.\d+)?)\s*[×xX]\s*(\d+(?:\.\d+)?)\s*mm/);
    if (!match) return null;
    const rw = Math.ceil(Number(match[1]));
    const rh = Math.ceil(Number(match[2]));
    if (Number.isFinite(rw) && Number.isFinite(rh) && rw >= 20 && rh >= 20 && rw <= 300 && rh <= 300) {
      return { w: rw, h: rh };
    }
    return null;
  }, [statusMessage]);

  const styleOptions = useMemo(() => buildStyleTargetOptions(row, schema), [row, schema]);
  const currentStyleMap = getStyles(row, styleTarget);
  const currentStyleItem = currentStyleMap[splitField(styleTarget).key] || {};
  const isReadable = readablePrint(row);
  const isAggregate = aggregatePrint(row);
  const isSingleVec = singleVectorPrint(row);
  const minFontSize = isReadable ? 6 : 1;

  const presetKey = `${dim.w}x${dim.h}`;
  const currentPreset = LABEL_PRESETS.some((p) => p.value === presetKey) ? presetKey : 'custom';

  const sizePopoverContent = (
    <div className="kcg-popover-form">
      <div className="kcg-popover-row">
        <span className="kcg-popover-label">常用尺寸预设</span>
        <Select
          size="small"
          value={currentPreset}
          options={LABEL_PRESETS}
          style={{ width: '100%' }}
          onChange={(val) => {
            if (val === 'custom') return;
            const [w, h] = val.split('x').map(Number);
            onApplySize(w, h || w);
          }}
        />
      </div>
      <div className="kcg-grid-2">
        <div className="kcg-popover-row">
          <span className="kcg-popover-label">宽度 (mm)</span>
          <InputNumber
            size="small"
            min={20}
            max={300}
            step={0.5}
            value={customW}
            onChange={(v) => setCustomW(v)}
            style={{ width: '100%' }}
          />
        </div>
        <div className="kcg-popover-row">
          <span className="kcg-popover-label">高度 (mm)</span>
          <InputNumber
            size="small"
            min={20}
            max={300}
            step={0.5}
            value={customH}
            onChange={(v) => setCustomH(v)}
            style={{ width: '100%' }}
          />
        </div>
      </div>
      <Button
        type="primary"
        size="small"
        block
        onClick={() => {
          onApplySize(Number(customW), Number(customH));
          setSizePopoverOpen(false);
        }}
      >
        应用尺寸
      </Button>
      <div className="kcg-popover-hint">支持 20–300 mm；PDF 按实际物理尺寸导出。</div>
    </div>
  );

  const propPopoverContent = (
    <div className="kcg-popover-form">
      <div className="kcg-popover-hint" style={{ marginTop: 0 }}>
        {autoProp
          ? '当前版式按内容自动排版矢量 Prop 65 警示文字。Prop 65 显示开关可在左侧资料区修改。'
          : '可直接拖动预览中的 Prop 65 图片调整位置，拖动右下角方块等比例缩放。绿色边框不会打印。'}
      </div>
      {!autoProp && (
        <>
          <div className="kcg-popover-row">
            <div className="kcg-popover-label-row">
              <span className="kcg-popover-label">图片宽度</span>
              <span className="kcg-tabular-muted">
                {propGeom.w.toFixed(1)} × {(propGeom.w * aspect).toFixed(1)} mm
              </span>
            </div>
            <Slider
              min={2}
              max={Number(Math.min(dim.w, dim.h / aspect).toFixed(1))}
              step={0.5}
              value={propGeom.w}
              onChange={(val) => {
                const w = clamped(val, 2, Math.min(dim.w, dim.h / aspect));
                const x = clamped(propGeom.x, 0, dim.w - w);
                const y = clamped(propGeom.y, 0, dim.h - w * aspect);
                onChangeProp65({ x, y, w });
              }}
            />
          </div>
          <div className="kcg-popover-footer-row">
            <span className="kcg-tabular-muted">
              X {propGeom.x.toFixed(1)} / Y {propGeom.y.toFixed(1)} mm
            </span>
            <Button size="small" icon={<UndoOutlined />} onClick={onResetProp65}>
              恢复默认
            </Button>
          </div>
        </>
      )}
    </div>
  );

  const formatPopoverContent = (
    <div className="kcg-popover-form kcg-format-popover">
      <div className="kcg-popover-row">
        <span className="kcg-popover-label">编辑对象</span>
        <Select
          size="small"
          showSearch
          optionFilterProp="label"
          value={styleTarget}
          options={styleOptions}
          onChange={(v) => onChangeStyleTarget(v)}
          style={{ width: '100%' }}
        />
      </div>
      <div className="kcg-grid-2">
        <div className="kcg-popover-row">
          <span className="kcg-popover-label">字体</span>
          <Select
            size="small"
            value={currentStyleItem.font || ''}
            style={{ width: '100%' }}
            options={[
              { value: '', label: isReadable || isAggregate ? '默认 · 英文窄体' : '自动 / 默认' },
              { value: 'sans', label: 'Arial / Helvetica' },
              { value: 'narrow', label: 'Liberation Narrow' },
              { value: 'serif', label: 'Times / 衬线' },
              { value: 'mono', label: 'Courier / 等宽' },
              { value: 'chinese', label: '思源黑体' },
            ]}
            onChange={(v) => onUpdateTextStyle({ font: v })}
          />
        </div>
        <div className="kcg-popover-row">
          <span className="kcg-popover-label">字号 (pt)</span>
          <InputNumber
            size="small"
            min={minFontSize}
            max={72}
            step={0.5}
            placeholder="自动"
            value={
              currentStyleItem.size == null
                ? null
                : isReadable
                ? Math.max(6, currentStyleItem.size)
                : currentStyleItem.size
            }
            onChange={(v) => onUpdateTextStyle({ size: v === null ? '' : v })}
            style={{ width: '100%' }}
          />
        </div>
      </div>
      <div className="kcg-grid-2">
        <div className="kcg-popover-row">
          <span className="kcg-popover-label">加粗</span>
          <Select
            size="small"
            value={currentStyleItem.bold === undefined ? '' : currentStyleItem.bold ? 'yes' : 'no'}
            style={{ width: '100%' }}
            options={[
              { value: '', label: '默认' },
              { value: 'yes', label: '加粗' },
              { value: 'no', label: '常规' },
            ]}
            onChange={(v) => onUpdateTextStyle({ bold: v })}
          />
        </div>
        <div className="kcg-popover-row">
          <span className="kcg-popover-label">行数</span>
          <Select
            size="small"
            value={currentStyleItem.mode || 'multi'}
            style={{ width: '100%' }}
            options={[
              { value: 'multi', label: '多行 · 自动换行' },
              { value: 'single', label: '单行文字' },
            ]}
            onChange={(v) => onUpdateTextStyle({ mode: v })}
          />
        </div>
      </div>
      <div className="kcg-popover-footer-row">
        <span className="kcg-popover-hint" style={{ margin: 0 }}>
          {actualFontFeedback ||
            (isAggregate || isSingleVec ? '未设字号时随尺寸自动适配' : '点预览中任意文字可快速切换')}
        </span>
        <Button size="small" icon={<UndoOutlined />} onClick={onResetTextStyle}>
          恢复默认
        </Button>
      </div>
    </div>
  );

  const hasSource = Boolean(ocrSession?.images?.length);
  const hasTranslate = Boolean(ocrSession?.translations?.length);
  const pendingTransCount = hasTranslate
    ? ocrSession.translations.filter((t) => !t.confirmed).length
    : 0;

  const modeOptions = [
    { value: 'label', label: '标签预览' },
    ...(hasSource ? [{ value: 'source', label: '包装原图' }] : []),
    ...(hasTranslate
      ? [
          {
            value: 'translate',
            label: pendingTransCount > 0 ? `中英对照 (${pendingTransCount})` : '中英对照',
          },
        ]
      : []),
  ];

  const renderWidth = baseSize.width * zoom;
  const renderHeight = baseSize.height * zoom;
  const scalePercent = Math.round((renderWidth / ((dim.w * 96) / 25.4)) * 100);

  const activeSourceImg = hasSource
    ? ocrSession.images.find((img) => img.id === activeSourceImageId) || ocrSession.images[0]
    : null;

  const activeRotation = activeSourceImg ? sourceRotations[activeSourceImg.id] || 0 : 0;
  const activeRotKey = activeSourceImg ? `${activeSourceImg.id}:${activeRotation}` : '';
  const displayedSourceUrl =
    activeSourceImg && activeRotation !== 0
      ? rotatedDataUrls[activeRotKey] || activeSourceImg.dataUrl
      : activeSourceImg?.dataUrl || '';

  useEffect(() => {
    if (!activeSourceImg || activeRotation === 0) return;
    const key = `${activeSourceImg.id}:${activeRotation}`;
    if (rotatedDataUrls[key]) return;
    let cancelled = false;
    rotateDataUrl(activeSourceImg.dataUrl, activeRotation)
      .then((url) => {
        if (!cancelled) {
          setRotatedDataUrls((prev) => ({ ...prev, [key]: url }));
        }
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [activeSourceImg, activeRotation, rotatedDataUrls]);

  useEffect(() => {
    setDragBox(null);
    regionDragRef.current = null;
  }, [activeSourceImageId, previewMode, activeRotation]);

  const handleRotateSource = () => {
    if (!activeSourceImg || regionLoading) return;
    setSourceRotations((prev) => ({
      ...prev,
      [activeSourceImg.id]: ((prev[activeSourceImg.id] || 0) + 90) % 360,
    }));
  };

  const sourceOrigW = activeSourceImg?.width || 1000;
  const sourceOrigH = activeSourceImg?.height || 1000;
  const sourceViewW = activeRotation === 90 || activeRotation === 270 ? sourceOrigH : sourceOrigW;
  const sourceViewH = activeRotation === 90 || activeRotation === 270 ? sourceOrigW : sourceOrigH;

  const toPolyPoints = (box) =>
    Array.isArray(box) && box.length
      ? box
          .map((pt) => {
            if (!Array.isArray(pt)) return '';
            const [px, py] = pt;
            if (activeRotation === 90) return `${sourceOrigH - py},${px}`;
            if (activeRotation === 180) return `${sourceOrigW - px},${sourceOrigH - py}`;
            if (activeRotation === 270) return `${py},${sourceOrigW - px}`;
            return `${px},${py}`;
          })
          .filter(Boolean)
          .join(' ')
      : '';

  const getNormalizedSourcePoint = (e) => {
    const el = sourceImgRef.current || sourceCanvasRef.current;
    if (!el) return { x: 0, y: 0 };
    const rect = el.getBoundingClientRect();
    if (!rect.width || !rect.height) return { x: 0, y: 0 };
    return {
      x: Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width)),
      y: Math.max(0, Math.min(1, (e.clientY - rect.top) / rect.height)),
    };
  };

  const handleSourcePointerDown = (e) => {
    if (!boxSelectMode || regionLoading || e.button !== 0 || !activeSourceImg) return;
    e.preventDefault();
    const pt = getNormalizedSourcePoint(e);
    regionDragRef.current = { pointerId: e.pointerId, startX: pt.x, startY: pt.y };
    setDragBox({ x: pt.x, y: pt.y, w: 0, h: 0 });
    sourceCanvasRef.current?.setPointerCapture?.(e.pointerId);
  };

  const handleSourcePointerMove = (e) => {
    const d = regionDragRef.current;
    if (!d || d.pointerId !== e.pointerId) return;
    e.preventDefault();
    const pt = getNormalizedSourcePoint(e);
    setDragBox({
      x: Math.min(d.startX, pt.x),
      y: Math.min(d.startY, pt.y),
      w: Math.abs(pt.x - d.startX),
      h: Math.abs(pt.y - d.startY),
    });
  };

  const handleSourcePointerUp = async (e) => {
    const d = regionDragRef.current;
    if (!d || d.pointerId !== e.pointerId) return;
    regionDragRef.current = null;
    try {
      sourceCanvasRef.current?.releasePointerCapture?.(e.pointerId);
    } catch {}
    const pt = getNormalizedSourcePoint(e);
    const crop = {
      x: Number(Math.min(d.startX, pt.x).toFixed(4)),
      y: Number(Math.min(d.startY, pt.y).toFixed(4)),
      w: Number(Math.abs(pt.x - d.startX).toFixed(4)),
      h: Number(Math.abs(pt.y - d.startY).toFixed(4)),
    };
    setDragBox(null);
    if (e.type !== 'pointerup' || crop.w < 0.02 || crop.h < 0.02 || !activeSourceImg || !apiPost) {
      return;
    }
    setRegionLoading(true);
    try {
      const res = await (
        await apiPost('/api/ocr/region', {
          dataUrl: activeSourceImg.dataUrl,
          crop,
          rotation: activeRotation,
          targetSection: regionTarget,
        })
      ).json();
      onApplyRegionOcr?.(res, regionTarget, activeSourceImg.id);
    } catch (err) {
      antdMessage.error('框选重识失败：' + (err?.message || '请重试'));
    } finally {
      setRegionLoading(false);
    }
  };

  const sourceBadge = (t) => {
    if (t.source === 'library') return { color: 'success', text: '历史库复用' };
    if (t.source === 'glossary') return { color: 'processing', text: '词库建议' };
    if (t.source === 'machine') return { color: 'warning', text: '联网机翻 · 请核对' };
    if (t.source === 'partial') return { color: 'warning', text: `含 ${(t.untranslated || []).length || 1} 处未译` };
    return { color: 'default', text: '需人工翻译' };
  };

  const batchMenuItems = [
    {
      key: 'batch-pdf',
      icon: <FilePdfOutlined />,
      label: selectedCount > 0 ? `导出勾选 PDF（${selectedCount} 款）` : `批量导出全部 PDF（${productsCount} 款）`,
      disabled: !row || busy,
      onClick: onExportBatchPdf,
    },
  ];

  return (
    <section className="kcg-preview-pane" aria-label="标签预览">
      {/* Single compact top toolbar */}
      <div className="kcg-preview-header">
        <div className="kcg-preview-header-left">
          {modeOptions.length > 1 ? (
            <Segmented size="small" value={previewMode} options={modeOptions} onChange={onChangePreviewMode} />
          ) : (
            <strong className="kcg-preview-title">标签预览</strong>
          )}
        </div>

        <Space size={6} wrap>
          <Popover
            content={sizePopoverContent}
            trigger="click"
            placement="bottomRight"
            open={sizePopoverOpen}
            onOpenChange={(open) => {
              setSizePopoverOpen(open);
              if (open) {
                setPropPopoverOpen(false);
                onFormatOpenChange(false);
              }
            }}
          >
            <Button size="small" className="kcg-dim-pill" icon={<ColumnWidthOutlined />}>
              {dim.w} × {dim.h} mm
            </Button>
          </Popover>

          <Popover
            content={propPopoverContent}
            trigger="click"
            placement="bottomRight"
            open={propPopoverOpen}
            onOpenChange={(open) => {
              setPropPopoverOpen(open);
              if (open) {
                setSizePopoverOpen(false);
                onFormatOpenChange(false);
              }
            }}
          >
            <Button size="small" icon={<WarningOutlined />}>
              Prop 65
            </Button>
          </Popover>

          <Popover
            content={formatPopoverContent}
            trigger="click"
            placement="bottomRight"
            open={formatOpen}
            onOpenChange={(open) => {
              onFormatOpenChange(open);
              if (open) {
                setSizePopoverOpen(false);
                setPropPopoverOpen(false);
              }
            }}
          >
            <Button
              size="small"
              type={formatOpen ? 'primary' : 'default'}
              ghost={formatOpen}
              icon={<FontSizeOutlined />}
            >
              文字格式
            </Button>
          </Popover>
        </Space>
      </div>

      {/* LABEL PREVIEW STAGE + FLOATING CANVAS PILL */}
      {previewMode === 'label' && (
        <div
          ref={stageRef}
          className={`kcg-stage${panMode ? ' is-panning' : ''}`}
          onPointerDown={handleStagePointerDown}
          onPointerMove={handleStagePointerMove}
          onPointerUp={handleStagePointerUp}
          onPointerCancel={handleStagePointerUp}
        >
          <div
            ref={labelRef}
            id="label"
            className={previewStale ? 'stale' : ''}
            style={{
              width: `${renderWidth}px`,
              height: `${renderHeight}px`,
              left: `calc(50% + ${pan.x - renderWidth / 2}px)`,
              top: `calc(50% + ${pan.y - renderHeight / 2 - 14}px)`,
              aspectRatio: `${dim.w} / ${dim.h}`,
            }}
            onClick={handleLabelClick}
            onPointerDown={handleLabelPointerDown}
            onPointerMove={handleLabelPointerMove}
            onPointerUp={handleLabelPointerUp}
            onPointerCancel={handleLabelPointerUp}
          >
            <SvgHost html={currentSvg} />
          </div>

          <div className="kcg-canvas-pill" onClick={(e) => e.stopPropagation()}>
            <Tooltip title="恢复完整显示">
              <Button
                size="small"
                type="text"
                icon={<ExpandOutlined />}
                onClick={() => {
                  setZoom(1);
                  setPan({ x: 0, y: 0 });
                  setPanMode(false);
                  fitPreview();
                }}
              >
                适应
              </Button>
            </Tooltip>
            <Tooltip title="开启后按住拖动画布；单击文字仍可编辑">
              <Button
                size="small"
                type={panMode ? 'primary' : 'text'}
                ghost={panMode}
                icon={<DragOutlined />}
                onClick={() => setPanMode((p) => !p)}
              >
                抓手
              </Button>
            </Tooltip>
            {previewPages.length > 1 && (
              <>
                <span className="kcg-pill-sep" />
                <Button
                  size="small"
                  type="text"
                  icon={<LeftOutlined />}
                  disabled={previewStale || previewPageIndex <= 0}
                  onClick={() => onChangePage(previewPageIndex - 1)}
                />
                <span className="kcg-tabular-muted">
                  {previewPageIndex + 1}/{previewPages.length}
                </span>
                <Button
                  size="small"
                  type="text"
                  icon={<RightOutlined />}
                  disabled={previewStale || previewPageIndex >= previewPages.length - 1}
                  onClick={() => onChangePage(previewPageIndex + 1)}
                />
              </>
            )}
            <span className="kcg-pill-sep" />
            <span className="kcg-tabular-muted" title="滚轮可缩放，点击文字可编辑格式">
              {Number.isFinite(scalePercent) ? `${scalePercent}%` : '100%'}
            </span>
          </div>
        </div>
      )}

      {/* SOURCE PACKAGING PHOTO VIEWER */}
      {previewMode === 'source' && activeSourceImg && (
        <div className="kcg-source-viewer">
          <div className="kcg-source-toolbar">
            <Space size={6} wrap>
              <Button
                size="small"
                icon={<RotateRightOutlined />}
                disabled={regionLoading}
                onClick={handleRotateSource}
              >
                旋转 90°{activeRotation ? ` (${activeRotation}°)` : ''}
              </Button>
              <Select
                size="small"
                value={regionTarget}
                onChange={setRegionTarget}
                options={REGION_TARGET_OPTIONS}
                style={{ width: 118 }}
                disabled={regionLoading}
              />
              <Button
                size="small"
                type={boxSelectMode ? 'primary' : 'default'}
                icon={<ScanOutlined />}
                loading={regionLoading}
                onClick={() => setBoxSelectMode((v) => !v)}
              >
                {boxSelectMode ? '框选重识中' : '框选重识'}
              </Button>
            </Space>
            {boxSelectMode && (
              <span className="kcg-source-toolbar-hint">在图片上按住拖动框选区域即可局部重识</span>
            )}
          </div>
          <div className="kcg-source-stage">
            <Spin spinning={regionLoading} tip="正在识别框选区域…">
              <div
                ref={sourceCanvasRef}
                className={`kcg-source-canvas${boxSelectMode ? ' is-box-selecting' : ''}`}
                onPointerDown={handleSourcePointerDown}
                onPointerMove={handleSourcePointerMove}
                onPointerUp={handleSourcePointerUp}
                onPointerCancel={handleSourcePointerUp}
              >
                <img
                  ref={sourceImgRef}
                  src={displayedSourceUrl}
                  alt={activeSourceImg.name || '包装原图'}
                  draggable={false}
                />
                <svg
                  className="kcg-ocr-overlay"
                  viewBox={`0 0 ${sourceViewW} ${sourceViewH}`}
                  preserveAspectRatio="xMidYMid meet"
                >
                  {(activeSourceImg.lines || []).map((line, idx) => {
                    const pts = toPolyPoints(line.box);
                    return pts ? <polygon key={idx} points={pts} className="kcg-ocr-box" /> : null;
                  })}
                  {activeOcrField &&
                    ocrSession?.fields?.[activeOcrField] &&
                    (!ocrSession.fields[activeOcrField].imageId ||
                      ocrSession.fields[activeOcrField].imageId === activeSourceImg.id) &&
                    ocrSession.fields[activeOcrField].box && (
                      <polygon
                        points={toPolyPoints(ocrSession.fields[activeOcrField].box)}
                        className={`kcg-ocr-box is-active${
                          ['review', 'missing'].includes(ocrSession.fields[activeOcrField].status) ? ' is-warn' : ''
                        }`}
                      />
                    )}
                </svg>
                {dragBox && (
                  <div
                    className="kcg-region-box"
                    style={{
                      left: `${dragBox.x * 100}%`,
                      top: `${dragBox.y * 100}%`,
                      width: `${dragBox.w * 100}%`,
                      height: `${dragBox.h * 100}%`,
                    }}
                  />
                )}
              </div>
            </Spin>
          </div>
          <div className="kcg-source-caption">
            {regionLoading
              ? '正在对框选区域进行高清局部 OCR 识别…'
              : sourceCaption || '点击左侧任意 OCR 字段即可在原图中高亮定位；也可开启「框选重识」局部重识'}
          </div>
          <div className="kcg-source-thumbs">
            {ocrSession.images.map((img, idx) => {
              const active = img.id === activeSourceImg.id;
              return (
                <Button
                  key={img.id}
                  size="small"
                  type={active ? 'primary' : 'default'}
                  ghost={active}
                  className="kcg-source-thumb-btn"
                  onClick={() => onChangeSourceImage(img.id)}
                >
                  <img src={img.dataUrl} alt={img.name || `图 ${idx + 1}`} />
                  <span>{img.name || `包装图 ${idx + 1}`}</span>
                </Button>
              );
            })}
          </div>
        </div>
      )}

      {/* SIDE-BY-SIDE TRANSLATION REVIEW VIEWER */}
      {previewMode === 'translate' && hasTranslate && (
        <div className="kcg-translate-viewer">
          <div className="kcg-translate-bar">
            <span className="kcg-translate-summary">
              中英文对照核对 · 已确认 {ocrSession.translations.filter((t) => t.confirmed).length} /{' '}
              {ocrSession.translations.length} 项
            </span>
            <Space size={6}>
              {hasSource && (
                <Button size="small" icon={<EyeOutlined />} onClick={() => onChangePreviewMode('source')}>
                  查看原图
                </Button>
              )}
              <Button size="small" type="primary" icon={<CheckOutlined />} onClick={onApplyAllTranslations}>
                一键应用已核对译稿
              </Button>
            </Space>
          </div>
          <div className="kcg-translate-list">
            {ocrSession.translations.map((item) => {
              const badge = sourceBadge(item);
              return (
                <div key={item.field} className={`kcg-translate-card${item.confirmed ? ' is-confirmed' : ''}`}>
                  <div className="kcg-translate-card-head">
                    <Space size={6}>
                      <strong>{item.label || FIELD_LABELS[item.field] || item.field}</strong>
                      <Tag color={badge.color} bordered={false} style={{ margin: 0, fontSize: 11 }}>
                        {badge.text}
                      </Tag>
                    </Space>
                    <Space size={6}>
                      {item.imageId && hasSource && (
                        <Button size="small" onClick={() => onLocateTranslation(item)}>
                          定位原图
                        </Button>
                      )}
                      <Button
                        size="small"
                        type={item.confirmed ? 'default' : 'primary'}
                        ghost={!item.confirmed}
                        onClick={() => onConfirmTranslation(item.field)}
                      >
                        {item.confirmed ? '已确认' : '填入此项'}
                      </Button>
                    </Space>
                  </div>
                  <div className="kcg-translate-cols">
                    <div>
                      <div className="kcg-translate-col-label">OCR 中文原文</div>
                      <div className="kcg-translate-cn-box">{item.sourceText || '（无原文）'}</div>
                    </div>
                    <div>
                      <div className="kcg-translate-col-label">英文译稿（可编辑）</div>
                      <TextArea
                        value={item.draftEn ?? ''}
                        autoSize={{ minRows: 2, maxRows: 8 }}
                        onChange={(e) => onUpdateTranslation(item.field, e.target.value)}
                      />
                      {Array.isArray(item.machineTranslated) && item.machineTranslated.length > 0 && (
                        <details className="kcg-translate-detail">
                          <summary>查看 {item.machineTranslated.length} 处机翻对照明细</summary>
                          <ul>
                            {item.machineTranslated.map((pair, idx) => (
                              <li key={idx}>{String(pair).replace(/\s*->\s*/, ' → ')}</li>
                            ))}
                          </ul>
                        </details>
                      )}
                      {Array.isArray(item.untranslated) && item.untranslated.length > 0 && (
                        <div className="kcg-translate-untranslated">
                          待人工确认：{item.untranslated.join('、')}
                        </div>
                      )}
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* GOLDEN BOTTOM DELIVERY BAR: Export/Print + Prev/Next */}
      <div className="kcg-preview-footer">
        {statusMessage?.text && (
          <div className={`kcg-status-banner${statusMessage.error ? ' is-error' : ''}`}>
            <span>{statusMessage.text}</span>
            {recommendedSize && (
              <Button
                size="small"
                type="primary"
                ghost
                onClick={() => onApplySize(recommendedSize.w, recommendedSize.h)}
              >
                一键应用推荐尺寸（{recommendedSize.w}×{recommendedSize.h} mm）
              </Button>
            )}
          </div>
        )}

        <div className="kcg-delivery-bar">
          <Space size={8} wrap>
            <Dropdown.Button
              type="primary"
              icon={<FilePdfOutlined />}
              menu={{ items: batchMenuItems }}
              disabled={!previewPages.length || previewStale || busy}
              onClick={onExportCurrentPdf}
            >
              导出当前 PDF
            </Dropdown.Button>

            <Button
              icon={<PrinterOutlined />}
              disabled={!previewPages.length || previewStale || busy}
              onClick={onPrintCurrent}
            >
              打印
            </Button>
          </Space>

          <Space size={6}>
            <Tooltip title="上一款 (Alt + ↑)">
              <Button
                icon={<LeftOutlined />}
                disabled={currentIndex <= 0}
                onClick={onPrevProduct}
              >
                上一款
              </Button>
            </Tooltip>
            <Tooltip title="下一款 (Alt + ↓)">
              <Button
                icon={<RightOutlined />}
                iconPosition="end"
                disabled={currentIndex >= productsCount - 1 || !productsCount}
                onClick={onNextProduct}
              >
                下一款
              </Button>
            </Tooltip>
          </Space>
        </div>

        {exportLocation && (
          <div className="kcg-export-card">
            <div className="kcg-export-card-info">
              <strong>{exportLocation.name}</strong>
              <span className="kcg-export-path">{exportLocation.path}</span>
              {exportOpenStatus && (
                <span className={exportOpenStatus.error ? 'kcg-text-danger' : 'kcg-text-ok'}>
                  {exportOpenStatus.text}
                </span>
              )}
            </div>
            <Space size={6}>
              <Button size="small" icon={<FileOutlined />} onClick={() => onOpenExportFile(exportLocation.path)}>
                {exportLocation.isPdf ? '打开 PDF' : '打开文件'}
              </Button>
              <Button
                size="small"
                icon={<FolderOpenOutlined />}
                onClick={() => onRevealExportFile(exportLocation.path)}
              >
                打开文件夹
              </Button>
            </Space>
          </div>
        )}
      </div>
    </section>
  );
});
