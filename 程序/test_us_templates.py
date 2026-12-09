"""Tests for US FDA P0 single-product templates (Tabular, Dual-Column) and safeguard soft warnings."""
from copy import deepcopy
from io import BytesIO
import json
import re
import unittest
from openpyxl import load_workbook
from pypdf import PdfReader
from reportlab.pdfbase import pdfmetrics

from excel_io import export_products, import_products
from label import MM, dv_text, font_for, layout, layout_pages, nutrient_text, pdf_bytes, svg_text, width
from schema import ACTIVE_NUTRIENTS, SAMPLE, InputError, normalize, round_nutrient


def make_single_product(mode='tabular', w=100, h=50, prop65='NO', servings='4', serving_size='25g', net_weight='100g'):
    row = deepcopy(SAMPLE)
    row.update(
        SKU=f'US-{mode.upper()}-{w}x{h}-{prop65}',
        ProductName='Crispy Seaweed Rice Crackers',
        ChineseName='海苔米果脆',
        ChineseNameEnabled='YES',
        LabelMode='single',
        SinglePrintMode=mode,
        NetWeight=net_weight,
        ServingsPerContainer=servings,
        ServingSize=serving_size,
        Ingredients='Rice, Palm Oil, Sugar, Seaweed, Soy Sauce (Water, Soybeans, Wheat, Salt), Salt.',
        AllergenEnabled='YES',
        Contains='Soy, Wheat',
        MayContain='',
        Manufacturer='Fujian KCG Food Co., Ltd.',
        Address='No. 88 Industrial Avenue, Zhangzhou City, Fujian Province, China',
        ProductionDateText='See package',
        ShelfLife='12 months',
        CountryOfOrigin='China',
        Storage='Store in a cool, dry place.',
        Prop65=prop65,
        LabelWidth_mm=w,
        LabelHeight_mm=h,
        Calories=130,
        TotalFat_g=5.0,
        SaturatedFat_g=2.0,
        TransFat_g=0.0,
        Cholesterol_mg=0.0,
        Sodium_mg=180.0,
        TotalCarbohydrate_g=19.0,
        DietaryFiber_g=1.0,
        TotalSugars_g=3.0,
        Protein_g=2.0,
        VitaminD_mcg=0.0,
        Calcium_mg=20.0,
        Iron_mg=0.8,
        Potassium_mg=90.0,
    )
    return row


def make_combo_product():
    row = deepcopy(SAMPLE)
    row.update(
        SKU='US-COMBO-WARN',
        ProductName='Multi-Pack Noodle Bowl',
        LabelMode='combo',
        ComboPrintMode='panels',
        NetWeight='100g',
        Ingredients='',
        AllergenEnabled='YES',
        Contains='Wheat',
        Components=json.dumps([
            dict(id='noodle', ComponentName='Noodles', NetWeight=80,
                 Ingredients='Wheat flour, water, salt', Calories=280,
                 TotalFat_g=2, SaturatedFat_g=0.5, Sodium_mg=320, TotalCarbohydrate_g=56, Protein_g=8, Contains='Wheat'),
            dict(id='sauce', ComponentName='Sauce Packet', NetWeight=20,
                 Ingredients='Water, sugar, chili oil, salt', Calories=60,
                 TotalFat_g=4, SaturatedFat_g=0.5, Sodium_mg=450, TotalCarbohydrate_g=5, Protein_g=1, Contains=''),
        ], ensure_ascii=False),
    )
    return row


class SinglePrintModeSchemaAndExcelTests(unittest.TestCase):
    def test_normalization_defaults_and_rejects_invalid_values(self):
        row = make_single_product(mode='')
        self.assertEqual(normalize(row)['SinglePrintMode'], 'standard')
        for mode in ('standard', 'tabular', 'dual_column'):
            self.assertEqual(normalize(make_single_product(mode=mode))['SinglePrintMode'], mode)
        bad = make_single_product(mode='linear')
        with self.assertRaisesRegex(InputError, '单品打印版式'):
            normalize(bad)

    def test_retains_prop65_image_coords_on_tabular_and_dual_column(self):
        for mode, w, h in (('tabular', 80, 40), ('dual_column', 100, 100)):
            with self.subTest(mode=mode):
                row = make_single_product(mode=mode, w=w, h=h, prop65='YES')
                row.update(Prop65X_mm=6, Prop65Y_mm=70, Prop65Width_mm=40)
                normalized = normalize(row)
                self.assertEqual(normalized['Prop65X_mm'], 6)
                self.assertEqual(normalized['Prop65Y_mm'], 70)
                self.assertEqual(normalized['Prop65Width_mm'], 40)

    def test_excel_roundtrip_and_legacy_excel_backward_compatibility(self):
        rows = [
            make_single_product(mode='standard', w=100, h=100),
            make_single_product(mode='tabular', w=100, h=50),
            make_single_product(mode='dual_column', w=100, h=120),
        ]
        exported = export_products(rows)
        reimported = import_products(exported)
        self.assertEqual([r['SinglePrintMode'] for r in reimported], ['standard', 'tabular', 'dual_column'])

        # Simulate a legacy Excel workbook missing the SinglePrintMode column
        wb = load_workbook(BytesIO(exported))
        ws = wb['Products']
        headers = [cell.value for cell in ws[1]]
        col_idx = next(i for i, h in enumerate(headers, 1) if str(h).split('/', 1)[0].strip() == 'SinglePrintMode')
        ws.delete_cols(col_idx)
        buf = BytesIO()
        wb.save(buf)
        legacy_rows = import_products(buf.getvalue())
        self.assertEqual(len(legacy_rows), 3)
        self.assertTrue(all(r['SinglePrintMode'] == 'standard' for r in legacy_rows))


