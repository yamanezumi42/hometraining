# -*- coding: utf-8 -*-
"""Actions（regime-records の train_import.yml）と同じ流れを手元で通すテスト。
本物の KB・hometraining は読むだけ：それぞれを一時フォルダの「偽の GitHub」（bare）へ写し、
Actions と同じく checkout → phone_import.py --ci --git --publish --tag-iphone → push を流す。
使い方: python tests/test_ci_flow.py"""
import hashlib, io, json, os, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
sys.path.insert(0, APP)
sys.path.insert(0, HERE)
import phone_import as pi  # noqa: E402

results = []


def ok(name, cond, extra=""):
    results.append((name, bool(cond), extra))


def sh(args, cwd=None, check=True):
    cp = subprocess.run(args, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if check and cp.returncode != 0:
        raise RuntimeError("%s: %s" % (args, cp.stderr[-400:]))
    return cp


def git(repo, *a, check=True):
    return sh(["git", "-C", repo] + list(a), check=check)


def digest(p):
    with open(p, "rb") as f:
        return hashlib.sha1(f.read()).hexdigest()


# test_phone_import の rec / put を使う（同じ形の iPhone の記録）
src_txt = io.open(os.path.join(HERE, "test_phone_import.py"), encoding="utf-8").read()
ns = {"pi": pi, "os": os, "io": io, "json": json}
exec(src_txt[src_txt.index("def rec("):src_txt.index("def read_kb(")], ns)
rec, put = ns["rec"], ns["put"]

REAL_KB = pi.KB_DIR
REAL = [os.path.join(REAL_KB, pi.DATA_REL), os.path.join(REAL_KB, pi.MD_REL), os.path.join(APP, "mobile_data.json")]
before = {p: digest(p) for p in REAL}
real_heads = (git(REAL_KB, "rev-parse", "HEAD").stdout.strip(), git(APP, "rev-parse", "HEAD").stdout.strip())

tmp = tempfile.mkdtemp()
ID = ["-c", "user.name=test", "-c", "user.email=test@example.invalid"]
try:
    kb_bare, ht_bare = os.path.join(tmp, "kb.git"), os.path.join(tmp, "ht.git")
    sh(["git", "clone", "-q", "--bare", "--no-local", REAL_KB, kb_bare])
    sh(["git", "clone", "-q", "--bare", "--no-local", APP, ht_bare])
    # 作業版の phone_import.py / pc.py を偽の hometraining に入れる（Actions は push 済みの物を使う）
    seed = os.path.join(tmp, "seed")
    sh(["git", "clone", "-q", ht_bare, seed])
    for f in ("phone_import.py", "pc.py", "regime_link.py"):
        shutil.copy2(os.path.join(APP, f), os.path.join(seed, f))
    git(seed, *ID, "commit", "-qam", "work copy", check=False)
    git(seed, "push", "-q")

    def checkout(run):
        """Actions の checkout と同じ（浅い clone）。名前は Actions の bot"""
        d = os.path.join(tmp, run)
        kb, ht = os.path.join(d, "kb"), os.path.join(d, "ht")
        sh(["git", "clone", "-q", "--depth", "1", "file:///" + kb_bare.replace(os.sep, "/"), kb])
        sh(["git", "clone", "-q", "--depth", "1", "file:///" + ht_bare.replace(os.sep, "/"), ht])
        for r in (kb, ht):
            git(r, "config", "user.name", "hometraining-import")
            git(r, "config", "user.email", "actions@example.invalid")
            git(r, "config", "core.autocrlf", "false")
        return kb, ht

    def run_ci(kb, ht, rec_dir):
        env = dict(os.environ, PYTHONIOENCODING="utf-8", TZ="Asia/Tokyo")
        cp = subprocess.run([sys.executable, os.path.join(ht, "phone_import.py"), "--src", rec_dir, "--kb", kb,
                             "--git", "--publish", "--tag-iphone", "--ci"],
                            cwd=os.path.dirname(kb), capture_output=True, text=True, encoding="utf-8", env=env)
        try:
            out = json.loads(cp.stdout)
        except Exception:
            out = {"raw": cp.stdout[-500:], "err": cp.stderr[-500:]}
        return cp.returncode, out

    def bare_file(bare, rel):
        return sh(["git", "--git-dir", bare, "show", "HEAD:" + rel.replace(os.sep, "/")]).stdout

    def count(bare):
        return int(sh(["git", "--git-dir", bare, "rev-list", "--count", "HEAD"]).stdout)

    rec_dir = os.path.join(tmp, "rec")
    os.makedirs(os.path.join(rec_dir, "train"))
    kb_n0, ht_n0 = count(kb_bare), count(ht_bare)
    hist0 = len(json.loads(bare_file(kb_bare, pi.DATA_REL))["history"])

    # 0) 置き場に何も無い：何もしない（publish は中身が同じなら書かない）
    kb, ht = checkout("r0")
    rc, out = run_ci(kb, ht, rec_dir)
    ok("空の置き場：終わりの値 0", rc == 0, str(out)[:300])
    ok("空の置き場：KB に commit しない", count(kb_bare) == kb_n0)
    ht_n_after0 = count(ht_bare)

    # 1) iPhone の回が1つ届く
    A = 1796122800000  # 2026-12-01 20:00 JST
    put(rec_dir, "train/2026/12/01/web-%d.json" % A, rec(A, "2026-12-01"))
    put(rec_dir, "train/2026/12/01/pc-%d.json" % (A + 5), {"schema": 1, "app": "hometraining", "ex": 5})
    kb, ht = checkout("r1")
    rc, out = run_ci(kb, ht, rec_dir)
    ok("1件：終わりの値 0", rc == 0, str(out)[:400])
    ok("1件：KB に commit 1つ・push 済み", count(kb_bare) == kb_n0 + 1 and out.get("git", {}).get("pushed"), str(out.get("git")))
    md = bare_file(kb_bare, pi.MD_REL)
    ok("見出しに iPhone の印", "### 2026-12-01（月）自宅（全身5種目）（アプリ自動記録・iPhone）" in md and md.count("### 2026-12-01") == 1)
    raw = subprocess.run(["git", "--git-dir", kb_bare, "show", "HEAD:" + pi.MD_REL.replace(os.sep, "/")],
                         capture_output=True).stdout  # バイトで見る（text だと CRLF が LF に見える）
    ok("md の改行は CRLF のまま（LF だけの行 0）", raw.count(b"\n") == raw.count(b"\r\n") > 0,
       "%d %d" % (raw.count(b"\n"), raw.count(b"\r\n")))
    st = sh(["git", "--git-dir", kb_bare, "-c", "core.quotepath=false", "show", "--numstat", "--format=", "HEAD"]).stdout
    adds = [l.split("\t") for l in st.splitlines() if l.strip()]
    ok("commit は 2ファイルだけ", len(adds) == 2, st)
    ok("md の差分は足した行だけ（消した行 0）",
       any(x[2].endswith("トレーニングログ_2026.md") and x[1] == "0" and int(x[0]) > 0 for x in adds), st)
    dj = json.loads(bare_file(kb_bare, pi.DATA_REL))
    ok("history +1", len(dj["history"]) == hist0 + 1 and dj["history"][-1]["startedAt"] == A)
    mj = json.loads(bare_file(ht_bare, "mobile_data.json"))
    ok("mobile_data を出し直して push", count(ht_bare) == ht_n_after0 + 1 and len(mj["history"]) == hist0 + 1, str(out.get("publish")))
    ok("mobile_data の時刻は日本時間の形", mj.get("publishedAt", "").startswith("20"), mj.get("publishedAt"))

    # 2) もう一度（定期の回）：二重に書かない
    kb, ht = checkout("r2")
    rc, out = run_ci(kb, ht, rec_dir)
    ok("二回目：終わりの値 0・何も足さない", rc == 0 and not out.get("imported"), str(out)[:300])
    ok("二回目：KB も hometraining も commit 増えない", count(kb_bare) == kb_n0 + 1 and count(ht_bare) == ht_n_after0 + 1)

    # 3) 先を越される：checkout の後、PC が KB と hometraining に push した
    B = 1796209200000  # 2026-12-02
    put(rec_dir, "train/2026/12/02/web-%d.json" % B, rec(B, "2026-12-02", name="サイドレイズ", kg=3, to=4))
    kb, ht = checkout("r3")
    pc_kb, pc_ht = os.path.join(tmp, "pc_kb"), os.path.join(tmp, "pc_ht")
    sh(["git", "clone", "-q", kb_bare, pc_kb])
    sh(["git", "clone", "-q", ht_bare, pc_ht])
    with io.open(os.path.join(pc_kb, "07_日次ログ", "ログ.md"), "a", encoding="utf-8", newline="") as f:
        f.write("\r\n- PC の別の書き込み（テスト）\r\n")
    git(pc_kb, *ID, "commit", "-qam", "PC auto-save")
    git(pc_kb, "push", "-q")
    io.open(os.path.join(pc_ht, "test_marker.txt"), "w").write("x")
    git(pc_ht, "add", "test_marker.txt")
    git(pc_ht, *ID, "commit", "-qm", "PC code")
    git(pc_ht, "push", "-q")
    rc, out = run_ci(kb, ht, rec_dir)
    ok("先を越されても：終わりの値 0", rc == 0, str(out)[:500])
    ok("先を越されても：取り込み直して push（2回目で）", out.get("tries") == 2 and out.get("git", {}).get("pushed"), str(out.get("git")))
    ok("先を越されても：publish も合わせ直して push", out.get("publish", {}).get("pushed") and out["publish"].get("tries") == 2, str(out.get("publish")))
    log = bare_file(kb_bare, os.path.join("07_日次ログ", "ログ.md"))
    md = bare_file(kb_bare, pi.MD_REL)
    ok("PC の書き込みは消えない", "PC の別の書き込み（テスト）" in log)
    ok("12-02 が1つ・12-01 が1つ", md.count("### 2026-12-02") == 1 and md.count("### 2026-12-01") == 1)
    mj = json.loads(bare_file(ht_bare, "mobile_data.json"))
    ok("mobile_data に 12-02 と目安サイドレイズ4", mj["history"][-1]["startedAt"] == B and mj["targets"].get("サイドレイズ") == 4)
    ok("hometraining の PC の commit も消えない", "x" == bare_file(ht_bare, "test_marker.txt"))

    # 4) 壊れた記録：終わりの値 1（Actions が赤になる）・ほかは取り込む
    put(rec_dir, "train/2026/12/03/web-1796295600000.json", {"app": "hometraining", "schema": 2, "session": {"startedAt": 1}})
    kb, ht = checkout("r4")
    rc, out = run_ci(kb, ht, rec_dir)
    ok("壊れた記録：終わりの値 1・errors に出る", rc == 1 and len(out.get("errors") or []) == 1, str(out)[:300])
finally:
    shutil.rmtree(tmp, ignore_errors=True)

ok("本物の KB・mobile_data は変わらない", all(digest(p) == before[p] for p in REAL))
ok("本物の KB・hometraining の HEAD は変わらない",
   real_heads == (git(REAL_KB, "rev-parse", "HEAD").stdout.strip(), git(APP, "rev-parse", "HEAD").stdout.strip()))
for n, g, e in results:
    print(("OK  " if g else "NG  ") + n + (("  [%s]" % e) if e and not g else ""))
print(json.dumps({"checks": len(results), "passed": sum(1 for _, g, _ in results if g)}))
sys.exit(0 if all(g for _, g, _ in results) else 1)
