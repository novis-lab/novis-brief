#!/usr/bin/env python3
"""One-command first run. Only the standard library is needed to start."""
from __future__ import annotations
import argparse
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
import urllib.request
import venv
import webbrowser

ROOT=Path(__file__).resolve().parent

def open_when_ready(port: int) -> None:
    for _ in range(60):
        try:
            with urllib.request.urlopen(f'http://127.0.0.1:{port}/api/health',timeout=1) as r:
                if r.status==200:
                    webbrowser.open(f'http://localhost:{port}');return
        except Exception:time.sleep(.5)

def main() -> int:
    parser=argparse.ArgumentParser(description='Installer et démarrer Novis Brief')
    parser.add_argument('--no-browser',action='store_true',help='Ne pas ouvrir le navigateur')
    parser.add_argument('--install-only',action='store_true',help='Installer les dépendances sans démarrer')
    args=parser.parse_args()
    if sys.version_info<(3,11):
        print('Novis Brief nécessite Python 3.11 ou plus récent.');return 1
    os.chdir(ROOT)
    env_dir=ROOT/'.venv'
    executable=env_dir/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
    try:
        if not executable.exists():
            print('Création de l’environnement Python privé…',flush=True)
            venv.EnvBuilder(with_pip=True).create(env_dir)
        requirement=ROOT/'requirements.txt'
        fingerprint=hashlib.sha256(requirement.read_bytes()).hexdigest()
        marker=env_dir/'.novis-requirements'
        if not marker.exists() or marker.read_text().strip()!=fingerprint:
            print('Installation des dépendances (connexion Internet nécessaire la première fois)…',flush=True)
            subprocess.run([str(executable),'-m','pip','install','--disable-pip-version-check','-r',str(requirement)],check=True)
            marker.write_text(fingerprint)
        if args.install_only:return 0
        port=os.getenv('NOVIS_PORT','8877')
        env_file=ROOT/'.env'
        if env_file.exists() and 'NOVIS_PORT' not in os.environ:
            for line in env_file.read_text().splitlines():
                if line.strip().startswith('NOVIS_PORT='):port=line.split('=',1)[1].strip().strip('"\'')
        if not args.no_browser:
            threading.Thread(target=open_when_ready,args=(int(port),),daemon=True).start()
        return subprocess.call([str(executable),'run.py'])
    except KeyboardInterrupt:
        print('\nArrêt demandé. Les données sont conservées dans data/.');return 0
    except (OSError,ValueError,subprocess.CalledProcessError) as exc:
        print(f'\nLe démarrage a été interrompu : {exc}')
        print('Vérifie Python, ta connexion Internet et les droits du dossier. Voir README.md.')
        return 1

if __name__=='__main__':raise SystemExit(main())
