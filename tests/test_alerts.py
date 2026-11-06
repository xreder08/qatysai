import time
from datetime import datetime
import numpy as np
from app.attendance import LOCAL_TZ
from app.vision import Face
from conftest import camera,login,vector
from test_schedule import prepare
from test_portal import account,enter


def notices(state,kind):
    with state['store'].db() as db:return [dict(r) for r in db.execute('SELECT * FROM attendance_notices WHERE kind=?',(kind,))]


def test_entry_no_class_requires_healthy_coverage_and_resolves(rig,jpg,monkeypatch):
    c,state,gid,pid,cid,base,plan=prepare(rig,jpg,monkeypatch)
    entrance,_,_=camera(c,gid)
    assert c.patch(f'/api/cameras/{entrance}/class',json={'role':'entrance','group_id':gid}).status_code==200
    with state['store'].db() as db:
        cam=db.execute('SELECT * FROM cameras WHERE id=?',(entrance,)).fetchone()
        assert cam['group_id'] is None and not cam['class_camera']
    state['attendance'].observe(entrance,[{'person_id':pid,'attendance_ok':False}],base)
    with state['store'].db() as db:assert db.execute('SELECT COUNT(*) FROM campus_visits').fetchone()[0]==0
    state['attendance'].observe(entrance,[{'person_id':pid,'attendance_ok':True}],base)
    monkeypatch.setattr(time,'time',lambda:base+901);state['attendance'].tick()
    assert notices(state,'entry_missing')==[]  # Offline class camera is not evidence.
    state['attendance'].observe(cid,[],base+901);state['attendance'].tick()
    assert notices(state,'entry_missing')==[]  # One frame is not ten minutes of evidence.
    for seconds in range(911,1512,10):state['attendance'].observe(cid,[],base+seconds)
    monkeypatch.setattr(time,'time',lambda:base+1511);state['attendance'].tick();state['attendance'].tick()
    rows=notices(state,'entry_missing');assert len(rows)==1 and rows[0]['resolved_at'] is None
    enter(c,'curator');feed=c.get('/api/portal').json();assert feed['unread']==1
    assert 'не подтверждено' in feed['notifications'][0]['message']
    assert c.put('/api/attendance/policy',json={}).status_code==403
    assert c.get('/api/attendance/statistics?group_id=999').status_code==404
    assert c.post(f'/api/attendance/notifications/{rows[0]["id"]}/read').status_code==200
    state['attendance'].observe(cid,[{'person_id':pid,'attendance_ok':True}],base+1512)
    assert notices(state,'entry_missing')[0]['resolved_at']==base+1512
    assert c.get('/api/portal').json()['unread']==1  # Arrival resolves absence, but adds a factual lateness notice.
    assert len(notices(state,'late'))==1


def test_long_absence_one_notice_per_episode_and_no_false_outage(rig,jpg,monkeypatch):
    c,state,gid,pid,cid,base,plan=prepare(rig,jpg,monkeypatch)
    state['attendance'].observe(cid,[{'person_id':pid,'attendance_ok':True}],base)
    state['attendance'].observe(cid,[],base+1800)
    assert notices(state,'long_absence')==[]
    for seconds in range(1810,2781,10):state['attendance'].observe(cid,[],base+seconds)
    assert len(notices(state,'long_absence'))==1
    state['attendance'].observe(cid,[{'person_id':pid,'attendance_ok':True}],base+2781)
    assert notices(state,'long_absence')[0]['resolved_at']==base+2781


