from __future__ import annotations
import asyncio
import hashlib
import hmac
import json
import os
import re
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo
from fastapi import FastAPI, Request, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware
from pydantic import BaseModel, Field, ConfigDict
from . import __version__, providers, feeds, network, autostart
from .config import ROOT, DATA, Settings, read_settings, secret, save_secrets
from .db import Database
from .demo import seed_demo
from .engine import Engine, SLOTS, snapshot_event, edition_view, due_slot, markdown_brief
from .feeds import parse_subscriptions
from .jobs import Jobs, BusyError, scheduler
from .text import CATEGORIES, sid, topic_matches, clean_html

class ImportBody(BaseModel):
    text: str = Field(max_length=1_800_000)

class GenerateBody(BaseModel):
    slot: str
    sync_first: bool = True

class TopicBody(BaseModel):
    title: str = Field(min_length=1,max_length=140)
    keywords: list[str] = Field(min_length=1,max_length=20)

class ReadBody(BaseModel):
    revision: str = Field(min_length=1,max_length=64)
    read: bool = True

class FollowBody(BaseModel):
    followed: bool

class FeedPatch(BaseModel):
    model_config=ConfigDict(extra='forbid')
    enabled: bool | None = None
    title: str | None = Field(default=None,min_length=1,max_length=200)
    category: str | None = None


