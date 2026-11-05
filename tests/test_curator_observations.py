"""A scoped camera sighting is visible without inventing presence in its own class."""
import time
from datetime import datetime

from app.attendance import LOCAL_TZ, day_bounds
from conftest import camera, enrollment, login, vector
from test_portal import account, enter


def prepare(rig, jpg):
    client, state, engine, _ = rig
    login(client)
    own = client.post('/api/groups', json={'name': '145'}).json()['id']
    foreign = client.post('/api/groups', json={'name': '146'}).json()['id']
    person = enrollment(client, engine, jpg, name='Own pupil', group_id=own)['id']
    engine.embedding = vector(1)
    outsider = enrollment(client, engine, jpg, name='Foreign pupil', group_id=foreign)['id']
    cid, _, _ = camera(client, foreign)
    assert client.patch(f'/api/cameras/{cid}/class', json={'group_id': foreign, 'role': 'class', 'room': '146'}).status_code == 200
    account(client, 'teacher', [own], 'curator.145')
    account(client, 'parent', [person], 'parent.own')
    day = datetime.fromtimestamp(time.time(), LOCAL_TZ).strftime('%Y-%m-%d')
    start, end = day_bounds(day)
    return client, state, own, foreign, person, outsider, cid, day, start, end


def event(state, person, camera_id, observed_at):
    with state['store'].db() as db:
        db.execute('INSERT INTO events(person_id,camera_id,observed_at,similarity) VALUES(?,?,?,?)',
                   (person, camera_id, observed_at, .92))


def test_foreign_class_sighting_visible_without_marking_own_attendance(rig, jpg, monkeypatch):
    client, state, own, foreign, person, outsider, cid, day, start, end = prepare(rig, jpg)
    now = time.time() + 2
    monkeypatch.setattr(time, 'time', lambda: now)
    assert state['store'].event(person, cid, .92)
    assert state['store'].event(outsider, cid, .93)
    state['attendance'].observe(cid, [{'person_id': person, 'observation_ok': True, 'attendance_ok': False}], now)
    enter(client, 'curator.145')
    result = client.get('/api/attendance', params={'group_id': own, 'day': day})
    assert result.status_code == 200
    data = result.json()
    assert [row['id'] for row in data['people']] == [person]
    row = data['people'][0]
    assert row['first_seen'] is None and row['last_seen'] is None
    assert row['summary'] == 'unconfirmed' and row['status'] != 'present'
    assert row['last_observed_at'] == now and row['last_observed_room'] == '146'
    assert row['observation_elsewhere'] is True
    assert data['camera_online'] is False and data['cameras'] == []
    assert client.get('/api/attendance', params={'group_id': foreign}).status_code == 403
    enter(client, 'parent.own')
    assert client.get('/api/attendance', params={'group_id': own}).status_code == 403


def test_sightings_are_limited_to_selected_day_and_membership_at_event_time(rig, jpg, monkeypatch):
    client, state, own, foreign, person, outsider, cid, day, start, end = prepare(rig, jpg)
    now = start + 10 * 3600
    monkeypatch.setattr(time, 'time', lambda: now)
    with state['store'].db() as db:
        db.execute('UPDATE person_memberships SET group_id=?,started_at=?,ended_at=? WHERE person_id=?',
                   (foreign, start - 86400, start + 8 * 3600, person))
        db.execute('INSERT INTO person_memberships(person_id,group_id,started_at) VALUES(?,?,?)',
                   (person, own, start + 8 * 3600))
    event(state, person, cid, start - 3600)  # Yesterday; membership belonged to another group.
    event(state, person, cid, start + 7 * 3600)  # Today, before joining this curator's group.
    event(state, person, cid, end + 3600)  # A future timestamp must not leak into today's list.
    enter(client, 'curator.145')
    row = client.get('/api/attendance', params={'group_id': own, 'day': day}).json()['people'][0]
    assert row['last_observed_at'] is None and row['observation_elsewhere'] is False
    event(state, person, cid, start + 9 * 3600)
    row = client.get('/api/attendance', params={'group_id': own, 'day': day}).json()['people'][0]
    assert row['last_observed_at'] == start + 9 * 3600
    assert row['first_seen'] is None and row['last_seen'] is None
    yesterday = datetime.fromtimestamp(start - 1, LOCAL_TZ).strftime('%Y-%m-%d')
    old = client.get('/api/attendance', params={'group_id': own, 'day': yesterday}).json()['people'][0]
    assert old['last_observed_at'] is None


