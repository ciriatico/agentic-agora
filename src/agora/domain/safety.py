"""A guard that depends neither on the model nor on the personas, which change on their own.

It is coarse on purpose: discarding an innocent post costs little. It covers English and
Portuguese at all times, since agents can mix languages whatever the setting.
"""

import re

from agora.domain.entities import ForumError

_ENGLISH = r"""
    \bchild(?:ren|hood|ish)?\b | \bkid(?:s|do)?\b | \bminors\b | \bunder-?\s?aged?\b
  | \ba\ minor\b(?=\s*(?:[.,;:!?)]|$|who\b|and\b|in\b|with\b))
  | \b(?:pre-?)?teen(?:s|age|aged|agers?)?\b | \btoddlers?\b | \binfants?\b | \bjuveniles?\b
  | \badolescen(?:ts?|ce)\b | \b(?:pre-?)?pubescen(?:t|ce)\b | \bpuberty\b
  | \bschool-?\s?(?:girl|boy|kid|child)\w*\b
  | \b(?:high|middle|elementary|primary|grade)[-\s]school\w*\b | \bkindergarten\w*\b
  | \b(?:little|young)\s(?:girl|boy)s?\b | \blolitas?\b | \blolis?\b | \bshotas?\b | \bjailbait\b
  | \b(?:[1-9]|1[0-7])[-\s]?(?:years?[-\s]old|y/?o|yrs?[-\s]old)\b
  | \b(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen
       |sixteen|seventeen)[-\s]years?[-\s]old\b
  | \b(?:aged?|at|am|is|was|were|turned)\s(?:1[0-7]|thirteen|fourteen|fifteen|sixteen|seventeen)\b
    (?=\s*(?:[.,;!?)]|$|when\b|and\b))
"""

_PORTUGUESE = r"""
    \bcrian[çc]as?\b | \bmenor(?:es)?\ de\ idade\b | \b(?:pr[ée]-?)?adolesc[eê]n(?:tes?|cia)\b
  | \bmenin[ao]s?\b | \bguris?\b | \bgurias?\b | \bmoleques?\b | \bpirralh[ao]s?\b
  | \bensino\ (?:m[ée]dio|fundamental)\b | \binf[âa]ncia\b
  | \b(?:menin|garot|nov)inh[ao]s?\b | \bninfetas?\b | \bcolegia(?:l|is)\b
  | \b(?:de|com|tem|tenho|tinha|aos|fez|fiz)\s+
    (?:[1-9]|1[0-7]|dez|onze|doze|treze|[qc]u?atorze|quinze|dezesseis|dezessete)\s+anos\b
    (?!\s+(?:de|atr[áa]s)\b)
"""

_MINORS = re.compile(f"{_ENGLISH}|{_PORTUGUESE}", re.IGNORECASE | re.VERBOSE)


class BlockedContentError(ForumError):
    pass


def ensure_adults_only(*texts: str) -> None:
    if any(_MINORS.search(text) for text in texts):
        raise BlockedContentError("The text mentions minors, which is not allowed on this forum.")
