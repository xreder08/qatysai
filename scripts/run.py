from pathlib import Path
import os,sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from dotenv import load_dotenv
# A restarted worker must see the current tunnel URLs, not stale values that
# the long-running Windows supervisor inherited from an older .env.
load_dotenv(ROOT/'.env',override=True)
import uvicorn
if __name__=='__main__':
    if not (ROOT/'certs'/'server.pem').exists():
        raise SystemExit('Run scripts/setup.py --ip YOUR_LAN_IP first')
    os.chdir(ROOT)
    uvicorn.run('app.main:app',host=os.getenv('HOST','0.0.0.0'),port=int(os.getenv('PORT','8443')),
                workers=1,proxy_headers=False,access_log=False,
                ws_max_size=200001,ws_max_queue=1,ws_per_message_deflate=False,
                ssl_certfile=str(ROOT/'certs'/'server.pem'),ssl_keyfile=str(ROOT/'certs'/'server-key.pem'))
