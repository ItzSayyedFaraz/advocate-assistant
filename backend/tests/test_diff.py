"""Side-by-side diff and three-way merge (pure functions, no database)."""

import unicodedata

import pytest

from apps.reviews import diff


def doc(*pairs):
    return {"blocks": [{"id": i, "text": t} for i, t in pairs]}


def test_normalise_rejects_bad_content_and_applies_nfc():
    with pytest.raises(diff.ContentError):
        diff.normalise({"blocks": [{"id": "a", "text": "x"}, {"id": "a", "text": "y"}]})
    with pytest.raises(diff.ContentError):
        diff.normalise({"blocks": [{"id": "bad id!", "text": "x"}]})
    with pytest.raises(diff.ContentError):
        diff.normalise({"paragraphs": []})
    decomposed = "क़"  # क + nukta, same letter as the precomposed form
    out = diff.normalise({"blocks": [{"id": "a", "text": decomposed}]})
    assert out["blocks"][0]["text"] == unicodedata.normalize("NFC", decomposed)


def _no_broken_letters(segments):
    for seg in segments:
        text = seg["text"]
        assert text == unicodedata.normalize("NFC", text)
        # a segment never starts with a vowel sign / virama cut off from its consonant
        assert not text or unicodedata.category(text[0]) not in ("Mn", "Mc")


def test_marathi_word_diff_keeps_conjunct_letters_whole():
    old = "श्री. रमेश पाटील यांनी दावा दाखल केला."
    new = "श्री. रमेश पाटील यांनी क्षमा याचिका व ज्ञापन दाखल केले."
    left, right = diff.word_diff(old, new)
    assert "".join(s["text"] for s in left) == old
    assert "".join(s["text"] for s in right) == new
    _no_broken_letters(left)
    _no_broken_letters(right)
    inserted = "".join(s["text"] for s in right if s["op"] == "insert")
    assert "क्षमा" in inserted and "ज्ञापन" in inserted
    assert any(s["op"] == "equal" and "श्री." in s["text"] for s in right)


def test_diff_rows_follow_new_order_and_show_removed_in_place():
    old = doc(("a", "Facts"), ("b", "Old para"), ("c", "Prayer"))
    new = doc(("a", "Facts"), ("c", "Prayer amended"), ("d", "Verification"))
    rows = diff.diff(old, new)
    assert [(r["block_id"], r["status"]) for r in rows] == [
        ("a", "same"),
        ("b", "removed"),
        ("c", "changed"),
        ("d", "added"),
    ]
    changed = rows[2]
    assert [s for s in changed["right"] if s["op"] == "insert"][0]["text"].strip() == "amended"


def test_merge_without_overlap_takes_both_sides():
    base = doc(("a", "one"), ("b", "two"), ("c", "three"))
    mine = doc(("a", "one (mine)"), ("b", "two"), ("c", "three"), ("n", "my new para"))
    theirs = doc(("a", "one"), ("b", "two (senior)"), ("c", "three"))
    merged, conflicts = diff.merge3(base, mine, theirs)
    assert conflicts == []
    assert merged == doc(("a", "one (mine)"), ("b", "two (senior)"), ("c", "three"), ("n", "my new para"))


def test_merge_conflicts_and_resolution():
    base = doc(("a", "मूळ परिच्छेद"), ("b", "keep"), ("c", "to delete"))
    mine = doc(("a", "माझा बदल"), ("b", "keep"), ("c", "edited by me"))
    theirs = doc(("a", "वरिष्ठांचा बदल"), ("b", "keep"))  # senior deleted c
    merged, conflicts = diff.merge3(base, mine, theirs)
    assert {c["block_id"] for c in conflicts} == {"a", "c"}
    with pytest.raises(diff.ContentError):
        diff.resolve(base, mine, theirs, {"a": "mine"})
    resolved = diff.resolve(base, mine, theirs, {"a": "theirs", "c": "theirs"})
    assert resolved == doc(("a", "वरिष्ठांचा बदल"), ("b", "keep"))
    kept = diff.resolve(base, mine, theirs, {"a": "mine", "c": "mine"})
    assert kept == doc(("a", "माझा बदल"), ("b", "keep"), ("c", "edited by me"))


def test_merge_deleted_in_copy_but_unchanged_upstream_stays_deleted():
    base = doc(("a", "x"), ("b", "y"))
    mine = doc(("a", "x"))
    theirs = doc(("a", "x"), ("b", "y"), ("z", "senior added"))
    merged, conflicts = diff.merge3(base, mine, theirs)
    assert conflicts == [] and merged == doc(("a", "x"), ("z", "senior added"))


def test_content_hash_is_stable():
    assert diff.content_hash(doc(("a", "श्री"))) == diff.content_hash(doc(("a", "श्री")))
    assert diff.content_hash(doc(("a", "x"))) != diff.content_hash(doc(("a", "y")))


def test_rich_blocks_derive_text_and_merge_whole_paragraphs():
    bold = {"type": "paragraph", "content": [{"type": "text", "text": "श्री", "marks": [{"type": "bold"}]}]}
    plain = {"type": "paragraph", "content": [{"type": "text", "text": "श्री"}]}
    out = diff.normalise({"blocks": [{"id": "a", "text": "ignored", "node": bold}]})
    assert out["blocks"][0]["text"] == "श्री"  # text always comes from the node
    table = {
        "type": "table",
        "content": [
            {
                "type": "tableRow",
                "content": [
                    {
                        "type": "tableCell",
                        "content": [{"type": "paragraph", "content": [{"type": "text", "text": "A"}]}],
                    },
                    {
                        "type": "tableCell",
                        "content": [{"type": "paragraph", "content": [{"type": "text", "text": "B"}]}],
                    },
                ],
            }
        ],
    }
    assert diff.normalise({"blocks": [{"id": "t", "node": table}]})["blocks"][0]["text"] == "A\nB"
    base = diff.normalise({"blocks": [{"id": "a", "node": plain}]})
    mine = diff.normalise({"blocks": [{"id": "a", "node": bold}]})  # formatting-only change
    merged, conflicts = diff.merge3(base, mine, base)
    assert conflicts == [] and merged["blocks"][0]["node"] == bold
    with pytest.raises(diff.ContentError):
        diff.normalise({"blocks": [{"id": "a", "node": "not a node"}]})
