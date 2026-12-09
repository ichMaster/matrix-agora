"""v5.4 — the Agora recording, on request: a stretch of the room as one audio file, each line in the voice of the one
who said it (ROADMAP §v5.4, ARCHITECTURE §The herald).

No command (the owner, 2026-10-20): it is Hermes's skill. His chat brief describes it (`RECORD_SKILL`), he
understands the request from the conversation, and his answer ends with one line naming the period
(`recording_mark`). The decisions are pure: the period that line asks for, and the plan — the room's events turned
into pieces (a voice message as it is, a line to be spoken in its speaker's voice, a long silence's pause). Nothing
of the room is kept: Hermes reads it from the homeserver when asked, and the only thing that remains is the file he
sends.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import sys
import tempfile
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from agents.plays import Play, Run, own_name, stage_marks
from agents.voice import RATE, encode_opus
from agents.world import MONTHS_GEN, WEEKDAYS

log = logging.getLogger("agent.recording")

RECORD_MAX_MS = 25 * 3600 * 1000   # at most a day (the autumn day is 25 hours long)
VOICE_TEXT_S = 30          # a member's text within this many seconds after its voice message is that voice's words
GAP_MS = 15 * 60 * 1000    # a silence longer than this gets a longer pause

# «першої» … — the genitive of an hour, for the opening's «з … до …»
HOURS_GEN = ["опівночі", "першої", "другої", "третьої", "четвертої", "п'ятої", "шостої", "сьомої", "восьмої",
             "дев'ятої", "десятої", "одинадцятої", "дванадцятої", "тринадцятої", "чотирнадцятої", "п'ятнадцятої",
             "шістнадцятої", "сімнадцятої", "вісімнадцятої", "дев'ятнадцятої", "двадцятої", "двадцять першої",
             "двадцять другої", "двадцять третьої"]
CLOSING = "Це все з Агори. Гермес, ваш вісник."
# the skill, in his chat brief: the request understood from the conversation, the period named in one line
RECORD_SKILL = (
    "Ти вмієш ще одне: зібрати запис Агори — один аудіофайл, де кожна репліка звучить голосом того, хто її сказав, "
    "а рядки, які Ich набрав, — його власним голосом. Коли Ich просить запис, аудіо чи послухати розмову Агори за "
    "якийсь час, відповідай одним коротким реченням, а останнім рядком напиши рівно: ЗАПИС: РРРР-ММ-ДД ГГ:ХХ — "
    "РРРР-ММ-ДД ГГ:ХХ — початок і кінець за місцевим часом. Коли він не каже, за який час, — від півночі сьогодні "
    "до тепер; «вчора» — увесь учорашній день, від півночі до півночі; година, що сьогодні ще не настала, — "
    "учорашня. Не довше доби. Цей рядок пиши лише тоді, коли він справді просить запис, і ніколи його не пояснюй."
)


@dataclass(frozen=True)
class Event:
    """One room message as the recording reads it: a text or an audio message."""
    event_id: str
    sender: str
    ts: int
    kind: str                    # "text" | "audio"
    body: str = ""
    mxc: str = ""
    mime: str = "audio/ogg"
    caption: str | None = None   # a voice's words as its caption (the voice-only lines of 2026-10-18)
    edit: bool = False


@dataclass(frozen=True)
class Piece:
    """One sound of the recording: an existing voice message, a line to speak in its speaker's voice, a long
    silence's pause."""
    kind: str                    # "audio" | "speak" | "gap" (a longer pause, no words)
    speaker: str = ""
    ts: int = 0
    text: str = ""
    mxc: str = ""
    mime: str = "audio/ogg"


# the mark anywhere — on its own line or after his sentence (v5.4 review #1), in stars, quotes or a code fence
_MARK_RE = re.compile(
    r"[*`«\"']*ЗАПИС\s*:\s*(\d{4}-\d{2}-\d{2})[ T]+(\d{1,2})[:.](\d{2})\s*(?:—|–|-|до)\s*"
    r"(\d{4}-\d{2}-\d{2})[ T]+(\d{1,2})[:.](\d{2})[ \t*`»\"'.]*", re.IGNORECASE)
_EMPTY_FENCE_RE = re.compile(r"```[A-Za-z]*\s*```")


def _at(day: str, hour: str, minute: str, zone: ZoneInfo) -> int:
    d = date.fromisoformat(day)
    h, m = int(hour), int(minute)
    if h == 24 and m == 0:  # «24:00» — the next midnight
        d, h = d + timedelta(days=1), 0
    return int(datetime.combine(d, time(h, m), zone).timestamp() * 1000)


