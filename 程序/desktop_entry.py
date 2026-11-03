"""Standalone application entry: launcher or explicitly requested server."""
import os
from pathlib import Path
import sys


def main():
    root=Path(os.environ.get('FOOD_LABEL_WORKSPACE_DIR') or Path.home()/'Desktop'/'KCG食品英文标签生成器').expanduser().resolve()
    os.environ['FOOD_LABEL_WORKSPACE_DIR']=str(root)
    logs=root/'运行记录';logs.mkdir(parents=True,exist_ok=True)
    # Windowed executables have no console; keep errors in the dedicated folder.
    for name in ('stdout','stderr'):
        if getattr(sys,name) is None:setattr(sys,name,(logs/'桌面启动.log').open('a',encoding='utf-8',buffering=1))
        elif hasattr(getattr(sys,name),'reconfigure'):
            getattr(sys,name).reconfigure(encoding='utf-8',errors='backslashreplace',line_buffering=True)
    if '--serve' in sys.argv:
        sys.argv.remove('--serve')
        from app import main as serve
        serve();return 0
    from launcher import main as launch
    return launch()


if __name__=='__main__':
    raise SystemExit(main())
