"""Exercise AppKit lifecycle callbacks with isolated state, without sleeping the Mac."""
from pathlib import Path
import plistlib
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from app import A, F, Controller
from engine import Engine
from power import lid_closed


class AppEventsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.logs = self.root / 'logs'
        self.logs.mkdir()
        self.seconds = 0
        self.controller = Controller.alloc().init()
        self.controller.engine = Engine(self.root / 'support', self.logs, clock=lambda: self.seconds)
        self.controller.engine.configure('Lifecycle test', 1)
        self.controller.engine.start()
        self.controller.done = False
        self.controller.refresh = lambda: None
        self.controller.error = None

    def test_workspace_sleep_event_ends_session_once(self):
        self.seconds = 12
        self.controller.willSleep_(None)
        self.controller.willSleep_(None)
        self.assertIsNone(self.controller.engine.active)
        content = next(self.logs.glob('*.md')).read_text()
        self.assertIn('status: interrupted', content)
        self.assertIn('duration: 0.2', content)
        self.assertEqual(len(list(self.logs.glob('*.md'))), 1)

    def test_quit_persists_interrupted_session(self):
        self.seconds = 30
        result = self.controller.applicationShouldTerminate_(None)
        self.assertEqual(result, A.NSTerminateNow)
        self.assertIn('status: interrupted', next(self.logs.glob('*.md')).read_text())

    def test_background_activity_ends_with_session(self):
        self.controller.activity = F.NSProcessInfo.processInfo().beginActivityWithOptions_reason_(
            F.NSActivityUserInitiatedAllowingIdleSystemSleep, 'Pomodoro test')
        self.seconds = 10
        self.controller.finishSession_('interrupted')
        self.assertIsNone(self.controller.activity)

    def test_closed_lid_ends_session_without_system_sleep(self):
        self.seconds = 15
        self.controller.last_lid_check = 0
        self.controller.last_checkpoint = 0
        self.controller.last_retry = 0
        with patch('app.lid_closed', return_value=True), patch('app.SUPPORT', self.root):
            self.controller.tick_(None)
        self.assertIsNone(self.controller.engine.active)
        self.assertIn('status: interrupted', next(self.logs.glob('*.md')).read_text())

    def test_lid_state_reads_boolean_and_handles_missing_tool(self):
        result = subprocess.CompletedProcess([], 0, plistlib.dumps([{'AppleClamshellState': True}]), b'')
        with patch('power.subprocess.run', return_value=result):
            self.assertTrue(lid_closed())
        with patch('power.subprocess.run', side_effect=OSError('unavailable')):
            self.assertFalse(lid_closed())


if __name__ == '__main__':
    unittest.main()
