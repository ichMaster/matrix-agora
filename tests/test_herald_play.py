"""v10.3 — Hermes records a play: the finished run found, the Stage's events read, the recording sent to his room
alone; his record of the plays (`state/<name>.recordings.json`). nio, the TTS, the download, the decode and the assembly are
mocked; the clock is injected; made-up plays and lines only — never the canon's."""

import asyncio
import json
import logging
import stat
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import ClassVar
from zoneinfo import ZoneInfo

from nio import RoomCreateResponse, RoomMessage, RoomMessagesError, RoomSendResponse, UploadResponse

from agents import herald as herald_mod
from agents import recording as rec
from agents.config import AgentConfig
from agents.digest import DigestState, save_digest_state
from agents.herald import Herald, route, route_audio
from agents.plays import Run, save_run
from agents.recording import PlaysRecord, load_plays_record, save_plays_record
from agents.roster import TYPES, load_member, load_roster

TZ = "Europe/Kyiv"
OWNER, ADA, MIA, LILI, CLAUDE = ("@ich:agora.lan", "@ada:agora.lan", "@mia:agora.lan", "@lili:agora.lan",
                                 "@claude:agora.lan")
AGORA, STAGE, DM = "!agora:agora.lan", "!stage:agora.lan", "!dm1:agora.lan"
SECRET = "НЕВИМОВНЕ-СЛОВО"  # a sentinel: no line of a play may reach a log or his record
CFG = AgentConfig(name="Гермес", user_id="@hermes:agora.lan", canon="КАНОН ГЕРМЕСА", homeserver="http://hs",
                  room_id=AGORA, owner=OWNER, password="pw", type="herald", capabilities=TYPES["herald"],
                  stage_room_id=STAGE)
ROSTER = {**load_roster("agora"), "hermes": load_member(Path("agents/hermes.toml"))}
VOICES = {"HERMES": "HermesVoice0123456", "ADA": "AdaVoice0123456789", "MIA": "MiaVoice0123456789",
          "LILI": "LiliVoice012345678", "CLAUDE": "ClaudeVoice0123456", "OWNER": "OwnerVoice01234567"}
PLAY = """# Нічний рейс
Джерела: А. Автор, «Перша історія» (1890) — хребет; Б. Інший, «Друга історія» (1910) — манера
Місце: Львів
Статус: approved

## Ядро
Вигадане ядро.

## Персонажі
- ada → Ганна, кондукторка; імена: ганна, ганно
- mia → Соня, студентка; імена: соня, соню
- lili → Віра, пасажирка; імена: віра, віро

## Епізодичні
Клод: диспетчер

## Акти
### 1. Зупинка · 2–4
Мета: знайомство.
### 2. Чутки · 2–4
Мета: таємниця.
### 3. Вогні · 2–4
Мета: розв'язка.
"""


def ms(hour: int, minute: int = 0, second: int = 0) -> int:
    return int(datetime(2026, 12, 9, hour, minute, second, tzinfo=ZoneInfo(TZ)).timestamp() * 1000)


T = ms(20)  # the run's start


def text_ev(sender, body, ts):
    return RoomMessage.parse_event({"event_id": f"$t{ts}{sender}", "sender": sender, "origin_server_ts": ts,
                                    "type": "m.room.message", "content": {"msgtype": "m.text", "body": body}})


def voice_ev(sender, ts):
    return RoomMessage.parse_event({"event_id": f"$v{ts}{sender}", "sender": sender, "origin_server_ts": ts,
                                    "type": "m.room.message",
                                    "content": {"msgtype": "m.audio", "body": "Голосове повідомлення",
                                                "url": f"mxc://agora.lan/{ts}", "info": {"mimetype": "audio/ogg"}}})


def stage_lines():
    """The Stage during the made-up play, oldest first."""
    return [
        text_ev(OWNER, "Завіса!", T - 2_000),                                    # before the run: the audience
        voice_ev(CLAUDE, T + 1_000), text_ev(CLAUDE, "Дійові особи і виконавці: Ганна — Ада.", T + 1_500),
        voice_ev(ADA, T + 10_000), text_ev(ADA, f"Квитки! {SECRET}", T + 10_500),
        text_ev(LILI, f"Я до кінцевої. {SECRET}", T + 20_000),                  # her text alone → her voice
        text_ev(OWNER, "Браво!", T + 25_000),                                    # the audience → left out
        voice_ev(CLAUDE, T + 41_000), text_ev(CLAUDE, "Трамвай рушає.", T + 41_500),   # act 2's first line
        voice_ev(MIA, T + 81_000), text_ev(MIA, "Куди ми їдемо?", T + 81_500),   # act 3's first line
    ]


