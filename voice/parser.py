"""Exact, data-driven command grammar shared by microphone and typed commands."""
from dataclasses import dataclass, field
import json
from pathlib import Path
import re
from time import monotonic

from rapidfuzz import fuzz, process

from core.schemas import Command, UiCommand

DATA = Path(__file__).resolve().parents[1] / "data"


@dataclass
class ParseResult:
    commands: list = field(default_factory=list)
    reasons: list = field(default_factory=list)
    control: str | None = None
    # Clause position is stable when Vosk revises an unfinished utterance.
    positions: list[int] = field(default_factory=list)
    rejected: list[tuple[str, str]] = field(default_factory=list)


class Parser:
    def __init__(self, data_dir=DATA):
        def load(name):
            return json.loads((Path(data_dir) / (name + ".json")).read_text(encoding="utf-8"))

        grammar = load("command_grammar")
        self.actions = load("ui_actions")
        self.controls = grammar["controls"]
        self.separators = set(grammar["separators"])
        if self.separators.intersection(self.controls):
            raise ValueError("Phrase defined in separators and controls")
        self.mishears = grammar["mishears"]
        self.patterns = {p for group in grammar["patterns"].values() for p in group}
        self.lexicon = {}
        def register(phrase, kind, value):
            key = tuple(phrase.split())
            if key in self.lexicon or phrase in self.controls or phrase in self.separators:
                raise ValueError(f"Phrase defined twice: {phrase}")
            self.lexicon[key] = (kind, value)

        for kind, table in [("CARD", load("card_aliases")), ("LOCATION", load("location_aliases")),
                            ("NUMBER", grammar["numbers"])]:
            for phrase, value in table.items():
                register(phrase, kind, value)
        for action, spec in self.actions.items():
            for phrase in spec["aliases"]:
                register(phrase, "UI", action)
        for phrase in grammar["fillers"]:
            register(phrase, "FILLER", None)
        for phrase in self.mishears:
            register(phrase, *self.lexicon[(self.mishears[phrase],)])
        self.length = max(map(len, self.lexicon))
        self.words = {w for phrase in self.lexicon for w in phrase}
        self.vocabulary = sorted(self.words | self.separators | self.controls.keys() | {"[unk]"})
        self.fuzzy_words = sorted(w for w in self.words if len(w) >= 6)

    def normalize(self, text):
        text = re.sub(r"\b2v2\b", "two versus two", text.lower())
        tokens = re.findall(r"\[unk\]|[\w']+", text)
        digits = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight"]
        normalized = []
        for raw in tokens:
            word = digits[int(raw)] if len(raw) == 1 and raw in "12345678" else raw
            if len(word) >= 6 and word not in self.words and word not in self.controls and word not in self.separators:
                hits = process.extract(word, self.fuzzy_words, scorer=fuzz.ratio, limit=2)
                if hits and hits[0][1] >= 85 and (len(hits) == 1 or hits[0][1] - hits[1][1] > 5):
                    word = hits[0][0]
            if not normalized or normalized[-1] != word:
                normalized.append(word)
        return normalized

    def _classify(self, words):
        found = []
        i = 0
        while i < len(words):
            for size in range(min(self.length, len(words) - i), 0, -1):
                key = tuple(words[i:i + size])
                if key in self.lexicon:
                    token = self.lexicon[key]
                    break
            else:
                word = words[i]
                size = 1
                token = ("UNK", word)
            if token[0] != "FILLER" and (not found or found[-1] != token):
                found.append(token)
            i += size
        return found

    def _decide(self, words):
        tokens = self._classify(words)
        unknown = [v for k, v in tokens if k == "UNK"]
        if unknown:
            return None, "unknown words: " + " ".join(unknown)
        pattern = " ".join(k for k, _ in tokens)
        if pattern not in self.patterns:
            return None, "not a command pattern: " + (pattern or "(empty)")
        if pattern == "CARD LOCATION":
            return (Command, tokens[0][1], tokens[1][1]), None
        action = tokens[0][1]
        spec = self.actions[action]
        number = tokens[1][1] if len(tokens) > 1 else None
        if number is None and spec["number"] == "required":
            return None, f"{action} needs a number"
        if number is not None:
            if spec["number"] == "none":
                return None, f"{action} takes no number"
            if number > spec["max_number"]:
                return None, f"{action} accepts 1 through {spec['max_number']}"
        return (UiCommand, action, number), None

    def _can_extend(self, words, decision):
        if decision[0] is UiCommand and decision[2] is None and self.actions[decision[1]]["number"] == "optional":
            return True
        for phrase in self.lexicon:
            for overlap in range(1, min(len(phrase) - 1, len(words)) + 1):
                if tuple(words[-overlap:]) == phrase[:overlap]:
                    changed, _ = self._decide(words + list(phrase[overlap:]))
                    if changed and changed != decision:
                        return True
        return False

    def parse(self, text, timestamp=None, confidence=None, final=True):
        result = ParseResult()
        words = self.normalize(text)
        controls = [self.controls[w] for w in words if w in self.controls]
        if controls:
            result.control = "pause" if "pause" in controls else "resume"
            return result
        clauses = [[]]
        for word in words:
            if word in self.separators:
                if clauses[-1]:
                    clauses.append([])
            else:
                clauses[-1].append(word)
        for pos, clause in enumerate(clauses):
            raw = " ".join(clause)
            while clause and clause[0] == "[unk]":
                clause.pop(0)
            while clause and clause[-1] == "[unk]":
                clause.pop()
            if not clause:
                continue
            decision, reason = self._decide(clause)
            closed = final or pos < len(clauses) - 1
            if reason:
                if closed:
                    result.reasons.append(reason)
                    result.rejected.append((raw, reason))
                continue
            if not closed and self._can_extend(clause, decision):
                continue
            cls, first, second = decision
            result.commands.append(cls(first, second, monotonic() if timestamp is None else timestamp, confidence))
            result.positions.append(pos)
        if final and not result.commands and not result.reasons:
            result.reasons.append("no command heard")
            result.rejected.append((text, result.reasons[-1]))
        return result
