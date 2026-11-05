"""Local server supervisor: one instance per project, restart after process failure."""
import ctypes,hashlib,socket,subprocess,sys,time
from ctypes import wintypes
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from app.config import Settings

if __name__=='__main__':
    settings=Settings()
    kernel=ctypes.WinDLL('kernel32',use_last_error=True)
    kernel.CreateMutexW.argtypes=[ctypes.c_void_p,wintypes.BOOL,wintypes.LPCWSTR]
    kernel.CreateMutexW.restype=ctypes.c_void_p
    mutex=kernel.CreateMutexW(None,False,'Local\\AiCamera-'+hashlib.sha256(str(ROOT).encode()).hexdigest()[:16])
    if not mutex or ctypes.get_last_error()==183:raise SystemExit(0)
    log=settings.data/'server.log'
    while True:
        with socket.socket() as probe:
            try:probe.bind(('0.0.0.0',settings.port))
            except OSError:time.sleep(10);continue
        with log.open('ab',buffering=0) as output:
            child=subprocess.Popen([sys.executable,str(ROOT/'scripts/run.py')],cwd=ROOT,stdout=output,stderr=output,creationflags=subprocess.CREATE_NO_WINDOW)
            child.wait()
        time.sleep(5)
