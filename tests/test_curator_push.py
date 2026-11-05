import json,time
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat
from app.push import PushService,b64
from test_schedule import prepare
from test_alerts import notices
from test_portal import enter
from conftest import login

def subscribe(rig):
    c,state,engine,s=rig
    s.push_enabled=True;state['push']=PushService(state['store'],s);deliveries=[]
    state['push'].sender=lambda subscription,payload:(deliveries.append(payload) or 201)
    key=ec.generate_private_key(ec.SECP256R1()).public_key().public_bytes(Encoding.X962,PublicFormat.UncompressedPoint)
    sub={'endpoint':'https://fcm.googleapis.com/wp/synthetic-test','keys':{'p256dh':b64(key),'auth':b64(b'0123456789abcdef')}}
    return sub,deliveries

def test_late_push_once_only_for_own_curator_and_no_short_absence(rig,jpg,monkeypatch):
    c,state,gid,pid,cid,base,plan=prepare(rig,jpg,monkeypatch);sub,deliveries=subscribe(rig)
    enter(c,'curator');assert c.post('/api/push/subscribe',json=sub).status_code==200
    for second in range(0,701,10):state['attendance'].observe(cid,[],base+second)
    monkeypatch.setattr(time,'time',lambda:base+701)
    state['attendance'].observe(cid,[{'person_id':pid,'attendance_ok':True}],base+701)
    state['attendance'].observe(cid,[{'person_id':pid,'attendance_ok':True}],base+702)
    assert len(notices(state,'late'))==1
    state['push'].flush();state['push'].flush()
    assert len(deliveries)==2 and {p['title'] for p in deliveries}=={'QatysAI · Пришёл на занятие','QatysAI · Опоздание'}
    assert any('11 мин' in p['body'] for p in deliveries)
    for second in range(710,800,10):state['attendance'].observe(cid,[],base+second)
    assert not notices(state,'long_absence')
    login(c);assert c.get('/api/push/config').status_code==403
    assert c.post('/api/push/subscribe',json=sub).status_code==403
    c.post('/api/auth/logout');assert c.get('/api/push/config').status_code==401

def test_second_lesson_missing_without_entrance_camera_and_resolves(rig,jpg,monkeypatch):
    c,state,gid,pid,cid,base,plan=prepare(rig,jpg,monkeypatch)
    next_plan={**plan,'title':'Вторая пара','start':'10:10','end':'11:10'}
    assert c.post('/api/schedules',json=next_plan).status_code==200
    state['attendance'].observe(cid,[{'person_id':pid,'attendance_ok':True}],base+5)
    next_start=base+4200
    for second in range(0,911,10):state['attendance'].observe(cid,[],next_start+second)
    monkeypatch.setattr(time,'time',lambda:next_start+910);state['attendance'].tick();state['attendance'].tick()
    missing=notices(state,'missed_next_lesson');assert len(missing)==1
    assert 'Вторая пара' in missing[0]['message'] and 'уход из колледжа не подтверждён' in missing[0]['message']
    state['attendance'].observe(cid,[{'person_id':pid,'attendance_ok':True}],next_start+911)
    assert notices(state,'missed_next_lesson')[0]['resolved_at']==next_start+911

def test_push_scope_revocation_read_resolution_and_ssrf_block(rig,jpg,monkeypatch):
    c,state,gid,pid,cid,base,plan=prepare(rig,jpg,monkeypatch);sub,deliveries=subscribe(rig)
    enter(c,'curator')
    assert c.post('/api/push/subscribe',json={**sub,'endpoint':'https://127.0.0.1:8443/health'}).status_code==422
    assert c.post('/api/push/subscribe',json=sub).status_code==200
    with state['store'].db() as db:
        lesson=state['attendance'].sync_schedule(db,gid,base)
        state['attendance'].notice(db,lesson,pid,'long_absence',0,'Тестовое длительное отсутствие',base)
    row=notices(state,'long_absence')[0]
    assert c.post(f'/api/attendance/notifications/{row["id"]}/read').status_code==200
    state['push'].flush();assert deliveries==[]
    with state['store'].db() as db:
        state['attendance'].notice(db,lesson,pid,'long_absence',1,'Тестовый эпизод 2',base)
        db.execute('DELETE FROM user_groups')
    state['push'].flush();assert deliveries==[]
    assert c.post('/api/push/unsubscribe',json={'endpoint':sub['endpoint']}).status_code==200
    with state['store'].db() as db:assert db.execute('SELECT COUNT(*) FROM push_subscriptions').fetchone()[0]==0

