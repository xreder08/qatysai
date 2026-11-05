import time
from conftest import login,camera,enrollment,vector
from test_portal import account,enter

def setup(rig,jpg):
    c,state,engine,s=rig;login(c)
    gid=c.post('/api/groups',json={'name':'123'}).json()['id']
    pid=enrollment(c,engine,jpg,group_id=gid)['id'];cid,_,_=camera(c,gid)
    account(c,'teacher',[gid],'curator')
    lid=c.post('/api/lessons',json={'group_id':gid,'title':'Математика'}).json()['id']
    base=time.time()
    with state['store'].db() as db:db.execute('UPDATE lessons SET evaluated_at=? WHERE id=?',(base,lid))
    return c,state,gid,pid,cid,lid,base

def seen(pid):return [{'person_id':pid,'attendance_ok':True}]

def roster(state,lid,now):
    with state['store'].db() as db:
        lesson=db.execute('SELECT * FROM lessons WHERE id=?',(lid,)).fetchone()
        return state['attendance'].roster(db,lesson,now)[0][0]

def test_arrival_short_trip_return_has_no_absence_alert(rig,jpg):
    c,state,gid,pid,cid,lid,base=setup(rig,jpg)
    state['attendance'].observe(cid,seen(pid),base)
    assert roster(state,lid,base)['status']=='present'
    for seconds in range(10,610,10):state['attendance'].observe(cid,[],base+seconds)
    row=roster(state,lid,base+600)
    assert row['status']=='short_away' and not row['requires_review']
    state['attendance'].observe(cid,seen(pid),base+601)
    assert roster(state,lid,base+601)['status']=='present'
    with state['store'].db() as db:
        assert [r['kind'] for r in db.execute('SELECT * FROM attendance_notices')]==['arrived']
        assert db.execute('SELECT first_seen FROM attendance').fetchone()[0]==base

def test_long_absence_is_quiet_and_return_updates_roster(rig,jpg):
    c,state,gid,pid,cid,lid,base=setup(rig,jpg)
    state['attendance'].observe(cid,seen(pid),base)
    for seconds in range(10,941,10):state['attendance'].observe(cid,[],base+seconds)
    assert roster(state,lid,base+940)['status']=='review'
    state['attendance'].observe(cid,seen(pid),base+941)
    assert roster(state,lid,base+941)['status']=='present'
    with state['store'].db() as db:
        assert db.execute("SELECT COUNT(*) FROM attendance_notices WHERE kind IN ('long_absence','returned')").fetchone()[0]==0

def test_camera_outage_pauses_absence_and_unknown_is_not_present(rig,jpg):
    c,state,gid,pid,cid,lid,base=setup(rig,jpg)
    state['attendance'].observe(cid,seen(pid),base)
    for seconds in range(10,310,10):state['attendance'].observe(cid,[],base+seconds)
    previous=roster(state,lid,base+300)['missing_seconds']
    assert roster(state,lid,base+1800)['status']=='no_camera'
    state['attendance'].observe(cid,[],base+1800)
    assert roster(state,lid,base+1800)['missing_seconds']==previous
    with state['store'].db() as db:assert db.execute("SELECT COUNT(*) FROM attendance_notices WHERE kind='long_absence'").fetchone()[0]==0
    # Held identity on a poor frame is not fresh class-presence evidence.
    state['attendance'].observe(cid,[{'person_id':pid,'attendance_ok':False}],base+1801)
    assert roster(state,lid,base+1801)['last_seen']==base

