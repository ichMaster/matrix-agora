"""v5.4 — the Agora recording: the period his answer names, the plan of pieces, the opening (pure); the assembly."""

import asyncio
import os
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from agents import recording as rec
from agents.logic import BANNED_RE
from agents.recording import (
    CLOSING,
    RECORD_SKILL,
    Event,
    Piece,
    now_line,
    opening_line,
    plan_recording,
    recording_mark,
)

TZ = "Europe/Kyiv"
OWNER, ADA, BRUNO, KIT, HERMES = "@ich:agora.lan", "@ada:agora.lan", "@bruno:agora.lan", "@kit:agora.lan", "@hermes:agora.lan"
MEMBERS = {ADA, BRUNO, KIT}


def ms(day, hour, minute=0, second=0):
    return int(datetime(2026, 10, day, hour, minute, second, tzinfo=ZoneInfo(TZ)).timestamp() * 1000)


# --- the skill: the period his answer names ----------------------------------------------------------------------
@pytest.mark.parametrize("answer,words,period", [
    ("Зараз зберу тобі вечір.\nЗАПИС: 2026-10-19 17:00 — 2026-10-19 19:00", "Зараз зберу тобі вечір.",
     (ms(19, 17), ms(19, 19))),
    ("Лови.\n**ЗАПИС: 2026-10-19 17.30 – 2026-10-19 19:05**", "Лови.", (ms(19, 17, 30), ms(19, 19, 5))),
    ("ЗАПИС: 2026-10-19 22:00 - 2026-10-20 02:00", "", (ms(19, 22), ms(20, 2))),            # across midnight
    ("Увесь учорашній.\n«ЗАПИС: 2026-10-19 00:00 — 2026-10-19 24:00»", "Увесь учорашній.", (ms(19, 0), ms(20, 0))),
    ("Збираю.\nЗАПИС: 2026-10-20 00:00 — 2026-10-20 23:59", "Збираю.", (ms(20, 0), ms(20, 14))),  # never past now
])
def test_the_period_line_is_read_and_never_sent(answer, words, period):
    assert recording_mark(answer, ms(20, 14), TZ) == (words, period)


@pytest.mark.parametrize("answer,words", [
    ("Зараз зберу тобі вечір. ЗАПИС: 2026-10-19 17:00 — 2026-10-19 19:00", "Зараз зберу тобі вечір."),
    ("Лови вечір.\n```\nЗАПИС: 2026-10-19 17:00 — 2026-10-19 19:00\n```", "Лови вечір."),
    ("Лови вечір. `ЗАПИС: 2026-10-19 17:00 — 2026-10-19 19:00`.", "Лови вечір."),
])
def test_the_period_line_after_his_sentence_or_in_a_fence_is_read_too(answer, words):
    """v5.4 review #1: on the same line as his words the mark was sent to the owner as is, and nothing recorded."""
    assert recording_mark(answer, ms(20, 14), TZ) == (words, (ms(19, 17), ms(19, 19)))


@pytest.mark.parametrize("answer", [
    "Збираю.\nЗАПИС: 2026-10-19 19:00 — 2026-10-19 17:00",        # ends before it starts
    "Збираю.\nЗАПИС: 2026-10-17 10:00 — 2026-10-19 10:00",        # two days
    "Збираю.\nЗАПИС: 2026-10-21 10:00 — 2026-10-21 12:00",        # tomorrow
    "Збираю.\nЗАПИС: 2026-13-40 10:00 — 2026-10-19 12:00",        # no such day
])
def test_a_wrong_period_records_nothing_and_the_line_is_still_never_sent(answer):
    assert recording_mark(answer, ms(20, 14), TZ) == ("Збираю.", None)


def test_an_answer_with_no_line_is_just_an_answer():
    assert recording_mark("Привіт! Як ти?", ms(20, 14), TZ) == ("Привіт! Як ти?", None)
    assert recording_mark("Про запис: Ада просила ЗАПИС у студії.", ms(20, 14), TZ)[1] is None


def test_yesterday_across_the_dst_switch_is_its_whole_local_day():
    """2026-10-25: Kyiv falls back an hour — that day is 25 hours long, and still a day."""
    now = int(datetime(2026, 10, 26, 12, 0, tzinfo=ZoneInfo(TZ)).timestamp() * 1000)
    _, (start, end) = recording_mark("ЗАПИС: 2026-10-25 00:00 — 2026-10-26 00:00", now, TZ)
    assert end - start == 25 * 3600 * 1000


