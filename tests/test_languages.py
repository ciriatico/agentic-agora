import random
from dataclasses import replace

import pytest
from conftest import until

from agora.application.prompts.languages import parse_guess, parse_sending
from agora.application.turn.code_game import can_play
from agora.domain.communities import Role
from agora.domain.energy import START, Mode
from agora.domain.entities import ForumError, ValidationError
from agora.domain.languages import (
    GENERATION,
    MESSAGE_LENGTH,
    OPTIONS,
    SCENES,
    Pace,
    Round,
    Scene,
    Word,
    clean_message,
    exposed_words,
    generations,
    options_for,
    regularity,
    unused_words,
)


def played(message="ka", scene=SCENES[0], right=True, cracked=False, at=0.0):
    other = SCENES[-1]
    guess, stolen = (scene if right else other), (scene if cracked else other)
    return Round(1, 1, "Ana", "Bia", "Caio", message, scene, guess, stolen, "", at)


def test_no_option_gives_the_scene_away():
    for seed in range(20):
        options = options_for(SCENES[seed], random.Random(seed))
        assert SCENES[seed] in options and len(set(options)) == OPTIONS
        for part in zip(*(o.parts for o in options), strict=True):
            assert all(part.count(value) == OPTIONS / 2 for value in part)


def test_messages_fit_the_limit():
    assert clean_message(' "Ka  lo" ') == "Ka lo"
    assert clean_message("kalo mirus " * 5) == "kalo mirus kalo mirus"
    assert len(clean_message("k" * 99)) == MESSAGE_LENGTH


def test_only_new_words_that_were_sent_enter_the_dictionary():
    raw = """{"a_thought": "Hm.", "b_message": "Vun korp", "c_words": [
        {"a_word": "VUN", "b_meaning": "the poet"}, {"a_word": "zol", "b_meaning": "waits"},
        {"a_word": "korp", "b_meaning": ""}, 3]}"""
    coded = parse_sending(raw)
    assert (coded.message, list(coded.words)) == ("Vun korp", [("vun", "the poet")])
    assert parse_sending("nonsense").message == ""
    assert [parse_guess(f'{{"b_scene": {n}}}') for n in ("3", "0", '"x"')] == [2, None, None]


def test_what_a_generation_does_not_use_is_forgotten():
    words = [Word("ka", "the poet", "Ana", 0), Word("lo", "waits", "Ana", 0)]
    rounds = [played("Ka mi")] * GENERATION
    assert unused_words(words, rounds) == ["lo"]
    assert unused_words(words, rounds[:-1]) == []
    assert exposed_words([played("ka"), played("lo mi", cracked=True)]) == {"lo", "mi"}


def test_a_language_with_a_grammar_is_regular():
    who, does, where = ("ka", "lo", "mi", "tu"), ("ba", "de", "fi", "go"), ("ra", "se", "xi", "pu")
    grammar = [played(f"{who[s.who]} {does[s.does]} {where[s.where]}", s) for s in SCENES[::5]]
    score = regularity(grammar)
    assert score is not None and score > 0.9
    messages = [r.message for r in grammar]
    random.Random(1).shuffle(messages)
    codes = [replace(r, message=m) for r, m in zip(grammar, messages, strict=True)]
    shuffled = regularity(codes)
    assert shuffled is not None and abs(shuffled) < 0.4
    assert regularity(grammar[:3]) is None
    assert regularity([replace(r, message="ka") for r in grammar]) is None


def test_measures_by_generation():
    rounds = [played(at=float(i), right=i < 5, cracked=i == 0) for i in range(GENERATION + 1)]
    words = [Word("ka", "", "Ana", 0), Word("lo", "", "Ana", GENERATION)]
    first, second = generations(rounds, words)
    assert (first.understood, first.cracked, first.born) == (0.5, 0.1, 1)
    assert (second.number, second.rounds, second.born) == (2, 1, 1)
    assert generations([], []) == []


@pytest.fixture
def game(forum):
    """Two communities at odds, with two members each."""
    ids = [forum.add(name).id for name in ("Ana", "Bia", "Caio", "Duda")]
    one = forum.service.create_community("One", "Plot.", {ids[0]: Role.ADMIN, ids[1]: Role.MEMBER})
    two = forum.service.create_community("Two", "Spy.", {ids[2]: Role.ADMIN, ids[3]: Role.MEMBER})
    forum.service.set_rivalry(Pace.ONLY, [one, two])
    forum.model.answers |= {
        "message": "vun korp",
        "words": [{"a_word": "vun", "b_meaning": "the poet"}],
        "scene": 1,
    }
    forum.one, forum.two, forum.ids = one, two, ids
    forum.play = forum.service._game.play
    return forum


