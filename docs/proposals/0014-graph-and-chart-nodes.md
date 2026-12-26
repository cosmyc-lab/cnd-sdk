---
title: Graph and chart nodes
status: implemented
date: 2026-12-25
tags: [schema, graph, chart, figure, authoring]
related: [0006, 0023, 0024, 0030]
superseded-by: null
---

# Proposal — Graph and chart nodes

## Status

Implemented, in format 0.6.0. Proposal 0013 left "graph and canvas nodes for diagrams and charts"
out of scope and named `figure.raw` with `figure.description` as the
stopgap. This proposal replaces the stopgap with two nodes: `graph` for
things tied together and `chart` for values on axes. A picture that is
neither, a block on a slope or a ray through a lens, keeps the stopgap.

## Motivation

A description is one string. It says "Order → Paid?; Paid? → Ship (yes)" to
a reader, and a language model reads it well. Nothing else can use it:

1. **No question about the structure can be answered.** "What points to
   *Paid?*" needs the edges, not a sentence that lists them.
2. **Two versions cannot be compared.** Moving one arrow changes the whole
   string. A diff says "the description changed".
3. **A value is lost in prose.** The points of a curve cannot be read back
   as numbers, exported, or drawn again.
4. **Nesting has no place.** "The nucleolus is in the nucleus", "these two
   services are in the cluster" have no form a consumer can rely on.
5. **The reader cannot tell a stated value from an estimated one.** A
   producer that knows the data and a producer that measured the drawing
   write the same sentence.

## The `graph` node

Anything made of things and ties: a flowchart, a tree, a class or state
diagram, a sequence of messages, a food web, a circuit, a molecule.

```json
{
  "type": "graph",
  "id": "…",
  "kind": "flowchart",
  "origin": "declared",
  "vertices": [
    { "key": "order", "text": { "value": "Order" } },
    { "key": "paid", "text": { "value": "Paid?" }, "kind": "decision" },
    { "key": "ship", "text": { "value": "Ship" } }
  ],
  "edges": [
    { "source": "order", "target": "paid" },
    { "source": "paid", "target": "ship", "text": { "value": "yes" } }
  ]
}
```

| Field | Type | Meaning |
|---|---|---|
| `kind` | string \| null | Open vocabulary: `flowchart`, `tree`, `sequence`, `class`, `state`, `circuit` |
| `origin` | string \| null | How the structure is known, see below |
| `ordered` | bool | The order of `edges` carries meaning: messages, steps. Defaults to `false` |
| `vertices` | array of `Vertex` | |
| `edges` | array of `Edge` | |

**`Vertex`**: `key` (string, unique in the graph), `text` (`RichText` or
null), `kind` (open vocabulary: `decision`, `actor`, `resistor`), `parent`
(the `key` of the vertex that contains it, or null), `children` (nodes the
vertex holds: the attributes of a class as a list, a small table).

**`Edge`**: `source`, `target` (keys), `source_port`, `target_port` (string or null: the
place on the vertex the edge meets, such as `anode`, `control`, `target` or
the field of a table), `direction` (`forward`, `both` or `none`;
defaults to `forward`), `text` (`RichText` or null), `kind` (open
vocabulary: `inherits`, `inhibits`, `double-bond`).

They are named *vertices* and not *nodes*, which this format already uses
for its own tree. A `key` is local to its graph and carries no identity
across documents: a cross-reference targets the `graph` node.

A wire that joins more than two components is a vertex of kind `junction`.
No hyperedge: every consumer would need a case for it.

## The `chart` node

Values against axes.

```json
{
  "type": "chart",
  "id": "…",
  "origin": "measured",
  "axes": [
    { "key": "x", "text": { "value": "Hours" } },
    { "key": "y", "text": { "value": "Bacteria" }, "unit": "million" }
  ],
  "series": [
    { "text": { "value": "With glucose" }, "kind": "line",
      "points": [[0, 1], [2, 2], [4, 5], [6, 11], [8, 12]] }
  ]
}
```

| Field | Type | Meaning |
|---|---|---|
| `title` | `RichText` \| null | The chart's own title, beside the caption of its figure |
| `origin` | string \| null | As for `graph` |
| `axes` | array of `Axis` | `key`, `text`, `unit`, `scale` (open: `linear`, `log`, `time`, `category`) |
| `series` | array of `Series` | `text`, `kind` (open: `line`, `bar`, `scatter`, `area`, `pie`), `points` |

A point has one value per axis, in the order of `axes`: a number, a string
on a `category` axis, an ISO 8601 date on a `time` axis, or null for a
missing value. A slice of a pie is a
point on one category axis and one value axis.

A dataset printed as a table beside its chart stays a `table` child of the
figure. A producer does not write the same values twice.

## Which node for which drawing

