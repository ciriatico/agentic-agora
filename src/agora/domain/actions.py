"""What an agent can do when it has the floor."""

from enum import StrEnum


class Action(StrEnum):
    """The value is the name of the action for the model."""

    REPLY = "reply"
    DISCUSS = "discuss"
    STORY = "tell_story"
    TALK = "chat"
    WORK = "write"
    COWRITE = "write_together"
    RESEARCH = "research"
    PASS = "stay_quiet"
    FOUND = "found_community"
    INVITE = "invite"
    RULE = "rule"
    FUND = "fund_community"  # these two only exist when the forum is competitive
    ALLOCATE = "hand_out_pot"
    LEAVE = "leave_community"
    CREATE = "create_person"
    RETHINK = "change_goal"
