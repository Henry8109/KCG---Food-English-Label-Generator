import csv
import json
import unittest
from io import BytesIO, StringIO
from unittest.mock import patch

from openpyxl import load_workbook
from excel_io import (CHINESE_HEADERS, COMPONENT_SHEET_FIELDS, export_header, export_import_template,
                      export_products, import_products, row_fingerprint, template_fields,
                      diff_import_products)
from schema import SAMPLE, FIELDS, EDITOR_CHOICES, InputError


class ImportTemplateTests(unittest.TestCase):
    def workbook(self):
        return load_workbook(BytesIO(export_import_template()))

    def content(self, workbook):
        stream=BytesIO();workbook.save(stream);return stream.getvalue()

    def columns(self, sheet):
        return {str(cell.value).split('/',1)[0].strip():cell.column for cell in sheet[1]}

    def records(self, sheet):
        fields=list(self.columns(sheet))
        return [dict(zip(fields,values)) for values in sheet.iter_rows(min_row=2,values_only=True)
                if any(value is not None for value in values)]

    def option_value(self, value):
        if value in (None,'','自动 / 默认'):return ''
        return str(value).split('/',1)[0].strip()

    def combo_reference(self, workbook):
        sheet=workbook['Products'];columns=self.columns(sheet)
        for row in range(2,sheet.max_row+1):
            if self.option_value(sheet.cell(row,columns['LabelMode']).value)=='combo':
                return row,str(sheet.cell(row,columns['SKU']).value)
        self.fail('The import template must contain a linked combination example')

    def list_options(self, workbook, validation):
        formula=validation.formula1 or ''
        if formula.startswith('"') and formula.endswith('"'):
            return next(csv.reader([formula[1:-1]]))
        source=formula.lstrip('=')
        if source in workbook.defined_names:
            destinations=list(workbook.defined_names[source].destinations)
        else:
            name,cell_range=source.rsplit('!',1)
            destinations=[(name.strip("'"),cell_range)]
        values=[]
        for sheet_name,cell_range in destinations:
            for row in workbook[sheet_name][cell_range]:
                for cell in row:
                    if cell.value is not None:values.append(str(cell.value))
        return values

    def font_color(self, cell):
        color=cell.font.color
        return color.rgb[-6:] if color and color.type=='rgb' else None

    def test_current_fields_bilingual_headers_and_red_example(self):
        workbook=self.workbook();sheet=workbook['Products']
        expected=template_fields()
        self.assertEqual(list(self.columns(sheet)),expected)
        self.assertTrue(all(' / ' in str(cell.value) for cell in sheet[1]))
        for obsolete in ('IsDemo','Prop65Text'):
            self.assertNotIn(obsolete,expected)
        for added_sugar_field in ('AddedSugars_g','AddedSugars_g_DV','ChinaAddedSugars_g_100g'):
            self.assertIn(added_sugar_field,expected)
        self.assertTrue(all(cell.font.color.rgb[-6:]=='C62828' for cell in sheet[2]))
        self.assertEqual(sheet.cell(2,expected.index('NetWeight')+1).value,60)
        self.assertEqual(sheet.cell(2,expected.index('ShelfLife')+1).value,6)
        self.assertEqual(sheet['A2'].data_type,'s')
        self.assertEqual(sheet.freeze_panes,'D3')
        self.assertEqual(workbook['_ImportTemplate'].sheet_state,'hidden')

    def test_new_and_removed_fields_are_reflected_when_generated(self):
        fields=[key for key in FIELDS if key!='AllergenCustomText']+['NewLabelField']
        with patch('excel_io.FIELDS',fields),patch.dict(CHINESE_HEADERS,{'NewLabelField':'新标签字段'}), \
             patch.dict(EDITOR_CHOICES,{'NewLabelField':[['one','选择一'],['two','选择二']]}):
            workbook=self.workbook()
            headers=[cell.value for cell in workbook['Products'][1]]
            self.assertIn('NewLabelField / 新标签字段',headers)
            self.assertNotIn('AllergenCustomText / 自定义过敏源文字',headers)
            column=self.columns(workbook['Products'])['NewLabelField']
            validation=next(item for item in workbook['Products'].data_validations.dataValidation
                            if workbook['Products'].cell(1000,column).coordinate in item)
            self.assertEqual(self.list_options(workbook,validation),['one / 选择一','two / 选择二'])

    def test_reference_example_is_not_imported(self):
        with self.assertRaisesRegex(InputError,'未填写实际产品'):
            import_products(export_import_template())
        workbook=self.workbook();sheet=workbook['Products'];fields=template_fields()
        sheet.append([dict(SAMPLE,SKU='000123').get(key,'') for key in fields])
        rows=import_products(self.content(workbook))
        self.assertEqual([row['SKU'] for row in rows],['000123'])

    def test_overwritten_red_example_is_a_real_product(self):
        workbook=self.workbook();sheet=workbook['Products'];sheet['A2']='000007'
        rows=import_products(self.content(workbook))
        self.assertEqual([row['SKU'] for row in rows],['000007'])
        self.assertEqual(rows[0]['NetWeight'],'60g')
        self.assertEqual(rows[0]['ShelfLife'],'6 months')

    def test_data_is_imported_after_deleting_reference_row(self):
        workbook=self.workbook();sheet=workbook['Products'];fields=template_fields()
        sheet.delete_rows(2);sheet.append([dict(SAMPLE,SKU='REAL-2').get(key,'') for key in fields])
        self.assertEqual(import_products(self.content(workbook))[0]['SKU'],'REAL-2')

    def test_regular_workbooks_and_csv_do_not_skip_rows(self):
        row=dict(SAMPLE,SKU='EXAMPLE-LY001')
        self.assertEqual(import_products(export_products([row]))[0]['SKU'],row['SKU'])
        stream=StringIO();writer=csv.writer(stream);writer.writerow(FIELDS)
        writer.writerow([row.get(key,'') for key in FIELDS])
        self.assertEqual(import_products(stream.getvalue().encode(),'csv')[0]['SKU'],row['SKU'])

    def test_design_and_china_sources_import_from_current_template(self):
        fields=template_fields();workbook=self.workbook();sheet=workbook['Products']
        row=dict(SAMPLE,SKU='CHINA-80',LabelWidth_mm=80,LabelHeight_mm=80,
                 Prop65X_mm=4.8,Prop65Y_mm=56,Prop65Width_mm=32,
                 TextStyles='{"ChineseName":{"bold":true}}',
                 ChinaNutritionEnabled='YES',ChinaServingBasis='package',ChinaEnergy_kJ_100g=1000)
        sheet.append([row.get(key,'') for key in fields])
        actual=import_products(self.content(workbook))[0]
        self.assertEqual(actual['LabelWidth_mm'],80)
        self.assertEqual(actual['LabelHeight_mm'],80)
        self.assertEqual(actual['Prop65Width_mm'],32)
        self.assertEqual(actual['Calories'],143)
        self.assertIn('ChineseName',actual['TextStyles'])

    def test_overwritten_example_adapts_size_and_detects_china_values(self):
        fields=template_fields();workbook=self.workbook();sheet=workbook['Products']
        for key,value in {'SKU':'AUTO-80','LabelWidth_mm':80,'LabelHeight_mm':80,
                          'ChinaEnergy_kJ_100g':1000}.items():
            sheet.cell(2,fields.index(key)+1,value)
        row=import_products(self.content(workbook))[0]
        self.assertEqual(row['ChinaNutritionEnabled'],'YES')
        self.assertEqual(row['Calories'],143)
        self.assertAlmostEqual(row['Prop65X_mm'],4.8)
        self.assertEqual(row['Prop65Y_mm'],56)
        self.assertEqual(row['Prop65Width_mm'],32)

    def test_editor_choices_have_visible_excel_dropdowns_for_examples_and_new_rows(self):
        expected={
            'Products':{'ChineseNameEnabled':{'','YES','NO'},'AllergenEnabled':{'','YES','NO'},
                        'Prop65':{'','YES','NO'},'LabelMode':{'single','combo'},
                        'SinglePrintMode':{'standard','tabular','dual_column'},
                        'ComboPrintMode':{'panels','readable','aggregate'},'ComboColumns':{'auto','1','2','3','4'},
                        'ChinaNutritionEnabled':{'YES','NO'},'ChinaServingBasis':{'package','serving'}},
            'Components':{'ChinaNutritionEnabled':{'YES','NO'},'ChinaServingBasis':{'package','serving'}},
        }
        workbook=self.workbook()
        for name,mapping in expected.items():
            sheet=workbook[name];columns=self.columns(sheet)
            for key,allowed in mapping.items():
                with self.subTest(sheet=name,field=key):
                    validations=[item for item in sheet.data_validations.dataValidation
                                 if item.type=='list' and sheet.cell(2,columns[key]).coordinate in item]
                    self.assertEqual(len(validations),1)
                    validation=validations[0]
                    options=self.list_options(workbook,validation)
                    self.assertEqual({self.option_value(value) for value in options},allowed)
                    self.assertTrue(all(' / ' in value for value in options))
                    self.assertNotEqual(validation.showDropDown,True)  # Excel uses true to hide the arrow.
                    self.assertTrue(validation.allow_blank)
                    self.assertTrue(validation.showErrorMessage)
                    for row in (2,3,1000):
                        self.assertIn(sheet.cell(row,columns[key]).coordinate,validation)
                    for row in range(2,sheet.max_row+1):
                        cell=sheet.cell(row,columns[key])
                        if cell.value is not None:
                            self.assertIn(str(cell.value),options)
            for key in ('Contains','MayContain','Ingredients','DataNote'):
                if key in columns:
                    self.assertFalse(any(item.type=='list' and sheet.cell(2,columns[key]).coordinate in item
                                         for item in sheet.data_validations.dataValidation),key)
            self.assertEqual(sheet.auto_filter.ref.split(':',1)[0],'A1')

    def test_headers_mark_actual_and_conditional_required_inputs_red(self):
        workbook=self.workbook()
        required={
            'Products':{'SKU','ProductName','NetWeight','Manufacturer','Address','ShelfLife',
                        'CountryOfOrigin','Storage','Ingredients','ServingsPerContainer','ServingSize'},
            'Components':{'SKU','ComponentName','NetWeight','Ingredients'},
        }
        for name,keys in required.items():
            columns=self.columns(workbook[name]);sheet=workbook[name]
            for key in keys:
                with self.subTest(sheet=name,field=key):
                    cell=sheet.cell(1,columns[key])
                    self.assertEqual(self.font_color(cell),'C62828')
                    self.assertIn('必填',str(cell.value))
            for key in ('Calories','TotalFat_g','Sodium_mg','ProductionDateText','ChineseName',
                        'ChinaEnergy_kJ_100g','TextStyles','id'):
                if key in columns:
                    with self.subTest(sheet=name,optional=key):
                        self.assertNotEqual(self.font_color(sheet.cell(1,columns[key])),'C62828')
        columns=self.columns(workbook['Products'])
        self.assertRegex(str(workbook['Products'].cell(1,columns['Ingredients']).value),'单(?:食品|品)')
        self.assertRegex(str(workbook['Products'].cell(1,columns['ServingSize']).value),'单(?:食品|品)')

    def test_template_has_one_single_and_one_four_panel_linked_combination_example(self):
        workbook=self.workbook();products=self.records(workbook['Products'])
        self.assertEqual([self.option_value(row['LabelMode']) for row in products],['single','combo'])
        self.assertEqual(products[0]['SKU'],'EXAMPLE-LY001')
        _,sku=self.combo_reference(workbook)
        components=self.records(workbook['Components'])
        self.assertEqual(len(components),4)
        self.assertTrue(all(row['SKU']==sku for row in components))
        self.assertEqual(len({row['id'] for row in components}),4)
        self.assertEqual([float(row['NetWeight']) for row in components],[100,100,7,3])
        self.assertEqual([float(row['Calories']) for row in components],[212,367,6,27])
        self.assertTrue(all(row['Ingredients'] for row in components))
        self.assertEqual(sum(float(row['NetWeight']) for row in components),float(products[1]['NetWeight']))
        for sheet_name in ('Products','Components'):
            for row in workbook[sheet_name].iter_rows(min_row=2):
                if any(cell.value is not None for cell in row):
                    self.assertTrue(all(self.font_color(cell)=='C62828' for cell in row))
        with self.assertRaisesRegex(InputError,'未填写实际产品'):
            import_products(self.content(workbook))

    def test_editing_combination_parent_imports_all_four_unchanged_components(self):
        workbook=self.workbook();row,sku=self.combo_reference(workbook);sheet=workbook['Products']
        sheet.cell(row,self.columns(sheet)['Manufacturer'],'Edited Manufacturing Co.')
        products=import_products(self.content(workbook))
        self.assertEqual([product['SKU'] for product in products],[sku])
        self.assertEqual(products[0]['Manufacturer'],'Edited Manufacturing Co.')
        components=json.loads(products[0]['Components'])
        self.assertEqual(len(components),4)
        self.assertEqual([component['Calories'] for component in components],[212,367,6,27])

    def test_editing_one_component_imports_its_parent_and_other_three_components(self):
        workbook=self.workbook();_,sku=self.combo_reference(workbook);sheet=workbook['Components']
        sheet.cell(3,self.columns(sheet)['Protein_g'],11.2)
        products=import_products(self.content(workbook))
        self.assertEqual([product['SKU'] for product in products],[sku])
        components=json.loads(products[0]['Components'])
        self.assertEqual(len(components),4)
        self.assertEqual(components[1]['Protein_g'],11.2)
        self.assertEqual([component['Calories'] for component in components],[212,367,6,27])

    def test_changing_combination_sku_requires_updating_component_associations(self):
        workbook=self.workbook();row,sku=self.combo_reference(workbook);products=workbook['Products']
        products.cell(row,self.columns(products)['SKU'],'ACTUAL-COMBO')
        with self.assertRaisesRegex(InputError,'SKU|Components|对应|关联'):
            import_products(self.content(workbook))
        for row in workbook['Components'].iter_rows(min_row=2):
            row[0].value='ACTUAL-COMBO'
        actual=import_products(self.content(workbook))
        self.assertEqual([item['SKU'] for item in actual],['ACTUAL-COMBO'])
        self.assertEqual(len(json.loads(actual[0]['Components'])),4)

    def test_bilingual_dropdown_selections_roundtrip_without_changing_free_text(self):
        workbook=self.workbook();sheet=workbook['Products'];columns=self.columns(sheet)
        row=dict(SAMPLE,SKU='OPTIONS-001',CountryOfOrigin='China / 中国',
                 Storage='Store cool / Keep dry',ChinaNutritionEnabled='NO')
        sheet.append([row.get(key,'') for key in template_fields()]);target=sheet.max_row
        selections={'ChineseNameEnabled':'NO','AllergenEnabled':'YES','Prop65':'NO','LabelMode':'single',
                    'ComboPrintMode':'panels','ComboColumns':'auto','ChinaNutritionEnabled':'NO',
                    'ChinaServingBasis':'serving'}
        for key,value in selections.items():
            validation=next(item for item in sheet.data_validations.dataValidation
                            if item.type=='list' and sheet.cell(target,columns[key]).coordinate in item)
            label=next(option for option in self.list_options(workbook,validation)
                       if self.option_value(option)==value)
            sheet.cell(target,columns[key],label)
        actual=import_products(self.content(workbook))[0]
        self.assertEqual(actual['SKU'],'OPTIONS-001')
        for key,value in selections.items():self.assertEqual(actual[key],value)
        self.assertEqual(actual['CountryOfOrigin'],'China / 中国')
        self.assertEqual(actual['Storage'],'Store cool / Keep dry')

    def test_legacy_v1_single_example_metadata_and_plain_english_headers_still_import(self):
        workbook=self.workbook();sheet=workbook['Products'];fields=template_fields()
        sheet.delete_rows(2,sheet.max_row)
        old_example=dict(SAMPLE,SKU='EXAMPLE-LY001',LabelMode='single',NetWeight=60,ShelfLife=6)
        values=[old_example.get(key,'') for key in fields]
        sheet.append(values);sheet.append([dict(SAMPLE,SKU='LEGACY-001').get(key,'') for key in fields])
        for cell,key in zip(sheet[1],fields):cell.value=key
        workbook.remove(workbook['Components'])
        meta=workbook['_ImportTemplate'];meta['A1']='food-label-import-template-v1'
        meta['B1']=row_fingerprint(dict(zip(fields,values)));meta['C1']=None;meta['D1']=None
        actual=import_products(self.content(workbook))
        self.assertEqual([row['SKU'] for row in actual],['LEGACY-001'])
        self.assertEqual(actual[0]['NetWeight'],'60g')
        self.assertEqual(actual[0]['LabelMode'],'single')

    def test_flexible_chinese_and_english_header_aliases_import(self):
        alias_map={
            'SKU':'条码', 'ProductName':'产品名称', 'ChineseName':'中文名称', 'NetWeight':'净重',
            'Ingredients':'配料表', 'Manufacturer':'生产商', 'Address':'厂家地址',
            'ProductionDateText':'生产日期', 'ShelfLife':'保质期', 'CountryOfOrigin':'产地',
            'Storage':'储存条件', 'ServingsPerContainer':'份数', 'ServingSize':'每份大小',
            'Calories':'热量', 'TotalFat_g':'总脂肪', 'SaturatedFat_g':'饱和脂肪',
            'TransFat_g':'反式脂肪', 'Cholesterol_mg':'胆固醇', 'Sodium_mg':'钠',
            'TotalCarbohydrate_g':'碳水化合物', 'DietaryFiber_g':'膳食纤维',
            'TotalSugars_g':'总糖', 'Protein_g':'蛋白质', 'VitaminD_mcg':'维生素D',
            'Calcium_mg':'钙', 'Iron_mg':'铁', 'Potassium_mg':'钾',
        }
        headers=list(alias_map.values())
        row=dict(SAMPLE,SKU='ALIAS-001',ProductName='Alias Tea Drink',NetWeight='250mL')
        stream=StringIO();writer=csv.writer(stream)
        writer.writerow(headers)
        writer.writerow([row.get(key,'') for key in alias_map.keys()])
        imported=import_products(stream.getvalue().encode('utf-8'),'csv')
        self.assertEqual(len(imported),1)
        self.assertEqual(imported[0]['SKU'],'ALIAS-001')
        self.assertEqual(imported[0]['ProductName'],'Alias Tea Drink')
        self.assertEqual(imported[0]['NetWeight'],'250mL')

    def test_diff_import_products_classifies_and_preserves_blank_fields(self):
        existing=[
            dict(SAMPLE,id='prod-1',revision=2,SKU='SKU-1',ProductName='Old Name',ChineseName='旧中文名',DataNote='保留备注'),
            dict(SAMPLE,id='prod-2',revision=1,SKU='SKU-2',ProductName='Same Product'),
        ]
        imported=[
            dict(SAMPLE,SKU='SKU-1',ProductName='New Name',ChineseName='',DataNote=''),
            dict(SAMPLE,SKU='SKU-2',ProductName='Same Product'),
            dict(SAMPLE,SKU='SKU-3',ProductName='Brand New'),
        ]
        diff=diff_import_products(imported,existing)
        self.assertEqual(diff['summary'],{'total':3,'new':1,'changed':1,'unchanged':1})
        by_sku={item['sku']:item for item in diff['items']}
        self.assertEqual(by_sku['SKU-1']['status'],'changed')
        self.assertEqual(by_sku['SKU-1']['existingId'],'prod-1')
        self.assertEqual(by_sku['SKU-1']['merged']['ProductName'],'New Name')
        # Blank cells in imported sheet preserve existing non-empty values
        self.assertEqual(by_sku['SKU-1']['merged']['ChineseName'],'旧中文名')
        self.assertEqual(by_sku['SKU-1']['merged']['DataNote'],'保留备注')
        changed_fields=[c['field'] for c in by_sku['SKU-1']['changes']]
        self.assertEqual(changed_fields,['ProductName'])
        self.assertEqual(by_sku['SKU-1']['changes'][0]['old'],'Old Name')
        self.assertEqual(by_sku['SKU-1']['changes'][0]['new'],'New Name')
        self.assertEqual(by_sku['SKU-2']['status'],'unchanged')
        self.assertEqual(by_sku['SKU-2']['changes'],[])
        self.assertEqual(by_sku['SKU-3']['status'],'new')
        self.assertIsNone(by_sku['SKU-3']['existingId'])


if __name__=='__main__':unittest.main()
