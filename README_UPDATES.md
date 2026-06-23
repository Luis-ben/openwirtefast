# 🚀 Booker AI - 方案C混合架构更新

## 📦 本次更新 (2026-06-14)

### ✅ 核心功能升级

#### 1. 拆书引擎 - 方案C混合架构
- **三层架构**: 代码预处理 → AI理解 → RAG持久化
- **智能策略**: 自动检测模型能力（8K-1M上下文）
- **超大文本**: 支持几百万字小说拆书
- **实时进度**: WebSocket推送拆书进度

#### 2. 代码预处理层
- **模型检测**: 自动识别20+种模型上下文窗口
- **启发式提取**: 人物/关键词/事件候选
- **智能去重**: 减少30%+冗余数据
- **代码统计**: 字数/对话占比/句长等

#### 3. RAG检索优化
- **场景1**: 拆书报告 → 直接SQL（快速完整）
- **场景2**: 对话查询 → RAG检索（语义理解）
- **场景3**: 写作辅助 → RAG+SQL混合（最优效果）

---

## 🎯 使用指南

### 快速开始（更新后）

```bash
# 1. 安装依赖（如已安装可跳过）
.\scripts\install.ps1

# 2. 启动服务
.\scripts\dev.ps1

# 3. 访问应用
# 前端: http://localhost:5174
# 后端: http://localhost:8010/docs
```

### 拆书流程（新特性）

#### 方式1: WebSocket实时进度（推荐）
```javascript
// 前端代码示例
const ws = new WebSocket('ws://localhost:8010/ws/books/1/analyze');

ws.send(JSON.stringify({
  mode: 'auto',  // auto | long_context | layered
  depth: 'standard'  // fast | standard | deep
}));

ws.onmessage = (event) => {
  const data = JSON.parse(event.data);
  if (data.type === 'progress') {
    console.log(`${data.percent}%: ${data.message}`);
  } else if (data.type === 'completed') {
    console.log('拆书完成！', data.result);
  }
};
```

#### 方式2: HTTP轮询
```bash
# 触发拆书
POST /api/books/1/analyze?mode=auto&depth=standard

# 轮询进度
GET /api/jobs/{job_id}
```

### 智能策略说明

| 文本大小 | 模型能力 | 自动策略 | 分块大小 |
|---------|---------|---------|---------|
| < 8K字 | 任意 | 一次处理 | 不分块 |
| 8K-100K字 | 长上下文(100K+) | long_context | 12K字符/块 |
| > 100K字 | 任意 | layered递归 | 2.4K-4.8K/块 |
| 几百万字 | 任意 | layered递归 | 动态调整 |

### RAG查询示例

#### 场景1: 生成拆书报告（SQL直查）
```python
from backend.app.book_reports import export_book_report_markdown

report_path = export_book_report_markdown(session, book_id=1, output_dir=Path("reports"))
# 输出: reports/书名_拆书报告.md
```

#### 场景2: 用户问答（RAG检索）
```python
from backend.app.rag_scenarios import query_book_knowledge

result = await query_book_knowledge(
    session, 
    book_id=1,
    user_question="主角有什么特殊能力？"
)
print(result['answer'])
# 基于向量检索+结构化数据的回答
```

#### 场景3: 写作辅助（RAG+SQL混合）
```python
from backend.app.rag_scenarios import query_writing_context

context = await query_writing_context(
    session,
    project_id=1,
    current_chapter=10,
    writing_goal="林漱发现铜钱的秘密"
)
# 返回相关记忆、人物状态、开放伏笔
```

---

## 📊 性能优化

### 代码预处理优势
- ✅ 减少AI调用次数
- ✅ 提供高质量候选
- ✅ 智能去重合并
- ✅ 统计数据补充

### 支持的模型
| 模型 | 上下文窗口 | 自动识别 |
|------|-----------|---------|
| GPT-4o | 128K | ✅ |
| Claude-3 | 200K | ✅ |
| Gemini-1.5-Pro | 1M | ✅ |
| GPT-3.5-turbo | 16K | ✅ |
| 其他OpenAI兼容 | 8K默认 | ✅ |

