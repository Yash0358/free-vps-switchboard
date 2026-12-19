"""Local-only switching dashboard. Owns only its two child app processes."""
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hmac
import http.client
from http.server import BaseHTTPRequestHandler
from local_http import LocalHTTPServer
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import threading
import time
from counter_store import validate_request_id

ROOT = Path(__file__).resolve().parent
PORTS = {'a': 18081, 'b': 18082}
TOKEN = secrets.token_hex(32)
COUNTER_TOKEN = secrets.token_hex(32)
COUNTER_DB = ROOT / 'lab-data' / 'counter.sqlite3'


class Lab:
    def __init__(self):
        self.children = {}
        self.active = 'b'
        self.lock = threading.RLock()
        self.events = deque(maxlen=100)
        self.monitor_stop = threading.Event()
        self.monitor_thread = None
        self.failed_checks = 0
        self.outage_reported = False
        self.last_failover = None
        self.recovery = {node: {'in_progress': False, 'failures': 0, 'restarts': 0,
                                'retry_count': 0, 'retry_at': 0, 'last_error': None}
                         for node in PORTS}
        self.recovery_threads = {}

    def event(self, message, ok=True):
        self.events.appendleft({'time': datetime.now(timezone.utc).isoformat(),
                                'message': message, 'ok': ok})

    def health(self, node):
        child = self.children.get(node)
        result = {'node': node, 'port': PORTS[node], 'healthy': False,
                  'running': child is not None and child.poll() is None,
                  'pid': child.pid if child and child.poll() is None else None}
        if not result['running']:
            return result
        conn = http.client.HTTPConnection('127.0.0.1', PORTS[node], timeout=.8)
        try:
            conn.request('GET', '/health')
            response = conn.getresponse()
            data = json.loads(response.read(65536))
            if not isinstance(data, dict):
                return result
            result['healthy'] = (response.status == 200 and data.get('node') == node
                                 and data.get('pid') == child.pid and data.get('status') == 'ok')
            if result['healthy']:
                result['hostname'] = data.get('hostname')
        except (OSError, ValueError, http.client.HTTPException):
            pass
        finally:
            conn.close()
        return result

    def start(self, node):
        child = self.children.get(node)
        if child and child.poll() is None:
            if self.health(node)['healthy']:
                return
            raise RuntimeError('Owned process is running but not healthy; stop it before starting again.')
        self.spawn(node)
        self.wait_ready(node)

    def spawn(self, node):
        """Launch only a lab child; callers serialize changes to child handles."""
        check_free(PORTS[node])
        # Windows venv python.exe is a launcher with a different PID from its
        # interpreter child. Workers use only stdlib, so launch the base executable
        # directly to keep the owned Popen handle and reported backend PID identical.
        worker_python = getattr(sys, '_base_executable', sys.executable)
        child = subprocess.Popen([worker_python, str(ROOT / 'lab.py'), 'node',
                                  '--name', node, '--port', str(PORTS[node]),
                                  '--counter-db', str(COUNTER_DB)],
                                 env={**os.environ, 'LAB_COUNTER_TOKEN': COUNTER_TOKEN},
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.children[node] = child

    def wait_ready(self, node):
        child = self.children[node]
        for _ in range(40):
            if self.monitor_stop.is_set():
                raise RuntimeError('Lab is shutting down.')
            if self.health(node)['healthy']:
                return
            if child.poll() is not None:
                break
            time.sleep(.1)
        raise RuntimeError(f'Server {node.upper()} could not start on its test port.')

    def stop(self, node):
        child = self.children.get(node)
        if child and child.poll() is None:
            child.terminate()
            child.wait(timeout=5)

    def recover_node(self, node):
        # Give failover a moment to settle, without blocking traffic on the survivor.
        try:
            if self.monitor_stop.wait(1):
                return
            with self.lock:
                if self.monitor_stop.is_set() or self.health(node)['healthy']:
                    return
                if self.active == node:
                    self.failover()
                self.event(f'Automatic restart: starting failed server {node.upper()}.')
                self.stop(node)
                self.spawn(node)
            # Wait for readiness outside the route lock, so the healthy server keeps serving.
            for _ in range(40):
                if self.monitor_stop.wait(.1):
                    return
                with self.lock:
                    healthy = self.health(node)['healthy']
                    child = self.children[node]
                    if healthy:
                        state = self.recovery[node]
                        state.update(failures=0, retry_count=0, retry_at=0, last_error=None)
                        state['restarts'] += 1
                        self.event(f'Automatic restart: server {node.upper()} is healthy again. Traffic remains on server {self.active.upper()}.')
                        return
                    if child.poll() is not None:
                        break
            raise RuntimeError(f'Server {node.upper()} did not become healthy after automatic restart.')
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
            with self.lock:
                state = self.recovery[node]
                state['retry_count'] += 1
                delay = min(30, 2 ** min(state['retry_count'], 5))
                state['retry_at'] = time.monotonic() + delay
                state['last_error'] = str(error)
                self.event(f'Automatic restart failed for {node.upper()}: {error} Retrying in {delay} seconds.', False)
        finally:
            with self.lock:
                self.recovery[node]['in_progress'] = False

    def schedule_recovery(self, node):
        state = self.recovery[node]
        if state['in_progress'] or time.monotonic() < state['retry_at']:
            return
        state['in_progress'] = True
        thread = threading.Thread(target=self.recover_node, args=(node,),
                                  name=f'lab-restart-{node}', daemon=True)
        self.recovery_threads[node] = thread
        self.event(f'Automatic recovery queued for server {node.upper()}.')
        thread.start()

    def failover(self):
        """Called under the route lock. Never stop processes or retry writes."""
        if self.health(self.active)['healthy']:
            self.failed_checks = 0
            self.outage_reported = False
            return True
        old = self.active
        other = 'b' if old == 'a' else 'a'
        if self.health(other)['healthy']:
            self.active = other
            self.failed_checks = 0
            self.outage_reported = False
            self.last_failover = {'from': old, 'to': other,
                                  'time': datetime.now(timezone.utc).isoformat()}
            self.event(f'Automatic failover: server {old.upper()} unavailable; traffic moved to healthy server {other.upper()}.')
            return True
        if not self.outage_reported:
            self.event('Both test servers are unavailable. Waiting for a healthy server; counter remains saved on disk.', False)
            self.outage_reported = True
        return False

    def route(self):
        # Also detect failure before forwarding a request, without waiting for polling.
        with self.lock:
            if not self.failover():
                raise RuntimeError('No healthy test server is available. Counter remains saved on disk.')
            return self.active

    def monitor(self):
        while not self.monitor_stop.wait(.5):
            with self.lock:
                if self.health(self.active)['healthy']:
                    self.failed_checks = 0
                    if self.outage_reported:
                        self.event(f'Server {self.active.upper()} is healthy again; traffic can resume.')
                    self.outage_reported = False
                else:
                    self.failed_checks += 1
                    if self.failed_checks >= 2:
                        self.failover()
                for node in PORTS:
                    state = self.recovery[node]
                    if self.health(node)['healthy']:
                        state['failures'] = 0
                    else:
                        state['failures'] += 1
                        if state['failures'] >= 2:
                            self.schedule_recovery(node)

    def start_monitor(self):
        self.monitor_thread = threading.Thread(target=self.monitor, name='lab-health-monitor', daemon=True)
        self.monitor_thread.start()

    def action(self, action, node):
        with self.lock:
            if node not in PORTS or action not in ('switch', 'stop', 'restart'):
                raise ValueError('Unknown test action or server.')
            try:
                if action == 'switch':
                    if not self.health(node)['healthy']:
                        raise RuntimeError(f'Server {node.upper()} is unavailable. Route unchanged.')
                    self.active = node
                    self.failed_checks = 0
                    self.outage_reported = False
                    message = f'Traffic switched to server {node.upper()}.'
                elif action == 'stop':
                    self.stop(node)
                    message = f'Stopped test server {node.upper()}.'
                else:
                    self.stop(node)
                    self.start(node)
                    message = f'Restarted test server {node.upper()}.'
                self.event(message)
                return message
            except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
                self.event(str(error), False)
                raise

    def status(self):
        with self.lock:
            with ThreadPoolExecutor(max_workers=2) as pool:
                nodes = list(pool.map(self.health, ('a', 'b')))
            return {'active': self.active, 'nodes': nodes, 'events': list(self.events),
                    'recovery': {node: {'in_progress': state['in_progress'],
                                        'restarts': state['restarts'],
                                        'last_error': state['last_error'],
                                        'retry_in_seconds': max(0, round(state['retry_at'] - time.monotonic(), 1))}
                                 for node, state in self.recovery.items()},
                    'failover': {'enabled': True, 'interval_seconds': .5, 'failed_checks_required': 2,
                                 'last_switch': self.last_failover}}

    def counter(self, increment=False, request_id=None, test_crash=None):
        if increment:
            validate_request_id(request_id)
        # A retry always keeps the same ID; a committed increment can never be replayed twice.
        for attempt in range(3 if increment else 1):
            try:
                with self.lock:
                    node = self.route()
                    conn = http.client.HTTPConnection('127.0.0.1', PORTS[node], timeout=8)
                    try:
                        if test_crash and attempt == 0:
                            conn.request('POST', '/test/arm-crash',
                                         json.dumps({'request_id': request_id, 'phase': test_crash}),
                                         {'Content-Type': 'application/json', 'X-Counter-Token': COUNTER_TOKEN})
                            armed = conn.getresponse()
                            armed.read(65536)
                            if armed.status != 200:
                                raise RuntimeError('Could not arm the lab crash point.')
                            self.event(f'Lab test: server {node.upper()} will crash at {test_crash} for request {request_id}.')
                        conn.request('POST' if increment else 'GET', '/counter',
                                     body=json.dumps({'request_id': request_id}) if increment else None,
                                     headers={'Content-Type': 'application/json', 'X-Counter-Token': COUNTER_TOKEN})
                        response = conn.getresponse()
                        data = json.loads(response.read(65536))
                        if response.status != 200:
                            raise RuntimeError(data.get('error', 'Counter operation failed.'))
                        if increment:
                            message = 'Previously saved increment confirmed' if data['replayed'] else 'Counter incremented'
                            self.event(f'{message} at {data["value"]} through server {node.upper()} (request {request_id}).')
                        return data
                    finally:
                        conn.close()
            except (OSError, ValueError, RuntimeError, http.client.HTTPException) as error:
                if not increment or attempt == 2:
                    raise RuntimeError('Update not confirmed. Retry the same request_id.' if increment else str(error)) from error
                # Release the route lock so health monitoring and recovery can run between attempts.
                if self.monitor_stop.wait(.2 * (attempt + 1)):
                    raise RuntimeError('Lab is shutting down; retry the same request_id after restart.')

    def close(self):
        self.monitor_stop.set()
        if self.monitor_thread:
            self.monitor_thread.join(timeout=5)
        for thread in tuple(self.recovery_threads.values()):
            thread.join(timeout=6)
        errors = []
        for node in tuple(self.children):
            try:
                self.stop(node)
            except Exception as error:
                errors.append((node, error))
                self.event(f'Shutdown could not stop server {node.upper()}: {error}', False)
        if errors:
            raise RuntimeError('Shutdown failed for: ' + ', '.join(node.upper() for node, _ in errors)) from errors[0][1]


def check_free(port):
    assert port in (8000, *PORTS.values())
    with socket.socket() as sock:
        if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            # Match HTTPServer's bind policy: TIME_WAIT connections must not
            # prevent restarting an owned backend on Unix.
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(('127.0.0.1', port))


def make_handler(lab, port=8000):
    allowed_hosts = {f'127.0.0.1:{port}', f'localhost:{port}'}
    allowed_origins = {None, f'http://127.0.0.1:{port}', f'http://localhost:{port}'}

    class Handler(BaseHTTPRequestHandler):
        def send(self, status, body, content_type='application/json'):
            self.send_response(status)
            self.send_header('Content-Type', content_type)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('X-Frame-Options', 'DENY')
            self.end_headers()
            self.wfile.write(body)

        def json(self, status, data):
            self.send(status, json.dumps(data).encode())

        def valid_host(self):
            if self.headers.get('Host') not in allowed_hosts:
                self.json(403, {'error': 'Only the local dashboard host is allowed.'})
                return False
            return True

        def do_GET(self):
            if not self.valid_host():
                return
            if self.path == '/':
                page = (ROOT / 'dashboard.html').read_text(encoding='utf-8')
                self.send(200, page.replace('__TOKEN__', TOKEN).encode(), 'text/html; charset=utf-8')
            elif self.path == '/api/status':
                self.json(200, lab.status())
            elif self.path == '/api/counter':
                try:
                    self.json(200, lab.counter())
                except (OSError, ValueError, RuntimeError, http.client.HTTPException) as error:
                    self.json(503, {'error': str(error)})
            elif self.path in ('/health', '/app'):
                try:
                    node = lab.route()
                except RuntimeError as error:
                    self.json(503, {'error': str(error)})
                    return
                conn = http.client.HTTPConnection('127.0.0.1', PORTS[node], timeout=2)
                try:
                    conn.request('GET', '/health' if self.path == '/health' else '/')
                    response = conn.getresponse()
                    self.send(response.status, response.read(65536),
                              response.getheader('Content-Type', 'application/json'))
                except (OSError, http.client.HTTPException):
                    self.json(503, {'error': 'Active server became unavailable.'})
                finally:
                    conn.close()
            else:
                self.json(404, {'error': 'Not found'})

        def do_POST(self):
            if not self.valid_host():
                return
            origin = self.headers.get('Origin')
            if (self.path not in ('/api/action', '/api/counter', '/api/test/crash-counter') or
                not hmac.compare_digest(self.headers.get('X-Lab-Token', '').encode('utf-8'), TOKEN.encode('ascii')) or
                origin not in allowed_origins):
                self.json(403, {'error': 'Action rejected.'})
                return
            try:
                length = int(self.headers.get('Content-Length', '0'))
                if not 0 < length <= 1024 or self.headers.get_content_type() != 'application/json':
                    raise ValueError('Expected a small JSON action.')
                data = json.loads(self.rfile.read(length))
                if not isinstance(data, dict):
                    raise ValueError('Expected an action object.')
                if self.path == '/api/test/crash-counter':
                    if set(data) != {'request_id', 'phase'} or data['phase'] not in ('before_commit', 'after_commit'):
                        raise ValueError('Expected a request_id and a supported lab crash phase.')
                    self.json(200, lab.counter(increment=True, request_id=data['request_id'], test_crash=data['phase']))
                elif self.path == '/api/counter':
                    if set(data) != {'request_id'}:
                        raise ValueError('Expected a request_id for this increment.')
                    self.json(200, lab.counter(increment=True, request_id=data['request_id']))
                else:
                    message = lab.action(data.get('action'), data.get('node'))
                    self.json(200, {'message': message})
            except (ValueError, TypeError) as error:
                self.json(400, {'error': str(error)})
            except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
                self.json(409, {'error': str(error)})
            except http.client.HTTPException:
                self.json(503, {'error': 'Counter response interrupted. Refresh its value before retrying.'})

    return Handler


def main():
    lab = Lab()
    server = None
    try:
        for port in (8000, 18081, 18082):
            check_free(port)
        server = LocalHTTPServer(('127.0.0.1', 8000), make_handler(lab))
        lab.start('a')
        lab.start('b')
        lab.start_monitor()
        lab.event('Local lab ready. Automatic failover and restart enabled; traffic selected B.')
        print('Dashboard ready at http://127.0.0.1:8000/', flush=True)
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        if server:
            server.server_close()
        lab.close()


if __name__ == '__main__':
    main()
