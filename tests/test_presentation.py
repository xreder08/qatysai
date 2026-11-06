import time
import numpy as np
from conftest import login,camera,enrollment
from test_portal import account,enter
from test_curator_push import subscribe
from app.vision import Face


def prepare(rig,jpg):
    c,state,engine,settings=rig;login(c)
    gid=c.post('/api/groups',json={'name':'146'}).json()['id']
    pid=enrollment(c,engine,jpg,'Показ',gid)['id']
    cid,token,_=camera(c,gid)
    uid=account(c,'teacher',[gid],'present.curator')['id']
    other=c.post('/api/groups',json={'name':'145'}).json()['id']
    account(c,'teacher',[other],'outside.curator')
    result=c.post('/api/presentation',json={'person_id':pid,'camera_id':cid,'title':'Алгебра'})
    assert result.status_code==200,result.text
    return c,state,engine,gid,pid,cid,uid,token,result.json()['id']


def frame(state,cid,key,pid=None):
    state['presentation'].observe(cid,[{'person_id':pid,'attendance_ok':True}] if pid else [],key)


def advance(c,key,minute):
    return c.post('/api/presentation/advance',json={'run_id':key,'minute':minute})


def test_absence15_90_inbox_push_scoped_idempotent_and_isolated(rig,jpg):
    c,state,engine,gid,pid,cid,uid,token,key=prepare(rig,jpg)
    sub,deliveries=subscribe(rig);enter(c,'present.curator');c.post('/api/push/subscribe',json=sub);login(c)
    assert advance(c,key,15).status_code==409
    frame(state,cid,key)
    assert not advance(c,key,14).json()['timeline']
    a=advance(c,key,15);assert a.status_code==200,a.text
    assert [n['kind'] for n in a.json()['timeline']]==['lesson_missing']
    b=advance(c,key,90);assert b.status_code==200,b.text
    assert [n['kind'] for n in b.json()['timeline']]==['lesson_missing','lesson_absence']
    assert b.json()['timeline'][0]['resolved']
    assert advance(c,key,90).status_code==200
    state['push'].flush()
    assert len(deliveries)==1 and 'Показ' in deliveries[0]['title'] and 'Алгебра' in deliveries[0]['body']
    with state['store'].db() as db:
        for table in ['lessons','attendance','attendance_notices','events','schedules']:
            assert db.execute(f'SELECT count(*) FROM {table}').fetchone()[0]==0
        assert db.execute('SELECT count(*) FROM curator_messages WHERE user_id=?',(uid,)).fetchone()[0]==2
        assert db.execute('SELECT count(*) FROM curator_messages WHERE user_id<>?',(uid,)).fetchone()[0]==0
    enter(c,'present.curator');notices=c.get('/api/portal').json()['notifications']
    assert len(notices)==2
    assert all('Ускоренный показ' in n['message'] for n in notices)
    assert any(n['resolved_at'] for n in notices)
    assert c.get('/api/presentation').status_code==403
    assert advance(c,key,90).status_code==403
    enter(c,'outside.curator');assert not c.get('/api/portal').json()['notifications']


def test_real_recognition_late_arrival_prevents_full_absence_and_writes_no_events(rig,jpg):
    c,state,engine,gid,pid,cid,uid,token,key=prepare(rig,jpg)
    frame(state,cid,key);assert advance(c,key,15).status_code==200
    # Actual production recognition endpoint and 2/3 confirmation, not a fake
    # button assigning a student's identity to a camera result.
    engine.faces=[Face(np.array([10,10,110,110],np.float32),np.zeros((5,2),np.float32),.98,
        engine.embedding.copy(),{'width_px':100,'det_score':.98,'blur':100,'brightness':120,'pose_proxy':0,'pitch_proxy':0})]
    for _ in range(3):
        r=c.post('/api/camera/frame',content=jpg,headers={'Authorization':'Bearer '+token})
        assert r.status_code==200,r.text
    status=c.get('/api/presentation').json()
    assert status['present'] and status['first_seen_minute']==15
    assert {'arrived','late'}<={n['kind'] for n in status['timeline']}
    assert any('15 мин' in n['message'] and '09:15:00' in n['message'] for n in status['timeline'] if n['kind']=='late')
    frame(state,cid,key)
    end=advance(c,key,90).json()
    assert not any(n['kind']=='lesson_absence' for n in end['timeline'])
    with state['store'].db() as db:
        assert not db.execute('SELECT 1 FROM events').fetchone()
        assert not db.execute('SELECT 1 FROM lessons').fetchone()
    assert c.delete('/api/presentation').status_code==200
    assert c.get('/api/presentation').json()=={'active':False}
    assert advance(c,key,15).status_code==409
    for _ in range(2):
        assert c.post('/api/camera/frame',content=jpg,headers={'Authorization':'Bearer '+token}).status_code==200
    with state['store'].db() as db:
        assert db.execute('SELECT 1 FROM events').fetchone()
        assert db.execute('SELECT 1 FROM lessons').fetchone()


def test_outage_quality_revocation_reset_and_expiration(rig,jpg,monkeypatch):
    c,state,engine,gid,pid,cid,uid,token,key=prepare(rig,jpg)
    state['presentation'].observe(cid,[{'reason':'Кадр размытый'}],key)
    assert advance(c,key,15).status_code==409
    frame(state,cid,key)
    state['presentation'].run['last_frame']-=30
    assert advance(c,key,15).status_code==409
    frame(state,cid,key)
    result=c.post('/api/presentation',json={'person_id':pid,'camera_id':cid,'title':'Новый показ'})
    assert result.status_code==200 and result.json()['id']!=key
    assert advance(c,key,90).status_code==409
    key=result.json()['id'];frame(state,cid,key)
    with state['store'].db() as db:db.execute('UPDATE cameras SET active=0 WHERE id=?',(cid,))
    assert advance(c,key,15).status_code==409
    state['presentation'].run['created']-=1201
    assert c.get('/api/presentation').json()=={'active':False}
    c.cookies.clear();assert c.get('/api/presentation').status_code==401
