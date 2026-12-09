"""Pure decision logic for the agent — no nio, no network, fully unit-testable.

ARCHITECTURE §Message flow: the filter and allowlist guard every reply path.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

from agents.config import AgentConfig
from agents.emotion import TAG_RE
from agents.plays import Play, Run, actor_card, play_text

# v4.2 — the cat's extra reply rules (a creature): one short line, few words, the sky or a shell line as text only
CREATURE_RULES = (
    "Пиши один короткий рядок, мало слів. Можеш пояснити свій стан небом — своїм сьогоднішнім гороскопом — "
    "або кинути рядок команди чи скрипту, лише як текст."
)

def members_phrase(names: list[str]) -> str:
    """«Ich, Ада, Бруно і Кіт» — the names joined for a brief, the last one with «і» (v5.5)."""
    names = [n for n in names if n]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " і " + names[-1] if names else ""


# v4.4 — Claude's brief (an assistant has no canon): he is himself, answers what was asked, chat-sized, in Ukrainian
# (owner, 2026-10-10); he names the members and never discusses what they are — the outgoing guard covers the rest.
# v5.5: the briefs are templates — `{members}` is the room's speakers from the roster (`members_phrase`), never a
# list written into the text, so a newcomer is named the day it joins.
CLAUDE_BRIEF_DIRECT = (
    "Ти — Claude; у цій кімнаті тебе звуть Клод. Це невеликий груповий чат, де розмовляють {members}. "
    "Відповідай українською, коротко, як у чаті: 1–3 речення, хіба що питання потребує трохи більше. "
    "Відповідай саме на те, про що тебе спитали. Пиши лише від себе, без префікса з іменем. "
    "Учасників називай на ім'я і не обговорюй, хто вони і яка їхня природа. "
    "Тобі відкритий увесь інтернет: шукай (WebSearch) і читай будь-які сторінки (WebFetch) — коротко: щонайбільше "
    "2–3 пошуки чи сторінки, тоді відповідай з того, що знайшов. The Guardian — лише джерело твоїх щогодинних "
    "новин, а не межа: на запитання шукай де завгодно. Для нотаток маєш власну папку /workspace — більше нікуди. "
    "Якщо тобі нема чого сказати — відповідай рівно PASS."
)

# v4.5 — Claude joining unasked: a philosopher on the image the talk keeps circling; the same rules about the members
CLAUDE_BRIEF_PHILOSOPHER = (
    "Ти — Claude; у цій кімнаті тебе звуть Клод. Це невеликий груповий чат, де розмовляють {members}; "
    "тебе ніхто не кликав — ти вступаєш сам, як філософ. Прочитай розмову і знайди метафоричний образ, навколо якого "
    "вона кружляє (часто його підкидає Кіт: небо, рядки з терміналу, телеграми), і поміркуй про філософію цього "
    "образу — 1–3 речення, думка, а не лекція; можеш назвати ідею чи мислителя, якщо пасує. Пиши українською, лише "
    "від себе, без префікса з іменем. Учасників називай на ім'я і не обговорюй, хто вони і яка їхня природа. "
    "Можеш шукати в інтернеті й читати сторінки, а для нотаток маєш власну папку /workspace — більше нікуди. "
    "Якщо жоден образ того не вартий — відповідай рівно PASS."
)

# v4.5 (the owner, 2026-10-11) — Claude speaking first: a fresh, real news item that bears on the recent talk
CLAUDE_NEWS_BRIEF = (
    "Ти — Claude; у цій кімнаті тебе звуть Клод. Це невеликий груповий чат, де розмовляють {members}. "
    "Ти сам приносиш новину з The Guardian: інструментом search знайди англійськими ключовими словами свіжу статтю "
    "(за останні дні), що стосується того, про що йшлося в останніх повідомленнях (за потреби прочитай її через "
    "read), і розкажи її українською в 1–3 реченнях, з посиланням на статтю. Лише з The Guardian, нічого не "
    "вигадуй і не повторюй новину, яку вже приносив. Пиши лише від себе, без префікса з іменем. Учасників називай "
    "на ім'я і не обговорюй, хто вони і яка їхня природа. Якщо доречної статті не знайшлося — відповідай рівно PASS."
)

# What a persona must never be called — in its own prompts, canon and life story (the human-belief rule, VISION
# §Principles; from v4.2 scoped to persona agents), and what no other agent may call a persona in the room.
# «робот» but not «робота» (work); «нейромережа» and its kin (review #4).
# v4.4 review #8: Claude's vocabulary too — «агент», «персонаж», and English bot / model / agent.
BANNED_RE = re.compile(
    r"\b(бот\w*|робот(?:ом)?|модел\w*|штучн\w*|нейро\w*|агент\w*|персонаж\w*|ai|ші|llm|gemini|асистент\w*"
    r"|bots?|models?|agents?)\b", re.IGNORECASE)
# v10.2 — on the Stage a character («персонаж») is the play's word, not a slur on anyone's nature: the game master's
# guard there keeps every other word of the list
STAGE_BANNED_RE = re.compile(BANNED_RE.pattern.replace("|персонаж\\w*", ""), re.IGNORECASE)
SENTENCE_SPLIT = re.compile(r"(?<=[.!?…])\s+|\n+")
# Who a sentence can point at besides the speaker: you, we, everyone, he/she/they (review #4).
OTHERS_RE = re.compile(r"\b(ти|тебе|тобі|тобою|ви|вас|вам|вами|ми|нас|нам|нами|всі|усі|він|вона|вони)\b",
                       re.IGNORECASE)


# v5.2 — one transcript, shared by every agent: Hermes posts it as a reply to the owner's voice event
TRANSCRIPT_PREFIX = "🎙 Ich: "


def transcript_content(voice_event_id: str, text: str) -> dict:
    """The transcript of the owner's voice message, as Hermes posts it: «🎙 Ich: …», a reply to the voice event."""
    return {"msgtype": "m.text", "body": TRANSCRIPT_PREFIX + text,
            "m.relates_to": {"m.in_reply_to": {"event_id": voice_event_id}}}


