"""Tests for North American FDA Aggregate Display (multi-column) combo labels."""
from copy import deepcopy
from io import BytesIO
import json
import unittest
from pypdf import PdfReader
from reportlab.pdfbase import pdfmetrics

from label import MM, font_for, width, layout_pages, pdf_bytes, svg_text
from schema import SAMPLE, InputError, normalize


def five_flavor_product(w=120, h=100, prop65='NO', chinese='YES', mixed_serving=False):
    flavors = [
        ('seaweed', 'Seaweed Pumpkin Chips', '海苔南瓜脆', 25,
         'Pumpkin, malt syrup, vegetable oil, seaweed, compound seasoning', 116, 3.9, 0, 9.8, 19.0, 1.3, ''),
        ('truffle', 'Black Truffle Pumpkin Crisp', '黑松露南瓜脆', 25,
         'Pumpkin, malt syrup, vegetable oil, salt, black truffle compound seasoning', 109, 2.5, 1.2, 68.0, 20.5, 0, 'Soy'),
        ('mango', 'Freeze-Dried Mango Crisps', '冻干芒果脆', 20 if mixed_serving else 25,
         'Mango', 100, 0.3, 0, 0, 23.0, 1.0, ''),
        ('apple', 'Freeze-Dried Apple Crisps', '冻干苹果脆', 25,
         'Apple', 98, 0.4, 0, 24.0, 23.1, 0.4, ''),
        ('coconut', 'Freeze-Dried Thai Coconut Chips', '冻干泰椰脆', 25,
         'Coconut', 155, 11.5, 0, 9.5, 11.4, 1.7, 'Tree Nuts (Coconut)'),
    ]
    components = [
        dict(id=cid, ComponentName=en, ComponentChineseName=cn, NetWeight=wt,
             Ingredients=ing, Calories=cal, TotalFat_g=fat, SaturatedFat_g=sat,
             Sodium_mg=sod, TotalCarbohydrate_g=carb, Protein_g=prot, Contains=allergen)
        for cid, en, cn, wt, ing, cal, fat, sat, sod, carb, prot, allergen in flavors
    ]
    row = deepcopy(SAMPLE)
    row.update(
        SKU=f'AGG-{w}x{h}',
        ProductName='Jiasheng Food - Freeze-Dried 5 Crunchies',
        ChineseName='嘉生食品-冻干五脆',
        ChineseNameEnabled=chinese,
        NetWeight=100,
        Ingredients='',
        LabelMode='combo',
        ComboPrintMode='aggregate',
        Components=json.dumps(components, ensure_ascii=False),
        Manufacturer='Longhai Lechang Food Co., Ltd.',
        Address='Room 201 and 301, Building A, No. 2, Xingxing Road, Fugu Town, Longhai District, Zhangzhou City, Fujian Province',
        ProductionDateText='See package',
        ShelfLife='6 months',
        CountryOfOrigin='China',
        Storage='Store in a cool, dry and well-ventilated place at room temperature.',
        AllergenEnabled='YES',
        Contains='',
        MayContain='Wheat, Soy',
        Prop65=prop65,
        LabelWidth_mm=w,
        LabelHeight_mm=h,
    )
    return row


class AggregateLayoutTests(unittest.TestCase):
    def assert_in_bounds(self, row, drawing):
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

    def test_adapts_across_paper_sizes_and_scales_up_on_large_stickers(self):
        min_sizes = {}
        for w, h in ((100, 100), (120, 100), (150, 100), (100, 150), (150, 200)):
            with self.subTest(size=f'{w}x{h}'):
                row = five_flavor_product(w, h)
                pages, warnings = layout_pages(row)
                self.assertEqual(len(pages), 1)
                self.assert_in_bounds(row, pages[0])
                text_ops = [op for op in pages[0].ops if op[0] == 'text' and op[3].strip()]
                # Single aggregate Nutrition Facts table for 5 flavors
                self.assertEqual(sum(op[3] == 'Nutrition Facts' for op in text_ops), 1)
                for cid, cal in (('seaweed', '116'), ('truffle', '109'), ('mango', '100'), ('apple', '98'), ('coconut', '155')):
                    self.assertTrue(any(op[-1] == f'Components.{cid}.Calories' and op[3] == cal for op in text_ops))
                self.assertTrue(any('北美多列合并表' in w_msg for w_msg in warnings))
                min_sizes[(w, h)] = min(op[4] for op in text_ops)
        # Larger paper should yield larger text than compact 100x100
        self.assertGreater(min_sizes[(150, 200)], min_sizes[(100, 100)])

    def test_vector_pdf_and_svg_click_fields_and_component_allergens(self):
        import re
        row = five_flavor_product(120, 100, prop65='YES')
        svg, _ = svg_text(row)
        plain = re.sub(r'<[^>]+>', '', svg)
        self.assertIn('data-field="Components.seaweed.Calories"', svg)
        self.assertIn('data-field="Components.coconut.Contains"', svg)
        self.assertIn('Tree Nuts (Coconut)', plain)
        self.assertIn('CALIFORNIA PROPOSITION', plain)

        pages = PdfReader(BytesIO(pdf_bytes([row]))).pages
        self.assertEqual(len(pages), 1)
        self.assertAlmostEqual(float(pages[0].mediabox.width), 120 * MM, places=3)
        self.assertAlmostEqual(float(pages[0].mediabox.height), 100 * MM, places=3)
        extracted = pages[0].extract_text()
        self.assertIn('Nutrition Facts', extracted)
        self.assertIn('155', extracted)
        self.assertIn('嘉生食品-凍乾五脆', extracted)

    def test_eight_flavors_auto_splits_into_balanced_bands_on_tall_sticker(self):
        base = five_flavor_product(100, 180)
        comps = json.loads(base['Components'])
        for i in range(6, 9):
            comps.append(dict(comps[0], id=f'flavor-{i}', ComponentName=f'Flavor {i}', ComponentChineseName=f'口味{i}', Calories=100 + i))
        base['Components'] = json.dumps(comps, ensure_ascii=False)
        pages, warnings = layout_pages(base)
        self.assertEqual(len(pages), 1)
        self.assert_in_bounds(base, pages[0])
        self.assertTrue(any('自动分为 2 组并列表' in w_msg for w_msg in warnings))

    def test_mixed_serving_sizes_and_narrow_single_column_footer(self):
        row = five_flavor_product(75, 160, mixed_serving=True)
        pages, _ = layout_pages(row)
        self.assertEqual(len(pages), 1)
        self.assert_in_bounds(row, pages[0])
        texts = ' '.join(op[3] for op in pages[0].ops if op[0] == 'text')
        self.assertIn('Serving size varies', texts)
        self.assertIn('20g', texts)

    def test_retains_prop65_image_coords_and_reports_recommended_height_on_overflow(self):
        small = five_flavor_product(100, 50, prop65='YES')
        small.update(Prop65X_mm=6, Prop65Y_mm=70, Prop65Width_mm=40)
        # Normalization succeeds without image bounds error in aggregate mode
        normalized = normalize(small)
        self.assertEqual(normalized['Prop65Y_mm'], 70)
        with self.assertRaisesRegex(InputError, r'需要约 100×\d+ mm'):
            layout_pages(small)


if __name__ == '__main__':
    unittest.main()
