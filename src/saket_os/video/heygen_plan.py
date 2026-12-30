"""HeyGen through the owner's own plan, with the sign-in that Codex already has.

HeyGen lets an agent use a plan through MCP. We need no agent for it: Codex can pass on one
named request without asking a model. HeyGen offers more than a hundred tools there, also some
that publish, delete or cancel, so only the few in `Tool` can be named at all.
"""

import json
import os
import subprocess
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import timedelta
from enum import StrEnum
from pathlib import Path
from typing import Any

from saket_os.errors import NotSentError, OwnerError, UncertainError
from saket_os.http import Http
from saket_os.video.avatar import Look, Progress
from saket_os.video.settings import AvatarSettings

LONGEST_WAIT = 90  # seconds for one request, with the start of Codex


class Tool(StrEnum):
    ACCOUNT = "get_account_info"
    AVATARS = "list_avatar_looks"
    VOICES = "list_voices"
    ORDER = "create_video_from_avatar"
    VIDEO = "get_video"
    FILES = "list_project_files"


type Ask = Callable[[Tool, Mapping[str, Any]], dict[str, Any]]


@dataclass(frozen=True)
class Codex:
    """Passes one request on to HeyGen, through Codex's own program interface."""

    home: Path
    command: tuple[str, ...] = ("codex", "app-server")

    def __call__(self, tool: Tool, given: Mapping[str, Any]) -> dict[str, Any]:
        if not self.home.expanduser().is_dir():
            raise OwnerError(f"{self.home} isn't there. docs/SETUP.md says how to sign in")
        # None of our own credentials go along.
        kept = {name: os.environ[name] for name in ("PATH", "HOME", "TMPDIR") if name in os.environ}
        try:
            process = subprocess.Popen(  # noqa: S603 - a fixed command, without a shell
                self.command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                env=kept | {"CODEX_HOME": str(self.home.expanduser())},
            )
        except OSError:
            raise OwnerError("The codex command isn't installed") from None
        timer = threading.Timer(LONGEST_WAIT, process.kill)
        timer.start()
        try:
            return self._talk(process, tool, given)
        finally:
            timer.cancel()
            process.kill()
            process.wait()

    def _talk(
        self, process: subprocess.Popen[str], tool: Tool, given: Mapping[str, Any]
    ) -> dict[str, Any]:
        inbound, outbound, asked = process.stdin, process.stdout, False
        if inbound is None or outbound is None:
            raise NotSentError("HeyGen", "couldn't be asked through Codex")

        def send(message: dict[str, Any]) -> None:
            inbound.write(json.dumps(message) + "\n")
            inbound.flush()

        try:
            who = {"name": "saket-os", "title": "Saket OS", "version": "1"}
            send({"id": 1, "method": "initialize", "params": {"clientInfo": who}})
            for line in outbound:
                message = json.loads(line)
                number = message.get("id")
                if "method" in message or number not in (1, 2, 3):
                    continue
                if "error" in message:
                    problem = "couldn't be reached through Codex. Is it still signed in?"
                    raise (UncertainError if asked else NotSentError)("HeyGen", problem)
                if number == 1:
                    send({"method": "initialized"})
                    thread = {"sandbox": "read-only", "ephemeral": True}
                    send({"id": 2, "method": "thread/start", "params": thread})
                elif number == 2:
                    params = {
                        "threadId": message["result"]["thread"]["id"],
                        "server": "heygen",
                        "tool": tool.value,
                        "arguments": dict(given),
                    }
                    asked = True  # from here on, a lost answer may hide an order
                    send({"id": 3, "method": "mcpServer/tool/call", "params": params})
                else:
                    return _answer(message["result"])
        except (OSError, ValueError, KeyError, TypeError):
            pass
        raise (UncertainError if asked else NotSentError)("HeyGen", "didn't answer through Codex")


def _answer(result: dict[str, Any]) -> dict[str, Any]:
    if result.get("isError"):
        # It doesn't say whether anything was made, so an order counts as uncertain.
        raise UncertainError("HeyGen", "answered with an error")
    data = result.get("structuredContent")
    if data is None:
        data = json.loads("".join(part.get("text", "") for part in result["content"]))
    if not isinstance(data, dict):
        raise TypeError
    return data


@dataclass(frozen=True)
class HeyGenPlan:
    ask: Ask
    http: Http = field(default_factory=lambda: Http("HeyGen"))
    # It has no key that makes repeating an order safe. `find` looks for the order instead.
    repeat_within: timedelta | None = None

    def credits_left(self) -> int | None:
        plan = (self.ask(Tool.ACCOUNT, {}).get("credits") or {}).get("plan_credits") or {}
        left = plan.get("remaining")
        return left if isinstance(left, int) else None

    def balance(self) -> str:
        left = self.credits_left()
        return "an unknown number of credits" if left is None else f"{left} credits of the plan"

    def order(self, script: str, settings: AvatarSettings, key: str) -> str:
        answer = self.ask(
            Tool.ORDER,
            {
                "avatarId": settings.avatar_id,
                "voiceId": settings.voice_id,
                "script": script,
                "title": key,
                "aspectRatio": "9:16",
                "fit": "cover",
                "resolution": "1080p",
            },
        )
        video = answer.get("videoId") or answer.get("video_id")
        if not isinstance(video, str) or not video:
            raise UncertainError("HeyGen", "took the order but gave no video ID")
        return video

    def find(self, key: str) -> str | None:
        files = self.ask(Tool.FILES, {"scope": "all", "fileType": "video", "query": key})
        for item in files.get("items") or []:
            video = (item.get("source") or {}).get("output_id")
            if item.get("name") == key and isinstance(video, str):
                return video
        return None

    def look(self, video: str) -> Look:
        answer = self.ask(Tool.VIDEO, {"videoId": video})
        match answer.get("status"):
            case "completed" if answer.get("video_url"):
                return Look(Progress.READY, str(answer["video_url"]))
            case "failed":
                return Look(Progress.FAILED)
        return Look(Progress.WAITING)

    def fetch(self, url: str, to: Path) -> None:
        self.http.download(url, to)

    def choices(self) -> list[str]:
        looks = self.ask(Tool.AVATARS, {"ownership": "private", "limit": 50}).get("items") or []
        voices = self.ask(Tool.VOICES, {"type": "private", "limit": 50}).get("items") or []
        return [
            *(
                f"avatar {look.get('id')}: {look.get('name')} "
                f"({look.get('avatar_type')}, {look.get('preferred_orientation')})"
                for look in looks
            ),
            *(f"voice {voice.get('voice_id')}: {voice.get('name')}" for voice in voices),
        ]
