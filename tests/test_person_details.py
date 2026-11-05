import time
from conftest import login,enrollment
from test_portal import account,enter


def test_details_registration_persistence_validation_and_scope(rig,jpg):
    c,state,engine,s=rig;login(c)
    gid=c.post('/api/groups',json={'name':'123'}).json()['id']
    fields={'student_phone':'+7 (700) 123-45-67','parent_phone':'+7 701 111 22 33','home_address':'  Тестовый город, дом 1  ','tax_id':'000000000001'}
    response=c.post('/api/enroll/start',json={'surname':'Тест','first_name':'Иван','group_id':gid,'consent':True,**fields})
    assert response.status_code==200
    eid=response.json()['enrollment_id']
    for proxy,pitch in [(0,0),(0,0),(12,0),(12,0),(-12,0),(-12,0),(0,-12),(0,-12),(0,12),(0,12)]:
        engine.proxy=proxy;engine.pitch=pitch
        assert c.post(f'/api/enroll/{eid}/sample',content=jpg).status_code==200
    result=c.post(f'/api/enroll/{eid}/finish');assert result.status_code==200;pid=result.json()['id']
    data=c.get(f'/api/persons/{pid}/details').json()
    assert data['student_phone']=='+77001234567' and data['parent_phone']=='+77011112233'
    assert data['tax_id']=='000000000001' and data['home_address']=='Тестовый город, дом 1'
    assert 'tax_id' not in c.get('/api/persons').json()[0]
    assert 'tax_id' not in state['store'].rows[0]
    assert c.patch(f'/api/persons/{pid}/details',json={'student_phone':'+77002223344'}).status_code==200
    assert c.get(f'/api/persons/{pid}/details').json()['tax_id']=='000000000001'
    assert c.patch(f'/api/persons/{pid}/details',json={'tax_id':'bad'}).status_code==422
    assert c.patch(f'/api/persons/{pid}/details',json={'parent_phone':'++1234567'}).status_code==422
    account(c,'teacher',[gid],'curator');enter(c,'curator')
    assert c.get(f'/api/persons/{pid}/details').status_code==403
    assert c.patch(f'/api/persons/{pid}/details',json={'home_address':'Other'}).status_code==403
    assert 'tax_id' not in str(c.get('/api/portal').json())
    c.post('/api/auth/logout')
    assert c.get(f'/api/persons/{pid}/details').status_code==401
    login(c)
    assert c.delete(f'/api/persons/{pid}').status_code==200
    assert c.get(f'/api/persons/{pid}/details').status_code==404


def test_optional_fields_and_expiry(rig,jpg):
    c,state,engine,s=rig;login(c);pid=enrollment(c,engine,jpg)['id']
    data=c.get(f'/api/persons/{pid}/details').json()
    assert all(data[k]=='' for k in ['student_phone','parent_phone','home_address','tax_id'])
    assert c.patch(f'/api/persons/{pid}/details',json={'tax_id':'0000000000'}).status_code==200
    with state['store'].db() as db:db.execute('UPDATE persons SET expires=0 WHERE id=?',(pid,))
    assert c.get(f'/api/persons/{pid}/details').status_code==404
    assert c.patch(f'/api/persons/{pid}/details',json={'student_phone':'1234567'}).status_code==404
    state['store'].cleanup()
    with state['store'].db() as db:assert not db.execute('SELECT 1 FROM persons WHERE id=?',(pid,)).fetchone()


def test_invalid_details_do_not_start_scan(rig):
    c,state,engine,s=rig;login(c)
    for fields in [{'tax_id':'123'},{'student_phone':'phone'},{'parent_phone':'+7'},{'home_address':'a'*301}]:
        assert c.post('/api/enroll/start',json={'surname':'Тест','first_name':'Иван','consent':True,**fields}).status_code==422
    assert state['drafts']=={}


def test_edit_name_and_group_updates_gallery_without_losing_biometrics(rig,jpg):
    c,state,engine,s=rig;login(c)
    first=c.post('/api/groups',json={'name':'123'}).json()['id']
    second=c.post('/api/groups',json={'name':'146'}).json()['id']
    pid=enrollment(c,engine,jpg,group_id=first)['id'];store=state['store']
    with store.db() as db:
        original=dict(db.execute('SELECT * FROM persons WHERE id=?',(pid,)).fetchone())
        vectors=[r['vector'] for r in db.execute('SELECT vector FROM embeddings WHERE person_id=? ORDER BY id',(pid,))]
    assert c.patch(f'/api/persons/{pid}/details',json={'name':'  Иванов   Иван Петрович ','group_id':second,'student_phone':'+7 (701) 123-45-67'}).status_code==200
    assert store.rows[0]['name']=='Иванов Иван Петрович' and store.rows[0]['group_id']==second
    with store.db() as db:
        updated=dict(db.execute('SELECT * FROM persons WHERE id=?',(pid,)).fetchone())
        for field in ('id','record_key','expires','consent_at','model'):assert updated[field]==original[field]
        assert [r['vector'] for r in db.execute('SELECT vector FROM embeddings WHERE person_id=? ORDER BY id',(pid,))]==vectors
    history=c.get(f'/api/persons/{pid}/groups-history').json()
    assert len(history)==2 and history[0]['ended_at'] is not None and history[1]['ended_at'] is None
    assert c.patch(f'/api/persons/{pid}/details',json={'group_id':second}).status_code==200
    assert len(c.get(f'/api/persons/{pid}/groups-history').json())==2
    assert c.patch(f'/api/persons/{pid}/details',json={'group_id':None}).status_code==200
    assert c.get(f'/api/persons/{pid}/details').json()['group_id'] is None


def test_invalid_edits_are_atomic_and_do_not_modify_history(rig,jpg):
    c,state,engine,s=rig;login(c);pid=enrollment(c,engine,jpg)['id']
    original=c.get(f'/api/persons/{pid}/details').json()
    for payload in ({'name':'   '},{'name':'Новое имя','group_id':99999},{'name':'Новое имя','student_phone':'bad'}):
        assert c.patch(f'/api/persons/{pid}/details',json=payload).status_code==422
        assert c.get(f'/api/persons/{pid}/details').json()==original
    assert len(c.get(f'/api/persons/{pid}/groups-history').json())==1
