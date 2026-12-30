"""`saket publish …`"""

import argparse
import sys
from collections.abc import Generator
from contextlib import contextmanager
from datetime import UTC, datetime

from saket_os.editions import NEW_YORK
from saket_os.errors import OwnerError
from saket_os.options import add_mode
from saket_os.publishing.by_hand import as_page, package
from saket_os.publishing.posts import (
    PAUSED,
    Paused,
    Post,
    State,
    alone,
    load_queue,
    problems,
    refuse,
    save_queue,
)
from saket_os.publishing.prepare import Wanted, check_origin, is_open, is_unchanged, prepare
from saket_os.publishing.send import Sender, approve, up_to_date, with_destination
from saket_os.publishing.settings import (
    Route,
    Send,
    Service,
    load_publishing_settings,
)
from saket_os.research.answers import Audience
from saket_os.safe_log import Event, OwnersName, log, log_error, show_private
from saket_os.settings import RunMode
from saket_os.store import save
from saket_os.video.deliver import note_approvals
from saket_os.workspace import Workspace, open_workspace, reading_once

WENT_WRONG = {State.UNCERTAIN, State.REFUSED, State.PREPARED, State.SENDING}


def add_commands(commands: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    publish = commands.add_parser("publish", help="approve a piece and send it to a channel, once")
    actions = publish.add_subparsers(required=True)

    def action(name: str, text: str, run: object, post: bool = False) -> argparse.ArgumentParser:
        command = actions.add_parser(name, help=text)
        add_mode(command)
        if post:
            command.add_argument("post", help="its name, from `saket publish list`")
        command.set_defaults(run=run)
        return command

    def content(command: argparse.ArgumentParser) -> argparse._MutuallyExclusiveGroup:
        command.add_argument("--text", help="exactly this text")
        command.add_argument("--title")
        time = command.add_mutually_exclusive_group()
        time.add_argument("--at", type=moment, help='New York time, such as "2026-12-30 18:00"')
        return time

    new = action("prepare", "make a post from a draft, a visual or a video", run_prepare)
    new.add_argument("piece", help="a draft such as linkedin-1, a visual or a video project")
    new.add_argument("--visual", help="the pictures that go with a draft, such as carousel-1")
    new.add_argument("--channel", required=True, help="a name from config/publishing.toml")
    new.add_argument("--edition", help="its date, or an inbox item's name. For a draft")
    new.add_argument("--version", type=int, help="which version of a video. The newest if left out")
    new.add_argument("--audience", type=Audience, choices=list(Audience), help="for a video")
    new.add_argument("--again", action="store_true", help="though it already went to that channel")
    content(new)
    action("list", "show every post and its state", run_list)
    action("show", "print everything that would be public, and its code", run_show, post=True)
    allow = action("approve", "allow exactly what the code stands for", run_approve, post=True)
    allow.add_argument("--code", help="from `saket publish show`. Asked for if left out")
    change = action("change", "change a post. It needs approval again", run_change, post=True)
    content(change).add_argument("--no-time", action="store_true", help="the queue's next place")
    action("drop", "remove a post that wasn't sent", run_drop, post=True)
    send = action("send", "send every approved post, or one", run_send)
    send.add_argument("post", nargs="?")
    send.add_argument("--code", help="approve exactly this first, from `saket publish show`")
    action("check", "ask Buffer and YouTube what became of the posts", run_check)
    action("retry", "try an uncertain post again, after looking there", run_retry, post=True)
    action("copy", "print a post that goes by hand, ready to paste", run_copy, post=True)
    done = action("done", "say that it is out: made by hand, or found there", run_done, post=True)
    done.add_argument("--url", required=True, help="its public address")
    done.add_argument("--at", type=moment, help="when, if not just now")
    # The one place where forgetting --mode would be dangerous, so it must be given.
    for name, text, run in (
        ("pause", "send nothing until `resume`", run_pause),
        ("resume", "allow sending again", run_resume),
    ):
        switch = actions.add_parser(name, help=text)
        switch.add_argument("--mode", type=RunMode, choices=list(RunMode), required=True)
        switch.set_defaults(run=run)
    action("channels", "list the channels it can reach", run_channels)


def moment(text: str) -> datetime:
    try:
        found = datetime.fromisoformat(text)
    except ValueError:
        raise argparse.ArgumentTypeError('write it as "2026-12-30 18:00"') from None
    if found.tzinfo:
        return found
    here = found.replace(tzinfo=NEW_YORK)
    if here.astimezone(UTC).astimezone(NEW_YORK).replace(tzinfo=None) != found:
        raise argparse.ArgumentTypeError("the clocks skip that time. Choose another")
    return here


def _log(post: Post, holds: bool = True) -> None:
    log(
        Event.PUBLISH,
        post=OwnersName(post.id),
        state=post.state,
        approved=post.approved and holds,
        send=post.public.send,
    )


def described(post: Post) -> str:
    """Everything that is approved, and nothing that isn't."""
    public = post.public
    account = public.account or "no account chosen yet"
    straight = public.through is Route.YOUTUBE
    how = f"{public.send.value}, {public.visibility.value}"
    when = "the queue's next free place"
    if straight and public.send is Send.DRAFT:
        how, when = "uploaded as private", "when you make it public in YouTube Studio"
    elif straight:
        how, when = f"straight to YouTube, {public.visibility.value}", "as soon as it is sent"
    if public.send is Send.BY_HAND:
        when = "when you post it"
    elif public.when:
        when = f"{public.when.astimezone(NEW_YORK):%A %d %B %Y, %H:%M} New York"
    lines = [
        f"Post:       {post.id}",
        f"Channel:    {public.channel} ({public.service.value}, {account})",
        f"How:        {how}",
        f"Time:       {when}",
        f"From:       {post.origin.batch or 'video'} {post.origin.name}, v{post.origin.version}",
        f"Label:      {'made with AI' if public.made_with_ai else 'none'}",
    ]
    if post.state is not State.PREPARED:
        lines.append(f"State:      {post.state.value} {post.url}".rstrip())
    if post.file:
        lines.append(f"Video:      {post.file}")
    if public.document_title:
        lines.append(f"Document:   {post.files[0]}, with the title {public.document_title!r}")
    for number, (file, picture) in enumerate(zip(post.files, public.pictures, strict=False), 1):
        lines.append(f"Picture {number}:  {file}\n            {picture.alt_text}")
    lines += [f"Check:      {doubt}" for doubt in post.to_check]
    if post.problem:
        lines.append(f"Problem:    {post.problem}")
    has_title = public.service in (Service.YOUTUBE, Service.SUBSTACK)
    title = "Title:     " if has_title or post.about.format == "newsletter" else "Not public:"
    lines += [
        f"{title} {public.title}",
        "Text:",
        "",
        public.text,
        "",
        f"Code:       {post.code}",
    ]
    return "\n".join(lines)


def run_prepare(options: argparse.Namespace) -> int:
    workspace, settings = open_workspace(options.mode), load_publishing_settings()
    channel = settings.channels.get(options.channel)
    if channel is None:
        raise OwnerError(f"Channels are: {', '.join(settings.channels)}")
    wanted = Wanted(
        piece=options.piece,
        channel=options.channel,
        edition=options.edition,
        version=options.version,
        text=options.text,
        title=options.title,
        when=options.at,
        audience=options.audience or Audience.GENERAL,
        again=options.again,
        visual=options.visual,
    )
    with alone(workspace.local):
        queue = load_queue(workspace.store)
        post = prepare(workspace, queue, wanted, channel)
        # A dry run sends nothing, so it needs no Buffer key.
        if channel.send is not Send.BY_HAND and workspace.mode is not RunMode.DRY_RUN:
            straight = channel.through is Route.YOUTUBE
            there = workspace.uploader() if straight else workspace.publisher()
            post.public = with_destination(post.public, settings, there)
        save_queue(workspace.store, queue)
    _log(post)
    _show(workspace, post)
    return 0


def _show(workspace: Workspace, post: Post) -> None:
    show_private(described(post))
    if post.files:
        folder = post.files[0].rsplit("/", 1)[0]
        show_private(f"Look at the files: {workspace.store.link(folder)}")


def run_list(options: argparse.Namespace) -> int:
    workspace = reading_once(open_workspace(options.mode))
    for post in load_queue(workspace.store).posts:
        holds = not is_open(post) or not post.approved or is_unchanged(workspace, post)
        _log(post, holds)
        if not holds:
            show_private(f"{post.id}: what it was made from has changed. Prepare it again")
    return 0


def run_show(options: argparse.Namespace) -> int:
    workspace = open_workspace(options.mode)
    post = load_queue(workspace.store).find(options.post)
    _show(workspace, up_to_date(post, load_publishing_settings()) if is_open(post) else post)
    return 0


def run_approve(options: argparse.Namespace) -> int:
    workspace, settings = open_workspace(options.mode), load_publishing_settings()
    code = options.code
    if code is None:
        if not sys.stdin.isatty():
            raise OwnerError("Add --code, from `saket publish show`")
        post = up_to_date(load_queue(workspace.store).find(options.post), settings)
        _show(workspace, post)
        if input("\nPublish exactly this? Type yes: ").strip().casefold() != "yes":
            raise OwnerError("Not approved")
        code = post.code
    with alone(workspace.local):
        post = approve(workspace, settings, options.post, code)
        if post.file:
            note_approvals(workspace, post.origin.name)
    _log(post)
    return 0


def run_change(options: argparse.Namespace) -> int:
    workspace = open_workspace(options.mode)
    with alone(workspace.local):
        post = _changed(workspace, options)
    _log(post)
    show_private(described(post))
    return 0


def _changed(workspace: Workspace, options: argparse.Namespace) -> Post:
    queue = load_queue(workspace.store)
    post = queue.find(options.post)
    if not is_open(post):
        raise OwnerError("That post went out already")
    new = {
        "text": options.text,
        "title": options.title,
        "when": options.at.astimezone(UTC) if options.at else None,
    }
    update = {name: value for name, value in new.items() if value is not None}
    if options.no_time:
        update["when"] = None
    if not update:
        raise OwnerError("Say what to change: --text, --title, --at or --no-time")
    if options.at and options.at <= workspace.now():
        raise OwnerError("That time has passed")
    public = post.public.model_copy(update=update)
    refuse(problems(public))
    post.public, post.state, post.problem = public, State.PREPARED, ""
    post.approved_code, post.approved_at = "", None
    save_queue(workspace.store, queue)
    return post


def run_drop(options: argparse.Namespace) -> int:
    workspace = open_workspace(options.mode)
    with alone(workspace.local):
        queue = load_queue(workspace.store)
        post = queue.find(options.post)
        if not is_open(post):
            raise OwnerError("That post went out already, so its record stays")
        queue.posts.remove(post)
        save_queue(workspace.store, queue)
    log(Event.PUBLISH, posts=len(queue.posts))
    return 0


def _report(post: Post, error: Exception) -> None:
    _log(post)
    log_error(error)


@contextmanager
def _sender(options: argparse.Namespace) -> Generator[Sender]:
    workspace, settings = open_workspace(options.mode), load_publishing_settings()
    with alone(workspace.local):
        yield Sender(workspace, workspace.publisher(), settings, _report)


def _note_videos(sender: Sender) -> None:
    for name in {post.origin.name for post in sender.queue.posts if post.file}:
        note_approvals(sender.workspace, name)


def run_send(options: argparse.Namespace) -> int:
    if options.code:
        if not options.post:
            raise OwnerError("A code is for one post, so name it")
        run_approve(options)
    with _sender(options) as sender:
        done = sender.send(options.post)
        _note_videos(sender)
    log(Event.PUBLISH, posts=done.total(), **{state.value: count for state, count in done.items()})
    return 1 if any(done[state] for state in WENT_WRONG) else 0


def run_check(options: argparse.Namespace) -> int:
    with _sender(options) as sender:
        waiting = [post for post in sender.queue.posts if post.state is not State.PUBLISHED]
        done = sender.check()
        _note_videos(sender)
    for post in waiting:
        if post.state is State.PUBLISHED:
            show_private(f"{post.id}: {post.url or 'published, without an address'}")
    log(Event.PUBLISH, posts=done.total(), **{state.value: count for state, count in done.items()})
    return 1 if done[State.REFUSED] or done[State.UNCERTAIN] else 0


def run_retry(options: argparse.Namespace) -> int:
    with _sender(options) as sender:
        _log(sender.retry(options.post))
    return 0


def run_copy(options: argparse.Namespace) -> int:
    workspace = open_workspace(options.mode)
    post = load_queue(workspace.store).find(options.post)
    if post.public.send is not Send.BY_HAND:
        raise OwnerError("That post doesn't go by hand. Use `saket publish approve` and `send`")
    check_origin(workspace, post)
    refuse(problems(post.public))
    if post.about.format == "newsletter":
        path = f"publishing/{post.id}.html"
        workspace.local.write(path, as_page(post.public.title, post.public.text).encode())
        show_private(
            f"Open this in a browser, select all, copy and paste:\n{_place(workspace, path)}"
        )
    else:
        show_private(post.public.text)
    if post.files:
        folder = package(workspace, post)
        show_private(f"\nThe files, the words and how to post them: {workspace.store.link(folder)}")
    if post.file:
        show_private(f"\nVideo: {post.file}")
    return 0


def _place(workspace: Workspace, path: str) -> str:
    return str((workspace.local.root / path).resolve())


def run_done(options: argparse.Namespace) -> int:
    workspace = open_workspace(options.mode)
    if not options.url.startswith("https://"):
        raise OwnerError("The address must start with https://")
    if options.at and options.at > workspace.now():
        raise OwnerError("That time hasn't come yet")
    with alone(workspace.local):
        queue = load_queue(workspace.store)
        post = queue.find(options.post)
        if post.public.send is not Send.BY_HAND and post.state is not State.UNCERTAIN:
            raise OwnerError("The program sends that one. `saket publish check` finds its address")
        post.state, post.url = State.PUBLISHED, options.url
        post.published = options.at or post.published or workspace.now()
        save_queue(workspace.store, queue)
    _log(post)
    return 0


def run_pause(options: argparse.Namespace) -> int:
    workspace = open_workspace(options.mode)
    save(workspace.store, PAUSED, Paused(since=workspace.now()))
    log(Event.PUBLISH, paused=True)
    return 0


def run_resume(options: argparse.Namespace) -> int:
    save(open_workspace(options.mode).store, PAUSED, Paused(since=None))
    log(Event.PUBLISH, paused=False)
    return 0


def run_channels(options: argparse.Namespace) -> int:
    workspace = open_workspace(options.mode)
    for channel in workspace.publisher().channels():
        state = "" if channel.working else " (must be connected again)"
        show_private(f"{channel.service}: {channel.name}{state}")
    if any(c.through is Route.YOUTUBE for c in load_publishing_settings().channels.values()):
        for channel in workspace.uploader().channels():
            show_private(f"{channel.service}, straight there: {channel.name}")
    return 0
