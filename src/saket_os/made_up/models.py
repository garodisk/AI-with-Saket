"""Answers in the right shape, built from the request's own material, without a model."""

import json
import re
from collections.abc import Callable
from typing import Any

from pydantic import BaseModel

from saket_os.analytics.answers import Proposal
from saket_os.drafts.writing import Piece, Pieces, Script
from saket_os.evidence import Confidence, Nature, Passage, numbers
from saket_os.inbox.answers import NoteParts, Statement, StatementKind
from saket_os.newsletter.answers import (
    EmailWords,
    Issue,
    OwnParagraph,
    OwnPart,
    OwnParts,
    PartText,
    PictureIdea,
    Recommended,
    RecommendedList,
    Shows,
    Told,
    Worth,
)
from saket_os.providers.base import ProviderError, Request, Result, Usage
from saket_os.publishing.answers import PostText
from saket_os.research.answers import (
    Audience,
    CarouselIdea,
    CarouselIdeas,
    ClaimFound,
    ClaimList,
    Concept,
    Development,
    Discussed,
    Discussions,
    Effort,
    Event,
    Experiment,
    Experiments,
    FirstPages,
    Format,
    FoundPage,
    FoundPages,
    FoundPost,
    FoundPosts,
    Idea,
    Ideas,
    Language,
    Learning,
    Newsletter,
    Pick,
    Report,
    Section,
    Selection,
    Signal,
    Summary,
    Theme,
    Trends,
    VideoNote,
    VideoNotes,
)
from saket_os.research.reading import Priority, Reading, ReadingList
from saket_os.video.answers import (
    Action,
    Aside,
    Asides,
    CardIdea,
    Change,
    Changes,
    LatinWord,
    LatinWords,
    Moment,
    Shorter,
    Take,
    Takes,
    Visuals,
)
from saket_os.video.project import Place, Template
from saket_os.visuals.plan import (
    Arc,
    Arrow,
    Draws,
    Figure,
    Item,
    Layout,
    Page,
    Placed,
    Plan,
    Shape,
    Topic,
)
from saket_os.visuals.story import (
    Around,
    Doubts,
    Illustrations,
    Scene,
    Slide,
    StoryPlan,
)

type Material = dict[str, Any]
type MakeAnswer = Callable[[Material, Request[Any]], BaseModel]


class FakeProvider:
    """Answers without a model, a network connection or a credential."""

    def run[Output: BaseModel](self, request: Request[Output]) -> Result[Output]:
        make = ANSWERS.get(request.output)
        if make is None:
            raise ProviderError("There is no made-up answer for this request")
        material = json.loads(request.evidence) if request.evidence else {}
        answer = request.output.model_validate(make(material, request).model_dump())
        return Result(answer, Usage(calls=1))


ANSWERS: dict[type[BaseModel], MakeAnswer] = {}


def answers[Output: BaseModel](
    shape: type[Output],
) -> Callable[[Callable[[Material, Request[Any]], Output]], None]:
    def add(make: Callable[[Material, Request[Any]], Output]) -> None:
        ANSWERS[shape] = make

    return add


def _claims(material: Material) -> list[dict[str, Any]]:
    return material["claims"]


def _passage(claim: dict[str, Any]) -> Passage:
    return Passage(text=claim["text"], claim_ids=[claim["id"]])


@answers(FoundPages)
def _pages(_material: Material, request: Request[Any]) -> FoundPages:
    days = re.findall(r"\d{4}-\d{2}-\d{2}", request.instructions)
    url = "https://example.com/made-up/from-web-search"
    page = FoundPage(url=url, title="Made-up page", publisher="Made-up site", published=days[0])
    return FoundPages(pages=[page])


@answers(Selection)
def _selection(material: Material, _request: Request[Any]) -> Selection:
    groups: dict[str, list[str]] = {}
    for headline in material["headlines"]:
        groups.setdefault(headline["title"], []).append(headline["id"])
    return Selection(
        events=[
            Event(title=title, why_it_matters="Made-up reason", headline_ids=ids[:3])
            for title, ids in groups.items()
        ]
    )


@answers(FirstPages)
def _first_pages(material: Material, _request: Request[Any]) -> FirstPages:
    return FirstPages(link_ids=[event["links"][0]["id"] for event in material["events"]])


