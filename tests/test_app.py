import asyncio
import json
import os
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
import pytest
from fastapi.testclient import TestClient
from app.config import Settings, read_settings, save_secrets, secret
from app.db import Database
from app.feeds import parse_feed,parse_subscriptions,parse_date
from app.text import canonical_url,clean_html,topic_matches,sid
from app.network import validate_url,resolve_public
from app.engine import Engine,local_event_match,revision,snapshot_event,due_slot
from app import providers,feeds,network
from app.main import create_app

FIX=Path(__file__).parent/'fixtures'

@pytest.fixture
def db(tmp_path): return Database(tmp_path/'test.sqlite3')

@pytest.fixture
def client(tmp_path,monkeypatch):
    for env in ['NOVIS_ACCESS_TOKEN','TYPESAFE_API_KEY','LLM_API_KEY','OPENAI_API_KEY','LLM_MODEL','LLM_BASE_URL']:
        monkeypatch.delenv(env,raising=False)
    app=create_app(tmp_path/'api',enable_scheduler=False)
    with TestClient(app) as c: yield c


def run(coro): return asyncio.run(coro)

def article(title='Des chercheurs ouvrent un catalogue spatial documenté',url='https://journal.example/test',summary='Une équipe fictive publie un catalogue accompagné de sa documentation.'):
    return {'title':title,'url':url,'summary':summary,'content':'','content_origin':'rss_excerpt','published_at':time.time(),'date_inferred':False}

def add_feed(db,url='https://journal.example/rss'):
    db.execute('INSERT INTO feeds(id,url,title,category,created_at) VALUES(?,?,?,?,?)',('feed',url,'Journal de test','science',time.time()))


def test_url_tracking_removed_not_article_query():
    assert canonical_url('https://EXAMPLE.com/a?id=4&utm_source=rss&fbclid=x#foo')=='https://example.com/a?id=4'

def test_url_default_port_and_empty_query():
    assert canonical_url('https://example.com:443/a?format=')=='https://example.com/a?format='

@pytest.mark.parametrize('url',['file:///etc/passwd','http://user:secret@example.com/a','javascript:alert(1)'])
def test_canonical_rejects_unsafe_urls(url):
    with pytest.raises(ValueError): canonical_url(url)

@pytest.mark.parametrize('url',['http://127.0.0.1/rss','http://[::1]/rss','http://169.254.169.254/latest','http://10.1.2.3/','http://localhost/feed','http://host.local/','https://example.com:8080/feed'])
def test_public_fetch_rejects_private(url):
    with pytest.raises(ValueError): validate_url(url)


def test_local_model_allowed_explicitly(): assert validate_url('http://127.0.0.1:11434/v1',True).port==11434

def test_html_sanitized():
    result=clean_html('<p>Texte utile.</p><script>alert(1)</script><style>bad</style><iframe>bad</iframe>')
    assert result=='Texte utile.'

def test_rss_content_and_source_links():
    name,items=parse_feed((FIX/'news.xml').read_bytes(),'https://journal.example/rss')
    assert name=='Journal de test' and len(items)==2
    assert items[0]['url'].endswith('?id=42')
    assert 'alert' not in items[0]['summary']
    assert items[0]['content_origin']=='rss_content'
    assert items[1]['date_inferred']

def test_atom_relative_url_and_xhtml():
    data=b'''<feed xmlns="http://www.w3.org/2005/Atom"><title>Science</title><entry><title>Atlas</title><link rel="alternate" href="/atlas"/><content type="xhtml"><div xmlns="http://www.w3.org/1999/xhtml"><p>Du texte</p></div></content><published>2026-09-25T07:00:00Z</published></entry></feed>'''
    _,items=parse_feed(data,'https://journal.example/feed')
    assert items[0]['url']=='https://journal.example/atlas' and items[0]['content']=='Du texte'

def test_json_feed():
    data={'title':'F','items':[{'title':'Article','url':'https://journal.example/1','content_text':'Un texte de test','date_published':'2026-09-25T09:00:00Z'}]}
    assert parse_feed(json.dumps(data).encode(),'https://journal.example/')[1][0]['summary']=='Un texte de test'

