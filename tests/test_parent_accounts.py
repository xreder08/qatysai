"""Parents are explicit child recipients, with no group or camera authority."""
import pytest
from starlette.websockets import WebSocketDisconnect

from conftest import camera, enrollment, login, vector
from test_portal import account, enter


def family(rig, jpg):
    client, state, engine, _ = rig
    login(client)
    group = client.post('/api/groups', json={'name': 'Own group'}).json()['id']
    people = []
    for index in range(3):
        engine.embedding = vector(index)
        people.append(enrollment(client, engine, jpg, name=f'Child {index}', group_id=group)['id'])
    cid, _, _ = camera(client, group)
    return client, state, group, people, cid


def test_parent_login_and_portal_expose_only_assigned_children(rig, jpg):
    client, state, group, people, cid = family(rig, jpg)
    parent = account(client, 'parent', people[:2], 'parent.one')
    account(client, 'parent', [people[2]], 'parent.other')
    with state['store'].db() as db:
        db.execute('UPDATE persons SET student_phone=?,parent_phone=?,home_address=?,tax_id=?',
                   ('PRIVATE-STUDENT-PHONE', 'PRIVATE-PARENT-PHONE', 'PRIVATE-HOME', '123456789012'))
    for pid in people:
        assert state['store'].event(pid, cid, .93)
    assert not state['store'].event(people[0], cid, .93)  # Existing event cooldown is preserved.

    enter(client, 'parent.one')
    assert client.get('/api/me').json() == {'login': 'parent.one', 'name': 'parent.one', 'role': 'parent'}
    feed = client.get('/api/portal').json()
    assert feed['role'] == 'parent' and feed['groups'] == []
    assert {p['id'] for p in feed['people']} == set(people[:2])
    assert {e['person_id'] for e in feed['events']} == set(people[:2])
    assert {n['person_id'] for n in feed['notifications']} == set(people[:2])
    assert feed['unread'] == 2
    assert all(n['source'] == 'event' and n['kind'] == 'arrived' for n in feed['notifications'])
    for person in feed['people']:
        assert set(person) == {'id', 'name', 'group_name', 'last_seen'}
    for event in feed['events']:
        assert set(event) == {'person_id', 'name', 'observed_at', 'room'}
    serialized = client.get('/api/portal').text
    assert 'Child 2' not in serialized and 'PRIVATE' not in serialized
    assert 'camera_id' not in serialized and 'embedding' not in serialized and 'similarity' not in serialized
    with state['store'].db() as db:
        assert db.execute('SELECT COUNT(*) FROM user_groups WHERE user_id=?', (parent['id'],)).fetchone()[0] == 0


def test_parent_cannot_acquire_admin_curator_or_camera_authority(rig, jpg):
    client, state, group, people, cid = family(rig, jpg)
    parent = account(client, 'parent', [people[0]], 'parent.one')
    teacher = account(client, 'teacher', [group], 'teacher.one')
    lesson = client.post('/api/lessons', json={'group_id': group}).json()['id']
    # Even a malformed legacy group relation must not turn a parent into a curator.
    with state['store'].db() as db:
        db.execute('INSERT INTO user_groups(user_id,group_id) VALUES(?,?)', (parent['id'], group))
    enter(client, 'parent.one')
    for path in ['/api/persons', '/api/groups', '/api/cameras', '/api/accounts', '/api/events',
                 f'/api/persons/{people[0]}/details', f'/api/persons/{people[1]}/details',
                 f'/api/attendance?group_id={group}', '/api/schedules',
                 f'/api/attendance/statistics?group_id={group}',
                 f'/api/attendance/report?group_id={group}&start=2026-10-01&end=2026-10-14',
                 f'/api/attendance/report.xlsx?group_id={group}&start=2026-10-01&end=2026-10-14',
                 f'/api/cameras/{cid}/diagnostics', '/api/push/config']:
        assert client.get(path).status_code == 403, path
    assert client.post('/api/accounts', json={'login': 'intruder', 'name': 'No', 'role': 'teacher', 'group_ids': [group]}).status_code == 403
    assert client.patch(f'/api/accounts/{parent["id"]}/persons', json={'person_ids': people}).status_code == 403
    assert client.patch(f'/api/accounts/{teacher["id"]}/groups', json={'group_ids': [group]}).status_code == 403
    assert client.post(f'/api/lessons/{lesson}/persons/{people[0]}/correction', json={'status': 'attended', 'reason': 'No authority'}).status_code == 403
    assert client.post(f'/api/lessons/{lesson}/persons/{people[0]}/excuse', json={'minutes': 15, 'reason': 'No authority'}).status_code == 403
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(f'wss://testserver/ws/cameras/{cid}/preview'):
            pass
    assert {p['id'] for p in client.get('/api/portal').json()['people']} == {people[0]}


