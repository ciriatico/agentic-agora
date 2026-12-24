"""Researching and writing works."""

from collections.abc import Sequence

from agora.application.ports import ModelError, Prompt
from agora.application.prompts.common import (
    TEXT,
    THOUGHT,
    THOUGHT_TOKENS,
    Writing,
    agent_prompt,
    findings,
    object_schema,
    one_of,
    parse_object,
    parse_writing,
    text_field,
)
from agora.domain.entities import Agent
from agora.domain.goals import Goal
from agora.domain.tools import ToolInfo, ToolUse
from agora.domain.workshop import Artifact, Project

ARTIFACT_TOKENS = 900
LAST_PAGES = 2500  # characters of the work reread before writing a chapter
NEW_WORK = "new work"


def research_prompt(
    agent: Agent, tools: Sequence[ToolInfo], goal: Goal | None, project: Project | None
) -> Prompt:
    available = "\n".join(f"- {t.name}: {t.description}" for t in tools)
    purpose = f"\nYour goal: {goal.description}\n" if goal else ""
    if project:
        purpose += f"The work you are writing: {project.text}\n"
    user = f"""\
You want to find something out: a fact, a piece of news, an author, a practice, what has been said \
here about a subject. Tools:
{available}
{purpose}
Answer in JSON:
- thought: {THOUGHT}
- tool: which one to use
- query: 2 to 6 keywords, as you would type into a search engine"""
    schema = object_schema(thought=TEXT, tool=one_of([t.name for t in tools]), query=TEXT)
    return agent_prompt(agent, user, max_tokens=160, json_schema=schema)


def parse_research(raw: str) -> tuple[str, str, str]:
    """Tool, query and thought."""
    data = parse_object(raw)
    return (
        text_field(data, "tool", 40),
        text_field(data, "query", 120),
        text_field(data, "thought", 400),
    )


def project_prompt(
    agent: Agent, goal: Goal | None, artifacts: Sequence[Artifact], own: Sequence[Artifact]
) -> Prompt:
    library = "\n".join(f'- "{a.title}", {a.kind} by {a.author}' for a in artifacts[:10])
    purpose = f"Your goal on the forum: {goal.description}\n\n" if goal else ""
    user = f"""\
{purpose}Works that already exist in the forum's library:
{library or "(none)"}

Choose what you are going to write for the library, something that fits in a few steps: an erotic \
story, the beginning of a book, a manifesto, a practical guide, a ritual, a study, a dictionary, \
letters, whatever is most like you.

Answer in JSON:
- thought: {THOUGHT}"""
    fields = {"thought": TEXT}
    if own:
        user += f"\n- work: {NEW_WORK}, or the title of a work of yours that will gain a chapter"
        fields["work"] = one_of([NEW_WORK, *(a.title for a in own)])
    user += "\n- project: what you are going to write, in one sentence starting with a verb"
    schema = object_schema(**fields, project=TEXT)
    return agent_prompt(agent, user, max_tokens=180, json_schema=schema)


def parse_project(raw: str, own: Sequence[Artifact]) -> tuple[str, int | None]:
    """The project and, if it is a chapter, the id of the work."""
    data = parse_object(raw)
    work = next((a for a in own if a.title == data.get("work")), None)
    return text_field(data, "project", 300), work.id if work else None


def progress_prompt(agent: Agent, project: Project, research: ToolUse | None) -> Prompt:
    user = f"""\
{findings(research)}{_progress(project)}

Take the next step: decide on the shape of the work, gather ideas, write passages, solve a \
problem. This is not the final version yet. Answer in JSON:
- thought: {THOUGHT}
- progress: what you produced in this step, in up to 90 words"""
    schema = object_schema(thought=TEXT, progress=TEXT)
    return agent_prompt(agent, user, max_tokens=320, json_schema=schema)


def parse_progress(raw: str) -> str:
    return text_field(parse_object(raw), "progress", 1000)


def artifact_prompt(
    agent: Agent, project: Project, continued: Artifact | None, research: ToolUse | None
) -> Prompt:
    what = "the final, complete work"
    before = ""
    if continued:
        what = f'the complete chapter {continued.chapters + 1} of "{continued.title}"'
        before = f"How the work ends so far:\n{continued.text[-LAST_PAGES:]}\n\n---\n"
    user = f"""\
{findings(research)}{before}{_progress(project)}

Now write {what} from what you have gathered. It goes to the forum's library under your name. \
Answer in JSON:
- thought: {THOUGHT}
- kind: what it is, in one or two words
- title: the title{" of the chapter" if continued else ""}
- text: up to 350 words"""
    schema = object_schema(thought=TEXT, kind=TEXT, title=TEXT, text=TEXT)
    max_tokens = ARTIFACT_TOKENS + THOUGHT_TOKENS
    return agent_prompt(agent, user, max_tokens=max_tokens, json_schema=schema)


def parse_artifact(raw: str, author: str) -> Writing:
    writing = parse_writing(raw, author)
    if not writing.text or not writing.title:
        raise ModelError("The model did not manage to write the work.")
    return writing


def _progress(project: Project) -> str:
    notes = "\n".join(f"{i}. {note}" for i, note in enumerate(project.notes, 1))
    return (
        f"What you are writing: {project.text}\n\nWhat you have done:\n{notes or '(nothing yet)'}"
    )
