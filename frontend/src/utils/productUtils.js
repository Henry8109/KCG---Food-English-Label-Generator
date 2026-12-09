export const LABELS = {
  SKU: 'SKU',
  ProductName: '英文品名',
  ChineseName: '中文品名',
  ChineseNameEnabled: '显示中文品名',
  NetWeight: '净含量',
  Ingredients: '配料 Ingredients',
  Manufacturer: '制造商',
  Address: '制造商地址',
  ProductionDateText: '生产日期文字',
  ShelfLife: '保质期',
  CountryOfOrigin: '原产国',
  Storage: '储存方式',
  ServingsPerContainer: '每包装份数',
  ServingSize: '每份大小',
  Prop65: '显示 Prop 65 图片',
  Prop65X_mm: 'Prop65 左边距 X（mm）',
  Prop65Y_mm: 'Prop65 上边距 Y（mm）',
  Prop65Width_mm: 'Prop65 图片宽度（mm）',
  AllergenEnabled: '显示过敏源提醒',
  Contains: 'Contains（直接含有）',
  MayContain: 'May contain（可能含有）',
  AllergenCustomText: '自定义过敏源文字',
  DataNote: '数据来源 / 备注（不印在标签上）',
};

export const NUTRIENT_LABELS = {
  Calories: '热量（千卡）',
  TotalFat_g: '总脂肪（克）',
  SaturatedFat_g: '饱和脂肪（克）',
  TransFat_g: '反式脂肪（克）',
  Cholesterol_mg: '胆固醇（毫克）',
  Sodium_mg: '钠（毫克）',
  TotalCarbohydrate_g: '总碳水化合物（克）',
  DietaryFiber_g: '膳食纤维（克）',
  TotalSugars_g: '总糖（克）',
  AddedSugars_g: '添加糖（克）',
  Protein_g: '蛋白质（克）',
  VitaminD_mcg: '维生素D（微克）',
  Calcium_mg: '钙（毫克）',
  Iron_mg: '铁（毫克）',
  Potassium_mg: '钾（毫克）',
};

export const CHINA_MAP = {
  ChinaEnergy_kJ_100g: 'Calories',
  ...Object.fromEntries(
    Object.keys(NUTRIENT_LABELS)
      .filter((k) => k !== 'Calories')
      .map((k) => ['China' + k + '_100g', k])
  ),
};

export const FIELD_LABELS = {
  ...LABELS,
  ...NUTRIENT_LABELS,
  SKU: '产品编号',
  Ingredients: '配料',
  NetWeight: '净含量（g）',
  ShelfLife: '保质期（months）',
  Contains: '直接含有的过敏源',
  MayContain: '可能含有的过敏源',
  DataNote: '数据来源及备注（不印在标签上）',
  ChinaNutritionEnabled: '中国营养自动换算',
  ChinaServingBasis: '换算依据',
  ChinaEnergy_kJ_100g: '能量（kJ / 每100g）',
  LabelMode: '标签类型',
  SinglePrintMode: '单品打印版式',
  ComboColumns: '营养表每行列数',
  ComboPrintMode: '打印版式',
  ComponentName: '子食品英文名称',
  ComponentChineseName: '子食品中文名称',
};

for (const [source, target] of Object.entries(CHINA_MAP)) {
  if (target !== 'Calories') {
    FIELD_LABELS[source] = NUTRIENT_LABELS[target] + ' / 每100g';
  }
}

export const LABEL_PRESETS = [
  { value: '100x100', label: '100 × 100 mm' },
  { value: '80x80', label: '80 × 80 mm' },
  { value: '100x50', label: '100 × 50 mm · 矮宽横标' },
  { value: '120x60', label: '120 × 60 mm · 矮宽横标' },
  { value: '120x100', label: '120 × 100 mm · 横版标准' },
  { value: '100x150', label: '100 × 150 mm' },
  { value: '100x200', label: '100 × 200 mm' },
  { value: '120x150', label: '120 × 150 mm' },
  { value: '150x100', label: '150 × 100 mm' },
  { value: 'custom', label: '自定义尺寸' },
];

