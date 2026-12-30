import json
import xml.etree.ElementTree as ET
from collections.abc import Callable
from typing import Any

import pytest

from saket_os.cli import main
from saket_os.errors import OwnerError
from saket_os.providers import Request
from saket_os.research.answers import CarouselIdeas, Language
from saket_os.research.edition import run_edition
from saket_os.research.settings import load_research_settings
from saket_os.visuals import commands
from saket_os.visuals.book import load_shelf
from saket_os.visuals.commands import studio_for
from saket_os.visuals.ideas import find_ideas, load_ideas
from saket_os.visuals.pictures import rights
from saket_os.visuals.plan import (
    Arc,
    Art,
    Draws,
    Kind,
    Layout,
    Origin,
    Page,
    Shape,
    Size,
    Story,
    Visual,
)
from saket_os.visuals.settings import load_visual_settings
from saket_os.visuals.story import Doubt, Doubts, Illustrations, StoryPlan, StoryStudio
from saket_os.visuals.story_svg import contrast, draw_story, is_marked
from saket_os.visuals.svg import balanced, width_of, wrapped
from tests.test_research import SOURCES
from tests.test_visuals import a_page, a_photo, an_arrow, an_item, texts
from tests.world import World, made_up

MONDAY = "2026-12-28"
PLACE = f"visuals/{MONDAY}/story-1"
SETTINGS = load_visual_settings()


@pytest.fixture
def world() -> World:
    world = World()
    run_edition(world.workspace(), load_research_settings(), SOURCES)
    return world


@pytest.fixture
def studio(world: World) -> StoryStudio:
    return studio_for(world.workspace(), MONDAY)


def a_story(*pages: Page, look: str = "illustrated") -> Visual:
    about = Story(
        arc=Arc.DISCOVERY, look=look, audience="general", language="english",
        hooks=[], caption="", hashtags=[],
    )  # fmt: skip
    return Visual(title="T", kind=Kind.STORY, size=Size.PORTRAIT, pages=list(pages), story=about)


def saved(world: World, version: int, name: str = "story-1") -> Visual:
    path = f"visuals/{MONDAY}/{name}/v{version}/visual.json"
    return Visual.model_validate_json(world.store.files[path])


def asked(world: World, shape: type) -> int:
    return sum(request.output is shape for request in world.model.asked)


def story_with(change: Callable[[StoryPlan], None]) -> Callable[[Request[Any]], StoryPlan]:
    def answer(request: Request[Any]) -> StoryPlan:
        plan = made_up(StoryPlan, request)
        change(plan)
        return plan

    return answer


# Telling one


def test_a_story_comes_with_everything_to_review_and_post(
    world: World, studio: StoryStudio
) -> None:
    studio.tell("Smaller jobs", "warm", 6)
    studio.draw("story-1")
    names = world.store.names(f"{PLACE}/v2")
    pages = [f"page-{n}.{kind}" for n in range(1, 7) for kind in ("png", "svg")]
    assert set(names) == {
        *pages, "story-1.pdf", "visual.json", "about.md", "storyboard.md", "caption.txt",
        "manifest.json",
    }  # fmt: skip
    board = world.store.text(f"{PLACE}/v2/storyboard.md")
    assert "Other openings" in board
    assert "1. Hook (full)" in board
    assert world.store.text(f"{PLACE}/v2/caption.txt").endswith("#MadeUp #Desk\n")
    manifest = json.loads(world.store.text(f"{PLACE}/v2/manifest.json"))
    assert (manifest["look"], manifest["slides"], manifest["version"]) == ("warm", 6, 2)
    assert manifest["sources"][0].startswith("https://")
    assert set(manifest["files"]) == set(names) - {"manifest.json"}


