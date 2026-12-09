import React, { useMemo, useRef, useState } from 'react';
import {
  Alert,
  Button,
  Collapse,
  Empty,
  Input,
  Popover,
  Segmented,
  Select,
  Space,
  Switch,
  Tabs,
  Tag,
  Tooltip,
} from 'antd';
import {
  SaveOutlined,
  FileTextOutlined,
  CheckCircleOutlined,
  ExclamationCircleOutlined,
  PlusOutlined,
  CopyOutlined,
  ArrowUpOutlined,
  ArrowDownOutlined,
  DeleteOutlined,
  MergeCellsOutlined,
  QuestionCircleOutlined,
  ScanOutlined,
} from '@ant-design/icons';
import {
  CHINA_MAP,
  NUTRIENT_LABELS,
  aggregatePrint,
  componentField,
  componentRows,
  dimensions,
  editorValue,
  getActiveComponent,
  getComboSummary,
  isCombo,
  missingFieldInputNames,
  missingRequiredFields,
  savedStatus,
  vectorProp65Print,
} from '../utils/productUtils';

const { TextArea } = Input;

const SECTIONS = [
  { key: 'basic', label: '基础信息' },
  { key: 'origin', label: '制造储存' },
  { key: 'allergen', label: '过敏源' },
  { key: 'nutrition', label: '营养数据' },
  { key: 'prop65', label: 'Prop 65' },
];

const SHORT_LABELS = {
  SKU: '产品编号 (SKU)',
  ProductName: '英文品名',
  ChineseName: '中文品名',
  NetWeight: '净含量',
  Ingredients: '配料',
  Manufacturer: '制造商',
  Address: '制造商地址',
  ProductionDateText: '生产日期文字',
  ShelfLife: '保质期',
  CountryOfOrigin: '原产国',
  Storage: '储存方式',
  ServingsPerContainer: '每包装份数',
  ServingSize: '每份大小',
  Prop65X_mm: '左边距 X',
  Prop65Y_mm: '上边距 Y',
  Prop65Width_mm: '图片宽度',
  Contains: '直接含有 (Contains)',
  MayContain: '可能含有 (May contain)',
  AllergenCustomText: '自定义过敏源文字',
  DataNote: '内部备注（不印在标签上）',
  SinglePrintMode: '单品版式',
  ComboPrintMode: '组合版式',
  ComboColumns: '每行营养表数',
  ComponentName: '子食品英文名',
  ComponentChineseName: '子食品中文名',
  ChinaServingBasis: '换算依据',
  ChinaEnergy_kJ_100g: '能量',
  Calories: '热量',
  TotalFat_g: '总脂肪',
  SaturatedFat_g: '饱和脂肪',
  TransFat_g: '反式脂肪',
  Cholesterol_mg: '胆固醇',
  Sodium_mg: '钠',
  TotalCarbohydrate_g: '总碳水',
  DietaryFiber_g: '膳食纤维',
  TotalSugars_g: '总糖',
  AddedSugars_g: '添加糖',
  Protein_g: '蛋白质',
  VitaminD_mcg: '维生素 D',
  Calcium_mg: '钙',
  Iron_mg: '铁',
  Potassium_mg: '钾',
};

const FIELD_UNITS = {
  NetWeight: 'g',
  ShelfLife: 'months',
  Prop65X_mm: 'mm',
  Prop65Y_mm: 'mm',
  Prop65Width_mm: 'mm',
  ChinaEnergy_kJ_100g: 'kJ',
  Calories: 'kcal',
  TotalFat_g: 'g',
  SaturatedFat_g: 'g',
  TransFat_g: 'g',
  Cholesterol_mg: 'mg',
  Sodium_mg: 'mg',
  TotalCarbohydrate_g: 'g',
  DietaryFiber_g: 'g',
  TotalSugars_g: 'g',
  AddedSugars_g: 'g',
  Protein_g: 'g',
  VitaminD_mcg: 'mcg',
  Calcium_mg: 'mg',
  Iron_mg: 'mg',
  Potassium_mg: 'mg',
};

const CORE_NUTRIENTS = [
  'Calories',
  'TotalFat_g',
  'SaturatedFat_g',
  'TransFat_g',
  'Sodium_mg',
  'TotalCarbohydrate_g',
  'DietaryFiber_g',
  'TotalSugars_g',
  'AddedSugars_g',
  'Protein_g',
];

const TRACE_NUTRIENTS = ['Cholesterol_mg', 'VitaminD_mcg', 'Calcium_mg', 'Iron_mg', 'Potassium_mg'];

const CORE_CHINA_KEYS = [
  'ChinaEnergy_kJ_100g',
  'ChinaTotalFat_g_100g',
  'ChinaSaturatedFat_g_100g',
  'ChinaTransFat_g_100g',
  'ChinaSodium_mg_100g',
  'ChinaTotalCarbohydrate_g_100g',
  'ChinaDietaryFiber_g_100g',
  'ChinaTotalSugars_g_100g',
  'ChinaAddedSugars_g_100g',
  'ChinaProtein_g_100g',
];