def test_html_page_is_not_rss():
    with pytest.raises(ValueError): parse_feed(b'<html><body>RSS not here</body></html>','https://journal.example')

def test_dtd_entities_blocked():
    body=b'<!DOCTYPE x [<!ENTITY e SYSTEM "file:///etc/passwd">]><rss><channel><title>&e;</title></channel></rss>'
    with pytest.raises(Exception): parse_feed(body,'https://journal.example/')

def test_opml_nested_folders():
    rows,invalid=parse_subscriptions((FIX/'subscriptions.opml').read_text())
    assert len(rows)==2 and not invalid
    assert rows[1]['folder']=='Technologie / Développement'

def test_import_plain_list_and_invalid():
    rows,invalid=parse_subscriptions('https://journal.example/rss\nhttps://journal.example/rss\nhttp://localhost/\nnot-a-link')
    assert len(rows)==1 and len(invalid)==2

def test_date_fallback_and_offsets():
    now=time.time()
    assert parse_date('not-a-date',now)==(now,True)
    utc,_=parse_date('2026-09-25T06:00:00Z',now)
    paris,_=parse_date('Fri, 25 Sep 2026 08:00:00 +0200',now)
    assert utc==paris

def test_topic_boundaries_and_accents():
    assert topic_matches(['énergie'],'Une nouvelle ÉNERGIE')
    assert not topic_matches(['IA'],'Social et dialogue')

def test_settings_reject_invalid_hours():
    with pytest.raises(ValueError): Settings(morning='22:00',noon='12:00')
    with pytest.raises(ValueError): Settings(timezone='unknown/time')

def test_scheduler_timezone_and_previous_day():
    s=Settings()
    assert due_slot(s,datetime(2026,9,25,13,0,tzinfo=ZoneInfo('Europe/Paris')))==('2026-09-25','noon')
    assert due_slot(s,datetime(2026,9,25,4,0,tzinfo=ZoneInfo('Europe/Paris')))==('2026-09-24','evening')

def test_scheduler_dst_has_civil_slots():
    s=Settings()
    assert due_slot(s,datetime(2026,10,25,13,0,tzinfo=ZoneInfo('Europe/Paris')))[1]=='noon'

def test_no_merge_similar_subject_with_opposite_facts():
    a=article('Un opérateur annonce une hausse de prix de 10 pour cent')
    candidate={'id':'candidate','title':'Un opérateur annonce une baisse de prix de 10 pour cent'}
    assert local_event_match(a,[candidate]) is None

def test_no_merge_changed_numbers():
    a=article('Le catalogue spatial répertorie 150 nouvelles observations documentées')
    candidate={'id':'candidate','title':'Le catalogue spatial répertorie 200 nouvelles observations documentées'}
    assert local_event_match(a,[candidate]) is None

def test_citation_validation_cannot_cross_events():
    passages=[{'text':'Fait','source_ids':['ok']},{'text':'Autre','source_ids':['invented']},{'text':'Sans source','source_ids':[]}]
    assert providers.validate_passages(passages,{'ok'})==[{'text':'Fait','source_ids':['ok']}]

def test_jev_contract(monkeypatch):
    captured={}
    async def fake(url,payload,key,**kwargs):
        captured.update({'url':url,'payload':payload,'key':key})
        return {'model':'jev-test','answers':{'category':{'choice':'tech','confidence':.9},'kind':{'choice':'fait','confidence':.9},'new_fact':{'noul':.8},'interest':{'noul':.7}}}
    monkeypatch.setattr(network,'post_json',fake)
    result=run(providers.classify(article(),[],Settings(interests='sciences'),'fake-key'))
    assert captured['url']=='https://api.typesafe.ai/v1/systemone'
    assert captured['payload']['model']=='jev-latest'
    assert captured['payload']['questions']['category']['type']=='choice'
    assert result['provider']=='jev' and result['category']=='tech'