def test_the_same_person_is_drawn_from_one_cast(world: World, studio: StoryStudio) -> None:
    studio.tell("Smaller jobs", "illustrated", 6)
    studio.draw("story-1")
    assert [figure.name for figure in (saved(world, 2).story or pytest.fail()).cast] == ["person"]
    drawn = [n for n, page in enumerate(saved(world, 2).pages, start=1) if page.art]
    assert drawn == [1, 2, 6]
    assert asked(world, Illustrations) == 1


@pytest.mark.parametrize(
    ("change", "said"),
    [
        (lambda p: setattr(p.slides[1], "body", "It saves 73% of the time"), "73"),
        (lambda p: setattr(p, "caption", f"{p.caption} It saves 73%."), "The caption has figures"),
        (lambda p: setattr(p, "caption", f"{p.caption} When I tested this."), "never reported"),
        (lambda p: setattr(p.slides[4], "heading", "This is mind-blowing"), "promises too much"),
        (lambda p: setattr(p, "hooks", ["Only one"]), "3 other openings"),
        (lambda p: setattr(p.slides[0], "marked", "not there"), "isn't in the heading"),
        (lambda p: setattr(p.slides[1], "scene", ""), "split needs a scene"),
        (lambda p: setattr(p.slides[4], "scene", "A desk"), "no place for a scene"),
        (lambda p: setattr(p.slides[2], "items", []), "2 to 4 items"),
        (lambda p: setattr(p.slides[1], "body", "word " * 45), "more than"),
        (lambda p: setattr(p.slides[0], "heading", "word " * 20), "more than 14 words"),
        (lambda p: p.slides.pop(), "Only the last slide"),
        (lambda p: setattr(p.slides[0], "layout", Layout.LIST), "The first slide is"),
        (lambda p: setattr(p.slides[4], "layout", Layout.COVER), "can't use"),
        (lambda p: p.slides.insert(1, p.slides[1]) or p.slides.insert(1, p.slides[1]), "in a row"),
        (lambda p: setattr(p, "hashtags", ["#"]), "hashtags"),
    ],
)
def test_what_a_story_may_not_have_is_sent_back_and_then_refused(
    world: World, studio: StoryStudio, change: Callable[[StoryPlan], None], said: str
) -> None:
    world.model.answers[StoryPlan] = story_with(change)
    with pytest.raises(OwnerError, match="holds"):
        studio.tell("Smaller jobs", "warm", 6)
    assert said in world.model.asked[-1].instructions
    assert not load_shelf(world.store, MONDAY).visuals


def test_a_doubted_statement_is_corrected_and_then_goes_to_the_owner(
    world: World, studio: StoryStudio
) -> None:
    doubt = Doubts(doubts=[Doubt(slide=2, words="It always works", why="The source says often")])
    world.model.answers[Doubts] = doubt
    studio.tell("Smaller jobs", "warm", 6)
    assert asked(world, StoryPlan) == asked(world, Doubts) == 3


def test_a_correction_that_holds_ends_the_check(world: World, studio: StoryStudio) -> None:
    doubt = Doubt(slide=2, words="It always works", why="The source says often")
    rounds = iter([Doubts(doubts=[doubt]), Doubts(doubts=[])])
    world.model.answers[Doubts] = lambda _request: next(rounds)
    studio.tell("Smaller jobs", "warm", 6)
    assert asked(world, StoryPlan) == asked(world, Doubts) == 2
    assert "It always works" not in world.store.text(f"{PLACE}/v1/storyboard.md")


def test_the_number_of_slides_that_the_owner_asked_for_is_exact(studio: StoryStudio) -> None:
    studio.tell("Smaller jobs", "warm", 7)  # about seven, so six will do
    with pytest.raises(OwnerError, match="asked for 7"):
        studio.tell("Smaller jobs", "warm", 7, exactly=True)


def test_headings_do_not_all_begin_with_who_says_it(world: World, studio: StoryStudio) -> None:
    def report(plan: StoryPlan) -> None:
        for slide in plan.slides[1:4]:
            slide.heading, slide.marked = f"The company says {slide.beat}", ""

    world.model.answers[StoryPlan] = story_with(report)
    with pytest.raises(OwnerError, match="3 headings start with"):
        studio.tell("Smaller jobs", "warm", 6)


