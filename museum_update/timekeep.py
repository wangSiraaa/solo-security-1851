"""Offline preservation-time authentication for the slot-switching terminal.

A clock is anchored by a signed *sync artifact* (对时件): at local reading
``L0`` the real reference tick was ``R0``, and every later local tick takes a
real duration inside the signed closed interval ``[tick_min, tick_max]``.
Everything else is derived as a closed interval of possible real ticks -- the
clock face alone never authorizes anything.

Trust comes from evidence that actually ran: which sync *version* a terminal
may honour is decided by the generation that actually booted (verified by a
signed pass receipt) plus the component bytes really read from that slot.  A
rollback to a generation that cannot parse a newer sync version makes the
newer version unsupported there, so its old certificate is retained but is no
longer current calibration.  Certs/vouchers are bound to a calibration epoch
that bumps on every genuine boot generation change and every re-sync.

Three clock faults stay distinct: reversal (倒拨, local reading regresses),
unknown epoch (未知纪元, epoch outside the version's known set) and a merely
legal slow clock (合法的慢钟, ``tick_max > 1``) which widens the interval.
"""
from __future__ import annotations

import secrets
from fractions import Fraction
from typing import Any, Dict, List, Optional, Tuple

from .errors import StateError
from .security import sha256_file, sign_payload, verify_signature
from .store import add_event

# version -> booted generations that may honour it + epochs it knows
SYNC_VERSIONS: Dict[str, Dict[str, Any]] = {
    "sync-v5": {"generations": frozenset({5}), "epochs": frozenset({"epoch-5"}),
                "requires": ("system/core.bin", "components/index.pack")},
    "sync-v6": {"generations": frozenset({6}), "epochs": frozenset({"epoch-5", "epoch-6"}),
                "requires": ("system/core.bin", "components/index.pack", "components/reader.pack")},
}
TICK_MIN_LEGAL = Fraction(1, 4)
TICK_MAX_LEGAL = Fraction(4, 1)


def F(value: Any) -> Fraction:
    if isinstance(value, Fraction):
        return value
    if isinstance(value, str):
        return Fraction(value)
    if isinstance(value, int):
        return Fraction(value)
    if isinstance(value, float):
        return Fraction(value).limit_denominator(10 ** 6)
    raise StateError(f"无法解析区间数: {value!r}")


def fstr(value: Fraction) -> str:
    return f"{value.numerator}/{value.denominator}"


def _tz(state: Dict[str, Any], machine_id: str) -> Dict[str, Any]:
    tk = state.get("timekeeping")
    if not tk:
        raise StateError("状态未包含时刻认证数据；请重新 init")
    try:
        return tk["machines"][machine_id]
    except KeyError as exc:
        raise StateError(f"未知机器号: {machine_id}") from exc


def initialize_timekeeping(state: Dict[str, Any]) -> Dict[str, Any]:
    tk: Dict[str, Any] = {
        "schema": "museum-timekeeping/v1",
        "timekeeper_secret": secrets.token_hex(32),
        "authorities": {
            "time-desk-1": {"secret": secrets.token_hex(32),
                            "versions": sorted(SYNC_VERSIONS), "note": "受信对时席"}
        },
        "machines": {},
        "cases": {},
        "releases": [],
    }
    for mid, machine in state["machines"].items():
        active = machine["slots"].get(machine["active_slot"], {})
        tk["machines"][mid] = {
            "anchors": [],
            "current_anchor": None,
            "calibration_id": 0,
            "last_booted_generation": active.get("generation"),
            "faults": [],
            "certificates": [],
            "vouchers": [],
        }
    state["timekeeping"] = tk
    return tk


