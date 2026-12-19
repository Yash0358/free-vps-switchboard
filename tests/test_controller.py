import http.client
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'local-lab'))
import dashboard


class ControllerTests(unittest.TestCase):
    def test_local_listener_does_not_require_reverse_dns(self):
        with patch.object(dashboard.socket, 'getfqdn', side_effect=AssertionError('Unexpected DNS lookup')):
            with dashboard.LocalHTTPServer(('127.0.0.1', 0), dashboard.BaseHTTPRequestHandler) as server:
                self.assertEqual(server.server_name, '127.0.0.1')
                self.assertEqual(server.server_port, server.server_address[1])

    def setUp(self):
        self.lab = dashboard.Lab()

    def health_map(self, states):
        self.lab.health = lambda node: {'healthy': states[node]}

    def test_malformed_health_responses_are_unhealthy(self):
        child = MagicMock(pid=123)
        child.poll.return_value = None
        self.lab.children['a'] = child
        for value in ([], None, 3, 'text', True):
            with self.subTest(value=value):
                response = MagicMock(status=200)
                response.read.return_value = json.dumps(value).encode()
                connection = MagicMock()
                connection.getresponse.return_value = response
                with patch.object(dashboard.http.client, 'HTTPConnection', return_value=connection):
                    self.assertFalse(self.lab.health('a')['healthy'])
                connection.close.assert_called_once()

    def test_monitor_keeps_running_after_non_object_json(self):
        child = MagicMock(pid=123)
        child.poll.return_value = None
        self.lab.children = {'a': child, 'b': child}
        response = MagicMock(status=200)
        response.read.return_value = b'[]'
        connection = MagicMock()
        connection.getresponse.return_value = response
        self.lab.monitor_stop = MagicMock()
        self.lab.monitor_stop.wait.side_effect = [False, False, True]
        self.lab.schedule_recovery = MagicMock()
        with patch.object(dashboard.http.client, 'HTTPConnection', return_value=connection):
            self.lab.monitor()
        self.assertEqual({call.args[0] for call in self.lab.schedule_recovery.call_args_list}, {'a', 'b'})

    def test_failover_keeps_recovered_node_as_standby(self):
        states = {'a': True, 'b': False}
        self.health_map(states)
        self.assertEqual(self.lab.route(), 'a')
        states['b'] = True
        self.assertEqual(self.lab.route(), 'a')

    def test_both_down_logs_once_then_recovers(self):
        states = {'a': False, 'b': False}
        self.health_map(states)
        for _ in range(3):
            with self.assertRaises(RuntimeError):
                self.lab.route()
        self.assertEqual(len(self.lab.events), 1)
        states['a'] = True
        self.assertEqual(self.lab.route(), 'a')

    def test_restart_recovers_owned_standby_without_moving_route(self):
        states = {'a': False, 'b': True}
        self.health_map(states)
        self.lab.monitor_stop = MagicMock()
        self.lab.monitor_stop.wait.return_value = False
        self.lab.monitor_stop.is_set.return_value = False
        self.lab.stop = MagicMock()
        child = MagicMock()
        child.poll.return_value = None
        def spawn(node):
            self.lab.children[node] = child
            states[node] = True
        self.lab.spawn = MagicMock(side_effect=spawn)
        self.lab.recovery['a']['in_progress'] = True
        self.lab.recover_node('a')
        self.lab.stop.assert_called_once_with('a')
        self.lab.spawn.assert_called_once_with('a')
        self.assertEqual(self.lab.active, 'b')
        self.assertEqual(self.lab.recovery['a']['restarts'], 1)
        self.assertFalse(self.lab.recovery['a']['in_progress'])

    def test_restart_failure_obeys_backoff(self):
        self.health_map({'a': False, 'b': True})
        self.lab.monitor_stop = MagicMock()
        self.lab.monitor_stop.wait.return_value = False
        self.lab.monitor_stop.is_set.return_value = False
        self.lab.stop = MagicMock()
        self.lab.spawn = MagicMock(side_effect=OSError('occupied test port'))
        self.lab.recover_node('a')
        self.assertEqual(self.lab.recovery['a']['retry_count'], 1)
        with patch.object(dashboard.threading, 'Thread') as thread:
            self.lab.schedule_recovery('a')
            thread.assert_not_called()

    def test_shutdown_attempts_every_owned_child_after_timeout(self):
        self.lab.children = {'a': MagicMock(), 'b': MagicMock()}
        self.lab.stop = MagicMock(side_effect=[subprocess.TimeoutExpired('owned-a', 5), None])
        with self.assertRaisesRegex(RuntimeError, 'A'):
            self.lab.close()
        self.assertEqual([call.args[0] for call in self.lab.stop.call_args_list], ['a', 'b'])
        self.assertTrue(self.lab.monitor_stop.is_set())

    def test_shutdown_attempts_every_child_when_both_stops_fail(self):
        self.lab.children = {'a': MagicMock(), 'b': MagicMock()}
        self.lab.stop = MagicMock(side_effect=OSError('stop denied'))
        with self.assertRaisesRegex(RuntimeError, 'A, B'):
            self.lab.close()
        self.assertEqual(self.lab.stop.call_count, 2)

    def test_workers_use_base_interpreter_in_virtual_environment(self):
        with patch.object(dashboard.sys, 'executable', 'venv-launcher.exe'), \
             patch.object(dashboard.sys, '_base_executable', 'base-python.exe', create=True), \
             patch.object(dashboard, 'check_free'), \
             patch.object(dashboard.subprocess, 'Popen') as spawn:
            self.lab.spawn('a')
            self.assertEqual(spawn.call_args.args[0][0], 'base-python.exe')
            self.assertIs(self.lab.children['a'], spawn.return_value)


if __name__ == '__main__':
    unittest.main()
