import asyncio
import json
import os
import stat
from datetime import date, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

import pytest

import agents.llm as llm_mod
from agents.agent import Agent
from agents.usage import KINDS, Row, parse_lines, usage_line
from tests.test_chronicle import CFG, SeqLLM

META = SimpleNamespace(prompt_token_count=1200, candidates_token_count=80, total_token_count=1280)


# --- the line (contract) ---
def test_usage_line_shape_and_no_text():
    line = usage_line("2026-10-03T14:00:00+03:00", "ada", "reply", "gemini-2.5-flash", META, True)
    assert set(line) == {"ts", "agent", "kind", "model", "prompt_tokens", "output_tokens", "total_tokens", "ok",
                         "engine", "billing", "cache_read_tokens", "cache_write_tokens", "reported_cost_usd",
                         "characters", "audio_ms",  # v2; v3 (v5.1) `characters`; v4 (v5.2) `audio_ms`
                         "blocked",  # v5 (v5.13): a safety block's stage
                         "video_ms",  # v6 (v5.18): a video's length
                         "latency_ms",  # v7 (v5.22): the call's time
                         "images",  # v8 (v6.5): a fal photo's count
                         "warm",  # v9 (v7.2): a Claude call taken by a CLI started ahead
                         "prompt_parts",  # v7 (v5.22): an answer's prompt, its parts' sizes
                         "tool_calls",  # v10 (v7.6): her answer's own recall calls
                         "memory_mode"}  # v10 (v7.6): her memory's mode, set by her agent on the lines it shapes
    assert line["characters"] is None and line["audio_ms"] is None and line["blocked"] is None
    assert line["tool_calls"] is None                                     # not offered
    assert usage_line("2026-11-14T18:00:00+02:00", "kira", "private", "m", META, True, tool_calls=2)["tool_calls"] == 2
    assert line["video_ms"] is None and line["latency_ms"] is None and line["images"] is None
    assert line["warm"] is None
    assert (line["engine"], line["billing"]) == ("gemini", "api")
    assert (line["prompt_tokens"], line["output_tokens"], line["total_tokens"], line["ok"]) == (1200, 80, 1280, True)
    assert usage_line("2026-10-28T14:00:00", "kira", "private", "m", None, False, "prompt")["blocked"] == "prompt"


def test_every_line_holds_its_calls_time_and_an_older_line_parses_without_it():
    """v5.22 — usage line v7: `latency_ms` on every kind of line, whole ms, never negative; a line from before it
    parses (null); a non-int is corrupt."""
    from agents.usage import (
        fallback_usage_line,
        parse_lines,
        sdk_usage_line,
        stt_usage_line,
        tts_usage_line,
        video_note_usage_line,
    )
    ts = "2026-11-02T14:00:00+02:00"
    lines = [usage_line(ts, "kira", "private", "m", META, True, latency_ms=2345.6),
             tts_usage_line(ts, "kira", "m", 10, True, latency_ms=900),
             stt_usage_line(ts, "kira", "m", 4000, True, latency_ms=700),
             fallback_usage_line(ts, "kira", "private", "glm", True, latency_ms=8000),
             video_note_usage_line(ts, "kira", "veed/fabric-1.0", 21000, True, latency_ms=95000),
             sdk_usage_line(ts, "claude", "reply", "opus", None, True, latency_ms=12000)]
    assert [x["latency_ms"] for x in lines] == [2346, 900, 700, 8000, 95000, 12000]
    assert usage_line(ts, "a", "reply", "m", None, True, latency_ms=-3)["latency_ms"] == 0
    assert usage_line(ts, "a", "reply", "m", None, True, latency_ms=True)["latency_ms"] is None
    old = {"ts": ts, "agent": "ada", "kind": "reply", "model": "m", "prompt_tokens": 1, "output_tokens": 1,
           "total_tokens": 2, "ok": True}
    records, bad = parse_lines([json.dumps(old), json.dumps({**old, "latency_ms": 1500})])
    assert (len(records), bad) == (2, 0) and records[0].get("latency_ms") is None
    assert parse_lines([json.dumps({**old, "latency_ms": "slow"})]) == ([], 1)


