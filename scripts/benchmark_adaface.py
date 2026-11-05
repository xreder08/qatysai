"""Controlled image degradation benchmark, not a real distance/accuracy test.

Reads an existing reference image; frames/crops and embeddings stay in RAM.
Writes only numeric measurements. Enrollment reference is the same source image:
these are pipeline checks, NOT independent-person FAR/TAR measurements.
"""
from pathlib import Path
import argparse,json,sys,time
import cv2,numpy as np
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from app.config import Settings
from app.vision import Vision,iou

def run(source,output):
    original=cv2.imread(str(source))
    if original is None:raise ValueError('Cannot read reference image')
    rows=[]
    for name in ('buffalo_l','adaface_ir50_webface4m'):
        settings=Settings();settings.model=name;settings.det_size=960
        engine=Vision(settings)
        reference=engine.detect_all(original,960,False)
        for face in reference:engine.describe(original,face)
        assert len(reference)>=2,'Use reference with at least two faces'
        gallery=np.stack([face.embedding for face in reference])
        # Warm up; no application DB or camera is touched.
        engine.describe(original,reference[0])
        for scale in (1,.5,.25):
            h,w=original.shape[:2]
            image=cv2.resize(original,(round(w*scale),round(h*scale)),interpolation=cv2.INTER_AREA)
            start=time.perf_counter();faces=engine.detect_all(image,960,False);detected=time.perf_counter()
            details=[]
            for face in faces:
                engine.describe(image,face)
                similarities=gallery@face.embedding;rank=np.argsort(similarities)[::-1]
                expected=int(np.argmax([iou(face.bbox,f.bbox*scale) for f in reference]))
                sim=float(similarities[rank[0]]);margin=sim-float(similarities[rank[1]])
                reason=engine.quality_reason(face)
                accepted=not reason and sim>=settings.threshold and margin>=settings.margin+(.03 if face.quality['width_px']<80 else 0)
                details.append({'width_px':face.quality['width_px'],'similarity':round(sim,4),'margin':round(margin,4),
                                'accepted':accepted,'correct':int(rank[0])==expected,'quality_reason':reason})
            row={'model':name,'scale':scale,'faces':len(faces),'detect_ms':round((detected-start)*1000,1),
                 'embedding_ms':round((time.perf_counter()-detected)*1000,1),'accepted_correct':sum(d['accepted'] and d['correct'] for d in details),
                 'accepted_wrong':sum(d['accepted'] and not d['correct'] for d in details),'details':details}
            rows.append(row);print(json.dumps({k:v for k,v in row.items() if k!='details'}),flush=True)
    output.parent.mkdir(exist_ok=True,parents=True)
    output.write_text(json.dumps({'live_test':False,'independent_identity_test':False,'timing_under_uncontrolled_system_load':True,'method':'same-source references, reduced image size; no photographs saved','rows':rows},ensure_ascii=False,indent=2),encoding='utf-8')

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('source',type=Path);parser.add_argument('--output',type=Path,default=ROOT/'reports'/'adaface-benchmark.json')
    args=parser.parse_args();run(args.source,args.output)
