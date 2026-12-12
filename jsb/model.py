# JSON Builder, an accessible JSON viewer and editor.
# License: GNU General Public License v3 (GPL-3.0)

"""The JSON document and everything done to it, without wx (so it can be tested alone).

A place in the document is a path: a list of keys (for objects) and indexes (for arrays). [] is the top.
Every view of a node is a table:
  object  -> rows are its keys:      Key | Value | Type
  records -> an array of objects:    one row per object, one column per key (all keys of all objects)
  array   -> any other array:        # | Value | Type
  scalar  -> a single value:         Value | Type
"""

import copy
import csv
import io
import json
import math
import re

TYPES = ("string", "number", "boolean", "null", "object", "array")
NO_VALUE = object()  # a record without this column


class JsonError(Exception):
    def __init__(self, message, line=0, column=0):
        super().__init__(message)
        self.line, self.column = line, column


# ----- kinds and text -----

def kindOf(value):
    if isinstance(value, bool):
        return "boolean"
    if value is None:
        return "null"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, dict):
        return "object"
    if isinstance(value, list):
        return "array"
    return type(value).__name__


def typeName(kind):
    return {"string": _("text"), "number": _("number"), "boolean": _("true/false"), "null": _("null"),
            "object": _("object"), "array": _("array")}.get(kind, kind)


def preview(value, limit=200):
    """One line for a cell."""
    if value is NO_VALUE:
        return ""
    if isinstance(value, dict):
        return _("{{{n} keys}}").format(n=len(value)) if len(value) != 1 else _("{1 key}")
    if isinstance(value, list):
        return _("[{n} items]").format(n=len(value)) if len(value) != 1 else _("[1 item]")
    if isinstance(value, str):
        text = value.replace("\r", " ").replace("\n", " ")
        return text if len(text) <= limit else text[:limit] + "..."
    return toJsonText(value)


def toJsonText(value, indent=None):
    return json.dumps(value, ensure_ascii=False, indent=indent)


def jsonPreview(value, limit=20000):
    """The JSON text of value (indented), made only up to about limit characters, then "...".

    Making the whole text of a very big object or list on every arrow key would make the window slow.
    """
    parts, size = [], 0
    for chunk in json.JSONEncoder(ensure_ascii=False, indent=2).iterencode(value):
        parts.append(chunk)
        size += len(chunk)
        if size > limit:
            return "".join(parts)[:limit] + "\n..."
    return "".join(parts)


def isContainer(value):
    return isinstance(value, (dict, list))


# ----- paths -----

_IDENT = re.compile(r"^[A-Za-z_$][A-Za-z0-9_$]*$")


def pathString(path):
    """['users', 2, 'first name'] -> $.users[2]['first name']"""
    text = "$"
    for part in path:
        if isinstance(part, int):
            text += f"[{part}]"
        elif _IDENT.match(part):
            text += f".{part}"
        else:
            text += "[" + json.dumps(part, ensure_ascii=False) + "]"
    return text


def parsePath(text, root=None):
    """$.users[2].name, users/2/name or users.2.name -> a path. With root, number parts of objects stay keys."""
    text = (text or "").strip()
    if text.startswith("$"):
        text = text[1:]
    parts = []
    i = 0
    if "/" in text and "[" not in text:
        raw = [p for p in text.split("/") if p != ""]
    else:
        raw = []
        while i < len(text):
            char = text[i]
            if char == ".":
                i += 1
                start = i
                while i < len(text) and text[i] not in ".[":
                    i += 1
                raw.append(text[start:i])
            elif char == "[":
                end = text.find("]", i)
                if end < 0:
                    raise JsonError(_("A [ has no closing ]."))
                inside = text[i + 1:end].strip()
                if inside[:1] in "\"'":
                    quote = inside[0]
                    end = text.find(quote + "]", i + 2)
                    if end < 0:
                        raise JsonError(_("A quoted name has no end."))
                    inside = text[i + 2:end]
                    raw.append(("key", inside))
                    i = end + 2
                    continue
                raw.append(inside)
                i = end + 1
            else:
                start = i
                while i < len(text) and text[i] not in ".[":
                    i += 1
                raw.append(text[start:i])
    node = root
    for part in raw:
        if isinstance(part, tuple):
            key = part[1]
        elif isinstance(node, list) or (root is None and part.lstrip("-").isdigit()):
            try:
                key = int(part)
            except ValueError:
                raise JsonError(_("{part} is not a position in a list.").format(part=part))
        else:
            key = part
        parts.append(key)
        if root is not None:
            try:
                node = node[key]
            except (KeyError, IndexError, TypeError):
                raise JsonError(_("{path} does not exist.").format(path=pathString(parts)))
    return parts


