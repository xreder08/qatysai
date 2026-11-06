"""SQLite for the local prototype. Only embeddings, identities and events, no images."""
import hashlib, json, sqlite3, threading, time, uuid
from contextlib import contextmanager
from datetime import datetime, timezone, timedelta
import numpy as np
from argon2 import PasswordHasher

def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()

class Store:
    def __init__(self, settings):
        self.settings = settings
        self.lock = threading.RLock()
        self.version = 0
        self.matrix = np.zeros((0, 512), dtype=np.float32)
        self.rows = []
        with self.db() as db:
            db.executescript('''
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS admin(id INTEGER PRIMARY KEY CHECK(id=1), login TEXT, password_hash TEXT);
            CREATE TABLE IF NOT EXISTS sessions(token_hash TEXT PRIMARY KEY, expires REAL);
            CREATE TABLE IF NOT EXISTS groups(id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL);
            CREATE TABLE IF NOT EXISTS persons(id INTEGER PRIMARY KEY, name TEXT NOT NULL, group_id INTEGER REFERENCES groups(id), consent_at REAL NOT NULL, expires REAL NOT NULL, model TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS embeddings(id INTEGER PRIMARY KEY, person_id INTEGER NOT NULL REFERENCES persons(id) ON DELETE CASCADE, pose TEXT NOT NULL, vector BLOB NOT NULL);
            CREATE TABLE IF NOT EXISTS cameras(id INTEGER PRIMARY KEY, name TEXT NOT NULL, room TEXT NOT NULL, group_id INTEGER REFERENCES groups(id), token_hash TEXT, activation_hash TEXT, activation_expires REAL, active INTEGER NOT NULL DEFAULT 1, last_seen REAL);
            CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, person_id INTEGER NOT NULL REFERENCES persons(id) ON DELETE CASCADE, camera_id INTEGER NOT NULL REFERENCES cameras(id), observed_at REAL NOT NULL, similarity REAL NOT NULL);
            CREATE INDEX IF NOT EXISTS event_recent ON events(camera_id,person_id,observed_at);
            ''')
            db.executescript('''
            CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY,login TEXT UNIQUE NOT NULL,name TEXT NOT NULL,role TEXT NOT NULL CHECK(role IN ('parent','teacher')),password_hash TEXT NOT NULL,active INTEGER NOT NULL DEFAULT 1);
            CREATE TABLE IF NOT EXISTS user_persons(user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,person_id INTEGER NOT NULL REFERENCES persons(id) ON DELETE CASCADE,PRIMARY KEY(user_id,person_id));
            CREATE TABLE IF NOT EXISTS user_groups(user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,group_id INTEGER NOT NULL REFERENCES groups(id) ON DELETE CASCADE,PRIMARY KEY(user_id,group_id));
            CREATE TABLE IF NOT EXISTS notifications(id INTEGER PRIMARY KEY,user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,event_id INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,read_at REAL,UNIQUE(user_id,event_id));
            ''')
            if 'user_id' not in [r['name'] for r in db.execute('PRAGMA table_info(sessions)')]:db.execute('ALTER TABLE sessions ADD COLUMN user_id INTEGER REFERENCES users(id) ON DELETE CASCADE')
            if 'deleted_at' not in [r['name'] for r in db.execute('PRAGMA table_info(cameras)')]:db.execute('ALTER TABLE cameras ADD COLUMN deleted_at REAL')
            if 'class_camera' not in [r['name'] for r in db.execute('PRAGMA table_info(cameras)')]:db.execute('ALTER TABLE cameras ADD COLUMN class_camera INTEGER NOT NULL DEFAULT 1')
            db.executescript('''
            CREATE TABLE IF NOT EXISTS lessons(id INTEGER PRIMARY KEY,group_id INTEGER NOT NULL REFERENCES groups(id),title TEXT NOT NULL,started_at REAL NOT NULL,ended_at REAL,created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,last_frame REAL,evaluated_at REAL NOT NULL);
            CREATE UNIQUE INDEX IF NOT EXISTS one_active_lesson ON lessons(group_id) WHERE ended_at IS NULL;
            CREATE TABLE IF NOT EXISTS attendance(lesson_id INTEGER NOT NULL REFERENCES lessons(id) ON DELETE CASCADE,person_id INTEGER NOT NULL REFERENCES persons(id) ON DELETE CASCADE,first_seen REAL NOT NULL,last_seen REAL NOT NULL,away_since REAL,missing_seconds REAL NOT NULL DEFAULT 0,episode INTEGER NOT NULL DEFAULT 0,alerted INTEGER NOT NULL DEFAULT 0,excuse TEXT,excused_until REAL,PRIMARY KEY(lesson_id,person_id));
            CREATE TABLE IF NOT EXISTS attendance_notices(id INTEGER PRIMARY KEY,user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,lesson_id INTEGER NOT NULL REFERENCES lessons(id) ON DELETE CASCADE,person_id INTEGER NOT NULL REFERENCES persons(id) ON DELETE CASCADE,kind TEXT NOT NULL,episode INTEGER NOT NULL,message TEXT NOT NULL,created_at REAL NOT NULL,read_at REAL,resolved_at REAL,UNIQUE(user_id,lesson_id,person_id,kind,episode));
            ''')
            for name,definition in [('schedule_id','INTEGER'),('planned_end','REAL'),('room',"TEXT NOT NULL DEFAULT ''"),('coverage_seconds','REAL NOT NULL DEFAULT 0')]:
                if name not in [r['name'] for r in db.execute('PRAGMA table_info(lessons)')]:db.execute(f'ALTER TABLE lessons ADD COLUMN {name} {definition}')
            db.executescript('''
            CREATE TABLE IF NOT EXISTS schedules(id INTEGER PRIMARY KEY,group_id INTEGER NOT NULL REFERENCES groups(id),weekday INTEGER NOT NULL,title TEXT NOT NULL,room TEXT NOT NULL,start_minute INTEGER NOT NULL,end_minute INTEGER NOT NULL,active INTEGER NOT NULL DEFAULT 1);
            CREATE UNIQUE INDEX IF NOT EXISTS scheduled_instance ON lessons(schedule_id,started_at) WHERE schedule_id IS NOT NULL;
            CREATE TABLE IF NOT EXISTS attendance_corrections(id INTEGER PRIMARY KEY,lesson_id INTEGER NOT NULL REFERENCES lessons(id) ON DELETE CASCADE,person_id INTEGER NOT NULL REFERENCES persons(id) ON DELETE CASCADE,status TEXT NOT NULL,reason TEXT NOT NULL,actor TEXT NOT NULL,created_at REAL NOT NULL);
            CREATE INDEX IF NOT EXISTS correction_lookup ON attendance_corrections(lesson_id,person_id,id);
            ''')
            db.executescript('''
            CREATE TABLE IF NOT EXISTS person_memberships(id INTEGER PRIMARY KEY,person_id INTEGER NOT NULL REFERENCES persons(id) ON DELETE CASCADE,group_id INTEGER REFERENCES groups(id),started_at REAL NOT NULL,ended_at REAL);
            CREATE UNIQUE INDEX IF NOT EXISTS membership_current ON person_memberships(person_id) WHERE ended_at IS NULL;
            CREATE TABLE IF NOT EXISTS schedule_exceptions(id INTEGER PRIMARY KEY,schedule_id INTEGER NOT NULL REFERENCES schedules(id),day TEXT NOT NULL,cancelled INTEGER NOT NULL DEFAULT 0,title TEXT,room TEXT,start_minute INTEGER,end_minute INTEGER,reason TEXT NOT NULL,UNIQUE(schedule_id,day));
            INSERT INTO person_memberships(person_id,group_id,started_at) SELECT p.id,p.group_id,p.consent_at FROM persons p WHERE NOT EXISTS(SELECT 1 FROM person_memberships m WHERE m.person_id=p.id);
            ''')
            if 'cancelled' not in [r['name'] for r in db.execute('PRAGMA table_info(lessons)')]:db.execute('ALTER TABLE lessons ADD COLUMN cancelled INTEGER NOT NULL DEFAULT 0')
            if 'role' not in [r['name'] for r in db.execute('PRAGMA table_info(cameras)')]:
                db.execute("ALTER TABLE cameras ADD COLUMN role TEXT NOT NULL DEFAULT 'class'")
                db.execute("UPDATE cameras SET role='general' WHERE class_camera=0")
            if 'grace_until' not in [r['name'] for r in db.execute('PRAGMA table_info(lessons)')]:db.execute('ALTER TABLE lessons ADD COLUMN grace_until REAL')
            db.executescript('''
            CREATE TABLE IF NOT EXISTS campus_visits(person_id INTEGER NOT NULL REFERENCES persons(id) ON DELETE CASCADE,day TEXT NOT NULL,first_seen REAL NOT NULL,last_seen REAL NOT NULL,camera_id INTEGER REFERENCES cameras(id),PRIMARY KEY(person_id,day));
            CREATE TABLE IF NOT EXISTS alert_policy(id INTEGER PRIMARY KEY CHECK(id=1),late_minutes INTEGER NOT NULL DEFAULT 10,arrival_grace_minutes INTEGER NOT NULL DEFAULT 15,coverage_minutes INTEGER NOT NULL DEFAULT 10,transfer_grace_minutes INTEGER NOT NULL DEFAULT 10,period_days INTEGER NOT NULL DEFAULT 30,late_count INTEGER NOT NULL DEFAULT 3,absent_count INTEGER NOT NULL DEFAULT 2,unconfirmed_count INTEGER NOT NULL DEFAULT 3);
            INSERT OR IGNORE INTO alert_policy(id) VALUES(1);
            UPDATE alert_policy SET arrival_grace_minutes=15 WHERE arrival_grace_minutes<15;
            ''')
            for detail_field in ('student_phone','parent_phone','home_address','tax_id'):
                if detail_field not in [r['name'] for r in db.execute('PRAGMA table_info(persons)')]:db.execute(f"ALTER TABLE persons ADD COLUMN {detail_field} TEXT NOT NULL DEFAULT ''")
            db.executescript('''
            CREATE TABLE IF NOT EXISTS push_subscriptions(id INTEGER PRIMARY KEY,user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,endpoint TEXT NOT NULL UNIQUE,subscription TEXT NOT NULL,active INTEGER NOT NULL DEFAULT 1);
            CREATE TABLE IF NOT EXISTS push_jobs(id INTEGER PRIMARY KEY,notice_id INTEGER NOT NULL REFERENCES attendance_notices(id) ON DELETE CASCADE,subscription_id INTEGER NOT NULL REFERENCES push_subscriptions(id) ON DELETE CASCADE,status TEXT NOT NULL DEFAULT 'pending',attempts INTEGER NOT NULL DEFAULT 0,next_try REAL NOT NULL,UNIQUE(notice_id,subscription_id));
            CREATE TABLE IF NOT EXISTS curator_messages(id INTEGER PRIMARY KEY,user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,message TEXT NOT NULL,created_at REAL NOT NULL,read_at REAL);
            CREATE TABLE IF NOT EXISTS push_tests(id INTEGER PRIMARY KEY,subscription_id INTEGER NOT NULL REFERENCES push_subscriptions(id) ON DELETE CASCADE,created_at REAL NOT NULL,due REAL NOT NULL,status TEXT NOT NULL DEFAULT 'pending');
            ''')
            with_columns=[r['name'] for r in db.execute('PRAGMA table_info(push_tests)')]
            if 'message_id' not in with_columns:db.execute('ALTER TABLE push_tests ADD COLUMN message_id INTEGER REFERENCES curator_messages(id) ON DELETE CASCADE')
            for field,definition in [('kind',"TEXT NOT NULL DEFAULT 'admin_test'"),('person_id','INTEGER REFERENCES persons(id) ON DELETE CASCADE'),('camera_id','INTEGER REFERENCES cameras(id)'),('day','TEXT'),('resolved_at','REAL')]:
                if field not in [r['name'] for r in db.execute('PRAGMA table_info(curator_messages)')]:db.execute(f'ALTER TABLE curator_messages ADD COLUMN {field} {definition}')
            db.execute("CREATE UNIQUE INDEX IF NOT EXISTS wrong_room_once ON curator_messages(user_id,person_id,camera_id,day) WHERE kind='wrong_room'")
            for notice_table in ('attendance_notices','curator_messages','notifications'):
                if 'dismissed_at' not in [r['name'] for r in db.execute(f'PRAGMA table_info({notice_table})')]:db.execute(f'ALTER TABLE {notice_table} ADD COLUMN dismissed_at REAL')
            db.execute('''CREATE TABLE IF NOT EXISTS event_push_jobs(
                id INTEGER PRIMARY KEY,notification_id INTEGER NOT NULL REFERENCES notifications(id) ON DELETE CASCADE,
                subscription_id INTEGER NOT NULL REFERENCES push_subscriptions(id) ON DELETE CASCADE,
                status TEXT NOT NULL DEFAULT 'pending',attempts INTEGER NOT NULL DEFAULT 0,next_try REAL NOT NULL,
                UNIQUE(notification_id,subscription_id))''')
            if 'record_key' not in [r['name'] for r in db.execute('PRAGMA table_info(persons)')]:db.execute('ALTER TABLE persons ADD COLUMN record_key TEXT')
            for row in db.execute('SELECT id FROM persons WHERE record_key IS NULL').fetchall():db.execute('UPDATE persons SET record_key=? WHERE id=?',(uuid.uuid4().hex,row['id']))
            if db.execute('SELECT 1 FROM admin').fetchone() is None:
                if len(settings.password) < 12:
                    raise ValueError('Set ADMIN_PASSWORD (at least 12 characters) in .env or run scripts/setup.py')
                db.execute('INSERT INTO admin VALUES (1,?,?)', (settings.login, PasswordHasher().hash(settings.password)))
        self.refresh()

    @contextmanager
    def db(self):
        conn = sqlite3.connect(self.settings.db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute('PRAGMA foreign_keys=ON')
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def refresh(self):
        with self.lock, self.db() as db:
            rows = db.execute('SELECT p.id,p.name,p.group_id,g.name group_name,p.expires,e.vector,e.pose FROM embeddings e JOIN persons p ON e.person_id=p.id LEFT JOIN groups g ON g.id=p.group_id WHERE p.expires>? AND p.model=?', (time.time(), self.settings.model)).fetchall()
            self.rows = [dict(r) for r in rows]
            self.matrix = np.stack([np.frombuffer(r['vector'], dtype=np.float32) for r in rows]) if rows else np.zeros((0,512), dtype=np.float32)
            self.version += 1

    def cleanup(self):
        with self.lock, self.db() as db:
            count = db.execute('DELETE FROM persons WHERE expires<=?', (time.time(),)).rowcount
            db.execute('DELETE FROM sessions WHERE expires<=?', (time.time(),))
        if count:
            for backup in (self.settings.data/'backups').glob('*.aicbackup'):backup.unlink()
            self.refresh()
        return count

    def candidates(self, embedding, group_id=None):
        with self.lock:
            if not self.rows:
                return []
            sims = self.matrix @ embedding
            best = {}
            for row, sim in zip(self.rows, sims):
                if row['expires'] <= time.time() or (group_id is not None and row['group_id'] != group_id):
                    continue
                if row['id'] not in best or sim > best[row['id']]['similarity']:
                    best[row['id']] = {'person_id':row['id'], 'name':row['name'], 'similarity':float(sim), 'pose':row['pose'],'group_id':row['group_id'],'group_name':row['group_name']}
            return sorted(best.values(), key=lambda r:r['similarity'], reverse=True)

    def register(self, name, group_id, years, samples, details=None, person_id=None):
        now = datetime.fromtimestamp(time.time(), timezone.utc)
        try:
            expiry = now.replace(year=now.year + years).timestamp()
        except ValueError:
            expiry = now.replace(year=now.year + years, day=28).timestamp()
        with self.lock, self.db() as db:
            existing=None
            if person_id is not None:
                existing=db.execute('SELECT * FROM persons WHERE id=? AND expires>?',(person_id,now.timestamp())).fetchone()
                if existing is None:raise ValueError('Участник удалён или срок хранения истёк. Начните новую регистрацию')
            warnings = {}
            for sample in samples:
                for candidate in self.candidates(sample['embedding']):
                    if candidate['person_id'] != person_id and candidate['similarity'] >= self.settings.duplicate:
                        warnings[candidate['person_id']] = candidate
            if existing is not None:
                # Atomic biometric replacement; preserve history and retention date.
                name=existing['name'];expiry=existing['expires']
                db.execute('DELETE FROM embeddings WHERE person_id=?',(person_id,))
                db.execute('UPDATE persons SET model=? WHERE id=?',(self.settings.model,person_id))
            else:
                person_id = db.execute('INSERT INTO persons(name,group_id,consent_at,expires,model) VALUES(?,?,?,?,?)', (name,group_id,now.timestamp(),expiry,self.settings.model)).lastrowid
                db.execute('UPDATE persons SET record_key=? WHERE id=?',(uuid.uuid4().hex,person_id))
                if details:
                    db.execute('UPDATE persons SET student_phone=?,parent_phone=?,home_address=?,tax_id=? WHERE id=?',(*(details.get(k,'') for k in ('student_phone','parent_phone','home_address','tax_id')),person_id))
                db.execute('INSERT INTO person_memberships(person_id,group_id,started_at) VALUES(?,?,?)',(person_id,group_id,now.timestamp()))
            db.executemany('INSERT INTO embeddings(person_id,pose,vector) VALUES(?,?,?)', [(person_id,s['pose'],s['embedding'].astype(np.float32).tobytes()) for s in samples])
        self.refresh()
        return {'id':person_id,'name':name,'expires':expiry,'samples':len(samples),'warnings':list(warnings.values())}

    def delete_person(self, person_id):
        with self.lock, self.db() as db:
            row=db.execute('SELECT record_key FROM persons WHERE id=?',(person_id,)).fetchone()
            if row:
                ledger=self.settings.data/'deleted-records.json'
                keys=set(json.loads(ledger.read_text()) if ledger.exists() else []);keys.add(row['record_key'])
                temp=ledger.with_suffix('.tmp');temp.write_text(json.dumps(sorted(keys)));temp.replace(ledger)
            removed = db.execute('DELETE FROM persons WHERE id=?', (person_id,)).rowcount
        if removed:
            for backup in (self.settings.data/'backups').glob('*.aicbackup'):backup.unlink()
        self.refresh()
        return removed

    def person(self, person_id):
        with self.lock:
            return next(({'id':r['id'],'name':r['name'],'group_id':r['group_id'],'group_name':r['group_name']} for r in self.rows if r['id']==person_id and r['expires']>time.time()), None)

    def event(self, person_id, camera_id, similarity):
        now = time.time()
        with self.lock, self.db() as db:
            if not db.execute('SELECT 1 FROM cameras WHERE id=? AND active=1',(camera_id,)).fetchone():
                return False
            if db.execute('SELECT 1 FROM events WHERE person_id=? AND camera_id=? AND observed_at>?', (person_id,camera_id,now-self.settings.cooldown)).fetchone():
                return False
            if not db.execute('SELECT 1 FROM persons WHERE id=? AND expires>?', (person_id,now)).fetchone():
                return False
            previous=db.execute('SELECT MAX(observed_at) FROM events WHERE person_id=? AND camera_id=?',(person_id,camera_id)).fetchone()[0]
            event_id=db.execute('INSERT INTO events(person_id,camera_id,observed_at,similarity) VALUES(?,?,?,?)', (person_id,camera_id,now,similarity)).lastrowid
            # Parents receive only their explicitly assigned child's event, never group data.
            db.execute('''INSERT OR IGNORE INTO notifications(user_id,event_id)
                SELECT u.id,? FROM users u JOIN user_persons up ON up.user_id=u.id
                WHERE u.role='parent' AND u.active=1 AND up.person_id=?''',(event_id,person_id))
            # Notify own curators independently of lesson/room configuration.
            # Continuous sightings do not repeat: first sighting per local day,
            # or a return after at least 15 minutes with no confirmed event here.
            day_start=datetime.fromtimestamp(now,timezone(timedelta(hours=5))).replace(hour=0,minute=0,second=0,microsecond=0).timestamp()
            recipients=db.execute('''INSERT OR IGNORE INTO notifications(user_id,event_id)
                SELECT u.id,? FROM users u JOIN user_groups ug ON ug.user_id=u.id
                JOIN persons p ON p.group_id=ug.group_id
                WHERE p.id=? AND u.role='teacher' AND u.active=1 AND (
                    ? OR NOT EXISTS(SELECT 1 FROM notifications n JOIN events e ON e.id=n.event_id
                        WHERE n.user_id=u.id AND e.person_id=p.id AND e.camera_id=? AND e.observed_at>=?))
                RETURNING id,user_id''',(event_id,person_id,previous is None or now-previous>=900,camera_id,day_start)).fetchall()
            if self.settings.push_enabled:
                for recipient in recipients:
                    db.execute('''INSERT OR IGNORE INTO event_push_jobs(notification_id,subscription_id,next_try)
                        SELECT ?,id,? FROM push_subscriptions WHERE user_id=? AND active=1''',
                        (recipient['id'],now,recipient['user_id']))
        return True

