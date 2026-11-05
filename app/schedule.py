"""Weekly timetable and auditable manual corrections; no image storage."""
import time
from typing import Annotated
from fastapi import Depends,HTTPException
from pydantic import BaseModel,Field

class ScheduleIn(BaseModel):
    group_id:int
    weekday:int=Field(ge=0,le=6)
    title:str=Field(min_length=1,max_length=100)
    room:str=Field(min_length=1,max_length=100)
    start:str
    end:str

class ScheduleTemplateIn(BaseModel):
    model_config={'extra':'forbid'}
    group_id:int
    room:str=Field(min_length=1,max_length=100)
    weekdays:list[Annotated[int,Field(ge=0,le=6)]]=Field(min_length=1,max_length=7)
    start:str
    lessons_count:int=Field(default=3,ge=1,le=8)
    lesson_minutes:int=Field(default=90,ge=15,le=180)
    break_minutes:int=Field(default=10,ge=0,le=60)

class ScheduleBatchIn(BaseModel):
    lessons:list[ScheduleIn]=Field(min_length=1,max_length=8)

class CorrectionIn(BaseModel):
    status:str
    reason:str=Field(min_length=3,max_length=300)

def minute(value):
    try:
        h,m=map(int,value.split(':'))
        if not (0<=h<24 and 0<=m<60):raise ValueError()
        return h*60+m
    except ValueError:raise HTTPException(422,'Время должно быть ЧЧ:ММ')

