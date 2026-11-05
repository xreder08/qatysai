"""Recipient accounts and private in-app notifications. No external messaging."""
import secrets,time
from typing import Literal
from argon2 import PasswordHasher
from fastapi import Depends,HTTPException
from pydantic import BaseModel,Field

class AccountIn(BaseModel):
    login:str=Field(min_length=3,max_length=60,pattern=r'^[a-zA-Z0-9_.-]+$')
    name:str=Field(min_length=1,max_length=120)
    role:Literal['teacher','curator','parent']
    password:str=Field(default='',max_length=128)
    person_ids:list[int]=Field(default_factory=list,max_length=100)
    group_ids:list[int]=Field(default_factory=list,max_length=100)

class Assignment(BaseModel):
    group_id:int|None=None

class CuratorGroups(BaseModel):
    group_ids:list[int]=Field(min_length=1,max_length=100)

class ParentPersons(BaseModel):
    person_ids:list[int]=Field(min_length=1,max_length=100)

def register_portal(app,state,admin,user):
    def scope(db,identity):
        if identity['role']=='admin':return [r['id'] for r in db.execute('SELECT id FROM persons WHERE expires>?',(time.time(),))]
        if identity['role']=='parent':
            return [r['id'] for r in db.execute('SELECT p.id FROM persons p JOIN user_persons up ON p.id=up.person_id WHERE up.user_id=? AND p.expires>?',(identity['id'],time.time()))]
        if identity['role']=='teacher':return [r['id'] for r in db.execute('SELECT DISTINCT p.id FROM persons p JOIN user_groups ug ON ug.group_id=p.group_id WHERE ug.user_id=? AND p.expires>?',(identity['id'],time.time()))]
        raise HTTPException(403,'Этот кабинет недоступен')

    @app.get('/api/accounts')
    async def accounts(session=Depends(admin)):
        with state['store'].db() as db:
            rows=[dict(r) for r in db.execute('SELECT id,login,name,role,active FROM users ORDER BY id DESC')]
            for row in rows:
                row['people']=[dict(r) for r in db.execute('SELECT p.id,p.name FROM user_persons up JOIN persons p ON p.id=up.person_id WHERE up.user_id=?',(row['id'],))]
                row['groups']=[dict(r) for r in db.execute('SELECT g.id,g.name FROM user_groups ug JOIN groups g ON g.id=ug.group_id WHERE ug.user_id=?',(row['id'],))]
        return rows

    @app.post('/api/accounts')
    async def create_account(payload:AccountIn,session=Depends(admin)):
        if payload.role=='curator':payload.role='teacher'
        if payload.role=='parent' and payload.group_ids:raise HTTPException(422,'Родителю назначают детей, а не группы')
        if payload.role=='teacher' and payload.person_ids:raise HTTPException(422,'Куратору назначают группы')
        name=payload.name.strip()
        if not name:raise HTTPException(422,'Введите имя получателя')
        password=payload.password or secrets.token_urlsafe(12)
        if len(password)<12:raise HTTPException(422,'Пароль должен содержать минимум 12 символов')
        ids=set(payload.person_ids if payload.role=='parent' else payload.group_ids)
        if not ids:raise HTTPException(422,'Назначьте хотя бы одного участника или группу')
        with state['store'].lock,state['store'].db() as db:
            if db.execute('SELECT 1 FROM users WHERE login=?',(payload.login,)).fetchone() or db.execute('SELECT 1 FROM admin WHERE login=?',(payload.login,)).fetchone():raise HTTPException(409,'Этот логин уже занят')
            table='persons' if payload.role=='parent' else 'groups'
            for item in ids:
                record=db.execute(f'SELECT * FROM {table} WHERE id=?',(item,)).fetchone()
                if not record or (table=='persons' and record['expires']<=time.time()):raise HTTPException(422,'Участник или группа недоступны')
            uid=db.execute('INSERT INTO users(login,name,role,password_hash) VALUES(?,?,?,?)',(payload.login,name,payload.role,PasswordHasher().hash(password))).lastrowid
            relation='user_persons' if payload.role=='parent' else 'user_groups'
            field='person_id' if payload.role=='parent' else 'group_id'
            db.executemany(f'INSERT INTO {relation}(user_id,{field}) VALUES(?,?)',[(uid,item) for item in ids])
        return {'id':uid,'login':payload.login,'password':password,'one_time_display':True}

    @app.delete('/api/accounts/{uid}')
    async def delete_account(uid:int,session=Depends(admin)):
        with state['store'].lock,state['store'].db() as db:
            if not db.execute('DELETE FROM users WHERE id=?',(uid,)).rowcount:raise HTTPException(404,'Получатель не найден')
        return {'ok':True}

    @app.patch('/api/accounts/{uid}/persons')
    async def parent_persons(uid:int,payload:ParentPersons,session=Depends(admin)):
        ids=set(payload.person_ids)
        with state['store'].lock,state['store'].db() as db:
            if not db.execute("SELECT 1 FROM users WHERE id=? AND role='parent'",(uid,)).fetchone():raise HTTPException(404,'Родитель не найден')
            for pid in ids:
                if not db.execute('SELECT 1 FROM persons WHERE id=? AND expires>?',(pid,time.time())).fetchone():raise HTTPException(422,'Участник недоступен')
            db.execute('DELETE FROM user_persons WHERE user_id=?',(uid,))
            db.executemany('INSERT INTO user_persons(user_id,person_id) VALUES(?,?)',[(uid,pid) for pid in ids])
            # A parent never acquires group scope, including legacy assignments.
            db.execute('DELETE FROM user_groups WHERE user_id=?',(uid,))
            placeholders=','.join('?' for _ in ids)
            db.execute(f'''UPDATE notifications SET dismissed_at=COALESCE(dismissed_at,?) WHERE user_id=? AND event_id IN
                (SELECT id FROM events WHERE person_id NOT IN ({placeholders}))''',[time.time(),uid,*ids])
        return {'ok':True}

    @app.patch('/api/accounts/{uid}/groups')
    async def curator_groups(uid:int,payload:CuratorGroups,session=Depends(admin)):
        with state['store'].lock,state['store'].db() as db:
            if not db.execute("SELECT 1 FROM users WHERE id=? AND role='teacher'",(uid,)).fetchone():raise HTTPException(404,'Куратор не найден')
            for gid in set(payload.group_ids):
                if not db.execute('SELECT 1 FROM groups WHERE id=?',(gid,)).fetchone():raise HTTPException(422,'Группа не найдена')
            db.execute('DELETE FROM user_groups WHERE user_id=?',(uid,))
            db.executemany('INSERT INTO user_groups(user_id,group_id) VALUES(?,?)',[(uid,gid) for gid in set(payload.group_ids)])
        return {'ok':True}

    @app.get('/api/persons/{pid}/groups-history')
    async def membership_history(pid:int,session=Depends(admin)):
        with state['store'].db() as db:
            if not db.execute('SELECT 1 FROM persons WHERE id=? AND expires>?',(pid,time.time())).fetchone():raise HTTPException(404,'Участник не найден')
            return [dict(r) for r in db.execute('SELECT m.started_at,m.ended_at,g.name group_name FROM person_memberships m LEFT JOIN groups g ON g.id=m.group_id WHERE m.person_id=? ORDER BY m.started_at,m.id',(pid,))]

    @app.patch('/api/persons/{pid}/group')
    async def assign_group(pid:int,payload:Assignment,session=Depends(admin)):
        with state['store'].lock,state['store'].db() as db:
            if payload.group_id is not None and not db.execute('SELECT 1 FROM groups WHERE id=?',(payload.group_id,)).fetchone():raise HTTPException(422,'Группа не найдена')
            current=db.execute('SELECT group_id FROM persons WHERE id=? AND expires>?',(pid,time.time())).fetchone()
            if not current:raise HTTPException(404,'Участник не найден')
            if current['group_id']!=payload.group_id:
                now=time.time();db.execute('UPDATE person_memberships SET ended_at=? WHERE person_id=? AND ended_at IS NULL',(now,pid))
                db.execute('INSERT INTO person_memberships(person_id,group_id,started_at) VALUES(?,?,?)',(pid,payload.group_id,now))
                db.execute('UPDATE persons SET group_id=? WHERE id=?',(payload.group_id,pid))
        state['store'].refresh();return {'ok':True}

    @app.delete('/api/cameras/{cid}')
    async def delete_camera(cid:int,session=Depends(admin)):
        with state['store'].lock,state['store'].db() as db:
            changed=db.execute('UPDATE cameras SET active=0,token_hash=NULL,activation_hash=NULL,deleted_at=? WHERE id=? AND deleted_at IS NULL',(time.time(),cid)).rowcount
            if not changed:raise HTTPException(404,'Камера уже удалена')
        state['revoked_cameras'].add(cid);state['stream_publish'](cid,None)
        state['previews'].pop(cid,None);state['latest'].pop(cid,None);state['tracker'].cameras.pop(cid,None)
        return {'ok':True,'events_preserved':True}

    @app.get('/api/portal')
    async def portal(identity=Depends(user)):
        if identity['role']=='admin':raise HTTPException(403,'Используйте кабинет администратора')
        if identity['role']=='parent':
            with state['store'].db() as db:
                ids=scope(db,identity);people=[];events=[];notifications=[]
                if ids:
                    placeholders=','.join('?' for _ in ids)
                    people=[dict(r) for r in db.execute(f'''SELECT p.id,p.name,g.name group_name,
                        (SELECT MAX(e.observed_at) FROM events e WHERE e.person_id=p.id) last_seen
                        FROM persons p LEFT JOIN groups g ON g.id=p.group_id
                        WHERE p.id IN ({placeholders}) ORDER BY p.name''',ids)]
                    events=[dict(r) for r in db.execute(f'''SELECT e.person_id,p.name,e.observed_at,c.room
                        FROM events e JOIN persons p ON p.id=e.person_id JOIN cameras c ON c.id=e.camera_id
                        WHERE e.person_id IN ({placeholders}) ORDER BY e.id DESC LIMIT 30''',ids)]
                    rows=db.execute(f'''SELECT n.id,n.read_at,e.person_id,p.name,g.name group_name,
                        e.observed_at,c.room FROM notifications n JOIN events e ON e.id=n.event_id
                        JOIN persons p ON p.id=e.person_id LEFT JOIN groups g ON g.id=p.group_id
                        JOIN cameras c ON c.id=e.camera_id
                        WHERE n.user_id=? AND n.dismissed_at IS NULL AND p.id IN ({placeholders})
                        ORDER BY n.id DESC LIMIT 100''',[identity['id'],*ids])
                    notifications=[{**dict(r),'source':'event','kind':'arrived','resolved_at':None,
                        'lesson_title':'Появление зафиксировано',
                        'message':r['name']+': появление зафиксировано'+(' · '+r['room'] if r['room'] else '')+'.'} for r in rows]
            return {'role':'parent','people':people,'groups':[],'events':events,'notifications':notifications,'unread':sum(n['read_at'] is None for n in notifications)}
        with state['store'].db() as db:
            ids=scope(db,identity);people=[];notifications=[];events=[]
            groups=[dict(r) for r in db.execute('SELECT g.id,g.name FROM groups g JOIN user_groups ug ON ug.group_id=g.id WHERE ug.user_id=? ORDER BY g.name',(identity['id'],))] if identity['role']=='teacher' else []
            if ids:
                placeholders=','.join('?' for _ in ids)
                people=[dict(r) for r in db.execute(f'''SELECT p.id,p.name,g.name group_name,
                    (SELECT MAX(e.observed_at) FROM events e WHERE e.person_id=p.id) last_seen
                    FROM persons p LEFT JOIN groups g ON g.id=p.group_id WHERE p.id IN ({placeholders}) ORDER BY p.name''',ids)]
                notifications=[dict(r) for r in db.execute(f'''SELECT n.id,n.person_id,n.read_at,n.created_at observed_at,n.kind,n.message,n.resolved_at,p.name,g.name group_name,l.title lesson_title,l.room
                    FROM attendance_notices n JOIN lessons l ON l.id=n.lesson_id JOIN groups g ON g.id=l.group_id JOIN persons p ON p.id=n.person_id
                    JOIN user_groups ug ON ug.group_id=l.group_id AND ug.user_id=n.user_id
                    WHERE n.user_id=? AND n.dismissed_at IS NULL AND p.id IN ({placeholders}) AND p.group_id=l.group_id ORDER BY (n.kind='arrived'),(n.read_at IS NOT NULL OR n.resolved_at IS NOT NULL),n.id DESC LIMIT 100''',[identity['id'],*ids])]
                events=[dict(r) for r in db.execute(f'''SELECT e.observed_at,p.name,c.name camera,c.room
                    FROM events e JOIN persons p ON p.id=e.person_id JOIN cameras c ON c.id=e.camera_id
                    WHERE p.id IN ({placeholders}) ORDER BY e.id DESC LIMIT 30''',ids)]
                sightings=[{**dict(r),'source':'event','kind':'sighting','resolved_at':None,
                    'lesson_title':'Появление зафиксировано',
                    'message':'Камера зафиксировала появление ученика. Присутствие на паре учитывается отдельно.'}
                    for r in db.execute(f'''SELECT n.id,n.read_at,e.person_id,p.name,g.name group_name,
                        e.observed_at,c.room FROM notifications n JOIN events e ON e.id=n.event_id
                        JOIN persons p ON p.id=e.person_id JOIN groups g ON g.id=p.group_id
                        JOIN cameras c ON c.id=e.camera_id
                        JOIN user_groups ug ON ug.group_id=p.group_id AND ug.user_id=n.user_id
                        WHERE n.user_id=? AND n.dismissed_at IS NULL AND p.id IN ({placeholders})
                        AND EXISTS(SELECT 1 FROM person_memberships m WHERE m.person_id=p.id
                            AND m.group_id=ug.group_id AND m.started_at<=e.observed_at
                            AND (m.ended_at IS NULL OR m.ended_at>e.observed_at))
                        ORDER BY e.observed_at DESC,n.id DESC LIMIT 100''',[identity['id'],*ids])]
                # One camera arrival should not produce two almost identical cards.
                notifications=[n for n in notifications if n['kind']!='arrived' or not any(
                    x['person_id']==n['person_id'] and abs(x['observed_at']-n['observed_at'])<=120 for x in sightings)]+sightings
            notifications=[{**dict(r),'source':'admin','name':'QatysAI','group_name':'Уведомление','lesson_title':'Сообщение платформы','room':'','resolved_at':None} for r in db.execute("SELECT id,kind,message,created_at observed_at,read_at FROM curator_messages m WHERE user_id=? AND m.dismissed_at IS NULL AND (person_id IS NULL OR EXISTS(SELECT 1 FROM persons p JOIN user_groups ug ON ug.group_id=p.group_id WHERE p.id=m.person_id AND ug.user_id=m.user_id AND p.expires>strftime('%s','now'))) ORDER BY id DESC LIMIT 30",(identity['id'],))]+notifications
        return {'role':identity['role'],'people':people,'groups':groups,'events':events,'notifications':notifications,'unread':sum(n['read_at'] is None and n['resolved_at'] is None and n['kind']!='arrived' for n in notifications)}

    @app.post('/api/notifications/{nid}/read')
    async def read_notification(nid:int,identity=Depends(user)):
        if identity['role']=='admin':raise HTTPException(403,'Уведомление относится к получателю')
        with state['store'].db() as db:
            ids=scope(db,identity)
            row=db.execute('SELECT n.id,e.person_id FROM notifications n JOIN events e ON e.id=n.event_id WHERE n.id=? AND n.user_id=?',(nid,identity['id'])).fetchone()
            if not row or row['person_id'] not in ids:raise HTTPException(404,'Уведомление не найдено')
            db.execute('UPDATE notifications SET read_at=COALESCE(read_at,?) WHERE id=?',(time.time(),nid))
        return {'ok':True}

    @app.delete('/api/notifications/{nid}')
    async def dismiss_event_notification(nid:int,identity=Depends(user)):
        if identity['role'] not in {'parent','teacher'}:raise HTTPException(403,'Уведомление относится к получателю')
        with state['store'].lock,state['store'].db() as db:
            ids=scope(db,identity)
            row=db.execute('SELECT n.id,e.person_id FROM notifications n JOIN events e ON e.id=n.event_id WHERE n.id=? AND n.user_id=?',(nid,identity['id'])).fetchone()
            if not row or row['person_id'] not in ids:raise HTTPException(404,'Уведомление не найдено')
            db.execute('UPDATE notifications SET dismissed_at=COALESCE(dismissed_at,?) WHERE id=?',(time.time(),nid))
        return {'ok':True}

    @app.delete('/api/notifications')
    async def clear_event_notifications(identity=Depends(user)):
        if identity['role'] not in {'parent','teacher'}:raise HTTPException(403,'Уведомления доступны получателю')
        with state['store'].lock,state['store'].db() as db:
            ids=scope(db,identity)
            if ids:
                placeholders=','.join('?' for _ in ids)
                db.execute(f'''UPDATE notifications SET dismissed_at=? WHERE user_id=? AND dismissed_at IS NULL
                    AND event_id IN (SELECT id FROM events WHERE person_id IN ({placeholders}))''',[time.time(),identity['id'],*ids])
        return {'ok':True}

    @app.delete('/api/curator/notifications/{source}/{nid}')
    async def dismiss_notice(source:str,nid:int,identity=Depends(user)):
        if identity['role']!='teacher':raise HTTPException(403,'Уведомления доступны куратору')
        if source=='event':return await dismiss_event_notification(nid,identity)
        if source not in {'admin','attendance'}:raise HTTPException(422,'Неизвестный тип уведомления')
        table='curator_messages' if source=='admin' else 'attendance_notices'
        with state['store'].lock,state['store'].db() as db:
            if not db.execute(f'UPDATE {table} SET dismissed_at=COALESCE(dismissed_at,?) WHERE id=? AND user_id=?',(time.time(),nid,identity['id'])).rowcount:raise HTTPException(404,'Уведомление не найдено')
        return {'ok':True}
    @app.delete('/api/curator/notifications')
    async def clear_notices(identity=Depends(user)):
        if identity['role']!='teacher':raise HTTPException(403,'Уведомления доступны куратору')
        with state['store'].lock,state['store'].db() as db:
            for table in ('attendance_notices','curator_messages'):db.execute(f'UPDATE {table} SET dismissed_at=? WHERE user_id=? AND dismissed_at IS NULL',(time.time(),identity['id']))
            db.execute('UPDATE notifications SET dismissed_at=? WHERE user_id=? AND dismissed_at IS NULL',(time.time(),identity['id']))
        return {'ok':True}
