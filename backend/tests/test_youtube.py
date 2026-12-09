"""YouTube videos as resources: details, chapters and a timestamped transcript, without the network."""

import json
from types import SimpleNamespace
from typing import Any

import pytest
from mcp import Client
from test_mcp_tools import call

from learning_tracker import ingest
from learning_tracker.mcp_server import build_server

DESCRIPTION = """Learn Python OOP in one go.

Chapters
0:00 Intro
2:15 - Classes and instances
14:40 Constructors
1:02:03 | Inheritance

Code: https://github.com/example/oop (see 3:10 for setup)
"""


def watch_page(details: dict[str, Any], extra: str = "") -> bytes:
    player = json.dumps({"videoDetails": details})
    return f"<html><script>var ytInitialPlayerResponse = {player};var meta = 1;</script>{extra}</html>".encode()


def test_chapters_follow_youtubes_rule() -> None:
    assert ingest.parse_chapters(DESCRIPTION) == [
        (0, "Intro"),
        (135, "Classes and instances"),
        (880, "Constructors"),
        (3723, "Inheritance"),
    ]
    # One time mentioned in passing, or a list that does not start at 0:00, is not a chapter list.
    assert ingest.parse_chapters("Setup is at 3:10, code below.") == []
    assert ingest.parse_chapters("1:00 A\n2:00 B\n3:00 C") == []
    assert ingest.parse_chapters("0:00 A\n2:00 B") == []
    assert ingest.clock(3723) == "1:02:03" and ingest.clock(135) == "2:15"


def test_watch_page_details_and_youtube_made_chapters() -> None:
    info = ingest.parse_watch_page(
        watch_page(
            {"title": "Python OOP", "author": "Code School", "lengthSeconds": "4000", "shortDescription": DESCRIPTION}
        ).decode()
    )
    assert (info.title, info.channel, info.seconds) == ("Python OOP", "Code School", 4000)
    assert [c[1] for c in info.chapters] == ["Intro", "Classes and instances", "Constructors", "Inheritance"]

    auto = "".join(
        f'"chapterRenderer":{{"title":{{"simpleText":"{t}"}},"timeRangeStartMillis":{ms}}}'
        for t, ms in (("Start", 0), ("Lists \\u0026 dicts", 60000), ("Wrap-up", 120000))
    )
    info = ingest.parse_watch_page(watch_page({"title": "T", "shortDescription": "no chapters"}, auto).decode())
    assert info.chapters == [(0, "Start"), (60, "Lists & dicts"), (120, "Wrap-up")]
    assert ingest.parse_watch_page("<html>consent page</html>").title == ""


def lines(*pairs: tuple[float, str]) -> list[Any]:
    return [ingest._Line(start, text) for start, text in pairs]


def test_sections_by_chapter_with_minute_markers() -> None:
    info = ingest.VideoInfo("Python OOP", "Code School", 4000, DESCRIPTION, ingest.parse_chapters(DESCRIPTION))
    spoken = lines(
        (0, "welcome"),
        (140, "a class is a blueprint"),
        (220, "self is the instance"),
        (900, "init sets up"),
        (3730, "subclasses extend"),
        (3900, "that's all"),
    )
    video = ingest.build_video("abc123", "https://youtu.be/abc123", info, spoken, "automatic captions")
    assert video.kind == "video" and video.title == "Python OOP (Code School)"
    about, *chapters = video.sections
    assert about.title == "About this video" and "Length: 1:06:40" in about.text
    assert "https://youtu.be/abc123?t=<seconds>" in about.text and "Transcript: automatic captions" in about.text
    assert "2:15 Classes and instances" in about.text and "Learn Python OOP" in about.text
    assert [(s.title, s.ref) for s in chapters] == [
        ("Intro", "0:00–2:15"),
        ("Classes and instances", "2:15–14:40"),
        ("Constructors", "14:40–1:02:03"),
        ("Inheritance", "1:02:03–1:06:40"),
    ]
    assert chapters[1].text == "[2:20] a class is a blueprint [3:40] self is the instance"
    assert chapters[3].text == "[1:02:10] subclasses extend [1:05:00] that's all"