export function selectionKey(row) {
  return row._savedId ? 'saved:' + row._savedId : 'draft:' + row.SKU;
}

export function orderedSelection(items, visible, keys) {
  const visibleSet = new Set(visible);
  const order = [...visible, ...items.map((_, i) => i).filter((i) => !visibleSet.has(i))];
  return order.filter((i) => keys.has(selectionKey(items[i]))).map((i) => items[i]);
}

export function searchProducts(items, query) {
  const clean = (value) =>
    String(value ?? '')
      .normalize('NFKC')
      .trim()
      .replace(/^"(.*)"$/, '$1')
      .replace(/\s+/g, ' ')
      .toLowerCase();
  const headings = new Set([
    'sku',
    'productname',
    'chinesename',
    '产品编号',
    '英文品名',
    '中文品名',
    '品名',
    '商品名称',
    '产品名称',
  ]);
  const rows = String(query || '')
    .split(/\r\n|\n|\r/)
    .map((line) => line.split('\t').map(clean).filter(Boolean))
    .filter((cells) => cells.length && !cells.every((cell) => headings.has(cell.split('/')[0].trim())));
  if (!rows.length) return { indices: items.map((_, i) => i), matched: 0, total: 0, missing: [] };
  const indexed = items.map((p, i) => ({
    i,
    sku: clean(p.SKU),
    names: [clean(p.ProductName), clean(p.ChineseName)],
  }));
  const indices = [];
  const seen = new Set();
  const missing = [];
  let matched = 0;
  for (const cells of rows) {
    let hits = indexed.filter((p) => p.sku && cells.includes(p.sku));
    if (!hits.length) hits = indexed.filter((p) => p.names.some((name) => name && cells.includes(name)));
    if (!hits.length) {
      hits = indexed.filter((p) => cells.every((cell) => [p.sku, ...p.names].some((value) => value.includes(cell))));
    }
    if (hits.length) {
      matched++;
      for (const p of hits) {
        if (!seen.has(p.i)) {
          seen.add(p.i);
          indices.push(p.i);
        }
      }
    } else {
      missing.push(cells.join(' / '));
    }
  }
  return { indices, matched, total: rows.length, missing };
}

export function editorValue(key, value) {
  if (value == null || value === '') return '';
  if (NUTRIENT_LABELS[key]) {
    const n = Number(value);
    if (!Number.isFinite(n)) return String(value);
    const scale = key === 'Calories' ? 1 : 10;
    const rounded = Math.floor(n * scale + 0.500000001) / scale;
    return rounded === 0 ? '0' : rounded.toFixed(key === 'Calories' ? 0 : 1);
  }
  if (key === 'NetWeight') return String(value).replace(/\s*g$/i, '');
  if (key === 'ShelfLife') return String(value).replace(/\s*months?$/i, '');
  return String(value);
}

export function isCombo(row) {
  return row?.LabelMode === 'combo';
}

export function readablePrint(row) {
  return isCombo(row) && row?.ComboPrintMode === 'readable';
}

export function aggregatePrint(row) {
  return isCombo(row) && row?.ComboPrintMode === 'aggregate';
}

export function singleVectorPrint(row) {
  return !isCombo(row) && ['tabular', 'dual_column'].includes(row?.SinglePrintMode);
}

export function vectorProp65Print(row) {
  return readablePrint(row) || aggregatePrint(row) || singleVectorPrint(row);
}

export function fieldTitle(key, row) {
  const name =
    key === 'Prop65' && vectorProp65Print(row)
      ? '显示 Prop 65 警示'
      : key.endsWith('_DV')
      ? (NUTRIENT_LABELS[key.slice(0, -3)] || key).split('（')[0] + ' %DV 手动覆盖'
      : FIELD_LABELS[key] || key;
  return `${name} / ${key}`;
}

export function componentRows(row) {
  try {
    const list = typeof row?.Components === 'string' ? JSON.parse(row.Components || '[]') : row?.Components;
    return Array.isArray(list) ? list : [];
  } catch {
    return [];
  }
}

export function componentField(id, key) {
  return `Components.${id}.${key}`;
}

