import React, { useEffect, useRef, useState } from 'react';
import { Alert, Button, Checkbox, Empty, Input, Modal, Select, Space, Spin, Tabs, Tag, Typography } from 'antd';
import {
  UploadOutlined,
  RotateRightOutlined,
  DeleteOutlined,
  PrinterOutlined,
  FilePdfOutlined,
  RollbackOutlined,
  CameraOutlined,
  FileTextOutlined,
} from '@ant-design/icons';
import { FIELD_LABELS, rotateDataUrl90 } from '../utils/productUtils';

const { Text } = Typography;
const { TextArea } = Input;

const TARGET_SECTION_OPTIONS = [
  { value: 'all', label: '全部识别' },
  { value: 'nutrition', label: '仅营养成分表' },
  { value: 'ingredients', label: '仅配料表' },
  { value: 'basic', label: '仅基础信息' },
];

/* 1. Local Photo OCR & Smart Text Paste Modal */
export function OcrModal({ open, onClose, apiPost, onApplyResult, targetComponent = null }) {
  const [activeTab, setActiveTab] = useState('photo');
  const [engineStatus, setEngineStatus] = useState('正在检查本地 OCR 引擎…');
  const [photos, setPhotos] = useState([]);
  const [pastedText, setPastedText] = useState('');
  const [targetSection, setTargetSection] = useState('all');
  const [autoFill, setAutoFill] = useState(true);
  const [fillBlankOnly, setFillBlankOnly] = useState(true);
  const [running, setRunning] = useState(false);
  const [feedback, setFeedback] = useState('');
  const [result, setResult] = useState(null);
  const [resultSource, setResultSource] = useState('photo');
  const [dragOver, setDragOver] = useState(false);
  const fileRef = useRef(null);

  useEffect(() => {
    if (!open) return;
    setResult(null);
    setFeedback('');
    fetch('/api/ocr/status')
      .then((r) => r.json())
      .then((s) =>
        setEngineStatus(
          s.available ? `本地引擎就绪（${s.engine || 'RapidOCR'}）` : s.message || '本地 OCR 引擎未就绪'
        )
      )
      .catch(() => setEngineStatus('无法读取本地 OCR 引擎状态'));
  }, [open]);

  const addFiles = async (fileList) => {
    const incoming = Array.from(fileList || []).filter((f) => f.type.startsWith('image/'));
    const remaining = Math.max(0, 5 - photos.length);
    const added = [];
    for (let i = 0; i < Math.min(incoming.length, remaining); i++) {
      const file = incoming[i];
      const dataUrl = await new Promise((res, rej) => {
        const reader = new FileReader();
        reader.onload = () => res(reader.result);
        reader.onerror = () => rej(new Error('读取图片失败'));
        reader.readAsDataURL(file);
      });
      const idx = photos.length + i;
      added.push({
        id: crypto.randomUUID(),
        name: file.name,
        role: idx === 0 ? 'front' : idx === 1 ? 'back' : 'nutrition',
        dataUrl,
      });
    }
    if (added.length) setPhotos((prev) => [...prev, ...added]);
  };

  const handleRotate = async (idx) => {
    try {
      const rotated = await rotateDataUrl90(photos[idx].dataUrl);
      setPhotos((prev) => prev.map((item, i) => (i === idx ? { ...item, dataUrl: rotated } : item)));
    } catch {}
  };

  const finishExtraction = (res, source) => {
    setResult(res);
    setResultSource(source);
    const filledLabels = Object.entries(res.fields || {})
      .filter(([, f]) => f && f.value !== null && f.value !== undefined && f.status !== 'missing')
      .map(([k]) => (FIELD_LABELS[k] || k).split('（')[0]);
    const hasCandidates = !targetComponent && Array.isArray(res.candidates) && res.candidates.length > 0;
    const applyPhotos = source === 'photo' ? photos : [];
    if (autoFill && !hasCandidates) {
      onApplyResult(res, applyPhotos, { mode: 'current', fillBlankOnly });
      onClose();
      return;
    }
    const prefix = source === 'text' ? '解析完成' : '识别完成';
    setFeedback(
      filledLabels.length
        ? `${prefix}：提取 ${filledLabels.length} 项（${filledLabels.slice(0, 6).join('、')}${
            filledLabels.length > 6 ? ' 等' : ''
          }）`
        : `${prefix}：未提取到可直接填入的字段，请检查内容或手动核对`
    );
  };

  const handleRunPhoto = async () => {
    if (!photos.length || running) return;
    setRunning(true);
    setFeedback('正在本地识别包装文字与营养表…');
    setResult(null);
    try {
      const payload = {
        images: photos.map(({ id, name, role, dataUrl }) => ({ id, name, role, dataUrl })),
      };
      const res = await (await apiPost('/api/ocr/extract', payload)).json();
      finishExtraction(res, 'photo');
    } catch (err) {
      setFeedback('识别失败：' + err.message);
    } finally {
      setRunning(false);
    }
  };

  const handleRunText = async () => {
    const trimmed = pastedText.trim();
    if (!trimmed || running) return;
    setRunning(true);
    setFeedback('正在智能解析粘贴文本…');
    setResult(null);
    try {
      const res = await (await apiPost('/api/parse-text', { text: trimmed, targetSection })).json();
      finishExtraction(res, 'text');
    } catch (err) {
      setFeedback('解析失败：' + err.message);
    } finally {
      setRunning(false);
    }
  };

  const applyPhotos = resultSource === 'photo' ? photos : [];
  const extractedPreviewEntries = Object.entries(result?.fields || {}).filter(
    ([, f]) => f && f.value !== null && f.value !== undefined && f.status !== 'missing' && String(f.value).trim() !== ''
  );

  const photoTabContent = (
    <>
      <div className="kcg-modal-subtitle">{engineStatus}</div>
      <div
        className={`kcg-ocr-dropzone${dragOver ? ' is-dragover' : ''}`}
        onClick={() => fileRef.current?.click()}
        onDragOver={(e) => {
          e.preventDefault();
          setDragOver(true);
        }}
        onDragLeave={() => setDragOver(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragOver(false);
          addFiles(e.dataTransfer.files);
        }}
      >
        <input
          ref={fileRef}
          type="file"
          accept="image/*"
          multiple
          hidden
          onChange={(e) => {
            addFiles(e.target.files);
            e.target.value = '';
          }}
        />
        <UploadOutlined style={{ fontSize: 22, color: 'var(--kcg-accent)' }} />
        <strong>拖入或选择 1–5 张包装照片</strong>
        <Text type="secondary" style={{ fontSize: 12 }}>
          支持正面、背面与营养成分表特写；横拍照片自动纠偏；识别全程在本地完成，不上传云端。
        </Text>
      </div>

      {photos.length > 0 && (
        <div className="kcg-ocr-photo-grid">
          {photos.map((item, idx) => (
            <div key={item.id} className="kcg-ocr-photo-card">
              <img src={item.dataUrl} alt={item.name} />
              <Select
                size="small"
                value={item.role}
                style={{ width: '100%' }}
                options={[
                  { value: 'front', label: '正面' },
                  { value: 'back', label: '背面' },
                  { value: 'nutrition', label: '营养表特写' },
                ]}
                onChange={(v) => setPhotos((prev) => prev.map((p, i) => (i === idx ? { ...p, role: v } : p)))}
              />
              <Space size={6} style={{ width: '100%', justifyContent: 'space-between' }}>
                <Button size="small" icon={<RotateRightOutlined />} onClick={() => handleRotate(idx)}>
                  旋转
                </Button>
                <Button
                  size="small"
                  danger
                  icon={<DeleteOutlined />}
                  onClick={() => setPhotos((prev) => prev.filter((_, i) => i !== idx))}
                >
                  移除
                </Button>
              </Space>
            </div>
          ))}
        </div>
      )}

      <div className="kcg-ocr-actions-bar">
        <Space size={12} wrap>
          <Button type="primary" loading={running} disabled={!photos.length} onClick={handleRunPhoto}>
            开始本地识别
          </Button>
          <Checkbox checked={autoFill} onChange={(e) => setAutoFill(e.target.checked)}>
            {targetComponent ? '识别后自动填入当前口味' : '识别后自动填入当前产品'}
          </Checkbox>
          {autoFill && (
            <Checkbox checked={fillBlankOnly} onChange={(e) => setFillBlankOnly(e.target.checked)}>
              仅补空白（不覆盖已有）
            </Checkbox>
          )}
        </Space>
        {feedback && (
          <Text type="secondary" style={{ fontSize: 12 }}>
            {feedback}
          </Text>
        )}
      </div>
    </>
  );

  const textTabContent = (
    <>
      <div className="kcg-modal-subtitle">
        直接粘贴微信、Word、表格或手机识图复制的中文/英文产品资料，自动提取基础信息、配料表与营养成分表。
      </div>
      <TextArea
        rows={7}
        value={pastedText}
        onChange={(e) => setPastedText(e.target.value)}
        placeholder="直接粘贴微信/Word/手机识图复制的产品中文或英文资料、配料表或营养成分表…"
        maxLength={30000}
        showCount
      />
      <div className="kcg-ocr-actions-bar">
        <Space size={10} wrap>
          <Select
            value={targetSection}
            onChange={setTargetSection}
            options={TARGET_SECTION_OPTIONS}
            style={{ width: 144 }}
          />
          <Button type="primary" loading={running} disabled={!pastedText.trim()} onClick={handleRunText}>
            开始智能解析
          </Button>
          <Checkbox checked={autoFill} onChange={(e) => setAutoFill(e.target.checked)}>
            解析后自动填入
          </Checkbox>
          {autoFill && (
            <Checkbox checked={fillBlankOnly} onChange={(e) => setFillBlankOnly(e.target.checked)}>
              仅补空白（不覆盖已有）
            </Checkbox>
          )}
        </Space>
        {feedback && (
          <Text type="secondary" style={{ fontSize: 12 }}>
            {feedback}
          </Text>
        )}
      </div>
    </>
  );

  return (
    <Modal
      open={open}
      onCancel={onClose}
      title="包装 OCR / 文本智能解析"
      width={720}
      footer={null}
      destroyOnClose={false}
    >
      {targetComponent && (
        <Alert
          type="info"
          showIcon
          message={`目标：当前口味 / 料包 · ${targetComponent.name}（仅更新该口味的名称、净重、配料、过敏源与每 100g 营养数据，不影响父商品及其他口味）`}
          style={{ marginBottom: 12, fontSize: 12 }}
        />
      )}
      <Tabs
        activeKey={activeTab}
        onChange={(key) => {
          setActiveTab(key);
          setFeedback('');
        }}
        items={[
          {
            key: 'photo',
            label: (
              <span>
                <CameraOutlined style={{ marginRight: 6 }} />
                照片本地 OCR
              </span>
            ),
            children: photoTabContent,
          },
          {
            key: 'text',
            label: (
              <span>
                <FileTextOutlined style={{ marginRight: 6 }} />
                粘贴文本智能解析
              </span>
            ),
            children: textTabContent,
          },
        ]}
      />

      {result && (
        <div className="kcg-ocr-result-box">
          {extractedPreviewEntries.length > 0 && (
            <div className="kcg-ocr-preview-tags">
              {extractedPreviewEntries.slice(0, 10).map(([key, meta]) => (
                <Tag key={key} color="purple" bordered={false} style={{ margin: 0, fontSize: 12 }}>
                  {(FIELD_LABELS[key] || key).split('（')[0]}：{String(meta.value).slice(0, 24)}
                  {String(meta.value).length > 24 ? '…' : ''}
                </Tag>
              ))}
              {extractedPreviewEntries.length > 10 && (
                <Tag bordered={false} style={{ margin: 0, fontSize: 12 }}>
                  +{extractedPreviewEntries.length - 10} 项
                </Tag>
              )}
            </div>
          )}
          {Array.isArray(result.warnings) && result.warnings.length > 0 && (
            <Alert type="warning" showIcon message={result.warnings.join('；')} style={{ fontSize: 12 }} />
          )}
          {!targetComponent && Array.isArray(result.candidates) && result.candidates.length > 0 && (
            <div className="kcg-ocr-candidates">
              <Text strong style={{ fontSize: 12 }}>
                匹配到已有商品：
              </Text>
              {result.candidates.slice(0, 3).map((cand) => (
                <div key={cand.sku} className="kcg-ocr-candidate-row">
                  <span>
                    {cand.sku} · {cand.name || ''}
                    {cand.reason ? `（${cand.reason}）` : ''}
                  </span>
                  <Button
                    size="small"
                    onClick={() => {
                      onApplyResult(result, applyPhotos, { mode: 'sku', targetSku: cand.sku, fillBlankOnly });
                      onClose();
                    }}
                  >
                    对比更新已有商品
                  </Button>
                </div>
              ))}
            </div>
          )}
          <Space size={8} wrap>
            <Button
              type="primary"
              onClick={() => {
                onApplyResult(result, applyPhotos, { mode: 'current', fillBlankOnly: true });
                onClose();
              }}
            >
              {targetComponent ? '仅补空白填入当前口味' : '仅补空白字段'}
            </Button>
            <Button
              onClick={() => {
                onApplyResult(result, applyPhotos, { mode: 'current', fillBlankOnly: false });
                onClose();
              }}
            >
              {targetComponent ? '覆盖填入当前口味' : '覆盖写入当前产品'}
            </Button>
            {!targetComponent && (
              <Button
                onClick={() => {
                  onApplyResult(result, applyPhotos, { mode: 'new', fillBlankOnly: false });
                  onClose();
                }}
              >
                新建商品草稿
              </Button>
            )}
          </Space>
        </div>
      )}
    </Modal>
  );
}

