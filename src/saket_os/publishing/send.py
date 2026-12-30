"""Sends approved posts, and finds out what became of the ones that were sent."""

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from saket_os.errors import MissingError, OwnerError, ServiceError, UncertainError
from saket_os.publishing.buffer import (
    BufferState,
    Channel,
    Publisher,
    RefusedError,
    the_channel,
)
from saket_os.publishing.pictures import stored
from saket_os.publishing.posts import (
    Post,
    Public,
    State,
    Upload,
    approved_files,
    is_paused,
    load_queue,
    problems,
    refuse,
    save_queue,
    with_channel,
)
from saket_os.publishing.prepare import check_origin, is_open
from saket_os.publishing.settings import PublishingSettings, Route, Send
from saket_os.publishing.turn import still_alone
from saket_os.safe_log import show_private
from saket_os.settings import RunMode
from saket_os.store import checksum
from saket_os.workspace import Workspace

TOO_MANY_REQUESTS = 429
REFUSALS = {400, 401, 403, 413}  # to an upload. 404 means that its session is over


class HasChannels(Protocol):
    def channels(self) -> list[Channel]: ...


class PausedError(OwnerError):
    """Stops every post, not only the one being sent."""


@dataclass
class Sender:
    workspace: Workspace
    publisher: Publisher
    settings: PublishingSettings
    report: Callable[[Post, Exception], None]

    def __post_init__(self) -> None:
        self.queue = load_queue(self.workspace.store)

    def save(self) -> None:
        save_queue(self.workspace.store, self.queue)

    def send(self, name: str | None = None) -> Counter[State]:
        """Sends the approved posts, or one of them. One that fails doesn't stop the others."""
        if self.workspace.mode is RunMode.DRY_RUN:
            raise OwnerError(
                "A dry run publishes nothing. Prepare the piece with --mode production"
            )
        self.reconcile()
        chosen = [self.queue.find(name)] if name else list(self.queue.posts)
        done: Counter[State] = Counter()
        for post in chosen:
            ready = post.state is State.PREPARED and bool(post.approved_code)
            if post.public.send is Send.BY_HAND or not ready:
                if name:
                    raise OwnerError("That post isn't approved, went out already or goes by hand")
                continue
            self._stop_if_paused()
            try:
                self._send_one(post)
            except PausedError:
                raise
            except OwnerError as error:
                self.report(post, error)
            done[post.state] += 1
        return done

    def _send_one(self, post: Post) -> None:
        public = up_to_date(post, self.settings).public
        if not post.approved:
            self._withdraw_approval(post)
            raise OwnerError(
                "Something changed since it was approved. Look at it and approve again"
            )
        check_origin(self.workspace, post)
        refuse(problems(post.public))
        self._stop_if_late(post)
        public = with_destination(public, self.settings, self._accounts(public))
        if public != post.public:
            post.public = public
            self._withdraw_approval(post)
            raise OwnerError("It would go to another account now. Look at it and approve again")
        files = self._files(post)
        if public.through is Route.YOUTUBE:
            self._straight_to_youtube(post, len(files[0][1]))
            return
        for name, content in files:
            if checksum(content) not in post.uploaded:
                seconds = self.settings.most_wait_minutes * 60
                post.uploaded[checksum(content)] = self.publisher.upload(name, content, seconds)
                self.save()
                # That can take minutes, so look at the clock and the switch again.
                self._stop_if_late(post)
                self._stop_if_paused()
        assets = [post.uploaded[checksum(content)] for _, content in files]
        self._stop_if_changed(post)
        post.state, post.attempted, post.problem = State.SENDING, self.workspace.now(), ""
        self.save()
        try:
            post.buffer_id = self.publisher.create(public.destination, public, assets)
            post.state = State.HANDED_OVER
        except UncertainError:
            post.state = State.UNCERTAIN
            raise
        except ServiceError as error:
            refused = isinstance(error, RefusedError)
            if not refused and error.status in (None, TOO_MANY_REQUESTS):
                post.state = State.PREPARED  # it never arrived, so the approval still holds
                raise
            post.state = State.REFUSED
            post.problem = error.reason if isinstance(error, RefusedError) else str(error)
            self._withdraw_approval(post)
            raise
        finally:
            self.save()

    def _accounts(self, public: Public) -> HasChannels:
        return self.workspace.uploader() if public.through is Route.YOUTUBE else self.publisher

    def _straight_to_youtube(self, post: Post, size: int) -> None:
        """The upload is what publishes. Its session is saved before the first byte goes out."""
        uploader = self.workspace.uploader()
        if post.upload is None or post.upload.code != post.code:
            address = uploader.start(post.public, size)
            post.upload = Upload(address=address, size=size, code=post.code)
        self._stop_if_paused()
        self._stop_if_changed(post)
        post.state, post.attempted, post.problem = State.SENDING, self.workspace.now(), ""
        self.save()
        try:
            post.buffer_id = uploader.send(post.upload.address, Path(post.file))
            post.state = State.HANDED_OVER
        except ServiceError as error:
            if error.status not in REFUSALS:
                post.state = State.UNCERTAIN  # the next `send` or `check` asks how much arrived
                raise
            post.state, post.problem, post.upload = State.REFUSED, str(error), None
            self._withdraw_approval(post)
            raise
        finally:
            self.save()

    def _files(self, post: Post) -> list[tuple[str, bytes]]:
        """What goes with the words, in order, after making sure it is what was approved."""
        public = post.public
        if post.file:
            film = Path(post.file).read_bytes()
            if checksum(film) != public.file_checksum:
                raise OwnerError("The video isn't the one that was approved. Render it again first")
            return [(Path(post.file).name, film)]
        return stored(self.workspace, post.files, approved_files(public))

    def _stop_if_paused(self) -> None:
        if is_paused(self.workspace.store):
            raise PausedError("Publishing is paused. `saket publish resume` starts it again")

    def _stop_if_changed(self, post: Post) -> None:
        """Another run on GitHub may have changed, dropped or withdrawn it a moment ago."""
        still_alone(self.workspace)
        now = {p.id: p for p in load_queue(self.workspace.store).posts}.get(post.id)
        if now is None or now.state is not State.PREPARED or now.approved_code != post.code:
            raise OwnerError("It was changed or withdrawn a moment ago, so it wasn't sent")

    def _stop_if_late(self, post: Post) -> None:
        if post.public.when and post.public.when <= self.workspace.now():
            self._withdraw_approval(post)
            raise OwnerError("Its time has passed. Change the time and approve it again")

    def _withdraw_approval(self, post: Post) -> None:
        post.approved_code, post.approved_at = "", None
        self.save()

    def reconcile(self) -> None:
        """Looks for posts whose answer was lost, or that a stopped program left behind."""
        lost = [p for p in self.queue.posts if p.state in (State.SENDING, State.UNCERTAIN)]
        if not lost:
            return
        known = {post.buffer_id for post in self.queue.posts if post.buffer_id}
        for post in lost:
            post.state = State.UNCERTAIN
            if post.public.through is Route.YOUTUBE:
                self._ask_youtube(post)
                continue
            since = post.attempted or post.made
            found = [
                name
                for name in self.publisher.find(post.public.destination, post.public.text, since)
                if name not in known
            ]
            if found:
                post.state, post.buffer_id = State.HANDED_OVER, found[0]
                known.add(found[0])
        self.save()

    def _ask_youtube(self, post: Post) -> None:
        if post.upload is None:
            return
        try:
            video = self.workspace.uploader().finished(post.upload.address, post.upload.size)
        except (ServiceError, MissingError):
            return  # the session is over or nobody answers, so the owner looks in YouTube Studio
        if video:
            post.state, post.buffer_id = State.HANDED_OVER, video
        else:
            post.state = State.PREPARED  # a part is there, so nothing exists. `send` goes on

    def retry(self, name: str) -> Post:
        """For the owner, after looking in Buffer or YouTube. It needs a new approval."""
        self.reconcile()
        post = self.queue.find(name)
        if post.state is not State.UNCERTAIN:
            raise OwnerError("Only an uncertain post can be tried again, and this one isn't")
        post.state, post.upload = State.PREPARED, None
        self._withdraw_approval(post)
        return post

    def check(self) -> Counter[State]:
        """Asks Buffer and YouTube what became of the posts they have."""
        self.reconcile()
        done: Counter[State] = Counter()
        for post in self.queue.posts:
            if post.state is not State.HANDED_OVER:
                continue
            straight = post.public.through is Route.YOUTUBE
            try:
                there = self.workspace.uploader() if straight else self.publisher
            except MissingError:
                show_private(f"{post.id} wasn't looked at. That needs the sign-in to YouTube")
                continue
            seen = there.look(post.buffer_id)
            match seen.state:
                case BufferState.PUBLISHED:
                    post.state, post.url, post.published = (
                        State.PUBLISHED,
                        seen.url,
                        seen.published,
                    )
                case BufferState.FAILED:
                    post.state, post.problem = State.REFUSED, seen.problem
                    post.approved_code, post.approved_at = "", None
                case BufferState.GONE:
                    post.state = State.REMOVED
            done[post.state] += 1
            self.save()
        done[State.UNCERTAIN] = sum(p.state is State.UNCERTAIN for p in self.queue.posts)
        return done


