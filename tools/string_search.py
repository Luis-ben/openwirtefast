"""OpenWrite app.so 字符串搜索工具
在 Dart AOT 快照中搜索关键字符串
"""

import sys
import os


def search_strings(so_path: str, patterns: list):
    """在 app.so 中搜索字符串

    Args:
        so_path: app.so 文件路径
        patterns: 要搜索的字符串列表（bytes 格式）
    """
    if not os.path.exists(so_path):
        print(f"[ERROR] 文件不存在: {so_path}")
        return

    data = open(so_path, 'rb').read()
    print(f"文件大小: {len(data)} bytes ({len(data) / 1024 / 1024:.1f} MB)\n")

    for pattern in patterns:
        count = data.count(pattern)
        if count > 0:
            idx = data.find(pattern)
            print(f"[FOUND] {pattern.decode(errors='replace')}: {count} 处")
            print(f"        首次出现: 0x{idx:X} ({idx})")
            # 显示上下文
            start = max(0, idx - 20)
            end = min(len(data), idx + len(pattern) + 40)
            context = data[start:end].decode('utf-8', errors='replace')
            context = ''.join(c if c.isprintable() else '.' for c in context)
            print(f"        上下文: ...{context}...\n")
        else:
            print(f"[NONE]  {pattern.decode(errors='replace')}: 未找到\n")


def main():
    vip_patterns = [
        b'is_vip',
        b'vip_status',
        b'vip_is_lifetime',
        b'vip_days_left',
        b'vip_expire_time',
        b'vip_device_limit',
        b'vip_device_count',
        b'vip_phone',
        b'vip_last_check',
        b'need_vip',
        b'is_contributor',
        b'api_vip.php',
        b'vip.php',
        b'member_type',
        b'api_key',
        b'openwrite',
    ]

    if len(sys.argv) < 2:
        print("用法: python string_search.py <path_to_app.so> [pattern1 pattern2 ...]")
        print("示例: python string_search.py app.so")
        print("示例: python string_search.py app.so is_vip api_key\n")
        print("默认搜索 VIP 相关字符串:\n")
        for p in vip_patterns:
            print(f"  - {p.decode()}")
        sys.exit(1)

    so_path = sys.argv[1]

    if len(sys.argv) > 2:
        patterns = [s.encode() for s in sys.argv[2:]]
    else:
        patterns = vip_patterns

    search_strings(so_path, patterns)


if __name__ == '__main__':
    main()