"""9.2.3 (C2 of docs/companions-cost-2026-12.md; the owner, 2026-12-07: «виконай з документу всі рекомендації») — the
lines a companion writes first on a Gemini model of their own (`PRIVATE_NUDGE_MODEL`, a live switch), whatever her
answer switch; her answers to him stay on hers, and a line written first on its own model never makes or reads her
cache (the SDK and the responders faked; made-up lines only)."""

import asyncio

from agents.answers import SwitchedResponder
from agents.llm import THINKING_MODELS
from agents.responder import Turn
from agents.settings import BY_NAME, LIVE, concerns, validate
from tests.test_agora_model import Models, Says, ask
from tests.test_gemini_cache import Caches, gemini
from tests.test_settings import ROOM

FLASH = "gemini-3-flash-preview"


def test_her_lines_written_first_go_on_their_own_model_and_her_answers_on_hers():
    models = Models()
    g = gemini(models=models)
    own = [FLASH]
    g.nudge_model = lambda: own[0]
    assert ask(g, "private_nudge")[0] == "Привіт!" and ask(g, "private")[0] == "Привіт!"
    assert models.models == [FLASH, "gemini-3.1-pro-preview"]
    own[0] = ""                                                                    # unset: as her answers
    ask(g, "private_nudge")
    assert models.models[-1] == "gemini-3.1-pro-preview"


def test_a_switch_that_cannot_be_read_is_unset():
    models = Models()
    g = gemini(models=models)

    def broken():
        raise OSError("settings")
    g.nudge_model = broken
    ask(g, "private_nudge")
    assert models.models == ["gemini-3.1-pro-preview"]


def test_a_line_written_first_on_its_own_model_never_makes_her_cache_and_on_hers_it_still_may():
    caches, models = Caches(), Models()
    g = gemini(caches, models)
    g.nudge_model = lambda: FLASH
    for _ in range(3):
        ask(g, "private_nudge")
    assert caches.made == [] and g.cache.held("private") is None
    g.nudge_model = lambda: ""
    for _ in range(3):
        ask(g, "private_nudge")
    assert caches.made                                                             # as before 9.2.3


def test_three_flash_thinks_by_a_level():
    assert FLASH in THINKING_MODELS


def test_the_switch_sends_a_line_written_first_to_gemini_whatever_her_choice_when_its_model_is_set():
    base, sonnet = Says("gemini"), Says("sonnet")
    on = [True]
    switch = SwitchedResponder(lambda: "api-sonnet", {"api-sonnet": sonnet}, base, nudge_on_base=lambda: on[0])
    turn = lambda kind: Turn([], "Інструкція.", 400, kind)
    assert asyncio.run(switch.respond(turn("private_nudge"))).text == "gemini"
    assert asyncio.run(switch.respond(turn("private"))).text == "sonnet"
    on[0] = False
    assert asyncio.run(switch.respond(turn("private_nudge"))).text == "sonnet"     # unset: the switch's


def test_the_setting_is_a_companions_own_live_switch():
    s = BY_NAME["PRIVATE_NUDGE_MODEL"]
    assert s.default == "" and s.choices == ("", FLASH) and "PRIVATE_NUDGE_MODEL" in LIVE
    assert validate("PRIVATE_NUDGE_MODEL", FLASH) == (FLASH, None)
    assert validate("PRIVATE_NUDGE_MODEL", "gemini-3.1-pro-preview")[0] is None
    assert {n for n, m in ROOM.items() if concerns(s, m)} == {n for n, m in ROOM.items() if m.can("private")}
