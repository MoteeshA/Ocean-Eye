"""Durable, opt-in delivery of fresh official-fix updates from the server collector."""
from __future__ import annotations
from datetime import datetime, timezone
from contextlib import contextmanager
from email.message import EmailMessage
from email.utils import parseaddr
import hashlib
import json
import os
from pathlib import Path
import smtplib
import sqlite3
import ssl
import time


def configuration():
    # Process configuration takes precedence over the ignored owner-only file.
    local = {}
    env_path = Path(__file__).resolve().parents[1] / '.env'
    if env_path.is_file():
        for line in env_path.read_text().splitlines():
            key, separator, value = line.partition('=')
            if separator and key.strip().startswith('OCEAN_EYE_'):
                local[key.strip()] = value.strip().strip('"').strip("'")
    def setting(key, default=''):
        return os.environ.get(key, local.get(key, default))
    recipients=[x.strip() for x in setting('OCEAN_EYE_ALERT_RECIPIENTS','').split(',') if x.strip()]
    sender=setting('OCEAN_EYE_SMTP_FROM','').strip()
    host=setting('OCEAN_EYE_SMTP_HOST','').strip()
    def valid(address):
        return '\n' not in address and '\r' not in address and parseaddr(address)[1]==address and '@' in address
    enabled=setting('OCEAN_EYE_EMAIL_ALERTS','0').lower() in ('1','true','yes')
    errors=[]
    if not recipients or not all(valid(x) for x in recipients): errors.append('Configure valid recipient addresses')
    if not valid(sender): errors.append('Configure a sender address')
    if not host: errors.append('Configure an SMTP host')
    if not setting('OCEAN_EYE_SMTP_USER') or not setting('OCEAN_EYE_SMTP_PASSWORD'): errors.append('Configure SMTP credentials (Gmail requires an app password)')
    try: port=int(setting('OCEAN_EYE_SMTP_PORT','465'))
    except ValueError: port=0
    if not 1<=port<=65535: errors.append('Configure a valid SMTP port')
    return {'enabled':enabled,'ready':enabled and not errors,'missing':errors,'recipients':recipients,'sender':sender,'host':host,'port':port,'user':setting('OCEAN_EYE_SMTP_USER'),'password':setting('OCEAN_EYE_SMTP_PASSWORD')}


@contextmanager
def connect(path):
    Path(path).parent.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(path,timeout=15);db.row_factory=sqlite3.Row
    db.execute('PRAGMA journal_mode=WAL')
    db.executescript('''CREATE TABLE IF NOT EXISTS alert_state(key TEXT PRIMARY KEY,value TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS deliveries(id TEXT PRIMARY KEY,system_id TEXT NOT NULL,observed TEXT NOT NULL,
      payload TEXT NOT NULL,status TEXT NOT NULL,attempts INTEGER NOT NULL DEFAULT 0,next_attempt REAL NOT NULL DEFAULT 0,
      last_error TEXT,sent_at REAL,created_at REAL NOT NULL);''')
    try:
        with db:
            yield db
    finally:
        db.close()


def enqueue_official_updates(path,feed,now=None):
    """First successful poll establishes a baseline; never email stale/candidate fixes."""
    now=now or datetime.now(timezone.utc)
    if feed.get('status')!='AVAILABLE': return 0
    records=[]
    for storm in feed.get('storms',[]):
        if storm.get('status')!='CURRENT' or storm.get('provider',feed.get('provider'))!='India Meteorological Department / RSMC New Delhi': continue
        try:
            observed=datetime.fromisoformat(storm['observation_time'].replace('Z','+00:00'))
            if observed.tzinfo is None or not 0<=(now-observed).total_seconds()<=6*3600: continue
            lat,lon=float(storm['latitude']),float(storm['longitude'])
            if not -90<=lat<=90 or not -180<=lon<=180: continue
        except (ValueError,TypeError,KeyError): continue
        sid=str(storm.get('system_id') or storm.get('id') or '')
        source=storm.get('source_url') or feed.get('source_url')
        if not sid or not str(source).startswith('https://'): continue
        payload={'name':storm.get('name') or storm.get('classification') or 'Cyclone',
            'classification':storm.get('classification'),'latitude':lat,'longitude':lon,'observation_time':storm['observation_time'],
            'source_url':source,'provider':feed.get('provider')}
        records.append((sid,observed.astimezone(timezone.utc).isoformat(),payload))
    count=0
    with connect(path) as db:
        db.execute('BEGIN IMMEDIATE')
        started=db.execute("SELECT value FROM alert_state WHERE key='initialized'").fetchone()
        for sid,stamp,payload in records:
            previous=db.execute('SELECT value FROM alert_state WHERE key=?',('system:'+sid,)).fetchone()
            if previous and stamp<=previous['value']: continue
            db.execute('INSERT OR REPLACE INTO alert_state VALUES(?,?)',('system:'+sid,stamp))
            if started:
                key=hashlib.sha256((sid+stamp).encode()).hexdigest()
                db.execute('INSERT OR IGNORE INTO deliveries(id,system_id,observed,payload,status,created_at) VALUES(?,?,?,?,?,?)',
                    (key,sid,stamp,json.dumps(payload),'PENDING',now.timestamp()));count+=1
        db.execute("INSERT OR REPLACE INTO alert_state VALUES('initialized','1')")
    return count


