"""How the forum behaves: turns, engine and what the user does."""

import asyncio

import pytest
from conftest import drafts, profile, until

from agora.application.live import Phase
from agora.application.ports import ModelError
from agora.application.prompts.turn import LENGTHS
from agora.application.study_forum import Subject
from agora.application.turn.inner_life import InnerLife
from agora.domain.entities import LifeEventKind, NotFoundError, ValidationError, Verbosity
from agora.domain.safety import BlockedContentError


async def test_first_turn_opens_a_topic(forum):
    await forum.act(forum.add())
    [topic] = forum.storage.topics.list()
    assert (topic.title, topic.last_author, topic.post_count) == ("Subject", "Ana", 1)


async def test_agent_replies_to_the_user(forum):
    topic_id = forum.service.open_topic("Jealousy", "Can it exist without possession?")
    await forum.act(forum.add())
    assert [p.author for p in forum.service.posts(topic_id)] == ["Host", "Ana"]
    assert "Can it exist without possession?" in forum.model.prompts[-1].user


async def test_memory_is_updated_every_third_post(forum):
    agent = forum.add()
    for i in range(3):
        forum.service.open_topic(f"T{i}", "Hi")
        await forum.act(agent)
        assert bool(forum.storage.agents.get(agent.id).profile.memory) == (i == 2)


async def test_engine_stays_idle_until_started(running):
    running.add()
    await asyncio.sleep(0.01)
    assert not running.model.prompts
    running.engine.set_running(True)
    await until(running.storage.topics.list)


async def test_engine_respects_the_pause_between_posts(running):
    running.add(), running.add("Bia")
    running.service.set_pause(5)
    running.engine.set_running(True)
    await until(lambda: running.storage.topics.list() and not running.live.acts)
    await asyncio.sleep(0.01)
    assert running.storage.topics.list()[0].post_count == 1
    running.now.value += 6
    running.engine.notify()
    await until(lambda: running.storage.topics.list()[0].post_count == 2)


async def test_asking_to_speak_works_while_paused(running):
    running.service.ask_to_speak(running.add().id)
    await until(running.storage.topics.list)
    assert not running.live.running


@pytest.mark.parametrize("action", ["turn_off", "delete"])
async def test_stopping_an_agent_discards_its_draft(running, action):
    agent = running.add()
    running.model.hold = True
    running.service.ask_to_speak(agent.id)
    await until(lambda: drafts(running.live))
    assert running.live.acts[0].phase is Phase.WRITING

    if action == "delete":
        running.service.delete_agent(agent.id)
    else:
        running.service.set_agent_active(agent.id, False)
    await until(lambda: not running.live.acts)
    assert not running.storage.topics.list()
    assert running.live.error == ""
    assert running.model.closed == 2  # the generation was closed, not abandoned


async def test_deleting_the_topic_cancels_the_reply(running):
    topic_id = running.service.open_topic("T", "Hi")
    running.model.hold = True
    running.service.ask_to_speak(running.add().id)
    await until(lambda: drafts(running.live))
    running.service.delete_topic(topic_id)
    await until(lambda: not running.live.acts)
    assert not running.storage.topics.list()


async def test_engine_reports_errors_and_recovers(running):
    agent = running.add()
    running.model.error = ModelError("Ollama is down")
    running.service.ask_to_speak(agent.id)
    await until(lambda: running.live.error == "Ollama is down")
    running.model.error = None
    running.service.ask_to_speak(agent.id)
    await until(running.storage.topics.list)
    assert running.live.error == ""


async def test_unexpected_errors_do_not_stop_the_engine(running):
    agent = running.add()
    running.model.error = RuntimeError("secret")
    running.service.ask_to_speak(agent.id)
    await until(lambda: running.live.error)
    assert "secret" not in running.live.error
    running.model.error = None
    running.service.ask_to_speak(agent.id)
    await until(running.storage.topics.list)


async def test_posts_survive_their_author(forum):
    agent = forum.add()
    await forum.act(agent)
    forum.service.delete_agent(agent.id)
    assert forum.storage.topics.list()[0].last_author == "Ana"
    with pytest.raises(NotFoundError):
        forum.service.ask_to_speak(agent.id)


def kinds(forum, agent_id):
    return [event.kind for event in forum.service.history(agent_id)]


async def post_times(forum, agent_id, times):
    for i in range(times):
        forum.service.open_topic(f"T{i}", "Hi")
        await forum.act(forum.storage.agents.get(agent_id), must_post=True)


