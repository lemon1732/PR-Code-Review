# PR Code Review

多 Agent 代码审查 CLI 工具。输入一个 GitHub PR 链接，自动对变更代码进行安全、逻辑、风格三个维度的审查，并将结果以 Review 评论的形式发布到 PR 上。

## 功能特性

- **多 Agent 并行审查** — 三个专精 Agent 分别从安全、逻辑、风格维度审查代码
  - **安全 Agent** — SQL 注入、XSS、SSRF、硬编码密钥、权限越界等
  - **逻辑 Agent** — 竞态条件、资源泄漏、类型错误、异步误用、边界情况等
  - **风格 Agent** — 可读性、重复代码、魔术数字、命名规范、代码冗余等
- **自适应策略** — 根据 PR 大小自动选择审查策略
  - **SINGLE_PASS**（小 PR）：一次调用完成全部审查
  - **TWO_PHASE**（大 PR）：先按目录分组扫描标记关键文件，再对关键文件做跨文件专项审查
- **确定性发布** — `--save` + `--from-file` 确保预览和正式发布结果完全一致
- **可配置动作** — 支持 COMMENT / APPROVE / REQUEST_CHANGES
- **项目上下文注入** — 通过 `.pr-review.toml` 自定义审查重点

## 快速开始

### 1. 安装

```bash
pip install .
```

### 2. 配置环境变量

复制 `.env.example` 为 `.env` 并填入 API Key：

```bash
cp .env.example .env
```

```
DEEPSEEK_API_KEY=sk-your-deepseek-api-key   # DeepSeek API 密钥
GITHUB_TOKEN=ghp_your-github-token           # GitHub Personal Access Token
GITHUB_BASE_URL=https://api.github.com        # GitHub API 地址（企业版可修改）
DEEPSEEK_MODEL=deepseek-v4-flash              # DeepSeek 模型名
```

> GitHub Token 需要 `repo` 或 `public_repo` 权限（私有仓库需要 `repo` 权限）。

### 3. 使用

```bash
# 预览审查结果（不发布到 GitHub）
pr-review https://github.com/owner/repo/pull/123 --dry-run

# 预览并保存结果
pr-review https://github.com/owner/repo/pull/123 --dry-run --save

# 从保存的文件重新发布（结果与预览完全一致）
pr-review https://github.com/owner/repo/pull/123 --from-file pr_review_owner_repo_pull_123_20260427_120000.json

# 直接审查并发布到 PR
pr-review https://github.com/owner/repo/pull/123

# 仅运行安全审查和逻辑审查
pr-review https://github.com/owner/repo/pull/123 --agents security,logic

# 请求变更而不是直接评论
pr-review https://github.com/owner/repo/pull/123 --action REQUEST_CHANGES

# 包含 info 级别的建议
pr-review https://github.com/owner/repo/pull/123 --verbose
```

## 参数说明

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `PR_URL` | 必填 | GitHub PR 完整链接 |
| `--agents` | `security,logic,style` | 逗号分隔的 Agent 列表 |
| `--action` | `COMMENT` | 审查动作：COMMENT / APPROVE / REQUEST_CHANGES |
| `--dry-run` | — | 预览结果，不发布到 GitHub |
| `--verbose` | — | 包含 info 级别的评论 |
| `--project-context` | `""` | 可选的项目上下文描述 |
| `--save` | — | 将审查结果保存到 JSON 文件 |
| `--from-file` | — | 从 JSON 文件发布审查，不重新调用 AI |

## 项目上下文（可选）

在项目根目录创建 `.pr-review.toml`，让 Agent 了解你的项目背景：

```toml
[project]
name = "MyApp"
description = "Django REST API backend"
framework = "Django 5.0"

[review]
priorities = ["authentication", "data privacy"]
ignore_patterns = ["migrations/", "tests/"]
```

## 架构

```
PR URL → GitHubClient (获取 diff + 文件内容)
         ↓
    ContextManager (估算 token，选择策略)
         ↓
    ┌─ SINGLE_PASS → Agent.review() ─┐
    │         ↓                       │
    │    Agent 并行审查               │
    │  ┌──────┬──────┬──────┐        │
    │  │安全  │逻辑  │风格  │        │
    │  └──────┴──────┴──────┘        │
    │         ↓                       │
    │   合并结果 → 发布到 PR          │
    └─────────────────────────────────┘

    ┌─ TWO_PHASE                      │
    │  Phase 1: 按目录分组 → 通用扫描  │
    │            标记关键文件           │
    │  Phase 2: Agent 基于             │
    │           diff + Phase 1 结果    │
    │           + 关键文件全文 → 审查   │
    └─────────────────────────────────┘
```

## 开发

```bash
# 安装开发依赖
pip install -e ".[dev]"

# 运行测试
pytest -v

# 带覆盖率
pytest --cov=pr_review -v
```

## 许可

MIT
