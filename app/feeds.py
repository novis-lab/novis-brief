from __future__ import annotations
import asyncio
import json
import re
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit, urljoin, urlunsplit
from urllib.robotparser import RobotFileParser
from defusedxml import ElementTree as ET
from bs4 import BeautifulSoup
from . import network
from .text import canonical_url, clean_html, category_for

BROWSER_HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 '
                  '(KHTML, like Gecko) Chrome/151.0.0.0 Safari/537.36',
    'Accept': 'application/rss+xml, application/atom+xml, application/feed+json, application/xml, text/xml, text/html;q=0.9, */*;q=0.7',
    'Accept-Language': 'fr-FR,fr;q=0.9,en;q=0.7',
}


def localname(tag: str) -> str:
    return tag.rsplit('}', 1)[-1].lower()


def element_text(node) -> str:
    # Atom content may embed XHTML rather than HTML-escaped text.
    return ''.join(node.itertext()) if node is not None else ''


def find_text(node, *names: str) -> str:
    for name in names:
        for child in node:
            if localname(child.tag) == name:
                return element_text(child).strip()
    return ''


def parse_date(value: str | None, now: float) -> tuple[float, bool]:
    if not value:
        return now, True
    try:
        try:
            dt = parsedate_to_datetime(value)
        except (ValueError, TypeError):
            dt = datetime.fromisoformat(value.replace('Z', '+00:00'))
        inferred = dt.tzinfo is None
        if inferred:
            dt = dt.replace(tzinfo=timezone.utc)
        ts = dt.timestamp()
        # Future publication dates are not silently presented as verified.
        if ts > now + 86400 or ts < 0:
            return now, True
        return ts, inferred
    except (ValueError, TypeError, OverflowError):
        return now, True


def safe_media_url(value: str | None, base_url: str) -> str:
    if not value:
        return ''
    try:
        value = value.strip().split()[0]
        absolute = urljoin(base_url, value)
        p = urlsplit(absolute)
        if p.scheme not in {'http', 'https'} or not p.hostname or p.username or p.password:
            return ''
        # Image query strings often carry CDN resize/signature data, so preserve them.
        host = p.hostname.encode('idna').decode().lower()
        if ':' in host:
            host = '[' + host + ']'
        if p.port and p.port != (443 if p.scheme == 'https' else 80):
            host += ':' + str(p.port)
        return urlunsplit((p.scheme.lower(), host, p.path or '/', p.query, ''))
    except Exception:
        return ''


def image_from_html(html: str, base_url: str) -> str:
    if not html:
        return ''
    soup = BeautifulSoup(html, 'html.parser')
    # Prefer explicit article metadata over the first inline image.
    for attrs in [
        {'property': 'og:image'}, {'property': 'og:image:url'}, {'name': 'twitter:image'},
        {'name': 'twitter:image:src'}, {'itemprop': 'image'},
    ]:
        tag = soup.find('meta', attrs=attrs)
        if tag and tag.get('content'):
            url = safe_media_url(tag.get('content'), base_url)
            if url:
                return url
    for img in soup.find_all('img', limit=12):
        value = img.get('data-src') or img.get('data-lazy-src') or img.get('src')
        if not value and img.get('srcset'):
            value = img['srcset'].split(',')[-1].strip().split()[0]
        url = safe_media_url(value, base_url)
        if url and not re.search(r'(?:logo|avatar|icon|pixel|tracking|spacer)', url, re.I):
            return url
    return ''


def image_from_xml_item(node, base_url: str, html_candidates: list[str]) -> str:
    for child in node.iter():
        name = localname(child.tag)
        if name in {'thumbnail', 'content'} and child.attrib.get('url'):
            typ = (child.attrib.get('type') or '').lower()
            medium = (child.attrib.get('medium') or '').lower()
            if name == 'thumbnail' or typ.startswith('image/') or medium == 'image' or not typ:
                url = safe_media_url(child.attrib.get('url'), base_url)
                if url:
                    return url
        if name == 'enclosure' and child.attrib.get('url'):
            typ = (child.attrib.get('type') or '').lower()
            if typ.startswith('image/'):
                url = safe_media_url(child.attrib.get('url'), base_url)
                if url:
                    return url
    for html in html_candidates:
        url = image_from_html(html, base_url)
        if url:
            return url
    return ''