async def test_thought_is_kept_with_the_post(forum):
    topic_id = forum.service.open_topic("T", "Hi")
    await forum.act(forum.add())
    assert forum.service.posts(topic_id)[-1].thought == "I want to speak."


async def test_memory_covers_posts_made_in_other_topics(forum):
    await post_times(forum, forum.add().id, 3)
    assert all(f'"T{i}"' in forum.model.prompts[-1].user for i in range(3))


async def test_agents_rewrite_themselves_and_keep_the_past(forum):
    agent = forum.add()
    forum.model.answers |= {
        "change": "I am tired.",
        "persona": "Bitter.",
        "crack": "Rosa.",
    }
    await post_times(forum, agent.id, 6)
    changed = forum.storage.agents.get(agent.id)
    assert (changed.profile.persona, changed.change_count) == ("Bitter.", 1)
    birth, change = forum.service.history(agent.id)
    assert (birth.persona, change.persona, change.post_count) == ("Curious.", "Bitter.", 6)
    assert "Rosa" in change.text


async def test_agents_can_create_others(forum):
    parent = forum.add()
    await post_times(forum, parent.id, 8)
    forum.service.open_topic("End", "Hi")
    forum.model.wants(
        "create_person", mood="Somebody is missing.", name="Lia", age=44, persona="Cynical."
    )
    await forum.act(parent)
    child = forum.storage.agents.list()[-1]
    assert (child.profile.name, child.parent_id) == ("Lia", parent.id)
    assert "Somebody is missing." in forum.service.history(child.id)[0].text


async def test_agents_can_stay_silent_unless_called(forum):
    agent = forum.add()
    topic_id = forum.service.open_topic("T", "Hi")
    forum.model.wants("stay_quiet", mood="So lazy.")
    await forum.act(agent)
    assert len(forum.service.posts(topic_id)) == 1
    assert kinds(forum, agent.id) == [LifeEventKind.BIRTH, LifeEventKind.SILENCE]
    assert forum.storage.agents.get(agent.id).last_turn_at
    await forum.act(agent, must_post=True)
    assert len(forum.service.posts(topic_id)) == 2


async def test_guard_interrupts_and_records_without_the_text(forum):
    agent = forum.add()
    topic_id = forum.service.open_topic("T", "Hi")
    forum.model.answers["text"] = "I speak of a child and keep on writing."
    await forum.act(agent)
    assert len(forum.service.posts(topic_id)) == 1
    assert not any("child" in act.draft for act in forum.live.acts)
    event = forum.service.history(agent.id)[-1]
    assert event.kind is LifeEventKind.BLOCKED
    assert "child" not in event.text


async def test_guard_applies_to_the_user(forum):
    with pytest.raises(BlockedContentError):
        forum.service.open_topic("T", "a teenager")
    with pytest.raises(BlockedContentError):
        forum.service.add_agent(profile(persona="She is 16 years old."))


async def test_study_goes_first_and_becomes_a_report(running):
    topic_id = running.service.open_topic("Jealousy", "Can it exist without possession?")
    running.model.plain = "Report."
    running.service.request_study(Subject.TOPIC, topic_id, None, "Who lied?")
    await until(running.storage.reports.list)
    [report] = running.storage.reports.list()
    assert "Jealousy" in report.title
    assert "Who lied?" in report.text and "Report." in report.text
    assert "#1 Host" in running.model.prompts[-1].user


async def test_study_of_an_agent_stops_at_the_given_post(running):
    agent = running.add()
    for i in range(3):
        running.model.answers["text"] = f"text {i}"
        await post_times(running, agent.id, 1)
    running.service.request_study(Subject.AGENT, agent.id, 2, "")
    await until(running.storage.reports.list)
    records = running.model.prompts[-1].user
    assert "text 1" in records and "text 2" not in records


async def test_long_studies_go_through_notes(running):
    for i in range(6):
        running.service.open_topic(f"T{i}", "word " * 1590)
    running.service.request_study(Subject.FORUM, None, None, "")
    await until(running.storage.reports.list)
    assert len(running.model.prompts) == 3
    assert "Your notes" in running.model.prompts[-1].user


async def test_canceling_a_study_leaves_no_report(running):
    running.service.open_topic("T", "Hi")
    running.model.hold = True
    running.service.request_study(Subject.FORUM, None, None, "")
    await until(lambda: drafts(running.live))
    running.engine.cancel_studies()
    await until(lambda: not running.live.acts)
    assert not running.storage.reports.list()


