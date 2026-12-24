import ast
import re
from pathlib import Path

import httpx

import agora
from agora.application.default_goals import default_goals
from agora.application.toolbox import ForumSearch
from agora.application.translation import PORTUGUESE, explain, translate
from agora.domain.entities import Language, ValidationError
from agora.infrastructure.web_tools import web_tools

TOOLS = [ForumSearch.info, *(tool.info for tool in web_tools(httpx.AsyncClient(), "", "me"))]
SOURCE = Path(agora.__file__).parent


def templates():
    """Every literal text the code shows to the user."""
    for path in SOURCE.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if not isinstance(node, ast.Call):
                continue
            name = getattr(node.func, "attr", getattr(node.func, "id", ""))
            if name in {"say", "_say"} or name.endswith("Error"):
                yield from _literals(node.args[:1])
            elif name == "required_text":
                yield from _literals(node.args[1:2])


def _literals(nodes):
    for node in nodes:
        for part in (node.body, node.orelse) if isinstance(node, ast.IfExp) else (node,):
            if isinstance(part, ast.Constant) and isinstance(part.value, str):
                yield part.value


def test_every_text_has_a_translation_with_the_same_fields():
    used = set(templates())
    assert len(used) > 60
    assert used <= PORTUGUESE.keys()
    for english, portuguese in PORTUGUESE.items():
        fields = re.compile(r"{\w+}")
        assert sorted(fields.findall(english)) == sorted(fields.findall(portuguese)), english


def test_errors_are_translated_with_their_terms():
    error = ValidationError("Fill in {label}.", label="the title")
    assert explain(Language.ENGLISH, error) == str(error) == "Fill in the title."
    assert explain(Language.PORTUGUESE, error) == "Preencha o título."


def test_braces_in_the_values_are_left_alone():
    text = translate(Language.PORTUGUESE, "Question: {question}", question="{x}")
    assert text == "Pergunta: {x}"


def test_the_first_goals_are_translated():
    english, portuguese = map(default_goals, (Language.ENGLISH, Language.PORTUGUESE))
    for one, other in zip(english, portuguese, strict=True):
        assert one.name != other.name and one.description != other.description
        assert one.favors == other.favors


def test_every_text_of_the_page_has_a_translation():
    static = SOURCE / "web" / "static"
    literal = r"""(?:'([^']+)'|"([^"]+)")"""
    entries = re.findall(
        rf"^  {literal}: {literal},$", (static / "scripts/pt.js").read_text(), re.M
    )
    dictionary = {a or b: c or d for a, b, c, d in entries}
    used = {tool.label for tool in TOOLS} | {tool.description for tool in TOOLS}
    for path in (static / "scripts").glob("*.js"):
        code = path.read_text()
        used |= {a or b for a, b in re.findall(rf"\bt\({literal}", code)}
        used |= {a or b for a, b in re.findall(rf"(?:label|empty): {literal}", code)}
        for word in re.findall(r"plural\([^()]+, '([^']+)'\)", code):
            used |= {word, f"{word}s"}
    page = (static / "index.html").read_text().split("</header>")[1]
    used |= {text.strip() for text in re.findall(r">([^<>]+)<", page) if text.strip()}
    used |= set(re.findall(r'(?:placeholder|aria-label)="([^"]+)"', page))
    assert len(used) > 150
    assert used <= dictionary.keys()
    for english, portuguese in dictionary.items():
        assert set(re.findall(r"{\w+}", english)) == set(re.findall(r"{\w+}", portuguese))


async def test_agents_are_told_which_language_to_write_in(forum):
    ana = forum.add()
    await forum.act(ana)
    assert all("Write everything in English" in p.system for p in forum.model.prompts)
    forum.model.prompts.clear()
    forum.service.set_language(Language.PORTUGUESE)
    forum.service.open_topic("T", "Oi")
    await forum.act(ana)
    assert all("in Brazilian Portuguese" in p.system for p in forum.model.prompts)
