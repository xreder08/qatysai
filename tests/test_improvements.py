import json,sqlite3,time
from datetime import datetime,timedelta
from test_schedule import prepare
from conftest import login
from app.attendance import LOCAL_TZ
from app.backup import snapshot,restore,protect

def test_transfer_preserves_old_group_report(rig,jpg,monkeypatch):
    c,state,gid,pid,cid,base,plan=prepare(rig,jpg,monkeypatch)
    state['attendance'].observe(cid,[{'person_id':pid,'attendance_ok':True}],base)
    monkeypatch.setattr(time,'time',lambda:base+3601);state['attendance'].tick()
    other=c.post('/api/groups',json={'name':'New group'}).json()['id']
    assert c.patch(f'/api/persons/{pid}/group',json={'group_id':other}).status_code==200
    day=datetime.fromtimestamp(base,LOCAL_TZ).strftime('%Y-%m-%d')
    report=c.get(f'/api/attendance/report?group_id={gid}&start={day}&end={day}').json()
    assert report['people'][0]['attended']==1
    with state['store'].db() as db:
        memberships=list(db.execute('SELECT * FROM person_memberships WHERE person_id=?',(pid,)))
        assert len(memberships)==2 and memberships[0]['ended_at']==base+3601
    new=c.get(f'/api/attendance?group_id={other}').json()
    assert new['people'][0]['first_seen'] is None

def test_exception_cancel_and_move_match_camera(rig,jpg,monkeypatch):
    c,state,gid,pid,cid,base,plan=prepare(rig,jpg,monkeypatch)
    sid=c.get('/api/schedules').json()[0]['id']
    day=datetime.fromtimestamp(base,LOCAL_TZ).strftime('%Y-%m-%d')
    assert c.post('/api/schedule-exceptions',json={'schedule_id':sid,'day':day,'cancelled':True,'reason':'Пара отменена'}).status_code==200
    state['attendance'].observe(cid,[{'person_id':pid,'attendance_ok':True}],base+10)
    assert c.get(f'/api/attendance?group_id={gid}').json()['lesson'] is None
    future=datetime.fromtimestamp(base,LOCAL_TZ)+timedelta(days=7)
    payload={'schedule_id':sid,'day':future.strftime('%Y-%m-%d'),'room':'203','start':'11:00','end':'12:00','reason':'Другой кабинет'}
    assert c.post('/api/schedule-exceptions',json=payload).status_code==200
    with state['store'].db() as db:
        plans=state['attendance'].day_plans(db,future,gid)
        assert plans[0]['room']=='203' and plans[0]['start_minute']==660
    future_time=future.replace(hour=11,minute=10).timestamp()
    c.patch(f'/api/cameras/{cid}/class',json={'group_id':gid,'room':'203'})
    with state['store'].db() as db:cam=db.execute('SELECT * FROM cameras WHERE id=?',(cid,)).fetchone()
    assert state['attendance'].camera_group(cam,future_time)==gid
    eid=c.get('/api/schedule-exceptions').json()[0]['id']
    assert c.delete(f'/api/schedule-exceptions/{eid}').status_code==200

def test_encrypted_backup_restore_does_not_resurrect_deleted_person(rig,jpg,monkeypatch,tmp_path):
    c,state,gid,pid,cid,base,plan=prepare(rig,jpg,monkeypatch)
    store=state['store'];backup=snapshot(store)
    sealed=tmp_path/'external.aicbackup';sealed.write_bytes(backup.read_bytes())
    assert not sealed.read_bytes().startswith(b'SQLite format')
    assert b'embeddings' not in sealed.read_bytes()
    assert c.delete(f'/api/persons/{pid}').status_code==200
    assert not list((store.settings.data/'backups').glob('*.aicbackup'))
    restore(store.settings,sealed)
    with store.db() as db:
        assert db.execute('SELECT COUNT(*) FROM persons').fetchone()[0]==0
        assert db.execute('SELECT COUNT(*) FROM sessions').fetchone()[0]==0
        assert db.execute('SELECT active FROM cameras WHERE id=?',(cid,)).fetchone()[0]==0
        assert db.execute('SELECT active FROM users').fetchone()[0]==0
        assert db.execute('SELECT COUNT(*) FROM groups').fetchone()[0]==1
    broken=tmp_path/'bad.aicbackup';broken.write_bytes(b'AICBACKUP1broken')
    import pytest
    with pytest.raises(Exception):restore(store.settings,broken)
    with store.db() as db:assert db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
