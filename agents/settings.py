"""v4.7 — the agents' tunable settings (the owner, 2026-10-11: «винести всі налаштування агентів на панель»), under
their service (the owner: the agents will join more than the Matrix room — a portal with a diary, a gallery, news).

`SCHEMA` is the single list of what the panel may tune: every non-secret setting an agent reads from its
environment, with its kind, bounds, code default, unit, a one-line description, a group, the members it concerns
(`scope`), and its `service`:
- a **service** setting belongs to a simulation kind (`matrix-chat`: the turns, the cat in the room, the personas'
  moves, Claude's news, the chat sessions) — its value is per simulation, shared by that simulation's agents;
- an **agent** setting (`service` None) is the agent's own whatever the service — memory, plans, where it lives,
  its model — its value is per agent.

The panel's overrides live in `state/settings.json` (written only by the panel):
`{"services": {<simulation id>: {name: value}}, "agents": {<agent>: {name: value}}}`. At its start an agent applies
its simulation's service overrides, then its own — code default < env < panel — and writes what it runs with to
`state/<name>.settings.json`. Secrets, the room and owner ids, `TIMEZONE` and paths are never here (a test pins it).
Pure but for the small file helpers.
"""

from __future__ import annotations

import json
import logging
import math
import os
import re
from collections.abc import Mapping, MutableMapping
from dataclasses import dataclass, field
from pathlib import Path

from agents.nudge import parse_hours
from agents.roster import Member

log = logging.getLogger("agent.settings")

OVERRIDES_FILE = "settings.json"
HOURS_RE = re.compile(r"^([01]?\d|2[0-3])-([01]?\d|2[0-4])$")
VOICE_ID_RE = re.compile(r"^[A-Za-z0-9]{10,40}$")  # an ElevenLabs voice id — the panel and the voice share it (#6)
ID_RE = re.compile(rf"^(?:{VOICE_ID_RE.pattern[1:-1]})?$")  # the `id` kind: such an id, or empty (none)
CHAT = "matrix-chat"  # the simulation kind of Agora (simulations.toml)


@dataclass(frozen=True)
class Setting:
    name: str
    kind: str                  # int | float | hours | choice | text | id (v5.1: letters and digits, empty = none) |
                               # weights (v5.11: the events' `kind:weight,…`)
    default: str               # the code default, as the environment would hold it
    group: str                 # a group within its scope (see GROUPS)
    scope: str                 # the members it concerns: shared | type:<t> | cap:<c> | engine:<e> | client:<e>
                               # (v7.1: an agent on that engine's client — every one but Claude himself)
    service: str | None        # the simulation kind it belongs to, or None: the agent's own
    description: str
    unit: str = ""
    low: float | None = None
    high: float | None = None
    choices: tuple[str, ...] = field(default_factory=tuple)


def _s(name, kind, default, group, scope, service, description, unit="", low=None, high=None, choices=()):
    return Setting(name, kind, default, group, scope, service, description, unit, low, high, tuple(choices))