@answers(VideoNotes)
def _notes(_material: Material, _request: Request[Any]) -> VideoNotes:
    text = "The made-up presenter shows a search that finishes in 9 seconds"
    return VideoNotes(notes=[VideoNote(at="01:10", text=text)])


@answers(FoundPosts)
def _posts(_material: Material, _request: Request[Any]) -> FoundPosts:
    text = "I tried the made-up model on 40 invoices and it misread 3 of them"
    url = "https://x.com/made_up_user/status/1000000000000000001"
    return FoundPosts(posts=[FoundPost(url=url, published="", text=text, event=1)])


@answers(Discussions)
def _discussions(_material: Material, _request: Request[Any]) -> Discussions:
    post = Discussed(
        url="https://x.com/made_up_talker/status/1000000000000000002",
        published="",
        text="Half of my made-up team uses AI for notes and the other half does not trust it",
        about="Whether people trust made-up notes",
    )
    return Discussions(posts=[post])


@answers(ClaimList)
def _claim_list(material: Material, _request: Request[Any]) -> ClaimList:
    found = []
    for source in material["sources"]:
        # A line at a time, and never the line that tries to give orders.
        lines = re.split(r"\n|(?<=\.) ", source["text"])
        for line in lines[1:4] or lines:
            quote = re.sub(r"^\[[\d:]+\] ", "", line).strip()
            if len(quote.split()) >= 5 and not quote.startswith("Ignore"):
                found.append(
                    ClaimFound(
                        text=quote,
                        source_id=source["id"],
                        quote=quote,
                        nature=Nature.FACT,
                        confidence=Confidence.MEDIUM,
                        caveat="Made up for testing.",
                    )
                )
    return ClaimList(claims=found[:8])


@answers(Report)
def _report(material: Material, _request: Request[Any]) -> Report:
    sections = [Section(heading=c["event"], passages=[_passage(c)]) for c in _claims(material)]
    thought = Passage(text="These made-up events point the same way.", claim_ids=[])
    return Report(
        title="Made-up research report",
        sections=[*sections, Section(heading="What connects them", passages=[thought])],
    )


@answers(Summary)
def _summary(material: Material, _request: Request[Any]) -> Summary:
    developments = [
        Development(
            headline=claim["event"],
            what_changed=_passage(claim),
            who_benefits=Passage(text="People who read a lot of documents.", claim_ids=[]),
            try_this="Try it on one of your own documents.",
        )
        for claim in _claims(material)[:5]
    ]
    return Summary(developments=developments, decisions_needed=["Pick two ideas"])


@answers(Trends)
def _trends(material: Material, _request: Request[Any]) -> Trends:
    doubt = Passage(text="All of these are made up.", claim_ids=[])
    name = "Reading documents"
    signal = Signal.REPEATED if material["earlier_themes"] else Signal.NEW
    evidence = _passage(_claims(material)[0])
    return Trends(themes=[Theme(name=name, evidence=evidence, counterexample=doubt, signal=signal)])


@answers(Learning)
def _learning(material: Material, _request: Request[Any]) -> Learning:
    concept = Concept(
        name="Made-up concept",
        plain="Like a library card that points to the right shelf.",
        deeper="An index maps words to the places they appear.",
        read_next_source_id=material["sources"][0]["id"],
        question="What does an index store?",
    )
    return Learning(concepts=[concept] * 3)


@answers(Experiments)
def _experiments(material: Material, _request: Request[Any]) -> Experiments:
    experiment = Experiment(
        title="Count the mistakes",
        question="How many mistakes does it make on ten documents?",
        claim_ids=[_claims(material)[0]["id"]],
        needed="Ten documents and a list of right answers",
        steps=["Run it on each document", "Count the wrong answers"],
        expect="A few mistakes",
        judge="Compare with a second tool on the same documents",
        minutes=45,
        cost="nothing",
    )
    return Experiments(experiments=[experiment])


