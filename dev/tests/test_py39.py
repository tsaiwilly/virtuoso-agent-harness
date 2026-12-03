"""Every Python file runs on Python 3.9 (the CI floor), even when tests run on a newer interpreter."""
import ast
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, "..", ".."))
ROOTS = ("skills", "dev", "hooks", "tools")


def python_files(roots=ROOTS):
    for top in roots:
        for dirpath, dirs, files in os.walk(os.path.join(REPO, top)):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            for f in files:
                if f.endswith(".py"):
                    yield os.path.join(dirpath, f)


def has_future_annotations(tree):
    return any(isinstance(n, ast.ImportFrom) and n.module == "__future__" and any(a.name == "annotations" for a in n.names)
               for n in tree.body)


def evaluated_annotations(tree):
    """Annotations Python 3.9 evaluates at definition time: function signatures and module/class-level variables."""
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            args = node.args
            for a in args.posonlyargs + args.args + args.kwonlyargs + [args.vararg, args.kwarg]:
                if a is not None and a.annotation is not None:
                    yield a.annotation
            if node.returns is not None:
                yield node.returns
        elif isinstance(node, (ast.Module, ast.ClassDef)):
            for stmt in node.body:
                if isinstance(stmt, ast.AnnAssign):
                    yield stmt.annotation


def uses_union_operator(annotation):
    return any(isinstance(n, ast.BinOp) and isinstance(n.op, ast.BitOr) for n in ast.walk(annotation))


# Keyword arguments that Python 3.10 added to methods this code uses: Path.write_text(newline=...).
NEWER_KEYWORDS = {"write_text": {"newline"}}


def newer_keyword_calls(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            for kw in node.keywords:
                if kw.arg in NEWER_KEYWORDS.get(node.func.attr, ()):
                    yield node.lineno, f"{node.func.attr}({kw.arg}=...)"


class TestPython39(unittest.TestCase):
    def test_syntax_and_annotations(self):
        problems = []
        for path in python_files():
            rel = os.path.relpath(path, REPO)
            with open(path, encoding="utf-8") as fh:
                source = fh.read()
            try:
                tree = ast.parse(source, feature_version=(3, 9))
            except SyntaxError as e:
                problems.append(f"{rel}:{e.lineno}: syntax newer than 3.9")
                continue
            if not has_future_annotations(tree):
                problems += [f"{rel}:{a.lineno}: `X | Y` annotation needs `from __future__ import annotations` on 3.9"
                             for a in evaluated_annotations(tree) if uses_union_operator(a)]
        self.assertEqual(problems, [])

    def test_no_keywords_newer_than_39(self):
        problems = []
        for path in python_files(ROOTS + ("installer",)):
            with open(path, encoding="utf-8") as fh:
                tree = ast.parse(fh.read())
            problems += [f"{os.path.relpath(path, REPO)}:{line}: {call} needs Python 3.10"
                         for line, call in newer_keyword_calls(tree)]
        self.assertEqual(problems, [])


if __name__ == "__main__":
    unittest.main()
