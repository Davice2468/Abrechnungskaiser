"""Versioned corporate design stored inside the selected ERP database."""
import json
import math
import re

BLOCKS=('header','recipient','intro','reference','items','totals','conditions','footer')
DEFAULT={'font':'Arial','fontSize':10,'lineHeight':1.4,'color':'#20252e','accent':'#20252e','marginTop':14,'marginRight':16,'marginBottom':16,'marginLeft':16,'gap':4,'order':list(BLOCKS),'blocks':{}}

def validate(value):
    if not isinstance(value,dict):raise ValueError('Ungültiges Belegdesign.')
    out=dict(DEFAULT)
    font=str(value.get('font','Arial')).strip()
    if not re.fullmatch(r'[\w \-]{1,100}',font):raise ValueError('Ungültige Schriftart.')
    out['font']=font
    for key,low,high in [('fontSize',7,18),('lineHeight',1,2.5),('marginTop',8,40),('marginBottom',8,40),('marginLeft',8,40),('marginRight',8,40),('gap',0,15)]:
        number=float(value.get(key,DEFAULT[key]))
        if not math.isfinite(number) or not low<=number<=high:raise ValueError('Ungültiger Wert für '+key)
        out[key]=number
    for key in ('color','accent'):
        if not re.fullmatch(r'#[0-9a-fA-F]{6}',str(value.get(key,DEFAULT[key]))):raise ValueError('Ungültige Farbe.')
        out[key]=value.get(key,DEFAULT[key])
    order=value.get('order',list(BLOCKS))
    if not isinstance(order,list) or len(order)!=len(BLOCKS) or set(order)!=set(BLOCKS):raise ValueError('Die Reihenfolge muss jeden Belegblock genau einmal enthalten.')
    out['order']=[key for key in order if key!='footer']+['footer']
    out['blocks']={}
    for key,block in (value.get('blocks') or {}).items():
        if key not in BLOCKS or not isinstance(block,dict):raise ValueError('Ungültiger Belegblock.')
        width=float(block.get('width',100));offset=float(block.get('offset',0))
        if not math.isfinite(width+offset) or not 30<=width<=100 or not 0<=offset<=100-width:raise ValueError('Block liegt außerhalb des Blatts.')
        align=block.get('align','left')
        if align not in ('left','center','right'):raise ValueError('Ungültige Ausrichtung.')
        out['blocks'][key]={'width':width,'offset':offset,'align':align}
    return out

def read(con,key,document_id=None,purchase=False):
    row=con.execute('SELECT value FROM app_settings WHERE key=?',(key,)).fetchone()
    if not row:return None
    records=json.loads(row[0])
    if document_id is None:return records[-1]['profile']
    choices=[r for r in records if (int(document_id)>r.get('afterPurchases',0) if purchase else int(document_id)>r['after'])]
    return choices[-1]['profile'] if choices else None

def effective(con,document_id=None,company_id=None,doc_type='Rechnung',purchase_id=None):
    if purchase_id is not None:return read(con,'design/global',purchase_id,purchase=True) or dict(DEFAULT)
    if doc_type=='Bestellung':return read(con,'design/global') or dict(DEFAULT)
    if document_id:
        row=con.execute('SELECT company_id,type FROM documents WHERE id=?',(document_id,)).fetchone()
        if row:company_id,doc_type=row
    result=read(con,'design/global',document_id) or dict(DEFAULT)
    preset=None
    if company_id:
        field={'Rechnung':'invoice_preset_name','Lieferschein':'delivery_preset_name','Gutschrift':'credit_preset_name','Auftragsbestätigung':'order_confirmation_preset_name'}.get(doc_type,'document_preset_name')
        row=con.execute(f'SELECT {field},document_preset_name FROM companies WHERE id=?',(company_id,)).fetchone()
        if row:
            name=row[0] or row[1]
            preset=con.execute('SELECT id FROM document_presets WHERE name=? AND active=1',(name,)).fetchone() if name else None
    if not preset:
        preset=con.execute("SELECT id FROM document_presets WHERE active=1 AND is_default=1 AND applies_to IN (?, 'Alle Belege') ORDER BY CASE WHEN applies_to=? THEN 0 ELSE 1 END,id LIMIT 1",(doc_type,doc_type)).fetchone()
    if preset:result=read(con,'design/preset/'+str(preset[0]),document_id) or result
    if company_id:result=read(con,f'design/company/{int(company_id)}/{doc_type}',document_id) or result
    return result

def save(con,key,profile,apply):
    if apply not in ('future','all'):raise ValueError('Bitte den Anwendungsbereich wählen.')
    maximum=con.execute('SELECT COALESCE(MAX(id),0) FROM documents').fetchone()[0]
    purchase_maximum=con.execute('SELECT COALESCE(MAX(id),0) FROM purchase_orders').fetchone()[0]
    row=con.execute('SELECT value FROM app_settings WHERE key=?',(key,)).fetchone()
    versions=json.loads(row[0]) if row else []
    if apply=='all':versions=[{'after':0,'afterPurchases':0,'profile':profile}]
    else:
        versions=[v for v in versions if v['after']<maximum or v.get('afterPurchases',0)<purchase_maximum]
        versions.append({'after':maximum,'afterPurchases':purchase_maximum,'profile':profile})
    con.execute('INSERT INTO app_settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',(key,json.dumps(versions,ensure_ascii=False)))
    return maximum


def template_conditions(con,document_id=None,company_id=None,doc_type='Rechnung'):
    if document_id:
        row=con.execute('SELECT company_id,type FROM documents WHERE id=?',(document_id,)).fetchone()
        if row:company_id,doc_type=row
    if company_id and read(con,f'design/company/{int(company_id)}/{doc_type}',document_id):return True
    field={'Rechnung':'invoice_preset_name','Lieferschein':'delivery_preset_name','Gutschrift':'credit_preset_name','Auftragsbestätigung':'order_confirmation_preset_name'}.get(doc_type,'document_preset_name')
    row=con.execute(f'SELECT {field},document_preset_name FROM companies WHERE id=?',(company_id,)).fetchone() if company_id else None
    name=(row[0] or row[1]) if row else ''
    preset=con.execute('SELECT id FROM document_presets WHERE name=? AND active=1',(name,)).fetchone() if name else None
    if not preset:preset=con.execute("SELECT id FROM document_presets WHERE active=1 AND is_default=1 AND applies_to IN (?, 'Alle Belege') ORDER BY CASE WHEN applies_to=? THEN 0 ELSE 1 END,id LIMIT 1",(doc_type,doc_type)).fetchone()
    return bool(preset and read(con,'design/preset/'+str(preset[0]),document_id))


def template_texts(con,preset_id):
    row=con.execute('SELECT value FROM app_settings WHERE key=?',('template/texts/'+str(preset_id),)).fetchone()
    return json.loads(row[0]) if row else {}

def save_template_texts(con,preset_id,payload):
    values=template_texts(con,preset_id)
    for key in ('delivery_terms','delivery_terms_en'):
        if key in payload:values[key]=str(payload[key] or '')
    con.execute('INSERT INTO app_settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',('template/texts/'+str(preset_id),json.dumps(values,ensure_ascii=False)))
