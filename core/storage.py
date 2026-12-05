"""Atomic local checkpoint. The workflow persists it on a dedicated Git branch."""
import hashlib
import hmac
import json
import os
import tempfile
from pathlib import Path


class State:
    def __init__(self, path, legacy_dir=Path('state'), readonly=False):
        self.path = Path(path)
        self.readonly = readonly
        if self.path.exists():
            self.data = json.loads(self.path.read_text(encoding='utf-8'))
            if self.data.get('version') != 2 or not isinstance(self.data.get('monitors'), dict) or not isinstance(self.data.get('delivered'), dict):
                raise ValueError('State schema invalid; refusing to reset alert history')
        else:
            self.data = {'version': 2, 'monitors': {}, 'delivered': {}, 'health': {}}
            self._migrate(Path(legacy_dir))
        self.data.setdefault('health', {})

    def _migrate(self, directory):
        def load(name):
            path = directory / name
            return json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
        btc = load('btc_alert_state.json').get('last_alert_at', 0)
        if btc:
            self.data['monitors']['btc'] = {'last_sent': {'up': btc, 'down': btc}}
        epic = load('epic_alert_state.json').get('titles', [])
        if epic:
            self.data['monitors']['epic'] = {'legacy_titles': epic}
        # Legacy Steam state cannot distinguish no games from no baseline.
        steam = load('steam_alert_state.json')
        if steam.get('app_ids'):
            self.data['monitors']['steam'] = {'active': steam['app_ids'], 'initialized': True}

    def save(self):
        if self.readonly:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, temp = tempfile.mkstemp(prefix='.state-', dir=self.path.parent)
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as f:
                json.dump(self.data, f, sort_keys=True, separators=(',', ':'), allow_nan=False)
                f.write('\n')
                f.flush()
                os.fsync(f.fileno())
            os.replace(temp, self.path)
        finally:
            if os.path.exists(temp):
                os.unlink(temp)

    def prune(self, now):
        self.data['delivered'] = {k: v for k, v in self.data['delivered'].items() if now-v < 120*86400}


def private_key(secret, value):
    return hmac.new(secret.encode(), value.encode(), hashlib.sha256).hexdigest()
