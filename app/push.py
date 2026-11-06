"""Encrypted Web Push for opt-in curators. No image payloads or public API bypass."""
import base64,json,os,threading,time
from urllib.parse import urlsplit
from fastapi import Depends,HTTPException
from pydantic import BaseModel,Field,field_validator

KINDS={'lesson_missing','lesson_absence','arrived','late','long_absence','entry_missing','missed_next_lesson','pattern'}
LABELS={'lesson_absence':'Не замечен за всю пару','lesson_missing':'Не появился на паре','arrived':'Пришёл на занятие','late':'Опоздание','long_absence':'Длительное отсутствие','entry_missing':'Не появился на паре','missed_next_lesson':'Не появился на следующей паре','pattern':'Повторные опоздания и пропуски'}

def b64(value):return base64.urlsafe_b64encode(value).decode().rstrip('=')
def decode(value):return base64.urlsafe_b64decode(value+'='*((-len(value))%4))

class Keys(BaseModel):
    p256dh:str=Field(max_length=200)
    auth:str=Field(max_length=100)
    @field_validator('p256dh','auth')
    @classmethod
    def validate_key(cls,value,info):
        from cryptography.hazmat.primitives.asymmetric import ec
        try:
            raw=decode(value)
            if info.field_name=='auth':
                if len(raw)!=16:raise ValueError()
            else:ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(),raw)
        except Exception:raise ValueError('Некорректный ключ push-подписки')
        return value

class Subscription(BaseModel):
    endpoint:str=Field(max_length=2048)
    keys:Keys
    @field_validator('endpoint')
    @classmethod
    def safe_endpoint(cls,value):
        url=urlsplit(value);host=url.hostname or ''
        allowed=host in {'fcm.googleapis.com','updates.push.services.mozilla.com','web.push.apple.com'} or host.endswith('.push.apple.com') or host.endswith('.notify.windows.com')
        if url.scheme!='https' or url.username or url.password or url.port not in (None,443) or not allowed:
            raise ValueError('Разрешены только HTTPS push-сервисы браузеров')
        return value

class Endpoint(BaseModel):
    endpoint:str=Field(max_length=2048)

def enqueue(db,notice_id,user_id,kind,now):
    if kind in KINDS:
        db.execute('''INSERT OR IGNORE INTO push_jobs(notice_id,subscription_id,next_try)
            SELECT ?,id,? FROM push_subscriptions WHERE user_id=? AND active=1''',(notice_id,now,user_id))

