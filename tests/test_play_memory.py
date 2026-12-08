"""v10.1 (AGORA-292) — the whole play, as a play: the Stage's lines in an actor's session marked «у виставі», her
archive's place `stage` in both recalls, once per actor per play its journal line and its note (`play_summary`), and
the frame kept by the summary and the day memory. Gemini faked, the clock injected; a made-up play and lines only."""

import asyncio
import json
from datetime import date, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from zoneinfo import ZoneInfo

from agents.archive import PLACE_LABEL, PLACES, Archive, render_recalled
from agents.chronicle import day_memory_request, today_request
from agents.memory import build_summary_request
from agents.plays import (
    PLAY_FRAME,
    STAGE_MARK,
    finished_runs,
    frames_play,
    parse_play,
    play_journal_line,
    play_summary_request,
    stage_label,
)
from agents.usage import KINDS
from tests.test_plays import PLAY
from tests.test_stage_room import line, make_agent, run_play

PLAY_ = parse_play(PLAY, "klyuch")  # ada → Соломія, bruno → Остап, lili → Віра
KYIV = ZoneInfo("Europe/Kyiv")
NEVER = ("вигадане оповідання", "Ключ украв", "пилюка на рукаві", "Пропажа", "Мета:", "Має статися", "двірник",
         "сусідка зверху")


class NoteLLM:
    def __init__(self, text="У виставі я грала Соломію і знайшла ключ."):
        self.text, self.calls = text, []

    async def generate(self, transcript, system_instruction, max_output_tokens=400, kind="reply"):
        self.calls.append((transcript, system_instruction, kind))
        return self.text


# --- pure ------------------------------------------------------------------------------------------------------------
def test_the_journal_line_names_the_play_and_the_role_with_no_gendered_verb():
    evening = datetime(2026, 12, 9, 19, 30, tzinfo=KYIV)
    assert play_journal_line(PLAY_, "ada", evening) == (
        "Увечері грали радіовиставу «Ключ від горища», у мене була роль: Соломія, бібліотекарка, що все помічає.")
    assert play_journal_line(PLAY_, "ada", evening.replace(hour=10)).startswith("Зранку грали")
    assert play_journal_line(PLAY_, "mia", evening) is None


def test_the_note_request_holds_its_own_role_and_the_lines_never_the_plays_secrets():
    system, contents = play_summary_request("Ада", "Канон.", PLAY_, "ada", [("Бруно", "Соломіє, де ключ?")])
    assert "Соломія, бібліотекарка" in system and "«Ключ від горища»" in system and "у виставі я" in system
    assert all(s not in system + contents for s in NEVER)
    assert contents == "Репліки вистави:\nБруно: Соломіє, де ключ?"
    assert play_summary_request("Мія", "Канон.", PLAY_, "mia", []) is None


def test_the_summary_and_the_day_memory_keep_a_play_a_play():
    marked = [(stage_label("Бруно"), "Соломіє, де ключ?"), ("Ich", "Браво!")]
    assert stage_label("Ада") == "Ада (у виставі)" and STAGE_MARK == "у виставі"
    assert PLAY_FRAME in build_summary_request("Ада", "К", None, marked, 80)[0]
    assert PLAY_FRAME not in build_summary_request("Ада", "К", None, [("Ich", "Привіт")], 80)[0]
    journal = "[19:30] Увечері грали радіовиставу «Ключ від горища», у мене була роль: Соломія."
    assert frames_play(journal) and not frames_play("[10:00] Говорили про туман.")
    with_play = day_memory_request("Ада", "К", date(2026, 12, 9), "Життя.", [], journal, None, None, 120)[1]
    without = day_memory_request("Ада", "К", date(2026, 12, 9), "Життя.", [], "[10:00] Туман.", None, None, 120)[1]
    assert PLAY_FRAME in with_play and PLAY_FRAME not in without
    now = datetime(2026, 12, 9, 21, 0, tzinfo=KYIV)
    assert PLAY_FRAME in today_request("Ада", "К", now, "Життя.", None, journal, None, 60)[1]
    assert PLAY_FRAME not in today_request("Ада", "К", now, "Життя.", None, "[10:00] Туман.", None, 60)[1]
    assert "play_summary" in KINDS and "stage" in PLACES and PLACE_LABEL["stage"] == "у виставі"


def test_a_recalled_play_line_is_told_as_the_plays(tmp_path):
    archive = Archive(tmp_path / "a.db")
    assert archive.append("$s1", 1_000, "stage", "matrix", "Бруно", "Соломіє, де ключ?")
    got = archive.lines(archive.search_words("ключ", ("agora", "stage")))
    now = datetime(2026, 12, 10, 12, 0, tzinfo=KYIV)
    text = render_recalled([list(got.values())], "Europe/Kyiv", now)
    assert "у виставі — Бруно тоді: «Соломіє, де ключ?»" in text
    assert archive.private_between(0, 10_000) == []          # never her private talk's summaries nor her digest
    assert not archive.search_words("ключ", ("agora", "private"))   # nor a recall that does not ask for the plays
    archive.close()


