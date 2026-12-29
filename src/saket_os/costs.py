"""`saket spending`: what was used and what it cost, for the owner and for the report.

Four things stay apart: what a plan includes, what is free, what was really charged, and what a
plan's use would have cost through an API. What no service tells us is listed as not known.
"""

import argparse
import re
from collections import defaultdict
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from enum import StrEnum

from saket_os.editions import NEW_YORK
from saket_os.errors import OwnerError
from saket_os.safe_log import show_private
from saket_os.spending import Account, show_accounts
from saket_os.store import Store
from saket_os.usage import FOLDER, Line, Paid, RunRecord, merged, runs_of
from saket_os.workspace import Workspace, open_workspace

NAMES = {
    "claude": "Claude",
    "codex": "Codex",
    "gemini": "Gemini",
    "grok": "Grok, directly",
    "openrouter": "OpenRouter",
    "x": "X API",
    "youtube": "YouTube API",
    "heygen": "HeyGen API",
}
PAID_WITH = {Paid.PLAN: "your plan", Paid.FREE: "free tier", Paid.CHARGED: "money"}
NOT_KNOWN = (
    "What is left of your Claude and ChatGPT plans' own limits. Their tools don't say.",
    "Requests to Buffer, Gmail and Drive. They cost nothing, so they aren't counted.",
    "What HeyGen, Claude Code or Codex used when you worked in them yourself.",
    "GitHub's own preparation time. Only this program's minutes are counted. GitHub doesn't "
    "charge a public repo for its standard runners.",
)


class Period(StrEnum):
    TODAY = "today"
    WEEK = "week"
    MONTH = "month"


class By(StrEnum):
    SERVICE = "service"
    WORKFLOW = "workflow"
    RUN = "run"


def usd(amount: Decimal) -> str:
    return f"${amount:.2f}" if amount >= Decimal("0.01") or not amount else f"${amount:.4f}"


