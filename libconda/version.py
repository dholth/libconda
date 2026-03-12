from __future__ import annotations

import operator as op
import re
from itertools import zip_longest

from .exceptions import InvalidVersionSpec


def normalized_version(version: str) -> "VersionOrder":
    return VersionOrder(version)


def ver_eval(vtest: str, spec: str) -> bool:
    return VersionSpec(spec).match(vtest)


version_check_re = re.compile(r"^[\*\.\+!_0-9a-z]+$")
version_split_re = re.compile("([0-9]+|[*]+|[^0-9*]+)")


class VersionOrder:
    _cache: dict[str, "VersionOrder"] = {}

    @classmethod
    def cached(cls, value: str) -> "VersionOrder":
        cached = cls._cache.get(value)
        if cached is not None:
            return cached
        parsed = cls(value)
        cls._cache[value] = parsed
        return parsed

    def __init__(self, vstr: str):
        version = vstr.strip().rstrip().lower()
        if version == "":
            raise InvalidVersionSpec(vstr, "empty version string")
        invalid = not version_check_re.match(version)
        if invalid and "-" in version and "_" not in version:
            version = version.replace("-", "_")
            invalid = not version_check_re.match(version)
        if invalid:
            raise InvalidVersionSpec(vstr, "invalid character(s)")

        self.norm_version = version
        self.fillvalue = 0

        version_parts = version.split("!")
        if len(version_parts) == 1:
            epoch = ["0"]
        elif len(version_parts) == 2:
            if not version_parts[0].isdigit():
                raise InvalidVersionSpec(vstr, "epoch must be an integer")
            epoch = [version_parts[0]]
        else:
            raise InvalidVersionSpec(vstr, "duplicated epoch separator '!'")

        version_local = version_parts[-1].split("+")
        if len(version_local) == 1:
            self.local: list[list[int | str | float]] = []
        elif len(version_local) == 2:
            self.local = version_local[1].replace("_", ".").split(".")  # type: ignore[assignment]
        else:
            raise InvalidVersionSpec(vstr, "duplicated local version separator '+'")

        if version_local[0] == "":
            raise InvalidVersionSpec(
                vstr, "Missing version before local version separator '+'"
            )

        if version_local[0][-1] == "_":
            split_version = version_local[0][:-1].replace("_", ".").split(".")
            split_version[-1] += "_"
        else:
            split_version = version_local[0].replace("_", ".").split(".")
        self.version: list[list[int | str | float]] = epoch + split_version  # type: ignore[assignment]

        for val in (self.version, self.local):
            for k in range(len(val)):
                comp: list[int | str | float] = version_split_re.findall(val[k])  # type: ignore[arg-type]
                if not comp:
                    raise InvalidVersionSpec(vstr, "empty version component")
                for j in range(len(comp)):
                    if isinstance(comp[j], str) and comp[j].isdigit():
                        comp[j] = int(comp[j])
                    elif comp[j] == "post":
                        comp[j] = float("inf")
                    elif comp[j] == "dev":
                        comp[j] = "DEV"
                if str(val[k])[0].isdigit():
                    val[k] = comp
                else:
                    val[k] = [self.fillvalue] + comp

    def __str__(self) -> str:
        return self.norm_version

    def __repr__(self) -> str:
        return f'{self.__class__.__name__}("{self}")'

    def _eq(
        self,
        t1: list[list[int | str | float]],
        t2: list[list[int | str | float]],
    ) -> bool:
        for v1, v2 in zip_longest(t1, t2, fillvalue=[]):
            for c1, c2 in zip_longest(v1, v2, fillvalue=self.fillvalue):
                if c1 != c2:
                    return False
        return True

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, VersionOrder):
            return False
        return self._eq(self.version, other.version) and self._eq(
            self.local, other.local
        )

    def startswith(self, other: object) -> bool:
        if not isinstance(other, VersionOrder):
            return False
        if other.local:
            if not self._eq(self.version, other.version):
                return False
            t1 = self.local
            t2 = other.local
        else:
            t1 = self.version
            t2 = other.version
        nt = len(t2) - 1
        if not self._eq(t1[:nt], t2[:nt]):
            return False
        v1 = [] if len(t1) <= nt else t1[nt]
        v2 = t2[nt]
        nt = len(v2) - 1
        if not self._eq([v1[:nt]], [v2[:nt]]):
            return False
        c1 = self.fillvalue if len(v1) <= nt else v1[nt]
        c2 = v2[nt]
        if isinstance(c2, str):
            return isinstance(c1, str) and c1.startswith(c2)
        return c1 == c2

    def __lt__(self, other: object) -> bool:
        if not isinstance(other, VersionOrder):
            return False
        for t1, t2 in zip([self.version, self.local], [other.version, other.local]):
            for v1, v2 in zip_longest(t1, t2, fillvalue=[]):
                for c1, c2 in zip_longest(v1, v2, fillvalue=self.fillvalue):
                    if c1 == c2:
                        continue
                    if isinstance(c1, str):
                        if not isinstance(c2, str):
                            return True
                    elif isinstance(c2, str):
                        return False
                    return c1 < c2
        return False

    def __gt__(self, other: object) -> bool:
        return bool(other < self)

    def __le__(self, other: object) -> bool:
        return not (other < self)

    def __ge__(self, other: object) -> bool:
        return not (self < other)