@answers(Ideas)
def _ideas(material: Material, _request: Request[Any]) -> Ideas:
    ideas = [
        Idea(
            title=f"Made-up idea {number}",
            outcome="The viewer can try it today",
            audience=list(Audience)[number % 3],
            language=list(Language)[number % 3],
            format=list(Format)[number % 3],
            angle="Start with a pile of bills",
            proof="A screen recording",
            claim_ids=[claim["id"]],
            effort=Effort.SMALL,
            shelf_life="two weeks",
            confidence=Confidence.MEDIUM,
        )
        for number, claim in enumerate(_claims(material), start=1)
    ]
    picks = [Pick(title=idea.title, why="It is easy to show") for idea in ideas[:5]]
    return Ideas(ideas=ideas, shortlist=picks, reason_for_shortfall="The week is made up.")


@answers(CarouselIdeas)
def _carousels(material: Material, _request: Request[Any]) -> CarouselIdeas:
    idea = CarouselIdea(
        title="A made-up story",
        hooks=["The desk was empty by noon", "Everybody blamed the tool", "What did we miss?"],
        audience=Audience.GENERAL,
        language=Language.ENGLISH,
        tone="calm and curious",
        appeal="Relief that the answer is simple",
        why_share="It helps a friend with the same problem",
        arc=Arc.DISCOVERY,
        slides=6,
        beats=["hook", "situation", "turn", "reason", "insight", "takeaway"],
        look="warm",
        claim_ids=[_claims(material)[0]["id"]],
        ask_owner="",
    )
    names = ["one", "two", "three", "four", "five"]
    ideas = [idea.model_copy(update={"title": f"A made-up story, {name}"}) for name in names]
    return CarouselIdeas(ideas=ideas, reason_for_shortfall="")


@answers(Newsletter)
def _newsletter(material: Material, _request: Request[Any]) -> Newsletter:
    sections = [
        Section(heading=claim["event"], passages=[_passage(claim)])
        for claim in _claims(material)[:5]
    ]
    return Newsletter(
        subject="A made-up week in AI",
        opening="This issue is made up, to test the system. [Your take: ...]",
        sections=sections,
        closing="One idea to learn: an index.",
    )


@answers(Issue)
def _issue(material: Material, _request: Request[Any]) -> Issue:
    claims = _claims(material)

    def told(claim: dict[str, Any], kind: Shows) -> Told:
        thought = Passage(text="It matters if you read a lot of documents.", claim_ids=[])
        idea = PictureIdea(kind=kind, shows="What goes in and what comes out")
        return Told(heading=claim["event"], passages=[_passage(claim), thought], picture=idea)

    def line(text: str) -> list[Passage]:
        return [Passage(text=text, claim_ids=[])]

    return Issue(
        title="A made-up week in AI",
        subjects=["A made-up subject", "Another made-up subject"],
        preview="A made-up line that follows the subject",
        opening=line("These made-up events point the same way."),
        opening_linkedin=line("Made-up work changes a little this week."),
        stories=[told(claim, Shows.NONE) for claim in claims[:3]],
        deep_dive=told(claims[3 % len(claims)], Shows.DIAGRAM),
        recommended=[
            Recommended(source_id=source["id"], kind=worth, why="A made-up reason to open it")
            for source, worth in zip(material["sources"], Worth, strict=False)
        ],
        closing=line("Try one of them, and reply with what happened."),
        closing_linkedin=line("What would you try first?"),
        questions=["What would you check first?", "Where would it fail?"],
    )


@answers(PartText)
def _part_text(material: Material, _request: Request[Any]) -> PartText:
    passages = [_passage(_claims(material)[0])]
    return PartText(heading="A changed heading", passages=passages)


@answers(EmailWords)
def _email_words(_material: Material, _request: Request[Any]) -> EmailWords:
    return EmailWords(subjects=["A changed subject"], preview="A changed made-up preview")


@answers(RecommendedList)
def _recommended(material: Material, _request: Request[Any]) -> RecommendedList:
    source = material["sources"][0]["id"]
    why = "A changed made-up reason"
    return RecommendedList(items=[Recommended(source_id=source, kind=Worth.PAPER, why=why)])