/* 2. Excel/CSV Import Diff Preview Modal */
export function ImportDiffModal({ data, onCancel, onConfirm }) {
  if (!data) return null;
  const { previewData, fileName } = data;
  const summary = previewData.summary || {
    total: previewData.items.length,
    new: 0,
    changed: 0,
    unchanged: 0,
  };
  const interesting = previewData.items.filter((item) => item.status !== 'unchanged');

  return (
    <Modal
      open={Boolean(data)}
      onCancel={onCancel}
      onOk={onConfirm}
      okText="确认导入"
      cancelText="取消"
      title={`导入预览 · ${fileName}`}
      width={680}
    >
      <Text type="secondary" style={{ display: 'block', marginBottom: 10, fontSize: 12 }}>
        空白单元格将保留已有字段值，不会覆盖清空。确认后写入当前工作区。
      </Text>
      <div className="kcg-diff-summary">
        <span>
          共 <strong>{summary.total}</strong> 款
        </span>
        <span>
          新增 <strong>{summary.new}</strong> 款
        </span>
        <span>
          变更 <strong>{summary.changed}</strong> 款
        </span>
        <span>
          无变化 <strong>{summary.unchanged}</strong> 款
        </span>
      </div>
      <div className="kcg-diff-list">
        {!interesting.length ? (
          <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="所有导入记录与现有产品一致，无字段变更" />
        ) : (
          interesting.slice(0, 80).map((item, idx) => {
            const rowObj = item.product || item.merged || {};
            const name = rowObj.ChineseName || rowObj.ProductName || '未命名';
            return (
              <div key={idx} className="kcg-diff-item">
                <div className="kcg-diff-item-head">
                  <span>
                    {item.sku || '无 SKU'} · {name}
                  </span>
                  <Tag color={item.status === 'new' ? 'success' : 'warning'} bordered={false} style={{ margin: 0 }}>
                    {item.status === 'new' ? '新增' : '变更'}
                  </Tag>
                </div>
                {Array.isArray(item.changes) && item.changes.length > 0 && (
                  <div className="kcg-diff-changes">
                    {item.changes.slice(0, 12).map((ch, cidx) => (
                      <div key={cidx}>
                        {ch.label || ch.field}：<code>{ch.old === '' || ch.old == null ? '（空）' : String(ch.old)}</code> →{' '}
                        <code>{ch.new === '' || ch.new == null ? '（空）' : String(ch.new)}</code>
                      </div>
                    ))}
                    {item.changes.length > 12 && <div>…另有 {item.changes.length - 12} 项变更</div>}
                  </div>
                )}
              </div>
            );
          })
        )}
      </div>
    </Modal>
  );
}

