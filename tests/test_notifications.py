from datetime import datetime,timedelta,timezone
from unittest.mock import Mock
import json
import smtplib
from cycloneai import notifications as n

PROVIDER='India Meteorological Department / RSMC New Delhi'
def feed(now,minutes=0):
    return {'status':'AVAILABLE','provider':PROVIDER,'source_url':'https://rsmcnewdelhi.imd.gov.in/bulletin.pdf',
      'storms':[{'id':'S1','system_id':'S1','status':'CURRENT','name':'Storm',
      'observation_time':(now-timedelta(minutes=minutes)).isoformat(),'latitude':16,'longitude':70}]}

def enable(monkeypatch):
    for k,v in {'OCEAN_EYE_EMAIL_ALERTS':'1','OCEAN_EYE_SMTP_HOST':'smtp.test',
      'OCEAN_EYE_SMTP_FROM':'sender@example.test','OCEAN_EYE_ALERT_RECIPIENTS':'recipient@example.test',
      'OCEAN_EYE_SMTP_USER':'sender','OCEAN_EYE_SMTP_PASSWORD':'test-secret'}.items(): monkeypatch.setenv(k,v)

def test_baseline_deduplication_and_restart(tmp_path,monkeypatch):
    enable(monkeypatch);db=tmp_path/'alerts.db';now=datetime.now(timezone.utc)
    assert n.enqueue_official_updates(db,feed(now,60),now)==0
    assert n.enqueue_official_updates(db,feed(now),now)==1
    assert n.enqueue_official_updates(db,feed(now),now)==0
    send=Mock();assert n.deliver_pending(db,send,now.timestamp())['sent']==1
    assert n.deliver_pending(db,send,now.timestamp())['sent']==0
    assert send.call_count==1
    status=n.status(db);assert status['deliveries']['SENT']==1
    assert 'test-secret' not in json.dumps(status)
    assert 'recipient@example' not in json.dumps(status)

def test_stale_candidate_future_and_provider_errors_do_not_notify(tmp_path):
    db=tmp_path/'alerts.db';now=datetime.now(timezone.utc)
    n.enqueue_official_updates(db,feed(now,60),now)
    for f in (feed(now,400),feed(now,-20),{**feed(now),'status':'STALE'},
              {**feed(now),'storms':[{**feed(now)['storms'][0],'status':'CANDIDATE'}]}):
        assert n.enqueue_official_updates(db,f,now)==0

def test_disabled_delivery_and_expired_queue(tmp_path,monkeypatch):
    db=tmp_path/'alerts.db';now=datetime.now(timezone.utc)
    n.enqueue_official_updates(db,feed(now,60),now);n.enqueue_official_updates(db,feed(now),now)
    monkeypatch.setenv('OCEAN_EYE_EMAIL_ALERTS','0');send=Mock()
    assert n.deliver_pending(db,send)['sent']==0;send.assert_not_called()
    enable(monkeypatch);n.deliver_pending(db,send,now.timestamp()+7*3600)
    assert n.status(db)['deliveries']['EXPIRED']==1;send.assert_not_called()

def test_authentication_retry_and_unknown_delivery_are_visible(tmp_path,monkeypatch):
    enable(monkeypatch);db=tmp_path/'alerts.db';now=datetime.now(timezone.utc)
    n.enqueue_official_updates(db,feed(now,60),now);n.enqueue_official_updates(db,feed(now),now)
    n.deliver_pending(db,Mock(side_effect=smtplib.SMTPAuthenticationError(535,b'bad credentials')),now.timestamp())
    assert n.status(db)['deliveries']['RETRY']==1
    n.deliver_pending(db,Mock(side_effect=TimeoutError('ambiguous acceptance')),now.timestamp()+61)
    assert n.status(db)['deliveries']['DELIVERY_UNKNOWN']==1
