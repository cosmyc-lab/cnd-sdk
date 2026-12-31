"""Shared text-rendering plumbing used by ``cnd.core.render`` renderers."""

from collections import Counter
from collections.abc import Callable, Iterable
from operator import itemgetter
from typing import Literal, NamedTuple
from uuid import UUID

from cnd.core.nodes import (
    Cell,
    ChartAxis,
    ChartNode,
    CndNode,
    CodeNode,
    GraphNode,
    GraphVertex,
    ImageNode,
    MathNode,
    ParagraphNode,
    TableNode,
    child_slots,
    texts_of,
)
from cnd.core.text import RichText

# docs/proposals/0001-configurable-table-figure-rendering.md.
# "placeholder" is the default everywhere: always the parseable placeholder,
# regardless of content. "inline" always renders the content as text
# instead. "auto" defers to the table's ``kind`` (docs/proposals/0013):
# inline for "content"; "data", None and any unknown kind resolve to
# "placeholder" rather than being guessed.
NodeTextMode = Literal["placeholder", "inline", "auto"]


def wants_inline_table(node: TableNode, mode: NodeTextMode) -> bool:
    """Whether ``mode`` renders this table's cells rather than a placeholder."""
    return mode == "inline" or (mode == "auto" and node.kind == "content")


def format_figure_placeholder(
    *,
    figure_id: UUID,
    kind: str,
    caption: str | None = None,
    number: str | None = None,
    header_row: str | None = None,
    summary: str | None = None,
    counter_label: str | None = None,
    shape: tuple[int, int] | None = None,
    row_labels: str | None = None,
    description: str | None = None,
    table_kind: str | None = None,
    escape: Callable[[str], str] | None = None,
) -> str:
    """Build a parseable figure placeholder for chunk content.

    It carries everything the node says about itself except a table's body
    cells (docs/proposals/0012), in this order: kind, counter word, number,
    caption, description, table kind, header row, size, row labels,
    summary. Every value is plain text (marks dropped). Attribute values
    are quoted, with ``\\`` and ``"`` backslash-escaped, line breaks folded
    to spaces and ``]]`` split, so the placeholder is always one line
    ending at its first ``]]``. ``escape``, when given, is applied to
    every quoted value afterwards (a Markdown renderer passes its
    free-text escaping, so a value cannot become Markdown syntax).
    """
    attrs: dict[str, str] = {"kind": kind}
    if counter_label:
        attrs["counter"] = counter_label
    if number:
        attrs["number"] = number
    if caption:
        attrs["caption"] = caption
    if description:
        attrs["description"] = description
    if table_kind:
        attrs["table_kind"] = table_kind
    if header_row:
        attrs["header"] = header_row
    if shape:
        attrs["rows"], attrs["cols"] = str(shape[0]), str(shape[1])
    if row_labels:
        attrs["row_labels"] = row_labels
    if summary:
        attrs["summary"] = summary
    quote = escape or (lambda value: value)
    formatted = " ".join(
        f'{key}="{quote(attr_value(value))}"' for key, value in attrs.items()
    )
    return f"[[figure:{figure_id} {formatted}]]"


def attr_value(value: str) -> str:
    """A placeholder attribute value: ``\\`` and ``"`` backslash-escaped,
    whitespace runs (line breaks included) folded to one space, ``]]``
    split."""
    value = value.replace("\\", "\\\\").replace('"', '\\"')
    value = " ".join(value.split())
    while "]]" in value:
        value = value.replace("]]", "] ]")
    return value


def blocks_plain_text(nodes: list[CndNode]) -> str:
    """The plain text of block nodes, in reading order, joined by spaces:
    every text of every node (marks dropped), a code or math node's
    source, an image's alt. Used where a one-line summary is needed."""
    parts: list[str] = []
    for node in nodes:
        if isinstance(node, (GraphNode, ChartNode)):
            parts.append(structure_text(node))
            continue
        parts.extend(text.value for text in texts_of(node))
        if isinstance(node, (CodeNode, MathNode)):
            parts.append(node.text)
        elif isinstance(node, ImageNode) and node.alt:
            parts.append(node.alt)
        for slot in child_slots(node):
            parts.append(blocks_plain_text(slot.nodes))
    return " ".join(part for part in parts if part)


