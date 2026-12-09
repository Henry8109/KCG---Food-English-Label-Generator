"""Local packaging photo OCR (RapidOCR + onnxruntime CPU) and coordinate table parser."""
import base64
from io import BytesIO
import re
import threading

from schema import InputError
from cn_en_glossary import translate_field, detect_allergens_from_text

TRANSLATION_FIELD_LABELS = {
    'ProductName': '英文品名',
    'Ingredients': '配料表',
    'ShelfLife': '保质期',
    'Storage': '储存条件',
    'CountryOfOrigin': '原产国',
    'Manufacturer': '制造商',
    'Address': '制造商地址',
    'Contains': '直接含有的过敏源',
}

_ENGINE = None
_ENGINE_LOCK = threading.Lock()
_ENGINE_ERROR = None

LOW_CONFIDENCE_THRESHOLD = 0.80

NUTRIENT_PATTERNS = [
    ('ChinaEnergy_kJ_100g', '能量', re.compile(r'能量|热量|energy', re.I), 'kJ'),
    ('ChinaProtein_g_100g', '蛋白质', re.compile(r'蛋[白百]质?|蛋白|protein', re.I), 'g'),
    ('ChinaSaturatedFat_g_100g', '饱和脂肪', re.compile(r'饱和脂肪(?:酸)?|saturated\s*fat', re.I), 'g'),
    ('ChinaTransFat_g_100g', '反式脂肪', re.compile(r'反式脂肪(?:酸)?|trans\s*fat', re.I), 'g'),
    ('ChinaTotalFat_g_100g', '脂肪', re.compile(r'(?:总)?脂肪|total\s*fat|\bfat\b', re.I), 'g'),
    ('ChinaCholesterol_mg_100g', '胆固醇', re.compile(r'胆固醇|cholesterol', re.I), 'mg'),
    ('ChinaTotalCarbohydrate_g_100g', '碳水化合物', re.compile(r'(?:总)?碳水化合物|carbohydrate', re.I), 'g'),
    ('ChinaDietaryFiber_g_100g', '膳食纤维', re.compile(r'膳食纤维|[膳脂岩]?食纤[维缘]?|dietary\s*fiber', re.I), 'g'),
    ('ChinaAddedSugars_g_100g', '添加糖', re.compile(r'添加糖|added\s*sugars?', re.I), 'g'),
    ('ChinaTotalSugars_g_100g', '糖', re.compile(r'(?:总)?糖|sugars?', re.I), 'g'),
    ('ChinaSodium_mg_100g', '钠', re.compile(r'钠|sodium', re.I), 'mg'),
    ('ChinaCalcium_mg_100g', '钙', re.compile(r'钙|calcium', re.I), 'mg'),
    ('ChinaIron_mg_100g', '铁', re.compile(r'铁|iron', re.I), 'mg'),
    ('ChinaPotassium_mg_100g', '钾', re.compile(r'钾|potassium', re.I), 'mg'),
    ('ChinaVitaminD_mcg_100g', '维生素D', re.compile(r'维生素\s*D|vitamin\s*d', re.I), 'mcg'),
]

NUTRIENT_FIELD_KEYS = {item[0] for item in NUTRIENT_PATTERNS}

VALID_TARGET_SECTIONS = ('all', 'nutrition', 'ingredients', 'basic')

ORIENT_KEYWORD_RE = re.compile(
    r'配料|营养成分表|能量|蛋白质|脂肪|碳水|保质期|生产商|制造商|净含量|地址|Nutrition\s*Facts',
    re.I
)

CORE_NUTRIENT_KEYS = [
    'ChinaEnergy_kJ_100g',
    'ChinaProtein_g_100g',
    'ChinaTotalFat_g_100g',
    'ChinaTotalCarbohydrate_g_100g',
    'ChinaSodium_mg_100g',
]

SECTION_STOP_RE = re.compile(
    r'^(?:配料(?:表)?|成分(?:表)?|净含量|净重|规格|保质期|生产日期|贮存|储存|保存|'
    r'制造商|生产商|生产企业|委托商|受委托商|受托方|地址|生产地址|制造商地址|厂址|产地|原产(?:地|国)|'
    r'致敏原|致敏物质|过敏原|过敏源|营养成分表|营养素参考值|食用方法|冲调方法|产品标准|食品生产许可证|许可证编号|'
    r'执行标准|电子邮箱|邮箱|公司网址|网址|电话|服务热线|条形码|注意事项|温馨提示)\s*[:：]?'
)

STOP_FIELD_RE = re.compile(
    r'(?:生产日期|保质期|产品标准(?:号|代号)?|执行标准|致敏原(?:信息)?|致敏物质|过敏原|过敏源|'
    r'电子邮箱|邮箱|公司网址|网址|电话|服务热线|客服热线|生产地址|制造商地址|地址|厂址|'
    r'生产商|制造商|生产企业|委托商|受委托商|受托方|原产地|原产国|产地|净含量|净重|规格|'
    r'产品名称|食品名称|品名|配料(?:表)?|成分(?:表)?|贮存条件|储存条件|储存方式|保存方式|保存条件|贮藏条件|'
    r'食用方法|冲调方法|营养成分表|营养素参考值|食品生产许可证(?:编号)?|许可证编号|条形码|'
    r'反式脂肪酸不应超过|过多摄入)\s*[:：]?'
)

INGREDIENT_STOP_RE = re.compile(
    r'(?:营养成分表|营养素参考值|能量|致敏原|致敏物质|过敏原|过敏源|产品标准(?:号|代号)?|执行标准|'
    r'生产日期|保质期|净含量|净重|贮存|储存|保存条件|保存方式|生产商|制造商|食用方法|冲调方法|'
    r'食品生产许可证|许可证编号|反式脂肪酸不应超过|过多摄入|电子邮箱|公司网址|服务热线|电话)'
)

NUTRITION_ANCHOR_RE = re.compile(
    r'营养成分表|nutrition\s*facts|营养素参考值|nrv\s*%|'
    r'每\s*100\s*(?:g|克|mL|ml|rnL|rnl|毫升)|'
    r'每\s*(?:份|袋|包|瓶|支|盒|罐)\s*(?:[（(\[]\s*\d+(?:\.\d+)?\s*(?:g|克|mL|ml|rnL|rnl|毫升)\s*[)）\]])?|'
    r'(?:^|\s)项目(?:\s|$|[/|｜:：])',
    re.I
)

NUTRITION_LEFT_HEADER_RE = re.compile(r'(?:^|\s)项目(?:\s|$|[/|｜:：])', re.I)
NUTRITION_VAL_HEADER_RE = re.compile(
    r'每\s*100\s*(?:g|克|mL|ml|rnL|rnl|毫升)|'
    r'每\s*(?:份|袋|包|瓶|支|盒|罐)|'
    r'(?<!\d)100\s*(?:g|克|mL|ml|rnL|rnl|毫升)(?![A-Za-z])',
    re.I
)
NUTRITION_NRV_HEADER_RE = re.compile(r'nrv\s*%|营养素参考值', re.I)

NON_NUTRIENT_ROW_RE = re.compile(
    r'^\s*(?:配料(?:表)?|成分(?:表)?|致敏原|致敏物质|过敏原|过敏源|'
    r'注意事项|温馨提示|贮存|储存|保存|生产商|制造商|生产企业|委托商|地址|厂址|产地|原产|'
    r'保质期|生产日期|净含量|净重|食用方法|冲调方法)\s*[:：]|'
    r'反式脂肪酸不应超过|过多摄入|每日推荐量|营养素参考值\s*(?:是|为|指)',
    re.I
)


def _truncate_at_stop(text, stop_re=STOP_FIELD_RE):
    cleaned = str(text or '').strip()
    if not cleaned:
        return ''
    m = stop_re.search(cleaned)
    if m:
        cleaned = cleaned[:m.start()]
    return cleaned.strip(' :：;；,，。')


def _import_rapidocr():
    try:
        from rapidocr import RapidOCR
        return RapidOCR
    except ImportError:
        from rapidocr_onnxruntime import RapidOCR
        return RapidOCR


def ocr_status():
    """Check whether RapidOCR + onnxruntime is importable without loading weights."""
    try:
        _import_rapidocr()
        import onnxruntime  # noqa: F401
        return {
            'available': True,
            'engine': 'rapidocr',
            'message': '本地 OCR 引擎已就绪（RapidOCR + ONNX Runtime CPU）',
        }
    except Exception as exc:
        return {
            'available': False,
            'engine': 'rapidocr',
            'message': f'本地 OCR 引擎未安装：{exc}',
        }


