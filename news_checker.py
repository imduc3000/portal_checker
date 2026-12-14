from __future__ import annotations
import os
from delivery import CheckerError
from html.parser import HTMLParser
from urllib.parse import urljoin
from typing import List, Dict

import requests
from dotenv import load_dotenv

class LoginForm(HTMLParser):
    token = None

    def handle_starttag(self, tag, attrs):
        fields = dict(attrs)
        if tag == "input" and fields.get("name") == "__RequestVerificationToken":
            self.token = fields.get("value")


def check_for_update() -> List[Dict] | None: 
    load_dotenv()

    header = os.getenv("HEADERS")
    login_url = os.getenv("LOGIN_URL")
    api_url = os.getenv("API_URL")
    username = os.getenv("PORTAL_USERNAME")
    password = os.getenv("PORTAL_PASSWORD")


    session = requests.Session()
    if header:
        session.headers.update({"User-Agent": header})

    payload = {
        'user': username,
        'pass': password
    }

    with session:
        # Pair the form token with the cookie issued to this exact session.
        page = portal_request("login page", session.get, urljoin(login_url, "/"), expect_json=False)
        form = LoginForm()
        form.feed(page.text)
        if not form.token:
            raise CheckerError("Portal login page: missing verification token")
        payload["__RequestVerificationToken"] = form.token
        data = portal_request("login", session.post, login_url, data=payload)
        if not isinstance(data, dict) or not isinstance(data.get("url"), str) or not data["url"]:
            raise CheckerError("Portal login: missing session URL")
        portal_request("session", session.get, data["url"], expect_json=False)
        api_data = portal_request("announcements", session.get, api_url)
        if not isinstance(api_data, list):
            raise CheckerError("Portal announcements: expected a list")
        new_notifications = []

        for item in api_data:
            if not isinstance(item, dict) or item.get('id') is None:
                raise CheckerError('Portal announcements: invalid ID')
            item_id = str(item['id'])

            new_notifications.append({
                'id': item_id,
                'title': item['tieuDe'],
                'summary': item['tomTatNoiDung'],
                'link': item['link'],
                'date': item['ngayDang']
            })

        if new_notifications:
            print(f"Fetched '{len(new_notifications)}' current notifications!")
            return new_notifications
        else:
            print(f"Found 0 new notifications!")
            return None


def portal_request(stage, request, url, expect_json=True, **kwargs):
    import time
    for attempt in range(3):
        try:
            response = request(url, timeout=20, **kwargs)
            response.raise_for_status()
        except requests.HTTPError as error:
            code = error.response.status_code
            reason = f"HTTP {code}"
            if code not in (502, 503, 504) or stage != "announcements":
                break
        except (requests.Timeout, requests.ConnectionError) as error:
            reason = type(error).__name__
            if stage != "announcements":
                break
        except requests.RequestException as error:
            reason = type(error).__name__
            break
        else:
            if not expect_json:
                return response
            try:
                return response.json()
            except ValueError:
                reason = "invalid JSON"
                break
        if attempt < 2:
            time.sleep(2 ** attempt)
    raise CheckerError(f"Portal {stage}: {reason}") from None


if __name__ == "__main__":
    from delivery import run
    raise SystemExit(run(check_for_update))