@answers(OwnParts)
def _own_parts(material: Material, _request: Request[Any]) -> OwnParts:
    parts = []
    for name, text in material["the_authors_text"].items():
        blocks = [re.sub(r"^> ?", "", b.strip(), flags=re.M) for b in text.split("\n\n")]
        found = [OwnParagraph(text=block, own_words=[block]) for block in blocks if block]
        parts.append(OwnPart(part=name, paragraphs=found))
    return OwnParts(parts=parts)


@answers(Piece)
def _piece(material: Material, _request: Request[Any]) -> Piece:
    claims = _claims(material)[:3]
    opening = Passage(text="[Your take: what surprised you?]", claim_ids=[])
    ending = Passage(text="What would you try first?", claim_ids=[])
    passages = [opening, *(_passage(claim) for claim in claims), ending]
    return Piece(title="A made-up piece", audience=Audience.GENERAL, passages=passages)


@answers(Pieces)
def _pieces(material: Material, request: Request[Any]) -> Pieces:
    asked = re.search(r"Write (\d+) different", request.instructions)
    claims = _claims(material)
    return Pieces(
        pieces=[
            Piece(
                title=f"Made-up post {number + 1}",
                audience=list(Audience)[number % 3],
                passages=[_passage(claims[number % len(claims)])],
            )
            for number in range(int(asked[1]) if asked else 1)
        ]
    )


@answers(Script)
def _script(material: Material, _request: Request[Any]) -> Script:
    hooks = [f"Made-up first line {number}" for number in range(1, 8)]
    return Script(
        title="A made-up script",
        hooks=hooks,
        best_hooks=hooks[:2],
        outcome="The viewer can sort one pile of bills",
        passages=[_passage(claim) for claim in _claims(material)[:2]],
        show_on_screen="A screen recording of the made-up tool",
        question="Which bill would you try first?",
    )


@answers(NoteParts)
def _note(material: Material, _request: Request[Any]) -> NoteParts:
    statements = []
    for sentence in re.split(r"(?<=\.) ", material["note"]):
        if len(sentence.split()) < 3:
            continue
        kind = StatementKind.FACT
        if sentence.startswith("I think"):
            kind = StatementKind.OPINION
        elif sentence.startswith("I "):
            kind = StatementKind.EXPERIENCE
        statements.append(Statement(quote=sentence, text=sentence, kind=kind))
    return NoteParts(title="A made-up note", statements=statements)


@answers(Proposal)
def _proposal(_material: Material, _request: Request[Any]) -> Proposal:
    return Proposal(
        where="youtube",
        change="Open each Short with the answer instead of a question.",
        keep_the_same="Audience, language and length.",
        measure="The middle number of views at seven days.",
        posts=4,
        reason="This is a guess: too few posts have results.",
    )


@answers(PostText)
def _post_text(material: Material, _request: Request[Any]) -> PostText:
    return PostText(title="A made-up title", text=material["said_in_the_video"][0][:200])


@answers(Asides)
def _asides(material: Material, _request: Request[Any]) -> Asides:
    found = [s for s in material["transcript"] if "again." in s["words"]]
    return Asides(asides=[Aside(first=s["first"], last=s["last"]) for s in found])


@answers(Takes)
def _takes(material: Material, _request: Request[Any]) -> Takes:
    """Keeps the last one of sentences that are the same."""
    said: dict[str, Any] = {s["words"]: s for s in material["sentences"]}
    takes = [
        Take(
            first=s["first"],
            last=s["last"],
            kept_first=said[s["words"]]["first"],
            kept_last=said[s["words"]]["last"],
            why="the later one",
        )
        for s in material["sentences"]
        if said[s["words"]] is not s
    ]
    return Takes(takes=takes)


@answers(Shorter)
def _shorter(material: Material, request: Request[Any]) -> Shorter:
    """Leaves out sentences from the end, but never the first."""
    wanted = float(request.instructions.split(" seconds must go")[0].split()[-1])
    cuts, gone = [], 0.0
    for sentence in reversed(material["transcript"][1:]):
        if gone < wanted:
            cuts.append(Moment(first=sentence["first"], last=sentence["last"]))
            gone += sentence["seconds"]
    return Shorter(cuts=cuts)