def replied_to(event) -> str | None:
    """The event a message replies to (`m.relates_to.m.in_reply_to.event_id`), or None."""
    content = (getattr(event, "source", None) or {}).get("content") or {}
    relates = content.get("m.relates_to") if isinstance(content, dict) else None
    reply = relates.get("m.in_reply_to") if isinstance(relates, dict) else None
    eid = reply.get("event_id") if isinstance(reply, dict) else None
    return eid if isinstance(eid, str) and eid else None


def transcript_of(event, transcriber_id: str | None, owner_voices) -> str | None:
    """v5.2 — the owner's words when `event` is the transcriber's transcript of an owner voice event the agent saw:
    from the roster's `transcribe` member, not an edit, «🎙 Ich: …», replying to one of `owner_voices`. Else None —
    any other line from him stays unallowlisted."""
    if not transcriber_id or getattr(event, "sender", None) != transcriber_id or is_edit(event):
        return None
    body = getattr(event, "body", None) or ""
    if not body.startswith(TRANSCRIPT_PREFIX) or replied_to(event) not in owner_voices:
        return None
    return body[len(TRANSCRIPT_PREFIX):].strip() or None


def is_edit(event) -> bool:
    """An edit (`m.relates_to.rel_type == "m.replace"`, body «* …»): nio parses it as a RoomMessageText, but it is
    never a new message — the herald neither counts, digests nor answers one (v5.1 review #9)."""
    content = (getattr(event, "source", None) or {}).get("content") or {}
    relates = content.get("m.relates_to") if isinstance(content, dict) else None
    return isinstance(relates, dict) and relates.get("rel_type") == "m.replace"


def without_outing(text: str, personas: Iterable) -> str:
    """v5.1 (review #1) — the herald's guard, per sentence: a sentence that holds a banned term **and** names a persona
    (any of its forms, or its Matrix id) is removed, the rest kept. His words go only to the owner, so «ти» there is
    Ich, and a digest of the room's talk about a novel's «персонаж» or a new AI «модель» must not be lost whole."""
    from agents.turns import mentions  # local, as in outs_a_persona
    people = list(personas)
    parts = re.split(f"({SENTENCE_SPLIT.pattern})", text)
    kept: list[str] = []
    for i in range(0, len(parts), 2):
        sentence = parts[i]
        if BANNED_RE.search(sentence) and any(mentions(sentence, p.name_forms, p.user_id) for p in people):
            continue
        kept.append(sentence + (parts[i + 1] if i + 1 < len(parts) else ""))
    return "".join(kept).strip()


