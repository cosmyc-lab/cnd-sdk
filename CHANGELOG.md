# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html)
(semver-zero discipline: while on `0.y.z`, breaking changes and additions bump
the minor version, fixes bump the patch version).

## [Unreleased]

The CND format moves to **0.7.0**: a formula's `raw` can hold its LaTeX
beside its source (docs/proposals/0015, spec §6). A 0.6.0 CND restamped
0.7.0 is valid and keeps its hashes. The declaration moves to **0.4.0**, with
the same field.

### Added

- `RawSource.latex`, and `RawSource.as_latex()`, which gives a formula's
  LaTeX however it is held.

### Changed

- The Markdown and HTML conversions write a formula's LaTeX when its `raw`
  has one: `$…$` for inline math, a `math` fence for a block. A formula in
  another language used to be its linear text.
- A table with a formula alone in a cell stays a Markdown table, the formula
  written as inline math. It used to be an HTML table, where no reader draws
  the formula.

## [0.12.0] - 2026-12-26

The CND format moves to **0.6.0**: it gains a `graph` and a `chart` node
(docs/proposals/0014, spec §6.13 and §6.14). A 0.5.0 CND restamped 0.6.0
is valid and keeps its hashes. **Breaking** for a consumer that lists the
node types, and for a subclass of `NodeRenderer`, which must implement
`render_graph` and `render_chart`. The declaration moves to **0.3.0** with
the same two nodes.

The specification also states rules it
left implicit — closed objects, the heading level and cell coordinate
minimums, the `text_span` shape, `heading_path` consistency and
non-overlapping cells (spec §2, §5, §6.1, §6.3, §9) — and the schema and
`validate()` enforce them. These are clarifications of the existing
rules, but a CND that parsed before can now be refused: **breaking** for
a producer that writes keys the format does not define, or any of the
shapes below.

The reconciliation algorithm moves to **matching v3** (docs/adr/0033),
which changes no model, schema or hash.

The default Markdown conversion also changes for every document with a
footnote or a citation that has a span (docs/adr/0034).

### Added

- `GraphNode` and `ChartNode`, with `GraphVertex`, `GraphEdge`,
  `ChartAxis` and `ChartSeries`; their Markdown and HTML rendering, their
  validation rules, and their declaration forms.
- `cnd.typ` gains `graph` and `chart`, which say what a drawing means
  beside the drawing.
- `MarkdownRenderer(chart_points=...)` shows fewer points of a long curve
  and says how many it kept.
- `providing_ref_targets(targets, citations=..., footnotes=...)`: a
  converter also hands over the bibliography and footnote labels it writes
  an anchor or a definition for.
- An `edge_wrap` (`cnd.core.inline`) may return one string, which replaces
  the text the edge covers, or a `cnd.core.inline.EdgeSuffix`, written after
  it. Either is written once, even where a mark splits the span, over
  `cnd.core.inline.written_span(text, span)`: the span out of any `code` or
  `math` atom and without the whitespace around it.

### Changed

- **A CND object refuses an unknown key.** Every model that reads CND JSON
  (the CND, its metadata and source, nodes, list items, term items, cells,
  rich text, marks, the four edge families, `numbering`, `location`, `raw`,
  bibliography entries and footnotes) used to drop a key it did not know,
  so a typo or a field from another version vanished on parse. It is now a
  parse error, and the schema says `additionalProperties: false` on every
  object. The free-form bags `state_metadata`, `BibEntry.fields` and
  `doc.extra` still hold any key. The declaration inherits this inside the
  value objects it shares with the CND (rich text, marks, edges, metadata),
  where a stray key used to pass.
- **Bounds in the schema**: a heading's `level` is 1 or more (no upper
  bound: a source may nest deeper than six); a cell's `row` and `col` are
  0 or more; an edge's `text_span` is exactly two offsets of 0 or more.
  Each was a silent acceptance and is now a parse error; the declaration
  refuses the same heading levels and cell coordinates.
  `validate()` still reports a span past the end of its text, or with
  `start` after `end`, as `text-span-out-of-bounds`.
