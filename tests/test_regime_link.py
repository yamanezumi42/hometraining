# -*- coding: utf-8 -*-
"""リジームへの知らせ（regime_link.py・pc.py の finish_session）のテスト。
本物の KB・本物の置き場には触らない（偽の KB を一時フォルダに作る・送り先は偽の関数）。
使い方: python tests/test_regime_link.py"""
import hashlib, io, json, os, shutil, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import regime_link  # noqa: E402
import pc  # noqa: E402

REAL = [pc.DATA_PATH, pc.MD_PATH, pc.PUB_PATH]
results = []


def ok(name, cond, extra=""):
    results.append((name, bool(cond), extra))


def digest(p):
    try:
        with open(p, "rb") as f:
            return hashlib.sha1(f.read()).hexdigest()
    except FileNotFoundError:
        return None


def sess(st, minutes=38):
    ex = [{"name": "WU", "wu": True, "records": [{"entries": []}]}]
    for i in range(5):
        ex.append({"name": "e%d" % i, "records": [{"entries": [{"kg": 10, "reps": 10}]}] * 3})
    ex.append({"name": "skip", "records": [None, None]})
    return {"finished": True, "date": "2026-11-30", "startedAt": st, "endedAt": st + minutes * 60000, "exercises": ex}


before = {p: digest(p) for p in REAL}
tmp = tempfile.mkdtemp()
try:
    ST = 1796036400000  # 2026-11-30 20:00 (JST)
    s = regime_link.summary(sess(ST))
    ok("要約：種目5・セット15・38分", (s["ex"], s["sets"], s["min"], s["app"]) == (5, 15, 38, "hometraining"), str(s))
    ok("要約：終えていない回は無し", regime_link.summary({"finished": False}) is None)
    ok("要約：180分で頭打ち", regime_link.summary(sess(ST, 600))["min"] == 180)
    ok("住所：train/YYYY/MM/DD/pc-開始.json", regime_link.path_of(s) == "train/2026/11/30/pc-%d.json" % ST, regime_link.path_of(s))

    conf = os.path.join(tmp, "regime_link.json")
    sent = []
    put = lambda repo, path, body: sent.append((repo, path, body)) or {"ok": True, "path": path}
    data = {"schema": 3, "history": [sess(ST)]}
    r = regime_link.send_last(data, conf, put)
    ok("初めは切（設定ファイルなし）＝送らない", r.get("skipped") and not sent, str(r))
    with io.open(conf, "w", encoding="utf-8") as f:
        json.dump({"on": False}, f)
    ok("on:false＝送らない", regime_link.send_last(data, conf, put).get("skipped") and not sent)
    with io.open(conf, "w", encoding="utf-8") as f:
        json.dump({"on": True}, f)
    r = regime_link.send_last(data, conf, put)
    ok("入＝最後の1回を送る", r.get("ok") and len(sent) == 1 and sent[0][0] == "yamanezumi42/regime-records"
       and sent[0][2]["sets"] == 15, str(sent))

    # pc.py の finish_session（偽の KB・git なし・公開なし）
    kb = os.path.join(tmp, "kb")
    os.makedirs(kb)
    md = os.path.join(kb, "log.md")
    with io.open(md, "w", encoding="utf-8") as f:
        f.write("# x\n\n## 記録\n\n### 2026-11-16\n- a\n")
    api = pc.Api(data_path=os.path.join(kb, "hometraining.json"), md_path=md, repo_dir=kb, do_git=False,
                 pub_path=os.path.join(tmp, "mobile_data.json"), app_repo=tmp, regime_conf=conf, regime_put=put)
    sent.clear()
    res = api.finish_session(data, "### 2026-11-30\n- b\n", "msg")
    ok("finish_session：KB 保存・ログ追記は今まで通り", res["save"]["ok"] and res["md"]["ok"], str(res))
    ok("finish_session：リジームへ送った", res["regime"] and res["regime"]["ok"] and len(sent) == 1, str(res.get("regime")))
    with io.open(conf, "w", encoding="utf-8") as f:
        json.dump({"on": True}, f)
    bad = lambda repo, path, body: (_ for _ in ()).throw(RuntimeError("offline"))
    api2 = pc.Api(data_path=os.path.join(kb, "hometraining.json"), md_path=md, repo_dir=kb, do_git=False,
                  pub_path=os.path.join(tmp, "mobile_data.json"), app_repo=tmp, regime_conf=conf, regime_put=bad)
    res = api2.finish_session(data, "### 2026-11-30\n- c\n", "msg")
    ok("送りに失敗しても KB の記録は残る", res["save"]["ok"] and res["md"]["ok"] and res["regime"]["ok"] is False, str(res))
    ok("既定の設定ファイル（このフォルダの regime_link.json）は無い＝切", not os.path.exists(regime_link.CONF_PATH))
finally:
    shutil.rmtree(tmp, ignore_errors=True)

after = {p: digest(p) for p in REAL}
ok("本物の KB・公開データは変わっていない", before == after)

for n, g, e in results:
    print(("OK  " if g else "NG  ") + n + (("  [%s]" % e) if e and not g else ""))
print(json.dumps({"checks": len(results), "passed": sum(1 for _, g, _ in results if g)}))
sys.exit(0 if all(g for _, g, _ in results) else 1)
