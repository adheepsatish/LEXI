from html.parser import HTMLParser
from pathlib import Path
import json

from voice.parser import Parser

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / "frontend" / "public"


class Page(HTMLParser):
    def __init__(self, filename):
        super().__init__()
        self.tags = []
        self.feed((PUBLIC / filename).read_text(encoding="utf-8-sig"))

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


def load(name):
    return json.loads((ROOT / "data" / f"{name}.json").read_text(encoding="utf-8"))


def test_every_ui_button_and_card_zone_parse_exactly_once():
    page, parser = Page("play/index.html"), Parser()
    phrases = {attrs["data-say"] for _, attrs in page.tags if "data-say" in attrs}
    assert len(phrases) >= 25
    for phrase in phrases:
        result = parser.parse(phrase)
        assert len(result.commands) == 1 and not result.reasons, (phrase, result)
    for phrase, card_id in load("card_aliases").items():
        for zone_phrase, zone_id in load("location_aliases").items():
            result = parser.parse(f"{phrase} {zone_phrase}")
            assert [(c.card, c.location) for c in result.commands] == [(card_id, zone_id)]


def test_all_assets_are_local_and_all_screens_available():
    for path in ["index-mock.html", "play/index.html"]:
        page = Page(path)
        for tag, attrs in page.tags:
            ref = attrs.get("src") or (attrs.get("href") if tag == "link" else None)
            if ref:
                assert ref.startswith("/") and not ref.startswith("//")
                assert (PUBLIC / ref.lstrip("/")).is_file()
        ids = [attrs["id"] for _, attrs in page.tags if "id" in attrs]
        assert len(ids) == len(set(ids))
    page = Page("play/index.html")
    screens = {attrs["data-screen"] for _, attrs in page.tags if "data-screen" in attrs}
    assert screens == {"lobby", "battle", "results", "cards", "shop", "clan", "events"}
    assert len([a for _, a in page.tags if "data-tab" in a]) == 5
    assert len([a for _, a in page.tags if a.get("class") == "elixir-seg"]) == 10
