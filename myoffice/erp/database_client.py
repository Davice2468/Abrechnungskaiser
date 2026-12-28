"""Standalone MeliDB client. This file and its JSON config belong to the app."""
from __future__ import annotations
import base64,json,os,sqlite3,urllib.request,urllib.error,uuid,http.client,re,threading,time
from pathlib import Path
from types import SimpleNamespace

ROOT=Path(__file__).resolve().parent
CONFIG=Path(os.environ.get('MYOFFICE_CONNECTION_FILE',str(ROOT/'melidb-connection.json')))
INSTANCE=ROOT/'data'
_read_buffers={};_buffer_lock=threading.RLock()
def _quote(value):return '"'+value.replace('"','""')+'"'

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None


def configuration():
    try:return json.loads(CONFIG.read_text(encoding='utf-8'))
    except (OSError,ValueError) as exc:raise sqlite3.OperationalError('Datenbankserver ist noch nicht eingerichtet. Bitte Verbindungseinstellungen prüfen.') from exc


def encode(value):
    if isinstance(value,(bytes,bytearray,memoryview)):return {'__melidb_blob_base64__':base64.b64encode(bytes(value)).decode('ascii')}
    if isinstance(value,dict):return {k:encode(v) for k,v in value.items()}
    if isinstance(value,(tuple,list)):return [encode(v) for v in value]
    return value


def decode(value):
    if isinstance(value,dict) and set(value)=={'__melidb_blob_base64__'}:return base64.b64decode(value['__melidb_blob_base64__'])
    return value


def request(path,body=None,config=None,binary=False,transport=None):
    started=time.monotonic()
    cfg=config or configuration();url=cfg['server_url'].rstrip('/')+path
    data=json.dumps(encode(body)).encode() if body is not None else None
    req=urllib.request.Request(url,data=data,headers={
        'Content-Type':'application/json','X-MeliDB-Service':cfg['service_id'],
        'X-MeliDB-Service-Key':cfg['service_key']})
    try:
        if transport is not None:
            from urllib.parse import urlsplit
            endpoint=urlsplit(url)
            transport.request('POST' if body is not None else 'GET',endpoint.path,data,dict(req.header_items()))
            response=transport.getresponse();raw=response.read()
            if response.status>=300:
                from io import BytesIO
                raise urllib.error.HTTPError(url,response.status,response.reason,response.headers,BytesIO(raw))
            return raw if binary else json.loads(raw)
        # Do not send internal database traffic through a desktop proxy.
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),_NoRedirect())
        with opener.open(req,timeout=40) as response:
            raw=response.read();return raw if binary else json.loads(raw)
    except urllib.error.HTTPError as exc:
        try:result=json.loads(exc.read());message=result.get('error','Datenbankanfrage fehlgeschlagen.')
        except (ValueError,UnicodeError):message='Datenbankserver hat die Anfrage abgelehnt.'
        kind=getattr(sqlite3,result.get('type','OperationalError'),sqlite3.OperationalError) if 'result' in locals() else sqlite3.OperationalError
        if not isinstance(kind,type) or not issubclass(kind,sqlite3.Error):kind=sqlite3.OperationalError
        raise kind(message) from exc
    except (OSError,ValueError) as exc:
        raise sqlite3.OperationalError('Datenbankserver nicht erreichbar. Der Vorgang wurde nicht automatisch wiederholt; bitte Verbindung prüfen.') from exc
    finally:
        if os.environ.get('MELIDB_TRACE_FILE') and time.monotonic()-started>.5:
            with open(os.environ['MELIDB_TRACE_FILE'],'a',encoding='utf-8') as trace:trace.write(path+' '+str(round(time.monotonic()-started,3))+'s\n')


class Row:
    def __init__(self,columns,values):self.columns=columns;self.values=tuple(decode(x) for x in values)
    def keys(self):return list(self.columns)
    def __getitem__(self,key):
        if isinstance(key,str):
            for i,name in enumerate(self.columns):
                if name.lower()==key.lower():return self.values[i]
            raise IndexError(key)
        return self.values[key]
    def __iter__(self):return iter(self.values)
    def __len__(self):return len(self.values)