def test_an_older_line_without_blocked_still_parses():
    from agents.usage import parse_lines
    old = {"ts": "2026-10-03T14:00:00", "agent": "ada", "kind": "reply", "model": "m", "prompt_tokens": 1,
           "output_tokens": 1, "total_tokens": 2, "ok": True}
    new = {**old, "blocked": "answer", "ok": False}
    records, bad = parse_lines([json.dumps(old), json.dumps({**old, "blocked": None}), json.dumps(new)])
    assert (len(records), bad) == (3, 0)
    assert parse_lines([json.dumps({**old, "blocked": 7})]) == ([], 1)  # never a number


def test_missing_metadata_gives_nulls():
    assert usage_line("2026-10-03T14:00:00", "ada", "plan", "m", None, False)["prompt_tokens"] is None
    partial = SimpleNamespace(prompt_token_count=5, candidates_token_count=None, total_token_count=None)
    line = usage_line("2026-10-03T14:00:00", "ada", "plan", "m", partial, True)
    assert (line["prompt_tokens"], line["output_tokens"]) == (5, None)


def test_kind_list_is_the_contract():
    assert KINDS == ("reply", "summary", "plan", "day_memory", "digest", "today", "mood",
                     "digest_voice", "ask", "tts", "stt",  # v5.1–v5.2: Hermes
                     "private", "private_nudge",           # v5.6: a person's private chat
                     "embed", "facts",                     # v5.8: the archive's embeddings, the facts
                     "event",                              # v5.11: an event of her life
                     "reading", "thought", "reflection",   # v5.12: her reading and thoughts
                     "judge",                              # v5.15: the judge of her backup's talk
                     "probe",                              # v5.16: Gemini checks the parts of a blocked prompt
                     "photo",                              # v5.17: her photos in Telegram
                     "video", "video_note",                # v5.18: her clips and her кружечки
                     "frame",                              # v5.22: a video's first frame
                     "scan",                               # v5.24: Opus naming what may block her prompt
                     "photo_prompt",                       # v6.5: her backup writing her fal photo's request
                     "initiative",                         # v8.3: Лілі's own line (Lumi's compose, external)
                     "stage",                              # v10.1: an actor's line on the Stage
                     "play_summary",                       # v10.1: an actor's note on a play it played
                     "gm")                                 # v10.2: the game master's move on the Stage


def test_a_scan_line_from_before_agora_212_is_still_read_and_priced():
    """v5.24 — the Opus scan's lines (kind `scan`, engine `anthropic`, billing `api`) stay in her usage file after
    AGORA-212 took the scan to Gemini alone: still read, still priced by `PRICE_MODELS` under the model's id."""
    from agents.usage import aggregate, cost, parse_lines, parse_model_prices
    line = {**usage_line("2026-11-03T22:00:00+02:00", "kira", "scan", "claude-opus-5-5", None, True),
            "prompt_tokens": 20000, "output_tokens": 3000, "total_tokens": 23000, "engine": "anthropic",
            "billing": "api"}
    records, bad = parse_lines([json.dumps(line)])
    assert bad == 0 and len(records) == 1
    prices, wrong = parse_model_prices("gemini-3.1-pro-preview=2/12,claude-opus-5-5=4/20")
    assert wrong == [] and prices["claude-opus-5-5"] == (4.0, 20.0)
    row = aggregate(records)[("2026-11-03", "kira", "scan")]
    assert abs(cost(row, 0.3, 2.5, prices) - (20000 * 4 + 3000 * 20) / 1e6) < 1e-12


def test_the_judges_line_is_priced_by_its_model_and_holds_no_text():
    """v5.15 — the judge's call: kind `judge`, engine `openrouter`, billing `api` — priced by `PRICE_MODELS` under the
    model's id (a slash in it), OpenRouter's own cost kept beside it."""
    from agents.usage import aggregate, cost, judge_usage_line, parse_lines, parse_model_prices
    line = judge_usage_line("2026-10-30T14:00:00+02:00", "kira", "google/gemma-4-31b-it", 900, 40, True, 0.0001)
    assert (line["kind"], line["engine"], line["billing"], line["total_tokens"]) == ("judge", "openrouter", "api", 940)
    assert line["reported_cost_usd"] == 0.0001 and line["blocked"] is None
    assert set(line) == set(usage_line("2026-10-30T14:00:00", "kira", "judge", "m", None, True))  # one line shape
    records, bad = parse_lines([json.dumps(line)])
    assert bad == 0 and len(records) == 1
    prices, wrong = parse_model_prices("google/gemma-4-31b-it=0.13/0.38")
    assert wrong == [] and prices == {"google/gemma-4-31b-it": (0.13, 0.38)}
    row = aggregate(records)[("2026-10-30", "kira", "judge")]
    assert abs(cost(row, 0.3, 2.5, prices) - (900 * 0.13 + 40 * 0.38) / 1e6) < 1e-12
    failed = judge_usage_line("2026-10-30T14:00:00+02:00", "kira", "google/gemma-4-31b-it", None, None, False)
    assert failed["total_tokens"] is None and failed["ok"] is False


