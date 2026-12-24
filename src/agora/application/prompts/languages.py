"""The game in which communities invent words: sending, reading and intercepting a message."""

from collections.abc import Sequence
from dataclasses import dataclass

from agora.application.ports import Prompt
from agora.application.prompts.common import (
    TEXT,
    THOUGHT,
    agent_prompt,
    object_schema,
    parse_object,
    text_field,
)
from agora.domain.entities import Agent
from agora.domain.languages import MESSAGE_LENGTH, Word, clean_message, tokens

MAX_NEW_WORDS = 3
WORDS_IN_CHAT = 20


@dataclass(frozen=True)
class Coded:
    thought: str
    message: str
    words: Sequence[tuple[str, str]]  # each new word and what it means


def sending_prompt(
    agent: Agent,
    community: str,
    rival: str,
    receiver: str,
    scene: str,
    options: Sequence[str],
    words: Sequence[Word],
    exposed: frozenset[str],
) -> Prompt:
    user = f"""\
Your community, "{community}", is at odds with "{rival}", which reads every message you send. \
Between yourselves you use words of your own.

{_dictionary(words, exposed, rival)}

You must tell {receiver} which of these scenes is the right one:
{_numbered(options)}

The right one is: {scene}. {receiver} sees the same list and your dictionary, but not the answer. \
"{rival}" sees the list and your message, but not the dictionary.

Reuse words from the dictionary for what they already say, combining them. Where one is missing, \
or "{rival}" already knows it, invent another: a word that exists in no language, short, and \
useful again in other scenes. Never use ordinary words, "{rival}" would understand them.

Answer in JSON:
- thought: {THOUGHT}
- message: at most {MESSAGE_LENGTH} characters, only words of your language
- words: up to {MAX_NEW_WORDS} words you have just invented, each with its meaning, for your \
community to learn later; empty if there are none. One word says one thing: who, what or where"""
    new_word = object_schema(word=TEXT, meaning=TEXT)
    schema = object_schema(
        thought=TEXT,
        message={"type": "string", "maxLength": MESSAGE_LENGTH},
        words={"type": "array", "maxItems": MAX_NEW_WORDS, "items": new_word},
    )
    return agent_prompt(agent, user, max_tokens=260, json_schema=schema)


def parse_sending(raw: str) -> Coded:
    """Only keeps words that are in the message: the others would be noise in the dictionary."""
    data = parse_object(raw)
    message = clean_message(text_field(data, "message", 200))
    used = set(tokens(message))
    notes = data.get("words")
    words = []
    for note in notes if isinstance(notes, list) else []:
        fields = {key[2:]: value for key, value in note.items()} if isinstance(note, dict) else {}
        word = " ".join(tokens(text_field(fields, "word", 60)))
        meaning = text_field(fields, "meaning", 80)
        if word in used and meaning:
            words.append((word, meaning))
    return Coded(text_field(data, "thought", 400), message, words)


def reading_prompt(
    agent: Agent,
    community: str,
    sender: str,
    message: str,
    options: Sequence[str],
    words: Sequence[Word],
) -> Prompt:
    user = f"""\
Your community, "{community}", has words of its own.

{_dictionary(words)}

{sender}, a member like you, has just sent you: "{message}"

It says which of these scenes is the right one:
{_numbered(options)}

{_ANSWER}"""
    return _guess(agent, user, len(options))


def intercepting_prompt(
    agent: Agent,
    community: str,
    rival: str,
    message: str,
    options: Sequence[str],
    past: Sequence[tuple[str, str, bool]],
) -> Prompt:
    """`past` holds earlier messages, what was made of them and whether that was right."""
    seen = "\n".join(
        f'- "{text}": you took it for "{guess}", and were {"right" if right else "wrong"}'
        for text, guess, right in past
    )
    user = f"""\
Your community, "{community}", is at odds with "{rival}", whose members write to each other in \
words they invented. You have intercepted a message: "{message}"

Earlier ones your community intercepted:
{seen or "(none)"}

The message says which of these scenes is the right one:
{_numbered(options)}

Look for words that repeat, parts that resemble ordinary words, and the order. {_ANSWER}"""
    return _guess(agent, user, len(options))


def parse_guess(raw: str) -> int | None:
    """The position in the list, from zero."""
    number = parse_object(raw).get("scene")
    return number - 1 if isinstance(number, int) and number > 0 else None


def chat_words(words: Sequence[Word], rival: str) -> str:
    """For the private chat of the community, where the language can come out of the game."""
    if not words:
        return ""
    known = "; ".join(f"{w.word} = {w.meaning}" for w in words[-WORDS_IN_CHAT:])
    return f"""\
Your community has words of its own, which "{rival}" must not understand: {known}. Use them if \
they come naturally, and stretch them to say other things.

"""


_ANSWER = """\
Answer in JSON:
- thought: what each word seems to say, in up to 25 words
- scene: the number of the scene"""


def _guess(agent: Agent, user: str, count: int) -> Prompt:
    number = {"type": "integer", "enum": list(range(1, count + 1))}
    schema = object_schema(thought=TEXT, scene=number)
    # Reading is not the moment to be creative.
    return agent_prompt(agent, user, max_tokens=320, temperature=0.3, json_schema=schema)


def _numbered(options: Sequence[str]) -> str:
    return "\n".join(f"{i}. {option}" for i, option in enumerate(options, 1))


def _dictionary(
    words: Sequence[Word], exposed: frozenset[str] = frozenset(), rival: str = ""
) -> str:
    entries = [
        f"- {w.word}: {w.meaning}"
        + (f' ("{rival}" may already know it)' if w.word in exposed else "")
        for w in words
    ]
    return "Your dictionary:\n" + ("\n".join(entries) or "(empty: nobody has invented any yet)")