def observe_boot_change(store, state: Dict[str, Any], machine_id: str) -> None:
    """Bump the calibration epoch whenever the actually-booted generation changes."""
    tk = state.get("timekeeping")
    if not tk or machine_id not in tk["machines"]:
        return
    t = tk["machines"][machine_id]
    active = state["machines"][machine_id]["slots"].get(
        state["machines"][machine_id]["active_slot"], {}
    )
    gen = active.get("generation")
    prev = t.get("last_booted_generation")
    t["last_booted_generation"] = gen
    if prev is not None and gen is not None and prev != gen:
        t["calibration_id"] = int(t.get("calibration_id", 0)) + 1
        add_event(store, state, "time_recalibrated_by_boot",
                  f"实启代次 {prev}→{gen}：时刻校准纪元推进，旧取时证/时段券不再为当前校准。",
                  machine_id=machine_id, old_generation=prev, new_generation=gen)


def _read_components(store, machine: Dict[str, Any], slot_name: str) -> Tuple[bool, str]:
    slot = machine["slots"].get(slot_name)
    if not slot or not slot.get("file_digests"):
        return False, f"{slot_name} 槽无已记录组件"
    base = store.slot_dir(machine["id"], slot_name)
    for rel, expected in slot["file_digests"].items():
        path = base / rel
        if not path.is_file():
            return False, f"真正读不到组件 {rel}"
        if sha256_file(path) != expected:
            return False, f"实际组件字节与槽记录不符: {rel}"
    return True, "实读组件与槽记录一致"


def trust_context(store, state: Dict[str, Any], machine_id: str) -> Dict[str, Any]:
    """Derive allowed sync versions from the actual boot receipt + read bytes."""
    machine = state["machines"][machine_id]
    last = machine.get("last_boot") or {}
    receipt = None
    for r in machine.get("receipts", []):
        if r.get("receipt_id") == last.get("receipt_id"):
            receipt = r
            break
    boot_ok = False
    booted_generation = None
    booted_slot = None
    why = "无实启凭据"
    if receipt and receipt.get("result") == "pass" and verify_signature(
        machine["device_secret"], receipt
    ):
        if (
            receipt.get("machine") == machine_id
            and receipt.get("slot") == last.get("slot")
            and receipt.get("generation") == last.get("generation")
        ):
            boot_ok = True
            booted_generation = int(receipt["generation"])
            booted_slot = receipt["slot"]
            why = "实启回执签名、机器、槽位、代次均相符"
    components_ok = False
    comp_detail = "无实启槽"
    if booted_slot:
        components_ok, comp_detail = _read_components(store, machine, booted_slot)
    allowed: List[str] = []
    if boot_ok and components_ok:
        present = set(machine["slots"][booted_slot]["file_digests"].keys())
        for ver, info in SYNC_VERSIONS.items():
            if booted_generation in info["generations"] and set(info["requires"]) <= present:
                allowed.append(ver)
    epochs: set = set()
    for ver in allowed:
        epochs |= set(SYNC_VERSIONS[ver]["epochs"])
    return {
        "verified_boot": boot_ok,
        "components_ok": components_ok,
        "booted_generation": booted_generation,
        "booted_slot": booted_slot,
        "allowed_versions": allowed,
        "allowed_epochs": sorted(epochs),
        "trust_ok": bool(allowed),
        "detail": why if not boot_ok else comp_detail,
        "calibration_id": int(_tz(state, machine_id).get("calibration_id", 0)),
    }


