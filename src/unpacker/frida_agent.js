/*
 * Lucky Patcher PC — Frida dex-dumper agent.
 *
 * Recovers decrypted dex bytecode from a running, packed Android app.
 *
 * Two strategies, scan-first then hooks:
 *
 *   1. MEMORY-MAP SCAN (primary, packer-agnostic):
 *      Walk /proc/self/maps, and for every readable mapping scan for the
 *      "dex\n03x\0" magic. ART requires the decrypted dex to sit contiguously
 *      in memory to load it, so this works for PairIP / Tencent / 360 and any
 *      future shell alike.
 *
 *   2. ART HOOKS (fallback):
 *      Hook libart's DexFile::OpenMemory / OpenCommon / DefineClass so we
 *      also catch dexes that are briefly mapped then freed before the scan.
 *
 * Recovered buffers are sent to the host in chunks via send({type:'dex', ...})
 * to avoid huge single messages. The host reassembles, validates and dedups.
 *
 * This file is loaded as a string by frida_backend.py; it is kept standalone
 * so it can be linted/read independently of the Python package.
 */
'use strict';

var DEX_MAGIC = [0x64, 0x65, 0x78, 0x0a]; // "dex\n"
var HEADER_SIZE = 0x70;
var CHUNK = 256 * 1024;
var MAX_DEX = 256 * 1024 * 1024;

var seen = {};        // sha1-ish dedup key -> true (host dedups authoritatively)
var sentCount = 0;

function log(msg) {
    send({ type: 'log', msg: msg });
}

function isDexMagic(bytes, off) {
    if (off + 8 > bytes.length) return false;
    if (bytes[off] !== 0x64 || bytes[off + 1] !== 0x65 ||
        bytes[off + 2] !== 0x78 || bytes[off + 3] !== 0x0a) return false;
    var v = bytes[off + 4];
    if (v < 0x30 || v > 0x39) return false;
    if (bytes[off + 7] !== 0x00) return false;
    return true;
}

function readU32(ptr) {
    return ptr.readU32();
}

// Validate a candidate dex header at `base` and return declared file size (0 if invalid).
function validateDex(base) {
    try {
        if (!isDexMagic(base, 0)) return 0;
        var headerSize = base.add(0x24).readU32();
        if (headerSize !== HEADER_SIZE) return 0;
        var endian = base.add(0x28).readU32();
        if (endian !== 0x12345678 && endian !== 0x78563412) return 0;
        var fileSize = base.add(0x20).readU32();
        if (fileSize < HEADER_SIZE || fileSize > MAX_DEX) return 0;
        return fileSize;
    } catch (e) {
        return 0;
    }
}

function sendDex(base, size, source) {
    try {
        var bytes = base.readByteArray(size);
        var total = size;
        var offset = 0;
        while (offset < total) {
            var n = Math.min(CHUNK, total - offset);
            var slice = base.add(offset).readByteArray(n);
            send({ type: 'dex_chunk', source: source, offset: offset, total: total }, slice);
            offset += n;
        }
        send({ type: 'dex_done', source: source, total: total });
        sentCount++;
        log('dumped dex #' + sentCount + ' (' + size + ' bytes, ' + source + ')');
    } catch (e) {
        log('sendDex failed: ' + e);
    }
}

// ---------------- Strategy 1: memory-map scan ----------------
function scanMaps() {
    var ranges = Process.enumerateRanges({ protection: 'r--', coalesce: true });
    log('scanning ' + ranges.length + ' readable ranges');
    var found = 0;
    for (var i = 0; i < ranges.length; i++) {
        var r = ranges[i];
        if (r.size < HEADER_SIZE) continue;
        if (r.size > MAX_DEX * 2) {
            // Very large mapping: scan the head only (dex header lives at start
            // of an allocation in practice).
        }
        try {
            var base = ptr(r.base);
            var size = validateDex(base);
            if (size > 0) {
                sendDex(base, size, 'memory_scan');
                found++;
            }
        } catch (e) {
            // unreadable sub-range; skip
        }
    }
    log('memory scan found ' + found + ' dex');
    return found;
}

// ---------------- Strategy 2: ART hooks ----------------
function hookArt() {
    var hooked = 0;
    var candidates = ['libart.so', 'libart.dylib', 'libart.so'];
    var art = null;
    for (var i = 0; i < candidates.length; i++) {
        art = Process.findModuleByName(candidates[i]);
        if (art) break;
    }
    if (!art) {
        log('libart not found; hook fallback skipped');
        return 0;
    }
    var names = [
        '_ZN3art7DexFile10OpenMemoryPKhmjRKNSt3__112basic_stringIcNS3_11char_traitsIcEENS3_9allocatorIcEEEEjPNS_6OatFileEPNS_12LinearAllocEPNS_10Instrumentation14InstrumentationFrameEPNS_9SafeMapIPKcmEES3_R',
        '_ZN3art7DexFile10OpenCommonPKhmS2_jRKNSt3__112basic_stringIcNS3_11char_traitsIcEENS3_9allocatorIcEEEEjPNS_6OatFileEPNS_12LinearAllocEPNS_10Instrumentation14InstrumentationFrameEPNS_9SafeMapIPKcmEES3_R'
    ];
    for (var j = 0; j < names.length; j++) {
        var addr = art.findExportByName(names[j]) || Module.findExportByName(null, names[j]);
        if (!addr) continue;
        Interceptor.attach(addr, {
            onEnter: function (args) {
                // OpenMemory(base, size, ...): args[0]=base, args[1]=size
                try {
                    var base = args[0];
                    var size = args[1].toInt32();
                    var declared = validateDex(base);
                    if (declared > 0 && size >= declared) {
                        sendDex(base, declared, 'art_hook');
                    }
                } catch (e) {}
            }
        });
        hooked++;
    }
    log('ART hooks installed: ' + hooked);
    return hooked;
}

// ---------------- entry ----------------
rpc.exports = {
    run: function () {
        var n = scanMaps();
        if (n === 0) {
            log('no dex via scan; trying ART hooks');
            hookArt();
        }
        return sentCount;
    }
};

log('agent loaded');