"""Storytelling carousels: the story, its pictures, and changes to one part of either.

A model writes the slides, and a second look compares every statement with its sources. The owner
reads that text. Only after their yes does a model compose the pictures from simple shapes, which
is what costs the most. Code checks all of it, draws the pages and keeps every version, as
`making.py` does for the other visuals.
"""

import re
from collections import Counter
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime

from saket_os.asking import ask, instructions
from saket_os.drafts.settings import load_draft_settings
from saket_os.drafts.writing import PLACEHOLDER, invented_experiences
from saket_os.errors import OwnerError
from saket_os.evidence import Record, as_material, without_links
from saket_os.preferences import owners_voice
from saket_os.providers import Request
from saket_os.research.answers import Audience, Language
from saket_os.store import checksum
from saket_os.usage import Line
from saket_os.visuals.book import Made, editable, version_place
from saket_os.visuals.making import LANGUAGES, Studio, rights_in_words, words_on
from saket_os.visuals.plan import (
    Arc,
    Arrow,
    Art,
    Figure,
    Item,
    Kind,
    Layout,
    Page,
    Picture,
    Placed,
    Shape,
    Size,
    Story,
    Topic,
    Visual,
)
from saket_os.visuals.settings import Look
from saket_os.visuals.story_svg import WORDS_ON_FULL, draw_story, is_marked, picture_place
from saket_os.visuals.svg import FOOT, Drawn

WITH_PICTURE = {Layout.FULL, Layout.SPLIT}
MAY_HAVE_PICTURE = {*WITH_PICTURE, Layout.CLOSING}
STORY_LAYOUTS = {
    *MAY_HAVE_PICTURE,
    Layout.TYPE,
    Layout.FIGURE,
    Layout.CHAT,
    Layout.VERSUS,
    Layout.LIST,
    Layout.STEPS,
    Layout.COMPARE,
    Layout.CHART,
    Layout.DIAGRAM,
}
FEWEST = 4
MOST_HEADING, MOST_BODY, MOST_ON_FULL = 14, 40, 24  # words. The prompts ask for less
CAPTION_WORDS = (30, 220)
HOOKS = 3
CORRECTIONS = 2  # after a doubt, before it goes to the owner
MOST_SAME_BEGINNINGS = 2
READERS = {
    Audience.GENERAL: "people who are curious but not technical",
    Audience.PROFESSIONALS: "people who work in an office and don't write code",
    Audience.ENGINEERS: "people who build software with AI",
}


class Slide(Record):
    """What a model answers for one page."""

    beat: str
    layout: Layout
    heading: str
    marked: str
    body: str
    items: list[Item]
    columns: list[str]
    arrows: list[Arrow]
    scene: str
    claim_ids: list[str]
    alt_text: str


class Manifest(Record):
    """What a finished version is made of. It lies beside its files."""

    name: str
    version: int
    made: datetime
    slides: int
    arc: Arc
    look: str
    language: str
    audience: str
    hook: str
    made_from: str  # a draft, or another story
    sources: list[str]
    pictures: dict[int, str]  # by slide, with the right to use each
    files: dict[str, str]  # with their checksums
    used: list[Line]  # the services, with their cost


class StoryPlan(Record):
    title: str
    topic: Topic
    arc: Arc
    hooks: list[str]
    slides: list[Slide]
    caption: str
    hashtags: list[str]


class Scene(Record):
    slide: int
    background: str
    shapes: list[Shape]
    figures: list[Placed]
    front: list[Shape]
    alt_text: str


class Illustrations(Record):
    cast: list[Figure]
    scenes: list[Scene]


class Doubt(Record):
    slide: int  # 0 for the caption and the other openings
    words: str
    why: str


class Doubts(Record):
    doubts: list[Doubt]


class Around(Record):
    """Only the words around the slides."""

    hooks: list[str]
    caption: str
    hashtags: list[str]


