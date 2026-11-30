# -*- coding: utf-8 -*-
# リジーム（習慣化タイマー）への知らせ（PC版）。仕様＝Desktop\リジーム\連動_筋トレ.md
# トレ終了時に、要約（種目数・セット数・かかった分）だけを非公開の置き場
#   yamanezumi42/regime-records の train/YYYY/MM/DD/pc-<開始ミリ秒>.json
# へ置く。リジームはそれを見て、流れの中の「筋トレ」を終えて次へ進む。
# - 初めは切。regime_link.json（このフォルダ・Git に入れない）に {"on": true} がある時だけ送る。
# - 送るのは gh（GitHub CLI）のログインで。鍵をこのアプリに持たない。
# - 失敗してもトレの記録（KB）には触らない。結果を返すだけ。
import base64
import io
import json
import os
import subprocess
import time

APP_DIR = os.path.dirname(os.path.abspath(__file__))
CONF_PATH = os.path.join(APP_DIR, "regime_link.json")
REPO = "yamanezumi42/regime-records"
MAX_MIN = 180  # index.html の calcSummary と同じ頭打ち


def load_conf(path=CONF_PATH):
    try:
        with io.open(path, "r", encoding="utf-8") as f:
            c = json.load(f)
        return c if isinstance(c, dict) else {}
    except Exception:
        return {}


def summary(sess, src="pc"):
    """1回分のトレ → 要約。終えていない・形が違う時は None"""
    if not isinstance(sess, dict) or not sess.get("finished"):
        return None
    st, en = sess.get("startedAt"), sess.get("endedAt")
    if not isinstance(st, (int, float)) or not isinstance(en, (int, float)) or en < st:
        return None
    ex = sets = 0
    for e in sess.get("exercises") or []:
        if e.get("wu"):
            continue
        n = len([r for r in (e.get("records") or []) if r])
        if n:
            ex += 1
            sets += n
    m = max(1, int(round((en - st) / 60000.0)))
    return {"schema": 1, "app": "hometraining", "from": src, "date": sess.get("date"),
            "startedAt": int(st), "endedAt": int(en), "ex": ex, "sets": sets, "min": min(m, MAX_MIN)}


def path_of(s):
    """置き場の住所（終えた時刻の、PCの暦の日付）"""
    d = time.localtime(s["endedAt"] / 1000.0)
    return "train/%04d/%02d/%02d/%s-%d.json" % (d.tm_year, d.tm_mon, d.tm_mday, s["from"], s["startedAt"])


def _gh_put(repo, path, s):
    body = {"message": "train %s" % path,
            "content": base64.b64encode((json.dumps(s, ensure_ascii=False, indent=1) + "\n").encode("utf-8")).decode()}
    cp = subprocess.run(
        ["gh", "api", "-X", "PUT", "repos/%s/contents/%s" % (repo, path), "--input", "-",
         "--jq", ".content.path"],
        input=json.dumps(body), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=40,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    out = (cp.stdout or "") + (cp.stderr or "")
    if cp.returncode == 0:
        return {"ok": True, "path": path}
    if "422" in out or "sha" in out:  # 同じ名前がもうある＝前に送った物
        return {"ok": True, "path": path, "exists": True}
    return {"ok": False, "path": path, "error": out[-300:]}


def send_last(data, conf_path=CONF_PATH, put=None):
    """KB の記録（hometraining.json の中身）の最後の1回を送る。切なら何もしない"""
    conf = load_conf(conf_path)
    if not conf.get("on"):
        return {"ok": True, "skipped": True}
    hist = (data or {}).get("history") or []
    s = summary(hist[-1] if hist else None)
    if not s:
        return {"ok": False, "error": "no finished session"}
    try:
        return (put or _gh_put)(conf.get("repo") or REPO, path_of(s), s)
    except Exception as e:
        return {"ok": False, "error": repr(e)}
