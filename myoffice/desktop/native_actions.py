"""Native folder/file integration for shared workplace commands."""
import json
import os
from pathlib import Path
import shutil
import tempfile
import time
import uuid

class WorkplaceActions:
    def workplace_choose_folder(self,key):
        import webview
        if key not in ('backup_directory','export_directory'):return {'error':'Unbekannter Speicherort.'}
        selected=self.owner().create_file_dialog(webview.FileDialog.FOLDER)
        return {'path':str(selected[0])} if selected else {'cancelled':True}

    def workplace_open_directory(self,key):
        data=self.cache.parent
        prefs=self.workplace.preferences()
        paths={'data':data,'documents':data/'documents','backups':self.workplace.backups.folder,'exports':Path(prefs.get('export_directory') or Path.home()/'Documents')}
        if key not in paths:return {'error':'Unbekannter Ordner.'}
        paths[key].mkdir(parents=True,exist_ok=True);os.startfile(paths[key]);return {'ok':True}

    def workplace_import_backup(self):
        import webview
        selected=self.owner().create_file_dialog(webview.FileDialog.OPEN,file_types=('MyOffice-Sicherung (*.myoffice-backup)',))
        if not selected:return {'cancelled':True}
        with tempfile.TemporaryDirectory(prefix='myoffice-check-backup-') as temp:manifest=self.workplace.backups.unpack(Path(selected[0]),Path(temp))
        name=time.strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:6]+'.myoffice-backup'
        self.workplace.backups.folder.mkdir(parents=True,exist_ok=True);shutil.copy2(selected[0],self.workplace.backups.folder/name)
        return {'name':name,'created':manifest['created'],'files':len(manifest['files']),'remote':manifest.get('remote',False)}

    def workplace_export_backup(self,name):
        import webview
        source=self.workplace.backups.path(name)
        selected=self.owner().create_file_dialog(webview.FileDialog.FOLDER)
        if not selected:return {'cancelled':True}
        target=Path(selected[0])/source.name
        if target.exists():target=target.with_name(source.stem+'-'+uuid.uuid4().hex[:5]+source.suffix)
        shutil.copy2(source,target);return {'ok':True,'path':str(target)}

    def workplace_export_diagnostics(self):
        import webview
        selected=self.owner().create_file_dialog(webview.FileDialog.SAVE,save_filename='MyOffice-Diagnose.json',file_types=('Diagnosebericht (*.json)',))
        if not selected:return {'cancelled':True}
        path=Path(selected[0]);path.write_text(json.dumps(self.workplace.diagnostic(),ensure_ascii=False,indent=2),'utf-8');return {'ok':True}

    def workplace_stage_update(self):
        import webview,sys
        if not getattr(sys,'frozen',False):return {'error':'Für Updates der installierten Anwendung bitte die erstellte MyOffice-Setup.exe verwenden. Diese Entwicklungsfassung bleibt im Projektordner.'}
        selected=self.owner().create_file_dialog(webview.FileDialog.OPEN,file_types=('MyOffice-Update (*.myoffice-update.zip)',))
        if not selected:return {'cancelled':True}
        from myoffice.release.package import verify
        with tempfile.TemporaryDirectory(prefix='myoffice-update-check-') as temp:manifest=verify(selected[0],Path(temp))
        folder=self.cache.parent/'updates';folder.mkdir(exist_ok=True);target=folder/(uuid.uuid4().hex+'.zip');shutil.copy2(selected[0],target)
        self.update_package=target
        return {'ok':True,'version':manifest['version']}

    def workplace_rollback_available(self):
        import sys
        target=Path(sys.executable).parent
        return {'available':bool(getattr(sys,'frozen',False) and target.with_name(target.name+'.previous').is_dir())}