def test_sections_by_time_without_chapters_and_a_video_without_captions() -> None:
    spoken = lines(*((t * 30.0, f"part {t}") for t in range(25)))  # 12 minutes
    video = ingest.build_video("v", "u", ingest.VideoInfo(title="Talk"), spoken)
    assert [s.ref for s in video.sections[1:]] == ["0:00–5:00", "5:00–10:00", "10:00–12:01"]
    assert video.sections[1].text.startswith("[0:00] part 0 part 1 [1:00] part 2")

    info = ingest.VideoInfo("Talk", "", 900, DESCRIPTION, ingest.parse_chapters(DESCRIPTION)[:3])
    silent = ingest.build_video("v", "u", info, None)
    assert "Transcript: none" in silent.sections[0].text
    assert silent.sections[3].text == "(No transcript. Chapter 'Constructors', 14:40–15:00.)"

    with pytest.raises(ingest.IngestError, match="no transcript, chapters or description"):
        ingest.build_video("v", "u", ingest.VideoInfo(title="Talk"), None)


class FakeTrack(SimpleNamespace):
    def translate(self, code: str) -> "FakeTrack":
        return FakeTrack(language="English", language_code=code, is_generated=True, is_translatable=False, said="en")

    def fetch(self) -> list[Any]:
        return [SimpleNamespace(start=0.0, text=f"hello ({self.said})"), SimpleNamespace(start=5.0, text="\n")]


def fake_api(tracks: list[FakeTrack]) -> Any:
    return lambda: SimpleNamespace(list=lambda _vid: tracks)


def test_transcript_prefers_english_then_translates(monkeypatch: pytest.MonkeyPatch) -> None:
    import youtube_transcript_api

    bangla = FakeTrack(language="Bengali", language_code="bn", is_generated=False, is_translatable=True, said="bn")
    auto_en = FakeTrack(language="English (auto)", language_code="en", is_generated=True, said="auto")
    human_en = FakeTrack(language="English (UK)", language_code="en-GB", is_generated=False, said="human")

    monkeypatch.setattr(youtube_transcript_api, "YouTubeTranscriptApi", fake_api([auto_en, bangla, human_en]))
    spoken, note = ingest.video_transcript("v")
    assert [x.text for x in spoken] == ["hello (human)"] and note == ""

    monkeypatch.setattr(youtube_transcript_api, "YouTubeTranscriptApi", fake_api([auto_en]))
    assert ingest.video_transcript("v")[1] == "automatic captions, so names and terms may be misheard"

    monkeypatch.setattr(youtube_transcript_api, "YouTubeTranscriptApi", fake_api([bangla]))
    spoken, note = ingest.video_transcript("v")
    assert spoken[0].text == "hello (en)" and note == "Machine-translated to English from Bengali captions"

    monkeypatch.setattr(youtube_transcript_api, "YouTubeTranscriptApi", fake_api([]))
    with pytest.raises(ingest.IngestError, match="no captions"):
        ingest.video_transcript("v")


async def test_an_agent_reads_a_video_through_mcp(monkeypatch: pytest.MonkeyPatch) -> None:
    details = {"title": "Python OOP", "author": "Code School", "lengthSeconds": "4000", "shortDescription": DESCRIPTION}
    asked: list[str] = []

    def fetch(url: str, max_bytes: int, allow_private: bool = False, headers: Any = None) -> tuple[bytes, str, str]:
        asked.append(url)
        return watch_page(details), "text/html", url

    monkeypatch.setattr(ingest, "fetch", fetch)
    monkeypatch.setattr(
        ingest, "video_transcript", lambda vid: (lines((0, "welcome"), (140, "classes"), (3730, "subclasses")), "")
    )
    async with Client(build_server()) as client:
        out = await call(client, "ingest_resources", {"sources": ["https://www.youtube.com/watch?v=abc123&t=42s"]})
        video = out["read"][0]
        assert video["kind"] == "video" and video["title"] == "Python OOP (Code School)"
        assert [s["ref"] for s in video["outline"]] == [
            "description",
            "0:00–2:15",
            "2:15–14:40",
            "14:40–1:02:03",
            "1:02:03–1:06:40",
        ]
        about = await call(client, "read_resource", {"resource_id": video["id"], "section": 0})
        assert "Chapters:" in about["text"]
        hits = await call(client, "search_resources", {"query": "subclasses"})
        assert hits[0]["ref"] == "1:02:03–1:06:40"
    assert asked == ["https://www.youtube.com/watch?v=abc123"]
