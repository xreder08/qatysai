"""Monthly missed teaching hours. Unconfirmed evidence is never an absence."""
import calendar,copy,io,re,zipfile
from datetime import datetime
from decimal import Decimal,ROUND_HALF_UP
from functools import lru_cache
from pathlib import Path
from xml.etree import ElementTree as ET
from fastapi import Depends,HTTPException,Query
from fastapi.responses import Response
from .attendance import LOCAL_TZ

NS='http://schemas.openxmlformats.org/spreadsheetml/2006/main'
MONTHS=['Қаңтар','Ақпан','Наурыз','Сәуір','Мамыр','Маусым','Шілде','Тамыз','Қыркүйек','Қазан','Қараша','Желтоқсан']
STATUS={'attended':'Был замечен','late':'Опоздал','absent':'Отсутствовал (вручную)','excused':'Уважительная причина','unconfirmed':'Не подтверждено'}
def tag(name):return '{'+NS+'}'+name
def col(n):
    value=''
    while n:n,r=divmod(n-1,26);value=chr(65+r)+value
    return value
def number(value):return float(Decimal(str(value)).quantize(Decimal('.01'),rounding=ROUND_HALF_UP))
def safe(value):return ''.join(c for c in str(value) if ord(c)>=32 or c in '\n\t')[:32767]

@lru_cache(maxsize=1)
def template():
    with zipfile.ZipFile(Path(__file__).parent/'assets'/'monthly-template.xlsx') as z:return {n:z.read(n) for n in z.namelist()}

def cell(row,index,value,style,formula=None):
    node=ET.SubElement(row,tag('c'),{'r':col(index)+row.get('r'),'s':str(style)})
    if value is None:return node
    if formula:
        ET.SubElement(node,tag('f')).text=formula;ET.SubElement(node,tag('v')).text=str(value)
    elif isinstance(value,(int,float)):
        ET.SubElement(node,tag('v')).text=str(value)
    else:
        node.set('t','inlineStr');text=ET.SubElement(ET.SubElement(node,tag('is')),tag('t'));text.set('{http://www.w3.org/XML/1998/namespace}space','preserve');text.text=safe(value)
    return node

