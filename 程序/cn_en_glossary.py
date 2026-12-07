"""Chinese-to-English food-label glossary, allergen detector, library reuse, and optional online fallback."""
import json
import os
import re
import threading
from urllib.parse import quote
from urllib.request import Request, urlopen

_ONLINE_CACHE = {}
_ONLINE_CACHE_LOCK = threading.Lock()


def translate_online_zh_en(text, *, timeout=4.0):
    """Best-effort zh-CN -> en online translation with thread-safe cache and graceful offline fallback."""
    cleaned = str(text or '').strip()
    if not cleaned or os.environ.get('FOOD_LABEL_OFFLINE_TRANSLATE') == '1':
        return None
    with _ONLINE_CACHE_LOCK:
        if cleaned in _ONLINE_CACHE:
            return _ONLINE_CACHE[cleaned]

    translated = None
    headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) KCGLabelGenerator/1.0'}

    # Primary: Google Translate GTX endpoint
    try:
        url = f'https://translate.googleapis.com/translate_a/single?client=gtx&sl=zh-CN&tl=en&dt=t&q={quote(cleaned)}'
        req = Request(url, headers=headers)
        with urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode('utf-8'))
        if isinstance(data, list) and data and isinstance(data[0], list):
            result = ''.join(seg[0] for seg in data[0] if isinstance(seg, list) and seg and seg[0]).strip()
            if result:
                translated = result
    except Exception:
        translated = None

    # Secondary fallback: MyMemory API
    if not translated:
        try:
            url = f'https://api.mymemory.translated.net/get?q={quote(cleaned)}&langpair=zh-CN|en'
            req = Request(url, headers=headers)
            with urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode('utf-8'))
            candidate = str((data.get('responseData') or {}).get('translatedText') or '').strip()
            if candidate and candidate.lower() != cleaned.lower():
                translated = candidate
        except Exception:
            translated = None

    if translated:
        with _ONLINE_CACHE_LOCK:
            _ONLINE_CACHE[cleaned] = translated
    return translated

