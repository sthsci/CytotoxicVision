"""Exercise both real HTTP handlers without requiring a listening network socket."""
import base64
from http.client import HTTPResponse
from io import BytesIO
import json
import re
import sys
import threading
from urllib.parse import quote
from uuid import uuid4

import pytest

from cytotoxicvision import create_demo, open_experiment, review, __main__ as cli
from cytotoxicvision.project import Dataset
from cytotoxicvision.studio import StudioSession

PASSWORD = 'local-test / password'
AUTH = {'Authorization': 'Basic ' + base64.b64encode(('cv:' + PASSWORD).encode()).decode()}


class _Message:
    def __init__(self, body):
        self.body = body

    def makefile(self, *args):
        return BytesIO(self.body)

    def sendall(self, data):
        self.body += data


class _InMemoryServer:
    def __init__(self, address, handler):
        self.host, self.server_port = address
        self.handler = handler
        self.end = threading.Event()
        self.serve_forever = self.end.wait
        self.shutdown = self.server_close = self.end.set

    def request(self, route, headers=None, data=None, peer='172.18.0.1'):
        method = 'POST' if data is not None else 'GET'
        headers = {'Host': f'127.0.0.1:{self.server_port}', **(headers or {})}
        body = b'' if data is None else json.dumps(data).encode()
        if data is not None:
            headers.update({'Content-Type': 'application/json', 'Content-Length': len(body)})
        head = ''.join(f'{k}: {v}\r\n' for k, v in headers.items())
        raw = f'{method} {route} HTTP/1.1\r\n{head}\r\n'.encode() + body
        sock = _Message(raw)
        self.handler(sock, (peer, 5555), self)
        result = HTTPResponse(_Message(sock.body[len(raw):]))
        result.begin()
        return result


@pytest.fixture(autouse=True)
def server(monkeypatch):
    monkeypatch.setattr(review, 'ThreadingHTTPServer', _InMemoryServer)


def test_local_mode_rejects_non_loopback(tmp_path):
    with StudioSession(open_experiment(tmp_path), 8765) as studio:
        server = studio.server
        assert server.host == '127.0.0.1'
        assert server.request('/').status == 403
        assert server.request('/', peer='127.0.0.1').status == 200
        assert server.request('/login/test', peer='127.0.0.1').status == 404


def test_container_auth_and_host(tmp_path):
    with StudioSession(open_experiment(tmp_path), 8765, password=PASSWORD) as studio:
        server = studio.server
        assert server.host == '0.0.0.0'
        assert server.request('/healthz').status == 200
        assert server.request('/').status == 401
        assert server.request('/login/invalid').status == 403
        assert server.request('/', AUTH).status == 200
        assert server.request('/', AUTH, peer='8.8.8.8').status == 403
        assert server.request('/', dict(AUTH, Host='untrusted.example:8765')).status == 403
        assert server.request('/', dict(AUTH, Host='localhost:8765')).status == 200
        assert server.request('/', dict(AUTH, Origin='https://untrusted.example')).status == 403
        login = server.request('/login/' + quote(PASSWORD, safe=''))
        assert login.status == 303 and login.headers['Location'] == '/'
        assert login.headers['Referrer-Policy'] == 'no-referrer'
        assert login.headers['Cache-Control'] == 'no-store'
        cookie = login.headers['Set-Cookie']
        assert 'HttpOnly' in cookie and 'SameSite=Strict' in cookie and PASSWORD not in cookie
        cookie = {'Cookie': cookie.split(';')[0]}
        assert server.request('/', cookie).status == 200
        assert server.request('/catalogue', cookie, {}).status == 403
        assert server.request('/catalogue', data={}).status == 401
    with StudioSession(open_experiment(tmp_path), 8765, password=PASSWORD) as restarted:
        assert restarted.server.request('/', cookie).status == 401


def test_studio_projects_share_one_port_but_require_distinct_tokens(tmp_path):
    exp = open_experiment(tmp_path)
    create_demo(exp.workspace / 'segmentations' / 'first')
    create_demo(exp.workspace / 'projects' / 'second')
    with StudioSession(exp, 8765, password=PASSWORD) as studio:
        server = studio.server
        page = server.request('/', AUTH).read().decode()
        token = re.search(r'name="token" content="([^"]+)"', page)[1]
        studio_headers = {**AUTH, 'X-Studio-Token': token}
        assert json.load(server.request('/catalogue', studio_headers, {}))['projects'] == ['second']
        assert server.request('/open_project', studio_headers, {'name': '../first'}).status == 400
        urls = [json.load(server.request(action, studio_headers, {'name': name}))['url']
                for action, name in [('/edit', 'first'), ('/open_project', 'second')]]
        a, b = urls
        assert a != b and a.startswith('/editor/') and b.startswith('/editor/')
        assert server.request(a).status == 401
        assert server.request('/editor/not-a-project/', AUTH).status == 404
        assert server.request('/api/runs', AUTH).status == 404
        assert b'Mask editor' in server.request(a, AUTH).read()
        assert b'runURL' in server.request('/app.js', AUTH).read()
        a_cat, b_cat = [json.load(server.request(path + 'api/catalog', AUTH)) for path in urls]
        assert a_cat['token'] != b_cat['token']
        frame = 'api/frame?video=image&frame=0'
        channel = json.load(server.request(a + frame, AUTH))['channels'][0]
        body = dict(request_id=str(uuid4()), video='image', frame=0, channel=0, base_revision=0,
                    reviewer='Demo', original_hash=channel['original_hash'], labels=channel['labels'],
                    status='correct', actions=[])
        headers = {**AUTH, 'X-Review-Token': a_cat['token']}
        assert server.request(a + 'api/save', studio_headers, body).status == 403
        assert server.request(b + 'api/save', headers, body).status == 403
        assert json.load(server.request(a + 'api/save', headers, body))['saved']
        assert json.load(server.request(a + frame, AUTH))['channels'][0]['revision'] == 1
        assert json.load(server.request(b + frame, AUTH))['channels'][0]['revision'] == 0


def test_editor_container(tmp_path):
    ds = Dataset(create_demo(tmp_path / 'editor'))
    try:
        store = review.ReviewStore(ds, ds.run / 'review')
        server = review.make_server(store, 8765, password=PASSWORD)
        assert server.request('/healthz').status == 200
        assert server.request('/api/catalog').status == 401
        assert json.load(server.request('/api/catalog', AUTH))['run_name'] == 'editor'
        with pytest.raises(ValueError, match='16 characters'):
            review.make_server(store, 8765, password='weak')
    finally:
        ds.close()


@pytest.mark.parametrize('mode', ['studio', 'edit'])
def test_container_command(tmp_path, monkeypatch, capsys, mode):
    location = create_demo(tmp_path / 'project') if mode == 'edit' else tmp_path / 'raw'
    command = ['cytotoxicvision', mode, str(location), '--container', '--port', '8765']
    if mode == 'studio':
        command.extend(['--demo', '--workspace', str(tmp_path / 'analysis')])
    monkeypatch.setattr(sys, 'argv', command)
    monkeypatch.setenv('CV_CONTAINER', '1')
    monkeypatch.setenv('CV_PASSWORD', '')

    def stop(*args):
        raise KeyboardInterrupt

    monkeypatch.setattr(cli.time, 'sleep', stop)
    cli.main()
    assert 'http://127.0.0.1:8765/login/' in capsys.readouterr().out
    monkeypatch.setenv('CV_PASSWORD', PASSWORD)
    cli.main()
    output = capsys.readouterr().out
    assert '/login/' not in output and PASSWORD not in output
