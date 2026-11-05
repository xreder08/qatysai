import time
from conftest import login,camera

def start(c):
    return c.post('/api/enroll/start',json={'surname':'Тест','first_name':'Скан','consent':True}).json()['enrollment_id']

def test_automatic_hold_and_multiple_people_reset(rig,jpg):
    c,state,engine,s=rig;login(c);s.enroll_hold=.4;eid=start(c)
    sample=lambda:c.post('/api/enroll/'+eid+'/sample',content=jpg).json()
    assert sample()['accepted'] is False
    time.sleep(.45)
    assert sample()['samples']==1
    assert sample()['accepted'] is False
    engine.rejection='В кадре должен быть один человек'
    assert sample()['problem'] is True
    assert state['drafts'][eid]['hold_start'] is None
    engine.rejection='';assert sample()['samples']==1
    time.sleep(.45)
    assert sample()['samples']==2
    assert c.post('/api/enroll/'+eid+'/finish').status_code==422

def test_single_bad_frame_keeps_accumulated_hold_and_retry(rig,jpg):
    c,state,engine,s=rig;login(c);s.enroll_hold=.4;eid=start(c)
    sample=lambda:c.post('/api/enroll/'+eid+'/sample',content=jpg).json()
    sample();initial=state['drafts'][eid]['hold_start']
    engine.rejection='Кадр размытый, не двигайтесь';sample()
    assert state['drafts'][eid]['hold_start']==initial
    engine.rejection='';assert sample()['samples']==0
    assert c.post('/api/enroll/'+eid+'/retry').status_code==200
    assert state['drafts'][eid]['hold_start'] is None

def test_preview_is_admin_only_in_memory_and_removed_on_disconnect_and_revoke(rig,jpg):
    c,state,engine,s=rig;login(c);cid,token,_=camera(c)
    upload=lambda:c.post('/api/camera/preview',content=jpg,headers={'Authorization':'Bearer '+token})
    assert upload().status_code==200
    assert c.get('/api/cameras/'+str(cid)+'/preview').headers['content-type']=='image/jpeg'
    assert not list(s.data.glob('*.jpg'))
    assert c.post('/api/camera/disconnect',headers={'Authorization':'Bearer '+token}).status_code==200
    assert c.get('/api/cameras/'+str(cid)+'/preview').status_code==204
    assert upload().status_code==200
    assert c.post('/api/cameras/'+str(cid)+'/revoke').status_code==200
    assert cid not in state['previews']
    assert upload().status_code==401
    c.post('/api/auth/logout')
    assert c.get('/api/cameras/'+str(cid)+'/preview').status_code==401
