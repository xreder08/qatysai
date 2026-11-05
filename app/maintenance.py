import asyncio
from fastapi import Depends
from fastapi.responses import Response
from .backup import snapshot

def register_maintenance(app,state,admin):
    @app.get('/api/backups')
    async def listing(session=Depends(admin)):
        folder=state['store'].settings.data/'backups'
        return [{'name':p.name,'created_at':p.stat().st_mtime,'bytes':p.stat().st_size} for p in sorted(folder.glob('*.aicbackup'),key=lambda p:p.stat().st_mtime,reverse=True)]

    @app.post('/api/backups')
    async def create(session=Depends(admin)):
        path=await asyncio.to_thread(snapshot,state['store'])
        return Response(path.read_bytes(),media_type='application/octet-stream',headers={'Content-Disposition':f'attachment; filename="{path.name}"','Cache-Control':'no-store'})
