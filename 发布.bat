@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

if "%~1"=="" (
  echo 用法：发布.bat 1.1.0      ^(版本号 x.y.z^)
  echo       发布.bat --list     查看历史 release
  pause
  exit /b 1
)

python tools\release.py %*
pause
