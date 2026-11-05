"""Read numeric runtime diagnostics only; no images, identities or embeddings."""
from pathlib import Path
import argparse,json,ssl,statistics,sys,time
import httpx
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from app.config import Settings

def measure(output,count):
    settings=Settings();raw=(ROOT/'certs/ai-camera-local-ca.cer').read_bytes()
    ca=raw.decode() if raw.startswith(b'-----BEGIN') else ssl.DER_cert_to_PEM_cert(raw)
    origin=f'https://localhost:{settings.port}'
    client=httpx.Client(base_url=origin,verify=ssl.create_default_context(cadata=ca),trust_env=False,headers={'Origin':origin},timeout=15)
    login=client.post('/api/auth/login',json={'login':settings.login,'password':settings.password})
    login.raise_for_status()
    samples=[];last={};deadline=time.monotonic()+30
    try:
        cameras=client.get('/api/cameras').json()
        while len(samples)<count and time.monotonic()<deadline:
            for camera in cameras:
                response=client.get(f"/api/cameras/{camera['id']}/result")
                if response.status_code!=200:continue
                frame=response.json();received=frame.get('received_at')
                if not received or time.time()-received>3 or last.get(camera['id'])==received:continue
                previous=last.get(camera['id']);last[camera['id']]=received
                samples.append({'camera_id':camera['id'],'received_at':received,'width':frame.get('width'),'height':frame.get('height'),
                    'faces':len(frame.get('faces',[])),'interval_ms':round((received-previous)*1000,1) if previous else None,**frame.get('timing',{})})
            time.sleep(.3)
    finally:client.post('/api/auth/logout');client.close()
    report={'live_stream':True,'controlled_distance_test':False,'samples':samples}
    for key in ('detect_ms','embedding_ms','total_ms','interval_ms'):
        values=[row[key] for row in samples if row.get(key) is not None]
        if values:report['median_'+key]=round(statistics.median(values),1)
    if report.get('median_interval_ms'):report['recognition_fps']=round(1000/report['median_interval_ms'],2)
    output.parent.mkdir(exist_ok=True,parents=True);output.write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in report.items() if k!='samples'},indent=2))

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('output',type=Path);parser.add_argument('--count',type=int,default=10)
    args=parser.parse_args();measure(args.output,args.count)
