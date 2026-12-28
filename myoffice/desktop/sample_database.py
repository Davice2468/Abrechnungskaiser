"""Populate only the temporary file of a newly created local test database."""
from contextlib import closing
import json
import sqlite3
from datetime import date, timedelta


def populate(path):
    today = date.today()
    now = today.isoformat()
    with closing(sqlite3.connect(path)) as con, con:
        con.execute('PRAGMA foreign_keys=ON')
        if con.execute('SELECT COUNT(*) FROM companies').fetchone()[0] or con.execute('SELECT COUNT(*) FROM products').fetchone()[0]:
            raise ValueError('Testdaten dürfen nur in einer neuen, leeren Datenbank angelegt werden.')
        con.execute("INSERT OR REPLACE INTO app_settings(key,value) VALUES('myoffice_sample_database','1')")
        addresses = []
        for i, name in enumerate(['Nordlicht Testtechnik', 'Sonnenhof Musterhandel', 'Waldrand Demoanlagen'], 1):
            company = con.execute('INSERT INTO companies(number,name,city,is_customer,is_supplier,notes,created_at) VALUES(?,?,?,?,?,?,?)', (f'TEST-{i:03}',name,'Musterstadt',1,int(i==3),'Fiktive Testfirma – keine echten Geschäftsdaten.',now)).lastrowid
            address = con.execute('INSERT INTO company_addresses(company_id,company_name,street,postal_code,city,is_default,is_billing,is_delivery) VALUES(?,?,?,?,?,1,1,1)', (company,name,f'Musterweg {i}','12345','Musterstadt')).lastrowid
            con.execute('UPDATE companies SET billing_address_id=?,delivery_address_id=? WHERE id=?',(address,address,company))
            con.execute('INSERT INTO company_contacts(company_id,name,email,is_default) VALUES(?,?,?,1)', (company,'Alex Muster',f'kontakt{i}@example.invalid'))
            addresses.append((company,address,name))
        products=[]
        for i,(name,price,stock) in enumerate([('Montagewinkel',12.5,100),('Steuermodul',149,24),('Verbindungskabel',8.9,75),('Wartungsstunde',85,0),('Gehäusesatz',49.5,12)],1):
            service=i==4
            product=con.execute('INSERT INTO products(sku,name,description,sales_price,purchase_price,stock,is_service,created_at) VALUES(?,?,?,?,?,?,?,?)',(f'TEST-ART-{i:03}',name,'Fiktiver Beispielartikel',price,round(price*.6,2),stock,int(service),now)).lastrowid
            if stock:
                con.execute('INSERT INTO stock_movements(product_id,created_at,movement_type,quantity,balance_after,reference,note) VALUES(?,?,?,?,?,?,?)',(product,now,'Eingang',stock,stock,'TEST-START','Fiktiver Anfangsbestand'))
            products.append((product,name,price))
        for i,kind in enumerate(['Rechnung','Lieferschein','Gutschrift'],1):
            company,address,name=addresses[i-1]
            product,title,price=products[i-1]
            net=round(price*2,2); tax=round(net*.19,2)
            snapshot=json.dumps({'name':name,'street':f'Musterweg {i}','postal_code':'12345','city':'Musterstadt','country':'Deutschland'},ensure_ascii=False)
            doc=con.execute('INSERT INTO documents(type,number,company_id,recipient_address_id,status,issue_date,due_date,net_total,tax_total,gross_total,intro_text,internal_note,recipient_snapshot_json,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)',(kind,f'TEST-{i:04}',company,address,'Entwurf',now,(today+timedelta(days=14)).isoformat(),net,tax,round(net+tax,2),'Dies ist ein fiktiver Testbeleg.','Nur für Testzwecke – nicht versenden.',snapshot,now)).lastrowid
            con.execute('INSERT INTO document_items(document_id,product_id,article_number,description,quantity,unit_price,tax_rate,position) VALUES(?,?,?,?,?,?,?,?)',(doc,product,f'TEST-ART-{i:03}',title,2,price,19,1))
