"""Read an existing photo/video; output numbers only. Never writes frames."""
from pathlib import Path
import argparse,json,sys,time
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import cv2,numpy as np
from app.config import Settings
from app.vision import Vision

def measure(image,engine,size,tiling,repeats):
    # One warmup excluded, same image/conditions for every candidate.
    engine.detect_all(image,size,tiling)
    rows=[]
    for _ in range(repeats):
        start=time.perf_counter();faces=engine.detect_all(image,size,tiling);detected=time.perf_counter()
        for face in faces:engine.describe(image,face)
        rows.append({'detect_ms':(detected-start)*1000,'embedding_ms':(time.perf_counter()-detected)*1000,'total_ms':(time.perf_counter()-start)*1000})
    return {'model':engine.settings.model,'det_size':size,'tiling':tiling,'faces':len(faces),
            'min_face_width_px':round(float(min((f.bbox[2]-f.bbox[0] for f in faces),default=0)),1),
            **{k:round(float(np.mean([r[k] for r in rows])),1) for k in rows[0]},
            'quality':[f.quality for f in faces]}

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('source');p.add_argument('--models',nargs='+',default=['buffalo_l']);p.add_argument('--repeats',type=int,default=3);p.add_argument('--video-frames',type=int,default=3);p.add_argument('--json',default='');p.add_argument('--sizes',nargs='+',type=int,choices=[640,960,1280],default=[640,960,1280]);p.add_argument('--tiling',action='store_true')
    args=p.parse_args();image=cv2.imread(args.source)
    images=[]
    if image is not None:images=[image]
    else:
        capture=cv2.VideoCapture(args.source)
        for _ in range(args.video_frames):
            ok,image=capture.read()
            if not ok:break
            images.append(image)
        capture.release()
    if not images:raise SystemExit('Could not read photo/video')
    output=[]
    print('model | det | tiling | frame | faces | min px | detect ms | embedding ms | total ms')
    for model in args.models:
        settings=Settings();settings.model=model;engine=Vision(settings)
        for size,tiling in [(size,False) for size in args.sizes]+([(1280,True)] if args.tiling else []):
            for index,image in enumerate(images):
                r=measure(image,engine,size,tiling,args.repeats);r['frame']=index;output.append(r)
                print(f"{model} | {size} | {tiling} | {index} | {r['faces']} | {r['min_face_width_px']} | {r['detect_ms']} | {r['embedding_ms']} | {r['total_ms']}",flush=True)
    if args.json:
        dest=Path(args.json);dest.parent.mkdir(parents=True,exist_ok=True);dest.write_text(json.dumps({'source':str(args.source),'real_distance_test':False,'rows':output},ensure_ascii=False,indent=2),encoding='utf-8')
