"""Optional student details, visible only to the administrator."""
import re
import time
from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field, field_validator

FIELDS = ('student_phone', 'parent_phone', 'home_address', 'tax_id')


class PersonDetails(BaseModel):
    student_phone: str = Field(default='', max_length=40)
    parent_phone: str = Field(default='', max_length=40)
    home_address: str = Field(default='', max_length=300)
    tax_id: str = Field(default='', max_length=32)

    @field_validator('student_phone', 'parent_phone')
    @classmethod
    def phone(cls, value):
        value = re.sub(r'[\s()\-.]', '', value)
        if value and not re.fullmatch(r'\+?[0-9]{7,15}', value):
            raise ValueError('Телефон: от 7 до 15 цифр, знак + допустим в начале')
        return value

    @field_validator('tax_id')
    @classmethod
    def identifier(cls, value):
        value = re.sub(r'\s', '', value)
        if value and not re.fullmatch(r'(?:[0-9]{10}|[0-9]{12})', value):
            raise ValueError('ИИН / ИНН должен содержать 10 или 12 цифр')
        return value

    @field_validator('home_address')
    @classmethod
    def address(cls, value):
        return value.strip()


class PersonEdit(PersonDetails):
    name: str = Field(default='', min_length=1, max_length=242)
    group_id: int | None = Field(default=None, gt=0)

    @field_validator('name')
    @classmethod
    def clean_name(cls, value):
        value=' '.join(value.split())
        if not value:raise ValueError('Введите ФИО ученика')
        return value


def register_person_details(app, state, admin):
    @app.get('/api/persons/{pid}/details')
    async def get_details(pid: int, session=Depends(admin)):
        with state['store'].db() as db:
            row = db.execute('SELECT id,name,group_id,expires,student_phone,parent_phone,home_address,tax_id FROM persons WHERE id=? AND expires>?', (pid, time.time())).fetchone()
            if not row:
                raise HTTPException(404, 'Ученик не найден')
            return dict(row)

    @app.patch('/api/persons/{pid}/details')
    async def update_details(pid: int, payload: PersonEdit, session=Depends(admin)):
        values = payload.model_dump(exclude_unset=True)
        with state['store'].lock, state['store'].db() as db:
            current=db.execute('SELECT group_id FROM persons WHERE id=? AND expires>?', (pid, time.time())).fetchone()
            if not current:
                raise HTTPException(404, 'Ученик не найден')
            if 'group_id' in values:
                gid=values['group_id']
                if gid is not None and not db.execute('SELECT 1 FROM groups WHERE id=?',(gid,)).fetchone():
                    raise HTTPException(422,'Группа не найдена')
                if current['group_id']!=gid:
                    now=time.time()
                    db.execute('UPDATE person_memberships SET ended_at=? WHERE person_id=? AND ended_at IS NULL',(now,pid))
                    db.execute('INSERT INTO person_memberships(person_id,group_id,started_at) VALUES(?,?,?)',(pid,gid,now))
            if values:
                db.execute('UPDATE persons SET ' + ','.join(key + '=?' for key in values) + ' WHERE id=?', [*values.values(), pid])
        if {'name','group_id'} & values.keys():state['store'].refresh()
        return {'ok': True}
