import csv
import json
import unittest
from io import BytesIO, StringIO

from openpyxl import load_workbook

from excel_io import (COMPONENT_SHEET_FIELDS, export_import_template, export_products,
                      import_products, template_fields)
from schema import SAMPLE, FIELDS, PROP65_ASPECT, InputError, normalize, normalize_components


class ComboDataTests(unittest.TestCase):
    def component(self, **updates):
        return dict({'id':'noodles','ComponentName':'Noodles','ComponentChineseName':'面条',
                     'NetWeight':100,'Ingredients':'Wheat flour, water'},**updates)

    def product(self, components=None, **updates):
        row=dict(SAMPLE,LabelMode='combo',Ingredients='',NetWeight=210,
                 Components=json.dumps(components or [self.component()],ensure_ascii=False))
        row.update(updates)
        return row

    def save(self, workbook):
        output=BytesIO();workbook.save(output);return output.getvalue()

    def test_per_pack_conversion_never_uses_overall_weight(self):
        packs=[self.component(ChinaNutritionEnabled='YES',ChinaEnergy_kJ_100g=1000,ChinaProtein_g_100g=8),
               dict(id='sauce',ComponentName='Sauce',Ingredients='Vinegar',NetWeight=7,
                    ChinaNutritionEnabled='YES',ChinaEnergy_kJ_100g=1000,ChinaProtein_g_100g=8)]
        row=normalize(self.product(packs,ChinaNutritionEnabled='YES',ChinaEnergy_kJ_100g=1000))
        actual=json.loads(row['Components'])
        self.assertEqual([pack['Calories'] for pack in actual],[239,17])
        self.assertEqual([pack['Protein_g'] for pack in actual],[8,0.6])
        self.assertEqual([pack['ServingSize'] for pack in actual],['100g','7g'])
        self.assertEqual(row['Calories'],236)  # Existing overall values are preserved and unused.

    def test_serving_basis_and_direct_blank_zero_rounding(self):
        component=self.component(ServingSize='1 pack (15g)',ServingsPerContainer=2,
                                 ChinaNutritionEnabled='YES',ChinaServingBasis='serving',ChinaEnergy_kJ_100g=1000,
                                 TotalFat_g=1.25,Sodium_mg='',TotalFat_g_DV=8)
        result=normalize_components([component],self.product())[0]
        self.assertEqual(result['Calories'],36)
        self.assertEqual(result['TotalFat_g'],1.3)
        self.assertEqual(result['Sodium_mg'],0)
        self.assertEqual(result['TotalFat_g_DV'],8)
        self.assertEqual(result['ServingsPerContainer'],'2')
        direct=normalize_components([self.component(Calories=2.5,Protein_g=4.65)])[0]
        self.assertEqual(direct['Calories'],3)
        self.assertEqual(direct['Protein_g'],4.7)
        self.assertEqual(direct['ServingSize'],'100g')

    def test_component_styles_unknown_data_and_stable_ids_survive(self):
        component=self.component(TextStyles={'ComponentName':{'bold':True,'font':'serif'}},
                                 FutureInfo={'lot':'ABC','codes':[1,2]})
        component.pop('id')
        row=normalize(self.product([component],SingleProp65Placement='{"x":6,"y":70,"w":40}'))
        second=normalize(row)
        self.assertEqual(row['Components'],second['Components'])
        parsed=json.loads(row['Components'])[0]
        self.assertEqual(parsed['id'],'component-1')
        self.assertEqual(parsed['FutureInfo'],{'lot':'ABC','codes':[1,2]})
        self.assertTrue(json.loads(parsed['TextStyles'])['ComponentName']['bold'])
        self.assertEqual(json.loads(row['SingleProp65Placement'])['w'],40)

    def test_invalid_components_and_duplicate_ids_are_rejected(self):
        cases=[[],[self.component(),self.component()],['invalid'],
               [self.component(NetWeight=0)], [self.component(ComponentName='')],
               [self.component(id='invalid.path')], [self.component()]*17]
        for components in cases:
            with self.subTest(components=components),self.assertRaises(InputError):normalize_components(components)
        with self.assertRaises(InputError):normalize_components('{broken')
        with self.assertRaises(InputError):normalize_components([self.component(FutureData='x'*500001)])
        with self.assertRaisesRegex(InputError,'Ingredients'):normalize(self.product([self.component(Ingredients='')]))

    def test_legacy_single_product_keeps_existing_behavior(self):
        row=normalize(SAMPLE)
        self.assertEqual(row['LabelMode'],'single')
        self.assertEqual(row['Components'],'')
        self.assertEqual(row['ComboColumns'],'auto')
        self.assertEqual(row['Calories'],236)
        self.assertEqual(row['NetWeight'],'60g')
        self.assertEqual(import_products(export_products([SAMPLE]))[0]['Calories'],236)

    def test_print_mode_defaults_and_only_changes_design(self):
        raw=self.product([self.component(FutureComponentNote={'lot':'A'})])
        raw.pop('ComboPrintMode',None)
        panels=normalize(raw)
        self.assertEqual(panels['ComboPrintMode'],'panels')
        readable=normalize(dict(raw,ComboPrintMode='readable'))
        self.assertEqual(readable['ComboPrintMode'],'readable')
        self.assertEqual({key:value for key,value in panels.items() if key!='ComboPrintMode'},
                         {key:value for key,value in readable.items() if key!='ComboPrintMode'})
        self.assertEqual(normalize(SAMPLE)['ComboPrintMode'],'panels')
        for value in ('other',True,0):
            with self.subTest(value=value),self.assertRaises(InputError):normalize(dict(raw,ComboPrintMode=value))

    def test_readable_print_mode_excel_roundtrip_and_template_guidance(self):
        row=normalize(self.product(ComboPrintMode='readable'))
        actual=import_products(export_products([row]))[0]
        self.assertEqual(actual['ComboPrintMode'],'readable')
        self.assertEqual(json.loads(actual['Components']),json.loads(row['Components']))
        workbook=load_workbook(BytesIO(export_import_template()))
        headers=[cell.value for cell in workbook['Products'][1]]
        self.assertIn('ComboPrintMode / 组合打印版式（panels原版/readable清晰打印/aggregate北美多列）',headers)
        agg=normalize(self.product(ComboPrintMode='aggregate'))
        self.assertEqual(import_products(export_products([agg]))[0]['ComboPrintMode'],'aggregate')
        instructions=' '.join(str(value or '') for values in workbook['Instructions'].iter_rows(values_only=True) for value in values)
        self.assertIn('最小字号6pt',instructions)
        self.assertNotIn('5.5pt',instructions)
        self.assertIn('单页',instructions)
        self.assertIn('放不下会明确报错',instructions)
        self.assertNotIn('分为多页',instructions)
        self.assertNotIn('分为多张',instructions)

    def test_readable_layout_retains_old_image_coordinates_at_smaller_size(self):
        raw=self.product(ComboPrintMode='readable',LabelWidth_mm=80,LabelHeight_mm=80,
                         Prop65X_mm=6,Prop65Y_mm=70,Prop65Width_mm=40)
        actual=normalize(raw)
        self.assertEqual([actual[key] for key in ('Prop65X_mm','Prop65Y_mm','Prop65Width_mm')],[6,70,40])
        with self.assertRaisesRegex(InputError,'图片超出标签边界'):
            normalize(dict(raw,ComboPrintMode='panels'))
        with self.assertRaisesRegex(InputError,'图片超出标签边界'):
            normalize(dict(raw,LabelMode='single',Ingredients=SAMPLE['Ingredients']))

    def test_builtin_narrow_font_is_valid_for_parent_and_components(self):
        style={'Ingredients':{'font':'narrow'},'NutritionTitle':{'font':'narrow','bold':True}}
        actual=normalize(self.product([self.component(TextStyles=style)],TextStyles=style,ComboPrintMode='readable'))
        self.assertEqual(json.loads(actual['TextStyles']),style)
        self.assertEqual(json.loads(json.loads(actual['Components'])[0]['TextStyles']),style)
        actual=import_products(export_products([actual]))[0]
        self.assertEqual(json.loads(actual['TextStyles'])['Ingredients']['font'],'narrow')

    def test_blank_combo_warning_placement_scales_and_preserves_explicit(self):
        for size in (100,80):
            row=normalize(self.product(LabelWidth_mm=size,LabelHeight_mm=size,
                                       Prop65X_mm='',Prop65Y_mm='',Prop65Width_mm=''))
            self.assertAlmostEqual(row['Prop65X_mm'],size*.04)
            self.assertAlmostEqual(row['Prop65Width_mm'],size*.22)
            self.assertAlmostEqual(row['Prop65Y_mm'],size-size*.04-size*.22*PROP65_ASPECT)
        explicit=normalize(self.product(Prop65X_mm=3,Prop65Y_mm=78,Prop65Width_mm=25))
        self.assertEqual([explicit[key] for key in ('Prop65X_mm','Prop65Y_mm','Prop65Width_mm')],[3,78,25])

    def test_readable_excel_roundtrip_preserves_components(self):
        row=normalize(self.product([self.component(Protein_g=5,AddedSugars_g=3,FutureInfo={'lot':'A'})],ComboColumns='2'))
        workbook=load_workbook(BytesIO(export_products([row])))
        self.assertIn('Components',workbook.sheetnames)
        headers=[cell.value.split('/',1)[0].strip() for cell in workbook['Products'][1]]
        self.assertIsNone(workbook['Products'].cell(2,headers.index('Components')+1).value)
        self.assertEqual(workbook['Components'].cell(2,COMPONENT_SHEET_FIELDS.index('ComponentName')+1).value,'Noodles')
        actual=import_products(self.save(workbook))[0]
        self.assertEqual(json.loads(actual['Components']),json.loads(row['Components']))
        self.assertEqual(actual['ComboColumns'],'2')
        # Editing the readable sheet is authoritative; no stale JSON copy blocks import.
        workbook['Components'].cell(2,COMPONENT_SHEET_FIELDS.index('Protein_g')+1,9)
        edited=import_products(self.save(workbook))[0]
        self.assertEqual(json.loads(edited['Components'])[0]['Protein_g'],9)

    def test_csv_json_compatibility_and_old_template_metadata(self):
        row=self.product()
        stream=StringIO();writer=csv.writer(stream);writer.writerow(FIELDS)
        writer.writerow([row.get(key,'') for key in FIELDS])
        actual=import_products(stream.getvalue().encode(),'csv')[0]
        self.assertEqual(json.loads(actual['Components'])[0]['ComponentName'],'Noodles')
        workbook=load_workbook(BytesIO(export_import_template()))
        # Previously downloaded v1 templates contain only a Products fingerprint.
        workbook.remove(workbook['Components']);workbook['_ImportTemplate']['C1']=None
        fields=template_fields();workbook['Products'].append([dict(SAMPLE,SKU='LEGACY-001').get(key,'') for key in fields])
        self.assertEqual([item['SKU'] for item in import_products(self.save(workbook))],['LEGACY-001'])

    def test_template_red_component_examples_skip_and_overwrite(self):
        workbook=load_workbook(BytesIO(export_import_template()))
        sheet=workbook['Components']
        self.assertTrue(all(cell.font.color.rgb[-6:]=='C62828' for cell in sheet[2]))
        self.assertNotIn('Components',template_fields())
        with self.assertRaisesRegex(InputError,'未填写实际产品'):import_products(self.save(workbook))
        fields=template_fields();product=self.product(Components='',SKU='COMBO-001')
        workbook['Products'].append([product.get(key,'') for key in fields])
        # The user fills normal cells, without needing to compose JSON.
        sheet.cell(2,1,'COMBO-001')
        actual=import_products(self.save(workbook))[0]
        self.assertEqual(actual['SKU'],'COMBO-001')
        self.assertEqual(json.loads(actual['Components'])[0]['ComponentName'],'Crab meal toppings')

    def test_orphan_and_single_product_component_rows_rejected(self):
        workbook=load_workbook(BytesIO(export_products([self.product()])))
        workbook['Components'].cell(2,1,'ORPHAN')
        with self.assertRaisesRegex(InputError,'没有对应'):import_products(self.save(workbook))
        workbook=load_workbook(BytesIO(export_products([self.product()])))
        headers=[cell.value.split('/',1)[0].strip() for cell in workbook['Products'][1]]
        workbook['Products'].cell(2,headers.index('LabelMode')+1,'single')
        with self.assertRaisesRegex(InputError,'只能关联'):import_products(self.save(workbook))

    def test_excel_duplicate_component_ids_rejected(self):
        workbook=load_workbook(BytesIO(export_products([self.product()])))
        sheet=workbook['Components'];sheet.append([cell.value for cell in sheet[2]])
        with self.assertRaisesRegex(InputError,'编号重复'):import_products(self.save(workbook))

    def test_component_allergens_normalization_length_and_excel_roundtrip(self):
        comps=[
            dict(id='fl-1',ComponentName='Original Flavor',NetWeight='30g',Ingredients='Wheat flour, milk',
                 Contains='  Wheat, Milk  ',MayContain='  Soy  '),
            dict(id='fl-2',ComponentName='Matcha Flavor',NetWeight='30g',Ingredients='Wheat flour, green tea',
                 Contains='',MayContain=''),
        ]
        row=normalize(self.product(Components=json.dumps(comps)))
        saved_comps=json.loads(row['Components'])
        self.assertEqual(saved_comps[0]['Contains'],'Wheat, Milk')
        self.assertEqual(saved_comps[0]['MayContain'],'Soy')
        self.assertEqual(saved_comps[1]['Contains'],'')
        self.assertEqual(saved_comps[1]['MayContain'],'')
        # Excel roundtrip preserves per-component Contains & MayContain
        restored=import_products(export_products([row]))[0]
        restored_comps=json.loads(restored['Components'])
        self.assertEqual(restored_comps[0]['Contains'],'Wheat, Milk')
        self.assertEqual(restored_comps[0]['MayContain'],'Soy')
        # Max length (>5000) raises InputError
        too_long=[dict(comps[0],Contains='A'*5001)]
        with self.assertRaisesRegex(InputError,'5000'):
            normalize(self.product(Components=json.dumps(too_long)))
        # Legacy Excel without Contains/MayContain columns in Components sheet still imports
        wb=load_workbook(BytesIO(export_products([row])))
        ws=wb['Components']
        headers=[cell.value.split('/',1)[0].strip() for cell in ws[1]]
        for col_name in ('MayContain','Contains'):
            if col_name in headers:
                ws.delete_cols(headers.index(col_name)+1)
                headers=[cell.value.split('/',1)[0].strip() for cell in ws[1]]
        legacy=import_products(self.save(wb))[0]
        self.assertEqual(json.loads(legacy['Components'])[0]['Contains'],'')

    def test_sixteen_components_boundary(self):
        sixteen=[dict(id=f'flavor-{i}',ComponentName=f'Flavor {i}',NetWeight='20g',Ingredients='Water, sugar')
                 for i in range(1,17)]
        normalized=normalize(self.product(Components=json.dumps(sixteen)))
        self.assertEqual(len(json.loads(normalized['Components'])),16)
        seventeen=sixteen+[dict(id='flavor-17',ComponentName='Flavor 17',NetWeight='20g',Ingredients='Water, sugar')]
        with self.assertRaisesRegex(InputError,'1–16'):
            normalize(self.product(Components=json.dumps(seventeen)))


if __name__=='__main__':unittest.main()