def test_the_skill_and_the_time_now():
    assert "ЗАПИС: РРРР-ММ-ДД ГГ:ХХ — РРРР-ММ-ДД ГГ:ХХ" in RECORD_SKILL and not BANNED_RE.search(RECORD_SKILL)
    assert now_line(ms(20, 1, 5), TZ) == "Зараз: вівторок, 20 жовтня 2026, 01:05."


# --- the plan -------------------------------------------------------------------------------------------------------
def text(sender, body, ts, eid=None, edit=False):
    return Event(eid or f"$t{ts}", sender, ts, "text", body, edit=edit)


def voice(sender, ts, caption=None, mime="audio/ogg"):
    return Event(f"$v{ts}", sender, ts, "audio", "Голосове повідомлення", mxc=f"mxc://agora.lan/{ts}", mime=mime,
                 caption=caption)


def test_each_kind_of_line_becomes_its_piece():
    t = ms(19, 10)
    events = [
        voice(OWNER, t, mime="audio/mp4"),                       # the owner's voice → as it is
        text(HERMES, "🎙 Ich: Адо, як ти?", t + 2000),           # his transcript → left out
        voice(ADA, t + 5000),                                    # Ada's voice…
        text(ADA, "Добре, дякую!", t + 6000),                    # …and its words, consumed
        text(OWNER, "А ти, Бруно?", t + 9000),                   # the owner typed → spoken in his voice
        text(BRUNO, "Я в горах.", t + 12000),                    # Bruno text-only (over budget) → spoken in his
        text(KIT, "*мружиться*", t + 14000),                     # an action purr → left out
        voice(KIT, t + 15000),
        text(KIT, "Мрррр.", t + 15500),
        text(BRUNO, "* Я в горах!", t + 16000, edit=True),       # an edit → left out
        text("@mallory:agora.lan", "привіт", t + 17000),         # a stranger → left out
    ]
    plan = plan_recording(events, OWNER, MEMBERS)
    assert [(p.kind, p.speaker) for p in plan] == [("audio", OWNER), ("audio", ADA), ("speak", OWNER),
                                                   ("speak", BRUNO), ("audio", KIT)]
    assert plan[0].mime == "audio/mp4" and plan[2].text == "А ти, Бруно?" and plan[3].text == "Я в горах."


def test_a_voice_with_no_text_and_a_late_text_and_a_caption():
    t = ms(19, 10)
    plan = plan_recording([voice(ADA, t, caption="Слова в підписі."),        # a voice-only line of 2026-10-18
                           voice(BRUNO, t + 1000),
                           text(BRUNO, "Пізній рядок.", t + 1000 + 31_000)],   # past 30 s: its own line
                          OWNER, MEMBERS)
    assert [(p.kind, p.speaker) for p in plan] == [("audio", ADA), ("audio", BRUNO), ("speak", BRUNO)]


def test_a_long_silence_gets_a_pause():
    plan = plan_recording([text(OWNER, "Привіт", ms(19, 10)), text(OWNER, "Я тут", ms(19, 10, 10)),
                           text(OWNER, "Знову я", ms(19, 17, 5))], OWNER, MEMBERS)
    assert [p.kind for p in plan] == ["speak", "speak", "gap", "speak"] and plan[2].ts == ms(19, 17, 5)


def test_an_empty_stretch_is_an_empty_plan():
    assert plan_recording([text(HERMES, "🎙 Ich: x", ms(19, 10))], OWNER, MEMBERS) == []


# --- the spoken words ------------------------------------------------------------------------------------------------
def test_the_opening_and_the_closing():
    assert opening_line(ms(19, 10, 5), ms(19, 23, 40), TZ) == "Агора, 19 жовтня, з десятої до двадцять третьої."
    assert opening_line(ms(19, 0, 5), ms(19, 1, 0), TZ) == "Агора, 19 жовтня, з опівночі до першої."
    assert CLOSING and Piece("gap").kind == "gap"
    assert not hasattr(rec, "gap_line")                  # no spoken time before a line (the owner, 2026-10-20)


# --- the assembly (ffmpeg mocked) -----------------------------------------------------------------------------------

def _read(path: str) -> bytes:
    return Path(path).read_bytes()


