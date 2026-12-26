"""The ``graph`` and ``chart`` nodes (spec §6.13 and §6.14)."""

from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import ValidationError

from cnd import (
    BaseVisitor,
    ChartAxis,
    ChartNode,
    ChartSeries,
    Cnd,
    DocMetadata,
    GraphEdge,
    GraphNode,
    GraphVertex,
    HtmlConverter,
    MarkdownConverter,
    MarkdownRenderer,
    content_hash,
    node_hash,
    validate,
)
from cnd.builder import build
from cnd.core.cnd import CND_VERSION
from cnd.core.node_text import blocks_plain_text
from cnd.core.text import LinkRef
from cnd.declaration import DECLARATION_VERSION, Declaration
from factories import para, rt

FIXTURE = Path(__file__).parent.parent / "fixtures" / "graph_chart.cnd"


def vertex(key: str, text: str | None = None, **kwargs) -> GraphVertex:
    return GraphVertex(key=key, text=rt(text) if text else None, **kwargs)


def edge(source: str, target: str, text: str | None = None, **kwargs) -> GraphEdge:
    return GraphEdge(source=source, target=target, text=rt(text) if text else None, **kwargs)


def graph(vertices, edges=(), **kwargs) -> GraphNode:
    return GraphNode(
        type="graph", id=uuid4(), vertices=list(vertices), edges=list(edges), **kwargs
    )


def chart(axes, series, **kwargs) -> ChartNode:
    return ChartNode(type="chart", id=uuid4(), axes=axes, series=series, **kwargs)


def cnd(*nodes) -> Cnd:
    return Cnd(
        cnd_version=CND_VERSION,
        built_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
        doc=DocMetadata(title="T"),
        nodes=list(nodes),
    )


def rules(*nodes) -> list[str]:
    return [violation.rule for violation in validate(cnd(*nodes))]


HOURS = ChartAxis(key="x", text=rt("Hours"))
CELLS = ChartAxis(key="y", text=rt("Cells"), unit="million")


def md(node) -> str:
    return MarkdownRenderer().render(node)


class TestGraphMarkdown:
    def test_one_item_per_edge(self) -> None:
        node = graph([vertex("a", "A"), vertex("b", "B")], [edge("a", "b", "yes")])
        assert md(node) == "- A → B (yes)"

    @pytest.mark.parametrize("direction, arrow", [("both", "↔"), ("none", "—")])
    def test_the_arrow_says_the_direction(self, direction: str, arrow: str) -> None:
        node = graph([vertex("a", "A"), vertex("b", "B")], [edge("a", "b", direction=direction)])
        assert md(node) == f"- A {arrow} B"

    def test_ports_and_the_kind_of_an_edge(self) -> None:
        tie = edge("a", "b", "5 nM", kind="inhibits", source_port="out", target_port="site 2")
        node = graph([vertex("a", "A"), vertex("b", "B")], [tie])
        assert md(node) == "- A [out] → B [site 2] (inhibits: 5 nM)"

    def test_the_order_of_a_sequence_is_numbered(self) -> None:
        node = graph(
            [vertex("u", "User", kind="actor"), vertex("s", "Server")],
            [edge("u", "s", "ask"), edge("s", "u", "answer")],
            ordered=True,
        )
        assert md(node) == "1. User → Server (ask)\n2. Server → User (answer)\n\n- User (actor)"

    def test_what_the_edges_do_not_say(self) -> None:
        node = graph(
            [
                vertex("c", "Cluster"),
                vertex("a", "API", parent="c", kind="service"),
                vertex("w", "Worker", parent="c", kind="service"),
                vertex("x", "Alone"),
            ]
        )
        assert md(node) == "- Cluster contains API, Worker\n- API, Worker (service)\n- Alone"

    def test_same_words_are_numbered(self) -> None:
        node = graph([vertex("r1", "10k"), vertex("r2", "10k")], [edge("r1", "r2")])
        assert md(node) == "- 10k #1 → 10k #2"

    def test_a_vertex_without_words_goes_by_its_kind_then_its_key(self) -> None:
        node = graph([vertex("g", kind="ground"), vertex("n7")], [edge("g", "n7")])
        assert md(node) == "- ground → n7"

    def test_blocks_stand_under_their_vertex(self) -> None:
        node = graph([vertex("a", "A", children=[para("one"), para("two")])])
        assert md(node) == "- A\n\n  one\n\n  two"

    def test_a_text_cannot_break_its_line_or_become_syntax(self) -> None:
        node = graph([vertex("a", "x\n# y"), vertex("b", "*b*")], [edge("a", "b")])
        assert MarkdownRenderer(escape=True).render(node) == "- x # y → \\*b\\*"

    def test_a_link_on_a_vertex_is_written(self) -> None:
        text = rt("Site", links=[LinkRef(href="https://example.org", text_span=(0, 4))])
        node = graph([GraphVertex(key="a", text=text)])
        out = MarkdownConverter().convert(cnd(node)).text
        assert "- [Site](https://example.org)" in out
        assert out.count("https://example.org") == 1

    def test_an_edge_to_no_vertex_still_shows_its_key(self) -> None:
        assert md(graph([vertex("a", "A")], [edge("a", "gone")])) == "- A → gone"


