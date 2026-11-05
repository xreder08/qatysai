from conftest import login,enrollment
from test_portal import account,enter


def test_direct_rescan_needs_no_form_and_preserves_person_metadata(rig,jpg):
    c,state,engine,s=rig;login(c)
    gid=c.post('/api/groups',json={'name':'123'}).json()['id']
    pid=enrollment(c,engine,jpg,group_id=gid)['id']
    c.patch(f'/api/persons/{pid}/details',json={'home_address':'Тестовый адрес','student_phone':'+77011234567'})
    with state['store'].db() as db:original=dict(db.execute('SELECT * FROM persons WHERE id=?',(pid,)).fetchone())
    response=c.post(f'/api/persons/{pid}/biometrics/start')
    assert response.status_code==200
    eid=response.json()['enrollment_id']
    assert c.post(f'/api/enroll/{eid}/finish').status_code==422
    for yaw,pitch in [(0,0)]*2+[(12,0)]*2+[(-12,0)]*2+[(0,-12)]*2+[(0,12)]*2:
        engine.proxy=yaw;engine.pitch=pitch
        assert c.post(f'/api/enroll/{eid}/sample',content=jpg).json()['accepted']
    result=c.post(f'/api/enroll/{eid}/finish')
    assert result.status_code==200 and result.json()['id']==pid
    with state['store'].db() as db:
        current=dict(db.execute('SELECT * FROM persons WHERE id=?',(pid,)).fetchone())
        assert current==original
        assert db.execute('SELECT COUNT(*) FROM persons').fetchone()[0]==1
        assert db.execute('SELECT COUNT(*) FROM embeddings WHERE person_id=?',(pid,)).fetchone()[0]==10


def test_direct_rescan_authorization_consent_expiry_and_cancel(rig,jpg):
    c,state,engine,s=rig
    assert c.post('/api/persons/1/biometrics/start').status_code==401
    login(c);gid=c.post('/api/groups',json={'name':'123'}).json()['id'];pid=enrollment(c,engine,jpg,group_id=gid)['id']
    eid=c.post(f'/api/persons/{pid}/biometrics/start').json()['enrollment_id']
    assert c.delete(f'/api/enroll/{eid}').status_code==200
    with state['store'].db() as db:
        assert db.execute('SELECT COUNT(*) FROM embeddings WHERE person_id=?',(pid,)).fetchone()[0]==10
        db.execute('UPDATE persons SET consent_at=0 WHERE id=?',(pid,))
    assert c.post(f'/api/persons/{pid}/biometrics/start').status_code==422
    with state['store'].db() as db:db.execute('UPDATE persons SET expires=0 WHERE id=?',(pid,))
    assert c.post(f'/api/persons/{pid}/biometrics/start').status_code==404
    account(c,'teacher',[gid],'curator');enter(c,'curator')
    assert c.post(f'/api/persons/{pid}/biometrics/start').status_code==403
