"""cnd -> markdown: a whole ``Cnd`` as one complete ``.md`` document.

Target 1 of docs/proposals/0007, built directly on
``cnd.core.render.MarkdownRenderer``.
"""

import re
from collections import Counter
from collections.abc import Iterable

from cnd.core.cnd import BibEntry, Cnd, DocMetadata, Footnote
from cnd.core.markdown_escape import (
    escape_block,
    escape_destination,
    escape_inline,
    markdown_label,
)
from cnd.core.nodes import CndNode, HeadingNode, ParagraphNode, child_slots, edges_of
from cnd.core.render import (
    MarkdownRenderer,
    NodeRenderer,
    expand_headings,
    markdown_anchor,
    providing_ref_targets,
    recording_written_links,
)
from cnd.core.text import CiteRef, Edge, FootnoteRef, LinkRef, NodeRef, RichText
from cnd.core.urls import allowed_link_schemes, is_safe_url

from cnd.converters.base import (
    CndConverter,
    ConversionResult,
    ResolvedMarker,
    format_date,
    iter_body,
    resolve_markers,
)

__all__ = ["MarkdownConverter", "format_bib_entry", "markdown_label"]


def _label_text(label: str) -> str:
    """A mapped label where Markdown parses inline syntax (a ref or cite
    marker, the bibliography): an ``_`` cannot open emphasis there."""
    return escape_inline(markdown_label(label))


def format_bib_entry(entry: BibEntry) -> tuple[RichText, str | None]:
    """The reference text for ``entry``, plus a warning when composed.

    The caller renders the returned ``RichText`` in its own dialect
    (``NodeRenderer.render_text``), which is how a journal title set in
    italics stays italic.

    **This is not a citation-style implementation.** ``formatted`` — the
    reference as it was displayed in the built document, produced by
    whatever style engine the producer ran — is preferred whenever it is
    present, and is returned verbatim, marks included.

    Since CND 0.3.0 ``formatted`` is nullable: a hand author or a
    markdown producer has no style engine and emits structured fields
    only. For that case this composes a deliberately minimal string from
    the lifted fields (``authors``, ``year``, ``title``, ``container``,
    ``doi``, ``url``) joined with ``". "``. It follows **no** citation
    style — not APA, not Chicago, not CSL — it makes no attempt to, and
    the ``fields`` blob (a full Hayagriva-style entry, say) is not read
    at all. Turning structured fields into a styled reference is a style
    engine's job and is out of scope for the SDK (docs/proposals/0007).
    Callers who need real styling must run one and set ``formatted``.
    """
    if entry.formatted is not None and entry.formatted.value:
        return entry.formatted, None
    parts: list[str] = []
    if entry.authors:
        parts.append(", ".join(entry.authors))
    if entry.year is not None:
        parts.append(f"({entry.year})")
    if entry.title:
        parts.append(entry.title)
    if entry.container:
        parts.append(entry.container)
    if entry.doi:
        parts.append(f"doi:{entry.doi}")
    if entry.url:
        parts.append(entry.url)
    warning = (
        f"bibliography entry {entry.label!r} has no 'formatted' string; "
        f"composed a minimal unstyled reference from the lifted fields"
    )
    if not parts:
        return RichText(value=entry.label), warning
    return RichText(value=". ".join(parts)), warning


