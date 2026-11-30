import hashlib
import re

import pytest

from backend.autoclip import clipper, config, store
from backend.autoclip.tests.test_autoclip import ORIGIN, client  # noqa: F401
from backend.services.video_editor.captions import build_ass


WORDS = [{"w": "Hello", "s": 0.1, "e": 0.4}, {"w": "World!", "s": 0.5, "e": 0.9}]
LEGACY_ASS = {
    "pop": "fed6fa483aa37a31f2892dbc93ddfb1dba01713bb702403b0a056f1e2403f2db",
    "single": "874dac2a6347622e98af9c935d6fdd726891ad4c769b857448747308de4f38c0",
    "box": "fbcbdff009cc1ebf6bf1d64c0c790387c2fb2e65b63d7e1770f6c57d8ba5ca7b",
    "karaoke": "2cae225a4d41ce96f1f561acb9f2ff6f692278ffc412c8e605e5189e804839d7",
    "minimal": "621d2bc131e885c44fde69cf969d09f8f59b503d5be05eca9df06cc53887c5e4",
    "none": "278c4d94d8cc6a14136e071e68433ec0ed98b75da7c88864f985fceef45aa041",
}


def render(style, options=None, words=WORDS):
    return build_ass(words=words, style=style, width=1080, height=1920, font="Inter Black",
                     accent="#FFE500", hook={"title": "Opening"}, duration=5, overrides=options)


@pytest.mark.parametrize("style", LEGACY_ASS)
def test_missing_customization_is_byte_identical_to_legacy(style):
    assert "caption" not in config.clean_settings({"caption_style": style})
    for options in (None, {}, {"font": "auto"}):
        assert hashlib.sha256(render(style, options).encode()).hexdigest() == LEGACY_ASS[style]


def test_normalize_custom_caption_settings():
    custom = {"font": "inter", "size": "96", "outline_width": 0, "box_opacity": 0,
              "highlight_color": "#12ab34", "casing": "title", "animation": "build-up",
              "margin": float("nan"), "max_words": True, "unknown": 5, "text_color": "white"}
    expected = {"font": "inter", "size": 96, "outline_width": 0, "box_opacity": 0,
                "highlight_color": "#12AB34", "casing": "title", "animation": "build-up"}
    assert config.clean_settings({"caption": custom})["caption"] == expected
    assert "caption" not in config.clean_settings({"caption_style": "none", "caption": custom})
    assert "caption" not in config.clean_settings({"caption": {"font": "font,injection", "size": 140.5}})


@pytest.mark.parametrize(("caption", "expected", "warning"), [
    ('{"size":96}', {"size": 96}, None),
    ('{"size":"private-caption"', None, "malformed JSON"),
    ('["private-caption"]', None, "expected object, got list"),
    ("null", None, "expected object, got NoneType"),
])
def test_multipart_caption_json(client, caption, expected, warning, caplog):
    with caplog.at_level("WARNING", logger="backend.routes_autoclip"):
        response = client.post("/api/autoclip/jobs", headers=ORIGIN,
                               files={"file": ("talk.mp4", b"\0" * 20000, "video/mp4")},
                               data={"caption": caption})
    assert response.status_code == 201, response.text
    job = store.get(response.json()["job"]["id"])
    assert job["settings"].get("caption") == expected
    store.request_cancel(job["id"])
    logged = [record.getMessage() for record in caplog.records if record.name == "backend.routes_autoclip"]
    assert logged == ([f"Ignoring upload caption: {warning} (length={len(caption)})"] if warning else [])


@pytest.mark.parametrize(("text", "lang"), [("नमस्ते दुनिया", "hi"), ("வணக்கம் உலகம்", "ta")])
def test_selected_latin_font_falls_back_to_transcript_script(text, lang):
    for detected_lang in ("en", lang):
        for choice in ("inter", "auto"):
            assert clipper._caption_font(choice, [{"w": text}], detected_lang) == config.FONT_BY_LANG[lang]
    assert clipper._caption_font("inter", WORDS, "en") == config.DEFAULT_FONT


def test_title_case_keeps_contractions():
    words = [{"w": "DON'T STOP", "s": 0.1, "e": 0.4}]
    assert "Don't Stop" in render("minimal", {"casing": "title"}, words)


def test_compressed_pop_animates_from_the_compressed_scale():
    text = "M" * 20
    doc = render("pop", {"animation": "pop", "size": 140}, [{"w": text, "s": 0.1, "e": 0.4}])
    assert rf"{{\fscx30\t(0,90,\fscx34\fscy112)\t(90,180,\fscx31\fscy104)}}{text}" in doc


@pytest.mark.parametrize(("animation", "tag", "count"), [
    ("static", "hello world!", 1), ("highlight", r"\c&H0034AB12", 2),
    ("karaoke", r"\kf40", 1), ("pop", r"\fscx112", 2), ("build-up", "hello world!", 2),
])
def test_styles_placement_colors_and_animation(animation, tag, count):
    options = {"animation": animation, "highlight_color": "#12AB34", "casing": "lower",
               "position": "top", "margin": 10, "outline_width": 4, "shadow_depth": 5,
               "text_color": "#112233", "outline_color": "#223344", "shadow_color": "#334455",
               "box_color": "#446688", "box_opacity": 50}
    doc = render("minimal", options)
    captions = [line for line in doc.splitlines() if line.startswith("Dialogue: 1,")]
    assert len(captions) == count
    if animation == "build-up":
        assert [re.sub(r"\{[^}]*\}", "", line.split(",,", 2)[-1]) for line in captions][-1].endswith(tag)
    else:
        assert tag in doc
    assert r"\an8\pos(540,192)" in doc
    assert all(color in doc for color in ("&H00332211", "&H00443322", "&H00554433", "&H80886644"))
    assert "Style: CapBox," in doc


def test_word_and_width_limits():
    words = [{"w": "MMMM", "s": i, "e": i + 0.8} for i in range(3)]
    for options in ({"size": 140, "max_words": 12}, {"max_words": 1}):
        doc = render("minimal", options, words=words)
        assert doc.count("Dialogue: 1,") == 3


def test_public_options_and_bundled_fonts(client):
    caption = client.get("/api/autoclip/options").json()["caption_options"]
    for choice in caption["fields"]["font"]["choices"]:
        if choice["id"] != "auto":
            response = client.get("/api/autoclip" + choice["asset"])
            assert response.status_code == 200
            assert response.content[:4] in (b"OTTO", b"\x00\x01\x00\x00")
    assert client.get("/api/autoclip/caption-fonts/unknown").status_code == 404
