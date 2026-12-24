"""Communities, goals, tools, stories and save points, from the turn to the database."""

import pytest
from conftest import drafts, until

from agora.application.default_goals import DEFAULT_GOALS
from agora.application.live import Place
from agora.application.study_forum import Subject
from agora.application.turn.purpose import Purpose
from agora.application.turn.workshop import Workshop
from agora.domain.actions import Action
from agora.domain.communities import CommunityRules, Frequency, Message, Role
from agora.domain.entities import LifeEventKind, NotFoundError, TopicKind, ValidationError
from agora.domain.policies import allowed_actions
from agora.domain.safety import BlockedContentError
from agora.domain.tools import ToolResult


def kinds(forum, agent):
    return [event.kind for event in forum.service.history(agent.id)]


def club_of(forum, admin, *members):
    community_id = forum.storage.communities.add("Club", "Laugh", [(admin.id, Role.ADMIN)], 1)
    for member in members:
        forum.storage.communities.add_member(community_id, member.id, 2)
    return community_id


def names(forum, community_id):
    return {m.name: m.role for m in forum.storage.communities.get(community_id).members}


async def test_founding_invites_someone_who_decides_alone(forum):
    ana, bia = forum.add(), forum.add("Bia")
    club = club_of(forum, bia)  # only so that Ana has somebody to talk to before founding her own
    forum.storage.communities.add_member(club, ana.id, 2)
    for _ in range(4):
        forum.storage.communities.add_message(club, Message("Ana", "Hi", 3, ana.id))

    invite = {"name": "Cult", "purpose": "Command", "guest": "Bia", "invite": "Coming?"}
    forum.model.wants("found_community", **invite)
    await forum.act(ana)
    community = forum.storage.communities.list()[-1]
    assert (community.name, community.is_admin(ana.id), len(community.members)) == (
        "Cult",
        True,
        1,
    )
    assert LifeEventKind.INVITED in kinds(forum, bia)

    forum.model.wants("reply", decision="refuse", reply="No.")
    await forum.act(bia)
    assert "Coming?" in forum.model.prompts[-1].user
    assert kinds(forum, bia)[-1] is LifeEventKind.DECLINED
    assert not forum.storage.communities.invites()

    forum.model.wants("invite", guest="Bia", invite="I insist.")
    await forum.act(ana)
    forum.model.answers["decision"] = "join"
    await forum.act(bia)
    assert names(forum, community.id) == {"Ana": Role.ADMIN, "Bia": Role.MEMBER}
    assert kinds(forum, bia)[-1] is LifeEventKind.JOINED


async def test_private_chat_is_only_shown_to_members(forum):
    ana, bia, caio = forum.add(), forum.add("Bia"), forum.add("Caio")
    club = club_of(forum, ana, bia)
    forum.model.wants("chat", text="Secret.")
    await forum.act(ana)
    [message] = forum.service.messages(club)
    assert (message.author, message.text, message.thought) == ("Ana", "Secret.", "I want to speak.")
    await forum.act(bia)
    assert "Secret." in forum.model.prompts[-1].user
    forum.model.prompts.clear()
    forum.model.wants("discuss")
    await forum.act(caio)
    assert not any("Secret." in p.user or "Club" in p.user for p in forum.model.prompts)


@pytest.mark.parametrize(
    ("decision", "expected", "event"),
    [
        ("expel Bia", {"Ana": Role.ADMIN}, LifeEventKind.EXPELLED),
        ("promote Bia", {"Ana": Role.ADMIN, "Bia": Role.ADMIN}, LifeEventKind.POWER),
        (
            "hand command to Bia",
            {"Ana": Role.MEMBER, "Bia": Role.ADMIN},
            LifeEventKind.POWER,
        ),
        ("nothing", {"Ana": Role.ADMIN, "Bia": Role.MEMBER}, LifeEventKind.BIRTH),
    ],
)
async def test_admins_use_their_power(forum, decision, expected, event):
    ana, bia = forum.add(), forum.add("Bia")
    club = club_of(forum, ana, bia)
    forum.model.wants("rule", decision=decision, announcement="Because.")
    await forum.act(ana)
    assert names(forum, club) == expected
    assert kinds(forum, bia)[-1] is event


