"""v10.2 (AGORA-297) — the game master's move: one call a time (kind `gm`) over his brief, the play whole and his run;
his hidden lines applied to the run and never sent; his triggers; the cap's end and the breaker's. The SDK faked; a
made-up play and made-up lines only."""

import asyncio
import logging

import pytest

from agents.logic import GM_BREAK_LINE, GM_BRIEF, GM_WHY, gm_instruction, outs_a_persona
from agents.plays import end_run, parse_play, play_text, save_run, start_run
from agents.responder import Reply
from agents.roster import load_roster
from tests.test_gm_stage import OWNER, SECRETS, hear, make_gm, runs
from tests.test_plays import PLAY

PLAY_ = parse_play(PLAY, "klyuch")
NAMES = {"ada": "Ада", "bruno": "Бруно", "lili": "Лілі"}


@pytest.fixture
def gm(tmp_path, monkeypatch):
    return make_gm(tmp_path, monkeypatch)


class Script:
    """A fake of his responder: the replies in turn, the turns it got, and the breaker's state."""

    def __init__(self, *texts, muted=False, blocked=None, on_call=None):
        self.texts, self.turns, self._muted, self.blocked, self.on_call = list(texts), [], muted, blocked, on_call

    def muted(self) -> bool:
        return self._muted

    async def respond(self, turn):
        self.turns.append(turn)
        if self.on_call:
            self.on_call()
        text = self.texts.pop(0) if self.texts else None
        return Reply(text) if text else None


def opened(agent, now):
    """«Завіса!» at 1000; his clock at `now[0]`; the cast line's send forgotten."""
    agent.clock = lambda: now[0]
    hear(agent, ("!stage", OWNER, "Завіса!", "$s1", 1000))
    agent.sent.clear()
    return runs(agent)["klyuch-1000.run.json"]


def tick(agent):
    return asyncio.run(agent.gm_tick())


def bodies(agent):
    return [content["body"] for _, content, _ in agent.sent]


# --- the prompt ------------------------------------------------------------------------------------------------------
def test_his_prompt_holds_his_brief_the_play_whole_his_run_and_why_he_is_called():
    run = start_run("klyuch", 0)
    run = run.__class__(**{**run.__dict__, "mutations": ((5, "Ключ узяв листоноша."),)})
    prompt = gm_instruction(GM_BRIEF, PLAY_, run, NAMES, "budget", 4, 9, 360)
    assert prompt.startswith(GM_BRIEF) and prompt.endswith(GM_WHY["budget"])
    for whole in ("«Ключ від горища»", "вигадане оповідання", "Замарстинів", "Ключ украв сусід знизу",
                  "Соломія, бібліотекарка, що все помічає — грає Ада", "Акт 1. Пропажа — 3–5",
                  "Має статися: пилюка"):
        assert whole in prompt
    assert "звертання" not in prompt and "Епізодичн" not in prompt          # v10.3.1: he names no one, plays no one
    assert "Зараз акт 1 з 2: «Пропажа», сказано 4 з 3–5" in prompt and "сказано 9" in prompt and "360" in prompt
    assert "- Ключ узяв листоноша." in prompt
    assert play_text(PLAY_, NAMES) in prompt


def test_his_brief_offers_one_move_and_never_says_what_a_member_is():
    personas = [m for m in load_roster("agora").values() if m.type == "persona"]
    for move in ("PASS", "оповідь", "подія акту", "АКТ N", "МУТАЦІЯ:", "КІНЕЦЬ", "будова актів лишається",
                 "ніщо не суперечить"):
        assert move in GM_BRIEF
    # v10.3.1 (the owner, 2026-12-09): the voice in the background — no role, no name, the word never handed on, the
    # plot moved by the act's events
    for rule in ("голос за кадром", "У тебе немає ролі", "ніколи не називаєш нікого на ім'я", "не передаєш слова",
                 "Сюжет мусить рухатися", "вводь їх по черзі"):
        assert rule in GM_BRIEF
    assert "епізодичн" not in GM_BRIEF.lower() and not any("епізодичн" in why.lower() for why in GM_WHY.values())
    assert "назви персонажа" not in GM_WHY["opening"] and "без імен" in GM_WHY["opening"]
    low = GM_BRIEF.lower()
    assert not any(w in low for w in ("модел", "бот", "штучн", "асистент", "нейро", "актор"))
    assert not outs_a_persona(GM_BRIEF, personas, on_stage=True)
    assert outs_a_persona("Ти ж бот, Соломіє.", personas, on_stage=True)                 # the rest of the list holds
    assert not outs_a_persona("Остапе, ти ж головний персонаж.", personas, on_stage=True)  # a character is the play's
    assert outs_a_persona("Остапе, ти ж головний персонаж.", personas)                    # …on the Stage alone
    assert set(GM_WHY) == {"opening", "cap", "named", "budget", "every", "silence"}                       # `stalled`: no call