def _get_engine():
    global _ENGINE, _ENGINE_ERROR
    if _ENGINE is not None:
        return _ENGINE
    with _ENGINE_LOCK:
        if _ENGINE is not None:
            return _ENGINE
        try:
            RapidOCR = _import_rapidocr()
            _ENGINE = RapidOCR()
            _ENGINE_ERROR = None
            return _ENGINE
        except Exception as exc:
            _ENGINE_ERROR = str(exc)
            raise InputError(f'无法初始化本地 OCR 引擎：{exc}') from exc


def _decode_data_url(data_url):
    if not isinstance(data_url, str) or not data_url.strip():
        raise InputError('图片数据为空')
    raw = data_url.strip()
    if ',' in raw and raw.lower().startswith('data:'):
        raw = raw.split(',', 1)[1]
    try:
        img_bytes = base64.b64decode(raw, validate=False)
    except Exception as exc:
        raise InputError('图片 Base64 解码失败') from exc
    if not img_bytes:
        raise InputError('图片内容为空')
    try:
        from PIL import Image, ImageOps
        image = Image.open(BytesIO(img_bytes))
        image = ImageOps.exif_transpose(image).convert('RGB')
        return image
    except Exception as exc:
        raise InputError(f'无法读取图片：{exc}') from exc


def _normalize_box(box):
    if box is None:
        return []
    pts = []
    for pt in box:
        pts.append([round(float(pt[0]), 1), round(float(pt[1]), 1)])
    return pts


def _run_ocr_on_image(image):
    import numpy as np
    engine = _get_engine()
    arr = np.array(image)
    output = engine(arr)
    lines = []
    if output is None:
        return lines
    # RapidOCR v2/v3 returns RapidOCROutput with .boxes, .txts, .scores
    if hasattr(output, 'boxes') and hasattr(output, 'txts'):
        boxes = output.boxes if output.boxes is not None else []
        txts = output.txts if output.txts is not None else []
        scores = output.scores if output.scores is not None else [1.0] * len(txts)
        for box, txt, score in zip(boxes, txts, scores):
            text = str(txt or '').strip()
            if text:
                lines.append({
                    'text': text,
                    'score': round(float(score), 4),
                    'box': _normalize_box(box),
                })
        return lines
    # Legacy rapidocr_onnxruntime returns ([(box, txt, score), ...], elapse)
    items = output[0] if isinstance(output, tuple) else output
    if items:
        for item in items:
            if len(item) >= 3:
                box, txt, score = item[0], item[1], item[2]
                text = str(txt or '').strip()
                if text:
                    lines.append({
                        'text': text,
                        'score': round(float(score), 4),
                        'box': _normalize_box(box),
                    })
    return lines


def _box_metrics(box):
    if not box or len(box) < 4:
        return 0.0, 0.0, 0.0, 0.0, 0.0, 0.0
    xs = [float(p[0]) for p in box]
    ys = [float(p[1]) for p in box]
    x0, x1 = min(xs), max(xs)
    y0, y1 = min(ys), max(ys)
    return x0, y0, x1, y1, (x0 + x1) / 2.0, (y0 + y1) / 2.0