const TRACE_CHINA_KEYS = [
  'ChinaCholesterol_mg_100g',
  'ChinaVitaminD_mcg_100g',
  'ChinaCalcium_mg_100g',
  'ChinaIron_mg_100g',
  'ChinaPotassium_mg_100g',
];

const REQUIRED_KEYS = new Set([
  'SKU',
  'ProductName',
  'NetWeight',
  'Ingredients',
  'ComponentName',
  'ServingsPerContainer',
  'ServingSize',
  'Manufacturer',
  'Address',
  'ShelfLife',
  'CountryOfOrigin',
  'Storage',
]);

function getShortLabel(key) {
  if (SHORT_LABELS[key]) return SHORT_LABELS[key];
  if (key.startsWith('China') && key.endsWith('_100g')) {
    const base = key.slice(5, -5);
    return SHORT_LABELS[base] || NUTRIENT_LABELS[base]?.split('（')[0] || key;
  }
  if (key.endsWith('_DV')) {
    const base = key.slice(0, -3);
    return (SHORT_LABELS[base] || base) + ' %DV';
  }
  return key;
}

function getFieldUnit(key) {
  if (FIELD_UNITS[key]) return FIELD_UNITS[key];
  if (key.startsWith('China') && key.endsWith('_100g')) {
    const base = key.slice(5, -5);
    return FIELD_UNITS[base] || '';
  }
  if (key.endsWith('_DV')) return '%';
  return '';
}