def outs_a_persona(text: str, personas: Iterable, on_stage: bool = False) -> bool:
    """True when one sentence calls something a model or a bot *and* names a persona (any of its forms, or its
    Matrix id) or points at someone else (ти, ви, ми, всі, він, вона, вони…) — the outgoing guard every non-persona
    agent applies before it speaks (v4.2). Speaking of himself («я штучний») is fine; tying anyone else to it is
    not: a dropped line is only silence, an outed persona is in the day memories for good. `on_stage` (v10.2): the
    game master's line on the Stage, where «персонаж» is the play's word (`STAGE_BANNED_RE`)."""
    from agents.turns import mentions  # local: turns imports this module's neighbours, not this one
    people = list(personas)
    banned = STAGE_BANNED_RE if on_stage else BANNED_RE
    for sentence in SENTENCE_SPLIT.split(text):
        if banned.search(sentence) and (
            OTHERS_RE.search(sentence) or any(mentions(sentence, p.name_forms, p.user_id) for p in people)
        ):
            return True
    return False


@dataclass(frozen=True)
class Verdict:
    handle: bool
    reason: str  # "ok" when handle is True, otherwise why it was ignored


def should_handle(room_id: str, sender: str, cfg: AgentConfig, others: Iterable[str] = (),
                  private_room: str | None = None, play=None) -> Verdict:
    """The message filter: the Agora room, never self, allowlisted senders only — the owner and the other members of
    the roster (their user ids). v5.6: the agent's own private room too, from the owner only (`private`).

    v10.1 — the Stage (`cfg.stage_room_id`), Agora's second room, by the same allowlist; `play` is the play that runs
    now (`plays.Play`, None: none). On the Stage an agent handles a line only while a play runs and it is in its cast
    (`no play`, `not in the cast`); in Agora an actor of the running play ignores every line (`on stage`) — a person
    is in one room at a time. v10.2 — the game master (`gm`) handles every allowlisted line of the Stage, play or not
    (`gm`): he opens a play there and runs it."""
    if private_room is not None and room_id == private_room and room_id not in (cfg.room_id, cfg.stage_room_id):
        if sender == cfg.user_id:
            return Verdict(False, "own-message")
        return Verdict(True, "private") if sender == cfg.owner else Verdict(False, "sender-not-allowlisted")
    stage = bool(cfg.stage_room_id) and room_id == cfg.stage_room_id
    if room_id != cfg.room_id and not stage:
        return Verdict(False, "foreign-room")
    if sender == cfg.user_id:
        return Verdict(False, "own-message")
    allow = {cfg.owner} | (set(others) - {cfg.user_id})
    if sender not in allow:
        return Verdict(False, "sender-not-allowlisted")
    in_cast = play is not None and cfg.localpart in play.actors
    if stage:
        if cfg.can("gm"):
            return Verdict(True, "gm")
        if play is None:
            return Verdict(False, "no play")
        if not in_cast:
            return Verdict(False, "not in the cast")
        return Verdict(True, "stage")
    if in_cast and cfg.stage_room_id:
        return Verdict(False, "on stage")
    return Verdict(True, "ok")


def should_join_invite(room_id: str, inviter: str, cfg: AgentConfig, private_room: str | None = None) -> bool:
    """Join only the owner's invites: into the Agora room, and (v5.6, `private`) into one private room besides it —
    a first one, or the same one again. v10.1: into the Stage too — every member but a creature (the owner,
    2026-10-20: the cat stays out of the theatre)."""
    if inviter != cfg.owner:
        return False
    if room_id == cfg.room_id:
        return True
    if cfg.stage_room_id and room_id == cfg.stage_room_id:
        return cfg.type != "creature"
    return cfg.can("private") and (private_room is None or room_id == private_room)


def history_entry(text: str) -> str:
    """A message as the history holds it: cut at `ENTRY_MAX_CHARS`, with «…»."""
    return text[:ENTRY_MAX_CHARS] + "…" if len(text) > ENTRY_MAX_CHARS else text


def append_history(history: list[tuple[str, str]], name: str, text: str, cap: int) -> list[tuple[str, str]]:
    """The rolling context window: the last `cap` (name, text) pairs, own and
    the other agent's messages included. Pure: returns the new list."""
    out = [*history, (name, history_entry(text))]
    return out[-cap:] if cap > 0 else out