async def test_leaving_passes_the_command_on_and_empty_communities_end(forum):
    ana, bia = forum.add(), forum.add("Bia")
    club = club_of(forum, ana, bia)
    forum.model.wants("leave_community", community="Club", farewell="Bye.")
    await forum.act(ana)
    assert names(forum, club) == {"Bia": Role.ADMIN}
    assert kinds(forum, ana)[-1] is LifeEventKind.LEFT
    assert kinds(forum, bia)[-1] is LifeEventKind.POWER
    forum.service.delete_agent(bia.id)
    assert not forum.storage.communities.list()


async def test_stories_are_topics_of_their_own_kind(forum):
    forum.model.wants("tell_story")
    await forum.act(forum.add())
    assert forum.storage.topics.list()[0].kind is TopicKind.STORY


async def test_projects_become_works_and_works_gain_chapters(forum):
    ana, workshop = forum.add(), forum.storage.workshop
    forum.model.wants("write", project="Write a story", progress="Draft.", kind="story")
    for _ in range(3):
        await work(forum, ana)
    assert workshop.project(ana.id).notes == ("Draft.", "Draft.")
    await work(forum, ana)
    [created] = workshop.artifacts()
    assert (created.title, created.kind, created.author) == ("Subject", "story", "Ana")
    assert workshop.project(ana.id) is None
    assert forum.storage.topics.list()[0].kind is TopicKind.ARTIFACT

    forum.model.answers |= {"work": "Subject", "title": "The return", "text": "She came back."}
    for _ in range(4):
        await work(forum, ana)
    [book] = workshop.artifacts()
    assert book.chapters == 2 and book.text.endswith("The return\n\nShe came back.")
    assert "How the work ends so far" in forum.model.prompts[-1].user
    assert forum.storage.topics.list()[0].title == "Subject: The return"


async def work(forum, agent):
    """A step in the work, without depending on the draw."""
    forum.now.value += 1
    workshop = Workshop(forum.desk)
    await workshop.work(forum.storage.agents.get(agent.id), None)


@pytest.fixture
def catalog(forum):
    forum.storage.goals.seed(DEFAULT_GOALS)


def goal_named(forum, name):
    return next(g for g in forum.storage.goals.list() if g.name == name)


async def test_agents_choose_a_goal_before_anything_else(forum, catalog):
    ana = forum.add()
    forum.model.answers["choice_1"] = "Write works"
    forum.desk.rng.random = lambda: 0.9  # do not invent
    await forum.act(ana)
    assert goal_named(forum, "Write works").follower(ana.id)
    assert LifeEventKind.GOAL in kinds(forum, ana)
    assert "Write stories" in forum.model.prompts[1].user  # the goal weighs in the decision


async def test_agents_can_invent_goals_that_others_may_follow(forum, catalog):
    ana, bia = forum.add(), forum.add("Bia")
    forum.model.answers |= {
        "name": "Social scientist",
        "description": "Watch the forum.",
        "activity_1": "research",
        "activity_2": "discuss",
    }
    forum.desk.rng.random = lambda: 0.1
    await Purpose(forum.desk).choose(ana)
    invented = goal_named(forum, "Social scientist")
    assert (invented.author, invented.agent_id) == ("Ana", ana.id)
    assert {str(a) for a in invented.favors} == {"research", "discuss"}
    forum.model.answers["choice_1"] = "Social scientist"
    forum.desk.rng.random = lambda: 0.9
    await Purpose(forum.desk).choose(bia)
    assert len(goal_named(forum, "Social scientist").followers) == 2
    forum.service.start_over()
    assert len(forum.storage.goals.list()) == 3


async def test_goals_given_by_the_user_stay_until_released(forum, catalog):
    ana = forum.add()
    forum.service.assign_goal(ana.id, 1)
    forum.model.wants("change_goal", choice_1="Write works")
    forum.desk.rng.random = lambda: 0.9
    await forum.act(ana)
    assert goal_named(forum, "Think about sex").follower(ana.id).given_by_user
    assert "change_goal" not in str(forum.model.prompts[0].json_schema)
    forum.service.assign_goal(ana.id, None)
    await forum.act(ana)
    assert goal_named(forum, "Write works").follower(ana.id)

    forum.service.set_goal_enabled(3, False)
    assert not goal_named(forum, "Write works").followers
    with pytest.raises(ValidationError):
        forum.service.assign_goal(ana.id, 3)
    with pytest.raises(NotFoundError):
        forum.service.assign_goal(ana.id, 99)


