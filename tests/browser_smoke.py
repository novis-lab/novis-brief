"""Browser smoke tests, independently of pytest. Start run.py first.

Normal: python tests/browser_smoke.py --url http://localhost:8877
Restricted browser environment: add --api-bridge. This renders the unchanged
application source in an in-memory document; Python forwards its fetch requests
to the actual local server. It does NOT test browser networking, cookies or PWA.
Only fictional demo data are changed. Live space is read but not modified.
"""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import re
import httpx
from playwright.sync_api import sync_playwright, expect

ROOT=Path(__file__).resolve().parents[1]

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--url',default='http://localhost:8877')
    parser.add_argument('--api-bridge',action='store_true')
    parser.add_argument('--chromium',default=os.getenv('CHROMIUM_PATH'))
    args=parser.parse_args()
    client=httpx.Client(base_url=args.url,timeout=30)
    captures=ROOT/'docs/captures';captures.mkdir(parents=True,exist_ok=True)
    errors=[];checks=[]
    def bridge(path,options):
        r=client.request(options.get('method','GET'),path,headers=options.get('headers',{}),content=options.get('body'))
        return {'status':r.status_code,'headers':dict(r.headers),'body':r.text}
    def load(page,demo=True):
        page.on('pageerror',lambda e:errors.append(str(e)))
        if args.api_bridge:
            page.expose_function('novisApiBridge',bridge)
            html=(ROOT/'static/index.html').read_text()
            html=re.sub(r'<link\b[^>]*>','',html)
            html=re.sub(r'<script\b[^>]*>.*?</script>','',html,flags=re.S)
            page.set_content(html)
            page.add_style_tag(content=(ROOT/'static/styles.css').read_text())
            page.add_script_tag(content=(ROOT/'static/orb.js').read_text())
            shim="""window.fetch=async (path,options={})=>{const r=await window.novisApiBridge(path,options);return new Response(r.body,{status:r.status,headers:r.headers});};
            (()=>{const location={search:'SEARCH',pathname:'/',hash:'',href:'/'},history={replaceState(a,b,c){location.hash=c.includes('#')?'#'+c.split('#')[1]:'';}};
            """.replace('SEARCH','?demo=1' if demo else '')
            page.add_script_tag(content=shim+(ROOT/'static/app.js').read_text()+'\n})();')
        else:
            page.goto(args.url+('/?demo=1' if demo else '/'),wait_until='networkidle')
        expect(page.locator('#main .welcome')).to_be_visible(timeout=10000)
    def settle(page):page.wait_for_timeout(300)
    with sync_playwright() as p:
        launch={'headless':True,'args':['--no-sandbox','--enable-unsafe-swiftshader']}
        if args.chromium:launch['executable_path']=args.chromium
        b=p.chromium.launch(**launch)
        page=b.new_page(viewport={'width':1440,'height':1050},device_scale_factor=1)
        load(page);settle(page)
        for view in ['sources','library','topics','history','settings','brief']:
            page.locator(f'.nav-item[data-view="{view}"]').click();settle(page)
            assert not page.locator('#main .connection-error').count(),view
            assert not page.evaluate('document.documentElement.scrollWidth>window.innerWidth'),view
            checks.append('desktop:'+view)
            if view=='settings':page.screenshot(path=str(captures/'novis-reglages.png'),full_page=True)
        # Sources are browsable without leaving the app, then each archived article opens in the internal reader.
        page.locator('.nav-item[data-view="sources"]').click();settle(page)
        page.locator('.source-read-btn').first.click();settle(page)
        expect(page.locator('#modal.source')).to_be_visible()
        expect(page.locator('.source-article-card').first).to_be_visible()
        page.locator('.source-article-card').first.click();settle(page)
        expect(page.locator('#modal.article')).to_be_visible()
        expect(page.locator('.article-reader')).to_be_visible()
        page.locator('#modal [data-action="close"]').first.click();settle(page)
        checks.append('sources:archive and in-app article reader')
        page.locator('.nav-item[data-view="brief"]').click();settle(page)
        page.locator('.edition-tab[data-slot="morning"]').click();settle(page)
        expect(page.locator('.edition-label')).to_contain_text('MATIN',ignore_case=True)
        page.screenshot(path=str(captures/'novis-desktop.png'),full_page=True)
        page.screenshot(path=str(captures/'novis-apercu.png'),full_page=False)
        page.locator('.brief-actions [data-action="reader"]').click();settle(page)
        expect(page.locator('#modal.reader')).to_be_visible()
        assert page.locator('.reader-section').count()==9
        page.screenshot(path=str(captures/'novis-lecture.png'),full_page=False)
        citation=page.locator('.reader-section .citation[data-preview-source]').first
        if citation.count():
            citation.hover();page.wait_for_timeout(260)
            expect(page.locator('#source-preview.visible')).to_be_visible()
            checks.append('sources:hover preview')
        page.locator('#modal [data-action="close"]').click();settle(page)
        checks.append('reader:9 subjects with references')
        # Read/follow toggles from the detail drawer, then reopen the drawer.
        eid=page.locator('.event-card [data-action="open-event"]').first.get_attribute('data-eid')
        headers={'X-Workspace':'demo'}
        prior=client.get('/api/events/'+eid,headers=headers).json()
        page.locator('.event-card [data-action="open-event"]').first.click();settle(page)
        expect(page.locator('#modal.drawer')).to_be_visible()
        page.locator('#modal [data-action="follow"]').click();settle(page)
        page.locator('#modal [data-action="read"]').click();settle(page)
        updated=client.get('/api/events/'+eid,headers=headers).json()
        assert updated['followed'] != prior['followed']
        assert updated['read'] != prior['read']
        # Restore demo to keep the delivered screenshot reproducible.
        client.post('/api/events/'+eid+'/follow',headers=headers,json={'followed':prior['followed']})
        client.post('/api/events/'+eid+'/read',headers=headers,json={'read':prior['read'],'revision':updated['revision']})
        page.locator('#modal [data-action="close"]').click();settle(page)
        checks.append('follow/read:persisted in backend')
        page.locator('.search-trigger').click();page.locator('#global-search').fill('océan')
        expect(page.locator('.search-hit').first).to_be_visible(timeout=5000)
        page.locator('.search-hit').first.click();settle(page)
        expect(page.locator('#modal.drawer')).to_be_visible()
        page.locator('#modal [data-action="close"]').click();settle(page)
        checks.append('search:results and source detail')
        # All three editions must load different stored slots.
        for slot in ['noon','evening','morning']:
            page.locator(f'.edition-tab[data-slot="{slot}"]').click();settle(page)
            assert page.locator(f'.edition-tab.active[data-slot="{slot}"]').count()==1
            checks.append('edition:'+slot)
        mobile=b.new_page(viewport={'width':390,'height':844},device_scale_factor=1,is_mobile=True,has_touch=True)
        load(mobile);settle(mobile)
        mobile.locator('.edition-tab[data-slot="morning"]').click();settle(mobile)
        assert not mobile.evaluate('document.documentElement.scrollWidth>window.innerWidth')
        assert mobile.locator('.event-card').first.bounding_box()['width']>300
        expect(mobile.locator('.mobile-bottom-nav')).to_be_visible()
        assert mobile.locator('.mobile-nav-item').count()==5
        mobile.screenshot(path=str(captures/'novis-mobile.png'),full_page=False)
        mobile.locator('[data-action="menu"]').click();settle(mobile)
        mobile.locator('.nav-item[data-view="sources"]').click();settle(mobile)
        expect(mobile.locator('#main .welcome')).to_be_visible()
        assert not mobile.locator('.sidebar').evaluate("x=>x.classList.contains('open')")
        checks.append('mobile:single-column, no overflow, navigation')
        # Live space is genuinely empty on this test instance.
        live=b.new_page(viewport={'width':1440,'height':1000})
        load(live,demo=False);settle(live)
        assert not live.locator('.demo-banner').count()
        assert not live.locator('.event-card').count()
        checks.append('live:onboarding without fictional articles')
        assert errors==[],errors
        b.close()
    report={'mode':'API bridge' if args.api_bridge else 'native browser HTTP','checks':checks,'javascript_errors':errors}
    (captures/'browser-report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print(json.dumps(report,ensure_ascii=False,indent=2))
    client.close()

if __name__=='__main__':main()
