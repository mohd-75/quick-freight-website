"""Private SMS consent state. This module never sends messages."""
import hashlib
import re
import secrets
import sqlite3
import time
from pathlib import Path

BRAND = 'Quick Freight Logistics LLC'
TERMS = 'https://quickfreight.site/sms-terms/'
PRIVACY = 'https://quickfreight.site/privacy-policy/'
SUPPORT = 'team@quickfreight.site'
STOP_WORDS = {'STOP', 'STOPALL', 'UNSUBSCRIBE', 'CANCEL', 'END', 'QUIT', 'REVOKE', 'OPTOUT'}


class ConsentStore:
    def __init__(self, filename, version='2026-12-06-v1', clock=time.time):
        self.filename, self.version, self.clock = str(filename), version, clock
        Path(filename).parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS subscribers (
                    phone TEXT PRIMARY KEY, status TEXT NOT NULL,
                    challenge_hash TEXT, expires_at INTEGER, challenge_sid TEXT,
                    policy_version TEXT, updated_at INTEGER NOT NULL,
                    confirmed_at INTEGER, carrier_restart_required INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS events (
                    sid TEXT PRIMARY KEY, phone TEXT NOT NULL, received_at INTEGER NOT NULL,
                    keyword TEXT NOT NULL, provider_type TEXT NOT NULL,
                    resulting_status TEXT NOT NULL, policy_version TEXT NOT NULL,
                    challenge_sid TEXT, disclosure TEXT
                );
            ''')
        Path(filename).chmod(0o600)

    def connect(self):
        db = sqlite3.connect(self.filename, timeout=5)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        return db

    def status(self, phone):
        with self.connect() as db:
            row = db.execute('SELECT * FROM subscribers WHERE phone=?', (phone,)).fetchone()
            return dict(row) if row else None

    def handle(self, sid, phone, body, provider_type='', enabled=False):
        """Atomic, at-most-once handling; duplicate SIDs never replay an SMS reply."""
        now = int(self.clock())
        keyword = ' '.join(body.strip().upper().split())
        provider_type = provider_type.upper()
        category = keyword if keyword in STOP_WORDS | {'START', 'UNSTOP', 'SUBSCRIBE', 'HELP', 'INFO'} else ('YES' if re.fullmatch(r'YES \d{6}', keyword) else 'OTHER')
        reply = None
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute('SELECT 1 FROM events WHERE sid=?', (sid,)).fetchone():
                return None
            old = db.execute('SELECT * FROM subscribers WHERE phone=?', (phone,)).fetchone()
            state = dict(old) if old else dict(phone=phone, status='unconfirmed', challenge_hash=None,
                expires_at=None, challenge_sid=None, policy_version=self.version,
                updated_at=now, confirmed_at=None, carrier_restart_required=0)
            disclosure = None
            # Process revocations even while the live-response switch is off.
            if keyword in STOP_WORDS or provider_type == 'STOP':
                state.update(status='stopped', challenge_hash=None, expires_at=None,
                    challenge_sid=None, confirmed_at=None, carrier_restart_required=1)
                # Toll-free STOP confirmation is carrier-managed; avoid a duplicate.
            elif not enabled:
                pass
            elif keyword in {'START', 'UNSTOP'} or provider_type == 'START':
                # Removing a carrier block does not grant shipment-program consent.
                state.update(status='unconfirmed', challenge_hash=None, expires_at=None,
                    challenge_sid=None, confirmed_at=None, carrier_restart_required=0)
            elif keyword in {'HELP', 'INFO'} or provider_type == 'HELP':
                if not provider_type and not state['carrier_restart_required']:
                    reply = f'{BRAND}: Shipment text support: {SUPPORT} or +1 844-611-2002. Msg frequency varies. Msg & data rates may apply. STOP to unsubscribe.'
            elif state['carrier_restart_required']:
                # Only START/UNSTOP can undo toll-free carrier blocking. Stay silent.
                pass
            elif keyword == 'SUBSCRIBE':
                if state['status'] == 'confirmed':
                    reply = f'{BRAND}: You are already subscribed to shipment updates. Reply STOP to unsubscribe or HELP for assistance.'
                else:
                    code = f'{secrets.randbelow(1000000):06d}'
                    disclosure = (f'{BRAND}: Reply YES {code} within 24 hours to confirm shipment text updates. '
                        f'Message frequency varies. Msg & data rates may apply. Consent is not a condition of purchase. '
                        f'STOP to cancel, HELP for help. Terms: {TERMS} Privacy: {PRIVACY}')
                    reply = disclosure
                    state.update(status='pending', challenge_hash=hashlib.sha256(code.encode()).hexdigest(),
                        expires_at=now+86400, challenge_sid=sid, confirmed_at=None)
            elif category == 'YES':
                code_hash = hashlib.sha256(keyword.split()[1].encode()).hexdigest()
                if (state['status'] == 'pending' and state['expires_at'] is not None
                        and now < state['expires_at'] and state['policy_version'] == self.version
                        and secrets.compare_digest(code_hash, state['challenge_hash'] or '')):
                    state.update(status='confirmed', challenge_hash=None, expires_at=None, confirmed_at=now)
                    reply = (f'{BRAND}: You are subscribed to shipment updates. Message frequency varies. '
                        'Msg & data rates may apply. Reply STOP to unsubscribe or HELP for assistance.')
            # No automatic replies to unrelated shipment messages or bare/stale YES.
            if not enabled and category not in STOP_WORDS and provider_type != 'STOP':
                resulting = state['status']
            else:
                state['updated_at'] = now
                if keyword == 'SUBSCRIBE':
                    state['policy_version'] = self.version
                db.execute('''INSERT OR REPLACE INTO subscribers
                    (phone,status,challenge_hash,expires_at,challenge_sid,policy_version,updated_at,confirmed_at,carrier_restart_required)
                    VALUES (:phone,:status,:challenge_hash,:expires_at,:challenge_sid,:policy_version,:updated_at,:confirmed_at,:carrier_restart_required)''', state)
                resulting = state['status']
            db.execute('INSERT INTO events VALUES (?,?,?,?,?,?,?,?,?)',
                (sid,phone,now,category,provider_type,resulting,self.version,state['challenge_sid'],disclosure))
            # Advanced Opt-Out has already replied when OptOutType is present.
            return None if provider_type else reply