SCHEMA: tuple[Setting, ...] = (
    # ── the Matrix chat (Agora): its settings belong to the simulation ──
    # room & turns — every agent computes the turns from the same values (shared: a change restarts them all)
    _s("HISTORY_N", "int", "40", "turns", "shared", CHAT, "Скільки останніх повідомлень бачить агент", "msgs", 5, 300),
    _s("REPLY_MAX_TOKENS", "int", "200", "turns", "shared", CHAT, "Межа токенів на одну репліку (Gemini)", "tokens", 50, 2000),
    _s("MAX_BOT_TURNS", "int", "3", "turns", "shared", CHAT, "Скільки реплік агентів за вікно хвилі", "turns", 1, 30),
    _s("BOT_WINDOW_S", "int", "600", "turns", "shared", CHAT, "Вікно хвилі", "s", 30, 3600),
    _s("BOT_REPLY_P", "float", "0.5", "turns", "shared", CHAT, "Імовірність відповіді агента агентові без звертання", "", 0, 1),
    _s("OWNER_REPLIERS", "int", "2", "turns", "shared", CHAT, "Скільки агентів відповідає на повідомлення власника", "", 1, 5),
    _s("FALLBACK_S", "int", "30", "turns", "shared", CHAT, "Коли інший агент відповідає за мовчазного обраного", "s", 5, 600),
    _s("REPLY_DELAY_S", "float", "4", "turns", "shared", CHAT, "Найбільша пауза перед реплікою", "s", 1, 60),
    _s("CAT_REACT_P", "float", "0.3", "turns", "shared", CHAT, "Як часто Кіт реагує без звертання", "", 0, 1),
    _s("CAT_PURR_P", "float", "0.8", "turns", "shared", CHAT, "Яка частка реакцій Кота — муркотіння", "", 0, 1),
    # v10.1 — the Stage: each actor's cap of lines in a play (the play's: that × its actors), an actor's roll there
    _s("PLAY_ACTOR_LINES", "int", "120", "turns", "shared", CHAT, "Скільки реплік у кожного актора у виставі", "lines",
       1, 500),
    _s("PLAY_REPLY_P", "float", "0.8", "turns", "shared", CHAT, "Імовірність репліки актора на Сцені без звертання", "",
       0, 1),
    # the personas' moves in the talk
    _s("PERSONA_ASK_P", "float", "0.25", "moves", "type:persona", CHAT, "Хід «запитати когось на ім'я»", "", 0, 1),
    _s("PERSONA_DISAGREE_P", "float", "0.15", "moves", "type:persona", CHAT, "Хід «заперечити»", "", 0, 1),
    _s("PERSONA_PLAN_P", "float", "0.1", "moves", "type:persona", CHAT, "Хід «згадати план»", "", 0, 1),
    _s("PERSONA_STORY_P", "float", "0.1", "moves", "type:persona", CHAT, "Хід «історія з життя»", "", 0, 1),
    _s("PERSONA_THOUGHT_P", "float", "0.1", "moves", "cap:thoughts", None, "Хід «згадати прочитане чи подумане»", "",
       0, 1),  # v5.12: hers only — a person without `thoughts` falls back to a plain answer
    # the cat in the room
    _s("CAT_MAX_WORDS", "int", "12", "cat", "type:creature", CHAT, "Межа слів репліки Кота", "words", 3, 60),
    _s("CAT_MEMORY_P", "float", "0.25", "cat", "cap:pastlife", CHAT, "Як часто Кіт згадує минуле життя", "", 0, 1),
    _s("CAT_NUDGE_IDLE_S", "int", "1200", "cat", "cap:nudge", CHAT, "Тиша, після якої Кіт починає сам", "s", 300, 86400),
    _s("CAT_NUDGES_PER_DAY", "int", "6", "cat", "cap:nudge", CHAT, "Найбільше ініціатив Кота на день", "", 0, 1000),
    _s("CAT_NUDGE_HOURS", "hours", "09-22", "cat", "cap:nudge", CHAT, "Години, коли Кіт починає сам (HH-HH)"),
    # Claude in the room
    _s("CLAUDE_HISTORY_N", "int", "150", "claude", "type:assistant", CHAT, "Вікно філософа", "msgs", 20, 500),
    _s("CLAUDE_NEWS_EVERY_S", "int", "3600", "claude", "cap:news", CHAT, "Як часто Клод приносить новину", "s", 600, 86400),
    _s("CLAUDE_NEWS_IDLE_S", "int", "300", "claude", "cap:news", CHAT, "Тиша перед новиною", "s", 0, 86400),
    _s("CLAUDE_NEWS_PER_DAY", "int", "24", "claude", "cap:news", CHAT, "Найбільше новин на день", "", 0, 200),
    _s("CLAUDE_NEWS_HOURS", "hours", "09-01", "claude", "cap:news", CHAT, "Години новин (HH-HH)"),
    # v10.2 — the game master on the Stage: read only by the member with `gm` (Claude)
    _s("PLAY_GM_SILENCE_S", "int", "15", "claude", "cap:gm", CHAT, "Тиша на Сцені, після якої Клод веде виставу далі",
       "s", 3, 300),
    _s("PLAY_GM_EVERY_N", "int", "4", "claude", "cap:gm", CHAT, "Скільки реплік акторів поспіль до слова Клода у виставі",
       "lines", 1, 20),
    # Hermes, the herald (v5.1): his digests of the room — read only by the member with `digest`
    _s("HERMES_DIGEST_EVERY_S", "int", "14400", "hermes", "cap:digest", CHAT, "Як часто Гермес приносить підсумок",
       "s", 3600, 86400),
    _s("HERMES_DIGEST_MIN_MESSAGES", "int", "5", "hermes", "cap:digest", CHAT,
       "Найменше нових повідомлень для підсумку", "msgs", 1, 500),
    _s("HERMES_DIGEST_MAX_CHARS", "int", "1500", "hermes", "cap:digest", CHAT, "Найдовший підсумок (~1000 знаків — хвилина)",
       "chars", 300, 3000),
    _s("HERMES_DIGEST_HOURS", "hours", "09-23", "hermes", "cap:digest", CHAT, "Години підсумків за розкладом (HH-HH)"),
    _s("HERMES_TTS_MONTHLY_CHARS", "int", "150000", "hermes", "cap:digest", CHAT,
       "Межа озвучених знаків на місяць (0 — лише текст)", "chars", 0, 1_000_000),
    _s("HERMES_VOICE_ID", "id", "", "hermes", "cap:digest", CHAT, "Голос Гермеса (ElevenLabs voice id; порожньо — текст)"),
    # v8.3 — Лілі opens a line herself when Lumi offers one: the room's rules for it — read only by the member with
    # `initiative` (the bridge); Lumi's own fences are its own
    _s("LILI_INITIATIVE_IDLE_S", "int", "1800", "lili", "cap:initiative", CHAT,
       "Тиша, після якої Лілі може почати сама (не менше вікна хвилі)", "s", 600, 86400),
    _s("LILI_INITIATIVE_HOURS", "hours", "09-23", "lili", "cap:initiative", CHAT, "Години, коли Лілі починає сама (HH-HH)"),
    _s("LILI_INITIATIVE_PER_DAY", "int", "4", "lili", "cap:initiative", CHAT,
       "Найбільше її власних реплік на день (0 — вимкнено)", "", 0, 48),
    # v5.3 — the speakers' voices: one budget for all of them (Hermes keeps his own); v5.5: 200,000 (the owner)
    _s("VOICE_MONTHLY_CHARS", "int", "200000", "voice", "cap:voice", CHAT,
       "Межа озвучених знаків агентів на місяць (0 — лише текст)", "chars", 0, 1_000_000),
    # the chat's sessions
    _s("SESSION_IDLE_S", "int", "900", "session", "cap:summary", CHAT, "Тиша, після якої сесія закінчується", "s", 60, 86400),
    _s("SESSION_MAX_MESSAGES", "int", "200", "session", "cap:summary", CHAT, "Найбільша сесія", "msgs", 20, 2000),
    _s("SUMMARY_MAX_WORDS", "int", "200", "session", "cap:summary", CHAT, "Межа слів підсумку сесії", "words", 50, 1000),
    # ── the agent's own, whatever the service ──
    _s("MEMORY_DAYS", "int", "7", "memory", "cap:chronicle", None, "Скільки днів спогадів у промпті", "days", 1, 60),
    _s("MEMORY_WEEKS", "int", "4", "memory", "cap:chronicle", None, "Скільки тижневих підсумків", "weeks", 0, 26),
    _s("MEMORY_MONTHS", "int", "6", "memory", "cap:chronicle", None, "Скільки місячних підсумків", "months", 0, 24),
    _s("PLAN_MAX_WORDS", "int", "120", "plans", "cap:plans", None, "Межа слів плану", "words", 30, 600),
    _s("PLAN_MUTATION_RATE", "float", "0.3", "plans", "cap:plans", None, "Частка пунктів плану, що зміняться", "", 0, 1),
    _s("LOCATION", "text", "Львів, Україна", "life", "cap:world", None, "Де живе"),
    # v5.3 — its own voice (the base is the agent's <NAME>_VOICE_ID) and how often it speaks in it
    _s("VOICE_ID", "id", "", "voice", "cap:voice", None, "Голос (ElevenLabs voice id; порожньо — текст)"),
    # 7.6 (the owner, 2026-11-15: «зроби перемикач на панелі для відключання голосу»): her voice messages on or off — a
    # live switch, so the voice id stays and nobody restarts
    _s("VOICE_REPLY_P", "float", "1.0", "voice", "cap:voice", None,
       "Частка реплік голосом (на голос Ich — завжди)", "", 0, 1),
    # v5.9 — a speaker's own ElevenLabs model and voice settings (Кіра: eleven_v4_turbo, 0.3 — the owner's ear)
    _s("ELEVENLABS_MODEL", "choice", "eleven_turbo_v2_5", "voice", "cap:voice", None, "Модель голосу (ElevenLabs)",
       choices=("eleven_turbo_v2_5", "eleven_flash_v2_5", "eleven_multilingual_v2", "eleven_v3", "eleven_v4_turbo",
                "eleven_v4")),
    _s("VOICE_STABILITY", "float", "0.5", "voice", "cap:voice", None, "Стабільність голосу (менше — живіше)", "", 0, 1),
    _s("VOICE_SPEED", "float", "1.0", "voice", "cap:voice", None, "Швидкість голосу", "", 0.7, 1.2),
    # v5.6 — the private chat with the owner: writing first after a long silence
    _s("PRIVATE_IDLE_S", "int", "21600", "private", "cap:private", None,
       "Тиша в особистому чаті, після якої пише першою", "s", 1800, 604800),
    # v5.25 (the owner, 2026-11-04: «зроби щоб Кіра сама писала кожну годину»): up to 24, an hour each
    _s("PRIVATE_NUDGES_PER_DAY", "int", "2", "private", "cap:private", None,
       "Скільки разів на день може написати першою", "", 0, 24),
    _s("PRIVATE_HOURS", "hours", "10-22", "private", "cap:private", None, "Години, коли може написати першою (HH-HH)"),
    # v5.27 (the owner, 2026-11-07: «змісти її години коли вона може писати мені» → «коли не спите обоє»): her own
    # waking hours, in her clock — she writes first only when his PRIVATE_HOURS (his clock) and these both hold; on a
    # night at the telescope she is awake by the second
    _s("AWAKE_HOURS", "hours", "00-24", "private", "cap:private", None,
       "Коли вона не спить, за її часом (HH-HH; 00-24 — завжди)"),
    _s("AWAKE_NIGHT_HOURS", "hours", "14-07", "private", "cap:private", None,
       "Коли вона не спить у ніч на телескопі, за її часом (HH-HH)"),
    # v5.8.2 (the owner, 2026-10-25): where she writes first — `last`: the door he used last; or always one door
    _s("PRIVATE_FIRST_DOOR", "choice", "last", "private", "cap:private", None,
       "Куди пише першою (last — туди, де він писав останнім)", choices=("last", "telegram", "matrix")),
    # v5.8 — the archive (`recall`): how many recalled lines enter a prompt, and Agora's lines of today in the private
    # chat
    _s("RECALL_N", "int", "6", "memory", "cap:recall", None, "Скільки рядків пригадує перед відповіддю", "lines", 0, 20),
    # v7.6 (AGORA-262): in `lumi` mode on Gemini her own recall — lines a call gives, calls an answer (0: none), and
    # the recall before an answer smaller
    _s("RECALL_TOOL_N", "int", "5", "memory", "cap:recall", None, "Скільки рядків дає її власне пригадування (lumi)",
       "lines", 1, 20),
    _s("RECALL_TOOL_ROUNDS", "int", "3", "memory", "cap:recall", None,
       "Скільки разів за відповідь може пригадати сама (lumi; 0 — ні)", "calls", 0, 5),
    _s("LUMI_RECALL_N", "int", "4", "memory", "cap:recall", None, "Скільки рядків пригадує перед відповіддю (lumi)",
       "lines", 0, 20),
    # v5.8 — facts about the owner (`facts`): the store's size, how many reach her private prompt, a fact's length
    _s("FACTS_MAX", "int", "100", "memory", "cap:facts", None, "Скільки фактів про Ich зберігає", "facts", 10, 500),
    _s("FACTS_IN_PROMPT", "int", "25", "memory", "cap:facts", None, "Скільки фактів бачить в особистому чаті", "facts",
       0, 100),
    _s("FACT_MAX_CHARS", "int", "240", "memory", "cap:facts", None, "Найдовший факт", "chars", 80, 600),
    # 2026-11-02 (the owner, «відключи всю історію»): how much of the private chat Gemini sees; 1 — his new lines only
    _s("PRIVATE_HISTORY_N", "int", "0", "private", "cap:private", None,
       "Скільки останніх рядків особистого чату бачить Gemini (0 — як HISTORY_N; 1 — лише нові від Ich)", "lines", 0, 300),
    # v5.23 (the owner): Gemini's private window by time, and the fewest lines it holds whatever their time
    _s("PRIVATE_HISTORY_HOURS", "int", "24", "private", "cap:private", None,
       "Скільки годин особистого чату Gemini бачить дослівно (0 — за рядками)", "hours", 0, 168),
    _s("PRIVATE_HISTORY_MIN", "int", "20", "private", "cap:private", None,
       "Найменше останніх рядків, які він бачить, хоч би якими давніми", "lines", 0, 300),
    # v7.5 (AGORA-256): the window's start moves in steps, so a cache reads its start; her answers' start and the
    # first lines of her history in Gemini's explicit context cache (as Lumi), made on the second answer within its life
    # v7.5 (the owner, 2026-11-14: «скороти всім агентам окрім Кіри і Устини вікно до 3х годин»): the room's lines a
    # reply sees, by the hour — each agent's own (set for the room, left 0 for the companions)
    _s("AGORA_HISTORY_HOURS", "int", "0", "memory", "speaker", None,
       "Скільки годин Агори бачить відповідь (0 — усе вікно HISTORY_N)", "h", 0, 72),
    _s("AGORA_HISTORY_MIN", "int", "10", "memory", "speaker", None,
       "Найменше останніх рядків Агори, хоч би якими давніми", "lines", 0, 300),
    _s("PRIVATE_HISTORY_STEP_H", "int", "2", "private", "cap:private", None,
       "Крок, яким зсувається початок вікна розмови (0 — щохвилини, як раніше)", "h", 0, 12),
    # v7.6 (AGORA-260): her `lumi` memory — the live window's lines, the batch folded at once into her day's digest,
    # the digest's model (empty: GEMINI_MODEL) and length
    _s("LIVE_WINDOW_N", "int", "40", "private", "cap:private", None,
       "Скільки рядків розмови бачить дослівно в режимі lumi (до N + пачка)", "lines", 10, 200),
    _s("LIVE_WINDOW_BATCH", "int", "20", "private", "cap:private", None,
       "Скільки найстаріших рядків за раз іде в підсумок дня (lumi)", "lines", 5, 100),
    _s("TALK_DIGEST_MODEL", "choice", "", "private", "cap:private", None,
       "Модель підсумку дня (порожньо — GEMINI_MODEL)", choices=("", "gemini-2.5-flash", "gemini-2.5-flash-lite")),
    _s("DIGEST_WORDS", "int", "120", "private", "cap:private", None, "Слів у підсумку дня (lumi)", "words", 40, 400),
    _s("GEMINI_CACHE", "choice", "on", "model", "cap:private", None,
       "Кеш Gemini для її відповідей (початок промпту й історії)", choices=("on", "off")),
    _s("GEMINI_CACHE_TTL_S", "int", "600", "model", "cap:private", None,
       "Скільки живе кеш без її відповідей", "s", 60, 3600),
    _s("GEMINI_CACHE_REBUILD_LINES", "int", "40", "model", "cap:private", None,
       "Нових рядків історії, після яких кеш робиться заново", "lines", 5, 300),
    _s("PRIVATE_AGORA_N", "int", "20", "private", "cap:recall", None,
       "Скільки сьогоднішніх рядків Агори бачить в особистому чаті", "lines", 0, 60),
    # v5.25 (the owner, 2026-11-04: «додай параметрт на панел щоб визначати зі скільком останіх меседжів брати теми, я
    # пропоную 20») — her topics: Flash lists what their last messages are about, she picks which to go on with
    _s("TOPICS_LINES", "int", "20", "private", "cap:private", None,
       "Зі скількох останніх повідомлень особистого чату брати теми розмови (0 — без тем)", "lines", 0, 100),
    # v5.11 — events of her life (`events`): the hourly roll, the kinds' weights, her waking hours
    _s("EVENT_P", "float", "0.12", "life", "cap:events", None, "Ймовірність події щогодини", "", 0, 1),
    _s("EVENT_WEIGHTS", "weights", "everyday:6,joyful:2,inspiring:2,heavy:1", "life", "cap:events", None,
       "Ваги подій (everyday, joyful, inspiring, heavy)"),
    _s("EVENT_HOURS", "hours", "08-23", "life", "cap:events", None, "Години, коли з нею стаються події (HH-HH)"),
    _s("CITY_NEWS_P", "float", "0.01", "life", "cap:events", None,
       "Ймовірність, що новина Львова торкнеться її життя (про Львів — уп'ятеро)", "", 0, 1),
    _s("CITY_NEWS_MAX", "int", "2", "life", "cap:events", None, "Скільки новин на день може торкнутися її життя",
       "", 0, 5),
    # v5.12 — she reads the news and thinks (`thoughts`): the reading's period, hours, picks and the Guardian's sections;
    # the reflection's period; how many of today's thoughts her prompts carry
    _s("READING_EVERY_S", "int", "10800", "life", "cap:thoughts", None, "Як часто читає новини", "s", 1800, 86400),
    _s("READING_HOURS", "hours", "08-01", "life", "cap:thoughts", None, "Години, коли читає новини (HH-HH)"),
    _s("READING_PICKS", "int", "2", "life", "cap:thoughts", None, "Скільки новин найбільше прочитає за раз", "", 0, 5),
    _s("READING_SECTIONS", "text", "science,world,environment,technology,culture", "life", "cap:thoughts", None,
       "Розділи The Guardian, які гортає (через кому)"),
    _s("REFLECT_EVERY_S", "int", "3600", "life", "cap:thoughts", None, "Як часто думає про свої розмови", "s", 600,
       86400),
    _s("THOUGHTS_IN_PROMPT", "int", "3", "life", "cap:thoughts", None, "Скільки сьогоднішніх думок бачить у розмові",
       "", 0, 10),
    # v5.20 — her layered memory of the private chat (`talk`): the hours' and the blocks' bands, a summary's words
    # v5.23 (the owner): 3 days by the hour, then a day each up to 7 days, nothing older (her recall brings it back)
    _s("TALK_HOUR_DAYS", "int", "3", "memory", "cap:talk", None, "Скільки днів розмови пам'ятає погодинно", "days", 1, 7),
    _s("TALK_DAY_DAYS", "int", "7", "memory", "cap:talk", None, "До скількох днів пам'ятає по днях (давніше — лише пошук)",
       "days", 3, 30),
    _s("TALK_WORDS_HOUR", "int", "60", "memory", "cap:talk", None, "Слів на підсумок години", "words", 20, 400),
    _s("TALK_WORDS_DAY", "int", "150", "memory", "cap:talk", None, "Слів на підсумок дня", "words", 20, 400),
    # v7.6 (AGORA-261): her talk in short in `lumi` mode — a line a day for so many days, a line a week for so many
    # weeks before them, a line's words (her day memories in one line the same)
    _s("GIST_DAYS", "int", "7", "memory", "cap:talk", None, "Скільки днів по рядку (lumi)", "days", 1, 14),
    _s("GIST_WEEKS", "int", "4", "memory", "cap:talk", None, "Скільки тижнів по рядку перед ними (lumi)", "weeks", 0, 12),
    _s("GIST_WORDS", "int", "30", "memory", "cap:talk", None, "Слів у рядку дня чи тижня (lumi)", "words", 10, 80),
    _s("TALK_PROMPT_WORDS", "int", "4000", "memory", "cap:talk", None, "Слів підсумків розмови в її запиті (0 — без них)",
       "words", 0, 8000),
    # v5.14 — the backup for her private chat (`fallback`): GLM-4.6 on NovelAI when Gemini blocks or refuses; empty
    # model: off. The window after a block, the backup's prompt budget and its history length (v5.21: the day cap went;
    # the judge (v5.15) and the probe (v5.16) went with their settings)
    # v5.22 (the owner, 2026-11-02: «зроби нормальний перемикач коли роутінг включений а коли ні») — whether a block
    # sends her private answer to the backup; a live switch (`LIVE`): it works at once, nobody restarts
    _s("FALLBACK_ROUTE", "choice", "on", "switches", "cap:fallback", None,
       "Коли Gemini блокує, відповідає резервна модель", choices=("on", "off")),
    # v7.4 (the owner, 2026-11-11: «щоб Кіру можна було перемикати між 4ма моделями … всі моделі мають мати
    # включений thinking», then a fifth, «codex-gpt-6.1sol», and «те саме … для Устини») — the model of her answers
    # (the private chat, writing first, Agora); her background stays on Gemini. A live switch: her next answer takes it
    _s("ANSWER_MODEL", "choice", "api-gemini-3.1pro", "switches", "cap:private", None,
       "Модель її відповідей (усі думають)", choices=("api-gemini-3.1pro", "api-gpt-6.1sol", "api-sonnet",
                                                       "claudemax-opus", "codex-gpt-6.1sol")),
    # v7.6 (AGORA-260, the owner, 2026-11-12: «також в Люмі меньше підсумків розмов в промпті…»): her memory in the
    # prompt as today (`layered`) or as Lumi's (`lumi`: a short live window, her day's running digest) — a live switch
    # 7.6 (the owner, 2026-11-15: «зробити щоб Кіра і Устина відповідали в Агорі на 2.5 флеш»): her Agora replies on a
    # Gemini model of their own, whatever `ANSWER_MODEL` (empty: as her answers to him)
    _s("AGORA_REPLY_MODEL", "choice", "", "model", "cap:private", None,
       "Модель її відповідей в Агорі (порожньо — та сама, що з Ich)", choices=("", "gemini-2.5-flash",
                                                                           "gemini-2.5-flash-lite")),
    # 9.2.3 (C2 of docs/companions-cost-2026-12.md; the owner, 2026-12-07: «виконай з документу всі рекомендації»):
    # the lines she writes first on a Gemini model of their own, whatever `ANSWER_MODEL` (empty: as her answers) — a
    # live switch: her next line written first takes it
    _s("PRIVATE_NUDGE_MODEL", "choice", "", "switches", "cap:private", None,
       "Модель повідомлень, які вона пише першою (порожньо — та сама, що її відповіді)",
       choices=("", "gemini-3-flash-preview")),
    _s("VOICE_MESSAGES", "choice", "on", "switches", "cap:voice", None,
       "Голосові повідомлення (off — усе текстом)", choices=("on", "off")),
    _s("MEMORY_MODE", "choice", "layered", "switches", "cap:private", None,
       "Її пам'ять у промпті (lumi — коротке вікно і підсумок дня)", choices=("layered", "lumi")),
    _s("FALLBACK_MODEL", "choice", "", "fallback", "cap:fallback", None, "Резервна модель (порожньо — немає)",
       choices=("", "glm-4-6")),
    _s("FALLBACK_WINDOW_S", "int", "300", "fallback", "cap:fallback", None, "Скільки після блоку відповідає резерв",
       "s", 60, 3600),
    # v5.21 (the owner, 2026-11-02): more than this many blocks in the last 60 minutes — the backup for the next hour
    _s("FALLBACK_HOUR_MAX", "int", "10", "fallback", "cap:fallback", None,
       "Скільки блоків за годину, після чого резерв на годину", "", 1, 50),
    _s("FALLBACK_LOCK_S", "int", "3600", "fallback", "cap:fallback", None, "Скільки резерв після частих блоків",
       "s", 300, 14400),
    _s("FALLBACK_CONTEXT", "int", "32000", "fallback", "cap:fallback", None, "Бюджет промпту резерву", "tokens", 4000,
       36000),
    _s("FALLBACK_HISTORY_N", "int", "300", "fallback", "cap:fallback", None, "Скільки рядків історії бачить резерв",
       "", 10, 300),
    # v5.26 (the owner, 2026-11-04: «так в бакап мережі вона буде памятати лише 12 останіх годин»)
    _s("FALLBACK_HISTORY_HOURS", "int", "0", "fallback", "cap:fallback", None,
       "Скільки годин розмови пам'ятає резерв (0 — уся її пам'ять)", "hours", 0, 168),
    # v5.17 — her photos in Telegram (`photos`): Google's image model, the size, and a day's cap that only guards
    # against a fault (the owner: as many as she wants)
    _s("PHOTO_MODEL", "choice", "gemini-nano-banana-2.1", "private", "cap:photos", None, "Модель її фото",
       choices=("gemini-nano-banana-2.1", "gemini-3-pro-image", "gemini-3.1-flash-image")),
    _s("PHOTO_SIZE", "choice", "1K", "private", "cap:photos", None, "Розмір її фото", choices=("1K", "2K")),
    _s("PHOTO_DAY_MAX", "int", "40", "private", "cap:photos", None, "Скільки фото на день щонайбільше (запобіжник)",
       "", 0, 200),
    # v5.22 (the owner, 2026-11-02: «Кіра висилає фото з кожним меседжем … ліпше кількість на 30 хв, тоді вона може
    # висилати нерівномірно»): at most this many photos in any window of that length (0: no such cap)
    _s("PHOTO_WINDOW_MAX", "int", "3", "private", "cap:photos", None, "Скільки фото щонайбільше за вікно (0 — без ліміту)",
       "", 0, 100),
    _s("PHOTO_WINDOW_S", "int", "1800", "private", "cap:photos", None, "Вікно для ліміту фото", "s", 60, 86400),
    # v9.2 (AGORA-283) — her checklist (`checklist`): what closed stays in her prompt so many days, and so many lines
    _s("CHECKLIST_DAYS", "int", "7", "private", "cap:checklist", None, "Скільки днів зроблене лишається в її списку справ",
       "days", 0, 60),
    _s("CHECKLIST_N", "int", "20", "private", "cap:checklist", None, "Скільки справ щонайбільше в її промпті", "",
       1, 100),
    # v5.18 — her videos in Telegram (`videos`): her clips' model and size, her кружечок's model and length, and a
    # day's cap for both together (the owner: as free as her photos — a safeguard only; a video costs $0.5–2; 0: off)
    _s("VIDEO_MODEL", "choice", "gemini-omni-1.1-flash", "private", "cap:videos", None, "Модель її відео",
       choices=("gemini-omni-1.1-flash",)),
    _s("VIDEO_RESOLUTION", "choice", "720p", "private", "cap:videos", None, "Якість її відео", choices=("720p", "1080p")),
    _s("VIDEO_NOTE_MODEL", "choice", "veed/fabric-1.0", "private", "cap:videos", None, "Модель її кружечків",
       choices=("veed/fabric-1.0", "fal-ai/kling-video/ai-avatar/v2/standard", "fal-ai/kling-video/ai-avatar/v2/pro")),
    _s("VIDEO_NOTE_MAX_S", "int", "30", "private", "cap:videos", None, "Найдовший кружечок", "с", 5, 60),
    _s("VIDEO_NOTE_LEAD_MS", "int", "1000", "private", "cap:videos", None, "Тиша перед її голосом у кружечку", "мс",
       0, 3000),
    _s("VIDEO_DAY_MAX", "int", "40", "private", "cap:videos", None, "Скільки відео на день щонайбільше (запобіжник)",
       "", 0, 200),
    # v5.22 (the owner, 2026-11-02: «те саме … для відео»; «2 за 2 години»): at most this many videos in any window of
    # that length (0: no such cap)
    _s("VIDEO_WINDOW_MAX", "int", "2", "private", "cap:videos", None, "Скільки відео щонайбільше за вікно (0 — без ліміту)",
       "", 0, 100),
    _s("VIDEO_WINDOW_S", "int", "7200", "private", "cap:videos", None, "Вікно для ліміту відео", "s", 60, 86400),
    # v5.24 (AGORA-212, the owner, 2026-11-05: «визначай проблемні години і роби для них самарізейшинг») — the scan
    _s("SCAN_CALLS_MAX", "int", "40", "private", "cap:private", None, "Скільки перевірок Gemini щонайбільше за одне сканування",
       "", 5, 200),
    _s("SCAN_AUTO_HOUR_MAX", "int", "3", "private", "cap:private", None,
       "Скільки сканувань за годину запускається саме після блоку (0 — лише /scan)", "", 0, 20),
    # v5.22 (the owner, 2026-11-02: «зроби можливість такий трейс включати на адмін панелі») — every network call's
    # result as a ⚙️ line to him in Telegram; a live switch (`LIVE`): it works at once, nobody restarts
    _s("TRACE_CALLS", "choice", "off", "switches", "cap:telegram", None,
       "Показувати в Telegram кожен виклик мереж", choices=("off", "on")),
    # only models that run with thinking off — every call sends thinking_budget=0 (v4.7 review #1: 2.5 Pro cannot)
    _s("GEMINI_MODEL", "choice", "gemini-2.5-flash", "model", "engine:gemini", None, "Модель Gemini",
       choices=("gemini-2.5-flash", "gemini-2.5-flash-lite")),
    # v5.8 — the agent's answers on a model of their own (empty: GEMINI_MODEL); a thinking model (3.1 Pro) answers
    # through the thinking path at this level, under its own cap (the thinking counts toward it)
    _s("GEMINI_REPLY_MODEL", "choice", "", "model", "engine:gemini", None, "Модель відповідей (порожньо — та сама)",
       choices=("", "gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-3.1-pro-preview")),
    _s("GEMINI_THINKING_LEVEL", "choice", "low", "model", "engine:gemini", None, "Як довго думає модель відповідей",
       choices=("low", "medium", "high")),
    _s("REPLY_THINK_MAX_TOKENS", "int", "4096", "model", "engine:gemini", None,
       "Межа токенів відповіді, що думає (з думанням)", "tokens", 1024, 32768),
    _s("CLAUDE_MODEL", "choice", "opus", "model", "type:assistant", None, "Модель Клода", choices=("opus", "sonnet", "haiku")),
    _s("CLAUDE_TIMEOUT_S", "int", "300", "model", "type:assistant", None, "Найдовша відповідь Клода", "s", 30, 1800),
    _s("CLAUDE_CODE_MAX_OUTPUT_TOKENS", "int", "0", "model", "type:assistant", None, "Межа виводу (0 — без межі)",
       "tokens", 0, 64000),
    # v7.1 — an agent on Claude that is not Claude himself (`ClaudeClient`): its voice's model, every other call's,
    # the CLI processes at once in its container, and decision 1 of ROADMAP §v7 at the subscription's limit
    _s("CLAUDE_REPLY_MODEL", "choice", "sonnet", "model", "client:claude-sdk", None, "Модель відповідей на Claude",
       choices=("sonnet", "opus", "haiku")),
    _s("CLAUDE_BACKGROUND_MODEL", "choice", "haiku", "model", "client:claude-sdk", None, "Фонова модель на Claude",
       choices=("haiku", "sonnet")),
    _s("CLAUDE_CONCURRENCY", "int", "2", "model", "client:claude-sdk", None, "Скільки викликів Claude водночас", "",
       1, 4),
    _s("CLAUDE_LIMIT_FALLBACK", "choice", "gemini", "model", "client:claude-sdk", None,
       "На ліміті підписки: Gemini до скидання чи тиша", choices=("gemini", "silent")),
    # v7.1 (the owner, 2026-11-10: «а Сонет має мислення?» — «додай»): the voice's calls think before they answer
    _s("CLAUDE_THINKING", "choice", "off", "model", "client:claude-sdk", None,
       "Мислення перед відповіддю на Claude", choices=("off", "adaptive")),
    _s("CLAUDE_EFFORT", "choice", "low", "model", "client:claude-sdk", None,
       "Глибина мислення (коли adaptive)", choices=("low", "medium", "high", "max")),
    # v7.4 — how deep each of a companion's answer models thinks (none of them off), read at her start
    _s("OPUS_EFFORT", "choice", "high", "model", "cap:private", None,
       "Глибина мислення Opus на Max (claudemax-opus)", choices=("low", "medium", "high", "max")),
    _s("OPENAI_REASONING_EFFORT", "choice", "medium", "model", "cap:private", None,
       "Глибина мислення GPT-6.1 Sol через API (api-gpt-6.1sol)", choices=("low", "medium", "high")),
    _s("SONNET_EFFORT", "choice", "medium", "model", "cap:private", None,
       "Глибина мислення Sonnet через API (api-sonnet)", choices=("low", "medium", "high", "max")),
    _s("CODEX_REASONING_EFFORT", "choice", "medium", "model", "cap:private", None,
       "Глибина мислення GPT-6.1 Sol через Codex (codex-gpt-6.1sol)", choices=("low", "medium", "high")),
    _s("CODEX_TIMEOUT_S", "int", "180", "model", "cap:private", None, "Найдовша відповідь через Codex", "s", 30, 600),
    # 7.3.1 (the owner, 2026-11-11, Кіра flirting less on Claude: «Test the prompt split»): `off` — no CLI started
    # ahead. From v7.5 (AGORA-257) every voice answer is split either way: the start as the system prompt, the history
    # then the tail as the message (code review v7.5 #8)
    _s("CLAUDE_WARM", "choice", "on", "model", "client:claude-sdk", None,
       "CLI, запущений наперед (початок промпту завжди системний, решта в повідомленні)", choices=("on", "off")),
)
BY_NAME: dict[str, Setting] = {s.name: s for s in SCHEMA}
# v5.22 — the switches an agent reads while it runs (`live_value`): the panel's change works at once and restarts
# nobody; only agent settings, never applied at the start
LIVE = frozenset({"TRACE_CALLS", "FALLBACK_ROUTE", "ANSWER_MODEL",  # v7.4: her answers' model
                  "MEMORY_MODE",  # v7.6: her memory's shape
                  "VOICE_MESSAGES",  # 7.6: her voice messages
                  "PRIVATE_NUDGE_MODEL"})  # 9.2.3: the model of the lines she writes first
