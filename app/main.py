import asyncio, logging, secrets, time, ipaddress
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit
import numpy as np
import cv2
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import FastAPI, Request, HTTPException, Depends
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware
from pydantic import BaseModel, Field
from .config import Settings, ROOT
from .store import Store, digest
from .vision import Vision, decode_frame
from .tracking import Tracker
from .stream import register_stream
from .attendance import Attendance,register_attendance
from .person_details import PersonDetails,FIELDS,register_person_details
from .registration import register_registration

log=logging.getLogger('ai-camera')
COOKIE='ai_camera_session'

class Login(BaseModel):
    login:str=Field(min_length=1,max_length=100)
    password:str=Field(min_length=1,max_length=256)

class GroupIn(BaseModel):
    name:str=Field(min_length=1,max_length=100)

class CameraIn(BaseModel):
    name:str=Field(min_length=1,max_length=100)
    room:str=Field(default='',max_length=100)
    group_id:int|None=None

class EnrollIn(PersonDetails):
    person_id:int|None=Field(default=None,gt=0)
    surname:str=Field(min_length=1,max_length=80)
    first_name:str=Field(min_length=1,max_length=80)
    middle_name:str=Field(default='',max_length=80)
    group_id:int|None=None
    group_name:str=Field(default='',max_length=100)
    retention_years:int=1
    consent:bool=False

class Activation(BaseModel):
    code:str=Field(min_length=20,max_length=100)
    retry_key:str|None=Field(default=None,min_length=20,max_length=100)

