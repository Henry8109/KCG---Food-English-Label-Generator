"""Build on the target OS. Personal data is never included in a package."""
from pathlib import Path
import os
import platform
import shutil
import subprocess
import sys

ROOT=Path(__file__).resolve().parent.parent
NAME='KCG食品英文标签生成器'
output=ROOT/'构建输出'
command=[sys.executable,'-m','PyInstaller','--noconfirm','--clean','--onedir','--windowed',
         '--name',NAME,'--distpath',str(output/'dist'),'--workpath',str(output/'work'),
         '--specpath',str(output),'--paths',str(ROOT/'程序'),
         '--icon',str(ROOT/'程序/assets/kcg-logo.png'),
         '--add-data',str(ROOT/'程序/assets')+':assets']
for file in ('index.html','app.js','style.css','placement.css'):
    command+=['--add-data',str(ROOT/'程序'/file)+':.']
command+=[str(ROOT/'程序/desktop_entry.py')]
environment=dict(os.environ,PYINSTALLER_CONFIG_DIR=str(output/'cache'))
subprocess.run(command,check=True,cwd=ROOT,env=environment)
release=output/'release';release.mkdir(parents=True,exist_ok=True)
if sys.platform=='darwin':
    suffix='AppleSilicon' if platform.machine()=='arm64' else 'Intel'
    archive=release/f'KCG-Mac-{suffix}.zip'
    subprocess.run(['ditto','-c','-k','--sequesterRsrc','--keepParent',str(output/'dist'/f'{NAME}.app'),str(archive)],check=True)
else:
    shutil.copy2(ROOT/'打包工具/下载使用说明.txt',output/'dist'/NAME/'下载使用说明.txt')
    shutil.make_archive(str(release/'KCG-Windows-x64'),'zip',output/'dist',NAME)
print('Package:',release)
