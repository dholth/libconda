from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, ClassVar
from urllib.parse import urlparse

from .constants import DEFAULT_CHANNELS, KNOWN_SUBDIRS, UNKNOWN_CHANNEL

if TYPE_CHECKING:
    from collections.abc import Iterable


def _join_url(*parts: str | None) -> str:
    cleaned = [p.strip("/") for p in parts if p]
    return "/".join(cleaned)


def _split_platform(path: str) -> tuple[str, str | None]:
    stripped = path.strip("/")
    if not stripped:
        return "", None
    head, _, tail = stripped.rpartition("/")
    if tail in KNOWN_SUBDIRS:
        return head, tail
    return stripped, None


def _default_channel_for(name: str) -> tuple[str, str]:
    if name.startswith("pkgs/main"):
        return "https", "repo.anaconda.com"
    if name.startswith("pkgs/r"):
        return "https", "repo.anaconda.com"
    return "https", "conda.anaconda.org"


@dataclass
class Channel:
    scheme: str | None = None
    auth: str | None = None
    location: str | None = None
    token: str | None = None
    name: str = ""
    platform: str | None = None
    package_filename: str | None = None

    _cache: ClassVar[dict[str | None, "Channel"]] = {}
    channel_alias: ClassVar[str] = "https://conda.anaconda.org"
    default_channels: ClassVar[tuple[str, ...]] = DEFAULT_CHANNELS

    @classmethod
    def cached(cls, value: str | None) -> "Channel":
        if isinstance(value, Channel):
            return value
        cached = cls._cache.get(value)
        if cached is not None:
            return cached
        parsed = cls.from_value(value)
        cls._cache[value] = parsed
        return parsed

    @classmethod
    def from_value(cls, value: str | None) -> "Channel":
        if value in (None, "<unknown>", "None:///<unknown>", "None"):
            return cls(name=UNKNOWN_CHANNEL)
        if "://" in value:
            return cls.from_url(value)

        stripped, platform = _split_platform(value)
        if stripped == "defaults":
            return MultiChannel(
                "defaults",
                tuple(Channel.from_value(url) for url in cls.default_channels),
                platform,
            )

        scheme, location = _default_channel_for(stripped)
        return cls(scheme=scheme, location=location, name=stripped, platform=platform)

    @classmethod
    def from_url(cls, value: str) -> "Channel":
        parsed = urlparse(value)
        scheme = parsed.scheme or "https"
        location = parsed.netloc
        path = parsed.path.strip("/")

        parts = path.split("/") if path else []
        package_filename = None
        if parts and (parts[-1].endswith(".tar.bz2") or parts[-1].endswith(".conda")):
            package_filename = parts.pop()
        platform = parts[-1] if parts and parts[-1] in KNOWN_SUBDIRS else None
        if platform:
            parts.pop()

        name = "/".join(parts)
        if scheme == "file":
            # for file:///x/y/z, hostname is empty and path carries full path
            if location:
                location = f"/{location}"
            if name and "/" in name:
                *loc_parts, name = name.split("/")
                location = "/" + "/".join(loc_parts)

        return cls(
            scheme=scheme,
            location=location,
            name=name,
            platform=platform,
            package_filename=package_filename,
        )

    @classmethod
    def reset_cache(cls):
        cls._cache = {}

    @property
    def subdir(self) -> str | None:
        return self.platform

    @property
    def canonical_name(self) -> str:
        if self.name == UNKNOWN_CHANNEL:
            return UNKNOWN_CHANNEL
        if self.name.startswith("pkgs/main") or self.name.startswith("pkgs/r"):
            return "defaults"
        if self.location == "repo.anaconda.com" and self.name in {
            "pkgs/main",
            "pkgs/r",
        }:
            return "defaults"
        return self.name or f"{self.scheme}://{self.location}"

    @property
    def base_url(self) -> str | None:
        if self.canonical_name == UNKNOWN_CHANNEL:
            return None
        return f"{self.scheme}://{_join_url(self.location, self.name)}"

    def urls(
        self, with_credentials: bool = False, subdirs: Iterable[str] | None = None
    ) -> list[str]:
        if self.canonical_name == UNKNOWN_CHANNEL:
            return Channel.from_value("defaults").urls(
                with_credentials=with_credentials, subdirs=subdirs
            )

        if subdirs is not None:
            wanted = list(subdirs)
        elif self.platform:
            wanted = [self.platform] + ([] if self.platform == "noarch" else ["noarch"])
        else:
            wanted = ["linux-64", "noarch"]

        base = _join_url(self.location, self.name)
        prefix = self.scheme or "https"
        return [f"{prefix}://{_join_url(base, subdir)}" for subdir in wanted]

    def url(self, with_credentials: bool = False) -> str | None:
        if self.canonical_name == UNKNOWN_CHANNEL:
            return None
        subdir = self.platform or "linux-64"
        pieces = [self.location, self.name, subdir]
        if self.package_filename:
            pieces.append(self.package_filename)
        return f"{self.scheme}://{_join_url(*pieces)}"

    @property
    def channel_name(self) -> str:
        return self.name

    @property
    def channel_location(self) -> str | None:
        return self.location

    @property
    def channels(self) -> tuple["Channel", ...]:
        return (self,)

    def dump(self) -> dict[str, str | None]:
        return {
            "scheme": self.scheme,
            "auth": self.auth,
            "location": self.location,
            "token": self.token,
            "name": self.name,
            "platform": self.platform,
            "package_filename": self.package_filename,
        }

    def __str__(self) -> str:
        base = self.base_url or self.name
        if self.subdir:
            return _join_url(base, self.subdir)
        return base

    def __repr__(self) -> str:
        path = _join_url(self.name, self.subdir)
        return f'Channel("{path}")'


class MultiChannel(Channel):
    def __init__(
        self, name: str, channels: tuple[Channel, ...], platform: str | None = None
    ):
        super().__init__(name=name, platform=platform)
        self._channels = channels

    @property
    def channels(self) -> tuple[Channel, ...]:
        if self.platform:
            return tuple(
                Channel(**{**channel.dump(), "platform": self.platform})
                for channel in self._channels
            )
        return self._channels

    @property
    def base_url(self) -> None:
        return None

    def urls(
        self, with_credentials: bool = False, subdirs: Iterable[str] | None = None
    ) -> list[str]:
        return [
            url
            for channel in self.channels
            for url in channel.urls(with_credentials=with_credentials, subdirs=subdirs)
        ]

    def url(self, with_credentials: bool = False) -> None:
        return None
