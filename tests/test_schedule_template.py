import time
from conftest import login
from test_portal import account,enter


def setup(rig):
    client,state,_,_=rig;login(client)
    group=client.post('/api/groups',json={'name':'Template group'}).json()['id']
    payload={'group_id':group,'room':'218','weekdays':[0,1,2,3,4],'start':'08:00',
             'lessons_count':3,'lesson_minutes':90,'break_minutes':10}
    return client,state,group,payload


def test_template_creates_all_days_and_retry_is_idempotent(rig):
    client,state,group,payload=setup(rig)
    response=client.post('/api/schedules/template',json=payload)
    assert response.status_code==200 and response.json()['created']==15
    plans=client.get('/api/schedules').json()
    assert len(plans)==15
    assert [(p['start_minute'],p['end_minute']) for p in plans if p['weekday']==0]==[(480,570),(580,670),(680,770)]
    retry=client.post('/api/schedules/template',json=payload).json()
    assert retry['created']==0 and retry['skipped']==15
    assert len(client.get('/api/schedules').json())==15


def test_late_conflict_rolls_back_entire_template_and_preserves_existing(rig):
    client,state,group,payload=setup(rig)
    existing=client.post('/api/schedules',json={'group_id':group,'weekday':4,'room':'218',
        'title':'Existing lesson','start':'11:30','end':'12:00'})
    assert existing.status_code==200
    before=client.get('/api/schedules').json()
    response=client.post('/api/schedules/template',json=payload)
    assert response.status_code==409
    assert client.get('/api/schedules').json()==before


def test_room_conflicts_across_groups_and_invalid_values(rig):
    client,state,group,payload=setup(rig)
    other=client.post('/api/groups',json={'name':'Other'}).json()['id']
    assert client.post('/api/schedules/template',json={**payload,'weekdays':[0]}).status_code==200
    before=client.get('/api/schedules').json()
    assert client.post('/api/schedules/template',json={**payload,'group_id':other,'weekdays':[0]}).status_code==409
    for change in [{'start':'23:00'},{'weekdays':[]},{'weekdays':[7]},{'lessons_count':99},
                   {'room':'  '},{'group_id':99999},{'role':'admin'}]:
        assert client.post('/api/schedules/template',json={**payload,**change}).status_code==422
    assert client.get('/api/schedules').json()==before


def test_template_is_admin_only(rig):
    client,state,group,payload=setup(rig)
    account(client,'teacher',[group],'template.curator')
    enter(client,'template.curator')
    assert client.post('/api/schedules/template',json=payload).status_code==403
    client.post('/api/auth/logout')
    assert client.post('/api/schedules/template',json=payload).status_code==401
