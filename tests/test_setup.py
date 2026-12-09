import importlib

import pytest

DEPENDENCIES = [
    "dotenv",
    "httpx",
    "langchain_anthropic",
    "langgraph.graph",
    "openpyxl",
    "pandas",
    "playwright.sync_api",
    "streamlit",
    "yaml",
]


@pytest.mark.parametrize("module", DEPENDENCIES)
def test_dependency_imports(module):
    importlib.import_module(module)