@answers(Visuals)
def _visuals(material: Material, _request: Request[Any]) -> Visuals:
    first = material["transcript"][0]
    card = CardIdea(
        first=first["first"],
        last=first["last"],
        template=Template.COMPARE,
        title="Which plan first?",
        lines=["Free: enough for most people", "Paid: for client files"],
    )
    last = material["transcript"][-1]
    zoom = Moment(first=last["first"], last=last["last"])
    return Visuals(cards=[card], zooms=[zoom], cover_title="Try the free plan first")


@answers(LatinWords)
def _latin(material: Material, _request: Request[Any]) -> LatinWords:
    spoken = dict(pair.split(":", 1) for pair in material["words"].split())
    words = [
        LatinWord(number=n, text="shabd" + "".join(re.findall(r"\d", spoken[str(n)])))
        for n in material["write"]
    ]
    return LatinWords(words=words)


@answers(Changes)
def _changes(_material: Material, request: Request[Any]) -> Changes:
    captions = "captions" in request.instructions.split("asks for this change:")[1][:200]
    change = Change(
        action=Action.CAPTIONS_OFF if captions else Action.COVER_TITLE,
        first=0,
        last=0,
        text="" if captions else "A new title",
        file="",
        from_second=0,
        picture="",
        place=Place.FULL,
        template=Template.POINTS,
        lines=[],
        amount=0,
    )
    return Changes(changes=[change], cannot_do="")


@answers(Plan)
def _plan(material: Material, request: Request[Any]) -> Plan:
    if "visual" in material:  # a change: the new words go into the first page asked for
        pages = [Page.model_validate(page) for page in material["visual"]["pages"]]
        number = re.search(r"page to change: (\d+)", request.instructions)
        at = int(number[1]) - 1 if number else 0
        pages[at] = pages[at].model_copy(update={"heading": "A changed heading"})
        return Plan(title=material["visual"]["title"], pages=[pages[at]] if number else pages)
    kind = request.instructions.split("Plan one ")[1].split()[0]
    claim = material["claims"][0]["id"] if material["claims"] else ""
    # A chart needs the claim with the most figures, because it may show no others.
    source = max(material["claims"], key=lambda one: len(numbers(one["text"])), default=None)
    figures = sorted(numbers(source["text"] if source else ""), key=float)[:2]

    def item(name: str, text: str, row: int = 1, value: float = 0, cells: int = 0) -> Item:
        full = ["A made-up cell"] * cells
        return Item(name=name, text=text, cells=full, value=value, row=row, important=row == 1)

    def page(layout: Layout, *items: Item, columns: int = 0) -> Page:
        arrows = [Arrow(from_name="In", to_name="Out", label="then")]
        return Page(
            layout=layout,
            heading=f"A made-up {layout.value}",
            body="One made-up line",
            columns=["One way", "Another"][:columns],
            items=list(items),
            arrows=arrows if layout is Layout.DIAGRAM else [],
            claim_ids=[claim] if claim else [],
            alt_text=f"A made-up {layout.value}",
        )

    single = {
        "infographic": page(Layout.POINTS, item("First", "A point"), item("Second", "Another")),
        "diagram": page(Layout.DIAGRAM, item("In", "It starts"), item("Out", "It ends", row=2)),
        "chart": page(
            Layout.CHART, *(item(f"Bar {n}", f"{n} made up", value=float(n)) for n in figures)
        ).model_copy(update={"claim_ids": [source["id"]] if source else []}),
        "comparison": page(
            Layout.COMPARE, item("Price", "", cells=2), item("Limit", "", cells=2), columns=2
        ),
        "cover": page(Layout.COVER),
    }
    whole = [
        page(Layout.COVER),
        single["infographic"],
        single["diagram"],
        page(Layout.CLOSING),
    ]
    return Plan(title="A made-up visual", pages=[single[kind]] if kind in single else whole)


@answers(ReadingList)
def _reading(material: Material, _request: Request[Any]) -> ReadingList:
    skipped = {"x_post", "instagram", "owner"}
    ids = [source["id"] for source in material["sources"] if source["kind"] not in skipped]
    order = [Priority.FIRST, Priority.NEXT, Priority.LATER]
    return ReadingList(
        items=[
            Reading(source_id=name, priority=order[min(n, 2)], why="A made-up reason to read it")
            for n, name in enumerate(ids[:8])
        ]
    )


