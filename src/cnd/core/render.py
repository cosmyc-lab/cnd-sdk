"""Node renderers (docs/adr — rendering as an SDK renderer hierarchy).

Nodes are pure data: no node has a rendering method. Rendering a node
to text is done by a ``NodeRenderer`` — one abstract method per node
type plus a single concrete ``render()`` dispatch over the
discriminated union.
``MarkdownRenderer`` is the concrete content renderer; verbosity for
tables/figures is constructor configuration, orthogonal to the format.
Every renderer renders the prose of a node (a ``RichText``) through
``render_text``, which goes through the one inline layer,
``cnd.core.inline``.

"raw" is not a renderer: Pydantic's own ``repr()`` / ``model_dump_json()``
already are the raw representation.

This module is part of the zero-dependency core — it must not import
``rich`` or any other optional extra.
"""

import re
import unicodedata
from abc import ABC, abstractmethod
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import NamedTuple

try:  # Python >= 3.11
    from typing import assert_never
except ImportError:  # pragma: no cover — Python 3.10, via pydantic's typing-extensions
    from typing_extensions import assert_never

from cnd.core.inline import (
    EdgeSuffix,
    EdgeWrap,
    concat_texts,
    render_inline,
    with_whole_mark,
    wrapped_edges,
    written_span,
)
from cnd.core.markdown_escape import (
    escape_block,
    escape_destination,
    escape_inline,
    markdown_label,
)
from cnd.core.node_text import (
    NodeTextMode,
    attr_value,
    cell_plain_text,
    chart_lines,
    chart_rows,
    format_figure_placeholder,
    graph_lines,
    header_row_text,
    header_rows,
    is_inline_cell,
    render_table_markdown,
    row_labels_text,
    structure_text,
    table_node_placeholder,
    table_shape,
    thinned_chart,
    wants_inline_table,
)
from cnd.core.nodes import (
    KNOWN_ADMONITION_KINDS,
    AdmonitionNode,
    Cell,
    ChartNode,
    CndNode,
    CodeNode,
    FigureNode,
    GraphNode,
    HeadingNode,
    ImageNode,
    LayoutNode,
    ListNode,
    MathNode,
    ParagraphNode,
    QuoteNode,
    TableNode,
    TermsNode,
    child_slots,
    texts_of,
)
from cnd.core.text import (
    ATOMIC_MARK_KINDS,
    CiteRef,
    Edge,
    FootnoteRef,
    LinkRef,
    NodeRef,
    Mark,
    RichText,
)
from cnd.core.urls import allowed_link_schemes, is_safe_image_source, is_safe_url

__all__ = [
    "MarkdownRenderer",
    "NodeRenderer",
    "expand_headings",
    "holds_several_blocks",
    "is_recording_links",
    "markdown_anchor",
    "note_written_links",
    "providing_ref_targets",
    "recording_written_links",
]


def _one_line(text: str) -> str:
    """``text`` with every line ending (CR, LF, CRLF) made a space."""
    return text.replace("\r\n", " ").replace("\r", " ").replace("\n", " ")


def _summary_text(node: CndNode) -> str:
    """The plain text of ``node`` for a figure summary: ``blocks_plain_text``
    except that a table's body is left out at any depth (a nested table
    counts as the word ``table``)."""
    if isinstance(node, TableNode):
        return str(node.type)
    if isinstance(node, (GraphNode, ChartNode)):
        return structure_text(node)
    parts = [text.value for text in texts_of(node)]
    if isinstance(node, (CodeNode, MathNode)):
        parts.append(node.text)
    elif isinstance(node, ImageNode) and node.alt:
        parts.append(node.alt)
    for slot in child_slots(node):
        parts.extend(_summary_text(child) for child in slot.nodes)
    return " ".join(part for part in parts if part)


def _unix_newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


_ALT_ESCAPE = re.compile(r"\\(?=[!-/:-@\[-`{-~]|\Z)|[\[\]`<]")


def _escape_alt(alt: str) -> str:
    """Escape ``[``, ``]``, a backtick and ``<``; double a backslash only
    where it would escape something (before ASCII punctuation or at the
    end), as escape_inline does. A code span, an autolink or raw HTML
    binds tighter than the image brackets, so an unescaped backtick or
    ``<`` in the alt could reach into the destination."""
    return _ALT_ESCAPE.sub(lambda m: "\\\\" if m.group() == "\\" else "\\" + m.group(), alt)


_BACKTICK_RUN = re.compile(r"`+")


def _fence_for(text: str) -> str:
    """A backtick fence longer than any backtick run inside ``text``.

    CommonMark closes a fenced block on the first line holding a fence at
    least as long as the opening one, so a fixed three-backtick fence lets
    code that itself contains a fence end the block early.
    """
    longest = max((len(m.group()) for m in _BACKTICK_RUN.finditer(text)), default=0)
    return "`" * max(3, longest + 1)


def _prefixed(lines: list[str], marker: str) -> str:
    """Prefix every line (``"> "``, or ``">"`` on a blank line)."""
    return "\n".join(f"{marker} {line}" if line else marker for line in lines)


