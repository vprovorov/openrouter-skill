"""Regression tests for scripts/openrouter.py.

Standard library only. Two local HTTP servers stand in for OpenRouter ("api")
and for some other host ("ext"); no real key, network access or credits are
used. Run from the repository root:

    python3 -m unittest discover -s tests -v
"""
import base64, contextlib, io, json, os, subprocess, sys, tempfile, threading, unittest
import importlib.util
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "plugins" / "openrouter" / "skills" / "openrouter" / "scripts" / "openrouter.py"

# Local servers must not go through an HTTP proxy set in the environment.
for var in ("no_proxy", "NO_PROXY"):
    os.environ[var] = ",".join(filter(None, [os.environ.get(var), "127.0.0.1", "localhost"]))

spec = importlib.util.spec_from_file_location("openrouter", SCRIPT)
orr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(orr)

KEY = "sk-or-v1-" + "0" * 40   # fake key, never valid anywhere
MP4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 32
MP3 = b"ID3\x03\x00\x00\x00" + b"\x00" * 32


class Server:
    """A local HTTP server with per-test routes that records every request."""

    def __init__(self):
        self.routes, self.log = {}, []
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a): pass

            def _handle(self):
                n = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(n) if n else b""
                path = self.path.split("?")[0]
                outer.log.append({"method": self.command, "path": self.path,
                                  "auth": self.headers.get("Authorization"), "body": body})
                route = outer.routes.get(path)
                status, headers, data = route(self) if route else (404, {}, b"not found")
                if isinstance(data, (dict, list)):
                    data = json.dumps(data).encode(); headers = {"Content-Type": "application/json", **headers}
                self.send_response(status)
                for k, v in headers.items(): self.send_header(k, v)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            do_GET = do_POST = do_PUT = do_DELETE = _handle

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.origin = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def requests(self, path):
        return [r for r in self.log if r["path"].split("?")[0] == path]


API_SRV, EXT_SRV = Server(), Server()


def ok(data, status=200, headers=None):
    return lambda h: (status, headers or {}, data)


def needs_key(data):
    return lambda h: (200, {}, data) if h.headers.get("Authorization") == f"Bearer {KEY}" else (401, {}, {"error": "no key"})


class Base(unittest.TestCase):
    def setUp(self):
        API_SRV.routes.clear(); API_SRV.log.clear(); EXT_SRV.routes.clear(); EXT_SRV.log.clear()
        self.tmp = Path(tempfile.mkdtemp())
        self.api, self.ext = API_SRV.origin, EXT_SRV.origin
        env = {k: v for k, v in os.environ.items() if not k.startswith("OPENROUTER_")}
        env.update(OPENROUTER_API_KEY=KEY)
        for p in (mock.patch.object(orr, "API", self.api + "/api/v1"),
                  mock.patch.object(orr, "CACHE_DIR", self.tmp / "cache"),
                  mock.patch.object(orr, "user_config_paths", lambda: []),
                  mock.patch.dict(os.environ, env, clear=True)):
            p.start(); self.addCleanup(p.stop)

    def cli(self, *args):
        """Run main() in-process. Returns (exit code, stdout, stderr)."""
        out, err, code = io.StringIO(), io.StringIO(), 0
        with mock.patch.object(sys, "argv", ["openrouter.py", *args]), \
             contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try: orr.main()
            except SystemExit as e: code = e.code if isinstance(e.code, int) else 1
        return code, out.getvalue(), err.getvalue()

    def ledger(self):
        return orr.ledger_entries()

    def catalog(self, name, models):
        (self.tmp / "cache").mkdir(parents=True, exist_ok=True)
        (self.tmp / "cache" / f"catalog_{name}.json").write_text(json.dumps(models))


# ---------------------------------------------------------------- key scoping

