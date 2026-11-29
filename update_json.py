import json
import os
import re
import time
from datetime import datetime, timedelta, timezone

from bs4 import BeautifulSoup
import requests

from scraper_common import (
    STATUS_TABLE_URL,
    build_card_record,
    getDict,
    get_implementation_dates,
    make_type_dict,
    outDict,
    scrape_card,
)


def get_chara_dict(rank, url, masters, implementation_dates=None, namedict=None, cosdict=None):
    if namedict is None:
        namedict = getDict('namedict.txt')
    if cosdict is None:
        cosdict = getDict('cosdict.txt')

    scraped_card = scrape_card(rank, url, masters)
    outdict = build_card_record(None, scraped_card, namedict, cosdict, implementation_dates)
    outdict.pop('id', None)

    outDict('cosdict.txt', cosdict)
    outDict('namedict.txt', namedict)
    return outdict


HISTORY_URL = 'https://twst.wikiru.jp/?RecentChanges'
JST = timezone(timedelta(hours=9))
HISTORY_DATE = re.compile(
    r'\s*(\d{4}-\d{2}-\d{2})\s*[（(]\s*[月火水木金土日]\s*[）)]\s*(\d{2}:\d{2}:\d{2})'
)
HISTORY_TITLE = re.compile(r'^(?:RecentChanges|最終更新|最近の更新)(?:\s|$|[:：-])', re.I)


def dated_history_items(items, *, date_first=False):
    for item in items:
        # Do not read a nested list as if its date belonged to the parent.
        text = ''.join(t for t in item.strings if t.find_parent('li') is item)
        match = HISTORY_DATE.match(text) if date_first else HISTORY_DATE.search(text)
        if match:
            try:
                date = datetime.fromisoformat('T'.join(match.groups())).replace(tzinfo=JST)
            except ValueError:
                continue
            yield item, date


def parse_history(html, now=None):
    soup = BeautifulSoup(html, 'html.parser')
    body = soup.select_one('#body')
    title = soup.title.get_text(' ', strip=True) if soup.title else ''
    heading = soup.select_one('h1')
    is_history_page = any(HISTORY_TITLE.match(label) for label in (
        title, heading.get_text(' ', strip=True) if heading else '',
    ))
    primary = body.select('ul.list1.list-indent1 > li') if body else []
    dated = list(dated_history_items(primary))
    mode = 'primary'
    if not dated and is_history_page and body:
        dated = list(dated_history_items(body.select('ul > li, ol > li'), date_first=True))
        mode = 'history-title-fallback'
    now = now or datetime.now(JST)
    cutoff = now - timedelta(days=2)
    results = []
    seen = set()
    for item, when in dated:
        if when < cutoff:
            continue
        for link in item.select('a[href]'):
            label = link.get_text(strip=True)
            if link.find_parent('li') is not item:
                continue
            if label.startswith(('R/', 'SR/', 'SSR/')) and label.endswith('】'):
                if label not in seen:
                    results.append([label.split('/', 1)[0], 'https://twst.wikiru.jp/?' + label])
                    seen.add(label)
                break
    return results, dict(title=title[:160], body=bool(body), list_rows=len(primary),
                         dated_rows=len(dated), parser=mode)


def get_history():
    response = requests.get(HISTORY_URL, timeout=30)
    http = dict(status=response.status_code, url=response.url,
                content_type=response.headers.get('Content-Type'))
    if not response.ok:
        print('RecentChanges response: ' + json.dumps(http, ensure_ascii=False), flush=True)
        response.raise_for_status()

    results, details = parse_history(response.text)
    print('RecentChanges response: ' + json.dumps({**http, **details}, ensure_ascii=False), flush=True)
    if not details['dated_rows']:
        raise ValueError('RecentChanges contains no recognizable dated entries; catalog unchanged')
    return results


def update_or_add_entry(data, new_entry):
    max_id = -1
    existing_entry = None

    for entry in data:
        try:
            max_id = max(max_id, int(entry.get('id', -1)))
        except (ValueError, TypeError):
            pass
        if entry.get('name') == new_entry.get('name'):
            existing_entry = entry

    if existing_entry is not None:
        preserved_id = existing_entry.get('id')
        existing_entry.update(new_entry)
        if preserved_id is not None:
            existing_entry['id'] = preserved_id
        print(f"Updated entry with name '{new_entry['name']}'.")
    else:
        new_entry['id'] = str(max_id + 1)
        data.append(new_entry)
        print(f"Added new entry with id '{new_entry['id']}' and name '{new_entry['name']}'.")
    return data


def sync_characters_info_from_namedict(info_path='characters_info.json', namedict_path='namedict.txt'):
    """
    namedict.txt から characters_info.json に不足キャラクターを追加する。
    既存キャラクターは更新せず、新規のみ追加する。
    追加時は dorm="スペシャル"、theme_1="", theme_2="" を設定。
    """
    try:
        namedict = getDict(namedict_path)
    except Exception as e:
        print(f"Failed to read {namedict_path}: {e}")
        return

    info = []
    if os.path.exists(info_path):
        try:
            with open(info_path, 'r', encoding='UTF-8') as f:
                info = json.load(f)
                if not isinstance(info, list):
                    print(f"Unexpected format in {info_path}; expected a list. Skipping update.")
                    return
        except Exception as e:
            print(f"Failed to load {info_path}: {e}")
            return

    existing_ja = {entry.get('name_ja') for entry in info if isinstance(entry, dict)}

    added = 0
    for ja_name, en_name in namedict.items():
        if not ja_name:
            continue
        if ja_name in existing_ja:
            continue
        new_entry = {
            'name_ja': ja_name,
            'name_en': en_name,
            'dorm': 'スペシャル',
            'theme_1': '',
            'theme_2': ''
        }
        info.append(new_entry)
        added += 1

    if added > 0:
        try:
            with open(info_path, 'w', encoding='UTF-8') as f:
                json.dump(info, f, ensure_ascii=False, indent=4)
            print(f"Added {added} character(s) to {info_path} from {namedict_path}.")
        except Exception as e:
            print(f"Failed to write {info_path}: {e}")
    else:
        print("No missing characters to add to characters_info.json.")


if __name__ == '__main__':
    histories = get_history()
    print(f'Found {len(histories)} recently updated card page(s).')
    if len(histories) != 0:
        masters = make_type_dict(STATUS_TABLE_URL)
        implementation_dates = get_implementation_dates()
        namedict = getDict('namedict.txt')
        cosdict = getDict('cosdict.txt')

        with open("chara.json", 'r', encoding='utf-8') as file:
            data = json.load(file)
        for history in histories:
            rank, url = history[0], history[1]
            chara_dict = get_chara_dict(rank, url, masters, implementation_dates, namedict, cosdict)
            time.sleep(1)
            data = update_or_add_entry(data, chara_dict)

        with open("chara.json", 'w', encoding='utf-8') as file:
            json.dump(data, file, ensure_ascii=False, indent=4)

    sync_characters_info_from_namedict()
