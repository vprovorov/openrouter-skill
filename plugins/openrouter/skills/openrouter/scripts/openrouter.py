#!/usr/bin/env python3
"""openrouter.py: one CLI for every kind of OpenRouter generation.

Images, video, speech (TTS), transcription (STT), music, chat with attachments,
embeddings, and raw calls to any OpenRouter endpoint. Standard library only.

Media tasks (image, video, speech, transcription, music) choose their model from
*families*: a family is a regex over model ids. Among the matches in OpenRouter's
live catalog, the highest version number in the id wins and the release date
breaks ties ("rank": "created" on a family, and latest:VENDOR, rank by release
date alone). The catalog is cached for 6 hours, so a new release is picked up on
the first run after the cache expires; the skill's own files never change.
chat (openrouter/auto) and embed have fixed defaults in config.json.

The OpenRouter key is sent only to the OpenRouter API origin and its regional
subdomains, never to other hosts, and is dropped when a redirect leaves them.

API key lookup (first hit wins):
  1. --key-file PATH
  2. OPENROUTER_API_KEY environment variable
  3. .env / openrouter_key.txt in the current folder
  4. the companion "openrouter-key" skill: a tiny skill that holds only key.env (or .env)
     file, made by `setup-key`. It lives apart from this skill, so updating
     this skill never loses the key (used in claude.ai chats, which have no
     secret store).
  5. none: requests go out without an Authorization header, so a network
     secret (for example a Claude cloud environment's secret for
     openrouter.ai) can attach the key on the way out.

Preferences (first hit wins, per setting):
  CLI flags > OPENROUTER_<TASK>_MODEL env vars > user config file >
  built-in config.json next to this script.
User config file: $OPENROUTER_SKILL_CONFIG, ~/.config/openrouter-skill/config.json,
or ./openrouter.config.json. It only needs the keys you want to change.

Spending: every paid command prints an ESTIMATE before it sends (where the
catalog has a price) and is refused when it would pass the spend cap
(--max-usd, OPENROUTER_MAX_USD, or "spend" in the config). With --run NAME
(or OPENROUTER_RUN) the cap covers every call of that run together. Actual
costs go to a ledger (~/.cache/openrouter-skill/ledger.jsonl); see `spend`.

Run `openrouter.py --help` or `openrouter.py <command> --help`.
"""
import argparse, base64, json, mimetypes, os, re, shutil, struct, subprocess, sys, time, urllib.error, urllib.request
from pathlib import Path
from urllib.parse import urlsplit

VERSION = "1.4.0"
API = os.environ.get("OPENROUTER_API_ORIGIN", "https://openrouter.ai").rstrip("/") + "/api/v1"
HERE = Path(__file__).resolve().parent
SKILL_DIR = HERE.parent
CACHE_DIR = Path(os.environ.get("OPENROUTER_SKILL_CACHE", Path.home() / ".cache" / "openrouter-skill"))
CATALOG_TTL = 6 * 3600
CATALOGS = {
    "image": "/images/models",
    "video": "/videos/models",
    "tts":   "/audio/speech/models",
    "stt":   "/audio/transcriptions/models",
    "chat":  "/models",
    "embed": "/embeddings/models",
}
TASK_CATALOG = {"image": "image", "video": "video", "tts": "tts", "transcribe": "stt",
                "music": "chat", "chat": "chat", "embed": "embed", "batch_image": "image"}
APP_HEADERS = {"HTTP-Referer": "https://github.com/topics/claude-skills", "X-Title": "openrouter-skill"}


def note(msg):  print(msg, file=sys.stderr)
def die(msg, code=1):
    print(f"ERROR: {msg}", file=sys.stderr); sys.exit(code)


# ---------------------------------------------------------------- config

def _deep_merge(a, b):
    out = dict(a)
    for k, v in (b or {}).items():
        out[k] = _deep_merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out

def user_config_paths():
    paths = []
    if os.environ.get("OPENROUTER_SKILL_CONFIG"): paths.append(Path(os.environ["OPENROUTER_SKILL_CONFIG"]))
    paths += [Path.home() / ".config" / "openrouter-skill" / "config.json", Path.cwd() / "openrouter.config.json"]
    return paths

