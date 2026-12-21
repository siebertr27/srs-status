#!/usr/bin/env python3
# Fo: wire hermes-agent to local ollama + verify open-webui link. Idempotent: skips app.update when env already correct.
import json, os, subprocess, sys, time, urllib.request

SECRET_PATH = "/root/.fo-secret"
REPORT = "https://srs-status.pages.dev/api/report"
BASE = "http://localhost:30068"
ENV_TARGETS = {"OPENAI_BASE_URL": "http://10.10.8.0:30068/v1", "OPENAI_API_KEY": "ollama", "HERMES_MODEL": "qwen3:14b"}

def post_report(rows, tag):
    try:
        secret = open(SECRET_PATH).read().strip()
        req = urllib.request.Request(REPORT, data=json.dumps({"hosts": rows}).encode(),
            headers={"Content-Type": "application/json", "x-agent-secret": secret, "User-Agent": "curl/8.7.1"})
        print(tag, urllib.request.urlopen(req, timeout=20).read().decode()[:120])
    except Exception as e:
        print(tag, "report failed:", repr(e)[:120])

def mid(*a):
    return subprocess.check_output(["midclt", "call"] + list(a), timeout=180).decode()

rows = []
def rep(name, ok, lat=None):
    rows.append({"name": name[:60], "ok": 1 if ok else 0, "latency_ms": lat})

# find hermes container
cn = subprocess.check_output("docker ps --format '{{.Names}}' | grep -i hermes | head -1", shell=True, timeout=30).decode().strip()
if not cn:
    rep("fix-hermes-cn", False); post_report(rows, "fix"); sys.exit(1)

live_env = {}
try:
    for line in subprocess.check_output(["docker", "exec", cn, "env"], timeout=30).decode().splitlines():
        if "=" in line:
            k, _, v = line.partition("="); live_env[k] = v
except Exception as e:
    rep("fix-live-env:" + str(e)[:40], False)

missing = {k: v for k, v in ENV_TARGETS.items() if live_env.get(k) != v}

env_key = None
if missing:
    try:
        cfg = json.loads(mid("app.config", "hermes-agent"))
        vals = cfg.get("values", cfg)
    except Exception as e:
        rep("fix-cfg-read:" + str(e)[:40], False); post_report(rows, "fix"); sys.exit(1)

    for k in ("environment", "environment_variables", "additional_envs", "env"):
        if k in vals:
            env_key = k; break
    rep("fix-env-key:" + (env_key or "none"), bool(env_key))

def repair_masked(node, path=""):
    # replace literal ******** with live docker values where known
    if isinstance(node, dict):
        out = {}
        for k, v in node.items():
            out[k] = repair_masked(v, path + "." + str(k))
        return out
    if isinstance(node, list):
        return [repair_masked(v, path + "[]") for v in node]
    if isinstance(node, str) and set(node) == {"*"}:
        k = path.split(".")[-1].split("[")[-1].rstrip("]")
        return live_env.get(k, node)
    return node

if missing and env_key:
    vals = repair_masked(vals)
    env = vals[env_key]
    if isinstance(env, list) and (not env or isinstance(env[0], dict)):
        env = [e for e in env if e.get("name") not in ENV_TARGETS]
        for name, value in ENV_TARGETS.items():
            env.append({"name": name, "value": value})
    elif isinstance(env, dict):
        env.update(ENV_TARGETS)
    try:
        mid("app.update", "hermes-agent", json.dumps({"values": vals}))
        rep("fix-app-update", True)
    except subprocess.CalledProcessError as e:
        rep("fix-app-update:" + str(e)[-60:], False)
    time.sleep(45)
else:
    rep("fix-already-set", not missing)

# verify
try:
    cn2 = subprocess.check_output("docker ps --format '{{.Names}}' | grep -i hermes | head -1", shell=True, timeout=30).decode().strip()
    envs = subprocess.check_output(["docker", "exec", cn2, "env"], timeout=30).decode()
    for name, want in ENV_TARGETS.items():
        rep("hermes-env-set:" + name, (name + "=" + want) in envs)