def _validate_artifact(state, tc: Dict[str, Any], machine_id: str, art: Dict[str, Any]) -> Dict[str, Any]:
    """Return {'ok':bool,'fault':code,'detail':...,'anchor':...}."""

    def bad(code: str, detail: str) -> Dict[str, Any]:
        return {"ok": False, "fault": code, "detail": detail}

    if not tc["verified_boot"]:
        return bad("BOOT_UNVERIFIED", f"没有可验的实启凭据：{tc['detail']}")
    if not tc["components_ok"]:
        return bad("COMPONENTS_UNVERIFIED", tc["detail"])
    if art.get("machine") != machine_id:
        return bad("SYNC_MACHINE_MISMATCH", "对时件机器号不符")
    version = art.get("version")
    if version not in SYNC_VERSIONS:
        return bad("UNKNOWN_SYNC_VERSION", f"未知对时版本 {version!r}")
    authority = art.get("authority")
    auth = state["timekeeping"]["authorities"].get(authority)
    if not auth:
        return bad("UNTRUSTED_SYNC", f"非受信对时席 {authority!r}")
    if version not in auth.get("versions", []):
        return bad("UNTRUSTED_SYNC", f"该对时席不据此版本签件")
    if not verify_signature(auth["secret"], art):
        return bad("SYNC_SIGNATURE_INVALID", "对时件签名无效")
    if version not in tc["allowed_versions"]:
        # The component actually read cannot tell this sync version apart.
        return bad(
            "SYNC_VERSION_UNSUPPORTED",
            f"实启第 {tc['booted_generation']} 代组件无法辨认 {version}；旧证不能作为当前校准",
        )
    info = SYNC_VERSIONS[version]
    epoch = art.get("epoch")
    if epoch not in info["epochs"]:
        return bad("UNKNOWN_EPOCH", f"纪元 {epoch!r} 不在 {version} 已知纪元 {sorted(info['epochs'])}")
    try:
        tmin = F(art.get("tick_min"))
        tmax = F(art.get("tick_max"))
        cfrom = F(art.get("certified_from"))
        cuntil = F(art.get("certified_until"))
        r0 = int(art.get("reference_tick"))
        l0 = int(art.get("local_reading"))
    except (StateError, ValueError, TypeError) as exc:
        return bad("MALFORMED_ARTIFACT", str(exc))
    if not (TICK_MIN_LEGAL <= tmin <= tmax <= TICK_MAX_LEGAL):
        return bad("ILLEGAL_TICK_INTERVAL", f"tick 区间 [{fstr(tmin)},{fstr(tmax)}] 越界")
    if cfrom > cuntil or not (cfrom <= r0 <= cuntil):
        return bad("MALFORMED_ARTIFACT", "认证整段未覆盖参考拍")
    if tmax <= 1 and tmin >= 1:
        rate = "exact"
    elif tmax > 1 and tmin >= 1:
        rate = "slow_legal"
    elif tmax <= 1 and tmin < 1:
        rate = "fast_legal"
    else:
        rate = "mixed_legal"
    anchor = {
        "sync_id": art.get("sync_id") or f"SYNC-{machine_id}-{len(_tz(state, machine_id)['anchors']) + 1}",
        "machine": machine_id,
        "version": version,
        "epoch": epoch,
        "authority": authority,
        "reference_tick": r0,
        "local_reading": l0,
        "tick_min": fstr(tmin),
        "tick_max": fstr(tmax),
        "certified_from": fstr(cfrom),
        "certified_until": fstr(cuntil),
        "clock_rate": rate,
        "signature": art.get("signature"),
    }
    return {"ok": True, "fault": None, "detail": f"对时件有效（{rate}）", "anchor": anchor}


def make_sync_artifact(state, *, machine: str, version: str, epoch: str, reference_tick: int,
                       local_reading: int, tick_min: Any, tick_max: Any,
                       certified_from: Any, certified_until: Any,
                       authority: str = "time-desk-1", sync_id: Optional[str] = None) -> Dict[str, Any]:
    """Sign a sync artifact with the trusted time desk (demo/tests helper)."""
    secret = state["timekeeping"]["authorities"][authority]["secret"]
    art = {
        "schema": "museum-sync-artifact/v1",
        "sync_id": sync_id or f"SYNC-{machine}-{reference_tick}-{local_reading}",
        "machine": machine,
        "version": version,
        "epoch": epoch,
        "authority": authority,
        "reference_tick": int(reference_tick),
        "local_reading": int(local_reading),
        "tick_min": fstr(F(tick_min)),
        "tick_max": fstr(F(tick_max)),
        "certified_from": fstr(F(certified_from)),
        "certified_until": fstr(F(certified_until)),
    }
    art["signature"] = sign_payload(secret, art)
    return art


