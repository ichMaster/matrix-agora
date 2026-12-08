"""v10.1 (AGORA-293) — the DoD's test: a hand-written play of eight parts and a hand-written `running` run, its turns
driven through all eight actors' processes — Лілі's bridge included — from the first line to the play's cap, with
Claude, Hermes and Кіт beside them. nio, Gemini, the TTS and Lumi faked; a made-up play and made-up lines only (never
the canon). Claude's opening line stands in for v10.2's game master."""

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
    "## Епізодичні", "Клод: двірник", "",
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
    def __init__(self, tmp_path):
        self.clock, self.script, self.n = Clock(), [], 0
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
                agent = Agent(self._cfg(m, kind, "gemini", TYPES[kind]), llm=ScriptLLM(self.script), roster=ROSTER)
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
