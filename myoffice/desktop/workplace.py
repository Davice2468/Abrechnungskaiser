"""Shared local workplace services; ERP data remains in its own databases."""
from datetime import datetime,timezone
import hashlib
import importlib.metadata
import json
import logging
import os
from pathlib import Path
import platform
import re
import threading
import time
import uuid

from flask import jsonify,request,send_file
from .backup import Backups
from myoffice.version import VERSION

class Workplace:
    def __init__(self,data):
        self.data=Path(data).resolve();self.lock=threading.RLock();self.backups=Backups(self.data);self.index={}
        self.closing=False

    def read(self,name,default):
        path=self.data/name
        try:return json.loads(path.read_text('utf-8'))
        except FileNotFoundError:return default
        except (OSError,ValueError):
            logging.exception('Arbeitsplatzdatei konnte nicht gelesen werden: %s',name)
            fallback=path.with_suffix('.previous')
            try:return json.loads(fallback.read_text('utf-8'))
            except (OSError,ValueError):return default

    def write(self,name,values):
        with self.lock:
            path=self.data/name;path.parent.mkdir(parents=True,exist_ok=True)
            if path.exists():
                import shutil
                shutil.copy2(path,path.with_suffix('.previous'))
            self.backups._json(path,values)

    def preferences(self):
        return {'backup_enabled':True,'backup_hours':24,'backup_keep':14,'restore_session':True,'export_directory':'','backup_directory':'',**self.read('office-preferences.json',{})}

    def configure_backups(self):
        folder=self.preferences().get('backup_directory')
        if folder:self.backups.folder=Path(folder).resolve()

    def auto_backup(self):
        self.configure_backups();prefs=self.preferences()
        if not prefs['backup_enabled']:return
        latest=self.backups.list()
        if not latest or time.time()-latest[0]['created']>prefs['backup_hours']*3600:
            with self.lock:
                self.backups.create('automatisch')
                keep=prefs['backup_keep']
                for item in self.backups.list()[keep:] if keep else []:
                    # Only verified, application-owned backup files are rotated.
                    path=self.backups.path(item['name'])
                    if re.fullmatch(r'\d{8}-\d{6}-[a-f0-9]{6}\.myoffice-backup',path.name):path.unlink()

    def diagnostic(self):
        deps={}
        for name in ('pywebview','Flask','PyMuPDF','reportlab','fonttools','pyphen','pyspellchecker'):
            try:deps[name]=importlib.metadata.version(name)
            except importlib.metadata.PackageNotFoundError:deps[name]='fehlt'
        # No credentials, document contents, customer names or absolute file paths.
        errors=[];log=self.data/'desktop.log'
        if log.exists():
            for line in log.read_text('utf-8',errors='replace').splitlines()[-300:]:
                if 'ERROR' in line:errors.append(re.sub(r'[A-Za-z]:[\\/][^\n]*','[Pfad entfernt]',line)[:200])
        return {'app':'MyOffice','version':VERSION,'created':datetime.now(timezone.utc).isoformat(),'system':platform.platform(),'python':platform.python_version(),'dependencies':deps,'last_errors':errors[-15:],'backups':len(self.backups.list())}


