/* リジーム（習慣化タイマー）への知らせ（ブラウザ・スマホ版）。仕様＝Desktop\リジーム\連動_筋トレ.md
   リジームの「筋トレ」から ?from=regime（試し版は regime-beta）で開かれた時だけ動く。それ以外は何もしない。
   トレ終了時に要約（種目数・セット数・かかった分）だけを非公開の置き場 yamanezumi42/regime-records の
   train/YYYY/MM/DD/web-<開始ミリ秒>.json へ置く。鍵は同じ住所（yamanezumi42.github.io）のリジームの保存（IndexedDB）にある物を使う。
   鍵が見つからない・失敗した時は何もしない（リジーム側で「終えた」を押して進む）。PC版は pc.py（regime_link.py）が送る。 */
(function () {
  var FROM_KEY = "ht_regime_from";
  var REPO = "yamanezumi42/regime-records";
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

  function pathOf(s) {
    var d = new Date(s.endedAt), p = function (n) { return String(n).padStart(2, "0"); };
    return "train/" + d.getFullYear() + "/" + p(d.getMonth() + 1) + "/" + p(d.getDate()) + "/web-" + s.startedAt + ".json";
  }

  /* リジームの保存から鍵を読む（値は送る時の見出しにだけ使う。画面・ログに出さない） */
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

  function b64(str) {
    var bytes = new TextEncoder().encode(str), bin = "";
    for (var i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
    return btoa(bin);
  }

  function send(S) {
    var f = from();
    if (!f) return Promise.resolve({ ok: true, skipped: true });
    var s = summary(S);
    if (!s) return Promise.resolve({ ok: false });
    return readKey(f === "regime-beta" ? "regime_beta_db" : "regime_db").then(function (key) {
      if (!key) return { ok: false, nokey: true };
      var path = pathOf(s);
      var url = "https://api.github.com/repos/" + REPO + "/contents/" + path.split("/").map(encodeURIComponent).join("/");
      return fetch(url, {
        method: "PUT",
        headers: { Accept: "application/vnd.github+json", Authorization: "Bearer " + key, "Content-Type": "application/json" },
        body: JSON.stringify({ message: "train " + path, content: b64(JSON.stringify(s, null, 1) + "\n") }),
      }).then(function (r) { return { ok: r.status === 201 || r.status === 200 || r.status === 422, status: r.status, path: path }; });
    }).catch(function () { return { ok: false }; });
  }

  window.regimeLink = { send: send, summary: summary, pathOf: pathOf, from: from };
})();