# Built-in food-label ingredient glossary (~165 high-frequency CN -> EN terms).
INGREDIENT_GLOSSARY = {
    # Water & Sweeteners
    '水': 'Water', '饮用水': 'Water', '纯净水': 'Purified Water', '矿泉水': 'Mineral Water',
    '白砂糖': 'Sugar', '砂糖': 'Sugar', '蔗糖': 'Sucrose', '红糖': 'Brown Sugar',
    '黑糖': 'Dark Brown Sugar', '冰糖': 'Rock Sugar', '绵白糖': 'Soft White Sugar',
    '麦芽糖': 'Maltose', '麦芽糖浆': 'Maltose Syrup', '葡萄糖': 'Glucose',
    '葡萄糖浆': 'Glucose Syrup', '果葡糖浆': 'High Fructose Corn Syrup',
    '玉米糖浆': 'Corn Syrup', '蜂蜜': 'Honey', '枫糖浆': 'Maple Syrup',
    '木糖醇': 'Xylitol', '赤藓糖醇': 'Erythritol', '山梨糖醇': 'Sorbitol',
    '三氯蔗糖': 'Sucralose', '阿斯巴甜': 'Aspartame', '安赛蜜': 'Acesulfame Potassium',
    '甜菊糖苷': 'Steviol Glycosides', '甜味剂': 'Sweeteners',
    # Salt & Seasonings
    '食用盐': 'Salt', '食盐': 'Salt', '盐': 'Salt', '海盐': 'Sea Salt', '精制盐': 'Refined Salt',
    '酱油': 'Soy Sauce', '酿造酱油': 'Brewed Soy Sauce', '生抽': 'Light Soy Sauce',
    '老抽': 'Dark Soy Sauce', '食醋': 'Vinegar', '酿造食醋': 'Brewed Vinegar',
    '米醋': 'Rice Vinegar', '陈醋': 'Aged Vinegar', '香醋': 'Balsamic Vinegar',
    '白醋': 'White Vinegar', '料酒': 'Cooking Wine', '黄酒': 'Rice Wine', '米酒': 'Rice Wine',
    '蚝油': 'Oyster Sauce', '豆瓣酱': 'Broad Bean Paste', '郫县豆瓣': 'Pixian Broad Bean Paste',
    '甜面酱': 'Sweet Bean Sauce', '芝麻酱': 'Sesame Paste', '花生酱': 'Peanut Butter',
    '番茄酱': 'Tomato Paste', '辣椒酱': 'Chili Sauce', '沙拉酱': 'Salad Dressing',
    '味精': 'Monosodium Glutamate', '谷氨酸钠': 'Monosodium Glutamate',
    '呈味核苷酸二钠': 'Disodium 5\'-Ribonucleotides', '鸡精': 'Chicken Bouillon',
    '酵母抽提物': 'Yeast Extract', '酵母提取物': 'Yeast Extract',
    '香辛料': 'Spices', '五香粉': 'Five-Spice Powder', '十三香': 'Thirteen-Spice Powder',
    '咖喱粉': 'Curry Powder', '辣椒': 'Chili Pepper', '干辣椒': 'Dried Chili Pepper',
    '辣椒粉': 'Chili Powder', '花椒': 'Sichuan Peppercorn', '麻椒': 'Green Sichuan Peppercorn',
    '黑胡椒': 'Black Pepper', '白胡椒': 'White Pepper', '胡椒粉': 'Pepper Powder',
    '大蒜': 'Garlic', '蒜': 'Garlic', '蒜粉': 'Garlic Powder',
    '生姜': 'Ginger', '姜': 'Ginger', '姜粉': 'Ginger Powder',
    '洋葱': 'Onion', '葱': 'Scallion', '大葱': 'Green Onion', '香葱': 'Chives', '小葱': 'Scallion',
    '香菜': 'Cilantro', '八角': 'Star Anise', '桂皮': 'Cinnamon', '肉桂': 'Cinnamon',
    '香叶': 'Bay Leaf', '丁香': 'Clove', '小茴香': 'Fennel', '孜然': 'Cumin',
    '草果': 'Black Cardamom', '肉豆蔻': 'Nutmeg', '陈皮': 'Dried Tangerine Peel',
    '芥末': 'Mustard', '山葵': 'Wasabi',
    # Oils & Fats
    '植物油': 'Vegetable Oil', '食用植物油': 'Edible Vegetable Oil',
    '菜籽油': 'Rapeseed Oil', '大豆油': 'Soybean Oil', '花生油': 'Peanut Oil',
    '玉米油': 'Corn Oil', '葵花籽油': 'Sunflower Oil', '芝麻油': 'Sesame Oil',
    '香油': 'Sesame Oil', '橄榄油': 'Olive Oil', '棕榈油': 'Palm Oil',
    '椰子油': 'Coconut Oil', '米糠油': 'Rice Bran Oil', '茶籽油': 'Camellia Seed Oil',
    '猪油': 'Lard', '牛油': 'Beef Tallow', '起酥油': 'Shortening', '人造奶油': 'Margarine',
    # Grains, Flours & Starches
    '小麦粉': 'Wheat Flour', '高筋小麦粉': 'High-Gluten Wheat Flour',
    '低筋小麦粉': 'Low-Gluten Wheat Flour', '全麦粉': 'Whole Wheat Flour',
    '小麦': 'Wheat', '麦麸': 'Wheat Bran', '谷朊粉': 'Wheat Gluten',
    '大米': 'Rice', '糯米': 'Glutinous Rice', '糯米粉': 'Glutinous Rice Flour',
    '米粉': 'Rice Flour', '黑米': 'Black Rice', '糙米': 'Brown Rice',
    '玉米': 'Corn', '玉米粉': 'Corn Flour', '玉米淀粉': 'Corn Starch',
    '木薯淀粉': 'Tapioca Starch', '马铃薯淀粉': 'Potato Starch', '红薯淀粉': 'Sweet Potato Starch',
    '小麦淀粉': 'Wheat Starch', '食用淀粉': 'Edible Starch', '淀粉': 'Starch',
    '燕麦': 'Oats', '燕麦片': 'Oatmeal', '荞麦': 'Buckwheat', '荞麦粉': 'Buckwheat Flour',
    '大麦': 'Barley', '小米': 'Millet', '高粱': 'Sorghum', '藜麦': 'Quinoa',
    # Beans, Nuts & Seeds
    '大豆': 'Soybeans', '黄豆': 'Soybeans', '黑豆': 'Black Beans', '绿豆': 'Mung Beans',
    '红豆': 'Red Beans', '红小豆': 'Adzuki Beans', '芸豆': 'Kidney Beans',
    '蚕豆': 'Broad Beans', '豌豆': 'Peas', '鹰嘴豆': 'Chickpeas', '大豆蛋白': 'Soy Protein',
    '花生': 'Peanuts', '花生仁': 'Peanut Kernels', '芝麻': 'Sesame',
    '白芝麻': 'White Sesame', '黑芝麻': 'Black Sesame',
    '核桃': 'Walnuts', '核桃仁': 'Walnut Kernels', '杏仁': 'Almonds', '扁桃仁': 'Almonds',
    '腰果': 'Cashews', '开心果': 'Pistachios', '榛子': 'Hazelnuts', '松子': 'Pine Nuts',
    '夏威夷果': 'Macadamia Nuts', '碧根果': 'Pecans', '板栗': 'Chestnuts',
    '葵花籽': 'Sunflower Seeds', '南瓜籽': 'Pumpkin Seeds', '西瓜籽': 'Watermelon Seeds',
    '莲子': 'Lotus Seeds', '亚麻籽': 'Flaxseeds', '奇亚籽': 'Chia Seeds',
    # Fruits, Vegetables & Tea
    '桂圆': 'Longan', '桂圆肉': 'Longan', '龙眼肉': 'Longan',
    '红枣': 'Red Dates', '大枣': 'Jujube', '枣': 'Dates',
    '枸杞': 'Goji Berries', '山楂': 'Hawthorn', '葡萄干': 'Raisins', '蔓越莓干': 'Dried Cranberries',
    '芒果': 'Mango', '草莓': 'Strawberry', '蓝莓': 'Blueberry', '苹果': 'Apple',
    '柠檬': 'Lemon', '橙子': 'Orange', '柚子': 'Pomelo', '桃': 'Peach', '梨': 'Pear',
    '菠萝': 'Pineapple', '椰蓉': 'Shredded Coconut', '椰浆': 'Coconut Milk',
    '胡萝卜': 'Carrot', '白萝卜': 'White Radish', '萝卜': 'Radish', '马铃薯': 'Potato',
    '土豆': 'Potato', '红薯': 'Sweet Potato', '紫薯': 'Purple Sweet Potato',
    '番茄': 'Tomato', '黄瓜': 'Cucumber', '白菜': 'Chinese Cabbage', '卷心菜': 'Cabbage',
    '海带': 'Kelp', '紫菜': 'Seaweed', '海苔': 'Seaweed', '木耳': 'Black Fungus',
    '银耳': 'Tremella', '香菇': 'Shiitake Mushroom', '蘑菇': 'Mushroom', '竹笋': 'Bamboo Shoots',
    '绿茶': 'Green Tea', '红茶': 'Black Tea', '乌龙茶': 'Oolong Tea', '抹茶': 'Matcha',
    '茉莉花茶': 'Jasmine Tea', '茶叶': 'Tea Leaves', '咖啡': 'Coffee', '可可粉': 'Cocoa Powder',
    '巧克力': 'Chocolate',
    # Dairy, Eggs, Meat & Seafood
    '牛奶': 'Milk', '生牛乳': 'Raw Milk', '全脂乳粉': 'Whole Milk Powder',
    '全脂奶粉': 'Whole Milk Powder', '脱脂乳粉': 'Skim Milk Powder', '脱脂奶粉': 'Skim Milk Powder',
    '乳清粉': 'Whey Protein Powder', '炼乳': 'Condensed Milk', '稀奶油': 'Cream',
    '奶油': 'Cream', '黄油': 'Butter', '无水奶油': 'Anhydrous Milkfat', '奶酪': 'Cheese', '干酪': 'Cheese',
    '鸡蛋': 'Egg', '全蛋液': 'Whole Egg Liquid', '蛋黄': 'Egg Yolk', '蛋白': 'Egg White',
    '鸭蛋': 'Duck Egg', '咸鸭蛋黄': 'Salted Duck Egg Yolk',
    '猪肉': 'Pork', '牛肉': 'Beef', '鸡肉': 'Chicken', '鸭肉': 'Duck', '羊肉': 'Lamb',
    '鱼': 'Fish', '鱼肉': 'Fish', '鱼露': 'Fish Sauce', '鲣鱼': 'Bonito', '金枪鱼': 'Tuna',
    '虾': 'Shrimp', '虾仁': 'Shrimp', '虾皮': 'Dried Shrimp', '蟹': 'Crab', '蟹肉': 'Crab Meat', '蟹黄': 'Crab Roe',
    # Common Food Additives
    '柠檬酸': 'Citric Acid', '柠檬酸钠': 'Sodium Citrate', '苹果酸': 'Malic Acid', '乳酸': 'Lactic Acid',
    '山梨酸钾': 'Potassium Sorbate', '苯甲酸钠': 'Sodium Benzoate', '脱氢乙酸钠': 'Sodium Dehydroacetate',
    '碳酸氢钠': 'Sodium Bicarbonate', '小苏打': 'Baking Soda', '碳酸钠': 'Sodium Carbonate',
    '碳酸钙': 'Calcium Carbonate', '焦磷酸钠': 'Sodium Pyrophosphate', '三聚磷酸钠': 'Sodium Tripolyphosphate',
    '黄原胶': 'Xanthan Gum', '瓜尔胶': 'Guar Gum', '卡拉胶': 'Carrageenan', '果胶': 'Pectin', '明胶': 'Gelatin',
    '增稠剂': 'Thickener', '稳定剂': 'Stabilizer', '乳化剂': 'Emulsifier',
    '大豆磷脂': 'Soy Lecithin', '卵磷脂': 'Lecithin', '单双甘油脂肪酸酯': 'Mono- and Diglycerides',
    '维生素C': 'Vitamin C', '抗坏血酸': 'Ascorbic Acid', 'D-异抗坏血酸钠': 'Sodium Erythorbate',
    '维生素E': 'Vitamin E', '抗氧化剂': 'Antioxidant', '特丁基对苯二酚': 'TBHQ',
    '食用香精': 'Artificial Flavor', '食品用香精': 'Food Flavoring', '香精': 'Flavoring',
    '焦糖色': 'Caramel Color', 'β-胡萝卜素': 'Beta-Carotene', '红曲红': 'Monascus Red',
    '辣椒红': 'Paprika Oleoresin', '姜黄素': 'Curcumin', '二氧化钛': 'Titanium Dioxide',
    '着色剂': 'Color', '防腐剂': 'Preservative', '酸度调节剂': 'Acidity Regulator',
    '膨松剂': 'Leavening Agent', '增味剂': 'Flavor Enhancer', '水分保持剂': 'Humectant',
    '二氧化硅': 'Silicon Dioxide', '抗结剂': 'Anticaking Agent', '酵母': 'Yeast',
}