class Cursor:
    def __init__(self,connection):self.connection=connection;self.description=None;self.rowcount=-1;self.lastrowid=None;self.rows=[];self.position=0
    def execute(self,sql,parameters=()):return self._run('execute',sql,parameters)
    def executemany(self,sql,parameters):return self._run('many',sql,list(parameters))
    def _run(self,operation,sql,parameters):
        d=self.connection._read(sql,parameters) if operation=='execute' else None
        if d is None:
            d=self.connection._call(operation,sql=sql,params=parameters)
            schema_or_transaction=re.match(r'\s*(CREATE|ALTER|DROP|BEGIN|SAVEPOINT|RELEASE|COMMIT|ROLLBACK|REINDEX|VACUUM)\b',sql,re.I)
            if d.get('changed') or schema_or_transaction:
                self.connection.write_mode=True
        columns=d['columns'];self.description=[(n,None,None,None,None,None,None) for n in columns] if columns else None
        self.rows=[Row(columns,r) if self.connection.row_factory is not None else tuple(decode(x) for x in r) for r in d['rows']]
        self.position=0;self.rowcount=d['rowcount'];self.lastrowid=d['lastrowid'];self.connection.in_transaction=d['in_transaction'];return self
    def fetchone(self):
        if self.position>=len(self.rows):return None
        row=self.rows[self.position];self.position+=1;return row
    def fetchall(self):rows=self.rows[self.position:];self.position=len(self.rows);return rows
    def fetchmany(self,size=1):rows=self.rows[self.position:self.position+size];self.position+=len(rows);return rows
    def __iter__(self):return self
    def __next__(self):
        row=self.fetchone()
        if row is None:raise StopIteration
        return row
    def close(self):self.rows=[]


class Connection:
    def __init__(self,path,**kwargs):
        self.path=database_path(path);self.database_id=self.path.database_id;self.row_factory=None;self.in_transaction=False;self.closed=False
        actor=None
        try:
            from flask import has_request_context,g,session
            if has_request_context():actor=(getattr(g,'erp_session',None) or {}).get('user_id') if hasattr(g,'erp_session') else session.get('user_id')
        except ImportError:pass
        self.config=configuration()  # A transaction always stays on one server.
        from urllib.parse import urlsplit
        endpoint=urlsplit(self.config['server_url'])
        self.http=(http.client.HTTPSConnection if endpoint.scheme=='https' else http.client.HTTPConnection)(endpoint.hostname,endpoint.port,timeout=40)
        opened=request('/api/v1/service/database/'+self.database_id+'/open',{'actor':actor},self.config,transport=self.http)
        self.key=opened['connection'];self.revision=opened['revision'];self.read_buffer=None;self.write_mode=False
    def _call(self,operation,**values):
        if self.closed:raise sqlite3.ProgrammingError('Datenbankverbindung bereits geschlossen.')
        try:return request('/api/v1/service/database/'+self.database_id+'/'+operation,dict(connection=self.key,**values),self.config,transport=self.http)
        except sqlite3.Error:
            if operation in ('execute','many'):self.in_transaction=True
            raise
    def _read(self,sql,parameters):
        # ERP reads remain on the configured MeliDB connection.
        return None
    def cursor(self):return Cursor(self)
    def execute(self,sql,parameters=()):return self.cursor().execute(sql,parameters)
    def executemany(self,sql,parameters):return self.cursor().executemany(sql,parameters)
    def executescript(self,script):
        pending=''
        for char in script:
            pending+=char
            if char==';' and sqlite3.complete_statement(pending):
                self.execute(pending);pending=''
        if pending.strip():self.execute(pending)
        return self.cursor()
    def commit(self):
        if self.in_transaction or self.write_mode:
            result=self._call('commit');self.revision=result['revision'];self.read_buffer=None
        self.in_transaction=False
        self.write_mode=False
    def rollback(self):
        if self.in_transaction or self.write_mode:
            result=self._call('rollback');self.revision=result['revision'];self.read_buffer=None
        self.in_transaction=False
        self.write_mode=False
    def close(self):
        if not self.closed:
            try:self._call('close')
            finally:self.closed=True;self.http.close();self.read_buffer=None
    def __enter__(self):return self
    def __exit__(self,kind,value,tb):self.rollback() if kind else self.commit()


class RemotePath:
    def __init__(self,identifier=None,kind=None):self.identifier=identifier;self.kind=kind
    @property
    def database_id(self):
        value=configuration()[self.kind+'_id'] if self.kind else self.identifier
        return str(uuid.UUID(str(value)))
    @property
    def name(self):return self.database_id+'.sqlite3'
    @property
    def parent(self):return DatabaseDirectory()
    @property
    def stem(self):return self.database_id
    def exists(self):return bool(self.stat())
    def is_file(self):return self.exists()
    def resolve(self):return self
    def stat(self):
        d=request('/api/v1/service/database/'+self.database_id+'/stat',{})
        return SimpleNamespace(st_size=d['size'],st_mtime=d['mtime'])
    def __str__(self):return 'melidb://'+self.database_id


