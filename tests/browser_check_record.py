# -*- coding: utf-8 -*-
"""スマホ版の記録の送り（regime_link.js の RECORD_ON=true）→ 置き場の形 → phone_import.py で KB（写し）へ、の通し。
ヘッドレス Chrome・音なし。api.github.com は偽（本物には送らない）。鍵は偽の値。本物の KB は読むだけ。
使い方: python tests/browser_check_record.py"""
import base64, functools, hashlib, http.server, io, json, os, shutil, sys, tempfile, threading
from playwright.sync_api import sync_playwright

APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, APP)
import phone_import as pi  # noqa: E402

CHROME = r'C:\Program Files\Google\Chrome\Application\chrome.exe'
KEY = 'ghp_' + 'x' * 30
KEY2 = 'github_pat_' + 'y' * 30
FINISH = """(kg) => { startWorkout(Object.keys(MENUS)[0]); const ex = S.exercises.filter(e => !e.wu);
  ex.forEach(e => { for (let i = 0; i < e.sets; i++) e.records[i] = { entries: (e.unilateral ? ['L','R'] : [null]).map(s => ({ side: s, kg: e.bodyweight ? null : kg, reps: 12 })), doneAt: Date.now() }; });
  S.startedAt = Date.now() - 35 * 60000; finishWorkout(); return S.startedAt; }"""
SET_IDB = """([db, k]) => new Promise((res) => { const r = indexedDB.open(db, 1);
  r.onupgradeneeded = () => r.result.createObjectStore('kv');
  r.onsuccess = () => { const t = r.result.transaction('kv', 'readwrite'); t.objectStore('kv').put(JSON.stringify(k), 'key');
    t.oncomplete = () => { r.result.close(); res(true); }; }; })"""


class H(http.server.SimpleHTTPRequestHandler):
    def translate_path(self, path):
        p = path.split('?', 1)[0]
        if p.startswith('/hometraining/'):
            p = p[len('/hometraining'):]
        return super().translate_path(p)

    def log_message(self, *a):
        pass


def digest(p):
    with open(p, 'rb') as f:
        return hashlib.sha1(f.read()).hexdigest()


