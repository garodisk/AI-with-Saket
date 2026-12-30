import json
import re
import xml.etree.ElementTree as ET
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from io import BytesIO
from itertools import pairwise
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from saket_os.browser import Chrome, find_chrome
from saket_os.cli import main
from saket_os.errors import OwnerError
from saket_os.evidence import unknown_figures
from saket_os.made_up.printer import MadeUpPrinter
from saket_os.providers import Request
from saket_os.research.edition import run_edition
from saket_os.research.ledger import batch_material, correct
from saket_os.research.settings import load_research_settings
from saket_os.visuals import commands
from saket_os.visuals.book import is_outdated, load_shelf
from saket_os.visuals.commands import studio_for
from saket_os.visuals.making import LAYOUTS, page_problems
from saket_os.visuals.page import sheet
from saket_os.visuals.pictures import rights, taken_in
from saket_os.visuals.plan import (
    Arrow,
    Item,
    Kind,
    Layout,
    Origin,
    Page,
    Plan,
    Size,
    Visual,
)
from saket_os.visuals.settings import load_visual_settings
from saket_os.visuals.svg import draw, width_of, wrapped
from tests.test_research import SOURCES
from tests.world import World, made_up

MONDAY = "2026-12-28"
NAME = "http://www.w3.org/2000/svg"
PLACE = f"visuals/{MONDAY}/carousel-1"


@pytest.fixture
def world() -> World:
    world = World()
    run_edition(world.workspace(), load_research_settings(), SOURCES)
    return world


def an_item(name: str, text: str = "", **more: object) -> Item:
    usual = {"cells": [], "value": 0, "row": 1, "important": False}
    return Item.model_validate({"name": name, "text": text, **usual, **more})


def a_page(layout: Layout, *items: Item, **more: object) -> Page:
    usual = {"heading": "A heading", "body": "", "columns": [], "arrows": [], "claim_ids": []}
    return Page.model_validate(
        {"layout": layout, "items": list(items), "alt_text": "It shows this", **usual, **more}
    )


def an_arrow(one: str, other: str, label: str = "") -> Arrow:
    return Arrow(from_name=one, to_name=other, label=label)


def drawn(*pages: Page, size: Size = Size.PORTRAIT) -> list[ET.Element]:
    visual = Visual(title="T", kind=Kind.CAROUSEL, size=size, pages=list(pages))
    result = draw(visual, load_visual_settings())
    assert not result.crowded
    return [ET.fromstring(svg) for svg in result.svgs]  # noqa: S314 - we just drew it


# Making one


@pytest.mark.parametrize("kind", [kind for kind in Kind if kind is not Kind.STORY])
def test_every_kind_comes_with_its_files(world: World, kind: Kind) -> None:
    made = studio_for(world.workspace(), MONDAY).make(kind, None, "Smaller jobs")
    place = f"visuals/{MONDAY}/{kind.value}-1/v1"
    pages = 4 if kind is Kind.CAROUSEL else 1
    names = world.store.names(place)
    assert [n for n in names if n.endswith(".svg")] == [f"page-{n + 1}.svg" for n in range(pages)]
    assert [n for n in names if n.endswith(".png")] == [f"page-{n + 1}.png" for n in range(pages)]
    assert {"visual.json", "about.md", f"{kind.value}-1.pdf"} <= set(names)
    assert set(made.latest.files) == set(names)
    about = world.store.text(f"{place}/about.md")
    assert "Alt text: " in about
    assert "https://" in about
    assert "Source" in world.store.text(f"{place}/page-1.svg")


def test_a_second_one_gets_its_own_name(world: World) -> None:
    for _ in range(2):
        studio_for(world.workspace(), MONDAY).make(Kind.CHART, None, "Prices")
    assert [m.id for m in load_shelf(world.store, MONDAY).visuals] == ["chart-1", "chart-2"]


def answer_with(change: Callable[[Plan], Plan]) -> Callable[[Request[Plan]], Plan]:
    return lambda request: change(made_up(Plan, request))


