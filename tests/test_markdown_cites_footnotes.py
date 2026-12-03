"""Markdown output writes citations and footnotes where their marks are
(docs/adr/0034): a citation links to an anchor on its bibliography entry,
a footnote's printed mark becomes ``[^label]``."""

import re
from datetime import datetime, timezone
from uuid import uuid4

import pytest
from markdown_it import MarkdownIt
from mdit_py_plugins.footnote import footnote_plugin

from factories import item, para, rt

from cnd.converters import MarkdownConverter
from cnd.core.markdown_escape import markdown_label
from cnd.core.cnd import BibEntry, Cnd, DocMetadata, Footnote
from cnd.core.nodes import HeadingNode, ListNode
from cnd.core.render import MarkdownRenderer, providing_ref_targets, recording_written_links
from cnd.core.text import CiteRef, FootnoteRef, NodeRef, RichText


# -- renderer -----------------------------------------------------------


def _noted() -> RichText:
    return rt(
        "Selon Smith et al., voir la note1.",
        cites=[CiteRef(label="smith", text_span=[6, 18], form="prose")],
        footnotes=[FootnoteRef(label="fn", text_span=[32, 33])],
    )


def test_the_renderer_writes_marks_in_place_inside_a_conversion() -> None:
    renderer = MarkdownRenderer(escape=True)
    with providing_ref_targets(set(), citations={"smith"}, footnotes={"fn"}):
        assert renderer.render_text(_noted()) == (
            "Selon [Smith et al.](#smith), voir la note[^fn]."
        )


def test_a_renderer_alone_leaves_citations_and_footnotes_as_text() -> None:
    """Chunk text and embeddings use a bare renderer: nothing changes there."""
    assert MarkdownRenderer(escape=True).render_text(_noted()) == (
        "Selon Smith et al., voir la note1."
    )


def test_a_plain_text_renderer_writes_nothing_in_place() -> None:
    with providing_ref_targets(set(), citations={"smith"}, footnotes={"fn"}):
        assert MarkdownRenderer().render_text(_noted()) == "Selon Smith et al., voir la note1."


def test_text_only_writes_footnotes_in_place_but_links_no_citation() -> None:
    """``[^label]`` is not HTML; a citation's anchor is."""
    renderer = MarkdownRenderer(escape=True, text_only=True)
    with providing_ref_targets(set(), citations={"smith"}, footnotes={"fn"}):
        assert renderer.render_text(_noted()) == "Selon Smith et al., voir la note[^fn]."


def test_a_label_links_only_in_its_own_family() -> None:
    """A ``refs`` edge naming a bibliography entry (a defect) is no citation."""
    text = rt("see S and 1", refs=[NodeRef(label="smith", text_span=[4, 5]),
                                   NodeRef(label="fn", text_span=[10, 11])])
    with providing_ref_targets(set(), citations={"smith"}, footnotes={"fn"}):
        assert MarkdownRenderer(escape=True).render_text(text) == "see S and 1"


def test_the_footnote_label_is_encoded_as_its_definition_is() -> None:
    """A restarted counter makes labels such as ``1~2``, outside the set a
    footnote label may hold; the converter encodes them with
    ``markdown_label``, and so does the mark."""
    text = rt("item1", footnotes=[FootnoteRef(label="1~2", text_span=[4, 5])])
    with providing_ref_targets(set(), footnotes={"1~2"}):
        assert MarkdownRenderer(escape=True).render_text(text) == "item[^1%7E2]"


def test_the_record_notes_citations_and_footnotes_written_in_place() -> None:
    text = _noted()
    with providing_ref_targets(set(), citations={"smith"}, footnotes={"fn"}):
        with recording_written_links() as written:
            MarkdownRenderer(escape=True).render_text(text)
    assert [id(edge) for edge in written] == [id(text.cites[0]), id(text.footnotes[0])]


# -- converter ----------------------------------------------------------


