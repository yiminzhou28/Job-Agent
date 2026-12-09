[English](README.md) | **中文**

# Job-Agent

一个帮我在慕尼黑找学生工作的 AI Agent，从头管到尾：从多个来源搜 Werkstudent、实习、HiWi 岗位，按我的背景给岗位打分排序，写定制求职信，自动预填申请表，并读取邮箱里招聘方的回信，追踪每一份申请的进度。

用到的技术：Python、Claude API（tool use）、Playwright、SQLite。

## 为什么做这个

在德国找学生工作，每天都要刷同样十几个网站，在不同的申请系统（Workday、SuccessFactors、Personio……）里一遍遍重复填同样的信息，投多了还记不清谁回了、谁没回。这个项目把重复劳动自动化，只把真正需要人做决定的那一步留给我：提交申请。

## 结构

```
                         ┌──────────────────────────────┐
  「找 3 月开始的 AI 实习， │         Agent 循环           │
    挑最合适的 3 个准备好」 ──▶│  Claude 做决定 → 调用工具 →  │
                         │  看结果 → 决定下一步          │
                         └──────────────┬───────────────┘
                                        │ 工具
   ┌──────────────┬──────────────┬──────┴───────┬──────────────┬──────────────┐
   │ 搜岗位        │ 列表/详情     │ 写求职信      │ 打开申请表    │ 同步 Gmail    │
   │              │ 改状态        │              │              │ 跟进提醒      │
   └──────┬───────┴──────┬───────┴──────┬───────┴──────┬───────┴──────┬───────┘
          ▼              ▼              ▼              ▼              ▼
     职位来源+打分     SQLite 追踪     求职信生成      浏览器填表       邮件分类
```

| 模块 | 做什么 |
|---|---|
| **职位来源** | Arbeitsagentur（德国最大的职位库）、Arbeitnow，以及 Greenhouse、Lever、Ashby、SmartRecruiters、Recruitee、Personio、Workday 的公开职位接口。还能监控普通网页（比如教席的 HiWi 招聘页）有没有新岗位。同一个岗位在多个平台出现只保留一条。 |
| **打分** | 规则打分（岗位类型、专业关键词、大公司加分、「专业 × 中文/日语」交叉岗位加分），可以再让 Claude 评一次，给出一句理由和如实的能力差距。 |
| **求职信** | Claude 按岗位写德语或英语求职信，只用档案里的真实信息，不编造经历。没有 API key 时用模板。 |
| **申请助手** | Playwright 打开真实的申请页面，保留登录状态，填个人信息，用答案库回答常见问题，上传简历和求职信，支持多页表单，最后停下来让我检查。 |
| **邮件投递** | 招聘信息要求邮件投递时，生成一封写好的邮件草稿（.eml），带求职信和附件。 |
| **邮箱同步** | 读取招聘方的邮件并分类（收到确认、补材料、面试邀请、拒信、录用），自动更新每份申请的状态。 |
| **追踪** | SQLite 记录每个岗位和每次状态变化，HTML 仪表盘（带投递漏斗）、CSV 导出、跟进提醒和邮件草稿、面试准备包。 |

## 设计原则

- **人来做最后决定**：Agent 永远不会替我点最终的提交按钮，也不会自己发邮件。每次打开申请表前都会先问我。
- **合规获取数据**：只用公开的职位接口，每个网站限速。网站拒绝访问就跳过，不用代理、不伪装、不破解验证码。
- **诚实申请**：求职信和表单答案只来自我的档案，不会的就如实说。
- **隐私**：个人信息、简历、数据库和密码都只在本地，不上传 GitHub。

## 我自己日常怎么用

每次打开终端先进项目、激活环境：
```bash
cd ~/Desktop/Job-Agent
source .venv/bin/activate
git pull            # 拿最新代码（有更新时）
```

最常用的三个：
```bash
python -m jobagent go       # 一条龙：搜索 → 过滤 → 我挑编号 → 写信 → 逐个打开申请表，我点提交后按 s
python -m jobagent daily    # 每天跑一次：搜索 + 同步邮件 + 跟进提醒 + 更新仪表盘
open output/dashboard.html  # 看结果页面
```

其他命令：
```bash
python -m jobagent search [--days 14]       # 只搜索、打分、存起来
python -m jobagent list                     # 看推荐名单（左边 8 位是岗位编号）
python -m jobagent show 编号                 # 看某个岗位详情
python -m jobagent letter 编号               # 写求职信，存在 output/letters/
python -m jobagent apply 编号                # 打开申请表自动填，我检查后提交
python -m jobagent status 编号 interview     # 手动改状态（applied / interview / rejected / offer ……）
python -m jobagent mail --days 7            # 读 Gmail 更新状态（要先设应用专用密码）
python -m jobagent followup --draft         # 投了 14 天没回音的 + 德语跟进邮件草稿
python -m jobagent prep 编号                 # 面试准备包
python -m jobagent agent "目标"              # Agent 模式，需要 API key
python -m jobagent debug-ba                 # Arbeitsagentur 出问题时的诊断
```

## 第一次安装（已经装好，留着备查）

```bash
git clone https://github.com/yiminzhou28/Job-Agent.git && cd Job-Agent
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium

cp config/profile.example.yaml config/profile.yaml   # 填个人信息
cp config/answers.example.yaml config/answers.yaml   # 填申请表常见问题的答案
# 简历 PDF 放进 materials/

export ANTHROPIC_API_KEY=...                         # 可选：Agent 模式 / 定制求职信（另外付费）
export GMAIL_USER=... GMAIL_APP_PASSWORD=...         # 可选：邮箱同步
```

## 想改设置去哪改

- `config/search.yaml`：搜什么关键词、搜多远、大公司名单、打分权重、要监控的 HiWi 页面
- `config/profile.yaml`：我的个人信息和经历（只写真实的）
- `config/answers.yaml`：工作许可、每周工时、入职时间这类问题的标准答案

## 测试

```bash
pytest -q
```
