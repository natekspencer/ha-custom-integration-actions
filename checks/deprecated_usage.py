"""pytest plugin that fails a test when Home Assistant reports deprecated usage.

Home Assistant reports a custom integration using something deprecated, like setting
a key on a DeviceInfo, by logging a warning from its frame helper rather than
raising. Tests keep passing on the version that warns, and only fail once the
deprecated usage is removed, which is too late to fix it before users upgrade.

Each report fails the test it happened in, and is repeated at the end of the run as
a GitHub annotation on the line that caused it. With HA_DEPRECATED_USAGE=warn, the
reports are only annotated as warnings.
"""

from __future__ import annotations

from collections.abc import Generator
import logging
import os
import re

import pytest

FRAME_LOGGER = "homeassistant.helpers.frame"
# Where Home Assistant says the usage is, e.g. "at custom_components/x/y.py, line 52:"
LOCATION = re.compile(r" at (?P<file>\S+), line (?P<line>\d+): ")


class Reports(logging.Handler):
    """Collect what Home Assistant reports while a test runs."""

    def __init__(self) -> None:
        """Collect warnings and anything more severe."""
        super().__init__(logging.WARNING)
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        """Keep the message of a report."""
        self.messages.append(record.getMessage())


TEST_REPORTS = pytest.StashKey[Reports]()
# Set on a test report, which pytest-xdist sends from its workers to the controller
REPORT_ATTRIBUTE = "deprecated_usage"


def warn_only() -> bool:
    """Return whether reports are only warnings."""
    return os.environ.get("HA_DEPRECATED_USAGE", "error") == "warn"


def pytest_configure(config: pytest.Config) -> None:
    """Start the run with nothing reported."""
    config.pluginmanager.register(Summary(), "deprecated_usage_summary")


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_protocol(item: pytest.Item) -> Generator[None]:
    """Collect reports from the setup, call and teardown of a test."""
    reports = item.stash[TEST_REPORTS] = Reports()
    logger = logging.getLogger(FRAME_LOGGER)
    logger.addHandler(reports)
    try:
        yield
    finally:
        logger.removeHandler(reports)


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item: pytest.Item) -> Generator[None]:
    """Fail the phase of a test that something was reported in."""
    outcome = yield
    reports = item.stash.get(TEST_REPORTS, None)
    if reports is None or not reports.messages:
        return
    messages, reports.messages = reports.messages, []
    report = outcome.get_result()
    setattr(report, REPORT_ATTRIBUTE, messages)
    if report.passed and not warn_only():
        report.outcome = "failed"
        report.longrepr = "Home Assistant reported deprecated usage:\n" + "\n".join(
            messages
        )


def annotation(level: str, message: str) -> str:
    """Return a GitHub annotation for a report, on its line if it says which."""
    where = ""
    if match := LOCATION.search(message):
        where = f" file={match['file']},line={match['line']}"
    escaped = message.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    return f"::{level}{where}::{escaped}"


class Summary:
    """Annotate what was reported once the run ends."""

    def __init__(self) -> None:
        """Start with nothing reported, in order and without repeats."""
        self.messages: dict[str, None] = {}

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        """Keep the reports of a test, run here or by an xdist worker."""
        if messages := getattr(report, REPORT_ATTRIBUTE, None):
            self.messages.update(dict.fromkeys(messages))

    def pytest_terminal_summary(
        self, terminalreporter: pytest.TerminalReporter
    ) -> None:
        """Annotate each report once, however many tests it happened in."""
        level = "warning" if warn_only() else "error"
        for message in self.messages:
            terminalreporter.write_line(annotation(level, message))
