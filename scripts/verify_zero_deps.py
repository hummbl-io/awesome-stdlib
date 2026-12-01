#!/usr/bin/env python3
"""Check Python snippet imports and verify Go recipe modules and tests."""

import argparse
import ast
import json
import os
import re
import subprocess
import sys
from pathlib import Path

GO_RECIPES = "recipes/go"
GO_MODULE = f"github.com/hummbl-io/awesome-stdlib/{GO_RECIPES}"


def get_stdlib_module_names() -> set[str]:
    """Returns the comprehensive set of standard library module names."""
    if hasattr(sys, "stdlib_module_names"):
        names = set(sys.stdlib_module_names)
    else:
        names = set(sys.builtin_module_names)
    
    # Common internal/platform standard modules
    names.update({"tomllib", "wsgiref", "_thread", "_winapi", "winreg", "posix", "nt", "msvcrt"})
    return names


def verify_code_snippet(code: str, context_name: str) -> list[str]:
    """Parses code and returns a list of illegal non-stdlib imports."""
    errors = []
    stdlib_names = get_stdlib_module_names()

    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        return [f"{context_name}: SyntaxError: {e}"]

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root_pkg = alias.name.split(".")[0]
                if root_pkg not in stdlib_names:
                    errors.append(f"{context_name}: Illegal third-party import 'import {alias.name}'")
        elif (
            isinstance(node, ast.ImportFrom)
            and node.module
            and not node.level
            and node.module.split(".")[0] not in stdlib_names
        ):
            errors.append(f"{context_name}: Illegal third-party import 'from {node.module} import ...'")

    return errors


def extract_python_blocks_from_markdown(md_path: Path) -> list[tuple[int, str]]:
    """Extracts all fenced python code blocks from a markdown file."""
    content = md_path.read_text(encoding="utf-8")
    pattern = re.compile(r"```python\s*(.*?)\s*```", re.DOTALL)
    blocks = []
    for i, match in enumerate(pattern.finditer(content)):
        blocks.append((i + 1, match.group(1)))
    return blocks


def recipes_by_id(entries: object, language: str) -> dict:
    if not isinstance(entries, list) or not entries:
        raise ValueError(f"registry.json needs a non-empty {language} recipe list")

    recipes = {}
    for recipe in entries:
        recipe_id = recipe.get("id") if isinstance(recipe, dict) else None
        if not isinstance(recipe_id, str) or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", recipe_id):
            raise ValueError(f"invalid {language} recipe ID: {recipe_id!r}")
        if recipe_id in recipes:
            raise ValueError(f"duplicate {language} recipe ID: {recipe_id}")
        recipes[recipe_id] = recipe
    return recipes


def verify_python(repo_root: Path, recipes: dict) -> None:
    blocks = extract_python_blocks_from_markdown(repo_root / "README.md")
    if not blocks or any(not code.strip() for _, code in blocks):
        raise ValueError("README.md needs non-empty Python code blocks")

    errors = []
    for idx, code in blocks:
        errors.extend(verify_code_snippet(code, f"README.md block #{idx}"))
    for recipe_id, recipe in recipes.items():
        code = recipe.get("code")
        if not isinstance(code, str) or not code.strip():
            raise ValueError(f"registry.json recipe '{recipe_id}' needs Python code")
        errors.extend(verify_code_snippet(code, f"registry.json recipe '{recipe_id}'"))
    if errors:
        raise ValueError("\n".join(errors))
    print(f"Python: checked imports in {len(blocks)} README blocks and {len(recipes)} recipes")


def go_command(go_root: Path, *args: str) -> str:
    env = dict(
        os.environ,
        CGO_ENABLED="0",
        GO111MODULE="on",
        GOENV="off",
        GOFLAGS="",
        GOPROXY="off",
        GONOPROXY="none",
        GOSUMDB="off",
        GOTOOLCHAIN="local",
        GOWORK="off",
    )
    result = subprocess.run(
        ["go", *args], cwd=go_root, env=env, capture_output=True, encoding="utf-8",
    )
    if result.returncode:
        raise ValueError(f"go {' '.join(args)} failed\n{result.stderr}{result.stdout}")
    return result.stdout


def verify_go(repo_root: Path, recipes: dict) -> None:
    go_root = repo_root / GO_RECIPES
    if not (go_root / "go.mod").is_file():
        raise ValueError(f"missing {GO_RECIPES}/go.mod")

    source_dirs = {path.parent.relative_to(go_root).as_posix() for path in go_root.rglob("*.go")}
    if source_dirs != recipes.keys():
        raise ValueError(
            f"Go recipe directories differ from registry.json: "
            f"missing {sorted(recipes.keys() - source_dirs)}, unlisted {sorted(source_dirs - recipes.keys())}"
        )
    for recipe_id, recipe in recipes.items():
        if recipe.get("directory") != f"{GO_RECIPES}/{recipe_id}":
            raise ValueError(f"incorrect Go recipe directory for '{recipe_id}'")

    modules = go_command(go_root, "list", "-mod=readonly", "-m", "all").splitlines()
    if modules != [GO_MODULE]:
        raise ValueError(f"expected only the Go recipe module, found: {', '.join(modules)}")

    output = go_command(go_root, "test", "-mod=readonly", "-json", "-count=1", "./...")
    passed_packages = set()
    for line in output.splitlines():
        event = json.loads(line)
        if event.get("Action") == "pass" and event.get("Test"):
            passed_packages.add(event["Package"])
    untested = {f"{GO_MODULE}/{recipe_id}" for recipe_id in recipes} - passed_packages
    if untested:
        raise ValueError(f"no passing Go tests for: {', '.join(sorted(untested))}")
    print(f"Go: checked the offline module graph and tested all recipes ({len(recipes)} total)")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--language", choices=("python", "go"), help="check one language (default: both)")
    args = parser.parse_args()
    repo_root = Path(__file__).resolve().parent.parent

    try:
        registry = json.loads((repo_root / "registry.json").read_text(encoding="utf-8"))
        if not isinstance(registry, dict):
            raise ValueError("registry.json must contain an object")
        languages = registry.get("language_recipes")
        if not isinstance(languages, dict) or languages.keys() != {"go"}:
            raise ValueError("registry.json language_recipes must list the supported Go recipes")
        python_recipes = recipes_by_id(registry.get("recipes"), "Python")
        go_recipes = recipes_by_id(languages["go"], "Go")
        if args.language in (None, "python"):
            verify_python(repo_root, python_recipes)
        if args.language in (None, "go"):
            verify_go(repo_root, go_recipes)
    except (OSError, ValueError) as e:
        print(f"Verification failed: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