def test_unassigned_entry_camera_other_group_and_closed_lesson_are_ignored(rig,jpg):
    c,state,gid,pid,cid,lid,base=setup(rig,jpg)
    entrance,_,_=camera(c)
    state['attendance'].observe(entrance,seen(pid),base)
    with state['store'].db() as db:assert db.execute('SELECT COUNT(*) FROM attendance').fetchone()[0]==0
    assert c.patch(f'/api/cameras/{cid}/class',json={'group_id':gid,'class_camera':False}).status_code==200
    state['attendance'].observe(cid,seen(pid),base)
    with state['store'].db() as db:assert db.execute('SELECT COUNT(*) FROM attendance').fetchone()[0]==0
    c.patch(f'/api/cameras/{cid}/class',json={'group_id':gid,'class_camera':True})
    assert c.post('/api/lessons',json={'group_id':gid}).status_code==409
    c.post(f'/api/lessons/{lid}/end')
    state['attendance'].observe(cid,seen(pid),base+1)
    with state['store'].db() as db:
        assert db.execute('SELECT COUNT(*) FROM attendance').fetchone()[0]==1
        assert db.execute('SELECT COUNT(*) FROM lessons WHERE ended_at IS NULL').fetchone()[0]==1
    assert c.get(f'/api/attendance?group_id={gid}&day=wrong').status_code==422

def test_excused_trip_suppresses_alert_and_scope_is_enforced(rig,jpg,monkeypatch):
    c,state,gid,pid,cid,lid,base=setup(rig,jpg)
    monkeypatch.setattr(time,'time',lambda:base)
    state['attendance'].observe(cid,seen(pid),base)
    enter(c,'curator')
    assert c.post(f'/api/lessons/{lid}/persons/{pid}/excuse',json={'reason':'Туалет','minutes':20}).status_code==200
    # A frame before departure must not erase permission.
    state['attendance'].observe(cid,seen(pid),base+1)
    for seconds in range(11,942,10):state['attendance'].observe(cid,[],base+seconds)
    assert roster(state,lid,base+941)['status']=='excused'
    with state['store'].db() as db:assert db.execute("SELECT COUNT(*) FROM attendance_notices WHERE kind='long_absence'").fetchone()[0]==0
    state['attendance'].observe(cid,[],base+1210)
    assert roster(state,lid,base+1210)['status']=='short_away'
    assert roster(state,lid,base+1210)['missing_seconds']<=10
    state['attendance'].observe(cid,seen(pid),base+1211)
    assert roster(state,lid,base+1211)['excuse'] is None

def test_group_name_can_be_typed_and_does_not_duplicate_case(rig,jpg):
    c,state,engine,s=rig;login(c)
    data={'surname':'Тест','first_name':'Иван','group_name':'Группа 123','consent':True}
    first=c.post('/api/enroll/start',json=data);assert first.status_code==200
    data['group_name']='группа 123'
    second=c.post('/api/enroll/start',json=data);assert second.status_code==200
    assert len(c.get('/api/groups').json())==1
    assert state['drafts'][first.json()['enrollment_id']]['group_id']==state['drafts'][second.json()['enrollment_id']]['group_id']
    assert c.post('/api/enroll/start',json={**data,'consent':False,'group_name':'Other'}).status_code==422
    assert len(c.get('/api/groups').json())==1

def test_camera_starts_daily_presence_without_curator_action(rig,jpg):
    from app.attendance import day_bounds,LOCAL_TZ
    from datetime import datetime
    c,state,engine,s=rig;login(c)
    gid=c.post('/api/groups',json={'name':'Auto'}).json()['id']
    pid=enrollment(c,engine,jpg,group_id=gid)['id'];cid,_,_=camera(c,gid)
    base=time.time()
    state['attendance'].observe(cid,seen(pid),base)
    with state['store'].db() as db:
        lid=db.execute('SELECT id FROM lessons WHERE ended_at IS NULL').fetchone()[0]
    assert roster(state,lid,base)['status']=='present'
    day=datetime.fromtimestamp(base,LOCAL_TZ).strftime('%Y-%m-%d');_,tomorrow=day_bounds(day)
    state['attendance'].observe(cid,[],tomorrow+1)
    with state['store'].db() as db:
        assert db.execute('SELECT ended_at FROM lessons WHERE id=?',(lid,)).fetchone()[0]==tomorrow
        current=db.execute('SELECT id FROM lessons WHERE ended_at IS NULL').fetchone()[0]
    assert current!=lid and roster(state,current,tomorrow+1)['status']=='not_seen'