def _indented(text: str, first: str, indent: str) -> str:
    """``first`` before the first line, ``indent`` before every other
    non-blank line: how a list item or a definition holds its blocks."""
    lines = text.split("\n")
    head = f"{first}{lines[0]}".rstrip()
    rest = [f"{indent}{line}" if line else "" for line in lines[1:]]
    return "\n".join([head, *rest])


def expand_headings(nodes: list[CndNode]) -> list[CndNode]:
    """``nodes`` with every heading followed by its section, recursively,
    in pre-order.

    A renderer emits only the line of a heading; the converters' body walk
    visits the section under it. A heading nested in a container (a quote,
    an item, a cell, a figure) or held by a footnote is not on that walk,
    so whatever renders the container's or the footnote's blocks renders
    this list instead of the raw children, or the section would be lost.
    """
    out: list[CndNode] = []
    for node in nodes:
        out.append(node)
        if isinstance(node, HeadingNode):
            out.extend(expand_headings(node.children))
    return out


def _in_parentheses(value: str) -> str:
    """The number of a formula as it is printed beside it."""
    return value if value.startswith("(") and value.endswith(")") else f"({value})"


def _is_one_inline_block(nodes: list[CndNode]) -> bool:
    """Whether ``nodes`` is at most one paragraph or image: content a
    tight sibling can follow on the next line. After any other block (a
    quote, a list, a fence) the next line could continue that block, so
    a blank line has to separate them."""
    expanded = expand_headings(nodes)
    return not expanded or (
        len(expanded) == 1 and isinstance(expanded[0], (ParagraphNode, ImageNode))
    )


def holds_several_blocks(nodes: list[CndNode]) -> bool:
    """Whether an item, a cell or a definition holding ``nodes`` needs
    its blocks apart, as a loose list item does.

    A nested list does not count: ``1. Parent`` over a nested list stays
    tight, as in CommonMark (docs/proposals/0013, "Lists and terms hold
    blocks"). A nested list followed by any other block does: tight, the
    block's first line would continue the nested list's last item."""
    expanded = expand_headings(nodes)
    if any(isinstance(node, ListNode) for node in expanded[:-1]):
        return True
    return sum(not isinstance(node, ListNode) for node in expanded) > 1


def _is_loose(blocks_per_item: list[list[CndNode]]) -> bool:
    """A list is tight unless one of its items holds several blocks
    (``holds_several_blocks``)."""
    return any(holds_several_blocks(nodes) for nodes in blocks_per_item)


class NodeRenderer(ABC):
    """Renders any ``CndNode`` to text, one method per node type.

    Subclasses implement every ``render_*`` method and ``render_text``;
    ``render()`` is the concrete entry point that dispatches on the node's
    type. The double lock: the ABC machinery rejects incomplete subclasses
    at runtime, and ``assert_never`` fails exhaustiveness at type-check
    when the union grows.
    """

    def render(self, node: CndNode) -> str:
        """Dispatch ``node`` to its type-specific ``render_*`` method."""
        match node:
            case HeadingNode():
                return self.render_heading(node)
            case ParagraphNode():
                return self.render_paragraph(node)
            case TableNode():
                return self.render_table(node)
            case QuoteNode():
                return self.render_quote(node)
            case CodeNode():
                return self.render_code(node)
            case MathNode():
                return self.render_math(node)
            case FigureNode():
                return self.render_figure(node)
            case ImageNode():
                return self.render_image(node)
            case ListNode():
                return self.render_list(node)
            case TermsNode():
                return self.render_terms(node)
            case AdmonitionNode():
                return self.render_admonition(node)
            case LayoutNode():
                return self.render_layout(node)
            case GraphNode():
                return self.render_graph(node)
            case ChartNode():
                return self.render_chart(node)
            case _:
                assert_never(node)

    @abstractmethod
    def render_text(self, text: RichText) -> str:
        """Render one rich text (a paragraph's text, a caption, a term…)."""

    @abstractmethod
    def render_heading(self, node: HeadingNode) -> str: ...

    @abstractmethod
    def render_paragraph(self, node: ParagraphNode) -> str: ...

    @abstractmethod
    def render_table(self, node: TableNode) -> str: ...

    @abstractmethod
    def render_quote(self, node: QuoteNode) -> str: ...

    @abstractmethod
    def render_code(self, node: CodeNode) -> str: ...

    @abstractmethod
    def render_math(self, node: MathNode) -> str: ...

    @abstractmethod
    def render_figure(self, node: FigureNode) -> str: ...

    @abstractmethod
    def render_image(self, node: ImageNode) -> str: ...

    @abstractmethod
    def render_list(self, node: ListNode) -> str: ...

    @abstractmethod
    def render_terms(self, node: TermsNode) -> str: ...

    @abstractmethod
    def render_admonition(self, node: AdmonitionNode) -> str: ...

    @abstractmethod
    def render_layout(self, node: LayoutNode) -> str: ...

    @abstractmethod
    def render_graph(self, node: GraphNode) -> str: ...

    @abstractmethod
    def render_chart(self, node: ChartNode) -> str: ...