def test_jev_wrong_schema_rejected(monkeypatch):
    async def fake(*args,**kwargs): return {'answers':{}}
    monkeypatch.setattr(network,'post_json',fake)
    with pytest.raises(ValueError): run(providers.classify(article(),[],Settings(),'key'))

def test_llm_validated_fallback_for_missing_sources(monkeypatch):
    async def fake(*args,**kwargs):
        return {'events':[{'id':'event1','title':'Titre','paragraphs':[{'text':'Inventé','source_ids':['fake']}]}]}
    monkeypatch.setattr(providers,'completion',fake)
    e={'id':'event1','title':'Titre','articles':[{'id':'source1','domain':'journal.example','content':'Texte','summary':'Texte','publisher':'Journal','published_at':time.time(),'title':'Titre','kind':'fait','content_origin':'rss_excerpt'}]}
    assert run(providers.summarize_batch([e],Settings(),''))=={}

def test_secrets_permissions_and_no_plaintext_settings(tmp_path,monkeypatch):
    monkeypatch.delenv('TYPESAFE_API_KEY',raising=False)
    save_secrets({'jev_key':'test-secret'},tmp_path)
    assert secret('jev_key',tmp_path)=='test-secret'
    if os.name!='nt': assert (tmp_path/'secrets.json').stat().st_mode & 0o777==0o600

def test_sync_dedupe_and_editions(db,tmp_path,monkeypatch):
    add_feed(db)
    stamp=datetime(2026,9,26,16,0,tzinfo=ZoneInfo('Europe/Paris')).timestamp()
    # Freeze the collection clock: this regression must not expire after three days.
    monkeypatch.setattr('app.engine.time.time', lambda: stamp)
    payload=[article()]; payload[0]['published_at']=stamp
    async def fake(feed): return payload,{'title':'Journal de test','etag':'abc','modified':None}
    monkeypatch.setattr(feeds,'fetch_feed',fake)
    monkeypatch.setattr('app.engine.secret',lambda *a:'')
    engine=Engine(db,tmp_path)
    result=run(engine.sync())
    assert result['new']==1
    result=run(engine.sync())
    assert result['new']==0 and result['duplicates']==1
    first=run(engine.build('evening',now=datetime(2026,9,26,17,0,tzinfo=ZoneInfo('Europe/Paris')).timestamp()))
    assert first['stats']['events']==1 and first['mode']=='extractive'
    payload[0]['summary']+=' Une mise à jour fournit la liste des instruments.'
    assert run(engine.sync())['updated']==1
    second=run(engine.build('evening',now=datetime(2026,9,26,18,0,tzinfo=ZoneInfo('Europe/Paris')).timestamp()))
    assert second['stats']['events']==1 and second['version']==2
    # Editions are immutable snapshots, not references to mutable article data.
    stored=json.loads(db.one('SELECT payload FROM editions WHERE id=?',(first['id'],))['payload'])
    assert 'mise à jour fournit' not in json.dumps(stored,ensure_ascii=False)

def test_read_revision_reopens_after_update(db,tmp_path,monkeypatch):
    add_feed(db); payload=[article()]
    async def fake(feed): return payload,{'title':'Test'}
    monkeypatch.setattr(feeds,'fetch_feed',fake); monkeypatch.setattr('app.engine.secret',lambda *a:'')
    e=Engine(db,tmp_path);run(e.sync()); eid=db.one('SELECT id FROM events')['id']
    event=snapshot_event(db,eid)
    db.execute('INSERT INTO event_reads VALUES(?,?,?)',(eid,event['revision'],time.time()))
    assert snapshot_event(db,eid)['read']
    payload[0]['summary']+=' Un nouvel élément apparaît.';run(e.sync())
    assert not snapshot_event(db,eid)['read']

def test_jev_error_is_not_claimed_active(db,tmp_path,monkeypatch):
    add_feed(db)
    async def fake_feed(feed):return [article()],{'title':'Test'}
    async def bad_jev(*args,**kwargs):raise ValueError('HTTP 401')
    monkeypatch.setattr(feeds,'fetch_feed',fake_feed);monkeypatch.setattr(providers,'classify',bad_jev)
    monkeypatch.setattr('app.engine.secret',lambda *a:'fake')
    result=run(Engine(db,tmp_path).sync())
    assert result['jev_analyzed']==0 and result['new']==1 and result['errors']

