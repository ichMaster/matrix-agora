"""v10.1 (AGORA-293) — the DoD's test: a hand-written play of eight parts and a hand-written `running` run, its turns
driven through all eight actors' processes — Лілі's bridge included — from the first line to the play's cap, with
Claude, Hermes and Кіт beside them. nio, Gemini, the TTS and Lumi faked; a made-up play and made-up lines only (never
the canon). Claude's opening line stands in for v10.2's game master.

v10.2 (AGORA-300) — the same theatre under the game master: the owner's «Завіса!» opens the play, Claude's process
writes its run and names the cast, his hidden lines move it, his triggers call him, «КІНЕЦЬ» ends it; a second run
stopped by «Стоп»; Agora answered by the members off the Stage meanwhile. And the private test play (`canon`)."""

import asyncio
import copy
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from nio import RoomMessage

from agents.agent import Agent
from agents.bridge import Bridge
from agents.config import AgentConfig
from agents.logic import GM_WHY
from agents.plays import CANON_PLAYS, check_play, load_run, own_name, parse_play
from agents.responder import Reply
from agents.roster import TYPES, load_roster
from tests.fake_lumi import BASE, EP, TOKEN, FakeLumi

ROOM, STAGE, OWNER = "!room", "!stage", "@ich:agora.lan"
T0 = 1_796_000_000_000
ACTOR_LINES = 3                     # PLAY_ACTOR_LINES for the test: the play's cap is 24
ROSTER = load_roster("agora")
ACTORS = ("ada", "bruno", "leon", "mia", "irma", "kira", "ustyna", "lili")
ROLES = {  # made-up characters, none of them a member's name form
    "ada": ("Ярина", "ярина, ярино"), "bruno": ("Мирон", "мирон, мироне"), "leon": ("Степан", "степан, степане"),
    "mia": ("Олеся", "олеся, олесю"), "irma": ("Дарина", "дарина, дарино"), "kira": ("Зоряна", "зоряна, зоряно"),
    "ustyna": ("Христя", "христя, христе"), "lili": ("Віра", "віра, віро"),
}
VOCATIVE = {lp: forms.split(", ")[1].capitalize() for lp, (_, forms) in ROLES.items()}
CARD = "сусідка з третього поверху"
PLAY = "\n".join([
    "# Октет у під'їзді", "Джерела: вигадане", "Місце: Львів, Личаків, грудень", "Статус: approved", "",
    "## Ядро", "Таємниця октету: годинник зупинили навмисно.", "",
    "## Персонажі", *(f"- {lp} → {name}, {CARD}; імена: {forms}" for lp, (name, forms) in ROLES.items()), "",
    "## Акти", "### 1. Зупинений годинник · 8–12", "Мета: годинник.", "### 2. Розгадка · 8–12", "Мета: розгадка.", "",
])
SECRETS = ("Октет у під'їзді", "Таємниця октету", "годинник зупинили", CARD, "Ярин", "Мирон", "Христ")


def ev(sender, body, ts, eid):
    return RoomMessage.parse_event({"event_id": eid, "sender": sender, "origin_server_ts": ts,
                                    "type": "m.room.message", "content": {"msgtype": "m.text", "body": body}})


class ScriptLLM:
    """Gemini faked: a Stage line is the next scripted one; every other call a fixed note."""
    def __init__(self, script):
        self.script, self.kinds = script, []

    async def generate(self, transcript, system_instruction, max_output_tokens=400, kind="reply"):
        self.kinds.append(kind)
        if kind == "stage":
            return self.script.pop(0)
        return "У виставі я грала свою роль до кінця." if kind == "play_summary" else "Нотатка."


class Clock:
    def __init__(self):
        self.ms = T0

    def __call__(self):
        return self.ms


