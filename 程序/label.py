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
from schema import normalize, flag, fmt, nutrient_text, dv_text, InputError, PROP65_ASPECT, ACTIVE_NUTRIENTS
from reportlab.lib.utils import ImageReader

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
        text=str(text)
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
    servings=component['ServingsPerContainer']
    line_text('ServingsPerContainer',[(f"{servings} serving{'s' if servings!='1' else ''} per container",False)],7)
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
    rows=[('Total Fat','TotalFat_g','g',True,0),('Saturated Fat','SaturatedFat_g','g',False,5),('Trans Fat','TransFat_g','g',False,5),('Cholesterol','Cholesterol_mg','mg',True,0),('Sodium','Sodium_mg','mg',True,0),('Total Carbohydrate','TotalCarbohydrate_g','g',True,0),('Dietary Fiber','DietaryFiber_g','g',False,5),('Total Sugars','TotalSugars_g','g',False,5),('Protein','Protein_g','g',True,0),('Vitamin D','VitaminD_mcg','mcg',False,0),('Calcium','Calcium_mg','mg',False,0),('Iron','Iron_mg','mg',False,0),('Potassium','Potassium_mg','mg',False,0)]
    for name,key,unit_name,bold,indent in rows:
        indent*=unit
        runs=[(name+' ',bold),(nutrient_text(component[key],key)+unit_name,False)]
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
        add(prefix+'Ingredients',[(component['Ingredients'],False)],7.5,1.3,own_styles)
        if component['SaturatedFat_g']+component['TransFat_g']>component['TotalFat_g']+.11:
            warnings.append(component['ComponentName']+'：请核对脂肪分项，合计高于总脂肪。')
        if component['TotalSugars_g']>component['TotalCarbohydrate_g']:
            warnings.append(component['ComponentName']+'：请核对糖和碳水化合物数据。')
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
    return out,warnings


def _text_overlaps(op,rect):
    _,x,y,text,size,bold,family,key=op
    ix,iy,iw,ih=rect
    ascent,descent=pdfmetrics.getAscentDescent(font_for(text,bold,family),size)
    return bool(text.strip() and x<ix+iw and x+width(text,size,bold,family)>ix and y-ascent<iy+ih and y-descent>iy)

def layout(row):
    d=normalize(row); out=Drawing(); warnings=[]
    if d.get('LabelMode')=='combo' and d.get('ComboPrintMode')=='readable':
        pages,warnings=_readable_pages(d);return pages[0],warnings
    if d.get('LabelMode')=='combo':return combo_layout(d)
    if d['SaturatedFat_g']+d['TransFat_g']>d['TotalFat_g']+.11:warnings.append('请核对脂肪分项：合计高于总脂肪。')
    if d['TotalSugars_g']>d['TotalCarbohydrate_g']:warnings.append('请核对糖和碳水化合物数据。')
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
        x=56*MM;top=5*MM;w=38*MM;h=92*MM;pad=3.2
        a=x+pad;b=x+w-pad;inner=b-a
        panel.rect(x,top,w,h)
        y=top+4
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
        line_text('NutritionTitle',[('Nutrition Facts',True)],title_size);y+=3.5
        serving=f"{d['ServingsPerContainer']} serving{'s' if d['ServingsPerContainer']!='1' else ''} per container"
        line_text('ServingsPerContainer',[(serving,False)],7);y+=3.5
        size,first=line_text('ServingSize',[('Serving size',True)],8,inner*.65)
        panel.text(b,first,d['ServingSize'],min(size,inner*.32/max(width(d['ServingSize'],1,True,panel.family),.01)),styles.get('ServingSize',{}).get('bold',True),'right')
        y+=7;panel.line(a,y,b,y,5);y+=5
        line_text('Calories',[('Amount per serving',True)],6);y+=3
        size,first=line_text('Calories',[('Calories',True)],16,inner*.65)
        panel.text(b,first,nutrient_text(d['Calories'],'Calories'),min(size*19/16,inner*.34/max(width(nutrient_text(d['Calories'],'Calories'),1,True,panel.family),.01)),styles.get('Calories',{}).get('bold',True),'right')
        y+=7;panel.line(a,y,b,y,3.5);y+=4
        line_text('DailyValueHeader',[('% Daily Value*',True)],6.4,right=True);y+=4
        rows=[('Total Fat','TotalFat_g','g',True,0),('Saturated Fat','SaturatedFat_g','g',False,5),('Trans Fat','TransFat_g','g',False,5),('Cholesterol','Cholesterol_mg','mg',True,0),('Sodium','Sodium_mg','mg',True,0),('Total Carbohydrate','TotalCarbohydrate_g','g',True,0),('Dietary Fiber','DietaryFiber_g','g',False,5),('Total Sugars','TotalSugars_g','g',False,5),('Protein','Protein_g','g',True,0),('Vitamin D','VitaminD_mcg','mcg',False,0),('Calcium','Calcium_mg','mg',False,0),('Iron','Iron_mg','mg',False,0),('Potassium','Potassium_mg','mg',False,0)]
        for name,key,unit,bold,indent in rows:
            runs=[(name+' ',bold),(nutrient_text(d[key],key)+unit,False)];dv=dv_text(d,key)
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


