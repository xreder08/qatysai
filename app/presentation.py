"""Admin-operated virtual lesson, isolated in RAM; real camera identification only.

Uses the production Attendance/alerts rules on a minimal in-memory database.
Only clearly labelled curator messages leave the sandbox, never attendance rows.
"""
import asyncio, sqlite3, threading, time, uuid
from contextlib import contextmanager
from datetime import datetime
from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field
from .attendance import Attendance, LOCAL_TZ, day_bounds
from .alerts import evaluate


class Start(BaseModel):
    person_id:int=Field(gt=0)
    camera_id:int=Field(gt=0)
    title:str=Field(min_length=1,max_length=100)


class Advance(BaseModel):
    minute:int=Field(ge=0,le=90)
    run_id:str=Field(min_length=1,max_length=40)


class MemoryStore:
    def __init__(self):
        self.lock=threading.RLock()
        self.conn=sqlite3.connect(':memory:',check_same_thread=False)
        self.conn.row_factory=sqlite3.Row

    @contextmanager
    def db(self):
        with self.lock:
            yield self.conn
            self.conn.commit()


class Presentation:
    TTL=1200
    TABLES=('groups','persons','cameras','users','user_groups','person_memberships',
        'lessons','schedules','schedule_exceptions','attendance','attendance_corrections','attendance_notices',
        'campus_visits','curator_messages','push_tests','push_subscriptions','push_jobs','alert_policy')

    def __init__(self,state,settings):
        self.state=state;self.settings=settings;self.lock=threading.RLock();self.run=None

    def close(self):
        with self.lock:
            if self.run:
                self.state['tracker'].cameras.pop(self.run['camera_id'],None)
                self.run['memory'].conn.close()
            self.run=None

    def current(self):
        if self.run and time.monotonic()-self.run['created']>self.TTL:self.close()
        return self.run

    def for_camera(self,cid):
        with self.lock:
            r=self.current()
            return {'id':r['id'],'group_id':r['group_id']} if r and r['camera_id']==cid else None

    def validate(self,db,r):
        person=db.execute('SELECT * FROM persons WHERE id=? AND expires>? AND group_id=?',
            (r['person_id'],time.time(),r['group_id'])).fetchone()
        camera=db.execute('SELECT id FROM cameras WHERE id=? AND active=1 AND deleted_at IS NULL',(r['camera_id'],)).fetchone()
        if not person or not camera:raise HTTPException(409,'Ученик или камера изменились. Начните показ заново.')
        return person

    def start(self,payload):
        title=payload.title.strip()
        if not title:raise HTTPException(422,'Укажите название пары')
        with self.lock,self.state['store'].lock,self.state['store'].db() as db:
            person=db.execute('SELECT * FROM persons WHERE id=? AND expires>?',(payload.person_id,time.time())).fetchone()
            camera=db.execute('SELECT * FROM cameras WHERE id=? AND active=1 AND deleted_at IS NULL',(payload.camera_id,)).fetchone()
            if not person or person['group_id'] is None:raise HTTPException(409,'Выберите действующего ученика с группой')
            if not camera:raise HTTPException(404,'Камера не найдена')
            recipients=list(db.execute("SELECT u.id,u.name,u.login FROM users u JOIN user_groups ug ON ug.user_id=u.id WHERE u.active=1 AND u.role='teacher' AND ug.group_id=?",(person['group_id'],)))
            if not recipients:raise HTTPException(409,'Назначьте куратору группу этого ученика')
            self.close();memory=MemoryStore()
            for name in self.TABLES:
                sql=db.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?",(name,)).fetchone()[0]
                memory.conn.execute(sql)
            now=datetime.now(LOCAL_TZ);base,_=day_bounds(now.strftime('%Y-%m-%d'));base+=9*3600
            group=dict(db.execute('SELECT * FROM groups WHERE id=?',(person['group_id'],)).fetchone())
            def insert(table,values):
                memory.conn.execute(f"INSERT INTO {table}({','.join(values)}) VALUES({','.join('?' for _ in values)})",list(values.values()))
            insert('groups',group)
            insert('persons',{'id':person['id'],'name':person['name'],'group_id':person['group_id'],
                'consent_at':base-1,'expires':base+86400,'model':person['model']})
            insert('person_memberships',{'person_id':person['id'],'group_id':person['group_id'],'started_at':base-1})
            insert('cameras',{'id':camera['id'],'name':camera['name'],'room':camera['room'] or 'Кабинет',
                'group_id':person['group_id'],'class_camera':1,'role':'class'})
            for recipient in recipients:
                insert('users',{'id':recipient['id'],'name':recipient['name'],'login':recipient['login'],'role':'teacher','password_hash':''})
                insert('user_groups',{'user_id':recipient['id'],'group_id':person['group_id']})
            # Exactly the same 15/90-minute rule, without changing real policy.
            policy=dict(db.execute('SELECT * FROM alert_policy WHERE id=1').fetchone());policy['arrival_grace_minutes']=15
            policy['coverage_minutes']=min(10,policy['coverage_minutes']);insert('alert_policy',policy)
            insert('schedules',{'id':1,'group_id':person['group_id'],'weekday':now.weekday(),
                'title':title,'room':camera['room'] or 'Кабинет','start_minute':540,'end_minute':630})
            insert('lessons',{'id':1,'group_id':person['group_id'],'title':title,'started_at':base,
                'evaluated_at':base,'schedule_id':1,'planned_end':base+5400,'room':camera['room'] or 'Кабинет'})
            memory.conn.commit()
            self.run={'id':uuid.uuid4().hex,'created':time.monotonic(),'person_id':person['id'],
                'person_name':person['name'],'group_id':person['group_id'],'group_name':group['name'],
                'camera_id':camera['id'],'camera_name':camera['name'],'title':title,'room':camera['room'],
                'base':base,'elapsed':0,'memory':memory,'engine':Attendance(memory,self.settings),
                'last_frame':None,'quality_ok':False,'present':False,'forwarded':{},'timeline':[],
                'curators':[recipient['name'] for recipient in recipients],
                'push_devices':db.execute('SELECT count(*) FROM push_subscriptions WHERE active=1 AND user_id IN (SELECT user_id FROM user_groups WHERE group_id=?)',(person['group_id'],)).fetchone()[0] if self.settings.push_enabled else 0}
            self.state['tracker'].cameras.pop(camera['id'],None)
            return self.status()

    def forward(self,r):
        with r['memory'].db() as memory,self.state['store'].lock,self.state['store'].db() as db:
            person=self.validate(db,r)
            notices=memory.execute('SELECT * FROM attendance_notices ORDER BY id').fetchall()
            for n in notices:
                if n['id'] in r['forwarded']:
                    if n['resolved_at']:
                        db.execute('UPDATE curator_messages SET resolved_at=COALESCE(resolved_at,?) WHERE id=?',(time.time(),r['forwarded'][n['id']]))
                    continue
                if not db.execute("SELECT 1 FROM users u JOIN user_groups ug ON ug.user_id=u.id WHERE u.id=? AND u.active=1 AND u.role='teacher' AND ug.group_id=?",(n['user_id'],r['group_id'])).fetchone():continue
                stamp=time.time();kind='presentation_'+n['kind']
                message=f"Ускоренный показ · {person['name']}, группа {r['group_name']}. {n['message']}"
                mid=db.execute('INSERT INTO curator_messages(user_id,message,created_at,kind,person_id,resolved_at) VALUES(?,?,?,?,?,?)',
                    (n['user_id'],message,stamp,kind,r['person_id'],stamp if n['resolved_at'] else None)).lastrowid
                r['forwarded'][n['id']]=mid
                if self.settings.push_enabled and not n['resolved_at']:
                    db.execute('INSERT INTO push_tests(subscription_id,created_at,due,message_id) SELECT id,?,?,? FROM push_subscriptions WHERE user_id=? AND active=1',(stamp,stamp,mid,n['user_id']))
            # One timeline entry per event, regardless of the number of curators.
            r['timeline']=[{'kind':n['kind'],'message':n['message'],'minute':round((n['created_at']-r['base'])/60,1),
                'resolved':bool(n['resolved_at'])} for n in notices if n['user_id']==notices[0]['user_id']] if notices else []

    def observe(self,cid,faces,run_id):
        with self.lock:
            r=self.current()
            if not r or r['id']!=run_id or r['camera_id']!=cid:return
            r['last_frame']=time.monotonic()
            words=('размы','темно','мелк','далеко','свет','поверн','недостаточно','пересвеч')
            r['quality_ok']=not faces or not all(any(w in (f.get('reason') or '').lower() for w in words) for f in faces)
            r['present']=r['quality_ok'] and any(f.get('person_id')==r['person_id'] and f.get('attendance_ok') for f in faces)
            if r['elapsed']>=5400 or not r['quality_ok']:return
            evidence=[{'person_id':r['person_id'],'attendance_ok':True}] if r['present'] else []
            r['engine'].observe(cid,evidence,r['base']+r['elapsed'])
            try:self.forward(r)
            except HTTPException:self.close()

    def advance(self,payload):
        with self.lock:
            r=self.current()
            if not r or payload.run_id!=r['id']:raise HTTPException(409,'Показ завершён или заменён. Обновите панель.')
            target=payload.minute*60
            if target<r['elapsed']:raise HTTPException(409,'Для возврата времени начните новый показ')
            if target==r['elapsed']:return self.status()
            if r['last_frame'] is None or time.monotonic()-r['last_frame']>min(10,self.settings.camera_timeout):raise HTTPException(409,'Нет свежего ответа камеры. Включите камеру и дождитесь изображения.')
            if not r['quality_ok']:raise HTTPException(409,'Кадр не прошёл проверку качества. Исправьте свет, резкость или расстояние.')
            with self.state['store'].db() as db:self.validate(db,r)
            evidence=[{'person_id':r['person_id'],'attendance_ok':True}] if r['present'] else []
            # Repeated health intervals are explicitly simulated, not asserted
            # about the physical camera's last 90 minutes.
            stride=max(1,min(5,self.settings.camera_timeout/2))
            cursor=r['elapsed']
            while cursor<min(target,5399):
                cursor=min(cursor+stride,target,5399)
                r['engine'].observe(r['camera_id'],evidence,r['base']+cursor)
            r['elapsed']=target
            with r['memory'].db() as memory:
                if target==5400:memory.execute('UPDATE lessons SET ended_at=planned_end WHERE id=1')
                evaluate(r['engine'],memory,r['base']+target+(1 if target==5400 else 0))
            self.forward(r)
            return self.status()

    def status(self):
        with self.lock:
            r=self.current()
            if not r:return {'active':False}
            with r['memory'].db() as db:
                seen=db.execute('SELECT first_seen FROM attendance WHERE person_id=?',(r['person_id'],)).fetchone()
            return {k:r[k] for k in ('id','person_id','person_name','group_id','group_name','camera_id','camera_name','title','room','elapsed','timeline','curators','push_devices')}|{
                'active':True,'completed':r['elapsed']==5400,'camera_online':r['last_frame'] is not None and time.monotonic()-r['last_frame']<=min(10,self.settings.camera_timeout),
                'quality_ok':r['quality_ok'],'present':r['present'],
                'first_seen_minute':round((seen['first_seen']-r['base'])/60,1) if seen else None,
                'expires_seconds':max(0,round(self.TTL-(time.monotonic()-r['created'])))}


def register_presentation(app,state,admin):
    @app.get('/api/presentation')
    async def status(identity=Depends(admin)):return await asyncio.to_thread(state['presentation'].status)

    @app.post('/api/presentation')
    async def start(payload:Start,identity=Depends(admin)):return await asyncio.to_thread(state['presentation'].start,payload)

    @app.post('/api/presentation/advance')
    async def advance(payload:Advance,identity=Depends(admin)):return await asyncio.to_thread(state['presentation'].advance,payload)

    @app.delete('/api/presentation')
    async def stop(identity=Depends(admin)):
        await asyncio.to_thread(state['presentation'].close)
        return {'active':False}
