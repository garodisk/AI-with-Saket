"""Buffer's GraphQL API: channels, uploads, posts and their results."""

import base64
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any, Protocol

from saket_os.errors import ServiceError, UncertainError
from saket_os.http import Http, bearer
from saket_os.publishing.posts import Public
from saket_os.publishing.settings import Send, Service

API = "https://api.buffer.com"
UPLOADS = "https://uploads.buffer.com/uploads"
MOST_BYTES = 100_000_000  # in one request
SCIENCE_AND_TECHNOLOGY = "28"
# Refused while reading the request, so before anything was done. Not in Buffer's own list.
NOT_UNDERSTOOD = {"BAD_USER_INPUT", "GRAPHQL_VALIDATION_FAILED", "GRAPHQL_PARSE_FAILED"}
# The other members of PostActionPayload don't say whether the post was made.
CLEAR_REFUSALS = {"InvalidInputError", "LimitReachedError", "UnauthorizedError", "NotFoundError"}
EVERY_STATUS = ["draft", "needs_approval", "scheduled", "sending", "sent", "error"]
CLOCK_DIFFERENCE = timedelta(minutes=2)


class RefusedError(ServiceError):
    """Buffer understood the request and said no. Nothing was made."""

    def __init__(self, reason: str) -> None:
        super().__init__("Buffer", "refused the request")
        self.reason = reason  # private: Buffer's own words


@dataclass(frozen=True)
class Channel:
    id: str
    service: str
    name: str
    working: bool


class BufferState(StrEnum):
    WAITING = "waiting"  # a draft, or scheduled
    PUBLISHED = "published"
    FAILED = "failed"
    GONE = "gone"


@dataclass(frozen=True)
class Seen:
    state: BufferState
    url: str = ""
    published: datetime | None = None
    problem: str = ""


@dataclass(frozen=True)
class Result:
    """One published post's numbers, as they are right now."""

    id: str
    url: str
    text: str
    channel: str
    published: datetime
    numbers: Mapping[str, float]
    updated: datetime | None
    unclear: tuple[str, ...] = ()  # Buffer sends 0 for these, which also means "not reported"


class Publisher(Protocol):
    def channels(self) -> list[Channel]: ...
    def upload(self, name: str, film: bytes, most_wait_seconds: float) -> str: ...
    def create(self, channel: str, public: Public, assets: Sequence[str]) -> str: ...
    def find(self, channel: str, text: str, since: datetime) -> list[str]: ...
    def look(self, post: str) -> Seen: ...
    def results(self, since: datetime) -> list[Result]: ...


def same_text(one: str, other: str) -> bool:
    return " ".join(one.split()) == " ".join(other.split())


def _moment(text: str | None) -> datetime | None:
    return datetime.fromisoformat(text) if text else None