def _cnd(nodes, *, footnotes=(), bibliography=()) -> Cnd:
    return Cnd(
        cnd_version="0.5.0",
        built_at=datetime(2026, 11, 28, tzinfo=timezone.utc),
        doc=DocMetadata(title="T"),
        nodes=list(nodes),
        footnotes=list(footnotes),
        bibliography=list(bibliography),
    )


def _note(label: str, text: str = "A footnote text.") -> Footnote:
    return Footnote(id=uuid4(), label=label, children=[para(text)])


def _entry(label: str) -> BibEntry:
    return BibEntry(id=uuid4(), label=label, formatted=rt(f"{label}, A. (2024). A title."))


def _list(*items) -> ListNode:
    return ListNode(type="list", id=uuid4(), ordered=False, items=list(items))


def _convert(cnd: Cnd, **options) -> str:
    return MarkdownConverter(**options).convert(cnd).text


def _body(md: str) -> str:
    return md.split("---\n", 2)[-1].strip()


def _parse(md: str) -> tuple[list, dict]:
    env: dict = {}
    tokens = MarkdownIt("commonmark").use(footnote_plugin).parse(_body(md), env)
    return tokens, env


def _inline(tokens) -> list:
    return [child for token in tokens for child in token.children or []]


def _footnote_refs(md: str) -> list[str]:
    """The label of every footnote reference a GFM reader resolves to a
    definition (an undefined one stays text and is not here)."""
    tokens, _ = _parse(md)
    return [t.meta["label"] for t in _inline(tokens) if t.type == "footnote_ref"]


def _links(md: str) -> list[tuple[str, str]]:
    tokens, _ = _parse(md)
    children = _inline(tokens)
    found = []
    for i, child in enumerate(children):
        if child.type == "link_open":
            words = []
            for later in children[i + 1:]:
                if later.type == "link_close":
                    break
                words.append(later.content)
            found.append(("".join(words), child.attrs["href"]))
    return found


def _anchor_ids(md: str) -> list[str]:
    return re.findall(r'<a id="([^"]*)"></a>', md)


def _assert_every_link_lands(md: str) -> None:
    ids = _anchor_ids(md)
    for _, href in _links(md):
        if href.startswith("#"):
            assert ids.count(href[1:]) == 1, href
    for anchor in ids:
        assert ("#" + anchor) in {href for _, href in _links(md)}, anchor


def test_a_footnote_mark_in_a_list_item_becomes_its_reference() -> None:
    """The producer case: the item keeps its printed "1", and ``[^1]`` used
    to come after the whole list."""
    item_text = rt("Second item.1", footnotes=[FootnoteRef(label="1", text_span=[12, 13])])
    cnd = _cnd([_list(item("First item."), item(para(item_text)))], footnotes=[_note("1")])
    md = _convert(cnd)
    body = _body(md)
    assert "- Second item.[^1]\n" in body
    assert "item.1" not in body
    assert body.count("[^1]") == 2  # the reference and its definition
    assert "[^1]: A footnote text." in body
    assert _footnote_refs(md) == ["1"]


def test_a_paragraph_mark_and_its_definition_resolve() -> None:
    text = rt("Pressure rose.1 Then it fell.2",
              footnotes=[FootnoteRef(label="a", text_span=[14, 15]),
                         FootnoteRef(label="b", text_span=[29, 30])])
    md = _convert(_cnd([para(text)], footnotes=[_note("a"), _note("b", "Other.")]))
    body = _body(md)
    assert body.startswith("Pressure rose.[^a] Then it fell.[^b]\n\n## Footnotes")
    assert _footnote_refs(md) == ["a", "b"]


def test_a_restarted_counter_label_resolves_through_the_label_encoding() -> None:
    text = rt("item1", footnotes=[FootnoteRef(label="1~2", text_span=[4, 5])])
    md = _convert(_cnd([para(text)], footnotes=[_note("1~2")]))
    assert "item[^1%7E2]" in md and "[^1%7E2]: A footnote text." in md
    assert _footnote_refs(md) == ["1%7E2"]