# --- the seam reports every call ---
class FakeModels:
    def __init__(self, behaviour):
        self.behaviour = behaviour

    async def generate_content(self, **kw):
        if self.behaviour == "raise":
            raise RuntimeError("boom")
        return SimpleNamespace(text="" if self.behaviour == "empty" else "текст", usage_metadata=META)


@pytest.mark.parametrize("behaviour,ok,result", [("ok", True, "текст"), ("empty", False, None), ("raise", False, None)])
def test_seam_reports_ok_empty_and_failed_calls(monkeypatch, behaviour, ok, result):
    monkeypatch.setattr(llm_mod.genai, "Client", lambda: SimpleNamespace(aio=SimpleNamespace(models=FakeModels(behaviour))))
    seen = []
    client = llm_mod.GeminiClient(sink=lambda *a, **k: seen.append(a))
    out = asyncio.run(client.generate("c", "s", kind="digest"))
    assert out == result
    assert seen == [("digest", llm_mod.MODEL, None if behaviour == "raise" else META, ok)]


def test_a_failing_sink_never_breaks_the_call(monkeypatch):
    monkeypatch.setattr(llm_mod.genai, "Client", lambda: SimpleNamespace(aio=SimpleNamespace(models=FakeModels("ok"))))

    def bad_sink(*a, **k):
        raise OSError("disk full")

    assert asyncio.run(llm_mod.GeminiClient(sink=bad_sink).generate("c", "s")) == "текст"


# --- the agent writes the line; every call site names its kind ---
class KindLLM(SeqLLM):
    def __init__(self, *texts):
        super().__init__(*texts)
        self.kinds = []

    async def generate(self, transcript, system_instruction, max_output_tokens=400, kind="reply"):
        self.kinds.append(kind)
        return await super().generate(transcript, system_instruction, max_output_tokens, kind)


def make(tmp_path, llm):
    agent = Agent(CFG, llm=llm)
    agent.client = SimpleNamespace(room_send=AsyncMock(), room_typing=AsyncMock())
    agent.memory_file = tmp_path / "ada.memory.md"
    agent.clock = lambda: int(datetime(2026, 10, 3, 9, tzinfo=ZoneInfo("Europe/Kyiv")).timestamp() * 1000)
    agent.rng = lambda: 0.99
    return agent


def test_record_usage_writes_a_private_jsonl_line(tmp_path):
    agent = make(tmp_path, KindLLM())
    agent.record_usage("summary", "gemini-2.5-flash", META, True)
    raw = agent.usage_file.read_text(encoding="utf-8")
    rec = json.loads(raw)
    assert rec["kind"] == "summary" and rec["agent"] == "ada" and rec["ts"].startswith("2026-10-03T09:00")
    assert stat.S_IMODE(agent.usage_file.stat().st_mode) == 0o600


def test_usage_file_is_private_from_birth(tmp_path, monkeypatch):
    agent = make(tmp_path, KindLLM())
    old = os.umask(0o022)
    monkeypatch.setattr(os, "chmod", lambda *a, **k: None)  # no after-the-fact chmod (code review #2)
    try:
        agent.record_usage("reply", "m", META, True)
    finally:
        os.umask(old)
    assert stat.S_IMODE(agent.usage_file.stat().st_mode) == 0o600


def test_a_loose_existing_usage_file_is_tightened(tmp_path):
    agent = make(tmp_path, KindLLM())
    agent.usage_file.write_text("", encoding="utf-8")
    agent.usage_file.chmod(0o644)
    agent.record_usage("reply", "m", META, True)
    agent.record_usage("plan", "m", None, False)
    assert stat.S_IMODE(agent.usage_file.stat().st_mode) == 0o600
    kinds = [json.loads(line)["kind"] for line in agent.usage_file.read_text(encoding="utf-8").splitlines()]
    assert kinds == ["reply", "plan"]


