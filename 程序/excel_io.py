"""Read XLSX/UTF-8 CSV; save editable product data without touching originals."""
from io import BytesIO, StringIO
import csv
import hashlib
import json
from openpyxl import load_workbook, Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.worksheet.datavalidation import DataValidation
from schema import (FIELDS, REQUIRED, FLAGS, CHINA_MAP, HIDDEN_FIELDS, ACTIVE_NUTRIENTS, SAMPLE, InputError, normalize,
                    COMPONENT_FIELDS, MODE_PLACEMENT_FIELDS, normalize_components, EDITOR_CHOICES)

# Keep legacy fields readable, while current exports use bilingual headings.
EXPORT_FIELDS = [key for key in FIELDS if key != 'IsDemo' and key not in HIDDEN_FIELDS]
CHINESE_HEADERS = {
    'SKU':'产品编号', 'ProductName':'英文品名', 'ChineseName':'中文品名',
    'ChineseNameEnabled':'显示中文品名', 'NetWeight':'净含量（g）', 'Ingredients':'配料',
    'Manufacturer':'制造商', 'Address':'制造商地址', 'ProductionDateText':'生产日期文字',
    'ShelfLife':'保质期（months）', 'CountryOfOrigin':'原产国', 'Storage':'储存方式',
    'ServingsPerContainer':'每包装份数', 'ServingSize':'每份大小',
    'Calories':'热量（千卡）', 'TotalFat_g':'总脂肪（克）',
    'SaturatedFat_g':'饱和脂肪（克）', 'TransFat_g':'反式脂肪（克）',
    'Cholesterol_mg':'胆固醇（毫克）', 'Sodium_mg':'钠（毫克）',
    'TotalCarbohydrate_g':'总碳水化合物（克）', 'DietaryFiber_g':'膳食纤维（克）',
    'TotalSugars_g':'总糖（克）', 'AddedSugars_g':'添加糖（克）', 'Protein_g':'蛋白质（克）',
    'VitaminD_mcg':'维生素D（微克）', 'Calcium_mg':'钙（毫克）',
    'Iron_mg':'铁（毫克）', 'Potassium_mg':'钾（毫克）',
    'Prop65':'显示Prop65图片', 'Prop65Text':'Prop65文字（旧版兼容）',
    'AllergenEnabled':'显示过敏源提醒', 'Contains':'直接含有的过敏源',
    'MayContain':'可能含有的过敏源', 'AllergenCustomText':'自定义过敏源文字',
    'DataNote':'数据来源及备注（不打印）', 'Prop65X_mm':'Prop65左边距（毫米）',
    'Prop65Y_mm':'Prop65上边距（毫米）', 'Prop65Width_mm':'Prop65图片宽度（毫米）',
    'LabelWidth_mm':'标签宽度（毫米）', 'LabelHeight_mm':'标签高度（毫米）',
    'TextStyles':'文字格式设置',
    'LabelMode':'标签模式（single单品或combo组合）',
    'Components':'料包资料JSON（可改用Components表）',
    'SinglePrintMode':'单品打印版式（standard标准竖版/tabular横版/dual_column双列）',
    'ComboColumns':'组合营养表每行列数',
    'ComboPrintMode':'组合打印版式（panels原版/readable清晰打印/aggregate北美多列）',
    'SingleProp65Placement':'单品Prop65位置备份',
    'ComboProp65Placement':'组合Prop65位置备份',
    'ChinaNutritionEnabled':'启用中国每100g营养换算',
    'ChinaServingBasis':'换算依据（package整包或serving每份）',
    'ChinaEnergy_kJ_100g':'中国能量（千焦每100克）',
}
for source,target in CHINA_MAP.items():
    if target!='Calories':CHINESE_HEADERS[source]='中国'+CHINESE_HEADERS[target]+'每100克'
for key in EXPORT_FIELDS:
    if key.endswith('_DV'):
        CHINESE_HEADERS[key] = CHINESE_HEADERS[key[:-3]].split('（')[0]+'每日参考值百分比覆盖（%）'

def export_header(key):
    return key+' / '+CHINESE_HEADERS[key]

