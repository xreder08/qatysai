import pytest
from starlette.websockets import WebSocketDisconnect
from conftest import login,camera


def test_exact_frontend_origin_preserves_session_and_csrf(rig):
    c,state,engine,s=rig;s.frontend_origin='https://qatysai.example'
    assert c.post('/api/auth/login',json={'login':'admin','password':s.password},headers={'Origin':s.frontend_origin}).status_code==200
    assert c.post('/api/groups',json={'name':'A'},headers={'Origin':'https://qatysai.example.evil'}).status_code==403
    assert c.get('/api/persons').status_code==200
    cid,token,_=camera(c)
    with c.websocket_connect('wss://testserver/ws/camera/preview',headers={'Origin':s.frontend_origin}) as phone:
        phone.send_json({'device_token':token});assert phone.receive_json()['type']=='ready'
    c.post('/api/auth/logout')
    with pytest.raises(WebSocketDisconnect):
        with c.websocket_connect(f'wss://testserver/ws/cameras/{cid}/preview',headers={'Origin':s.frontend_origin}):pass


def test_local_default_never_accepts_arbitrary_public_origin(rig):
    c,state,engine,s=rig;s.frontend_origin=''
    assert c.post('/api/auth/login',json={'login':'admin','password':s.password},headers={'Origin':'https://qatysai.example'}).status_code==403
