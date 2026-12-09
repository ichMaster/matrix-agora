"""v10.1 (AGORA-289) — the Stage's turns: R2 by the characters' names, the owner only the audience, no wave limit,
the caps, `PLAY_REPLY_P`, and R3 at fire time over the Stage's own timeline. Pure; the rng injected; made-up lines
and a made-up play only (`tests/test_plays.py`)."""

import asyncio
import json
from unittest.mock import AsyncMock

import pytest

from agents.plays import parse_play
from agents.roster import load_roster
from agents.turns import decide_reply, decide_stage_reply, named, next_speaker, stage_order
from tests.test_plays import PLAY
from tests.test_stage_room import CFG, OWNER, line, make_agent, run_play

ROSTER = load_roster("agora")  # the real room: Ада, Бруно, Лілі are the made-up play's actors
PLAY_ = parse_play(PLAY, "klyuch")  # ada → Соломія, bruno → Остап, lili → Віра
CAST = ("ada", "bruno", "lili")
ADA, BRUNO, LILI, MIA, CLAUDE = (ROSTER[k] for k in ("ada", "bruno", "lili", "mia", "claude"))
KW = {"actor_lines": 120, "reply_p": 0.8, "reply_delay_s": 4.0}


def rng(v):
    return lambda: v


def decide(me, sender, text, eid="$e1", timeline=(), r=0.0, **kw):
    return decide_stage_reply(sender, text, eid, CFG, ROSTER[me], ROSTER, PLAY_, list(timeline), rng=rng(r),
                              **{**KW, **kw})


def chosen(sender, text, eid="$e1", timeline=(), r=0.0, **kw):
    """Every actor that would answer the line — each computing alone, as on the host."""
    return [lp for lp in CAST if decide(lp, sender, text, eid, timeline, r, **kw).reply]


def said(name, n, start=0):
    return [(name, start + i, f"$t{start + i}", False) for i in range(n)]


def test_a_characters_name_chooses_its_actor_on_the_stage_only():
    assert chosen(BRUNO.user_id, "Соломіє, де ключ?") == ["ada"]
    assert decide("ada", BRUNO.user_id, "Соломіє, де ключ?").reason == "named-on-stage"
    assert decide("lili", ADA.user_id, "Пане Остапе, ви бачили?").reason == "not-next-speaker"
    assert chosen(ADA.user_id, "Віро, ти чула?") == ["lili"]  # Лілі's character names are her name forms there
    # …and never in Agora: there «Соломіє» names no one
    assert named("Соломіє, де ключ?", ROSTER.values()) == []
    assert next_speaker("$e1", BRUNO.user_id, "Соломіє, де ключ?", ROSTER) == \
        next_speaker("$e1", BRUNO.user_id, "де ключ?", ROSTER)


def test_an_actors_own_name_chooses_it_too_and_a_character_goes_first():
    assert chosen(BRUNO.user_id, "Адо, глянь сюди") == ["ada"]
    order, called = stage_order("$e1", BRUNO.user_id, "Адо, а Віра що скаже?", [ADA, BRUNO, LILI], PLAY_)
    assert (order[0], called) == ("lili", {"lili"})


def test_the_owner_is_only_the_audience():
    for text in ("Завіса!", "Соломіє, браво!", "Адо, Остапе, Віро!"):
        assert {decide(lp, OWNER, text).reason for lp in CAST} == {"audience"}


def test_a_member_outside_the_cast_never_speaks_there():
    for sender in (OWNER, ADA.user_id, CLAUDE.user_id):
        assert decide("mia", sender, "Міє, Соломіє, всі сюди!").reason == "not-in-cast"


def test_every_line_chooses_exactly_one_actor_never_its_sender_the_same_on_every_agent():
    for i in range(60):
        for sender in (ADA, BRUNO, LILI, CLAUDE):  # Claude: v10.2's game master narrates; the cast answers him
            got = chosen(sender.user_id, "А що далі?", eid=f"$e{i}")
            assert len(got) == 1 and got[0] != sender.localpart


def test_no_name_in_an_actors_line_is_a_minor_characters_any_more():
    """v10.3.1 (the owner): the game master plays no one — an actor's line naming no actor passes the word by rank."""
    assert len(chosen(BRUNO.user_id, "Листоноша вже біля дверей.")) == 1
    assert chosen(BRUNO.user_id, "Листоноша приніс лист, Соломіє.") == ["ada"]  # a named actor still answers


def test_the_game_masters_cast_line_chooses_no_actor_and_his_narration_passes_the_word():
    """v10.2 (AGORA-296): the opening's cast line names every character — it chooses nobody; his narration passes the
    word by rank, and (v10.3.1: he names no one) the next actor always answers it — never the `PLAY_REPLY_P` roll."""
    cast = "Дійові особи і виконавці: Соломія — Ада; Остап — Бруно; Віра — Лілі."
    assert chosen(CLAUDE.user_id, cast) == []
    assert {decide(lp, CLAUDE.user_id, cast).reason for lp in CAST} == {"cast-line"}
    assert decide("ada", BRUNO.user_id, cast).reason != "cast-line"            # an actor's quote of it is a line
    narration = "Листоноша стукає у двері."
    assert len(chosen(CLAUDE.user_id, narration)) == 1                          # the word passes, to one actor
    assert chosen(CLAUDE.user_id, "Листоноша стукає. Остапе, відчини.") == ["bruno"]
    for r in (0.0, 0.5, 0.99):                                                  # his line: answered whatever the roll
        assert len(chosen(CLAUDE.user_id, narration, r=r)) == 1
        assert {decide(lp, CLAUDE.user_id, narration, r=r).reason for lp in CAST} <= {"next-on-stage",
                                                                                      "not-next-speaker"}
    assert chosen(BRUNO.user_id, narration, r=0.99) == []                       # an actor's unnamed line still rolls


