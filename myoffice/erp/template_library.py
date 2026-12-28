"""Reversible template revisions inside each ERP database."""
import json
from datetime import datetime,timezone
from flask import g,jsonify,request
from . import document_design as design

FIELDS=('name','applies_to','intro_text','payment_text','skonto_text','footer_text','intro_text_en','payment_text_en','skonto_text_en','footer_text_en','is_default','active')

def schema(con):
    con.execute('CREATE TABLE IF NOT EXISTS office_template_versions(id INTEGER PRIMARY KEY AUTOINCREMENT,scope TEXT NOT NULL,target TEXT NOT NULL,created_at TEXT NOT NULL,actor TEXT NOT NULL,payload TEXT NOT NULL)')

def capture(con,scope,target,profile=None):
    schema(con);payload={}
    if scope=='preset':
        row=con.execute('SELECT * FROM document_presets WHERE id=?',(int(target),)).fetchone()
        if not row:return
        payload={'preset':dict(row),'texts':design.template_texts(con,target),'profile':profile or design.read(con,'design/preset/'+str(target)) or dict(design.DEFAULT)}
    elif scope=='global':payload={'profile':profile or design.read(con,'design/global') or dict(design.DEFAULT)}
    else:return
    encoded=json.dumps(payload,ensure_ascii=False,sort_keys=True)
    last=con.execute('SELECT payload FROM office_template_versions WHERE scope=? AND target=? ORDER BY id DESC LIMIT 1',(scope,str(target))).fetchone()
    if last and last[0]==encoded:return
    actor=(getattr(g,'erp_session',{}) or {}).get('display_name','') if g else ''
    con.execute('INSERT INTO office_template_versions(scope,target,created_at,actor,payload) VALUES(?,?,?,?,?)',(scope,str(target),datetime.now(timezone.utc).isoformat(),actor,encoded))

def register(erp):
    app=erp.app
    def resolve(con,p):
        scope=p.get('scope','preset');target=str(p.get('target','0'))
        if scope=='company':
            company=int(target);typ=p.get('doc_type','Rechnung')
            row=con.execute('SELECT id FROM document_presets WHERE name=?',(f'Unternehmen {company} · {typ}',)).fetchone()
            return 'preset',str(row[0]) if row else '0'
        if scope not in ('preset','global'):raise ValueError('Unbekannter Vorlagenbereich.')
        return scope,target if scope=='preset' else '0'

    @app.route('/api/v1/workplace/templates/<operation>',methods=['GET','POST'])
    @erp.api_auth_required
    def library(operation):
        p=request.get_json(silent=True) or request.args.to_dict();scope,target=resolve_for_request(p)
        if scope is None:return target
        con=erp._db()
        try:
            scope,target=resolve(con,p);schema(con)
            if operation=='history':
                return jsonify(versions=[{**dict(row),'payload':json.loads(row['payload'])} for row in con.execute('SELECT * FROM office_template_versions WHERE scope=? AND target=? ORDER BY id DESC LIMIT 50',(scope,target)).fetchall()])
            if operation=='impact':
                conditions=[];params=[]
                if p.get('scope')=='company':conditions.append('company_id=?');params.append(int(p['target']))
                typ=p.get('doc_type','Alle Belege')
                if typ!='Alle Belege':conditions.append('type=?');params.append(typ)
                clause=' WHERE '+' AND '.join(conditions) if conditions else ''
                rows=con.execute('SELECT status,COUNT(*) count FROM documents'+clause+' GROUP BY status',tuple(params)).fetchall()
                return jsonify(count=sum(r['count'] for r in rows),statuses=[dict(r) for r in rows])
            denied=erp._require_permission('companies.manage' if p.get('scope')=='company' else 'settings.manage')
            if denied:return denied
            if operation=='duplicate' and scope=='preset':
                row=con.execute('SELECT * FROM document_presets WHERE id=?',(int(target),)).fetchone()
                if not row:return jsonify(error='Vorlage nicht gefunden.'),404
                values=dict(row);base=values['name']+' – Kopie';name=base;number=2
                while con.execute('SELECT 1 FROM document_presets WHERE name=?',(name,)).fetchone():name=base+' '+str(number);number+=1
                values.update(name=name,is_default=0);fields=list(FIELDS)
                new=con.execute('INSERT INTO document_presets('+','.join(fields)+') VALUES('+','.join('?' for _ in fields)+')',tuple(values[k] for k in fields)).lastrowid
                design.save_template_texts(con,new,design.template_texts(con,target));design.save(con,'design/preset/'+str(new),design.read(con,'design/preset/'+target) or dict(design.DEFAULT),'future')
                capture(con,'preset',new);con.commit();return jsonify(ok=True,preset=dict(con.execute('SELECT * FROM document_presets WHERE id=?',(new,)).fetchone()))
            if operation=='restore':
                row=con.execute('SELECT payload FROM office_template_versions WHERE id=? AND scope=? AND target=?',(int(p.get('version',0)),scope,target)).fetchone()
                if not row:return jsonify(error='Vorlagenversion nicht gefunden.'),404
                payload=json.loads(row[0]);capture(con,scope,target)
                if scope=='preset':
                    current=con.execute('SELECT name FROM document_presets WHERE id=?',(int(target),)).fetchone();values=payload['preset'];values['name']=current['name']
                    # Preserve default assignment/name; restore content and layout.
                    fields=[key for key in FIELDS if key not in ('name','is_default')]
                    con.execute('UPDATE document_presets SET '+','.join(key+'=?' for key in fields)+' WHERE id=?',tuple(values[key] for key in fields)+(int(target),))
                    design.save_template_texts(con,target,payload.get('texts',{}))
                design.save(con,'design/'+scope+('/'+target if scope=='preset' else ''),design.validate(payload['profile']),p.get('apply','future'))
                if p.get('scope')=='company':design.save(con,f"design/company/{int(p['target'])}/{p.get('doc_type','Rechnung')}",design.validate(payload['profile']),p.get('apply','future'))
                erp._audit(con,'template-version-restored','settings',int(target),{'version':p['version'],'apply':p.get('apply','future')});con.commit();return jsonify(ok=True,payload=payload)
            return jsonify(error='Unbekannte Vorlagenfunktion.'),404
        except ValueError as error:con.rollback();return jsonify(error=str(error)),400
        finally:con.close()

    def resolve_for_request(p):
        denied=erp._require_any_permission('settings.manage','companies.manage')
        return (None,denied) if denied else (p.get('scope','preset'),str(p.get('target','0')))