# the groups in their order, for a service's card and for an agent's tab
SERVICE_GROUPS = (("turns", "Room & turns"), ("moves", "Ада і Бруно: ходи"), ("cat", "Кіт у кімнаті"),
                  ("claude", "Клод у кімнаті"), ("hermes", "Гермес"), ("lili", "Лілі в кімнаті"),
                  ("voice", "Голоси агентів"),
                  ("session", "Сесії розмови"))
AGENT_GROUPS = (("switches", "Перемикачі"), ("memory", "Пам'ять"), ("plans", "Плани"), ("life", "Життя"),
                ("model", "Модель"), ("voice", "Голос"), ("private", "Особистий чат"), ("fallback", "Резерв"))


def validate(name: str, raw: object) -> tuple[str | None, str | None]:
    """(the value as the environment holds it, None) or (None, why). Only the schema's names."""
    setting = BY_NAME.get(name)
    if setting is None:
        return None, "unknown setting"
    text = str(raw).strip() if raw is not None else ""
    if setting.kind in ("int", "float"):
        try:
            number = float(text)
        except ValueError:
            return None, "not a number"
        if not math.isfinite(number) or setting.kind == "int" and number != int(number):
            return None, "not a whole number" if setting.kind == "int" else "not a number"
        if setting.low is not None and number < setting.low or setting.high is not None and number > setting.high:
            return None, f"outside {setting.low:g}..{setting.high:g}"
        return (str(int(number)) if setting.kind == "int" else f"{number:g}"), None
    if setting.kind == "hours":  # the agents' own parser: a value it cannot use is refused (v4.7 review #2)
        try:
            parse_hours(text)
        except ValueError:
            return None, "not HH-HH with two different hours"
        return (text, None) if HOURS_RE.match(text) else (None, "not HH-HH")
    if setting.kind == "weights":  # v5.11: the agents' own parser, as for the hours
        from agents.events import format_weights, parse_weights
        try:
            return format_weights(parse_weights(text)), None
        except ValueError:
            return None, "not kind:weight of everyday, joyful, inspiring, heavy, done"
    if setting.kind == "choice":
        return (text, None) if text in setting.choices else (None, "not one of " + ", ".join(setting.choices))
    if setting.kind == "id":  # v5.1: an ElevenLabs voice id — letters and digits; empty means none
        return (text, None) if ID_RE.match(text) else (None, "not 10–40 letters and digits (or empty)")
    if not text or len(text) > 120 or any(ch in text for ch in "\n\r\x00"):
        return None, "empty or too long"
    return text, None


