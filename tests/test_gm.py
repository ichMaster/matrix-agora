"""v10.2 (AGORA-295) — the game master's pure parts: a run's identity and its state written by one writer, his hidden
lines, the start and stop words, the cast line, the latest approved play and `gm_due`. Made-up plays and lines only;
the canon is never read."""

import asyncio
import json
import os

import pytest

from agents.plays import (
    CAST_PREFIX,
    Run,
    apply_marks,
    cast_line,
    end_run,
    finished_runs,
    is_start,
    is_stop,
    latest_approved,
    load_run,
    parse_play,
    run_path,
    running_play,
    save_run,
    settle_run,
    stage_marks,
    start_run,
)
from agents.roster import Member
from agents.turns import GM_QUIET_MAX, GM_REASONS, gm_due
from tests.test_play_memory import NoteLLM
from tests.test_plays import PLAY
from tests.test_stage_room import make_agent

PLAY_ = parse_play(PLAY, "klyuch")  # ada → Соломія, bruno → Остап, lili → Віра


# --- the run state: one file per run, one writer ---------------------------------------------------------------------
def test_a_run_goes_from_its_start_through_its_marks_to_its_end_and_back_from_its_file(tmp_path):
    run = start_run("klyuch", 1000)
    assert (run.status, run.act, run.started_ms, run.acts, run.key) == ("running", 1, 1000, ((1, 1000),),
                                                                         "klyuch@1000")
    run = apply_marks(run, [("act", 1), ("act", 2), ("mutation", "Ключ узяв листоноша."), ("act", 1)], 5000)
    assert (run.act, run.acts, run.act_started_ms) == (2, ((1, 1000), (2, 5000)), 5000)  # forward only
    assert run.mutations == ((5000, "Ключ узяв листоноша."),)
    path = save_run(tmp_path, run)
    assert path == tmp_path / "klyuch-1000.run.json" == run_path(tmp_path, run)
    assert oct(path.stat().st_mode & 0o777) == "0o600"
    assert load_run(path) == run
    done = apply_marks(run, [("end", None), ("act", 3), ("mutation", "Пізно.")], 9000, lines=12)
    assert (done.status, done.ended_ms, done.lines, done.act, done.mutations) == ("done", 9000, 12, 2, run.mutations)
    save_run(tmp_path, done)
    assert load_run(path) == done and sorted(p.name for p in tmp_path.iterdir()) == ["klyuch-1000.run.json"]
    raw = json.loads(path.read_text(encoding="utf-8"))
    assert raw["acts"] == [{"n": 1, "ts": 1000}, {"n": 2, "ts": 5000}]
    assert raw["mutations"] == [{"ts": 5000, "text": "Ключ узяв листоноша."}]


def test_a_run_ends_done_or_stopped_once():
    run = start_run("klyuch", 1000)
    stopped = end_run(run, "stopped", 4000, lines=3)
    assert (stopped.status, stopped.ended_ms, stopped.lines) == ("stopped", 4000, 3)
    assert end_run(stopped, "done", 8000) == stopped                    # over: as it was
    assert apply_marks(stopped, [("act", 2)], 9000) == stopped
    with pytest.raises(ValueError):
        end_run(run, "running", 4000)


def test_v10_1s_run_file_still_reads_and_keeps_its_bare_id(tmp_path):
    (tmp_path / "klyuch.run.json").write_text(json.dumps({"play": "klyuch", "status": "done", "act": 2,
                                                           "started_ms": 7, "ended_ms": 9, "lines": 4}),
                                              encoding="utf-8")
    run = load_run(tmp_path / "klyuch.run.json")
    assert (run.key, run.acts, run.mutations, run.act_started_ms, run.legacy) == ("klyuch", (), (), 7, True)
    assert run_path(tmp_path, run) == tmp_path / "klyuch.run.json"
    broken = {"play": "x", "status": "running", "acts": [{"n": "a"}, 5, {"n": 2, "ts": 3}],
              "mutations": [{"text": ""}, {"ts": 1}, {"ts": 4, "text": "Так."}]}
    (tmp_path / "x-1.run.json").write_text(json.dumps(broken), encoding="utf-8")
    run = load_run(tmp_path / "x-1.run.json")
    assert (run.acts, run.mutations, run.legacy) == (((2, 3),), ((4, "Так."),), False)


