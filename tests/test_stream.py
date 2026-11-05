import pytest
from starlette.websockets import WebSocketDisconnect
from conftest import login,camera

def test_stream_auth_origin_relay_and_revoke(rig,jpg):
    c,state,engine,s=rig;login(c);cid,token,_=camera(c)
    with pytest.raises(WebSocketDisconnect):
        with c.websocket_connect('wss://testserver/ws/camera/preview',headers={'Origin':'https://evil.example'}):pass
    with c.websocket_connect('wss://testserver/ws/camera/preview') as phone:
        phone.send_json({'device_token':token});assert phone.receive_json()['type']=='ready'
        with c.websocket_connect(f'wss://testserver/ws/cameras/{cid}/preview') as viewer:
            phone.send_bytes(jpg);assert phone.receive_json()['type']=='ack'
            assert viewer.receive_json()['type']=='frame'
            assert viewer.receive_bytes()==jpg
            assert not list(s.data.glob('*.jpg'))
            c.post(f'/api/cameras/{cid}/revoke')
            phone.send_bytes(jpg)
            with pytest.raises(WebSocketDisconnect):phone.receive_json()

def test_viewer_without_session_is_denied_and_oversized_preview_rejected(rig,jpg):
    c,state,engine,s=rig;login(c);cid,token,_=camera(c);c.post('/api/auth/logout')
    with pytest.raises(WebSocketDisconnect):
        with c.websocket_connect(f'wss://testserver/ws/cameras/{cid}/preview'):pass
    with c.websocket_connect('wss://testserver/ws/camera/preview') as phone:
        phone.send_json({'device_token':token});phone.receive_json();phone.send_bytes(b'x'*200001)
        with pytest.raises(WebSocketDisconnect):phone.receive_json()
