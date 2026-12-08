"""Turn-taking for N agents (v4.1): who replies, after what delay — pure functions, rng injected.

ARCHITECTURE §Turn-taking. Every agent derives every decision from the same inputs — the server-assigned
`event_id`, the shared room timeline and the roster that ships in every image — so they all agree with no shared
state and no coordination (never add any).
"""

from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace

from agents.config import AgentConfig
from agents.plays import CAST_PREFIX, Play, Run, play_cap, stage_names
from agents.roster import Member, speakers

PASS_RE = re.compile(r"^\W*PASS\W*$")
TRAILING_PASS_RE = re.compile(r"\s*\bPASS\W*$")
# the owner addressing the whole room → every member answers. Only in an addressing position — the start of the
# message, right before , ! ? or its end, or after «ви»/«вам» — so «я кожен день гуляю» is no address (review #4)
_GROUP = r"(?:всі|усі|всім|усім|кожен|кожна|кожному)"
GROUP_RE = re.compile(
    rf"^\W*{_GROUP}(?!\w)|(?<!\w){_GROUP}\s*(?:[,!?]|$)|(?<!\w)(?:ви|вам)\s+{_GROUP}(?!\w)", re.IGNORECASE)

# a timeline entry: (speaker name, server_ts_ms, event_id[, purr]) — the same for every agent in the room
Entry = tuple

# v4.2 — the cat's purrs: produced in code (zero tokens); every agent recognises one in the timeline
PURRS = ("Мрррр.", "Мур.", "Мур-мур…", "*потягується*", "*мружиться*", "Мрр… *позіхає*")
# One way only to split a line into tokens: the separators trail each token, so nothing can backtrack (review #1).
PURR_RE = re.compile(r"^(?:(?:м+у*р+(?:-м+у*р+)?|\*[^*\n]{1,30}\*)[\s.,!…]*)+$", re.IGNORECASE)
PURR_MAX_CHARS = 80


def is_purr(text: str) -> bool:
    """A purr-only line («Мрррр.», «мур-мур…», «*потягується*»): it never counts in a wave, never makes anyone
    answer, and is transparent to "the latest message" (v4.2)."""
    t = (text or "").strip()
    return bool(t) and len(t) <= PURR_MAX_CHARS and bool(PURR_RE.match(t))


def _real(timeline: list) -> list:
    """The timeline without purrs."""
    return [e for e in timeline if not (len(e) > 3 and e[3])]


@dataclass(frozen=True)
class ReplyDecision:
    reply: bool
    delay_s: float = 0.0
    reason: str = ""
    purr: bool = False  # v4.2: the reply is a purr, produced in code


def mentions(text: str, forms: Iterable[str], user_id: str) -> bool:
    """True when `text` names this agent — any of its `name_forms` from the roster, as a whole word — or its
    Matrix id."""
    low = text.lower()
    if user_id.lower() in low:
        return True
    return any(re.search(rf"(?<!\w){re.escape(f)}(?!\w)", low) for f in forms)


OWNER_FORMS = ("ich",)  # how the room names the owner — the agents call him «Ich»


def names_owner(text: str) -> bool:
    """v4.6 review #1: an agent's message that asks the owner by name — no other agent takes it over."""
    low = text.lower()
    return any(re.search(rf"(?<!\w){re.escape(f)}(?!\w)", low) for f in OWNER_FORMS)


def claude_mode(answered_text: str, name_forms: Iterable[str], user_id: str) -> str:
    """v4.5 — Claude's reply mode from the message he answers: `direct` when it names him (any name form or his
    Matrix id) or addresses everyone (review #5 — «всім…» asks him too, as in v4.4), `philosopher` when the
    turn-taking brought him in unasked."""
    text = answered_text or ""
    return "direct" if mentions(text, name_forms, user_id) or addresses_everyone(text) else "philosopher"


def addresses_everyone(text: str) -> bool:
    return bool(GROUP_RE.search(text))


