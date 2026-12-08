"""Every template must compile, and every Python file must parse.

A template that does not compile is a 500 in front of the reader, and a
Python file that does not parse is a 500 in front of everyone.
"""

import ast
import glob
import io
import os
import sys

sys.path.insert(0, r"D:\Projects\MessForecast")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django  # noqa: E402

django.setup()

from django.template.loader import get_template  # noqa: E402
from django.template import engines  # noqa: E402

ROOT = r"D:\Projects\MessForecast"


def check_python() -> int:
    bad = 0
    for path in glob.glob(os.path.join(ROOT, "apps", "**", "*.py"), recursive=True):
        if "__pycache__" in path:
            continue
        with io.open(path, encoding="utf-8") as handle:
            try:
                ast.parse(handle.read())
            except SyntaxError as exc:
                print(f"  SYNTAX {os.path.relpath(path, ROOT)}: {exc}")
                bad += 1
    for path in glob.glob(os.path.join(ROOT, "tests", "*.py")):
        with io.open(path, encoding="utf-8") as handle:
            try:
                ast.parse(handle.read())
            except SyntaxError as exc:
                print(f"  SYNTAX {os.path.relpath(path, ROOT)}: {exc}")
                bad += 1
    return bad


def check_templates() -> int:
    bad = 0
    engine = engines["django"]
    for path in glob.glob(os.path.join(ROOT, "templates", "**", "*.html"), recursive=True):
        name = os.path.relpath(path, os.path.join(ROOT, "templates")).replace("\\", "/")
        try:
            engine.get_template(name)
        except Exception as exc:
            print(f"  TEMPLATE {name}: {exc}")
            bad += 1
    return bad


def main() -> None:
    python_bad = check_python()
    template_bad = check_templates()
    print(f"python files with a syntax error : {python_bad}")
    print(f"templates that do not compile   : {template_bad}")
    if python_bad or template_bad:
        sys.exit(1)
    print("everything parses and compiles")


if __name__ == "__main__":
    main()
