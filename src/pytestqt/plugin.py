from __future__ import annotations

from collections.abc import Generator
import warnings

import pytest

from pytestqt.exceptions import (
    _is_exception_capture_enabled,
    _QtExceptionCaptureManager,
)
from pytestqt.logging import QtLoggingPlugin, _QtMessageCapture, _QT_LOG_CAPTURE_KEY
from pytestqt.qt_compat import qt_api
from pytestqt.qtbot import QtBot, _close_widgets


_QT_EXCEPTION_CAPTURE_KEY: pytest.StashKey[_QtExceptionCaptureManager] = (
    pytest.StashKey()
)
_QT_EXCEPTION_CAPTURE_ENABLED_KEY: pytest.StashKey[bool] = pytest.StashKey()


@pytest.fixture(scope="session")
def qapp_args(pytestconfig):
    """
    Fixture that provides QApplication arguments to use.

    You can override this fixture to pass different arguments to
    ``QApplication``:

    .. code-block:: python

       @pytest.fixture(scope="session")
       def qapp_args():
           return ["prog_name", "--arg=foo"]


    Note that it can only be overridden once at session scope.
    It is not possible to override this per unit test since a QApplication
    cannot be destroyed and recreated within the same app.

    The default value is a list with one element which is determined the same
    way as for ``QApplication.applicationName()``,
    see :ref:`qapp fixture<setting-qapp-name>` for more information.

    """
    return [pytestconfig.getini("qt_qapp_name")]


@pytest.fixture(scope="session")
def qapp_cls():
    """
    Fixture that provides the QApplication subclass to use.

    You can override this fixture to use a custom QApplication subclass from
    your application for tests:

    .. code-block:: python

       @pytest.fixture(scope="session")
       def qapp_cls():
           return myapp.Application

    Or use a ``QCoreApplication`` if you want to test a non-gui Qt application:

       @pytest.fixture(scope="session")
       def qapp_cls():
           return qt_api.QtCore.QCoreApplication
    """
    return qt_api.QtWidgets.QApplication


@pytest.fixture(scope="session")
def qapp(qapp_args, qapp_cls, pytestconfig):
    """
    Fixture that instantiates the QApplication instance that will be used by
    the tests.

    You can use the ``qapp`` fixture in tests which require a ``QApplication``
    to run, but where you don't need full ``qtbot`` functionality.
    """
    app = qt_api.QtWidgets.QApplication.instance()
    if app is None:
        global _qapp_instance
        _qapp_instance = qapp_cls(qapp_args)
        name = pytestconfig.getini("qt_qapp_name")
        _qapp_instance.setApplicationName(name)
        org_name = pytestconfig.getini("qt_qapp_organization_name")
        _qapp_instance.setOrganizationName(org_name)
        return _qapp_instance
    else:
        if not isinstance(app, qapp_cls):
            warnings.warn(
                f"Existing QApplication {app} is not an instance of qapp_cls: "
                f"{qapp_cls}"
            )
        return app


# holds a global QApplication instance created in the qapp fixture; keeping
# this reference alive avoids it being garbage collected too early
_qapp_instance = None


@pytest.fixture
def qtbot(qapp, request):
    """
    Fixture used to create a QtBot instance for using during testing.

    Make sure to call addWidget for each top-level widget you create to ensure
    that they are properly closed after the test ends.
    """
    result = QtBot(request)
    return result


@pytest.fixture
def qtlog(request: pytest.FixtureRequest) -> _QtMessageCapture:
    """
    Fixture giving access to the Qt messages captured during the test.

    Returns an empty capture when capturing is disabled (``no_qt_log`` mark or
    ``--no-qt-log``).
    """
    item: pytest.Item = request.node
    capture = item.stash.get(_QT_LOG_CAPTURE_KEY, None)
    if capture is not None:
        return capture
    else:
        return _QtMessageCapture([])  # pragma: no cover


@pytest.fixture
def qtmodeltester(request):
    """
    Fixture used to create a ModelTester instance to test models.
    """
    from pytestqt.modeltest import ModelTester

    tester = ModelTester(request.config)
    yield tester
    tester._cleanup()


def pytest_addoption(parser):
    parser.addini("qt_api", 'Qt api version to use: "pyside6" , "pyqt6", "pyqt5"')
    parser.addini(
        "qt_no_exception_capture",
        "disable automatic exception capture",
        type="bool",
        default=False,
    )
    parser.addini(
        "qt_default_raising",
        "Default value for the raising parameter of qtbot.waitSignal/waitCallback",
    )
    parser.addini(
        "qt_qapp_name", "The Qt application name to use", default="pytest-qt-qapp"
    )
    parser.addini(
        "qt_qapp_organization_name",
        "The Qt organization name to use",
        default="pytest-qt-qapp",
    )

    default_log_fail = QtLoggingPlugin.LOG_FAIL_OPTIONS[0]
    parser.addini(
        "qt_log_level_fail",
        'log level in which tests can fail: {} (default: "{}")'.format(
            QtLoggingPlugin.LOG_FAIL_OPTIONS, default_log_fail
        ),
        default=default_log_fail,
    )
    parser.addini(
        "qt_log_ignore",
        "list of regexes for messages that should not cause a tests to fails",
        type="linelist",
    )

    group = parser.getgroup("qt", "qt testing")
    group.addoption(
        "--no-qt-log",
        dest="qt_log",
        action="store_false",
        default=True,
        help="disable pytest-qt logging capture",
    )
    group.addoption(
        "--qt-log-format",
        dest="qt_log_format",
        default=None,
        help="defines how qt log messages are displayed.",
    )


