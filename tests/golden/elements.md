---
title: "Elements of format 0.5"
lang: "en"
status: "Approved"
version: "1.2"
extra:
  "client": "ACME"
  "reference": "PRJ-042"
cnd_version: "0.5.0"
built_at: "2026-10-13T00:00:00+00:00"
---

# Section 1 Elements of format 0.5

Pressure **rose** 10<sup>3</sup> times, see [Theorem 1](#thm-main) and the note[^fn-detail], after [Knuth](#knuth1984): $E = m c^2$ holds.

> [!WARNING]
> **Careful**
>
> Never edit a CND in place.

1. [x] Compile the source
   - with fonts
2. [ ] Validate the output

***Mark***
: A standoff span with a kind.

  Marks of different kinds may overlap.

| Station | hPa |
| --- | --- |
| Brest | 1013 |

![Before](a.png)

![After](b.png)

<a id="thm-main"></a>

Energy and mass are equivalent.

*Theorem 1: Mass–energy equivalence*

States that energy equals mass times the speed of light squared.

> First paragraph of the quote.
>
> Second paragraph.
>
> — *A. Einstein*

main.py
```python
print('hi')
```

```math
a^2 + b^2 = c^2
```
(1)

## Footnotes

[^fn-detail]: Details live here.

    A second paragraph, with `code`.

## Bibliography

- <a id="knuth1984"></a>**knuth1984** — Knuth, D. *The TeXbook*. Addison-Wesley, 1984.
