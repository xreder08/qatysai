import time
import numpy as np
from conftest import login,camera,enrollment,vector
from app.vision import Face

def test_auth_cookie_logout_origin_and_rate_limit(rig):
    c,state,engine,s=rig
    assert c.get('/api/persons').status_code==401
    for _ in range(5):assert c.post('/api/auth/login',json={'login':'admin','password':'bad'}).status_code==401
    assert c.post('/api/auth/login',json={'login':'admin','password':'bad'}).status_code==429

def test_login_security_logout_and_no_device_admin(rig):
    c,state,engine,s=rig
    response=login(c);cookie=response.headers['set-cookie'].lower()
    assert all(flag in cookie for flag in ['httponly','secure','samesite=lax'])
    assert c.post('/api/groups',json={'name':'Group'},headers={'Origin':'https://evil.example'}).status_code==403
    assert c.get('/api/me').status_code==200
    cid,token,code=camera(c)
    assert c.post('/api/camera/activate',json={'code':code}).status_code==410
    assert c.post('/api/auth/logout').status_code==200
    assert c.get('/api/persons',headers={'Authorization':'Bearer '+token}).status_code==401

def test_atomic_enrollment_consent_quality_other_person_and_cancel(rig,jpg):
    c,state,engine,s=rig;login(c)
    data={'surname':'Тестов','first_name':'Иван','consent':False}
    assert c.post('/api/enroll/start',json=data).status_code==422
    data['consent']=True
    eid=c.post('/api/enroll/start',json=data).json()['enrollment_id']
    assert c.post('/api/enroll/'+eid+'/finish').status_code==422
    engine.rejection='В кадре должен быть один человек'
    assert 'один человек' in c.post('/api/enroll/'+eid+'/sample',content=jpg).json()['reason']
    assert not state['drafts'][eid]['samples']
    engine.rejection='';engine.proxy=0
    assert c.post('/api/enroll/'+eid+'/sample',content=jpg).status_code==200
    assert c.get('/api/persons').json()==[]
    engine.embedding=vector(1)
    r=c.post('/api/enroll/'+eid+'/sample',content=jpg)
    assert r.status_code==409 and 'другой человек' in r.json()['detail']
    assert eid not in state['drafts']
    assert c.get('/api/persons').json()==[]

def test_registration_duplicate_cache_events_group_and_delete(rig,jpg):
    c,state,engine,s=rig;login(c)
    group=c.post('/api/groups',json={'name':'ИС-21'}).json()['id']
    person=enrollment(c,engine,jpg,group_id=group)
    assert person['samples']==10 and person['expires']>time.time()+360*86400
    assert len(c.get('/api/persons').json())==1
    version=state['store'].version
    duplicate=enrollment(c,engine,jpg,name='Другой')
    assert duplicate['warnings'][0]['person_id']==person['id']
    assert state['store'].version>version
    assert state['store'].candidates(vector(),group)[0]['person_id']==person['id']
    cid,token,code=camera(c,group)
    engine.faces=[Face(np.array([10,10,110,110],np.float32),np.zeros((5,2)),.98,vector(),{'width_px':100,'det_score':.98,'blur':100,'brightness':120})]
    frame=lambda:c.post('/api/camera/frame',content=jpg,headers={'Authorization':'Bearer '+token})
    assert frame().json()['faces'][0]['status']=='uncertain'  # Duplicate in another group still requires a margin.
    assert c.delete('/api/persons/'+str(duplicate['id'])).status_code==200
    assert frame().json()['faces'][0]['status']=='confirming'
    assert frame().json()['faces'][0]['name']=='Тестов Иван'
    assert frame().json()['faces'][0]['status']=='recognized'
    events=c.get('/api/events').json()
    assert len(events)==1 and events[0]['name']=='Тестов Иван'
    assert c.post('/api/cameras/'+str(cid)+'/revoke').status_code==200
    assert frame().status_code==401
    assert c.delete('/api/persons/'+str(person['id'])).status_code==200
    assert state['store'].candidates(vector(),group)==[]
    assert c.get('/api/events').json()==[]
    with state['store'].db() as db:
        assert db.execute('SELECT COUNT(*) FROM embeddings WHERE person_id=?',(person['id'],)).fetchone()[0]==0

def test_busy_large_upload_and_expiration(rig,jpg):
    c,state,engine,s=rig;login(c);cid,token,code=camera(c)
    state['busy'].add(cid)
    assert c.post('/api/camera/frame',content=jpg,headers={'Authorization':'Bearer '+token}).status_code==409
    state['busy'].clear()
    s.max_bytes=10
    assert c.post('/api/camera/frame',content=jpg,headers={'Authorization':'Bearer '+token}).status_code==413
    s.max_bytes=6_000_000
    person=enrollment(c,engine,jpg)
    with state['store'].db() as db:db.execute('UPDATE persons SET expires=? WHERE id=?',(time.time()-1,person['id']))
    state['store'].cleanup()
    assert state['store'].candidates(vector())==[]
    assert c.get('/api/persons').json()==[]
    assert not list(s.data.glob('*.jpg')) and not list(s.data.glob('*.png'))

def test_other_group_has_identity_but_no_attendance(rig,jpg):
    c,state,engine,s=rig;login(c)
    group=c.post('/api/groups',json={'name':'Другая группа'}).json()['id']
    enrollment(c,engine,jpg)
    cid,token,code=camera(c,group)
    engine.faces=[Face(np.array([10,10,110,110]),np.zeros((5,2)),.98,vector(),{'width_px':100,'det_score':.98,'blur':100,'brightness':120})]
    for _ in range(3):
        result=c.post('/api/camera/frame',content=jpg,headers={'Authorization':'Bearer '+token}).json()
    face=result['faces'][0]
    assert face['person_id'] is not None and face['other_group'] and not face['attendance_ok']
    assert len(c.get('/api/events').json())==1
    with state['store'].db() as db:assert db.execute('SELECT COUNT(*) FROM attendance').fetchone()[0]==0
