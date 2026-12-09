"""v10.1 (AGORA-290) — an actor's line on the Stage: its Agora prompt with the play's line and its own role, the
Stage's window, on Agora's model (kind `stage`), never her private cache, always in voice. Gemini, the SDK and the TTS
faked; a made-up play and made-up lines only."""

import asyncio
import json
from dataclasses import replace

import pytest

from agents import agent as agent_module
from agents.answers import SwitchedResponder
from agents.gemini_cache import channel_of
from agents.logic import instruction_and_start, stage_section
from agents.plays import parse_play
from agents.responder import Turn
from agents.usage import ANSWER_PLACES
from tests.test_agora_model import Models, Says, ask
from tests.test_gemini_cache import Caches, answer, gemini, history
from tests.test_plays import PLAY
from tests.test_stage_room import CFG, make_agent, run_play
from tests.test_voiced_lines import sent, voiced_agent

PLAY_ = parse_play(PLAY, "klyuch")  # ada → Соломія, bruno → Остап, lili → Віра
# what an actor never reads: the sources, the core, the acts, the others' cards
SECRETS = ("вигадане оповідання", "Ключ украв", "пилюка на рукаві", "Ядро", "Пропажа", "Мета:", "Має статися",
           "Остап", "двірник", "Віра", "сусідка зверху", "листоноша")


# --- the play's line (pure) ----------------------------------------------------------------------------------------
def test_the_plays_line_holds_its_title_place_and_own_role_alone():
    section = stage_section(PLAY_, "ada")
    assert "«Ключ від горища»" in section and "Замарстинів" in section
    assert "ти граєш роль: Соломія, бібліотекарка, що все помічає" in section
    assert "коротко — одне речення, щонайбільше два" in section                  # v10.3.1: a short line
    assert all(s not in section for s in SECRETS)
    assert stage_section(PLAY_, "mia") is None                                    # not in the cast
    assert not any(w in section.lower() for w in ("модель", "бот", "штучн", "асистент"))


def test_the_plays_line_sits_in_the_tail_before_the_move_and_the_rules():
    prompt, start = instruction_and_start("Ада", "КАНОН", world="Зараз вечір.", stage="ВИСТАВА", move="ХІД")
    assert prompt.index("КАНОН") < prompt.index("Зараз вечір.") < prompt.index("ВИСТАВА") < prompt.index("Ти — Ада")
    assert "ВИСТАВА" not in start                                                 # the tail, never the cached start


def test_an_actors_stage_prompt_is_its_agora_prompt_with_the_play_never_her_private_one(tmp_path):
    agent = make_agent(tmp_path, replace(CFG, canon_private="ПРИВАТНИЙ КАНОН"))
    agent.session = [("Ада", "Ти бачив мою книжку?")]                             # Agora's own question
    prompt = agent.build_prompt(stage=stage_section(PLAY_, "ada"), private="ПРИВАТНЕ", facts="ФАКТ ПРО НЬОГО",
                                move="ХІД", pastlife="МИНУЛЕ ЖИТТЯ", recalled="СПОГАД")
    assert prompt.startswith("Канон.") and "Соломія, бібліотекарка" in prompt
    for never in ("ПРИВАТНИЙ КАНОН", "ПРИВАТНЕ", "ФАКТ ПРО НЬОГО", "ХІД", "МИНУЛЕ ЖИТТЯ", "СПОГАД", "книжку", *SECRETS):
        assert never not in prompt
    assert "PASS" in prompt                                                       # PASS as in Agora


# --- the model: Agora's, never her cache ---------------------------------------------------------------------------
def test_a_stage_line_goes_on_her_agora_model_and_never_makes_or_reads_her_cache():
    models = Models()
    g = gemini(caches=(caches := Caches()), models=models)
    g.agora_model = "gemini-2.5-flash"
    assert ask(g, "stage")[0] == "Привіт!" and models.models == ["gemini-2.5-flash"]
    g.agora_model = None                                                          # unset: her own answer model…
    for n in (10, 12, 14):
        answer(g, history(n), kind="stage")
    assert caches.made == [] and g.cache.held("private") is None and g.cache_lines == []   # …but never her cache
    assert channel_of("stage") == "agora"


def test_the_switch_keeps_a_stage_line_on_gemini_as_it_keeps_agora():
    base, opus = Says("gemini"), Says("opus")
    switch = SwitchedResponder(lambda: "claudemax-opus", {"claudemax-opus": opus}, base, agora_on_base=lambda: True)
    assert asyncio.run(switch.respond(Turn([], "Інструкція.", 400, "stage"))).text == "gemini"
    assert asyncio.run(switch.respond(Turn([], "Інструкція.", 400, "private"))).text == "opus"
    assert "stage" in ANSWER_PLACES


# --- the line itself -----------------------------------------------------------------------------------------------
class KindLLM:
    def __init__(self, text="Не чіпай ключа."):
        self.text, self.calls = text, []

    async def generate(self, transcript, system_instruction, max_output_tokens=400, kind="reply"):
        self.calls.append((transcript, system_instruction, kind))
        return self.text