def test_the_same_play_twice_is_two_runs_and_the_newest_running_one_is_the_play(tmp_path):
    canon = tmp_path / "canon"
    canon.mkdir()
    (canon / "klyuch.md").write_text(PLAY, encoding="utf-8")
    save_run(tmp_path, end_run(start_run("klyuch", 1000), "done", 2000))
    save_run(tmp_path, start_run("klyuch", 3000))
    assert running_play(tmp_path, canon)[0].key == "klyuch@3000"
    assert [r.key for r in finished_runs(tmp_path)] == ["klyuch@1000"]


def test_the_same_play_performed_twice_is_remembered_twice(tmp_path):
    """Code review v10.1 #6: `<name>.plays.json` keeps a run's key — a v10.1 entry (a bare id) still counts for its
    own file — so a second performance is remembered too, and each once."""
    agent = make_agent(tmp_path)
    agent.llm = NoteLLM()
    agent.plays_canon.mkdir(parents=True)
    (agent.plays_canon / "klyuch.md").write_text(PLAY, encoding="utf-8")
    agent.plays_dir.mkdir(parents=True)
    (agent.plays_dir / "klyuch.run.json").write_text(json.dumps({"play": "klyuch", "status": "done"}),
                                                     encoding="utf-8")
    agent.plays_file.parent.mkdir(parents=True, exist_ok=True)
    agent.plays_file.write_text(json.dumps({"remembered": ["klyuch"]}), encoding="utf-8")   # v10.1's entry
    assert asyncio.run(agent.play_tick()) == 0
    save_run(agent.plays_dir, end_run(start_run("klyuch", 1000), "done", 2000, 12))
    save_run(agent.plays_dir, end_run(start_run("klyuch", 3000), "stopped", 4000, 5))
    assert asyncio.run(agent.play_tick()) == 2
    assert asyncio.run(agent.play_tick()) == 0
    remembered = json.loads(agent.plays_file.read_text(encoding="utf-8"))["remembered"]
    assert remembered == ["klyuch", "klyuch@1000", "klyuch@3000"]


def test_a_run_no_actor_spoke_in_is_never_remembered_and_never_looked_at_again(tmp_path, caplog):
    """Code review v10.2 #3: «Завіса!» then «Стоп» at once — a run of 0 lines — leaves no journal line and no note;
    v10.1's hand-written run (its `lines` by hand) is remembered as before."""
    agent = make_agent(tmp_path)
    agent.llm = NoteLLM()
    agent.plays_canon.mkdir(parents=True)
    (agent.plays_canon / "klyuch.md").write_text(PLAY, encoding="utf-8")
    save_run(agent.plays_dir, end_run(start_run("klyuch", 1000), "stopped", 1500, 0))
    with caplog.at_level("INFO"):
        assert asyncio.run(agent.play_tick()) == 0
    assert "play: klyuch not remembered (no actor spoke)" in caplog.text and agent.llm.calls == []
    assert not list(agent.memory_file.parent.glob("*.days/*.talk.md"))
    assert json.loads(agent.plays_file.read_text(encoding="utf-8"))["remembered"] == ["klyuch@1000"]
    (agent.plays_dir / "klyuch.run.json").write_text(json.dumps({"play": "klyuch", "status": "done"}),
                                                     encoding="utf-8")       # v10.1's, `lines` 0
    assert asyncio.run(agent.play_tick()) == 1


