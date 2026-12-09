"""Excel schema and normalization. All nutrition amounts are PER SERVING."""
import math
import json
import re
from decimal import Decimal, ROUND_HALF_UP

INFO = ['SKU','ProductName','ChineseName','ChineseNameEnabled','NetWeight','Ingredients',
        'Manufacturer','Address','ProductionDateText','ShelfLife','CountryOfOrigin','Storage',
        'ServingsPerContainer','ServingSize']
NUTRIENTS = [
    ('Calories','Calories','',None),
    ('TotalFat_g','Total Fat','g',78),
    ('SaturatedFat_g','Saturated Fat','g',20),
    ('TransFat_g','Trans Fat','g',None),
    ('Cholesterol_mg','Cholesterol','mg',300),
    ('Sodium_mg','Sodium','mg',2300),
    ('TotalCarbohydrate_g','Total Carbohydrate','g',275),
    ('DietaryFiber_g','Dietary Fiber','g',28),
    ('TotalSugars_g','Total Sugars','g',None),
    ('AddedSugars_g','Added Sugars','g',50),
    ('Protein_g','Protein','g',None),
    ('VitaminD_mcg','Vitamin D','mcg',20),
    ('Calcium_mg','Calcium','mg',1300),
    ('Iron_mg','Iron','mg',18),
    ('Potassium_mg','Potassium','mg',4700),
]
HIDDEN_FIELDS = set()
ACTIVE_NUTRIENTS = list(NUTRIENTS)
FLAGS = ['ChineseNameEnabled','AllergenEnabled','Prop65','IsDemo','ChinaNutritionEnabled']
# Shared by the browser editor and dynamically generated Excel import templates.
EDITOR_CHOICES = {
    **{key:[['','自动 / 默认'],['YES','显示'],['NO','隐藏']]
       for key in ('ChineseNameEnabled','AllergenEnabled','Prop65','IsDemo')},
    'LabelMode':[['single','单食品 · 一张营养表'],['combo','组合食品 · 多张营养表']],
    'SinglePrintMode':[['standard','标准竖版 · 方形贴纸'],['tabular','FDA 横版 · 矮宽贴纸'],['dual_column','FDA 双列 · 每份+整包']],
    'ComboPrintMode':[['panels','原版 · 同页多张营养表'],['readable','清晰打印 · 同页独立营养表'],['aggregate','北美多列 · 合并营养表']],
    'ComboColumns':[['auto','自动适配'],['1','每行 1 张'],['2','每行 2 张'],['3','每行 3 张'],['4','每行 4 张']],
    'ChinaNutritionEnabled':[['NO','关闭 · 直接填写英文营养数据'],['YES','开启 · 中国每100g/100mL自动换算']],
    'ChinaServingBasis':[['package','整包 · 按净含量换算'],['serving','每份 · 按每份大小的克数/毫升数换算']],
}
EXTRA = ['Prop65','Prop65Text','AllergenEnabled','Contains','MayContain','AllergenCustomText','IsDemo','DataNote']
OVERRIDES = [key+'_DV' for key,_,_,dv in NUTRIENTS if dv]
PLACEMENT_DEFAULTS = {'Prop65X_mm':6.0,'Prop65Y_mm':70.0,'Prop65Width_mm':40.0}
PROP65_ASPECT = 1266 / 1988  # Preserve the supplied image's proportions.
DESIGN_FIELDS = ['LabelWidth_mm','LabelHeight_mm','TextStyles','SinglePrintMode','ComboColumns','ComboPrintMode']
MODE_PLACEMENT_FIELDS = ['SingleProp65Placement','ComboProp65Placement']
COMBO_FIELDS = ['LabelMode','Components'] + MODE_PLACEMENT_FIELDS
STYLE_KEYS = INFO + [n[0] for n in NUTRIENTS] + OVERRIDES + ['Contains','MayContain','AllergenCustomText','NutritionTitle','DailyValueHeader','NutritionFootnote','ComponentName','ComponentChineseName']
FONT_CHOICES = {'sans':'Arial / Helvetica','serif':'Times / 衬线字体','mono':'Courier / 等宽字体','chinese':'思源黑体',
                'narrow':'Liberation Sans Narrow / 紧凑字体'}
