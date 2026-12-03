"""Strict boundaries for mineral exhibit records and front-desk requests."""
from dataclasses import dataclass
from enum import StrEnum
import re
from typing import Any
import unicodedata

from runtime.errors import BusinessError

CODE = re.compile(r"[A-Z0-9][A-Z0-9-]{1,39}\Z")
ALLOWED_REGION = frozenset({"GLOBAL", "RIDGE", "NORTH", "SOUTH", "COAST", "RIVER", "OVERSEAS"})
SPACE = re.compile(r"[^\w]+", flags=re.UNICODE)


class Crystal(StrEnum):
    cubic = "cubic"
    trigonal = "trigonal"
    orthorhombic = "orthorhombic"
    monoclinic = "monoclinic"
    hexagonal = "hexagonal"
    tetragonal = "tetragonal"
    triclinic = "triclinic"


class Condition(StrEnum):
    permanent = "permanent"
    borrowed = "borrowed"
    education = "education"


def normalized(value: str) -> str:
    safe = unicodedata.normalize("NFKC", value).casefold()
    if any(unicodedata.bidirectional(char) in {"LRE", "RLE", "LRO", "RLO", "PDF", "LRI", "RLI", "FSI", "PDI"}
           for char in safe):
        raise BusinessError("Direction-control characters cannot form a catalogue term", 422)
    separated = " ".join(SPACE.sub(" ", safe.replace("_", " ")).split())
    return re.sub(r"(?<=[㐀-鿿]) +(?=[㐀-鿿])", "", separated)


def object_shape(body: dict, required, optional=()):
    expected = set(required)
    supplied = set(body)
    unknown = sorted(supplied - expected - set(optional))
    missing = sorted(expected - supplied)
    if unknown or missing:
        detail = ", ".join([*(f"missing {value}" for value in missing), *(f"unexpected {value}" for value in unknown)])
        raise BusinessError(f"Record fields differ: {detail}", 422, code="fields")


def name(value: Any, field: str, *, lo=1, hi=150) -> str:
    if not isinstance(value, str):
        raise BusinessError(f"{field} must be text", 422)
    result = value.strip()
    if not lo <= len(result) <= hi or any(unicodedata.category(char) == "Cc" for char in result):
        raise BusinessError(f"{field} needs {lo}–{hi} printable characters", 422)
    return result


def identifier(value: Any, field: str) -> str:
    if not isinstance(value, str) or not CODE.fullmatch(value):
        raise BusinessError(f"{field} must be a museum identifier", 422)
    return value


def optional_id(value: Any, field: str) -> str | None:
    return None if value is None else identifier(value, field)


def integer(value, field: str, lo: int, hi: int) -> int:
    if type(value) is not int or not lo <= value <= hi:
        raise BusinessError(f"{field} must be an integer from {lo} through {hi}", 422)
    return value


def enum_value(raw, field: str, values):
    if not isinstance(raw, str) or raw not in values:
        raise BusinessError(f"{field} is not a registered category", 422)
    return raw


def term(value) -> tuple[str, str]:
    label = name(value, "name", hi=64)
    key = normalized(label)
    if not key or len(key.split()) > 8:
        raise BusinessError("A label requires one through eight catalogue tokens", 422)
    return label, key


@dataclass(frozen=True)
class AliasScope:
    region: str = "GLOBAL"
    hall: str = "ALL"

    @classmethod
    def read(cls, body: dict):
        region = enum_value(body.get("region", "GLOBAL"), "region", ALLOWED_REGION)
        hall = identifier(body.get("hall", "ALL"), "hall")
        return cls(region, hall)

    def values(self):
        return self.region, self.hall

    def covers(self, requested: "AliasScope") -> bool:
        region = self.region == "GLOBAL" or requested.region in {"GLOBAL", self.region}
        hall = self.hall == "ALL" or requested.hall in {"ALL", self.hall}
        return region and hall

    def specificity_for(self, requested: "AliasScope") -> int:
        return int(self.region != "GLOBAL" and self.region == requested.region) * 2 + int(
            self.hall != "ALL" and self.hall == requested.hall
        )

    def context_is_complete_for(self, requested: "AliasScope") -> bool:
        return (self.region == "GLOBAL" or self.region == requested.region) and (
            self.hall == "ALL" or self.hall == requested.hall
        )


@dataclass(frozen=True)
class SearchInput:
    phrase: str
    context: AliasScope
    limit: int
    expected_edition: str | None

    @classmethod
    def read(cls, body: dict, *, extra=()):
        object_shape(body, {"query"}, {"region", "hall", "limit", "expected_edition", *extra})
        query = name(body["query"], "query", hi=160)
        if not normalized(query):
            raise BusinessError("Query must contain a mineral name", 422)
        return cls(
            query,
            AliasScope.read(body),
            integer(body.get("limit", 10), "limit", 1, 30),
            optional_id(body.get("expected_edition"), "expected_edition"),
        )