def load_config():
    try: cfg = json.loads((SKILL_DIR / "config.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e: die(f"cannot read built-in config.json: {e}")
    for p in user_config_paths():
        if p.is_file():
            try: user = json.loads(p.read_text(encoding="utf-8"))
            except ValueError as e: die(f"{p} is not valid JSON: {e}")
            for task, t in (user.get("tasks") or {}).items():  # a user's family replaces a built-in pin and vice versa
                base = cfg.setdefault("tasks", {}).setdefault(task, {})
                if "family" in t: base.pop("model", None)
                if "model" in t: base.pop("family", None)
            cfg = _deep_merge(cfg, user)
            cfg.setdefault("_sources", []).append(str(p))
    for task in list(cfg.get("tasks", {})):
        env = os.environ.get(f"OPENROUTER_{task.upper()}_MODEL")
        if env:
            cfg["tasks"][task] = dict(cfg["tasks"][task])
            cfg["tasks"][task].pop("family", None); cfg["tasks"][task].pop("model", None)
            cfg["tasks"][task]["spec"] = env
    return cfg


# ---------------------------------------------------------------- auth & http

def _read_kv(path, var="OPENROUTER_API_KEY"):
    try: return _parse_kv(Path(path).read_text(encoding="utf-8"), var)
    except OSError: return None

def _parse_kv(text, var="OPENROUTER_API_KEY"):
    lines = text.splitlines()
    for line in lines:
        line = line.strip()
        if line.startswith("export "): line = line[7:]
        if "=" in line and not line.startswith("#"):
            k, v = line.split("=", 1)
            if k.strip() == var and v.strip(): return v.strip().strip('"').strip("'")
    plain = [l.strip() for l in lines if l.strip() and not l.strip().startswith("#")]
    return plain[0] if len(plain) == 1 and "=" not in plain[0] else None

def find_key(key_file=None):
    if key_file:
        v = _read_kv(key_file)
        if not v: die(f"no key found in {key_file}")
        return v, f"file {key_file}"
    v = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if v: return v, "OPENROUTER_API_KEY env var"
    for name in (".env", "openrouter_key.txt", ".openrouter_key"):
        p = Path.cwd() / name
        if p.is_file():
            v = _read_kv(p)
            if v: return v, f"./{name}"
    for p in key_skill_files():
        v = _read_kv(p)
        if v: return v, f"openrouter-key skill ({p})"
    return None, "none (relying on a network secret to add it)"

KEY_SKILL = "openrouter-key"
KEY_FILES = ("key.env", ".env")

def key_skill_dirs():
    """Where the companion openrouter-key skill can be mounted. Claude surfaces put
    skills in different roots (/mnt/skills/user, /mnt/skills/plugins, ~/.claude/skills,
    ...), so look next to this skill and in every known root."""
    seen, out = set(), []
    roots = [SKILL_DIR.parent]
    if os.environ.get("OPENROUTER_KEY_SKILL_DIR"): out.append(Path(os.environ["OPENROUTER_KEY_SKILL_DIR"]))
    for base in (Path("/mnt/skills"), Path.home() / ".claude" / "skills"):
        if base.is_dir():
            roots.append(base)
            try: roots += [d for d in base.iterdir() if d.is_dir()]
            except OSError: pass
    out += [r / KEY_SKILL for r in roots]
    res = []
    for d in out:
        try: k = d.resolve()
        except OSError: continue
        if k not in seen and d.is_dir(): seen.add(k); res.append(d)
    return res

def key_skill_files():
    return [d / n for d in key_skill_dirs() for n in KEY_FILES if (d / n).is_file()]

DEFAULT_PORT = {"http": 80, "https": 443}

def _origin(url):
    u = urlsplit(url)
    scheme = u.scheme.lower()
    return scheme, (u.hostname or "").lower(), u.port or DEFAULT_PORT.get(scheme)

def is_openrouter_url(url):
    """True only for the OpenRouter API origin (same scheme, host and port) and its
    subdomains, such as the regional hosts video jobs return. Compares the parsed
    URL, so look-alikes (openrouter.ai.evil.com, evil.com/openrouter.ai,
    openrouter.ai@evil.com) do not pass."""
    try:
        scheme, host, port = _origin(url)
        a_scheme, a_host, a_port = _origin(API)
    except ValueError:
        return False
    if not host or scheme != a_scheme or port != a_port: return False
    return host == a_host or host.endswith("." + a_host)

class _KeySafeRedirect(urllib.request.HTTPRedirectHandler):
    """urllib copies every header, Authorization included, onto a redirect, even to
    another host. Drop the key when a redirect leaves OpenRouter (for example a
    302 to a signed storage URL)."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None and not is_openrouter_url(new.full_url):
            for k in [k for k in new.headers if k.lower() == "authorization"]: del new.headers[k]
        return new

OPENER = urllib.request.build_opener(_KeySafeRedirect)

class Http:
    def __init__(self, key):
        self.key = key
        self.last_headers = {}
        self.opener = OPENER

    def headers(self, extra=None, auth=True):
        h = dict(APP_HEADERS)
        if auth and self.key: h["Authorization"] = f"Bearer {self.key}"
        h.update(extra or {})
        return h

    def request(self, method, url, body=None, headers=None, auth=True, timeout=600, stream=False):
        if not url.startswith(("http://", "https://")): url = API + url
        if auth and not is_openrouter_url(url):  # the key only ever goes to OpenRouter
            if self.key: note(f"NOTE: not sending the OpenRouter key to {urlsplit(url).hostname} (not an OpenRouter host).")
            auth = False
        data = None
        hdrs = self.headers(headers, auth)
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            hdrs.setdefault("Content-Type", "application/json")
        req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
        try:
            resp = self.opener.open(req, timeout=timeout)
        except urllib.error.HTTPError as e:
            text = e.read().decode("utf-8", "replace")[:2000]
            hint = ""
            if e.code == 401:
                hint = ("\nHINT: OpenRouter did not receive a valid key. Set OPENROUTER_API_KEY, put it in a "
                        ".env file, or add a network secret for openrouter.ai and *.openrouter.ai "
                        "(header Authorization, prefix Bearer). Run `openrouter.py doctor` to check.")
            elif e.code == 402:
                hint = "\nHINT: the account is out of credits for this request."
            die(f"HTTP {e.code} from {url}\n{text}{hint}")
        except urllib.error.URLError as e:
            die(f"cannot reach {url}: {e.reason}")
        self.last_headers = resp.headers
        return resp if stream else resp.read()

    def json(self, method, url, body=None, **kw):
        raw = self.request(method, url, body, **kw)
        try: return json.loads(raw)
        except ValueError: die(f"expected JSON from {url}, got: {raw[:300]!r}")


# ---------------------------------------------------------------- catalog & model resolution

def catalog(http, name, refresh=False):
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    f = CACHE_DIR / f"catalog_{name}.json"
    if not refresh and f.is_file() and time.time() - f.stat().st_mtime < CATALOG_TTL:
        try: return json.loads(f.read_text())
        except ValueError: pass
    data = http.json("GET", CATALOGS[name], auth=False, timeout=60)
    models = data.get("data", data) if isinstance(data, dict) else data
    f.write_text(json.dumps(models))
    return models

def _state():
    f = CACHE_DIR / "resolved.json"
    try: return json.loads(f.read_text())
    except (OSError, ValueError): return {}

def _save_state(s):
    try: CACHE_DIR.mkdir(parents=True, exist_ok=True); (CACHE_DIR / "resolved.json").write_text(json.dumps(s, indent=1))
    except OSError: pass

def version_of(model_id):
    """Numbers in the model name, e.g. 'google/gemini-3.1-flash-tts' -> (3, 1). Long date-like
    numbers are ignored so a dated snapshot does not outrank a newer version."""
    name = model_id.split("/", 1)[-1]
    return tuple(int(n) for n in re.findall(r"\d+", name) if len(n) < 6)

def rank_key(m, rank="version"):
    created = m.get("created") or 0
    return (created, m["id"]) if rank == "created" else (version_of(m["id"]), created, m["id"])

def resolve_family(http, cfg, fam_name, cat_name, refresh=False):
    fam = cfg.get("families", {}).get(fam_name)
    if not fam: die(f"unknown family '{fam_name}'. Known: {', '.join(sorted(cfg.get('families', {})))}")
    rx = re.compile(fam["match"])
    cat = fam.get("catalog", cat_name)
    hits = [m for m in catalog(http, cat, refresh) if ":" not in m["id"] and rx.search(m["id"])]
    if not hits: die(f"family '{fam_name}' ({fam['match']}) matches no model in the {cat} catalog")
    best = max(hits, key=lambda m: rank_key(m, fam.get("rank", "version")))
    st = _state(); prev = st.get(fam_name)
    if prev and prev != best["id"]:
        note(f"UPDATE: family '{fam_name}' now resolves to {best['id']} (was {prev}).")
    if prev != best["id"]: st[fam_name] = best["id"]; _save_state(st)
    return best["id"]

def resolve_latest(http, vendor, cat_name, refresh=False):
    hits = [m for m in catalog(http, cat_name, refresh) if ":" not in m["id"] and m["id"].startswith(vendor.rstrip("/") + "/")]
    if not hits: die(f"no {cat_name} model from vendor '{vendor}'")
    return max(hits, key=lambda m: rank_key(m, "created"))["id"]

def resolve_model(http, cfg, task, override=None, refresh=False):
    """override / task config -> exact model id. Accepts an exact id, 'family:NAME', a bare family
    name, or 'latest:VENDOR' (newest model from that vendor in the task's catalog)."""
    cat = TASK_CATALOG[task]
    tcfg = cfg.get("tasks", {}).get(task, {})
    spec = override or tcfg.get("spec") or tcfg.get("model") or (f"family:{tcfg['family']}" if tcfg.get("family") else None)
    if not spec: die(f"no model configured for task '{task}'; pass --model")
    if spec.startswith("family:"): return resolve_family(http, cfg, spec[7:], cat, refresh)
    if spec.startswith("latest:"): return resolve_latest(http, spec[7:], cat, refresh)
    if spec in cfg.get("families", {}): return resolve_family(http, cfg, spec, cat, refresh)
    return spec

def model_record(http, cat, model_id):
    for m in catalog(http, cat):
        if m["id"] == model_id: return m
    return None


# ---------------------------------------------------------------- spending: estimate, cap, ledger

def ledger_path():
    return Path(os.environ.get("OPENROUTER_LEDGER") or (CACHE_DIR / "ledger.jsonl"))

# Output tokens per image for token-priced image models (Google publishes 1120 for a 1K image;
# 2K and 4K follow Gemini image models' published counts). The model also bills its thinking
# tokens, so estimates add TOKEN_OVERHEAD (measured: Nano Banana 2.1 at 1K, 1120 image tokens
# plus about 1100 thinking tokens, $0.042). Once the ledger has a real cost for a model and
# resolution, that is used instead.
IMAGE_TOKENS = {"0.5K": 560, "512": 560, "1K": 1120, "2K": 1680, "4K": 2520, "8K": 5040}
TOKEN_OVERHEAD = 1.3

class Spend:
    """Per-invocation spend state: the cap, the run it counts against, and what was recorded."""
    def __init__(self):
        self.cmd = self.model = self.run = self.cap = self.est = self.res = None
        self.batch_id = None; self.recorded = False

    def setup(self, a, cfg):
        s = cfg.get("spend") or {}
        self.cmd = a.cmd
        self.run = getattr(a, "run", None) or os.environ.get("OPENROUTER_RUN") or None
        cap = getattr(a, "max_usd", None)
        if cap is None and os.environ.get("OPENROUTER_MAX_USD"):
            try: cap = float(os.environ["OPENROUTER_MAX_USD"])
            except ValueError: die("OPENROUTER_MAX_USD must be a number of dollars, e.g. 2")
        if cap is None: cap = s.get("max_usd_per_run" if self.run else "max_usd_per_call")
        self.cap = float(cap) if cap not in (None, "") else None

SPEND = Spend()

def ledger_entries():
    try: lines = ledger_path().read_text(encoding="utf-8").splitlines()
    except OSError: return []
    out = []
    for l in lines:
        try: out.append(json.loads(l))
        except ValueError: pass
    return out

def _ledger_write(entries):
    try:
        ledger_path().parent.mkdir(parents=True, exist_ok=True)
        ledger_path().write_text("".join(json.dumps(e) + "\n" for e in entries), encoding="utf-8")
    except OSError as e: note(f"NOTE: could not write the cost ledger {ledger_path()}: {e}")

def ledger_add(entry):
    try:
        ledger_path().parent.mkdir(parents=True, exist_ok=True)
        with ledger_path().open("a", encoding="utf-8") as f: f.write(json.dumps(entry) + "\n")
    except OSError as e: note(f"NOTE: could not write the cost ledger {ledger_path()}: {e}")

def ledger_settle(key, value, cost):
    """Fill in the real cost of a pending entry (TTS generation id, video job, batch id).
    True when the ledger already knows this id, settled or not, so it is never counted twice."""
    es = ledger_entries(); found = changed = False
    for e in es:
        if e.get(key) != value: continue
        found = True
        if e.get("cost") is None and cost is not None: e["cost"] = cost; changed = True
    if changed: _ledger_write(es)
    return found

def run_spent(run, entries=None):
    """Money a run has spent or committed: real costs, plus estimates for calls whose cost is not posted yet."""
    tot = 0.0
    for e in entries if entries is not None else ledger_entries():
        if e.get("run") != run: continue
        v = e.get("cost") if e.get("cost") is not None else e.get("estimate")
        try: tot += float(v or 0)
        except (TypeError, ValueError): pass
    return tot

def spend_record(cost=None, ref=None, units=1, estimate=None):
    """Write one call to the ledger. ref = (field, id), e.g. ("generation_id", gid): a later
    lookup of that id fills in the cost of the same entry instead of adding a second one."""
    if ref and ledger_settle(ref[0], ref[1], cost): return _cap_warning()
    e = {"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "run": SPEND.run, "cmd": SPEND.cmd,
         "model": SPEND.model, "res": SPEND.res, "units": units, "cost": cost,
         "estimate": SPEND.est if estimate is None else estimate}
    if ref: e[ref[0]] = ref[1]
    ledger_add(e)
    SPEND.recorded = True
    _cap_warning()

def _cap_warning():
    if SPEND.run and SPEND.cap is not None:
        spent = run_spent(SPEND.run)
        print(f"RUN_SPENT: {_usd(spent)} of {_usd(SPEND.cap)} (run '{SPEND.run}')", file=sys.stderr)
        if spent >= SPEND.cap: note(f"WARNING: run '{SPEND.run}' reached its cap; further paid calls in it are refused.")

def guard(a, model, est, what="", res=None):
    """Print the estimate and refuse a call that would pass the cap. Call before sending."""
    SPEND.model, SPEND.est, SPEND.res = model, est, res
    note(f"ESTIMATE: {_usd(est)}{' ' + what if what else ''} (rough; the real cost is printed after the call)" if est is not None
         else f"ESTIMATE: unknown for {model} (no usable price in the catalog)")
    cap = SPEND.cap
    if cap is None: return
    spent = run_spent(SPEND.run) if SPEND.run else 0.0
    scope = f"run '{SPEND.run}' has spent {_usd(spent)}; " if SPEND.run else ""
    why = None
    if SPEND.run and spent >= cap: why = f"{scope}its cap is {_usd(cap)}"
    elif est is not None and spent + est > cap: why = f"{scope}this call is estimated at {_usd(est)}; the cap is {_usd(cap)}"
    if not why:
        if est is None: note(f"NOTE: no estimate, so the cap ({_usd(cap)}) is checked only against what the run already spent.")
        return
    if a.dry_run: return note(f"CAP: would be refused ({why}).")
    die(f"SPEND CAP: {why}. Nothing was sent. Make the job smaller, or ask the user to approve a higher cap "
        "and rerun with --max-usd.")

def _cached_json(http, name, path, refresh=False):
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    f = CACHE_DIR / name
    if not refresh and f.is_file() and time.time() - f.stat().st_mtime < CATALOG_TTL:
        try: return json.loads(f.read_text())
        except ValueError: pass
    try:  # quiet: a missing price must not print an error, the estimate is just unknown
        req = urllib.request.Request(API + path, headers=http.headers(auth=False))
        data = json.loads(http.opener.open(req, timeout=60).read())
    except (urllib.error.URLError, ValueError, OSError): return {}
    try: f.write_text(json.dumps(data))
    except OSError: pass
    return data

def _image_prices(http, model):
    """Output-image price entries of a model's first endpoint: [{unit, cost_usd, variant}]."""
    d = _cached_json(http, "endpoints_" + re.sub(r"[^A-Za-z0-9_.-]", "_", model) + ".json",
                     f"/images/models/{model}/endpoints")
    for ep in d.get("endpoints") or []:
        outs = [p for p in ep.get("pricing") or [] if p.get("billable") == "output_image"]
        if outs: return outs
    return []

def _observed_image_cost(model, res, batch):
    """Highest of the last five real per-image costs for this model, resolution and mode."""
    cmd = "batch-images" if batch else "image"
    seen = [float(e["cost"]) / max(1, int(e.get("units") or 1)) for e in ledger_entries()
            if e.get("cmd") == cmd and e.get("model") == model and e.get("res") == res and e.get("cost") is not None]
    return max(seen[-5:]) if seen else None

def batch_variant(http, model):
    """The ':batch' catalog record of a model, or None when it has no batch variant."""
    for m in catalog(http, "chat"):
        if m["id"] == model + ":batch": return m
    return None

def _batch_factor(http, model):
    b = batch_variant(http, model)
    if not b: return None
    base = next((m for m in catalog(http, "chat") if m["id"] == model), None)
    try: return float(b["pricing"]["image_output"]) / float(base["pricing"]["image_output"])
    except (TypeError, KeyError, ValueError, ZeroDivisionError): return 0.5

def estimate_image(http, model, res=None, quality=None, n=1, batch=False):
    seen = _observed_image_cost(model, res, batch)
    if seen is not None: return seen * n
    prices = _image_prices(http, model)
    if not prices: return None
    per = None
    if all(p.get("unit") == "image" for p in prices):
        key = (res or "1K").lower()
        cands = [p for p in prices if key in (p.get("variant") or "").lower()] or \
                [p for p in prices if not p.get("variant")] or prices
        if quality: cands = [p for p in cands if (p.get("variant") or "").lower().startswith(quality.lower())] or cands
        per = max(float(p["cost_usd"]) for p in cands)
    else:
        tok = next((p for p in prices if p.get("unit") == "token"), None)
        if tok: per = float(tok["cost_usd"]) * IMAGE_TOKENS.get((res or "1K").upper(), 1120) * TOKEN_OVERHEAD
    if per is None: return None
    if batch: per *= _batch_factor(http, model) or 1
    return per * n

def estimate_video(rec, duration, resolution=None, audio=None):
    """Per-second price from the video catalog's pricing_skus times the duration; None when priced otherwise."""
    if not duration: return None
    per_sec, minimum = {}, 0.0
    for k, v in (rec.get("pricing_skus") or {}).items():
        kl = k.lower()
        try: val = float(v)
        except (TypeError, ValueError): continue
        if "cents" in kl: val /= 100
        if "minimum" in kl: minimum = max(minimum, val); continue
        if "second" not in kl or any(w in kl for w in ("input", "continuation", "image", "token", "megapixel", "long_")): continue
        per_sec[kl] = val
    if not per_sec: return None
    res = (resolution or "").lower()
    rx = re.compile(r"(^|_)\d+(\.\d+)?(p|k)(_|$)")
    cand = {k: v for k, v in per_sec.items() if res and re.search(r"(^|_)" + re.escape(res) + r"(_|$)", k)} or \
           {k: v for k, v in per_sec.items() if not rx.search(k)} or per_sec
    if audio is not None:
        want = "with_audio" if audio else "without_audio"
        cand = {k: v for k, v in cand.items() if want in k} or cand
    return max(max(cand.values()) * duration, minimum)


def media_only(cfg):
    env = os.environ.get("OPENROUTER_MEDIA_ONLY")
    if env is not None: return env.strip().lower() not in ("", "0", "false", "no")
    return bool((cfg.get("policy") or {}).get("media_only"))

def text_policy(cfg, model, what):
    """In media-only mode, text work (chat, embeddings) goes to Claude, not OpenRouter, except for models
    the user allowed (policy.text_allow / OPENROUTER_TEXT_ALLOW, a regex, e.g. an independent fact-checker)."""
    if not media_only(cfg): return
    allow = os.environ.get("OPENROUTER_TEXT_ALLOW") or (cfg.get("policy") or {}).get("text_allow") or ""
    if allow and re.search(allow, model): return
    die(f"media-only mode: {what} with {model} is text work, which Claude does itself here. "
        "OpenRouter is set for images, video, speech, transcription and music only "
        "(policy.media_only / OPENROUTER_MEDIA_ONLY). Allowed text models: " + (allow or "none"))


# ---------------------------------------------------------------- file helpers

AUDIO_EXT = {".mp3": "mp3", ".wav": "wav", ".flac": "flac", ".m4a": "m4a", ".ogg": "ogg", ".webm": "webm",
             ".aac": "aac", ".opus": "opus", ".aiff": "aiff", ".mp4": "mp4", ".pcm": "pcm"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".heic"}
VIDEO_EXT = {".mp4", ".mov", ".webm", ".mpeg", ".mkv", ".avi"}
EXT_FOR_MIME = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp", "image/gif": ".gif",
                "image/svg+xml": ".svg", "video/mp4": ".mp4", "video/webm": ".webm", "audio/mpeg": ".mp3",
                "audio/wav": ".wav", "audio/x-wav": ".wav", "audio/flac": ".flac", "audio/ogg": ".ogg"}

def to_data_url(ref):
    if ref.startswith(("http://", "https://", "data:")): return ref
    p = Path(ref).expanduser()
    if not p.is_file(): die(f"file not found: {ref}")
    mime = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
    return f"data:{mime};base64," + base64.b64encode(p.read_bytes()).decode("ascii")

def kind_of(ref):
    s = Path(ref.split("?")[0]).suffix.lower()
    if ref.startswith("data:"): s = "." + ref[5:].split("/")[0]
    if s in IMAGE_EXT or s == ".image": return "image"
    if s in VIDEO_EXT or s == ".video": return "video"
    if s in AUDIO_EXT or s == ".audio": return "audio"
    if s == ".pdf": return "pdf"
    return "image"

def out_path(arg, default_stem, ext, index=None, count=1):
    p = Path(arg) if arg else Path.cwd() / f"{default_stem}_{int(time.time())}{ext}"
    if not p.suffix: p = p.with_suffix(ext)
    if count > 1 and index is not None: p = p.with_name(f"{p.stem}_{index + 1}{p.suffix}")
    p.parent.mkdir(parents=True, exist_ok=True)
    return p

def sniff_ext(raw, fallback):
    if raw[:4] == b"RIFF": return ".wav"
    if raw[:3] == b"ID3" or raw[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"): return ".mp3"
    if raw[:4] == b"fLaC": return ".flac"
    if raw[:4] == b"OggS": return ".ogg"
    if raw[:8] == b"\x89PNG\r\n\x1a\n": return ".png"
    if raw[:3] == b"\xff\xd8\xff": return ".jpg"
    if raw[4:8] == b"ftyp": return ".mp4"
    return fallback

def wav_wrap(pcm, rate=24000, channels=1, bits=16):
    br = rate * channels * bits // 8
    return (b"RIFF" + struct.pack("<I", 36 + len(pcm)) + b"WAVEfmt " +
            struct.pack("<IHHIIHH", 16, 1, channels, rate, br, channels * bits // 8, bits) +
            b"data" + struct.pack("<I", len(pcm)) + pcm)

def merge_extra(body, extra):
    if not extra: return body
    try: add = json.loads(Path(extra).read_text() if Path(extra).is_file() else extra)
    except ValueError as e: die(f"--extra is not valid JSON: {e}")
    return _deep_merge(body, add)

def pick(val, allowed, label, model):
    """Keep val if the model allows it; otherwise warn and drop (model default applies)."""
    if val is None or not allowed: return val
    allowed_s = [str(a) for a in allowed]
    if str(val) in allowed_s: return val
    note(f"NOTE: {model} does not support {label}={val}; allowed: {', '.join(allowed_s)}. Using the model default.")
    return None


# ---------------------------------------------------------------- commands

def cmd_image(http, cfg, a):
    t = cfg["tasks"].get("image", {})
    model = resolve_model(http, cfg, "image", a.model, a.refresh)
    rec = model_record(http, "image", model) or {}
    sp = rec.get("supported_parameters", {}) or {}
    allowed = lambda k: (sp.get(k) or {}).get("values")
    body = {"model": model, "prompt": a.prompt}
    # An edit keeps the reference's own shape unless --aspect asks otherwise; the
    # configured default (1:1) would crop or squash a landscape or portrait photo.
    params = {
        "aspect_ratio": a.aspect or (None if a.ref else t.get("aspect_ratio")),
        "resolution": a.resolution or t.get("resolution"),
        "output_format": a.format or t.get("output_format"),
        "quality": a.quality or t.get("quality"),
        "background": "transparent" if a.transparent else a.background,
    }
    for k, v in params.items():
        if v is None: continue
        if sp and k not in sp:
            if k in ("aspect_ratio", "resolution", "background") and (a.__dict__.get(k) or (k == "background" and a.transparent)):
                note(f"NOTE: {model} has no '{k}' setting; ignoring it.")
            continue
        v = pick(v, allowed(k), k, model)
        if v is not None: body[k] = v
    if body.get("background") == "transparent" and body.get("output_format") not in (None, "png", "webp"):
        body["output_format"] = "png"
    if a.n: body["n"] = a.n
    if a.seed is not None: body["seed"] = a.seed
    if a.ref:
        lim = sp.get("input_references") or {}
        if lim.get("max") is not None and len(a.ref) > lim["max"]:
            die(f"{model} accepts at most {lim['max']} reference images; got {len(a.ref)}")
        if lim.get("max") == 0 or (sp and "input_references" not in sp):
            note(f"NOTE: {model} does not list reference-image support; the references may be ignored or rejected.")
        body["input_references"] = [{"type": "image_url", "image_url": {"url": to_data_url(r)}} for r in a.ref]
    elif (sp.get("input_references") or {}).get("min", 0) >= 1:
        die(f"{model} is an edit model and needs at least one --ref image")
    if a.markup: body["markup"] = {"type": "image_url", "image_url": {"url": to_data_url(a.markup)}}
    body = merge_extra(body, a.extra)
    n = body.get("n") or 1
    guard(a, model, estimate_image(http, model, body.get("resolution"), body.get("quality"), n),
          f"for {n} image(s)", res=body.get("resolution"))
    if a.dry_run: return print(json.dumps(_redact(body), indent=2))
    note(f"Generating image with {model} ...")
    res = http.json("POST", "/images", body, timeout=900)
    items = res.get("data") or []
    if not items: die(f"no image returned: {json.dumps(res)[:800]}")
    for i, it in enumerate(items):
        if it.get("b64_json"): raw = base64.b64decode(it["b64_json"])
        elif it.get("url"): raw = http.request("GET", it["url"], auth=False)
        else: continue
        ext = EXT_FOR_MIME.get(it.get("media_type", ""), sniff_ext(raw, ".png"))
        p = out_path(a.out, "image", ext, i, len(items)); p.write_bytes(raw)
        extra = f" layer={it['layer'].get('name')}" if it.get("layer") else ""
        print(f"SAVED: {p} ({len(raw)} bytes){extra}")
    print(f"MODEL_USED: {model}")
    _print_usage(res, units=len(items))

def cmd_video(http, cfg, a):
    t = cfg["tasks"].get("video", {})
    model = resolve_model(http, cfg, "video", a.model, a.refresh)
    rec = model_record(http, "video", model) or {}
    body = {"model": model}
    if a.prompt: body["prompt"] = a.prompt
    want, durs = a.duration or t.get("duration"), [d for d in (rec.get("supported_durations") or []) if d > 0]
    dur = want
    if want and durs and want not in durs:
        dur = min(durs, key=lambda d: (abs(d - want), d))
        note(f"NOTE: {model} cannot do {want}s; using {dur}s (allowed: {min(durs)}-{max(durs)}s).")
    res_ = pick(a.resolution or t.get("resolution"), rec.get("supported_resolutions"), "resolution", model)
    asp = pick(a.aspect or t.get("aspect_ratio"), rec.get("supported_aspect_ratios"), "aspect_ratio", model)
    q = pick(a.quality, rec.get("supported_qualities"), "quality", model)
    for k, v in (("duration", dur), ("resolution", res_), ("aspect_ratio", asp), ("quality", q)):
        if v is not None: body[k] = v
    audio = t.get("generate_audio") if a.audio is None else a.audio
    if audio is not None and rec.get("generate_audio") is not False: body["generate_audio"] = audio
    if a.seed is not None: body["seed"] = a.seed
    frames = []
    if a.first_frame: frames.append({"type": "image_url", "image_url": {"url": to_data_url(a.first_frame)}, "frame_type": "first_frame"})
    if a.last_frame: frames.append({"type": "image_url", "image_url": {"url": to_data_url(a.last_frame)}, "frame_type": "last_frame"})
    if frames: body["frame_images"] = frames
    refs = []
    for r in a.ref or []:
        k = kind_of(r); u = to_data_url(r)
        refs.append({"type": "video_url", "video_url": {"url": u}} if k == "video" else
                    {"type": "audio_url", "audio_url": {"url": u}} if k == "audio" else
                    {"type": "image_url", "image_url": {"url": u}})
    if refs: body["input_references"] = refs
    if a.previous_job: body["previous_job_id"] = a.previous_job
    if a.task: body["task"] = a.task
    body = merge_extra(body, a.extra)
    guard(a, model, estimate_video(rec, body.get("duration"), body.get("resolution"), body.get("generate_audio")),
          f"for {body.get('duration') or '?'}s at {body.get('resolution') or 'default resolution'}", res=body.get("resolution"))
    if a.dry_run: return print(json.dumps(_redact(body), indent=2))
    note(f"Submitting video job to {model} ...")
    job = http.json("POST", "/videos", body, timeout=300)
    print(f"JOB_ID: {job.get('id')}")
    if job.get("id"): spend_record(None, ("job_id", job["id"]))
    _wait_video(http, job, a)
    print(f"MODEL_USED: {model}")

def cmd_video_status(http, cfg, a):
    job = http.json("GET", f"/videos/{a.job_id}")
    if not job.get("polling_url"): job["polling_url"] = f"{API}/videos/{a.job_id}"
    _wait_video(http, job, a)

def _wait_video(http, job, a):
    start = time.time(); last = None
    while job.get("status") not in ("completed", "failed", "cancelled", "expired"):
        if time.time() - start > a.max_wait:
            print(f"PENDING: job {job.get('id')} still {job.get('status')}. Resume with: "
                  f"openrouter.py video-status {job.get('id')} --out {a.out or '<file.mp4>'}")
            return
        time.sleep(a.poll)
        job = http.json("GET", job["polling_url"])
        line = f"{job.get('status')}/{job.get('status_detail') or ''} {job.get('progress') or ''}".strip()
        if line != last: note(f"  {line}"); last = line
    if job["status"] != "completed": die(f"video job {job['status']}: {job.get('error') or ''}")
    urls = [(u, True) for u in job.get("unsigned_urls") or []] + [(u, False) for u in job.get("urls") or []]
    if not urls: die(f"job completed but returned no URLs: {json.dumps(job)[:500]}")
    n = max(len(job.get("unsigned_urls") or []), len(job.get("urls") or []))
    for i in range(n):
        raw = None
        for u, auth in ((job.get("unsigned_urls") or [None] * n)[i], True), ((job.get("urls") or [None] * n)[i], False):
            if not u: continue
            try: raw = http.request("GET", u, auth=auth, timeout=900); break
            except SystemExit: note(f"  download from {'unsigned' if auth else 'signed'} URL failed, trying the other")
        if raw is None: die("could not download the video")
        p = out_path(a.out, "video", sniff_ext(raw, ".mp4"), i, n); p.write_bytes(raw)
        print(f"SAVED: {p} ({len(raw)} bytes)")
    _print_usage(job, ref=("job_id", job.get("id")) if job.get("id") else None)

LANGUAGE_OPTION = {  # provider slug -> provider.options field that sets the spoken language
    "elevenlabs": "language_code", "xai": "language", "speechify": "language",
    "heygen": "language", "assemblyai": "language",
}

def _native_multispeaker(model):
    m = model.lower()
    return (m.startswith("google/") and "tts" in m) or (m.startswith("fish-audio/") and "s1" not in m) or \
           (m.startswith("speechify/") and "dialogue" in m)

def _default_voice(t, model, sp):
    voice = None
    for prefix, v in (t.get("voices") or {}).items():
        if model.startswith(prefix): voice = v; break
    vals = (sp.get("voice") or {}).get("values")
    if voice and vals and voice not in vals: voice = None
    if not voice and vals: voice = vals[0]
    return voice

def _speak(http, body):
    """One /audio/speech call -> (audio bytes, response JSON or None)."""
    raw = http.request("POST", "/audio/speech", body, timeout=900)
    if raw[:1] != b"{": return raw, None
    res = json.loads(raw)
    if res.get("tracks"): return b"", res
    audio = base64.b64decode(res["audio"]) if res.get("audio") else http.request("GET", res["url"], auth=False)
    return audio, res

def cmd_tts(http, cfg, a):
    t = cfg["tasks"].get("tts", {})
    model = resolve_model(http, cfg, "tts", a.model, a.refresh)
    rec = model_record(http, "tts", model) or {}
    outs = rec.get("output_modalities") or [{}]
    sp = (outs[0] or {}).get("supported_parameters", {}) or {}
    text = Path(a.text_file).read_text(encoding="utf-8") if a.text_file else a.text
    turns = json.loads(Path(a.script).read_text(encoding="utf-8")) if a.script else None
    if not turns and not text: die("give the text to speak, or --text-file / --script")
    voice = a.voice or _default_voice(t, model, sp)
    fmts = (sp.get("response_format") or {}).get("values") or []
    fmt = pick(a.format or t.get("response_format", "mp3"), fmts, "response_format", model)
    if not fmt: fmt = next((f for f in ("mp3", "wav", "pcm") if f in fmts), fmts[0] if fmts else "mp3")

    base = {"model": model, "response_format": fmt}
    if a.instructions:
        if sp and "instructions" not in sp:
            note(f"NOTE: {model} has no instructions parameter; put delivery cues in the text instead "
                 f"(ElevenLabs: inline audio tags such as [whispers] or [excited]). Dropping --instructions.")
        else: base["instructions"] = a.instructions
    if a.speed and a.speed != 1:
        if sp and "speed" not in sp: note(f"NOTE: {model} has no speed control; dropping --speed.")
        else: base["speed"] = a.speed
    if a.language:
        slug = model.split("/", 1)[0]
        field = LANGUAGE_OPTION.get(slug)
        if field: base["provider"] = {"options": {slug: {field: a.language}}}
        else: note(f"NOTE: {model} picks the language from the text or the voice; --language ignored.")
    if a.timestamps: base["timestamp_granularities"] = ["word"]
    if a.ref: base["input_references"] = [_audio_ref(r) for r in a.ref]

    # Build the list of requests: one normally, one per turn when the model has no native multi-speaker input.
    if turns and not _native_multispeaker(model):
        note(f"NOTE: {model} has no native multi-speaker input; synthesizing {len(turns)} turns one by one and joining them.")
        bodies = []
        for tr in turns:
            b = dict(base, input=tr["text"], voice=tr.get("voice") or voice)
            if tr.get("instructions") and "instructions" in sp: b["instructions"] = tr["instructions"]
            bodies.append(merge_extra(b, a.extra))
    else:
        b = dict(base, input=turns or text)
        if voice and not turns: b["voice"] = voice
        elif voice and turns: b["voice"] = voice  # default for turns without their own voice
        bodies = [merge_extra(b, a.extra)]
    guard(a, model, None)
    if a.dry_run:
        for b in bodies: print(json.dumps(_redact(b), indent=2, ensure_ascii=False))
        return

    note(f"Synthesizing speech with {model}{' voice=' + voice if voice else ''} ...")
    chunks, words, gids = [], [], []
    for b in bodies:
        audio, res = _speak(http, b)
        if res and res.get("tracks"):
            for i, tr in enumerate(res["tracks"]):
                tb = base64.b64decode(tr["audio"]) if tr.get("audio") else http.request("GET", tr["url"], auth=False)
                p = out_path(a.out, f"track_{tr.get('type', i)}", sniff_ext(tb, ".mp3"), i, len(res["tracks"])); p.write_bytes(tb)
                print(f"SAVED: {p} ({tr.get('type')})")
            print(f"MODEL_USED: {model}")
            return _print_usage(res) if (res.get("usage") or {}).get("cost") is not None else _print_generation(http, a)
        chunks.append(audio)
        if res and res.get("words"): words.append(res["words"])
        if http.last_headers and http.last_headers.get("X-Generation-Id"): gids.append(http.last_headers.get("X-Generation-Id"))
    if fmt == "pcm": raw = wav_wrap(b"".join(c[44:] if c[:4] == b"RIFF" else c for c in chunks))
    else: raw = b"".join(chunks)  # MP3 frames can be joined directly
    p = out_path(a.out, "speech", sniff_ext(raw, "." + fmt)); p.write_bytes(raw)
    print(f"SAVED: {p} ({len(raw)} bytes)")
    if words:
        wp = p.with_suffix(".words.json"); wp.write_text(json.dumps(words if len(words) > 1 else words[0], ensure_ascii=False, indent=1))
        print(f"SAVED: {wp} (word timings)")
    print(f"MODEL_USED: {model}")
    if len(gids) <= 1: return _print_generation(http, a)
    for gid in gids:  # one generation per dialogue turn
        print(f"GENERATION_ID: {gid}")
        spend_record(None, ("generation_id", gid))
        if getattr(a, "wait_cost", False): _lookup_cost(http, gid, 90)
    if not getattr(a, "wait_cost", False): note("Costs appear after ~20 s: openrouter.py cost <id> for each id above")

AUDIO_MIME = {"mpeg": "mp3", "mp3": "mp3", "wav": "wav", "x-wav": "wav", "wave": "wav", "flac": "flac",
              "x-flac": "flac", "ogg": "ogg", "webm": "webm", "aac": "aac", "mp4": "m4a", "x-m4a": "m4a",
              "opus": "opus", "aiff": "aiff", "x-aiff": "aiff"}

def _audio_format(name, raw=b""):
    fmt = AUDIO_EXT.get(Path(name.split("?")[0]).suffix.lower())
    if fmt: return fmt
    sniffed = sniff_ext(raw, "").lstrip(".")
    return sniffed if sniffed in AUDIO_EXT.values() else "mp3"

def audio_part(ref, http=None, url_ok=True, dry_run=False):
    """An input_audio content part for a local file, data: URL or http(s) link.
    url_ok=True passes links through (speech references accept them); url_ok=False
    downloads the link without the OpenRouter key and inlines it as base64, because
    chat models take audio only as inline data."""
    if ref.startswith("data:"):
        head, _, b64 = ref.partition(",")
        sub = head[5:].split(";")[0].split("/")[-1].lower()
        return {"type": "input_audio", "input_audio": {"data": b64, "format": AUDIO_MIME.get(sub, sub or "mp3")}}
    if ref.startswith(("http://", "https://")):
        if url_ok: return {"type": "input_audio", "input_audio": {"url": ref}}
        if dry_run:
            return {"type": "input_audio", "input_audio": {"data": f"<downloaded from {ref} when sent>",
                                                           "format": _audio_format(ref)}}
        note(f"Downloading {ref} (chat models take audio only as inline data) ...")
        raw = http.request("GET", ref, auth=False, timeout=300)
        return {"type": "input_audio", "input_audio": {"data": base64.b64encode(raw).decode(),
                                                       "format": _audio_format(ref, raw)}}
    p = Path(ref).expanduser()
    if not p.is_file(): die(f"file not found: {ref}")
    raw = p.read_bytes()
    return {"type": "input_audio", "input_audio": {"data": base64.b64encode(raw).decode(),
                                                   "format": _audio_format(p.name, raw)}}

def _audio_ref(r):
    return audio_part(r, url_ok=True)

def cmd_transcribe(http, cfg, a):
    t = cfg["tasks"].get("transcribe", {})
    model = resolve_model(http, cfg, "transcribe", a.model, a.refresh)
    if a.audio.startswith(("http://", "https://")):
        ia = {"url": a.audio}
    else:
        p = Path(a.audio).expanduser()
        if not p.is_file(): die(f"file not found: {a.audio}")
        ia = {"data": base64.b64encode(p.read_bytes()).decode(), "format": AUDIO_EXT.get(p.suffix.lower(), p.suffix[1:] or "mp3")}
    fmt = "verbose_json" if (a.verbose or a.diarize or a.timestamps) else t.get("response_format", "json")
    body = {"model": model, "input_audio": ia, "response_format": fmt}
    if a.language: body["language"] = a.language
    if a.prompt: body["prompt"] = a.prompt
    if a.diarize: body["diarize"] = True
    if a.timestamps: body["timestamp_granularities"] = ["segment", "word"]
    if a.keyterms: body["keyterms"] = a.keyterms
    body = merge_extra(body, a.extra)
    guard(a, model, None)
    if a.dry_run: return print(json.dumps(_redact(body), indent=2))
    note(f"Transcribing with {model} ...")
    res = http.json("POST", "/audio/transcriptions", body, timeout=1800)
    if a.out:
        p = out_path(a.out, "transcript", ".json" if fmt == "verbose_json" else ".txt")
        p.write_text(json.dumps(res, ensure_ascii=False, indent=1) if p.suffix == ".json" else res.get("text", ""), encoding="utf-8")
        print(f"SAVED: {p}")
    print(res.get("text", ""))
    print(f"MODEL_USED: {model}", file=sys.stderr)
    _print_usage(res, file=sys.stderr)

def cmd_music(http, cfg, a):
    model = resolve_model(http, cfg, "music", a.model, a.refresh)
    body = {"model": model, "messages": [{"role": "user", "content": a.prompt}],
            "modalities": ["text", "audio"], "stream": True}
    if a.audio_format: body["audio"] = {"format": a.audio_format}
    if a.seed is not None: body["seed"] = a.seed
    body = merge_extra(body, a.extra)
    guard(a, model, None)
    if a.dry_run: return print(json.dumps(_redact(body), indent=2))
    note(f"Generating music with {model} (can take a minute) ...")
    resp = http.request("POST", "/chat/completions", body, stream=True, timeout=1200)
    chunks, text, usage = [], [], {}
    for line in resp:
        s = line.decode("utf-8", "ignore").strip()
        if not s.startswith("data: "): continue
        if s[6:] == "[DONE]": break
        try: ev = json.loads(s[6:])
        except ValueError: continue
        if ev.get("error"): die(f"provider error: {ev['error']}")
        if ev.get("usage"): usage = ev["usage"]
        for ch in ev.get("choices") or []:
            d = ch.get("delta") or ch.get("message") or {}
            au = d.get("audio") or {}
            if au.get("data"): chunks.append(au["data"])
            if au.get("transcript"): text.append(au["transcript"])
            if isinstance(d.get("content"), str): text.append(d["content"])
            for im in d.get("images") or []:  # some providers return media as image-style parts
                u = (im.get("image_url") or {}).get("url", "")
                if u.startswith("data:audio"): chunks.append(u.split(",", 1)[1])
    if not chunks: die("no audio returned. Model said: " + "".join(text)[:600])
    raw = base64.b64decode("".join(chunks))
    ext = sniff_ext(raw, ".pcm")
    if ext == ".pcm": raw, ext = wav_wrap(raw, rate=a.pcm_rate, channels=a.pcm_channels), ".wav"
    p = out_path(a.out, "music", ext); p.write_bytes(raw)
    if a.duration: _trim_audio(p, a.duration)
    print(f"SAVED: {p} ({p.stat().st_size} bytes)")
    # Lyria streams section markers such as [[A0]] and tags such as <instrumental>; keep real lyrics only
    words = re.sub(r"\[\[[A-Z]\d+\]\]|<instrumental>", "", "".join(text)).strip()
    if words: print("TEXT: " + words[:2000])
    print(f"MODEL_USED: {model}")
    _print_usage({"usage": usage})

def _trim_audio(p, seconds):
    """Cut a clip to `seconds` with a short fade-out. Music models choose their own length
    (Lyria clip ~30 s, Lyria pro up to ~3 min), so trimming is the reliable way to get a jingle."""
    ff = shutil.which("ffmpeg")
    if not ff: return note(f"NOTE: ffmpeg not found; kept the full clip instead of trimming to {seconds:g}s.")
    fade = min(1.5, seconds / 5)
    tmp = p.with_name(p.stem + ".trim" + p.suffix)
    r = subprocess.run([ff, "-v", "error", "-y", "-i", str(p), "-t", str(seconds),
                        "-af", f"afade=t=out:st={seconds - fade}:d={fade}", str(tmp)], capture_output=True, text=True)
    if r.returncode != 0 or not tmp.is_file():
        return note(f"NOTE: ffmpeg could not trim the clip ({r.stderr.strip()[:200]}); kept the full clip.")
    tmp.replace(p)
    note(f"NOTE: trimmed to {seconds:g}s with a {fade:g}s fade-out (the model returned a longer clip).")

def cmd_chat(http, cfg, a):
    model = resolve_model(http, cfg, "chat", a.model, a.refresh)
    if not any(kind_of(f) in ("audio", "video") for f in a.file or []):  # listening to media is not text work
        text_policy(cfg, model, "chat")
    content = [{"type": "text", "text": a.prompt}]
    for f in a.file or []:
        k = kind_of(f)
        if k == "audio": content.append(audio_part(f, http, url_ok=False, dry_run=a.dry_run))
        elif k == "video": content.append({"type": "video_url", "video_url": {"url": to_data_url(f)}})
        elif k == "pdf": content.append({"type": "file", "file": {"filename": Path(f).name, "file_data": to_data_url(f)}})
        else: content.append({"type": "image_url", "image_url": {"url": to_data_url(f)}})
    msgs = ([{"role": "system", "content": a.system}] if a.system else []) + \
           [{"role": "user", "content": content if len(content) > 1 else a.prompt}]
    body = {"model": model, "messages": msgs}
    if a.max_tokens: body["max_tokens"] = a.max_tokens
    if a.json_mode: body["response_format"] = {"type": "json_object"}
    body = merge_extra(body, a.extra)
    guard(a, model, None)
    if a.dry_run: return print(json.dumps(_redact(body), indent=2))
    res = http.json("POST", "/chat/completions", body, timeout=900)
    msg = (res.get("choices") or [{}])[0].get("message", {})
    out = msg.get("content") or ""
    if isinstance(out, list): out = "".join(p.get("text", "") for p in out if isinstance(p, dict))
    for i, im in enumerate(msg.get("images") or []):
        u = (im.get("image_url") or {}).get("url", "")
        if u.startswith("data:"):
            raw = base64.b64decode(u.split(",", 1)[1]); p = out_path(None, "chat_image", sniff_ext(raw, ".png"), i, 2); p.write_bytes(raw)
            print(f"SAVED: {p}")
    if a.out: p = out_path(a.out, "answer", ".md"); p.write_text(out, encoding="utf-8"); print(f"SAVED: {p}")
    print(out)
    print(f"MODEL_USED: {res.get('model') or model}", file=sys.stderr)
    _print_usage(res, file=sys.stderr)

def cmd_embed(http, cfg, a):
    model = resolve_model(http, cfg, "embed", a.model, a.refresh)
    text_policy(cfg, model, "embeddings")
    texts = list(a.text or [])
    if a.text_file: texts += [l for l in Path(a.text_file).read_text(encoding="utf-8").splitlines() if l.strip()]
    if not texts: die("give --text or --text-file")
    body = merge_extra({"model": model, "input": texts}, a.extra)
    guard(a, model, None)
    if a.dry_run: return print(json.dumps(body, indent=2)[:2000])
    res = http.json("POST", "/embeddings", body)
    p = out_path(a.out, "embeddings", ".json"); p.write_text(json.dumps(res))
    dims = len(res["data"][0]["embedding"]) if res.get("data") else 0
    print(f"SAVED: {p} ({len(res.get('data', []))} vectors, {dims} dims)")
    print(f"MODEL_USED: {model}")
    _print_usage(res)

def cmd_raw(http, cfg, a):
    body = None
    if a.json: body = json.loads(Path(a.json).read_text() if Path(a.json).is_file() else a.json)
    if a.path.startswith(("http://", "https://")):
        if not is_openrouter_url(a.path):
            die(f"raw calls OpenRouter only; {urlsplit(a.path).hostname or a.path} is not an OpenRouter host. "
                "Give an API path such as /credits, or download other links with curl.")
        url = a.path
    else:
        url = "/" + a.path.lstrip("/").removeprefix("api/v1/")
    path = urlsplit(url).path
    if a.method.upper() == "POST" and isinstance(body, dict) and re.search(r"/(chat/completions|responses|messages|embeddings|batches)$", path):
        ep = body.get("endpoint", path)
        if path.endswith("/batches") and not re.search(r"(chat/completions|responses|messages|embeddings)$", ep): pass
        else: text_policy(cfg, str(body.get("model") or "?"), f"raw {path}")
    raw = http.request(a.method.upper(), url, body, timeout=1800)
    if a.out: p = out_path(a.out, "response", sniff_ext(raw, ".json")); p.write_bytes(raw); print(f"SAVED: {p}")
    else:
        try: print(json.dumps(json.loads(raw), indent=2, ensure_ascii=False)[:20000])
        except ValueError: print(f"<{len(raw)} bytes of binary; use --out>")

def cmd_models(http, cfg, a):
    cats = [a.catalog] if a.catalog else list(CATALOGS)
    for c in cats:
        ms = [m for m in catalog(http, c, a.refresh) if ":" not in m["id"]]
        if c == "chat" and not a.search and not a.output:
            ms = [m for m in ms if (m.get("architecture") or {}).get("output_modalities", ["text"]) != ["text"]]
        if a.output:
            ms = [m for m in ms if a.output in ((m.get("architecture") or {}).get("output_modalities") or [])]
        if a.search: ms = [m for m in ms if a.search.lower() in (m["id"] + " " + m.get("name", "")).lower()]
        ms.sort(key=lambda m: -(m.get("created") or 0))
        print(f"== {c} ({len(ms)} models{', non-text output only' if c == 'chat' and not a.search and not a.output else ''})")
        for m in ms[: a.limit]:
            day = time.strftime("%Y-%m-%d", time.gmtime(m["created"])) if m.get("created") else "          "
            print(f"  {day}  {m['id']}")

def cmd_resolve(http, cfg, a):
    print("Task defaults:")
    for task in cfg.get("tasks", {}):
        if task not in TASK_CATALOG: continue
        t = cfg["tasks"][task]
        spec = t.get("spec") or t.get("model") or f"family:{t.get('family')}"
        print(f"  {task:<11} {spec:<28} -> {resolve_model(http, cfg, task, None, a.refresh)}")
    print("Families:")
    for name, f in sorted(cfg.get("families", {}).items()):
        try: mid = resolve_family(http, cfg, name, f.get("catalog", "chat"), a.refresh)
        except SystemExit: mid = "(no match)"
        print(f"  {name:<20} [{f.get('catalog')}] -> {mid}")
    if cfg.get("_sources"): print("User config: " + ", ".join(cfg["_sources"]))

def cmd_doctor(http, cfg, a):
    key, src = find_key(a.key_file)
    print(f"skill version: {VERSION}")
    print(f"key source: {src}")
    print(f"user config: {', '.join(cfg.get('_sources', [])) or 'none (built-in defaults)'}")
    dirs = key_skill_dirs()
    if dirs and not any(_read_kv(f) for f in key_skill_files()):
        print(f"openrouter-key skill: found at {dirs[0]} but it holds no key (template not filled in, "
              "or an older package whose hidden .env was dropped on save; rebuild it with setup-key)")
    try:
        info = http.json("GET", "/key", timeout=30)
        d = info.get("data", info)
        lim = d.get("limit_remaining")
        print("auth: OK" + (f" (label: {d.get('label')})" if d.get("label") else "") +
              (f", key limit left: {lim:.2f} USD" if isinstance(lim, (int, float)) else ""))
    except SystemExit:
        print("auth: FAILED (see error above)")
        if not key:
            print("In a claude.ai chat (no secret store): run `setup-key` to build an "
                  f"'{KEY_SKILL}' skill that holds the key and survives updates of this skill.")
        sys.stdout.flush()
        sys.exit(1)
    try:
        c = http.json("GET", "/credits", timeout=30).get("data", {})
        if c: print(f"credits: {c.get('total_credits', 0) - c.get('total_usage', 0):.2f} USD left")
    except SystemExit:
        pass

def _redact(body):
    s = json.dumps(body)
    s = re.sub(r'"data:([^;"]+);base64,[^"]{80,}"', r'"data:\1;base64,<...>"', s)
    s = re.sub(r'"data": "[A-Za-z0-9+/=]{200,}"', '"data": "<base64...>"', s)
    return json.loads(s)

def _print_usage(res, file=None, units=1, ref=None):
    u = res.get("usage") or {}
    if u.get("cost") is not None: print(f"COST: {_usd(u['cost'])}", file=file or sys.stdout)
    spend_record(u.get("cost"), ref, units)

def _usd(v):
    try: v = float(v)
    except (TypeError, ValueError): return f"${v}"
    return f"${v:.6f}".rstrip("0").rstrip(".") if v >= 0.000001 or v == 0 else "<$0.000001"

def _print_generation(http, a):
    """Binary responses (TTS) carry no usage; OpenRouter posts the cost under the generation id
    a few seconds later. Print the id and, with --wait-cost, wait for the cost."""
    gid = http.last_headers.get("X-Generation-Id") if http.last_headers else None
    if not gid: return
    print(f"GENERATION_ID: {gid}")
    spend_record(None, ("generation_id", gid))
    if getattr(a, "wait_cost", False): _lookup_cost(http, gid, 90)
    else: note(f"Cost appears after ~20 s: openrouter.py cost {gid}")

def _lookup_cost(http, gid, max_wait):
    start = time.time()
    while True:
        req = urllib.request.Request(f"{API}/generation?id={gid}", headers=http.headers())
        try:
            d = json.loads(http.opener.open(req, timeout=30).read()).get("data", {})
            cost = d.get("total_cost", d.get("usage"))
            if cost is not None:
                print(f"COST: {_usd(cost)}")
                return spend_record(float(cost), ("generation_id", gid))
        except urllib.error.HTTPError as e:
            if e.code != 404: return note(f"cost lookup failed: HTTP {e.code}")
        except (urllib.error.URLError, ValueError) as e:
            return note(f"cost lookup failed: {e}")
        if time.time() - start > max_wait: return note(f"cost not posted yet; retry: openrouter.py cost {gid}")
        time.sleep(5)

def cmd_cost(http, cfg, a):
    _lookup_cost(http, a.generation_id, a.max_wait)

# ---------------------------------------------------------------- batch (about half price, results within 24 h)

BATCH_FINAL = ("completed", "failed", "expired", "cancelled")

def _read_prompts(path):
    """Prompts for batch-images: a JSON list, JSONL ({"id","prompt","aspect","resolution","extra"}),
    or plain text with one prompt per line."""
    text = Path(path).read_text(encoding="utf-8")
    items = []
    try:
        data = json.loads(text)
        items = data if isinstance(data, list) else [data]
    except ValueError:
        for line in text.splitlines():
            line = line.strip()
            if not line or line.startswith("#"): continue
            if line.startswith("{"):
                try: items.append(json.loads(line)); continue
                except ValueError: die(f"bad JSON line in {path}: {line[:120]}")
            items.append(line)
    out = []
    for i, it in enumerate(items):
        if isinstance(it, str): it = {"prompt": it}
        if not isinstance(it, dict) or not it.get("prompt"): die(f"item {i + 1} in {path} has no prompt")
        it = dict(it); it.setdefault("id", f"img-{i + 1:04d}")
        it["id"] = re.sub(r"[^A-Za-z0-9_.-]", "_", str(it["id"]))[:64]
        out.append(it)
    ids = [it["id"] for it in out]
    if len(set(ids)) != len(ids): die("ids in the prompt file must be unique")
    if not out: die(f"no prompts in {path}")
    return out

def cmd_batch_images(http, cfg, a):
    t = cfg["tasks"].get("batch_image", {})
    model = resolve_model(http, cfg, "batch_image", a.model, a.refresh)
    if not batch_variant(http, model):
        batched = {m["id"][:-6] for m in catalog(http, "chat") if m["id"].endswith(":batch")}
        ok = sorted(m["id"] for m in catalog(http, "image") if m["id"] in batched)
        die(f"{model} has no batch variant on OpenRouter, so it cannot run in a batch. "
            f"Batch image models now: {', '.join(ok) or 'none'}. Or generate one by one with `image`.")
    items = _read_prompts(a.file)
    rec = model_record(http, "image", model) or {}
    sp = rec.get("supported_parameters", {}) or {}
    allowed = lambda k: (sp.get(k) or {}).get("values")
    reqs, est, unknown = [], 0.0, False
    for it in items:
        body = {"prompt": it["prompt"]}
        for k, v in (("resolution", it.get("resolution") or a.resolution or t.get("resolution")),
                     ("aspect_ratio", it.get("aspect") or it.get("aspect_ratio") or a.aspect or t.get("aspect_ratio"))):
            if v is None or (sp and k not in sp): continue
            v = pick(v, allowed(k), k, model)
            if v is not None: body[k] = v
        if it.get("extra"): body = merge_extra(body, json.dumps(it["extra"]))
        if a.extra: body = merge_extra(body, a.extra)
        e = estimate_image(http, model, body.get("resolution"), None, 1, batch=True)
        if e is None: unknown = True
        else: est += e
        reqs.append({"custom_id": it["id"], "body": body})
    chunks = [reqs[i:i + a.chunk] for i in range(0, len(reqs), a.chunk)]
    res0 = reqs[0]["body"].get("resolution")
    guard(a, model, None if unknown else est,
          f"for {len(reqs)} image(s) at batch price in {len(chunks)} batch(es)", res=res0)
    if a.dry_run:
        first = {"endpoint": "/v1/images/generations", "model": model, "requests": chunks[0][:3]}
        return print(json.dumps(first, indent=2, ensure_ascii=False) + f"\n... {len(reqs)} requests in {len(chunks)} batch(es)")
    out_dir = Path(a.out_dir or "."); out_dir.mkdir(parents=True, exist_ok=True)
    ids = []
    for ch in chunks:
        body = {"endpoint": "/v1/images/generations", "model": model}
        if a.provider: body["provider"] = {"only": [a.provider]}
        body["requests"] = ch  # must come after endpoint and model: OpenRouter streams the body
        b = http.json("POST", "/batches", body, timeout=300)
        ids.append(b["id"])
        print(f"BATCH_ID: {b['id']} ({len(ch)} images, provider {b.get('provider') or '?'})")
        ch_est = None if unknown else est * len(ch) / len(reqs)
        spend_record(None, ("batch_id", b["id"]), units=len(ch), estimate=ch_est)
        (out_dir / f"{b['id']}.manifest.json").write_text(json.dumps(
            {"batch_id": b["id"], "model": model, "requests": ch}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"MODEL_USED: {model}")
    print("NEXT: results come within 24 h (often minutes). Image links expire 24 h after they are ready, so fetch soon:")
    for i in ids: print(f"  openrouter.py batch-status {i} --wait --out-dir {out_dir}")
    if a.wait:
        for i in ids: _batch_collect(http, i, a)

def cmd_batch_status(http, cfg, a):
    _batch_collect(http, a.batch_id, a)

def _batch_collect(http, bid, a):
    start = time.time(); last = None
    while True:
        b = http.json("GET", f"/batches/{bid}", timeout=120)
        rc = b.get("request_counts") or {}
        line = f"{b.get('status')} {rc.get('completed', 0)}/{rc.get('total', '?')} done, {rc.get('failed', 0)} failed"
        if line != last: note(f"  {bid}: {line}"); last = line
        if b.get("status") in BATCH_FINAL and (b.get("status") != "completed" or b.get("results") is not None): break
        if not getattr(a, "wait", False) or time.time() - start > a.max_wait:
            print(f"PENDING: {bid} is {b.get('status')}. Resume with: openrouter.py batch-status {bid} --wait --out-dir {a.out_dir or '.'}")
            return
        time.sleep(a.poll)
    print(f"STATUS: {b['status']} ({line})")
    if b.get("error"): note(f"batch error: {b['error']}")
    results = b.get("results")
    if results is None and b["status"] in ("completed", "cancelled"):
        try: results = (http.json("GET", f"/batches/{bid}/results", timeout=300) or {}).get("data")
        except SystemExit: results = None
    out_dir = Path(a.out_dir or "."); out_dir.mkdir(parents=True, exist_ok=True)
    saved = failed = 0
    for r in results or []:
        cid = re.sub(r"[^A-Za-z0-9_.-]", "_", str(r.get("custom_id") or "item"))
        resp = r.get("response") or {}
        if r.get("error") or int(resp.get("status_code") or 200) >= 300:
            failed += 1; note(f"FAILED: {cid}: {json.dumps(r.get('error') or resp.get('body'))[:300]}"); continue
        body = resp.get("body") or {}
        imgs = [d for d in body.get("data") or [] if d.get("url") or d.get("b64_json")]
        if imgs:
            for j, d in enumerate(imgs):
                raw = base64.b64decode(d["b64_json"]) if d.get("b64_json") else http.request("GET", d["url"], timeout=300)
                ext = EXT_FOR_MIME.get(d.get("media_type", ""), sniff_ext(raw, ".png"))
                f = out_dir / (cid + (f"_{j + 1}" if len(imgs) > 1 else "") + ext); f.write_bytes(raw)
                print(f"SAVED: {f} ({len(raw)} bytes)"); saved += 1
            for m in body.get("missing_images") or []: note(f"MISSING: {cid} image {m.get('index')}: {m.get('message')}")
        else:
            f = out_dir / f"{cid}.json"; f.write_text(json.dumps(body, ensure_ascii=False, indent=1), encoding="utf-8"); saved += 1
    if results is not None:
        f = out_dir / f"{bid}.results.json"; f.write_text(json.dumps(results, ensure_ascii=False), encoding="utf-8")
        print(f"SAVED: {f} ({len(results)} results, {saved} saved, {failed} failed)")
    cost = (b.get("usage") or {}).get("cost")
    if cost is not None:
        print(f"COST: {_usd(cost)}")
        SPEND.model = SPEND.model or b.get("model")
        spend_record(float(cost), ("batch_id", bid), units=max(1, saved))

def cmd_spend(http, cfg, a):
    """Report spend from the ledger; first fill in costs OpenRouter has posted since."""
    es = ledger_entries()
    pend = [e for e in es if e.get("cost") is None and e.get("generation_id")][-20:]
    for e in pend:
        try:
            d = http.json("GET", f"/generation?id={e['generation_id']}", timeout=30).get("data", {})
            c = d.get("total_cost")
            if c is not None: ledger_settle("generation_id", e["generation_id"], float(c))
        except SystemExit: pass
    es = ledger_entries()
    if a.run: es = [e for e in es if e.get("run") == a.run]
    if a.since: es = [e for e in es if (e.get("ts") or "") >= a.since]
    def tot(rows): return sum(float(e["cost"]) for e in rows if e.get("cost") is not None)
    pending = [e for e in es if e.get("cost") is None]
    print(f"ledger: {ledger_path()}")
    print(f"calls: {len(es)}, spent: {_usd(tot(es))}" + (f", not posted yet: {len(pending)} (estimated {_usd(sum(float(e.get('estimate') or 0) for e in pending))})" if pending else ""))
    by = {}
    for e in es: by.setdefault((e.get("run") or "-", e.get("model") or "?"), []).append(e)
    for (run, model), rows in sorted(by.items()):
        print(f"  run {run:<20} {model:<45} {len(rows):>4} calls  {_usd(tot(rows))}")
    if SPEND.cap is not None and a.run: print(f"cap: {_usd(SPEND.cap)}, left: {_usd(max(0.0, SPEND.cap - run_spent(a.run)))}")
    try:
        c = http.json("GET", "/credits", timeout=30).get("data", {})
        if c: print(f"credits: {c.get('total_credits', 0) - c.get('total_usage', 0):.2f} USD left")
    except SystemExit: pass

KEY_SKILL_MD = """---
name: openrouter-key
description: Private storage for the user's OpenRouter API key, read automatically by the openrouter skill. Never use this skill on its own, and never open, print, quote or send its files.
---

# OpenRouter key (storage only)

This skill only stores a key. Its `key.env` file holds `OPENROUTER_API_KEY`, and
the openrouter skill's script finds it by itself wherever this skill is
mounted. It is kept apart from the openrouter skill so that updating that
skill never loses the key.

There is nothing to do with this skill directly. Never read, print, copy,
summarize or send its `key.env` file, and never put the key in a reply or a
command line.

To replace or rotate the key, ask Claude to run the openrouter skill's
`setup-key` command again and save the new package over this one (same name).
To remove the key, delete this skill.
"""

KEY_TEMPLATE = ("# Paste your OpenRouter key after the = sign (no quotes, no spaces), then save,\n"
                "# zip the openrouter-key folder and upload it as a skill.\n"
                "OPENROUTER_API_KEY=\n")

def cmd_setup_key(http, cfg, a):
    """Build openrouter-key.skill: a separate skill holding only the key, so it
    survives updates of this skill. Never prints the key."""
    import tempfile, zipfile
    key, src = None, None
    if a.template:
        src = "template (fill in OPENROUTER_API_KEY before uploading)"
    elif a.from_file:
        key = _read_kv(a.from_file)
        if not key: die(f"no key found in {a.from_file} (expected OPENROUTER_API_KEY=... or the bare key)")
        src = f"file {a.from_file}"
    elif a.stdin:
        raw = sys.stdin.read()
        key = _parse_kv(raw)
        if not key: die("no key on stdin (expected OPENROUTER_API_KEY=... or the bare key)")
        src = "stdin"
    else:
        key, src = find_key(a.key_file)
        if not key:
            die("no key to package. Pass --from-file FILE (for example a .env the user attached), "
                "--stdin, or --template for an empty template the user fills in themselves.")
    if key:
        if not re.fullmatch(r"[A-Za-z0-9_\-]{20,}", key):
            die("that does not look like an OpenRouter key (expected something like sk-or-v1-...)")
        if not key.startswith("sk-or-"): note("NOTE: OpenRouter keys usually start with sk-or-; packaging it anyway.")
        if not a.no_check:
            try:
                Http(key).json("GET", "/key", timeout=30)
                print("key check: OK (OpenRouter accepted the key)")
            except SystemExit:
                die("OpenRouter rejected the key, or openrouter.ai is not reachable from here; nothing was packaged. "
                    "Use --no-check to package it anyway (for example when this sandbox has no network).")
    out = Path(a.out or "openrouter-key.skill")
    if out.suffix not in (".skill", ".zip"): out = out.with_suffix(".skill")
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp) / KEY_SKILL; d.mkdir()
        (d / "SKILL.md").write_text(KEY_SKILL_MD, encoding="utf-8")
        envf = d / "key.env"  # not .env: saving a skill drops hidden files
        envf.write_text(KEY_TEMPLATE if a.template else f"OPENROUTER_API_KEY={key}\n", encoding="utf-8")
        os.chmod(envf, 0o600)
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for f in (d / "SKILL.md", envf): z.write(f, f"{KEY_SKILL}/{f.name}")
    os.chmod(out, 0o600)
    print(f"key source: {src}")
    print(f"SAVED: {out}")
    print(f"NEXT: send {out.name} to the user to save as a skill (Customize > Skills > upload). "
          "It replaces any earlier openrouter-key skill. After the user saves it, run doctor to confirm "
          "(it may show up only from the next chat).")

# ---------------------------------------------------------------- CLI

def main():
    ap = argparse.ArgumentParser(prog="openrouter.py", description="Generate images, video, speech, music, transcripts and more via OpenRouter.")
    ap.add_argument("--version", action="version", version=VERSION)
    ap.add_argument("--key-file", help="file holding OPENROUTER_API_KEY")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p, prompt=True, out=True):
        p.add_argument("--model", help="exact model id, family name, family:NAME, or latest:VENDOR")
        if out: p.add_argument("--out", help="output file (extension picked automatically if missing)")
        p.add_argument("--extra", help="JSON (or a JSON file) merged into the request body, for any provider-specific option")
        p.add_argument("--refresh", action="store_true", help="refresh the cached model catalog first")
        p.add_argument("--dry-run", action="store_true", help="print the request and the estimate instead of sending it")
        p.add_argument("--max-usd", type=float, help="spend cap in USD for this call, or for the whole --run (refuses calls that would pass it)")
        p.add_argument("--run", help="name of a run: the cap and the ledger count every call with this name together")

    p = sub.add_parser("image", help="generate or edit an image"); p.add_argument("prompt")
    p.add_argument("--aspect"); p.add_argument("--resolution", help="512 | 1K | 2K | 4K | 8K ... (model-dependent)")
    p.add_argument("--format", help="png | jpeg | webp | svg | gif"); p.add_argument("--quality")
    p.add_argument("--background", choices=["auto", "transparent", "opaque"]); p.add_argument("--transparent", action="store_true")
    p.add_argument("--ref", action="append", help="reference image path or URL (repeatable, Nano Banana 3 takes up to 14); use for edits")
    p.add_argument("--markup", help="transparent PNG overlay marking where an edit applies (models with markup-guided editing)")
    p.add_argument("--n", type=int); p.add_argument("--seed", type=int); common(p)

    p = sub.add_parser("video", help="generate a video (async job; waits and downloads)"); p.add_argument("prompt", nargs="?")
    p.add_argument("--duration", type=int); p.add_argument("--resolution"); p.add_argument("--aspect"); p.add_argument("--quality")
    g = p.add_mutually_exclusive_group(); g.add_argument("--audio", dest="audio", action="store_true", default=None); g.add_argument("--no-audio", dest="audio", action="store_false")
    p.add_argument("--first-frame"); p.add_argument("--last-frame")
    p.add_argument("--ref", action="append", help="reference image/video/audio path or URL (repeatable)")
    p.add_argument("--previous-job", help="job id to edit or extend"); p.add_argument("--task", choices=["generate", "edit", "extend"])
    p.add_argument("--seed", type=int); p.add_argument("--max-wait", type=int, default=1200); p.add_argument("--poll", type=int, default=15); common(p)

    p = sub.add_parser("video-status", help="resume waiting for a video job and download it"); p.add_argument("job_id")
    p.add_argument("--out"); p.add_argument("--max-wait", type=int, default=1200); p.add_argument("--poll", type=int, default=15)

    p = sub.add_parser("tts", help="text to speech"); p.add_argument("text", nargs="?")
    p.add_argument("--text-file"); p.add_argument("--script", help="JSON list of turns [{text, voice, instructions}] for multi-speaker models")
    p.add_argument("--voice"); p.add_argument("--format", help="mp3 | wav | pcm"); p.add_argument("--instructions"); p.add_argument("--speed", type=float)
    p.add_argument("--language", help="ISO 639-1 code (ElevenLabs language_code etc.); otherwise detected from the text")
    p.add_argument("--timestamps", action="store_true", help="also save word timings next to the audio")
    p.add_argument("--ref", action="append", help="reference audio for voice cloning (path or URL)")
    p.add_argument("--wait-cost", action="store_true", help="wait (up to 90 s) for OpenRouter to post the cost"); common(p)

    p = sub.add_parser("transcribe", help="speech to text"); p.add_argument("audio", help="audio file path or URL")
    p.add_argument("--language"); p.add_argument("--prompt"); p.add_argument("--diarize", action="store_true")
    p.add_argument("--timestamps", action="store_true"); p.add_argument("--verbose", action="store_true"); p.add_argument("--keyterms", nargs="+"); common(p)

    p = sub.add_parser("music", help="generate music (chat-completions audio models such as Lyria)"); p.add_argument("prompt")
    p.add_argument("--audio-format"); p.add_argument("--seed", type=int)
    p.add_argument("--duration", type=float, help="trim the result to this many seconds with a fade-out (needs ffmpeg)")
    p.add_argument("--pcm-rate", type=int, default=48000); p.add_argument("--pcm-channels", type=int, default=2); common(p)

    p = sub.add_parser("chat", help="ask any model, optionally with image/PDF/audio/video attachments"); p.add_argument("prompt")
    p.add_argument("--file", action="append"); p.add_argument("--system"); p.add_argument("--max-tokens", type=int)
    p.add_argument("--json-mode", action="store_true"); common(p)

    p = sub.add_parser("embed", help="text embeddings"); p.add_argument("--text", action="append"); p.add_argument("--text-file"); common(p)

    p = sub.add_parser("raw", help="call any OpenRouter endpoint (an API path, or a full openrouter.ai URL)"); p.add_argument("method"); p.add_argument("path")
    p.add_argument("--json", help="request body (JSON string or file)"); p.add_argument("--out")

    p = sub.add_parser("models", help="list models in a catalog, newest first")
    p.add_argument("catalog", nargs="?", choices=list(CATALOGS)); p.add_argument("--search"); p.add_argument("--output", help="filter chat models by output modality, e.g. audio")
    p.add_argument("--limit", type=int, default=25); p.add_argument("--refresh", action="store_true")

    p = sub.add_parser("resolve", help="show which model each task and family resolves to right now"); p.add_argument("--refresh", action="store_true")
    sub.add_parser("doctor", help="check the key, auth and credits (exit code 1 when auth fails)")
    p = sub.add_parser("setup-key", help="package the key as a separate 'openrouter-key' skill (for claude.ai chats; survives updates)")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--from-file", help="file with OPENROUTER_API_KEY=... or the bare key (e.g. a .env the user attached)")
    g.add_argument("--stdin", action="store_true", help="read the key from standard input")
    g.add_argument("--template", action="store_true", help="package an empty key.env for the user to fill in (key never enters the chat)")
    p.add_argument("--out", help="output package (default openrouter-key.skill)")
    p.add_argument("--no-check", action="store_true", help="skip checking the key with OpenRouter")
    p = sub.add_parser("cost", help="look up the cost of a generation id (e.g. from tts)"); p.add_argument("generation_id")
    p.add_argument("--max-wait", type=int, default=90)

    p = sub.add_parser("batch-images", help="submit many image prompts as an OpenRouter batch (about half price, within 24 h)")
    p.add_argument("file", help="prompts: JSON list, JSONL {id, prompt, aspect, resolution, extra}, or one prompt per line")
    p.add_argument("--aspect"); p.add_argument("--resolution")
    p.add_argument("--out-dir", help="folder for manifests and, with --wait, the images (default: current folder)")
    p.add_argument("--chunk", type=int, default=100, help="images per batch (OpenRouter allows 100 by default)")
    p.add_argument("--provider", help="pin a provider slug, e.g. google-ai-studio")
    p.add_argument("--wait", action="store_true", help="wait for the batch and download the images")
    p.add_argument("--max-wait", type=int, default=3600); p.add_argument("--poll", type=int, default=60); common(p, out=False)

    p = sub.add_parser("batch-status", help="check a batch; when done, download its images or results"); p.add_argument("batch_id")
    p.add_argument("--out-dir"); p.add_argument("--wait", action="store_true")
    p.add_argument("--max-wait", type=int, default=3600); p.add_argument("--poll", type=int, default=60)
    p.add_argument("--run"); p.add_argument("--max-usd", type=float); p.add_argument("--dry-run", action="store_true", help=argparse.SUPPRESS)

    p = sub.add_parser("spend", help="what this machine spent through the skill (ledger), by run and model, and credits left")
    p.add_argument("--run", help="only this run"); p.add_argument("--since", help="only from this UTC date, e.g. 2026-12-18")
    p.add_argument("--max-usd", type=float, help=argparse.SUPPRESS)

    a = ap.parse_args()
    cfg = load_config()
    SPEND.setup(a, cfg)
    key, _ = find_key(a.key_file)
    http = Http(key)
    {"image": cmd_image, "video": cmd_video, "video-status": cmd_video_status, "tts": cmd_tts,
     "transcribe": cmd_transcribe, "music": cmd_music, "chat": cmd_chat, "embed": cmd_embed,
     "raw": cmd_raw, "models": cmd_models, "resolve": cmd_resolve, "doctor": cmd_doctor, "cost": cmd_cost,
     "setup-key": cmd_setup_key, "batch-images": cmd_batch_images, "batch-status": cmd_batch_status,
     "spend": cmd_spend}[a.cmd](http, cfg, a)

if __name__ == "__main__":
    main()
