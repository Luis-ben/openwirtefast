# OpenWrite CTF 逆向分析项目

## 项目状态

| 项目 | 状态 |
|------|------|
| 逆向分析 | ✅ 完成 |
| VIP 验证绕过 | ✅ 完成 |
| 二进制 Patch | ✅ 完成 |
| 本地服务器 | ✅ 完成 |
| GitHub 上传 | ✅ 完成 |

## 补丁说明

### 2026-08-03 - 完整补丁 (第2版)

**修复**: 重写 URL 替换逻辑，替换完整 URL 而非仅 IP 部分

**已替换的 URL (19处)**:

| 原始 URL | 替换为 |
|---------|--------|
| http://103.126.101.8:5000/faka/api_vip.php | http://127.0.0.1:5000/faka/api_vip.php?x=1 |
| http://111.170.163.42:5000/faka/api_vip.php | http://127.0.0.1:5000/faka/api_vip.php?xx=1 |
| http://pay.openxz.cn/faka/api_vip.php | http://127.0.0.1:5000/faka/api_vip.ph |
| http://103.126.101.8:5000/faka/vip.php | http://127.0.0.1:5000/faka/vip.php?xxx |
| http://111.170.163.42:5000/faka/vip.php | http://127.0.0.1:5000/faka/vip.php?xxxx |
| http://pay.openxz.cn/faka/vip.php | http://127.0.0.1:5000/faka/vip.ph |
| 公告/更新检查 (6处) | http://127.0.0.1:4650/api/... |
| 定价 (1处) | http://127.0.0.1:3000/api/pricing?xx=1 |
| 其他片段 (3处) | http://127.0.0.1:5000/... |

**验证**: 所有原始 IP 已完全移除，127.0.0.1 出现 19 次

## 使用方式

1. 启动 VIP 伪造服务器: `python server/vip_server.py`
2. 运行 OpenWrite.exe
3. 所有 VIP 验证将自动通过本地服务器