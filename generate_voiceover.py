#!/usr/bin/env python3
"""
Multi-Voice ElevenLabs Script Generator with 1.2x Speedup & Flawless Silence Removal.

Usage:
    python generate_voiceover.py                     # Uses script.txt in this folder
    python generate_voiceover.py my_script.txt       # Uses a custom .txt script
    python generate_voiceover.py --speed 1.2         # Customize speed (default: 1.2x)
    python generate_voiceover.py --no-cache          # Force fresh ElevenLabs generation
    python generate_voiceover.py --model eleven_v3   # Use the model you pick on the website
    python generate_voiceover.py --speed-mode native # ElevenLabs' own speed setting (max 1.2x)
    python generate_voiceover.py --list-models       # Show the models on your account

Or simply double-click RUN.bat (or drag & drop any .txt file onto RUN.bat).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
from collections.abc import Callable, Container
from dataclasses import dataclass, replace
from itertools import groupby
from pathlib import Path

import numpy as np
from dotenv import load_dotenv
from elevenlabs import DialogueInput, ToDialogueSettingsResponseModel, VoiceSettings
from elevenlabs.client import ElevenLabs

# ---------------------------------------------------------------------------
# Defaults (tuned for crisp Shorts / Reels / TikTok voiceovers)
# ---------------------------------------------------------------------------
DEFAULT_SCRIPT_FILE = "script.txt"
DEFAULT_MODEL_ID = "eleven_v4"
DEFAULT_OUTPUT_FORMAT = "mp3_44100_128"
DEFAULT_SPEED = 1.2
SAMPLE_RATE = 44100

# Silence removal defaults (studio-tight dual-threshold DSP)
DEFAULT_SILENCE_DB = -30.0       # Tight vocal-onset threshold (kills quiet room breaths)
DEFAULT_MIN_SILENCE_MS = 85.0    # Gaps >= this are cut; natural stop consonants stay intact
DEFAULT_LINE_GAP_MS = 0.0        # 0ms = zero pauses within same-speaker lines
DEFAULT_SPEAKER_GAP_MS = 25.0    # Crisp 25ms separation on speaker turns (prevents collisions)
DEFAULT_CROSSFADE_MS = 6.0       # Click-free cosine crossfade at every cut & join
DEFAULT_TARGET_RMS_DB = -16.0    # Consistent punchy loudness across all speakers
DEFAULT_MERGE_SAME_SPEAKER = True
MAX_MERGED_CHARS = 2000          # Never merge one speaker's lines into a request longer than this

# How the speed-up is done:
#   "after"  - ElevenLabs speaks at normal speed with the voice's own saved settings (exactly what
#              the ElevenLabs website gives you), then FFmpeg speeds it up, like an editor would.
#   "native" - ElevenLabs' own speed setting (0.7x-1.2x). Smoother, but changes the delivery.
SPEED_MODES = ("after", "native")
DEFAULT_SPEED_MODE = "after"

# What each ElevenLabs model accepts (from GET /v1/models). Unknown models get the safe path:
# no speed setting, no previous/next-line context, speed-up done after generation.
MODEL_MAX_CHARS = {
    "eleven_v4": 100_000,
    "eleven_v4_turbo": 100_000,
    "eleven_v3": 5_000,
    "eleven_v3_conversational": 5_000,
    "eleven_multilingual_v2": 10_000,
    "eleven_flash_v2_5": 40_000,
    "eleven_turbo_v2_5": 40_000,
    "eleven_flash_v2": 30_000,
    "eleven_turbo_v2": 30_000,
}
UNKNOWN_MODEL_MAX_CHARS = 5_000
NATIVE_SPEED_MODELS = {"eleven_multilingual_v2", "eleven_flash_v2_5", "eleven_turbo_v2_5"}
CONTEXT_TEXT_MODELS = {
    "eleven_multilingual_v2", "eleven_flash_v2_5", "eleven_turbo_v2_5", "eleven_flash_v2", "eleven_turbo_v2",
}
STYLE_MODELS = {"eleven_multilingual_v2"}
SPEAKER_BOOST_MODELS = {"eleven_multilingual_v2", "eleven_v3_conversational"}

# The ElevenLabs website makes Eleven v4 audio through its Dialogue feature, one line per
# request, with these settings (seen in the account's generation history). The tool does the
# same for these models, so the voices come out the way they do on the website.
DIALOGUE_MODELS = {"eleven_v4"}
WEBSITE_DIALOGUE_SETTINGS = {"stability": 0.5, "similarity": 1.0}
DIALOGUE_MAX_CHARS = 2_000  # ElevenLabs: keep one Dialogue request at or under 2,000 characters


def uses_website_dialogue(model_id: str) -> bool:
    return model_id in DIALOGUE_MODELS


@dataclass
class ScriptLine:
    line_number: int
    text: str
    speaker: str
    voice_id: str
    # How the voice was chosen: "tag" (VOICE ID / alias), "name" (matched a voice name),
    # "auto" (no match, a free built-in voice was picked) or "default" (no speaker on the line)
    voice_source: str = "tag"
    voice_name: str | None = None      # Display name, when known (e.g. "Adam - Compelling")
    voice_category: str | None = None  # "premade", "professional", "cloned", ... when known


# Standard ElevenLabs premade voices (used for smart name auto-matching & plain-text fallback)
DEFAULT_VOICE_ID = "pNInz6obpgDQGcFmaJgB"  # Adam (premade)
DEFAULT_VOICE_NAME = "adam"

BUILTIN_PREMADE_VOICES: list[tuple[str, str]] = [
    ("adam", "pNInz6obpgDQGcFmaJgB"),
    ("liam", "TX3LPaxmHKxFdv7VOQHJ"),
    ("charlie", "IKne3meq5aSn9XLyUdCD"),
    ("sarah", "EXAVITQu4vr4xnSDxMaL"),
    ("chris", "iP95p4xoKVk53GoZ742B"),
    ("jessica", "cgSgspJ2msm6clMCkdW9"),
    ("roger", "CwhRBWXzGAHq8TQ4Fs17"),
    ("laura", "FGY2WhTYpPnrIDTdsKH5"),
    ("george", "JBFqnCBsd6RMkjVDRZzb"),
    ("callum", "N2lVS1w4EtoT3dr4eOWO"),
    ("river", "SAz9YHcvj6GT2YYXdXww"),
    ("harry", "SOYHLrjzK2X1ezoPC6cr"),
    ("alice", "Xb7hH8MSUJpSbSDYk0k2"),
    ("matilda", "XrExE9yKIg1WjnnlVkGX"),
    ("will", "bIHbv24MWmeRgasZH58o"),
    ("eric", "cjVigY5qzO86Huf0OWal"),
    ("bella", "hpp4J3VqNfWAUOO0d1Us"),
    ("brian", "nPczCjzI2devNBz1zQrb"),
    ("daniel", "onwK4e9ZLuTAKqWW03F9"),
    ("lily", "pFZP5JQG7iQjIQuC4Bku"),
    ("bill", "pqHfZKP75CvOlQylNhV4"),
]

# Explicit VOICE ID tag anywhere on the line (with optional surrounding parens/brackets)
EXPLICIT_VOICE_ID_RE = re.compile(
    r"[\(\[]?\s*VOICE\s*_?\s*ID\s*[:=\-]\s*(?P<voice_id>[A-Za-z0-9_-]{8,})\s*[\)\]]?",
    re.IGNORECASE,
)

# "adam VOICE ID: ID" / "adam = ID" / "@adam = ID" on a line of its own. This can also be a short
# line to say with its own VOICE ID ("Now pick a shirt. VOICE ID: ID"); parse_script_text decides.
VOICE_ALIAS_RE = re.compile(
    r"^@?(?P<speaker>[A-Za-z0-9 _.-]{1,32}?)\s*(?:VOICE\s*_?\s*ID\s*[:=\-]|(?P<eq>=))\s*(?P<voice_id>[A-Za-z0-9_-]{8,})\s*$",
    re.IGNORECASE,
)

# Standalone screenplay speaker header on its own line: "Adam:" or "[Adam]"
SPEAKER_HEADER_RE = re.compile(
    r"^(?:\[(?P<b_spk>[A-Za-z][A-Za-z0-9 _.-]{0,28})\]|(?P<c_spk>[A-Za-z][A-Za-z0-9 _.-]{0,28}):)\s*$"
)

# Prefix speaker: "adam: hello world" or "[adam] hello world" (excludes URLs/times)
PREFIX_COLON_RE = re.compile(
    r"^(?P<speaker>[A-Za-z][A-Za-z0-9 _.-]{0,28}?)\s*:\s+(?P<text>.+)$"
)
PREFIX_BRACKET_RE = re.compile(
    r"^\[(?P<speaker>[A-Za-z][A-Za-z0-9 _.-]{0,28}?)\]\s*(?P<text>.+)$"
)

# Suffix speaker after dash or pipe: "hello world - adam" / "hello world — adam" / "hello | adam"
# Greedy text = split at the LAST dash, so "so - i was thinking - adam" keeps "adam" out of the dialogue.
SUFFIX_DASH_RE = re.compile(
    r"^(?P<text>.+)\s+(?:-|–|—)\s+(?P<speaker>[^:\r\n?!]{1,32})\s*$"
)
SUFFIX_PAREN_RE = re.compile(
    r"^(?P<text>.+?)\s*[\(\[](?P<speaker>[A-Za-z][A-Za-z0-9 _.-]{0,24})[\)\]]\s*$"
)

# Strip optional leading list numbers ("1. ", "02) ") and markdown bold around speakers
LEADING_NUM_RE = re.compile(r"^\d{1,3}[\.\)]\s+")
BOLD_PREFIX_RE = re.compile(r"^\*\*([^*]{1,32})\*\*\s*")


def _looks_like_voice_id(token: str) -> bool:
    """Heuristic for raw ElevenLabs voice IDs (~18-26 mixed alphanumeric chars)."""
    t = token.strip()
    return (
        16 <= len(t) <= 32
        and bool(re.fullmatch(r"[A-Za-z0-9_-]+", t))
        and any(c.isdigit() for c in t)
        and any(c.isalpha() for c in t)
    )


def _looks_like_speaker_name(token: str) -> bool:
    """Check if a short label is plausibly a speaker name rather than dialogue."""
    t = token.strip()
    if not t or len(t) > 30:
        return False
    if any(ch in t for ch in ".?!,;\"'"):
        return False
    words = t.split()
    return 1 <= len(words) <= 3


# Labels for speakers without a name: "Narrator", "Speaker 1", "Girl", "Mom"
_ROLE_LABEL_RE = re.compile(
    r"(?:speaker|person|voice|character|narrator|host|guest|interviewer|announcer|player|viewer|actor"
    r"|man|woman|boy|girl|guy|lady|kid|male|female|mom|mum|dad|mother|father|brother|sister|friend|teacher|student)"
    r"(?:\s*\d{1,2}|\s+[a-z])?",
    re.IGNORECASE,
)
_NAME_ABBREVIATIONS = {"dr.", "jr.", "mr.", "mrs.", "ms.", "prof.", "sr.", "st."}
# Everyday words: a label made only of these ("no way", "oh my gosh") is a line to say, not a name.
# Pronouns are left out because people do label speakers "me" and "you".
_EVERYDAY_WORDS = frozenset(
    """a about again all also am an and any are as at away back bad be because been before best better big
    but by bye can cant come cool could day did didnt different do does dont done down each even every
    everything fine first for from fun get getting give go going gonna good gosh got gotta great guess
    guys had happy hard has have hello help here hey hi home hot hows how if im in is isnt it its just
    keep know last later lets like little lol long look looks lot love made make many maybe mean more
    morning most much must my nah name need never new next nice no nope not nothing now number of off oh
    ok okay old omg on once only open or other our out over part people pick place play please point put
    ready really right said same saw say says see seen should show so some something soon sorry start
    still stop such sure take tell ten than thank thanks that thats the then there these thing things
    think this those through time to today together tomorrow too try ugh under up use very wait want was
    watch way well went were what whats when where which while who whos whole why wish with woah wont
    work world would wow yay yeah year yep yes yesterday yet your""".split()
)


def _could_be_speaker_label(label: str) -> bool:
    """Could "<label> VOICE ID: <id>" name a speaker, or is <label> clearly a line to say?"""
    words = label.split()
    return 1 <= len(words) <= 4 and all(
        not w.endswith(".") or w.lower() in _NAME_ABBREVIATIONS or len(w) == 2 for w in words
    )


def _is_everyday(label: str) -> bool:
    """Is this only everyday words and numbers ("no way", "number 44")?"""
    return all(w in _EVERYDAY_WORDS or w.isdigit() for w in label.lower().split())


def _match_alias(work: str) -> re.Match[str] | None:
    """Match "x VOICE ID: <id>" or "x = <id>" when nothing else is on the line."""
    return None if (" - " in work or " — " in work or "|" in work) else VOICE_ALIAS_RE.match(work)


def _split_dialogue_line(
    work: str, is_name: Callable[[str], bool]
) -> tuple[str | None, str, str | None]:
    """
    Split one line of dialogue into (speaker, text, voice_id); speaker and voice_id are None
    when the line doesn't have them. is_name says whether a lowercase name is already known,
    so names that don't look like one ("Dr. Smith", "The Big Bad Wolf") are recognized too.
    """

    def name_like(token: str) -> bool:
        return _looks_like_speaker_name(token) or is_name(token.lower())

    # Explicit "VOICE ID: <id>" tag anywhere on the line
    voice_id: str | None = None
    vid_match = EXPLICIT_VOICE_ID_RE.search(work)
    if vid_match:
        voice_id = vid_match.group("voice_id").strip()
        before = work[: vid_match.start()].rstrip(" \t-|–—,")
        after_raw = work[vid_match.end() :].lstrip()
        if after_raw.startswith(":"):
            after = after_raw[1:].lstrip()
            work = f"{before}: {after}".strip() if (before and after) else (before or after)
        else:
            after = after_raw.lstrip(" \t-|–—:,")
            work = f"{before} {after}".strip() if (before and after) else (before or after)

    speaker: str | None = None
    text: str = work

    # Pipe-separated formats ("dialogue | speaker | voice_id" or "speaker | dialogue")
    if "|" in work:
        parts = [p.strip() for p in work.split("|") if p.strip()]
        if len(parts) >= 2:
            # Check if last part is a raw voice ID
            if not voice_id and _looks_like_voice_id(parts[-1]):
                voice_id = parts.pop()
            if len(parts) >= 2:
                if name_like(parts[0]) and not name_like(parts[-1]):
                    speaker = parts[0]
                    text = " | ".join(parts[1:])
                elif name_like(parts[-1]):
                    speaker = parts[-1]
                    text = " | ".join(parts[:-1])
                else:
                    text = " ".join(parts)
            elif len(parts) == 1:
                text = parts[0]

    # Suffix dash ("dialogue - speaker" or "dialogue - <raw_voice_id>")
    if speaker is None:
        dash_match = SUFFIX_DASH_RE.match(text)
        if dash_match:
            cand_text = dash_match.group("text").strip()
            cand_right = dash_match.group("speaker").strip()
            if not voice_id and _looks_like_voice_id(cand_right):
                voice_id = cand_right
                text = cand_text
            elif name_like(cand_right):
                speaker = cand_right
                text = cand_text

    # Prefix colon ("adam: hello") or prefix bracket ("[adam] hello")
    if speaker is None:
        colon_match = PREFIX_COLON_RE.match(text)
        if colon_match:
            cand_spk = colon_match.group("speaker").strip()
            cand_text = colon_match.group("text").strip()
            if not cand_text.startswith("//") and (name_like(cand_spk) or _looks_like_voice_id(cand_spk)):
                if not voice_id and _looks_like_voice_id(cand_spk):
                    voice_id = cand_spk
                    text = cand_text
                else:
                    speaker = cand_spk
                    text = cand_text

    if speaker is None:
        br_match = PREFIX_BRACKET_RE.match(text)
        if br_match:
            cand_spk = br_match.group("speaker").strip()
            cand_text = br_match.group("text").strip()
            if name_like(cand_spk) and cand_text:
                speaker = cand_spk
                text = cand_text

    # Trailing parenthetical speaker ("hello world (adam)")
    if speaker is None:
        paren_match = SUFFIX_PAREN_RE.match(text)
        if paren_match:
            cand_spk = paren_match.group("speaker").strip()
            cand_text = paren_match.group("text").strip()
            if not voice_id and _looks_like_voice_id(cand_spk):
                voice_id = cand_spk
                text = cand_text
            elif is_name(cand_spk.lower()):
                speaker = cand_spk
                text = cand_text

    # Clean stray trailing separators/quotes on dialogue text
    return speaker, text.strip().strip("-–—|").strip(), voice_id


def _find_speaker_definitions(content: list[tuple[int, str]], voice_names: Container[str]) -> set[int]:
    """
    Line numbers of the "x VOICE ID: <id>" lines that name a speaker instead of being said:
    "jack VOICE ID: <id>" in a list of speakers or above jack's lines, but not "Now pick a shirt.
    VOICE ID: <id>". `content` holds (line number, line); `voice_names` are lowercase.
    """
    labels: dict[int, tuple[str, str]] = {}  # position -> (lowercase x, voice ID) if x could be a name
    found: set[int] = set()  # the positions that do name a speaker
    own_ids = False  # does some line to say clearly have just its own VOICE ID?
    others: list[int] = []
    for pos, (_, work) in enumerate(content):
        alias = _match_alias(work)
        if not alias:
            others.append(pos)
            continue
        label = alias.group("speaker").strip()
        if alias.group("eq") or work.startswith("@"):
            found.add(pos)
        elif not _could_be_speaker_label(label):
            own_ids = True
            continue
        labels[pos] = (label.lower(), alias.group("voice_id"))

    # What the other lines say: who speaks, who was given which voice, which lines fit in a block
    listed = {label for label, _ in labels.values()}
    used: set[str] = set()
    given: dict[str, str] = {}  # voice ID -> the speaker it was given to, on a line or in a list
    by_name: set[int] = set()  # a speaker but no VOICE ID: "hi - adam", "adam: hi", "adam:"
    untagged: set[int] = set()  # no VOICE ID and no known speaker
    for pos in others:
        work = content[pos][1]
        header = SPEAKER_HEADER_RE.match(work)
        if header:
            speaker, text, vid = header.group("b_spk") or header.group("c_spk"), "", None
        else:
            speaker, text, vid = _split_dialogue_line(work, lambda k: k in voice_names or k in listed)
        name = (speaker or "").strip().lower()
        if name:
            used.add(name)
        if vid:
            if name:
                given.setdefault(vid, name)
            elif text:
                own_ids = True
        else:
            if name and not _is_everyday(name):
                by_name.add(pos)
            if text and name not in voice_names and name not in listed:
                untagged.add(pos)

    sure = found | {pos for pos, (label, _) in labels.items() if label in used}
    for pos, (label, _) in labels.items():
        if pos in sure or label in voice_names or _ROLE_LABEL_RE.fullmatch(label):
            found.add(pos)

    # A list of speakers can also name some who have no lines in this script
    for is_run, group in groupby(range(len(content)), key=labels.__contains__):
        run = list(group)
        if not is_run:
            continue
        last_sure = max((pos for pos in run if pos in sure), default=-1)
        is_list = any(labels[pos][0] in used for pos in run) or (
            run[0] == 0 and run[-1] + 1 in by_name and not own_ids
        )
        voices: set[str] = set()
        for pos in run:
            label, vid = labels[pos]
            if pos < last_sure or (is_list and vid not in voices and not _is_everyday(label)):
                found.add(pos)
            voices.add(vid)
            if pos in found and len(run) > 1:
                given.setdefault(vid, label)

    # The rest are names only if the script is in blocks, where every name has untagged lines below
    # it. If they all have one and the same voice, they aren't different speakers but lines to say.
    rest = {pos: labels[pos] for pos in labels if pos not in found}
    one_voice = len({x for x, _ in rest.values()}) > 1 and len({vid for _, vid in labels.values()}) == 1
    if not own_ids and not one_voice and all(
        pos + 1 in untagged and not _is_everyday(label) and given.get(vid, label) == label
        for pos, (label, vid) in rest.items()
    ):
        found.update(rest)
    return {content[pos][0] for pos in found}


def _short_voice_name(name: str) -> str:
    """'Adam - Compelling' -> 'adam', 'Liam – Energetic' -> 'liam'."""
    return re.split(r"[-–—]", name.strip().lower(), maxsplit=1)[0].strip()


def _catalog_entries(voice_catalog: object) -> list[tuple[str, str, str]]:
    """
    Normalize an account voice catalog to [(name, voice_id, category)] with the user's own
    voices (library, cloned, professional...) BEFORE ElevenLabs' premade ones, so a script
    name like "adam" picks *your* Adam rather than the built-in Adam.
    Accepts the legacy {name: voice_id} dict or a list of {name, voice_id, category}.
    """
    if not voice_catalog:
        return []
    if isinstance(voice_catalog, dict):
        items: list[object] = [
            {"name": k, "voice_id": v, "category": "unknown"} for k, v in voice_catalog.items()
        ]
    else:
        items = list(voice_catalog)  # type: ignore[call-overload]

    entries: list[tuple[str, str, str]] = []
    for item in items:
        if isinstance(item, dict):
            name, vid, cat = item.get("name"), item.get("voice_id"), item.get("category")
        else:
            name = getattr(item, "name", None)
            vid = getattr(item, "voice_id", None)
            cat = getattr(item, "category", None)
        if name and vid:
            entries.append((str(name).strip(), str(vid).strip(), str(cat or "unknown")))
    entries.sort(key=lambda e: 1 if e[2] == "premade" else 0)  # stable: keeps order within groups
    return entries


def parse_script_text(
    raw_text: str,
    source_name: str = "script.txt",
    default_voice_id: str = DEFAULT_VOICE_ID,
    default_speaker: str = DEFAULT_VOICE_NAME,
    voice_catalog: object = None,
) -> list[ScriptLine]:
    """
    Universal, forgiving script parser. Accepts virtually any format:
      - `dialogue - speaker VOICE ID: <id>`
      - `dialogue VOICE ID: <id>` (that line only, in that voice)
      - `dialogue - speaker` or `dialogue — speaker` or `dialogue | speaker`
      - `speaker: dialogue` or `[speaker] dialogue` or `**speaker:** dialogue`
      - `dialogue | speaker | <voice_id>` or `dialogue - <voice_id>`
      - Screenplay blocks (`speaker:` or `speaker VOICE ID: <id>` on its own line, then that
        speaker's lines), or a list of speakers with their VOICE IDs
      - `x = <id>` always names a speaker. `x VOICE ID: <id>` can also be a short line to say:
        see _find_speaker_definitions
      - Plain text lines with no speaker/ID at all (the last named speaker, else the default voice)

    Every line records how its voice was chosen (ScriptLine.voice_source):
      tag     - a VOICE ID given for that speaker anywhere in the script (it also applies
                to the speaker's earlier, untagged lines), or a "name = <id>" alias
      name    - a voice with that name: your account's own voices first, then its premade
                voices, then ElevenLabs' built-in list
      auto    - no match: a built-in voice that no other speaker in the script uses
      default - no speaker on the line and none before it: the default voice
    """
    cleaned_text = raw_text.lstrip("\ufeff")

    # Name lookup, highest priority first: account voices (yours before premade), then built-ins
    name_index: dict[str, tuple[str, str, str]] = {}  # name key -> (voice_id, display name, category)
    voice_meta: dict[str, tuple[str, str]] = {}  # voice_id -> (display name, category)
    for name, vid, cat in _catalog_entries(voice_catalog):
        voice_meta.setdefault(vid, (name, cat))
        for key in (name.lower(), _short_voice_name(name)):
            if key and key not in name_index:
                name_index[key] = (vid, name, cat)
    for name, vid in BUILTIN_PREMADE_VOICES:
        builtin_label = f"{name.title()} (built-in)"
        voice_meta.setdefault(vid, (builtin_label, "premade"))
        name_index.setdefault(name, (vid, builtin_label, "premade"))

    fallback_pool: list[str] = [default_voice_id] + [
        vid for _, vid in BUILTIN_PREMADE_VOICES if vid != default_voice_id
    ]

    content: list[tuple[int, str]] = []  # (line number, cleaned line) for every non-empty line
    for line_no, raw_line in enumerate(cleaned_text.splitlines(), start=1):
        # Collapse runs of whitespace: harmless for speech, and keeps every regex below linear
        stripped = re.sub(r"\s+", " ", raw_line).strip()
        if not stripped or stripped.startswith("#"):
            continue
        # Remove optional list numbering and markdown bold on a leading speaker ("1. **Adam**: ...")
        work = LEADING_NUM_RE.sub("", stripped)
        content.append((line_no, BOLD_PREFIX_RE.sub(r"\1 ", work).strip()))

    definitions = _find_speaker_definitions(content, name_index)

    def run_pass(
        tagged: dict[str, str], reserved: set[str]
    ) -> tuple[list[ScriptLine], dict[str, str]]:
        """
        One parse pass. `tagged` = speaker key -> first VOICE ID given for that speaker;
        `reserved` = voices chosen anywhere in the script, which auto-picks must avoid.
        Lines with only a VOICE ID come back with speaker "" and are named after the last pass.
        """
        lines: list[ScriptLine] = []
        known: dict[str, tuple[str, str]] = {k: (v, "tag") for k, v in tagged.items()}
        used_ids: set[str] = set(tagged.values()) | reserved
        first_tags: dict[str, str] = {}
        active: tuple[str, str, str] | None = None  # (speaker, voice_id, source)

        def remember(speaker: str, vid: str, source: str) -> None:
            key = speaker.strip().lower()
            known[key] = (vid, source)
            used_ids.add(vid)
            if source == "tag":
                first_tags.setdefault(key, vid)

        def resolve(speaker: str) -> tuple[str, str]:
            key = speaker.strip().lower()
            if key in known:
                return known[key]
            hit = name_index.get(key)
            if hit is None:
                # Partial match: "jack" <-> "jack john"
                hit = next(
                    (
                        val
                        for cand, val in name_index.items()
                        if cand.startswith(key + " ") or key.startswith(cand + " ")
                    ),
                    None,
                )
            if hit is not None:
                result = (hit[0], "name")
            else:
                free = [v for v in fallback_pool if v not in used_ids]
                result = (free[0] if free else fallback_pool[len(known) % len(fallback_pool)], "auto")
            remember(speaker, *result)
            return result

        for line_no, work in content:
            # 1. A speaker's voice ("@adam = ID" or "adam VOICE ID: ID" naming a speaker)
            if line_no in definitions:
                alias = VOICE_ALIAS_RE.match(work)
                spk = alias.group("speaker").strip()
                vid = alias.group("voice_id").strip()
                remember(spk, vid, "tag")
                active = (spk, vid, "tag")
                continue

            # 2. Standalone screenplay speaker header ("Adam:" or "[Adam]")
            hdr_match = SPEAKER_HEADER_RE.match(work)
            if hdr_match:
                spk = (hdr_match.group("b_spk") or hdr_match.group("c_spk") or "").strip()
                if spk:
                    vid, src = resolve(spk)
                    active = (spk, vid, src)
                    continue

            # 3. A line to say
            speaker, text, explicit_voice_id = _split_dialogue_line(
                work, lambda k: k in known or k in name_index
            )
            if not text:
                continue

            # 4. Its voice (NEVER fails on plain text!)
            if speaker and explicit_voice_id:
                voice_id, source = explicit_voice_id, "tag"
                remember(speaker, voice_id, source)
                active = (speaker, voice_id, source)
            elif explicit_voice_id:
                # Only a VOICE ID, no name: it applies to this line alone, so untagged lines
                # after it go back to the last named speaker or the default voice
                speaker, voice_id, source = "", explicit_voice_id, "tag"
                used_ids.add(voice_id)
            elif speaker:
                voice_id, source = resolve(speaker)
                active = (speaker, voice_id, source)
            elif active:
                speaker, voice_id, source = active
            else:
                speaker, voice_id, source = default_speaker, default_voice_id, "default"
                used_ids.add(voice_id)
                active = (speaker, voice_id, source)

            v_name, v_cat = voice_meta.get(voice_id, (None, None))
            lines.append(
                ScriptLine(
                    line_number=line_no,
                    text=text,
                    speaker=speaker,
                    voice_id=voice_id,
                    voice_source=source,
                    voice_name=v_name,
                    voice_category=v_cat,
                )
            )

        return lines, first_tags

    lines, tags = run_pass({}, set())
    if tags or any(l.voice_source == "auto" for l in lines):
        # Second pass, so a speaker's VOICE ID also covers their lines ABOVE the tagged one,
        # and an auto-picked voice can't be one that another speaker gets further down.
        chosen = {l.voice_id for l in lines if l.voice_source != "auto"}
        lines, _ = run_pass(tags, chosen)

    if not lines:
        raise ValueError(f"No dialogue lines found in {source_name}.")

    # Lines with only a VOICE ID: use the speaker who has that voice, else the default speaker's
    # name for the default voice, else the voice's own name ("Laura"), else the start of the ID
    speaker_of: dict[str, str] = {}
    taken: set[str] = set()
    named = [(line.voice_id, line.speaker) for line in lines if line.speaker]
    named += [
        (m.group("voice_id").strip(), m.group("speaker").strip())
        for m in (VOICE_ALIAS_RE.match(work) for line_no, work in content if line_no in definitions)
    ]
    for vid, name in named:
        speaker_of.setdefault(vid, name)
        taken.add(name.strip().lower())
    for line in lines:
        if line.speaker:
            continue
        if line.voice_id not in speaker_of:
            options = [default_speaker] if line.voice_id == default_voice_id else []
            if line.voice_name:
                options += [re.split(r"\s+-\s+|[–—(]", line.voice_name, maxsplit=1)[0].strip(), line.voice_name]
            label = next((o for o in options if o and o.strip().lower() not in taken), line.voice_id[:8])
            speaker_of[line.voice_id] = label
            taken.add(label.strip().lower())
        line.speaker = speaker_of[line.voice_id]

    return lines


def summarize_voices(
    lines: list[ScriptLine],
    voice_catalog: object = None,
) -> tuple[list[dict[str, object]], list[str]]:
    """
    One entry per speaker and voice (script order) saying which voice it got and why, plus
    plain-English warnings for anything that would otherwise happen silently: auto-picked
    voices, names that match several of your voices, voices missing from the account, and
    different speakers sharing one voice. Pass the account's voice catalog to check those.
    """
    entries = _catalog_entries(voice_catalog)
    account_ids = {vid for _, vid, _ in entries} if entries else None

    by_key: dict[tuple[str, str], dict[str, object]] = {}
    for line in lines:
        key = (line.speaker.strip().lower(), line.voice_id)
        if key not in by_key:
            by_key[key] = {
                "speaker": line.speaker,
                "voice_id": line.voice_id,
                "source": line.voice_source,
                "voice_name": line.voice_name,
                "voice_category": line.voice_category,
                "in_account": None if account_ids is None else line.voice_id in account_ids,
                "lines": 0,
            }
        by_key[key]["lines"] = int(by_key[key]["lines"]) + 1  # type: ignore[arg-type]
    voices = list(by_key.values())

    warnings: list[str] = []
    for v in voices:
        spk = v["speaker"]
        label = v["voice_name"] or v["voice_id"]
        if v["source"] == "auto":
            warnings.append(
                f"\"{spk}\" doesn't match any voice name, so it was given {label}. "
                f"Add \"VOICE ID: <id>\" to that speaker's line to choose the voice yourself."
            )
        elif v["source"] == "name":
            name_key = str(spk).strip().lower()
            others = [
                n for n, vid, cat in entries
                if cat != "premade" and vid != v["voice_id"] and name_key in (n.lower(), _short_voice_name(n))
            ]
            if others:
                warnings.append(
                    f"\"{spk}\" also matches {', '.join(others)}; using {label}. "
                    f"Add \"VOICE ID: <id>\" to pick a different one."
                )
            elif account_ids is None and v["voice_category"] == "premade":
                warnings.append(
                    f"\"{spk}\" was matched by name to {label}, one of ElevenLabs' standard voices. "
                    f"If you meant a voice from your own account, add its VOICE ID."
                )
        if v["in_account"] is False:
            warnings.append(
                f"\"{spk}\" uses voice {v['voice_id']}, which isn't in this ElevenLabs account's voices. "
                f"Add it to My Voices first (Voice Library -> Add), or fix the ID."
            )

    speakers_by_voice: dict[str, list[str]] = {}
    for v in voices:
        names = speakers_by_voice.setdefault(str(v["voice_id"]), [])
        if str(v["speaker"]).lower() not in (n.lower() for n in names):
            names.append(str(v["speaker"]))
    for vid, spks in speakers_by_voice.items():
        if len(spks) > 1:
            warnings.append(f"{' and '.join(spks)} all use the same voice ({vid}), so they will sound identical.")

    return voices, warnings


def parse_script_file(script_path: Path, voice_catalog: object = None) -> list[ScriptLine]:
    """Parse a .txt script file into ordered ScriptLine entries."""
    if not script_path.exists():
        raise FileNotFoundError(
            f"Script file not found: {script_path}\n"
            f"Put your dialogue lines in '{DEFAULT_SCRIPT_FILE}' or pass a .txt path."
        )

    raw_text = script_path.read_text(encoding="utf-8-sig")
    return parse_script_text(raw_text, source_name=script_path.name, voice_catalog=voice_catalog)


def ensure_ffmpeg() -> str:
    """Verify ffmpeg is available on PATH and return its executable path."""
    ffmpeg_path = shutil.which("ffmpeg")
    if not ffmpeg_path:
        raise RuntimeError(
            "FFmpeg was not found on your system PATH.\n"
            "Install FFmpeg (e.g. `winget install Gyan.FFmpeg`) and restart your terminal."
        )
    return ffmpeg_path


def build_atempo_filter(speed: float) -> str:
    """Build a safe chained FFmpeg atempo filter string for any positive speed factor."""
    if not math.isfinite(speed) or speed <= 0:
        raise ValueError("Speed must be a finite number greater than 0.")
    if abs(speed - 1.0) < 1e-4:
        return "anull"

    factors: list[float] = []
    remaining = speed
    while remaining > 2.0:
        factors.append(2.0)
        remaining /= 2.0
    while remaining < 0.5:
        factors.append(0.5)
        remaining /= 0.5
    factors.append(remaining)
    return ",".join(f"atempo={f:.6f}" for f in factors)


def extract_api_error(exc: Exception) -> tuple[int | None, str, str | None]:
    """Extract (status_code, clean_message, error_code) from ElevenLabs SDK exceptions."""
    status_code = getattr(exc, "status_code", None)
    body = getattr(exc, "body", None)
    if isinstance(body, dict):
        detail = body.get("detail")
        if isinstance(detail, dict):
            msg = str(detail.get("message") or exc)
            code = detail.get("code") or detail.get("status")
            return status_code, msg, str(code) if code else None
        if isinstance(detail, str):
            return status_code, detail, None
    return status_code, str(exc), None


def list_account_voices(client: ElevenLabs) -> int:
    """Print all voices available on the configured ElevenLabs account."""
    try:
        voices = client.voices.get_all().voices
    except Exception as exc:  # noqa: BLE001
        _, msg, _ = extract_api_error(exc)
        print(f"ERROR fetching voices: {msg}")
        return 1

    print("=" * 78)
    print(f"  Available Voices on Your ElevenLabs Account ({len(voices)} total)")
    print("=" * 78)
    print(f"  {'NAME':<38} | {'VOICE ID':<22} | CATEGORY")
    print("-" * 78)
    for v in voices:
        name = (v.name or "Unnamed")[:38]
        cat = getattr(v, "category", "unknown") or "unknown"
        print(f"  {name:<38} | {v.voice_id:<22} | {cat}")
    print("=" * 78)
    print("Tip: 'premade' voices work on all plans (including Free).")
    print("     'professional'/library voices require a paid ElevenLabs API plan.")
    return 0


def model_max_chars(model_id: str) -> int:
    """Longest text ElevenLabs accepts in one request for this model."""
    limit = MODEL_MAX_CHARS.get(model_id, UNKNOWN_MODEL_MAX_CHARS)
    if uses_website_dialogue(model_id):
        limit = min(limit, DIALOGUE_MAX_CHARS)
    return limit


def fetch_tts_models(client: ElevenLabs) -> list[dict[str, object]]:
    """Text-to-speech models the account can use, in the order ElevenLabs lists them."""
    models: list[dict[str, object]] = []
    for m in client.models.list():
        if not getattr(m, "can_do_text_to_speech", False):
            continue
        model_id = str(m.model_id)
        max_chars = getattr(m, "maximum_text_length_per_request", None) or model_max_chars(model_id)
        if uses_website_dialogue(model_id):
            max_chars = min(max_chars, DIALOGUE_MAX_CHARS)
        models.append(
            {
                "model_id": model_id,
                "name": getattr(m, "name", None) or model_id,
                "max_chars": max_chars,
                "native_speed": model_id in NATIVE_SPEED_MODELS,
                "website_dialogue": uses_website_dialogue(model_id),
            }
        )
    return models


def list_tts_models(client: ElevenLabs) -> int:
    """Print the text-to-speech models on the configured ElevenLabs account."""
    try:
        models = fetch_tts_models(client)
    except Exception as exc:  # noqa: BLE001
        _, msg, _ = extract_api_error(exc)
        print(f"ERROR fetching models: {msg}")
        return 1

    print("=" * 78)
    print("  Text-to-Speech Models on Your ElevenLabs Account")
    print("=" * 78)
    for m in models:
        how = "after or native" if m["native_speed"] else "after only"
        print(f"  {m['model_id']:<26} | {str(m['name'])[:24]:<24} | max {m['max_chars']:>6} chars | speed-up: {how}")
    print("=" * 78)
    print("Use with --model <model_id>. Pick the same model you use on the ElevenLabs website.")
    return 0


TRAILING_CONTINUATION_WORDS = {
    "a", "an", "the", "to", "of", "in", "on", "at", "for", "with", "from", "by",
    "and", "or", "but", "so", "if", "that", "this", "these", "those", "most",
    "very", "really", "super", "left", "is", "are", "was", "were", "be", "been",
    "my", "your", "his", "her", "their", "our", "its", "has", "have", "had",
}


def merge_consecutive_speaker_lines(
    lines: list[ScriptLine],
    max_chars: int = MAX_MERGED_CHARS,
) -> list[ScriptLine]:
    """
    Merge consecutive lines from the same voice_id into one natural spoken block.
    Prevents ElevenLabs from resetting pitch/energy and adding unnatural period drops
    between consecutive fragments of the same speaker. A block never grows past
    max_chars, so a long single-voice script can't turn into one giant request.
    """
    if not lines:
        return []

    merged: list[ScriptLine] = []
    for item in lines:
        next_text = item.text.strip()
        if (
            not merged
            or merged[-1].voice_id != item.voice_id
            or len(merged[-1].text) + 2 + len(next_text) > max_chars
        ):
            merged.append(replace(item, text=next_text))
            continue

        prev_text = merged[-1].text.rstrip()
        if not prev_text:
            merged[-1].text = next_text
            continue

        # Decide whether to join with a space (fragment continuation) or period (sentence boundary)
        if prev_text[-1] in ".!?,;:—–-":
            sep = " "
        else:
            prev_words = prev_text.split()
            last_word = re.sub(r"[^a-zA-Z']", "", prev_words[-1]).lower() if prev_words else ""
            if len(prev_words) >= 5 and last_word not in TRAILING_CONTINUATION_WORDS:
                sep = ". "
            else:
                sep = " "

        merged[-1].text = f"{prev_text}{sep}{next_text}"

    return merged


def split_speed_factors(
    speed: float,
    mode: str = DEFAULT_SPEED_MODE,
    model_id: str | None = None,
) -> tuple[float, float]:
    """
    Split the requested speed into (ElevenLabs speed, FFmpeg speed-up after generation).
      "after":  ElevenLabs speaks at 1.0 (sounds exactly like the website); FFmpeg does it all.
      "native": ElevenLabs' own speed setting (0.7..1.2) first; FFmpeg only for the remainder.
    Models that don't take a speed setting always use "after".
    """
    if not math.isfinite(speed) or speed <= 0:
        raise ValueError("Speed must be a finite number greater than 0.")
    if mode not in SPEED_MODES:
        raise ValueError(f"Speed mode must be one of: {', '.join(SPEED_MODES)}.")
    if mode == "after" or (model_id is not None and model_id not in NATIVE_SPEED_MODELS):
        native_speed = 1.0
    else:
        native_speed = max(0.7, min(1.2, speed))
    post_speed = speed / native_speed
    if abs(post_speed - 1.0) < 1e-3:
        post_speed = 1.0
    return round(native_speed, 3), post_speed


@dataclass
class VoiceInfo:
    voice_id: str
    status: str  # "ok", "missing" (not in this account) or "unknown" (couldn't check)
    name: str | None = None
    category: str | None = None
    settings: dict[str, object] | None = None
    error: str | None = None


class VoiceNotAvailableError(RuntimeError):
    """A script voice isn't in the account. Raised before any credits are spent."""


def fetch_voice_info(client: ElevenLabs, voice_id: str) -> VoiceInfo:
    """Look up a voice's real name, category and saved settings (read-only, costs no credits)."""
    try:
        voice = client.voices.get(voice_id=voice_id)
    except Exception as exc:  # noqa: BLE001
        status_code, msg, code = extract_api_error(exc)
        not_found = status_code in (400, 404) and "not_found" in f"{code} {msg}".lower().replace(" ", "_")
        return VoiceInfo(voice_id, "missing" if not_found else "unknown", error=msg)
    raw_settings = getattr(voice, "settings", None)
    settings = raw_settings.model_dump() if hasattr(raw_settings, "model_dump") else None
    return VoiceInfo(
        voice_id,
        "ok",
        name=getattr(voice, "name", None),
        category=getattr(voice, "category", None),
        settings=settings,
    )


def check_script_voices(client: ElevenLabs, lines: list[ScriptLine]) -> dict[str, VoiceInfo]:
    """
    Look up every voice the script uses BEFORE generating anything. Raises
    VoiceNotAvailableError naming each speaker whose voice isn't in this account,
    instead of failing halfway through a paid run.
    """
    speakers_by_voice: dict[str, list[str]] = {}
    for line in lines:
        names = speakers_by_voice.setdefault(line.voice_id, [])
        if line.speaker not in names:
            names.append(line.speaker)

    infos = {vid: fetch_voice_info(client, vid) for vid in speakers_by_voice}
    missing = [info for info in infos.values() if info.status == "missing"]
    if missing:
        details = "\n".join(
            f"  - {', '.join(speakers_by_voice[i.voice_id])}: voice {i.voice_id} isn't in this ElevenLabs account"
            for i in missing
        )
        raise VoiceNotAvailableError(
            "Stopped before generating anything - some voices can't be used with this API key:\n"
            f"{details}\n"
            "  -> Use the API key of the ElevenLabs account you make your voiceovers with, and make sure\n"
            "     each voice is in that account's My Voices (Voice Library -> Add to My Voices)."
        )
    return infos


def build_voice_settings(
    model_id: str,
    saved_settings: dict[str, object] | None,
    native_speed: float,
) -> VoiceSettings | None:
    """
    Settings to send with each request. At normal speed we send NONE, so ElevenLabs uses the
    voice's own saved settings - exactly what the website does. Only when ElevenLabs' speed
    setting is used do we send the saved settings plus the speed (only fields the model takes).
    """
    if abs(native_speed - 1.0) < 1e-3:
        return None
    saved = saved_settings or {}

    def pick(key: str, default: object) -> object:
        value = saved.get(key)
        return default if value is None else value

    kwargs: dict[str, object] = {
        "stability": pick("stability", 0.5),
        "similarity_boost": pick("similarity_boost", 0.75),
        "speed": native_speed,
    }
    if model_id in STYLE_MODELS:
        kwargs["style"] = pick("style", 0.0)
    if model_id in SPEAKER_BOOST_MODELS:
        kwargs["use_speaker_boost"] = pick("use_speaker_boost", True)
    return VoiceSettings(**kwargs)


def settings_fingerprint(saved_settings: dict[str, object] | None) -> str:
    """Stable cache-key part: editing a voice's settings on the website invalidates old takes."""
    if not saved_settings:
        return "saved:unknown"
    return "saved:" + ",".join(
        f"{k}={saved_settings[k]}" for k in sorted(saved_settings) if saved_settings[k] is not None
    )


def generate_line_audio(
    client: ElevenLabs,
    line: ScriptLine,
    model_id: str,
    cache_dir: Path,
    use_cache: bool,
    previous_text: str | None = None,
    next_text: str | None = None,
    native_speed: float = 1.0,
    voice_settings: VoiceSettings | None = None,
    max_retries: int = 3,
    settings_key: str = "",
) -> tuple[bytes, bool]:
    """Generate MP3 audio bytes for one line via ElevenLabs (with local caching)."""
    dialogue = uses_website_dialogue(model_id)
    if dialogue or model_id not in CONTEXT_TEXT_MODELS:
        # The website makes each line on its own; newer models (v3/v4) also don't document
        # previous/next-line context over TTS, so never send it for them
        previous_text = next_text = None
    if dialogue:
        voice_settings = None  # Dialogue uses its own settings, the same ones as the website

    sent_settings = voice_settings.model_dump(exclude_none=True) if voice_settings is not None else None
    if dialogue:
        settings_part = "dialogue:" + json.dumps(WEBSITE_DIALOGUE_SETTINGS, sort_keys=True)
    elif sent_settings:
        settings_part = json.dumps(sent_settings, sort_keys=True)
    else:
        settings_part = settings_key
    cache_key_payload = "|".join(
        [
            line.voice_id,
            model_id,
            DEFAULT_OUTPUT_FORMAT,
            f"spd={native_speed:.3f}",
            settings_part,
            line.text,
            previous_text or "",
            next_text or "",
        ]
    )
    cache_hash = hashlib.sha256(cache_key_payload.encode("utf-8")).hexdigest()[:16]
    cache_file = cache_dir / f"{cache_hash}.mp3"

    if use_cache and cache_file.exists() and cache_file.stat().st_size > 0:
        try:
            return cache_file.read_bytes(), True
        except OSError:
            pass  # Cache file vanished or is locked: just generate it again

    kwargs: dict[str, object] = {
        "voice_id": line.voice_id,
        "text": line.text,
        "model_id": model_id,
        "output_format": DEFAULT_OUTPUT_FORMAT,
    }
    if voice_settings is not None:
        kwargs["voice_settings"] = voice_settings
    if previous_text:
        kwargs["previous_text"] = previous_text
    if next_text:
        kwargs["next_text"] = next_text

    audio_bytes: bytes | None = None
    last_err: Exception | None = None
    for attempt in range(1, max_retries + 1):
        try:
            if dialogue:
                audio_stream = client.text_to_dialogue.convert(
                    inputs=[DialogueInput(text=line.text, voice_id=line.voice_id)],
                    model_id=model_id,
                    settings=ToDialogueSettingsResponseModel(**WEBSITE_DIALOGUE_SETTINGS),
                    output_format=DEFAULT_OUTPUT_FORMAT,
                )
            else:
                audio_stream = client.text_to_speech.convert(**kwargs)
            audio_bytes = b"".join(chunk for chunk in audio_stream if chunk)
            if not audio_bytes:
                raise RuntimeError("ElevenLabs returned an empty audio stream.")
            break
        except Exception as exc:  # noqa: BLE001
            audio_bytes = None
            last_err = exc
            status_code, clean_msg, err_code = extract_api_error(exc)

            # Fail fast on non-transient client/plan/auth errors (400/401/402/403/404/422)
            if status_code in {400, 401, 402, 403, 404, 422}:
                hint = ""
                if status_code == 402 or err_code == "paid_plan_required":
                    hint = (
                        "\n  -> This is a Voice Library / professional voice. ElevenLabs only allows "
                        "those over the API on paid plans."
                        "\n  -> Use the API key of your paid ElevenLabs account, or pick a built-in voice."
                    )
                elif status_code == 401:
                    hint = (
                        "\n  -> Check your ElevenLabs API key "
                        "(web app: the key button; CLI: ELEVENLABS_API_KEY in .env)."
                    )
                elif status_code == 404 or "not_found" in str(err_code or ""):
                    hint = "\n  -> That voice isn't in this account. Add it to My Voices, or fix the VOICE ID."
                raise RuntimeError(
                    f"ElevenLabs API error (HTTP {status_code}) for '{line.speaker}' "
                    f"({line.voice_id}): {clean_msg}{hint}"
                ) from exc

            if attempt < max_retries:
                wait_s = attempt * 2.0
                print(
                    f"    [retry {attempt}/{max_retries - 1}] Transient error ({clean_msg}); "
                    f"waiting {wait_s:.0f}s..."
                )
                time.sleep(wait_s)

    if audio_bytes is None:
        _, clean_msg, _ = extract_api_error(last_err) if last_err else (None, "Unknown error", None)
        raise RuntimeError(
            f"Failed to generate audio for line {line.line_number} "
            f"({line.speaker} / {line.voice_id}): {clean_msg}"
        ) from last_err

    # Cache only after success and outside the retry loop: a disk problem must never
    # trigger a second (billed) generation. Write-then-rename so readers never see half a file.
    try:
        cache_dir.mkdir(parents=True, exist_ok=True)
        tmp_file = cache_file.with_name(f"{cache_file.stem}.{uuid.uuid4().hex[:8]}.tmp")
        tmp_file.write_bytes(audio_bytes)
        os.replace(tmp_file, cache_file)
    except OSError:
        pass
    return audio_bytes, False


def decode_and_speedup(
    mp3_bytes: bytes,
    ffmpeg_path: str,
    speed: float,
    sample_rate: int = SAMPLE_RATE,
) -> np.ndarray:
    """Decode MP3 bytes and apply pitch-preserving speedup via FFmpeg -> float32 mono PCM."""
    atempo_chain = build_atempo_filter(speed)
    cmd = [
        ffmpeg_path,
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        "pipe:0",
        "-af",
        atempo_chain,
        "-ac",
        "1",
        "-ar",
        str(sample_rate),
        "-f",
        "f32le",
        "pipe:1",
    ]
    proc = subprocess.run(cmd, input=mp3_bytes, capture_output=True, check=False, timeout=60)
    if proc.returncode != 0:
        err_msg = proc.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"FFmpeg decode/speedup failed: {err_msg}")

    return np.frombuffer(proc.stdout, dtype=np.float32).copy()


def crossfade_concat(
    segments: list[np.ndarray],
    crossfade_ms: float,
    gap_ms: float = 0.0,
    sample_rate: int = SAMPLE_RATE,
) -> np.ndarray:
    """Stitch audio segments with click-free cosine crossfades (and optional gap)."""
    valid = [seg for seg in segments if seg.size > 0]
    if not valid:
        return np.zeros(0, dtype=np.float32)
    if len(valid) == 1:
        return valid[0].copy()

    gap_samples = max(0, int(round(gap_ms * sample_rate / 1000.0)))
    xfade_samples = max(0, int(round(crossfade_ms * sample_rate / 1000.0)))

    if gap_samples > 0:
        # With an explicit gap, apply tiny 3ms edge fades so there are zero clicks
        edge_fade = min(int(round(3.0 * sample_rate / 1000.0)), 256)
        silence_gap = np.zeros(gap_samples, dtype=np.float32)
        pieces: list[np.ndarray] = []
        for idx, seg in enumerate(valid):
            s = seg.copy()
            f = min(edge_fade, s.size // 4)
            if f > 1:
                ramp = 0.5 * (1.0 - np.cos(np.linspace(0.0, np.pi, f, dtype=np.float32)))
                s[:f] *= ramp
                s[-f:] *= ramp[::-1]
            pieces.append(s)
            if idx < len(valid) - 1:
                pieces.append(silence_gap)
        return np.concatenate(pieces)

    # Zero-pause seamless cosine crossfade stitching
    result = valid[0].copy()
    for nxt in valid[1:]:
        n = min(xfade_samples, result.size // 2, nxt.size // 2)
        if n <= 1:
            result = np.concatenate([result, nxt])
            continue

        t = np.linspace(0.0, np.pi, n, dtype=np.float32)
        fade_out = 0.5 * (1.0 + np.cos(t))
        fade_in = 0.5 * (1.0 - np.cos(t))

        blended = result[-n:] * fade_out + nxt[:n] * fade_in
        result = np.concatenate([result[:-n], blended, nxt[n:]])

    return result


def remove_silences_flawlessly(
    audio: np.ndarray,
    sample_rate: int = SAMPLE_RATE,
    silence_db: float = DEFAULT_SILENCE_DB,
    min_silence_ms: float = DEFAULT_MIN_SILENCE_MS,
    crossfade_ms: float = DEFAULT_CROSSFADE_MS,
) -> np.ndarray:
    """
    Sample-accurate dual-threshold (hysteresis) silence remover.

    Why this cuts silences cleanly without messing up speech:
      1. Bridges tiny vocal-fry dips (< 24ms) before island filtering so decaying word tails
         never fragment or get chopped off.
      2. Protects short unvoiced plosive release bursts (e.g. final 't'/'k'/'p'/'d' after a
         stop closure) whenever they sit near speech or carry clear consonant energy.
      3. Expands each speech region outward down to a softer tail threshold (-12 dB lower)
         so soft consonants (s, f, h, th, sh) and word endings are 100% preserved.
      4. Measures pause length BEFORE adding safety padding, so every true pause >= min_silence_ms
         is cut accurately while natural stop-consonant closures (< min_silence_ms) stay intact.
      5. Joins remaining segments with cosine crossfades and zero padding overlap -> zero clicks,
         zero stuttering, zero leftover pauses.
    """
    if audio.size == 0:
        return audio

    # Remove DC offset
    audio = audio - float(np.mean(audio))

    frame_ms = 10.0
    hop_ms = 2.0
    frame_len = max(1, int(round(frame_ms * sample_rate / 1000.0)))
    hop_len = max(1, int(round(hop_ms * sample_rate / 1000.0)))

    if audio.size <= frame_len:
        return audio

    # Fast vectorized sliding-window RMS via cumulative sum of squares
    sq = np.square(audio, dtype=np.float64)
    csum = np.concatenate(([0.0], np.cumsum(sq)))
    starts = np.arange(0, audio.size - frame_len + 1, hop_len)
    window_mean_sq = (csum[starts + frame_len] - csum[starts]) / frame_len
    rms = np.sqrt(np.maximum(window_mean_sq, 1e-12))
    db = 20.0 * np.log10(rms)

    # Adaptive hysteresis thresholds: tight enough to reject room breaths (~-32dB),
    # adaptive enough so quieter voices aren't over-clipped.
    voiced_frames = db[db > -52.0]
    if voiced_frames.size == 0:
        return audio

    speech_ref_db = float(np.percentile(voiced_frames, 85))
    speech_thresh_db = max(-44.0, min(silence_db, speech_ref_db - 18.0))
    tail_thresh_db = max(-52.0, speech_thresh_db - 10.0)

    is_speech = (db >= speech_thresh_db).copy()
    if not np.any(is_speech):
        return audio

    # Step 1: Bridge tiny micro-dips (< 22ms) caused by vocal fry / glottal pulses
    max_micro_dip_frames = max(1, int(round(22.0 / hop_ms)))
    padded0 = np.concatenate(([False], is_speech, [False]))
    ch0 = np.diff(padded0.astype(np.int8))
    raw_starts = np.where(ch0 == 1)[0]
    raw_ends = np.where(ch0 == -1)[0]
    for k in range(len(raw_starts) - 1):
        if (raw_starts[k + 1] - raw_ends[k]) <= max_micro_dip_frames:
            is_speech[raw_ends[k] : raw_starts[k + 1]] = True

    # Step 2: Locate contiguous speech islands
    padded = np.concatenate(([False], is_speech, [False]))
    changes = np.diff(padded.astype(np.int8))
    island_starts = np.where(changes == 1)[0]
    island_ends = np.where(changes == -1)[0]  # exclusive

    # Keep all real speech islands + protect crisp consonant bursts (e.g. final 't'/'k'/'p')
    # Reject isolated quiet breaths (barely above threshold, <160ms, surrounded by silence)
    # and tiny isolated clicks (<14ms).
    min_isolated_frames = max(1, int(round(14.0 / hop_ms)))
    near_speech_frames = int(round(85.0 / hop_ms))
    max_breath_frames = int(round(160.0 / hop_ms))

    island_peaks = [float(np.max(db[s:e])) for s, e in zip(island_starts, island_ends)]
    major_mask = [
        (int(e - s) >= min_isolated_frames)
        and not (int(e - s) <= max_breath_frames and pk < (speech_thresh_db + 4.0))
        for s, e, pk in zip(island_starts, island_ends, island_peaks)
    ]

    valid_islands: list[tuple[int, int]] = []
    for idx, (f_start, f_end) in enumerate(zip(island_starts, island_ends)):
        dur_frames = int(f_end - f_start)
        peak_db = island_peaks[idx]
        is_major = major_mask[idx]

        # Protect consonant bursts & quiet word tails directly adjacent to real speech
        near_prev = idx > 0 and major_mask[idx - 1] and (f_start - island_ends[idx - 1]) <= near_speech_frames
        near_next = (
            idx + 1 < len(island_starts)
            and major_mask[idx + 1]
            and (island_starts[idx + 1] - f_end) <= near_speech_frames
        )
        strong_burst = dur_frames >= 3 and peak_db >= (speech_thresh_db + 8.0)

        if is_major or near_prev or near_next or strong_burst:
            valid_islands.append((int(f_start), int(f_end)))

    if not valid_islands:
        return audio

    # Step 3: Surgical expansion outward into consonant attack & decaying word release
    # (Tight caps prevent keeping long quiet breaths while preserving crisp s/t/f/p endings)
    max_expand_left = int(round(28.0 / hop_ms))
    max_expand_right = int(round(38.0 / hop_ms))
    num_frames = db.size

    expanded_intervals: list[tuple[int, int]] = []
    for f_start, f_end in valid_islands:
        s_idx = f_start
        steps = 0
        while s_idx > 0 and steps < max_expand_left and db[s_idx - 1] >= tail_thresh_db:
            s_idx -= 1
            steps += 1

        e_idx = f_end
        steps = 0
        while e_idx < num_frames and steps < max_expand_right and db[e_idx] >= tail_thresh_db:
            e_idx += 1
            steps += 1

        samp_start = int(starts[s_idx])
        samp_end = min(audio.size, int(starts[e_idx - 1]) + frame_len)
        expanded_intervals.append((samp_start, samp_end))

    # Step 4: Merge intervals separated by true silences shorter than min_silence_ms
    # (Measured BEFORE safety padding so the pause threshold is exact!)
    min_silence_samples = int(round(min_silence_ms * sample_rate / 1000.0))
    merged: list[list[int]] = [[expanded_intervals[0][0], expanded_intervals[0][1]]]
    for s_start, s_end in expanded_intervals[1:]:
        prev_end = merged[-1][1]
        if s_start - prev_end < min_silence_samples:
            merged[-1][1] = max(prev_end, s_end)
        else:
            merged.append([s_start, s_end])

    # Step 5: Add crisp micro safety padding without ever overlapping adjacent cut segments
    pre_pad_samples = int(round(8.0 * sample_rate / 1000.0))
    post_pad_samples = int(round(10.0 * sample_rate / 1000.0))
    padded_intervals: list[list[int]] = [
        [max(0, s - pre_pad_samples), min(audio.size, e + post_pad_samples)]
        for s, e in merged
    ]
    for k in range(len(padded_intervals) - 1):
        if padded_intervals[k][1] > padded_intervals[k + 1][0]:
            mid = (merged[k][1] + merged[k + 1][0]) // 2
            padded_intervals[k][1] = mid
            padded_intervals[k + 1][0] = mid

    # Step 6: Extract speech segments and stitch seamlessly with cosine crossfades
    segments = [audio[s:e] for s, e in padded_intervals if e > s]
    cleaned = crossfade_concat(
        segments,
        crossfade_ms=crossfade_ms,
        gap_ms=0.0,
        sample_rate=sample_rate,
    )

    # Apply subtle 3ms fade-in/out on clip boundaries
    edge = min(int(round(3.0 * sample_rate / 1000.0)), cleaned.size // 4)
    if edge > 1:
        ramp = 0.5 * (1.0 - np.cos(np.linspace(0.0, np.pi, edge, dtype=np.float32)))
        cleaned[:edge] *= ramp
        cleaned[-edge:] *= ramp[::-1]

    return cleaned


def normalize_loudness(
    audio: np.ndarray,
    target_rms_db: float = DEFAULT_TARGET_RMS_DB,
    peak_ceiling_db: float = -1.0,
) -> np.ndarray:
    """Normalize speech loudness consistently across voices without clipping."""
    if audio.size == 0:
        return audio

    rms = float(np.sqrt(np.mean(np.square(audio, dtype=np.float64))))
    if rms < 1e-6:
        return audio

    target_rms = 10.0 ** (target_rms_db / 20.0)
    gain = target_rms / rms
    # Cap extreme gain boosts on whisper-only clips
    gain = min(gain, 4.0)
    scaled = audio * np.float32(gain)

    # Soft peak protection at peak_ceiling_db
    peak_limit = float(10.0 ** (peak_ceiling_db / 20.0))
    peak = float(np.max(np.abs(scaled)))
    if peak > peak_limit:
        scaled = scaled * np.float32(peak_limit / peak)

    return scaled


def normalize_clips_by_speaker(
    clips: list[np.ndarray],
    voice_ids: list[str],
    target_rms_db: float = DEFAULT_TARGET_RMS_DB,
    peak_ceiling_db: float = -1.0,
) -> list[np.ndarray]:
    """
    Match loudness per speaker across the whole script (instead of pumping tiny
    2-word fragments independently), then protect peaks cleanly.
    """
    if not clips:
        return []

    target_rms = 10.0 ** (target_rms_db / 20.0)
    peak_limit = float(10.0 ** (peak_ceiling_db / 20.0))

    # Compute combined speech RMS per unique voice_id
    sum_sq_by_voice: dict[str, float] = {}
    count_by_voice: dict[str, int] = {}
    for clip, vid in zip(clips, voice_ids):
        if clip.size == 0:
            continue
        sum_sq_by_voice[vid] = sum_sq_by_voice.get(vid, 0.0) + float(np.sum(np.square(clip, dtype=np.float64)))
        count_by_voice[vid] = count_by_voice.get(vid, 0) + clip.size

    gain_by_voice: dict[str, float] = {}
    for vid, total_sq in sum_sq_by_voice.items():
        n = count_by_voice.get(vid, 0)
        if n > 0:
            rms = math.sqrt(total_sq / n)
            gain_by_voice[vid] = min(target_rms / rms, 4.0) if rms >= 1e-6 else 1.0
        else:
            gain_by_voice[vid] = 1.0

    normalized: list[np.ndarray] = []
    for clip, vid in zip(clips, voice_ids):
        if clip.size == 0:
            normalized.append(clip)
            continue
        scaled = clip * np.float32(gain_by_voice.get(vid, 1.0))
        peak = float(np.max(np.abs(scaled)))
        if peak > peak_limit:
            scaled = scaled * np.float32(peak_limit / peak)
        normalized.append(scaled)

    return normalized


def stitch_dialogue_clips(
    clips: list[np.ndarray],
    voice_ids: list[str],
    crossfade_ms: float = DEFAULT_CROSSFADE_MS,
    line_gap_ms: float = DEFAULT_LINE_GAP_MS,
    speaker_gap_ms: float = DEFAULT_SPEAKER_GAP_MS,
    sample_rate: int = SAMPLE_RATE,
) -> np.ndarray:
    """
    Stitch clips with zero pause inside same-speaker lines and a crisp micro-separation
    (speaker_gap_ms, default 25ms) on speaker turns so voices never collide.
    """
    pairs = [(c, v) for c, v in zip(clips, voice_ids) if c.size > 0]
    if not pairs:
        return np.zeros(0, dtype=np.float32)
    if len(pairs) == 1:
        return pairs[0][0].copy()

    result = pairs[0][0].copy()
    prev_vid = pairs[0][1]
    xfade_samples = max(0, int(round(crossfade_ms * sample_rate / 1000.0)))
    edge_fade = min(int(round(4.0 * sample_rate / 1000.0)), 256)

    for nxt, vid in pairs[1:]:
        is_turn_change = vid != prev_vid
        gap_ms = max(line_gap_ms, speaker_gap_ms) if is_turn_change else line_gap_ms
        gap_samples = max(0, int(round(gap_ms * sample_rate / 1000.0)))

        if gap_samples > 0:
            # Clean micro-fade at boundary + crisp separation gap (zero clicks, zero collision)
            s_prev = result
            f_out = min(edge_fade, s_prev.size // 4)
            if f_out > 1:
                ramp_out = 0.5 * (1.0 + np.cos(np.linspace(0.0, np.pi, f_out, dtype=np.float32)))
                s_prev = s_prev.copy()
                s_prev[-f_out:] *= ramp_out

            s_nxt = nxt.copy()
            f_in = min(edge_fade, s_nxt.size // 4)
            if f_in > 1:
                ramp_in = 0.5 * (1.0 - np.cos(np.linspace(0.0, np.pi, f_in, dtype=np.float32)))
                s_nxt[:f_in] *= ramp_in

            gap_arr = np.zeros(gap_samples, dtype=np.float32)
            result = np.concatenate([s_prev, gap_arr, s_nxt])
        else:
            # Seamless zero-pause cosine crossfade
            n = min(xfade_samples, result.size // 2, nxt.size // 2)
            if n <= 1:
                result = np.concatenate([result, nxt])
            else:
                t = np.linspace(0.0, np.pi, n, dtype=np.float32)
                fade_out = 0.5 * (1.0 + np.cos(t))
                fade_in = 0.5 * (1.0 - np.cos(t))
                blended = result[-n:] * fade_out + nxt[:n] * fade_in
                result = np.concatenate([result[:-n], blended, nxt[n:]])

        prev_vid = vid

    return result


def export_audio(
    audio: np.ndarray,
    output_path: Path,
    ffmpeg_path: str,
    sample_rate: int = SAMPLE_RATE,
    bitrate: str = "192k",
) -> None:
    """Encode float32 mono PCM numpy array to MP3 or WAV via FFmpeg."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    pcm_bytes = np.clip(audio, -1.0, 1.0).astype(np.float32).tobytes()

    cmd = [
        ffmpeg_path,
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "f32le",
        "-ar",
        str(sample_rate),
        "-ac",
        "1",
        "-i",
        "pipe:0",
    ]
    if output_path.suffix.lower() == ".wav":
        cmd += ["-c:a", "pcm_s16le", str(output_path)]
    else:
        cmd += ["-c:a", "libmp3lame", "-b:a", bitrate, str(output_path)]

    proc = subprocess.run(cmd, input=pcm_bytes, capture_output=True, check=False, timeout=60)
    if proc.returncode != 0:
        err_msg = proc.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"FFmpeg export failed for {output_path}: {err_msg}")


def format_duration(seconds: float) -> str:
    mins, secs = divmod(seconds, 60.0)
    if mins >= 1:
        return f"{int(mins)}m {secs:05.2f}s"
    return f"{secs:.2f}s"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Generate multi-voice ElevenLabs voiceover from a .txt script, "
            "speed up by 1.2x, and remove all silences flawlessly."
        )
    )
    parser.add_argument(
        "script",
        nargs="?",
        default=DEFAULT_SCRIPT_FILE,
        help=f"Path to the input .txt script file (default: {DEFAULT_SCRIPT_FILE})",
    )
    parser.add_argument(
        "-o",
        "--output",
        default=None,
        help="Output audio path (default: output/<script_name>_final.mp3)",
    )
    parser.add_argument(
        "--speed",
        type=float,
        default=DEFAULT_SPEED,
        help=f"Playback speed multiplier for all voices (default: {DEFAULT_SPEED})",
    )
    parser.add_argument(
        "--speed-mode",
        choices=SPEED_MODES,
        default=DEFAULT_SPEED_MODE,
        help=(
            "How to speed up: 'after' = ElevenLabs reads at normal speed with each voice's own "
            "settings (like the website), then FFmpeg speeds it up; 'native' = ElevenLabs' own "
            f"speed setting, max 1.2x (default: {DEFAULT_SPEED_MODE})"
        ),
    )
    parser.add_argument(
        "--model",
        default=DEFAULT_MODEL_ID,
        help=f"ElevenLabs model ID, see --list-models (default: {DEFAULT_MODEL_ID})",
    )
    parser.add_argument(
        "--silence-db",
        type=float,
        default=DEFAULT_SILENCE_DB,
        help=f"Silence detection threshold in dBFS (default: {DEFAULT_SILENCE_DB})",
    )
    parser.add_argument(
        "--min-silence-ms",
        type=float,
        default=DEFAULT_MIN_SILENCE_MS,
        help=f"Minimum internal silence length in ms to cut (default: {DEFAULT_MIN_SILENCE_MS})",
    )
    parser.add_argument(
        "--line-gap-ms",
        type=float,
        default=DEFAULT_LINE_GAP_MS,
        help=f"Pause in ms between same-speaker lines (default: {DEFAULT_LINE_GAP_MS} = no pauses)",
    )
    parser.add_argument(
        "--speaker-gap-ms",
        type=float,
        default=DEFAULT_SPEAKER_GAP_MS,
        help=f"Crisp separation in ms on speaker changes (default: {DEFAULT_SPEAKER_GAP_MS})",
    )
    parser.add_argument(
        "--no-merge",
        action="store_true",
        help="Do not merge consecutive lines from the same speaker into one generation",
    )
    parser.add_argument(
        "--crossfade-ms",
        type=float,
        default=DEFAULT_CROSSFADE_MS,
        help=f"Crossfade in ms at every cut/join to prevent clicks (default: {DEFAULT_CROSSFADE_MS})",
    )
    parser.add_argument(
        "--wav",
        action="store_true",
        help="Also export a lossless .wav file next to the .mp3",
    )
    parser.add_argument(
        "--save-clips",
        action="store_true",
        help="Also save each processed line as an individual MP3 clip",
    )
    parser.add_argument(
        "--no-cache",
        action="store_true",
        help="Ignore cached API clips and regenerate all lines fresh from ElevenLabs",
    )
    parser.add_argument(
        "--list-voices",
        action="store_true",
        help="List all Voice IDs available on your ElevenLabs account and exit",
    )
    parser.add_argument(
        "--list-models",
        action="store_true",
        help="List the text-to-speech models on your ElevenLabs account and exit",
    )
    parser.add_argument(
        "-y",
        "--yes",
        action="store_true",
        help="Don't ask before using voices that were picked automatically for unmatched speakers",
    )
    return parser.parse_args()


def main() -> int:
    base_dir = Path(__file__).resolve().parent
    load_dotenv(base_dir / ".env")
    load_dotenv()  # Also check current working directory .env if different

    args = parse_args()

    api_key = os.getenv("ELEVENLABS_API_KEY", "").strip()
    if not api_key:
        print("ERROR: ELEVENLABS_API_KEY is not set.")
        print(f"Add your key to {base_dir / '.env'} like:")
        print("  ELEVENLABS_API_KEY=sk_your_key_here")
        return 1

    client = ElevenLabs(api_key=api_key, timeout=45.0)
    if args.list_voices:
        return list_account_voices(client)
    if args.list_models:
        return list_tts_models(client)

    script_path = Path(args.script)
    if not script_path.is_absolute():
        if not script_path.exists() and (base_dir / script_path).exists():
            script_path = base_dir / script_path
        else:
            script_path = script_path.resolve()

    if args.output:
        output_path = Path(args.output).resolve()
    else:
        output_path = base_dir / "output" / f"{script_path.stem}_final.mp3"

    cache_dir = base_dir / ".cache" / "audio"

    print("=" * 64)
    print(f"  ElevenLabs Multi-Voice Generator ({args.speed:g}x Speed | Zero Pauses)")
    print("=" * 64)

    # Your account's voices, so a speaker name like "adam" matches YOUR Adam (read-only, no credits)
    voice_catalog: list[dict[str, object]] | None
    try:
        voice_catalog = [
            {"name": v.name, "voice_id": v.voice_id, "category": getattr(v, "category", None)}
            for v in client.voices.get_all().voices
            if v.name and v.voice_id
        ]
    except Exception as exc:  # noqa: BLE001
        _, msg, _ = extract_api_error(exc)
        print(f"Note: couldn't load your account's voices ({msg}).")
        print("      Speaker names will only match ElevenLabs' standard voices; VOICE ID tags still work.")
        voice_catalog = None

    try:
        ffmpeg_path = ensure_ffmpeg()
        parsed_lines = parse_script_file(script_path, voice_catalog)
        lines = parsed_lines if args.no_merge else merge_consecutive_speaker_lines(parsed_lines)
        native_speed, post_speed = split_speed_factors(args.speed, args.speed_mode, args.model)
        limit = model_max_chars(args.model)
        for item in lines:
            if len(item.text) > limit:
                raise ValueError(
                    f"Line {item.line_number} ({item.speaker}) is {len(item.text):,} characters, but "
                    f"{args.model} takes at most {limit:,} per request. Split it into shorter lines."
                )
        # Look up every voice before spending any credits
        voice_infos = check_script_voices(client, lines)
    except Exception as exc:  # noqa: BLE001
        print(f"\nERROR: {exc}")
        return 1

    for item in parsed_lines + lines:
        info = voice_infos.get(item.voice_id)
        if info is not None and info.name:
            item.voice_name = info.name
            item.voice_category = info.category
    voices, warnings = summarize_voices(parsed_lines, voice_catalog)

    print(f"Script   : {script_path}")
    print(f"Lines    : {len(parsed_lines)} raw -> {len(lines)} spoken blocks")
    print("Voices   :")
    for v in voices:
        name = v["voice_name"] or "(name unknown)"
        cat = f" [{v['voice_category']}]" if v["voice_category"] else ""
        how = {"tag": "VOICE ID", "name": "matched by name", "auto": "AUTO-PICKED", "default": "default voice"}
        print(f"  {str(v['speaker']):<14} -> {name}{cat}  ({how.get(str(v['source']), v['source'])}, {v['voice_id']})")
    print(
        f"Model    : {args.model}"
        + (" (made like the ElevenLabs website: Dialogue, stability 0.5, similarity 1.0)"
           if uses_website_dialogue(args.model) else "")
    )
    if native_speed != 1.0:
        how_fast = f"ElevenLabs speed {native_speed:.2f}x" + (
            f" + FFmpeg {post_speed:.2f}x" if post_speed != 1.0 else ""
        )
    elif post_speed != 1.0:
        how_fast = "ElevenLabs at normal speed " + (
            "like the website" if uses_website_dialogue(args.model) else "with each voice's own settings"
        ) + ", then FFmpeg"
    else:
        how_fast = "normal speed, " + (
            "like the website" if uses_website_dialogue(args.model) else "each voice's own settings"
        )
    print(f"Speed    : {args.speed:g}x ({how_fast})")
    print(
        f"Cuts     : {args.silence_db:.0f}dB | pauses >= {args.min_silence_ms:.0f}ms "
        f"| speaker turn {args.speaker_gap_ms:.0f}ms"
    )
    for w in warnings:
        print(f"WARNING  : {w}")
    print("-" * 64)

    # Never swap voices silently: guessed voices need a yes before credits are spent
    if any(v["source"] == "auto" for v in voices) and not args.yes:
        if sys.stdin is not None and sys.stdin.isatty():
            answer = input("Some speakers got an auto-picked voice (see above). Generate anyway? [y/N] ")
            if answer.strip().lower() not in ("y", "yes"):
                print("Stopped. Add \"VOICE ID: <id>\" for those speakers in the script, then run again.")
                return 1
        else:
            print("ERROR: some speakers got an auto-picked voice (see above).")
            print("       Add \"VOICE ID: <id>\" for them in the script, or run again with --yes.")
            return 1

    # At normal ElevenLabs speed no settings are sent, so each voice uses its own saved
    # settings - the same as generating it on the ElevenLabs website.
    settings_by_voice = {
        vid: build_voice_settings(args.model, info.settings, native_speed) for vid, info in voice_infos.items()
    }
    settings_key_by_voice = {vid: settings_fingerprint(info.settings) for vid, info in voice_infos.items()}
    raw_cleaned_clips: list[np.ndarray] = []
    clip_voice_ids: list[str] = []
    total_raw_secs = 0.0
    clips_dir = output_path.parent / f"{script_path.stem}_clips"

    for idx, line in enumerate(lines, start=1):
        prev_text = (
            lines[idx - 2].text
            if idx >= 2 and lines[idx - 2].voice_id == line.voice_id
            else None
        )
        next_text = (
            lines[idx].text
            if idx < len(lines) and lines[idx].voice_id == line.voice_id
            else None
        )

        preview = line.text if len(line.text) <= 46 else line.text[:43] + "..."
        print(f"[{idx:02d}/{len(lines):02d}] {line.speaker:<10} | \"{preview}\"")

        try:
            mp3_bytes, from_cache = generate_line_audio(
                client=client,
                line=line,
                model_id=args.model,
                cache_dir=cache_dir,
                use_cache=not args.no_cache,
                previous_text=prev_text,
                next_text=next_text,
                native_speed=native_speed,
                voice_settings=settings_by_voice.get(line.voice_id),
                settings_key=settings_key_by_voice.get(line.voice_id, ""),
            )
            sped_audio = decode_and_speedup(
                mp3_bytes=mp3_bytes,
                ffmpeg_path=ffmpeg_path,
                speed=post_speed,
            )
            cleaned_audio = remove_silences_flawlessly(
                audio=sped_audio,
                silence_db=args.silence_db,
                min_silence_ms=args.min_silence_ms,
                crossfade_ms=args.crossfade_ms,
            )
        except Exception as exc:  # noqa: BLE001
            print(f"\nERROR on line {line.line_number}: {exc}")
            return 1

        raw_dur = sped_audio.size / SAMPLE_RATE
        clean_dur = cleaned_audio.size / SAMPLE_RATE
        cut_dur = max(0.0, raw_dur - clean_dur)
        total_raw_secs += raw_dur

        source_tag = "cached" if from_cache else "API"
        print(
            f"        -> {source_tag:6} | {raw_dur:.2f}s -> {clean_dur:.2f}s "
            f"(cut {cut_dur:.2f}s silence)"
        )

        raw_cleaned_clips.append(cleaned_audio)
        clip_voice_ids.append(line.voice_id)

    # Match loudness per speaker (balanced across voices, zero fragment pumping)
    processed_clips = normalize_clips_by_speaker(raw_cleaned_clips, clip_voice_ids)

    if args.save_clips:
        for idx, (line, clip) in enumerate(zip(lines, processed_clips), start=1):
            safe_spk = re.sub(r"[^A-Za-z0-9_-]+", "_", line.speaker).strip("_")
            clip_path = clips_dir / f"{idx:02d}_{safe_spk}.mp3"
            export_audio(clip, clip_path, ffmpeg_path)

    print("-" * 64)
    print("Stitching all voices with crisp turn timing & click-free crossfades...")

    final_audio = stitch_dialogue_clips(
        processed_clips,
        clip_voice_ids,
        crossfade_ms=args.crossfade_ms,
        line_gap_ms=args.line_gap_ms,
        speaker_gap_ms=args.speaker_gap_ms,
    )

    export_audio(final_audio, output_path, ffmpeg_path)
    wav_path: Path | None = None
    if args.wav:
        wav_path = output_path.with_suffix(".wav")
        export_audio(final_audio, wav_path, ffmpeg_path)

    final_secs = final_audio.size / SAMPLE_RATE
    total_saved = max(0.0, total_raw_secs - final_secs)

    print("=" * 64)
    print("  DONE!")
    print(f"  Output MP3      : {output_path}")
    if wav_path:
        print(f"  Output WAV      : {wav_path}")
    if args.save_clips:
        print(f"  Line Clips      : {clips_dir}")
    print(f"  Sped-up Raw     : {format_duration(total_raw_secs)}")
    print(f"  Final Duration  : {format_duration(final_secs)}")
    print(f"  Silence Removed : {format_duration(total_saved)}")
    print("=" * 64)
    return 0


if __name__ == "__main__":
    sys.exit(main())

