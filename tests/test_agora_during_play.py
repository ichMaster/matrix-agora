"""v10.2 (AGORA-298) — Agora during a play (the owner, 2026-12-08: «так, додай у v10.2»; code review v10.1 #3): while
a play runs its cast is off Agora's ranking (`off_stage`, turn mode `none`), so the owner's unnamed line there is
answered by the members off the Stage — R1, the fallback, the reservations and the «ask someone» move alike; with no
play, Agora's ranking as before. Every agent derives it from the same run state. Made-up lines and play only."""

from dataclasses import replace

from agents.agent import Agent
from agents.moves import persona_move
from agents.plays import parse_play, save_run, start_run
from agents.roster import load_roster
from agents.turns import fallback_replier, next_speaker, off_stage, owner_repliers, owner_speakers
from tests.test_first_sync import FakeLLM
from tests.test_plays import PLAY
from tests.test_stage_room import CFG, OWNER

ROSTER = load_roster("agora")
FOUR = PLAY.replace("- lili → Віра", "- kira → Ганна, вчителька; імена: ганна, ганно\n- lili → Віра")
PLAY4 = parse_play(FOUR, "four")
CAST = set(PLAY4.actors)                                  # ada, bruno, kira, lili
OFF = off_stage(ROSTER, PLAY4.actors)
TEXT = "Як минає ваш вечір?"                                # unnamed, not to everyone
EIDS = [f"$e{i}" for i in range(200)]


def test_off_stage_puts_the_cast_out_of_every_turn_and_keeps_the_rest():
    assert CAST == {"ada", "bruno", "kira", "lili"}
    assert {lp for lp, m in OFF.items() if m.mode == "none"} == CAST | {"hermes"}
    assert all(OFF[lp] == ROSTER[lp] for lp in ROSTER if lp not in CAST)
    assert ROSTER["ada"].mode == "ranked"                                           # the roster itself untouched


def test_with_a_play_r1_and_the_fallback_never_choose_an_actor_and_without_one_as_before():
    before = [eid for eid in EIDS if CAST & set(owner_repliers(eid, TEXT, ROSTER, 2))]
    assert before                                                                    # the change is real
    for eid in EIDS:
        chosen = owner_repliers(eid, TEXT, OFF, 2)
        assert len(chosen) == 2 and not CAST & set(chosen)
        assert fallback_replier(eid, TEXT, OFF, 2) not in CAST | {None}
        assert not CAST & set(owner_speakers(eid, TEXT, OFF, 2, 0.3, 0.8))          # the reservations
        assert next_speaker(eid, ROSTER["mia"].user_id, "А ти що думаєш?", OFF) not in CAST
    assert owner_repliers(before[0], TEXT, ROSTER, 2) == owner_repliers(before[0], TEXT, off_stage(ROSTER, ()), 2)


def test_the_ask_move_never_names_an_actor_during_a_play():
    mia = ROSTER["mia"]
    names = {ROSTER[lp].name for lp in CAST}
    asked = {persona_move(eid, mia, OFF, "Ich", {"ask": 1.0}, has_plans=False, has_life=False).addressee
             for eid in EIDS}
    assert asked and not asked & names and "Ich" in asked
    asked_before = {persona_move(eid, mia, ROSTER, "Ich", {"ask": 1.0}, has_plans=False, has_life=False).addressee
                    for eid in EIDS}
    assert asked_before & names


def agent_of(lp, tmp_path):
    m = ROSTER[lp]
    agent = Agent(replace(CFG, name=m.name, user_id=m.user_id), llm=FakeLLM(), roster=ROSTER)
    agent.memory_file = tmp_path / "state" / f"{lp}.memory.md"
    agent.plays_canon = tmp_path / "canon"
    return agent


def test_every_agent_derives_the_same_answerers_from_the_same_run_state(tmp_path):
    (tmp_path / "canon").mkdir()
    (tmp_path / "canon" / "four.md").write_text(FOUR, encoding="utf-8")
    agents = [agent_of(lp, tmp_path) for lp in ("leon", "mia", "irma", "ustyna", "claude")]
    assert all(a.agora_roster() is a.roster for a in agents)                        # no play: the roster
    save_run(tmp_path / "state" / "plays", start_run("four", 1000))
    for eid in EIDS[:40]:
        answered = {a.cfg.localpart for a in agents if a.decide(OWNER, TEXT, eid, 2000).reply}
        assert answered == set(owner_repliers(eid, TEXT, OFF, 2)) and not answered & CAST
    first = agents[0]
    first.last_owner = (EIDS[0], TEXT)
    first.timeline = [("Ich", 2000, EIDS[0], False)]
    chosen = {ROSTER[lp].name for lp in owner_speakers(EIDS[0], TEXT, OFF, 2, 0.3, 0.8)} - {first.cfg.name}
    assert first.reserved(2001) == len(chosen)