@dataclass
class StoryStudio(Studio):
    redrawn: list[int] = field(default_factory=list)  # pages with a new illustration
    without_photo: list[int] = field(default_factory=list)  # their new layout has no place for it
    drawing: bool | None = None  # if the next version gets its pages. None: as the last one
    _photos: dict[str, bytes] = field(default_factory=dict)

    # A new story

    def tell(
        self,
        subject: str,
        look: str,
        slides: int,
        audience: Audience = Audience.GENERAL,
        language: Language = Language.ENGLISH,
        arc: Arc | None = None,
        draft: str = "",
        exactly: bool = False,
    ) -> Made:
        """Only the words. `draw` makes the pages, once the owner has confirmed every slide."""
        chosen = self._look(look)
        if not FEWEST <= slides <= self.settings.most_slides:
            raise OwnerError(f"A story has {FEWEST} to {self.settings.most_slides} slides")
        orders = instructions(
            "story",
            slides=f"Exactly {slides}" if exactly else f"About {slides}",
            most=self.settings.most_slides,
            arc=f" The owner chose `{arc.value}`." if arc else "",
            language=LANGUAGES[language],
            audience=READERS[audience],
            look=look,
            about=chosen.about,
            voice=owners_voice(self.store),
        )
        about, count = {"subject": subject}, slides if exactly else None
        plan = self._story(orders, look, about, exactly=count)
        plan, doubts = self._checked_facts(orders, look, about, plan, exactly=count)
        story = Story(
            arc=plan.arc,
            topic=plan.topic.value,
            look=look,
            audience=audience.value,
            language=language.value,
            hooks=plan.hooks,
            caption=plan.caption,
            hashtags=_tags(plan.hashtags),
            to_check=doubts,
        )
        visual = Visual(
            title=plan.title,
            kind=Kind.STORY,
            size=Size.PORTRAIT,
            pages=[_page(slide) for slide in plan.slides],
            story=story,
        )
        made = Made(
            id=self.shelf.next_name(Kind.STORY),
            kind=Kind.STORY,
            size=Size.PORTRAIT,
            title=visual.title,
            draft=draft,
            versions=[],
        )
        return self._keep(made, visual, "", self.provider_name)

    def draw(self, name: str) -> Made:
        """The pictures and pages for the words that the owner confirmed. No word changes."""
        made, current = self._current(name)
        if made.latest.drawn:
            raise OwnerError("It is drawn already. Say what to change with `visuals revise`")
        self._save_edit(made, current)
        without = {
            n
            for n, page in enumerate(current.pages, start=1)
            if page.scene and not page.art and not page.picture
        }
        self.drawing = True
        visual = self._illustrated(current, without)
        return self._keep(made, visual, "", made.latest.words_by)

    def _to_draw(self, made: Made) -> bool:
        if made.kind is not Kind.STORY:
            return True
        if self.drawing is not None:
            return self.drawing
        return bool(made.versions) and made.latest.drawn

    def _look(self, name: str) -> Look:
        if name not in self.settings.looks:
            raise OwnerError(f"The looks are {', '.join(self.settings.looks)}")
        return self.settings.looks[name]

    def _story(
        self,
        orders: str,
        look: str,
        about: Mapping[str, object],
        keep: Sequence[Page] = (),
        change: int | None = None,
        exactly: int | None = None,
    ) -> StoryPlan:
        def problems(plan: StoryPlan) -> list[str]:
            if change and len(plan.slides) not in (1, len(keep)):
                return [f"Answer with slide {change} only"]
            pages = _merged(plan.slides, keep, change)
            found = self._shape(Kind.STORY, pages)
            if exactly and len(pages) != exactly:
                found.append(f"It has {len(pages)} slides. The owner asked for {exactly}")
            if change is None:
                found += _same_beginnings(pages)
            for number, page in enumerate(pages, start=1):
                if change in (None, number):
                    found += [f"Slide {number}: {wrong}" for wrong in self._wrong_slide(page)]
            if wrong := self._wrong_title(plan.title):
                found.append(f"The title has what nothing supports: {wrong}")
            found += self._wrong_around(plan.caption, plan.hooks, plan.hashtags)
            for number, texts in self._draw_words(pages, look).items():
                if change in (None, number):
                    found.append(f"Slide {number}: {'; '.join(texts)}. Use fewer or shorter words")
            return found

        claims = list(self.material.claims.values())
        material = as_material(**about, owners_notes=self.own_words, claims=claims)
        answer = ask(self.provider(), Request(orders, StoryPlan, material), problems)
        plan = without_links(answer.data)
        if left := [p for p in problems(plan) if "Use fewer or shorter words" not in p]:
            raise OwnerError(f"No version came back that holds. {left[0]}")
        return plan

    def _checked_facts(
        self,
        orders: str,
        look: str,
        about: Mapping[str, object],
        plan: StoryPlan,
        keep: Sequence[Page] = (),
        change: int | None = None,
        exactly: int | None = None,
    ) -> tuple[StoryPlan, list[str]]:
        """Another look at every statement. What is still doubted goes to the owner."""
        doubts = self._doubts(plan, keep, change)
        for _ in range(CORRECTIONS):
            if not doubts:
                break
            listed = "\n".join(f"- Slide {d.slide}: {d.words!r}: {d.why}" for d in doubts)
            again = (
                f"{orders}\n\nYour last version is in the material as `your_last_version`. A "
                "check found what no source supports, in the words or in `alt_text`. Correct "
                f"exactly this, and keep the rest:\n{listed}"
            )
            last = {**about, "your_last_version": plan.model_dump(mode="json")}
            plan = self._story(again, look, last, keep, change, exactly)
            doubts = self._doubts(plan, keep, change)
        return plan, [f"{_where(d.slide)}: {d.words!r}. {d.why}" for d in doubts]

    def _doubts(self, plan: StoryPlan, keep: Sequence[Page], change: int | None) -> list[Doubt]:
        pages = _merged(plan.slides, keep, change)
        slides = [
            {"slide": n, "claim_ids": page.claim_ids, "words": words_on(page)}
            for n, page in enumerate(pages, start=1)
            if change in (None, n)
        ]
        return self._second_look(slides, plan, pages)

    def _second_look(
        self,
        slides: Sequence[Mapping[str, object]],
        around: StoryPlan | Around,
        pages: Sequence[Page],
    ) -> list[Doubt]:
        used = {name for page in pages for name in page.claim_ids}
        material = as_material(
            slides=slides,
            around={"caption": around.caption, "openings": around.hooks},
            claims=[c for name, c in self.material.claims.items() if name in used],
            owners_notes=self.own_words,
        )
        request = Request(instructions("story_check"), Doubts, material)
        return ask(self.provider(), request).data.doubts

    # Its pictures

    def _illustrated(self, visual: Visual, numbers: set[int], request: str = "") -> Visual:
        """New pictures for these pages, as far as they have a place for one."""
        story, pages = _story_of(visual), list(visual.pages)
        chosen = self._look(story.look)
        width, height = self.settings.sizes[visual.size]
        wanted = [n for n in sorted(numbers) if pages[n - 1].scene and not pages[n - 1].picture]
        if not wanted:
            return visual

        def problems(answer: Illustrations) -> list[str]:
            found = self._undrawable(answer, wanted, story)
            for scene in answer.scenes:
                if scene.slide in wanted and (wrong := self._untold(scene, pages)):
                    found.append(f"The alt text of slide {scene.slide} says {wrong}. Leave it out")
            return found

        slides = []
        for n in wanted:
            page = pages[n - 1]
            wide, tall = picture_place(page.layout, width, height)
            slides.append(
                {
                    "slide": n,
                    "heading": page.heading,
                    "body": page.body,
                    "scene": page.scene,
                    "width": wide,
                    "height": tall,
                    "keep_free": _kept_free(page.layout, n, height),
                    "tone": self._tone(visual, n),
                }
            )
        orders = instructions(
            "story_art",
            art=chosen.art,
            look=chosen.about,
            paints=", ".join(self.settings.paints),
            request=f"The owner asks for this: {request}" if request else "",
        )
        material = as_material(slides=slides, cast=story.cast)
        answer = ask(self.provider(), Request(orders, Illustrations, material), problems)
        if left := self._undrawable(answer.data, wanted, story):
            raise OwnerError(f"No usable pictures came back. {left[0]}")
        drawn = without_links(answer.data)
        for scene in drawn.scenes:
            if scene.slide in wanted:
                alt_text = "" if self._untold(scene, pages) else scene.alt_text.strip()
                pages[scene.slide - 1] = pages[scene.slide - 1].model_copy(
                    update={
                        "art": Art(
                            background=scene.background,
                            shapes=scene.shapes,
                            figures=scene.figures,
                            front=scene.front,
                        ),
                        "alt_text": alt_text or pages[scene.slide - 1].alt_text,
                    }
                )
        known = {figure.name for figure in story.cast}
        cast = [*story.cast, *(f for f in drawn.cast if f.name not in known)]
        self.redrawn = wanted
        return visual.model_copy(
            update={"pages": pages, "story": story.model_copy(update={"cast": cast})}
        )

    def _untold(self, scene: Scene, pages: Sequence[Page]) -> list[str]:
        """What a picture's description says that nothing supports."""
        wrong = self._wrong_title(scene.alt_text) if scene.alt_text.strip() else []
        return [text for text in wrong if text not in words_on(pages[scene.slide - 1])]

    def _undrawable(self, answer: Illustrations, wanted: Sequence[int], story: Story) -> list[str]:
        found = []
        if missing := set(wanted) - {scene.slide for scene in answer.scenes}:
            found.append(f"These slides have no picture: {sorted(missing)}")
        cast = {figure.name for figure in [*story.cast, *answer.cast]}
        for figure in answer.cast:
            found += self._wrong_shapes(f"The figure {figure.name}", figure.shapes)
        for scene in answer.scenes:
            name = f"The picture of slide {scene.slide}"
            found += self._wrong_shapes(name, [*scene.shapes, *scene.front], scene.background)
            if unknown := {placed.figure for placed in scene.figures} - cast:
                found.append(f"{name} uses figures that don't exist: {sorted(unknown)}")
            if len(scene.shapes) + 4 * len(scene.figures) < 6:
                found.append(f"{name} is nearly empty")
        return found

    def _wrong_shapes(self, name: str, shapes: Sequence[Shape], ground: str = "") -> list[str]:
        used = {ground, *(s.fill for s in shapes), *(s.line for s in shapes)} - {""}
        unknown = used - set(self.settings.paints)
        return [f"{name} uses colours that don't exist: {sorted(unknown)}"] if unknown else []

    def _tone(self, visual: Visual, number: int) -> str:
        page, story = visual.pages[number - 1], _story_of(visual)
        return page.tone or self.settings.tone(story.look, number, len(visual.pages))

    # Changes

    def revise(self, name: str, request: str, page: int | None = None) -> Made:
        """One slide, or all. A picture is drawn again only where its scene changed.

        When every slide may have changed, the owner confirms the words again before that.
        """
        if self.shelf.find(name).kind is not Kind.STORY:
            return super().revise(name, request, page)
        made, current = self._current(name, page)
        story = _story_of(current)
        self.own_words += f"\n{request}\n{self._typed(made, current)}"
        self._save_edit(made, current)
        plan, doubts = self._changed(current, request, page, "")
        if page:  # the others weren't looked at again
            this = _where(page)
            others = [d for d in story.to_check if d.startswith("Slide ")]
            doubts = [*(d for d in others if not d.startswith(f"{this}:")), *doubts]
        pages = _merged(plan.slides, current.pages, page)
        pages, fresh = _with_old_pictures(pages, current.pages)
        self.without_photo = _lost_photos(pages, current.pages)
        changed = current.model_copy(
            update={
                "title": plan.title,
                "pages": pages,
                "story": story.model_copy(
                    update={
                        "topic": plan.topic.value,
                        "hooks": plan.hooks,
                        "caption": plan.caption,
                        "hashtags": _tags(plan.hashtags),
                        "to_check": doubts,
                    }
                ),
            }
        )
        if page is None:
            self.drawing = False
        if self._to_draw(made):
            changed = self._illustrated(changed, fresh, request)
        written = [page] if page else range(1, len(pages) + 1)
        return self._keep(made, changed, request, self.provider_name, written=written)

    def _current(self, name: str, page: int | None = None) -> tuple[Made, Visual]:
        made = self.shelf.find(name)
        current = editable(self.store, self.batch, name)
        _story_of(current)
        if page is not None and not 1 <= page <= len(current.pages):
            raise OwnerError(f"It has {len(current.pages)} slides")
        return made, current

    def _changed(
        self, current: Visual, request: str, page: int | None, adapt: str
    ) -> tuple[StoryPlan, list[str]]:
        story = _story_of(current)
        orders = instructions(
            "story_change",
            request=request,
            page=page or "any",
            most=self.settings.most_slides,
            adapt=adapt,
            voice=owners_voice(self.store),
        )
        about = {
            "title": current.title,
            "topic": story.topic or Topic.OTHER,
            "arc": story.arc,
            "hooks": story.hooks,
            "caption": story.caption,
            "hashtags": story.hashtags,
            "slides": [_slide(one).model_dump(mode="json") for one in current.pages],
        }
        keep = current.pages if page else ()
        plan = self._story(orders, story.look, {"story": about}, keep, page)
        return self._checked_facts(orders, story.look, {"story": about}, plan, keep, page)

    def reword_around(self, name: str, request: str) -> Made:
        """New openings to choose from, or another caption. No slide changes."""
        made, current = self._current(name)
        story = _story_of(current)
        self.own_words += f"\n{request}\n{self._typed(made, current)}"
        self._save_edit(made, current)
        orders = instructions(
            "story_around", request=request, language=LANGUAGES[Language(story.language)],
            voice=owners_voice(self.store),
        )  # fmt: skip
        used = {claim for page in current.pages for claim in page.claim_ids}
        material = as_material(
            slides=[words_on(page) for page in current.pages],
            now={"hooks": story.hooks, "caption": story.caption, "hashtags": story.hashtags},
            claims=[c for key, c in self.material.claims.items() if key in used],
            owners_notes=self.own_words,
        )

        def problems(answer: Around) -> list[str]:
            return self._wrong_around(answer.caption, answer.hooks, answer.hashtags)

        answer = ask(self.provider(), Request(orders, Around, material), problems)
        if answer.problems:
            raise OwnerError(f"No version came back that holds. {answer.problems[0]}")
        around = without_links(answer.data)
        found = [d for d in self._second_look([], around, current.pages) if not d.slide]
        doubts = [d for d in story.to_check if d.startswith("Slide ")]
        doubts += [f"{_where(0)}: {d.words!r}. {d.why}" for d in found]
        update = {
            "to_check": doubts,
            "hooks": around.hooks,
            "caption": around.caption,
            "hashtags": _tags(around.hashtags),
        }
        changed = current.model_copy(update={"story": story.model_copy(update=update)})
        return self._keep(made, changed, request, self.provider_name)

    def use_hook(self, name: str, number: int) -> Made:
        """Swaps the opening with one of the others. The old one can be chosen again."""
        made, current = self._current(name)
        story, first = _story_of(current), current.pages[0]
        if not 1 <= number <= len(story.hooks):
            raise OwnerError(f"There are {len(story.hooks)} other openings")
        hooks = [*story.hooks]
        chosen, hooks[number - 1] = hooks[number - 1], first.heading
        opening = first.model_copy(update={"heading": chosen, "marked": ""})
        changed = current.model_copy(
            update={
                "pages": [opening, *current.pages[1:]],
                "story": story.model_copy(update={"hooks": hooks}),
            }
        )
        return self._keep(made, changed, f"Opening {number}", made.latest.words_by)

    def use_look(self, name: str, look: str = "", page: int | None = None, tone: str = "") -> Made:
        """Other colours and marks. The words and the pictures stay, and no model is asked."""
        made, current = self._current(name, page)
        story, pages = _story_of(current), list(current.pages)
        if tone:
            if tone not in self.settings.tones:
                raise OwnerError(f"The backgrounds are {', '.join(self.settings.tones)}")
            for n in [page] if page else range(1, len(pages) + 1):
                pages[n - 1] = pages[n - 1].model_copy(update={"tone": tone})
        if look:
            self._look(look)
            story = story.model_copy(update={"look": look})
            if not tone:
                pages = [one.model_copy(update={"tone": ""}) for one in pages]
        changed = current.model_copy(update={"pages": pages, "story": story})
        wish = " ".join(filter(None, [look, tone, f"on slide {page}" if page else ""]))
        return self._keep(made, changed, wish, made.latest.words_by)

    def place_photo(self, name: str, page: int, content: bytes, picture: Picture) -> Made:
        made, current = self._current(name, page)
        if current.pages[page - 1].layout not in MAY_HAVE_PICTURE:
            raise OwnerError("That slide has no place for a picture. Ask for one with a picture")
        kind = picture.model_copy(update={"file": f"picture-{page}-{checksum(content)[:8]}.jpg"})
        pages = list(current.pages)
        pages[page - 1] = pages[page - 1].model_copy(update={"picture": kind})
        changed = current.model_copy(update={"pages": pages})
        self._photos[kind.file] = content
        return self._keep(made, changed, f"A photo on slide {page}", made.latest.words_by)

    def adapt(self, name: str, language: Language | None, linkedin: bool, look: str = "") -> Made:
        """The same story as a new carousel: in another language, or for LinkedIn."""
        made, current = self._current(name)
        story = _story_of(current)
        self.own_words += f"\n{self._typed(made, current)}"
        if not (language or linkedin or look):
            raise OwnerError("Say what to change: --language, --for linkedin or --look")
        wishes: list[str] = []
        if language:
            wishes.append(
                f"Tell it in {LANGUAGES[language]}, as somebody who thinks in that language "
                "would. That is not a word for word translation."
            )
        if linkedin:
            wishes.append(
                "Make it a document for LinkedIn: for people at work, calmer, with one more step "
                "of detail and the limits, a hook about their work, and a caption that opens a "
                "professional conversation. Keep the scenes that still fit."
            )
        extra = " It is a second version of the whole story, for other readers."
        plan, doubts = self._changed(current, " ".join(wishes), None, extra)
        pages, _ = _with_old_pictures([_page(slide) for slide in plan.slides], current.pages)
        self.without_photo = _lost_photos(pages, current.pages)
        look = look or story.look
        self._look(look)
        audience = Audience.PROFESSIONALS.value if linkedin else story.audience
        changed = current.model_copy(
            update={
                "title": plan.title,
                "pages": pages,
                "story": story.model_copy(
                    update={
                        "arc": plan.arc,
                        "look": look,
                        "audience": audience,
                        "language": (language or Language(story.language)).value,
                        "hooks": plan.hooks,
                        "caption": plan.caption,
                        "hashtags": _tags(plan.hashtags),
                        "to_check": doubts,
                    }
                ),
            }
        )
        self._bring_photos(made, changed)
        new = Made(
            id=self.shelf.next_name(Kind.STORY),
            kind=Kind.STORY,
            size=made.size,
            title=changed.title,
            draft=made.id,
            versions=[],
        )
        return self._keep(new, changed, " ".join(wishes), self.provider_name)

    # The checks

    def _shape(self, kind: Kind, pages: Sequence[Page]) -> list[str]:
        if kind is not Kind.STORY:
            return super()._shape(kind, pages)
        found, layouts = [], [page.layout for page in pages]
        if not FEWEST <= len(pages) <= self.settings.most_slides:
            return [f"A story has {FEWEST} to {self.settings.most_slides} slides"]
        if layouts[-1] is not Layout.CLOSING or Layout.CLOSING in layouts[:-1]:
            found.append("Only the last slide is a closing")
        if layouts[0] not in {*WITH_PICTURE, Layout.TYPE}:
            found.append("The first slide is full, split or type")
        if unknown := set(layouts) - STORY_LAYOUTS:
            found.append(f"A story can't use {sorted(unknown)}")
        if any(len(set(layouts[n : n + 3])) == 1 for n in range(len(layouts) - 2)):
            found.append("Three slides in a row have the same layout")
        return found

    def _wrong_slide(self, page: Page) -> list[str]:
        found = self._wrong(page)
        if len(page.heading.split()) > MOST_HEADING:
            found.append(f"Its heading has more than {MOST_HEADING} words")
        most = MOST_ON_FULL if page.layout is Layout.FULL else MOST_BODY
        if len(page.body.split()) > most:
            found.append(f"Its body has more than {most} words")
        if not is_marked(page.heading, page.marked):
            found.append(f"{page.marked!r} isn't in the heading")
        if page.layout in WITH_PICTURE and not (page.scene.strip() or page.picture):
            found.append(f"{page.layout.value} needs a scene")
        if page.scene.strip() and page.layout not in MAY_HAVE_PICTURE:
            found.append(f"{page.layout.value} has no place for a scene")
        return found + self._too_loud(words_on(page))

    def _too_loud(self, text: str) -> list[str]:
        low = text.casefold().replace("\u2019", "'")
        return [f'"{word}" promises too much' for word in self.settings.story.never if word in low]

    def _wrong_around(self, caption: str, hooks: Sequence[str], tags: Sequence[str]) -> list[str]:
        found, words = [], len(caption.split())
        if len(hooks) != HOOKS or any(not 2 <= len(h.split()) <= MOST_HEADING for h in hooks):
            found.append(f"It needs {HOOKS} other openings of at most {MOST_HEADING} words")
        if not CAPTION_WORDS[0] <= words <= CAPTION_WORDS[1]:
            found.append(f"The caption has {words} words")
        if not 1 <= len(_tags(tags)) <= 10:
            found.append("It needs a few hashtags")
        patterns = load_draft_settings().claims_of_experience.patterns
        for name, text in (("The caption", caption), *((f"Opening {h!r}", h) for h in hooks)):
            if figures := self._unsupported(text, []):
                found.append(f"{name} has figures that no claim has: {figures}")
            for said in invented_experiences(PLACEHOLDER.sub("", text), self.own_words, patterns):
                found.append(f'{name} says "{said}", which the owner never reported')
            found += self._too_loud(text)
        return found

    # The drawing and the files

    def _draw_words(self, pages: Sequence[Page], look: str) -> dict[int, list[str]]:
        """Which words don't fit, before any picture is made."""
        trial = Story(
            arc=Arc.DISCOVERY, look=look, audience="", language="", hooks=[], caption="",
            hashtags=[],
        )  # fmt: skip
        usual = Visual(
            title="", kind=Kind.STORY, size=Size.PORTRAIT, pages=list(pages), story=trial
        )
        return draw_story(usual, self.settings).crowded

    def _draw(self, visual: Visual, picture: bytes) -> Drawn:
        if visual.story is None:
            return super()._draw(visual, picture)
        return draw_story(visual, self.settings, self._photos)

    def _keep(
        self,
        made: Made,
        visual: Visual,
        request: str,
        words_by: str,
        new_picture: bytes = b"",
        written: Collection[int] = (),
    ) -> Made:
        if made.versions:
            self._bring_photos(made, visual)
        kept = super()._keep(made, visual, request, words_by, new_picture, written)
        self.drawing = None
        return kept

    def _bring_photos(self, made: Made, visual: Visual) -> None:
        place = version_place(self.batch, made.id, made.latest.number)
        for name in {page.picture.file for page in visual.pages if page.picture}:
            if name not in self._photos:
                content = self.store.read(f"{place}/{name}")
                if content is None:
                    raise OwnerError(f"{place}/{name} is gone")
                self._photos[name] = content

    def _more_files(
        self, made: Made, visual: Visual, number: int, files: dict[str, bytes]
    ) -> dict[str, bytes]:
        if visual.story is None:
            return {}
        shown = {page.picture.file for page in visual.pages if page.picture}
        more = {
            **{name: self._photos[name] for name in sorted(shown)},
            "storyboard.md": storyboard(visual, made.id, number).encode(),
            "caption.txt": caption_of(visual.story).encode(),
        }
        used = {c for page in visual.pages for c in page.claim_ids if c in self.material.claims}
        sources = {self.material.claims[c].source_id for c in used}
        manifest = Manifest(
            name=made.id,
            version=number,
            made=self.now(),
            slides=len(visual.pages),
            arc=visual.story.arc,
            look=visual.story.look,
            language=visual.story.language,
            audience=visual.story.audience,
            hook=visual.pages[0].heading,
            made_from=made.draft,
            sources=sorted(url for s in sources if (url := self.material.sources[s].url)),
            pictures={
                n: rights_in_words(page.picture) if page.picture else "Drawn by code from shapes"
                for n, page in enumerate(visual.pages, start=1)
                if page.picture or page.art
            },
            files={name: checksum(content) for name, content in {**files, **more}.items()},
            used=self.used(),
        )
        more["manifest.json"] = f"{manifest.model_dump_json(indent=2)}\n".encode()
        return more