export function splitField(name) {
  const match = String(name || '').match(/^Components\.([^.]+)\.(.+)$/);
  return match ? { id: match[1], key: match[2] } : { id: null, key: String(name || '') };
}

export function getActiveComponent(row, selectedComponentId) {
  const list = componentRows(row);
  if (!list.length) return null;
  return list.find((c) => c.id === selectedComponentId) || list[0];
}

export function fieldRecord(name, row) {
  const { id } = splitField(name);
  return id ? componentRows(row).find((c) => c.id === id) : row;
}

export function newComponent(schema, source = {}, number = 1) {
  const keys = [
    'NetWeight',
    'ServingsPerContainer',
    'ServingSize',
    'Contains',
    'MayContain',
    ...Object.keys(NUTRIENT_LABELS),
    ...Object.keys(CHINA_MAP),
    'ChinaNutritionEnabled',
    'ChinaServingBasis',
    ...(schema?.fields || []).filter((k) => k.endsWith('_DV')),
  ];
  const item = Object.fromEntries(keys.map((key) => [key, source[key] ?? '']));
  const styleKeys = new Set([
    'Ingredients',
    'Contains',
    'MayContain',
    'NutritionTitle',
    'DailyValueHeader',
    'NutritionFootnote',
    'ServingsPerContainer',
    'ServingSize',
    ...Object.keys(NUTRIENT_LABELS),
  ]);
  let initialStyles = {};
  try {
    const sourceStyles =
      typeof source.TextStyles === 'string' ? JSON.parse(source.TextStyles || '{}') : source.TextStyles || {};
    initialStyles = Object.fromEntries(Object.entries(sourceStyles).filter(([key]) => styleKeys.has(key)));
  } catch {}
  return {
    ...item,
    id: crypto.randomUUID(),
    ComponentName: `Component ${number}`,
    ComponentChineseName: '',
    Ingredients: source.Ingredients || '',
    Contains: source.Contains || '',
    MayContain: source.MayContain || '',
    ServingsPerContainer: source.ServingsPerContainer || '1',
    ServingSize: source.ServingSize || source.NetWeight || '',
    ChinaNutritionEnabled: source.ChinaNutritionEnabled || 'NO',
    ChinaServingBasis: source.ChinaServingBasis || 'package',
    TextStyles: JSON.stringify(initialStyles),
  };
}

export function createEmptyProduct(schema, sku) {
  const p = Object.fromEntries((schema?.fields || []).map((k) => [k, '']));
  p.SKU = sku;
  p.ProductionDateText = 'See package';
  p.ChineseNameEnabled = 'YES';
  p.Prop65 = 'YES';
  p.IsDemo = 'NO';
  p.LabelMode = 'single';
  p.SinglePrintMode = 'standard';
  p.ComboColumns = 'auto';
  p.ComboPrintMode = 'panels';
  Object.assign(p, schema?.placementDefaults || {});
  return p;
}

export function dimensions(row) {
  return {
    w: Number(row?.LabelWidth_mm) || 100,
    h: Number(row?.LabelHeight_mm) || 100,
  };
}

export function defaultPlacement(row, schema) {
  const dim = dimensions(row);
  const side = Math.min(dim.w, dim.h);
  const aspect = schema?.prop65Aspect || 0.4;
  if (isCombo(row)) {
    const w = side * 0.22;
    return {
      x: side * 0.04 + (dim.w - side) / 2,
      y: dim.h - side * 0.04 - w * aspect,
      w,
    };
  }
  const defaults = schema?.placementDefaults || { Prop65X_mm: 5, Prop65Y_mm: 82, Prop65Width_mm: 30 };
  return {
    x: (defaults.Prop65X_mm * side) / 100 + (dim.w - side) / 2,
    y: (defaults.Prop65Y_mm * side) / 100 + (dim.h - side) / 2,
    w: (defaults.Prop65Width_mm * side) / 100,
  };
}

export function placement(row, schema) {
  const defaults = defaultPlacement(row, schema);
  const read = (key, fallback) => (row?.[key] === '' || row?.[key] == null ? fallback : Number(row[key]));
  return {
    x: read('Prop65X_mm', defaults.x),
    y: read('Prop65Y_mm', defaults.y),
    w: read('Prop65Width_mm', defaults.w),
  };
}