def up_to_date(post: Post, settings: PublishingSettings) -> Post:
    """The post under its channel's settings as they are now, which the approval covers too."""
    channel = settings.channels.get(post.public.channel)
    if channel is None:
        raise OwnerError("Its channel isn't in config/publishing.toml any more")
    post.public = with_channel(post.public, channel)
    return post


def with_destination(public: Public, settings: PublishingSettings, there: HasChannels) -> Public:
    """The same content, with the account it would reach right now."""
    channel = settings.channels[public.channel]
    found = the_channel(there.channels(), channel.service, channel.name)
    return public.model_copy(update={"account": found.name, "destination": found.id})


def approve(workspace: Workspace, settings: PublishingSettings, name: str, code: str) -> Post:
    """Approves exactly what the code stands for."""
    queue = load_queue(workspace.store)
    post = queue.find(name)
    if not is_open(post):
        raise OwnerError("That post went out already")
    if up_to_date(post, settings).public.send is Send.BY_HAND:
        raise OwnerError("That post goes by hand. `saket publish copy` prints it")
    if code != post.code:
        raise OwnerError("That code is for another version of this post. Look at it again")
    check_origin(workspace, post)
    refuse(problems(post.public))
    post.state, post.approved_code, post.approved_at = State.PREPARED, code, workspace.now()
    save_queue(workspace.store, queue)
    return post
