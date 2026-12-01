# -*- coding: utf-8 -*-
"""phone_import.py（iPhone の記録 → KB）のテスト。
本物の KB は読むだけ（一時フォルダに写して、その写しへ書く）。置き場は手元のフォルダ（DirSource）。
使い方: python tests/test_phone_import.py"""
import hashlib, io, json, os, shutil, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import phone_import as pi  # noqa: E402

REAL = [os.path.join(pi.KB_DIR, pi.DATA_REL), os.path.join(pi.KB_DIR, pi.MD_REL)]
results = []


def ok(name, cond, extra=""):
    results.append((name, bool(cond), extra))


def digest(p):
    with open(p, "rb") as f:
        return hashlib.sha1(f.read()).hexdigest()


def rec(st, date, kg=16, reps=13, name="ゴブレットスクワット", to=None, schema=2):
    ex = [{"name": "WU", "wu": True, "records": [{"entries": []}]},
          {"name": name, "sets": 3, "records": [{"entries": [{"side": None, "kg": kg, "reps": reps}], "doneAt": st}] * 3},
          {"name": "懸垂/チンアップ", "bodyweight": True, "records": [{"entries": [{"side": None, "kg": None, "reps": 5}]}] * 3}]
    sess = {"v": 5, "menuKey": "M", "label": "自宅（全身5種目）", "date": date, "startedAt": st,
            "endedAt": st + 30 * 60000, "finished": True, "exercises": ex, "steps": []}
    to = kg + 1 if to is None else to
    md = ("### %s（月）自宅（全身5種目）（アプリ自動記録）\n- %s %dkg×%d / %dkg×%d / %dkg×%d\n- 懸垂/チンアップ 自重×5 / 自重×5 / 自重×5\n"
          "- 合計：総重量 1600kg（懸垂=体重60kg換算・自重腹は回数のみ）・30分・推定120kcal\n- 次回漸進（アプリ自動判定）：%s\n"
          % (date, name, kg, reps, kg, reps, kg, reps, ("%s %d→%dkg／他は据置" % (name, kg, to)) if to > kg else "全種目据置"))
    j = {"schema": schema, "app": "hometraining", "from": "web", "date": date, "startedAt": st, "endedAt": st + 30 * 60000,
         "ex": 2, "sets": 6, "min": 30, "label": sess["label"], "menuKey": "M", "md": md,
         "progs": [{"name": name, "kg": kg, "to": to, "goal": 10}], "sum": {}, "bodyWeightKg": 60, "session": sess}
    if schema == 1:
        for k in ("md", "progs", "session"):
            j.pop(k)
    return j


def put(root, path, j):
    p = os.path.join(root, path)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with io.open(p, "w", encoding="utf-8") as f:
        json.dump(j, f, ensure_ascii=False)


def read_kb(kb):
    with io.open(os.path.join(kb, pi.DATA_REL), encoding="utf-8") as f:
        d = json.load(f)
    with io.open(os.path.join(kb, pi.MD_REL), encoding="utf-8") as f:
        m = f.read()
    return d, m


