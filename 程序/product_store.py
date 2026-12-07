"""Version-independent local product library; transactional saves and revision history."""
import json
import os
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from schema import normalize, normalize_draft, InputError
from workspace_paths import DEFAULT_DATA_DIR

DATA_DIR=Path(os.environ.get('FOOD_LABEL_DATA_DIR',str(DEFAULT_DATA_DIR)))

class ProductStore:
    def __init__(self,directory=DATA_DIR):
        self.directory=Path(directory);self.path=self.directory/'products.sqlite3'
    def connect(self):
        self.directory.mkdir(parents=True,exist_ok=True)
        conn=sqlite3.connect(self.path,timeout=10)
        conn.execute('PRAGMA synchronous=FULL')
        conn.execute('CREATE TABLE IF NOT EXISTS products (id TEXT PRIMARY KEY, sku TEXT NOT NULL UNIQUE, payload TEXT NOT NULL, revision INTEGER NOT NULL, updated TEXT NOT NULL)')
        conn.execute('CREATE TABLE IF NOT EXISTS revisions (id TEXT NOT NULL, revision INTEGER NOT NULL, payload TEXT NOT NULL, updated TEXT NOT NULL, PRIMARY KEY(id,revision))')
        conn.execute('CREATE TABLE IF NOT EXISTS product_trash (id TEXT PRIMARY KEY, deleted TEXT NOT NULL)')
        return conn
    @staticmethod
    def unpack(record):
        id,sku,payload,revision,updated=record
        data=json.loads(payload)
        if not data.get('RecordStatus'):data['RecordStatus']='confirmed'
        return dict(data,_savedId=id,_savedRevision=revision,_savedAt=updated)
    def list(self,trash=False):
        conn=self.connect()
        try:return [self.unpack(r) for r in conn.execute('SELECT id,sku,payload,revision,updated FROM products WHERE id '+('IN' if trash else 'NOT IN')+' (SELECT id FROM product_trash) ORDER BY updated DESC,sku')]
        finally:conn.close()
    def set_deleted(self,id,revision=None,deleted=True):
        conn=self.connect()
        try:
            conn.execute('BEGIN IMMEDIATE')
            row=conn.execute('SELECT id,sku,payload,revision,updated FROM products WHERE id=?',(id,)).fetchone()
            if not row:raise InputError('产品不存在，请刷新列表')
            if revision is not None and revision!=row[3]:raise InputError('此产品已在其他窗口更新，请刷新后重试')
            if deleted:conn.execute('INSERT OR IGNORE INTO product_trash VALUES (?,?)',(id,datetime.now(timezone.utc).isoformat()))
            else:conn.execute('DELETE FROM product_trash WHERE id=?',(id,))
            conn.commit();return self.unpack(row)
        except Exception:conn.rollback();raise
        finally:conn.close()
    def save(self,row,id=None,revision=None,draft=False):
        clean=normalize_draft(row) if draft else normalize(row)
        conn=self.connect()
        try:
            conn.execute('BEGIN IMMEDIATE')
            existing=conn.execute('SELECT id,sku,payload,revision,updated FROM products WHERE id=?',(id,)).fetchone() if id else conn.execute('SELECT id,sku,payload,revision,updated FROM products WHERE sku=?',(clean['SKU'],)).fetchone()
            if id and not existing:raise InputError('保存的产品不存在，请重新打开产品列表')
            if existing and conn.execute('SELECT id FROM product_trash WHERE id=?',(existing[0],)).fetchone():raise InputError('此产品在回收站中，请先恢复后再编辑或保存')
            if existing and revision is not None and revision!=existing[3]:raise InputError('此产品已在其他窗口更新，请刷新列表后再编辑，避免覆盖新资料')
            key=existing[0] if existing else str(uuid.uuid4())
            version=existing[3]+1 if existing else 1
            # Preserve additional fields from future software versions.
            payload=json.loads(existing[2]) if existing else {}
            payload.update(clean)
            timestamp=datetime.now(timezone.utc).isoformat(timespec='microseconds')
            encoded=json.dumps(payload,ensure_ascii=False)
            conn.execute('INSERT INTO products VALUES (?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET sku=excluded.sku,payload=excluded.payload,revision=excluded.revision,updated=excluded.updated',(key,clean['SKU'],encoded,version,timestamp))
            conn.execute('INSERT INTO revisions VALUES (?,?,?,?)',(key,version,encoded,timestamp))
            conn.commit()
            return self.unpack((key,clean['SKU'],encoded,version,timestamp))
        except sqlite3.IntegrityError:
            conn.rollback();raise InputError('这个 SKU 已被其他保存产品使用，请更换 SKU')
        except Exception:
            conn.rollback();raise
        finally:conn.close()

    def restore_backup_record(self,row,expected_revision):
        """Restore one verified historical record as a new revision, atomically."""
        if not isinstance(row,dict) or not isinstance(row.get('_savedId'),str):
            raise InputError('备份中的产品编号无效')
        historical={k:v for k,v in row.items() if k not in ('_savedId','_savedRevision','_savedAt')}
        sku=historical.get('SKU')
        if not isinstance(sku,str) or not sku.strip():raise InputError('备份中的 SKU 无效')
        if expected_revision is not None and (not isinstance(expected_revision,int) or isinstance(expected_revision,bool)):
            raise InputError('恢复产品的版本无效')
        conn=self.connect()
        try:
            conn.execute('BEGIN IMMEDIATE')
            key=row['_savedId']
            existing=conn.execute('SELECT id,sku,payload,revision,updated FROM products WHERE id=?',(key,)).fetchone()
            actual=existing[3] if existing else None
            if actual!=expected_revision:raise InputError('此产品已发生变化，请重新打开恢复列表后重试')
            payload=json.loads(existing[2]) if existing else {}
            payload.update(historical)
            encoded=json.dumps(payload,ensure_ascii=False,allow_nan=False)
            highest=conn.execute('SELECT MAX(revision) FROM revisions WHERE id=?',(key,)).fetchone()[0] or 0
            version=max(actual or 0,highest,int(row.get('_savedRevision') or 0))+1
            timestamp=datetime.now(timezone.utc).isoformat(timespec='microseconds')
            conn.execute('INSERT INTO products VALUES (?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET sku=excluded.sku,payload=excluded.payload,revision=excluded.revision,updated=excluded.updated',(key,sku,encoded,version,timestamp))
            conn.execute('INSERT INTO revisions VALUES (?,?,?,?)',(key,version,encoded,timestamp))
            conn.execute('DELETE FROM product_trash WHERE id=?',(key,))
            conn.commit()
            return self.unpack((key,sku,encoded,version,timestamp))
        except sqlite3.IntegrityError:
            conn.rollback();raise InputError('该备份 SKU 已被其他产品使用，未恢复；请先核对当前产品列表')
        except Exception:conn.rollback();raise
        finally:conn.close()

STORE=ProductStore()
