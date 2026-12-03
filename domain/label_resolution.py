"""Interpret mineral gallery nicknames by longest spelling and explicit visitor context."""
from collections import defaultdict
from dataclasses import dataclass

from domain import glossary, museum_types as types


def han(char):
    code = ord(char)
    return 0x3400 <= code <= 0x9FFF or 0xF900 <= code <= 0xFAFF or 0x20000 <= code <= 0x323AF


def atoms(text):
    pieces = []
    latin = []
    for char in types.normalized(text):
        if char == " " or han(char):
            if latin:
                pieces.append("".join(latin))
                latin.clear()
            if han(char):
                pieces.append(char)
        else:
            latin.append(char)
    if latin:
        pieces.append("".join(latin))
    return tuple(pieces)


@dataclass(frozen=True)
class Entry:
    spelling: str
    mineral: str | None
    scope: types.AliasScope
    route: str
    source_ref: str | None = None

    def describe(self):
        return {
            "label": self.spelling,
            "mineral": self.mineral,
            "region": self.scope.region,
            "hall": self.scope.hall,
            "route": self.route,
            "source_ref": self.source_ref,
        }


def entries(conn, edition):
    for row in conn.execute("SELECT label,code FROM mineral_species ORDER BY code"):
        yield Entry(row["label"], row["code"], types.AliasScope(), "standard")
    accepted = glossary.claims(conn, edition["id"], accepted=True)
    active = {(item["alias_key"], item["region"], item["hall_scope"]) for item in accepted}
    for row in accepted:
        yield Entry(row["alias"], row["mineral"], types.AliasScope(row["region"], row["hall_scope"]),
                    "nickname", row["source_ref"])
    for row in conn.execute(
        "SELECT DISTINCT n.alias_key,n.region,n.hall_scope,n.alias FROM name_claims n JOIN glossary_editions e "
        "ON e.id=n.edition WHERE e.state IN ('current','superseded') AND n.verdict='accepted' "
        "ORDER BY n.alias_key,n.region,n.hall_scope,n.alias"
    ):
        key = (row["alias_key"], row["region"], row["hall_scope"])
        if key not in active:
            yield Entry(row["alias"], None, types.AliasScope(row["region"], row["hall_scope"]), "retired")


class NameTrie:
    def __init__(self, offered):
        self.root = {}
        for item in offered:
            node = self.root
            for piece in atoms(item.spelling):
                node = node.setdefault(piece, {})
            node.setdefault(None, []).append(item)

    def longest(self, words, start):
        node = self.root
        seen = []
        stop = start
        for cursor in range(start, len(words)):
            next_node = node.get(words[cursor])
            if next_node is None:
                break
            node = next_node
            if None in next_node:
                seen = node[None]
                stop = cursor + 1
        return stop, seen

    def scan(self, words):
        cursor = 0
        while cursor < len(words):
            stop, found = self.longest(words, cursor)
            if found:
                yield cursor, stop, found
                cursor = stop
            else:
                cursor += 1


def choose(found, scope):
    visible = [item for item in found if item.scope.covers(scope)]
    standards = [item for item in visible if item.route == "standard"]
    active = [item for item in visible if item.mineral and item.route != "standard"]
    retired = [item for item in visible if item.route == "retired"]
    if standards:
        return standards
    if not active:
        return retired
    completed = [item for item in active if item.scope.context_is_complete_for(scope)]
    unresolved = [item for item in active if item not in completed]
    if not completed:
        return active
    specificity = max(item.scope.specificity_for(scope) for item in completed)
    strongest = [item for item in completed if item.scope.specificity_for(scope) == specificity]
    owners = {item.mineral for item in strongest}
    # Unknown visitor context must remain ambiguous if it could pick a different mineral.
    inferred = [item for item in unresolved if item.mineral not in owners]
    return strongest + inferred


def context_questions(matches):
    if len({entry.mineral for entry in matches if entry.mineral}) < 2:
        return []
    by_region = defaultdict(set)
    by_hall = defaultdict(set)
    for entry in matches:
        if entry.mineral:
            by_region[entry.scope.region].add(entry.mineral)
            by_hall[entry.scope.hall].add(entry.mineral)
    ambiguity = []
    if len(by_region) > 1:
        ambiguity.append("region")
    if len(by_hall) > 1:
        ambiguity.append("hall")
    return ambiguity or ["mineral"]


def rewrite(conn, edition, request):
    words = atoms(request.phrase)
    trie = NameTrie(entries(conn, edition))
    recognized = []
    spans = []
    for start, stop, found in trie.scan(words):
        selected = choose(found, request.context)
        recognized.extend(selected)
        spans.append({
            "start": start, "finish": stop, "pieces": list(words[start:stop]),
            "entries": [entry.describe() for entry in selected],
            "outside_context": not selected,
        })
    owners = sorted({entry.mineral for entry in recognized if entry.mineral})
    retired = sorted({entry.spelling for entry in recognized if entry.route == "retired"})
    outcome = "ambiguous" if len(owners) > 1 else "resolved" if owners else "unlisted"
    return {
        "edition": edition["id"], "edition_digest": edition["content_digest"],
        "state": outcome, "owners": owners, "retired_names": retired, "spans": spans,
        "missing_context": context_questions(recognized), "tokens": list(words),
    }
