"""Exercise a disposable demo, then verify its review after a restart."""
from http.cookiejar import CookieJar
import json
import os
import re
import sys
import time
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import build_opener, HTTPCookieProcessor, Request
from uuid import uuid4


def smoke(phase):
    root = 'http://127.0.0.1:' + os.getenv('CV_PORT', '8765')
    browser = build_opener(HTTPCookieProcessor(CookieJar()))

    def fetch(path, data=None, **headers):
        body = json.dumps(data).encode() if data is not None else None
        request = Request(root + path, body, {'Content-Type': 'application/json', **headers})
        with browser.open(request, timeout=30) as response:
            return response.read()

    try:
        fetch('/')
    except HTTPError as error:
        assert error.code == 401
    else:
        raise AssertionError('Container did not require authentication')
    html = fetch('/login/' + quote(os.environ['CV_PASSWORD'], safe='')).decode()
    if phase == 'editor':
        path = '/'
    else:
        token = re.search('name="token" content="([^"]+)"', html)[1]

        def post(action, **data):
            return json.loads(fetch('/' + action, data, **{'X-Studio-Token': token}))

        catalogue = post('catalogue')
        fields = catalogue['records']
        if phase == 'tutorial':
            assert not fields and catalogue['nk_demo'] and catalogue['root'] == '/workspace/nk-demo'
            assert catalogue['workspace'] == '/workspace/nk-demo-analysis'
            assert 'Try target segmentation' in html and 'CC BY 4.0' in html
            return
        assert len(fields) == 6 and all(not field['error'] for field in fields)
        if phase == 'raw':
            assert catalogue['root'] == '/data'
            return
        assert catalogue['root'] == '/data' and not catalogue['nk_demo']
        if phase == 'first':
            post('run', ids=[fields[0]['id']], frames=[0], z=0,
                 layers=[{'name': 'Cells', 'method': 'threshold', 'channel': 0}])
            deadline = time.monotonic() + 90
            while (job := post('status'))['busy']:
                assert time.monotonic() < deadline
                time.sleep(.25)
            assert 'error' not in job, job
            run, = job['result']
        else:
            run, = [r['name'] for r in catalogue['runs']]
        path = post('edit', name=run)['url']
    assert b'Mask editor' in fetch(path)
    review = json.loads(fetch(path + 'api/catalog'))
    frame = path + 'api/frame?video=image&frame=0'
    channel = json.loads(fetch(frame))['channels'][0]
    if phase == 'first':
        body = dict(request_id=str(uuid4()), video='image', frame=0, channel=0, base_revision=0,
                    reviewer='Docker test', original_hash=channel['original_hash'],
                    labels=channel['labels'], status='correct', actions=[])
        saved = json.loads(fetch(path + 'api/save', body, **{'X-Review-Token': review['token']}))
        assert saved['saved']
    assert json.loads(fetch(frame))['channels'][0]['revision'] == 1


if __name__ == '__main__':
    smoke(sys.argv[1])