def test_complete_summaries_and_overview_mocked(db,tmp_path,monkeypatch):
    add_feed(db)
    async def fake_feed(feed):return [article()],{'title':'Test'}
    async def fake_batch(events,s,key):
        return {e['id']:{'title':e['title'],'paragraphs':[{'text':'Synthèse de test reformulée.','source_ids':[e['articles'][0]['id']]}],
                        'key_points':[],'context':[],'uncertainties':[],'mode':'generative','model':'test'} for e in events}
    async def fake_overview(events,*args):return [{'text':'Vue d’ensemble de test.','event_ids':[events[0]['id']]}]
    monkeypatch.setattr(feeds,'fetch_feed',fake_feed);monkeypatch.setattr('app.engine.secret',lambda *a:'fake')
    monkeypatch.setattr(providers,'summarize_batch',fake_batch);monkeypatch.setattr(providers,'overview',fake_overview)
    db.setting('preferences',Settings(llm_model='test',jev_enabled=False).model_dump())
    stamp=datetime(2026,9,26,16,0,tzinfo=ZoneInfo('Europe/Paris')).timestamp()
    # Freeze the collection clock: this regression must not expire after three days.
    monkeypatch.setattr('app.engine.time.time', lambda: stamp)
    original=article
    # The fixture article belongs to the evening publication window.
    engine=Engine(db,tmp_path);run(engine.sync())
    db.execute('UPDATE articles SET published_at=?',(stamp,))
    brief=run(engine.build('evening',now=datetime(2026,9,26,17,0,tzinfo=ZoneInfo('Europe/Paris')).timestamp()))
    assert brief['mode']=='generative' and brief['stats']['generative_events']==1
    assert brief['overview'][0]['text']=='Vue d’ensemble de test.'

def test_empty_live_and_isolated_demo(client):
    live=client.get('/api/bootstrap').json();demo=client.get('/api/bootstrap',headers={'X-Workspace':'demo'}).json()
    assert live['counts']['articles']==0 and demo['counts']['articles']==18
    assert not demo['providers']['jev_configured']
    assert live['counts']['feeds']==0

def test_api_source_import_pause_export_delete(client):
    body={'text':(FIX/'subscriptions.opml').read_text()}
    assert client.post('/api/sources/import',json=body).json()['added']==2
    assert client.post('/api/sources/import',json=body).json()['existing']==2
    feeds_=client.get('/api/sources').json()['items'];fid=feeds_[0]['id']
    assert client.patch('/api/sources/'+fid,json={'enabled':False}).status_code==200
    text=client.get('/api/sources-export').text
    assert '<opml' in text and 'xmlUrl' in text
    assert client.request('DELETE','/api/sources/'+fid,json={}).status_code==200

def test_api_settings_keys_redacted(client):
    assert client.put('/api/settings',json={'settings':Settings().model_dump(),'secrets':{'jev_key':'secret-value'}}).status_code==200
    resp=client.get('/api/bootstrap')
    assert resp.json()['providers']['jev_configured']
    assert 'secret-value' not in resp.text
    assert 'secret-value' not in client.get('/api/settings').text

def test_api_job_runs_in_event_loop(client):
    response=client.post('/api/sync',json={})
    assert response.status_code==200
    jid=response.json()['job_id']
    for _ in range(30):
        job=client.get('/api/jobs/'+jid).json()
        if job['status']!='running':break
        time.sleep(.01)
    assert job['status']=='done' and job['result']['no_sources']