class FakeProc:
    def __init__(self, code=0, out=b"\x01\x00" * 100):
        self.returncode, self.out, self.input = code, out, "unset"

    async def communicate(self, input=None):
        self.input = input
        return self.out, b""


def test_the_decode_reads_a_file_or_raw_pcm_and_levels_it(monkeypatch):
    seen = []

    async def fake_exec(*argv, **kw):
        seen.append(argv)
        if "-i" in argv and argv[argv.index("-i") + 1] != "pipe:0":
            assert _read(argv[argv.index("-i") + 1]) == b"OggS-voice"   # the file exists while ffmpeg reads it
        return FakeProc()

    monkeypatch.setattr(rec.asyncio, "create_subprocess_exec", fake_exec)
    assert asyncio.run(rec.decode_to_pcm(b"OggS-voice")) == b"\x01\x00" * 100
    path = seen[0][seen[0].index("-i") + 1]
    assert not os.path.exists(path)                                       # removed after
    assert asyncio.run(rec.decode_to_pcm(b"\x00\x00" * 10, raw=True))
    assert seen[1][-9:] == ("-af", rec.LOUDNORM, "-f", "s16le", "-ar", "24000", "-ac", "1", "pipe:1")
    assert seen[1][4:12] == ("-f", "s16le", "-ar", "24000", "-ac", "1", "-i", "pipe:0")


def test_a_failed_decode_is_none(monkeypatch):
    async def fake_exec(*argv, **kw):
        return FakeProc(code=1, out=b"")

    monkeypatch.setattr(rec.asyncio, "create_subprocess_exec", fake_exec)
    assert asyncio.run(rec.decode_to_pcm(b"x")) is None


def test_silence_and_the_split_never_cuts_a_piece():
    assert len(rec.silence(0.5)) == 24000 and rec.pcm_seconds(rec.silence(2)) == 2
    assert rec.split_parts([1000, 1000, 1000, 1000], 3600) == [[0, 1, 2], [3]]
    assert rec.split_parts([5000, 10], 3600) == [[0], [1]]                 # a long piece is a part of its own
    assert rec.split_parts([], 3600) == []


def test_the_assembly_pads_lines_and_marks_and_encodes_each_part(monkeypatch):
    encoded = []

    async def fake_encode(pcm):
        encoded.append(pcm)
        return b"OggS" + bytes([len(encoded)])

    monkeypatch.setattr(rec, "encode_opus", fake_encode)
    line, mark = b"\x10\x00" * 24000, b"\x20\x00" * 12000                 # 1 s and 0.5 s
    parts = asyncio.run(rec.assemble([(line, False), (mark, True), (line, False)], max_s=10))
    assert len(parts) == 1 and parts[0][0] == b"OggS\x01"
    expected_s = (0.5 + 1) + (1.5 + 0.5 + 1.5) + (0.5 + 1) + 0.5
    assert parts[0][1] == int(expected_s * 1000)
    parts = asyncio.run(rec.assemble([(line, False)] * 3, max_s=3))       # 1.5 s each → two parts
    assert len(parts) == 2


def test_a_failed_encode_gives_no_recording(monkeypatch):
    async def fail(pcm):
        return None

    monkeypatch.setattr(rec, "encode_opus", fail)
    assert asyncio.run(rec.assemble([(b"\x00\x00", False)])) == []


# --- v10.3: the recording of a play (pure) ---------------------------------------------------------------------------
CLAUDE, MIA, LILI = "@claude:agora.lan", "@mia:agora.lan", "@lili:agora.lan"
NAMES = {"ada": "Ада", "mia": "Мія", "lili": "Лілі"}


def made_up_play(sources="А. Автор, «Перша історія» (1890) — хребет; Б. Інший, «Друга історія» (1910) — манера"):
    """A made-up play — never the canon's."""
    from agents.plays import Act, Play, Role
    cast = (Role("ada", "Ганна", "кондукторка", ("ганна", "ганно")),
            Role("mia", "Соня", "студентка", ("соня", "соню")),
            Role("lili", "Віра", "пасажирка", ("віра", "віро")))
    acts = (Act(1, "Зупинка", 2, 4, ""), Act(2, "Чутки", 2, 4, ""), Act(3, "Вогні", 2, 4, ""))
    return Play("2026-12-09-test", "Нічний рейс", sources, "Львів", "approved", "ядро", cast, acts)


