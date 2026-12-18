@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Установка PyInstaller...
py -m pip install pyinstaller
echo Сборка .exe...
py -m PyInstaller --onefile --windowed --name Marketplace app.py
if not exist dist\marketplace.db copy marketplace.db dist\marketplace.db
echo Готово! Файл: dist\Marketplace.exe
pause