def getAt(root, path):
    node = root
    for part in path:
        node = node[part]
    return node


def setAt(root, path, value):
    """Returns the new root (the root itself is replaced when path is [])."""
    if not path:
        return value
    getAt(root, path[:-1])[path[-1]] = value
    return root


# ----- tables -----

class Table:
    def __init__(self, kind, columns, rows, node):
        self.kind, self.columns, self.rows, self.node = kind, columns, rows, node

    def cell(self, row, col):
        """The value in a cell (NO_VALUE when a record has no such key). For Key, #, Type columns: text."""
        key = self.rows[row]
        if self.kind == "records":
            item = self.node[key]
            if not isinstance(item, dict):
                return item if self.columns[col] == VALUE_COLUMN else NO_VALUE
            return item.get(self.columns[col], NO_VALUE)
        if self.kind == "scalar":
            return self.node if col == 0 else typeName(kindOf(self.node))
        value = self.node[key]
        if col == 0:
            return key
        if col == 1:
            return value
        return typeName(kindOf(value))

    def text(self, row, col):
        value = self.cell(row, col)
        if self.kind in ("object", "array") and col == 0:
            return str(value + 1 if isinstance(value, int) else value)
        if (self.kind in ("object", "array") and col == 2) or (self.kind == "scalar" and col == 1):
            return value
        return preview(value)

    def valuePath(self, row, col):
        """The path (relative to the node) of the value a cell shows, or None for Key, # and Type cells."""
        if self.kind == "scalar":
            return [] if col == 0 else None
        key = self.rows[row]
        if self.kind == "records":
            item = self.node[key]
            if not isinstance(item, dict):
                return [key] if self.columns[col] == VALUE_COLUMN else None
            return [key, self.columns[col]]
        return [key] if col == 1 else None

    def headers(self):
        if self.kind == "object":
            return [_("Key"), _("Value"), _("Type")]
        if self.kind == "array":
            return [_("#"), _("Value"), _("Type")]
        if self.kind == "scalar":
            return [_("Value"), _("Type")]
        return [c if c != VALUE_COLUMN else _("(value)") for c in self.columns]


VALUE_COLUMN = "\u0000value"  # the column for non-object items in a list of records


def isRecords(node):
    if not isinstance(node, list) or not node:
        return False
    objects = sum(1 for item in node if isinstance(item, dict))
    return objects > 0 and objects >= len(node) * 0.5


def tableOf(node):
    if isinstance(node, dict):
        return Table("object", ["key", "value", "type"], list(node.keys()), node)
    if isinstance(node, list):
        if isRecords(node):
            columns = []
            seen = set()
            for item in node:
                if isinstance(item, dict):
                    for key in item:
                        if key not in seen:
                            seen.add(key)
                            columns.append(key)
            if any(not isinstance(item, dict) for item in node):
                columns.append(VALUE_COLUMN)
            return Table("records", columns, list(range(len(node))), node)
        return Table("array", ["#", "value", "type"], list(range(len(node))), node)
    return Table("scalar", ["value", "type"], [0], node)


def describeNode(node):
    t = tableOf(node)
    if t.kind == "object":
        return _("object with {n} keys").format(n=len(t.rows))
    if t.kind == "records":
        return _("table of {rows} records, {cols} columns").format(rows=len(t.rows), cols=len(t.columns))
    if t.kind == "array":
        return _("list of {n} items").format(n=len(t.rows))
    return typeName(kindOf(node))


# ----- values typed by the person -----

def guessValue(text):
    """What a typed text most likely means when no type was chosen ("Automatic").

    Used for new cells, CSV import and Paste. Returns a JSON value.
    """
    stripped = text.strip()
    if stripped == "":
        return ""
    lower = stripped.lower()
    if lower in ("true", "false"):
        return lower == "true"
    if lower == "null":
        return None
    if stripped[0] in "{[" or (stripped[0] == '"' and stripped[-1] == '"' and len(stripped) > 1):
        try:
            return json.loads(stripped)
        except ValueError:
            return text
    if re.fullmatch(r"-?(0|[1-9]\d*)(\.\d+)?([eE][+-]?\d+)?", stripped):
        number = float(stripped) if any(c in stripped for c in ".eE") else int(stripped)
        if isinstance(number, float) and not math.isfinite(number):
            return text
        return number
    return text


