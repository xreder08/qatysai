"""Public account creation never grants a group, child, camera or admin scope."""
import asyncio
import time
from collections import OrderedDict, deque
from typing import Literal

from argon2 import PasswordHasher
from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError


class RegistrationIn(BaseModel):
    model_config = ConfigDict(extra='forbid')
    name: str = Field(min_length=1, max_length=120)
    login: str = Field(min_length=3, max_length=60, pattern=r'^[a-zA-Z0-9_.-]+$')
    password: str = Field(min_length=12, max_length=128, repr=False, json_schema_extra={'writeOnly': True, 'format': 'password'})
    role: Literal['teacher', 'curator', 'parent']


def register_registration(app, state):
    # Separate from sign-in attempts, bounded even if many client IPs arrive.
    attempts = OrderedDict()
    period, maximum, max_clients = 600, 5, 1024

    def admit(request):
        now = time.monotonic()
        key = request.client.host if request.client else 'unknown'
        for ip in list(attempts):
            if not attempts[ip] or now - attempts[ip][-1] >= period:
                del attempts[ip]
        bucket = attempts.get(key)
        if bucket is None:
            if len(attempts) >= max_clients:
                raise HTTPException(429, 'Слишком много запросов регистрации. Попробуйте позже', headers={'Retry-After': '600'})
            bucket = attempts[key] = deque()
        while bucket and now - bucket[0] >= period:
            bucket.popleft()
        if len(bucket) >= maximum:
            retry = max(1, int(period - (now - bucket[0])) + 1)
            raise HTTPException(429, 'Слишком много попыток регистрации. Подождите 10 минут', headers={'Retry-After': str(retry)})
        bucket.append(now)

    @app.post('/api/auth/register', status_code=201, openapi_extra={
        'requestBody': {'required': True, 'content': {'application/json': {'schema': RegistrationIn.model_json_schema()}}}
    })
    async def register(request: Request):
        admit(request)
        if request.headers.get('content-type', '').split(';', 1)[0].strip().lower() != 'application/json':
            raise HTTPException(415, 'Отправьте данные регистрации в формате JSON')
        chunks, size = [], 0
        async for chunk in request.stream():
            size += len(chunk)
            if size > 4096:
                raise HTTPException(413, 'Слишком большой запрос регистрации')
            chunks.append(chunk)
        try:
            payload = RegistrationIn.model_validate_json(b''.join(chunks))
        except ValidationError as error:
            # Default validation output echoes input values, including passwords.
            # Return only field names and reasons; never return or log credentials.
            raise HTTPException(422, detail=error.errors(include_input=False, include_context=False, include_url=False)) from None
        name = payload.name.strip()
        if not name:
            raise HTTPException(422, 'Введите ФИО')
        if not payload.password.strip():
            raise HTTPException(422, 'Пароль не может состоять только из пробелов')
        role = 'teacher' if payload.role == 'curator' else payload.role

        def occupied(db):
            return db.execute('SELECT 1 FROM users WHERE login=? COLLATE NOCASE', (payload.login,)).fetchone() or db.execute('SELECT 1 FROM admin WHERE login=? COLLATE NOCASE', (payload.login,)).fetchone()

        with state['store'].db() as db:
            if occupied(db):
                raise HTTPException(409, 'Этот логин уже занят')
        password_hash = await asyncio.to_thread(PasswordHasher().hash, payload.password)
        with state['store'].lock, state['store'].db() as db:
            if occupied(db):
                raise HTTPException(409, 'Этот логин уже занят')
            db.execute('INSERT INTO users(login,name,role,password_hash,active) VALUES(?,?,?,?,1)', (payload.login, name, role, password_hash))
        return {'ok': True, 'login': payload.login, 'role': role}
