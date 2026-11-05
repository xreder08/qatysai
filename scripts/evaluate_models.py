"""Controlled small-face test on an existing image, not a physical distance test.

References and frames stay in RAM. Anonymous face indexes only; no identity names.
"""
from pathlib import Path
import argparse,json,sys,time
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import cv2,numpy as np
from app.config import Settings
from app.vision import Vision,iou

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('source');p.add_argument('--json',default='reports/small-faces.json');args=p.parse_args()
    original=cv2.imread(args.source)
    if original is None:raise SystemExit('Could not read source')
    h,w=original.shape[:2];rows=[]
    for model in ['buffalo_l','antelopev2']:
        s=Settings();s.model=model;engine=Vision(s)
        reference=engine.detect_all(original,960,False)
        for f in reference:engine.describe(original,f)
        vectors=np.stack([f.embedding for f in reference])
        for scale in [1.,.75,.5,.25]:
            image=np.zeros_like(original);rw,rh=round(w*scale),round(h*scale)
            image[:rh,:rw]=cv2.resize(original,(rw,rh),interpolation=cv2.INTER_AREA)
            for size in [640,960,1280]:
                started=time.perf_counter();faces=engine.detect_all(image,size,False)
                details=[]
                for face in faces:
                    engine.describe(image,face)
                    scores=vectors@face.embedding;rank=np.argsort(scores)[::-1]
                    matched=int(rank[0]);similarity=float(scores[matched]);margin=similarity-float(scores[rank[1]])
                    expected=int(np.argmax([iou(face.bbox,f.bbox*scale) for f in reference]))
                    reason=engine.quality_reason(face)
                    accepted=not reason and similarity>=s.threshold and margin>=s.margin+(.03 if face.quality['width_px']<80 else 0)
                    details.append({'width_px':face.quality['width_px'],'similarity':round(similarity,4),'margin':round(margin,4),'accepted':accepted,'correct':matched==expected,'reason':reason})
                row={'model':model,'scale':scale,'det_size':size,'faces':len(faces),'accepted_correct':sum(d['accepted'] and d['correct'] for d in details),'accepted_wrong':sum(d['accepted'] and not d['correct'] for d in details),'total_ms':round((time.perf_counter()-started)*1000,1),'details':details}
                rows.append(row);print(model,scale,size,len(faces),row['accepted_correct'],row['accepted_wrong'],row['total_ms'],flush=True)
    path=Path(args.json);path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps({'source':args.source,'real_distance_test':False,'method':'rescaled source on same-size black canvas; source face references in RAM','rows':rows},ensure_ascii=False,indent=2),encoding='utf-8')