def test_scheduled_lesson_uses_only_its_period_and_expired_people_are_hidden(rig, jpg, monkeypatch):
    client, state, own, foreign, person, outsider, cid, day, start, end = prepare(rig, jpg)
    now = start + 10 * 3600 + 1800
    monkeypatch.setattr(time, 'time', lambda: now)
    login(client)  # Renew after moving the test clock beyond an eight-hour session.
    with state['store'].db() as db:
        db.execute('UPDATE person_memberships SET started_at=? WHERE person_id=?', (start, person))
    schedule = client.post('/api/schedules', json={'group_id': own, 'weekday': datetime.fromtimestamp(now, LOCAL_TZ).weekday(),
                                                  'title': 'Own lesson', 'room': '145', 'start': '09:00', 'end': '10:00'})
    assert schedule.status_code == 200
    event(state, person, cid, start + 8 * 3600 + 3000)
    event(state, person, cid, start + 9 * 3600 + 1200)
    event(state, person, cid, start + 10 * 3600 + 600)
    enter(client, 'curator.145')
    data = client.get('/api/attendance', params={'group_id': own, 'day': day}).json()
    row = data['people'][0]
    assert row['last_observed_at'] == start + 9 * 3600 + 1200
    assert row['last_observed_room'] == '146' and row['observation_elsewhere'] is True
    assert row['first_seen'] is None and row['status'] != 'present' and data['camera_online'] is False
    with state['store'].db() as db:
        db.execute('UPDATE persons SET expires=? WHERE id=?', (now - 1, person))
    assert client.get('/api/attendance', params={'group_id': own, 'day': day}).json()['people'] == []


def test_general_or_entrance_camera_does_not_claim_a_foreign_class(rig, jpg, monkeypatch):
    client, state, own, foreign, person, outsider, cid, day, start, end = prepare(rig, jpg)
    now = time.time() + 2
    monkeypatch.setattr(time, 'time', lambda: now)
    assert client.patch(f'/api/cameras/{cid}/class', json={'group_id': foreign, 'role': 'general', 'room': 'Коридор'}).status_code == 200
    assert state['store'].event(person, cid, .93)
    enter(client, 'curator.145')
    row = client.get('/api/attendance', params={'group_id': own, 'day': day}).json()['people'][0]
    assert row['last_observed_at'] == now and row['last_observed_room'] == 'Коридор'
    assert row['observation_elsewhere'] is False and row['first_seen'] is None


def test_room_mismatch_is_visible_and_matching_camera_restores_attendance(rig, jpg, monkeypatch):
    client, state, own, foreign, person, outsider, cid, day, start, end = prepare(rig, jpg)
    now = start + 12 * 3600
    monkeypatch.setattr(time, 'time', lambda: now)
    login(client)  # Session expiry is unrelated to this room-assignment test.
    weekday = datetime.fromtimestamp(now, LOCAL_TZ).weekday()
    with state['store'].db() as db:
        db.execute('UPDATE person_memberships SET started_at=? WHERE person_id=?', (start, person))
    for room, dow in [('218', weekday), ('Old room', (weekday - 1) % 7)]:
        assert client.post('/api/schedules', json={'group_id': own, 'weekday': dow,
            'title': 'Lesson', 'room': room, 'start': '11:40', 'end': '13:10'}).status_code == 200
    assert client.patch(f'/api/cameras/{cid}/class', json={'group_id': own, 'role': 'class', 'room': 'Old room'}).status_code == 200
    event(state, person, cid, now)
    face = {'person_id': person, 'attendance_ok': True, 'observation_ok': True}
    state['attendance'].observe(cid, [face], now)
    enter(client, 'curator.145')
    data = client.get('/api/attendance', params={'group_id': own, 'day': day}).json()
    assert '218' in data['configuration_warning']
    assert data['people'][0]['first_seen'] is None
    assert data['people'][0]['last_observed_at'] == now
    assert data['people'][0]['last_observed_room'] == 'Old room'
    login(client)
    assert client.patch(f'/api/cameras/{cid}/class', json={'group_id': own, 'role': 'class', 'room': '218'}).status_code == 200
    state['attendance'].observe(cid, [face], now + 1)
    enter(client, 'curator.145')
    data = client.get('/api/attendance', params={'group_id': own, 'day': day}).json()
    assert data['configuration_warning'] == ''
    assert data['people'][0]['first_seen'] == now + 1
    assert data['people'][0]['status'] == 'present'


def test_later_foreign_sighting_preserves_own_arrival_time(rig, jpg, monkeypatch):
    client, state, own, foreign, person, outsider, cid, day, start, end = prepare(rig, jpg)
    now = time.time() + 2
    monkeypatch.setattr(time, 'time', lambda: now)
    own_camera, _, _ = camera(client, own)
    state['attendance'].observe(own_camera, [{'person_id': person, 'attendance_ok': True, 'observation_ok': True}], now)
    event(state, person, cid, now + 1)
    monkeypatch.setattr(time, 'time', lambda: now + 2)
    enter(client, 'curator.145')
    row = client.get('/api/attendance', params={'group_id': own, 'day': day}).json()['people'][0]
    assert row['first_seen'] == now and row['last_seen'] == now
    assert row['last_observed_at'] == now + 1 and row['last_observed_room'] == '146'
    assert row['observation_elsewhere'] is True