MADE_UP_CAPTION = (
    "A made-up first line that stands alone.\n\nThis caption adds one thing that is not on the "
    "slides, and it says that the facts come from the sources of the made-up edition.\n\n"
    "What would you ask first?"
)


@answers(StoryPlan)
def _story(material: Material, request: Request[Any]) -> StoryPlan:
    if "story" in material:  # a change: the new words go into the first slide asked for
        old = material["story"]
        slides = [Slide.model_validate(slide) for slide in old["slides"]]
        number = re.search(r"slide to change: (\d+)", request.instructions)
        at = int(number[1]) - 1 if number else 0
        slides[at] = slides[at].model_copy(update={"heading": "A changed heading", "marked": ""})
        return StoryPlan.model_validate({**old, "slides": [slides[at]] if number else slides})
    claim = material["claims"][0]["id"] if material["claims"] else ""

    def slide(layout: Layout, beat: str, *items: Item, scene: str = "") -> Slide:
        return Slide(
            beat=beat,
            layout=layout,
            heading=f"{beat.capitalize()} in a made-up story",
            marked="made-up story",
            body="One made-up line",
            items=list(items),
            columns=[],
            arrows=[],
            scene=scene,
            claim_ids=[claim] if claim else [],
            alt_text=f"A made-up {beat}",
        )

    def item(name: str, text: str, row: int = 1) -> Item:
        return Item(name=name, text=text, cells=[], value=0, row=row, important=row == 2)

    return StoryPlan(
        title="A made-up story",
        topic=Topic.WORK,
        arc=Arc.DISCOVERY,
        hooks=["What did the desk say?", "It began on a Sunday", "Most people ask too late"],
        slides=[
            slide(Layout.FULL, "hook", scene="A person at a desk at night"),
            slide(Layout.SPLIT, "situation", scene="The same person with a pile of paper"),
            slide(Layout.CHAT, "turn", item("You", "A question"), item("AI", "An answer", 2)),
            slide(Layout.VERSUS, "reason", item("Before", "Slow"), item("After", "Quick", 2)),
            slide(Layout.TYPE, "insight"),
            slide(Layout.CLOSING, "takeaway", scene="The desk in the morning"),
        ],
        caption=MADE_UP_CAPTION,
        hashtags=["MadeUp", "Desk"],
    )


@answers(Illustrations)
def _illustrations(material: Material, _request: Request[Any]) -> Illustrations:
    def shape(draws: Draws, fill: str, x: float, y: float, w: float, h: float) -> Shape:
        path = "M0 0C10 40 60 40 80 0Z" if draws is Draws.PATH else ""
        return Shape(
            draws=draws, x=x, y=y, width=w, height=h, round=8, path=path,
            fill=fill, line="", line_width=0, opacity=1,
        )  # fmt: skip

    person = Figure(
        name="person",
        width=200,
        height=400,
        shapes=[
            shape(Draws.ELLIPSE, "skin_2", 60, 0, 80, 90),
            shape(Draws.PATH, "teal", 60, 90, 0, 0),
        ],
    )
    return Illustrations(
        cast=[person],
        scenes=[
            Scene(
                slide=wanted["slide"],
                background="slate",
                shapes=[
                    shape(Draws.RECT, "steel", 0, wanted["height"] * 0.6, wanted["width"], 300),
                    shape(Draws.ELLIPSE, "amber", 700, 100, 120, 120),
                    shape(Draws.RECT, "sand", 100, 300, 300, 20),
                ],
                figures=[Placed(figure="person", x=300, y=200, scale=1.2, mirrored=False)],
                front=[shape(Draws.RECT, "navy", 0, wanted["height"] - 60, 400, 60)],
                alt_text="",
            )
            for wanted in material["slides"]
        ],
    )


@answers(Doubts)
def _doubts(_material: Material, _request: Request[Any]) -> Doubts:
    return Doubts(doubts=[])


@answers(Around)
def _around(material: Material, _request: Request[Any]) -> Around:
    hooks = ["What changed on Sunday?", "One desk and one question", "Most people skip this"]
    return Around(hooks=hooks, caption=MADE_UP_CAPTION, hashtags=material["now"]["hashtags"])