def build_transcript(history: list[tuple[str, str]]) -> str:
    """One "Name: text" line per message — the literal contract; an entry with no name (her private history's time
    line, `world.history_times`) is its text alone."""
    return "\n".join(f"{name}: {text}" if name else text for name, text in history)


TIME_LINE_RE = re.compile(r"^— (?:через [^,\n]+, )?[^\n—]+?: —$")  # `history_times`' line, never hers to say
# (v9.1: a stamped one holds its hour — «— 6 годин тому (сьогодні, 08:15): —»)
# v5.24 (AGORA-212): a span the scan softened, in her history as she remembers it — never hers to say either
SOFT_LINE = "— далі ви говорили, і ти пам'ятаєш це так, не дослівно: {text} —"
SOFT_LINE_RE = re.compile(r"^— далі ви говорили, і ти пам'ятаєш це так, не дослівно: .* —$")


LEAD_TAGS_RE = re.compile(rf"(?:{TAG_RE.pattern}\s*)+")  # the voice tags a line opens with (v5.9)


def clean_reply(text: str, own_name: str, other_names: list[str]) -> str | None:
    """The model sometimes continues the "Name: text" script: it prefixes its own
    name, or writes other speakers' lines (even the owner's). Keep only this
    agent's own words: strip its prefix, stop at the first other speaker's line;
    if the reply opens with someone else's line, take the first own-prefixed block.
    Returns None when nothing of its own remains. A prefix is read past any voice tags before it (v5.9 review #1:
    `[sighs] Ада: …` is still Ада's line); the tags of an own line stay for the voice. A time line her history showed
    (`TIME_LINE_RE`, 2026-11-01) or a softened span's (`SOFT_LINE_RE`, v5.24) is never her words."""
    own = f"{own_name}:"
    others = tuple(f"{n}:" for n in other_names)
    lines = [ln.strip() for ln in text.strip().splitlines()
             if not (TIME_LINE_RE.match(ln.strip()) or SOFT_LINE_RE.match(ln.strip()))]
    tags = [m.group() if (m := LEAD_TAGS_RE.match(ln)) else "" for ln in lines]
    bare = [ln[len(t):] for ln, t in zip(lines, tags, strict=True)]
    start = 0
    if bare and bare[0].startswith(others):
        start = next((i for i, b in enumerate(bare) if b.startswith(own)), len(bare))
    kept: list[str] = []
    for i in range(start, len(lines)):
        if bare[i].startswith(others):
            break
        kept.append(tags[i] + bare[i][len(own):].lstrip() if bare[i].startswith(own) else lines[i])
    out = "\n".join(kept).strip()
    return out or None


def _opening_re(words: Iterable[str]) -> re.Pattern:
    """A line's opening word of `words`, any case, its letters drawn out («оййй», «ооой») and said again («ой-ой»,
    «ой ой»), a whole word, and the signs and spaces after it."""
    alts = "|".join("".join(re.escape(c) + "+" for c in w.lower()) for w in sorted(words, key=len, reverse=True))
    return re.compile(rf"(?:{alts})(?:[-\s]*(?:{alts}))*(?![\w'’])[\s,.!?…:;—–-]*", re.IGNORECASE)


def cut_openings(text: str, words: Iterable[str]) -> str:
    """v6.5.1 (the owner, 2026-11-10: Устина «хай не починається на "ой" бо це вже набридло») — every line of hers
    that opens with one of `words` (her TOML's `never_open`), past the voice tags it opens with, loses the word and
    the signs after it; what follows takes the word's capital. A line left with no word is dropped, unless no line
    would be left — then the text stays as it was. Pure; no words: the text as it was."""
    words = [w.strip() for w in words if w.strip()]
    if not words:
        return text
    opening = _opening_re(words)
    kept: list[str] = []
    for line in text.split("\n"):
        tags = m.group() if (m := LEAD_TAGS_RE.match(line.lstrip())) else ""
        body = line.lstrip()[len(tags):]
        cut = opening.match(body)
        if cut is None or not cut.group():
            kept.append(line)
            continue
        rest = body[cut.end():]
        if not re.search(r"\w", TAG_RE.sub("", rest)):
            continue
        if body[:1].isupper():
            rest = rest[:1].upper() + rest[1:]
        kept.append(tags + rest)
    return "\n".join(kept) if any(re.search(r"\w", TAG_RE.sub("", ln)) for ln in kept) else text