class PushService:
    def __init__(self,store,settings):
        self.store=store;self.settings=settings;self.enabled=settings.push_enabled;self.lock=threading.Lock();self.public_key=None
        if not self.enabled:return
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.hazmat.primitives import serialization
        self.private_path=settings.data/'push-vapid-private.pem'
        if not self.private_path.exists():
            key=ec.generate_private_key(ec.SECP256R1())
            self.private_path.write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
        else:key=serialization.load_pem_private_key(self.private_path.read_bytes(),password=None)
        self.public_key=b64(key.public_key().public_bytes(serialization.Encoding.X962,serialization.PublicFormat.UncompressedPoint))
        self.sender=self.send

    def send(self,subscription,payload):
        import requests
        from pywebpush import webpush,WebPushException
        class NoRedirects(requests.Session):
            def post(self,*args,**kwargs):kwargs['allow_redirects']=False;return super().post(*args,**kwargs)
        try:
            with NoRedirects() as session:
                result=webpush(subscription_info=subscription,data=json.dumps(payload,ensure_ascii=False),
                    vapid_private_key=str(self.private_path),vapid_claims={'sub':self.settings.push_subject},
                    ttl=300,timeout=5,requests_session=session)
            return result.status_code
        except WebPushException as error:
            return error.response.status_code if error.response is not None else 503

    def flush_sightings(self,now):
        with self.store.db() as db:
            jobs=[dict(r) for r in db.execute("SELECT * FROM event_push_jobs WHERE status='pending' AND next_try<=? ORDER BY id LIMIT 3",(now,))]
        for job in jobs:
            with self.store.db() as db:
                row=db.execute('''SELECT n.*,e.observed_at,p.name,p.expires,c.room,s.subscription
                    FROM notifications n JOIN events e ON e.id=n.event_id JOIN persons p ON p.id=e.person_id
                    JOIN cameras c ON c.id=e.camera_id JOIN users u ON u.id=n.user_id
                    JOIN user_groups ug ON ug.user_id=u.id AND ug.group_id=p.group_id
                    JOIN push_subscriptions s ON s.id=? AND s.user_id=u.id AND s.active=1
                    WHERE n.id=? AND u.active=1 AND u.role='teacher'
                    AND EXISTS(SELECT 1 FROM person_memberships m WHERE m.person_id=p.id
                        AND m.group_id=ug.group_id AND m.started_at<=e.observed_at
                        AND (m.ended_at IS NULL OR m.ended_at>e.observed_at))''',
                    (job['subscription_id'],job['notification_id'])).fetchone()
            if row is None or row['expires']<=now or row['read_at'] or row['dismissed_at'] or now-row['observed_at']>600:
                with self.store.db() as db:db.execute("UPDATE event_push_jobs SET status='skipped' WHERE id=?",(job['id'],))
                continue
            payload={'title':'QatysAI · Ученик замечен',
                'body':row['name']+(' · кабинет '+row['room'] if row['room'] else '')+'. Появление зафиксировано камерой.',
                'tag':'qatysai-event-'+str(row['id']),'url':'/'}
            try:code=self.sender(json.loads(row['subscription']),payload)
            except Exception:code=503
            attempts=job['attempts']+1
            status='sent' if 200<=code<300 else 'failed' if code in (404,410) or attempts>=5 else 'pending'
            with self.store.db() as db:
                if code in (404,410):db.execute('UPDATE push_subscriptions SET active=0 WHERE id=?',(job['subscription_id'],))
                db.execute('UPDATE event_push_jobs SET status=?,attempts=?,next_try=? WHERE id=?',
                    (status,attempts,now+min(180,5*2**attempts),job['id']))

    def flush(self):
        if not self.enabled or not self.lock.acquire(blocking=False):return
        try:
            now=time.time()
            with self.store.db() as db:tests=[dict(r) for r in db.execute("SELECT * FROM push_tests WHERE status='pending' AND due<=? ORDER BY id LIMIT 3",(now,))]
            for test in tests:
                with self.store.db() as db:sub=db.execute("SELECT s.subscription FROM push_subscriptions s JOIN users u ON u.id=s.user_id WHERE s.id=? AND s.active=1 AND u.active=1 AND u.role='teacher'",(test['subscription_id'],)).fetchone()
                code=410
                title='QatysAI · Проверка'
                body='Тестовое уведомление. Посещаемость учеников не изменена.'
                if test['message_id']:
                    with self.store.db() as db:
                        message=db.execute("SELECT m.* FROM curator_messages m WHERE id=? AND dismissed_at IS NULL AND resolved_at IS NULL AND (person_id IS NULL OR EXISTS(SELECT 1 FROM persons p JOIN user_groups ug ON ug.group_id=p.group_id WHERE p.id=m.person_id AND ug.user_id=m.user_id AND p.expires>strftime('%s','now')))",(test['message_id'],)).fetchone()
                    if not message:
                        with self.store.db() as db:db.execute("UPDATE push_tests SET status='failed' WHERE id=?",(test['id'],))
                        continue
                    body=message['message']
                    if message['kind']=='wrong_room':title='QatysAI · Другой кабинет'
                    elif message['kind']=='demo_absence':title='QatysAI · Сообщение администратора'
                    elif message['kind'].startswith('presentation_'):title='QatysAI · Показ · '+LABELS.get(message['kind'].removeprefix('presentation_'),'Посещаемость')
                if sub and now-test['created_at']<120:
                    try:code=self.sender(json.loads(sub['subscription']),{'title':title,'body':body,'tag':'qatysai-test-'+str(test['id']),'url':'/'})
                    except Exception:code=503
                with self.store.db() as db:
                    db.execute('UPDATE push_tests SET status=? WHERE id=?',('sent' if 200<=code<300 else 'failed',test['id']))
                    if code in (404,410):db.execute('UPDATE push_subscriptions SET active=0 WHERE id=?',(test['subscription_id'],))
            self.flush_sightings(now)
            with self.store.db() as db:jobs=[dict(r) for r in db.execute("SELECT * FROM push_jobs WHERE status='pending' AND next_try<=? ORDER BY id LIMIT 3",(now,))]
            for job in jobs:
                with self.store.db() as db:
                    row=db.execute('''SELECT n.*,p.name,p.expires,p.group_id,l.group_id lesson_group,s.subscription
                        FROM attendance_notices n JOIN persons p ON p.id=n.person_id JOIN lessons l ON l.id=n.lesson_id
                        JOIN users u ON u.id=n.user_id JOIN user_groups ug ON ug.user_id=u.id AND ug.group_id=l.group_id
                        JOIN push_subscriptions s ON s.id=? AND s.user_id=u.id AND s.active=1
                        WHERE n.id=? AND u.active=1 AND u.role='teacher' AND p.group_id=l.group_id''',(job['subscription_id'],job['notice_id'])).fetchone()
                    duplicate_sighting=row is not None and row['kind']=='arrived' and db.execute('''
                        SELECT 1 FROM notifications n JOIN events e ON e.id=n.event_id
                        WHERE n.user_id=? AND e.person_id=? AND ABS(e.observed_at-?)<=120 LIMIT 1''',
                        (row['user_id'],row['person_id'],row['created_at'])).fetchone() is not None
                if row is None or duplicate_sighting or row['expires']<=now or row['read_at'] or row['resolved_at'] or row['dismissed_at'] or now-row['created_at']>600:
                    with self.store.db() as db:db.execute("UPDATE push_jobs SET status='skipped' WHERE id=?",(job['id'],))
                    continue
                payload={'title':'QatysAI · '+LABELS.get(row['kind'],'Посещаемость'),'body':row['name']+'. '+row['message'],
                         'tag':'qatysai-notice-'+str(row['id']),'url':'/'}
                try:code=self.sender(json.loads(row['subscription']),payload)
                except Exception:code=503  # Never log endpoint, keys or student details.
                with self.store.db() as db:
                    if code in (404,410):
                        db.execute('UPDATE push_subscriptions SET active=0 WHERE id=?',(job['subscription_id'],))
                    attempts=job['attempts']+1
                    status='sent' if 200<=code<300 else 'failed' if code in (404,410) or attempts>=5 else 'pending'
                    db.execute('UPDATE push_jobs SET status=?,attempts=?,next_try=? WHERE id=?',(status,attempts,now+min(180,5*2**attempts),job['id']))
        finally:self.lock.release()

