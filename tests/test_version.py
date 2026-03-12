import pytest

from libconda.exceptions import InvalidVersionSpec
from libconda.version import VersionOrder, VersionSpec, normalized_version, ver_eval


def test_version_order_basic():
    assert str(VersionOrder(" 0.4.1.RC ")) == "0.4.1.rc"
    assert normalized_version("0.4.1.RC") == VersionOrder("0.4.1.rc")
    assert VersionOrder("0.4") == VersionOrder("0.4.0")
    assert VersionOrder("0.4.1") > VersionOrder("0.4")
    assert VersionOrder("1.1dev1") < VersionOrder("1.1a1")
    assert VersionOrder("1.1.post1") > VersionOrder("1.1")
    assert VersionOrder("1!0.4.1") > VersionOrder("0.9.9")


def test_version_order_startswith():
    assert VersionOrder("0.4.1").startswith(VersionOrder("0.4"))
    assert VersionOrder("0.4.1+1.3").startswith(VersionOrder("0.4.1+1"))
    assert not VersionOrder("0.4").startswith(VersionOrder("0.4.1"))


def test_version_eval():
    assert ver_eval("1.7.0", "==1.7")
    assert ver_eval("1.7.0", "<=1.7")
    assert not ver_eval("1.7.0", "<1.7")
    assert ver_eval("1.0.0", ">1.0.0a")
    assert ver_eval("1.0", "1.0*")


def test_version_spec_and_errors():
    assert VersionSpec("1.7.1").is_exact()
    assert not VersionSpec("1.7.1*").is_exact()
    assert VersionSpec("1.7.*|1.8.*").match("1.7.1")
    with pytest.raises(InvalidVersionSpec):
        VersionSpec("~")
    with pytest.raises(InvalidVersionSpec):
        VersionOrder("+")