def test_a_footnote_without_a_span_stays_on_the_marker_line() -> None:
    text = rt("Pressure rose.", footnotes=[FootnoteRef(label="a")])
    md = _convert(_cnd([para(text)], footnotes=[_note("a")]))
    assert _body(md).startswith("Pressure rose.\n[^a]\n\n")
    assert _footnote_refs(md) == ["a"]


def test_a_footnote_to_no_definition_keeps_its_words_and_its_marker() -> None:
    text = rt("Pressure rose.1", footnotes=[FootnoteRef(label="ghost", text_span=[14, 15])])
    result = MarkdownConverter().convert(_cnd([para(text)]))
    assert _body(result.text) == "Pressure rose.1\n[^ghost]"
    assert any("ghost" in warning for warning in result.warnings)


def test_a_footnote_losing_to_an_overlapping_reference_is_written_once() -> None:
    text = rt("Grille brute en annexe.",
              refs=[NodeRef(label="grid", text_span=[0, 11])],
              footnotes=[FootnoteRef(label="a", text_span=[7, 12])])
    heading = HeadingNode(type="heading", id=uuid4(), level=2, label="grid", text=rt("Grid"),
                          heading_path=["Grid"])
    md = _convert(_cnd([heading, para(text)], footnotes=[_note("a")]))
    body = _body(md)
    assert "[Grille brut](#grid)e en annexe.\n[^a]" in body
    assert _footnote_refs(md) == ["a"]


def test_a_mark_followed_by_a_parenthesis_stays_a_footnote() -> None:
    text = rt("rose1 (see the table)", footnotes=[FootnoteRef(label="a", text_span=[4, 5])])
    md = _convert(_cnd([para(text)], footnotes=[_note("a")]))
    assert _footnote_refs(md) == ["a"]
    md = _convert(_cnd([para(rt("rose1(see)", footnotes=[FootnoteRef(label="a", text_span=[4, 5])]))],
                       footnotes=[_note("a")]))
    assert _footnote_refs(md) == ["a"]
    assert _links(md) == []


def test_a_mark_opening_a_line_never_becomes_a_definition() -> None:
    text = rt("1: the first gloss", footnotes=[FootnoteRef(label="a", text_span=[0, 1])])
    md = _convert(_cnd([para(text)], footnotes=[_note("a")]))
    assert _footnote_refs(md) == ["a"]
    tokens, env = _parse(md)
    assert env["footnotes"]["list"][0]["count"] == 1


def test_a_citation_links_to_its_bibliography_entry() -> None:
    text = rt("Selon Smith et al., la méthode tient.",
              cites=[CiteRef(label="smith", text_span=[6, 18], form="prose", supplement="p. 12")])
    md = _convert(_cnd([para(text)], bibliography=[_entry("smith")]))
    body = _body(md)
    assert body.startswith("Selon [Smith et al.](#smith), la méthode tient.\n\n## Bibliography")
    assert '- <a id="smith"></a>**smith** — smith, A. (2024). A title.' in body
    _assert_every_link_lands(md)


def test_a_citation_without_a_span_keeps_its_pandoc_marker() -> None:
    """The marker line is unchanged (docs/adr/0034): nothing links there,
    so the entry gets no anchor."""
    text = rt("La méthode tient.", cites=[CiteRef(label="smith", supplement="p. 12"),
                                          CiteRef(label="smith", form="prose")])
    md = _convert(_cnd([para(text)], bibliography=[_entry("smith")]))
    assert _body(md).startswith("La méthode tient.\n[@smith, p. 12] @smith\n\n")
    assert _anchor_ids(md) == []
    assert "- **smith** —" in md


