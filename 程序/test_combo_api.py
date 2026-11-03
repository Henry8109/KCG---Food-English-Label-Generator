import json
import tempfile
import unittest
from io import BytesIO
from threading import Thread
from unittest.mock import patch
from urllib.request import Request, urlopen
from http.server import ThreadingHTTPServer

from openpyxl import load_workbook
from pypdf import PdfReader
from app import Handler, TOKEN
from product_store import ProductStore
from schema import SAMPLE
from test_readable_layout import reference_row


def kit():
    parts=[
        {'id':'noodle','ComponentName':'Noodles','ComponentChineseName':'面条',
         'Ingredients':'Wheat flour, water.', 'NetWeight':'60g',
         'ChinaEnergy_kJ_100g':1000,'ChinaProtein_g_100g':10,'ChinaNutritionEnabled':'YES'},
        {'id':'sauce','ComponentName':'Sauce','ComponentChineseName':'酱汁',
         'Ingredients':'Water, soy sauce.', 'NetWeight':'30g','Calories':12.5,
         'TotalFat_g':1.65,'TextStyles':'{"ComponentName":{"bold":true}}',
         'FutureComponentNote':'retain'},
    ]
    return dict(SAMPLE,SKU='KIT-90',LabelMode='combo',ComboColumns='auto',NetWeight='90g',
                Ingredients='',ChinaNutritionEnabled='NO',Components=json.dumps(parts),
                Prop65X_mm=3,Prop65Y_mm=78,Prop65Width_mm=25)


class ComboApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        from pathlib import Path
        cls.workspace_patch=patch('app.WORKSPACE_ROOT',Path(cls.temp.name).resolve());cls.workspace_patch.start()
        from workspace_paths import archive_generated
        cls.archive_patch=patch('app.archive_generated',side_effect=lambda data,filename,**kw:archive_generated(data,filename,root=cls.temp.name,**kw))
        cls.archive_patch.start()
        cls.store=ProductStore(cls.temp.name)
        cls.store_patch=patch('app.STORE',cls.store);cls.store_patch.start()
        cls.server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        cls.thread=Thread(target=cls.server.serve_forever,daemon=True);cls.thread.start()
        cls.url=f'http://127.0.0.1:{cls.server.server_port}'

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown();cls.server.server_close();cls.thread.join()
        cls.store_patch.stop();cls.archive_patch.stop();cls.workspace_patch.stop();cls.temp.cleanup()

    def post(self,path,data):
        content=data if isinstance(data,bytes) else json.dumps(data).encode()
        return urlopen(Request(self.url+path,data=content,headers={'X-Local-Token':TOKEN}))

    def test_combination_persists_and_exports_with_single_products(self):
        saved=json.load(self.post('/api/products/save',{'row':kit()}))['product']
        reopened=ProductStore(self.temp.name).list()[0]
        self.assertEqual(reopened,saved)
        parts=json.loads(reopened['Components'])
        self.assertEqual([part['id'] for part in parts],['noodle','sauce'])
        self.assertEqual(parts[0]['Calories'],143)
        self.assertEqual(parts[1]['Calories'],13)
        self.assertEqual(parts[1]['FutureComponentNote'],'retain')
        single=dict(SAMPLE,SKU='SINGLE-60')
        pdf=self.post('/api/pdf',[saved,single]).read()
        pages=PdfReader(BytesIO(pdf)).pages
        self.assertEqual(len(pages),2)
        self.assertEqual(pages[0].extract_text().count('Nutrition Facts'),2)
        self.assertEqual(pages[1].extract_text().count('Nutrition Facts'),1)
        self.assertAlmostEqual(float(pages[0].mediabox.width),100*72/25.4,places=4)
        excel=self.post('/api/excel',[saved,single]).read()
        workbook=load_workbook(BytesIO(excel))
        self.assertIn('Components',workbook.sheetnames)
        imported=json.load(self.post('/api/import/xlsx',excel))['products']
        combo=next(row for row in imported if row['SKU']=='KIT-90')
        self.assertEqual(json.loads(combo['Components']),parts)
        self.assertEqual(next(row for row in imported if row['SKU']=='SINGLE-60')['LabelMode'],'single')

    def test_component_preview_navigation_and_actual_size_download(self):
        row=kit()
        row.update(LabelWidth_mm=80,LabelHeight_mm=80,Prop65X_mm=2.4,Prop65Y_mm=62.4,Prop65Width_mm=20)
        preview=json.load(self.post('/api/preview',row))
        self.assertIn('Components.noodle.Calories',preview['svg'])
        self.assertIn('Components.sauce.ComponentName',preview['svg'])
        ticket=json.load(self.post('/api/prepare',{'format':'pdf','rows':[row]}))
        self.assertIn('-80x80mm-',ticket['filename'])
        page=PdfReader(BytesIO(urlopen(self.url+ticket['url']).read())).pages[0]
        self.assertAlmostEqual(float(page.mediabox.height),80*72/25.4,places=4)

    def test_template_contains_readable_component_input_sheet(self):
        response=urlopen(self.url+'/api/import-template')
        workbook=load_workbook(BytesIO(response.read()))
        self.assertIn('Components',workbook.sheetnames)
        headings=[cell.value for cell in workbook['Components'][1]]
        self.assertTrue(any(str(value).startswith('SKU /') for value in headings))
        self.assertTrue(any(str(value).startswith('ComponentName /') for value in headings))

    def test_readable_preview_returns_every_page(self):
        preview=json.load(self.post('/api/preview',reference_row()))
        self.assertEqual(len(preview['pages']),1)
        self.assertEqual(preview['svg'],preview['pages'][0])
        self.assertIn('data-field="Contains"',preview['pages'][0])
        self.assertIn('data-field="Prop65"',preview['pages'][0])
        self.assertIn('Components.vinegar.Sodium_mg',preview['pages'][0])
        self.assertIn('Components.oil.Potassium_mg',preview['pages'][0])
        single=json.load(self.post('/api/preview',SAMPLE))
        self.assertEqual(single['pages'],[single['svg']])

    def test_readable_persistence_and_complete_download(self):
        row=reference_row();row['SKU']='READABLE-API-SAVE'
        saved=json.load(self.post('/api/products/save',{'row':row}))['product']
        reopened=next(item for item in ProductStore(self.temp.name).list() if item['SKU']==row['SKU'])
        self.assertEqual(reopened,saved)
        self.assertEqual(reopened['ComboPrintMode'],'readable')
        self.assertEqual(json.loads(reopened['Components'])[0]['Sodium_mg'],862)
        edited=dict(reopened,DataNote='Internal note retained after layout update')
        updated=json.load(self.post('/api/products/save',{'row':edited,'id':saved['_savedId'],'revision':saved['_savedRevision']}))['product']
        self.assertEqual(updated['_savedId'],saved['_savedId'])
        self.assertEqual(updated['_savedRevision'],saved['_savedRevision']+1)
        self.assertEqual(updated['Components'],saved['Components'])
        ticket=json.load(self.post('/api/prepare',{'format':'pdf','rows':[updated]}))
        self.assertIn('-100x100mm-',ticket['filename'])
        pages=PdfReader(BytesIO(urlopen(self.url+ticket['url']).read())).pages
        self.assertEqual(len(pages),1)
        for page in pages:
            self.assertAlmostEqual(float(page.mediabox.width),100*72/25.4,places=4)
            self.assertAlmostEqual(float(page.mediabox.height),100*72/25.4,places=4)
            self.assertEqual(len(page.images),0)
            self.assertNotIn(updated['DataNote'],page.extract_text())
        batch=json.load(self.post('/api/prepare',{'format':'pdf','rows':[updated,dict(SAMPLE,SKU='API-BATCH-SINGLE')]}))
        self.assertEqual(batch['filename'],'labels-batch.pdf')
        batch_pages=PdfReader(BytesIO(urlopen(self.url+batch['url']).read())).pages
        self.assertEqual(len(batch_pages),2)


if __name__=='__main__':unittest.main()