def rank(event_id: str, members: Iterable[Member]) -> list[str]:
    """Weighted rendezvous (highest-random-weight) hashing: the members' localparts, highest score first.

    The same `event_id` always gives the same order on every machine — `hashlib`, never Python's salted `hash()`;
    a member's share of first places follows its weight; different events give different orders."""
    def score(m: Member) -> tuple[float, str]:
        return (-m.weight / math.log(uniform(event_id, m.localpart)), m.localpart)
    return [m.localpart for m in sorted(members, key=score, reverse=True)]


def uniform(event_id: str, localpart: str) -> float:
    """A deterministic draw strictly inside (0, 1): 52 bits of sha256, centred — (x + 0.5) / 2**52 is exactly
    representable, so it never rounds to 0.0 or 1.0 (code review #6: the old (x + 1) / (2**64 + 1) rounded to 1.0
    for the top digests)."""
    x = int.from_bytes(hashlib.sha256(f"{event_id}\n{localpart}".encode()).digest()[:8], "big") >> 12
    return (x + 0.5) / 2**52


def named(text: str, members: Iterable[Member]) -> list[Member]:
    """The members a message names — never a herald (v5.1): he takes no turn, so naming him chooses no one."""
    return [m for m in speakers(members) if mentions(text, m.name_forms, m.user_id)]


def owner_repliers(event_id: str, text: str, roster: Mapping[str, Member], k: int) -> list[str]:
    """R1 — who answers an owner message: the named agents; on a group address every ranked and mention-only
    member; otherwise the top `k` ranked members by `rank`."""
    by_name = named(text, roster.values())
    if by_name:
        return [m.localpart for m in by_name]
    if addresses_everyone(text):
        return [m.localpart for m in roster.values() if m.mode in ("ranked", "mention-only")]
    return rank(event_id, [m for m in roster.values() if m.mode == "ranked"])[:max(k, 0)]


def next_speaker(event_id: str, sender_id: str, text: str, roster: Mapping[str, Member]) -> str | None:
    """R2 — the one candidate to follow an agent message: among the members it names (ranked or mention-only),
    otherwise among the ranked members — never its sender; top by `rank`. A message that names only an ambient
    member (the cat) has no candidate: he answers it himself (v4.5 review #3 — two answers, one dropped by R3); nor
    does one that names only the owner: it waits for him (v4.6 review #1)."""
    others = [m for m in roster.values() if m.user_id != sender_id]
    called = named(text, others)
    by_name = [m for m in called if m.mode in ("ranked", "mention-only")]
    if not by_name and (any(m.mode == "ambient" for m in called) or names_owner(text)):
        return None  # the cat answers himself; a question to the owner waits for him (v4.6 review #1)
    pool = by_name or [m for m in others if m.mode == "ranked"]
    return rank(event_id, pool)[0] if pool else None


def wave_count(timeline: list[Entry], owner_name: str, now_ms: int | None = None,
               window_ms: int | None = None) -> int:
    """Agent messages since the owner's last one, newest first — **including** the message being answered (the
    timeline's last entry). With a window, only those newer than `now_ms - window_ms` count, so the limit is a
    rate (MAX_BOT_TURNS per window), not a lock until the owner speaks. Replaces v1.2's `bot_streak`, which
    excluded the answered message: the same behavior needs MAX_BOT_TURNS + 1."""
    n = 0
    for name, ts, *_ in reversed(_real(timeline)):
        if name == owner_name:
            break
        if window_ms is not None and now_ms is not None and int(ts) < now_ms - window_ms:
            break
        n += 1
    return n


def wave_frees_at(timeline: list[Entry], owner_name: str, now_ms: int, window_ms: int, max_turns: int) -> int | None:
    """When a blocked wave drops below `max_turns` (server ms), or None if it is not blocked."""
    counted: list[int] = []
    for name, ts, *_ in reversed(_real(timeline)):
        if name == owner_name or ts < now_ms - window_ms:
            break
        counted.append(ts)
    if len(counted) < max_turns or max_turns <= 0:
        return None
    return counted[max_turns - 1] + window_ms + 1