_CLOSING_HASHES = re.compile(r"(?:^|(?<=[ \t]))(#+)[ \t]*$")
_BLANK_LINE = re.compile(r"(?:\r\n|\r|\n)[ \t]*(?:\r\n|\r|\n)")
_LINE_BREAK = re.compile(r"[\r\n]")

_WRITTEN_LINKS: ContextVar[list[Edge] | None] = ContextVar("cnd_written_links", default=None)


@contextmanager
def recording_written_links() -> Iterator[list[Edge]]:
    """A list that collects every edge a renderer writes in place while the
    block is open, in the order written (an edge written twice is there
    twice): the ``links`` edges, and, from a ``MarkdownRenderer`` given
    targets, the ``refs`` and ``cites`` edges written as links to an
    anchor and the ``footnotes`` edges written as ``[^label]``. A
    converter renders one block inside it, then puts every other edge of
    the block on the marker line. The record is per context (thread,
    task), so a shared renderer stays safe."""
    links: list[Edge] = []
    token = _WRITTEN_LINKS.set(links)
    try:
        yield links
    finally:
        _WRITTEN_LINKS.reset(token)


def is_recording_links() -> bool:
    """Whether a ``recording_written_links`` block is open."""
    return _WRITTEN_LINKS.get() is not None


def note_written_links(links: Iterable[Edge]) -> None:
    """Add ``links`` to the open record; nothing when none is open. A
    renderer calls it for the links it has just written inline."""
    record = _WRITTEN_LINKS.get()
    if record is not None:
        record.extend(links)


_ANCHOR_SAFE = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789._:-")


def markdown_anchor(label: str) -> str:
    """The anchor id Markdown output writes for the node or bibliography
    entry labelled ``label``; a link to it is ``#`` followed by the same
    string. Labels are unique across a CND, nodes and pool entries alike
    (spec §2), so two targets never share an anchor.

    ASCII letters, digits and ``._:-`` stay as they are, every other
    character is percent-encoded as UTF-8 (``%`` included), so the id
    holds no character an HTML attribute, a URL fragment or a Markdown
    link destination would read differently. The same string in the id
    and in the link is what a browser matches first. The mapping is
    injective (each character maps to its own escape, a lone surrogate
    included); ``urllib.parse.unquote`` undoes it for any label that is
    valid Unicode.
    """
    return "".join(
        ch if ch in _ANCHOR_SAFE
        else "".join(f"%{byte:02X}" for byte in ch.encode("utf-8", "surrogatepass"))
        for ch in label
    )


class _Targets(NamedTuple):
    """The labels a renderer writes in place, one set per family."""

    refs: frozenset[str]
    cites: frozenset[str]
    footnotes: frozenset[str]


_NO_TARGETS = _Targets(frozenset(), frozenset(), frozenset())

_REF_TARGETS: ContextVar[_Targets | None] = ContextVar("cnd_ref_targets", default=None)


@contextmanager
def providing_ref_targets(
    targets: Iterable[str],
    *,
    citations: Iterable[str] = (),
    footnotes: Iterable[str] = (),
) -> Iterator[None]:
    """While the block is open, a ``MarkdownRenderer`` that escapes free
    text writes in place the edges whose label is in the set of their
    family: a ``refs`` edge whose label is in ``targets`` (in place of the
    ``ref_targets`` it was built with) and a ``cites`` edge whose label is
    in ``citations`` as links to the label's anchor, a ``footnotes`` edge
    whose label is in ``footnotes`` as ``[^label]``. A converter opens it
    for one conversion, with the labels it writes an anchor or a footnote
    definition for, so a renderer passed to it or shared between threads
    is never changed."""
    token = _REF_TARGETS.set(
        _Targets(frozenset(targets), frozenset(citations), frozenset(footnotes))
    )
    try:
        yield
    finally:
        _REF_TARGETS.reset(token)


def _is_printed_mark(covered: str, label: str) -> bool:
    """Whether ``covered``, the text a footnote reference would replace
    (``cnd.core.inline.written_span``: out of any atom, without the
    whitespace around it), is the printed mark rather than words: it
    equals the footnote's label, or it holds no letter and is made only
    of digits, other numbers (``¹``), punctuation and symbols (``*``,
    ``†``, ``(1)``) and superscript characters (``ᵃ``). Markdown output
    replaces a printed mark with ``[^label]`` and writes ``[^label]``
    after words (docs/adr/0034). The caller treats a span that holds a
    ``code`` or ``math`` mark as words, whatever its text: verbatim
    content is never replaced."""
    if not covered:
        return False
    if covered == label:
        return True
    return all(
        unicodedata.category(ch)[0] in "NPS" or unicodedata.decomposition(ch).startswith("<super>")
        for ch in covered
    )


