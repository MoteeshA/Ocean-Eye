from datetime import datetime, timezone
from cycloneai import notifications


def test_explicit_resend_keeps_default_duplicate_protection(tmp_path, monkeypatch):
    monkeypatch.setattr(notifications, 'configuration', lambda: {'transport_ready': True})
    sent = []
    feed = {'status': 'STALE', 'provider': 'India Meteorological Department / RSMC New Delhi',
            'last_known_storms': [{'id': 'demo', 'status': 'STALE', 'observation_time': '2026-09-29T18:00:00Z',
                                   'latitude': 21.4, 'longitude': 94, 'source_url': 'https://example.org/bulletin'}]}
    def deliver(payload, config):
        sent.append(payload)
    def click(**kwargs):
        return notifications.send_clicked_official_alert(tmp_path / 'mail.sqlite3', feed, 'demo',
            send=deliver, now=datetime(2026, 10, 3, tzinfo=timezone.utc), **kwargs)
    assert click()['status'] == 'SENT'
    assert click()['status'] == 'ALREADY_SENT'
    assert len(sent) == 1
    assert click(resend=True)['status'] == 'SENT'
    assert len(sent) == 2
    assert all(payload['stale'] for payload in sent)
