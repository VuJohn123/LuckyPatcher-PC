"""Test TrackerBlockerPatcher — analytics SDK entry points stubbed."""
import os
import tempfile

from patcher.tracker_blocker_patcher import TrackerBlockerPatcher


def _patch(tmp: str, rel: str, content: str):
    p = os.path.join(tmp, "smali", *rel.split("/"))
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        f.write(content)
    n = TrackerBlockerPatcher(tmp, log_callback=lambda *_: None).patch()
    with open(p, encoding="utf-8") as f:
        return n, f.read()


def _void_method(name: str, ret: str = "V") -> str:
    return (
        f".method public {name}(Ljava/lang/String;) {ret}\n"
        "    .locals 1\n"
        "    invoke-virtual {}, Lx;->send()V\n"
        "    return-void\n"
        ".end method\n"
    )


def test_firebase_logevent_stubbed():
    with tempfile.TemporaryDirectory() as tmp:
        n, content = _patch(
            tmp, "com/google/firebase/analytics/FirebaseAnalytics.smali",
            _void_method("logEvent"),
        )
        assert n >= 1
        assert "invoke-virtual" not in content


def test_appsflyer_stubbed():
    with tempfile.TemporaryDirectory() as tmp:
        n, _ = _patch(
            tmp, "com/appsflyer/AppsFlyerLib.smali",
            _void_method("trackEvent"),
        )
        assert n >= 1


def test_unrelated_track_untouched():
    # 'track' in a non-SDK class must not be rewritten (path-scoped).
    with tempfile.TemporaryDirectory() as tmp:
        original = _void_method("track")
        n, content = _patch(tmp, "com/example/Music.smali", original)
        assert n == 0
        assert content == original


def test_idempotent():
    with tempfile.TemporaryDirectory() as tmp:
        rel = "com/crashlytics/android/core/CrashlyticsCore.smali"
        w = os.path.join(tmp, "smali", *rel.split("/"))
        os.makedirs(os.path.dirname(w), exist_ok=True)
        with open(w, "w", encoding="utf-8") as f:
            f.write(_void_method("logEvent"))
        p = TrackerBlockerPatcher(tmp, log_callback=lambda *_: None)
        assert p.patch() >= 1
        assert p.patch() == 0