class TestChartMarkdown:
    def test_stated_values_are_a_table(self) -> None:
        node = chart(
            [HOURS, CELLS],
            [
                ChartSeries(text=rt("With"), points=[[0, 1], [2, 2.5]]),
                ChartSeries(text=rt("Without"), points=[[2, 1.0]]),
            ],
        )
        assert md(node) == (
            "| Hours | Cells (million): With | Cells (million): Without |\n"
            "| --- | --- | --- |\n| 0 | 1 |  |\n| 2 | 2.5 | 1 |"
        )

    def test_measured_values_are_marked_approximate(self) -> None:
        series = ChartSeries(text=rt("With"), kind="line", points=[[0, 1], [2, None]])
        node = chart([HOURS, CELLS], [series], origin="measured")
        assert md(node) == (
            "| Hours | ≈ Cells (million): With |\n| --- | --- |\n| 0 | 1 |\n| 2 |  |"
        )
        twice = ChartSeries(text=rt("With"), kind="line", points=[[0, 1], [0, None]])
        node = chart([HOURS, CELLS], [twice], origin="measured")
        assert md(node) == "- Hours, Cells (million)\n- With (line) ≈ (0, 1), (0, –)"

    def test_bars_that_lie_down_have_a_row_each(self) -> None:
        bars = ChartSeries(text=rt("2024"), kind="bar", points=[[120, "Free"], [40, "Pro"]])
        node = chart([ChartAxis(key="x", text=rt("Users")), ChartAxis(key="y")], [bars])
        assert md(node) == "|  | Users: 2024 |\n| --- | --- |\n| Free | 120 |\n| Pro | 40 |"

    def test_two_charts_are_told_apart_by_their_title(self) -> None:
        series = [ChartSeries(kind="bar", points=[["a", 1]])]
        node = chart([ChartAxis(key="x"), ChartAxis(key="y")], series, title=rt("Site A"))
        assert md(node) == "Site A\n\n|  | bar |\n| --- | --- |\n| a | 1 |"
        assert "<caption>Site A</caption>" in HtmlConverter().convert(cnd(node)).text
        assert blocks_plain_text([node]).startswith("Site A; ")

    def test_a_log_axis_says_so(self) -> None:
        axis = ChartAxis(key="x", text=rt("Size"), scale="log", unit="kB")
        node = chart([axis, CELLS], [ChartSeries(points=[[1, 2]])])
        assert md(node).startswith("| Size (kB, log) | Cells (million) |")

    def test_axes_without_words_are_not_named(self) -> None:
        axes = [ChartAxis(key="x"), ChartAxis(key="y")]
        node = chart(axes, [ChartSeries(kind="scatter", points=[[1, 2], [1, 3]])])
        assert md(node) == "- scatter: (1, 2), (1, 3)"

    def test_fewer_points_keep_the_ends_and_the_extremes(self) -> None:
        points = [[x, 100 if x == 37 else -5 if x == 61 else x % 7] for x in range(200)]
        node = chart([HOURS, CELLS], [ChartSeries(points=points)])
        out = MarkdownRenderer(chart_points=12).render(node)
        for row in ("| 0 | 0 |", "| 37 | 100 |", "| 61 | -5 |", "| 199 | 3 |"):
            assert row in out
        assert 10 <= out.count("\n| ") - 1 <= 12
        assert out.endswith(" of 200 points")
        assert MarkdownRenderer(chart_points=200).render(node) == md(node)

    def test_a_long_curve_of_dates_is_told_at_some_of_its_points(self) -> None:
        days = [f"2026-{month:02}-{day:02}" for month in range(1, 13) for day in range(1, 29)]
        points = [[day, 100 if i == 40 else i % 7] for i, day in enumerate(days)]
        node = chart([ChartAxis(key="x", scale="time"), CELLS], [ChartSeries(points=points)])
        out = MarkdownRenderer(chart_points=12).render(node)
        assert "| 2026-01-01 | 0 |" in out and f"| {days[40]} | 100 |" in out
        assert out.index("2026-01-01") < out.index(days[40]) < out.index("2026-12-28")
        assert out.endswith(" of 336 points")

    def test_categories_are_never_dropped(self) -> None:
        node = chart([HOURS, CELLS], [ChartSeries(points=[[f"c{i}", i] for i in range(30)])])
        assert MarkdownRenderer(chart_points=5).render(node) == md(node)

    def test_two_values_at_one_place_are_both_kept(self) -> None:
        node = chart([HOURS, CELLS], [ChartSeries(kind="scatter", points=[[1, 2], [1, 3]])])
        assert md(node) == "- Hours, Cells (million)\n- scatter: (1, 2), (1, 3)"

    def test_a_bar_in_a_category_cannot_split_a_row(self) -> None:
        node = chart([HOURS, CELLS], [ChartSeries(points=[["a|b", 2]])])
        assert md(node).endswith("| a\\|b | 2 |")

    def test_an_empty_chart_says_nothing(self) -> None:
        assert md(chart([], [])) == ""