def real_interval(anchor: Dict[str, Any], reading: int) -> Optional[Tuple[Fraction, Fraction]]:
    l0 = int(anchor["local_reading"])
    if reading < l0:
        return None  # local reading regressed -> reversal, cannot map forward
    n = reading - l0
    r0 = Fraction(anchor["reference_tick"])
    return (r0 + n * F(anchor["tick_min"]), r0 + n * F(anchor["tick_max"]))


def _interval_json(iv: Optional[Tuple[Fraction, Fraction]]) -> Any:
    if iv is None:
        return None
    return {"low": fstr(iv[0]), "high": fstr(iv[1]),
            "low_num": float(iv[0]), "high_num": float(iv[1])}


def ingest_sync(store, state, machine_id: str, artifact: Dict[str, Any]) -> Dict[str, Any]:
    tc = trust_context(store, state, machine_id)
    t = _tz(state, machine_id)
    result = _validate_artifact(state, tc, machine_id, artifact)
    if not result["ok"]:
        fault = {
            "sync_id": artifact.get("sync_id"),
            "fault": result["fault"],
            "detail": result["detail"],
            "version": artifact.get("version"),
            "epoch": artifact.get("epoch"),
        }
        t["faults"].append(fault)
        add_event(store, state, "sync_rejected",
                  f"对时件被拒（{result['fault']}）：{result['detail']}",
                  machine_id=machine_id, fault=result["fault"], sync_id=fault["sync_id"])
        store.save(state)
        return {"ok": False, "fault": result["fault"], "detail": result["detail"]}
    anchor = result["anchor"]
    prev = None
    if t.get("current_anchor"):
        prev = next((a for a in reversed(t["anchors"]) if a["sync_id"] == t["current_anchor"]), None)
    if prev and int(anchor["local_reading"]) < int(prev["local_reading"]):
        fault = {"sync_id": anchor["sync_id"], "fault": "REVERSAL",
                 "detail": f"本地读数 {anchor['local_reading']} 低于上次 {prev['local_reading']}：钟被倒拨"}
        t["faults"].append(fault)
        add_event(store, state, "sync_rejected", f"倒拨：{fault['detail']}",
                  machine_id=machine_id, fault="REVERSAL")
        store.save(state)
        return {"ok": False, "fault": "REVERSAL", "detail": fault["detail"]}
    anchor["calibration_id"] = int(t.get("calibration_id", 0)) + 1
    anchor["seq"] = len(t["anchors"]) + 1
    t["anchors"].append(anchor)
    t["current_anchor"] = anchor["sync_id"]
    t["calibration_id"] = anchor["calibration_id"]
    add_event(store, state, "sync_ingested",
              f"对时件 {anchor['sync_id']} 生效：参考拍 {anchor['reference_tick']}，本地 {anchor['local_reading']}，"
              f"每拍真实时长 [{anchor['tick_min']},{anchor['tick_max']}]（{anchor['clock_rate']}）。",
              machine_id=machine_id, sync_id=anchor["sync_id"], version=anchor["version"],
              epoch=anchor["epoch"], calibration_id=anchor["calibration_id"])
    store.save(state)
    return {"ok": True, "anchor": anchor, "calibration_id": anchor["calibration_id"]}


def current_anchor(state, machine_id: str) -> Optional[Dict[str, Any]]:
    t = _tz(state, machine_id)
    if not t.get("current_anchor"):
        return None
    for a in reversed(t["anchors"]):
        if a["sync_id"] == t["current_anchor"]:
            return a
    return None


def _require_current(store, state, machine_id: str) -> Tuple[Dict[str, Any], Dict[str, Any], Dict[str, Any]]:
    tc = trust_context(store, state, machine_id)
    if not tc["trust_ok"]:
        raise StateError(f"{machine_id} 无可用实启时刻信任：{tc['detail']}")
    anchor = current_anchor(state, machine_id)
    if not anchor:
        raise StateError(f"{machine_id} 尚无对时件锚点")
    if anchor["version"] not in tc["allowed_versions"]:
        raise StateError(
            f"当前实启第 {tc['booted_generation']} 代组件不辨认 {anchor['version']}；旧证/旧锚不是当前校准"
        )
    t = _tz(state, machine_id)
    if int(anchor.get("calibration_id", -1)) != int(t["calibration_id"]):
        raise StateError("锚点已不是当前校准")
    return tc, anchor, t