def cell_plain_text(cell: Cell) -> str:
    """A cell's content as one line of plain text."""
    return blocks_plain_text(cell.children)


def is_inline_cell(cell: Cell) -> bool:
    """Whether a cell fits in a GFM table cell: empty, one paragraph, one
    image (docs/proposals/0013, "Rendering"), or one formula written on one
    line."""
    if len(cell.children) != 1:
        return not cell.children
    child = cell.children[0]
    if isinstance(child, MathNode):
        return "\n" not in formula_source(child)
    return isinstance(child, (ParagraphNode, ImageNode))


def formula_source(node: MathNode) -> str:
    """What a formula is written as: its LaTeX when it has one, else its
    ``text``."""
    latex = node.raw.as_latex() if node.raw is not None else None
    return (node.text if latex is None else latex).strip()


def header_row_text(node: TableNode) -> str | None:
    """The header row's cell text, joined — cells flagged ``is_header``
    when present, else row 0 (the common case for tables that never set
    the flag). Used to give even a placeholder some structure, not just an
    id (docs/proposals/0001, "cheap to do on its own")."""
    if not node.cells:
        return None
    flagged = {cell.row for cell in node.cells if cell.is_header}
    target_row = min(flagged) if flagged else 0
    row_cells = sorted((c for c in node.cells if c.row == target_row), key=lambda c: c.col)
    texts = [text for text in map(cell_plain_text, row_cells) if text]
    return " | ".join(texts) if texts else None


def table_node_placeholder(
    node: TableNode, escape: Callable[[str], str] | None = None
) -> str:
    """Placeholder string for a bare table node.

    Caption and number live on a wrapping ``FigureNode`` when present —
    a bare table placeholder carries its kind, header structure, size and
    row labels. ``escape`` is passed to ``format_figure_placeholder``.
    """
    return format_figure_placeholder(
        figure_id=node.id,
        kind="table",
        table_kind=node.kind,
        header_row=header_row_text(node),
        shape=table_shape(node),
        row_labels=row_labels_text(node),
        escape=escape,
    )


#: How many first-column labels a placeholder lists before it says how many
#: it left out — enough to find a row by name, not a dump of the column.
ROW_LABELS_CAP = 20


def table_shape(node: TableNode) -> tuple[int, int] | None:
    """``(rows, cols)`` of the table's grid, spans included."""
    if not node.cells:
        return None
    rows = max(cell.row + max(cell.rowspan, 1) for cell in node.cells)
    cols = max(cell.col + max(cell.colspan, 1) for cell in node.cells)
    return rows, cols


def header_rows(node: TableNode) -> set[int]:
    """Rows whose every cell is a header. A row merely *containing* a
    header cell is not one: row headers (the first column of a data table)
    flag a cell on every row. With no flag anywhere, row 0, the same
    assumption as :func:`header_row_text`."""
    if not any(cell.is_header for cell in node.cells):
        return {0}
    rows: dict[int, bool] = {}
    for cell in node.cells:
        rows[cell.row] = rows.get(cell.row, True) and cell.is_header
    return {row for row, all_header in rows.items() if all_header}


def row_labels_text(node: TableNode, cap: int = ROW_LABELS_CAP) -> str | None:
    """The first column's text below the header, joined — the labels a data
    table's rows are usually looked up by. None for a single-column table,
    where the first column is the whole body. See :func:`header_rows`."""
    shape = table_shape(node)
    if shape is None or shape[1] < 2:
        return None
    skipped = header_rows(node)
    labels = [
        text
        for cell in sorted(node.cells, key=lambda c: c.row)
        if cell.col == 0 and cell.row not in skipped and (text := cell_plain_text(cell))
    ]
    if not labels:
        return None
    kept = " | ".join(labels[:cap])
    return f"{kept} | … (+{len(labels) - cap})" if len(labels) > cap else kept