def test_there_is_no_wave_limit_on_the_stage():
    wave = said(ADA.name, 40) + said(BRUNO.name, 40, start=100) + said(LILI.name, 40, start=200)
    assert chosen(BRUNO.user_id, "Соломіє?", timeline=wave) == ["ada"]
    assert chosen(BRUNO.user_id, "А далі?", eid="$x", timeline=wave)  # unnamed: still one, after 120 agent lines


def test_an_actor_at_its_cap_passes_and_the_turn_goes_on():
    capped = said(ADA.name, 5)
    assert decide("ada", BRUNO.user_id, "Соломіє!", timeline=capped, actor_lines=5).reason == "actor-cap"
    assert chosen(BRUNO.user_id, "Соломіє!", timeline=capped, actor_lines=5) == ["lili"]  # Бруно is the sender
    assert decide("lili", BRUNO.user_id, "Соломіє!", timeline=capped, actor_lines=5).reason == "next-on-stage"


def test_at_the_plays_cap_no_actor_speaks():
    full = said(ADA.name, 5) + said(BRUNO.name, 5, start=10) + said(LILI.name, 5, start=20)
    for lp in CAST:
        assert decide(lp, CLAUDE.user_id, "Соломіє, Остапе, Віро!", timeline=full, actor_lines=5).reason == "play-cap"
    assert chosen(CLAUDE.user_id, "Соломіє!", timeline=full[1:], actor_lines=5) == ["ada"]  # one line short of it


def test_play_reply_p_rolls_only_an_unnamed_turn():
    assert chosen(BRUNO.user_id, "Соломіє?", r=0.99) == ["ada"]       # named: always
    assert chosen(BRUNO.user_id, "А що далі?", r=0.99) == []          # unnamed: the roll, 0.8
    assert len(chosen(BRUNO.user_id, "А що далі?", r=0.79)) == 1
    assert len(chosen(BRUNO.user_id, "А що далі?", r=0.5, reply_p=0.4)) == 0


def test_agoras_rule_is_untouched_by_a_play():
    # Agora's decide_reply never looks at a play: Бруно's «Соломіє» is an unnamed line there
    kw = {"owner_repliers_k": 2, "max_bot_turns": 3, "bot_reply_p": 0.5, "reply_delay_s": 4.0}
    a = decide_reply(BRUNO.user_id, "Соломіє?", "$e1", 1, CFG, ADA, ROSTER, rng=rng(0.0), **kw)
    b = decide_reply(BRUNO.user_id, "Ну?", "$e1", 1, CFG, ADA, ROSTER, rng=rng(0.0), **kw)
    assert (a.reply, a.reason) == (b.reply, b.reason)


# --- the agent: the decision, the schedule, R3 at fire time (nio and Gemini faked) ------------------------------
@pytest.fixture
def stage_agent(tmp_path):
    agent = make_agent(tmp_path)   # Ада, Бруно, the cat and Hermes: Лілі is not in this roster
    agent.rng = rng(0.0)
    agent.stage_reply = AsyncMock(return_value=True)
    run_play(agent, started_ms=0)
    return agent


def test_a_stage_line_for_this_actor_schedules_its_reply(stage_agent, caplog):
    async def go():
        with caplog.at_level("INFO"):
            await stage_agent.on_message(*line("!stage", BRUNO.user_id, "Соломіє, таємниця!", "$s1", 1000))
        assert stage_agent.stage.pending and stage_agent.stage.pending_trigger == "$s1"
        for task in list(stage_agent._tasks):
            task.cancel()
    asyncio.run(go())
    assert "stage reply: named-on-stage" in caplog.text and "таємниця" not in caplog.text


def test_the_owners_line_on_the_stage_is_not_answered(stage_agent, caplog):
    with caplog.at_level("INFO"):
        asyncio.run(stage_agent.on_message(*line("!stage", OWNER, "Соломіє, браво!", "$s1", 1000)))
    assert not stage_agent.stage.pending and "silent: audience (stage)" in caplog.text


def test_at_fire_time_the_line_is_answered_only_while_it_is_the_stages_latest(stage_agent):
    stage_agent.stage.add(BRUNO.name, "Соломіє?", 1000, "$s1")
    stage_agent.stage.pending, stage_agent.stage.pending_trigger = True, "$s1"
    asyncio.run(stage_agent.stage_reply_later("klyuch", 0))
    stage_agent.stage_reply.assert_awaited_once()
    assert not stage_agent.stage.pending

    stage_agent.stage_reply.reset_mock()
    stage_agent.stage.add(BRUNO.name, "Хтось?", 2000, "$s2")
    stage_agent.stage.pending, stage_agent.stage.pending_trigger = True, "$s1"   # a newer line moved on
    asyncio.run(stage_agent.stage_reply_later("klyuch", 0))
    stage_agent.stage_reply.assert_not_awaited()


def test_a_play_that_stopped_meanwhile_is_never_answered(stage_agent):
    stage_agent.stage.add(BRUNO.name, "Соломіє?", 1000, "$s1")
    (stage_agent.plays_dir / "klyuch.run.json").write_text(json.dumps({"play": "klyuch", "status": "stopped"}),
                                                           encoding="utf-8")
    stage_agent.stage.pending, stage_agent.stage.pending_trigger = True, "$s1"
    asyncio.run(stage_agent.stage_reply_later("klyuch", 0))
    stage_agent.stage_reply.assert_not_awaited()