def test_a_figure_without_a_source_is_sent_back_then_left_out(world: World) -> None:
    def wrong(plan: Plan) -> Plan:
        plan.pages[1].heading = "Saves 73% of the time"
        return plan

    world.model.answers[Plan] = answer_with(wrong)
    studio = studio_for(world.workspace(), MONDAY)
    made = studio.make(Kind.CAROUSEL, None, "Smaller jobs")
    assert "73" in world.model.asked[-1].instructions
    assert studio.left_out == 1
    assert "73%" not in world.store.text(f"{PLACE}/v1/visual.json")
    assert sum(name.endswith(".svg") for name in made.latest.files) == 3


def test_a_single_page_that_stays_wrong_is_refused(world: World) -> None:
    def wrong(plan: Plan) -> Plan:
        plan.pages[0].body = "When I tested this, it worked"
        return plan

    world.model.answers[Plan] = answer_with(wrong)
    with pytest.raises(OwnerError, match="facts and layout"):
        studio_for(world.workspace(), MONDAY).make(Kind.COVER, None, "Smaller jobs")
    assert not load_shelf(world.store, MONDAY).visuals


def test_a_title_loses_a_figure_nobody_gave(world: World) -> None:
    world.model.answers[Plan] = answer_with(
        lambda plan: plan.model_copy(update={"title": "73 smaller jobs"})
    )
    made = studio_for(world.workspace(), MONDAY).make(Kind.COVER, None, "Smaller jobs")
    assert made.title == "[figure removed] smaller jobs"


def test_text_that_is_too_long_is_sent_back_and_then_reported(world: World) -> None:
    def long(plan: Plan) -> Plan:
        plan.pages[1].items[0].text = "far too many words " * 60
        return plan

    world.model.answers[Plan] = answer_with(long)
    studio = studio_for(world.workspace(), MONDAY)
    studio.make(Kind.CAROUSEL, None, "Smaller jobs")
    assert "Page 2: too long for its place" in world.model.asked[-1].instructions
    assert list(studio.crowded) == [2]


def test_a_carousel_needs_its_cover_and_its_ending(world: World) -> None:
    world.model.answers[Plan] = answer_with(
        lambda plan: plan.model_copy(update={"pages": plan.pages[1:]})
    )
    with pytest.raises(OwnerError):
        studio_for(world.workspace(), MONDAY).make(Kind.CAROUSEL, None, "Smaller jobs")
    assert "starts with a cover" in world.model.asked[-1].instructions


# What a layout can't show

FLOW = [an_item("A"), an_item("B", row=2)]


@pytest.mark.parametrize(
    ("page", "problem"),
    [
        (a_page(Layout.POINTS, an_item("One")), "2 to 5 items"),
        (a_page(Layout.COVER, heading=" "), "no heading"),
        (a_page(Layout.COVER, alt_text=""), "no alt text"),
        (a_page(Layout.COMPARE, *[an_item("R", cells=["x"])] * 2, columns=["A", "B"]), "one cell"),
        (a_page(Layout.COMPARE, *[an_item("R")] * 2), "1 to 3 columns"),
        (a_page(Layout.CHART, *[an_item("Bar", "84%", value=48)] * 2), "its own value"),
        (a_page(Layout.CHART, *[an_item("Bar", "-4", value=-4)] * 2), "its own value"),
        (a_page(Layout.DIAGRAM, *FLOW), "no arrows"),
        (a_page(Layout.DIAGRAM, *FLOW, arrows=[an_arrow("A", "C")]), "two different boxes"),
        (
            a_page(Layout.DIAGRAM, *FLOW, an_item("C", row=3), arrows=[an_arrow("A", "B")]),
            "No arrow touches",
        ),
        (
            a_page(Layout.DIAGRAM, an_item("A"), an_item("A"), arrows=[an_arrow("A", "A")]),
            "the same name",
        ),
        (
            a_page(
                Layout.DIAGRAM,
                *[an_item(name) for name in "ABC"],
                arrows=[an_arrow("A", "C"), an_arrow("A", "B")],
            ),
            "join neighbours",
        ),
        (
            a_page(
                Layout.DIAGRAM,
                *[an_item(name) for name in "ABCD"],
                arrows=[an_arrow("A", "B"), an_arrow("C", "D")],
            ),
            "at most 5 rows",
        ),
    ],
)
def test_a_layout_says_what_it_cannot_show(page: Page, problem: str) -> None:
    assert problem in " ".join(page_problems(page))


# The drawing