def test_offline_camera_does_not_claim_lateness(rig,jpg,monkeypatch):
    c,state,gid,pid,cid,base,plan=prepare(rig,jpg,monkeypatch)
    state['attendance'].observe(cid,[{'person_id':pid,'attendance_ok':True}],base+800)
    assert not notices(state,'late')


def test_real_webpush_encrypts_payload_without_network_or_redirects(rig,monkeypatch):
    import requests
    c,state,engine,s=rig;sub,_=subscribe(rig);captured=[]
    class Transport:
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def post(self,url,data=None,headers=None,**kwargs):
            captured.append((url,data,headers,kwargs));response=requests.Response();response.status_code=201;return response
    monkeypatch.setattr(requests,'Session',Transport)
    payload={'title':'QatysAI','body':'Synthetic student late','tag':'synthetic'}
    assert state['push'].send(sub,payload)==201
    url,data,headers,options=captured[0]
    assert url==sub['endpoint'] and b'Synthetic student late' not in data
    assert headers['content-encoding']=='aes128gcm' and options['allow_redirects'] is False


def test_push_endpoint_expiry_stops_delivery_and_cleanup_cascades(rig,jpg,monkeypatch):
    c,state,gid,pid,cid,base,plan=prepare(rig,jpg,monkeypatch);sub,deliveries=subscribe(rig)
    enter(c,'curator');c.post('/api/push/subscribe',json=sub)
    state['push'].sender=lambda subscription,payload:410
    with state['store'].db() as db:
        lesson=state['attendance'].sync_schedule(db,gid,base)
        state['attendance'].notice(db,lesson,pid,'long_absence',0,'Синтетический тест',base)
    state['push'].flush()
    with state['store'].db() as db:
        assert db.execute('SELECT active FROM push_subscriptions').fetchone()[0]==0
        assert db.execute('SELECT status FROM push_jobs').fetchone()[0]=='failed'
    state['store'].delete_person(pid)
    with state['store'].db() as db:assert db.execute('SELECT COUNT(*) FROM push_jobs').fetchone()[0]==0


def test_admin_push_test_inbox_scope_and_delivery(rig,jpg,monkeypatch):
    c,state,gid,pid,cid,base,plan=prepare(rig,jpg,monkeypatch);sub,deliveries=subscribe(rig)
    enter(c,'curator');c.post('/api/push/subscribe',json=sub)
    with state['store'].db() as db:uid=db.execute("SELECT id FROM users WHERE login='curator'").fetchone()[0]
    assert c.post(f'/api/accounts/{uid}/push-test').status_code==403
    login(c)
    before=c.get('/api/events').json()
    result=c.post(f'/api/accounts/{uid}/push-test');assert result.status_code==200 and result.json()['push_devices']==1
    assert c.post(f'/api/accounts/{uid}/push-test').status_code==429
    assert c.get('/api/events').json()==before
    state['push'].flush();assert len(deliveries)==1 and 'Проверка уведомлений' in deliveries[0]['body']
    enter(c,'curator');portal=c.get('/api/portal').json();messages=[n for n in portal['notifications'] if n.get('source')=='admin']
    assert len(messages)==1 and portal['unread']==1
    assert c.post('/api/curator/messages/'+str(messages[0]['id'])+'/read').status_code==200
    assert c.get('/api/portal').json()['unread']==0
    c.post('/api/auth/logout');assert c.post(f'/api/accounts/{uid}/push-test').status_code==401


def test_admin_test_without_push_subscription_still_reaches_inbox(rig,jpg,monkeypatch):
    c,state,gid,pid,cid,base,plan=prepare(rig,jpg,monkeypatch)
    with state['store'].db() as db:uid=db.execute("SELECT id FROM users WHERE login='curator'").fetchone()[0]
    response=c.post(f'/api/accounts/{uid}/push-test');assert response.status_code==200 and response.json()['push_devices']==0
    enter(c,'curator');assert c.get('/api/portal').json()['notifications'][0]['source']=='admin'


def test_foreign_room_notifies_own_curator_without_false_attendance(rig,jpg,monkeypatch):
    c,state,gid,pid,cid,base,plan=prepare(rig,jpg,monkeypatch);sub,deliveries=subscribe(rig)
    enter(c,'curator');c.post('/api/push/subscribe',json=sub);login(c)
    other=c.post('/api/groups',json={'name':'Other'}).json()['id']
    c.patch(f'/api/cameras/{cid}/class',json={'group_id':other,'room':'Other room'})
    face={'person_id':pid,'observation_ok':True,'attendance_ok':False,'status':'recognized'}
    state['attendance'].observe(cid,[face],base+1);state['attendance'].observe(cid,[face],base+2)
    enter(c,'curator');messages=[n for n in c.get('/api/portal').json()['notifications'] if n['kind']=='wrong_room']
    assert len(messages)==1 and 'Other room' in messages[0]['message']
    with state['store'].db() as db:assert db.execute('SELECT COUNT(*) FROM attendance WHERE person_id=?',(pid,)).fetchone()[0]==0
    monkeypatch.setattr(time,'time',lambda:base+3)
    state['push'].flush();assert len(deliveries)==1 and deliveries[0]['title']=='QatysAI · Другой кабинет'
    with state['store'].db() as db:db.execute('DELETE FROM user_groups')
    assert not c.get('/api/portal').json()['notifications']