def made_up_run(status="done", act=3, acts=((1, 0), (2, 0), (3, 0)), started=None, ended=None, mutations=()):
    from agents.plays import Run
    started = ms(19, 20) if started is None else started
    return Run("2026-12-09-test", status, act, started, ended if ended is not None else ms(19, 20, 10), 6, acts,
               mutations)


def test_the_plays_opening_names_the_title_and_the_works_alone():
    assert rec.play_opening(made_up_play()) == ("Радіотеатр Агори. Гермес представляє: «Нічний рейс», за мотивами: "
                                                "А. Автор, «Перша історія»; Б. Інший, «Друга історія».")
    assert rec.play_opening(made_up_play(sources="")) == "Радіотеатр Агори. Гермес представляє: «Нічний рейс»."
    assert rec.spoken_sources("В. Третій, «Лист» — доказ на видноті") == "В. Третій, «Лист»"


def test_the_plays_closing_names_the_cast_the_game_master_and_a_stop():
    done = rec.play_closing(made_up_play(), NAMES, "Клод", made_up_run())
    assert done == ("Грали: Ада — Ганна, Мія — Соня, Лілі — Віра. Від автора — Клод. "
                    "Записав Гермес, ваш вісник.")
    stopped = rec.play_closing(made_up_play(), NAMES, "Клод", made_up_run(status="stopped", act=2))
    assert stopped.startswith("Виставу зупинено в другому акті. Грали: Ада — Ганна")
    assert "кондукторка" not in done and "ядро" not in done          # the character's name alone, never the core


def test_a_cast_of_their_own_names_is_named_once_in_the_closing():
    """v10.3.1 (the owner): Ада plays Ада — «Грали: Ада, Мія, …», never «Ада — Ада»; Claude is the narrator alone."""
    from dataclasses import replace
    play = made_up_play()
    own = replace(play, cast=tuple(replace(r, name=NAMES[r.localpart]) if r.localpart != "lili" else r
                                   for r in play.cast))
    assert rec.play_closing(own, NAMES, "Клод", made_up_run()) == (
        "Грали: Ада, Мія, Лілі — Віра. Від автора — Клод. Записав Гермес, ваш вісник.")


def test_a_plays_plan_holds_the_cast_and_the_game_master_with_a_pause_at_each_act():
    t = ms(19, 20)
    run = made_up_run(acts=((1, t), (2, t + 40_000), (3, t + 80_000)), started=t, ended=t + 120_000)
    events = [
        text(OWNER, "Завіса!", t - 2_000),                                 # before the run: the audience
        voice(CLAUDE, t + 1_000), text(CLAUDE, "Дійові особи і виконавці: …", t + 1_500),
        voice(ADA, t + 10_000), text(ADA, "Квитки, будь ласка.", t + 10_500),
        text(LILI, "Я до кінцевої.", t + 20_000),                         # her text alone → spoken in her voice
        text(OWNER, "Браво!", t + 25_000),                                 # the audience → left out
        text("@kit:agora.lan", "Мяу.", t + 26_000),                        # not in the cast → left out
        voice(CLAUDE, t + 41_000), text(CLAUDE, "*Трамвай рушає.*", t + 41_500),   # act 2's first line
        text(CLAUDE, "АКТ 3", t + 79_000),                                 # a hidden line, had it gone out → nothing
        text(MIA, "*Дивиться у вікно.*\nКУДИ ми їдемо?", t + 81_000),      # act 3: a line in stars is kept
        text(ADA, "Кінцева.", t + 125_000),                                # within the grace
        text(ADA, "Пізно.", t + 131_000),                                  # past the grace → left out
    ]
    plan = rec.plan_play(events, {ADA, MIA, LILI}, CLAUDE, run)
    assert [(p.kind, p.speaker) for p in plan] == [
        ("audio", CLAUDE), ("audio", ADA), ("speak", LILI), ("act", ""), ("audio", CLAUDE), ("act", ""),
        ("speak", MIA), ("speak", ADA)]
    assert plan[2].text == "Я до кінцевої." and plan[3].ts == t + 41_000
    assert all("АКТ" not in p.text and "Браво" not in p.text for p in plan)