def convertText(text, kind):
    """A typed text as the chosen type. kind: auto, string, number, boolean, null, object, array, json."""
    if kind == "auto":
        return guessValue(text)
    if kind == "string":
        return text
    if kind == "number":
        try:
            value = json.loads(text.strip())
        except ValueError:
            value = None
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise JsonError(_("{text} is not a number. Use digits, a point for decimals, for example 12.5").format(
                text=text))
        return value
    if kind == "boolean":
        lower = text.strip().lower()
        if lower in ("true", "yes", "1", "on", "y"):
            return True
        if lower in ("false", "no", "0", "off", "n", ""):
            return False
        raise JsonError(_("Type true or false."))
    if kind == "null":
        return None
    try:
        value = json.loads(text) if text.strip() else ({} if kind == "object" else [] if kind == "array" else "")
    except ValueError as error:
        raise JsonError(_("Not valid JSON: {err}").format(err=error.msg), error.lineno, error.colno)
    if kind == "object" and not isinstance(value, dict):
        raise JsonError(_("An object starts with { and ends with }."))
    if kind == "array" and not isinstance(value, list):
        raise JsonError(_("A list starts with [ and ends with ]."))
    return value


def convertValue(value, kind):
    """An existing value turned into another type, keeping what can be kept."""
    current = kindOf(value)
    if current == kind:
        return value
    if kind == "string":
        return value if isinstance(value, str) else ("" if value is None else toJsonText(value))
    if kind == "number":
        if isinstance(value, bool):
            return int(value)
        if isinstance(value, str):
            return convertText(value, "number")
        if value is None:
            return 0
        raise JsonError(_("An object or list cannot become a number."))
    if kind == "boolean":
        if isinstance(value, str):
            return convertText(value, "boolean")
        if isinstance(value, (dict, list)):
            return bool(value)
        return bool(value)
    if kind == "null":
        return None
    if kind == "object":
        if isinstance(value, str):
            try:
                parsed = json.loads(value)
                if isinstance(parsed, dict):
                    return parsed
            except ValueError:
                pass
        if isinstance(value, list) and all(isinstance(p, list) and len(p) == 2 and isinstance(p[0], str)
                                           for p in value):
            return {k: v for k, v in value}
        return {} if value is None else {"value": value}
    if kind == "array":
        if isinstance(value, str):
            try:
                parsed = json.loads(value)
                if isinstance(parsed, list):
                    return parsed
            except ValueError:
                pass
        if isinstance(value, dict):
            return [[k, v] for k, v in value.items()]
        return [] if value is None else [value]
    raise JsonError(_("Unknown type {kind}.").format(kind=kind))


def defaultFor(kind):
    return {"string": "", "number": 0, "boolean": False, "null": None, "object": {}, "array": []}.get(kind, "")


def columnKind(node, column):
    """The most common type in a column of records (for new rows)."""
    counts = {}
    for item in node:
        if isinstance(item, dict) and column in item:
            kind = kindOf(item[column])
            counts[kind] = counts.get(kind, 0) + 1
    return max(counts, key=counts.get) if counts else "string"


# ----- reading and writing files -----

def _stripComments(text):
    """JSON with comments (// and /* */) and trailing commas -> plain JSON. Strings are left alone."""
    out = []
    i, n = 0, len(text)
    inString = False
    while i < n:
        char = text[i]
        if inString:
            out.append(char)
            if char == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 2
                continue
            if char == '"':
                inString = False
            i += 1
            continue
        if char == '"':
            inString = True
            out.append(char)
            i += 1
        elif text.startswith("//", i):
            end = text.find("\n", i)
            i = n if end < 0 else end
        elif text.startswith("/*", i):
            end = text.find("*/", i + 2)
            i = n if end < 0 else end + 2
        else:
            out.append(char)
            i += 1
    cleaned = "".join(out)
    return re.sub(r",(\s*[}\]])", r"\1", cleaned)


