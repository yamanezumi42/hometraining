/* リジーム（習慣化タイマー）への知らせ＋記録の送り（ブラウザ・スマホ版）。仕様＝Desktop\リジーム\連動_筋トレ.md
   置き場＝非公開リポジトリ yamanezumi42/regime-records の train/YYYY/MM/DD/web-<開始ミリ秒>.json（終えた時刻の暦の日付）。

   ■ RECORD_ON=false（今まで・v5.6）：リジームの「筋トレ」から ?from=regime（試し版は regime-beta）で開かれた時だけ、
     要約（種目数・セット数・かかった分）を置く。失敗したら何もしない。
   ■ RECORD_ON=true（v5.7・初めは切）：開き方に関わらず、トレを終えたら記録の中身を全部（セッション・KB に書く行・
     漸進・合計）を置く。要約の欄も同じファイルに入れる＝リジームはそのまま読める。
     送る前に端末の送り待ち（localStorage ht_outbox_v1）へ入れ、置けた物だけ外す＝失敗・鍵なし・圏外でも消えない。
     起動時・画面に戻った時・つながった時に送り直す。PC が置き場を読んで KB に書く＝tools は phone_import.py。

   鍵：①このアプリの保存（localStorage ht_gh_key_v1・ホームの「鍵」で本人が貼る） ②同じ住所のリジームの保存（IndexedDB）。
   鍵の値は送る時の見出しにだけ使う。画面・ログ・置き場に出さない。PC版は pc.py（regime_link.py）が送る。 */
