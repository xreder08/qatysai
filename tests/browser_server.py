"""Isolated browser-test process; generated frames and fake model, never production DB."""
from pathlib import Path
import sys,tempfile,os
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'tests'))
import numpy as np,uvicorn
from app.config import Settings
from app.main import create_app
from app.vision import Face
from conftest import FakeVision,vector

class BrowserVision(FakeVision):
    def __init__(self):super().__init__();self.sample_index=0
    def enrollment_face(self,image):
        draft=next(iter(self.state['drafts'].values()),{'samples':[]});index=min(4,len(draft['samples'])//2)
        self.proxy=[0,12,-12,0,0][index];self.pitch=[0,0,0,-12,12][index]
        return super().enrollment_face(image)
    def detect_all(self,image,*args,**kwargs):
        if getattr(self,'presentation_hidden',False):return []
        return [Face(np.array([80,80,300,350],np.float32),np.zeros((5,2)),.99,vector(),{'width_px':220,'det_score':.99,'blur':100,'brightness':120})]

if __name__=='__main__':
    with tempfile.TemporaryDirectory(prefix='ai-camera-browser-test-') as folder:
        settings=Settings(folder);settings.password='test-password-only-123';settings.login='admin';settings.phone_host='localhost';settings.port=9443;settings.push_enabled=False;settings.backend_origin=''
        engine=BrowserVision();app=create_app(settings,engine);engine.state=app.state.prototype
        @app.get('/_test/id')
        async def test_id():return {'id':os.environ.get('TEST_RUN_ID')}
        from fastapi import Request
        from fastapi.responses import HTMLResponse
        relay_attempts={}
        @app.api_route('/api/_test/relay-error',methods=['GET','POST'])
        async def relay_error(request:Request,mode:str='always'):
            key=request.method+':'+mode;relay_attempts[key]=relay_attempts.get(key,0)+1
            if mode=='recover' and relay_attempts[key]>1:return {'ok':True,'attempts':relay_attempts[key]}
            return HTMLResponse('<html>Simulated Cloudflare error; never expose this page</html>',status_code=530)
        @app.get('/_test/relay-count')
        async def relay_count():return relay_attempts
        @app.post('/_test/presentation-mode')
        async def presentation_mode(hidden:bool):
            engine.presentation_hidden=hidden
            return {'ok':True}
        @app.post('/_test/monthly')
        async def monthly_fixture():
            from datetime import datetime
            from app.attendance import LOCAL_TZ,day_bounds
            import time
            state=app.state.prototype;month=datetime.fromtimestamp(time.time(),LOCAL_TZ).strftime('%Y-%m')
            start,_=day_bounds(month+'-01')
            with state['store'].lock,state['store'].db() as db:
                person=db.execute('SELECT id,group_id FROM persons ORDER BY id LIMIT 1').fetchone()
                pid,gid=person['id'],person['group_id']
                db.execute('UPDATE persons SET consent_at=? WHERE id=?',(start,pid))
                db.execute('UPDATE person_memberships SET started_at=? WHERE person_id=?',(start,pid))
                sid=db.execute('INSERT INTO schedules(group_id,weekday,title,room,start_minute,end_minute,active) VALUES(?,0,?,?,540,630,0)',(gid,'Synthetic lesson','218')).lastrowid
                for offset,status in [(0,'absent'),(7200,'excused'),(14400,None)]:
                    begun=start+9*3600+offset
                    lid=db.execute('INSERT INTO lessons(group_id,title,started_at,ended_at,evaluated_at,schedule_id,planned_end,room) VALUES(?,?,?,?,?,?,?,?)',(gid,'Synthetic lesson',begun,begun+5400,begun+5400,sid,begun+5400,'218')).lastrowid
                    if status:db.execute('INSERT INTO attendance_corrections(lesson_id,person_id,status,reason,actor,created_at) VALUES(?,?,?,?,?,?)',(lid,pid,status,'Synthetic fixture','Test curator',begun+5400))
            return {'month':month,'group_id':gid}
        @app.post('/_test/notice')
        async def test_notice():
            import time
            state=app.state.prototype
            with state['store'].lock,state['store'].db() as db:
                lesson=db.execute('SELECT * FROM lessons ORDER BY id DESC LIMIT 1').fetchone()
                person=db.execute('SELECT id FROM persons ORDER BY id LIMIT 1').fetchone()
                state['attendance'].notice(db,lesson,person['id'],'pattern',0,'Замечен у входа. Присутствие на паре не подтверждено. Требуется проверка.',time.time())
            return {'ok':True}
        uvicorn.run(app,host='127.0.0.1',port=9443,proxy_headers=False,access_log=False,ws_max_size=200001,ws_max_queue=1,ws_per_message_deflate=False,ssl_certfile=str(ROOT/'certs'/'server.pem'),ssl_keyfile=str(ROOT/'certs'/'server-key.pem'))