HEADER_ALIASES = {
    'sku':'SKU', '条码':'SKU', '条形码':'SKU', 'sku编号':'SKU', '货号':'SKU', '商品编号':'SKU', '产品编号':'SKU', '编码':'SKU', 'item no':'SKU', 'item number':'SKU', 'barcode':'SKU',
    '产品名称':'ProductName', '英文名称':'ProductName', '商品名称':'ProductName', '品名':'ProductName', '英文品名':'ProductName', 'product name':'ProductName', 'english name':'ProductName', 'name':'ProductName',
    '中文名称':'ChineseName', '中文品名':'ChineseName', 'chinese name':'ChineseName',
    '净重':'NetWeight', '净含量':'NetWeight', '规格':'NetWeight', '重量':'NetWeight', '净含量(g)':'NetWeight', '净含量（g）':'NetWeight', '净含量(ml)':'NetWeight', '净含量（ml）':'NetWeight', 'net weight':'NetWeight', 'weight':'NetWeight', 'net wt':'NetWeight',
    '配料表':'Ingredients', '配料':'Ingredients', '成分':'Ingredients', '成分表':'Ingredients', '原料':'Ingredients', 'ingredients':'Ingredients',
    '生产商':'Manufacturer', '厂家':'Manufacturer', '制造商':'Manufacturer', '生产企业':'Manufacturer', 'manufacturer':'Manufacturer',
    '地址':'Address', '厂家地址':'Address', '生产地址':'Address', '制造商地址':'Address', 'address':'Address',
    '生产日期':'ProductionDateText', '生产日期文字':'ProductionDateText', 'production date':'ProductionDateText',
    '保质期':'ShelfLife', '保质期(月)':'ShelfLife', '保质期（月）':'ShelfLife', 'shelf life':'ShelfLife',
    '产地':'CountryOfOrigin', '原产地':'CountryOfOrigin', '原产国':'CountryOfOrigin', 'country of origin':'CountryOfOrigin', 'origin':'CountryOfOrigin',
    '储存条件':'Storage', '贮存条件':'Storage', '保存方式':'Storage', '储存方式':'Storage', 'storage':'Storage',
    '份数':'ServingsPerContainer', '每包装份数':'ServingsPerContainer', '每盒份数':'ServingsPerContainer', 'servings per container':'ServingsPerContainer', 'servings':'ServingsPerContainer',
    '每份大小':'ServingSize', '每份食用量':'ServingSize', '食用份量':'ServingSize', 'serving size':'ServingSize',
    '热量':'Calories', '能量':'Calories', '卡路里':'Calories', 'calories':'Calories',
    '总脂肪':'TotalFat_g', '脂肪':'TotalFat_g', 'total fat':'TotalFat_g',
    '饱和脂肪':'SaturatedFat_g', 'saturated fat':'SaturatedFat_g',
    '反式脂肪':'TransFat_g', 'trans fat':'TransFat_g',
    '胆固醇':'Cholesterol_mg', 'cholesterol':'Cholesterol_mg',
    '钠':'Sodium_mg', 'sodium':'Sodium_mg',
    '总碳水化合物':'TotalCarbohydrate_g', '碳水化合物':'TotalCarbohydrate_g', 'total carbohydrate':'TotalCarbohydrate_g', 'carbs':'TotalCarbohydrate_g',
    '膳食纤维':'DietaryFiber_g', 'dietary fiber':'DietaryFiber_g', 'fiber':'DietaryFiber_g',
    '总糖':'TotalSugars_g', '糖':'TotalSugars_g', 'total sugars':'TotalSugars_g', 'sugars':'TotalSugars_g',
    '添加糖':'AddedSugars_g', 'added sugars':'AddedSugars_g', 'added sugar':'AddedSugars_g', 'includes added sugars':'AddedSugars_g',
    '蛋白质':'Protein_g', '蛋白':'Protein_g', 'protein':'Protein_g',
    '维生素d':'VitaminD_mcg', 'vitamin d':'VitaminD_mcg',
    '钙':'Calcium_mg', 'calcium':'Calcium_mg',
    '铁':'Iron_mg', 'iron':'Iron_mg',
    '钾':'Potassium_mg', 'potassium':'Potassium_mg',
    '过敏原':'Contains', '过敏源':'Contains', '含有过敏原':'Contains', '直接含有的过敏源':'Contains', 'contains':'Contains',
    '可能含有':'MayContain', '可能含有的过敏源':'MayContain', 'may contain':'MayContain',
    '备注':'DataNote', '数据备注':'DataNote', 'note':'DataNote', 'notes':'DataNote',
    '单品打印版式':'SinglePrintMode', 'single print mode':'SinglePrintMode',
}
_CHINESE_TO_FIELD = {label.strip().lower(): key for key, label in CHINESE_HEADERS.items()}

def _clean_header_token(text):
    token=str(text or '').strip()
    for suffix in ('（必填）','(必填)','（单品必填）','(单品必填)','（父表总配料为空时必填）','(父表总配料为空时必填)'):
        if token.endswith(suffix):token=token[:-len(suffix)].strip()
    return token

def resolve_header(raw_header, valid_fields=None):
    text=str(raw_header or '').strip()
    if not text:return ''
    allowed=set(valid_fields) if valid_fields is not None else set(FIELDS)
    prefix=text.split('/',1)[0].strip()
    if prefix in allowed:return prefix
    candidates=[_clean_header_token(text), _clean_header_token(prefix)]
    if '/' in text:candidates.append(_clean_header_token(text.split('/',1)[1]))
    for candidate in candidates:
        low=candidate.lower()
        mapped=HEADER_ALIASES.get(low) or _CHINESE_TO_FIELD.get(low)
        if mapped and mapped in allowed:return mapped
    return prefix

TEMPLATE_META_SHEET = '_ImportTemplate'
TEMPLATE_KIND = 'food-label-import-template-v1'
PRODUCT_CONDITIONAL_VALUES = {'Ingredients','ServingSize','ServingsPerContainer'}
PRODUCT_REQUIRED_VALUES = set(REQUIRED)-PRODUCT_CONDITIONAL_VALUES-{'ProductionDateText'}-set(CHINA_MAP.values())
COMPONENT_REQUIRED_VALUES = {'SKU','ComponentName','NetWeight'}
COMPONENT_CONDITIONAL_VALUES = {'Ingredients'}

def choice_text(value, label):
    return value+' / '+label if value else label

def excel_choice(key, value):
    if value in ('',None):return ''
    value=str(value)
    return next((choice_text(code,label) for code,label in EDITOR_CHOICES.get(key,[]) if code==value),value)

