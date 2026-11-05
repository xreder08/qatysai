"""Scoped attendance reports and in-memory XLSX export (no image data)."""
import time,io,zipfile
from datetime import datetime
from xml.sax.saxutils import escape
from fastapi import Depends,HTTPException
from fastapi.responses import Response
from .attendance import day_bounds,LOCAL_TZ

LABELS={'attended':'Был замечен','late':'Опоздал','unconfirmed':'Не подтверждено','absent':'Отсутствовал (вручную)','excused':'Уважительная причина'}

def workbook(rows):
    def column(n):
        result=''
        while n:n,r=divmod(n-1,26);result=chr(65+r)+result
        return result
    sheet=[]
    for i,row in enumerate(rows,1):
        cells=[]
        for j,value in enumerate(row,1):
            if isinstance(value,(int,float)) and not isinstance(value,bool):
                cells.append(f'<c r="{column(j)}{i}" t="n"><v>{value}</v></c>')
                continue
            # Inline strings never become Excel formulas, even for names starting '='.
            value=''.join(c for c in str(value) if ord(c)>=32 or c in '\n\t')[:32767]
            cells.append(f'<c r="{column(j)}{i}" t="inlineStr"><is><t xml:space="preserve">{escape(value)}</t></is></c>')
        sheet.append(f'<row r="{i}">'+''.join(cells)+'</row>')
    ns='http://schemas.openxmlformats.org/spreadsheetml/2006/main'
    files={
        '[Content_Types].xml':'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>',
        '_rels/.rels':'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        'xl/workbook.xml':f'<workbook xmlns="{ns}" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Посещаемость" sheetId="1" r:id="rId1"/></sheets></workbook>',
        'xl/_rels/workbook.xml.rels':'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>',
        'xl/worksheets/sheet1.xml':f'<worksheet xmlns="{ns}"><sheetViews><sheetView workbookViewId="0"><pane ySplit="3" topLeftCell="A4" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews><cols><col min="1" max="10" width="23" customWidth="1"/></cols><sheetData>'+''.join(sheet)+f'</sheetData><autoFilter ref="A3:J{max(3,len(rows))}"/></worksheet>'}
    out=io.BytesIO()
    with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
        for name,body in files.items():z.writestr(name,'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'+body)
    return out.getvalue()

