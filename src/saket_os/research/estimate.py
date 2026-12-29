"""The most that the limits allow the next edition to be charged. Nothing is asked, and nothing
is guessed: what it will really cost depends on how many posts there are.
"""

from collections.abc import Sequence
from decimal import Decimal

from saket_os.costs import NAMES, usd, warnings
from saket_os.research.settings import ResearchSettings, SourceSettings
from saket_os.research.versions import Component, Manifest, latest_delivered
from saket_os.settings import Auth, Job, ProviderSettings
from saket_os.spending import SpendingSettings
from saket_os.workspace import Workspace


def most_for_x(
    settings: ResearchSettings, sources: SourceSettings, spending: SpendingSettings
) -> Decimal:
    """Every search, whether it is due today or not, full and with a new author for each post."""
    checked = 2 * settings.x.confirm  # posts from Grok, looked up in two of the steps
    prices = spending.x_prices
    each = prices.usd_per_post + prices.usd_per_author
    return (sum(plan.posts for plan in sources.x.plans) + checked) * each


def estimate(
    workspace: Workspace,
    settings: ResearchSettings,
    sources: SourceSettings,
    providers: ProviderSettings,
    spending: SpendingSettings,
    parts: Sequence[Component] = (),
) -> str:
    """For a whole edition, or for a new look at some parts of a finished one."""
    most: dict[str, Decimal] = {}
    with_x = not parts or Component.X in parts
    if settings.use.paid_x_api and with_x:
        most["x"] = most_for_x(settings, sources, spending)
    for job in Job:
        chosen = providers.for_job(job)
        if job is Job.SEARCH_X and not (settings.use.paid_x_search and with_x):
            continue
        if chosen.auth is Auth.PAID_KEY and chosen.max_usd_per_run is not None:
            name = chosen.provider.value
            most[name] = most.get(name, Decimal(0)) + chosen.max_usd_per_run
    # A service without a monthly limit can't be used at all.
    limits = spending.monthly_usd
    most = {name: min(amount, limits.get(name, Decimal(0))) for name, amount in most.items()}
    accounts = {account.service: account for account in workspace.accounts()}
    lines = []
    for name, amount in most.items():
        left = max(limits[name] - accounts[name].spent, Decimal(0)) if name in limits else amount
        less = f", but only {usd(left)} is left this month" if left < amount else ""
        lines.append(f"- {NAMES[name]}: {usd(amount)}{less}")
    said = [
        f"# Before a new look at {', '.join(parts)}" if parts else "# Before the next edition",
        _last(latest_delivered(workspace)),
        f"**The limits allow about {usd(sum(most.values(), Decimal(0)))} for one run.** "
        "Usually it is less.",
        "\n".join(lines),
        "One request can go a little past a limit. A run that stopped and is started again gets "
        "the limits of one run again, but never more than the month's.",
        "Claude or Codex on a plan and Gemini's free tier add nothing to that.",
        *(f"**Careful:** {warning}" for warning in warnings(list(accounts.values()))),
    ]
    return "\n\n".join(part for part in said if part)


def _last(manifest: Manifest | None) -> str:
    if manifest is None:
        return "There is no finished edition yet, so nothing says what one usually uses."
    tokens = sum(line.input_tokens + line.output_tokens for line in manifest.usage.values())
    if manifest.services:
        money = usd(sum((line.charged_usd for line in manifest.services), Decimal(0)))
    else:  # made before X was in the record
        money = usd(sum((line.cost_usd for line in manifest.usage.values()), Decimal(0)))
        money += " without the X API"
    return (
        f"The last edition, {manifest.edition}, took {manifest.minutes:.0f} minutes and "
        f"{tokens:,} tokens, and was charged {money}."
    )
