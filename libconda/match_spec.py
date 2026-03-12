from __future__ import annotations

import re
import warnings
from collections.abc import Iterable, Mapping
from os.path import basename
from typing import TYPE_CHECKING
from urllib.parse import quote, unquote, urlparse

from .channel import Channel
from .constants import (
    CONDA_PACKAGE_EXTENSION_V1,
    CONDA_PACKAGE_EXTENSION_V2,
    KNOWN_SUBDIRS,
)
from .exceptions import InvalidMatchSpec, InvalidSpec
from .version import BuildNumberMatch, VersionSpec

if TYPE_CHECKING:
    from typing import Any


def _isiterable(value: object) -> bool:
    return isinstance(value, Iterable) and not isinstance(value, (str, bytes))


class FrozenDict(dict):
    def _readonly(self, *args, **kwargs):
        raise TypeError("FrozenDict is immutable")

    __setitem__ = __delitem__ = clear = pop = popitem = setdefault = update = _readonly

    def __hash__(self) -> int:
        return hash(tuple(sorted(self.items())))


class MatchInterface:
    def __init__(self, value):
        self._raw_value = value

    def match(self, other):
        raise NotImplementedError()

    @property
    def raw_value(self):
        return self._raw_value

    @property
    def exact_value(self):
        raise NotImplementedError()

    def merge(self, other):
        if self.raw_value != other.raw_value:
            raise ValueError(
                f"Incompatible component merge:\n  - {self.raw_value!r}\n  - {other.raw_value!r}"
            )
        return self.raw_value

    def union(self, other):
        return "|".join({self.raw_value, other.raw_value})


class _StrMatchMixin:
    def __str__(self):
        return self._raw_value

    def __repr__(self):
        return f"{self.__class__.__name__}('{self._raw_value}')"

    def __eq__(self, other):
        return isinstance(other, self.__class__) and self._raw_value == other._raw_value

    def __hash__(self):
        return hash(self._raw_value)

    @property
    def exact_value(self):
        return self._raw_value


class ExactStrMatch(_StrMatchMixin, MatchInterface):
    def match(self, other):
        try:
            other_val = other._raw_value
        except AttributeError:
            other_val = str(other)
        return self._raw_value == other_val


class GlobStrMatch(_StrMatchMixin, MatchInterface):
    def __init__(self, value):
        super().__init__(value)
        self._re_match = None
        if value.startswith("^") and value.endswith("$"):
            self._re_match = re.compile(value).match
        elif "*" in value:
            value = re.escape(value).replace("\\*", r".*")
            self._re_match = re.compile(rf"^(?:{value})$").match

    def match(self, other):
        try:
            other_val = other._raw_value
        except AttributeError:
            other_val = str(other)
        if self._re_match:
            return bool(self._re_match(other_val))
        return self._raw_value == other_val

    @property
    def exact_value(self):
        return self._raw_value if self._re_match is None else None

    @property
    def matches_all(self):
        return self._raw_value == "*"


class GlobLowerStrMatch(GlobStrMatch):
    def __init__(self, value):
        super().__init__(value.lower())


class FeatureMatch(MatchInterface):
    def __init__(self, value):
        super().__init__(self._convert(value))

    def _convert(self, value):
        if not value:
            return frozenset()
        if isinstance(value, str):
            return frozenset(
                v for v in (x.strip() for x in value.replace(" ", ",").split(",")) if v
            )
        return frozenset(v for v in (x.strip() for x in value) if v)

    def match(self, other):
        return self._raw_value == self._convert(other)

    def __str__(self):
        return " ".join(sorted(self._raw_value))

    @property
    def exact_value(self):
        return self._raw_value


class ChannelMatch(GlobStrMatch):
    def __init__(self, value):
        self._re_match = None
        if isinstance(value, str) and value.startswith("^") and value.endswith("$"):
            self._re_match = re.compile(value).match
            super(GlobStrMatch, self).__init__(value)
            return
        if isinstance(value, str) and "*" in value:
            self._re_match = re.compile(rf"^(?:{value.replace('*', '.*')})$").match
            super(GlobStrMatch, self).__init__(value)
            return
        super(GlobStrMatch, self).__init__(Channel.cached(value))

    def match(self, other):
        try:
            other_val = Channel.cached(other._raw_value)
        except AttributeError:
            other_val = Channel.cached(other)
        if self._re_match:
            return bool(self._re_match(other_val.canonical_name))
        return self._raw_value.name in (other_val.name, other_val.canonical_name)

    def __str__(self):
        try:
            return str(self._raw_value.name)
        except AttributeError:
            return str(self._raw_value)


