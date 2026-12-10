# 每日 AI 新闻助手 Agent（中文说明）

[English](README.md) | 中文

一个 Python Web 应用：每天按你的订阅偏好，自动去取 AI 新闻、筛出相关的内容、写成一份简报，并尝试推送给你。

Agent 通过 OpenAI 兼容的函数调用（function calling）与大模型交互：**调哪个工具、调几次、什么时候停，都由模型自己决定**。代码里没有写死"先抓取、再摘要、再推送"这样的固定流水线，应用只提供工具与循环的出口。

## 直接对照笔试要求

| 要求 | 本仓库的实现 |
| --- | --- |
| 每天自动整理并推送简报 | APScheduler 为每个活跃订阅建一个 cron 任务（用订阅自己的时区）；推送走邮件或 webhook |
| 用户可以按偏好订阅（话题、关键词） | 订阅资料里有 topics、keywords、发送时间、时区、投递渠道，全部注入给模型的提示词 |
| 新闻来源与推送方式自定义 | RSS 源目录可改；搜索用 Tavily（有 key 时），没 key 回退 Google News RSS |
| 至少实现 5 个工具（签名自定） | 共 10 个，题目指定的五个都有，见下方工具集 |
| 技术选型 Python | Python 3.11+，FastAPI |
| 简单前端页面 | 单页原生 JS：填身份、建订阅、改偏好、手动运行、看历史简报与工具调用记录，支持中英切换 |
| 工具调用顺序由 LLM 决定 | LangGraph 状态图：model 节点产出 tool_calls，tools 节点执行，条件边只负责路由 |
| 公开仓库且含 .git 提交历史 | 本仓库 |

## 架构

```text
浏览器
  |
  v
FastAPI 接口 + 静态单页
  |
  +--> SQLite：订阅、简报、每次工具调用记录
  |
  +--> APScheduler：每个活跃订阅一条每日 cron
          |
          v
      AgentService
          |
          v
      AgentRunner（LangGraph 状态图） <----> OpenAI 兼容模型（默认 DeepSeek）
          |
          v
      ToolRegistry（10 个工具）
```

循环实现在 `app/agent/loop.py`，是一张 LangGraph 状态图：

- **model 节点**：把任务、订阅偏好、工具清单交给模型，拿回它想要调用的工具；
- **tools 节点**：只执行模型点名的那几个工具，把结果作为 `role=tool` 消息回填；
- **条件边**：只决定下一步去哪（继续调工具、回模型再想一轮、或结束），不决定调用哪个工具、按什么顺序。

停止条件只有两个：模型不再调用工具，或到达安全轮数上限（默认 14 轮）。

补充一个"完成度保护"：如果题目要求的必要工具还没成功调用过，模型就想收尾，系统会强制它继续用工具并追加一条提醒，最多提醒两次。这里强制的是"必须用工具"，不是"用哪个、按什么顺序"。

## 工具集

题目指定的五个（签名与题目一致）：

```python
list_dir(path)                        # 列出目录内容
read_file(path)                       # 读取文件
search_content(keyword, dir)          # 在目录下按关键词搜索文件内容
write_file(path, content)             # 写入文件
bash(command)                         # 执行 shell 命令
```

业务相关的五个：

```python
list_news_sources()                                   # 列出配置好的 RSS 源
fetch_rss(feed_url, max_items=12)                     # 抓取并解析一个 RSS/Atom 源
search_news(query, max_results=10)                    # 新闻搜索（Tavily 或 Google News RSS）
save_briefing(title, summary, markdown, sources)      # 保存简报，返回 briefing_id
send_notification(briefing_id, subject, body_html)    # 按订阅渠道投递
```

文件类工具的读写范围限制在 `WORKSPACE_ROOT` 内，`.git`、`.env*`、数据库文件、二进制文件、路径穿越都会被拒绝；shell 工具有超时、会剥离凭据类环境变量、拦截破坏性命令。这是一层本地防护，不是操作系统级沙箱。

## 快速开始

需要 Python 3.11 或更高版本。

```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate

pip install -e ".[dev]"
cp .env.example .env      # Windows 用 copy .env.example .env
```

