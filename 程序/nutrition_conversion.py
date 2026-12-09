"""Convert optional Chinese per-100g/100mL data into per-serving nutrition values."""
import re
from decimal import Decimal, ROUND_HALF_UP
from schema import CHINA_MAP, InputError, flag, number, fmt, round_nutrient

def amount_and_unit(value, field):
    text=str(value or '').strip()
    pattern=r'(\d+(?:\.\d+)?)\s*(g|克|ml|毫升|oz)?' if field=='ServingSize' else r'(\d+(?:\.\d+)?)\s*(g|克|ml|毫升)?'
    match=re.fullmatch(pattern,text,re.I)
    if not match and field=='ServingSize':
        match=re.search(r'[（(]\s*(\d+(?:\.\d+)?)\s*(g|克|ml|毫升)\s*[)）]',text,re.I)
        if not match:
            match=re.search(r'(\d+(?:\.\d+)?)\s*(g|克|ml|毫升|oz)\b',text,re.I)
    if not match or number(match[1],field)<=0:
        raise InputError(('净含量' if field=='NetWeight' else '每份大小')+'必须包含大于 0 的克数或毫升数，才能换算每100g/100mL数据；例如 60g、250mL 或 1 bottle (330mL)')
    unit_raw=(match[2] or '').lower()
    if unit_raw=='oz':
        return Decimal(match[1])*Decimal('28.3495'),'g'
    unit='mL' if unit_raw in ('ml','毫升') else 'g'
    return Decimal(match[1]),unit

def grams(value, field):
    return amount_and_unit(value, field)[0]

def convert_nutrition(row):
    if not isinstance(row,dict):raise InputError('产品数据必须为字段对象')
    basis=row.get('ChinaServingBasis') or 'package'
    if basis not in ('package','serving'):raise InputError('中国营养换算依据请选择整包或每份')
    # Validate optional source data even in manual mode; blank remains unknown.
    source={key:Decimal(str(number(row[key],key))) for key in CHINA_MAP if row.get(key) not in ('',None)}
    enabled=flag(row.get('ChinaNutritionEnabled'),bool(source))
    result={'enabled':enabled,'basis':basis,'grams':None,'unit':'g','updates':{},'converted':[],
            'missing':[target for key,target in CHINA_MAP.items() if key not in source]}
    if not enabled:return result
    amount,unit=amount_and_unit(row.get('NetWeight') if basis=='package' else row.get('ServingSize'), 'NetWeight' if basis=='package' else 'ServingSize')
    result['grams']=float(amount)
    result['unit']=unit
    if basis=='package':
        result['updates'].update(ServingSize=fmt(float(amount))+unit,ServingsPerContainer='1')
    for key,value in source.items():
        target=CHINA_MAP[key]
        value=value*amount/Decimal(100)
        if target=='Calories':value/=Decimal('4.184')
        result['updates'][target]=round_nutrient(value,target)
        result['converted'].append(target)
        # CN NRV% is not US %DV; recalculate US %DV for changed amounts.
        if target+'_DV' in row:result['updates'][target+'_DV']=''
    return result
