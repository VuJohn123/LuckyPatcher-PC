"""Test AdRemover default component stripping + idempotency."""
import os
import tempfile

from patcher.ad_remover import AdRemover


def _w(path: str, content: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)


def _r(path: str) -> str:
    with open(path, encoding="utf-8") as f:
        return f.read()


def _manifest() -> str:
    return (
        '<manifest xmlns:android="http://schemas.android.com/apk/res/android"'
        ' package="com.example.app">\n'
        '    <application>\n'
        '        <activity android:name="com.google.android.gms.ads.AdActivity"'
        ' android:configChanges="keyboard"/>\n'
        '        <activity'
        ' android:name="com.facebook.ads.AudienceNetworkActivity"/>\n'
        '        <activity android:name="com.example.app.MainActivity"/>\n'
        '    </application>\n'
        '</manifest>\n'
    )


def test_default_ad_activities_removed():
    with tempfile.TemporaryDirectory() as tmp:
        _w(os.path.join(tmp, "AndroidManifest.xml"), _manifest())
        p = AdRemover(tmp, log_callback=lambda *_: None)
        assert p.patch() >= 1
        m = _r(os.path.join(tmp, "AndroidManifest.xml"))
        assert "gms.ads.AdActivity" not in m
        assert "AudienceNetworkActivity" not in m
        assert "com.example.app.MainActivity" in m


def test_paired_activity_with_children_removed():
    with tempfile.TemporaryDirectory() as tmp:
        _w(os.path.join(tmp, "AndroidManifest.xml"), (
            '<manifest package="com.x">\n'
            '    <application>\n'
            '        <activity android:name="com.unity3d.ads.view.'
            'UnityAdsFullscreenActivity">\n'
            '            <intent-filter>\n'
            '                <action android:name="android.intent.action.VIEW"/>\n'
            '            </intent-filter>\n'
            '        </activity>\n'
            '    </application>\n'
            '</manifest>\n'
        ))
        p = AdRemover(tmp, log_callback=lambda *_: None)
        assert p.patch() >= 1
        assert "UnityAdsFullscreenActivity" not in _r(
            os.path.join(tmp, "AndroidManifest.xml")
        )


def test_idempotent():
    with tempfile.TemporaryDirectory() as tmp:
        _w(os.path.join(tmp, "AndroidManifest.xml"), _manifest())
        assert AdRemover(tmp, log_callback=lambda *_: None).patch() >= 1
        assert AdRemover(tmp, log_callback=lambda *_: None).patch() == 0


def test_clean_manifest_no_change():
    with tempfile.TemporaryDirectory() as tmp:
        clean = (
            '<manifest package="com.x">\n    <application>\n'
            '        <activity android:name="com.x.Main"/>\n'
            '    </application>\n</manifest>\n'
        )
        _w(os.path.join(tmp, "AndroidManifest.xml"), clean)
        assert AdRemover(tmp, log_callback=lambda *_: None).patch() == 0
        assert _r(os.path.join(tmp, "AndroidManifest.xml")) == clean
