from contextlib import redirect_stdout, redirect_stderr
import importlib.util
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[1] / 'cli-demo' / 'switchboard.py'


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        spec = importlib.util.spec_from_file_location('isolated_cli', SOURCE)
        self.cli = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.cli)
        c = self.cli
        c.ROOT = Path(self.folder.name)
        c.DEMO = c.ROOT / '.switchboard-demo'
        c.PRIMARY = c.DEMO / 'hosts' / 'primary'
        c.STANDBY = c.DEMO / 'hosts' / 'standby'
        c.BACKUPS = c.DEMO / 'independent-backups'
        with redirect_stdout(io.StringIO()):
            c.initialize()
        self.target = c.STANDBY / c.APP_FILE
        self.target.write_bytes(b'{"previous":"standby data"}')
        self.old = self.target.read_bytes()
        self.record = c.DEMO / 'last-recovery.json'
        self.record.write_bytes(b'{"previous":"record"}')

    def tearDown(self):
        self.folder.cleanup()

    def run_recovery(self):
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            return self.cli.recover(True)

    def assert_old_state_preserved(self):
        self.assertEqual(self.target.read_bytes(), self.old)
        self.assertEqual(self.record.read_bytes(), b'{"previous":"record"}')
        self.assertFalse(self.target.with_suffix('.json.partial').exists())

    def test_backup_checksum_failure_preserves_standby(self):
        digest = self.cli.digest
        def altered(path):
            return '0' * 64 if path.parent == self.cli.BACKUPS else digest(path)
        with patch.object(self.cli, 'digest', side_effect=altered):
            self.assertEqual(self.run_recovery(), 4)
        self.assert_old_state_preserved()

    def test_staged_restore_checksum_failure_preserves_standby(self):
        digest = self.cli.digest
        def altered(path):
            return '0' * 64 if path.suffix == '.partial' else digest(path)
        with patch.object(self.cli, 'digest', side_effect=altered):
            self.assertEqual(self.run_recovery(), 4)
        self.assert_old_state_preserved()

    def test_successful_restore_replaces_only_after_validation(self):
        self.assertEqual(self.run_recovery(), 0)
        self.assertEqual(self.target.read_bytes(), (self.cli.PRIMARY / self.cli.APP_FILE).read_bytes())
        with redirect_stdout(io.StringIO()):
            self.assertEqual(self.cli.verify_recovery(), 0)


if __name__ == '__main__':
    unittest.main()
