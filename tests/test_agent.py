"""The agent loop, driven by a scripted fake Claude (no network, no API key)."""
from types import SimpleNamespace as NS

from jobagent import agent as agent_mod
from jobagent.agent import run_agent, Toolbox
from jobagent.db import Tracker
from jobagent.models import Job


def tool_use(id, name, inp):
    return NS(type="tool_use", id=id, name=name, input=inp)


def text(t):
    return NS(type="text", text=t)


class FakeClaude:
    """Replays a fixed sequence of responses and records what it was sent."""

    def __init__(self, script):
        self.script, self.sent = list(script), []
        self.messages = self

    def create(self, **kw):
        self.sent.append(kw["messages"][-1])
        content, stop = self.script.pop(0)
        return NS(content=content, stop_reason=stop)


def tracker(tmp_path):
    t = Tracker(tmp_path / "j.db")
    j = Job(source="t", title="Praktikant KI und Datenmanagement", company="BMW AG", location="München")
    j.score = 80
    t.upsert(j)
    return t, j.uid[:8]


def test_loop_calls_tools_and_finishes(tmp_path):
    t, jid = tracker(tmp_path)
    fake = FakeClaude([
        ([text("Ich schaue mir die Liste an."), tool_use("a", "list_jobs", {"limit": 5})], "tool_use"),
        ([tool_use("b", "set_status", {"id": jid, "status": "shortlisted"})], "tool_use"),
        ([text("完成：BMW 已加入候选。")], "end_turn"),
    ])
    out = run_agent("finde Jobs", t, client=fake, verbose=False)
    assert out == "完成：BMW 已加入候选。"
    first_result = fake.sent[1]["content"][0]
    assert first_result["type"] == "tool_result" and "BMW AG" in first_result["content"]
    assert t.get(jid)["status"] == "shortlisted"


def test_open_application_needs_confirmation(tmp_path):
    t, jid = tracker(tmp_path)
    box = Toolbox(t, confirm=lambda q: False)
    assert box.run("open_application", {"id": jid, "reason": "fit"}) == {"skipped": "user declined"}


def test_tool_errors_are_returned_not_raised(tmp_path):
    t, _ = tracker(tmp_path)
    box = Toolbox(t, confirm=lambda q: False)
    assert "error" in box.run("show_job", {"id": "nope"})
    assert "error" in box.run("does_not_exist", {})


def test_step_limit(tmp_path, monkeypatch):
    t, _ = tracker(tmp_path)
    monkeypatch.setattr(agent_mod, "MAX_STEPS", 2)
    loop = [([tool_use(str(i), "list_jobs", {})], "tool_use") for i in range(5)]
    assert run_agent("x", t, client=FakeClaude(loop), verbose=False) == "(Schrittlimit erreicht)"