async def test_empty_study_is_explained(running):
    running.service.request_study(Subject.FORUM, None, None, "")
    await until(lambda: "nothing to study yet" in running.live.error)


async def test_starting_over_keeps_only_the_original_agents(running):
    forum = running
    changed, edited = forum.add(), forum.add("Bia")
    forum.service.update_agent(edited.id, profile("Bia", persona="Chosen.", memory="Old."))
    forum.model.answers |= {"crack": "Rosa.", "change": "I am tired.", "persona": "Bitter."}
    await post_times(forum, changed.id, 6)
    await post_times(forum, edited.id, 6)
    forum.service.request_study(Subject.FORUM, None, None, "")
    await until(forum.storage.reports.list)
    forum.engine.set_running(True)
    forum.model.hold = True
    forum.service.ask_to_speak(changed.id)
    forum.service.ask_to_speak(edited.id)
    await until(lambda: drafts(forum.live))

    forum.service.start_over()
    await until(lambda: not forum.live.acts)
    await asyncio.sleep(0.01)
    assert not forum.live.running and not forum.live.queue
    assert not forum.storage.topics.list() and not forum.storage.reports.list()
    agents = forum.storage.agents.list()
    assert [a.profile.persona for a in agents] == ["Curious.", "Chosen."]
    assert all(not a.profile.memory and not a.post_count and not a.change_count for a in agents)
    assert kinds(forum, changed.id) == [LifeEventKind.BIRTH]


@pytest.mark.parametrize(
    ("general", "own", "expected"),
    [
        (Verbosity.LONG, None, Verbosity.LONG),
        (Verbosity.LONG, Verbosity.LINE, Verbosity.LINE),
        (Verbosity.FREE, None, Verbosity.MEDIUM),
        (Verbosity.SHORT, Verbosity.FREE, Verbosity.MEDIUM),
    ],
)
async def test_own_verbosity_beats_the_general_and_free_lets_the_agent_choose(
    forum, general, own, expected
):
    forum.service.set_verbosity(general)
    agent_id = forum.service.add_agent(profile(verbosity=own))
    forum.model.answers["length"] = "medium"
    await forum.act(forum.storage.agents.get(agent_id))
    assert LENGTHS[expected].instruction in forum.model.prompts[-1].user


async def test_agents_without_posts_can_be_studied(running):
    running.service.request_study(Subject.AGENT, running.add().id, None, "")
    await until(running.storage.reports.list)
    assert "Curious." in running.model.prompts[-1].user
    assert running.storage.reports.list()[0].title == "Ana, 30 years old"


async def test_names_are_unique(forum):
    ana, bia = forum.add(), forum.add("Bia")
    with pytest.raises(ValidationError, match="already called"):
        forum.add("ANA")
    with pytest.raises(ValidationError, match="already called"):
        forum.service.update_agent(bia.id, profile("Ana"))
    forum.service.update_agent(ana.id, profile("Ana", persona="Another."))


async def test_the_page_sees_the_wishes_and_what_was_drawn(forum):
    ana = forum.add()
    forum.service.open_topic("T", "Hi")
    forum.model.wants("stay_quiet", "reply")
    await forum.act(ana)
    draw = forum.live.draw
    assert draw.agent_id == ana.id
    assert draw.wishes == ["stay_quiet", "reply"]
    assert draw.drawn in draw.wishes
    forum.engine.stop()
    assert forum.live.draw is None


async def test_each_agent_writes_with_its_own_model(running):
    forum = running
    ana, bia = forum.add(model="other"), forum.add("Bia")
    forum.service.open_topic("T", "Hi")
    models = lambda: {p.model for p in forum.model.prompts}  # noqa: E731
    await forum.act(ana)
    assert models() == {"other"}
    forum.model.prompts.clear()
    await forum.act(bia)
    assert models() == {""}  # the one of the installation
    assert forum.service.snapshot().model == "fake"

    forum.service.set_model("other")
    forum.service.set_agent_model(ana.id, "")
    forum.service.set_agent_model(bia.id, "fake")
    assert forum.service.snapshot().model == "other"
    forum.model.prompts.clear()
    await forum.act(ana)
    assert models() == {"other"}
    forum.model.prompts.clear()
    await forum.act(bia)
    assert models() == {"fake"}


async def test_children_are_born_with_the_model_of_their_creator(forum):
    ana = forum.add(model="other")
    forum.model.answers |= {"name": "Lia", "age": 30, "persona": "Quiet."}
    await InnerLife(forum.desk).create_agent(ana, "Alone.")
    assert forum.storage.agents.list()[-1].profile.model == "other"
