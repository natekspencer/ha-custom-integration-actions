"""Tests for the plugin that fails tests on deprecated usage."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest_plugins = ["pytester"]

MESSAGE = (
    "Detected that custom integration 'example' sets `DeviceInfo['connections']`"
    " at custom_components/example/entity.py, line 52: device_info['connections']"
    " = set(). This will stop working in Home Assistant 2027.12.0"
)
TESTS = f"""
import logging

import pytest

frame = logging.getLogger("homeassistant.helpers.frame")


@pytest.fixture
def board():
    frame.warning({MESSAGE!r})


def test_in_setup(board):
    pass


def test_in_call():
    frame.warning({MESSAGE!r})


def test_info_is_fine():
    frame.info("Not a report")


def test_other_loggers_are_fine():
    logging.getLogger("homeassistant.helpers.entity").warning("Not a report")
"""
ANNOTATION = (
    "::{}"
    " file=custom_components/example/entity.py,line=52::Detected that custom"
    " integration 'example'"
)


def test_reports_fail_the_test(pytester: pytest.Pytester) -> None:
    """A report fails the test, wherever in it it happens, and is annotated once."""
    pytester.makepyfile(TESTS)
    result = pytester.runpytest("-p", "deprecated_usage")
    result.assert_outcomes(passed=2, failed=1, errors=1)
    result.stdout.fnmatch_lines(["*Home Assistant reported deprecated usage*"])
    assert result.stdout.str().count(ANNOTATION.format("error")) == 1


@pytest.mark.parametrize("warn", [False, True], ids=["error", "warn"])
def test_reports_from_xdist_workers_are_annotated(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch, warn: bool
) -> None:
    """Workers report to the controller, which annotates the run."""
    pytest.importorskip("xdist")
    if warn:
        monkeypatch.setenv("HA_DEPRECATED_USAGE", "warn")
    monkeypatch.setenv("PYTHONPATH", str(Path(__file__).parents[1] / "checks"))
    pytester.makepyfile(TESTS)
    result = pytester.runpytest_subprocess("-p", "deprecated_usage", "-n", "2")
    if warn:
        result.assert_outcomes(passed=4)
    else:
        result.assert_outcomes(passed=2, failed=1, errors=1)
    level = "warning" if warn else "error"
    assert result.stdout.str().count(ANNOTATION.format(level)) == 1


def test_reports_can_be_warnings(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With HA_DEPRECATED_USAGE=warn, reports are only annotated."""
    monkeypatch.setenv("HA_DEPRECATED_USAGE", "warn")
    pytester.makepyfile(TESTS)
    result = pytester.runpytest("-p", "deprecated_usage")
    result.assert_outcomes(passed=4)
    assert ANNOTATION.format("warning") in result.stdout.str()


def test_annotation_escapes_and_works_without_a_location() -> None:
    """A message that doesn't name a line still annotates, on one line."""
    from deprecated_usage import annotation

    assert annotation("error", "100% wrong\nreally") == "::error::100%25 wrong%0Areally"
