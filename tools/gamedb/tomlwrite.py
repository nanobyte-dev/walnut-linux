#!/usr/bin/env python3
"""tomlwrite.py: a small TOML writer for nested data, stdlib only (tomllib reads but doesn't write).

dumps(data) turns a dict into TOML text that tomllib reads back as the same dict:
  - scalars (str, bool, int, float, datetime.date, datetime.datetime) as `key = value`;
  - lists of scalars or of lists as one-line arrays;
  - a dict as a [table] section, a list of dicts as [[array of tables]] sections, at any depth;
  - a key that isn't a bare word (letters, digits, - and _) is quoted.
Scalars come before the tables, as TOML needs. None values are left out. Anything else raises TypeError.
Not preserved: comments and the order of keys within the rules above (a dict's own order is kept).
tools/gamedb/evidence.py writes flat tables only; tools/gamedb/author uses this for index.md's front matter,
build.toml, rating/test.toml and a session's form.
"""
import datetime
import math
import re

BARE = re.compile(r"[A-Za-z0-9_-]+\Z")


def key(k):
    """a key as TOML writes it: bare when it can be, else a quoted string"""
    if not isinstance(k, str) or not k:
        raise TypeError("a TOML key is a non-empty string, not %r" % (k,))
    return k if BARE.match(k) else string(k)


def string(s):
    """a TOML basic string: quotes, backslashes and control characters (DEL too) escaped"""
    out = ['"']
    for c in s:
        if c == '"':
            out.append('\\"')
        elif c == "\\":
            out.append("\\\\")
        elif c == "\n":
            out.append("\\n")
        elif c == "\t":
            out.append("\\t")
        elif c == "\r":
            out.append("\\r")
        elif ord(c) < 32 or ord(c) == 127:
            out.append("\\u%04x" % ord(c))
        else:
            out.append(c)
    out.append('"')
    return "".join(out)


def value(v):
    """one value on one line"""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        if math.isnan(v):
            return "nan"
        if math.isinf(v):
            return "inf" if v > 0 else "-inf"
        return repr(v)
    if isinstance(v, str):
        return string(v)
    if isinstance(v, datetime.datetime):
        return v.isoformat()
    if isinstance(v, datetime.date):
        return v.isoformat()
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(value(x) for x in v) + "]"
    if isinstance(v, dict):
        return "{ " + ", ".join("%s = %s" % (key(k), value(x)) for k, x in v.items() if x is not None) + " }"
    raise TypeError("cannot write %r as TOML" % (v,))


def _is_tables(v):
    return isinstance(v, (list, tuple)) and bool(v) and all(isinstance(x, dict) for x in v)


def _section(data, path, out):
    scalars = {k: v for k, v in data.items() if v is not None and not isinstance(v, dict) and not _is_tables(v)}
    tables = {k: v for k, v in data.items() if isinstance(v, dict)}
    arrays = {k: v for k, v in data.items() if _is_tables(v)}
    for k, v in scalars.items():
        out.append("%s = %s" % (key(k), value(v)))
    for k, v in tables.items():
        sub = path + [k]
        out += ["", "[%s]" % ".".join(key(p) for p in sub)]
        _section(v, sub, out)
    for k, items in arrays.items():
        sub = path + [k]
        for item in items:
            out += ["", "[[%s]]" % ".".join(key(p) for p in sub)]
            _section(item, sub, out)


def dumps(data):
    """TOML text of a dict (a trailing newline; a leading table's blank line removed)"""
    if not isinstance(data, dict):
        raise TypeError("the top level of a TOML file is a table")
    out = []
    _section(data, [], out)
    while out and out[0] == "":
        out.pop(0)
    return "\n".join(out) + "\n" if out else ""
