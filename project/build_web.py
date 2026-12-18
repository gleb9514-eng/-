"""Сборка веб-приложения для Windows. Во время обычного запуска не используется."""
import os
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import closing
from pathlib import Path

SRC = Path(__file__).resolve().parent
BASE = SRC.parent
DIST = BASE / "dist"
ASSETS = ("index.html", "app.js", "style.css", "home.svg")


def export_first_database(source, target):
    """Снимок исходных заказов только при первой сборке. Существующую БД не трогаем."""
    if target.exists() or not source.exists():
        return False
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        snapshot = Path(tmp) / 'seed.db'
        with closing(sqlite3.connect(source.as_uri() + '?mode=ro', uri=True)) as src, \
                closing(sqlite3.connect(snapshot)) as dst:
            src.backup(dst)
            if dst.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
                raise ValueError('Не удалось проверить копию SQLite.')
        # На Windows rename не заменяет файл, если он появился во время сборки.
        if target.exists():
            return False
        snapshot.rename(target)
    return True


def build_args(python, work, stage):
    args = [str(python), '-m', 'PyInstaller', '--onefile', '--console',
            '--name', 'BytService', '--noupx', '--log-level', 'WARN',
            '--specpath', str(work), '--workpath', str(work / 'build'),
            '--distpath', str(stage)]
    for name in ASSETS:
        args += ['--add-data', str(SRC / name) + ':.']
    return args + [str(SRC / 'server.py')]


def main():
    if os.name != 'nt' or sys.version_info < (3, 11):
        raise SystemExit('Запустите build_exe.bat в Windows с Python 3.11 или новее.')
    for name in (*ASSETS, 'server.py', 'database.py'):
        if not (SRC / name).is_file():
            raise SystemExit(f'Отсутствует {name}. Извлеките ZIP целиком.')
    print('1/4  Подготовка отдельного окружения сборки…', flush=True)
    env = BASE / '.build-env'
    python = env / 'Scripts' / 'python.exe'
    if not python.is_file():
        subprocess.run([sys.executable, '-m', 'venv', str(env)], check=True)
    installed = subprocess.run(
        [str(python), '-c', 'import PyInstaller; assert PyInstaller.__version__.startswith("6.")'],
        capture_output=True)
    if installed.returncode:
        print('Установка PyInstaller. Потребуется интернет.', flush=True)
        subprocess.run([str(python), '-m', 'pip', 'install', '--disable-pip-version-check',
                        'pyinstaller>=6.10,<7'], check=True)
    DIST.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='build-', dir=BASE) as folder:
        work = Path(folder)
        stage = work / 'output'
        print('2/4  Упаковка сервера, интерфейса и Python в один EXE…', flush=True)
        subprocess.run(build_args(python, work, stage), cwd=SRC, check=True)
        exe = stage / 'BytService.exe'
        print('3/4  Пробный запуск EXE и проверка работы с SQLite…', flush=True)
        subprocess.run([str(exe), '--self-test'], cwd=stage, timeout=90, check=True)
        print('4/4  Сохранение программы…', flush=True)
        db = DIST / 'marketplace.db'
        if export_first_database(SRC / 'marketplace.db', db):
            print('В dist создана копия базы из project.')
        elif db.exists():
            print('Существующая база в dist сохранена.')
        else:
            print('При первом запуске EXE создаст учебную базу.')
        os.replace(exe, DIST / 'BytService.exe')


if __name__ == '__main__':
    try:
        main()
    except (OSError, sqlite3.Error, ValueError, subprocess.SubprocessError) as error:
        print('Ошибка сборки.', error)
        print('Закройте запущенный BytService.exe и проверьте доступ к папке и интернету.')
        sys.exit(1)
