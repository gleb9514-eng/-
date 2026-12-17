@echo off
chcp 65001 >nul
echo Установка PyInstaller...
py -m pip install pyinstaller
echo Сборка .exe...
py -m PyInstaller --onefile --windowed --name Marketplace app.py
copy /Y marketplace.db dist\marketplace.db
echo Готово! Файл: dist\Marketplace.exe
pause
