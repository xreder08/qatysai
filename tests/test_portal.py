import pytest
from starlette.websockets import WebSocketDisconnect
from conftest import login,camera,enrollment,vector

def account(c,role,ids,login_name):
    payload={'login':login_name,'name':login_name,'role':role,'password':'test-recipient-only-123'}
    payload['person_ids' if role=='parent' else 'group_ids']=ids
    r=c.post('/api/accounts',json=payload)
    assert r.status_code==200,r.text
    return r.json()

def enter(c,name):
    c.cookies.clear()
    r=c.post('/api/auth/login',json={'login':name,'password':'test-recipient-only-123'})
    assert r.status_code==200,r.text

def test_scoped_notifications_roles_and_account_revocation(rig,jpg):
    c,state,engine,s=rig;login(c)
    group=c.post('/api/groups',json={'name':'A'}).json()['id']
    other_group=c.post('/api/groups',json={'name':'B'}).json()['id']
    a=enrollment(c,engine,jpg,'A',group)['id']
    engine.embedding=vector(1);b=enrollment(c,engine,jpg,'B',other_group)['id']
    cid,token,_=camera(c,group)
    teacher=account(c,'teacher',[group],'teacher.a')
    outsider=account(c,'teacher',[other_group],'teacher.b')
    assert c.post('/api/accounts',json={'login':'forbidden.admin','name':'A','role':'admin','group_ids':[group]}).status_code==422
    assert all('password' not in row for row in c.get('/api/accounts').json())
    lesson=c.post('/api/lessons',json={'group_id':group}).json()['id']
    state['attendance'].observe(cid,[{'person_id':a,'attendance_ok':True}])
    assert state['store'].event(a,cid,.9)
    enter(c,'teacher.a')
    feed=c.get('/api/portal').json()
    assert [p['id'] for p in feed['people']]==[a]
    assert feed['unread']==1 and len(feed['notifications'])==1
    assert feed['notifications'][0]['source']=='event'
    nid=feed['notifications'][0]['id']
    assert c.get('/api/persons').status_code==403
    assert c.get('/api/cameras').status_code==403
    assert c.post('/api/accounts',json={'login':'bad','name':'Bad','role':'teacher','group_ids':[group]}).status_code==403
    with pytest.raises(WebSocketDisconnect):
        with c.websocket_connect(f'wss://testserver/ws/cameras/{cid}/preview'):pass
    assert c.post(f'/api/notifications/{nid}/read').status_code==200
    assert c.get('/api/portal').json()['unread']==0
    teacher_cookie=c.cookies.get('ai_camera_session')
    enter(c,'teacher.b')
    assert c.get('/api/portal').json()['notifications']==[]
    assert c.get(f'/api/attendance?group_id={group}').status_code==403
    assert c.post(f'/api/lessons/{lesson}/end').status_code==403
    assert c.post(f'/api/notifications/{nid}/read').status_code==404
    c.cookies.clear();login(c)
    assert c.patch(f'/api/persons/{a}/group',json={'group_id':other_group}).status_code==200
    c.cookies.clear();c.cookies.set('ai_camera_session',teacher_cookie)
    assert c.get('/api/portal').json()['people']==[]
    assert c.get('/api/portal').json()['notifications']==[]
    assert c.get('/api/portal').json()['events']==[]
    c.cookies.clear();login(c)
    assert c.patch('/api/accounts/'+str(teacher['id'])+'/groups',json={'group_ids':[other_group]}).status_code==200
    c.cookies.clear();c.cookies.set('ai_camera_session',teacher_cookie)
    assert [p['id'] for p in c.get('/api/portal').json()['people']]==[a,b]
    assert c.patch('/api/accounts/'+str(teacher['id'])+'/groups',json={'group_ids':[group]}).status_code==403
    c.cookies.clear();login(c)
    assert c.delete(f'/api/accounts/{teacher["id"]}').status_code==200
    c.cookies.clear();c.cookies.set('ai_camera_session',teacher_cookie)
    assert c.get('/api/portal').status_code==401

def test_delete_camera_revokes_tokens_and_preserves_history(rig,jpg):
    c,state,engine,s=rig;login(c)
    pid=enrollment(c,engine,jpg)['id'];cid,token,code=camera(c)
    assert state['store'].event(pid,cid,.9)
    result=c.delete(f'/api/cameras/{cid}')
    assert result.status_code==200 and result.json()['events_preserved']
    assert c.get('/api/cameras').json()==[]
    assert len(c.get('/api/events').json())==1
    assert c.post('/api/camera/frame',content=jpg,headers={'Authorization':'Bearer '+token}).status_code==401
    assert c.post('/api/camera/activate',json={'code':code}).status_code==410
    assert c.delete(f'/api/cameras/{cid}').status_code==404
    assert not state['store'].event(pid,cid,.9)
    assert not state['previews'] and not state['latest']

def test_recipient_validation_and_expiry_remove_private_data(rig,jpg):
    c,state,engine,s=rig;login(c)
    group=c.post('/api/groups',json={'name':'A'}).json()['id'];pid=enrollment(c,engine,jpg,group_id=group)['id'];cid,_,_=camera(c,group)
    assert c.post('/api/accounts',json={'login':'curator','name':'A','role':'teacher','group_ids':[999]}).status_code==422
    account(c,'teacher',[group],'teacher.a')
    c.post('/api/lessons',json={'group_id':group})
    state['attendance'].observe(cid,[{'person_id':pid,'attendance_ok':True}])
    with state['store'].db() as db:db.execute('UPDATE persons SET expires=0 WHERE id=?',(pid,))
    assert state['store'].cleanup()==1
    enter(c,'teacher.a');feed=c.get('/api/portal').json()
    assert feed['people']==[] and feed['notifications']==[]
    with state['store'].db() as db:
        assert db.execute('SELECT COUNT(*) FROM embeddings').fetchone()[0]==0
        assert db.execute('SELECT COUNT(*) FROM attendance_notices').fetchone()[0]==0
        assert db.execute('SELECT COUNT(*) FROM attendance').fetchone()[0]==0
