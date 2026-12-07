"""Print-size content and geometry checks for readable combination labels."""
from copy import deepcopy
from io import BytesIO
import json
import re
import unittest
import xml.etree.ElementTree as ET
from pypdf import PdfReader
from reportlab.pdfbase import pdfmetrics

from label import MM,READABLE_MIN,READABLE_INK_MARGIN_MM,NUTRITION_FOOTNOTE,PROP65_VECTOR_TEXT,font_for,width,layout,layout_pages,pdf_bytes,svg_pages,svg_text
from schema import SAMPLE,ACTIVE_NUTRIENTS,normalize,InputError,nutrient_text,dv_text


def reference_row(size=100):
    row=deepcopy(SAMPLE)
    components=[
        dict(id='crab',ComponentName='Crab meal toppings',ComponentChineseName='',NetWeight=100,
             Ingredients='Water, crab meal (crab meat, crab roe), carrot, scrambled egg (quick-freezing prepared food), crab oil (edible vegetable oil, ginger, carrot, shallot, hairy crab), chicken flavor compound seasoning, scallion oil (edible vegetable oil, onion, scallion, shallot, ginger), salted duck egg yolk, ginger, oyster sauce, rice wine, thickener, edible salt, flavor enhancer, maize oil, colour, antioxidant, flavouring agent.',
             Calories=212,TotalFat_g=18.5,Sodium_mg=862,TotalCarbohydrate_g=6.2,Protein_g=5.8),
        dict(id='noodles',ComponentName='Noodles',ComponentChineseName='',NetWeight=100,
             Ingredients='Wheat flour, water, cassava starch, gluten, edible salt.',Calories=367,TotalFat_g=.6,Sodium_mg=576,TotalCarbohydrate_g=74.6,Protein_g=14.3),
        dict(id='vinegar',ComponentName='Crab vinegar sauce',ComponentChineseName='',NetWeight=7,
             Ingredients='Brewed vinegar (water, glutinous rice, rice, wheat bran, sugar, edible salt), water, white sugar, brewed soy sauce (water, soybeans, wheat, edible salt, sweeteners), ginger, corn flavoured sauce powder (corn, edible salt).',Calories=6,Sodium_mg=56,TotalCarbohydrate_g=1.3,Protein_g=.2),
        dict(id='oil',ComponentName='Scallion oil',ComponentChineseName='',NetWeight=3,
             Ingredients='Edible vegetable oil (containing antioxidant), green onions, onions, shallots, ginger.',Calories=27,TotalFat_g=3),
    ]
    row.update(SKU='6971211706194',ProductName='BUDENG Suzhou Crab Noodle',ChineseName='不等苏式蟹黄面',NetWeight=210,
               Ingredients='',LabelMode='combo',ComboPrintMode='readable',Components=json.dumps(components,ensure_ascii=False),
               Manufacturer='Dingfu Food Technology (Jiangsu) Co., Ltd',
               Address='No. 18 Huaxi Road, Economic Development Zone, Xinghua City, Taizhou City, Jiangsu Province, China. No. 9 and 10 Seasoning Cluster Area, Development Zone',
               AllergenEnabled='YES',Contains='Wheat, Soy, Egg, Crustacean Shellfish (Crab)',
               Storage='Store in a dry and cool place at room temperature',ShelfLife='see outer package code',TextStyles='{}',
               LabelWidth_mm=size,LabelHeight_mm=size,Prop65X_mm=3*size/100,Prop65Y_mm=78*size/100,Prop65Width_mm=25*size/100)
    return row


def compact(value):return re.sub(r'\s+','',value)


