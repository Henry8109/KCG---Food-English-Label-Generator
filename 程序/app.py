"""Loopback-only local application. No upload to external services."""
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlsplit,quote,unquote,parse_qs
from datetime import datetime
import argparse
import json
import re
import secrets
import os
import webbrowser
import time
from threading import Lock,Event,Thread
from schema import FIELDS,NUTRIENTS,FLAGS,ALLERGENS,SAMPLE,InputError,PLACEMENT_DEFAULTS,PROP65_ASPECT,normalize,fmt
from excel_io import import_products,export_products,export_import_template,diff_import_products
from label import svg_pages,pdf_bytes,FONT_FILES
from nutrition_conversion import convert_nutrition
from schema import ACTIVE_NUTRIENTS,HIDDEN_FIELDS,EDITOR_CHOICES
from product_store import STORE
from workspace_paths import WORKSPACE_ROOT,archive_generated
from workspace_state import WorkspaceState
from backup_service import BackupService
from storage_usage import workspace_usage
from workspace_services import archive_work_state,migrate_legacy_state,open_workspace_path
from workspace_recovery import recovery_snapshot,restore_product,restore_workspace
from ocr_service import ocr_status,extract_packaging_fields,recognize_region,parse_pasted_text

ROOT=Path(__file__).parent
TOKEN=secrets.token_urlsafe(24)
MAX_BODY=30*1024*1024
DOWNLOADS={}
DOWNLOAD_LOCK=Lock()
_BACKUPS={}
_BACKUP_LOCK=Lock()

def backup_service():
    key=(str(Path(WORKSPACE_ROOT).resolve()),str(STORE.directory.resolve()))
    with _BACKUP_LOCK:
        if key not in _BACKUPS:_BACKUPS[key]=BackupService(WORKSPACE_ROOT,STORE.directory)
        return _BACKUPS[key]

def workspace_status(refresh=False):
    return {'workspaceRoot':str(WORKSPACE_ROOT),'usage':workspace_usage(WORKSPACE_ROOT,refresh=refresh),'backup':backup_service().status()}

def start_backup_monitor():
    # Establish the library normally, then copy it without modifying products.
    STORE.list();backup_service().ensure_backup(reason='startup')
    stop=Event()
    def monitor():
        while not stop.wait(600):backup_service().ensure_backup(reason='periodic')
    worker=Thread(target=monitor,daemon=True,name='KCG-automatic-backup');worker.start()
    return stop

def filename_part(value,fallback,max_bytes=120):
    text=re.sub(r'[<>:"/\\|?*\x00-\x1f\x7f]','_',str(value)).strip().rstrip('.')
    return text.encode('utf-8')[:max_bytes].decode('utf-8','ignore').rstrip(' .') or fallback

def pdf_filename(rows):
    if len(rows)!=1: return 'labels-batch.pdf'
    row=normalize(rows[0])
    sku=filename_part(row['SKU'],'product',80)
    weight=filename_part(row['NetWeight'],'0g',30)
    size=f"{fmt(row['LabelWidth_mm'])}x{fmt(row['LabelHeight_mm'])}mm"
    suffix=f" {weight}-{sku}-{size}-{datetime.now().strftime('%Y%m%d')}.pdf"
    name=filename_part(row['ChineseName'] or row['ProductName'],'label',240-len(suffix.encode('utf-8')))
    return name+suffix

def download_disposition(filename):
    # Extended UTF-8 names keep Chinese intact without Latin-1 HTTP header errors.
    if filename.isascii(): return f'attachment; filename="{filename}"'
    return "attachment; filename=\"label.pdf\"; filename*=UTF-8''"+quote(filename,safe='')