def test_every_call_site_names_its_kind(tmp_path):
    llm = KindLLM("НОТАТКА: н\nСЬОГОДНІ: с", "спогад", "дайджест")
    agent = make(tmp_path, llm)
    agent.session = [("Ich", "x")]
    asyncio.run(agent.summarize())
    asyncio.run(agent.ensure_day_memory(date(2026, 10, 2)))
    for d in range(14, 21):
        p = agent._memory_path("day", date(2026, 9, d))
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("день", encoding="utf-8")
    asyncio.run(agent.ensure_digest("week", date(2026, 9, 14)))
    asyncio.run(agent.ensure_plans(date(2026, 10, 3)))
    asyncio.run(agent.ensure_today(datetime(2026, 10, 3, 9, tzinfo=ZoneInfo("Europe/Kyiv"))))
    assert llm.kinds[:3] == ["summary", "day_memory", "digest"]
    assert llm.kinds[3:7] == ["plan"] * 4 and llm.kinds[7] == "today"



def test_automatic_function_calling_is_off(monkeypatch):
    # no tools are passed, so AFC is pure log noise in the panel's view (v3.4 review #3)
    seen = {}

    class Capture(FakeModels):
        async def generate_content(self, **kw):
            seen.update(kw)
            return await super().generate_content(**kw)
    monkeypatch.setattr(llm_mod.genai, "Client", lambda: SimpleNamespace(aio=SimpleNamespace(models=Capture("ok"))))
    asyncio.run(llm_mod.GeminiClient().generate("c", "s"))
    assert seen["config"].automatic_function_calling.disable is True



# --- v4.4: usage line v2 ------------------------------------------------------------------------------------------------
def test_a_claude_sdk_line_is_always_subscription_and_carries_no_text():
    from agents.usage import sdk_usage_line
    line = sdk_usage_line("2026-10-10T20:00:00+03:00", "claude", "reply", "opus",
                          {"input_tokens": 900, "output_tokens": 60, "cache_read_input_tokens": 4000,
                           "cache_creation_input_tokens": 120}, True, reported_cost=0.0123)
    assert (line["engine"], line["billing"]) == ("claude-sdk", "subscription")
    assert (line["prompt_tokens"], line["output_tokens"], line["total_tokens"]) == (5020, 60, 5080)  # review #12
    assert (line["cache_read_tokens"], line["cache_write_tokens"], line["reported_cost_usd"]) == (4000, 120, 0.0123)
    assert sdk_usage_line("2026-10-10T20:00:00", "claude", "reply", "opus", None, False)["total_tokens"] is None


def test_only_api_rows_are_priced_and_a_v1_line_is_gemini():
    from agents.usage import aggregate, cost, parse_lines, render, sdk_usage_line
    v1 = {"ts": "2026-10-10T10:00:00", "agent": "ada", "kind": "reply", "model": "m", "prompt_tokens": 1000,
          "output_tokens": 100, "total_tokens": 1100, "ok": True}
    claude = sdk_usage_line("2026-10-10T11:00:00", "claude", "reply", "opus",
                            {"input_tokens": 5000, "output_tokens": 500}, True, 0.5)
    recs, bad = parse_lines([json.dumps(v1), json.dumps(claude)])
    assert bad == 0
    rows = aggregate(recs)
    ada, cl = rows[("2026-10-10", "ada", "reply")], rows[("2026-10-10", "claude", "reply")]
    assert (ada.engine, ada.billing, cl.engine, cl.billing) == ("gemini", "api", "claude-sdk", "subscription")
    assert cost(ada, 0.30, 2.50) == pytest.approx(1000 / 1e6 * 0.30 + 100 / 1e6 * 2.50)
    assert cost(cl, 0.30, 2.50) is None                                   # the subscription is never priced
    total = Row()
    for r in rows.values():
        total.add(r)
    assert total.billing == "mixed" and cost(total, 0.30, 2.50) == pytest.approx(cost(ada, 0.30, 2.50))
    out = render(rows, 0.30, 2.50, markdown=True)
    assert "| subscription | — |" in out and "billing" in out
    assert parse_lines([json.dumps({**v1, "billing": "free"})])[1] == 1       # an unknown billing is corrupt