class DatabaseDirectory:
    name='Datenbankserver'
    def __truediv__(self,value):return database_path(value)
    def mkdir(self,**kwargs):pass
    def exists(self):request('/api/v1/service/info');return True
    def is_dir(self):return self.exists()
    def __str__(self):return configuration()['server_url']+'/ Datenbanken'


def database_path(value):
    if isinstance(value,RemotePath):return value
    text=str(value).removeprefix('melidb://') if hasattr(str,'removeprefix') else str(value).replace('melidb://','',1)
    return RemotePath(Path(text).stem)


def connect(path,**kwargs):return Connection(path,**kwargs)
def location(program,name):return RemotePath(kind='database' if name=='database' else name)
def program_directory(program):return Path(os.environ['MYOFFICE_DESKTOP_DATA'])/'server' if os.environ.get('MYOFFICE_DESKTOP_DATA') else ROOT/'data'
def check_password(c,user,password):
    if not user or not user['active']:return False
    return request('/api/v1/service/database/'+c.database_id+'/authenticate',{'username':user['username'],'password':password},c.config)['valid']
def connection_info(program):return [x for x in request('/api/v1/service/info')['databases'] if x['kind']=='database' and x['status']=='active']


def connection_settings():
    cfg=configuration()
    return {k:v for k,v in cfg.items() if k!='service_key'}


def test_connection(values):
    cfg=configuration();candidate=dict(cfg)
    for key in ('server_url','service_id','service_key'):
        if values.get(key):candidate[key]=str(values[key]).strip()
    from urllib.parse import urlsplit
    parsed=urlsplit(candidate['server_url'])
    if parsed.scheme not in ('http','https') or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError('Bitte eine vollständige Serveradresse mit http:// oder https:// eingeben.')
    info=request('/api/v1/service/info',config=candidate)
    if info['program']!=cfg['program']:raise ValueError('Diese Verbindung gehört zu einem anderen Programmtyp.')
    return candidate,info


def save_connection(values):
    cfg,info=test_connection(values)
    databases=[d['id'] for d in info['databases'] if d['kind']=='database' and d['status']=='active']
    desired=values.get('database_id') or cfg.get('database_id')
    if cfg['program']=='melibill' and desired and desired not in databases:
        raise ValueError('Die gewählte Datenbank gehört nicht zu dieser Verbindung. Bitte die neue Verbindung testen und eine freigegebene Datenbank auswählen.')
    for kind in ('registry','import'):
        options=[d['id'] for d in info['databases'] if d['kind']==kind and d['status']=='active']
        if cfg['program']=='melibill' and not options:raise ValueError('Die ERP-Systemdatenbanken sind für diese Verbindung nicht vollständig freigegeben.')
        if options:cfg[kind+'_id']=options[0]
    temporary=CONFIG.with_suffix('.tmp')
    fd=os.open(str(temporary),os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600)
    with os.fdopen(fd,'w',encoding='utf-8') as f:json.dump(cfg,f,indent=2)
    os.replace(temporary,CONFIG)
    return info


def bind_database(program,database_id,slot=None):
    if program!='melibill':raise ValueError('Diese Anwendung unterstützt nur MyOffice-Datenbanken.')
    if database_id not in [d['id'] for d in connection_info(program)]:raise ValueError('Datenbank nicht freigegeben.')
    c=connect(location(program,'registry'))
    try:c.execute('UPDATE databases SET filename=? WHERE id=?',(database_id+'.sqlite3',slot));c.commit()
    finally:c.close()


class Backup:
    def __init__(self,dbid,data):self.database_id=dbid;self.name=data['name'];self.size=data['size'];self.mtime=data['mtime']
    def stat(self):return SimpleNamespace(st_size=self.size,st_mtime=self.mtime)
    def download(self):return request('/api/v1/service/database/'+self.database_id+'/backup/'+self.name,binary=True)


def backup_database(path):
    dbid=database_path(path).database_id
    return Backup(dbid,request('/api/v1/service/database/'+dbid+'/backups',{}))
def list_backups(path):
    dbid=database_path(path).database_id
    return [Backup(dbid,x) for x in request('/api/v1/service/database/'+dbid+'/backups')['backups']]


def change_password(connection, username, old_password, new_password):
    return request('/api/v1/service/database/'+connection.database_id+'/change-password',
        dict(username=username,old_password=old_password,new_password=new_password),connection.config)

# Desktop-only local persistence; the server edition keeps its original adapter.
if os.environ.get('MYOFFICE_DESKTOP_MODE') == 'local':
    from myoffice.desktop.local_database import install
    install(globals())
