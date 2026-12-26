"""The window's page: nothing the scripts need is missing."""

import re
from pathlib import Path

import pytest

from youtube_converter.config.paths import resource_path
from youtube_converter.utils import i18n

WEB = Path(resource_path("web"))
HTML = (WEB / "index.html").read_text(encoding="utf-8")
IDS = set(re.findall(r'\bid="([^"]+)"', HTML))


def _script(name):
    return (WEB / name).read_text(encoding="utf-8")


@pytest.mark.parametrize("script", ["app.js", "da.js"])
def test_every_element_a_script_looks_up_is_in_the_page(script):
    source = _script(script)
    wanted = set(re.findall(r'(?:\$|byId)\("([A-Za-z][\w-]*)"\)', source))
    assert wanted, "the lookup pattern no longer matches this script"
    assert wanted - IDS == set()


def test_scripts_and_stylesheet_exist_and_are_classic():
    files = re.findall(r'<script src="([^"]+)"', HTML) + re.findall(r'<link[^>]+href="([^"]+)"', HTML)
    assert {"app.js", "mascot.js", "da.js", "style.css"} <= set(files)
    assert all((WEB / f).is_file() for f in files if not f.startswith("data:"))
    # ES modules are refused on PCs whose registry gives .js the wrong type.
    assert 'type="module"' not in HTML


def test_page_does_not_request_a_missing_favicon():
    assert '<link rel="icon" href="data:,">' in HTML


def test_bundled_fonts_exist_with_their_licences():
    css = (WEB / "style.css").read_text(encoding="utf-8")
    fonts = re.findall(r'url\("(fonts/[^"]+)"\)', css)
    assert len(fonts) == 4
    assert all((WEB / f).is_file() for f in fonts)
    assert len(list((WEB / "fonts").glob("LICENSE-*"))) == 2


@pytest.mark.parametrize("lang", ["fr", "en", "es", "de"])
def test_every_text_of_the_page_is_translated(lang):
    keys = re.findall(r'data-i18n(?:-ph)?="([^"]+)"', HTML)
    moods = ["idle", "eat", "thinking", "working", "done", "error"]
    keys += [f"ui.mascot_{m}" for m in moods] + [f"ui.meter_{m}" for m in moods if m != "eat"]
    data = i18n.load_translations(lang)
    missing = [k for k in keys if not data.get(k.split(".")[0], {}).get(k.split(".")[1])]
    assert missing == []