class ReadableLayoutTests(unittest.TestCase):
    def component_panel(self,drawing,component):
        """Find a component's own table, rather than its common ingredients text."""
        prefix='Components.'+component['id']+'.'
        titles=[op for op in drawing.ops if op[0]=='text' and op[-1]==prefix+'NutritionTitle' and op[3].strip()]
        self.assertTrue(titles)
        _,tx,ty,*_=titles[0]
        borders=[op for op in drawing.ops if op[0]=='rect' and op[1]<=tx<=op[1]+op[3] and op[2]<=ty<=op[2]+op[4]]
        self.assertEqual(len(borders),1)
        return borders[0],titles

    def assert_component_heading(self,drawing,component):
        panel,titles=self.component_panel(drawing,component)
        _,px,py,pw,ph,_=panel
        key='Components.'+component['id']+'.ComponentName'
        headings=[op for op in drawing.ops if op[0]=='text' and op[-1]==key and op[3].strip()
                  and px<=op[1]<=px+pw and py<=op[2]<=py+ph]
        self.assertTrue(headings,component['ComponentName']+' is missing above its Nutrition Facts table')
        self.assertEqual(compact(''.join(op[3] for op in headings)),compact(component['ComponentName']))
        title_top=min(op[2]-pdfmetrics.getAscent(font_for(op[3],op[5],op[6]),op[4]) for op in titles)
        for op in headings:
            _,x,y,text,size,bold,family,_=op
            ascent,descent=pdfmetrics.getAscentDescent(font_for(text,bold,family),size)
            self.assertGreaterEqual(size,READABLE_MIN)
            self.assertGreaterEqual(x,px)
            self.assertGreaterEqual(y-ascent,py)
            self.assertLessEqual(x+width(text,size,bold,family),px+pw)
            self.assertLessEqual(y-descent,title_top-.001)
        return panel,headings

    def assert_geometry(self,row,pages):
        for drawing in pages:
            self.assertFalse(any(op[0]=='text' and op[-1]=='SKU' for op in drawing.ops))
            self.assertFalse(any(op[0]=='image' for op in drawing.ops))
            for op in drawing.ops:
                if op[0]=='line':self.assertGreaterEqual(op[-1],72/300)
                if op[0]!='text' or not op[3].strip():continue
                _,x,y,text,size,bold,family,key=op
                ascent,descent=pdfmetrics.getAscentDescent(font_for(text,bold,family),size)
                self.assertGreaterEqual(size,READABLE_MIN)
                self.assertGreaterEqual(x,-.001)
                self.assertGreaterEqual(y-ascent,-.001)
                self.assertLessEqual(x+width(text,size,bold,family),row['LabelWidth_mm']*MM+.001)
                self.assertLessEqual(y-descent,row['LabelHeight_mm']*MM+.001)

    def test_reference_one_100mm_page_with_vector_warning(self):
        row=reference_row();before=deepcopy(row);pages,warnings=layout_pages(row)
        self.assertEqual(row,before)
        self.assertEqual(len(pages),1)
        self.assert_geometry(row,pages)
        text=compact(''.join(op[3] for page in pages for op in page.ops if op[0]=='text'))
        for value in ('CALIFORNIA PROPOSITION','65 WARNING','WARNING:',PROP65_VECTOR_TEXT,
                      'For more information: www.P65Warnings.ca.gov',NUTRITION_FOOTNOTE):
            self.assertIn(compact(value),text)
        self.assertTrue(any('矢量' in warning for warning in warnings))
        normalized=normalize(row)
        self.assertEqual(normalized['Prop65X_mm'],3)
        self.assertEqual(normalized['Prop65Y_mm'],78)
        self.assertEqual(normalized['Prop65Width_mm'],25)

    def test_each_independent_table_starts_with_its_own_english_name(self):
        row=reference_row();pages,_=layout_pages(row)
        self.assertEqual(len(pages),1)
        self.assert_geometry(row,pages)
        components=json.loads(normalize(row)['Components'])
        borders=[]
        for component in components:
            panel,headings=self.assert_component_heading(pages[0],component)
            self.assertTrue(all(op[5] for op in headings),'Default component headings must be bold')
            borders.append(panel)
        self.assertEqual(len(set(borders)),4)

    def test_english_headings_keep_click_fields_in_svg_and_positions_in_vector_pdf(self):
        row=reference_row();drawing=layout_pages(row)[0][0]
        svg=ET.fromstring(svg_text(row)[0])
        svg_texts=svg.findall('{http://www.w3.org/2000/svg}text')
        pdf=PdfReader(BytesIO(pdf_bytes([row])))
        self.assertEqual(len(pdf.pages),1)
        page=pdf.pages[0];pdf_text=[]
        def collect(text,cm,tm,font,size):
            if text.strip():pdf_text.append((tm[4],100*MM-tm[5],text))
        page.extract_text(visitor_text=collect)
        self.assertEqual(len(page.images),0)
        for component in json.loads(normalize(row)['Components']):
            panel,headings=self.assert_component_heading(drawing,component)
            _,px,py,pw,ph,_=panel
            key='Components.'+component['id']+'.ComponentName'
            heading_bottom=max(op[2] for op in headings)
            elements=[node for node in svg_texts if node.get('data-field')==key
                      and px<=float(node.get('x'))<=px+pw and py<=float(node.get('y'))<=py+ph]
            self.assertEqual(compact(''.join(node.text or '' for node in elements)),compact(component['ComponentName']))
            printed=[text for x,y,text in pdf_text if px-.001<=x<=px+pw+.001 and py-.001<=y<=heading_bottom+.001]
            self.assertEqual(compact(''.join(printed)),compact(component['ComponentName']))

    def test_long_english_heading_wraps_completely_above_its_table(self):
        row=reference_row();row['LabelHeight_mm']=160
        components=json.loads(row['Components'])
        components[0]['ComponentName']='Crab Meal Toppings with Carrot and Scrambled Egg in Seasoned Ginger Sauce'
        row['Components']=json.dumps(components)
        pages,_=layout_pages(row)
        self.assertEqual(len(pages),1)
        self.assert_geometry(row,pages)
        _,heading=self.assert_component_heading(pages[0],components[0])
        self.assertGreater(len({op[2] for op in heading}),1)
        for component in components[1:]:self.assert_component_heading(pages[0],component)

    def test_every_component_amount_dv_and_common_field_survives(self):
        for size in (100,):
            row=reference_row(size);pages,_=layout_pages(row);self.assert_geometry(row,pages)
            normalized=normalize(row);components=json.loads(normalized['Components'])
            by_key={}
            for drawing in pages:
                for op in drawing.ops:
                    if op[0]=='text':by_key[op[-1]]=by_key.get(op[-1],'')+op[3]
            for key in ('Manufacturer','Address','ProductionDateText','ShelfLife','CountryOfOrigin','Storage','Contains'):
                self.assertIn(compact(normalized[key]),compact(by_key[key]))
            for component in components:
                prefix='Components.'+component['id']+'.'
                for key in ('Ingredients','ComponentName','ComponentChineseName','ServingsPerContainer','ServingSize'):
                    if component[key]:self.assertIn(compact(component[key]),compact(by_key[prefix+key]))
                for key,_,unit,reference in ACTIVE_NUTRIENTS:
                    self.assertIn(nutrient_text(component[key],key)+unit,compact(by_key[prefix+key]))
                    if reference:self.assertIn(dv_text(component,key),compact(by_key[prefix+key+'_DV']))
                self.assertEqual(compact(by_key[prefix+'NutritionFootnote']),compact(NUTRITION_FOOTNOTE))
                self.assertEqual(compact(by_key[prefix+'NutritionTitle']),compact('Nutrition Facts'))
            self.assertNotIn('Added Sugars',''.join(by_key.values()))
            self.assertNotIn(row['DataNote'],''.join(by_key.values()))

    def test_80mm_full_data_and_eight_components_fail_without_pagination(self):
        with self.assertRaisesRegex(InputError,'不会分页'):layout_pages(reference_row(80))
        row=reference_row();components=json.loads(row['Components'])
        extra=[dict(component,id='extra-'+component['id'],ComponentName='Second '+component['ComponentName']) for component in components]
        row['Components']=json.dumps(components+extra,ensure_ascii=False)
        with self.assertRaisesRegex(InputError,'不会分页'):layout_pages(row)
        row['LabelHeight_mm']=200
        pages,_=layout_pages(row);self.assertEqual(len(pages),1);self.assert_geometry(row,pages)
        for component in components+extra:
            self.assertTrue(any(op[0]=='text' and op[-1]=='Components.'+component['id']+'.Calories' for page in pages for op in page.ops))

    def test_80mm_short_combination_stays_one_page(self):
        row=reference_row(80);components=json.loads(row['Components'])[:2]
        for component in components:component['Ingredients']='Water.'
        row.update(Components=json.dumps(components),Prop65='NO',AllergenEnabled='NO',
                   ProductName='Rice',ChineseName='',Manufacturer='KCG',Address='China',
                   ProductionDateText='See package',ShelfLife='6',Storage='Keep cool.')
        pages,_=layout_pages(row);self.assertEqual(len(pages),1);self.assert_geometry(row,pages)

    def test_preview_pages_and_vector_pdf_flattening(self):
        row=reference_row();svgs,warnings=svg_pages(row)
        self.assertEqual(len(svgs),1)
        self.assertEqual(svg_text(row)[0],svgs[0])
        self.assertEqual(layout(row)[0].ops,layout_pages(row)[0][0].ops)
        self.assertTrue(all('width="100.0mm"' in svg for svg in svgs))
        self.assertTrue(any('data-field="Components.noodles.Calories"' in svg for svg in svgs))
        pages=PdfReader(BytesIO(pdf_bytes([row,dict(SAMPLE,SKU='SINGLE-AFTER-COMBO')]))).pages
        self.assertEqual(len(pages),2)
        for page in pages[:1]:
            self.assertAlmostEqual(float(page.mediabox.width),100*MM,places=4)
            self.assertAlmostEqual(float(page.mediabox.height),100*MM,places=4)
            self.assertEqual(len(page.images),0)
            self.assertIn(b'Tj',{operator for args,operator in page.get_contents().operations})
            for font in page['/Resources']['/Font'].values():self.assertIn('/FontFile2',font.get_object()['/FontDescriptor'].get_object())
        self.assertIn('236',pages[-1].extract_text())

    def test_component_fonts_bold_and_minimum_are_retained(self):
        row=reference_row();components=json.loads(row['Components'])
        components[0]['TextStyles']=json.dumps({'TotalFat_g':{'font':'serif','bold':True,'size':3}})
        components[1]['TextStyles']=json.dumps({'TotalFat_g':{'font':'mono','bold':False,'size':6}})
        row['Components']=json.dumps(components);row['LabelHeight_mm']=140;pages,_=layout_pages(row);self.assert_geometry(row,pages)
        for identifier,family,bold in [('crab','serif',True),('noodles','mono',False)]:
            values=[op for page in pages for op in page.ops if op[0]=='text' and op[-1]=='Components.'+identifier+'.TotalFat_g' and 'g' in op[3]]
            self.assertTrue(values)
            self.assertTrue(all(op[-2]==family and op[5]==bold and op[4]>=6 for op in values))

    def test_nutrition_glyphs_have_space_from_divider_lines(self):
        pages,_=layout_pages(reference_row())
        panels=[op for op in pages[0].ops if op[0]=='rect' and op[3]<30*MM]
        self.assertEqual(len(panels),4)
        for panel in panels:
            _,px,py,pw,ph,_=panel;drawing=pages[0]
            lines=[op for op in drawing.ops if op[0]=='line' and px<=op[1]<=px+pw and py<=op[2]<=py+ph]
            for op in drawing.ops:
                if op[0]!='text' or not op[3].strip() or not px<=op[1]<=px+pw or not py<=op[2]<=py+ph:continue
                _,x,y,text,size,bold,family,key=op
                ascent,descent=pdfmetrics.getAscentDescent(font_for(text,bold,family),size)
                for _,_,ly,_,_,thickness in lines:
                    distance=(y-ascent)-(ly+thickness/2) if ly<y else (ly-thickness/2)-(y-descent)
                    self.assertGreaterEqual(distance,.399,f'{text!r} touches a divider')

    def test_true_two_mm_ink_margins_include_prop65_and_border_strokes(self):
        row=reference_row();pages,_=layout_pages(row);margin=READABLE_INK_MARGIN_MM*MM
        self.assertEqual(READABLE_INK_MARGIN_MM,2)
        bounds=[]
        for op in pages[0].ops:
            if op[0]=='text':
                _,x,y,text,size,bold,family,key=op
                if not text.strip():continue
                ascent,descent=pdfmetrics.getAscentDescent(font_for(text,bold,family),size)
                box=(x,y-ascent,x+width(text,size,bold,family),y-descent)
            elif op[0]=='rect':
                _,x,y,w,h,stroke=op;box=(x-stroke/2,y-stroke/2,x+w+stroke/2,y+h+stroke/2)
            elif op[0]=='line':
                _,x,y,x2,y2,stroke=op;box=(min(x,x2)-stroke/2,min(y,y2)-stroke/2,max(x,x2)+stroke/2,max(y,y2)+stroke/2)
            else:self.fail('Readable labels must contain vectors only')
            bounds.append(box)
            self.assertGreaterEqual(box[0],margin-.001)
            self.assertGreaterEqual(box[1],margin-.001)
            self.assertLessEqual(box[2],row['LabelWidth_mm']*MM-margin+.001)
            self.assertLessEqual(box[3],row['LabelHeight_mm']*MM-margin+.001)
        for side in (min(box[0] for box in bounds),row['LabelWidth_mm']*MM-max(box[2] for box in bounds)):
            self.assertAlmostEqual(side/MM,2,places=4)

    def test_actual_text_boxes_do_not_overlap(self):
        pages,_=layout_pages(reference_row())
        boxes=[]
        for op in pages[0].ops:
            if op[0]!='text' or not op[3].strip():continue
            _,x,y,text,size,bold,family,key=op
            ascent,descent=pdfmetrics.getAscentDescent(font_for(text,bold,family),size)
            boxes.append((x,y-ascent,x+width(text,size,bold,family),y-descent,text,key))
        for i,first in enumerate(boxes):
            for second in boxes[i+1:]:
                dx=min(first[2],second[2])-max(first[0],second[0]);dy=min(first[3],second[3])-max(first[1],second[1])
                self.assertFalse(dx>.005 and dy>.005,f'{first[4]!r} overlaps {second[4]!r}')

    def test_genuine_narrow_fonts_are_embedded_without_horizontal_scaling(self):
        row=reference_row();reader=PdfReader(BytesIO(pdf_bytes([row])))
        fonts=reader.pages[0]['/Resources']['/Font']
        names=[font.get_object()['/BaseFont'] for font in fonts.values()]
        self.assertTrue(any('LiberationSansNarrow' in name for name in names))
        self.assertNotIn(b'Tz',{operator for args,operator in reader.pages[0].get_contents().operations})
        self.assertIn('LabelNarrow',svg_text(row)[0])

    def test_legacy_panels_and_single_remain_one_page(self):
        for row in (SAMPLE,dict(reference_row(),ComboPrintMode='panels')):
            pages,_=layout_pages(row)
            self.assertEqual(len(pages),1)
            self.assertEqual(pages[0].ops,layout(row)[0].ops)
            self.assertTrue(any(op[0]=='image' for op in pages[0].ops))

    def test_taller_custom_size_can_hold_one_readable_page(self):
        row=reference_row();row['LabelHeight_mm']=200
        pages,_=layout_pages(row)
        self.assertEqual(len(pages),1)
        self.assert_geometry(row,pages)

    def assert_no_text_overlap(self,drawing):
        boxes=[]
        for op in drawing.ops:
            if op[0]!='text' or not op[3].strip():continue
            _,x,y,text,size,bold,family,key=op
            ascent,descent=pdfmetrics.getAscentDescent(font_for(text,bold,family),size)
            boxes.append((x,y-ascent,x+width(text,size,bold,family),y-descent,text,key))
        for i,first in enumerate(boxes):
            for second in boxes[i+1:]:
                dx=min(first[2],second[2])-max(first[0],second[0]);dy=min(first[3],second[3])-max(first[1],second[1])
                self.assertFalse(dx>.005 and dy>.005,f'{first[4]!r} overlaps {second[4]!r}')

    def panel_row_counts(self,drawing,components):
        rows={}
        for component in components:
            panel,_=self.component_panel(drawing,component)
            y_key=round(panel[2],1)
            rows[y_key]=rows.get(y_key,0)+1
        return [rows[key] for key in sorted(rows)]

    def test_oversized_font_is_rejected_instead_of_shrunk(self):
        row=reference_row();row['TextStyles']='{"ProductName":{"size":72,"mode":"single"}}'
        with self.assertRaisesRegex(InputError,'字号|单行'):layout_pages(row)

    def test_readable_combo_columns_explicit_1_to_4(self):
        cases=[('1',260,[1,1,1,1]),('2',160,[2,2]),('3',160,[3,1]),('4',100,[4])]
        for cols,height_mm,expected_rows in cases:
            with self.subTest(cols=cols):
                row=reference_row();row.update(ComboColumns=cols,LabelHeight_mm=height_mm)
                pages,_=layout_pages(row)
                self.assertEqual(len(pages),1)
                self.assert_geometry(row,pages)
                self.assert_no_text_overlap(pages[0])
                components=json.loads(normalize(row)['Components'])
                self.assertEqual(self.panel_row_counts(pages[0],components),expected_rows)

    def test_readable_six_components_auto_prefers_balanced_rows(self):
        row=reference_row();components=json.loads(row['Components'])
        extra=[
            dict(components[1],id='broth',ComponentName='Rich broth'),
            dict(components[3],id='chili',ComponentName='Chili oil'),
        ]
        all_components=components+extra
        row.update(Components=json.dumps(all_components,ensure_ascii=False),
                   LabelWidth_mm=100,LabelHeight_mm=180,ComboColumns='auto')
        pages,_=layout_pages(row)
        self.assertEqual(len(pages),1)
        self.assert_geometry(row,pages)
        self.assert_no_text_overlap(pages[0])
        normalized_components=json.loads(normalize(row)['Components'])
        row_counts=self.panel_row_counts(pages[0],normalized_components)
        self.assertIn(row_counts,([3,3],[2,2,2]),f'Expected balanced 3x2 or 2x3 rows, got {row_counts}')
        # When height is insufficient for all candidates, error recommends tightest valid size.
        tight=deepcopy(row);tight['LabelHeight_mm']=90
        with self.assertRaisesRegex(InputError,r'需要约 100×\d+ mm'):
            layout_pages(tight)

    def test_readable_portrait_80x150_four_components_auto_and_two(self):
        # Heavy reference combo succeeds on 80x150 under auto.
        heavy=reference_row()
        heavy.update(LabelWidth_mm=80,LabelHeight_mm=150,ComboColumns='auto')
        pages,_=layout_pages(heavy)
        self.assertEqual(len(pages),1)
        self.assert_geometry(heavy,pages)
        self.assert_no_text_overlap(pages[0])
        # Standard 4-flavor portrait sticker succeeds on 80x150 under both auto and 2 columns.
        for cols in ('auto','2'):
            with self.subTest(cols=cols):
                row=reference_row()
                components=json.loads(row['Components'])
                for comp in components:
                    comp['Ingredients']='Wheat flour, water, sugar, vegetable oil, salt.'
                row.update(Components=json.dumps(components),LabelWidth_mm=80,LabelHeight_mm=150,ComboColumns=cols)
                pages,_=layout_pages(row)
                self.assertEqual(len(pages),1)
                self.assert_geometry(row,pages)
                self.assert_no_text_overlap(pages[0])
                if cols=='2':
                    normalized=json.loads(normalize(row)['Components'])
                    self.assertEqual(self.panel_row_counts(pages[0],normalized),[2,2])

    def test_readable_per_component_allergens_svg_and_pdf(self):
        row=reference_row();row['LabelHeight_mm']=130
        components=json.loads(row['Components'])
        components[0]['Contains']='Crustacean Shellfish (Crab), Egg'
        components[0]['MayContain']='Sesame'
        components[0]['TextStyles']=json.dumps({'Contains':{'font':'serif'},'MayContain':{'font':'mono','bold':False}})
        components[1]['Contains']='Wheat'
        row['Components']=json.dumps(components,ensure_ascii=False)
        pages,_=layout_pages(row)
        self.assertEqual(len(pages),1)
        self.assert_geometry(row,pages)
        self.assert_no_text_overlap(pages[0])
        crab_c=[op for op in pages[0].ops if op[0]=='text' and op[-1]=='Components.crab.Contains']
        crab_m=[op for op in pages[0].ops if op[0]=='text' and op[-1]=='Components.crab.MayContain']
        noodle_c=[op for op in pages[0].ops if op[0]=='text' and op[-1]=='Components.noodles.Contains']
        parent_c=[op for op in pages[0].ops if op[0]=='text' and op[-1]=='Contains']
        self.assertTrue(crab_c)
        self.assertIn(compact('Contains:CrustaceanShellfish(Crab),Egg'),compact(''.join(op[3] for op in crab_c)))
        self.assertTrue(all(op[5] and op[6]=='serif' and op[4]>=READABLE_MIN for op in crab_c if op[3].strip()))
        self.assertTrue(crab_m)
        self.assertIn(compact('Maycontain:Sesame'),compact(''.join(op[3] for op in crab_m)))
        self.assertTrue(all((not op[5]) and op[6]=='mono' and op[4]>=READABLE_MIN for op in crab_m if op[3].strip()))
        self.assertTrue(noodle_c)
        self.assertIn(compact('Contains:Wheat'),compact(''.join(op[3] for op in noodle_c)))
        self.assertTrue(all(op[5] and op[6]=='narrow' and op[4]>=READABLE_MIN for op in noodle_c if op[3].strip()))
        self.assertTrue(parent_c)
        self.assertIn(compact('Wheat,Soy,Egg,CrustaceanShellfish(Crab)'),compact(''.join(op[3] for op in parent_c)))
        svg,_=svg_text(row)
        self.assertIn('data-field="Components.crab.Contains"',svg)
        self.assertIn('data-field="Components.crab.MayContain"',svg)
        self.assertIn('data-field="Components.noodles.Contains"',svg)
        pdf=PdfReader(BytesIO(pdf_bytes([row])))
        text=pdf.pages[0].extract_text()
        self.assertIn('Sesame',text)
        self.assertIn('May contain:',text)
        self.assertIn('Crustacean Shellfish',text)


if __name__=='__main__':unittest.main()