def main():
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(H, directory=APP))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = 'http://127.0.0.1:%d/hometraining/' % srv.server_address[1]
    results, errors = [], []
    store = {}          # 偽の置き場 path → (中身 dict, sha)
    log = []            # 届いた要求
    mode = {'v': 'down'}

    def ok(n, c, e=''):
        results.append((n, bool(c), e))

    def gh(route):
        r = route.request
        h = {'Access-Control-Allow-Origin': '*', 'Access-Control-Allow-Headers': '*', 'Access-Control-Allow-Methods': 'GET, PUT'}
        if r.method == 'OPTIONS':
            return route.fulfill(status=204, headers=h)
        if mode['v'] == 'down':
            return route.abort('internetdisconnected')
        path = r.url.split('/contents/', 1)[1]
        from urllib.parse import unquote
        path = unquote(path)
        log.append({'m': r.method, 'path': path, 'auth': r.headers.get('authorization', ''), 'body': r.post_data or ''})
        if mode['v'] == '401':
            return route.fulfill(status=401, content_type='application/json', body='{}', headers=h)
        if r.method == 'GET':
            if path not in store:
                return route.fulfill(status=404, content_type='application/json', body='{}', headers=h)
            c, sha = store[path]
            enc = base64.b64encode(json.dumps(c).encode()).decode()
            return route.fulfill(status=200, content_type='application/json', body=json.dumps({'content': enc, 'sha': sha}), headers=h)
        b = json.loads(r.post_data)
        if path in store and b.get('sha') != store[path][1]:
            return route.fulfill(status=422, content_type='application/json', body='{"message":"sha wasn\'t supplied"}', headers=h)
        store[path] = (json.loads(base64.b64decode(b['content']).decode('utf-8')), 'sha%d' % len(log))
        return route.fulfill(status=201, content_type='application/json', body='{}', headers=h)

    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=CHROME, headless=True, args=['--mute-audio'])
        ctx = b.new_context(viewport={'width': 390, 'height': 844})
        ctx.route('https://api.github.com/**', gh)
        pg = ctx.new_page()
        pg.on('pageerror', lambda e: errors.append('pageerror: %s' % e))
        pg.on('dialog', lambda d: d.accept(KEY))
        pg.goto(base)
        pg.wait_for_timeout(1500)
        ok('送りは入（v5.7 配信）', pg.evaluate('window.regimeLink.on()') is True)
        ok('入の時は鍵の欄が出る', pg.locator('#rl-key').is_visible())
        ok('形の違う鍵は保存しない', pg.evaluate("window.regimeLink.setKey('abc')") is False and not pg.evaluate('window.regimeLink.hasOwnKey()'))
        pg.locator('#rl-key').click()
        pg.wait_for_timeout(300)
        ok('鍵の欄から貼った鍵を保存', pg.evaluate('window.regimeLink.hasOwnKey()'))

        # 1) 圏外：終えても消えず送り待ちに残る
        h0 = pg.evaluate("JSON.parse(localStorage.getItem('ht_history_v1')||'[]').length")
        st1 = pg.evaluate(FINISH, 10)
        pg.wait_for_timeout(1200)
        ok('圏外：送り待ち1', pg.evaluate('window.regimeLink.pending()') == 1)
        ok('圏外：端末の履歴にも残る', pg.evaluate("JSON.parse(localStorage.getItem('ht_history_v1')||'[]').length") == h0 + 1)
        ok('終了画面が出る', pg.locator('#end-summary-sub').is_visible())

        # 2) 開き直しても送り待ちは消えない → つながったら送る（online の知らせ）
        pg.goto(base)
        pg.wait_for_timeout(1200)
        pg.evaluate('window.regimeLink._setOn(true)')
        ok('開き直しても送り待ち1', pg.evaluate('window.regimeLink.pending()') == 1)
        pg.evaluate('renderRegimeRow()')
        pg.wait_for_timeout(200)
        ok('ホームに「送り待ち 1回」', pg.locator('#rl-pend').inner_text().strip() == 'KBへの送り：送り待ち 1回', pg.locator('#rl-pend').inner_text())
        mode['v'] = 'ok'
        pg.evaluate("window.dispatchEvent(new Event('online'))")
        pg.wait_for_timeout(1500)
        ok('つながったら送り、送り待ち0', pg.evaluate('window.regimeLink.pending()') == 0, str(len(store)))
        pg.wait_for_timeout(200)
        ok('ホームの表示が「済み」になる', pg.locator('#rl-pend').inner_text().strip() == 'KBへの送り：済み', pg.locator('#rl-pend').inner_text())
        puts = [x for x in log if x['m'] == 'PUT']
        ok('置き場へ1件', len(store) == 1 and len(puts) == 1, str(list(store)))
        path1 = next(iter(store)) if store else ''
        ok('住所＝train/YYYY/MM/DD/web-開始.json', path1.startswith('train/') and path1.endswith('/web-%d.json' % st1), path1)
        ok('鍵は見出しだけ', puts and puts[0]['auth'] == 'Bearer ' + KEY and KEY not in puts[0]['body'])
        c1 = store.get(path1, ({},))[0]
        sess = c1.get('session') or {}
        kgs = [en.get('kg') for e in sess.get('exercises', []) if not e.get('wu') for r in e.get('records', []) if r for en in r['entries']]
        ok('中身：schema2・要約の欄（リジームが読む）', c1.get('schema') == 2 and c1.get('app') == 'hometraining'
           and all(isinstance(c1.get(k), int) for k in ('ex', 'sets', 'min')) and c1.get('min') == 35, json.dumps({k: c1.get(k) for k in ('ex', 'sets', 'min')}))
        ok('中身：重さ・回数・日時が入る', 10 in kgs and sess.get('startedAt') == st1 and sess.get('endedAt') and sess.get('date'), str(kgs[:5]))
        ok('中身：KB の行（PC 版と同じ書式）', c1.get('md', '').startswith('### %s（' % sess.get('date')) and '（アプリ自動記録）' in c1.get('md', '')
           and '- 合計：総重量 ' in c1.get('md', '') and '- 次回漸進（アプリ自動判定）：' in c1.get('md', ''), c1.get('md', '')[:120])
        ok('中身：漸進と体重', isinstance(c1.get('progs'), list) and len(c1['progs']) >= 1 and c1.get('bodyWeightKg'))

        # 3) 鍵が無い：送らず残す → リジームの保存に鍵があればそれで送る
        pg.evaluate("window.regimeLink.setKey('')")
        st2 = pg.evaluate(FINISH, 11)
        pg.wait_for_timeout(1200)
        ok('鍵なし：送らず送り待ち1', pg.evaluate('window.regimeLink.pending()') == 1 and len(store) == 1)
        ok('鍵なし：終了画面で知らせる', '鍵が入っていません' in pg.locator('#end-sync').inner_text(), pg.locator('#end-sync').inner_text())
        pg.evaluate('renderRegimeRow()')
        pg.wait_for_timeout(200)
        ok('鍵なし：ホームで赤く知らせる', pg.locator('#rl-pend').inner_text().startswith('KBへの送り：鍵が入っていません')
           and 'rl-warn' in (pg.locator('#rl-pend').get_attribute('class') or ''), pg.locator('#rl-pend').inner_text())
        pg.evaluate(SET_IDB, ['regime_db', KEY2])
        r = pg.evaluate('window.regimeLink.flush()')
        ok('リジームの保存の鍵で送る', r.get('sent') == 1 and pg.evaluate('window.regimeLink.pending()') == 0, str(r))
        ok('その時の見出しはリジームの鍵', [x for x in log if x['m'] == 'PUT'][-1]['auth'] == 'Bearer ' + KEY2)

        # 4) 鍵が効かない（401）：残す
        mode['v'] = '401'
        st3 = pg.evaluate(FINISH, 12)
        pg.wait_for_timeout(1200)
        ok('401：送り待ちに残す', pg.evaluate('window.regimeLink.pending()') == 1)

        # 5) 同じ名前に要約だけ（前の版）がある：上書きして済みにする
        mode['v'] = 'ok'
        box = pg.evaluate('window.regimeLink.outbox()')
        p3 = box[0]['path']
        store[p3] = ({'schema': 1, 'app': 'hometraining', 'ex': 1, 'sets': 1, 'min': 1, 'endedAt': 1}, 'old')
        r = pg.evaluate('window.regimeLink.flush()')
        ok('要約だけの上を中身で上書き（sha 付き）', r.get('sent') == 1 and store[p3][0].get('session', {}).get('startedAt') == st3, str(r))
        # 同じ物がもうある（返事が届かなかった後の再送）：二重に置かず済み
        pg.evaluate("(b) => { const a = JSON.parse(localStorage.getItem('ht_outbox_v1')||'[]'); a.push(b); localStorage.setItem('ht_outbox_v1', JSON.stringify(a)); }", box[0])
        n_put = len([x for x in log if x['m'] == 'PUT'])
        r = pg.evaluate('window.regimeLink.flush()')
        ok('もうある物は済みにする', r.get('sent') == 1 and pg.evaluate('window.regimeLink.pending()') == 0
           and len([x for x in log if x['m'] == 'PUT']) == n_put + 1, str(r) + str([(x['m'], x['path'][-20:]) for x in log[-4:]]))
        ok('置き場は3件', len(store) == 3, str(list(store)))

        # 7) 前の回を送る：公開データの一番新しい日（11-16）より後の、この端末だけの回
        def mk(date, st):
            return {'finished': True, 'date': date, 'menuKey': 'M', 'label': '全身', 'startedAt': st, 'endedAt': st + 40 * 60000,
                    'steps': [], 'exercises': [{'name': 'WU', 'wu': True, 'records': []},
                    {'name': 'ゴブレットスクワット', 'sets': 3, 'repMin': 8, 'repMax': 12, 'targetKg': 14,
                     'records': [{'entries': [{'side': None, 'kg': 14, 'reps': 12}]}] * 3}]}
        old = [dict(mk('2026-11-16', 1794835965616), published=True), mk('2026-11-10', 1794300000000),
               mk('2026-11-20', 1795180000000), mk('2026-12-14', 1797250000000)]
        pg.evaluate("(h) => { localStorage.setItem('ht_history_v1', JSON.stringify(h)); }", old)
        pg.goto(base)  # 開き直す（公開データの取り込みの後に数える）
        pg.wait_for_timeout(1500)
        ok('前の回：ボタンに2回（11-16 より後・この端末だけ）', pg.locator('#rl-past').inner_text() == '前の回を送る（2回）', pg.locator('#rl-past').inner_text())
        n0 = len(store)
        pg.locator('#rl-past').click()
        pg.wait_for_timeout(1500)
        new = [c for c, _ in store.values() if c.get('session', {}).get('startedAt') in (1795180000000, 1797250000000)]
        ok('前の回：置き場へ2件・md と漸進つき', len(store) == n0 + 2 and len(new) == 2
           and all(c['md'].startswith('### ' + c['session']['date']) and c['progs'] for c in new), str(list(store)))
        ok('前の回：11-10（11-16 より前）と公開データの回は送らない',
           not any(c.get('session', {}).get('startedAt') in (1794300000000, 1794835965616) for c, _ in store.values()))
        pg.wait_for_timeout(200)
        ok('前の回：送った後はボタンが消える', not pg.locator('#rl-past').is_visible())
        b.close()
    srv.shutdown()

    # 6) 置き場の形 → phone_import で KB の写しへ
    real = [os.path.join(pi.KB_DIR, pi.DATA_REL), os.path.join(pi.KB_DIR, pi.MD_REL)]
    before = [digest(x) for x in real]
    tmp = tempfile.mkdtemp()
    try:
        kb, src = os.path.join(tmp, 'kb'), os.path.join(tmp, 'src')
        for rr in (pi.DATA_REL, pi.MD_REL):
            os.makedirs(os.path.dirname(os.path.join(kb, rr)), exist_ok=True)
            shutil.copy2(os.path.join(pi.KB_DIR, rr), os.path.join(kb, rr))
        for path, (c, _) in store.items():
            fp = os.path.join(src, path)
            os.makedirs(os.path.dirname(fp), exist_ok=True)
            with io.open(fp, 'w', encoding='utf-8') as f:
                json.dump(c, f, ensure_ascii=False)
        with io.open(os.path.join(kb, pi.DATA_REL), encoding='utf-8') as f:
            n0 = len(json.load(f)['history'])
        r = pi.run(pi.DirSource(src), kb)
        with io.open(os.path.join(kb, pi.DATA_REL), encoding='utf-8') as f:
            d = json.load(f)
        with io.open(os.path.join(kb, pi.MD_REL), encoding='utf-8') as f:
            m = f.read()
        ok('通し：5件を KB（写し）へ', len(r['imported']) == 5 and len(d['history']) == n0 + 5 and not r['errors'], json.dumps(r, ensure_ascii=False)[:300])
        ok('通し：md に5ブロック・同じ日は新しい順', all(c['md'].rstrip() in m for c, _ in store.values()))
        ok('通し：最新の回の重さで目安kg', any(v == 12 or v == 13 for v in d['targets'].values()), str(d['targets']))
        h1 = [digest(os.path.join(kb, x)) for x in (pi.DATA_REL, pi.MD_REL)]
        r2 = pi.run(pi.DirSource(src), kb)
        ok('通し：二回目は何も書かない', not r2['imported'] and h1 == [digest(os.path.join(kb, x)) for x in (pi.DATA_REL, pi.MD_REL)])
        print('--- 取り込んだ md の一つ目 ---')
        print(list(store.values())[0][0]['md'])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    ok('本物の KB は変わらない', before == [digest(x) for x in real])

    for n, g, e in results:
        print(('OK  ' if g else 'NG  ') + n + (('  [%s]' % e) if e and not g else ''))
    for e in errors:
        print('ERR ' + e)
    print(json.dumps({'checks': len(results), 'passed': sum(1 for _, g, _ in results if g), 'errors': len(errors)}))
    sys.exit(0 if all(g for _, g, _ in results) and not errors else 1)


if __name__ == '__main__':
    main()