def _merge_boxes(boxes):
    valid = [b for b in boxes if b and len(b) >= 4]
    if not valid:
        return []
    xs = [float(p[0]) for b in valid for p in b]
    ys = [float(p[1]) for b in valid for p in b]
    x0, x1 = round(min(xs), 1), round(max(xs), 1)
    y0, y1 = round(min(ys), 1), round(max(ys), 1)
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def _cluster_rows(lines):
    if not lines:
        return []
    heights = []
    enriched = []
    for idx, line in enumerate(lines):
        x0, y0, x1, y1, xc, yc = _box_metrics(line.get('box'))
        h = max(y1 - y0, 1.0)
        heights.append(h)
        enriched.append({**line, '_idx': idx, '_x0': x0, '_y0': y0, '_x1': x1, '_y1': y1, '_xc': xc, '_yc': yc, '_h': h})
    heights_sorted = sorted(heights)
    median_h = heights_sorted[len(heights_sorted) // 2]
    y_thresh = max(median_h * 0.55, 8.0)

    enriched.sort(key=lambda item: (item['_yc'], item['_x0']))
    rows = []
    for item in enriched:
        placed = False
        for row in rows:
            row_yc = sum(c['_yc'] for c in row) / len(row)
            if abs(item['_yc'] - row_yc) <= y_thresh:
                row.append(item)
                placed = True
                break
        if not placed:
            rows.append([item])
    for row in rows:
        row.sort(key=lambda item: item['_x0'])
    rows.sort(key=lambda row: sum(c['_yc'] for c in row) / len(row))
    return rows


def _make_field(value, raw, score, image_id=None, box=None, reason='', explicit_zero=False):
    if value is None:
        return {
            'value': None,
            'raw': raw or '',
            'score': round(float(score or 0.0), 4),
            'status': 'missing',
            'reason': reason or '照片未识别到，请人工核对（勿直接按 0 处理）',
            **({'imageId': image_id} if image_id else {}),
            **({'box': box} if box else {}),
        }
    status = 'ok'
    final_reason = reason
    if float(score) < LOW_CONFIDENCE_THRESHOLD:
        status = 'review'
        final_reason = final_reason or f'识别置信度较低（{int(round(float(score) * 100))}%），请核对原图'
    elif final_reason:
        status = 'review'
    result = {
        'value': str(value),
        'raw': str(raw if raw is not None else value),
        'score': round(float(score), 4),
        'status': status,
    }
    if final_reason:
        result['reason'] = final_reason
    if explicit_zero:
        result['explicitZero'] = True
    if image_id:
        result['imageId'] = image_id
    if box:
        result['box'] = box
    return result


def _extract_after_label(text, pattern):
    match = pattern.search(text)
    if not match:
        return None
    rest = text[match.end():].lstrip(' :：、.-')
    return rest.strip()


def _parse_packaging_fields(ocr_images):
    fields = {}
    label_specs = [
        ('ChineseName', re.compile(r'(?:产品名称|食品名称|品名)\s*[:：]?')),
        ('NetWeight', re.compile(r'(?:净含量|净重|规格)\s*[:：]?')),
        ('ShelfLife', re.compile(r'保质期\s*[:：]?')),
        ('Storage', re.compile(r'(?:贮存条件|储存条件|储存方式|保存条件|保存方式|贮藏条件)\s*[:：]?')),
        ('Manufacturer', re.compile(r'(?:制造商|生产商|生产企业|委托商|受托方)\s*[:：]?')),
        ('Address', re.compile(r'(?:生产地址|制造商地址|厂址|地址)\s*[:：]?')),
        ('CountryOfOrigin', re.compile(r'(?:原产国|原产地|产地)\s*[:：]?')),
        ('Contains', re.compile(r'(?:致敏物质|过敏原|过敏源)\s*[:：]?')),
    ]

    for img in ocr_images:
        image_id = img['id']
        rows = _cluster_rows(img.get('lines', []))
        row_texts = [' '.join(c['text'] for c in row).strip() for row in rows]

        for r_idx, row in enumerate(rows):
            full_text = row_texts[r_idx]
            avg_score = sum(c['score'] for c in row) / len(row)
            merged_box = _merge_boxes([c['box'] for c in row])

            # Multi-line Ingredients extraction
            if 'Ingredients' not in fields:
                ing_match = re.search(r'(?:配料表|配料|成分表|成分)\s*[:：]?', full_text)
                if ing_match:
                    first_rest = full_text[ing_match.end():].lstrip(' :：').strip()
                    hit_stop_on_first = bool(INGREDIENT_STOP_RE.search(first_rest))
                    first_clean = _truncate_at_stop(first_rest, INGREDIENT_STOP_RE)
                    parts = [first_clean] if first_clean else []
                    used_boxes = [merged_box]
                    scores = [avg_score]
                    prev_y1 = max(c['_y1'] for c in row)
                    median_h = max(sum(c['_h'] for c in row) / len(row), 10.0)
                    if not hit_stop_on_first:
                        for nxt in range(r_idx + 1, min(r_idx + 8, len(rows))):
                            nxt_text = row_texts[nxt]
                            if not nxt_text or SECTION_STOP_RE.match(nxt_text):
                                break
                            nxt_y0 = min(c['_y0'] for c in rows[nxt])
                            if nxt_y0 - prev_y1 > median_h * 2.2:
                                break
                            stop_m = INGREDIENT_STOP_RE.search(nxt_text)
                            if stop_m:
                                prefix = nxt_text[:stop_m.start()].strip(' :：;；,，。')
                                if prefix:
                                    parts.append(prefix)
                                    used_boxes.append(_merge_boxes([c['box'] for c in rows[nxt]]))
                                    scores.append(sum(c['score'] for c in rows[nxt]) / len(rows[nxt]))
                                break
                            parts.append(nxt_text)
                            used_boxes.append(_merge_boxes([c['box'] for c in rows[nxt]]))
                            scores.append(sum(c['score'] for c in rows[nxt]) / len(rows[nxt]))
                            prev_y1 = max(c['_y1'] for c in rows[nxt])
                    raw_ing = ''.join(p for p in parts if p).strip()
                    if raw_ing:
                        fields['Ingredients'] = _make_field(
                            raw_ing, raw_ing, min(scores), image_id, _merge_boxes(used_boxes)
                        )
                    continue

            # Single-line / next-cell keyword fields (truncate at adjacent field stop keywords)
            for key, pattern in label_specs:
                if key in fields:
                    continue
                extracted = _extract_after_label(full_text, pattern)
                if extracted is None:
                    continue
                val = _truncate_at_stop(extracted)
                if val:
                    if key == 'NetWeight':
                        m = re.search(r'(\d+(?:\.\d+)?)\s*(g|克|ml|mL|毫升)', val, re.I)
                        if m:
                            unit = 'mL' if m[2].lower() in ('ml', '毫升') else 'g'
                            val = f'{m[1]}{unit}'
                    elif key == 'ShelfLife':
                        m = re.search(r'(\d+(?:\.\d+)?\s*(?:个月|月|天|年|months?|days?|years?))', val, re.I)
                        if m:
                            val = m[1].strip()
                    fields[key] = _make_field(val, val, avg_score, image_id, merged_box)

    return fields


def _clean_nutrition_text(text):
    """Normalize common OCR confusions in nutrition values and headers."""
    s = str(text or '').strip()
    if not s:
        return ''
    s = s.replace('．', '.').replace('，', ',').replace('％', '%')
    # Common unit OCR confusions: rnL -> mL, k] / k} / k| -> kJ
    s = re.sub(r'rn\s*[lL]', 'mL', s)
    s = re.sub(r'(?<=\d)\s*k\s*[\]\}\|JjlI](?=\b|\s|$|[^a-zA-Z])', 'kJ', s, flags=re.I)
    s = re.sub(r'\bk\s*[\]\}]', 'kJ', s, flags=re.I)
    # Collapse spaces around decimal points: '14. 3 g' / '0 . 5 g' -> '14.3 g' / '0.5 g'
    s = re.sub(r'(\d)\s*\.\s*(\d)', r'\1.\2', s)
    # O/o adjacent to digits or decimal points -> 0 (2 passes for consecutive OO)
    for _ in range(2):
        s = re.sub(r'(?<=[\d.])[Oo]', '0', s)
        s = re.sub(r'[Oo](?=[\d.])', '0', s)
    # Standalone O/o immediately before a nutrition unit -> 0 (e.g. 'Og', 'O克', 'O mg')
    s = re.sub(
        r'(?<![A-Za-z0-9])[Oo](?=\s*(?:kJ|kcal|千焦|千卡|大卡|mcg|μg|ug|微克|mg|毫克|g|克)(?:\b|[^A-Za-z]|$))',
        '0', s, flags=re.I
    )
    # l/I between digits or adjacent to digits/decimal -> 1 (without touching ml/mL/kcal)
    for _ in range(2):
        s = re.sub(r'(?<=[\d.])[lI](?=[\d.])', '1', s)
        s = re.sub(
            r'(?<=[\d.])[lI](?=\s*(?:kJ|kcal|千焦|千卡|大卡|mcg|μg|ug|微克|mg|毫克|g|克)(?:\b|[^A-Za-z]|$))',
            '1', s, flags=re.I
        )
        s = re.sub(r'(?<![A-Za-z0-9])[lI](?=\d)', '1', s)
    # Collapse spaces around decimal again after O/l normalization
    s = re.sub(r'(\d)\s*\.\s*(\d)', r'\1.\2', s)
    # Collapse thousands-style digit spacing like '1 783 kJ' (avoid merging with NRV% numbers)
    s = re.sub(r'(?<!\d)(\d{1,2})\s+(\d{3})(?!\s*%)', r'\1\2', s)
    return s


def _parse_nutrition_value_cell(text, expected_unit):
    """Parse a value string like '1000 kJ', '0.Og', '1 783 k]', '14. 3 g', '18.5g 31%'."""
    cleaned = _clean_nutrition_text(text)
    if not cleaned:
        return None
    if cleaned in ('O', 'o'):
        cleaned = '0'
    # Strip NRV% tokens so '21%' or '30%' is never misread as the nutrient value
    no_pct = re.sub(r'\d+(?:\.\d+)?\s*%', ' ', cleaned).strip()
    if not no_pct:
        return None

    unit_map = {
        'kj': 'kJ', '千焦': 'kJ',
        'kcal': 'kcal', '千卡': 'kcal', '大卡': 'kcal',
        'g': 'g', '克': 'g',
        'mg': 'mg', '毫克': 'mg',
        'mcg': 'mcg', 'μg': 'mcg', 'ug': 'mcg', '微克': 'mcg',
    }
    matches = list(re.finditer(
        r'(\d+(?:\.\d+)?)\s*(kJ|kcal|千焦|千卡|大卡|mcg|μg|ug|微克|mg|毫克|g|克)?',
        no_pct, re.I
    ))
    if not matches:
        return None

    # If multiple numbers remain, prefer one whose unit matches expected_unit, else one with any explicit unit
    chosen = matches[0]
    for m in matches:
        ru = (m[2] or '').lower()
        mapped = unit_map.get(ru, '')
        if mapped == expected_unit:
            chosen = m
            break
    else:
        for m in matches:
            if m[2]:
                chosen = m
                break

    num_str = chosen[1]
    raw_unit = (chosen[2] or '').lower()
    unit = unit_map.get(raw_unit, expected_unit if raw_unit == '' else raw_unit)
    is_zero = float(num_str) == 0.0
    return {
        'num_str': '0' if is_zero else num_str,
        'unit': unit,
        'explicit_zero': is_zero,
        'ambiguous_unit': bool(raw_unit and unit != expected_unit),
    }


def _detect_basis_in_text(text, allow_bare_100=False):
    """Detect nutrition basis (per_100g, per_100ml, per_serving) from cleaned text."""
    cleaned = _clean_nutrition_text(text)
    if not cleaned:
        return None
    if re.search(r'每\s*100\s*(?:mL|ml|毫升)', cleaned, re.I):
        return ('per_100ml', '每100mL', '', 'mL')
    if re.search(r'每\s*100\s*(?:g|克)', cleaned, re.I):
        return ('per_100g', '每100g', '', 'g')
    m_unit = re.search(r'每\s*(份|袋|包|瓶|支|盒|罐|条|块|片)', cleaned)
    if m_unit:
        basis_text = f'每{m_unit[1]}'
        serving_size = ''
        unit = 'g'
        m_srv = re.search(
            r'每\s*(?:份|袋|包|瓶|支|盒|罐|条|块|片)\s*[（(\[/]?\s*(\d+(?:\.\d+)?)\s*(g|克|mL|ml|毫升)',
            cleaned, re.I
        )
        if m_srv:
            unit = 'mL' if m_srv[2].lower() in ('ml', '毫升') else 'g'
            serving_size = f'{m_srv[1]}{unit}'
        return ('per_serving', basis_text, serving_size, unit)
    if allow_bare_100 and not re.search(r'净含量|净重|规格', cleaned):
        if re.search(r'(?<!\d)100\s*(?:mL|ml|毫升)(?![A-Za-z])', cleaned, re.I):
            return ('per_100ml', '每100mL', '', 'mL')
        if re.search(r'(?<!\d)100\s*(?:g|克)(?![A-Za-z])', cleaned, re.I):
            return ('per_100g', '每100g', '', 'g')
    return None


def _expand_merged_single_char_nutrients(lines):
    """Split vertically-merged single-character nutrient cells like '钠钙' into separate row boxes."""
    out = []
    for line in lines:
        txt = str(line.get('text') or '').strip()
        compact = re.sub(r'\s+', '', txt)
        if len(compact) >= 2 and re.fullmatch(r'[钠钙铁钾糖]{2,4}', compact) and len(set(compact)) == len(compact):
            box = line.get('box')
            x0, y0, x1, y1, _, _ = _box_metrics(box)
            if y1 > y0:
                step = (y1 - y0) / len(compact)
                for idx, ch in enumerate(compact):
                    sy0 = round(y0 + idx * step, 1)
                    sy1 = round(y0 + (idx + 1) * step, 1)
                    out.append({
                        **line,
                        'text': ch,
                        'box': [[x0, sy0], [x1, sy0], [x1, sy1], [x0, sy1]],
                    })
                continue
        out.append(line)
    return out


def _enrich_nutrition_lines(lines):
    if not lines:
        return [], 20.0
    lines = _expand_merged_single_char_nutrients(lines)
    heights = []
    enriched = []
    for idx, line in enumerate(lines):
        box = line.get('box')
        x0, y0, x1, y1, xc, yc = _box_metrics(box)
        h = max(y1 - y0, 1.0)
        heights.append(h)
        box_slope = None
        if box and len(box) >= 4:
            dx = float(box[1][0]) - float(box[0][0])
            dy = float(box[1][1]) - float(box[0][1])
            if dx > max(h * 2.0, 20.0):
                s = dy / dx
                if abs(s) <= 0.35:
                    box_slope = s
        enriched.append({
            **line,
            '_idx': idx,
            '_x0': x0, '_y0': y0, '_x1': x1, '_y1': y1,
            '_xc': xc, '_yc': yc, '_h': h,
            '_box_slope': box_slope,
        })
    heights_sorted = sorted(heights)
    median_h = heights_sorted[len(heights_sorted) // 2]
    return enriched, median_h


def _find_nutrition_region(enriched, median_h):
    """Locate nutrition table anchor headers, estimate skew slope, and lock region cells."""
    anchor_cells = []
    for c in enriched:
        txt = _clean_nutrition_text(c.get('text', ''))
        if not NUTRITION_ANCHOR_RE.search(txt):
            continue
        # Ignore ingredients/notice lines unless they explicitly carry a strong table header
        if NON_NUTRIENT_ROW_RE.search(txt) and not re.search(r'营养成分表|nutrition\s*facts|营养素参考值|nrv\s*%', txt, re.I):
            continue
        anchor_cells.append(c)

    if not anchor_cells:
        return False, enriched, 0.0, []

    # Estimate table skew slope from disjoint left-vs-right column header anchors (e.g. 项目 -> 每100g / NRV%)
    slope = 0.0
    left_anchors = [
        c for c in anchor_cells
        if NUTRITION_LEFT_HEADER_RE.search(_clean_nutrition_text(c['text']))
        and not NUTRITION_VAL_HEADER_RE.search(_clean_nutrition_text(c['text']))
        and not NUTRITION_NRV_HEADER_RE.search(_clean_nutrition_text(c['text']))
    ]
    right_anchors = [
        c for c in anchor_cells
        if (NUTRITION_VAL_HEADER_RE.search(_clean_nutrition_text(c['text']))
            or NUTRITION_NRV_HEADER_RE.search(_clean_nutrition_text(c['text'])))
        and not NUTRITION_LEFT_HEADER_RE.search(_clean_nutrition_text(c['text']))
    ]
    pair_slopes = []
    for lc in left_anchors:
        for rc in right_anchors:
            if lc['_idx'] == rc['_idx']:
                continue
            # Require disjoint columns horizontally so a title row above never pairs with a full-width header below
            if rc['_x0'] < lc['_x1'] - median_h * 0.5:
                continue
            dx = rc['_xc'] - lc['_xc']
            dy = rc['_yc'] - lc['_yc']
            if dx >= max(median_h * 2.0, 40.0) and abs(dy) <= max(dx * 0.35, median_h * 2.5):
                s = dy / dx
                if abs(s) <= 0.35:
                    pair_slopes.append((dx, s))
    if pair_slopes:
        pair_slopes.sort(key=lambda item: -item[0])
        slope = pair_slopes[0][1]
    else:
        min_ay0 = min(c['_y0'] for c in anchor_cells)
        box_slopes = [
            c['_box_slope'] for c in enriched
            if c['_box_slope'] is not None and c['_yc'] >= min_ay0 - median_h
        ]
        if box_slopes:
            box_slopes.sort()
            slope = box_slopes[len(box_slopes) // 2]

    anchor_ref_x = min(c['_x0'] for c in anchor_cells)
    anchor_y0_adj = min(c['_y0'] - slope * (c['_xc'] - anchor_ref_x) for c in anchor_cells)

    # Optional horizontal bounds when multiple header anchors define a clear table width
    min_ax0 = min(c['_x0'] for c in anchor_cells)
    max_ax1 = max(c['_x1'] for c in anchor_cells)
    anchor_span = max_ax1 - min_ax0
    use_x_bounds = len(anchor_cells) >= 2 and anchor_span >= max(median_h * 4.0, 120.0)
    x_min = min_ax0 - max(anchor_span * 0.25, median_h * 3.0) if use_x_bounds else None
    x_max = max_ax1 + max(anchor_span * 0.35, median_h * 4.0) if use_x_bounds else None

    region_cells = []
    for c in enriched:
        yc_adj = c['_yc'] - slope * (c['_xc'] - anchor_ref_x)
        if yc_adj < anchor_y0_adj - median_h * 0.8:
            continue
        if use_x_bounds and (c['_x1'] < x_min or c['_x0'] > x_max):
            continue
        region_cells.append(c)

    if not region_cells:
        region_cells = list(enriched)
    return True, region_cells, slope, anchor_cells


def _cluster_rows_deskewed(cells, median_h, slope):
    if not cells:
        return []
    ref_x = min(c['_x0'] for c in cells)
    for c in cells:
        c['_yc_adj'] = c['_yc'] - slope * (c['_xc'] - ref_x)
    region_hs = sorted(c['_h'] for c in cells)
    region_med_h = region_hs[len(region_hs) // 2]
    y_thresh = max(min(median_h, region_med_h) * 0.50, 5.5)

    ordered = sorted(cells, key=lambda item: (item['_yc_adj'], item['_x0']))
    rows = []
    for item in ordered:
        placed = False
        item_is_nut = _cell_matches_any_nutrient(item.get('text', ''))
        for row in rows:
            row_yc = sum(c['_yc_adj'] for c in row) / len(row)
            if abs(item['_yc_adj'] - row_yc) <= y_thresh:
                # Never merge two distinct stacked nutrient labels in the same column into one row
                if item_is_nut and any(
                    _cell_matches_any_nutrient(c.get('text', ''))
                    and min(item['_x1'], c['_x1']) > max(item['_x0'], c['_x0'])
                    for c in row
                ):
                    continue
                row.append(item)
                placed = True
                break
        if not placed:
            rows.append([item])
    for row in rows:
        row.sort(key=lambda item: item['_x0'])
    rows.sort(key=lambda row: sum(c['_yc_adj'] for c in row) / len(row))
    return rows


def _extract_nrv_percent(text):
    cleaned = _clean_nutrition_text(text)
    m = re.search(r'(\d+(?:\.\d+)?)\s*%', cleaned)
    return f'{m[1]}%' if m else ''


def _cell_matches_any_nutrient(text):
    for _, _, pattern, _ in NUTRIENT_PATTERNS:
        if pattern.search(text):
            return True
    return False


def _parse_nutrition_table(ocr_images):
    best_basis = 'ambiguous'
    best_basis_text = ''
    best_serving_size = ''
    best_unit = 'g'
    parsed_rows = []
    parsed_row_index = {}
    nutrient_fields = {}
    warnings = []
    any_anchor_detected = False

    for img in ocr_images:
        image_id = img['id']
        raw_lines = img.get('lines', [])
        if not raw_lines:
            continue

        enriched, median_h = _enrich_nutrition_lines(raw_lines)
        is_anchored, region_cells, slope, anchor_cells = _find_nutrition_region(enriched, median_h)
        if is_anchored:
            any_anchor_detected = True

        rows = _cluster_rows_deskewed(region_cells, median_h, slope)
        if not rows:
            continue

        # Infer column X centers from header anchors (if available)
        val_col_x = None
        nrv_col_x = None
        for ac in anchor_cells:
            ac_txt = _clean_nutrition_text(ac['text'])
            if val_col_x is None and NUTRITION_VAL_HEADER_RE.search(ac_txt):
                val_col_x = ac['_xc']
            if nrv_col_x is None and NUTRITION_NRV_HEADER_RE.search(ac_txt):
                nrv_col_x = ac['_xc']

        # Detect basis from nutrition region header rows first
        for r_idx, row in enumerate(rows):
            row_text = ' '.join(c['text'] for c in row)
            is_header_row = is_anchored and (r_idx < 3 or bool(NUTRITION_ANCHOR_RE.search(_clean_nutrition_text(row_text))))
            basis_hit = _detect_basis_in_text(row_text, allow_bare_100=is_header_row)
            if basis_hit:
                best_basis, best_basis_text, srv_sz, b_unit = basis_hit
                if srv_sz:
                    best_serving_size = srv_sz
                best_unit = b_unit

        # Fallback: check full image for explicit 每100g / 每100mL / 每份 if still ambiguous
        if best_basis == 'ambiguous' and is_anchored:
            all_rows = _cluster_rows(raw_lines)
            for row in all_rows:
                row_text = ' '.join(c['text'] for c in row)
                basis_hit = _detect_basis_in_text(row_text, allow_bare_100=False)
                if basis_hit:
                    best_basis, best_basis_text, srv_sz, b_unit = basis_hit
                    if srv_sz:
                        best_serving_size = srv_sz
                    best_unit = b_unit
                    break

        # Pass 1: Strict row-based matching inside the nutrition region
        used_cell_ids = {c['_idx'] for c in anchor_cells}
        img_candidates = []

        for row in rows:
            row_text = ' '.join(c['text'] for c in row)
            matched_spec = None
            label_cell = None
            for cell in row:
                if NON_NUTRIENT_ROW_RE.search(cell['text']):
                    continue
                for field_key, cn_name, pattern, expected_unit in NUTRIENT_PATTERNS:
                    if pattern.search(cell['text']):
                        matched_spec = (field_key, cn_name, pattern, expected_unit)
                        label_cell = cell
                        break
                if matched_spec:
                    break
            if not matched_spec or label_cell is None:
                continue

            field_key, cn_name, pattern, expected_unit = matched_spec
            used_cell_ids.add(label_cell['_idx'])

            val_info = None
            val_score = sum(c['score'] for c in row) / len(row)
            val_box = _merge_boxes([c['box'] for c in row])
            nrv_text = ''

            # Prefer cells to the right of the label cell
            right_cells = [c for c in row if c['_idx'] != label_cell['_idx'] and c['_xc'] > label_cell['_xc']]
            for cell in right_cells:
                ctext = cell['text']
                pct = _extract_nrv_percent(ctext)
                if pct and not nrv_text:
                    nrv_text = pct
                    if re.fullmatch(r'\d+(?:\.\d+)?\s*%', _clean_nutrition_text(ctext)):
                        used_cell_ids.add(cell['_idx'])
                        continue
                if val_info is None:
                    parsed = _parse_nutrition_value_cell(ctext, expected_unit)
                    if parsed is not None:
                        val_info = parsed
                        val_score = cell['score']
                        val_box = cell['box']
                        used_cell_ids.add(cell['_idx'])

            # Fallback: value combined in the same OCR box as the nutrient label (e.g. '能量 1783千焦 21%')
            if val_info is None:
                remainder = pattern.sub('', label_cell['text'], count=1).strip(' :：')
                if remainder:
                    if not nrv_text:
                        nrv_text = _extract_nrv_percent(remainder)
                    parsed = _parse_nutrition_value_cell(remainder, expected_unit)
                    if parsed is not None:
                        val_info = parsed
                        val_score = label_cell['score']
                        val_box = label_cell['box']

            # Skip non-nutrient advisory/ingredients rows that have no numeric value
            if val_info is None and NON_NUTRIENT_ROW_RE.search(row_text):
                continue

            img_candidates.append({
                'field_key': field_key,
                'cn_name': cn_name,
                'expected_unit': expected_unit,
                'label_cell': label_cell,
                'row_text': row_text,
                'val_info': val_info,
                'val_score': val_score,
                'val_box': val_box,
                'nrv_text': nrv_text,
            })

        # Pass 2: Skew-tolerant nearest-Y pairing for label rows that missed their value cell
        y_pair_tol = max(median_h * 1.2, 16.0)
        for cand in img_candidates:
            if cand['val_info'] is not None:
                continue
            lcell = cand['label_cell']
            expected_unit = cand['expected_unit']
            best_match = None
            for cell in region_cells:
                if cell['_idx'] in used_cell_ids:
                    continue
                if cell['_xc'] <= lcell['_xc'] or cell['_x0'] < lcell['_x0']:
                    continue
                dy = abs(cell['_yc_adj'] - lcell['_yc_adj'])
                if dy > y_pair_tol:
                    continue
                if _cell_matches_any_nutrient(cell['text']):
                    continue
                parsed = _parse_nutrition_value_cell(cell['text'], expected_unit)
                if parsed is None:
                    continue
                col_dist = abs(cell['_xc'] - val_col_x) if val_col_x is not None else cell['_x0']
                rank = (dy, col_dist)
                if best_match is None or rank < best_match[0]:
                    best_match = (rank, cell, parsed)

            if best_match is not None:
                _, vcell, parsed = best_match
                used_cell_ids.add(vcell['_idx'])
                cand['val_info'] = parsed
                cand['val_score'] = vcell['score']
                cand['val_box'] = vcell['box']
                cand['row_text'] = f"{lcell['text']} {vcell['text']}".strip()
                if not cand['nrv_text']:
                    cand['nrv_text'] = _extract_nrv_percent(vcell['text'])

                # Also rescue a nearby unmatched NRV% cell to the right of the value cell
                if not cand['nrv_text']:
                    best_nrv = None
                    for ncell in region_cells:
                        if ncell['_idx'] in used_cell_ids:
                            continue
                        if ncell['_xc'] <= vcell['_xc']:
                            continue
                        ndy = abs(ncell['_yc_adj'] - vcell['_yc_adj'])
                        if ndy > y_pair_tol:
                            continue
                        pct = _extract_nrv_percent(ncell['text'])
                        if pct:
                            ncol_dist = abs(ncell['_xc'] - nrv_col_x) if nrv_col_x is not None else ncell['_x0']
                            nrank = (ndy, ncol_dist)
                            if best_nrv is None or nrank < best_nrv[0]:
                                best_nrv = (nrank, ncell, pct)
                    if best_nrv is not None:
                        _, ncell, pct = best_nrv
                        used_cell_ids.add(ncell['_idx'])
                        cand['nrv_text'] = pct

        # Commit candidates; never let an earlier missing entry block a later valid numeric value
        for cand in img_candidates:
            field_key = cand['field_key']
            cn_name = cand['cn_name']
            expected_unit = cand['expected_unit']
            val_info = cand['val_info']
            val_score = cand['val_score']
            val_box = cand['val_box']
            nrv_text = cand['nrv_text']
            row_text = cand['row_text']

            existing = nutrient_fields.get(field_key)
            if existing is not None:
                # Keep existing valid numeric value; only replace if existing is missing and new is valid
                if existing.get('value') is not None or val_info is None:
                    continue

            if val_info is None:
                if not is_anchored:
                    continue
                entry = _make_field(
                    None, row_text, 0.0, image_id, val_box,
                    reason='照片未识别到数值，请人工核对（勿直接按 0 处理）'
                )
                row_obj = {
                    'field': field_key, 'name': cn_name, 'value': None, 'unit': expected_unit,
                    'nrv': nrv_text, 'status': 'missing', 'imageId': image_id, 'box': val_box,
                }
            else:
                reason = ''
                if val_info['ambiguous_unit']:
                    reason = f'识别单位为 {val_info["unit"]}（预期 {expected_unit}），请核对'
                elif best_basis == 'ambiguous':
                    reason = '未识别到每100g/每100mL/每份基准，请人工确认'
                entry = _make_field(
                    val_info['num_str'], row_text, val_score, image_id, val_box,
                    reason=reason, explicit_zero=val_info['explicit_zero']
                )
                row_obj = {
                    'field': field_key, 'name': cn_name, 'value': val_info['num_str'],
                    'unit': val_info['unit'], 'nrv': nrv_text, 'explicitZero': val_info['explicit_zero'],
                    'status': entry['status'], 'score': entry['score'], 'imageId': image_id, 'box': val_box,
                }

            nutrient_fields[field_key] = entry
            if field_key in parsed_row_index:
                parsed_rows[parsed_row_index[field_key]] = row_obj
            else:
                parsed_row_index[field_key] = len(parsed_rows)
                parsed_rows.append(row_obj)

    # Mark core nutrients that were not found at all as missing (never 0)
    if parsed_rows:
        for core_key in CORE_NUTRIENT_KEYS:
            if core_key not in nutrient_fields:
                nutrient_fields[core_key] = _make_field(
                    None, '', 0.0, reason='照片未识别到，请人工核对（勿直接按 0 处理）'
                )
        if best_basis == 'ambiguous':
            warnings.append('未识别到营养成分表基准（每100g / 每100mL / 每份），请人工核对后再换算。')
        if any_anchor_detected and not any(r.get('value') is not None for r in parsed_rows):
            warnings.append('已检测到营养成分表表头，但未能识别出有效营养素数值（可能因图片倾斜、模糊或反光导致），请核对原图或重新拍摄。')
    elif any_anchor_detected:
        warnings.append('已检测到营养成分表表头，但未能解析出营养素行（可能因图片倾斜、模糊或反光导致），请核对原图或重新拍摄。')

    nutrition = {
        'basis': best_basis,
        'basisText': best_basis_text,
        'servingSize': best_serving_size,
        'unit': best_unit,
        'rows': parsed_rows,
    }
    return nutrient_fields, nutrition, warnings


def _match_existing_products(fields, existing_products):
    if not existing_products:
        return []
    cn_name = (fields.get('ChineseName') or {}).get('value') or ''
    net_weight = (fields.get('NetWeight') or {}).get('value') or ''
    if not cn_name and not net_weight:
        return []

    candidates = []
    cn_low = cn_name.strip().lower()
    nw_low = net_weight.strip().lower()
    for prod in existing_products:
        sku = str(prod.get('SKU') or '').strip()
        if not sku:
            continue
        p_cn = str(prod.get('ChineseName') or '').strip().lower()
        p_en = str(prod.get('ProductName') or '').strip().lower()
        p_nw = str(prod.get('NetWeight') or '').strip().lower()
        score = 0.0
        reasons = []
        if cn_low and p_cn:
            if cn_low == p_cn:
                score += 0.75
                reasons.append('中文品名完全一致')
            elif cn_low in p_cn or p_cn in cn_low:
                score += 0.50
                reasons.append('中文品名部分匹配')
        if nw_low and p_nw and nw_low == p_nw:
            score += 0.25
            reasons.append('净含量一致')
        if score >= 0.45:
            candidates.append({
                'sku': sku,
                'name': prod.get('ChineseName') or prod.get('ProductName') or sku,
                'score': round(min(score, 1.0), 2),
                'reason': '、'.join(reasons),
            })
    candidates.sort(key=lambda c: (-c['score'], c['sku']))
    return candidates[:5]


def _build_translations(fields, existing_products, allow_online=False):
    translations = []
    # Map (target_field, source_field_key)
    mapping = [
        ('ProductName', 'ChineseName'),
        ('Ingredients', 'Ingredients'),
        ('ShelfLife', 'ShelfLife'),
        ('Storage', 'Storage'),
        ('CountryOfOrigin', 'CountryOfOrigin'),
        ('Manufacturer', 'Manufacturer'),
        ('Address', 'Address'),
    ]
    detected_allergens = []
    ing_entry = fields.get('Ingredients')

    for target_field, src_key in mapping:
        entry = fields.get(src_key)
        if not entry or not entry.get('value'):
            continue
        source_text = entry['value']
        tr = translate_field(target_field, source_text, existing_products=existing_products, allow_online=allow_online)
        if target_field == 'Ingredients' and tr.get('allergens'):
            detected_allergens = tr['allergens']

        item = {
            'field': target_field,
            'label': TRANSLATION_FIELD_LABELS.get(target_field, target_field),
            'sourceText': source_text,
            'suggestedEn': tr['suggestedEn'],
            'source': tr['source'],
            'confidence': tr['confidence'],
            'untranslated': tr['untranslated'],
            'needsReview': tr['needsReview'],
            'imageId': entry.get('imageId'),
            'box': entry.get('box'),
        }
        if tr.get('machineTranslated'):
            item['machineTranslated'] = tr['machineTranslated']
        translations.append(item)

        usable_en = bool(tr['suggestedEn']) and '[未译:' not in tr['suggestedEn']

        # Attach suggestedEn, untranslated, and translationSource onto fields[target_field]
        if target_field == src_key:
            entry['suggestedEn'] = tr['suggestedEn']
            entry['untranslated'] = tr['untranslated']
            entry['translationSource'] = tr['source']
            if tr.get('machineTranslated'):
                entry['machineTranslated'] = tr['machineTranslated']
            if usable_en and (
                target_field in ('ShelfLife', 'CountryOfOrigin')
                or tr['source'] in ('library', 'machine')
            ):
                entry['value'] = tr['suggestedEn']
                if tr['source'] == 'machine':
                    entry['status'] = 'review'
                    entry['reason'] = entry.get('reason') or '已通过在线翻译补全，请核对'
        elif target_field == 'ProductName':
            if usable_en and tr['source'] in ('library', 'machine'):
                fields['ProductName'] = _make_field(
                    tr['suggestedEn'], source_text, tr['confidence'],
                    entry.get('imageId'), entry.get('box'),
                    reason=('已通过在线翻译补全，请核对' if tr['source'] == 'machine' else '')
                )
                fields['ProductName']['suggestedEn'] = tr['suggestedEn']
                fields['ProductName']['untranslated'] = []
                fields['ProductName']['translationSource'] = tr['source']
                if tr.get('machineTranslated'):
                    fields['ProductName']['machineTranslated'] = tr['machineTranslated']
            else:
                fields['ProductName'] = {
                    'value': '',
                    'raw': source_text,
                    'suggestedEn': tr['suggestedEn'],
                    'untranslated': tr['untranslated'],
                    'translationSource': tr['source'],
                    'score': tr['confidence'],
                    'status': 'review',
                    'reason': '请核对或填写英文品名',
                    **({'imageId': entry.get('imageId')} if entry.get('imageId') else {}),
                    **({'box': entry.get('box')} if entry.get('box') else {}),
                }

    # Auto-detected allergens from Ingredients -> suggest Contains
    if detected_allergens:
        allergen_str = ', '.join(detected_allergens)
        translations.append({
            'field': 'Contains',
            'label': TRANSLATION_FIELD_LABELS['Contains'],
            'sourceText': ing_entry['value'] if ing_entry else '',
            'suggestedEn': allergen_str,
            'source': 'glossary',
            'confidence': 0.90,
            'untranslated': [],
            'needsReview': True,
            'imageId': ing_entry.get('imageId') if ing_entry else None,
            'box': ing_entry.get('box') if ing_entry else None,
        })
        if 'Contains' not in fields:
            fields['Contains'] = {
                'value': allergen_str,
                'raw': ing_entry['value'] if ing_entry else '',
                'suggestedEn': allergen_str,
                'untranslated': [],
                'translationSource': 'glossary',
                'score': 0.90,
                'status': 'review',
                'reason': '根据配料表自动识别过敏源，请核对',
                **({'imageId': ing_entry.get('imageId')} if ing_entry and ing_entry.get('imageId') else {}),
                **({'box': ing_entry.get('box')} if ing_entry and ing_entry.get('box') else {}),
            }

    return translations


def parse_ocr_results(ocr_images, existing_products=None, allow_online=False):
    """Pure-Python parser for structured OCR image outputs (testable without RapidOCR)."""
    fields = _parse_packaging_fields(ocr_images)
    nutrient_fields, nutrition, warnings = _parse_nutrition_table(ocr_images)
    fields.update(nutrient_fields)
    candidates = _match_existing_products(fields, existing_products)
    translations = _build_translations(fields, existing_products, allow_online=allow_online)
    return {
        'engine': 'rapidocr',
        'ready': True,
        'images': ocr_images,
        'fields': fields,
        'nutrition': nutrition,
        'candidates': candidates,
        'translations': translations,
        'warnings': warnings,
    }


def _encode_jpeg_data_url(image, quality=85):
    buf = BytesIO()
    rgb = image.convert('RGB') if getattr(image, 'mode', None) != 'RGB' else image
    rgb.save(buf, format='JPEG', quality=quality)
    encoded = base64.b64encode(buf.getvalue()).decode('ascii')
    return f'data:image/jpeg;base64,{encoded}'


def _score_orientation(lines):
    if not lines:
        return 0.0, 1.0, 0, 0.0
    vertical_count = 0
    total_conf = 0.0
    texts = []
    for line in lines:
        x0, y0, x1, y1, _, _ = _box_metrics(line.get('box'))
        w = max(x1 - x0, 1.0)
        h = max(y1 - y0, 1.0)
        if h > w * 1.15:
            vertical_count += 1
        total_conf += float(line.get('score') or 0.0)
        texts.append(str(line.get('text') or ''))
    vertical_ratio = vertical_count / len(lines)
    horizontal_ratio = 1.0 - vertical_ratio
    full_text = ' '.join(texts)
    kw_matches = ORIENT_KEYWORD_RE.findall(full_text)
    keyword_score = len(set(re.sub(r'\s+', '', m).lower() for m in kw_matches))
    avg_score = total_conf / len(lines)
    total_score = keyword_score * 5.0 + horizontal_ratio * 3.0 + avg_score
    return total_score, vertical_ratio, keyword_score, avg_score


def _auto_orient_and_ocr(image, only_if_vertical=False):
    """Run OCR and auto-rotate sideways/upside-down packaging photos to upright orientation."""
    orig_lines = _run_ocr_on_image(image)
    orig_score, orig_vratio, orig_kw, _ = _score_orientation(orig_lines)
    need_rotate = (not orig_lines) or (orig_vratio >= 0.45) or (not only_if_vertical and orig_kw < 2)
    if not need_rotate:
        return image, orig_lines, 0

    best_score = orig_score
    best_kw = orig_kw
    best_vratio = orig_vratio
    best_deg = 0
    best_img = image
    best_lines = orig_lines

    for deg in (90, 270):
        cand_img = image.rotate(-deg, expand=True)
        cand_lines = _run_ocr_on_image(cand_img)
        cand_score, cand_vratio, cand_kw, _ = _score_orientation(cand_lines)
        if cand_score > best_score:
            best_score = cand_score
            best_kw = cand_kw
            best_vratio = cand_vratio
            best_deg = deg
            best_img = cand_img
            best_lines = cand_lines

    if best_kw < 2 or best_vratio >= 0.45:
        cand_img = image.rotate(-180, expand=True)
        cand_lines = _run_ocr_on_image(cand_img)
        cand_score, cand_vratio, cand_kw, _ = _score_orientation(cand_lines)
        if cand_score > best_score:
            best_score = cand_score
            best_kw = cand_kw
            best_vratio = cand_vratio
            best_deg = 180
            best_img = cand_img
            best_lines = cand_lines

    if best_deg != 0 and best_score > orig_score + 0.5:
        return best_img, best_lines, best_deg
    return image, orig_lines, 0


def _normalize_target_section(target_section):
    if target_section is None or str(target_section).strip() == '':
        return 'all'
    sec = str(target_section).strip().lower()
    if sec not in VALID_TARGET_SECTIONS:
        raise InputError(f'不支持的目标识别区域：{target_section}（可选：all / nutrition / ingredients / basic）')
    return sec


def _filter_result_by_section(result, target_section):
    section = _normalize_target_section(target_section)
    if section == 'all':
        return result
    empty_nutrition = {
        'basis': 'ambiguous',
        'basisText': '',
        'servingSize': '',
        'unit': 'g',
        'rows': [],
    }
    if section == 'nutrition':
        fields = {k: v for k, v in result['fields'].items() if k in NUTRIENT_FIELD_KEYS}
        return {
            **result,
            'fields': fields,
            'translations': [],
            'candidates': [],
        }
    if section == 'ingredients':
        fields = {k: v for k, v in result['fields'].items() if k in ('Ingredients', 'Contains')}
        translations = [t for t in result['translations'] if t.get('field') in ('Ingredients', 'Contains')]
        return {
            **result,
            'fields': fields,
            'nutrition': empty_nutrition,
            'translations': translations,
            'candidates': [],
            'warnings': [],
        }
    # section == 'basic'
    fields = {
        k: v for k, v in result['fields'].items()
        if k not in NUTRIENT_FIELD_KEYS and k != 'Ingredients'
    }
    contains_entry = fields.get('Contains')
    if contains_entry and contains_entry.get('translationSource') == 'glossary' and str(contains_entry.get('reason') or '').startswith('根据配料表自动识别'):
        fields.pop('Contains', None)
    translations = [
        t for t in result['translations']
        if t.get('field') != 'Ingredients' and not (t.get('field') == 'Contains' and 'Contains' not in fields)
    ]
    return {
        **result,
        'fields': fields,
        'nutrition': empty_nutrition,
        'translations': translations,
        'warnings': [],
    }


def _enhance_small_nutrition_region(pil_img, lines):
    """Auto-zoom and re-OCR small nutrition tables on full packaging photos for tiny-font accuracy."""
    if not lines or pil_img is None:
        return lines
    enriched, median_h = _enrich_nutrition_lines(lines)
    is_anchored, region_cells, _, anchor_cells = _find_nutrition_region(enriched, median_h)
    if not is_anchored or not anchor_cells:
        return lines

    ax0 = min(c['_x0'] for c in anchor_cells)
    ay0 = min(c['_y0'] for c in anchor_cells)
    ax1 = max(c['_x1'] for c in anchor_cells)
    span = max(ax1 - ax0, 100.0)
    # Collect cells belonging to the nutrition table column band below the header
    table_cells = [
        c for c in region_cells
        if c['_x1'] >= ax0 - span * 0.25
        and c['_x0'] <= ax1 + span * 0.25
        and c['_y1'] <= ay0 + max(span * 1.6, 260.0)
    ]
    if not table_cells:
        return lines

    tx0 = min(c['_x0'] for c in table_cells)
    ty0 = min(c['_y0'] for c in table_cells)
    tx1 = max(c['_x1'] for c in table_cells)
    ty1 = max(c['_y1'] for c in table_cells)
    tw = tx1 - tx0
    th = ty1 - ty0
    if min(tw, th) >= 350 and median_h >= 22:
        return lines

    img_w, img_h = pil_img.size
    pad_x = max(14.0, span * 0.10)
    pad_y = max(14.0, median_h * 0.9)
    px0 = max(0, int(round(tx0 - pad_x)))
    py0 = max(0, int(round(ty0 - pad_y)))
    px1 = min(img_w, int(round(tx1 + pad_x)))
    py1 = min(img_h, int(round(ty1 + pad_y)))
    cw, ch = px1 - px0, py1 - py0
    if cw < 32 or ch < 32:
        return lines

    from PIL import Image, ImageEnhance
    crop_img = pil_img.crop((px0, py0, px1, py1))
    scale = min(2.0, 1800.0 / max(cw, ch, 1))
    if scale > 1.0:
        crop_img = crop_img.resize(
            (max(1, int(round(cw * scale))), max(1, int(round(ch * scale)))),
            Image.LANCZOS,
        )
    else:
        scale = 1.0
    crop_img = ImageEnhance.Contrast(crop_img).enhance(1.2)
    crop_lines = _run_ocr_on_image(crop_img)
    if not crop_lines:
        return lines

    orig_in_box = []
    orig_outside = []
    for line in lines:
        _, _, _, _, xc, yc = _box_metrics(line.get('box'))
        if px0 <= xc <= px1 and py0 <= yc <= py1:
            orig_in_box.append(line)
        else:
            orig_outside.append(line)

    orig_nut_hits = sum(1 for l in orig_in_box if _cell_matches_any_nutrient(l.get('text', '')))
    crop_nut_hits = sum(1 for l in crop_lines if _cell_matches_any_nutrient(l.get('text', '')))
    if crop_nut_hits < orig_nut_hits or (crop_nut_hits == orig_nut_hits and len(crop_lines) <= len(orig_in_box)):
        return lines

    mapped = []
    for line in crop_lines:
        box = line.get('box') or []
        mapped_box = [[round(pt[0] / scale + px0, 1), round(pt[1] / scale + py0, 1)] for pt in box]
        mapped.append({**line, 'box': mapped_box})
    return orig_outside + mapped


def extract_packaging_fields(images, existing_products=None, allow_online=True):
    """Run local RapidOCR on 1-8 packaging photos and extract structured label fields."""
    if not isinstance(images, list) or not images:
        raise InputError('请至少上传一张包装照片')
    if len(images) > 8:
        raise InputError('一次最多识别 8 张照片')
    ocr_images = []
    for idx, item in enumerate(images, 1):
        if not isinstance(item, dict):
            raise InputError('图片参数格式不正确')
        img_id = str(item.get('id') or f'img-{idx}')
        name = str(item.get('name') or f'photo-{idx}.jpg')
        pil_img = _decode_data_url(item.get('dataUrl'))
        pil_img, lines, applied_rotation = _auto_orient_and_ocr(pil_img)
        lines = _enhance_small_nutrition_region(pil_img, lines)
        width, height = pil_img.size
        img_obj = {
            'id': img_id,
            'name': name,
            'width': width,
            'height': height,
            'lines': lines,
            'appliedRotation': applied_rotation,
        }
        if applied_rotation:
            img_obj['uprightDataUrl'] = _encode_jpeg_data_url(pil_img)
        ocr_images.append(img_obj)
    return parse_ocr_results(ocr_images, existing_products=existing_products, allow_online=allow_online)


recognize_packaging_photos = extract_packaging_fields


def recognize_region(data_url, crop=None, rotation=0, target_section='all', existing_products=None, allow_online=True):
    """Re-run OCR on an optionally rotated/cropped sub-region of a packaging photo."""
    section = _normalize_target_section(target_section)
    try:
        rot = int(rotation or 0) % 360
    except (TypeError, ValueError) as exc:
        raise InputError('旋转角度格式不正确') from exc
    if rot not in (0, 90, 180, 270):
        raise InputError('旋转角度必须为 0、90、180 或 270')

    pil_img = _decode_data_url(data_url)
    if rot:
        pil_img = pil_img.rotate(-rot, expand=True)

    has_crop = crop is not None
    if has_crop:
        if not isinstance(crop, dict):
            raise InputError('裁切区域参数格式不正确')
        try:
            x = float(crop.get('x', 0.0))
            y = float(crop.get('y', 0.0))
            w = float(crop.get('w', 1.0))
            h = float(crop.get('h', 1.0))
        except (TypeError, ValueError) as exc:
            raise InputError('裁切区域坐标无效') from exc
        nx0 = max(0.0, min(1.0, x))
        ny0 = max(0.0, min(1.0, y))
        nx1 = max(nx0, min(1.0, x + max(0.0, w)))
        ny1 = max(ny0, min(1.0, y + max(0.0, h)))

        img_w, img_h = pil_img.size
        px0 = max(0, min(img_w - 1, int(round(nx0 * img_w))))
        py0 = max(0, min(img_h - 1, int(round(ny0 * img_h))))
        px1 = max(0, min(img_w, int(round(nx1 * img_w))))
        py1 = max(0, min(img_h, int(round(ny1 * img_h))))

        min_px = 16
        if px1 - px0 < min_px:
            px1 = min(img_w, px0 + min_px)
            px0 = max(0, px1 - min_px)
        if py1 - py0 < min_px:
            py1 = min(img_h, py0 + min_px)
            py0 = max(0, py1 - min_px)
        pil_img = pil_img.crop((px0, py0, max(px0 + 1, px1), max(py0 + 1, py1)))

        cw, ch = pil_img.size
        if min(cw, ch) < 700:
            from PIL import Image, ImageEnhance
            scale = min(2.0, 1800.0 / max(cw, ch, 1))
            if scale > 1.0:
                pil_img = pil_img.resize(
                    (max(1, int(round(cw * scale))), max(1, int(round(ch * scale)))),
                    Image.LANCZOS,
                )
            pil_img = ImageEnhance.Contrast(pil_img).enhance(1.2)

    pil_img, lines, applied_rotation = _auto_orient_and_ocr(
        pil_img,
        only_if_vertical=(rot != 0 or has_crop),
    )
    width, height = pil_img.size
    img_obj = {
        'id': 'region-1',
        'name': 'region.jpg',
        'width': width,
        'height': height,
        'lines': lines,
        'appliedRotation': applied_rotation,
    }
    if applied_rotation:
        img_obj['uprightDataUrl'] = _encode_jpeg_data_url(pil_img)

    result = parse_ocr_results([img_obj], existing_products=existing_products, allow_online=allow_online)

    # If user explicitly targeted ingredients on a crop without a '配料：' label, treat full crop text as Ingredients
    if section == 'ingredients' and 'Ingredients' not in result['fields'] and lines:
        rows = _cluster_rows(lines)
        raw_ing = ''.join(' '.join(c['text'] for c in row) for row in rows).strip()
        if raw_ing:
            avg_score = sum(float(l.get('score') or 0.0) for l in lines) / len(lines)
            merged_box = _merge_boxes([l.get('box') for l in lines])
            result['fields']['Ingredients'] = _make_field(raw_ing, raw_ing, avg_score, 'region-1', merged_box)
            result['translations'] = _build_translations(
                result['fields'], existing_products, allow_online=allow_online
            )

    result = _filter_result_by_section(result, section)
    result['rawText'] = '\n'.join(l['text'] for l in lines)
    result['targetSection'] = section
    return result


def _preprocess_pasted_lines(text):
    raw_lines = [ln.strip() for ln in re.split(r'\r\n|\r|\n', text) if ln.strip()]
    expanded = []
    for ln in raw_lines:
        if not re.match(r'^(?:配料|成分|网址|公司网址|https?://)', ln, re.I):
            parts = [p.strip() for p in re.split(r'[/／;；|｜]+', ln) if p.strip()]
            if len(parts) >= 2:
                nut_hits = sum(
                    1 for p in parts
                    if _cell_matches_any_nutrient(p) or NUTRITION_ANCHOR_RE.search(_clean_nutrition_text(p))
                )
                if nut_hits >= 2:
                    for part in parts:
                        hdr_m = re.match(r'^(营养成分表)\s*[:：]\s*(.+)$', part)
                        if hdr_m:
                            expanded.append(hdr_m.group(1))
                            expanded.append(hdr_m.group(2).strip())
                        else:
                            expanded.append(part)
                    continue
        expanded.append(ln)
    return expanded


def parse_pasted_text(text, existing_products=None, target_section='all', allow_online=True):
    """Parse pasted product text (Chinese/English packaging info, ingredients, or nutrition table)."""
    if not isinstance(text, str) or not text.strip():
        raise InputError('粘贴的文本内容为空')
    if len(text) > 30000:
        raise InputError('粘贴文本长度不能超过 30000 字符')
    section = _normalize_target_section(target_section)

    synthetic_rows = _preprocess_pasted_lines(text)
    synthetic_lines = []
    for r_idx, row_text in enumerate(synthetic_rows):
        y0 = float(40 + r_idx * 40)
        y1 = y0 + 28.0
        # Split tabular nutrition rows (tab or multi-space separated) into distinct horizontal cells
        if (
            ('\t' in row_text or re.search(r'\s{2,}', row_text))
            and (_cell_matches_any_nutrient(row_text) or NUTRITION_ANCHOR_RE.search(_clean_nutrition_text(row_text)))
        ):
            cols = [c.strip() for c in re.split(r'\t+|\s{2,}', row_text) if c.strip()]
            for c_idx, col_text in enumerate(cols):
                x0 = float(40 + c_idx * 220)
                x1 = x0 + 190.0
                synthetic_lines.append({
                    'text': col_text,
                    'score': 1.0,
                    'box': [[x0, y0], [x1, y0], [x1, y1], [x0, y1]],
                })
        else:
            synthetic_lines.append({
                'text': row_text,
                'score': 1.0,
                'box': [[40.0, y0], [960.0, y0], [960.0, y1], [40.0, y1]],
            })

    ocr_images = [{
        'id': 'pasted-text',
        'name': '粘贴文本',
        'width': 1000,
        'height': max(200, len(synthetic_rows) * 40 + 80),
        'lines': synthetic_lines,
    }]

    result = parse_ocr_results(ocr_images, existing_products=existing_products, allow_online=allow_online)

    # If user explicitly targeted ingredients and pasted raw ingredients without a '配料：' label
    if section == 'ingredients' and 'Ingredients' not in result['fields']:
        raw_ing = ' '.join(synthetic_rows).strip()
        if raw_ing:
            result['fields']['Ingredients'] = _make_field(
                raw_ing, raw_ing, 1.0, 'pasted-text',
                [[40.0, 40.0], [960.0, 40.0], [960.0, 68.0], [40.0, 68.0]],
            )
            result['translations'] = _build_translations(
                result['fields'], existing_products, allow_online=allow_online
            )

    result = _filter_result_by_section(result, section)
    result['engine'] = 'text-parser'
    result['rawText'] = text.strip()
    result['targetSection'] = section
    return result