def _sign_doc(state, doc: Dict[str, Any]) -> Dict[str, Any]:
    body = {k: v for k, v in doc.items() if k != "signature"}
    doc["signature"] = sign_payload(state["timekeeping"]["timekeeper_secret"], body)
    return doc


def ensure_certificate(state, machine_id: str, case: Dict[str, Any], anchor: Dict[str, Any]) -> Dict[str, Any]:
    """Return a current signed take-time certificate for (case, current anchor)."""
    t = _tz(state, machine_id)
    cal = int(t["calibration_id"])
    for c in t["certificates"]:
        if c.get("case_id") == case["case_id"] and c.get("calibration_id") == cal:
            return c
    doc = {
        "schema": "museum-time-certificate/v1",
        "certificate_id": f"TC-{machine_id}-{len(t['certificates']) + 1:04d}",
        "machine": machine_id,
        "case_id": case["case_id"],
        "cabinet": case["cabinet"],
        "item": case["item"],
        "version": anchor["version"],
        "epoch": anchor["epoch"],
        "anchor_id": anchor["sync_id"],
        "calibration_id": cal,
        "booted_generation": t.get("last_booted_generation"),
        "certified_from": anchor["certified_from"],
        "certified_until": anchor["certified_until"],
        "issued_shift": int(state["clock"]["shift"]),
        "status": "current",
    }
    _sign_doc(state, doc)
    t["certificates"].append(doc)
    return doc


def issue_certificate(store, state, machine_id: str, case_id: str) -> Dict[str, Any]:
    case = _case(state, case_id)
    tc, anchor, t = _require_current(store, state, machine_id)
    doc = ensure_certificate(state, machine_id, case, anchor)
    add_event(store, state, "time_certificate_issued",
              f"取时证 {doc['certificate_id']}：基于 {anchor['sync_id']}（{anchor['version']}/{anchor['epoch']}），校准纪元 {doc['calibration_id']}。",
              machine_id=machine_id, certificate_id=doc["certificate_id"], case_id=case_id)
    store.save(state)
    return doc


def issue_cabinet_voucher(store, state, machine_id: str, cabinet: str,
                          guard_ticks: Optional[int] = None) -> Dict[str, Any]:
    """Segment voucher for one cabinet, usable offline over the proven whole segment.

    The prompt asks to hand *each cabinet* one local segment voucher so it can
    keep trading after the sync desk disconnects.  The voucher records the full
    local span whose *entire* mapped interval stays inside the signed certified
    segment (``local_range``), but only declares a tighter ``usable_local_until``
    as releasable.  Edge ticks between the two stay unused: a clock that may
    drift more reserves more edge ticks rather than trusting the hard boundary.
    """
    tc, anchor, t = _require_current(store, state, machine_id)
    lo_tick = F(anchor["tick_min"])
    hi_tick = F(anchor["tick_max"])
    l0 = int(anchor["local_reading"])
    cuntil = F(anchor["certified_until"])
    if hi_tick <= 0:
        raise StateError("对时区间非法，不能发时段券")
    # Largest local reading whose whole interval stays inside the certified segment.
    full_until = l0 + int((cuntil - Fraction(anchor["reference_tick"])) / hi_tick)
    if full_until < l0:
        full_until = l0
    uncertain = hi_tick != 1 or lo_tick != 1
    if guard_ticks is None:
        guard_ticks = 1 if uncertain else 0
    usable_until = max(l0, full_until - int(guard_ticks))
    doc = {
        "schema": "museum-time-voucher/v1",
        "voucher_id": f"TV-{machine_id}-{len(t['vouchers']) + 1:04d}",
        "machine": machine_id,
        "cabinet": cabinet,
        "version": anchor["version"],
        "epoch": anchor["epoch"],
        "anchor_id": anchor["sync_id"],
        "calibration_id": int(t["calibration_id"]),
        "reference_tick": int(anchor["reference_tick"]),
        "local_reading": l0,
        "tick_min": anchor["tick_min"],
        "tick_max": anchor["tick_max"],
        "certified_from": anchor["certified_from"],
        "certified_until": anchor["certified_until"],
        "local_range": [l0, full_until],
        "usable_local_until": usable_until,
        "edge_guard_ticks": int(guard_ticks),
        "issued_shift": int(state["clock"]["shift"]),
        "status": "current",
        "offline_ok": True,
    }
    _sign_doc(state, doc)
    t["vouchers"].append(doc)
    add_event(store, state, "segment_voucher_issued",
              f"时段券 {doc['voucher_id']} 发柜 {cabinet}：覆盖本地 [{l0},{full_until}]，可放行至 {usable_until}"
              f"（保留 {guard_ticks} 个边缘拍不用）；仅限已证整段，断网可续业。",
              machine_id=machine_id, voucher_id=doc["voucher_id"], cabinet=cabinet)
    store.save(state)
    return doc


