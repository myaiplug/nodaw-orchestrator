from __future__ import annotations

import os
from pathlib import Path

import pytest

from nodaw_translator.testing.flpbuilder import demo_project

ASSETS = Path(os.environ.get("NODAW_PYFLP_ASSETS", Path(__file__).parent / "assets" / "pyflp"))


@pytest.fixture(scope="session")
def demo_flp(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return demo_project().write(tmp_path_factory.mktemp("flp") / "demo.flp")


@pytest.fixture(scope="session")
def demo_recipe(demo_flp: Path):
    from nodaw_translator.parser import parse_flp

    return parse_flp(demo_flp)


@pytest.fixture(scope="session")
def assets() -> Path:
    if not (ASSETS / "FL 20.8.4.flp").exists():
        pytest.skip("PyFLP fixtures not present. Run scripts/fetch_fixtures.sh to enable.")
    return ASSETS
