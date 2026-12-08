"""Failures of a Cypress report (JUnit XML, mochawesome JSON or HTML), secrets redacted.

Reports carry request bodies (test account, client_secret) and presigned URLs in clear:
only the failure message and the cypress/ stack lines may leave this script.
"""
import argparse
import html
import json
import re
import sys
import xml.etree.ElementTree as ET
from collections import Counter

REDACT = [
    (re.compile(r'(?i)bearer\s+[A-Za-z0-9._\-]+'), 'Bearer <redacted>'),
    (re.compile(r'eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+'), '<jwt>'),
    (re.compile(r'(https?://[^\s"\'<>?]+)\?[^\s"\'<>]*'), r'\1?<query>'),
    (re.compile(r'(?i)(password|secret|token|X-Amz-[A-Za-z]+)=[^\s&"\']+'), r'\1=<redacted>'),
    (re.compile(r'(?i)"(password|client_secret|access_token|refresh_token|id_token)"\s*:\s*"[^"]*"'), r'"\1":"<redacted>"'),
]


def redact(s):
    for rx, rep in REDACT:
        s = rx.sub(rep, s)
    return s


def stack_of(text):
    lines = [l.strip() for l in (text or '').splitlines()]
    return [redact(l) for l in lines if l.startswith('at ') and 'cypress/' in l and '__cypress/' not in l][:4]


def failure_text(msg):
    # cy.request appends the request it sent (login body included), then the response: keep the response, minus headers
    head, _, rest = msg.partition('The request we sent was')
    response = re.sub(r'(?s)Headers:\s*\{.*?\}', '', rest.partition('The response we got was')[2])
    return head + (f' | response: {response}' if response.strip() else '')


def from_junit(path):
    tests, file_of = [], None
    for suite in ET.parse(path).getroot().iter('testsuite'):
        # mocha-junit-reporter: the suite carrying `file` precedes the suites of that spec,
        # and holds the testcase of a failed `before all` hook
        if suite.get('file'):
            file_of = suite.get('file')
        for tc in suite.iter('testcase'):
            f = tc.find('failure')
            if f is None:
                f = tc.find('error')
            tests.append({
                'file': file_of, 'test': tc.get('name'), 'time': tc.get('time'), 'at': suite.get('timestamp'),
                'skipped': tc.find('skipped') is not None, 'failed': f is not None,
                'msg': (f.get('message') or '') if f is not None else '',
                'stack': stack_of(f.text) if f is not None else [],
            })
    stamps = sorted(t['at'] for t in tests if t['at'])
    return tests, (stamps[0] if stamps else None), (stamps[-1] if stamps else None)


def from_mochawesome(data):
    tests = []

    def walk(suite, file_of):
        for t in suite.get('tests', []):
            err = t.get('err') or {}
            tests.append({
                'file': file_of, 'test': t.get('fullTitle') or t.get('title'),
                'time': f"{(t.get('duration') or 0) / 1000:.3f}", 'at': None,
                'skipped': bool(t.get('pending') or t.get('skipped')), 'failed': t.get('state') == 'failed',
                'msg': err.get('message') or '', 'stack': stack_of(err.get('estack')),
            })
        for s in suite.get('suites', []):
            walk(s, file_of)

    for result in data.get('results', []):
        walk(result, result.get('file') or result.get('fullFile'))
    stats = data.get('stats', {})
    return tests, stats.get('start'), stats.get('end')


def load(path):
    if path.endswith('.xml'):
        return from_junit(path)
    with open(path, encoding='utf-8') as fh:
        text = fh.read()
    if path.endswith('.html'):
        # marge embeds the mochawesome JSON, HTML-escaped, in a data-raw attribute
        m = re.search(r'data-raw="([^"]*)"', text)
        if not m:
            sys.exit('no data-raw attribute: not a mochawesome HTML report')
        text = html.unescape(m.group(1))
    return from_mochawesome(json.loads(text))


TAG = re.compile(r'\b(?:CLIN|RAD|SJRA)-(?:PRESC-)?\d+')

ap = argparse.ArgumentParser()
ap.add_argument('report')
ap.add_argument('--previous', help='reference report: the previous nightly, or the last nightly for a Ferlease')
args = ap.parse_args()

tests, start, end = load(args.report)
failures = [t for t in tests if t['failed']]
for t in failures:
    m = TAG.search(t['test'] or '')
    t['tag'] = m.group(0) if m else ''
print(f"total={len(tests)} failed={len(failures)} tagged={sum(bool(t['tag']) for t in failures)} "
      f"skipped={sum(t['skipped'] for t in tests)} start={start} end={end}")

fixed = []
if args.previous:
    prev, prev_start, _ = load(args.previous)
    prev_failed = {(t['file'], t['test']) for t in prev if t['failed']}
    for t in failures:
        t['status'] = 'still' if (t['file'], t['test']) in prev_failed else 'new'
    fixed = sorted(prev_failed - {(t['file'], t['test']) for t in failures}, key=str)
    # a failures-only report (radiant Ferlease) cannot tell a passed test from one that did not run
    ran = None if all(t['failed'] for t in tests) else {(t['file'], t['test']) for t in tests}
    print(f"previous start={prev_start} failed={len(prev_failed)} -> "
          f"new={sum(t['status'] == 'new' for t in failures)} still={sum(t['status'] == 'still' for t in failures)} fixed={len(fixed)}")

print('--- failures by spec')
for spec, n in Counter(t['file'] for t in failures).most_common():
    print(f'{n}  {spec}')
print('--- details')
for i, t in enumerate(failures, 1):
    msg = re.sub(r'\s+', ' ', redact(failure_text(t['msg']).strip()))[:800]
    at = f" at {t['at']}" if t['at'] else ''
    label = ' '.join(x for x in (t.get('status'), t['tag']) if x)
    print(f"\n[{i}]{' ' + label if label else ''} {t['file']}\n    test: {t['test']} ({t['time']}s{at})\n    msg: {msg}")
    for s in t['stack']:
        print(f'      {s}')
if fixed:
    print('--- fixed since previous')
    for f, name in fixed:
        print(f"  {f} › {name}{'' if ran is None or (f, name) in ran else ' (not run)'}")