def test_an_acts_pause_goes_before_his_narration_that_opened_it():
    """Code review v10.3 #2: his scene-change line, with «АКТ 2», goes out before the act's time is written — the
    pause goes before it; after a PASS, or his last line long before, before the act's first line as before."""
    t = ms(19, 20)
    run = made_up_run(acts=((1, t), (2, t + 40_000), (3, t + 100_000)), started=t, ended=t + 120_000)
    events = [
        voice(ADA, t + 10_000), text(ADA, "Квитки.", t + 10_500),
        voice(CLAUDE, t + 38_000), text(CLAUDE, "Ніч минає, депо.\nАКТ 2", t + 38_500),   # act 2 written at +40 s
        voice(MIA, t + 50_000), text(MIA, "Де ми?", t + 50_500),
        voice(CLAUDE, t + 60_000), text(CLAUDE, "Соню, озирнись.", t + 60_500),           # 40 s before act 3
        voice(ADA, t + 105_000), text(ADA, "Кінцева.", t + 105_500),
    ]
    plan = rec.plan_play(events, {ADA, MIA}, CLAUDE, run)
    assert [(p.kind, p.speaker, p.ts - t) for p in plan] == [
        ("audio", ADA, 10_000), ("act", "", 38_000), ("audio", CLAUDE, 38_000), ("audio", MIA, 50_000),
        ("audio", CLAUDE, 60_000), ("act", "", 105_000), ("audio", ADA, 105_000)]
    passed = rec.plan_play(events[:2] + events[4:6], {ADA, MIA}, CLAUDE, run)        # a budget call that was a PASS
    assert [p.kind for p in passed] == ["audio", "act", "audio"] and passed[1].ts == t + 50_000


def test_a_hidden_line_never_reaches_a_plays_plan():
    t = ms(19, 20)
    run = made_up_run(started=t, ended=t + 60_000, acts=((1, t),))
    events = [text(CLAUDE, "Дзвенить дзвінок.\nМУТАЦІЯ: кондукторка — свідок\nКІНЕЦЬ", t + 5_000),
              text(CLAUDE, "КІНЕЦЬ", t + 6_000)]
    plan = rec.plan_play(events, {ADA}, CLAUDE, run)
    assert [(p.kind, p.text) for p in plan] == [("speak", "Дзвенить дзвінок.")]


def test_the_act_pause_is_its_own_quiet_between_two_lines():
    assert rec.pcm_seconds(rec.act_silence()) + 2 * rec.PAUSE_S == rec.ACT_PAUSE_S == 1.5


def test_the_plays_file_name_and_its_parts():
    assert rec.play_file_name("Нічний рейс") == "Сцена — Нічний рейс.ogg"
    assert rec.play_file_name("Нічний рейс", 2, 3) == "Сцена — Нічний рейс (2 з 3).ogg"
    assert rec.play_file_name("Туди/назад\n") == "Сцена — Туди назад.ogg"
    assert rec.play_file_name("") == "Сцена — вистава.ogg"


def test_the_plays_summary_line_counts_the_acts_and_the_mutations():
    run = made_up_run(mutations=((ms(19, 20, 5), "свідок"),))
    assert rec.play_summary_line(made_up_play(), run, 14, 27, 2, 0) == (
        "Сцена — «Нічний рейс» · 14 хв · 27 реплік · актів: 3 · мутацій: 1 (озвучено зараз: 2, пропущено: 0)")
    stopped = rec.play_summary_line(made_up_play(), made_up_run(status="stopped", act=2), 6, 16, 0, 1)
    assert stopped == ("Сцена — «Нічний рейс» · 6 хв · 16 реплік · актів: 2 · мутацій: 0 · зупинено в акті 2 "
                       "(озвучено зараз: 0, пропущено: 1)")


def test_the_runs_to_record_are_over_new_and_not_yet_recorded():
    from agents.plays import Run
    since = ms(19, 12)
    old = Run("a", "done", 3, ms(19, 10), ms(19, 11), 5, ((1, 0),))                       # ended before he watched
    running = Run("b", "running", 1, ms(19, 13), None, 0, ((1, 0),))
    legacy = Run("c", "done", 3, ms(19, 13), ms(19, 14), 5, legacy=True)
    stopped = Run("d", "stopped", 2, ms(19, 15), ms(19, 16), 5, ((1, 0),))
    done = Run("e", "done", 3, ms(19, 13), ms(19, 15), 5, ((1, 0),))
    recorded = Run("f", "done", 3, ms(19, 13), ms(19, 15), 5, ((1, 0),))
    due = rec.runs_to_record([old, running, legacy, stopped, done, recorded], {recorded.key}, since)
    assert [r.play for r in due] == ["e", "d"]                                            # the oldest end first