def send_smtp(payload,config):
    message=EmailMessage()
    message['From']=config['sender'];message['To']=', '.join(config['recipients'])
    message['Subject']=f"Ocean-Eye official update: {payload['name']}"
    message.set_content(f"New official IMD/RSMC observation\n\n{payload['name']} · {payload.get('classification') or ''}\n"
      f"Observed: {payload['observation_time']}\nCenter: {payload['latitude']:.2f}, {payload['longitude']:.2f}\n"
      f"Official bulletin: {payload['source_url']}\n\nThis reports an official observation update. Read the linked bulletin for official guidance.")
    if payload.get('delivery_test') is True:
        message.replace_header('Subject', 'Ocean-Eye email delivery test')
        message.set_content('Ocean-Eye email delivery is configured successfully.\n\nThis is a configuration test, not a cyclone alert. Future emails report fresh official IMD/RSMC observation updates while the local server is running.\n')
    context=ssl.create_default_context()
    if config['port']==465:
        client=smtplib.SMTP_SSL(config['host'],config['port'],timeout=20,context=context)
    else:
        client=smtplib.SMTP(config['host'],config['port'],timeout=20)
        client.ehlo();client.starttls(context=context);client.ehlo()
    with client:
        client.login(config['user'],config['password'])
        refused=client.send_message(message)
        if refused: raise RuntimeError('One or more configured recipients were refused')


def deliver_pending(path,send=send_smtp,now=None):
    config=configuration();now=time.time() if now is None else now
    if not config['ready']: return {'status':'DISABLED' if not config['enabled'] else 'CONFIGURATION_REQUIRED','sent':0}
    sent=0
    # Keep old announcements from being delivered when a sender is configured days later.
    with connect(path) as db:
        db.execute("UPDATE deliveries SET status='EXPIRED' WHERE status IN ('PENDING','RETRY') AND created_at<?",(now-6*3600,))
        # A process crash after SMTP acceptance cannot safely be retried automatically.
        db.execute("UPDATE deliveries SET status='DELIVERY_UNKNOWN',last_error='Worker interrupted; inspect sender before retrying' WHERE status='SENDING' AND next_attempt<?",(now,))
    for _ in range(20):
        with connect(path) as db:
            db.execute('BEGIN IMMEDIATE')
            row=db.execute("SELECT * FROM deliveries WHERE status IN ('PENDING','RETRY') AND next_attempt<=? AND attempts<5 ORDER BY created_at LIMIT 1",(now,)).fetchone()
            if row is None: break
            db.execute("UPDATE deliveries SET status='SENDING',attempts=attempts+1,next_attempt=? WHERE id=?",(now+120,row['id']))
        try: send(json.loads(row['payload']),config)
        except (smtplib.SMTPAuthenticationError,smtplib.SMTPRecipientsRefused,smtplib.SMTPConnectError) as exc:
            with connect(path) as db: db.execute("UPDATE deliveries SET status=?,last_error=?,next_attempt=? WHERE id=?",('FAILED' if row['attempts']>=4 else 'RETRY',type(exc).__name__,now+min(3600,60*2**row['attempts']),row['id']))
        except Exception as exc:
            # Do not risk duplicate alerts when SMTP acceptance is ambiguous.
            with connect(path) as db: db.execute("UPDATE deliveries SET status='DELIVERY_UNKNOWN',last_error=? WHERE id=?",(type(exc).__name__,row['id']))
        else:
            with connect(path) as db: db.execute("UPDATE deliveries SET status='SENT',sent_at=?,last_error=NULL WHERE id=?",(now,row['id']))
            sent+=1
    return {'status':'READY','sent':sent}


def status(path):
    config=configuration()
    with connect(path) as db:
        counts={r['status']:r['n'] for r in db.execute('SELECT status,count(*) n FROM deliveries GROUP BY status')}
        last=db.execute('SELECT max(sent_at) FROM deliveries').fetchone()[0]
    return {'status':'READY' if config['ready'] else 'CONFIGURATION_REQUIRED' if config['enabled'] else 'DISABLED',
        'enabled':config['enabled'],'recipient_count':len(config['recipients']), 'configuration_needed':config['missing'],
        'deliveries':counts,'last_sent_at':datetime.fromtimestamp(last,timezone.utc).isoformat() if last else None,
        'scope':'Fresh official IMD/RSMC observation updates only. Server must remain running.'}
