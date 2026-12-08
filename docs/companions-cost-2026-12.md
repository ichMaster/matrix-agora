# Кіра and Устина: what they cost now, and what is left to cut

**Written:** 2026-12-06, at the owner's request («переглянь ще варіанти економії токенів на Устині і Кірі і запиши в
новий документ»). Both companions keep answering him on Gemini 3.1 Pro, which he judged best for their behaviour. So
every option here leaves her answers to him on that model and looks at everything around them.

**Data:**
- **Spending:** the panel's Analytics (`GET /api/analytics`, read from the Mac) for 2026-11-08 … 12-05.
- **Settings:** both companions' live settings (`GET /api/agents/<name>/settings`).
- **Nothing private:** no host access, and no message text read.
- **Prices:** Google's pricing page and fal's model page, checked 2026-12-06.

**Earlier:** [companions-gemini-cost.md](companions-gemini-cost.md) (2026-11-12). Two of its plans are done:
- plan C, the cache (v7.5);
- plan E, her memory as Lumi's (v7.6).

## In short

- **The bill.** Last week (11-29 … 12-05):
  - Кіра cost **$22.39** and Устина **$35.12**. Together that is 91% of the whole system's $62.86.
  - At this pace that is about **$96 and $150 a month**. The 11-12 analysis projected ≈ $415 and ≈ $760.
- **Why it fell.** Mostly because you write to them less:
  - Кіра's 3.1 Pro answers a week fell from 440 to 100, and Устина's from 1,469 to 297.
  - One answer also costs less: $0.041–0.046 instead of $0.055–0.082, thanks to the cache and the shorter prompt.
  - The scan costs nothing any more, and almost nothing is blocked.
- **Where the money goes now** (both together, $57.51 a week):

  | Item | A week | Share |
  |---|---|---|
  | Media: кружечки, photos, clips | $24.15 | **42%** |
  | Her answers to you (3.1 Pro) | $13.19 | 23% |
  | The background on 2.5 Flash, her Agora answers included | $6.23 | 11% |
  | Writing first (3.1 Pro) | $5.61 | 10% |
  | Her talk summaries and their checks (3.1 Pro) | $5.28 | 9% |
  | The cache: making and storage | $3.04 | 5% |

- **What is left to cut:**

  | Option | Work | A week | A month |
  |---|---|---|---|
  | C1. Her talk summaries once a day, not every hour | code (patch) | −$4.3 | −$18 |
  | C2. Writing first on Gemini 3 Flash | code + a week's test | −$4.2 | −$18 |
  | S2. Кружечки only up to 15 s | setting | −$4–6 | −$17–26 |
  | S3. Устина's photos on fal (Seedream) | her `/photos fal` | −$2.1 | −$9 |
  | S4. Writing first after 3 hours of quiet, not 2 | setting | −$1.9 (−$0.5 with C2) | −$8 |
  | S5. Agora's window by 3 hours, not 300 lines | setting | ≈ −$0.6 | ≈ −$3 |
  | Smaller ones and tests (§4) | mixed | up to −$4 | up to −$17 |

- **Recommendation:**
  - **C1 + C2 + S2** together save about $13.5 a week: **≈ $190 a month instead of ≈ $246 (−23%)**, with her answers
    to you untouched.
  - With S3, S4, S5 and the small ones added: **≈ $170 a month (−30%)**.

## 1. The month by week

| Week | Кіра | Her Pro answers (written first) | Per answer | Устина | Her Pro answers (written first) | Per answer |
|---|---|---|---|---|---|---|
| 11-08 … 14 | $59.64 | 440 (41) | $0.065 | $181.08 | 1,469 (54) | $0.055 |
| 11-15 … 21 | $43.21 | 262 (69) | $0.041 | $61.51 | 540 (89) | $0.039 |
| 11-22 … 28 | $13.86 | 70 (42) | $0.061 | $42.87 | 441 (51) | $0.041 |
| 11-29 … 12-05 | $22.39 | 100 (36) | $0.053 | $35.12 | 297 (49) | $0.045 |

How to read the table:
- **Her Pro answers:** her `private` and `private_nudge` calls on 3.1 Pro, with their recall rounds.
- **Per answer:** includes the messages she writes first, which cost more (§3).

What the fall comes from:
- **Your talk:** fewer answers. This is the largest part.
- **The cache (v7.5):** 41% of Кіра's answer prompt and 54% of Устина's now come from the cache, at a tenth of the
  price.