VSPEC_TOKENS = r"\s*\^[^$]*[$]|\s*[()|,]|[^()|,]+"


def treeify(spec_str: str):
    if not isinstance(spec_str, str):
        raise TypeError("`spec_str` must be a string.")
    tokens = re.findall(VSPEC_TOKENS, f"({spec_str})")
    output: list[tuple[str, str] | str | tuple] = []
    stack: list[str] = []

    def apply_ops(cstop: str) -> None:
        while stack and stack[-1] not in cstop:
            if len(output) < 2:
                raise InvalidVersionSpec(spec_str, "cannot join single expression")
            c = stack.pop()
            r = output.pop()
            r = r[1:] if isinstance(r, tuple) and r[0] == c else (r,)
            left = output.pop()
            left = left[1:] if isinstance(left, tuple) and left[0] == c else (left,)
            output.append((c,) + left + r)

    for item in tokens:
        item = item.strip()
        if item == "|":
            apply_ops("(")
            stack.append("|")
        elif item == ",":
            apply_ops("|(")
            stack.append(",")
        elif item == "(":
            stack.append("(")
        elif item == ")":
            apply_ops("(")
            if not stack or stack[-1] != "(":
                raise InvalidVersionSpec(spec_str, "expression must start with '('")
            stack.pop()
        else:
            output.append(item)
    if stack:
        raise InvalidVersionSpec(
            spec_str, f"unable to convert to expression tree: {stack}"
        )
    if not output:
        raise InvalidVersionSpec(spec_str, "unable to determine version from spec")
    return output[0]


def untreeify(spec, _inand: bool = False, depth: int = 0) -> str:
    if isinstance(spec, tuple):
        if spec[0] == "|":
            res = "|".join(untreeify(x, depth=depth + 1) for x in spec[1:])
            if _inand or depth > 0:
                res = f"({res})"
        else:
            res = ",".join(untreeify(x, _inand=True, depth=depth + 1) for x in spec[1:])
            if depth > 0:
                res = f"({res})"
        return res
    return str(spec)


def compatible_release_operator(x: VersionOrder, y: VersionOrder) -> bool:
    return op.__ge__(x, y) and x.startswith(
        VersionOrder(".".join(str(y).split(".")[:-1]))
    )


version_relation_re = re.compile(r"^(=|==|!=|<=|>=|<|>|~=)(?![=<>!~])(\S+)$")
regex_split_re = re.compile(r".*[()|,^$]")
OPERATOR_MAP = {
    "==": op.__eq__,
    "!=": op.__ne__,
    "<=": op.__le__,
    ">=": op.__ge__,
    "<": op.__lt__,
    ">": op.__gt__,
    "=": lambda x, y: x.startswith(y),
    "!=startswith": lambda x, y: not x.startswith(y),
    "~=": compatible_release_operator,
}
OPERATOR_START = frozenset(("=", "<", ">", "!", "~"))


class BaseSpec:
    def __init__(self, spec_str: str, matcher, is_exact: bool):
        self.spec_str = spec_str
        self._is_exact = is_exact
        self.match = matcher

    @property
    def spec(self) -> str:
        return self.spec_str

    def is_exact(self) -> bool:
        return self._is_exact

    def __eq__(self, other: object) -> bool:
        try:
            other_spec = other.spec
        except AttributeError:
            other_spec = self.__class__(other).spec
        return self.spec == other_spec

    def __hash__(self) -> int:
        return hash(self.spec)

    def __str__(self) -> str:
        return self.spec

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}('{self.spec}')"

    @property
    def raw_value(self):
        return self.spec

    @property
    def exact_value(self):
        return self.is_exact() and self.spec or None

    def regex_match(self, spec_str: str) -> bool:
        return bool(self.regex.match(spec_str))

    def operator_match(self, spec_str: str) -> bool:
        return self.operator_func(VersionOrder(str(spec_str)), self.matcher_vo)

    def any_match(self, spec_str: str) -> bool:
        return any(s.match(spec_str) for s in self.tup)

    def all_match(self, spec_str: str) -> bool:
        return all(s.match(spec_str) for s in self.tup)

    def exact_match(self, spec_str: str) -> bool:
        return bool(self.spec == spec_str)

    def always_true_match(self, spec_str: str) -> bool:
        return True


