"""Escaping free text for CommonMark/GFM output.

A CND carries plain text. Written into Markdown unescaped, that text can
change the document's structure: a paragraph reading ``1. Keep`` becomes
a list, ``<name>`` becomes inline HTML, ``*`` becomes emphasis. These
helpers escape exactly the characters that would start such syntax, and
leave the rest readable (an intraword ``_`` or a backslash before a
letter stays as written).
"""

import re

_ASCII_PUNCT = set("!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~")
# "$" is always escaped: with a math extension on, two of them in prose
# (``$5 and then $10``) would read as an inline formula.
_ALWAYS = set("*`[]~$")
_ENTITY = re.compile(r"&(?:#[0-9]{1,7}|#[xX][0-9a-fA-F]{1,6}|[A-Za-z][A-Za-z0-9]{1,31});")
_HEADING = re.compile(r"^( {0,3})(#{1,6})(?=[ \t]|$)")
_QUOTE = re.compile(r"^( {0,3})>")
_BULLET = re.compile(r"^( {0,3})([-+])(?=[ \t]|$)")
_ORDERED = re.compile(r"^( {0,3})(\d{1,9})([.)])(?=[ \t]|$)")
_UNDERLINE = re.compile(r"^( {0,3})(=+|-+)[ \t]*$")
# A GFM table delimiter row: only pipes, colons, dashes and blanks, with at
# least one pipe and one dash. Over-matching is harmless (one extra backslash).
_TABLE_DELIMITER = re.compile(r"^( {0,3})(?=[|:\- \t]*\|)(?=[|:\- \t]*-)[|:\- \t]*$")
_DASH_BREAK = re.compile(r"^( {0,3})(?:-[ \t]*){3,}$")


def escape_inline(text: str) -> str:
    """Escape characters that start inline syntax anywhere in a line."""
    out: list[str] = []
    n = len(text)
    for i, ch in enumerate(text):
        nxt = text[i + 1] if i + 1 < n else ""
        prev = text[i - 1] if i > 0 else ""
        if ch == "\\":
            out.append("\\\\" if not nxt or nxt in _ASCII_PUNCT or nxt in "\r\n" else "\\")
        elif ch in _ALWAYS:
            out.append("\\" + ch)
        elif ch == "_":
            out.append("_" if prev.isalnum() and nxt.isalnum() else "\\_")
        elif ch == "<":
            out.append("\\<" if nxt and (nxt.isascii() and nxt.isalpha() or nxt in "/!?") else "<")
        elif ch == "&":
            out.append("\\&" if _ENTITY.match(text, i) else "&")
        else:
            out.append(ch)
    return "".join(out)


def _escape_line_start(line: str) -> str:
    if m := _HEADING.match(line):
        return f"{m.group(1)}\\{line[len(m.group(1)):]}"
    if m := _QUOTE.match(line):
        return f"{m.group(1)}\\{line[len(m.group(1)):]}"
    if m := _BULLET.match(line):
        return f"{m.group(1)}\\{line[len(m.group(1)):]}"
    if m := _ORDERED.match(line):
        cut = len(m.group(1)) + len(m.group(2))
        return f"{line[:cut]}\\{line[cut:]}"
    if m := (
        _UNDERLINE.match(line) or _DASH_BREAK.match(line) or _TABLE_DELIMITER.match(line)
    ):
        return f"{m.group(1)}\\{line[len(m.group(1)):]}"
    return line


def escape_block(text: str) -> str:
    """``escape_inline`` plus a block marker at the start of any line."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return "\n".join(_escape_line_start(line) for line in escape_inline(text).split("\n"))


_DESTINATION_NEEDS_BRACKETS = re.compile(r"[\x00-\x20()<>\x7f]")


def escape_destination(url: str) -> str:
    """``url`` as a link destination that parses back to ``url`` (a few
    characters percent-encoded).

    CommonMark decodes backslash escapes and entities inside a
    destination, so ``\\`` and ``&`` are escaped: ``javascript&colon;``
    must not become ``javascript:`` once parsed. A destination holding a
    space, a control character, a parenthesis or an angle bracket is
    wrapped in ``<…>``; a line ending, which no destination may hold, is
    percent-encoded.
    """
    escaped = url.replace("\\", "\\\\").replace("&", "\\&")
    escaped = escaped.replace("\r", "%0D").replace("\n", "%0A")
    if _DESTINATION_NEEDS_BRACKETS.search(escaped):
        return "<" + escaped.replace("<", "%3C").replace(">", "%3E") + ">"
    return escaped


_LABEL_SAFE_PUNCTUATION = frozenset("-._:")


def _fold_stable(ch: str) -> bool:
    """Whether every way a reader compares labels leaves ``ch`` itself.

    CommonMark says "Unicode case fold" (Python ``casefold``); markdown-it
    and other JavaScript readers lower then upper. A character kept by
    ``markdown_label`` must be a fixed point of both, and its upper-case
    form must lower back to it, so two kept characters never meet: this
    is what sends dotless ``ı`` (which uppercases to ``I``) to an escape.
    """
    return ch.casefold() == ch and ch.lower() == ch and ch.upper().lower() == ch


def markdown_label(label: str) -> str:
    """``label`` as Markdown output writes it in a footnote or a bracketed
    label (``cnd.converters.markdown`` re-exports it): letters, digits
    (any script) and ``-._:`` as they are when case folding leaves them
    unchanged, every other character percent-encoded as UTF-8 (``%``
    included).

    A label is free text (spec §4), but a GFM footnote label stops at a
    space or a ``]`` and a bracketed marker must not turn into a link or
    HTML. The mapping is injective — ``urllib.parse.unquote`` undoes it —
    and it stays injective under the case-insensitive comparison
    CommonMark, GFM and markdown-it apply to labels: an upper-case
    letter, ``ß``, a final sigma, a ligature or a dotless ``ı`` is
    encoded, so ``Fn`` and ``fn`` never meet (only the hex digits of an
    escape change case, and they decode the same either way). A footnote marker and its definition,
    written through this one function, still match.
    """
    return "".join(
        ch
        if (ch.isalnum() or ch in _LABEL_SAFE_PUNCTUATION) and _fold_stable(ch)
        else "".join(f"%{byte:02X}" for byte in ch.encode("utf-8", "surrogatepass"))
        for ch in label
    )