ALLERGEN_KEYWORDS = {
    'Wheat': ['小麦', '麦麸', '全麦', '谷朊粉', '面粉', 'wheat'],
    'Soy': ['大豆', '黄豆', '黑豆', '酱油', '生抽', '老抽', '豆瓣', '甜面酱', '豆腐', 'soy'],
    'Sesame': ['芝麻', '香油', 'sesame'],
    'Milk': ['牛奶', '牛乳', '乳粉', '奶粉', '乳清', '炼乳', '奶油', '黄油', '奶酪', '干酪', 'milk', 'cream', 'butter', 'cheese'],
    'Egg': ['鸡蛋', '全蛋', '蛋黄', '鸭蛋', 'egg'],
    'Peanuts': ['花生', 'peanut'],
    'Tree Nuts': ['核桃', '杏仁', '扁桃仁', '腰果', '开心果', '榛子', '松子', '夏威夷果', '碧根果', '板栗', '椰子', '椰蓉', '椰浆', 'almond', 'walnut', 'cashew', 'pistachio', 'hazelnut', 'pecan', 'coconut'],
    'Fish': ['鱼', '鱼露', '鲣鱼', '金枪鱼', 'fish'],
    'Crustacean Shellfish': ['虾', '蟹', '龙虾', 'shrimp', 'crab', 'lobster'],
}

