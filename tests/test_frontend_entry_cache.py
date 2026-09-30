from fastapi.testclient import TestClient
from cycloneai.api.app import create_app


def test_html_entry_is_not_cached(tmp_path):
    dist = tmp_path / 'frontend/dist'
    dist.mkdir(parents=True)
    (dist / 'index.html').write_text('<html><body>Ocean-Eye</body></html>')
    response = TestClient(create_app(root=tmp_path)).get('/')
    assert response.status_code == 200
    assert response.headers['cache-control'] == 'no-store'
