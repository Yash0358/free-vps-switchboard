"""Small stateless app and local traffic switch. Python 3.10+, no dependencies."""
import argparse
from datetime import datetime, timezone
import http.client
from http.server import BaseHTTPRequestHandler
from local_http import LocalHTTPServer
import json
import os
from pathlib import Path
import socket
import sqlite3
import hmac
from counter_store import CounterStore, validate_request_id
import tempfile
import threading

PAGE = b'''<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Switchboard server test</title><style>
body{background:#101923;color:#edf3fa;font:18px system-ui;max-width:700px;margin:10vh auto;padding:24px}
strong{color:#75e3bd}pre{white-space:pre-wrap;background:#1b2938;padding:24px;border-radius:12px}
</style><h1>Which server answered?</h1><p>Current backend: <strong id="node">Checking...</strong></p>
<pre id="info"></pre><p>Server identity and any enabled counter appear above.</p>
<script>async function refresh(){try{const r=await fetch('/health',{cache:'no-store'});
if(!r.ok)throw Error('Backend unavailable');const d=await r.json();
document.getElementById('node').textContent=d.node;
document.getElementById('info').textContent=JSON.stringify(d,null,2)
}catch(e){document.getElementById('node').textContent=e.message}}refresh();setInterval(refresh,2000)</script></html>'''


def probe(port, expected=None):
    conn = http.client.HTTPConnection('127.0.0.1', port, timeout=3)
    try:
        conn.request('GET', '/health')
        response = conn.getresponse()
        data = json.loads(response.read(65536))
        if response.status != 200 or data.get('status') != 'ok':
            raise ValueError('Backend health check failed')
        if expected is not None and data.get('node') != expected:
            raise ValueError(f'Expected {expected}, received {data.get("node")}')
        return data
    finally:
        conn.close()


def write_active(path, node):
    path = path.resolve()
    with tempfile.NamedTemporaryFile(mode='w', dir=path.parent, delete=False, encoding='utf-8') as out:
        temp = Path(out.name)
        json.dump({'active': node}, out)
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def serve(args):
    counter_db = getattr(args, 'counter_db', None)
    counter_token = os.environ.get('LAB_COUNTER_TOKEN', '')
    crash_plan = {}
    crash_lock = threading.Lock()
    if counter_db:
        if not counter_token:
            raise ValueError('Counter mode requires LAB_COUNTER_TOKEN.')
        store = CounterStore(counter_db)

    class Handler(BaseHTTPRequestHandler):
        def send(self, status, body, content_type='application/json'):
            self.send_response(status)
            self.send_header('Content-Type', content_type)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == '/counter' and counter_db:
                try:
                    self.send(200, json.dumps({'node': args.name, 'value': store.read()}).encode())
                except sqlite3.Error:
                    self.send(503, b'{"error":"Counter database unavailable"}')
                return
            if self.path not in ('/', '/health'):
                self.send(404, b'{"error":"Not found"}')
                return
            if args.command == 'node':
                if self.path == '/':
                    self.send(200, PAGE, 'text/html; charset=utf-8')
                else:
                    data = {'status': 'ok', 'node': args.name,
                        'hostname': socket.gethostname(), 'pid': os.getpid(),
                        'time_utc': datetime.now(timezone.utc).isoformat()}
                    if counter_db:
                        try:
                            data['counter'] = store.read()
                        except sqlite3.Error:
                            self.send(503, b'{"error":"Counter database unavailable"}')
                            return
                    self.send(200, json.dumps(data).encode())
                return
            conn = None
            try:
                active = json.loads(args.state.read_text(encoding='utf-8'))['active']
                if active not in ('a', 'b'):
                    raise ValueError('Invalid active node')
                port = args.a_port if active == 'a' else args.b_port
                conn = http.client.HTTPConnection('127.0.0.1', port, timeout=3)
                conn.request('GET', self.path)
                response = conn.getresponse()
                self.send(response.status, response.read(65536),
                          response.getheader('Content-Type', 'application/octet-stream'))
            except (OSError, ValueError, KeyError, http.client.HTTPException):
                self.send(503, b'{"error":"Selected backend unavailable; choose a healthy node with the switch command"}')
            finally:
                if conn is not None:
                    conn.close()

        def do_POST(self):
            if (args.command != 'node' or not counter_db or self.path not in ('/counter', '/test/arm-crash') or
                not hmac.compare_digest(self.headers.get('X-Counter-Token', ''), counter_token)):
                self.send(403, b'{"error":"Counter action rejected"}')
                return
            try:
                length = int(self.headers.get('Content-Length', '0'))
                if not 0 < length <= 1024 or self.headers.get_content_type() != 'application/json':
                    raise ValueError('Expected a small JSON request')
                data = json.loads(self.rfile.read(length))
                if self.path == '/test/arm-crash':
                    if (not isinstance(data, dict) or set(data) != {'request_id', 'phase'}
                        or data['phase'] not in ('before_commit', 'after_commit')):
                        raise ValueError('Invalid lab crash point')
                    validate_request_id(data['request_id'])
                    with crash_lock:
                        crash_plan[data['request_id']] = data['phase']
                    self.send(200, b'{"armed":true}')
                    return
                if not isinstance(data, dict) or set(data) != {'request_id'}:
                    raise ValueError('Expected a request_id')
                validate_request_id(data['request_id'])
                with crash_lock:
                    crash_phase = crash_plan.pop(data['request_id'], None)
                self.send(200, json.dumps(store.increment(data['request_id'], args.name,
                    before_commit=(lambda: os._exit(70)) if crash_phase == 'before_commit' else None,
                    after_commit=(lambda: os._exit(71)) if crash_phase == 'after_commit' else None)).encode())
            except (ValueError, TypeError):
                self.send(400, b'{"error":"Invalid counter action"}')
            except sqlite3.Error:
                self.send(503, b'{"error":"Counter database unavailable"}')

    if args.command == 'gateway' and not args.state.exists():
        probe(args.a_port, 'a')
        write_active(args.state, 'a')
    print(f'{args.command} listening at http://127.0.0.1:{args.port}', flush=True)
    server = LocalHTTPServer(('127.0.0.1', args.port), Handler)
    try:
        server.serve_forever()
    finally:
        server.server_close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    node = sub.add_parser('node', help='run on each VPS, behind an SSH tunnel')
    node.add_argument('--name', choices=('a', 'b'), required=True)
    node.add_argument('--port', type=int, default=8080)
    node.add_argument('--counter-db', type=Path, help='Optional shared local SQLite database')
    gateway = sub.add_parser('gateway', help='run the local browser entry point')
    switch = sub.add_parser('switch', help='health-check and select a backend')
    gateway.add_argument('--port', type=int, default=8000)
    switch.add_argument('target', choices=('a', 'b'))
    for command in (gateway, switch):
        command.add_argument('--a-port', type=int, default=18081)
        command.add_argument('--b-port', type=int, default=18082)
        command.add_argument('--state', type=Path, default=Path(__file__).with_name('active.json'))
    args = parser.parse_args()
    try:
        if args.command == 'switch':
            port = args.a_port if args.target == 'a' else args.b_port
            data = probe(port, args.target)
            write_active(args.state, args.target)
            print(f'Traffic selected node {args.target} ({data["hostname"]}). Existing requests may finish on the previous node.')
        else:
            serve(args)
    except KeyboardInterrupt:
        pass
    except (OSError, ValueError, KeyError, http.client.HTTPException) as exc:
        parser.exit(1, f'Stopped: {exc}\n')


if __name__ == '__main__':
    main()
