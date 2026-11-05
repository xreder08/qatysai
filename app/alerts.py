"""Fact-based curator alerts. Entrance sightings are not proof of staying inside."""
import time
from datetime import datetime
from fastapi import Depends,HTTPException
from pydantic import BaseModel,Field
from .attendance import LOCAL_TZ,day_bounds

class Policy(BaseModel):
    late_minutes:int=Field(default=10,ge=1,le=60)
    arrival_grace_minutes:int=Field(default=15,ge=15,le=60)
    coverage_minutes:int=Field(default=10,ge=1,le=60)
    transfer_grace_minutes:int=Field(default=10,ge=1,le=60)
    period_days:int=Field(default=30,ge=7,le=93)
    late_count:int=Field(default=3,ge=1,le=100)
    absent_count:int=Field(default=2,ge=1,le=100)
    unconfirmed_count:int=Field(default=3,ge=1,le=100)

def policy(db):return dict(db.execute('SELECT * FROM alert_policy WHERE id=1').fetchone())

def stats(attendance,db,gid,now):
    p=policy(db);begin=now-p['period_days']*86400
    students={r['id']:{'id':r['id'],'name':r['name'],'lessons':0,'late':0,'late_minutes':0,'absent':0,'unconfirmed':0,'attended':0,'excused':0,'no_data':0} for r in db.execute('SELECT id,name FROM persons WHERE group_id=? AND expires>? ORDER BY name',(gid,now))}
    lessons=db.execute('SELECT * FROM lessons WHERE group_id=? AND cancelled=0 AND schedule_id IS NOT NULL AND started_at>=? AND ended_at IS NOT NULL ORDER BY started_at',(gid,begin)).fetchall()
    for lesson in lessons:
        for row in attendance.roster(db,lesson,now)[0]:
            if row['id'] not in students:continue
            item=students[row['id']];item['lessons']+=1
            key='no_data' if row['summary']=='unconfirmed' and lesson['coverage_seconds']<p['coverage_minutes']*60 else row['summary']
            item[key]+=1
            if row['summary']=='late' and row['first_seen']:item['late_minutes']+=max(0,round((row['first_seen']-lesson['started_at'])/60))
    return {'period_days':p['period_days'],'people':list(students.values()),'policy':p}