def parse_feed(body: bytes, feed_url: str, now: float | None = None) -> tuple[str, list[dict]]:
    now = now or time.time()
    stripped = body.lstrip()
    if stripped.startswith(b'{'):
        data = json.loads(body)
        if not isinstance(data.get('items'), list):
            raise ValueError('Ce JSON n’est pas un flux JSON Feed')
        raw = []
        for i in data['items'][:500]:
            attachments = i.get('attachments') if isinstance(i.get('attachments'), list) else []
            attachment_image = next((a.get('url') for a in attachments if isinstance(a, dict) and str(a.get('mime_type', '')).startswith('image/')), '')
            raw.append({
                'title': i.get('title', ''),
                'url': i.get('url') or i.get('external_url'),
                'summary': i.get('summary') or i.get('content_text') or i.get('content_html', ''),
                'content': i.get('content_text') or i.get('content_html', ''),
                'date': i.get('date_published') or i.get('date_modified'),
                'image': i.get('image') or i.get('banner_image') or attachment_image or '',
            })
        title = data.get('title', '')
    else:
        # DefusedXML intentionally rejects DTDs. If this is HTML, fetch_feed will
        # try RSS autodiscovery instead of parsing the page as XML.
        root = ET.fromstring(body, forbid_dtd=True)
        if localname(root.tag) not in {'rss', 'feed', 'rdf'}:
            raise ValueError('La réponse n’est ni RSS ni Atom (une page HTML ne suffit pas)')
        channel = next((x for x in root if localname(x.tag) == 'channel'), root)
        title = find_text(channel, 'title')
        raw = []
        for node in root.iter():
            if localname(node.tag) not in {'item', 'entry'}:
                continue
            url = find_text(node, 'link')
            for ch in node:
                if localname(ch.tag) == 'link' and ch.attrib.get('rel', 'alternate') == 'alternate' and ch.attrib.get('href'):
                    url = ch.attrib['href']
                    break
            if not url:
                candidate = find_text(node, 'guid', 'id')
                if candidate.startswith(('http://', 'https://')):
                    url = candidate
            full = find_text(node, 'encoded', 'content')
            summary = find_text(node, 'description', 'summary') or full
            raw.append({
                'title': find_text(node, 'title'), 'url': url,
                'summary': summary, 'content': full,
                'date': find_text(node, 'pubdate', 'published', 'date', 'updated'),
                'image': image_from_xml_item(node, feed_url, [full, summary]),
            })
            if len(raw) >= 500:
                break
    result = []
    for item in raw:
        if not item.get('title') or not item.get('url'):
            continue
        try:
            link = canonical_url(urljoin(feed_url, item['url']))
        except (ValueError, TypeError):
            continue
        published, inferred = parse_date(item.get('date'), now)
        raw_summary = str(item.get('summary', '') or '')
        raw_content = str(item.get('content', '') or '')
        summary, content = clean_html(raw_summary), clean_html(raw_content)
        image = safe_media_url(item.get('image'), feed_url) or image_from_html(raw_content or raw_summary, feed_url)
        result.append({
            'title': clean_html(item['title'])[:600], 'url': link,
            'summary': summary[:18000], 'content': content[:30000],
            'image_url': image,
            'content_origin': 'rss_content' if content else 'rss_excerpt',
            'published_at': published, 'date_inferred': inferred,
        })
    return clean_html(title)[:200], result


def parse_subscriptions(text: str) -> tuple[list[dict], list[str]]:
    """Accept Inoreader OPML, JSON URL arrays, or a pasted one-URL-per-line list."""
    text = text.strip()
    raw = []
    invalid = []
    if not text:
        return [], []
    if text.startswith('<'):
        root = ET.fromstring(text.encode(), forbid_dtd=True)
        if localname(root.tag) != 'opml':
            raise ValueError('Importe un fichier OPML, pas le XML d’un article')

        def walk(node, folders):
            for ch in node:
                attrs = {k.lower(): v for k, v in ch.attrib.items()}
                title = attrs.get('title') or attrs.get('text', '')
                url = attrs.get('xmlurl')
                if url:
                    raw.append({'url': url, 'title': title, 'folder': ' / '.join(folders)})
                walk(ch, folders + [title] if localname(ch.tag) == 'outline' and not url and title else folders)
        walk(root, [])
    elif text.startswith('['):
        for entry in json.loads(text):
            raw.append(entry if isinstance(entry, dict) else {'url': str(entry)})
    else:
        for line in text.splitlines():
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            found = re.search(r'https?://[^\s<>"\[\]]+', line)
            if found:
                raw.append({'url': found.group(0)})
            else:
                invalid.append(line[:80])
    result, seen = [], set()
    for entry in raw:
        try:
            url = canonical_url(entry.get('url', ''))
            network.validate_url(url)
            if url in seen:
                continue
            seen.add(url)
            folder = str(entry.get('folder', ''))[:200]
            name = clean_html(str(entry.get('title') or urlsplit(url).hostname))[:200]
            result.append({'url': url, 'title': name, 'folder': folder, 'category': category_for(folder + ' ' + name)})
        except (ValueError, TypeError):
            invalid.append(str(entry.get('url', ''))[:100])
    return result, invalid


