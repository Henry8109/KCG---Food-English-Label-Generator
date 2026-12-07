import base64
from http.server import ThreadingHTTPServer
from io import BytesIO
import json
from pathlib import Path
from threading import Thread
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from PIL import Image, ImageDraw, ImageFont

from app import Handler, TOKEN
from ocr_service import (
    ocr_status,
    parse_ocr_results,
    extract_packaging_fields,
    parse_pasted_text,
    recognize_region,
    _auto_orient_and_ocr,
)
from cn_en_glossary import (translate_ingredients, translate_shelf_life,
                            translate_storage, translate_country_of_origin, translate_field)
from schema import SAMPLE, InputError


def _box(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def _line(text, x0, y0, x1, y1, score=0.95):
    return {'text': text, 'score': score, 'box': _box(x0, y0, x1, y1)}


class OcrServiceTests(unittest.TestCase):
    def test_ocr_status_reports_available(self):
        status = ocr_status()
        self.assertTrue(status['available'])
        self.assertEqual(status['engine'], 'rapidocr')

    def test_per_100g_explicit_zero_missing_and_low_confidence(self):
        ocr_images = [{
            'id': 'img-1',
            'name': 'back.jpg',
            'width': 800,
            'height': 1000,
            'lines': [
                _line('营养成分表', 40, 40, 220, 75),
                _line('项目', 40, 90, 120, 120),
                _line('每100克', 240, 90, 360, 120),
                _line('NRV%', 440, 90, 520, 120),
                _line('能量', 40, 140, 120, 170),
                _line('1000 kJ', 240, 140, 360, 170, score=0.96),
                _line('12%', 440, 140, 520, 170),
                _line('蛋白质', 40, 190, 140, 220),
                _line('5.2g', 240, 190, 340, 220, score=0.72),
                _line('9%', 440, 190, 520, 220),
                _line('脂肪', 40, 240, 120, 270),
                _line('0g', 240, 240, 320, 270, score=0.98),
                _line('0%', 440, 240, 520, 270),
                _line('碳水化合物', 40, 290, 180, 320),
                _line('40g', 240, 290, 330, 320, score=0.95),
                _line('13%', 440, 290, 520, 320),
                # Sodium intentionally omitted to verify missing != 0
            ],
        }]
        result = parse_ocr_results(ocr_images)
        self.assertEqual(result['nutrition']['basis'], 'per_100g')
        self.assertEqual(result['nutrition']['unit'], 'g')
        fields = result['fields']
        self.assertEqual(fields['ChinaEnergy_kJ_100g']['value'], '1000')
        self.assertEqual(fields['ChinaEnergy_kJ_100g']['status'], 'ok')
        # Low confidence (< 0.80) flagged as review
        self.assertEqual(fields['ChinaProtein_g_100g']['value'], '5.2')
        self.assertEqual(fields['ChinaProtein_g_100g']['status'], 'review')
        # Explicit 0 preserved as explicitZero=True, status=ok
        self.assertEqual(fields['ChinaTotalFat_g_100g']['value'], '0')
        self.assertTrue(fields['ChinaTotalFat_g_100g'].get('explicitZero'))
        self.assertEqual(fields['ChinaTotalFat_g_100g']['status'], 'ok')
        # Missing core nutrient must be value=None, status=missing (never 0)
        self.assertIsNone(fields['ChinaSodium_mg_100g']['value'])
        self.assertEqual(fields['ChinaSodium_mg_100g']['status'], 'missing')
        self.assertIn('勿直接按 0 处理', fields['ChinaSodium_mg_100g']['reason'])

    def test_per_100ml_and_per_serving_basis_detection(self):
        ml_images = [{
            'id': 'ml-1', 'name': 'drink.jpg', 'width': 600, 'height': 600,
            'lines': [
                _line('项目', 40, 40, 120, 70),
                _line('每100毫升', 220, 40, 360, 70),
                _line('能量', 40, 90, 120, 120),
                _line('180kJ', 220, 90, 340, 120),
                _line('钠', 40, 140, 120, 170),
                _line('35mg', 220, 140, 340, 170),
            ],
        }]
        res_ml = parse_ocr_results(ml_images)
        self.assertEqual(res_ml['nutrition']['basis'], 'per_100ml')
        self.assertEqual(res_ml['nutrition']['unit'], 'mL')
        self.assertEqual(res_ml['fields']['ChinaEnergy_kJ_100g']['value'], '180')
        self.assertEqual(res_ml['fields']['ChinaSodium_mg_100g']['value'], '35')

        srv_images = [{
            'id': 'srv-1', 'name': 'snack.jpg', 'width': 600, 'height': 600,
            'lines': [
                _line('项目', 40, 40, 120, 70),
                _line('每份(30g)', 220, 40, 360, 70),
                _line('能量', 40, 90, 120, 120),
                _line('600kJ', 220, 90, 340, 120),
            ],
        }]
        res_srv = parse_ocr_results(srv_images)
        self.assertEqual(res_srv['nutrition']['basis'], 'per_serving')
        self.assertEqual(res_srv['nutrition']['servingSize'], '30g')

    def test_multiline_ingredients_and_existing_candidate_matching(self):
        ocr_images = [{
            'id': 'pkg-1', 'name': 'front.jpg', 'width': 800, 'height': 900,
            'lines': [
                _line('品名：桂圆抱莲子', 40, 40, 360, 75),
                _line('净含量：60g', 40, 90, 260, 125),
                _line('配料表：桂圆、莲子、', 40, 140, 420, 175),
                _line('米糠油、白砂糖', 40, 185, 360, 220),
                _line('保质期：6个月', 40, 240, 280, 275),
                _line('储存条件：置于阴凉干燥处', 40, 290, 460, 325),
            ],
        }]
        existing = [dict(SAMPLE, SKU='LY001', ChineseName='桂圆抱莲子', NetWeight='60g')]
        result = parse_ocr_results(ocr_images, existing_products=existing)
        self.assertEqual(result['fields']['ChineseName']['value'], '桂圆抱莲子')
        self.assertEqual(result['fields']['NetWeight']['value'], '60g')
        self.assertEqual(result['fields']['Ingredients']['value'], '桂圆、莲子、米糠油、白砂糖')
        self.assertEqual(result['fields']['ShelfLife']['value'], '6 months')
        self.assertEqual(len(result['candidates']), 1)
        self.assertEqual(result['candidates'][0]['sku'], 'LY001')
        self.assertIn('translations', result)
        by_field = {t['field']: t for t in result['translations']}
        self.assertEqual(by_field['ProductName']['source'], 'library')
        self.assertEqual(by_field['ProductName']['suggestedEn'], SAMPLE['ProductName'])
        self.assertEqual(by_field['ShelfLife']['suggestedEn'], '6 months')
        self.assertEqual(by_field['Storage']['suggestedEn'], 'Store in a cool, dry place')

    def test_glossary_ingredients_nested_untranslated_and_allergens(self):
        tr = translate_ingredients('水、酱油（水、大豆、小麦、食用盐）、白砂糖、神秘香料', allow_online=False)
        self.assertEqual(tr['source'], 'partial')
        self.assertTrue(tr['needsReview'])
        self.assertIn('Soy Sauce (Water, Soybeans, Wheat, Salt)', tr['suggestedEn'])
        self.assertIn('[未译: 神秘香料]', tr['suggestedEn'])
        self.assertEqual(tr['untranslated'], ['神秘香料'])
        self.assertIn('Soy', tr['allergens'])
        self.assertIn('Wheat', tr['allergens'])

    def test_online_translation_fallback_and_offline_graceful_degradation(self):
        ocr_images = [{
            'id': 'online-1', 'name': 'pkg.jpg', 'width': 800, 'height': 900,
            'lines': [
                _line('品名：秘制牛肉干', 40, 40, 360, 75),
                _line('配料表：水、白砂糖、神秘香料、野生菌菇', 40, 100, 520, 135),
                _line('制造商：湖南良品食品有限公司', 40, 160, 460, 195),
                _line('地址：湖南省湘潭市花石镇', 40, 220, 460, 255),
            ],
        }]
        fake_map = {
            '秘制牛肉干': 'Secret Recipe Beef Jerky',
            '神秘香料\n野生菌菇': 'secret spice\nwild mushroom',
            '湖南良品食品有限公司': 'Hunan Liangpin Food Co., Ltd.',
            '湖南省湘潭市花石镇': 'Huashi Town, Xiangtan City, Hunan Province',
        }
        with patch('cn_en_glossary.translate_online_zh_en', side_effect=lambda txt, **kw: fake_map.get(txt)):
            res = parse_ocr_results(ocr_images, allow_online=True)
        by_field = {t['field']: t for t in res['translations']}
        self.assertEqual(by_field['ProductName']['source'], 'machine')
        self.assertEqual(by_field['ProductName']['suggestedEn'], 'Secret Recipe Beef Jerky')
        self.assertTrue(by_field['ProductName']['needsReview'])
        self.assertEqual(res['fields']['ProductName']['value'], 'Secret Recipe Beef Jerky')
        self.assertEqual(res['fields']['ProductName']['translationSource'], 'machine')
        self.assertEqual(by_field['Ingredients']['source'], 'machine')
        self.assertIn('Secret spice', by_field['Ingredients']['suggestedEn'])
        self.assertIn('Wild mushroom', by_field['Ingredients']['suggestedEn'])
        self.assertEqual(by_field['Ingredients']['untranslated'], [])
        self.assertTrue(by_field['Ingredients'].get('machineTranslated'))
        self.assertEqual(res['fields']['Manufacturer']['value'], 'Hunan Liangpin Food Co., Ltd.')
        self.assertEqual(res['fields']['Address']['value'], 'Huashi Town, Xiangtan City, Hunan Province')

        # Offline fallback (translate_online_zh_en returns None) preserves [未译: ...] without errors
        with patch('cn_en_glossary.translate_online_zh_en', return_value=None):
            res_off = parse_ocr_results(ocr_images, allow_online=True)
        by_field_off = {t['field']: t for t in res_off['translations']}
        self.assertEqual(by_field_off['ProductName']['source'], 'manual')
        self.assertIn('[未译: 秘制牛肉干]', by_field_off['ProductName']['suggestedEn'])
        self.assertEqual(by_field_off['Ingredients']['source'], 'partial')
        self.assertEqual(by_field_off['Ingredients']['untranslated'], ['神秘香料', '野生菌菇'])

    def test_real_world_oatmeal_adjacent_fields_do_not_bleed(self):
        ocr_images = [{
            'id': 'oat-1', 'name': 'oatmeal.jpg', 'width': 1000, 'height': 1200,
            'lines': [
                _line('配料：燕麦片、白砂糖、全脂乳粉（冲调谷物制品） 营养成分表30% 营养素参考值%', 40, 40, 900, 75),
                _line('反式脂肪酸不应超过每日推荐量', 40, 85, 500, 115),
                _line('产地：广东省汕头市 电子邮箱：info@example.com 电话：400-888-8888 地址：汕头市龙湖区工业园 生产商：广东皇麦世家食品有限公司 保质期：18个月 生产日期：见包装袋背面上方 产品标准号：GB19640 致敏原信息：含有麸质的谷物、乳制品', 40, 150, 960, 185),
            ],
        }]
        res = parse_ocr_results(ocr_images, allow_online=False)
        fields = res['fields']
        self.assertEqual(fields['ShelfLife']['value'], '18 months')
        self.assertEqual(fields['CountryOfOrigin']['value'], 'China')
        self.assertEqual(fields['Manufacturer']['value'], '广东皇麦世家食品有限公司')
        self.assertEqual(fields['Address']['value'], '汕头市龙湖区工业园')
        self.assertEqual(fields['Ingredients']['value'], '燕麦片、白砂糖、全脂乳粉（冲调谷物制品）')
        self.assertNotIn('营养成分表', fields['Ingredients']['value'])
        self.assertNotIn('反式脂肪酸', fields['Ingredients']['value'])
        self.assertNotIn('保质期', fields['Manufacturer']['value'])
        self.assertNotIn('电子邮箱', fields['CountryOfOrigin']['raw'])

    def test_glossary_shelf_life_storage_origin_and_library_reuse(self):
        self.assertEqual(translate_shelf_life('12个月')['suggestedEn'], '12 months')
        self.assertEqual(translate_shelf_life('180天')['suggestedEn'], '180 days')
        self.assertEqual(translate_shelf_life('1年')['suggestedEn'], '12 months')
        self.assertEqual(translate_country_of_origin('中国广东省')['suggestedEn'], 'China')
        st = translate_storage('置于阴凉干燥处，避免阳光直射，开封后尽快食用')
        self.assertEqual(st['source'], 'glossary')
        self.assertIn('Store in a cool, dry place', st['suggestedEn'])
        self.assertIn('avoid direct sunlight', st['suggestedEn'])
        self.assertIn('consume promptly after opening', st['suggestedEn'])
        # Library reuse
        existing = [dict(SAMPLE, SKU='LY001', ChineseName='桂圆抱莲子', ProductName='Longan Embracing Lotus Seeds', RecordStatus='confirmed')]
        lib = translate_field('ProductName', '桂圆抱莲子', existing_products=existing)
        self.assertEqual(lib['source'], 'library')
        self.assertEqual(lib['suggestedEn'], 'Longan Embracing Lotus Seeds')
        self.assertFalse(lib['needsReview'])

    def test_real_rapidocr_inference_on_rendered_chinese_label(self):
        # Find a Chinese-capable TTF font (bundled Noto/SourceHan or Windows system font)
        assets_dir = Path(__file__).parent / 'assets'
        font_candidates = list(assets_dir.glob('*Noto*.ttf')) + list(assets_dir.glob('*SourceHan*.ttf')) + [
            Path(r'C:\Windows\Fonts\msyh.ttc'),
            Path(r'C:\Windows\Fonts\simhei.ttf'),
        ]
        font_path = next((p for p in font_candidates if p.exists()), None)
        if font_path is None:
            self.skipTest('No Chinese TTF font available for synthetic label image rendering')

        img = Image.new('RGB', (900, 560), color=(255, 255, 255))
        draw = ImageDraw.Draw(img)
        font = ImageFont.truetype(str(font_path), 30)
        lines = [
            ('品名：绿茶饮料', 40, 30),
            ('净含量：250mL', 40, 85),
            ('配料：水、绿茶、白砂糖', 40, 140),
            ('营养成分表', 40, 210),
            ('项目', 40, 265), ('每100mL', 300, 265), ('NRV%', 580, 265),
            ('能量', 40, 320), ('180kJ', 300, 320), ('2%', 580, 320),
            ('脂肪', 40, 375), ('0g', 300, 375), ('0%', 580, 375),
            ('钠', 40, 430), ('25mg', 300, 430), ('1%', 580, 430),
        ]
        for text, x, y in lines:
            draw.text((x, y), text, fill=(0, 0, 0), font=font)

        buf = BytesIO()
        img.save(buf, format='PNG')
        data_url = 'data:image/png;base64,' + base64.b64encode(buf.getvalue()).decode('ascii')

        result = extract_packaging_fields([{'id': 'synth-1', 'name': 'label.png', 'role': 'nutrition', 'dataUrl': data_url}])
        self.assertTrue(result['ready'])
        self.assertEqual(len(result['images']), 1)
        self.assertGreater(len(result['images'][0]['lines']), 0)
        self.assertEqual(result['nutrition']['basis'], 'per_100ml')
        self.assertEqual(result['fields']['ChinaEnergy_kJ_100g']['value'], '180')
        self.assertEqual(result['fields']['ChinaTotalFat_g_100g']['value'], '0')
        self.assertTrue(result['fields']['ChinaTotalFat_g_100g'].get('explicitZero'))
        self.assertEqual(result['fields']['ChinaSodium_mg_100g']['value'], '25')

    def test_ingredients_and_advisory_above_nutrition_table_do_not_block_values(self):
        ocr_images = [{
            'id': 'ing-above-1',
            'name': 'pouch_back.jpg',
            'width': 900,
            'height': 1200,
            'lines': [
                _line('配料：小麦粉、白砂糖、植物脂肪、食用盐', 40, 40, 620, 70),
                _line('温馨提示：反式脂肪酸不应超过每日推荐量，过多摄入糖和脂肪不利健康', 40, 85, 760, 115),
                _line('营养成分表', 40, 180, 220, 212),
                _line('项目', 40, 230, 120, 260),
                _line('每100g', 260, 230, 380, 260),
                _line('NRV%', 460, 230, 550, 260),
                _line('能量', 40, 280, 120, 310),
                _line('1783 kJ', 260, 280, 380, 310),
                _line('21%', 460, 280, 540, 310),
                _line('脂肪', 40, 330, 120, 360),
                _line('18.5 g', 260, 330, 380, 360),
                _line('31%', 460, 330, 540, 360),
                _line('反式脂肪酸', 40, 380, 180, 410),
                _line('0 g', 260, 380, 340, 410),
                _line('碳水化合物', 40, 430, 180, 460),
                _line('52.0 g', 260, 430, 380, 460),
                _line('17%', 460, 430, 540, 460),
                _line('糖', 40, 480, 100, 510),
                _line('12.4 g', 260, 480, 380, 510),
                _line('钠', 40, 530, 100, 560),
                _line('576 mg', 260, 530, 380, 560),
                _line('29%', 460, 530, 540, 560),
            ],
        }]
        res = parse_ocr_results(ocr_images)
        fields = res['fields']
        self.assertEqual(res['nutrition']['basis'], 'per_100g')
        self.assertEqual(fields['ChinaEnergy_kJ_100g']['value'], '1783')
        self.assertEqual(fields['ChinaTotalFat_g_100g']['value'], '18.5')
        self.assertEqual(fields['ChinaTotalFat_g_100g']['status'], 'ok')
        self.assertEqual(fields['ChinaTransFat_g_100g']['value'], '0')
        self.assertTrue(fields['ChinaTransFat_g_100g'].get('explicitZero'))
        self.assertEqual(fields['ChinaTotalSugars_g_100g']['value'], '12.4')
        self.assertEqual(fields['ChinaSodium_mg_100g']['value'], '576')

    def test_skewed_packaging_photo_vertical_offset_pairing(self):
        # Line height = 30px; value column is offset vertically by +27px (0.9 line height)
        # even with a flat header, exercising skew-tolerant Pass 2 nearest-Y pairing.
        flat_header_skewed_rows = [{
            'id': 'skew-1',
            'name': 'curved_pouch.jpg',
            'width': 800,
            'height': 900,
            'lines': [
                _line('营养成分表', 40, 40, 220, 70),
                _line('项目', 40, 90, 120, 120),
                _line('每100g', 280, 90, 400, 120),
                _line('NRV%', 500, 90, 590, 120),
                # Row 1: y=150..180 vs value y=177..207 (+27px = 0.9 * 30px)
                _line('能量', 40, 150, 120, 180),
                _line('1783 kJ', 280, 177, 400, 207),
                _line('21%', 500, 185, 580, 215),
                # Row 2: y=230..260 vs value y=258..288 (+28px = 0.93 * 30px)
                _line('蛋白质', 40, 230, 140, 260),
                _line('14.3 g', 280, 258, 390, 288),
                _line('24%', 500, 265, 580, 295),
                # Row 3: y=310..340 vs value y=336..366 (+26px = 0.87 * 30px)
                _line('钠', 40, 310, 100, 340),
                _line('576 mg', 280, 336, 400, 366),
                _line('29%', 500, 342, 580, 372),
            ],
        }]
        res1 = parse_ocr_results(flat_header_skewed_rows)
        self.assertEqual(res1['fields']['ChinaEnergy_kJ_100g']['value'], '1783')
        self.assertEqual(res1['fields']['ChinaProtein_g_100g']['value'], '14.3')
        self.assertEqual(res1['fields']['ChinaSodium_mg_100g']['value'], '576')
        rows1 = {r['field']: r for r in res1['nutrition']['rows']}
        self.assertEqual(rows1['ChinaEnergy_kJ_100g']['nrv'], '21%')
        self.assertEqual(rows1['ChinaProtein_g_100g']['nrv'], '24%')
        self.assertEqual(rows1['ChinaSodium_mg_100g']['nrv'], '29%')

        # Tilted table where both header and rows slope downward by 30px (1.0 line height) across columns
        tilted_table = [{
            'id': 'skew-2',
            'name': 'tilted_pouch.jpg',
            'width': 800,
            'height': 900,
            'lines': [
                _line('营养成分表', 40, 40, 220, 70),
                _line('项目', 40, 90, 120, 120),
                _line('每100g', 280, 120, 400, 150),
                _line('NRV%', 500, 145, 590, 175),
                _line('能量', 40, 160, 120, 190),
                _line('1783 kJ', 280, 190, 400, 220),
                _line('21%', 500, 215, 580, 245),
                _line('蛋白质', 40, 230, 140, 260),
                _line('14.3 g', 280, 260, 390, 290),
                _line('24%', 500, 285, 580, 315),
                _line('钠', 40, 300, 100, 330),
                _line('576 mg', 280, 330, 400, 360),
                _line('29%', 500, 355, 580, 385),
            ],
        }]
        res2 = parse_ocr_results(tilted_table)
        self.assertEqual(res2['fields']['ChinaEnergy_kJ_100g']['value'], '1783')
        self.assertEqual(res2['fields']['ChinaProtein_g_100g']['value'], '14.3')
        self.assertEqual(res2['fields']['ChinaSodium_mg_100g']['value'], '576')

    def test_ocr_noise_cleaning_digits_units_and_basis(self):
        ocr_images = [{
            'id': 'noise-1',
            'name': 'noisy.jpg',
            'width': 800,
            'height': 800,
            'lines': [
                _line('营养成分表', 40, 40, 220, 70),
                _line('项目', 40, 90, 120, 120),
                _line('每 100 克', 240, 90, 380, 120),
                _line('NRV%', 460, 90, 540, 120),
                _line('能量', 40, 140, 120, 170),
                _line('1783 k]', 240, 140, 360, 170),
                _line('蛋白质', 40, 190, 140, 220),
                _line('14. 3 g', 240, 190, 360, 220),
                _line('脂肪', 40, 240, 120, 270),
                _line('0.Og', 240, 240, 340, 270),
                _line('碳水化合物', 40, 290, 180, 320),
                _line('0 . 5 g', 240, 290, 340, 320),
                _line('钠', 40, 340, 100, 370),
                _line('576 mg', 240, 340, 360, 370),
            ],
        }]
        res = parse_ocr_results(ocr_images)
        self.assertEqual(res['nutrition']['basis'], 'per_100g')
        self.assertEqual(res['nutrition']['unit'], 'g')
        self.assertEqual(res['fields']['ChinaEnergy_kJ_100g']['value'], '1783')
        self.assertEqual(res['fields']['ChinaProtein_g_100g']['value'], '14.3')
        self.assertEqual(res['fields']['ChinaTotalFat_g_100g']['value'], '0')
        self.assertTrue(res['fields']['ChinaTotalFat_g_100g'].get('explicitZero'))
        self.assertEqual(res['fields']['ChinaTotalCarbohydrate_g_100g']['value'], '0.5')
        self.assertEqual(res['fields']['ChinaSodium_mg_100g']['value'], '576')

        # Thousands-spaced energy value: '1 783 kJ'
        spaced_energy = [{
            'id': 'noise-2',
            'name': 'noisy_spaced.jpg',
            'width': 800,
            'height': 500,
            'lines': [
                _line('项目', 40, 40, 120, 70),
                _line('每 100 克', 240, 40, 380, 70),
                _line('能量', 40, 90, 120, 120),
                _line('1 783 kJ', 240, 90, 380, 120),
            ],
        }]
        res_spaced = parse_ocr_results(spaced_energy)
        self.assertEqual(res_spaced['nutrition']['basis'], 'per_100g')
        self.assertEqual(res_spaced['fields']['ChinaEnergy_kJ_100g']['value'], '1783')

    def test_multicolumn_value_and_nrv_percent_separation(self):
        ocr_images = [{
            'id': 'nrv-1',
            'name': 'multicolumn.jpg',
            'width': 800,
            'height': 700,
            'lines': [
                _line('营养成分表', 40, 40, 220, 70),
                _line('项目 每100g NRV%', 40, 90, 520, 120),
                # Single-box combined multi-column rows
                _line('能量 1783千焦 21%', 40, 140, 520, 170),
                _line('脂肪 18.5g 31%', 40, 190, 520, 220),
                # Separate-cell multi-column row
                _line('蛋白质', 40, 240, 140, 270),
                _line('14.3g 24%', 260, 240, 480, 270),
            ],
        }]
        res = parse_ocr_results(ocr_images)
        self.assertEqual(res['fields']['ChinaTotalFat_g_100g']['value'], '18.5')
        self.assertEqual(res['fields']['ChinaEnergy_kJ_100g']['value'], '1783')
        self.assertEqual(res['fields']['ChinaProtein_g_100g']['value'], '14.3')
        rows_by_field = {r['field']: r for r in res['nutrition']['rows']}
        self.assertEqual(rows_by_field['ChinaTotalFat_g_100g']['value'], '18.5')
        self.assertEqual(rows_by_field['ChinaTotalFat_g_100g']['nrv'], '31%')
        self.assertEqual(rows_by_field['ChinaEnergy_kJ_100g']['value'], '1783')
        self.assertEqual(rows_by_field['ChinaEnergy_kJ_100g']['nrv'], '21%')
        self.assertEqual(rows_by_field['ChinaProtein_g_100g']['value'], '14.3')
        self.assertEqual(rows_by_field['ChinaProtein_g_100g']['nrv'], '24%')

        # Anchor-only diagnostic warning when table header is seen but 0 nutrient rows parsed
        header_only = [{
            'id': 'nrv-2',
            'name': 'blurry_table.jpg',
            'width': 600,
            'height': 400,
            'lines': [
                _line('营养成分表', 40, 40, 220, 70),
                _line('项目', 40, 90, 120, 120),
                _line('每100g', 240, 90, 360, 120),
            ],
        }]
        res_empty = parse_ocr_results(header_only)
        self.assertEqual(res_empty['nutrition']['rows'], [])
        self.assertTrue(any('营养成分表表头' in w for w in res_empty['warnings']))

    def _make_data_url(self, width=400, height=200, marker_top_left=False):
        img = Image.new('RGB', (width, height), color=(255, 255, 255))
        if marker_top_left:
            # Distinct red marker at top-left corner (0, 0) to detect exact CW rotation
            img.putpixel((0, 0), (255, 0, 0))
        buf = BytesIO()
        img.save(buf, format='PNG')
        return 'data:image/png;base64,' + base64.b64encode(buf.getvalue()).decode('ascii')

    def test_parse_pasted_text_multiline_inline_slash_nutrition_and_translations(self):
        sample_text = (
            '品名：桂圆抱莲子\n'
            '净含量：60g\n'
            '配料表：水、白砂糖、大豆、小麦\n'
            '保质期：12个月\n'
            '储存条件：置于阴凉干燥处\n'
            '原产地：中国广东省\n'
            '营养成分表：每100g / 能量 1783千焦 21% / 蛋白质 6.8克 11% / 脂肪 12.2克 20% / 钠 160毫克 8%\n'
        )
        res = parse_pasted_text(sample_text, allow_online=False)
        self.assertEqual(res['engine'], 'text-parser')
        self.assertTrue(res['ready'])
        self.assertEqual(res['targetSection'], 'all')
        self.assertEqual(res['nutrition']['basis'], 'per_100g')
        self.assertEqual(res['fields']['ChineseName']['value'], '桂圆抱莲子')
        self.assertEqual(res['fields']['NetWeight']['value'], '60g')
        self.assertEqual(res['fields']['Ingredients']['value'], '水、白砂糖、大豆、小麦')
        self.assertEqual(res['fields']['ShelfLife']['value'], '12 months')
        self.assertEqual(res['fields']['CountryOfOrigin']['value'], 'China')

        # Inline slash-separated nutrition values and NRV%
        self.assertEqual(res['fields']['ChinaEnergy_kJ_100g']['value'], '1783')
        self.assertEqual(res['fields']['ChinaProtein_g_100g']['value'], '6.8')
        self.assertEqual(res['fields']['ChinaTotalFat_g_100g']['value'], '12.2')
        self.assertEqual(res['fields']['ChinaSodium_mg_100g']['value'], '160')
        rows_by_field = {r['field']: r for r in res['nutrition']['rows']}
        self.assertEqual(rows_by_field['ChinaEnergy_kJ_100g']['nrv'], '21%')
        self.assertEqual(rows_by_field['ChinaProtein_g_100g']['nrv'], '11%')
        self.assertEqual(rows_by_field['ChinaTotalFat_g_100g']['nrv'], '20%')
        self.assertEqual(rows_by_field['ChinaSodium_mg_100g']['nrv'], '8%')

        # English translation output
        by_field = {t['field']: t for t in res['translations']}
        self.assertIn('Water', by_field['Ingredients']['suggestedEn'])
        self.assertIn('Soybeans', by_field['Ingredients']['suggestedEn'])
        self.assertIn('Wheat', by_field['Ingredients']['suggestedEn'])
        self.assertEqual(by_field['ShelfLife']['suggestedEn'], '12 months')
        self.assertIn('Store in a cool, dry place', by_field['Storage']['suggestedEn'])
        self.assertEqual(by_field['CountryOfOrigin']['suggestedEn'], 'China')
        self.assertIn('Soy', by_field['Contains']['suggestedEn'])
        self.assertIn('Wheat', by_field['Contains']['suggestedEn'])

        # target_section='nutrition' filters out non-nutrient fields and translations
        res_nut = parse_pasted_text(sample_text, target_section='nutrition', allow_online=False)
        self.assertEqual(res_nut['targetSection'], 'nutrition')
        self.assertIn('ChinaEnergy_kJ_100g', res_nut['fields'])
        self.assertIn('ChinaProtein_g_100g', res_nut['fields'])
        self.assertIn('ChinaTotalFat_g_100g', res_nut['fields'])
        self.assertNotIn('ChineseName', res_nut['fields'])
        self.assertNotIn('Ingredients', res_nut['fields'])
        self.assertNotIn('ShelfLife', res_nut['fields'])
        self.assertEqual(res_nut['translations'], [])
        self.assertEqual(res_nut['candidates'], [])
        self.assertGreaterEqual(len(res_nut['nutrition']['rows']), 4)

    def test_parse_pasted_text_empty_and_invalid_section_raise_input_error(self):
        for bad in ('', '   \n\t  ', None):
            with self.assertRaises(InputError):
                parse_pasted_text(bad, allow_online=False)
        with self.assertRaises(InputError):
            parse_pasted_text('品名：测试', target_section='unknown', allow_online=False)

    def test_recognize_region_crop_clamping_rotation_and_section_filtering(self):
        data_url = self._make_data_url(400, 200)
        seen_sizes = []

        def fake_ocr(pil_img):
            seen_sizes.append(pil_img.size)
            return [
                _line('品名：香脆饼干', 20, 20, 260, 50),
                _line('配料：小麦粉、白砂糖、大豆油', 20, 60, 380, 90),
                _line('营养成分表', 20, 110, 180, 140),
                _line('项目', 20, 150, 90, 180),
                _line('每100g', 180, 150, 290, 180),
                _line('能量', 20, 190, 90, 220),
                _line('1783 kJ', 180, 190, 300, 220),
                _line('蛋白质', 20, 230, 110, 260),
                _line('6.8 g', 180, 230, 280, 260),
            ]

        # 1. Rotation 90° CW on 400x200 image without crop -> 200x400 passed to OCR
        with patch('ocr_service._run_ocr_on_image', side_effect=fake_ocr):
            res_rot = recognize_region(data_url, crop=None, rotation=90, target_section='nutrition', allow_online=False)
        self.assertEqual(seen_sizes[-1], (200, 400))
        self.assertEqual(res_rot['targetSection'], 'nutrition')
        self.assertEqual(res_rot['fields']['ChinaEnergy_kJ_100g']['value'], '1783')
        self.assertEqual(res_rot['fields']['ChinaProtein_g_100g']['value'], '6.8')
        self.assertNotIn('ChineseName', res_rot['fields'])
        self.assertNotIn('Ingredients', res_rot['fields'])
        self.assertEqual(res_rot['translations'], [])

        # 2. Out-of-bounds crop clamping + ingredients filtering
        with patch('ocr_service._run_ocr_on_image', side_effect=fake_ocr):
            res_ing = recognize_region(
                data_url,
                crop={'x': -0.25, 'y': 0.85, 'w': 0.5, 'h': 0.5},
                rotation=0,
                target_section='ingredients',
                allow_online=False,
            )
        self.assertGreaterEqual(seen_sizes[-1][0], 16)
        self.assertGreaterEqual(seen_sizes[-1][1], 16)
        self.assertEqual(res_ing['targetSection'], 'ingredients')
        self.assertIn('Ingredients', res_ing['fields'])
        self.assertNotIn('ChinaEnergy_kJ_100g', res_ing['fields'])
        self.assertNotIn('ChineseName', res_ing['fields'])
        self.assertEqual(res_ing['nutrition']['rows'], [])
        self.assertTrue(any(t['field'] == 'Ingredients' for t in res_ing['translations']))

        # 3. Tiny crop clamping (near-zero w/h clamped to >= 16px before upscale)
        with patch('ocr_service._run_ocr_on_image', side_effect=fake_ocr):
            res_tiny = recognize_region(
                data_url,
                crop={'x': 0.99, 'y': 0.99, 'w': 0.001, 'h': 0.001},
                rotation=0,
                target_section='all',
                allow_online=False,
            )
        self.assertTrue(res_tiny['ready'])
        self.assertGreaterEqual(seen_sizes[-1][0], 16)
        self.assertGreaterEqual(seen_sizes[-1][1], 16)

        # 4. Ingredients fallback when cropped region has no '配料：' prefix
        def fake_raw_ingredients_ocr(_pil_img):
            return [_line('小麦粉、白砂糖、食用盐', 20, 20, 320, 50)]

        with patch('ocr_service._run_ocr_on_image', side_effect=fake_raw_ingredients_ocr):
            res_raw_ing = recognize_region(
                data_url,
                crop={'x': 0.1, 'y': 0.1, 'w': 0.5, 'h': 0.3},
                rotation=0,
                target_section='ingredients',
                allow_online=False,
            )
        self.assertEqual(res_raw_ing['fields']['Ingredients']['value'], '小麦粉、白砂糖、食用盐')
        self.assertIn('Wheat', res_raw_ing['fields']['Contains']['value'])

        # 5. Invalid rotation raises InputError
        with self.assertRaises(InputError):
            recognize_region(data_url, rotation=45, allow_online=False)

    def test_auto_orient_and_ocr_selects_upright_270_and_sets_applied_rotation(self):
        img = Image.new('RGB', (600, 800), color=(255, 255, 255))
        # Red marker at original top-left (0, 0):
        # 0° -> (0, 0) in 600x800
        # 90° CW -> (799, 0) in 800x600
        # 270° CW -> (0, 599) in 800x600
        # 180° -> (599, 799) in 600x800
        img.putpixel((0, 0), (255, 0, 0))

        def fake_orient_ocr(candidate):
            w, h = candidate.size
            if (w, h) == (600, 800) and candidate.getpixel((0, 0)) == (255, 0, 0):
                # 0°: sideways photo yields tall/vertical boxes and garbled text
                return [
                    _line('|||', 40, 40, 65, 200, score=0.60),
                    _line('111', 90, 40, 115, 210, score=0.58),
                    _line('abc', 140, 40, 165, 190, score=0.62),
                ]
            if (w, h) == (800, 600) and candidate.getpixel((0, 599)) == (255, 0, 0):
                # 270° CW: upright photo yields horizontal boxes with strong packaging/nutrition keywords
                return [
                    _line('营养成分表', 40, 40, 240, 72, score=0.98),
                    _line('项目', 40, 90, 120, 120, score=0.97),
                    _line('每100g', 240, 90, 380, 120, score=0.97),
                    _line('能量', 40, 140, 130, 170, score=0.96),
                    _line('1783 kJ', 240, 140, 380, 170, score=0.96),
                    _line('蛋白质', 40, 190, 150, 220, score=0.95),
                    _line('6.8 g', 240, 190, 360, 220, score=0.95),
                    _line('脂肪', 40, 240, 130, 270, score=0.96),
                    _line('12.2 g', 240, 240, 360, 270, score=0.96),
                ]
            # 90° CW or 180°: upside-down / garbled
            return [_line('xyz', 40, 40, 120, 70, score=0.55)]

        with patch('ocr_service._run_ocr_on_image', side_effect=fake_orient_ocr):
            upright_img, lines, applied_rot = _auto_orient_and_ocr(img)
        self.assertEqual(applied_rot, 270)
        self.assertEqual(upright_img.size, (800, 600))
        self.assertTrue(any('营养成分表' in l['text'] for l in lines))

        # Verify extract_packaging_fields propagates appliedRotation and uprightDataUrl
        data_url = self._make_data_url(600, 800, marker_top_left=True)
        with patch('ocr_service._run_ocr_on_image', side_effect=fake_orient_ocr), \
             patch('ocr_service._enhance_small_nutrition_region', side_effect=lambda _im, ls: ls):
            res = extract_packaging_fields(
                [{'id': 'sideways-1', 'name': 'sideways.jpg', 'dataUrl': data_url}],
                allow_online=False,
            )
        self.assertEqual(res['images'][0]['appliedRotation'], 270)
        self.assertEqual(res['images'][0]['width'], 800)
        self.assertEqual(res['images'][0]['height'], 600)
        self.assertTrue(res['images'][0]['uprightDataUrl'].startswith('data:image/jpeg;base64,'))
        self.assertEqual(res['fields']['ChinaEnergy_kJ_100g']['value'], '1783')
        self.assertEqual(res['fields']['ChinaProtein_g_100g']['value'], '6.8')


class OcrApiEndpointTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        cls.thread = Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.url = f'http://127.0.0.1:{cls.server.server_port}'

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)

    def _post_json(self, path, payload, token=TOKEN):
        headers = {'Content-Type': 'application/json'}
        if token is not None:
            headers['X-Local-Token'] = token
        req = Request(
            self.url + path,
            data=json.dumps(payload).encode('utf-8'),
            headers=headers,
            method='POST',
        )
        with urlopen(req) as resp:
            return resp.status, json.loads(resp.read().decode('utf-8'))

    def test_post_parse_text_endpoint(self):
        text = (
            '品名：桂圆抱莲子\n'
            '配料：水、白砂糖、大豆\n'
            '营养成分表：每100g / 能量 1783千焦 21% / 蛋白质 6.8克 11% / 脂肪 12.2克 20%'
        )
        with patch('cn_en_glossary.translate_online_zh_en', return_value=None):
            status, body = self._post_json('/api/parse-text', {'text': text, 'targetSection': 'all'})
        self.assertEqual(status, 200)
        self.assertEqual(body['engine'], 'text-parser')
        self.assertTrue(body['ready'])
        self.assertEqual(body['fields']['ChineseName']['value'], '桂圆抱莲子')
        self.assertEqual(body['fields']['ChinaEnergy_kJ_100g']['value'], '1783')
        self.assertEqual(body['fields']['ChinaProtein_g_100g']['value'], '6.8')
        self.assertEqual(body['fields']['ChinaTotalFat_g_100g']['value'], '12.2')

        # Section-filtered request
        with patch('cn_en_glossary.translate_online_zh_en', return_value=None):
            status_nut, body_nut = self._post_json('/api/parse-text', {'text': text, 'targetSection': 'nutrition'})
        self.assertEqual(status_nut, 200)
        self.assertEqual(body_nut['targetSection'], 'nutrition')
        self.assertIn('ChinaEnergy_kJ_100g', body_nut['fields'])
        self.assertNotIn('ChineseName', body_nut['fields'])

        # Empty text -> 400
        with self.assertRaises(HTTPError) as ctx:
            self._post_json('/api/parse-text', {'text': '   '})
        self.assertEqual(ctx.exception.code, 400)

        # Missing token -> 403
        with self.assertRaises(HTTPError) as ctx_auth:
            self._post_json('/api/parse-text', {'text': text}, token=None)
        self.assertEqual(ctx_auth.exception.code, 403)

    def test_post_ocr_region_endpoint(self):
        img = Image.new('RGB', (320, 240), color=(255, 255, 255))
        buf = BytesIO()
        img.save(buf, format='PNG')
        data_url = 'data:image/png;base64,' + base64.b64encode(buf.getvalue()).decode('ascii')

        mock_lines = [
            _line('营养成分表', 20, 20, 180, 50),
            _line('项目', 20, 60, 90, 90),
            _line('每100g', 160, 60, 260, 90),
            _line('能量', 20, 100, 90, 130),
            _line('1783 kJ', 160, 100, 280, 130),
            _line('钠', 20, 140, 80, 170),
            _line('160 mg', 160, 140, 270, 170),
        ]
        with patch('ocr_service._run_ocr_on_image', return_value=mock_lines), \
             patch('cn_en_glossary.translate_online_zh_en', return_value=None):
            status, body = self._post_json('/api/ocr/region', {
                'dataUrl': data_url,
                'crop': {'x': 0.1, 'y': 0.1, 'w': 0.8, 'h': 0.8},
                'rotation': 90,
                'targetSection': 'nutrition',
            })
        self.assertEqual(status, 200)
        self.assertTrue(body['ready'])
        self.assertEqual(body['targetSection'], 'nutrition')
        self.assertEqual(body['fields']['ChinaEnergy_kJ_100g']['value'], '1783')
        self.assertEqual(body['fields']['ChinaSodium_mg_100g']['value'], '160')
        self.assertEqual(body['translations'], [])

        # Invalid rotation -> 400
        with self.assertRaises(HTTPError) as ctx_rot:
            self._post_json('/api/ocr/region', {'dataUrl': data_url, 'rotation': 45})
        self.assertEqual(ctx_rot.exception.code, 400)

        # Missing token -> 403
        with self.assertRaises(HTTPError) as ctx_auth:
            self._post_json('/api/ocr/region', {'dataUrl': data_url}, token=None)
        self.assertEqual(ctx_auth.exception.code, 403)


if __name__ == '__main__':
    unittest.main()
