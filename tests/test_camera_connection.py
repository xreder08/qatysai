import time
from conftest import login,camera
from test_portal import account,enter


def test_reconnect_keeps_camera_and_device_until_activation(rig):
    c,state,engine,s=rig;login(c)
    gid=c.post('/api/groups',json={'name':'146'}).json()['id'];cid,token,_=camera(c,gid)
    link=c.post(f'/api/cameras/{cid}/connection');assert link.status_code==200
    code=link.json()['activation_path'].split('/')[-1]
    assert link.json()['id']==cid and link.json()['expires_in']==600
    assert c.post('/api/camera/direct-link',headers={'Authorization':'Bearer '+token}).status_code==200
    new=c.post('/api/camera/activate',json={'code':code});assert new.status_code==200 and new.json()['camera_id']==cid
    assert c.post('/api/camera/activate',json={'code':code}).status_code==410
    assert c.post('/api/camera/direct-link',headers={'Authorization':'Bearer '+token}).status_code==401
    assert len(c.get('/api/cameras').json())==1 and c.get('/api/cameras').json()[0]['group_id']==gid
    c.post(f'/api/cameras/{cid}/revoke');assert c.post(f'/api/cameras/{cid}/connection').status_code==409
    account(c,'teacher',[gid],'curator');enter(c,'curator');assert c.post(f'/api/cameras/{cid}/connection').status_code==403
    c.cookies.clear();assert c.post(f'/api/cameras/{cid}/connection').status_code==401


def test_lost_activation_response_same_browser_retry_only(rig):
    c,state,engine,s=rig;login(c)
    created=c.post('/api/cameras',json={'name':'Stable phone'}).json();cid=created['id'];code=created['activation_path'].split('/')[-1]
    proof='synthetic-browser-retry-proof-012345'
    first=c.post('/api/camera/activate',json={'code':code,'retry_key':proof});assert first.status_code==200
    token=first.json()['device_token']
    retry=c.post('/api/camera/activate',json={'code':code,'retry_key':proof});assert retry.json()['device_token']==token
    assert c.post('/api/camera/activate',json={'code':code}).status_code==410
    assert c.post('/api/camera/activate',json={'code':code,'retry_key':'another-browser-proof-012345'}).status_code==410
    c.post('/api/auth/logout');assert c.get('/api/persons',headers={'Authorization':'Bearer '+token}).status_code==401
    login(c);c.post(f'/api/cameras/{cid}/revoke')
    assert c.post('/api/camera/activate',json={'code':code,'retry_key':proof}).status_code==410
    assert c.get('/phone').status_code==200


def test_activation_retry_expires_and_cannot_override_new_device(rig):
    c,state,engine,s=rig;login(c)
    created=c.post('/api/cameras',json={'name':'Phone'}).json();cid=created['id'];code=created['activation_path'].split('/')[-1]
    proof='synthetic-browser-retry-proof-012345'
    c.post('/api/camera/activate',json={'code':code,'retry_key':proof})
    new_code=c.post(f'/api/cameras/{cid}/connection').json()['activation_path'].split('/')[-1]
    c.post('/api/camera/activate',json={'code':new_code})
    assert c.post('/api/camera/activate',json={'code':code,'retry_key':proof}).status_code==410