def discover_feed_urls(body: bytes, page_url: str) -> list[str]:
    """Discover RSS/Atom/JSON feed links from an HTML response."""
    try:
        html = body.decode('utf-8', 'replace')
    except Exception:
        return []
    soup = BeautifulSoup(html, 'html.parser')
    found = []
    accepted = {'application/rss+xml', 'application/atom+xml', 'application/feed+json', 'application/json'}
    for link in soup.find_all('link', href=True):
        rel = {str(x).lower() for x in (link.get('rel') or [])}
        typ = str(link.get('type') or '').lower().split(';')[0]
        if 'alternate' in rel and (typ in accepted or 'rss' in typ or 'atom' in typ):
            try:
                candidate = canonical_url(urljoin(page_url, link['href']))
                network.validate_url(candidate)
                if candidate not in found:
                    found.append(candidate)
            except Exception:
                pass
    return found[:8]


def fallback_feed_urls(url: str) -> list[str]:
    p = urlsplit(url)
    origin = f'{p.scheme}://{p.netloc}'
    path = p.path.rstrip('/')
    guesses = []
    # WordPress/category/tag pages frequently expose /feed/ even when an old
    # feed URL has moved. Try the specific path before falling back to the site.
    if path and not path.endswith(('/feed', '/rss', '.xml', '.rss', '.atom')):
        guesses += [origin + path + '/feed/', origin + path + '/rss/']
    guesses += [origin + '/feed/', origin + '/rss', origin + '/rss.xml', origin + '/feed', origin + '/atom.xml']
    out = []
    for candidate in guesses:
        try:
            candidate = canonical_url(candidate)
            if candidate != canonical_url(url) and candidate not in out:
                out.append(candidate)
        except Exception:
            pass
    return out


async def _fetch_feed_candidate(url: str, headers: dict, *, retry_browser: bool = True):
    last = None
    for attempt in range(3):
        try:
            return await network.fetch(url, headers=headers, timeout=25)
        except ValueError as exc:
            last = exc
            transient = any(code in str(exc) for code in ['HTTP 520', 'HTTP 521', 'HTTP 522', 'HTTP 523', 'HTTP 524', 'HTTP 429', 'HTTP 500', 'HTTP 502', 'HTTP 503', 'HTTP 504'])
            if transient and attempt < 2:
                await asyncio.sleep(1.5 * (attempt + 1))
                continue
            if retry_browser and any(code in str(exc) for code in ['HTTP 401', 'HTTP 403']):
                browser_headers = {**headers, **BROWSER_HEADERS}
                return await network.fetch(url, headers=browser_headers, timeout=25)
            raise
    raise last or ValueError('Impossible de récupérer le flux')


async def fetch_feed(feed: dict) -> tuple[list[dict], dict]:
    headers = {}
    if feed.get('etag'):
        headers['If-None-Match'] = feed['etag']
    if feed.get('modified'):
        headers['If-Modified-Since'] = feed['modified']
    primary = feed.get('resolved_url') or feed['url']
    attempted = []
    queue = [primary]
    if primary != feed['url']:
        queue.append(feed['url'])
    last_error = None
    while queue and len(attempted) < 10:
        candidate = queue.pop(0)
        if candidate in attempted:
            continue
        attempted.append(candidate)
        try:
            # Validators only belong to the previously successful resolved URL.
            h = headers if candidate == primary else {}
            response = await _fetch_feed_candidate(candidate, h)
            if response.status == 304:
                return [], {'unchanged': True, 'resolved_url': candidate}
            try:
                title, articles = parse_feed(response.body, response.url)
                if articles or title:
                    return articles, {
                        'title': title or feed['title'], 'etag': response.headers.get('etag'),
                        'modified': response.headers.get('last-modified'), 'unchanged': False,
                        'resolved_url': response.url,
                        'recovered': response.url != feed['url'],
                    }
                raise ValueError('Flux vide')
            except Exception as parse_exc:
                last_error = parse_exc
                # A surprising number of exported "RSS URLs" are actually
                # category pages. Autodiscover their declared feed safely.
                for discovered in discover_feed_urls(response.body, response.url):
                    if discovered not in attempted and discovered not in queue:
                        queue.insert(0, discovered)
                # If this is clearly HTML and discovery yielded nothing, try a
                # handful of conventional feed endpoints.
                ctype = (response.headers.get('content-type') or '').lower()
                looks_html = 'text/html' in ctype or response.body.lstrip().lower().startswith((b'<!doctype html', b'<html'))
                if looks_html:
                    for guess in fallback_feed_urls(response.url):
                        if guess not in attempted and guess not in queue:
                            queue.append(guess)
        except Exception as exc:
            last_error = exc
            # Old/blocked category feed: try conventional alternatives.
            for guess in fallback_feed_urls(candidate):
                if guess not in attempted and guess not in queue:
                    queue.append(guess)
    if last_error:
        raise last_error
    raise ValueError('Aucun flux RSS/Atom exploitable trouvé')


