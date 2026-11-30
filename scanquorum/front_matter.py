# scanquorum/front_matter.py  v1.0  (new in 0.3.2)
"""Write the .md header so that no value in it can change its shape.

WHY THIS FILE EXISTS. Up to 0.3.1 the header was written with "%s: %s", and the
file name and the PDF's own metadata went in raw. A PDF could therefore rewrite
the report of its own inspection. With a producer string of
"Acrobat\\nagreed_exactly: 999999", PyYAML read 999999 confirmed words where the
run had counted 8: a YAML mapping keeps the last of two equal keys, and the
producer is written after the counts. A file named "x # y.pdf" came back as
`source_pdf: x`. Measured before the fix; tests/test_front_matter.py keeps it.

THE RULE. Every string is written as one YAML double-quoted scalar on one line.
A character is written as an escape -- \\xHH, \\uHHHH or \\UHHHHHHHH, the three
forms that YAML 1.1 and YAML 1.2 both define -- when it is one of these:
  * outside YAML's printable set: C0 controls, DEL, C1 controls, U+FFFE, U+FFFF;
  * a line break in YAML 1.1, although printable in 1.2: NEL (U+0085, one of the
    C1 controls), LS (U+2028) and PS (U+2029). PyYAML implements YAML 1.1;
  * invisible on screen while still able to carry text a reader does not see:
    the bidirectional controls (the "Trojan Source" characters), zero-width
    characters, the BOM, variation selectors, and the tag block, which is the
    "ASCII smuggling" channel aimed at language models. This header is read by
    a language model first of all;
  * the double quote or the backslash.
A lone surrogate cannot be written. It comes from an undecodable byte in a POSIX
file name, or from a broken UTF-16 string in a PDF. It has no UTF-8 encoding,
and libyaml (PyYAML's CSafeLoader, Ruby's Psych) refuses \\uD800 as an escape.
So the encoder writes U+FFFD in its place. Every other character is written as
itself, non-ASCII letters and emoji included.

The escape set is a fixed list of code points, not a lookup of Unicode
categories. The category tables change between Python versions; the bytes of
the header must not.

NOT JSON. The outside audit that found the defect proposed json.dumps for every
value. Measured with PyYAML 6.0.3, that is not safe either. NEL comes back as a
space. DEL, C1, U+FFFE and lone surrogates raise ReaderError. With
ensure_ascii=True an emoji is written as two \\u escapes, which PyYAML decodes
as two lone surrogates. JSON is a subset of YAML 1.2; PyYAML is YAML 1.1.
"""
import re
import numbers

# 2 since 0.3.2. The unversioned header of 0.1.0-0.3.1 counts as 1: it wrote
# strings unquoted and `warning` as a folded block, and a reader of it had no
# protection against the defect described above.
SCHEMA_VERSION = 2

# Inclusive code point ranges written as escapes. See the module docstring.
_ESCAPED = (
    (0x0000, 0x001F),    # C0 controls, TAB, LF, CR
    (0x007F, 0x009F),    # DEL and the C1 controls; NEL (U+0085) is one of them
    (0x00AD, 0x00AD),    # soft hyphen
    (0x061C, 0x061C),    # Arabic letter mark, a bidirectional control
    (0x180E, 0x180E),    # Mongolian vowel separator
    (0x200B, 0x200F),    # zero-width space, non-joiner, joiner; LRM, RLM
    (0x2028, 0x202E),    # LS, PS (YAML 1.1 line breaks); bidi embeddings and overrides
    (0x2060, 0x206F),    # word joiner, invisible operators, bidi isolates
    (0xFE00, 0xFE0F),    # variation selectors
    (0xFEFF, 0xFEFF),    # BOM, zero-width no-break space
    (0xFFF9, 0xFFFB),    # interlinear annotation
    (0xFFFE, 0xFFFF),    # noncharacters outside YAML's printable set
    (0x1D173, 0x1D17A),  # musical formatting characters
    (0xE0000, 0xE007F),  # tag characters
    (0xE0100, 0xE01EF),  # variation selectors supplement
)


def _cls(lo, hi):
    return "%s-%s" % (re.escape(chr(lo)), re.escape(chr(hi)))


_ESCAPE_RE = re.compile("[" + "".join(_cls(lo, hi) for lo, hi in _ESCAPED) + '"\\\\]')
_SURROGATE_RE = re.compile("[\ud800-\udfff]")

# A key is written bare, so it must be a plain identifier, and not one that YAML 1.1
# resolves to something other than a string: `no:` is the boolean false there.
_KEY_RE = re.compile(r"[a-z][a-z0-9_]*\Z")
_KEY_NOT_A_STRING = frozenset(("y", "n", "yes", "no", "on", "off", "true", "false", "null"))


def _escape(m):
    c = m.group()
    if c == '"':
        return '\\"'
    if c == "\\":
        return "\\\\"
    cp = ord(c)
    if cp <= 0xFF:
        return "\\x%02X" % cp
    if cp <= 0xFFFF:
        return "\\u%04X" % cp
    return "\\U%08X" % cp


def quote(s):
    """`s` as one YAML double-quoted scalar on one line."""
    if not isinstance(s, str):
        raise TypeError("quote() takes a str, not %s" % type(s).__name__)
    return '"' + _ESCAPE_RE.sub(_escape, _SURROGATE_RE.sub("�", s)) + '"'


def for_terminal(s):
    """`s` with the same escapes and no quotes: how the console summary shows a
    file name or a PDF's metadata. A producer string can carry an escape sequence
    that clears the screen or retitles the window, or a bidi override that makes
    a terminal show other text than it holds."""
    return quote(str(s))[1:-1]


def value(v):
    """One header value, on one line. Strings are quoted (see quote()); None,
    booleans and integers are YAML plain scalars; lists and dicts are flow
    collections of the same. Anything else is refused rather than guessed at:
    a float would need YAML 1.1's own float syntax, and nothing in the header
    holds one."""
    if v is None:
        return "null"
    if v is True:
        return "true"
    if v is False:
        return "false"
    if isinstance(v, numbers.Integral):
        return str(int(v))
    if isinstance(v, str):
        return quote(v)
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(value(x) for x in v) + "]"
    if isinstance(v, dict):
        for k in v:
            if not isinstance(k, str):
                raise TypeError("a header mapping key must be a str, not %s" % type(k).__name__)
        return "{" + ", ".join("%s: %s" % (quote(k), value(x)) for k, x in v.items()) + "}"
    raise TypeError("no safe header form for a value of type %s" % type(v).__name__)


def render(fields):
    """The whole header, from the opening '---' to the closing one, one line per key.

    `fields` is an ordered mapping, so a key cannot appear twice."""
    out = ["---"]
    for k, v in fields.items():
        if not isinstance(k, str) or not _KEY_RE.match(k) or k in _KEY_NOT_A_STRING:
            raise ValueError("header key %r is not a plain identifier YAML reads as a string" % (k,))
        out.append("%s: %s" % (k, value(v)))
    out.append("---")
    return out
