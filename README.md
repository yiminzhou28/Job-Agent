# job-agent

个人求职 Agent：自动搜索慕尼黑地区的 Werkstudent / Praktikum / HiWi 职位，按个人背景打分，生成定制 Anschreiben，追踪投递进度，并在浏览器里自动预填申请表。

A personal job-search agent for student roles in Munich: multi-source discovery, fit scoring, tailored cover letters, application tracking and human-in-the-loop form filling.

## 功能

| 模块 | 做什么 |
|---|---|
| **职位来源** | Bundesagentur für Arbeit（德国最大职位库，大公司基本都会发在这里）· Arbeitnow · 各公司官网的 Greenhouse / Lever / Ashby / SmartRecruiters / Recruitee / Personio / Workday 公开职位接口 |
| **去重** | 同一职位在多个平台出现时只保留一条（按 公司+职位+城市） |
| **打分** | 规则打分：学生岗位类型、专业关键词、大公司加分、"专业 × 中文/日语"交叉岗位加分、排除 Senior/Ausbildung/论文岗。可选 `--llm` 让 Claude 再评一次，并给出中文理由和能力差距 |
| **求职信** | Claude 按职位描述写 Anschreiben（德/英），只用 `profile.yaml` 里的真实信息，缺的能力如实说明；没设 API key 时用德语模板 |
| **投递助手** | Playwright 打开真实浏览器，保留登录状态，自动填写姓名、邮箱、地址、入职时间等，上传简历和求职信，支持多页表单。**最后的提交按钮由你自己点** |
| **追踪** | SQLite 记录每个职位的状态：new → shortlisted → letter_ready → filled → applied → interview / offer / rejected |
| **仪表盘** | `output/dashboard.html`（可搜索）+ `output/jobs.csv`（可用 Excel 打开） |

## 设计原则

- 只读取各平台**公开**提供的职位接口，每个域名限速 1 次/秒。被拒（401/403/429）就跳过，不会伪装身份或绕过拦截。
- 遇到 CAPTCHA 会暂停，由你在浏览器里手动完成。
- 从不输入密码，从不替你点最终提交。
- 求职信不编造任何内容。

## 安装

```bash
git clone https://github.com/yiminzhou28/job-agent.git
cd job-agent
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium          # 投递助手需要

cp config/profile.example.yaml config/profile.yaml   # 填入个人信息（已加入 .gitignore，不会上传）
# 简历放进 materials/，文件名要和 profile.yaml 里写的一致
export ANTHROPIC_API_KEY=sk-...      # 可选：用于 Claude 打分和写求职信
```

## 一条龙：`go`

```bash
python -m jobagent go            # 搜索 → 过滤 → 列出前 10 名 → 你挑 → 逐个写求职信并投递
python -m jobagent go --top 20   # 列出前 20 名
```

对每个选中的岗位：
- **招聘信息要求邮件投递的：** 在 `output/mail/` 生成一封写好的邮件草稿（.eml），求职信是正文，简历和求职信 PDF 是附件。双击打开、检查后点发送。
- **其他岗位：** 自动打开申请页并填好表单，你检查后点提交，回到终端按 `s`，下一个岗位会自动打开。

## Agent 模式

把目标用一句话交给 Agent，它自己决定要搜索、打分、看岗位详情、写求职信还是打开申请表，看到结果后再决定下一步，直到目标完成：

```bash
python -m jobagent agent "找 3 月开始的慕尼黑 AI 实习，挑最合适的 3 个准备好求职信"
```

结构：Claude（负责决策）→ 工具（search_jobs、list_jobs、show_job、write_cover_letter、set_status、open_application、sync_gmail、followups、interview_prep）→ 工具结果返回给 Claude → 循环，最多 25 步。`open_application` 每次都会先在终端问你，最后的提交由你自己点。Agent 模式需要设置 `ANTHROPIC_API_KEY`。

## 使用

```bash
python -m jobagent search                # 搜最近 14 天的职位，打分后存入数据库，同时生成仪表盘
python -m jobagent search --llm          # 排名靠前的职位再交给 Claude 打一次分
python -m jobagent list --status shortlisted
python -m jobagent show 3fa2b1c9         # 查看某个职位详情（ID 输前几位即可）
python -m jobagent letter 3fa2b1c9       # 生成 Anschreiben（.md + .pdf）
python -m jobagent apply 3fa2b1c9        # 打开浏览器自动填表 → 你检查后点提交 → 按 s 标记为已投递
python -m jobagent status 3fa2b1c9 interview
python -m jobagent detect https://jobs.lever.co/xyz   # 查看某个官网用的是哪种系统
python -m jobagent report
python -m jobagent mail --days 7           # 读 Gmail，自动把拒信/面试邀请/确认邮件更新到状态里
python -m jobagent followup --draft        # 投递 14 天以上没回音的岗位 + 德语跟进邮件草稿（不会自动发送）
python -m jobagent prep 3fa2b1c9           # 生成面试准备包：可能被问的问题、STAR 回答、反问清单
```

`mail` 需要 Gmail 应用专用密码（Google 账号 → 安全 → 两步验证 → 应用专用密码）：
`export GMAIL_USER=... GMAIL_APP_PASSWORD=...`。邮件只读，不会被标为已读、移动或删除。

想每天自动搜一次，可以用 cron（macOS）：

```
30 7 * * * cd ~/job-agent && .venv/bin/python -m jobagent daily >> data/cron.log 2>&1
```

## 配置

- `config/search.yaml`：搜索关键词、搜索半径、大公司名单、打分权重、额外的公司官网，以及 `watch_pages`（要监控的教席 HiWi 招聘页面）
- `config/answers.yaml`：申请表常见问题的标准答案（复制 `answers.example.yaml` 后填写）。投递助手遇到匹配的问题会自动填入，留空的问题永远不会自动填
- `config/profile.yaml`：个人信息（只写真实情况）

## 测试

```bash
pytest -q
```

## 参考

设计上参考了这些开源项目：ApplyPilot / ApplyAgent（分阶段流水线、人工介入机制）、AIHawk（定制简历和求职信）、career-ops（追踪功能）、applymatic（Greenhouse/Lever 表单填写），以及 bundesAPI/jobsuche-api 提供的 Arbeitsagentur 接口说明。

## License

MIT
