"""One thing to try, every two weeks. It changes nothing until the owner accepts it."""

from datetime import date, datetime

from pydantic import Field

from saket_os.analytics.answers import Proposal
from saket_os.analytics.report import NAMES
from saket_os.analytics.settings import AnalyticsSettings, Where
from saket_os.asking import ask, instructions
from saket_os.decisions import Decision, accept, end, load_decisions
from saket_os.editions import NEW_YORK, Edition
from saket_os.errors import OwnerError
from saket_os.evidence import Record, as_material, unsupported_numbers, without_links
from saket_os.providers import Provider, Request
from saket_os.store import Store, load, save

EXPERIMENTS = "analytics/experiments.json"  # written by the weekly report only
LEAST_POSTS, MOST_POSTS = 3, 12


class Experiment(Record):
    id: str
    made: datetime
    proposal: Proposal

    @property
    def decision(self) -> str:
        """What the research workflow is told, once it is accepted."""
        p = self.proposal
        return f"For {p.where}, try this in {p.posts} posts: {p.change} Keep: {p.keep_the_same}"


class Experiments(Record):
    experiments: list[Experiment] = Field(default_factory=list)
    asked_for: date | None = None  # the last week a model was asked about, whatever it said


def _load(store: Store) -> Experiments:
    return load(store, EXPERIMENTS, Experiments) or Experiments()


def load_experiments(store: Store) -> list[Experiment]:
    return _load(store).experiments


def _day(moment: datetime) -> date:
    return moment.astimezone(NEW_YORK).date()


def is_due(store: Store, settings: AnalyticsSettings, week: Edition, now: datetime) -> bool:
    saved = _load(store)
    if saved.asked_for == week.monday:
        return False
    # A report that was made up for on a Monday or Tuesday mustn't delay the next one a week.
    wait = settings.experiment_every_days - 2
    return not saved.experiments or (_day(now) - _day(saved.experiments[-1].made)).days >= wait


def propose(
    provider: Provider, store: Store, facts: str, week: Edition, now: datetime
) -> Experiment | None:
    """A checked proposal, or None if the model couldn't make a good one."""
    earlier = load_experiments(store)
    # Saved before asking, so that a report which has to be made again doesn't ask again.
    save(store, EXPERIMENTS, Experiments(experiments=earlier, asked_for=week.monday))

    def wrong(answer: Proposal) -> list[str]:
        found = []
        if answer.where not in list(Where):
            found.append("where isn't one of the places")
        if not LEAST_POSTS <= answer.posts <= MOST_POSTS:
            found.append(f"posts must be from {LEAST_POSTS} to {MOST_POSTS}")
        words = (answer.change, answer.keep_the_same, answer.measure, answer.reason)
        if not all(text.strip() for text in words):
            found.append("Something is empty")
        known = [facts, f"{answer.posts} posts", "24 hours, 7 days, 2 weeks"]
        if extra := unsupported_numbers(" ".join(words), known):
            found.append(f"These figures aren't in the report: {sorted(extra)}")
        return found

    prompt = instructions("experiment", places=", ".join(Where), least=LEAST_POSTS, most=MOST_POSTS)
    material = as_material(report=facts, earlier_experiments=[e.proposal for e in earlier])
    answer = ask(provider, Request(prompt, Proposal, material), wrong)
    if answer.problems:
        return None
    new = Experiment(id=f"e-{_day(now)}", made=now, proposal=without_links(answer.data))
    others = [experiment for experiment in earlier if experiment.id != new.id]
    save(store, EXPERIMENTS, Experiments(experiments=[*others, new], asked_for=week.monday))
    return new


def described(store: Store) -> str:
    """The newest proposal and what is running, for the end of the report."""
    decisions = load_decisions(store)
    parts = ["## Experiment"]
    earlier = load_experiments(store)
    decided = {d.id for d in decisions.decisions} | set(decisions.ended)
    if earlier and earlier[-1].id not in decided:
        p, name = earlier[-1].proposal, earlier[-1].id
        parts += [
            f"**Proposal {name}, for {NAMES[Where(p.where)]}:** {p.change}",
            f"- Keep the same: {p.keep_the_same}\n- Look at: {p.measure}\n"
            f"- Needs: {p.posts} posts\n- Why: {p.reason}",
            f"Nothing changes unless you accept it: `uv run saket analytics accept {name} "
            f"--mode production`. To decline: `uv run saket analytics stop {name} "
            "--mode production`.",
        ]
    for decision in decisions.decisions:
        parts.append(f"**Running since {decision.accepted}, {decision.id}:** {decision.text}")
    if len(parts) == 1:
        parts.append("None now.")
    return "\n\n".join(parts) + "\n"


def accept_experiment(store: Store, name: str, now: datetime) -> None:
    for experiment in load_experiments(store):
        if experiment.id == name:
            accept(store, Decision(id=name, text=experiment.decision, accepted=_day(now)))
            return
    raise OwnerError("There is no proposal with that name. The report has it")


def stop_experiment(store: Store, name: str) -> None:
    known = {e.id for e in load_experiments(store)}
    if name not in known | {d.id for d in load_decisions(store).decisions}:
        raise OwnerError("There is no experiment with that name")
    end(store, name)