export function clamped(value, min, max) {
  return Math.min(Math.max(Math.round(value * 100) / 100, min), Math.floor(max * 100) / 100);
}

export function styleKey(name) {
  const { id, key } = splitField(name);
  const style =
    key === 'NetWeight' ? (id ? 'ComponentName' : 'ProductName') : key.endsWith('_DV') ? key.slice(0, -3) : key;
  return id ? componentField(id, style) : style;
}

export function getStyles(row, targetName) {
  try {
    const rec = fieldRecord(targetName, row);
    const value = rec?.TextStyles || '{}';
    return typeof value === 'string' ? JSON.parse(value) : value;
  } catch {
    return {};
  }
}

export function signature(row, schema) {
  if (!schema || !row) return '';
  return JSON.stringify(schema.fields.map((k) => row[k] ?? ''));
}

export function savedStatus(row, schema, savedSignatures) {
  if (!row?._savedId) return '尚未保存';
  return savedSignatures.get(row._savedId) === signature(row, schema) ? '已保存' : '有未保存修改';
}

export function parseWeightUnit(raw) {
  const m = String(raw ?? '')
    .trim()
    .match(/^(\d+(?:\.\d+)?)\s*(g|克|ml|毫升)?$/i);
  if (!m) return null;
  const val = Number(m[1]);
  if (!Number.isFinite(val)) return null;
  const u = (m[2] || 'g').toLowerCase();
  return { val, unit: u === 'ml' || u === '毫升' ? 'mL' : 'g' };
}

export function getComboSummary(row) {
  if (!row || !isCombo(row)) return null;
  const list = componentRows(row);
  let total = 0;
  let unit = 'g';
  let parsedCount = 0;
  for (const c of list) {
    const w = parseWeightUnit(c.NetWeight);
    if (w) {
      total += w.val;
      unit = w.unit;
      parsedCount++;
    }
  }
  const fmt = (n) => (Number.isInteger(n) ? String(n) : String(Number(n.toFixed(1))));
  const mainText = parsedCount
    ? `当前共 ${list.length} 个口味/料包，净重合计 ${fmt(total)}${unit}`
    : `当前共 ${list.length} 个口味/料包`;
  const parentW = parseWeightUnit(row.NetWeight);
  const warnText =
    parsedCount && parentW && Math.abs(total - parentW.val) > 0.05
      ? `与产品总净含量 ${fmt(parentW.val)}${parentW.unit} 不一致，请核对`
      : '';
  return { mainText, warnText, count: list.length };
}

export function missingRequiredFields(row, selectedComponentId) {
  if (!row) return [];
  const missing = [];
  const check = (record, name, label) => {
    const value = String(record?.[name] ?? '').trim();
    if (!value) missing.push({ name, label });
  };
  const autoPackageServing = (record) =>
    record?.ChinaNutritionEnabled === 'YES' &&
    (record.ChinaServingBasis || 'package') === 'package' &&
    Boolean(String(record.NetWeight ?? '').trim());
  check(row, 'SKU', '产品编号');
  check(row, 'ProductName', '英文品名');
  check(row, 'NetWeight', '净含量');
  if (isCombo(row)) {
    const comp = getActiveComponent(row, selectedComponentId);
    if (comp) {
      check(comp, 'ComponentName', '子食品英文名称');
      check(comp, 'Ingredients', '子食品配料');
      if (!autoPackageServing(comp)) {
        check(comp, 'ServingsPerContainer', '每包装份数');
        check(comp, 'ServingSize', '每份大小');
      }
    }
  } else {
    check(row, 'Ingredients', '配料');
    if (!autoPackageServing(row)) {
      check(row, 'ServingsPerContainer', '每包装份数');
      check(row, 'ServingSize', '每份大小');
    }
  }
  check(row, 'Manufacturer', '制造商');
  check(row, 'Address', '制造商地址');
  check(row, 'ShelfLife', '保质期');
  check(row, 'CountryOfOrigin', '原产国');
  check(row, 'Storage', '储存方式');
  return missing;
}

