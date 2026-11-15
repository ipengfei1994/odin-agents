"""INTERNAL TECHNICAL DEMO seed generator -- NOT a dataset.

The sandbox cannot download Hugging Face data files (proxy CONNECT 502). To
still deliver a runnable 100-200 persona library and exercise the whole
pipeline / runtime / validation stack, this module generates deterministic
procedural personas that are EXPLICITLY labelled as internal technical demos:

  source_dataset = "INTERNAL_TECHNICAL_DEMO/offline-fixture-v1"
  generation_method = "...NOT derived from any external dataset..."
  confidence.source_verified = False

These records must NEVER be cited as SPB / PsyAgent / PersonaHub records and
must NEVER be used in an experiment. For a real library, run the pipeline with
--source real against downloaded data files (see README.md).
"""

from __future__ import annotations

import hashlib
import random
from typing import Any, Iterator

from .adapters.base import add_agent_id_origin, build_provenance, content_dict
from .rules import RULE_AGE_BUCKET_V1, RULE_ID_V1, age_bucket, derive_agent_id
from .schema import Identity, PersonaRecord, Personality, SocialProfile, ValuesInterests

DATASET_ID = "INTERNAL_TECHNICAL_DEMO/offline-fixture-v1"
LICENSE = "internal (technical demonstration only)"
GENERATION_METHOD = (
    "Deterministic procedural template generated locally with a fixed RNG seed. "
    "NOT derived from any external dataset, NOT an LLM generation, NOT a real person. "
    "FOR TECHNICAL VALIDATION ONLY - do not use in experiments or cite as dataset records."
)
ATTRIBUTION = "INTERNAL TECHNICAL DEMO - not a real dataset record"
WARNING = (
    "INTERNAL_TECHNICAL_DEMO: local procedural fixture, not downloaded data. "
    "source_verified=false. Do not use for experiments."
)