class UsTemplateLayoutMixin:
    def assert_in_bounds_and_vector(self, row, drawing):
        page_w = row['LabelWidth_mm'] * MM
        page_h = row['LabelHeight_mm'] * MM
        self.assertFalse(any(op[0] == 'image' for op in drawing.ops))
        for op in drawing.ops:
            if op[0] == 'line':
                self.assertGreaterEqual(op[-1], 72 / 300)
            if op[0] != 'text' or not op[3].strip():
                continue
            _, x, y, text, size, bold, family, _ = op
            ascent, descent = pdfmetrics.getAscentDescent(font_for(text, bold, family), size)
            self.assertGreaterEqual(x, -0.001, f'{text!r} left out of bounds')
            self.assertGreaterEqual(y - ascent, -0.001, f'{text!r} top out of bounds')
            self.assertLessEqual(x + width(text, size, bold, family), page_w + 0.001, f'{text!r} right out of bounds')
            self.assertLessEqual(y - descent, page_h + 0.001, f'{text!r} bottom out of bounds')


class TabularTemplateTests(UsTemplateLayoutMixin, unittest.TestCase):
    def test_fits_wide_and_standard_sizes_with_prop65_yes_and_no(self):
        sizes = ((80, 40), (100, 50), (120, 60), (100, 100), (150, 100))
        for w, h in sizes:
            for prop65 in ('NO', 'YES'):
                if (w, h) == (80, 40) and prop65 == 'YES':
                    # Compact 80x40 with Prop65: verify either fits cleanly or raises actionable size guidance
                    row = make_single_product(mode='tabular', w=w, h=h, prop65=prop65)
                    try:
                        pages, warnings = layout_pages(row)
                    except InputError as exc:
                        self.assertRegex(str(exc), r'需要约 80×\d+ mm')
                        continue
                    self.assertEqual(len(pages), 1)
                    self.assert_in_bounds_and_vector(row, pages[0])
                    continue
                with self.subTest(size=f'{w}x{h}', prop65=prop65):
                    row = make_single_product(mode='tabular', w=w, h=h, prop65=prop65)
                    pages, warnings = layout_pages(row)
                    self.assertEqual(len(pages), 1)
                    self.assert_in_bounds_and_vector(row, pages[0])
                    self.assertTrue(any('FDA 横版单品模板' in msg for msg in warnings))
                    if prop65 == 'YES':
                        self.assertTrue(any('Prop65' in msg for msg in warnings))
                    # layout() delegates cleanly to the same single page
                    single_drawing, _ = layout(row)
                    self.assertEqual(len(single_drawing.ops), len(pages[0].ops))

    def test_vector_pdf_dimensions_and_svg_data_field_hooks(self):
        row = make_single_product(mode='tabular', w=120, h=60, prop65='YES')
        svg, _ = svg_text(row)
        plain = re.sub(r'<[^>]+>', '', svg)
        for field in ('ProductName', 'NutritionTitle', 'Calories', 'TotalFat_g', 'Sodium_mg', 'Ingredients'):
            self.assertIn(f'data-field="{field}"', svg)
        self.assertIn('Nutrition Facts', plain)
        self.assertIn('CALIFORNIA PROPOSITION', plain)

        pdf_pages = PdfReader(BytesIO(pdf_bytes([row]))).pages
        self.assertEqual(len(pdf_pages), 1)
        self.assertAlmostEqual(float(pdf_pages[0].mediabox.width), 120 * MM, places=3)
        self.assertAlmostEqual(float(pdf_pages[0].mediabox.height), 60 * MM, places=3)
        extracted = pdf_pages[0].extract_text()
        self.assertIn('Nutrition Facts', extracted)
        self.assertIn('130', extracted)
        self.assertIn('Crispy Seaweed Rice Crackers', extracted)

    def test_overflow_raises_actionable_recommended_dimensions(self):
        tiny = make_single_product(mode='tabular', w=70, h=24, prop65='YES')
        with self.assertRaisesRegex(InputError, r'需要约 70×\d+ mm'):
            layout_pages(tiny)


