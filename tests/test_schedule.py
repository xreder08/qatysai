import time
from datetime import datetime
from app.attendance import LOCAL_TZ,day_bounds
from conftest import login,camera,enrollment
from test_portal import account,enter

def prepare(rig,jpg,monkeypatch):
    now=time.time();dt=datetime.fromtimestamp(now,LOCAL_TZ);start,_=day_bounds(dt.strftime('%Y-%m-%d'))
    base=start+9*3600;monkeypatch.setattr(time,'time',lambda:base)
    c,state,engine,s=rig;login(c)
    gid=c.post('/api/groups',json={'name':'A'}).json()['id']
    pid=enrollment(c,engine,jpg,group_id=gid)['id'];cid,_,_=camera(c,gid)
    account(c,'teacher',[gid],'curator')
    plan={'group_id':gid,'weekday':dt.weekday(),'title':'Математика','room':'Lab','start':'09:00','end':'10:00'}
    assert c.post('/api/schedules',json=plan).status_code==200
    return c,state,gid,pid,cid,base,plan

def test_schedule_starts_ends_ignores_break_and_wrong_room(rig,jpg,monkeypatch):
    c,state,gid,pid,cid,base,plan=prepare(rig,jpg,monkeypatch)
    # Wrong room cannot supply evidence for this lesson.
    c.patch(f'/api/cameras/{cid}/class',json={'group_id':gid,'room':'Other'})
    state['attendance'].observe(cid,[{'person_id':pid,'attendance_ok':True}],base)
    assert c.get(f'/api/attendance?group_id={gid}').json()['people'][0]['first_seen'] is None
    c.patch(f'/api/cameras/{cid}/class',json={'group_id':gid,'room':'Lab'})
    state['attendance'].observe(cid,[{'person_id':pid,'attendance_ok':True}],base+700)
    row=c.get(f'/api/attendance?group_id={gid}').json()['people'][0]
    assert row['summary']=='late' and row['late_minutes']==11
    assert row['first_seen']==base+700
    state['attendance'].observe(cid,[{'person_id':pid,'attendance_ok':True}],base+710)
    assert c.get(f'/api/attendance?group_id={gid}').json()['people'][0]['first_seen']==base+700
    monkeypatch.setattr(time,'time',lambda:base+3601);state['attendance'].tick()
    state['attendance'].observe(cid,[],base+3601)
    data=c.get(f'/api/attendance?group_id={gid}').json()
    assert data['lesson']['ended_at']==base+3600 and data['people'][0]['absence_minutes']==0
    assert len(data['lessons'])==1

def test_conflicts_scope_corrections_and_history(rig,jpg,monkeypatch):
    c,state,gid,pid,cid,base,plan=prepare(rig,jpg,monkeypatch)
    assert c.post('/api/schedules',json={**plan,'start':'09:30'}).status_code==409
    assert c.post('/api/schedules',json={**plan,'start':'11:00','end':'10:00'}).status_code==422
    data=c.get(f'/api/attendance?group_id={gid}').json();lid=data['lesson']['id']
    enter(c,'curator')
    assert c.post('/api/schedules',json=plan).status_code==403
    url=f'/api/lessons/{lid}/persons/{pid}/correction'
    assert c.post(url,json={'status':'attended','reason':'Камера пропустила'}).status_code==200
    row=c.get(f'/api/attendance?group_id={gid}').json()['people'][0]
    assert row['summary']=='attended' and row['status']=='no_camera'
    assert c.get(f'/api/lessons/{lid}/corrections').json()[0]['actor']=='curator'
    assert c.post(url,json={'status':'auto','reason':'Вернуть данные камеры'}).status_code==200
    assert len(c.get(f'/api/lessons/{lid}/corrections').json())==2
    login(c);other=c.post('/api/groups',json={'name':'Other'}).json()['id']
    account(c,'teacher',[other],'other');enter(c,'other')
    assert c.get(f'/api/lessons/{lid}/corrections').status_code==403
    assert c.post(url,json={'status':'absent','reason':'test'}).status_code==403

def test_schedule_camera_uses_current_group_and_poor_view_pauses(rig,jpg,monkeypatch):
    c,state,gid,pid,cid,base,plan=prepare(rig,jpg,monkeypatch)
    c.patch(f'/api/cameras/{cid}/class',json={'group_id':None,'room':'Lab'})
    with state['store'].db() as db:cam=db.execute('SELECT * FROM cameras WHERE id=?',(cid,)).fetchone()
    assert state['attendance'].camera_group(cam,base)==gid
    assert state['attendance'].camera_group(cam,base+3600) is None
    state['attendance'].observe(cid,[{'person_id':pid,'attendance_ok':True}],base)
    state['attendance'].observe(cid,[{'person_id':pid,'attendance_ok':False,'reason':'Размыто'}],base+20)
    data=c.get(f'/api/attendance?group_id={gid}').json()
    assert not data['camera_online'] and data['people'][0]['absence_minutes']==0