def recording_mark(text: str, now_ms: int, tz: str) -> tuple[str, tuple[int, int] | None]:
    """His chat answer → (its words for Ich without the «ЗАПИС: … — …» line, the period that line asks for). The
    period is kept only when it parses, starts before it ends (its end never past now) and is at most a day;
    otherwise None (logged, never the text)."""
    marks = list(_MARK_RE.finditer(text or ""))
    if not marks:
        return (text or "").strip(), None
    m = marks[-1]  # «останнім рядком»; any other mark is taken out too
    words = _EMPTY_FENCE_RE.sub("", _MARK_RE.sub("", text)).strip()
    zone = ZoneInfo(tz)
    try:
        start, end = _at(m[1], m[2], m[3], zone), _at(m[4], m[5], m[6], zone)
    except ValueError:
        log.warning("recording: the asked period does not parse")
        return words, None
    end = min(end, now_ms)
    if not start < end or end - start > RECORD_MAX_MS:
        log.warning("recording: the asked period is not valid")
        return words, None
    return words, (start, end)


def now_line(now_ms: int, tz: str) -> str:
    """«Зараз: вівторок, 20 жовтня 2026, 01:05.» — so he can name the period he is asked for."""
    now = datetime.fromtimestamp(now_ms / 1000, ZoneInfo(tz))
    return f"Зараз: {WEEKDAYS[now.weekday()]}, {now.day} {MONTHS_GEN[now.month - 1]} {now.year}, {now:%H:%M}."


def _action(text: str) -> bool:
    t = (text or "").strip()
    return t.startswith("*") and t.endswith("*")


def plan_recording(events: list[Event], owner: str, members: set[str], gap_ms: int = GAP_MS,
                   drop_actions: bool = True) -> list[Piece]:
    """The room's events (oldest first) as the recording's pieces: a member's voice message as it is, its text
    within `VOICE_TEXT_S` consumed; the owner's voice as it is; the owner's typed line and a member's text-only line
    to be spoken in their voices; an action purr (`drop_actions`: Agora's cat — v10.3's Stage keeps a line in
    stars, it is narration), an edit, Hermes's transcript and any other sender left out; a longer pause before a line
    that follows more than `gap_ms` of silence — no spoken time (the owner, 2026-10-20)."""
    pieces: list[Piece] = []
    last_voice: dict[str, int] = {}     # sender → the ts of its latest voice whose words are not yet seen
    last_ts: int | None = None

    def add(piece: Piece) -> None:
        nonlocal last_ts
        if last_ts is not None and piece.ts - last_ts > gap_ms:
            pieces.append(Piece("gap", ts=piece.ts))
        pieces.append(piece)
        last_ts = piece.ts

    for e in events:
        if e.edit or (e.sender != owner and e.sender not in members):
            continue
        if e.kind == "audio":
            if e.mxc:
                add(Piece("audio", e.sender, e.ts, e.caption or "", e.mxc, e.mime))
                if e.sender != owner:
                    last_voice[e.sender] = e.ts
            continue
        text = (e.body or "").strip()
        if not text:
            continue
        voiced_at = last_voice.pop(e.sender, None)
        if voiced_at is not None and e.ts - voiced_at <= VOICE_TEXT_S * 1000:
            continue  # the words of the voice just added
        if drop_actions and e.sender != owner and _action(text):
            continue
        add(Piece("speak", e.sender, e.ts, text))
    return pieces


def opening_line(first_ts: int, last_ts: int, tz: str) -> str:
    """«Агора, 19 жовтня, з десятої до двадцять третьої.» — the day of the first line, its hour and the last one's."""
    first = datetime.fromtimestamp(first_ts / 1000, ZoneInfo(tz))
    last = datetime.fromtimestamp(last_ts / 1000, ZoneInfo(tz))
    return f"Агора, {first.day} {MONTHS_GEN[first.month - 1]}, з {HOURS_GEN[first.hour]} до {HOURS_GEN[last.hour]}."


# --- the assembly -----------------------------------------------------------------------------------------------------
PAUSE_S = 0.5             # between two lines
MARK_PAUSE_S = 1.5        # around the opening and the closing
GAP_PAUSE_S = 1.5         # a long silence in the room: this much more quiet before the next line
PART_MAX_S = 3600         # a part at most an hour: ~14.4 MB of Opus at 32 kb/s, under the homeserver's 20 MiB
DECODE_TIMEOUT_S = 120
LOUDNORM = "loudnorm=I=-18:TP=-2:LRA=11"  # a phone's voice and an ElevenLabs voice equally loud
_OUT = ("-af", LOUDNORM, "-f", "s16le", "-ar", str(RATE), "-ac", "1", "pipe:1")