def _gfm_cell(text: str, *, text_only: bool) -> str:
    """Cell text that cannot break the GFM row it sits in."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return text.replace("|", "\\|").replace("\n", " " if text_only else "<br>")


def _row_zero_is_header(node: TableNode) -> bool:
    """Whether grid row 0 reads as the header row. An empty cell does not
    count against it: a header row often has blank cells (a corner cell),
    which :func:`header_rows` would reject for not being flagged."""
    if 0 in header_rows(node):
        return True
    row = [cell for cell in node.cells if cell.row == 0]
    return any(c.is_header for c in row) and all(c.is_header or not c.children for c in row)


def render_table_markdown(
    node: TableNode,
    *,
    cell_text: Callable[[Cell], str] | None = None,
    text_only: bool = False,
) -> str:
    """Render a table node's cells as a GFM grid.

    ``cell_text`` turns a cell into inline Markdown; the default is the
    cell's plain text. Call it only on a table whose cells pass
    :func:`is_inline_cell`, or block content is flattened.

    The output is always one valid GFM table, and every cell stays readable:

    * Markdown has no merged-cell syntax, so a cell with ``rowspan`` or
      ``colspan`` > 1 repeats its text in every position it covers (a reader
      of the plain text, or a retriever, then finds the value in each row and
      column it applies to). A position holding a cell of its own is never
      overwritten.
    * GFM needs its separator right after the first line, so the separator
      always follows grid row 0. When row 0 is a header row (see
      :func:`header_rows`, blank cells aside) it is the Markdown header. When it is not (the
      header cells start lower, or sit only in the first column), a header
      row of empty cells is emitted first, so no data row is promoted to a
      header and none is lost; a header row that comes later is an ordinary
      row of the body.

    Each cell has ``|`` escaped and newlines turned into ``<br>`` (a space
    under ``text_only``) so the row keeps its column count.
    """
    if not node.cells:
        return ""
    render_cell = cell_text or cell_plain_text
    max_row = max(cell.row + max(cell.rowspan, 1) - 1 for cell in node.cells)
    max_col = max(cell.col + max(cell.colspan, 1) - 1 for cell in node.cells)
    grid: list[list[str]] = [["" for _ in range(max_col + 1)] for _ in range(max_row + 1)]
    origins = {(cell.row, cell.col) for cell in node.cells}
    for cell in node.cells:
        text = _gfm_cell(render_cell(cell), text_only=text_only)
        for row in range(cell.row, cell.row + max(cell.rowspan, 1)):
            for col in range(cell.col, cell.col + max(cell.colspan, 1)):
                if (row, col) == (cell.row, cell.col) or (row, col) not in origins:
                    grid[row][col] = text

    if not _row_zero_is_header(node):
        grid.insert(0, ["" for _ in range(max_col + 1)])
    lines = ["| " + " | ".join(row) + " |" for row in grid]
    lines.insert(1, "| " + " | ".join("---" for _ in grid[0]) + " |")
    return "\n".join(lines)


def table_node_text(node: TableNode, *, mode: NodeTextMode = "placeholder") -> str:
    """Render a table node's text, honoring an explicit rendering mode.

    Falls back to the placeholder if the resolved mode would render inline
    but the table has no cells to render (nothing to gain from switching).
    Cells render as plain text here; ``MarkdownRenderer`` renders marks.
    """
    if wants_inline_table(node, mode):
        rendered = render_table_markdown(node)
        if rendered:
            return rendered
    return table_node_placeholder(node)


Say = Callable[[RichText], str]
"""How a renderer writes a text; the plain value for a summary."""

Plain = Callable[[str], str]
"""How a renderer writes a plain string (a key, a kind, a unit)."""

_ARROWS = {"forward": "→", "both": "↔", "none": "—"}


def _said(text: RichText) -> str:
    return text.value


def _kept(text: str) -> str:
    return text


def _folded(text: str) -> str:
    return " ".join(text.split())


class GraphLine(NamedTuple):
    """One line of a graph, and the blocks of the vertex it names."""

    text: str
    children: list[CndNode]


def _vertex_names(node: GraphNode, say: Say, plain: Plain) -> dict[str, str]:
    """The words each vertex goes by, by ``key``: its text, else its kind,
    else its key. Vertices with the same words are numbered in order
    (``10k #1``, ``10k #2``), so that a line never names the wrong one."""
    names: dict[str, str] = {}
    for vertex in node.vertices:
        said = _folded(say(vertex.text)) if vertex.text is not None else ""
        names[vertex.key] = said or plain(vertex.kind or vertex.key)
    counts, met = Counter(names.values()), Counter[str]()
    for key, name in names.items():
        if counts[name] > 1:
            met[name] += 1
            names[key] = f"{name} #{met[name]}"
    return names


def graph_lines(node: GraphNode, say: Say = _said, plain: Plain = _kept) -> list[GraphLine]:
    """A graph as lines of text (docs/proposals/0014, "Rendering").

    One line per edge (``Paid? → Ship (yes)``), then what the edges do not
    say: which vertices each one contains (``Cluster contains API, Worker``),
    the vertices of each kind (``Paid?, Valid? (decision)``), and any vertex
    named nowhere else. A vertex that holds blocks has a line of its own,
    with the blocks.
    """
    names = _vertex_names(node, say, plain)
    named: set[str] = set()
    lines: list[GraphLine] = []

    def end(key: str, port: str | None) -> str:
        named.add(key)
        name = names.get(key, plain(key))
        return f"{name} [{plain(port)}]" if port else name

    for edge in node.edges:
        line = (
            f"{end(edge.source, edge.source_port)} {_ARROWS[edge.direction]} "
            f"{end(edge.target, edge.target_port)}"
        )
        said = [plain(edge.kind)] if edge.kind else []
        if edge.text is not None and edge.text.value.strip():
            said.append(_folded(say(edge.text)))
        lines.append(GraphLine(f"{line} ({': '.join(said)})" if said else line, []))

    held: dict[str, list[GraphVertex]] = {}
    kinds: dict[str, list[GraphVertex]] = {}
    for vertex in node.vertices:
        if vertex.parent is not None:
            held.setdefault(vertex.parent, []).append(vertex)
        if vertex.kind and vertex.text is not None and vertex.text.value.strip():
            kinds.setdefault(vertex.kind, []).append(vertex)
    for parent, vertices in held.items():
        named.update([parent, *(vertex.key for vertex in vertices)])
        inside = ", ".join(names[vertex.key] for vertex in vertices)
        lines.append(GraphLine(f"{names.get(parent, plain(parent))} contains {inside}", []))
    for kind, vertices in kinds.items():
        named.update(vertex.key for vertex in vertices)
        same = ", ".join(names[vertex.key] for vertex in vertices)
        lines.append(GraphLine(f"{same} ({plain(kind)})", []))
    for vertex in node.vertices:
        if vertex.children or vertex.key not in named:
            lines.append(GraphLine(names[vertex.key], vertex.children))
    return lines


def _axis_title(axis: ChartAxis, say: Say, plain: Plain) -> str:
    title = _folded(say(axis.text)) if axis.text is not None else ""
    notes = ", ".join(plain(note) for note in (axis.unit, "log" * (axis.scale == "log")) if note)
    return f"{title} ({notes})" if title and notes else title or notes


def _point_value(value: "int | float | str | None", plain: Plain) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return plain(_folded(value))
    return str(int(value)) if isinstance(value, float) and value.is_integer() else str(value)


def _is_category(values: "Iterable[int | float | str | None]") -> bool:
    return all(isinstance(value, str) for value in values)


def thinned_chart(node: ChartNode, limit: int) -> ChartNode:
    """The chart with about ``limit`` places of its first axis at most, for
    a reader who needs the shape of a curve and not its every point. Each
    series keeps its first, last, lowest and highest point; the others are
    taken at a regular pace, the same for every series. The first axis must
    have an order: numbers, or the dates of a ``time`` axis. One that names
    categories is left whole."""
    places = dict.fromkeys(p[0] for series in node.series for p in series.points if p)
    is_time = bool(node.axes) and node.axes[0].scale == "time"
    ordered = (str,) if is_time else (int, float)
    if len(places) <= limit or not all(isinstance(place, ordered) for place in places):
        return node
    kept: set[int | float | str | None] = set()
    for series in node.series:
        points = [p for p in series.points if len(p) > 1 and isinstance(p[1], (int, float))]
        if points:
            low, high = min(points, key=itemgetter(1)), max(points, key=itemgetter(1))
            kept.update(point[0] for point in (points[0], points[-1], low, high))
    in_order = sorted(places)
    room = max(limit - len(kept), 2)
    kept.update(in_order[round(i * (len(in_order) - 1) / (room - 1))] for i in range(room))
    series = [
        series.model_copy(update={"points": [p for p in series.points if p and p[0] in kept]})
        for series in node.series
    ]
    return node.model_copy(update={"series": series})


def chart_rows(
    node: ChartNode, say: Say = _said, plain: Plain = _kept
) -> list[list[str]] | None:
    """A chart as the rows of a table, the header first: one column for the
    first axis, one per series. A chart whose categories are on its second
    axis (bars that lie down) is turned, so that a row is still a category.
    ``≈`` opens the header of a ``"measured"`` series, whose values are
    approximate. ``None`` where a table would lose a value: other than two
    axes, a series with two points at one place, or no point at all."""
    points = [point for series in node.series for point in series.points]
    if len(node.axes) != 2 or not points or any(len(point) != 2 for point in points):
        return None
    first, second = zip(*points, strict=True)
    turned = _is_category(second) and not _is_category(first)
    across, up = (_axis_title(axis, say, plain) for axis in node.axes)
    if turned:
        across, up = up, across
    sign = "≈" if node.origin == "measured" else ""
    header, columns, places = [across], [], {}
    for series in node.series:
        name = _folded(say(series.text)) if series.text is not None else ""
        title = ": ".join(part for part in (up, name) if part) or plain(series.kind or "")
        header.append(" ".join(part for part in (sign, title) if part))
        pairs = [(y, x) if turned else (x, y) for x, y in series.points]
        column = {_point_value(x, plain): _point_value(y, plain) for x, y in pairs}
        if len(column) != len(series.points):
            return None
        columns.append(column)
        places.update(dict.fromkeys(column))
    return [header, *([place, *(c.get(place, "") for c in columns)] for place in places)]


def chart_lines(node: ChartNode, say: Say = _said, plain: Plain = _kept) -> list[str]:
    """A chart as lines of text: the axes, where one has words, then one
    line per series with its points. ``≈`` stands before the points of a
    ``"measured"`` chart, whose values are approximate."""
    titles = [_axis_title(axis, say, plain) for axis in node.axes]
    named = [title or plain(axis.key) for title, axis in zip(titles, node.axes, strict=True)]
    lines = [", ".join(named)] if any(titles) else []
    sign = " ≈" if node.origin == "measured" else ":"
    for series in node.series:
        name = _folded(say(series.text)) if series.text is not None else ""
        kind = plain(series.kind) if series.kind else ""
        name = f"{name} ({kind})" if name and kind else name or kind
        points = ", ".join(
            f"({', '.join(_point_value(value, plain) or '–' for value in point)})"
            for point in series.points
        )
        lines.append(f"{name}{sign} {points}".strip().lstrip(": ") if points else name)
    return [line for line in lines if line]


def structure_text(node: "GraphNode | ChartNode") -> str:
    """A graph or a chart as one line of plain text, for a summary."""
    if isinstance(node, ChartNode):
        title = [_folded(node.title.value)] if node.title is not None else []
        return "; ".join([*title, *chart_lines(node)])
    parts = []
    for line in graph_lines(node):
        inside = blocks_plain_text(line.children)
        parts.append(f"{line.text}: {inside}" if inside else line.text)
    return "; ".join(parts)