def test_the_gemini_model_is_a_setting(monkeypatch):
    """v4.7: GEMINI_MODEL picks the model (the panel can tune it); the usage line names the model called."""
    seen = {}

    class Capture(FakeModels):
        async def generate_content(self, **kw):
            seen.update(kw)
            return await super().generate_content(**kw)

    monkeypatch.setenv("GEMINI_MODEL", "gemini-2.5-pro")
    monkeypatch.setattr(llm_mod.genai, "Client", lambda: SimpleNamespace(aio=SimpleNamespace(models=Capture("ok"))))
    usage = []
    asyncio.run(llm_mod.GeminiClient(sink=lambda *a, **k: usage.append(a)).generate("c", "s"))
    assert seen["model"] == "gemini-2.5-pro" and usage[0][1] == "gemini-2.5-pro"


# --- v5.1: Hermes — thinking, characters, prices per model ----------------------------------------------------------
def test_thinking_tokens_count_as_output():
    meta = SimpleNamespace(prompt_token_count=9000, candidates_token_count=400, thoughts_token_count=2600,
                           total_token_count=12000)
    line = usage_line("2026-10-17T14:00:00+03:00", "hermes", "digest_voice", "gemini-3.1-pro-preview", meta, True)
    assert (line["output_tokens"], line["total_tokens"]) == (3000, 12000)
    only = SimpleNamespace(prompt_token_count=1, candidates_token_count=None, thoughts_token_count=7, total_token_count=8)
    assert usage_line("2026-10-17T14:00:00", "hermes", "ask", "m", only, False)["output_tokens"] == 7


def test_the_tts_line_counts_characters_and_carries_no_text_and_no_price():
    from agents.usage import parse_lines, tts_usage_line
    line = tts_usage_line("2026-10-17T14:00:00+03:00", "hermes", "eleven_turbo_v2_5", 1234, True)
    assert set(line) == set(usage_line("t", "a", "k", "m", None, True))
    assert (line["kind"], line["engine"], line["billing"], line["characters"]) == ("tts", "elevenlabs", "subscription", 1234)
    assert line["prompt_tokens"] is line["output_tokens"] is line["total_tokens"] is None
    old_v1 = {"ts": "2026-10-01T10:00:00", "agent": "ada", "kind": "reply", "model": "m", "prompt_tokens": 1,
              "output_tokens": 1, "total_tokens": 2, "ok": True}
    records, bad = parse_lines([json.dumps(line), json.dumps(old_v1), json.dumps({**line, "characters": "many"})])
    assert (len(records), bad) == (2, 1)


def test_characters_are_summed_and_the_report_shows_them_only_when_there_are_some():
    from agents.usage import aggregate, render, tts_usage_line
    tts = [tts_usage_line("2026-10-17T14:00:00", "hermes", "eleven_turbo_v2_5", n, True) for n in (700, 800)]
    reply = usage_line("2026-10-17T14:00:00", "ada", "reply", "gemini-2.5-flash", META, True)
    rows = aggregate([*tts, reply])
    assert rows[("2026-10-17", "hermes", "tts")].characters == 1500
    out = render(rows, 0.3, 2.5)
    assert "chars" in out.splitlines()[0] and "1500" in out
    assert "chars" not in render(aggregate([reply]), 0.3, 2.5).splitlines()[0]


@pytest.mark.parametrize("spec,prices,bad", [
    ("gemini-3.1-pro-preview=2/12", {"gemini-3.1-pro-preview": (2.0, 12.0)}, []),
    (" a=1/2 , b=0.5/0.25 ", {"a": (1.0, 2.0), "b": (0.5, 0.25)}, []),
    ("", {}, []), (None, {}, []),
    ("a=1, b=x/2, =1/2, c=-1/2, d=1/inf", {}, ["a=1", "b=x/2", "=1/2", "c=-1/2", "d=1/inf"]),
])
def test_price_models_parsing(spec, prices, bad):
    from agents.usage import parse_model_prices
    assert parse_model_prices(spec) == (prices, bad)


