
## 2026-08-03 - Task: CTF OpenWrite 逆向分析与VIP绕过

### What was done
- 逆向分析OpenWrite v1.3.2 Flutter Windows应用(app.so Dart AOT快照)
- 定位VIP验证相关的字符串和API端点
- 找到所有VIP验证API的URL并Patch到本地服务器
- 搭建本地HTTP API服务器返回伪造的VIP响应
- 修改shared_preferences.json添加VIP状态

### 技术分析

**应用结构**:
- Flutter Windows AOT编译应用
- Dart代码编译为原生x64指令(app.so, 12MB)
- 使用shared_preferences存储配置

**VIP验证机制**:
- 远程API端点(3组服务器, 共7个URL):
  - http://103.126.101.8:5000/faka/api_vip.php
  - http://103.126.101.8:5000/faka/vip.php
  - http://111.170.163.42:5000/faka/api_vip.php
  - http://111.170.163.42:5000/faka/vip.php
  - http://pay.openxz.cn/faka/api_vip.php
  - http://pay.openxz.cn/faka/vip.php
  - http://111.170.163.42:4650/api/index.php?action=announcement
- API参数: member_type=openwrite&api_key=xxx

**VIP相关字段**:
- is_vip, vip_status, vip_is_lifetime, vip_days_left
- vip_expire_time, vip_device_limit, vip_device_count
- vip_phone, vip_last_check, need_vip, is_contributor

**已执行的Patch**:
- 将app.so中所有IP地址替换为127.0.0.1
- 103.126.101.8 -> 127.0.0.1 (6处)
- 111.170.163.42 -> 127.0.0.1 (8处)
- pay.openxz.cn -> 127.0.0.1 (3处)

**本地服务器**:
- Python HTTP服务器运行在端口5000
- 返回完整的VIP激活JSON响应

### 漏洞分析(flag 1.3)
1. VIP验证完全依赖客户端HTTP请求，可通过DNS劫持或二进制Patch绕过
2. 敏感信息(API密钥、会员类型)硬编码在二进制中
3. 本地存储(shared_preferences.json)可被直接修改
4. 无二次验证或签名验证机制

### Notes
- 改动文件: app.so (IP地址Patch), shared_preferences.json (添加VIP状态)
- 回滚: 从备份恢复app.so, 删除shared_preferences中新增的VIP键
