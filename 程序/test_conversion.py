import unittest
from io import BytesIO
from tempfile import TemporaryDirectory
from pypdf import PdfReader
from schema import SAMPLE, normalize, InputError
from nutrition_conversion import convert_nutrition
from excel_io import export_products, import_products
from product_store import ProductStore
from label import pdf_bytes

class ConversionTests(unittest.TestCase):
    def row(self):
        return dict(SAMPLE,ChinaNutritionEnabled='YES',ChinaServingBasis='package',
            ChinaEnergy_kJ_100g=1000,ChinaTotalFat_g_100g=10,ChinaSaturatedFat_g_100g=2,ChinaSodium_mg_100g=100,NetWeight='60g')

    def test_energy_and_package_rescale(self):
        r=normalize(self.row())
        self.assertEqual(r['Calories'],143)
        self.assertEqual((r['TotalFat_g'],r['Sodium_mg'],r['ServingSize'],r['ServingsPerContainer']),(6,60,'60g','1'))
        self.assertEqual(normalize(r),r)
        r=normalize(dict(r,NetWeight='80g'))
        self.assertEqual(r['TotalFat_g'],8)
        self.assertEqual(r['Calories'],191)

    def test_serving_differs_from_package(self):
        r=normalize(dict(self.row(),ChinaServingBasis='serving',ServingSize='1 pack (30g)',ServingsPerContainer='2'))
        self.assertEqual((r['TotalFat_g'],r['ServingSize'],r['ServingsPerContainer'],r['NetWeight']),(3,'1 pack (30g)','2','60g'))
        self.assertEqual(r['Calories'],72)

    def test_missing_zero_dv_and_manual(self):
        automatic=normalize(dict(self.row(),ChinaNutritionEnabled=''))
        self.assertEqual(automatic['ChinaNutritionEnabled'],'YES')
        self.assertEqual(automatic['Calories'],143)
        row=dict(self.row(),ChinaSodium_mg_100g=0,TotalSugars_g=17,Sodium_mg_DV=99)
        result=convert_nutrition(row)
        self.assertEqual(result['updates']['Sodium_mg'],0)
        self.assertEqual(result['updates']['Sodium_mg_DV'],'')
        self.assertNotIn('TotalSugars_g',result['updates'])
        self.assertIn('TotalSugars_g',result['missing'])
        manual=dict(row,ChinaNutritionEnabled='NO',Calories=222)
        self.assertEqual(convert_nutrition(manual)['updates'],{})
        self.assertEqual(normalize(manual)['Calories'],222)

    def test_ml_and_chinese_milliliter_conversion(self):
        # Package basis with mL
        r=normalize(dict(self.row(),NetWeight='250mL',ChinaServingBasis='package',
                         ChinaEnergy_kJ_100g=200,ChinaTotalCarbohydrate_g_100g=10,ChinaSodium_mg_100g=40))
        self.assertEqual(r['ServingSize'],'250mL')
        self.assertEqual(r['ServingsPerContainer'],'1')
        self.assertEqual(r['Calories'],120)
        self.assertEqual(r['TotalCarbohydrate_g'],25)
        self.assertEqual(r['Sodium_mg'],100)
        # Package basis with Chinese 毫升
        r_cn=normalize(dict(self.row(),NetWeight='200毫升',ChinaServingBasis='package',
                            ChinaEnergy_kJ_100g=418.4,ChinaTotalFat_g_100g=5))
        self.assertEqual(r_cn['ServingSize'],'200mL')
        self.assertEqual(r_cn['Calories'],200)
        self.assertEqual(r_cn['TotalFat_g'],10)
        # Serving basis with parenthetical mL
        r_srv=normalize(dict(self.row(),NetWeight='660mL',ChinaServingBasis='serving',
                             ServingSize='1 bottle (330mL)',ServingsPerContainer='2',
                             ChinaEnergy_kJ_100g=180,ChinaSodium_mg_100g=50))
        self.assertEqual(r_srv['ServingSize'],'1 bottle (330mL)')
        self.assertEqual(r_srv['Calories'],142)
        self.assertEqual(r_srv['Sodium_mg'],165)

    def test_invalid_source_or_grams(self):
        for key,value in [('ChinaEnergy_kJ_100g',-1),('ChinaEnergy_kJ_100g','nan'),('ChinaServingBasis','unknown'),('NetWeight','60oz'),('NetWeight','0g'),('NetWeight','0mL')]:
            with self.subTest(key=key,value=value),self.assertRaises(InputError):convert_nutrition(dict(self.row(),**{key:value}))
        with self.assertRaises(InputError):convert_nutrition(dict(self.row(),ChinaServingBasis='serving',ServingSize='one bag'))

    def test_xlsx_store_and_pdf(self):
        row=normalize(self.row());restored=import_products(export_products([row]))[0]
        for key in ('ChinaEnergy_kJ_100g','ChinaTotalFat_g_100g','ChinaNutritionEnabled','Calories'):self.assertEqual(row[key],restored[key])
        with TemporaryDirectory() as directory:
            saved=ProductStore(directory).save(row)
            self.assertEqual(ProductStore(directory).list()[0]['ChinaEnergy_kJ_100g'],saved['ChinaEnergy_kJ_100g'])
        page=PdfReader(BytesIO(pdf_bytes([row]))).pages[0]
        self.assertIn('143',page.extract_text());self.assertNotIn('ChinaEnergy',page.extract_text())
        self.assertAlmostEqual(float(page.mediabox.width),100*72/25.4,places=4)

if __name__=='__main__':unittest.main()
