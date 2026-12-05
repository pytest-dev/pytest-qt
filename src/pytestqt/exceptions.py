from __future__ import annotations

import functools
import sys
import traceback
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from types import TracebackType
from typing import Unpack

import pytest

CapturedException = tuple[type[BaseException], BaseException, TracebackType | None]
CapturedExceptions = list[CapturedException]
ExceptHook = Callable[[Unpack[CapturedException]], object]


@contextmanager
def capture_exceptions() -> Iterator[CapturedExceptions]:
    """
    Context manager that captures exceptions that happen insides its context,
    and returns them as a list of (type, value, traceback) after the
    context ends.
    """
    manager = _QtExceptionCaptureManager()
    manager.start()
    try:
        yield manager.exceptions
    finally:
        manager.finish()


def _except_hook(
    type_: type[BaseException],
    value: BaseException,
    tback: TracebackType | None,
    exceptions: CapturedExceptions,
) -> None:
    """Hook functions installed by _QtExceptionCaptureManager"""
    exceptions.append((type_, value, tback))
    sys.stderr.write(format_captured_exceptions([(type_, value, tback)]))


class _QtExceptionCaptureManager:
    """
    Manages exception capture context.
    """

    def __init__(self) -> None:
        self.old_hook: ExceptHook | None = None
        self.exceptions: CapturedExceptions = []

    def start(self) -> None:
        """Start exception capturing by installing a hook into sys.excepthook
        that records exceptions received into ``self.exceptions``.
        """
        self.old_hook = sys.excepthook
        sys.excepthook = functools.partial(_except_hook, exceptions=self.exceptions)

    def finish(self) -> None:
        """Stop exception capturing, restoring the original hook.

        Can be called multiple times.
        """
        if self.old_hook is not None:
            sys.excepthook = self.old_hook
            self.old_hook = None

    def fail_if_exceptions_occurred(self, when: str) -> None:
        """calls pytest.fail() with an informative message if exceptions
        have been captured so far. Before pytest.fail() is called, also
        finish capturing.
        """
        if self.exceptions:
            self.finish()
            exceptions = self.exceptions
            self.exceptions = []
            prefix = "%s ERROR: " % when
            msg = prefix + format_captured_exceptions(exceptions)
            del exceptions[:]  # Don't keep exceptions alive longer.
            if hasattr(sys, "last_exc"):
                # typeshed declares last_exc (as BaseException) only on Python 3.12+:
                # the ignore is needed there, and unused when mypy targets older versions.
                sys.last_exc = None  # type: ignore[assignment,unused-ignore]
            pytest.fail(msg, pytrace=False)


def format_captured_exceptions(exceptions: CapturedExceptions) -> str:
    """
    Formats exceptions given as (type, value, traceback) into a string
    suitable to display as a test failure.
    """
    from io import StringIO

    stream = StringIO()
    stream.write("Exceptions caught in Qt event loop:\n")
    sep = "_" * 80 + "\n"
    stream.write(sep)
    for exc_type, value, tback in exceptions:
        traceback.print_exception(exc_type, value, tback, file=stream)
        stream.write(sep)
    return stream.getvalue()


def _is_exception_capture_enabled(item: pytest.Item) -> bool:
    """
    Return whether Qt exception capture is enabled for the test item.

    Raises ``pytest.UsageError`` if the ``qt_no_exception_capture`` marker has
    invalid arguments.
    """
    marker = item.get_closest_marker("qt_no_exception_capture")
    if marker is not None:
        # The marker, with or without an argument, overrides the ini option.
        if marker.kwargs or len(marker.args) > 1:
            raise pytest.UsageError(
                "qt_no_exception_capture marker accepts at most one positional "
                f"bool argument, got args={marker.args!r} kwargs={marker.kwargs!r}"
            )
        if marker.args:
            (disabled,) = marker.args
            if not isinstance(disabled, bool):
                raise pytest.UsageError(
                    "qt_no_exception_capture marker argument must be a bool, "
                    f"got {disabled!r} ({type(disabled).__name__})"
                )
        else:
            disabled = True
    else:
        disabled = item.config.getini("qt_no_exception_capture")
    return not disabled


class TimeoutError(Exception):
    """
    .. versionadded:: 2.1

    Exception thrown by :class:`pytestqt.qtbot.QtBot` methods.

    Access via ``qtbot.TimeoutError``.
    """


class ScreenshotError(Exception):
    """
    .. versionadded:: 4.1

    Exception thrown by :meth:`pytestqt.qtbot.QtBot.screenshot` if taking the
    screenshot failed.

    .. versionchanged:: 4.2

        Access via ``qtbot.ScreenshotError``.
    """
