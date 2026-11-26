"""Serve the local editor and stream uploads directly to disk."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import signal
import subprocess
import sys
from pathlib import Path
import re
import shutil
import socket
import tempfile
import threading
import time
from urllib.parse import unquote, urlsplit
from urllib.request import Request, ProxyHandler, build_opener
from uuid import uuid4
import webbrowser

from engine import PROFILES, ROOT

STATIC = ROOT/'static'
JOBS = {}
LOCK = threading.Lock()
WORKER = ThreadPoolExecutor(max_workers=1)
FOLDER_PICKER_LOCK = threading.Lock()
VALID_MEDIA = {'.mov', '.mp4', '.m4v', '.mkv'}


def save_state(job_id, **fields):
    with LOCK:
        JOBS[job_id].update(fields)


def summarize(model, result, language):
    target = 'French' if language == 'fr' else 'English'
    prompt = (f'Summarize these render statistics in one or two sentences in {target}. '
              'Do not infer correction effectiveness or invent numbers. Statistics: ' + json.dumps(result))
    request = Request('http://127.0.0.1:11434/api/generate',
                      json.dumps(dict(model=model, prompt=prompt, stream=False,
                                      options=dict(num_predict=160))).encode(),
                      {'Content-Type': 'application/json'})
    with build_opener(ProxyHandler({})).open(request, timeout=30) as response:
        return json.load(response)['response']


def summarize_job(job_id, model, result, language):
    try:
        save_state(job_id, note=summarize(model, result, language))
    except Exception:
        save_state(job_id, note='Ollama indisponible. Le rendu est prêt.')


def run_job(job_id, folder, source, destination, profile, mode, model, language):
    result = None
    try:
        with LOCK:
            job = JOBS[job_id]
            if job['state'] == 'stopping':
                return
            with (folder/'worker.log').open('w+') as log:
                worker = subprocess.Popen(
                    [sys.executable, '-u', str(ROOT/'engine.py'), str(source), str(destination),
                     profile, mode, str(folder)], stdout=subprocess.PIPE, stderr=log,
                    text=True, start_new_session=True)
            job.update(worker=worker, state='running', phase='Lecture du rush')
        with worker.stdout:
            for line in worker.stdout:
                event = json.loads(line)
                if 'result' in event:
                    result = event['result']
                else:
                    with LOCK:
                        if job['state'] == 'running':
                            job.update(event)
        status = worker.wait()
        with LOCK:
            if job['state'] == 'stopping':
                return
            if status or result is None:
                detail = (folder/'worker.log').read_text(errors='replace').strip().splitlines()
                raise RuntimeError(detail[-1] if detail else 'Le calcul des images a été interrompu.')
            job.update(state='done', phase='Prêt', progress=100, result=result)
        if model:
            threading.Thread(target=summarize_job, args=(job_id, model, result, language),
                             daemon=True).start()
    except Exception as error:
        with LOCK:
            if JOBS[job_id]['state'] != 'stopping':
                save_error = re.sub(r'^(ValueError|RuntimeError): ', '', str(error))
                JOBS[job_id].update(state='error', phase='Échec', error=save_error)
    finally:
        with LOCK:
            job = JOBS[job_id]
            worker = job.pop('worker', None)
            if worker and worker.poll() is None:
                stop_worker(worker)
                worker.wait()
            if job['state'] != 'done':
                destination.unlink(missing_ok=True)
            if job['state'] == 'stopping':
                job.update(state='stopped', phase='Arrêté')
        shutil.rmtree(folder, ignore_errors=True)


def stop_worker(worker):
    try:
        os.killpg(worker.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def stop_job(job):
    if job['state'] in ('uploading', 'queued', 'running'):
        job.update(state='stopping', phase='Arrêt en cours')
        if job.get('worker'):
            stop_worker(job['worker'])
        if job.get('upload_socket'):
            try:
                job['upload_socket'].shutdown(socket.SHUT_RD)
            except OSError:
                pass


def public_job(job):
    return {k: v for k, v in job.items() if k not in ('path', 'worker', 'upload_socket')}


class BrowserPresence:
    """Keep the local session alive while a browser page is connected."""

    heartbeat_timeout = 150
    reload_grace = 12

    def __init__(self):
        self.pages = {}
        self.closed = set()
        self.deadline = None
        self.lock = threading.Lock()
        self.stopping = False

    def register(self, page, closed, now):
        with self.lock:
            if self.stopping:
                return
            if closed:
                self.closed.add(page)
                if self.pages.pop(page, None) is not None and not self.pages:
                    self.deadline = now+self.reload_grace
            elif page not in self.closed:
                self.pages[page] = now+self.heartbeat_timeout
                self.deadline = None

    def expired(self, now):
        with self.lock:
            if self.pages:
                last_expiry = max(self.pages.values())
                self.pages = {page: expiry for page, expiry in self.pages.items() if now < expiry}
                if not self.pages:
                    self.deadline = last_expiry+self.reload_grace
            self.stopping = self.deadline is not None and now >= self.deadline
            return self.stopping


def close_with_browser(server, finished):
    while not finished.wait(1):
        if server.presence.expired(time.monotonic()):
            server.shutdown()
            return


class Handler(BaseHTTPRequestHandler):
    def local_request(self):
        port = self.server.server_port
        hosts = {f'127.0.0.1:{port}', f'localhost:{port}'}
        host = self.headers.get('Host')
        origin = self.headers.get('Origin')
        return host in hosts and (not origin or origin in {f'http://{name}' for name in hosts})

    def send_json(self, status, value):
        self.send_bytes(status, json.dumps(value).encode(), 'application/json; charset=utf-8')

    def send_bytes(self, status, data, mime):
        self.send_response(status)
        self.send_header('Content-Type', mime)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if not self.local_request():
            self.send_json(403, {'error': 'Accès local uniquement.'})
            return
        route = urlsplit(self.path).path
        files = {'/': ('index.html', 'text/html'), '/style.css': ('style.css', 'text/css'),
                 '/app.js': ('app.js', 'text/javascript')}
        if route in files:
            name, mime = files[route]
            self.send_bytes(200, (STATIC/name).read_bytes(), mime+'; charset=utf-8')
            return
        if route == '/api/settings':
            self.send_json(200, {'profiles': {key: label for key, (_, label) in PROFILES.items()},
                                 'output': str(self.server.output), 'folder_picker': sys.platform == 'darwin'})
            return
        if route == '/api/jobs/active':
            with LOCK:
                active = next(({'id': key, **public_job(job)} for key, job in reversed(JOBS.items())
                               if job['state'] in ('uploading', 'queued', 'running', 'stopping')), None)
            self.send_json(200, {'job': active})
            return
        match = re.fullmatch(r'/api/jobs/([a-f0-9]{32})(/download)?', route)
        with LOCK:
            job = dict(JOBS.get(match[1], {})) if match else {}
        if not job:
            self.send_json(404, {'error': 'Rendu introuvable.'})
            return
        if not match[2]:
            self.send_json(200, public_job(job))
            return
        path = job.get('path')
        if job['state'] != 'done' or not path or not path.is_file():
            self.send_json(404, {'error': 'Le fichier est indisponible.'})
            return
        with path.open('rb') as media:
            self.send_response(200)
            mime = {'.mov': 'video/quicktime', '.mkv': 'video/x-matroska'}.get(path.suffix, 'video/mp4')
            self.send_header('Content-Type', mime)
            self.send_header('Content-Length', str(path.stat().st_size))
            self.send_header('Content-Disposition', f'attachment; filename="{path.name}"')
            self.end_headers()
            shutil.copyfileobj(media, self.wfile, 1024*1024)

    def choose_output_folder(self):
        if sys.platform != 'darwin':
            self.send_json(501, {'error': 'Le sélecteur de dossier est disponible sur macOS.'})
            return
        if not FOLDER_PICKER_LOCK.acquire(blocking=False):
            self.send_json(409, {'error': 'Le sélecteur de dossier est déjà ouvert.'})
            return
        try:
            language = self.headers.get('X-Language')
            prompt = 'Choisir le dossier de sortie' if language == 'fr' else 'Choose the output folder'
            script = (
                'on run argv\n'
                'try\n'
                'return POSIX path of (choose folder with prompt (item 1 of argv) '
                'default location (POSIX file (item 2 of argv)))\n'
                'on error number -128\n'
                'return ""\n'
                'end try\n'
                'end run'
            )
            selection = subprocess.run(
                ['/usr/bin/osascript', '-e', script, prompt, str(self.server.output)],
                capture_output=True, text=True, timeout=120, check=True)
            path = selection.stdout.rstrip('\r\n')
            self.send_json(200, {'path': path or None})
        except (OSError, subprocess.SubprocessError):
            self.send_json(500, {'error': 'Impossible d’ouvrir le sélecteur de dossier.'})
        finally:
            FOLDER_PICKER_LOCK.release()

    def do_POST(self):
        if not self.local_request():
            self.send_json(403, {'error': 'Accès local uniquement.'})
            return
        presence = re.fullmatch(r'/api/presence/([a-f0-9]{32})/(alive|closed)', self.path)
        if presence:
            self.server.presence.register(presence[1], presence[2] == 'closed', time.monotonic())
            self.send_response(204)
            self.end_headers()
            return
        if self.path == '/api/output-folder':
            self.choose_output_folder()
            return
        cancel = re.fullmatch(r'/api/jobs/([a-f0-9]{32})/stop', self.path)
        if cancel:
            with LOCK:
                job = JOBS.get(cancel[1])
                if job is not None:
                    stop_job(job)
                    reply = public_job(job)
                else:
                    reply = None
            self.send_json(202 if reply else 404, reply or {'error': 'Rendu introuvable.'})
            return
        if self.path != '/api/jobs':
            self.send_json(404, {'error': 'Rendu introuvable.'})
            return
        if self.headers.get('Content-Type') != 'application/octet-stream':
            self.send_json(415, {'error': 'Vidéo brute attendue.'})
            return
        folder = None
        started = False
        registered = False
        try:
            profile = self.headers.get('X-Output-Profile')
            mode = self.headers.get('X-Frequency') or 'auto'
            model = self.headers.get('X-Ollama-Model', '').strip()
            language = self.headers.get('X-Language', 'fr')
            name = Path(unquote(self.headers.get('X-File-Name', ''))).name
            suffix = Path(name).suffix.lower()
            size = int(self.headers.get('Content-Length', '0'))
            custom_folder = unquote(self.headers.get('X-Output-Folder', '')).strip()
            output_folder = self.server.output
            if custom_folder:
                output_folder = Path(custom_folder).expanduser()
                if not output_folder.is_absolute() or not output_folder.is_dir():
                    raise ValueError('Indique le chemin absolu d’un dossier existant.')
                output_folder = output_folder.resolve()
            if profile not in PROFILES or suffix not in VALID_MEDIA or size <= 0:
                raise ValueError('Sélectionne un MP4, MOV, M4V ou MKV et un format de sortie.')
            if mode not in ('auto', 'adaptive5', 'adaptive2') and not 0 < float(mode) < 500:
                raise ValueError('Fréquence invalide.')
            if model and not re.fullmatch(r'[a-zA-Z0-9_.:/-]{1,120}', model):
                raise ValueError('Nom de modèle Ollama invalide.')
            if size + 256*1024**2 > shutil.disk_usage(output_folder).free:
                raise ValueError('Place insuffisante pour copier le rush dans le dossier de rendu.')
            job_id = self.headers.get('X-Job-Id') or uuid4().hex
            if not re.fullmatch(r'[a-f0-9]{32}', job_id):
                raise ValueError('Rendu introuvable.')
            with LOCK:
                if job_id in JOBS:
                    raise ValueError('Rendu introuvable.')
                JOBS[job_id] = dict(state='uploading', progress=0, phase='Copie locale du fichier',
                                    name=name, upload_socket=getattr(self, 'connection', None))
                registered = True
            folder = Path(tempfile.mkdtemp(prefix='.analyse-', dir=output_folder))
            source = folder/('source'+suffix)
            with source.open('wb') as output:
                remaining = size
                while remaining:
                    with LOCK:
                        if JOBS[job_id]['state'] == 'stopping':
                            raise ValueError('Arrêté')
                    data = self.rfile.read(min(1024*1024, remaining))
                    if not data:
                        raise ValueError('Le transfert du fichier a été interrompu.')
                    output.write(data)
                    remaining -= len(data)
            stem = re.sub(r'[^A-Za-z0-9_.-]+', '-', Path(name).stem).strip('.-')[:100] or 'video'
            extension = suffix if profile == 'source' else PROFILES[profile][0]
            destination = output_folder / f'{stem}-corrige-{job_id[:8]}{extension}'
            with LOCK:
                if JOBS[job_id]['state'] == 'stopping':
                    raise ValueError('Arrêté')
                JOBS[job_id].pop('upload_socket', None)
                JOBS[job_id].update(state='queued', phase='En attente',
                                    filename=destination.name, path=destination, output_dir=str(output_folder))
            WORKER.submit(run_job, job_id, folder, source, destination, profile, mode, model, language)
            started = True
            self.send_json(202, {'id': job_id})
        except (ValueError, TypeError, OSError) as error:
            if registered and not started:
                with LOCK:
                    job = JOBS[job_id]
                    job.pop('upload_socket', None)
                    if job['state'] == 'stopping':
                        job.update(state='stopped', phase='Arrêté')
                    else:
                        job.update(state='error', phase='Échec', error=str(error))
            try:
                self.send_json(400, {'error': str(error)})
            except OSError:
                pass
        finally:
            if folder and not started:
                shutil.rmtree(folder, ignore_errors=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=8765)
    parser.add_argument('--output', type=Path, default=ROOT/'renders')
    parser.add_argument('--no-browser', action='store_true')
    args = parser.parse_args()
    output = args.output.expanduser().resolve()
    output.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer(('127.0.0.1', args.port), Handler)
    server.output = output
    server.presence = BrowserPresence()
    url = f'http://127.0.0.1:{server.server_port}'
    print(f'Antiflicker Local · {url}\nRendus · {output}', flush=True)
    if not args.no_browser:
        webbrowser.open(url)
    finished = threading.Event()
    monitor = threading.Thread(target=close_with_browser, args=(server, finished), daemon=True)
    monitor.start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        finished.set()
        with LOCK:
            for job in JOBS.values():
                stop_job(job)
        server.server_close()
        WORKER.shutdown()


if __name__ == '__main__':
    main()