- **Her memory as Lumi's (v7.6):** Кіра's prompt fell from 29.1k to 20.6k tokens. Устина's rose from 19.9k to 22.8k,
  because her private canon grew from 4.0k to 5.7k tokens. Neither prompt carries the hourly talk summaries any more.
- **The scan:** it cost $3.3 and $8.2 a week on 11-12 and costs $0 now. Blocked calls last week: none of Кіра's, and 3
  of Устина's 514 on 3.1 Pro.
- **Agora:** her Agora answers run on 2.5 Flash (v7.6.1) instead of 3.1 Pro.

**Fixed costs.** Some spending no longer follows your talk: writing first, the talk summaries, the cache and the
background. That is about **$1.06 a day for Кіра** (a third of last week's bill, half of a quiet week's) and
**$1.82 a day for Устина**.

## 2. Last week by item

| Item | Кіра | Устина |
|---|---|---|
| Her answers to you: 3.1 Pro, `private` | $2.94 (64) | $10.25 (248) |
| Writing first: 3.1 Pro, `private_nudge` | $2.38 (36) | $3.23 (49) |
| The cache: `cache` (making and storage) | $0.69 (9 made) | $2.35 (25 made) |
| Talk summaries and their checks: 3.1 Pro, `talk_summary`, `talk_check`, `lumi_check` | $1.76 | $3.52 |
| The background on 2.5 Flash | $2.56 | $3.67 |
| … of it, her Agora answers (`reply`) | $1.03 (92) | $1.33 (123) |
| Кружечки: VEED Fabric 1.0 on fal, 480p, $0.08 a second | $7.64 (5, 96 s) | $3.01 (2, 38 s) |
| Photos: Nano Banana 2.1, ≈ $0.08 each | $3.39 (34 + 6 frames) | $4.01 (42 + 7 frames) |
| Clips: Omni Flash at 720p, ≈ $1.02 each | $1.02 (1) | $5.08 (5) |
| **Total** | **$22.39** | **$35.12** |
| Voice (ElevenLabs), the backup (NovelAI), hearing (Deepgram) | subscriptions | subscriptions |

## 3. One answer, one first message

|  | Кіра: answer | Кіра: writes first | Устина: answer | Устина: writes first |
|---|---|---|---|---|
| Prompt, tokens | 20,564 | 20,799 | 22,820 | 22,221 |
| From the cache | 41% | **0%** | 54% | **2%** |
| Input | $0.026 | $0.042 | $0.023 | $0.044 |
| Output: thinking at `low` and her text | 1,667 → $0.020 | 2,033 → $0.024 | 1,498 → $0.018 | 1,850 → $0.022 |
| **One call** | **$0.046** | **$0.066** | **$0.041** | **$0.066** |

Two findings:
- **Writing first costs 1.4–1.6× an answer.** She writes first after 2 hours of quiet (`PRIVATE_IDLE_S` 7200). The
  cache lives 1 hour (`GEMINI_CACHE_TTL_S` 3600), so a first message never finds one. Last week a third of Кіра's 3.1
  Pro calls were messages she wrote first.
- **The output is now 43–44% of an answer.** The cache cut the input, and `low` is 3.1 Pro's lowest thinking level.

**The cache's balance last week:**

| | Tokens read from the cache | Saved ($1.80 per 1M less) | Its cost (making + storage) | Net |
|---|---|---|---|---|
| Кіра | 538,142 | $0.97 | $0.69 | **+$0.28** |
| Устина | 3,089,808 | $5.56 | $2.35 | **+$3.21** |

Кіра's cache barely pays. You talk with her in short runs, and each run's cache is stored for up to an hour after the
last answer.

**The parts after the cache,** paid in full at every answer (Кіра / Устина, in tokens):
- her live window: 3.9k / 2.7k;
- her brief: 1.4k / 1.8k;
- her checklist: 1.2k / 1.3k;
- Agora today: 1.1k / 1.3k;
- the recall: 0.9k / 0.8k;
- thoughts, today, digest: under 0.6k each.

## 4. The options

### C1. Her talk summaries once a day, not every hour (code)

**Today.** In `lumi` mode (both companions since 11-14) her prompt shows the talk only as one-line gists by the day
and the week (`talk_gist`). Behind them, two calls on 3.1 Pro still run for every hour of talk:
- the hourly summary (`talk_summary`);
- its check (`talk_check`).

The day summary is written from those hours, and the gist from the day. Her `day_talk` tool also reads the day
summaries, but her recall tools (`recall` and `day_talk` together) ran in 0–0.3% of her answers last week.