class MarkdownConverter(CndConverter):
    """Convert a whole ``Cnd`` into one standalone Markdown document.

    Output shape, all of it **non-normative** (spec §7):

    - YAML front matter from ``cnd.doc`` (title, authors, date, keywords,
      description, lang, status, version, and ``extra`` as a mapping)
      plus ``cnd_version`` and ``built_at``.
    - The body, assembled by walking the tree in reading order and
      delegating each block to the injected ``NodeRenderer``. A container
      (figure, list, table, quote…) renders once, from the container
      node; only headings are descended into.
    - A footnotes section (``[^label]: …``, further blocks indented four
      spaces) and a bibliography section, both emitted from the pools in
      pool order — pools are out of tree and out of reading order
      (spec §8). Footnote blocks and references go through the renderer,
      like the body.
    - ``links`` edges written where their words are: the default
      renderer writes a link with a usable ``text_span`` as
      ``[text](href)`` over the text it spans, as the HTML converter
      writes an anchor (docs/adr/0031).
    - Internal references kept navigable (docs/adr/0032): a ``refs``
      edge whose label resolves to a node is written ``[text](#anchor)``
      over the text it spans, and every node such a reference names
      carries ``<a id="anchor"></a>``,
      inside its heading line after the ``#``s, at the start of its
      paragraph, or on a line of its own before any other block (a node
      nested in a container is anchored at that container's block). The
      anchor is ``cnd.core.render.markdown_anchor(label)``. A reference
      without a usable span is ``[label](#anchor)`` on the marker line;
      one whose label resolves to nothing keeps its ``[label]``. A
      text-only conversion writes no anchor (it is HTML), so every
      reference there keeps its ``[label]`` on the marker line.
    - Citations and footnotes where their marks are (docs/adr/0034): a
      ``cites`` edge whose label resolves to a bibliography entry is
      written ``[text](#anchor)`` over the text it spans, and the entry
      it names opens with ``<a id="anchor"></a>`` in the bibliography; a
      ``footnotes`` edge whose label resolves to a footnote replaces the
      printed mark its span covers with ``[^label]`` (text equal to the
      label, or made of digits, punctuation, symbols and superscript
      characters with no letter), or writes ``[^label]`` right after the
      words it covers when they are not a mark; it resolves to the
      definition under the same ``markdown_label``. Only an entry a
      citation links to in place gets an anchor. A silent citation
      writes nothing. A text-only conversion still writes footnotes in
      place (``[^label]`` is not HTML), but no citation.
    - Per-block markers appended on their own line under each block, for
      every edge of a text in the block that the renderer did not write
      in place (``cnd.core.render.recording_written_links``): no usable
      span, inside a ``code`` or ``math`` atom, losing to an overlapping
      edge, or a label with no target. ``[label](#anchor)`` (or
      ``[label]``, see above) for ``refs``; pandoc-style ``[@label]`` /
      ``@label`` for ``cites``; ``[^label]`` for ``footnotes``; and
      ``[href](href)`` for ``links``
      — the href is the only text a ``LinkRef`` carries, so it stands in
      for the display text a Markdown link normally has. An href the URL
      rule refuses (``cnd.core.urls.is_safe_url``: ``http``, ``https``,
      ``mailto``, and the schemes the renderer allows) is written as
      plain text, never as a link, inline as on the marker line. A line
      ending in an href becomes a space in the marker's text and is
      percent-encoded in its destination, so the marker stays on its
      line. Every label (markers, footnote definitions, bibliography)
      goes through ``markdown_label``, and a cite supplement is escaped.
      Markers are ordered text by text, then by ``text_span`` where one
      exists, then by family (spec §8).

    The default renderer is ``MarkdownRenderer(tables="inline",
    figures="inline", escape=True, heading_numbers=True, links=True)``: a standalone
    document wants its content, not the ``[[figure:…]]`` placeholders
    that serve chunking pipelines. It escapes free text so that a
    Markdown parser reads the structure the CND has and not structure
    the prose happens to spell; code and math are emitted verbatim. It
    keeps heading numbering as a prefix on the heading line.
    ``text_only=True`` makes it a Markdown output with no HTML at all
    (see ``MarkdownRenderer``); ``link_schemes`` adds schemes the links
    may use (``cnd.core.urls.allowed_link_schemes``). Inject another
    renderer to change any of that; ``text_only`` and ``link_schemes``
    then belong to the renderer you inject. Whatever the renderer, the
    conversion writes the anchors and hands the renderer its targets
    (``cnd.core.render.providing_ref_targets``), unless the renderer has
    ``text_only`` set, in which case only the footnotes are handed. A
    ``MarkdownRenderer`` that escapes free text writes the references,
    citations and footnotes in place; any other renderer leaves them to
    the marker line.

    **Irreducibly dropped** — properties of Markdown as a target, the
    same for every document (docs/proposals/0007):

    - ``text_span`` of an edge that is not written in place — those
      markers are appended under the block, not spliced into the text at
      their standoff offsets, so marker *position* inside a text is lost.
      Their relative order is preserved.
    - A footnote's printed mark, which ``[^label]`` replaces (a GFM
      reader numbers it again).
    - ``CiteRef.form`` and ``CiteRef.supplement`` of a citation written
      in place: it keeps its printed words, which carry both; on the
      marker line only the ``none`` (silent
      citation) and prose-vs-bracketed distinctions survive, and
      ``full``, ``author`` and ``year`` collapse into their neighbours.
    - ``state_metadata`` on every node, and ``NodeLocation.page``:
      Markdown has no page model and no place for producer state.
    - Node ``id``, and the ``label`` of a node no reference names:
      Markdown has no element identity. A referenced node's label
      survives as an HTML anchor (not in a text-only conversion, where
      references degrade to plain bracketed labels).
    - ``RawSource`` (``raw`` on math, figure and a ``math`` mark) and
      ``BibEntry.fields``: the producer's verbatim source and the full
      structured bibliography entry have no Markdown target, except that
      a ``math`` mark renders its source between ``$`` and a ``math``
      block its LaTeX source in a ``math`` fence.
    - Whatever the injected renderer itself drops.

    This conversion does **not** round-trip. Nothing reconstructs a CND
    from the Markdown it produces.
    """

    extension = "md"
    media_type = "text/markdown"

    def __init__(
        self,
        renderer: NodeRenderer | None = None,
        *,
        text_only: bool = False,
        link_schemes: Iterable[str] = (),
        footnotes_title: str = "Footnotes",
        bibliography_title: str = "Bibliography",
    ) -> None:
        schemes = allowed_link_schemes(link_schemes)
        if renderer is not None and text_only:
            raise ValueError("text_only shapes the default renderer; set it on the renderer you inject")
        if renderer is not None and schemes:
            raise ValueError(
                "link_schemes shapes the default renderer; set it on the renderer you inject"
            )
        if renderer is None:
            # Passed only when set, so a subclass overriding the 0.9
            # ``default_renderer(text_only=...)`` keeps working.
            options: dict[str, object] = {"link_schemes": schemes} if schemes else {}
            renderer = self.default_renderer(text_only=text_only, **options)
        super().__init__(renderer)
        self.footnotes_title = footnotes_title
        self.bibliography_title = bibliography_title

    @classmethod
    def default_renderer(
        cls,
        *,
        text_only: bool = False,
        link_schemes: Iterable[str] = (),
    ) -> NodeRenderer:
        return MarkdownRenderer(
            tables="inline",
            figures="inline",
            escape=True,
            heading_numbers=True,
            text_only=text_only,
            links=True,
            link_schemes=link_schemes,
        )

    def convert(self, cnd: Cnd) -> ConversionResult:
        # The whole conversion runs in a record of its own: a text rendered
        # outside any block (the bibliography) never notes its links into a
        # record a caller opened around this conversion. The reference
        # targets are this conversion's too, handed to the renderer for its
        # duration without changing it. A text-only output has no HTML, so
        # no anchor for a reference to link to.
        # The same goes for a citation and its bibliography entry; a
        # footnote reference needs no HTML, only its definition.
        text_only = getattr(self.renderer, "text_only", False)
        targets = frozenset() if text_only else _ref_targets(cnd)
        citations = frozenset() if text_only else _cite_targets(cnd)
        notes = _footnote_targets(cnd)
        with recording_written_links(), providing_ref_targets(
            targets, citations=citations, footnotes=notes
        ):
            return self._convert(cnd, targets, notes)

    def _convert(
        self,
        cnd: Cnd,
        targets: frozenset[str] = frozenset(),
        notes: frozenset[str] = frozenset(),
    ) -> ConversionResult:
        warnings: list[str] = []
        # The labels of the citations the renderer links in place, gathered
        # block by block: the bibliography anchors exactly these entries.
        cited: set[str] = set()
        body = self._body(cnd, warnings, targets, cited)
        footnotes = self._footnotes_section(cnd, warnings, targets, cited)
        # A citation inside an entry's own text links only to an entry
        # that has its anchor: the ones the body and the notes link to.
        with providing_ref_targets(targets, citations=cited, footnotes=notes):
            bibliography = self._bibliography_section(cnd, warnings, cited)
        sections = [self._front_matter(cnd), body, footnotes, bibliography]
        text = "\n\n".join(section for section in sections if section)
        return ConversionResult(text=text + "\n", warnings=tuple(warnings))

    # -- front matter ---------------------------------------------------

    def _front_matter(self, cnd: Cnd) -> str:
        doc: DocMetadata = cnd.doc
        lines = ["---", f"title: {_yaml_scalar(doc.title)}"]
        if doc.authors:
            lines.append("authors:")
            lines.extend(f"  - {_yaml_scalar(author)}" for author in doc.authors)
        if doc.date is not None:
            lines.append(f"date: {format_date(doc.date)}")
        if doc.keywords:
            lines.append("keywords:")
            lines.extend(f"  - {_yaml_scalar(keyword)}" for keyword in doc.keywords)
        if doc.description:
            lines.append(f"description: {_yaml_scalar(doc.description)}")
        if doc.lang:
            lines.append(f"lang: {_yaml_scalar(doc.lang)}")
        if doc.status:
            lines.append(f"status: {_yaml_scalar(doc.status)}")
        if doc.version:
            lines.append(f"version: {_yaml_scalar(doc.version)}")
        if doc.extra:
            lines.append("extra:")
            lines.extend(
                f"  {_yaml_scalar(key)}: {_yaml_scalar(value)}"
                for key, value in doc.extra.items()
            )
        lines.append(f"cnd_version: {_yaml_scalar(cnd.cnd_version)}")
        lines.append(f"built_at: {_yaml_scalar(cnd.built_at.isoformat())}")
        lines.append("---")
        return "\n".join(lines)

    # -- body -----------------------------------------------------------

    def _body(
        self,
        cnd: Cnd,
        warnings: list[str],
        targets: frozenset[str] = frozenset(),
        cited: set[str] | None = None,
    ) -> str:
        blocks = [
            self._block(cnd, visit.node, warnings, targets, cited) for visit in iter_body(cnd)
        ]
        return "\n\n".join(block for block in blocks if block)

    def _block(
        self,
        cnd: Cnd,
        node: CndNode,
        warnings: list[str],
        targets: frozenset[str] = frozenset(),
        cited: set[str] | None = None,
    ) -> str:
        """One block, the anchors of the reference targets it renders, and,
        on its own line under it, its markers."""
        with recording_written_links() as written:
            rendered = self.renderer.render(node).strip()
        anchors = "".join(
            f'<a id="{markdown_anchor(label)}"></a>'
            for label in _target_labels(cnd, node, targets)
        )
        if anchors:
            rendered = _with_anchors(node, rendered, anchors)
        if cited is not None:
            cited.update(edge.label for edge in written if isinstance(edge, CiteRef))
        markers = self._marker_line(cnd, node, warnings, written, targets)
        if markers and rendered:
            # Only a paragraph or a heading takes its markers on the next
            # line. Under any other block (list, table, quote, admonition,
            # figure, code, math) a bare next line would read as a table
            # row or a lazy continuation, so a blank line separates them.
            tight = isinstance(node, (ParagraphNode, HeadingNode))
            return f"{rendered}{chr(10) if tight else chr(10) * 2}{markers}"
        return markers or rendered

    def _marker_line(
        self,
        cnd: Cnd,
        node: CndNode,
        warnings: list[str],
        written: list[Edge],
        targets: frozenset[str] = frozenset(),
    ) -> str:
        """The markers of the block the renderer has just rendered. An edge
        the renderer noted as written in place (``written``, from
        ``cnd.core.render.recording_written_links``) is left out, once per
        time it was written; every other one is here."""
        pending = Counter(id(link) for link in written)
        schemes = getattr(self.renderer, "link_schemes", frozenset())
        rendered: list[str] = []
        for marker in resolve_markers(cnd, node, warnings):
            if pending[id(marker.link)] > 0:
                pending[id(marker.link)] -= 1
                continue
            rendered.append(self._marker(marker, schemes, targets))
        return " ".join(part for part in rendered if part)

    @staticmethod
    def _marker(
        marker: ResolvedMarker,
        schemes: frozenset[str] = frozenset(),
        targets: frozenset[str] = frozenset(),
    ) -> str:
        if marker.family == "refs":
            if marker.label in targets:
                text = escape_inline(_single_line(marker.label))
                return f"[{text}](#{markdown_anchor(marker.label)})"
            return f"[{_label_text(marker.label)}]"
        if marker.family == "footnotes":
            return f"[^{markdown_label(marker.label)}]"
        if marker.family == "links":
            href = marker.link.href
            # A line ending would let the rest of the href start a block.
            text = _single_line(href)
            if not is_safe_url(href, schemes):
                return escape_block(text)
            return f"[{escape_inline(text)}]({escape_destination(href)})"
        # A citation the renderer could not place keeps the pandoc notation
        # (docs/adr/0034); a silent one writes nothing.
        form = getattr(marker.link, "form", None)
        supplement = getattr(marker.link, "supplement", None)
        if supplement:
            supplement = escape_inline(_single_line(supplement))
        if form == "none":
            return ""
        if form in ("prose", "author", "year"):
            base = f"@{_label_text(marker.label)}"
            return f"{base} [{supplement}]" if supplement else base
        inner = f"@{_label_text(marker.label)}"
        if supplement:
            inner = f"{inner}, {supplement}"
        return f"[{inner}]"

    # -- pools ----------------------------------------------------------

    def _footnotes_section(
        self,
        cnd: Cnd,
        warnings: list[str],
        targets: frozenset[str] = frozenset(),
        cited: set[str] | None = None,
    ) -> str:
        if not cnd.footnotes:
            return ""
        lines = [f"## {self.footnotes_title}", ""]
        lines.extend(
            self._footnote_definition(cnd, note, warnings, targets, cited)
            for note in cnd.footnotes
        )
        return "\n".join(lines)

    def _footnote_definition(
        self,
        cnd: Cnd,
        note: Footnote,
        warnings: list[str],
        targets: frozenset[str] = frozenset(),
        cited: set[str] | None = None,
    ) -> str:
        """``[^label]: first block``; every further line is indented four
        spaces, so several blocks stay inside the one footnote. The label
        goes through ``markdown_label``, as the marker's does."""
        blocks = [
            self._block(cnd, child, warnings, targets, cited)
            for child in expand_headings(note.children)
        ]
        body = "\n\n".join(block for block in blocks if block)
        lines = body.split("\n")
        rest = [f"    {line}" if line else "" for line in lines[1:]]
        return "\n".join([f"[^{markdown_label(note.label)}]: {lines[0]}".rstrip(), *rest])

    def _bibliography_section(
        self, cnd: Cnd, warnings: list[str], cited: Iterable[str] = ()
    ) -> str:
        """One item per entry; an entry a citation links to in place
        (``cited``) opens with its anchor, once, on the entry
        ``Cnd.resolve`` returns for the label."""
        cited = frozenset(cited)
        if not cnd.bibliography:
            return ""
        lines = [f"## {self.bibliography_title}", ""]
        for entry in cnd.bibliography:
            reference, warning = format_bib_entry(entry)
            if warning:
                warnings.append(warning)
            anchor = (
                f'<a id="{markdown_anchor(entry.label)}"></a>'
                if entry.label in cited and cnd.resolve(entry.label) is entry
                else ""
            )
            lines.append(
                f"- {anchor}**{_label_text(entry.label)}** — "
                f"{self.renderer.render_text(reference)}"
            )
        return "\n".join(lines)


