# -*- coding: utf-8 -*-
"""iPhone（ブラウザ・スマホ版）で終えたトレを KB へ取り込む。仕様＝Desktop\\リジーム\\連動_筋トレ.md §6

置き場＝非公開リポジトリ yamanezumi42/regime-records の train/YYYY/MM/DD/web-<開始ミリ秒>.json
（regime_link.js の RECORD_ON=true の時に置かれる schema 2＝記録の中身を全部持つ物）。

やる事（PC 版 pc.py の finish_session と同じ扱い）：
  1. KB の hometraining.json の history に、まだ無い回（startedAt で判定）を足す（日付・開始の順に並べる）
  2. トレーニングログ_2026.md の「## 記録」に日付ブロックを足す（行は iPhone が PC 版と同じ buildMdBlock で作った物。
     新しい順の並びを守る＝同じ日付以前の最初のブロックの上に入れる）
  3. 漸進（progs の to）を targets へ。ただし、その種目をもっと後の回でやっている時は上書きしない
何度流しても二重に書かない：history に同じ startedAt があれば飛ばす。md に同じブロックがもうあれば md は書かない。
置き場の pc-*.json（PC 版の要約）と schema 1（要約だけ）は読まない。

使い方：
  python phone_import.py            → 取り込む（KB の git は触らない）
  python phone_import.py --dry-run  → 何を足すかだけ出す
  python phone_import.py --git      → 取り込んだ後 KB を add→commit→push（PC 版の git_sync と同じ）
  --src <フォルダ>  置き場の代わりに手元のフォルダ（train/... を持つ）を読む（テスト用）
  --kb <フォルダ>   KB の代わり（テスト用・06_ツール・環境/hometraining.json と 04_日常・生活/トレーニングログ_2026.md を持つ）
  --publish        取り込んだ後、スマホ表示用の mobile_data.json を出し直して公開リポジトリへ push（pc.py の publish_mobile と同じ）。
                   初めは使わない（連動_筋トレ.md §6 決めてほしい事 3）
  --tag-iphone     KB の見出しを「（アプリ自動記録・iPhone）」にする。初めは使わない（同 4）
  --ci             GitHub Actions 用（regime-records の .github/workflows/train_import.yml から流す）。
                   --src に置き場の checkout、--kb に KB の checkout を渡す。push が先を越されたら
                   最新に合わせて（fetch → reset --hard）取り込み直す（3回まで）。--publish は取り込みが無くても流す
                   （中身が同じなら書かない）。push できなければ終わりの値を 2 にする。
                   ⚠️ reset --hard を使うので、PC の作業版では使わない。
鍵：このスクリプトは鍵を持たない。置き場は PC の gh（GitHub CLI）のログインで読む（Actions では checkout の鍵）。
"""
import argparse
import base64
import io
import json
import os
import re
import subprocess
import sys

APP_DIR = os.path.dirname(os.path.abspath(__file__))
KB_DIR = r"C:\Users\PC_User\Desktop\Claude\knowledge-base"
REPO = "yamanezumi42/regime-records"
DATA_REL = os.path.join("06_ツール・環境", "hometraining.json")
MD_REL = os.path.join("04_日常・生活", "トレーニングログ_2026.md")
MD_ANCHOR_RE = re.compile(r"(?m)^## 記録.*$")       # pc.py と同じ
HEAD_RE = re.compile(r"(?m)^### (\d{4}-\d{2}-\d{2})")
NEXT_H2_RE = re.compile(r"(?m)^## ")
FILE_RE = re.compile(r"^train/\d{4}/\d{2}/\d{2}/web-(\d+)\.json$")
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


