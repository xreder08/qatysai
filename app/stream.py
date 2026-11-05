"""Latest-frame WSS relay: one slot per viewer, local auth, no disk writes."""
import asyncio,ipaddress,time
from io import BytesIO
from PIL import Image
from fastapi import WebSocket,WebSocketDisconnect
from .store import digest

def register_stream(app,state,settings,cookie):
    viewers={};producers={};sequence=0

    def local_socket(ws):
        origins={'https://'+ws.headers.get('host','')}
        if settings.frontend_origin:origins.add(settings.frontend_origin)
        if settings.backend_origin:origins.add(settings.backend_origin)
        if ws.url.scheme!='wss' or ws.headers.get('origin') not in origins:return False
        if ws.client.host in {'testclient','testserver'}:return True
        try:return ipaddress.ip_address(ws.client.host).is_private
        except ValueError:return False

    def camera(token):
        with state['store'].db() as db:
            row=db.execute('SELECT id FROM cameras WHERE token_hash=? AND active=1',(digest(token),)).fetchone()
        return row['id'] if row else None

    def admin(ws):
        token=ws.cookies.get(cookie,'')
        if not token:return False
        with state['store'].db() as db:
            return bool(db.execute('SELECT 1 FROM sessions WHERE token_hash=? AND expires>? AND user_id IS NULL',(digest(token),time.time())).fetchone())

    def active(cid):
        with state['store'].db() as db:return bool(db.execute('SELECT 1 FROM cameras WHERE id=? AND active=1',(cid,)).fetchone())

    def validate(data):
        if not data or len(data)>200_000:raise ValueError('Invalid preview size')
        with Image.open(BytesIO(data)) as image:
            if image.format!='JPEG' or max(image.size)>640 or min(image.size)<1:raise ValueError('Preview must be a small JPEG')
            image.verify()

    def publish(cid,frame):
        for queue in list(viewers.get(cid,set())):
            if queue.full():queue.get_nowait()
            queue.put_nowait(frame)

    state['stream_publish']=publish

    @app.websocket('/ws/camera/preview')
    async def upload(ws:WebSocket):
        nonlocal sequence
        if not local_socket(ws):await ws.close(code=1008);return
        await ws.accept();cid=None
        try:
            auth=await asyncio.wait_for(ws.receive_json(),5)
            token=auth.get('device_token','')
            if not isinstance(token,str) or len(token)>200:await ws.close(code=1008);return
            cid=camera(token)
            if cid is None:await ws.close(code=1008);return
            if cid in producers:await ws.close(code=1013);return
            if len(producers)>=16:await ws.close(code=1013);return
            producers[cid]=ws;checked=time.monotonic()
            await ws.send_json({'type':'ready'})
            while True:
                data=await asyncio.wait_for(ws.receive_bytes(),5)
                now=time.monotonic()
                if cid in state['revoked_cameras']:await ws.close(code=1008);break
                if now-checked>=1:
                    if camera(token)!=cid:await ws.close(code=1008);break
                    checked=now
                validate(data)
                sequence+=1
                frame={'jpeg':data,'time':now,'sequence':sequence}
                state['previews'][cid]=frame;publish(cid,frame)
                await ws.send_json({'type':'ack','sequence':sequence})
        except (ValueError,OSError):
            try:await ws.close(code=1007)
            except RuntimeError:pass
        except (WebSocketDisconnect,asyncio.TimeoutError):
            try:await ws.close(code=1001)
            except RuntimeError:pass
        finally:
            if cid is not None and producers.get(cid) is ws:
                producers.pop(cid,None);state['previews'].pop(cid,None);publish(cid,None)

    @app.websocket('/ws/cameras/{cid}/preview')
    async def watch(ws:WebSocket,cid:int):
        if not local_socket(ws) or not admin(ws) or not active(cid):await ws.close(code=1008);return
        queues=viewers.setdefault(cid,set())
        if len(queues)>=8:await ws.close(code=1013);return
        queue=asyncio.Queue(maxsize=1);queues.add(queue)
        await ws.accept();previous_result=0
        frame=state['previews'].get(cid)
        if frame and time.monotonic()-frame['time']<3:queue.put_nowait(frame)
        try:
            while True:
                if not admin(ws) or not active(cid):await ws.close(code=1008);break
                try:frame=await asyncio.wait_for(queue.get(),1)
                except asyncio.TimeoutError:frame=None
                if frame is None:
                    await asyncio.wait_for(ws.send_json({'type':'waiting'}),2);continue
                result=state['latest'].get(cid,{})
                metadata={'type':'frame','sequence':frame['sequence'],'age_ms':round((time.monotonic()-frame['time'])*1000)}
                if result.get('received_at',0)!=previous_result:
                    metadata['result']=result;previous_result=result.get('received_at',0)
                await asyncio.wait_for(ws.send_json(metadata),2)
                await asyncio.wait_for(ws.send_bytes(frame['jpeg']),2)
                # Authorization checked at least once per second without a DB query per frame.
                until=time.monotonic()+1
                while time.monotonic()<until:
                    try:frame=await asyncio.wait_for(queue.get(),min(1,max(.001,until-time.monotonic())))
                    except asyncio.TimeoutError:break
                    if frame is None:await ws.send_json({'type':'waiting'});continue
                    result=state['latest'].get(cid,{})
                    metadata={'type':'frame','sequence':frame['sequence'],'age_ms':round((time.monotonic()-frame['time'])*1000)}
                    if result.get('received_at',0)!=previous_result:metadata['result']=result;previous_result=result.get('received_at',0)
                    await asyncio.wait_for(ws.send_json(metadata),2)
                    await asyncio.wait_for(ws.send_bytes(frame['jpeg']),2)
        except (WebSocketDisconnect,asyncio.TimeoutError,RuntimeError):pass
        finally:
            queues.discard(queue)
            if not queues:viewers.pop(cid,None)