---

## 🔧 配置说明

### .env 配置
```env
# 模型配置
OPENAI_BASE_URL=https://api.openai.com/v1
OPENAI_API_KEY=your_key
CHAT_MODEL=gpt-4o-mini
EMBEDDING_MODEL=text-embedding-3-small

# 拆书策略（可选）
BOOK_ANALYSIS_MODE=auto  # auto | long_context | layered
BOOK_ANALYSIS_DEPTH=standard  # fast | standard | deep
BOOK_ANALYSIS_CHUNK_CHARS=3200
BOOK_ANALYSIS_PARALLEL_CHUNKS=2
```

### 拆书参数说明

#### mode（处理模式）
- `auto`: 自动选择（推荐）
- `long_context`: 长上下文模式（适合长上下文模型）
- `layered`: 分层递归（适合超大文本）

#### depth（分析深度）
- `fast`: 快速模式（3.6K字符/块，适合预览）
- `standard`: 标准模式（3.2K字符/块，平衡质量和速度）
- `deep`: 深度模式（2.4K字符/块，最高质量）

---

## 📁 新增文件

```
backend/app/
├── analyzer_helpers.py      # 代码预处理工具（新增）
└── rag_scenarios.py         # RAG场景示例（新增）

data/uploads/
└── stress_novel_200k.txt    # 测试数据（新增）

根目录/
├── IMPLEMENTATION_SUMMARY.md  # 实施总结（新增）
├── COMPLETION_REPORT.md       # 完成报告（新增）
└── README_UPDATES.md          # 本文件（新增）
```

---

## 🎓 技术亮点

### 1. 智能模型检测
```python
# 自动识别模型能力
context_size = detect_model_context_window(llm)
# gpt-4o → 128K
# claude-3 → 200K
# gemini-1.5-pro → 1M
```

### 2. 启发式候选提取
```python
# 为AI提供高质量候选
hints = extract_heuristic_hints(text)
# 人物候选: ['林漱', '许晚', ...]
# 关键词: ['旧街', '铜钱', '巡夜司', ...]
# 事件候选: ['林漱发现铜钱会发光', ...]
```

### 3. 智能去重
```python
# 合并重复提取
dedup = deduplicate_extractions(chunk_results)
# 3个chunk提到'林漱' → 合并为1个，保留最详细描述
```

---

## ⚠️ 注意事项

1. **首次使用**: 建议用小说（< 10万字）测试
2. **API配额**: 大文本拆书会消耗较多tokens
3. **时间预估**: 
   - 10万字: 约5-10分钟（standard模式）
   - 50万字: 约20-40分钟
   - 100万字: 约40-80分钟
4. **模型选择**: 推荐使用gpt-4o-mini或更高版本

---

## 🐛 故障排查

### Q: 拆书进度卡住不动？
A: 检查API Key是否有效，网络是否通畅。可查看后端日志：
```bash
# 查看后端日志
.\scripts\dev.ps1
# 或直接运行
uvicorn backend.app.main:app --reload
```

### Q: 提示"模型上下文不足"？
A: 
1. 自动模式会自动调整，无需担心
2. 手动指定 `mode=layered` 强制分层处理

### Q: 拆书质量不理想？
A: 尝试调整参数：
```bash
# 提高质量
POST /api/books/1/analyze?mode=auto&depth=deep

# 加快速度
POST /api/books/1/analyze?mode=auto&depth=fast
```

---

## 🚀 下一步

### 即将推出
- [ ] 前端图表可视化（ECharts）
- [ ] 更多平台趋势抓取（晋江、掌阅、七猫）
- [ ] 拆书结果缓存
- [ ] 批量拆书队列

### 长期规划
- [ ] 分布式拆书处理
- [ ] 自定义分析器插件
- [ ] 多用户协作拆书

---

## 📞 技术支持

- 文档: `IMPLEMENTATION_SUMMARY.md`, `COMPLETION_REPORT.md`
- 测试: `backend/tests/test_analyzer.py`
- 示例: `backend/app/rag_scenarios.py`

---

**享受全新的拆书体验！** 🎉
