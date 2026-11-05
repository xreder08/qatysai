"""Public signup creates a real account but never grants somebody else's data."""
import pytest
from argon2 import PasswordHasher
from fastapi.testclient import TestClient

from conftest import enrollment, login, vector


PASSWORD = 'registered-account-only-123'


def payload(login_name='new.recipient', role='parent', **changes):
    return {'name': '  Новый Пользователь  ', 'login': login_name, 'password': PASSWORD, 'role': role, **changes}


def enter(client, login_name):
    client.cookies.clear()
    response = client.post('/api/auth/login', json={'login': login_name, 'password': PASSWORD})
    assert response.status_code == 200, response.text


@pytest.mark.parametrize('requested,role', [('parent', 'parent'), ('teacher', 'teacher'), ('curator', 'teacher')])
def test_signup_hashes_password_and_starts_with_empty_private_scope(rig, requested, role):
    client, state, _, _ = rig
    response = client.post('/api/auth/register', json=payload(role=requested))
    assert response.status_code == 201, response.text
    assert response.json() == {'ok': True, 'login': 'new.recipient', 'role': role}
    assert PASSWORD not in response.text and 'password' not in response.text and 'hash' not in response.text
    assert 'set-cookie' not in response.headers  # Sign-in uses the existing session endpoint.
    assert client.get('/api/me').status_code == 401
    with state['store'].db() as db:
        row = db.execute('SELECT * FROM users WHERE login=?', ('new.recipient',)).fetchone()
        assert row['name'] == 'Новый Пользователь' and row['role'] == role and row['active'] == 1
        assert row['password_hash'].startswith('$argon2id$')
        assert PasswordHasher().verify(row['password_hash'], PASSWORD)
        assert db.execute('SELECT COUNT(*) FROM user_groups WHERE user_id=?', (row['id'],)).fetchone()[0] == 0
        assert db.execute('SELECT COUNT(*) FROM user_persons WHERE user_id=?', (row['id'],)).fetchone()[0] == 0
    enter(client, 'new.recipient')
    data = client.get('/api/portal').json()
    assert data['people'] == data['groups'] == data['events'] == data['notifications'] == []
    assert data['unread'] == 0
    for path in ['/api/accounts', '/api/persons', '/api/cameras', '/api/groups', '/api/events']:
        assert client.get(path).status_code == 403, path


def test_only_admin_assignment_unlocks_registered_parent_and_curator_data(rig, jpg):
    client, state, engine, _ = rig
    assert client.post('/api/auth/register', json=payload('new.parent')).status_code == 201
    assert client.post('/api/auth/register', json=payload('new.curator', 'curator')).status_code == 201
    with state['store'].db() as db:
        parent_id = db.execute("SELECT id FROM users WHERE login='new.parent'").fetchone()['id']
        curator_id = db.execute("SELECT id FROM users WHERE login='new.curator'").fetchone()['id']
    login(client)
    groups = [client.post('/api/groups', json={'name': name}).json()['id'] for name in ['A', 'B']]
    people = []
    for index, group in enumerate([groups[0], groups[0], groups[1]]):
        engine.embedding = vector(index)
        people.append(enrollment(client, engine, jpg, name=f'Registration child {index}', group_id=group)['id'])
    enter(client, 'new.parent')
    assert client.get('/api/portal').json()['people'] == []
    assert client.patch(f'/api/accounts/{parent_id}/persons', json={'person_ids': [people[0]]}).status_code == 403
    enter(client, 'new.curator')
    assert client.get('/api/portal').json()['people'] == []
    assert client.patch(f'/api/accounts/{curator_id}/groups', json={'group_ids': groups}).status_code == 403
    client.cookies.clear()
    login(client)
    assert client.patch(f'/api/accounts/{parent_id}/persons', json={'person_ids': [people[0]]}).status_code == 200
    assert client.patch(f'/api/accounts/{curator_id}/groups', json={'group_ids': [groups[0]]}).status_code == 200
    enter(client, 'new.parent')
    assert [person['id'] for person in client.get('/api/portal').json()['people']] == [people[0]]
    assert client.get('/api/attendance', params={'group_id': groups[0]}).status_code == 403
    enter(client, 'new.curator')
    assert {person['id'] for person in client.get('/api/portal').json()['people']} == set(people[:2])
    assert client.get('/api/attendance', params={'group_id': groups[1]}).status_code == 403


@pytest.mark.parametrize('changes', [
    {'role': 'admin'}, {'role': 'student'}, {'person_ids': [1]}, {'group_ids': [1]},
    {'active': 1}, {'password_hash': 'precomputed'}, {'password': 'short-pw'},
    {'password': 'x' * 129}, {'password': {'plain': 'PRIVATE-IN-INVALID-PASSWORD'}},
    {'name': '   '}, {'name': 'x' * 121}, {'login': 'bad login'}, {'login': 'ab'},
])
def test_registration_rejects_privilege_fields_and_invalid_values_without_echoing_password(rig, changes):
    client, _, _, _ = rig
    response = client.post('/api/auth/register', json=payload(**changes))
    assert response.status_code == 422, response.text
    assert PASSWORD not in response.text and 'short-pw' not in response.text
    assert 'PRIVATE-IN-INVALID-PASSWORD' not in response.text
    assert client.get('/api/me').status_code == 401


def test_registration_duplicate_admin_and_existing_login_conflict(rig):
    client, state, _, _ = rig
    assert client.post('/api/auth/register', json=payload('new.parent')).status_code == 201
    for value in ['new.parent', 'NEW.PARENT', 'admin', 'ADMIN']:
        response = client.post('/api/auth/register', json=payload(value))
        assert response.status_code == 409, response.text
        assert PASSWORD not in response.text
    with state['store'].db() as db:
        assert db.execute('SELECT COUNT(*) FROM users').fetchone()[0] == 1


def test_registration_rate_limit_is_per_ip_and_independent_of_login(rig):
    client, _, _, _ = rig
    for index in range(5):
        assert client.post('/api/auth/register', json=payload(f'new.parent.{index}')).status_code == 201
    response = client.post('/api/auth/register', json=payload('limited.parent'))
    assert response.status_code == 429 and int(response.headers['retry-after']) > 0
    login(client)  # Exhausting public signup never exhausts the admin's login budget.
    # A different client IP gets its own small bucket; no second lifespan is started.
    other = TestClient(client.app, base_url='https://testserver', headers={'Origin': 'https://testserver'}, client=('127.0.0.2', 50000))
    try:
        assert other.post('/api/auth/register', json=payload('other.ip.parent')).status_code == 201
    finally:
        other.close()


def test_registration_requires_same_origin_and_bounded_json_body(rig):
    client, _, _, _ = rig
    assert client.post('/api/auth/register', json=payload(), headers={'Origin': 'https://untrusted.invalid'}).status_code == 403
    assert client.post('/api/auth/register', json=payload(), headers={'Origin': ''}).status_code == 403
    assert client.post('/api/auth/register', content='{}', headers={'Content-Type': 'text/plain'}).status_code == 415
    assert client.post('/api/auth/register', content=b'{"password":"PRIVATE-BROKEN-JSON",', headers={'Content-Type': 'application/json'}).status_code == 422
    response = client.post('/api/auth/register', content='x' * 5000, headers={'Content-Type': 'application/json'})
    assert response.status_code == 413 and PASSWORD not in response.text
    # The privileged assignment endpoint remains unavailable without an admin session.
    assert client.post('/api/accounts', json=payload()).status_code == 401