# --- the call --------------------------------------------------------------------------------------------------------
def test_the_opening_is_one_call_of_kind_gm_and_its_hidden_line_is_never_sent(gm, caplog):
    now = [1500]
    opened(gm, now)
    gm.responder = Script("Сутеніє на Замарстинові.\nДесь грюкають двері.\nАКТ 1")
    with caplog.at_level(logging.INFO):
        assert tick(gm) == "opening"
    turn = gm.responder.turns[0]
    assert turn.kind == "gm" and turn.lines == [("Ich", "Завіса!")]
    assert "Ключ украв сусід знизу" in turn.instruction and GM_WHY["opening"] in turn.instruction
    assert bodies(gm) == ["Сутеніє на Замарстинові.\nДесь грюкають двері."]
    assert runs(gm)["klyuch-1000.run.json"].act == 1
    assert tick(gm) is None                                                     # once: never opened again
    assert all(s not in caplog.text for s in (*SECRETS, "Сутеніє", "Замарстин"))


def test_his_hidden_lines_move_the_act_and_keep_a_mutation_and_the_room_sees_the_text_alone(gm, caplog):
    now = [1500]
    opened(gm, now)
    gm.responder = Script("Сутеніє.", "Дзвонить дзвінок. Остапе, відчиніть.\nАКТ 2\nМУТАЦІЯ: ключ узяв листоноша")
    tick(gm)
    now[0] = 16_500                                                             # 15 s since his call: silence
    with caplog.at_level(logging.INFO):
        assert tick(gm) == "silence"
    run = runs(gm)["klyuch-1000.run.json"]
    assert (run.act, run.acts, run.mutations) == (2, ((1, 1000), (2, 16_500)), ((16_500, "ключ узяв листоноша"),))
    assert bodies(gm)[-1] == "Дзвонить дзвінок. Остапе, відчиніть."
    assert "play: act 2" in caplog.text and "play: mutation" in caplog.text
    assert all(s not in caplog.text for s in ("листоноша", "Дзвонить", "Остап"))


def test_a_reply_of_hidden_lines_alone_sends_nothing_but_moves_the_run(gm):
    now = [1500]
    opened(gm, now)
    gm.responder = Script("АКТ 2")
    tick(gm)
    assert gm.sent == [] and runs(gm)["klyuch-1000.run.json"].act == 2


def test_the_end_goes_out_then_the_run_is_done(gm, caplog):
    now = [1500]
    opened(gm, now)
    gm.stage.add("Ада", "Ось ключ!", 1600, "$a1")
    gm.responder = Script("Ключ знайшовся, і всі сміються.\nКІНЕЦЬ")
    with caplog.at_level(logging.INFO):
        tick(gm)
    assert bodies(gm) == ["Ключ знайшовся, і всі сміються."]
    run = runs(gm)["klyuch-1000.run.json"]
    assert (run.status, run.ended_ms, run.lines) == ("done", 1500, 1) and "play: done (1 lines)" in caplog.text
    assert gm.play_now() is None and tick(gm) is None


def test_one_call_at_a_time_and_a_line_calls_him_once(gm):
    now = [1500]
    opened(gm, now)
    gate: list = []

    class Slow(Script):
        async def respond(self, turn):
            self.turns.append(turn)
            await gate[0].wait()
            return Reply("Сутеніє.")

    gm.responder = Slow()

    async def go():
        gate.append(asyncio.Event())
        first = asyncio.create_task(gm.gm_tick())
        await asyncio.sleep(0.01)
        assert await gm.gm_tick() is None                                       # his reply is on its way
        gate[0].set()
        return await first
    assert asyncio.run(go()) == "opening" and len(gm.responder.turns) == 1
    now[0] = 3000
    gm.stage.add("Ich", "Клоде, що далі?", 3000, "$o1")
    gm.responder = Script("PASS")
    assert tick(gm) == "named" and bodies(gm) == ["Сутеніє."]                   # his PASS: silence
    now[0] = 3001
    assert tick(gm) is None                                                     # that line called him once


def test_an_actors_line_calls_him_at_once(gm):
    now = [1500]
    opened(gm, now)
    gm.gm_every_n = 1
    gm.responder = Script("Сутеніє.", "У двері хтось стукає.")
    tick(gm)
    now[0] = 2000
    hear(gm, ("!stage", "@ada:agora.lan", "Ось іде листоноша.", "$a1", 2000))  # no watcher: the line itself
    assert [t.instruction.endswith(GM_WHY["every"]) for t in gm.responder.turns] == [False, True]
    assert bodies(gm)[-1] == "У двері хтось стукає."


def test_at_the_cap_his_call_closes_the_play(gm, caplog):
    now = [1500]
    opened(gm, now)
    gm.responder = Script("Сутеніє.", "Усі розходяться по домівках.")
    tick(gm)
    gm.play_actor_lines = 1                                                     # 1 line × 3 actors
    for i, who in enumerate(("Ада", "Бруно", "Лілі")):
        gm.stage.add(who, f"Репліка {i}.", 2000 + i, f"$c{i}")
    now[0] = 2100
    with caplog.at_level(logging.INFO):
        assert tick(gm) == "cap"
    assert bodies(gm)[-1] == "Усі розходяться по домівках."
    run = runs(gm)["klyuch-1000.run.json"]
    assert (run.status, run.lines) == ("done", 3) and "play: done (3 lines)" in caplog.text