def parse_editor_choices(row):
    """Accept bilingual dropdown selections while retaining old raw English values."""
    result=dict(row)
    for key,choices in EDITOR_CHOICES.items():
        if key not in result or result[key] in ('',None):continue
        value=str(result[key]).strip()
        for code,label in choices:
            if value==choice_text(code,label):
                result[key]=code;break
        else:
            code=value.split('/',1)[0].strip()
            if any(code==option[0] for option in choices):result[key]=code
    return result

def template_header(key, component=False):
    text=component_header(key) if component else export_header(key)
    required=COMPONENT_REQUIRED_VALUES if component else PRODUCT_REQUIRED_VALUES
    conditional=COMPONENT_CONDITIONAL_VALUES if component else PRODUCT_CONDITIONAL_VALUES
    if key in required:text+='（必填）'
    elif key in conditional:text+='（父表总配料为空时必填）' if component else '（单品必填）'
    return text

def style_template_header(cell, key, component=False):
    marked=(COMPONENT_REQUIRED_VALUES|COMPONENT_CONDITIONAL_VALUES if component
            else PRODUCT_REQUIRED_VALUES|PRODUCT_CONDITIONAL_VALUES)
    cell.font=Font(name='Arial',size=11,bold=True,color='C62828' if key in marked else '24493E')
    cell.fill=PatternFill('solid',fgColor='E6F2ED')
    cell.alignment=Alignment(wrap_text=True,vertical='center')

def add_editor_validation(sheet, fields, last_row):
    for column,key in enumerate(fields,1):
        if key not in EDITOR_CHOICES:continue
        choices=[choice_text(code,label) for code,label in EDITOR_CHOICES[key]]
        validation=DataValidation(type='list',formula1='"'+','.join(choices)+'"',allow_blank=True,
                                  showDropDown=False,showErrorMessage=True,showInputMessage=True)
        validation.errorTitle='请选择下拉选项'
        validation.error='请选择列表中的选项；留空时使用软件默认。'
        validation.promptTitle=CHINESE_HEADERS.get(key,key)[:32]
        validation.prompt='与网页选项一致；英文值 / 中文说明。可留空使用默认。'
        validation.errorStyle='stop'
        sheet.add_data_validation(validation)
        letter=sheet.cell(1,column).column_letter
        validation.add(f'{letter}2:{letter}{last_row}')

def template_fields():
    # Always use the current schema, never a previously saved XLSX file.
    return [key for key in FIELDS if key not in HIDDEN_FIELDS and key not in {'IsDemo','Prop65Text','Components'} and key not in MODE_PLACEMENT_FIELDS]

COMPONENT_SHEET_FIELDS = ['SKU'] + [key for key in COMPONENT_FIELDS if key not in HIDDEN_FIELDS] + ['ExtraFields']
COMPONENT_HEADERS = {**CHINESE_HEADERS,'id':'料包编号（可留空）','ComponentName':'料包英文名称',
                     'ComponentChineseName':'料包中文名称','Ingredients':'料包配料',
                     'Contains':'料包/口味直接含有的过敏源','MayContain':'料包/口味可能含有的过敏源',
                     'NetWeight':'料包净含量（g）','ExtraFields':'扩展资料JSON（旧版兼容）'}

def component_header(key):return key+' / '+COMPONENT_HEADERS[key]

def component_values(sku, component):
    extra={key:value for key,value in component.items() if key not in COMPONENT_FIELDS or key in HIDDEN_FIELDS}
    row={**component,'SKU':sku,'ExtraFields':json.dumps(extra,ensure_ascii=False,separators=(',',':')) if extra else ''}
    return [row.get(key,'') for key in COMPONENT_SHEET_FIELDS]

def add_component_sheet(workbook, rows, example=False):
    sheet=workbook.create_sheet('Components')
    sheet.append([template_header(key,component=True) if example else component_header(key) for key in COMPONENT_SHEET_FIELDS])
    for sku,component in rows:
        values=component_values(sku,component)
        sheet.append([excel_choice(key,value) if example and key in EDITOR_CHOICES else value
                      for key,value in zip(COMPONENT_SHEET_FIELDS,values)])
    sheet.freeze_panes='D3' if example else 'D2';sheet.auto_filter.ref=sheet.dimensions;sheet.sheet_view.zoomScale=85
    widths={'SKU':22,'id':22,'ComponentName':36,'ComponentChineseName':24,'Ingredients':55,'Contains':32,'MayContain':32,'TextStyles':38,'ExtraFields':38}
    for column,key in enumerate(COMPONENT_SHEET_FIELDS,1):
        cell=sheet.cell(1,column)
        if example:style_template_header(cell,key,component=True)
        else:
            cell.font=Font(name='Arial',size=11,bold=True,color='FFFFFF')
            cell.fill=PatternFill('solid',fgColor='167366');cell.alignment=Alignment(wrap_text=True,vertical='center')
        sheet.column_dimensions[cell.column_letter].width=widths.get(key,32 if key.startswith('China') else 28)
    sheet.row_dimensions[1].height=66
    for row in sheet.iter_rows(min_row=2):
        sheet.row_dimensions[row[0].row].height=100 if example else 70
        for cell in row:
            cell.font=Font(name='Arial',size=11,color='C62828' if example else '263D34')
            cell.alignment=Alignment(wrap_text=True,vertical='top')
            if example:cell.fill=PatternFill('solid',fgColor='FFF7F5')
            if isinstance(cell.value,str):
                if len(cell.value)>32767:raise InputError('Excel料包字段过长，单个字段最多32767字符')
                cell.data_type='s'
        row[0].number_format='@'
    return sheet