def _ref_targets(cnd: Cnd) -> frozenset[str]:
    """The labels a ``refs`` edge of the document names and that resolve to
    a node (not a pool entry): the labels that get an anchor, and the only
    ones a reference links to, so every such link lands."""
    named = {
        edge.label
        for visit in cnd.iter_all()
        for edge in edges_of(visit.node)
        if isinstance(edge, NodeRef)
    }
    return frozenset(
        label
        for label in named
        if (target := cnd.resolve(label)) is not None
        and not isinstance(target, (BibEntry, Footnote))
    )


def _cite_targets(cnd: Cnd) -> frozenset[str]:
    """The labels a ``cites`` edge that writes something (not a silent
    citation) names and that resolve to a bibliography entry: the only ones
    a citation may link to. An entry gets its anchor once a citation does
    link to it in place."""
    named = {
        edge.label
        for visit in cnd.iter_all()
        for edge in edges_of(visit.node)
        if isinstance(edge, CiteRef) and edge.form != "none"
    }
    return frozenset(label for label in named if isinstance(cnd.resolve(label), BibEntry))


def _footnote_targets(cnd: Cnd) -> frozenset[str]:
    """The labels a ``footnotes`` edge names that resolve to a footnote: the
    references that can be written in place, since a definition follows."""
    named = {
        edge.label
        for visit in cnd.iter_all()
        for edge in edges_of(visit.node)
        if isinstance(edge, FootnoteRef)
    }
    return frozenset(label for label in named if isinstance(cnd.resolve(label), Footnote))