# --- the actor ---------------------------------------------------------------------------------------------------------
def test_an_actor_keeps_the_plays_lines_marked_and_archived_as_stage(tmp_path):
    agent = make_agent(tmp_path)
    agent.archive = SimpleNamespace(append=Mock(return_value=True))
    run_play(agent)
    asyncio.run(agent.on_message(*line("!stage", "@bruno:agora.lan", "Соломіє, де ключ?", "$s1", 1000)))
    asyncio.run(agent.on_message(*line("!stage", "@ada:agora.lan", "Не знаю, Остапе.", "$s2", 2000)))  # her own
    asyncio.run(agent.on_message(*line("!stage", "@bruno:agora.lan", "Соломіє, де ключ?", "$s1", 1000)))  # again
    assert agent.session == [("Бруно (у виставі)", "Соломіє, де ключ?"), ("Ада (у виставі)", "Не знаю, Остапе.")]
    places = [c.args[2] for c in agent.archive.append.call_args_list]
    assert places == ["stage", "stage"]
    for task in list(agent._tasks):
        task.cancel()


def test_outside_the_cast_or_a_play_nothing_of_the_stage_is_kept(tmp_path):
    agent = make_agent(tmp_path)
    asyncio.run(agent.on_message(*line("!stage", "@bruno:agora.lan", "Хтось тут?", "$s0", 500)))   # no play
    run_play(agent)
    agent.plays_canon.joinpath("klyuch.md").write_text(PLAY.replace("- ada → Соломія, бібліотекарка, що все "
                                                                    "помічає; імена: соломія, соломіє, пані соломіє\n",
                                                                    ""), encoding="utf-8")
    asyncio.run(agent.on_message(*line("!stage", "@bruno:agora.lan", "Віро?", "$s1", 1000)))       # not her play
    assert agent.session == []


def test_facts_about_him_never_come_from_a_play(tmp_path):
    agent = make_agent(tmp_path)
    agent.facts_dir = tmp_path / "facts"
    agent.llm = NoteLLM()
    assert asyncio.run(agent.extract_facts([(stage_label("Ich"), "Я злодій!")])) is True
    assert agent.llm.calls == []


def _finish(agent, status="done", ended_ms=5000):
    (agent.plays_dir / "klyuch.run.json").write_text(json.dumps(
        {"play": "klyuch", "status": status, "started_ms": 0, "ended_ms": ended_ms}), encoding="utf-8")


def test_after_the_play_each_actor_remembers_it_once_in_its_journal(tmp_path, caplog):
    agent = make_agent(tmp_path)
    agent.llm = NoteLLM()
    run_play(agent)
    asyncio.run(agent.on_message(*line("!stage", "@bruno:agora.lan", "Соломіє, де ключ?", "$s1", 1000)))
    for task in list(agent._tasks):
        task.cancel()
    assert asyncio.run(agent.play_tick()) == 0                            # still running: nothing yet
    _finish(agent)
    agent.stage.add("Бруно", "Після вистави.", 9000, "$late")            # past its end: not the play's
    with caplog.at_level("INFO"):
        assert asyncio.run(agent.play_tick()) == 1
    transcript, system, kind = agent.llm.calls[-1]
    assert kind == "play_summary" and "Соломіє, де ключ?" in transcript and "Після вистави" not in transcript
    assert all(s not in system for s in NEVER)
    journal = next((tmp_path).glob("**/ada.days/*.talk.md")).read_text(encoding="utf-8")
    assert "грали радіовиставу «Ключ від горища», у мене була роль: Соломія" in journal
    assert "У виставі я грала Соломію" in journal
    assert asyncio.run(agent.play_tick()) == 0                            # once
    again = make_agent(tmp_path)                                          # a restart: the marker holds
    again.llm = NoteLLM()
    assert asyncio.run(again.play_tick()) == 0 and again.llm.calls == []
    assert "Ключ" not in caplog.text and "Соломі" not in caplog.text      # its id and counts only


def test_a_stopped_play_is_remembered_and_one_without_her_is_only_marked(tmp_path):
    agent = make_agent(tmp_path)
    agent.llm = NoteLLM()
    run_play(agent)
    _finish(agent, "stopped")
    assert [r.play for r in finished_runs(agent.plays_dir)] == ["klyuch"]
    assert asyncio.run(agent.play_tick()) == 1 and agent.llm.calls == []  # no line seen: the journal line alone
    other = make_agent(tmp_path)
    other.llm = NoteLLM()
    (other.plays_dir / "solo.run.json").write_text(json.dumps({"play": "solo", "status": "done"}), encoding="utf-8")
    (other.plays_canon / "solo.md").write_text(PLAY.replace("- ada → Соломія, бібліотекарка, що все помічає; імена: "
                                                            "соломія, соломіє, пані соломіє\n", ""), encoding="utf-8")
    assert asyncio.run(other.play_tick()) == 0
    assert json.loads(other.plays_file.read_text())["remembered"] == ["klyuch", "solo"]


def test_a_play_that_fills_the_session_starts_its_early_summary(tmp_path):
    """Code review v10.1 #4: the Stage's lines fill an actor's session as Agora's do — at `SESSION_MAX_MESSAGES` an
    early summary starts, so the bound of twice that never trims the session's lines unsummarized."""
    agent = make_agent(tmp_path)
    agent.session_max = 3
    agent.summarize = AsyncMock()
    run_play(agent)

    async def go():
        for n in range(3):
            await agent.on_message(*line("!stage", "@bruno:agora.lan", f"Репліка {n}", f"$s{n}", 1000 + n))
            await asyncio.sleep(0)
        for task in list(agent._tasks):
            task.cancel()
    asyncio.run(go())
    assert len(agent.session) == 3 and all(STAGE_MARK in who for who, _ in agent.session)
    agent.summarize.assert_awaited_once()
