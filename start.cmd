@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"

set "BOOT=python"
py -3.12 -c "import sys" >nul 2>nul
if not errorlevel 1 (
  set "BOOT=py -3.12"
) else (
  py -3 -c "import sys" >nul 2>nul && set "BOOT=py -3"
)

if not exist ".venv\Scripts\python.exe" (
  echo [1/3] 正在创建独立 Python 环境 .venv ...
  %BOOT% -m venv .venv
  if errorlevel 1 goto fail
)

set "VPY=.venv\Scripts\python.exe"
"%VPY%" -c "import flask, pymupdf, shapely, pypdf, ezdxf" >nul 2>nul
if errorlevel 1 (
  echo [2/3] 正在安装依赖（首次运行需要联网）...
  "%VPY%" -m pip install --upgrade pip
  "%VPY%" -m pip install -r requirements.txt
  if errorlevel 1 goto fail
)

echo [3/3] 启动本地服务 ...
"%VPY%" -X utf8 app.py --open %*
if errorlevel 1 goto fail
exit /b 0

:fail
echo.
echo 启动失败。请确认已安装 64 位 Python 3.10+ 和 Blender 4.4+ / 5.x，并检查网络后重试。
echo 也可以手动执行：pip install -r requirements.txt ^&^& python app.py --open
pause
exit /b 1