def issue_voucher(store, state, machine_id: str, case_id: str, guard_ticks: Optional[int] = None) -> Dict[str, Any]:
    """Convenience: issue a cabinet voucher for the cabinet named by ``case_id``."""
    case = _case(state, case_id)
    return issue_cabinet_voucher(store, state, machine_id, case["cabinet"], guard_ticks)


def _case(state, case_id: str) -> Dict[str, Any]:
    try:
        return state["timekeeping"]["cases"][case_id]
    except KeyError as exc:
        raise StateError(f"未知阅档案号: {case_id}") from exc


def open_case(state, *, case_id: str, cabinet: str, item: str, permit_start: int,
              permit_end: int, borrower: str, site: str, seal: str,
              machine: Optional[str] = None) -> Dict[str, Any]:
    if permit_start > permit_end:
        raise StateError("许可起始拍不得晚于截止拍")
    case = {
        "case_id": case_id,
        "cabinet": cabinet,
        "item": item,
        "permit_start": int(permit_start),
        "permit_end": int(permit_end),
        "borrower": borrower,
        "site": site,
        "seal": seal,
        "machine": machine,
        "granted_to": None,
        "opened_shift": int(state["clock"]["shift"]),
    }
    state["timekeeping"]["cases"][case_id] = case
    return case


def _hold(case: Optional[Dict[str, Any]], code: str, detail: str, **extra: Any) -> Dict[str, Any]:
    out = {"ok": False, "action": "hold", "reason_code": code, "detail": detail,
           "signable_order": "hold-recalibrate", "case_id": case["case_id"] if case else None}
    out.update(extra)
    return out


def _current_voucher(state, machine_id: str, cabinet: str) -> Optional[Dict[str, Any]]:
    t = _tz(state, machine_id)
    cal = int(t["calibration_id"])
    for v in t["vouchers"]:
        if v.get("cabinet") == cabinet and int(v.get("calibration_id", -1)) == cal:
            return v
    return None