class Handler(BaseHTTPRequestHandler):
    def send(self,data,kind='application/json',status=200,filename=None):
        if isinstance(data,dict): data=json.dumps(data,ensure_ascii=False).encode()
        if isinstance(data,str): data=data.encode()
        self.send_response(status);self.send_header('Content-Type',kind)
        self.send_header('Content-Length',str(len(data)))
        self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' blob: data:; font-src 'self'; frame-src 'self' blob:")
        if filename: self.send_header('Content-Disposition',download_disposition(filename))
        self.end_headers();self.wfile.write(data)

    def do_GET(self):
        host=self.headers.get('Host','').split(':')[0]
        if host not in ('localhost','127.0.0.1'): return self.send({'error':'Invalid host'},status=403)
        path=urlsplit(self.path).path
        if path=='/api/workspace':
            return self.send(workspace_status(refresh=urlsplit(self.path).query=='refresh=1'))
        if path=='/api/workspace/state':
            try:return self.send(WorkspaceState(WORKSPACE_ROOT).get())
            except InputError as exc:return self.send({'error':str(exc)},status=500)
        if path=='/api/workspace/backups':
            return self.send({'backups':backup_service().list_backups(),'retentionDays':30})
        if path=='/api/workspace/backup-detail':
            try:
                backup_id=parse_qs(urlsplit(self.path).query).get('id',[''])[0]
                return self.send(recovery_snapshot(backup_service(),STORE,backup_id))
            except (InputError,ValueError) as exc:return self.send({'error':str(exc)},status=400)
        if path=='/api/status':
            return self.send({'software':'KCG食品英文标签生成器','workspaceRoot':str(WORKSPACE_ROOT),'dataDir':str(STORE.directory),'pid':os.getpid()})
        if path=='/api/ocr/status':
            return self.send(ocr_status())
        if path=='/api/import-template':
            try:
                content=export_import_template()
                archive_generated(content,'products-import-template.xlsx',template=True)
                return self.send(content,'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',filename='products-import-template.xlsx')
            except OSError:
                return self.send({'error':'无法保存导入模板，请检查桌面专属文件夹是否可写'},status=500)
        if path=='/api/products/trash':return self.send({'products':STORE.list(trash=True)})
        if path=='/api/products':
            try:return self.send({'products':STORE.list()})
            except Exception:
                return self.send({'error':'无法读取已保存产品，请检查本地资料目录'},status=500)
        if path.startswith('/download/'):
            key=path.rsplit('/',1)[1]
            with DOWNLOAD_LOCK: item=DOWNLOADS.pop(key,None)
            if item is None or time.time()-item[0]>600:
                return self.send({'error':'下载已过期，请重新导出'},status=404)
            _,data,kind,filename=item
            return self.send(data,kind,filename=filename)
        if path=='/api/schema':
            return self.send({'fields':[k for k in FIELDS if k not in HIDDEN_FIELDS],'nutrients':ACTIVE_NUTRIENTS,'flags':FLAGS,'editorChoices':EDITOR_CHOICES,'allergens':ALLERGENS,'sample':SAMPLE,'token':TOKEN,'placementDefaults':PLACEMENT_DEFAULTS,'prop65Aspect':PROP65_ASPECT})
        files={'/':('index.html','text/html; charset=utf-8'),'/app.js':('app.js','text/javascript; charset=utf-8'),
               '/style.css':('style.css','text/css; charset=utf-8'),
               '/assets/fonts.css':('assets/fonts.css','text/css; charset=utf-8'),
               '/assets/prop65-warning.png':('assets/prop65-warning.png','image/png'),
               '/assets/kcg-logo.png':('assets/kcg-logo.png','image/png'),
               '/placement.css':('placement.css','text/css; charset=utf-8'),
               }
        files.update({'/assets/'+name:('assets/'+name,'font/ttf') for name in FONT_FILES.values()})
        if path in files:
            name,kind=files[path];return self.send((ROOT/name).read_bytes(),kind)
        return self.send({'error':'Not found'},status=404)

    def do_POST(self):
        if self.headers.get('X-Local-Token')!=TOKEN: return self.send({'error':'请刷新本地软件页面后再试'},status=403)
        try:
            length=int(self.headers.get('Content-Length','0'))
            if not 0<length<=MAX_BODY: raise InputError('文件为空或超过 20 MB')
            data=self.rfile.read(length);path=urlsplit(self.path).path
            if path in ('/api/import/xlsx','/api/import/csv'):
                kind=path.rsplit('/',1)[1];products=import_products(data,kind)
                name=filename_part(unquote(self.headers.get('X-Import-FileName','')),'products-imported.'+kind,180)
                if not name.lower().endswith('.'+kind):name+='.'+kind
                archive_generated(data,name,imported=True)
                return self.send({'products':products})
            if path in ('/api/import/preview','/api/import/preview/xlsx','/api/import/preview/csv'):
                query_kind=parse_qs(urlsplit(self.path).query).get('kind',[''])[0].lower()
                raw_name=unquote(self.headers.get('X-Import-FileName',''))
                if path.endswith('/csv') or query_kind=='csv' or (not query_kind and raw_name.lower().endswith('.csv')):
                    kind='csv'
                else:
                    kind='xlsx'
                products=import_products(data,kind)
                return self.send(diff_import_products(products,STORE.list()))
            obj=json.loads(data)
            if path.startswith('/api/workspace/'):
                if not isinstance(obj,dict):raise InputError('软件资料请求格式不正确')
                if path=='/api/workspace/state':
                    if 'revision' not in obj:raise InputError('缺少工作状态版本，请刷新后再保存')
                    try:return self.send(WorkspaceState(WORKSPACE_ROOT).update(obj.get('patch'),obj['revision']))
                    except InputError as exc:
                        if '其他窗口更新' not in str(exc):raise
                        saved=archive_work_state(WORKSPACE_ROOT,obj,'冲突草稿')
                        return self.send({'error':str(exc),'conflict':True,'savedConflictTo':str(saved)},status=409)
                if path=='/api/workspace/migrate':
                    result=migrate_legacy_state(WORKSPACE_ROOT,STORE,obj.get('legacy'))
                    backup_service().ensure_backup(reason='browser-migration')
                    return self.send(result)
                if path=='/api/workspace/backup':
                    return self.send({'backup':backup_service().ensure_backup(force=True,reason='manual')})
                if path=='/api/workspace/restore-product':
                    if 'revision' not in obj:raise InputError('缺少当前产品版本，请重新打开恢复列表')
                    return self.send(restore_product(backup_service(),STORE,obj.get('id'),obj.get('productId'),obj['revision']))
                if path=='/api/workspace/restore-draft':
                    if 'revision' not in obj:raise InputError('缺少工作资料版本，请重新打开恢复列表')
                    return self.send(restore_workspace(WORKSPACE_ROOT,backup_service(),STORE,obj.get('id'),obj['revision']))
                if path=='/api/workspace/open':
                    open_workspace_path(WORKSPACE_ROOT);return self.send({'message':'软件专属文件夹已打开'})
                if path in ('/api/workspace/open-export','/api/workspace/reveal-export'):
                    if not isinstance(obj.get('path'),str):raise InputError('缺少导出文件路径')
                    reveal=path.endswith('/reveal-export')
                    open_workspace_path(WORKSPACE_ROOT,obj['path'],reveal=reveal)
                    return self.send({'message':'文件所在文件夹已打开' if reveal else '文件已从桌面专属目录打开'})
                if path=='/api/workspace/export-template':
                    saved=archive_generated(export_import_template(),'products-import-template.xlsx',template=True)
                    return self.send({'filename':saved.name,'savedTo':str(saved)})
                return self.send({'error':'Not found'},status=404)
            if path in ('/api/products/delete','/api/products/restore'):
                if not isinstance(obj,dict) or not obj.get('id'):raise InputError('缺少产品编号')
                backup_service().ensure_backup(reason='before-delete-or-restore')
                product=STORE.set_deleted(obj['id'],obj.get('revision'),path.endswith('/delete'))
                return self.send({'product':product,'backup':backup_service().ensure_backup(reason='after-delete-or-restore')})
            if path=='/api/convert-nutrition':return self.send(convert_nutrition(obj))
            if path=='/api/ocr/extract':
                if not isinstance(obj,dict):raise InputError('OCR 请求格式不正确')
                return self.send(extract_packaging_fields(obj.get('images'),existing_products=STORE.list()))
            if path=='/api/ocr/region':
                if not isinstance(obj,dict):raise InputError('区域重识请求格式不正确')
                return self.send(recognize_region(
                    obj.get('dataUrl'),
                    crop=obj.get('crop'),
                    rotation=obj.get('rotation',0),
                    target_section=obj.get('targetSection','all'),
                    existing_products=STORE.list(),
                ))
            if path=='/api/parse-text':
                if not isinstance(obj,dict):raise InputError('文本解析请求格式不正确')
                return self.send(parse_pasted_text(
                    obj.get('text'),
                    existing_products=STORE.list(),
                    target_section=obj.get('targetSection','all'),
                ))
            if path=='/api/products/save':
                if not isinstance(obj,dict):raise InputError('保存数据无效')
                backup_service().ensure_backup(reason='before-product-save')
                row_data=obj.get('row') if obj.get('row') is not None else obj.get('product')
                is_draft=bool(obj.get('draft'))
                saved=STORE.save(row_data,obj.get('id'),obj.get('revision'),draft=is_draft)
                msg='草稿已保存到本地资料库（补齐必填项并保存产品后可导出正式 PDF）' if is_draft else '产品已永久保存到本地资料库'
                return self.send({'product':saved,'message':msg,'backup':backup_service().ensure_backup(reason='after-product-save')})
            if path=='/api/preview':
                pages,warnings=svg_pages(obj)
                return self.send({'svg':pages[0],'pages':pages,'warnings':warnings})
            if path=='/api/prepare':
                rows=obj.get('rows',[]) if isinstance(obj,dict) else []
                if not isinstance(rows,list) or not rows or len(rows)>10000: raise InputError('产品数量无效')
                if obj.get('format')=='pdf':
                    if any(isinstance(r,dict) and r.get('RecordStatus')=='draft' for r in rows):
                        raise InputError('存在草稿状态产品，请先补齐必填项并点击「保存产品」转为正式版后再导出 PDF')
                    content=pdf_bytes(rows);kind='application/pdf';filename=pdf_filename(rows)
                elif obj.get('format')=='excel':
                    content=export_products(rows);kind='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet';filename='products-edited.xlsx'
                else: raise InputError('导出格式无效')
                saved=archive_generated(content,filename)
                key=secrets.token_urlsafe(24)
                with DOWNLOAD_LOCK:
                    now=time.time()
                    for expired in [k for k,v in DOWNLOADS.items() if now-v[0]>600]: del DOWNLOADS[expired]
                    if len(DOWNLOADS)>=20: DOWNLOADS.pop(next(iter(DOWNLOADS)))
                    DOWNLOADS[key]=(now,content,kind,filename)
                return self.send({'url':'/download/'+key,'filename':filename,'savedTo':str(saved)})
            if not isinstance(obj,list) or len(obj)>10000: raise InputError('请提交最多 10000 个产品')
            if path=='/api/pdf':
                if any(isinstance(r,dict) and r.get('RecordStatus')=='draft' for r in obj):
                    raise InputError('存在草稿状态产品，请先补齐必填项并点击「保存产品」转为正式版后再导出 PDF')
                content=pdf_bytes(obj);filename=pdf_filename(obj);archive_generated(content,filename)
                return self.send(content,'application/pdf',filename=filename)
            if path=='/api/excel':
                content=export_products(obj);archive_generated(content,'products-edited.xlsx')
                return self.send(content,'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',filename='products-edited.xlsx')
            return self.send({'error':'Not found'},status=404)
        except (InputError,ValueError,TypeError) as e: self.send({'error':str(e)},status=400)
        except OSError:
            self.send({'error':'无法保存文件到桌面专属文件夹，请检查该文件夹是否可写'},status=500)
        except Exception as e:
            print('Request error:',repr(e));self.send({'error':'处理失败，请检查数据或查看启动窗口'},status=500)

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--port',type=int,default=8765);parser.add_argument('--no-browser',action='store_true');args=parser.parse_args()
    try: server=ThreadingHTTPServer(('127.0.0.1',args.port),Handler)
    except OSError:
        print(f'端口 {args.port} 已占用，可尝试 python app.py --port 8766');return
    url=f'http://127.0.0.1:{server.server_port}'
    backup_stop=start_backup_monitor()
    print('KCG食品英文标签生成器：'+url+'\n关闭此窗口或按 Ctrl+C 退出。')
    if not args.no_browser: webbrowser.open(url)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally:backup_stop.set();server.server_close()

if __name__=='__main__': main()
