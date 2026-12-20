@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

where python >nul 2>nul || (
  echo 没有找到 Python，无法重新打包。
  pause
  exit /b 1
)

echo [1/3] 生成图标
python tools\make_icon.py || goto :fail

echo [2/3] 打包独立版（自带运行时，单文件）
python -m PyInstaller --noconfirm --clean --onefile --windowed ^
  --name "曲序-独立版" --icon "assets\app.ico" --add-data "web;web" ^
  --collect-all webview --collect-all clr_loader --hidden-import clr app.py || goto :fail

echo [3/3] 打包轻量版启动器 + 组装 zip
python -m PyInstaller --noconfirm --clean --onefile --windowed ^
  --name "曲序-轻量版" --icon "assets\app.ico" launcher.py || goto :fail
python tools\package.py || goto :fail

rmdir /s /q build 2>nul
del /q "曲序-独立版.spec" "曲序-轻量版.spec" 2>nul
echo 完成：dist\曲序-独立版.exe / dist\曲序-轻量版.zip
pause
exit /b 0

:fail
echo 打包失败，看上面的报错。
pause
exit /b 1
