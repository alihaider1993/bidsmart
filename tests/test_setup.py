import importlib

import pytest

DEPENDENCIES = [
    "anthropic",
    "dotenv",
    "httpx",
    "langgraph.graph",
    "openpyxl",
    "playwright.sync_api",
    "yaml",
]


@pytest.mark.parametrize("module", DEPENDENCIES)
def test_dependency_imports(module):
    importlib.import_module(module)