def export_month(data):
    files=template().copy();sheet=ET.fromstring(files['xl/worksheets/sheet1.xml']);detail=ET.fromstring(files['xl/worksheets/sheet2.xml'])
    styles={c.get('r'):c.get('s','0') for c in sheet.findall('.//'+tag('c'))}
    detail_styles={c.get('r'):c.get('s','0') for c in detail.findall('.//'+tag('c'))}
    body=sheet.find(tag('sheetData'));prototypes={int(r.get('r')):copy.deepcopy(r) for r in body}
    body.clear()
    for i in range(1,5):body.append(copy.deepcopy(prototypes[i]))
    meta=body.find("./"+tag('row')+"[@r='2']");meta.clear();meta.set('r','2');meta.set('ht','28');meta.set('customHeight','1')
    description=f"Топ: {data['group']}   Айы: {data['month_name']} {data['year']}   1 оқу сағаты: {data['academic_minutes']} минут"
    if data['specialty']:description='Мамандық: '+data['specialty']+'   '+description
    if data['course']:description+=f"   Курс: {data['course']}"
    cell(meta,1,description,styles['A2'])
    detail_body=detail.find(tag('sheetData'));detail_header=copy.deepcopy(detail_body[0]);detail_body.clear();detail_body.append(detail_header)
    detail_index=2
    for i,p in enumerate(data['people'],1):
        start_detail=detail_index
        for record in p['lessons']:
            row=ET.SubElement(detail_body,tag('row'),{'r':str(detail_index),'ht':'26','customHeight':'1'})
            values=[i,p['name'],record['date'],record['title'],record['room'],STATUS[record['summary']],record['minutes'],record['missed'],record['excused'],record['unexcused'],record['unknown'],data['academic_minutes'],record['actor'],record['reason']]
            for index,v in enumerate(values,1):cell(row,index,v,detail_styles.get(col(index)+'2',detail_styles['A2']))
            detail_index+=1
        row=ET.SubElement(body,tag('row'),{'r':str(i+4),'ht':'28','customHeight':'1'})
        cell(row,1,i,styles['A5']);cell(row,2,p['name'],styles['B5'])
        for day in range(1,32):
            entry=p['days'][day-1] if day<=data['day_count'] else None
            value=None
            if entry and entry['lessons']:
                value=(f"{entry['missed']:g} + ?" if entry['missed'] else '?') if entry['unknown'] else entry['missed']
            cell(row,day+2,value,styles['D5'] if entry and entry['unknown'] else styles['C5'])
        for index,key,letter in [(34,'missed','H'),(35,'excused','I'),(36,'unexcused','J'),(37,'unknown','K')]:
            formula=f"SUM('Деректер'!{letter}{start_detail}:{letter}{detail_index-1})" if detail_index>start_detail else None
            cell(row,index,p[key],styles['AH5'],formula)
    total_row=len(data['people'])+5;row=ET.SubElement(body,tag('row'),{'r':str(total_row),'ht':'28','customHeight':'1'})
    cell(row,1,'Барлығы',styles['A6'])
    for day in range(1,32):
        if day>data['day_count']:value=None
        else:
            parts=[p['days'][day-1] for p in data['people']];known=number(sum(d['missed'] for d in parts));unknown=sum(d['unknown'] for d in parts)
            value=(f'{known:g} + ?' if known else '?') if unknown else (known if any(d['lessons'] for d in parts) else None)
        cell(row,day+2,value,styles['C6'])
    for index,key in [(34,'missed'),(35,'excused'),(36,'unexcused'),(37,'unknown')]:
        formula=f'SUM({col(index)}5:{col(index)}{total_row-1})' if data['people'] else None
        cell(row,index,data['totals'][key],styles['C6'],formula)
    foot=ET.SubElement(body,tag('row'),{'r':str(total_row+1),'ht':'42','customHeight':'1'})
    note='? — дерек жеткіліксіз, пропускқа жатпайды. 0 — толық сабақтан қалу тіркелмеген. Бос ұяшық — есепке алынатын аяқталған сабақ жоқ. Түзетуді QatysAI-де енгізіңіз.'
    if data['untimed_records']:note+=f" Уақыты көрсетілмеген {data['untimed_records']} жазбаның сағаты есептелмеген."
    cell(foot,1,note,styles['A7'])
    merges=sheet.find(tag('mergeCells'))
    for node in list(merges):
        if node.get('ref') in ('A6:B6','A7:AK7'):merges.remove(node)
    ET.SubElement(merges,tag('mergeCell'),{'ref':f'A{total_row}:B{total_row}'})
    ET.SubElement(merges,tag('mergeCell'),{'ref':f'A{total_row+1}:AK{total_row+1}'})
    merges.set('count',str(len(merges)))
    for node in sheet.findall(tag('conditionalFormatting')):sheet.remove(node)
    dimension=sheet.find(tag('dimension'))
    if dimension is None:
        dimension=ET.Element(tag('dimension'));sheet.insert(0,dimension)
    dimension.set('ref',f'A1:AK{total_row+1}')
    columns=sheet.find(tag('cols'))
    # Split wide source column ranges before hiding impossible days of February etc.
    specs=[]
    for source in columns:
        for index in range(int(source.get('min')),int(source.get('max'))+1):
            attrs=dict(source.attrib);attrs.update(min=str(index),max=str(index))
            if data['day_count']+2<index<=33:attrs['hidden']='1'
            specs.append(attrs)
    columns.clear()
    for attrs in specs:ET.SubElement(columns,tag('col'),attrs)
    dimension=detail.find(tag('dimension'))
    if dimension is None:
        dimension=ET.Element(tag('dimension'));detail.insert(0,dimension)
    dimension.set('ref',f'A1:N{max(1,detail_index-1)}')
    view=sheet.find(tag('sheetViews')).find(tag('sheetView'));pane=view.find(tag('pane'))
    if pane is None:pane=ET.SubElement(view,tag('pane'))
    pane.attrib.update(xSplit='2',ySplit='4',topLeftCell='C5',activePane='bottomRight',state='frozen')
    for name,root in [('xl/worksheets/sheet1.xml',sheet),('xl/worksheets/sheet2.xml',detail)]:
        files[name]=ET.tostring(root,encoding='utf-8',xml_declaration=True)
    # Add a standard A3 landscape print layout without a production rendering dependency.
    root=ET.fromstring(files['xl/worksheets/sheet1.xml'])
    properties=root.find(tag('sheetPr'))
    if properties is None:
        properties=ET.Element(tag('sheetPr'));root.insert(0,properties)
    page_properties=properties.find(tag('pageSetUpPr'))
    if page_properties is None:page_properties=ET.SubElement(properties,tag('pageSetUpPr'))
    page_properties.set('fitToPage','1')
    setup=root.find(tag('pageSetup'))
    if setup is None:setup=ET.SubElement(root,tag('pageSetup'))
    setup.attrib.update(paperSize='8',orientation='landscape',fitToWidth='1',fitToHeight='0')
    files['xl/worksheets/sheet1.xml']=ET.tostring(root,encoding='utf-8',xml_declaration=True)
    result=io.BytesIO()
    with zipfile.ZipFile(result,'w',zipfile.ZIP_DEFLATED) as z:
        for name,value in files.items():z.writestr(name,value)
    return result.getvalue()