STORAGE_PHRASES = [
    (re.compile(r'(?:请)?(?:置于|存放于|放置于|保存在)?阴凉(?:、|\s|及|和)?干燥(?:通风)?处(?:保存|存放)?'), 'Store in a cool, dry place'),
    (re.compile(r'常温(?:下)?(?:密封)?(?:保存|存放|贮存)'), 'Store at room temperature'),
    (re.compile(r'避免阳光直射|避光(?:保存|存放)?'), 'avoid direct sunlight'),
    (re.compile(r'密封(?:保存|存放)?'), 'keep sealed'),
    (re.compile(r'冷藏(?:保存|存放)?|0[-~～]4[℃°C]'), 'keep refrigerated'),
    (re.compile(r'冷冻(?:保存|存放)?|-18[℃°C]'), 'keep frozen'),
    (re.compile(r'开封后(?:请)?尽快食用|开袋后(?:请)?尽快食用'), 'consume promptly after opening'),
    (re.compile(r'开封后(?:请)?冷藏'), 'refrigerate after opening'),
]

CHINA_ORIGIN_RE = re.compile(
    r'^(?:中国|中国大陆|中华人民共和国|中国\s*[\u4e00-\u9fff]{2,6}(?:省|市|自治区)?|'
    r'(?:北京|天津|上海|重庆|河北|山西|辽宁|吉林|黑龙江|江苏|浙江|安徽|福建|江西|山东|'
    r'河南|湖北|湖南|广东|海南|四川|贵州|云南|陕西|甘肃|青海|台湾|内蒙古|广西|西藏|宁夏|新疆)'
    r'(?:省|市|自治区)?[\u4e00-\u9fff]*)$'
)


