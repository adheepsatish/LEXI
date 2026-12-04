import json
import shutil

import pytest

from core.schemas import Command, UiCommand
from voice.parser import DATA, Parser


@pytest.fixture(scope="module")
def parser():
    return Parser()


def actions(result):
    return [(c.card, c.location) if isinstance(c, Command) else (c.action, c.number)
            for c in result.commands]


def test_order_and_stutter(parser):
    result = parser.parse("[unk] please drop valk valk mid then deck two also fire fire ball right bridge [unk]", 4, .82)
    assert actions(result) == [("valkyrie", "middle"), ("select_deck", 2), ("fireball", "right_bridge")]
    assert all(c.timestamp == 4 and c.confidence == .82 for c in result.commands)


@pytest.mark.parametrize("text,reason", [
    ("mid valk", "not a command pattern: LOCATION CARD"),
    ("valk [unk] mid", "unknown words: [unk]"),
    ("deck", "select_deck needs a number"), ("deck six", "select_deck accepts 1 through 5"),
    ("banana", "unknown words: banana"), ("left bridge", "not a command pattern: LOCATION"),
])
def test_reasons(parser, text, reason):
    assert parser.parse(text).reasons == [reason]


@pytest.mark.parametrize("partial,expected", [
    ("valk left", []), ("valk right", []), ("deck", []), ("open chest", []),
    ("valk left then", [("valkyrie", "left_bridge")]),
    ("open chest then", [("open_chest", None)]), ("open chest three", [("open_chest", 3)]),
    ("valk behind king", [("valkyrie", "behind_king")]),
    ("back", [("back", None)]), ("hug right back", [("hog_rider", "right_back")]),
    ("night center", [("knight", "middle")]), ("walk left back", [("valkyrie", "left_back")]),
    ("firebal mid", [("fireball", "middle")]), ("firebal right bridgee", [("fireball", "right_bridge")]),
])
def test_streaming(parser, partial, expected):
    assert actions(parser.parse(partial, final=False)) == expected


def test_fuzzy_near_tie(parser):
    from rapidfuzz import fuzz, process
    hits = process.extract("skeletonzz", parser.fuzzy_words, scorer=fuzz.ratio, limit=2)
    assert hits[0][1] >= 85 and hits[0][1] - hits[1][1] <= 5
    assert not parser.parse("skeletonzz mid").commands
    assert not parser.parse("valc mid").commands


@pytest.mark.parametrize("word", ["cancel", "stop", "pause", "resume"])
def test_control_priority(parser, word):
    r = parser.parse(f"hog mid then {word} then nope")
    assert not r.commands and r.control == ("resume" if word == "resume" else "pause")
    assert parser.parse("resume then stop").control == "pause"


def test_all_aliases_and_numbers(parser):
    cards = json.loads((DATA / "card_aliases.json").read_text())
    locations = json.loads((DATA / "location_aliases.json").read_text())
    for phrase, card in cards.items():
        for loc, zone in locations.items():
            assert actions(parser.parse(f"{phrase} {loc}")) == [(card, zone)]
    for action, spec in parser.actions.items():
        for alias in spec["aliases"]:
            bare = parser.parse(alias)
            if spec["number"] == "required":
                assert not bare.commands
            else:
                assert actions(bare) == [(action, None)]
            if spec["number"] != "none":
                for number in range(1, spec["max_number"] + 1):
                    assert actions(parser.parse(f"{alias} {number}")) == [(action, number)]
            else:
                assert not parser.parse(alias + " three").commands


def test_duplicate_phrase(tmp_path):
    shutil.copytree(DATA, tmp_path, dirs_exist_ok=True)
    path = tmp_path / "location_aliases.json"
    aliases = json.loads(path.read_text())
    aliases["valk"] = "middle"
    path.write_text(json.dumps(aliases))
    with pytest.raises(ValueError, match="defined twice"):
        Parser(tmp_path)