def test_reassigning_children_revokes_old_scope_without_new_login(rig, jpg):
    client, state, group, people, cid = family(rig, jpg)
    parent = account(client, 'parent', [people[0]], 'parent.one')
    teacher = account(client, 'teacher', [group], 'teacher.one')
    assert state['store'].event(people[0], cid, .93)
    enter(client, 'parent.one')
    old_notice = client.get('/api/portal').json()['notifications'][0]['id']
    parent_cookie = client.cookies.get('ai_camera_session')
    client.cookies.clear()
    login(client)
    assert client.patch(f'/api/accounts/{parent["id"]}/persons', json={'person_ids': []}).status_code == 422
    assert client.patch(f'/api/accounts/{parent["id"]}/persons', json={'person_ids': [99999]}).status_code == 422
    assert client.patch(f'/api/accounts/{teacher["id"]}/persons', json={'person_ids': [people[1]]}).status_code == 404
    assert client.patch(f'/api/accounts/{parent["id"]}/groups', json={'group_ids': [group]}).status_code == 404
    assert client.patch(f'/api/accounts/{parent["id"]}/persons', json={'person_ids': [people[1], people[1]]}).status_code == 200
    assert state['store'].event(people[1], cid, .94)
    client.cookies.clear()
    client.cookies.set('ai_camera_session', parent_cookie)
    feed = client.get('/api/portal').json()
    assert [p['id'] for p in feed['people']] == [people[1]]
    assert [e['person_id'] for e in feed['events']] == [people[1]]
    assert [n['person_id'] for n in feed['notifications']] == [people[1]]
    assert client.post(f'/api/notifications/{old_notice}/read').status_code == 404
    assert client.delete(f'/api/notifications/{old_notice}').status_code == 404


def test_parent_notifications_read_dismiss_clear_and_expiry_are_private(rig, jpg):
    client, state, _, people, cid = family(rig, jpg)
    parent = account(client, 'parent', people[:2], 'parent.one')
    other = account(client, 'parent', [people[2]], 'parent.other')
    for pid in people:
        assert state['store'].event(pid, cid, .91)
    with state['store'].db() as db:
        foreign = db.execute('SELECT id FROM notifications WHERE user_id=?', (other['id'],)).fetchone()['id']
    enter(client, 'parent.one')
    own = client.get('/api/portal').json()['notifications'][0]['id']
    assert client.post(f'/api/notifications/{foreign}/read').status_code == 404
    assert client.delete(f'/api/notifications/{foreign}').status_code == 404
    assert client.post(f'/api/notifications/{own}/read').status_code == 200
    assert client.get('/api/portal').json()['unread'] == 1
    assert client.delete(f'/api/notifications/{own}').status_code == 200
    assert len(client.get('/api/portal').json()['notifications']) == 1
    assert client.delete('/api/notifications').status_code == 200
    assert client.get('/api/portal').json()['notifications'] == []
    assert client.get('/api/portal').json()['events']  # Inbox removal never alters attendance/events.
    enter(client, 'parent.other')
    assert client.get('/api/portal').json()['unread'] == 1
    with state['store'].db() as db:
        db.execute('UPDATE persons SET expires=0 WHERE id=?', (people[2],))
    expired = client.get('/api/portal').json()
    assert expired['people'] == expired['events'] == expired['notifications'] == []
    assert client.post(f'/api/notifications/{foreign}/read').status_code == 404
    client.cookies.clear()
    assert client.delete('/api/notifications').status_code == 401
    assert client.post('/api/accounts', json={'login': 'public', 'name': 'No', 'role': 'parent', 'person_ids': [people[0]]}).status_code == 401


def test_account_role_validation_and_parent_session_revocation(rig, jpg):
    client, state, group, people, _ = family(rig, jpg)
    base = {'login': 'invalid.role', 'name': 'Recipient', 'password': 'test-recipient-only-123'}
    for payload in [{'role': 'admin', 'group_ids': [group]}, {'role': 'unknown', 'person_ids': [people[0]]},
                    {'role': 'parent'}, {'role': 'parent', 'person_ids': [99999]},
                    {'role': 'parent', 'person_ids': [people[0]], 'group_ids': [group]},
                    {'role': 'teacher', 'person_ids': [people[0]], 'group_ids': [group]}]:
        assert client.post('/api/accounts', json={**base, **payload}).status_code == 422
    parent = account(client, 'parent', [people[0]], 'parent.one')
    assert client.post('/api/auth/login', json={'login': 'parent.one', 'password': 'wrong'}).status_code == 401
    enter(client, 'parent.one')
    cookie = client.cookies.get('ai_camera_session')
    client.cookies.clear()
    login(client)
    assert client.delete(f'/api/accounts/{parent["id"]}').status_code == 200
    client.cookies.clear()
    client.cookies.set('ai_camera_session', cookie)
    assert client.get('/api/portal').status_code == 401
