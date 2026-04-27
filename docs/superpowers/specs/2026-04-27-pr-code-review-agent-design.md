# PR Code Review Agent — 设计文档

## 1. 概述

一个 CLI 工具，输入 GitHub PR 链接，自动多维度审查代码变更，输出结构化审查意见并作为 Review 提交到 PR 上。

## 2. 架构

### 2.1 整体数据流

```
用户输入 PR 链接
    ↓
① 解析 PR 信息（owner/repo/pull_number、作者、标题、变更文件列表）
    ↓
② 拉取 PR diff（哪些行新增、删除、修改）+ 变更文件列表
    ↓
③ 读取每个变更文件的完整上下文（整文件内容，不只看 diff 行）
    ↓
④ Orchestrator 并行分发 diff + 完整上下文到各 Agent
    ↓
    ┌────────────────┬────────────────┬────────────────┐
    │ Security       │ Logic          │ Style          │
    │ Agent          │ Agent          │ Agent          │
    └───────┬────────┴───────┬────────┴───────┬────────┘
    └───────┴───────────────┴───────────────┘
             逐文件分析，生成审查意见
    ↓
⑤ 汇总 & 去重 & 分级（critical/high/medium/low/info）
    ↓
⑥ 提交 PR Review (GitHub API)
    ↓
   终端输出审查摘要
```

**关键设计决策：** 完整文件上下文通过 GitHub Contents API 或 raw URL 拉取。对于超大文件，保留变更行前后各 N 行代码，而非全量发送，以控制 token 消耗。

### 2.2 模块结构

```
pr-review/
├── pr_review/
│   ├── __init__.py
│   ├── cli.py                 # click CLI 入口
│   ├── github_client.py        # GitHub API 交互
│   ├── deepseek_client.py      # DeepSeek API 调用封装
│   ├── orchestrator.py         # 分发 + 汇总
│   └── agents/
│       ├── __init__.py
│       ├── base.py             # Agent 基类
│       ├── security.py         # 安全审查 Agent
│       ├── logic.py            # 逻辑审查 Agent
│       └── style.py            # 风格审查 Agent
├── pyproject.toml
└── .env.example
```

## 3. CLI 设计

```bash
# 基本用法
pr-review https://github.com/owner/repo/pull/123

# 指定 Agent
pr-review https://github.com/owner/repo/pull/123 --agents security,logic

# 指定 Review 动作
pr-review https://github.com/owner/repo/pull/123 --action request-changes

# 仅本地预览
pr-review https://github.com/owner/repo/pull/123 --dry-run
```

| 参数 | 说明 | 默认值 |
|------|------|--------|
| `PR_URL` | PR 链接（位置参数） | 必填 |
| `--agents` | 指定运行的 agent | `security,logic,style` |
| `--action` | Review 动作标记 | `comment` |
| `--dry-run` | 仅终端输出，不提交 | `false` |

## 4. Agent 设计

### 4.1 基类 (base.py)

```python
class BaseAgent:
    name: str
    async def review(self, diff: str, pr_meta: dict) -> AgentResult: ...
```

每个 Agent 接收完整 diff + PR 元信息，返回统一结构的结果。

### 4.2 审查维度

| Agent | 审查重点 |
|-------|----------|
| **Security** | SQL注入、XSS、命令注入、路径遍历、硬编码密钥、认证缺陷、不安全的反序列化 |
| **Logic** | 算法正确性、边界条件、空指针、竞态条件、错误处理、状态机覆盖 |
| **Style** | 命名规范、代码重复、函数长度、代码可读性、惯用法、注释质量 |

### 4.3 Agent 结果格式

每个 Agent 输出的统一 JSON 结构：

```json
{
  "agent": "security",
  "summary": "发现 2 个问题",
  "grade": "needs-fix",
  "comments": [
    {
      "severity": "high",
      "path": "src/app.py",
      "line": 42,
      "message": "用户输入直接拼接到 SQL 查询，存在注入风险",
      "suggestion": "使用参数化查询"
    }
  ]
}
```

`severity`: `critical` / `high` / `medium` / `low` / `info`

## 5. DeepSeek API 集成

### 5.1 Prompt 策略

每个 Agent 使用独立的 system prompt，定位审查维度。统一使用 DeepSeek 的 `deepseek-chat` 模型，通过 function calling 或 JSON mode 确保结构化输出。

### 5.2 并行调用

三个 Agent 通过 `asyncio.gather` 并行调用 DeepSeek API，整体延迟由最慢的 Agent 决定。

### 5.3 跨 Agent Prompt 协调

每个 Agent 的 prompt 中包含统一的输出格式要求，确保结果可汇总。同时要求 Agent 在发现跨文件问题时明确标注关联文件路径。

