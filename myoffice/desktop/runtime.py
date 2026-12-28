"""Standalone MyOffice Warenwirtschaft desktop host."""
import importlib
import json
import logging
import os
import secrets
import shutil
import sys
import threading
from pathlib import Path

from flask import jsonify, request, send_from_directory
from waitress import create_server

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / 'myoffice' / 'desktop' / 'web'
UNIVERSAL_UI = ((Path(sys._MEIPASS) / 'Universal' / 'ui') if hasattr(sys, '_MEIPASS')
                else ROOT / 'Universal' / 'ui')


def load_settings(data):
    path = data / 'desktop.json'
    if path.exists():
        return json.loads(path.read_text('utf-8'))
    return {'mode': 'local', 'theme': 'system', 'accent': None, 'local_database': 'main'}


def migrate_previous_data(data):
    """Copy old personal data once; never replace existing MyOffice databases."""
    base=Path(os.environ.get('LOCALAPPDATA',Path.home()))
    if data.resolve()!=(base/'MyOffice').resolve():return
    legacy=base/'MeliBillDesktop'
    if not legacy.is_dir():return
    if not (data/'local').exists() and (legacy/'local').is_dir():
        temporary=data/'.local-migration'
        shutil.copytree(legacy/'local',temporary,dirs_exist_ok=True)
        temporary.replace(data/'local')
    if not (data/'melidb-connection.json').exists() and (legacy/'melidb-connection.json').is_file():
        shutil.copy2(legacy/'melidb-connection.json',data/'melidb-connection.json')
        (data/'melidb-connection.json').chmod(0o600)
    if not (data/'desktop.json').exists() and (legacy/'desktop.json').exists():
        old=json.loads((legacy/'desktop.json').read_text('utf-8'))
        values={'mode':'local','local_database':'main',**{key:old[key] for key in ('theme','accent') if key in old}}
        (data/'desktop.json').write_text(json.dumps(values),'utf-8')


