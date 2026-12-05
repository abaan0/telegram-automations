"""Configuration is supplied through environment variables, never committed credentials."""
import json
import os
import re
from pathlib import Path


def flag(name, default=False):
    value = os.getenv(name)
    if value is None or not value.strip():
        return default
    if value.lower().strip() in ('1', 'true', 'yes', 'on'):
        return True
    if value.lower().strip() in ('0', 'false', 'no', 'off'):
        return False
    raise ValueError(f'Invalid boolean: {name}')


def number(name, default, low, high):
    raw = os.getenv(name, '').strip()
    value = float(raw) if raw else default
    if not low <= value <= high:
        raise ValueError(f'{name} must be between {low} and {high}')
    return value


def csv(name, default=''):
    return list(dict.fromkeys(v.strip() for v in os.getenv(name, default).split(',') if v.strip()))


def objects(name):
    raw = os.getenv(name, '').strip()
    if not raw:
        return []
    value = json.loads(raw)
    if not isinstance(value, list) or len(value) > 20 or not all(isinstance(x, dict) for x in value):
        raise ValueError(f'{name} must be a JSON list of up to 20 objects')
    return value


def recipients(feature):
    specific = {'epic': 'EPIC_GAMES_CHAT_IDS', 'steam': 'STEAM_GAMES_CHAT_IDS', 'btc': 'TELEGRAM_CHAT_ID'}
    ids = csv(specific[feature]) if feature in specific else []
    ids = ids or csv('TELEGRAM_CHAT_ID')
    if len(ids) > 20 or any(not re.fullmatch(r'-?\d+|@[A-Za-z0-9_]{5,}', x) for x in ids):
        raise ValueError('Invalid Telegram destination configuration')
    return ids


def state_path():
    return Path(os.getenv('STATE_FILE', '.local-state/state.json'))
