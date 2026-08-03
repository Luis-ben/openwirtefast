"""Inject VIP configuration into shared_preferences.json"""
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

def inject(config_path: str, output_path: str = None) -> bool:
    if not os.path.exists(config_path):
        print(f"[ERROR] File not found: {config_path}")
        return False

    with open(config_path, 'r', encoding='utf-8') as f:
        config = json.load(f)

    for key, value in VIP_CONFIG.items():
        config[key] = value
        print(f"  [INJECT] {key}: {value}")

    out = output_path or config_path
    with open(out, 'w', encoding='utf-8') as f:
        json.dump(config, f, ensure_ascii=False, separators=(',', ':'))

    print(f"\nInjected {len(VIP_CONFIG)} VIP keys into {out}")
    return True

if __name__ == '__main__':
    if len(sys.argv) < 2:
        print("Usage: python patch_config.py <path_to_shared_preferences.json> [output]")
        sys.exit(1)
    inject(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)