@dataclass
class Buffer:
    key: str = field(repr=False)
    http: Http = field(default_factory=lambda: Http("Buffer"))
    sleep: Callable[[float], None] = time.sleep
    _organization: str = ""

    def _ask(self, query: str, changes: bool = False, **variables: Any) -> dict[str, Any]:
        body = self.http.json(
            "POST",
            API,
            headers=bearer(self.key),
            json={"query": query, "variables": variables},
            repeatable=not changes,
        )
        if errors := body.get("errors"):
            code = str((errors[0].get("extensions") or {}).get("code", ""))
            if code == "NOT_FOUND":
                raise ServiceError("Buffer", "has no such thing", 404)
            if code in ("UNAUTHORIZED", "FORBIDDEN"):
                raise ServiceError("Buffer", "doesn't accept the key for this", 401)
            if code in NOT_UNDERSTOOD:
                raise RefusedError(str(errors[0].get("message", "")))
            if code == "RATE_LIMIT_EXCEEDED":
                raise ServiceError("Buffer", "wants us to slow down", 429)
            if changes:
                raise UncertainError("Buffer", "failed, so the request may have gone through")
            raise ServiceError("Buffer", "couldn't answer")
        data = body.get("data")
        if not isinstance(data, dict) and changes:
            raise UncertainError("Buffer", "sent an answer of the wrong shape")
        if not isinstance(data, dict):
            raise ServiceError("Buffer", "sent an answer of the wrong shape")
        return data

    @property
    def organization(self) -> str:
        if not self._organization:
            data = self._ask("query { account { organizations { id } } }")
            found = data["account"]["organizations"]
            if not found:
                raise ServiceError("Buffer", "has no organization for this key")
            self._organization = str(found[0]["id"])
        return self._organization

    def channels(self) -> list[Channel]:
        data = self._ask(
            """query ($input: ChannelsInput!) { channels(input: $input) {
                id name displayName service isLocked isDisconnected } }""",
            input={"organizationId": self.organization},
        )
        return [
            Channel(
                id=item["id"],
                service=item["service"],
                name=item.get("displayName") or item["name"],
                working=not item["isLocked"] and not item["isDisconnected"],
            )
            for item in data["channels"]
        ]

    def upload(self, name: str, film: bytes, most_wait_seconds: float) -> str:
        """Sends a file and waits until Buffer can use it. A second copy would do no harm."""
        if len(film) > MOST_BYTES:
            raise ServiceError("Buffer", "takes at most 100 MB in one piece, and this is larger")
        about = {"filename": name, "organizationId": self.organization}
        encoded = [f"{k} {base64.b64encode(v.encode()).decode()}" for k, v in about.items()]
        asset = self.http.json(
            "POST",
            UPLOADS,
            headers={
                **bearer(self.key),
                "Tus-Resumable": "1.0.0",
                "Content-Type": "application/offset+octet-stream",
                "Upload-Length": str(len(film)),
                "Upload-Metadata": ",".join(encoded),
            },
            content=film,
            timeout=600,
        )
        waited, wait = 0.0, 5.0
        while asset.get("status") == "processing" and waited < most_wait_seconds:
            self.sleep(wait)
            waited, wait = waited + wait, min(wait * 2, 60)
            data = self._ask(
                "query ($input: AssetsInput!) { assets(input: $input) { id status } }",
                input={"organizationId": self.organization, "ids": [asset["id"]]},
            )
            asset = data["assets"][0]
        if asset.get("status") != "ready":
            raise ServiceError("Buffer", "couldn't process the file, or needs longer")
        return str(asset["id"])

    def create(self, channel: str, public: Public, assets: Sequence[str]) -> str:
        """Not repeatable: Buffer would make a second post."""
        data = self._ask(
            """mutation ($input: CreatePostInput!) { createPost(input: $input) {
                ... on PostActionSuccess { post { id status } }
                ... on MutationError { __typename message } } }""",
            changes=True,
            input=post_input(channel, public, assets),
        )
        answer = data.get("createPost") or {}
        if answer.get("__typename") in CLEAR_REFUSALS:
            raise RefusedError(str(answer.get("message", "")))
        if "message" in answer:
            raise UncertainError("Buffer", "reported a problem of its own, so the post may exist")
        post = (answer.get("post") or {}).get("id")
        if not post:
            raise UncertainError("Buffer", "gave no post ID, so the post may exist")
        return str(post)

    def _posts(self, fields: str, **filters: Any) -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = []
        after = None
        while True:
            data = self._ask(
                f"""query ($input: PostsInput!, $after: String) {{
                    posts(first: 50, after: $after, input: $input) {{
                        edges {{ node {{ {fields} }} }}
                        pageInfo {{ hasNextPage endCursor }} }} }}""",
                input={"organizationId": self.organization, "filter": filters},
                after=after,
            )
            page = data["posts"]
            found += [edge["node"] for edge in page["edges"]]
            if not page["pageInfo"]["hasNextPage"]:
                return found
            after = page["pageInfo"]["endCursor"]

    def find(self, channel: str, text: str, since: datetime) -> list[str]:
        """Posts with this text that were made since then, whatever became of them."""
        posts = self._posts("id text createdAt", channelIds=[channel], status=EVERY_STATUS)
        return [
            post["id"]
            for post in posts
            if same_text(post["text"], text)
            and datetime.fromisoformat(post["createdAt"]) >= since - CLOCK_DIFFERENCE
        ]

    def look(self, post: str) -> Seen:
        try:
            data = self._ask(
                """query ($input: PostInput!) { post(input: $input) {
                    id status sentAt externalLink error { message } } }""",
                input={"id": post},
            )
        except ServiceError as error:
            if error.status != 404:
                raise
            return Seen(BufferState.GONE)
        found = data.get("post")
        if not found:
            return Seen(BufferState.GONE)
        if found["status"] == "sent":
            return Seen(
                BufferState.PUBLISHED, found.get("externalLink") or "", _moment(found.get("sentAt"))
            )
        if found["status"] == "error":
            problem = str((found.get("error") or {}).get("message", ""))
            return Seen(BufferState.FAILED, problem=problem)
        return Seen(BufferState.WAITING)

    def results(self, since: datetime) -> list[Result]:
        posts = self._posts(
            "id text channelId sentAt externalLink metrics { type value } metricsUpdatedAt",
            status=["sent"],
            startDate=since.isoformat(),
        )
        numbers = {
            post["id"]: {
                metric["type"]: float(metric["value"])
                for metric in post.get("metrics") or []
                if metric.get("value") is not None
            }
            for post in posts
        }
        return [
            Result(
                id=post["id"],
                url=post.get("externalLink") or "",
                text=post["text"],
                channel=post["channelId"],
                published=datetime.fromisoformat(post["sentAt"]),
                numbers={name: value for name, value in numbers[post["id"]].items() if value},
                updated=_moment(post.get("metricsUpdatedAt")),
                unclear=tuple(n for n, value in numbers[post["id"]].items() if not value),
            )
            for post in posts
            if post.get("sentAt")
        ]


