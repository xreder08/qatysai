import time,io,zipfile
from datetime import datetime
from xml.etree import ElementTree as ET
from test_schedule import prepare
from test_portal import enter,account
from conftest import login
from app.attendance import LOCAL_TZ

def test_report_closed_lessons_corrections_scope_and_safe_excel(rig,jpg,monkeypatch):
    c,state,gid,pid,cid,base,plan=prepare(rig,jpg,monkeypatch)
    day=datetime.fromtimestamp(base,LOCAL_TZ).strftime('%Y-%m-%d')
    query=f'group_id={gid}&start={day}&end={day}'
    assert c.get('/api/attendance/report?'+query).json()['lessons']==0
    state['attendance'].observe(cid,[{'person_id':pid,'attendance_ok':True}],base+700)
    monkeypatch.setattr(time,'time',lambda:base+3601);state['attendance'].tick()
    data=c.get('/api/attendance/report?'+query).json()
    assert data['people'][0]['late']==1 and data['people'][0]['lessons']==1
    lid=data['rows'][0]['lesson_id']
    enter(c,'curator')
    assert c.post(f'/api/lessons/{lid}/persons/{pid}/correction',json={'status':'attended','reason':'Камера была недоступна'}).status_code==200
    assert c.get('/api/attendance/report?'+query).json()['people'][0]['attended']==1
    with state['store'].db() as db:db.execute('UPDATE persons SET name=? WHERE id=?',( '=HYPERLINK("<&")',pid))
    response=c.get('/api/attendance/report.xlsx?'+query)
    assert response.status_code==200 and response.headers['cache-control']=='no-store'
    with zipfile.ZipFile(io.BytesIO(response.content)) as z:
        for name in z.namelist():ET.fromstring(z.read(name))
        xml=ET.fromstring(z.read('xl/worksheets/sheet1.xml'))
        ns={'m':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
        assert not xml.findall('.//m:f',ns)
        assert any(t.text=='=HYPERLINK("<&")' for t in xml.findall('.//m:t',ns))
    assert c.get('/api/attendance/report?group_id=999&start='+day+'&end='+day).status_code==403
    assert c.get('/api/attendance/report?group_id='+str(gid)+'&start=wrong&end='+day).status_code==422
    assert c.get('/api/attendance/report?group_id='+str(gid)+'&start=2020-01-01&end=2026-01-01').status_code==422
    with state['store'].db() as db:db.execute('UPDATE persons SET expires=? WHERE id=?',(base,pid))
    assert c.get('/api/attendance/report?'+query).json()['people']==[]
    c.post('/api/auth/logout')
    assert c.get('/api/attendance/report.xlsx?'+query).status_code==401

def test_diagnostics_admin_only_stale_and_quality(rig,jpg,monkeypatch):
    c,state,gid,pid,cid,base,plan=prepare(rig,jpg,monkeypatch)
    endpoint=f'/api/cameras/{cid}/diagnostics'
    assert c.get(endpoint).json()['status']=='offline'
    state['latest'][cid]={'received_at':base,'faces':[{'track_id':1,'reason':'Размыто','quality':{'width_px':45,'brightness':10,'blur':1,'det_score':.3}}]}
    data=c.get(endpoint).json()
    assert data['status']=='attention' and len(data['faces'][0]['hints'])==4
    monkeypatch.setattr(time,'time',lambda:base+60)
    assert c.get(endpoint).json()['faces']==[]
    enter(c,'curator');assert c.get(endpoint).status_code==403
    c.post('/api/auth/logout');assert c.get(endpoint).status_code==401
