from __future__ import annotations
import asyncio
import json
import time
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo
from .config import read_settings
from .engine import due_slot

class BusyError(Exception): pass

class Jobs:
    def __init__(self,engine):
        self.engine=engine; self.db=engine.db; self.task=None
        self.db.execute("UPDATE jobs SET status='interrupted',finished_at=?,message='Interrompu par l’arrêt du serveur. Relance l’opération.' WHERE status='running'",(time.time(),))

    def active(self): return bool(self.task and not self.task.done())

    def start(self,kind,slot=None,sync_first=True):
        if self.active(): raise BusyError('Une opération est déjà en cours')
        jid=uuid.uuid4().hex
        self.db.execute('INSERT INTO jobs(id,kind,status,progress,message,created_at) VALUES(?,?,?,?,?,?)',
                        (jid,kind,'running',0,'Préparation…',time.time()))
        def report(progress,message):
            self.db.execute('UPDATE jobs SET progress=?,message=? WHERE id=?',(int(progress),message,jid))
        async def work():
            try:
                if kind=='sync': result=await self.engine.sync(report)
                else:
                    sync_result=None
                    if sync_first: sync_result=await self.engine.sync(lambda p,m:report(round(p*.4),m))
                    payload=await self.engine.build(slot,lambda p,m:report(40+round(p*.59) if sync_first else p,m))
                    result={'edition_id':payload['id'],'events':len(payload['events']),'sync':sync_result}
                self.db.execute("UPDATE jobs SET status='done',progress=100,finished_at=?,result=? WHERE id=?",(time.time(),json.dumps(result),jid))
            except asyncio.CancelledError:
                self.db.execute("UPDATE jobs SET status='interrupted',finished_at=?,message='Serveur arrêté : opération interrompue' WHERE id=?",(time.time(),jid))
                raise
            except Exception as exc:
                self.db.log(kind,f'{type(exc).__name__} : {str(exc)[:350]}','error')
                self.db.execute("UPDATE jobs SET status='error',finished_at=?,message=? WHERE id=?",(time.time(),f'{type(exc).__name__} : {str(exc)[:250]}',jid))
        self.task=asyncio.create_task(work())
        return jid

    async def close(self):
        if self.active():
            self.task.cancel()
            try: await self.task
            except asyncio.CancelledError: pass

async def scheduler(jobs):
    """One server process, timezone-aware catch-up; tasks persist while the server runs."""
    await asyncio.sleep(3)
    last_attempt={}
    while True:
        try:
            settings=read_settings(jobs.db)
            if not jobs.active() and jobs.db.one('SELECT id FROM feeds WHERE enabled=1 LIMIT 1'):
                now=time.time(); today=datetime.now(ZoneInfo(settings.timezone)).date().isoformat()
                day,slot=due_slot(settings)
                # Before the morning slot: no mislabeled, retroactive evening edition.
                # The morning catch-up will start at the last successful cutoff.
                exists=jobs.db.one('SELECT id FROM editions WHERE day=? AND slot=?',(day,slot))
                key=day+slot
                if settings.auto_brief and day==today and not exists and now-last_attempt.get(key,0)>600:
                    last_attempt[key]=now; jobs.start('edition',slot,sync_first=True)
                elif settings.auto_sync:
                    row=jobs.db.one("SELECT value FROM settings WHERE key='last_sync'")
                    last=float(json.loads(row['value'])) if row else 0
                    if now-last>settings.sync_minutes*60 and now-last_attempt.get('sync',0)>120:
                        last_attempt['sync']=now; jobs.start('sync')
        except asyncio.CancelledError: raise
        except Exception as exc: jobs.db.log('scheduler',str(exc)[:300],'error')
        await asyncio.sleep(30)
