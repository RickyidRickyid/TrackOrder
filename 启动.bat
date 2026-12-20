@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

set "PY="
where pythonw >nul 2>nul && set "PY=pythonw"
if not defined PY (where python >nul 2>nul && set "PY=python")
if not defined PY (where py >nul 2>nul && set "PY=py -3")

if not defined PY (
  echo 没有找到 Python。请先安装 Python 3.10 以上版本，安装时勾选 "Add python.exe to PATH"。
  pause
  exit /b 1
)

start "" %PY% "%~dp0app.py"
exit /b 0
