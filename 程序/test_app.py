import unittest
import tempfile
import csv
import json
from copy import deepcopy
from io import BytesIO,StringIO
from pathlib import Path
from threading import Thread
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from urllib.parse import unquote
from http.server import ThreadingHTTPServer
from datetime import datetime
from unittest.mock import patch
from pypdf import PdfReader
from schema import SAMPLE,FIELDS,normalize,InputError,dv_text,PROP65_ASPECT,PLACEMENT_DEFAULTS
from label import layout,pdf_bytes,svg_text,SIZE
from excel_io import import_products,export_products
from app import Handler,TOKEN,pdf_filename

class FilenameTests(unittest.TestCase):
    def test_single_filename_and_export_date(self):
        with patch('app.datetime') as clock:
            clock.now.return_value=datetime(2026,10,7,23,59)
            row=dict(SAMPLE,SKU='6977999786151')
            self.assertEqual(pdf_filename([row]),'桂圆抱莲子 60g-6977999786151-100x100mm-20261007.pdf')
            clock.now.return_value=datetime(2026,10,8,0,0)
            self.assertTrue(pdf_filename([row]).endswith('-20261008.pdf'))
    def test_custom_dimensions_and_missing_chinese_name(self):
        row=dict(SAMPLE,ChineseName='',LabelWidth_mm=120.5,LabelHeight_mm=80)
        row.update({k:'' for k in PLACEMENT_DEFAULTS})
        filename=pdf_filename([row])
        self.assertTrue(filename.startswith('Longan Embracing Lotus Seeds 60g-LY001-120.5x80mm-'))
    def test_unsafe_and_long_filename(self):
        row=dict(SAMPLE,ChineseName='桂圆/莲子:"?*<>|\\\r\n',SKU='ABC/123')
        filename=pdf_filename([row])
        self.assertTrue(filename.startswith('桂圆_莲子'))
        self.assertIn('-ABC_123-',filename)
        self.assertFalse(any(char in filename for char in '<>:"/\\|?*\r\n'))
        filename=pdf_filename([dict(SAMPLE,ChineseName='桂圆抱莲子'*100)])
        self.assertLessEqual(len(filename.encode('utf-8')),240)
        self.assertTrue(filename.endswith('.pdf'))
    def test_batch_filename_unchanged(self):
        self.assertEqual(pdf_filename([SAMPLE,dict(SAMPLE,SKU='LY002')]),'labels-batch.pdf')