def test_api_topic_follow_read_and_export(client):
    headers={'X-Workspace':'demo'}
    b=client.get('/api/bootstrap',headers=headers).json()
    edition=client.get('/api/edition',params={'day':b['today'],'slot':'morning'},headers=headers).json()['edition']
    e=edition['events'][0]
    assert client.post('/api/events/'+e['id']+'/follow',json={'followed':True},headers=headers).status_code==200
    assert client.post('/api/events/'+e['id']+'/read',json={'revision':e['revision']},headers=headers).status_code==200
    d=client.get('/api/events/'+e['id'],headers=headers).json()
    assert d['read'] and d['followed']
    result=client.post('/api/topics',json={'title':'Atlas','keywords':['atlas']},headers=headers)
    assert result.status_code==200
    exported=client.get('/api/editions/'+edition['id']+'/export',headers=headers)
    assert 'DÉMONSTRATION' in exported.text and 'https://' in exported.text

def test_api_unknown_edition_is_empty_not_fake(client):
    assert client.get('/api/edition',params={'day':'2020-01-01','slot':'morning'}).json()['edition'] is None

def test_cross_origin_mutation_blocked(client):
    r=client.post('/api/sync',json={},headers={'Origin':'https://evil.example'})
    assert r.status_code==403

def test_non_json_mutation_blocked(client):
    assert client.post('/api/sync',content='{}',headers={'Content-Type':'text/plain'}).status_code==415

def test_token_auth_login_cookie(client,monkeypatch):
    monkeypatch.setenv('NOVIS_ACCESS_TOKEN','a-private-token-with-enough-entropy')
    assert client.get('/api/bootstrap').status_code==401
    assert client.post('/api/session',json={'token':'wrong'}).status_code==401
    response=client.post('/api/session',json={'token':'a-private-token-with-enough-entropy'})
    assert response.status_code==200
    assert 'HttpOnly' in response.headers['set-cookie']
    assert client.get('/api/bootstrap').status_code==200

def test_bootstrap_csp_and_no_api_cache(client):
    r=client.get('/api/bootstrap')
    assert r.headers['cache-control']=='no-store'
    assert "script-src 'self'" in r.headers['content-security-policy']

def test_jev_can_be_connected_after_first_import_without_false_updates(db,tmp_path,monkeypatch):
    add_feed(db); supplied_key={'value':''}
    async def fake_feed(feed): return [article()],{'title':'Test'}
    monkeypatch.setattr(feeds,'fetch_feed',fake_feed)
    monkeypatch.setattr('app.engine.secret',lambda *a:supplied_key['value'])
    engine=Engine(db,tmp_path);run(engine.sync())
    original=db.one('SELECT * FROM articles')
    async def jev(a,c,s,key):
        return {'provider':'jev','model':'test','category':'science','kind':'fait','interest':.8,'event_id':None}
    monkeypatch.setattr(providers,'classify',jev);supplied_key['value']='fake-key'
    result=run(engine.sync())
    assert result['requalified']==1 and result['updated']==0
    after=db.one('SELECT * FROM articles')
    assert after['changed_at']==original['changed_at'] and after['content_hash']==original['content_hash']
    assert json.loads(after['analysis'])['provider']=='jev'
    assert run(engine.sync())['requalified']==0


def test_network_dns_is_pinned_with_original_host_and_sni(monkeypatch):
    import httpx
    original=httpx.AsyncClient; seen=[]
    async def resolver(host,port,allow_local=False): return '1.1.1.1'
    def handler(request):
        seen.append(request)
        return httpx.Response(200,content=b'feed',headers={'etag':'example'})
    monkeypatch.setattr(network,'resolve_public',resolver)
    monkeypatch.setattr(network.httpx,'AsyncClient',lambda **kw:original(transport=httpx.MockTransport(handler),**kw))
    result=run(network.fetch('https://journal.example/rss'))
    assert result.body==b'feed' and seen[0].url.host=='1.1.1.1'
    assert seen[0].headers['host']=='journal.example'
    assert seen[0].extensions['sni_hostname']=='journal.example'


