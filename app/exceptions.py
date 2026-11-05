import time
from datetime import datetime
from fastapi import Depends,HTTPException
from pydantic import BaseModel,Field
from .attendance import day_bounds,LOCAL_TZ
from .schedule import minute

class ExceptionIn(BaseModel):
    schedule_id:int
    day:str
    cancelled:bool=False
    title:str|None=Field(default=None,max_length=100)
    room:str|None=Field(default=None,max_length=100)
    start:str|None=None
    end:str|None=None
    reason:str=Field(min_length=3,max_length=300)

def register_exceptions(app,state,admin):
    @app.get('/api/schedule-exceptions')
    async def listing(session=Depends(admin)):
        with state['store'].db() as db:
            return [dict(r) for r in db.execute('SELECT e.*,s.title original_title,g.name group_name FROM schedule_exceptions e JOIN schedules s ON s.id=e.schedule_id JOIN groups g ON g.id=s.group_id ORDER BY day DESC,e.id DESC LIMIT 200')]

    @app.post('/api/schedule-exceptions')
    async def save(p:ExceptionIn,session=Depends(admin)):
        start,ends=day_bounds(p.day);now=time.time()
        if ends<=now:raise HTTPException(422,'Прошедший день изменять нельзя')
        if len(p.reason.strip())<3:raise HTTPException(422,'Укажите причину')
        with state['store'].lock,state['store'].db() as db:
            plan=db.execute('SELECT * FROM schedules WHERE id=? AND active=1',(p.schedule_id,)).fetchone()
            if not plan:raise HTTPException(404,'Пара не найдена')
            day=datetime.fromtimestamp(start,LOCAL_TZ)
            if day.weekday()!=plan['weekday']:raise HTTPException(422,'В выбранный день этой пары нет: проверьте день недели')
            override=db.execute('SELECT * FROM schedule_exceptions WHERE schedule_id=? AND day=?',(p.schedule_id,p.day)).fetchone()
            plan=dict(plan)
            if override:
                for key in ['title','room','start_minute','end_minute']:
                    if override[key] is not None:plan[key]=override[key]
            begin=minute(p.start) if p.start else plan['start_minute'];end=minute(p.end) if p.end else plan['end_minute']
            title=p.title.strip() if p.title is not None else plan['title'];room=p.room.strip() if p.room is not None else plan['room']
            if not title or not room or begin>=end:raise HTTPException(422,'Проверьте предмет, кабинет и время')
            state['attendance'].sync_schedule(db,plan['group_id'],now)
            existing=db.execute('SELECT * FROM lessons WHERE schedule_id=? AND started_at>=? AND started_at<?',(p.schedule_id,start,ends)).fetchone()
            room_only=bool(existing and existing['started_at']==start+begin*60 and existing['planned_end']==start+end*60 and existing['title']==title)
            if not p.cancelled and (start+min(begin,plan['start_minute'])*60<=now or existing) and not room_only:raise HTTPException(409,'У начавшейся пары можно изменить только кабинет; время и предмет сохраняются')
            if existing and existing['ended_at'] is not None:raise HTTPException(409,'Завершённую пару изменять нельзя')
            if not p.cancelled:
                for other in state['attendance'].day_plans(db,day):
                    if other['id']!=p.schedule_id and not other['cancelled'] and begin<other['end_minute'] and end>other['start_minute'] and (other['group_id']==plan['group_id'] or other['room'].casefold()==room.casefold()):raise HTTPException(409,'Перенос пересекается с другой парой группы или кабинета')
            db.execute('INSERT INTO schedule_exceptions(schedule_id,day,cancelled,title,room,start_minute,end_minute,reason) VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(schedule_id,day) DO UPDATE SET cancelled=excluded.cancelled,title=excluded.title,room=excluded.room,start_minute=excluded.start_minute,end_minute=excluded.end_minute,reason=excluded.reason',(p.schedule_id,p.day,int(p.cancelled),title,room,begin,end,p.reason.strip()))
            if existing and not p.cancelled and room!=existing['room']:
                grace=db.execute('SELECT transfer_grace_minutes FROM alert_policy WHERE id=1').fetchone()[0]*60
                db.execute('UPDATE lessons SET room=?,grace_until=?,last_frame=NULL,evaluated_at=?,coverage_seconds=0 WHERE id=?',(room,now+grace,now,existing['id']))
                db.execute('UPDATE attendance SET away_since=NULL,missing_seconds=0,alerted=0 WHERE lesson_id=?',(existing['id'],))
                db.execute("UPDATE attendance_notices SET resolved_at=COALESCE(resolved_at,?) WHERE lesson_id=? AND kind IN ('entry_missing','long_absence')",(now,existing['id']))
            if p.cancelled and existing:db.execute('UPDATE lessons SET cancelled=1,ended_at=? WHERE id=?',(now,existing['id']))
        state['attendance'].tick();return {'ok':True}

    @app.delete('/api/schedule-exceptions/{eid}')
    async def remove(eid:int,session=Depends(admin)):
        with state['store'].lock,state['store'].db() as db:
            row=db.execute('SELECT e.*,s.start_minute original_start FROM schedule_exceptions e JOIN schedules s ON s.id=e.schedule_id WHERE e.id=?',(eid,)).fetchone()
            if not row:raise HTTPException(404,'Исключение не найдено')
            start,_=day_bounds(row['day'])
            if start+row['original_start']*60<=time.time():raise HTTPException(409,'Начавшуюся или прошедшую пару менять нельзя')
            db.execute('DELETE FROM schedule_exceptions WHERE id=?',(eid,))
        return {'ok':True}
