import importlib

import pytest


@pytest.mark.parametrize("name", ["grabbit", "grabbit.core", "grabbit.app", "grabbit.host"])
def test_import(name):
    assert importlib.import_module(name)
