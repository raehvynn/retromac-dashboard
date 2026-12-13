import datetime as dt
import json
import os
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import aiusage  # noqa: E402


def reply(mid, ts, out, model="claude-opus-5-5", session="sess-aaaa1111"):
    return json.dumps({"type": "assistant", "timestamp": ts, "sessionId": session, "requestId": "req_" + mid,
                       "message": {"id": mid, "model": model, "role": "assistant",
                                   "content": [{"type": "text", "text": "secret words"}],
                                   "usage": {"input_tokens": 10, "cache_read_input_tokens": 100,
                                             "cache_creation_input_tokens": 5, "output_tokens": out}}}) + "\n"


class ModelNames(unittest.TestCase):
    def test_names(self):
        self.assertEqual(aiusage.model_name("claude-opus-5-5"), "opus 5.5")
        self.assertEqual(aiusage.model_name("claude-3-5-haiku-20241022"), "haiku 3.5")
        self.assertEqual(aiusage.model_name("claude-sonnet-4-5-20250929"), "sonnet 4.5")
        self.assertEqual(aiusage.model_name("<synthetic>"), "")


class Limits(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.path = os.path.join(self.tmp, "limits.json")

    def test_save_and_read(self):
        now = time.time()
        payload = {"model": {"id": "claude-opus-5-5"}, "session_id": "x", "workspace": {"current_dir": "/secret"},
                   "rate_limits": {"five_hour": {"used_percentage": 37.4, "resets_at": int(now) + 3600},
                                   "seven_day": {"used_percentage": 120, "resets_at": int(now) + 86400}}}
        saved = aiusage.save_limits(payload, self.path, now=now)
        with open(self.path) as f:
            raw = json.load(f)
        self.assertNotIn("workspace", raw)            # only the numbers are kept
        self.assertEqual(raw["five_hour"]["left"], 62.6)
        self.assertEqual(raw["seven_day"]["left"], 0.0)  # clamped
        got = aiusage.read_limits(self.path, now=now)
        self.assertEqual(got["model"], "opus 5.5")
        self.assertIn("5h 63% left", aiusage.statusline_line(payload, saved))

    def test_passed_reset_reads_as_full(self):
        now = time.time()
        aiusage.save_limits({"rate_limits": {"five_hour": {"used_percentage": 90, "resets_at": int(now) - 10}}},
                            self.path, now=now - 100)
        self.assertEqual(aiusage.read_limits(self.path, now=now)["five_hour"]["left"], 100.0)

    def test_no_limits_keeps_old_file(self):
        aiusage.save_limits({"rate_limits": {"five_hour": {"used_percentage": 10, "resets_at": 0}}}, self.path)
        aiusage.save_limits({"model": {"id": "claude-opus-5-5"}}, self.path)
        self.assertIn("five_hour", aiusage.read_limits(self.path))


class TokenScan(unittest.TestCase):
    def test_incremental_and_dedupe(self):
        root = tempfile.mkdtemp()
        cache = os.path.join(root, "cache.json")
        log = os.path.join(root, "proj", "s.jsonl")
        os.makedirs(os.path.dirname(log))
        ts = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        with open(log, "w") as f:
            f.write(reply("m1", ts, 50) + reply("m1", ts, 50) + '{"type":"user"}\n')
        c = aiusage.update_cache(root, cache)
        today = aiusage.summarize(c)["today"]
        self.assertEqual((today["msgs"], today["out"], today["cr"]), (1, 50, 100))
        with open(log, "a") as f:
            f.write(reply("m2", ts, 7, model="claude-sonnet-5-5", session="sess-bbbb") + '{"partial')
        c = aiusage.update_cache(root, cache)
        s = aiusage.summarize(c)["today"]
        self.assertEqual((s["msgs"], s["out"], s["sessions"]), (2, 57, 2))
        self.assertEqual([m["name"] for m in s["models"]], ["opus 5.5", "sonnet 5.5"])
        with open(cache) as f:
            self.assertNotIn("secret words", f.read())   # no message text is ever stored
        c = aiusage.update_cache(root, cache)             # nothing new: same totals
        self.assertEqual(aiusage.summarize(c)["today"]["out"], 57)


    def test_other_folder_starts_over(self):
        root = tempfile.mkdtemp()
        cache = os.path.join(root, "cache.json")
        os.makedirs(os.path.join(root, "a"))
        ts = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        with open(os.path.join(root, "a", "s.jsonl"), "w") as f:
            f.write(reply("m1", ts, 50))
        aiusage.update_cache(os.path.join(root, "a"), cache)
        c = aiusage.update_cache(os.path.join(root, "missing"), cache)
        self.assertEqual(aiusage.summarize(c)["today"]["msgs"], 0)


class CodexScan(unittest.TestCase):
    def test_incremental_counts_follow_models_and_survive_archiving(self):
        with tempfile.TemporaryDirectory() as root:
            active = os.path.join(root, "sessions", "2026", "12", "12")
            archive = os.path.join(root, "archived_sessions")
            os.makedirs(active)
            os.mkdir(archive)
            name = "rollout-test.jsonl"
            log = os.path.join(active, name)
            cache = os.path.join(root, "cache.json")
            now = dt.datetime.combine(dt.date.today(), dt.time(12)).timestamp()

            def event(kind, payload, at=now):
                ts = dt.datetime.fromtimestamp(at, dt.timezone.utc).isoformat()
                return json.dumps({"type": kind, "timestamp": ts, "payload": payload}) + "\n"

            def token(total, out, at=now, minutes=300, used=20, limit_id="codex"):
                return event("event_msg", {
                    "type": "token_count",
                    "info": {"total_token_usage": {"total_tokens": total},
                             "last_token_usage": {"total_tokens": 100 + out, "input_tokens": 100,
                                                  "cached_input_tokens": 40, "output_tokens": out}},
                    "rate_limits": {"limit_id": limit_id, "primary": {
                        "window_minutes": minutes, "used_percent": used, "resets_at": int(now) + 3600}},
                }, at)

            second = token(250, 35, now + 2, minutes=43200, used=25)
            with open(log, "w") as f:
                f.write(event("turn_context", {"model": "gpt-alpha", "prompt": "private prompt"}))
                f.write(token(115, 15) + token(115, 15, now + 1))
                f.write(event("turn_context", {"model": "gpt-beta"}) + second[:-1])
            first = aiusage.scan_codex(root, cache, now + 3)
            self.assertEqual(first["usage"]["today"]["msgs"], 1)
            self.assertEqual(first["limits"]["as_of"], now + 1)

            with open(log, "a") as f:
                f.write("\n" + token(250, 35, now + 3, limit_id="other"))
            os.rename(log, os.path.join(archive, name))
            got = aiusage.scan_codex(root, cache, now + 3)
            usage = got["usage"]["today"]
            self.assertEqual((usage["sessions"], usage["msgs"], usage["in"], usage["cr"], usage["out"]),
                             (1, 2, 200, 80, 50))
            self.assertEqual([m["name"] for m in usage["models"]], ["gpt-beta", "gpt-alpha"])
            window = got["limits"]["windows"][0]
            self.assertEqual((window["minutes"], window["left"]), (43200, 75))
            self.assertEqual(aiusage.scan_codex(root, cache, now + 3), got)
            with open(cache) as f:
                self.assertNotIn("private prompt", f.read())


class Costs(unittest.TestCase):
    def test_ai_rows_only(self):
        d = tempfile.mkdtemp()
        with open(os.path.join(d, "subscriptions.csv"), "w") as f:
            f.write("name,amount,frequency,day,month,account,owner,category,autopay,cancel_url,notes,file\n"
                    "EXAMPLE AI,9,monthly,1,,,,ai,yes,,,\n"
                    "Chat plan,20,monthly,1,,,,ai,yes,,,\n"
                    "Yearly model,120,yearly,1,3,,,AI,yes,,,\n"
                    "Electric,80,monthly,1,,,,utilities,no,,,\n")
        c = aiusage.ai_costs(d)
        self.assertEqual([p["name"] for p in c["plans"]], ["Chat plan", "Yearly model"])
        self.assertEqual(c["monthly"], 30.0)


class Install(unittest.TestCase):
    def test_install_keeps_other_settings_and_foreign_statusline(self):
        p = os.path.join(tempfile.mkdtemp(), "settings.json")
        with open(p, "w") as f:
            json.dump({"model": "opus"}, f)
        aiusage.install_statusline(p)
        with open(p) as f:
            d = json.load(f)
        self.assertEqual(d["model"], "opus")
        self.assertIn("aiusage.py --statusline", d["statusLine"]["command"])
        aiusage.install_statusline(p, remove=True)
        with open(p) as f:
            self.assertNotIn("statusLine", json.load(f))
        with open(p, "w") as f:
            json.dump({"statusLine": {"type": "command", "command": "my-own-line"}}, f)
        self.assertIn("not touching", aiusage.install_statusline(p))
        with open(p) as f:
            self.assertEqual(json.load(f)["statusLine"]["command"], "my-own-line")


if __name__ == "__main__":
    unittest.main()