def test_texts_are_wrapped_to_their_place() -> None:
    lines = wrapped("one two three four five six seven", "regular", 40, 200)
    assert len(lines) > 1
    assert all(width_of(line, "regular", 40) <= 200 for line in lines)


def test_hindi_is_measured_in_its_own_letters() -> None:
    word = "\u0938\u093e\u0935\u0927\u093e\u0928\u0940"
    assert width_of(word, "regular", 100) > 200
    assert "Devanagari" in sheet([f"<svg>{word}</svg>"], 10, 10)
    assert "Devanagari" not in sheet(["<svg>word</svg>"], 10, 10)


def texts(svg: ET.Element) -> str:
    return " ".join(span.text or "" for span in svg.iter(f"{{{NAME}}}tspan"))


def test_every_word_is_text_and_none_can_become_code() -> None:
    [svg] = drawn(a_page(Layout.POINTS, an_item("<script>", "a & b"), an_item("Two")))
    assert "<script>" in texts(svg)
    assert "a & b" in texts(svg)
    assert not list(svg.iter(f"{{{NAME}}}script"))
    assert svg.findtext(f"{{{NAME}}}desc") == "It shows this"


def test_bars_are_as_long_as_their_numbers() -> None:
    bars = [an_item("One", "80%", value=80), an_item("Two", "40%", value=40)]
    [svg] = drawn(a_page(Layout.CHART, *bars))
    settings = load_visual_settings()
    long = [
        float(re.findall(r"h([\d.]+)", path.attrib["d"])[0]) + 4
        for path in svg.iter(f"{{{NAME}}}path")
        if path.get("fill") == settings.light.accent
    ]
    assert long[0] == pytest.approx(2 * long[1], abs=1)


def test_only_the_bar_that_matters_has_the_colour() -> None:
    bars = [an_item("One", "8", value=8, important=True), an_item("Two", "4", value=4)]
    [svg] = drawn(a_page(Layout.CHART, *bars))
    settings = load_visual_settings().light
    fills = [p.get("fill") for p in svg.iter(f"{{{NAME}}}path")]
    assert fills.count(settings.accent) == fills.count(settings.quiet) == 1


@pytest.mark.parametrize("size", list(Size))
def test_a_diagram_joins_its_boxes_without_crossing_them(size: Size) -> None:
    boxes = [an_item("In"), an_item("Model", row=2), an_item("Check", row=3)]
    boxes += [an_item("Yes", row=4), an_item("No", row=4)]
    pairs = ["In Model", "Model Check", "Check Yes", "Check No", "Yes No", "No Yes", "Check In"]
    arrows = [an_arrow(*pair.split(), "go") for pair in pairs]
    [svg] = drawn(a_page(Layout.DIAGRAM, *boxes, arrows=arrows), size=size)
    paths = [p.attrib["d"] for p in svg.iter(f"{{{NAME}}}path") if p.get("marker-end")]
    assert len(paths) == len(arrows)
    corners = [
        [tuple(map(float, point.split())) for point in path[1:].split("L")] for path in paths
    ]
    frames = [
        [float(r.attrib[key]) for key in ("x", "y", "width", "height")]
        for r in svg.iter(f"{{{NAME}}}rect")
        if r.get("rx") == "16"
    ]
    assert len(frames) == 5
    width, height = load_visual_settings().sizes[size]
    for points in corners:
        for (x1, y1), (x2, y2) in pairwise(points):
            assert 0 < x2 < width
            assert 0 < y2 < height - 92
            for x, y, w, h in frames:
                through = (
                    max(x1, x2) > x + 1
                    and min(x1, x2) < x + w - 1
                    and max(y1, y2) > y + 1
                    and min(y1, y2) < y + h - 1
                )
                assert not through


def label_place(svg: ET.Element, label: str) -> tuple[float, float, float, float]:
    """The left, top, right and bottom of a label's own background, as it is seen."""
    for group in [*svg.iter(f"{{{NAME}}}g"), svg]:
        parts = list(group)
        for back, words in pairwise(parts):
            if words.tag.endswith("text") and "".join(words.itertext()) == label:
                x, y, w, h = (float(back.attrib[k]) for k in ("x", "y", "width", "height"))
                if "rotate" in group.get("transform", ""):
                    middle, half = (x + w / 2, y + h / 2), (h / 2, w / 2)
                    x, y, w, h = middle[0] - half[0], middle[1] - half[1], h, w
                return x, y, x + w, y + h
    raise AssertionError(f"{label} isn't there")


