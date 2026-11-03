"""Explicit recovery without replacing the live library or removing other products."""
from copy import deepcopy

from schema import InputError
from workspace_state import WorkspaceState


def recovery_snapshot(backups,store,backup_id):
    snapshot=backups.read_backup(backup_id)
    revisions={row['_savedId']:row['_savedRevision'] for row in store.list()+store.list(trash=True)}
    for row in snapshot['products']:
        row['_currentRevision']=revisions.get(row['_savedId'])
    return snapshot


def restore_product(backups,store,backup_id,product_id,revision):
    snapshot=backups.read_backup(backup_id)
    row=next((row for row in snapshot['products'] if row['_savedId']==product_id),None)
    if row is None:raise InputError('该备份中没有这个产品')
    before=backups.ensure_backup(force=True,reason='before-recovery')
    if not before['healthy']:raise InputError('当前资料备份失败，已停止恢复：'+before.get('error',''))
    saved=store.restore_backup_record(row,revision)
    after=backups.ensure_backup(reason='after-recovery')
    return {'product':saved,'backup':after,'message':'产品已恢复为新的保存版本，其他产品保持原样'}


def restore_workspace(root,backups,store,backup_id,expected_revision):
    snapshot=backups.read_backup(backup_id)
    previous=snapshot.get('workspaceState')
    if not isinstance(previous,dict):raise InputError('该备份没有编辑草稿或界面设置')
    state_store=WorkspaceState(root)
    current=state_store.get()
    if current['revision']!=expected_revision:raise InputError('工作资料已更新，请重新打开恢复列表后重试')
    draft=deepcopy(previous.get('draft') if previous.get('draft') is not None else current.get('draft'))
    skipped=0
    if draft is not None:
        active={row['_savedId']:row for row in store.list()}
        deleted={row['_savedId'] for row in store.list(trash=True)}
        selected=(draft.get('products') or [None])[draft.get('current',0)]
        rows=[]
        for row in draft.get('products',[]):
            if row.get('_savedId') in deleted:
                skipped+=1;continue
            saved=active.get(row.get('_savedId'))
            if saved:row.update({key:saved[key] for key in ('_savedId','_savedRevision','_savedAt')})
            elif row.get('_savedId'):
                # A draft remains editable even if its original library was lost.
                for key in ('_savedId','_savedRevision','_savedAt'):row.pop(key,None)
            rows.append(row)
        def identity(row):return ('id',row['_savedId']) if row.get('_savedId') else ('sku',row.get('SKU'))
        present={identity(row) for row in rows}
        for row in (current.get('draft') or {}).get('products',[]):
            if identity(row) not in present:rows.append(row);present.add(identity(row))
        draft['products']=rows
        draft['current']=next((index for index,row in enumerate(rows) if selected and row.get('SKU')==selected.get('SKU')),0)
    patch={'draft':draft,'trash':deepcopy(previous.get('trash',[])),'preferences':deepcopy(previous.get('preferences',{}))}
    # Keep currently available draft trash entries too.
    for row in current.get('trash',[]):
        if row not in patch['trash']:patch['trash'].append(row)
    before=backups.ensure_backup(force=True,reason='before-recovery')
    if not before['healthy']:raise InputError('当前资料备份失败，已停止恢复：'+before.get('error',''))
    state=state_store.update(patch,expected_revision)
    backup=backups.ensure_backup(reason='after-recovery')
    return {'state':state,'backup':backup,'message':'编辑草稿与设置已恢复，产品资料库保持原样'+(f'；{skipped} 个已删除产品请通过产品恢复入口处理' if skipped else '')}
