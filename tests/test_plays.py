"""v10.1 (AGORA-287) — the play file, an actor's card, the character names, the checks and the run state
(`agents/plays.py`). Made-up plays only; the canon is never read."""

import json

import pytest

from agents.plays import (
    PlayError,
    actor_card,
    check_play,
    load_play,
    load_run,
    parse_play,
    play_cap,
    running_play,
    stage_names,
)

PLAY = """# Ключ від горища
Джерела: вигадане оповідання — хребет
Місце: Львів, Замарстинів, листопад
Статус: approved

## Ядро
Ключ украв сусід знизу; доказ — пилюка на рукаві.

## Персонажі
- ada → Соломія, бібліотекарка, що все помічає; імена: соломія, соломіє, пані соломіє
- bruno → Остап, 40, двірник; імена: остап, остапе, пане остапе
- lili → Віра, сусідка зверху; імена: віра, віро

## Епізодичні
Клод: листоноша, сусід знизу (у спогадах)

## Акти
### 1. Пропажа · 3–5
Мета: ключа немає. Має статися: сварка.
### 2. Слід · 4–6
Мета: доказ. Має статися: пилюка.
"""


def test_the_play_file_is_read_whole():
    play = parse_play(PLAY, "2026-12-08-klyuch")
    assert (play.id, play.title, play.status) == ("2026-12-08-klyuch", "Ключ від горища", "approved")
    assert play.sources.startswith("вигадане") and play.place.startswith("Львів")
    assert play.actors == ("ada", "bruno", "lili")
    assert play.role("bruno").name == "Остап" and play.role("bruno").description == "40, двірник"
    assert play.minors == ("листоноша", "сусід знизу")
    assert [(a.n, a.title, a.low, a.high) for a in play.acts] == [(1, "Пропажа", 3, 5), (2, "Слід", 4, 6)]
    assert play.acts[0].body.startswith("Мета: ключа немає")
    assert "пилюка на рукаві" in play.core


@pytest.mark.parametrize("change,reason", [
    (lambda t: t.replace("# Ключ від горища\n", ""), "no title"),
    (lambda t: t.replace("Статус: approved", "Статус: maybe"), "unknown status"),
    (lambda t: t.replace("Статус: approved\n", ""), "no status"),
    (lambda t: t.replace("## Ядро\nКлюч украв сусід знизу; доказ — пилюка на рукаві.\n", "## Ядро\n"),
     "missing section: Ядро"),
    (lambda t: t.split("## Акти")[0], "missing section: Акти"),
    (lambda t: t.replace("- ada → Соломія", "- ada Соломія"), "role line"),
    (lambda t: t.replace("- bruno → Остап", "- ada → Остап"), "two roles"),
    (lambda t: t.replace("### 1. Пропажа · 3–5", "### Пропажа"), "act heading"),
    (lambda t: t.replace("· 3–5", "· 5–3"), "backwards"),
    (lambda t: t.replace("## Епізодичні", "## Таємниці"), "unknown section"),
])
def test_a_malformed_file_is_refused_with_its_reason(change, reason):
    with pytest.raises(PlayError, match=reason):
        parse_play(change(PLAY))


def test_a_play_with_no_actor_is_refused():
    lines = [line for line in PLAY.splitlines() if not line.startswith("- ")]
    with pytest.raises(PlayError, match="missing section: Персонажі|no actor"):
        parse_play("\n".join(lines))


def test_an_actors_card_is_its_own_line_alone():
    play = parse_play(PLAY)
    card = actor_card(play, "ada")
    assert card == "Соломія, бібліотекарка, що все помічає"
    for secret in ("Ядро", "Акти", "Джерела", "вигадане", "пилюка", "сусід знизу", "Остап", "Віра", "Мета"):
        assert secret not in card
    assert actor_card(play, "kit") is None


def test_the_character_names_by_actor():
    assert stage_names(parse_play(PLAY)) == {
        "ada": ("соломія", "соломіє", "пані соломіє"),
        "bruno": ("остап", "остапе", "пане остапе"),
        "lili": ("віра", "віро"),
    }


def test_a_fine_play_has_no_problems_and_the_cap_is_per_actor():
    play = parse_play(PLAY)
    assert play_cap(play, 120) == 360
    assert check_play(play, 120) == []


