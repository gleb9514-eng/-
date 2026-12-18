@echo off
setlocal
chcp 65001 >nul
title BytService 3.1
pushd "%~dp0" || goto :missing
if not exist "project\server.py" goto :missing
cd project
echo БытСервис 3.1   Запуск полной версии
echo.
py -3 -c "import sys; sys.exit(sys.version_info[:2] < (3,11))" >nul 2>&1
if not errorlevel 1 goto :withlauncher
python -c "import sys; sys.exit(sys.version_info[:2] < (3,11))" >nul 2>&1
if not errorlevel 1 goto :withpython
echo Нужен Python 3.11 или новее. После установки снова откройте run.bat.
echo https://www.python.org/downloads/windows/
goto :error
:withlauncher
py -3 -X utf8 -u server.py
goto :end
:withpython
python -X utf8 -u server.py
:end
if errorlevel 1 goto :error
popd
exit /b 0
:missing
echo Папка project не найдена. Извлеките весь ZIP в отдельную папку, затем запустите run.bat.
:error
echo.
echo Для диагностики сохраните последние строки этого окна.
pause
exit /b 1