def test_doubts_that_stay_are_shown(world: World, studio: StoryStudio) -> None:
    doubt = Doubt(slide=2, words="It always works", why="The source says often")
    world.model.answers[Doubts] = Doubts(doubts=[doubt])
    studio.tell("Smaller jobs", "warm", 6)
    assert "It always works" in world.store.text(f"{PLACE}/v1/storyboard.md")


def test_changing_one_slide_keeps_the_doubts_about_the_others(
    world: World, studio: StoryStudio
) -> None:
    both = [
        Doubt(slide=2, words="It always works", why="The source says often"),
        Doubt(slide=0, words="Everyone does", why="Nobody counted"),
    ]
    world.model.answers[Doubts] = Doubts(doubts=both)
    studio.tell("Smaller jobs", "warm", 6)
    world.model.answers[Doubts] = Doubts(doubts=[])
    studio.revise("story-1", "Clearer", page=3)
    text = world.store.text(f"{PLACE}/v2/storyboard.md")
    assert "It always works" in text and "Everyone does" not in text
    world.model.answers[Doubts] = Doubts(doubts=both[1:])
    studio.reword_around("story-1", "Another caption")
    text = world.store.text(f"{PLACE}/v3/storyboard.md")
    assert "It always works" in text and "Everyone does" in text
    world.model.answers[Doubts] = Doubts(doubts=[])
    studio.revise("story-1", "Correct it", page=2)
    assert "Check before" not in world.store.text(f"{PLACE}/v4/storyboard.md")


def test_what_is_said_about_a_picture_is_checked_too(world: World, studio: StoryStudio) -> None:
    def boasts(request: Request[Any]) -> Illustrations:
        answer = made_up(Illustrations, request)
        answer.scenes[0].alt_text = "A chart that is 73% higher"
        return answer

    world.model.answers[Illustrations] = boasts
    studio.tell("Smaller jobs", "warm", 6)
    studio.draw("story-1")
    assert "The alt text of slide 1 says ['73']" in world.model.asked[-1].instructions
    assert "73" not in world.store.text(f"{PLACE}/v2/about.md")

    world.model.answers[StoryPlan] = story_with(lambda plan: setattr(plan, "title", "Saves 73%"))
    with pytest.raises(OwnerError, match="The title has"):
        studio.tell("Smaller jobs", "warm", 6)


def test_a_story_has_a_look_and_a_length_that_exist(studio: StoryStudio) -> None:
    with pytest.raises(OwnerError, match="The looks are"):
        studio.tell("Smaller jobs", "neon", 6)
    with pytest.raises(OwnerError, match="4 to 12"):
        studio.tell("Smaller jobs", "warm", 3)


def test_pictures_with_unknown_colours_or_nothing_in_them_are_refused(
    world: World, studio: StoryStudio
) -> None:
    def poor(request: Request[Any]) -> Illustrations:
        answer = made_up(Illustrations, request)
        answer.scenes[0].shapes[0].fill = "ultraviolet"
        answer.scenes[1].shapes = []
        answer.scenes[1].figures = []
        answer.scenes[2].figures[0].figure = "nobody"
        return answer

    world.model.answers[Illustrations] = poor
    studio.tell("Smaller jobs", "warm", 6)
    with pytest.raises(OwnerError, match="No usable pictures"):
        studio.draw("story-1")
    said = world.model.asked[-1].instructions
    assert "ultraviolet" in said
    assert "nearly empty" in said
    assert "nobody" in said


# The owner confirms the words before anything is drawn