def concerns(setting: Setting, member: Member) -> bool:
    """Whether a setting changes what `member` does — the agents a change restarts. A herald (v5.1) reads only the
    settings of his own capabilities: a turn setting or the room's model never restarts him."""
    kind, _, value = setting.scope.partition(":")
    if member.type == "herald" and kind not in ("cap", "client"):  # v7.1: Hermes on Claude reads his client's
        return False
    if member.type == "bridge":  # v8.1: Лілі reads the room's shared turn settings — her model, memory and voice are
        # Lumi's; v8.3: and the room's rules for her own line (`initiative`), while she holds it; v10.2: her voice's
        # (`voice`) — but its share and the panel's switch never touch her: the Stage always, Agora never
        if setting.name in ("VOICE_REPLY_P", "VOICE_MESSAGES"):
            return False
        return setting.scope == "shared" or (kind == "cap" and value in member.capabilities)
    if setting.scope == "shared":
        return True
    if setting.scope == "speaker":  # v7.5: each agent that speaks in the room, its own value (never the herald)
        return member.type != "herald"
    if kind == "type":
        return member.type == value
    if kind == "cap":
        return value in member.capabilities
    if kind == "engine":  # v7.2 (code review v7.1 #9): Gemini's own settings reach the Claude client's fallback too
        return member.engine == value or (value == "gemini" and member.engine == "claude-sdk"
                                          and member.type != "assistant")
    if kind == "client":
        return member.engine == value and member.type != "assistant"
    return False