def row_fingerprint(row):
    values={key:format(value,'.15g') if isinstance(value,(int,float)) and not isinstance(value,bool)
            else '' if value is None else str(value).strip() for key,value in row.items()}
    return hashlib.sha256(json.dumps(values,sort_keys=True,ensure_ascii=False).encode()).hexdigest()

def template_example(fields):
    row={key:SAMPLE.get(key,'') for key in fields}
    row.update(SKU='EXAMPLE-LY001',NetWeight=60,ShelfLife=6,LabelWidth_mm=100,LabelHeight_mm=100,
               ChinaNutritionEnabled='',ChinaServingBasis='package',
               Prop65X_mm='',Prop65Y_mm='',Prop65Width_mm='',LabelMode='single',SinglePrintMode='standard',ComboColumns='auto',ComboPrintMode='panels')
    return {key:row.get(key,'') for key in fields}

def template_combo_example(fields):
    """Four independent nutrition panels, linked by one parent SKU."""
    row={key:SAMPLE.get(key,'') for key in fields}
    row.update(SKU='EXAMPLE-CRAB210',ProductName='BUDENG Suzhou Crab Noodle',ChineseName='不等苏式蟹黄面',
               NetWeight=210,Ingredients='',Manufacturer='Dingfu Food Technology (Jiangsu) Co., Ltd.',
               Address='No. 18 Huaxi Road, Economic Development Zone, Xinghua City, Taizhou City, Jiangsu Province, China. No. 9 and 10 Seasoning Cluster Area, Development Zone',
               ProductionDateText='See package',ShelfLife='see outer package code',CountryOfOrigin='China',
               Storage='Store in a dry and cool place at room temperature',ServingsPerContainer='',ServingSize='',
               LabelWidth_mm=100,LabelHeight_mm=100,LabelMode='combo',SinglePrintMode='standard',ComboColumns='4',ComboPrintMode='readable',
               Prop65='YES',AllergenEnabled='YES',Contains='Wheat, Soy, Egg, Crustacean Shellfish (Crab)',
               ChinaNutritionEnabled='NO',ChinaServingBasis='package',Prop65X_mm='',Prop65Y_mm='',Prop65Width_mm='',
               DataNote='四个子食品组合填写示例。资料抄录自用户参考标签图片，营养值仅演示填写方式，实际产品请核对自己的检测资料。')
    for key in fields:
        if key=='Calories' or key.endswith(('_g','_mg','_mcg','_DV')):row[key]=''
    components=[
        dict(id='example-crab-topping',ComponentName='Crab meal toppings',ComponentChineseName='',NetWeight=100,
             Ingredients='Water, crab meal (crab meat, crab roe), carrot, scrambled egg (quick-freezing prepared food), crab oil (edible vegetable oil, ginger, carrot, shallot, hairy crab), chicken flavor compound seasoning, scallion oil (edible vegetable oil, onion, scallion, shallot, ginger), salted duck egg yolk, ginger, oyster sauce, rice wine, thickener, edible salt, flavor enhancer, maize oil, colour, antioxidant, flavouring agent.',
             Calories=212,TotalFat_g=18.5,Sodium_mg=862,TotalCarbohydrate_g=6.2,Protein_g=5.8),
        dict(id='example-noodles',ComponentName='Noodles',ComponentChineseName='',NetWeight=100,
             Ingredients='Wheat flour, water, cassava starch, gluten, edible salt.',
             Calories=367,TotalFat_g=.6,Sodium_mg=576,TotalCarbohydrate_g=74.6,Protein_g=14.3),
        dict(id='example-crab-vinegar',ComponentName='Crab vinegar sauce',ComponentChineseName='',NetWeight=7,
             Ingredients='Brewed vinegar (water, glutinous rice, rice, wheat bran, sugar, edible salt), water, white sugar, brewed soy sauce (water, soybeans, wheat, edible salt, sweeteners), ginger, corn flavoured sauce powder (corn, edible salt).',
             Calories=6,TotalFat_g=0,Sodium_mg=56,TotalCarbohydrate_g=1.3,Protein_g=.2),
        dict(id='example-scallion-oil',ComponentName='Scallion oil',ComponentChineseName='',NetWeight=3,
             Ingredients='Edible vegetable oil (containing antioxidant), green onions, onions, shallots, ginger.',
             Calories=27,TotalFat_g=3,Sodium_mg=0,TotalCarbohydrate_g=0,Protein_g=0),
    ]
    for component in components:
        component.update(ServingSize=f"{component['NetWeight']}g",ServingsPerContainer=1,
                         ChinaNutritionEnabled='NO',ChinaServingBasis='package')
        for key in COMPONENT_SHEET_FIELDS:
            if (key=='Calories' or key.endswith(('_g','_mg','_mcg'))) and key not in component:component[key]=0
    return {key:row.get(key,'') for key in fields},components

