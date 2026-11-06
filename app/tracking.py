"""Independent in-memory camera tracks; no cross-camera routes."""
from collections import Counter,deque
from dataclasses import dataclass,field
import time
import numpy as np
from scipy.optimize import linear_sum_assignment
from .vision import iou

@dataclass
class Track:
    id:int
    box:np.ndarray
    seen:float
    votes:deque=field(default_factory=lambda:deque(maxlen=3))
    person_id:int|None=None
    last_confident:float=0
    stranger_id:int|None=None
    stranger_count:int=0
    last_embedding:float=0
    similarity:float=0

class Tracker:
    def __init__(self, settings, store):
        self.settings=settings;self.store=store;self.cameras={};self.next_id=1

    def needs_embedding(self,camera_id,face,now=None):
        now=time.monotonic() if now is None else now
        matches=sorted([(iou(t.box,face.bbox),t) for t in self.cameras.get(camera_id,{}).values() if now-t.seen<=self.settings.hold],key=lambda item:item[0],reverse=True)
        if not matches or matches[0][0]<.65:return True
        score,t=matches[0]
        if len(matches)>1 and score-matches[1][0]<.2:return True
        return t.person_id is None or self.store.person(t.person_id) is None or now-t.last_embedding>=2

    def update(self,camera_id,faces,group_id=None,now=None,record_events=True):
        now=time.monotonic() if now is None else now
        tracks=self.cameras.setdefault(camera_id,{})
        for tid in list(tracks):
            if now-tracks[tid].seen>self.settings.hold:del tracks[tid]
        old=list(tracks.values());mapping={}
        if old and faces:
            costs=np.ones((len(old),len(faces)))
            for i,t in enumerate(old):
                for j,f in enumerate(faces):costs[i,j]=1-iou(t.box,f.bbox)
            rows,cols=linear_sum_assignment(costs)
            for i,j in zip(rows,cols):
                if costs[i,j]<.85:mapping[j]=old[i]
        entries=[]
        for j,face in enumerate(faces):
            track=mapping.get(j)
            if track is None:
                track=Track(self.next_id,face.bbox,now);self.next_id+=1;tracks[track.id]=track
            track.box=face.bbox.copy();track.seen=now
            reason=self.quality_reason(face)
            candidates=[];accepted=None;similarity=0.;margin=0.
            if not reason and face.embedding is not None:
                track.last_embedding=now
                candidates=self.store.candidates(face.embedding)
                if candidates:
                    similarity=candidates[0]['similarity'];margin=similarity-(candidates[1]['similarity'] if len(candidates)>1 else 0)
                    extra=.03 if face.quality['width_px']<80 else 0
                    if similarity>=self.settings.threshold and margin>=self.settings.margin+extra:
                        accepted=candidates[0]['person_id']
                    elif similarity<self.settings.threshold:reason='Не зарегистрирован'
                    else:reason='Не уверен: кандидаты слишком похожи'
                else:reason='Нет зарегистрированных людей в этой группе'
            elif not reason and face.embedding is None:
                similarity=track.similarity
            entries.append({'track':track,'face':face,'candidate':accepted,'similarity':similarity,'margin':margin,'reason':reason,'candidates':candidates[:2]})
        # One identity per visible track. Highest current evidence wins.
        owners={}
        for e in sorted(entries,key=lambda x:x['similarity'],reverse=True):
            person=e['candidate']
            if person is not None:
                if person in owners:e['candidate']=None;e['reason']='Не уверен: совпадение уже назначено другому лицу'
                else:owners[person]=e['track'].id
        output=[];visible={}
        for e in sorted(entries,key=lambda x:x['similarity'],reverse=True):
            t=e['track'];candidate=e['candidate'];t.votes.append(candidate)
            if candidate is not None:
                t.similarity=e['similarity']
                if t.person_id is not None and candidate!=t.person_id:
                    t.stranger_count=t.stranger_count+1 if t.stranger_id==candidate else 1;t.stranger_id=candidate
                    if t.stranger_count>=2:t.person_id=candidate;t.last_confident=now;t.votes.clear()
                else:
                    t.stranger_count=0;t.stranger_id=None
                    if t.person_id==candidate or Counter(t.votes)[candidate]>=2:t.person_id=candidate;t.last_confident=now
            else:t.stranger_count=0;t.stranger_id=None
            if now-t.last_confident>self.settings.hold:t.person_id=None
            person=self.store.person(t.person_id) if t.person_id is not None else None
            if person and (person['id'] in visible or (person['id'] in owners and owners[person['id']]!=t.id)):
                person=None;t.person_id=None;e['reason']='Не уверен: совпадение принадлежит другому лицу'
            if person:visible[person['id']]=t.id
            status='recognized' if person else ('confirming' if candidate is not None else ('uncertain' if 'Не уверен' in e['reason'] else 'unknown'))
            # A held identity remains visible; no events on poor quality or conflicting frames.
            wrote=False
            if record_events and person and candidate==person['id'] and not e['reason']:
                wrote=self.store.event(person['id'],camera_id,e['similarity'])
            output.append({'track_id':t.id,'bbox':e['face'].bbox.tolist(),'name':person['name'] if person else None,
                           'person_id':person['id'] if person else None,'status':status,'similarity':round(e['similarity'],4),
                           'margin':round(e['margin'],4),'reason':e['reason'],'quality':e['face'].quality,'event_written':wrote,
                           'candidates':e['candidates']})
            other_group=bool(person and group_id is not None and person.get('group_id')!=group_id)
            output[-1].update({'group_id':person.get('group_id') if person else None,'group_name':person.get('group_name') if person else None,'other_group':other_group,'expected_group_id':group_id,'group_hint':('Другая группа: '+(person.get('group_name') or 'без группы')) if other_group else ''})
            output[-1]['observation_ok']=bool(person and not e['reason'] and (candidate==person['id'] or e['face'].embedding is None))
            output[-1]['attendance_ok']=bool(person and not other_group and not e['reason'] and (candidate==person['id'] or e['face'].embedding is None))
        return sorted(output,key=lambda f:f['track_id'])

    def quality_reason(self,face):
        q=face.quality;s=self.settings
        if q['width_px']<s.observe_size:return 'Слишком далеко, подойдите ближе'
        if q['det_score']<s.observe_score:return 'Лицо видно недостаточно хорошо'
        if q['brightness']<s.brightness:return 'Слишком темно, добавьте света'
        if q['blur']<s.observe_blur:return 'Кадр сильно размыт'
        return ''