def test_the_problems_are_named():
    play = parse_play(PLAY.replace("імена: віра, віро", "імена: віра, остап")
                      .replace("бібліотекарка, що все помічає;", ";")
                      .replace("### 2. Слід", "### 3. Слід"))
    problems = check_play(play, 1)
    assert any("ada: the role has no description" in p for p in problems)
    assert any("a name form of two actors" in p for p in problems)
    assert any("numbered" in p for p in problems)
    assert any("over the play's cap of 3" in p for p in problems)


def test_a_role_named_like_a_minor_character_is_a_problem():
    play = parse_play(PLAY.replace("імена: віра, віро", "імена: віра, листоноша"))
    assert any("minor character" in p for p in check_play(play, 120))


def _run(folder, play_id, status, started_ms):
    (folder / f"{play_id}.run.json").write_text(json.dumps(
        {"play": play_id, "status": status, "act": 1, "acts": [], "mutations": [], "started_ms": started_ms,
         "ended_ms": None, "lines": 0}), encoding="utf-8")


def test_the_run_state_is_read_and_a_broken_one_is_no_run(tmp_path):
    _run(tmp_path, "a", "running", 1000)
    run = load_run(tmp_path / "a.run.json")
    assert (run.play, run.status, run.act, run.started_ms, run.ended_ms) == ("a", "running", 1, 1000, None)
    (tmp_path / "b.run.json").write_text("{not json", encoding="utf-8")
    (tmp_path / "c.run.json").write_text(json.dumps({"play": "c", "status": "dancing"}), encoding="utf-8")
    assert load_run(tmp_path / "b.run.json") is None and load_run(tmp_path / "c.run.json") is None
    assert load_run(tmp_path / "missing.run.json") is None


def test_the_running_play_is_the_newest_running_one_with_its_file(tmp_path):
    state, canon = tmp_path / "state", tmp_path / "canon"
    state.mkdir()
    canon.mkdir()
    assert running_play(state, canon) is None
    _run(state, "old", "done", 1000)
    _run(state, "new", "running", 3000)
    _run(state, "mid", "running", 2000)
    assert running_play(state, canon) is None                        # its file is missing: no play
    (canon / "new.md").write_text(PLAY, encoding="utf-8")
    (state / "new.md").write_text(PLAY.replace("Ключ від горища", "Інша"), encoding="utf-8")
    run, play = running_play(state, canon)
    assert (run.play, play.id, play.title) == ("new", "new", "Ключ від горища")  # the canon's before state/plays
    (canon / "new.md").unlink()
    assert running_play(state, canon)[1].title == "Інша"                    # Hermes's, from v10.5
    _run(state, "new", "stopped", 3000)
    assert running_play(state, canon) is None                        # `mid` has no file


def test_a_malformed_running_play_is_no_play_and_logs_only_its_id(tmp_path, caplog):
    (tmp_path / "x.md").write_text(PLAY.replace("Статус: approved", "Статус: maybe"), encoding="utf-8")
    _run(tmp_path, "x", "running", 1)
    with caplog.at_level("INFO"):
        assert running_play(tmp_path, tmp_path) is None
    assert "x" in caplog.text and "Ключ" not in caplog.text and "Соломія" not in caplog.text


@pytest.mark.parametrize("change,secret", [
    (lambda t: t.replace("## Епізодичні", "## Таємна вежа"), "Таємна вежа"),
    (lambda t: t.replace("Статус: approved", "Статус: шепіт"), "шепіт"),
])
def test_a_malformed_plays_reason_in_the_log_holds_none_of_its_text(tmp_path, caplog, change, secret):
    """Code review v10.1 #5: a play is private canon — a heading or a status of the file never reaches the log, only
    its id and the kind of the problem."""
    (tmp_path / "y.md").write_text(change(PLAY), encoding="utf-8")
    with caplog.at_level("INFO"):
        assert load_play("y", tmp_path, tmp_path) is None
    assert "y cannot be read" in caplog.text and secret not in caplog.text


def test_a_play_is_parsed_again_only_when_its_file_changes(tmp_path):
    path = tmp_path / "p.md"
    path.write_text(PLAY, encoding="utf-8")
    first = load_play("p", tmp_path, tmp_path)
    assert load_play("p", tmp_path, tmp_path) is first
    path.write_text(PLAY.replace("Ключ від горища", "Новий ключ"), encoding="utf-8")
    import os
    os.utime(path, ns=(path.stat().st_atime_ns, path.stat().st_mtime_ns + 1_000_000))
    assert load_play("p", tmp_path, tmp_path).title == "Новий ключ"