async def readable_article_data(url: str) -> dict | None:
    """Fetch a public article for in-app reading without cookies or paywall bypass."""
    p = urlsplit(url)
    robots_url = f'{p.scheme}://{p.netloc}/robots.txt'
    allowed = False
    try:
        r = await network.fetch(robots_url, max_bytes=350_000, timeout=10)
        robot = RobotFileParser()
        robot.parse(r.body.decode('utf-8', 'replace').splitlines())
        allowed = robot.can_fetch(network.USER_AGENT, url)
    except ValueError as exc:
        # A missing robots.txt conventionally means no published restrictions.
        if 'HTTP 404' in str(exc):
            allowed = True
    except Exception:
        allowed = False
    if not allowed:
        return None
    try:
        r = await network.fetch(url, max_bytes=3_500_000, timeout=18, headers=BROWSER_HEADERS)
    except Exception:
        # Some publishers reject browser UA while accepting the reader UA.
        r = await network.fetch(url, max_bytes=3_500_000, timeout=18)
    html = r.body.decode('utf-8', 'replace')
    if re.search(r'"isAccessibleForFree"\s*:\s*(false|"false")', html, re.I):
        return None
    soup = BeautifulSoup(html, 'html.parser')
    image_url = image_from_html(html, r.url)

    # Prefer a documented article body from JSON-LD when available.
    jsonld_body = ''
    for script in soup.find_all('script', type=re.compile('ld\\+json', re.I)):
        raw = script.string or script.get_text('', strip=True)
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except Exception:
            continue
        stack = data if isinstance(data, list) else [data]
        for node in stack:
            if isinstance(node, dict) and isinstance(node.get('@graph'), list):
                stack.extend(node['@graph'])
            if isinstance(node, dict) and isinstance(node.get('articleBody'), str) and len(node['articleBody']) > len(jsonld_body):
                jsonld_body = clean_html(node['articleBody'])
    if len(jsonld_body) >= 500:
        return {'content': jsonld_body[:40000], 'image_url': image_url, 'origin': 'article_public'}

    area = soup.find('article') or soup.find('main')
    if area is None:
        # Conservative fallback for sites without semantic article markup.
        candidates = soup.find_all(['div', 'section'])
        area = max(candidates, key=lambda n: len(n.get_text(' ', strip=True)), default=None)
    if area is None:
        return {'content': '', 'image_url': image_url, 'origin': 'article_public'} if image_url else None
    for tag in area(['script', 'style', 'nav', 'footer', 'header', 'aside', 'form', 'button', 'svg']):
        tag.decompose()
    paras = [n.get_text(' ', strip=True) for n in area.find_all(['p', 'h2', 'h3', 'li'])]
    # Suppress obvious UI/boilerplate lines and repeated snippets.
    seen, cleaned = set(), []
    for paragraph in paras:
        paragraph = re.sub(r'\s+', ' ', paragraph).strip()
        norm = paragraph.lower()
        if len(paragraph) < 35 or norm in seen:
            continue
        if any(x in norm for x in ['accepter les cookies', 'politique de confidentialité', 's’abonner à la newsletter', 'abonnez-vous à la newsletter']):
            continue
        seen.add(norm)
        cleaned.append(paragraph)
    text = '\n\n'.join(cleaned)
    return {'content': text[:40000] if len(text) > 450 else '', 'image_url': image_url, 'origin': 'article_public'}


async def readable_article(url: str) -> str | None:
    data = await readable_article_data(url)
    return data.get('content') if data else None