def parse(text):
    """Read JSON text. Returns (value, format) where format is json, jsonl or jsonc. JsonError on failure."""
    if text.startswith("﻿"):
        text = text[1:]
    if not text.strip():
        raise JsonError(_("The file is empty."))
    try:
        return json.loads(text), "json"
    except json.JSONDecodeError as first:
        error = first
    lines = [line for line in text.splitlines() if line.strip()]
    if len(lines) > 1:
        try:
            return [json.loads(line) for line in lines], "jsonl"
        except json.JSONDecodeError:
            pass
    try:
        return json.loads(_stripComments(text)), "jsonc"
    except json.JSONDecodeError:
        pass
    raise JsonError(_("Not valid JSON: {err} (line {line}, column {col})").format(
        err=error.msg, line=error.lineno, col=error.colno), error.lineno, error.colno)


def dumps(value, indent=2, sortKeys=False, ascii=False, fmt="json"):
    """indent: a number of spaces, "tab" or None (one line)."""
    if fmt == "jsonl" and isinstance(value, list):
        return "\n".join(json.dumps(item, ensure_ascii=ascii, sort_keys=sortKeys, separators=(",", ":"))
                         for item in value) + "\n"
    if indent is None:
        return json.dumps(value, ensure_ascii=ascii, sort_keys=sortKeys, separators=(",", ":"))
    text = json.dumps(value, ensure_ascii=ascii, sort_keys=sortKeys, indent="\t" if indent == "tab" else indent)
    return text + "\n"


# ----- CSV -----

def fromCsv(text, delimiter=None, guess=True):
    """A CSV (or tab-separated) text -> a list of records; the first line has the column names."""
    if text.startswith("﻿"):
        text = text[1:]
    if delimiter is None:
        sample = text[:4096]
        try:
            delimiter = csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
        except csv.Error:
            delimiter = "\t" if sample.count("\t") > sample.count(",") else ","
    rows = list(csv.reader(io.StringIO(text), delimiter=delimiter))
    if not rows:
        return []
    headers, result = [], []
    for index, name in enumerate(rows[0]):
        name = name.strip() or f"column{index + 1}"
        while name in headers:
            name += "_"
        headers.append(name)
    for row in rows[1:]:
        if not any(cell.strip() for cell in row):
            continue
        record = {}
        for index, name in enumerate(headers):
            cell = row[index] if index < len(row) else ""
            record[name] = guessValue(cell) if guess else cell
        result.append(record)
    return result


def toCsv(node, delimiter=","):
    """A list of records (or any table) -> CSV text. Objects and lists in cells are written as JSON."""
    table = tableOf(node)
    out = io.StringIO()
    writer = csv.writer(out, delimiter=delimiter, lineterminator="\r\n")
    writer.writerow(table.headers())
    for row in range(len(table.rows)):
        cells = []
        for col in range(len(table.columns)):
            value = table.cell(row, col)
            if value is NO_VALUE or value is None:
                cells.append("")
            elif isinstance(value, str):
                cells.append(value)
            elif table.kind in ("object", "array") and col == 0:
                cells.append(str(value))
            else:
                cells.append(toJsonText(value))
        writer.writerow(cells)
    return out.getvalue()


# ----- whole-document tools -----

def sortKeys(value, recursive=True, descending=False):
    if isinstance(value, dict):
        order = sorted(value, key=lambda k: (k.lower(), k), reverse=descending)
        return {k: sortKeys(value[k], recursive, descending) if recursive else value[k] for k in order}
    if isinstance(value, list) and recursive:
        return [sortKeys(item, True, descending) for item in value]
    return value


def removeEmpty(value):
    """Removes null, "", {} and [] values (in objects and lists), deep."""
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            item = removeEmpty(item)
            if item not in (None, "", {}, []):
                result[key] = item
        return result
    if isinstance(value, list):
        return [item for item in (removeEmpty(i) for i in value) if item not in (None, "", {}, [])]
    return value


def flatten(value, prefix="", sep="."):
    """{"a": {"b": 1}} -> {"a.b": 1}. Lists stay as they are."""
    result = {}
    for key, item in value.items():
        name = f"{prefix}{sep}{key}" if prefix else key
        if isinstance(item, dict) and item:
            result.update(flatten(item, name, sep))
        else:
            result[name] = item
    return result


def unflatten(value, sep="."):
    result = {}
    for key, item in value.items():
        parts = key.split(sep)
        node = result
        for part in parts[:-1]:
            if not isinstance(node.get(part), dict):
                node[part] = {}
            node = node[part]
        node[parts[-1]] = item
    return result


