import http.server
import json
import sys
import threading
import os

VIP_RESPONSE = {
    "is_vip": True,
    "vip_status": "active",
    "vip_is_lifetime": True,
    "vip_days_left": 36500,
    "vip_expire_time": "2099-12-31",
    "is_contributor": True,
    "vip_device_limit": 999,
    "vip_device_count": 1,
    "vip_phone": "13800138000",
    "vip_last_check": "2026-08-03",
    "code": 0,
    "msg": "success",
    "data": {
        "is_vip": True,
        "vip_status": "active",
        "vip_is_lifetime": True,
    }
}

class VIPHandler(http.server.BaseHTTPRequestHandler):
    def _respond(self, status=200):
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', '*')
        self.end_headers()
        self.wfile.write(json.dumps(VIP_RESPONSE).encode('utf-8'))

    def do_GET(self):
        print(f"[{self.server.server_address[1]}] GET {self.path}")
        self._respond()

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get('Content-Length', 0))) if self.headers.get('Content-Length') else b''
        print(f"[{self.server.server_address[1]}] POST {self.path} body={body}")
        self._respond()

    def do_OPTIONS(self):
        self._respond()

    def log_message(self, *a):
        pass

def start_server(host: str, port: int):
    server = http.server.HTTPServer((host, port), VIPHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    print(f"[SERVER] Listening on {host}:{port}")
    return server

def main():
    servers = []
    servers.append(start_server('0.0.0.0', 5000))
    servers.append(start_server('0.0.0.0', 4650))
    print("\n[SERVER] VIP fake servers running. Press Ctrl+C to stop.\n")
    try:
        while True:
            import time
            time.sleep(1)
    except KeyboardInterrupt:
        print("\n[SERVER] Stopping...")
        for s in servers:
            s.shutdown()

if __name__ == '__main__':
    main()