def load_overrides(path: Path) -> dict[str, dict[str, dict[str, str]]]:
    """The panel's overrides, `{"services": {sim: {name: value}}, "agents": {agent: {name: value}}}`: a missing or
    corrupt file means none; values are kept as written (checked on use)."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = None
    out: dict[str, dict[str, dict[str, str]]] = {"services": {}, "agents": {}}
    if not isinstance(data, dict):
        return out
    for part in ("services", "agents"):
        section = data.get(part)
        if not isinstance(section, dict):
            continue
        for owner, values in section.items():
            if isinstance(owner, str) and isinstance(values, dict):
                out[part][owner] = {str(k): str(v) for k, v in values.items()
                                    if isinstance(k, str) and isinstance(v, str | int | float)}
    return out


def save_json(path: Path, data: Mapping) -> None:
    """Atomic, private from birth (0600)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True).encode("utf-8"))
    finally:
        os.close(fd)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def in_scope(setting: Setting, sim_kind: str | None) -> bool:
    """A service setting of this simulation kind (`sim_kind`), or an agent setting (`sim_kind` None)."""
    return setting.service == sim_kind if sim_kind is not None else setting.service is None


def apply_overrides(env: MutableMapping[str, str], overrides: Mapping[str, Mapping[str, Mapping[str, str]]],
                    member: Member, simulation: object | None) -> tuple[list[str], list[str]]:
    """Set into `env` the valid overrides that concern `member`: its simulation's service settings, then its own
    agent settings (code default < env < panel). Returns (applied, ignored) names — an unknown, invalid or
    out-of-scope one is ignored; one that does not concern the member is neither."""
    applied, ignored = [], []
    layers = []
    if simulation is not None:
        layers.append((overrides.get("services", {}).get(simulation.id, {}), simulation.kind))
    layers.append((overrides.get("agents", {}).get(member.localpart, {}), None))
    for values, sim_kind in layers:
        for name, raw in sorted(values.items()):
            setting = BY_NAME.get(name)
            if setting is None or not in_scope(setting, sim_kind):
                ignored.append(name)
                continue
            if name in LIVE or not concerns(setting, member):  # a live switch is read while it runs (`live_value`)
                continue
            value, _why = validate(name, raw)
            if value is None:
                ignored.append(name)
                continue
            env[name] = value
            applied.append(name)
    return applied, ignored