def pending_answers(timeline: list[Entry], owner_event_id: str | None, chosen_names: set[str], owner_name: str,
                    now_ms: int | None = None, lapse_ms: int | None = None) -> int:
    """How many of the owner's chosen repliers have not answered yet. Every agent computes the chosen set from the
    same owner message (`owner_repliers` is deterministic), so the answers still on their way are reserved in the
    wave: an agent-to-agent reply never overtakes them. A reservation lapses `lapse_ms` (FALLBACK_S) after the
    owner's message — a chosen agent that passed, failed or is away never holds the wave (code review #2). Any
    line counts as arriving, a purr-worded one too: the cat's spoken «Мрр.» is his answer (v4.2 review #13)."""
    for i, (name, ts, eid, *_) in enumerate(timeline):
        if eid == owner_event_id:
            if lapse_ms is not None and now_ms is not None and now_ms - ts >= lapse_ms:
                return 0
            arrived = {n for n, *_ in timeline[i + 1:] if n != owner_name}
            return len(chosen_names - arrived)
    return 0


def reservation_lapses_at(timeline: list[Entry], owner_event_id: str | None, lapse_ms: int) -> int | None:
    """When the owner's pending answers stop holding the wave (server ms), or None if the message is not seen."""
    for _name, ts, eid, *_ in timeline:
        if eid == owner_event_id:
            return ts + lapse_ms
    return None


def is_latest(timeline: list[Entry], event_id: str) -> bool:
    """The event is still the room's latest message — a purr is transparent: it never makes a message "not the
    latest" (R3, R4's resume and the fallback all ask this)."""
    real = _real(timeline)
    return bool(real) and real[-1][2] == event_id


def still_current(timeline: list[Entry], trigger_id: str, owner_name: str, now_ms: int, window_ms: int,
                  max_turns: int, reserved: int = 0) -> bool:
    """R3 — an agent-to-agent reply fires only while the message it answers is still the latest one and the wave
    (with the owner's answers still on their way) is still below the limit."""
    return is_latest(timeline, trigger_id) and wave_count(timeline, owner_name, now_ms, window_ms) + reserved < max_turns


def fallback_due(timeline: list[Entry], owner_event_id: str) -> bool:
    """True while the owner's message is still the room's latest: no agent has answered it and the owner has not
    written again (a newer owner message brings its own R1)."""
    return is_latest(timeline, owner_event_id)


def fallback_replier(event_id: str, text: str, roster: Mapping[str, Member], k: int) -> str | None:
    """The best-ranked ranked member that R1 did not choose — only for an unnamed, non-group owner message."""
    if named(text, roster.values()) or addresses_everyone(text):
        return None
    chosen = set(owner_repliers(event_id, text, roster, k))
    rest = [m for m in roster.values() if m.mode == "ranked" and m.localpart not in chosen]
    return rank(event_id, rest)[0] if rest else None


def decide_reply(
    sender: str,
    text: str,
    event_id: str,
    wave: int,
    cfg: AgentConfig,
    me: Member,
    roster: Mapping[str, Member],
    *,
    owner_repliers_k: int,
    max_bot_turns: int,
    bot_reply_p: float,
    reply_delay_s: float,
    rng: Callable[[], float],
    react_p: float = 0.3,
    purr_p: float = 0.8,
    resumed: bool = False,
) -> ReplyDecision:
    """The who-replies rule for one incoming, already-allowlisted message. `wave` is `wave_count` with the message
    itself plus the owner's answers still on their way (`pending_answers`); answers to the owner never wait for
    it, agent-to-agent replies stay below `max_bot_turns`."""
    def delay() -> float:
        return 1.0 + rng() * max(reply_delay_s - 1.0, 0.0)

    talkers = speakers(roster.values())  # v5.1: a herald is never answered
    allowed = sender == cfg.owner or any(m.user_id == sender for m in talkers)
    if me.mode == "ambient" and allowed and sender != me.user_id:
        return _ambient(sender, text, event_id, wave, cfg, me, max_bot_turns, react_p, purr_p, delay)
    if sender != cfg.owner and is_purr(text):
        return ReplyDecision(False, reason="purr")  # a purr never makes anyone answer
    if sender == cfg.owner:
        if me.localpart not in owner_repliers(event_id, text, roster, owner_repliers_k):
            return ReplyDecision(False, reason="owner-chose-others")
        if mentions(text, me.name_forms, me.user_id):
            return ReplyDecision(True, 0.0, "owner-mentioned-me")
        return ReplyDecision(True, delay(), "owner-chose-me")
    if any(m.user_id == sender for m in talkers) and sender != me.user_id:
        if next_speaker(event_id, sender, text, roster) != me.localpart:
            return ReplyDecision(False, reason="not-next-speaker")
        if wave >= max_bot_turns:
            return ReplyDecision(False, reason="wave-limit")
        # an address is always answered (the owner, 2026-10-11) inside a burst; an unnamed candidate rolls the coin,
        # and so does a resumed one (R4) — or two agents naming each other would never stop (v4.5 review #2)
        if (resumed or not mentions(text, me.name_forms, me.user_id)) and rng() >= bot_reply_p:
            return ReplyDecision(False, reason="probability")
        return ReplyDecision(True, delay(), "next-speaker")
    return ReplyDecision(False, reason="not-allowlisted")


