import pytest

from libconda.exceptions import InvalidMatchSpec
from libconda.match_spec import MatchSpec, _parse_spec_str


def test_canonical_string_forms():
    assert str(MatchSpec("numpy")) == "numpy"
    assert str(MatchSpec("numpy=1.7")) == "numpy=1.7"
    assert str(MatchSpec("numpy==1.7")) == "numpy==1.7"
    assert str(MatchSpec("conda-forge::numpy")) == "conda-forge::numpy"
    assert str(MatchSpec("numpy[channel=conda-forge]")) == "conda-forge::numpy"


def test_parse_spec_str_basic():
    assert _parse_spec_str("numpy") == {
        "_original_spec_str": "numpy",
        "name": "numpy",
    }
    assert _parse_spec_str("numpy==1.7") == {
        "_original_spec_str": "numpy==1.7",
        "name": "numpy",
        "version": "1.7",
    }
    assert _parse_spec_str("conda-forge/linux-64::foo>=1.0") == {
        "_original_spec_str": "conda-forge/linux-64::foo>=1.0",
        "channel": "conda-forge",
        "subdir": "linux-64",
        "name": "foo",
        "version": ">=1.0",
    }


def test_match_against_record():
    rec = {
        "name": "numpy",
        "version": "1.21.0",
        "build": "py39h123_0",
        "build_number": 0,
        "channel": "conda-forge",
        "subdir": "linux-64",
    }
    assert MatchSpec("numpy>=1.20").match(rec)
    assert MatchSpec("numpy=1.21").match(rec)
    assert not MatchSpec("numpy<1.20").match(rec)
    assert MatchSpec("conda-forge/linux-64::numpy").match(rec)


def test_invalid_match_spec():
    with pytest.raises(InvalidMatchSpec):
        MatchSpec("!xyz 1.3")
