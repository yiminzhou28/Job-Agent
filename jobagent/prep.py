"""Interview preparation pack, generated from the posting + profile (honest STAR answers)."""
from __future__ import annotations

import json
import os

PROMPT = """Erstelle ein Interview-Vorbereitungspaket auf Chinesisch (Fragen/Antworten in der Sprache, in der das Interview vermutlich geführt wird: {lang}).

Regeln: Nur Fakten aus dem Profil verwenden, nichts erfinden. Schwächen ehrlich benennen und eine glaubwürdige Antwort dazu vorschlagen.

Inhalt:
1. 公司与岗位速览（5 条要点，只用招聘信息里有的内容；不确定的标注“需自行核实”）
2. 最可能被问的 10 个问题（专业 5 个 + 行为 5 个）
3. 每个行为题给一个 STAR 结构回答，素材只能来自档案
4. 档案中的短板 → 被追问时怎么答
5. 她可以反问面试官的 5 个问题
6. 面试前 24 小时清单

档案(JSON): {profile}

岗位: {title} @ {company} ({location})
招聘信息:
{description}
"""


def interview_pack(job, profile: dict, model: str = "claude-sonnet-5-5") -> str:
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return ("需要设置 ANTHROPIC_API_KEY 才能生成面试准备包。\n"
                f"岗位：{job.title} @ {job.company}\n链接：{job.apply_url or job.url}")
    import anthropic
    lang = "Englisch" if " the " in job.description[:2000].lower() else "Deutsch"
    msg = anthropic.Anthropic().messages.create(
        model=model, max_tokens=4000,
        messages=[{"role": "user", "content": PROMPT.format(
            lang=lang, profile=json.dumps(profile, ensure_ascii=False), title=job.title,
            company=job.company, location=job.location, description=job.description[:8000])}])
    return msg.content[0].text
