"""Exercise the frozen program and its PDF/fonts in a disposable workspace."""
import json
import os
import signal
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
from io import BytesIO
from urllib.request import ProxyHandler,Request,build_opener
from pypdf import PdfReader

root=Path(__file__).resolve().parent.parent
name='KCG食品英文标签生成器'
binary=(root/'构建输出/dist'/f'{name}.app'/'Contents/MacOS'/name if sys.platform=='darwin' else root/'构建输出/dist'/name/f'{name}.exe')
opener=build_opener(ProxyHandler({}))
with tempfile.TemporaryDirectory() as workspace:
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    env=dict(os.environ,FOOD_LABEL_WORKSPACE_DIR=workspace,FOOD_LABEL_DATA_DIR=str(Path(workspace)/'产品数据'),PYINSTALLER_RESET_ENVIRONMENT='1')
    process=subprocess.Popen([str(binary),'--serve','--port',str(port),'--no-browser'],env=env)
    url=f'http://127.0.0.1:{port}'
    try:
        for attempt in range(180):
            try:
                schema=json.load(opener.open(url+'/api/schema',timeout=1));break
            except OSError:
                if process.poll() is not None:raise RuntimeError('Packaged server exited')
                time.sleep(.5)
        else:raise RuntimeError('Packaged server did not start')
        assert opener.open(url).status==200
        assert json.load(opener.open(url+'/api/status'))['workspaceRoot']==str(Path(workspace).resolve())
        request=Request(url+'/api/pdf',data=json.dumps([schema['sample']]).encode(),headers={'X-Local-Token':schema['token']})
        reader=PdfReader(BytesIO(opener.open(request).read()))
        assert len(reader.pages)==1
        assert abs(float(reader.pages[0].mediabox.width)*25.4/72-100)<.01
        assert opener.open(url+'/assets/NotoSansSC-Bold.ttf').status==200
        print('Frozen application: homepage, isolated storage, embedded fonts and 100mm PDF passed.')
    finally:
        process.terminate();process.wait(timeout=20)
    # Also test the actual double-click launcher on a clean build runner.
    # Leave an existing user's port/service alone during local validation.
    with socket.socket() as probe:
        occupied=probe.connect_ex(('127.0.0.1',8765))==0
    if not occupied:
        worker=None
        try:
            launched=subprocess.run([str(binary),'--no-browser'],env=env,timeout=60)
            if launched.returncode:
                for log in (Path(workspace)/'运行记录').glob('*.log'):
                    print(log.name,log.read_text(encoding='utf-8',errors='replace')[-5000:])
            assert launched.returncode==0, 'Desktop launcher failed'
            status=json.load(opener.open('http://127.0.0.1:8765/api/status',timeout=3))
            assert status['workspaceRoot']==str(Path(workspace).resolve())
            worker=status['pid']
            print('Double-click launcher and detached background service passed.')
        finally:
            if worker is None:
                try:
                    status=json.load(opener.open('http://127.0.0.1:8765/api/status',timeout=2))
                    if status['workspaceRoot']==str(Path(workspace).resolve()):worker=status['pid']
                except OSError:pass
            if worker:
                os.kill(worker,signal.SIGTERM)
                time.sleep(.5)