def test_active_room_transfer_preserves_marks_and_pauses_alerts(rig,jpg,monkeypatch):
    c,state,gid,pid,cid,base,plan=prepare(rig,jpg,monkeypatch)
    state['attendance'].observe(cid,[{'person_id':pid,'attendance_ok':True}],base)
    sid=c.get('/api/schedules').json()[0]['id'];day=datetime.fromtimestamp(base,LOCAL_TZ).strftime('%Y-%m-%d')
    monkeypatch.setattr(time,'time',lambda:base+100)
    payload={'schedule_id':sid,'day':day,'room':'203','reason':'Перенос кабинета'}
    assert c.post('/api/schedule-exceptions',json=payload).status_code==200
    data=c.get(f'/api/attendance?group_id={gid}').json()
    assert data['lesson']['room']=='203' and data['lesson']['grace_until']==base+700
    assert data['people'][0]['first_seen']==base
    assert c.post('/api/schedule-exceptions',json={**payload,'start':'09:05'}).status_code==409
    # Old room no longer supplies attendance marks.
    state['attendance'].observe(cid,[{'person_id':pid,'attendance_ok':True}],base+110)
    assert c.get(f'/api/attendance?group_id={gid}').json()['people'][0]['last_seen']==base
    new_camera,_,_=camera(c,gid)
    c.patch(f'/api/cameras/{new_camera}/class',json={'group_id':gid,'role':'class','room':'203'})
    state['attendance'].observe(new_camera,[{'person_id':pid,'attendance_ok':True}],base+120)
    assert c.get(f'/api/attendance?group_id={gid}').json()['people'][0]['last_seen']==base+120
    assert not notices(state,'long_absence')


def test_rolling_lateness_summary_deduplicates_and_excludes_excused(rig,jpg,monkeypatch):
    c,state,gid,pid,cid,base,plan=prepare(rig,jpg,monkeypatch)
    sid=c.get('/api/schedules').json()[0]['id'];lids=[]
    with state['store'].db() as db:
        for day in range(3):
            start=base+day*86400
            current=db.execute('SELECT id FROM lessons WHERE schedule_id=? AND started_at=?',(sid,start)).fetchone()
            if current:
                lid=current['id'];db.execute('UPDATE lessons SET ended_at=?,evaluated_at=? WHERE id=?',(start+3600,start+3600,lid))
            else:lid=db.execute('INSERT INTO lessons(group_id,title,room,started_at,ended_at,evaluated_at,schedule_id,planned_end) VALUES(?,?,?,?,?,?,?,?)',(gid,'Тест','Lab',start,start+3600,start+3600,sid,start+3600)).lastrowid
            lids.append(lid);db.execute('INSERT INTO attendance(lesson_id,person_id,first_seen,last_seen) VALUES(?,?,?,?)',(lid,pid,start+700,start+3500))
    now=base+3*86400;monkeypatch.setattr(time,'time',lambda:now);state['attendance'].tick()
    state['attendance']._summary_minute=None;state['attendance'].tick()
    assert len(notices(state,'pattern'))==1
    enter(c,'curator');data=c.get(f'/api/attendance/statistics?group_id={gid}').json()
    assert data['people'][0]['late']==3 and data['people'][0]['late_minutes']==36
    assert c.post(f'/api/lessons/{lids[0]}/persons/{pid}/correction',json={'status':'excused','reason':'Уважительная причина'}).status_code==200
    state['attendance'].tick()
    assert notices(state,'pattern')[0]['resolved_at']==now
    assert c.get(f'/api/attendance/statistics?group_id={gid}').json()['people'][0]['excused']==1
    login(c);other=c.post('/api/groups',json={'name':'Чужая'}).json()['id'];account(c,'teacher',[other],'outsider');enter(c,'outsider')
    assert c.get(f'/api/attendance/statistics?group_id={gid}').status_code==403
    assert c.get('/api/portal').json()['notifications']==[]


def test_entrance_recognition_uses_entire_gallery(rig,jpg,monkeypatch):
    c,state,gid,pid,cid,base,plan=prepare(rig,jpg,monkeypatch)
    c.patch(f'/api/cameras/{cid}/class',json={'role':'entrance','group_id':gid})
    with state['store'].db() as db:assert db.execute('SELECT group_id FROM cameras WHERE id=?',(cid,)).fetchone()[0] is None
    # Camera role also prevents timetable-based narrowing.
    with state['store'].db() as db:cam=db.execute('SELECT * FROM cameras WHERE id=?',(cid,)).fetchone()
    assert state['attendance'].camera_group(cam,base) is None
    assert c.patch(f'/api/cameras/{cid}/class',json={'role':'bad'}).status_code==422