@pytest.mark.parametrize("size", [Size.SQUARE, Size.PORTRAIT])
def test_no_label_covers_a_box_or_leaves_the_page(size: Size) -> None:
    """What went wrong once: a label between neighbours, and one on a line back to the start."""
    boxes = [an_item("Traces", "What it did"), an_item("Tasks", "With a snapshot")]
    boxes += [an_item("Copy", row=2), an_item("Prompt", row=3), an_item("Train", row=3)]
    boxes += [an_item("Replay", row=4), an_item("Test", row=5)]
    pairs = ["Traces Tasks", "Tasks Copy", "Copy Prompt", "Prompt Replay", "Train Replay"]
    arrows = [an_arrow(*pair.split()) for pair in [*pairs, "Replay Test"]]
    arrows += [an_arrow("Prompt", "Train", "If needed"), an_arrow("Test", "Traces", "New alerts")]
    arrows += [an_arrow("Tasks", "Test", "Skip ahead")]
    [svg] = drawn(a_page(Layout.DIAGRAM, *boxes, arrows=arrows), size=size)
    width, _ = load_visual_settings().sizes[size]
    frames = [
        [float(r.attrib[key]) for key in ("x", "y", "width", "height")]
        for r in svg.iter(f"{{{NAME}}}rect")
        if r.get("rx") == "16"
    ]
    for label in ("If needed", "New alerts", "Skip ahead"):
        left, top, right, bottom = label_place(svg, label)
        assert left > 0
        assert right < width
        for x, y, w, h in frames:
            assert right <= x or left >= x + w or bottom <= y or top >= y + h


def test_a_table_and_a_statement_are_drawn_whole() -> None:
    rows = [an_item("Price", cells=["Free", "Paid"]), an_item("Limit", cells=["5", "None"])]
    table, words = drawn(
        a_page(Layout.COMPARE, *rows, columns=["This", "That"]),
        a_page(Layout.STATEMENT, heading="Say one thing", body="Then stop"),
        size=Size.SQUARE,
    )
    assert all(word in texts(table) for word in ("This", "That", "Free", "Paid", "None"))
    assert "Then stop" in texts(words)


# Changing one


@dataclass
class CountingPrinter(MadeUpPrinter):
    drawn: list[int] = field(default_factory=list)

    def pngs(self, pages: Sequence[str], width: int, height: int) -> list[bytes]:
        self.drawn.append(len(pages))
        return super().pngs(pages, width, height)


def test_changing_one_page_leaves_the_others_alone(world: World) -> None:
    studio, printer = studio_for(world.workspace(), MONDAY), CountingPrinter()
    studio.printer = lambda: printer
    studio.make(Kind.CAROUSEL, None, "Smaller jobs")
    first = {n: world.store.files[f"{PLACE}/v1/{n}"] for n in world.store.names(f"{PLACE}/v1")}
    made = studio.revise("carousel-1", "A sharper heading", page=2)
    assert made.latest.number == 2
    assert made.latest.request == "A sharper heading"
    for name in ("page-1.svg", "page-3.svg", "page-4.svg"):
        assert world.store.files[f"{PLACE}/v2/{name}"] == first[name]
    assert "A changed heading" in world.store.text(f"{PLACE}/v2/page-2.svg")
    assert printer.drawn == [4, 1]
    assert all(world.store.files[f"{PLACE}/v1/{n}"] == old for n, old in first.items())


def test_a_page_that_is_not_there_cannot_change(world: World) -> None:
    studio = studio_for(world.workspace(), MONDAY)
    studio.make(Kind.CAROUSEL, None, "Smaller jobs")
    with pytest.raises(OwnerError, match="4 pages"):
        studio.revise("carousel-1", "Shorter", page=9)


