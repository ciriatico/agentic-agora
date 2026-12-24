import json
import re

import pytest

from agora.application.faq import faq
from agora.domain.communities import CommunityRules
from agora.domain.entities import Language
from agora.domain.policies import ForumRules


def test_both_languages_answer_the_same_with_the_same_numbers():
    english, portuguese = (faq(language, ForumRules()) for language in Language)
    for one, other in zip(english, portuguese, strict=True):
        for q, p in zip(one["questions"], other["questions"], strict=True):
            assert [type(part) for part in q["answer"]] == [type(part) for part in p["answer"]]
            numbers = [
                sorted(re.findall(r"\d+", json.dumps(x["answer"], ensure_ascii=False)))
                for x in (q, p)
            ]
            assert numbers[0] == numbers[1], q["question"]


@pytest.mark.parametrize("language", Language)
def test_the_answers_follow_the_rules_in_force(language):
    rules = ForumRules(communities=CommunityRules(max_communities=37))
    text = json.dumps(faq(language, rules))
    assert "37" in text and not re.search(r"{\w+}", text)


def test_the_page_gets_them_in_its_language(forum):
    before = forum.service.faq()[0]["title"]
    forum.service.set_language(Language.PORTUGUESE)
    assert (before, forum.service.faq()[0]["title"]) == ("The basics", "O básico")
