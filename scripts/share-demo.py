"""Public HTTPS tunnel to the existing laptop TLS server; never disable TLS verification."""
import argparse,json,os,re,shutil,subprocess,time,urllib.request
from pathlib import Path
from urllib.parse import urlsplit

ROOT=Path(__file__).resolve().parents[1]

def save_backend(origin):
    env=ROOT/'.env';content=env.read_text('utf-8')
    content=re.sub(r'^PUBLIC_BACKEND_ORIGIN=.*\n?','',content,flags=re.M)
    env.write_text(content.rstrip()+'\nPUBLIC_BACKEND_ORIGIN='+origin+'\n',encoding='utf-8')

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--site',required=True,help='Exact production Vercel HTTPS origin')
    parser.add_argument('--cloudflared',default=shutil.which('cloudflared'))
    args=parser.parse_args();site=args.site.rstrip('/');url=urlsplit(site)
    if url.scheme!='https' or not url.netloc or url.path or url.query or url.fragment or url.username or url.password:raise SystemExit('Use an exact HTTPS origin for --site')
    if not args.cloudflared or not Path(args.cloudflared).is_file():raise SystemExit('Install cloudflared or supply --cloudflared PATH')
    env=ROOT/'.env';content=env.read_text('utf-8')
    content=re.sub(r'^PUBLIC_FRONTEND_ORIGIN=.*\n?','',content,flags=re.M)
    env.write_text(content.rstrip()+'\nPUBLIC_FRONTEND_ORIGIN='+site+'\n',encoding='utf-8')
    data=ROOT/'data';state=data/'public-tunnel.json'
    if state.exists():
        old=json.loads(state.read_text())
        try:
            with urllib.request.urlopen(old['backend_url']+'/health',timeout=8) as response:
                if response.status==200:
                    save_backend(old['backend_url'])
                    print(old['backend_url']);return
        except Exception:pass
    log=data/'public-tunnel.log';console=data/'public-tunnel-console.log'
    # A fresh log lets us extract only this instance's temporary public hostname.
    if log.exists():log= data/('public-tunnel-'+str(int(time.time()))+'.log')
    with console.open('ab',buffering=0) as output:
        child=subprocess.Popen([args.cloudflared,'tunnel','--no-autoupdate','--protocol','http2','--edge-ip-version','4','--url','https://127.0.0.1:8443',
            '--http-host-header','localhost:8443','--origin-server-name','localhost',
            '--origin-ca-pool',str(ROOT/'certs/local-ca.pem'),'--loglevel','info','--logfile',str(log)],
            cwd=ROOT,stdout=output,stderr=output,creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
    for _ in range(60):
        if child.poll() is not None:raise SystemExit('Tunnel stopped; see data/public-tunnel-console.log')
        text=log.read_text('utf-8',errors='replace') if log.exists() else ''
        found=re.search(r'https://[a-z0-9-]+\.trycloudflare\.com',text)
        if found:
            backend=found.group();state.write_text(json.dumps({'pid':child.pid,'backend_url':backend,'frontend_origin':site},indent=2))
            save_backend(backend)
            print(backend);return
        time.sleep(.5)
    raise SystemExit('Tunnel URL not ready; see data/public-tunnel-console.log')

if __name__=='__main__':main()
