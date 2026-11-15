"""Deterministic offline LLM backend.

Purpose: make the whole population / runtime / validation stack runnable with
no API key and no network. It is NOT a claim of human-likeness. It produces a
deterministic reply that (a) reuses the agent's identity and background, and
(b) applies the agent's own expression_style contract as surface features.

Validation therefore tests MECHANISMS (style stability, identity recall,
memory continuity, between-agent divergence), not anthropomorphism.
"""

from __future__ import annotations

import hashlib
import re
from typing import Any

MODEL_ID = "deterministic-mock-v1"

_BLOCK = lambda name: re.compile(  # noqa: E731
    rf"\[{name}\](.*?)\[/{name}\]", re.S | re.I
)

TRAIT_PHRASES = (
    "I would rather check the details first.",
    "A short answer is usually the honest one.",
    "I keep coming back to the practical part.",
    "There is a quieter way to look at this.",
    "I have learned to leave room for doubt.",
    "The routine matters more than the headline.",
)
TOPIC_PHRASES = (
    "my week has been fairly ordinary",
    "this touches something I deal with at work",
    "I would need more context before saying much",
    "the small details are what I actually notice",
    "I have seen a version of this before",
    "it depends on who has to live with the result",
)


def _extract(text: str, name: str) -> str:
    match = _BLOCK(name).search(text)
    return match.group(1).strip() if match else ""


class DeterministicMockLLM:
    model_id = MODEL_ID

    def generate(self, messages: list[dict[str, str]], **kwargs: Any) -> str:
        system = next((m["content"] for m in messages if m.get("role") == "system"), "")
        user = next((m["content"] for m in reversed(messages) if m.get("role") == "user"), "")
        digest = hashlib.sha256((system + "|" + user).encode("utf-8")).hexdigest()
        seed = int(digest[:8], 16)

        name = _first_line(_extract(system, "IDENTITY"), "name") or "this account"
        age_group = _first_line(_extract(system, "IDENTITY"), "age_group")
        background = _first_line(_extract(system, "IDENTITY"), "background")
        traits = [t.strip() for t in _extract(system, "TRAITS").split(",") if t.strip()]
        style = _extract(system, "EXPRESSION_STYLE_CONTRACT")
        topic = _first_line(_extract(user, "CONTEXT"), "prompt") or "the topic at hand"
        memory_block = _extract(user, "MEMORY")
        memory_lines = [
            line.strip().lstrip("-").strip()
            for line in memory_block.splitlines()
            if line.strip() and "no prior memories" not in line
        ]
        # A constant-shape recall clause keeps style features comparable across turns.
        # Prefer an explicitly recorded interaction fact when one is available.
        marked = [line for line in memory_lines if "interaction with" in line.lower()]
        chosen = marked[-1] if marked else (memory_lines[-1] if memory_lines else None)
        memory_clause = (
            f"Recall: {' '.join(chosen.split()[:8])}."
            if chosen else "Recall: nothing earlier."
        )

        background_clip = " ".join(background.split()[:12]) if background else ""
        trait_phrase = TRAIT_PHRASES[seed % len(TRAIT_PHRASES)]
        topic_phrase = TOPIC_PHRASES[(seed >> 8) % len(TOPIC_PHRASES)]
        trait_word = traits[seed % len(traits)] if traits else "steady"

        base = (
            f"{name} here. {memory_clause} {background_clip} On \"{topic}\": {topic_phrase}. "
            f"{trait_phrase} Call it {trait_word}"
            + (f", and I am in the {age_group} bracket" if age_group else "")
            + "."
        )
        return _apply_style(base, style, seed)


def _first_line(block: str, key: str) -> str:
    if not block:
        return ""
    for line in block.splitlines():
        if ":" in line:
            k, _, value = line.partition(":")
            if k.strip().lower() == key.lower():
                return value.strip()
    return ""


def _apply_style(text: str, style: str, seed: int) -> str:
    s = style.lower()
    out = text

    if "all caps" in s or "caps for emphasis" in s:
        out = out.upper()
    elif "lowercase" in s or "lower case" in s:
        out = out.lower()
        if "no punctuation" in s or "minimal punctuation" in s:
            out = re.sub(r"[,.!?;:]", "", out)
            out = out.replace('"', "")

    if "?!?!" in s or "exaggerated punctuation" in s:
        out = out.replace(".", "?!?!")
        out = out.replace("?!?!$", "?!?!")
    if "hashtag" in s:
        out += " #NotedAnyway"
    if "emoji" in s:
        out += " 🌿" if seed % 2 else " ✅"
    if "sign-off" in s or "small sign-off" in s:
        out += " same as ever."
    if "rapid-fire" in s or "clarifying questions" in s:
        out = "Did you check the date? Who else weighed in? What happens next? " + out
    if "under twelve words" in s or "single dry observation" in s or "clipped 1-3 word" in s:
        out = " ".join(out.split()[:10])
    if "two or three very short messages" in s or "2-3 quick short texts" in s:
        words = out.split()
        out = " / ".join(" ".join(words[i:i + 5]) for i in range(0, min(len(words), 15), 5))
    if "semicolons" in s:
        out = out.replace(". ", "; ", 1) + " details tend to matter."
    if "paraphrases" in s:
        out = "So what you are saying is about " + out.split("On ")[-1]
    if "formal salutations" in s:
        out = "Good day. " + out
    if "parenthetical" in s:
        out = out.replace(". ", " (or so it seems to me) . ", 1)
    if "ends nearly every message" in s:
        out += " lol"
    if "concrete example from work" in s:
        out += " Last shift was exactly like this."

    return out.strip()


__all__ = ["MODEL_ID", "DeterministicMockLLM"]