# ---------- 置き場（gh） ----------
class GhSource:
    def __init__(self, repo=REPO):
        self.repo = repo

    def _gh(self, args, timeout=60):
        cp = subprocess.run(["gh", "api"] + args, capture_output=True, text=True, encoding="utf-8",
                            errors="replace", timeout=timeout, creationflags=NOWIN)
        if cp.returncode != 0:
            raise RuntimeError("gh api %s: %s" % (args[0], (cp.stderr or cp.stdout or "")[-300:]))
        return cp.stdout

    def list(self):
        out = self._gh(["repos/%s/git/trees/HEAD?recursive=1" % self.repo,
                        "--jq", '.tree[] | select(.type=="blob") | .path'])
        return [l.strip() for l in out.splitlines() if l.strip().startswith("train/")]

    def get(self, path):
        out = self._gh(["repos/%s/contents/%s" % (self.repo, path), "--jq", ".content"])
        return json.loads(base64.b64decode(out.strip()).decode("utf-8"))


class DirSource:
    """テスト用：手元のフォルダを置き場の代わりに読む"""
    def __init__(self, root):
        self.root = root

    def list(self):
        out = []
        for dp, _, fs in os.walk(os.path.join(self.root, "train")):
            for f in fs:
                out.append(os.path.relpath(os.path.join(dp, f), self.root).replace(os.sep, "/"))
        return sorted(out)

    def get(self, path):
        with io.open(os.path.join(self.root, path), "r", encoding="utf-8") as f:
            return json.load(f)


# ---------- 中身の確かめ ----------
def check_record(j, started):
    """schema 2 の形か。だめなら理由の文字列、良ければ None"""
    if not isinstance(j, dict) or j.get("app") != "hometraining":
        return "app が違う"
    if j.get("schema") != 2 or not isinstance(j.get("session"), dict):
        return "中身なし（要約だけ）"
    s = j["session"]
    if s.get("startedAt") != started or not s.get("finished") or not isinstance(s.get("exercises"), list):
        return "session の形が違う"
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", str(s.get("date") or "")):
        return "date が無い"
    md = j.get("md")
    if not isinstance(md, str) or not md.startswith("### %s" % s["date"]):
        return "md が無い"
    if not isinstance(j.get("progs"), list):
        return "progs が無い"
    return None


# ---------- md ----------
def insert_md(text, block):
    """「## 記録」の中で、新しい順を守る位置に block を入れた文字列を返す。同じブロックがもうあれば text のまま"""
    block = block.rstrip() + "\n"
    if block.rstrip() in text:
        return text, False
    m = MD_ANCHOR_RE.search(text)
    if not m:
        return text.rstrip() + "\n\n" + block, True
    date = HEAD_RE.match(block).group(1)
    nh = NEXT_H2_RE.search(text, m.end())
    end = nh.start() if nh else len(text)
    for h in HEAD_RE.finditer(text, m.end(), end):
        if h.group(1) <= date:
            i = h.start()
            return text[:i] + block + "\n" + text[i:], True
    # 全部より古い：記録の終わりに
    head = text[:end].rstrip("\n")
    tail = text[end:]
    return head + "\n\n" + block + ("\n" + tail if tail else ""), True


# ---------- 本体 ----------
def _has_ex(sess, name):
    for e in sess.get("exercises") or []:
        if e.get("name") == name and not e.get("wu") and any(r for r in (e.get("records") or [])):
            return True
    return False


TAG_PC = "（アプリ自動記録）"
TAG_IPHONE = "（アプリ自動記録・iPhone）"


def tag_md(md):
    """見出しの1行目だけ「（アプリ自動記録）」→「（アプリ自動記録・iPhone）」"""
    head, sep, rest = md.partition("\n")
    if TAG_PC in head:
        head = head.replace(TAG_PC, TAG_IPHONE, 1)
    return head + sep + rest


