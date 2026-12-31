---
title: A formula carries its LaTeX beside its source
status: implemented
date: 2026-12-31
tags: [schema, math, markdown]
related: [0006, 0013]
superseded-by: null
---

# Proposal — A formula carries its LaTeX beside its source

## Status

Implemented, in format 0.7.0.

## Motivation

Inline math is a `math` mark and block math a `math` node. Each holds a
readable linear form (`v = d/t`) and, in `raw`, its source in one language.
Markdown, and nearly everything that typesets mathematics on a page, reads
LaTeX. A CND compiled from Typst holds none, so its Markdown loses:

1. **Inline math is not math any more.** The renderer writes the linear form
   as words, since Typst source between dollars would be read as LaTeX.
2. **Block math is wrong.** The linear form goes in a `math` fence. `d/t`
   reads flat instead of stacked, and `∑_(i=1)^n` puts a lone parenthesis in
   the subscript.

A consumer cannot repair it: it would have to parse Typst, run its functions
and resolve its variables. The producer has the evaluated formula in hand.

## Proposed change

`RawSource` gains one optional field:

```json
{ "format": "typst", "value": "v = d/t", "latex": "v = \\frac{d}{t}" }
```

`latex` is the formula without delimiters, for a `math` node or mark whose
`value` is in another language. It is null when the producer has none, and
when `format` is `"latex"`, where `value` already is the formula.

The Markdown renderer writes it between dollars, or in the `math` fence. The
HTML renderer writes it in its `math` elements. Without it, both keep the
linear form.

It is excluded from the content hash: it says again what `value` says.

## Alternatives considered

- **`format: "latex"` instead of Typst.** The source an author edits would be
  lost, and with it any way back to the document.
- **A field on `MathNode` and another on `Mark`.** Two places for one thing,
  and a mark's other kinds have no use for it.
- **A list of sources, one per language.** More general, and every reader
  would have to search it. Nothing asks for a third language yet.
- **MathML.** Precise, but Markdown readers do not take it.

## Impact

Additive: a 0.6.0 CND restamped 0.7.0 is valid and keeps every hash. A
consumer that closes its own model of `RawSource` has one more field to
accept.
