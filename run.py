#!/usr/bin/env python3
"""Launch one private server process (scheduler and SQLite are single-instance)."""
import os
import sys
from pathlib import Path
from dotenv import load_dotenv
load_dotenv(Path(__file__).with_name('.env'))
if __name__=='__main__':
    if sys.version_info<(3,11): raise SystemExit('Python 3.11 ou plus récent est requis.')
    import uvicorn
    host=os.getenv('NOVIS_HOST','127.0.0.1')
    port=int(os.getenv('NOVIS_PORT','8877'))
    if host not in {'127.0.0.1','localhost','::1'} and len(os.getenv('NOVIS_ACCESS_TOKEN',''))<24:
        raise SystemExit('Pour une écoute réseau, définis NOVIS_ACCESS_TOKEN avec au moins 24 caractères et NOVIS_TRUSTED_HOSTS. Voir README.md.')
    print(f'\n  Novis Brief → http://localhost:{port}\n  Ctrl+C pour arrêter.\n')
    uvicorn.run('app.main:app',host=host,port=port,workers=1,log_level='info')