class Theatre:
    """Every member's process over one shared `state/`, its lines fed to all of them, as the homeserver does."""
    def __init__(self, tmp_path, gm: bool = False):
        self.clock, self.script, self.n, self.bodies, self.gm_seen = Clock(), [], 0, {}, 0
        self.fake = FakeLumi()
        self.canon = tmp_path / "canon"
        self.canon.mkdir()
        (self.canon / "octet.md").write_text(PLAY, encoding="utf-8")
        self.members: dict[str, Agent] = {}
        for lp, m in ROSTER.items():
            if lp == "lili":
                cfg = self._cfg(m, "bridge", "lumi-http", frozenset())
                agent = Bridge(cfg, roster=ROSTER, transport=self.fake,
                               env={"LUMI_URL": BASE, "LUMI_ROOM_TOKEN": TOKEN})
                agent.healthy, agent.health_why = True, None
            else:
                kind = m.type if m.type in TYPES else "persona"
                caps = TYPES[kind] | ({"gm"} if gm and m.can("gm") else set())  # v10.2: Claude runs the play
                agent = Agent(self._cfg(m, kind, "gemini", frozenset(caps)), llm=ScriptLLM(self.script),
                              roster=ROSTER)
            agent.client = SimpleNamespace(room_send=AsyncMock(return_value=SimpleNamespace(event_id="$sent")),
                                           room_typing=AsyncMock(), join=AsyncMock(), room_leave=AsyncMock())
            agent.clock = self.clock
            agent.rng = lambda: 0.0
            agent.started = True
            agent.play_actor_lines = ACTOR_LINES
            agent.plays_canon = self.canon
            agent.stage_reply_later = self._held(agent)  # the schedule recorded: the test fires each turn itself
            self.members[lp] = agent
        self.plays = self.members["ada"].plays_dir
        self.plays.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _cfg(m, kind, engine, caps):
        return AgentConfig(name=m.name, user_id=m.user_id, canon="" if kind in ("assistant", "bridge") else "Канон.",
                           homeserver="http://hs", room_id=ROOM, owner=OWNER, password="pw", stage_room_id=STAGE,
                           type=kind, engine=engine, capabilities=caps)

    @staticmethod
    def _held(agent):
        async def later(play_id, delay_s):
            return None
        return later

    def run(self, status, ended_ms=None):
        (self.plays / "octet.run.json").write_text(json.dumps(
            {"play": "octet", "status": status, "started_ms": T0, "ended_ms": ended_ms}), encoding="utf-8")

    async def say(self, room_id, sender, body) -> str:
        self.n += 1
        self.clock.ms = T0 + self.n * 1000
        eid = f"$e{self.n}"
        self.bodies[eid] = body
        for agent in self.members.values():
            await agent.on_message(SimpleNamespace(room_id=room_id), ev(sender, body, self.clock.ms, eid))
        return eid

    def chosen(self, eid) -> list[str]:
        return [lp for lp, a in self.members.items() if a.stage.pending and a.stage.pending_trigger == eid]

    async def answer(self, lp, eid, text) -> str:
        """The chosen actor's turn, through its own reply path; its line fed back to everyone."""
        agent = self.members[lp]
        agent.stage.pending, agent.stage.pending_trigger = False, None
        if lp == "lili":
            self.fake.turn_bodies.append({**copy.deepcopy(EP["turn"]["response"]["body"]), "reply": text})
        else:
            self.script.append(text)
        assert await agent.stage_reply(eid, "octet") is True
        body = agent.client.room_send.await_args.kwargs["content"]["body"]
        assert agent.client.room_send.await_args.kwargs["room_id"] == STAGE
        return await self.say(STAGE, agent.cfg.user_id, body)

    def cancel(self):
        for agent in self.members.values():
            for task in list(agent._tasks):
                task.cancel()

    async def settle(self, lp: str = "claude"):
        agent = self.members[lp]
        while agent._tasks:
            await asyncio.gather(*list(agent._tasks), return_exceptions=True)

    async def gm_says(self, eid: str | None = None) -> str | None:
        """v10.2 — the game master's moves on their way are let finish; what he sent to the Stage is fed to everyone, as
        the homeserver does. The Stage's latest line then: his last, else `eid`."""
        await self.settle()
        claude = self.members["claude"]
        sent = [c.kwargs for c in claude.client.room_send.await_args_list if c.kwargs["room_id"] == STAGE]
        for kwargs in sent[self.gm_seen:]:
            eid = await self.say(STAGE, claude.cfg.user_id, kwargs["content"]["body"])
        self.gm_seen = len(sent)
        return eid

    def runs(self) -> dict:
        return {p.name: load_run(p) for p in sorted(self.plays.glob("*.run.json"))}


