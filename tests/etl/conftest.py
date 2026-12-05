"""Fixtures for the workbook tests."""
import copy

import pytest

from etl_support import to_frames, valid_rows


@pytest.fixture
def rows():
    """Plain rows of the valid workbook; tests change them and then call to_frames()."""
    return copy.deepcopy(valid_rows())


@pytest.fixture
def frames(rows):
    return to_frames(rows)
