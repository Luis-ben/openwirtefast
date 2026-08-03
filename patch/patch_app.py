"""OpenWrite app.so 二进制 Patch 工具
将 VIP 验证 API 地址替换为本地地址 (127.0.0.1)
"""

import sys
import os


def patch_app_so(so_path: str, output_path: str = None) -> int:
    """Patch app.so 中的 IP 地址

    Args:
        so_path: app.so 文件路径
        output_path: 输出路径，默认覆盖原文件

    Returns:
        补丁数量
    """
    if not os.path.exists(so_path):
        print(f"[ERROR] 文件不存在: {so_path}")
        return -1

    if output_path is None:
        output_path = so_path

    data = bytearray(open(so_path, 'rb').read())

    patches = [
        (b'103.126.101.8', b'127.0.0.1' + b'\x00' * 4),
        (b'111.170.163.42', b'127.0.0.1' + b'\x00' * 5),
        (b'pay.openxz.cn', b'127.0.0.1' + b'\x00' * 4),
    ]

    total = 0
    for old, new in patches:
        assert len(old) == len(new), f"长度不匹配: {len(old)} != {len(new)}"
        idx = 0
        count = 0
        while True:
            idx = data.find(old, idx)
            if idx == -1:
                break
            data[idx:idx + len(old)] = new
            print(f"  [PATCH] 0x{idx:X}: {old.decode()} -> {new.decode(errors='replace')}")
            count += 1
            total += 1
            idx += len(old)
        print(f"  {old.decode()}: {count} 处")

    open(output_path, 'wb').write(data)
    print(f"\n总计: {total} 处补丁")
    return total


def main():
    if len(sys.argv) < 2:
        print("用法: python patch_app.py <path_to_app.so> [output_path]")
        print("示例: python patch_app.py app.so app_patched.so")
        sys.exit(1)

    so_path = sys.argv[1]
    output_path = sys.argv[2] if len(sys.argv) > 2 else None
    patch_app_so(so_path, output_path)


if __name__ == '__main__':
    main()