before = {p: digest(p) for p in REAL}
tmp = tempfile.mkdtemp()
try:
    kb, src = os.path.join(tmp, "kb"), os.path.join(tmp, "src")
    for r in (pi.DATA_REL, pi.MD_REL):
        os.makedirs(os.path.dirname(os.path.join(kb, r)), exist_ok=True)
        shutil.copy2(os.path.join(pi.KB_DIR, r), os.path.join(kb, r))
    d0, m0 = read_kb(kb)
    n0 = len(d0["history"])
    raw0 = open(os.path.join(kb, pi.MD_REL), "rb").read()
    crlf = b"\r\n" in raw0

    # 置き場：iPhone の新しい回1つ＋PC の要約＋要約だけの web＋壊れた物
    A = 1796122800000  # 2026-12-01 20:00 JST
    put(src, "train/2026/12/01/web-%d.json" % A, rec(A, "2026-12-01"))
    put(src, "train/2026/12/01/pc-%d.json" % (A + 5), {"schema": 1, "app": "hometraining", "ex": 5, "sets": 15, "min": 30, "endedAt": A})
    put(src, "train/2026/11/30/web-1796036400000.json", rec(1796036400000, "2026-11-30", schema=1))
    put(src, "train/2026/11/29/web-1795950000000.json", {"app": "hometraining", "schema": 2, "session": {"startedAt": 1}})

    r = pi.run(pi.DirSource(src), kb, dry=True)
    d, m = read_kb(kb)
    ok("dry-run は書かない", len(d["history"]) == n0 and m == m0 and len(r["imported"]) == 1, str(r))

    r = pi.run(pi.DirSource(src), kb)
    d, m = read_kb(kb)
    ok("1件取り込む", len(r["imported"]) == 1 and len(d["history"]) == n0 + 1, str(r)[:300])
    ok("要約だけ（schema1）は飛ばす", any("web-1796036400000" in s for s in r["skipped"]), str(r["skipped"]))
    ok("壊れた物は errors に出して止まらない", len(r["errors"]) == 1 and "1795950000000" in r["errors"][0]["path"], str(r["errors"]))
    ok("pc-*.json は読まない", not any("pc-" in str(x) for x in r["skipped"] + r["errors"]))
    ok("history の最後＝取り込んだ回", d["history"][-1]["startedAt"] == A)
    ok("目安kg 16→17", d["targets"].get("ゴブレットスクワット") == 17, str(d["targets"]))
    i_new = m.find("### 2026-12-01（月）")
    i_old = m.find("### 2026-11-16（月）")
    ok("md：記録の一番上（11-16 の上）に入る", 0 < i_new < i_old and m.find("## 記録") < i_new, "%d %d" % (i_new, i_old))
    ok("md：ブロックの後に空行1つ", "全種目据置\n" in m or "／他は据置\n\n### 2026-11-16" in m)
    raw1 = open(os.path.join(kb, pi.MD_REL), "rb").read()
    ok("md：改行の形を保つ（CRLF）", (b"\r\n" in raw1) == crlf and raw1.count(b"\r\n") >= raw0.count(b"\r\n"))
    ok("md：ほかの行は変わらない", m.replace(rec(A, "2026-12-01")["md"] + "\n", "", 1) == m0)

    # 二回目：何も書かない
    h1 = (digest(os.path.join(kb, pi.DATA_REL)), digest(os.path.join(kb, pi.MD_REL)))
    r = pi.run(pi.DirSource(src), kb)
    h2 = (digest(os.path.join(kb, pi.DATA_REL)), digest(os.path.join(kb, pi.MD_REL)))
    ok("二回流しても二重に書かない（バイト一致）", h1 == h2 and not r["imported"], str(r)[:200])

    # 古い回が後から届く：並びと目安kg
    B = 1795431600000  # 2026-11-23 20:00 JST
    put(src, "train/2026/11/23/web-%d.json" % B, rec(B, "2026-11-23", kg=10, to=11))
    r = pi.run(pi.DirSource(src), kb)
    d, m = read_kb(kb)
    ok("古い回も取り込む", len(r["imported"]) == 1 and len(d["history"]) == n0 + 2, str(r)[:200])
    ok("古い回は 12-01 と 11-16 の間に入る", m.find("### 2026-12-01") < m.find("### 2026-11-23") < m.find("### 2026-11-16"))
    ok("古い回の漸進で新しい目安を上書きしない", d["targets"].get("ゴブレットスクワット") == 17, str(d["targets"]))
    ok("history は日付順", [s["date"] for s in d["history"]] == sorted(s["date"] for s in d["history"]))

    # md だけ書けて json が落ちた後の再実行：md を二重に書かない
    C = 1796209200000  # 2026-12-02
    jc = rec(C, "2026-12-02", name="サイドレイズ", kg=3, to=3)
    put(src, "train/2026/12/02/web-%d.json" % C, jc)
    mdp = os.path.join(kb, pi.MD_REL)
    with io.open(mdp, encoding="utf-8") as f:
        t = f.read()
    t2, _ = pi.insert_md(t, jc["md"])
    with io.open(mdp, "w", encoding="utf-8") as f:
        f.write(t2)
    r = pi.run(pi.DirSource(src), kb)
    d, m = read_kb(kb)
    ok("md が先にあっても json だけ足し md は1つ", m.count("### 2026-12-02") == 1 and d["history"][-1]["startedAt"] == C
       and r["md_only_skipped"], str(r)[:200])
    ok("据置の回は目安kgを変えない（サイドレイズ3）", d["targets"].get("サイドレイズ") == 3)

    # 一番古い回（全ブロックより古い）は記録の終わりへ
    D = 1780000000000  # 2026-05-29
    put(src, "train/2026/05/29/web-%d.json" % D, rec(D, "2026-05-29"))
    pi.run(pi.DirSource(src), kb)
    d, m = read_kb(kb)
    ok("全部より古い回は記録の終わりへ", m.rstrip().endswith("全種目据置") or m.rfind("### 2026-05-29") > m.rfind("### 2026-06-01"))

    # --tag-iphone：見出しに印。前に印なしで書いた回は二重に書かない
    E = 1796295600000  # 2026-12-03
    put(src, "train/2026/12/03/web-%d.json" % E, rec(E, "2026-12-03"))
    r = pi.run(pi.DirSource(src), kb, tag_iphone=True)
    d, m = read_kb(kb)
    ok("tag-iphone：見出しに・iPhone", "### 2026-12-03（月）自宅（全身5種目）（アプリ自動記録・iPhone）" in m and m.count("### 2026-12-03") == 1, str(r)[:200])
    ok("tag-iphone：ほかの行は同じ", "- 次回漸進（アプリ自動判定）：" in m)
    F = 1796382000000  # 2026-12-04：md だけ印なしで先にある
    jf = rec(F, "2026-12-04")
    put(src, "train/2026/12/04/web-%d.json" % F, jf)
    with io.open(mdp, encoding="utf-8") as f:
        t = f.read()
    t2, _ = pi.insert_md(t, jf["md"])
    with io.open(mdp, "w", encoding="utf-8") as f:
        f.write(t2)
    pi.run(pi.DirSource(src), kb, tag_iphone=True)
    d, m = read_kb(kb)
    ok("tag-iphone：印なしで先にあれば二重に書かない", m.count("### 2026-12-04") == 1 and d["history"][-1]["startedAt"] == F)

    # --publish：pc.py の publish_mobile と同じ物を書く（ここでは写しへ・git なし）
    pub = os.path.join(tmp, "mobile_data.json")
    pr = pi.publish(kb, pub_path=pub, do_git=False, app_repo=tmp)
    with io.open(pub, encoding="utf-8") as f:
        pj = json.load(f)
    ok("publish：写しに history と targets", pr.get("ok") and len(pj["history"]) == len(d["history"]) and pj["targets"] == d["targets"], str(pr))

    # CLI（--src --kb）
    rc = pi.main(["--src", src, "--kb", kb, "--dry-run"])
    ok("CLI dry-run（errors があるので 1）", rc == 1)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

ok("本物の KB は変わらない", all(digest(p) == before[p] for p in REAL))
for n, g, e in results:
    print(("OK  " if g else "NG  ") + n + (("  [%s]" % e) if e and not g else ""))
print(json.dumps({"checks": len(results), "passed": sum(1 for _, g, _ in results if g)}))
sys.exit(0 if all(g for _, g, _ in results) else 1)
