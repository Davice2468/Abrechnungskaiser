import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from packaging.version import Version
from myoffice.version import VERSION

REPO = 'Davice2468/Abrechnungskaiser'
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


def github(*args):
    if not shutil.which('gh'):
        raise RuntimeError('Für Updates aus dem privaten Repository wird die angemeldete GitHub CLI benötigt.')
    result = subprocess.run(['gh', *args], capture_output=True, text=True, encoding='utf-8',
                            timeout=300, creationflags=NO_WINDOW)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or 'GitHub konnte nicht erreicht werden.')
    return result.stdout


def latest_update():
    release = json.loads(github('api', f'repos/{REPO}/releases/latest'))
    version = Version(release['tag_name'].removeprefix('v'))
    if version <= Version(VERSION):
        return None
    filename = f'Abrechnungskaiser-{version}-Windows-x64.zip'
    asset = next((item for item in release['assets'] if item['name'] == filename), None)
    if not asset or not (asset.get('digest') or '').startswith('sha256:'):
        raise RuntimeError('Für diese Version fehlt das prüfbare Windows-Paket.')
    return version, asset


class UpdateActions:
    def check_release(self):
        if not getattr(sys, 'frozen', False):
            return {'message': 'Updates sind in der installierten App verfügbar.'}
        update = latest_update()
        return {'version': str(update[0])} if update else {'message': 'Abrechnungskaiser ist aktuell.'}

    def download_release(self):
        update = latest_update()
        if not update:
            raise RuntimeError('Es ist kein neueres Update verfügbar.')
        version, asset = update
        folder = Path(tempfile.mkdtemp(prefix='Abrechnungskaiser-update-'))
        archive = folder / asset['name']
        try:
            github('release', 'download', f'v{version}', '--repo', REPO,
                   '--pattern', asset['name'], '--dir', str(folder))
            with archive.open('rb') as stream:
                digest = hashlib.file_digest(stream, 'sha256').hexdigest()
            if f'sha256:{digest}' != asset['digest']:
                raise RuntimeError('Die Prüfsumme des Downloads stimmt nicht.')
        except Exception:
            shutil.rmtree(folder)
            raise
        self.downloaded_release = archive
        return True

    def update_command(self):
        archive = getattr(self, 'downloaded_release', None)
        if archive is None:
            raise RuntimeError('Bitte zuerst ein Update herunterladen.')
        installer = Path(sys.executable).with_name('Install.ps1')
        powershell = Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
        return [str(powershell), '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(installer),
                '-Archive', str(archive), '-WaitPid', str(os.getpid()), '-Launch']