def test_a_change_that_breaks_the_facts_is_refused(world: World) -> None:
    studio = studio_for(world.workspace(), MONDAY)
    studio.make(Kind.CAROUSEL, None, "Smaller jobs")

    def wrong(plan: Plan) -> Plan:
        plan.pages[0].heading = "Saves 73%"
        return plan

    world.model.answers[Plan] = answer_with(wrong)
    with pytest.raises(OwnerError, match="facts and layout"):
        studio.revise("carousel-1", "Add a number")
    assert load_shelf(world.store, MONDAY).find("carousel-1").latest.number == 1


def test_a_number_the_owner_gives_may_be_used(world: World) -> None:
    studio = studio_for(world.workspace(), MONDAY)
    studio.make(Kind.CAROUSEL, None, "Smaller jobs")

    def with_number(plan: Plan) -> Plan:
        plan.pages[0].heading = "Saves 73%"
        return plan

    world.model.answers[Plan] = answer_with(with_number)
    assert studio.revise("carousel-1", "Say that it saves 73%", page=2).latest.number == 2


def edit(world: World, change: Callable[[dict[str, Any]], None]) -> None:
    content = json.loads(world.store.text(f"{PLACE}/visual.json"))
    change(content)
    world.store.write(f"{PLACE}/visual.json", json.dumps(content).encode())


def test_the_owners_own_edit_is_drawn_and_then_kept(world: World) -> None:
    studio_for(world.workspace(), MONDAY).make(Kind.CAROUSEL, None, "Smaller jobs")

    def mine(content: dict[str, Any]) -> None:
        content["pages"][0]["heading"] = "I cut 12 tools"

    edit(world, mine)
    made = studio_for(world.workspace(), MONDAY).render("carousel-1")
    assert made.latest.words_by == ""
    assert "I cut 12 tools" in world.store.text(f"{PLACE}/v2/page-1.svg")
    assert "I cut 12 tools" not in world.store.text(f"{PLACE}/v1/visual.json")
    # A later change by a model may not touch or refuse what the owner wrote.
    edit(world, lambda content: content.update(title="My 12 tools"))
    studio_for(world.workspace(), MONDAY).revise("carousel-1", "Shorter", page=2)
    assert "I cut 12 tools" in world.store.text(f"{PLACE}/v3/page-1.svg")


def test_a_broken_edit_says_so(world: World) -> None:
    studio = studio_for(world.workspace(), MONDAY)
    studio.make(Kind.CAROUSEL, None, "Smaller jobs")
    edit(world, lambda content: content.update(pages=[]))
    with pytest.raises(OwnerError, match="no pages"):
        studio.render("carousel-1")
    world.store.write(f"{PLACE}/visual.json", b"not json")
    with pytest.raises(OwnerError, match="right shape"):
        studio.render("carousel-1")
    del world.store.files[f"{PLACE}/visual.json"]
    with pytest.raises(OwnerError, match="gone"):
        studio.render("carousel-1")


def test_a_corrected_claim_marks_the_visual(world: World) -> None:
    studio_for(world.workspace(), MONDAY).make(Kind.COVER, None, "Smaller jobs")
    made = load_shelf(world.store, MONDAY).find("cover-1")
    before = dict(batch_material(world.store, MONDAY).claims)
    assert not is_outdated(made, before)
    [claim] = made.latest.claims
    correct(world.workspace(), MONDAY, claim, "It says something else")
    assert is_outdated(made, dict(batch_material(world.store, MONDAY).claims))


def test_drawing_again_does_not_hide_a_corrected_fact(world: World) -> None:
    studio_for(world.workspace(), MONDAY).make(Kind.CAROUSEL, None, "Smaller jobs")
    [claim] = load_shelf(world.store, MONDAY).find("carousel-1").latest.claims

    def outdated() -> bool:
        made = load_shelf(world.store, MONDAY).find("carousel-1")
        return is_outdated(made, dict(batch_material(world.store, MONDAY).claims))

    correct(world.workspace(), MONDAY, claim, "It says something else")
    studio_for(world.workspace(), MONDAY).render("carousel-1")
    assert outdated()
    studio_for(world.workspace(), MONDAY).revise("carousel-1", "Shorter", page=2)
    assert outdated()  # the other pages still say the old thing
    studio_for(world.workspace(), MONDAY).revise("carousel-1", "Follow the correction")
    assert not outdated()
    correct(world.workspace(), MONDAY, claim, "")  # withdrawn
    studio_for(world.workspace(), MONDAY).render("carousel-1")
    assert outdated()