# --- his hidden lines ------------------------------------------------------------------------------------------------
def test_the_hidden_lines_are_read_and_taken_out_wherever_they_stand():
    text, marks = stage_marks("Сутеніє. Остапе, ти чуєш?\nАКТ 2\nмутація: ключ узяв листоноша\nКінець.")
    assert text == "Сутеніє. Остапе, ти чуєш?"
    assert marks == [("act", 2), ("mutation", "ключ узяв листоноша"), ("end", None)]
    text, marks = stage_marks("**АКТ 3**\nДзвонить дзвінок.\n\n«Мутація — у сусіда є кузен»\n\nСоломіє?")
    assert text == "Дзвонить дзвінок.\n\nСоломіє?" and marks == [("act", 3), ("mutation", "у сусіда є кузен")]


def test_a_message_of_marks_alone_is_nothing_and_prose_about_an_act_stays():
    assert stage_marks("АКТ 2\n\nКІНЕЦЬ") == ("", [("act", 2), ("end", None)])
    prose = "Це був акт милосердя.\nАкт другий почався тихо.\nНарешті кінець зими."
    assert stage_marks(prose) == (prose, [])
    assert stage_marks("") == ("", [])


# --- the start, the stop and the cast line --------------------------------------------------------------------------
@pytest.mark.parametrize("text,start,stop", [
    ("Завіса!", True, False), ("завіса", True, False), ("Починаймо!!!", True, False), ("Завіса! Починаймо.", True, False),
    ("Стоп", False, True), ("СТОП!", False, True), ("стоп, стоп", False, True),
    ("Завіса впала", False, False), ("Стоп, а де ключ?", False, False), ("стоп 2", False, False), ("", False, False),
    ("…", False, False),
])
def test_the_start_and_the_stop_are_lines_of_their_words_alone(text, start, stop):
    assert (is_start(text), is_stop(text)) == (start, stop)


def test_the_cast_line_names_each_character_and_its_actor_in_the_casts_order():
    line = cast_line(PLAY_, {"ada": "Ада", "bruno": "Бруно", "lili": "Лілі"})
    assert line == f"{CAST_PREFIX} Соломія — Ада; Остап — Бруно; Віра — Лілі."
    assert line.startswith("Дійові особи і виконавці:")


def test_a_character_with_its_actors_own_name_is_said_by_its_description():
    """v10.3.1 (the owner, 2026-12-09: «Не треба нових імен»): Ада plays Ада — the cast line gives her part, never
    «Ада — Ада»; a character of another name is said as before."""
    own = parse_play(PLAY.replace("- ada → Соломія", "- ada → Ада").replace("- lili → Віра", "- lili → лілі"), "k")
    line = cast_line(own, {"ada": "Ада", "bruno": "Бруно", "lili": "Лілі"})
    assert line == (f"{CAST_PREFIX} Ада — бібліотекарка, що все помічає; Остап — Бруно; лілі — сусідка зверху.")


# --- the latest approved play ---------------------------------------------------------------------------------------
def _play(folder, play_id, text, mtime_s):
    path = folder / f"{play_id}.md"
    path.write_text(text, encoding="utf-8")
    os.utime(path, (mtime_s, mtime_s))


def test_the_latest_approved_play_is_the_newest_approved_file(tmp_path, caplog):
    canon, state = tmp_path / "canon", tmp_path / "state"
    canon.mkdir()
    state.mkdir()
    assert latest_approved(canon, state) is None
    _play(canon, "old", PLAY, 1000)
    _play(canon, "draft", PLAY.replace("Статус: approved", "Статус: draft"), 3000)
    _play(state, "broken", PLAY.replace("## Ядро", "## Таємна вежа"), 4000)
    (state / "klyuch-5.run.json").write_text("{}", encoding="utf-8")                     # never a play
    with caplog.at_level("INFO"):
        assert latest_approved(canon, state).id == "old"
    assert "broken" in caplog.text and "Таємна" not in caplog.text and "Ключ" not in caplog.text
    _play(state, "hermes", PLAY.replace("Ключ від горища", "Інша"), 2000)
    assert latest_approved(canon, state).id == "hermes"
    _play(state, "old", PLAY.replace("Ключ від горища", "Підміна"), 9000)               # the canon's wins its id
    assert latest_approved(canon, state).id == "hermes"


