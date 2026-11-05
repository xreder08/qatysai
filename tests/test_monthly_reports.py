import time,io,zipfile
from datetime import datetime
from pathlib import Path
from xml.etree import ElementTree as ET
from test_schedule import prepare
from test_portal import enter,account
from conftest import login
from app.attendance import LOCAL_TZ


def closed_lesson(rig,jpg,monkeypatch):
    c,state,gid,pid,cid,base,plan=prepare(rig,jpg,monkeypatch)
    state['attendance'].tick()
    monkeypatch.setattr(time,'time',lambda:base+5401)
    state['attendance'].tick()
    with state['store'].db() as db:
        lid=db.execute('SELECT id FROM lessons WHERE schedule_id IS NOT NULL ORDER BY id DESC').fetchone()['id']
        db.execute('UPDATE lessons SET ended_at=?,planned_end=? WHERE id=?',(base+5400,base+5400,lid))
    month=datetime.fromtimestamp(base,LOCAL_TZ).strftime('%Y-%m')
    return c,state,gid,pid,lid,base,month


def test_monthly_unknown_corrections_units_and_excel(rig,jpg,monkeypatch,tmp_path):
    c,state,gid,pid,lid,base,month=closed_lesson(rig,jpg,monkeypatch)
    q=f'group_id={gid}&month={month}'
    response=c.get('/api/attendance/monthly?'+q)
    assert response.status_code==200,response.text
    data=response.json();assert data['totals']==dict(missed=0,excused=0,unexcused=0,unknown=2)
    enter(c,'curator')
    url=f'/api/lessons/{lid}/persons/{pid}/correction'
    for status,expected in [('absent',(2,0,2,0)),('excused',(2,2,0,0)),('attended',(0,0,0,0)),('late',(0,0,0,0)),('auto',(0,0,0,2))]:
        assert c.post(url,json={'status':status,'reason':'Проверено куратором'}).status_code==200
        data=c.get('/api/attendance/monthly?'+q).json()
        assert tuple(data['totals'].values())==expected
    data=c.get('/api/attendance/monthly?'+q+'&academic_minutes=60').json()
    assert data['totals']['unknown']==1.5
    with state['store'].db() as db:db.execute('UPDATE persons SET name=? WHERE id=?',('=HYPERLINK("<&")',pid))
    response=c.get('/api/attendance/monthly.xlsx?'+q+'&specialty=Computer+science&course=2')
    assert response.status_code==200,response.text
    assert response.headers['cache-control']=='no-store'
    ns={'m':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
    with zipfile.ZipFile(io.BytesIO(response.content)) as z:
        for name in z.namelist():
            if name.endswith(('.xml','.rels')):ET.fromstring(z.read(name))
        xml=ET.fromstring(z.read('xl/worksheets/sheet1.xml'))
        assert any(t.text=='=HYPERLINK("<&")' for t in xml.findall('.//m:t',ns))
        assert xml.find('.//m:c[@r="AK5"]/m:v',ns).text=='2.0'
        assert xml.find('.//m:c[@r="AK5"]/m:f',ns).text.startswith('SUM(')
        assert any(t.text=='?' for t in xml.findall('.//m:t',ns))
    c.post('/api/auth/logout');assert c.get('/api/attendance/monthly.xlsx?'+q).status_code==401


def test_monthly_scope_validation_empty_and_retention(rig,jpg,monkeypatch):
    c,state,gid,pid,lid,base,month=closed_lesson(rig,jpg,monkeypatch)
    q=f'group_id={gid}&month={month}'
    for extra in ['&month=2026-13','&academic_minutes=30','&course=9']:
        assert c.get('/api/attendance/monthly?'+q+extra).status_code==422
    empty=c.get(f'/api/attendance/monthly?group_id={gid}&month=2024-02').json()
    assert empty['day_count']==29 and empty['people']==[]
    response=c.get(f'/api/attendance/monthly.xlsx?group_id={gid}&month=2024-02')
    assert response.status_code==200
    with zipfile.ZipFile(io.BytesIO(response.content)) as z:
        xml=ET.fromstring(z.read('xl/worksheets/sheet1.xml'))
        ns={'m':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
        # Leap February: day 29 visible, days 30 and 31 hidden; totals still visible.
        columns={int(c.get('min')):c for c in xml.findall('m:cols/m:col',ns)}
        assert columns[31].get('hidden')!='1'
        assert columns[32].get('hidden')==columns[33].get('hidden')=='1'
        assert columns[34].get('hidden')!='1'
    login(c);other=c.post('/api/groups',json={'name':'Restricted'}).json()['id']
    account(c,'teacher',[other],'other');enter(c,'other')
    assert c.get('/api/attendance/monthly?'+q).status_code==403
    login(c);account(c,'parent',[pid],'parent');enter(c,'parent')
    assert c.get('/api/attendance/monthly.xlsx?'+q).status_code==403
    login(c)
    with state['store'].db() as db:db.execute('UPDATE persons SET expires=? WHERE id=?',(base,pid))
    assert c.get('/api/attendance/monthly?'+q).json()['people']==[]


def test_monthly_no_retroactive_or_unscheduled_absence(rig,jpg,monkeypatch):
    c,state,gid,pid,lid,base,month=closed_lesson(rig,jpg,monkeypatch)
    q=f'group_id={gid}&month={month}'
    with state['store'].db() as db:db.execute('UPDATE persons SET consent_at=? WHERE id=?',(base+1,pid))
    assert c.get('/api/attendance/monthly?'+q).json()['totals']['unknown']==0
    with state['store'].db() as db:
        db.execute('UPDATE persons SET consent_at=? WHERE id=?',(base,pid))
        db.execute('UPDATE person_memberships SET started_at=? WHERE person_id=?',(base+1,pid))
    assert c.get('/api/attendance/monthly?'+q).json()['totals']['unknown']==0
    with state['store'].db() as db:
        db.execute('UPDATE person_memberships SET started_at=? WHERE person_id=?',(base,pid))
        db.execute('UPDATE lessons SET schedule_id=NULL WHERE id=?',(lid,))
    data=c.get('/api/attendance/monthly?'+q).json()
    assert data['untimed_records']==1 and data['totals']['unknown']==0