@pytest.fixture
def theatre(tmp_path):
    return Theatre(tmp_path)


def test_a_hand_written_play_runs_through_all_eight_actors_to_its_cap(theatre, caplog):
    caplog.set_level("DEBUG")

    async def go():
        t = theatre
        t.run("running")
        spoken: dict[str, int] = dict.fromkeys(ACTORS, 0)
        # the owner's start is the audience's: it chooses no actor
        await t.say(STAGE, OWNER, "Завіса!")
        assert t.chosen(f"$e{t.n}") == []
        eid = await t.say(STAGE, "@claude:agora.lan", f"Сходи скриплять. {VOCATIVE['ada']}, що там?")
        named, by_name, unnamed = "ada", 0, 0
        for step in range(100):
            got = t.chosen(eid)
            if not got:
                break
            assert len(got) == 1                                      # exactly one actor follows each line
            lp = got[0]
            if named is not None and spoken[named] < ACTOR_LINES:
                assert lp == named                                    # a named character's actor answers
                by_name += 1
            else:
                unnamed += 1
            spoken[lp] += 1
            nxt = ACTORS[(ACTORS.index(lp) + 1) % len(ACTORS)]
            named = nxt if step % 4 != 3 else None
            text = f"Репліка {step}: а ти, {VOCATIVE[nxt]}?" if named else f"Репліка {step}, тиша."
            eid = await t.answer(lp, eid, text)
            if step == 5:                                             # the audience mid-play: no actor answers
                assert t.chosen(await t.say(STAGE, OWNER, "Браво!")) == []
                eid = await t.say(STAGE, "@claude:agora.lan", f"Двірник кашлянув. {VOCATIVE['bruno']}?")
                named = "bruno"
            if step == 7:                                             # Agora meanwhile: the actors are on stage
                await t.say(ROOM, OWNER, "Клоде, ти тут?")
                assert not any(t.members[lp]._reply_pending for lp in ACTORS if lp != "lili")
                assert t.members["claude"]._reply_pending           # Agora goes on for the rest
                t.cancel()
                t.members["claude"]._reply_pending = False
        assert spoken == dict.fromkeys(ACTORS, ACTOR_LINES)             # every actor reached, each to its own cap
        assert by_name >= 12 and unnamed >= 4                          # both kinds of turn played
        assert t.chosen(eid) == []                                     # the play's cap: no actor speaks
        for lp in ("claude", "hermes", "kit"):                         # silent there, always
            assert not t.members[lp].stage.pending
            sent = [c.kwargs["room_id"] for c in t.members[lp].client.room_send.await_args_list]
            assert STAGE not in sent
        lili = t.members["lili"]
        assert len(lili.held) == 1                                     # Agora's line, held while she plays
        held_id = lili.held[0][0]["id"]
        assert [x["body"]["turn_id"] for x in t.fake.turns()] and all(
            x["body"]["channel"] == "agora" for x in t.fake.turns())
        # the end: each actor remembers the play once; Лілі's held Agora line is heard after it
        t.run("done", ended_ms=t.clock.ms)
        for lp in ACTORS:
            assert await t.members[lp].play_tick() == (0 if lp == "lili" else 1)
            assert await t.members[lp].play_tick() == 0
        for lp in ACTORS[:-1]:
            journal = next(t.plays.parent.glob(f"{lp}.days/*.talk.md")).read_text(encoding="utf-8")
            assert "грали радіовиставу «Октет у під'їзді», у мене була роль" in journal
            assert "У виставі я грала свою роль до кінця." in journal
            assert "play_summary" in t.members[lp].llm.kinds
        assert lili.release_held() == 1 and lili.held == []
        await lili.flush(force=True)
        heard = [line["id"] for o in t.fake.observes() for line in o["body"]["lines"]]
        assert heard[-1] == held_id and heard.index(held_id) > heard.index(eid)
        t.cancel()

    asyncio.run(go())
    for secret in (*SECRETS, "Репліка", "Сходи скриплять", EP["turn"]["response"]["body"]["reply"][:20]):
        assert secret not in caplog.text, secret


