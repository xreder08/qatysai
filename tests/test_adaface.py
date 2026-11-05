import numpy as np
import pytest
from app.vision import Vision,Face
from conftest import login,camera,enrollment,vector


@pytest.mark.parametrize('channels',['RGB','BGR'])
def test_recognizer_uses_model_specific_color_order(channels):
    engine=object.__new__(Vision);engine.rec_channels=channels;engine.rec_input='input'
    crop=np.zeros((112,112,3),np.uint8);crop[:]=[10,80,240]
    engine.align=lambda image,face:crop
    class Recorder:
        def run(self,outputs,inputs):
            actual=inputs['input'][0,:,0,0]
            expected=(np.array([10,80,240] if channels=='BGR' else [240,80,10],np.float32)-127.5)/127.5
            np.testing.assert_allclose(actual,expected,atol=1e-6)
            return [vector()[None,:]]
    engine.rec=Recorder()
    face=Face(np.array([0,0,100,100],np.float32),np.array([[20,30],[80,30],[50,50],[30,80],[70,80]],np.float32),.99)
    engine.describe(crop,face)
    assert face.embedding.shape==(512,) and np.linalg.norm(face.embedding)==1


def test_model_switch_and_rescan_preserve_identity_history_contacts_expiry(rig,jpg):
    c,state,engine,s=rig;login(c)
    s.model='buffalo_l';state['store'].refresh()
    gid=c.post('/api/groups',json={'name':'146'}).json()['id']
    pid=enrollment(c,engine,jpg,group_id=gid)['id']
    cid,_,_=camera(c,gid);store=state['store'];store.event(pid,cid,.9)
    c.patch(f'/api/persons/{pid}/details',json={'student_phone':'+77011234567','home_address':'Тестовый адрес'})
    with store.db() as db:old=dict(db.execute('SELECT * FROM persons WHERE id=?',(pid,)).fetchone())
    s.model='adaface_ir50_webface4m';store.refresh()
    assert store.candidates(vector())==[]  # Same dimension does NOT mean compatible.
    assert c.get('/api/persons').json()[0]['needs_reenroll']
    payload={'person_id':pid,'surname':'Нельзя','first_name':'Переименовать','consent':False}
    assert c.post('/api/enroll/start',json=payload).status_code==422
    payload['consent']=True
    eid=c.post('/api/enroll/start',json=payload).json()['enrollment_id']
    assert c.post(f'/api/enroll/{eid}/finish').status_code==422
    # Cancelling leaves old biometrics intact.
    assert c.delete(f'/api/enroll/{eid}').status_code==200
    with store.db() as db:assert db.execute('SELECT COUNT(*) FROM embeddings WHERE person_id=?',(pid,)).fetchone()[0]==10
    eid=c.post('/api/enroll/start',json=payload).json()['enrollment_id']
    for yaw,pitch in [(0,0)]*2+[(12,0)]*2+[(-12,0)]*2+[(0,-12)]*2+[(0,12)]*2:
        engine.proxy=yaw;engine.pitch=pitch;engine.embedding=vector(1)
        assert c.post(f'/api/enroll/{eid}/sample',content=jpg).json()['accepted']
    result=c.post(f'/api/enroll/{eid}/finish')
    assert result.status_code==200 and result.json()['id']==pid
    with store.db() as db:
        new=dict(db.execute('SELECT * FROM persons WHERE id=?',(pid,)).fetchone())
        for key in ('id','name','group_id','expires','record_key','student_phone','home_address'):assert new[key]==old[key]
        assert new['model']==s.model
        assert db.execute('SELECT COUNT(*) FROM persons').fetchone()[0]==1
        assert db.execute('SELECT COUNT(*) FROM events WHERE person_id=?',(pid,)).fetchone()[0]==1
        assert db.execute('SELECT COUNT(*) FROM person_memberships WHERE person_id=?',(pid,)).fetchone()[0]==1
    assert not c.get('/api/persons').json()[0]['needs_reenroll']
    assert store.candidates(vector(1))[0]['person_id']==pid


def test_rescan_does_not_resurrect_deleted_or_expired_person(rig,jpg):
    c,state,engine,s=rig;login(c)
    pid=enrollment(c,engine,jpg)['id'];store=state['store']
    payload={'person_id':pid,'surname':'Тестов','first_name':'Иван','consent':True}
    eid=c.post('/api/enroll/start',json=payload).json()['enrollment_id']
    state['drafts'][eid]['samples']=[{'pose':'front','embedding':vector()}]*10
    c.delete(f'/api/persons/{pid}')
    assert c.post(f'/api/enroll/{eid}/finish').status_code==409
    assert c.post('/api/enroll/start',json=payload).status_code==404
    assert c.get('/api/persons').json()==[]


def test_rescan_keeps_duplicate_warning_but_excludes_self(rig,jpg):
    c,state,engine,s=rig;login(c);store=state['store']
    pid=enrollment(c,engine,jpg)['id']
    samples=[{'pose':'front','embedding':vector()}]*10
    assert store.register('ignored',None,3,samples,person_id=pid)['warnings']==[]
    other=store.register('Другой',None,1,samples)['id']
    result=store.register('ignored',None,3,samples,person_id=pid)
    assert [w['person_id'] for w in result['warnings']]==[other]
