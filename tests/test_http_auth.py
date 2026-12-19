import json
import re
import unittest
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from http_fixture import DashboardFixture


class AuthenticationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = DashboardFixture().__enter__()
        with urlopen(cls.fixture.url) as response:
            cls.token = re.search(r"const token='([a-f0-9]+)'", response.read().decode()).group(1)

    @classmethod
    def tearDownClass(cls):
        cls.fixture.__exit__(None, None, None)

    def request(self, path, payload=None, headers=None):
        merged = {'Content-Type': 'application/json'}
        merged.update(headers or {})
        req = Request(self.fixture.url + path, data=json.dumps(payload).encode() if payload is not None else None, headers=merged)
        try:
            with urlopen(req, timeout=10) as response:
                return response.status, response.read()
        except HTTPError as error:
            return error.code, error.read()

    def test_untrusted_actions_do_not_change_counter(self):
        before = json.loads(self.request('/api/counter')[1])['value']
        cases = [{}, {'X-Lab-Token': 'wrong'}, {'X-Lab-Token': 'é'},
                 {'X-Lab-Token': self.token, 'Origin': 'https://untrusted.example'},
                 {'X-Lab-Token': self.token, 'Origin': 'null'},
                 {'X-Lab-Token': self.token, 'Host': 'untrusted.example'}]
        for headers in cases:
            with self.subTest(headers=list(headers)):
                status, _ = self.request('/api/counter', {'request_id': 'unauthorized-test'}, headers)
                self.assertEqual(status, 403)
        self.assertEqual(json.loads(self.request('/api/counter')[1])['value'], before)

    def test_valid_action_and_duplicate_request(self):
        before = json.loads(self.request('/api/counter')[1])['value']
        headers = {'X-Lab-Token': self.token, 'Origin': self.fixture.url}
        for attempt in range(2):
            status, raw = self.request('/api/counter', {'request_id': 'authenticated-test'}, headers)
            self.assertEqual(status, 200)
            result = json.loads(raw)
            self.assertEqual(result['value'], before + 1)
            self.assertEqual(result['replayed'], bool(attempt))

    def test_invalid_body_and_unknown_node_are_rejected(self):
        headers = {'X-Lab-Token': self.token}
        self.assertEqual(self.request('/api/counter', {}, headers)[0], 400)
        self.assertEqual(self.request('/api/action', {'action':'stop','node':'other'}, headers)[0], 400)
        self.assertEqual(self.request('/api/status', headers={'Host':'untrusted.example'})[0], 403)
        self.assertEqual(self.request('/api/test/crash-counter', {'request_id':'untrusted-crash','phase':'before_commit'})[0], 403)

    def test_page_has_dynamic_address_targets(self):
        status, body = self.request('/')
        self.assertEqual(status, 200)
        self.assertIn(b'id="port-a"', body)
        self.assertIn(b'id="port-b"', body)


if __name__ == '__main__':
    unittest.main()
