"""Workspace, backup and draft API checks against disposable directories."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
from threading import Thread
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request,urlopen
from http.server import ThreadingHTTPServer

import app
from product_store import ProductStore
from schema import SAMPLE
from workspace_paths import archive_generated


class WorkspaceApiTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name).resolve()
        self.store=ProductStore(self.root/'产品数据');self.saved=self.store.save(SAMPLE)
        self.patches=[patch('app.WORKSPACE_ROOT',self.root),patch('app.STORE',self.store),
                      patch('app.archive_generated',side_effect=lambda data,name,**kw:archive_generated(data,name,root=self.root,**kw))]
        for p in self.patches:p.start()
        self.server=ThreadingHTTPServer(('127.0.0.1',0),app.Handler)
        self.thread=Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
        self.url=f'http://127.0.0.1:{self.server.server_port}'

    def tearDown(self):
        self.server.shutdown();self.server.server_close();self.thread.join()
        for p in reversed(self.patches):p.stop()
        self.temp.cleanup()

    def get(self,path):return json.load(urlopen(self.url+path))
    def post(self,path,value):
        return json.load(urlopen(Request(self.url+path,data=json.dumps(value).encode(),headers={'X-Local-Token':app.TOKEN})))

    def test_draft_reload_without_formal_save_and_conflict_archive(self):
        initial=self.get('/api/workspace/state');self.assertFalse(initial['exists'])
        draft={'products':[{'SKU':'NEW','Ingredients':'','FutureField':'raw'}],'current':0}
        state=self.post('/api/workspace/state',{'revision':0,'patch':{'draft':draft,'preferences':{'workspaceWidths':{'wide':[.2,.3,.5]}}}})
        self.assertEqual(self.get('/api/workspace/state')['draft'],draft)
        self.assertEqual(self.store.list(),[self.saved])
        incoming={'revision':0,'patch':{'draft':{'products':[{'SKU':'SECOND'}],'current':0}}}
        with self.assertRaises(HTTPError) as caught:self.post('/api/workspace/state',incoming)
        self.assertEqual(caught.exception.code,409)
        error=json.load(caught.exception);self.assertTrue(error['conflict'])
        self.assertEqual(json.loads(Path(error['savedConflictTo']).read_text()),incoming)
        self.assertEqual(self.get('/api/workspace/state')['revision'],state['revision'])
        self.assertEqual(self.get('/api/workspace/state')['draft'],draft)

    def test_legacy_migration_and_manual_backup_keep_all_state(self):
        legacy={'draft':{'products':[dict(self.saved,Storage='Draft storage')],'current':0},
                'trash':[{'SKU':'UNSAVED-DELETED'}],'preferences':{'workspaceWidths':{'wide':[.2,.3,.5]}}}
        result=self.post('/api/workspace/migrate',{'legacy':legacy})
        self.assertEqual(result['state']['draft'],legacy['draft'])
        self.assertEqual(json.loads(Path(result['legacyArchive']).read_text()),legacy)
        status=self.get('/api/workspace');self.assertTrue(status['backup']['healthy'])
        self.assertGreaterEqual(status['backup']['count'],1)
        backup=self.post('/api/workspace/backup',{})['backup']
        self.assertTrue(backup['created']);self.assertTrue(backup['healthy'])
        snapshot=Path(backup['latestPath'])
        stored=json.loads((snapshot/'工作状态/session-state.json').read_text())
        self.assertEqual(stored['draft'],legacy['draft']);self.assertEqual(stored['trash'],legacy['trash'])
        self.assertEqual(ProductStore(snapshot).list(),[self.saved])
        self.assertEqual(self.store.list(),[self.saved])
        self.assertGreater(status['usage']['diskBytes'],0)

    def test_existing_desktop_draft_wins_conflicting_legacy_but_original_survives(self):
        desktop=dict(self.saved,Storage='Desktop unfinished')
        self.post('/api/workspace/state',{'revision':0,'patch':{'draft':{'products':[desktop],'current':0}}})
        legacy={'draft':{'products':[dict(self.saved,Storage='Browser unfinished')],'current':0}}
        result=self.post('/api/workspace/migrate',{'legacy':legacy})
        self.assertEqual(result['state']['draft']['products'][0]['Storage'],'Desktop unfinished')
        self.assertTrue(result['warning'])
        self.assertEqual(json.loads(Path(result['legacyArchive']).read_text()),legacy)

    def test_legacy_unsaved_change_replaces_a_desktop_saved_baseline(self):
        self.post('/api/workspace/state',{'revision':0,'patch':{'draft':{'products':[self.saved],'current':0}}})
        result=self.post('/api/workspace/migrate',{'legacy':{'draft':{'products':[dict(self.saved,Storage='Original unsaved change')],'current':0}}})
        self.assertEqual(result['state']['draft']['products'][0]['Storage'],'Original unsaved change')
        self.assertEqual(self.store.list(),[self.saved])

    def test_save_and_delete_create_complete_backups(self):
        changed=dict(self.saved,Calories=200)
        result=self.post('/api/products/save',{'row':changed,'id':self.saved['_savedId'],'revision':1})
        self.assertTrue(result['backup']['healthy']);self.assertGreaterEqual(result['backup']['count'],2)
        updated=result['product'];self.assertEqual(updated['_savedRevision'],2)
        result=self.post('/api/products/delete',{'id':updated['_savedId'],'revision':2})
        self.assertTrue(result['backup']['healthy'])
        self.assertEqual(self.store.list(),[])
        snapshot_store=ProductStore(result['backup']['latestPath'])
        self.assertEqual(snapshot_store.list(trash=True),[updated])

    def test_template_is_archived_and_only_owned_exports_can_be_opened(self):
        result=self.post('/api/workspace/export-template',{})
        self.assertEqual(Path(result['savedTo']).parent,self.root/'模板与示例')
        self.assertTrue(Path(result['savedTo']).is_file())
        with self.assertRaises(HTTPError) as caught:self.post('/api/workspace/open-export',{'path':'/private/tmp/outside.pdf'})
        self.assertEqual(caught.exception.code,400)
        with patch('workspace_services.subprocess.run') as opener:
            self.post('/api/workspace/open-export',{'path':result['savedTo']})
            opener.assert_called_once()
        with patch('workspace_services.sys.platform','darwin'),patch('workspace_services.subprocess.run') as opener:
            response=self.post('/api/workspace/reveal-export',{'path':result['savedTo']})
            self.assertEqual(response['message'],'文件所在文件夹已打开')
            self.assertEqual(opener.call_args.args[0],['open','-R',result['savedTo']])
        with self.assertRaises(HTTPError) as caught:self.post('/api/workspace/reveal-export',{'path':'/private/tmp/outside.pdf'})
        self.assertEqual(caught.exception.code,400)
        with self.assertRaises(HTTPError):self.post('/api/workspace/reveal-export',{'path':str(self.root/'产品数据/products.sqlite3')})

    def test_recover_deleted_product_as_new_version_and_preserve_other_products(self):
        historical=self.store.restore_backup_record(dict(self.saved,FutureField={'preserved':True}),1)
        backup=self.post('/api/workspace/backup',{})['backup'];backup_id=Path(backup['latestPath']).name
        changed=self.store.save(dict(historical,Calories=310),historical['_savedId'],2)
        other=self.store.save(dict(SAMPLE,SKU='OTHER'))
        self.store.set_deleted(changed['_savedId'],3,True)
        detail=self.get('/api/workspace/backup-detail?id='+backup_id)
        self.assertEqual(detail['products'][0]['_currentRevision'],3)
        result=self.post('/api/workspace/restore-product',{'id':backup_id,'productId':historical['_savedId'],'revision':3})
        recovered=result['product'];self.assertEqual(recovered['_savedId'],historical['_savedId'])
        self.assertEqual(recovered['_savedRevision'],4);self.assertEqual(recovered['Calories'],historical['Calories'])
        self.assertEqual(recovered['FutureField'],{'preserved':True})
        self.assertEqual(self.store.list(trash=True),[]);self.assertIn(other,self.store.list())
        conn=self.store.connect()
        try:self.assertEqual(conn.execute('SELECT count(*) FROM revisions WHERE id=?',(historical['_savedId'],)).fetchone()[0],4)
        finally:conn.close()
        self.assertTrue(result['backup']['healthy'])
        self.assertEqual(self.get('/api/workspace')['backup']['retentionDays'],30)
        with self.assertRaises(HTTPError):self.post('/api/workspace/restore-product',{'id':backup_id,'productId':historical['_savedId'],'revision':3})
        self.assertIn(recovered,self.store.list())

    def test_backup_can_rebuild_missing_library_record_with_original_id(self):
        backup=self.post('/api/workspace/backup',{})['backup'];backup_id=Path(backup['latestPath']).name
        fresh=ProductStore(self.root/'temporary-empty-library');fresh.list()
        with patch('app.STORE',fresh):
            result=self.post('/api/workspace/restore-product',{'id':backup_id,'productId':self.saved['_savedId'],'revision':None})
        self.assertEqual(result['product']['_savedId'],self.saved['_savedId'])
        self.assertEqual(result['product']['_savedRevision'],2)
        self.assertEqual(fresh.list(),[result['product']])
        self.assertEqual(self.store.list(),[self.saved])

    def test_recover_workspace_rebases_revisions_and_keeps_new_drafts(self):
        old={'draft':{'products':[dict(self.saved,Storage='Old draft'),{'SKU':'UNSAVED','Future':'keep'}],'current':0},'preferences':{'workspaceWidths':{'wide':[.2,.3,.5]}}}
        self.post('/api/workspace/state',{'revision':0,'patch':old})
        snapshot=self.post('/api/workspace/backup',{})['backup'];backup_id=Path(snapshot['latestPath']).name
        saved=self.store.save(dict(self.saved,Calories=310),self.saved['_savedId'],1)
        current={'draft':{'products':[dict(saved,Storage='Current draft'),{'SKU':'NEW','Future':'new'}],'current':0}}
        state=self.post('/api/workspace/state',{'revision':1,'patch':current})
        result=self.post('/api/workspace/restore-draft',{'id':backup_id,'revision':state['revision']})
        draft=result['state']['draft'];self.assertEqual(draft['products'][0]['Storage'],'Old draft')
        self.assertEqual(draft['products'][0]['_savedRevision'],2)
        self.assertEqual([row['SKU'] for row in draft['products']],[saved['SKU'],'UNSAVED','NEW'])
        self.assertEqual(result['state']['preferences'],old['preferences'])
        self.assertEqual(self.store.list(),[saved])
        self.assertEqual(self.get('/api/workspace/state')['draft'],draft)

    def test_recovery_refuses_current_backup_failure_and_unknown_paths(self):
        snapshot=self.post('/api/workspace/backup',{})['backup'];backup_id=Path(snapshot['latestPath']).name
        with patch.object(app.backup_service(),'ensure_backup',return_value={'healthy':False,'error':'disk full'}):
            with self.assertRaises(HTTPError) as error:self.post('/api/workspace/restore-product',{'id':backup_id,'productId':self.saved['_savedId'],'revision':1})
        self.assertEqual(error.exception.code,400);self.assertEqual(self.store.list(),[self.saved])
        with self.assertRaises(HTTPError) as error:self.get('/api/workspace/backup-detail?id=..%2Foutside')
        self.assertEqual(error.exception.code,400)

    def test_recovery_sku_conflict_rolls_back(self):
        snapshot=self.post('/api/workspace/backup',{})['backup'];backup_id=Path(snapshot['latestPath']).name
        fresh=ProductStore(self.root/'temporary-other-library');other=fresh.save(SAMPLE)
        with patch('app.STORE',fresh):
            with self.assertRaises(HTTPError):self.post('/api/workspace/restore-product',{'id':backup_id,'productId':self.saved['_savedId'],'revision':None})
        self.assertEqual(fresh.list(),[other])


if __name__=='__main__':unittest.main()