def statistics(value):
    counts = {kind: 0 for kind in TYPES}
    depth = [0]
    keys = set()

    def walk(node, level):
        counts[kindOf(node)] = counts.get(kindOf(node), 0) + 1
        depth[0] = max(depth[0], level)
        if isinstance(node, dict):
            for key, item in node.items():
                keys.add(key)
                walk(item, level + 1)
        elif isinstance(node, list):
            for item in node:
                walk(item, level + 1)
    walk(value, 0)
    return {"counts": counts, "depth": depth[0], "keys": len(keys), "values": sum(counts.values())}


def columnStatistics(node, column):
    values = [item[column] for item in node if isinstance(item, dict) and column in item]
    missing = sum(1 for item in node if not isinstance(item, dict) or column not in item)
    numbers = [v for v in values if isinstance(v, (int, float)) and not isinstance(v, bool)]
    kinds = {}
    for v in values:
        kinds[kindOf(v)] = kinds.get(kindOf(v), 0) + 1
    result = {"count": len(values), "missing": missing, "empty": sum(1 for v in values if v in ("", None)),
              "kinds": kinds, "distinct": len({toJsonText(v) for v in values})}
    if numbers:
        result.update(minimum=min(numbers), maximum=max(numbers), total=sum(numbers),
                      average=sum(numbers) / len(numbers))
    return result


def sortRows(node, column, descending=False):
    """Sorts a list of records by a column; missing values go last, then by type, then by value."""
    order = {"number": 0, "string": 1, "boolean": 2, "null": 3, "array": 4, "object": 5}

    def key(item):
        value = item.get(column, NO_VALUE) if isinstance(item, dict) else (
            item if column == VALUE_COLUMN else NO_VALUE)
        if value is NO_VALUE:
            return (1, 0, "")
        kind = kindOf(value)
        if kind == "number":
            return (0, order[kind], value)
        if kind == "string":
            return (0, order[kind], value.lower())
        return (0, order.get(kind, 9), toJsonText(value))
    present = [i for i in node if key(i)[0] == 0]
    absent = [i for i in node if key(i)[0] == 1]
    try:
        present.sort(key=key, reverse=descending)
    except TypeError:
        present.sort(key=lambda i: str(key(i)), reverse=descending)
    return present + absent


def find(root, text, inKeys=True, inValues=True, matchCase=False, whole=False):
    """All paths whose key or (scalar) value contains text, in document order."""
    needle = text if matchCase else text.lower()
    found = []

    def hit(candidate):
        candidate = candidate if matchCase else candidate.lower()
        return candidate == needle if whole else needle in candidate

    def walk(node, path):
        if isinstance(node, dict):
            for key, item in node.items():
                here = path + [key]
                if inKeys and hit(str(key)):
                    found.append(here)
                elif inValues and not isContainer(item) and hit(item if isinstance(item, str) else toJsonText(item)):
                    found.append(here)
                walk(item, here)
        elif isinstance(node, list):
            for index, item in enumerate(node):
                here = path + [index]
                if inValues and not isContainer(item) and hit(item if isinstance(item, str) else toJsonText(item)):
                    found.append(here)
                walk(item, here)
    walk(root, [])
    return found


def replaceAll(root, old, new, matchCase=False):
    """Replace text inside string values (not keys). Returns (new root, count)."""
    count = [0]
    pattern = re.compile(re.escape(old), 0 if matchCase else re.IGNORECASE)

    def walk(node):
        if isinstance(node, dict):
            return {k: walk(v) for k, v in node.items()}
        if isinstance(node, list):
            return [walk(v) for v in node]
        if isinstance(node, str):
            result, n = pattern.subn(lambda m: new, node)
            count[0] += n
            return result
        return node
    return walk(root), count[0]


def compare(a, b, path=None, limit=1000):
    """Differences between two documents: list of (path, what, old, new); what is added, removed or changed."""
    path = path or []
    result = []

    def walk(x, y, here):
        if len(result) >= limit:
            return
        if isinstance(x, dict) and isinstance(y, dict):
            for key in x:
                if key not in y:
                    result.append((here + [key], "removed", x[key], NO_VALUE))
                else:
                    walk(x[key], y[key], here + [key])
            for key in y:
                if key not in x:
                    result.append((here + [key], "added", NO_VALUE, y[key]))
        elif isinstance(x, list) and isinstance(y, list):
            for index in range(max(len(x), len(y))):
                if index >= len(y):
                    result.append((here + [index], "removed", x[index], NO_VALUE))
                elif index >= len(x):
                    result.append((here + [index], "added", NO_VALUE, y[index]))
                else:
                    walk(x[index], y[index], here + [index])
        elif x != y or kindOf(x) != kindOf(y):
            result.append((here, "changed", x, y))
    walk(a, b, path)
    return result