# --- v10.1: the Stage's turns ------------------------------------------------------------------------------------
def _names_any(text: str, forms: Iterable[str]) -> bool:
    """`mentions` without a Matrix id: the text names one of `forms`, as a whole word."""
    low = text.lower()
    return any(re.search(rf"(?<!\w){re.escape(f)}(?!\w)", low) for f in forms if f)


def stage_lines(timeline: list[Entry], member: Member) -> int:
    """A member's lines in the Stage's timeline (since the run's start) — what its cap counts."""
    return sum(1 for name, *_ in timeline if name == member.name)


def stage_order(event_id: str, sender_id: str, text: str, cast: list[Member], play: Play) -> tuple[list[str], set[str]]:
    """R2 on the Stage: the cast but the sender in the order the turn goes — the actors whose characters the line names
    first, else those it names by their own names, each group by `rank`; then the rest by `rank`. With the localparts
    the line named. An actor's line that names no actor but a minor character (`## Епізодичні`) has no order: the game
    master plays it (v10.2) — his own narration naming one still passes the word."""
    names = stage_names(play)
    others = [m for m in cast if m.user_id != sender_id]
    by_role = [m for m in others if _names_any(text, names.get(m.localpart, ()))]
    by_own = [m for m in others if mentions(text, m.name_forms, m.user_id)]
    first = by_role or by_own
    if not first and len(others) < len(cast) and _names_any(text, play.minors):
        return [], set()
    called = {m.localpart for m in first}
    return rank(event_id, first) + rank(event_id, [m for m in others if m.localpart not in called]), called


def decide_stage_reply(
    sender: str,
    text: str,
    event_id: str,
    cfg: AgentConfig,
    me: Member,
    roster: Mapping[str, Member],
    play: Play,
    stage_timeline: list[Entry],
    *,
    actor_lines: int,
    reply_p: float,
    reply_delay_s: float,
    rng: Callable[[], float],
) -> ReplyDecision:
    """v10.1 — the who-replies rule for one allowlisted line of the Stage while `play` runs; `stage_timeline` is the
    Stage's own timeline since the run's start, the line itself included. Only the cast speaks there; the owner is
    only the audience (R1 never runs); R2 chooses the one next actor (`stage_order`); no wave limit; an actor at
    `actor_lines` of its own lines passes the turn to the next in order, and at the play's cap (that × the cast) no
    actor speaks; a named actor always answers, an unnamed one rolls `reply_p`. Agora's `decide_reply` is
    untouched."""
    def delay() -> float:
        return 1.0 + rng() * max(reply_delay_s - 1.0, 0.0)

    cast = [roster[lp] for lp in play.actors if lp in roster and roster[lp].mode != "none"]
    if me.localpart not in {m.localpart for m in cast}:
        return ReplyDecision(False, reason="not-in-cast")
    if sender == cfg.owner:
        return ReplyDecision(False, reason="audience")
    if sender == me.user_id:
        return ReplyDecision(False, reason="own-message")
    if text.startswith(CAST_PREFIX) and any(m.user_id == sender and m.can("gm") for m in roster.values()):
        return ReplyDecision(False, reason="cast-line")  # v10.2: the opening names the cast — it chooses no actor
    if sum(stage_lines(stage_timeline, m) for m in cast) >= play_cap(play, actor_lines):
        return ReplyDecision(False, reason="play-cap")
    order, called = stage_order(event_id, sender, text, cast, play)
    if not order:
        return ReplyDecision(False, reason="minor-character")
    by_lp = {m.localpart: m for m in cast}
    free = [lp for lp in order if stage_lines(stage_timeline, by_lp[lp]) < actor_lines]
    if not free or free[0] != me.localpart:
        # my own cap handed the turn on only when the turn would have been mine before the actor it went to
        passed = (stage_lines(stage_timeline, me) >= actor_lines
                  and (not free or order.index(me.localpart) < order.index(free[0])))
        return ReplyDecision(False, reason="actor-cap" if passed else "not-next-speaker")
    if me.localpart not in called and rng() >= reply_p:
        return ReplyDecision(False, reason="probability")
    return ReplyDecision(True, delay(), "named-on-stage" if me.localpart in called else "next-on-stage")