# --- v10.2 (AGORA-300): the play under the game master ---------------------------------------------------------------
CAST_LINE = "Дійові особи і виконавці: " + "; ".join(
    f"{ROLES[lp][0]} — {ROSTER[lp].name}" for lp in ACTORS) + "."
# v10.3.1 (the owner): his lines name no one — the next actor by rank answers each
OPENING = "Сходи скриплять, і світло блимає.\nАКТ 1"
BUDGET = "Десь унизу грюкнули двері, і годинник на сходах зупинився.\nАКТ 2\nМУТАЦІЯ: годинник завела сусідка"
END = "Годинник пішов, і всі розходяться по домівках.\nКІНЕЦЬ"
SAID = ("Сходи скриплять", "грюкнули двері", "двірник", "Годинник пішов", "годинник завела")


class GMScript:
    """His responder faked (Opus on Max): a reply by why he is called; the reasons kept, in order."""
    blocked = None

    def __init__(self, replies: dict[str, list[str]]):
        self.replies, self.reasons = replies, []

    def muted(self) -> bool:
        return False

    async def respond(self, turn):
        assert turn.kind == "gm"
        reason = next(r for r, why in GM_WHY.items() if turn.instruction.endswith(why))
        self.reasons.append(reason)
        left = self.replies.get(reason, [])
        return Reply(left.pop(0) if len(left) > 1 else left[0]) if left else None


@pytest.fixture
def staged(tmp_path):
    t = Theatre(tmp_path, gm=True)
    gm = t.members["claude"]
    gm.gm_every_n, gm.gm_silence_s = 4, 15
    gm.responder = GMScript({"opening": [OPENING], "budget": [BUDGET, "PASS"],
                             "every": ["PASS"], "named": ["PASS"], "cap": [END]})
    return t


