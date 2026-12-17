# -*- coding: utf-8 -*-
"""v5.10「音楽と一緒に使う」の確かめ。ヘッドレス Chrome・音なし。AudioContext を作った数を window.__actxN で数える。
オン＝タッチ・トレ開始・休憩の終わりまで AudioContext が 0 個／合図（光・大きな表示）が出る。オフ＝今までどおり作られる。
既定＝ホーム画面アプリ（display-mode: standalone）ならオン・それ以外オフ。使い方: python tests/browser_check_music.py"""
import functools, http.server, os, sys, threading
from playwright.sync_api import sync_playwright

APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHROME = r'C:\Program Files\Google\Chrome\Application\chrome.exe'
COUNT = """(() => { window.__actxN = 0; const W = window.AudioContext || window.webkitAudioContext;
  class C extends W { constructor(...a){ super(...a); window.__actxN++; } }
  window.AudioContext = C; window.webkitAudioContext = C; })()"""
STANDALONE = """(() => { const m = window.matchMedia.bind(window);
  window.matchMedia = (q) => q.indexOf('standalone') >= 0 ? { matches: true, media: q, addListener(){}, removeListener(){}, addEventListener(){}, removeEventListener(){} } : m(q); })()"""


class H(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


def main():
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(H, directory=APP))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = 'http://127.0.0.1:%d/index.html' % srv.server_address[1]
    fails = []

    def ok(n, c, e=''):
        print(('OK  ' if c else 'NG  ') + n + ('' if c else '  ' + str(e)))
        if not c:
            fails.append(n)

    def run_timer(pg):
        # トレ開始→1セット目を終える→休憩を1.5秒に縮めて終わりまで待つ
        pg.evaluate("startWorkout(Object.keys(MENUS)[0])")
        pg.click('#r-check', force=True) if pg.is_visible('#r-check') else pg.evaluate('finishSet()')
        pg.evaluate("timer.endAt = Date.now() + 3500; timer.lastBeep = -1; timer.running = true")
        pg.wait_for_timeout(4200)

    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=CHROME, headless=True,
                              args=['--mute-audio', '--autoplay-policy=no-user-gesture-required'])
        for name, standalone, stored, want_on in [
            ('既定・ブラウザ', False, None, False),
            ('既定・ホーム画面', True, None, True),
            ('ホーム画面で本人がオフ', True, '0', False),
            ('ブラウザで本人がオン', False, '1', True),
        ]:
            ctx = b.new_context(service_workers='block')
            pg = ctx.new_page()
            errs = []
            pg.on('pageerror', lambda e: errs.append(str(e)))
            pg.on('console', lambda m: errs.append(m.text) if m.type == 'error' and '404' not in m.text else None)
            pg.on('response', lambda r: errs.append('404 ' + r.url) if r.status == 404 else None)
            pg.add_init_script(COUNT)
            # 音を鳴らす関数を空にする（裏で鳴らさない）
            pg.add_init_script("(() => { const W = window.AudioContext; W.prototype.createOscillator = function(){ const o = { type:'', frequency:{ value:0, setValueAtTime(){}, exponentialRampToValueAtTime(){} }, connect(){}, start(){}, stop(){} }; return o; }; })()")
            if standalone:
                pg.add_init_script(STANDALONE)
            if stored is not None:
                pg.add_init_script("localStorage.setItem('ht_music_mode_v1', %r)" % stored)
            pg.goto(url)
            pg.wait_for_timeout(1500)
            ok(name + '：切り替えの状態', pg.evaluate('MUSIC_MODE') is want_on, pg.evaluate('MUSIC_MODE'))
            ok(name + '：表示', pg.inner_text('#music-st') == ('オン' if want_on else 'オフ'), pg.inner_text('#music-st'))
            # タッチ・マウスを乗せる・トレ開始・休憩の終わり
            pg.mouse.move(200, 300); pg.mouse.click(200, 300); pg.keyboard.press('Shift')
            pg.hover('#music-tg')
            run_timer(pg)
            n = pg.evaluate('window.__actxN')
            if want_on:
                ok(name + '：AudioContext 0個', n == 0, n)
                ok(name + '：終わりの大きな表示', pg.evaluate("document.getElementById('cue').classList.contains('show')"))
                ok(name + '：終わりの光', pg.evaluate("document.getElementById('flash').classList.contains('end')"))
            else:
                ok(name + '：AudioContext が作られる', n >= 1, n)
                ok(name + '：鳴る道が生きている', pg.evaluate('actx !== null && audioReady === true'))
            ok(name + '：エラー0件', not errs, errs)
            ctx.close()

        # 途中でオンにしたら既にある AudioContext を閉じ、以後作らない
        ctx = b.new_context(service_workers='block')
        pg = ctx.new_page(); errs = []
        pg.on('pageerror', lambda e: errs.append(str(e)))
        pg.add_init_script(COUNT)
        pg.goto(url); pg.wait_for_timeout(1200)
        pg.mouse.click(200, 300)
        n1 = pg.evaluate('window.__actxN')
        pg.evaluate('toggleMusicMode()')
        ok('途中でオン：閉じた', pg.evaluate('actx === null'))
        ok('途中でオン：覚えた', pg.evaluate("localStorage.getItem('ht_music_mode_v1')") == '1')
        run_timer(pg)
        ok('途中でオン：その後は作らない', pg.evaluate('window.__actxN') == n1, (n1, pg.evaluate('window.__actxN')))
        ok('版 v5.10', pg.evaluate('APP_VER_SHORT') == 'v5.10')
        ok('途中でオン：エラー0件', not errs, errs)
        ctx.close()
        b.close()
    srv.shutdown()
    print('NG %d件' % len(fails) if fails else 'すべて OK')
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
