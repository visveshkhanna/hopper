import time

import pytest


@pytest.mark.parametrize("n", range(3))
def test_part(n):
    time.sleep(0.6)