# ----- JSON Schema -----

def makeSchema(value, title=""):
    """A JSON Schema (draft 2020-12) that describes value."""
    def walk(node):
        kind = kindOf(node)
        if kind == "object":
            return {"type": "object", "properties": {k: walk(v) for k, v in node.items()},
                    "required": list(node.keys())}
        if kind == "array":
            if not node:
                return {"type": "array"}
            schemas = [walk(item) for item in node]
            return {"type": "array", "items": merge(schemas)}
        if kind == "number":
            return {"type": "integer" if isinstance(node, int) else "number"}
        return {"type": kind}

    def merge(schemas):
        types = []
        for s in schemas:
            for t in (s["type"] if isinstance(s.get("type"), list) else [s.get("type")]):
                if t not in types:
                    types.append(t)
        if "integer" in types and "number" in types:
            types.remove("integer")
        if types == ["object"]:
            props, required = {}, None
            for s in schemas:
                for key, sub in s.get("properties", {}).items():
                    props.setdefault(key, []).append(sub)
                required = set(s.get("required", [])) if required is None else required & set(s.get("required", []))
            return {"type": "object", "properties": {k: merge(v) for k, v in props.items()},
                    "required": [k for k in props if k in (required or set())]}
        if types == ["array"]:
            items = [s["items"] for s in schemas if "items" in s]
            return {"type": "array", "items": merge(items)} if items else {"type": "array"}
        return {"type": types[0] if len(types) == 1 else types}
    schema = {"$schema": "https://json-schema.org/draft/2020-12/schema"}
    if title:
        schema["title"] = title
    schema.update(walk(value))
    return schema


def validate(value, schema, limit=500):
    """Check value against a JSON Schema (the common keywords). Returns a list of (path, message)."""
    problems = []
    definitions = schema.get("$defs") or schema.get("definitions") or {}

    def typeOk(node, expected):
        kind = kindOf(node)
        if expected == "integer":
            return kind == "number" and (isinstance(node, int) or float(node).is_integer())
        return kind == expected

    def walk(node, sch, path):
        if len(problems) >= limit or not isinstance(sch, dict):
            return
        if "$ref" in sch:
            ref = sch["$ref"]
            name = ref.split("/")[-1]
            target = definitions.get(name) if ref.startswith("#/") else None
            if target is None and ref == "#":
                target = schema
            if target is not None:
                walk(node, target, path)
            return
        expected = sch.get("type")
        if expected:
            options = expected if isinstance(expected, list) else [expected]
            if not any(typeOk(node, t) for t in options):
                problems.append((path, _("should be {expected}, is {kind}").format(
                    expected=" or ".join(options), kind=kindOf(node))))
                return
        if "const" in sch and node != sch["const"]:
            problems.append((path, _("should be {value}").format(value=toJsonText(sch["const"]))))
        if "enum" in sch and node not in sch["enum"]:
            problems.append((path, _("should be one of {values}").format(
                values=", ".join(toJsonText(v) for v in sch["enum"]))))
        if isinstance(node, str):
            if "minLength" in sch and len(node) < sch["minLength"]:
                problems.append((path, _("is shorter than {n} characters").format(n=sch["minLength"])))
            if "maxLength" in sch and len(node) > sch["maxLength"]:
                problems.append((path, _("is longer than {n} characters").format(n=sch["maxLength"])))
            if "pattern" in sch:
                try:
                    if not re.search(sch["pattern"], node):
                        problems.append((path, _("does not match the pattern {p}").format(p=sch["pattern"])))
                except re.error:
                    pass
        if isinstance(node, (int, float)) and not isinstance(node, bool):
            if "minimum" in sch and node < sch["minimum"]:
                problems.append((path, _("is less than {n}").format(n=sch["minimum"])))
            if "maximum" in sch and node > sch["maximum"]:
                problems.append((path, _("is more than {n}").format(n=sch["maximum"])))
            if "exclusiveMinimum" in sch and isinstance(sch["exclusiveMinimum"], (int, float)) \
                    and node <= sch["exclusiveMinimum"]:
                problems.append((path, _("must be more than {n}").format(n=sch["exclusiveMinimum"])))
            if "exclusiveMaximum" in sch and isinstance(sch["exclusiveMaximum"], (int, float)) \
                    and node >= sch["exclusiveMaximum"]:
                problems.append((path, _("must be less than {n}").format(n=sch["exclusiveMaximum"])))
        if isinstance(node, dict):
            for key in sch.get("required", []):
                if key not in node:
                    problems.append((path, _("misses the key {key}").format(key=key)))
            props = sch.get("properties", {})
            for key, item in node.items():
                if key in props:
                    walk(item, props[key], path + [key])
                elif sch.get("additionalProperties") is False:
                    problems.append((path + [key], _("is not allowed here")))
                elif isinstance(sch.get("additionalProperties"), dict):
                    walk(item, sch["additionalProperties"], path + [key])
        if isinstance(node, list):
            if "minItems" in sch and len(node) < sch["minItems"]:
                problems.append((path, _("has fewer than {n} items").format(n=sch["minItems"])))
            if "maxItems" in sch and len(node) > sch["maxItems"]:
                problems.append((path, _("has more than {n} items").format(n=sch["maxItems"])))
            if sch.get("uniqueItems") and len({toJsonText(i) for i in node}) < len(node):
                problems.append((path, _("has repeated items")))
            if isinstance(sch.get("items"), dict):
                for index, item in enumerate(node):
                    walk(item, sch["items"], path + [index])
        for word in ("allOf",):
            for sub in sch.get(word, []):
                walk(node, sub, path)
        for word in ("anyOf", "oneOf"):
            if word in sch:
                matches = 0
                for sub in sch[word]:
                    before = len(problems)
                    walk(node, sub, path)
                    if len(problems) == before:
                        matches += 1
                    del problems[before:]
                if matches == 0 or (word == "oneOf" and matches > 1):
                    problems.append((path, _("does not match {word}").format(word=word)))
    walk(value, schema, [])
    return problems


