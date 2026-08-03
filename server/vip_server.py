"""OpenWrite VIP API 伪造服务器
模拟 VIP 验证 API 响应，返回激活状态
"""

import http.server
import json
import sys
import threading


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
    """处理 VIP API 请求"""

    def _respond(self, status=200):
        response = json.dumps(VIP_RESPONSE)
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', '*')
        self.end_headers()
        self.wfile.write(response.encode('utf-8'))

    def do_GET(self):
        print(f"[{self.server.server_address[1]}] GET {self.path}")
        self._respond()

    def do_POST(self):
        content_length = int(self.headers.get('Content-Length', 0))
        body = self.rfile.read(content_length) if content_length > 0 else b''
        print(f"[{self.server.server_address[1]}] POST {self.path} body={body}")
        self._respond()

    def do_OPTIONS(self):
        self._respond()

    def log_message(self, format, *args):
        pass


def start_server(host: str, port: int, daemon: bool = True):
    """启动 HTTP 服务器

    Args:
        host: 监听地址
        port: 监听端口
        daemon: 是否以守护线程运行
    """
    server = http.server.HTTPServer((host, port), VIPHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=daemon)
    thread.start()
    print(f"[SERVER] 正在监听 {host}:{port}")
    return server


def main():
    servers = []

    # 端口 5000 - 主要 VIP API
    servers.append(start_server('0.0.0.0', 5000))

    # 端口 4650 - 公告/更新检查
    servers.append(start_server('0.0.0.0', 4650))

    print("\n[SERVER] 所有 VIP 伪造服务器已启动")
    print("[SERVER] 按 Ctrl+C 停止\n")

    try:
        while True:
            import time
            time.sleep(1)
    except KeyboardInterrupt:
        print("\n[SERVER] 正在停止服务器...")
        for s in servers:
            s.shutdown()
        print("[SERVER] 已停止")


if __name__ == '__main__':
    main()