def test_a_new_story_is_only_words_until_the_owner_confirms_them(world: World) -> None:
    made = studio_for(world.workspace(), MONDAY).tell("Smaller jobs", "warm", 6)
    assert not made.latest.drawn
    assert set(world.store.names(f"{PLACE}/v1")) == {
        "visual.json", "about.md", "storyboard.md", "caption.txt", "manifest.json",
    }  # fmt: skip
    studio_for(world.workspace(), MONDAY).revise("story-1", "Clearer", page=1)
    studio_for(world.workspace(), MONDAY).use_hook("story-1", 2)
    studio_for(world.workspace(), MONDAY).reword_around("story-1", "Another caption")
    studio_for(world.workspace(), MONDAY).use_look("story-1", "cinematic")
    assert asked(world, Illustrations) == 0  # none of these spends anything on a picture
    confirmed = [(p.heading, p.body) for p in saved(world, 5).pages]
    before = len(world.model.asked)
    made = studio_for(world.workspace(), MONDAY).draw("story-1")
    assert [request.output for request in world.model.asked[before:]] == [Illustrations]
    assert made.latest.drawn and made.latest.number == 6
    assert [(p.heading, p.body) for p in saved(world, 6).pages] == confirmed
    assert f"{PLACE}/v6/page-6.png" in world.store.files
    with pytest.raises(OwnerError, match="drawn already"):
        studio_for(world.workspace(), MONDAY).draw("story-1")


def test_what_the_owner_typed_is_what_gets_drawn(world: World) -> None:
    studio_for(world.workspace(), MONDAY).tell("Smaller jobs", "warm", 6)
    content = json.loads(world.store.text(f"{PLACE}/visual.json"))
    content["pages"][4]["heading"] = "I say it my way"
    world.store.write(f"{PLACE}/visual.json", json.dumps(content).encode())
    made = studio_for(world.workspace(), MONDAY).draw("story-1")
    assert [version.drawn for version in made.versions] == [False, False, True]
    assert "I say it my way" in world.store.text(f"{PLACE}/v3/page-5.svg")


def test_words_that_all_changed_are_confirmed_again(world: World, studio: StoryStudio) -> None:
    studio.tell("Smaller jobs", "warm", 6)
    studio.draw("story-1")
    world.model.answers[StoryPlan] = story_with(
        lambda plan: setattr(plan.slides[0], "scene", "A window with rain")
    )
    after = studio_for(world.workspace(), MONDAY)
    assert not after.revise("story-1", "Shorter everywhere").latest.drawn
    assert asked(world, Illustrations) == 1
    studio_for(world.workspace(), MONDAY).draw("story-1")
    request = next(r for r in reversed(world.model.asked) if r.output is Illustrations)
    assert [slide["slide"] for slide in json.loads(request.evidence)["slides"]] == [1]
    new = studio_for(world.workspace(), MONDAY).adapt("story-1", Language.HINGLISH, linkedin=False)
    assert not new.latest.drawn


def test_the_words_stay_when_the_pictures_fail(world: World) -> None:
    studio_for(world.workspace(), MONDAY).tell("Smaller jobs", "warm", 6)
    world.model.answers[Illustrations] = Illustrations(cast=[], scenes=[])
    with pytest.raises(OwnerError, match="No usable pictures"):
        studio_for(world.workspace(), MONDAY).draw("story-1")
    del world.model.answers[Illustrations]
    assert studio_for(world.workspace(), MONDAY).draw("story-1").latest.number == 2
    assert asked(world, StoryPlan) == 1


def test_the_command_shows_every_slides_text_and_how_to_go_on(
    command: Callable[..., int], capsys: pytest.CaptureFixture[str]
) -> None:
    assert command("make", "story", "--about", "Smaller jobs") == 0
    said = capsys.readouterr().out
    assert "## 1. Hook" in said and "## 6. " in said and "## Caption" in said
    assert "Nothing is drawn yet" in said and "saket visuals draw story-1" in said
    assert command("draw", "story-1") == 0
    assert "pages=6" in capsys.readouterr().out


# Changing one thing