def _same_beginnings(pages: Sequence[Page]) -> list[str]:
    """Several headings with the same start, such as "OpenAI says", read like a report."""
    starts = Counter(" ".join(page.heading.casefold().split()[:2]) for page in pages)
    return [
        f'{count} headings start with "{start}". Say it once, and begin with what happens'
        for start, count in starts.items()
        if count > MOST_SAME_BEGINNINGS
    ]


def caption_of(story: Story) -> str:
    """What is pasted or sent with the pictures."""
    return f"{story.caption.strip()}\n\n{' '.join(f'#{tag}' for tag in story.hashtags)}\n"


def storyboard(visual: Visual, name: str, number: int) -> str:
    """The story in words, for a quick read before looking at the pages."""
    story = _story_of(visual)
    arc = story.arc.value.replace("_", " ")
    parts = [
        f"# {visual.title}",
        f"{name}, version {number}. Arc: {arc}. Look: {story.look}. For: {story.audience}. "
        f"Language: {story.language}. {len(visual.pages)} slides.",
    ]
    if story.to_check:
        listed = "\n".join(f"- {doubt}" for doubt in story.to_check)
        parts.append(
            f"## Check before you approve\n\nNo source clearly supports these:\n\n{listed}"
        )
    for n, page in enumerate(visual.pages, start=1):
        lines = [f"## {n}. {page.beat.capitalize()} ({page.layout.value})", f"**{page.heading}**"]
        if page.body.strip():
            lines.append(page.body.strip())
        for item in page.items:
            about = " | ".join(filter(None, [item.name, item.text, *item.cells]))
            lines.append(f"- {about}")
        if page.picture:
            lines.append(f"Picture: {page.picture.file}, {page.picture.credit or 'your own'}")
        elif page.scene:
            lines.append(f"Picture: {page.scene}")
        parts.append("\n\n".join(lines))
    others = "\n".join(f"{n}. {hook}" for n, hook in enumerate(story.hooks, start=1))
    parts += [f"## Other openings\n\n{others}", f"## Caption\n\n{story.caption.strip()}"]
    parts.append(" ".join(f"#{tag}" for tag in story.hashtags))
    return "\n\n".join(parts) + "\n"