def live_value(state_dir: Path, agent: str, name: str, env: Mapping[str, str]) -> str:
    """v5.22 — a `LIVE` switch as the agent reads it now: the panel's valid override in `state/settings.json`, else
    the env, else the code default; read at each use, so the panel's change works without a restart."""
    raw = load_overrides(state_dir / OVERRIDES_FILE)["agents"].get(agent, {}).get(name)
    value = validate(name, raw)[0] if raw is not None else None
    return value if value is not None else (str(env.get(name, "")).strip() or BY_NAME[name].default)


def effective(env: Mapping[str, str], member: Member, applied: list[str]) -> dict[str, dict[str, str]]:
    """What `member` runs with, for the panel: every setting that concerns it, its value and its source."""
    out = {}
    for setting in SCHEMA:
        if not concerns(setting, member):
            continue
        if setting.name in applied:
            out[setting.name] = {"value": env[setting.name], "source": "panel"}
        elif env.get(setting.name, "") != "":
            out[setting.name] = {"value": str(env[setting.name]), "source": "env"}
        else:
            out[setting.name] = {"value": setting.default, "source": "default"}
    return out


def _stray_keys(path: Path) -> list[str]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return sorted(str(k) for k in data if k not in ("services", "agents")) if isinstance(data, dict) else []


