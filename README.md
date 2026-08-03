# OpenWrite CTF 逆向分析项目

OpenWrite v1.3.2 逆向分析、VIP 验证绕过及二创改造项目。

## 项目结构

```
OpenWrite-CTF-Analysis/
├── README.md              # 项目说明
├── patch/                 # 二进制 Patch 脚本
│   ├── patch_app.py       # app.so IP 地址替换脚本
│   └── patch_config.py    # shared_preferences 配置注入脚本
├── server/                # 本地 HTTP 伪造服务器
│   ├── vip_server.py      # VIP API 伪造响应服务器
│   └── requirements.txt   # 依赖
├── analysis/              # 分析文档
│   ├── REVERSE_ENGINEERING.md  # 逆向分析报告
│   └── VULNERABILITIES.md      # 漏洞分析报告
├── tools/                 # 辅助工具
│   └── string_search.py   # 字符串搜索工具
└── docs/                  # 二次开发文档
    └── MODIFICATION_GUIDE.md   # 二创改造指南
```

## 快速开始

### 1. 环境准备

```bash
# Python 3.8+
pip install -r server/requirements.txt
```

### 2. 启动本地伪造服务器

```bash
python server/vip_server.py
```

服务器将在端口 5000 和 4650 监听，返回伪造的 VIP 激活响应。

### 3. 应用二进制 Patch

```bash
# 将 app.so 中所有 VIP 验证 API 地址替换为本地地址
python patch/patch_app.py <path_to_app.so>
```

### 4. 注入 VIP 配置

```bash
# 修改 shared_preferences.json 添加 VIP 状态
python patch/patch_config.py <path_to_shared_preferences.json>
```

## 核心发现

### VIP 验证机制

应用通过 HTTP API 进行 VIP 验证，API 端点：

| 原始地址 | 端口 | 路径 |
|---------|------|------|
| 103.126.101.8 | 5000 | /faka/api_vip.php |
| 111.170.163.42 | 5000 | /faka/api_vip.php |
| pay.openxz.cn | 5000 | /faka/api_vip.php |
| 103.126.101.8 | 5000 | /faka/vip.php |
| 111.170.163.42 | 5000 | /faka/vip.php |
| pay.openxz.cn | 5000 | /faka/vip.php |
| 111.170.163.42 | 4650 | /api/index.php |

### VIP 关键字段

```json
{
  "is_vip": true,
  "vip_status": "active",
  "vip_is_lifetime": true,
  "vip_days_left": 36500,
  "vip_expire_time": "2099-12-31",
  "is_contributor": true,
  "vip_device_limit": 999,
  "vip_device_count": 1,
  "vip_phone": "13800138000",
  "vip_last_check": "2026-08-03",
  "code": 0,
  "msg": "success"
}
```

## 二创方向

详见 [docs/MODIFICATION_GUIDE.md](docs/MODIFICATION_GUIDE.md)