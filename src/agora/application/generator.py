import re
from contextlib import aclosing
from dataclasses import replace

from agora.application.live import LiveBoard
from agora.application.ports import LanguageModel, ModelError, PreferenceRepository, Prompt
from agora.application.prompts.common import Writing, parse_writing, partial_field
from agora.domain.entities import Language
from agora.domain.safety import ensure_adults_only

LANGUAGE_NAMES = {Language.ENGLISH: "English", Language.PORTUGUESE: "Brazilian Portuguese"}

# The end of the text is only checked once complete: "at 17" may become "at 17:30".
UNSETTLED_CHARS = 10


class Generator:
    """Asks the model for text and shows its progress on the live board."""

    def __init__(
        self, model: LanguageModel, live: LiveBoard, preferences: PreferenceRepository
    ) -> None:
        self._model = model
        self._live = live
        self._preferences = preferences

    async def write(self, prompt: Prompt, author: str) -> Writing:
        """Generates a thought and a text, showing the text as it is written."""
        raw = await self.generate(prompt, show_field="text")
        writing = parse_writing(raw, author)
        if not writing.text:
            raise ModelError("The model returned an empty text.")
        return writing

    async def generate(
        self,
        prompt: Prompt,
        *,
        show_draft: bool = False,
        show_field: str = "",
        guarded: bool = True,
    ) -> str:
        """With `guarded`, stops generating as soon as the text trips the safety guard."""
        preferences = self._preferences.get()
        language = LANGUAGE_NAMES[preferences.language]
        order = f"\n\nWrite everything in {language}, whatever language the material is in."
        prompt = replace(
            prompt, system=prompt.system + order, model=prompt.model or preferences.model
        )
        raw = ""
        # aclosing makes sure that canceling the turn also stops generation on the model server
        async with aclosing(self._model.stream(prompt)) as chunks:
            async for chunk in chunks:
                raw += chunk.text
                settled = raw[:-UNSETTLED_CHARS]
                if guarded:
                    ensure_adults_only(_readable(settled))
                # Only what the guard has already checked shows up on screen.
                if show_field and (draft := partial_field(settled, show_field)):
                    self._live.show_draft(draft, partial_field(settled, "thought"))
                elif show_draft:
                    self._live.show_draft(settled)
                if chunk.tokens_per_second:
                    self._live.status.tokens_per_second = chunk.tokens_per_second
        if guarded:
            ensure_adults_only(_readable(raw))
        return raw.strip()


def _readable(raw: str) -> str:
    """Undoes JSON escapes, which would hide words from the guard."""
    raw = re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m[1], 16)), raw)
    return re.sub(r"\\[bfnrt\"\\/]", " ", raw)