class FakeClient:
    def __init__(self, stage=(), agora=()):
        self.stage = list(reversed(list(stage)))   # newest first, as /messages pages back
        self.agora = list(reversed(list(agora)))
        self.rooms: dict = {}
        self.invited_rooms: dict = {}
        self.next_batch = "s1"
        self.sent: list = []
        self.typing: list = []
        self.created: list = []
        self.uploads: list = []
        self.fail_stage = False
        self.fail_upload = False

    async def room_create(self, **kw):
        self.created.append(kw)
        return RoomCreateResponse(room_id=DM)

    async def room_send(self, room, type_, content):
        self.sent.append((room, content))
        return RoomSendResponse(event_id=f"$s{len(self.sent)}", room_id=room)

    async def room_typing(self, room, on):
        self.typing.append((room, on))

    async def room_messages(self, room_id, start=None, direction=None, limit=100):
        if room_id == STAGE and self.fail_stage:
            return RoomMessagesError("bad gateway", "502")
        events = self.stage if room_id == STAGE else self.agora if room_id == AGORA else []
        page = 0 if start == "s1" else int(start[1:])
        return SimpleNamespace(chunk=events[page * limit:(page + 1) * limit], end=f"p{page + 1}")

    async def upload(self, data, content_type=None, filename=None, filesize=None):
        if self.fail_upload:
            return SimpleNamespace(status_code="500"), None
        self.uploads.append((content_type, filename, filesize, data.read()))
        return UploadResponse(content_uri="mxc://agora.lan/rec"), None


class VoiceTTS:
    """One TTS a voice id; what each voice was asked to say, in order."""
    said: ClassVar[list] = []

    def __init__(self, voice_id):
        self.voice_id = voice_id

    async def synth(self, text):
        VoiceTTS.said.append((self.voice_id, text))
        return b"\x01\x00" * 10


def make(tmp_path, monkeypatch, stage=(), agora=(), record: PlaysRecord | None = None, clock=None):
    for k, v in {**{f"{n}_VOICE_ID": vid for n, vid in VOICES.items()}, "TIMEZONE": TZ}.items():
        monkeypatch.setenv(k, v)
    save_digest_state(tmp_path / "hermes.digest.json", DigestState(room=DM, last_ms=ms(19)))
    if record is not None:
        save_plays_record(tmp_path / "hermes.recordings.json", record)
    canon = tmp_path / "canon"
    canon.mkdir(exist_ok=True)
    (canon / "2026-12-09-test.md").write_text(PLAY, encoding="utf-8")
    client = FakeClient(stage, agora)
    client.rooms[DM] = SimpleNamespace(users={CFG.user_id: 1, OWNER: 1}, invited_users={})
    h = Herald(CFG, llm=SimpleNamespace(), tts=None, roster=ROSTER, client=client, state_dir=tmp_path)
    h.canon_plays = canon
    h.clock = clock or (lambda: ms(21))
    VoiceTTS.said = []
    h._tts_for = lambda voice_id: VoiceTTS(voice_id) if voice_id else None
    sounds: list = []

    async def download(client_, mxc, cap):
        return f"AUDIO {mxc}".encode()

    async def decode(data, raw=False):
        return data if not raw else b"SPOKEN"

    async def assemble(got):
        sounds.append(got)
        return [(b"OggS-play", 14 * 60_000)]

    monkeypatch.setattr(herald_mod, "download", download)
    monkeypatch.setattr(herald_mod, "decode_to_pcm", decode)
    monkeypatch.setattr(herald_mod, "assemble", assemble)
    return h, client, sounds


def finished(tmp_path, status="done", act=3, lines=6, ended=None, started=T, acts=None):
    run = Run("2026-12-09-test", status, act, started, ended if ended is not None else T + 120_000, lines,
              acts if acts is not None else ((1, T), (2, T + 40_000), (3, T + 80_000)),
              ((T + 60_000, "диспетчер — свідок"),))
    save_run(tmp_path / "plays", run)
    return run


def private(client):
    return [c for r, c in client.sent if r == DM]