# --- gm_due ---------------------------------------------------------------------------------------------------------
ADA = Member("ada", "@ada:agora.lan", "Ада", ("ада", "адо"))
BRUNO = Member("bruno", "@bruno:agora.lan", "Бруно", ("бруно",))
LILI = Member("lili", "@lili:agora.lan", "Лілі", ("лілі",), type="bridge", engine="lumi-http")
CLAUDE = Member("claude", "@claude:agora.lan", "Клод", ("клод", "клоде"), type="assistant", engine="claude-sdk")
CAST = [ADA, BRUNO, LILI]
RUN = start_run("klyuch", 0)  # act 1: «Пропажа», 3–5


def due(lines, *, run=RUN, now_ms=None, last_call_ms=1, pending=False, actor_lines=120, every_n=4, silence_s=15,
        quiet_calls=0):
    now = now_ms if now_ms is not None else (lines[-1][1] if lines else 0) + 1
    return gm_due(lines, play=PLAY_, run=run, cast=CAST, gm=CLAUDE, owner_name="Ich", now_ms=now,
                  last_call_ms=last_call_ms, pending=pending, actor_lines=actor_lines, every_n=every_n,
                  silence_s=silence_s, quiet_calls=quiet_calls)


FIVE = [("Ада", 10, "Раз."), ("Бруно", 20, "Два."), ("Лілі", 30, "Три."), ("Ада", 40, "Чотири."),
        ("Бруно", 50, "П'ять.")]  # act 1's budget: 3–5


def test_each_trigger_on_its_own_input():
    assert due([("Ich", 0, "Завіса!")], last_call_ms=None) == "opening"
    assert due(FIVE[:3], actor_lines=1) == "cap"                                       # 1 line × 3 actors
    assert due([("Ich", 10, "Клоде, що далі?")]) == "named"
    assert due([("Ада", 10, "Ось іде листоноша.")]) is None                           # v10.3.1: no minor characters
    assert due(FIVE, every_n=9) == "budget"
    assert due([("Ада", 10, "Раз."), ("Бруно", 20, "Два.")], every_n=2) == "every"
    assert due([("Ада", 10, "Раз.")], now_ms=15_010) == "silence"
    assert due([("Ада", 10, "Раз.")], now_ms=15_009) is None
    assert set(GM_REASONS) == {"opening", "cap", "named", "budget", "every", "silence", "stalled"}


def test_the_triggers_go_in_their_order():
    lines = [("Ада", 10, "Раз."), ("Лілі", 15, "Два."), ("Бруно", 20, "Листоноша!"), ("Ich", 30, "Клоде!")]
    assert due(lines, last_call_ms=None) == "opening"
    assert due(lines, actor_lines=1) == "cap"
    assert due(lines) == "named"
    assert due(lines[:3], every_n=3) == "every"
    assert due(FIVE, every_n=5) == "budget"


def test_never_while_his_reply_is_on_its_way():
    for lines in ([("Ich", 0, "Завіса!")], [("Ich", 10, "Клоде?")], [("Ада", 10, "Листоноша!")]):
        assert due(lines, pending=True, last_call_ms=None) is None
        assert due(lines, pending=True, now_ms=10**9) is None


def test_a_line_calls_him_once():
    """Only a line newer than his last call counts — his call (even a PASS) answered it."""
    assert due([("Ich", 10, "Клоде, що далі?")], last_call_ms=10) is None
    assert due([("Ада", 10, "Ось іде листоноша.")], last_call_ms=11) is None
    assert due(FIVE, last_call_ms=50, every_n=9) is None                               # the act's budget: once
    assert due([*FIVE, ("Лілі", 60, "Шість.")], last_call_ms=50, every_n=9) is None
    more = [*FIVE, ("Лілі", 60, "Шість."), ("Ада", 70, "Сім.")]
    assert due(more, last_call_ms=55, every_n=3) is None                               # 2 since his call
    assert due([*more, ("Бруно", 80, "Вісім.")], last_call_ms=55, every_n=3) == "every"  # 3 since his call
    assert due([("Ада", 10, "Раз.")], last_call_ms=10_000, now_ms=24_999) is None       # silence from his call


