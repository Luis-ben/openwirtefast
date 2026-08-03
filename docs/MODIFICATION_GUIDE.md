# OpenWrite 二创改造指南

## 改造方向

### 1. 移除 VIP 验证 (推荐优先)

**方案 A**: 修改 Dart 代码逻辑，移除 VIP 检查
- 使用 `patch/patch_app.py` 将 API 地址指向本地
- 运行 `server/vip_server.py` 伪造 VIP 响应
- 或直接在 app.so 中将 `is_vip` 检查逻辑 NOP 掉

**方案 B**: 修改 shared_preferences 配置
- 使用 `patch/patch_config.py` 注入 VIP 配置
- 应用启动时自动读取本地 VIP 状态

### 2. 替换 API 后端

将 VIP 验证切换到自己的服务器：
1. 修改 app.so 中的 API 地址
2. 部署自己的 VIP 验证服务器
3. 可自定义 VIP 策略和用户管理

### 3. 深度定制

#### 3.1 修改 Flutter UI
- 反编译 app.so 修改 Dart 代码
- 或替换 flutter_assets 中的资源文件
- 修改应用图标、主题、布局

#### 3.2 替换 AI 模型
- 修改 `flutter.llm_base_url` 配置
- 支持自定义 OpenAI 兼容 API
- 可接入本地模型 (Ollama, vLLM 等)

#### 3.3 添加新功能
- 基于 Dart AOT 插桩技术
- 或通过 DLL 注入扩展功能
- 添加自定义技能、模板

## 开发环境搭建

### 必要条件

```bash
# Python 3.8+ 用于运行 Patch 和服务器脚本
# Flutter SDK (如需重新编译)
# 二进制编辑器 (如 HxD, 010 Editor)
# 反汇编工具 (如 IDA Pro, Ghidra)
```

### 推荐工作流

1. **分析阶段**: 使用 `tools/string_search.py` 探索二进制
2. **Patch 阶段**: 使用 `patch/patch_app.py` 修改二进制
3. **测试阶段**: 使用 `server/vip_server.py` 伪造服务器
4. **验证阶段**: 运行 OpenWrite.exe 确认修改生效
5. **迭代阶段**: 重复以上步骤进行深度定制

## 技术参考

### Dart AOT 快照格式
- 快照类型: `product no-code_comments dwarf_stack_traces_mode dedup_instructions x64 windows no-compressed-pointers`
- 字符串编码: UTF-8
- 整数编码: smi (value << 1)

### 关键偏移量
- `is_vip` 字符串: 0x25C8D0
- `api_key` 参数: 0x236E77 (4处)
- `member_type=openwrite`: 0x268B6C
- API 端点: 分布在 0x22FFA7-0x45B257 范围

## 注意事项

1. 修改 app.so 后需重新签名 (如需要)
2. 备份原始文件以便回滚
3. 部分修改可能需要重启应用
4. 多次 Patch 后需校验文件完整性