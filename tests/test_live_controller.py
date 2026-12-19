"""Real local HTTP/app-process tests, isolated from the user's running lab."""
from pathlib import Path
import socket
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'local-lab'))
import dashboard


class LiveControllerTests(unittest.TestCase):
    def test_process_failover_restart_and_transaction_crashes(self):
        # Reserve OS-assigned test ports. Never use the live lab or any named service port.
        reservations = {}
        try:
            for node in ('a', 'b'):
                sock = socket.socket()
                sock.bind(('127.0.0.1', 0))
                reservations[node] = sock
            ports = {node: sock.getsockname()[1] for node, sock in reservations.items()}
            check_free = dashboard.check_free
            self.assertTrue(set(ports.values()).isdisjoint({4321, 8000, 18081, 18082}))
            def check_test_port(port):
                self.assertIn(port, ports.values())
                for node, selected in ports.items():
                    if selected == port and reservations[node] is not None:
                        reservations[node].close()
                        reservations[node] = None
                check_free(port)
            with tempfile.TemporaryDirectory() as folder, patch.object(dashboard, 'PORTS', ports), \
                 patch.object(dashboard, 'COUNTER_DB', Path(folder) / 'counter.sqlite3'), \
                 patch.object(dashboard, 'check_free', side_effect=check_test_port):
                lab = dashboard.Lab()
                def wait_recovered():
                    deadline = time.monotonic() + 15
                    while time.monotonic() < deadline:
                        state = lab.status()
                        if all(n['healthy'] for n in state['nodes']) and not any(s['in_progress'] for s in state['recovery'].values()):
                            return
                        time.sleep(.1)
                    self.fail(f'Owned test backends did not recover: {state}; events={list(lab.events)}')
                try:
                    lab.start('a')
                    lab.start('b')
                    lab.start_monitor()
                    for index, phase in enumerate(('before_commit', 'after_commit'), 1):
                        crashed = lab.active
                        old_pid = lab.children[crashed].pid
                        result = lab.counter(True, 'live-test-' + phase, test_crash=phase)
                        self.assertEqual(result['value'], index)
                        self.assertEqual(result['replayed'], phase == 'after_commit')
                        self.assertNotEqual(lab.active, crashed)
                        survivor = lab.active
                        wait_recovered()
                        self.assertNotEqual(lab.children[crashed].pid, old_pid)
                        self.assertEqual(lab.active, survivor)
                        self.assertTrue(lab.counter(True, 'live-test-' + phase)['replayed'])
                        self.assertEqual(lab.counter()['value'], index)
                    with lab.lock:
                        lab.stop('a')
                        lab.stop('b')
                        with self.assertRaises(RuntimeError):
                            lab.route()
                    wait_recovered()
                    self.assertEqual(lab.counter()['value'], 2)
                finally:
                    lab.close()
                    self.assertTrue(all(child.poll() is not None for child in lab.children.values()))
        finally:
            for sock in reservations.values():
                if sock is not None:
                    sock.close()


if __name__ == '__main__':
    unittest.main()
