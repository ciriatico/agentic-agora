"""Life in the communities."""

from collections.abc import Mapping

from agora.application.live import Phase
from agora.application.prompts import society as prompts
from agora.application.turn.desk import Desk
from agora.domain.communities import (
    Community,
    Invite,
    Message,
    Power,
    PowerMove,
    Role,
    power_moves,
    successor,
)
from agora.domain.entities import Agent, LifeEventKind, ValidationError, required_text
from agora.domain.policies import invitable


class Society:
    def __init__(self, desk: Desk) -> None:
        self._desk = desk

    def invite_for(self, agent: Agent) -> Invite | None:
        invites = self._desk.storage.communities.invites()
        return next((i for i in invites if i.agent_id == agent.id), None)

    async def found(self, agent: Agent) -> None:
        desk = self._desk
        desk.live.enter(Phase.ORGANIZING, desk.say("founding a community"))
        communities = desk.storage.communities.list()
        guests = {
            a.profile.name: a for a in desk.storage.agents.list() if a.active and a.id != agent.id
        }
        prompt = prompts.founding_prompt(agent, communities, list(guests))
        plan = prompts.parse_founding(await desk.generator.generate(prompt))
        communities = desk.storage.communities.list()  # others may have founded some meanwhile
        if plan is None or plan.name.casefold() in (c.name.casefold() for c in communities):
            desk.record(
                agent, LifeEventKind.SILENCE, desk.say("Wanted to found a community and gave up.")
            )
            return
        community_id = desk.storage.communities.add(
            plan.name, plan.purpose, [(agent.id, Role.ADMIN)], desk.clock()
        )
        desk.record(agent, LifeEventKind.FOUNDED, f"“{plan.name}”: {plan.purpose}")
        self._announce(
            community_id, desk.say("{name} founded the community.", name=agent.profile.name)
        )
        if plan.guest in guests and plan.invite:
            community = desk.storage.communities.get(community_id)
            self._send_invite(agent, community, guests[plan.guest], plan.invite)
        desk.live.saved()

    def create(self, name: str, purpose: str, members: Mapping[int, Role]) -> int:
        """Created by the user, who only chooses the start: from then on the agents run it."""
        desk = self._desk
        name = required_text(name, "the name", 60)
        purpose = required_text(purpose, "the purpose", 400)
        if name.casefold() in (c.name.casefold() for c in desk.storage.communities.list()):
            raise ValidationError("There is already a community called {name}.", name=name)
        if Role.ADMIN not in members.values():
            raise ValidationError("Choose at least one administrator.")
        agents = [desk.storage.agents.get(id) for id in members]
        community_id = desk.storage.communities.add(
            name, purpose, list(members.items()), desk.clock()
        )
        host = desk.storage.preferences.get().user_name
        for agent in agents:
            story = desk.say(
                "Made an administrator of “{community}”, created by {host}: {purpose}"
                if members[agent.id] is Role.ADMIN
                else "Placed in “{community}”, created by {host}: {purpose}",
                community=name,
                host=host,
                purpose=purpose,
            )
            desk.record(agent, LifeEventKind.JOINED, story)
        self._announce(community_id, desk.say("{name} created the community.", name=host))
        return community_id

    async def invite(self, agent: Agent) -> None:
        desk = self._desk
        agents = desk.storage.agents.list()
        invited = frozenset(
            (i.community_id, i.agent_id) for i in desk.storage.communities.invites()
        )
        options = {
            community: guests
            for community in desk.storage.communities.list()
            if community.is_admin(agent.id)
            and (guests := invitable(community, agents, invited, desk.rules))
        }
        community = desk.rng.choice(list(options))
        by_name = {a.profile.name: a for a in options[community]}
        desk.live.enter(
            Phase.ORGANIZING,
            desk.say("inviting somebody to “{community}”", community=community.name),
        )
        prompt = prompts.invite_prompt(agent, community, list(by_name))
        name, text = prompts.parse_invite(await desk.generator.generate(prompt))
        if name in by_name and text and self._may_invite(agent, community, by_name[name]):
            self._send_invite(agent, community, by_name[name], text)
            desk.live.saved()

    async def answer(self, agent: Agent, invite: Invite) -> None:
        desk, name = self._desk, agent.profile.name
        community = desk.storage.communities.get(invite.community_id)
        desk.live.enter(
            Phase.ORGANIZING,
            desk.say("considering the invitation to “{community}”", community=community.name),
        )
        prompt = prompts.answer_prompt(agent, invite, community)
        answer = prompts.parse_answer(await desk.generator.generate(prompt))
        if community.id not in {c.id for c in desk.storage.communities.list()}:
            return  # it ended in the meantime, and the invitation with it
        desk.storage.communities.delete_invite(invite.id)
        story = desk.say(
            "“{community}”, invited by {inviter}. Answered: {answer}",
            community=community.name,
            inviter=invite.inviter,
            answer=answer.text,
        )
        if answer.accepted:
            desk.storage.communities.add_member(community.id, agent.id, desk.clock())
            desk.record(agent, LifeEventKind.JOINED, story)
            self._announce(
                community.id,
                desk.say(
                    "{name} accepted the invitation: “{answer}”", name=name, answer=answer.text
                ),
            )
        else:
            desk.record(agent, LifeEventKind.DECLINED, story)
            self._announce(
                community.id,
                desk.say(
                    "{name} refused the invitation: “{answer}”", name=name, answer=answer.text
                ),
            )
        desk.live.saved()

    async def rule(self, agent: Agent) -> None:
        desk = self._desk
        options = [
            (community, moves)
            for community in desk.storage.communities.list()
            if (moves := power_moves(community, agent.id))
        ]
        community, moves = desk.rng.choice(options)
        desk.live.enter(
            Phase.ORGANIZING, desk.say("using power in “{community}”", community=community.name)
        )
        messages = desk.storage.communities.messages(community.id)
        prompt = prompts.ruling_prompt(agent, community, messages, moves)
        move, speech, _ = prompts.parse_ruling(await desk.generator.generate(prompt), moves)
        now = desk.joined(community.id, agent)
        if move and now and move in power_moves(now, agent.id):
            self._apply(agent, community, move, speech)
            desk.live.saved()

    async def leave(self, agent: Agent) -> None:
        desk = self._desk
        mine = {
            c.name: c for c in desk.storage.communities.list() if c.member(agent.id) is not None
        }
        desk.live.enter(Phase.ORGANIZING, desk.say("leaving a community"))
        prompt = prompts.leaving_prompt(agent, list(mine.values()))
        name, farewell = prompts.parse_leaving(await desk.generator.generate(prompt))
        if name in mine and desk.joined(mine[name].id, agent):
            desk.record(
                agent,
                LifeEventKind.LEFT,
                desk.say("“{community}”. Said: {farewell}", community=name, farewell=farewell),
            )
            self._announce(
                mine[name].id,
                desk.say("{name} left: “{farewell}”", name=agent.profile.name, farewell=farewell),
            )
            self.remove(mine[name].id, agent.id)
            desk.live.saved()

    def remove(self, community_id: int, agent_id: int) -> None:
        """Removes a member. The oldest one inherits command; if nobody is left, it ends."""
        desk = self._desk
        community = desk.storage.communities.get(community_id)
        heir = successor(community, agent_id)
        desk.storage.communities.remove_member(community_id, agent_id)
        if len(community.members) == 1:
            desk.storage.communities.delete(community_id)
        elif heir:
            desk.storage.communities.set_role(community_id, heir.agent_id, Role.ADMIN)
            text = desk.say("Inherited command of “{community}”.", community=community.name)
            desk.record(desk.storage.agents.get(heir.agent_id), LifeEventKind.POWER, text)
            self._announce(community_id, desk.say("{name} inherited command.", name=heir.name))

    def remove_everywhere(self, agent_id: int) -> None:
        for community in self._desk.storage.communities.list():
            if community.member(agent_id):
                self.remove(community.id, agent_id)

    def _may_invite(self, agent: Agent, community: Community, guest: Agent) -> bool:
        desk = self._desk
        now = desk.joined(community.id, agent)
        invited = frozenset(
            (i.community_id, i.agent_id) for i in desk.storage.communities.invites()
        )
        if now is None or not now.is_admin(agent.id):
            return False
        guests = invitable(now, desk.storage.agents.list(), invited, desk.rules)
        return guest.id in {a.id for a in guests}

    def _send_invite(self, agent: Agent, community: Community, guest: Agent, text: str) -> None:
        desk = self._desk
        desk.storage.communities.add_invite(community.id, agent.profile.name, guest.id, text)
        story = desk.say(
            "{name} called them to “{community}”: {text}",
            name=agent.profile.name,
            community=community.name,
            text=text,
        )
        desk.record(guest, LifeEventKind.INVITED, story)
        self._announce(
            community.id,
            desk.say(
                "{name} invited {guest}: “{text}”",
                name=agent.profile.name,
                guest=guest.profile.name,
                text=text,
            ),
        )

    def _apply(self, agent: Agent, community: Community, move: PowerMove, speech: str) -> None:
        desk, communities = self._desk, self._desk.storage.communities
        victim = desk.storage.agents.get(move.target.agent_id)
        said = desk.say(" Said: “{speech}”", speech=speech) if speech else ""
        names = {"boss": agent.profile.name, "target": move.target.name, "said": said}
        names["community"] = community.name
        match move.power:
            case Power.EXPEL:
                story = "Was expelled from “{community}” by {boss}.{said}"
                desk.record(victim, LifeEventKind.EXPELLED, desk.say(story, **names))
                self._announce(community.id, desk.say("{boss} expelled {target}.{said}", **names))
                self.remove(community.id, victim.id)
            case Power.PROMOTE:
                communities.set_role(community.id, victim.id, Role.ADMIN)
                story = "Was made an administrator of “{community}” by {boss}.{said}"
                desk.record(victim, LifeEventKind.POWER, desk.say(story, **names))
                self._announce(community.id, desk.say("{boss} promoted {target}.{said}", **names))
            case Power.DEMOTE:
                communities.set_role(community.id, victim.id, Role.MEMBER)
                story = "Lost command of “{community}”, by decision of {boss}.{said}"
                desk.record(victim, LifeEventKind.POWER, desk.say(story, **names))
                self._announce(community.id, desk.say("{boss} demoted {target}.{said}", **names))
            case Power.HAND_OVER:
                communities.set_role(community.id, victim.id, Role.ADMIN)
                communities.set_role(community.id, agent.id, Role.MEMBER)
                story = "Received command of “{community}” from {boss}.{said}"
                desk.record(victim, LifeEventKind.POWER, desk.say(story, **names))
                story = "Handed command of “{community}” to {target}."
                desk.record(agent, LifeEventKind.POWER, desk.say(story, **names))
                notice = "{boss} handed command to {target}.{said}"
                self._announce(community.id, desk.say(notice, **names))

    def _announce(self, community_id: int, text: str) -> None:
        self._desk.storage.communities.add_message(
            community_id, Message(self._desk.say("Notice"), text, self._desk.clock())
        )