def test_changing_one_slide_keeps_every_other_picture_and_page(
    world: World, studio: StoryStudio
) -> None:
    studio.tell("Smaller jobs", "warm", 6)
    studio.draw("story-1")
    before = {n: world.store.files[f"{PLACE}/v2/page-{n}.svg"] for n in range(1, 7)}
    made = studio.revise("story-1", "Clearer", page=3)
    changed = [n for n in before if world.store.files[f"{PLACE}/v3/page-{n}.svg"] != before[n]]
    assert changed == [3]
    assert made.latest.number == 3
    assert asked(world, Illustrations) == 1  # nothing was drawn again


def test_a_new_scene_draws_only_that_picture(world: World, studio: StoryStudio) -> None:
    studio.tell("Smaller jobs", "warm", 6)
    studio.draw("story-1")
    first = saved(world, 2)
    world.model.answers[StoryPlan] = story_with(
        lambda plan: setattr(plan.slides[0], "scene", "A window with rain")
    )
    studio.revise("story-1", "Another picture", page=2)
    request = next(r for r in reversed(world.model.asked) if r.output is Illustrations)
    assert [slide["slide"] for slide in json.loads(request.evidence)["slides"]] == [2]
    assert saved(world, 3).pages[0].art == first.pages[0].art


def test_openings_can_be_swapped_and_swapped_back(world: World, studio: StoryStudio) -> None:
    studio.tell("Smaller jobs", "warm", 6)
    studio.draw("story-1")
    first = saved(world, 2).pages[0].heading
    studio.use_hook("story-1", 2)
    assert saved(world, 3).pages[0].heading == "It began on a Sunday"
    studio.use_hook("story-1", 2)
    assert saved(world, 4).pages[0].heading == first
    with pytest.raises(OwnerError, match="3 other openings"):
        studio.use_hook("story-1", 4)


def test_the_words_around_it_change_alone(world: World, studio: StoryStudio) -> None:
    studio.tell("Smaller jobs", "warm", 6)
    studio.draw("story-1")
    studio.reword_around("story-1", "Three other openings")
    assert saved(world, 3).pages == saved(world, 2).pages
    assert (saved(world, 3).story or pytest.fail()).hooks[0] == "What changed on Sunday?"


def test_another_look_asks_no_model(world: World, studio: StoryStudio) -> None:
    studio.tell("Smaller jobs", "warm", 6)
    studio.draw("story-1")
    before = len(world.model.asked)
    studio.use_look("story-1", "cinematic")
    studio.use_look("story-1", tone="cream", page=2)
    assert len(world.model.asked) == before
    assert SETTINGS.tones["cream"].page in world.store.text(f"{PLACE}/v4/page-2.svg")
    assert (
        world.store.files[f"{PLACE}/v4/page-1.svg"] == world.store.files[f"{PLACE}/v3/page-1.svg"]
    )
    studio.revise("story-1", "Clearer", page=3)
    assert saved(world, 5).pages[1].tone == "cream"
    with pytest.raises(OwnerError, match="The backgrounds are"):
        studio.use_look("story-1", tone="neon")


def test_another_language_is_a_new_story_with_the_same_pictures(
    world: World, studio: StoryStudio
) -> None:
    studio.tell("Smaller jobs", "warm", 6)
    studio.draw("story-1")
    made = studio.adapt("story-1", Language.HINGLISH, linkedin=True)
    assert made.id == "story-2"
    assert made.draft == "story-1"
    new = saved(world, 1, "story-2")
    assert (new.story or pytest.fail()).language == "hinglish"
    assert (new.story or pytest.fail()).audience == "professionals"
    assert asked(world, Illustrations) == 1
    assert load_shelf(world.store, MONDAY).find("story-1").latest.number == 2
    with pytest.raises(OwnerError, match="Say what to change"):
        studio.adapt("story-1", None, linkedin=False)