def create_app(data_dir: Path | str=DATA, enable_scheduler: bool=True) -> FastAPI:
    data_dir=Path(data_dir); live=Database(data_dir/'brief.sqlite3')
    demo=Database(data_dir/'demo.sqlite3'); seed_demo(demo)
    engines={'live':Engine(live,data_dir),'demo':Engine(demo,data_dir,demo=True)}
    managers={k:Jobs(v) for k,v in engines.items()}
    @asynccontextmanager
    async def lifespan(app):
        task=asyncio.create_task(scheduler(managers['live'])) if enable_scheduler else None
        yield
        if task:
            task.cancel()
            try: await task
            except asyncio.CancelledError: pass
        for manager in managers.values(): await manager.close()
    app=FastAPI(title='Novis Brief',version=__version__,lifespan=lifespan,
                docs_url=None,redoc_url=None,openapi_url=None)
    app.state.databases={'live':live,'demo':demo}
    app.state.managers=managers
    trusted=os.getenv('NOVIS_TRUSTED_HOSTS','localhost,127.0.0.1,[::1],testserver').split(',')
    app.add_middleware(TrustedHostMiddleware,allowed_hosts=[h.strip() for h in trusted if h.strip()])
    attempts={}
    def signed_cookie(timestamp):
        key=os.getenv('NOVIS_ACCESS_TOKEN','').encode()
        message=str(timestamp)
        return message+'.'+hmac.new(key,message.encode(),hashlib.sha256).hexdigest()
    def authorized(request):
        token=os.getenv('NOVIS_ACCESS_TOKEN','')
        if not token: return True
        supplied=request.headers.get('authorization','').removeprefix('Bearer ')
        if supplied and hmac.compare_digest(supplied,token): return True
        cookie=request.cookies.get('novis_session','')
        try:
            stamp=int(cookie.split('.')[0])
            return 0<=time.time()-stamp<43200 and hmac.compare_digest(cookie,signed_cookie(stamp))
        except (ValueError,IndexError): return False

    @app.middleware('http')
    async def security(request: Request, call_next):
        if request.method not in {'GET','HEAD','OPTIONS'}:
            try:
                size=int(request.headers.get('content-length','0') or 0)
                if size<0: raise ValueError('negative')
            except ValueError:
                return JSONResponse({'detail':'Taille de requête invalide'},status_code=400)
            if size>2_000_000:
                return JSONResponse({'detail':'Import limité à 2 Mo'},status_code=413)
            # Also enforce the limit for streaming/chunked requests.
            chunks=bytearray()
            async for chunk in request.stream():
                chunks.extend(chunk)
                if len(chunks)>2_000_000:
                    return JSONResponse({'detail':'Import limité à 2 Mo'},status_code=413)
            request._body=bytes(chunks)
            origin=request.headers.get('origin')
            if origin and urlsplit(origin).netloc!=request.headers.get('host'):
                return JSONResponse({'detail':'Origine de la requête refusée'},status_code=403)
            if request.url.path.startswith('/api/') and 'application/json' not in request.headers.get('content-type',''):
                return JSONResponse({'detail':'Corps JSON requis'},status_code=415)
        if request.url.path.startswith('/api/') and request.url.path not in {'/api/health','/api/session'} and not authorized(request):
            return JSONResponse({'detail':'Connexion requise'},status_code=401)
        response=await call_next(request)
        response.headers['X-Content-Type-Options']='nosniff'
        response.headers['Referrer-Policy']='no-referrer'
        response.headers['X-Frame-Options']='DENY'
        response.headers['Content-Security-Policy']="default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; font-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
        if request.url.path.startswith('/api/') and not request.url.path.endswith('/image'):
            response.headers['Cache-Control']='no-store'
        return response

    def db_for(request):
        name='demo' if request.headers.get('x-workspace')=='demo' else 'live'
        return app.state.databases[name],name

    @app.exception_handler(BusyError)
    async def busy_handler(request,exc): return JSONResponse({'detail':str(exc)},status_code=409)

    @app.get('/api/health')
    def health(): return {'ok':True,'version':__version__}

    @app.post('/api/session')
    async def login(request: Request):
        address=request.client.host if request.client else 'unknown'
        stamps=[t for t in attempts.get(address,[]) if time.time()-t<60]
        if len(stamps)>=8: raise HTTPException(429,'Trop de tentatives, réessaie dans une minute')
        attempts[address]=stamps+[time.time()]
        data=await request.json(); value=data.get('token','')
        if not isinstance(value,str) or not hmac.compare_digest(value,os.getenv('NOVIS_ACCESS_TOKEN','')):
            raise HTTPException(401,'Clé d’accès incorrecte')
        response=JSONResponse({'ok':True})
        response.set_cookie('novis_session',signed_cookie(int(time.time())),httponly=True,
            secure=request.url.scheme=='https',samesite='strict',max_age=43200)
        return response

    @app.delete('/api/session')
    def logout():
        response=JSONResponse({'ok':True}); response.delete_cookie('novis_session'); return response

    @app.get('/api/bootstrap')
    def bootstrap(request: Request):
        db,name=db_for(request); s=read_settings(db)
        local=datetime.now(ZoneInfo(s.timezone)); _,slot=due_slot(s,local)
        last=db.one("SELECT value FROM settings WHERE key='last_sync'")
        counts={table:db.one(f'SELECT COUNT(*) AS n FROM {table}')["n"] for table in ['feeds','articles','events','topics','editions']}
        jev=bool(secret('jev_key',data_dir)) if name=='live' else False
        llmkey=secret('llm_key',data_dir) if name=='live' else ''
        return {'version':__version__,'workspace':name,'settings':s.model_dump(),'categories':CATEGORIES,
                'today':local.date().isoformat(),'current_slot':slot,'now':time.time(),
                'last_sync':json.loads(last['value']) if last else None,'counts':counts,
                'providers':{'jev_configured':jev,'llm_configured':providers.llm_available(s,llmkey) if name=='live' else False,
                             'llm_key_configured':bool(llmkey),
                             'env_overrides':[k for k in ['TYPESAFE_API_KEY','LLM_API_KEY','OPENAI_API_KEY','LLM_MODEL','LLM_BASE_URL','JEV_MODEL'] if os.getenv(k)]}}

    @app.get('/api/settings')
    def settings_get(request: Request): return read_settings(db_for(request)[0]).model_dump()

    @app.get('/api/autostart')
    def autostart_get(request: Request):
        db_for(request)
        return autostart.status(ROOT)

    @app.post('/api/autostart')
    async def autostart_set(request: Request):
        db,_=db_for(request)
        data=await request.json()
        enabled=bool(data.get('enabled'))
        try:
            result=autostart.enable(ROOT) if enabled else autostart.disable(ROOT)
            db.log('autostart', 'Démarrage automatique activé' if enabled else 'Démarrage automatique désactivé')
            return result
        except Exception as exc:
            db.log('autostart', f'Échec du réglage : {type(exc).__name__} — {str(exc)[:180]}', 'warning')
            raise HTTPException(500, f'Impossible de modifier le démarrage automatique : {str(exc)[:220]}')

    @app.put('/api/settings')
    async def settings_put(request: Request):
        db,name=db_for(request); data=await request.json()
        try: settings=Settings.model_validate(data.get('settings',data))
        except Exception as exc: raise HTTPException(422,str(exc))
        db.setting('preferences',settings.model_dump())
        if name=='live' and isinstance(data.get('secrets'),dict): save_secrets(data['secrets'],data_dir)
        db.log('settings','Préférences enregistrées (aucune clé dans le journal)')
        return {'ok':True,'settings':settings.model_dump()}

    @app.post('/api/providers/test')
    async def test_provider(request: Request):
        db,name=db_for(request); body=await request.json(); s=read_settings(db)
        if name=='demo': return {'ok':False,'message':'Les API externes ne sont jamais appelées en démonstration.'}
        try:
            if body.get('provider')=='jev':
                key=secret('jev_key',data_dir)
                if not key: raise ValueError('Renseigne et enregistre la clé TypeSafe')
                data=await providers.classify({'title':'Exemple de test : une nouvelle bibliothèque Python','summary':'Test technique de classification, pas une actualité réelle.'},[],s,key)
                if data['provider']!='jev': raise ValueError('Active Jev dans les réglages')
                return {'ok':True,'message':'Connexion Jev vérifiée','model':data.get('model')}
            key=secret('llm_key',data_dir)
            if not providers.llm_available(s,key): raise ValueError('Renseigne le modèle et sa clé, puis active la rédaction')
            result=await providers.completion(s,key,'Réponds uniquement en JSON : {"ok":true}.',{'test':'connectivite'})
            if result.get('ok') is not True: raise ValueError('La réponse JSON du modèle est inattendue')
            return {'ok':True,'message':'Connexion au modèle de rédaction vérifiée'}
        except Exception as exc: return {'ok':False,'message':f'{type(exc).__name__} : {str(exc)[:240]}'}

    @app.get('/api/sources')
    def list_sources(request: Request): return {'items':db_for(request)[0].all('SELECT * FROM feeds ORDER BY title COLLATE NOCASE')}

    @app.get('/api/sources/{feed_id}/articles')
    def source_articles(feed_id: str, request: Request, page: int=Query(1,ge=1), limit: int=Query(40,ge=1,le=100)):
        db,_=db_for(request)
        feed=db.one('SELECT * FROM feeds WHERE id=?',(feed_id,))
        if not feed: raise HTTPException(404,'Source introuvable')
        total=db.one('SELECT COUNT(*) AS n FROM articles WHERE feed_id=?',(feed_id,))['n']
        rows=db.all('''SELECT id,url,title,summary,content_origin,publisher,domain,published_at,date_inferred,image_url,event_id,category,kind
                       FROM articles WHERE feed_id=? ORDER BY published_at DESC LIMIT ? OFFSET ?''',
                    (feed_id,limit,(page-1)*limit))
        for row in rows:
            row['image_proxy']=f'/api/articles/{row["id"]}/image' if row.get('image_url') else ''
        return {'source':feed,'items':rows,'total':total,'page':page,'limit':limit}

    @app.post('/api/sources/import')
    def import_sources(body: ImportBody,request: Request):
        db,name=db_for(request)
        try: items,invalid=parse_subscriptions(body.text)
        except Exception as exc: raise HTTPException(422,f'Import non valide : {str(exc)[:240]}')
        if len(items)>500: raise HTTPException(422,'Importe au maximum 500 flux à la fois')
        count=db.one('SELECT COUNT(*) AS n FROM feeds')['n']
        existing={x['url'] for x in db.all('SELECT url FROM feeds')}
        new=[x for x in items if x['url'] not in existing]
        if count+len(new)>1000: raise HTTPException(422,'Cette édition personnelle accepte au maximum 1 000 flux')
        with db.connect() as c:
            for item in new:
                c.execute('INSERT INTO feeds(id,url,title,folder,category,created_at) VALUES(?,?,?,?,?,?)',
                    (sid(item['url']),item['url'],item['title'],item['folder'],item['category'],time.time()))
        db.log('import',f'{len(new)} flux ajoutés, {len(invalid)} adresses non valides')
        return {'added':len(new),'existing':len(items)-len(new),'invalid':invalid[:30]}

    @app.patch('/api/sources/{feed_id}')
    def patch_source(feed_id: str,body: FeedPatch,request: Request):
        db,_=db_for(request)
        if not db.one('SELECT id FROM feeds WHERE id=?',(feed_id,)): raise HTTPException(404,'Source introuvable')
        updates=body.model_dump(exclude_none=True)
        if 'category' in updates and updates['category'] not in CATEGORIES: raise HTTPException(422,'Rubrique inconnue')
        for key,value in updates.items(): db.execute(f'UPDATE feeds SET {key}=? WHERE id=?',(value,feed_id))
        return {'ok':True}

    @app.delete('/api/sources/{feed_id}')
    def delete_source(feed_id: str,request: Request):
        db_for(request)[0].execute('DELETE FROM feeds WHERE id=?',(feed_id,)); return {'ok':True}

    @app.get('/api/sources-export')
    def export_sources(request: Request):
        from xml.etree.ElementTree import Element,SubElement,tostring
        root=Element('opml',version='2.0'); head=SubElement(root,'head'); SubElement(head,'title').text='Novis Brief'
        body=SubElement(root,'body'); folders={}
        for source in db_for(request)[0].all('SELECT * FROM feeds ORDER BY folder,title'):
            parent=body
            if source['folder']:
                if source['folder'] not in folders: folders[source['folder']]=SubElement(body,'outline',text=source['folder'])
                parent=folders[source['folder']]
            SubElement(parent,'outline',type='rss',text=source['title'],title=source['title'],xmlUrl=source['url'])
        return Response(tostring(root,encoding='utf-8',xml_declaration=True),media_type='text/x-opml',
                        headers={'Content-Disposition':'attachment; filename="novis-sources.opml"'})

    @app.post('/api/sync')
    async def sync(request: Request):
        _,name=db_for(request); return {'job_id':managers[name].start('sync')}

    @app.post('/api/editions/generate')
    async def generate(body: GenerateBody,request: Request):
        _,name=db_for(request)
        if body.slot not in SLOTS: raise HTTPException(422,'Édition inconnue')
        if name=='demo': return {'demo':True,'edition_id':'demo-'+body.slot}
        return {'job_id':managers[name].start('edition',body.slot,body.sync_first)}

    @app.get('/api/jobs/latest')
    def latest_job(request: Request):
        return {'job':db_for(request)[0].one('SELECT * FROM jobs ORDER BY created_at DESC LIMIT 1')}

    @app.get('/api/jobs/{job_id}')
    def get_job(job_id: str,request: Request):
        row=db_for(request)[0].one('SELECT * FROM jobs WHERE id=?',(job_id,))
        if not row: raise HTTPException(404,'Opération introuvable')
        if row.get('result'): row['result']=json.loads(row['result'])
        return row

    @app.get('/api/editions')
    def list_editions(request: Request,limit: int=Query(60,ge=1,le=200)):
        db,_=db_for(request)
        rows=db.all('''SELECT e.* FROM editions e JOIN (SELECT day,slot,MAX(version) AS version FROM editions GROUP BY day,slot) latest
                       ON e.day=latest.day AND e.slot=latest.slot AND e.version=latest.version ORDER BY e.cutoff_end DESC LIMIT ?''',(limit,))
        result=[]
        for row in rows:
            p=json.loads(row.pop('payload')); row['stats']=p['stats']; row['mode']=p['mode']; result.append(row)
        return {'items':result}

    @app.get('/api/edition')
    def get_edition(request: Request,day: str,slot: str):
        if not re.fullmatch(r'\d{4}-\d{2}-\d{2}',day) or slot not in SLOTS: raise HTTPException(422,'Date ou édition invalide')
        db,_=db_for(request); row=db.one('SELECT * FROM editions WHERE day=? AND slot=? ORDER BY version DESC LIMIT 1',(day,slot))
        return {'edition':edition_view(db,row) if row else None}

    @app.get('/api/editions/{edition_id}/export')
    def export_edition(edition_id: str,request: Request):
        db,_=db_for(request); row=db.one('SELECT * FROM editions WHERE id=?',(edition_id,))
        if not row: raise HTTPException(404,'Édition introuvable')
        return Response(markdown_brief(json.loads(row['payload'])),media_type='text/markdown',
            headers={'Content-Disposition':f'attachment; filename="novis-{row["day"]}-{row["slot"]}.md"'})

    @app.post('/api/editions/{edition_id}/read')
    def mark_edition(edition_id: str,request: Request):
        db,_=db_for(request); row=db.one('SELECT payload FROM editions WHERE id=?',(edition_id,))
        if not row: raise HTTPException(404,'Édition introuvable')
        with db.connect() as c:
            for e in json.loads(row['payload'])['events']:
                c.execute('INSERT OR REPLACE INTO event_reads VALUES(?,?,?)',(e['id'],e['revision'],time.time()))
            c.execute('UPDATE editions SET read_at=? WHERE id=?',(time.time(),edition_id))
        return {'ok':True}

    def event_detail(db,eid):
        event=snapshot_event(db,eid)
        if not event: return None
        event['summary']=providers.extractive_summary(event)
        for row in db.all('SELECT payload FROM editions ORDER BY cutoff_end DESC LIMIT 30'):
            found=next((e for e in json.loads(row['payload'])['events'] if e['id']==eid and e['revision']==event['revision']),None)
            if found: event['summary']=found['summary']; break
        event['sources']=[{key:a[key] for key in ['id','url','title','publisher','domain','published_at','content_origin','kind','date_inferred','image_url','summary']} for a in event['articles']]
        del event['articles']
        return event

    @app.get('/api/articles/{article_id}/preview')
    def article_preview(article_id: str, request: Request):
        db,_=db_for(request)
        article=db.one('''SELECT id,title,summary,publisher,domain,published_at,date_inferred,image_url,content_origin,category,kind
                          FROM articles WHERE id=?''',(article_id,))
        if not article: raise HTTPException(404,'Article introuvable')
        return {
            **article,
            'date_inferred':bool(article['date_inferred']),
            'image_proxy':f'/api/articles/{article_id}/image' if article.get('image_url') else '',
        }

    @app.get('/api/articles/{article_id}')
    async def article_get(article_id: str, request: Request, enrich: bool=True):
        db,name=db_for(request)
        article=db.one('SELECT * FROM articles WHERE id=?',(article_id,))
        if not article: raise HTTPException(404,'Article introuvable')
        if name!='demo' and enrich and (len(article.get('content') or '')<700 or not article.get('image_url')):
            try:
                enriched=await feeds.readable_article_data(article['url'])
                if enriched:
                    content=enriched.get('content') or article.get('content') or ''
                    image_url=article.get('image_url') or enriched.get('image_url') or ''
                    origin=enriched.get('origin','article_public') if enriched.get('content') else article.get('content_origin','rss_excerpt')
                    db.execute('UPDATE articles SET content=?,content_origin=?,image_url=? WHERE id=?',
                               (content,origin,image_url,article_id))
                    article=db.one('SELECT * FROM articles WHERE id=?',(article_id,))
            except Exception as exc:
                db.log('article',f'{article["publisher"]} : lecture intégrée indisponible — {type(exc).__name__} : {str(exc)[:140]}','warning')
        analysis=json.loads(article.get('analysis') or '{}')
        return {
            'id':article['id'],'title':article['title'],'url':article['url'],'publisher':article['publisher'],'domain':article['domain'],
            'published_at':article['published_at'],'date_inferred':bool(article['date_inferred']),'summary':article['summary'],
            'content':article['content'] or article['summary'],'content_origin':article['content_origin'],'category':article['category'],
            'kind':article['kind'],'image_url':article.get('image_url',''),
            'image_proxy':f'/api/articles/{article_id}/image' if article.get('image_url') else '',
            'full_available':bool(article.get('content') and len(article['content'])>=700),
            'analysis':{k:analysis.get(k) for k in ['provider','brief_priority','interest','new_fact','confidence','explanation']},
        }

    @app.get('/api/articles/{article_id}/image')
    async def article_image(article_id: str, request: Request):
        db,name=db_for(request)
        article=db.one('SELECT image_url FROM articles WHERE id=?',(article_id,))
        if not article or not article.get('image_url'): raise HTTPException(404,'Image introuvable')
        if name=='demo': raise HTTPException(404,'Image de démonstration indisponible')
        try:
            r=await network.fetch(article['image_url'],headers=feeds.BROWSER_HEADERS,max_bytes=4_000_000,timeout=15)
        except Exception as exc:
            raise HTTPException(502,f'Image inaccessible : {type(exc).__name__}')
        ctype=(r.headers.get('content-type') or '').split(';')[0].strip().lower()
        if not ctype.startswith('image/'):
            raise HTTPException(415,'La ressource distante n’est pas une image')
        return Response(r.body,media_type=ctype,headers={'Cache-Control':'private, max-age=3600','X-Content-Type-Options':'nosniff'})

    @app.get('/api/events')
    def events_list(request: Request,q: str='',category: str='all',followed: bool=False,page: int=Query(1,ge=1),limit: int=Query(30,ge=1,le=100)):
        db,_=db_for(request); where=[]; args=[]
        if q:
            where.append('(e.title LIKE ? OR EXISTS(SELECT 1 FROM articles a WHERE a.event_id=e.id AND (a.title LIKE ? OR a.summary LIKE ?)))')
            args += ['%'+q[:200]+'%']*3
        if category!='all': where.append('e.category=?'); args.append(category)
        if followed: where.append('e.followed=1')
        condition=' WHERE '+' AND '.join(where) if where else ''
        total=db.one('SELECT COUNT(*) AS n FROM events e'+condition,args)['n']
        rows=db.all('SELECT e.id FROM events e'+condition+' ORDER BY e.last_change DESC LIMIT ? OFFSET ?',[*args,limit,(page-1)*limit])
        return {'items':[e for row in rows if (e:=event_detail(db,row['id']))], 'total':total,'page':page,'limit':limit}

    @app.get('/api/events/{event_id}')
    def event_get(event_id: str,request: Request):
        event=event_detail(db_for(request)[0],event_id)
        if not event: raise HTTPException(404,'Événement introuvable')
        return event

    @app.post('/api/events/{event_id}/follow')
    def follow_event(event_id: str,body: FollowBody,request: Request):
        db,_=db_for(request)
        if not db.one('SELECT id FROM events WHERE id=?',(event_id,)): raise HTTPException(404,'Événement introuvable')
        db.execute('UPDATE events SET followed=? WHERE id=?',(body.followed,event_id)); return {'ok':True}

    @app.post('/api/events/{event_id}/read')
    def read_event(event_id: str,body: ReadBody,request: Request):
        db,_=db_for(request)
        if not db.one('SELECT id FROM events WHERE id=?',(event_id,)): raise HTTPException(404,'Événement introuvable')
        if body.read: db.execute('INSERT OR REPLACE INTO event_reads VALUES(?,?,?)',(event_id,body.revision,time.time()))
        else: db.execute('DELETE FROM event_reads WHERE event_id=?',(event_id,))
        return {'ok':True}

    @app.get('/api/topics')
    def topics_list(request: Request):
        db,_=db_for(request); result=[]
        articles=db.all('SELECT event_id,title,summary,changed_at FROM articles ORDER BY changed_at DESC')
        for topic in db.all('SELECT * FROM topics ORDER BY created_at DESC'):
            topic['keywords']=json.loads(topic['keywords']); matched={}; fresh=set()
            for a in articles:
                if topic_matches(topic['keywords'],a['title']+' '+a['summary']):
                    matched[a['event_id']]=max(matched.get(a['event_id'],0),a['changed_at'])
                    if a['changed_at']>topic['last_seen']: fresh.add(a['event_id'])
            topic['event_ids']=[k for k,v in sorted(matched.items(),key=lambda p:p[1],reverse=True)]
            topic['new_count']=len(fresh); topic['event_count']=len(matched)
            result.append(topic)
        return {'items':result}

    @app.post('/api/topics')
    def topics_create(body: TopicBody,request: Request):
        db,_=db_for(request); keys=[k.strip()[:120] for k in body.keywords if k.strip()]
        if not keys: raise HTTPException(422,'Ajoute au moins un mot-clé ou une expression')
        if db.one('SELECT COUNT(*) AS n FROM topics')['n']>=100: raise HTTPException(422,'Limite de 100 sujets suivis atteinte')
        tid=uuid.uuid4().hex[:20]
        db.execute('INSERT INTO topics(id,title,keywords,created_at) VALUES(?,?,?,?)',(tid,body.title.strip(),json.dumps(keys,ensure_ascii=False),time.time()))
        return {'id':tid}

    @app.post('/api/topics/{topic_id}/seen')
    def topic_seen(topic_id: str,request: Request):
        db_for(request)[0].execute('UPDATE topics SET last_seen=? WHERE id=?',(time.time(),topic_id)); return {'ok':True}

    @app.delete('/api/topics/{topic_id}')
    def topic_delete(topic_id: str,request: Request):
        db_for(request)[0].execute('DELETE FROM topics WHERE id=?',(topic_id,)); return {'ok':True}

    @app.get('/api/logs')
    def logs(request: Request): return {'items':db_for(request)[0].all('SELECT * FROM logs ORDER BY id DESC LIMIT 150')}

    @app.get('/')
    def index(): return FileResponse(ROOT/'static'/'index.html')

    @app.get('/sw.js')
    def service_worker(): return FileResponse(ROOT/'static'/'sw.js',media_type='application/javascript',headers={'Cache-Control':'no-cache'})

    app.mount('/static',StaticFiles(directory=ROOT/'static'),name='static')
    return app

app=create_app()