def create_app(data=None, mode=None, program='erp'):
    data = Path(data or os.environ.get('MYOFFICE_DESKTOP_DATA') or Path(os.environ.get('LOCALAPPDATA', Path.home()))/'MyOffice').resolve()
    data.mkdir(parents=True, exist_ok=True)
    migrate_previous_data(data)
    settings = load_settings(data)
    settings_lock = threading.RLock()
    mode = mode or os.environ.get('MYOFFICE_DESKTOP_MODE') or settings['mode']
    if mode not in ('local', 'server'):
        raise ValueError('Unbekannter Datenbankmodus.')
    connection = data / 'melidb-connection.json'
    os.environ.update(MYOFFICE_DESKTOP_MODE=mode, MYOFFICE_DESKTOP_DATA=str(data), MYOFFICE_CONNECTION_FILE=str(connection), MYOFFICE_LOCAL_DATABASE=settings.get('local_database','main'))
    if mode=='server' and connection.exists():
        remote=json.loads(connection.read_text('utf-8'))
        if not remote.get('registry_id') or not remote.get('import_id'):
            from myoffice.erp import database_client
            info=database_client.request('/api/v1/service/info',config=remote)
            if info.get('program')!='melibill':raise ValueError('Die Verbindung gehört nicht zu einer ERP-Datenbank.')
            for kind in ('registry','import'):
                choices=[db['id'] for db in info.get('databases',[]) if db.get('kind')==kind and db.get('status')=='active']
                if not choices:raise ValueError('Die ERP-Systemdatenbanken sind noch nicht freigegeben.')
                remote[kind+'_id']=choices[0]
            connection.write_text(json.dumps(remote,indent=2),'utf-8');connection.chmod(0o600)
    module = importlib.import_module('myoffice.erp.app')
    app = module.app
    app.config.update(SESSION_COOKIE_NAME='myoffice_desktop', SESSION_COOKIE_SAMESITE='Strict', SESSION_COOKIE_HTTPONLY=True)
    app.config['DESKTOP_DATA'] = data
    token = secrets.token_urlsafe(32)
    if program!='erp':raise ValueError('Dieser Programmstart ist ausschließlich für die Warenwirtschaft.')
    app.config['MYOFFICE_PROGRAM']='erp'
    from .workplace import register
    register(app,data,settings,token)

    def save_settings(values):
        with settings_lock:
            settings.update(values)
            target=data/'desktop.json';temporary=target.with_suffix('.tmp')
            temporary.write_text(json.dumps(settings,ensure_ascii=False,indent=2),'utf-8')
            temporary.replace(target)

    @app.get('/desktop/assets/<path:name>')
    def desktop_asset(name):
        from myoffice.shared.assets import desktop_asset
        directory,asset=desktop_asset(WEB,name)
        return send_from_directory(directory, asset)

    @app.get('/shared/ui/<path:name>')
    def common_asset(name):
        from myoffice.shared.assets import UI
        return send_from_directory(UI,name)

    @app.get('/universal/ui/<path:name>')
    def universal_asset(name):
        return send_from_directory(UNIVERSAL_UI,name)

    @app.route('/desktop/settings', methods=['GET', 'POST'])
    def desktop_settings():
        if request.method == 'POST':
            values = request.get_json(silent=True) or {}
            if values.get('mode', settings['mode']) not in ('local', 'server'):
                return jsonify(error='Ungültiger Datenbankmodus.'), 400
            import re
            if values.get('theme',settings.get('theme','system')) not in ('system','light','dark'):
                return jsonify(error='Ungültige Darstellung.'),400
            if values.get('accent') is not None and not re.fullmatch(r'#[a-fA-F0-9]{6}',str(values['accent'])):
                return jsonify(error='Ungültige Akzentfarbe.'),400
            if 'ui_scale' in values and (isinstance(values['ui_scale'],bool) or values['ui_scale'] not in (90,95,100)):return jsonify(error='Bitte 90, 95 oder 100 Prozent wählen.'),400
            if 'pdf_name_template' in values and (not isinstance(values['pdf_name_template'],str) or len(values['pdf_name_template'])>160):return jsonify(error='Ungültige Dateinamen-Vorlage.'),400
            if values.get('local_database'):
                from myoffice.erp.storage import get_database
                if mode!='local' or not get_database(str(values['local_database'])):
                    return jsonify(error='Lokale Datenbank nicht gefunden.'),400
            remote=values.get('connection')
            if remote is not None:
                if not isinstance(remote,dict):return jsonify(error='Ungültige Verbindung.'),400
                from urllib.parse import urlsplit
                endpoint=urlsplit(str(remote.get('server_url','')))
                if endpoint.scheme not in ('http','https') or not endpoint.hostname or endpoint.username or endpoint.password or endpoint.query or endpoint.fragment:
                    return jsonify(error='Bitte eine gültige Serveradresse eingeben.'),400
                existing=json.loads(connection.read_text('utf-8')) if connection.exists() else {'program':'melibill'}
                for key in ('server_url','service_id','service_key','registry_id','import_id','database_id'):
                    if remote.get(key):existing[key]=str(remote[key]).strip()
                if not existing.get('service_id') or not existing.get('service_key'):
                    return jsonify(error='Verbindungskennung und Schlüssel fehlen.'),400
                temporary=connection.with_suffix('.tmp');temporary.write_text(json.dumps(existing,indent=2),'utf-8');temporary.chmod(0o600);temporary.replace(connection)
            if 'ribbon_density' in values and values['ribbon_density'] not in ('auto','large','compact'):
                return jsonify(error='Ungültige Ribbon-Größe.'), 400
            save_settings({key:values[key] for key in ('mode','theme','accent','local_database','pdf_name_template','ui_scale','ribbon_density') if key in values})
        remote=json.loads(connection.read_text('utf-8')) if connection.exists() else {}
        return jsonify(mode=mode,nextMode=settings['mode'],localDatabase=settings.get('local_database','main'),theme=settings.get('theme','system'),data=str(data),connection={key:remote.get(key,'') for key in ('server_url','service_id','registry_id','import_id','database_id')},hasKey=bool(remote.get('service_key')))

    @app.route('/desktop/databases',methods=['GET','POST'])
    def desktop_databases():
        if mode!='local':return jsonify(error='Nur im lokalen Modus verfügbar.'),409
        from myoffice.erp.storage import list_databases,create_database
        if request.method=='POST':
            name=str((request.get_json(silent=True) or {}).get('name','')).strip()
            if not name or len(name)>120:return jsonify(error='Bitte einen Datenbanknamen mit maximal 120 Zeichen eingeben.'),400
            values=request.get_json(silent=True) or {}
            if not isinstance(values.get('sample_data',False),bool):return jsonify(error='Ungültiger Datenbanktyp.'),400
            info=create_database(name,sample_data=values.get('sample_data') is True)
            save_settings({'local_database':info.id,'mode':'local'})
        return jsonify(databases=[{'id':db.id,'name':db.name} for db in list_databases()],selected=settings.get('local_database','main'),active=os.environ.get('MYOFFICE_LOCAL_DATABASE','main'))

    @app.post('/desktop/pdf/render')
    def desktop_pdf_render():
        import base64
        from myoffice.erp.print_service import pdf_from_preview
        values=request.get_json(silent=True) or {}
        try:
            result=pdf_from_preview(values.get('html'))
            return jsonify(data=base64.b64encode(result).decode('ascii'))
        except ValueError as error:return jsonify(error=str(error)),400
        except Exception:
            app.logger.exception('Desktop-PDF konnte nicht erstellt werden')
            return jsonify(error='Die PDF konnte nicht erstellt werden.'),500

    @app.before_request
    def desktop_guard():
        if request.endpoint == 'intranet_company_emails':
            return None  # The server-local integration checks its own credentials.
        if request.path=='/' and request.method=='GET':
            return __import__('flask').redirect('/erp')
        if request.method not in ('GET','HEAD','OPTIONS'):
            origin = request.headers.get('Origin')
            if origin and origin != request.host_url.rstrip('/'):
                return jsonify(error='Fremder Anfrageursprung.'),403
            if request.headers.get('X-Desktop-Token') != token:
                return jsonify(error='Desktop-Anfrage konnte nicht bestätigt werden.'),403
        if '/databases/' in request.path and (request.method=='DELETE' or request.path.endswith('/delete-api')):
            return jsonify(error='Datenbanken können in der Desktop-Anwendung nicht gelöscht werden.'),403
        if mode=='local' and any(part in request.path for part in ('/users','/roles','/change-password')):
            return jsonify(error='Im lokalen Modus gibt es keine Programmanmeldung oder Benutzerverwaltung.'),403
        if mode=='local' and request.path in ('/api/v1/account/interface-scale','/api/v1/account/browser','/api/v1/account/editor-columns'):
            name=request.path.rsplit('/',1)[-1]
            field={'interface-scale':'scale','browser':'browser','editor-columns':'widths'}[name]
            default={'scale':'normal','browser':'auto','widths':{}}[field]
            params=request.get_json(silent=True) or {} if request.method=='PUT' else request.args
            key='local-'+name+(':'+str(params.get('doc_type',''))+':'+str(params.get('variant','')) if name=='editor-columns' else '')
            if request.method=='PUT':
                save_settings({key:params.get(field,default)})
            return jsonify(ok=True,**{field:settings.get(key,default)})
        if mode=='local' and request.path=='/api/v1/central-database':
            return jsonify(ok=True,local=True,data=str(data/'local'))

    @app.after_request
    def desktop_ui(response):
        if response.mimetype=='text/css' and not request.path.startswith(('/desktop/', '/shared/ui/', '/universal/ui/')):
            response.direct_passthrough=False
            import re
            css=re.sub(r'@charset[^;]+;', '', response.get_data(as_text=True))
            response.set_data('@layer legacy {\n'+css+'\n}')
        if response.mimetype=='text/html':
            response.direct_passthrough=False
            html=response.get_data(as_text=True)
            config=json.dumps({'mode':mode,'token':token,'theme':settings.get('theme','system'),'accent':settings.get('accent'),'pdfNameTemplate':settings.get('pdf_name_template'),'uiScale':settings.get('ui_scale',100),'ribbonDensity':settings.get('ribbon_density')})
            assets='<script src="/desktop/assets/native-parent.js"></script><script>window.myofficeDesktop='+config+';</script><script src="/desktop/assets/desktop.js"></script><script src="/desktop/assets/workspace-tabs.js"></script><script src="/desktop/assets/document-pages.js"></script><script src="/desktop/assets/beleg-design.js"></script>'
            html=html.replace('<html lang="de"','<html class="dui-root" data-app="invoicepy" data-desktop-mode="'+mode+'" lang="de"')
            html=html.replace('<head>','<head>'+assets)
            html=html.replace('</head>','<link rel="stylesheet" href="/desktop/assets/dui.css"><link rel="stylesheet" href="/desktop/assets/desktop.css"><link rel="stylesheet" href="/desktop/assets/dui-theme.css"><link rel="stylesheet" href="/desktop/assets/beleg-design.css"></head>')
            html=html.replace('</body>','<script src="/desktop/assets/dialogs.js"></script><script src="/desktop/assets/components.js"></script></body>')
            html=html.replace('</head>','<link rel="stylesheet" href="/shared/ui/application.css"><link rel="stylesheet" href="/universal/ui/ribbon-density.css"></head>')
            if program=='erp':html=html.replace('</body>','<script src="/universal/ui/ribbon-density.js"></script><script src="/shared/ui/close-controller.js"></script><script src="/desktop/assets/erp-close.js"></script></body>')
            response.set_data(html)
        response.headers['X-Content-Type-Options']='nosniff'
        return response
    return app


