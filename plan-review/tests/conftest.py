import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
FX = Path(__file__).parent / "fixtures"


@pytest.fixture
def env(tmp_path):
    from planreview.db import connect
    from planreview.store import Store
    con = connect(tmp_path / "plans.db")
    yield con, Store(tmp_path, con), tmp_path
    con.close()
