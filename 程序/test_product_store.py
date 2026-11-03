import unittest
import tempfile
import json
import sqlite3
from pathlib import Path
from schema import SAMPLE,InputError
from product_store import ProductStore

class StoreTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.store=ProductStore(self.temp.name)
    def tearDown(self):self.temp.cleanup()
    def test_restart_and_history(self):
        saved=self.store.save(dict(SAMPLE,LabelWidth_mm=80,LabelHeight_mm=80,Prop65X_mm='',Prop65Y_mm='',Prop65Width_mm='',TextStyles='{"ProductName":{"font":"serif","size":12}}'))
        second=ProductStore(self.temp.name)
        self.assertEqual(second.list()[0],saved)
        revised=second.save(dict(saved,SKU='RENAMED',ProductName='New name'),saved['_savedId'],saved['_savedRevision'])
        self.assertEqual(len(second.list()),1);self.assertEqual(revised['_savedId'],saved['_savedId'])
        with sqlite3.connect(second.path) as c:self.assertEqual(c.execute('SELECT count(*) FROM revisions').fetchone()[0],2)
        self.assertEqual(json.loads(revised['TextStyles'])['ProductName']['font'],'serif')
    def test_conflicts_and_failed_save_keep_records(self):
        first=self.store.save(SAMPLE)
        self.store.save(dict(SAMPLE,SKU='SECOND'))
        with self.assertRaises(InputError):self.store.save(dict(first,SKU='SECOND'),first['_savedId'],1)
        self.assertEqual(len(self.store.list()),2)
        self.store.save(dict(first,ProductName='Updated'),first['_savedId'],1)
        with self.assertRaisesRegex(InputError,'其他窗口'):self.store.save(first,first['_savedId'],1)
        self.assertEqual(next(r for r in self.store.list() if r['SKU']==SAMPLE['SKU'])['ProductName'],'Updated')
    def test_future_fields_preserved(self):
        saved=self.store.save(SAMPLE)
        with sqlite3.connect(self.store.path) as c:
            row=json.loads(c.execute('SELECT payload FROM products').fetchone()[0]);row['FutureField']='keep'
            c.execute('UPDATE products SET payload=?',(json.dumps(row),))
        updated=self.store.save(dict(saved,Storage='Cool place'),saved['_savedId'],1)
        self.assertEqual(updated['FutureField'],'keep')
    def test_invalid_save_does_not_create_product(self):
        with self.assertRaises(InputError):self.store.save({'SKU':'EMPTY'})
        self.assertEqual(self.store.list(),[])
    def test_delete_restore_preserves_history_and_rejects_stale_save(self):
        saved=self.store.save(SAMPLE)
        other=self.store.save(dict(SAMPLE,SKU='SECOND'))
        with self.assertRaises(InputError):self.store.set_deleted(saved['_savedId'],99)
        self.assertEqual(len(self.store.list()),2)
        self.store.set_deleted(saved['_savedId'],saved['_savedRevision'])
        reopened=ProductStore(self.temp.name)
        self.assertEqual(reopened.list(),[other])
        self.assertEqual(reopened.list(trash=True),[saved])
        with self.assertRaisesRegex(InputError,'回收站'):reopened.save(saved,saved['_savedId'],saved['_savedRevision'])
        with self.assertRaisesRegex(InputError,'回收站'):reopened.save(SAMPLE)
        restored=reopened.set_deleted(saved['_savedId'],deleted=False)
        self.assertEqual(restored,saved)
        self.assertEqual(len(reopened.list()),2)
        self.assertEqual(reopened.list(trash=True),[])
        with sqlite3.connect(reopened.path) as c:self.assertEqual(c.execute('SELECT count(*) FROM revisions').fetchone()[0],2)

if __name__=='__main__':unittest.main()
