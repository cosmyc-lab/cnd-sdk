---
title: Markdown writes citations and footnotes where their marks are
status: accepted
date: 2026-11-28
tags: [converters, markdown, citations, footnotes, anchors]
related: [0031, 0032]
superseded-by: null
---

# ADR 0034 — Markdown writes citations and footnotes where their marks are

## Status
accepted

## Context

ADR 0032 made internal references navigable: a `refs` edge with a usable
`text_span` is written `[text](#anchor)` where its words are. Its decision 5
left `cites` and `footnotes` on the marker line under their block.

That line is still where the two other label-keyed families lose their
place. A producer prints a footnote mark ("Second item.1") and records its
span over the printed "1". The Markdown output kept that "1" in the text and
wrote `[^1]` on a line of its own, after the whole list when the mark sat in
a list item. A reader sees a stray digit and a footnote reference that
belongs to no word. A citation was written in pandoc notation (`[@label]`,
`@label`) on the same line. A pandoc pipeline can process that notation,
but GitHub, VS Code and most previews print it as literal text, and it does
not link to the bibliography the conversion writes.

Spec §5 defines `text_span` as the position of the edge's marker. For a
footnote, the marker is the printed mark. For a citation, it is the printed
citation text ("Smith et al.", "[3]"). Not every producer records the mark,
though: a hand-written CND may put a footnote's span over the words the
note is about ("the note").

## Decision

1. **Footnotes in place.** A `footnotes` edge with a usable `text_span`
   whose label resolves to a footnote is written `[^label]` at its span.
   When the covered text is the printed mark, `[^label]` replaces it, and
   a GFM reader numbers it again. The covered text counts as the printed
   mark when it equals the footnote's label, or when it holds no letter
   and is made only of digits and other numbers (`1`, `¹`), punctuation and
   symbols (`*`, `†`, `(1)`), and superscript characters (`ᵃ`). Any other
   covered text is words: they stay, and `[^label]` follows them right
   after the span, so no word is lost. The label goes through
   `markdown_label`, as the definition's label does, so a label outside
   the GFM label set (`1~2` from a restarted counter) still resolves.
   The definitions stay where they were, in the footnotes section.
2. **Citations link to their entry.** A `cites` edge with a usable
   `text_span` whose label resolves to a bibliography entry is written
   `[text](#anchor)` over the text it spans, as a reference is. The
   bibliography item of an entry that a citation in the body or the notes
   links to in place opens with `<a id="anchor"></a>`, where the anchor is
   `markdown_anchor(label)`; no other entry gets one. A citation inside an
   entry's own text links only to an entry that has its anchor. So every
   anchor is linked to, and every link lands. Labels are unique across
   nodes and pool entries (spec §2), and `markdown_anchor` is injective,
   so an entry's anchor never meets a node's. A citation written in place
   keeps its printed words and drops its `supplement`, which the printed
   words already carry.
3. **Two citation forms.** In place, a citation is the link of decision 2
   over its printed words, whatever its `form`. A citation that cannot be
   placed (no span, inside an atom, losing to an overlapping edge, a
   text-only conversion, an unresolved label) keeps the marker it had
   before, pandoc's `[@label]` (`[@label, supplement]`), or `@label` for
   the prose, author and year forms, on the marker line. A pandoc
   pipeline that read those markers keeps reading them. A silent citation
   (`form: "none"`) writes nothing.
4. **The same inline rules.** Both families go through the inline layer
   used for links and references. Edges never nest: of two overlapping
   edges, the outer or first one wins, and the other goes to the marker
   line. No edge is placed inside a `code` or `math` atom. The inline layer
   gains two forms for this: an edge wrap may return one string in place
   of the covered text, or an `EdgeSuffix` written after it. Either is
   written exactly once, even where a crossing mark splits the span, over
   `written_span`: the span moved out of any `code` or `math` atom it
   starts or ends inside (the atom stays whole) and trimmed of the
   whitespace around it, a trim that never steps into an atom. The
   printed-mark test of decision 1 judges that same text, so `" 1"` is a
   mark; a span that holds a `code` or `math` mark is words, so verbatim
   text is never replaced. A span left empty (wholly inside an
   atom) is not written, and its edge goes to the marker line: an edge is
   recorded as written only when it was. Under `escape`, a `(` or `:`
   right after a piece ending in `]` is escaped, so `[^1](…)` never reads
   as a link and `[^1]:` at the start of a line never reads as a
   definition.
5. **Who writes them.** The converter hands the renderer the bibliography
   and footnote labels with the reference targets, one set per family
   (`providing_ref_targets(targets, citations=…, footnotes=…)`). A label
   links only in its own family. Only a `MarkdownRenderer` that escapes
   free text writes these edges in place. A bare renderer (chunk text,
   embeddings) is unchanged. A text-only conversion writes footnotes in
   place, since `[^label]` is not HTML, but no citation, since its anchor
   is HTML.
6. The marker line stays for every edge the renderer could not place.
   The written-edges record (`recording_written_links`) stays too: it is
   how the converter knows which edges were placed, now in all four
   families, so that each marker is written exactly once.

This decision replaces ADR 0032 decision 5.

## Consequences

- The default Markdown conversion changes for every document with a
  footnote or a citation that has a span. HTML and plain output do not
  change.
- When a footnote span covers words rather than a printed mark, the words
  stay and the reference follows them. The SDK's hand-written fixtures are
  such a case ("the note[^fn-detail]", "nominales[^fn-unit]"). A mark made
  of letters other than the label ("a" for a footnote labelled `fn-1`) is
  read as words, so its letters stay beside the reference.
- A citation's span that is off by a few characters becomes a visibly
  misplaced link (`[la struct](#…)ure`). It used to be invisible on the
  marker line. Fixing the span is the producer's job.
- A consumer that parsed the pandoc citations in the Markdown output now
  finds them only for citations that could not be placed; a placed one is
  a link to its entry. This is an SDK minor release (semver-zero). The
  CND format, schema and hashes do not change.