def _readable_line_height(line):
    return sum(_readable_metrics(line))+.4


def _readable_draw_line(drawing,x,top,line):
    ascent,_=_readable_metrics(line);baseline=top+ascent
    for text,bold,size,family,key,_ in line:
        drawing.field=key;drawing.family=family
        if key in ('ProductName','ChineseName') and text==drawing.netweight:drawing.field='NetWeight'
        drawing.text(x,baseline,text,size,bold);x+=width(text,size,bold,family)


def _readable_paragraphs(paragraphs,x,top,w,paragraph_gap=.35):
    drawing=Drawing();y=top
    for runs in paragraphs:
        for line in _readable_lines(runs,w):
            _readable_draw_line(drawing,x,y,line);y+=_readable_line_height(line)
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
    drawing=Drawing();pad=.75;y=top+pad;inner=w-2*pad
    if inner<16*MM:raise InputError('独立营养表列宽不足，请增大单张标签宽度；不会合并表、分页或缩小文字到6pt以下')
    styles=json.loads(component['TextStyles']);prefix='Components.'+component['id']+'.'
    def runs(text,key,size=None,bold=False):
        return [_readable_run(text,prefix+key,styles,body_size if size is None else size,bold)]
    def textline(items):
        nonlocal y
        for line in _readable_lines(items,inner):
            _readable_draw_line(drawing,x+pad,y,line);y+=_readable_line_height(line)
    def divider(thickness=.24):
        nonlocal y
        thickness=max(72/300,thickness)
        # The previous line height already provides .4pt below its glyph box.
        drawing.line(x+pad,y+thickness/2,x+w-pad,y+thickness/2,thickness);y+=thickness+.4
    textline(runs(component['ComponentName'],'ComponentName',bold=True))
    textline(runs('Nutrition Facts','NutritionTitle',7.5,True))
    serving=component['ServingsPerContainer'];noun='serving' if serving=='1' else 'servings'
    textline(runs(serving+' '+noun+' per container','ServingsPerContainer'))
    textline(runs('Serving size '+component['ServingSize'],'ServingSize',bold=True))
    divider(.75)
    left=runs('Amount per serving','DailyValueHeader')
    right=runs('%DV*','DailyValueHeader',bold=True)
    lw=sum(width(t[0],t[2],t[1],t[3]) for t in left);rw=sum(width(t[0],t[2],t[1],t[3]) for t in right)
    if lw+rw+1.5<=inner:
        line=_readable_lines(left,inner)[0]
        _readable_draw_line(drawing,x+pad,y,line)
        _readable_draw_line(drawing,x+w-pad-rw,y,_readable_lines(right,inner)[0]);y+=max(_readable_line_height(line),_readable_line_height(_readable_lines(right,inner)[0]))
    else:textline(left);textline(right)
    # Every amount and DV keeps the compound editor field for this package.
    calories=runs('Calories ','Calories',7.5,True)+runs(nutrient_text(component['Calories'],'Calories'),'Calories',7.5,True)
    textline(calories);divider(.75)
    major={'TotalFat_g','Cholesterol_mg','Sodium_mg','TotalCarbohydrate_g','Protein_g'}
    for key,name,unit,reference in ACTIVE_NUTRIENTS:
        if key=='Calories':continue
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
    textline(runs(NUTRITION_FOOTNOTE,'NutritionFootnote'))
    # Last line already ends with .4pt of clearance. A half-border width
    # preserves that gap without adding a second block of footer whitespace.
    y+=.35;drawing.rect(x,top,w,y-top)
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
    drawing=Drawing();pad=2.0;y=top+pad;inner=w-2*pad
    def paragraph(runs):
        nonlocal y
        for line in _readable_lines(runs,inner):
            _readable_draw_line(drawing,x+pad,y,line);y+=_readable_line_height(line)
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
    y+=max(_readable_line_height([(text,True,size,'narrow','Prop65',False)]),icon_h)+.4
    paragraph([_readable_run('WARNING: ','Prop65',{},body_size,True),_readable_run(PROP65_VECTOR_TEXT,'Prop65',{},body_size)])
    y+=.3
    paragraph([_readable_run('For more information: www.P65Warnings.ca.gov','Prop65',{},body_size)])
    y+=pad;drawing.rect(x,top,w,y-top)
    return drawing,y-top