CHINA_MAP = {'ChinaEnergy_kJ_100g':'Calories', **{'China'+key+'_100g':key for key,_,_,_ in ACTIVE_NUTRIENTS if key!='Calories'}}
CHINA_FIELDS = ['ChinaNutritionEnabled','ChinaServingBasis'] + list(CHINA_MAP)
FIELDS = INFO + [n[0] for n in NUTRIENTS] + EXTRA + OVERRIDES + list(PLACEMENT_DEFAULTS) + DESIGN_FIELDS + CHINA_FIELDS + COMBO_FIELDS
REQUIRED = ['SKU','ProductName','NetWeight','Ingredients','Manufacturer','Address',
            'ProductionDateText','ShelfLife','CountryOfOrigin','Storage',
            'ServingsPerContainer','ServingSize'] + [n[0] for n in ACTIVE_NUTRIENTS if n[0]!='AddedSugars_g']
ALLERGENS = ['Milk','Egg','Fish','Crustacean Shellfish','Tree Nuts','Peanuts','Wheat','Soy','Sesame']

class InputError(ValueError): pass

def flag(value, default=False):
    if value is None or str(value).strip() == '': return default
    s = str(value).strip().lower()
    if s in ('yes','true','1','y','是'): return True
    if s in ('no','false','0','n','否'): return False
    raise InputError(f'开关值 {value!r} 无效，请填写 YES 或 NO')

def number(value, key):
    try:
        if isinstance(value,bool): raise ValueError()
        n = float(value)
        if not math.isfinite(n) or n < 0: raise ValueError()
        return n
    except (TypeError,ValueError):
        raise InputError(f'{key} 必须填写非负数值（单位见列名，不能留空）')

def parse_servings_number(value):
    """Extract a positive serving count from strings like '4', 'About 4', or '2.5'."""
    text = str(value or '').strip()
    match = re.fullmatch(r'(?:about\s+)?(\d+(?:\.\d+)?)', text, re.I)
    if not match:
        return None
    n = float(match.group(1))
    return n if math.isfinite(n) and n > 0 else None

def servings_line_text(value):
    """Format the FDA servings-per-container line with an 'About' prefix."""
    text = str(value or '').strip()
    if not text:
        return ''
    lower = text.lower()
    if 'serving' in lower:
        return text if lower.startswith('about') else f'About {text}'
    num_str = re.sub(r'^about\s+', '', text, flags=re.I).strip()
    noun = 'serving' if num_str == '1' else 'servings'
    return f'About {num_str} {noun} per container'

def normalize_text_styles(value):
    try:
        styles=json.loads(value or '{}') if isinstance(value,str) else value or {}
        if not isinstance(styles,dict): raise ValueError()
        for key,style in styles.items():
            if key not in STYLE_KEYS or not isinstance(style,dict): raise ValueError()
            if set(style)-{'font','size','bold','mode'}: raise ValueError()
            if style.get('font','sans') not in FONT_CHOICES: raise ValueError()
            if style.get('mode','multi') not in ('single','multi'): raise ValueError()
            if 'bold' in style and not isinstance(style['bold'],bool): raise ValueError()
            if 'size' in style and (isinstance(style['size'],bool) or not isinstance(style['size'],(int,float)) or not math.isfinite(style['size']) or not 1<=style['size']<=72): raise ValueError()
        return json.dumps(styles,ensure_ascii=False,separators=(',',':'))
    except (ValueError,TypeError): raise InputError('文字样式无效，请使用字体、1–72 pt 字号、加粗及单行/多行设置')

COMPONENT_FIELDS = ['id','ComponentName','ComponentChineseName','Ingredients','Contains','MayContain','NetWeight',
                    'ServingsPerContainer','ServingSize'] + [n[0] for n in NUTRIENTS] + OVERRIDES + CHINA_FIELDS + ['TextStyles']
MAX_COMPONENTS = 16
MAX_COMPONENT_JSON = 500000

