from contextlib import closing
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'local-lab'))
from counter_store import CounterStore


class ProcessFaultTests(unittest.TestCase):
    def test_real_process_crashes_before_and_after_commit(self):
        for phase in ('before', 'after'):
            with self.subTest(phase=phase), tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / 'counter.sqlite3'
                store = CounterStore(path)
                request_id = 'process-crash-' + phase
                result = subprocess.run([sys.executable, str(Path(__file__).with_name('fault_worker.py')),
                                         str(path), phase, request_id], capture_output=True, timeout=15)
                self.assertEqual(result.returncode, 73, result.stderr.decode(errors='replace'))
                reopened = CounterStore(path)
                self.assertEqual(reopened.read(), 0 if phase == 'before' else 1)
                replay = reopened.increment(request_id, 'b')
                self.assertEqual(replay['replayed'], phase == 'after')
                self.assertEqual(reopened.read(), 1)
                self.assertTrue(reopened.increment(request_id, 'a')['replayed'])
                self.assertEqual(reopened.read(), 1)
                with closing(sqlite3.connect(path)) as database:
                    self.assertEqual(database.execute('SELECT COUNT(*) FROM counter_requests').fetchone()[0], 1)
                    self.assertEqual(database.execute('PRAGMA integrity_check').fetchone()[0], 'ok')


if __name__ == '__main__':
    unittest.main()