def _has_chinese(text):
    return bool(re.search(r'[\u4e00-\u9fff]', str(text or '')))


def detect_allergens_from_text(text):
    raw = str(text or '').lower()
    found = []
    for allergen, keywords in ALLERGEN_KEYWORDS.items():
        if any(kw in raw for kw in keywords):
            found.append(allergen)
    return found


def translate_shelf_life(text):
    raw = str(text or '').strip()
    if not raw:
        return {'suggestedEn': '', 'source': 'manual', 'confidence': 0.0, 'untranslated': [], 'needsReview': True}
    if not _has_chinese(raw):
        return {'suggestedEn': raw, 'source': 'glossary', 'confidence': 0.95, 'untranslated': [], 'needsReview': False}
    m_month = re.search(r'(\d+(?:\.\d+)?)\s*个?月', raw)
    if m_month:
        n = m_month[1]
        unit = 'month' if n == '1' else 'months'
        return {'suggestedEn': f'{n} {unit}', 'source': 'glossary', 'confidence': 0.95, 'untranslated': [], 'needsReview': False}
    m_day = re.search(r'(\d+(?:\.\d+)?)\s*天', raw)
    if m_day:
        n = m_day[1]
        unit = 'day' if n == '1' else 'days'
        return {'suggestedEn': f'{n} {unit}', 'source': 'glossary', 'confidence': 0.95, 'untranslated': [], 'needsReview': False}
    m_year = re.search(r'(\d+(?:\.\d+)?)\s*年', raw)
    if m_year:
        months = int(round(float(m_year[1]) * 12))
        return {'suggestedEn': f'{months} months', 'source': 'glossary', 'confidence': 0.92, 'untranslated': [], 'needsReview': False}
    return {'suggestedEn': f'[未译: {raw}]', 'source': 'manual', 'confidence': 0.0, 'untranslated': [raw], 'needsReview': True}


def translate_country_of_origin(text):
    raw = str(text or '').strip()
    if not raw:
        return {'suggestedEn': '', 'source': 'manual', 'confidence': 0.0, 'untranslated': [], 'needsReview': True}
    if not _has_chinese(raw):
        return {'suggestedEn': raw, 'source': 'glossary', 'confidence': 0.95, 'untranslated': [], 'needsReview': False}
    if CHINA_ORIGIN_RE.match(raw) or '中国' in raw:
        return {'suggestedEn': 'China', 'source': 'glossary', 'confidence': 0.96, 'untranslated': [], 'needsReview': False}
    return {'suggestedEn': f'[未译: {raw}]', 'source': 'manual', 'confidence': 0.0, 'untranslated': [raw], 'needsReview': True}