def test_an_own_photo_takes_a_slides_place_and_stays(world: World, studio: StoryStudio) -> None:
    studio.tell("Smaller jobs", "warm", 6)
    studio.draw("story-1")
    about = rights(Origin.LICENSED, "Photo: A. Example", "https://example.com/p", "CC BY 4.0", "")
    studio.place_photo("story-1", 2, a_photo(), about)
    svg = world.store.text(f"{PLACE}/v3/page-2.svg")
    assert "data:image/jpeg;base64," in svg
    assert "Photo: A. Example" in svg
    assert "CC BY 4.0" in world.store.text(f"{PLACE}/v3/about.md")
    again = studio_for(world.workspace(), MONDAY)
    again.revise("story-1", "Clearer", page=2)
    assert "data:image/jpeg;base64," in world.store.text(f"{PLACE}/v4/page-2.svg")
    with pytest.raises(OwnerError, match="no place for a picture"):
        again.place_photo("story-1", 3, a_photo(), about)

    def other(layout: Layout, scene: str) -> Callable[[Request[Any]], StoryPlan]:
        def change(plan: StoryPlan) -> None:
            plan.slides[0].layout, plan.slides[0].scene = layout, scene

        return story_with(change)

    now = saved(world, 4).pages[1].layout
    another = Layout.SPLIT if now is Layout.FULL else Layout.FULL
    world.model.answers[StoryPlan] = other(another, "A window with rain")
    again.revise("story-1", "Another layout", page=2)
    assert "data:image/jpeg;base64," in world.store.text(f"{PLACE}/v5/page-2.svg")
    assert again.without_photo == []
    world.model.answers[StoryPlan] = other(Layout.TYPE, "")
    again.revise("story-1", "Only words", page=2)
    assert again.without_photo == [2]  # and the owner is told


def test_the_owners_edit_of_the_file_is_drawn(world: World, studio: StoryStudio) -> None:
    studio.tell("Smaller jobs", "warm", 6)
    studio.draw("story-1")
    content = json.loads(world.store.text(f"{PLACE}/visual.json"))
    content["pages"][4]["heading"] = "I say it my way"
    world.store.write(f"{PLACE}/visual.json", json.dumps(content).encode())
    studio.render("story-1")
    assert "I say it my way" in world.store.text(f"{PLACE}/v3/page-5.svg")


# The drawing


def every_page() -> list[Page]:
    item = an_item
    rows = [item("Price", cells=["Free", "Paid"]), item("Limit", cells=["5", "None"])]
    long = "A heading of eleven words that says what this page is about"
    body = "Two short sentences stand here. They say one thing that a reader wants to keep."
    pages = [
        a_page(Layout.FULL, scene="A desk"),
        a_page(Layout.SPLIT, scene="A desk"),
        a_page(Layout.SPLIT, scene="A desk"),
        a_page(Layout.TYPE),
        a_page(Layout.FIGURE, item("48%", "of the people who were asked")),
        a_page(Layout.CHAT, item("You", "Is this right?"), item("AI", "I can't tell yet", row=2)),
        a_page(Layout.VERSUS, item("Before", "One big job"), item("After", "Four small ones")),
        a_page(Layout.LIST, *[item(f"Point {n}", "A short text that explains it") for n in "123"]),
        a_page(Layout.STEPS, *[item(f"Step {n}", "A short text") for n in "123"]),
        a_page(Layout.COMPARE, *rows, columns=["This", "That"]),
        a_page(Layout.CHART, item("One", "8", value=8), item("Two", "4", value=4)),
        a_page(Layout.DIAGRAM, item("In"), item("Out", row=2), arrows=[an_arrow("In", "Out")]),
        a_page(Layout.FULL, scene="A desk"),
        a_page(Layout.CLOSING),
        a_page(Layout.CLOSING, scene="A desk", art=some_art()),
    ]
    return [page.model_copy(update={"heading": long, "body": body}) for page in pages]


def some_art(path: str = "M0 0L10 10") -> Art:
    shape = Shape(
        draws=Draws.PATH, x=0, y=0, width=0, height=0, round=0, path=path,
        fill="teal", line="navy", line_width=2, opacity=0.5,
    )  # fmt: skip
    return Art(background="navy", shapes=[shape], figures=[], front=[])