def register_schedule(app,state,user,admin):
    def scope(db,identity,gid):
        if identity['role'] not in {'admin','teacher'}:raise HTTPException(403,'Расписание группы доступно куратору')
        if identity['role']!='admin' and not db.execute('SELECT 1 FROM user_groups WHERE user_id=? AND group_id=?',(identity['id'],gid)).fetchone():raise HTTPException(403,'Эта группа недоступна')

    @app.get('/api/schedules')
    async def plans(identity=Depends(user)):
        if identity['role'] not in {'admin','teacher'}:raise HTTPException(403,'Расписание группы доступно куратору')
        with state['store'].db() as db:
            rows=[dict(r) for r in db.execute('SELECT s.*,g.name group_name FROM schedules s JOIN groups g ON g.id=s.group_id WHERE active=1 ORDER BY weekday,start_minute')]
            if identity['role']!='admin':rows=[r for r in rows if db.execute('SELECT 1 FROM user_groups WHERE user_id=? AND group_id=?',(identity['id'],r['group_id'])).fetchone()]
        return rows

    @app.get('/api/schedules/day')
    async def day_schedule(group_id:int,day:str,identity=Depends(user)):
        from datetime import datetime
        from .attendance import day_bounds,LOCAL_TZ
        stamp,_=day_bounds(day)
        with state['store'].db() as db:
            scope(db,identity,group_id)
            group=db.execute('SELECT name FROM groups WHERE id=?',(group_id,)).fetchone()
            if not group:raise HTTPException(404,'Группа не найдена')
            plans=sorted(state['attendance'].day_plans(db,datetime.fromtimestamp(stamp,LOCAL_TZ),group_id),key=lambda p:p['start_minute'])
            for number,plan in enumerate(plans,1):
                exception=db.execute('SELECT id,reason FROM schedule_exceptions WHERE schedule_id=? AND day=?',(plan['id'],day)).fetchone()
                plan.update(lesson_number=number,exception_id=exception['id'] if exception else None,reason=exception['reason'] if exception else '')
        return {'group_id':group_id,'group_name':group['name'],'day':day,'lessons':plans}

    def save(db,p,sid=None):
        begin,end=minute(p.start),minute(p.end)
        if begin>=end:raise HTTPException(422,'Конец пары должен быть позже начала, в тот же день')
        if not p.title.strip() or not p.room.strip():raise HTTPException(422,'Введите предмет и кабинет')
        if not db.execute('SELECT 1 FROM groups WHERE id=?',(p.group_id,)).fetchone():raise HTTPException(422,'Группа не найдена')
        for row in db.execute('SELECT * FROM schedules WHERE active=1 AND weekday=? AND id!=?',(p.weekday,sid or -1)):
            if begin<row['end_minute'] and end>row['start_minute'] and (row['group_id']==p.group_id or row['room'].strip().casefold()==p.room.strip().casefold()):raise HTTPException(409,'В это время группа или кабинет уже заняты')
        # Editing creates a new version, preserving historical lesson titles/times.
        if sid:
            if not db.execute('UPDATE schedules SET active=0 WHERE id=? AND active=1',(sid,)).rowcount:raise HTTPException(404,'Запись не найдена')
            db.execute('UPDATE lessons SET ended_at=? WHERE schedule_id=? AND ended_at IS NULL',(time.time(),sid))
        return db.execute('INSERT INTO schedules(group_id,weekday,title,room,start_minute,end_minute) VALUES(?,?,?,?,?,?)',(p.group_id,p.weekday,p.title.strip(),p.room.strip(),begin,end)).lastrowid

    @app.post('/api/schedules')
    async def create(payload:ScheduleIn,identity=Depends(admin)):
        with state['store'].lock,state['store'].db() as db:sid=save(db,payload)
        state['attendance'].tick();return {'id':sid}

    @app.post('/api/schedules/batch')
    async def create_batch(payload:ScheduleBatchIn,identity=Depends(admin)):
        if len({(p.group_id,p.weekday) for p in payload.lessons})!=1:raise HTTPException(422,'Выберите одну группу и один день недели')
        with state['store'].lock,state['store'].db() as db:
            ids=[save(db,p) for p in payload.lessons]
        state['attendance'].tick();return {'created':len(ids),'ids':ids}

    @app.post('/api/schedules/template')
    async def create_template(payload:ScheduleTemplateIn,identity=Depends(admin)):
        begin=minute(payload.start)
        finish=begin+payload.lessons_count*payload.lesson_minutes+(payload.lessons_count-1)*payload.break_minutes
        if finish>=24*60:raise HTTPException(422,'Смена должна закончиться до полуночи. Уменьшите число пар или их длительность.')
        room=payload.room.strip()
        if not room:raise HTTPException(422,'Укажите кабинет')
        created=[];skipped=0
        # A conflict rolls back the entire template, including earlier days.
        with state['store'].lock,state['store'].db() as db:
            if not db.execute('SELECT 1 FROM groups WHERE id=?',(payload.group_id,)).fetchone():raise HTTPException(422,'Группа не найдена')
            for day in sorted(set(payload.weekdays)):
                for index in range(payload.lessons_count):
                    start=begin+index*(payload.lesson_minutes+payload.break_minutes)
                    end=start+payload.lesson_minutes;title=f'Пара {index+1}'
                    duplicate=db.execute('''SELECT id FROM schedules WHERE active=1 AND group_id=? AND weekday=?
                        AND lower(trim(room))=lower(?) AND start_minute=? AND end_minute=? AND title=?''',
                        (payload.group_id,day,room,start,end,title)).fetchone()
                    if duplicate:skipped+=1;continue
                    plan=ScheduleIn(group_id=payload.group_id,weekday=day,title=title,room=room,
                        start=f'{start//60:02}:{start%60:02}',end=f'{end//60:02}:{end%60:02}')
                    created.append(save(db,plan))
        if created:state['attendance'].tick()
        return {'created':len(created),'skipped':skipped,'ids':created}

    @app.put('/api/schedules/{sid}')
    async def edit(sid:int,payload:ScheduleIn,identity=Depends(admin)):
        with state['store'].lock,state['store'].db() as db:new_id=save(db,payload,sid)
        state['attendance'].tick();return {'id':new_id}

    @app.delete('/api/schedules/{sid}')
    async def delete(sid:int,identity=Depends(admin)):
        with state['store'].lock,state['store'].db() as db:
            if not db.execute('UPDATE schedules SET active=0 WHERE id=? AND active=1',(sid,)).rowcount:raise HTTPException(404,'Запись не найдена')
            db.execute('UPDATE lessons SET ended_at=? WHERE schedule_id=? AND ended_at IS NULL',(time.time(),sid))
        return {'ok':True}

    @app.post('/api/lessons/{lid}/persons/{pid}/correction')
    async def correct(lid:int,pid:int,payload:CorrectionIn,identity=Depends(user)):
        if payload.status not in ['attended','late','absent','excused','auto']:raise HTTPException(422,'Неверная отметка')
        if len(payload.reason.strip())<3:raise HTTPException(422,'Укажите причину исправления')
        with state['store'].lock,state['store'].db() as db:
            lesson=db.execute('SELECT * FROM lessons WHERE id=?',(lid,)).fetchone()
            if not lesson:raise HTTPException(404,'Пара не найдена')
            scope(db,identity,lesson['group_id'])
            if not db.execute('SELECT 1 FROM persons p WHERE id=? AND expires>? AND EXISTS(SELECT 1 FROM person_memberships m WHERE m.person_id=p.id AND m.group_id=? AND m.started_at<=? AND (m.ended_at IS NULL OR m.ended_at>?))',(pid,time.time(),lesson['group_id'],lesson['ended_at'] or time.time(),lesson['started_at'])).fetchone():raise HTTPException(404,'Ученик не найден')
            db.execute('INSERT INTO attendance_corrections(lesson_id,person_id,status,reason,actor,created_at) VALUES(?,?,?,?,?,?)',(lid,pid,payload.status,payload.reason.strip(),identity['login'],time.time()))
            if payload.status!='auto':db.execute("UPDATE attendance_notices SET resolved_at=COALESCE(resolved_at,?) WHERE lesson_id=? AND person_id=? AND kind IN ('entry_missing','long_absence','lesson_missing','lesson_absence','missed_next_lesson','late')",(time.time(),lid,pid))
            state['attendance']._summary_minute=None
        return {'ok':True}

    @app.get('/api/lessons/{lid}/corrections')
    async def history(lid:int,identity=Depends(user)):
        with state['store'].db() as db:
            lesson=db.execute('SELECT * FROM lessons WHERE id=?',(lid,)).fetchone()
            if not lesson:raise HTTPException(404,'Пара не найдена')
            scope(db,identity,lesson['group_id'])
            return [dict(r) for r in db.execute('SELECT c.*,p.name FROM attendance_corrections c JOIN persons p ON p.id=c.person_id WHERE lesson_id=? AND p.expires>? AND EXISTS(SELECT 1 FROM person_memberships m WHERE m.person_id=p.id AND m.group_id=? AND m.started_at<=? AND (m.ended_at IS NULL OR m.ended_at>?)) ORDER BY c.id DESC',(lid,time.time(),lesson['group_id'],lesson['ended_at'] or time.time(),lesson['started_at']))]