def _readable_single(d,body_size):
    components=json.loads(d['Components']);styles=json.loads(d['TextStyles'])
    # The rectangle's .7pt stroke extends outside its centerline. Include
    # half of it so all printed ink retains a true 2mm page margin.
    page_w=d['LabelWidth_mm']*MM;page_h=d['LabelHeight_mm']*MM;margin=READABLE_INK_MARGIN_MM*MM+.35;usable=page_w-2*margin
    drawing=Drawing();drawing.netweight=d['NetWeight']
    headers=[_readable_run(d['ProductName']+' '+d['NetWeight'],'ProductName',styles,7.5,True)]
    if flag(d['ChineseNameEnabled']) and d['ChineseName']:
        headers.append(_readable_run('   '+d['ChineseName']+' '+d['NetWeight'],'ChineseName',styles,7.5,True))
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
    # Four independent panels occupy one horizontal band. Additional packages
    # use another band on this same sheet, never another physical label.
    nutrition_h=0
    for offset in range(0,len(components),4):
        group=components[offset:offset+4]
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
             'metadata_mm':info_h/MM,'warning_mm':warning_h/MM,'nutrition_mm':(nutrition_h-.6)/MM,'required_mm':required_h/MM}
    if required_h>page_h+.001:return None,metrics
    for op in drawing.ops:
        if op[0]!='text' or not op[3].strip():continue
        _,x,y,text,size,bold,family,key=op;ascent,descent=pdfmetrics.getAscentDescent(font_for(text,bold,family),size)
        if size<READABLE_MIN-.001 or x<-.001 or y-ascent<-.001 or x+width(text,size,bold,family)>page_w+.001 or y-descent>page_h+.001:
            raise InputError('清晰打印内容超出单张标签边界，请减小过大的字号或增大单张尺寸')
    return drawing,metrics


def _readable_pages(d):
    last=None;error=None
    for body_size in (6.0,):
        try:drawing,metrics=_readable_single(d,body_size)
        except InputError as e:error=e;continue
        last=metrics
        if drawing is not None:
            actual=min(op[4] for op in drawing.ops if op[0]=='text' and op[3].strip())
            warnings=[f"清晰打印：1 张 {fmt(d['LabelWidth_mm'])}×{fmt(d['LabelHeight_mm'])} mm 标签，{len(json.loads(d['Components']))} 张独立 Nutrition Facts；完整资料与营养数据使用矢量文字，最小字号 {fmt(actual)}pt。"]
            if flag(d['Prop65']):warnings.append('完整Prop65文字采用矢量警示框自动排版；原版图片的位置与大小仍保留。')
            return [drawing],warnings
    if last:
        needed=round(last['required_mm']+.5)
        raise InputError(f"全部信息在当前 {fmt(d['LabelWidth_mm'])}×{fmt(d['LabelHeight_mm'])} mm 单张标签内无法以至少6pt完整装入；需要约 {fmt(d['LabelWidth_mm'])}×{needed} mm 或更大单张标签。不会分页、删除信息或继续缩小字体。")
    if error:raise error
    raise InputError('全部信息不能以至少6pt装入当前单张标签，请增大单张标签尺寸')

def layout_pages(row):
    d=normalize(row)
    if d.get('LabelMode')=='combo' and d.get('ComboPrintMode')=='readable':return _readable_pages(d)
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