def _get_exception_capture_enabled(item: pytest.Item) -> bool:
    """
    Return whether Qt exception capture is enabled for the item, caching it in
    the item's stash so the marker is evaluated (and validated) only once, during
    collection.
    """
    enabled = item.stash.get(_QT_EXCEPTION_CAPTURE_ENABLED_KEY, None)
    if enabled is None:
        enabled = _is_exception_capture_enabled(item)
        item.stash[_QT_EXCEPTION_CAPTURE_ENABLED_KEY] = enabled
    return enabled


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    # Evaluate the qt_no_exception_capture marker of every item during
    # collection, so an invalid marker argument aborts the run with a single
    # error instead of failing each test.
    for item in items:
        _get_exception_capture_enabled(item)


@pytest.hookimpl(wrapper=True, tryfirst=True)
def pytest_runtest_setup(
    item: pytest.Item,
) -> Generator[None, list[object], list[object]]:
    """
    Hook called before test setup starts, to start capturing exceptions
    as early as possible.
    """
    capture_manager = None
    if _get_exception_capture_enabled(item):
        capture_manager = _QtExceptionCaptureManager()
        item.stash[_QT_EXCEPTION_CAPTURE_KEY] = capture_manager
        capture_manager.start()
    result = yield
    _process_events()
    if capture_manager is not None:
        capture_manager.fail_if_exceptions_occurred("SETUP")
    return result


@pytest.hookimpl(wrapper=True, tryfirst=True)
def pytest_runtest_call(
    item: pytest.Item,
) -> Generator[None, list[object], list[object]]:
    """Fail the test if Qt exceptions were captured during the call."""
    result = yield
    _process_events()
    capture_manager = item.stash.get(_QT_EXCEPTION_CAPTURE_KEY, None)
    if capture_manager is not None:
        capture_manager.fail_if_exceptions_occurred("CALL")
    return result


@pytest.hookimpl(wrapper=True, trylast=True)
def pytest_runtest_teardown(
    item: pytest.Item,
) -> Generator[None, list[object], list[object]]:
    """
    Hook wrapping each test teardown: closes the widgets registered with ``qtbot``
    and processes pending events before fixtures are torn down, so events don't
    leak into the next test, and fails the test if Qt exceptions were captured
    during teardown.
    """
    stash = item.stash
    capture_manager = stash.get(_QT_EXCEPTION_CAPTURE_KEY, None)
    # Restore sys.excepthook even if closing widgets or the teardown itself raises.
    try:
        _process_events()
        _close_widgets(item)
        _process_events()
        try:
            result = yield
        finally:
            _process_events(deferred_delete=True)
        if capture_manager is not None:
            capture_manager.fail_if_exceptions_occurred("TEARDOWN")
        return result
    finally:
        if capture_manager is not None:
            capture_manager.finish()
            del stash[_QT_EXCEPTION_CAPTURE_KEY]


def _process_events(*, deferred_delete: bool = False) -> None:
    """Calls app.processEvents() on the current QApplication, if any."""
    app = qt_api.QtWidgets.QApplication.instance()
    if app is not None:
        app.processEvents()
        if deferred_delete:
            # Outside the event loop, processEvents() leaves deleteLater() events queued.
            app.sendPostedEvents(None, qt_api.QtCore.QEvent.Type.DeferredDelete)


def pytest_configure(config):
    # Validate the ini option upfront, so an invalid value aborts the run with
    # a single error instead of failing every test (#576).
    try:
        config.getini("qt_no_exception_capture")
    except (ValueError, pytest.UsageError) as error:
        raise pytest.UsageError(
            f"invalid value for the qt_no_exception_capture ini option: {error}"
        ) from error

    config.addinivalue_line(
        "markers",
        "qt_no_exception_capture([bool]): Disables pytest-qt's automatic "
        "exception capture for the marked tests (pass False to enable it "
        "instead). Takes precedence over the qt_no_exception_capture ini option.",
    )

    config.addinivalue_line(
        "markers", "qt_log_level_fail: overrides qt_log_level_fail ini option."
    )
    config.addinivalue_line(
        "markers", "qt_log_ignore: overrides qt_log_ignore ini option."
    )
    config.addinivalue_line("markers", "no_qt_log: Turn off Qt logging capture.")

    if config.getoption("qt_log") and config.getoption("capture") != "no":
        config.pluginmanager.register(QtLoggingPlugin(config), "_qt_logging")

    qt_api.set_qt_api(config.getini("qt_api"))


def pytest_report_header():
    from pytestqt.qt_compat import qt_api

    v = qt_api.get_versions()
    fields = [
        f"{v.qt_api} {v.qt_api_version}",
        "Qt runtime %s" % v.runtime,
        "Qt compiled %s" % v.compiled,
    ]
    version_line = " -- ".join(fields)
    return [version_line]