class TestHostCheck(unittest.TestCase):
    def test_default_origin(self):
        with mock.patch.object(orr, "API", "https://openrouter.ai/api/v1"):
            yes = ["https://openrouter.ai/api/v1/key", "https://OpenRouter.AI/x",
                   "https://eu.openrouter.ai/api/v1/videos/1/content?index=0", "https://openrouter.ai:443/x"]
            no = ["https://openrouter.ai.evil.com/x", "https://evil.com/openrouter.ai",
                  "https://openrouter.ai@evil.com/x", "https://evilopenrouter.ai/x",
                  "http://openrouter.ai/x", "https://openrouter.ai:8443/x", "ftp://openrouter.ai/x",
                  "https://openrouter.ai:bad/x", "not a url", ""]
            for u in yes: self.assertTrue(orr.is_openrouter_url(u), u)
            for u in no: self.assertFalse(orr.is_openrouter_url(u), u)


class TestKeyScoping(Base):
    def test_key_goes_to_openrouter(self):
        API_SRV.routes["/api/v1/credits"] = ok({"data": {}})
        orr.Http(KEY).json("GET", "/credits")
        self.assertEqual(API_SRV.requests("/api/v1/credits")[0]["auth"], f"Bearer {KEY}")

    def test_no_key_for_other_hosts_even_when_asked(self):
        EXT_SRV.routes["/collect"] = ok({"ok": True})
        with contextlib.redirect_stderr(io.StringIO()) as err:
            orr.Http(KEY).request("GET", self.ext + "/collect", auth=True)
        self.assertIsNone(EXT_SRV.requests("/collect")[0]["auth"])
        self.assertIn("not sending the OpenRouter key", err.getvalue())

    def test_redirect_off_openrouter_drops_key(self):
        API_SRV.routes["/api/v1/media"] = ok(b"", 302, {"Location": self.ext + "/bucket/file"})
        EXT_SRV.routes["/bucket/file"] = ok(MP4)
        raw = orr.Http(KEY).request("GET", "/media")
        self.assertEqual(raw, MP4)
        self.assertEqual(API_SRV.requests("/api/v1/media")[0]["auth"], f"Bearer {KEY}")
        self.assertIsNone(EXT_SRV.requests("/bucket/file")[0]["auth"])

    def test_redirect_within_openrouter_keeps_key(self):
        API_SRV.routes["/api/v1/old"] = ok(b"", 302, {"Location": self.api + "/api/v1/new"})
        API_SRV.routes["/api/v1/new"] = needs_key({"ok": True})
        self.assertEqual(orr.Http(KEY).json("GET", "/old"), {"ok": True})

    def test_raw_refuses_other_hosts(self):
        EXT_SRV.routes["/collect"] = ok({})
        code, _, err = self.cli("raw", "GET", self.ext + "/collect")
        self.assertEqual(code, 1)
        self.assertIn("OpenRouter only", err)
        self.assertEqual(EXT_SRV.log, [])

    def test_raw_paths_and_full_openrouter_urls(self):
        API_SRV.routes["/api/v1/credits"] = needs_key({"data": {"total_credits": 1}})
        for path in ("/credits", "credits", "api/v1/credits", self.api + "/api/v1/credits"):
            code, out, err = self.cli("raw", "GET", path)
            self.assertEqual(code, 0, err)
            self.assertIn("total_credits", out)

    def test_cost_lookup_uses_key(self):
        API_SRV.routes["/api/v1/generation"] = needs_key({"data": {"total_cost": 0.25}})
        code, out, err = self.cli("cost", "gen-1", "--max-wait", "0")
        self.assertEqual(code, 0, err)
        self.assertIn("COST: $0.25", out)


# ---------------------------------------------------------------- video polling and download