class CoreTests(unittest.TestCase):
    def setUp(self): self.row=deepcopy(SAMPLE)
    def test_nutrition_text_clear_of_dividers(self):
        from label import font_for, MM
        from reportlab.pdfbase import pdfmetrics
        ops=layout(self.row)[0].ops
        panel=next(op for op in ops if op[0]=='rect')
        lines=[op for op in ops if op[0]=='line']
        for op in ops:
            if op[0]!='text' or op[1]<56*MM or not 107<=op[2]<=250:
                continue
            _,x,y,text,size,bold,*rest=op
            ascent,descent=pdfmetrics.getAscentDescent(font_for(text,bold),size)
            for line in lines:
                _,_,ly,_,_,thickness=line
                gap=(y-ascent)-(ly+thickness/2) if ly<y else (ly-thickness/2)-(y-descent)
                self.assertGreaterEqual(gap,1.0,f'{text!r} too close to divider at {ly}')
        foot=[op for op in ops if op[0]=='text' and op[1]>56*MM and op[-1]=='NutritionFootnote']
        self.assertGreater(panel[2]+panel[4]-max(op[2]+op[4]*.25 for op in foot),3)
    def test_custom_sizes_and_styles(self):
        self.row.update(LabelWidth_mm=80,LabelHeight_mm=80,TextStyles=json.dumps({'ProductName':{'font':'serif','size':18,'bold':False,'mode':'single'},'Ingredients':{'font':'mono','size':10,'mode':'multi'},'TotalFat_g':{'font':'chinese','size':12,'bold':True,'mode':'multi'}}))
        for key in PLACEMENT_DEFAULTS:self.row[key]=''
        result=normalize(self.row)
        self.assertEqual(result['Prop65Y_mm'],56)
        saved=import_products(export_products([self.row]))[0]
        self.assertEqual(json.loads(saved['TextStyles'])['ProductName']['font'],'serif')
        page=PdfReader(BytesIO(pdf_bytes([self.row]))).pages[0]
        self.assertAlmostEqual(float(page.mediabox.width),80*72/25.4,places=4)
        svg,warnings=svg_text(self.row)
        self.assertIn('data-field="Ingredients"',svg)
        self.assertIn('Times New Roman',svg)
        self.assertIn('Courier New',svg)
        title=[o for o in layout(self.row)[0].ops if o[0]=='text' and o[-1]=='ProductName']
        self.assertEqual(len(set(o[2] for o in title)),1)
        self.assertTrue(all(not o[5] for o in title))
        self.row.update(LabelWidth_mm=120,LabelHeight_mm=80)
        page=PdfReader(BytesIO(pdf_bytes([self.row]))).pages[0]
        self.assertAlmostEqual(float(page.mediabox.width),120*72/25.4,places=4)
        self.assertAlmostEqual(float(page.mediabox.height),80*72/25.4,places=4)
        mixed=PdfReader(BytesIO(pdf_bytes([SAMPLE,dict(self.row,SKU='CUSTOM')]))).pages
        self.assertNotEqual(mixed[0].mediabox.width,mixed[1].mediabox.width)
    def test_invalid_design_settings(self):
        for change in ({'LabelWidth_mm':0},{'LabelHeight_mm':'nan'},{'TextStyles':'{"Ingredients":{"font":"unknown"}}'},{'TextStyles':'{"ProductName":{"size":100}}'},{'TextStyles':'{"Ingredients":{"bold":"yes"}}'}):
            with self.assertRaises(InputError):normalize(dict(SAMPLE,**change))
    def test_dimensions_and_unicode(self):
        p=PdfReader(BytesIO(pdf_bytes([self.row]))).pages[0]
        self.assertAlmostEqual(float(p.mediabox.width),100*72/25.4,places=4)
        self.assertAlmostEqual(float(p.mediabox.height),100*72/25.4,places=4)
        text=p.extract_text();self.assertIn('桂圓抱蓮子',text);self.assertIn('236',text)
        self.assertNotIn('桂圆抱莲子',text)
        self.assertNotIn('LAYOUT SAMPLE',text)
    def test_embedded_fonts_and_chinese_bold_override(self):
        bold=dict(SAMPLE,Ingredients='桂圆 and lotus seeds')
        regular=dict(bold,SKU='REGULAR',TextStyles='{"ChineseName":{"bold":false}}')
        pages=PdfReader(BytesIO(pdf_bytes([bold,regular]))).pages
        chinese_fonts=[]
        for page in pages:
            title_fonts=[]
            def inspect_text(text,cm,tm,font,size):
                if '桂圓抱蓮子' in text:title_fonts.append(str(font['/BaseFont']))
            page.extract_text(visitor_text=inspect_text)
            chinese_fonts.append(title_fonts)
            for font in page['/Resources']['/Font'].values():
                descriptor=font.get_object()['/FontDescriptor'].get_object()
                self.assertIn('/FontFile2',descriptor)
            self.assertIn('Nutrition Facts',page.extract_text())
            self.assertEqual(len(page.images),1)
            self.assertGreaterEqual(page.images[0].image.width,1900)
        self.assertTrue(any('NotoSansSC-Bold' in name for name in chinese_fonts[0]))
        self.assertTrue(any('NotoSansSC-Regular' in name for name in chinese_fonts[1]))
    def test_vector_export_and_300dpi_small_text(self):
        page=PdfReader(BytesIO(pdf_bytes([SAMPLE]))).pages[0]
        operators={operator for args,operator in page.get_contents().operations}
        self.assertIn(b'Tj',operators)
        self.assertIn(b'l',operators)
        self.assertIn(b're',operators)
        for dimension in (100,80):
            row=dict(SAMPLE,LabelWidth_mm=dimension,LabelHeight_mm=dimension)
            row.update({key:'' for key in PLACEMENT_DEFAULTS})
            drawing,warnings=layout(row)
            foot=[op[4] for op in drawing.ops if op[0]=='text' and op[-1]=='NutritionFootnote']
            self.assertGreaterEqual(min(foot),5)
            self.assertTrue(all(op[-1]>=72/300 for op in drawing.ops if op[0]=='line'))
        _,warnings=layout(dict(SAMPLE,TextStyles='{"NutritionFootnote":{"size":3}}'))
        self.assertTrue(any('300 dpi' in warning and '3.00' in warning for warning in warnings))
    def test_preview_and_pdf_share_all_font_families(self):
        for family,font_name in [('sans','LiberationSans'),('serif','LiberationSerif'),('mono','LiberationMono')]:
            row=dict(SAMPLE,TextStyles=json.dumps({'ProductName':{'font':family},'Ingredients':{'font':family},'ChineseName':{'font':'chinese'}}))
            page=PdfReader(BytesIO(pdf_bytes([row]))).pages[0]
            names=[str(font.get_object()['/BaseFont']) for font in page['/Resources']['/Font'].values()]
            self.assertTrue(any(font_name+'-Bold' in name for name in names))
            self.assertTrue(any(font_name in name and '-Bold' not in name for name in names))
            svg,_=svg_text(row)
            self.assertIn({'sans':'LabelSans','serif':'LabelSerif','mono':'LabelMono'}[family],svg)
    def test_legacy_test_flag_and_notes_never_print(self):
        self.row.update(IsDemo='YES',DataNote='PRIVATE DATA SOURCE NOTE')
        svg,warnings=svg_text(self.row)
        text=PdfReader(BytesIO(pdf_bytes([self.row]))).pages[0].extract_text()
        for output in (svg,text):
            self.assertNotIn('LAYOUT SAMPLE',output)
            self.assertNotIn(self.row['DataNote'],output)
        self.assertFalse(any('IsDemo' in warning for warning in warnings))
    def test_bilingual_headers_and_csv_roundtrip(self):
        from openpyxl import load_workbook
        from excel_io import EXPORT_FIELDS,export_header
        wb=load_workbook(BytesIO(export_products([self.row])))
        headers=[cell.value for cell in wb['Products'][1]]
        self.assertEqual(headers,[export_header(k) for k in EXPORT_FIELDS])
        self.assertTrue(all('/' in value for value in headers))
        self.assertNotIn('IsDemo',[value.split('/')[0].strip() for value in headers])
        stream=StringIO();writer=csv.writer(stream);writer.writerow(headers)
        writer.writerow([self.row.get(k,'') for k in EXPORT_FIELDS])
        row=import_products(stream.getvalue().encode('utf-8'),'csv')[0]
        self.assertEqual(row['DataNote'],self.row['DataNote'])
        self.assertEqual(row['Calories'],self.row['Calories'])
        writer.writerow([])
        stream=StringIO();writer=csv.writer(stream);writer.writerow(headers+['SKU / 重复编号'])
        writer.writerow([self.row.get(k,'') for k in EXPORT_FIELDS]+['LY001'])
        with self.assertRaisesRegex(InputError,'重复'):import_products(stream.getvalue().encode(),'csv')
    def test_xlsx_roundtrip(self):
        rows=import_products(export_products([self.row]));self.assertEqual(rows[0]['SKU'],'LY001')
        self.assertEqual(rows[0]['TotalFat_g'],6.2);self.assertEqual(rows[0]['ChineseName'],'桂圆抱莲子')
        self.assertEqual(rows[0]['AddedSugars_g_DV'],'')
    def test_delivered_xlsx(self):
        path=Path(__file__).parent/'longan-example.xlsx'
        if not path.exists(): self.skipTest('Example workbook not present')
        self.assertEqual(import_products(path.read_bytes())[0]['ChineseName'],'桂圆抱莲子')
    def test_optional_allergen_reflow(self):
        base,_=svg_text(self.row)
        self.row.update(AllergenEnabled='',Contains='Tree Nuts',MayContain='Milk',AllergenCustomText='Prepared on shared equipment.')
        shown,_=svg_text(self.row)
        texts=''.join(op[3] for op in layout(self.row)[0].ops if op[0]=='text')
        self.assertIn('Contains:',texts);self.assertIn('May contain:',texts)
        def manufacturer_y(row):
            ops=layout(row)[0].ops
            return next(op[2] for op in ops if op[0]=='text' and op[3]=='Manufactured')
        after=manufacturer_y(self.row)
        self.row['AllergenEnabled']='NO';hidden,_=svg_text(self.row)
        self.assertNotIn('Contains:',hidden);self.assertEqual(base,hidden)
        self.assertGreater(after,manufacturer_y(self.row))
    def test_chinese_and_prop_switches(self):
        self.row.update(ChineseNameEnabled='NO',Prop65='YES',Prop65Text='OLD TEXT IGNORED')
        page=PdfReader(BytesIO(pdf_bytes([self.row]))).pages[0]
        self.assertNotIn('桂圓抱蓮子',page.extract_text())
        self.assertNotIn('OLD TEXT IGNORED',page.extract_text())
        self.assertEqual(len(page.images),1)
        self.row['Prop65']='NO'
        self.assertEqual(len(PdfReader(BytesIO(pdf_bytes([self.row]))).pages[0].images),0)
    def test_prop65_defaults_and_roundtrip(self):
        self.row.pop('Prop65');[self.row.pop(k) for k in PLACEMENT_DEFAULTS]
        r=normalize(self.row);self.assertEqual(r['Prop65'],'YES')
        self.assertEqual(r['Prop65Width_mm'],40)
        r.update(Prop65X_mm=8.5,Prop65Y_mm=72.5,Prop65Width_mm=35.5)
        saved=import_products(export_products([r]))[0]
        self.assertEqual(saved['Prop65X_mm'],8.5);self.assertEqual(saved['Prop65Width_mm'],35.5)
        svg,_=svg_text(r);self.assertIn('prop65-image',svg)
        image=next(op for op in layout(r)[0].ops if op[0]=='image')
        self.assertAlmostEqual(image[1],8.5*72/25.4)
        self.assertAlmostEqual(image[4]/image[3],PROP65_ASPECT)
        self.assertNotIn('prop65-resize',pdf_bytes([r]).decode('latin1'))
    def test_prop65_boundary_and_overlap(self):
        for change in [{'Prop65Width_mm':0},{'Prop65X_mm':80},{'Prop65Y_mm':90},{'Prop65Width_mm':'nan'}]:
            with self.assertRaises(InputError): layout(dict(SAMPLE,**change))
        _,warnings=layout(dict(SAMPLE,Prop65X_mm=57,Prop65Y_mm=20,Prop65Width_mm=35))
        self.assertTrue(any('重叠' in warning for warning in warnings))
        _,warnings=layout(SAMPLE)
        self.assertFalse(any('重叠' in warning for warning in warnings))
    def test_zero_and_missing(self):
        self.assertEqual(normalize(self.row)['TransFat_g'],0)
        self.assertEqual(normalize(dict(self.row,Sodium_mg=''))['Sodium_mg'],0)
        for value in [-1,'nan','1mg',True]:
            self.row['Sodium_mg']=value
            with self.assertRaises(InputError): normalize(self.row)
    def test_dv_and_override(self):
        r=normalize(self.row);self.assertEqual(dv_text(r,'TotalFat_g'),'8%')
        r['TotalFat_g_DV']=0;self.assertEqual(dv_text(r,'TotalFat_g'),'0%')
        self.assertEqual(dv_text(r,'TotalSugars_g'),'')
        self.assertEqual(dv_text(r,'Protein_g'),'')
    def test_long_text_blocks(self):
        self.row['Ingredients']='LONG INGREDIENT '+('product '*500)
        with self.assertRaisesRegex(InputError,'过长'): pdf_bytes([self.row])
    def test_csv_header_duplicate(self):
        def encoded(headers):
            s=StringIO();w=csv.writer(s);w.writerow(headers);w.writerow([SAMPLE.get(k,'') for k in headers]);return s.getvalue().encode()
        self.assertEqual(import_products(encoded(FIELDS),'csv')[0]['SKU'],'LY001')
        with self.assertRaises(InputError): import_products(encoded(FIELDS+['SKU']),'csv')
        with self.assertRaises(InputError): import_products(encoded(['SKU','ProductName']),'csv')
    def test_batch_success_and_atomic_failure(self):
        second=deepcopy(self.row);second['SKU']='LY002'
        self.assertEqual(len(PdfReader(BytesIO(pdf_bytes([self.row,second]))).pages),2)
        second['Calories']=-1
        with self.assertRaisesRegex(InputError,'LY002'): pdf_bytes([self.row,second])
        with self.assertRaisesRegex(InputError,'重复'): pdf_bytes([self.row,self.row])

