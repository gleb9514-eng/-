"""Проверка локального HTTP API на отдельной копии демонстрационной базы."""
from http.client import HTTPConnection
import json
import shutil
import sqlite3
import tempfile
import threading
import server as s


def test():
    original = s.db.DB_PATH
    with tempfile.TemporaryDirectory() as tmp, s.LocalServer(('127.0.0.1',0),s.Handler) as http:
        s.db.DB_PATH = shutil.copy(original,tmp)
        http.host = '127.0.0.1:%s'%http.server_port
        threading.Thread(target=http.serve_forever,daemon=True).start()

        def request(action, token='', error=False, **values):
            client = HTTPConnection(http.host, timeout=4)
            client.request('POST','/'+action,json.dumps(values),
                           {'Origin':'http://'+http.host,'X-Session':token})
            res = client.getresponse()
            body = res.read()
            client.close()
            assert res.status == (400 if error else 200),body[:300]
            return body if action=='backup' else json.loads(body)

        try:
            admin,client,relative,master,other = [
                request('login',phone='+7000000000'+str(n),password='1234')['key']
                for n in range(1,6)]
            request('login',phone='0',password='x',error=True)
            result=request('create',client,id=1,time='2099-12-01T10:00',address='Дом 2',note='Кран')
            k=result['orders'][0]['order_id']
            request('take',master,id=k)
            request('take',other,True,id=k)
            request('invoice',other,True,id=k,items=[])
            request('limits',relative,True,id=1,single=7000,daily=1000)
            request('limits',relative,id=1,single=3000,daily=5000)
            for price in (3200,1200):
                r=request('invoice',master,id=k,items=[dict(name='Кран',qty=1,price=price)])
                i=r['orders'][0]['invoice_id']
                request('pay',relative,True,id=k,bill=i)
                if price>3000:
                    request('yes',relative,True,id=k,bill=i)
                    request('no',relative,id=k,bill=i)
                else:
                    request('yes',relative,id=k,bill=i)
                    request('pay',relative,id=k,bill=i)
                    request('pay',relative,True,id=k,bill=i)
            assert request('state',client)['orders'][0]['status']=='paid'
            case=request('case',client,id=k,reason='Тест')['cases'][0]
            request('resolve',admin,id=case['dispute_id'],answer='Ответ')
            request('backup',client,True)
            c=sqlite3.connect(':memory:')
            c.deserialize(request('backup',admin))
            assert c.execute('pragma integrity_check').fetchone()[0]=='ok'
            assert not c.execute('pragma foreign_key_check').fetchall()
            c.close()
            print('OK')
        finally:
            http.shutdown()
            s.db.DB_PATH=original


if __name__=='__main__':
    test()
