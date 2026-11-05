import numpy as np
from app.vision import Face
from conftest import login,camera,enrollment,vector
from test_portal import account,enter


def test_foreign_group_recognized_but_not_counted_on_lesson(rig,jpg):
    c,state,engine,s=rig;login(c)
    a=c.post('/api/groups',json={'name':'A'}).json()['id'];b=c.post('/api/groups',json={'name':'146'}).json()['id']
    first=enrollment(c,engine,jpg,name='Первый',group_id=a)['id']
    engine.embedding=vector(1);second=enrollment(c,engine,jpg,name='Второй',group_id=b)['id']
    cid,token,_=camera(c,a)
    engine.faces=[Face(np.array(box,np.float32),np.zeros((5,2),np.float32),.98,vector(i),{'width_px':100,'det_score':.98,'blur':100,'brightness':150}) for box,i in [([0,0,60,100],0),([65,0,125,100],1)]]
    for _ in range(2):response=c.post('/api/camera/frame',content=jpg,headers={'Authorization':'Bearer '+token});assert response.status_code==200
    rows={f['person_id']:f for f in response.json()['faces']}
    assert rows[first]['status']=='recognized' and rows[first]['attendance_ok'] and not rows[first]['other_group']
    assert rows[second]['status']=='recognized' and not rows[second]['attendance_ok']
    assert rows[second]['other_group'] and rows[second]['group_hint']=='Другая группа: 146'
    assert rows[second]['group_name']=='146' and rows[second]['expected_group_id']==a
    with state['store'].db() as db:
        assert [r['person_id'] for r in db.execute('SELECT person_id FROM attendance')]==[first]
        assert db.execute('SELECT COUNT(*) FROM events WHERE person_id=?',(second,)).fetchone()[0]==1
    account(c,'teacher',[a],'curator');enter(c,'curator')
    assert c.get(f'/api/cameras/{cid}/result').status_code==403
    assert [p['id'] for p in c.get('/api/portal').json()['people']]==[first]


def test_unassigned_camera_recognizes_both_groups_without_foreign_label(rig,jpg):
    c,state,engine,s=rig;login(c)
    gid=c.post('/api/groups',json={'name':'146'}).json()['id'];pid=enrollment(c,engine,jpg,group_id=gid)['id']
    cid,token,_=camera(c)
    engine.faces=[engine.enrollment_face(np.zeros((128,128,3),np.uint8))]
    for _ in range(2):response=c.post('/api/camera/frame',content=jpg,headers={'Authorization':'Bearer '+token})
    face=response.json()['faces'][0]
    assert face['person_id']==pid and face['group_name']=='146' and not face['other_group']
