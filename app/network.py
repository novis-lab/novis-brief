"""Bounded, redirect-aware public HTTP fetches with DNS pinning.

RSS content is untrusted. Local/private addresses are not feed targets. TLS SNI
keeps the original hostname while the TCP connection uses the validated IP.
"""
from __future__ import annotations
import asyncio
import ipaddress
import json
import socket
from dataclasses import dataclass
from urllib.parse import urlsplit, urljoin
import httpx

USER_AGENT = 'NovisBrief/1.0 (personal RSS reader)'

@dataclass
class Fetched:
    status: int
    body: bytes
    headers: dict[str,str]
    url: str

    def json(self): return json.loads(self.body)


def validate_url(url: str, allow_local: bool = False):
    p = urlsplit(url)
    if p.scheme not in {'http','https'} or not p.hostname or p.username or p.password:
        raise ValueError('Adresse réseau refusée')
    if p.port not in {None,80,443} and not allow_local:
        raise ValueError('Seuls les ports HTTP 80 et HTTPS 443 sont autorisés pour les sources')
    host = p.hostname.lower().rstrip('.')
    if not allow_local and (host in {'localhost','metadata.google.internal'} or host.endswith(('.local','.localhost','.internal'))):
        raise ValueError('Les adresses locales ou privées ne sont pas des sources autorisées')
    try:
        ip = ipaddress.ip_address(host)
    except ValueError: ip = None
    if ip is not None and not allow_local and not ip.is_global:
        raise ValueError('Adresse IP privée ou réservée refusée')
    return p


async def resolve_public(host: str, port: int, allow_local: bool = False) -> str:
    infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    addresses = list(dict.fromkeys(item[4][0] for item in infos))
    if not addresses: raise ValueError('Résolution DNS vide')
    if not allow_local and any(not ipaddress.ip_address(ip).is_global for ip in addresses):
        raise ValueError('La source résout vers un réseau privé ou réservé')
    # Prefer IPv4 where both are advertised (common in local development).
    return next((ip for ip in addresses if ':' not in ip), addresses[0])


async def fetch(url: str, *, headers: dict | None = None, max_bytes: int = 5_000_000,
                method: str = 'GET', payload: dict | None = None,
                allow_local: bool = False, timeout: float = 25) -> Fetched:
    current = url
    for redirect in range(6):
        parsed = validate_url(current, allow_local)
        port = parsed.port or (443 if parsed.scheme == 'https' else 80)
        address = await resolve_public(parsed.hostname, port, allow_local)
        pinned = httpx.URL(current).copy_with(host=address)
        outgoing = {'User-Agent':USER_AGENT, 'Accept':'application/rss+xml, application/atom+xml, application/json, text/xml, */*',
                    **(headers or {}), 'Host':parsed.netloc}
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=False, trust_env=False) as client:
            async with client.stream(method, pinned, headers=outgoing, json=payload,
                extensions={'sni_hostname':parsed.hostname}) as response:
                if response.status_code in {301,302,303,307,308}:
                    if method != 'GET': raise ValueError('Redirection du fournisseur IA refusée')
                    location = response.headers.get('location')
                    if not location: raise ValueError('Redirection sans destination')
                    current = urljoin(current, location)
                    # Never forward credentials or validators to a different host.
                    if urlsplit(current).netloc != parsed.netloc:
                        headers = {k:v for k,v in (headers or {}).items() if k.lower() not in {'authorization','cookie','if-none-match','if-modified-since'}}
                    continue
                if response.status_code >= 400:
                    # Do not leak URL query tokens or credential-bearing provider responses.
                    raise ValueError(f'HTTP {response.status_code} — {parsed.hostname}')
                chunks = bytearray()
                async for chunk in response.aiter_bytes():
                    chunks.extend(chunk)
                    if len(chunks) > max_bytes: raise ValueError('Réponse trop volumineuse')
                return Fetched(response.status_code, bytes(chunks), dict(response.headers), current)
    raise ValueError('Trop de redirections')


async def post_json(url: str, payload: dict, key: str, *, allow_local: bool = False, timeout: float = 90):
    headers = {'Content-Type':'application/json'}
    if key: headers['Authorization'] = 'Bearer ' + key
    for attempt in range(3):
        try:
            response = await fetch(url, headers=headers, method='POST', payload=payload,
                                   allow_local=allow_local, max_bytes=4_000_000, timeout=timeout)
            return response.json()
        except ValueError as exc:
            if attempt == 2 or not any(code in str(exc) for code in ['429','500','502','503','504','529']): raise
            await asyncio.sleep(2 ** attempt)
