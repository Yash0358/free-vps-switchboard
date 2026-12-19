"""An isolated dashboard fixture; all listeners use OS-assigned loopback ports."""
from contextlib import ExitStack
from http.server import ThreadingHTTPServer
from pathlib import Path
import socket
import sys
import tempfile
import threading
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'local-lab'))
import dashboard

FORBIDDEN = {4321, 8000, 8001, 18081, 18082}


class DashboardFixture:
    def __enter__(self):
        self.stack = ExitStack()
        self.reservations = {}
        self.server = self.lab = self.thread = None
        try:
            folder = self.stack.enter_context(tempfile.TemporaryDirectory())
            ports = {}
            for node in ('a', 'b'):
                sock = socket.socket()
                sock.bind(('127.0.0.1', 0))
                self.reservations[node] = sock
                ports[node] = sock.getsockname()[1]
                if ports[node] in FORBIDDEN:
                    raise RuntimeError('OS assigned a reserved application port')
            def check_port(port):
                if port not in ports.values():
                    raise RuntimeError('Unexpected test port')
                for node, selected in ports.items():
                    if selected == port and self.reservations[node] is not None:
                        self.reservations[node].close()
                        self.reservations[node] = None
                with socket.socket() as probe:
                    probe.bind(('127.0.0.1', port))
            self.stack.enter_context(patch.object(dashboard, 'PORTS', ports))
            self.stack.enter_context(patch.object(dashboard, 'COUNTER_DB', Path(folder) / 'counter.sqlite3'))
            self.stack.enter_context(patch.object(dashboard, 'check_free', side_effect=check_port))
            self.lab = dashboard.Lab()
            self.lab.start('a')
            self.lab.start('b')
            self.lab.start_monitor()
            self.server = ThreadingHTTPServer(('127.0.0.1', 0), dashboard.make_handler(self.lab))
            port = self.server.server_address[1]
            if port in FORBIDDEN:
                raise RuntimeError('OS assigned a reserved dashboard port')
            self.server.RequestHandlerClass = dashboard.make_handler(self.lab, port)
            self.url = f'http://127.0.0.1:{port}'
            self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
            self.thread.start()
            return self
        except BaseException:
            self.__exit__(None, None, None)
            raise

    def __exit__(self, *exc):
        try:
            if self.server:
                if self.thread:
                    self.server.shutdown()
                    self.thread.join(timeout=5)
                self.server.server_close()
            if self.lab:
                self.lab.close()
        finally:
            for sock in self.reservations.values():
                if sock is not None:
                    sock.close()
            self.stack.close()