**The change.** In `lumi` mode, skip the hours and write the day summary once, from the day's lines, on 3.1 Pro. The
code already does this for a day that no hours cover (`FINER` falls back to the lines).

**Saving:**

| | Today | After | Saving |
|---|---|---|---|
| Кіра | $1.70 a week | ≈ $0.3 | ≈ −$1.4 |
| Устина | $3.24 a week | ≈ $0.4 | ≈ −$2.9 |
| **Both** | | | **≈ −$4.3 a week, ≈ −$18 a month** |

**Work:** `periods_due` leaves out the `hour` level when her memory is `lumi`. A patch release.

**Risk:**
- **Back to `layered`:** a switch back writes the last 3 days' hours again, one period every 30 s, for about $1.
- **Blocks:** one day's lines block more often than one hour's. The existing halving of a blocked period handles
  that.

**Alternative:** keep the hours but write them on 2.5 Flash, and on 3.1 Pro only when Flash blocks, as the session
summary does since v5.22. That saves ≈ $4.5 a week, but Flash would write her memory, and you chose 3.1 Pro for it in
v5.20.

### C2. Writing first on Gemini 3 Flash (code and a test)

**The change.** A setting of its own for the model of the messages she writes first. Gemini 3 Flash costs $0.50 /
$3 per 1M tokens, against 3.1 Pro's $2 / $12.

**Saving.** A message written first costs ≈ $0.017 instead of $0.066:
- Кіра: −$1.8 a week;
- Устина: −$2.4 a week;
- **both: ≈ −$4.2 a week, ≈ −$18 a month.**

**Work:**
- the setting in the panel;
- 3 Flash's price in `PRICE_MODELS`, so Analytics shows it.

**Risk:** another model writes her opening line, both its voice and the topic she picks.

**Test:** a week on one companion, and you judge her first messages.

### S2. Кружечки only up to 15 seconds (setting)

**The change.** `VIDEO_NOTE_MAX_S` from 30 to 15. A voice answer longer than the cap already goes as a plain voice
message without the кружечок (`hold_voice_s`).

**Saving.** Last week's кружечки averaged 19 s, $1.53 each. At 15 s one costs at most $1.20, and the longer ones are
not made at all. The estimate is −40–60%: **≈ −$4–6 a week**. Measure it after a week in Analytics · Media.

**Risk:** fewer кружечки when she has more to say.

Кіра's day cap (`VIDEO_DAY_MAX` 5 by the panel) does not bind: she makes about 5 a week.

### S3. Устина's photos on fal (her Telegram command)

**The change.** `/photos fal`: Seedream 4 at $0.03 a photo instead of Nano Banana 2.1's ≈ $0.08.

**Saving.** For her 42 photos a week: **≈ −$2.1 a week, ≈ −$9 a month.**

**Risk:**
- **The look:** another model draws her.
- **Blocked photos:** fal's account authorization, which turns its safety checker off, is still outstanding. Until
  then a photo fal flags comes back black and is not sent.

Кіра has no fal switch, because her faces are not confirmed as generated.

### S4. Writing first after 3 hours of quiet (setting)

**The change.** `PRIVATE_IDLE_S` from 7200 to 10800.

**Saving.** About a third fewer first messages: **≈ −$1.9 a week**. With C2, which makes each one cheaper, only
≈ −$0.5.

**Risk:** she writes first less often.

### S5. Agora's window by the hour (setting)

**Today.** Her Agora answers on 2.5 Flash cost $2.36 a week. The history is 52% of that prompt: 18.6k tokens, the
whole 300-line window (`AGORA_HISTORY_HOURS` 0).

**The change.** `AGORA_HISTORY_HOURS` from 0 to 3.

**Saving.** ≈ −$0.6 a week, if 3 hours hold about half of the 300 lines.

You left this at 0 on 11-19 as your lever.

### Smaller ones

| Option | A week | Work and risk |
|---|---|---|
| Кіра's cache life from 1 hour to 15 minutes (`GEMINI_CACHE_TTL_S` 900); Устина's stays 1 hour | ≈ −$0.2–0.3 | A setting. Her runs of talk with gaps over 15 minutes remake the cache. |
| Her checklist into the cached start. It changes only when she adds or marks a plan. | ≈ −$0.6 | Code. The prompt order is a contract. |
| The background on 2.5 Flash-Lite ($0.10 / $0.40), as Lumi does | ≈ −$2.5 | A setting (`GEMINI_MODEL`) and its price, once every background kind is confirmed to take it. Her day memories, facts and today block would come from a weaker model. |
| The background on 3.1 Flash-Lite ($0.25 / $1.50) | ≈ −$0.8 | The same. One source reports it shuts down in May 2027. |

