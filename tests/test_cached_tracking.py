from types import SimpleNamespace
from test_tracking import Gallery,face
from app.tracking import Tracker

def test_sparse_embedding_refresh_keeps_confirmed_identity():
    s=SimpleNamespace(hold=3,threshold=.48,margin=.08,observe_size=50,observe_score=.5,brightness=30,observe_blur=8)
    tracker=Tracker(s,Gallery())
    fresh=lambda:face([0,0,100,100],[.9,.1])
    tracker.update(1,[fresh()],now=1)
    assert tracker.update(1,[fresh()],now=1.25)[0]['name']=='A'
    for moment in [1.5,2,2.5,3]:
        cached=fresh();cached.embedding=None
        assert not tracker.needs_embedding(1,cached,now=moment)
        assert tracker.update(1,[cached],now=moment)[0]['name']=='A'
    assert tracker.needs_embedding(1,fresh(),now=3.5)
    assert tracker.update(1,[fresh()],now=3.5)[0]['name']=='A'
    cached=fresh();cached.embedding=None
    assert tracker.update(1,[cached],now=5)[0]['name']=='A'
