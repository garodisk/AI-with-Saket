"""The skills: both tools find them, every command in them works, and the owner's rules hold."""

import re
import shlex
from pathlib import Path

import pytest

from saket_os.cli import parser

ROUTER = "saket"
SKILLS = Path(".agents/skills")
NAMES = sorted(folder.name for folder in SKILLS.iterdir())
SPECIALISTS = [name for name in NAMES if name != ROUTER]
AREAS = "|".join(
    [
        *("research", "inbox", "drafts", "preferences", "video", "publish", "analytics"),
        *("visuals", "newsletter", "photos", "spending", "cloud", "feedback"),
    ]
)


def words(name: str) -> str:
    return (SKILLS / name / "SKILL.md").read_text()


def start(name: str) -> dict[str, str]:
    """The lines from which a tool decides whether to read the rest."""
    lines = words(name).split("---")[1].strip().splitlines()
    return dict(line.split(": ", 1) for line in lines)


def commands(name: str) -> list[str]:
    return re.findall(rf"`((?:{AREAS})(?: [^`]+)?)`", words(name))


def test_there_is_one_router_and_eight_specialists() -> None:
    assert ROUTER in NAMES
    assert {name.removeprefix("saket-") for name in SPECIALISTS} == {
        "research", "editorial", "visuals", "story-carousel", "video", "media", "publishing",
        "analytics",
    }  # fmt: skip


@pytest.mark.parametrize("name", NAMES)
def test_claude_code_and_codex_find_the_same_skill(name: str) -> None:
    link = Path(".claude/skills") / name
    assert link.is_symlink() and not link.readlink().is_absolute()  # also in the cloud
    assert link.resolve() == (SKILLS / name).resolve()
    about = start(name)
    assert about["name"] == name
    assert 80 < len(about["description"]) < 1024
    assert ": " not in about["description"]  # it would break the YAML


@pytest.mark.parametrize("name", NAMES)
def test_every_command_in_a_skill_works_as_it_is_written(name: str) -> None:
    found = commands(name)
    assert found
    for command in found:
        parts = shlex.split(re.sub(r"<[^>]+>", "1", command))
        with_mode = [*parts, "--mode", "production"] if parts[1:2] == ["pause"] else parts
        try:
            parser().parse_args(with_mode)
        except SystemExit:
            pytest.fail(f"{name}: saket {command}")


def test_the_router_names_every_specialist_and_no_other() -> None:
    table = re.findall(r"\| `(saket-[a-z-]+)` \|", words(ROUTER))
    assert sorted(table) == SPECIALISTS
    for name in SPECIALISTS:
        others = set(re.findall(r"`(saket-[a-z-]+)`", words(name)))
        assert others <= set(SPECIALISTS), name


def test_each_command_is_explained_in_one_place() -> None:
    """What is said twice ends up different."""
    lines = [line for name in NAMES for line in words(name).splitlines() if line.startswith("| ")]
    rows = [line.split(" | ", 1)[1] for line in lines if " | " in line and "---" not in line]
    assert len(rows) == len(set(rows)) or rows.count("Do |") > 1
    assert max(len(words(name).split()) for name in NAMES) < 900  # only what is needed is read


@pytest.mark.parametrize("name", SPECIALISTS)
def test_a_specialist_that_is_opened_first_still_has_the_rules(name: str) -> None:
    text = words(name)
    assert "../saket/SKILL.md" in text
    assert "change no code" in text


def test_the_owners_yes_is_needed_where_money_or_strangers_are() -> None:
    router, publishing, video = words(ROUTER), words("saket-publishing"), words("saket-video")
    assert "Change no code" in router
    assert "Shall I make this a development task?" in router
    assert "costs money" in router and "Never go to another provider or a paid one" in router
    assert "Never approve for them" in publishing
    assert publishing.index("Ask for a yes") < publishing.index("After the yes: `publish approve")
    assert "Only after a yes to that number" in video
    for name in SPECIALISTS:
        if name != "saket-publishing":
            assert "publish send" not in words(name), name
        if name != "saket-video":
            assert "--approve-credits" not in words(name), name


def test_a_carousel_is_drawn_only_after_the_owner_confirmed_its_words() -> None:
    story = words("saket-story-carousel")
    assert story.index("Show them every slide") < story.index("Only after their yes to this text")
    assert "Drawing a carousel" in words(ROUTER)
    assert "A carousel's words come first" in words("saket-visuals")


@pytest.mark.parametrize(
    ("said", "name"),
    [
        ("this week's best carousel ideas", "saket-story-carousel"),
        ("Create a story about idea number three", "saket-story-carousel"),
        ("Make the opening more relatable", "saket-story-carousel"),
        ("three other hooks", "saket-story-carousel"),
        ("Use the warm human template", "saket-story-carousel"),
        ("Change the third slide's illustration", "saket-story-carousel"),
        ("Include my personal take", "saket-story-carousel"),
        ("Create a Hinglish version", "saket-story-carousel"),
        ("more technical LinkedIn document", "saket-story-carousel"),
        ("Three carousels this week instead of videos", "saket"),
        ("What awaits approval", "saket-publishing"),
        ("Choose the best take", "saket-video"),
        ("What did best", "saket-analytics"),
    ],
)
def test_what_the_owner_says_has_an_answer(said: str, name: str) -> None:
    assert said in words(name)
