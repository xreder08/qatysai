"""Windows-user encrypted SQLite snapshots. No plaintext snapshot on disk."""
import ctypes,io,json,os,sqlite3,time,zlib
from ctypes import wintypes
from pathlib import Path
from contextlib import closing

class Blob(ctypes.Structure):
    _fields_=[('size',wintypes.DWORD),('data',ctypes.POINTER(ctypes.c_ubyte))]

def protect(data,decrypt=False):
    if os.name!='nt':raise RuntimeError('These local backups require Windows DPAPI')
    buffer=ctypes.create_string_buffer(data);source=Blob(len(data),ctypes.cast(buffer,ctypes.POINTER(ctypes.c_ubyte)));target=Blob()
    crypt=ctypes.WinDLL('crypt32',use_last_error=True)
    function=crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    function.argtypes=[ctypes.POINTER(Blob),ctypes.c_void_p,ctypes.c_void_p,ctypes.c_void_p,ctypes.c_void_p,wintypes.DWORD,ctypes.POINTER(Blob)]
    function.restype=wintypes.BOOL
    if not function(ctypes.byref(source),None,None,None,None,1,ctypes.byref(target)):raise ctypes.WinError(ctypes.get_last_error())
    try:return ctypes.string_at(target.data,target.size)
    finally:
        kernel=ctypes.WinDLL('kernel32');kernel.LocalFree.argtypes=[ctypes.c_void_p];kernel.LocalFree(ctypes.cast(target.data,ctypes.c_void_p))

def _snapshot(store):
    folder=store.settings.data/'backups';folder.mkdir(exist_ok=True)
    with store.lock,store.db() as src:
        with closing(sqlite3.connect(':memory:')) as dest:
            src.backup(dest);dest.execute('DELETE FROM sessions');dest.commit()
            image=bytearray(dest.serialize())
            # Backup is a complete image, with no external WAL to reopen.
            image[18:20]=bytes([1,1])
            sealed=protect(zlib.compress(image))
    name=time.strftime('%Y%m%d-%H%M%S')+'-'+str(time.time_ns()%1000000)+'.aicbackup'
    target=folder/name;temp=folder/(name+'.tmp');temp.write_bytes(b'AICBACKUP1'+sealed);temp.replace(target)
    for old in sorted(folder.glob('*.aicbackup'),key=lambda p:p.stat().st_mtime,reverse=True)[7:]:old.unlink()
    return target

def snapshot(store):
    with store.lock:return _snapshot(store)

def restore(settings,source):
    """Offline only; caller must stop server. Never replaces the DB before validation."""
    if Path(source).stat().st_size>256*1024*1024:raise ValueError('Backup exceeds limit')
    raw=Path(source).read_bytes()
    if len(raw)>256*1024*1024 or not raw.startswith(b'AICBACKUP1'):raise ValueError('Not an QatysAI backup')
    decoder=zlib.decompressobj();data=decoder.decompress(protect(raw[10:],True),256*1024*1024)
    if not decoder.eof:raise ValueError('Backup exceeds limit or is incomplete')
    with closing(sqlite3.connect(':memory:')) as restored:
        restored.deserialize(data);restored.execute('PRAGMA foreign_keys=ON')
        if restored.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise ValueError('Invalid database')
        if not restored.execute("SELECT 1 FROM sqlite_master WHERE name='person_memberships'").fetchone():raise ValueError('Unsupported backup schema')
        ledger=settings.data/'deleted-records.json'
        for key in json.loads(ledger.read_text()) if ledger.exists() else []:restored.execute('DELETE FROM persons WHERE record_key=?',(key,))
        restored.execute('DELETE FROM persons WHERE expires<=?',(time.time(),))
        restored.execute('DELETE FROM sessions')
        restored.execute('UPDATE cameras SET active=0,token_hash=NULL,activation_hash=NULL')
        restored.execute('UPDATE users SET active=0')
        # Keep the current admin credentials rather than resurrecting an old password.
        admin=None
        if settings.db_path.exists():
            try:
                with closing(sqlite3.connect(settings.db_path)) as current:admin=current.execute('SELECT login,password_hash FROM admin').fetchone()
            except sqlite3.DatabaseError:pass
        if not admin:
            from argon2 import PasswordHasher
            if len(settings.password)<12:raise ValueError('Set ADMIN_PASSWORD before restoring')
            admin=(settings.login,PasswordHasher().hash(settings.password))
        restored.execute('UPDATE admin SET login=?,password_hash=? WHERE id=1',admin)
        restored.commit()
        if restored.execute('PRAGMA foreign_key_check').fetchone():raise ValueError('Broken database references')
        temp=settings.data/'restore.sqlite3.tmp'
        try:
            with closing(sqlite3.connect(temp)) as dest:restored.backup(dest)
            for suffix in ['-wal','-shm']:
                side=Path(str(settings.db_path)+suffix)
                if side.exists():side.unlink()
            temp.replace(settings.db_path)
        finally:
            if temp.exists():temp.unlink()