def test_offline_lessons_do_not_inflate_missing_statistics(rig,jpg,monkeypatch):
    c,state,gid,pid,cid,base,plan=prepare(rig,jpg,monkeypatch)
    sid=c.get('/api/schedules').json()[0]['id']
    with state['store'].db() as db:
        db.execute('UPDATE lessons SET ended_at=?,coverage_seconds=0 WHERE group_id=?',(base+3600,gid))
        for day in [1,2]:
            start=base+day*86400
            db.execute('INSERT INTO lessons(group_id,title,room,started_at,ended_at,evaluated_at,schedule_id,planned_end) VALUES(?,?,?,?,?,?,?,?)',(gid,'Тест','Lab',start,start+3600,start+3600,sid,start+3600))
    now=base+3*86400;monkeypatch.setattr(time,'time',lambda:now);state['attendance'].tick();login(c)
    row=c.get(f'/api/attendance/statistics?group_id={gid}').json()['people'][0]
    assert row['no_data']==3 and row['unconfirmed']==0 and not notices(state,'pattern')
    with state['store'].db() as db:db.execute('UPDATE lessons SET coverage_seconds=600 WHERE group_id=?',(gid,))
    state['attendance']._summary_minute=None;state['attendance'].tick()
    row=c.get(f'/api/attendance/statistics?group_id={gid}').json()['people'][0]
    assert row['unconfirmed']==3 and len(notices(state,'pattern'))==1
    assert 'не означают прогул' in notices(state,'pattern')[0]['message']


def test_bad_camera_view_and_cancelled_pair_never_raise_entry_alert(rig,jpg,monkeypatch):
    c,state,gid,pid,cid,base,plan=prepare(rig,jpg,monkeypatch)
    entrance,_,_=camera(c);c.patch(f'/api/cameras/{entrance}/class',json={'role':'entrance'})
    state['attendance'].observe(entrance,[{'person_id':pid,'attendance_ok':True}],base)
    for seconds in range(0,901,10):state['attendance'].observe(cid,[],base+seconds)
    state['attendance'].observe(cid,[{'person_id':pid,'attendance_ok':False,'reason':'Размыто'}],base+901)
    monkeypatch.setattr(time,'time',lambda:base+902);state['attendance'].tick()
    assert not notices(state,'entry_missing')
    sid=c.get('/api/schedules').json()[0]['id'];day=datetime.fromtimestamp(base,LOCAL_TZ).strftime('%Y-%m-%d')
    assert c.post('/api/schedule-exceptions',json={'schedule_id':sid,'day':day,'cancelled':True,'reason':'Отмена занятия'}).status_code==200
    state['attendance'].observe(cid,[],base+903);state['attendance'].tick()
    assert not notices(state,'entry_missing')
    assert c.get(f'/api/attendance?group_id={gid}').json()['lesson'] is None


def test_entrance_frame_endpoint_never_narrows_candidates(rig,jpg,monkeypatch):
    c,state,gid,pid,cid,base,plan=prepare(rig,jpg,monkeypatch)
    entrance,token,_=camera(c,gid);c.patch(f'/api/cameras/{entrance}/class',json={'role':'entrance'})
    engine=rig[2];engine.faces=[Face(np.array([10,10,110,110],np.float32),np.zeros((5,2),np.float32),.98,vector(),{'width_px':100,'det_score':.98,'blur':100,'brightness':120})]
    original=state['tracker'].update;seen=[]
    def track(camera_id,faces,group_id,**options):seen.append(group_id);return original(camera_id,faces,group_id,**options)
    monkeypatch.setattr(state['tracker'],'update',track)
    for _ in range(2):assert c.post('/api/camera/frame',content=jpg,headers={'Authorization':'Bearer '+token}).status_code==200
    assert seen==[None,None]
    with state['store'].db() as db:assert db.execute('SELECT person_id FROM campus_visits').fetchone()[0]==pid