def review_cabinet(store, state, *, machine_id: str, case_id: str, reading: int,
                   site: str, seal: str, method: str = "near",
                   near_sync: Optional[Dict[str, Any]] = None,
                   by: str = "timekeeper") -> Dict[str, Any]:
    """Decide a definite readable release.  Clock face alone is never a basis."""
    tc = trust_context(store, state, machine_id)
    if not tc["trust_ok"]:
        return _hold(None, "TRUST_CONTEXT_INVALID", f"实启信任不成立：{tc['detail']}")
    case = _case(state, case_id)
    if case.get("machine") and case["machine"] != machine_id:
        return _hold(case, "CASE_MACHINE_MISMATCH", "案号与柜台不符")
    if site != case["site"]:
        return _hold(case, "SITE_MISMATCH", f"具名现场不符：期望 {case['site']}")
    if seal != case["seal"]:
        return _hold(case, "SEAL_MISMATCH", f"现场卷封不符：期望 {case['seal']}")
    if case.get("granted_to"):
        return _hold(case, "ALREADY_ISSUED", f"本次已领人：{case['granted_to']}")

    basis: Optional[str] = None
    doc_version: Optional[str] = None
    doc_epoch: Optional[str] = None
    if method == "voucher":
        v = _current_voucher(state, machine_id, case["cabinet"])
        if not v:
            return _hold(case, "VOUCHER_STALE_OR_MISSING",
                         "无与当前校准相符的时段券；旧券不能作为当前校准（断对时席只能凭已发券）")
        if v["version"] not in tc["allowed_versions"]:
            return _hold(case, "VERSION_UNSUPPORTED_BY_COMPONENT",
                         f"实启第 {tc['booted_generation']} 代不辨认 {v['version']}；券不足")
        vlo = int(v["local_range"][0])
        vfull = int(v["local_range"][1])
        vhi = int(v["usable_local_until"])
        if reading < vlo or reading > vfull:
            return _hold(case, "OUTSIDE_VOUCHER", f"本地读数 {reading} 不在券覆盖段 [{vlo},{vfull}]")
        if reading > vhi:
            return _hold(case, "EDGE_TICK_NEEDS_RECAL",
                         f"本地读数 {reading} 落在券保留的边缘拍（可用至 {vhi}，留了 {v['edge_guard_ticks']} 拍不用）")
        snap = {"reference_tick": v["reference_tick"], "local_reading": v["local_reading"],
                "tick_min": v["tick_min"], "tick_max": v["tick_max"]}
        interval = real_interval(snap, reading)
        cfrom, cuntil = F(v["certified_from"]), F(v["certified_until"])
        basis = v["voucher_id"]
        cert_id = v["voucher_id"]
        doc_version, doc_epoch = v["version"], v["epoch"]
    else:
        anchor = current_anchor(state, machine_id)
        if not anchor:
            return _hold(case, "NO_ANCHOR", "无对时件锚点")
        if anchor["version"] not in tc["allowed_versions"]:
            return _hold(case, "VERSION_UNSUPPORTED_BY_COMPONENT",
                         f"实启第 {tc['booted_generation']} 代不辨认 {anchor['version']}；旧证不足")
        interval = real_interval(anchor, reading)
        if interval is None:
            return _hold(case, "REVERSAL", f"本地读数 {reading} 低于锚点 {anchor['local_reading']}：倒拨，不能前推")
        cfrom, cuntil = F(anchor["certified_from"]), F(anchor["certified_until"])
        # Edge tick outside the base certified segment: need a verifiable near sync.
        if (interval[0] < cfrom or interval[1] > cuntil):
            if near_sync is None:
                return _hold(case, "NEEDS_NEAR_SYNC",
                             "边缘拍超出已证段且与见证钟失联：疑义案暂收，候近拍对时件")
            res = _validate_artifact(state, tc, machine_id, near_sync)
            if not res["ok"]:
                return _hold(case, "NEAR_SYNC_INVALID", res["detail"], fault=res["fault"])
            anchor = res["anchor"]
            if anchor["version"] not in tc["allowed_versions"]:
                return _hold(case, "VERSION_UNSUPPORTED_BY_COMPONENT", "近拍对时件版本不受支持")
            interval = real_interval(anchor, reading)
            if interval is None:
                return _hold(case, "REVERSAL", "近拍对时件与本地读数相互倒拨")
            cfrom, cuntil = F(anchor["certified_from"]), F(anchor["certified_until"])
            basis = anchor["sync_id"]
        cert = ensure_certificate(state, machine_id, case, anchor)
        cert_id = cert["certificate_id"]
        doc_version, doc_epoch = anchor["version"], anchor["epoch"]
        if basis is None:
            basis = anchor["sync_id"]

    lo, hi = interval
    pstart, pend = int(case["permit_start"]), int(case["permit_end"])
    if hi < lo:
        return _hold(case, "MALFORMED_INTERVAL", "区间非法")
    # Order: certification first, then permit edges.
    if lo < cfrom or hi > cuntil:
        return _hold(case, "UNCERTIFIED_WINDOW", f"可能时拍 [{fstr(lo)},{fstr(hi)}] 超出已证段 [{fstr(cfrom)},{fstr(cuntil)}]")
    if hi > pend:
        return _hold(case, "EXPIRED", f"可能时拍上界 {fstr(hi)} 越过许可截止 {pend}")
    if lo < pstart:
        return _hold(case, "EARLY", f"可能时拍下界 {fstr(lo)} 早于许可起始 {pstart}")

    # Every compatible tick is inside the permit and the certified segment.
    case["granted_to"] = case["borrower"]
    record = {
        "release_id": f"RL-{machine_id}-{len(state['timekeeping']['releases']) + 1:04d}",
        "case_id": case_id,
        "cabinet": case["cabinet"],
        "item": case["item"],
        "borrower": case["borrower"],
        "reading": int(reading),
        "interval": _interval_json((lo, hi)),
        "permit": [pstart, pend],
        "certified": [fstr(cfrom), fstr(cuntil)],
        "method": method,
        "version": doc_version,
        "epoch": doc_epoch,
        "based_on_document": basis,
        "document_kind": "segment_voucher" if method == "voucher" else "time_certificate",
        "certificate_id": cert_id,
        "site": site,
        "seal": seal,
        "by": by,
        "shift": int(state["clock"]["shift"]),
    }
    state["timekeeping"]["releases"].append(record)
    add_event(store, state, "archive_released",
              f"交确定可读件 {case['item']}：可能时拍 [{fstr(lo)},{fstr(hi)}] 全在许可 [{pstart},{pend}] 内；"
              f"依据 {record['document_kind']} {basis}。",
              machine_id=machine_id, case_id=case_id, item=case["item"], basis=basis)
    store.save(state)
    return {"ok": True, "action": "release", "reason_code": "RELEASED", "signable_order": "release-definite",
            "detail": "所有可相容时拍均在许可与已证段内，交确定可读件", "release": record,
            "case_id": case_id, "interval": _interval_json((lo, hi)),
            "document_kind": record["document_kind"], "based_on_document": basis}


