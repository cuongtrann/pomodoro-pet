from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from engine import Engine, format_remaining


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.logs = self.root / 'logs'
        self.logs.mkdir()
        self.seconds = 100
        self.now = datetime(2026, 12, 23, 23, 59, 30, tzinfo=timezone.utc)
        self.engine = self.newEngine()
        self.engine.configure('Học "AI" / thử', 1)

    def newEngine(self):
        return Engine(self.root / 'support', self.logs,
                      clock=lambda: self.seconds, now=lambda: self.now)

    def complete(self):
        self.engine.start()
        self.seconds += 60
        self.engine.finish('completed')
        self.engine.flush()

    def test_complete_preserves_template_and_midnight_duration(self):
        self.complete()
        files = list(self.logs.glob('*.md'))
        self.assertEqual(len(files), 1)
        content = files[0].read_text()
        self.assertTrue(content.startswith('```\n'))
        self.assertIn('session_name: "Học \\"AI\\" / thử"'.replace('\\\\', '\\'), content)
        self.assertIn('date: 2026-12-23', content)
        self.assertIn('start_time: "23:59:30"', content)
        self.assertIn('end_time: "00:00:30"', content)
        self.assertIn('duration: 1\nstatus: completed', content)
        self.assertEqual(len(content.strip().splitlines()), 8)

    def test_early_end_counts_actual_time(self):
        self.engine.start()
        self.seconds += 15
        self.engine.finish('interrupted')
        self.engine.flush()
        content = next(self.logs.glob('*.md')).read_text()
        self.assertIn('duration: 0.25', content)
        self.assertIn('status: interrupted', content)

    def test_repeated_finish_and_retry_are_idempotent(self):
        self.complete()
        self.assertFalse(self.engine.finish())
        self.engine.flush()
        self.assertEqual(len(list(self.logs.glob('*.md'))), 1)

    def test_destination_failure_is_durable_and_retries(self):
        self.engine.start()
        self.seconds += 20
        self.engine.finish()
        self.logs.rmdir()
        with self.assertRaises(OSError):
            self.engine.flush()
        restarted = self.newEngine()
        self.assertEqual(len(restarted.state['pending']), 1)
        self.logs.mkdir()
        restarted.flush()
        self.assertEqual(len(list(self.logs.glob('*.md'))), 1)

    def test_existing_source_is_never_overwritten(self):
        self.engine.start()
        self.seconds += 15
        self.engine.finish()
        collision = self.logs / self.engine.state['pending'][0]['filename']
        collision.write_text('original immutable source')
        self.engine.flush()
        self.assertEqual(collision.read_text(), 'original immutable source')
        self.assertEqual(len(list(self.logs.glob('*.md'))), 2)

    def test_crash_recovery_excludes_time_app_was_not_running(self):
        self.engine.start()
        self.seconds += 12
        self.engine.checkpoint()
        self.seconds += 6000
        restarted = self.newEngine()
        self.assertIsNone(restarted.active)
        restarted.flush()
        content = next(self.logs.glob('*.md')).read_text()
        self.assertIn('duration: 0.2', content)
        self.assertIn('status: interrupted', content)

    def test_publication_ack_failure_does_not_duplicate_file(self):
        self.engine.start()
        self.seconds += 60
        self.engine.finish('completed')
        with patch.object(self.engine, 'commit', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                self.engine.flush()
        self.assertEqual(len(list(self.logs.glob('*.md'))), 1)
        self.newEngine().flush()
        self.assertEqual(len(list(self.logs.glob('*.md'))), 1)

    def test_start_and_finish_are_transactional_on_journal_failure(self):
        with patch.object(self.engine, 'commit', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                self.engine.start()
        self.assertIsNone(self.engine.active)
        self.engine.start()
        self.seconds += 10
        with patch.object(self.engine, 'commit', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                self.engine.finish()
        self.assertIsNotNone(self.engine.active)

    def test_monotonic_time_and_target_clamping(self):
        self.engine.start()
        self.now = datetime(2027, 1, 1, tzinfo=timezone.utc)
        self.seconds += 70
        self.assertEqual(self.engine.elapsed(), 60)
        self.engine.finish('completed')
        self.engine.flush()
        self.assertIn('duration: 1', next(self.logs.glob('*.md')).read_text())

    def test_invalid_and_empty_inputs(self):
        for value in (0, -1, 181, float('nan'), float('inf')):
            with self.assertRaises(ValueError):
                self.engine.configure('task', value)
        self.engine.configure('', 25)
        with self.assertRaises(ValueError):
            self.engine.start()
        self.assertEqual(format_remaining(59.1), '01:00')
        self.assertEqual(format_remaining(0), '00:00')


if __name__ == '__main__':
    unittest.main()
