"""One vector display list powers both SVG preview and physical-size PDF."""
from pathlib import Path
from io import BytesIO
from html import escape
import base64
import json
import re
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from schema import (normalize, flag, fmt, round_nutrient, nutrient_text, dv_text, InputError,
                    PROP65_ASPECT, ACTIVE_NUTRIENTS, parse_servings_number, servings_line_text)
from reportlab.lib.utils import ImageReader
try:
    import zhconv
except ImportError:
    zhconv=None

_TRADITIONAL_TEXT_FIELDS=(
    'ChineseName','ProductName','Ingredients','Manufacturer','Address','Storage',
    'CountryOfOrigin','ProductionDateText','Contains','MayContain',
    'AllergenCustomText','Prop65Text','ServingSize','ServingsPerContainer',
)
_TRADITIONAL_COMPONENT_FIELDS=(
    'ComponentName','ComponentChineseName','Ingredients','Contains','MayContain',
    'ServingSize','ServingsPerContainer',
)

_FOOD_TRADITIONAL_PHRASES=(
    ('热干面','熱乾麵'),('冻干','凍乾'),('风干','風乾'),('烘干','烘乾'),('晒干','曬乾'),
    ('饼干','餅乾'),('果干','果乾'),('肉干','肉乾'),('豆干','豆乾'),('香干','香乾'),
    ('豆腐干','豆腐乾'),('鱼干','魚乾'),('虾干','蝦乾'),('梅干','梅乾'),('笋干','筍乾'),
    ('菜干','菜乾'),('干果','乾果'),('干脆','乾脆'),('干贝','乾貝'),('干酪','乾酪'),
    ('干拌','乾拌'),('干锅','乾鍋'),('干辣椒','乾辣椒'),('干香菇','乾香菇'),('干木耳','乾木耳'),
    ('葡萄干','葡萄乾'),('芒果干','芒果乾'),('牛肉干','牛肉乾'),('猪肉干','豬肉乾'),
    ('桂圆干','桂圓乾'),('荔枝干','荔枝乾'),('萝卜干','蘿蔔乾'),
    ('蟹黄面','蟹黃麵'),('拉面','拉麵'),('拌面','拌麵'),('炒面','炒麵'),('汤面','湯麵'),
    ('干面','乾麵'),('挂面','掛麵'),('方便面','方便麵'),('泡面','泡麵'),('凉面','涼麵'),
    ('刀削面','刀削麵'),('荞麦面','蕎麥麵'),('阳春面','陽春麵'),('牛肉面','牛肉麵'),
    ('炸酱面','炸醬麵'),('担担面','擔擔麵'),('油泼面','油潑麵'),('手工面','手工麵'),
    ('手擀面','手擀麵'),('宽面','寬麵'),('细面','細麵'),('小面','小麵'),('意面','意麵'),
    ('乌冬面','烏冬麵'),('面条','麵條'),('面粉','麵粉'),('面筋','麵筋'),('面包','麵包'),
    ('面饼','麵餅'),('面皮','麵皮'),('面点','麵點'),('面食','麵食'),('面糊','麵糊'),
    ('面衣','麵衣'),('挂浆','掛漿'),('谷物','穀物'),('五谷','五穀'),('杂谷','雜穀'),
    ('台式','臺式'),('台湾','臺灣'),
)

def to_traditional_chinese(text):
    s=str(text)
    if not s or zhconv is None or not any(ord(c)>127 for c in s): return s
    for simp,trad in _FOOD_TRADITIONAL_PHRASES:
        if simp in s: s=s.replace(simp,trad)
    return zhconv.convert(s,'zh-hant')

def _to_traditional_label_data(d):
    out=dict(d)
    for k in _TRADITIONAL_TEXT_FIELDS:
        if isinstance(out.get(k),str) and out[k]:
            out[k]=to_traditional_chinese(out[k])
    if isinstance(out.get('Components'),list):
        comps=[]
        for comp in out['Components']:
            if isinstance(comp,dict):
                c=dict(comp)
                for ck in _TRADITIONAL_COMPONENT_FIELDS:
                    if isinstance(c.get(ck),str) and c[ck]:
                        c[ck]=to_traditional_chinese(c[ck])
                comps.append(c)
            else:
                comps.append(comp)
        out['Components']=comps
    return out

ROOT=Path(__file__).parent
MM=72/25.4
SIZE=100*MM
FONT_FILES={'Chinese':'NotoSansSC.ttf','ChineseBold':'NotoSansSC-Bold.ttf',
            'LabelSans':'LiberationSans-Regular.ttf','LabelSansBold':'LiberationSans-Bold.ttf',
            'LabelSerif':'LiberationSerif-Regular.ttf','LabelSerifBold':'LiberationSerif-Bold.ttf',
            'LabelMono':'LiberationMono-Regular.ttf','LabelMonoBold':'LiberationMono-Bold.ttf'}
FONT_FILES.update({'LabelNarrow':'LiberationSansNarrow-Regular.ttf','LabelNarrowBold':'LiberationSansNarrow-Bold.ttf'})
for name,filename in FONT_FILES.items():
    pdfmetrics.registerFont(TTFont(name,str(ROOT/'assets'/filename)))
PROP_IMAGE=ROOT/'assets/prop65-warning.png'

def font_for(text,bold=False,family="sans"):
    if family=='chinese' or any(ord(c)>127 for c in text): return 'ChineseBold' if bold else 'Chinese'
    base={'sans':'LabelSans','serif':'LabelSerif','mono':'LabelMono','narrow':'LabelNarrow'}[family]
    return base+'Bold' if bold else base

def width(text,size,bold=False,family="sans"):
    return pdfmetrics.stringWidth(text,font_for(text,bold,family),size)

def wrap_runs(runs,size,max_width,family="sans"):
    lines=[]; line=[]; used=0
    for text,bold in runs:
        for token in re.findall(r'\n|[^\S\n]+|[^\s]+',str(text)):
            if token == '\n':
                lines.append(line);line=[];used=0;continue
            w=width(token,size,bold,family)
            if used+w > max_width and line:
                lines.append(line);line=[];used=0
            if not line and token.isspace(): continue
            # Long unbroken tokens are split, including long Chinese text.
            if w>max_width:
                for c in token:
                    cw=width(c,size,bold,family)
                    if used+cw>max_width and line:
                        lines.append(line);line=[];used=0
                    line.append((c,bold));used+=cw
            else:
                line.append((token,bold));used+=w
    if line: lines.append(line)
    return lines

class Drawing:
    def __init__(self): self.ops=[]; self.field=""; self.family="sans";self.netweight=""
    def text(self,x,y,text,size,bold=False,align='left'):
        text=to_traditional_chinese(text)
        if align=='right': x-=width(text,size,bold,self.family)
        self.ops.append(('text',x,y,text,size,bold,self.family,self.field))
    def line(self,x,y,x2,y2,thick=.35): self.ops.append(('line',x,y,x2,y2,thick))
    def rect(self,x,y,w,h): self.ops.append(('rect',x,y,w,h,.7))
    def image(self,x,y,w,h): self.ops.append(('image',x,y,w,h))
    def paragraph(self,x,y,runs,size,max_width,leading):
        for line in wrap_runs(runs,size,max_width,self.family):
            pos=x
            for token,bold in line:
                original=self.field
                if original in ('ProductName','ChineseName') and token==self.netweight:self.field='NetWeight'
                self.text(pos,y,token,size,bold);self.field=original;pos+=width(token,size,bold,self.family)
            y+=leading
        return y


def _styled_runs(styles,key,runs,default_size,max_width):
    """Apply saved physical-point typography to a combination-label field."""
    item=styles.get(key,{})
    family=item.get('font','sans');size=item.get('size',default_size)
    if 'bold' in item:runs=[(text,item['bold']) for text,_ in runs]
    mode=item.get('mode','multi')
    if mode=='single':
        runs=[(str(text).replace('\n',' '),bold) for text,bold in runs]
        natural=sum(width(text,size,bold,family) for text,bold in runs)
        if natural>max_width:size*=max_width*.999/natural
    return runs,size,family,mode


def _combo_nutrition(component,styles,x,top,w,h,factor):
    """An independent, vector Nutrition Facts table in physical coordinates.

    The same nutrient rows as the single-food table are retained. Each panel
    owns its nutrition and field identifiers; no package totals are reused.
    """
    panel=Drawing();prefix='Components.'+component['id']+'.'
    base=w/(38*MM);unit=base*factor
    pad=max(1.3,3.2*unit);a=x+pad;b=x+w-pad;inner=b-a;y=top+pad
    panel.rect(x,top,w,h)
    def line_text(key,runs,default_size,available=None,right=False):
        nonlocal y
        available=available or inner
        runs,size,family,mode=_styled_runs(styles,key,runs,default_size*base,available)
        size*=factor
        if mode=='single' or key in ('NutritionTitle','Calories','DailyValueHeader'):
            natural=sum(width(t,size,bo,family) for t,bo in runs)
            if natural>available:size*=available/natural
            lines=[runs]
        else:lines=wrap_runs(runs,size,available,family)
        panel.field=prefix+key;panel.family=family
        y+=max(size*.8,max(pdfmetrics.getAscent(font_for(t,bo,family),size) for t,bo in runs)+.5)
        first=y
        for index,line in enumerate(lines):
            pos=b-sum(width(t,size,bo,family) for t,bo in line) if right else a
            for text,bold in line:
                panel.text(pos,y,text,size,bold);pos+=width(text,size,bold,family)
            if index<len(lines)-1:y+=size*1.3
        return size,first
    line_text('NutritionTitle',[('Nutrition Facts',True)],15.3);y+=max(.6,3.5*unit)
    line_text('ServingsPerContainer',[(servings_line_text(component['ServingsPerContainer']),False)],7)
    y+=max(.6,3.5*unit)
    size,first=line_text('ServingSize',[('Serving size',True)],8,inner*.64)
    serving=component['ServingSize'];bold=styles.get('ServingSize',{}).get('bold',True)
    panel.text(b,first,serving,min(size,inner*.34/max(width(serving,1,bold,panel.family),.01)),bold,'right')
    thickness=max(72/300,5*unit)
    y+=max(1,size*.25+.6+thickness/2);panel.line(a,y,b,y,thickness);y+=thickness/2+max(.7,5*unit)
    line_text('Calories',[('Amount per serving',True)],6);y+=max(.6,3*unit)
    size,first=line_text('Calories',[('Calories',True)],16,inner*.64)
    calories=nutrient_text(component['Calories'],'Calories');bold=styles.get('Calories',{}).get('bold',True)
    panel.text(b,first,calories,min(size*19/16,inner*.34/max(width(calories,1,bold,panel.family),.01)),bold,'right')
    thickness=max(72/300,3.5*unit)
    y+=max(1,size*.25+.6+thickness/2);panel.line(a,y,b,y,thickness);y+=thickness/2+max(.7,4*unit)
    line_text('DailyValueHeader',[('% Daily Value*',True)],6.4,right=True);y+=max(.6,4*unit)
    rows=[('Total Fat','TotalFat_g','g',True,0),('Saturated Fat','SaturatedFat_g','g',False,5),('Trans Fat','TransFat_g','g',False,5),('Cholesterol','Cholesterol_mg','mg',True,0),('Sodium','Sodium_mg','mg',True,0),('Total Carbohydrate','TotalCarbohydrate_g','g',True,0),('Dietary Fiber','DietaryFiber_g','g',False,5),('Total Sugars','TotalSugars_g','g',False,5),('Added Sugars','AddedSugars_g','g',False,10),('Protein','Protein_g','g',True,0),('Vitamin D','VitaminD_mcg','mcg',False,0),('Calcium','Calcium_mg','mg',False,0),('Iron','Iron_mg','mg',False,0),('Potassium','Potassium_mg','mg',False,0)]
    for name,key,unit_name,bold,indent in rows:
        indent*=unit
        runs=[(f"Includes {nutrient_text(component[key],key)}{unit_name} Added Sugars",False)] if key=='AddedSugars_g' else [(name+' ',bold),(nutrient_text(component[key],key)+unit_name,False)]
        dv=dv_text(component,key)
        default=6.5 if key in ('VitaminD_mcg','Calcium_mg','Iron_mg','Potassium_mg') else 6.8
        runs,size,family,mode=_styled_runs(styles,key,runs,default*base,inner-indent)
        size*=factor
        dv_runs,dvsize,dvfamily,_=_styled_runs(styles,key+'_DV',[(dv,bold)],size,inner*.24)
        # Component DV overrides and their typography are independent as well.
        dvbold=dv_runs[0][1]
        if key+'_DV' in styles:dvsize*=factor
        if dv:dvsize=min(dvsize,inner*.24/max(width(dv,1,dvbold,dvfamily),.01))
        available=inner-indent-(width(dv,dvsize,dvbold,dvfamily)+max(.8,4*unit) if dv else 0)
        natural=sum(width(t,size,bo,family) for t,bo in runs)
        if mode=='single' or key not in styles:
            if natural>available:size*=available/natural
            lines=[runs]
        else:lines=wrap_runs(runs,size,available,family)
        panel.field=prefix+key;panel.family=family
        y+=max(size*.76,max(pdfmetrics.getAscent(font_for(t,bo,family),size) for t,bo in runs)+.5)
        first=y
        for index,line in enumerate(lines):
            pos=a+indent
            for text,bo in line:
                panel.text(pos,y,text,size,bo);pos+=width(text,size,bo,family)
            if index<len(lines)-1:y+=size*1.3
        panel.field=prefix+(key+'_DV' if key+'_DV' in component else key);panel.family=dvfamily
        if dv:panel.text(b,first,dv,dvsize,dvbold,'right')
        thickness=max(72/300,4*unit) if key=='Protein_g' else 72/300
        descent=max(abs(pdfmetrics.getDescent(font_for(t,bo,family),size)) for t,bo in runs)
        y+=descent+.6+thickness/2;panel.line(a,y,b,y,thickness);y+=thickness/2+.5
    y+=max(.5,1.5*unit)
    foot='* The % Daily Value (DV) tells you how much a nutrient in a serving of food contributes to a daily diet. 2,000 calories a day is used for general nutrition advice.'
    size,_=line_text('NutritionFootnote',[(foot,False)],5.5)
    return panel,y+size*.25+pad<=top+h


