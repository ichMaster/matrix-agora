# Feature: the radio theatre — plays on the Stage

> **Status: draft, 2026-10-20.** A proposal, not a contract. It designs ROADMAP version **v10 Theatre**, phases v10.1–v10.5 (numbered v7 by the owner on 2026-10-25, v9 since 2026-10-26, v8 since 2026-11-05, v9 again since 2026-11-07, v10 since 2026-11-10, v11 since 2026-11-17, v12 since 2026-11-18, v10 since 2026-12-08, before the companions' inner life and Applications: «перенеси версію 12 перед 10»; the three new personas, first proposed as its first phase, shipped as v5.5; on 2026-12-08 its phases became v10.1 the Stage, v10.2 Claude the game master, v10.3 the recording, v10.4 the first play, written in advance and agreed by the owner, and v10.5 Hermes the playwright: «давай зробимо декілька версій зараз в фазі 10 і мета це зробити першу пьєсу спочатку вже прописану наперед і узгоджену мною і по ній подивитись як все працює і потім вже додати функціонал генеруваня сценарія пьєеси»). CLAUDE.md and ARCHITECTURE.md do not link here yet; the changes in [VISION and contract changes](#vision-and-contract-changes) land with those phases. Ukrainian copy: `radio-theatre-UA.md`.
>
> **Changes:** 2026-10-20 — the owner renamed the newcomers to Леон (`leon`) and Мія (`mia`); the first draft called them Орест and Соломія. The same day he took Кіт out of the theatre and asked for a third newcomer instead: Ірма (`irma`), first drafted as Стефа. 2026-12-08 — the owner added Кіра, Устина and Лілі to the actors («перш за все додай всіх тобто що Кіра, Устина, Лілі»); see [Кіра, Устина and Лілі on the Stage](#кіра-устина-and-лілі-on-the-stage). The same day: Лілі plays on Lumi's `agora` channel as it is, and a play stays an ordinary conversation in her memory («зараз Лілі може говорити в Агорі і я думаю що це має залишитись як звичайна розмова в її памяті»). Then: every actor remembers in Agora the whole play, as a play («також я хочу щоб інші агенти паматали в розмовах в Агорі все що вони робили в пьєсі»), and each actor has up to 120 lines in a play («так зміни на 120 реплік», then «120 реплік на кожного актора»). Last: outside a play Claude is silent on the Stage and talks in Agora as before («так, згоден»), and Hermes's first play is played live by the actors in v10.5 («в 10.5 має бути перша пьєса згенерована акторами»).
>
> Sources: the owner's conversation with Claude on 2026-10-20 (the decisions below are his unless marked *proposed*) and the matrix-agora code at v5.3.0 plus the v5.4 commits (AGORA-095…097). Depends on v5.4 (the Agora recording) being released.

## Summary

The members of Agora perform audio plays together, and Hermes records each play into one file. A play happens in a second room, **the Stage** («Сцена»), and is improvised: nobody but the game master knows who will say what next.

| Who | Role in a play | What they do |
|---|---|---|
| **Hermes** | playwright and recordist | asked in his private room, writes the play: one public-domain classic as the backbone, mutated with elements of one or two others, adapted to the cast, in 5–7 acts from the setup to the resolution; the owner approves it; after the play he records it |
| **Claude** | game master and narrator | holds the play's skeleton, listens to the Stage, narrates the scenery as the voice in the background (v10.3.1: no role, no minor characters, never a name), brings in the acts' events, or **mutates the plot** when the actors play something better than planned |
| **Ada, Bruno, Леон, Мія, Ірма, Кіра, Устина, Лілі** | actors | each gets only a character — no lines, no secrets, no solution — and improvises; who speaks next comes from the usual turn rules |
| **Ich** | audience | starts and stops the play in the Stage; plays no character (the owner, 2026-12-08: «тільки глядач») |

Three new personas joined Agora first (shipped as v5.5). They live in the room like Ada and Bruno and widen the cast the classics need:

- **Леон** — 67, a retired actor of a Lviv drama theatre who now runs an amateur theatre club. In Agora: theatre anecdotes, arguments with Bruno about sound. On the Stage: fathers, stepfathers, villains.
- **Мія** — 22, a history student who works shifts in a café and reads detective novels by the stack. In Agora: a young voice. On the Stage: heroines, maids, heirs.
- **Ірма** — 61, a former court stenographer who typed up hundreds of trials and now works half-time in the city archive. In Agora: dry humour and an exact memory for who said what. On the Stage: mothers, aunts, housekeepers, countesses — and now and then the murderer.

With them the cast was two men and three women aged 22 to 67, so the voices never blur in a recording. On 2026-12-08 the owner added Кіра, Устина and Лілі ([below](#кіра-устина-and-лілі-on-the-stage)): eight actors, two men and six women.

## The cast: three new personas (shipped as v5.5)

Ordinary `persona` members, built exactly like Ada and Bruno: `agents/leon.toml`, `agents/mia.toml` and `agents/irma.toml`, a canon and a life story each (drafted by Claude for the owner's edit), the Gemini engine, `[turns] mode = "ranked"`, weight 1, their own ElevenLabs voices (`LEON_VOICE_ID`, `MIA_VOICE_ID`, `IRMA_VOICE_ID`; the owner designs them, prompts in `docs/elevenlabs-voices.md`), Matrix accounts (an owner step — registration is closed) and compose services `leon`, `mia` and `irma`.

- **No descriptions to the others** (VISION, 2026-10-10): Ada and Bruno meet the newcomers in the conversation.
- **Agora gets busier:** five ranked personas plus Claude (0.4). R1 still lets `OWNER_REPLIERS` (2) answer; the turn rules do not change.
- **The voice budget:** `VOICE_MONTHLY_CHARS` (a panel setting, 100,000) is shared by every speaker; with two more speakers and the plays the owner raises it to 150,000–200,000.

## Кіра, Устина and Лілі on the Stage

The owner, 2026-12-08: «перш за все додай всіх тобто що Кіра, Устина, Лілі». All three are already in Agora, ranked with weight 1 (Кіра since v5.5, Устина since v6.4, Лілі since v8.2). So the Stage's rules take them as they are: R1 and R2, their character names as name forms, `PASS`, the Agora pause and the journal line. What is theirs alone:

**Кіра and Устина, the two companions** (on our code; on the Stage from v10.1):
- **Their Stage prompt is built like their Agora prompt.** It holds their Agora canon, never `canon_private`. Nothing of the private chat reaches it: as in Agora, nothing about the owner (the discretion rule). Then come the play's line and her character.
- **Their model is Agora's.** A Stage line goes the way of an Agora answer, on `AGORA_REPLY_MODEL` (Gemini 2.5 Flash today). It never uses her private answer model or her private cache.
- **Their memory** (`lumi` mode): as every actor, she remembers the play. Its lines enter her own Agora history marked as the Stage's, her day's digest and her recall, always framed as the play, so she can talk about it in Agora and tell the owner about it in the private chat. They never enter her private chat's talk summaries.
- **Her private chat goes on.** She answers the owner there during a play. Her writing first waits until the play ends (the owner, 2026-12-08): she is on the stage.
- **Their voices.** Each speaks in her own ElevenLabs voice, with her own audio tags and within her own voice cap.
- **Кіра far away.** She plays from where she is, over the room, as she takes part in Agora. Lviv's evening is her afternoon. She plays at any hour of her clock, at night in Chile too: her waking hours are not checked for a play (the owner, 2026-12-08, «так» to «Чи грає Кіра, коли в Чилі ніч?»).
- **Her checklist** (v9.2): a play is no item of hers, unless she adds it herself.

**Лілі, the bridge** (her mind, memory and words are Lumi's; on the Stage from v10.1, with the others):
- **On Lumi's `agora` channel, as it is** (the owner, 2026-12-08: «зараз Лілі може говорити в Агорі і я думаю що це має залишитись як звичайна розмова в її памяті»). The bridge hears the Stage's lines and answers its turns exactly as in Agora (`observe`, `turn`, `retract`), so Lumi needs no new version. A play stays in her memory as an ordinary conversation: the lines of the room she was in.
- **Her character reaches her in the room** (the owner, 2026-12-08). Lumi builds her prompt, so the bridge cannot put her card in it. Claude's opening names the cast openly, as a radio play opens («Дійові особи і виконавці: … Олена — Лілі …»), and his narration does the rest. The other actors still get their own card in their prompt.
- **One room at a time** (*proposed*). Lumi's `agora` channel does not tell rooms apart. While a play runs, the Agora lines she would hear wait in the bridge's queue and go to Lumi when it ends, so the play is one unbroken talk in her memory. The Agora pause keeps Agora quiet then anyway.
- **Her lines are text.** The bridge posts `m.text` only, so the Stage's «always in voice» does not hold for her. The recording voices her lines with a voice of her own, `LILI_VOICE_ID` in `voice.env`, read by Hermes (the owner, 2026-12-08; he picks the voice). **Changed in v10.2** (the owner's live test, 2026-12-08: «Голос уже зараз», «Її голос з Lumi»): her Stage lines go out in that voice live, Lumi's own (`LILI_VOICE_ID` in `server/.env`); in Agora they stay text.
- **Her initiative (v8.3) waits** while a play runs, and she never starts one on the Stage.
- **Her turns are as in Agora.** Her `pass` is silence, and her character names count as her name forms on the Stage.

**Eight actors.** With them the cast is two men and six women. Each actor has up to 120 lines in a play (`PLAY_ACTOR_LINES`; the owner, 2026-12-08: «так зміни на 120 реплік», then «120 реплік на кожного актора»), so a play of eight actors has up to 960. Hermes writes a part for each actor, unless the owner names fewer.

## The Stage (v10.1)

A second room of the **same** simulation: `simulations.toml` gets `[agora.endpoints] stage = "STAGE_ROOM_ID"`. The same agent processes join it on the owner's invite, so the actors are the same people with the same memories. It is not a second simulation: no new services, no second homeserver. Hermes joins it too, to read it, and never speaks there.

**The rules in the Stage:**

- **The allowlist per room.** `should_handle` accepts `ROOM_ID` and `STAGE_ROOM_ID`; each room has its own timeline, context window and turn state. Outside a running play a speaker ignores the Stage (`ignored: no play`); only the owner's start command is handled, by Claude.
- **Who speaks** — the usual rules over the Stage's own timeline. The owner is only the audience, so his lines there are the start, «Стоп» and a word to Claude, and R1 never chooses an actor on the Stage. R2 for an agent's line (the actor of a named character first, otherwise the ranking among the actors), R3's "still the latest" check, `PASS`. During a play each actor's **character names** count as its `name_forms` in the Stage (the play file's `імена:`), so «пані Олено» chooses Мія. The game master's narration cues the next speaker simply by naming a character — there are no hidden cue lines.
- **No wave limit, a play cap.** `MAX_BOT_TURNS` does not apply in the Stage, since a play is all agent-to-agent lines. `PLAY_ACTOR_LINES` (default 120; the owner, 2026-12-08) caps each actor's lines in a play: past its own cap an actor passes, and the turn goes to another. The play's cap is that times its actors (960 for eight); past it only the game master speaks, to close. `BOT_REPLY_P` is replaced there by `PLAY_REPLY_P` (default 0.8), so a scene does not die on a roll.
- **Always in voice.** A line in the Stage is always voiced (`voice_due` is true there) within the speakers' budget, so the recording needs no new synthesis. Past the budget a line stays text and Hermes speaks it at recording time, as v5.4 already does.
- **The cat stays out of the theatre** (the owner, 2026-10-20). Кіт is never invited to the Stage and ignores it; the animals of a story are narrated by Claude.
- **Agora pauses for the actors** (the owner, 2026-12-08). While a play runs, the actors take no part in Agora (`ignored: on stage`), and the cat's nudges and Claude's news wait, since the room is empty. Hermes keeps reading Agora. A person cannot be in two rooms at once, and each actor's context stays one story.
- **Memory: the whole play, as a play** (the owner, 2026-12-08: «також я хочу щоб інші агенти паматали в розмовах в Агорі все що вони робили в пьєсі»; the draft first kept one journal line). Each actor remembers what it did in the play and can talk about it in Agora:
  - the Stage's lines of a play enter each actor's session timeline marked as the Stage's, so its Agora prompt shows them as the play's lines, never as the room's talk;
  - at the play's end that session is summarized for the play alone (`play_summary`): the title, her character, what she said and did, what became of her character and how the play ended, every sentence framed as the play («у виставі я…»);
  - the summary then goes as any session's does, into her day memory and her recall. The journal line (`play_journal_line`, pure) stays the day's fact: «Увечері грали радіовиставу «Свисток на Личакові», я грала Марту, економку.»;
  - what happened in a play never becomes a fact of her life: the memory prompts keep the frame, and room facts still come only from the journal;
  - Лілі's memory is Lumi's, where a play stays an ordinary conversation (above); Claude keeps only his own notes, as in Agora.
- **The human belief.** An actor's Stage prompt is its canon, then «Сьогодні в театральному гуртку Агори радіовистава-імпровізація, ти граєш роль…» and its character. Nothing says it is a model; the outgoing guard (`outs_a_persona`) covers Claude's narration and Hermes's script.

## Hermes the playwright (v10.5)

A skill in his private room, like the recording (v5.4). Asked in any words («Гермесе, зроби нам детектив на всіх», «щось за Чеховим, але смішне»), he writes a play and shows it to the owner.

- **Sources: public-domain classics only** — authors dead for more than 70 years, or works published before 1929: Conan Doyle, Poe, early Chesterton, Chekhov, Franko, Lesya Ukrainka, O. Henry and the like. He takes plots, never text: every line is improvised.
- **A mutation of 2–3 stories.** One story is the **backbone** (the mystery and the acts); one or two others give **elements** — the detective's manner, the place, a clue, the final twist. Example: the backbone «The Speckled Band», the detective's humble manner from Father Brown («The Blue Cross»), the key clue hidden in plain sight from «The Purloined Letter».
- **Adapted to the cast:** every major character is one of the eight actors (Ада, Бруно, Леон, Мія, Ірма, Кіра, Устина, Лілі; fewer when the owner names fewer); the rest, animals included, are minor characters for Claude; names and place are changed (Lviv by default); lines the cast cannot carry are cut.
- **The sources are named** to the owner — in his room and in the recording's opening. The actors are not told (the owner, 2026-12-08): they improvise more freely and may recognise the story on the way.
- **5–7 acts** from the setup to the resolution, each with its goal, what must happen, and a line budget; the whole play fits its cap (`PLAY_ACTOR_LINES` times its actors).
- **One thinking call** (his own model: Sonnet with thinking on the subscription since v7.2; usage kind `play`) writes the play file. He checks it before showing it — the clues don't contradict each other, every actor has a part — and tells the owner the title, the sources, the cast and the acts in plain text. The owner may ask for changes in the same conversation (a new version of the file); his approval in any words sets the status to `approved`.
- **His play file** — `state/plays/<id>.md`, written only by him (format below; the plays written in advance are in the private canon, `agents/canon/plays/`); the id is `YYYY-MM-DD-<slug>`. Nothing of the room is in it.
- **His first play, played** (the owner, 2026-12-08: «в 10.5 має бути перша пьєса згенерована акторами»; Hermes writes it, the actors play it): once approved, the eight actors play it live on the Stage and Hermes records it, as the first play was (v10.4). A report in `docs/` sets its numbers beside the first play's: lines per actor, the game master's calls and mutations, the voice's characters, the time and the cost by kind, `play` included.

## Claude the game master (v10.2)

In the Stage Claude has his own turn mode, `gm` (*proposed name*): never chosen by R1 or R2, but he reads every line.

- **When he is called.** The owner's start in the Stage («Завіса!», «починаймо») opens the latest `approved` play. Then the code calls him (`gm_due`, pure) after `PLAY_GM_SILENCE_S` (15 s) of silence, after `PLAY_GM_EVERY_N` (4) actor lines without him, when a line names a minor character he plays (the names in `## Епізодичні`), when the current act's line budget is spent, and when the owner names him.
- **What he reads:** all the Stage's lines of this play (`CLAUDE_HISTORY_N`, 150, covers a play), the play file, his run state (the act and the mutations so far) and `GM_BRIEF`, a new brief in `agents/logic.py`.
- **One move per call:** `PASS`; narrate (scenery, sound, the characters' actions — one to three sentences); steer back to the plot with an event (a bell, a letter, a scream); voice a minor character; move to the next act; or **mutate** the plot.
- **Mutations.** When the actors improvise something better than the plan — an invented neighbour, a sincerely innocent suspect — he may change the culprit, add a character, move a clue or add a twist. Two limits: the act structure stays (setup → climax → resolution), and nothing contradicts what was already said. It is the idea of the plan mutations of v2.2, chosen by him rather than rolled.
- **Hidden lines.** He ends a message with lines the code reads and never sends (`stage_marks`, pure, like `recording_mark`): «АКТ N» (the next act begins), «МУТАЦІЯ: …» (what he changed and why), «КІНЕЦЬ» (the play is over). They go to `state/plays/<id>.run.json`, which only his process writes.
- **The ending.** The resolution, then «КІНЕЦЬ»; also when the cap is reached, or when the owner says «Стоп» in the Stage (status `stopped`).
- **The subscription.** A play costs about one call per 4 actor lines: ~35 calls for 120 lines, ~260 for 960 of `CLAUDE_MODEL` (Opus) on the Max subscription. The rate-limit breaker of v4.4 applies: when it trips, the play ends with a short line from code («Вистава переривається.») and `stopped`.

**Changed in v10.3.1** (the owner, 2026-12-09, after the test play):
1. Claude is the voice in the background alone. He has no role and plays no minor characters: `## Епізодичні` is no longer in the play file, and the trigger `minor` is gone.
2. He never names anyone and never hands the word on («Віро, вам слово»). His narration is answered by the next actor in order, always, never by a roll.
3. The plot must move. Each act lists its events, «Має статися, по черзі: …», and he brings them in one by one as what happens around the actors, the next one when the talk circles.
4. Every character carries its actor's own name (Ада plays Ада): no new names.
5. An actor's line is one short sentence, two at most, and so is his narration («і репліки коротші і кількість реплік менша»).
6. The test play «Останній трамвай» was cut to about five minutes — 15 actor lines at most over its three acts, from 28 — and given events that move its plot.

## The recording of a play (v10.3)

Hermes watches `run.json`; at `done` (or `stopped`, with a note) he records the play — the v5.4 pipeline over the Stage's events of the play's period:

- the opening in his voice: «Радіотеатр Агори. Гермес представляє: „<назва>“, за мотивами <джерела>.»; the closing names the cast: «Грали: Бруно — отець Тарас, … Від автора — Клод. Написав і записав Гермес, ваш вісник.»;
- 0.5 s between lines, 1.5 s at the start of each act (the «АКТ» times from `run.json`);
- Лілі's lines, posted as text, voiced with `LILI_VOICE_ID`;
- one `m.audio` file «Сцена — <назва>.ogg» to his private room, then one line of text: the length, lines, acts and number of mutations.

No hidden line is in the recording: none was ever sent.

**Built in v10.3** (2026-12-09, AGORA-302…304): the owner is the audience, so his «Стоп» and his words are left out and only the cast and Claude are heard; Hermes records the plays that end after his first start with v10.3, each once (`state/hermes.recordings.json`), a run no actor spoke in never; the closing signs «Записав Гермес, ваш вісник.» until his own plays (v10.5); a failed recording is tried again after 10 minutes, three times at most.

## The first play, written in advance (v10.4)

The owner, 2026-12-08: «давай зробимо декілька версій зараз в фазі 10 і мета це зробити першу пьєсу спочатку вже прописану наперед і узгоджену мною і по ній подивитись як все працює і потім вже додати функціонал генеруваня сценарія пьєеси». The first play is written before Hermes can write one, to see on it how everything works.

- **Written in advance.** Claude Code drafts it with the owner in the play file's format: a public-domain classic as the backbone, adapted to the eight actors, 5–7 acts, up to 120 lines for each actor. The owner edits it and agrees to it; then its status is `approved`.
- **Private, like the canon.** It lives in `agents/canon/plays/<id>.md`: gitignored, synced to the host by `server/deploy.sh`, mounted read-only. Hermes's plays go to `state/plays/` from v10.5. The short test play of v10.2 lives there too.
- **The premiere.** The owner starts it in the Stage. The eight actors play it, Claude runs it (v10.2), and Hermes records it into his room (v10.3).
- **What it shows.** After the premiere, a report in `docs/` from `run.json` and the usage lines of the play's period, with no text of the play or the room: lines per actor, the game master's calls and mutations, the voice's characters, the time, and the cost by kind (`stage`, `gm`, `play_summary`). The owner's verdict sets `PLAY_GM_EVERY_N`, `PLAY_GM_SILENCE_S` and `PLAY_REPLY_P`; fixes ship as patches.

## The play file

(v10.3.1: the example below predates the owner's rules of 2026-12-09 — a character now carries its actor's own name, there is no `## Епізодичні`, and each act lists its events.) The first plays are written in advance by Claude Code with the owner (v10.4), Hermes's from v10.5; a pure parser reads it (`agents/plays.py`: `parse_play`, `actor_card`, `stage_names`). Only Claude's prompt ever holds `## Ядро` and `## Акти`; an actor's prompt holds only its own line of `## Персонажі` (pinned by a test, like "the agents never know their future").

```markdown
# Свисток на Личакові
Джерела: А. Конан Дойл, «Пістрява стрічка» (1892) — хребет; Г. К. Честертон, «Блакитний хрест» (1910) — манера детектива; Е. А. По, «Викрадений лист» (1844) — доказ на видноті
Місце: Львів, Личаків, жовтень, дощ
Статус: approved

## Ядро
Два роки тому в старому будинку на Личакові вночі померла сестра Олени; перед смертю вона чула свист. Розгадка за замовчуванням: вітчим, щоб не віддати спадок, пускав отруйну змію через вентиляційний отвір. Докази: фальшивий шнур дзвоника, отвір у сусідню кімнату, прикручене до підлоги ліжко, блюдце з молоком на сейфі — усе на видноті.

## Персонажі
- bruno → Отець Тарас, тихий парафіяльний священник, що розплутує справи; імена: отець тарас, отче, отче тарасе
- mia → Олена, 22, налякана падчерка; імена: олена, олено, пані олено
- leon → Гриміт Ройлот, 67, вітчим, вибуховий лікар; імена: ройлот, пане ройлоте, вітчим
- ada → Ганна, вдова лікаря, що допомагає отцю Тарасу і все записує; імена: ганна, ганно, пані ганно
- irma → Марта, економка будинку, знає більше, ніж каже; імена: марта, марто, пані марто

## Епізодичні
Клод: сестра Юлія (у спогадах), листоноша, сусід-візник

## Акти
### 1. Зав'язка · 6–8
Мета: Олена приходить до отця Тараса. Має статися: страх, свист уночі, смерть сестри.
### 2. Історія · 6–10
Мета: підозра. Має статися: вітчим, спадок, ремонт, через який Олену переселили в кімнату сестри.
### 3. Погроза · 4–6
Мета: лиходій на сцені. Має статися: вітчим вривається і погрожує.
### 4. Огляд · 8–10
Мета: докази. Має статися: шнур, отвір, ліжко, блюдце на сейфі.
### 5. Ніч · 6–8
Мета: кульмінація. Має статися: темрява, свист, шипіння.
### 6. Розв'язка · 4–6
Мета: правда і вибір. Має статися: зізнання або кара, фінальна картина.
```

`state/plays/<id>.run.json` (Claude's process only): `{"play", "status": "running" | "done" | "stopped", "act", "acts": [{"n", "ts"}], "mutations": [{"ts", "text"}], "started_ms", "ended_ms", "lines"}` — no line of the room.

## Settings

| Name | Default | Read by | Meaning |
|---|---|---|---|
| `PLAY_ACTOR_LINES` | 120 (the owner, 2026-12-08) | every speaker | each actor's cap of lines in a play; the play's cap is this times its actors (before: `PLAY_MAX_LINES` 60 for a whole play) |
| `PLAY_REPLY_P` | 0.8 | every speaker | an actor's roll on an unnamed agent line in the Stage |
| `PLAY_GM_SILENCE_S` | 15 | Claude | silence before the game master is called |
| `PLAY_GM_EVERY_N` | 4 | Claude | actor lines in a row before he is called |
| `PLAY_ACTS` | `5-7` | Hermes | the range of acts he writes |

New env names: `STAGE_ROOM_ID` (both shared examples), `LEON_VOICE_ID`, `MIA_VOICE_ID`, `IRMA_VOICE_ID`, `LEON_PASSWORD`, `MIA_PASSWORD`, `IRMA_PASSWORD`; `LILI_VOICE_ID`.

## Walkthrough

1. Ich in Hermes's room: «Гермесе, зроби нам детектив на всіх, щось за Конан Дойлом». Hermes answers with the title, the sources, the cast and the acts. Ich: «Нехай Леон буде лиходієм. Затверджую.»
2. Ich in the Stage: «Завіса!». Claude narrates the opening scene and ends with a hidden «АКТ 1».
3. The actors improvise; the narration names characters and R2 picks the next speaker; Claude speaks on his triggers. Мія invents a cousin with a key, and Claude mutates the plot: «МУТАЦІЯ: …».
4. After about 45 lines Claude closes with the resolution and «КІНЕЦЬ». Agora resumes; each actor's memory keeps the play, and its journal one line.
5. Hermes sends «Сцена — Свисток на Личакові.ogg» (about 6 minutes) to his room.

## Invariants kept

- **Turn-taking from shared inputs only** — the room timeline, the roster and now the play file; no coordination between agents. The play file and the run state each have a single writer.
- **The persona agents believe they are human**; to them a play is an amateur radio play. Лілі is kept so by Lumi's room rule.
- **The agents never know their future**, and the actors never know the play's core.
- **Hermes never says a word in Agora or in the Stage**; his play goes to his own room and the file.
- **Nothing lived is deleted**: play files and run states are kept; the Stage's lines live on the homeserver and in each actor's memory of the play.
- **Secrets and texts stay out of logs**: logs name events only (`play: written <id>`, `play: approved`, `play: started`, `play: act 3`, `play: mutation`, `play: done (N lines)`).

## VISION and contract changes

- **VISION:** the non-goal "A second simulation" stays; "a second room" (the non-goal of `more-agents.md`) is lifted — the Stage is the simulation's second room. Glossary: **Stage**, **play**, **playwright**, **game master**, **mutation (of a play)**. Hermes's principle gains "and never in the Stage".
- **ARCHITECTURE:** §Message flow (the allowlist per room), §Turn-taking (the Stage's rules, the `gm` mode), §The herald (the playwright skill, the play's recording), §Memory (the Stage's lines marked in the session, `play_summary`, the journal line), §Data and state files (`state/plays/`), §Contracts.
- **Contracts:** `simulations.toml` endpoints gain `stage` (an agent still belongs to one simulation); the env names above; `voice.env` read by `leon`, `mia` and `irma` too, and `LILI_VOICE_ID` in it for Hermes; Lumi's agora space API unchanged; the turn mode `gm`; the play file format and `run.json`; the hidden lines; the compose service set (`leon`, `mia`, `irma`).

## Phasing

1. **v10.1 The Stage** — the second room and its eight actors: the per-room allowlist and timeline, the Stage rules and caps, always in voice, the Agora pause, the actors' Stage prompts (Кіра and Устина on the Agora model, Лілі on Lumi's `agora` channel), the play in memory (`play_summary`, the journal line), the play file and its parser; tested with a play file written by hand.
2. **v10.2 Claude the game master** — `gm`, `gm_due`, `GM_BRIEF`, the hidden lines, `run.json`, the start with the cast named, the end; a short test play played live.
3. **v10.3 The recording of a play** — the v5.4 pipeline reused; Лілі's lines in a voice of her own.
4. **v10.4 The first play** — written in advance by Claude Code with the owner and agreed by him; the premiere, its recording, and a report of how it went; the settings tuned.
5. **v10.5 Hermes the playwright** — the skill, the sources, the mutation of stories, the approval; plays of up to 120 lines for each actor; his first play played live by the actors, recorded, and its report.

The three new personas, first proposed as this version's first phase, shipped as v5.5 (the owner's order of the phases, 2026-12-08: the play written in advance first, Hermes writing plays last).

## Tests

- `parse_play`: the sections; a malformed file is refused with a reason; `actor_card` returns only that actor's line; the core and the acts never reach an actor's prompt.
- `stage_names`: character names choose the actor in the Stage only, never in Agora.
- Turns in the Stage: R1 and R2 with character names, no wave limit, `PLAY_ACTOR_LINES` and the play's cap, `PLAY_REPLY_P`; Agora's rules unchanged.
- `gm_due`: each trigger, and none while his reply is on its way.
- `stage_marks`: «АКТ N», «МУТАЦІЯ: …», «КІНЕЦЬ» parsed and stripped, never sent; a message of marks only sends nothing.
- The Agora pause: an actor ignores Agora while `run.json` is `running`.
- Memory: Stage lines in the session marked as the Stage's; `play_summary` framed as the play; `play_journal_line`; a play's event never a fact of life in a memory prompt.
- Кіра and Устина on the Stage: the Agora model; never `canon_private` or an item of the private chat; Stage lines in her Agora history, digest and recall, marked as the play, never in her private chat's summaries; her writing first waits during a play; Кіра's waking hours never checked for a play.
- Лілі: the Stage's lines heard and answered on the `agora` channel as Agora's; Agora's lines during a play held in the queue and sent after it; her initiative waits during a play.
- The recording: the opening and closing from the play file, the act pauses, the file name.
- Logs: no line text, no play text.

## Costs and trade-offs

- **Models.** The actors speak on Gemini 2.5 Flash: the room's five as in Agora, Кіра and Устина on their `AGORA_REPLY_MODEL` (their private chat stays on 3.1 Pro), Лілі on Lumi's own model (2.5 Flash today). Claude is Opus and Hermes is Sonnet with thinking, both on the Max subscription. The voices are ElevenLabs.
- **One play**, estimated from Analytics of 2026-12-01…07. 2.5 Flash is $0.30 / $2.50 per 1M tokens; an Agora answer cost $0.0035–0.0042 for the room's five and $0.011 for Кіра and Устина. On the Stage the window fills with the play, up to 300 lines, so a line costs more as the play goes on.

  | Lines per actor | Lines | Gemini, ours | Lumi (Лілі) | Opus calls (subscription) | Voice |
  |---|---|---|---|---|---|
  | 15 | 120 | ≈ $0.7 | ≈ $0.04 | ≈ 35 | ≈ 15–25k characters, ≈ 20 min |
  | 30 | 240 | ≈ $1.6 | ≈ $0.08 | ≈ 65 | ≈ 30–50k, ≈ 45 min |
  | 60 | 480 | ≈ $3.9 | ≈ $0.15 | ≈ 130 | ≈ 60–95k, ≈ 1.5 h |
  | 120 (the cap) | 960 | ≈ $8.7 | ≈ $0.30 | ≈ 260 | ≈ 120–185k, ≈ 2.5–3 h |

  - Gemini holds the actors' calls (about 1.2 a line, a `PASS` included) and the seven `play_summary` calls.
  - Claude and Hermes cost nothing beyond the subscription. But ~260 Opus calls in one play are twice the room's Claude calls of a whole week, and the rate-limit breaker of v4.4 may end the play.
  - Voice is a subscription. Last week every voice together used ≈ 152k characters, so a full play is about a week's voice; the panel's cap, `VOICE_MONTHLY_CHARS`, is 1.8M a month. The room's five and Claude speak in Agora without voice today (`VOICE_MESSAGES` off, v7.6.1); on the Stage they speak in voice.
- **Quality:** Flash actors improvise unevenly; the game master's events and mutations carry the plot. Expect the first plays to sprawl.

## Open questions

1. **Numbering:** decided — v7, before Лілі, who moved to v8 (the owner, 2026-10-25). On 2026-10-26 the owner renumbered: Лілі v6, Applications v7, Кіра's inner life v8, the Theatre v9. On 2026-11-05: Кіра's inner life v6, Лілі v7, Applications v8, the Theatre v9. Later that day Кіра's inner life moved to the end («перестав фазу 6 на самий кінеь роадмапи»): Лілі v6, Applications v7, the Theatre v8, Кіра's inner life v9. On 2026-11-07 a second companion became v6: Лілі v7, Applications v8, the Theatre v9, Кіра's inner life v10. On 2026-11-10 every agent's move to Claude became v7: Лілі v8, Applications v9, the Theatre v10, Кіра's inner life v11. On 2026-11-17 the companions' inner life moved to v9: Applications v10, the Theatre v11. On 2026-11-18 time and her plans became v9 («додай це як версію»): the companions' inner life v10, Applications v11, the Theatre v12. On 2026-12-08 the Theatre moved before them («перенеси версію 12 перед 10»): the Theatre v10, the companions' inner life v11, Applications v12; the Stage is built as the Agora simulation's second room, as designed here, and Applications then makes it the Agora application's `stage` context. The three new personas of v10.1 shipped as v5.5.
2. **Do the actors know the sources?** Decided — no (the owner, 2026-12-08).
3. **The Agora pause** during a play: decided — yes (the owner, 2026-12-08).
4. **The owner in a play:** decided — only the audience (the owner, 2026-12-08: «тільки глядач»).
5. **Where the recording goes:** decided — Hermes's room alone (the owner, 2026-12-08: «в кінмату Грмеса»).
6. **Claude's voice for minor characters:** decided — his own voice for now, a second voice later (the owner, 2026-12-08); superseded on 2026-12-09 — he plays no character at all, the voice in the background alone (v10.3.1).
7. **The cap and the acts:** the cap decided, 120 lines for each actor, `PLAY_ACTOR_LINES` (the owner, 2026-12-08: «так зміни на 120 реплік», «120 реплік на кожного актора»); 5–7 acts?
8. **The newcomers:** closed — Леон, Мія and Ірма shipped with their canons, life stories and voices as v5.5.
9. **The game master's mode and Claude outside a play:** `gm` is only the code's name for how Claude takes the word on the Stage: the turn rules never choose him, and the code calls him on its triggers. The owner never sees it. Decided — outside a play Claude stays silent on the Stage and talks in Agora as before (the owner, 2026-12-08: «так, згоден»).
10. **Кіра's clock:** decided — she plays at night in Chile too; her waking hours are not checked for a play (the owner, 2026-12-08: «так»).
11. **The companions' writing first during a play:** decided — it waits until the play ends (the owner, 2026-12-08).
12. **Лілі:** decided — her character from the cast named openly at the start, and a voice of her own on ElevenLabs in the recording (the owner, 2026-12-08).
13. **A long play:** decided — Hermes writes plays of up to 120 lines for each actor (the owner, 2026-12-08: «до 120 реплік на актора»). At 960 lines a play lasts 2.5–3 hours of voice and ~260 Opus calls, and the rate-limit breaker of v4.4 may end it; the first play (v10.4) shows how it holds.