# --- v10.2: Agora during a play ------------------------------------------------------------------------------------
def off_stage(roster: Mapping[str, Member], cast: Iterable[str]) -> dict[str, Member]:
    """Agora's roster while a play runs (the owner, 2026-12-08: «так, додай у v10.2»; code review v10.1 #3): the
    cast's members in turn mode `none`, as members not in the room — R1, R2, the fallback, the reservations and the
    «ask someone» move rank only the rest. Every agent derives it from the same run state."""
    on_stage = set(cast)
    return {lp: replace(m, mode="none") if lp in on_stage else m for lp, m in roster.items()}


# --- v10.2: the game master's turn ---------------------------------------------------------------------------------
GM_REASONS = ("opening", "cap", "named", "minor", "budget", "every", "silence",
              "stalled")  # code review v10.2 #2: no call — the play is over, `stopped`
GM_QUIET_MAX = 3  # his calls with no actor line since, before a silent Stage is a stalled play


def names_actor(text: str, cast: list[Member], play: Play) -> bool:
    """The line names an actor of the cast — by its character's name forms or by its own (as `stage_order`)."""
    roles = stage_names(play)
    return any(_names_any(text, roles.get(m.localpart, ())) or mentions(text, m.name_forms, m.user_id) for m in cast)


def gm_due(
    lines: list[tuple[str, int, str]],
    *,
    play: Play,
    run: Run,
    cast: list[Member],
    gm: Member,
    owner_name: str,
    now_ms: int,
    last_call_ms: int | None,
    pending: bool,
    actor_lines: int,
    every_n: int,
    silence_s: float,
    quiet_calls: int = 0,
) -> str | None:
    """v10.2 — why the game master is called now, or None. `lines` are the Stage's `(speaker, ts_ms, text)` since the
    run's start; `last_call_ms` is when his last call of this run began (None: none yet). Never while his reply is on
    its way. Then, in order: `opening` (no call yet: he opens the play), `cap` (the play's cap is reached), `named` (the
    owner's last line names him), `minor` (an actor's last line names a minor character and no actor), `budget` (the
    current act's line budget `high` is spent), `every` (`every_n` actor lines without him), `silence` (`silence_s`
    of silence since the Stage's last line and his last call). A line triggers him once: only a line newer than his
    last call counts. Code review v10.2 #2: `quiet_calls` are his calls since the last actor line — where `silence`
    would call him a `GM_QUIET_MAX`th time more, the play is `stalled` (nobody answers: it ends, no call)."""
    if pending:
        return None
    if last_call_ms is None:
        return "opening"

    def newer(line) -> bool:
        return line[1] > last_call_ms

    actors = {m.name for m in cast}
    acted = [ln for ln in lines if ln[0] in actors]
    if acted and len(acted) >= play_cap(play, actor_lines) and newer(acted[-1]):
        return "cap"
    owners = [ln for ln in lines if ln[0] == owner_name]
    if owners and newer(owners[-1]) and mentions(owners[-1][2], gm.name_forms, gm.user_id):
        return "named"
    if acted and newer(acted[-1]) and _names_any(acted[-1][2], play.minors) \
            and not names_actor(acted[-1][2], cast, play):
        return "minor"
    act = next((a for a in play.acts if a.n == run.act), None)
    in_act = [ln for ln in acted if ln[1] > run.act_started_ms]
    if act is not None and act.high > 0 and len(in_act) >= act.high and newer(in_act[act.high - 1]):
        return "budget"  # once an act: the line that spent it is newer than his last call
    if sum(1 for ln in acted if newer(ln)) >= max(every_n, 1):
        return "every"
    last = max([ln[1] for ln in lines] + [last_call_ms])
    if now_ms - last >= silence_s * 1000:
        return "stalled" if quiet_calls >= GM_QUIET_MAX else "silence"
    return None