def test_a_large_figure_needs_a_source_also_when_it_is_one_digit(world: World) -> None:
    def invented(plan: Plan) -> Plan:
        for item, figure in zip(plan.pages[0].items, (7, 9), strict=True):
            item.text, item.value = f"{figure} tools", figure
        return plan

    world.model.answers[Plan] = answer_with(invented)
    with pytest.raises(OwnerError, match="facts and layout"):
        studio_for(world.workspace(), MONDAY).make(Kind.CHART, None, "Prices")
    assert "don't have these figures: ['7', '9']" in world.model.asked[-1].instructions
    assert unknown_figures("7", ["it took seven days"]) == set()
    assert unknown_figures("7", ["\u0938\u093e\u0924 \u0926\u093f\u0928"]) == set()


def test_a_wrong_title_does_not_replace_the_old_one(world: World) -> None:
    studio = studio_for(world.workspace(), MONDAY)
    before = studio.make(Kind.CAROUSEL, None, "Smaller jobs").title
    world.model.answers[Plan] = answer_with(
        lambda plan: plan.model_copy(update={"title": "Saves 73%"})
    )
    assert studio.revise("carousel-1", "Sharper", page=2).title == before


def test_the_owners_edit_is_kept_as_a_version_before_a_model_changes_it(world: World) -> None:
    studio_for(world.workspace(), MONDAY).make(Kind.CAROUSEL, None, "Smaller jobs")
    edit(world, lambda content: content["pages"][0].update(heading="Typed by me"))
    made = studio_for(world.workspace(), MONDAY).revise("carousel-1", "Sharper", page=1)
    assert [version.number for version in made.versions] == [1, 2, 3]
    assert "Typed by me" in world.store.text(f"{PLACE}/v2/page-1.svg")
    assert "Typed by me" not in world.store.text(f"{PLACE}/v3/page-1.svg")


# Pictures


def a_photo() -> bytes:
    result = BytesIO()
    photo = Image.new("RGB", (3000, 1500), "navy")
    about = Image.Exif()
    about[0x010F] = "made-up camera"
    photo.save(result, "JPEG", exif=about)
    return result.getvalue()


def test_a_picture_comes_in_small_and_without_the_cameras_notes() -> None:
    with Image.open(BytesIO(taken_in(a_photo()))) as picture:
        assert picture.size == (2160, 1080)
        assert not picture.getexif()
    with pytest.raises(OwnerError, match="can be read"):
        taken_in(b"not a picture")
    with pytest.raises(OwnerError, match="40 MB"):
        taken_in(b"x" * 40_000_001)


def test_a_picture_needs_the_right_to_be_used() -> None:
    with pytest.raises(OwnerError, match="--licence"):
        rights(Origin.LICENSED, "A Photographer", "", "", "")
    with pytest.raises(OwnerError, match="--made-with"):
        rights(Origin.AI, "", "", "", "")
    with pytest.raises(OwnerError, match="https"):
        rights(Origin.OWN, "", "http://example.com", "", "")
    assert rights(Origin.AI, "", "", "", "made-up model").credit == "Illustration made with AI"


@pytest.mark.parametrize("size", list(Size))
def test_a_cover_shows_its_picture_and_its_credit(world: World, size: Size) -> None:
    studio = studio_for(world.workspace(), MONDAY)
    studio.make(Kind.COVER, size, "Smaller jobs")
    link = "https://example.com/photo"
    about = rights(Origin.LICENSED, "Photo: A. Example", link, "CC BY 4.0", "")
    studio.place_picture("cover-1", taken_in(a_photo()), about)
    place = f"visuals/{MONDAY}/cover-1"
    svg = world.store.text(f"{place}/v2/page-1.svg")
    assert "data:image/jpeg;base64," in svg
    assert "Photo: A. Example" in svg
    assert "CC BY 4.0" in world.store.text(f"{place}/v2/about.md")
    studio.revise("cover-1", "Shorter")  # and it stays after a change
    assert "data:image/jpeg;base64," in world.store.text(f"{place}/v3/page-1.svg")


def test_only_a_cover_takes_a_picture(world: World) -> None:
    studio = studio_for(world.workspace(), MONDAY)
    studio.make(Kind.CHART, None, "Prices")
    with pytest.raises(OwnerError, match="Only a cover"):
        studio.place_picture("chart-1", b"", rights(Origin.OWN, "", "", "", ""))