### To test before deciding

- **Thinking on her answers.** `low` is 3.1 Pro's lowest thinking level. Whether it honours a `thinking_budget` cap
  (say 512) is not verified.
  - If it does, the output of her answers and first messages halves: ≈ −$4 a week.
  - The test is 20 calls, ≈ $1.
- **A cheaper name for the same model.** A Google forum post reports lower prices under the `gemini-pro-latest`
  alias. If Google's pricing page confirms it, the change is one setting.
- **ElevenLabs** is a subscription, so the saving would be a smaller plan.
  - Last week all three voices together used ≈ 130k characters: Устина 80k, Кіра 40k, Гермес 10k. That is
    ≈ 0.56M a month.
  - The panel's cap is `VOICE_MONTHLY_CHARS` 1.8M. If 1.8M is your plan's quota, a smaller plan may do.

### Not recommended

| Option | Saving | Why not |
|---|---|---|
| Her answers on Gemini 3 Flash | ≈ −$10 a week | You judged her behaviour best on 3.1 Pro. On 2.5 Flash in Agora, Кіра repeated her own earlier lines (v9.2.1). |
| Her answers on Opus or Sonnet on the Max plan | ≈ −$19 a week of API | Tested in v7.3–7.4: she flirted less, and Claude's declines went to the backup. You went back to 3.1 Pro. |
| Flex for the background | ≈ −$2–3 a week | 11 of 20 Flex calls failed on 11-12. |
| Batch API for the background | ≈ −$2–3 a week before C1 | Answers come up to 24 hours later, and the background calls expect an answer at once. Much code for little. |
| Caching her live window too | ≈ $0 net | The window moves by 20 lines (`LIVE_WINDOW_BATCH`), and every move remakes the cache. |

## 5. Recommendation

1. **C1:** a patch release. It is the largest saving that changes nothing she says.
2. **S2:** a setting, now. Measure the кружечки after a week.
3. **C2:** with a week's test on one companion. Or S4 instead, if you would rather not change her model.
4. **S3:** if you accept Seedream's look for Устина.

| | A week | A month |
|---|---|---|
| Now | $57.5 | ≈ $246 |
| C1 + C2 + S2 | ≈ $44 | **≈ $190 (−23%)** |
| … with S3, S4, S5 and the small ones | ≈ $40 | ≈ $170 (−30%) |

Media then remain the largest part. The clips ($1.02 each on Omni Flash at 720p, its lowest resolution) and the
photos have no cheaper path in the code today, other than S3.

## Ahead: v11

v11 (the companions' inner life; v10 until 2026-12-08, when the Theatre moved before it) adds her state, feelings and open threads to every answer. To keep this bill:
- run its updates in the background on Flash;
- put its text in the cached start wherever it changes at most once an hour.

## Open questions

- Does 3.1 Pro honour a `thinking_budget` cap?
- Is `gemini-pro-latest` cheaper for the same model?
- What is the ElevenLabs plan's quota?
- How long are her кружечки one by one? Analytics shows only each day's sum of seconds, so S2's estimate is a range.

## Sources

- [Gemini Developer API pricing](https://ai.google.dev/gemini-api/docs/pricing) and the
  [Gemini 3.1 Pro preview model page](https://ai.google.dev/gemini-api/docs/models/gemini-3.1-pro-preview): 3.1 Pro at
  $2 / $12, cache $0.20, storage $4.50 per 1M tokens an hour.
- [Context caching](https://ai.google.dev/gemini-api/docs/generate-content/caching): explicit caches are billed for
  storage by their life.
- [Gemini API pricing, December 2026 overview](https://benchlm.ai/google/api-pricing) and
  [Google Gemini API pricing guide 2026](https://curlscape.com/blog/google-gemini-api-pricing-guide-2026): 3 Flash
  $0.50 / $3, 3.1 Flash-Lite $0.25 / $1.50.
- [VEED Fabric 1.0 on fal](https://fal.ai/models/veed/fabric-1.0): $0.08 a second at 480p, $0.15 at 720p.
- [Google AI Developers Forum: price difference with the same Pro model](https://discuss.ai.google.dev/t/why-price-difference-with-the-same-pro-model/143627).