def normalize_components(raw, parent=None):
    """Normalize each inner pack independently; preserve future component fields."""
    from nutrition_conversion import convert_nutrition, amount_and_unit
    try:
        if isinstance(raw,str) and len(raw)>MAX_COMPONENT_JSON:raise InputError('料包资料过长，最多500000字符')
        components=json.loads(raw or '[]') if isinstance(raw,str) else raw
        if not isinstance(components,list) or not 1<=len(components)<=MAX_COMPONENTS:
            raise InputError('组合产品需要1–16个料包')
        if len(json.dumps(components,ensure_ascii=False,allow_nan=False))>MAX_COMPONENT_JSON:
            raise InputError('料包资料过长，最多500000字符')
    except (ValueError,TypeError) as error:
        if isinstance(error,InputError):raise
        raise InputError('料包资料必须是有效的JSON数组') from error
    result=[];ids=set()
    for index,item in enumerate(components,1):
        try:
            if not isinstance(item,dict):raise InputError('料包必须为字段对象')
            d=dict(item)
            for key in COMPONENT_FIELDS:
                d[key]='' if d.get(key) is None else d.get(key,'')
                if isinstance(d[key],str):d[key]=d[key].strip()
            if not d['id']:d['id']=f'component-{index}'
            if not isinstance(d['id'],str) or len(d['id'])>100 or not re.fullmatch(r'[A-Za-z0-9_-]+',d['id']):
                raise InputError('料包编号只支持英文、数字、下划线和横杠，最多100字符')
            if d['id'] in ids:raise InputError('料包编号重复：'+d['id'])
            ids.add(d['id'])
            if d['ComponentName']=='':raise InputError('缺少料包英文名称')
            amount,unit=amount_and_unit(d['NetWeight'],'NetWeight')
            d['NetWeight']=fmt(float(amount))+unit
            if d['ServingSize']=='':d['ServingSize']=d['NetWeight']
            elif re.fullmatch(r'\d+(?:\.\d+)?',str(d['ServingSize'])):d['ServingSize']=fmt(float(d['ServingSize']))+unit
            if d['ServingsPerContainer']=='':d['ServingsPerContainer']='1'
            if (parse_servings_number(d['ServingsPerContainer']) or 0)<=0:raise InputError('每包装份数必须大于0')
            d.update(convert_nutrition(d)['updates'])
            for key,_,_,_ in NUTRIENTS:d[key]=round_nutrient(number(0 if d[key]=='' else d[key],key),key)
            for key in OVERRIDES:
                if d[key]!='':d[key]=number(d[key],key)
            d['ChinaNutritionEnabled']='YES' if flag(d['ChinaNutritionEnabled'],any(d[key] not in ('',None) for key in CHINA_MAP)) else 'NO'
            d['ChinaServingBasis']=d['ChinaServingBasis'] or 'package'
            d['TextStyles']=normalize_text_styles(d['TextStyles'])
            for key in COMPONENT_FIELDS:
                if key not in [n[0] for n in NUTRIENTS]+OVERRIDES:
                    d[key]=str(d[key])
                    if len(d[key])>5000:raise InputError(f'{key}过长，最多5000字符')
            result.append(d)
        except InputError as error:raise InputError(f'第{index}个料包：{error}') from error
    return result