def export_import_template():
    fields=template_fields();example=template_example(fields);combo,components=template_combo_example(fields)
    examples=[{key:excel_choice(key,row.get(key,'')) if key in EDITOR_CHOICES else row.get(key,'') for key in fields}
              for row in (example,combo)]
    wb=Workbook();ws=wb.active;ws.title='Products'
    ws.append([template_header(key) for key in fields])
    for row in examples:ws.append([row.get(key,'') for key in fields])
    ws.freeze_panes='D3';ws.auto_filter.ref=ws.dimensions;ws.sheet_view.zoomScale=85
    widths={'SKU':22,'ProductName':38,'ChineseName':22,'Ingredients':42,'Manufacturer':38,'Address':48,'Storage':38,'DataNote':55,'TextStyles':38}
    for column,key in enumerate(fields,1):
        header=ws.cell(1,column);style_template_header(header,key)
        for row_index in (2,3):
            cell=ws.cell(row_index,column);cell.font=Font(name='Arial',size=11,color='C62828')
            cell.fill=PatternFill('solid',fgColor='FFF7F5');cell.alignment=Alignment(wrap_text=True,vertical='top')
            if isinstance(cell.value,str):cell.data_type='s'
        ws.column_dimensions[header.column_letter].width=widths.get(key,32 if key.startswith('China') else 28)
    for row_index in (2,3,4):ws.cell(row_index,1).number_format='@'
    ws.row_dimensions[1].height=66;ws.row_dimensions[2].height=132;ws.row_dimensions[3].height=132
    add_editor_validation(ws,fields,10003)
    ws.auto_filter.ref=f'A1:{ws.cell(1,len(fields)).column_letter}10003'
    component_examples=[(combo['SKU'],component) for component in components]
    component_sheet=add_component_sheet(wb,component_examples,example=True)
    component_sheet.row_dimensions[2].height=200
    add_editor_validation(component_sheet,COMPONENT_SHEET_FIELDS,80005)
    component_sheet.auto_filter.ref=f'A1:{component_sheet.cell(1,len(COMPONENT_SHEET_FIELDS)).column_letter}80005'
    component_fingerprints=[row_fingerprint(dict(zip(COMPONENT_SHEET_FIELDS,row)))
                            for row in component_sheet.iter_rows(min_row=2,values_only=True)]

    instructions=wb.create_sheet('Instructions')
    instructions.append(['填写说明','操作方法'])
    for item in [
        ('第一行','双语表头来自当前软件字段。红色表头为必填或条件必填，具体条件标在中文名后；请保留斜杠前的英文字段名，不要修改或新增空白表头。生产日期可留空默认See package，营养数字可留空按0。'),
        ('红字示例','Products第2行是单食品示例，第3行是四个子食品组合示例；Components第2–5行是该组合的四个子食品。可覆盖示例或从Products第4行、Components第6行录入。原样保留的整组示例在XLSX导入时自动跳过。'),
        ('下拉选项','与网页编辑标签资料中的选项一致。点击单元格右侧箭头选择“英文值 / 中文说明”；空白填写行也可选择。旧版纯英文值仍可导入。Contains及MayContain可自由填写多个过敏源，不限制为单选。'),
        ('每行一个产品','SKU按文本填写，保留前导零；不同产品的SKU不能重复。不要使用公式，请粘贴为数值。'),
        ('组合产品','Products仍是一SKU一行，LabelMode选择combo；Components表同SKU每个料包/口味一行（1–16个）。组合产品的整体营养区不打印，营养数值填写在Components表。修改组合示例父产品资料或任一子食品后，会导入同SKU的完整组合；更改父SKU时必须同步更改所有子食品的SKU，不会自动猜测关联。'),
        ('料包营养','Components里填写各料包/口味自己的名称、配料、可选过敏源（Contains/MayContain）、克数及每份营养。中国营养仍按每100g/100mL填写，换算使用该料包克数，不能填整套产品克数。料包id可留空，导出后会保留稳定编号。'),
        ('单品打印版式','SinglePrintMode填standard使用标准竖版（默认，适合方形贴纸）；填tabular使用FDA横版营养表（适合矮宽贴纸）；填dual_column使用FDA双列营养表（并列展示每份+整包营养）。'),
        ('清晰打印','ComboPrintMode填panels保留原版；填readable使用同页独立营养表，一款产品单页打印，支持ComboColumns（auto或1–4列）与大尺寸贴纸，每个料包各自保留完整Nutrition Facts与脚注，保留全部资料，最小字号6pt；填aggregate使用北美FDA多列合并营养表，各口味并列展示并自动适配标签纸尺寸。放不下会明确报错，请调整排版，不会自动分页。'),
        ('清晰版字体','未指定英文字体时，清晰版使用内置Liberation Sans Narrow紧凑字体；TextStyles中的font可填narrow。既有sans等字体设置仍保留。'),
        ('净含量与保质期','NetWeight只填克数，如60；ShelfLife只填月份数，如6。软件自动添加g和months。生产日期留空默认See package。'),
        ('营养含量','英文区按每份填写；留空按0。Calories为整数，其余营养含量保留一位小数，0除外。'),
        ('中国营养换算','ChinaNutritionEnabled填YES启用；留空时依据中国数值自动识别。中国字段按每100g填写，能量单位kJ；package按整包净含量、serving按ServingSize克数换算。未提供的项目使用英文区值。'),
        ('可选资料','中文品名、过敏源、%DV覆盖、Prop65坐标及文字格式等可按需要填写；Fields工作表列出说明。'),
        ('标签尺寸','LabelWidth_mm与LabelHeight_mm单位为毫米，支持20–300；留空默认100×100，80×80可填80和80。Prop65坐标及宽度留空会按尺寸自动设置；改尺寸时可清空这三项。'),
        ('重新下载','标签字段新增、调整或删除后，重新点击网页“下载导入模板”即可取得当前版本；以前的双语或纯英文Excel仍可导入。'),
        ('示例来源','单食品为原桂圆抱莲子填写示例；组合食品按用户提供的苏式蟹黄面标签抄录，并补齐为0的未提供营养项目。示例仅演示填写格式，不是产品检测结果；实际产品请填写自己的资料。'),
        ('CSV','CSV不能保留红字与示例识别信息；转为CSV前请删除参考示例行。'),
    ]:instructions.append(item)

    descriptions=wb.create_sheet('Fields');descriptions.append(['英文字段','中文说明','填写要求','填写方法'])
    nutrient_keys={key for key,_,_,_ in ACTIVE_NUTRIENTS}
    for key in fields:
        requirement='表头需保留，数值可留空（按0）' if key in nutrient_keys else '必填' if key in REQUIRED else '可选'
        help_text=''
        if key=='Ingredients':requirement='单品必填；组合可留空';help_text='组合产品的各料包配料填写在Components表。'
        if key in FLAGS:help_text='YES显示/启用，NO隐藏/关闭；留空使用软件默认。'
        if key=='NetWeight':help_text='只填克数，如60；自动添加g。'
        elif key=='ShelfLife':help_text='只填月份数，如6；自动添加months。'
        elif key=='ProductionDateText':requirement='表头需保留，可留空';help_text='留空默认See package。'
        elif key=='SKU':help_text='按文本填写，如000123，保留前导零。'
        elif key=='ServingSize':requirement='单品必填；组合可留空';help_text='例如60g，或1 pack (30g)；组合产品使用各料包每份大小。'
        elif key=='ServingsPerContainer':requirement='单品必填；组合可留空';help_text='单品按实际份数；组合产品在Components表填写各料包份数。'
        elif key.endswith('_DV'):help_text='数字百分比，如8代表8%；留空自动计算。'
        elif key in CHINA_MAP:help_text='每100g的非负数字；能量为kJ，其余单位见中文列名。留空使用英文区值。'
        elif key=='ChinaServingBasis':help_text='package：整包；serving：每份。'
        elif key=='TextStyles':help_text='可留空，在网页设置文字格式；也可保留软件导出的JSON。font可用sans、serif、mono、chinese、narrow（Liberation Sans Narrow）。'
        elif key=='LabelMode':help_text='下拉选择single：一个营养表；combo：同一标签分料包配料和多个营养表，请在Components表填写料包。'
        elif key=='SinglePrintMode':help_text='standard：标准竖版（默认，适合方形贴纸）；tabular：FDA横版（适合矮宽贴纸）；dual_column：FDA双列（每份+整包）。'
        elif key=='ComboColumns':help_text='auto自动排版，或1、2、3、4，控制组合营养表每行列数。'
        elif key=='ComboPrintMode':help_text='panels：原版（默认）；readable：同页独立营养表，最小字号6pt；aggregate：北美FDA多列合并营养表，各口味并列展示并自动适配标签纸尺寸。放不下会明确报错，不自动分页。'
        elif key in ('LabelWidth_mm','LabelHeight_mm'):help_text='20–300毫米，留空默认100。'
        elif key in ('Contains','MayContain','AllergenCustomText'):help_text='未填不占标签位置，按实际配方填写。'
        elif key=='DataNote':help_text='数据来源或内部备注，不打印在标签上。'
        elif key in nutrient_keys:help_text='每份的非负数字，不要附单位；留空按0。'
        descriptions.append([key,CHINESE_HEADERS[key],requirement,help_text])
    for sheet in (instructions,descriptions):
        sheet.freeze_panes='A2';sheet.row_dimensions[1].height=26
        for cell in sheet[1]:
            cell.font=Font(name='Arial',bold=True,color='FFFFFF');cell.fill=PatternFill('solid',fgColor='167366')
        for row in sheet.iter_rows(min_row=2):
            sheet.row_dimensions[row[0].row].height=66 if sheet==instructions else 44
            for cell in row:cell.alignment=Alignment(wrap_text=True,vertical='top');cell.font=Font(name='Arial',size=11,color='263D34')
        for letter,width in ({'A':22,'B':105} if sheet==instructions else {'A':36,'B':38,'C':34,'D':70}).items():sheet.column_dimensions[letter].width=width
    product_fingerprints=[row_fingerprint(row) for row in examples]
    meta=wb.create_sheet(TEMPLATE_META_SHEET)
    # First three cells remain compatible with v1's single-example metadata.
    meta.append([TEMPLATE_KIND,product_fingerprints[0],json.dumps(component_fingerprints),json.dumps(product_fingerprints)])
    meta.sheet_state='hidden'
    stream=BytesIO();wb.save(stream);return stream.getvalue()