class DualColumnTemplateTests(UsTemplateLayoutMixin, unittest.TestCase):
    def test_fits_target_sizes_with_prop65_yes_and_no(self):
        for w, h in ((100, 100), (100, 120), (120, 90), (80, 140)):
            for prop65 in ('NO', 'YES'):
                with self.subTest(size=f'{w}x{h}', prop65=prop65):
                    row = make_single_product(mode='dual_column', w=w, h=h, prop65=prop65, servings='4', serving_size='25g', net_weight='100g')
                    pages, warnings = layout_pages(row)
                    self.assertEqual(len(pages), 1)
                    self.assert_in_bounds_and_vector(row, pages[0])
                    self.assertTrue(any('FDA 双列单品模板' in msg for msg in warnings))

    def test_per_container_values_and_dv_accuracy_and_svg_pdf(self):
        row = make_single_product(mode='dual_column', w=100, h=120, prop65='YES', servings='4', serving_size='25g', net_weight='100g')
        # Add a manual per-serving DV override to confirm Per Container still computes its own %DV dynamically
        row['TotalFat_g_DV'] = '6'
        pages, warnings = layout_pages(row)
        self.assertEqual(len(pages), 1)
        text_ops = [op for op in pages[0].ops if op[0] == 'text' and op[3].strip()]
        texts = [op[3] for op in text_ops]
        self.assertIn('Per serving', texts)
        self.assertIn('Per container', texts)

        # Verify Calories: 130 per serving, 520 per container
        cal_ops = [op[3] for op in text_ops if op[-1] == 'Calories']
        self.assertIn('130', cal_ops)
        self.assertIn('520', cal_ops)

        # Verify every active nutrient's Per Container amount and %DV
        d = normalize(row)
        mult = 4.0
        container_d = {key: round_nutrient(d[key] * mult, key) for key, _, _, _ in ACTIVE_NUTRIENTS}
        for key, _, unit, _ in ACTIVE_NUTRIENTS:
            if key == 'Calories':
                continue
            expected_amt2 = nutrient_text(container_d[key], key) + unit
            field_texts = [op[3] for op in text_ops if op[-1] == key]
            self.assertIn(expected_amt2, field_texts, f'Missing per-container amount for {key}: {expected_amt2}')
            expected_dv2 = dv_text(container_d, key)
            if expected_dv2:
                dv_field = key + '_DV' if key + '_DV' in d else key
                dv_texts = [op[3] for op in text_ops if op[-1] == dv_field]
                self.assertIn(expected_dv2, dv_texts, f'Missing per-container %DV for {key}: {expected_dv2}')

        # Verify SVG data-field hooks and vector PDF dimensions
        svg, _ = svg_text(row)
        plain = re.sub(r'<[^>]+>', '', svg)
        for field in ('ProductName', 'ServingsPerContainer', 'ServingSize', 'Calories', 'TotalFat_g', 'Sodium_mg'):
            self.assertIn(f'data-field="{field}"', svg)
        self.assertIn('Per serving', plain)
        self.assertIn('Per container', plain)
        self.assertIn('CALIFORNIA PROPOSITION', plain)

        pdf_pages = PdfReader(BytesIO(pdf_bytes([row]))).pages
        self.assertEqual(len(pdf_pages), 1)
        self.assertAlmostEqual(float(pdf_pages[0].mediabox.width), 100 * MM, places=3)
        self.assertAlmostEqual(float(pdf_pages[0].mediabox.height), 120 * MM, places=3)
        extracted = pdf_pages[0].extract_text()
        self.assertIn('Per serving', extracted)
        self.assertIn('Per container', extracted)
        self.assertIn('520', extracted)

    def test_single_serving_emits_soft_warning(self):
        row = make_single_product(mode='dual_column', w=100, h=120, servings='1', serving_size='100g', net_weight='100g')
        _, warnings = layout_pages(row)
        self.assertTrue(any('当前每包装份数为 1' in msg for msg in warnings))

    def test_overflow_raises_actionable_recommended_dimensions(self):
        tiny = make_single_product(mode='dual_column', w=90, h=25, prop65='YES')
        with self.assertRaisesRegex(InputError, r'需要约 90×\d+ mm'):
            layout_pages(tiny)