def translate_storage(text, allow_online=True):
    raw = str(text or '').strip()
    if not raw:
        return {'suggestedEn': '', 'source': 'manual', 'confidence': 0.0, 'untranslated': [], 'needsReview': True}
    if not _has_chinese(raw):
        return {'suggestedEn': raw, 'source': 'glossary', 'confidence': 0.95, 'untranslated': [], 'needsReview': False}
    clauses = [c.strip() for c in re.split(r'[，,。；;、]+', raw) if c.strip()]
    translated_parts = []
    untranslated = []
    for clause in clauses:
        matched = None
        for pattern, en_phrase in STORAGE_PHRASES:
            if pattern.search(clause):
                matched = en_phrase
                break
        if matched:
            if matched not in translated_parts:
                translated_parts.append(matched)
        else:
            untranslated.append(clause)
            translated_parts.append(f'[未译: {clause}]')
    if not translated_parts:
        return {'suggestedEn': f'[未译: {raw}]', 'source': 'manual', 'confidence': 0.0, 'untranslated': [raw], 'needsReview': True}
    # Capitalize first phrase
    first = translated_parts[0]
    if first and not first.startswith('[未译:'):
        translated_parts[0] = first[0].upper() + first[1:]
    joined = ', '.join(translated_parts)
    if not untranslated:
        return {'suggestedEn': joined, 'source': 'glossary', 'confidence': 0.92, 'untranslated': [], 'needsReview': False}
    if allow_online:
        online = translate_online_zh_en(raw)
        if online:
            return {'suggestedEn': online, 'source': 'machine', 'confidence': 0.80, 'untranslated': [], 'machineTranslated': [raw], 'needsReview': True}
    if len(untranslated) < len(clauses):
        return {'suggestedEn': joined, 'source': 'partial', 'confidence': 0.65, 'untranslated': untranslated, 'needsReview': True}
    return {'suggestedEn': joined, 'source': 'manual', 'confidence': 0.0, 'untranslated': untranslated, 'needsReview': True}


def _split_top_level_ingredients(text):
    """Split ingredient string by top-level delimiters while preserving nested parentheses."""
    items = []
    buf = []
    depth = 0
    for ch in text:
        if ch in '（(':
            depth += 1
            buf.append(ch)
        elif ch in '）)':
            depth = max(0, depth - 1)
            buf.append(ch)
        elif depth == 0 and ch in '、，,;；。':
            token = ''.join(buf).strip()
            if token:
                items.append(token)
            buf = []
        else:
            buf.append(ch)
    tail = ''.join(buf).strip()
    if tail:
        items.append(tail)
    return items


def _translate_single_ingredient(token, untranslated):
    cleaned = token.strip()
    if not cleaned:
        return '', True
    # Check nested parentheses: e.g. 酱油（水、大豆、小麦、食用盐）
    m = re.match(r'^([^（(]+?)\s*[（(](.+)[）)]$', cleaned)
    if m:
        head_raw = m[1].strip()
        inner_raw = m[2].strip()
        head_en, head_ok = _translate_single_ingredient(head_raw, untranslated)
        inner_tokens = _split_top_level_ingredients(inner_raw)
        inner_en_parts = []
        inner_all_ok = True
        for sub in inner_tokens:
            sub_en, sub_ok = _translate_single_ingredient(sub, untranslated)
            if sub_en:
                inner_en_parts.append(sub_en)
            if not sub_ok:
                inner_all_ok = False
        return f'{head_en} ({", ".join(inner_en_parts)})', (head_ok and inner_all_ok)

    if not _has_chinese(cleaned):
        return cleaned, True

    # Strip trailing percentage like 10%
    pct_match = re.search(r'(\s*[≥≤><]?\s*\d+(?:\.\d+)?\s*%)$', cleaned)
    pct_suffix = pct_match[1].strip() if pct_match else ''
    core = cleaned[:pct_match.start()].strip() if pct_match else cleaned

    if core in INGREDIENT_GLOSSARY:
        en = INGREDIENT_GLOSSARY[core]
        return (f'{en} {pct_suffix}'.strip() if pct_suffix else en), True

    untranslated.append(core)
    return f'[未译: {cleaned}]', False