def main(program='erp'):
    if program!='erp':raise ValueError('Dieser Programmstart ist ausschließlich für die Warenwirtschaft.')
    import webview
    if sys.platform == 'win32':
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('Davice2468.Abrechnungskaiser')
    if len(sys.argv)>2 and sys.argv[1]=='--restart-helper':
        from .restart import wait_process
        import subprocess
        wait_process(sys.argv[2]);subprocess.Popen([sys.executable],close_fds=True);return

    if '--data-dir' in sys.argv:os.environ['MYOFFICE_DESKTOP_DATA']=sys.argv[sys.argv.index('--data-dir')+1]
    data=Path(os.environ.get('MYOFFICE_DESKTOP_DATA') or Path(os.environ.get('LOCALAPPDATA',Path.home()))/'MyOffice')
    data.mkdir(parents=True,exist_ok=True)
    from myoffice.shared.persistence import WorkspaceInstance
    lock_dir=data/'.instances'/program;lock_dir.mkdir(parents=True,exist_ok=True)
    instance=WorkspaceInstance(lock_dir)
    if not instance.owned:
        instance.focus_existing();instance.close();return
    from .workplace import Workplace
    startup=Workplace(data);startup.configure_backups()
    try:startup.backups.apply_pending()
    except Exception as error:
        logging.exception('Wiederherstellung wurde abgebrochen; vorheriger Stand bleibt aktiv')
        marker=data/'pending-restore.json'
        if marker.exists():marker.replace(data/('restore-failed-'+__import__('uuid').uuid4().hex+'.json'))
        startup.write('restore-result.json',{'ok':False,'error':str(error)})
    logging.basicConfig(filename=str(data/'desktop.log'),level=logging.INFO,encoding='utf-8')
    try:
        app=create_app(data, mode='local' if '--local' in sys.argv else 'server' if '--server' in sys.argv else None,program=program)
    except Exception:
        logging.exception('MyOffice konnte nicht initialisiert werden')
        # Keep connection failures recoverable without silently opening another DB.
        from flask import Flask
        app=Flask(__name__)
        recovery_token=secrets.token_urlsafe(32)
        recovery_settings=load_settings(data)
        from .workplace import register
        register(app,data,recovery_settings,recovery_token)
        @app.get('/')
        def recovery_home():return unavailable()
        @app.get('/desktop/assets/<path:name>')
        def recovery_asset(name):
            from myoffice.shared.assets import desktop_asset
            directory,asset=desktop_asset(WEB,name)
            return send_from_directory(directory,asset)
        @app.get('/shared/ui/<path:name>')
        def recovery_common(name):
            from myoffice.shared.assets import UI
            return send_from_directory(UI,name)
        @app.route('/desktop/settings',methods=['GET','POST'])
        def recovery_settings_route():
            if request.method=='POST':
                if request.headers.get('X-Desktop-Token')!=recovery_token:return jsonify(error='Ungültige Desktop-Anfrage.'),403
                values=request.get_json(silent=True) or {}
                if isinstance(values.get('connection'),dict):
                    from urllib.parse import urlsplit
                    fields=values['connection'];connection=data/'melidb-connection.json'
                    existing=json.loads(connection.read_text('utf-8')) if connection.exists() else {'program':'melibill'}
                    for key in ('server_url','service_id','service_key','registry_id','import_id','database_id'):
                        if fields.get(key):existing[key]=str(fields[key]).strip()
                    endpoint=urlsplit(existing.get('server_url',''))
                    if endpoint.scheme not in ('http','https') or not endpoint.hostname or endpoint.username or endpoint.password or endpoint.query or endpoint.fragment or not existing.get('service_id') or not existing.get('service_key'):
                        return jsonify(error='Serveradresse, Verbindungskennung und Schlüssel prüfen.'),400
                    connection.write_text(json.dumps(existing,indent=2),'utf-8');connection.chmod(0o600)
                if values.get('mode') in ('server','local'):recovery_settings['mode']=values['mode']
                if values.get('theme') in ('system','light','dark'):recovery_settings['theme']=values['theme']
                (data/'desktop.json').write_text(json.dumps(recovery_settings),'utf-8')
            connection=data/'melidb-connection.json';remote=json.loads(connection.read_text('utf-8')) if connection.exists() else {}
            return jsonify(mode='server',nextMode=recovery_settings['mode'],data=str(data),connection={key:remote.get(key,'') for key in ('server_url','service_id','registry_id','import_id','database_id')},hasKey=bool(remote.get('service_key')))
        @app.get('/erp')
        def unavailable():
            config=json.dumps(dict(mode='server',token=recovery_token,theme=recovery_settings.get('theme','system')))
            return '<!doctype html><html class="dui-root" data-theme="dark"><head><meta charset="utf-8"><script>window.myofficeDesktop='+config+';</script><script src="/desktop/assets/desktop.js"></script><script src="/desktop/assets/workspace-tabs.js"></script><script src="/desktop/assets/document-pages.js"></script><script src="/desktop/assets/beleg-design.js"></script><link rel="stylesheet" href="/desktop/assets/dui.css"><link rel="stylesheet" href="/desktop/assets/desktop.css"><link rel="stylesheet" href="/desktop/assets/dui-theme.css"><link rel="stylesheet" href="/desktop/assets/beleg-design.css"></head><body><main style="max-width:760px;padding:48px;margin:auto"><div id="databaseRecovery"></div><h1>Abrechnungskaiser konnte nicht starten</h1><p>Bitte die Datenbankverbindung prüfen. Es wurde keine lokale Ersatzdatenbank geöffnet.</p><p>In der Datenbankverwaltung können Sie den gewünschten lokalen Datenbestand oder die Serververbindung für den nächsten Start wählen.</p><p>Verbindung: melidb-connection.json im Ordner %LOCALAPPDATA%\\MyOffice. Details: desktop.log im selben Ordner.</p></main></body></html>'
    if not any(getattr(handler,'__name__','')=='desktop_ui' for handler in app.after_request_funcs.get(None, [])):
        @app.after_request
        def recovery_close_ui(response):
            if response.mimetype=='text/html':
                response.direct_passthrough=False
                html=response.get_data(as_text=True)
                if '/shared/ui/close-controller.js' not in html:
                    html=html.replace('</head>','<link rel="stylesheet" href="/shared/ui/application.css"></head>')
                    html=html.replace('</body>','<script src="/desktop/assets/dialogs.js"></script><script src="/shared/ui/close-controller.js"></script><script src="/desktop/assets/erp-close.js"></script></body>')
                    response.set_data(html)
            return response
    @app.after_request
    def add_update_controls(response):
        if response.mimetype == 'text/html' and request.path == '/erp':
            response.direct_passthrough = False
            html = response.get_data(as_text=True)
            response.set_data(html.replace('</body>', '<script src="/desktop/assets/updates.js"></script></body>'))
        return response

    if '--smoke-test' in sys.argv:
        client=app.test_client();response=client.get('/erp');assert response.status_code==200
        result=dict(program='erp',ok=True,documents_loaded='myoffice.documents.main' in sys.modules)
        if '--result' in sys.argv:Path(sys.argv[sys.argv.index('--result')+1]).write_text(json.dumps(result),'utf-8')
        instance.close();return
    server=create_server(app,host='127.0.0.1',port=0,threads=6)
    threading.Thread(target=server.run,daemon=True).start()

    from myoffice.shared.printing import PdfActions

    from .native_actions import WorkplaceActions

    from .updates import UpdateActions

    class Bridge(PdfActions, WorkplaceActions, UpdateActions):
        allowed=False
        pending=False
        lock=threading.Lock()
        def cancel_close(self):
            with self.lock:self.pending=False
        def approve_close(self,restart=False,update=False,rollback=False):
            if restart or update or rollback:
                import subprocess
                environment=dict(os.environ)
                for key in ('MYOFFICE_DESKTOP_MODE','MYOFFICE_LOCAL_DATABASE','MYOFFICE_CONNECTION_FILE'):environment.pop(key,None)
                if update:
                    args = self.update_command()
                elif rollback:
                    raise ValueError('Die vorherige Version liegt weiterhin im Installationsordner.')
                elif getattr(sys,'frozen',False):args=[sys.executable,'--restart-helper',str(os.getpid())]
                else:
                    interpreter=Path(sys.executable).with_name('pythonw.exe')
                    if not interpreter.exists():interpreter=Path(sys.executable)
                    args=[str(interpreter),str(Path(__file__).with_name('restart.py')),str(os.getpid()),str(interpreter),str(ROOT/'start.py')]
                subprocess.Popen(args,env=environment,close_fds=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            self.allowed=True
            def destroy_all():
                for child in list(self.windows):
                    child.destroy()
                window.destroy()
            threading.Thread(target=destroy_all,daemon=True).start()
            return True

    bridge=Bridge(data,lambda:window)
    bridge.workplace=app.extensions['workplace']
    app.config['PDF_ACTIONS']=bridge
    webview.settings['ALLOW_DOWNLOADS']=True
    window=webview.create_window('Abrechnungskaiser',f'http://127.0.0.1:{server.effective_port}/erp',width=1440,height=940,min_size=(1000,680),maximized=True,js_api=bridge)
    app.config['MYOFFICE_WINDOW']=window
    from myoffice.shared.window import bind_close
    bind_close(window,bridge)
    stop_backups=threading.Event()
    def automatic_backups():
        while not stop_backups.wait(60):
            try:bridge.workplace.auto_backup()
            except Exception:logging.exception('Automatische Gesamtsicherung fehlgeschlagen')
    threading.Thread(target=automatic_backups,daemon=True).start()

    try:webview.start(gui='edgechromium',private_mode=False,storage_path=str(data/'webview-erp'),icon=str(ROOT / 'myoffice' / 'erp' / 'static' / 'favicon.ico'))
    finally:stop_backups.set();server.close();instance.close()


if __name__=='__main__':main()