class TestVideo(Base):
    def test_poll_elsewhere_and_download_from_openrouter(self):
        API_SRV.routes["/api/v1/videos/job1"] = ok({"id": "job1", "status": "processing",
                                                    "polling_url": self.ext + "/poll/job1"})
        EXT_SRV.routes["/poll/job1"] = ok({"id": "job1", "status": "completed", "usage": {"cost": 0.5},
                                           "unsigned_urls": [self.api + "/api/v1/videos/job1/content?index=0"]})
        API_SRV.routes["/api/v1/videos/job1/content"] = needs_key(MP4)
        out_file = self.tmp / "v.mp4"
        code, out, err = self.cli("video-status", "job1", "--out", str(out_file), "--poll", "0")
        self.assertEqual(code, 0, err)
        self.assertEqual(out_file.read_bytes(), MP4)
        self.assertIn("COST: $0.5", out)
        self.assertIsNone(EXT_SRV.requests("/poll/job1")[0]["auth"])
        self.assertEqual(API_SRV.requests("/api/v1/videos/job1/content")[0]["path"], "/api/v1/videos/job1/content?index=0")

    def test_foreign_unsigned_url_gets_no_key_and_falls_back_to_signed(self):
        API_SRV.routes["/api/v1/videos/job2"] = ok({"id": "job2", "status": "completed",
                                                    "unsigned_urls": [self.ext + "/unsigned/0"],
                                                    "urls": [self.api + "/api/v1/videos/media/tok"]})
        EXT_SRV.routes["/unsigned/0"] = needs_key(MP4)  # would only work with the key: must fail
        API_SRV.routes["/api/v1/videos/media/tok"] = ok(b"", 302, {"Location": self.ext + "/storage/0"})
        EXT_SRV.routes["/storage/0"] = ok(MP4)
        out_file = self.tmp / "v2.mp4"
        code, out, err = self.cli("video-status", "job2", "--out", str(out_file), "--poll", "0")
        self.assertEqual(code, 0, err)
        self.assertEqual(out_file.read_bytes(), MP4)
        self.assertTrue(EXT_SRV.log)
        self.assertTrue(all(r["auth"] is None for r in EXT_SRV.log), EXT_SRV.log)
        self.assertIsNone(API_SRV.requests("/api/v1/videos/media/tok")[0]["auth"])  # signed URL: no key needed

    def test_failed_job_exits_nonzero(self):
        API_SRV.routes["/api/v1/videos/job3"] = ok({"id": "job3", "status": "failed", "error": "boom"})
        code, _, err = self.cli("video-status", "job3", "--poll", "0")
        self.assertEqual(code, 1)
        self.assertIn("boom", err)


# ---------------------------------------------------------------- chat attachments

class TestChatAttachments(Base):
    def dry(self, *files):
        args = ["chat", "Q", "--model", "openrouter/auto", "--dry-run"]
        for f in files: args += ["--file", f]
        code, out, err = self.cli(*args)
        self.assertEqual(code, 0, err)
        return json.loads(out)["messages"][-1]["content"][1:]

    def test_local_audio(self):
        f = self.tmp / "clip.wav"; f.write_bytes(b"RIFF" + b"\x00" * 300)
        part, = self.dry(str(f))
        self.assertEqual(part["type"], "input_audio")
        self.assertEqual(part["input_audio"]["format"], "wav")

    def test_remote_audio_is_audio_not_image(self):
        part, = self.dry("https://example.com/audio.mp3")
        self.assertEqual(part["type"], "input_audio")
        self.assertEqual(part["input_audio"]["format"], "mp3")
        self.assertEqual(EXT_SRV.log + API_SRV.log, [])  # dry run: nothing downloaded or sent

    def test_data_url_audio(self):
        part, = self.dry("data:audio/mpeg;base64," + base64.b64encode(MP3).decode())
        self.assertEqual(part, {"type": "input_audio", "input_audio": {"data": base64.b64encode(MP3).decode(), "format": "mp3"}})

    def test_other_kinds(self):
        img, vid = self.dry("https://example.com/cat.png", "https://example.com/clip.mp4")
        self.assertEqual(img, {"type": "image_url", "image_url": {"url": "https://example.com/cat.png"}})
        self.assertEqual(vid, {"type": "video_url", "video_url": {"url": "https://example.com/clip.mp4"}})

    def test_missing_local_audio(self):
        code, _, err = self.cli("chat", "Q", "--model", "openrouter/auto", "--file", str(self.tmp / "nope.mp3"), "--dry-run")
        self.assertEqual(code, 1)
        self.assertIn("file not found", err)

    def test_remote_audio_is_downloaded_without_key_and_inlined(self):
        EXT_SRV.routes["/audio.mp3"] = ok(MP3)
        API_SRV.routes["/api/v1/chat/completions"] = needs_key({"choices": [{"message": {"content": "hello"}}]})
        code, out, err = self.cli("chat", "Q", "--model", "openrouter/auto", "--file", self.ext + "/audio.mp3")
        self.assertEqual(code, 0, err)
        self.assertIn("hello", out)
        self.assertIsNone(EXT_SRV.requests("/audio.mp3")[0]["auth"])
        sent = json.loads(API_SRV.requests("/api/v1/chat/completions")[0]["body"])
        self.assertEqual(sent["messages"][0]["content"][1]["input_audio"],
                         {"data": base64.b64encode(MP3).decode(), "format": "mp3"})

    def test_tts_reference_urls_pass_through(self):
        self.assertEqual(orr._audio_ref("https://example.com/v.mp3"),
                         {"type": "input_audio", "input_audio": {"url": "https://example.com/v.mp3"}})