def normalize(row):
    if not isinstance(row,dict): raise InputError('产品数据必须为字段对象')
    d = {k: '' if row.get(k) is None else row.get(k) for k in FIELDS}
    for k in FIELDS:
        if isinstance(d[k],str): d[k] = d[k].strip()
    d['LabelMode']=d['LabelMode'] or 'single'
    if d['LabelMode'] not in ('single','combo'):raise InputError('标签模式请选择single单品或combo组合产品')
    if d['SinglePrintMode']=='':d['SinglePrintMode']='standard'
    if d['SinglePrintMode'] not in ('standard','tabular','dual_column'):raise InputError('单品打印版式请选择standard标准竖版、tabular横版或dual_column双列')
    d['ComboColumns']=str(d['ComboColumns'] or 'auto')
    if d['ComboColumns'] not in ('auto','1','2','3','4'):raise InputError('营养表每行列数请选择auto、1、2、3或4')
    if d['ComboPrintMode']=='':d['ComboPrintMode']='panels'
    if d['ComboPrintMode'] not in ('panels','readable','aggregate'):raise InputError('组合打印版式请选择panels原版、readable清晰打印或aggregate北美多列')
    for key in MODE_PLACEMENT_FIELDS:
        if d[key]=='':continue
        try:
            placement=json.loads(d[key]) if isinstance(d[key],str) else d[key]
            if not isinstance(placement,dict) or set(placement)!={'x','y','w'}:raise ValueError()
            placement={name:number(value,key) for name,value in placement.items()}
            if placement['w']<=0:raise ValueError()
            d[key]=json.dumps(placement,separators=(',',':'))
        except (ValueError,TypeError):raise InputError(f'{key}图片位置备份无效')
    components=normalize_components(d['Components'],d) if d['LabelMode']=='combo' else None
    if components is not None:
        d['Components']=json.dumps(components,ensure_ascii=False,separators=(',',':'))
        if d['ServingsPerContainer']=='':d['ServingsPerContainer']='1'
        if d['ServingSize']=='':d['ServingSize']=d['NetWeight']
    if d['ProductionDateText'] == '': d['ProductionDateText'] = 'See package'
    # Bare numbers from the editor or Excel use fixed units; preserve legacy text.
    for key,unit in [('NetWeight','g'),('ShelfLife','months')]:
        value=str(d[key])
        if re.fullmatch(r'\d+(?:\.\d+)?',value):
            d[key]=fmt(float(value))+('' if unit=='g' else ' ')+unit
    if components is not None and row.get('ServingSize') in ('',None):d['ServingSize']=d['NetWeight']
    from nutrition_conversion import convert_nutrition
    if d['LabelMode']=='single':d.update(convert_nutrition(d)['updates'])
    for key in ('LabelWidth_mm','LabelHeight_mm'):
        d[key]=100.0 if d[key]=='' else number(d[key],key)
        if not 20<=d[key]<=300: raise InputError('标签宽高必须在 20–300 mm 之间')
    d['TextStyles']=normalize_text_styles(d['TextStyles'])
    for k,_,_,_ in NUTRIENTS:
        if d[k]=='': d[k]=0
    for k in REQUIRED:
        if d[k] == '' and not (k=='Ingredients' and components and all(c['Ingredients'] for c in components)):
            raise InputError(f'缺少必填字段：{k}')
    for k,_,_,_ in NUTRIENTS: d[k] = round_nutrient(number(d[k],k),k)
    for k in OVERRIDES:
        if d[k] != '': d[k] = number(d[k],k)
    for k in FLAGS:
        default = k in ('ChineseNameEnabled','Prop65') or (k == 'AllergenEnabled' and any(d[x] for x in ['Contains','MayContain','AllergenCustomText'])) or (k=='ChinaNutritionEnabled' and any(d[x] not in ('',None) for x in CHINA_MAP))
        d[k] = 'YES' if flag(d[k],default) else 'NO'
    for k in FIELDS:
        if k not in [n[0] for n in NUTRIENTS] + OVERRIDES + list(PLACEMENT_DEFAULTS) + ['LabelWidth_mm','LabelHeight_mm']:
            d[k] = str(d[k])
            limit=MAX_COMPONENT_JSON if k=='Components' else 5000
            if len(d[k]) > limit: raise InputError(f'{k} 过长，最多 {limit} 字符')
    for k,default in PLACEMENT_DEFAULTS.items():
        scale=min(d['LabelWidth_mm'],d['LabelHeight_mm'])/100
        offset=(d['LabelWidth_mm']-100*scale)/2 if k=='Prop65X_mm' else (d['LabelHeight_mm']-100*scale)/2 if k=='Prop65Y_mm' else 0
        if d['LabelMode']=='combo':
            side=100*scale;combo_width=side*.22
            fallback={'Prop65X_mm':side*.04+(d['LabelWidth_mm']-side)/2,
                      'Prop65Y_mm':d['LabelHeight_mm']-side*.04-combo_width*PROP65_ASPECT,
                      'Prop65Width_mm':combo_width}[k]
        else:fallback=default*scale+offset
        d[k] = fallback if d[k] == '' else number(d[k],k)
    x,y,w=(d[k] for k in PLACEMENT_DEFAULTS)
    # Readable/aggregate combo labels and tabular/dual_column single labels redraw the warning as
    # vector content; stored image coordinates are retained for switching back, but do not govern vector layouts.
    if d['Prop65'] == 'YES' and not (
        (d['LabelMode']=='combo' and d['ComboPrintMode'] in ('readable','aggregate'))
        or (d['LabelMode']=='single' and d['SinglePrintMode'] in ('tabular','dual_column'))
    ):
        if not 2 <= w <= d['LabelWidth_mm']: raise InputError('Prop65 图片宽度必须至少 2 mm，且不能超过标签宽度')
        if x+w > d['LabelWidth_mm']+.0001 or y+w*PROP65_ASPECT > d['LabelHeight_mm']+.0001:
            raise InputError('Prop65 图片超出标签边界，请调整位置或缩小宽度')
    d['RecordStatus'] = 'confirmed'
    return d

