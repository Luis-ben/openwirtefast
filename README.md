# OpenWrite Rebuild

OpenWrite v1.3.2 重建工程 — 可编译、可编辑的 AI 写作助手。

## 环境要求

- Flutter SDK >= 3.0.0
- Dart SDK >= 3.0.0
- Python 3.8+ (用于 VIP 伪造服务器)

## 快速开始

### 1. 编译运行

```bash
flutter pub get
flutter run -d windows
```

### 2. 启动 VIP 伪造服务器（可选）

```bash
python server/vip_server.py
```

服务器在端口 5000 和 4650 监听，返回伪造的 VIP 激活响应。

### 3. 修改 API 配置

在设置页面中配置：
- **API 地址**: 你的 AI API 端点
- **API Key**: 你的 API 密钥
- **模型**: 使用的 AI 模型

## 项目结构

```
lib/
├── main.dart                    # 入口
├── pages/
│   ├── home_page.dart           # 首页
│   ├── chat_page.dart           # 对话页
│   └── settings_page.dart       # 设置页
├── providers/
│   ├── vip_provider.dart        # VIP 状态管理
│   ├── settings_provider.dart   # 设置管理
│   └── chat_provider.dart       # 对话管理
├── models/
│   └── message.dart             # 消息模型
├── services/
│   └── api_service.dart         # API 服务
└── widgets/
    └── (自定义组件)
server/
├── vip_server.py                # VIP 伪造服务器
└── requirements.txt
patch/
├── patch_app.py                 # 二进制 Patch 工具
└── patch_config.py              # 配置注入工具
```

## 二创修改

所有代码均为可编辑的 Dart 源码，你可以：

1. **修改 UI**: 编辑 `lib/pages/` 下的页面文件
2. **修改 VIP 逻辑**: 编辑 `lib/providers/vip_provider.dart`
3. **添加新功能**: 在 `lib/` 下创建新文件
4. **更换 AI 后端**: 修改 `lib/services/api_service.dart`
5. **自定义主题**: 修改 `lib/main.dart` 中的 `ThemeData`

## VIP 绕过

VIP 验证已在源代码层面移除。`vip_provider.dart` 中 `isVip` 默认返回 `true`。

如需使用本地服务器验证，启动 `server/vip_server.py` 即可。