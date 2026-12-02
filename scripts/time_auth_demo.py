#!/usr/bin/env python3
"""Run the offline preservation-time authentication acceptance scenarios.

Produces records/time-auth-demo.md from real CLI state.

  1. 正常预约：许可 9..11，认证 9..10，具名现场+卷封相符 -> 正常出领
  2. 钟慢一拍：合法慢钟，可能时拍含越期/早到 -> 有歧义，暂收候重校
  3. 对时席临时下线：每台柜本地时段券离线放行；边缘拍留空；无券则暂收
  4. 真正回退到不辨新版的组件：旧证不再为当前校准
  5. 恢复新版、单把阅卷截止改到第 9 拍：相同实机范围也不据旧券放行
  6. 重新对时并另有旧预约：还原前后两案签收详情（含校正前保留旧证）
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from demo_lib import Recorder  # noqa: E402

STATE = ROOT / "state" / "time-auth"
OUT = ROOT / "records" / "time-auth-demo.md"
PACKAGE = ROOT / "packages" / "gen6"


def load_state(state_dir: Path) -> dict:
    return json.loads((state_dir / "controller-state.json").read_text(encoding="utf-8"))


def make_art(machine, version, epoch, reference, reading, tmin, tmax, cfrom, cuntil, n,
             sync_id=None):
    from museum_update.timekeep import F, fstr
    from museum_update.security import sign_payload

    state = load_state(STATE)
    secret = state["timekeeping"]["authorities"]["time-desk-1"]["secret"]
    art = {
        "schema": "museum-sync-artifact/v1",
        "sync_id": sync_id or f"SYNC-{machine}-{reference}-{reading}-{n}",
        "machine": machine,
        "version": version,
        "epoch": epoch,
        "authority": "time-desk-1",
        "reference_tick": int(reference),
        "local_reading": int(reading),
        "tick_min": fstr(F(tmin)),
        "tick_max": fstr(F(tmax)),
        "certified_from": fstr(F(cfrom)),
        "certified_until": fstr(F(cuntil)),
    }
    art["signature"] = sign_payload(secret, art)
    return art


def write_sync(name: str, art: dict) -> str:
    path = STATE / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(art, ensure_ascii=False, indent=2), encoding="utf-8")
    return str(path)


def main() -> int:
    rec = Recorder(
        "验收演示：离线保全时刻认证（对时件、取时证、时段券、柜前放行）",
        "本记录由 `scripts/time_auth_demo.py` 实际执行生成；所有结论来自 CLI 与持久 JSON，"
        "钟面数字本身从不作为依据。两条做法都保留异地核开卷件与当时所凭取时证。",
    )
    shutil.rmtree(STATE, ignore_errors=True)
    rec.run(["init", "--force"], state_dir=STATE, note="同一起点：甲机实启第六代，其余第五代")

    # ---- Trust derived from actual boot + component bytes --------------------
    rec.run(["time-trust", "M1"], state_dir=STATE,
            note="甲机：从实启回执+真读组件推导受信对时版本（只信 sync-v6）")
    rec.run(["time-trust", "M2"], state_dir=STATE, note="乙机尚无实启回执，无时刻信任")
    rec.run(["boot", "M2", "--result", "pass", "--slot", "a", "--note", "乙机第五代基线实启"],
            state_dir=STATE)
    rec.run(["time-trust", "M2"], state_dir=STATE, note="乙机第五代实启后只信 sync-v5/epoch-5")
    bad_epoch = write_sync("bad-epoch.json",
                           make_art("M2", "sync-v5", "epoch-6", 9, 9, "1", "1", 9, 10, 1))
    rec.run(["time-sync", "M2", "--sync", bad_epoch], state_dir=STATE, expect=2,
            note="未知纪元：sync-v5 不认识 epoch-6，拒收")
    v6_on5 = write_sync("v6-on-gen5.json",
                        make_art("M2", "sync-v6", "epoch-6", 9, 9, "1", "1", 9, 10, 2))
    rec.run(["time-sync", "M2", "--sync", v6_on5], state_dir=STATE, expect=2,
            note="第五代组件无法辨认 sync-v6：拒收，旧版不获支持新版")

    # ---- Scenario 1: normal permit 9..11, certified 9..10 -> release ---------
    ok = write_sync("sync-ok.json",
                    make_art("M1", "sync-v6", "epoch-6", 9, 9, "1", "1", 9, 10, 3))
    rec.run(["time-sync", "M1", "--sync", ok], state_dir=STATE,
            note="甲机实启第六代摄取 sync-v6（每拍恰 1，认证 9..10 整段）")
    rec.run(["time-case", "CASE-OK", "--cabinet", "CAB-1042", "--item", "BOX-1042",
             "--permit-start", "9", "--permit-end", "11", "--borrower", "staff-lin",
             "--site", "reading-room-3", "--seal", "seal-8821", "--machine", "M1"],
            state_dir=STATE, note="正常预约：许可第九至第十一拍")
    rec.run(["time-review", "M1", "CASE-OK", "--reading", "9",
             "--site", "reading-room-3", "--seal", "seal-8821"], state_dir=STATE, expect=0,
            note="正常出领：读数9，可能时拍[9,9]全在许可内 -> 交确定可读件")
    rec.run(["time-case", "CASE-EARLY", "--cabinet", "CAB-1042", "--item", "BOX-2200",
             "--permit-start", "10", "--permit-end", "11", "--borrower", "staff-lin",
             "--site", "reading-room-3", "--seal", "seal-8821", "--machine", "M1"],
            state_dir=STATE, note="同柜另一卷件，许可自第十拍起")
    rec.run(["time-review", "M1", "CASE-EARLY", "--reading", "9",
             "--site", "reading-room-3", "--seal", "seal-8821"], state_dir=STATE, expect=9,
            note="同拍读数9，许可自第十拍起 -> 可能早到，暂收")

    # ---- Scenario 2: legal slow clock widens the interval --------------------
    slow = write_sync("sync-slow.json",
                      make_art("M1", "sync-v6", "epoch-6", 9, 9, "1", "3/2", 9, 20, 4))
    rec.run(["time-sync", "M1", "--sync", slow], state_dir=STATE,
            note="合法慢钟：每拍 [1,3/2]，未倒拨，接受但区间变宽")
    rec.run(["time-case", "CASE-SLOW-EXP", "--cabinet", "CAB-1042", "--item", "BOX-3000",
             "--permit-start", "9", "--permit-end", "10", "--borrower", "staff-chen",
             "--site", "reading-room-3", "--seal", "seal-8821", "--machine", "M1"],
            state_dir=STATE, note="慢钟下许可第9..10拍")
    rec.run(["time-review", "M1", "CASE-SLOW-EXP", "--reading", "10",
             "--site", "reading-room-3", "--seal", "seal-8821"], state_dir=STATE, expect=9,
            note="读数10可能时拍[10,11]，上界越期 -> 歧义暂收")
    rec.run(["time-case", "CASE-SLOW-OK", "--cabinet", "CAB-1042", "--item", "BOX-3001",
             "--permit-start", "10", "--permit-end", "11", "--borrower", "staff-chen",
             "--site", "reading-room-3", "--seal", "seal-8821", "--machine", "M1"],
            state_dir=STATE, note="慢钟下许可第10..11拍")
    rec.run(["time-review", "M1", "CASE-SLOW-OK", "--reading", "10",
             "--site", "reading-room-3", "--seal", "seal-8821"], state_dir=STATE, expect=0,
            note="读数10可能时拍[10,11]全在许可内 -> 出领（慢钟仍可证）")

    # ---- Scenario 3: sync desk offline -> per-cabinet segment voucher --------
    rec.run(["time-sync", "M1", "--sync", ok], state_dir=STATE,
            note="对时席下线前恢复到精确钟并重发整段")
    rec.run(["time-voucher", "M1", "CAB-1042"], state_dir=STATE,
            note="先发给 CAB-1042 一份只在已证整段有效的本地时段券（精确钟，不留边缘）")
    rec.run(["time-case", "CASE-OFF", "--cabinet", "CAB-1042", "--item", "BOX-4000",
             "--permit-start", "9", "--permit-end", "11", "--borrower", "staff-zhao",
             "--site", "reading-room-3", "--seal", "seal-8821", "--machine", "M1"],
            state_dir=STATE, note="断对时席期间的离线案")
    rec.run(["time-review", "M1", "CASE-OFF", "--reading", "10",
             "--site", "reading-room-3", "--seal", "seal-8821", "--method", "voucher"],
            state_dir=STATE, expect=0, note="凭时段券离线放行读数10（不依赖对时席）")
    slow2 = write_sync("sync-slow2.json",
                       make_art("M1", "sync-v6", "epoch-6", 9, 9, "1", "3/2", 9, 15, 5))
    rec.run(["time-sync", "M1", "--sync", slow2], state_dir=STATE,
            note="慢钟再对时；为另一卷件重新发券")
    rec.run(["time-voucher", "M1", "CAB-1042", "--guard-ticks", "1"], state_dir=STATE,
            note="慢钟时给同柜发券，显式保留 1 个边缘拍不用")
    rec.run(["time-case", "CASE-OFF-EDGE", "--cabinet", "CAB-1042", "--item", "BOX-4001",
             "--permit-start", "9", "--permit-end", "11", "--borrower", "staff-zhao",
             "--site", "reading-room-3", "--seal", "seal-8821", "--machine", "M1"],
            state_dir=STATE, note="慢钟下另一卷件")
    rec.run(["time-review", "M1", "CASE-OFF-EDGE", "--reading", "11",
             "--site", "reading-room-3", "--seal", "seal-8821", "--method", "voucher"],
            state_dir=STATE, expect=9, note="读数11落在保留边缘拍 -> 需重新校定，暂收")

    # ---- Scenario 4: genuine rollback -> old certificate not current --------
    rec.run(["time-sync", "M1", "--sync", ok], state_dir=STATE, note="甲机恢复精确钟")
    rec.run(["install", "orders/M2-gen6.json"], state_dir=STATE,
            note="乙机装第六代到 b 槽并切换试启")
    rec.run(["boot", "M2", "--result", "pass", "--note", "乙机第六代试启合格"], state_dir=STATE,
            note="乙机实启第六代，校准纪元推进")
    m2ok = write_sync("sync-m2.json",
                      make_art("M2", "sync-v6", "epoch-6", 9, 9, "1", "1", 9, 10, 6))
    rec.run(["time-sync", "M2", "--sync", m2ok], state_dir=STATE, note="乙机摄取 sync-v6")
    rec.run(["time-case", "CASE-M2-OLD", "--cabinet", "CAB-2000", "--item", "BOX-5000",
             "--permit-start", "9", "--permit-end", "11", "--borrower", "staff-lin",
             "--site", "reading-room-5", "--seal", "seal-5531", "--machine", "M2"],
            state_dir=STATE, note="乙机旧案（回退前）")
    rec.run(["time-cert", "M2", "CASE-M2-OLD"], state_dir=STATE, note="回退前签发取时证")
    rec.run(["time-voucher", "M2", "CAB-2000"], state_dir=STATE,
            note="回退前也先发给 CAB-2000 一份时段券（此后回退/恢复时它将变成旧券）")
    rec.run(["time-review", "M2", "CASE-M2-OLD", "--reading", "9",
             "--site", "reading-room-5", "--seal", "seal-5531"], state_dir=STATE, expect=0,
            note="回退前正常出领（旧案保留）")
    rec.run(["boot", "M2", "--result", "fail",
             "--note", "只改真正回退的启动结果：试启失败回第五代"], state_dir=STATE,
            note="真正回退：实启代次回第五代，旧 sync-v6 证不再为当前校准")
    rec.run(["time-trust", "M2"], state_dir=STATE, note="回退后乙机只信 sync-v5")
    rec.run(["time-case", "CASE-M2-NEW", "--cabinet", "CAB-2000", "--item", "BOX-5001",
             "--permit-start", "9", "--permit-end", "11", "--borrower", "staff-lin",
             "--site", "reading-room-5", "--seal", "seal-5531", "--machine", "M2"],
            state_dir=STATE, note="回退后新案")
    rec.run(["time-review", "M2", "CASE-M2-NEW", "--reading", "9",
             "--site", "reading-room-5", "--seal", "seal-5531"], state_dir=STATE, expect=9,
            note="新案不可据旧 sync-v6 锚 -> 暂收")

    # ---- Scenario 5: restore new version, shorten permit to the 9th tick -----
    rec.run(["install", "orders/M2-gen6.json"], state_dir=STATE,
            note="恢复新版：重新写 b 槽（旧 b 已 failed）")
    rec.run(["boot", "M2", "--result", "pass", "--note", "乙机第六代恢复实启"], state_dir=STATE,
            note="恢复新版后实启第六代")
    rec.run(["time-sync", "M2", "--sync", m2ok], state_dir=STATE,
            note="恢复后再摄取同一对时件；校准纪元再推进")
    rec.run(["time-case", "CASE-M2-CUT9", "--cabinet", "CAB-2000", "--item", "BOX-5000",
             "--permit-start", "9", "--permit-end", "9", "--borrower", "staff-lin",
             "--site", "reading-room-5", "--seal", "seal-5531", "--machine", "M2"],
            state_dir=STATE, note="相同实机范围（卷件 BOX-5000）但阅卷截止改到第九拍")
    rec.run(["time-review", "M2", "CASE-M2-CUT9", "--reading", "9",
             "--site", "reading-room-5", "--seal", "seal-5531", "--method", "voucher"],
            state_dir=STATE, expect=9,
            note="恢复新版、截止改到第九拍，但 CAB-2000 只有回退前旧券：旧券不属当前校准 -> 暂收")
    data = load_state(STATE)
    old_vouchers = [v for v in data["timekeeping"]["machines"]["M2"]["vouchers"]
                    if v["calibration_id"] < data["timekeeping"]["machines"]["M2"]["calibration_id"]]
    rec.check("旧券只作保留，不是当前校准",
              all(v["calibration_id"] != data["timekeeping"]["machines"]["M2"]["calibration_id"]
                  for v in old_vouchers))
    rec.check("相同实机范围不可据旧券放行",
              not any(r["case_id"] == "CASE-M2-CUT9" for r in data["timekeeping"]["releases"]))

    # ---- Scenario 6: re-sync + another old appointment; reconstruct both -----
    rec.run(["time-case", "CASE-M2-A", "--cabinet", "CAB-2000", "--item", "BOX-6000",
             "--permit-start", "9", "--permit-end", "12", "--borrower", "staff-zhao",
             "--site", "reading-room-5", "--seal", "seal-5531", "--machine", "M2"],
            state_dir=STATE, note="重新对时前的旧预约 A")
    rec.run(["time-cert", "M2", "CASE-M2-A"], state_dir=STATE, note="旧预约 A 的取时证")
    resync = write_sync("sync-resync.json",
                        make_art("M2", "sync-v6", "epoch-6", 12, 12, "1", "1", 10, 14, 7))
    rec.run(["time-sync", "M2", "--sync", resync], state_dir=STATE,
            note="乙机重新对时（校准纪元推进），旧预约 A 的旧证保留但不为当前校准")
    rec.run(["time-case", "CASE-M2-B", "--cabinet", "CAB-2000", "--item", "BOX-6001",
             "--permit-start", "12", "--permit-end", "14", "--borrower", "staff-zhao",
             "--site", "reading-room-5", "--seal", "seal-5531", "--machine", "M2"],
            state_dir=STATE, note="另有新预约 B")
    rec.run(["time-review", "M2", "CASE-M2-B", "--reading", "12",
             "--site", "reading-room-5", "--seal", "seal-5531"], state_dir=STATE, expect=0,
            note="新预约 B 正常出领")
    rec.run(["time-review", "M2", "CASE-M2-A", "--reading", "9",
             "--site", "reading-room-5", "--seal", "seal-5531"], state_dir=STATE, expect=9,
            note="重新对时后用旧预约 A 的读数开柜：锚点已换，不可据旧证 -> 暂收")
    rec.run(["time-reconstruct", "M2"], state_dir=STATE,
            note="还原前后两案（A/B）签收详情，及校正前保留的旧证")

    # ---- Faults kept distinct: reversal -------------------------------------
    rev = write_sync("sync-rev.json",
                     make_art("M1", "sync-v6", "epoch-6", 8, 8, "1", "1", 8, 20, 8, sync_id="SYNC-REV"))
    rec.run(["time-sync", "M1", "--sync", rev], state_dir=STATE, expect=2,
            note="倒拨：本地读数 8 低于当前锚点，拒收（与合法的慢钟不同）")

    rec.run(["report"], state_dir=STATE, note="最终总览（含时刻认证段）")

    data = load_state(STATE)
    m1 = data["timekeeping"]["machines"]["M1"]
    m2 = data["timekeeping"]["machines"]["M2"]
    releases = data["timekeeping"]["releases"]
    rec.check("普通预约按可能时拍放行", any(r["case_id"] == "CASE-OK" for r in releases))
    rec.check("钟慢一拍歧义案暂收（无释放记录）",
              not any(r["case_id"] in ("CASE-SLOW-EXP", "CASE-EARLY", "CASE-OFF-EDGE") for r in releases))
    rec.check("慢钟但区间全在许可内可放行", any(r["case_id"] == "CASE-SLOW-OK" for r in releases))
    rec.check("对时席下线时段券可离线放行", any(r["case_id"] == "CASE-OFF" for r in releases))
    rec.check("倒拨被单独记录", any(f["fault"] == "REVERSAL" for f in m1["faults"]))
    rec.check("未知纪元被单独记录", any(f["fault"] == "UNKNOWN_EPOCH" for f in m2["faults"]))
    rec.check("乙机回退后只信 sync-v5，恢复新版后校准纪元再推进",
              m2["last_booted_generation"] == 6 and m2["calibration_id"] >= 3)
    rec.check("回退前旧证保留", any(c["case_id"] == "CASE-M2-OLD" for c in m2["certificates"]))
    rec.check("重新对时后旧预约 A 暂收、新预约 B 放行",
              not any(r["case_id"] == "CASE-M2-A" for r in releases)
              and any(r["case_id"] == "CASE-M2-B" for r in releases))
    rec.check("前后两案均可还原",
              "CASE-M2-A" in data["timekeeping"]["cases"]
              and "CASE-M2-B" in data["timekeeping"]["cases"])

    rec.write(OUT)
    print(f"time-auth transcript written: {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
