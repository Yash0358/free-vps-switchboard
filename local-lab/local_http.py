"""HTTP listener that does not require DNS for local numeric addresses."""
from http.server import ThreadingHTTPServer
from socketserver import TCPServer


class LocalHTTPServer(ThreadingHTTPServer):
    def server_bind(self):
        # HTTPServer normally calls getfqdn here. A reverse lookup of 127.0.0.1
        # can block startup on hosts with slow DNS, despite this being a local lab.
        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]
