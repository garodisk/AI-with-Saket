"""What the next edition will probably use, from the last one and the settings. Nothing is asked."""

from collections.abc import Sequence
from decimal import Decimal

from saket_os.costs import NAMES, usd, warnings
from saket_os.research.edition import Manifest, latest_delivered
from saket_os.research.settings import ResearchSettings, SourceSettings
from saket_os.research.x_discovery import searches_due
from saket_os.settings import Auth, Job, ProviderSettings
from saket_os.spending import Account, SpendingSettings
from saket_os.workspace import Workspace


def most_for_x(
    workspace: Workspace,
    settings: ResearchSettings,
    sources: SourceSettings,
    spending: SpendingSettings,
) -> Decimal:
    """Every search that is due, full, and with a different author for each post."""
    due = searches_due(workspace.store, sources.x, workspace.now())
    checked = 2 * settings.x.confirm  # posts from Grok, looked up in two of the steps
    prices = spending.x_prices
    each = prices.usd_per_post + prices.usd_per_author
    return (sum(plan.posts for plan in due) + checked) * each


def estimate(
    workspace: Workspace,
    settings: ResearchSettings,
    sources: SourceSettings,
    providers: ProviderSettings,
    spending: SpendingSettings,
) -> str:
    accounts = {account.service: account for account in workspace.accounts()}
    most: dict[str, Decimal] = {}
    if settings.use.x:
        most["x"] = most_for_x(workspace, settings, sources, spending)
    for job in Job:
        chosen = providers.for_job(job)
        if chosen.auth is Auth.PAID_KEY and chosen.max_usd_per_run is not None:
            name = chosen.provider.value
            most[name] = most.get(name, Decimal(0)) + chosen.max_usd_per_run
    capped = {
        name: min(amount, _left(accounts.get(name)) if name in accounts else amount)
        for name, amount in most.items()
    }
    parts = ["# Before the next edition", _last(latest_delivered(workspace))]
    lines = [
        f"- {NAMES[name]}: at most {usd(amount)}"
        + (f", because only that is left of {usd(most[name])}" if amount < most[name] else "")
        for name, amount in capped.items()
    ]
    total = sum(capped.values(), Decimal(0))
    parts += [f"**At most {usd(total)} will be charged.** Usually it is less.", "\n".join(lines)]
    parts.append("Claude or Codex on a plan and Gemini's free tier add nothing to that.")
    parts += [f"**Careful:** {warning}" for warning in warnings(_all(accounts))]
    return "\n\n".join(part for part in parts if part)


def _all(accounts: dict[str, Account]) -> Sequence[Account]:
    return list(accounts.values())


def _left(account: Account | None) -> Decimal:
    return max(account.limit - account.spent, Decimal(0)) if account else Decimal(0)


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