def register_push(app,state,user,admin):
    def curator(identity):
        if identity['role']!='teacher':raise HTTPException(403,'Push-уведомления доступны куратору')
        return identity['id']
    @app.get('/api/push/config')
    async def config(identity=Depends(user)):
        curator(identity);service=state['push']
        return {'enabled':service.enabled,'public_key':service.public_key}
    @app.post('/api/push/subscribe')
    async def subscribe(payload:Subscription,identity=Depends(user)):
        uid=curator(identity)
        if not state['push'].enabled:raise HTTPException(503,'Push-уведомления выключены на сервере')
        with state['store'].lock,state['store'].db() as db:
            current=db.execute('SELECT user_id FROM push_subscriptions WHERE endpoint=?',(payload.endpoint,)).fetchone()
            if current and current['user_id']!=uid:raise HTTPException(409,'Отключите прежнюю push-подписку в этом браузере')
            db.execute('''INSERT INTO push_subscriptions(user_id,endpoint,subscription,active) VALUES(?,?,?,1)
                ON CONFLICT(endpoint) DO UPDATE SET subscription=excluded.subscription,active=1''',(uid,payload.endpoint,json.dumps(payload.model_dump())))
        return {'ok':True}
    @app.post('/api/push/unsubscribe')
    async def unsubscribe(payload:Endpoint,identity=Depends(user)):
        uid=curator(identity)
        with state['store'].db() as db:db.execute('DELETE FROM push_subscriptions WHERE user_id=? AND endpoint=?',(uid,payload.endpoint))
        return {'ok':True}
    @app.post('/api/push/test')
    async def test_notification(payload:Endpoint,identity=Depends(user)):
        uid=curator(identity)
        if not state['push'].enabled:raise HTTPException(503,'Push выключены на сервере')
        now=time.time()
        with state['store'].lock,state['store'].db() as db:
            sub=db.execute('SELECT id FROM push_subscriptions WHERE endpoint=? AND user_id=? AND active=1',(payload.endpoint,uid)).fetchone()
            if sub is None:raise HTTPException(404,'Сначала включите уведомления на этом устройстве')
            if db.execute('SELECT 1 FROM push_tests WHERE subscription_id=? AND created_at>?',(sub['id'],now-30)).fetchone():raise HTTPException(429,'Повторить проверку можно через 30 секунд')
            db.execute('INSERT INTO push_tests(subscription_id,created_at,due) VALUES(?,?,?)',(sub['id'],now,now+10))
        return {'scheduled':True,'delay_seconds':10}

    @app.post('/api/accounts/{uid}/push-test')
    async def admin_test(uid:int,identity=Depends(admin)):
        now=time.time();message='Проверка уведомлений от администратора. QatysAI работает. Посещаемость учеников не изменена.'
        with state['store'].lock,state['store'].db() as db:
            if not db.execute("SELECT id FROM users WHERE id=? AND active=1 AND role='teacher'",(uid,)).fetchone():raise HTTPException(404,'Куратор не найден')
            if db.execute('SELECT 1 FROM curator_messages WHERE user_id=? AND created_at>?',(uid,now-30)).fetchone():raise HTTPException(429,'Повторить проверку можно через 30 секунд')
            mid=db.execute('INSERT INTO curator_messages(user_id,message,created_at) VALUES(?,?,?)',(uid,message,now)).lastrowid
            subscriptions=list(db.execute('SELECT id FROM push_subscriptions WHERE user_id=? AND active=1',(uid,))) if state['push'].enabled else []
            db.executemany('INSERT INTO push_tests(subscription_id,created_at,due,message_id) VALUES(?,?,?,?)',[(r['id'],now,now,mid) for r in subscriptions])
        return {'ok':True,'inbox':True,'push_devices':len(subscriptions)}
    @app.post('/api/curator/messages/{mid}/read')
    async def read_message(mid:int,identity=Depends(user)):
        uid=curator(identity)
        with state['store'].db() as db:
            if not db.execute('UPDATE curator_messages SET read_at=COALESCE(read_at,?) WHERE id=? AND user_id=?',(time.time(),mid,uid)).rowcount:raise HTTPException(404,'Сообщение не найдено')
        return {'ok':True}

    @app.post('/api/persons/{pid}/demo-absence')
    async def demo_absence(pid:int,identity=Depends(admin)):
        now=time.time();devices=0
        with state['store'].lock,state['store'].db() as db:
            person=db.execute('SELECT p.name,p.group_id,g.name group_name FROM persons p LEFT JOIN groups g ON g.id=p.group_id WHERE p.id=? AND p.expires>?',(pid,now)).fetchone()
            if not person:raise HTTPException(404,'Ученик не найден')
            recipients=db.execute("SELECT u.id FROM users u JOIN user_groups ug ON ug.user_id=u.id WHERE u.active=1 AND u.role='teacher' AND ug.group_id=?",(person['group_id'],)).fetchall()
            if not recipients:raise HTTPException(409,'Назначьте куратору группу этого ученика')
            if db.execute("SELECT 1 FROM curator_messages WHERE person_id=? AND kind='demo_absence' AND created_at>?",(pid,now-30)).fetchone():raise HTTPException(429,'Повторить отправку можно через 30 секунд')
            message=f"Сообщение администратора: {person['name']}, группа {person['group_name']} — отсутствует на паре. Отметки посещаемости не изменены."
            for recipient in recipients:
                mid=db.execute("INSERT INTO curator_messages(user_id,message,created_at,kind,person_id) VALUES(?,?,?,'demo_absence',?)",(recipient['id'],message,now,pid)).lastrowid
                subscriptions=list(db.execute('SELECT id FROM push_subscriptions WHERE user_id=? AND active=1',(recipient['id'],))) if state['push'].enabled else []
                db.executemany('INSERT INTO push_tests(subscription_id,created_at,due,message_id) VALUES(?,?,?,?)',[(sub['id'],now,now,mid) for sub in subscriptions]);devices+=len(subscriptions)
        return {'ok':True,'curators':len(recipients),'push_devices':devices,'demo':True}