def create_app(settings=None, vision=None):
    settings=settings or Settings()
    state={'store':None,'vision':vision,'ready':False,'drafts':{},'activation_retries':{},'busy':set(),'enroll_busy':set(),'latest':{},'previews':{},'revoked_cameras':set()}
    attempts=defaultdict(deque)
    state['engine_lock']=asyncio.Semaphore(2)

    @asynccontextmanager
    async def lifespan(app):
        state['store']=Store(settings)
        state['attendance']=Attendance(state['store'],settings)
        from .push import PushService
        state['push']=PushService(state['store'],settings)
        state['tracker']=Tracker(settings,state['store'])
        from .presentation import Presentation
        state['presentation']=Presentation(state,settings)
        state['vision']=vision or await asyncio.to_thread(Vision,settings)
        state['ready']=True
        log.info('QatysAI ready: model=%s, detector=%s, providers=%s. No frame storage.',settings.model,settings.det_size,state['vision'].providers)
        async def cleanup():
            last_backup=time.monotonic()-86400
            while True:
                await asyncio.sleep(1)
                if time.monotonic()-last_backup>=86400:
                    last_backup=time.monotonic()
                    try:
                        from .backup import snapshot
                        await asyncio.to_thread(snapshot,state['store'])
                    except Exception:log.exception('Encrypted backup failed')
                if int(time.monotonic())%30==0:await asyncio.to_thread(state['store'].cleanup)
                if int(time.monotonic())%10==0:await asyncio.to_thread(state['attendance'].tick)
                now=time.monotonic()
                for key in list(state['activation_retries']):
                    if state['activation_retries'][key]['expires']<=now:state['activation_retries'].pop(key,None)
                for cid in list(state['previews']):
                    if now-state['previews'][cid]['time']>3:state['previews'].pop(cid,None)
                for key in list(state['drafts']):
                    if now-state['drafts'][key]['created']>settings.enroll_ttl:
                        state['drafts'].pop(key,None)
        async def deliver_push():
            while True:
                await asyncio.sleep(3)
                try:await asyncio.to_thread(state['push'].flush)
                except Exception:log.warning('Push delivery temporarily unavailable; in-app notices retained')
        push_task=asyncio.create_task(deliver_push())
        task=asyncio.create_task(cleanup())
        try:yield
        finally:
            state['presentation'].close()
            task.cancel()
            push_task.cancel()
            try:await task
            except asyncio.CancelledError:pass
            try:await push_task
            except asyncio.CancelledError:pass
            state['drafts'].clear();state['activation_retries'].clear();state['previews'].clear();state['latest'].clear();state['ready']=False

    app=FastAPI(title='QatysAI — local prototype',lifespan=lifespan)
    app.add_middleware(TrustedHostMiddleware,allowed_hosts=['localhost','127.0.0.1',settings.phone_host,'testserver'])
    app.state.prototype=state
    web=ROOT/'web'
    app.mount('/static',StaticFiles(directory=web),name='static')

    @app.middleware('http')
    async def guard(request,call_next):
        # Direct TLS, no forwarded-header trust. Origin is checked before every mutation.
        if request.url.scheme!='https':
            return JSONResponse({'detail':'Используйте HTTPS'},status_code=426)
        if request.client and request.client.host not in {'testclient','testserver'}:
            try:
                if not ipaddress.ip_address(request.client.host).is_private:
                    return JSONResponse({'detail':'Этот прототип доступен только в локальной сети'},status_code=403)
            except ValueError:
                return JSONResponse({'detail':'Неизвестный адрес клиента'},status_code=403)
        if request.method not in {'GET','HEAD','OPTIONS'}:
            origin=request.headers.get('origin')
            allowed_origins={str(request.base_url).rstrip('/')}
            if settings.frontend_origin:allowed_origins.add(settings.frontend_origin)
            if settings.backend_origin:allowed_origins.add(settings.backend_origin)
            if not origin or origin not in allowed_origins:
                return JSONResponse({'detail':'Недопустимый источник запроса'},status_code=403)
        try:response=await call_next(request)
        except ValueError as error:
            response=JSONResponse({'detail':str(error)},status_code=422)
        response.headers['Cache-Control']='no-store'
        response.headers['X-Content-Type-Options']='nosniff'
        response.headers['Referrer-Policy']='no-referrer'
        response.headers['Permissions-Policy']='camera=(self), microphone=()'
        response.headers['Content-Security-Policy']="default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' blob: data:; media-src 'self' blob:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        return response

    def user(request:Request):
        token=request.cookies.get(COOKIE,'')
        if not token:raise HTTPException(401,'Войдите в систему')
        session=digest(token)
        with state['store'].db() as db:
            record=db.execute('SELECT s.user_id,u.login,u.name,u.role,u.active FROM sessions s LEFT JOIN users u ON s.user_id=u.id WHERE s.token_hash=? AND s.expires>?',(session,time.time())).fetchone()
            if not record or (record['user_id'] is not None and (not record['active'] or record['role'] not in {'teacher','parent'})):raise HTTPException(401,'Сессия завершена. Войдите снова')
            if record['user_id'] is None:
                login=db.execute('SELECT login FROM admin').fetchone()['login']
                return {'id':None,'login':login,'name':'Администратор','role':'admin','session':session}
            return {'id':record['user_id'],'login':record['login'],'name':record['name'],'role':record['role'],'session':session}

    def admin(request:Request):
        record=user(request)
        if record['role']!='admin':raise HTTPException(403,'Этот раздел доступен администратору')
        return record['session']

    def group_exists(group_id):
        if group_id is not None:
            with state['store'].db() as db:
                if not db.execute('SELECT 1 FROM groups WHERE id=?',(group_id,)).fetchone():raise HTTPException(422,'Группа не найдена')

    async def frame_body(request):
        total=0;parts=[]
        async for chunk in request.stream():
            total+=len(chunk)
            if total>settings.max_bytes:raise HTTPException(413,'Слишком большой кадр')
            parts.append(chunk)
        return decode_frame(b''.join(parts),settings)

    @app.get('/')
    @app.get('/camera')
    async def home():return FileResponse(web/'index.html')

    @app.get('/phone')
    @app.get('/phone/{code}')
    async def phone(code:str=''):return FileResponse(web/'phone.html')

    @app.get('/manifest.webmanifest')
    async def manifest():return FileResponse(web/'manifest.webmanifest',media_type='application/manifest+json')

    @app.get('/sw.js')
    async def service_worker():return FileResponse(web/'sw.js',media_type='application/javascript')

    @app.get('/health')
    async def health():return {'ready':state['ready'],'model':settings.model,'det_size':settings.det_size,'frame_storage':False}

    register_registration(app,state)

    @app.post('/api/auth/login')
    async def login(payload:Login,request:Request):
        now=time.monotonic();key=request.client.host
        q=attempts[key]
        while q and now-q[0]>60:q.popleft()
        if len(q)>=5:raise HTTPException(429,'Слишком много попыток. Подождите минуту')
        q.append(now)
        if len(attempts)>5000:
            for old in list(attempts):
                if not attempts[old] or now-attempts[old][-1]>60:attempts.pop(old,None)
        with state['store'].db() as db:
            administrator=db.execute('SELECT * FROM admin').fetchone()
            is_admin=secrets.compare_digest(payload.login.encode('utf-8'),administrator['login'].encode('utf-8'))
            record=administrator if is_admin else db.execute("SELECT * FROM users WHERE login=? AND active=1 AND role IN ('teacher','parent')",(payload.login,)).fetchone()
            verify_record=record or administrator
        try:valid=await asyncio.to_thread(PasswordHasher().verify,verify_record['password_hash'],payload.password)
        except VerificationError:valid=False
        if not valid or record is None:raise HTTPException(401,'Неверный логин или пароль')
        attempts.pop(key,None);token=secrets.token_urlsafe(32)
        with state['store'].db() as db:db.execute('INSERT INTO sessions(token_hash,expires,user_id) VALUES(?,?,?)',(digest(token),time.time()+8*3600,None if is_admin else record['id']))
        response=JSONResponse({'ok':True})
        response.set_cookie(COOKIE,token,httponly=True,secure=True,samesite='lax',max_age=8*3600,path='/')
        return response

    @app.post('/api/auth/logout')
    async def logout(request:Request,identity=Depends(user)):
        session=identity['session']
        with state['store'].db() as db:db.execute('DELETE FROM sessions WHERE token_hash=?',(session,))
        for key in list(state['drafts']):
            if state['drafts'][key]['owner']==session:state['drafts'].pop(key,None)
        response=JSONResponse({'ok':True});response.delete_cookie(COOKIE,path='/',secure=True,httponly=True,samesite='lax');return response

    @app.get('/api/me')
    async def me(request:Request,identity=Depends(user)):
        if identity['role']=='parent':return {key:identity[key] for key in ('login','name','role')}
        phone_base=settings.frontend_origin if settings.frontend_origin and request.headers.get('origin')==settings.frontend_origin else f'https://{settings.phone_host}:{settings.port}'
        return {'login':identity['login'],'name':identity['name'],'role':identity['role'],'model':settings.model,'det_size':settings.det_size,'gallery_version':state['store'].version,'phone_base':phone_base}

    @app.get('/api/groups')
    async def groups(session=Depends(admin)):
        with state['store'].db() as db:return [dict(r) for r in db.execute('SELECT * FROM groups ORDER BY name')]

    @app.post('/api/groups')
    async def create_group(payload:GroupIn,session=Depends(admin)):
        name=payload.name.strip()
        if not name:raise HTTPException(422,'Введите название группы')
        with state['store'].db() as db:
            if db.execute('SELECT 1 FROM groups WHERE name=?',(name,)).fetchone():raise HTTPException(409,'Такая группа уже есть')
            gid=db.execute('INSERT INTO groups(name) VALUES(?)',(name,)).lastrowid
        return {'id':gid,'name':name}

    @app.get('/api/persons')
    async def persons(session=Depends(admin)):
        with state['store'].db() as db:
            return [dict(r,needs_reenroll=r['model']!=settings.model) for r in db.execute('SELECT p.id,p.name,p.group_id,g.name group_name,p.expires,p.model,COUNT(e.id) samples FROM persons p LEFT JOIN groups g ON p.group_id=g.id LEFT JOIN embeddings e ON e.person_id=p.id WHERE p.expires>? GROUP BY p.id ORDER BY p.name',(time.time(),))]

    @app.delete('/api/persons/{person_id}')
    async def delete(person_id:int,session=Depends(admin)):
        if not await asyncio.to_thread(state['store'].delete_person,person_id):raise HTTPException(404,'Человек не найден')
        return {'ok':True}

    @app.get('/api/events')
    async def events(session=Depends(admin)):
        with state['store'].db() as db:
            return [dict(r) for r in db.execute('SELECT e.id,e.observed_at,e.similarity,p.name,c.name camera,c.room FROM events e JOIN persons p ON p.id=e.person_id JOIN cameras c ON c.id=e.camera_id ORDER BY e.id DESC LIMIT 100')]

    @app.get('/api/cameras')
    async def cameras(session=Depends(admin)):
        with state['store'].db() as db:
            return [dict(r) for r in db.execute('SELECT id,name,room,group_id,class_camera,role,active,last_seen FROM cameras WHERE deleted_at IS NULL ORDER BY id DESC')]

    @app.post('/api/cameras')
    async def create_camera(payload:CameraIn,request:Request,session=Depends(admin)):
        group_exists(payload.group_id)
        if not payload.name.strip():raise HTTPException(422,'Введите название камеры')
        code=secrets.token_urlsafe(24)
        with state['store'].db() as db:
            camera_id=db.execute('INSERT INTO cameras(name,room,group_id,activation_hash,activation_expires) VALUES(?,?,?,?,?)',(payload.name.strip(),payload.room.strip(),payload.group_id,digest(code),time.time()+600)).lastrowid
        return {'id':camera_id,'activation_path':'/phone/'+code,'expires_in':600}

    @app.post('/api/cameras/{camera_id}/revoke')
    async def revoke(camera_id:int,session=Depends(admin)):
        with state['store'].db() as db:
            n=db.execute('UPDATE cameras SET active=0,token_hash=NULL,activation_hash=NULL WHERE id=?',(camera_id,)).rowcount
        state['revoked_cameras'].add(camera_id)
        state['stream_publish'](camera_id,None)
        state['tracker'].cameras.pop(camera_id,None)
        state['latest'].pop(camera_id,None)
        state['previews'].pop(camera_id,None)
        if not n:raise HTTPException(404,'Камера не найдена')
        return {'ok':True}

    @app.post('/api/cameras/{camera_id}/connection')
    async def reconnect_camera(camera_id:int,session=Depends(admin)):
        code=secrets.token_urlsafe(24)
        with state['store'].lock,state['store'].db() as db:
            camera=db.execute('SELECT id,name,active FROM cameras WHERE id=? AND deleted_at IS NULL',(camera_id,)).fetchone()
            if not camera:raise HTTPException(404,'Камера не найдена')
            if not camera['active']:raise HTTPException(409,'Доступ камеры отозван. Подключение запрещено.')
            db.execute('UPDATE cameras SET activation_hash=?,activation_expires=? WHERE id=?',(digest(code),time.time()+600,camera_id))
        # Issuing a replacement link doesn't revoke the working device. Its
        # credential rotates only after an authorized phone consumes this code.
        return {'id':camera_id,'name':camera['name'],'activation_path':'/phone/'+code,'expires_in':600}

    @app.get('/api/cameras/{camera_id}/result')
    async def camera_result(camera_id:int,session=Depends(admin)):
        return state['latest'].get(camera_id,{'faces':[],'waiting':True})

    @app.post('/api/camera/activate')
    async def activate(payload:Activation):
        token=secrets.token_urlsafe(32)
        with state['store'].lock,state['store'].db() as db:
            cached=state['activation_retries'].get(digest(payload.code))
            if cached and payload.retry_key and cached['retry_hash']==digest(payload.retry_key) and cached['expires']>time.monotonic():
                valid=db.execute('SELECT id,name FROM cameras WHERE id=? AND active=1 AND deleted_at IS NULL AND token_hash=?',(cached['camera_id'],digest(cached['device_token']))).fetchone()
                if valid:return {'camera_id':valid['id'],'device_token':cached['device_token'],'name':valid['name']}
            camera=db.execute('SELECT * FROM cameras WHERE activation_hash=? AND activation_expires>? AND active=1',(digest(payload.code),time.time())).fetchone()
            if camera is None:raise HTTPException(410,'Ссылка истекла или уже использована. В админке у этой камеры нажмите «Подключить телефон».')
            db.execute('UPDATE cameras SET token_hash=?,activation_hash=NULL,activation_expires=NULL WHERE id=?',(digest(token),camera['id']))
            if payload.retry_key:
                if len(state['activation_retries'])>=256:state['activation_retries'].pop(next(iter(state['activation_retries'])))
                state['activation_retries'][digest(payload.code)]={'retry_hash':digest(payload.retry_key),'device_token':token,'camera_id':camera['id'],'expires':time.monotonic()+600}
        return {'camera_id':camera['id'],'device_token':token,'name':camera['name']}

    def camera_auth(request):
        header=request.headers.get('authorization','')
        if not header.startswith('Bearer '):raise HTTPException(401,'Камера не подключена')
        with state['store'].db() as db:
            camera=db.execute('SELECT * FROM cameras WHERE token_hash=? AND active=1',(digest(header[7:]),)).fetchone()
        if camera is None:raise HTTPException(401,'Доступ камеры отозван')
        return dict(camera)

    @app.post('/api/camera/direct-link')
    async def direct_camera_link(request:Request):
        camera_auth(request)
        # Legacy clients may still call this. Keep their saved credential and
        # stable frontend origin; never redirect to an ephemeral tunnel domain.
        return {'url':None}

    @app.post('/api/camera/preview')
    async def preview_upload(request:Request):
        camera=camera_auth(request);parts=[];total=0
        async for chunk in request.stream():
            total+=len(chunk)
            if total>400_000:raise HTTPException(413,'Слишком большой кадр предпросмотра')
            parts.append(chunk)
        image=decode_frame(b''.join(parts),settings)
        def encode():
            h,w=image.shape[:2];scale=min(1,640/max(h,w))
            small=cv2.resize(image,(max(1,round(w*scale)),max(1,round(h*scale)))) if scale<1 else image
            return cv2.imencode('.jpg',small,[cv2.IMWRITE_JPEG_QUALITY,65])[1].tobytes()
        jpeg=await asyncio.to_thread(encode)
        camera_auth(request)
        if len(state['previews'])>=16 and camera['id'] not in state['previews']:
            state['previews'].pop(min(state['previews'],key=lambda cid:state['previews'][cid]['time']),None)
        state['previews'][camera['id']]={'jpeg':jpeg,'time':time.monotonic()}
        return {'ok':True}

    @app.get('/api/cameras/{camera_id}/preview')
    async def preview_get(camera_id:int,session=Depends(admin)):
        with state['store'].db() as db:
            if not db.execute('SELECT 1 FROM cameras WHERE id=? AND active=1',(camera_id,)).fetchone():raise HTTPException(404,'Камера недоступна')
        frame=state['previews'].get(camera_id)
        if frame is None or time.monotonic()-frame['time']>3:return Response(status_code=204)
        return Response(frame['jpeg'],media_type='image/jpeg')

    @app.post('/api/camera/disconnect')
    async def camera_disconnect(request:Request):
        camera=camera_auth(request)
        state['stream_publish'](camera['id'],None)
        state['previews'].pop(camera['id'],None);state['latest'].pop(camera['id'],None)
        state['tracker'].cameras.pop(camera['id'],None)
        return {'ok':True}

    @app.post('/api/camera/frame')
    async def observe(request:Request):
        camera=camera_auth(request);cid=camera['id']
        if cid in state['busy'] or state['engine_lock'].locked():return JSONResponse({'skipped':True,'reason':'Предыдущий кадр ещё обрабатывается'},status_code=409)
        state['busy'].add(cid)
        try:
            image=await frame_body(request)
            presentation=await asyncio.to_thread(state['presentation'].for_camera,cid)
            async with state['engine_lock']:
                def process():
                    start=time.perf_counter();faces=state['vision'].detect_all(image,size=640 if max(image.shape[:2])<=640 else settings.det_size);detected=time.perf_counter()
                    for face in faces:
                        state['vision'].describe(image,face,embed=False)
                        if not state['vision'].quality_reason(face) and state['tracker'].needs_embedding(cid,face):state['vision'].describe(image,face)
                        face.quality['embedding_updated']=face.embedding is not None
                    embedded=time.perf_counter()
                    effective_group=presentation['group_id'] if presentation else state['attendance'].camera_group(camera)
                    if state.get('camera_groups',{}).get(cid)!=effective_group:state['tracker'].cameras.pop(cid,None)
                    state.setdefault('camera_groups',{})[cid]=effective_group
                    results=state['tracker'].update(cid,faces,None if camera['role']=='entrance' else (effective_group if effective_group is not None else camera['group_id']),record_events=not presentation and not state['presentation'].for_camera(cid))
                    h,w=image.shape[:2]
                    for result in results:result['bbox']=[round(v/(w if i%2==0 else h),5) for i,v in enumerate(result['bbox'])]
                    return {'faces':results,'width':w,'height':h,'timing':{'detect_ms':round((detected-start)*1000,1),'embedding_ms':round((embedded-detected)*1000,1),'total_ms':round((time.perf_counter()-start)*1000,1),'recomputed':sum(f.embedding is not None for f in faces)},'gallery_version':state['store'].version}
                result=await asyncio.to_thread(process)
            # A revocation during inference also invalidates this result.
            try:camera_auth(request)
            except HTTPException:
                state['tracker'].cameras.pop(cid,None)
                raise
            with state['store'].db() as db:db.execute('UPDATE cameras SET last_seen=? WHERE id=?',(time.time(),cid))
            if presentation:
                await asyncio.to_thread(state['presentation'].observe,cid,result['faces'],presentation['id'])
                result['presentation']=True
            elif not await asyncio.to_thread(state['presentation'].for_camera,cid):
                await asyncio.to_thread(state['attendance'].observe,cid,result['faces'])
            result['received_at']=time.time();state['latest'][cid]=result
            return result
        finally:state['busy'].discard(cid)

    @app.post('/api/enroll/start')
    async def enroll_start(payload:EnrollIn,session=Depends(admin)):
        if not payload.consent:raise HTTPException(422,'Нужно согласие на обработку биометрических данных')
        if payload.retention_years not in {1,3}:raise HTTPException(422,'Срок хранения: 1 или 3 года')
        if not payload.surname.strip() or not payload.first_name.strip():raise HTTPException(422,'Введите имя и фамилию')
        if payload.person_id is not None:
            with state['store'].db() as db:
                if db.execute('SELECT 1 FROM persons WHERE id=? AND expires>?',(payload.person_id,time.time())).fetchone() is None:
                    raise HTTPException(404,'Участник не найден или срок хранения истёк')
        group_exists(payload.group_id)
        if payload.group_name.strip():
            if payload.group_id is not None:raise HTTPException(422,'Выберите группу по имени или по ID')
            name=payload.group_name.strip()
            with state['store'].lock,state['store'].db() as db:
                found=next((r for r in db.execute('SELECT id,name FROM groups') if r['name'].casefold()==name.casefold()),None)
                payload.group_id=found['id'] if found else db.execute('INSERT INTO groups(name) VALUES(?)',(name,)).lastrowid
        return start_draft(session,payload.person_id,' '.join(x.strip() for x in [payload.surname,payload.first_name,payload.middle_name] if x.strip()),payload.group_id,payload.retention_years,{key:getattr(payload,key) for key in FIELDS})

    def start_draft(session,person_id,name,group_id,years,details):
        if sum(d['owner']==session for d in state['drafts'].values())>=4 or len(state['drafts'])>=32:raise HTTPException(429,'Завершите или отмените предыдущую регистрацию')
        eid=secrets.token_urlsafe(24)
        state['drafts'][eid]={'person_id':person_id,'owner':session,'created':time.monotonic(),'name':name,'group_id':group_id,'years':years,'details':details,'samples':[],'baseline':None,'pitch_baseline':None,'side':None,'pitch_side':None,'hold_start':None,'bad_frames':0,'hold_step':0,'pause_started':None,'step_started':time.monotonic()}
        return {'enrollment_id':eid,'steps':5,'samples_per_step':2}

    @app.post('/api/persons/{pid}/biometrics/start')
    async def rescan_person(pid:int,session=Depends(admin)):
        with state['store'].db() as db:
            person=db.execute('SELECT * FROM persons WHERE id=? AND expires>?',(pid,time.time())).fetchone()
            if person is None:raise HTTPException(404,'Ученик не найден или срок хранения истёк')
            if not person['consent_at'] or person['consent_at']>time.time():raise HTTPException(422,'Сначала необходимо оформить согласие на обработку биометрических данных')
            # Existing consent/retention cover replacement of this person's samples.
            # All metadata comes from the DB. No new person and no retention extension.
            return start_draft(session,pid,person['name'],person['group_id'],1,{key:person[key] for key in FIELDS})

    def draft_for(eid,session):
        draft=state['drafts'].get(eid)
        if draft is None or draft['owner']!=session:raise HTTPException(404,'Регистрация не найдена')
        if time.monotonic()-draft['created']>settings.enroll_ttl:
            state['drafts'].pop(eid,None);raise HTTPException(410,'Время регистрации истекло. Начните заново')
        return draft

    @app.post('/api/enroll/{eid}/sample')
    async def enroll_sample(eid:str,request:Request,session=Depends(admin)):
        draft=draft_for(eid,session)
        if eid in state['enroll_busy']:raise HTTPException(409,'Образец уже обрабатывается')
        state['enroll_busy'].add(eid)
        try:
            samples=draft['samples'];step=len(samples)//2
            if step>=5:raise HTTPException(409,'Все образцы уже собраны')
            image=await frame_body(request)
            try:
                async with state['engine_lock']:face=await asyncio.to_thread(state['vision'].enrollment_face,image)
            except ValueError as error:
                draft_for(eid,session)
                draft['bad_frames']+=1
                if 'один человек' in str(error) or draft['bad_frames']>2:
                    draft['hold_start']=None
                elif draft['pause_started'] is None:draft['pause_started']=time.monotonic()
                return {'accepted':False,'samples':len(samples),'step':step+1,'reason':str(error),'problem':'один человек' in str(error),'hold_ms':0,'progress':0,'complete':False}
            draft_for(eid,session)
            if samples and float(samples[0]['embedding']@face.embedding)<.3:
                state['drafts'].pop(eid,None);raise HTTPException(409,'Это другой человек. Начните заново')
            yaw=face.quality['pose_proxy'];pitch=face.quality['pitch_proxy']
            reason='';sign=None
            if step==0:
                if abs(yaw)>20:reason='Смотрите прямо в камеру'
            elif step in (1,2):
                delta=yaw-draft['baseline'];sign=1 if delta>0 else -1
                if abs(delta)<settings.yaw_step:reason='Поверните голову ещё немного'
                elif abs(delta)>35:reason='Поверните голову чуть меньше'
                elif step==1 and draft['side'] is not None and sign!=draft['side']:reason='Сохраните поворот в ту же сторону'
                elif step==2 and sign==draft['side']:reason='Теперь поверните голову в другую сторону'
            else:
                delta=pitch-draft['pitch_baseline'];sign=1 if delta>0 else -1
                if abs(yaw-draft['baseline'])>18:reason='Держите голову ровнее, смотрите на камеру'
                elif abs(delta)<settings.pitch_step:reason='Немного поднимите подбородок' if step==3 else 'Немного опустите подбородок'
                elif abs(delta)>30:reason='Наклоните голову чуть меньше'
                elif step==3 and draft['pitch_side'] is not None and sign!=draft['pitch_side']:reason='Сохраните наклон в ту же сторону'
                elif step==4 and sign==draft['pitch_side']:reason='Теперь наклоните голову в другую сторону'
            now=time.monotonic()
            if reason:
                draft['bad_frames']+=1
                if draft['bad_frames']>2:draft['hold_start']=None
                elif draft['pause_started'] is None:draft['pause_started']=now
                return {'accepted':False,'samples':len(samples),'step':step+1,'reason':reason,'problem':False,'quality':face.quality,'hold_ms':0,'progress':0,'complete':False}
            if draft['hold_start'] is None:
                draft['hold_start']=now;draft['pause_started']=None
            elif draft['pause_started'] is not None:
                draft['hold_start']+=now-draft['pause_started'];draft['pause_started']=None
            draft['bad_frames']=0
            held=now-draft['hold_start']
            if held<settings.enroll_hold:
                return {'accepted':False,'samples':len(samples),'step':step+1,'reason':'Не двигайтесь, сохраняйте положение','problem':False,'quality':face.quality,'hold_ms':round(held*1000),'progress':held/max(settings.enroll_hold,.001),'complete':False}
            if step==0:
                draft['baseline']=float(np.mean([s['proxy'] for s in samples]+[yaw]))
                draft['pitch_baseline']=float(np.mean([s['pitch'] for s in samples]+[pitch]))
            elif step==1:draft['side']=sign
            elif step==3:draft['pitch_side']=sign
            poses=['front','side_a','side_b','pitch_a','pitch_b']
            samples.append({'pose':poses[step],'embedding':face.embedding,'proxy':yaw,'pitch':pitch})
            draft['hold_start']=None;draft['pause_started']=None
            if len(samples)%2==0:draft['step_started']=now
            return {'accepted':True,'samples':len(samples),'step':min(5,len(samples)//2+1),'step_samples':len(samples)%2,'quality':face.quality,'hold_ms':round(held*1000),'progress':1,'complete':len(samples)==10}
        finally:state['enroll_busy'].discard(eid)

    @app.post('/api/enroll/{eid}/finish')
    async def enroll_finish(eid:str,session=Depends(admin)):
        draft=draft_for(eid,session)
        if eid in state['enroll_busy']:raise HTTPException(409,'Образец ещё обрабатывается')
        if len(draft['samples'])!=10:raise HTTPException(422,'Нужно по два образца каждого из пяти ракурсов')
        state['enroll_busy'].add(eid)
        try:
            try:
                result=await asyncio.to_thread(state['store'].register,draft['name'],draft['group_id'],draft['years'],draft['samples'],draft['details'],draft['person_id'])
            except ValueError as error:raise HTTPException(409,str(error)) from error
            state['drafts'].pop(eid,None);return result
        finally:state['enroll_busy'].discard(eid)

    @app.post('/api/enroll/{eid}/retry')
    async def enroll_retry(eid:str,session=Depends(admin)):
        draft=draft_for(eid,session)
        if eid in state['enroll_busy']:raise HTTPException(409,'Кадр ещё обрабатывается')
        draft['hold_start']=None;draft['pause_started']=None;draft['bad_frames']=0
        return {'ok':True}

    @app.delete('/api/enroll/{eid}')
    async def enroll_cancel(eid:str,session=Depends(admin)):
        draft_for(eid,session);state['drafts'].pop(eid,None);return {'ok':True}

    from .portal import register_portal
    from .push import register_push
    register_push(app,state,user,admin)
    register_portal(app,state,admin,user)
    register_person_details(app,state,admin)
    register_attendance(app,state,settings,user,admin)
    from .alerts import register_alerts
    register_alerts(app,state,user,admin)
    from .schedule import register_schedule
    register_schedule(app,state,user,admin)
    from .presentation import register_presentation
    register_presentation(app,state,admin)
    from .reports import register_reports
    register_reports(app,state,user,admin,settings)
    from .exceptions import register_exceptions
    register_exceptions(app,state,admin)
    from .maintenance import register_maintenance
    register_maintenance(app,state,admin)
    register_stream(app,state,settings,COOKIE)
    return app

app=create_app()