- **Two new `validate()` rules**:
  - `heading-path-mismatch`: a heading's `heading_path` must be its
    nearest enclosing heading's path plus one element (through lists,
    cells and other containers; a footnote's headings start their own
    path). What the element holds is not checked.
  - `cell-overlap`: no two cells of a `table` or `layout` cover the same
    position, spans included. The check compares rectangles, so a huge
    span costs no more than a small one.
- **Footnotes are matched on their content** when reconciling. A producer
  that labels notes with their display number renumbers every note after
  an insertion, and matching on the label paired each note with its
  neighbour's id while the diff said `unchanged`. The footnote pool is now
  matched first: same content and label, then same content (the label
  breaking ties among identical notes), then same label (an edited note).
  A note's content is matched inside the note it was paired with, so a
  renumbered note's content stays `unchanged` and keeps its ids. A
  renumbered note with the same content is `unchanged` in the pool diff;
  a note whose content was edited is `changed`. The bibliography still
  matches on its citation key.
- **`moved` reports real moves only**: a matched node whose hash is equal
  is `moved` when it was re-parented (including a change of item or cell
  inside a list or table that kept its shape) or reordered relative to
  its matched siblings (outside a longest increasing run of their old
  order). A node merely shifted by an insertion or removal before it is
  `unchanged`; before, every node after an insertion was `moved`.
- `reconcile(..., only_exact=True)` inherits a pool entry's id only when
  its label agrees, since pairing a footnote on its content is a
  heuristic among identical notes.
- **Breaking (pre-1.0):** `PoolMatching.matches` holds `PoolMatch(old,
  new, matched_by)` objects instead of `(old, new)` pairs; `PoolEntry`
  gains a required `content` (a matching key, not a content hash) and
  `PoolChange` gains `matched_by`. `match_nodes` accepts the footnote
  pool matching (`footnotes=`), so a caller that also uses it computes it
  once. `match_nodes` and `diff` align the new side's
  footnote paths on the pool matching (`align_footnote_paths`); the
  content of an unmatched note sits under `"new-footnotes"`.
- `MATCHER_VERSION` is `"v3"`. `fixtures/matching.json` is regenerated as
  v3, its footnote vectors carry `old_label` and `matched_by`, and cases
  12 to 16 are added. `cnd diff --json` reports the same two pool fields.
- **Markdown output writes footnotes and citations where their marks are**
  (docs/adr/0034). A footnote edge with a usable span is written `[^label]`
  at its span (the label encoded by `markdown_label`, as its definition's
  is). When the span covers the printed mark (the label itself, or digits,
  punctuation, symbols and superscript characters with no letter), the
  reference replaces it: "Second item.1" becomes `Second item.[^1]`
  instead of keeping the "1" and adding `[^1]` after the block. Over words,
  the words stay and the reference follows them (`the note[^fn]`). A
  citation with a usable span links its printed words to its bibliography
  entry, `[Smith et al.](#smith2024)`, and that entry opens with
  `<a id="smith2024"></a>`. A citation that cannot be placed keeps its
  pandoc marker (`[@label]`, `@label`) on the marker line, unchanged. A
  text-only conversion writes footnotes in place and keeps every citation
  in pandoc notation.
- `cnd.core.render.recording_written_links` also records the citations and
  footnotes a renderer writes in place.
- `markdown_label` moves to `cnd.core.markdown_escape`;
  `cnd.converters.markdown` still exports it.

### Fixed

- Markdown tables: a table whose header cells do not start at row 0 (only in
  the first column, or a header row after data rows) no longer renders as
  broken text; it is one GFM table with an empty header row ahead of the data,
  and no cell is lost.
- Markdown tables: a cell with `rowspan` or `colspan` greater than 1 now
  repeats its text in every position it covers instead of leaving them blank.
- Inline math is written between `$` only when its source is LaTeX; any
  other source (Typst, MathML...) is written as the readable linear text,
  as the block renderer already did. The HTML renderers follow the same
  rule, inline and block. A `$` inside written math is escaped, and a `$`
  in escaped prose is too, so `$5 and then $10` is never read as a formula.