_implementors = {
    "channel": ChannelMatch,
    "name": GlobLowerStrMatch,
    "version": VersionSpec,
    "build": GlobStrMatch,
    "build_number": BuildNumberMatch,
    "track_features": FeatureMatch,
    "features": FeatureMatch,
}


def _path_to_url(path: str) -> str:
    return "file://" + quote(path)


def _url_to_path(url: str) -> str:
    return unquote(urlparse(url).path)


def _strip_pkg_extension(filename: str) -> tuple[str, str | None]:
    for ext in (CONDA_PACKAGE_EXTENSION_V2, CONDA_PACKAGE_EXTENSION_V1):
        if filename.endswith(ext):
            return filename[: -len(ext)], ext
    return filename, None


def _parse_version_plus_build(v_plus_b):
    parts = re.search(
        r"((?:.+?)[^><!,|]?)(?:(?<![=!|,<>~])(?:[ =])([^-=,|<>~]+?))?$", v_plus_b
    )
    if parts:
        version, build = parts.groups()
        build = build and build.strip()
    else:
        version, build = v_plus_b, None
    return version and version.replace(" ", ""), build


def _parse_legacy_dist(dist_str):
    dist_str, _ = _strip_pkg_extension(dist_str)
    name, version, build = dist_str.rsplit("-", 2)
    return name, version, build


def _parse_channel(channel_val):
    if not channel_val:
        return None, None
    chn = Channel.cached(channel_val)
    channel_name = chn.name or chn.base_url
    return channel_name, chn.subdir


def _sanitize_version_str(version: str, build: str | None) -> str:
    if version in ("==", "="):
        return version
    if not version.startswith("="):
        return version
    version_without_equals = version.lstrip("=")
    if version.startswith("==") and build is None:
        return version_without_equals
    if not any(char in version_without_equals for char in "=,|"):
        if build is None and not version_without_equals.endswith("*"):
            return version_without_equals + "*"
        return version_without_equals
    return version


_PARSE_CACHE = {}


def _parse_spec_str(spec_str: str):
    cached_result = _PARSE_CACHE.get(spec_str)
    if cached_result:
        return cached_result

    original_spec_str = spec_str
    if spec_str.endswith("@"):
        return {"name": "*", "track_features": (spec_str[:-1],)}

    if "#" in spec_str:
        ndx = spec_str.index("#")
        spec_str, _ = spec_str[:ndx], spec_str[ndx:]
        spec_str = spec_str.strip()

    spec_str = spec_str.split(" if ", 1)[0]

    if spec_str.endswith((CONDA_PACKAGE_EXTENSION_V1, CONDA_PACKAGE_EXTENSION_V2)):
        if "://" not in spec_str:
            spec_str = _path_to_url(spec_str)
        channel = Channel.cached(spec_str)
        if channel.subdir:
            name, version, build = _parse_legacy_dist(channel.package_filename)
            return {
                "channel": channel.canonical_name,
                "subdir": channel.subdir,
                "name": name,
                "version": version,
                "build": build,
                "fn": channel.package_filename,
                "url": spec_str,
            }
        path_or_url = (
            _url_to_path(spec_str) if spec_str.startswith("file://") else spec_str
        )
        return {"name": "*", "fn": basename(path_or_url), "url": spec_str}

    brackets = {}
    m3 = re.match(r".*(?:(\[.*\]))", spec_str)
    if m3:
        brackets_str = m3.groups()[0]
        spec_str = spec_str.replace(brackets_str, "")
        brackets_str = brackets_str[1:-1]
        m3b = re.finditer(
            r'([a-zA-Z0-9_-]+?)=(["\']?)([^\'\"]*?)(\2)(?:[, ]|$)', brackets_str
        )
        for match in m3b:
            key, _, value, _ = match.groups()
            if not key or not value:
                raise InvalidMatchSpec(
                    original_spec_str, "key-value mismatch in brackets"
                )
            if key == "version" and value:
                value = _sanitize_version_str(value, None)
            brackets[key] = value

    m5 = spec_str.rsplit(":", 2)
    if len(m5) == 3:
        channel_str, _namespace, spec_str = m5
    elif len(m5) == 2:
        _namespace, spec_str = m5
        channel_str = None
    else:
        spec_str = m5[0]
        channel_str = None
    channel, subdir = _parse_channel(channel_str)
    if "channel" in brackets:
        b_channel, b_subdir = _parse_channel(brackets.pop("channel"))
        if b_channel:
            channel = b_channel
        if b_subdir:
            subdir = b_subdir
    if "subdir" in brackets:
        subdir = brackets.pop("subdir")

    mname = re.match(r"([^ =<>!~]+)?([><!=~ ].+)?", spec_str)
    if not mname:
        raise InvalidMatchSpec(original_spec_str, "no package name found")
    name, spec_str = mname.groups()
    if name is None:
        raise InvalidMatchSpec(
            original_spec_str, f"no package name found in '{spec_str}'"
        )

    spec_str = spec_str and spec_str.strip()
    if spec_str:
        version, build = _parse_version_plus_build(spec_str)
        version = _sanitize_version_str(version, build)
    else:
        version, build = None, None

    components = {"name": name or "*"}
    if channel is not None:
        components["channel"] = channel
    if subdir is not None:
        components["subdir"] = subdir
    if version is not None:
        components["version"] = version
    if build is not None:
        components["build"] = build

    if "name" in components and "name" in brackets:
        warnings.warn("name inside brackets ignored", UserWarning)
        del brackets["name"]
    components.update(brackets)
    components["_original_spec_str"] = original_spec_str
    _PARSE_CACHE[original_spec_str] = components
    return components


