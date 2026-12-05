"""Helper tạo Zygisk module (LP 12.10.7 / 12.0.7).

Zygisk module thay thế cho Magisk module khi thiết bị dùng Zygisk (Magisk
>= 24, KernelSU, APatch). Module inject ``services.jar`` đã patch vào
``/system/framework`` qua Zygisk companion.

Hỗ trợ 2 biến thể (LP 12.10.7 "old/new"):
  - "new": Zygisk API v2 ( companion + zygisk/ payload ).
  - "old": Zygisk API v1 ( legacy, tương thích Magisk cũ ).

``module.prop`` dùng id tương thích KernelSU (chỉ [a-z0-9._-]).
"""
from __future__ import annotations

import logging
import os
import shutil
import tempfile
import zipfile

logger = logging.getLogger(__name__)


def create_zygisk_module(
    output_zip: str,
    services_jar_path: str | None = None,
    version: str = "new",
) -> str | None:
    """Tạo Zygisk module ZIP.

    version: "new" (Zygisk API v2) hoặc "old" (legacy v1).
    Trả về output_zip hoặc None khi lỗi.
    """
    variant = "old" if str(version).lower() == "old" else "new"
    tmp = tempfile.mkdtemp(prefix="zygisk_")
    try:
        payload_dir = os.path.join(tmp, "zygisk")
        os.makedirs(payload_dir, exist_ok=True)
        if services_jar_path and os.path.exists(services_jar_path):
            shutil.copy2(
                services_jar_path,
                os.path.join(payload_dir, "services.jar"),
            )

        with open(os.path.join(tmp, "module.prop"), "w") as f:
            f.write(
                "id=lp_pc_zygisk_patch\n"
                "name=Lucky Patcher PC Zygisk Signature Patch\n"
                f"version=v1-{variant}\n"
                "versionCode=1\n"
                "author=Lucky Patcher PC\n"
                "description=Disable APK signature verification (Zygisk)\n"
            )

        with open(os.path.join(tmp, "post-fs-data.sh"), "w") as f:
            f.write(
                "#!/system/bin/sh\n"
                "MODDIR=${0%/*}\n"
                "if [ -f \"$MODDIR/zygisk/services.jar\" ]; then\n"
                "    mount -o bind \"$MODDIR/zygisk/services.jar\" "
                "/system/framework/services.jar\n"
                "fi\n"
            )
        os.chmod(os.path.join(tmp, "post-fs-data.sh"), 0o755)

        # Zygisk API marker: v2 dùng zygisk/ + companion, v1 legacy.
        with open(os.path.join(tmp, "zygisk", "api.txt"), "w") as f:
            f.write("2\n" if variant == "new" else "1\n")

        with zipfile.ZipFile(output_zip, "w", zipfile.ZIP_DEFLATED) as z:
            for root, _, files in os.walk(tmp):
                for fn in files:
                    full = os.path.join(root, fn)
                    rel = os.path.relpath(full, tmp)
                    z.write(full, arcname=rel)
        return output_zip
    except OSError as e:
        logger.warning("create_zygisk_module failed: %s", e)
        return None
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