/* 3. Trash Modal */
export function TrashModal({ open, onClose, savedTrash, draftTrash, onRestore }) {
  const [busyKey, setBusyKey] = useState(null);
  const [err, setErr] = useState('');
  const all = [...savedTrash, ...draftTrash];

  useEffect(() => {
    if (open) setErr('');
  }, [open]);

  return (
    <Modal open={open} onCancel={onClose} title="产品回收站" width={540} footer={<Button onClick={onClose}>关闭</Button>}>
      {err && <Alert type="error" message={err} showIcon style={{ marginBottom: 12 }} />}
      {!all.length ? (
        <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="回收站为空" />
      ) : (
        <div className="kcg-trash-list">
          {all.map((row, idx) => {
            const k = row._savedId || `${row.SKU}-${idx}`;
            return (
              <div key={k} className="kcg-trash-row">
                <span>
                  {row.SKU} · {row.ChineseName || row.ProductName || '未命名'}
                </span>
                <Button
                  size="small"
                  icon={<RollbackOutlined />}
                  loading={busyKey === k}
                  onClick={async () => {
                    setBusyKey(k);
                    setErr('');
                    try {
                      await onRestore(row);
                    } catch (e) {
                      setErr(e.message);
                    } finally {
                      setBusyKey(null);
                    }
                  }}
                >
                  恢复
                </Button>
              </div>
            );
          })}
        </div>
      )}
    </Modal>
  );
}