| Drawing | Node | Why |
|---|---|---|
| Molecule | `graph` | Atoms are vertices, bonds are edges with a `kind` |
| Quantum circuit | `graph`, `ordered` | Gates are vertices, wires are edges, a CNOT has a `control` and a `target` port |
| Electric circuit | `graph` | Components and junctions, with ports |
| Function plot, bars | `chart` | Values on axes |
| Block on a slope, triangle, lens | `figure` with a `description` | What matters is where things stand: no ties, no axes |
| Venn diagram, cross-section | `figure` with a `description` | Regions in and over each other |
| Photograph | `image` | Nothing is stated but its description |

## `origin`: how far to trust it

| Value | The structure comes from |
|---|---|
| `declared` | the author, or the package that drew it, said it |
| `parsed` | a diagram language in the document was read (DOT, Mermaid) |
| `measured` | the drawing was read: positions, strokes, texts |

Values of a `measured` chart are approximate, and a renderer writes them so
(`≈`). The vocabulary is open. An absent `origin` says nothing.

## Where they sit

A `graph` or a `chart` is block content, allowed wherever a node is. In a
captioned figure it is a child of the `figure`, as an `image` or a `table`
is. `figure.description` keeps its meaning, the words an author wrote for a
reader who cannot see the visual. A producer stops writing the structure
there once the node carries it.

## Authoring

`cnd.typ` gains two helpers, `cnd.graph` and `cnd.chart`, on the same
contract as `cnd.table`: the content is shown as it is, and the state
carries what it means.

```typst
#cnd.graph(
  vertices: (order: [Order], paid: [Paid?], ship: [Ship]),
  edges: (("order", "paid"), ("paid", "ship", [yes])),
  the-drawing,
)
```

A drawing package can call the same helper around what it returns. That is
the whole convention: a package that knows its vertices and edges says them
once, and every producer of this format can read them. On a stock toolchain
the call shows the drawing and nothing else.

## Rendering, validation, identity

- **Markdown** writes one line per edge under the figure's marker
  (`Order → Paid?`, `Paid? → Ship (yes)`), then the vertices no edge names.
  A chart is a table, one row per place on its first axis, or one line per
  series where a series has two points at one place. `≈` marks the values
  of a `measured` one.
- **Validation**: keys are unique; `source`, `target` and `parent` name a vertex;
  `parent` has no cycle; a point has as many values as there are axes.
- **Hashing** covers every field but `origin`: how a structure became
  known does not change what the document says.
- **Reconciliation** matches vertices by `key`, then by text.

## Impact

Additive for producers, breaking for consumers that reject an unknown
`type`: a minor `cnd_version` bump under the pre-1.0 policy (spec §11). A
CND without these nodes stays valid and keeps its hashes.

## Out of scope

- Positions, colours and shapes. The figure's `raw` source draws it again.
- Mechanisms, geometry, cross-sections, three-dimensional plots, maps and
  pictures: `figure` with a `description`.
- Turning a `graph` into DOT or Mermaid: a converter's job.

## Alternatives considered

- **Keep the description and give it a grammar.** Every consumer writes the
  parser, and a label that holds an arrow breaks it.
- **Store DOT or Mermaid text.** One dialect wins, neither holds rich text
  or charts, and a validator must embed its parser.
- **One node for all.** A chart has no edges and a graph has no axes: all
  fields would be optional and none could be checked.
- **A third node for scenes** (objects, their quantities, a sentence that
  says how they stand). Set aside: a producer that reads the drawing can
  name the objects and not what holds them together, so the node would hold
  one sentence, which `description` already does. It can be added later
  without touching these two.
- **A node per kind** (`flowchart`, `circuit`, …). The list never ends;
  `kind` says it without a schema change.

## What the reference implementation settled

The models, the schema, the renderers and the validator were written with
this proposal, and changed it in six places:

- The ends of an edge are `source` and `target`, not `from` and `to`:
  `from` is a reserved word in several languages, and every binding would
  have needed an alias.
- `origin` says `parsed`, not `source`, now that `source` names an end.
- Vertices with the same words are numbered in the rendered text
  (`10 kΩ #1 — 10 kΩ #2`). Without it a circuit with two
  equal resistors reads as one resistor tied to itself.
- A measured chart is a table too. As a line of pairs, `(120, Free)`, a bar
  lost which number was its length. A chart of bars that lie down is
  turned, so a row is always a category.
- A chart has a `title`. Two charts in one figure, `Site A` and `Site B`,
  could not be told apart.
- A curve can have hundreds of points. The format keeps them; the Markdown
  renderer has an option, `chart_points`, that shows fewer and says so.

A producer that reads drawings was written against it, and met two things
these nodes do not hold:

- **Multiplicities.** An edge of a class or entity diagram has a number at
  each end (`1` to `0..n`). They are in the text of the edge for now.
- **Frames of a sequence.** `alt` and `loop` surround messages, not
  vertices, so a sequence that has them stays a `description`.

The order of `vertices` is the order a reader meets them, so a sequence
keeps its participants' order without a field for it.

## Where `origin` stands

`origin` is a field of these two nodes only. They are the ones a producer
infers from strokes; a paragraph or a table is given. Another node can gain
the field later, as an optional one, without touching these.