def register_monthly(app,state,user,report):
    def build(identity,gid,month,academic_minutes,specialty,course):
        if academic_minutes not in (45,60):raise HTTPException(422,'Учебный час должен быть 45 или 60 минут')
        if not re.fullmatch(r'20\d\d-(0[1-9]|1[0-2])',month):raise HTTPException(422,'Месяц должен быть в формате ГГГГ-ММ (2000–2099)')
        year,m=map(int,month.split('-'));count=calendar.monthrange(year,m)[1]
        source=report(identity,gid,f'{month}-01',f'{month}-{count:02}')
        people={p['id']:{'id':p['id'],'name':p['name'],'consent_at':p['consent_at'],'days':[{'missed':0,'unknown':0,'lessons':0} for _ in range(count)],'lessons':[],'missed':0,'excused':0,'unexcused':0,'unknown':0} for p in source['people']}
        untimed=0
        with state['store'].db() as db:
            for record in source['rows']:
                p=people[record['person_id']]
                if p['consent_at']>record['started_at']:continue
                ends=min(record['ended_at'],record['planned_end'] or record['ended_at'])
                duration=ends-record['started_at']
                if record['schedule_id'] is None or duration<=0 or duration>86400:untimed+=1;continue
                if not db.execute('''SELECT 1 FROM person_memberships WHERE person_id=? AND group_id=?
                    AND started_at<=? AND (ended_at IS NULL OR ended_at>=?)''',(p['id'],gid,record['started_at'],ends)).fetchone():continue
                minutes=duration/60;hours=minutes/academic_minutes
                missed=hours if record['summary'] in {'absent','excused'} else 0
                excused=hours if record['summary']=='excused' else 0
                unexcused=hours if record['summary']=='absent' else 0
                unknown=hours if record['summary']=='unconfirmed' else 0
                day=datetime.fromtimestamp(record['started_at'],LOCAL_TZ).day
                entry=p['days'][day-1];entry['missed']+=missed;entry['unknown']+=unknown;entry['lessons']+=1
                for key,value in [('missed',missed),('excused',excused),('unexcused',unexcused),('unknown',unknown)]:p[key]+=value
                correction=record['correction'] or {}
                p['lessons'].append({'date':datetime.fromtimestamp(record['started_at'],LOCAL_TZ).strftime('%Y-%m-%d %H:%M'),
                    'title':record['title'],'room':record['room'],'summary':record['summary'],'minutes':number(minutes),
                    'missed':missed,'excused':excused,'unexcused':unexcused,'unknown':unknown,
                    'actor':correction.get('actor',''),'reason':correction.get('reason','')})
        rows=list(people.values())
        for p in rows:
            p.pop('consent_at',None)
            for key in ['missed','excused','unexcused','unknown']:p[key]=number(p[key])
            for day in p['days']:
                for key in ['missed','unknown']:day[key]=number(day[key])
        return {'group':source['group'],'group_id':gid,'month':month,'year':year,'month_name':MONTHS[m-1],
            'day_count':count,'academic_minutes':academic_minutes,'specialty':specialty.strip(),'course':course,
            'people':rows,'totals':{key:number(sum(p[key] for p in rows)) for key in ['missed','excused','unexcused','unknown']},
            'untimed_records':untimed,'note':'Считаются только завершённые пары по расписанию. Подтверждённое отсутствие и уважительную причину указывает куратор. Не подтверждено не означает прогул.'}

    @app.get('/api/attendance/monthly')
    async def preview(group_id:int,month:str,academic_minutes:int=45,specialty:str=Query('',max_length=150),course:str=Query('',pattern=r'^([1-6])?$'),identity=Depends(user)):
        return build(identity,group_id,month,academic_minutes,specialty,course)

    @app.get('/api/attendance/monthly.xlsx')
    async def export(group_id:int,month:str,academic_minutes:int=45,specialty:str=Query('',max_length=150),course:str=Query('',pattern=r'^([1-6])?$'),identity=Depends(user)):
        data=build(identity,group_id,month,academic_minutes,specialty,course)
        return Response(export_month(data),media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            headers={'Content-Disposition':f'attachment; filename="attendance-month-{month}.xlsx"','Cache-Control':'no-store'})