def _assets(public: Public, ids: Sequence[str]) -> list[dict[str, Any]]:
    if public.pictures:
        return [
            {"image": {"id": name, "metadata": {"altText": picture.alt_text}}}
            for name, picture in zip(ids, public.pictures, strict=True)
        ]
    if public.document_title:
        return [{"document": {"id": name, "title": public.document_title}} for name in ids]
    return [{"video": {"id": name}} for name in ids]


def post_input(channel: str, public: Public, assets: Sequence[str]) -> dict[str, Any]:
    if public.when:
        timing: dict[str, Any] = {"mode": "customScheduled", "dueAt": public.when.isoformat()}
    else:
        timing = {"mode": "addToQueue"}
    metadata = _metadata(public)
    return {
        "channelId": channel,
        "text": public.text,
        "schedulingType": "automatic",
        "saveToDraft": public.send is Send.DRAFT,
        "needsApproval": False,
        "assets": _assets(public, assets),
        **timing,
        **({"metadata": metadata} if metadata else {}),
    }


def _metadata(public: Public) -> dict[str, Any]:
    ai = {"isAiGenerated": True} if public.made_with_ai else {}
    match public.service:
        case Service.INSTAGRAM:
            kind = "post" if public.pictures else "reel"
            return {"instagram": {"type": kind, "shouldShareToFeed": True, **ai}}
        case Service.YOUTUBE:
            about = {
                "title": public.title,
                "categoryId": SCIENCE_AND_TECHNOLOGY,
                "type": "short",
                "privacy": public.visibility.value,
                "madeForKids": False,
            }
            return {"youtube": about | ai}
        case Service.X if ai:
            return {"twitter": ai}
    return {}


def the_channel(channels: Sequence[Channel], service: Service, name: str) -> Channel:
    """The one channel the settings mean. Guessing between two could post to the wrong one."""
    fitting = [c for c in channels if c.service == service and name in ("", c.name)]
    if not fitting:
        raise ServiceError("Buffer", f"has no {service.value} channel with that name")
    if len(fitting) > 1:
        raise ServiceError(
            "Buffer", f"has several {service.value} channels. Set name in config/publishing.toml"
        )
    if not fitting[0].working:
        raise ServiceError("Buffer", f"says the {service.value} channel must be connected again")
    return fitting[0]
