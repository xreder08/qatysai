"""Multiple assigned groups are private to their curator, including reassignment."""
from conftest import login, enrollment, vector
from test_portal import account, enter


def test_curator_create_and_update_multiple_groups_preserves_scope(rig, jpg):
    client, state, engine, settings = rig
    login(client)
    groups = [client.post('/api/groups', json={'name': name}).json()['id'] for name in ['A', 'B', 'C']]
    people = []
    for index, group_id in enumerate(groups):
        engine.embedding = vector(index)
        people.append(enrollment(client, engine, jpg, name=str(index), group_id=group_id)['id'])
    curator = account(client, 'teacher', [groups[0], groups[0], groups[1]], 'teacher.multi')

    enter(client, 'teacher.multi')
    data = client.get('/api/portal').json()
    assert {group['id'] for group in data['groups']} == set(groups[:2])
    assert {person['id'] for person in data['people']} == set(people[:2])
    assert client.get('/api/cameras').status_code == 403
    assert client.get('/api/persons').status_code == 403
    assert client.get('/api/attendance', params={'group_id': groups[2]}).status_code == 403
    assert client.patch(f'/api/accounts/{curator["id"]}/groups', json={'group_ids': groups}).status_code == 403

    client.cookies.clear()
    login(client)
    response = client.patch(f'/api/accounts/{curator["id"]}/groups', json={'group_ids': groups[1:]})
    assert response.status_code == 200
    assert client.patch(f'/api/accounts/{curator["id"]}/groups', json={'group_ids': []}).status_code == 422
    assert client.patch(f'/api/accounts/{curator["id"]}/groups', json={'group_ids': [99999]}).status_code == 422
    enter(client, 'teacher.multi')
    data = client.get('/api/portal').json()
    assert {group['id'] for group in data['groups']} == set(groups[1:])
    assert {person['id'] for person in data['people']} == set(people[1:])
    assert client.get('/api/attendance', params={'group_id': groups[0]}).status_code == 403
    assert client.get('/api/cameras').status_code == 403
    client.cookies.clear()
    assert client.patch(f'/api/accounts/{curator["id"]}/groups', json={'group_ids': groups}).status_code == 401