def test_a_citation_losing_to_an_overlapping_link_keeps_its_pandoc_marker() -> None:
    text = rt("Selon Smith.", refs=[NodeRef(label="sec", text_span=[0, 11])],
              cites=[CiteRef(label="smith", text_span=[6, 11])])
    heading = HeadingNode(type="heading", id=uuid4(), level=2, label="sec", text=rt("Sec"),
                          heading_path=["Sec"])
    md = _convert(_cnd([heading, para(text)], bibliography=[_entry("smith")]))
    assert "[Selon Smith](#sec).\n[@smith]\n\n" in md
    assert _anchor_ids(md) == ["sec"]
    _assert_every_link_lands(md)


def test_an_entry_linked_once_is_anchored_once() -> None:
    """One placed citation anchors the entry; the span-less one beside it
    keeps its pandoc marker."""
    text = rt("Selon Smith.", cites=[CiteRef(label="smith", text_span=[6, 11]),
                                     CiteRef(label="smith")])
    md = _convert(_cnd([para(text)], bibliography=[_entry("smith")]))
    assert _body(md).startswith("Selon [Smith](#smith).\n[@smith]\n\n")
    assert _anchor_ids(md) == ["smith"]
    _assert_every_link_lands(md)


def test_a_silent_citation_writes_nothing_and_anchors_nothing() -> None:
    text = rt("La méthode tient.", cites=[CiteRef(label="smith", form="none")])
    md = _convert(_cnd([para(text)], bibliography=[_entry("smith")]))
    assert _body(md).startswith("La méthode tient.\n\n## Bibliography")
    assert _anchor_ids(md) == []


def test_an_entry_no_citation_names_gets_no_anchor() -> None:
    text = rt("Selon Smith.", cites=[CiteRef(label="smith", text_span=[6, 11])])
    md = _convert(_cnd([para(text)], bibliography=[_entry("smith"), _entry("other")]))
    assert _anchor_ids(md) == ["smith"]
    assert "- **other** —" in md


def test_text_only_keeps_footnotes_in_place_and_citations_in_pandoc() -> None:
    text = rt("Selon Smith, la note1.",
              cites=[CiteRef(label="smith", text_span=[6, 11])],
              footnotes=[FootnoteRef(label="a", text_span=[20, 21])])
    md = _convert(_cnd([para(text)], footnotes=[_note("a")], bibliography=[_entry("smith")]),
                  text_only=True)
    body = _body(md)
    assert body.startswith("Selon Smith, la note[^a].\n[@smith]\n\n")
    assert "<a id" not in md
    assert _footnote_refs(md) == ["a"]


def test_each_marker_is_written_exactly_once() -> None:
    """In place or on the marker line, never both."""
    text = rt("Selon Smith, voir la note1 et la section.",
              refs=[NodeRef(label="sec", text_span=[33, 40])],
              cites=[CiteRef(label="smith", text_span=[6, 11])],
              footnotes=[FootnoteRef(label="a", text_span=[25, 26])])
    heading = HeadingNode(type="heading", id=uuid4(), level=2, label="sec", text=rt("Sec"),
                          heading_path=["Sec"])
    md = _convert(_cnd([heading, para(text)], footnotes=[_note("a")],
                       bibliography=[_entry("smith")]))
    body = _body(md)
    assert "Selon [Smith](#smith), voir la note[^a] et la [section](#sec).\n\n" in body
    assert _footnote_refs(md) == ["a"]
    assert sorted(href for _, href in _links(md)) == ["#sec", "#smith"]
    _assert_every_link_lands(md)


def test_a_mark_after_an_exclamation_mark_stays_a_footnote() -> None:
    text = rt("It rose!1", footnotes=[FootnoteRef(label="a", text_span=[8, 9])])
    md = _convert(_cnd([para(text)], footnotes=[_note("a")]))
    assert "It rose\\![^a]" in md
    assert _footnote_refs(md) == ["a"]