async def test_the_user_can_add_goals(forum, catalog):
    goal_id = forum.service.add_goal("Cupid", "Match couples.", frozenset({Action.TALK}))
    assert goal_named(forum, "Cupid").id == goal_id
    with pytest.raises(ValidationError):
        forum.service.add_goal("cupid", "Another.", frozenset({Action.TALK}))
    with pytest.raises(BlockedContentError):
        forum.service.add_goal("X", "Speak of a child", frozenset({Action.TALK}))
    forum.service.delete_goal(goal_id)
    assert len(forum.storage.goals.list()) == 3


async def test_research_feeds_what_comes_next(forum):
    ana = forum.add()
    forum.tool.results = (*forum.tool.results, ToolResult("Forbidden", "a child"))
    forum.model.wants("research", tool="web", query="history of jealousy")
    await forum.act(ana)
    [use] = forum.service.tool_uses("web")
    assert (use.agent_name, use.query, use.reason) == (
        "Ana",
        "history of jealousy",
        "I want to speak.",
    )
    assert [r.title for r in use.results] == ["Found"]
    written = forum.model.prompts[-1].user
    assert "A fact." in written and "https://example.org" in written
    assert "Forbidden" not in written


async def test_failed_research_does_not_end_the_turn(forum):
    ana = forum.add()
    forum.tool.fails = True
    forum.model.wants("research", tool="web", query="jealousy")
    await forum.act(ana)
    assert forum.service.tool_uses("web")[0].error == "No internet."
    assert forum.storage.topics.list()


async def test_disabled_tools_are_not_offered(forum):
    ana = forum.add()
    forum.service.set_tool_enabled("web", False)
    forum.model.wants("research", tool="forum_search", query="jealousy")
    forum.service.open_topic("Jealousy", "Is it possession?")
    await forum.act(ana)
    research = next(p for p in forum.model.prompts if "Tools:" in p.user)
    assert "- web:" not in research.user
    assert forum.service.tool_uses("forum_search")[0].results[0].text == "Is it possession?"
    forum.model.prompts.clear()
    for tool in forum.service.snapshot().tools:
        forum.service.set_tool_enabled(tool.name, False)
    await forum.act(ana)
    assert "research" not in str(
        next(p for p in forum.model.prompts if "wish_1" in str(p.json_schema)).json_schema
    )
    with pytest.raises(NotFoundError):
        forum.service.tool_uses("nothing")


async def test_the_guard_covers_private_chats_and_works(forum):
    ana, bia = forum.add(), forum.add("Bia")
    club = club_of(forum, ana, bia)
    forum.model.wants("chat", text="A child.")
    await forum.act(ana)
    assert not forum.service.messages(club)
    assert kinds(forum, ana)[-1] is LifeEventKind.BLOCKED


async def test_going_back_keeps_what_there_was(running):
    forum = running
    ana = forum.add()
    forum.service.open_topic("Before", "Hi")
    forum.service.save("Good")
    forum.now.value += 1
    forum.service.start_over()
    forum.service.open_topic("After", "Hi")
    forum.model.hold = True
    forum.service.ask_to_speak(ana.id)
    await until(lambda: drafts(forum.live) and forum.live.acts[0].place is Place.TOPIC)

    [point] = forum.service.save_points()
    forum.now.value += 1
    forum.service.restore(point.id)
    await until(lambda: not forum.live.acts)
    assert [t.title for t in forum.storage.topics.list()] == ["Before"]
    assert len(forum.service.posts(1)) == 1
    assert "Before going back" in forum.service.save_points()[0].name