class MatchSpec:
    FIELD_NAMES = (
        "channel",
        "subdir",
        "name",
        "version",
        "build",
        "build_number",
        "track_features",
        "features",
        "url",
        "md5",
        "sha256",
        "fn",
    )
    FIELD_NAMES_SET = frozenset(FIELD_NAMES)
    _MATCHER_CACHE: dict[tuple[str, object], object] = {}

    def __init__(
        self, spec_arg=None, optional: bool = False, target: str | None = None, **kwargs
    ):
        self._optional = optional
        self._target = target

        if spec_arg is None:
            self._original_spec_str = kwargs.pop("_original_spec_str", None)
            self._match_components = self._build_components(**kwargs)
            return

        try:
            if isinstance(spec_arg, MatchSpec):
                parsed = dict(spec_arg._match_components)
                parsed.setdefault("optional", spec_arg.optional)
                parsed.setdefault("target", spec_arg.target)
                parsed["_original_spec_str"] = spec_arg.original_spec_str
                parsed.update(**kwargs)
                self.__init__(None, **parsed)
                return
            if isinstance(spec_arg, str):
                parsed = _parse_spec_str(spec_arg)
                if kwargs:
                    parsed = dict(parsed, **kwargs)
                    if set(kwargs) - {"optional", "target"}:
                        parsed.pop("_original_spec_str", None)
                self.__init__(None, **parsed)
                return
            if isinstance(spec_arg, Mapping):
                self.__init__(None, **dict(spec_arg, **kwargs))
                return
            if hasattr(spec_arg, "to_match_spec"):
                spec = spec_arg.to_match_spec()
                if kwargs:
                    self.__init__(spec, **kwargs)
                else:
                    self.__init__(spec)
                return
            raise InvalidSpec(f"Invalid MatchSpec: spec_arg={spec_arg} kwargs={kwargs}")
        except InvalidSpec as exc:
            raise InvalidMatchSpec(str(spec_arg), details=exc) from exc

    @classmethod
    def from_dist_str(cls, dist_str: str):
        parts = {}
        if dist_str.endswith(CONDA_PACKAGE_EXTENSION_V2):
            dist_str = dist_str[: -len(CONDA_PACKAGE_EXTENSION_V2)]
        elif dist_str.endswith(CONDA_PACKAGE_EXTENSION_V1):
            dist_str = dist_str[: -len(CONDA_PACKAGE_EXTENSION_V1)]

        if "::" in dist_str:
            channel_subdir_str, dist_str = dist_str.split("::", 1)
            if "/" in channel_subdir_str:
                channel_str, subdir = channel_subdir_str.rsplit("/", 1)
                if subdir not in KNOWN_SUBDIRS:
                    channel_str = channel_subdir_str
                    subdir = None
                parts["channel"] = channel_str
                if subdir:
                    parts["subdir"] = subdir
            else:
                parts["channel"] = channel_subdir_str

        name, version, build = dist_str.rsplit("-", 2)
        parts.update({"name": name, "version": version, "build": build})
        return cls(**parts)

    @property
    def optional(self):
        return self._optional

    @property
    def target(self):
        return self._target

    @property
    def original_spec_str(self):
        return self._original_spec_str

    def get_exact_value(self, field_name):
        v = self._match_components.get(field_name)
        return v and v.exact_value

    def get_raw_value(self, field_name):
        v = self._match_components.get(field_name)
        return v and v.raw_value

    def get(self, field_name, default=None):
        v = self.get_raw_value(field_name)
        return default if v is None else v

    @property
    def name(self):
        return self.get_exact_value("name") or "*"

    def match(self, rec):
        for field_name, value in self._match_components.items():
            field_val = (
                rec.get(field_name)
                if isinstance(rec, dict)
                else getattr(rec, field_name)
            )
            try:
                if not value.match(field_val):
                    return False
            except AttributeError:
                if value != field_val:
                    return False
        return True

    def _build_components(self, **kwargs):
        not_fields = (
            set(kwargs)
            - MatchSpec.FIELD_NAMES_SET
            - {"optional", "target", "_original_spec_str"}
        )
        if not_fields:
            raise InvalidMatchSpec(
                self._original_spec_str, f"Cannot match on field(s): {not_fields}"
            )
        return FrozenDict(
            self._make_component(key, value)
            for key, value in kwargs.items()
            if key in self.FIELD_NAMES_SET
        )

    @staticmethod
    def _make_component(field_name, value):
        if hasattr(value, "match"):
            return field_name, value

        cache_key = (field_name, value)
        cached_matcher = MatchSpec._MATCHER_CACHE.get(cache_key)
        if cached_matcher:
            return field_name, cached_matcher
        if field_name in _implementors:
            matcher = _implementors[field_name](value)
        else:
            matcher = ExactStrMatch(str(value))
        MatchSpec._MATCHER_CACHE[cache_key] = matcher
        return field_name, matcher

    def __contains__(self, field):
        return field in self._match_components

    def __eq__(self, other):
        if not isinstance(other, MatchSpec):
            return False
        return (self._match_components, self.optional, self.target) == (
            other._match_components,
            other.optional,
            other.target,
        )

    def __hash__(self):
        return hash((self._match_components, self.optional, self.target))

    def __str__(self):
        builder = []
        brackets = []
        channel_matcher = self._match_components.get("channel")
        if channel_matcher and channel_matcher.exact_value:
            builder.append(str(channel_matcher))
        elif channel_matcher and not channel_matcher.matches_all:
            brackets.append(f"channel={str(channel_matcher)}")

        subdir_matcher = self._match_components.get("subdir")
        if subdir_matcher:
            if channel_matcher and channel_matcher.exact_value:
                builder.append(f"/{subdir_matcher}")
            else:
                brackets.append(f"subdir={subdir_matcher}")

        builder.append(
            ("::%s" if builder else "%s") % self._match_components.get("name", "*")
        )

        version = self._match_components.get("version")
        build = self._match_components.get("build")
        version_exact = False
        if version:
            version = str(version)
            if any(s in version for s in "><$^|,"):
                brackets.append(f"version='{version}'")
            elif version[:2] in ("!=", "~="):
                if build:
                    brackets.append(f"version='{version}'")
                else:
                    builder.append(version)
            elif version[-2:] == ".*":
                builder.append("=" + version[:-2])
            elif version == "*":
                pass
            elif version[-1] == "*":
                builder.append("=" + version[:-1])
            elif version.startswith("=="):
                builder.append(version)
                version_exact = True
            else:
                builder.append("==" + version)
                version_exact = True

        if build:
            build = str(build)
            if any(s in build for s in "><$^|,"):
                brackets.append(f"build='{build}'")
            elif "*" in build:
                brackets.append(f"build={build}")
            elif version_exact:
                builder.append("=" + build)
            else:
                brackets.append(f"build={build}")

        skip = {"channel", "subdir", "name", "version", "build"}
        for key in self.FIELD_NAMES:
            if key not in skip and key in self._match_components:
                value = str(self._match_components[key])
                if any(s in value for s in ", ="):
                    brackets.append(f"{key}='{value}'")
                else:
                    brackets.append(f"{key}={value}")
        if brackets:
            builder.append(f"[{','.join(brackets)}]")
        return "".join(builder)

    def conda_build_form(self):
        builder = []
        name = self.get_exact_value("name")
        if not name:
            raise ValueError(".conda_build_form() requires a non-empty spec name.")
        builder.append(name)
        build = self.get_raw_value("build")
        version = self.get_raw_value("version")
        if build:
            version = version or "*"
            builder += [version, build]
        elif version:
            builder.append(version)
        return " ".join(builder)
