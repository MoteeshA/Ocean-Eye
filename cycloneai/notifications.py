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
    return {'enabled':enabled,'ready':enabled and not errors,'transport_ready':not errors,'missing':errors,'recipients':recipients,'sender':sender,'host':host,'port':port,'user':setting('OCEAN_EYE_SMTP_USER'),'password':setting('OCEAN_EYE_SMTP_PASSWORD')}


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
    message['Subject']=f"Ocean-Eye {'STALE last-known position' if payload.get('stale') else 'official update'}: {payload['name']}"
    message.set_content(f"{'STALE LAST-KNOWN POSITION · NOT A LIVE CYCLONE FIX' if payload.get('stale') else 'New official IMD/RSMC observation'}\n\n{payload['name']} · {payload.get('classification') or ''}\n"
      f"Observed: {payload['observation_time']}\nCenter: {payload['latitude']:.2f}, {payload['longitude']:.2f}\n"
      f"Maximum wind: {payload.get('wind_text') or 'Not reported'}\nPressure: {payload.get('pressure_hpa') if payload.get('pressure_hpa') is not None else 'Not reported'} hPa\n"
      f"Official bulletin: {payload['source_url']}\n\nThis is a reported official observation, not an Ocean-Eye forecast. Read the linked bulletin for official guidance.")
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


def send_clicked_official_alert(path,feed,system_id,send=send_smtp,now=None,resend=False):
    """Send a requested alert click only after revalidating the current official fix."""
    config=configuration()
    if not config['transport_ready']:
        return {'status':'CONFIGURATION_REQUIRED','sent':False,'missing':config['missing']}
    now=now or datetime.now(timezone.utc)
    if feed.get('status') not in {'AVAILABLE','STALE'} or feed.get('provider')!='India Meteorological Department / RSMC New Delhi':
        return {'status':'OFFICIAL_FEED_UNAVAILABLE','sent':False}
    storm=next((item for item in [*feed.get('storms',[]),*feed.get('last_known_storms',[])] if str(item.get('id') or item.get('system_id') or '')==str(system_id)),None)
    if storm is None or storm.get('status') not in {'CURRENT','STALE'} or storm.get('source_status','VALIDATED')!='VALIDATED':
        return {'status':'OFFICIAL_FIX_UNAVAILABLE','sent':False}
    try:
        observed=datetime.fromisoformat(str(storm['observation_time']).replace('Z','+00:00'))
        if observed.tzinfo is None or observed>now or (storm.get('status')=='CURRENT' and (now-observed).total_seconds()>6*3600):
            return {'status':'OFFICIAL_FIX_NOT_FRESH','sent':False}
        latitude,longitude=float(storm['latitude']),float(storm['longitude'])
        if not -90<=latitude<=90 or not -180<=longitude<=180:
            return {'status':'OFFICIAL_FIX_INVALID','sent':False}
    except (ValueError,TypeError,KeyError):
        return {'status':'OFFICIAL_FIX_INVALID','sent':False}
    source=storm.get('source_url') or feed.get('source_url')
    if not isinstance(source,str) or not source.startswith('https://'):
        return {'status':'OFFICIAL_SOURCE_UNAVAILABLE','sent':False}
    name=storm.get('name') or storm.get('classification') or 'Cyclone'
    wind=storm.get('max_wind') or {}
    wind_text=(f"{wind.get('minimum')}–{wind.get('maximum')} {wind.get('unit')}" if wind.get('minimum') is not None and wind.get('maximum') is not None else None)
    payload={'name':name,'classification':storm.get('classification'),'latitude':latitude,'longitude':longitude,
        'observation_time':storm['observation_time'],'source_url':source,'provider':feed['provider'],'stale':storm.get('status')=='STALE',
        'wind_text':wind_text,'pressure_hpa':storm.get('pressure_hpa')}
    delivery_id=hashlib.sha256((str(system_id)+str(storm['observation_time'])).encode()).hexdigest()
    with connect(path) as db:
        db.execute('BEGIN IMMEDIATE')
        row=db.execute('SELECT status FROM deliveries WHERE id=?',(delivery_id,)).fetchone()
        if row and row['status']=='SENT' and not resend:return {'status':'ALREADY_SENT','sent':True}
        if row and row['status']=='SENDING':return {'status':'SENDING','sent':False}
        db.execute('INSERT INTO deliveries(id,system_id,observed,payload,status,attempts,next_attempt,created_at) VALUES(?,?,?,?,?,1,0,?) '
            'ON CONFLICT(id) DO UPDATE SET payload=excluded.payload,status=excluded.status,attempts=deliveries.attempts+1,next_attempt=0,last_error=NULL',
            (delivery_id,str(system_id),str(storm['observation_time']),json.dumps(payload),'SENDING',now.timestamp()))
    try:
        send(payload,config)
    except smtplib.SMTPAuthenticationError:
        with connect(path) as db:db.execute("UPDATE deliveries SET status='FAILED',last_error='SMTPAuthenticationError' WHERE id=?",(delivery_id,))
        return {'status':'SENDER_AUTH_FAILED','sent':False}
    except smtplib.SMTPRecipientsRefused:
        with connect(path) as db:db.execute("UPDATE deliveries SET status='FAILED',last_error='SMTPRecipientsRefused' WHERE id=?",(delivery_id,))
        return {'status':'RECIPIENT_REJECTED','sent':False}
    except Exception as exc:
        with connect(path) as db:db.execute("UPDATE deliveries SET status='DELIVERY_UNKNOWN',last_error=? WHERE id=?",(type(exc).__name__,delivery_id))
        return {'status':'DELIVERY_UNKNOWN','sent':False}
    with connect(path) as db:db.execute("UPDATE deliveries SET status='SENT',sent_at=?,last_error=NULL WHERE id=?",(now.timestamp(),delivery_id))
    return {'status':'SENT','sent':True,'stale':payload['stale']}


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
        'enabled':config['enabled'],'click_to_send_ready':config['transport_ready'],'recipient_count':len(config['recipients']), 'configuration_needed':config['missing'],
        'deliveries':counts,'last_sent_at':datetime.fromtimestamp(last,timezone.utc).isoformat() if last else None,
        'scope':'Automatic email is off. Explicit user clicks send validated IMD/RSMC fixes; stale positions are labeled. Server must remain running.'}
