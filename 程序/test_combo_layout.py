"""Combination nutrition/geometry regressions without touching the library."""
import json
import unittest
from copy import deepcopy
from io import BytesIO
from pypdf import PdfReader
from reportlab.pdfbase import pdfmetrics

from label import MM,font_for,layout,pdf_bytes,svg_text,width
from schema import SAMPLE,ACTIVE_NUTRIENTS,InputError,PROP65_ASPECT


def combo_product(size=100,columns='auto',long=False):
    components=[]
    for identifier,name,amount,calories in [
        ('topping','Crab meal toppings',100,212),('noodles','Noodles',100,367),
        ('vinegar','Crab vinegar sauce',7,6),('oil','Scallion oil',3,27),
    ]:
        components.append(dict(id=identifier,ComponentName=name,NetWeight=amount,
                               Ingredients=('Water, crab meat, crab roe, carrot, egg, edible vegetable oil, '
                                            'ginger, shallot, scallion, rice wine, oyster sauce, maize oil. ')*4
                                           if long and identifier=='topping' else 'Water, wheat flour, salt.',
                               Calories=calories,TotalFat_g=amount/10))
    row=deepcopy(SAMPLE)
    row.update(SKU='COMBO-'+str(size),ProductName='BUDENG Suzhou Crab Noodle',ChineseName='不等苏式蟹黄面',
               NetWeight=210,Ingredients='',LabelMode='combo',Components=json.dumps(components),
               LabelWidth_mm=size,LabelHeight_mm=size,ComboColumns=columns,
               Prop65X_mm=size*.03,Prop65Y_mm=size*.78,Prop65Width_mm=size*.25)
    return row