def test_never_seen_student_missing_notice_push_and_arrival_resolution(rig,jpg,monkeypatch):
    c,state,gid,pid,cid,base,plan=prepare(rig,jpg,monkeypatch);sub,deliveries=subscribe(rig)
    enter(c,'curator');c.post('/api/push/subscribe',json=sub)
    monkeypatch.setattr(time,'time',lambda:base+901);state['attendance'].tick()
    assert not notices(state,'lesson_missing')
    for second in range(0,911,10):state['attendance'].observe(cid,[],base+second)
    monkeypatch.setattr(time,'time',lambda:base+910);state['attendance'].tick();state['attendance'].tick()
    rows=notices(state,'lesson_missing');assert len(rows)==1
    assert 'не подтверждено' in rows[0]['message']
    assert any(n['kind']=='lesson_missing' for n in c.get('/api/portal').json()['notifications'])
    state['push'].flush();assert len(deliveries)==1 and deliveries[0]['title']=='QatysAI · Не появился на паре'
    state['attendance'].observe(cid,[{'person_id':pid,'attendance_ok':True}],base+911)
    assert notices(state,'lesson_missing')[0]['resolved_at']==base+911


def test_demo_absence_scoped_and_does_not_change_real_marks(rig,jpg,monkeypatch):
    c,state,gid,pid,cid,base,plan=prepare(rig,jpg,monkeypatch);sub,deliveries=subscribe(rig)
    enter(c,'curator');c.post('/api/push/subscribe',json=sub)
    assert c.post(f'/api/persons/{pid}/demo-absence').status_code==403
    login(c)
    with state['store'].db() as db:before=db.execute('SELECT COUNT(*) FROM attendance').fetchone()[0]
    response=c.post(f'/api/persons/{pid}/demo-absence');assert response.status_code==200 and response.json()['push_devices']==1
    assert c.post(f'/api/persons/{pid}/demo-absence').status_code==429
    state['push'].flush();assert len(deliveries)==1 and 'Сообщение администратора' in deliveries[0]['title']
    with state['store'].db() as db:assert db.execute('SELECT COUNT(*) FROM attendance').fetchone()[0]==before
    enter(c,'curator');assert any(n['kind']=='demo_absence' and 'Сообщение администратора' in n['message'] for n in c.get('/api/portal').json()['notifications'])


def test_dismiss_and_clear_notices_are_private_and_keep_attendance(rig,jpg,monkeypatch):
    from test_portal import account
    c,state,gid,pid,cid,base,plan=prepare(rig,jpg,monkeypatch);sub,deliveries=subscribe(rig)
    enter(c,'curator');c.post('/api/push/subscribe',json=sub);login(c)
    account(c,'teacher',[gid],'other.curator')
    c.post(f'/api/persons/{pid}/demo-absence')
    state['attendance'].observe(cid,[{'person_id':pid,'attendance_ok':True}],base)
    enter(c,'curator');feed=c.get('/api/portal').json();message=next(n for n in feed['notifications'] if n.get('source')=='admin')
    enter(c,'other.curator');assert c.delete('/api/curator/notifications/admin/'+str(message['id'])).status_code==404
    enter(c,'curator');assert c.delete('/api/curator/notifications/admin/'+str(message['id'])).status_code==200
    state['push'].flush();assert not any('Сообщение администратора' in x['title'] for x in deliveries)
    assert c.delete('/api/curator/notifications').status_code==200
    assert not c.get('/api/portal').json()['notifications']
    with state['store'].db() as db:assert db.execute('SELECT COUNT(*) FROM attendance').fetchone()[0]==1
    state['attendance'].observe(cid,[{'person_id':pid,'attendance_ok':True}],base+1)
    assert not c.get('/api/portal').json()['notifications']
    enter(c,'other.curator');assert len(c.get('/api/portal').json()['notifications'])==2
    login(c);assert c.delete('/api/curator/notifications').status_code==403
    c.post('/api/auth/logout');assert c.delete('/api/curator/notifications').status_code==401
