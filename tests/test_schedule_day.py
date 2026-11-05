from datetime import datetime,timedelta
from conftest import login,camera
from test_portal import account,enter
from app.attendance import LOCAL_TZ


def test_day_resolution_batch_atomicity_and_scope(rig):
    c,state,engine,s=rig;login(c)
    gid=c.post('/api/groups',json={'name':'145'}).json()['id']
    day=(datetime.now(LOCAL_TZ)+timedelta(days=7)).strftime('%Y-%m-%d');dow=datetime.strptime(day,'%Y-%m-%d').weekday()
    a={'group_id':gid,'weekday':dow,'title':'Математика','room':'218','start':'08:00','end':'09:30'}
    b={**a,'title':'Физика','start':'09:40','end':'11:10'}
    result=c.post('/api/schedules/batch',json={'lessons':[a,b]});assert result.status_code==200,result.text
    ids=result.json()['ids']
    assert c.post('/api/schedules/batch',json={'lessons':[{**a,'start':'12:00','end':'13:30'},a]}).status_code==409
    assert len(c.get('/api/schedules').json())==2
    assert c.post('/api/schedule-exceptions',json={'schedule_id':ids[0],'day':day,'title':'Алгебра','room':'301','reason':'Замена предмета'}).status_code==200
    assert c.post('/api/schedule-exceptions',json={'schedule_id':ids[1],'day':day,'cancelled':True,'reason':'Отмена занятия'}).status_code==200
    account(c,'teacher',[gid],'teacher');enter(c,'teacher')
    data=c.get('/api/schedules/day',params={'group_id':gid,'day':day}).json()
    assert [p['lesson_number'] for p in data['lessons']]==[1,2]
    assert data['lessons'][0]['title']=='Алгебра' and data['lessons'][0]['room']=='301'
    assert data['lessons'][1]['cancelled'] and data['lessons'][1]['reason']=='Отмена занятия'
    assert c.get('/api/schedules/day',params={'group_id':999,'day':day}).status_code==403
    assert c.post('/api/schedules/batch',json={'lessons':[a]}).status_code==403
    c.post('/api/auth/logout');assert c.get('/api/schedules/day',params={'group_id':gid,'day':day}).status_code==401


def test_direct_camera_handoff_one_use_rotation_and_origins(rig):
    c,state,engine,s=rig;s.frontend_origin='https://qatysai.example';s.backend_origin='https://laptop.example';login(c)
    cid,token,_=camera(c)
    assert c.post('/api/camera/direct-link',headers={'Origin':s.frontend_origin}).status_code==401
    response=c.post('/api/camera/direct-link',headers={'Origin':s.frontend_origin,'Authorization':'Bearer '+token})
    assert response.status_code==200 and token not in response.text
    code=response.json()['url'].split('/phone/')[1].split('?')[0]
    assert c.post('/api/camera/activate',json={'code':code},headers={'Origin':'https://laptop.example.evil'}).status_code==403
    new=c.post('/api/camera/activate',json={'code':code},headers={'Origin':s.backend_origin})
    assert new.status_code==200 and new.json()['camera_id']==cid
    assert c.post('/api/camera/activate',json={'code':code},headers={'Origin':s.backend_origin}).status_code==410
    assert c.post('/api/camera/direct-link',headers={'Origin':s.frontend_origin,'Authorization':'Bearer '+token}).status_code==401
    assert c.get('/api/persons',headers={'Origin':s.backend_origin,'Authorization':'Bearer '+new.json()['device_token']}).status_code==200
    c.post('/api/auth/logout')
    assert c.get('/api/persons',headers={'Origin':s.backend_origin,'Authorization':'Bearer '+new.json()['device_token']}).status_code==401
