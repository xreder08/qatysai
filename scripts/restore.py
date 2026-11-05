"""Offline Windows backup recovery. Run after stopping scripts/run.py."""
import argparse,socket,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.config import Settings
from app.backup import restore

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('backup');args=parser.parse_args();settings=Settings()
    with socket.socket() as gate:
        try:gate.bind(('0.0.0.0',settings.port))
        except OSError:raise SystemExit('Stop QatysAI before restoring the backup.')
        restore(settings,args.backup)
    print('Restored. Current admin password preserved. Sessions cleared; cameras and curators disabled. Start scripts/run.py and reconnect devices.')