FIRST_NAMES = (
    "Amara", "Tomas", "Yuki", "Nadia", "Elias", "Priya", "Mateo", "Ingrid", "Kwame", "Sofia",
    "Dmitri", "Leila", "Hugo", "Mei", "Rafael", "Astrid", "Omar", "Chen", "Beatriz", "Jonas",
    "Fatima", "Luca", "Anika", "Soren", "Rosa", "Tariq", "Greta", "Kiran", "Elena", "Bo",
    "Zara", "Nikolai", "Isabel", "Arjun", "Maren", "Diego", "Hana", "Samir", "Clara", "Emeka",
)
LAST_NAMES = (
    "Okafor", "Lindqvist", "Tanaka", "Haddad", "Vance", "Raman", "Serrano", "Berg", "Mensah", "Costa",
    "Volkov", "Karim", "Dubois", "Wei", "Almeida", "Sorensen", "Nasser", "Park", "Fuentes", "Keller",
    "Bennani", "Rossi", "Jensen", "Larsen", "Moreau", "Aziz", "Hoffmann", "Patel", "Marino", "Lind",
    "Qureshi", "Petrov", "Silva", "Nair", "Dahl", "Ortega", "Sato", "Farouk", "Weiss", "Adeyemi",
)
OCCUPATIONS = (
    "public librarian", "night-shift nurse", "urban planner", "bicycle mechanic", "marine biologist",
    "court translator", "bakery owner", "data centre technician", "primary school teacher", "freight dispatcher",
    "museum conservator", "community paralegal", "sound engineer", "wildfire lookout", "dental hygienist",
    "ferry captain", "archive digitisation clerk", "street market vendor", "hospice volunteer coordinator",
    "roofing contractor", "subtitle editor", "water quality inspector", "bus driver", "ceramics instructor",
    "hospital porter", "beekeeper", "legal aid researcher", "radio producer", "lift maintenance engineer",
    "second-hand bookseller", "meteorology technician", "sign language interpreter", "park ranger",
)
CITIES = (
    "Porto", "Tromso", "Kolkata", "Valparaiso", "Ljubljana", "Fukuoka", "Windhoek", "Galway",
    "Thessaloniki", "Medellin", "Tallinn", "Dunedin", "Fez", "Vilnius", "Penang", "Bergen",
    "Cordoba", "Kanazawa", "Ghent", "Bloemfontein", "Trieste", "Aarhus", "Cuenca", "Hobart",
)
CONTEXTS = (
    "keeps a paper notebook of small repairs around the neighbourhood",
    "is slowly restoring a inherited bicycle with original parts",
    "runs a weekly informal language exchange at the community centre",
    "has been learning to identify birds by ear before dawn shifts",
    "writes short letters to relatives who never reply",
    "volunteers to fix other people's broken radios on weekends",
    "tracks local bus delays in a spreadsheet for fun",
    "is saving for a used piano and practises on a cardboard keyboard",
    "photographs the same street corner once a month for eight years",
    "cooks one elaborate meal every Sunday and eats leftovers all week",
    "collects handwritten recipes from neighbours before they move away",
    "reads one chapter of a novel aloud to a friend over the phone each night",
    "maps every public bench with a view and rates them for afternoon light",
    "has a fixed route for checking on three elderly neighbours",
    "records the sound of rain on different roof materials",
    "teaches a neighbour's kid to mend clothes instead of replacing them",
    "keeps a jar of receipts to reconstruct how a year was actually spent",
    "swims outdoors year-round and keeps a log of water temperatures",
    "rebuilds old furniture from kerbside discard piles",
    "writes down one sentence about the day before turning off the light",
)
DETAILS = (
    "Money is tight but predictable.", "A long commute structures the week.",
    "A recent move changed the daily routine.", "An old injury sets the pace of physical work.",
    "A sibling's family nearby provides steady company.", "Evenings are reserved for a slow hobby.",
    "Shift work makes regular meetings hard.", "A community garden plot anchors the weekends.",
    "An unfinished correspondence course sits on the shelf.", "Neighbours trade small favours more than conversation.",
)
TRAITS = (
    "methodical", "dry-humoured", "reserved", "stubborn", "generous", "impatient", "observant",
    "cautious", "playful", "blunt", "sentimental", "restless", "even-tempered", "sceptical",
    "loyal", "curious", "frugal", "absent-minded", "persistent", "self-deprecating", "quiet",
    "decisive", "tactful", "wary", "warm", "meticulous", "plain-spoken", "deliberate",
    "easily distracted", "stoic", "inventive", "private", "unhurried", "pragmatic", "idealistic",
)
STYLE_BASES = (
    "writes in short complete sentences with full punctuation and almost no contractions",
    "types entirely in lowercase with no punctuation, letting line breaks do the work",
    "uses ALL CAPS for emphasis several times per message and rarely uses question marks",
    "sends two or three very short messages in a row instead of one long paragraph",
    "favours semicolons and long subordinate clauses; almost never uses emoji",
    "replies with a single dry observation and one carefully chosen emoji",
    "uses obscure emoji as punctuation and avoids most words of greeting",
    "starts with a concrete detail and ends with an abrupt one-line conclusion",
    "asks rapid-fire clarifying questions before offering any opinion",
    "writes numbers and times precisely, e.g. 7:15, and avoids vague quantifiers",
    "uses exaggerated punctuation like ?!?! ironically and ends with a deadpan tag",
    "quotes a half-remembered line from something read recently, then goes quiet",
    "keeps messages under twelve words and never uses a closing greeting",
    "uses hashtags earnestly and slightly incorrectly at the end of a sentence",
    "paraphrases what the other person said first, then adds one short caveat",
    "uses formal salutations and full names even with close friends",
    "drops articles and connectors like a hastily written note to self",
    "answers with a concrete example from work rather than a general statement",
    "uses parenthetical asides constantly and abandons some sentences mid-thought",
    "ends nearly every message with the same small sign-off phrase",
)
STYLE_HABITS = (
    "Learned this from years of shift handover notes.",
    "Picked up the habit from a grandchild's text messages.",
    "Says this is faster on an old phone keypad.",
    "Blames it on writing too many maintenance tickets.",
    "A holdover from keeping a paper logbook.",
    "Insists it is not affectation, just efficiency.",
    "Started after a long period of night work.",
    "Copied from a colleague who has since moved away.",
    "Does this deliberately to slow the conversation down.",
    "Never explains why, and changes the subject if asked.",
)


