from __future__ import annotations
import asyncio
import json
import math
import re
import time
import uuid
from datetime import datetime, timedelta
from difflib import SequenceMatcher
from pathlib import Path
from zoneinfo import ZoneInfo
from .db import Database
from .config import read_settings, secret
from . import feeds, providers
from .text import sid, normalize, tokens, similarity, topic_matches, CATEGORIES

SLOTS = {'morning': 'Matin', 'noon': 'Midi', 'evening': 'Soir'}


def revision(articles: list[dict]) -> str:
    return sid('|'.join(sorted(a['id'] + ':' + a['content_hash'] for a in articles)))


def _compact_title(value: str) -> str:
    value = normalize(value)
    value = re.sub(r'\s*[|•]\s*[^|•]{1,45}$', '', value)
    value = re.sub(r'\s+-\s+[^-]{1,32}$', '', value)
    return re.sub(r'\s+', ' ', value).strip()


def event_match_score(a: str, b: str) -> float:
    """Deterministic near-duplicate score used before/around Jev.

    It intentionally requires several shared informative tokens so two stories
    about the same company/person are not merged merely because they share a
    named entity.
    """
    na, nb = _compact_title(a), _compact_title(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    ta, tb = tokens(na), tokens(nb)
    if not ta or not tb:
        return 0.0
    inter = ta & tb
    if len(inter) < 2:
        return 0.0
    nums_a = set(re.findall(r'\d+(?:[.,]\d+)?', na))
    nums_b = set(re.findall(r'\d+(?:[.,]\d+)?', nb))
    # Distinct explicit model numbers, prices, scores or dates often indicate a
    # different event. Do not merge them just because the actor is identical.
    if nums_a and nums_b and nums_a != nums_b and not (nums_a <= nums_b or nums_b <= nums_a):
        return 0.0
    opposite = [('hausse', 'baisse'), ('accepte', 'rejette'), ('ouvre', 'ferme'), ('gagne', 'perd'), ('accord', 'rupture')]
    if any((x in na and y in nb) or (y in na and x in nb) for x, y in opposite):
        return 0.0
    jaccard = len(inter) / max(1, len(ta | tb))
    containment = len(inter) / max(1, min(len(ta), len(tb)))
    seq = SequenceMatcher(None, na, nb).ratio()
    # Strong containment catches reordered headlines from wire rewrites while
    # still requiring at least three informative words for shorter titles.
    if len(inter) >= 3 and containment >= .72:
        return max(jaccard, .62 + (containment - .72) * .35, seq * .82)
    return max(jaccard, seq * .72, containment * .66)


def find_candidates(db: Database, article: dict, exclude_event_id: str | None = None) -> list[dict]:
    rows = db.all('SELECT * FROM events WHERE last_change>? ORDER BY last_change DESC LIMIT 3000', (time.time() - 86400 * 7,))
    out = []
    for row in rows:
        if exclude_event_id and row['id'] == exclude_event_id:
            continue
        row['_similarity'] = event_match_score(article['title'], row['title'])
        if row['_similarity'] >= .08 or len(tokens(article['title']) & tokens(row['title'])) >= 2:
            out.append(row)
    return sorted(out, key=lambda x: x['_similarity'], reverse=True)[:12]


def local_event_match(article: dict, candidates: list[dict]) -> str | None:
    for c in candidates:
        score = c.get('_similarity') if c.get('_similarity') is not None else event_match_score(article['title'], c['title'])
        shared = len(tokens(article['title']) & tokens(c['title']))
        if score >= .60 and shared >= 3:
            return c['id']
        if score >= .76 and shared >= 2:
            return c['id']
    return None


def refresh_event(db: Database, event_id: str) -> None:
    rows = db.all('SELECT title,category,published_at FROM articles WHERE event_id=? ORDER BY published_at DESC', (event_id,))
    if not rows:
        db.execute('DELETE FROM events WHERE id=?', (event_id,))
        return
    counts = {}
    for row in rows:
        counts[row['category']] = counts.get(row['category'], 0) + 1
    category = max(counts, key=counts.get)
    # The newest headline is generally the clearest description of an evolving
    # event and avoids keeping an obsolete first-ingested title forever.
    db.execute('UPDATE events SET title=?,category=?,last_change=? WHERE id=?',
               (rows[0]['title'], category, time.time(), event_id))


def move_article_event(db: Database, article_id: str, old_event: str | None, new_event: str | None) -> bool:
    if not new_event or new_event == old_event or not db.one('SELECT id FROM events WHERE id=?', (new_event,)):
        return False
    db.execute('UPDATE articles SET event_id=? WHERE id=?', (new_event, article_id))
    refresh_event(db, new_event)
    if old_event:
        refresh_event(db, old_event)
    return True


def snapshot_event(db: Database, event_id: str, start: float = 0, end: float | None = None) -> dict | None:
    end = end or time.time()
    event = db.one('SELECT * FROM events WHERE id=?', (event_id,))
    if not event:
        return None
    articles = db.all('SELECT * FROM articles WHERE event_id=? AND published_at<=? ORDER BY published_at DESC', (event_id, end + 300))
    if not articles:
        return None
    rev = revision(articles)
    read = db.one('SELECT * FROM event_reads WHERE event_id=?', (event_id,))
    domains = {a['domain'] for a in articles}
    event.update({
        'articles': articles, 'revision': rev, 'source_count': len(domains), 'article_count': len(articles),
        'new_article_count': sum(a['published_at'] > start for a in articles),
        'read': bool(read and read['revision'] == rev), 'followed': bool(event['followed']),
        'is_update': event['created_at'] <= start,
        'published_at': max(a['published_at'] for a in articles),
    })
    analyses = [json.loads(a['analysis']) for a in articles]
    modes = [a.get('provider', 'local') for a in analyses]
    event['analysis_mode'] = 'jev' if modes and all(x == 'jev' for x in modes) else 'mixed' if 'jev' in modes else 'local'
    kinds = [a['kind'] for a in articles]
    event['kind'] = 'promotion' if all(k == 'promotion' for k in kinds) else 'opinion' if all(k == 'opinion' for k in kinds) else 'analyse' if all(k in {'analyse', 'opinion'} for k in kinds) else 'fait'
    event['has_excerpt_only'] = all(a['content_origin'] == 'rss_excerpt' for a in articles)
    event['priority'] = max((float(a.get('brief_priority')) for a in analyses if a.get('brief_priority') is not None), default=.45)
    event['interest'] = max((float(a.get('interest')) for a in analyses if a.get('interest') is not None), default=0)
    event['new_fact'] = max((float(a.get('new_fact')) for a in analyses if a.get('new_fact') is not None), default=.5)
    event['image_url'] = next((a.get('image_url') for a in articles if a.get('image_url')), '')
    return event


def slot_window(settings, slot: str, now: float) -> tuple[str, float, float]:
    """Return the stable publication window for morning/noon/evening.

    Regenerating an older slot later in the day no longer starts after whichever
    edition happened to be generated last. This fixes the 'morning only has the
    three articles collected after noon' failure mode.
    """
    tz = ZoneInfo(settings.timezone)
    local_now = datetime.fromtimestamp(now, tz)
    day = local_now.date()

    def at(date, hhmm):
        h, m = map(int, hhmm.split(':'))
        return datetime(date.year, date.month, date.day, h, m, tzinfo=tz)

    if slot == 'morning':
        start_local = at(day - timedelta(days=1), settings.evening)
        scheduled_end = at(day, settings.morning)
    elif slot == 'noon':
        start_local = at(day, settings.morning)
        scheduled_end = at(day, settings.noon)
    else:
        start_local = at(day, settings.noon)
        scheduled_end = at(day, settings.evening)
    end_local = min(local_now, scheduled_end)
    # If a future slot is manually requested, return an empty but valid window.
    if end_local < start_local:
        end_local = start_local
    return day.isoformat(), start_local.timestamp(), end_local.timestamp()


class Engine:
    def __init__(self, db: Database, data_dir: Path, demo: bool = False):
        self.db = db
        self.data_dir = data_dir
        self.demo = demo

    async def sync(self, report=lambda *args: None) -> dict:
        if self.demo:
            report(100, 'Démonstration : aucune source externe contactée')
            return {'demo': True, 'new': 0, 'updated': 0, 'duplicates': 0, 'errors': []}
        settings = read_settings(self.db)
        active = self.db.all('SELECT * FROM feeds WHERE enabled=1 ORDER BY created_at')
        if not active:
            report(100, 'Ajoute tes flux RSS dans Sources pour commencer')
            return {'new': 0, 'updated': 0, 'duplicates': 0, 'errors': [], 'no_sources': True}
        semaphore = asyncio.Semaphore(5)
        completed = 0
        errors = []
        recovered_feeds = 0

        async def collect(feed):
            nonlocal completed, recovered_feeds
            async with semaphore:
                try:
                    items, meta = await feeds.fetch_feed(feed)
                    now = time.time()
                    resolved = meta.get('resolved_url') or feed.get('resolved_url') or ''
                    if meta.get('recovered') and resolved and resolved != feed['url']:
                        recovered_feeds += 1
                        self.db.log('rss', f'{feed["title"]} : flux réparé automatiquement via {resolved}')
                    if meta.get('unchanged'):
                        self.db.execute("UPDATE feeds SET last_checked=?,last_success=?,status='ok',error=NULL,resolved_url=? WHERE id=?",
                                        (now, now, resolved, feed['id']))
                    else:
                        self.db.execute("""UPDATE feeds SET title=?,last_checked=?,last_success=?,etag=?,modified=?,status='ok',
                                        error=NULL,item_count=?,resolved_url=? WHERE id=?""",
                                        (meta['title'], now, now, meta.get('etag'), meta.get('modified'), len(items), resolved, feed['id']))
                    return [(item, {**feed, 'title': meta.get('title', feed['title'])}) for item in items]
                except Exception as exc:
                    msg = f'{feed["title"]} : {type(exc).__name__} — {str(exc)[:180]}'
                    errors.append(msg)
                    self.db.execute("UPDATE feeds SET last_checked=?,status='error',error=? WHERE id=?", (time.time(), msg, feed['id']))
                    self.db.log('rss', msg, 'warning')
                    return []
                finally:
                    completed += 1
                    report(round(completed / max(1, len(active)) * 40), f'Collecte · {completed}/{len(active)} sources')

        batches = await asyncio.gather(*(collect(f) for f in active))
        raw = [item for batch in batches for item in batch]
        pending = []
        duplicates = 0
        seen = set()
        now = time.time()
        old_limit = now - settings.initial_days * 86400
        for item, feed in raw:
            if item['url'] in seen:
                duplicates += 1
                continue
            seen.add(item['url'])
            existing = self.db.one('SELECT * FROM articles WHERE url=?', (item['url'],))
            if not existing and item['published_at'] < old_limit:
                continue
            content_hash = sid(item['title'] + '\n' + item['summary'] + '\n' + item['content'])
            if existing and existing['content_hash'] == content_hash:
                # Still fill an image discovered later without turning it into a
                # false editorial update.
                if item.get('image_url') and not existing.get('image_url'):
                    self.db.execute('UPDATE articles SET image_url=? WHERE id=?', (item['image_url'], existing['id']))
                duplicates += 1
                continue
            item.update({'id': sid(item['url']), 'content_hash': content_hash, 'category': feed['category']})
            pending.append((item, feed, existing))

        added = updated = jev_used = full_text_used = requalified = merged_events = 0
        jev_errors = 0
        key = secret('jev_key', self.data_dir)
        analysis_profile = sid(settings.jev_model + '|' + settings.interests + '|priority-v2')
        # Connecting Jev after an RSS import must also regroup the original
        # events. 1.0.x only re-labelled them, leaving one event per source.
        if key and settings.jev_enabled and settings.jev_budget:
            queued = {item['id'] for item, _, _ in pending}
            recent = self.db.all('''SELECT a.*,f.title AS feed_title,f.category AS feed_category
                 FROM articles a JOIN feeds f ON f.id=a.feed_id
                 WHERE f.enabled=1 AND a.published_at>=? ORDER BY a.published_at DESC''', (old_limit,))
            room = max(0, settings.jev_budget - len(pending))
            for article in recent:
                if room <= 0:
                    break
                prior = json.loads(article['analysis'])
                if article['id'] in queued or (prior.get('provider') == 'jev' and prior.get('profile') == analysis_profile):
                    continue
                item = {**article, '_reanalyse_only': True}
                feed = {'id': article['feed_id'], 'title': article['feed_title'], 'category': article['feed_category']}
                pending.append((item, feed, article))
                queued.add(article['id'])
                room -= 1

        for offset in range(0, len(pending), 4):
            chunk = pending[offset:offset + 4]

            async def analyse(entry, position):
                item, feed, existing = entry
                own_event = existing.get('event_id') if existing else None
                candidates = find_candidates(self.db, item, exclude_event_id=own_event if item.get('_reanalyse_only') else None)
                use_key = key if position < settings.jev_budget and jev_errors < 3 else ''
                try:
                    analysis = await providers.classify(item, candidates, settings, use_key)
                    return analysis, candidates, None
                except Exception as exc:
                    return providers.local_analysis(item, feed['category']), candidates, f'Jev : {type(exc).__name__} — {str(exc)[:160]}'

            results = await asyncio.gather(*(analyse(e, offset + i) for i, e in enumerate(chunk)))
            for (item, feed, existing), (analysis, candidates, error) in zip(chunk, results):
                if error:
                    jev_errors += 1
                    if error not in errors:
                        errors.append(error)
                        self.db.log('jev', error, 'warning')
                if analysis['provider'] == 'jev':
                    jev_used += 1
                    analysis['profile'] = analysis_profile
                # Recompute candidates serially after earlier items in this batch
                # have been committed. Otherwise two duplicate headlines fetched
                # in the same four-item batch can both see an empty event list and
                # incorrectly create two events.
                own_event = existing.get('event_id') if existing else None
                fresh_candidates = find_candidates(self.db, item, exclude_event_id=own_event if item.get('_reanalyse_only') else None)
                jev_target = analysis.get('event_id')
                if jev_target and not self.db.one('SELECT id FROM events WHERE id=?',(jev_target,)):
                    jev_target = None
                local_target = local_event_match(item, fresh_candidates)
                target_event = jev_target or local_target

                if item.get('_reanalyse_only'):
                    self.db.execute('UPDATE articles SET category=?,kind=?,analysis=? WHERE id=?',
                                    (analysis['category'], analysis['kind'], json.dumps(analysis, ensure_ascii=False), existing['id']))
                    if move_article_event(self.db, existing['id'], existing.get('event_id'), target_event):
                        merged_events += 1
                    else:
                        refresh_event(self.db, existing['event_id'])
                    requalified += 1
                    continue

                # Enrichment is optional and bounded; the RSS always remains available.
                content = item['content']
                origin = item['content_origin']
                image_url = item.get('image_url', '')
                if settings.fetch_full_text and full_text_used < 30 and (len(content) < 600 or not image_url):
                    full_text_used += 1
                    try:
                        enriched = await feeds.readable_article_data(item['url'])
                        if enriched:
                            if enriched.get('content'):
                                content = enriched['content']
                                origin = enriched.get('origin', 'article_public')
                            image_url = image_url or enriched.get('image_url', '')
                    except Exception:
                        pass
                if existing and existing.get('content_origin') == 'article_public' and origin != 'article_public':
                    content = existing['content']
                    origin = existing['content_origin']
                if existing and existing.get('image_url') and not image_url:
                    image_url = existing['image_url']

                eid = existing['event_id'] if existing else None
                if not eid:
                    eid = target_event
                stamp = time.time()
                if not eid:
                    eid = uuid.uuid4().hex[:20]
                    self.db.execute('INSERT INTO events(id,title,category,created_at,last_change) VALUES(?,?,?,?,?)',
                                    (eid, item['title'], analysis['category'], stamp, stamp))
                domain = __import__('urllib.parse', fromlist=['urlsplit']).urlsplit(item['url']).hostname or ''
                if domain.startswith('www.'):
                    domain = domain[4:]
                if existing:
                    old_event = existing.get('event_id')
                    self.db.execute('''UPDATE articles SET title=?,summary=?,content=?,content_origin=?,image_url=?,published_at=?,
                        changed_at=?,content_hash=?,event_id=?,category=?,kind=?,analysis=? WHERE id=?''',
                                    (item['title'], item['summary'], content, origin, image_url, item['published_at'], stamp,
                                     item['content_hash'], eid, analysis['category'], analysis['kind'],
                                     json.dumps(analysis, ensure_ascii=False), existing['id']))
                    updated += 1
                    if old_event != eid:
                        merged_events += 1
                        if old_event:
                            refresh_event(self.db, old_event)
                else:
                    self.db.execute('''INSERT INTO articles(id,feed_id,url,title,summary,content,content_origin,publisher,
                      domain,published_at,date_inferred,image_url,ingested_at,changed_at,content_hash,event_id,category,kind,analysis)
                      VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                                    (item['id'], feed['id'], item['url'], item['title'], item['summary'], content, origin,
                                     feed['title'], domain, item['published_at'], int(item['date_inferred']), image_url,
                                     stamp, stamp, item['content_hash'], eid, analysis['category'], analysis['kind'],
                                     json.dumps(analysis, ensure_ascii=False)))
                    added += 1
                refresh_event(self.db, eid)
            report(40 + round(min(offset + len(chunk), len(pending)) / max(1, len(pending)) * 58),
                   f'Tri, dédoublonnage et regroupement · {min(offset + len(chunk), len(pending))}/{len(pending)} articles')

        self.db.setting('last_sync', time.time())
        statuses = self.db.all('SELECT status FROM feeds WHERE enabled=1')
        result = {
            'new': added, 'updated': updated, 'duplicates': duplicates, 'jev_analyzed': jev_used, 'errors': errors,
            'feeds_total': len(active), 'feeds_ok': len(active) - sum(f['status'] == 'error' for f in statuses),
            'local_analyzed': len(pending) - jev_used, 'requalified': requalified,
            'merged_events': merged_events, 'recovered_feeds': recovered_feeds,
        }
        self.db.setting('last_sync_result', result)
        self.db.log('sync', f'{added} nouveaux articles, {updated} mis à jour, {duplicates} inchangés. '
                            f'Jev : {jev_used}. Regroupements corrigés : {merged_events}.')
        report(100, f'{added} nouveaux articles · {merged_events} regroupements corrigés')
        return result

    async def build(self, slot: str, report=lambda *args: None, *, now: float | None = None) -> dict:
        if slot not in SLOTS:
            raise ValueError('Édition inconnue')
        now = now or time.time()
        settings = read_settings(self.db)
        day, start, cutoff = slot_window(settings, slot, now)
        previous_same = self.db.one('SELECT * FROM editions WHERE day=? AND slot=? ORDER BY version DESC LIMIT 1', (day, slot))

        # Publication time defines the edition. A five-minute grace catches feeds
        # with missing dates that were fetched exactly at the scheduled cutoff.
        rows = self.db.all('''SELECT DISTINCT event_id FROM articles
                              WHERE event_id IS NOT NULL AND (
                                (published_at>? AND published_at<=?) OR
                                (date_inferred=1 AND ingested_at>? AND ingested_at<=?)
                              )''', (start, cutoff, start, cutoff + 300))
        considered = [e for row in rows if (e := snapshot_event(self.db, row['event_id'], start, cutoff))]

        # Jev priority is an editorial tri based on novelty/impact/development,
        # not a political recommendation. Followed and explicit-interest stories
        # stay visible at the top. Promotions are kept in the library, not in the
        # daily brief unless explicitly followed.
        def rank(e):
            return (1 if e['followed'] else 0, e.get('interest', 0), e.get('priority', .45), e.get('new_fact', .5), e['published_at'])

        eligible = [e for e in considered if e['kind'] != 'promotion' or e['followed']]
        eligible.sort(key=rank, reverse=True)
        # Round-robin categories after ranking prevents a prolific tech/finance
        # feed from swallowing the entire brief while preserving top stories.
        grouped = {}
        for event in eligible:
            grouped.setdefault(event['category'], []).append(event)
        category_order = sorted(grouped, key=lambda c: rank(grouped[c][0]), reverse=True)
        ordered = []
        while any(grouped.values()):
            for cat in category_order:
                if grouped[cat]:
                    ordered.append(grouped[cat].pop(0))
        events = ordered[:settings.brief_event_limit]
        omitted = max(0, len(considered) - len(events))

        key = '' if self.demo else secret('llm_key', self.data_dir)
        can_write = providers.llm_available(settings, key) and not self.demo
        warnings = []
        todo = []
        count_generative = 0
        for event in events:
            cache_key = sid(event['id'] + event['revision'] + settings.llm_base_url + settings.llm_model + providers.PROMPT_VERSION)
            event['_cache_key'] = cache_key
            cache = self.db.one('SELECT value FROM summary_cache WHERE cache_key=?', (cache_key,)) if can_write else None
            if cache:
                event['summary'] = json.loads(cache['value'])
                count_generative += 1
            else:
                event['summary'] = providers.extractive_summary(event)
                if can_write and len(todo) < settings.llm_event_budget:
                    todo.append(event)

        failures = 0
        for offset in range(0, len(todo), 4):
            batch = todo[offset:offset + 4]
            report(8 + round(offset / max(1, len(todo)) * 75), f'Rédaction sourcée · {offset}/{len(todo)} événements')
            if failures >= 3:
                break
            try:
                summaries = await providers.summarize_batch(batch, settings, key)
                for event in batch:
                    summary = summaries.get(event['id'])
                    if summary:
                        event['summary'] = summary
                        count_generative += 1
                        self.db.execute('INSERT OR REPLACE INTO summary_cache VALUES(?,?,?)',
                                        (event['_cache_key'], json.dumps(summary, ensure_ascii=False), time.time()))
                    else:
                        warnings.append('Une réponse IA incomplète a été remplacée par les extraits sourcés correspondants.')
            except Exception as exc:
                failures += 1
                msg = f'Rédaction : {type(exc).__name__} — {str(exc)[:180]}'
                self.db.log('llm', msg, 'warning')
                warnings.append(msg)

        narrative = []
        report(88, 'Assemblage de l’édition et de ses références')
        if can_write and count_generative and failures < 3 and events:
            try:
                narrative = await providers.overview(events, settings, key)
            except Exception as exc:
                warnings.append('La vue d’ensemble transversale n’a pas pu être rédigée ; les synthèses des événements sont conservées.')
                self.db.log('overview', str(exc)[:200], 'warning')
        if not can_write and events:
            warnings.append('Mode sans rédaction IA : les textes affichés sont des extraits des sources. Configure le modèle de rédaction puis régénère cette édition.')
        if can_write and count_generative < len(events):
            missing = len(events) - count_generative
            warnings.append(f'{missing} événement(s) restent en mode extraits. Régénère l’édition après vérification du modèle ou augmente la limite de synthèses.')
        if omitted:
            warnings.append(f'{omitted} événement(s) moins prioritaires ont été laissés dans la Bibliothèque par le tri Jev pour garder un brief lisible.')
        source_errors = self.db.all("SELECT title,error FROM feeds WHERE enabled=1 AND status='error'")
        if source_errors:
            warnings.append(f'{len(source_errors)} source(s) en erreur : la couverture de cette édition est partielle.')

        all_articles = [a for e in events for a in e['articles']]
        jev_count = sum(json.loads(a['analysis']).get('provider') == 'jev' for a in all_articles)
        for event in events:
            event.pop('_cache_key', None)
            event['featured'] = event in events[:3]
            event['sources'] = [{
                'id': a['id'], 'title': a['title'], 'url': a['url'], 'publisher': a['publisher'],
                'domain': a['domain'], 'published_at': a['published_at'], 'content_origin': a['content_origin'],
                'date_inferred': bool(a['date_inferred']), 'kind': a['kind'], 'image_url': a.get('image_url', ''),
                'summary': (a.get('summary') or '')[:900],
            } for a in event['articles']]
            del event['articles']

        words = sum(len(p['text'].split()) for e in events for p in e['summary']['paragraphs'])
        words += sum(len(p['text'].split()) for p in narrative)
        recap = []
        if slot == 'evening':
            for row in self.db.all('SELECT payload FROM editions WHERE day=? AND slot!=? ORDER BY cutoff_end DESC', (day, 'evening')):
                for event in json.loads(row['payload']).get('events', []):
                    if event['id'] not in {e['id'] for e in events + recap}:
                        recap.append(event)
                        if len(recap) >= 5:
                            break
                if len(recap) >= 5:
                    break
        payload = {
            'day': day, 'slot': slot, 'slot_label': SLOTS[slot], 'cutoff_start': start, 'cutoff_end': cutoff,
            'created_at': time.time(), 'events': events, 'overview': narrative, 'recap': recap,
            'mode': 'generative' if count_generative == len(events) and events else 'mixed' if count_generative else 'extractive',
            'stats': {
                'articles': len(all_articles), 'events': len(events), 'events_considered': len(considered), 'events_omitted': omitted,
                'publishers': len({a['domain'] for a in all_articles}),
                'grouped_articles': len(all_articles) - len(events),
                'reading_minutes': max(1, math.ceil(words / 210)) if events else 0,
                'jev_articles': jev_count, 'generative_events': count_generative,
                'excerpt_only_events': sum(e['has_excerpt_only'] for e in events), 'source_errors': len(source_errors),
            },
            'warnings': list(dict.fromkeys(warnings)), 'demo': self.demo,
        }
        eid = uuid.uuid4().hex
        version = (previous_same['version'] + 1) if previous_same else 1
        payload['id'] = eid
        payload['version'] = version
        self.db.execute('INSERT INTO editions(id,day,slot,version,cutoff_start,cutoff_end,created_at,payload) VALUES(?,?,?,?,?,?,?,?)',
                        (eid, day, slot, version, start, cutoff, time.time(), json.dumps(payload, ensure_ascii=False)))
        self.db.log('edition', f'{SLOTS[slot]} : {len(events)}/{len(considered)} événements retenus, '
                               f'{count_generative} synthèses génératives, version {version}.')
        report(100, f'Édition {SLOTS[slot].lower()} prête · {len(events)} événements retenus')
        return payload


def edition_view(db: Database, row: dict) -> dict:
    payload = json.loads(row['payload'])
    for event in payload.get('events', []):
        state = db.one('SELECT followed FROM events WHERE id=?', (event['id'],))
        read = db.one('SELECT revision FROM event_reads WHERE event_id=?', (event['id'],))
        event['followed'] = bool(state and state['followed'])
        event['read'] = bool(read and read['revision'] == event['revision'])
    payload['read_at'] = row.get('read_at')
    return payload


def due_slot(settings, now: datetime | None = None) -> tuple[str, str]:
    now = now or datetime.now(ZoneInfo(settings.timezone))
    local = now.astimezone(ZoneInfo(settings.timezone))
    times = [('morning', settings.morning), ('noon', settings.noon), ('evening', settings.evening)]
    eligible = [slot for slot, clock in times if clock <= local.strftime('%H:%M')]
    if eligible:
        return local.date().isoformat(), eligible[-1]
    return (local.date() - timedelta(days=1)).isoformat(), 'evening'


def markdown_brief(payload: dict) -> str:
    lines = [f'# Novis Brief — {payload["slot_label"]} · {payload["day"]}',
             '', f'Mode : {payload["mode"]}. {payload["stats"]["events"]} événements.', '']
    if payload.get('demo'):
        lines += ['> DÉMONSTRATION : tous les événements sont fictifs.', '']
    for warning in payload.get('warnings', []):
        lines += [f'> {warning}']
    for p in payload.get('overview', []):
        lines += ['', p['text']]
    for event in payload.get('events', []):
        lines += ['', f'## {event["summary"]["title"] or event["title"]}', '']
        sources = {s['id']: s for s in event['sources']}
        for field in ['paragraphs', 'context']:
            for p in event['summary'].get(field, []):
                refs = ' '.join(f'[{sources[s]["publisher"]}]({sources[s]["url"]})' for s in p['source_ids'] if s in sources)
                lines += [p['text'] + ' ' + refs, '']
        for uncertainty in event['summary'].get('uncertainties', []):
            lines += ['> ' + uncertainty]
        lines += ['', '### Articles sources']
        lines += [f'- [{s["title"]}]({s["url"]}) — {s["publisher"]}' for s in event['sources']]
    return '\n'.join(lines) + '\n'