def test_redirect_to_private_address_is_rechecked(monkeypatch):
    import httpx
    original=httpx.AsyncClient
    async def resolver(*a):return '1.1.1.1'
    def handler(request):return httpx.Response(302,headers={'location':'http://169.254.169.254/latest'})
    monkeypatch.setattr(network,'resolve_public',resolver)
    monkeypatch.setattr(network.httpx,'AsyncClient',lambda **kw:original(transport=httpx.MockTransport(handler),**kw))
    with pytest.raises(ValueError,match='privée|réservée'):
        run(network.fetch('https://journal.example/rss'))


def test_network_response_size_bound(monkeypatch):
    import httpx
    original=httpx.AsyncClient
    async def resolver(*a):return '1.1.1.1'
    def handler(request):return httpx.Response(200,content=b'x'*20)
    monkeypatch.setattr(network,'resolve_public',resolver)
    monkeypatch.setattr(network.httpx,'AsyncClient',lambda **kw:original(transport=httpx.MockTransport(handler),**kw))
    with pytest.raises(ValueError,match='volumineuse'):
        run(network.fetch('https://journal.example/rss',max_bytes=10))


def test_invalid_body_size_header_returns_400(client):
    result=client.post('/api/sources/import',headers={'content-length':'invalid','content-type':'application/json'},content=b'{}')
    assert result.status_code==400


def test_request_size_limit_without_content_length(client):
    # Passing a generator yields a chunked request, not a Content-Length header.
    def chunks():
        for _ in range(3):yield b'x'*800_000
    result=client.post('/api/sources/import',headers={'content-type':'application/json'},content=chunks())
    assert result.status_code==413


def test_rss_media_image_is_kept():
    body='''<rss xmlns:media="http://search.yahoo.com/mrss/"><channel><title>Images</title><item><title>Une actualité illustrée</title><link>https://journal.example/a</link><description><![CDATA[<p>Texte</p>]]></description><media:content url="https://cdn.example/photo.jpg" type="image/jpeg"/></item></channel></rss>'''.encode()
    _,items=parse_feed(body,'https://journal.example/rss')
    assert items[0]['image_url']=='https://cdn.example/photo.jpg'


def test_near_duplicate_headlines_group_locally(db,tmp_path,monkeypatch):
    db.execute('INSERT INTO feeds(id,url,title,category,created_at) VALUES(?,?,?,?,?)',('a','https://a.example/rss','A','tech',time.time()))
    db.execute('INSERT INTO feeds(id,url,title,category,created_at) VALUES(?,?,?,?,?)',('b','https://b.example/rss','B','tech',time.time()))
    now=time.time()
    async def fake(feed):
        if feed['id']=='a':
            item=article('OpenAI lance GPT 6 pour les développeurs','https://a.example/1','OpenAI annonce GPT 6 pour les développeurs.')
        else:
            item=article('GPT 6 : OpenAI lance son modèle destiné aux développeurs','https://b.example/2','Le nouveau modèle GPT 6 est annoncé par OpenAI pour les développeurs.')
        item['published_at']=now
        return [item],{'title':feed['title']}
    monkeypatch.setattr(feeds,'fetch_feed',fake);monkeypatch.setattr('app.engine.secret',lambda *a:'')
    result=run(Engine(db,tmp_path).sync())
    assert result['new']==2
    assert db.one('SELECT COUNT(*) AS n FROM events')['n']==1
    assert db.one('SELECT COUNT(*) AS n FROM articles')['n']==2


def test_html_feed_autodiscovery(monkeypatch):
    from app.network import Fetched
    calls=[]
    html=b'<html><head><link rel="alternate" type="application/rss+xml" href="/feed.xml"></head><body>news</body></html>'
    rss=b'<rss><channel><title>Recovered</title><item><title>Story</title><link>https://site.example/story</link><description>Text</description></item></channel></rss>'
    async def fake(url,**kwargs):
        calls.append(url)
        if url.endswith('/feed.xml'): return Fetched(200,rss,{'content-type':'application/rss+xml'},url)
        return Fetched(200,html,{'content-type':'text/html'},url)
    monkeypatch.setattr(network,'fetch',fake)
    items,meta=run(feeds.fetch_feed({'url':'https://site.example/category','title':'Site','etag':None,'modified':None,'resolved_url':''}))
    assert len(items)==1 and meta['title']=='Recovered'
    assert meta['resolved_url']=='https://site.example/feed.xml'
    assert len(calls)>=2