# Chrome


def test_chrome_gets_no_network_and_a_fresh_profile(tmp_path: Path) -> None:
    program = tmp_path / "chrome"
    program.write_text(
        "#!/bin/sh\n"
        'for a in "$@"; do\n'
        'case "$a" in --print-to-pdf=*|--screenshot=*) out="${a#*=}";; esac\n'
        "done\n"
        'printf "%s\\n" "$@" > "$out"\n'
    )
    program.chmod(0o755)
    chrome = Chrome(str(program))
    asked = chrome.pdf("<p>x</p>").decode()
    assert "--host-resolver-rules=MAP * ~NOTFOUND" in asked
    assert "--user-data-dir=" in asked
    first, second = chrome.pngs(["a", "b"], 10, 20)
    assert b"--window-size=10,20" in first
    assert first != second


def test_a_browser_that_makes_nothing_is_reported() -> None:
    with pytest.raises(OwnerError, match="made no file"):
        Chrome("/usr/bin/true").pdf("x")
    with pytest.raises(OwnerError, match="didn't finish"):
        Chrome("/no/such/browser").pdf("x")


def test_a_missing_browser_is_named(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("saket_os.browser.PLACES", ())
    monkeypatch.setattr("saket_os.browser.shutil.which", lambda _name: None)
    with pytest.raises(OwnerError, match="Chrome isn't on this computer"):
        find_chrome()
    monkeypatch.setattr("saket_os.browser.shutil.which", lambda name: f"/usr/bin/{name}")
    assert find_chrome() == "/usr/bin/google-chrome"
    monkeypatch.setattr("saket_os.browser.PLACES", ("/bin/sh",))
    assert find_chrome() == "/bin/sh"


# The commands


@pytest.fixture
def command(world: World, monkeypatch: pytest.MonkeyPatch) -> Callable[..., int]:
    monkeypatch.setattr(commands, "open_workspace", lambda _mode: world.workspace())
    return lambda *words: main(["visuals", *words])


def test_the_commands_from_first_to_last(
    command: Callable[..., int], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    photo = tmp_path / "photo.jpg"
    photo.write_bytes(a_photo())
    assert command("make", "carousel", "--idea", "1") == 0
    assert command("make", "chart", "--about", "Prices", "--size", "wide") == 0
    assert command("revise", "carousel-1", "Shorter", "--page", "2") == 0
    assert command("render", "carousel-1") == 0
    assert command("picture", "carousel-1", str(photo), "--origin", "own") == 0
    capsys.readouterr()
    assert command("list") == 0
    listed = capsys.readouterr().out
    assert "name=carousel-1 version=4 size=portrait drawn=True outdated=False" in listed
    assert "name=chart-1 version=1 size=wide" in listed
    assert command("show", "carousel-1") == 0
    shown = capsys.readouterr().out
    assert "A changed heading" in shown
    assert "To edit: visual.json" in shown


@pytest.mark.parametrize(
    "words",
    [
        ("make", "chart", "--idea", "99"),
        ("make", "chart", "--about", " "),
        ("make", "chart", "--draft", "linkedin-9"),
        ("revise", "carousel-1", " "),
        ("show", "carousel-9"),
        ("picture", "carousel-1", "/no/such/file.png", "--origin", "own"),
    ],
)
def test_a_wrong_command_makes_nothing(
    command: Callable[..., int], world: World, words: tuple[str, ...]
) -> None:
    assert command(*words) == 1
    assert not load_shelf(world.store, MONDAY).visuals


def test_a_crowded_page_is_named_to_the_owner(
    command: Callable[..., int], world: World, capsys: pytest.CaptureFixture[str]
) -> None:
    def long(plan: Plan) -> Plan:
        plan.pages[0].items[0].text = "far too many words " * 60
        return plan

    world.model.answers[Plan] = answer_with(long)
    assert command("make", "infographic", "--about", "Jobs") == 0
    assert "Page 1 is too full" in capsys.readouterr().out


def test_each_kind_but_a_story_has_its_layouts() -> None:
    assert set(LAYOUTS) == set(Kind) - {Kind.STORY}