export function missingFieldInputNames(row, selectedComponentId) {
  const missing = missingRequiredFields(row, selectedComponentId);
  const comp = isCombo(row) ? getActiveComponent(row, selectedComponentId) : null;
  return missing.map((m) =>
    comp && ['ComponentName', 'Ingredients', 'ServingsPerContainer', 'ServingSize'].includes(m.name)
      ? componentField(comp.id, m.name)
      : m.name
  );
}

export function previewPageSources(result) {
  const pages = Array.isArray(result?.pages)
    ? result.pages.filter((page) => typeof page === 'string' && page.trim())
    : [];
  return pages.length ? pages : typeof result?.svg === 'string' && result.svg.trim() ? [result.svg] : [];
}

export function formatDiskBytes(value) {
  let bytes = Math.max(0, Number(value) || 0);
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  let unit = 0;
  while (bytes >= 1024 && unit < units.length - 1) {
    bytes /= 1024;
    unit++;
  }
  return (unit ? bytes.toFixed(bytes < 10 ? 2 : 1) : String(Math.ceil(bytes))) + ' ' + units[unit];
}

export function rotateDataUrl(dataUrl, degrees = 90) {
  const deg = ((Number(degrees) || 0) % 360 + 360) % 360;
  if (deg === 0) return Promise.resolve(dataUrl);
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => {
      const canvas = document.createElement('canvas');
      const swap = deg === 90 || deg === 270;
      canvas.width = swap ? img.height : img.width;
      canvas.height = swap ? img.width : img.height;
      const ctx = canvas.getContext('2d');
      ctx.translate(canvas.width / 2, canvas.height / 2);
      ctx.rotate((deg * Math.PI) / 180);
      ctx.drawImage(img, -img.width / 2, -img.height / 2);
      resolve(canvas.toDataURL('image/jpeg', 0.92));
    };
    img.onerror = () => reject(Error('图片旋转失败'));
    img.src = dataUrl;
  });
}

export function rotateDataUrl90(dataUrl) {
  return rotateDataUrl(dataUrl, 90);
}

export function buildStyleTargetOptions(row, schema) {
  if (!row || !schema) return [];
  const common = [
    'ProductName',
    'ChineseName',
    'Contains',
    'MayContain',
    'AllergenCustomText',
    'Manufacturer',
    'Address',
    'ProductionDateText',
    'ShelfLife',
    'CountryOfOrigin',
    'Storage',
  ];
  const nutrition = [
    'NutritionTitle',
    'ServingsPerContainer',
    'ServingSize',
    'Calories',
    'DailyValueHeader',
    ...schema.nutrients.map((n) => n[0]).filter((k) => k !== 'Calories'),
    'NutritionFootnote',
  ];
  const extra = {
    ProductName: '英文品名与净含量',
    ComponentName: '子食品名称与净含量',
    ComponentChineseName: '子食品中文名称',
    NutritionTitle: 'Nutrition Facts 标题',
    DailyValueHeader: '% Daily Value 标题',
    NutritionFootnote: '营养栏脚注',
  };
  const labelOf = (key) =>
    extra[key] || FIELD_LABELS[key] || schema.nutrients.find((n) => n[0] === key)?.[1] || key;

  const baseKeys = isCombo(row)
    ? common
    : [...common.slice(0, 2), 'Ingredients', ...common.slice(2), ...nutrition];

  if (!isCombo(row)) {
    return baseKeys.map((key) => ({ value: key, label: labelOf(key) }));
  }

  const groups = [
    {
      label: '通用标签文字',
      options: baseKeys.map((key) => ({ value: key, label: labelOf(key) })),
    },
  ];
  for (const comp of componentRows(row)) {
    groups.push({
      label: comp.ComponentChineseName || comp.ComponentName || '未命名子食品',
      options: ['ComponentName', 'ComponentChineseName', 'Ingredients', ...nutrition].map((key) => ({
        value: `Components.${comp.id}.${key}`,
        label: labelOf(key),
      })),
    });
  }
  return groups;
}