def since(period: Period, now: datetime) -> datetime:
    """Days and weeks are the owner's, in New York. Months are UTC, like the limits."""
    if period is Period.MONTH:
        return now.astimezone(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    day = now.astimezone(NEW_YORK).date()
    if period is Period.WEEK:
        day -= timedelta(days=day.weekday())
    return datetime.combine(day, time(), NEW_YORK)


def runs_since(store: Store, start: datetime, now: datetime) -> list[RunRecord]:
    first, last = start.astimezone(UTC).date(), now.astimezone(UTC).date()
    months = sorted({f"{day:%Y-%m}" for day in (first, last)})
    found = [record for month in months for record in runs_of(store, month)]
    return [record for record in found if record.started >= start]


def charged(lines: Sequence[Line]) -> Decimal:
    return sum((line.charged_usd for line in lines), Decimal(0))


def headline(lines: Sequence[Line]) -> str:
    total = charged(lines)
    by_price_list = charged([line for line in lines if line.from_prices])
    said = f"**Charged: {usd(total)}.**"
    if by_price_list:
        said += (
            f" {usd(by_price_list)} of it is worked out from price lists, because the service "
            "doesn't say what a request cost."
        )
    return said


def plan_worth(lines: Sequence[Line]) -> str:
    """Never added to what was charged."""
    worth = [line.api_price_usd for line in lines if line.api_price_usd is not None]
    if not worth:
        return ""
    return (
        f"Your plans covered use that would have cost about {usd(sum(worth, Decimal(0)))} through "
        "an API, by the tool's own count. Nothing was charged for it."
    )


def warnings(accounts: Sequence[Account]) -> list[str]:
    """For a report or an email, which must not fail because Drive can't be reached."""
    try:
        return _warnings(accounts)
    except OwnerError:
        return ["This month's record of money couldn't be read, so what is left isn't known."]


def _warnings(accounts: Sequence[Account]) -> list[str]:
    return [
        f"{NAMES.get(a.service, a.service)} has used {usd(a.spent)} of this month's ${a.limit}."
        + (" Nothing more is bought there this month." if a.spent >= a.limit else "")
        for a in accounts
        if a.is_nearly_used
    ]


def _row(cells: Sequence[object]) -> str:
    return "| " + " | ".join(str(cell) for cell in cells) + " |"


def _table(head: Sequence[str], rows: Sequence[Sequence[object]]) -> str:
    return "\n".join([_row(head), _row(["---"] * len(head)), *(_row(row) for row in rows)])


def _units(units: dict[str, float]) -> str:
    return ", ".join(f"{amount:g} {name}" for name, amount in sorted(units.items())) or "-"


def _costliest(line: Line) -> tuple[Decimal, int]:
    return -line.charged_usd, -(line.input_tokens + line.output_tokens)


def by_service(lines: Sequence[Line]) -> str:
    together = merged([line.model_copy(update={"job": ""}) for line in lines])
    rows = [
        (
            NAMES.get(line.service, line.service),
            line.model or "-",
            f"{PAID_WITH[line.paid]} ({line.sign_in})",
            line.requests,
            line.errors,
            line.retries,
            f"{line.seconds / 60:.1f}" if line.seconds else "-",
            f"{line.input_tokens:,}",
            f"{line.output_tokens:,}",
            _units(line.units),
            usd(line.charged_usd) if line.paid is Paid.CHARGED else "-",
        )
        for line in sorted(together, key=_costliest)
    ]
    head = "Service,Model,Paid with,Requests,Errors,Sent again,Minutes,Tokens read,written"
    return _table([*head.split(","), "Also", "Charged"], rows)


def by_run(records: Sequence[RunRecord], together: bool) -> str:
    """Each run, or each kind of run. The most expensive first."""
    groups: dict[str, list[RunRecord]] = defaultdict(list)
    for record in records:
        when = "" if together else f"{record.started.astimezone(NEW_YORK):%Y-%m-%d %H:%M} "
        groups[f"{when}{record.workflow}"].append(record)
    rows = []
    for name, runs in groups.items():
        lines = [line for run in runs for line in run.lines]
        github = sum(run.minutes for run in runs if run.place == "github")
        rows.append(
            (
                charged(lines),
                sum(line.input_tokens + line.output_tokens for line in lines),
                (
                    name,
                    len(runs),
                    sum(not run.finished for run in runs),
                    f"{sum(run.minutes for run in runs):.0f}",
                    f"{github:.0f}",
                    sum(line.requests for line in lines),
                ),
            )
        )
    rows.sort(key=lambda row: (-row[0], -row[1]))
    head = ("What", "Runs", "Failed", "Minutes", "On GitHub", "Requests", "Tokens", "Charged")
    return _table(head, [(*cells, f"{tokens:,}", usd(cost)) for cost, tokens, cells in rows])


def budgets(accounts: Sequence[Account], month: Sequence[RunRecord]) -> str:
    rows, loose = [], []
    recorded: dict[str, Decimal] = defaultdict(Decimal)
    for line in (line for record in month for line in record.lines):
        recorded[line.service] += line.charged_usd
    for a in accounts:
        name, spent = NAMES.get(a.service, a.service), a.spent
        rows.append((name, usd(spent), f"${a.limit}", usd(max(a.limit - spent, Decimal(0)))))
        without = spent - recorded[a.service]
        if without >= Decimal("0.005"):
            loose.append(
                f"{name}: {usd(without)} of this month's amount has no details. It was used "
                "before details were kept, or its answer was lost and it is counted to be safe."
            )
    table = _table(("Service", "Used this month", "Limit", "Left"), rows)
    return "\n\n".join([table, *loose])


def summary(
    title: str,
    records: Sequence[RunRecord],
    month: Sequence[RunRecord],
    accounts: Sequence[Account],
    by: By = By.SERVICE,
) -> str:
    lines = [line for record in records for line in record.lines]
    parts = [f"# {title}"]
    if lines:
        table = by_service(lines) if by is By.SERVICE else by_run(records, by is By.WORKFLOW)
        parts += [headline(lines), plan_worth(lines), table]
    else:
        parts.append("No use was recorded in this time.")
    parts += [f"**Careful:** {warning}" for warning in warnings(accounts)]
    parts += ["## Budgets", budgets(accounts, month)]
    parts += ["## Not known", "\n".join(f"- {item}" for item in NOT_KNOWN)]
    return "\n\n".join(part for part in parts if part) + "\n"


def cost_lines(lines: Sequence[Line], accounts: Sequence[Account] = ()) -> list[str]:
    """The short version, for the report."""
    found = [headline(lines)]
    for line in sorted(merged([i.model_copy(update={"job": ""}) for i in lines]), key=_costliest):
        parts = [f"{line.requests} requests"]
        if line.input_tokens + line.output_tokens:
            parts.append(f"{line.input_tokens + line.output_tokens:,} tokens")
        parts += [_units(line.units)] if line.units else []
        parts += [f"{line.errors} failed"] if line.errors else []
        name = NAMES.get(line.service, line.service) + (f" ({line.model})" if line.model else "")
        money = usd(line.charged_usd) if line.paid is Paid.CHARGED else PAID_WITH[line.paid]
        found.append(f"{name}: {', '.join(parts)}. Paid with: {money}.")
    found += [plan_worth(lines)] if plan_worth(lines) else []
    return [*found, *warnings(accounts)]


def collected_before(store: Store, start: datetime, end: datetime) -> list[str]:
    """What the daily collections were charged for posts that this edition could use."""
    try:
        records = runs_since(store, start, end)
    except OwnerError:
        return ["What the daily collections before it were charged isn't known."]
    lines = [i for r in records if r.workflow == "research collect" for i in r.lines]
    if not charged(lines):
        return []
    return [f"The daily collections before it were charged {usd(charged(lines))} more."]


def save_summaries(store: Store, accounts: Sequence[Account], now: datetime) -> None:
    """This week's and this month's, next to the records."""
    month = runs_since(store, since(Period.MONTH, now), now)
    start = since(Period.WEEK, now)
    week = runs_since(store, start, now)
    files = {
        f"week-{start:%Y-%m-%d}": summary(f"The week of {start:%Y-%m-%d}", week, month, accounts),
        f"month-{now.astimezone(UTC):%Y-%m}": summary(
            f"{now.astimezone(UTC):%B %Y}", month, month, accounts, By.WORKFLOW
        ),
    }
    for name, text in files.items():
        store.write(f"{FOLDER}/{name}.md", text.encode())


def add_command(
    commands: "argparse._SubParsersAction[argparse.ArgumentParser]",
    add_mode: Callable[[argparse.ArgumentParser], None],
) -> None:
    spending = commands.add_parser("spending", help="show what was used and what it cost")
    add_mode(spending)
    spending.add_argument("--period", type=Period, choices=list(Period), default=Period.MONTH)
    spending.add_argument("--by", type=By, choices=list(By), default=By.SERVICE)
    spending.add_argument(
        "--check", action="store_true", help="ask the services themselves, and compare"
    )
    spending.set_defaults(run=show)


def show(options: argparse.Namespace) -> int:
    workspace = open_workspace(options.mode)
    accounts, now = workspace.accounts(), workspace.now()
    show_accounts(accounts)
    if options.check:
        show_private("\n".join(compare(workspace)))
        return 0
    store = workspace.books or workspace.store
    month = runs_since(store, since(Period.MONTH, now), now)
    start = since(options.period, now)
    records = runs_since(store, start, now)
    titles = {
        Period.TODAY: f"Today, {_day(now)}",
        Period.WEEK: f"This week, since {_day(start)}",
        Period.MONTH: f"{now.astimezone(UTC):%B %Y}",
    }
    show_private(summary(titles[options.period], records, month, accounts, options.by))
    return 0


def _day(moment: datetime) -> date:
    return moment.astimezone(NEW_YORK).date()


def compare(workspace: Workspace) -> list[str]:
    """Our count next to the service's own, where there is one. Asking costs nothing."""
    store, now = workspace.books or workspace.store, workspace.now()
    month = runs_since(store, since(Period.MONTH, now), now)
    posts = sum(
        line.units.get("posts", 0)
        for record in month
        for line in record.lines
        if line.service == "x"
    )
    spent = {account.service: account.spent for account in workspace.accounts()}
    lines = []
    for name, ask in workspace.reports.items():
        try:
            said = ask()
        except OwnerError as error:
            lines.append(f"{NAMES[name]}: couldn't be asked. {error}.")
            continue
        ours = f"We count {usd(spent.get(name, Decimal(0)))} this month"
        ours += f", and {posts:g} posts since details are kept" if name == "x" else ""
        lines.append(f"{NAMES[name]}: {ours}. It says: {said}.")
    return [*lines, "The other services have no number that this program can ask for."]


def workflow_name(words: Sequence[str]) -> str:
    """The command without its options or anything the owner typed."""
    named = []
    for word in words[:2]:
        if not re.fullmatch(r"[a-z][a-z-]{1,30}", word):
            break
        named.append(word)
    return " ".join(named)
