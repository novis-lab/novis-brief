from __future__ import annotations
import hashlib
import re
import unicodedata
from bs4 import BeautifulSoup
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

CATEGORIES = {
 'general':'Général', 'france':'France', 'monde':'Monde', 'economie':'Économie',
 'tech':'Tech & IA', 'science':'Sciences & santé', 'planete':'Planète',
 'culture':'Culture', 'sport':'Sport', 'societe':'Société'
}
STOP = set("avec pour dans sur une les des aux que qui quoi son ses par pas plus ces cette cet tout tous comme fait faire depuis entre apres avant aussi leur leurs lors selon sous est sont ete etre the and from with that this for into over its has have new about will you your nous vous notre votre aujourd hui actualite news nouvelles nouveau nouvelle jour direct live sans mais annonce annonces".split())


def normalize(text: str) -> str:
    return ''.join(c for c in unicodedata.normalize('NFKD', text.lower()) if not unicodedata.combining(c))


def clean_html(value: str) -> str:
    soup = BeautifulSoup(value or '', 'html.parser')
    for node in soup(['script','style','iframe','form','noscript']): node.decompose()
    return re.sub(r'\s+', ' ', soup.get_text(' ', strip=True)).strip()


def tokens(value: str) -> set[str]:
    return {s for s in re.findall(r'[a-z0-9]+', normalize(value)) if len(s) > 2 and s not in STOP}


def similarity(a: str, b: str) -> float:
    x, y = tokens(a), tokens(b)
    if not x or not y: return 0
    return len(x & y) / max(1, len(x | y))


def canonical_url(value: str) -> str:
    p = urlsplit(value.strip())
    if p.scheme.lower() not in {'http','https'} or not p.hostname or p.username or p.password:
        raise ValueError('Adresse HTTP(S) attendue, sans identifiants dans l’URL')
    # Do not strip arbitrary query parameters: some identify the article.
    query = [(k,v) for k,v in parse_qsl(p.query, keep_blank_values=True)
             if not k.lower().startswith('utm_') and k.lower() not in {'fbclid','gclid','dclid','mc_cid','mc_eid','msclkid'}]
    host = p.hostname.encode('idna').decode().lower()
    if ':' in host: host = '[' + host + ']'
    if p.port and p.port != (443 if p.scheme == 'https' else 80): host += ':' + str(p.port)
    return urlunsplit((p.scheme.lower(), host, p.path or '/', urlencode(query), ''))


def sid(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:24]


def excerpt(value: str, chars: int = 360) -> str:
    value = clean_html(value)
    if len(value) <= chars: return value
    head = value[:chars]
    m = list(re.finditer(r'[.!?](?:\s|$)', head))
    if m and m[-1].start() > chars * .55: return head[:m[-1].end()].strip()
    return head.rsplit(' ', 1)[0].rstrip(' ,;:') + '…'


def category_for(text: str, hint: str = '') -> str:
    t = normalize(text + ' ' + hint)
    groups = {
      'tech':['intelligence artificielle','logiciel','informatique','cyber','openai','nvidia','apple','microsoft','python','smartphone','technolog','numerique'],
      'science':['science','chercheur','recherche','sante','medical','spatial','astronom','telescope','cancer','vaccin','biolog'],
      'planete':['climat','biodiversite','ecolog','renouvelable','carbone','foret','ocean','environnement'],
      'economie':['economie','entreprise','inflation','bourse','industrie','banque','emploi','commerce','budget'],
      'sport':['sport','football','rugby','tennis','cyclisme','olympique','championnat'],
      'culture':['culture','cinema','festival','musique','livre','musee','exposition','artiste'],
      'monde':['international','monde','diplomatie','ukraine','chine','americain','afrique','europe'],
      'france':['france','francais','assemblee','elysee','gouvernement','politique'],
      'societe':['societe','education','ecole','logement','transport','justice','quotidien']}
    scores = {key:sum(w in t for w in words) for key,words in groups.items()}
    best = max(scores, key=scores.get)
    return best if scores[best] else (hint if hint in CATEGORIES else 'general')


def topic_matches(keywords: list[str], text: str) -> bool:
    t = normalize(text)
    return any(re.search(r'(?<!\w)' + re.escape(normalize(k.strip())) + r'(?!\w)', t) for k in keywords if k.strip())