class UsSoftWarningsTests(unittest.TestCase):
    def test_clean_single_product_emits_no_safeguard_warnings(self):
        row = make_single_product(mode='standard', w=100, h=100)
        _, warnings = layout_pages(row)
        for kw in ('千焦(kJ)', '每包装份数 × 每份大小', '过敏原关键词', '异常偏长'):
            self.assertFalse(any(kw in msg for msg in warnings), f'Unexpected warning: {warnings}')

    def test_unconverted_kj_warning_single_and_combo(self):
        single = make_single_product(mode='tabular', w=120, h=60)
        single['Calories'] = 1850
        _, warns = layout_pages(single)
        self.assertTrue(any('千焦(kJ)' in msg for msg in warns))

        combo = make_combo_product()
        comps = json.loads(combo['Components'])
        comps[0]['Calories'] = 1500
        combo['Components'] = json.dumps(comps, ensure_ascii=False)
        _, combo_warns = layout_pages(combo)
        self.assertTrue(any('千焦(kJ)' in msg for msg in combo_warns))

    def test_net_weight_mismatch_warning_single_and_combo(self):
        single = make_single_product(mode='standard', w=100, h=100, servings='4', serving_size='25g', net_weight='200g')
        _, warns = layout_pages(single)
        self.assertTrue(any('每包装份数 × 每份大小' in msg for msg in warns))

        combo = make_combo_product()
        combo['NetWeight'] = '250g'
        _, combo_warns = layout_pages(combo)
        self.assertTrue(any('各料包/口味净重之和' in msg for msg in combo_warns))

    def test_fda_allergen_keyword_detection(self):
        # Undeclared milk/peanut/sesame triggers warning
        row = make_single_product(mode='dual_column', w=100, h=120)
        row['Ingredients'] = 'Sugar, Whole Milk Powder, Roasted Peanuts, Sesame Oil.'
        row['Contains'] = ''
        row['MayContain'] = ''
        _, warns = layout_pages(row)
        self.assertTrue(any('过敏原关键词' in msg and 'milk' in msg.lower() for msg in warns))

        # Declaring all detected allergens clears the warning
        row['Contains'] = 'Milk, Peanuts, Sesame'
        _, cleared = layout_pages(row)
        self.assertFalse(any('过敏原关键词' in msg for msg in cleared))

        # Turning AllergenEnabled='NO' triggers the warning again
        row['AllergenEnabled'] = 'NO'
        _, disabled_warns = layout_pages(row)
        self.assertTrue(any('过敏原关键词' in msg for msg in disabled_warns))

    def test_abnormal_ocr_field_length_warning(self):
        for field, bad_val in (
            ('CountryOfOrigin', 'Product of China ' * 5),
            ('ShelfLife', '12 months from production date printed on the back seal ' * 2),
            ('Address', 'Long Address Segment, ' * 15),
        ):
            with self.subTest(field=field):
                row = make_single_product(mode='standard', w=100, h=100)
                row[field] = bad_val
                _, warns = layout_pages(row)
                self.assertTrue(any('异常偏长' in msg for msg in warns))


        row = make_single_product(mode='standard', w=100, h=100)
        row['AddedSugars_g'] = 5.0
        row['TotalSugars_g'] = 3.0
        _, warns = layout_pages(row)
        self.assertTrue(any('添加糖' in msg for msg in warns))

    def test_about_servings_and_added_sugars_across_all_three_single_templates(self):
        for mode, w, h, expected_added in (
            ('standard', 100, 100, 'Includes 2.0g Added Sugars'),
            ('tabular', 120, 60, 'Includes 2.0g Added Sugars'),
            ('dual_column', 100, 120, 'Incl. Added Sugars'),
        ):
            with self.subTest(mode=mode):
                row = make_single_product(mode=mode, w=w, h=h, servings='About 4', serving_size='25g', net_weight='100g')
                row['AddedSugars_g'] = 2.0
                svg, _ = svg_text(row)
                plain = re.sub(r'<[^>]+>', '', svg)
                self.assertIn('About 4 servings per container', plain)
                self.assertNotIn('About About', plain)
                self.assertIn(expected_added, plain)
                self.assertIn('data-field="AddedSugars_g"', svg)
                self.assertIn('data-field="AddedSugars_g_DV"', svg)
                if mode == 'dual_column':
                    # 'About 4' still multiplies per-container calories accurately (130 * 4 = 520) and AddedSugars (2.0 * 4 = 8.0g)
                    self.assertIn('520', plain)
                    self.assertIn('8.0g', plain)


if __name__ == '__main__':
    unittest.main()