def combo_layout(d):
    """Fit shared information above independently identified component panels."""
    components=json.loads(d['Components']);styles=json.loads(d['TextStyles']);warnings=[]
    out=Drawing();out.netweight=d['NetWeight']
    page_w=d['LabelWidth_mm']*MM;page_h=d['LabelHeight_mm']*MM
    margin=max(2*MM,min(4*MM,min(page_w,page_h)*.04));gap=max(1.2*MM,min(page_w,page_h)*.014)
    usable_w=page_w-2*margin;usable_h=page_h-2*margin
    if usable_w<15*MM or usable_h<25*MM:raise InputError('组合标签空间不足，请增大标签尺寸')
    scale=min(d['LabelWidth_mm'],d['LabelHeight_mm'])/100
    chunks=[]
    def add(key,runs,default_size=7.6,extra_gap=1.5,field_styles=None):
        own_styles=field_styles if field_styles is not None else styles
        shortkey=key.split('.')[-1]
        runs,size,family,_=_styled_runs(own_styles,shortkey,runs,default_size*scale,usable_w)
        chunks.append((key,runs,size,family,extra_gap*scale))
    add('ProductName',[(d['ProductName']+' '+d['NetWeight'],True)],9.2,2)
    if flag(d['ChineseNameEnabled']) and d['ChineseName']:add('ChineseName',[(d['ChineseName']+' '+d['NetWeight'],True)],9.2,2)
    add('Ingredients',[('Ingredients:',True)],7.7,.8)
    for component in components:
        prefix='Components.'+component['id']+'.'
        own_styles=json.loads(component['TextStyles'])
        add(prefix+'ComponentName',[('['+component['ComponentName']+']',True)],7.6,.2,own_styles)
        if component['ComponentChineseName'] and flag(d['ChineseNameEnabled']):
            add(prefix+'ComponentChineseName',[(component['ComponentChineseName'],True)],7.3,.2,own_styles)
        comp_contains=(component.get('Contains') or '').strip()
        comp_may=(component.get('MayContain') or '').strip()
        has_allergen=bool(comp_contains or comp_may)
        add(prefix+'Ingredients',[(component['Ingredients'],False)],7.5,.3 if has_allergen else 1.3,own_styles)
        if comp_contains:
            add(prefix+'Contains',[('Contains: ',True),(comp_contains,True)],7.3,.3 if comp_may else 1.3,own_styles)
        if comp_may:
            add(prefix+'MayContain',[('May contain: ',True),(comp_may,True)],7.3,1.3,own_styles)
        if component['SaturatedFat_g']+component['TransFat_g']>component['TotalFat_g']+.11:
            warnings.append(component['ComponentName']+'：请核对脂肪分项，合计高于总脂肪。')
        if component['TotalSugars_g']>component['TotalCarbohydrate_g']:
            warnings.append(component['ComponentName']+'：请核对糖和碳水化合物数据。')
        if component['AddedSugars_g']>component['TotalSugars_g']:
            warnings.append(component['ComponentName']+'：请核对添加糖和总糖数据。')
    if flag(d['AllergenEnabled']):
        for label,key in [('Contains: ','Contains'),('May contain: ','MayContain'),('','AllergenCustomText')]:
            if d[key]:add(key,[(label,True),(d[key],True)])
    for label,key in [('Manufactured By: ','Manufacturer'),('Address: ','Address'),('Date of Produced: ','ProductionDateText'),('Shelf Life: ','ShelfLife'),('Country of Origin: ','CountryOfOrigin'),('','Storage')]:
        add(key,[(label,True),(d[key],key=='Storage')],7.5,1.2)
    image_rect=None
    if flag(d['Prop65']):
        ix,iy,iw=(d[k]*MM for k in ('Prop65X_mm','Prop65Y_mm','Prop65Width_mm'))
        image_rect=(ix,iy,iw,iw*PROP65_ASPECT)
    options=[]
    # Different information/table splits are assessed using actual glyph sizes.
    # The maximum of the minimum readable size selects the automatic layout.
    cols_setting=d.get('ComboColumns','auto')
    columns=range(1,min(4,len(components))+1) if cols_setting=='auto' else [int(cols_setting)]
    for top_fraction in (.34,.39,.44,.49,.54,.59,.64,.69):
        area_h=usable_h*top_fraction
        selected=None
        for factor in (1,.95,.9,.85,.8,.75,.7,.65,.6,.55,.5,.45,.4,.35,.3):
            height=sum(len(wrap_runs(runs,size*factor,usable_w,family))*size*factor*1.26+extra for key,runs,size,family,extra in chunks)
            if height<=area_h:
                selected=factor;break
        if selected is None:continue
        info_smallest=min(size*selected for _,_,size,_,_ in chunks)
        # A deliberately configured tiny size is allowed, as in the single
        # label; automatic fitting may not shrink it still further.
        if any(size*selected<min(1.8,size)-.0001 for _,_,size,_,_ in chunks):continue
        common=Drawing();common.netweight=d['NetWeight'];y=margin
        for key,runs,size,family,extra in chunks:
            common.field=key;common.family=family
            y+=max(pdfmetrics.getAscent(font_for(text,bold,family),size*selected) for text,bold in runs)
            lines=wrap_runs(runs,size*selected,usable_w,family)
            for index,line in enumerate(lines):
                pos=margin
                for text,bold in line:
                    field=common.field
                    if field in ('ProductName','ChineseName') and text==common.netweight:common.field='NetWeight'
                    common.text(pos,y,text,size*selected,bold);common.field=field
                    pos+=width(text,size*selected,bold,family)
                if index<len(lines)-1:y+=size*selected*1.26
            y+=size*selected*.26+extra
        # A manually placed Prop65 image is an obstacle. Use the complete
        # region, its upper region, or the unobstructed side, never move it.
        grid_top=y+gap;grid_bottom=page_h-margin
        regions=[(margin,grid_top,usable_w,grid_bottom-grid_top)]
        if image_rect:
            ix,iy,iw,ih=image_rect
            if grid_top<iy+ih and grid_bottom>iy:
                regions=[(margin,grid_top,usable_w,iy-gap-grid_top),
                         (max(margin,ix+iw+gap),grid_top,page_w-margin-max(margin,ix+iw+gap),grid_bottom-grid_top),
                         (margin,grid_top,min(page_w-margin,ix-gap)-margin,grid_bottom-grid_top)]
            if any(op[0]=='text' and _text_overlaps(op,image_rect) for op in common.ops):continue
        for rx,ry,rw,rh in regions:
            if rw<=0 or rh<=0:continue
            for col_count in columns:
                rows=(len(components)+col_count-1)//col_count
                panel_w=(rw-gap*(col_count-1))/col_count;panel_h=(rh-gap*(rows-1))/rows
                if panel_w<9*MM or panel_h<18*MM:continue
                panel_ops=[];smallest=info_smallest;fits=True;factors=[];names=[]
                for component in components:
                    own_styles=json.loads(component['TextStyles'])
                    name_runs,name_size,name_family,name_mode=_styled_runs(own_styles,'ComponentName',[(component['ComponentName'],True)],6.6*scale,panel_w)
                    name_size*=selected
                    # Reserve the same title height for every table in a row.
                    # Names stay subordinate to the product heading.
                    while len(wrap_runs(name_runs,name_size,panel_w,name_family))>2 and name_size>1.8:name_size*=.9
                    name_lines=wrap_runs(name_runs,name_size,panel_w,name_family)
                    names.append((name_runs,name_size,name_family,len(name_lines)*name_size*1.22+.9))
                for index,component in enumerate(components):
                    px=rx+(index%col_count)*(panel_w+gap);py=ry+(index//col_count)*(panel_h+gap)
                    own_styles=json.loads(component['TextStyles'])
                    name_runs,name_size,name_family,_=names[index]
                    row_start=(index//col_count)*col_count
                    heading_h=max(item[3] for item in names[row_start:row_start+col_count])
                    heading=Drawing();heading.field='Components.'+component['id']+'.ComponentName';heading.family=name_family
                    heading.paragraph(px,py+name_size*.85,name_runs,name_size,panel_w,name_size*1.22)
                    chosen=None
                    for factor in (1,.95,.9,.85,.8,.75,.7,.65,.6,.55,.5,.45,.4,.35,.3,.25):
                        nutrition,ok=_combo_nutrition(component,own_styles,px,py+heading_h,panel_w,panel_h-heading_h,factor)
                        if ok:chosen=nutrition;factors.append(factor);break
                    if chosen is None:fits=False;break
                    text_ops=[op for op in chosen.ops if op[0]=='text' and op[3].strip()]
                    sizes=[op[4] for op in text_ops]
                    component_smallest=min(name_size,*sizes)
                    font_too_small=name_size<min(1.5,own_styles.get('ComponentName',{}).get('size',1.5))-.0001
                    for op in text_ops:
                        key=op[-1].split('.')[-1]
                        item=own_styles.get(key,own_styles.get(key[:-3],{}) if key.endswith('_DV') else {})
                        if op[4]<min(1.5,item.get('size',1.5))-.0001:font_too_small=True;break
                    if font_too_small:fits=False;break
                    smallest=min(smallest,component_smallest)
                    panel_ops.extend(heading.ops);panel_ops.extend(chosen.ops)
                if fits:
                    # Prefer fewer rows only after comparing actual legibility.
                    balanced_size=1/(.65/smallest+.35/info_smallest)
                    options.append((balanced_size,smallest,-rows,selected,col_count,common.ops+panel_ops,min(factors)))
    if not options:raise InputError('组合标签内容无法装入当前尺寸，请精简配料、减小字号或增大标签尺寸；也可调整 Prop65 图片位置与大小')
    best=max(options,key=lambda item:(item[0],item[2]));_,smallest,_,info_factor,col_count,ops,nutrition_factor=best
    out.ops=ops
    if info_factor<1:warnings.append(f'组合标签资料已自动缩小至设置字号的 {info_factor:.0%}，以适应标签。')
    if nutrition_factor<1:warnings.append(f'组合营养栏已自动缩小至设置字号的 {nutrition_factor:.0%}，以保留行间留白。')
    if cols_setting=='auto':warnings.append(f'组合营养栏自动排为 {col_count} 列，按组成食品顺序显示。')
    if smallest<5:warnings.append(f'当前最小文字为 {smallest:.2f} pt；300 dpi 打印时需试印确认。可增大标签尺寸或减少同张标签的组成食品。')
    if image_rect:out.image(*image_rect)
    warnings.extend(_soft_warnings(d,components))
    return out,warnings


def _text_overlaps(op,rect):
    _,x,y,text,size,bold,family,key=op
    ix,iy,iw,ih=rect
    ascent,descent=pdfmetrics.getAscentDescent(font_for(text,bold,family),size)
    return bool(text.strip() and x<ix+iw and x+width(text,size,bold,family)>ix and y-ascent<iy+ih and y-descent>iy)


_FDA_ALLERGEN_PATTERNS=[
    ('wheat',r'\bwheat\b',('wheat',)),
    ('soy',r'\bsoy\w*\b',('soy',)),
    ('milk',r'milk\b',('milk','dairy')),
    ('egg',r'\beggs?\b',('egg',)),
    ('peanut',r'\bpeanuts?\b',('peanut',)),
    ('almond',r'\balmonds?\b',('almond','tree nut','nut')),
    ('walnut',r'\bwalnuts?\b',('walnut','tree nut','nut')),
    ('cashew',r'\bcashews?\b',('cashew','tree nut','nut')),
    ('pistachio',r'\bpistachios?\b',('pistachio','tree nut','nut')),
    ('pecan',r'\bpecans?\b',('pecan','tree nut','nut')),
    ('hazelnut',r'\bhazelnuts?\b',('hazelnut','tree nut','nut')),
    ('coconut',r'\bcoconuts?\b',('coconut','tree nut','nut')),
    ('sesame',r'\bsesame\b',('sesame',)),
    ('fish',r'\bfish\b',('fish',)),
    ('shrimp',r'\bshrimps?\b',('shrimp','shellfish','crustacean')),
    ('crab',r'\bcrabs?\b',('crab','shellfish','crustacean')),
    ('lobster',r'\blobsters?\b',('lobster','shellfish','crustacean')),
    ('shellfish',r'\bshellfish\b',('shellfish','crustacean')),
]


def _parse_weight_unit(text):
    raw=str(text or '')
    m=re.search(r'(\d+(?:\.\d+)?)\s*(g|ml)\b',raw,re.I)
    if m:return (float(m.group(1)),m.group(2).lower())
    m_oz=re.search(r'(\d+(?:\.\d+)?)\s*oz\b',raw,re.I)
    return (float(m_oz.group(1))*28.3495,'g') if m_oz else None


def _soft_warnings(d,components=None):
    """Non-blocking US FDA label safeguard checks."""
    warns=[]
    # 1. Unconverted kJ check
    if components is None:
        if float(d.get('Calories',0) or 0)>900:
            warns.append('请核对热量数值（>900 kcal），疑似未将每100g千焦(kJ)换算为千卡(kcal)。')
    else:
        if any(float(c.get('Calories',0) or 0)>900 for c in components):
            warns.append('请核对热量数值（>900 kcal），疑似未将每100g千焦(kJ)换算为千卡(kcal)。')
    # 2. NetWeight vs Servings * ServingSize (single) or sum of components (combo)
    if components is None:
        servings=parse_servings_number(d.get('ServingsPerContainer')) or 0.0
        if servings>0:
            net_p=_parse_weight_unit(d.get('NetWeight'))
            srv_p=_parse_weight_unit(d.get('ServingSize'))
            if net_p and srv_p and net_p[1]==srv_p[1]:
                if abs(net_p[0]-servings*srv_p[0])/max(net_p[0],1)>0.15:
                    warns.append('请核对总净含量与（每包装份数 × 每份大小）是否一致。')
    elif components:
        parent_p=_parse_weight_unit(d.get('NetWeight'))
        comp_p=[_parse_weight_unit(c.get('NetWeight')) for c in components]
        if parent_p and all(p is not None and p[1]==parent_p[1] for p in comp_p):
            total_comp=sum(p[0] for p in comp_p)
            if abs(parent_p[0]-total_comp)/max(parent_p[0],1)>0.15:
                warns.append('请核对产品总净含量与各料包/口味净重之和是否一致。')
    # 3. FDA 9 Major Allergen keyword check
    if components is None:
        ing_text=str(d.get('Ingredients','') or '')
    else:
        ing_text=' '.join([str(d.get('Ingredients','') or '')]+[str(c.get('Ingredients','') or '') for c in components])
    ing_lower=ing_text.lower()
    matched=[(kw,aliases) for kw,pat,aliases in _FDA_ALLERGEN_PATTERNS if re.search(pat,ing_lower)]
    if matched:
        declared_parts=[]
        if d.get('AllergenEnabled')=='YES':
            declared_parts.extend([str(d.get('Contains','') or ''),str(d.get('MayContain','') or ''),str(d.get('AllergenCustomText','') or '')])
        if components:
            for c in components:
                declared_parts.extend([str(c.get('Contains','') or ''),str(c.get('MayContain','') or '')])
        declared_lower=' '.join(declared_parts).lower()
        uncovered=[kw for kw,aliases in matched if not any(tok in declared_lower for tok in aliases)]
        if uncovered:
            warns.append(f"配料中检测到常见过敏原关键词（{'、'.join(uncovered[:5])}），请核对过敏源标注。")
    # 4. Abnormal OCR field length check
    if len(str(d.get('CountryOfOrigin','') or ''))>50 or len(str(d.get('ShelfLife','') or ''))>60 or len(str(d.get('Address','') or ''))>250:
        warns.append('部分基础字段异常偏长（如产地/保质期/地址），请核对是否 OCR 串字段。')
    return warns

def layout(row):
    d=_to_traditional_label_data(normalize(row)); out=Drawing(); warnings=[]
    if d.get('LabelMode')=='combo' and d.get('ComboPrintMode')=='aggregate':
        pages,warnings=_aggregate_pages(d);return pages[0],warnings
    if d.get('LabelMode')=='combo' and d.get('ComboPrintMode')=='readable':
        pages,warnings=_readable_pages(d);return pages[0],warnings
    if d.get('LabelMode')=='combo':return combo_layout(d)
    if d.get('LabelMode')=='single' and d.get('SinglePrintMode')=='tabular':
        pages,warnings=_single_tabular_pages(d);return pages[0],warnings
    if d.get('LabelMode')=='single' and d.get('SinglePrintMode')=='dual_column':
        pages,warnings=_single_dual_column_pages(d);return pages[0],warnings
    if d['SaturatedFat_g']+d['TransFat_g']>d['TotalFat_g']+.11:warnings.append('请核对脂肪分项：合计高于总脂肪。')
    if d['TotalSugars_g']>d['TotalCarbohydrate_g']:warnings.append('请核对糖和碳水化合物数据。')
    if d['AddedSugars_g']>d['TotalSugars_g']:warnings.append('请核对添加糖和总糖数据。')
    scale=min(d['LabelWidth_mm'],d['LabelHeight_mm'])/100
    ox=(d['LabelWidth_mm']-100*scale)*MM/2;oy=(d['LabelHeight_mm']-100*scale)*MM/2
    styles=json.loads(d['TextStyles'])
    def style(key,default_size,runs,max_width):
        item=styles.get(key,{})
        size=item.get('size',default_size*scale)/scale
        family=item.get('font','sans')
        if 'bold' in item: runs=[(text,item['bold']) for text,_ in runs]
        if item.get('mode','multi')=='single':
            runs=[(text.replace('\n',' '),bold) for text,bold in runs]
            natural=sum(width(text,size,bold,family) for text,bold in runs)
            if natural>max_width: size*=max_width*.999/natural
        return runs,size,family,item.get('mode','multi')
    out.netweight=d['NetWeight']
    left=6*MM; lw=46*MM
    title=f"{d['ProductName']} {d['NetWeight']}"
    chunks=[([(title,True)],9,11.2,3.0)]
    if flag(d['ChineseNameEnabled']) and d['ChineseName']:
        chunks.append(([(d['ChineseName']+' '+d['NetWeight'],True)],9,11.2,4.5))
    for label,key in [('Ingredients: ','Ingredients')]:
        chunks.append(([(label,True),(d[key],False)],7.8,9.6,4.5))
    if flag(d['AllergenEnabled']):
        for label,key in [('Contains: ','Contains'),('May contain: ','MayContain'),('','AllergenCustomText')]:
            if d[key]: chunks.append(([(label,True),(d[key],True)],7.8,9.6,3))
    for label,key in [('Manufactured By: ','Manufacturer'),('Address: ','Address'),
                      ('Date of Produced: ','ProductionDateText'),('Shelf Life: ','ShelfLife'),
                      ('Country of Origin: ','CountryOfOrigin'),('','Storage')]:
        chunks.append(([(label,True),(d[key],key=='Storage')],7.8,9.6,4.5))
    bottom=92*MM
    if flag(d['Prop65']):
        ix=(d['Prop65X_mm']*MM-ox)/scale;iy=(d['Prop65Y_mm']*MM-oy)/scale;iw=d['Prop65Width_mm']*MM/scale
        if ix<left+lw and ix+iw>left and iy>40*MM:bottom=min(bottom,iy-3)
    start=8.2*MM
    keys=['ProductName']+(['ChineseName'] if flag(d['ChineseNameEnabled']) and d['ChineseName'] else [])+['Ingredients']
    if flag(d['AllergenEnabled']): keys += [k for k in ['Contains','MayContain','AllergenCustomText'] if d[k]]
    keys += ['Manufacturer','Address','ProductionDateText','ShelfLife','CountryOfOrigin','Storage']
    styled=[]
    for key,(runs,size,lead,gap) in zip(keys,chunks):
        runs,new_size,family,mode=style(key,size,runs,lw)
        styled.append((key,runs,new_size,lead/size*new_size,gap,family))
    selected=None
    for factor in (1,.95,.9,.85,.8,.75,.7,.65,.6,.55,.5,.45,.4,.35,.3,.25,.2):
        height=sum(len(wrap_runs(runs,size*factor,lw,family))*lead*factor+gap for key,runs,size,lead,gap,family in styled)
        if any(size*factor*scale<min(3.5,size*scale) for _,_,size,_,_,_ in styled):break
        if start+height<=bottom: selected=factor;break
    if selected is None: raise InputError('左栏内容过长，请精简文字或增大标签尺寸')
    if selected<1: warnings.append(f'左栏文字已自动缩小至设置字号的 {selected:.0%}，以适应标签。')
    y=start
    for key,runs,size,lead,gap,family in styled:
        out.field=key;out.family=family
        y=out.paragraph(left,y,runs,size*selected,lw,lead*selected)+gap
    def nutrition(factor):
        panel=Drawing(); panel.field='NutritionTitle'
        x=56*MM;top=4.5*MM;w=38*MM;h=93*MM;pad=3.2
        a=x+pad;b=x+w-pad;inner=b-a
        panel.rect(x,top,w,h)
        y=top+3.2
        def line_text(key,runs,default_size,available=None,right=None):
            nonlocal y
            runs,size,family,mode=style(key,default_size,runs,available or inner)
            size*=factor
            available=available or inner
            if mode=='single' or key in ('NutritionTitle','Calories','DailyValueHeader'):
                natural=sum(width(t,size,bo,family) for t,bo in runs)
                if natural>available: size*=available/natural
                lines=[runs]
            else: lines=wrap_runs(runs,size,available,family)
            panel.field=key;panel.family=family
            y+=max(size*.8,max(pdfmetrics.getAscent(font_for(t,bo,family),size) for t,bo in runs)+.8)
            first=y
            for index,line in enumerate(lines):
                pos=a
                if right is not None: pos=b-sum(width(t,size,bo,family) for t,bo in line)
                for text,bold in line:
                    panel.text(pos,y,text,size,bold);pos+=width(text,size,bold,family)
                if index<len(lines)-1:y+=size*1.3
            return size,first
        title_size=15.3
        while width('Nutrition Facts',title_size,True)>inner:title_size-=.1
        line_text('NutritionTitle',[('Nutrition Facts',True)],title_size);y+=2.5
        serving=servings_line_text(d['ServingsPerContainer'])
        line_text('ServingsPerContainer',[(serving,False)],7);y+=2.5
        size,first=line_text('ServingSize',[('Serving size',True)],8,inner*.65)
        panel.text(b,first,d['ServingSize'],min(size,inner*.32/max(width(d['ServingSize'],1,True,panel.family),.01)),styles.get('ServingSize',{}).get('bold',True),'right')
        y+=5.8;panel.line(a,y,b,y,5);y+=4.2
        line_text('Calories',[('Amount per serving',True)],6);y+=2.4
        size,first=line_text('Calories',[('Calories',True)],16,inner*.65)
        panel.text(b,first,nutrient_text(d['Calories'],'Calories'),min(size*19/16,inner*.34/max(width(nutrient_text(d['Calories'],'Calories'),1,True,panel.family),.01)),styles.get('Calories',{}).get('bold',True),'right')
        y+=5.8;panel.line(a,y,b,y,3.5);y+=3.2
        line_text('DailyValueHeader',[('% Daily Value*',True)],6.4,right=True);y+=3.0
        rows=[('Total Fat','TotalFat_g','g',True,0),('Saturated Fat','SaturatedFat_g','g',False,5),('Trans Fat','TransFat_g','g',False,5),('Cholesterol','Cholesterol_mg','mg',True,0),('Sodium','Sodium_mg','mg',True,0),('Total Carbohydrate','TotalCarbohydrate_g','g',True,0),('Dietary Fiber','DietaryFiber_g','g',False,5),('Total Sugars','TotalSugars_g','g',False,5),('Added Sugars','AddedSugars_g','g',False,10),('Protein','Protein_g','g',True,0),('Vitamin D','VitaminD_mcg','mcg',False,0),('Calcium','Calcium_mg','mg',False,0),('Iron','Iron_mg','mg',False,0),('Potassium','Potassium_mg','mg',False,0)]
        for name,key,unit,bold,indent in rows:
            runs=[(f"Includes {nutrient_text(d[key],key)}{unit} Added Sugars",False)] if key=='AddedSugars_g' else [(name+' ',bold),(nutrient_text(d[key],key)+unit,False)];dv=dv_text(d,key)
            default=6.5 if key in ('VitaminD_mcg','Calcium_mg','Iron_mg','Potassium_mg') else 6.8
            runs,size,family,mode=style(key,default,runs,inner-indent)
            size*=factor
            dvsize=min(size,6.5*factor) if key not in styles else size
            if dv:dvsize=min(dvsize,inner*.24/max(width(dv,1,bold,family),.01))
            available=inner-indent-(width(dv,dvsize,bold,family)+4 if dv else 0)
            natural=sum(width(t,size,bo,family) for t,bo in runs)
            if mode=='single' or key not in styles:
                if natural>available:size*=available/natural
                lines=[runs]
            else:lines=wrap_runs(runs,size,available,family)
            panel.field=key;panel.family=family
            y+=max(size*.76,max(pdfmetrics.getAscent(font_for(t,bo,family),size) for t,bo in runs)+.6)
            first=y
            for index,line in enumerate(lines):
                pos=a+indent
                for text,bo in line:panel.text(pos,y,text,size,bo);pos+=width(text,size,bo,family)
                if index<len(lines)-1:y+=size*1.3
            panel.field=key+'_DV' if key+'_DV' in d else key
            panel.text(b,first,dv,dvsize,styles.get(key,{}).get('bold',key not in ('VitaminD_mcg','Calcium_mg','Iron_mg','Potassium_mg')),'right')
            thickness=4 if key=='Protein_g' else .35
            y+=max(3.5,max(abs(pdfmetrics.getDescent(font_for(t,bo,family),size)) for t,bo in runs)+1.3+thickness/2)
            panel.line(a,y,b,y,thickness)
            y+=.72 if thickness<1 else thickness/2+.9
        foot='* The % Daily Value (DV) tells you how much a nutrient in a serving of food contributes to a daily diet. 2,000 calories a day is used for general nutrition advice.'
        y+=1.5
        # Keep the default footnote readable in physical size, including 80 mm labels.
        size,_=line_text('NutritionFootnote',[(foot,False)],5.5/scale)
        return panel,y+size*.25+3<=top+h
    for factor in (1,.95,.9,.85,.8,.75,.7,.65,.6,.55,.5,.45,.4,.35,.3,.25,.2):
        panel,fits=nutrition(factor)
        if fits:break
    else:raise InputError('营养栏无法装入，请减小字号、精简文字或增大尺寸')
    if factor<1:warnings.append(f'营养栏文字已自动缩小至设置字号的 {factor:.0%}，以保留行间留白。')
    out.ops.extend(panel.ops)
    # Preserve aspect ratio in custom rectangles and use physical millimetres for the image.
    transformed=[]
    for op in out.ops:
        kind,*v=op
        if kind=='text':
            tx,ty,text,ts,bold,family,key=v
            transformed.append((kind,tx*scale+ox,ty*scale+oy,text,ts*scale,bold,family,key))
        elif kind=='line':
            tx,ty,tx2,ty2,thick=v;transformed.append((kind,tx*scale+ox,ty*scale+oy,tx2*scale+ox,ty2*scale+oy,max(thick*scale,72/300)))
        else:
            tx,ty,tw,th,thick=v;transformed.append((kind,tx*scale+ox,ty*scale+oy,tw*scale,th*scale,thick*scale))
    out.ops=transformed
    smallest=min(op[4] for op in out.ops if op[0]=='text' and op[3].strip())
    if smallest<5:
        warnings.append(f'当前最小文字为 {smallest:.2f} pt；300 dpi 打印时需试印确认。可增大对应文字字号或标签尺寸。')
    if flag(d['Prop65']):
        ix,iy,iw=(d[k]*MM for k in ('Prop65X_mm','Prop65Y_mm','Prop65Width_mm'))
        ih=iw*PROP65_ASPECT
        # Placement is manual. Warn about overlaps without changing chosen geometry.
        overlaps=False
        for op in out.ops:
            if op[0]=='text':
                _,tx,ty,text,ts,bold,family,key=op
                if text.strip() and ix<tx+width(text,ts,bold,family) and ix+iw>tx and iy<ty+ts*.25 and iy+ih>ty-ts*.85:
                    overlaps=True;break
        if overlaps: warnings.append('Prop65 图片与标签文字重叠，请拖动图片或缩小宽度。')
        out.image(ix,iy,iw,ih)
    warnings.extend(_soft_warnings(d))
    return out,warnings

READABLE_MIN=6.0
READABLE_INK_MARGIN_MM=2.0
NUTRITION_FOOTNOTE='* The % Daily Value (DV) tells you how much a nutrient in a serving of food contributes to a daily diet. 2,000 calories a day is used for general nutrition advice.'
PROP65_VECTOR_TEXT='This product contains chemicals known to the State of California to cause cancer and birth defects or other reproductive harm.'


def _readable_run(text,key,styles,default_size=6,bold=False):
    item=styles.get(key.split('.')[-1],{})
    return (str(text),item.get('bold',bold),max(READABLE_MIN,item.get('size',default_size)),
            item.get('font','narrow'),key,item.get('mode','multi'))


def _readable_tokens(runs,max_width):
    """Retain field/font identity through wrapping without scaling glyphs."""
    tokens=[]
    for text,bold,size,family,key,mode in runs:
        if mode=='single':
            text=text.replace('\n',' ')
            if width(text,size,bold,family)>max_width+.001:
                raise InputError(f'{key} 单行文字不能以至少6pt装入，请改为多行、减小设置字号或增大单张标签尺寸')
            if text:tokens.append((text,bold,size,family,key,False))
            continue
        for token in re.findall(r'\n|[^\S\n]+|[^\s]+',text):
            if token=='\n':tokens.append((token,bold,size,family,key,True));continue
            if width(token,size,bold,family)>max_width:
                for character in token:
                    if width(character,size,bold,family)>max_width+.001:
                        raise InputError(f'{key} 字号太大，单个文字不能装入标签，请减小设置字号或增大单张尺寸（清晰打印最小6pt）')
                    tokens.append((character,bold,size,family,key,False))
            else:tokens.append((token,bold,size,family,key,False))
    return tokens


def _readable_take_line(tokens,max_width):
    line=[];used=0;consumed=0
    for token in tokens:
        text,bold,size,family,key,newline=token
        if newline:consumed+=1;break
        if not line and text.isspace():consumed+=1;continue
        natural=width(text,size,bold,family)
        if line and used+natural>max_width+.001:break
        if natural>max_width+.001:return [],0
        line.append(token);used+=natural;consumed+=1
    return line,consumed


def _readable_lines(runs,max_width):
    tokens=_readable_tokens(runs,max_width);lines=[]
    while tokens:
        line,used=_readable_take_line(tokens,max_width)
        if not used:raise InputError('清晰打印文字无法装入当前列宽，请改为多行或增大单张标签尺寸')
        if line:lines.append(line)
        tokens=tokens[used:]
    return lines


def _readable_metrics(line):
    ascent=max(pdfmetrics.getAscent(font_for(t[0],t[1],t[3]),t[2]) for t in line)
    descent=max(abs(pdfmetrics.getDescent(font_for(t[0],t[1],t[3]),t[2])) for t in line)
    return ascent,descent


def _readable_line_height(line,gap=.4):
    return sum(_readable_metrics(line))+gap


def _readable_draw_line(drawing,x,top,line):
    ascent,_=_readable_metrics(line);baseline=top+ascent
    for text,bold,size,family,key,_ in line:
        drawing.field=key;drawing.family=family
        if key in ('ProductName','ChineseName') and text==drawing.netweight:drawing.field='NetWeight'
        drawing.text(x,baseline,text,size,bold);x+=width(text,size,bold,family)


def _readable_paragraphs(paragraphs,x,top,w,paragraph_gap=.35,line_gap=.15):
    drawing=Drawing();y=top
    for runs in paragraphs:
        for line in _readable_lines(runs,w):
            _readable_draw_line(drawing,x,y,line);y+=_readable_line_height(line,line_gap)
        y+=paragraph_gap
    return drawing,max(0,y-top-paragraph_gap)


def _readable_common_paragraphs(d,components,styles,body_size=6):
    ingredients=[]
    for index,component in enumerate(components):
        prefix='Components.'+component['id']+'.';own=json.loads(component['TextStyles'])
        runs=[]
        if index==0:runs.append(_readable_run('Ingredients: ','Ingredients',styles,body_size,True))
        runs.append(_readable_run(component['ComponentName']+': ',prefix+'ComponentName',own,body_size,True))
        if component['ComponentChineseName'] and flag(d['ChineseNameEnabled']):
            runs.append(_readable_run(component['ComponentChineseName']+' - ',prefix+'ComponentChineseName',own,body_size,True))
        runs.append(_readable_run(component['Ingredients'],prefix+'Ingredients',own,body_size))
        comp_contains=(component.get('Contains') or '').strip()
        comp_may=(component.get('MayContain') or '').strip()
        if comp_contains:
            runs.append(_readable_run(' ',prefix+'Ingredients',{},body_size))
            runs.append(_readable_run('Contains: '+comp_contains,prefix+'Contains',own,body_size,True))
        if comp_may:
            runs.append(_readable_run(' ',prefix+'Contains' if comp_contains else prefix+'Ingredients',{},body_size))
            runs.append(_readable_run('May contain: '+comp_may,prefix+'MayContain',own,body_size,True))
        ingredients.append(runs)
    if flag(d['AllergenEnabled']):
        for caption,key in [('Contains: ','Contains'),('May contain: ','MayContain'),('','AllergenCustomText')]:
            if d[key]:ingredients.append([_readable_run(caption+d[key],key,styles,body_size,True)])
    metadata=[]
    for caption,key in [('Manufactured By: ','Manufacturer'),('Address: ','Address')]:
        metadata.append([_readable_run(caption,key,styles,body_size,True),_readable_run(d[key],key,styles,body_size)])
    metadata.append([_readable_run('Date of Produced: ','ProductionDateText',styles,body_size,True),
                     _readable_run(d['ProductionDateText']+'; ','ProductionDateText',styles,body_size),
                     _readable_run('Shelf Life: ','ShelfLife',styles,body_size,True),_readable_run(d['ShelfLife']+'; ','ShelfLife',styles,body_size),
                     _readable_run('Country of Origin: ','CountryOfOrigin',styles,body_size,True),_readable_run(d['CountryOfOrigin'],'CountryOfOrigin',styles,body_size)])
    metadata.append([_readable_run(d['Storage'],'Storage',styles,body_size,True)])
    return ingredients,metadata


def _readable_independent(component,x,top,w,body_size=6):
    """Each package retains its own complete and independently bordered table."""
    drawing=Drawing();pad=.5;y=top+pad;inner=w-2*pad
    if inner<16*MM:raise InputError('独立营养表列宽不足，请增大单张标签宽度；不会合并表、分页或缩小文字到6pt以下')
    styles=json.loads(component['TextStyles']);prefix='Components.'+component['id']+'.'
    def runs(text,key,size=None,bold=False):
        return [_readable_run(text,prefix+key,styles,body_size if size is None else size,bold)]
    def textline(items,line_gap=.4):
        nonlocal y
        for line in _readable_lines(items,inner):
            _readable_draw_line(drawing,x+pad,y,line);y+=_readable_line_height(line,line_gap)
    def divider(thickness=.24):
        nonlocal y
        thickness=max(72/300,thickness)
        # The previous line height already provides .4pt below its glyph box.
        drawing.line(x+pad,y+thickness/2,x+w-pad,y+thickness/2,thickness);y+=thickness+.4
    textline(runs(component['ComponentName'],'ComponentName',bold=True),.15)
    textline(runs('Nutrition Facts','NutritionTitle',6.8,True),.15)
    textline(runs(servings_line_text(component['ServingsPerContainer']),'ServingsPerContainer'),.15)
    textline(runs('Serving size '+component['ServingSize'],'ServingSize',bold=True))
    divider(.75)
    left=runs('Amount per serving','DailyValueHeader')
    right=runs('%DV*','DailyValueHeader',bold=True)
    lw=sum(width(t[0],t[2],t[1],t[3]) for t in left);rw=sum(width(t[0],t[2],t[1],t[3]) for t in right)
    if lw+rw+1.5<=inner:
        line=_readable_lines(left,inner)[0]
        _readable_draw_line(drawing,x+pad,y,line)
        _readable_draw_line(drawing,x+w-pad-rw,y,_readable_lines(right,inner)[0]);y+=max(_readable_line_height(line,.15),_readable_line_height(_readable_lines(right,inner)[0],.15))
    else:textline(left,.15);textline(right,.15)
    # Every amount and DV keeps the compound editor field for this package.
    calories=runs('Calories ','Calories',6.8,True)+runs(nutrient_text(component['Calories'],'Calories'),'Calories',6.8,True)
    textline(calories);divider(.75)
    major={'TotalFat_g','Cholesterol_mg','Sodium_mg','TotalCarbohydrate_g','Protein_g'}
    for key,name,unit,reference in ACTIVE_NUTRIENTS:
        if key=='Calories':continue
        if key=='AddedSugars_g':
            items=runs(f"Incl. {nutrient_text(component[key],key)}{unit} Added Sugars",key)
        else:
            items=runs(name+' ',key,bold=key in major)+runs(nutrient_text(component[key],key)+unit,key)
        dv=dv_text(component,key)
        dvitems=[]
        if dv:
            dvstyles=dict(styles)
            if key+'_DV' not in dvstyles and key in styles:dvstyles[key+'_DV']=styles[key]
            dvitems=[_readable_run(dv,prefix+key+'_DV',dvstyles,body_size,True)]
        # DV remains right aligned on the last amount line; wrap the nutrient
        # name/amount when it cannot fit beside it at the chosen physical size.
        right_w=sum(width(t[0],t[2],t[1],t[3]) for t in dvitems)
        planned=_readable_lines(items,inner-right_w-1.0 if dvitems else inner)
        for index,line in enumerate(planned):
            _readable_draw_line(drawing,x+pad,y,line)
            extra=[]
            if dvitems and index==len(planned)-1:
                extra=_readable_lines(dvitems,inner)
                _readable_draw_line(drawing,x+w-pad-right_w,y,extra[0])
            y+=max(_readable_line_height(line),_readable_line_height(extra[0]) if extra else 0)
        divider(.75 if key=='Protein_g' else .24)
    textline(runs(NUTRITION_FOOTNOTE,'NutritionFootnote'),.1)
    # Last line already ends with clearance. A half-border width
    # preserves that gap without adding a second block of footer whitespace.
    y+=.2;drawing.rect(x,top,w,y-top)
    return drawing,y-top


def _readable_panel_band(components,x,top,w,body_size,height_budget):
    """Trade column width for wrapping before sacrificing physical type size.

    A long amount can make one table a whole line taller than its neighbours.
    Find widths that fit the available height using the actual complete tables,
    including names, nutrient values, DVs and each independent footnote.
    """
    gap=1.0;available=w-gap*(len(components)-1)
    equal=available/len(components)
    def render(widths):
        tables=[];left=x
        for component,column_w in zip(components,widths):
            tables.append(_readable_independent(component,left,top,column_w,body_size))
            left+=column_w+gap
        return tables
    tables=render([equal]*len(components))
    if len(components)==1 or max(height for _,height in tables)<=height_budget+.001:
        return tables
    minimum=16*MM+1.5
    maximum=available-minimum*(len(components)-1)
    if maximum<minimum:return tables
    needed=[]
    for component in components:
        def fits(column_w):
            try:return _readable_independent(component,0,0,column_w,body_size)[1]<=height_budget+.001
            except InputError:return False
        if not fits(maximum):return tables
        low,high=minimum,maximum
        for _ in range(15):
            middle=(low+high)/2
            if fits(middle):high=middle
            else:low=middle
        needed.append(high)
    if sum(needed)>available:return tables
    spare=(available-sum(needed))/len(components)
    return render([column_w+spare for column_w in needed])

def _readable_prop65(x,top,w,body_size=6):
    """Retype the supplied warning as vectors, with its complete original text."""
    drawing=Drawing();pad=1.0;y=top+pad;inner=w-2*pad
    def paragraph(runs):
        nonlocal y
        for line in _readable_lines(runs,inner):
            _readable_draw_line(drawing,x+pad,y,line);y+=_readable_line_height(line,.12)
    paragraph([_readable_run('CALIFORNIA PROPOSITION','Prop65',{},body_size,True)])
    text='65 WARNING';size=body_size;icon_w=7;icon_h=6.3
    text_w=width(text,size,True,'narrow')
    if text_w+icon_w*2+6>inner:raise InputError('Prop65完整矢量警示框宽度不足，请增大单张标签尺寸')
    icon_top=y
    def triangle(tx):
        drawing.line(tx,icon_top+icon_h,tx+icon_w/2,icon_top,72/300)
        drawing.line(tx+icon_w/2,icon_top,tx+icon_w,icon_top+icon_h,72/300)
        drawing.line(tx+icon_w,icon_top+icon_h,tx,icon_top+icon_h,72/300)
        drawing.field='Prop65';drawing.family='narrow'
        drawing.text(tx+icon_w/2-width('!',size,True,'narrow')/2,icon_top+icon_h-1.3,'!',size,True)
    triangle(x+pad)
    _readable_draw_line(drawing,x+pad+icon_w+3,y,[(text,True,size,'narrow','Prop65',False)])
    triangle(x+pad+icon_w+6+text_w)
    y+=max(_readable_line_height([(text,True,size,'narrow','Prop65',False)],.12),icon_h)+.15
    paragraph([_readable_run('WARNING: ','Prop65',{},body_size,True),_readable_run(PROP65_VECTOR_TEXT,'Prop65',{},body_size)])
    y+=.1
    paragraph([_readable_run('For more information: www.P65Warnings.ca.gov','Prop65',{},body_size)])
    y+=pad;drawing.rect(x,top,w,y-top)
    return drawing,y-top


def _readable_single(d,body_size,cols=4):
    components=json.loads(d['Components']);styles=json.loads(d['TextStyles'])
    cols=max(1,min(cols,len(components)))
    # The rectangle's .7pt stroke extends outside its centerline. Include
    # half of it so all printed ink retains a true 2mm page margin.
    page_w=d['LabelWidth_mm']*MM;page_h=d['LabelHeight_mm']*MM;margin=READABLE_INK_MARGIN_MM*MM+.35;usable=page_w-2*margin
    drawing=Drawing();drawing.netweight=d['NetWeight']
    headers=[_readable_run(d['ProductName']+' '+d['NetWeight'],'ProductName',styles,6.5,True)]
    if flag(d['ChineseNameEnabled']) and d['ChineseName']:
        headers.append(_readable_run('   '+d['ChineseName']+' '+d['NetWeight'],'ChineseName',styles,6.5,True))
    titles,title_h=_readable_paragraphs([headers],margin,margin,usable,0)
    drawing.ops.extend(titles.ops);y=margin+title_h
    ingredients,metadata=_readable_common_paragraphs(d,components,styles,body_size)
    content,ingredient_h=_readable_paragraphs(ingredients,margin,y,usable,0)
    drawing.ops.extend(content.ops);y+=ingredient_h
    # Reflow only this new template. Original manually placed image settings
    # remain unchanged and continue to control the original panel template.
    if flag(d['Prop65']):
        choices=[];between=2.0
        for fraction in (n/100 for n in range(30,64)):
            warning_w=usable*fraction;metadata_w=usable-warning_w-between
            try:
                info,info_h=_readable_paragraphs(metadata,margin,y,metadata_w,0)
                warning,warning_h=_readable_prop65(margin+metadata_w+between,y,warning_w,body_size)
                choices.append((max(info_h,warning_h),info,warning,info_h,warning_h))
            except InputError:continue
        if not choices:raise InputError('共同资料与完整Prop65不能装入，请增大单张标签尺寸或调整过大的字号')
        block_h,info,warning,info_h,warning_h=min(choices,key=lambda choice:choice[0])
        drawing.ops.extend(info.ops);drawing.ops.extend(warning.ops);y+=block_h+.4
    else:
        info,block_h=_readable_paragraphs(metadata,margin,y,usable,0)
        drawing.ops.extend(info.ops);y+=block_h+.4;info_h=block_h;warning_h=0
    # Independent panels occupy horizontal bands of `cols` columns on this same sheet.
    nutrition_h=0
    for offset in range(0,len(components),cols):
        group=components[offset:offset+cols]
        panels=_readable_panel_band(group,margin,y,usable,body_size,page_h-margin-y)
        band_h=max(height for table,height in panels)
        # Align bottoms by adding whitespace to shorter tables. Keep all rows
        # and their fonts exactly as drawn, including each complete footnote.
        for table,height in panels:
            border=table.ops[-1];table.ops[-1]=border[:4]+(band_h,)+border[5:]
            drawing.ops.extend(table.ops)
        y+=band_h+.6;nutrition_h+=band_h+.6
    required_h=y-.6+margin
    metrics={'title_mm':title_h/MM,'ingredients_mm':ingredient_h/MM,'common_mm':block_h/MM,
             'metadata_mm':info_h/MM,'warning_mm':warning_h/MM,'nutrition_mm':(nutrition_h-.6)/MM,
             'required_mm':required_h/MM,'cols':cols}
    if required_h>page_h+.001:return None,metrics
    for op in drawing.ops:
        if op[0]!='text' or not op[3].strip():continue
        _,x,y,text,size,bold,family,key=op;ascent,descent=pdfmetrics.getAscentDescent(font_for(text,bold,family),size)
        if size<READABLE_MIN-.001 or x<-.001 or y-ascent<-.001 or x+width(text,size,bold,family)>page_w+.001 or y-descent>page_h+.001:
            raise InputError('清晰打印内容超出单张标签边界，请减小过大的字号或增大单张尺寸')
    return drawing,metrics


def _readable_pages(d):
    components=json.loads(d['Components']);n=len(components)
    page_w=d['LabelWidth_mm']*MM;margin=READABLE_INK_MARGIN_MM*MM+.35;usable=page_w-2*margin
    cols_setting=d.get('ComboColumns','auto')
    if cols_setting=='auto':
        candidates=[c for c in range(1,min(4,n)+1) if (usable-1.0*(c-1))/c-1.5>=16*MM-.001]
        if not candidates:candidates=[1]
    else:
        candidates=[min(int(cols_setting),n)]
    feasible=[];failed=[];error=None
    for body_size in (6.0,):
        for cols in candidates:
            try:drawing,metrics=_readable_single(d,body_size,cols)
            except InputError as e:error=e;continue
            if drawing is not None:
                last_row=n%cols or cols
                imbalance=(cols-last_row)/cols
                single_penalty=1 if (cols==1 and n>1) else 0
                feasible.append(((single_penalty,round(imbalance,4),metrics['required_mm']),cols,drawing,metrics))
            else:
                failed.append(metrics)
        if feasible:
            _,chosen_cols,drawing,_=min(feasible,key=lambda item:item[0])
            actual=min(op[4] for op in drawing.ops if op[0]=='text' and op[3].strip())
            warnings=[f"清晰打印：1 张 {fmt(d['LabelWidth_mm'])}×{fmt(d['LabelHeight_mm'])} mm 标签，{n} 张独立 Nutrition Facts（每行 {chosen_cols} 列）；完整资料与营养数据使用矢量文字，最小字号 {fmt(actual)}pt。"]
            if flag(d['Prop65']):warnings.append('完整Prop65文字采用矢量警示框自动排版；原版图片的位置与大小仍保留。')
            warnings.extend(_soft_warnings(d,components))
            return [drawing],warnings
    if failed:
        best_failed=min(failed,key=lambda m:m['required_mm'])
        needed=round(best_failed['required_mm']+.5)
        raise InputError(f"全部信息在当前 {fmt(d['LabelWidth_mm'])}×{fmt(d['LabelHeight_mm'])} mm 单张标签内无法以至少6pt完整装入；需要约 {fmt(d['LabelWidth_mm'])}×{needed} mm 或更大单张标签。不会分页、删除信息或继续缩小字体。")
    if error:raise error
    raise InputError('全部信息不能以至少6pt装入当前单张标签，请增大单张标签尺寸')

def _aggregate_run(text,key,styles,size,bold=False,family='narrow'):
    item=styles.get(key.split('.')[-1],{})
    return (str(text),item.get('bold',bold),item.get('size',size),item.get('font',family),key,item.get('mode','multi'))


def _aggregate_paragraphs(paragraphs,x,top,w,paragraph_gap=.45):
    drawing=Drawing();y=top
    for runs in paragraphs:
        for line in _readable_lines(runs,w):
            _readable_draw_line(drawing,x,y,line);y+=_readable_line_height(line)
        y+=paragraph_gap
    return drawing,max(0,y-top-paragraph_gap)


def _aggregate_fit_size(text,size,bold,family,max_width,floor=3.4):
    natural=width(text,size,bold,family)
    if natural<=max_width or natural<=0:return size
    return max(floor,size*(max_width*.985/natural))


def _aggregate_table_band(group,d,styles,x,top,w,body_size,show_title=True,show_footnote=True):
    """FDA 21 CFR 101.9(d)(13)(ii) Aggregate Display multi-column Nutrition Facts table."""
    drawing=Drawing();scale=body_size/6.0;pad=max(1.5,2.2*scale)
    a=x+pad;b=x+w-pad;inner=b-a;y=top+pad;n=len(group)
    if inner<30*MM:raise InputError('北美多列营养表宽度不足，请增大标签宽度')
    show_cn=flag(d['ChineseNameEnabled'])
    servings_set={(c['ServingsPerContainer'],c['ServingSize']) for c in group}
    uniform_serving=len(servings_set)==1

    if show_title:
        title_family=styles.get('NutritionTitle',{}).get('font','sans')
        title_size=_aggregate_fit_size('Nutrition Facts',12.0*scale,True,title_family,inner*.56,floor=6.0)
        title_ascent,title_descent=pdfmetrics.getAscentDescent(font_for('Nutrition Facts',True,title_family),title_size)
        meta_size=body_size*.92
        if uniform_serving:
            srv,ssz=group[0]['ServingsPerContainer'],group[0]['ServingSize']
            num_str=re.sub(r'^about\s+','',str(srv or '').strip(),flags=re.I).strip()
            noun='serving' if num_str=='1' else 'servings'
            line1=f'{n} assorted packs (About {num_str} {noun} per pack)' if n>1 else servings_line_text(srv)
            line2=f'Serving size: {ssz}'
        else:
            line1=f'{n} assorted packs'
            line2='Serving size varies (see columns)'
        meta_max=inner*.42
        m1_size=_aggregate_fit_size(line1,meta_size,False,'narrow',meta_max)
        m2_size=_aggregate_fit_size(line2,meta_size,True,'narrow',meta_max)
        m1_h=sum(pdfmetrics.getAscentDescent(font_for(line1,False,'narrow'),m1_size)[:1])+abs(pdfmetrics.getDescent(font_for(line1,False,'narrow'),m1_size))+.6
        m2_h=sum(pdfmetrics.getAscentDescent(font_for(line2,True,'narrow'),m2_size)[:1])+abs(pdfmetrics.getDescent(font_for(line2,True,'narrow'),m2_size))+.4
        top_h=max(title_ascent+abs(title_descent),m1_h+m2_h)
        drawing.field='NutritionTitle';drawing.family=title_family
        drawing.text(a,y+top_h-abs(title_descent),'Nutrition Facts',title_size,True)
        drawing.field='ServingsPerContainer';drawing.family='narrow'
        m1_asc=pdfmetrics.getAscent(font_for(line1,False,'narrow'),m1_size)
        drawing.text(b,y+m1_asc,line1,m1_size,False,'right')
        drawing.field='ServingSize';drawing.family='narrow'
        m2_asc=pdfmetrics.getAscent(font_for(line2,True,'narrow'),m2_size)
        drawing.text(b,y+m1_h+m2_asc,line2,m2_size,True,'right')
        y+=top_h+.8
        t_thin=max(72/300,.5*scale)
        drawing.line(a,y+t_thin/2,b,y+t_thin/2,t_thin);y+=t_thin+.6

    min_name_w=width('Total Carbohydrate',body_size,True,'narrow')+2.6*scale
    ratio=.34 if n<=3 else .28 if n==4 else .24
    name_w=min(inner*.40,max(min_name_w,inner*ratio))
    col_w=(inner-name_w)/n
    if col_w<8.5*MM:raise InputError('北美多列营养表单列宽度不足，请增大标签宽度')
    col_left=lambda idx:a+name_w+idx*col_w

    v_start_y=y
    # Flavor header row
    hdr_size=body_size*.92;cn_size=body_size*.82
    cell_blocks=[];max_hdr_h=0
    for c in group:
        own=json.loads(c['TextStyles']);prefix='Components.'+c['id']+'.'
        en_family=own.get('ComponentName',{}).get('font','narrow')
        en_bold=own.get('ComponentName',{}).get('bold',True)
        en_size=min(hdr_size,own.get('ComponentName',{}).get('size',hdr_size))
        avail=col_w-1.8
        lines=[(line,en_size,en_bold,en_family,prefix+'ComponentName') for line in wrap_runs([(c['ComponentName'],en_bold)],en_size,avail,en_family)]
        if show_cn and c['ComponentChineseName']:
            cn_lines=wrap_runs([(c['ComponentChineseName'],False)],cn_size,avail,'chinese')
            lines.extend((line,cn_size,False,'chinese',prefix+'ComponentChineseName') for line in cn_lines)
        if not uniform_serving:
            sv_text=c['ServingSize']
            sv_s=_aggregate_fit_size(sv_text,cn_size,False,'narrow',avail)
            lines.append(([(sv_text,False)],sv_s,False,'narrow',prefix+'ServingSize'))
        block_h=sum(pdfmetrics.getAscent(font_for(''.join(t for t,_ in ln),bo,fam),sz)+abs(pdfmetrics.getDescent(font_for(''.join(t for t,_ in ln),bo,fam),sz))+.5 for ln,sz,bo,fam,_ in lines)
        cell_blocks.append((lines,block_h));max_hdr_h=max(max_hdr_h,block_h)
    aps_size=_aggregate_fit_size('Amount per serving',hdr_size,True,'narrow',name_w-1.5)
    aps_asc,aps_desc=pdfmetrics.getAscentDescent(font_for('Amount per serving',True,'narrow'),aps_size)
    max_hdr_h=max(max_hdr_h,aps_asc+abs(aps_desc)+.5)
    drawing.field='DailyValueHeader';drawing.family='narrow'
    drawing.text(a,y+max_hdr_h-abs(aps_desc)-.3,'Amount per serving',aps_size,True)
    for idx,(lines,block_h) in enumerate(cell_blocks):
        cy=y+(max_hdr_h-block_h)
        cx=col_left(idx)
        for ln,sz,bo,fam,fld in lines:
            txt=''.join(t for t,_ in ln)
            asc,desc=pdfmetrics.getAscentDescent(font_for(txt,bo,fam),sz)
            lw=width(txt,sz,bo,fam)
            drawing.field=fld;drawing.family=fam
            drawing.text(cx+(col_w-lw)/2,cy+asc,txt,sz,bo)
            cy+=asc+abs(desc)+.5
    y+=max_hdr_h+.5
    t_thick=max(72/300,1.9*scale)
    drawing.line(a,y+t_thick/2,b,y+t_thick/2,t_thick);y+=t_thick+.7

    # Calories row
    cal_lbl_size=_aggregate_fit_size('Calories',body_size*1.36,True,'sans',name_w-1.5)
    cal_num_size=body_size*1.42
    cal_asc,cal_desc=pdfmetrics.getAscentDescent(font_for('Calories',True,'sans'),cal_lbl_size)
    row_h=cal_asc+abs(cal_desc)
    cal_nums=[]
    for c in group:
        val=nutrient_text(c['Calories'],'Calories')
        sz=_aggregate_fit_size(val,cal_num_size,True,'sans',col_w-2.0)
        na,nd=pdfmetrics.getAscentDescent(font_for(val,True,'sans'),sz)
        row_h=max(row_h,na+abs(nd))
        cal_nums.append((val,sz,nd))
    baseline=y+row_h-abs(cal_desc)
    drawing.field='Calories';drawing.family='sans'
    drawing.text(a,baseline,'Calories',cal_lbl_size,True)
    for idx,(c,(val,sz,_)) in enumerate(zip(group,cal_nums)):
        lw=width(val,sz,True,'sans')
        drawing.field='Components.'+c['id']+'.Calories';drawing.family='sans'
        drawing.text(col_left(idx)+(col_w-lw)/2,baseline,val,sz,True)
    y+=row_h+.7
    t_med=max(72/300,1.3*scale)
    drawing.line(a,y+t_med/2,b,y+t_med/2,t_med);y+=t_med+.5

    # Sub-header row (Amt | %DV*)
    dv_col_w=max(width('100%',body_size*.86,True,'narrow')+1.2,col_w*.38)
    amt_right=lambda idx:col_left(idx)+col_w-dv_col_w-.6
    dv_right=lambda idx:col_left(idx)+col_w-.8
    sub_size=body_size*.78
    sub_asc,sub_desc=pdfmetrics.getAscentDescent(font_for('%DV*',True,'narrow'),sub_size)
    drawing.field='DailyValueHeader';drawing.family='narrow'
    for idx in range(n):
        drawing.text(amt_right(idx),y+sub_asc,'Amt',sub_size,True,'right')
        drawing.text(dv_right(idx),y+sub_asc,'%DV*',sub_size,True,'right')
    y+=sub_asc+abs(sub_desc)+.45
    t_sub=max(72/300,.6*scale)
    drawing.line(a,y+t_sub/2,b,y+t_sub/2,t_sub);y+=t_sub+.45

    # Nutrient rows
    major={'TotalFat_g','Cholesterol_mg','Sodium_mg','TotalCarbohydrate_g','Protein_g'}
    indented={'SaturatedFat_g','TransFat_g','DietaryFiber_g','TotalSugars_g'}
    double_indented={'AddedSugars_g'}
    val_size=body_size*.92
    for key,name,unit,_ in ACTIVE_NUTRIENTS:
        if key=='Calories':continue
        is_major=key in major
        indent=7.6*scale if key in double_indented else (4.2*scale if key in indented else 0)
        display_name='Incl. Added Sugars' if key=='AddedSugars_g' else name
        lbl_size=_aggregate_fit_size(display_name,body_size*.95,is_major,'narrow',name_w-indent-1.4)
        l_asc,l_desc=pdfmetrics.getAscentDescent(font_for(display_name,is_major,'narrow'),lbl_size)
        r_h=l_asc+abs(l_desc)
        base_y=y+l_asc
        drawing.field=key;drawing.family='narrow'
        drawing.text(a+indent,base_y,display_name,lbl_size,is_major)
        for idx,c in enumerate(group):
            prefix='Components.'+c['id']+'.'
            amt_str=nutrient_text(c[key],key)+unit
            avail_amt=amt_right(idx)-(col_left(idx)+.9)
            a_sz=_aggregate_fit_size(amt_str,val_size,False,'narrow',avail_amt,floor=3.2)
            drawing.field=prefix+key;drawing.family='narrow'
            drawing.text(amt_right(idx),base_y,amt_str,a_sz,False,'right')
            dv=dv_text(c,key)
            if dv:
                d_sz=_aggregate_fit_size(dv,val_size,True,'narrow',dv_col_w-.6,floor=3.2)
                drawing.field=prefix+key+'_DV';drawing.family='narrow'
                drawing.text(dv_right(idx),base_y,dv,d_sz,True,'right')
        y+=r_h+.5
        thick=max(72/300,1.6*scale) if key=='Protein_g' else (max(72/300,.5*scale) if key=='Potassium_mg' else 72/300)
        drawing.line(a,y+thick/2,b,y+thick/2,thick)
        if key=='Potassium_mg':v_end_y=y+thick/2
        y+=thick+.45

    # Vertical column dividers
    v_thick=max(72/300,.3)
    for idx in range(n):
        vx=col_left(idx)
        drawing.line(vx,v_start_y,vx,v_end_y,v_thick)

    if show_footnote:
        y+=.3
        foot_size=body_size*.82
        foot_draw,foot_h=_aggregate_paragraphs([[_aggregate_run(NUTRITION_FOOTNOTE,'NutritionFootnote',styles,foot_size)]],a,y,inner,0)
        drawing.ops.extend(foot_draw.ops);y+=foot_h

    total_h=y+pad-top
    drawing.rect(x,top,w,total_h)
    return drawing,total_h


def _aggregate_common_paragraphs(d,components,styles,body_size):
    ing_size=body_size*.92;show_cn=flag(d['ChineseNameEnabled'])
    ingredients=[[_aggregate_run('Ingredients:','Ingredients',styles,ing_size,True)]]
    for c in components:
        prefix='Components.'+c['id']+'.';own=json.loads(c['TextStyles'])
        runs=[_aggregate_run(c['ComponentName'],prefix+'ComponentName',own,ing_size,True)]
        if show_cn and c['ComponentChineseName']:
            runs.append(_aggregate_run(' ('+c['ComponentChineseName']+')',prefix+'ComponentChineseName',own,ing_size,False,'chinese'))
        runs.append(_aggregate_run(': '+c['Ingredients'],prefix+'Ingredients',own,ing_size,False))
        if c.get('Contains'):
            runs.append(_aggregate_run(' Contains: '+c['Contains']+'.',prefix+'Contains',own,ing_size,True))
        if c.get('MayContain'):
            runs.append(_aggregate_run(' May contain: '+c['MayContain']+'.',prefix+'MayContain',own,ing_size,True))
        ingredients.append(runs)
    if flag(d['AllergenEnabled']):
        for caption,key in [('Contains: ','Contains'),('May contain: ','MayContain'),('','AllergenCustomText')]:
            if d[key]:ingredients.append([_aggregate_run(caption+d[key],key,styles,ing_size,True)])
    metadata=[]
    for caption,key in [('Manufactured By: ','Manufacturer'),('Address: ','Address'),('Date of Produced: ','ProductionDateText')]:
        metadata.append([_aggregate_run(caption,key,styles,ing_size,True),_aggregate_run(d[key],key,styles,ing_size)])
    metadata.append([_aggregate_run('Shelf Life: ','ShelfLife',styles,ing_size,True),
                     _aggregate_run(d['ShelfLife']+'  |  ','ShelfLife',styles,ing_size),
                     _aggregate_run('Country of Origin: ','CountryOfOrigin',styles,ing_size,True),
                     _aggregate_run(d['CountryOfOrigin'],'CountryOfOrigin',styles,ing_size)])
    metadata.append([_aggregate_run(d['Storage'],'Storage',styles,ing_size,True)])
    return ingredients,metadata


def _aggregate_single(d,body_size):
    components=json.loads(d['Components']);styles=json.loads(d['TextStyles']);n=len(components)
    page_w=d['LabelWidth_mm']*MM;page_h=d['LabelHeight_mm']*MM
    margin=READABLE_INK_MARGIN_MM*MM+.35;usable=page_w-2*margin
    if usable<36*MM:raise InputError('北美多列标签宽度不足，请增大标签宽度')
    scale=body_size/6.0
    drawing=Drawing();drawing.netweight=d['NetWeight']

    # Top header bar (ProductName + optional ChineseName)
    en_text=d['ProductName']+' '+d['NetWeight']
    en_size=styles.get('ProductName',{}).get('size',8.2*scale)
    en_fam=styles.get('ProductName',{}).get('font','narrow')
    en_bold=styles.get('ProductName',{}).get('bold',True)
    y=margin
    if flag(d['ChineseNameEnabled']) and d['ChineseName']:
        cn_text=d['ChineseName']+' '+d['NetWeight']
        cn_size=styles.get('ChineseName',{}).get('size',7.4*scale)
        cn_bold=styles.get('ChineseName',{}).get('bold',True)
        en_w=width(en_text,en_size,en_bold,en_fam);cn_w=width(cn_text,cn_size,cn_bold,'chinese')
        if en_w+cn_w+6<=usable:
            asc=max(pdfmetrics.getAscent(font_for(en_text,en_bold,en_fam),en_size),
                    pdfmetrics.getAscent(font_for(cn_text,cn_bold,'chinese'),cn_size))
            desc=max(abs(pdfmetrics.getDescent(font_for(en_text,en_bold,en_fam),en_size)),
                     abs(pdfmetrics.getDescent(font_for(cn_text,cn_bold,'chinese'),cn_size)))
            drawing.field='ProductName';drawing.family=en_fam
            drawing.text(margin,y+asc,en_text,en_size,en_bold)
            drawing.field='ChineseName';drawing.family='chinese'
            drawing.text(margin+usable,y+asc,cn_text,cn_size,cn_bold,'right')
            y+=asc+desc+1.0
        else:
            hdr_runs=[_aggregate_run(en_text,'ProductName',styles,en_size,en_bold,en_fam),
                      _aggregate_run('   '+cn_text,'ChineseName',styles,cn_size,cn_bold,'chinese')]
            hdr_draw,hdr_h=_aggregate_paragraphs([hdr_runs],margin,y,usable,0)
            drawing.ops.extend(hdr_draw.ops);y+=hdr_h+.8
    else:
        hdr_draw,hdr_h=_aggregate_paragraphs([[_aggregate_run(en_text,'ProductName',styles,en_size,en_bold,en_fam)]],margin,y,usable,0)
        drawing.ops.extend(hdr_draw.ops);y+=hdr_h+.8
    t_hdr=max(72/300,.7*scale)
    drawing.line(margin,y+t_hdr/2,margin+usable,y+t_hdr/2,t_hdr);y+=t_hdr+max(1.2,1.8*scale)

    # Split flavors into balanced aggregate bands if paper is narrow for many flavors
    inner_est=usable-max(3.0,4.4*scale)
    min_name_w=width('Total Carbohydrate',body_size,True,'narrow')+2.6*scale
    min_col_w=max(10.5*MM,width('99.9g',body_size*.92,False,'narrow')+width('100%',body_size*.92,True,'narrow')+3.2)
    max_per_band=max(1,int((inner_est-min_name_w)//min_col_w))
    band_count=(n+max_per_band-1)//max_per_band
    base_size,extra=divmod(n,band_count)
    bands=[];pos=0
    for bi in range(band_count):
        cnt=base_size+(1 if bi<extra else 0)
        bands.append(components[pos:pos+cnt]);pos+=cnt

    for bi,group in enumerate(bands):
        tbl,tbl_h=_aggregate_table_band(group,d,styles,margin,y,usable,body_size,
                                        show_title=True,show_footnote=(bi==len(bands)-1))
        drawing.ops.extend(tbl.ops);y+=tbl_h+max(1.4,2.0*scale)

    # Footer: 2-column on wide labels, 1-column on narrow labels
    ingredients,metadata=_aggregate_common_paragraphs(d,components,styles,body_size)
    if usable>=76*MM:
        col_gap=max(3.5,5.0*scale);left_w=(usable-col_gap)*.56;right_w=usable-col_gap-left_w
        left_draw,left_h=_aggregate_paragraphs(ingredients,margin,y,left_w,.35)
        right_draw,right_h=_aggregate_paragraphs(metadata,margin+left_w+col_gap,y,right_w,.4)
        prop_below_all=False
        if flag(d['Prop65']):
            try:
                warn_draw,warn_h=_readable_prop65(margin+left_w+col_gap,y+right_h+1.2,right_w,max(5.0,body_size*.92))
                right_draw.ops.extend(warn_draw.ops);right_h+=warn_h+1.2
            except InputError:
                prop_below_all=True
        foot_h=max(left_h,right_h)
        drawing.ops.extend(left_draw.ops);drawing.ops.extend(right_draw.ops)
        sep_x=margin+left_w+col_gap/2
        drawing.line(sep_x,y,sep_x,y+foot_h,max(72/300,.3))
        y+=foot_h
        if prop_below_all:
            warn_draw,warn_h=_readable_prop65(margin,y+1.4,usable,max(5.0,body_size*.92))
            drawing.ops.extend(warn_draw.ops);y+=warn_h+1.4
    else:
        left_draw,left_h=_aggregate_paragraphs(ingredients,margin,y,usable,.35)
        drawing.ops.extend(left_draw.ops);y+=left_h+1.2
        right_draw,right_h=_aggregate_paragraphs(metadata,margin,y,usable,.4)
        drawing.ops.extend(right_draw.ops);y+=right_h
        if flag(d['Prop65']):
            warn_draw,warn_h=_readable_prop65(margin,y+1.4,usable,max(5.0,body_size*.92))
            drawing.ops.extend(warn_draw.ops);y+=warn_h+1.4

    required_h=y+margin
    metrics={'required_mm':required_h/MM,'body_size':body_size,'bands':len(bands)}
    if required_h>page_h+.001:return None,metrics
    for op in drawing.ops:
        if op[0]!='text' or not op[3].strip():continue
        _,tx,ty,text,sz,bo,fam,key=op;asc,desc=pdfmetrics.getAscentDescent(font_for(text,bo,fam),sz)
        if tx<-.001 or ty-asc<-.001 or tx+width(text,sz,bo,fam)>page_w+.001 or ty-desc>page_h+.001:
            return None,metrics
    return drawing,metrics


def _aggregate_pages(d):
    components=json.loads(d['Components']);n=len(components)
    min_side=min(d['LabelWidth_mm'],d['LabelHeight_mm'])
    if min_side>=140:sizes=(8.5,8.0,7.5,7.0,6.5,6.0,5.6,5.2,4.8)
    elif min_side>=105:sizes=(7.2,6.8,6.4,6.0,5.6,5.2,4.8)
    else:sizes=(6.4,6.0,5.6,5.2,4.8)
    last=None;error=None
    for body_size in sizes:
        try:drawing,metrics=_aggregate_single(d,body_size)
        except InputError as e:error=e;continue
        last=metrics
        if drawing is not None:
            actual=min(op[4] for op in drawing.ops if op[0]=='text' and op[3].strip())
            band_note=f'（自动分为 {metrics["bands"]} 组并列表）' if metrics['bands']>1 else ''
            warnings=[f"北美多列合并表：1 张 {fmt(d['LabelWidth_mm'])}×{fmt(d['LabelHeight_mm'])} mm 标签，{n} 个口味/料包并列展示{band_note}；自适应正文 {fmt(body_size)}pt，最小文字 {fmt(actual)}pt。"]
            if actual<5:warnings.append(f'当前最小文字为 {actual:.2f} pt；300 dpi 打印时需试印确认，或增大标签尺寸。')
            if flag(d['Prop65']):warnings.append('完整Prop65文字采用矢量警示框自动排版；原版图片的位置与大小仍保留。')
            warnings.extend(_soft_warnings(d,components))
            return [drawing],warnings
    if last:
        needed=round(last['required_mm']+.5)
        raise InputError(f"北美多列模板在当前 {fmt(d['LabelWidth_mm'])}×{fmt(d['LabelHeight_mm'])} mm 单张标签内无法完整装入；需要约 {fmt(d['LabelWidth_mm'])}×{needed} mm 或更大单张标签。不会分页或删除信息。")
    if error:raise error
    raise InputError('北美多列模板无法装入当前单张标签，请增大单张标签尺寸')


def _compact_vector_prop65(x,top,w,body_size=5.0):
    """Scalable vector Prop 65 warning box for single-product vector templates."""
    size=max(3.2,body_size)
    drawing=Drawing();pad=max(1.2,size*.32);y=top+pad;inner=w-2*pad
    if inner<18:raise InputError('Prop65矢量警示框宽度不足，请增大标签尺寸')
    def paragraph(runs):
        nonlocal y
        for line in _readable_lines(runs,inner):
            _readable_draw_line(drawing,x+pad,y,line);y+=_readable_line_height(line)
    hdr_sz=_aggregate_fit_size('CALIFORNIA PROPOSITION',size,True,'narrow',inner,floor=3.0)
    paragraph([( 'CALIFORNIA PROPOSITION',True,hdr_sz,'narrow','Prop65','multi')])
    text='65 WARNING'
    icon_w=max(4.0,size*1.12);icon_h=icon_w*.9
    w_sz=_aggregate_fit_size(text,size,True,'narrow',max(10.0,inner-icon_w*2-4.0),floor=3.0)
    text_w=width(text,w_sz,True,'narrow')
    if text_w+icon_w*2+4.0>inner+.01:raise InputError('Prop65矢量警示框宽度不足，请增大标签尺寸')
    icon_top=y
    def triangle(tx):
        drawing.line(tx,icon_top+icon_h,tx+icon_w/2,icon_top,72/300)
        drawing.line(tx+icon_w/2,icon_top,tx+icon_w,icon_top+icon_h,72/300)
        drawing.line(tx+icon_w,icon_top+icon_h,tx,icon_top+icon_h,72/300)
        drawing.field='Prop65';drawing.family='narrow'
        ex_sz=max(2.8,w_sz*.92)
        drawing.text(tx+icon_w/2-width('!',ex_sz,True,'narrow')/2,icon_top+icon_h-max(.8,icon_h*.18),'!',ex_sz,True)
    gap_tri=2.0
    triangle(x+pad)
    _readable_draw_line(drawing,x+pad+icon_w+gap_tri,y,[(text,True,w_sz,'narrow','Prop65',False)])
    triangle(x+pad+icon_w+gap_tri*2+text_w)
    y+=max(_readable_line_height([(text,True,w_sz,'narrow','Prop65',False)]),icon_h)+.3
    body_sz=max(3.0,size*.94)
    paragraph([('WARNING: ',True,body_sz,'narrow','Prop65','multi'),(PROP65_VECTOR_TEXT,False,body_sz,'narrow','Prop65','multi')])
    y+=.2
    paragraph([('For more information: www.P65Warnings.ca.gov',False,body_sz,'narrow','Prop65','multi')])
    y+=pad;drawing.rect(x,top,w,y-top)
    return drawing,y-top


def _single_common_paragraphs(d,styles,body_size):
    ing_size=body_size*.94
    ingredients=[[_aggregate_run('Ingredients: ','Ingredients',styles,ing_size,True),
                  _aggregate_run(d['Ingredients'],'Ingredients',styles,ing_size,False)]]
    if flag(d['AllergenEnabled']):
        for caption,key in [('Contains: ','Contains'),('May contain: ','MayContain'),('','AllergenCustomText')]:
            if d[key]:ingredients.append([_aggregate_run(caption+d[key],key,styles,ing_size,True)])
    metadata=[]
    for caption,key in [('Manufactured By: ','Manufacturer'),('Address: ','Address')]:
        metadata.append([_aggregate_run(caption,key,styles,ing_size,True),_aggregate_run(d[key],key,styles,ing_size)])
    metadata.append([_aggregate_run('Date of Produced: ','ProductionDateText',styles,ing_size,True),
                     _aggregate_run(d['ProductionDateText']+'; ','ProductionDateText',styles,ing_size),
                     _aggregate_run('Shelf Life: ','ShelfLife',styles,ing_size,True),
                     _aggregate_run(d['ShelfLife']+'; ','ShelfLife',styles,ing_size),
                     _aggregate_run('Country of Origin: ','CountryOfOrigin',styles,ing_size,True),
                     _aggregate_run(d['CountryOfOrigin'],'CountryOfOrigin',styles,ing_size)])
    metadata.append([_aggregate_run(d['Storage'],'Storage',styles,ing_size,True)])
    return ingredients,metadata


def _single_header(drawing,d,styles,x,y,usable,body_size):
    scale=body_size/6.0
    en_name=d['ProductName'];nw=d['NetWeight'];en_full=en_name+' '+nw
    en_size=styles.get('ProductName',{}).get('size',max(5.0,7.8*scale))
    en_fam=styles.get('ProductName',{}).get('font','narrow')
    en_bold=styles.get('ProductName',{}).get('bold',True)
    if flag(d['ChineseNameEnabled']) and d['ChineseName']:
        cn_name=d['ChineseName'];cn_full=cn_name+' '+nw
        cn_size=styles.get('ChineseName',{}).get('size',max(4.6,7.0*scale))
        cn_bold=styles.get('ChineseName',{}).get('bold',True)
        en_w=width(en_full,en_size,en_bold,en_fam);cn_w=width(cn_full,cn_size,cn_bold,'chinese')
        if en_w+cn_w+6<=usable:
            asc=max(pdfmetrics.getAscent(font_for(en_full,en_bold,en_fam),en_size),
                    pdfmetrics.getAscent(font_for(cn_full,cn_bold,'chinese'),cn_size))
            desc=max(abs(pdfmetrics.getDescent(font_for(en_full,en_bold,en_fam),en_size)),
                     abs(pdfmetrics.getDescent(font_for(cn_full,cn_bold,'chinese'),cn_size)))
            drawing.field='ProductName';drawing.family=en_fam
            drawing.text(x,y+asc,en_name+' ',en_size,en_bold)
            drawing.field='NetWeight';drawing.family=en_fam
            drawing.text(x+width(en_name+' ',en_size,en_bold,en_fam),y+asc,nw,en_size,en_bold)
            nw_cn_w=width(nw,cn_size,cn_bold,'chinese')
            drawing.field='ChineseName';drawing.family='chinese'
            drawing.text(x+usable-nw_cn_w,y+asc,cn_name+' ',cn_size,cn_bold,'right')
            drawing.field='NetWeight';drawing.family='chinese'
            drawing.text(x+usable,y+asc,nw,cn_size,cn_bold,'right')
            return y+asc+desc+.8
        hdr_runs=[_aggregate_run(en_name+' ','ProductName',styles,en_size,en_bold,en_fam),
                  _aggregate_run(nw,'NetWeight',styles,en_size,en_bold,en_fam),
                  _aggregate_run('   '+cn_name+' ','ChineseName',styles,cn_size,cn_bold,'chinese'),
                  _aggregate_run(nw,'NetWeight',styles,cn_size,cn_bold,'chinese')]
        hdr_draw,hdr_h=_aggregate_paragraphs([hdr_runs],x,y,usable,0)
        drawing.ops.extend(hdr_draw.ops);return y+hdr_h+.6
    hdr_runs=[_aggregate_run(en_name+' ','ProductName',styles,en_size,en_bold,en_fam),
              _aggregate_run(nw,'NetWeight',styles,en_size,en_bold,en_fam)]
    hdr_draw,hdr_h=_aggregate_paragraphs([hdr_runs],x,y,usable,0)
    drawing.ops.extend(hdr_draw.ops);return y+hdr_h+.6


def _single_tabular_nf(d,styles,x,top,w,body_size):
    """FDA 21 CFR 101.9(d)(11)(iii) horizontal 3-column Tabular Nutrition Facts."""
    drawing=Drawing();scale=body_size/6.0;pad=max(1.2,1.8*scale)
    a=x+pad;b=x+w-pad;inner=b-a
    if inner<36*MM:raise InputError('FDA 横版营养表宽度不足，请增大标签宽度')
    col_pad=max(1.2,1.8*scale)
    col1_w=inner*.25;col2_w=inner*.375;col3_w=inner-col1_w-col2_w
    v1_x=a+col1_w;v2_x=v1_x+col2_w
    c1_x,c1_r=a,v1_x-col_pad;w1=c1_r-c1_x
    c2_x,c2_r=v1_x+col_pad,v2_x-col_pad;w2=c2_r-c2_x
    c3_x,c3_r=v2_x+col_pad,b;w3=c3_r-c3_x

    # Column 1: Nutrition Facts, Servings, Serving size, Thick bar, Calories
    y1=top+pad
    t_fam=styles.get('NutritionTitle',{}).get('font','sans')
    t_sz=_aggregate_fit_size('Nutrition Facts',body_size*1.45,True,t_fam,w1,floor=3.4)
    if t_sz<body_size*1.05 and width('Nutrition',body_size*1.25,True,t_fam)<=w1:
        t_sz=_aggregate_fit_size('Nutrition',body_size*1.28,True,t_fam,w1,floor=4.0)
        for word in ('Nutrition','Facts'):
            asc,desc=pdfmetrics.getAscentDescent(font_for(word,True,t_fam),t_sz)
            drawing.field='NutritionTitle';drawing.family=t_fam
            drawing.text(c1_x,y1+asc,word,t_sz,True);y1+=asc+abs(desc)+.4
    else:
        asc,desc=pdfmetrics.getAscentDescent(font_for('Nutrition Facts',True,t_fam),t_sz)
        drawing.field='NutritionTitle';drawing.family=t_fam
        drawing.text(c1_x,y1+asc,'Nutrition Facts',t_sz,True);y1+=asc+abs(desc)+.6
    s_draw,s_h=_aggregate_paragraphs([[_aggregate_run(servings_line_text(d['ServingsPerContainer']),'ServingsPerContainer',styles,body_size*.85,False,'narrow')]],c1_x,y1,w1,0)
    drawing.ops.extend(s_draw.ops);y1+=s_h+.4
    sz_draw,sz_h=_aggregate_paragraphs([[_aggregate_run('Serving size '+d['ServingSize'],'ServingSize',styles,body_size*.88,True,'narrow')]],c1_x,y1,w1,0)
    drawing.ops.extend(sz_draw.ops);y1+=sz_h+.6
    t_thick=max(72/300,1.8*scale)
    drawing.line(c1_x,y1+t_thick/2,c1_r,y1+t_thick/2,t_thick);y1+=t_thick+.7
    cal_val=nutrient_text(d['Calories'],'Calories')
    cal_lbl_sz=_aggregate_fit_size('Calories',body_size*1.18,True,'sans',w1*.62,floor=3.4)
    cal_num_sz=_aggregate_fit_size(cal_val,body_size*1.32,True,'sans',w1*.36,floor=3.4)
    if width('Calories',cal_lbl_sz,True,'sans')+width(cal_val,cal_num_sz,True,'sans')+1.5<=w1:
        la,ld=pdfmetrics.getAscentDescent(font_for('Calories',True,'sans'),cal_lbl_sz)
        na,nd=pdfmetrics.getAscentDescent(font_for(cal_val,True,'sans'),cal_num_sz)
        rh=max(la+abs(ld),na+abs(nd));base=y1+rh-max(abs(ld),abs(nd))
        drawing.field='Calories';drawing.family='sans'
        drawing.text(c1_x,base,'Calories',cal_lbl_sz,True)
        drawing.text(c1_r,base,cal_val,cal_num_sz,True,'right')
        y1+=rh+.4
    else:
        c_sz=_aggregate_fit_size('Calories',body_size*1.12,True,'sans',w1,floor=3.4)
        la,ld=pdfmetrics.getAscentDescent(font_for('Calories',True,'sans'),c_sz)
        drawing.field='Calories';drawing.family='sans'
        drawing.text(c1_x,y1+la,'Calories',c_sz,True);y1+=la+abs(ld)+.3
        n_sz=_aggregate_fit_size(cal_val,body_size*1.28,True,'sans',w1,floor=3.4)
        na,nd=pdfmetrics.getAscentDescent(font_for(cal_val,True,'sans'),n_sz)
        drawing.text(c1_x,y1+na,cal_val,n_sz,True);y1+=na+abs(nd)+.4

    def draw_col_header(cx,cr,cw,cy):
        hdr_sz=_aggregate_fit_size('Amount/serving %DV*',body_size*.82,True,'narrow',cw-1.0,floor=3.0)
        asc,desc=pdfmetrics.getAscentDescent(font_for('Amount/serving',True,'narrow'),hdr_sz)
        drawing.field='DailyValueHeader';drawing.family='narrow'
        drawing.text(cx,cy+asc,'Amount/serving',hdr_sz,True)
        drawing.text(cr,cy+asc,'%DV*',hdr_sz,True,'right')
        cy+=asc+abs(desc)+.45
        t_h=max(72/300,1.35*scale)
        drawing.line(cx,cy+t_h/2,cr,cy+t_h/2,t_h)
        return cy+t_h+.45

    def draw_nutrient_rows(rows,cx,cr,cw,cy,final_thick=False):
        for idx,(name,key,unit,is_major,ind) in enumerate(rows):
            indent=6.2*scale if ind==2 else (3.5*scale if ind else 0)
            dv=dv_text(d,key)
            dv_sz=body_size*.88
            dv_w=width(dv,dv_sz,True,'narrow')+1.6 if dv else 0
            avail=cw-indent-dv_w
            amt_str=nutrient_text(d[key],key)+unit
            if key=='AddedSugars_g':
                full_txt=f'Includes {amt_str} Added Sugars'
                r_sz=_aggregate_fit_size(full_txt,body_size*.90,False,'narrow',avail,floor=2.8)
                asc,desc=pdfmetrics.getAscentDescent(font_for(full_txt,False,'narrow'),r_sz)
                base=cy+asc
                drawing.field=key;drawing.family='narrow'
                drawing.text(cx+indent,base,full_txt,r_sz,False)
            else:
                full_txt=name+' '+amt_str
                r_sz=_aggregate_fit_size(full_txt,body_size*.90,is_major,'narrow',avail,floor=2.8)
                asc,desc=pdfmetrics.getAscentDescent(font_for(name,is_major,'narrow'),r_sz)
                base=cy+asc
                drawing.field=key;drawing.family='narrow'
                drawing.text(cx+indent,base,name+' ',r_sz,is_major)
                drawing.text(cx+indent+width(name+' ',r_sz,is_major,'narrow'),base,amt_str,r_sz,False)
            if dv:
                drawing.field=key+'_DV' if key+'_DV' in d else key
                drawing.text(cr,base,dv,min(dv_sz,r_sz),True,'right')
            cy+=asc+abs(desc)+.42
            is_last=(idx==len(rows)-1)
            if is_last and final_thick:
                tk=max(72/300,1.35*scale)
                drawing.line(cx,cy+tk/2,cr,cy+tk/2,tk);cy+=tk+.45
            elif not is_last:
                tk=72/300
                drawing.line(cx,cy+tk/2,cr,cy+tk/2,tk);cy+=tk+.42
        return cy

    # Column 2: Total Fat -> Sodium
    y2=draw_col_header(c2_x,c2_r,w2,top+pad)
    col2_rows=[('Total Fat','TotalFat_g','g',True,0),('Saturated Fat','SaturatedFat_g','g',False,1),
               ('Trans Fat','TransFat_g','g',False,1),('Cholesterol','Cholesterol_mg','mg',True,0),
               ('Sodium','Sodium_mg','mg',True,0)]
    y2=draw_nutrient_rows(col2_rows,c2_x,c2_r,w2,y2,final_thick=False)

    # Column 3: Total Carb -> Protein + Thick bar + Compact minerals + Compact %DV footnote
    y3=draw_col_header(c3_x,c3_r,w3,top+pad)
    col3_rows=[('Total Carbohydrate','TotalCarbohydrate_g','g',True,0),('Dietary Fiber','DietaryFiber_g','g',False,1),
               ('Total Sugars','TotalSugars_g','g',False,1),('Added Sugars','AddedSugars_g','g',False,2),
               ('Protein','Protein_g','g',True,0)]
    y3=draw_nutrient_rows(col3_rows,c3_x,c3_r,w3,y3,final_thick=True)
    min_sz=max(2.8,body_size*.78)
    min_runs=[]
    minerals=[('Vit. D ','VitaminD_mcg','mcg'),('Calcium ','Calcium_mg','mg'),('Iron ','Iron_mg','mg'),('Potas. ','Potassium_mg','mg')]
    for idx,(m_lbl,m_key,m_unit) in enumerate(minerals):
        if idx>0:min_runs.append((' • ',False,min_sz,'narrow',m_key,'multi'))
        m_val=nutrient_text(d[m_key],m_key)+m_unit
        m_dv=dv_text(d,m_key)
        min_runs.append((m_lbl+m_val,False,min_sz,'narrow',m_key,'multi'))
        if m_dv:
            min_runs.append((' '+m_dv,False,min_sz,'narrow',m_key+'_DV' if m_key+'_DV' in d else m_key,'multi'))
    min_draw,min_h=_aggregate_paragraphs([min_runs],c3_x,y3,w3,0)
    drawing.ops.extend(min_draw.ops);y3+=min_h+.35
    foot_sz=max(2.7,body_size*.74)
    foot_txt='* %DV = % Daily Value (2,000 cal/day general nutrition advice).'
    foot_draw,foot_h=_aggregate_paragraphs([[_aggregate_run(foot_txt,'NutritionFootnote',styles,foot_sz,False,'narrow')]],c3_x,y3,w3,0)
    drawing.ops.extend(foot_draw.ops);y3+=foot_h

    box_h=max(y1,y2,y3)+pad-top
    v_thick=max(72/300,.4)
    drawing.line(v1_x,top,v1_x,top+box_h,v_thick)
    drawing.line(v2_x,top,v2_x,top+box_h,v_thick)
    drawing.rect(x,top,w,box_h)
    return drawing,box_h


def _single_tabular_single(d,body_size):
    styles=json.loads(d['TextStyles'])
    page_w=d['LabelWidth_mm']*MM;page_h=d['LabelHeight_mm']*MM
    margin=(1.5*MM if min(d['LabelWidth_mm'],d['LabelHeight_mm'])<=55 else READABLE_INK_MARGIN_MM*MM)+.35
    usable=page_w-2*margin
    if usable<40*MM:raise InputError('FDA 横版标签宽度不足，请增大标签宽度')
    scale=body_size/6.0
    drawing=Drawing();drawing.netweight=d['NetWeight']

    # Top header
    y=_single_header(drawing,d,styles,margin,margin,usable,body_size)
    t_hdr=max(72/300,.6*scale)
    drawing.line(margin,y+t_hdr/2,margin+usable,y+t_hdr/2,t_hdr);y+=t_hdr+max(.9,1.4*scale)

    # Horizontal 3-column Nutrition Facts
    nf_draw,nf_h=_single_tabular_nf(d,styles,margin,y,usable,body_size)
    drawing.ops.extend(nf_draw.ops);y+=nf_h+max(1.0,1.6*scale)

    # Footer: 2-column on wide labels (usable >= 72mm), 1-column on narrow labels
    ingredients,metadata=_single_common_paragraphs(d,styles,body_size)
    if usable>=72*MM:
        col_gap=max(2.6,4.0*scale);left_w=(usable-col_gap)*.50;right_w=usable-col_gap-left_w
        left_draw,left_h=_aggregate_paragraphs(ingredients,margin,y,left_w,.28)
        right_draw,right_h=_aggregate_paragraphs(metadata,margin+left_w+col_gap,y,right_w,.30)
        prop_below_all=False
        if flag(d['Prop65']):
            try:
                warn_draw,warn_h=_compact_vector_prop65(margin+left_w+col_gap,y+right_h+.8,right_w,body_size*.88)
                right_draw.ops.extend(warn_draw.ops);right_h+=warn_h+.8
            except InputError:
                prop_below_all=True
        foot_h=max(left_h,right_h)
        drawing.ops.extend(left_draw.ops);drawing.ops.extend(right_draw.ops)
        sep_x=margin+left_w+col_gap/2
        drawing.line(sep_x,y,sep_x,y+foot_h,max(72/300,.3))
        y+=foot_h
        if prop_below_all:
            warn_draw,warn_h=_compact_vector_prop65(margin,y+1.0,usable,body_size*.88)
            drawing.ops.extend(warn_draw.ops);y+=warn_h+1.0
    else:
        left_draw,left_h=_aggregate_paragraphs(ingredients,margin,y,usable,.28)
        drawing.ops.extend(left_draw.ops);y+=left_h+.8
        right_draw,right_h=_aggregate_paragraphs(metadata,margin,y,usable,.30)
        drawing.ops.extend(right_draw.ops);y+=right_h
        if flag(d['Prop65']):
            warn_draw,warn_h=_compact_vector_prop65(margin,y+1.0,usable,body_size*.88)
            drawing.ops.extend(warn_draw.ops);y+=warn_h+1.0

    required_h=y+margin
    metrics={'required_mm':required_h/MM,'body_size':body_size}
    if required_h>page_h+.001:return None,metrics
    for op in drawing.ops:
        if op[0]!='text' or not op[3].strip():continue
        _,tx,ty,text,sz,bo,fam,key=op;asc,desc=pdfmetrics.getAscentDescent(font_for(text,bo,fam),sz)
        if tx<-.001 or ty-asc<-.001 or tx+width(text,sz,bo,fam)>page_w+.001 or ty-desc>page_h+.001:
            return None,metrics
    return drawing,metrics


def _single_tabular_pages(d):
    min_side=min(d['LabelWidth_mm'],d['LabelHeight_mm'])
    if min_side>=95:sizes=(8.0,7.5,7.0,6.5,6.0,5.6,5.2,4.8,4.4,4.0,3.6,3.3)
    elif min_side>=55:sizes=(6.8,6.4,6.0,5.6,5.2,4.8,4.4,4.0,3.6,3.3,3.0)
    else:sizes=(5.6,5.2,4.8,4.4,4.0,3.6,3.3,3.0,2.8)
    last=None;error=None
    for body_size in sizes:
        try:drawing,metrics=_single_tabular_single(d,body_size)
        except InputError as e:error=e;continue
        last=metrics
        if drawing is not None:
            actual=min(op[4] for op in drawing.ops if op[0]=='text' and op[3].strip())
            warnings=[f"FDA 横版单品模板：1 张 {fmt(d['LabelWidth_mm'])}×{fmt(d['LabelHeight_mm'])} mm 标签；自适应正文 {fmt(body_size)}pt，最小文字 {fmt(actual)}pt。"]
            if d['SaturatedFat_g']+d['TransFat_g']>d['TotalFat_g']+.11:warnings.append('请核对脂肪分项：合计高于总脂肪。')
            if d['TotalSugars_g']>d['TotalCarbohydrate_g']:warnings.append('请核对糖和碳水化合物数据。')
            if d['AddedSugars_g']>d['TotalSugars_g']:warnings.append('请核对添加糖和总糖数据。')
            if actual<5:warnings.append(f'当前最小文字为 {actual:.2f} pt；300 dpi 打印时需试印确认，或增大标签尺寸。')
            if flag(d['Prop65']):warnings.append('完整Prop65文字采用矢量警示框自动排版；原版图片的位置与大小仍保留。')
            warnings.extend(_soft_warnings(d))
            return [drawing],warnings
    if last:
        needed=round(last['required_mm']+.5)
        raise InputError(f"FDA 横版模板在当前 {fmt(d['LabelWidth_mm'])}×{fmt(d['LabelHeight_mm'])} mm 标签内无法完整装入；需要约 {fmt(d['LabelWidth_mm'])}×{needed} mm 或更大标签。不会分页或删除信息。")
    if error:raise error
    raise InputError('FDA 横版模板无法装入当前标签，请增大标签尺寸')


def _single_dual_nf(d,styles,x,top,w,body_size,mult):
    """FDA 21 CFR 101.9(e) Dual-Column Nutrition Facts (Per serving | Per container)."""
    drawing=Drawing();scale=body_size/6.0;pad=max(1.4,2.0*scale)
    a=x+pad;b=x+w-pad;inner=b-a;y=top+pad
    if inner<32*MM:raise InputError('FDA 双列营养表宽度不足，请增大标签宽度')

    # Title
    t_fam=styles.get('NutritionTitle',{}).get('font','sans')
    t_sz=_aggregate_fit_size('Nutrition Facts',12.0*scale,True,t_fam,inner,floor=5.0)
    t_asc,t_desc=pdfmetrics.getAscentDescent(font_for('Nutrition Facts',True,t_fam),t_sz)
    drawing.field='NutritionTitle';drawing.family=t_fam
    drawing.text(a,y+t_asc,'Nutrition Facts',t_sz,True);y+=t_asc+abs(t_desc)+.5
    t_thin=max(72/300,.45*scale)
    drawing.line(a,y+t_thin/2,b,y+t_thin/2,t_thin);y+=t_thin+.45

    # Servings & Serving size
    srv_txt=servings_line_text(d['ServingsPerContainer'])
    s_sz=_aggregate_fit_size(srv_txt,body_size*.92,False,'narrow',inner,floor=3.4)
    s_asc,s_desc=pdfmetrics.getAscentDescent(font_for(srv_txt,False,'narrow'),s_sz)
    drawing.field='ServingsPerContainer';drawing.family='narrow'
    drawing.text(a,y+s_asc,srv_txt,s_sz,False);y+=s_asc+abs(s_desc)+.4

    ss_lbl='Serving size';ss_val=d['ServingSize']
    ss_sz=_aggregate_fit_size(ss_lbl+' '+ss_val,body_size*.96,True,'narrow',inner-2.0,floor=3.4)
    ss_asc,ss_desc=pdfmetrics.getAscentDescent(font_for(ss_lbl,True,'narrow'),ss_sz)
    drawing.field='ServingSize';drawing.family='narrow'
    drawing.text(a,y+ss_asc,ss_lbl,ss_sz,True)
    drawing.text(b,y+ss_asc,ss_val,ss_sz,True,'right')
    y+=ss_asc+abs(ss_desc)+.5
    t_thick=max(72/300,1.9*scale)
    drawing.line(a,y+t_thick/2,b,y+t_thick/2,t_thick);y+=t_thick+.55

    # Column geometry: Nutrient name | Per serving | Per container
    min_name_w=width('Total Carbohydrate',body_size*.90,True,'narrow')+2.0*scale
    name_w=min(inner*.44,max(min_name_w,inner*.38))
    col_w=(inner-name_w)/2
    if col_w<9.5*MM:raise InputError('FDA 双列营养表单列宽度不足，请增大标签宽度')
    c1_x=a+name_w;c2_x=c1_x+col_w
    v_start_y=y

    # Per serving | Per container header
    col_hdr_sz=min(_aggregate_fit_size('Per serving',body_size*.86,True,'narrow',col_w-1.4,floor=3.2),
                   _aggregate_fit_size('Per container',body_size*.86,True,'narrow',col_w-1.4,floor=3.2))
    h_asc,h_desc=pdfmetrics.getAscentDescent(font_for('Per container',True,'narrow'),col_hdr_sz)
    drawing.field='DailyValueHeader';drawing.family='narrow'
    drawing.text(c1_x+(col_w-width('Per serving',col_hdr_sz,True,'narrow'))/2,y+h_asc,'Per serving',col_hdr_sz,True)
    drawing.text(c2_x+(col_w-width('Per container',col_hdr_sz,True,'narrow'))/2,y+h_asc,'Per container',col_hdr_sz,True)
    y+=h_asc+abs(h_desc)+.45
    drawing.line(a,y+t_thin/2,b,y+t_thin/2,t_thin);y+=t_thin+.45

    # Compute per-container values dynamically (without _DV overrides)
    container_d={key:round_nutrient(d[key]*mult,key) for key,_,_,_ in ACTIVE_NUTRIENTS}

    # Dual Calories row
    cal_lbl_sz=_aggregate_fit_size('Calories',body_size*1.30,True,'sans',name_w-1.4,floor=4.2)
    cal1_str=nutrient_text(d['Calories'],'Calories')
    cal2_str=nutrient_text(container_d['Calories'],'Calories')
    cal_num_sz=min(_aggregate_fit_size(cal1_str,body_size*1.36,True,'sans',col_w-1.8,floor=4.0),
                   _aggregate_fit_size(cal2_str,body_size*1.36,True,'sans',col_w-1.8,floor=4.0))
    la,ld=pdfmetrics.getAscentDescent(font_for('Calories',True,'sans'),cal_lbl_sz)
    na,nd=pdfmetrics.getAscentDescent(font_for(cal2_str,True,'sans'),cal_num_sz)
    row_h=max(la+abs(ld),na+abs(nd));base=y+row_h-max(abs(ld),abs(nd))
    drawing.field='Calories';drawing.family='sans'
    drawing.text(a,base,'Calories',cal_lbl_sz,True)
    drawing.text(c1_x+(col_w-width(cal1_str,cal_num_sz,True,'sans'))/2,base,cal1_str,cal_num_sz,True)
    drawing.text(c2_x+(col_w-width(cal2_str,cal_num_sz,True,'sans'))/2,base,cal2_str,cal_num_sz,True)
    y+=row_h+.55
    t_med=max(72/300,1.25*scale)
    drawing.line(a,y+t_med/2,b,y+t_med/2,t_med);y+=t_med+.45

    # Sub-header: Amt | %DV* in both columns
    dv_col_w=max(width('100%',body_size*.82,True,'narrow')+1.0,col_w*.40)
    amt1_r=c1_x+col_w-dv_col_w-.5;dv1_r=c1_x+col_w-.7
    amt2_r=c2_x+col_w-dv_col_w-.5;dv2_r=c2_x+col_w-.7
    sub_sz=body_size*.76
    sub_asc,sub_desc=pdfmetrics.getAscentDescent(font_for('%DV*',True,'narrow'),sub_sz)
    drawing.field='DailyValueHeader';drawing.family='narrow'
    drawing.text(amt1_r,y+sub_asc,'Amt',sub_sz,True,'right')
    drawing.text(dv1_r,y+sub_asc,'%DV*',sub_sz,True,'right')
    drawing.text(amt2_r,y+sub_asc,'Amt',sub_sz,True,'right')
    drawing.text(dv2_r,y+sub_asc,'%DV*',sub_sz,True,'right')
    y+=sub_asc+abs(sub_desc)+.4
    t_sub=max(72/300,.55*scale)
    drawing.line(a,y+t_sub/2,b,y+t_sub/2,t_sub);y+=t_sub+.4

    # Nutrient rows
    major={'TotalFat_g','Cholesterol_mg','Sodium_mg','TotalCarbohydrate_g','Protein_g'}
    indented={'SaturatedFat_g','TransFat_g','DietaryFiber_g','TotalSugars_g'}
    double_indented={'AddedSugars_g'}
    val_sz=body_size*.88;v_end_y=y
    for key,name,unit,_ in ACTIVE_NUTRIENTS:
        if key=='Calories':continue
        is_major=key in major
        indent=6.4*scale if key in double_indented else (3.6*scale if key in indented else 0)
        display_name='Incl. Added Sugars' if key=='AddedSugars_g' else name
        lbl_sz=_aggregate_fit_size(display_name,body_size*.90,is_major,'narrow',name_w-indent-1.2,floor=3.0)
        l_asc,l_desc=pdfmetrics.getAscentDescent(font_for(display_name,is_major,'narrow'),lbl_sz)
        r_h=l_asc+abs(l_desc);base_y=y+l_asc
        drawing.field=key;drawing.family='narrow'
        drawing.text(a+indent,base_y,display_name,lbl_sz,is_major)
        # Per serving
        amt1=nutrient_text(d[key],key)+unit
        a1_sz=_aggregate_fit_size(amt1,val_sz,False,'narrow',amt1_r-(c1_x+.7),floor=3.0)
        drawing.field=key;drawing.family='narrow'
        drawing.text(amt1_r,base_y,amt1,a1_sz,False,'right')
        dv1=dv_text(d,key)
        if dv1:
            d1_sz=_aggregate_fit_size(dv1,val_sz,True,'narrow',dv_col_w-.5,floor=3.0)
            drawing.field=key+'_DV' if key+'_DV' in d else key
            drawing.text(dv1_r,base_y,dv1,d1_sz,True,'right')
        # Per container
        amt2=nutrient_text(container_d[key],key)+unit
        a2_sz=_aggregate_fit_size(amt2,val_sz,False,'narrow',amt2_r-(c2_x+.7),floor=3.0)
        drawing.field=key;drawing.family='narrow'
        drawing.text(amt2_r,base_y,amt2,a2_sz,False,'right')
        dv2=dv_text(container_d,key)
        if dv2:
            d2_sz=_aggregate_fit_size(dv2,val_sz,True,'narrow',dv_col_w-.5,floor=3.0)
            drawing.field=key+'_DV' if key+'_DV' in d else key
            drawing.text(dv2_r,base_y,dv2,d2_sz,True,'right')
        y+=r_h+.45
        thick=max(72/300,1.5*scale) if key=='Protein_g' else (max(72/300,.5*scale) if key=='Potassium_mg' else 72/300)
        drawing.line(a,y+thick/2,b,y+thick/2,thick)
        if key=='Potassium_mg':v_end_y=y+thick/2
        y+=thick+.4

    v_thick=max(72/300,.3)
    drawing.line(c1_x,v_start_y,c1_x,v_end_y,v_thick)
    drawing.line(c2_x,v_start_y,c2_x,v_end_y,v_thick)

    y+=.25
    foot_sz=max(3.0,body_size*.78)
    foot_draw,foot_h=_aggregate_paragraphs([[_aggregate_run(NUTRITION_FOOTNOTE,'NutritionFootnote',styles,foot_sz)]],a,y,inner,0)
    drawing.ops.extend(foot_draw.ops);y+=foot_h
    total_h=y+pad-top
    drawing.rect(x,top,w,total_h)
    return drawing,total_h


def _single_dual_column_single(d,body_size,mult):
    styles=json.loads(d['TextStyles'])
    W=d['LabelWidth_mm'];H=d['LabelHeight_mm']
    page_w=W*MM;page_h=H*MM
    margin=READABLE_INK_MARGIN_MM*MM+.35;usable=page_w-2*margin
    if usable<36*MM:raise InputError('FDA 双列标签宽度不足，请增大标签宽度')
    scale=body_size/6.0
    drawing=Drawing();drawing.netweight=d['NetWeight']
    ingredients,metadata=_single_common_paragraphs(d,styles,body_size)

    if W>=90 and W/H>=0.85:
        # 2-column layout: Left = Product info + Ingredients + Metadata + Prop65; Right ~52% = Dual-Column NF
        col_gap=max(2.6,3.8*scale)
        right_w=(usable-col_gap)*.52;left_w=usable-col_gap-right_w
        ly=_single_header(drawing,d,styles,margin,margin,left_w,body_size)
        t_hdr=max(72/300,.6*scale)
        drawing.line(margin,ly+t_hdr/2,margin+left_w,ly+t_hdr/2,t_hdr);ly+=t_hdr+max(.9,1.4*scale)
        ing_draw,ing_h=_aggregate_paragraphs(ingredients,margin,ly,left_w,.35)
        drawing.ops.extend(ing_draw.ops);ly+=ing_h+max(1.0,1.6*scale)
        meta_draw,meta_h=_aggregate_paragraphs(metadata,margin,ly,left_w,.35)
        drawing.ops.extend(meta_draw.ops);ly+=meta_h
        if flag(d['Prop65']):
            warn_draw,warn_h=_compact_vector_prop65(margin,ly+1.2,left_w,body_size*.88)
            drawing.ops.extend(warn_draw.ops);ly+=warn_h+1.2
        nf_draw,nf_h=_single_dual_nf(d,styles,margin+left_w+col_gap,margin,right_w,body_size,mult)
        drawing.ops.extend(nf_draw.ops)
        required_h=max(ly,margin+nf_h)+margin
    else:
        # Tall/narrow layout: Header -> Dual-Column NF -> Ingredients + Metadata + Prop65
        y=_single_header(drawing,d,styles,margin,margin,usable,body_size)
        t_hdr=max(72/300,.6*scale)
        drawing.line(margin,y+t_hdr/2,margin+usable,y+t_hdr/2,t_hdr);y+=t_hdr+max(1.0,1.6*scale)
        nf_draw,nf_h=_single_dual_nf(d,styles,margin,y,usable,body_size,mult)
        drawing.ops.extend(nf_draw.ops);y+=nf_h+max(1.2,1.8*scale)
        ing_draw,ing_h=_aggregate_paragraphs(ingredients,margin,y,usable,.35)
        drawing.ops.extend(ing_draw.ops);y+=ing_h+max(.9,1.4*scale)
        meta_draw,meta_h=_aggregate_paragraphs(metadata,margin,y,usable,.35)
        drawing.ops.extend(meta_draw.ops);y+=meta_h
        if flag(d['Prop65']):
            warn_draw,warn_h=_compact_vector_prop65(margin,y+1.2,usable,body_size*.88)
            drawing.ops.extend(warn_draw.ops);y+=warn_h+1.2
        required_h=y+margin

    metrics={'required_mm':required_h/MM,'body_size':body_size}
    if required_h>page_h+.001:return None,metrics
    for op in drawing.ops:
        if op[0]!='text' or not op[3].strip():continue
        _,tx,ty,text,sz,bo,fam,key=op;asc,desc=pdfmetrics.getAscentDescent(font_for(text,bo,fam),sz)
        if tx<-.001 or ty-asc<-.001 or tx+width(text,sz,bo,fam)>page_w+.001 or ty-desc>page_h+.001:
            return None,metrics
    return drawing,metrics


def _single_dual_column_pages(d):
    mult=parse_servings_number(d.get('ServingsPerContainer')) or 1.0
    min_side=min(d['LabelWidth_mm'],d['LabelHeight_mm'])
    if min_side>=120:sizes=(8.0,7.5,7.0,6.5,6.0,5.6,5.2,4.8,4.4,4.0,3.6)
    elif min_side>=90:sizes=(7.0,6.5,6.0,5.6,5.2,4.8,4.4,4.0,3.6,3.3)
    else:sizes=(6.2,5.8,5.4,5.0,4.6,4.2,3.8,3.5,3.2)
    last=None;error=None
    for body_size in sizes:
        try:drawing,metrics=_single_dual_column_single(d,body_size,mult)
        except InputError as e:error=e;continue
        last=metrics
        if drawing is not None:
            actual=min(op[4] for op in drawing.ops if op[0]=='text' and op[3].strip())
            warnings=[f"FDA 双列单品模板：1 张 {fmt(d['LabelWidth_mm'])}×{fmt(d['LabelHeight_mm'])} mm 标签（每份 + 整包）；自适应正文 {fmt(body_size)}pt，最小文字 {fmt(actual)}pt。"]
            if mult<=1:warnings.append('双列营养表通常用于每包多份包装，当前每包装份数为 1。')
            if d['SaturatedFat_g']+d['TransFat_g']>d['TotalFat_g']+.11:warnings.append('请核对脂肪分项：合计高于总脂肪。')
            if d['TotalSugars_g']>d['TotalCarbohydrate_g']:warnings.append('请核对糖和碳水化合物数据。')
            if d['AddedSugars_g']>d['TotalSugars_g']:warnings.append('请核对添加糖和总糖数据。')
            if actual<5:warnings.append(f'当前最小文字为 {actual:.2f} pt；300 dpi 打印时需试印确认，或增大标签尺寸。')
            if flag(d['Prop65']):warnings.append('完整Prop65文字采用矢量警示框自动排版；原版图片的位置与大小仍保留。')
            warnings.extend(_soft_warnings(d))
            return [drawing],warnings
    if last:
        needed=round(last['required_mm']+.5)
        raise InputError(f"FDA 双列模板在当前 {fmt(d['LabelWidth_mm'])}×{fmt(d['LabelHeight_mm'])} mm 标签内无法完整装入；需要约 {fmt(d['LabelWidth_mm'])}×{needed} mm 或更大标签。不会分页或删除信息。")
    if error:raise error
    raise InputError('FDA 双列模板无法装入当前标签，请增大标签尺寸')


def layout_pages(row):
    d=_to_traditional_label_data(normalize(row))
    if d.get('LabelMode')=='combo' and d.get('ComboPrintMode')=='aggregate':return _aggregate_pages(d)
    if d.get('LabelMode')=='combo' and d.get('ComboPrintMode')=='readable':return _readable_pages(d)
    if d.get('LabelMode')=='single' and d.get('SinglePrintMode')=='tabular':return _single_tabular_pages(d)
    if d.get('LabelMode')=='single' and d.get('SinglePrintMode')=='dual_column':return _single_dual_column_pages(d)
    drawing,warnings=layout(d)
    return [drawing],warnings


def pdf_bytes(rows):
    if not rows: raise InputError('没有产品可以导出')
    drawings=[];seen=set()
    for i,row in enumerate(rows,1):
        try:
            d=normalize(row)
            if d['SKU'] in seen: raise InputError('SKU 重复：'+d['SKU'])
            seen.add(d['SKU'])
            drawings.extend((drawing,d['LabelWidth_mm']*MM,d['LabelHeight_mm']*MM) for drawing in layout_pages(d)[0])
        except InputError as e:
            raise InputError(f"第 {i} 款 / {row.get('SKU','未命名') if isinstance(row,dict) else '未命名'}：{e}") from e
    stream=BytesIO();c=Canvas(stream,pagesize=(SIZE,SIZE),pageCompression=1,initialFontName='LabelSans')
    c.setTitle('Food labels')
    for d,page_w,page_h in drawings:
        c.setPageSize((page_w,page_h))
        for op in d.ops:
            kind,*v=op
            if kind=='text':
                x,y,text,size,bold,family,key=v;c.setFont(font_for(text,bold,family),size);c.drawString(x,page_h-y,text)
            elif kind=='line':
                x,y,x2,y2,thick=v;c.setLineWidth(thick);c.line(x,page_h-y,x2,page_h-y2)
            elif kind=='image':
                x,y,w,h=v;c.drawImage(ImageReader(str(PROP_IMAGE)),x,page_h-y-h,width=w,height=h,mask='auto')
            else:
                x,y,w,h,thick=v;c.setLineWidth(thick);c.rect(x,page_h-y-h,w,h,stroke=1,fill=0)
        c.showPage()
    c.save();return stream.getvalue()

def _svg_drawing(info,d):
    page_w=info['LabelWidth_mm']*MM;page_h=info['LabelHeight_mm']*MM
    parts=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{info['LabelWidth_mm']}mm" height="{info['LabelHeight_mm']}mm" viewBox="0 0 {page_w} {page_h}">',
           '<rect width="100%" height="100%" fill="white"/>']
    for op in d.ops:
        kind,*v=op
        if kind=='text':
            x,y,text,size,bold,font,key=v
            family='ChineseLabel' if font_for(text,bold,font).startswith('Chinese') else {'sans':'LabelSans, Arial, Helvetica, sans-serif','serif':'LabelSerif, Times New Roman, Times, serif','mono':'LabelMono, Courier New, Courier, monospace','narrow':'LabelNarrow, Arial Narrow, sans-serif'}[font]
            parts.append(f'<text data-field="{escape(key)}" x="{x}" y="{y}" font-family="{family}" font-size="{size}" font-weight="{700 if bold else 400}" xml:space="preserve">{escape(text)}</text>')
        elif kind=='line':
            x,y,x2,y2,thick=v;parts.append(f'<line x1="{x}" y1="{y}" x2="{x2}" y2="{y2}" stroke="black" stroke-width="{thick}"/>')
        elif kind=='image':
            x,y,w,h=v
            parts.append(f'<g id="prop65-object"><image id="prop65-image" href="/assets/prop65-warning.png" x="{x}" y="{y}" width="{w}" height="{h}" preserveAspectRatio="xMidYMid meet"/>'
                         f'<rect id="prop65-outline" x="{x}" y="{y}" width="{w}" height="{h}" fill="none" stroke="#176a62" stroke-width=".5" stroke-dasharray="2 1" pointer-events="none"/>'
                         f'<rect id="prop65-resize" x="{x+w-3}" y="{y+h-3}" width="6" height="6" fill="#176a62" stroke="white" stroke-width=".5"/></g>')
        else:
            x,y,w,h,thick=v;parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="none" stroke="black" stroke-width="{thick}"/>')
    parts.append('</svg>')
    return ''.join(parts)


def svg_pages(row):
    info=normalize(row);drawings,warnings=layout_pages(info)
    return [_svg_drawing(info,drawing) for drawing in drawings],warnings


def svg_text(row):
    pages,warnings=svg_pages(row)
    return pages[0],warnings