def start(env: MutableMapping[str, str], state_dir: Path, member: Member,
          registry_path: Path | None = None) -> list[str]:
    """At an agent's start: apply its simulation's and its own overrides and write `state/<name>.settings.json`.
    Logs names only; an unreadable registry means no service overrides; a failure to write is logged by its type —
    nothing here ever stops the agent."""
    from agents.registry import REGISTRY_PATH, RegistryError, load_registry, simulation_of
    try:
        simulation = simulation_of(load_registry(registry_path or REGISTRY_PATH), member.localpart)
    except (RegistryError, OSError) as exc:
        log.warning("settings: no simulation registry (%s) — only the agent's own overrides", type(exc).__name__)
        simulation = None
    # v5.3 — each agent's own voice is its base: <NAME>_VOICE_ID becomes VOICE_ID unless VOICE_ID is set
    if not str(env.get("VOICE_ID", "")).strip():
        env["VOICE_ID"] = str(env.get(f"{member.localpart.upper()}_VOICE_ID", "")).strip()
    stray = _stray_keys(state_dir / OVERRIDES_FILE)
    if stray:  # an older flat file, or a hand edit: said by name, never applied (078 review #4)
        log.warning("settings: %s ignored — not under services/agents", ", ".join(stray))
    applied, ignored = apply_overrides(env, load_overrides(state_dir / OVERRIDES_FILE), member, simulation)
    if applied:
        log.info("settings: overridden %s", ", ".join(applied))
    if ignored:
        log.warning("settings: ignored %s (unknown, invalid or out of scope)", ", ".join(ignored))
    try:
        save_json(state_dir / f"{member.localpart}.settings.json", effective(env, member, applied))
    except OSError as exc:
        log.error("settings: effective values not written (%s)", type(exc).__name__)
    return applied
