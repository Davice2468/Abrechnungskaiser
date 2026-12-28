from pathlib import Path
import subprocess
import sys
import shutil

from myoffice.version import VERSION

name = 'Abrechnungskaiser'
root = Path(__file__).resolve().parent
assets = ['myoffice/erp/templates', 'myoffice/erp/static', 'myoffice/desktop/web',
          'myoffice/shared/ui', 'Universal/ui']
if __name__ == '__main__':
    command = [sys.executable, '-m', 'PyInstaller', '--noconfirm', '--onedir', '--windowed',
               '--noupx', '--name', name, '--collect-all', 'webview',
               '--hidden-import', 'myoffice.erp.app', '--icon', 'myoffice/erp/static/favicon.ico']
    for asset in assets:
        command.extend(['--add-data', f'{asset};{asset}'])
    for module in ('PyQt5', 'PyQt6', 'PySide2', 'PySide6', 'matplotlib', 'IPython', 'pytest'):
        command.extend(['--exclude-module', module])
    subprocess.run([*command, 'start.py'], cwd=root, check=True)
    package = root / 'dist' / name
    for installer in ('Install.ps1', 'Install.cmd'):
        shutil.copy2(root / installer, package)
    shutil.make_archive(str(root / 'dist' / f'{name}-{VERSION}-Windows-x64'), 'zip', package)