def _where(slide: int) -> str:
    return f"Slide {slide}" if slide else "The caption or an opening"


def _story_of(visual: Visual) -> Story:
    if visual.story is None:
        raise OwnerError("That isn't a storytelling carousel")
    return visual.story


def _tags(tags: Sequence[str]) -> list[str]:
    clean = (re.sub(r"[^\w]", "", tag) for tag in tags)
    return list(dict.fromkeys(tag for tag in clean if tag))


def _page(slide: Slide) -> Page:
    return Page.model_validate(slide.model_dump())


def _slide(page: Page) -> Slide:
    return Slide.model_validate(page.model_dump(include=set(Slide.model_fields)))


def _merged(slides: Sequence[Slide], keep: Sequence[Page], change: int | None) -> list[Page]:
    """The whole story, whether the model sent every slide or only the changed one."""
    if not keep or not change:
        return [_page(slide) for slide in slides]
    pages = list(keep)
    pages[change - 1] = _page(slides[0] if len(slides) == 1 else slides[change - 1])
    return pages


def _with_old_pictures(
    pages: Sequence[Page], before: Sequence[Page]
) -> tuple[list[Page], set[int]]:
    """Keeps every picture whose scene is the same, wherever its slide is now.

    The owner's photo stays on its slide also when the scene or the layout changed.
    """
    drawn = {(page.scene, page.layout): page for page in before if page.art or page.picture}
    moved = {(page.scene, page.layout) for page in pages}
    result, fresh = [], set()
    same_places = len(pages) == len(before)
    for number, page in enumerate(pages, start=1):
        old = drawn.get((page.scene, page.layout))
        update: dict[str, object] = {}
        if same_places and not page.tone:
            update["tone"] = before[number - 1].tone
        if not page.art and not page.picture:
            if old:
                update |= {"art": old.art, "picture": old.picture}
            elif (
                same_places
                and page.layout in MAY_HAVE_PICTURE
                and (was := before[number - 1]).picture
                and (was.scene, was.layout) not in moved
            ):
                update["picture"] = was.picture
            elif page.scene:
                fresh.add(number)
        result.append(page.model_copy(update=update))
    return result, fresh


def _lost_photos(pages: Sequence[Page], before: Sequence[Page]) -> list[int]:
    """Slides whose photo by the owner is on no slide now."""
    kept = {page.picture.file for page in pages if page.picture}
    return [
        number
        for number, page in enumerate(before, start=1)
        if page.picture and page.picture.file not in kept
    ]


def _kept_free(layout: Layout, number: int, height: int) -> str:
    if layout is not Layout.FULL:
        return ""
    words = round(height * WORDS_ON_FULL)
    if number == 1:
        return f"everything below y = {height - FOOT - words - 100}"
    return f"everything above y = {words + 100} and below y = {height - FOOT - 20}"
