"""Confirmed observations notify own curators, independently of lesson attendance."""
import time
from conftest import camera, enrollment, login
from test_portal import account, enter
from test_curator_push import subscribe


def prepare(rig,jpg):
    c,state,engine,_=rig;login(c)
    own=c.post('/api/groups',json={'name':'Own'}).json()['id']
    other=c.post('/api/groups',json={'name':'Other'}).json()['id']
    pid=enrollment(c,engine,jpg,group_id=own)['id']
    cid,_,_=camera(c,other)
    account(c,'teacher',[own],'own.curator')
    account(c,'teacher',[other],'other.curator')
    account(c,'parent',[pid],'own.parent')
    return c,state,pid,cid,own,other


def test_sighting_notifies_own_curator_without_a_lesson_and_has_working_actions(rig,jpg):
    c,state,pid,cid,own,other=prepare(rig,jpg)
    assert state['store'].event(pid,cid,.9)
    assert not state['store'].event(pid,cid,.9)  # Existing event cooldown stays intact.
    enter(c,'own.curator');feed=c.get('/api/portal').json()
    notice=feed['notifications'][0]
    assert feed['unread']==1 and len(feed['notifications'])==1
    assert notice['kind']=='sighting' and notice['source']=='event' and notice['person_id']==pid
    assert notice['room']=='Lab' and 'ученика' in notice['message']
    with state['store'].db() as db:
        assert db.execute('SELECT COUNT(*) FROM attendance').fetchone()[0]==0
    assert c.post(f'/api/notifications/{notice["id"]}/read').status_code==200
    assert c.get('/api/portal').json()['unread']==0
    enter(c,'other.curator')
    assert c.get('/api/portal').json()['notifications']==[]
    assert c.post(f'/api/notifications/{notice["id"]}/read').status_code==404
    assert c.delete(f'/api/curator/notifications/event/{notice["id"]}').status_code==404
    enter(c,'own.parent')
    parent=c.get('/api/portal').json();assert len(parent['notifications'])==1
    enter(c,'own.curator')
    assert c.delete(f'/api/curator/notifications/event/{notice["id"]}').status_code==200
    assert c.get('/api/portal').json()['notifications']==[]


def test_continuous_observation_is_quiet_but_return_generates_new_notice(rig,jpg,monkeypatch):
    c,state,pid,cid,own,other=prepare(rig,jpg)
    now=time.time();clock=[now];monkeypatch.setattr(time,'time',lambda:clock[0])
    for offset in [0,61,122,183]:
        clock[0]=now+offset;assert state['store'].event(pid,cid,.9)
    enter(c,'own.curator');assert len(c.get('/api/portal').json()['notifications'])==1
    assert c.delete('/api/curator/notifications').status_code==200
    clock[0]=now+244;assert state['store'].event(pid,cid,.9)
    assert c.get('/api/portal').json()['notifications']==[]  # Dismissal does not restart spam.
    clock[0]=now+1145;assert state['store'].event(pid,cid,.9)
    assert len(c.get('/api/portal').json()['notifications'])==1


def test_sighting_push_retries_and_checks_current_scope(rig,jpg,monkeypatch):
    c,state,pid,cid,own,other=prepare(rig,jpg);sub,deliveries=subscribe(rig)
    now=time.time();clock=[now];monkeypatch.setattr(time,'time',lambda:clock[0])
    enter(c,'own.curator');assert c.post('/api/push/subscribe',json=sub).status_code==200
    state['push'].sender=lambda subscription,payload:503
    assert state['store'].event(pid,cid,.9)
    state['push'].flush()
    with state['store'].db() as db:
        job=db.execute('SELECT * FROM event_push_jobs').fetchone()
        assert job['status']=='pending' and job['attempts']==1
    state['push'].sender=lambda subscription,payload:(deliveries.append(payload) or 201)
    clock[0]=now+11;state['push'].flush();state['push'].flush()
    assert len(deliveries)==1 and deliveries[0]['title']=='QatysAI · Ученик замечен'
    clock[0]=now+912;assert state['store'].event(pid,cid,.9)
    with state['store'].db() as db:db.execute('DELETE FROM user_groups WHERE group_id=?',(own,))
    state['push'].flush();assert len(deliveries)==1
    assert c.get('/api/portal').json()['notifications']==[]
    state['store'].delete_person(pid)
    with state['store'].db() as db:assert db.execute('SELECT COUNT(*) FROM event_push_jobs').fetchone()[0]==0


def test_read_sighting_is_not_sent_as_push(rig,jpg):
    c,state,pid,cid,own,other=prepare(rig,jpg);sub,deliveries=subscribe(rig)
    enter(c,'own.curator');c.post('/api/push/subscribe',json=sub)
    assert state['store'].event(pid,cid,.9)
    notice=c.get('/api/portal').json()['notifications'][0]
    assert c.post(f'/api/notifications/{notice["id"]}/read').status_code==200
    state['push'].flush();assert deliveries==[]


def test_camera_arrival_has_one_card_and_one_push(rig,jpg):
    c,state,pid,cid,own,other=prepare(rig,jpg);sub,deliveries=subscribe(rig)
    enter(c,'own.curator');c.post('/api/push/subscribe',json=sub)
    login(c)
    assert c.patch(f'/api/cameras/{cid}/class',json={'group_id':own,'role':'class','room':'Lab'}).status_code==200
    assert state['store'].event(pid,cid,.9)
    state['attendance'].observe(cid,[{'person_id':pid,'attendance_ok':True,'observation_ok':True}])
    enter(c,'own.curator');feed=c.get('/api/portal').json()
    assert len(feed['notifications'])==1 and feed['notifications'][0]['kind']=='sighting'
    state['push'].flush()
    assert len(deliveries)==1 and deliveries[0]['title']=='QatysAI · Ученик замечен'