def run(src, kb_dir=KB_DIR, dry=False, tag_iphone=False):
    data_path = os.path.join(kb_dir, DATA_REL)
    md_path = os.path.join(kb_dir, MD_REL)
    with io.open(data_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data.get("history"), list):
        return {"ok": False, "error": "hometraining.json に history が無い"}
    with io.open(md_path, "rb") as f:
        crlf = b"\r\n" in f.read()  # 改行の形を保つ（KB の md は CRLF で入っている。Linux の Actions でも LF にしない）
    with io.open(md_path, "r", encoding="utf-8") as f:
        md = f.read()
    hist = data["history"]
    known = set(s.get("startedAt") for s in hist)
    res = {"ok": True, "imported": [], "skipped": [], "errors": [], "md_only_skipped": []}

    cands = []
    for p in src.list():
        m = FILE_RE.match(p)
        if not m:
            continue  # pc-*.json（PC 版の要約）など
        st = int(m.group(1))
        if st in known:
            res["skipped"].append(p)
            continue
        cands.append((st, p))
    cands.sort()

    targets = dict(data.get("targets") or {})
    md_new, changed = md, False
    for st, p in cands:
        try:
            j = src.get(p)
        except Exception as e:
            res["errors"].append({"path": p, "error": repr(e)[:200]})
            continue
        why = check_record(j, st)
        if why == "中身なし（要約だけ）":
            res["skipped"].append(p)  # 送りが切の時の要約（リジーム用）
            continue
        if why:
            res["errors"].append({"path": p, "error": why})
            continue
        sess = dict(j["session"])
        sess["finished"] = True
        block = tag_md(j["md"]) if tag_iphone else j["md"]
        if tag_iphone and j["md"].rstrip() in md_new:
            block = j["md"]  # 前に印なしで書いた回は、そのまま（二重に書かない）
        md_new, wrote = insert_md(md_new, block)
        if not wrote:
            res["md_only_skipped"].append(p)
        # 漸進：もっと後の回でその種目をやっていなければ
        for pr in j["progs"]:
            name, to = pr.get("name"), pr.get("to")
            if not name or not isinstance(to, (int, float)):
                continue
            later = any(h.get("startedAt", 0) > st and _has_ex(h, name) for h in hist)
            if not later:
                targets[name] = to
        hist.append(sess)
        hist.sort(key=lambda s: (str(s.get("date") or ""), s.get("startedAt") or 0))
        known.add(st)
        changed = True
        res["imported"].append({"path": p, "date": sess.get("date"), "label": sess.get("label"),
                                "progs": ["%s %s→%s" % (x.get("name"), x.get("kg"), x.get("to")) for x in j["progs"]
                                          if x.get("to") != x.get("kg")]})
    if not changed or dry:
        res["dry"] = dry
        return res
    data["history"] = hist
    data["targets"] = targets
    # md を先に（md は同じブロックの有無で二重を防げる）→ json（history が「取り込み済み」の印）
    if md_new != md:
        tmp = md_path + ".tmp"
        with io.open(tmp, "w", encoding="utf-8", newline="\r\n" if crlf else "\n") as f:
            f.write(md_new)
        os.replace(tmp, md_path)
    tmp = data_path + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, data_path)
    return res


def _git(repo, args, timeout=60):
    cp = subprocess.run(["git", "-C", repo] + args, capture_output=True, text=True, encoding="utf-8",
                        errors="replace", timeout=timeout, creationflags=NOWIN)
    return cp.returncode, (cp.stdout or "") + (cp.stderr or "")


def reset_to_remote(repo):
    """Actions 用：先を越された時、手元の取り込みを捨てて置き場の最新に合わせる（PC の作業版では使わない）"""
    rc, br = _git(repo, ["rev-parse", "--abbrev-ref", "HEAD"])
    rc, out = _git(repo, ["fetch", "origin", br.strip()], timeout=120)
    if rc != 0:
        return False, out[-300:]
    rc, out = _git(repo, ["reset", "--hard", "FETCH_HEAD"])
    return rc == 0, out[-300:]


def git_sync(kb_dir, message):
    """pc.py の git_sync と同じ：add → commit → push（push 失敗でも commit は残す）"""
    def g(args, timeout=60):
        return _git(kb_dir, args, timeout)
    g(["add", "--", DATA_REL, MD_REL])
    rc, _ = g(["diff", "--cached", "--quiet"])
    if rc == 0:
        return {"ok": True, "committed": False}
    rc, out = g(["commit", "-m", message])
    if rc != 0:
        return {"ok": False, "stage": "commit", "error": out[-400:]}
    rc, out = g(["push"], timeout=90)
    r = {"ok": True, "committed": True, "pushed": rc == 0}
    if rc != 0:
        r["error"] = out[-300:]
    return r


