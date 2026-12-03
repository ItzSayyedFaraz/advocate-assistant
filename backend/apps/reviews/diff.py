"""Document content, side-by-side diff and three-way merge.

Content is a list of paragraphs ("blocks"), each with a stable id:
    {"blocks": [{"id": "p1a2b3", "text": "..."}]}
Paragraph comments anchor to the block id, so they survive edits elsewhere.

Unicode safety (Marathi/Hindi): text is NFC-normalised before comparing, and changes
inside a paragraph are found per *word* (runs of non-space characters), so a Devanagari
letter is never split from its vowel signs or virama (e.g. "श्री", "क्ष", "ज्ञ").
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from difflib import SequenceMatcher

BLOCK_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
MAX_BLOCKS = 2000
MAX_TEXT = 20000
_TOKEN = re.compile(r"\s+|\S+")


class ContentError(ValueError):
    pass


MAX_NODE_BYTES = 200_000


def _nfc_node(node):
    """NFC-normalise every text value inside a rich-text (ProseMirror) node."""
    if isinstance(node, dict):
        return {
            k: (unicodedata.normalize("NFC", v) if k == "text" and isinstance(v, str) else _nfc_node(v))
            for k, v in node.items()
        }
    if isinstance(node, list):
        return [_nfc_node(x) for x in node]
    return node


BLOCK_NODES = {
    "paragraph",
    "heading",
    "bulletList",
    "orderedList",
    "listItem",
    "blockquote",
    "table",
    "tableRow",
    "tableCell",
    "tableHeader",
    "horizontalRule",
}


def node_text(node) -> str:
    """Plain text of a rich-text node; paragraphs/cells separated by line breaks."""
    if not isinstance(node, dict):
        return ""
    if node.get("type") == "text":
        return node.get("text", "")
    if node.get("type") == "hardBreak":
        return "\n"
    children = node.get("content") or []
    sep = "\n" if node.get("type") in BLOCK_NODES - {"paragraph", "heading"} else ""
    return sep.join(node_text(c) for c in children)


def normalise(content) -> dict:
    """Validate and normalise content (NFC, unique ids, size limits).

    A block may carry a rich-text ``node`` (drafts). Its ``text`` is then always derived
    from the node on the server, so text and formatting can never disagree.
    """
    if not isinstance(content, dict) or not isinstance(content.get("blocks"), list):
        raise ContentError("Content must be {'blocks': [...]}.")
    blocks = content["blocks"]
    if len(blocks) > MAX_BLOCKS:
        raise ContentError("Too many paragraphs.")
    seen: set[str] = set()
    out = []
    for block in blocks:
        if not isinstance(block, dict):
            raise ContentError("Each paragraph must be an object.")
        block_id, text, node = block.get("id"), block.get("text", ""), block.get("node")
        if not isinstance(block_id, str) or not BLOCK_ID.match(block_id):
            raise ContentError("Each paragraph needs a valid id.")
        if block_id in seen:
            raise ContentError("Paragraph ids must be unique.")
        seen.add(block_id)
        if node is not None:
            if not isinstance(node, dict) or not isinstance(node.get("type"), str):
                raise ContentError("Paragraph formatting is not valid.")
            if len(json.dumps(node, ensure_ascii=False)) > MAX_NODE_BYTES:
                raise ContentError("A paragraph is too large.")
            node = _nfc_node(node)
            text = node_text(node)
            if len(text) > MAX_TEXT:
                raise ContentError("Paragraph text is too long.")
            out.append({"id": block_id, "text": text, "node": node})
            continue
        if not isinstance(text, str) or len(text) > MAX_TEXT:
            raise ContentError("Paragraph text is missing or too long.")
        out.append({"id": block_id, "text": unicodedata.normalize("NFC", text)})
    return {"blocks": out}


def content_hash(content: dict) -> str:
    raw = json.dumps(content, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _texts(content: dict) -> dict[str, str]:
    return {b["id"]: b["text"] for b in content["blocks"]}


def word_diff(old: str, new: str) -> tuple[list[dict], list[dict]]:
    """Segments for the left (old) and right (new) side: op = equal / delete / insert."""
    a, b = _TOKEN.findall(old), _TOKEN.findall(new)
    left: list[dict] = []
    right: list[dict] = []
    for op, i1, i2, j1, j2 in SequenceMatcher(a=a, b=b, autojunk=False).get_opcodes():
        if op == "equal":
            text = "".join(a[i1:i2])
            left.append({"op": "equal", "text": text})
            right.append({"op": "equal", "text": text})
            continue
        if i2 > i1:
            left.append({"op": "delete", "text": "".join(a[i1:i2])})
        if j2 > j1:
            right.append({"op": "insert", "text": "".join(b[j1:j2])})
    return left, right


def diff(old: dict, new: dict) -> list[dict]:
    """Side-by-side rows: {block_id, status: same|changed|added|removed, left, right}.

    Paragraphs are matched by id; order follows the new version, removed paragraphs are
    shown where they used to be.
    """
    old_ids = [b["id"] for b in old["blocks"]]
    new_ids = [b["id"] for b in new["blocks"]]
    old_t, new_t = _texts(old), _texts(new)
    rows: list[dict] = []
    shown: set[str] = set()

    def row(block_id: str) -> dict:
        if block_id in old_t and block_id in new_t:
            if old_t[block_id] == new_t[block_id]:
                seg = [{"op": "equal", "text": new_t[block_id]}]
                return {"block_id": block_id, "status": "same", "left": seg, "right": seg}
            left, right = word_diff(old_t[block_id], new_t[block_id])
            return {"block_id": block_id, "status": "changed", "left": left, "right": right}
        if block_id in new_t:
            return {
                "block_id": block_id,
                "status": "added",
                "left": [],
                "right": [{"op": "insert", "text": new_t[block_id]}],
            }
        return {
            "block_id": block_id,
            "status": "removed",
            "left": [{"op": "delete", "text": old_t[block_id]}],
            "right": [],
        }

    for _op, i1, i2, j1, j2 in SequenceMatcher(a=old_ids, b=new_ids, autojunk=False).get_opcodes():
        for block_id in old_ids[i1:i2]:
            if block_id not in new_t and block_id not in shown:
                rows.append(row(block_id))
                shown.add(block_id)
        for block_id in new_ids[j1:j2]:
            if block_id not in shown:
                rows.append(row(block_id))
                shown.add(block_id)
    return rows


def _blocks(content: dict) -> dict[str, dict]:
    return {b["id"]: b for b in content["blocks"]}


def merge3(base: dict, mine: dict, theirs: dict) -> tuple[dict, list[dict]]:
    """Bring the official version's changes ("theirs") into a working copy ("mine").

    Paragraphs are compared whole (text and formatting). Returns (merged content, conflicts).
    A conflict is a paragraph changed on both sides differently, or deleted on one side and
    edited on the other. The merged content keeps the working-copy version for conflicts
    until the member chooses (see ``resolve``).
    """
    b, m, t = _blocks(base), _blocks(mine), _blocks(theirs)
    merged: list[dict] = []
    conflicts: list[dict] = []

    def text(side, block_id):
        return side[block_id]["text"] if block_id in side else None

    def conflict(block_id: str) -> None:
        conflicts.append(
            {
                "block_id": block_id,
                "base": text(b, block_id),
                "mine": text(m, block_id),
                "theirs": text(t, block_id),
            }
        )

    for block_id in [x["id"] for x in theirs["blocks"]]:
        in_base, in_mine = block_id in b, block_id in m
        if not in_base:  # added on the official version
            if in_mine and m[block_id] != t[block_id]:
                conflict(block_id)
                merged.append(m[block_id])
            else:
                merged.append(t[block_id])
            continue
        if not in_mine:  # deleted in my copy
            if t[block_id] != b[block_id]:
                conflict(block_id)
                merged.append(t[block_id])
            continue
        mine_changed, theirs_changed = m[block_id] != b[block_id], t[block_id] != b[block_id]
        if mine_changed and theirs_changed and m[block_id] != t[block_id]:
            conflict(block_id)
            merged.append(m[block_id])
        else:
            merged.append(m[block_id] if mine_changed else t[block_id])

    # paragraphs that exist only in my copy
    merged_ids = {x["id"] for x in merged}
    previous: str | None = None
    for block in mine["blocks"]:
        block_id = block["id"]
        if block_id in merged_ids:
            previous = block_id
            continue
        if block_id in b:  # deleted on the official version
            if m[block_id] == b[block_id]:
                continue
            conflict(block_id)
        position = 0 if previous is None else next(i + 1 for i, x in enumerate(merged) if x["id"] == previous)
        merged.insert(position, m[block_id])
        merged_ids.add(block_id)
        previous = block_id
    return {"blocks": merged}, conflicts


def resolve(base: dict, mine: dict, theirs: dict, choices: dict[str, str]) -> dict:
    """Merge again and apply the member's choice ("mine" or "theirs") per conflicting paragraph."""
    merged, conflicts = merge3(base, mine, theirs)
    missing = [c["block_id"] for c in conflicts if choices.get(c["block_id"]) not in ("mine", "theirs")]
    if missing:
        raise ContentError("Choose a version for every conflicting paragraph.")
    m, t = _blocks(mine), _blocks(theirs)
    chosen = {c["block_id"]: (m if choices[c["block_id"]] == "mine" else t) for c in conflicts}
    out = []
    for block in merged["blocks"]:
        side = chosen.get(block["id"])
        if side is None:
            out.append(block)
        elif block["id"] in side:  # absent = that side deleted the paragraph
            out.append(side[block["id"]])
    return {"blocks": out}