@pytest.mark.parametrize("look", list(SETTINGS.looks))
def test_every_layout_is_whole_and_nothing_overlaps_in_every_look(look: str) -> None:
    visual = a_story(*every_page(), look=look)
    drawn = draw_story(
        visual.model_copy(update={"credits": ["Source: A made-up paper"] * 15}), SETTINGS
    )
    assert drawn.crowded == {}
    for svg in drawn.svgs:
        assert "heading" in texts(ET.fromstring(svg))  # noqa: S314 - we just drew it


def test_a_text_that_does_not_fit_is_named() -> None:
    page = a_page(Layout.VERSUS, an_item("A", "word " * 200), an_item("B", "x"))
    assert list(draw_story(a_story(page), SETTINGS).crowded) == [1]


@pytest.mark.parametrize("name", list(SETTINGS.tones))
def test_words_are_easy_to_read_on_every_background(name: str) -> None:
    tone = SETTINGS.tones[name]
    for ground in (tone.page, tone.panel):
        assert contrast(tone.ink, ground) >= 4.5
        assert contrast(tone.soft, ground) >= 4.5
        assert contrast(tone.accent, ground) >= 3
    assert contrast(tone.accent, tone.page) >= 4.5


def test_the_marked_words_are_found_across_punctuation() -> None:
    assert is_marked("It stopped, and nobody knew why.", "nobody knew why")
    assert is_marked("Anything", "")
    assert not is_marked("It stopped", "it started")
    [svg] = draw_story(a_story(a_page(Layout.TYPE, marked="heading")), SETTINGS).svgs
    assert SETTINGS.tones["navy"].accent in svg


def test_a_picture_can_hold_only_path_data() -> None:
    with pytest.raises(ValueError, match="path commands"):
        some_art('M0 0"/><script>')
    [svg] = draw_story(a_story(a_page(Layout.FULL, art=some_art())), SETTINGS).svgs
    assert SETTINGS.paints["teal"] in svg


# The ideas for them


def test_an_edition_brings_ideas_and_a_story_can_start_from_one(
    world: World, command: Callable[..., int], capsys: pytest.CaptureFixture[str]
) -> None:
    text = world.store.text(f"editions/{MONDAY}/carousel-ideas.md")
    assert "## 5. A made-up story, five" in text
    assert "1. The desk was empty by noon" in text
    assert "](https://" in text
    before = len(world.model.asked)
    assert command("ideas") == 0
    assert "A made-up story, two" in capsys.readouterr().out
    assert len(world.model.asked) == before  # they were there already
    assert command("make", "story", "--carousel", "2") == 0
    story = saved(world, 1).story or pytest.fail()
    assert (story.look, story.arc) == ("warm", Arc.DISCOVERY)
    assert command("make", "story", "--carousel", "9") != 0


def test_a_new_list_leaves_the_edition_alone(world: World, command: Callable[..., int]) -> None:
    edition = {n: c for n, c in world.store.files.items() if n.startswith("editions/")}
    world.model.answers[CarouselIdeas] = lambda request: made_up(CarouselIdeas, request).model_copy(
        update={"ideas": made_up(CarouselIdeas, request).ideas[:1]}
    )
    assert command("ideas", "--again") == 0
    assert edition == {n: c for n, c in world.store.files.items() if n.startswith("editions/")}
    found = load_ideas(world.store, MONDAY) or pytest.fail()
    assert len(found.ideas) == 1
    assert found.reason_for_shortfall
    assert "no reason is given" in world.model.asked[-1].instructions