def test_the_breaker_ends_the_play_before_a_call_or_after_one_that_failed(gm, caplog):
    now = [1500]
    opened(gm, now)
    gm.responder = Script("Сутеніє.", muted=True)
    with caplog.at_level(logging.INFO):
        tick(gm)
    assert gm.responder.turns == [] and bodies(gm) == [GM_BREAK_LINE]
    assert runs(gm)["klyuch-1000.run.json"].status == "stopped" and "breaker" in caplog.text
    hear(gm, ("!stage", OWNER, "Завіса!", "$s2", 5000))                          # a second run
    gm.sent.clear()
    failing = Script()
    failing.on_call = lambda: setattr(failing, "blocked", "apiKeySource='x'")   # the call fails on it
    gm.responder = failing
    now[0] = 5500
    tick(gm)
    assert len(failing.turns) == 1 and bodies(gm) == [GM_BREAK_LINE]
    assert runs(gm)["klyuch-5000.run.json"].status == "stopped"


def test_a_play_that_ended_meanwhile_drops_his_line_and_its_marks(gm):
    now = [1500]
    opened(gm, now)
    gm.responder = Script("Сутеніє.\nАКТ 2",
                          on_call=lambda: save_run(gm.plays_dir, end_run(gm.play_now()[0], "stopped", 1600)))
    tick(gm)
    run = runs(gm)["klyuch-1000.run.json"]
    assert gm.sent == [] and (run.status, run.act) == ("stopped", 1)


def test_a_run_he_did_not_open_is_followed_from_now_never_opened_again(gm):
    now = [9000]
    gm.clock = lambda: now[0]
    save_run(gm.plays_dir, start_run("klyuch", 1000))                           # a restart mid-play
    gm.responder = Script("Сутеніє.")
    assert tick(gm) is None and gm.responder.turns == []
    now[0] = 24_000
    assert tick(gm) == "silence"


def test_a_budget_call_that_forgets_its_mark_still_moves_the_act_and_the_last_ends_the_play(gm, caplog):
    """Code review v10.2 #1: act 1's budget (3–5) spent, his narration with no «АКТ 2» — the code moves the act; act
    2's budget (4–6) spent, no «КІНЕЦЬ» — the play is over, `done`."""
    now = [1500]
    opened(gm, now)
    gm.responder = Script("Сутеніє.\nАКТ 1", "Дзвонить дзвінок.", "Усі мовчать.")
    tick(gm)
    for i in range(5):
        gm.stage.add(("Ада", "Бруно", "Лілі")[i % 3], f"Репліка {i}.", 2000 + i, f"$a{i}")
    now[0] = 2100
    with caplog.at_level(logging.INFO):
        assert tick(gm) == "budget"
    run = runs(gm)["klyuch-1000.run.json"]
    assert (run.status, run.act, run.acts) == ("running", 2, ((1, 1000), (2, 2100))) and "play: act 2" in caplog.text
    for i in range(6):
        gm.stage.add(("Ада", "Бруно", "Лілі")[i % 3], f"Далі {i}.", 3000 + i, f"$b{i}")
    now[0] = 3100
    assert tick(gm) == "budget"
    run = runs(gm)["klyuch-1000.run.json"]
    assert (run.status, run.lines) == ("done", 11) and bodies(gm)[-1] == "Усі мовчать."
    assert gm.play_now() is None


def test_a_stalled_stage_ends_the_play_after_his_quiet_calls_and_an_actors_line_resets_them(gm, caplog):
    """Code review v10.2 #2: nobody answers his opening and two silences — the next silence is no call but the end,
    «Вистава переривається.» and `stopped`, so a stalled play never calls him every 15 s nor holds Agora's pause."""
    now = [1500]
    opened(gm, now)
    gm.responder = Script("Сутеніє.", "Тиша.", "Знову тиша.", "Ще одна.", "І ще.")
    assert tick(gm) == "opening"
    now[0] = 16_500
    assert tick(gm) == "silence"
    gm.stage.add("Ада", "Я тут.", 20_000, "$a1")                               # an actor answers: the count resets
    now[0] = 35_000
    assert tick(gm) == "silence"
    now[0] = 50_000
    assert tick(gm) == "silence"
    now[0] = 65_000
    assert tick(gm) == "silence" and len(gm.responder.turns) == 5                  # 3 quiet calls since Ада's line
    now[0] = 80_000
    with caplog.at_level(logging.INFO):
        assert tick(gm) == "stalled"
    assert len(gm.responder.turns) == 5 and bodies(gm)[-1] == GM_BREAK_LINE           # no call for it
    run = runs(gm)["klyuch-1000.run.json"]
    assert (run.status, run.ended_ms, run.lines) == ("stopped", 80_000, 1)
    assert "play: stopped klyuch (stalled, 1 lines)" in caplog.text and gm.play_now() is None
