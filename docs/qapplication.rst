Testing QApplication
====================

If your tests need access to a full ``QApplication`` instance to e.g. test exit
behavior or custom application classes, you can use the techniques described below:


Testing QApplication.exit()
--------------------------------

Some ``pytest-qt`` features, most notably ``waitSignal`` and ``waitSignals``,
depend on the Qt event loop being active. Calling ``QApplication.exit()``
from a test will cause the main event loop and auxiliary event loops to
exit and all subsequent event loops to fail to start. This is a problem if some
of your tests call an application functionality that calls
``QApplication.exit()``.

One solution is to *monkeypatch* ``QApplication.exit()`` in such tests to ensure
it was called by the application code but without effectively calling it.

For example:

.. code-block:: python

    def test_exit_button(qtbot, monkeypatch):
        exit_calls = []
        monkeypatch.setattr(QApplication, "exit", lambda: exit_calls.append(1))
        button = get_app_exit_button()
        button.click()
        assert exit_calls == [1]


Or using the ``mock`` package:

.. code-block:: python

    def test_exit_button(qtbot):
        with mock.patch.object(QApplication, "exit"):
            button = get_app_exit_button()
            button.click()
            assert QApplication.exit.call_count == 1


Testing Custom QApplications
----------------------------

Import ``QApplication`` from the same Qt binding as your application, not
from ``pytestqt.qt_compat``. That module is internal and may not be initialized
when pytest imports your ``conftest.py``.

For example, suppose ``myapp.py`` defines a custom application. This example
uses ``PySide6.QtWidgets``; use ``PyQt6.QtWidgets`` or ``PyQt5.QtWidgets`` instead
if your application uses PyQt.

.. code-block:: python

    from PySide6.QtWidgets import QApplication


    class CustomQApplication(QApplication):
        def __init__(self, *argv):
            super().__init__(*argv)
            self.custom_attr = "xxx"


Override the built-in ``qapp_cls`` fixture in ``conftest.py`` to return the
class, not an instance:

.. code-block:: python

    import pytest
    from myapp import CustomQApplication


    @pytest.fixture(scope="session")
    def qapp_cls():
        return CustomQApplication

Request the :ref:`qapp fixture <qapp-fixture>` in your test to access the
application instance. Let ``qapp`` create it rather than constructing a second
``QApplication``:

.. code-block:: python

    def test_custom_application(qapp):
        assert qapp.custom_attr == "xxx"

.. _setting-qapp-name:

Setting a QApplication name
---------------------------

By default, pytest-qt sets the ``QApplication.applicationName()`` to
``pytest-qt-qapp``. To use a custom name, you can set the ``qt_qapp_name``
option in ``pytest.ini``:

.. code-block:: ini

    [pytest]
    qt_qapp_name = frobnicate-tests


Setting a QApplication organization name
----------------------------------------

By default, pytest-qt sets the ``QApplication.organizationName()`` to
``pytest-qt-qapp``. This is needed, together with the application name,
for ``QSettings`` to work. To use a custom name, you can set the
``qt_qapp_organization_name`` option in ``pytest.ini``:

.. code-block:: ini

    [pytest]
    qt_qapp_organization_name = frobnicate
