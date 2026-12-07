"""End-to-end test of the site: login, pairing, sync, rules, commands. Run: python tests/test_server.py"""
import json, os, subprocess, sys, tempfile, time, urllib.request, urllib.error

SRV = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "server", "parentlock_server.py")
tmp = tempfile.mkdtemp()
db = os.path.join(tmp, "db.sqlite")
port = "18765"
subprocess.run([sys.executable, SRV, "set-password", "--db", db], input=b"testpass123\n", check=True)
p = subprocess.Popen([sys.executable, SRV, "serve", "--db", db, "--port", port])
time.sleep(1.5)
BASE = f"http://127.0.0.1:{port}"
cookie = None

def post(path, body=None, token=None, expect=200):
    global cookie
    req = urllib.request.Request(BASE + path, data=json.dumps(body or {}).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    if cookie: req.add_header("Cookie", cookie)
    if token: req.add_header("Authorization", "Bearer " + token)
    try:
        r = urllib.request.urlopen(req)
        code, data = r.status, json.loads(r.read())
        sc = r.headers.get("Set-Cookie")
        if sc and sc.startswith("sid="): cookie = sc.split(";")[0]
    except urllib.error.HTTPError as e:
        code, data = e.code, json.loads(e.read())
    assert code == expect, (path, code, data)
    return data

try:
    assert urllib.request.urlopen(BASE + "/").status == 200
    post("/api/dashboard", expect=401)
    post("/api/login", {"password": "wrong"}, expect=403)
    post("/api/login", {"password": "testpass123"})
    d = post("/api/dashboard"); assert d["paired"] is False
    post("/api/sync", {}, token="bogus", expect=401)
    code = post("/api/pair/new")["code"]
    post("/api/pair", {"code": "000000"}, expect=403)
    tok = post("/api/pair", {"code": code})["token"]
    post("/api/pair", {"code": code}, expect=403)  # one-time

    phone_cfg = {"limit": 120, "sleep_s": 1290, "sleep_e": 420, "allowed": ["org.telegram.messenger"],
                 "blocked": [], "applimits": {"com.google.android.youtube": 30}, "locked": False, "filter": False}
    r = post("/api/sync", {"base_ver": 0, "config": phone_cfg, "state": {"mode": "normal", "headline": "Осталось 1 ч",
             "usedMs": 1800000, "limitMin": 120, "bonusMin": 0, "day": "2026-11-22",
             "usage": {"com.google.android.youtube": 1200000},
             "apps": [{"p": "com.google.android.youtube", "l": "YouTube"}]},
             "events": [{"ts": 1, "text": "Телефон включён"}],
             "requests": [{"id": "r1", "type": "time", "text": "", "ts": 2}],
             "locations": [{"ts": int(time.time()*1000), "lat": 55.75, "lon": 37.62, "acc": 12}]}, token=tok)
    assert r["ver"] == 1 and r["config"]["limit"] == 120, r

    # parent changes rules + approves request + sends command
    post("/api/config", {"config": {"limit": 90, "blocked": ["com.evil"]}})
    post("/api/request", {"id": "r1", "approve": True, "min": 30})
    post("/api/command", {"type": "locate"})
    post("/api/command", {"type": "rm -rf"}, expect=400)

    # stale phone edit (base_ver 1 while server is 2) must lose
    r = post("/api/sync", {"base_ver": 1, "config": dict(phone_cfg, limit=999), "state": {"day": "2026-11-22"}}, token=tok)
    assert r["ver"] == 2 and r["config"]["limit"] == 90 and r["config"]["blocked"] == ["com.evil"], r
    types = [c["type"] for c in r["commands"]]
    assert types == ["bonus", "notify", "locate"], types
    r = post("/api/sync", {"base_ver": 2, "state": {"day": "2026-11-22"}}, token=tok)
    assert r["commands"] == [], r  # delivered once

    d = post("/api/dashboard")
    assert d["paired"] and d["lastLocation"]["lat"] == 55.75
    assert d["requests"][0]["status"] == "approved"
    assert any("включён" in e["text"] for e in d["events"])
    assert d["state"]["apps"][0]["l"] == "YouTube", "apps kept when not resent"
    assert d["days"][0]["day"] == "2026-11-22"

    # device settings, permissions, new commands
    post("/api/config", {"config": {"apk": True, "debug": "yes", "limit_we": 180, "sleep_we_s": 1380, "sleep_we_e": 540,
                                    "perm_policy": 2, "perms": {"com.x": {"camera": 2, "mic": 1, "bogus": 1, "sms": 7}}}})
    cfg = post("/api/dashboard")["config"]
    assert cfg["apk"] is True and cfg["debug"] is True and cfg["play_free"] is False, cfg
    assert cfg["vpn"] is False and cfg["dns"] is False, "VPN and DNS are locked by default"
    post("/api/config", {"config": {"vpn": True, "dns": True}})
    cfg = post("/api/dashboard")["config"]
    assert cfg["vpn"] is True and cfg["dns"] is True and cfg["apk"] is True, cfg
    assert cfg["limit_we"] == 180 and cfg["sleep_we_s"] == 1380 and cfg["perm_policy"] == 2, cfg
    assert cfg["perms"] == {"com.x": {"camera": 2, "mic": 1}}, cfg["perms"]
    assert cfg["limit"] == 90, "partial update keeps other keys"
    post("/api/command", {"type": "ring"})
    post("/api/command", {"type": "uninstall", "pkg": "com.x"})
    post("/api/command", {"type": "update"}, expect=400)  # no apk on server yet
    r = post("/api/sync", {"base_ver": 0, "state": {"day": "2026-11-22"}}, token=tok)
    assert [c["type"] for c in r["commands"]] == ["ring", "uninstall"] and r["commands"][1]["pkg"] == "com.x", r

    # commands after an app update wait for the next sync
    apk = os.path.join(os.path.dirname(SRV), "app.apk")
    created = not os.path.exists(apk)
    if created:
        open(apk, "wb").write(b"fake")
    try:
        post("/api/command", {"type": "locate"})
        post("/api/command", {"type": "update"})
        post("/api/command", {"type": "setup_off"})
        r = post("/api/sync", {"base_ver": 0, "state": {"day": "2026-11-22"}}, token=tok)
        assert [c["type"] for c in r["commands"]] == ["locate", "update"], r["commands"]
        r = post("/api/sync", {"base_ver": 0, "state": {"day": "2026-11-22"}}, token=tok)
        assert [c["type"] for c in r["commands"]] == ["setup_off"], r["commands"]
    finally:
        if created:
            os.remove(apk)

    # detailed activity, places, day view
    import calendar
    day = "2026-12-01"
    t0 = calendar.timegm(time.strptime(day, "%Y-%m-%d")) * 1000 - 180 * 60_000  # local midnight, UTC+3
    post("/api/config", {"config": {"places": [{"name": "Дом", "lat": 55.75, "lon": 37.62, "r": 100},
                                               {"name": "Школа", "lat": 55.76, "lon": 37.64, "r": 150},
                                               {"name": "", "lat": 1, "lon": 1}]}})
    assert [p["name"] for p in post("/api/dashboard")["config"]["places"]] == ["Дом", "Школа"]
    act = {"sessions": [["com.game", t0 + 3600_000, t0 + 3 * 3600_000],
                        ["__screen__", t0 + 3600_000, t0 + 3 * 3600_000]],
           "unlocks": [t0 + 3600_000, t0 + 7200_000], "attempts": [t0 + 7300_000]}
    post("/api/sync", {"base_ver": 0, "state": {"day": day, "tzOffset": 180}, "activity": act,
                       "locations": [{"ts": t0 + 8 * 3600_000, "lat": 55.75, "lon": 37.62, "acc": 10},
                                     {"ts": t0 + 9 * 3600_000, "lat": 55.76, "lon": 37.64, "acc": 10}]}, token=tok)
    # the same session again, now longer (the phone re-sends open sessions) + a duplicate unlock
    act["sessions"][0][2] = t0 + 4 * 3600_000
    post("/api/sync", {"base_ver": 0, "state": {"day": day, "tzOffset": 180}, "activity": act}, token=tok)
    dd = post("/api/day", {"day": day})
    game = [s for s in dd["sessions"] if s[0] == "com.game"]
    assert game == [["com.game", t0 + 3600_000, t0 + 4 * 3600_000]], game
    assert dd["unlocks"] == [t0 + 3600_000, t0 + 7200_000] and dd["attempts"] == [t0 + 7300_000], dd
    assert len(dd["track"]) == 2 and dd["start"] == t0
    texts = [e["text"] for e in dd["events"]]
    assert "Пришёл: Дом" in texts and "Ушёл: Дом" in texts and "Пришёл: Школа" in texts, texts
    assert any("заблокированное" in t for t in texts), texts
    assert post("/api/day", {"day": "nonsense"}, expect=400)
    # phone uploading its rules must not wipe the site-only places
    ver = post("/api/dashboard")["configVer"]
    post("/api/sync", {"base_ver": ver, "config": phone_cfg, "state": {"day": day}}, token=tok)
    assert len(post("/api/dashboard")["config"]["places"]) == 2

    # second parent
    d = post("/api/dashboard"); assert d["me"] == 1 and d["hasSecond"] is False
    post("/api/password2", {"current": "wrong", "new": "secondpass1"}, expect=403)
    post("/api/password2", {"current": "testpass123", "new": "testpass123"}, expect=400)  # same as main
    post("/api/password2", {"current": "testpass123", "new": "secondpass1"})
    assert post("/api/dashboard")["hasSecond"] is True
    main_cookie = cookie
    cookie = None
    post("/api/login", {"password": "secondpass1"})
    d = post("/api/dashboard"); assert d["me"] == 2, d["me"]
    post("/api/command", {"type": "bonus", "min": 15})                          # can manage the phone
    post("/api/password2", {"current": "secondpass1", "new": "x" * 10}, expect=403)  # can't manage passwords
    post("/api/password", {"old": "secondpass1", "new": "testpass123"}, expect=400)  # can't take main's password
    post("/api/password", {"old": "secondpass1", "new": "secondpass2"})
    post("/api/dashboard", expect=401)                                           # own sessions dropped
    cookie = main_cookie
    assert post("/api/dashboard")["me"] == 1, "main parent's session survives second's change"
    post("/api/password2", {"current": "testpass123", "new": ""})                # delete
    cookie = None
    post("/api/login", {"password": "secondpass2"}, expect=403)
    post("/api/login", {"password": "testpass123"})

    post("/api/password", {"old": "nope", "new": "newpass1234"}, expect=403)
    post("/api/password", {"old": "testpass123", "new": "newpass1234"})
    post("/api/dashboard", expect=401)  # sessions dropped
    print("ALL SERVER TESTS PASSED")
finally:
    p.terminate()