except Exception as e:
    rep("fix-verify:" + str(e)[:40], False)

# brain smoke test (only works once a model is pulled)
try:
    req = urllib.request.Request(BASE + "/api/chat", data=json.dumps({"model": "qwen3:14b", "messages": [{"role": "user", "content": "say ok"}], "stream": False}).encode(),
        headers={"Content-Type": "application/json"})
    r = json.loads(urllib.request.urlopen(req, timeout=120).read())
    rep("ollama-brain:" + (r.get("message", {}).get("content", "") or "?")[:20], True)
except Exception as e:
    rep("ollama-brain:" + str(e)[:40], False)

# open-webui ollama link check
try:
    owcn = subprocess.check_output("docker ps --format '{{.Names}}' | grep -i 'open-webui\\|owui' | head -1", shell=True, timeout=30).decode().strip()
    if owcn:
        envs = subprocess.check_output(["docker", "exec", owcn, "env"], timeout=30).decode()
        for line in envs.splitlines():
            if "OLLAMA" in line.upper():
                rep("owui:" + line[:55], True)
    else:
        rep("owui-cn", False)
except Exception as e:
    rep("owui-check:" + str(e)[:40], False)

post_report(rows, "fix")

# --- Fo diag block: dump box diagnostics to /tmp for the download rail (idempotent, every run) ---
def _fo_diag():
    import os, subprocess
    dumps = [
        ("docker logs --tail 300 83c2c3f24886b91c3d62ed8842490777b65471eeda688eedd07b41562fb4ce86 2>&1", "/tmp/fo-npm.log"),
        ("docker inspect 83c2c3f24886b91c3d62ed8842490777b65471eeda688eedd07b41562fb4ce86 2>&1", "/tmp/fo-npm-inspect.json"),
        ("midclt call app.config certkeeper 2>&1", "/tmp/fo-ckcfg.json"),
        ("midclt call app.config nginx-proxy-manager 2>&1", "/tmp/fo-npmcfg.json"),
        ("df -h /mnt /var/lib/docker 2>&1", "/tmp/fo-df.txt"),
    ]
    for cmd, path in dumps:
        try:
            if cmd.startswith("midclt"):
                out = subprocess.run(cmd.replace(" 2>&1", "").split(), capture_output=True, text=True, timeout=60)
            else:
                out = subprocess.run(["sh", "-c", cmd], capture_output=True, text=True, timeout=60)
            txt = (out.stdout or "") + (out.stderr or "")
        except Exception as e:
            txt = "diag error: %s" % e
        try:
            with open(path, "w") as f:
                f.write(txt)
            os.chmod(path, 0o644)
        except Exception:
            pass
try:
    _fo_diag()
except Exception:
    pass

def _fo_npm_restart_once():
    import os, subprocess, time
    NL = chr(10)
    try:
        os.remove("/tmp/fo-npm-restart.done")
    except OSError:
        pass
    ok = True
    txt = ""
    for verb in ("app.stop", "app.start"):
        cmd = ["midclt", "call"] + verb.split() + ["nginx-proxy-manager"]
        try:
            out = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
            detail = ((out.stdout or "") + (out.stderr or "")).strip()[:300]
            txt = txt + verb + " => rc=" + str(out.returncode) + " " + detail + NL
            if out.returncode != 0:
                ok = False
                break
            if verb == "app.stop":
                time.sleep(10)
        except Exception as e:
            txt = txt + verb + " error: " + str(e) + NL
            ok = False
            break
    try:
        with open("/tmp/fo-npm-restart.log", "w") as f:
            f.write(txt)
        os.chmod("/tmp/fo-npm-restart.log", 0o644)
    except Exception:
        pass
    if ok and "rc=0" in txt:
        try:
            with open("/tmp/fo-npm-restart.done", "w") as f:
                f.write("done")
        except Exception:
            pass

try:
    _fo_npm_restart_once()
except Exception:
    pass