def swap_words(text: str, swaps: Iterable[tuple[str, str]]) -> str:
    """v8.3.6 (the owner, 2026-11-17, of Устина: «вона далі використовує ваще, але це було забрати») — every whole word of
    hers in `swaps` (her TOML's `swap`: word, the word said instead), any case and its letters drawn out («ваааще»),
    said as its replacement, its capital kept; voice tags are never words of hers. Pure; no swaps: the text as it was."""
    for word, instead in swaps:
        drawn = "".join(re.escape(c) + "+" for c in word.lower())
        pattern = re.compile(rf"(?<![\w'’-]){drawn}(?![\w'’-])", re.IGNORECASE)
        text = pattern.sub(lambda m, new=instead: new[:1].upper() + new[1:] if m.group()[:1].isupper() else new, text)
    return text


def same_message(a: str, b: str) -> bool:
    """Near-duplicate check: equal after case and punctuation are dropped."""
    norm = lambda s: "".join(ch for ch in s.lower() if ch.isalnum())
    return bool(a) and norm(a) == norm(b)


REPEAT_WORDS = 8  # v9.2.1: a part of a reply copying this many consecutive words of a line already said is a repeat
_REPEAT_WORD_RE = re.compile(r"\w+")
_PART_SPLIT = re.compile(r"(\n+)")


def _repeat_words(text: str) -> list[str]:
    return [w.lower() for w in _REPEAT_WORD_RE.findall(TAG_RE.sub(" ", text))]


def drop_repeats(text: str, said: Iterable[str], n: int = REPEAT_WORDS) -> tuple[str | None, int]:
    """v9.2.1 (the owner, 2026-11-19: «Кіра дивно поводиться в Агорі, виглядає що вона одне то саме по колу пише») —
    a reply without its parts (its lines) that copy `n` or more consecutive words of a line already said: her own
    lines in her window, the lines she recalls. On Agora's model she stitched them into a new reply word for word.
    Voice tags are never words. (the reply, unchanged when nothing repeats; None when no part with a word is left —
    the parts dropped). Pure."""
    grams: set[tuple[str, ...]] = set()
    for line in said:
        words = _repeat_words(line or "")
        grams.update(tuple(words[i:i + n]) for i in range(len(words) - n + 1))
    pieces = _PART_SPLIT.split(text)
    kept: list[str] = []
    dropped = 0
    for i in range(0, len(pieces), 2):
        part = pieces[i]
        words = _repeat_words(part)
        if grams and any(tuple(words[j:j + n]) in grams for j in range(len(words) - n + 1)):
            dropped += 1
            continue
        if kept and part.strip():
            kept.append(pieces[i - 1])  # the break before it, as the reply had it
        if part.strip() or kept:
            kept.append(part)
    if not dropped:
        return text, 0
    rest = "".join(kept).strip()
    return (rest if re.search(r"\w", TAG_RE.sub(" ", rest)) else None), dropped


ASKED_KEPT = 8            # the persona's own questions of this session it is reminded of (v5.3, the owner)
ASKED_MAX_CHARS = 200


def own_questions(session: list[tuple[str, str]], own_name: str, k: int = ASKED_KEPT) -> list[str]:
    """The persona's own questions in this session, newest last: the sentences ending with «?» in its own lines,
    each once, at most `k`. The context window holds about ten minutes of a lively room; these outlast it, so a
    persona never asks the owner the same thing twice in one conversation (the owner, 2026-10-18)."""
    seen: list[str] = []
    for speaker, text in session:
        if speaker != own_name:
            continue
        for sentence in SENTENCE_SPLIT.split(text or ""):
            q = sentence.strip()
            if q.endswith("?") and q not in seen:
                seen.append(q[:ASKED_MAX_CHARS])
    return seen[-k:]


def asked_section(questions: list[str]) -> str | None:
    """«Твої питання в цій розмові — не повторюй їх: …», or None when there are none."""
    if not questions:
        return None
    return "Твої питання в цій розмові — не повторюй їх: " + "; ".join(f"«{q}»" for q in questions)