- A mark that crosses a blank line is closed and reopened in each paragraph
  instead of leaving literal `**` in two of them.
- A heading whose text holds a line break is written on one line, and a
  heading level above 6 is written as level 6.
- The default figure placeholder keeps the text of a figure's non-table
  content (a listing's code and paragraphs) in its `summary`.
- `fixtures/structured.cnd`: the "Paramètre" header cell spanned two
  columns over the "Valeur" cell beside it. It now spans one, and
  `fixtures/hashes.json` is regenerated (the table's node hash and the
  document's content hash change).

## [0.11.0] - 2026-12-02

The default Markdown conversion changes for every document with an internal
reference that resolves to a node.

### Added

- `MarkdownRenderer(ref_targets=...)`: the labels a renderer used on its own
  links a `refs` edge to. It needs `escape` and refuses `text_only`.
- `cnd.core.render.providing_ref_targets`: a converter hands a renderer its
  reference targets for one conversion without changing the renderer.
- `cnd.core.render.markdown_anchor(label)`: the anchor id for a label,
  `[A-Za-z0-9._:-]` kept, everything else percent-encoded as UTF-8; a link
  to it is `#` plus the same string.

### Changed

- **Markdown output keeps internal references navigable** (docs/adr/0032):
  `MarkdownConverter` writes a `refs` edge with a usable `text_span` as
  `[text](#anchor)` where its words are, and puts `<a id="anchor"></a>` on
  every node a reference names (in a heading line after the `#`s, at the
  start of a paragraph, on its own line before any other block). A reference
  the renderer could not place becomes `[label](#anchor)` on the marker
  line; an unresolved one keeps its `[label]`. There is no option to turn
  it off. An injected renderer gets the same anchors; one that does not
  escape free text leaves every reference on the marker line as
  `[label](#anchor)`. A text-only conversion writes no anchor and keeps
  every reference as `[label]` on the marker line. Footnotes and citations
  are unchanged.
- `cnd.core.render.recording_written_links` also records the `refs` edges a
  renderer writes inline as links to anchors.

## [0.10.0] - 2026-11-05

The CND format stays **0.5.0**: no model, schema or hash changes. The default
Markdown conversion changes for every document with a spanned link.

### Added

- `link_schemes` on `MarkdownRenderer`, `HtmlNodeRenderer`, `MarkdownConverter`
  and `MarkdownConverter.default_renderer`, checked by
  `cnd.core.urls.allowed_link_schemes`. A consumer that resolves an
  application scheme of its own can let links use it. `javascript`,
  `vbscript` and `data` are always refused, and `is_safe_url` takes the
  allowed set as `extra_schemes` (docs/adr/0031).
- `MarkdownRenderer(links=True)`, and `cnd.core.render.recording_written_links`:
  a per-context record of the links a renderer writes inline, which both
  converters read to place every other link on the marker line.

### Changed

- **Markdown writes a link where its words are** (docs/adr/0031): a `links`
  edge with a usable `text_span` becomes `[text](href)` in its sentence, as
  the HTML converter already writes an anchor. `MarkdownConverter`'s default
  renderer turns this on. The marker line keeps only the links the renderer
  could not place:
  - a link without a span;
  - a link inside a code or math span;
  - the inner one of two overlapping links;
  - a link whose words hold a blank line, or any line break in a heading;
  - a link in a placeholder, in a figure caption composed with its counter,
    or in a table whose cells hold blocks.

## [0.9.0] - 2026-10-18

The SDK implements CND **format 0.5.0** (docs/proposals/0013). This is a
**breaking** format change: a `"0.4.0"` CND does not parse as `"0.5.0"`, and
**every content hash changes** (spec §10, docs/adr/0028). No 0.4 → 0.5
upgrader is shipped (spec §11): producers move by emitting 0.5.

### Added

- **Typst authoring helpers** (docs/adr/0030, extending docs/adr/0023):
  `cnd.document(status:, version:, extra:)` for the document's printed
  status, version and title-page pairs, `cnd.admonition(body, kind:, title:)`
  for callouts, and `cnd.code(body, title:)` for a listing's title.

### Changed

- **Rich text with marks**: prose is a `RichText` with standoff marks
  (emphasis, strong, code, math, …), and the four link families moved
  from the node into its texts (docs/adr/0025).
- **Block containers**: every body lives in `children`, so list items,
  term items, table cells and footnotes hold nodes. `numbering` replaces
  `number` and `counter_label`.
- **Declaration 0.2.0**: texts accept a string shorthand or a full
  `RichText`, and an authored word is `numbering.name`. A 0.1.0 declaration,
  like a CND stamped with another `cnd_version`, is refused with an error
  that names both versions (`declaration-version-unsupported`,
  `cnd-version-unsupported`).
- **Matching v2** (docs/adr/0029, extending docs/adr/0018): runs over the full
  walk with spec §8 paths, keys footnote content by its note's label and
  containers by their nested content too. A last pass reports
  `matched_by: "container-hash"`. `fixtures/matching.json` is now v2.
- **Typst package**: the `cnd.table` parameter is renamed from
  `content_kind:` to `kind:`, after the CND's `table.kind`. The
  `cnd.metadata` state carries the hint under the dedicated key
  `table-kind` (it was `content_kind`), so it never collides with a
  document-level `kind` an author sets; an emitter reads `table-kind`
  and writes `table.kind`.

### Added

- **New nodes and fields**: `admonition` and `layout` nodes, list-item
  checkboxes (`checked`), figure `description`, code `title`, and
  `doc.status`, `doc.version` and `doc.extra`.
- `MarkdownConverter(text_only=True)` and `MarkdownRenderer(text_only=…)`:
  Markdown with no HTML at all.
- HTML output renders `links` edges as `<a class="cnd-link">` around the
  text they span, for safe URLs only.
- `Cnd.to_json()`: the public writer, which omits every default-valued
  field (the result parses back to the same model and the same hash).
- **Hyperlinks in declarations**: a declaration's full text form is the
  CND's `RichText`, so it carries `links` like `refs`, `cites` and
  `footnotes` (spec §12).
- `BaseVisitor.visit(cnd, full=True)` walks the footnotes' content too,
  with spec §8 paths.

## [0.8.0] - 2026-10-11

SDK release 0.8.0 still implements CND **format 0.4.0**: no schema change.

### Changed

- **Figure placeholders carry more context** (docs/proposals/0012): the
  counter label (`counter="Table"`), a table's size (`rows`, `cols`) and
  its first-column labels (`row_labels`, capped at 20) join the existing
  attributes. Attribute values are now escaped (`\`, `"`, line breaks,
  `]]`), so every placeholder stays one parseable line.

## [0.7.0] - 2026-10-10

SDK release 0.7.0 still implements CND **format 0.4.0**: no schema change.

### Changed

- **Spec §2, "Decorative content"** (docs/proposals/0011): content the
  source marks as decorative — Typst `pdf.artifact`, tagged-PDF artifacts,
  HTML `aria-hidden` — is never emitted: no node, no text, no pool entry,
  no link edge. Producer behaviour only; no schema change.

### Fixed

- **Markdown output keeps the CND's structure** under a CommonMark parser.
  These fixes apply to every `MarkdownRenderer`, escaping on or off, so the
  text produced by `MarkdownRenderer()` changes for quotes, ordered and
  nested lists, table cells, image alt text and destinations, and childless
  inline figures:
  code fences grow past any backtick run in the code; ordered items print
  their own `number`; nested list items are indented to their parent's
  content column (three spaces under `1.`, not two); table cells escape `|`
  and turn line breaks into `<br>`; quotes are prefixed with `>`, and so are
  their attribution lines; image destinations with spaces or parentheses
  are wrapped in `<…>` and alt text escapes `[`/`]`; an inline-mode figure
  with no children renders its caption line, which composes the counter
  label and the number.

### Added

- `cnd.decorative(body)` in the Typst package (`src/cnd/typst/cnd.typ`):
  marks content as decorative (it is `pdf.artifact`), so producers never
  emit it (spec §2).
- `MarkdownRenderer(escape=…, heading_numbers=…)`, both off by default, and
  `cnd.core.markdown_escape` (`escape_inline`, `escape_block`).
  `MarkdownConverter`'s default renderer turns both on: free text in
  paragraphs, headings, list items, terms, table cells, quotes and
  captions is escaped and headings carry their number. Free text in the
  footnote and bibliography sections is not escaped yet.
- `render_list_markdown` and `render_table_markdown` take an `escape=`
  keyword, applied to each item's or cell's text.

## [0.6.0] - 2026-09-22

SDK release 0.6.0 implements CND **format 0.4.0**.

### Added

- **`links`, a fourth forward-only link family** (docs/adr/0024) —
  `LinkRef{href, text_span?}` on every node, defaulting to `[]`. Unlike
  `refs`/`cites`/`footnotes` it is keyed by `href`, not by `label`: its
  target is outside the CND by construction, so it has no resolution
  domain and no dangling state. `cnd_version` moves to **0.4.0**
  (spec §11) — additive, so a `"0.3.0"` CND with no `links` field parses
  and validates unchanged. This does change every node's content hash
  (§10): `links` is not excluded from the hashable field set, so a
  persisted `"0.3.0"`-era hash, or another implementation's vectors
  calibrated against a pre-0.4.0 `fixtures/hashes.json`, is not
  comparable to one computed under `0.4.0`.

## [0.5.0] - 2026-08-25

### Added

- **Pure-Typst authoring package** (`src/cnd/typst/cnd.typ`,
  docs/adr/0023) — a single-file Typst module authors import as
  `#import "/cnd.typ"` to mark up documents for CND extraction. It owns
  the `"cnd.metadata"` state key (the only contract between authored
  documents and an extractor); `cnd.table(body, content_kind: ...)` takes
  the built content rather than wrapping the `table` call, so `raw`
  snippet span provenance survives. Exported as a module, not a dict:
  Typst cannot call functions stored in dict fields directly
  (`#cnd.table(...)` would fail), so the file's module binding is the
  public surface. The entries below shipped in the `v0.4.0` tag but were
  left under Unreleased at that cut; they are documented here.
- **The builder** (`cnd.builder`, docs/adr/0019) — `build(decl,
  numbering=False)` compiles a declaration into a validated CND: mints
  ids, derives `heading_path` and ordered-list ordinals (the
  `DeclListItem` rebase rule), passes authored text through
  byte-for-byte, and never sets `location`. Enforcement is
  build-then-validate — the referential invariants stay implemented
  once, and failures raise `BuildError` with the full violation list
  rewritten label-first. The opt-in counter engine applies one fixed
  house style (dotted headings with skipped levels as `0`, per-kind
  figure ordinals, `"(n)"` on block math) and never invents
  `counter_label` words. Ships as the `cnd build` conformance verb
  (ADR 0020, YAML input behind the new `[yaml]` extra) and the
  `declaration → expected CND` fixture pairs under
  `fixtures/declaration/` (comparison rule: equal after erasing every
  `id` and `built_at`).
- **Outbound converters** (`cnd.converters`, docs/proposals/0007) — a
  converter turns a whole `Cnd` into one complete standalone document,
  built on top of a `NodeRenderer`: it walks the tree in reading order,
  delegates each node's body to the renderer, and owns what only exists
  at document scope (front matter, section assembly, pool sections with
  their markers resolved by label). `MarkdownConverter` emits a real
  `.md` file with YAML front matter; `HtmlConverter` emits a full
  standalone `.html` document and carries the `HtmlNodeRenderer` it is
  built on. `convert(cnd)` returns a `ConversionResult` — the document
  plus per-document `warnings` (unresolved labels, out-of-domain link
  families, a bibliography entry with no `formatted` string). Losses that
  are the same for every document are documented in each converter's
  docstring instead. Zero new dependencies; nothing here is normative
  (spec §7) and **no direction round-trips**.
- Golden converter documents in `tests/golden/`, regenerated by
  `scripts/regen_converters_golden.py`.

- **The declaration schema** (`schema/cnd-declaration.schema.json`,
  docs/adr/0019, proposal 0009) — the source form the builder compiles
  into a CND, for producers with neither ids nor pagination to offer. It
  is **the CND minus everything the builder derives**: a declaration node
  has no `id`, `location`, `number`, `counter_label` or `heading_path`,
  keeping only authored content and the label-keyed links. Modelled in
  `cnd.declaration` and generated from those models like the CND schema
  (ADR 0004), so it cannot drift; it carries its own `declaration_version`
  (0.1.0), independent of `cnd_version`. **Non-normative** — an SDK
  surface, not part of the format (spec §12).
  `pyyaml` joins the dev dependencies to parse the `.decl.yaml` fixture;
  the models themselves import no YAML, so the core stays zero-dependency.

### Known gaps

- `format_bib_entry` prefers `BibEntry.formatted` and, when it is `None`,
  composes a minimal unstyled reference from the lifted fields. It is not
  a citation-style engine and does not read `BibEntry.fields`.
- The `cnd → doclang` target of docs/proposals/0007 is not started, so
  that proposal stays `draft`.

## [0.4.0] - 2026-07-23

SDK release 0.4.0 implements CND **format 0.3.0** (`cnd_version: "0.3.0"`).
The wave is docs/proposals/0008, carrying ADRs 0015-0017 and 0021.

### Changed (breaking)

- **"Manifest" is retired from the vocabulary** (docs/adr/0021): the built
  artifact is *the CND* (`.cnd`), the source form is *the declaration*.
  `CndManifest` -> `Cnd`, `src/cnd/core/manifest.py` -> `cnd.py`,
  `spec/schema/cnd-manifest.schema.json` -> `schema/cnd.schema.json`.
- **Links carry the target label only** (docs/adr/0017, superseding 0002):
  `id` is removed from `refs`/`cites`/`footnotes`; an edge is
  `{label, text_span?}`. Labels are globally unique within a CND, and the
  `link.label == target.label` mirror is gone as vacuous. `incoming()`
  re-keys from UUID to label, and the new `Cnd.resolve(label)` is the
  label index. An edge keys on the label because an id is not durable
  (docs/adr/0015) — an edge carrying one would expire at the next build.
- **`raw_typst` -> `raw: {format, value}`** on `table`, `math`, `figure`.
  A bare string dropped the language a consumer needs in order to decide
  whether to attempt a parse.
- **`heading.numbering`, `math.numbering` and `figure.fig_number` collapse
  into one nullable `number`**, carrying the resolved value as displayed
  (`"2.1.1"`, `"(1)"`, `"3"`) — never the pattern, and never the
  counter-label word, which bakes a locale into data.
- **`location` is nullable and pagination is all-or-nothing.** A markdown
  or hand-authored source has no pages, and `page: 1` there fabricates
  data. `Cnd.paginated` is derived, not a field. `page_index`/`page_count`
  on a traversal context are now `int | None` — undefined, not zero.
- **`BibEntry.rendered` -> `formatted`, nullable** (requiring it
  presupposes a style engine ran), and **`BibEntry.raw` -> `fields`**,
  since `raw` now means `{format, value}` on nodes.
- **`compiled_at` -> `built_at`**; the top-level `doc_hash` becomes
  **`source: {type, hash, uri?}`**, kept separate from `doc` because the
  work and the input artifact are different identities.
- `doc.authors` gains a `[]` default, matching `keywords`.

### Added

- **`validate(cnd)`** — the invariants JSON Schema cannot express: global
  label uniqueness, per-family link domains, pagination all-or-nothing,
  and the `BibEntry` content floor. Returns every violation rather than
  the first.
- **`node_hash()` / `content_hash()`** (docs/adr/0016) — derived, never
  serialized. RFC 8785 (JCS) over the hashable subset, strings normalised
  to NFC first. Adds `rfc8785` as a dependency: ECMAScript number
  formatting is where an independent implementation silently diverges.
- **Spec sections 8-10** now state traversal semantics, validation and
  hashing normatively, answering the two questions docs/adr/0019 left
  open: the out-of-tree pools do **not** enter reading order, and the
  three link families are enumerated in a fixed order that carries no
  positional claim (`text_span` is the only positional truth).
- **The `cnd` conformance CLI** (ADR 0020) — `validate`, `hash` and
  `inspect`, with `--json` output and exit codes as part of the contract
  (`0` conformant, `1` not). It is the executable oracle of the fixture
  corpus: the tool an SDK author in another language uses to answer "does
  my implementation agree?". This is **three of the five** conformance
  verbs ADR 0020 specifies: `build` (from a declaration) and
  `reconcile`/`diff` await the features they act on, and the corpus
  likewise carries two of the four required vector kinds. `cnd declare`
  is a different kind of absence — it belongs with the producers
  permanently, since bundling it would make the hub depend on a
  satellite.
- **`reconcile(new, previous)`** — id inheritance, the other half of
  ADR 0018. A standalone `CND x CND -> CND` pass, not a build parameter,
  so it serves both doors. Because edges name their target by label
  (ADR 0017) it rewrites node and pool ids only, never chasing an id
  through a link family. The two guards ADR 0018 requires — the remap is
  injective, and no inherited id collides with a freshly minted one — are
  checked before anything is applied, since both are properties of the
  *matcher* and a future matcher version that broke one must fail loudly
  rather than corrupt a document.

  Two deliberate deviations from ADR 0018's text, recorded here because
  the ADR is `accepted` and cannot be edited to match: it returns a
  `Reconciliation` wrapping the CND alongside inherited/minted counts
  rather than a bare `Cnd`, and it takes `only_exact=True` to restrict
  inheritance to label matches. Both are SDK affordances beyond the
  decision, not changes to it — ADR 0018 is explicitly non-normative and
  SDK-only (ADR 0006), so no implementation is bound to this signature.
- **`cnd diff`** joins the conformance CLI, bringing it to four of the
  five verbs ADR 0020 names; only `build` still awaits the declaration.
- **`pool_entry_hash()`** made public — the per-pool-entry hash
  `content_hash` already folded, exposed because the pool diff keys on it.
- **`fixtures/reconcile/` + `matching.json`** — the third of the four
  vector kinds ADR 0020 §4 requires, and the one ADR 0018 names as its
  own consequence. Seven pairs, one per matcher pass plus the combined
  case the ADR documents as a failure, which is **pinned as a failure**
  so nobody quietly "fixes" the corpus to hide it. Matching v1 is a
  versioned reference algorithm rather than a normative rule, which is
  exactly why it needs vectors: a rule can be read off the spec, a
  heuristic can only be reproduced by pinning its output.
- **Conformance vectors** in the corpus: `fixtures/hashes.json`
  (CND -> expected hash) and `fixtures/traversal.json`
  (CND -> expected id sequence), regenerated by `scripts/`.
- **`fixtures/unpaginated.cnd`** — the case this wave makes possible: no
  locations, a bibliography entry with structured fields and no
  `formatted`, omitted metadata defaults.
- **`counter_label`** on `heading`/`math`/`figure` (proposal 0010) — the
  word displayed in front of `number` ("Figure", "Tabelle"), as resolved
  in the document's language. Splitting it out of `number` was right;
  dropping it was not. A producer resolves it from the element kind and
  the language using a table no consumer has, and for an author-defined
  `kind` there is no table at all — the author supplies the word and
  nothing else in the CND encodes it. Excluded from the content hash for
  the same reason `number` is.

## [0.3.0] - 2026-07-18

SDK release 0.3.0 implements CND **format 0.2.0** (`cnd_version: "0.2.0"`).

### Changed (breaking)

- **Forward-only cross-references** (docs/adr/0008): `refs_from` is removed
  from every node; `refs_to` is renamed to `refs`. The reverse index is now
  derived, never serialized — use the new `CndManifest.incoming(node_id)`,
  built lazily and cached on the instance.
- **`to_text()` removed from every node**, along with
  `cnd.core.node_text.render_node_text()`. Nodes are pure data; rendering
  moved to a renderer hierarchy in `cnd.core.render`: the `NodeRenderer`
  ABC (one method per node type plus a concrete `render()` dispatch) and
  `MarkdownRenderer`, whose table/figure verbosity is constructor
  configuration (`tables=` / `figures=`: `"placeholder"` | `"inline"` |
  `"auto"`). "Raw" is not a renderer — it is Pydantic's own
  `repr()`/`model_dump_json()`.
- **`FigureNode` is now a wrapper node**: it gains `children` and loses
  `path` and `alt` (moved to the new `ImageNode`). `kind` remains an open
  string counter/label selector, never a content discriminator. Nested
  figures (subfigures) are allowed.
- **`TableNode` loses `caption` and `fig_number`** — they live on the
  wrapping `FigureNode`. A bare table is a `TableNode` with no wrapper; no
  deprecated fields are left behind.
- **Traversal descends into every children-bearing node** (`heading` and
  now `figure`); prune with a `stop_predicate` to treat figures as atomic.
- **`NodeLocation` reduced to layout facts only** (docs/adr/0012): a single
  `page` field (the page the node begins on). `span`, `page_span`,
  `parent_span`, `span_count`, and `NodeLocation`'s span-based ordering are
  removed. Reading order is now a normative invariant of the tree, and the
  traversal engine derives positions onto every `NodeTraverseContext`:
  `doc_index`/`doc_count`, `sibling_index`/`sibling_count`,
  `page_index`/`page_count` (1-based; totals from a cached pre-pass;
  pruning does not shift positions).
- `cnd.core.node_text` is now internal plumbing for renderers:
  `figure_node_placeholder` removed, `table_node_placeholder` and
  `render_table_markdown` no longer emit caption/number (the wrapper owns
  them), `_header_row_text` renamed to `header_row_text`.
- `NodeDisplayVisitor` consumes a `NodeRenderer` for text previews
  (`renderer=` parameter), displays `refs`/`cites`/`footnotes` (with spans)
  instead of `refs_to`/`refs_from`, and handles the new node types.

### Added

- **Link families on every node**: `refs: list[NodeRef]`,
  `cites: list[CiteRef]` (resolving in the bibliography pool, with `form`
  and `supplement`), `footnotes: list[FootnoteRef]` (resolving in the
  footnotes pool). All share the `{id, label, span?}` skeleton; `span` is
  an optional `[start, end)` pair of Unicode code-point offsets into the
  containing node's rendered text (additive to the canonical `NodeRef`
  shape — docs/adr/0002 intact).
- **Top-level pools on the manifest**: `bibliography: list[BibEntry]`
  (rendered string + curated typed subset + lossless `raw` JSON
  passthrough) and `footnotes: list[Footnote]` (flat text). Ids are
  globally unique across nodes and pool entries.
- **New node types**: `TermsNode` (`type: "terms"`, definition list of
  `TermItem` pairs) and `ImageNode` (`type: "image"`, leaf image with
  `path`/`alt`).
- New fixture `fixtures/rich_content_manifest.json` exercising terms,
  figure-wrapping-code, images, citations + bibliography, and footnotes.

### Format

- `cnd_version` bumped `0.1.0` → `0.2.0`; spec §5 rewritten (forward-only
  edges, link families, standoff spans, global id uniqueness), new
  out-of-tree entities section, node-type updates (figure wrapper, image,
  terms, table without caption), rendering documented as SDK non-normative.

## [0.2.0] - 2026-07-16

- Previous release: manifest models, `to_text()` rendering,
  `content_kind`-aware table rendering, display visitor, JSON Schema
  generation and fixtures.
