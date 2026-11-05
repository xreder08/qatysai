import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import cv2,numpy as np,pytest
from fastapi.testclient import TestClient
from app.config import Settings
from app.main import create_app
from app.vision import Face

def vector(index=0):
    value=np.zeros(512,np.float32);value[index]=1;return value

class FakeVision:
    providers=['test-double']
    def __init__(self):
        self.pitch=0;self.proxy=0;self.embedding=vector();self.faces=[];self.rejection=''
    def enrollment_face(self,image):
        if self.rejection:raise ValueError(self.rejection)
        return Face(np.array([10,10,110,110],np.float32),np.zeros((5,2),np.float32),.98,self.embedding.copy(),{'width_px':100,'det_score':.98,'blur':100,'brightness':120,'pose_proxy':self.proxy,'pitch_proxy':self.pitch})
    def detect_all(self,image,*args,**kwargs):return self.faces
    def describe(self,image,face,embed=True):return face
    def quality_reason(self,face):return ''

@pytest.fixture
def rig(tmp_path):
    settings=Settings(tmp_path);settings.password='test-password-only-123';settings.login='admin';settings.enroll_hold=0;settings.push_enabled=False;settings.backend_origin='';settings.frontend_origin=''
    engine=FakeVision();app=create_app(settings,engine)
    with TestClient(app,base_url='https://testserver',headers={'Origin':'https://testserver'}) as client:
        yield client,app.state.prototype,engine,settings

@pytest.fixture
def jpg():
    return cv2.imencode('.jpg',np.full((128,128,3),150,np.uint8))[1].tobytes()

def login(client):
    response=client.post('/api/auth/login',json={'login':'admin','password':'test-password-only-123'})
    assert response.status_code==200,response.text
    return response

def camera(client,group_id=None):
    response=client.post('/api/cameras',json={'name':'Test camera','room':'Lab','group_id':group_id})
    assert response.status_code==200,response.text
    code=response.json()['activation_path'].split('/')[-1]
    activation=client.post('/api/camera/activate',json={'code':code})
    assert activation.status_code==200
    return response.json()['id'],activation.json()['device_token'],code

def enrollment(client,engine,jpg,name='Иван',group_id=None):
    start=client.post('/api/enroll/start',json={'surname':'Тестов','first_name':name,'consent':True,'group_id':group_id,'retention_years':1})
    assert start.status_code==200,start.text
    eid=start.json()['enrollment_id']
    for proxy,pitch in [(0,0),(0,0),(12,0),(12,0),(-12,0),(-12,0),(0,-12),(0,-12),(0,12),(0,12)]:
        engine.proxy=proxy;engine.pitch=pitch
        r=client.post('/api/enroll/'+eid+'/sample',content=jpg)
        assert r.status_code==200,r.text
    result=client.post('/api/enroll/'+eid+'/finish')
    assert result.status_code==200,result.text
    return result.json()