# ---------------------------------------------------------------- doctor

class TestDoctor(Base):
    def test_auth_failure_exits_1(self):
        API_SRV.routes["/api/v1/key"] = ok({"error": "bad key"}, 401)
        code, out, _ = self.cli("doctor")
        self.assertEqual(code, 1)
        self.assertIn("auth: FAILED", out)

    def test_auth_ok_exits_0(self):
        API_SRV.routes["/api/v1/key"] = needs_key({"data": {"label": "test", "limit_remaining": 5}})
        API_SRV.routes["/api/v1/credits"] = needs_key({"data": {"total_credits": 10, "total_usage": 4}})
        code, out, err = self.cli("doctor")
        self.assertEqual(code, 0, err)
        self.assertIn("auth: OK", out)
        self.assertIn("6.00 USD left", out)

    def test_process_exit_code(self):
        API_SRV.routes["/api/v1/key"] = ok({"error": "bad key"}, 401)
        env = dict(os.environ, OPENROUTER_API_ORIGIN=self.api, HOME=str(self.tmp),
                   OPENROUTER_SKILL_CACHE=str(self.tmp / "cache"), OPENROUTER_SKILL_CONFIG=str(self.tmp / "none.json"))
        r = subprocess.run([sys.executable, str(SCRIPT), "doctor"], env=env, cwd=self.tmp,
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("auth: FAILED", r.stdout)


# ---------------------------------------------------------------- model resolution

class TestModelResolution(Base):
    CFG = {"families": {
        "nb":   {"match": "^google/nb-[0-9.]+$", "catalog": "image"},
        "tie":  {"match": "^acme/foo-2(-x)?$", "catalog": "image"},
        "date": {"match": "^acme/bar-[0-9]+$", "catalog": "image", "rank": "created"}},
        "tasks": {"image": {"family": "nb"}}}

    def setUp(self):
        super().setUp()
        self.catalog("image", [
            {"id": "google/nb-2.1", "created": 300},
            {"id": "google/nb-3", "created": 100},          # higher version wins over newer date
            {"id": "google/nb-3:batch", "created": 900},    # ':' variants are skipped
            {"id": "google/nb-250101", "created": 800},     # date-like number is not a version
            {"id": "acme/foo-2", "created": 10}, {"id": "acme/foo-2-x", "created": 20},
            {"id": "acme/bar-1", "created": 50}, {"id": "acme/bar-2", "created": 10},
        ])
        self.http = orr.Http(None)

    def resolve(self, spec):
        with contextlib.redirect_stderr(io.StringIO()):
            return orr.resolve_model(self.http, self.CFG, "image", spec)

    def test_version_first(self): self.assertEqual(self.resolve(None), "google/nb-3")
    def test_family_forms(self):
        self.assertEqual(self.resolve("nb"), "google/nb-3")
        self.assertEqual(self.resolve("family:nb"), "google/nb-3")
    def test_date_breaks_version_ties(self): self.assertEqual(self.resolve("tie"), "acme/foo-2-x")
    def test_rank_created(self): self.assertEqual(self.resolve("date"), "acme/bar-1")
    def test_latest_vendor_by_date(self): self.assertEqual(self.resolve("latest:google"), "google/nb-250101")
    def test_exact_id_passes_through(self): self.assertEqual(self.resolve("someone/model-9"), "someone/model-9")

    def test_update_notice(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            orr._save_state({"nb": "google/nb-2.1"})
            orr.resolve_model(self.http, self.CFG, "image", None)
        self.assertIn("now resolves to google/nb-3 (was google/nb-2.1)", err.getvalue())

    def test_built_in_config_families_compile(self):
        cfg = json.loads((SCRIPT.parent.parent / "config.json").read_text())
        for name, fam in cfg["families"].items():
            __import__("re").compile(fam["match"])
            self.assertIn(fam["catalog"], orr.CATALOGS, name)
        for task, t in cfg["tasks"].items():
            self.assertTrue(t.get("family") in cfg["families"] or t.get("model"), task)


# ---------------------------------------------------------------- parameter snapping and dry-run masking

class TestParameters(Base):
    def test_pick(self):
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(orr.pick("16:9", ["16:9", "1:1"], "aspect_ratio", "m"), "16:9")
            self.assertIsNone(orr.pick("4:3", ["16:9"], "aspect_ratio", "m"))
            self.assertEqual(orr.pick("x", None, "k", "m"), "x")
        self.assertIn("does not support aspect_ratio=4:3", err.getvalue())

    def test_video_snaps_duration_and_drops_unsupported(self):
        self.catalog("video", [{"id": "acme/vid", "supported_durations": [4, 6, 8],
                                "supported_resolutions": ["720p"], "supported_aspect_ratios": ["16:9"]}])
        code, out, err = self.cli("video", "p", "--model", "acme/vid", "--duration", "7",
                                  "--resolution", "4K", "--aspect", "9:16", "--dry-run")
        self.assertEqual(code, 0, err)
        body = json.loads(out)
        self.assertEqual(body["duration"], 6)
        self.assertNotIn("resolution", body)
        self.assertNotIn("aspect_ratio", body)
        self.assertIn("cannot do 7s; using 6s", err)

    def test_image_edit_keeps_reference_shape_and_masks_data(self):
        self.catalog("image", [{"id": "acme/img", "supported_parameters": {
            "aspect_ratio": {"values": ["1:1", "16:9"]}, "resolution": {"values": ["1K"]},
            "output_format": {"values": ["png"]}, "input_references": {"max": 4}}}])
        ref = self.tmp / "photo.png"; ref.write_bytes(b"\x89PNG\r\n\x1a\n" + os.urandom(400))
        code, out, err = self.cli("image", "edit", "--model", "acme/img", "--ref", str(ref), "--resolution", "4K", "--dry-run")
        self.assertEqual(code, 0, err)
        body = json.loads(out)
        self.assertNotIn("aspect_ratio", body)  # an edit keeps the photo's own shape
        self.assertNotIn("resolution", body)    # 4K not allowed: dropped with a note
        self.assertEqual(body["input_references"][0]["image_url"]["url"], "data:image/png;base64,<...>")

    def test_redact(self):
        big = base64.b64encode(os.urandom(600)).decode()
        r = orr._redact({"a": f"data:image/png;base64,{big}", "input_audio": {"data": big, "format": "mp3"},
                         "short": "data:image/png;base64,AAAA"})
        self.assertEqual(r["a"], "data:image/png;base64,<...>")
        self.assertEqual(r["input_audio"]["data"], "<base64...>")
        self.assertEqual(r["short"], "data:image/png;base64,AAAA")


# ---------------------------------------------------------------- spending: estimate, cap, ledger

IMG_SP = {"resolution": {"values": ["1K", "2K"]}, "aspect_ratio": {"values": ["1:1", "16:9"]}}
TOKEN_PRICE = [{"billable": "output_image", "unit": "token", "cost_usd": 0.00003}]
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


class TestSpend(Base):
    def setUp(self):
        super().setUp()
        self.catalog("image", [{"id": "acme/img-1", "supported_parameters": IMG_SP}])
        self.catalog("chat", [{"id": "acme/img-1", "pricing": {"image_output": "0.00003"}},
                              {"id": "acme/img-1:batch", "pricing": {"image_output": "0.000015"}}])
        API_SRV.routes["/api/v1/images/models/acme/img-1/endpoints"] = ok({"endpoints": [{"pricing": TOKEN_PRICE}]})
        API_SRV.routes["/api/v1/images"] = ok({"data": [{"b64_json": base64.b64encode(PNG).decode()}],
                                               "usage": {"cost": 0.03}})

    def test_estimate_on_dry_run(self):
        code, out, err = self.cli("image", "p", "--model", "acme/img-1", "--dry-run")
        self.assertEqual(code, 0, err)
        self.assertIn("ESTIMATE: $0.04368", err)  # 1120 tokens x $30/M x 1.3
        self.assertEqual(API_SRV.requests("/api/v1/images"), [])

    def test_cap_refuses_before_sending(self):
        code, _, err = self.cli("image", "p", "--model", "acme/img-1", "--max-usd", "0.01", "--out", str(self.tmp / "a"))
        self.assertEqual(code, 1)
        self.assertIn("SPEND CAP", err)
        self.assertEqual(API_SRV.requests("/api/v1/images"), [])

    def test_run_cap_counts_every_call_and_ledger_learns(self):
        args = ("image", "p", "--model", "acme/img-1", "--run", "r1", "--max-usd", "0.05")
        code, out, err = self.cli(*args, "--out", str(self.tmp / "a"))
        self.assertEqual(code, 0, err)
        self.assertIn("COST: $0.03", out)
        self.assertEqual([e["cost"] for e in self.ledger()], [0.03])
        self.assertAlmostEqual(orr.estimate_image(orr.Http(KEY), "acme/img-1", "1K"), 0.03)  # observed cost wins
        code, _, err = self.cli(*args, "--out", str(self.tmp / "b"))
        self.assertEqual(code, 1)
        self.assertIn("run 'r1' has spent $0.03", err)
        self.assertEqual(len(API_SRV.requests("/api/v1/images")), 1)
        code, _, err = self.cli("image", "p", "--model", "acme/img-1", "--run", "other", "--max-usd", "0.05",
                                "--out", str(self.tmp / "c"))
        self.assertEqual(code, 0, err)  # another run has its own budget

    def test_no_cap_by_default_and_cap_from_user_config(self):
        self.assertIsNone(orr.load_config()["spend"]["max_usd_per_call"])
        code, _, err = self.cli("image", "p", "--model", "acme/img-1", "--dry-run")
        self.assertNotIn("CAP", err)
        cfg = self.tmp / "user.json"; cfg.write_text('{"spend": {"max_usd_per_call": 0.01}}')
        with mock.patch.object(orr, "user_config_paths", lambda: [cfg]):
            code, _, err = self.cli("image", "p", "--model", "acme/img-1", "--out", str(self.tmp / "a"))
        self.assertEqual(code, 1)
        self.assertIn("SPEND CAP", err)

    def test_video_estimate_from_skus(self):
        rec = {"pricing_skus": {"duration_seconds_with_audio": "0.10", "duration_seconds_with_audio_4k": "0.30",
                                "duration_seconds_without_audio": "0.08", "duration_seconds_with_audio_720p": "0.05",
                                "input_video_seconds_720p": "9"}}
        self.assertAlmostEqual(orr.estimate_video(rec, 8, "1080p", True), 0.8)
        self.assertAlmostEqual(orr.estimate_video(rec, 8, "720p", True), 0.4)
        self.assertAlmostEqual(orr.estimate_video(rec, 4, "4K", True), 1.2)
        self.assertAlmostEqual(orr.estimate_video(rec, 10, "1080p", False), 0.8)
        self.assertAlmostEqual(orr.estimate_video({"pricing_skus": {"cents_per_second_output": "12",
                                                   "minimum_cents_per_generation": "56"}}, 2), 0.56)
        self.assertIsNone(orr.estimate_video({"pricing_skus": {"video_tokens": "0.00001"}}, 8))

    def test_per_image_prices(self):
        API_SRV.routes["/api/v1/images/models/acme/flux/endpoints"] = ok({"endpoints": [{"pricing": [
            {"billable": "output_image", "unit": "image", "cost_usd": 0.01, "variant": "low_1k"},
            {"billable": "output_image", "unit": "image", "cost_usd": 0.03, "variant": "low_2k"},
            {"billable": "output_image", "unit": "image", "cost_usd": 0.05, "variant": "high_2k"}]}]})
        h = orr.Http(KEY)
        self.assertAlmostEqual(orr.estimate_image(h, "acme/flux", "2K"), 0.05)
        self.assertAlmostEqual(orr.estimate_image(h, "acme/flux", "2K", "low", n=2), 0.06)
        self.assertIsNone(orr.estimate_image(h, "acme/unpriced", "1K"))

    def test_tts_cost_is_settled_not_counted_twice(self):
        self.catalog("tts", [{"id": "acme/tts", "output_modalities": [{"supported_parameters": {}}]}])
        API_SRV.routes["/api/v1/audio/speech"] = ok(MP3, headers={"X-Generation-Id": "gen-9"})
        API_SRV.routes["/api/v1/generation"] = ok({"data": {"total_cost": 0.2}})
        code, out, err = self.cli("tts", "hi", "--model", "acme/tts", "--out", str(self.tmp / "s.mp3"))
        self.assertEqual(code, 0, err)
        self.assertEqual([(e["generation_id"], e["cost"]) for e in self.ledger()], [("gen-9", None)])
        self.cli("cost", "gen-9", "--max-wait", "0"); self.cli("cost", "gen-9", "--max-wait", "0")
        self.assertEqual([(e["generation_id"], e["cost"]) for e in self.ledger()], [("gen-9", 0.2)])


class TestBatch(Base):
    def setUp(self):
        super().setUp()
        self.catalog("image", [{"id": "acme/img-1", "supported_parameters": IMG_SP}, {"id": "acme/img-3"}])
        self.catalog("chat", [{"id": "acme/img-1", "pricing": {"image_output": "0.00003"}},
                              {"id": "acme/img-1:batch", "pricing": {"image_output": "0.000015"}},
                              {"id": "acme/img-3"}])
        API_SRV.routes["/api/v1/images/models/acme/img-1/endpoints"] = ok({"endpoints": [{"pricing": TOKEN_PRICE}]})
        self.prompts = self.tmp / "p.txt"
        self.prompts.write_text('a red cube\n# comment\n{"id": "blue", "prompt": "a blue sphere", "aspect": "16:9"}\n')

    def test_submit_estimates_at_batch_price_and_records(self):
        API_SRV.routes["/api/v1/batches"] = ok({"id": "batch-1", "status": "validating", "provider": "Google AI Studio"}, 202)
        code, out, err = self.cli("batch-images", str(self.prompts), "--model", "acme/img-1", "--out-dir", str(self.tmp))
        self.assertEqual(code, 0, err)
        self.assertIn("ESTIMATE: $0.04368 for 2 image(s) at batch price", err)
        self.assertIn("BATCH_ID: batch-1", out)
        sent = API_SRV.requests("/api/v1/batches")[0]["body"]
        body = json.loads(sent)
        self.assertEqual(list(body)[:2], ["endpoint", "model"])  # requests must come last
        self.assertLess(sent.index(b'"model"'), sent.index(b'"requests"'))
        self.assertEqual(body["endpoint"], "/v1/images/generations")
        self.assertEqual([r["custom_id"] for r in body["requests"]], ["img-0001", "blue"])
        self.assertEqual(body["requests"][1]["body"]["aspect_ratio"], "16:9")
        self.assertEqual(self.ledger()[0]["batch_id"], "batch-1")
        self.assertTrue((self.tmp / "batch-1.manifest.json").is_file())

    def test_chunks_of_100(self):
        self.prompts.write_text("\n".join(f"p{i}" for i in range(150)))
        API_SRV.routes["/api/v1/batches"] = ok({"id": "b"}, 202)
        code, out, err = self.cli("batch-images", str(self.prompts), "--model", "acme/img-1", "--out-dir", str(self.tmp))
        self.assertEqual(code, 0, err)
        self.assertEqual([len(json.loads(r["body"])["requests"]) for r in API_SRV.requests("/api/v1/batches")], [100, 50])

    def test_model_without_batch_variant_is_refused(self):
        code, _, err = self.cli("batch-images", str(self.prompts), "--model", "acme/img-3")
        self.assertEqual(code, 1)
        self.assertIn("no batch variant", err)
        self.assertIn("acme/img-1", err)

    def test_cap_refuses_batch(self):
        code, _, err = self.cli("batch-images", str(self.prompts), "--model", "acme/img-1", "--max-usd", "0.02")
        self.assertEqual(code, 1)
        self.assertIn("SPEND CAP", err)
        self.assertEqual(API_SRV.requests("/api/v1/batches"), [])

    def test_status_downloads_images_and_settles_cost(self):
        orr.ledger_add({"run": None, "batch_id": "batch-2", "cost": None, "estimate": 0.04})
        API_SRV.routes["/api/v1/batches/batch-2"] = ok({"id": "batch-2", "status": "completed", "model": "acme/img-1",
            "request_counts": {"total": 2, "completed": 1, "failed": 1}, "usage": {"cost": 0.017},
            "results": [{"custom_id": "cube", "response": {"status_code": 200, "body": {"data": [
                            {"url": self.api + "/api/v1/batches/media/x", "media_type": "image/png"}]}}},
                        {"custom_id": "bad", "error": {"message": "blocked"}}]})
        API_SRV.routes["/api/v1/batches/media/x"] = ok(PNG)
        code, out, err = self.cli("batch-status", "batch-2", "--out-dir", str(self.tmp / "o"))
        self.assertEqual(code, 0, err)
        self.assertEqual((self.tmp / "o" / "cube.png").read_bytes(), PNG)
        self.assertIn("FAILED: bad", err)
        self.assertIn("COST: $0.017", out)
        self.assertEqual([e["cost"] for e in self.ledger()], [0.017])

    def test_status_pending(self):
        API_SRV.routes["/api/v1/batches/batch-3"] = ok({"id": "batch-3", "status": "in_progress", "request_counts": {}})
        code, out, _ = self.cli("batch-status", "batch-3")
        self.assertEqual(code, 0)
        self.assertIn("PENDING: batch-3", out)


class TestMediaOnly(Base):
    def setUp(self):
        super().setUp()
        API_SRV.routes["/api/v1/chat/completions"] = ok({"choices": [{"message": {"content": "hi"}}]})

    def test_off_by_default(self):
        code, out, err = self.cli("chat", "q", "--model", "acme/llm")
        self.assertEqual(code, 0, err)

    def test_refuses_text_work(self):
        os.environ["OPENROUTER_MEDIA_ONLY"] = "1"
        for args in (("chat", "q", "--model", "acme/llm"), ("embed", "--text", "x", "--model", "acme/emb"),
                     ("raw", "POST", "/chat/completions", "--json", '{"model": "acme/llm"}')):
            code, _, err = self.cli(*args)
            self.assertEqual(code, 1, args)
            self.assertIn("media-only mode", err)
        self.assertEqual(API_SRV.log, [])

    def test_allow_list_and_media_input(self):
        os.environ.update(OPENROUTER_MEDIA_ONLY="1", OPENROUTER_TEXT_ALLOW="^google/gemini")
        code, _, err = self.cli("chat", "check this", "--model", "google/gemini-3-flash")
        self.assertEqual(code, 0, err)
        clip = self.tmp / "clip.mp3"; clip.write_bytes(MP3)
        code, _, err = self.cli("chat", "what is said", "--model", "acme/llm", "--file", str(clip))
        self.assertEqual(code, 0, err)  # listening to audio is media work


if __name__ == "__main__":
    unittest.main()
