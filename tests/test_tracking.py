from types import SimpleNamespace
import numpy as np
from app.tracking import Tracker
from app.vision import Face,nms

def face(box,sim):return Face(np.array(box,np.float32),np.zeros((5,2)),.9,np.array(sim,np.float32),{'width_px':100,'det_score':.9,'blur':100,'brightness':100})
class Gallery:
    def candidates(self,emb,group=None):return [{'person_id':i+1,'name':['A','B'][i],'similarity':float(s),'pose':'front'} for i,s in sorted(enumerate(emb),key=lambda r:r[1],reverse=True)]
    def person(self,p):return {'id':p,'name':['A','B'][p-1]} if p else None
    def event(self,*a):return False

def test_two_people_unique_confirmation_hold_switch_and_expiry():
    settings=SimpleNamespace(hold=3,threshold=.48,margin=.08,observe_size=50,observe_score=.5,brightness=30,observe_blur=8)
    tracker=Tracker(settings,Gallery())
    faces=[face([0,0,100,100],[.9,.1]),face([110,0,210,100],[.1,.9])]
    tracker.update(1,faces,now=1)
    rows=tracker.update(1,faces,now=1.5)
    assert [r['name'] for r in rows]==['A','B']
    bad=[face([0,0,100,100],[0,0]),face([110,0,210,100],[0,0])]
    bad[0].quality['blur']=0;bad[1].quality['blur']=0
    rows=tracker.update(1,bad,now=2)
    assert [r['name'] for r in rows]==['A','B']
    swapped=[face([0,0,100,100],[.1,.9]),face([110,0,210,100],[.9,.1])]
    tracker.update(1,swapped,now=2.5)
    rows=tracker.update(1,swapped,now=3)
    assert [r['name'] for r in rows]==['B','A']
    old_ids=[r['track_id'] for r in rows]
    rows=tracker.update(1,faces,now=7)
    assert all(r['track_id'] not in old_ids for r in rows)

def test_same_candidate_not_assigned_to_two_faces():
    s=SimpleNamespace(hold=3,threshold=.48,margin=.08,observe_size=50,observe_score=.5,brightness=30,observe_blur=8)
    tracker=Tracker(s,Gallery());faces=[face([0,0,100,100],[.95,.1]),face([110,0,210,100],[.8,.1])]
    tracker.update(1,faces,now=1);rows=tracker.update(1,faces,now=2)
    assert len([r for r in rows if r['person_id']==1])==1
    assert rows[1]['status']=='uncertain'

def test_nms_selects_best_detection():
    a=face([0,0,100,100],[1,0]);b=face([1,1,101,101],[1,0]);a.score=.6;b.score=.9
    assert nms([a,b])==[b]