def test_a_play_runs_under_the_game_master_from_the_curtain_to_its_end(staged, caplog):
    caplog.set_level("DEBUG")

    async def go():
        t, gm = staged, staged.members["claude"]
        # «Завіса!»: his process writes the run, then the cast line goes out — it chooses no actor
        await t.say(STAGE, OWNER, "Завіса!")
        start = t.clock.ms
        eid = await t.gm_says()
        assert t.bodies[eid] == CAST_LINE and t.chosen(eid) == []
        (name, run), = t.runs().items()
        assert (name, run.status, run.act) == (f"octet-{start}.run.json", "running", 1)
        assert all(a.play_now()[0].key == f"octet@{start}" for a in t.members.values())
        # the watcher's second: his opening, its «АКТ 1» hidden
        assert await gm.gm_tick() == "opening"
        eid = await t.gm_says(eid)
        assert t.bodies[eid] == OPENING.split("\n")[0]
        spoken: dict[str, int] = dict.fromkeys(ACTORS, 0)
        by_name = 0
        for step in range(80):
            got = t.chosen(eid)
            if not got:
                break
            assert len(got) == 1                                      # exactly one actor follows each line
            lp = got[0]
            named = next((x for x in ACTORS if VOCATIVE[x] in t.bodies[eid]), None)
            if named is not None and spoken[named] < ACTOR_LINES:
                assert lp == named                                    # by the character's name
                by_name += 1
            spoken[lp] += 1
            nxt = ACTORS[(ACTORS.index(lp) + 1) % len(ACTORS)]
            text = f"Репліка {step}: десь кашляє двірник." if step == 2 else f"Репліка {step}: а ти, {VOCATIVE[nxt]}?"
            eid = await t.answer(lp, eid, text)
            if step == 2:
                assert len(t.chosen(eid)) == 1                        # v10.3.1: no minor character — the next actor
            eid = await t.gm_says(eid)
            if step == 5:                                             # the audience names him on the Stage: PASS
                assert t.chosen(await t.say(STAGE, OWNER, "Клоде, що там далі?")) == []
                assert await t.gm_says(eid) == eid
            if step == 7:                                             # Agora meanwhile: answered off the Stage
                await t.say(ROOM, OWNER, "Як минає ваш вечір?")
                assert gm._reply_pending
                assert not any(t.members[x]._reply_pending for x in ACTORS if x != "lili")
                t.cancel()
                gm._reply_pending = False
                await t.settle()
        assert spoken == dict.fromkeys(ACTORS, ACTOR_LINES)             # every actor reached, each to its own cap
        assert by_name >= 12
        reasons = gm.responder.reasons
        assert reasons[0] == "opening" and reasons[-1] == "cap"
        assert {"named", "every", "budget"} <= set(reasons) and reasons.count("budget") == 1
        assert "minor" not in reasons
        assert t.bodies[eid] == END.split("\n")[0]                     # his resolution, the play's last line
        run = t.runs()[f"octet-{start}.run.json"]
        assert (run.status, run.act, run.lines) == ("done", 2, 24)
        (act2_ms, mutation), = run.mutations
        assert run.acts == ((1, start), (2, act2_ms)) and mutation == "годинник завела сусідка"
        sent = [c.kwargs["content"]["body"] for c in gm.client.room_send.await_args_list
                if c.kwargs["room_id"] == STAGE]
        assert not any(w in b for b in sent for w in ("АКТ", "МУТАЦІЯ", "КІНЕЦЬ"))  # his hidden lines never sent
        for lp in ("hermes", "kit"):                                   # silent there, always
            assert STAGE not in [c.kwargs["room_id"] for c in t.members[lp].client.room_send.await_args_list]
        assert all(a.play_now() is None for a in t.members.values())
        # each actor remembers the play once
        for lp in ACTORS:
            assert await t.members[lp].play_tick() == (0 if lp == "lili" else 1)
            assert await t.members[lp].play_tick() == 0
        assert await gm.gm_tick() is None
        # a second run: its own file, stopped by the owner's «Стоп»
        await t.say(STAGE, OWNER, "Завіса!")
        second = t.clock.ms
        eid = await t.gm_says()
        assert t.bodies[eid] == CAST_LINE
        await t.say(STAGE, OWNER, "Стоп")
        runs = t.runs()
        assert (runs[f"octet-{second}.run.json"].status, runs[f"octet-{start}.run.json"].status) == ("stopped", "done")
        assert all(a.play_now() is None for a in t.members.values())
        t.cancel()

    asyncio.run(go())
    for secret in (*SECRETS, *SAID, "Репліка", "Дійові особи", EP["turn"]["response"]["body"]["reply"][:20]):
        assert secret not in caplog.text, secret
    for done in ("play: started octet", "play: act 2", "play: mutation", "play: done (24 lines)",
                 "play: stopped octet (0 lines)"):
        assert done in caplog.text, done


@pytest.mark.canon
def test_the_plays_in_the_private_canon_parse_and_fit():
    """The test play for the owner's live check (AGORA-300), and any play beside it: approved, parsed, no problem at
    `PLAY_ACTOR_LINES`' default, every actor a member who plays on the Stage, (v10.3.1) every character with its
    actor's own name. Only ids and localparts in a failure."""
    files = sorted(CANON_PLAYS.glob("*.md"))
    plays = [parse_play(p.read_text(encoding="utf-8"), p.stem) for p in files]
    assert any(play.status == "approved" for play in plays)
    for play in plays:
        assert check_play(play, 120) == [], play.id
        unfit = [lp for lp in play.actors if lp not in ROSTER or ROSTER[lp].type in ("creature", "herald")
                 or ROSTER[lp].can("gm")]
        assert unfit == [], play.id
        # v10.3.1 (the owner, 2026-12-09: «Не треба нових імен»): every character carries its actor's own name
        names = {lp: ROSTER[lp].name for lp in play.actors}
        assert [r.localpart for r in play.cast if not own_name(r, names)] == [], play.id
