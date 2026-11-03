"""Workspace operations used by the local-only UI."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from threading import RLock
import uuid

from schema import InputError
from workspace_state import WorkspaceState

_MIGRATION_LOCK=RLock()

def archive_work_state(root,payload,category):
    """Retain legacy/conflicting work verbatim before any migration decision."""
    encoded=json.dumps(payload,ensure_ascii=False,allow_nan=False,sort_keys=True).encode('utf-8')
    digest=hashlib.sha256(encoded).hexdigest()
    directory=Path(root)/'工作状态'/category
    directory.mkdir(parents=True,exist_ok=True)
    target=directory/(digest+'.json')
    if target.exists():
        if target.read_bytes()!=encoded:raise OSError('工作状态归档校验失败')
        return target
    temporary=directory/('.'+uuid.uuid4().hex+'.tmp')
    try:
        with temporary.open('xb') as stream:
            stream.write(encoded);stream.flush();os.fsync(stream.fileno())
        os.replace(temporary,target)
    finally:temporary.unlink(missing_ok=True)
    return target

def migrate_legacy_state(root,store,legacy):
    if not isinstance(legacy,dict) or set(legacy)-{'draft','trash','preferences'}:
        raise InputError('旧浏览器资料格式不正确')
    with _MIGRATION_LOCK:
        archived=archive_work_state(root,legacy,'旧浏览器迁移')
        state_store=WorkspaceState(root);state=state_store.get();warning=''
        if not state['exists']:
            migrated=state_store.update(legacy,expected_revision=0)
        else:
            patch={}
            patch['preferences']={k:v for k,v in legacy.get('preferences',{}).items() if k not in state['preferences']}
            trash=list(state['trash'])
            for row in legacy.get('trash',[]):
                if row not in trash:trash.append(row)
            patch['trash']=trash
            old=legacy.get('draft')
            if old is not None:
                # Validate before considering individual rows, without changing
                # the canonical file or normalising unfinished product inputs.
                if not isinstance(old,dict) or not isinstance(old.get('products'),list):
                    raise InputError('旧浏览器草稿格式不正确，原件已归档')
                if state['draft'] is None:patch['draft']=old
                else:
                    draft=dict(state['draft']);rows=list(draft['products'])
                    formal=store.list();conflicts=0
                    def key(row):return ('id',row['_savedId']) if row.get('_savedId') else ('sku',row.get('SKU'))
                    def content(row):return {k:v for k,v in row.items() if not k.startswith('_')}
                    positions={key(row):i for i,row in enumerate(rows)}
                    for row in old['products']:
                        if not isinstance(row,dict):raise InputError('旧浏览器草稿格式不正确，原件已归档')
                        identity=key(row)
                        if identity not in positions:
                            positions[identity]=len(rows);rows.append(row);continue
                        index=positions[identity];present=rows[index]
                        saved=next((p for p in formal if key(p)==identity),None)
                        if content(present)==content(row):continue
                        if saved and content(present)==content(saved) and row.get('_savedRevision')==saved.get('_savedRevision'):
                            rows[index]=dict(saved,**row)
                        else:conflicts+=1
                    draft['products']=rows;patch['draft']=draft
                    if conflicts:warning='旧浏览器中另有不同草稿，已完整保存在「工作状态/旧浏览器迁移」；当前使用桌面工作状态。'
            try:migrated=state_store.update(patch,expected_revision=state['revision'])
            except InputError as exc:
                if '其他窗口更新' not in str(exc):raise
                migrated=state_store.get();warning='工作状态在迁移时已更新；旧浏览器资料已完整归档，请核对当前资料。'
        return {'state':migrated,'legacyArchive':str(archived),'warning':warning}

def open_workspace_path(root,path=None,reveal=False):
    root=Path(root).resolve()
    target=root if path is None else Path(path).resolve()
    if not target.is_relative_to(root):raise InputError('只能打开软件专属文件夹中的资料')
    if path is not None:
        allowed=any(target.is_relative_to(root/folder) for folder in ('导出文件','模板与示例'))
        if not allowed or not target.is_file() or target.suffix.lower() not in ('.pdf','.xlsx','.csv'):
            raise InputError('只能打开已导出的 PDF、Excel 或模板文件')
    if sys.platform=='darwin':command=['open',*(['-R'] if reveal and path is not None else []),str(target)]
    elif os.name=='nt':os.startfile(str(target.parent if reveal and path is not None else target));return
    else:command=['xdg-open',str(target.parent if reveal and path is not None else target)]
    try:subprocess.run(command,check=True,capture_output=True,timeout=5)
    except (OSError,subprocess.SubprocessError) as exc:raise InputError('未能自动打开，请在桌面专属文件夹中查看文件') from exc