async def test_a_round_is_sent_read_and_intercepted(game):
    await game.play()
    sending, reading, intercepting = game.model.prompts
    assert "The right one is" in sending.user
    assert "The right one is" not in reading.user + intercepting.user
    assert "vun korp" in reading.user and "vun korp" in intercepting.user
    [sent] = game.storage.languages.rounds(game.one)
    assert {sent.sender, sent.receiver} == {"Ana", "Bia"} and sent.rival in {"Caio", "Duda"}
    assert sent.message == "vun korp"

    game.model.prompts.clear()
    await game.play()  # now it is the turn of the other community
    assert game.storage.languages.counts() == {game.one: 1, game.two: 1}
    assert "empty: nobody" in game.model.prompts[0].user

    game.model.prompts.clear()
    await game.play()
    sending, reading, intercepting = game.model.prompts
    assert "vun: the poet" in sending.user and "vun: the poet" in reading.user
    assert "the poet\n" not in intercepting.user.split("Earlier")[1].split("The message")[0]


async def test_the_language_reaches_the_private_chat(game):
    await game.play()
    game.model.wants("chat")
    game.model.prompts.clear()
    await game.act(game.storage.agents.get(game.ids[0]))
    assert any("vun = the poet" in p.user for p in game.model.prompts)
    game.model.answers["text"] = "The vun is late."
    await game.act(game.storage.agents.get(game.ids[1]))
    [life] = game.service.language(game.one).words
    assert (life.uses, life.users, life.outside, life.invented) == (1, 1, 1, True)


async def test_a_competition_pays_for_messages_that_arrive(game):
    game.service.set_mode(Mode.COMPETITIVE)
    await game.play()
    [sent] = game.storage.languages.rounds(game.one)
    left = sum(game.storage.agents.get(id).energy for id in game.ids) - 4 * START
    assert left == (1 if sent.cracked else 2 if sent.understood else 0)


async def test_unused_words_are_forgotten_and_can_come_back(game):
    game.storage.languages.learn(game.one, "old", "the judge", "Ana", 0)
    while game.storage.languages.counts().get(game.one, 0) < GENERATION:
        await game.play()
    old = game.storage.languages.words(game.one)[0]
    assert old.word == "old" and old.forgotten_at is not None
    game.storage.languages.learn(game.one, "old", "the widow", "Bia", 9)
    old = game.storage.languages.words(game.one)[0]
    assert (old.meaning, old.forgotten_at) == ("the widow", None)


async def test_the_game_takes_turns_with_the_forum(game):
    game.service.set_rivalry(Pace.ALONGSIDE, [game.one, game.two])
    due = []
    for _ in range(6):
        due.append(game.engine._is_time_for_a_round())
        game.engine._turns_since_round = 0 if due[-1] else game.engine._turns_since_round + 1
    assert due == [False, False, True, False, False, True]
    game.service.set_rivalry(Pace.OFF, [])
    assert not game.engine._is_time_for_a_round()
    assert len(game.storage.languages.rivals()) == 2  # the languages stay


async def test_the_engine_plays(game, running):
    game.engine.set_running(True)
    await until(lambda: len(game.storage.languages.counts()) == 2)
    game.engine.set_running(False)


def test_who_can_play(forum):
    a, b, c = (forum.add(name).id for name in ("Ana", "Bia", "Caio"))
    one = forum.service.create_community("One", "Plot.", {a: Role.ADMIN, b: Role.MEMBER})
    two = forum.service.create_community("Two", "Spy.", {b: Role.ADMIN, c: Role.MEMBER})
    with pytest.raises(ValidationError, match="two active members"):
        forum.service.set_rivalry(Pace.ONLY, [one, two])
    with pytest.raises(ValidationError, match="different"):
        forum.service.set_rivalry(Pace.ONLY, [one, one])
    assert not can_play(forum.service._game.sides())


async def test_deleting_a_community_ends_the_game(game):
    await game.play()
    game.service.delete_community(game.one)
    assert game.storage.languages.counts() == {}
    assert not game.engine._is_time_for_a_round()
    with pytest.raises(ForumError):
        game.service.language(game.one)


def test_scenes_survive_storage():
    assert all(Scene.parse(str(scene)) == scene for scene in SCENES)
    assert Scene.parse("") is None