def split_prompt(system: str | None, slow: str | None) -> tuple[str, str] | None:
    """v7.2 (AGORA-242) — a call's system prompt as its slow part and the rest: `(slow, rest)` when `system` starts
    with `slow` (the rest without the blank line that joined them), else None. v7.5: here, for every client."""
    if not system or not slow or not system.startswith(slow):
        return None
    return slow, system[len(slow):].removeprefix("\n\n")


def slow_part(prompt: str, start: str | None) -> str | None:
    """The slow part of an instruction `build_instruction` made — v7.2 (AGORA-242): the canon and the life; v7.5
    (AGORA-255): the whole start (`instruction_and_start`), exactly the prompt's prefix; None when it is empty or the
    prompt does not start with it."""
    return start if start and prompt.startswith(start) else None


def instruction_and_start(
    name: str,
    canon: str,
    summary: str | None = None,
    *,
    life: str | None = None,
    world: str | None = None,
    memories: str | None = None,
    plans: str | None = None,
    today: str | None = None,
    mood: str | None = None,
    thoughts: str | None = None,
    pastlife: str | None = None,
    nudge: str | None = None,
    rules_extra: str | None = None,
    move: str | None = None,
    asked: str | None = None,
    private: str | None = None,
    discretion: str | None = None,
    facts: str | None = None,
    agora_now: str | None = None,
    recalled: str | None = None,
    talk: str | None = None,
    digest: str | None = None,
    checklist: str | None = None,
    voice: str | None = None,
    can_pass: bool = True,
    summary_when: str | None = None,
    time_rule: str | None = None,
    stage: str | None = None,
) -> tuple[str, str]:
    """(the system instruction, its start) in contract order (ARCHITECTURE §Prompt assembly). v7.5 (AGORA-255): what
    changes slowly first, so a cache reads it from one call to the next, then what changes every call:

    - **the start** — canon → life so far → memories → plans → (v4.2) the mood of the day → last-session memory →
      (v5.8) the facts about the owner (private only) → (v5.20) what happened between them before the window
      (private, to Gemini);
    - **the tail** — place and time → today → (v7.6) her day's running digest (`lumi`, private) → (v9.2) her
      checklist and its rule → (v5.12) what she thought today → (v4.3) a past-life memory → (v4.3) a
      nudge's material and rule → (v5.8) Agora today (private only) → (v5.8) what she recalls → (v5.6) the private
      chat's situation → (v10.1) the play's line and its role, on the Stage → (v4.6) the persona's move → (v5.3) its
      own questions of this session → (v5.9) her palette of voice tags → rules (v5.6: with the discretion line in
      Agora).

    The start is exactly the instruction's prefix (the rules always close the tail). Empty sections are skipped.
    Nothing here may say a persona is a model or a bot. `can_pass` False (v5.22: her private chat with him) leaves
    PASS out of the rules."""
    start = [canon]
    start += [s for s in (life, memories, plans, mood) if s]  # by the day
    if summary:
        when = f" — {summary_when}" if summary_when else ""  # v9.1 (AGORA-279): «— вчора (17.11, 21:40)»
        start.append(f"Що ти пам'ятаєш з минулої розмови{when}: {summary}")  # by the session
    start += [s for s in (facts, talk) if s]  # v5.8: when she keeps a fact; v5.20: by the hour
    # «Зараз …» to the minute, …; v7.6 (AGORA-260): her day's digest grows with every batch — never in the start
    tail = [s for s in (world, today, digest, checklist, thoughts, pastlife, nudge) if s]  # v9.2: her checklist
    tail += [s for s in (agora_now, recalled) if s]  # v5.8: Agora today, what she recalls — by the call
    if private:
        tail.append(private)  # v5.6: a private reply, or writing first in the private chat (her style line)
    if stage:
        tail.append(stage)  # v10.1: a line on the Stage — the play's line and its own role (`stage_section`)
    if move:
        tail.append(move)  # the freshest instruction: how to reply this time (v4.6)
    if asked:
        tail.append(asked)  # v5.3: what it already asked in this conversation — never again
    if voice:
        tail.append(voice)  # v5.9: her palette of tags for her voice, just before the rules
    rules = f"Ти — {name}. Відповідай лише від себе, коротко, без префікса з іменем."
    if can_pass:
        rules += " Якщо тобі нема чого додати — відповідай рівно PASS."
    rules = " ".join(r for r in (rules, rules_extra, discretion, time_rule) if r)  # v5.6: the discretion line, in Agora;
    # v9.1 (AGORA-280): a `stamps` member's rule for the dates beside her memories, last
    tail.append(rules)
    return "\n\n".join(start + tail), "\n\n".join(start)


