"""Optional Chromium tests. Install requirements-browser.txt and Chromium first."""
import json
import re
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from http_fixture import DashboardFixture
from playwright.sync_api import sync_playwright, expect


class BrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = DashboardFixture().__enter__()
        try:
            cls.playwright = sync_playwright().start()
            cls.browser = cls.playwright.chromium.launch()
        except BaseException:
            cls.fixture.__exit__(None, None, None)
            raise

    @classmethod
    def tearDownClass(cls):
        try:
            cls.browser.close()
            cls.playwright.stop()
        finally:
            cls.fixture.__exit__(None, None, None)

    def setUp(self):
        self.page = self.browser.new_page(viewport={'width':1280,'height':1000})
        self.page.goto(self.fixture.url)
        expect(self.page.locator('#active')).to_have_text('Server B')

    def tearDown(self):
        self.page.close()

    def test_browser_origin_without_token_is_rejected(self):
        response = self.page.request.post(self.fixture.url+'/api/counter',
                                          data=json.dumps({'request_id':'browser-unauthorized'}),
                                          headers={'Content-Type':'application/json','Origin':self.fixture.url})
        self.assertEqual(response.status, 403)

    def test_counter_survives_automatic_recovery_and_reload(self):
        expect(self.page.locator('#counterValue')).to_have_text(re.compile(r'^\d+$'))
        initial = int(self.page.locator('#counterValue').inner_text())
        self.page.get_by_role('button', name='Add 1', exact=True).click()
        expect(self.page.locator('#counterValue')).to_have_text(str(initial+1))
        self.page.get_by_role('button', name='Switch to A', exact=True).click()
        expect(self.page.locator('#active')).to_have_text('Server A')
        expect(self.page.locator('#counterValue')).to_have_text(str(initial+1))
        self.page.get_by_role('button', name='Stop A', exact=True).click()
        expect(self.page.locator('#active')).to_have_text('Server B', timeout=15000)
        expect(self.page.locator('#counterValue')).to_have_text(str(initial+1))
        expect(self.page.get_by_role('button',name='Switch to A',exact=True)).to_be_enabled(timeout=15000)
        self.page.reload()
        expect(self.page.locator('#counterValue')).to_have_text(str(initial+1))
        expect(self.page.locator('#active')).to_have_text('Server B')
        artifacts=Path('test-artifacts')
        artifacts.mkdir(exist_ok=True)
        self.page.screenshot(path=str(artifacts/'dashboard-browser.png'),full_page=True)


if __name__ == '__main__':
    unittest.main()
