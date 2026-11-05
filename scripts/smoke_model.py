"""Actual ONNX + API smoke on an existing reference image; isolated temporary DB.

This verifies plumbing, not biometric accuracy on independent live people.
No image is saved. Synthetic names refer only to numbered reference faces.
"""
from pathlib import Path
import sys,tempfile,time,json,argparse
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import cv2
from fastapi.testclient import TestClient
from app.config import Settings
from app.vision import Vision
from app.main import create_app

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('source');args=parser.parse_args()
    settings=Settings();engine=Vision(settings)
    image=cv2.imread(args.source)
    if image is None:raise SystemExit('Cannot read reference image')
    faces=engine.detect_all(image)
    for face in faces:engine.describe(image,face)
    assert len(faces)>=2,'Need a multi-face reference image'
    payload=cv2.imencode('.jpg',image,[cv2.IMWRITE_JPEG_QUALITY,95])[1].tobytes()
    with tempfile.TemporaryDirectory(prefix='ai-camera-model-smoke-') as folder:
        isolated=Settings(folder);isolated.password='isolated-test-password';isolated.login='admin'
        app=create_app(isolated,engine)
        with TestClient(app,base_url='https://testserver',headers={'Origin':'https://testserver'}) as client:
            assert client.post('/api/auth/login',json={'login':'admin','password':isolated.password}).status_code==200
            state=app.state.prototype;store=state['store']
            group=client.post('/api/groups',json={'name':'Reference group'}).json()['id']
            for index,face in enumerate(faces):
                store.register('Reference '+str(index+1),group if index==0 else None,1,[{'pose':'reference','embedding':face.embedding}]*6)
            camera=client.post('/api/cameras',json={'name':'Reference camera','room':'Test'}).json()
            activation=client.post('/api/camera/activate',json={'code':camera['activation_path'].split('/')[-1]}).json()
            headers={'Authorization':'Bearer '+activation['device_token']}
            rows=[]
            for index in range(4):
                result=client.post('/api/camera/frame',content=payload,headers=headers)
                assert result.status_code==200,result.text
                data=result.json();rows.append({'frame':index+1,'recognized':sum(f['status']=='recognized' for f in data['faces']),'similarities':[f['similarity'] for f in data['faces']],**data['timing']})
            assert rows[1]['recognized']==len(faces),rows
            assert len(client.get('/api/events').json())==len(faces)
            scoped=client.post('/api/cameras',json={'name':'Group camera','group_id':group}).json()
            token=client.post('/api/camera/activate',json={'code':scoped['activation_path'].split('/')[-1]}).json()['device_token']
            for _ in range(2):
                grouped=client.post('/api/camera/frame',content=payload,headers={'Authorization':'Bearer '+token}).json()
            assert sum(f['status']=='recognized' for f in grouped['faces'])==len(faces)
            assert sum(f['other_group'] for f in grouped['faces'])==len(faces)-1
            assert not list(Path(folder).rglob('*.jpg'))
            report={'physical_live_test':False,'model':settings.model,'reference_faces':len(faces),'group_recognized':len(faces),'foreign_group_faces':len(faces)-1,'frames':rows,'events':len(client.get('/api/events').json())}
            destination=ROOT/'reports'/(settings.model+'-api-smoke.json');destination.parent.mkdir(exist_ok=True);destination.write_text(json.dumps(report,indent=2),encoding='utf-8')
            print(json.dumps(report,indent=2))
