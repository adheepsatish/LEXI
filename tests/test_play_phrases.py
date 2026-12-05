from html.parser import HTMLParser

from config import ROOT
from voice.parser import Parser


def test_every_data_say_is_one_real_command():
    phrases = []
    class Controls(HTMLParser):
        def handle_starttag(self, tag, attrs):
            if phrase := dict(attrs).get("data-say"):
                phrases.append(phrase)

    Controls().feed((ROOT / "frontend/public/play/index.html").read_text(encoding="utf-8"))
    parser = Parser()
    assert phrases
    for phrase in phrases:
        parsed = parser.parse(phrase, final=True)
        assert len(parsed.commands) == 1 and not parsed.rejected and not parsed.reasons, phrase
