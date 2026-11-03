@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
if exist .venv\Scripts\python.exe (
  .venv\Scripts\python.exe -c "import sys, reportlab, openpyxl; assert sys.version_info >= (3, 12)" >nul 2>nul
  if not errorlevel 1 goto run_venv
)
py -3 -c "import sys, reportlab, openpyxl; assert sys.version_info >= (3, 12)" >nul 2>nul
if not errorlevel 1 goto run_py
python -c "import sys, reportlab, openpyxl; assert sys.version_info >= (3, 12)" >nul 2>nul
if not errorlevel 1 goto run_python
echo 未找到可用的 Python 3.12 或更新版本及软件依赖。请按 README 使用说明配置后再启动。
pause
exit /b 1

:run_venv
.venv\Scripts\python.exe launcher.py %*
goto result

:run_py
py -3 launcher.py %*
goto result

:run_python
python launcher.py %*

:result
set "TASK_EXIT_CODE=%errorlevel%"
if not "%TASK_EXIT_CODE%"=="0" pause
exit /b %TASK_EXIT_CODE%
