import time
from datetime import datetime
from app.attendance import LOCAL_TZ
from test_schedule import prepare
from test_alerts import notices
from test_curator_push import subscribe
from test_portal import enter


def lesson90(rig,jpg,monkeypatch):
    c,state,gid,pid,cid,base,plan=prepare(rig,jpg,monkeypatch)
    sid=c.get('/api/schedules').json()[0]['id']
    assert c.put(f'/api/schedules/{sid}',json={**plan,'end':'10:30'}).status_code==200
    state['attendance'].tick()
    return c,state,gid,pid,cid,base


def test_wait15_full90_notice_push_once_and_scoped(rig,jpg,monkeypatch):
    c,state,gid,pid,cid,base=lesson90(rig,jpg,monkeypatch)
    sub,deliveries=subscribe(rig);enter(c,'curator');c.post('/api/push/subscribe',json=sub)
    for seconds in range(0,900,10):state['attendance'].observe(cid,[],base+seconds)
    monkeypatch.setattr(time,'time',lambda:base+899);state['attendance'].tick()
    assert not notices(state,'lesson_missing') and not notices(state,'lesson_absence')
    state['attendance'].observe(cid,[],base+900)
    monkeypatch.setattr(time,'time',lambda:base+900);state['attendance'].tick()
    assert len(notices(state,'lesson_missing'))==1
    for seconds in range(910,5400,10):state['attendance'].observe(cid,[],base+seconds)
    monkeypatch.setattr(time,'time',lambda:base+5399);state['attendance'].tick()
    assert not notices(state,'lesson_absence')
    monkeypatch.setattr(time,'time',lambda:base+5401);state['attendance'].tick();state['attendance'].tick()
    final=notices(state,'lesson_absence');assert len(final)==1
    assert '90 мин' in final[0]['message'] and '09:00–10:30' in final[0]['message']
    assert 'Математика' in final[0]['message'] and notices(state,'lesson_missing')[0]['resolved_at']
    state['push'].flush();state['push'].flush()
    final_push=[p for p in deliveries if p['title']=='QatysAI · Не замечен за всю пару']
    assert len(final_push)==1
    assert c.get('/api/portal').json()['notifications'][0]['name']


def test_partial_outage_or_excuse_never_claims_full_lesson_absence(rig,jpg,monkeypatch):
    c,state,gid,pid,cid,base=lesson90(rig,jpg,monkeypatch)
    for seconds in range(0,601,10):state['attendance'].observe(cid,[],base+seconds)
    state['attendance'].observe(cid,[],base+5399)
    monkeypatch.setattr(time,'time',lambda:base+5401);state['attendance'].tick()
    assert not notices(state,'lesson_absence')
    with state['store'].db() as db:
        lid=db.execute('SELECT id FROM lessons WHERE group_id=?',(gid,)).fetchone()[0]
        db.execute('UPDATE lessons SET coverage_seconds=5399 WHERE id=?',(lid,))
    enter(c,'curator');c.post(f'/api/lessons/{lid}/persons/{pid}/correction',json={'status':'excused','reason':'Медицинская справка'})
    state['attendance'].tick();assert not notices(state,'lesson_absence')


def test_late_arrival_reports_timestamp_minutes_and_no_full_absence(rig,jpg,monkeypatch):
    c,state,gid,pid,cid,base=lesson90(rig,jpg,monkeypatch)
    for seconds in range(0,1201,10):state['attendance'].observe(cid,[],base+seconds)
    state['attendance'].observe(cid,[{'person_id':pid,'attendance_ok':True}],base+1201)
    assert len(notices(state,'late'))==1
    assert '20 мин' in notices(state,'late')[0]['message'] and '09:20:01' in notices(state,'late')[0]['message']
    for seconds in range(1210,5400,10):state['attendance'].observe(cid,[{'person_id':pid,'attendance_ok':True}],base+seconds)
    monkeypatch.setattr(time,'time',lambda:base+5401);state['attendance'].tick()
    assert not notices(state,'lesson_absence')


def test_editing_active_schedule_never_claims_whole_pair_absence(rig,jpg,monkeypatch):
    c,state,gid,pid,cid,base=lesson90(rig,jpg,monkeypatch)
    for seconds in range(0,1501,10):state['attendance'].observe(cid,[],base+seconds)
    monkeypatch.setattr(time,'time',lambda:base+1501)
    sid=c.get('/api/schedules').json()[0]['id']
    plan={'group_id':gid,'weekday':datetime.fromtimestamp(base,LOCAL_TZ).weekday(),'title':'Новая версия','room':'Lab','start':'09:00','end':'10:30'}
    assert c.put(f'/api/schedules/{sid}',json=plan).status_code==200
    state['attendance'].tick();assert not notices(state,'lesson_absence')