def ambient_draw(event_id: str, text: str, m: Member, react_p: float, purr_p: float,
                 from_owner: bool = False) -> str | None:
    """An ambient member's deterministic reaction to one message: "speak", "purr" or None. Every agent computes the
    same answer from the event id and the shared settings — so the owner's pending answers can include the cat's.
    Named, it always reacts: to the owner in words; to an agent with a purr by `purr_p`, else words (the owner,
    2026-10-13: the agents ask him so often that he talked all the time and hardly purred)."""
    purr = uniform(event_id, "purr:" + m.localpart) < purr_p
    if mentions(text, m.name_forms, m.user_id):
        return "speak" if from_owner or not purr else "purr"
    if uniform(event_id, "react:" + m.localpart) >= react_p:
        return None
    return "purr" if purr else "speak"


def owner_speakers(event_id: str, text: str, roster: Mapping[str, Member], k: int, react_p: float,
                   purr_p: float) -> list[str]:
    """Everyone who will *speak* to an owner message: R1's chosen plus the ambient members whose draw is a spoken
    reaction — the answers reserved in the wave while they are on their way."""
    out = owner_repliers(event_id, text, roster, k)
    out += [m.localpart for m in roster.values()
            if m.mode == "ambient" and ambient_draw(event_id, text, m, react_p, purr_p, True) == "speak"]
    return out


def _ambient(sender: str, text: str, event_id: str, wave: int, cfg: AgentConfig, me: Member, max_bot_turns: int,
             react_p: float, purr_p: float, delay: Callable[[], float]) -> ReplyDecision:
    """v4.2 — an ambient member (the cat): named by the owner, it answers in words; named by an agent, it always
    reacts (2026-10-11) — with a purr by `purr_p`, else in words under the wave limit (2026-10-13); otherwise it
    reacts on its own deterministic draw (`react_p`), and a reaction is a purr with `purr_p`. A purr is free and
    never limited; a spoken reaction to an agent obeys the wave limit."""
    from_owner = sender == cfg.owner
    draw = ambient_draw(event_id, text, me, react_p, purr_p, from_owner)
    if from_owner and mentions(text, me.name_forms, me.user_id):
        return ReplyDecision(True, 0.0, "owner-mentioned-me", purr=False)
    if draw is None:
        return ReplyDecision(False, reason="ambient-quiet")
    if not from_owner and is_purr(text):
        return ReplyDecision(False, reason="purr")  # never purrs at a purr; the owner's «мур» is a message
    purr = draw == "purr"
    if not purr and not from_owner and wave >= max_bot_turns:
        return ReplyDecision(False, reason="ambient-wave-limit")
    return ReplyDecision(True, delay(), "ambient-purr" if purr else "ambient-speak", purr=purr)


def pick_purr(event_id: str, localpart: str) -> str:
    return PURRS[int(uniform(event_id, "which:" + localpart) * len(PURRS))]


def is_pass(reply: str) -> bool:
    """Exactly PASS (whitespace/punctuation-tolerant) means: send nothing."""
    return bool(PASS_RE.match(reply.strip()))


def strip_pass(reply: str) -> str | None:
    """The reply without the PASS sentinel, or None when nothing of its own is left.

    The model sometimes writes its text and then PASS — on its own line or at the very end — and the literal word
    reached the room (2026-10-04 chat). A standalone PASS line and a trailing PASS are dropped; the rest is sent.
    """
    kept = [line for line in reply.strip().splitlines() if not PASS_RE.match(line.strip())]
    text = TRAILING_PASS_RE.sub("", "\n".join(kept).rstrip()).strip()
    return text if re.search(r"\w", text) else None
