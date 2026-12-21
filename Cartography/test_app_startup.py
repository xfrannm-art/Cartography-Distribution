import os
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from app import main
from app_updates import UpdateCheckResult


class FakeSignal:
    def __init__(self):
        self.callback = None

    def connect(self, callback):
        self.callback = callback

    def emit(self, value):
        self.callback(value)


class FakeUpdateWorker:
    def __init__(self):
        self.result_ready = FakeSignal()
        self.started = False

    def start(self):
        self.started = True


class StartupOrderTests(unittest.TestCase):
    def test_main_window_is_shown_before_release_notes(self):
        qt_app = Mock()
        qt_app.primaryScreen.return_value = None
        qt_app.exec.return_value = 0
        startup_events = []
        splash = Mock()
        splash.close.side_effect = lambda: startup_events.append(
            "splash_closed"
        )
        window = Mock()
        window.requires_initial_configuration = False
        window.ui_scale = 1.0
        window.open_community.side_effect = lambda: startup_events.append(
            "community_opened"
        )
        window.show.side_effect = lambda: startup_events.append(
            "window_shown"
        )
        update_worker = FakeUpdateWorker()

        with patch("app.QApplication", return_value=qt_app), patch(
            "app.install_qt_spanish_translations"
        ), patch("app.migrate_legacy_state_directory"), patch(
            "app.QIcon"
        ), patch("app.QFont"), patch(
            "app.register_home_font", return_value="Droid Sans"
        ), patch("app.StartupSplash", return_value=splash), patch(
            "app.MainWindow", return_value=window
        ), patch(
            "app.show_patch_notes_if_needed",
            side_effect=lambda _window: startup_events.append("patch_notes"),
        ), patch(
            "app.UpdateCheckWorker", return_value=update_worker
        ), patch("app.monotonic", side_effect=(10.0, 11.0)), patch(
            "app.QTimer.singleShot"
        ) as schedule:
            self.assertEqual(main(), 0)
            self.assertTrue(update_worker.started)
            _delay, finish_loading = schedule.call_args.args
            finish_loading()
            splash.finish_loading.call_args.args[0]()
            update_worker.result_ready.emit(
                UpdateCheckResult(update=None, error=None)
            )

        self.assertEqual(
            startup_events,
            [
                "community_opened",
                "splash_closed",
                "window_shown",
                "patch_notes",
            ],
        )


if __name__ == "__main__":
    unittest.main()