在 `.env` 里填 `DEEPSEEK_API_KEY`，默认走 DeepSeek 的 `deepseek-chat`（OpenAI 兼容接口）。

```bash
uvicorn app.main:app --reload
```

打开 http://localhost:8000 即可使用。如果 Windows 下 pytest 因临时目录权限报错，改用 `python -m pytest -q` 直接调用。

## 主要配置

| 变量 | 作用 | 默认值 |
| --- | --- | --- |
| `LLM_PROVIDER` | `deepseek` 或 `openai` | `deepseek` |
| `DEEPSEEK_API_KEY` | DeepSeek 密钥 | 空 |
| `DEEPSEEK_MODEL` | 模型名 | `deepseek-chat` |
| `AGENT_MAX_STEPS` | 模型与工具的最大轮数 | `14` |
| `TAVILY_API_KEY` | 可选的新闻搜索服务 | 空 |
| `DATABASE_PATH` | SQLite 位置 | `data/app.db` |
| `WORKSPACE_ROOT` | 文件与 shell 工具的根目录 | 项目根 |
| `SCHEDULER_ENABLED` | 是否启用每日 cron | `true` |
| `SMTP_*` | 邮件推送参数 | 空 |
| `DEFAULT_WEBHOOK_URL` | 兜底 webhook | 空 |
| `BASH_ENABLED` / `BASH_TIMEOUT_SECONDS` | shell 工具开关与超时 | `true` / `20` |

没有配置模型密钥时，订阅管理与历史记录仍可正常使用，点"立即运行"会返回明确的配置错误。没有配置推送渠道时，简报照常保存，投递记为跳过。

## 接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/health` | 运行时与模型配置状态 |
| GET | `/api/subscriptions` | 订阅列表 |
| POST | `/api/subscriptions` | 新建订阅 |
| PUT | `/api/subscriptions/{id}` | 修改订阅 |
| DELETE | `/api/subscriptions/{id}` | 删除订阅及其历史 |
| POST | `/api/subscriptions/{id}/run` | 手动触发一次 |
| GET | `/api/subscriptions/{id}/briefings` | 历史简报 |
| GET | `/api/briefings/{id}` | 完整简报与工具调用记录 |

`/docs` 有交互式 OpenAPI 文档。

## 调度与推送

APScheduler 按订阅各自的 IANA 时区，为每个活跃订阅建一条 cron；定时任务与手动运行走同一条 `AgentService.run_new` 路径，不存在两套流程。

推送支持三种选择：不推送、邮件（SMTP）、webhook，或两者都要。webhook 会 POST 一个 JSON，含 `event`、`briefing_id`、`subscription_id`、`subject`、`html`。投递失败不会删除已保存的简报。

## 测试

11 个测试，覆盖订阅与简报的读写、文件/搜索/shell 工具的路径与凭据防护、脚本化假模型的多工具调用、服务层完整跑一遍保存与投递、以及 FastAPI 的创建、运行、历史、详情、删除流程。

重点在于：测试用假模型驱动，验证循环确实是**由模型的工具选择驱动**的，而不是断言一条固定流水线；模型可以按任意顺序调用工具，只要最后保存并尝试投递即可完成。

```bash
python -m pytest -q
python -m ruff check .
```

## Docker

```bash
copy .env.example .env
docker compose up --build
```

compose 会把 SQLite 与生成的 Markdown 挂在 `./data` 下。

## 目录结构

```text
app/
  agent/
    llm.py       OpenAI 兼容的模型适配层
    loop.py      LangGraph 状态图形式的工具循环
    news.py      RSS 与搜索采集
    prompts.py   提示词
    tools.py     工具注册表与实现
  config.py      环境配置
  db.py          SQLite 读写
  main.py        FastAPI 应用与接口
  scheduler.py   每日 cron
  service.py     一次运行的组织
  static/        单页前端
data/
  news_sources.json
tests/
```

## 已知边界

- 调度运行在 Web 进程内（APScheduler），进程不在就不会跑；仓库带 Docker 部署方式，但没有托管到云主机上。
- 推送需要自己配 SMTP 或 webhook 地址，否则只生成简报、不投递。
- 工具层的文件与命令限制是应用内防护，不是操作系统沙箱，不用于隔离不可信输入。
