"""`saket photos …`"""

import argparse

from saket_os.inbox.library import described
from saket_os.inbox.photos import begin, bring_in
from saket_os.options import add_mode
from saket_os.safe_log import Event, log, show_private
from saket_os.workspace import open_workspace


def add_commands(commands: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    photos = commands.add_parser("photos", help="pick recordings and photos in Google Photos")
    actions = photos.add_subparsers(required=True)
    pick = actions.add_parser("pick", help="get a link to choose with, on any phone or computer")
    pick.add_argument("--most", type=int, default=20, help="how many files can be chosen")
    pick.set_defaults(run=run_pick)
    bring = actions.add_parser("import", help="bring what was chosen into the inbox")
    bring.add_argument("--wait", action="store_true", help="wait until the choice is made")
    bring.set_defaults(run=run_import)
    for command in (pick, bring):
        add_mode(command)


def run_pick(options: argparse.Namespace) -> int:
    picking = begin(open_workspace(options.mode), options.most)
    show_private(picking.link)
    log(Event.PHOTOS, most=picking.most, chosen=picking.chosen)
    return 0


def run_import(options: argparse.Namespace) -> int:
    done = bring_in(open_workspace(options.mode), options.wait)
    log(
        Event.PHOTOS,
        chosen=done.chosen,
        new=len(done.new),
        already_here=len(done.known),
        not_ready=len(done.later) + len(done.missed),
        failed=len(done.failed),
    )
    if lines := [described(handled) for handled in [*done.new, *done.known]]:
        show_private("\n".join(lines))
    if done.later:
        show_private(f"Google is still preparing: {', '.join(done.later)}. Import again later")
    if done.failed:
        show_private(f"Left out: {', '.join(done.failed)}")
    if done.missed:
        show_private(f"Didn't arrive: {', '.join(done.missed)}. Import again")
    return 1 if done.failed or done.missed else 0