def normalize_draft(row):
    """Normalize a partial/in-progress product draft. Only SKU is required; blank nutrients stay ''."""
    if not isinstance(row,dict): raise InputError('产品数据必须为字段对象')
    d = {k: '' if row.get(k) is None else row.get(k) for k in FIELDS}
    for k,v in row.items():
        if k not in d and not str(k).startswith('_saved'):
            d[k] = '' if v is None else v
    for k,v in list(d.items()):
        if isinstance(v,str): d[k] = v.strip()
    if not str(d.get('SKU') or '').strip():
        raise InputError('保存草稿至少需要填写 SKU')
    d['SKU'] = str(d['SKU']).strip()
    d['LabelMode'] = d.get('LabelMode') or 'single'
    if d.get('SinglePrintMode') not in ('', None):
        d['SinglePrintMode'] = str(d['SinglePrintMode']).strip()
    if d['LabelMode'] == 'single':
        from nutrition_conversion import convert_nutrition
        try:
            d.update(convert_nutrition(d)['updates'])
        except InputError:
            pass
    d['RecordStatus'] = 'draft'
    return d

def round_nutrient(value,key):
    return float(Decimal(str(value)).quantize(Decimal('1') if key=='Calories' else Decimal('0.1'),rounding=ROUND_HALF_UP))

def nutrient_text(value,key):
    rounded=round_nutrient(value,key)
    return '0' if rounded==0 else (f'{rounded:.0f}' if key=='Calories' else f'{rounded:.1f}')

def dv_text(d,key):
    override=d.get(key+'_DV','')
    if override != '': return f'{fmt(override)}%'
    reference=next(n[3] for n in NUTRIENTS if n[0]==key)
    return '' if reference is None else f'{math.floor(d[key]/reference*100+0.5)}%'

def fmt(n): return f'{float(n):.10g}'

SAMPLE = dict(zip(FIELDS,['']*len(FIELDS)))
SAMPLE.update({
    'SKU':'LY001','ProductName':'Longan Embracing Lotus Seeds','ChineseName':'桂圆抱莲子',
    'ChineseNameEnabled':'YES','NetWeight':'60g','Ingredients':'Longan, Lotus Seeds, Rice-Bran Oil',
    'Manufacturer':'Hunan Liangyuan Food Co., Ltd.',
    'Address':'Malongcun & Hepingcun, Huashi Town, Xiangtan County, Xiangtan City, Hunan Province.',
    'ProductionDateText':'See package','ShelfLife':'6 months','CountryOfOrigin':'China',
    'Storage':'Store in a dry, cool place','ServingsPerContainer':'1','ServingSize':'60g',
    'Calories':236,'TotalFat_g':6.2,'SaturatedFat_g':3.2,'TransFat_g':0,'Cholesterol_mg':0,
    'Sodium_mg':20,'TotalCarbohydrate_g':40,'DietaryFiber_g':2,'TotalSugars_g':24,
    'AddedSugars_g':0,'Protein_g':5,'VitaminD_mcg':0,'Calcium_mg':30,'Iron_mg':1,'Potassium_mg':220,
    'Prop65':'YES','Prop65Text':'','AllergenEnabled':'NO','Contains':'','MayContain':'','AllergenCustomText':'',
    'IsDemo':'YES',
    'DataNote':'版式测试。名称、配料、制造商、地址、保质期及 Calories 236、脂肪 6.2g、饱和脂肪 3.2g 来自原对话文字，均未核实；其余营养数值为测试假设。不是产品检测数据。',
})
SAMPLE.update(PLACEMENT_DEFAULTS)