def read_component_sheet(workbook, example_fingerprints=(), active_example_skus=()):
    if 'Components' not in workbook.sheetnames:return {}
    rows=workbook['Components'].iter_rows(values_only=True)
    first=next(rows,())
    headers=[str(value or '').strip().split('/',1)[0].strip() for value in first]
    while headers and not headers[-1]:headers.pop()
    if not headers:return {}
    if len(set(headers))!=len(headers) or '' in headers:raise InputError('Components表头有重复字段或空白列')
    missing=[key for key in ('SKU','ComponentName','NetWeight') if key not in headers]
    if missing:raise InputError('Components表头缺少：'+', '.join(missing))
    unknown=[key for key in headers if key not in COMPONENT_FIELDS+['SKU','ExtraFields']]
    if unknown:raise InputError('Components表无法识别字段：'+', '.join(unknown))
    pending=[];active_skus=set(active_example_skus)
    for index,values in enumerate(rows,2):
        if index>80001+len(example_fingerprints):raise InputError('Components表最多80000个料包')
        if not any(value is not None and str(value).strip() for value in values):continue
        if any(isinstance(value,str) and value.startswith('=') for value in values):
            raise InputError(f'Components第{index}行包含公式，请先粘贴为数值再导入')
        raw=dict(zip(headers,values));is_example=row_fingerprint(raw) in example_fingerprints
        sku=str(raw.pop('SKU',None) or '').strip()
        if not sku:raise InputError(f'Components第{index}行缺少SKU')
        if not is_example:active_skus.add(sku)
        extra=raw.pop('ExtraFields','')
        try:
            extra=json.loads(extra) if extra else {}
            if not isinstance(extra,dict) or set(extra)&(set(COMPONENT_FIELDS)-HIDDEN_FIELDS):raise ValueError()
        except (TypeError,ValueError):raise InputError(f'Components第{index}行扩展资料JSON无效')
        pending.append((sku,parse_editor_choices({**extra,**raw}),is_example))
    grouped={}
    for sku,raw,is_example in pending:
        if is_example and sku not in active_skus:continue
        grouped.setdefault(sku,[]).append(raw)
        if len(grouped[sku])>16:raise InputError(f'Components中的SKU {sku}最多16个料包')
    if sum(map(len,grouped.values()))>80000:raise InputError('Components表最多80000个料包')
    return grouped