def test_a_character_named_by_an_actor_calls_him_never_and_the_audience_never_counts():
    """v10.3.1 (the owner): he plays no one — a name in an actor's line is the actors' turn alone."""
    assert due([("Ада", 10, "Остапе, листоноша прийшов!")]) is None
    assert due([("Ich", 10, "Листоноша!"), ("Ich", 20, "Раз."), ("Ich", 30, "Два.")], every_n=2) is None
    assert due([("Клод", 10, "Входить листоноша.")]) is None                            # his own line


def test_the_budget_is_the_current_acts_counted_from_its_start():
    act2 = apply_marks(RUN, [("act", 2)], 25)                                          # «Слід», 4–6
    lines = [("Ада", 10, "Раз."), ("Бруно", 20, "Два."), ("Ада", 30, "Три."), ("Бруно", 40, "Чотири."),
             ("Ада", 50, "П'ять.")]
    assert due(lines, run=act2, every_n=9) is None                                     # 3 lines in act 2 of its 6
    lines += [("Бруно", 60, "Шість."), ("Ада", 70, "Сім."), ("Бруно", 80, "Вісім.")]
    assert due(lines, run=act2, every_n=9) == "budget"
    assert due(lines, run=Run("klyuch", "running", 7, 0), every_n=9) is None           # no such act: no budget


# --- code review v10.2 #1: the play's shape never hangs on a line the model forgot -----------------------------------
def test_at_an_acts_budget_the_act_moves_his_mark_or_not_and_the_last_ends_the_play():
    moved = settle_run(RUN, [], "budget", PLAY_, 500, lines=5)                       # no «АКТ 2»: moved by code
    assert (moved.status, moved.act, moved.acts) == ("running", 2, ((1, 0), (2, 500)))
    assert settle_run(RUN, [("act", 2)], "budget", PLAY_, 500) == moved              # his own: the same, once
    assert settle_run(RUN, [], "every", PLAY_, 500) == RUN                            # another reason: his marks alone
    last = settle_run(moved, [("mutation", "Ключ у листоноші.")], "budget", PLAY_, 900, lines=11)
    assert (last.status, last.ended_ms, last.lines, last.act) == ("done", 900, 11, 2)  # the last act's: the end
    assert last.mutations == ((900, "Ключ у листоноші."),)
    assert settle_run(RUN, [("end", None)], "budget", PLAY_, 500, lines=5).status == "done"


def test_no_act_past_the_plays_last_and_the_cap_ends_it_as_before():
    assert settle_run(RUN, [("act", 3)], "every", PLAY_, 500) == RUN                 # «АКТ 3» of two: nothing
    assert apply_marks(RUN, [("act", 7)], 500).act == 7                               # unbounded without the play
    assert apply_marks(RUN, [("act", 7)], 500, last_act=2) == RUN
    capped = settle_run(RUN, [("act", 2)], "cap", PLAY_, 500, lines=360)
    assert (capped.status, capped.act, capped.lines) == ("done", 2, 360)
    over = end_run(RUN, "stopped", 400, 3)
    assert settle_run(over, [("act", 2)], "budget", PLAY_, 500) == over              # a run over takes nothing


# --- code review v10.2 #2: a stalled Stage ends, never a call every 15 s ---------------------------------------------
def test_a_silent_stage_after_his_quiet_calls_is_stalled_and_anything_else_still_calls_him():
    one = [("Ада", 10, "Раз.")]
    assert GM_QUIET_MAX == 3
    assert due(one, now_ms=15_010, quiet_calls=GM_QUIET_MAX - 1) == "silence"
    assert due(one, now_ms=15_010, quiet_calls=GM_QUIET_MAX) == "stalled"
    assert due(one, now_ms=15_009, quiet_calls=GM_QUIET_MAX) is None                  # not silent yet: nothing
    assert due([("Ich", 10, "Клоде, ти тут?")], now_ms=15_010, quiet_calls=9) == "named"  # the owner: answered
    assert due(FIVE, every_n=9, quiet_calls=9) == "budget"
