"""Patch app.so to redirect VIP API calls to local server"""
import sys
import os

REPLACEMENTS = [
    # VIP API on port 5000
    (b'http://103.126.101.8:5000/faka/api_vip.php', b'http://127.0.0.1:5000/faka/api_vip.php?x=1'),
    (b'http://111.170.163.42:5000/faka/api_vip.php', b'http://127.0.0.1:5000/faka/api_vip.php?xx=1'),
    (b'http://pay.openxz.cn/faka/api_vip.php', b'http://127.0.0.1:5000/faka/api_vip.ph'),
    (b'http://103.126.101.8:5000/faka/vip.php', b'http://127.0.0.1:5000/faka/vip.php?xxx'),
    (b'http://111.170.163.42:5000/faka/vip.php', b'http://127.0.0.1:5000/faka/vip.php?xxxx'),
    (b'http://pay.openxz.cn/faka/vip.php', b'http://127.0.0.1:5000/faka/vip.ph'),
    # Announcement from 103.126.101.8
    (b'http://103.126.101.8:4650/api/index.php?action=check_update', b'http://127.0.0.1:4650/api/index.php?action=check_update&x=1'),
    (b'http://103.126.101.8:4650/api/index.php?action=announcement', b'http://127.0.0.1:4650/api/index.php?action=announcement&x=1'),
    (b'http://103.126.101.8:4650/api/index.php?action=heartbeat', b'http://127.0.0.1:4650/api/index.php?action=heartbeat&x=1'),
    (b'http://103.126.101.8:4650/api/index.php', b'http://127.0.0.1:4650/api/index.php?x=1'),
    # Announcement from 111.170.163.42
    (b'http://111.170.163.42:4650/api/index.php?action=check_update', b'http://127.0.0.1:4650/api/index.php?action=check_update&xx=1'),
    (b'http://111.170.163.42:4650/api/index.php?action=announcement', b'http://127.0.0.1:4650/api/index.php?action=announcement&xx=1'),
    (b'http://111.170.163.42:4650/api/index.php?action=heartbeat', b'http://127.0.0.1:4650/api/index.php?action=heartbeat&xx=1'),
    (b'http://111.170.163.42:4650/api/index.php', b'http://127.0.0.1:4650/api/index.php?xx=1'),
    # Other
    (b'http://103.126.101.8:5000/faka', b'http://127.0.0.1:5000/faka?x=1'),
    (b'http://111.170.163.42:5000/faka', b'http://127.0.0.1:5000/faka?xx=1'),
    (b'http://111.170.163.42:3000/api/pricing', b'http://127.0.0.1:3000/api/pricing?xx=1'),
    (b'http://111.170.163.42:3000', b'http://127.0.0.1:3000?xx=1'),
    (b'http://pay.openxz.cn/faka', b'http://127.0.0.1:5000/fak'),
]

def patch(so_path: str, output_path: str = None) -> int:
    if not os.path.exists(so_path):
        print(f"[ERROR] File not found: {so_path}")
        return -1

    data = bytearray(open(so_path, 'rb').read())
    total = 0

    for old, new in REPLACEMENTS:
        if len(old) != len(new):
            print(f"  SKIP length mismatch: {len(old)} != {len(new)}")
            continue
        idx = 0
        count = 0
        while True:
            idx = data.find(old, idx)
            if idx == -1:
                break
            data[idx:idx + len(old)] = new
            print(f"  0x{idx:X}: {old.decode()} -> {new.decode()}")
            count += 1
            total += 1
            idx += 1
        if count > 0:
            print(f"  {old.decode()}: {count}")

    out = output_path or so_path
    open(out, 'wb').write(data)
    print(f"\nTotal: {total} patches applied to {out}")

    verify = open(out, 'rb').read()
    for ip in [b'103.126.101.8', b'111.170.163.42', b'pay.openxz.cn']:
        c = verify.count(ip)
        if c > 0:
            print(f"WARNING: {ip.decode()} still has {c} occurrences!")
        else:
            print(f"OK: {ip.decode()} removed")

    return total

if __name__ == '__main__':
    if len(sys.argv) < 2:
        print("Usage: python patch_app.py <path_to_app.so> [output]")
        sys.exit(1)
    patch(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)