# ----- the document with undo -----

class Document:
    def __init__(self, root=None, path=None, fmt="json"):
        self.root = {} if root is None else root
        self.path = path            # file path or None
        self.format = fmt           # json, jsonl or jsonc (saved as json)
        self.dirty = False
        self.undoStack, self.redoStack = [], []

    # undo: each entry keeps a copy of the container that is about to change
    def remember(self, label, at):
        self.undoStack.append((label, list(at), copy.deepcopy(getAt(self.root, at))))
        if len(self.undoStack) > 200:
            del self.undoStack[0]
        self.redoStack.clear()
        self.dirty = True

    def _swap(self, source, target):
        if not source:
            return None
        label, at, saved = source.pop()
        try:
            current = copy.deepcopy(getAt(self.root, at))
        except (KeyError, IndexError, TypeError):
            current = None
        target.append((label, at, current))
        self.root = setAt(self.root, at, saved)
        self.dirty = True
        return label, at

    def undo(self):
        return self._swap(self.undoStack, self.redoStack)

    def redo(self):
        return self._swap(self.redoStack, self.undoStack)

    def node(self, at):
        return getAt(self.root, at)

    def set(self, at, value, label=None):
        parent = at[:-1] if at else []
        self.remember(label or _("change"), parent)
        self.root = setAt(self.root, at, value)

    # objects
    def addKey(self, objPath, key, value, index=None):
        obj = self.node(objPath)
        if key in obj:
            raise JsonError(_("The key {key} is already there.").format(key=key))
        self.remember(_("add key"), objPath)
        items = list(obj.items())
        items.insert(len(items) if index is None else index, (key, value))
        obj.clear()
        obj.update(items)

    def renameKey(self, objPath, old, new):
        obj = self.node(objPath)
        if new == old:
            return
        if new in obj:
            raise JsonError(_("The key {key} is already there.").format(key=new))
        self.remember(_("rename key"), objPath)
        items = [(new if k == old else k, v) for k, v in obj.items()]
        obj.clear()
        obj.update(items)

    def deleteKey(self, objPath, key):
        self.remember(_("delete key"), objPath)
        del self.node(objPath)[key]

    def moveKey(self, objPath, key, step):
        obj = self.node(objPath)
        keys = list(obj)
        index = keys.index(key)
        target = index + step
        if not 0 <= target < len(keys):
            return False
        self.remember(_("move key"), objPath)
        keys.insert(target, keys.pop(index))
        items = [(k, obj[k]) for k in keys]
        obj.clear()
        obj.update(items)
        return True

    # arrays
    def insertItem(self, arrPath, index, value, label=None):
        self.remember(label or _("add item"), arrPath)
        arr = self.node(arrPath)
        arr.insert(len(arr) if index is None else index, value)

    def deleteItems(self, arrPath, indexes):
        self.remember(_("delete"), arrPath)
        arr = self.node(arrPath)
        for index in sorted(set(indexes), reverse=True):
            del arr[index]

    def moveItem(self, arrPath, index, step):
        arr = self.node(arrPath)
        target = index + step
        if not 0 <= target < len(arr):
            return False
        self.remember(_("move"), arrPath)
        arr.insert(target, arr.pop(index))
        return True

    def newRecord(self, arrPath):
        """An empty record with every column of the table, each with the empty value of its usual type."""
        node = self.node(arrPath)
        table = tableOf(node)
        if table.kind != "records":
            return {}
        return {c: defaultFor(columnKind(node, c)) for c in table.columns if c != VALUE_COLUMN}

    # columns of a list of records
    def _records(self, arrPath):
        return [item for item in self.node(arrPath) if isinstance(item, dict)]

    def addColumn(self, arrPath, name, value=None, after=None):
        if any(name in item for item in self._records(arrPath)):
            raise JsonError(_("The column {name} is already there.").format(name=name))
        self.remember(_("add column"), arrPath)
        for item in self._records(arrPath):
            items = list(item.items())
            position = len(items)
            if after is not None:
                keys = [k for k, _v in items]
                position = keys.index(after) + 1 if after in keys else len(items)
            items.insert(position, (name, copy.deepcopy(value)))
            item.clear()
            item.update(items)

    def renameColumn(self, arrPath, old, new):
        if old == new:
            return
        if any(new in item for item in self._records(arrPath)):
            raise JsonError(_("The column {name} is already there.").format(name=new))
        self.remember(_("rename column"), arrPath)
        for item in self._records(arrPath):
            if old in item:
                items = [(new if k == old else k, v) for k, v in item.items()]
                item.clear()
                item.update(items)

    def deleteColumn(self, arrPath, name):
        self.remember(_("delete column"), arrPath)
        for item in self._records(arrPath):
            item.pop(name, None)

    def moveColumn(self, arrPath, name, step):
        columns = [c for c in tableOf(self.node(arrPath)).columns if c != VALUE_COLUMN]
        index = columns.index(name)
        target = index + step
        if not 0 <= target < len(columns):
            return False
        self.remember(_("move column"), arrPath)
        columns.insert(target, columns.pop(index))
        for item in self._records(arrPath):
            items = sorted(item.items(), key=lambda kv: columns.index(kv[0]) if kv[0] in columns else len(columns))
            item.clear()
            item.update(items)
        return True

    def fillColumn(self, arrPath, name, value, onlyEmpty=False):
        self.remember(_("fill column"), arrPath)
        count = 0
        for item in self._records(arrPath):
            if not onlyEmpty or item.get(name, None) in (None, ""):
                item[name] = copy.deepcopy(value)
                count += 1
        return count

    def convertColumn(self, arrPath, name, kind):
        """Converts every value of a column; values that cannot be converted are left and counted."""
        self.remember(_("change column type"), arrPath)
        failed = 0
        for item in self._records(arrPath):
            if name in item:
                try:
                    item[name] = convertValue(item[name], kind)
                except JsonError:
                    failed += 1
        return failed

    def sortRows(self, arrPath, column, descending=False):
        self.remember(_("sort"), arrPath)
        arr = self.node(arrPath)
        arr[:] = sortRows(arr, column, descending)

    def replaceNode(self, at, value, label):
        self.remember(label, at[:-1] if at else [])
        self.root = setAt(self.root, at, value)


TEMPLATES = {
    "object": lambda: {},
    "array": lambda: [],
    "table": lambda: [{"name": "", "value": ""}],
    "settings": lambda: {"name": "", "version": "1.0.0", "description": "", "options": {}},
    "person": lambda: [{"name": "", "email": "", "phone": "", "city": "", "active": True}],
    "translation": lambda: {"en": {"hello": "Hello"}, "kn": {"hello": "ನಮಸ್ಕಾರ"}},
}
