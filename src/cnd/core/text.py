"""Rich text: prose with standoff marks and its own link families.

Every slot that holds prose is a ``RichText`` (docs/proposals/0013,
principle 1). Every ``[start, end)`` span — a mark or an edge's
``text_span`` — indexes the ``value`` of the ``RichText`` that holds it,
in Unicode code points (docs/adr/0013). Verbatim content (code, math
source, ``raw``) and metadata stay plain strings.
"""

from typing import Annotated, Literal, Union

from pydantic import Field

from cnd.core.model import ClosedModel


TextSpan = Annotated[list[Annotated[int, Field(ge=0)]], Field(min_length=2, max_length=2)]
"""An edge's ``text_span``: a ``[start, end)`` pair of non-negative
code-point offsets (spec §5, "array of 2 ints", ``0 ≤ start``). The shape
is the schema's (``minItems``/``maxItems`` 2, ``minimum`` 0); the bounds
that depend on the text, ``start ≤ end ≤ len(value)``, are
``validate()``'s (``text-span-out-of-bounds``)."""


class RawSource(ClosedModel):
    """The producer's verbatim source for a node, with its language.

    A bare string dropped the one thing a consumer needs to decide whether
    to attempt a parse: which language the content is in. ``format`` is an
    open string (``"typst"``, ``"latex"``, ``"mathml"``…), never a closed
    enum — a new producer must not require a spec revision.

    ``latex`` is the same formula in LaTeX, on ``math`` only and when
    ``value`` is in another language: what most readers of mathematics
    typeset (docs/proposals/0015).
    """

    format: str
    value: str
    latex: str | None = None

    def as_latex(self) -> str | None:
        """The formula in LaTeX, however it is held; ``None`` when it is
        not."""
        return self.value if self.format.lower() == "latex" else self.latex


class NodeRef(ClosedModel):
    """Forward cross-reference edge to another node.

    An edge is ``{label, text_span?}``: it names its target by label and
    resolves through the CND's label index (docs/adr/0017, superseding the
    ``{id, label}`` form of docs/adr/0002). ``text_span`` marks where the
    reference marker sits in the ``value`` of the ``RichText`` that holds
    the edge, as a ``[start, end)`` pair of Unicode code-point offsets
    (docs/adr/0013).
    """

    label: str
    text_span: TextSpan | None = None


class CiteRef(ClosedModel):
    """Forward citation edge; ``label`` resolves in the CND ``bibliography`` pool."""

    label: str
    text_span: TextSpan | None = None
    form: Literal["normal", "prose", "full", "author", "year", "none"] | None = None
    supplement: str | None = None


class FootnoteRef(ClosedModel):
    """Forward footnote edge; ``label`` resolves in the CND ``footnotes`` pool."""

    label: str
    text_span: TextSpan | None = None


class LinkRef(ClosedModel):
    """Forward hyperlink edge; ``href`` resolves nowhere in the CND.

    The fourth forward family and the only one not keyed by label: a
    hyperlink's target is outside the document by definition, so it admits
    no resolution domain and has no dangling state — a URL is a URL. The
    scheme is a consumer's business (``https:``, ``doi:``, an application
    scheme); the format only carries the string.
    """

    href: str
    text_span: TextSpan | None = None


Edge = Union[NodeRef, CiteRef, FootnoteRef, LinkRef]
"""Any forward edge. Three are label-keyed; ``LinkRef`` is href-keyed."""

KNOWN_MARK_KINDS = frozenset(
    {"strong", "emph", "code", "strike", "sup", "sub", "underline", "highlight", "math"}
)
"""The mark kinds the spec defines. ``Mark.kind`` is an open vocabulary:
any other string is valid, and a consumer that does not know it renders
the covered text unchanged."""

ATOMIC_MARK_KINDS = frozenset({"code", "math"})
"""Verbatim marks: they contain no other mark and no edge span may reach
inside them partially (docs/proposals/0013, Marks rule 4)."""


class Mark(ClosedModel):
    """A standoff span of inline formatting inside a ``RichText.value``.

    ``raw`` is the source of the covered text, used by ``math`` (the
    readable linear form lives in ``value``, the formula here).
    """

    start: int
    end: int
    kind: str
    raw: RawSource | None = None


class RichText(ClosedModel):
    """Prose: a text, its language, its marks and its forward edges.

    An edge belongs to the text in which its marker opens; its owning
    node is the nearest node holding the text. Every list defaults to
    empty and may be omitted, so ``{"value": "…"}`` is a complete text.
    ``lang`` null inherits from the enclosing text, then the node chain,
    then ``doc.lang``.
    """

    value: str
    lang: str | None = None
    marks: list[Mark] = Field(default=[])
    refs: list[NodeRef] = Field(default=[])
    cites: list[CiteRef] = Field(default=[])
    footnotes: list[FootnoteRef] = Field(default=[])
    links: list[LinkRef] = Field(default=[])

    def edges(self) -> list[Edge]:
        """All forward edges of this text: refs, cites, footnotes, links."""
        return [*self.refs, *self.cites, *self.footnotes, *self.links]


class Numbering(ClosedModel):
    """A resolved counter as displayed: ``value`` ("3", "2.1.1", "(1)")
    and the counter word in the document's language (``name``, "Figure").

    Replaces the flat ``number`` + ``counter_label`` pair, so a word
    without a number can no longer be written (docs/proposals/0013).
    """

    value: str
    name: str | None = None