def iter_demo_raw(count: int, seed: int = 20261115) -> Iterator[dict[str, Any]]:
    """Deterministically yield procedural demo records (reproducible byte-for-byte)."""
    rng = random.Random(seed)
    seen_names: set[str] = set()
    for index in range(count):
        first = rng.choice(FIRST_NAMES)
        last = rng.choice(LAST_NAMES)
        name = f"{first} {last}"
        while name in seen_names:
            first = rng.choice(FIRST_NAMES)
            last = rng.choice(LAST_NAMES)
            name = f"{first} {last}"
        seen_names.add(name)

        age = rng.randint(21, 79)
        occupation = rng.choice(OCCUPATIONS)
        city = rng.choice(CITIES)
        context = rng.choice(CONTEXTS)
        detail = rng.choice(DETAILS)
        background = (
            f"A {age}-year-old {occupation} based in {city} who {context}. {detail}"
        )
        style = f"{rng.choice(STYLE_BASES)}. {rng.choice(STYLE_HABITS)} {rng.choice(STYLE_HABITS)}"
        traits = rng.sample(TRAITS, k=rng.randint(3, 6))
        username = f"{first.lower()}.{last.lower()}{rng.randint(1, 99)}"
        record_id = hashlib.sha256(f"demo::{seed}::{index}".encode("utf-8")).hexdigest()[:32]
        yield {
            "name": name,
            "username": username,
            "age": age,
            "traits": traits,
            "background": background,
            "chatting_style": style,
            "model": None,
            "id": record_id,
        }


class DemoSeedAdapter:
    """Adapter for the internal demo fixture, so demo records pass the SAME
    provenance and validation gates as real records."""

    dataset_id = DATASET_ID
    source_license = LICENSE
    generation_method = GENERATION_METHOD

    def normalize(self, raw: dict[str, Any], source_version: str, **_: Any) -> PersonaRecord:
        record_id = str(raw["id"])
        age = int(raw["age"])
        identity = Identity(
            name=raw["name"],
            username=raw["username"],
            age=age,
            age_group=age_bucket(age),
            background=raw["background"],
        )
        personality = Personality(personality_traits=list(raw["traits"]))
        values_interests = ValuesInterests()
        social_profile = SocialProfile(expression_style=raw["chatting_style"])
        content = content_dict(
            identity=identity, personality=personality,
            values_interests=values_interests, social_profile=social_profile,
        )
        provenance = build_provenance(
            content,
            source_dataset=DATASET_ID,
            source_version=source_version,
            source_record_id=record_id,
            source_license=LICENSE,
            attribution=ATTRIBUTION,
            generation_method=GENERATION_METHOD,
            generator_model=None,
            observed={
                "identity.name": "name",
                "identity.username": "username",
                "identity.age": "age",
                "identity.background": "background",
                "personality.personality_traits": "traits",
                "social_profile.expression_style": "chatting_style",
            },
            derived={"identity.age_group": (RULE_AGE_BUCKET_V1, ["identity.age"])},
            notes={
                "identity.occupation": "Demo fixture has no occupation field; deliberately left null.",
                "values_interests.values": "No source field; deliberately left null.",
            },
            source_verified=False,
            confidence_note=WARNING,
        )
        provenance = add_agent_id_origin(
            provenance, RULE_ID_V1,
            ["provenance.source_dataset", "provenance.source_version", "provenance.source_record_id"],
        )
        return PersonaRecord(
            agent_id=derive_agent_id(DATASET_ID, source_version, record_id),
            identity=identity,
            personality=personality,
            values_interests=values_interests,
            social_profile=social_profile,
            provenance=provenance,
        )


__all__ = ["DATASET_ID", "GENERATION_METHOD", "WARNING", "iter_demo_raw", "DemoSeedAdapter"]
