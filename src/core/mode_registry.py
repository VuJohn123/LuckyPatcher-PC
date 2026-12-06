"""Đăng ký mode + nhóm song song."""
from __future__ import annotations

MODE_MAP: dict[str, str] = {
    # License
    "license:auto_dex": "license",
    "license:auto": "license",
    "license:dex": "license",
    "license:reverse_auto": "license_reverse",
    "license:reverse": "license_reverse",
    "license:extreme": "license_extreme",
    "license:manual": "license",
    "license:amazon": "license_amazon",
    "license:samsung": "license_samsung",
    # PairIP (Google Automatic Integrity Protection) — static tier
    "pairip:bypass": "pairip",
    "license:pairip": "pairip",
    # Ads
    "ads:remove_links": "ads",
    "ads:remove": "ads",
    "ads:links": "ads_break",
    "ads:break_receiver": "ads_break",
    "ads:offline": "ads_offline",
    "ads:other": "ads_other",
    "ads:full_offline": "ads_full_offline",
    "ads:init_bypass": "ads_init_bypass",
    "ads:reward": "ads_reward",
    # IAP
    "iap:support_lvl_inapp": "iap_proxy",
    "iap:dex": "iap_dex",
    "iap:proxy": "iap_proxy",
    "iap:update": "iap_update",
    # Signature
    "signature:disable_verify": "sig_disable",
    "signature:remove_integrity": "sig_integrity",
    "signature:fake_archive": "sig_fake_archive",
    "signature:killer": "sig_killer",
    # Resign
    "resign:change_name": "resign_name",
    "resign:change_version": "resign_version",
    "resign:change_min_sdk": "resign_min_sdk",
    "resign:change_target_sdk": "resign_target_sdk",
    "resign:change_shared_id": "resign_shared_id",
    "resign:copy_signature": "resign_copy_sig",
    "resign:original_signature": "resign_original",
    # Shortcut modes
    "perms:change": "change_perms",
    # Network / TLS
    "net:ssl_pinning": "net_ssl_pinning",
    "net:cleartext": "net_cleartext",
    "net:offline": "net_offline",
    # UI / capture / prompts
    "ui:flag_secure": "ui_flag_secure",
    "ui:force_update": "ui_force_update",
    "ui:rating_prompt": "ui_rating_prompt",
    # Debug / data access
    "debug:debuggable": "debug_debuggable",
    "backup:enable": "backup_enable",
    # Anti-analysis / privacy
    "anti:analysis": "anti_analysis",
    "privacy:trackers": "privacy_trackers",
    "privacy:strip_dangerous_perms": "strip_dangerous_perms",
    # Integrity (client-side)
    "integrity:disable_crc": "disable_crc",
    # Native (research stub)
    "native:ssl_unpin": "native_ssl_unpin",
    "backup": "backup",
    "save_purchase": "save_purchase",
    "auto_repeat": "auto_repeat",
    "sig_disable": "sig_disable",
    "sig_integrity": "sig_integrity",
    "sig_fake_archive": "sig_fake_archive",
    "sig_killer": "sig_killer",
    "sig_zip_disable": "sig_zip_disable",
    "clone": "clone",
    "cloud_patch": "cloud_patch",
    "iap_update": "iap_update",
    "gms_spoof": "gms_spoof",
    "event_logger": "event_logger",
    "fake_pkg": "fake_pkg",
    "install_dir": "install_dir",
    "hosts_block": "hosts_block",
    "modded_play": "modded_play",
}

PARALLEL_GROUPS: dict[str, list[str]] = {
    "license_group": ["license", "license_reverse", "license_extreme",
                      "license_amazon", "license_samsung"],
    "ads_group": ["ads", "ads_break", "ads_offline", "ads_other",
                  "ads_full_offline", "ads_init_bypass", "ads_reward"],
    "sig_group": ["sig_disable", "sig_integrity", "sig_fake_archive",
                  "sig_killer"],
    # Manifest editors all write AndroidManifest.xml — serialize them so
    # concurrent writes through FileContentCache don't clobber each other.
    "manifest_group": ["debug_debuggable", "backup_enable", "net_cleartext",
                       "pairip", "strip_dangerous_perms"],
}


def get_mode_group(mode_name: str) -> str | None:
    for group, modes in PARALLEL_GROUPS.items():
        if mode_name in modes:
            return group
    return None