def test_a_pro_row_is_priced_by_its_own_pair_and_the_rest_by_the_default():
    from agents.usage import aggregate, cost
    pro = SimpleNamespace(prompt_token_count=1_000_000, candidates_token_count=0, thoughts_token_count=1_000_000,
                          total_token_count=2_000_000)
    flash = SimpleNamespace(prompt_token_count=1_000_000, candidates_token_count=1_000_000, total_token_count=2_000_000)
    lines = [usage_line("2026-10-17T14:00:00", "hermes", "digest_voice", "gemini-3.1-pro-preview", pro, True),
             usage_line("2026-10-17T14:00:00", "hermes", "digest_voice", "gemini-2.5-flash", flash, True)]
    row = aggregate(lines)[("2026-10-17", "hermes", "digest_voice")]
    models = {"gemini-3.1-pro-preview": (2.0, 12.0)}
    assert cost(row, 0.3, 2.5, models) == pytest.approx(2 + 12 + 0.3 + 2.5)
    assert cost(row, 0.3, 2.5) == pytest.approx(2 * (0.3 + 2.5))          # without PRICE_MODELS: as before
    assert cost(row, None, None, models) is None                           # the flash part has no price
    pro_only = aggregate(lines[:1])[("2026-10-17", "hermes", "digest_voice")]
    assert cost(pro_only, None, None, models) == pytest.approx(14.0)


def test_a_tts_row_has_no_cost():
    from agents.usage import aggregate, cost, tts_usage_line
    row = aggregate([tts_usage_line("2026-10-17T14:00:00", "hermes", "eleven_turbo_v2_5", 900, True)])
    assert cost(next(iter(row.values())), 0.3, 2.5, {"eleven_turbo_v2_5": (1.0, 1.0)}) is None


def test_month_chars_counts_only_this_agents_ok_tts_lines_in_the_month():
    from agents.usage import month_chars, tts_usage_line
    records = [tts_usage_line("2026-10-01T00:05:00+03:00", "hermes", "m", 100, True),
               tts_usage_line("2026-10-31T23:55:00+02:00", "hermes", "m", 200, True),
               tts_usage_line("2026-10-17T12:00:00+03:00", "hermes", "m", 400, False),   # failed: not spent
               tts_usage_line("2026-09-30T23:55:00+03:00", "hermes", "m", 800, True),    # last month
               tts_usage_line("2026-10-17T12:00:00+03:00", "other", "m", 1600, True)]
    assert month_chars(records, "hermes", "2026-10") == 300
    assert month_chars([], "hermes", "2026-10") == 0



def test_the_stt_line_counts_the_audio_and_carries_no_text_and_no_price():
    """v5.2 (usage line v4): Deepgram bills by the audio's length — `audio_ms`, never priced, no tokens."""
    from agents.usage import aggregate, cost, parse_lines, stt_usage_line
    line = stt_usage_line("2026-10-18T14:00:00+03:00", "hermes", "nova-2", 4200, True)
    assert set(line) == set(usage_line("t", "a", "k", "m", None, True))
    assert (line["kind"], line["engine"], line["billing"], line["audio_ms"]) == ("stt", "deepgram", "subscription", 4200)
    assert line["characters"] is line["prompt_tokens"] is None
    assert stt_usage_line("t", "hermes", "nova-2", None, False)["audio_ms"] is None
    records, bad = parse_lines([json.dumps(line), json.dumps({**line, "audio_ms": "long"})])
    assert (len(records), bad) == (1, 1)
    row = next(iter(aggregate(records).values()))
    assert cost(row, 0.3, 2.5) is None


# --- v5.18: her videos ---
def test_the_video_note_line_counts_seconds_and_carries_no_text():
    """v5.18 (usage line v6): Kling Avatar on fal bills by the video's length — `video_ms`, `api`, no tokens."""
    from agents.usage import (
        fallback_usage_line,
        judge_usage_line,
        parse_lines,
        sdk_usage_line,
        stt_usage_line,
        tts_usage_line,
        video_note_usage_line,
    )
    line = video_note_usage_line("2026-11-01T18:00:00", "kira", "fal-ai/kling-video/ai-avatar/v2/standard", 12400,
                                 True)
    assert set(line) == set(usage_line("t", "a", "reply", "m", META, True))
    assert (line["kind"], line["engine"], line["billing"], line["video_ms"]) == ("video_note", "fal", "api", 12400)
    assert line["prompt_tokens"] is None and line["blocked"] is None
    assert video_note_usage_line("t", "kira", "m", None, False, "answer")["blocked"] == "answer"
    assert video_note_usage_line("t", "kira", "m", True, False)["video_ms"] is None
    for other in (tts_usage_line("t", "a", "m", 3, True), stt_usage_line("t", "a", "m", 5, True),
                  fallback_usage_line("t", "a", "private", "m", True), judge_usage_line("t", "a", "m", 1, 1, True),
                  sdk_usage_line("t", "a", "reply", "m", None, True)):
        assert other["video_ms"] is None
    records, bad = parse_lines([json.dumps(line), json.dumps({**line, "video_ms": "long"}),
                                json.dumps({k: v for k, v in line.items() if k != "video_ms"})])
    assert len(records) == 2 and bad == 1                                            # an older line still parses