def import_products(data, kind='xlsx'):
    example_fingerprints=set();component_groups={}
    if kind=='csv':
        try: rows=list(csv.reader(StringIO(data.decode('utf-8-sig'))))
        except UnicodeDecodeError: raise InputError('CSV 请保存为 UTF-8 编码')
    elif kind=='xlsx':
        try:
            wb=load_workbook(BytesIO(data),read_only=True,data_only=False)
            if 'Products' not in wb.sheetnames: raise InputError('Excel 必须有 Products 工作表')
            if TEMPLATE_META_SHEET in wb.sheetnames:
                meta=next(wb[TEMPLATE_META_SHEET].iter_rows(max_row=1,values_only=True),())
                if len(meta)>=2 and meta[0]==TEMPLATE_KIND:
                    example_fingerprints.add(meta[1])
                    if len(meta)>=4 and meta[3]:
                        try:
                            fingerprints=json.loads(meta[3])
                            if isinstance(fingerprints,list):example_fingerprints.update(fp for fp in fingerprints if isinstance(fp,str))
                        except (ValueError,TypeError):pass
            component_examples=[]
            if example_fingerprints and len(meta)>=3 and meta[2]:
                try:
                    component_examples=json.loads(meta[2])
                    if not isinstance(component_examples,list):component_examples=[]
                except (ValueError,TypeError):pass
            rows=[]
            for index,row in enumerate(wb['Products'].iter_rows(values_only=True)):
                if index>10000+len(example_fingerprints): raise InputError('一次最多导入 10000 行')
                if any(isinstance(x,str) and x.startswith('=') for x in row):
                    raise InputError(f'Excel 第 {index+1} 行包含公式，请先粘贴为数值再导入')
                rows.append(list(row))
            parent_headers=[resolve_header(h) for h in rows[0]] if rows else []
            while parent_headers and not parent_headers[-1]:parent_headers.pop()
            active_example_skus={str(raw.get('SKU') or '').strip()
                                 for raw in (dict(zip(parent_headers,values)) for values in rows[1:])
                                 if any(value is not None and str(value).strip() for value in raw.values())
                                 and row_fingerprint(raw) not in example_fingerprints}
            component_groups=read_component_sheet(wb,component_examples,active_example_skus)
            wb.close()
        except InputError: raise
        except Exception: raise InputError('无法读取 XLSX，请使用模板中的 Products 表')
    else: raise InputError('只支持 .xlsx 和 UTF-8 .csv')
    if not rows: raise InputError('文件为空')
    headers=[resolve_header(h) for h in rows[0]]
    while headers and not headers[-1]: headers.pop()
    if len(set(headers))!=len(headers) or '' in headers: raise InputError('表头有重复字段或空白列')
    missing=[k for k in REQUIRED if k not in headers]
    if missing: raise InputError('表头缺少：'+', '.join(missing))
    unknown=[k for k in headers if k not in FIELDS]
    if unknown: raise InputError('无法识别字段：'+', '.join(unknown)+'。请使用模板列名。')
    products=[]; errors=[]; seen=set()
    for i,values in enumerate(rows[1:],2):
        if not any(v is not None and str(v).strip() for v in values): continue
        raw=dict(zip(headers,values))
        sku=str(raw.get('SKU') or '').strip()
        if row_fingerprint(raw) in example_fingerprints and sku not in component_groups:continue
        raw=parse_editor_choices(raw)
        try:
            sku=str(raw.get('SKU') or '').strip()
            if sku in component_groups:
                if raw.get('LabelMode')!='combo':raise InputError('Components表的料包只能关联LabelMode为combo的产品：'+sku)
                if raw.get('Components') not in ('',None):
                    if normalize_components(raw['Components'],raw)!=normalize_components(component_groups[sku],raw):
                        raise InputError('料包JSON与Components表不一致，请仅使用一种填写方式')
                raw['Components']=component_groups[sku]
            elif raw.get('LabelMode')=='combo' and raw.get('Components') in ('',None):
                raise InputError('组合产品需要Components表中同SKU的子食品。请同步修改Products与Components的SKU，保持父产品和所有子食品编号一致。')
            row=normalize(raw)
            if len(products)>=10000:raise InputError('一次最多导入 10000 行')
            if row['SKU'] in seen: raise InputError('SKU 重复：'+row['SKU'])
            seen.add(row['SKU']); products.append(row)
        except InputError as e: errors.append(f'第 {i} 行：{e}')
    orphaned=set(component_groups)-seen
    if orphaned:errors.append('Components中的SKU没有对应Products产品：'+', '.join(sorted(orphaned)[:20])+'。请同步修改Products与Components的SKU，保持父产品和所有子食品编号一致。')
    if errors: raise InputError('\n'.join(errors[:20]))
    if not products: raise InputError('模板未填写实际产品，请覆盖红字示例或从示例下方空白行录入后再导入。' if example_fingerprints else 'Products 表未填写产品行')
    return products

