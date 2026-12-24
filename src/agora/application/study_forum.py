"""Use case: the anthropologist studies a topic, an agent, a community or the whole forum."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import StrEnum

from agora.application.generator import Generator
from agora.application.live import LiveBoard, Place
from agora.application.ports import Clock, ModelError, Storage
from agora.application.prompts import anthropologist as prompts
from agora.application.prompts.anthropologist import Utterance
from agora.application.translation import translate
from agora.domain.communities import Community, Message
from agora.domain.entities import LifeEvent, LifeEventKind, PostInTopic, Report, ValidationError


class Subject(StrEnum):
    TOPIC = "topic"
    AGENT = "agent"
    COMMUNITY = "community"
    FORUM = "forum"


@dataclass(frozen=True)
class StudyRequest:
    subject: Subject
    title: str
    subject_id: int | None = None  # None only for the whole forum
    until_post: int | None = None  # considers only the first N posts and messages
    question: str = ""


GUIDES = {
    Subject.TOPIC: prompts.TOPIC_GUIDE,
    Subject.AGENT: prompts.AGENT_GUIDE,
    Subject.COMMUNITY: prompts.COMMUNITY_GUIDE,
    Subject.FORUM: prompts.FORUM_GUIDE,
}


class StudyForum:
    def __init__(
        self,
        storage: Storage,
        generator: Generator,
        live: LiveBoard,
        clock: Clock,
    ) -> None:
        self._storage = storage
        self._generator = generator
        self._live = live
        self._clock = clock

    def _say(self, template: str, **values: object) -> str:
        return translate(self._storage.preferences.get().language, template, **values)

    def prepare(
        self, subject: Subject, subject_id: int | None, until_post: int | None, question: str
    ) -> StudyRequest:
        """Validates the request and gives it a title."""
        if subject is Subject.FORUM:
            subject_id, title = None, self._say("The forum")
        elif subject_id is None:
            raise ValidationError("Choose what to study.")
        elif subject is Subject.AGENT:
            profile = self._storage.agents.get(subject_id).profile
            title = self._say("{name}, {age} years old", name=profile.name, age=profile.age)
        elif subject is Subject.COMMUNITY:
            title = self._say(
                "Community “{name}”", name=self._storage.communities.get(subject_id).name
            )
        else:
            title = self._say("Topic “{title}”", title=self._storage.topics.get(subject_id).title)
        if until_post is not None:
            title += self._say(", up to #{number}", number=until_post)
        return StudyRequest(subject, title, subject_id, until_post, question.strip()[:500])

    async def execute(self, request: StudyRequest) -> None:
        self._live.start_study(request.title)
        task = prompts.with_question(GUIDES[request.subject], request.question)
        parts = prompts.split_entries(self._entries(request))
        from_notes = len(parts) > 1
        while len(parts) > 1:
            parts = prompts.split_entries(await self._take_notes(request.title, parts, task))

        self._live.start_writing(Place.REPORT, request.title)
        prompt = prompts.report_prompt(request.title, parts[0], task, from_notes=from_notes)
        text = await self._generator.generate(prompt, show_draft=True, guarded=False)
        if not text:
            raise ModelError("The anthropologist returned an empty report.")
        if request.question:
            text = self._say("Question: {question}", question=request.question) + f"\n\n{text}"
        self._storage.reports.add(Report(request.title, text, self._clock()))
        self._live.saved()

    async def _take_notes(self, title: str, parts: Sequence[str], task: str) -> list[str]:
        notes = []
        for number, records in enumerate(parts, 1):
            self._live.study_progressed(
                self._say("part {number} of {total}", number=number, total=len(parts))
            )
            prompt = prompts.notes_prompt(title, records, task)
            notes.append(await self._generator.generate(prompt, guarded=False))
        return notes

    def _entries(self, request: StudyRequest) -> list[str]:
        """What was written, numbered, and the events, in the order they happened."""
        said, events = self._records(request)
        said = sorted(said, key=lambda u: u.created_at)
        if request.until_post is not None and request.until_post < len(said):
            said = said[: request.until_post]
            events = [e for e in events if e.created_at <= said[-1].created_at]
        if not said and request.subject is not Subject.AGENT:
            raise ValidationError("{title}: there is nothing to study yet.", title=request.title)
        dated = [(e.created_at, prompts.event_entry(e)) for e in events]
        dated += [
            (item.created_at, prompts.utterance_entry(number, item))
            for number, item in enumerate(said, 1)
        ]
        return [text for _, text in sorted(dated, key=lambda entry: entry[0])]

    def _records(self, request: StudyRequest) -> tuple[list[Utterance], Sequence[LifeEvent]]:
        storage, id = self._storage, request.subject_id
        if request.subject is Subject.TOPIC and id is not None:
            title = storage.topics.get(id).title
            return [_post(PostInTopic(id, title, p)) for p in storage.topics.posts(id)], []
        if request.subject is Subject.COMMUNITY and id is not None:
            return self._messages(storage.communities.get(id)), []
        if request.subject is Subject.AGENT and id is not None:
            storage.agents.get(id)
            posts = storage.topics.posts_everywhere(id)
            own = [_post(p, show_previous=True) for p in posts]
            return own + self._chats(lambda m: m.agent_id == id), storage.agents.events(id)
        # System notices in the chats repeat the events.
        chats = self._chats(lambda m: m.agent_id is not None)
        events = [e for e in storage.agents.events() if e.kind is not LifeEventKind.SILENCE]
        return [_post(p) for p in storage.topics.posts_everywhere()] + chats, events

    def _chats(self, wanted: Callable[[Message], bool]) -> list[Utterance]:
        communities = self._storage.communities.list()
        return [u for community in communities for u in self._messages(community, wanted)]

    def _messages(
        self, community: Community, wanted: Callable[[Message], bool] = lambda _: True
    ) -> list[Utterance]:
        place = f'in the private chat of "{community.name}"'
        return [
            Utterance(
                m.created_at,
                m.author,
                f'{place}, as part {m.work_part} of the joint work "{m.work_title}"'
                if m.work_title
                else place,
                m.text,
                m.thought,
            )
            for m in self._storage.communities.messages(community.id)
            if wanted(m)
        ]


def _post(item: PostInTopic, *, show_previous: bool = False) -> Utterance:
    post, previous = item.post, item.previous
    answering = f"{previous.author}: {previous.text}" if show_previous and previous else ""
    place = f'in "{item.topic_title}"'
    return Utterance(post.created_at, post.author, place, post.text, post.thought, answering)