# --- the recording of a finished play ----------------------------------------------------------------------------
def test_a_done_play_is_recorded_once_into_his_room_alone(tmp_path, monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    run = finished(tmp_path)
    h, client, _ = make(tmp_path, monkeypatch, stage=stage_lines(), record=PlaysRecord(ms(19)))
    asyncio.run(h.tick())
    assert [u[1] for u in client.uploads] == ["Сцена — Нічний рейс.ogg"]
    sent = private(client)
    assert sent[0]["msgtype"] == "m.audio" and sent[0]["body"] == "Сцена — Нічний рейс.ogg"
    assert sent[0]["info"]["duration"] == 14 * 60_000
    assert sent[1] == {"msgtype": "m.text", "body": "Сцена — «Нічний рейс» · 14 хв · 5 реплік · актів: 3 · "
                                                    "мутацій: 1 (озвучено зараз: 3, пропущено: 0)"}
    assert all(room == DM for room, _ in client.sent)                      # never the Stage, never Agora
    assert run.key in json.loads((tmp_path / "hermes.recordings.json").read_text())["recorded"]
    assert any(f"recording: play {run.key} sent (1 parts, 14 min, 5 lines, 3 spoken, 0 left out)" in r.getMessage()
               for r in caplog.records)
    asyncio.run(h.tick())                                                   # a second tick: nothing again
    h2, client2, _ = make(tmp_path, monkeypatch, stage=stage_lines())       # a restart: nothing again
    asyncio.run(h2.tick())
    assert len(client.uploads) == 1 and client2.uploads == []
    assert all(SECRET not in r.getMessage() for r in caplog.records)
    assert SECRET not in (tmp_path / "hermes.recordings.json").read_text()


def test_each_line_in_its_speakers_voice_his_words_around_them_and_the_acts_pauses(tmp_path, monkeypatch):
    finished(tmp_path)
    h, _, sounds = make(tmp_path, monkeypatch, stage=stage_lines(), record=PlaysRecord(ms(19)))
    asyncio.run(h.tick())
    said = VoiceTTS.said
    assert said[0] == (VOICES["HERMES"], ("Радіотеатр Агори. Гермес представляє: «Нічний рейс», за мотивами: "
                                          "А. Автор, «Перша історія»; Б. Інший, «Друга історія»."))
    assert said[1] == (VOICES["LILI"], f"Я до кінцевої. {SECRET}")        # Лілі's text, in her voice
    assert said[2][0] == VOICES["HERMES"] and said[2][1].startswith("Грали: Ада — Ганна, Мія — Соня, Лілі — Віра.")
    assert "Від автора і за всіх інших — Клод." in said[2][1]
    assert not any("Браво" in t or "Завіса" in t for _, t in said)        # the audience is never heard
    pieces = [pcm for pcm, _ in sounds[0]]
    pause = rec.act_silence()
    assert pieces == [b"SPOKEN", f"AUDIO mxc://agora.lan/{T + 1_000}".encode(),
                      f"AUDIO mxc://agora.lan/{T + 10_000}".encode(), b"SPOKEN", pause,
                      f"AUDIO mxc://agora.lan/{T + 41_000}".encode(), pause,
                      f"AUDIO mxc://agora.lan/{T + 81_000}".encode(), b"SPOKEN"]
    assert [mark for _, mark in sounds[0]] == [True] + [False] * 7 + [True]   # the opening and closing marked


def test_a_stopped_play_is_recorded_with_its_note(tmp_path, monkeypatch):
    finished(tmp_path, status="stopped", act=2, ended=T + 60_000, acts=((1, T), (2, T + 40_000)))
    h, client, _ = make(tmp_path, monkeypatch, stage=stage_lines(), record=PlaysRecord(ms(19)))
    asyncio.run(h.tick())
    assert VoiceTTS.said[-1][1].startswith("Виставу зупинено в другому акті. Грали:")
    assert private(client)[-1]["body"].endswith("· зупинено в акті 2 (озвучено зараз: 3, пропущено: 0)")


def test_a_run_no_actor_spoke_in_and_an_older_one_are_never_recorded(tmp_path, monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    empty = finished(tmp_path, lines=0)
    h, client, _ = make(tmp_path, monkeypatch, stage=stage_lines(), record=PlaysRecord(ms(19)))
    asyncio.run(h.tick())
    assert client.uploads == [] and client.sent == []
    assert empty.key in h.plays_record().recorded
    assert any(f"recording: {empty.key} not recorded (no actor spoke)" in r.getMessage() for r in caplog.records)
    (tmp_path / "plays" / f"2026-12-09-test-{T}.run.json").unlink()
    finished(tmp_path, ended=T + 120_000)
    h2, client2, _ = make(tmp_path, monkeypatch, stage=stage_lines(), record=PlaysRecord(T + 600_000))
    asyncio.run(h2.tick())                                                  # ended before he watched
    assert client2.uploads == [] and client2.sent == []


def test_his_first_start_watches_from_now_and_writes_his_record_at_once(tmp_path, monkeypatch):
    finished(tmp_path)                                                       # a play of before v10.3
    h, client, _ = make(tmp_path, monkeypatch, stage=stage_lines())
    asyncio.run(h.tick())
    assert client.uploads == []
    saved = json.loads((tmp_path / "hermes.recordings.json").read_text())
    assert saved == {"since_ms": ms(21), "recorded": [], "tries": {}}


def test_a_failed_read_is_tried_again_after_ten_minutes_and_given_up_after_three(tmp_path, monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    run = finished(tmp_path)
    now = [ms(21)]
    h, client, _ = make(tmp_path, monkeypatch, stage=stage_lines(), record=PlaysRecord(ms(19)),
                        clock=lambda: now[0])
    client.fail_stage = True
    asyncio.run(h.tick())
    assert h.plays_record().tried(run.key) == 1 and client.sent == []       # nothing said on a try
    now[0] += 60_000
    asyncio.run(h.tick())                                                    # before the retry: nothing
    assert h.plays_record().tried(run.key) == 1
    for _ in range(2):
        now[0] += herald_mod.RETRY_MS
        asyncio.run(h.tick())
    assert run.key in h.plays_record().recorded and h.plays_record().tries == ()
    assert private(client) == [{"msgtype": "m.text", "body": "Запис вистави «Нічний рейс» не склався."}]
    assert any(f"recording: {run.key} given up" in r.getMessage() for r in caplog.records)


def test_an_error_in_a_recording_is_a_failed_try_never_a_loop(tmp_path, monkeypatch, caplog):
    """Code review v10.3 #3: an exception raised in `record_play` counts as a try — never one a minute."""
    caplog.set_level(logging.INFO)
    run = finished(tmp_path)
    now = [ms(21)]
    h, client, _ = make(tmp_path, monkeypatch, stage=stage_lines(), record=PlaysRecord(ms(19)),
                        clock=lambda: now[0])
    calls = []

    async def boom(run_, play):
        calls.append(run_.key)
        raise RuntimeError("unexpected")

    h.record_play = boom
    asyncio.run(h.tick())
    assert h.plays_record().tried(run.key) == 1
    for _ in range(5):                                                       # the next minutes: nothing
        now[0] += 60_000
        asyncio.run(h.tick())
    assert len(calls) == 1
    for _ in range(2):
        now[0] += herald_mod.RETRY_MS
        asyncio.run(h.tick())
    assert len(calls) == 3 and run.key in h.plays_record().recorded
    assert private(client) == [{"msgtype": "m.text", "body": "Запис вистави «Нічний рейс» не склався."}]
    assert any(f"recording: {run.key} failed" in r.getMessage() for r in caplog.records)


def test_a_failed_upload_is_tried_again_and_then_sent(tmp_path, monkeypatch):
    run = finished(tmp_path)
    now = [ms(21)]
    h, client, _ = make(tmp_path, monkeypatch, stage=stage_lines(), record=PlaysRecord(ms(19)),
                        clock=lambda: now[0])
    client.fail_upload = True
    asyncio.run(h.tick())
    assert h.plays_record().tried(run.key) == 1 and private(client) == []
    client.fail_upload = False
    now[0] += herald_mod.RETRY_MS
    asyncio.run(h.tick())
    assert [u[1] for u in client.uploads] == ["Сцена — Нічний рейс.ogg"] and run.key in h.plays_record().recorded


def test_a_missing_play_and_an_empty_stage_are_said_once_and_never_retried(tmp_path, monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    run = finished(tmp_path)
    h, client, _ = make(tmp_path, monkeypatch, stage=[], record=PlaysRecord(ms(19)))
    asyncio.run(h.tick())                                                    # nothing on the Stage
    assert private(client) == [{"msgtype": "m.text",
                                "body": "Запис вистави «Нічний рейс» не склався: на Сцені нічого не знайшлося."}]
    assert run.key in h.plays_record().recorded
    other = replace(run, play="2026-12-09-gone", started_ms=T + 1)
    save_run(tmp_path / "plays", other)
    asyncio.run(h.tick())
    assert other.key in h.plays_record().recorded and len(private(client)) == 1
    assert any(f"recording: {other.key} given up (no play)" in r.getMessage() for r in caplog.records)


def test_no_stage_no_recording(tmp_path, monkeypatch):
    finished(tmp_path)
    h, client, _ = make(tmp_path, monkeypatch, stage=stage_lines(), record=PlaysRecord(ms(19)))
    h.cfg = replace(CFG, stage_room_id="")
    asyncio.run(h.tick())
    assert client.uploads == []


def test_the_agora_recording_goes_as_before(tmp_path, monkeypatch):
    """v5.4's path, after its sounds and its upload moved into the shared steps."""
    agora = [voice_ev(ADA, ms(18)), text_ev(ADA, "Привіт.", ms(18, 0, 1)), text_ev(MIA, "Привіт, Адо.", ms(18, 1))]
    h, client, _ = make(tmp_path, monkeypatch, agora=agora, record=PlaysRecord(ms(19)))
    assert asyncio.run(h.record(ms(17), ms(19)))
    assert [u[1] for u in client.uploads] == ["Агора 2026-12-09.ogg"]
    assert private(client)[-1]["body"] == "Агора, 18:00–18:01 · 14 хв · 2 реплік (озвучено зараз: 3, пропущено: 0)"
    assert VoiceTTS.said[1] == (VOICES["MIA"], "Привіт, Адо.")


# --- the Stage in his route ---------------------------------------------------------------------------------------
def test_the_stage_is_read_never_answered_and_never_logged_line_by_line():
    assert route(STAGE, OWNER, "Гермесе, підсумок", CFG, DM) == ("ignored", "stage")
    assert route(STAGE, ADA, "Квитки!", CFG, DM) == ("ignored", "stage")
    assert route_audio(STAGE, OWNER, CFG, DM, frozenset({ADA})) == ("ignored", "stage")
    assert route("!other", ADA, "x", CFG, DM) == ("ignored", "foreign-room")


# --- his record of the plays: the contract ---------------------------------------------------------------------------
def test_his_record_is_private_and_holds_keys_and_counts_alone(tmp_path):
    path = tmp_path / "hermes.recordings.json"
    record = rec.mark_failed(rec.mark_recorded(PlaysRecord(5), "a@1"), "b@2")
    save_plays_record(path, record)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert json.loads(path.read_text()) == {"since_ms": 5, "recorded": ["a@1"], "tries": {"b@2": 1}}
    assert load_plays_record(path, 99) == (record, False)
    assert rec.mark_recorded(record, "b@2").tries == ()


def test_past_the_kept_keys_no_old_run_is_ever_due_again(monkeypatch):
    """Code review v10.3 #1: the oldest key dropped past `RECORDED_KEPT` — his watermark, raised to each marked run's
    end, keeps its run from being due again."""
    monkeypatch.setattr(rec, "RECORDED_KEPT", 2)
    runs = [Run("p", "done", 1, 10 * i, 10 * i + 5, 3) for i in (1, 2, 3)]
    record = PlaysRecord(0)
    for run in runs:
        assert rec.runs_to_record(runs, set(record.recorded), record.since_ms)[0] == run
        record = rec.mark_recorded(record, run.key, run.ended_ms)
    assert record.recorded == ("p@20", "p@30") and record.since_ms == 35
    assert rec.runs_to_record(runs, set(record.recorded), record.since_ms) == []
    assert rec.mark_recorded(PlaysRecord(50), "p@10", 15).since_ms == 50      # never lowered


def test_hermes_records_each_play_once_past_the_kept_keys(tmp_path, monkeypatch):
    monkeypatch.setattr(rec, "RECORDED_KEPT", 2)
    runs = [finished(tmp_path, started=T + i, ended=T + 120_000 + i) for i in range(3)]
    h, client, _ = make(tmp_path, monkeypatch, stage=stage_lines(), record=PlaysRecord(ms(19)))
    for _ in range(6):
        asyncio.run(h.tick())
    assert len(client.uploads) == 3
    saved = json.loads((tmp_path / "hermes.recordings.json").read_text())
    assert saved["recorded"] == [runs[1].key, runs[2].key] and saved["since_ms"] == runs[2].ended_ms


def test_a_missing_or_corrupt_record_watches_from_now(tmp_path):
    path = tmp_path / "hermes.recordings.json"
    assert load_plays_record(path, 7) == (PlaysRecord(7), True)
    path.write_text("{oops", encoding="utf-8")
    assert load_plays_record(path, 8) == (PlaysRecord(8), True)
    path.write_text(json.dumps({"since_ms": "x"}), encoding="utf-8")
    assert load_plays_record(path, 9) == (PlaysRecord(9), True)
    save_plays_record(path, PlaysRecord(1, tuple(f"k@{i}" for i in range(250))))
    assert len(load_plays_record(path, 0)[0].recorded) == rec.RECORDED_KEPT
