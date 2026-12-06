"""Lazy load patcher — chỉ import khi cần."""
from __future__ import annotations

import importlib
import logging

logger = logging.getLogger(__name__)

PATCHER_MAP: dict[str, str] = {
    "license": "patcher.license_patcher",
    "license_reverse": "patcher.license_patcher",
    "license_extreme": "patcher.license_extreme",
    "license_amazon": "patcher.license_extreme",
    "license_samsung": "patcher.license_extreme",
    "pairip": "patcher.pairip_patcher",
    "ads": "patcher.ad_remover",
    "ads_break": "patcher.ads_blocklist",
    "ads_offline": "patcher.ads_blocklist",
    "ads_other": "patcher.ads_blocklist",
    "ads_full_offline": "patcher.ads_blocklist",
    "ads_init_bypass": "patcher.ads_init_bypass",
    "ads_reward": "patcher.ads_reward_patcher",
    "iap_dex": "patcher.iap_bypass",
    "iap_proxy": "patcher.iap_bypass",
    "sig_disable": "patcher.signature_patcher",
    "sig_integrity": "patcher.signature_integrity_patcher",
    "sig_fake_archive": "patcher.signature_fake_archive_patcher",
    "sig_killer": "patcher.signature_killer_patcher",
    "change_perms": "patcher.permission_changer",
    "custom": "patcher.custom_patch",
    "gms_spoof": "patcher.gms_spoofer",
    "event_logger": "patcher.event_logger",
    "aidl_proxy": "patcher.aidl_proxy_patcher",
    "fake_pkg": "patcher.fake_package_patcher",
    "install_dir": "patcher.install_dir_patcher",
    "hosts_block": "patcher.hosts_blocker",
    # Network / TLS
    "net_ssl_pinning": "patcher.ssl_pinning_patcher",
    "net_cleartext": "patcher.manifest_flag_patcher",
    "net_offline": "patcher.net_offline_patcher",
    # UI / capture / prompts
    "ui_flag_secure": "patcher.flag_secure_patcher",
    "ui_force_update": "patcher.force_update_patcher",
    "ui_rating_prompt": "patcher.rating_prompt_patcher",
    # Debug / data access
    "debug_debuggable": "patcher.manifest_flag_patcher",
    "backup_enable": "patcher.manifest_flag_patcher",
    # Anti-analysis / privacy
    "anti_analysis": "patcher.anti_analysis_patcher",
    "privacy_trackers": "patcher.tracker_blocker_patcher",
    "strip_dangerous_perms": "patcher.permission_changer",
    # Integrity (client-side)
    "disable_crc": "patcher.crc_disable_patcher",
    # Native (research stub)
    "native_ssl_unpin": "patcher.native_ssl_patcher",
}

CLASS_NAME_MAP: dict[str, str] = {
    "license": "LicensePatcher",
    "license_reverse": "LicensePatcher",
    "license_extreme": "LicenseExtremePatcher",
    "license_amazon": "LicenseExtremePatcher",
    "license_samsung": "LicenseExtremePatcher",
    "pairip": "PairIPPatcher",
    "ads": "AdRemover",
    "ads_break": "AdsBlocklistPatcher",
    "ads_offline": "AdsBlocklistPatcher",
    "ads_other": "AdsBlocklistPatcher",
    "ads_full_offline": "AdsBlocklistPatcher",
    "ads_init_bypass": "AdsInitBypassPatcher",
    "ads_reward": "AdsRewardPatcher",
    "iap_dex": "IAPBypass",
    "iap_proxy": "IAPBypass",
    "sig_disable": "SignatureVerifyPatcher",
    "sig_integrity": "SignatureIntegrityPatcher",
    "sig_fake_archive": "SignatureFakeArchivePatcher",
    "sig_killer": "SignatureKillerPatcher",
    "change_perms": "PermissionChanger",
    "custom": "CustomPatchApplier",
    "gms_spoof": "GMSSpoofer",
    "event_logger": "EventLogger",
    "aidl_proxy": "AIDLProxyPatcher",
    "fake_pkg": "FakePackagePatcher",
    "install_dir": "InstallDirPatcher",
    "hosts_block": "HostsBlocker",
    # Network / TLS
    "net_ssl_pinning": "SSLPinningPatcher",
    "net_cleartext": "CleartextPatcher",
    "net_offline": "NetOfflinePatcher",
    # UI / capture / prompts
    "ui_flag_secure": "FlagSecurePatcher",
    "ui_force_update": "ForceUpdatePatcher",
    "ui_rating_prompt": "RatingPromptPatcher",
    # Debug / data access
    "debug_debuggable": "DebugDebuggablePatcher",
    "backup_enable": "BackupEnablePatcher",
    # Anti-analysis / privacy
    "anti_analysis": "AntiAnalysisPatcher",
    "privacy_trackers": "TrackerBlockerPatcher",
    "strip_dangerous_perms": "DangerousPermissionStripper",
    # Integrity (client-side)
    "disable_crc": "CRCDisablePatcher",
    # Native (research stub)
    "native_ssl_unpin": "NativeSSLUnpinPatcher",
}

_cache: dict[str, type | None] = {}


def get_patcher_class(mode_name: str):
    """Trả về class patcher hoặc None nếu không có."""
    if mode_name in _cache:
        return _cache[mode_name]

    module_path = PATCHER_MAP.get(mode_name)
    class_name = CLASS_NAME_MAP.get(mode_name)

    if not module_path or not class_name:
        _cache[mode_name] = None
        return None

    try:
        module = importlib.import_module(module_path)
        cls = getattr(module, class_name, None)
        _cache[mode_name] = cls
        return cls
    except Exception as e:
        logger.warning("Failed to load patcher %s: %s", mode_name, e)
        _cache[mode_name] = None
        return None