class VersionSpec(BaseSpec):
    _cache: dict[str, "VersionSpec"] = {}

    @classmethod
    def cached(cls, value: str) -> "VersionSpec":
        cached = cls._cache.get(value)
        if cached is not None:
            return cached
        parsed = cls(value)
        cls._cache[value] = parsed
        return parsed

    def __init__(self, vspec):
        vspec_str, matcher, is_exact = self.get_matcher(vspec)
        super().__init__(vspec_str, matcher, is_exact)

    def get_matcher(self, vspec):
        if isinstance(vspec, str) and regex_split_re.match(vspec):
            vspec = treeify(vspec)

        if isinstance(vspec, tuple):
            vspec_tree = vspec
            _matcher = self.any_match if vspec_tree[0] == "|" else self.all_match
            tup = tuple(VersionSpec(s) for s in vspec_tree[1:])
            vspec_str = untreeify((vspec_tree[0],) + tuple(t.spec for t in tup))
            self.tup = tup
            return vspec_str, _matcher, False

        vspec_str = str(vspec).strip()
        if vspec_str[0] == "^" or vspec_str[-1] == "$":
            if vspec_str[0] != "^" or vspec_str[-1] != "$":
                raise InvalidVersionSpec(
                    vspec_str, "regex specs must start with '^' and end with '$'"
                )
            self.regex = re.compile(vspec_str)
            return vspec_str, self.regex_match, False

        if vspec_str[0] in OPERATOR_START:
            m = version_relation_re.match(vspec_str)
            if m is None:
                raise InvalidVersionSpec(vspec_str, "invalid operator")
            operator_str, vo_str = m.groups()
            if vo_str[-2:] == ".*":
                if operator_str in ("=", ">="):
                    vo_str = vo_str[:-2]
                elif operator_str == "!=":
                    vo_str = vo_str[:-2]
                    operator_str = "!=startswith"
                elif operator_str == "~=":
                    raise InvalidVersionSpec(vspec_str, "invalid operator with '.*'")
                else:
                    vo_str = vo_str[:-2]
            try:
                self.operator_func = OPERATOR_MAP[operator_str]
            except KeyError as err:
                raise InvalidVersionSpec(
                    vspec_str, f"invalid operator: {operator_str}"
                ) from err
            self.matcher_vo = VersionOrder(vo_str)
            return vspec_str, self.operator_match, operator_str == "=="

        if vspec_str == "*":
            return vspec_str, self.always_true_match, False
        if "*" in vspec_str.rstrip("*"):
            rx = vspec_str.replace(".", r"\.").replace("+", r"\+").replace("*", r".*")
            self.regex = re.compile(rf"^(?:{rx})$")
            return vspec_str, self.regex_match, False
        if vspec_str[-1] == "*":
            if vspec_str[-2:] != ".*":
                vspec_str = vspec_str[:-1] + ".*"
            vo_str = vspec_str.rstrip("*").rstrip(".")
            self.operator_func = VersionOrder.startswith
            self.matcher_vo = VersionOrder(vo_str)
            return vspec_str, self.operator_match, False
        if "@" not in vspec_str:
            self.operator_func = OPERATOR_MAP["=="]
            self.matcher_vo = VersionOrder(vspec_str)
            return vspec_str, self.operator_match, True
        return vspec_str, self.exact_match, True

    def merge(self, other: "VersionSpec") -> "VersionSpec":
        if self.raw_value == other.raw_value:
            return self
        return self.__class__(",".join(sorted((self.raw_value, other.raw_value))))

    def union(self, other: "VersionSpec") -> str:
        options = {self.raw_value, other.raw_value}
        return "|".join(sorted(options))


VersionMatch = VersionSpec


class BuildNumberMatch(BaseSpec):
    _cache: dict[str, "BuildNumberMatch"] = {}

    @classmethod
    def cached(cls, value: str) -> "BuildNumberMatch":
        cached = cls._cache.get(value)
        if cached is not None:
            return cached
        parsed = cls(value)
        cls._cache[value] = parsed
        return parsed

    def __init__(self, vspec):
        vspec_str, matcher, is_exact = self.get_matcher(vspec)
        super().__init__(vspec_str, matcher, is_exact)

    def get_matcher(self, vspec):
        try:
            ivalue = int(vspec)
        except (TypeError, ValueError):
            ivalue = None
        if ivalue is not None:
            return str(ivalue), self.exact_match, True

        vspec_str = str(vspec).strip()
        if vspec_str == "*":
            return vspec_str, self.always_true_match, False
        if vspec_str.startswith(("=", "<", ">", "!")):
            m = version_relation_re.match(vspec_str)
            if m is None:
                raise InvalidVersionSpec(vspec_str, "invalid operator")
            operator_str, vo_str = m.groups()
            try:
                self.operator_func = OPERATOR_MAP[operator_str]
            except KeyError as err:
                raise InvalidVersionSpec(
                    vspec_str, f"invalid operator: {operator_str}"
                ) from err
            self.matcher_vo = VersionOrder(vo_str)
            return vspec_str, self.operator_match, operator_str == "=="
        if vspec_str[0] == "^" or vspec_str[-1] == "$":
            if vspec_str[0] != "^" or vspec_str[-1] != "$":
                raise InvalidVersionSpec(
                    vspec_str, "regex specs must start with '^' and end with '$'"
                )
            self.regex = re.compile(vspec_str)
            return vspec_str, self.regex_match, False
        return vspec_str, self.exact_match, True

    @property
    def exact_value(self) -> int | None:
        try:
            return int(self.raw_value)
        except ValueError:
            return None