class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from workspace_paths import archive_generated
        cls.archive_temp=tempfile.TemporaryDirectory()
        cls.workspace_patch=patch('app.WORKSPACE_ROOT',Path(cls.archive_temp.name).resolve());cls.workspace_patch.start()
        cls.archive_patch=patch('app.archive_generated',side_effect=lambda data,filename,**kw:archive_generated(data,filename,root=cls.archive_temp.name,**kw))
        cls.archive_patch.start()
        cls.server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        cls.thread=Thread(target=cls.server.serve_forever,daemon=True);cls.thread.start()
        cls.url=f'http://127.0.0.1:{cls.server.server_port}'
    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown();cls.server.server_close();cls.thread.join()
        cls.archive_patch.stop();cls.workspace_patch.stop();cls.archive_temp.cleanup()
    def post(self,path,data,token=TOKEN):
        return urlopen(Request(self.url+path,data=data,headers={'X-Local-Token':token,'Content-Type':'application/json'}))
    def test_workspace_status_and_generated_file_archives(self):
        status=json.load(urlopen(self.url+'/api/status'))
        self.assertEqual(status['software'],'KCG食品英文标签生成器')
        self.assertTrue(Path(status['workspaceRoot']).is_absolute())
        self.assertGreater(status['pid'],0)
        for kind,folder in [('pdf','PDF'),('excel','Excel')]:
            ticket=json.load(self.post('/api/prepare',json.dumps({'format':kind,'rows':[SAMPLE]}).encode()))
            target=Path(ticket['savedTo'])
            self.assertEqual(target.parent,Path(self.archive_temp.name).resolve()/'导出文件'/folder)
            self.assertEqual(target.read_bytes(),urlopen(self.url+ticket['url']).read())
        template=urlopen(self.url+'/api/import-template').read()
        self.assertTrue(any(p.read_bytes()==template for p in (Path(self.archive_temp.name)/'模板与示例').glob('*.xlsx')))
    def test_successful_import_keeps_original_bytes_and_bilingual_filename(self):
        from urllib.parse import quote
        original=export_products([SAMPLE]);filename='桂圆资料.xlsx'
        response=urlopen(Request(self.url+'/api/import/xlsx',data=original,headers={'X-Local-Token':TOKEN,'X-Import-FileName':quote(filename)}))
        self.assertEqual(json.load(response)['products'][0]['SKU'],SAMPLE['SKU'])
        self.assertEqual((Path(self.archive_temp.name)/'导入资料'/filename).read_bytes(),original)
    def test_dynamic_import_template_without_product_library(self):
        from openpyxl import load_workbook
        from excel_io import template_fields,export_header
        with patch('app.STORE') as store:
            response=urlopen(self.url+'/api/import-template')
            self.assertEqual(response.headers['Content-Type'],'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
            self.assertIn('products-import-template.xlsx',response.headers['Content-Disposition'])
            self.assertEqual(response.headers['Cache-Control'],'no-store')
            workbook=load_workbook(BytesIO(response.read()))
            self.assertEqual([cell.value.split('/',1)[0].strip() for cell in workbook['Products'][1]],template_fields())
            self.assertTrue(all('/' in cell.value and cell.value.split('/',1)[1].strip() for cell in workbook['Products'][1]))
            self.assertTrue(all(cell.font.color.rgb[-6:]=='C62828' for cell in workbook['Products'][2]))
            store.list.assert_not_called()
    def test_editor_and_template_expose_the_same_choices(self):
        from openpyxl import load_workbook
        schema=json.load(urlopen(self.url+'/api/schema'))
        workbook=load_workbook(BytesIO(urlopen(self.url+'/api/import-template').read()))
        for sheet_name in ('Products','Components'):
            sheet=workbook[sheet_name]
            for cell in sheet[1]:
                key=cell.value.split('/',1)[0].strip()
                if key not in schema['editorChoices']:continue
                dropdowns=[item for item in sheet.data_validations.dataValidation
                           if f'{cell.column_letter}4' in item]
                self.assertEqual(len(dropdowns),1,(sheet_name,key))
                options=[value+' / '+label if value else label
                         for value,label in schema['editorChoices'][key]]
                self.assertEqual(dropdowns[0].formula1,'"'+','.join(options)+'"')
    def test_browser_font_assets(self):
        from label import FONT_FILES
        for filename in FONT_FILES.values():
            response=urlopen(self.url+'/assets/'+filename)
            self.assertEqual(response.headers['Content-Type'],'font/ttf')
            self.assertEqual(response.read(4),b'\x00\x01\x00\x00')
            response.read()
        css=urlopen(self.url+'/assets/fonts.css').read().decode()
        self.assertTrue(all(filename in css for filename in FONT_FILES.values()))
    def test_preview_and_pdf(self):
        preview=json.load(self.post('/api/preview',json.dumps(SAMPLE).encode()))
        self.assertIn('<svg',preview['svg'])
        pdf=self.post('/api/pdf',json.dumps([SAMPLE]).encode()).read()
        self.assertTrue(pdf.startswith(b'%PDF-'))
    def test_import_and_export(self):
        excel=self.post('/api/excel',json.dumps([SAMPLE]).encode()).read()
        result=json.load(self.post('/api/import/xlsx',excel))
        self.assertEqual(result['products'][0]['SKU'],'LY001')
    def test_bad_data_and_auth(self):
        with self.assertRaises(HTTPError) as e: self.post('/api/preview',b'{}')
        self.assertEqual(e.exception.code,400)
        with self.assertRaises(HTTPError) as e: self.post('/api/preview',b'{}','bad-token')
        self.assertEqual(e.exception.code,403)
    def test_saved_library_api(self):
        import tempfile
        from unittest.mock import patch
        from product_store import ProductStore
        with tempfile.TemporaryDirectory() as directory,patch('app.STORE',ProductStore(directory)):
            result=json.load(self.post('/api/products/save',json.dumps({'row':SAMPLE}).encode()))
            saved=result['product']
            self.assertIn('_savedId',saved)
            library=json.load(urlopen(self.url+'/api/products'))['products']
            self.assertEqual(library,[saved])
            with self.assertRaises(HTTPError) as error:self.post('/api/products/save',json.dumps({'row':SAMPLE}).encode(),'bad')
            self.assertEqual(error.exception.code,403)
    def test_custom_print_download(self):
        row=dict(SAMPLE,LabelWidth_mm=80,LabelHeight_mm=80,TextStyles='{"ProductName":{"font":"serif","size":16,"mode":"single"}}')
        row.update({k:'' for k in PLACEMENT_DEFAULTS})
        ticket=json.load(self.post('/api/prepare',json.dumps({'format':'pdf','rows':[row]}).encode()))
        self.assertEqual(ticket['filename'],pdf_filename([row]))
        self.assertIn('-80x80mm-',ticket['filename'])
        p=PdfReader(BytesIO(urlopen(self.url+ticket['url']).read())).pages[0]
        self.assertAlmostEqual(float(p.mediabox.height),80*72/25.4,places=4)
    def test_native_download(self):
        ticket=json.load(self.post('/api/prepare',json.dumps({'format':'pdf','rows':[SAMPLE]}).encode()))
        response=urlopen(self.url+ticket['url'])
        disposition=response.headers['Content-Disposition']
        self.assertIn('attachment; filename="label.pdf";',disposition)
        self.assertEqual(unquote(disposition.split("filename*=UTF-8''",1)[1]),ticket['filename'])
        self.assertTrue(response.read().startswith(b'%PDF-'))
        with self.assertRaises(HTTPError): urlopen(self.url+ticket['url'])
    def test_single_and_batch_download_names(self):
        response=self.post('/api/pdf',json.dumps([SAMPLE]).encode())
        self.assertEqual(unquote(response.headers['Content-Disposition'].split("filename*=UTF-8''",1)[1]),pdf_filename([SAMPLE]))
        response.read()
        rows=[SAMPLE,dict(SAMPLE,SKU='LY002')]
        ticket=json.load(self.post('/api/prepare',json.dumps({'format':'pdf','rows':rows}).encode()))
        self.assertEqual(ticket['filename'],'labels-batch.pdf')
        response=urlopen(self.url+ticket['url'])
        self.assertEqual(response.headers['Content-Disposition'],'attachment; filename="labels-batch.pdf"')
        self.assertEqual(len(PdfReader(BytesIO(response.read())).pages),2)

if __name__=='__main__': unittest.main()