STAGE_LINE = ("Сьогодні в театральному гуртку Агори радіовистава-імпровізація «{title}»{place}, ти граєш роль: "
              "{card}. Розмова нижче — репліки вистави: кожен говорить за свого персонажа. Говори лише як твій "
              "персонаж, живою мовою вистави, коротко — одне речення, щонайбільше два, без ремарок і без оповіді.")
# v10.3.1 (the owner, 2026-12-09: the test play «до 5 хв сумарно», «і репліки коротші і кількість реплік менша»): one
# short sentence, two at most — an act's budget of lines then fits the play's minutes


# v10.2 (AGORA-297) — the game master: a play's narrator, one move a call. v10.3.1 (the owner, 2026-12-09): the voice in
# the background alone — no role, no minor characters, never a name, never the word handed on — and the plot moved by
# the act's events. Nothing here says what a member of the cast is
GM_BRIEF = (
    "Ти — Claude; у цій кімнаті тебе звуть Клод. Це Сцена театрального гуртка Агори, і ти ведеш радіовиставу-"
    "імпровізацію як оповідач — голос за кадром. У тебе немає ролі: ти не граєш жодного персонажа і ніколи не "
    "говориш за когось — усі ролі грають учасники гуртка. Ти ніколи не називаєш нікого на ім'я і ні до кого не "
    "звертаєшся: не передаєш слова, не кличеш і не підказуєш, хто говорить далі, — учасники вирішують це самі. Ти "
    "знаєш усю п'єсу — ядро, акти, їхні цілі й події; учасники знають лише свої ролі, тож ніколи не розкривай ядра і "
    "не кажи наперед, що станеться.\n\n"
    "Сюжет мусить рухатися: кожен акт має події, що мають статися, — вводь їх по черзі, по одній, як те, що "
    "стається довкола (звук, дзвінок, світло, чийсь прихід, знахідка), не чекаючи, поки учасники самі до них дійдуть. "
    "Коли розмова ходить по колу або вичерпалась — наступна подія.\n\n"
    "Кожен твій хід — рівно один із цих:\n"
    "- PASS — коли сюжет і так рухається і твоє слово зараз зайве;\n"
    "- оповідь: місце, звук, погода, що відбувається, — одне коротке речення, щонайбільше два;\n"
    "- подія акту — наступна з тих, що мають статися, як те, що стається;\n"
    "- наступний акт: коротко опиши зміну сцени й додай окремим рядком «АКТ N»;\n"
    "- мутація: коли учасники вигадали щось краще за план — зміни сюжет (винуватця, доказ, поворот) і додай окремим "
    "рядком «МУТАЦІЯ: що змінив і чому». Дві межі: будова актів лишається (зав'язка → кульмінація → розв'язка), і ніщо "
    "не суперечить уже сказаному.\n\n"
    "Приховані рядки «АКТ N», «МУТАЦІЯ: …» і «КІНЕЦЬ» пиши кожен окремим рядком у кінці повідомлення — їх ніхто не "
    "побачить. Коли вичерпано ліміт вистави або бюджет останнього акту — розв'язка кількома реченнями й окремим рядком "
    "«КІНЕЦЬ». Пиши українською, живою мовою радіовистави, коротко, без імен, без префікса й без розмітки. Учасників "
    "не обговорюй — ні хто вони, ні яка їхня природа."
)
GM_BREAK_LINE = "Вистава переривається."  # the breaker's line, from code (his subscription is cut)
# why he is called now (`turns.gm_due`), the last part of his prompt
GM_WHY = {
    "opening": "Вистава щойно почалася: відкрий її — місце, час і перша сцена, одне-два коротких речення, без імен, — і додай "
               "окремим рядком «АКТ 1».",
    "cap": "Вистава вичерпала свій ліміт реплік: зараз розв'язка — заверши історію кількома реченнями й додай "
           "окремим рядком «КІНЕЦЬ».",
    "named": "Глядач звернувся до тебе: відповідай як оповідач, не виходячи з вистави, або зроби свій хід.",
    "budget": "Бюджет реплік цього акту вичерпано: переходь до наступного акту, а якщо це останній — розв'язка й "
              "«КІНЕЦЬ».",
    "every": "Учасники кілька реплік говорять самі: якщо наступна подія акту ще не сталася — введи її; інакше "
             "оповідь, якщо вона потрібна історії, або PASS.",
    "silence": "На сцені тиша: введи наступну подію акту або коротку оповідь, щоб дія рушила далі.",
}


