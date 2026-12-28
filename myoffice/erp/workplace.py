"""Authenticated cross-area search, references and optimistic record revisions."""
import hashlib
import json
import re
from flask import g,jsonify,request

TABLES={'company':('companies','companies'),'product':('products','products'),'document':('documents','invoices'),'order':('orders','orders'),'purchase':('purchase_orders','purchases')}
PATHS={'companies':'company','products':'product','documents':'document','orders':'order','purchases':'purchase'}

class Conflict(Exception):
    def __init__(self,current):self.current=current

def revision(con,table,record):
    row=con.execute('SELECT * FROM '+table+' WHERE id=?',(record,)).fetchone()
    if not row:return None
    return hashlib.sha256(json.dumps(dict(row),sort_keys=True,default=str).encode()).hexdigest()

def guard(con,table,record):
    expected=request.headers.get('If-Match')
    if not expected:return
    if not con.in_transaction:con.execute('BEGIN IMMEDIATE')
    current=revision(con,table,record)
    if current!=expected.strip('"'):raise Conflict(current)

def register(erp):
    app=erp.app
    @app.errorhandler(Conflict)
    def conflict(error):return jsonify(error='Dieser Datensatz wurde inzwischen geändert. Ihre Eingaben wurden nicht überschrieben.',code='RECORD_CONFLICT',revision=error.current),409

    @app.after_request
    def revisions(response):
        match=re.fullmatch(r'/api/v1/(companies|products|documents|orders|purchases)/(\d+)',request.path)
        if match and response.status_code==200 and response.is_json:
            entity=PATHS[match[1]];data=response.get_json();record=data.get(entity)
            if isinstance(record,dict):
                con=erp._db()
                try:record['_revision']=revision(con,TABLES[entity][0],int(match[2]))
                finally:con.close()
                response.set_data(json.dumps(data,ensure_ascii=False));response.headers['ETag']='"'+str(record['_revision'])+'"'
        return response

    @app.get('/api/v1/workplace/search')
    @erp.api_auth_required
    def search():
        query=request.args.get('q','')[:200].strip();needle='%'+query.replace('\\','\\\\').replace('%','\\%').replace('_','\\_')+'%';con=erp._db();result=[]
        try:
            specs=[('company','companies.view','name','number','companies'),('product','products.view','name','sku','products'),('order','orders.view','number','customer_reference','orders'),('purchase','purchasing.view','number','notes','purchase_orders')]
            permissions=g.erp_session.get('permissions',[])
            for entity,permission,title,extra,table in specs:
                if permission not in permissions:continue
                columns={r[1] for r in con.execute('PRAGMA table_info('+table+')')}
                if extra not in columns:extra=title
                for row in con.execute(f"SELECT id,{title} title,{extra} subtitle FROM {table} WHERE ({title} LIKE ? ESCAPE '\\' OR {extra} LIKE ? ESCAPE '\\') ORDER BY id DESC LIMIT 15",(needle,needle)).fetchall():
                    result.append({**dict(row),'entity':entity,'area':TABLES[entity][1],'database':g.erp_database.id})
            for row in con.execute("SELECT d.id,d.number title,d.type docType,c.name subtitle FROM documents d LEFT JOIN companies c ON c.id=d.company_id WHERE d.number LIKE ? ESCAPE '\\' OR c.name LIKE ? ESCAPE '\\' ORDER BY d.id DESC LIMIT 60",(needle,needle)).fetchall():
                if erp._document_permission(row['docType'],False) not in permissions:continue
                area={'Rechnung':'invoices','Lieferschein':'deliveries','Gutschrift':'credits','Mahnung':'reminders','Auftragsbestätigung':'orders'}.get(row['docType'],'invoices')
                result.append({**dict(row),'entity':'document','area':area,'database':g.erp_database.id})
            return jsonify(results=result[:80],database=g.erp_database.id)
        finally:con.close()

    @erp.api_auth_required
    def reference(p):
        entity=p.get('entity');record=int(p.get('record',0));con=erp._db()
        try:
            if str(p.get('database'))!=str(g.erp_database.id):return jsonify(error='Der Verweis gehört zu einer anderen Datenbank.'),409
            if entity not in TABLES:return jsonify(error='Unbekannter Datensatztyp.'),400
            table,area=TABLES[entity];row=con.execute('SELECT * FROM '+table+' WHERE id=?',(record,)).fetchone()
            if not row:return jsonify(error='Datensatz nicht gefunden.'),404
            permission=erp._document_permission(row['type'],False) if entity=='document' else {'company':'companies.view','product':'products.view','order':'orders.view','purchase':'purchasing.view'}[entity]
            denied=erp._require_permission(permission)
            if denied:return denied
            title=row['name'] if entity in ('company','product') else row['number']
            return {'database':g.erp_database.id,'entity':entity,'record':record,'title':title,'area':area,'docType':row['type'] if entity=='document' else None}
        finally:con.close()
    erp.workplace_reference=reference

    @erp.api_auth_required
    def remote_snapshots():
        denied=erp._require_permission('settings.manage')
        if denied:return denied
        from . import database_client
        config=database_client.configuration();ids={config.get(k) for k in ('registry_id','import_id','database_id') if config.get(k)}
        for info in database_client.connection_info('melibill'):ids.add(info['id'])
        return {key:database_client.backup_database(database_client.RemotePath(key)).download() for key in ids}
    erp.workplace_remote_snapshots=remote_snapshots