def test_a_mark_in_a_heading_is_written_in_place() -> None:
    heading = HeadingNode(type="heading", id=uuid4(), level=2, heading_path=["Method"],
                          text=rt("Method1", footnotes=[FootnoteRef(label="a", text_span=[6, 7])]))
    md = _convert(_cnd([heading], footnotes=[_note("a")]))
    assert "## Method[^a]\n" in md
    assert _footnote_refs(md) == ["a"]


# -- printed mark or words ----------------------------------------------


@pytest.mark.parametrize(("value", "span", "label"), [
    ("rose1.", [4, 5], "fn"),       # digits
    ("rose12.", [4, 6], "fn"),
    ("rose*.", [4, 5], "fn"),       # a symbol
    ("rose†.", [4, 5], "fn"),
    ("rose¹.", [4, 5], "fn"),       # superscript characters
    ("roseᵃ.", [4, 5], "fn"),
    ("rose(1).", [4, 7], "fn"),
    ("rosea.", [4, 5], "a"),        # the footnote's label itself
    ("rose1.", [4, 5], "1~2"),      # a restarted counter prints "1"
])
def test_a_printed_mark_is_replaced(value, span, label) -> None:
    text = rt(value, footnotes=[FootnoteRef(label=label, text_span=span)])
    with providing_ref_targets(set(), footnotes={label}):
        out = MarkdownRenderer(escape=True).render_text(text)
    assert out == f"rose[^{markdown_label(label)}]."


@pytest.mark.parametrize(("value", "span"), [
    ("see the note, after", [4, 12]),
    ("see note1, after", [4, 9]),       # a letter: words, not a mark
    ("see a, after", [4, 5]),           # a letter that is not the label
])
def test_words_under_a_footnote_span_stay_and_the_reference_follows(value, span) -> None:
    text = rt(value, footnotes=[FootnoteRef(label="fn", text_span=span)])
    with providing_ref_targets(set(), footnotes={"fn"}):
        out = MarkdownRenderer(escape=True).render_text(text)
    words = value[span[0]:span[1]]
    assert out == f"see {words}[^fn], after"


def test_words_under_a_footnote_span_resolve_in_a_conversion() -> None:
    text = rt("see the note (and more)", footnotes=[FootnoteRef(label="a", text_span=[4, 12])])
    md = _convert(_cnd([para(text)], footnotes=[_note("a")]))
    assert "see the note[^a] (and more)" in md
    assert _footnote_refs(md) == ["a"]
    md = _convert(_cnd([para(rt("see the note(s)", footnotes=[FootnoteRef(label="a", text_span=[4, 12])]))],
                       footnotes=[_note("a")]))
    assert _footnote_refs(md) == ["a"]
    assert _links(md) == []


# -- review round 1 -------------------------------------------------------


def test_a_footnote_over_words_split_by_a_mark_is_written_once() -> None:
    from cnd.core.text import Mark

    text = rt("see the note, after", marks=[Mark(start=0, end=8, kind="strong")],
              footnotes=[FootnoteRef(label="a", text_span=[4, 12])])
    md = _convert(_cnd([para(text)], footnotes=[_note("a")]))
    assert "**see the** note[^a], after" in md
    assert _footnote_refs(md) == ["a"]


def test_a_mark_whose_span_starts_inside_code_is_not_lost() -> None:
    from cnd.core.text import Mark

    text = rt("ab 11 tail", marks=[Mark(start=0, end=4, kind="code")],
              footnotes=[FootnoteRef(label="a", text_span=[3, 5])])
    md = _convert(_cnd([para(text)], footnotes=[_note("a")]))
    assert _body(md).startswith("`ab 1`[^a] tail\n\n## Footnotes")
    assert _footnote_refs(md) == ["a"]


def test_a_mark_wholly_inside_code_goes_to_the_marker_line() -> None:
    from cnd.core.text import Mark

    text = rt("ab 11 tail", marks=[Mark(start=0, end=5, kind="code")],
              footnotes=[FootnoteRef(label="a", text_span=[3, 5])])
    md = _convert(_cnd([para(text)], footnotes=[_note("a")]))
    assert _body(md).startswith("`ab 11` tail\n[^a]\n\n")
    assert _footnote_refs(md) == ["a"]


