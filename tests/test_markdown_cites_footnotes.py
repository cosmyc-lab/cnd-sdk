"""Markdown output writes citations and footnotes where their marks are
(docs/adr/0033): a citation links to an anchor on its bibliography entry,
a footnote's printed mark becomes ``[^label]``."""

from cnd.core.render import MarkdownRenderer, providing_ref_targets, recording_written_links
from cnd.core.text import CiteRef, FootnoteRef, NodeRef, RichText

from factories import rt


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