## 6. GitHub API 集成

### 6.1 操作

1. `GET /repos/{owner}/{repo}/pulls/{pull_number}` — 获取 PR 元信息（标题、描述、作者、文件列表）
2. `GET /repos/{owner}/{repo}/pulls/{pull_number}/files` — 获取变更文件列表及 diff
3. `GET /repos/{owner}/{repo}/contents/{path}?ref={branch}` — 获取每个变更文件的完整内容（或通过 raw.githubusercontent.com 直接拉取）
4. `POST /repos/{owner}/{repo}/pulls/{pull_number}/reviews` — 提交 Review（含多条意见 + 总评）

### 6.2 认证

使用 GitHub Personal Access Token (PAT)，通过 `GITHUB_TOKEN` 环境变量传入。

## 7. 上下文管理策略

### 7.1 文件上下文获取

- 通过 GitHub Contents API 获取每个变更文件的完整内容
- 对于超大文件（超过上下文预算），保留变更行前后各 N 行作为上下文
- 二进制文件、图片等不可读文件跳过

### 7.2 大 PR 处理策略

按总上下文大小分三种模式，自动切换：

| 模式 | 条件 | 策略 |
|------|------|------|
| **单次全量** | 所有变更 diff + 文件上下文 ≤ 模型窗口 | 一次性发给 Agent，效果最好 |
| **逐文件分批** | 总 diff 超窗口但单个文件不超 | 每个 Agent 按文件逐批处理，Orchestrator 累积结果 |
| **两阶段审查** | 文件数多或文件超大 | 阶段 1：逐文件独立审查（并行）。阶段 2：基于阶段 1 结果做跨文件一致性检查 |

### 7.3 跨文件关联审查

- 解析变更文件的 import/require 语句，构建文件依赖图
- 同一依赖组内的文件优先放在同一批审查
- Agent 在审查结果中标注跨文件问题的关联文件

### 7.4 项目上下文感知

通过两种方式提供项目背景信息：

**自动扫描（无需配置）：**
- 读取 `pyproject.toml` / `requirements.txt` / `package.json` 识别技术栈
- 分析项目目录结构了解模块划分

**配置文件 `.pr-review.toml`（可选）：**
```toml
[project]
name = "order-service"
description = "电商订单系统，核心业务涉及订单创建、支付、退款"
framework = "FastAPI"

[review]
priorities = ["事务一致性", "支付相关逻辑的边界情况", "敏感信息日志"]
ignore_patterns = ["*.generated.py", "migrations/*"]
```

- 只有需要时才创建配置文件，不放也能工作
- 配置内容会注入到每个 Agent 的 system prompt 中

## 8. 错误处理

| 场景 | 行为 |
|------|------|
| GitHub API 404 | 提示 PR 不存在 |
| GitHub API 403 | 提示 token 权限不足 |
| DeepSeek API 失败 | 单个 Agent 失败不影响其他，最终标注失败原因 |
| 全部 Agent 失败 | 退出并报错 |
| 空 diff | 提示无变更可审查 |
| diff 过大 | 自动切换分批/两阶段模式 |
| 网络超时 | 自动重试 2 次 + 指数退避 |

## 9. 配置

通过 `.env` 或环境变量：

```
DEEPSEEK_API_KEY=sk-xxx
GITHUB_TOKEN=ghp_xxx
GITHUB_BASE_URL=https://api.github.com    # 可选，支持 GitHub Enterprise
DEEPSEEK_MODEL=deepseek-chat               # 可选，默认 deepseek-chat
```

## 10. 降低误报率

### 10.1 触发因素

代码审查中模型常见的误报类型：
- 无中生有：认为"潜在问题"但实际是正确用法
- 过度风格化：偏离项目约定的风格建议
- 框架误解：不熟悉特定框架的模式，提出不合理的修改建议

### 10.2 缓解策略

- **Prompt 约束**：要求 Agent 只有 80% 以上把握时才报问题，不确定性大的标注为 `info`
- **级别过滤**：`info` 级别的问题默认不提交到 PR，只在 `--verbose` 下显示
- **项目上下文注入**：配置文件中的项目描述帮助 Agent 理解业务逻辑，减少框架误判
- **用户 review 机制**：`--dry-run` 模式下预览审查结果，确认后再提交

## 11. 非目标（YAGNI）

- 不支持 Web UI / Web 服务
- 不支持自动 Approve/Reject（只提交 COMMENT）
- 不集成 CI/CD（纯 CLI）
- 不支持针对用户自定义规则扩展（初期）
- 不支持多语言审查以外的文件类型过滤