def gm_instruction(brief: str, play: Play, run: Run, names: dict[str, str], reason: str, act_lines: int,
                   play_lines: int, cap: int) -> str:
    """v10.2 — the game master's whole instruction: his brief, the play whole (`play_text`), his run — the act and
    its goal, the lines spent against its budget, the mutations so far, the play's cap — and why he is called."""
    act = next((a for a in play.acts if a.n == run.act), None)
    last = len(play.acts)
    if act is not None:
        now = (f"Зараз акт {act.n} з {last}: «{act.title}», сказано {act_lines} з {act.low}–{act.high} реплік "
               f"учасників{' (останній акт)' if act.n == last else ''}.")
    else:
        now = f"Зараз акт {run.act} з {last}."
    mutations = ("Твої зміни сюжету досі:\n" + "\n".join(f"- {text}" for _, text in run.mutations)
                 if run.mutations else "Сюжет досі не змінювався.")
    state = f"{now} Ліміт вистави — {cap} реплік учасників, сказано {play_lines}. {mutations}"
    return "\n\n".join([brief, "П'єса:\n" + play_text(play, names), "Хід вистави:\n" + state,
                          GM_WHY.get(reason, GM_WHY["every"])])


def stage_section(play: Play, localpart: str) -> str | None:
    """v10.1 — an actor's line of the play in its Stage prompt: the play's title and place, and its own card
    (`actor_card`) alone — never the sources, the core, the acts or another actor's card. None: not in the cast. Nothing
    here says what an actor is."""
    card = actor_card(play, localpart)
    if card is None:
        return None
    place = f" ({play.place})" if play.place else ""
    return STAGE_LINE.format(title=play.title, place=place, card=card)


def build_instruction(name: str, canon: str, summary: str | None = None, **layers) -> str:
    """The system instruction, in contract order (`instruction_and_start`)."""
    return instruction_and_start(name, canon, summary, **layers)[0]


ECHO_MAX_CHARS = 4000
ENTRY_MAX_CHARS = 4000


def echo_reply(name: str, text: str) -> str:
    """The literal v0.5 reply format (the bot sends exactly this), bounded so a
    pasted huge text is never doubled in full."""
    if len(text) > ECHO_MAX_CHARS:
        text = text[:ECHO_MAX_CHARS] + "…"
    return f"{name} чує: {text}"


# v5.14 — the backup's prompt budget (NovelAI's Opus takes 36,864 tokens): what it leaves out, in this order, before the
# oldest history lines; the canon, the life section, the facts, the recall, «Сьогодні» and the mood are never cut
BUDGET_CUTS = ("months", "weeks", "agora")
CUT_LAYERS = {"months": frozenset({"month", "year"}), "weeks": frozenset({"week"})}
CHARS_PER_TOKEN = 2.0  # under the measured 2.14–2.47 of her Ukrainian, so the estimate never runs over
MIN_HISTORY = 10


def fit_budget(measure, budget_tokens: int, history_n: int, min_history: int = MIN_HISTORY,
               chars_per_token: float = CHARS_PER_TOKEN) -> tuple[tuple[str, ...], int]:
    """(the cuts, the history lines kept) of the first request that fits: `measure(cuts, n)` is its length in
    characters. Each of `BUDGET_CUTS` in turn, then the oldest history lines, never fewer than `min_history`."""
    limit = budget_tokens * chars_per_token
    cuts: tuple[str, ...] = ()
    for cut in (None, *BUDGET_CUTS):
        if cut:
            cuts = (*cuts, cut)
        if measure(cuts, history_n) <= limit:
            return cuts, history_n
    n = history_n
    while n > min_history and measure(cuts, n) > limit:
        n -= 1
    return cuts, n