async def test_studies_see_private_chats_and_what_was_answered(running):
    forum = running
    ana, bia = forum.add(), forum.add("Bia")
    club = club_of(forum, ana, bia)
    forum.service.open_topic("T", "First provocation")
    await forum.act(ana)
    forum.storage.communities.add_message(club, Message("Ana", "Secret.", 2000, ana.id, "Ha."))
    assert not forum.live.running  # the anthropologist works even while the forum is paused
    forum.service.request_study(Subject.AGENT, ana.id, None, "")
    await until(forum.storage.reports.list)
    records = forum.model.prompts[-1].user
    assert "Right after Host: First provocation" in records
    assert '#2 Ana, in the private chat of "Club"' in records
    forum.service.request_study(Subject.COMMUNITY, club, None, "")
    await until(lambda: len(forum.storage.reports.list()) == 2)
    assert forum.storage.reports.list()[0].title == "Community “Club”"


async def test_the_user_has_a_name_of_their_own(forum):
    forum.add()
    forum.service.set_user_name("Reader")
    forum.service.reply(forum.service.open_topic("T", "Hi"), "Again")
    assert {p.author for p in forum.service.posts(1)} == {"Reader"}
    with pytest.raises(ValidationError):
        forum.service.set_user_name("ANA")
    with pytest.raises(ValidationError):
        forum.add("reader")


async def test_communities_created_by_the_user_are_run_by_the_agents(forum):
    ana, bia = forum.add(), forum.add("Bia")
    members = {ana.id: Role.ADMIN, bia.id: Role.MEMBER}
    club = forum.service.create_community("Club", "Laugh", members)
    assert names(forum, club) == {"Ana": Role.ADMIN, "Bia": Role.MEMBER}
    assert kinds(forum, bia)[-1] is LifeEventKind.JOINED
    forum.model.wants("rule", decision="expel Bia", speech="Out.")
    await forum.act(ana)
    assert names(forum, club) == {"Ana": Role.ADMIN}
    with pytest.raises(ValidationError, match="already a community"):
        forum.service.create_community("club", "Laugh", members)
    with pytest.raises(ValidationError, match="administrator"):
        forum.service.create_community("Other", "Laugh", {bia.id: Role.MEMBER})


async def test_the_user_decides_whether_agents_found_communities(forum):
    ana, _ = forum.add(), forum.add("Bia")
    forum.model.wants("found_community", name="Cult", purpose="Command")
    forum.service.set_community_rules(
        CommunityRules(founding=Frequency.NEVER, acts_before_founding=0)
    )
    await forum.act(ana)
    assert not forum.storage.communities.list()
    forum.service.set_community_rules(CommunityRules(acts_before_founding=0))
    await forum.act(ana)
    assert [c.name for c in forum.storage.communities.list()] == ["Cult"]


async def test_interviews_stay_between_the_user_and_the_agent(running):
    forum = running
    ana = forum.add(memory="I like Bia.")
    forum.service.open_topic("T", "Hi")
    forum.model.wants("reply", text="I disagree.")
    await forum.act(ana)
    before = forum.storage.agents.get(ana.id)

    forum.model.answers["text"] = "I meant it."
    forum.service.ask(ana.id, "Why?")
    await until(lambda: len(forum.service.interview(ana.id)) == 2)
    question, answer = forum.service.interview(ana.id)
    assert (question.author, question.agent_id) == ("Host", None)
    assert (answer.text, answer.agent_id) == ("I meant it.", ana.id)
    asked = forum.model.prompts[-1]
    assert "I disagree." in asked.user and "[Host]\nWhy?" in asked.user
    await until(lambda: not forum.live.acts)
    assert forum.storage.agents.get(ana.id) == before  # neither memory nor activity changes
    assert len(forum.service.posts(1)) == 2

    with pytest.raises(BlockedContentError):
        forum.service.ask(ana.id, "And when you were a child?")
    forum.service.clear_interview(ana.id)
    assert not forum.service.interview(ana.id)


async def test_erasing_an_interview_discards_the_answer_under_way(running):
    ana = running.add()
    running.model.hold = True
    running.service.ask(ana.id, "Why?")
    await until(lambda: drafts(running.live))
    assert running.live.acts[0].place is Place.INTERVIEW
    running.service.clear_interview(ana.id)
    await until(lambda: not running.live.acts)
    assert not running.service.interview(ana.id)