class ComboLayoutTests(unittest.TestCase):
    def test_four_independent_panels_at_100_and_80(self):
        for size in (100,80):
            row=combo_product(size);drawing,warnings=layout(row)
            text=[op for op in drawing.ops if op[0]=='text']
            self.assertEqual(sum(op[3]=='Nutrition Facts' for op in text),4)
            for identifier,calories,serving in [('topping','212','100g'),('noodles','367','100g'),('vinegar','6','7g'),('oil','27','3g')]:
                prefix='Components.'+identifier+'.'
                self.assertTrue(any(op[-1]==prefix+'Calories' and op[3]==calories for op in text))
                self.assertTrue(any(op[-1]==prefix+'ServingSize' and op[3]==serving for op in text))
                for key,_,_,_ in ACTIVE_NUTRIENTS:
                    self.assertTrue(any(op[-1]==prefix+key for op in text),key)
            self.assertTrue(any('300 dpi' in warning for warning in warnings))
            self.assertTrue(all(op[-1]>=72/300 for op in drawing.ops if op[0]=='line'))
            svg,_=svg_text(row)
            self.assertIn('data-field="Components.vinegar.Ingredients"',svg)
            self.assertIn('data-field="Components.oil.ComponentName"',svg)
            self.assertNotIn('Added Sugars',svg)
            self.assertNotIn(row['DataNote'],svg)

    def test_fixed_four_columns_aligned_and_nonoverlapping(self):
        for size in (100,80):
            drawing,_=layout(combo_product(size,'4',long=True))
            panels=[op for op in drawing.ops if op[0]=='rect']
            self.assertEqual(len(panels),4)
            self.assertEqual(len({round(panel[2],5) for panel in panels}),1)
            self.assertTrue(all(panels[index][1]+panels[index][3]<panels[index+1][1] for index in range(3)))
            image=next(op for op in drawing.ops if op[0]=='image')
            self.assertAlmostEqual(image[1],size*.03*MM)
            self.assertAlmostEqual(image[2],size*.78*MM)
            self.assertAlmostEqual(image[3],size*.25*MM)
            self.assertAlmostEqual(image[4],image[3]*PROP65_ASPECT)
            _,ix,iy,iw,ih=image
            for _,x,y,w,h,_ in panels:
                self.assertFalse(x<ix+iw and x+w>ix and y<iy+ih and y+h>iy)
            for op in drawing.ops:
                if op[0]!='text' or not op[3].strip():continue
                _,x,y,value,point_size,bold,family,key=op
                ascent,descent=pdfmetrics.getAscentDescent(font_for(value,bold,family),point_size)
                self.assertGreaterEqual(x,-.001)
                self.assertGreaterEqual(y-ascent,-.001)
                self.assertLessEqual(x+width(value,point_size,bold,family),size*MM+.001)
                self.assertLessEqual(y-descent,size*MM+.001)
                self.assertFalse(x<ix+iw and x+width(value,point_size,bold,family)>ix and y-ascent<iy+ih and y-descent>iy,
                                 f'{value!r} overlaps Prop65')

    def test_nutrition_text_keeps_clear_of_rules(self):
        drawing,_=layout(combo_product())
        panels=[op for op in drawing.ops if op[0]=='rect']
        for _,px,py,pw,ph,_ in panels:
            lines=[op for op in drawing.ops if op[0]=='line' and px<=op[1]<=px+pw and py<=op[2]<=py+ph]
            for op in drawing.ops:
                if op[0]!='text' or not op[3].strip() or not (px<=op[1]<=px+pw and py<=op[2]<=py+ph):continue
                _,x,y,value,point_size,bold,family,key=op
                ascent,descent=pdfmetrics.getAscentDescent(font_for(value,bold,family),point_size)
                for _,_,ly,_,_,thickness in lines:
                    distance=(y-ascent)-(ly+thickness/2) if ly<y else (ly-thickness/2)-(y-descent)
                    self.assertGreaterEqual(distance,.39,f'{value!r} touches divider')

    def test_vector_pdf_dimensions_and_bold_chinese(self):
        rows=[combo_product(100),combo_product(80)]
        pages=PdfReader(BytesIO(pdf_bytes(rows))).pages
        for size,page in zip((100,80),pages):
            self.assertAlmostEqual(float(page.mediabox.width),size*MM,places=4)
            self.assertAlmostEqual(float(page.mediabox.height),size*MM,places=4)
            text=page.extract_text()
            self.assertIn('不等蘇式蟹黃麵',text)
            self.assertEqual(text.count('Nutrition Facts'),4)
            operators={operator for args,operator in page.get_contents().operations}
            self.assertTrue({b'Tj',b'l',b're'}.issubset(operators))
            self.assertEqual(len(page.images),1)
            names=[]
            for font in page['/Resources']['/Font'].values():
                font=font.get_object();names.append(str(font['/BaseFont']))
                self.assertIn('/FontFile2',font['/FontDescriptor'].get_object())
            self.assertTrue(any('NotoSansSC-Bold' in name for name in names))

    def test_component_typography_is_independent(self):
        row=combo_product(160)
        # Stale single-label nutrient styles must not leak into every component.
        row['TextStyles']=json.dumps({'Calories':{'font':'mono','bold':False}})
        components=json.loads(row['Components'])
        components[0]['TextStyles']=json.dumps({'Calories':{'font':'serif','bold':False,'mode':'single'},
                                               'Ingredients':{'font':'mono','bold':True}})
        row['Components']=json.dumps(components)
        drawing,_=layout(row)
        changed=[op for op in drawing.ops if op[0]=='text' and op[-1]=='Components.topping.Calories']
        untouched=[op for op in drawing.ops if op[0]=='text' and op[-1]=='Components.noodles.Calories']
        self.assertTrue(all(op[-2]=='serif' and not op[5] for op in changed))
        self.assertTrue(all(op[-2]=='sans' and op[5] for op in untouched))
        ingredients=[op for op in drawing.ops if op[0]=='text' and op[-1]=='Components.topping.Ingredients']
        self.assertTrue(all(op[-2]=='mono' and op[5] for op in ingredients))

    def test_per_component_allergens_in_panels_svg_and_pdf(self):
        row=combo_product(120)
        row.update(AllergenEnabled='YES',Contains='Wheat, Soy',MayContain='Peanuts')
        components=json.loads(row['Components'])
        components[0]['Contains']='Crustacean Shellfish (Crab), Egg'
        components[0]['MayContain']='Sesame'
        components[0]['TextStyles']=json.dumps({'Contains':{'font':'serif'},'MayContain':{'font':'mono','bold':False}})
        components[1]['Contains']='Wheat'
        row['Components']=json.dumps(components)
        drawing,_=layout(row)
        crab_c=[op for op in drawing.ops if op[0]=='text' and op[-1]=='Components.topping.Contains']
        crab_m=[op for op in drawing.ops if op[0]=='text' and op[-1]=='Components.topping.MayContain']
        noodle_c=[op for op in drawing.ops if op[0]=='text' and op[-1]=='Components.noodles.Contains']
        vinegar_c=[op for op in drawing.ops if op[0]=='text' and op[-1]=='Components.vinegar.Contains']
        parent_c=[op for op in drawing.ops if op[0]=='text' and op[-1]=='Contains']
        parent_m=[op for op in drawing.ops if op[0]=='text' and op[-1]=='MayContain']
        self.assertTrue(crab_c)
        self.assertIn('Crustacean Shellfish (Crab), Egg',''.join(op[3] for op in crab_c))
        self.assertTrue(all(op[5] and op[6]=='serif' for op in crab_c if op[3].strip()))
        self.assertTrue(crab_m)
        self.assertIn('May contain:',''.join(op[3] for op in crab_m))
        self.assertIn('Sesame',''.join(op[3] for op in crab_m))
        self.assertTrue(all((not op[5]) and op[6]=='mono' for op in crab_m if op[3].strip()))
        self.assertTrue(noodle_c)
        self.assertIn('Wheat',''.join(op[3] for op in noodle_c))
        self.assertTrue(all(op[5] for op in noodle_c if op[3].strip()))
        self.assertFalse(vinegar_c)
        self.assertIn('Wheat, Soy',''.join(op[3] for op in parent_c))
        self.assertIn('Peanuts',''.join(op[3] for op in parent_m))
        svg,_=svg_text(row)
        self.assertIn('data-field="Components.topping.Contains"',svg)
        self.assertIn('data-field="Components.topping.MayContain"',svg)
        self.assertIn('data-field="Components.noodles.Contains"',svg)
        pdf=PdfReader(BytesIO(pdf_bytes([row])))
        text=pdf.pages[0].extract_text()
        self.assertIn('Crustacean Shellfish',text)
        self.assertIn('Sesame',text)
        self.assertIn('Peanuts',text)

    def test_tiny_combination_reports_actionable_fit_error(self):
        with self.assertRaisesRegex(InputError,'组合标签.*增大标签尺寸'):
            layout(combo_product(20))


if __name__=='__main__':unittest.main()
