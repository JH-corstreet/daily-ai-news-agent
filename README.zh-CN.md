# 每日 AI 新闻助手 Agent（中文说明）

[English](README.md) | 中文

一个 Python Web 应用：每天按你的订阅偏好自动取 AI 新闻、筛出相关的、写成简报并尝试推送。

Agent 通过函数调用（function calling）与大模型交互，**调哪个工具、调几次、什么时候停都由模型决定**。代码里没有写死"抓取→摘要→推送"的固定流水线，应用只提供工具和循环的出口。

## 对照笔试要求

| 要求                 | 实现                                                       |
| -------------------- | ---------------------------------------------------------- |
| 每天自动整理并推送   | APScheduler 每日 cron；推送走邮件或 webhook                |
| 按偏好订阅           | 订阅里存话题、关键词、时间、时区、渠道                     |
| 来源自定义           | RSS 源目录可改；搜索用 Tavily，无 key 退回 Google News RSS |
| 至少 5 个工具        | 共 10 个，题目指定的五个都有                               |
| 技术选型 Python      | Python 3.11+，FastAPI                                      |
| 简单前端页面         | 单页：建订阅、改偏好、手动跑、看历史与调用记录             |
| 顺序由 LLM 决定      | LangGraph 状态图，条件边只做路由                           |
| 公开仓库含 .git 历史 | 本仓库                                                     |

## 架构

```text
浏览器
  |
  v
FastAPI + 静态单页
  |
  +--> SQLite：订阅 / 简报 / 工具调用记录
  |
  +--> APScheduler：每个活跃订阅一条 cron
          |
          v
      AgentService
          |
          v
      AgentRunner（LangGraph） <--> 模型（默认 DeepSeek）
          |
          v
      ToolRegistry（10 个工具）
```

循环在 `app/agent/loop.py`，是一张 LangGraph 状态图：

- **model 节点**：把任务、订阅偏好、工具清单交给模型，拿回它要调的工具；
- **tools 节点**：只执行模型点名的调用，结果作为 `role=tool` 消息回填；
- **条件边**：只决定下一步去哪（继续调工具、回模型再想、或结束）。

停止条件只有两个：模型不再调用工具，或到达轮数上限（默认 14 轮）。

另有一层"完成度保护"：题目要求的必要工具还没成功调用过，模型就想收尾时，系统强制它继续用工具并补一条提醒，最多两次。强制的是"必须用工具"，不是"用哪个、什么顺序"。

## 工具集

题目指定的五个（签名与题目一致）：

```python
list_dir(path)
read_file(path)
search_content(keyword, dir)
write_file(path, content)
bash(command)
```

业务相关的五个：

```python
list_news_sources()
fetch_rss(feed_url, max_items=12)
search_news(query, max_results=10)
save_briefing(title, summary, markdown, sources)
send_notification(briefing_id, subject, body_html)
```

文件类工具的读写限制在 `WORKSPACE_ROOT` 内，`.git`、`.env*`、数据库、二进制文件、路径穿越都会被拒绝；shell 工具有超时、剥离凭据类环境变量、拦截破坏性命令。这是应用内防护，不是系统沙箱。

## 快速开始

需要 Python 3.11 或更高版本。

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows
source .venv/bin/activate       # macOS / Linux

pip install -e ".[dev]"
copy .env.example .env          # Windows；其他系统用 cp
```

在 `.env` 里填 `DEEPSEEK_API_KEY`，默认走 DeepSeek 的 `deepseek-chat`（OpenAI 兼容接口）。

```bash
uvicorn app.main:app --reload
```

打开 http://localhost:8000。Windows 下 pytest 若报临时目录权限错误，改用 `python -m pytest -q`。

## 主要配置

| 变量                | 作用                  | 默认            |
| ------------------- | --------------------- | --------------- |
| `LLM_PROVIDER`      | deepseek 或 openai    | `deepseek`      |
| `DEEPSEEK_API_KEY`  | 模型密钥              | 空              |
| `DEEPSEEK_MODEL`    | 模型名                | `deepseek-chat` |
| `AGENT_MAX_STEPS`   | 最大轮数              | `14`            |
| `TAVILY_API_KEY`    | 可选搜索服务          | 空              |
| `DATABASE_PATH`     | SQLite 位置           | `data/app.db`   |
| `WORKSPACE_ROOT`    | 文件与 shell 的根目录 | 项目根          |
| `SCHEDULER_ENABLED` | 是否启用 cron         | `true`          |
| `SMTP_*`            | 邮件推送参数          | 空              |
| `BASH_ENABLED`      | shell 工具开关        | `true`          |

没配模型密钥时，订阅与历史仍可用，点"立即运行"会返回明确的配置错误。没配推送渠道时，简报照常保存，投递记为跳过。

## 接口

| 方法   | 路径                                | 说明               |
| ------ | ----------------------------------- | ------------------ |
| GET    | `/api/health`                       | 运行时与模型状态   |
| GET    | `/api/subscriptions`                | 订阅列表           |
| POST   | `/api/subscriptions`                | 新建订阅           |
| PUT    | `/api/subscriptions/{id}`           | 修改订阅           |
| DELETE | `/api/subscriptions/{id}`           | 删除订阅及历史     |
| POST   | `/api/subscriptions/{id}/run`       | 手动跑一次         |
| GET    | `/api/subscriptions/{id}/briefings` | 历史简报           |
| GET    | `/api/briefings/{id}`               | 简报详情与调用记录 |

`/docs` 有交互式 OpenAPI 文档。

## 调度与推送

APScheduler 按订阅各自的时区，为每个活跃订阅建一条 cron；定时与手动运行走同一条 `AgentService.run_new`，不存在第二套流程。

推送可选：不推送、邮件（SMTP）、webhook，或都要。webhook 会 POST 一段 JSON，含 `event`、`briefing_id`、`subscription_id`、`subject`、`html`。投递失败不会删除已保存的简报。

## 测试

11 个测试，覆盖订阅与简报读写、文件/搜索/shell 工具的防护、脚本化假模型的多工具调用、服务层完整保存与投递、以及接口的创建/运行/历史/详情/删除。

关键在于模型是假的：测试验证循环**由模型的工具选择驱动**，模型可以按任意顺序调用工具，只要最终保存并尝试投递即完成。

```bash
python -m pytest -q
python -m ruff check .
```

## Docker

```bash
copy .env.example .env
docker compose up --build
```

compose 把 SQLite 与生成的 Markdown 挂在 `./data`。

## 目录结构

```text
app/
  agent/
    llm.py       模型适配层
    loop.py      LangGraph 状态图循环
    news.py      RSS 与搜索
    prompts.py   提示词
    tools.py     工具注册与实现
  config.py      环境配置
  db.py          SQLite 读写
  main.py        FastAPI 应用
  scheduler.py   每日 cron
  service.py     单次运行编排
  static/        单页前端
data/
  news_sources.json
tests/
```

## 已知边界

- 调度跑在 Web 进程内，进程不在就不跑；仓库带 Docker 部署方式，但没有托管到云主机。
- 推送要自己配 SMTP 或 webhook，否则只生成简报、不投递。
- 工具层的限制是应用内防护，不是操作系统沙箱。