const FieldControl = React.memo(
  function FieldControl({
    fieldKey,
    row,
    record,
    schema,
    componentId,
    isMissing,
    showMissingError,
    isHighlighted,
    isReadOnly,
    isDisabled,
    ocrMeta,
    compact = false,
    extraRight = null,
    onFieldChange,
    onHighlightOcr,
    onSwitchPrintMode,
  }) {
    const name = componentId ? componentField(componentId, fieldKey) : fieldKey;
    const shortLabel = getShortLabel(fieldKey);
    const unit = getFieldUnit(fieldKey);
    const nutrient = schema.nutrients.find((x) => x[0] === fieldKey);
    const rawVal = record?.[fieldKey];
    const displayVal = nutrient ? editorValue(fieldKey, rawVal) : rawVal ?? '';
    const dim = dimensions(row);
    const isRequired = REQUIRED_KEYS.has(fieldKey);
    const showErrorStatus = (isMissing && showMissingError) || isHighlighted;

    let control = null;

    if (['SinglePrintMode', 'ComboColumns', 'ComboPrintMode'].includes(fieldKey)) {
      const map = {
        SinglePrintMode: [
          { value: 'standard', label: '标准竖版 · 方形贴纸' },
          { value: 'tabular', label: 'FDA 横版 · 矮宽贴纸' },
          { value: 'dual_column', label: 'FDA 双列 · 每份+整包' },
        ],
        ComboPrintMode: [
          { value: 'panels', label: '原版 · 同页多张营养表' },
          { value: 'readable', label: '清晰打印 · 独立营养表' },
          { value: 'aggregate', label: '北美多列 · 合并营养表' },
        ],
        ComboColumns: [
          { value: 'auto', label: '自动适配' },
          { value: '1', label: '每行 1 张' },
          { value: '2', label: '每行 2 张' },
          { value: '3', label: '每行 3 张' },
          { value: '4', label: '每行 4 张' },
        ],
      };
      const fallback = { SinglePrintMode: 'standard', ComboPrintMode: 'panels', ComboColumns: 'auto' }[fieldKey];
      control = (
        <Select
          size="middle"
          value={displayVal || fallback}
          options={map[fieldKey]}
          disabled={isDisabled}
          onChange={(v) => {
            if (fieldKey === 'ComboPrintMode' || fieldKey === 'SinglePrintMode') onSwitchPrintMode(name, v);
            else onFieldChange(name, v);
          }}
          style={{ width: '100%' }}
        />
      );
    } else if (fieldKey === 'ChinaServingBasis') {
      control = (
        <Segmented
          block
          size="small"
          value={displayVal || 'package'}
          options={[
            { value: 'package', label: '整包（按净含量）' },
            { value: 'serving', label: '每份（按每份克数）' },
          ]}
          onChange={(v) => onFieldChange(name, v)}
        />
      );
    } else if (fieldKey === 'Contains' || fieldKey === 'MayContain') {
      const selectedTags = String(displayVal || '')
        .split(/[,，、;；]/)
        .map((x) => x.trim())
        .filter(Boolean);
      control = (
        <Select
          mode="tags"
          allowClear
          size="middle"
          placeholder={fieldKey === 'Contains' ? '选择或输入直接含有的过敏源' : '选择或输入可能含有的过敏源'}
          value={selectedTags}
          options={schema.allergens.map((a) => ({ value: a, label: a }))}
          onChange={(vals) => onFieldChange(name, vals.join(', '))}
          style={{ width: '100%' }}
        />
      );
    } else if (['Ingredients', 'Address', 'Prop65Text', 'AllergenCustomText', 'DataNote'].includes(fieldKey)) {
      control = (
        <TextArea
          name={name}
          value={displayVal}
          readOnly={isReadOnly}
          disabled={isDisabled}
          status={showErrorStatus ? 'error' : undefined}
          placeholder={fieldKey === 'DataNote' ? '选填：记录数据来源或内部备注，不会印在标签上' : undefined}
          autoSize={{ minRows: fieldKey === 'Ingredients' ? 3 : 2, maxRows: 6 }}
          onChange={(e) => onFieldChange(name, e.target.value)}
          onFocus={() => ocrMeta && onHighlightOcr(fieldKey)}
          onClick={() => ocrMeta && onHighlightOcr(fieldKey)}
        />
      );
    } else {
      const isNumField = Boolean(nutrient || CHINA_MAP[fieldKey] || fieldKey.endsWith('_DV') || fieldKey.endsWith('_mm'));
      const suffixUnit = fieldKey === 'NetWeight' ? 'g' : fieldKey === 'ShelfLife' ? 'months' : '';
      let inputType = isNumField ? 'number' : 'text';
      let shownVal = displayVal;
      if (suffixUnit) {
        const numeric = String(displayVal)
          .trim()
          .match(fieldKey === 'NetWeight' ? /^(\d+(?:\.\d+)?)\s*g?$/i : /^(\d+(?:\.\d+)?)\s*(?:months?)?$/i);
        if (numeric || displayVal === '') {
          inputType = 'number';
          shownVal = numeric ? numeric[1] : '';
        }
      }
      if (fieldKey === 'ProductionDateText' && !shownVal) {
        shownVal = 'See package';
      }

      control = (
        <Input
          name={name}
          size={compact ? 'small' : 'middle'}
          type={inputType}
          value={shownVal}
          min={isNumField ? (fieldKey === 'Prop65Width_mm' ? 2 : 0) : suffixUnit ? 0 : undefined}
          max={fieldKey.endsWith('_mm') ? Math.max(dim.w, dim.h) : undefined}
          step={fieldKey.endsWith('_mm') ? '0.1' : suffixUnit === 'months' ? '1' : isNumField || suffixUnit ? 'any' : undefined}
          placeholder={
            nutrient || CHINA_MAP[fieldKey]
              ? '0'
              : fieldKey === 'ServingsPerContainer'
              ? '如 1 或 4（标签自动加 About）'
              : fieldKey === 'ServingSize'
              ? '如 60g 或 2 oz'
              : undefined
          }
          suffix={unit && (inputType === 'number' || isNumField) ? <span className="kcg-input-unit">{unit}</span> : undefined}
          readOnly={isReadOnly}
          disabled={isDisabled}
          status={showErrorStatus ? 'error' : undefined}
          onChange={(e) => {
            const val = e.target.value;
            const stored =
              val && suffixUnit && inputType === 'number'
                ? val + (suffixUnit === 'g' ? 'g' : ' months')
                : val;
            onFieldChange(name, stored);
          }}
          onBlur={(e) => {
            if (nutrient) {
              const formatted = editorValue(fieldKey, e.target.value || 0);
              if (formatted !== shownVal) onFieldChange(name, formatted);
            }
          }}
          onFocus={() => ocrMeta && onHighlightOcr(fieldKey)}
          onClick={() => ocrMeta && onHighlightOcr(fieldKey)}
        />
      );
    }

    const showRawRef =
      ocrMeta &&
      ['ProductName', 'Ingredients', 'Manufacturer', 'Address', 'Storage', 'ShelfLife'].includes(fieldKey) &&
      ocrMeta.raw;

    if (compact) {
      return (
        <div
          className={`kcg-compact-field${isHighlighted ? ' is-highlighted' : ''}`}
          data-field-name={name}
        >
          <Tooltip title={`${shortLabel} (${fieldKey})`} mouseEnterDelay={0.5}>
            <span className="kcg-compact-label">
              {shortLabel}
              {ocrMeta?.explicitZero && <span className="kcg-dot-ok" title="包装标示 0" />}
              {ocrMeta && ['missing', 'review'].includes(ocrMeta.status) && (
                <span className="kcg-dot-warn" title={ocrMeta.reason || '待核对'} />
              )}
            </span>
          </Tooltip>
          <div className="kcg-compact-input">{control}</div>
        </div>
      );
    }

    return (
      <div
        className={`kcg-field${isHighlighted ? ' is-highlighted' : ''}`}
        data-field-name={name}
      >
        <div className="kcg-field-head">
          <Tooltip title={`字段代码：${fieldKey}`} mouseEnterDelay={0.6}>
            <span className="kcg-field-label">
              {isRequired && <span className="kcg-req-star">*</span>}
              {shortLabel}
            </span>
          </Tooltip>
          <span className="kcg-field-tags">
            {extraRight}
            {ocrMeta && (ocrMeta.status === 'missing' || ocrMeta.status === 'review') && (
              <Tooltip title={ocrMeta.reason || '请核对原图识别结果'}>
                <Tag color="warning" bordered={false} style={{ margin: 0, fontSize: 11, lineHeight: '18px' }}>
                  待核对
                </Tag>
              </Tooltip>
            )}
            {ocrMeta && ocrMeta.explicitZero && (
              <Tag color="success" bordered={false} style={{ margin: 0, fontSize: 11, lineHeight: '18px' }}>
                标示 0
              </Tag>
            )}
          </span>
        </div>
        {control}
        {showRawRef && (
          <div className="kcg-ocr-raw-row">
            <span className="kcg-ocr-raw-text">原图识别：{ocrMeta.raw}</span>
            <Button
              size="small"
              type="link"
              style={{ padding: '0 4px', height: 'auto', fontSize: 12 }}
              onClick={() => onFieldChange(name, ocrMeta.raw)}
            >
              填入原文
            </Button>
          </div>
        )}
      </div>
    );
  },
  (prev, next) => {
    const key = prev.fieldKey;
    return (
      prev.fieldKey === next.fieldKey &&
      prev.componentId === next.componentId &&
      prev.compact === next.compact &&
      prev.record?.[key] === next.record?.[key] &&
      prev.isMissing === next.isMissing &&
      prev.showMissingError === next.showMissingError &&
      prev.isHighlighted === next.isHighlighted &&
      prev.isReadOnly === next.isReadOnly &&
      prev.isDisabled === next.isDisabled &&
      prev.ocrMeta === next.ocrMeta &&
      prev.row?.LabelWidth_mm === next.row?.LabelWidth_mm &&
      prev.row?.LabelHeight_mm === next.row?.LabelHeight_mm &&
      prev.row?.LabelMode === next.row?.LabelMode &&
      prev.row?.SinglePrintMode === next.row?.SinglePrintMode &&
      prev.row?.ComboPrintMode === next.row?.ComboPrintMode &&
      prev.row?.ChineseNameEnabled === next.row?.ChineseNameEnabled
    );
  }
);

