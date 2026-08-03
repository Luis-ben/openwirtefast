"""OpenWrite shared_preferences.json VIP 配置注入工具
向配置文件中添加 VIP 激活状态字段
"""

import json
import sys
import os


VIP_CONFIG = {
    "flutter.is_vip": True,
    "flutter.vip_status": "active",
    "flutter.vip_is_lifetime": True,
    "flutter.vip_days_left": 36500,
    "flutter.vip_expire_time": "2099-12-31",
    "flutter.is_contributor": True,
}


def inject_vip_config(config_path: str, output_path: str = None) -> bool:
    """向 shared_preferences.json 注入 VIP 配置

    Args:
        config_path: shared_preferences.json 路径
        output_path: 输出路径，默认覆盖原文件

    Returns:
        是否成功
    """
    if not os.path.exists(config_path):
        print(f"[ERROR] 文件不存在: {config_path}")
        return False

    if output_path is None:
        output_path = config_path

    with open(config_path, 'r', encoding='utf-8') as f:
        config = json.load(f)

    for key, value in VIP_CONFIG.items():
        config[key] = value
        print(f"  [INJECT] {key}: {value}")

    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(config, f, ensure_ascii=False, separators=(',', ':'))

    print(f"\n已注入 {len(VIP_CONFIG)} 个 VIP 配置项")
    return True


def main():
    if len(sys.argv) < 2:
        print("用法: python patch_config.py <path_to_shared_preferences.json> [output_path]")
        print("示例: python patch_config.py shared_preferences.json")
        sys.exit(1)

    config_path = sys.argv[1]
    output_path = sys.argv[2] if len(sys.argv) > 2 else None
    inject_vip_config(config_path, output_path)


if __name__ == '__main__':
    main()