def _values_equal(a, b):
    if a in ('',None) and b in ('',None):return True
    if isinstance(a,(int,float)) and not isinstance(a,bool) and isinstance(b,(int,float)) and not isinstance(b,bool):
        return float(a)==float(b)
    return str(a).strip()==str(b).strip()

def diff_import_products(imported_rows, existing_products):
    """Compare imported rows by SKU against existing saved products.

    Blank cells in imported rows preserve existing non-empty values instead of wiping them out.
    """
    existing_by_sku={}
    for product in (existing_products or []):
        sku=str(product.get('SKU') or '').strip()
        if sku:existing_by_sku[sku]=product
    compare_fields=[key for key in FIELDS if key!='IsDemo' and key not in HIDDEN_FIELDS]
    items=[];counts={'new':0,'changed':0,'unchanged':0}
    for row in (imported_rows or []):
        sku=str(row.get('SKU') or '').strip()
        existing=existing_by_sku.get(sku)
        if existing is None:
            merged=dict(row)
            status='new'
            changes=[]
            existing_id=None
            existing_revision=None
        else:
            merged=dict(row)
            for key in FIELDS:
                if merged.get(key) in ('',None) and existing.get(key) not in ('',None):
                    merged[key]=existing[key]
            changes=[]
            for key in compare_fields:
                old_val=existing.get(key,'')
                new_val=merged.get(key,'')
                if not _values_equal(old_val,new_val):
                    changes.append({'field':key,'label':CHINESE_HEADERS.get(key,key),'old':old_val,'new':new_val})
            status='changed' if changes else 'unchanged'
            existing_id=existing.get('id')
            existing_revision=existing.get('revision')
        counts[status]+=1
        items.append({
            'sku':sku,
            'status':status,
            'changes':changes,
            'merged':merged,
            'existingId':existing_id,
            'existingRevision':existing_revision,
        })
    return {
        'summary':{'total':len(items),**counts},
        'items':items,
        'products':[item['merged'] for item in items],
    }

def export_products(rows):
    if not rows: raise InputError('没有产品可以保存')
    wb=Workbook();ws=wb.active;ws.title='Products';ws.append([export_header(k) for k in EXPORT_FIELDS])
    seen=set();components=[]
    for i,row in enumerate(rows,1):
        try: row=normalize(row)
        except InputError as e: raise InputError(f'第 {i} 款：{e}') from e
        if row['SKU'] in seen: raise InputError('SKU 重复：'+row['SKU'])
        seen.add(row['SKU'])
        if row['LabelMode']=='combo':
            components.extend((row['SKU'],component) for component in json.loads(row['Components']))
            # Keep the readable sheet as the single editing source, preventing stale JSON conflicts.
            row['Components']=''
        ws.append([row.get(k,'') for k in EXPORT_FIELDS])
    # Literal text must remain literal, even if it begins with =.
    for row in ws:
        for cell in row:
            if isinstance(cell.value,str): cell.data_type='s'
    ws.freeze_panes='D2';ws.auto_filter.ref=ws.dimensions
    for cell in ws[1]:
        cell.font=Font(bold=True,color='FFFFFF');cell.fill=PatternFill('solid',fgColor='293B46')
    for col in ws.columns:
        ws.column_dimensions[col[0].column_letter].width=26
        for cell in col: cell.alignment=Alignment(wrap_text=True,vertical='top')
    ws.row_dimensions[1].height=60
    for i in range(2,len(rows)+2): ws.row_dimensions[i].height=70
    add_component_sheet(wb,components)
    stream=BytesIO();wb.save(stream);return stream.getvalue()