@pytest.fixture
def actor(tmp_path, monkeypatch):
    agent = make_agent(tmp_path)
    agent.llm = KindLLM()
    agent.responder = agent_module.responder_for("gemini", agent.llm)
    run_play(agent, started_ms=0)
    agent.stage.add("Бруно", "Соломіє, де ключ?", 1000, "$s1")
    agent.timeline.append(("Ich", 900, "$a1", False))
    agent.history.append(("Ich", "Агора: таємний рядок"))
    return agent


def test_an_actors_line_is_its_role_on_the_stages_window_counted_as_stage(actor, monkeypatch):
    def never(*_a, **_k):
        raise AssertionError("her waking hours asked on the Stage")
    monkeypatch.setattr(agent_module, "awake_at", never)
    assert asyncio.run(actor.stage_reply("$s1", "klyuch", delay_ms=1500)) is True
    transcript, instruction, kind = actor.llm.calls[-1]
    assert kind == "stage" and "Бруно: Соломіє, де ключ?" in transcript and "таємний" not in transcript
    assert "Соломія, бібліотекарка" in instruction and all(s not in instruction for s in SECRETS)
    send = actor.client.room_send.await_args
    assert send.kwargs["room_id"] == "!stage" and send.kwargs["content"] == {"msgtype": "m.text",
                                                                              "body": "Не чіпай ключа."}
    answers = [json.loads(x) for x in actor.answers_file.read_text(encoding="utf-8").splitlines()]
    assert (answers[-1]["place"], answers[-1]["answered"], answers[-1]["delay_ms"]) == ("stage", "agent", 1500)


def test_a_newer_line_a_stopped_play_or_a_repeat_is_silence(actor):
    actor.stage.add("Бруно", "А може, це не ключ?", 2000, "$s2")
    assert asyncio.run(actor.stage_reply("$s1", "klyuch")) is False               # R3: the Stage moved on
    assert asyncio.run(actor.stage_reply("$s2", "klyuch")) is True
    actor.stage.add("Бруно", "Соломіє?", 3000, "$s3")
    assert asyncio.run(actor.stage_reply("$s3", "klyuch")) is False               # the same line again
    actor.llm.text = "Інша репліка."
    (actor.plays_dir / "klyuch.run.json").write_text(json.dumps({"play": "klyuch", "status": "done"}),
                                                     encoding="utf-8")
    assert asyncio.run(actor.stage_reply("$s3", "klyuch")) is False               # the play is over
    assert actor.client.room_send.await_count == 1


def test_the_audiences_line_never_cancels_an_actors_line_on_its_way(actor):
    """Code review v10.1 #2: the owner is only the audience — his «Браво!» between the trigger and the fire chooses
    nobody, so it must not silence the actor chosen before it either; an actor's newer line still does."""
    actor.stage.add("Ich", "Браво!", 1500, "$o1")
    assert actor.stage_current("$s1", "klyuch") is True
    assert asyncio.run(actor.stage_reply("$s1", "klyuch")) is True
    actor.stage.add("Бруно", "А ключ?", 3000, "$s2")
    actor.stage.add("Ich", "Ого!", 3500, "$o2")
    assert actor.stage_current("$s1", "klyuch") is False                         # the play moved on
    assert actor.stage_current("$s2", "klyuch") is True


def test_pass_on_the_stage_is_silence(actor):
    actor.llm.text = "PASS"
    assert asyncio.run(actor.stage_reply("$s1", "klyuch")) is False
    assert actor.client.room_send.await_count == 0


# --- always in voice ------------------------------------------------------------------------------------------------
def staged(tmp_path, monkeypatch, cap="50000"):
    monkeypatch.setenv("VOICE_MESSAGES", "off")                                    # the panel's switch: off
    agent = voiced_agent(tmp_path, monkeypatch, p="0.0", cap=cap)                  # and its share: never
    agent.cfg = replace(agent.cfg, stage_room_id="!stage")
    return agent


def test_a_stage_line_is_voiced_with_the_switch_off_and_agoras_is_not(tmp_path, monkeypatch):
    agent = staged(tmp_path, monkeypatch)
    asyncio.run(agent.send_line("!stage", "Соломія мовчить.", "$s1", answering="$s1"))
    assert [c["msgtype"] for c in sent(agent)] == ["m.audio", "m.text"] and agent.voice_sent
    agent.client.room_send.reset_mock()
    asyncio.run(agent.send_line("!room", "А в Агорі тихо.", "$a1", answering="$a1"))
    assert [c["msgtype"] for c in sent(agent)] == ["m.text"]


def test_past_the_monthly_cap_a_stage_line_stays_text(tmp_path, monkeypatch, caplog):
    agent = staged(tmp_path, monkeypatch, cap="5")
    with caplog.at_level("INFO"):
        asyncio.run(agent.send_line("!stage", "Соломія мовчить.", "$s1", answering="$s1"))
    assert [c["msgtype"] for c in sent(agent)] == ["m.text"] and "monthly cap" in caplog.text


def test_the_stage_lines_never_hold_a_word_of_the_play_in_a_log(actor, caplog):
    with caplog.at_level("DEBUG"):
        asyncio.run(actor.stage_reply("$s1", "klyuch"))
    assert all(w not in caplog.text for w in ("Соломі", "ключ", "Не чіпай"))