class MarkdownRenderer(NodeRenderer):
    """Render nodes as CommonMark + GFM Markdown text.

    A container renders its nested nodes itself (a list its items' blocks,
    a table its cells', a quote its children), so a caller renders the
    top of a subtree once and never its descendants again.

    ``tables`` and ``figures`` set the verbosity for the two float-like
    node types (docs/proposals/0001):

    - ``"placeholder"`` (default) — a parseable ``[[figure:id ...]]``
      placeholder.
    - ``"inline"`` — always render content (cells / children) as text.
    - ``"auto"`` — defer to the table's ``kind``: inline when
      ``"content"``, placeholder when ``"data"``, unset or unknown (never
      guessed). For a figure, ``auto`` looks at the wrapped tables.

    A ``layout`` is not a table: it is always flattened, cell contents in
    reading order.

    Three further flags default to off:

    - ``escape`` — escape free text (every rich text, image alt aside) so
      it cannot start Markdown syntax. Code and LaTeX math are never escaped.
    - ``heading_numbers`` — prefix each heading with its numbering
      (``name`` and ``value``, escaped under ``escape`` like free text).
    - ``text_only`` — no HTML in the output: ``sup`` and ``sub`` render
      as ``^x`` / ``_x`` (``^(text)`` / ``_(text)`` over several
      characters), ``underline`` and ``highlight`` as plain text, a mark
      Markdown cannot delimit at its position is dropped instead of
      becoming an HTML tag, a table whose cells hold blocks becomes
      linearized rows instead of an HTML table, and a line break in a
      table cell becomes a space instead of ``<br>``.

    ``escape`` and ``heading_numbers`` default to off because plain-text
    consumers (chunk text, embeddings) must not receive backslashes, and
    heading numbers would change their text. ``MarkdownConverter`` turns
    both on.

    ``links`` (off by default, for the same consumers) writes a ``links``
    edge with a ``text_span`` as a Markdown link over the text it spans,
    ``[text](href)``, when its href passes the URL rule
    (``cnd.core.urls.is_safe_url``); ``link_schemes`` adds schemes to that
    rule (``cnd.core.urls.allowed_link_schemes``). Links never nest: of two links
    whose spans overlap, the outer or first one wins, as in HTML. A link
    left out (no usable span, inside a ``code`` or ``math`` atom, losing
    to an overlapping link, a refused href, a text a placeholder holds,
    a caption composed with its counter, a table whose cells hold blocks)
    is written as plain text, and so is one whose words hold a blank
    line, or any line break in a heading, which Markdown would cut.
    ``links`` needs ``escape``: unescaped text could close the link early
    or open another one. Inside ``recording_written_links`` the renderer
    notes every link it writes, so a converter can put every other link on
    the marker line. ``MarkdownConverter`` turns ``links`` on.

    A ``refs`` edge with a ``text_span`` whose label is a reference target
    is written as a link to that label's anchor, ``[text](#anchor)``, the
    anchor being ``markdown_anchor(label)``. The targets are the labels the
    caller writes an anchor for: ``ref_targets`` (none by default), or the
    ones a converter provides for its conversion
    (``providing_ref_targets``). A ``refs`` edge follows the same rules as
    a ``links`` edge (no nesting, no link in an atom or over words a
    Markdown link cannot hold), and the record notes it the same way.
    Writing the anchors is the caller's job; ``MarkdownConverter`` does it.
    Only a renderer that escapes free text and writes HTML links a
    reference: without ``escape`` the text could close the link early, and
    under ``text_only`` there is no anchor to link to, so either writes the
    words plain, even while a converter provides targets. For the same
    reasons, ``ref_targets`` needs ``escape`` and refuses ``text_only``.

    A converter may also provide citation and footnote targets
    (``providing_ref_targets``; docs/adr/0034). A ``cites`` edge whose
    label is a citation target is written as a link to its entry's
    anchor, under the rules of a reference. A ``footnotes`` edge whose
    label is a footnote target replaces the text its span covers with
    ``[^label]`` when that text is the printed mark (``_is_printed_mark``),
    and otherwise keeps the words and writes ``[^label]`` right after them
    (``cnd.core.inline.EdgeSuffix``). Either is written once, even where a
    mark splits the span, over ``cnd.core.inline.written_span`` (out of any
    atom, without surrounding whitespace); a span wholly inside an atom is
    not written and goes to the marker line, and one that holds a ``code``
    or ``math`` mark counts as words, so verbatim text is never replaced. The label goes
    through ``markdown_label``, as the definition's does. A ``(`` or ``:``
    right after it is escaped, so it never becomes a link or a
    definition. Each family links only to
    the labels of its own set. Footnotes need ``escape`` but not HTML, so
    ``text_only`` writes them in place too. The record notes both.

    ``chart_points`` shortens a ``chart`` with more places than that on its
    first axis (``cnd.core.node_text.thinned_chart``), for a reader who pays
    for every line; a line after the chart says how many points it kept.
    Without it every point is written.
    """

    def __init__(
        self,
        *,
        tables: NodeTextMode = "placeholder",
        figures: NodeTextMode = "placeholder",
        escape: bool = False,
        heading_numbers: bool = False,
        text_only: bool = False,
        links: bool = False,
        link_schemes: Iterable[str] = (),
        ref_targets: frozenset[str] = frozenset(),
        chart_points: int | None = None,
    ) -> None:
        self.tables = tables
        self.chart_points = chart_points
        self.figures = figures
        self.escape = escape
        self.heading_numbers = heading_numbers
        self.text_only = text_only
        if links and not escape:
            # Unescaped text could close the link early or open another.
            raise ValueError("links=True needs escape=True")
        if ref_targets and not escape:
            raise ValueError("ref_targets needs escape=True")
        if ref_targets and text_only:
            # The anchor a reference links to is an HTML element.
            raise ValueError("ref_targets link to HTML anchors; they cannot be used with text_only")
        self.links = links
        self.link_schemes = allowed_link_schemes(link_schemes)
        self.ref_targets = frozenset(ref_targets)

    def render_text(self, text: RichText) -> str:
        return self._inline_markdown(text, single_line=False)

    def _inline_markdown(self, text: RichText, *, single_line: bool) -> str:
        """``text`` in Markdown, its links written inline under ``links``.
        ``single_line`` leaves out a link whose words cross a line break
        (a heading ends at one)."""
        targets = self._targets()
        if not self.links and targets == _NO_TARGETS:
            return render_inline(text, "markdown", escape=self.escape, text_only=self.text_only)
        wrap = self._link_wrap_for(text, single_line, targets)
        rendered = render_inline(
            text, "markdown", escape=self.escape, text_only=self.text_only, edge_wrap=wrap
        )
        if is_recording_links():
            note_written_links(
                wrapped_edges(text, wrap, "markdown", text_only=self.text_only)
            )
        return rendered

    def _targets(self) -> _Targets:
        """The labels written in place, per family: the ones a converter
        provides, else ``ref_targets`` for references alone. None without
        ``escape``; under ``text_only``, footnotes only, since a reference
        or a citation links to an HTML anchor and ``[^label]`` is not
        HTML."""
        if not self.escape:
            return _NO_TARGETS
        provided = _REF_TARGETS.get()
        if provided is None:
            provided = _Targets(self.ref_targets, frozenset(), frozenset())
        if self.text_only:
            return _Targets(frozenset(), frozenset(), provided.footnotes)
        return provided

    def _link_wrap_for(self, text: RichText, single_line: bool, targets: _Targets) -> EdgeWrap:
        def wrap(edge: Edge) -> tuple[str, str] | str | EdgeSuffix | None:
            """``[`` and ``](href)`` around the words of a ``links`` edge
            (under ``links``), ``](#anchor)`` for a ``refs`` or a ``cites``
            edge to a target; ``[^label]`` in place of the printed mark of
            a ``footnotes`` edge to a target; ``None`` for a refused href, a
            label with no target in its family, and words a Markdown link
            cannot hold. The destination is escaped so that it parses back
            to the href and stays on its line."""
            if isinstance(edge, FootnoteRef):
                if edge.label not in targets.footnotes:
                    return None
                note = f"[^{markdown_label(edge.label)}]"
                # Judged on exactly the text the reference would replace.
                bounds = written_span(text, edge.text_span)
                if bounds is None:
                    return None
                holds_atom = any(
                    mark.kind in ATOMIC_MARK_KINDS
                    and bounds[0] <= mark.start
                    and mark.end <= bounds[1]
                    for mark in text.marks
                )
                if not holds_atom and _is_printed_mark(
                    text.value[bounds[0] : bounds[1]], edge.label
                ):
                    # A mark is replaced; code or math is never a mark.
                    return note
                # Words, not a mark: they stay, and the reference follows.
                return EdgeSuffix(note)
            if isinstance(edge, LinkRef):
                if not self.links or not is_safe_url(edge.href, self.link_schemes):
                    return None
                after = f"]({escape_destination(edge.href)})"
            elif isinstance(edge, NodeRef):
                if edge.label not in targets.refs:
                    return None
                after = f"](#{markdown_anchor(edge.label)})"
            elif isinstance(edge, CiteRef):
                if edge.label not in targets.cites:
                    return None
                after = f"](#{markdown_anchor(edge.label)})"
            else:
                return None
            span = edge.text_span
            if not span or len(span) != 2:
                return None
            words = text.value[max(span[0], 0) : span[1]]
            if _BLANK_LINE.search(words) or (single_line and _LINE_BREAK.search(words)):
                return None
            return "[", after

        return wrap

    def _plain(self, text: str) -> str:
        """A plain string (a kind, a title, a column header) as Markdown."""
        return escape_block(text) if self.escape else text

    def _quoted(self, value: str) -> str:
        """A placeholder's quoted value as Markdown: escaped under
        ``escape`` so that it cannot become a link, an image or HTML."""
        return escape_inline(value) if self.escape else value

    def _rendered(self, nodes: list[CndNode]) -> list[tuple[CndNode, str]]:
        """Each block of ``nodes`` that renders to something, rendered
        once (a second render would note its links twice)."""
        pairs = [(node, self.render(node).strip("\n")) for node in expand_headings(nodes)]
        return [(node, block) for node, block in pairs if block]

    def _blocks(self, nodes: list[CndNode], separator: str = "\n\n") -> str:
        return separator.join(block for _, block in self._rendered(nodes))

    def _prefixed_blocks(self, nodes: list[CndNode], prefix: str, separator: str = "\n\n") -> str:
        """``nodes`` rendered as blocks behind an inline ``prefix`` (a
        definition's ``: ``, a task item's ``[ ] ``, a row's ``Label: ``).

        The prefix shares the first line with a paragraph or an image. Any
        other first block (a fence, a list, a quote, a table, a heading)
        only parses at the start of a line, so the prefix stands on a line
        of its own and the blocks start on the next one; the caller indents
        that line to the content column like the others.
        """
        rendered = self._rendered(nodes)
        if not rendered:
            return ""
        content = separator.join(block for _, block in rendered)
        if not prefix:
            return content
        if isinstance(rendered[0][0], (ParagraphNode, ImageNode)):
            return f"{prefix}{content}"
        return f"{prefix.rstrip()}\n{content}"

    def render_heading(self, node: HeadingNode) -> str:
        # A heading ends at a line break: fold each one to a space (one
        # character each, so the marks keep their offsets).
        folded = node.text.value.replace("\r", " ").replace("\n", " ")
        text = self._inline_markdown(
            node.text.model_copy(update={"value": folded}), single_line=True
        )
        if self.escape and (m := _CLOSING_HASHES.search(text)):
            # CommonMark drops a closing "#" sequence from an ATX heading.
            text = f"{text[: m.start(1)]}\\{text[m.start(1):]}"
        if self.heading_numbers and node.numbering is not None:
            prefix = " ".join(p for p in (node.numbering.name, node.numbering.value) if p)
            prefix = _one_line(prefix)
            text = f"{escape_inline(prefix) if self.escape else prefix} {text}"
        # Markdown has six heading levels: a deeper one is clamped to the last.
        return f"{'#' * min(node.level, 6)} {text}"

    def render_paragraph(self, node: ParagraphNode) -> str:
        return self.render_text(node.text)

    def render_quote(self, node: QuoteNode) -> str:
        body = _unix_newlines(self._blocks(node.children))
        lines = body.split("\n") if body else []
        if node.attribution is not None:
            attribution = f"— {_unix_newlines(self.render_text(node.attribution))}"
            lines += ["", *attribution.split("\n")] if lines else attribution.split("\n")
        return _prefixed(lines or [""], ">")

    def render_admonition(self, node: AdmonitionNode) -> str:
        """A known kind is a GFM alert (``> [!WARNING]``), its title a bold
        line under the marker. An unknown kind is a quote whose first line
        is the title in bold, or the kind when there is no title."""
        title = (
            self.render_text(with_whole_mark(node.title, "strong"))
            if node.title is not None
            else None
        )
        if node.kind in KNOWN_ADMONITION_KINDS:
            head = [f"[!{node.kind.upper()}]"] + ([title] if title else [])
        else:
            head = [title or self.render_text(with_whole_mark(RichText(value=node.kind), "strong"))]
        body = _unix_newlines(self._blocks(node.children))
        lines = _unix_newlines("\n".join(head)).split("\n")
        if body:
            lines += ["", *body.split("\n")]
        return _prefixed(lines, ">")

    def render_code(self, node: CodeNode) -> str:
        fence = _fence_for(node.text)
        opening = f"{fence}{node.lang or ''}".rstrip()
        # The closing fence goes on a line of its own: a text that already
        # ends in a newline would otherwise gain a blank line in the block.
        text = node.text[:-1] if node.text.endswith("\n") else node.text
        block = f"{opening}\n{text}\n{fence}"
        if node.title:
            title = " ".join(_unix_newlines(node.title).split("\n"))
            return f"{self._plain(title)}\n{block}"
        return block

    def render_math(self, node: MathNode) -> str:
        """A fenced block with the info string ``math``, holding the
        formula's LaTeX (``RawSource.as_latex``) when it has one, else
        ``text``: a ``math`` fence is read as LaTeX, so Typst or any other
        source would display wrongly. The numbering ``value`` follows on
        its own line, in parentheses."""
        latex = node.raw.as_latex() if node.raw is not None else None
        source = node.text if latex is None else latex
        source = source[:-1] if source.endswith("\n") else source
        fence = _fence_for(source)
        block = f"{fence}math\n{source}\n{fence}"
        value = node.numbering.value if node.numbering is not None else ""
        if not value:
            return block
        return f"{block}\n{self._plain(_in_parentheses(value))}"

    def render_image(self, node: ImageNode) -> str:
        """``![alt](path)`` when the path is a safe source
        (``cnd.core.urls.is_safe_image_source``), else the
        ``[[image:id alt="…"]]`` placeholder. A line ending in the alt
        becomes a space, and the destination is escaped so it parses back
        to the checked path: neither can start a block of its own."""
        alt = _one_line(node.alt or "")
        if node.path and is_safe_image_source(node.path):
            return f"![{_escape_alt(alt)}]({escape_destination(node.path)})"
        if alt:
            return f'[[image:{node.id} alt="{self._quoted(attr_value(alt))}"]]'
        return f"[[image:{node.id}]]"

    def render_list(self, node: ListNode) -> str:
        """Bullets or numbers; ``checked`` adds ``[x]``/``[ ]``. An ordered
        item prints its own ``number`` when the producer set one (a list
        that starts at 5, or skips values), else its position. An item's
        blocks start at its content column, so the indent grows with the
        marker (``- `` is 2, ``1. `` is 3, ``10. `` is 4)."""
        loose = _is_loose([item.children for item in node.items])
        separator = "\n\n" if loose else "\n"
        out: list[str] = []
        for index, item in enumerate(node.items, start=1):
            number = item.number if item.number is not None else index
            marker = f"{number}." if node.ordered else "-"
            box = "" if item.checked is None else ("[x] " if item.checked else "[ ] ")
            content = self._prefixed_blocks(item.children, box, "\n\n" if loose else "\n")
            out.append(_indented(content, f"{marker} ", " " * (len(marker) + 1)))
        return separator.join(out)

    def render_terms(self, node: TermsNode) -> str:
        """``**term**`` then ``: definition``; a definition's further
        blocks are indented under it."""
        loose = any(not _is_one_inline_block(item.children) for item in node.items)
        out: list[str] = []
        for item in node.items:
            term = self.render_text(with_whole_mark(item.term, "strong"))
            definition = self._prefixed_blocks(item.children, ": ")
            if definition:
                term = f"{term}\n{_indented(definition, '', '  ')}"
            out.append(term)
        return ("\n\n" if loose else "\n").join(out)

    def render_layout(self, node: LayoutNode) -> str:
        cells = sorted(node.cells, key=lambda cell: (cell.row, cell.col))
        return self._blocks([child for cell in cells for child in cell.children])

    def render_graph(self, node: GraphNode) -> str:
        """One item per edge, then what the edges do not say
        (``graph_lines``); a numbered list when the order carries meaning.
        The blocks a vertex holds stand under its line."""
        items: list[str] = []
        lines = graph_lines(node, self._label, self._plain)
        for index, line in enumerate(lines, start=1):
            is_step = node.ordered and index <= len(node.edges)
            marker = f"{index}. " if is_step else "- "
            blocks = self._blocks(line.children)
            content = f"{line.text}\n\n{blocks}" if blocks else line.text
            items.append(_indented(content, marker, " " * len(marker)))
        steps = len(node.edges) if node.ordered else 0
        groups = ["\n".join(items[:steps]), "\n".join(items[steps:])]
        return "\n\n".join(group for group in groups if group)

    def render_chart(self, node: ChartNode) -> str:
        """A table where the values fit one (``chart_rows``), else the axes
        and one line per series (``chart_lines``), under its title. Past ``chart_points``,
        fewer points (``thinned_chart``) and a line that says so."""
        whole = node
        if self.chart_points is not None:
            node = thinned_chart(node, self.chart_points)
        text = self._chart(node)
        if node is whole:
            return text
        shown, total = (sum(len(s.points) for s in chart.series) for chart in (node, whole))
        return f"{text}\n\n{shown} of {total} points"

    def _chart(self, node: ChartNode) -> str:
        if node.title is not None:
            title, untitled = self._label(node.title), node.model_copy(update={"title": None})
            return "\n\n".join(part for part in (title, self._chart(untitled)) if part)
        rows = chart_rows(node, self._label, self._plain)
        if rows is None:
            return "\n".join(f"- {line}" for line in chart_lines(node, self._label, self._plain))
        out = ["| " + " | ".join(value.replace("|", "\\|") for value in row) + " |" for row in rows]
        out.insert(1, "| " + " | ".join("---" for _ in rows[0]) + " |")
        return "\n".join(out)

    def _label(self, text: RichText) -> str:
        """A short text inside a line: a line break would end the item."""
        folded = text.value.replace("\r", " ").replace("\n", " ")
        return self._inline_markdown(text.model_copy(update={"value": folded}), single_line=True)

    def render_table(self, node: TableNode) -> str:
        if not wants_inline_table(node, self.tables) or not node.cells:
            return table_node_placeholder(node, escape=self._quoted)
        if all(is_inline_cell(cell) for cell in node.cells):
            # Of two cells at one position the grid keeps the last; the
            # other is not rendered, so its links reach the marker line.
            kept = {(cell.row, cell.col): cell for cell in node.cells}

            def cell_text(cell: Cell) -> str:
                return self._gfm_cell(cell) if kept[(cell.row, cell.col)] is cell else ""

            return render_table_markdown(node, cell_text=cell_text, text_only=self.text_only)
        if self.text_only:
            return self._linear_rows(node)
        return self._html_table(node)

    def _gfm_cell(self, cell: Cell) -> str:
        if not cell.children:
            return ""
        child = cell.children[0]
        if not isinstance(child, MathNode):
            return self.render(child)
        # A fence takes lines of its own, so the formula is inline math.
        mark = Mark(start=0, end=len(child.text), kind="math", raw=child.raw)
        formula = self.render_text(RichText(value=child.text, marks=[mark]))
        value = child.numbering.value if child.numbering is not None else ""
        return f"{formula} {self._plain(_in_parentheses(value))}" if value else formula

    def _html_table(self, node: TableNode) -> str:
        """A table whose cells hold blocks, as one HTML block.

        Markdown is not parsed inside an HTML block and a blank line ends
        it, so the cells are rendered as HTML and every newline becomes
        ``&#10;``, which keeps a ``<pre>`` intact. The import is local
        because ``HtmlNodeRenderer`` lives with its converter: moving it
        into the core is a spec §7 decision (see ``cnd.converters.html``).
        """
        from cnd.converters.html import HtmlNodeRenderer

        # No link is written inside the HTML block, and none is recorded:
        # a converter puts every link of the table on its marker line.
        return HtmlNodeRenderer(links=False).render_table(node).replace("\n", "&#10;")

    def _linear_rows(self, node: TableNode) -> str:
        """Under ``text_only``, a table whose cells hold blocks becomes one
        bullet per body row; each cell's blocks follow its column header
        (``Header: …``)."""
        skipped = header_rows(node)
        body = sorted({cell.row for cell in node.cells} - skipped)
        labels: dict[int, str] = {}
        if body and skipped:
            top = min(skipped)
            for cell in node.cells:
                if cell.row == top:
                    for col in range(cell.col, cell.col + max(cell.colspan, 1)):
                        labels[col] = cell_plain_text(cell)
        else:
            body = sorted({cell.row for cell in node.cells})
        rows: list[list[list[CndNode]]] = []
        out: list[str] = []
        for row in body:
            cells = sorted((c for c in node.cells if c.row == row), key=lambda c: c.col)
            rows.append([expand_headings(cell.children) for cell in cells])
            parts: list[str] = []
            for cell in cells:
                label = labels.get(cell.col)
                prefix = f"{self._plain(label)}: " if label else ""
                content = self._prefixed_blocks(cell.children, prefix)
                if not content:
                    continue
                parts.append(content)
            several = any(not _is_one_inline_block(children) for children in rows[-1])
            out.append(_indented(("\n\n" if several else "\n").join(parts), "- ", "  "))
        loose = any(not _is_one_inline_block(children) for cells in rows for children in cells)
        return ("\n\n" if loose else "\n").join(out)

    def render_figure(self, node: FigureNode) -> str:
        wants_inline = self.figures == "inline" or (
            self.figures == "auto"
            and any(
                isinstance(child, TableNode) and child.kind == "content"
                for child in node.children
            )
        )
        if wants_inline and node.children:
            parts = [self.render(child) for child in expand_headings(node.children)]
            parts += self._figure_caption_parts(node)
            return "\n\n".join(part for part in parts if part)
        if wants_inline and node.raw is None and (node.caption or node.numbering):
            # A figure carrying only raw source is unconvertible content: its
            # placeholder must stay, a bare caption would hide that.
            return "\n\n".join(self._figure_caption_parts(node))
        table = self._figure_table(node)
        numbering = node.numbering
        return format_figure_placeholder(
            figure_id=node.id,
            kind=node.kind or self._infer_figure_kind(node),
            caption=node.caption.value if node.caption else None,
            description=node.description.value if node.description else None,
            number=numbering.value if numbering else None,
            counter_label=numbering.name if numbering else None,
            table_kind=table.kind if table else None,
            header_row=header_row_text(table) if table else None,
            shape=table_shape(table) if table else None,
            row_labels=row_labels_text(table) if table else None,
            summary=self._figure_summary(node),
            escape=self._quoted,
        )

    def _figure_caption_parts(self, node: FigureNode) -> list[str]:
        """The caption line (``*Figure 3: caption*``), then the description
        as a paragraph (docs/proposals/0013, "Figures")."""
        # Composing "Figure 3" from its parts is the renderer's job, which is
        # why the format keeps them apart (docs/proposals/0010).
        numbering = node.numbering
        counter = (
            " ".join(p for p in (numbering.name, numbering.value) if p) if numbering else ""
        )
        separator = ": " if counter and node.caption else ""
        # Composing drops the caption's edges; without a counter the
        # caption itself is the title, so its links can be written.
        title = concat_texts(counter, separator, node.caption) if counter else node.caption
        title = title if title is not None else RichText(value="")
        parts: list[str] = []
        if title.value:
            parts.append(self.render_text(with_whole_mark(title, "emph")))
        if node.description is not None:
            parts.append(self.render_text(node.description))
        return parts

    @staticmethod
    def _infer_figure_kind(node: FigureNode) -> str:
        for child in node.children:
            return str(child.type)
        return "figure"

    @staticmethod
    def _figure_table(node: FigureNode) -> TableNode | None:
        tables = [child for child in node.children if isinstance(child, TableNode)]
        return tables[0] if len(tables) == 1 else None

    def _figure_summary(self, node: FigureNode) -> str | None:
        parts = [self._child_summary(child) for child in node.children]
        parts = [part for part in parts if part]
        return "; ".join(parts) if parts else None

    @staticmethod
    def _child_summary(child: CndNode) -> str:
        match child:
            case ImageNode():
                return child.alt or child.path or "image"
            case TableNode():
                return str(child.type)
            case _:
                # Everything but a table's body (docs/proposals/0012): the
                # words of the block, after its label for a code block.
                text = _summary_text(child)
                if isinstance(child, CodeNode):
                    label = f"code ({child.lang})" if child.lang else "code"
                    return f"{label}: {text}" if text else label
                return text or str(child.type)