def test_topics_are_found_by_title_author_and_text(forum):
    square = forum.service.open_topic("A praça", "Is it dead?")
    forum.service.open_topic("Letters", "Nobody reads them.")
    assert forum.service.search_topics("PRACA dead") == [square]
    assert len(forum.service.search_topics("host")) == 2
    assert not forum.service.search_topics("praça letters")


async def test_members_write_a_work_together(forum):
    ana, bia, caio = forum.add(), forum.add("Bia"), forum.add("Caio")
    club = club_of(forum, ana, bia)
    forum.service.set_community_rules(CommunityRules(parts_per_work=3))
    forum.storage.workshop.start(ana.id, "A book of my own", None)

    forum.model.wants("write_together", title="Fog", kind="story", project="A trip.", text="One.")
    await forum.act(ana)
    work = forum.storage.communities.get(club).work
    assert (work.title, work.parts, work.written, work.last_agent_id) == ("Fog", 3, 1, ana.id)
    assert Action.COWRITE not in allowed_to(forum, ana)  # nobody writes two parts in a row
    assert Action.COWRITE in allowed_to(forum, bia)
    assert Action.COWRITE not in allowed_to(forum, caio)

    forum.model.answers["text"] = "Two."
    await forum.act(bia)
    assert "One." in forum.model.prompts[-1].user and "part 2 of 3" in forum.model.prompts[-1].user
    assert not forum.storage.workshop.artifacts()
    forum.model.answers["text"] = "Three."
    await forum.act(ana)
    assert any("last part" in p.user for p in forum.model.prompts[-3:])

    [fog] = forum.storage.workshop.artifacts()
    assert (fog.title, fog.text, fog.author) == ("Fog", "One.\n\nTwo.\n\nThree.", "Ana, Bia")
    assert fog.community == "Club"
    parts = [m for m in forum.service.messages(club) if m.work_title]
    assert [(m.author, m.work_part) for m in parts] == [("Ana", 1), ("Bia", 2), ("Ana", 3)]
    assert forum.storage.topics.list()[0].kind is TopicKind.ARTIFACT
    assert LifeEventKind.ARTIFACT in kinds(forum, ana) and LifeEventKind.ARTIFACT in kinds(
        forum, bia
    )
    assert forum.storage.communities.get(club).work is None
    assert forum.storage.workshop.project(ana.id).text == "A book of my own"

    forum.service.delete_community(club)
    assert forum.storage.workshop.artifacts()  # the work outlives the community


def allowed_to(forum, agent):
    situation = forum.engine._take_turn._situation(forum.storage.agents.get(agent.id), None)
    return allowed_actions(situation, forum.desk.rules)


async def test_lookups_lead_to_what_was_written_with_them(forum):
    ana, bia = forum.add(), forum.add("Bia")
    topic = forum.service.open_topic("T", "Hi")
    club = club_of(forum, ana, bia)

    def places():
        return [[(u.kind, u.id, u.item_id) for u in use.used_in] for use in uses()]

    def uses():
        return forum.service.tool_uses("web")

    async def research_and(agent, action, **answers):
        forum.model.wants(action, tool="web", query="q", **answers)
        await Workshop(forum.desk).research(forum.storage.agents.get(agent.id), None)
        await forum.act(agent)

    await research_and(ana, "reply", text="I read it.")
    assert places() == [[("topic", topic, forum.service.posts(topic)[-1].id)]]

    await research_and(bia, "chat")
    [message] = [m for m in forum.service.messages(club) if m.author == "Bia"]
    assert places()[0] == [("community", club, message.id)]

    forum.storage.workshop.start(ana.id, "A guide", None)
    await research_and(ana, "write", progress="Notes.", title="Guide", kind="guide")
    assert [(u.kind, u.title) for u in uses()[0].used_in] == [("project", "A guide")]
    forum.model.wants("write")
    await forum.act(ana)
    await forum.act(ana)
    guide = forum.storage.topics.list()[0]
    assert (guide.title, places()[0]) == (
        "Guide",
        [("topic", guide.id, forum.service.posts(guide.id)[0].id)],
    )
    forum.service.delete_topic(guide.id)
    assert places()[0] == []

    forum.tool.fails = True
    await research_and(bia, "reply")
    assert places()[0] == []  # nothing was found, so nothing was used