class TestHtml:
    def test_graph_and_charts_are_escaped_lists_and_tables(self) -> None:
        tie = graph([vertex("a", "<A>"), vertex("b", "B")], [edge("a", "b")], label="g")
        plot = chart([HOURS, CELLS], [ChartSeries(text=rt("S"), points=[[0, 1]])])
        out = HtmlConverter().convert(cnd(tie, plot)).text
        assert '<ul id="g" class="cnd-graph"><li>&lt;A&gt; → B</li></ul>' in out
        assert "<th>Cells (million): S</th></tr><tr><td>0</td><td>1</td></tr></table>" in out


class TestValidation:
    def test_the_fixture_is_valid(self) -> None:
        assert validate(Cnd.model_validate_json(FIXTURE.read_text(encoding="utf-8"))) == []

    def test_keys_are_unique(self) -> None:
        assert rules(graph([vertex("a"), vertex("a")])) == ["key-not-unique"]
        assert rules(chart([HOURS, HOURS], [])) == ["key-not-unique"]

    def test_ends_and_parents_name_a_vertex(self) -> None:
        node = graph([vertex("a", parent="p")], [edge("a", "b")])
        assert rules(node) == ["vertex-unresolved", "vertex-unresolved"]

    def test_no_vertex_contains_itself(self) -> None:
        loop = [vertex("a", parent="b"), vertex("b", parent="a"), vertex("c", parent="a")]
        assert rules(graph(loop)) == ["vertex-parent-cycle"]
        assert rules(graph([vertex("a", parent="a")])) == ["vertex-parent-cycle"]

    def test_a_point_has_one_value_per_axis(self) -> None:
        assert rules(chart([HOURS, CELLS], [ChartSeries(points=[[1]])])) == ["chart-point-size"]

    def test_a_number_axis_takes_no_word(self) -> None:
        axis = ChartAxis(key="x", scale="log")
        assert rules(chart([axis], [ChartSeries(points=[["a"], [1], [None]])])) == [
            "chart-point-type"
        ]

    @pytest.mark.parametrize("value", [float("nan"), float("inf"), True])
    def test_a_value_json_cannot_hold_is_refused(self, value: object) -> None:
        with pytest.raises(ValidationError):
            ChartSeries(points=[[value]])


class TestHashing:
    def test_origin_does_not_count_and_the_rest_does(self) -> None:
        node = graph([vertex("a", "A"), vertex("b", "B")], [edge("a", "b")])
        measured = node.model_copy(update={"origin": "measured"})
        turned = node.model_copy(update={"edges": [edge("b", "a")]})
        assert node_hash(node) == node_hash(measured) != node_hash(turned)

    def test_what_a_vertex_holds_is_hashed_on_its_own(self) -> None:
        one = graph([vertex("a", "A", children=[para("one")])])
        two = graph([vertex("a", "A", children=[para("two")])])
        assert node_hash(one) == node_hash(two)
        assert content_hash(cnd(one)) != content_hash(cnd(two))


def test_a_vertex_holds_nodes_the_walk_reaches() -> None:
    inside = para("inside")
    document = cnd(graph([vertex("a"), vertex("b", children=[inside])]))
    visit = list(document.iter())[-1]
    assert visit.node is document.nodes[0].vertices[1].children[0]
    assert (visit.ctx.slot, visit.ctx.slot_index, visit.ctx.depth) == ("vertices", 1, 1)
    assert visit.ctx.path == ("nodes", 0, "vertices", 1, "children", 0)


def test_a_visitor_has_a_hook_for_each() -> None:
    met: list[str] = []

    class Seen(BaseVisitor):
        def visit_graph(self, node, ctx) -> None:
            met.append(node.type)

        def visit_chart(self, node, ctx) -> None:
            met.append(node.type)

    Seen().visit(cnd(graph([]), chart([], [])))
    assert met == ["graph", "chart"]


def test_a_summary_holds_the_structure() -> None:
    node = graph([vertex("a", "A", children=[para("held")]), vertex("b", "B")], [edge("a", "b")])
    assert blocks_plain_text([node]) == "A → B; A: held"


def test_a_declaration_builds_both() -> None:
    decl = Declaration.model_validate(
        {
            "declaration_version": DECLARATION_VERSION,
            "doc": {"title": "T"},
            "nodes": [
                {
                    "type": "graph",
                    "vertices": [
                        {"key": "a", "text": "A"},
                        {"key": "b", "children": [{"type": "paragraph", "text": "held"}]},
                    ],
                    "edges": [{"source": "a", "target": "b", "text": "yes"}],
                },
                {
                    "type": "chart",
                    "axes": [{"key": "x", "text": "Hours"}, {"key": "y"}],
                    "series": [{"text": "S", "points": [[0, 1.5], ["2", None]]}],
                },
            ],
        }
    )
    built = build(decl)
    assert built.nodes[0].edges == [edge("a", "b", "yes")]
    assert built.nodes[0].vertices[1].children[0].text.value == "held"
    assert built.nodes[1].series[0].points == [[0, 1.5], ["2", None]]
