@echo off
setlocal
chcp 65001 >nul
title BytService - Build EXE
pushd "%~dp0" || goto :missing
if not exist "project\build_web.py" goto :missing
echo БытСервис 3.1   Сборка веб-версии для Windows
echo.
py -3 -c "import sys; sys.exit(sys.version_info[:2] < (3,11))" >nul 2>&1
if not errorlevel 1 goto :withlauncher
python -c "import sys; sys.exit(sys.version_info[:2] < (3,11))" >nul 2>&1
if not errorlevel 1 goto :withpython
echo Нужен Python 3.11 или новее с компонентом pip.
echo https://www.python.org/downloads/windows/
goto :error
:withlauncher
py -3 -X utf8 -u project\build_web.py
goto :end
:withpython
python -X utf8 -u project\build_web.py
:end
if errorlevel 1 goto :error
if not exist "dist\BytService.exe" goto :error
echo.
echo Готово. Запускайте dist\BytService.exe
start "" explorer.exe "%CD%\dist"
popd
pause
exit /b 0
:missing
echo Папка project не найдена. Сначала извлеките архив целиком.
:error
echo.
echo Сборка не завершена. Сохраните последние строки окна для диагностики.
pause
exit /b 1
