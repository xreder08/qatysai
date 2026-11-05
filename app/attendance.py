"""Lesson presence from class-camera evidence, with grace and camera outage handling.

No cross-camera routes, photographs, inferred toilet trips, or automatic truancy.
Time is evaluated only during healthy class-camera recognition responses.
"""
import time
from datetime import datetime,timedelta,timezone
from fastapi import Depends,HTTPException,Query
from pydantic import BaseModel,Field

LOCAL_TZ=timezone(timedelta(hours=5))  # Local installation: Asia/Qyzylorda, UTC+05.

def day_bounds(day):
    try:start=datetime.strptime(day,'%Y-%m-%d').replace(tzinfo=LOCAL_TZ).timestamp()
    except ValueError:raise HTTPException(422,'Дата должна быть в формате ГГГГ-ММ-ДД')
    return start,start+86400

class LessonIn(BaseModel):
    group_id:int
    title:str=Field(default='Урок',min_length=1,max_length=100)

class ExcuseIn(BaseModel):
    reason:str=Field(max_length=100)
    minutes:int=Field(default=15,ge=1,le=60)

class ClassCameraIn(BaseModel):
    group_id:int|None=None
    class_camera:bool=True
    room:str|None=Field(default=None,max_length=100)
    role:str|None=None

class Attendance:
    def __init__(self,store,settings):self.store=store;self.settings=settings

    def day_plans(self,db,day,gid=None):
        rows=[dict(r) for r in db.execute('SELECT * FROM schedules WHERE active=1 AND weekday=?',(day.weekday(),)) if gid is None or r['group_id']==gid]
        date=day.strftime('%Y-%m-%d')
        for row in rows:
            exception=db.execute('SELECT * FROM schedule_exceptions WHERE schedule_id=? AND day=?',(row['id'],date)).fetchone()
            row['cancelled']=False
            if exception:
                row['cancelled']=bool(exception['cancelled'])
                for key in ['title','room','start_minute','end_minute']:
                    if exception[key] is not None:row[key]=exception[key]
        return rows

    def sync_schedule(self,db,gid,now):
        day=datetime.fromtimestamp(now,LOCAL_TZ)
        start,end=day_bounds(day.strftime('%Y-%m-%d'))
        plans=self.day_plans(db,day,gid)
        db.execute('UPDATE lessons SET ended_at=planned_end WHERE group_id=? AND ended_at IS NULL AND planned_end<=?',(gid,now))
        if db.execute('SELECT 1 FROM schedules WHERE group_id=? AND active=1',(gid,)).fetchone():
            db.execute('UPDATE lessons SET ended_at=? WHERE group_id=? AND ended_at IS NULL AND schedule_id IS NULL',(now,gid))
        for plan in plans:
            if plan['cancelled']:continue
            begins=start+plan['start_minute']*60;ends=start+plan['end_minute']*60
            if begins>now:continue
            db.execute('INSERT OR IGNORE INTO lessons(group_id,title,started_at,ended_at,evaluated_at,schedule_id,planned_end,room) VALUES(?,?,?,?,?,?,?,?)',(gid,plan['title'],begins,ends if now>=ends else None,now,plan['id'],ends,plan['room']))
        return db.execute('SELECT * FROM lessons WHERE group_id=? AND ended_at IS NULL',(gid,)).fetchone()

    def camera_group(self,camera,now=None):
        now=time.time() if now is None else now
        if camera['role']=='entrance':return None
        day=datetime.fromtimestamp(now,LOCAL_TZ);minute=day.hour*60+day.minute
        with self.store.db() as db:
            plans=[r for r in self.day_plans(db,day) if not r['cancelled'] and r['room'].strip().casefold()==camera['room'].strip().casefold()]
            has_schedule=db.execute('SELECT 1 FROM schedules WHERE active=1 AND lower(trim(room))=lower(trim(?))',(camera['room'],)).fetchone()
        if camera['class_camera'] and (plans or has_schedule):
            return next((p['group_id'] for p in plans if p['weekday']==day.weekday() and p['start_minute']<=minute<p['end_minute']),None)
        return camera['group_id']

    def tick(self):
        with self.store.lock,self.store.db() as db:
            for row in db.execute('SELECT DISTINCT group_id FROM schedules WHERE active=1').fetchall():self.sync_schedule(db,row['group_id'],time.time())
            from .alerts import evaluate
            evaluate(self,db,time.time())

    def automatic_day(self,db,gid,now):
        """One automatic observation period per local day; no curator action."""
        if db.execute('SELECT 1 FROM schedules WHERE group_id=? AND active=1',(gid,)).fetchone():return self.sync_schedule(db,gid,now)
        day=datetime.fromtimestamp(now,LOCAL_TZ).strftime('%Y-%m-%d')
        start,end=day_bounds(day)
        db.execute('UPDATE lessons SET ended_at=? WHERE group_id=? AND ended_at IS NULL AND started_at<?',(start,gid,start))
        row=db.execute('SELECT * FROM lessons WHERE group_id=? AND ended_at IS NULL',(gid,)).fetchone()
        if row is None:
            lid=db.execute('INSERT INTO lessons(group_id,title,started_at,evaluated_at) VALUES(?,?,?,?)',(gid,'Присутствие · '+day,now,now)).lastrowid
            row=db.execute('SELECT * FROM lessons WHERE id=?',(lid,)).fetchone()
        return row

    def notice(self,db,lesson,pid,kind,episode,message,now):
        inserted=db.execute('''INSERT OR IGNORE INTO attendance_notices(user_id,lesson_id,person_id,kind,episode,message,created_at)
            SELECT u.id,?,?,?,?,?,? FROM users u JOIN user_groups ug ON ug.user_id=u.id
            WHERE u.active=1 AND u.role='teacher' AND ug.group_id=? RETURNING id,user_id''',
            (lesson['id'],pid,kind,episode,message,now,lesson['group_id'])).fetchall()
        from .push import enqueue
        for row in inserted:enqueue(db,row['id'],row['user_id'],kind,now)

    def observe(self,camera_id,faces,now=None):
        now=time.time() if now is None else now;s=self.settings
        ids={f['person_id'] for f in faces if f.get('attendance_ok') and f.get('person_id')}
        with self.store.lock,self.store.db() as db:
            camera=db.execute('SELECT * FROM cameras WHERE id=? AND active=1 AND deleted_at IS NULL',(camera_id,)).fetchone()
            if not camera:return
            # Notify the student's own curator, without marking attendance in a foreign class.
            expected=self.camera_group(camera,now)
            for face in faces:
                if not face.get('observation_ok') or not face.get('person_id'):continue
                person=db.execute('SELECT * FROM persons WHERE id=? AND expires>?',(face['person_id'],now)).fetchone()
                if not person or person['group_id'] is None or expected is None or expected==person['group_id'] or not camera['class_camera']:continue
                group=db.execute('SELECT name FROM groups WHERE id=?',(person['group_id'],)).fetchone()
                day=datetime.fromtimestamp(now,LOCAL_TZ).strftime('%Y-%m-%d')
                message=f"{person['name']} (группа {group['name']}) замечен в кабинете {camera['room'] or camera['name']} у другой группы. Присутствие на своей паре не подтверждено. Проверьте расписание или перенос пары."
                curators=db.execute("SELECT u.id FROM users u JOIN user_groups ug ON ug.user_id=u.id WHERE u.active=1 AND u.role='teacher' AND ug.group_id=?",(person['group_id'],)).fetchall()
                for curator in curators:
                    row=db.execute("INSERT OR IGNORE INTO curator_messages(user_id,message,created_at,kind,person_id,camera_id,day) VALUES(?,?,?,'wrong_room',?,?,?) RETURNING id",(curator['id'],message,now,person['id'],camera_id,day)).fetchone()
                    if row and self.settings.push_enabled:
                        db.execute('INSERT INTO push_tests(subscription_id,created_at,due,message_id) SELECT id,?,?,? FROM push_subscriptions WHERE user_id=? AND active=1',(now,now,row['id'],curator['id']))
            if camera['role']=='entrance':
                day=datetime.fromtimestamp(now,LOCAL_TZ).strftime('%Y-%m-%d')
                for pid in ids:
                    if db.execute('SELECT 1 FROM persons WHERE id=? AND expires>?',(pid,now)).fetchone():
                        db.execute('INSERT INTO campus_visits(person_id,day,first_seen,last_seen,camera_id) VALUES(?,?,?,?,?) ON CONFLICT(person_id,day) DO UPDATE SET last_seen=excluded.last_seen,camera_id=excluded.camera_id',(pid,day,now,now,camera_id))
                return
            if not camera['class_camera']:return
            gid=self.camera_group(camera,now)
            if gid is None:return
            lesson=self.automatic_day(db,gid,now)
            if lesson is None or (lesson['schedule_id'] is not None and camera['room'].strip().casefold()!=lesson['room'].strip().casefold()):return
            quality_words=('размы','темно','мелк','далеко','свет','поверн','недостаточно','пересвеч')
            if faces and all(any(word in (f.get('reason') or '').lower() for word in quality_words) for f in faces):
                db.execute('UPDATE lessons SET last_frame=NULL,evaluated_at=? WHERE id=?',(now,lesson['id']));return
            members={r['id'] for r in db.execute('SELECT id FROM persons WHERE group_id=? AND expires>?',(lesson['group_id'],now))}
            ids.intersection_update(members)
            delta=max(0,now-lesson['evaluated_at'])
            covered=delta if lesson['last_frame'] is not None and delta<=s.camera_timeout else 0
            rows={r['person_id']:dict(r) for r in db.execute('SELECT * FROM attendance WHERE lesson_id=?',(lesson['id'],))}
            for pid in ids:
                row=rows.get(pid)
                if row is None:
                    db.execute('INSERT INTO attendance(lesson_id,person_id,first_seen,last_seen) VALUES(?,?,?,?)',(lesson['id'],pid,now,now))
                    db.execute("UPDATE attendance_notices SET resolved_at=COALESCE(resolved_at,?) WHERE lesson_id=? AND person_id=? AND kind IN ('entry_missing','missed_next_lesson','lesson_missing')",(now,lesson['id'],pid))
                    self.notice(db,lesson,pid,'arrived',0,'Ученик замечен в классе. Присутствие подтверждено камерой.',now)
                    from .alerts import policy
                    p=policy(db)
                    correction=db.execute('SELECT status FROM attendance_corrections WHERE lesson_id=? AND person_id=? ORDER BY id DESC LIMIT 1',(lesson['id'],pid)).fetchone()
                    if lesson['schedule_id'] is not None and now-lesson['started_at']>=p['late_minutes']*60 and lesson['coverage_seconds']+covered>=p['coverage_minutes']*60 and (not lesson['grace_until'] or now>=lesson['grace_until']) and (not correction or correction['status']=='auto'):
                        minutes=int((now-lesson['started_at'])//60)
                        stamp=datetime.fromtimestamp(now,LOCAL_TZ).strftime('%H:%M:%S')
                        self.notice(db,lesson,pid,'late',0,f"Опоздание на {minutes} мин: первое появление в {stamp} на паре «{lesson['title']}», кабинет {lesson['room']}. Камера работала; время вне её обзора не устанавливается.",now)
                else:
                    db.execute("UPDATE attendance_notices SET resolved_at=COALESCE(resolved_at,?) WHERE lesson_id=? AND person_id=? AND kind IN ('long_absence','entry_missing','missed_next_lesson','lesson_missing')",(now,lesson['id'],pid))
                    episode=row['episode']+(1 if row['away_since'] is not None else 0)
                    db.execute('UPDATE attendance SET last_seen=?,away_since=NULL,missing_seconds=0,alerted=0,episode=?,excuse=CASE WHEN away_since IS NOT NULL THEN NULL ELSE excuse END,excused_until=CASE WHEN away_since IS NOT NULL THEN NULL ELSE excused_until END WHERE lesson_id=? AND person_id=?',(now,episode,lesson['id'],pid))
            for pid,row in rows.items():
                if pid in ids or pid not in members or now-row['last_seen']<=s.presence_lost:continue
                # Do not count a camera outage as student absence. Count only the
                # observed part of this interval after the detection grace.
                seconds=min(covered,max(0,now-row['last_seen']-s.presence_lost))
                missing=row['missing_seconds']+seconds
                since=row['away_since'] or row['last_seen']+s.presence_lost
                alerted=row['alerted'];excused=row['excused_until'] is not None and row['excused_until']>now
                correction=db.execute('SELECT status FROM attendance_corrections WHERE lesson_id=? AND person_id=? ORDER BY id DESC LIMIT 1',(lesson['id'],pid)).fetchone()
                if correction and correction['status']=='excused':excused=True
                if excused:missing=row['missing_seconds']
                elif row['excused_until'] is not None:
                    missing=row['missing_seconds']+min(seconds,max(0,now-row['excused_until']))
                if missing>=s.absence_grace and not alerted and not excused and (not lesson['grace_until'] or now>=lesson['grace_until']):
                    alerted=1
                    if lesson['schedule_id'] is not None and (not lesson['grace_until'] or now>=lesson['grace_until']):
                        self.notice(db,lesson,pid,'long_absence',row['episode'],f"На паре «{lesson['title']}», кабинет {lesson['room']}, ученик не обнаруживается {round(missing/60)} мин. Требуется проверка; уход не доказан.",now)
                db.execute('UPDATE attendance SET away_since=?,missing_seconds=?,alerted=? WHERE lesson_id=? AND person_id=?',(since,missing,alerted,lesson['id'],pid))
            db.execute('UPDATE lessons SET last_frame=?,evaluated_at=?,coverage_seconds=coverage_seconds+? WHERE id=?',(now,now,covered,lesson['id']))

    def roster(self,db,lesson,now):
        rows=[dict(r) for r in db.execute('''SELECT p.id,p.name,g.name group_name,a.first_seen,a.last_seen,a.away_since,a.missing_seconds,a.excuse,a.excused_until,a.alerted
            FROM persons p JOIN groups g ON g.id=? LEFT JOIN attendance a ON a.person_id=p.id AND a.lesson_id=?
            WHERE p.expires>? AND EXISTS(SELECT 1 FROM person_memberships m WHERE m.person_id=p.id AND m.group_id=? AND m.started_at<=? AND (m.ended_at IS NULL OR m.ended_at>?)) ORDER BY p.name''',(lesson['group_id'],lesson['id'],now,lesson['group_id'],lesson['ended_at'] or now,lesson['started_at']))]
        healthy=bool(lesson['last_frame'] and now-lesson['last_frame']<=self.settings.camera_timeout)
        for row in rows:
            if lesson['ended_at'] is not None:status='review' if row['alerted'] else ('attended' if row['first_seen'] else 'not_seen')
            elif not healthy:status='no_camera'
            elif not row['first_seen']:status='not_seen'
            elif now-row['last_seen']<=self.settings.presence_lost:status='present'
            elif row['excused_until'] and row['excused_until']>now:status='excused'
            elif row['missing_seconds']>=self.settings.absence_grace:status='review'
            else:status='short_away'
            row['status']=status;row['absence_minutes']=round((row['missing_seconds'] or 0)/60,1)
            correction=db.execute('SELECT status,reason,actor,created_at FROM attendance_corrections WHERE lesson_id=? AND person_id=? ORDER BY id DESC LIMIT 1',(lesson['id'],row['id'])).fetchone()
            row['correction']=dict(correction) if correction else None
            row['summary']='late' if row['first_seen'] and lesson['schedule_id'] is not None and row['first_seen']>=lesson['started_at']+db.execute('SELECT late_minutes FROM alert_policy WHERE id=1').fetchone()[0]*60 else ('attended' if row['first_seen'] else 'unconfirmed')
            if correction and correction['status']!='auto':
                row['summary']=correction['status']
            row['late_minutes']=max(0,int((row['first_seen']-lesson['started_at'])//60)) if row['first_seen'] and row['summary']=='late' else 0
            row['source']='manual' if correction and correction['status']!='auto' else ('camera' if row['first_seen'] else 'insufficient')
            row['camera_coverage_minutes']=round(lesson['coverage_seconds']/60,1)
            visit=db.execute('SELECT first_seen,last_seen FROM campus_visits WHERE person_id=? AND day=?',(row['id'],datetime.fromtimestamp(lesson['started_at'],LOCAL_TZ).strftime('%Y-%m-%d'))).fetchone()
            row['entrance_seen']=visit['first_seen'] if visit else None
            row['requires_review']=row['status']=='review' 
        return rows,healthy

    def add_observations(self,db,rows,gid,start,end,lesson,now):
        """Separate sightings from class presence; never manufacture attendance.

        A daily view uses its local calendar day. A scheduled lesson uses only
        that lesson's period. Membership must include the event's timestamp.
        """
        for row in rows:
            row.update(last_observed_at=None,last_observed_room=None,observation_elsewhere=False)
        if not rows:return
        if lesson is not None and lesson['schedule_id'] is not None:
            start=max(start,lesson['started_at'])
            end=min(end,lesson['ended_at'] or lesson['planned_end'] or end)
        placeholders=','.join('?' for _ in rows)
        people={row['id']:row for row in rows}
        events=db.execute(f'''SELECT e.person_id,e.observed_at,c.room,c.group_id,c.class_camera,c.role
            FROM events e JOIN cameras c ON c.id=e.camera_id JOIN persons p ON p.id=e.person_id
            WHERE e.person_id IN ({placeholders}) AND e.observed_at>=? AND e.observed_at<?
            AND e.observed_at<=? AND p.expires>?
            AND EXISTS(SELECT 1 FROM person_memberships m WHERE m.person_id=e.person_id
                AND m.group_id=? AND m.started_at<=e.observed_at
                AND (m.ended_at IS NULL OR m.ended_at>e.observed_at))
            ORDER BY e.observed_at DESC,e.id DESC''',[*people,start,end,now,now,gid])
        found=set()
        for event in events:
            pid=event['person_id']
            if pid in found:continue
            found.add(pid);row=people[pid]
            row['last_observed_at']=event['observed_at'];row['last_observed_room']=event['room'] or None
            if event['class_camera'] and event['role']=='class':
                if lesson is not None and lesson['schedule_id'] is not None and lesson['room'] and event['room']:
                    row['observation_elsewhere']=event['room'].strip().casefold()!=lesson['room'].strip().casefold()
                else:
                    expected=self.camera_group(event,event['observed_at'])
                    row['observation_elsewhere']=expected is not None and expected!=gid
            if len(found)==len(people):break

def register_attendance(app,state,settings,user,admin):
    def allowed(db,identity,gid):
        if identity['role']=='admin':return
        if identity['role']!='teacher' or not db.execute('SELECT 1 FROM user_groups WHERE user_id=? AND group_id=?',(identity['id'],gid)).fetchone():raise HTTPException(403,'Эта группа недоступна')

    def lesson_for(db,identity,lid):
        row=db.execute('SELECT * FROM lessons WHERE id=?',(lid,)).fetchone()
        if not row:raise HTTPException(404,'Урок не найден')
        allowed(db,identity,row['group_id']);return row

    @app.patch('/api/cameras/{cid}/class')
    async def class_camera(cid:int,payload:ClassCameraIn,session=Depends(admin)):
        with state['store'].lock,state['store'].db() as db:
            if payload.group_id is not None and not db.execute('SELECT 1 FROM groups WHERE id=?',(payload.group_id,)).fetchone():raise HTTPException(422,'Группа не найдена')
            if payload.role is not None:
                if payload.role not in {'class','entrance','general'}:raise HTTPException(422,'Неверная роль камеры')
                payload.class_camera=payload.role=='class'
                if payload.role=='entrance':payload.group_id=None
                db.execute('UPDATE cameras SET role=? WHERE id=? AND deleted_at IS NULL',(payload.role,cid))
            else:db.execute("UPDATE cameras SET role=? WHERE id=?",('class' if payload.class_camera else 'general',cid))
            if payload.room is not None:db.execute('UPDATE cameras SET room=? WHERE id=?',(payload.room.strip(),cid))
            if not db.execute('UPDATE cameras SET group_id=?,class_camera=? WHERE id=? AND deleted_at IS NULL',(payload.group_id,int(payload.class_camera),cid)).rowcount:raise HTTPException(404,'Камера не найдена')
        state['tracker'].cameras.pop(cid,None);return {'ok':True}

    @app.post('/api/lessons')
    async def start_lesson(payload:LessonIn,identity=Depends(user)):
        now=time.time();title=payload.title.strip()
        if not title:raise HTTPException(422,'Введите название урока')
        with state['store'].lock,state['store'].db() as db:
            allowed(db,identity,payload.group_id)
            if not db.execute('SELECT 1 FROM groups WHERE id=?',(payload.group_id,)).fetchone():raise HTTPException(422,'Группа не найдена')
            if db.execute('SELECT 1 FROM lessons WHERE group_id=? AND ended_at IS NULL',(payload.group_id,)).fetchone():raise HTTPException(409,'В этой группе уже идёт урок')
            lid=db.execute('INSERT INTO lessons(group_id,title,started_at,created_by,evaluated_at) VALUES(?,?,?,?,?)',(payload.group_id,title,now,identity['id'],now)).lastrowid
        return {'id':lid,'started_at':now}

    @app.post('/api/lessons/{lid}/end')
    async def end_lesson(lid:int,identity=Depends(user)):
        with state['store'].lock,state['store'].db() as db:
            lesson=lesson_for(db,identity,lid)
            if lesson['ended_at'] is None:db.execute('UPDATE lessons SET ended_at=? WHERE id=?',(time.time(),lid))
        return {'ok':True}

    @app.get('/api/attendance')
    async def attendance(group_id:int,day:str=Query(default=''),lesson_id:int|None=None,identity=Depends(user)):
        now=time.time();selected_day=day or datetime.fromtimestamp(now,LOCAL_TZ).strftime('%Y-%m-%d');start,end=day_bounds(selected_day)
        with state['store'].lock,state['store'].db() as db:
            allowed(db,identity,group_id)
            if not db.execute('SELECT 1 FROM groups WHERE id=?',(group_id,)).fetchone():raise HTTPException(404,'Группа не найдена')
            if start<=now<end and lesson_id is None:state['attendance'].automatic_day(db,group_id,now)
            state['attendance'].sync_schedule(db,group_id,now)
            lessons=[dict(r) for r in db.execute('SELECT * FROM lessons WHERE cancelled=0 AND group_id=? AND started_at>=? AND started_at<? ORDER BY id DESC',(group_id,start,end))]
            selected=next((l for l in lessons if l['id']==lesson_id),None) if lesson_id else next((l for l in lessons if l['ended_at'] is None),lessons[0] if lessons else None)
            if lesson_id and selected is None:raise HTTPException(404,'Урок не найден для выбранной группы и даты')
            roster,healthy=state['attendance'].roster(db,selected,now) if selected else ([{'id':r['id'],'name':r['name'],'group_name':r['group_name'],'status':'not_started','first_seen':None,'last_seen':None,'away_since':None,'absence_minutes':0,'excuse':None} for r in db.execute('SELECT p.id,p.name,g.name group_name FROM persons p JOIN groups g ON g.id=p.group_id WHERE p.group_id=? AND p.expires>? ORDER BY p.name',(group_id,now))],False)
            state['attendance'].add_observations(db,roster,group_id,start,end,selected,now)
        with state['store'].db() as db:
            camera_rows=[dict(r) for r in db.execute('SELECT id,name,room,group_id,last_seen,active FROM cameras WHERE class_camera=1 AND deleted_at IS NULL') if (r['room'].strip().casefold()==selected['room'].strip().casefold() if selected and selected['room'] else r['group_id']==group_id)]
        configuration_warning=''
        if selected and selected['schedule_id'] is not None and not camera_rows:
            configuration_warning=f"Для пары нужна камера кабинета {selected['room']}. Проверьте кабинет в настройках камеры и расписании."
        for c in camera_rows:
            latest=state['latest'].get(c['id'],{})
            c['status']='offline' if not c['active'] or not c['last_seen'] or now-c['last_seen']>settings.camera_timeout else ('offline' if not latest.get('received_at') or now-latest['received_at']>settings.camera_timeout else ('poor_view' if latest.get('faces') and all(any(word in (f.get('reason') or '').lower() for word in ('размы','темно','мелк','далеко','свет','поверн','недостаточно','пересвеч')) for f in latest['faces']) else 'online'))
        return {'configuration_warning':configuration_warning,'day':selected_day,'lessons':lessons,'lesson':selected,'people':roster,'cameras':camera_rows,'camera_online':healthy,'grace_minutes':settings.absence_grace/60,'summary':{key:sum(p.get('summary')==key for p in roster) for key in ['attended','late','unconfirmed','absent','excused']}}

    @app.post('/api/lessons/{lid}/persons/{pid}/excuse')
    async def excuse(lid:int,pid:int,payload:ExcuseIn,identity=Depends(user)):
        now=time.time()
        with state['store'].lock,state['store'].db() as db:
            lesson=lesson_for(db,identity,lid)
            if lesson['ended_at']:raise HTTPException(409,'Урок завершён')
            if not db.execute('SELECT 1 FROM persons WHERE id=? AND group_id=? AND expires>?',(pid,lesson['group_id'],now)).fetchone():raise HTTPException(404,'Участник не найден')
            reason=payload.reason.strip();until=now+payload.minutes*60 if reason else None
            if not db.execute('UPDATE attendance SET excuse=?,excused_until=? WHERE lesson_id=? AND person_id=?',(reason or None,until,lid,pid)).rowcount:raise HTTPException(409,'Участник ещё не замечен на уроке')
        return {'ok':True}

    @app.post('/api/attendance/notifications/{nid}/read')
    async def read_notice(nid:int,identity=Depends(user)):
        with state['store'].db() as db:
            row=db.execute('SELECT n.id,l.group_id,p.group_id person_group FROM attendance_notices n JOIN lessons l ON l.id=n.lesson_id JOIN persons p ON p.id=n.person_id WHERE n.id=? AND n.user_id=?',(nid,identity['id'])).fetchone()
            if not row or row['person_group']!=row['group_id']:raise HTTPException(404,'Уведомление не найдено')
            allowed(db,identity,row['group_id'])
            db.execute('UPDATE attendance_notices SET read_at=COALESCE(read_at,?) WHERE id=?',(time.time(),nid))
        return {'ok':True}
