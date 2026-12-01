# -*- coding: utf-8 -*-
"""ブラウザ版（スマホ版）の開いて確かめ：リジームへの知らせ（regime_link.js）。ヘッドレス Chrome・音なし。
api.github.com は偽（本物には送らない）。鍵は偽の値を、同じ住所のリジームの保存（regime_beta_db）に入れて試す。
使い方: python tests/browser_check.py"""
import functools, http.server, json, os, sys, threading
from playwright.sync_api import sync_playwright

APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHROME = r'C:\Program Files\Google\Chrome\Application\chrome.exe'
KEY = 'fake_' + 'x' * 20
SET_KEY = """(k) => new Promise((res) => { const r = indexedDB.open('regime_beta_db', 1);
  r.onupgradeneeded = () => r.result.createObjectStore('kv');
  r.onsuccess = () => { const t = r.result.transaction('kv', 'readwrite'); t.objectStore('kv').put(JSON.stringify(k), 'key');
    t.oncomplete = () => { r.result.close(); res(true); }; }; })"""
FINISH = """() => { startWorkout(Object.keys(MENUS)[0]); const ex = S.exercises.find(e => !e.wu);
  ex.records[0] = { entries: [{ side: '', kg: 10, reps: 10 }], doneAt: Date.now() };
  ex.records[1] = { entries: [{ side: '', kg: 10, reps: 10 }], doneAt: Date.now() };
  S.startedAt = Date.now() - 30 * 60000; finishWorkout(); return S.finished; }"""


class H(http.server.SimpleHTTPRequestHandler):
    def translate_path(self, path):
        p = path.split('?', 1)[0]
        if p.startswith('/hometraining/'):
            p = p[len('/hometraining'):]
        return super().translate_path(p)

    def log_message(self, *a):
        pass


def main():
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(H, directory=APP))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = 'http://127.0.0.1:%d/hometraining/' % srv.server_address[1]
    results, errors, puts = [], [], []

    def ok(n, c, e=''):
        results.append((n, bool(c), e))

    def gh(route):
        r = route.request
        h = {'Access-Control-Allow-Origin': '*', 'Access-Control-Allow-Headers': '*', 'Access-Control-Allow-Methods': 'PUT'}
        if r.method == 'OPTIONS':
            return route.fulfill(status=204, headers=h)
        puts.append({'url': r.url, 'auth': r.headers.get('authorization', ''), 'body': r.post_data or ''})
        return route.fulfill(status=201, content_type='application/json', body='{}', headers=h)

    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=CHROME, headless=True, args=['--mute-audio'])
        ctx = b.new_context(viewport={'width': 390, 'height': 844})
        ctx.route('https://api.github.com/**', gh)
        pg = ctx.new_page()
        pg.on('pageerror', lambda e: errors.append('pageerror: %s' % e))
        pg.on('response', lambda r: errors.append('http %d %s' % (r.status, r.url)) if r.status >= 400 else None)

        # リジームから開いていない時は何もしない
        pg.goto(base)
        pg.wait_for_timeout(1500)
        pg.evaluate('window.regimeLink._setOn(false)')  # v5.6 の要約だけの道を試す（v5.7 は入で配信）
        pg.evaluate(SET_KEY, KEY)
        ok('ふつうに開いた時は from なし', pg.evaluate('window.regimeLink.from()') is None)
        pg.evaluate(FINISH)
        pg.wait_for_timeout(800)
        ok('ふつうに開いた時は送らない', not puts, str(puts))

        # リジームの試し版から開いた時：終えると要約を1つ送る
        pg2 = ctx.new_page()
        pg2.on('pageerror', lambda e: errors.append('pageerror: %s' % e))
        pg2.goto(base + '?from=regime-beta')
        pg2.wait_for_timeout(1500)
        pg2.evaluate('window.regimeLink._setOn(false)')
        ok('from=regime-beta を覚える', pg2.evaluate('window.regimeLink.from()') == 'regime-beta')
        ok('トレを終えた', pg2.evaluate(FINISH))
        pg2.wait_for_timeout(1500)
        ok('要約を1つ送った', len(puts) == 1, str(len(puts)))
        if puts:
            u = puts[0]['url']
            ok('送り先＝regime-records の train/', '/repos/yamanezumi42/regime-records/contents/train/' in u and '/web-' in u, u)
            ok('鍵は見出しだけ', puts[0]['auth'] == 'Bearer ' + KEY and KEY not in puts[0]['body'])
            import base64
            body = json.loads(base64.b64decode(json.loads(puts[0]['body'])['content']).decode('utf-8'))
            ok('中身＝種目1・セット2・30分', (body['app'], body['ex'], body['sets'], body['min']) == ('hometraining', 1, 2, 30), str(body))
        ok('終了画面が出る', pg2.locator('#end-summary-sub').is_visible())
        b.close()
    srv.shutdown()
    for n, g, e in results:
        print(('OK  ' if g else 'NG  ') + n + (('  [%s]' % e) if e and not g else ''))
    for e in errors:
        print('ERR ' + e)
    print(json.dumps({'checks': len(results), 'passed': sum(1 for _, g, _ in results if g), 'errors': len(errors)}))
    sys.exit(0 if all(g for _, g, _ in results) and not errors else 1)


if __name__ == '__main__':
    main()
