# Documentation index

One line per active document. Update this file in the same commit as any
new or superseded ADR/proposal. See `CLAUDE.md` for the documentation
conventions.

## ADRs (docs/adr/)

| # | Title | Status |
|---|---|---|
| [0001](adr/0001-record-architecture-decisions.md) | Record architecture decisions as ADRs | accepted |
| [0002](adr/0002-canonical-noderef-only.md) | Canonical NodeRef `{id, label}` form only | superseded by 0017 |
| [0003](adr/0003-apache-2-license.md) | Apache-2.0 license | accepted |
| [0004](adr/0004-schema-generated-from-models.md) | JSON Schema generated from the models | accepted |
| [0005](adr/0005-display-as-optional-extra.md) | Display as an optional extra | accepted |
| [0006](adr/0006-scope-manifest-only.md) | Scope: manifest representation only | accepted |
| [0007](adr/0007-publish-to-pypi.md) | Publish `cnd-sdk` to PyPI | proposed |
| [0008](adr/0008-forward-only-cross-reference-edges.md) | Forward-only cross-reference edges | accepted |
| [0009](adr/0009-out-of-tree-referenceable-entities.md) | Out-of-tree referenceable entities; pools and typed link families | proposed |
| [0010](adr/0010-figure-as-wrapper-node.md) | Figure is a wrapper node; content keeps its own node type | proposed |
| [0011](adr/0011-rendering-as-sdk-renderer-hierarchy.md) | Rendering is an SDK renderer hierarchy; nodes are pure data | proposed |
| [0012](adr/0012-location-is-page-only-positions-derived.md) | NodeLocation carries layout facts only (page); positions are SDK-derived | accepted |
| [0013](adr/0013-rename-link-span-to-text-span.md) | Rename the link-family `span` field to `text_span` | accepted |
| [0014](adr/0014-relation-to-doclang.md) | CND's relation to DocLang — coexistence and interoperability, not convergence | accepted |
| [0015](adr/0015-cnds-immutable-ids-not-durable.md) | CNDs are immutable build artifacts; node ids are not durable | accepted |
| [0016](adr/0016-content-hashing.md) | Derived content hashing — canonical serialisation and excluded presentation state | superseded by 0028 |
| [0017](adr/0017-cross-references-resolve-by-label.md) | Cross-references resolve by target label; drop the id from link families | accepted |
| [0018](adr/0018-reconciliation-reference-algorithm.md) | Reconciliation (diff, id inheritance) is a versioned reference algorithm, not a format guarantee | accepted, extended by 0029; `moved` and footnote pool matching superseded by 0033 |
| [0019](adr/0019-production-topology-two-doors.md) | Production topology — a declarative door and a direct door over one shared contract | accepted |
| [0020](adr/0020-repository-as-conformance-hub.md) | The repository is a conformance hub; the hub ships a conformance CLI | accepted |
| [0021](adr/0021-artifact-naming-and-file-identity.md) | Artifact naming and file identity — the CND and the declaration | accepted |
| [0022](adr/0022-rust-succession-plan.md) | Rust succession plan — Python is the reference until the format freezes | proposed |
| [0023](adr/0023-pure-typst-authoring-package.md) | Pure-Typst authoring package for CND metadata | accepted, extended by 0030 |
| [0024](adr/0024-hyperlinks-as-a-node-family.md) | Hyperlinks are a fourth forward family, href-keyed and outside label resolution | accepted |
| [0025](adr/0025-inline-edges-belong-to-rich-text.md) | Inline edges belong to rich text, not to the node | accepted |
| [0026](adr/0026-open-vocabularies.md) | Open vocabularies — known values, free values, a fallback per field | accepted |
| [0027](adr/0027-no-compatibility-guarantee-before-1-0.md) | No compatibility guarantee before format 1.0.0 | accepted |
| [0028](adr/0028-content-hashing-0-5.md) | Content hashing, 0.5 amendments — defaults dropped, nested nodes excluded, paths in the document hash | accepted |
| [0029](adr/0029-matching-v2.md) | Matching v2 — the full walk, spec §8 paths and container keys | accepted, extends 0018; footnote keying superseded by 0033 |
| [0030](adr/0030-typst-authoring-markers.md) | Typst authoring markers — labelled metadata and a code-title state key | accepted, extends 0023 |
| [0031](adr/0031-markdown-links-where-their-words-are.md) | Markdown writes a hyperlink where its words are, and a caller may allow its own schemes | accepted, extended by 0032 (which replaces its decision 4 for `refs`) |
| [0032](adr/0032-markdown-internal-references-link-to-anchors.md) | Markdown output keeps internal references navigable — references link to anchors | accepted, extends 0031; its decision 5 replaced by 0034 |
| [0033](adr/0033-matching-v3.md) | Matching v3 — footnotes matched on their content, `moved` for real moves only | accepted, extends 0018, supersedes parts of 0018 and 0029 |
| [0034](adr/0034-markdown-citations-and-footnotes-in-place.md) | Markdown writes citations and footnotes where their marks are | accepted, extends 0032 (replaces its decision 5) |

## Proposals (docs/proposals/)

| # | Title | Status |
|---|---|---|
| [0001](proposals/0001-configurable-table-figure-rendering.md) | Configurable table/figure rendering in `to_text()` | implemented, superseded by 0006 |
| [0002](proposals/0002-table-content-kind-auto-classification.md) | Automatic classification for `TableNode.content_kind` | superseded by 0013 |
| [0003](proposals/0003-cross-document-references.md) | Cross-document references | draft |
| [0004](proposals/0004-terms-footnote-citation-bibliography-nodes.md) | Terms nodes; footnote and bibliography pools; typed citation edges | implemented |
| [0005](proposals/0005-figure-wrapper-image-node.md) | Figure as a wrapper node; new `ImageNode`; `TableNode` loses its caption | implemented |
| [0006](proposals/0006-multi-format-rendering.md) | Multi-format rendering via renderer classes; remove `to_text()` | implemented |
| [0007](proposals/0007-outbound-converters.md) | Outbound converters — a whole CND to a complete document artifact | draft (markdown + html shipped; doclang not started) |
| [0008](proposals/0008-cnd-0.3.0-format-changes.md) | CND 0.3.0 format changes — field audit, provenance, and label-keyed links | implemented |
| [0009](proposals/0009-declarative-and-direct-producers.md) | Declarative and direct producers — bringing foreign formats into CND | draft |
| [0010](proposals/0010-counter-label.md) | Capture the counter label as its own field, beside the number | implemented |
| [0011](proposals/0011-decorative-content.md) | Content marked decorative is never emitted | implemented |
| [0012](proposals/0012-placeholder-context.md) | Figure placeholders carry every piece of context the node holds | implemented |
| [0013](proposals/0013-cnd-0.5.0-rich-text-and-block-containers.md) | CND 0.5.0 — rich text, block containers, and the elements a document actually uses | implemented |
| [0014](proposals/0014-graph-and-chart-nodes.md) | Graph and chart nodes: what a diagram ties together and what a chart plots, as structure | implemented |
| [0015](proposals/0015-latex-of-a-formula.md) | A formula carries its LaTeX beside its source | implemented |