(function () {
  var RECORD_ON = true; // 記録の中身を送る（v5.7）。2026-12-02 本人の OK で入にして配信
  var FROM_KEY = "ht_regime_from";
  var KEY_LS = "ht_gh_key_v1";
  var OUTBOX = "ht_outbox_v1";
  var SENT = "ht_sent_v1";      // v5.8：置けた回の開始ミリ秒（「前の回を送る」で二度出さない）
  var STATE = "ht_send_state_v1"; // v5.8：最後に送った時の結果 {at, ok, nokey, status, sent}
  var REPO = "yamanezumi42/regime-records";
  var API = "https://api.github.com/repos/" + REPO + "/contents/";
  var MAX_MIN = 180;
  try {
    var f = new URLSearchParams(location.search).get("from");
    if (f === "regime" || f === "regime-beta") sessionStorage.setItem(FROM_KEY, f);
  } catch (e) {}

  function from() { try { return sessionStorage.getItem(FROM_KEY); } catch (e) { return null; } }

  function summary(S) {
    if (!S || !S.finished || !S.startedAt || !S.endedAt) return null;
    var ex = 0, sets = 0;
    (S.exercises || []).forEach(function (e) {
      if (e.wu) return;
      var n = (e.records || []).filter(function (r) { return r; }).length;
      if (n) { ex += 1; sets += n; }
    });
    var m = Math.max(1, Math.round((S.endedAt - S.startedAt) / 60000));
    return { schema: 1, app: "hometraining", from: "web", date: S.date, startedAt: S.startedAt, endedAt: S.endedAt,
      ex: ex, sets: sets, min: Math.min(m, MAX_MIN) };
  }

  /* 記録の中身を全部（schema 2）。要約の欄（app・ex・sets・min・endedAt）はリジームが読む＝同じ名前で上に置く。
     extra＝index.html が作る { md: buildMdBlock の行, progs, sum, bodyWeightKg, appVersion } */
  function record(S, extra) {
    var s = summary(S);
    if (!s) return null;
    extra = extra || {};
    s.schema = 2;
    s.menuKey = S.menuKey || null;
    s.label = S.label || "";
    s.md = typeof extra.md === "string" ? extra.md : "";
    s.progs = Array.isArray(extra.progs) ? extra.progs : [];
    s.sum = extra.sum || null;
    s.bodyWeightKg = extra.bodyWeightKg != null ? extra.bodyWeightKg : null;
    s.appVersion = extra.appVersion || "";
    s.session = JSON.parse(JSON.stringify(S));
    return s;
  }

  function pathOf(s) {
    var d = new Date(s.endedAt), p = function (n) { return String(n).padStart(2, "0"); };
    return "train/" + d.getFullYear() + "/" + p(d.getMonth() + 1) + "/" + p(d.getDate()) + "/web-" + s.startedAt + ".json";
  }

  /* リジームの保存から鍵を読む */
  function readKey(db) {
    return new Promise(function (res) {
      try {
        var r = indexedDB.open(db, 1);
        r.onupgradeneeded = function () { r.result.createObjectStore("kv"); };
        r.onerror = function () { res(null); };
        r.onsuccess = function () {
          try {
            var g = r.result.transaction("kv").objectStore("kv").get("key");
            g.onsuccess = function () { r.result.close(); try { res(g.result ? JSON.parse(g.result) : null); } catch (e) { res(null); } };
            g.onerror = function () { r.result.close(); res(null); };
          } catch (e) { res(null); }
        };
      } catch (e) { res(null); }
    });
  }

  function ownKey() { try { return localStorage.getItem(KEY_LS) || null; } catch (e) { return null; } }
  function hasOwnKey() { return !!ownKey(); }
  /* 本人が貼った鍵を保存（形が違えば保存しない）。空なら消す */
  function setKey(v) {
    v = String(v == null ? "" : v).trim();
    try {
      if (!v) { localStorage.removeItem(KEY_LS); return true; }
      if (!/^(gh[pousr]_|github_pat_)[A-Za-z0-9_]{10,}$/.test(v)) return false;
      localStorage.setItem(KEY_LS, v); return true;
    } catch (e) { return false; }
  }
  /* 鍵を探す：このアプリ → 開いたリジーム → 本番・試し版のリジーム */
  function findKey() {
    var k = ownKey();
    if (k) return Promise.resolve(k);
    var f = from();
    var dbs = f === "regime-beta" ? ["regime_beta_db", "regime_db"] : ["regime_db", "regime_beta_db"];
    return readKey(dbs[0]).then(function (a) { return a || readKey(dbs[1]); });
  }

  function b64(str) {
    var bytes = new TextEncoder().encode(str), bin = "";
    for (var i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
    return btoa(bin);
  }
  function unb64(s) {
    var bin = atob(String(s || "").replace(/\s/g, "")), bytes = new Uint8Array(bin.length);
    for (var i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    return new TextDecoder().decode(bytes);
  }
  function urlOf(path) { return API + path.split("/").map(encodeURIComponent).join("/"); }
  function hdr(key) { return { Accept: "application/vnd.github+json", Authorization: "Bearer " + key, "Content-Type": "application/json" }; }
  function put(key, path, body, sha) {
    var b = { message: "train " + path, content: b64(JSON.stringify(body, null, 1) + "\n") };
    if (sha) b.sha = sha;
    return fetch(urlOf(path), { method: "PUT", headers: hdr(key), body: JSON.stringify(b) });
  }

  /* ---------- 送り待ち（端末に溜める・置けた物だけ外す） ---------- */
  function loadBox() { try { var a = JSON.parse(localStorage.getItem(OUTBOX)); return Array.isArray(a) ? a : []; } catch (e) { return []; } }
  function saveBox(a) { try { localStorage.setItem(OUTBOX, JSON.stringify(a)); return true; } catch (e) { return false; } }
  function pending() { return loadBox().length; }
  function enqueue(body) {
    var path = pathOf(body), a = loadBox();
    if (a.some(function (x) { return x.path === path; })) return path;
    a.push({ path: path, body: body, addedAt: Date.now() });
    saveBox(a);
    return path;
  }
  function drop(path) { saveBox(loadBox().filter(function (x) { return x.path !== path; })); }

  function loadSent() { try { var a = JSON.parse(localStorage.getItem(SENT)); return Array.isArray(a) ? a : []; } catch (e) { return []; } }
  function markSent(st) { var a = loadSent(); if (st && a.indexOf(st) < 0) { a.push(st); try { localStorage.setItem(SENT, JSON.stringify(a)); } catch (e) {} } }
  function state() { try { return JSON.parse(localStorage.getItem(STATE)) || null; } catch (e) { return null; } }
  function setState(r) { try { localStorage.setItem(STATE, JSON.stringify({ at: Date.now(), ok: !!r.ok, nokey: !!r.nokey, status: r.status || 0, sent: r.sent || 0 })); } catch (e) {} }

  /* 1件送る → "done"（置けた・もうある）／"keep"（後でまた） ／"stop"（鍵が効かない・圏外＝残りも後で） */
  var lastStatus = 0;
  function sendOne(key, it) {
    return put(key, it.path, it.body).then(function (r) {
      lastStatus = r.status;
      if (r.status === 201 || r.status === 200) return "done";
      if (r.status === 401 || r.status === 403 || r.status === 404) return "stop";
      if (r.status !== 422) return "keep";
      // 同じ名前がもうある：中身があれば済み。要約だけ（前の版）なら上書きする
      return fetch(urlOf(it.path), { headers: hdr(key), cache: "no-store" }).then(function (g) {
        if (!g.ok) return "keep";
        return g.json().then(function (j) {
          var cur = null;
          try { cur = JSON.parse(unb64(j.content)); } catch (e) {}
          if (cur && cur.session) return "done";
          return put(key, it.path, it.body, j.sha).then(function (r2) { return (r2.status === 200 || r2.status === 201) ? "done" : "keep"; });
        });
      });
    }).catch(function () { lastStatus = -1; return "stop"; }); // -1＝つながらない
  }

  var busy = null;
  function flush() {
    if (busy) return busy;
    if (!pending()) return Promise.resolve({ ok: true, sent: 0, left: 0 });
    busy = findKey().then(function (key) {
      if (!key) return { ok: false, nokey: true, sent: 0, left: pending() };
      var items = loadBox(), sent = 0, i = 0;
      lastStatus = 0;
      function step() {
        if (i >= items.length) return { ok: true, sent: sent, left: pending(), status: lastStatus };
        var it = items[i++];
        return sendOne(key, it).then(function (st) {
          if (st === "done") { drop(it.path); markSent(it.body && it.body.startedAt); sent++; }
          if (st === "stop") return { ok: false, sent: sent, left: pending(), status: lastStatus };
          return step();
        });
      }
      return step();
    }).catch(function () { return { ok: false, sent: 0, left: pending() }; })
      .then(function (r) { busy = null; setState(r); notify(); return r; });
    return busy;
  }

  var listeners = [];
  function onChange(fn) { listeners.push(fn); }
  function notify() { listeners.forEach(function (fn) { try { fn(pending()); } catch (e) {} }); }

  /* ---------- トレ終了時（index.html の finishWorkout が呼ぶ） ---------- */
  function send(S, extra) {
    if (RECORD_ON) {
      var body = record(S, extra);
      if (!body) return Promise.resolve({ ok: false });
      var path = enqueue(body);
      notify();
      return flush().then(function (r) { r.path = path; return r; });
    }
    // 今まで（v5.6）：リジームから開いた時だけ要約を置く
    var f = from();
    if (!f) return Promise.resolve({ ok: true, skipped: true });
    var s = summary(S);
    if (!s) return Promise.resolve({ ok: false });
    return readKey(f === "regime-beta" ? "regime_beta_db" : "regime_db").then(function (key) {
      if (!key) return { ok: false, nokey: true };
      var path = pathOf(s);
      return put(key, path, s).then(function (r) { return { ok: r.status === 201 || r.status === 200 || r.status === 422, status: r.status, path: path }; });
    }).catch(function () { return { ok: false }; });
  }

  /* v5.8：前の回（端末の履歴）を送り待ちへ入れて送る。list＝[{S, extra}]。入れた数を返す（もう送った・送り待ちの物は飛ばす） */
  function queuePast(list) {
    var n = 0, sent = loadSent();
    (list || []).forEach(function (x) {
      if (!x || !x.S || sent.indexOf(x.S.startedAt) >= 0) return;
      var body = record(x.S, x.extra);
      if (!body) return;
      var before = pending();
      enqueue(body);
      if (pending() > before) n++;
    });
    notify();
    return n;
  }
  function isQueued(st) { return loadBox().some(function (x) { return x.body && x.body.startedAt === st; }); }
  function wasSent(st) { return loadSent().indexOf(st) >= 0; }
  function keyKnown() { return findKey().then(function (k) { return !!k; }).catch(function () { return false; }); }

  function on() { return RECORD_ON; }
  function _setOn(v) { RECORD_ON = !!v; } // テスト用

  if (typeof window !== "undefined") {
    var kick = function () { if (RECORD_ON && pending()) flush(); };
    window.addEventListener("online", kick);
    document.addEventListener("visibilitychange", function () { if (document.visibilityState === "visible") kick(); });
    setTimeout(kick, 2000);
  }

  window.regimeLink = { send: send, summary: summary, record: record, pathOf: pathOf, from: from, on: on, _setOn: _setOn,
    flush: flush, pending: pending, outbox: loadBox, setKey: setKey, hasOwnKey: hasOwnKey, onChange: onChange,
    queuePast: queuePast, isQueued: isQueued, wasSent: wasSent, keyKnown: keyKnown, state: state };
})();
