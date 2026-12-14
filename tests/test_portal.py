import unittest
from unittest.mock import Mock, patch
import requests
from delivery import CheckerError
from news_checker import portal_request


class PortalTests(unittest.TestCase):
    @patch('time.sleep')
    def test_gateway_retry(self, sleep):
        bad = requests.Response()
        bad.status_code = 503
        good = Mock()
        good.json.return_value = []
        get = Mock(side_effect=[bad, good])
        self.assertEqual(portal_request('announcements', get, 'url'), [])
        sleep.assert_called_once()

    def test_login_not_retried_or_leaked(self):
        post = Mock(side_effect=requests.Timeout('secret'))
        with self.assertRaisesRegex(CheckerError, '^Portal login: Timeout$'):
            portal_request('login', post, 'secret')
        post.assert_called_once()

    def test_invalid_json(self):
        get = Mock()
        get.return_value.json.side_effect = ValueError('secret')
        with self.assertRaisesRegex(CheckerError, '^Portal announcements: invalid JSON$'):
            portal_request('announcements', get, 'secret')

    @patch('news_checker.requests.Session')
    def test_missing_form_token_stops_before_login(self, session):
        from news_checker import check_for_update
        session.return_value.get.return_value.text = '<html></html>'
        with self.assertRaisesRegex(CheckerError, 'missing verification token'):
            check_for_update()
        session.return_value.post.assert_not_called()
