"""Independent delivery ledgers; only IDs/hashes are persisted, never message bodies."""
from datetime import datetime, timedelta
from personality import VN, notice, reminders, topic, latest
import hashlib
import json
import os
from pathlib import Path

import requests
from dotenv import load_dotenv

STATE = Path('seen_notifications.json')


class CheckerError(RuntimeError):
    """Only use fixed diagnostic labels, never raw responses or URLs."""


def load_state():
    # Refuse to silently reset damaged state, which would resend historical news.
    data = json.loads(STATE.read_text()) if STATE.exists() else {'seen_ids': []}
    if not isinstance(data, dict) or not isinstance(data.get('seen_ids', []), list):
        raise ValueError('Invalid state')
    deliveries = data.setdefault('deliveries', {})
    for name in ('telegram', 'zalo'):
        ledger = deliveries.setdefault(name, {
            'sent_ids': list(data.get('seen_ids', [])), 'partial': {},
        })
        if not isinstance(ledger.get('sent_ids'), list) or not isinstance(ledger.get('partial'), dict):
            raise ValueError('Invalid delivery ledger')
    data['version'] = 2
    return data


def save_state(data):
    temporary = STATE.with_suffix('.json.tmp')
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')
    temporary.replace(STATE)


def split_text(text, limit):
    parts, current, size = [], [], 0
    for char in text:
        width = 2 if ord(char) > 0xFFFF else 1
        if size + width > limit:
            parts.append(''.join(current))
            current, size = [], 0
        current.append(char)
        size += width
    if current:
        parts.append(''.join(current))
    return parts


def send(name, config, text):
    token, chat_id = config
    host = 'https://api.telegram.org' if name == 'telegram' else 'https://bot-api.zaloplatforms.com'
    try:
        response = requests.post(f'{host}/bot{token}/sendMessage',
                                 json={'chat_id': chat_id, 'text': text}, timeout=20)
        response.raise_for_status()
        body = response.json()
        if body.get('ok') is not True:
            code = body.get('error_code')
            print(f"::error::{name} rejected message, code {code if type(code) is int else 'unknown'}")
            return False
        return True
    except (requests.RequestException, ValueError, AttributeError) as error:
        code = getattr(getattr(error, "response", None), "status_code", None)
        print(f"::error::{name}: {type(error).__name__}, HTTP {code}")
        # Never print request exceptions: their URLs can contain bot tokens.
        return False


def effect(config, method, **fields):
    token, chat = config
    try:
        requests.post(f'https://bot-api.zaloplatforms.com/bot{token}/{method}',
                      json={'chat_id': chat, **fields}, timeout=4)
    except requests.RequestException:
        pass  # Optional effects must never cause a retry of a delivered message.


def preview(fetch, sender=send):
    items = fetch() or []
    config = (os.getenv('ZALO_BOT_TOKEN', '').strip(), os.getenv('ZALO_CHAT_ID', '').strip())
    if not items or not all(config):
        raise CheckerError("Missing Zalo settings or no announcements")
    item = latest(items)
    today = datetime.now(VN).date()
    text = '[TEST] ' + notice(item, today)
    if len(split_text(text, 2000)) > 1:
        text = '[TEST] ' + notice(dict(item, summary='… Xem nội dung tại liên kết gốc.'), today)
    if len(split_text(text, 2000)) > 1 or not sender('zalo', config, text):
        raise CheckerError("Preview failed")
    print(f"Zalo accepted one preview, ID {int(item['id'])}")


def deliver(items, state, channels, sender=send, persist=save_state, today=None):
    today = today or datetime.now(VN).date()
    failures = []
    for name, config in channels.items():
        ledger = state['deliveries'][name]
        sent = set(str(key) for key in ledger['sent_ids'])
        count = 0
        due = dict(reminders(items, ledger, today)) if name == 'zalo' else {}
        tomorrow = (today + timedelta(days=1)).isoformat()
        def reminder_id(key):
            return f'remind:{key}:{tomorrow}'

        for item in items:
            key = str(item['id'])
            if key in sent:
                continue
            text = (f"🔔 Thông báo Portal TDTU\n\n📌 {item['title']}\n"
                    f"📅 {item['date']}\n\n{item['summary']}\n\n🔗 {item['link']}")
            if name == 'zalo' and key not in ledger['partial']:
                text = notice(item, today)
                if sender is send:
                    effect(config, 'sendChatAction', action='typing')
            elif name == 'zalo' and ledger['partial'][key].get('format_day'):
                text = notice(item, datetime.fromisoformat(ledger['partial'][key]['format_day']).date())
            parts = split_text(text, 2000 if name == 'zalo' else 4000)
            digest = hashlib.sha256(text.encode()).hexdigest()
            progress = ledger['partial'].get(key, {})
            start = progress.get('next', 0) if progress.get('digest') == digest else 0
            if type(start) is not int or not 0 <= start <= len(parts):
                raise ValueError('Invalid partial progress')
            format_day = progress.get('format_day', today.isoformat()) if name == 'zalo' and (not progress or 'format_day' in progress) else None
            failed = False
            for index in range(start, len(parts)):
                if not sender(name, config, parts[index]):
                    failed = True
                    break
                ledger['partial'][key] = {'digest': digest, 'next': index + 1}
                if format_day:
                    ledger['partial'][key]['format_day'] = format_day
                persist(state)
            if failed:
                failures.append(name)
                print(f'{name}: failed; pending messages will be retried next run')
                break  # Avoid repeatedly hitting a quota-limited API in this run.
            ledger['sent_ids'].append(key)
            ledger['partial'].pop(key, None)
            sent.add(key)
            if key in due:
                ledger['sent_ids'].append(reminder_id(key))
                sent.add(reminder_id(key))
            persist(state)
            count += 1
            if name == 'zalo' and sender is send and topic(item)[0] == '🎉 NGHỈ HỌC':
                effect(config, 'sendSticker', sticker='0e078a2fb66a5f34067b')
        if name == 'zalo':
            persist(state)
            for key, message in due.items():
                tag = reminder_id(key)
                if key not in sent or tag in sent or name in failures:
                    continue
                if not sender(name, config, message):
                    failures.append(name)
                    break
                ledger['sent_ids'].append(tag)
                persist(state)
                print('zalo: one reminder delivered')
        print(f'{name}: {count} announcements delivered')
    return failures


def run(fetch):
    load_dotenv()
    channels, missing = {}, []
    for name in ('telegram', 'zalo'):
        token = os.getenv(name.upper() + '_BOT_TOKEN', '').strip()
        chat = os.getenv(name.upper() + '_CHAT_ID', '').strip()
        if token and chat:
            channels[name] = (token, chat)
        elif token or chat or name == 'telegram':
            missing.append(name)
    if missing:
        print('::error::Incomplete channel settings: ' + ', '.join(missing))
    stage = 'configuration'
    try:
        if not channels:
            raise ValueError('No configured channels')
        if os.getenv('ZALO_PREVIEW') == 'true':
            preview(fetch)
            return 0
        stage = 'state load'
        state = load_state()
        stage = 'Portal fetch'
        items = fetch() or []
        stage = 'state save'
        save_state(state)
        stage = 'delivery'
        failures = deliver(items, state, channels)
        return int(bool(failures or missing))
    except CheckerError as error:
        print(f"::error::{error}")
        return 1
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, AttributeError) as error:
        print(f"::error::{stage}: {type(error).__name__}")
        return 1