def test_slot_windows_do_not_depend_on_generation_order():
    from app.engine import slot_window
    s=Settings(morning='07:30',noon='12:30',evening='19:00')
    now=datetime(2026,9,26,16,45,tzinfo=ZoneInfo('Europe/Paris')).timestamp()
    _,m_start,m_end=slot_window(s,'morning',now)
    _,n_start,n_end=slot_window(s,'noon',now)
    assert datetime.fromtimestamp(m_end,ZoneInfo('Europe/Paris')).strftime('%H:%M')=='07:30'
    assert datetime.fromtimestamp(n_start,ZoneInfo('Europe/Paris')).strftime('%H:%M')=='07:30'
    assert datetime.fromtimestamp(n_end,ZoneInfo('Europe/Paris')).strftime('%H:%M')=='12:30'
    assert m_start<n_start<n_end<now


def test_demo_source_archive_and_article_reader_api(client):
    headers={'X-Workspace':'demo'}
    sources=client.get('/api/sources',headers=headers).json()['items']
    fid=sources[0]['id']
    archive=client.get(f'/api/sources/{fid}/articles',headers=headers).json()
    assert archive['total']>0 and archive['items']
    aid=archive['items'][0]['id']
    article=client.get(f'/api/articles/{aid}',headers=headers).json()
    assert article['title'] and article['content'] and article['publisher']


def test_database_migrates_image_and_resolved_feed_columns(tmp_path):
    import sqlite3
    path=tmp_path/'old.sqlite3'
    conn=sqlite3.connect(path)
    conn.executescript('''CREATE TABLE feeds(id TEXT PRIMARY KEY,url TEXT UNIQUE,title TEXT,category TEXT,folder TEXT,enabled INTEGER,last_checked REAL,last_success REAL,etag TEXT,modified TEXT,error TEXT,status TEXT,item_count INTEGER,created_at REAL);
    CREATE TABLE articles(id TEXT PRIMARY KEY,feed_id TEXT,url TEXT UNIQUE,title TEXT,summary TEXT,content TEXT,content_origin TEXT,publisher TEXT,domain TEXT,published_at REAL,date_inferred INTEGER,ingested_at REAL,changed_at REAL,content_hash TEXT,event_id TEXT,category TEXT,kind TEXT,analysis TEXT,saved INTEGER);''')
    conn.close()
    Database(path)
    conn=sqlite3.connect(path)
    feed_cols={r[1] for r in conn.execute('PRAGMA table_info(feeds)')}
    article_cols={r[1] for r in conn.execute('PRAGMA table_info(articles)')}
    conn.close()
    assert 'resolved_url' in feed_cols and 'image_url' in article_cols


def test_lightweight_article_preview_api(client):
    headers={'X-Workspace':'demo'}
    source=client.get('/api/sources',headers=headers).json()['items'][0]
    archive=client.get(f"/api/sources/{source['id']}/articles",headers=headers).json()
    aid=archive['items'][0]['id']
    preview=client.get(f'/api/articles/{aid}/preview',headers=headers).json()
    assert preview['id']==aid and preview['title'] and preview['publisher']
    assert 'content' not in preview


def test_macos_autostart_file_roundtrip(tmp_path,monkeypatch):
    from app import autostart
    root=tmp_path/'app';root.mkdir();(root/'start.py').write_text('print(1)')
    home=tmp_path/'home';home.mkdir()
    monkeypatch.setattr(autostart.platform,'system',lambda:'Darwin')
    enabled=autostart.enable(root,home)
    assert enabled['enabled'] and enabled['method']=='LaunchAgent'
    plist=home/'Library'/'LaunchAgents'/'studio.novis.brief.plist'
    assert plist.exists() and 'start.py' in plist.read_text(errors='ignore')
    disabled=autostart.disable(root,home)
    assert not disabled['enabled'] and not plist.exists()