def register(app,data,settings,token):
    service=Workplace(data);service.configure_backups();app.extensions['workplace']=service
    def authorized():
        return request.headers.get('X-Desktop-Token')==token and request.headers.get('Origin',request.host_url.rstrip('/'))==request.host_url.rstrip('/')

    @app.before_request
    def workplace_write_gate():
        if request.method not in ('GET','HEAD','OPTIONS'):
            service.lock.acquire();request.environ['myoffice.write.lock']=True

    @app.teardown_request
    def workplace_unlock(error=None):
        if request.environ.pop('myoffice.write.lock',False):service.lock.release()

    @app.route('/desktop/workplace/<operation>',methods=['GET','POST'])
    def workplace_operation(operation):
        if not authorized():return jsonify(error='Desktop-Anfrage konnte nicht bestätigt werden.'),403
        p=request.get_json(silent=True) or {}
        try:
            if operation=='info':return jsonify(version=VERSION,preferences=service.preferences(),paths={'data':str(service.data),'documents':str(service.data/'documents'),'backups':str(service.backups.folder)},restore=service.read('restore-result.json',None))
            if operation=='preferences' and request.method=='POST':
                prefs=service.preferences()
                for key in ('backup_enabled','restore_session'):
                    if key in p:
                        if not isinstance(p[key],bool):raise ValueError('Ungültige Einstellung.')
                        prefs[key]=p[key]
                for key,low,high in [('backup_hours',1,720),('backup_keep',0,1000)]:
                    if key in p:
                        if isinstance(p[key],bool) or not isinstance(p[key],int) or not low<=p[key]<=high:raise ValueError('Ungültiges Sicherungsintervall oder Anzahl.')
                        prefs[key]=p[key]
                for key in ('export_directory','backup_directory'):
                    if key in p:
                        path=Path(p[key]).expanduser() if p[key] else None
                        if path and (not path.is_absolute() or not path.is_dir()):raise ValueError('Bitte einen vorhandenen Ordner auswählen.')
                        prefs[key]=str(path.resolve()) if path else ''
                service.write('office-preferences.json',prefs);service.configure_backups();return jsonify(ok=True,preferences=prefs)
            if operation=='state':
                if request.method=='GET':return jsonify(state=service.read('office-state.json',{}))
                if len(json.dumps(p))>2_000_000:raise ValueError('Der Arbeitsstand ist zu groß.')
                state=service.read('office-state.json',{})
                if p.get('scope') not in ('shell','erp','documents'):raise ValueError('Unbekannter Arbeitsbereich.')
                state[p['scope']]=p.get('state',{});service.write('office-state.json',state);return jsonify(ok=True)
            if operation=='draft':
                key=str(p.get('key') or request.args.get('key',''))
                name='drafts/'+hashlib.sha256(key.encode()).hexdigest()+'.json'
                if not key or len(key)>300:raise ValueError('Ungültiger Entwurf.')
                if request.method=='GET':return jsonify(draft=service.read(name,None))
                if len(json.dumps(p))>5_000_000:raise ValueError('Der Entwurf ist zu groß.')
                service.write(name,None if p.get('clear') else {'key':key,'state':p.get('state'),'time':time.time()});return jsonify(ok=True)
            if operation=='backups':
                if request.method=='GET':return jsonify(backups=service.backups.list())
                remote=None
                if p.get('include_server'):
                    from myoffice.erp import app as erp
                    snapshots=erp.workplace_remote_snapshots()
                    if not isinstance(snapshots,dict):return snapshots
                    remote=lambda:snapshots
                return jsonify(backup=service.backups.create('manuell',remote=remote))
            if operation=='restore' and request.method=='POST':return jsonify(service.backups.stage_restore(str(p.get('name',''))))
            if operation=='diagnostics':return jsonify(report=service.diagnostic())
            return jsonify(error='Unbekannte Arbeitsplatzfunktion.'),404
        except (ValueError,KeyError,FileNotFoundError) as error:return jsonify(error=str(error)),400
        except Exception:
            logging.exception('Arbeitsplatzfunktion fehlgeschlagen: %s',operation)
            return jsonify(error='Der Vorgang konnte nicht abgeschlossen werden. Ihre Eingaben bleiben erhalten. Prüfen Sie Speicherplatz und Zugriffsrechte; versuchen Sie es anschließend erneut.'),500

    @app.get('/desktop/workplace/backup/<name>')
    def workplace_backup_download(name):
        if not authorized():return jsonify(error='Desktop-Anfrage konnte nicht bestätigt werden.'),403
        try:return send_file(service.backups.path(name),as_attachment=True,download_name=name)
        except ValueError as error:return jsonify(error=str(error)),400

    return service
