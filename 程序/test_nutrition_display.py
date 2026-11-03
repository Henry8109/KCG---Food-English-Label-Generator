import unittest
from io import BytesIO
from pypdf import PdfReader
from schema import SAMPLE,NUTRIENTS,normalize,nutrient_text
from label import pdf_bytes,svg_text

class NutritionDisplayTests(unittest.TestCase):
    def test_half_up_integer_decimal_and_zero(self):
        self.assertEqual(nutrient_text(142.5,'Calories'),'143')
        self.assertEqual(nutrient_text(1.25,'TotalFat_g'),'1.3')
        self.assertEqual(nutrient_text(2,'Protein_g'),'2.0')
        self.assertEqual(nutrient_text(.04,'Protein_g'),'0')
        self.assertEqual(nutrient_text(.05,'Protein_g'),'0.1')
    def test_blank_nutrients_preview_pdf_and_roundtrip(self):
        row=dict(SAMPLE,**{key:'' for key,*_ in NUTRIENTS})
        normalized=normalize(row)
        self.assertTrue(all(normalized[key]==0 for key,*_ in NUTRIENTS))
        self.assertEqual(normalize(normalized),normalized)
        svg_text(row)
        page=PdfReader(BytesIO(pdf_bytes([row]))).pages[0]
        self.assertNotIn('0.0g',page.extract_text())
    def test_numeric_format_in_pdf(self):
        row=dict(SAMPLE,Calories=142.5,Protein_g=2,TotalFat_g=1.25)
        normalized=normalize(row)
        self.assertEqual(normalized['Calories'],143)
        self.assertEqual(normalized['TotalFat_g'],1.3)
        text=PdfReader(BytesIO(pdf_bytes([row]))).pages[0].extract_text()
        self.assertIn('143',text);self.assertIn('2.0g',text);self.assertIn('1.3g',text)