def test_a_mark_with_surrounding_whitespace_is_a_printed_mark() -> None:
    text = rt("rose 1.", footnotes=[FootnoteRef(label="fn", text_span=[4, 6])])
    with providing_ref_targets(set(), footnotes={"fn"}):
        assert MarkdownRenderer(escape=True).render_text(text) == "rose [^fn]."


def test_a_citation_in_the_bibliography_links_only_to_an_anchored_entry() -> None:
    entry_a = BibEntry(id=uuid4(), label="a", formatted=rt(
        "A. Reprinted in B.", cites=[CiteRef(label="b", text_span=[16, 17])]))
    entry_b = _entry("b")
    text = rt("Selon A.", cites=[CiteRef(label="a", text_span=[6, 7]), CiteRef(label="b")])
    md = _convert(_cnd([para(text)], bibliography=[entry_a, entry_b]))
    assert "- <a id=\"a\"></a>**a** — A. Reprinted in B." in md
    _assert_every_link_lands(md)


# -- review round 2 -------------------------------------------------------


def _render_noted(text: RichText, labels: set[str]) -> tuple[str, list]:
    with providing_ref_targets(set(), footnotes=labels):
        with recording_written_links() as written:
            out = MarkdownRenderer(escape=True).render_text(text)
    return out, written


def test_the_trim_never_steps_into_a_code_mark_ending_in_space() -> None:
    from cnd.core.text import Mark

    text = rt("ab cd  z", marks=[Mark(start=3, end=6, kind="code")],
              footnotes=[FootnoteRef(label="fn", text_span=[0, 7])])
    out, written = _render_noted(text, {"fn"})
    assert out == "ab `cd `[^fn] z"
    assert written == text.footnotes


def test_a_mark_never_replaces_a_code_mark() -> None:
    """A span over code is words: the code and the text stay, and the
    reference follows them once."""
    from cnd.core.text import Mark

    text = rt("x  12.", marks=[Mark(start=2, end=4, kind="code")],
              footnotes=[FootnoteRef(label="fn", text_span=[1, 5])])
    out, written = _render_noted(text, {"fn"})
    assert out == "x ` 1`2[^fn]."
    assert written == text.footnotes


def test_every_footnote_recorded_as_written_appears_exactly_once() -> None:
    """Seeded random texts, marks and spans: a footnote the record notes
    is in the output exactly once, and one it does not note is absent."""
    import random

    from cnd.core.text import Mark

    rng = random.Random(64)
    alphabet = "ab 12*"
    for _ in range(3000):
        value = "".join(rng.choice(alphabet) for _ in range(rng.randint(1, 12)))
        n = len(value)
        marks = []
        for _ in range(rng.randint(0, 3)):
            start = rng.randint(0, n - 1)
            end = rng.randint(start + 1, n)
            marks.append(Mark(start=start, end=end,
                              kind=rng.choice(["code", "math", "strong", "emph", "sup"])))
        # Atoms never overlap one another in a valid text.
        atoms: list[Mark] = []
        for mark in marks:
            if mark.kind in ("code", "math"):
                if any(a.start < mark.end and mark.start < a.end for a in atoms):
                    continue
                atoms.append(mark)
        marks = [m for m in marks if m.kind not in ("code", "math")] + atoms
        notes = []
        for k in range(rng.randint(1, 3)):
            start = rng.randint(0, n)
            end = rng.randint(start, n)
            notes.append(FootnoteRef(label=f"f{k}", text_span=[start, end]))
        text = rt(value, marks=marks, footnotes=notes)
        out, written = _render_noted(text, {note.label for note in notes})
        for note in notes:
            expected = sum(1 for edge in written if edge is note)
            assert expected <= 1
            assert out.count(f"[^{note.label}]") == expected, (value, marks, notes, out)