def translate_ingredients(text, allow_online=True):
    raw = str(text or '').strip()
    if not raw:
        return {'suggestedEn': '', 'source': 'manual', 'confidence': 0.0, 'untranslated': [], 'needsReview': True, 'allergens': []}
    tokens = _split_top_level_ingredients(raw)
    untranslated = []
    translated = []
    ok_count = 0
    for tok in tokens:
        en, ok = _translate_single_ingredient(tok, untranslated)
        if en:
            translated.append(en)
        if ok:
            ok_count += 1
    allergens = detect_allergens_from_text(raw)
    joined = ', '.join(translated)
    if not untranslated and translated:
        return {'suggestedEn': joined, 'source': 'glossary', 'confidence': 0.90, 'untranslated': [], 'needsReview': False, 'allergens': allergens}

    machine_translated = []
    if allow_online and untranslated:
        unique_unknowns = list(dict.fromkeys(untranslated))
        batch_out = translate_online_zh_en('\n'.join(unique_unknowns))
        if batch_out:
            lines = [line.strip() for line in batch_out.splitlines() if line.strip()]
            if len(lines) == len(unique_unknowns):
                mapping = dict(zip(unique_unknowns, lines))
                remaining = []
                for term in unique_unknowns:
                    en_term = mapping.get(term, '').strip()
                    if en_term and not _has_chinese(en_term):
                        titled = en_term[0].upper() + en_term[1:] if en_term else en_term
                        joined = re.sub(rf'\[未译:\s*{re.escape(term)}[^\]]*\]', titled, joined)
                        machine_translated.append(f'{term} -> {titled}')
                    else:
                        remaining.append(term)
                untranslated = remaining
                if not untranslated:
                    return {
                        'suggestedEn': joined,
                        'source': 'machine',
                        'confidence': 0.80,
                        'untranslated': [],
                        'machineTranslated': machine_translated,
                        'needsReview': True,
                        'allergens': allergens,
                    }

    if ok_count > 0 or machine_translated:
        ratio = (ok_count + len(machine_translated)) / max(len(tokens), 1)
        return {
            'suggestedEn': joined,
            'source': 'partial',
            'confidence': round(min(0.85, 0.5 + 0.35 * ratio), 2),
            'untranslated': untranslated,
            **({'machineTranslated': machine_translated} if machine_translated else {}),
            'needsReview': True,
            'allergens': allergens,
        }
    return {'suggestedEn': joined or f'[未译: {raw}]', 'source': 'manual', 'confidence': 0.0, 'untranslated': untranslated or [raw], 'needsReview': True, 'allergens': allergens}


def lookup_library_translation(field, source_text, existing_products):
    """Reuse confirmed English values from local library when Chinese source matches."""
    if not existing_products or not source_text:
        return None
    src = str(source_text).strip().lower()
    for prod in existing_products:
        if prod.get('RecordStatus') == 'draft':
            continue
        if field == 'ProductName':
            p_cn = str(prod.get('ChineseName') or '').strip().lower()
            p_en = str(prod.get('ProductName') or '').strip()
            if p_cn and p_cn == src and p_en:
                return {'suggestedEn': p_en, 'source': 'library', 'confidence': 0.98, 'untranslated': [], 'needsReview': False}
        elif field in ('Manufacturer', 'Address', 'Storage'):
            p_val = str(prod.get(field) or '').strip()
            if p_val and not _has_chinese(p_val):
                # Match if product's ChineseName matches or if stored DataNote/raw matches
                if p_val.lower() == src:
                    return {'suggestedEn': p_val, 'source': 'library', 'confidence': 0.98, 'untranslated': [], 'needsReview': False}
    return None


def translate_field(field, source_text, existing_products=None, allow_online=True):
    """Translate a single packaging field: library -> offline glossary -> optional online fallback."""
    raw = str(source_text or '').strip()
    if not raw:
        return {'suggestedEn': '', 'source': 'manual', 'confidence': 0.0, 'untranslated': [], 'needsReview': True}
    lib = lookup_library_translation(field, raw, existing_products)
    if lib is not None:
        return lib
    if field == 'ShelfLife':
        res = translate_shelf_life(raw)
        if res['source'] != 'manual' or not allow_online:
            return res
    elif field == 'CountryOfOrigin':
        res = translate_country_of_origin(raw)
        if res['source'] != 'manual' or not allow_online:
            return res
    elif field == 'Storage':
        return translate_storage(raw, allow_online=allow_online)
    elif field == 'Ingredients':
        return translate_ingredients(raw, allow_online=allow_online)
    elif not _has_chinese(raw):
        return {'suggestedEn': raw, 'source': 'glossary', 'confidence': 0.90, 'untranslated': [], 'needsReview': False}

    if allow_online and _has_chinese(raw):
        online = translate_online_zh_en(raw)
        if online:
            return {'suggestedEn': online, 'source': 'machine', 'confidence': 0.80, 'untranslated': [], 'machineTranslated': [raw], 'needsReview': True}
    return {'suggestedEn': f'[未译: {raw}]', 'source': 'manual', 'confidence': 0.0, 'untranslated': [raw], 'needsReview': True}