def _target_labels(cnd: Cnd, node: CndNode, targets: frozenset[str]) -> list[str]:
    """The target labels of ``node`` and of every node its block renders,
    in reading order (the walk of ``cnd.converters.base.marker_texts``):
    the section of the block's own heading is made of blocks of their own,
    but any other container renders everything nested in it itself, a
    nested heading's section included, so a nested target is anchored at
    the block that holds it. A label counts only on the node
    ``Cnd.resolve`` returns for it, so an id is written once, where a
    reference resolves, even in a CND that repeats a label."""
    if not targets:
        return []
    labels = [node.label] if _is_anchored(cnd, node, targets) else []
    if not isinstance(node, HeadingNode):
        labels.extend(_nested_target_labels(cnd, node, targets))
    return labels


def _nested_target_labels(cnd: Cnd, node: CndNode, targets: frozenset[str]) -> list[str]:
    labels: list[str] = []
    for slot in child_slots(node):
        for child in slot.nodes:
            if _is_anchored(cnd, child, targets):
                labels.append(child.label)
            labels.extend(_nested_target_labels(cnd, child, targets))
    return labels


def _is_anchored(cnd: Cnd, node: CndNode, targets: frozenset[str]) -> bool:
    return node.label in targets and cnd.resolve(node.label) is node


