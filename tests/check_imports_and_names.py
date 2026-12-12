"""Syntax, undefined-name and import check for every module of the program.

Run from any folder:  python tests/check_imports_and_names.py
"""
import ast
import builtins
import importlib
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
failures = 0
files = sorted((ROOT / "jsb").glob("*.py")) + [ROOT / "app.py", ROOT / "ui.py"]
for f in files:
    tree = ast.parse(f.read_text(encoding="utf-8"))
    defined = set(dir(builtins)) | {"_", "__file__"}
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef)):
            defined.add(node.name)
        if isinstance(node, ast.arg):
            defined.add(node.arg)
        if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            defined.add(node.id)
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for a in node.names:
                defined.add((a.asname or a.name).split(".")[0])
        if isinstance(node, ast.ExceptHandler) and node.name:
            defined.add(node.name)
    used = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}
    missing = used - defined
    if missing:
        failures += 1
    print(f.name, "UNDEFINED:" if missing else "ok", sorted(missing) if missing else "")

import jsb.i18n  # noqa: E402,F401
for f in files:
    mod = f"jsb.{f.stem}" if f.parent.name == "jsb" else f.stem
    if mod == "jsb.__init__":
        mod = "jsb"
    try:
        importlib.import_module(mod)
        print("import ok", mod)
    except Exception as e:
        failures += 1
        print("import FAIL", mod, type(e).__name__, e)
print("FAILURES:", failures)
sys.exit(1 if failures else 0)
