"""Test watermarker — add + check."""
import zipfile

from patcher.watermarker import Watermarker


def test_add_and_check_watermark(tmp_path):
    # Tạo APK giả
    apk = tmp_path / "app.apk"
    with zipfile.ZipFile(apk, "w") as z:
        z.writestr("classes.dex", b"x")

    decompiled = tmp_path / "decompiled"
    decompiled.mkdir()
    (decompiled / "assets").mkdir()

    Watermarker.add_watermark(str(decompiled), ["license"], str(apk))

    # Verify marker file
    marker = decompiled / "assets" / "lp_pc_suite_marker.json"
    assert marker.exists()

    # Đóng gói APK mới với marker và check
    new_apk = tmp_path / "new.apk"
    with zipfile.ZipFile(new_apk, "w") as z:
        z.writestr("assets/lp_pc_suite_marker.json", marker.read_bytes())

    result = Watermarker.check_watermark(str(new_apk))
    assert result is not None
    assert result["patches"] == ["license"]


def test_check_watermark_missing(tmp_path):
    apk = tmp_path / "empty.apk"
    with zipfile.ZipFile(apk, "w") as z:
        z.writestr("classes.dex", b"x")
    assert Watermarker.check_watermark(str(apk)) is None


def test_watermark_version_fingerprint(tmp_path):
    import json

    apk = tmp_path / "app.apk"
    with zipfile.ZipFile(apk, "w") as z:
        z.writestr("classes.dex", b"x")
    decompiled = tmp_path / "decompiled"
    (decompiled / "assets").mkdir(parents=True)

    Watermarker.add_watermark(
        str(decompiled), ["license"], str(apk),
        package="com.example.app",
        version_code="42",
        version_name="1.2.3",
        analyzer_version=18,
    )
    marker = json.loads(
        (decompiled / "assets" / "lp_pc_suite_marker.json").read_text(
            encoding="utf-8"
        )
    )
    assert marker["package"] == "com.example.app"
    assert marker["version_code"] == "42"
    assert marker["version_name"] == "1.2.3"
    assert marker["analyzer_version"] == 18


def test_watermark_omits_absent_fingerprint(tmp_path):
    import json

    apk = tmp_path / "app.apk"
    with zipfile.ZipFile(apk, "w") as z:
        z.writestr("classes.dex", b"x")
    decompiled = tmp_path / "decompiled"
    (decompiled / "assets").mkdir(parents=True)

    Watermarker.add_watermark(str(decompiled), ["ads"], str(apk))
    marker = json.loads(
        (decompiled / "assets" / "lp_pc_suite_marker.json").read_text(
            encoding="utf-8"
        )
    )
    assert "package" not in marker
    assert "version_code" not in marker
    assert "analyzer_version" not in marker