/* 4. Backup Recovery Modal */
export function BackupModal({ open, onClose, onRestoreProduct, onRestoreDraft }) {
  const [backups, setBackups] = useState([]);
  const [selectedId, setSelectedId] = useState('');
  const [detail, setDetail] = useState(null);
  const [loading, setLoading] = useState(false);
  const [feedback, setFeedback] = useState({ text: '', error: false });
  const [pendingConfirm, setPendingConfirm] = useState(null);
  const [operating, setOperating] = useState(false);

  useEffect(() => {
    if (!open) return;
    setPendingConfirm(null);
    setDetail(null);
    setFeedback({ text: '正在读取备份列表…', error: false });
    fetch('/api/workspace/backups')
      .then(async (r) => {
        const res = await r.json();
        if (!r.ok) throw new Error(res.error || '无法读取备份列表');
        return res;
      })
      .then((res) => {
        const list = res.backups || [];
        setBackups(list);
        if (list.length) {
          setSelectedId(list[0].id);
        } else {
          setSelectedId('');
          setFeedback({ text: '目前没有可恢复的备份。', error: false });
        }
      })
      .catch((e) => setFeedback({ text: e.message, error: true }));
  }, [open]);

  useEffect(() => {
    if (!open || !selectedId) return;
    let cancelled = false;
    setLoading(true);
    setPendingConfirm(null);
    setFeedback({ text: '正在读取备份…', error: false });
    fetch('/api/workspace/backup-detail?id=' + encodeURIComponent(selectedId))
      .then(async (r) => {
        const res = await r.json();
        if (!r.ok) throw new Error(res.error || '无法读取备份');
        return res;
      })
      .then((res) => {
        if (cancelled) return;
        setDetail(res);
        setFeedback({
          text: res.products?.length ? `备份包含 ${res.products.length} 款保存产品。` : '此备份没有保存产品。',
          error: false,
        });
      })
      .catch((e) => {
        if (!cancelled) {
          setDetail(null);
          setFeedback({ text: e.message, error: true });
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [open, selectedId]);

  const runConfirm = async () => {
    if (!pendingConfirm || operating) return;
    setOperating(true);
    setFeedback({ text: '正在备份当前资料并恢复…', error: false });
    try {
      const msg = await pendingConfirm.run();
      setPendingConfirm(null);
      setFeedback({ text: msg || '恢复完成', error: false });
    } catch (e) {
      setFeedback({ text: e.message, error: true });
    } finally {
      setOperating(false);
    }
  };

  return (
    <Modal
      open={open}
      onCancel={onClose}
      title="恢复备份"
      width={660}
      footer={
        <Space>
          <Button
            disabled={!detail?.workspaceState || operating}
            onClick={() =>
              setPendingConfirm({
                text: '恢复所选时间的编辑草稿与设置。相同产品的现有草稿以备份为准，新增加的草稿保留；正式保存的产品资料库保留。',
                run: () => onRestoreDraft(detail.id),
              })
            }
          >
            恢复编辑草稿与设置
          </Button>
          <Button type="primary" onClick={onClose} disabled={operating}>
            关闭
          </Button>
        </Space>
      }
    >
      <Text type="secondary" style={{ display: 'block', marginBottom: 12, fontSize: 12 }}>
        自动备份保留最近 30 天，手动备份单独保留。选择备份时间后，可单独恢复任意产品或恢复草稿设置。
      </Text>
      <Select
        value={selectedId || undefined}
        disabled={!backups.length || operating}
        style={{ width: '100%', marginBottom: 12 }}
        placeholder="选择备份时间"
        options={backups.map((entry) => ({
          value: entry.id,
          label: `${new Intl.DateTimeFormat('zh-CN', {
            dateStyle: 'short',
            timeStyle: 'medium',
            timeZone: 'Asia/Shanghai',
            hour12: false,
          }).format(new Date(entry.createdAt))} · ${entry.reason === 'manual' ? '手动备份' : '自动备份'} · ${
            entry.productCount
          } 款产品`,
        }))}
        onChange={setSelectedId}
      />

      {feedback.text && (
        <div className={`kcg-backup-feedback${feedback.error ? ' is-error' : ''}`}>{feedback.text}</div>
      )}

      {pendingConfirm && (
        <div className="kcg-backup-confirm">
          <p>{pendingConfirm.text}</p>
          <Space>
            <Button type="primary" size="small" loading={operating} onClick={runConfirm}>
              确认恢复
            </Button>
            <Button size="small" disabled={operating} onClick={() => setPendingConfirm(null)}>
              取消
            </Button>
          </Space>
        </div>
      )}

      <Spin spinning={loading}>
        <div className="kcg-backup-products">
          {(detail?.products || []).map((row) => (
            <div key={row._savedId} className="kcg-backup-product-row">
              <div>
                <strong>{row.ChineseName || row.ProductName || '未命名产品'}</strong>
                <div className="kcg-tabular-muted" style={{ fontSize: 12 }}>
                  {row.SKU || ''} · 历史版本 {row._savedRevision}
                </div>
              </div>
              <Button
                size="small"
                disabled={operating}
                onClick={() =>
                  setPendingConfirm({
                    text: `将「${row.ChineseName || row.ProductName || row.SKU}」恢复到所选备份中的资料。同一产品当前资料将更新，其他产品保留。`,
                    run: () => onRestoreProduct(detail.id, row),
                  })
                }
              >
                恢复此产品
              </Button>
            </div>
          ))}
        </div>
      </Spin>
    </Modal>
  );
}

/* 5. Print Preview Modal */
export function PrintModal({ printData, onClose, onOpenSavedPdf }) {
  const iframeRef = useRef(null);
  const [ready, setReady] = useState(false);
  const [helpText, setHelpText] = useState(
    '请选择“实际大小 / 100%”，关闭“适合页面”和页眉页脚。若没有出现系统打印窗口，请打开已保存的 PDF 打印。'
  );

  useEffect(() => {
    if (printData) {
      setReady(false);
      setHelpText(
        '请选择“实际大小 / 100%”，关闭“适合页面”和页眉页脚。若没有出现系统打印窗口，请打开已保存的 PDF 打印。'
      );
    }
  }, [printData]);

  if (!printData) return null;

  const handleLoad = async () => {
    const frame = iframeRef.current;
    if (!frame?.contentDocument) return;
    try {
      await frame.contentDocument.fonts.ready;
      await Promise.all(Array.from(frame.contentDocument.images).map((img) => img.decode()));
      const imageSources = new Set(
        Array.from(frame.contentDocument.querySelectorAll('svg image'))
          .map((source) => source.getAttribute('href') || source.getAttributeNS('http://www.w3.org/1999/xlink', 'href'))
          .filter(Boolean)
      );
      await Promise.all(
        Array.from(imageSources).map(async (source) => {
          const img = new Image();
          img.src = source;
          await img.decode();
        })
      );
      setReady(true);
    } catch {
      setHelpText('打印预览资源未加载完成，请使用“打开已保存 PDF 打印”。');
    }
  };

  return (
    <Modal
      open={Boolean(printData)}
      onCancel={onClose}
      title={`打印当前标签 · ${printData.dim.w} × ${printData.dim.h} mm`}
      width={660}
      footer={
        <Space>
          <Button
            type="primary"
            icon={<PrinterOutlined />}
            disabled={!ready}
            onClick={() => {
              try {
                iframeRef.current?.contentWindow?.focus();
                iframeRef.current?.contentWindow?.print();
              } catch {
                setHelpText('当前浏览器无法打开系统打印窗口，请点击“打开已保存 PDF 打印”。');
              }
            }}
          >
            打开系统打印窗口
          </Button>
          <Button
            icon={<FilePdfOutlined />}
            onClick={async () => {
              try {
                const msg = await onOpenSavedPdf(printData.savedTo);
                setHelpText(`${msg}；PDF 保存于：${printData.savedTo}`);
              } catch (e) {
                setHelpText('无法打开 PDF：' + e.message);
              }
            }}
          >
            打开已保存 PDF 打印
          </Button>
          <Button onClick={onClose}>关闭预览</Button>
        </Space>
      }
    >
      <Text type="secondary" style={{ display: 'block', marginBottom: 10, fontSize: 12 }}>
        {helpText}
      </Text>
      <iframe
        ref={iframeRef}
        title="标签打印预览"
        className="kcg-print-iframe"
        srcDoc={printData.srcdoc}
        onLoad={handleLoad}
      />
    </Modal>
  );
}

/* 6. Delete Confirmation Modal */
export function DeleteConfirmModal({ rows, onCancel, onConfirm }) {
  if (!rows || !rows.length) return null;
  return (
    <Modal
      open={Boolean(rows && rows.length)}
      onCancel={onCancel}
      onOk={onConfirm}
      okText="移至回收站"
      okButtonProps={{ danger: true }}
      cancelText="取消"
      title={`删除 ${rows.length} 款产品？`}
      width={480}
    >
      <Text type="secondary" style={{ display: 'block', marginBottom: 10, fontSize: 12 }}>
        产品会移至回收站。已保存产品可恢复已保存版本，未保存修改不会恢复。
      </Text>
      <ul className="kcg-delete-list">
        {rows.slice(0, 15).map((r, i) => (
          <li key={i}>
            {r.SKU} · {r.ChineseName || r.ProductName || '未命名'}
          </li>
        ))}
        {rows.length > 15 && <li>…另有 {rows.length - 15} 款产品</li>}
      </ul>
    </Modal>
  );
}
