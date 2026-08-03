# OpenWrite v1.3.2 逆向分析报告

## 应用概述

| 项目 | 描述 |
|------|------|
| 应用名称 | OpenWrite |
| 版本 | v1.3.2 |
| 平台 | Windows x64 |
| 框架 | Flutter (Dart AOT) |
| 主二进制 | app.so (12MB Dart AOT 快照) |
| 入口 | OpenWrite.exe (Flutter 引擎加载器) |

## 文件结构

```
OpenWrite-v1.3.2-windows-x64/
├── OpenWrite.exe                          # 应用入口 (100KB)
├── flutter_windows.dll                    # Flutter 引擎 (20MB)
├── desktop_drop_plugin.dll               # 拖拽插件
├── permission_handler_windows_plugin.dll  # 权限插件
├── url_launcher_windows_plugin.dll        # URL 启动插件
├── native_assets.json                     # 原生资源清单
└── data/
    ├── app.so                             # Dart AOT 编译快照 (12MB)
    ├── icudtl.dat                         # ICU 数据
    └── flutter_assets/                    # Flutter 资源
        ├── AssetManifest.bin
        ├── AssetManifest.bin.json
        ├── FontManifest.json
        ├── NOTICES
        └── assets/                        # 图片资源
```

## Dart AOT 快照分析

`app.so` 是一个 Dart AOT (Ahead-of-Time) 编译快照，包含：

- **虚拟机快照**: Dart VM 初始化数据
- **隔离区快照**: 应用 Dart 代码编译后的原生指令和数据
- **编译配置**: `product no-code_comments dwarf_stack_traces_mode dedup_instructions x64 windows no-compressed-pointers`

### 字符串存储

Dart 字符串在 AOT 快照中以 UTF-8 编码存储，包含：
- 对象头 (压缩指针): 4 bytes
- 哈希值: 4 bytes
- 长度 (smi 编码): 4 bytes
- 字符串数据: N bytes UTF-8

## VIP 验证系统

### 架构

```
用户操作 -> 应用检查 is_vip -> VIP? -> 是: 允许访问
                                    |
                                    否: HTTP GET api_vip.php
                                         |
                                         远程服务器验证
                                         |
                                    返回 JSON {is_vip, vip_status, ...}
```

### API 端点

| 服务器 | 端口 | 路径 | 用途 |
|--------|------|------|------|
| pay.openxz.cn | 5000 | /faka/api_vip.php | VIP 状态查询 |
| 103.126.101.8 | 5000 | /faka/api_vip.php | VIP 状态查询(备用) |
| 111.170.163.42 | 5000 | /faka/api_vip.php | VIP 状态查询(备用) |
| pay.openxz.cn | 5000 | /faka/vip.php | VIP 激活 |
| 103.126.101.8 | 5000 | /faka/vip.php | VIP 激活(备用) |
| 111.170.163.42 | 5000 | /faka/vip.php | VIP 激活(备用) |
| 111.170.163.42 | 4650 | /api/index.php | 公告/更新检查 |

### API 参数

```
GET /faka/api_vip.php?member_type=openwrite&api_key={key}
```

### 响应格式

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

### 关键字符串

| 字符串 | 用途 |
|--------|------|
| `is_vip` | VIP 状态标志 |
| `vip_status` | VIP 状态 (active/inactive) |
| `vip_is_lifetime` | 终身 VIP 标志 |
| `vip_days_left` | 剩余天数 |
| `vip_expire_time` | 过期时间 |
| `vip_device_limit` | 设备限制数 |
| `vip_device_count` | 当前设备数 |
| `vip_phone` | 绑定手机号 |
| `vip_last_check` | 最后检查时间 |
| `need_vip` | 需要 VIP 标志 |
| `is_contributor` | 贡献者标志 |
| `member_type=openwrite` | 会员类型参数 |
| `api_key` | API 密钥参数 |
| `no_available_key` | 无可用密钥 |
| `bad response` | 响应错误 |

## 本地配置

应用使用 Flutter `shared_preferences` 插件，配置文件位于：

```
%APPDATA%/com.openwrite/OpenWrite/shared_preferences.json
```

关键配置项：

| 键 | 用途 |
|---|------|
| `flutter.api_key` | OpenAI API 密钥 |
| `flutter.llm_base_url` | API 基础 URL |
| `flutter.model` | 模型名称 |
| `flutter.is_connected` | 连接状态 |
| `flutter.device_id` | 设备 UUID |