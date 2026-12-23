#!/usr/bin/env python3
"""Apply only Git-object-locked upstream package trees before other build staging."""
import json, pathlib, subprocess, sys

def apply(root, lock_file):
    root = pathlib.Path(root).resolve()
    lock = json.loads(pathlib.Path(lock_file).read_text(encoding="utf-8"))
    def git(*args):
        return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()
    def run(*args):
        subprocess.check_call(["git", "-C", str(root), *args])
    if git("rev-parse", "HEAD") != lock["base"] or git("status", "--porcelain"):
        raise RuntimeError("Expected clean locked upstream checkout before package overlay")
    paths = [d["path"] for d in lock["dirs"]]
    if not paths or len(paths) != len(set(paths)) or any(not p.startswith("package/") or ".." in p.split("/") for p in paths):
        raise RuntimeError("Invalid package path scope")
    if subprocess.run(["git", "-C", str(root), "cat-file", "-e", lock["head"]+"^{commit}"],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode:
        run("fetch", "--depth=1", "https://github.com/immortalwrt/immortalwrt.git", lock["head"])
    for d in lock["dirs"]:
        for ref, key in [(lock["base"], "old"), (lock["head"], "new")]:
            if git("rev-parse",ref+":"+d["path"]) != d[key]:
                raise RuntimeError("Upstream tree mismatch: "+d["path"]+" "+key)
    run("restore", "--source="+lock["head"], "--staged", "--worktree", "--", *paths)
    tree = git("write-tree")
    for d in lock["dirs"]:
        if git("rev-parse",tree+":"+d["path"]) != d["new"]:
            raise RuntimeError("Staged tree mismatch: "+d["path"])
    changes = git("diff","--cached","--name-only").splitlines()
    if not changes or any(not any(p.startswith(d+"/") for d in paths) for p in changes) or git("diff","--name-only"):
        raise RuntimeError("Unexpected changes outside security package trees")
    run("diff","--cached","--check")
    print("SECURITY_SOURCE_LOCK PASS", tree, len(changes),"files",len(paths),"directories")
if __name__=="__main__":
    if len(sys.argv)!=3: raise SystemExit("usage: apply-security-source-lock.py upstream lock.json")
    apply(sys.argv[1],sys.argv[2])