@pytest.mark.parametrize(
    "change",
    [
        {"claim_ids": []},
        {"claim_ids": ["c-1"]},
        {"hooks": ["Only one hook"]},
        {"hooks": ["word " * 20] * 3},
        {"slides": 7},
        {"look": "neon"},
    ],
)
def test_an_idea_that_does_not_hold_is_left_out(world: World, change: dict[str, Any]) -> None:
    def answer(request: Request[Any]) -> CarouselIdeas:
        ideas = made_up(CarouselIdeas, request)
        ideas.ideas[0] = ideas.ideas[0].model_copy(update=change)
        return ideas

    world.model.answers[CarouselIdeas] = answer
    found = find_ideas(world.workspace(), MONDAY)
    assert [idea.title[-3:] for idea in found.ideas] == ["two", "ree", "our", "ive"]


# The commands


@pytest.fixture
def command(world: World, monkeypatch: pytest.MonkeyPatch) -> Callable[..., int]:
    monkeypatch.setattr(commands, "open_workspace", lambda _mode: world.workspace())
    return lambda *words: main(["visuals", *words])


def test_two_opposites_keep_the_line_above_them() -> None:
    items = [an_item("Before", "Slow"), an_item("After", "Quick")]
    page = a_page(Layout.VERSUS, *items).model_copy(update={"body": "What changed in a week"})
    [svg] = draw_story(a_story(page), SETTINGS).svgs
    assert "What changed in a week" in svg


def test_a_heading_does_not_leave_one_short_word_alone() -> None:
    text = "OpenAI says its agents organised a wedding while their work failed tests"
    before = wrapped(text, "bold", 84, 912)
    after = balanced(before, "bold", 84, 912)
    assert " ".join(after) == text
    assert len(after) == len(before)
    assert width_of(after[-1], "bold", 84) > width_of(before[-1], "bold", 84)


def test_the_commands_of_a_story(
    command: Callable[..., int],
    world: World,
    tmp_path: Any,
    capsys: pytest.CaptureFixture[str],
) -> None:
    photo = tmp_path / "photo.jpg"
    photo.write_bytes(a_photo())
    world.model.answers[Doubts] = Doubts(doubts=[Doubt(slide=0, words="All of it", why="No")])
    assert command("make", "story", "--idea", "1", "--look", "clean", "--slides", "6") == 0
    assert "Check before you approve" in capsys.readouterr().out
    assert command("reword", "story-1", "Three other openings") == 0
    assert "1. What changed on Sunday?" in capsys.readouterr().out
    assert command("hook", "story-1", "1") == 0
    assert command("look", "story-1", "technical") == 0
    assert command("adapt", "story-1", "--language", "hindi", "--for", "linkedin") == 0
    assert command("picture", "story-1", str(photo), "--origin", "own", "--page", "2") == 0
    assert command("show", "story-1") == 0
    assert "A made-up situation" in capsys.readouterr().out


@pytest.mark.parametrize(
    "words",
    [
        ("make", "chart", "--about", "Prices", "--look", "warm"),
        ("make", "story", "--about", "Prices", "--size", "wide"),
        ("look", "story-1"),
        ("look", "story-1", "warm", "--page", "2"),
        ("reword", "story-1", " "),
        ("picture", "story-1", "no-such-file", "--origin", "own", "--page", "2"),
    ],
)
def test_a_command_that_makes_no_sense_says_so(
    command: Callable[..., int], studio: StoryStudio, words: tuple[str, ...]
) -> None:
    studio.tell("Smaller jobs", "warm", 6)
    assert command(*words) != 0


def test_a_photo_needs_its_slide(
    command: Callable[..., int], studio: StoryStudio, tmp_path: Any
) -> None:
    studio.tell("Smaller jobs", "warm", 6)
    (tmp_path / "photo.jpg").write_bytes(a_photo())
    assert command("picture", "story-1", str(tmp_path / "photo.jpg"), "--origin", "own") != 0


def test_an_ordinary_carousel_cannot_have_a_storys_pages(studio: StoryStudio) -> None:
    pages = [a_page(Layout.COVER), a_page(Layout.TYPE), a_page(Layout.CLOSING)]
    assert "can't have these layouts" in studio._shape(Kind.CAROUSEL, pages)[0]
