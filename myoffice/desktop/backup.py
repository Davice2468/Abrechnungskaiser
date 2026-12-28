"""Verified full-workplace snapshots and restart-only, reversible restoration."""
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import sqlite3
import tempfile
import time
import uuid
import zipfile

from myoffice.version import VERSION, DATA_FORMAT

ROOTS=('local','documents','drafts')
FILES=('desktop.json','melidb-connection.json','office-state.json','office-links.json','office-preferences.json')

def digest(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda:stream.read(1024*1024),b''):h.update(chunk)
    return h.hexdigest()

class Backups:
    def __init__(self,data):
        self.data=Path(data).resolve();self.folder=self.data/'backups'/'workplace'

    def create(self,label='manuell',remote=None):
        self.folder.mkdir(parents=True,exist_ok=True)
        name=time.strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:6]+'.myoffice-backup'
        target=self.folder/name
        with tempfile.TemporaryDirectory(prefix='myoffice-backup-') as temporary:
            stage=Path(temporary);items={}
            sources=[p for root in ROOTS for p in (self.data/root).rglob('*') if p.is_file()]
            sources += [self.data/name for name in FILES if (self.data/name).is_file()]
            for source in sources:
                relative=source.relative_to(self.data)
                if source.is_symlink() or any(part in ('__pycache__','.running.json') for part in relative.parts) or source.name.endswith(('-wal','-shm','.pending')):continue
                dest=stage/relative;dest.parent.mkdir(parents=True,exist_ok=True)
                if source.suffix.lower() in ('.db','.sqlite','.sqlite3'):
                    with sqlite3.connect(source.as_uri()+'?mode=ro',uri=True) as original,sqlite3.connect(dest) as copy:original.backup(copy)
                    self._sqlite_ok(dest)
                else:shutil.copy2(source,dest)
            if remote:
                for key,content in remote().items():
                    if not str(key).replace('-','').replace('_','').isalnum():raise ValueError('Ungültige Serverdatenbank-Kennung.')
                    dest=stage/'remote'/(key+'.sqlite3');dest.parent.mkdir(exist_ok=True);dest.write_bytes(content);self._sqlite_ok(dest)
            for path in stage.rglob('*'):
                if path.is_file():items[path.relative_to(stage).as_posix()]={'sha256':digest(path),'size':path.stat().st_size}
            manifest={'format':DATA_FORMAT,'version':VERSION,'created':time.time(),'label':label,'files':items,'remote':bool(remote)}
            (stage/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),'utf-8')
            pending=target.with_suffix('.pending')
            with zipfile.ZipFile(pending,'w',zipfile.ZIP_DEFLATED) as archive:
                for path in stage.rglob('*'):
                    if path.is_file():archive.write(path,path.relative_to(stage).as_posix())
            pending.replace(target)
        return {'name':name,'created':manifest['created'],'size':target.stat().st_size,'files':len(items),'label':label,'remote':bool(remote)}

    @staticmethod
    def _sqlite_ok(path):
        with sqlite3.connect(path.as_uri()+'?mode=ro',uri=True) as con:
            if con.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise ValueError('Die gesicherte Datenbank ist beschädigt: '+path.name)

    def list(self):
        result=[]
        for path in sorted(self.folder.glob('*.myoffice-backup'),reverse=True):
            try:
                with zipfile.ZipFile(path) as archive:m=json.loads(archive.read('manifest.json'))
                result.append({'name':path.name,'size':path.stat().st_size,'created':m['created'],'label':m['label'],'remote':m.get('remote',False)})
            except (OSError,ValueError,KeyError,zipfile.BadZipFile):continue
        return result

    def path(self,name):
        if Path(name).name!=name or not name.endswith('.myoffice-backup'):raise ValueError('Ungültige Sicherung.')
        path=self.folder/name
        if not path.is_file():raise ValueError('Sicherung nicht gefunden.')
        return path

    def unpack(self,source,stage):
        stage=Path(stage)
        with zipfile.ZipFile(source) as archive:
            manifest=json.loads(archive.read('manifest.json'))
            if manifest.get('format')!=DATA_FORMAT or not isinstance(manifest.get('files'),dict):raise ValueError('Unbekanntes Sicherungsformat.')
            if len(manifest['files'])>200000:raise ValueError('Zu viele Dateien in der Sicherung.')
            if set(archive.namelist())!=set(manifest['files'])|{'manifest.json'}:raise ValueError('Die Sicherung enthält unbestätigte Dateien oder doppelte Einträge.')
            if len(archive.namelist())!=len(set(archive.namelist())):raise ValueError('Doppelte Dateinamen in der Sicherung.')
            if sum(x['size'] for x in manifest['files'].values())>20*1024**3:raise ValueError('Die Sicherung ist zu groß.')
            for name,meta in manifest['files'].items():
                rel=PurePosixPath(name)
                if rel.is_absolute() or '..' in rel.parts or '\\' in name or ':' in name or not (rel.parts[0] in (*ROOTS,'remote') or name in FILES):raise ValueError('Ungültiger Pfad in der Sicherung.')
                info=archive.getinfo(name)
                if info.file_size!=meta['size'] or info.file_size>4*1024**3:raise ValueError('Ungültige Dateigröße in der Sicherung.')
                dest=stage.joinpath(*rel.parts);dest.parent.mkdir(parents=True,exist_ok=True)
                with archive.open(name) as source_stream,dest.open('wb') as target:shutil.copyfileobj(source_stream,target)
                if digest(dest)!=meta['sha256']:raise ValueError('Prüfsumme stimmt nicht: '+name)
                if dest.suffix.lower() in ('.sqlite3','.sqlite','.db'):self._sqlite_ok(dest)
        return manifest

    def stage_restore(self,name):
        source=self.path(name);stage=self.data/'restore-staging'/uuid.uuid4().hex
        manifest=self.unpack(source,stage)
        request={'stage':str(stage),'backup':name,'created':time.time(),'remote':manifest.get('remote',False)}
        self._json(self.data/'pending-restore.json',request)
        return {'ok':True,'restart':True,'files':len(manifest['files']),'remote':request['remote']}

    def apply_pending(self):
        marker=self.data/'pending-restore.json'
        if not marker.exists():return None
        request=json.loads(marker.read_text('utf-8'));stage=Path(request['stage']).resolve()
        if stage.parent!=(self.data/'restore-staging').resolve():raise ValueError('Ungültiger Wiederherstellungsauftrag.')
        # Revalidate the immutable archive at the point of actual restoration.
        verified=self.data/'restore-staging'/uuid.uuid4().hex
        self.unpack(self.path(request['backup']),verified);stage=verified
        self.create('vor-wiederherstellung')
        rollback=self.data/'restore-rollback'/time.strftime('%Y%m%d-%H%M%S');rollback.mkdir(parents=True,exist_ok=True)
        moved=[];installed=[]
        try:
            for name in (*ROOTS,*FILES):
                source=stage/name;target=self.data/name
                if not source.exists():continue
                if target.exists():target.replace(rollback/name);moved.append(name)
                source.replace(target);installed.append(name)
            if (stage/'remote').exists():
                # Current DB server has no restore API; retain ready-to-restore dumps.
                (stage/'remote').replace(rollback/'server-sicherungen')
            marker.replace(rollback/'restore-request.json')
            self._json(self.data/'restore-result.json',{'ok':True,'backup':request['backup'],'rollback':str(rollback),'remote':request.get('remote',False)})
        except Exception:
            for name in reversed(installed):
                if (self.data/name).exists():(self.data/name).replace(stage/name)
            for name in reversed(moved):(rollback/name).replace(self.data/name)
            raise
        return request

    @staticmethod
    def _json(path,values):
        path.parent.mkdir(parents=True,exist_ok=True);tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(values,ensure_ascii=False,indent=2),'utf-8');os.replace(tmp,path)