export default React.memo(function EditorPane({
  products,
  currentIndex,
  schema,
  savedSignatures,
  selectedComponentId,
  onSelectComponent,
  onAddComponent,
  onCopyComponent,
  onMoveComponent,
  onDeleteComponent,
  onOpenComponentOcr,
  onRollupAllergens,
  onFieldChange,
  onSwitchLabelMode,
  onSwitchPrintMode,
  onSaveProduct,
  savingState,
  saveNotice,
  onDismissNotice,
  conversionNote,
  ocrSession,
  onHighlightOcr,
  highlightedField,
  showMissingErrors,
  onFocusMissingField,
  openSections,
  onOpenSectionsChange,
  editorBodyRef,
  onOpenLibrary,
}) {
  const row = products[currentIndex];
  const [activeNav, setActiveNav] = useState('basic');
  const scrollFrameRef = useRef(null);

  const missing = useMemo(() => missingRequiredFields(row, selectedComponentId), [row, selectedComponentId]);
  const missingSet = useMemo(
    () => new Set(missingFieldInputNames(row, selectedComponentId)),
    [row, selectedComponentId]
  );

  if (!row || !schema) {
    return (
      <section className="kcg-editor-pane kcg-empty-pane" aria-label="编辑标签资料">
        <Empty description="产品列表为空，可新增产品、导入 Excel 或从回收站恢复" style={{ marginTop: 80 }}>
          <Button type="primary" onClick={onOpenLibrary}>
            打开产品列表 / 回收站
          </Button>
        </Empty>
      </section>
    );
  }

  const combo = isCombo(row);
  const autoProp = vectorProp65Print(row);
  const components = combo ? componentRows(row) : [];
  const activeComp = combo ? getActiveComponent(row, selectedComponentId) : null;
  const activeCompIndex = activeComp ? components.findIndex((c) => c.id === activeComp.id) : -1;
  const comboSum = combo ? getComboSummary(row) : null;
  const prodStatus = savedStatus(row, schema, savedSignatures);

  const isFieldReadOnly = (key, rec) => {
    const enabled = rec?.ChinaNutritionEnabled === 'YES';
    if (!enabled) return false;
    if (['ServingSize', 'ServingsPerContainer'].includes(key)) {
      return (rec.ChinaServingBasis || 'package') === 'package';
    }
    const baseKey = key.endsWith('_DV') ? key.slice(0, -3) : key;
    const chinaKey = Object.entries(CHINA_MAP).find(([, target]) => target === baseKey)?.[0];
    if (chinaKey) {
      return rec[chinaKey] !== '' && rec[chinaKey] != null;
    }
    return false;
  };

  const renderField = (key, compId = null, opts = {}) => {
    const rec = compId ? components.find((c) => c.id === compId) : row;
    const name = compId ? componentField(compId, key) : key;
    const ocrMeta = !compId ? ocrSession?.fields?.[key] || null : null;
    return (
      <FieldControl
        key={name}
        fieldKey={key}
        row={row}
        record={rec}
        schema={schema}
        componentId={compId}
        isMissing={missingSet.has(name)}
        showMissingError={showMissingErrors}
        isHighlighted={highlightedField === name}
        isReadOnly={isFieldReadOnly(key, rec)}
        isDisabled={autoProp && ['Prop65X_mm', 'Prop65Y_mm', 'Prop65Width_mm'].includes(key)}
        ocrMeta={ocrMeta}
        compact={Boolean(opts.compact)}
        extraRight={opts.extraRight || null}
        onFieldChange={onFieldChange}
        onHighlightOcr={onHighlightOcr}
        onSwitchPrintMode={onSwitchPrintMode}
      />
    );
  };

  const countMissingIn = (keys, compId = null) =>
    keys.filter((k) => missingSet.has(compId ? componentField(compId, k) : k)).length;

  const renderMissingDot = (count) =>
    count > 0 ? (
      <Tag color="warning" bordered={false} style={{ margin: 0, fontSize: 11, lineHeight: '18px' }}>
        缺 {count} 项
      </Tag>
    ) : null;

  const renderNutritionBlock = (compId = null) => {
    const rec = compId ? components.find((c) => c.id === compId) : row;
    const prefix = (k) => (compId ? componentField(compId, k) : k);
    const chinaMode = rec?.ChinaNutritionEnabled === 'YES';
    const dvKeys = schema.fields.filter((k) => k.endsWith('_DV'));

    const helpContent = (
      <div style={{ maxWidth: 280, fontSize: 12, lineHeight: 1.6 }}>
        <p style={{ margin: '0 0 6px' }}>
          <strong>中国每100g自动换算</strong>：直接抄录中文包装每 100g 营养表即可，系统自动将 kJ 转为 Calories，并按美国 FDA 参考值重算 %DV（NRV% 无需填写）。
        </p>
        <p style={{ margin: 0 }}>
          未提供的中国项目将使用英文区数值；空白默认按 0 计。
        </p>
      </div>
    );

    const conversionBrief = conversionNote
      ? conversionNote.split('。')[0]
      : chinaMode
      ? '已开启中国每 100g 自动换算'
      : '';

    return (
      <div className="kcg-nutrition-wrap">
        <div className="kcg-nutrition-mode-row">
          <Segmented
            size="small"
            value={chinaMode ? 'YES' : 'NO'}
            options={[
              { value: 'NO', label: '直接填英文每份' },
              { value: 'YES', label: '中国每 100g 自动换算' },
            ]}
            onChange={(v) => onFieldChange(prefix('ChinaNutritionEnabled'), v)}
          />
          <Popover content={helpContent} title="营养数据换算说明" trigger="click" placement="topRight">
            <Button type="text" size="small" icon={<QuestionCircleOutlined />} aria-label="换算说明" />
          </Popover>
        </div>

        {chinaMode ? (
          <>
            <div style={{ marginBottom: 10 }}>{renderField('ChinaServingBasis', compId)}</div>
            {(rec?.ChinaServingBasis || 'package') === 'serving' && (
              <div className="kcg-grid-2">
                {renderField('ServingsPerContainer', compId)}
                {renderField('ServingSize', compId)}
              </div>
            )}
            {conversionBrief && (
              <div className="kcg-conversion-strip">
                <span className="kcg-conversion-strip-text">{conversionBrief}</span>
                {conversionNote && (
                  <Popover
                    title="换算公式与明细"
                    content={<div style={{ maxWidth: 300, fontSize: 12, lineHeight: 1.6 }}>{conversionNote}</div>}
                    trigger="click"
                  >
                    <Button type="link" size="small" style={{ padding: 0, height: 'auto', fontSize: 12 }}>
                      查看明细
                    </Button>
                  </Popover>
                )}
              </div>
            )}

            <div className="kcg-compact-grid">
              {CORE_CHINA_KEYS.map((k) => renderField(k, compId, { compact: true }))}
            </div>

            <Collapse
              ghost
              size="small"
              className="kcg-sub-collapse"
              items={[
                {
                  key: 'trace-cn',
                  label: '微量营养素（胆固醇 / 维D / 钙 / 铁 / 钾）',
                  children: (
                    <div className="kcg-compact-grid">
                      {TRACE_CHINA_KEYS.map((k) => renderField(k, compId, { compact: true }))}
                    </div>
                  ),
                },
                {
                  key: 'en-result',
                  label: '查看 / 微调换算后的英文每份数值',
                  children: (
                    <div>
                      <div className="kcg-grid-2">
                        {renderField('ServingsPerContainer', compId)}
                        {renderField('ServingSize', compId)}
                      </div>
                      <div className="kcg-compact-grid">
                        {[...CORE_NUTRIENTS, ...TRACE_NUTRIENTS].map((k) => renderField(k, compId, { compact: true }))}
                      </div>
                    </div>
                  ),
                },
                {
                  key: 'dv',
                  label: '%DV 手动覆盖（可选）',
                  children: <div className="kcg-compact-grid">{dvKeys.map((k) => renderField(k, compId, { compact: true }))}</div>,
                },
              ]}
            />
          </>
        ) : (
          <>
            <div className="kcg-grid-2">
              {renderField('ServingsPerContainer', compId)}
              {renderField('ServingSize', compId)}
            </div>
            <div className="kcg-compact-grid">
              {CORE_NUTRIENTS.map((k) => renderField(k, compId, { compact: true }))}
            </div>
            <Collapse
              ghost
              size="small"
              className="kcg-sub-collapse"
              items={[
                {
                  key: 'trace-en',
                  label: '微量营养素（胆固醇 / 维D / 钙 / 铁 / 钾）',
                  children: (
                    <div className="kcg-compact-grid">
                      {TRACE_NUTRIENTS.map((k) => renderField(k, compId, { compact: true }))}
                    </div>
                  ),
                },
                {
                  key: 'dv',
                  label: '%DV 手动覆盖（可选）',
                  children: <div className="kcg-compact-grid">{dvKeys.map((k) => renderField(k, compId, { compact: true }))}</div>,
                },
              ]}
            />
          </>
        )}
      </div>
    );
  };

  const basicMissing = countMissingIn(
    combo ? ['SKU', 'NetWeight', 'ProductName'] : ['SKU', 'NetWeight', 'ProductName', 'Ingredients']
  );
  const originMissing = countMissingIn(['Manufacturer', 'Address', 'ShelfLife', 'CountryOfOrigin', 'Storage']);
  const allergenEnabled = row.AllergenEnabled === 'YES' || Boolean(row.Contains || row.MayContain || row.AllergenCustomText);
  const prop65Enabled = row.Prop65 !== 'NO';
  const showComboCols = combo && !aggregatePrint(row);

  const collapseItems = [
    {
      key: 'basic',
      label: (
        <span className="kcg-collapse-label" data-section-anchor="basic">
          <span>基础信息</span>
          {renderMissingDot(basicMissing)}
        </span>
      ),
      children: (
        <div className="kcg-section-body">
          <div className={showComboCols ? 'kcg-grid-3' : 'kcg-grid-2'}>
            <div className="kcg-field">
              <div className="kcg-field-head">
                <Tooltip title="字段代码：LabelMode" mouseEnterDelay={0.6}>
                  <span className="kcg-field-label">标签类型</span>
                </Tooltip>
              </div>
              <Segmented
                block
                size="middle"
                value={row.LabelMode || 'single'}
                options={[
                  { value: 'single', label: '单食品' },
                  { value: 'combo', label: '组合食品' },
                ]}
                onChange={onSwitchLabelMode}
              />
            </div>
            {renderField(combo ? 'ComboPrintMode' : 'SinglePrintMode')}
            {showComboCols && renderField('ComboColumns')}
          </div>

          <div className="kcg-grid-2">
            {renderField('SKU')}
            {renderField('NetWeight')}
          </div>

          <div className="kcg-grid-2">
            {renderField('ProductName')}
            {renderField('ChineseName', null, {
              extraRight: (
                <span className="kcg-inline-switch">
                  <span>显示在标签上</span>
                  <Switch
                    size="small"
                    checked={row.ChineseNameEnabled !== 'NO'}
                    onChange={(checked) => onFieldChange('ChineseNameEnabled', checked ? 'YES' : 'NO')}
                  />
                </span>
              ),
            })}
          </div>

          {!combo && renderField('Ingredients')}
        </div>
      ),
    },
    ...(combo
      ? [
          {
            key: 'combo',
            label: (
              <span className="kcg-collapse-label" data-section-anchor="nutrition">
                <span>口味 / 料包与营养表</span>
                <span className="kcg-tabular-muted" style={{ fontWeight: 400 }}>
                  {components.length} / 16
                </span>
              </span>
            ),
            children: (
              <div className="kcg-combo-section">
                {comboSum && (
                  <div className="kcg-combo-summary">
                    <span>{comboSum.mainText}</span>
                    {comboSum.warnText && <span className="kcg-combo-warn">{comboSum.warnText}</span>}
                  </div>
                )}

                <Tabs
                  size="small"
                  type="card"
                  activeKey={activeComp?.id}
                  onChange={(id) => onSelectComponent(id, { style: true })}
                  items={components.map((c) => ({
                    key: c.id,
                    label: c.ComponentChineseName || c.ComponentName || '未命名口味',
                  }))}
                  tabBarExtraContent={{
                    right: (
                      <Space size={4} className="kcg-combo-tab-actions">
                        <Tooltip title="拍照 OCR 或粘贴文本，仅填入当前选中的口味/料包">
                          <Button
                            size="small"
                            icon={<ScanOutlined />}
                            disabled={!activeComp}
                            onClick={() => activeComp && onOpenComponentOcr?.(activeComp.id)}
                          >
                            OCR / 文本填入
                          </Button>
                        </Tooltip>
                        <Tooltip title="新增口味/料包">
                          <Button
                            size="small"
                            type="primary"
                            ghost
                            icon={<PlusOutlined />}
                            disabled={components.length >= 16}
                            onClick={onAddComponent}
                          >
                            新增
                          </Button>
                        </Tooltip>
                        <Tooltip title="复制当前口味">
                          <Button
                            size="small"
                            icon={<CopyOutlined />}
                            disabled={components.length >= 16}
                            onClick={onCopyComponent}
                          />
                        </Tooltip>
                        <Tooltip title="前移">
                          <Button
                            size="small"
                            icon={<ArrowUpOutlined />}
                            disabled={activeCompIndex <= 0}
                            onClick={() => onMoveComponent(-1)}
                          />
                        </Tooltip>
                        <Tooltip title="后移">
                          <Button
                            size="small"
                            icon={<ArrowDownOutlined />}
                            disabled={activeCompIndex < 0 || activeCompIndex >= components.length - 1}
                            onClick={() => onMoveComponent(1)}
                          />
                        </Tooltip>
                        <Tooltip title="删除当前口味">
                          <Button
                            size="small"
                            danger
                            icon={<DeleteOutlined />}
                            disabled={components.length <= 1}
                            onClick={onDeleteComponent}
                          />
                        </Tooltip>
                      </Space>
                    ),
                  }}
                  className="kcg-combo-tabs"
                />

                {activeComp && (
                  <div className="kcg-combo-fields">
                    <div className="kcg-grid-combo-meta">
                      {renderField('ComponentName', activeComp.id)}
                      {renderField('ComponentChineseName', activeComp.id)}
                      {renderField('NetWeight', activeComp.id)}
                    </div>
                    {renderField('Ingredients', activeComp.id)}
                    <Collapse
                      ghost
                      size="small"
                      items={[
                        {
                          key: `comp-allergy-${activeComp.id}`,
                          label: '口味 / 料包过敏源（可选）',
                          children: (
                            <div className="kcg-grid-2">
                              {renderField('Contains', activeComp.id)}
                              {renderField('MayContain', activeComp.id)}
                            </div>
                          ),
                        },
                      ]}
                      className="kcg-sub-collapse"
                    />
                    {renderNutritionBlock(activeComp.id)}
                  </div>
                )}
              </div>
            ),
          },
        ]
      : []),
    {
      key: 'origin',
      label: (
        <span className="kcg-collapse-label" data-section-anchor="origin">
          <span>制造与储存</span>
          {renderMissingDot(originMissing)}
        </span>
      ),
      children: (
        <div className="kcg-section-body">
          <div className="kcg-grid-2">
            {renderField('Manufacturer')}
            {renderField('CountryOfOrigin')}
          </div>
          {renderField('Address')}
          <div className="kcg-grid-3">
            {renderField('ShelfLife')}
            {renderField('ProductionDateText')}
            {renderField('Storage')}
          </div>
        </div>
      ),
    },
    {
      key: 'allergen',
      label: (
        <span className="kcg-collapse-label" data-section-anchor="allergen">
          <span>过敏源提醒</span>
        </span>
      ),
      extra: (
        <span onClick={(e) => e.stopPropagation()}>
          <Switch
            size="small"
            checked={allergenEnabled}
            onChange={(checked) => {
              onFieldChange('AllergenEnabled', checked ? 'YES' : 'NO');
              if (checked && !openSections.includes('allergen')) {
                onOpenSectionsChange([...openSections, 'allergen']);
              }
            }}
          />
        </span>
      ),
      children: (
        <div className="kcg-section-body">
          {combo && (
            <Button
              block
              type="primary"
              ghost
              size="small"
              icon={<MergeCellsOutlined />}
              onClick={onRollupAllergens}
              style={{ marginBottom: 10 }}
            >
              从各口味/料包自动汇总过敏源
            </Button>
          )}
          {renderField('Contains')}
          {renderField('MayContain')}
          {renderField('AllergenCustomText')}
        </div>
      ),
    },
    ...(!combo
      ? [
          {
            key: 'nutrition',
            label: (
              <span className="kcg-collapse-label" data-section-anchor="nutrition">
                <span>营养数据</span>
                {renderMissingDot(countMissingIn(['ServingsPerContainer', 'ServingSize']))}
              </span>
            ),
            children: renderNutritionBlock(null),
          },
        ]
      : []),
    {
      key: 'prop65',
      label: (
        <span className="kcg-collapse-label" data-section-anchor="prop65">
          <span>{autoProp ? 'Prop 65 警示与备注' : 'Prop 65 图片与备注'}</span>
        </span>
      ),
      extra: (
        <span onClick={(e) => e.stopPropagation()}>
          <Switch
            size="small"
            checked={prop65Enabled}
            onChange={(checked) => onFieldChange('Prop65', checked ? 'YES' : 'NO')}
          />
        </span>
      ),
      children: (
        <div className="kcg-section-body">
          {renderField('DataNote')}
          {!autoProp && (
            <Collapse
              ghost
              size="small"
              className="kcg-sub-collapse"
              items={[
                {
                  key: 'prop-coords',
                  label: '精确毫米坐标微调（也可直接在右侧拖动图片）',
                  children: (
                    <div className="kcg-grid-3">
                      {renderField('Prop65X_mm')}
                      {renderField('Prop65Y_mm')}
                      {renderField('Prop65Width_mm')}
                    </div>
                  ),
                },
              ]}
            />
          )}
        </div>
      ),
    },
  ];

  const handleJumpSection = (sectionKey) => {
    setActiveNav(sectionKey);
    const targetCollapseKey = sectionKey === 'nutrition' && combo ? 'combo' : sectionKey;
    if (!openSections.includes(targetCollapseKey)) {
      onOpenSectionsChange([...openSections, targetCollapseKey]);
    }
    requestAnimationFrame(() => {
      const anchor = editorBodyRef.current?.querySelector(`[data-section-anchor="${sectionKey}"]`);
      anchor?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    });
  };

  const handleBodyScroll = () => {
    if (scrollFrameRef.current) return;
    scrollFrameRef.current = requestAnimationFrame(() => {
      scrollFrameRef.current = null;
      const body = editorBodyRef.current;
      if (!body) return;
      const bodyTop = body.getBoundingClientRect().top;
      const anchors = Array.from(body.querySelectorAll('[data-section-anchor]'));
      let currentKey = 'basic';
      for (const el of anchors) {
        const offset = el.getBoundingClientRect().top - bodyTop;
        if (offset <= 48) {
          currentKey = el.getAttribute('data-section-anchor') || currentKey;
        }
      }
      setActiveNav((prev) => (prev === currentKey ? prev : currentKey));
    });
  };

  return (
    <section className="kcg-editor-pane" aria-label="编辑标签资料">
      {/* Clean identity header (no duplicate save buttons) */}
      <div className="kcg-editor-header">
        <div className="kcg-editor-header-left">
          <strong className="kcg-editor-sku">{row.SKU || '未编 SKU'}</strong>
          <span className="kcg-editor-name">{row.ChineseName || row.ProductName || '未命名产品'}</span>
        </div>
        <Space size={6}>
          {row.RecordStatus === 'draft' && (
            <Tag color="orange" bordered={false} style={{ margin: 0 }}>
              草稿
            </Tag>
          )}
          <Tag
            color={prodStatus === '已保存' ? 'success' : prodStatus === '有未保存修改' ? 'warning' : 'default'}
            bordered={false}
            style={{ margin: 0 }}
          >
            {prodStatus}
          </Tag>
        </Space>
      </div>

      <nav className="kcg-editor-nav" aria-label="编辑区快速跳转">
        {SECTIONS.map((s) => (
          <Button
            key={s.key}
            size="small"
            type={activeNav === s.key ? 'primary' : 'text'}
            ghost={activeNav === s.key}
            className="kcg-editor-nav-btn"
            onClick={() => handleJumpSection(s.key)}
          >
            {s.label}
          </Button>
        ))}
      </nav>

      {saveNotice && (
        <div className="kcg-editor-notice-wrap">
          <Alert
            type={saveNotice.error ? 'error' : 'success'}
            message={saveNotice.text}
            showIcon
            closable
            onClose={onDismissNotice}
            style={{ padding: '6px 12px', fontSize: 12 }}
          />
        </div>
      )}

      <div className="kcg-editor-body" ref={editorBodyRef} onScroll={handleBodyScroll}>
        <Collapse
          ghost
          activeKey={openSections}
          onChange={(keys) => onOpenSectionsChange(Array.isArray(keys) ? keys : [keys])}
          items={collapseItems}
          className="kcg-main-collapse"
        />
      </div>

      {/* GOLDEN STICKY FOOTER: Validation + Save Draft + Save Product */}
      <div className="kcg-editor-footer">
        <Tooltip
          title={
            missing.length
              ? '缺少：' + missing.map((m) => m.label).join('、') + '（点击逐项定位）'
              : '当前产品必填项均已填写'
          }
        >
          <Button
            size="small"
            type={missing.length ? 'default' : 'text'}
            className="kcg-validation-btn"
            icon={
              missing.length ? (
                <ExclamationCircleOutlined style={{ color: 'var(--kcg-warn)' }} />
              ) : (
                <CheckCircleOutlined style={{ color: 'var(--kcg-ok)' }} />
              )
            }
            onClick={() => missing.length && onFocusMissingField(true)}
          >
            {missing.length ? `缺 ${missing.length} 项必填 · 定位` : '必填已齐全'}
          </Button>
        </Tooltip>

        <Space size={8}>
          <Button
            icon={<FileTextOutlined />}
            loading={savingState === 'draft'}
            disabled={savingState !== null}
            onClick={() => onSaveProduct(true)}
          >
            保存草稿
          </Button>
          <Button
            type="primary"
            icon={<SaveOutlined />}
            loading={savingState === 'product'}
            disabled={savingState !== null}
            onClick={() => onSaveProduct(false)}
          >
            保存产品
          </Button>
        </Space>
      </div>
    </section>
  );
});