def reconstruct(state, machine_id: Optional[str] = None) -> Dict[str, Any]:
    """Retained pre-recalibration cases plus current ones, with signature detail."""
    tk = state["timekeeping"]
    cases: List[Dict[str, Any]] = []
    for cid, case in tk["cases"].items():
        if machine_id and case.get("machine") and case["machine"] != machine_id:
            continue
        machines = [machine_id] if machine_id else list(tk["machines"])
        certs = []
        vouchers = []
        for mid in machines:
            t = tk["machines"].get(mid)
            if not t:
                continue
            for c in t["certificates"]:
                if c.get("case_id") == cid:
                    certs.append({"id": c["certificate_id"], "calibration_id": c["calibration_id"],
                                  "status": "current" if c["calibration_id"] == t["calibration_id"] else "retained",
                                  "signature": c["signature"], "version": c["version"], "epoch": c["epoch"]})
            for v in t["vouchers"]:
                if v.get("cabinet") == case["cabinet"]:
                    vouchers.append({"id": v["voucher_id"], "calibration_id": v["calibration_id"],
                                     "status": "current" if v["calibration_id"] == t["calibration_id"] else "retained",
                                     "signature": v["signature"], "version": v["version"], "epoch": v["epoch"],
                                     "local_range": v["local_range"], "usable_local_until": v["usable_local_until"]})
        releases = [r for r in tk["releases"] if r["case_id"] == cid]
        cases.append({"case": case, "certificates": certs, "vouchers": vouchers, "releases": releases})
    return {"cases": cases, "releases": tk["releases"]}