def register_reports(app,state,user,admin,settings):
    def report(identity,gid,start,end):
        if identity['role'] not in {'admin','teacher'}:raise HTTPException(403,'Отчёты группы доступны куратору')
        begins,_=day_bounds(start);_,ends=day_bounds(end)
        if ends<=begins or ends-begins>93*86400:raise HTTPException(422,'Выберите период от 1 до 93 дней')
        now=time.time()
        with state['store'].db() as db:
            if identity['role']!='admin' and not db.execute('SELECT 1 FROM user_groups WHERE user_id=? AND group_id=?',(identity['id'],gid)).fetchone():raise HTTPException(403,'Эта группа недоступна')
            group=db.execute('SELECT name FROM groups WHERE id=?',(gid,)).fetchone()
            if not group:raise HTTPException(404,'Группа не найдена')
            lessons=list(db.execute('SELECT * FROM lessons WHERE group_id=? AND started_at>=? AND started_at<? AND ended_at IS NOT NULL AND cancelled=0 ORDER BY started_at',(gid,begins,ends)))
            people=[dict(r) for r in db.execute('SELECT id,name,consent_at FROM persons p WHERE expires>? AND EXISTS(SELECT 1 FROM person_memberships m WHERE m.person_id=p.id AND m.group_id=? AND m.started_at<? AND (m.ended_at IS NULL OR m.ended_at>?)) ORDER BY name',(now,gid,ends,begins))]
            totals={p['id']:{**p,**{k:0 for k in LABELS},'lessons':0} for p in people};rows=[]
            for lesson in lessons:
                roster,_=state['attendance'].roster(db,lesson,now)
                for p in roster:
                    if totals[p['id']]['consent_at']>lesson['ended_at']:continue
                    summary=p['summary'];totals[p['id']][summary]+=1;totals[p['id']]['lessons']+=1
                    rows.append({'lesson_id':lesson['id'],'title':lesson['title'],'room':lesson['room'],'started_at':lesson['started_at'],'ended_at':lesson['ended_at'],'planned_end':lesson['planned_end'],'schedule_id':lesson['schedule_id'],'name':p['name'],'person_id':p['id'],'summary':summary,'first_seen':p['first_seen'],'last_seen':p['last_seen'],'camera_coverage_minutes':round(lesson['coverage_seconds']/60,1),'correction':p['correction']})
                    if len(rows)>50000:raise HTTPException(422,'Слишком большой отчёт: сократите период')
        return {'group':group['name'],'start':start,'end':end,'lessons':len(lessons),'people':list(totals.values()),'rows':rows,'note':'Только завершённые пары и дни. Не подтверждено — не прогул. Удалённые и истёкшие биометрические записи не включены.'}

    from .monthly import register_monthly
    register_monthly(app,state,user,report)

    @app.get('/api/attendance/report')
    async def get_report(group_id:int,start:str,end:str,identity=Depends(user)):
        return report(identity,group_id,start,end)

    @app.get('/api/attendance/report.xlsx')
    async def export(group_id:int,start:str,end:str,identity=Depends(user)):
        data=report(identity,group_id,start,end)
        def stamp(t):return datetime.fromtimestamp(t,LOCAL_TZ).strftime('%Y-%m-%d %H:%M') if t else ''
        rows=[['Группа',data['group'],'Период',start,end],['Только завершённые пары; не подтверждено не означает прогул. Время UTC+05.'],['Дата / начало','Пара','Кабинет','Ученик','Отметка','Первое обнаружение','Последнее обнаружение','Автор исправления','Причина','Минуты данных камеры']]
        for r in data['rows']:
            correction=r['correction'] or {}
            rows.append([stamp(r['started_at']),r['title'],r['room'],r['name'],LABELS[r['summary']],stamp(r['first_seen']),stamp(r['last_seen']),correction.get('actor',''),correction.get('reason',''),r['camera_coverage_minutes']])
        return Response(workbook(rows),media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',headers={'Content-Disposition':f'attachment; filename="attendance-{start}-{end}.xlsx"','Cache-Control':'no-store'})

    @app.get('/api/cameras/{cid}/diagnostics')
    async def diagnostics(cid:int,session=Depends(admin)):
        with state['store'].db() as db:
            cam=db.execute('SELECT id,name,room,active,last_seen FROM cameras WHERE id=? AND deleted_at IS NULL',(cid,)).fetchone()
            if not cam:raise HTTPException(404,'Камера не найдена')
        now=time.time();latest=state['latest'].get(cid,{})
        fresh=bool(cam['active'] and latest.get('received_at') and now-latest['received_at']<=settings.camera_timeout)
        faces=[]
        for face in latest.get('faces',[]) if fresh else []:
            q=face.get('quality',{});hints=[]
            if q.get('width_px',0)<60:hints.append('Лицо мелкое: для надёжного узнавания желательно 60+ px. Приблизьте камеру или измените обзор.')
            if q.get('brightness',0)<settings.brightness:hints.append('Мало света: добавьте освещение спереди лица.')
            if q.get('brightness',0)>240:hints.append('Пересвет: уберите яркий свет за человеком или напротив камеры.')
            if q.get('blur',0)<settings.observe_blur:hints.append('Кадр размытый: закрепите телефон, очистите объектив и проверьте фокус.')
            if q.get('det_score',0)<settings.observe_score:hints.append('Лицо видно недостаточно хорошо: направьте камеру на лица.')
            faces.append({'track_id':face.get('track_id'),'width_px':q.get('width_px'),'brightness':q.get('brightness'),'blur':q.get('blur'),'det_score':q.get('det_score'),'reason':face.get('reason') or 'Качество подходит','hints':hints})
        return {'camera':dict(cam),'status':'offline' if not fresh else ('no_faces' if not faces else ('attention' if any(f['hints'] for f in faces) else 'good')),'faces':faces,'age_seconds':round(now-latest['received_at'],1) if latest.get('received_at') else None,'thresholds':{'recommended_face_px':60,'minimum_face_px':settings.observe_size,'brightness':settings.brightness,'blur':settings.observe_blur,'det_score':settings.observe_score}}