def publish(kb_dir, **kw):
    """pc.py の publish_mobile を、KB（kb_dir）の正本で流す"""
    try:
        import webview  # noqa: F401  PC では本物（窓は開かない）
    except ImportError:
        import types  # Actions（Linux）では pywebview を入れない＝publish_mobile は窓を使わないので空の物で足りる
        sys.modules["webview"] = types.ModuleType("webview")
    if APP_DIR not in sys.path:
        sys.path.insert(0, APP_DIR)
    import pc  # pc は読み込み時に作業フォルダを APP_DIR へ移す（main で道を絶対にしてある）
    api = pc.Api(data_path=os.path.join(kb_dir, DATA_REL), md_path=os.path.join(kb_dir, MD_REL), repo_dir=kb_dir, **kw)
    return api.publish_mobile()


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--src")
    ap.add_argument("--kb", default=KB_DIR)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--git", action="store_true")
    ap.add_argument("--publish", action="store_true")
    ap.add_argument("--tag-iphone", action="store_true")
    ap.add_argument("--ci", action="store_true")
    a = ap.parse_args(argv)
    a.kb = os.path.abspath(a.kb)
    if a.src:
        a.src = os.path.abspath(a.src)
    src = DirSource(a.src) if a.src else GhSource()
    sys.stdout.reconfigure(encoding="utf-8")
    if a.ci:
        res = run_ci(a, src)
        print(json.dumps(res, ensure_ascii=False, indent=1))
        if not res.get("ok") or res.get("errors"):
            return 1
        if (res.get("git") or {}).get("pushed") is False or (res.get("publish") or {}).get("pushed") is False:
            return 2
        return 0
    try:
        res = run(src, a.kb, a.dry_run, a.tag_iphone)
    except Exception as e:
        res = {"ok": False, "error": repr(e)[:300]}
    if a.git and res.get("imported") and not a.dry_run:
        res["git"] = git_sync(a.kb, commit_message(res["imported"]))
    if a.publish and res.get("imported") and not a.dry_run:
        try:
            res["publish"] = publish(a.kb)
        except Exception as e:
            res["publish"] = {"ok": False, "error": repr(e)[:300]}
    print(json.dumps(res, ensure_ascii=False, indent=1))
    return 0 if res.get("ok") and not res.get("errors") else 1


def commit_message(imported):
    return "トレ記録 %s（iPhone・取り込み%d件）" % (" ".join("%s %s" % (i["date"], i["label"]) for i in imported),
                                              len(imported))


def run_ci(a, src, tries=3):
    """Actions 用。KB：取り込み→commit→push。先を越されたら最新に合わせて取り込み直す。
    publish（--publish）：取り込みが無くても流す（中身が同じなら書かない）。先を越されたら同じく合わせ直す"""
    res = {"ok": False, "error": "未実行"}
    for n in range(tries):
        try:
            res = run(src, a.kb, False, a.tag_iphone)
        except Exception as e:
            res = {"ok": False, "error": repr(e)[:300]}
        res["tries"] = n + 1
        if not res.get("ok") or not res.get("imported"):
            break
        res["git"] = git_sync(a.kb, commit_message(res["imported"]))
        if res["git"].get("pushed") or not res["git"].get("ok"):
            break
        ok_, out = reset_to_remote(a.kb)
        if not ok_:
            res["git"]["reset_error"] = out
            break
    if a.publish and res.get("ok") and (res.get("git") or {}).get("pushed") is not False:
        for n in range(tries):
            try:
                p = publish(a.kb)
            except Exception as e:
                p = {"ok": False, "error": repr(e)[:300]}
            p["tries"] = n + 1
            res["publish"] = p
            if not p.get("ok") or p.get("pushed") is not False:
                break
            ok_, out = reset_to_remote(APP_DIR)
            if not ok_:
                p["reset_error"] = out
                break
    return res


if __name__ == "__main__":
    sys.exit(main())
