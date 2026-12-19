from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'local-lab'))
from counter_store import CounterStore


class CounterTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.path = Path(self.folder.name) / 'counter.sqlite3'
        self.store = CounterStore(self.path)

    def tearDown(self):
        self.folder.cleanup()

    def test_replay_across_reopened_store(self):
        first = self.store.increment('operation-0001', 'a')
        self.store.increment('operation-0002', 'a')
        other = CounterStore(self.path)
        replay = other.increment('operation-0001', 'b')
        self.assertEqual(replay['value'], first['value'])
        self.assertTrue(replay['replayed'])
        self.assertEqual(replay['applied_node'], 'a')
        self.assertEqual(other.read(), 2)

    def test_failure_before_commit_rolls_back_both_records(self):
        def fail():
            raise RuntimeError('simulated pre-commit failure')
        with self.assertRaises(RuntimeError):
            self.store.increment('operation-before', 'a', before_commit=fail)
        self.assertEqual(self.store.read(), 0)
        result = self.store.increment('operation-before', 'b')
        self.assertEqual(result['value'], 1)
        self.assertFalse(result['replayed'])

    def test_failure_after_commit_replays_saved_result(self):
        def fail():
            raise RuntimeError('simulated lost reply')
        with self.assertRaises(RuntimeError):
            self.store.increment('operation-after', 'a', after_commit=fail)
        result = self.store.increment('operation-after', 'b')
        self.assertEqual(self.store.read(), 1)
        self.assertTrue(result['replayed'])
        self.assertEqual(result['applied_node'], 'a')

    def test_concurrent_duplicates_have_one_effect_per_id(self):
        ids = [f'operation-{i:04d}' for i in range(20)]
        def apply(request_id):
            return self.store.increment(request_id, 'a')
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(apply, ids * 3))
        self.assertEqual(self.store.read(), 20)
        self.assertEqual(sum(not result['replayed'] for result in results), 20)
        for request_id in ids:
            self.assertEqual(len({r['value'] for r in results if r['request_id'] == request_id}), 1)
        with closing(sqlite3.connect(self.path)) as database:
            self.assertEqual(database.execute('PRAGMA integrity_check').fetchone()[0], 'ok')

    def test_invalid_ids_never_change_value(self):
        for request_id in (None, '', 'short', 'bad request id', 'x' * 129):
            with self.assertRaises(ValueError):
                self.store.increment(request_id, 'a')
        self.assertEqual(self.store.read(), 0)


if __name__ == '__main__':
    unittest.main()
