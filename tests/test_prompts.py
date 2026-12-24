import json
import random
import re

import pytest
from conftest import profile

from agora.application.prompts import anthropologist, common, inner_life, society
from agora.application.prompts import turn as prompts
from agora.application.prompts.turn import View
from agora.domain.actions import Action
from agora.domain.entities import Agent, Post, Topic, Verbosity

AGENT = Agent(1, profile("Rosa", memory="- I fought with Theo."), True, 0, None)
TOPIC = Topic(7, "Jealousy", 2, "Theo", 2, 0)
VIEW = View([TOPIC], {7: 0.5}, [TOPIC], [], [], None, None)


def parse(data):
    return prompts.parse_decision(json.dumps(data), [TOPIC], random.Random())


def test_system_prompt_carries_persona_rules_and_memory():
    system = prompts.discussion_prompt(AGENT, [], None, Verbosity.SHORT).system
    assert "Rosa, 30 years old" in system
    assert common.HOUSE_RULES in system
    assert "I fought with Theo" in system


def test_schemas_keep_their_order_when_sorted_alphabetically():
    """Ollama generates the fields in alphabetical order."""
    schema = common.object_schema(thought=common.TEXT, query=common.TEXT, progress=common.TEXT)
    assert list(schema["properties"]) == sorted(schema["properties"])
    raw = json.dumps(dict.fromkeys(schema["properties"], "x"))
    assert list(common.parse_object(raw)) == ["thought", "query", "progress"]


def test_decision_only_offers_what_is_allowed():
    allowed = frozenset({Action.REPLY, Action.PASS})
    schema = prompts.decision_prompt(AGENT, VIEW, allowed, random.Random(1)).json_schema[
        "properties"
    ]
    assert {name[2:] for name in schema} == {
        "mood",
        "wish_1",
        "wish_2",
        "wish_3",
        "topic",
    }
    assert set(schema["b_wish_1"]["enum"]) == {"reply", "stay_quiet"}
    assert schema["e_topic"]["enum"] == [7]


@pytest.mark.parametrize("raw", ["", "[]", "{}", '{"a_topic": 99, "b_wish_1": "x"}'])
def test_bad_decisions_become_no_desire_and_a_valid_topic(raw):
    decision = prompts.parse_decision(raw, [TOPIC], random.Random())
    assert not decision.desires and decision.topic == TOPIC


def test_ranked_desires_weigh_less_down_the_list():
    ranked = {"b_wish_1": "stay_quiet", "c_wish_2": "stay_quiet", "d_wish_3": "reply"}
    assert parse(ranked).desires == {Action.PASS: 1.0, Action.REPLY: 0.35}


def test_long_transcripts_keep_the_first_post_and_the_latest():
    posts = [Post("Theo", f"post {i}.", 0) for i in range(30)]
    text = prompts.reply_prompt(AGENT, TOPIC, posts, None, Verbosity.LINE, random.Random()).user
    assert "post 0." in text and "post 29." in text
    assert "post 5." not in text


@pytest.mark.parametrize(
    ("raw", "clean"),
    [
        ("[Rosa (you)]\nHi.", "Hi."),
        ("**Rosa:** Hi.", "Hi."),
        ("Rosa: Hi.", "Hi."),
        ("Rosa is my name.", "Rosa is my name."),
        ("**Rosa** is a flower.", "**Rosa** is a flower."),
    ],
)
def test_only_signatures_are_removed(raw, clean):
    assert common.clean_signature(raw, "Rosa") == clean


def test_partial_json_never_shows_anything_that_changes_later():
    text = 'Disse "não" \\ e\nsaiu 😀 ção'
    raw = json.dumps({"a_thought": "Hm.", "b_text": text})
    seen = ""
    for end in range(len(raw) + 1):
        now = common.partial_field(raw[:end], "text")
        assert now.startswith(seen) and text.startswith(now)
        seen = now
    assert seen == text


def test_cut_answers_are_recovered_up_to_the_last_sentence():
    writing = common.parse_writing('{"a_thought": "Hm.", "b_text": "One. Two! And the th', "Rosa")
    assert (writing.thought, writing.text) == ("Hm.", "One. Two!")


def test_invites_are_only_accepted_explicitly():
    assert society.parse_answer('{"a_decision": "join"}').accepted
    assert not society.parse_answer('{"a_decision": "refuse"}').accepted
    assert not society.parse_answer("{}").accepted


def test_reflection_requires_a_real_change():
    change = {
        "change": "I lost my faith.",
        "persona": "Faithless.",
        "crack": "Theo.",
    }
    assert inner_life.parse_reflection(json.dumps(change)).persona == "Faithless."
    for broken in ({"persona": ""}, {"change": ""}):
        assert inner_life.parse_reflection(json.dumps({**change, **broken})) is None
    assert inner_life.parse_reflection('{ "persona": "cort') is None


def test_created_agents_must_be_valid_adults():
    data = {"name": "Lia", "age": 44, "persona": "Cynical."}
    assert inner_life.parse_creation(json.dumps(data)).name == "Lia"
    for broken in ({"age": 17}, {"age": "x"}, {"name": ""}, {"persona": ""}):
        assert inner_life.parse_creation(json.dumps({**data, **broken})) is None


def test_records_are_split_without_cutting_or_losing_entries():
    entries = [str(i) * 40 for i in range(10)]
    parts = anthropologist.split_entries(entries, 100)
    assert "\n\n".join(parts) == "\n\n".join(entries)
    assert all(len(part) <= 100 for part in parts)


def test_agent_only_chooses_length_when_free():
    def fields(**kwargs):
        prompt = prompts.decision_prompt(AGENT, VIEW, frozenset({Action.REPLY}), random, **kwargs)
        return {re.sub("^._", "", k): v for k, v in prompt.json_schema["properties"].items()}

    assert "length" not in fields()
    assert "long" in fields(choose_length=True)["length"]["enum"]
    assert parse({"length": "long"}).length is Verbosity.LONG
    assert parse({"length": "?"}).length is Verbosity.SHORT


@pytest.mark.parametrize(
    ("text", "complete"),
    [
        ("One. Two! And the th", "One. Two!"),
        ('He said "no." And th', 'He said "no."'),
        ("no end at all", "no end at all"),
        ("It costs 3.50 and", "It costs 3.50 and"),
    ],
)
def test_truncated_text_ends_at_a_sentence(text, complete):
    assert common.complete_sentences(text) == complete