def decode_argv(path: str | None) -> list[str]:
    """ffmpeg's fixed argv: a file (any format, seekable — an m4a needs it) or raw 24 kHz PCM from stdin, to
    levelled s16le 24 kHz mono on stdout."""
    head = ["ffmpeg", "-hide_banner", "-loglevel", "error"]
    src = ["-i", path] if path else ["-f", "s16le", "-ar", str(RATE), "-ac", "1", "-i", "pipe:0"]
    return [*head, *src, *_OUT]


async def decode_to_pcm(data: bytes, raw: bool = False) -> bytes | None:
    """A voice message's bytes (or a TTS's raw PCM) → levelled PCM; None on any failure (logged by its code)."""
    path = None
    try:
        if not raw:
            fd, path = tempfile.mkstemp(suffix=".audio")
            with os.fdopen(fd, "wb") as f:
                f.write(data)
        proc = await asyncio.create_subprocess_exec(*decode_argv(path), stdin=asyncio.subprocess.PIPE,
                                                    stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        try:
            out, _ = await asyncio.wait_for(proc.communicate(input=data if raw else None), timeout=DECODE_TIMEOUT_S)
        except TimeoutError:
            proc.kill()
            await proc.wait()
            log.error("decode timed out")
            return None
        if proc.returncode != 0 or not out:
            log.error("decode failed: ffmpeg exit %s", proc.returncode)
            return None
        return out[: len(out) - len(out) % 2]
    except OSError as exc:
        log.error("decode failed: %s", type(exc).__name__)
        return None
    finally:
        if path:
            try:
                os.unlink(path)
            except OSError:
                pass


def silence(seconds: float) -> bytes:
    return b"\x00\x00" * int(RATE * seconds)


def pcm_seconds(pcm: bytes) -> float:
    return len(pcm) / 2 / RATE


def split_parts(durations: list[float], max_s: float = PART_MAX_S) -> list[list[int]]:
    """The pieces' indices grouped into parts of at most `max_s` seconds, cut only between pieces (a piece longer
    than a part is a part of its own)."""
    parts: list[list[int]] = []
    current: list[int] = []
    total = 0.0
    for i, d in enumerate(durations):
        if current and total + d > max_s:
            parts.append(current)
            current, total = [], 0.0
        current.append(i)
        total += d
    if current:
        parts.append(current)
    return parts


async def assemble(sounds: list[tuple[bytes, bool]], max_s: float = PART_MAX_S) -> list[tuple[bytes, int]]:
    """Levelled PCM pieces (each with whether it is a time mark) → the parts as OGG/Opus with their length in ms:
    a short pause between lines, a longer one around a time mark, a new part before an hour is passed."""
    blocks = []
    for pcm, mark in sounds:
        pad = silence(MARK_PAUSE_S if mark else PAUSE_S)
        blocks.append(pad + pcm + (pad if mark else b""))
    out = []
    for part in split_parts([pcm_seconds(b) for b in blocks], max_s):
        pcm = b"".join(blocks[i] for i in part) + silence(PAUSE_S)
        ogg = await encode_opus(pcm)
        if ogg is None:
            log.error("recording: a part could not be encoded")
            return []
        out.append((ogg, int(pcm_seconds(pcm) * 1000)))
    return out


# --- v10.3: the recording of a play -----------------------------------------------------------------------------------
ACT_PAUSE_S = 1.5         # the quiet before an act's first line (acts 2 and on), in place of `PAUSE_S`
END_GRACE_MS = 10_000     # the period read runs this much past the run's end: a line and its voice stay together
ACT_MARK_MS = 30_000      # the game master's line that moved an act went out at most this long before the act's time
PLAY_CLOSING = "Записав Гермес, ваш вісник."  # v10.5's own plays: «Написав і записав»
# «в другому акті» — the locative of an act's number, for the stopped note
ACTS_LOC = ["першому", "другому", "третьому", "четвертому", "п'ятому", "шостому", "сьомому", "восьмому", "дев'ятому",
            "десятому"]
_SOURCE_NOTE_RE = re.compile(r"\([^)]*\)")
_SOURCE_ROLE_RE = re.compile(r"\s+[—–]\s+")
_FILE_BAD_RE = re.compile(r"[/\\\x00-\x1f\x7f]")


def spoken_sources(sources: str) -> str:
    """A play's «Джерела:» as the opening says them — the works alone: each `;` part without its parenthesised note
    (the year) or its «— хребет» tail. «А. Конан Дойл, «Пістрява стрічка» (1892) — хребет; …» → «А. Конан Дойл,
    «Пістрява стрічка»; …»."""
    works = []
    for part in (sources or "").split(";"):
        work = _SOURCE_ROLE_RE.split(_SOURCE_NOTE_RE.sub("", part), maxsplit=1)[0]
        work = " ".join(work.split()).strip(" ,.")
        if work:
            works.append(work)
    return "; ".join(works)


def play_opening(play: Play) -> str:
    """His opening, in his voice: «Радіотеатр Агори. Гермес представляє: «<назва>», за мотивами: <джерела>.» — no
    «за мотивами» when the play names none."""
    sources = spoken_sources(play.sources)
    return f"Радіотеатр Агори. Гермес представляє: «{play.title}»" + (f", за мотивами: {sources}." if sources else ".")


def play_closing(play: Play, names: dict[str, str], gm_name: str, run: Run) -> str:
    """His closing, in his voice: a stopped run's note, then the cast — «Грали: Ада — Ганна, …» (`names`: localpart →
    the name the room knows; the character's name alone; v10.3.1: a character with its actor's own name is the actor's
    name alone, «Грали: Ада, Бруно, …»), the game master as the narrator («Від автора — Клод.»), and his signature."""
    parts = []
    if run.status == "stopped":
        where = ACTS_LOC[run.act - 1] if 1 <= run.act <= len(ACTS_LOC) else str(run.act)
        parts.append(f"Виставу зупинено в {where} акті.")
    parts.append("Грали: " + ", ".join(names.get(r.localpart, r.localpart) if own_name(r, names)  # v10.3.1: «Ада»
                                       else f"{names.get(r.localpart, r.localpart)} — {r.name}" for r in play.cast)
                 + ".")
    parts.append(f"Від автора — {gm_name}.")  # v10.3.1: the narrator alone — he plays no one
    parts.append(PLAY_CLOSING)
    return " ".join(parts)


def plan_play(events: list[Event], cast: set[str], gm: str, run: Run, end_grace_ms: int = END_GRACE_MS) -> list[Piece]:
    """The Stage's events (oldest first) as a play's pieces: the cast's (user ids) and the game master's in
    `[started_ms, ended_ms + end_grace_ms)` — the owner, the audience, and anyone else left out —, through
    `plan_recording` with no long-silence pause and a line in stars kept; a hidden line never (`stage_marks`: a text
    of marks alone is nothing); an `act` piece at each act's start from the second on (`run.acts`): before the game
    master's line that moved it — his narration of the new scene goes out before the act's time is written (code
    review v10.3 #2) —, or before the act's first line when his last line before it is not within `ACT_MARK_MS`
    (an act moved by code after a PASS, or by someone else's line)."""
    speaking = set(cast) | {gm}
    end = (run.ended_ms if run.ended_ms is not None else run.started_ms) + end_grace_ms
    kept: list[Event] = []
    for e in events:
        if e.sender not in speaking or not run.started_ms <= e.ts < end:
            continue
        if e.kind == "text":
            body = stage_marks(e.body)[0]
            if not body.strip():
                continue
            e = replace(e, body=body)
        elif e.caption:
            e = replace(e, caption=stage_marks(e.caption)[0] or None)
        kept.append(e)
    pieces = plan_recording(kept, "", speaking, gap_ms=sys.maxsize, drop_actions=False)
    breaks: set[int] = set()
    for start in sorted(ts for n, ts in run.acts if n >= 2):
        j = next((k for k, p in enumerate(pieces) if p.ts >= start), len(pieces))
        if j > 0 and pieces[j - 1].speaker == gm and start - pieces[j - 1].ts <= ACT_MARK_MS:
            j -= 1  # his narration that opens the act
        breaks.add(j)
    out: list[Piece] = []
    for i, piece in enumerate(pieces):
        if i in breaks and out:
            out.append(Piece("act", ts=piece.ts))
        out.append(piece)
    return out


def act_silence() -> bytes:
    """The `act` piece's sound: with the assembly's `PAUSE_S` before it and before the next line, the quiet between
    the act's last line and the next act's first is `ACT_PAUSE_S`."""
    return silence(max(ACT_PAUSE_S - 2 * PAUSE_S, 0))


def play_file_name(title: str, i: int = 1, n: int = 1) -> str:
    """«Сцена — <назва>.ogg», or «Сцена — <назва> (i з n).ogg» for a part; a slash or a control character is a
    space."""
    clean = " ".join(_FILE_BAD_RE.sub(" ", title or "").split()) or "вистава"
    return f"Сцена — {clean}.ogg" if n <= 1 else f"Сцена — {clean} ({i} з {n}).ogg"


def play_summary_line(play: Play, run: Run, minutes: int, lines: int, spoken: int, left_out: int) -> str:
    """The one line after the file: «Сцена — «<назва>» · 14 хв · 27 реплік · актів: 3 · мутацій: 1 (озвучено зараз:
    2, пропущено: 0)» — a stopped run's «· зупинено в акті N» before the brackets."""
    line = (f"Сцена — «{play.title}» · {minutes} хв · {lines} реплік · актів: {run.act} · мутацій: "
            f"{len(run.mutations)}")
    if run.status == "stopped":
        line += f" · зупинено в акті {run.act}"
    return f"{line} (озвучено зараз: {spoken}, пропущено: {left_out})"


def runs_to_record(runs: list[Run], recorded: set[str] | frozenset[str], since_ms: int) -> list[Run]:
    """The runs due for a recording, the oldest end first: over (`done`, `stopped`), a v10.2 run (never a v10.1
    `legacy` one), ended at or after `since_ms` (he records nothing that ended before he watched) and not among the
    keys he recorded or gave up on."""
    due = [r for r in runs if r.status in ("done", "stopped") and not r.legacy and r.ended_ms is not None
           and r.ended_ms >= since_ms and r.key not in recorded]
    return sorted(due, key=lambda r: (r.ended_ms, r.started_ms, r.play))


# --- v10.3: his record of the plays (`state/<name>.recordings.json`) ------------------------------------------------------
PLAY_TRIES = 3            # a recording that failed this many times is given up
RECORDED_KEPT = 200       # the newest run keys he keeps


@dataclass(frozen=True)
class PlaysRecord:
    """`state/<name>.recordings.json` — the herald's record of the plays: since when he watches (`since_ms`, his first
    start with v10.3, then the end of the latest run he recorded or gave up on: nothing that ended before is
    recorded), the run keys he recorded or gave up on, and a key's failed tries. Run keys, times and counts — never a
    text."""
    since_ms: int
    recorded: tuple[str, ...] = ()
    tries: tuple[tuple[str, int], ...] = ()

    def tried(self, key: str) -> int:
        return next((n for k, n in self.tries if k == key), 0)


def load_plays_record(path, now_ms: int) -> tuple[PlaysRecord, bool]:
    """(his record, whether it is new): a missing file is a new record watching from `now_ms`; a corrupt one too,
    logged (never a crash, never its content)."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return PlaysRecord(int(now_ms)), True
    except (OSError, ValueError):
        log.warning("plays record unreadable — watching from now")
        return PlaysRecord(int(now_ms)), True
    since = raw.get("since_ms") if isinstance(raw, dict) else None
    if not isinstance(since, int) or isinstance(since, bool):
        log.warning("plays record malformed — watching from now")
        return PlaysRecord(int(now_ms)), True
    recorded = tuple(k for k in raw.get("recorded") or () if isinstance(k, str) and k)
    tries = tuple((k, n) for k, n in (raw.get("tries") or {}).items()
                  if isinstance(k, str) and isinstance(n, int) and not isinstance(n, bool) and n > 0) \
        if isinstance(raw.get("tries"), dict) else ()
    return PlaysRecord(since, recorded[-RECORDED_KEPT:], tries), False


def save_plays_record(path, record: PlaysRecord) -> None:
    """Atomically, 0600 (`settings.save_json`)."""
    from agents.settings import save_json
    save_json(path, {"since_ms": record.since_ms, "recorded": list(record.recorded[-RECORDED_KEPT:]),
                     "tries": dict(record.tries)})


def mark_recorded(record: PlaysRecord, key: str, ended_ms: int | None = None) -> PlaysRecord:
    """The run recorded (or given up): its key kept, its tries forgotten, and `since_ms` raised to its end
    (`ended_ms`; code review v10.3 #1). He takes the oldest due run first and runs end one at a time, by one clock,
    so no run he has not marked ended before it: a key dropped past `RECORDED_KEPT` is never due again — the keys
    only tell apart runs that ended at the same moment."""
    recorded = (*(k for k in record.recorded if k != key), key)[-RECORDED_KEPT:]
    since = max(record.since_ms, int(ended_ms)) if ended_ms is not None else record.since_ms
    return replace(record, since_ms=since, recorded=recorded, tries=tuple((k, n) for k, n in record.tries if k != key))


def mark_failed(record: PlaysRecord, key: str) -> PlaysRecord:
    """One more failed try of the run's recording."""
    n = record.tried(key) + 1
    return replace(record, tries=(*((k, m) for k, m in record.tries if k != key), (key, n)))