def evaluate(attendance,db,now):
    p=policy(db)
    for lesson in db.execute('SELECT * FROM lessons WHERE schedule_id IS NOT NULL AND ended_at IS NULL AND cancelled=0').fetchall():
        if now-lesson['started_at']<p['arrival_grace_minutes']*60:continue
        if lesson['grace_until'] and now<lesson['grace_until']:continue
        if not lesson['last_frame'] or now-lesson['last_frame']>attendance.settings.camera_timeout:continue
        if lesson['coverage_seconds']<p['coverage_minutes']*60:continue
        day=datetime.fromtimestamp(lesson['started_at'],LOCAL_TZ).strftime('%Y-%m-%d')
        for person in attendance.roster(db,lesson,now)[0]:
            if person['first_seen'] or (person['correction'] and person['correction']['status']!='auto'):continue
            entry=db.execute('SELECT first_seen FROM campus_visits WHERE person_id=? AND day=? AND first_seen<=?',(person['id'],day,now)).fetchone()
            if entry:
                stamp=datetime.fromtimestamp(entry['first_seen'],LOCAL_TZ).strftime('%H:%M')
                attendance.notice(db,lesson,person['id'],'entry_missing',0,f'Замечен у входа в {stamp}. Присутствие на паре «{lesson["title"]}», кабинет {lesson["room"]}, не подтверждено спустя {p["arrival_grace_minutes"]} мин. Проверьте ситуацию; местонахождение неизвестно.',now)
            else:
                begin,_=day_bounds(day)
                previous=db.execute('''SELECT a.last_seen,l.title FROM attendance a JOIN lessons l ON l.id=a.lesson_id
                    WHERE a.person_id=? AND l.group_id=? AND l.cancelled=0 AND l.schedule_id IS NOT NULL
                    AND l.started_at>=? AND l.started_at<? AND a.last_seen<=? ORDER BY a.last_seen DESC LIMIT 1''',
                    (person['id'],lesson['group_id'],begin,lesson['started_at'],lesson['started_at'])).fetchone()
                if previous:
                    stamp=datetime.fromtimestamp(previous['last_seen'],LOCAL_TZ).strftime('%H:%M')
                    attendance.notice(db,lesson,person['id'],'missed_next_lesson',0,f'Был замечен на предыдущей паре «{previous["title"]}» в {stamp}, но на паре «{lesson["title"]}», кабинет {lesson["room"]}, не появился спустя {p["arrival_grace_minutes"]} мин. Проверьте причину; уход из колледжа не подтверждён.',now)
                else:
                    attendance.notice(db,lesson,person['id'],'lesson_missing',0,f'Присутствие ученика на паре «{lesson["title"]}», кабинет {lesson["room"]}, не подтверждено спустя {p["arrival_grace_minutes"]} мин после начала. Камера работает, но ученика не обнаружила. Проверьте ситуацию; отсутствие и его причина требуют подтверждения.',now)
    # A separate end-of-lesson result. Never infer an absence from an offline
    # camera, a late enrolment, a transfer, an excuse or a cancelled lesson.
    # The durable per-curator unique key makes restart/repeated ticks idempotent.
    for lesson in db.execute('''SELECT * FROM lessons WHERE schedule_id IS NOT NULL
        AND ended_at IS NOT NULL AND ended_at<=? AND ended_at>? AND cancelled=0''',(now,now-600)).fetchall():
        if not lesson['planned_end'] or lesson['ended_at']<lesson['planned_end'] or now<lesson['planned_end']:continue
        end=min(lesson['ended_at'],lesson['planned_end'] or lesson['ended_at'])
        duration=end-lesson['started_at']
        if duration<p['arrival_grace_minutes']*60:continue
        if not lesson['last_frame'] or end-lesson['last_frame']>attendance.settings.camera_timeout:continue
        # Near-continuous coverage is required for the whole-lesson statement.
        if lesson['coverage_seconds']<max(p['coverage_minutes']*60,duration*.9):continue
        if lesson['grace_until'] and lesson['grace_until']>lesson['started_at']:continue
        for person in attendance.roster(db,lesson,now)[0]:
            if person['first_seen'] or (person['correction'] and person['correction']['status']!='auto'):continue
            if not db.execute('''SELECT 1 FROM persons p JOIN person_memberships m ON m.person_id=p.id
                WHERE p.id=? AND p.consent_at<=? AND m.group_id=? AND m.started_at<=?
                AND (m.ended_at IS NULL OR m.ended_at>=?)''',
                (person['id'],lesson['started_at'],lesson['group_id'],lesson['started_at'],end)).fetchone():continue
            begins=datetime.fromtimestamp(lesson['started_at'],LOCAL_TZ).strftime('%H:%M')
            ends=datetime.fromtimestamp(end,LOCAL_TZ).strftime('%H:%M')
            message=f"Пара «{lesson['title']}» завершена: {begins}–{ends}, кабинет {lesson['room']}. Ученик не был замечен за всю пару ({round(duration/60)} мин). Камера работала почти всё занятие. Проверьте и подтвердите причину отсутствия."
            attendance.notice(db,lesson,person['id'],'lesson_absence',0,message,now)
            db.execute("UPDATE attendance_notices SET resolved_at=COALESCE(resolved_at,?) WHERE lesson_id=? AND person_id=? AND kind IN ('lesson_missing','entry_missing','missed_next_lesson')",(now,lesson['id'],person['id']))
    # Rolling summaries at most once per minute, not once per camera frame.
    if getattr(attendance,'_summary_minute',None)==int(now//60):return
    attendance._summary_minute=int(now//60)
    for g in db.execute('SELECT DISTINCT group_id FROM schedules').fetchall():
        gid=g['group_id'];latest=db.execute('SELECT * FROM lessons WHERE group_id=? AND cancelled=0 AND schedule_id IS NOT NULL AND ended_at IS NOT NULL ORDER BY ended_at DESC LIMIT 1',(gid,)).fetchone()
        if not latest:continue
        for item in stats(attendance,db,gid,now)['people']:
            if item['late']<p['late_count'] and item['absent']<p['absent_count'] and item['unconfirmed']<p['unconfirmed_count']:
                db.execute("UPDATE attendance_notices SET resolved_at=COALESCE(resolved_at,?) WHERE person_id=? AND kind='pattern' AND lesson_id IN (SELECT id FROM lessons WHERE group_id=?)",(now,item['id'],gid));continue
            message=f'За {p["period_days"]} дней: опоздания — {item["late"]} ({item["late_minutes"]} мин), отсутствие подтверждено куратором — {item["absent"]}, присутствие не подтверждено — {item["unconfirmed"]}. Требуется внимание куратора. Неподтверждённые пары не означают прогул.'
            previous=db.execute("SELECT * FROM attendance_notices WHERE person_id=? AND kind='pattern' AND resolved_at IS NULL AND lesson_id IN (SELECT id FROM lessons WHERE group_id=?) ORDER BY id DESC LIMIT 1",(item['id'],gid)).fetchone()
            if previous and previous['message']==message:continue
            if previous and now-previous['created_at']<86400:
                db.execute("UPDATE attendance_notices SET message=? WHERE person_id=? AND kind='pattern' AND resolved_at IS NULL AND lesson_id IN (SELECT id FROM lessons WHERE group_id=?)",(message,item['id'],gid));continue
            attendance.notice(db,latest,item['id'],'pattern',int(now//86400),message,now)

def register_alerts(app,state,user,admin):
    @app.get('/api/attendance/policy')
    async def get_policy(identity=Depends(admin)):
        with state['store'].db() as db:return policy(db)

    @app.put('/api/attendance/policy')
    async def set_policy(p:Policy,identity=Depends(admin)):
        if p.coverage_minutes>p.arrival_grace_minutes:raise HTTPException(422,'Время подтверждённой работы камеры не должно превышать ожидание после начала пары')
        values=p.model_dump()
        with state['store'].lock,state['store'].db() as db:db.execute('UPDATE alert_policy SET '+','.join(k+'=?' for k in values)+' WHERE id=1',list(values.values()))
        state['attendance']._summary_minute=None
        return {'ok':True}

    @app.get('/api/attendance/statistics')
    async def statistics(group_id:int,identity=Depends(user)):
        if identity['role'] not in {'admin','teacher'}:raise HTTPException(403,'Статистика группы доступна куратору')
        with state['store'].db() as db:
            if not db.execute('SELECT 1 FROM groups WHERE id=?',(group_id,)).fetchone():raise HTTPException(404,'Группа не найдена')
            if identity['role']!='admin' and not db.execute('SELECT 1 FROM user_groups WHERE user_id=? AND group_id=?',(identity['id'],group_id)).fetchone():raise HTTPException(403,'Группа недоступна')
            return stats(state['attendance'],db,group_id,time.time())