@pytest.mark.parametrize("spec,prices,bad", [
    ("fal-ai/kling-video/ai-avatar/v2/standard=0.0562", {"fal-ai/kling-video/ai-avatar/v2/standard": 0.0562}, []),
    (" a=0.1 , b=0.2 ", {"a": 0.1, "b": 0.2}, []),
    ("a=x,b=-1,=3,c=inf,d=0.5", {"d": 0.5}, ["a=x", "b=-1", "=3", "c=inf"]),
    ("", {}, []),
])
def test_price_seconds_parsing(spec, prices, bad):
    from agents.usage import parse_second_prices
    assert parse_second_prices(spec) == (prices, bad)


def test_a_video_note_is_priced_per_second_and_unpriced_is_none():
    from agents.usage import aggregate, cost, render, video_note_usage_line
    fal = "fal-ai/kling-video/ai-avatar/v2/standard"
    recs = [video_note_usage_line("2026-11-01T18:00:00", "kira", fal, 10000, True),
            video_note_usage_line("2026-11-01T18:10:00", "kira", fal, 5000, True),
            video_note_usage_line("2026-11-01T18:20:00", "kira", fal, None, False),
            usage_line("2026-11-01T18:00:00", "kira", "video", "gemini-omni-1.1-flash",
                       SimpleNamespace(prompt_token_count=1_000_000, candidates_token_count=100_000,
                                       total_token_count=1_100_000), True)]
    rows = aggregate(recs)
    note, clip = rows[("2026-11-01", "kira", "video_note")], rows[("2026-11-01", "kira", "video")]
    assert (note.calls, note.failed, note.video_ms, note.ms_by_model) == (3, 1, 15000, {fal: 15000})
    assert cost(note, None, None, {}, {fal: 0.0562}) == pytest.approx(15 * 0.0562)
    assert cost(note, None, None, {}, {}) is None                                     # no price: «—», never $0
    models = {"gemini-omni-1.1-flash": (1.5, 17.5)}
    assert cost(clip, None, None, models, {fal: 0.0562}) == pytest.approx(1.5 + 1.75)
    both = Row()
    both.add(note)
    both.add(clip)
    assert cost(both, None, None, models, {fal: 0.0562}) == pytest.approx(15 * 0.0562 + 3.25)
    assert cost(both, None, None, models, {}) is None
    report = render(rows, None, None, models=models, seconds={fal: 0.0562})
    assert "video s" in report and "0.8430" in report
    assert "video s" not in render(aggregate(recs[3:]), None, None, models=models)


# --- v6.5: her photos on fal, priced per image (usage line v8 `images`) ---
SEEDREAM = "fal-ai/bytedance/seedream/v4/edit"


def test_a_fal_photo_line_counts_images_and_holds_no_text():
    from agents.usage import (
        fallback_usage_line,
        image_usage_line,
        judge_usage_line,
        parse_lines,
        sdk_usage_line,
        stt_usage_line,
        tts_usage_line,
    )
    line = image_usage_line("2026-11-09T12:00:00", "ustyna", SEEDREAM, 1, True, latency_ms=41_200)
    assert set(line) == set(usage_line("t", "a", "k", "m", None, True))                # one line shape
    assert (line["kind"], line["engine"], line["billing"], line["images"]) == ("photo", "fal", "api", 1)
    assert line["prompt_tokens"] is None and line["blocked"] is None and line["latency_ms"] == 41_200
    assert image_usage_line("t", "a", SEEDREAM, 1, False, "answer")["blocked"] == "answer"   # flagged or black
    assert image_usage_line("t", "a", SEEDREAM, True, False)["images"] is None                # a bool is no count
    for other in (usage_line("t", "a", "k", "m", META, True), tts_usage_line("t", "a", "m", 3, True),
                  stt_usage_line("t", "a", "m", 5, True), fallback_usage_line("t", "a", "photo_prompt", "m", True),
                  judge_usage_line("t", "a", "m", 1, 1, True), sdk_usage_line("t", "a", "reply", "m", None, True)):
        assert other["images"] is None
    records, bad = parse_lines([json.dumps(line), json.dumps({**line, "images": "one"}),
                                json.dumps({k: v for k, v in line.items() if k != "images"})])
    assert len(records) == 2 and bad == 1                                              # an older line still parses