_HEADING_START = re.compile(r"#{1,6}(?:[ \t]+|$)")


def _with_anchors(node: CndNode, rendered: str, anchors: str) -> str:
    """``rendered`` carrying ``anchors``: inside a heading line after its
    ``#``s, at the start of a paragraph, on a line of its own before any
    other block (a table, a list or a fence must start its line)."""
    if isinstance(node, HeadingNode) and (m := _HEADING_START.match(rendered)):
        return f"{rendered[: m.end()].rstrip()} {anchors}{rendered[m.end():]}"
    if isinstance(node, ParagraphNode) and rendered:
        return f"{anchors}{rendered}"
    return f"{anchors}\n\n{rendered}" if rendered else anchors


def _single_line(text: str) -> str:
    """``text`` with every line ending (CR, LF, CRLF) made a space."""
    return text.replace("\r\n", " ").replace("\r", " ").replace("\n", " ")


def _yaml_scalar(value: str) -> str:
    """Always-quoted YAML double-quoted scalar.

    Quoting unconditionally sidesteps the whole plain-scalar minefield
    (leading ``@``, a colon, ``yes``/``no``) without pulling in a YAML
    library — the SDK's dependency floor is deliberate. Every control
    character and Unicode line break is written as an escape.
    """
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    escaped = escaped.replace("\n", "\\n").replace("\r", "\\r").replace("\t", "\\t")
    escaped = _YAML_UNPRINTABLE.sub(lambda m: f"\\u{ord(m.group()):04x}", escaped)
    return f'"{escaped}"'


_YAML_UNPRINTABLE = re.compile(
    "[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\u2028\u2029\ud800-\udfff\ufffe\uffff]"
)
"""What YAML forbids or reads as a line break inside a scalar: the C0
controls other than tab and the two newlines (escaped by name), DEL,
the C1 controls (NEL among them), the Unicode line and paragraph
separators, lone surrogates (no UTF-8 file can hold one) and the two
noncharacters U+FFFE and U+FFFF."""