def test_the_backups_request_is_a_kind_of_its_own():
    assert "photo_prompt" in KINDS


@pytest.mark.parametrize("spec,prices,bad", [
    (f"{SEEDREAM}=0.03", {SEEDREAM: 0.03}, []),
    ("a=x,b=-1,c=0.05", {"c": 0.05}, ["a=x", "b=-1"]),
    ("", {}, []),
])
def test_price_images_parsing(spec, prices, bad):
    from agents.usage import parse_image_prices
    assert parse_image_prices(spec) == (prices, bad)


def test_a_fal_photo_is_priced_per_image_and_unpriced_is_none():
    from agents.usage import aggregate, cost, daily_report, image_usage_line, render
    recs = [image_usage_line("2026-11-09T12:00:00", "ustyna", SEEDREAM, 1, True),
            image_usage_line("2026-11-09T12:05:00", "ustyna", SEEDREAM, 1, False, "answer"),  # black: still paid
            image_usage_line("2026-11-09T12:10:00", "ustyna", SEEDREAM, None, False)]         # failed: nothing
    rows = aggregate(recs)
    photo = rows[("2026-11-09", "ustyna", "photo")]
    assert (photo.calls, photo.failed, photo.blocked, photo.images) == (3, 2, 1, 2)
    assert photo.images_by_model == {SEEDREAM: 2}
    assert cost(photo, None, None, {}, {}, {SEEDREAM: 0.03}) == pytest.approx(0.06)
    assert cost(photo, None, None, {}, {}, {}) is None                                   # no price: «—», never $0
    assert "0.0600" in render(rows, None, None, images={SEEDREAM: 0.03})
    report = daily_report(recs, datetime(2026, 11, 10, 7, 0, tzinfo=ZoneInfo("Europe/Kyiv")), images={SEEDREAM: 0.03})
    assert f"{SEEDREAM} $0.03 per image" in report and "0.0600" in report


def test_the_trace_line_names_a_fal_photos_images():
    from agents.usage import image_usage_line, trace_line
    assert "1 фото" in trace_line(image_usage_line("t", "ustyna", SEEDREAM, 1, True, latency_ms=40_000))


def test_a_lumi_line_is_the_bridges_external_call_with_her_stats_and_one_shape():
    """v8.1 (AGORA-266) — a room turn through the bridge: `lumi` / `external`, her stats, the bridge's own time."""
    from agents.usage import lumi_usage_line
    line = lumi_usage_line("2026-11-16T08:01:12+02:00", "lili",
                           {"model": "gemini-2.5-flash", "input_tokens": 6420, "output_tokens": 38, "latency_ms": 1840,
                            "thinking": "never"}, True, 2100)
    assert set(line) == set(usage_line("t", "a", "k", "m", None, True))                # one line shape
    assert (line["engine"], line["billing"], line["kind"], line["model"]) == ("lumi", "external", "reply",
                                                                             "gemini-2.5-flash")
    assert (line["prompt_tokens"], line["output_tokens"], line["total_tokens"], line["latency_ms"]) == (6420, 38, 6458, 2100)
    failed = lumi_usage_line("t", "lili", None, False, 60000)
    assert failed["prompt_tokens"] is None and failed["model"] == "lumi" and failed["ok"] is False
    assert "never" not in json.dumps(line)
    assert parse_lines([json.dumps(line)]) == ([line], 0)                                # a valid line


def test_her_own_line_is_a_lumi_line_of_the_kind_initiative():
    """v8.3 (AGORA-274) — an offer of hers: the same external line, kind `initiative`, Lumi's compose time."""
    from agents.usage import lumi_usage_line
    line = lumi_usage_line("2026-11-16T14:01:12+02:00", "lili", {"model": "gemini-2.5-flash", "input_tokens": 5880,
                                                                  "output_tokens": 21,
                                         "latency_ms": 1520}, True, 1520, kind="initiative")
    assert (line["kind"], line["engine"], line["billing"], line["latency_ms"]) == ("initiative", "lumi", "external",
                                                                                   1520)
    assert parse_lines([json.dumps(line)]) == ([line], 0)
