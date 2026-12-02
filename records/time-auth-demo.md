# 验收演示：离线保全时刻认证（对时件、取时证、时段券、柜前放行）

本记录由 `scripts/time_auth_demo.py` 实际执行生成；所有结论来自 CLI 与持久 JSON，钟面数字本身从不作为依据。两条做法都保留异地核开卷件与当时所凭取时证。

## 自动核对点

- ✅ 旧券只作保留，不是当前校准
- ✅ 相同实机范围不可据旧券放行
- ✅ 普通预约按可能时拍放行
- ✅ 钟慢一拍歧义案暂收（无释放记录）
- ✅ 慢钟但区间全在许可内可放行
- ✅ 对时席下线时段券可离线放行
- ✅ 倒拨被单独记录
- ✅ 未知纪元被单独记录
- ✅ 乙机回退后只信 sync-v5，恢复新版后校准纪元再推进
- ✅ 回退前旧证保留
- ✅ 重新对时后旧预约 A 暂收、新预约 B 放行
- ✅ 前后两案均可还原

## 实际命令与输出

### 同一起点：甲机实启第六代，其余第五代

`$ python3 -m museum_update --state-dir <state> init --force`

```text
馆内终端本地更新控制器
逻辑班点: 第 0 班 / 统一停用点: 第 3 班 / 剩余班数: 3

机器号  名称  当前状态  现役槽/代次  试启槽  最低代次  桥  最近实际开机
------  ----  --------  -----------  ------  --------  --  ------------
M1  甲机  第六代已接班但未烧桥；后续失败仍可回退第五代  b:6代  -  5  未烧  6代/pass@班0
M2  乙机  第五代运行中（未烧桥，可回退）  a:5代  -  5  未烧  无记录
M3  丙机  第五代运行中（未烧桥，可回退）  a:5代  -  5  未烧  无记录

持久状态: /workspace/state/time-auth/controller-state.json
```

### 甲机：从实启回执+真读组件推导受信对时版本（只信 sync-v6）

`$ python3 -m museum_update --state-dir <state> time-trust M1`

```text
{
  "allowed_epochs": [
    "epoch-5",
    "epoch-6"
  ],
  "allowed_versions": [
    "sync-v6"
  ],
  "booted_generation": 6,
  "booted_slot": "b",
  "calibration_id": 0,
  "components_ok": true,
  "detail": "实读组件与槽记录一致",
  "trust_ok": true,
  "verified_boot": true
}
```

### 乙机尚无实启回执，无时刻信任

`$ python3 -m museum_update --state-dir <state> time-trust M2`

```text
{
  "allowed_epochs": [],
  "allowed_versions": [],
  "booted_generation": null,
  "booted_slot": null,
  "calibration_id": 0,
  "components_ok": false,
  "detail": "无实启凭据",
  "trust_ok": false,
  "verified_boot": false
}
```

`$ python3 -m museum_update --state-dir <state> boot M2 --result pass --slot a --note 乙机第五代基线实启`

```text
✅ 开机自检回执已记录。
# M2（乙机 / YI-0002）

- 当前状态: **第五代运行中（未烧桥，可回退）** (`gen5_active`)
- 解释: M2 最终实际运行第 5 代。
- 班点: 第 0 班；距第 3 班停用点还有 3 个计数单位
- 启动槽: active=a, trial=-, rollback=a
  - a: 第5代, status=good, last_result=pass, set=sha256:c7a665b226ace8ac3…
- 最低可启动代次: 5（单调上升）；回旧版桥: 仍在
- 第 5 代在当前班点是否还能启动: 是
- 连续合格自检: 1
- 有据可查的回退条件:
  - 仅当 a 槽第五代摘要完好、自检为 good、最低代次 <=5，且未到第 3 班停用点时，才允许原地回退。
- 已经见到的失败: 无

## 历次试启动/恢复回执
- R-M2-0002 班0 a槽 第5代 boot_self_check=pass (sig fc5824a88f46…)；乙机第五代基线实启

## 班次时间线
- 班0 #3 [boot_pass] 第 5 代在 a 槽自检通过（连续合格 1 次）。
```

### 乙机第五代实启后只信 sync-v5/epoch-5

`$ python3 -m museum_update --state-dir <state> time-trust M2`

```text
{
  "allowed_epochs": [
    "epoch-5"
  ],
  "allowed_versions": [
    "sync-v5"
  ],
  "booted_generation": 5,
  "booted_slot": "a",
  "calibration_id": 0,
  "components_ok": true,
  "detail": "实读组件与槽记录一致",
  "trust_ok": true,
  "verified_boot": true
}
```

### 未知纪元：sync-v5 不认识 epoch-6，拒收

`$ python3 -m museum_update --state-dir <state> time-sync M2 --sync /workspace/state/time-auth/bad-epoch.json`

```text
⛔ 对时件被拒 [UNKNOWN_EPOCH]: 纪元 'epoch-6' 不在 sync-v5 已知纪元 ['epoch-5']
```

### 第五代组件无法辨认 sync-v6：拒收，旧版不获支持新版

`$ python3 -m museum_update --state-dir <state> time-sync M2 --sync /workspace/state/time-auth/v6-on-gen5.json`

```text
⛔ 对时件被拒 [SYNC_VERSION_UNSUPPORTED]: 实启第 5 代组件无法辨认 sync-v6；旧证不能作为当前校准
```

### 甲机实启第六代摄取 sync-v6（每拍恰 1，认证 9..10 整段）

`$ python3 -m museum_update --state-dir <state> time-sync M1 --sync /workspace/state/time-auth/sync-ok.json`

```text
🕰️ M1 对时件生效 SYNC-M1-9-9-3（sync-v6/epoch-6/exact），参考拍 9 ↔ 本地 9，校准纪元 1
```

### 正常预约：许可第九至第十一拍

`$ python3 -m museum_update --state-dir <state> time-case CASE-OK --cabinet CAB-1042 --item BOX-1042 --permit-start 9 --permit-end 11 --borrower staff-lin --site reading-room-3 --seal seal-8821 --machine M1`

```text
{
  "borrower": "staff-lin",
  "cabinet": "CAB-1042",
  "case_id": "CASE-OK",
  "granted_to": null,
  "item": "BOX-1042",
  "machine": "M1",
  "opened_shift": 0,
  "permit_end": 11,
  "permit_start": 9,
  "seal": "seal-8821",
  "site": "reading-room-3"
}
```

### 正常出领：读数9，可能时拍[9,9]全在许可内 -> 交确定可读件

`$ python3 -m museum_update --state-dir <state> time-review M1 CASE-OK --reading 9 --site reading-room-3 --seal seal-8821`

```text
📦 CASE-OK 交确定可读件 BOX-1042：可能时拍 9.000..9.000 全在许可内；依据 time_certificate SYNC-M1-9-9-3
```

### 同柜另一卷件，许可自第十拍起

`$ python3 -m museum_update --state-dir <state> time-case CASE-EARLY --cabinet CAB-1042 --item BOX-2200 --permit-start 10 --permit-end 11 --borrower staff-lin --site reading-room-3 --seal seal-8821 --machine M1`

```text
{
  "borrower": "staff-lin",
  "cabinet": "CAB-1042",
  "case_id": "CASE-EARLY",
  "granted_to": null,
  "item": "BOX-2200",
  "machine": "M1",
  "opened_shift": 0,
  "permit_end": 11,
  "permit_start": 10,
  "seal": "seal-8821",
  "site": "reading-room-3"
}
```

### 同拍读数9，许可自第十拍起 -> 可能早到，暂收

`$ python3 -m museum_update --state-dir <state> time-review M1 CASE-EARLY --reading 9 --site reading-room-3 --seal seal-8821`

```text
⏸️ CASE-EARLY 暂不能开柜 [EARLY]: 可能时拍下界 9/1 早于许可起始 10；应签 hold-recalibrate
```

### 合法慢钟：每拍 [1,3/2]，未倒拨，接受但区间变宽

`$ python3 -m museum_update --state-dir <state> time-sync M1 --sync /workspace/state/time-auth/sync-slow.json`

```text
🕰️ M1 对时件生效 SYNC-M1-9-9-4（sync-v6/epoch-6/slow_legal），参考拍 9 ↔ 本地 9，校准纪元 2
```

### 慢钟下许可第9..10拍

`$ python3 -m museum_update --state-dir <state> time-case CASE-SLOW-EXP --cabinet CAB-1042 --item BOX-3000 --permit-start 9 --permit-end 10 --borrower staff-chen --site reading-room-3 --seal seal-8821 --machine M1`

```text
{
  "borrower": "staff-chen",
  "cabinet": "CAB-1042",
  "case_id": "CASE-SLOW-EXP",
  "granted_to": null,
  "item": "BOX-3000",
  "machine": "M1",
  "opened_shift": 0,
  "permit_end": 10,
  "permit_start": 9,
  "seal": "seal-8821",
  "site": "reading-room-3"
}
```

### 读数10可能时拍[10,11]，上界越期 -> 歧义暂收

`$ python3 -m museum_update --state-dir <state> time-review M1 CASE-SLOW-EXP --reading 10 --site reading-room-3 --seal seal-8821`

```text
⏸️ CASE-SLOW-EXP 暂不能开柜 [EXPIRED]: 可能时拍上界 21/2 越过许可截止 10；应签 hold-recalibrate
```

### 慢钟下许可第10..11拍

`$ python3 -m museum_update --state-dir <state> time-case CASE-SLOW-OK --cabinet CAB-1042 --item BOX-3001 --permit-start 10 --permit-end 11 --borrower staff-chen --site reading-room-3 --seal seal-8821 --machine M1`

```text
{
  "borrower": "staff-chen",
  "cabinet": "CAB-1042",
  "case_id": "CASE-SLOW-OK",
  "granted_to": null,
  "item": "BOX-3001",
  "machine": "M1",
  "opened_shift": 0,
  "permit_end": 11,
  "permit_start": 10,
  "seal": "seal-8821",
  "site": "reading-room-3"
}
```

### 读数10可能时拍[10,11]全在许可内 -> 出领（慢钟仍可证）

`$ python3 -m museum_update --state-dir <state> time-review M1 CASE-SLOW-OK --reading 10 --site reading-room-3 --seal seal-8821`

```text
📦 CASE-SLOW-OK 交确定可读件 BOX-3001：可能时拍 10.000..10.500 全在许可内；依据 time_certificate SYNC-M1-9-9-4
```

### 对时席下线前恢复到精确钟并重发整段

`$ python3 -m museum_update --state-dir <state> time-sync M1 --sync /workspace/state/time-auth/sync-ok.json`

```text
🕰️ M1 对时件生效 SYNC-M1-9-9-3（sync-v6/epoch-6/exact），参考拍 9 ↔ 本地 9，校准纪元 3
```

### 先发给 CAB-1042 一份只在已证整段有效的本地时段券（精确钟，不留边缘）

`$ python3 -m museum_update --state-dir <state> time-voucher M1 CAB-1042`

```text
{
  "anchor_id": "SYNC-M1-9-9-3",
  "cabinet": "CAB-1042",
  "calibration_id": 3,
  "certified_from": "9/1",
  "certified_until": "10/1",
  "edge_guard_ticks": 0,
  "epoch": "epoch-6",
  "issued_shift": 0,
  "local_range": [
    9,
    10
  ],
  "local_reading": 9,
  "machine": "M1",
  "offline_ok": true,
  "reference_tick": 9,
  "schema": "museum-time-voucher/v1",
  "signature": "001155a0fa8fa7c4f093d21b66b3abba9eaa210d9b2a86d27185052699d2cb8f",
  "status": "current",
  "tick_max": "1/1",
  "tick_min": "1/1",
  "usable_local_until": 10,
  "version": "sync-v6",
  "voucher_id": "TV-M1-0001"
}
```

### 断对时席期间的离线案

`$ python3 -m museum_update --state-dir <state> time-case CASE-OFF --cabinet CAB-1042 --item BOX-4000 --permit-start 9 --permit-end 11 --borrower staff-zhao --site reading-room-3 --seal seal-8821 --machine M1`

```text
{
  "borrower": "staff-zhao",
  "cabinet": "CAB-1042",
  "case_id": "CASE-OFF",
  "granted_to": null,
  "item": "BOX-4000",
  "machine": "M1",
  "opened_shift": 0,
  "permit_end": 11,
  "permit_start": 9,
  "seal": "seal-8821",
  "site": "reading-room-3"
}
```

### 凭时段券离线放行读数10（不依赖对时席）

`$ python3 -m museum_update --state-dir <state> time-review M1 CASE-OFF --reading 10 --site reading-room-3 --seal seal-8821 --method voucher`

```text
📦 CASE-OFF 交确定可读件 BOX-4000：可能时拍 10.000..10.000 全在许可内；依据 segment_voucher TV-M1-0001
```

### 慢钟再对时；为另一卷件重新发券

`$ python3 -m museum_update --state-dir <state> time-sync M1 --sync /workspace/state/time-auth/sync-slow2.json`

```text
🕰️ M1 对时件生效 SYNC-M1-9-9-5（sync-v6/epoch-6/slow_legal），参考拍 9 ↔ 本地 9，校准纪元 4
```

### 慢钟时给同柜发券，显式保留 1 个边缘拍不用

`$ python3 -m museum_update --state-dir <state> time-voucher M1 CAB-1042 --guard-ticks 1`

```text
{
  "anchor_id": "SYNC-M1-9-9-5",
  "cabinet": "CAB-1042",
  "calibration_id": 4,
  "certified_from": "9/1",
  "certified_until": "15/1",
  "edge_guard_ticks": 1,
  "epoch": "epoch-6",
  "issued_shift": 0,
  "local_range": [
    9,
    13
  ],
  "local_reading": 9,
  "machine": "M1",
  "offline_ok": true,
  "reference_tick": 9,
  "schema": "museum-time-voucher/v1",
  "signature": "ff3aade1de8ae0d99f741e1bb9e85486930b26edbf4aeb8b2aac8d36391d4ab1",
  "status": "current",
  "tick_max": "3/2",
  "tick_min": "1/1",
  "usable_local_until": 12,
  "version": "sync-v6",
  "voucher_id": "TV-M1-0002"
}
```

### 慢钟下另一卷件

`$ python3 -m museum_update --state-dir <state> time-case CASE-OFF-EDGE --cabinet CAB-1042 --item BOX-4001 --permit-start 9 --permit-end 11 --borrower staff-zhao --site reading-room-3 --seal seal-8821 --machine M1`

```text
{
  "borrower": "staff-zhao",
  "cabinet": "CAB-1042",
  "case_id": "CASE-OFF-EDGE",
  "granted_to": null,
  "item": "BOX-4001",
  "machine": "M1",
  "opened_shift": 0,
  "permit_end": 11,
  "permit_start": 9,
  "seal": "seal-8821",
  "site": "reading-room-3"
}
```

### 读数11落在保留边缘拍 -> 需重新校定，暂收

`$ python3 -m museum_update --state-dir <state> time-review M1 CASE-OFF-EDGE --reading 11 --site reading-room-3 --seal seal-8821 --method voucher`

```text
⏸️ CASE-OFF-EDGE 暂不能开柜 [EXPIRED]: 可能时拍上界 12/1 越过许可截止 11；应签 hold-recalibrate
```

### 甲机恢复精确钟

`$ python3 -m museum_update --state-dir <state> time-sync M1 --sync /workspace/state/time-auth/sync-ok.json`

```text
🕰️ M1 对时件生效 SYNC-M1-9-9-3（sync-v6/epoch-6/exact），参考拍 9 ↔ 本地 9，校准纪元 5
```

### 乙机装第六代到 b 槽并切换试启

`$ python3 -m museum_update --state-dir <state> install orders/M2-gen6.json`

```text
✅ 安装单 TICKET-M2-G6-001 已完成写槽和切换，当前阶段=awaiting_boot
馆内终端本地更新控制器
逻辑班点: 第 0 班 / 统一停用点: 第 3 班 / 剩余班数: 3

机器号  名称  当前状态  现役槽/代次  试启槽  最低代次  桥  最近实际开机
------  ----  --------  -----------  ------  --------  --  ------------
M1  甲机  第六代已接班但未烧桥；后续失败仍可回退第五代  b:6代  -  5  未烧  6代/pass@班0
M2  乙机  第六代已切为试启槽，等待开机自检  a:5代  b  5  未烧  5代/pass@班0
M3  丙机  第五代运行中（未烧桥，可回退）  a:5代  -  5  未烧  无记录
```

### 乙机实启第六代，校准纪元推进

`$ python3 -m museum_update --state-dir <state> boot M2 --result pass --note 乙机第六代试启合格`

```text
✅ 开机自检回执已记录。
# M2（乙机 / YI-0002）

- 当前状态: **第六代已接班但未烧桥；后续失败仍可回退第五代** (`gen6_active_uncommitted`)
- 解释: M2 最近实际启动第 6 代且自检合格，但尚未烧桥；第 5 代仍可按条件回退。
- 班点: 第 0 班；距第 3 班停用点还有 3 个计数单位
- 启动槽: active=b, trial=-, rollback=a
  - a: 第5代, status=good, last_result=pass, set=sha256:c7a665b226ace8ac3…
  - b: 第6代, status=good, last_result=pass, set=sha256:c168f6d09fc1ba243…
- 最低可启动代次: 5（单调上升）；回旧版桥: 仍在
- 第 5 代在当前班点是否还能启动: 是
- 连续合格自检: 2
- 有据可查的回退条件:
  - 仅当 a 槽第五代摘要完好、自检为 good、最低代次 <=5，且未到第 3 班停用点时，才允许原地回退。
- 已经见到的失败: 无

## 历次试启动/恢复回执
- R-M2-0002 班0 a槽 第5代 boot_self_check=pass (sig fc5824a88f46…)；乙机第五代基线实启
- R-M2-0003 班0 b槽 第6代 boot_self_check=pass (sig b0fb04535f45…)；乙机第六代试启合格

## 班次时间线
- 班0 #3 [boot_pass] 第 5 代在 a 槽自检通过（连续合格 1 次）。
- 班0 #4 [sync_rejected] 对时件被拒（UNKNOWN_EPOCH）：纪元 'epoch-6' 不在 sync-v5 已知纪元 ['epoch-5']
- 班0 #5 [sync_rejected] 对时件被拒（SYNC_VERSION_UNSUPPORTED）：实启第 5 代组件无法辨认 sync-v6；旧证不能作为当前校准
- 班0 #16 [install_verified] 安装单 TICKET-M2-G6-001 的字节、代次、组件清单和批准摘要核对通过。
- 班0 #17 [slot_written] 第 6 代已写入 b 槽并逐文件复核；写文件不等于接班。
- 班0 #18 [slot_switched] 启动选择器已设为 b 槽一次性试启；尚需开机自检回执。
- 班0 #19 [boot_pass] 第 6 代在 b 槽自检通过（连续合格 2 次）。
- 班0 #20 [time_recalibrated_by_boot] 实启代次 5→6：时刻校准纪元推进，旧取时证/时段券不再为当前校准。
- 班0 #21 [takeover_registered] 非现役 b 槽开机合格，已登记第 6 代接班；旧 a 槽保留为原地回退。
```

### 乙机摄取 sync-v6

`$ python3 -m museum_update --state-dir <state> time-sync M2 --sync /workspace/state/time-auth/sync-m2.json`

```text
🕰️ M2 对时件生效 SYNC-M2-9-9-6（sync-v6/epoch-6/exact），参考拍 9 ↔ 本地 9，校准纪元 2
```

### 乙机旧案（回退前）

`$ python3 -m museum_update --state-dir <state> time-case CASE-M2-OLD --cabinet CAB-2000 --item BOX-5000 --permit-start 9 --permit-end 11 --borrower staff-lin --site reading-room-5 --seal seal-5531 --machine M2`

```text
{
  "borrower": "staff-lin",
  "cabinet": "CAB-2000",
  "case_id": "CASE-M2-OLD",
  "granted_to": null,
  "item": "BOX-5000",
  "machine": "M2",
  "opened_shift": 0,
  "permit_end": 11,
  "permit_start": 9,
  "seal": "seal-5531",
  "site": "reading-room-5"
}
```

### 回退前签发取时证

`$ python3 -m museum_update --state-dir <state> time-cert M2 CASE-M2-OLD`

```text
{
  "anchor_id": "SYNC-M2-9-9-6",
  "booted_generation": 6,
  "cabinet": "CAB-2000",
  "calibration_id": 2,
  "case_id": "CASE-M2-OLD",
  "certificate_id": "TC-M2-0001",
  "certified_from": "9/1",
  "certified_until": "10/1",
  "epoch": "epoch-6",
  "issued_shift": 0,
  "item": "BOX-5000",
  "machine": "M2",
  "schema": "museum-time-certificate/v1",
  "signature": "6ea4116c9bcb617fd8d98231f44dd39b54eb13d751ad4e342c591a0106d7ea30",
  "status": "current",
  "version": "sync-v6"
}
```

### 回退前也先发给 CAB-2000 一份时段券（此后回退/恢复时它将变成旧券）

`$ python3 -m museum_update --state-dir <state> time-voucher M2 CAB-2000`

```text
{
  "anchor_id": "SYNC-M2-9-9-6",
  "cabinet": "CAB-2000",
  "calibration_id": 2,
  "certified_from": "9/1",
  "certified_until": "10/1",
  "edge_guard_ticks": 0,
  "epoch": "epoch-6",
  "issued_shift": 0,
  "local_range": [
    9,
    10
  ],
  "local_reading": 9,
  "machine": "M2",
  "offline_ok": true,
  "reference_tick": 9,
  "schema": "museum-time-voucher/v1",
  "signature": "fba6dc49fda34ba26eb548d4e43cb82ae4ff1e1e6a69745941d38f3c9548a281",
  "status": "current",
  "tick_max": "1/1",
  "tick_min": "1/1",
  "usable_local_until": 10,
  "version": "sync-v6",
  "voucher_id": "TV-M2-0001"
}
```

### 回退前正常出领（旧案保留）

`$ python3 -m museum_update --state-dir <state> time-review M2 CASE-M2-OLD --reading 9 --site reading-room-5 --seal seal-5531`

```text
📦 CASE-M2-OLD 交确定可读件 BOX-5000：可能时拍 9.000..9.000 全在许可内；依据 time_certificate SYNC-M2-9-9-6
```

### 真正回退：实启代次回第五代，旧 sync-v6 证不再为当前校准

`$ python3 -m museum_update --state-dir <state> boot M2 --result fail --note 只改真正回退的启动结果：试启失败回第五代`

```text
↩️ 试启失败后已按持久回退条件恢复到旧槽，恢复自检通过。
# M2（乙机 / YI-0002）

- 当前状态: **第六代自检失败，已原地恢复到第五代** (`rolled_back_gen5`)
- 解释: M2 最终实际运行第 5 代（失败后已恢复）；尚未烧桥。
- 班点: 第 0 班；距第 3 班停用点还有 3 个计数单位
- 启动槽: active=a, trial=-, rollback=a
  - a: 第5代, status=good, last_result=pass, set=sha256:c7a665b226ace8ac3…
  - b: 第6代, status=failed, last_result=fail, set=sha256:c168f6d09fc1ba243…
- 最低可启动代次: 5（单调上升）；回旧版桥: 仍在
- 第 5 代在当前班点是否还能启动: 是
- 连续合格自检: 0
- 有据可查的回退条件:
  - 仅当 a 槽第五代摘要完好、自检为 good、最低代次 <=5，且未到第 3 班停用点时，才允许原地回退。
- 已经见到的失败:
  - 班0 b槽/第6代 回执 R-M2-0004: 只改真正回退的启动结果：试启失败回第五代

## 历次试启动/恢复回执
- R-M2-0002 班0 a槽 第5代 boot_self_check=pass (sig fc5824a88f46…)；乙机第五代基线实启
- R-M2-0003 班0 b槽 第6代 boot_self_check=pass (sig b0fb04535f45…)；乙机第六代试启合格
- R-M2-0004 班0 b槽 第6代 boot_self_check=fail (sig 54e1b355c491…)；只改真正回退的启动结果：试启失败回第五代
- R-M2-0005 班0 a槽 第5代 recovery_self_check=pass (sig 8f17409d4ec9…)；控制器切回旧槽后的恢复自检

## 班次时间线
- 班0 #3 [boot_pass] 第 5 代在 a 槽自检通过（连续合格 1 次）。
- 班0 #4 [sync_rejected] 对时件被拒（UNKNOWN_EPOCH）：纪元 'epoch-6' 不在 sync-v5 已知纪元 ['epoch-5']
- 班0 #5 [sync_rejected] 对时件被拒（SYNC_VERSION_UNSUPPORTED）：实启第 5 代组件无法辨认 sync-v6；旧证不能作为当前校准
- 班0 #16 [install_verified] 安装单 TICKET-M2-G6-001 的字节、代次、组件清单和批准摘要核对通过。
- 班0 #17 [slot_written] 第 6 代已写入 b 槽并逐文件复核；写文件不等于接班。
- 班0 #18 [slot_switched] 启动选择器已设为 b 槽一次性试启；尚需开机自检回执。
- 班0 #19 [boot_pass] 第 6 代在 b 槽自检通过（连续合格 2 次）。
- 班0 #20 [time_recalibrated_by_boot] 实启代次 5→6：时刻校准纪元推进，旧取时证/时段券不再为当前校准。
- 班0 #21 [takeover_registered] 非现役 b 槽开机合格，已登记第 6 代接班；旧 a 槽保留为原地回退。
- 班0 #22 [sync_ingested] 对时件 SYNC-M2-9-9-6 生效：参考拍 9，本地 9，每拍真实时长 [1/1,1/1]（exact）。
- 班0 #23 [time_certificate_issued] 取时证 TC-M2-0001：基于 SYNC-M2-9-9-6（sync-v6/epoch-6），校准纪元 2。
- 班0 #24 [segment_voucher_issued] 时段券 TV-M2-0001 发柜 CAB-2000：覆盖本地 [9,10]，可放行至 10（保留 0 个边缘拍不用）；仅限已证整段，断网可续业。
- 班0 #25 [archive_released] 交确定可读件 BOX-5000：可能时拍 [9/1,9/1] 全在许可 [9,11] 内；依据 time_certificate SYNC-M2-9-9-6。
- 班0 #26 [boot_fail] 第 6 代在 b 槽自检失败；材料合格不等于可以登记接班。
- 班0 #27 [time_recalibrated_by_boot] 实启代次 6→5：时刻校准纪元推进，旧取时证/时段券不再为当前校准。
- 班0 #28 [rollback_recovery] 满足有据可查的回退条件：已切回 a 槽第 5 代，恢复自检通过，服务保留。
```

### 回退后乙机只信 sync-v5

`$ python3 -m museum_update --state-dir <state> time-trust M2`

```text
{
  "allowed_epochs": [
    "epoch-5"
  ],
  "allowed_versions": [
    "sync-v5"
  ],
  "booted_generation": 5,
  "booted_slot": "a",
  "calibration_id": 3,
  "components_ok": true,
  "detail": "实读组件与槽记录一致",
  "trust_ok": true,
  "verified_boot": true
}
```

### 回退后新案

`$ python3 -m museum_update --state-dir <state> time-case CASE-M2-NEW --cabinet CAB-2000 --item BOX-5001 --permit-start 9 --permit-end 11 --borrower staff-lin --site reading-room-5 --seal seal-5531 --machine M2`

```text
{
  "borrower": "staff-lin",
  "cabinet": "CAB-2000",
  "case_id": "CASE-M2-NEW",
  "granted_to": null,
  "item": "BOX-5001",
  "machine": "M2",
  "opened_shift": 0,
  "permit_end": 11,
  "permit_start": 9,
  "seal": "seal-5531",
  "site": "reading-room-5"
}
```

### 新案不可据旧 sync-v6 锚 -> 暂收

`$ python3 -m museum_update --state-dir <state> time-review M2 CASE-M2-NEW --reading 9 --site reading-room-5 --seal seal-5531`

```text
⏸️ CASE-M2-NEW 暂不能开柜 [VERSION_UNSUPPORTED_BY_COMPONENT]: 实启第 5 代不辨认 sync-v6；旧证不足；应签 hold-recalibrate
```

### 恢复新版：重新写 b 槽（旧 b 已 failed）

`$ python3 -m museum_update --state-dir <state> install orders/M2-gen6.json`

```text
✅ 安装单 TICKET-M2-G6-001 已完成写槽和切换，当前阶段=awaiting_boot
馆内终端本地更新控制器
逻辑班点: 第 0 班 / 统一停用点: 第 3 班 / 剩余班数: 3

机器号  名称  当前状态  现役槽/代次  试启槽  最低代次  桥  最近实际开机
------  ----  --------  -----------  ------  --------  --  ------------
M1  甲机  第六代已接班但未烧桥；后续失败仍可回退第五代  b:6代  -  5  未烧  6代/pass@班0
M2  乙机  第六代已切为试启槽，等待开机自检  a:5代  b  5  未烧  5代/pass@班0
M3  丙机  第五代运行中（未烧桥，可回退）  a:5代  -  5  未烧  无记录
```

### 恢复新版后实启第六代

`$ python3 -m museum_update --state-dir <state> boot M2 --result pass --note 乙机第六代恢复实启`

```text
✅ 开机自检回执已记录。
# M2（乙机 / YI-0002）

- 当前状态: **第六代已接班但未烧桥；后续失败仍可回退第五代** (`gen6_active_uncommitted`)
- 解释: M2 最近实际启动第 6 代且自检合格，但尚未烧桥；第 5 代仍可按条件回退。
- 班点: 第 0 班；距第 3 班停用点还有 3 个计数单位
- 启动槽: active=b, trial=-, rollback=a
  - a: 第5代, status=good, last_result=pass, set=sha256:c7a665b226ace8ac3…
  - b: 第6代, status=good, last_result=pass, set=sha256:c168f6d09fc1ba243…
- 最低可启动代次: 5（单调上升）；回旧版桥: 仍在
- 第 5 代在当前班点是否还能启动: 是
- 连续合格自检: 1
- 有据可查的回退条件:
  - 仅当 a 槽第五代摘要完好、自检为 good、最低代次 <=5，且未到第 3 班停用点时，才允许原地回退。
- 已经见到的失败:
  - 班0 b槽/第6代 回执 R-M2-0004: 只改真正回退的启动结果：试启失败回第五代

## 历次试启动/恢复回执
- R-M2-0002 班0 a槽 第5代 boot_self_check=pass (sig fc5824a88f46…)；乙机第五代基线实启
- R-M2-0003 班0 b槽 第6代 boot_self_check=pass (sig b0fb04535f45…)；乙机第六代试启合格
- R-M2-0004 班0 b槽 第6代 boot_self_check=fail (sig 54e1b355c491…)；只改真正回退的启动结果：试启失败回第五代
- R-M2-0005 班0 a槽 第5代 recovery_self_check=pass (sig 8f17409d4ec9…)；控制器切回旧槽后的恢复自检
- R-M2-0006 班0 b槽 第6代 boot_self_check=pass (sig ae6c81ba24ae…)；乙机第六代恢复实启

## 班次时间线
- 班0 #3 [boot_pass] 第 5 代在 a 槽自检通过（连续合格 1 次）。
- 班0 #4 [sync_rejected] 对时件被拒（UNKNOWN_EPOCH）：纪元 'epoch-6' 不在 sync-v5 已知纪元 ['epoch-5']
- 班0 #5 [sync_rejected] 对时件被拒（SYNC_VERSION_UNSUPPORTED）：实启第 5 代组件无法辨认 sync-v6；旧证不能作为当前校准
- 班0 #16 [install_verified] 安装单 TICKET-M2-G6-001 的字节、代次、组件清单和批准摘要核对通过。
- 班0 #17 [slot_written] 第 6 代已写入 b 槽并逐文件复核；写文件不等于接班。
- 班0 #18 [slot_switched] 启动选择器已设为 b 槽一次性试启；尚需开机自检回执。
- 班0 #19 [boot_pass] 第 6 代在 b 槽自检通过（连续合格 2 次）。
- 班0 #20 [time_recalibrated_by_boot] 实启代次 5→6：时刻校准纪元推进，旧取时证/时段券不再为当前校准。
- 班0 #21 [takeover_registered] 非现役 b 槽开机合格，已登记第 6 代接班；旧 a 槽保留为原地回退。
- 班0 #22 [sync_ingested] 对时件 SYNC-M2-9-9-6 生效：参考拍 9，本地 9，每拍真实时长 [1/1,1/1]（exact）。
- 班0 #23 [time_certificate_issued] 取时证 TC-M2-0001：基于 SYNC-M2-9-9-6（sync-v6/epoch-6），校准纪元 2。
- 班0 #24 [segment_voucher_issued] 时段券 TV-M2-0001 发柜 CAB-2000：覆盖本地 [9,10]，可放行至 10（保留 0 个边缘拍不用）；仅限已证整段，断网可续业。
- 班0 #25 [archive_released] 交确定可读件 BOX-5000：可能时拍 [9/1,9/1] 全在许可 [9,11] 内；依据 time_certificate SYNC-M2-9-9-6。
- 班0 #26 [boot_fail] 第 6 代在 b 槽自检失败；材料合格不等于可以登记接班。
- 班0 #27 [time_recalibrated_by_boot] 实启代次 6→5：时刻校准纪元推进，旧取时证/时段券不再为当前校准。
- 班0 #28 [rollback_recovery] 满足有据可查的回退条件：已切回 a 槽第 5 代，恢复自检通过，服务保留。
- 班0 #29 [install_verified] 安装单 TICKET-M2-G6-001 的字节、代次、组件清单和批准摘要核对通过。
- 班0 #30 [slot_written] 第 6 代已写入 b 槽并逐文件复核；写文件不等于接班。
- 班0 #31 [slot_switched] 启动选择器已设为 b 槽一次性试启；尚需开机自检回执。
- 班0 #32 [boot_pass] 第 6 代在 b 槽自检通过（连续合格 1 次）。
- 班0 #33 [time_recalibrated_by_boot] 实启代次 5→6：时刻校准纪元推进，旧取时证/时段券不再为当前校准。
- 班0 #34 [takeover_registered] 非现役 b 槽开机合格，已登记第 6 代接班；旧 a 槽保留为原地回退。
```

### 恢复后再摄取同一对时件；校准纪元再推进

`$ python3 -m museum_update --state-dir <state> time-sync M2 --sync /workspace/state/time-auth/sync-m2.json`

```text
🕰️ M2 对时件生效 SYNC-M2-9-9-6（sync-v6/epoch-6/exact），参考拍 9 ↔ 本地 9，校准纪元 5
```

### 相同实机范围（卷件 BOX-5000）但阅卷截止改到第九拍

`$ python3 -m museum_update --state-dir <state> time-case CASE-M2-CUT9 --cabinet CAB-2000 --item BOX-5000 --permit-start 9 --permit-end 9 --borrower staff-lin --site reading-room-5 --seal seal-5531 --machine M2`

```text
{
  "borrower": "staff-lin",
  "cabinet": "CAB-2000",
  "case_id": "CASE-M2-CUT9",
  "granted_to": null,
  "item": "BOX-5000",
  "machine": "M2",
  "opened_shift": 0,
  "permit_end": 9,
  "permit_start": 9,
  "seal": "seal-5531",
  "site": "reading-room-5"
}
```

### 恢复新版、截止改到第九拍，但 CAB-2000 只有回退前旧券：旧券不属当前校准 -> 暂收

`$ python3 -m museum_update --state-dir <state> time-review M2 CASE-M2-CUT9 --reading 9 --site reading-room-5 --seal seal-5531 --method voucher`

```text
⏸️ CASE-M2-CUT9 暂不能开柜 [VOUCHER_STALE_OR_MISSING]: 无与当前校准相符的时段券；旧券不能作为当前校准（断对时席只能凭已发券）；应签 hold-recalibrate
```

### 重新对时前的旧预约 A

`$ python3 -m museum_update --state-dir <state> time-case CASE-M2-A --cabinet CAB-2000 --item BOX-6000 --permit-start 9 --permit-end 12 --borrower staff-zhao --site reading-room-5 --seal seal-5531 --machine M2`

```text
{
  "borrower": "staff-zhao",
  "cabinet": "CAB-2000",
  "case_id": "CASE-M2-A",
  "granted_to": null,
  "item": "BOX-6000",
  "machine": "M2",
  "opened_shift": 0,
  "permit_end": 12,
  "permit_start": 9,
  "seal": "seal-5531",
  "site": "reading-room-5"
}
```

### 旧预约 A 的取时证

`$ python3 -m museum_update --state-dir <state> time-cert M2 CASE-M2-A`

```text
{
  "anchor_id": "SYNC-M2-9-9-6",
  "booted_generation": 6,
  "cabinet": "CAB-2000",
  "calibration_id": 5,
  "case_id": "CASE-M2-A",
  "certificate_id": "TC-M2-0002",
  "certified_from": "9/1",
  "certified_until": "10/1",
  "epoch": "epoch-6",
  "issued_shift": 0,
  "item": "BOX-6000",
  "machine": "M2",
  "schema": "museum-time-certificate/v1",
  "signature": "e87a04a11864e51690ed1bb75583b2097d7ee66ccefed0955e047f91c033476a",
  "status": "current",
  "version": "sync-v6"
}
```

### 乙机重新对时（校准纪元推进），旧预约 A 的旧证保留但不为当前校准

`$ python3 -m museum_update --state-dir <state> time-sync M2 --sync /workspace/state/time-auth/sync-resync.json`

```text
🕰️ M2 对时件生效 SYNC-M2-12-12-7（sync-v6/epoch-6/exact），参考拍 12 ↔ 本地 12，校准纪元 6
```

### 另有新预约 B

`$ python3 -m museum_update --state-dir <state> time-case CASE-M2-B --cabinet CAB-2000 --item BOX-6001 --permit-start 12 --permit-end 14 --borrower staff-zhao --site reading-room-5 --seal seal-5531 --machine M2`

```text
{
  "borrower": "staff-zhao",
  "cabinet": "CAB-2000",
  "case_id": "CASE-M2-B",
  "granted_to": null,
  "item": "BOX-6001",
  "machine": "M2",
  "opened_shift": 0,
  "permit_end": 14,
  "permit_start": 12,
  "seal": "seal-5531",
  "site": "reading-room-5"
}
```

### 新预约 B 正常出领

`$ python3 -m museum_update --state-dir <state> time-review M2 CASE-M2-B --reading 12 --site reading-room-5 --seal seal-5531`

```text
📦 CASE-M2-B 交确定可读件 BOX-6001：可能时拍 12.000..12.000 全在许可内；依据 time_certificate SYNC-M2-12-12-7
```

### 重新对时后用旧预约 A 的读数开柜：锚点已换，不可据旧证 -> 暂收

`$ python3 -m museum_update --state-dir <state> time-review M2 CASE-M2-A --reading 9 --site reading-room-5 --seal seal-5531`

```text
⏸️ CASE-M2-A 暂不能开柜 [REVERSAL]: 本地读数 9 低于锚点 12：倒拨，不能前推；应签 hold-recalibrate
```

### 还原前后两案（A/B）签收详情，及校正前保留的旧证

`$ python3 -m museum_update --state-dir <state> time-reconstruct M2`

```text
{
  "cases": [
    {
      "case": {
        "borrower": "staff-zhao",
        "cabinet": "CAB-2000",
        "case_id": "CASE-M2-A",
        "granted_to": null,
        "item": "BOX-6000",
        "machine": "M2",
        "opened_shift": 0,
        "permit_end": 12,
        "permit_start": 9,
        "seal": "seal-5531",
        "site": "reading-room-5"
      },
      "certificates": [
        {
          "calibration_id": 5,
          "epoch": "epoch-6",
          "id": "TC-M2-0002",
          "signature": "e87a04a11864e51690ed1bb75583b2097d7ee66ccefed0955e047f91c033476a",
          "status": "retained",
          "version": "sync-v6"
        }
      ],
      "releases": [],
      "vouchers": [
        {
          "calibration_id": 2,
          "epoch": "epoch-6",
          "id": "TV-M2-0001",
          "local_range": [
            9,
            10
          ],
          "signature": "fba6dc49fda34ba26eb548d4e43cb82ae4ff1e1e6a69745941d38f3c9548a281",
          "status": "retained",
          "usable_local_until": 10,
          "version": "sync-v6"
        }
      ]
    },
    {
      "case": {
        "borrower": "staff-zhao",
        "cabinet": "CAB-2000",
        "case_id": "CASE-M2-B",
        "granted_to": "staff-zhao",
        "item": "BOX-6001",
        "machine": "M2",
        "opened_shift": 0,
        "permit_end": 14,
        "permit_start": 12,
        "seal": "seal-5531",
        "site": "reading-room-5"
      },
      "certificates": [
        {
          "calibration_id": 6,
          "epoch": "epoch-6",
          "id": "TC-M2-0003",
          "signature": "58afac3c6fd7245374d33ca0b57345cd5fbd19020011a176b22d3189c070526d",
          "status": "current",
          "version": "sync-v6"
        }
      ],
      "releases": [
        {
          "based_on_document": "SYNC-M2-12-12-7",
          "borrower": "staff-zhao",
          "by": "timekeeper",
          "cabinet": "CAB-2000",
          "case_id": "CASE-M2-B",
          "certificate_id": "TC-M2-0003",
          "certified": [
            "10/1",
            "14/1"
          ],
          "document_kind": "time_certificate",
          "epoch": "epoch-6",
          "interval": {
            "high": "12/1",
            "high_num": 12.0,
            "low": "12/1",
            "low_num": 12.0
          },
          "item": "BOX-6001",
          "method": "near",
          "permit": [
            12,
            14
          ],
          "reading": 12,
          "release_id": "RL-M2-0005",
          "seal": "seal-5531",
          "shift": 0,
          "site": "reading-room-5",
          "version": "sync-v6"
        }
      ],
      "vouchers": [
        {
          "calibration_id": 2,
          "epoch": "epoch-6",
          "id": "TV-M2-0001",
          "local_range": [
            9,
            10
          ],
          "signature": "fba6dc49fda34ba26eb548d4e43cb82ae4ff1e1e6a69745941d38f3c9548a281",
          "status": "retained",
          "usable_local_until": 10,
          "version": "sync-v6"
        }
      ]
    },
    {
      "case": {
        "borrower": "staff-lin",
        "cabinet": "CAB-2000",
        "case_id": "CASE-M2-CUT9",
        "granted_to": null,
        "item": "BOX-5000",
        "machine": "M2",
        "opened_shift": 0,
        "permit_end": 9,
        "permit_start": 9,
        "seal": "seal-5531",
        "site": "reading-room-5"
      },
      "certificates": [],
      "releases": [],
      "vouchers": [
        {
          "calibration_id": 2,
          "epoch": "epoch-6",
          "id": "TV-M2-0001",
          "local_range": [
            9,
            10
          ],
          "signature": "fba6dc49fda34ba26eb548d4e43cb82ae4ff1e1e6a69745941d38f3c9548a281",
          "status": "retained",
          "usable_local_until": 10,
          "version": "sync-v6"
        }
      ]
    },
    {
      "case": {
        "borrower": "staff-lin",
        "cabinet": "CAB-2000",
        "case_id": "CASE-M2-NEW",
        "granted_to": null,
        "item": "BOX-5001",
        "machine": "M2",
        "opened_shift": 0,
        "permit_end": 11,
        "permit_start": 9,
        "seal": "seal-5531",
        "site": "reading-room-5"
      },
      "certificates": [],
      "releases": [],
      "vouchers": [
        {
          "calibration_id": 2,
          "epoch": "epoch-6",
          "id": "TV-M2-0001",
          "local_range": [
            9,
            10
          ],
          "signature": "fba6dc49fda34ba26eb548d4e43cb82ae4ff1e1e6a69745941d38f3c9548a281",
          "status": "retained",
          "usable_local_until": 10,
          "version": "sync-v6"
        }
      ]
    },
    {
      "case": {
        "borrower": "staff-lin",
        "cabinet": "CAB-2000",
        "case_id": "CASE-M2-OLD",
        "granted_to": "staff-lin",
        "item": "BOX-5000",
        "machine": "M2",
        "opened_shift": 0,
        "permit_end": 11,
        "permit_start": 9,
        "seal": "seal-5531",
        "site": "reading-room-5"
      },
      "certificates": [
        {
          "calibration_id": 2,
          "epoch": "epoch-6",
          "id": "TC-M2-0001",
          "signature": "6ea4116c9bcb617fd8d98231f44dd39b54eb13d751ad4e342c591a0106d7ea30",
          "status": "retained",
          "version": "sync-v6"
        }
      ],
      "releases": [
        {
          "based_on_document": "SYNC-M2-9-9-6",
          "borrower": "staff-lin",
          "by": "timekeeper",
          "cabinet": "CAB-2000",
          "case_id": "CASE-M2-OLD",
          "certificate_id": "TC-M2-0001",
          "certified": [
            "9/1",
            "10/1"
          ],
          "document_kind": "time_certificate",
          "epoch": "epoch-6",
          "interval": {
            "high": "9/1",
            "high_num": 9.0,
            "low": "9/1",
            "low_num": 9.0
          },
          "item": "BOX-5000",
          "method": "near",
          "permit": [
            9,
            11
          ],
          "reading": 9,
          "release_id": "RL-M2-0004",
          "seal": "seal-5531",
          "shift": 0,
          "site": "reading-room-5",
          "version": "sync-v6"
        }
      ],
      "vouchers": [
        {
          "calibration_id": 2,
          "epoch": "epoch-6",
          "id": "TV-M2-0001",
          "local_range": [
            9,
            10
          ],
          "signature": "fba6dc49fda34ba26eb548d4e43cb82ae4ff1e1e6a69745941d38f3c9548a281",
          "status": "retained",
          "usable_local_until": 10,
          "version": "sync-v6"
        }
      ]
    }
  ],
  "releases": [
    {
      "based_on_document": "SYNC-M1-9-9-3",
      "borrower": "staff-lin",
      "by": "timekeeper",
      "cabinet": "CAB-1042",
      "case_id": "CASE-OK",
      "certificate_id": "TC-M1-0001",
      "certified": [
        "9/1",
        "10/1"
      ],
      "document_kind": "time_certificate",
      "epoch": "epoch-6",
      "interval": {
        "high": "9/1",
        "high_num": 9.0,
        "low": "9/1",
        "low_num": 9.0
      },
      "item": "BOX-1042",
      "method": "near",
      "permit": [
        9,
        11
      ],
      "reading": 9,
      "release_id": "RL-M1-0001",
      "seal": "seal-8821",
      "shift": 0,
      "site": "reading-room-3",
      "version": "sync-v6"
    },
    {
      "based_on_document": "SYNC-M1-9-9-4",
      "borrower": "staff-chen",
      "by": "timekeeper",
      "cabinet": "CAB-1042",
      "case_id": "CASE-SLOW-OK",
      "certificate_id": "TC-M1-0002",
      "certified": [
        "9/1",
        "20/1"
      ],
      "document_kind": "time_certificate",
      "epoch": "epoch-6",
      "interval": {
        "high": "21/2",
        "high_num": 10.5,
        "low": "10/1",
        "low_num": 10.0
      },
      "item": "BOX-3001",
      "method": "near",
      "permit": [
        10,
        11
      ],
      "reading": 10,
      "release_id": "RL-M1-0002",
      "seal": "seal-8821",
      "shift": 0,
      "site": "reading-room-3",
      "version": "sync-v6"
    },
    {
      "based_on_document": "TV-M1-0001",
      "borrower": "staff-zhao",
      "by": "timekeeper",
      "cabinet": "CAB-1042",
      "case_id": "CASE-OFF",
      "certificate_id": "TV-M1-0001",
      "certified": [
        "9/1",
        "10/1"
      ],
      "document_kind": "segment_voucher",
      "epoch": "epoch-6",
      "interval": {
        "high": "10/1",
        "high_num": 10.0,
        "low": "10/1",
        "low_num": 10.0
      },
      "item": "BOX-4000",
      "method": "voucher",
      "permit": [
        9,
        11
      ],
      "reading": 10,
      "release_id": "RL-M1-0003",
      "seal": "seal-8821",
      "shift": 0,
      "site": "reading-room-3",
      "version": "sync-v6"
    },
    {
      "based_on_document": "SYNC-M2-9-9-6",
      "borrower": "staff-lin",
      "by": "timekeeper",
      "cabinet": "CAB-2000",
      "case_id": "CASE-M2-OLD",
      "certificate_id": "TC-M2-0001",
      "certified": [
        "9/1",
        "10/1"
      ],
      "document_kind": "time_certificate",
      "epoch": "epoch-6",
      "interval": {
        "high": "9/1",
        "high_num": 9.0,
        "low": "9/1",
        "low_num": 9.0
      },
      "item": "BOX-5000",
      "method": "near",
      "permit": [
        9,
        11
      ],
      "reading": 9,
      "release_id": "RL-M2-0004",
      "seal": "seal-5531",
      "shift": 0,
      "site": "reading-room-5",
      "version": "sync-v6"
    },
    {
      "based_on_document": "SYNC-M2-12-12-7",
      "borrower": "staff-zhao",
      "by": "timekeeper",
      "cabinet": "CAB-2000",
      "case_id": "CASE-M2-B",
      "certificate_id": "TC-M2-0003",
      "certified": [
        "10/1",
        "14/1"
      ],
      "document_kind": "time_certificate",
      "epoch": "epoch-6",
      "interval": {
        "high": "12/1",
        "high_num": 12.0,
        "low": "12/1",
        "low_num": 12.0
      },
      "item": "BOX-6001",
      "method": "near",
      "permit": [
        12,
        14
      ],
      "reading": 12,
      "release_id": "RL-M2-0005",
      "seal": "seal-5531",
      "shift": 0,
      "site": "reading-room-5",
      "version": "sync-v6"
    }
  ]
}
```

### 倒拨：本地读数 8 低于当前锚点，拒收（与合法的慢钟不同）

`$ python3 -m museum_update --state-dir <state> time-sync M1 --sync /workspace/state/time-auth/sync-rev.json`

```text
⛔ 对时件被拒 [REVERSAL]: 本地读数 8 低于上次 9：钟被倒拨
```

### 最终总览（含时刻认证段）

`$ python3 -m museum_update --state-dir <state> report`

```text
# 三台模拟机最终记录

```text
馆内终端本地更新控制器
逻辑班点: 第 0 班 / 统一停用点: 第 3 班 / 剩余班数: 3

机器号  名称  当前状态  现役槽/代次  试启槽  最低代次  桥  最近实际开机
------  ----  --------  -----------  ------  --------  --  ------------
M1  甲机  第六代已接班但未烧桥；后续失败仍可回退第五代  b:6代  -  5  未烧  6代/pass@班0
M2  乙机  第六代已接班但未烧桥；后续失败仍可回退第五代  b:6代  -  5  未烧  6代/pass@班0
M3  丙机  第五代运行中（未烧桥，可回退）  a:5代  -  5  未烧  无记录
```

# M1（甲机 / JIA-0001）

- 当前状态: **第六代已接班但未烧桥；后续失败仍可回退第五代** (`gen6_active_uncommitted`)
- 解释: M1 最近实际启动第 6 代且自检合格，但尚未烧桥；第 5 代仍可按条件回退。
- 班点: 第 0 班；距第 3 班停用点还有 3 个计数单位
- 启动槽: active=b, trial=-, rollback=a
  - a: 第5代, status=good, last_result=pass, set=sha256:c7a665b226ace8ac3…
  - b: 第6代, status=good, last_result=pass, set=sha256:c168f6d09fc1ba243…
- 最低可启动代次: 5（单调上升）；回旧版桥: 仍在
- 第 5 代在当前班点是否还能启动: 是
- 连续合格自检: 1
- 有据可查的回退条件:
  - 仅当 a 槽第五代摘要完好、自检为 good、最低代次 <=5，且未到第 3 班停用点时，才允许原地回退。
- 已经见到的失败: 无

## 历次试启动/恢复回执
- R-M1-0001 班0 b槽 第6代 trial=pass (sig c17e89892bce…)；起点前已见到的甲机第一次试启合格回执

## 班次时间线
- 班0 #2 [trial_pass] 甲机第六代第一次试启自检通过，已登记接班；回旧版的桥仍在。
- 班0 #6 [sync_ingested] 对时件 SYNC-M1-9-9-3 生效：参考拍 9，本地 9，每拍真实时长 [1/1,1/1]（exact）。
- 班0 #7 [archive_released] 交确定可读件 BOX-1042：可能时拍 [9/1,9/1] 全在许可 [9,11] 内；依据 time_certificate SYNC-M1-9-9-3。
- 班0 #8 [sync_ingested] 对时件 SYNC-M1-9-9-4 生效：参考拍 9，本地 9，每拍真实时长 [1/1,3/2]（slow_legal）。
- 班0 #9 [archive_released] 交确定可读件 BOX-3001：可能时拍 [10/1,21/2] 全在许可 [10,11] 内；依据 time_certificate SYNC-M1-9-9-4。
- 班0 #10 [sync_ingested] 对时件 SYNC-M1-9-9-3 生效：参考拍 9，本地 9，每拍真实时长 [1/1,1/1]（exact）。
- 班0 #11 [segment_voucher_issued] 时段券 TV-M1-0001 发柜 CAB-1042：覆盖本地 [9,10]，可放行至 10（保留 0 个边缘拍不用）；仅限已证整段，断网可续业。
- 班0 #12 [archive_released] 交确定可读件 BOX-4000：可能时拍 [10/1,10/1] 全在许可 [9,11] 内；依据 segment_voucher TV-M1-0001。
- 班0 #13 [sync_ingested] 对时件 SYNC-M1-9-9-5 生效：参考拍 9，本地 9，每拍真实时长 [1/1,3/2]（slow_legal）。
- 班0 #14 [segment_voucher_issued] 时段券 TV-M1-0002 发柜 CAB-1042：覆盖本地 [9,13]，可放行至 12（保留 1 个边缘拍不用）；仅限已证整段，断网可续业。
- 班0 #15 [sync_ingested] 对时件 SYNC-M1-9-9-3 生效：参考拍 9，本地 9，每拍真实时长 [1/1,1/1]（exact）。
- 班0 #39 [sync_rejected] 倒拨：本地读数 8 低于上次 9：钟被倒拨

# M2（乙机 / YI-0002）

- 当前状态: **第六代已接班但未烧桥；后续失败仍可回退第五代** (`gen6_active_uncommitted`)
- 解释: M2 最近实际启动第 6 代且自检合格，但尚未烧桥；第 5 代仍可按条件回退。
- 班点: 第 0 班；距第 3 班停用点还有 3 个计数单位
- 启动槽: active=b, trial=-, rollback=a
  - a: 第5代, status=good, last_result=pass, set=sha256:c7a665b226ace8ac3…
  - b: 第6代, status=good, last_result=pass, set=sha256:c168f6d09fc1ba243…
- 最低可启动代次: 5（单调上升）；回旧版桥: 仍在
- 第 5 代在当前班点是否还能启动: 是
- 连续合格自检: 1
- 有据可查的回退条件:
  - 仅当 a 槽第五代摘要完好、自检为 good、最低代次 <=5，且未到第 3 班停用点时，才允许原地回退。
- 已经见到的失败:
  - 班0 b槽/第6代 回执 R-M2-0004: 只改真正回退的启动结果：试启失败回第五代

## 历次试启动/恢复回执
- R-M2-0002 班0 a槽 第5代 boot_self_check=pass (sig fc5824a88f46…)；乙机第五代基线实启
- R-M2-0003 班0 b槽 第6代 boot_self_check=pass (sig b0fb04535f45…)；乙机第六代试启合格
- R-M2-0004 班0 b槽 第6代 boot_self_check=fail (sig 54e1b355c491…)；只改真正回退的启动结果：试启失败回第五代
- R-M2-0005 班0 a槽 第5代 recovery_self_check=pass (sig 8f17409d4ec9…)；控制器切回旧槽后的恢复自检
- R-M2-0006 班0 b槽 第6代 boot_self_check=pass (sig ae6c81ba24ae…)；乙机第六代恢复实启

## 班次时间线
- 班0 #3 [boot_pass] 第 5 代在 a 槽自检通过（连续合格 1 次）。
- 班0 #4 [sync_rejected] 对时件被拒（UNKNOWN_EPOCH）：纪元 'epoch-6' 不在 sync-v5 已知纪元 ['epoch-5']
- 班0 #5 [sync_rejected] 对时件被拒（SYNC_VERSION_UNSUPPORTED）：实启第 5 代组件无法辨认 sync-v6；旧证不能作为当前校准
- 班0 #16 [install_verified] 安装单 TICKET-M2-G6-001 的字节、代次、组件清单和批准摘要核对通过。
- 班0 #17 [slot_written] 第 6 代已写入 b 槽并逐文件复核；写文件不等于接班。
- 班0 #18 [slot_switched] 启动选择器已设为 b 槽一次性试启；尚需开机自检回执。
- 班0 #19 [boot_pass] 第 6 代在 b 槽自检通过（连续合格 2 次）。
- 班0 #20 [time_recalibrated_by_boot] 实启代次 5→6：时刻校准纪元推进，旧取时证/时段券不再为当前校准。
- 班0 #21 [takeover_registered] 非现役 b 槽开机合格，已登记第 6 代接班；旧 a 槽保留为原地回退。
- 班0 #22 [sync_ingested] 对时件 SYNC-M2-9-9-6 生效：参考拍 9，本地 9，每拍真实时长 [1/1,1/1]（exact）。
- 班0 #23 [time_certificate_issued] 取时证 TC-M2-0001：基于 SYNC-M2-9-9-6（sync-v6/epoch-6），校准纪元 2。
- 班0 #24 [segment_voucher_issued] 时段券 TV-M2-0001 发柜 CAB-2000：覆盖本地 [9,10]，可放行至 10（保留 0 个边缘拍不用）；仅限已证整段，断网可续业。
- 班0 #25 [archive_released] 交确定可读件 BOX-5000：可能时拍 [9/1,9/1] 全在许可 [9,11] 内；依据 time_certificate SYNC-M2-9-9-6。
- 班0 #26 [boot_fail] 第 6 代在 b 槽自检失败；材料合格不等于可以登记接班。
- 班0 #27 [time_recalibrated_by_boot] 实启代次 6→5：时刻校准纪元推进，旧取时证/时段券不再为当前校准。
- 班0 #28 [rollback_recovery] 满足有据可查的回退条件：已切回 a 槽第 5 代，恢复自检通过，服务保留。
- 班0 #29 [install_verified] 安装单 TICKET-M2-G6-001 的字节、代次、组件清单和批准摘要核对通过。
- 班0 #30 [slot_written] 第 6 代已写入 b 槽并逐文件复核；写文件不等于接班。
- 班0 #31 [slot_switched] 启动选择器已设为 b 槽一次性试启；尚需开机自检回执。
- 班0 #32 [boot_pass] 第 6 代在 b 槽自检通过（连续合格 1 次）。
- 班0 #33 [time_recalibrated_by_boot] 实启代次 5→6：时刻校准纪元推进，旧取时证/时段券不再为当前校准。
- 班0 #34 [takeover_registered] 非现役 b 槽开机合格，已登记第 6 代接班；旧 a 槽保留为原地回退。
- 班0 #35 [sync_ingested] 对时件 SYNC-M2-9-9-6 生效：参考拍 9，本地 9，每拍真实时长 [1/1,1/1]（exact）。
- 班0 #36 [time_certificate_issued] 取时证 TC-M2-0002：基于 SYNC-M2-9-9-6（sync-v6/epoch-6），校准纪元 5。
- 班0 #37 [sync_ingested] 对时件 SYNC-M2-12-12-7 生效：参考拍 12，本地 12，每拍真实时长 [1/1,1/1]（exact）。
- 班0 #38 [archive_released] 交确定可读件 BOX-6001：可能时拍 [12/1,12/1] 全在许可 [12,14] 内；依据 time_certificate SYNC-M2-12-12-7。

# M3（丙机 / BING-0003）

- 当前状态: **第五代运行中（未烧桥，可回退）** (`gen5_active`)
- 解释: M3 最终实际运行第 5 代。
- 班点: 第 0 班；距第 3 班停用点还有 3 个计数单位
- 启动槽: active=a, trial=-, rollback=a
  - a: 第5代, status=good, last_result=pass, set=sha256:c7a665b226ace8ac3…
- 最低可启动代次: 5（单调上升）；回旧版桥: 仍在
- 第 5 代在当前班点是否还能启动: 是
- 连续合格自检: 0
- 有据可查的回退条件:
  - 仅当 a 槽第五代摘要完好、自检为 good、最低代次 <=5，且未到第 3 班停用点时，才允许原地回退。
- 已经见到的失败: 无

## 历次试启动/恢复回执
- 无

## 班次时间线

## 时刻认证总览

### M1 时刻认证
- 校准纪元: 5；当前锚点: SYNC-M1-9-9-3
- 上次实启代次: 6
  - [当前] SYNC-M1-9-9-3 sync-v6/epoch-6 参考拍9↔本地9 每拍[1/1,1/1](exact) 校准1
  - [历史] SYNC-M1-9-9-4 sync-v6/epoch-6 参考拍9↔本地9 每拍[1/1,3/2](slow_legal) 校准2
  - [当前] SYNC-M1-9-9-3 sync-v6/epoch-6 参考拍9↔本地9 每拍[1/1,1/1](exact) 校准3
  - [历史] SYNC-M1-9-9-5 sync-v6/epoch-6 参考拍9↔本地9 每拍[1/1,3/2](slow_legal) 校准4
  - [当前] SYNC-M1-9-9-3 sync-v6/epoch-6 参考拍9↔本地9 每拍[1/1,1/1](exact) 校准5
- 已见故障（倒拨/未知纪元/版本不受支持等）:
  - REVERSAL: 本地读数 8 低于上次 9：钟被倒拨
- 取时证:
  - TC-M1-0001 案CASE-OK sync-v6/epoch-6 校准1 [保留(校正前)] sig 4a876768bb24…
  - TC-M1-0002 案CASE-SLOW-OK sync-v6/epoch-6 校准2 [保留(校正前)] sig de2ec445ec2b…
- 时段券:
  - TV-M1-0001 柜CAB-1042 本地[9,10]可放行至10 校准3 [保留(校正前)]
  - TV-M1-0002 柜CAB-1042 本地[9,13]可放行至12 校准4 [保留(校正前)]

### M2 时刻认证
- 校准纪元: 6；当前锚点: SYNC-M2-12-12-7
- 上次实启代次: 6
  - [历史] SYNC-M2-9-9-6 sync-v6/epoch-6 参考拍9↔本地9 每拍[1/1,1/1](exact) 校准2
  - [历史] SYNC-M2-9-9-6 sync-v6/epoch-6 参考拍9↔本地9 每拍[1/1,1/1](exact) 校准5
  - [当前] SYNC-M2-12-12-7 sync-v6/epoch-6 参考拍12↔本地12 每拍[1/1,1/1](exact) 校准6
- 已见故障（倒拨/未知纪元/版本不受支持等）:
  - UNKNOWN_EPOCH: 纪元 'epoch-6' 不在 sync-v5 已知纪元 ['epoch-5']
  - SYNC_VERSION_UNSUPPORTED: 实启第 5 代组件无法辨认 sync-v6；旧证不能作为当前校准
- 取时证:
  - TC-M2-0001 案CASE-M2-OLD sync-v6/epoch-6 校准2 [保留(校正前)] sig 6ea4116c9bcb…
  - TC-M2-0002 案CASE-M2-A sync-v6/epoch-6 校准5 [保留(校正前)] sig e87a04a11864…
  - TC-M2-0003 案CASE-M2-B sync-v6/epoch-6 校准6 [当前] sig 58afac3c6fd7…
- 时段券:
  - TV-M2-0001 柜CAB-2000 本地[9,10]可放行至10 校准2 [保留(校正前)]

### M3 时刻认证
- 校准纪元: 0；当前锚点: -
- 上次实启代次: 5

### 已交确定可读件
- RL-M1-0001 案CASE-OK 卷件 BOX-1042 借阅人 staff-lin 本地读数 9 可能时拍 9/1..9/1 许可 9..11 依据 time_certificate SYNC-M1-9-9-3
- RL-M1-0002 案CASE-SLOW-OK 卷件 BOX-3001 借阅人 staff-chen 本地读数 10 可能时拍 10/1..21/2 许可 10..11 依据 time_certificate SYNC-M1-9-9-4
- RL-M1-0003 案CASE-OFF 卷件 BOX-4000 借阅人 staff-zhao 本地读数 10 可能时拍 10/1..10/1 许可 9..11 依据 segment_voucher TV-M1-0001
- RL-M2-0004 案CASE-M2-OLD 卷件 BOX-5000 借阅人 staff-lin 本地读数 9 可能时拍 9/1..9/1 许可 9..11 依据 time_certificate SYNC-M2-9-9-6
- RL-M2-0005 案CASE-M2-B 卷件 BOX-6001 借阅人 staff-zhao 本地读数 12 可能时拍 12/1..12/1 许可 12..14 依据 time_certificate SYNC-M2-12-12-7

## 全班次记录

```text
班  序号  机器  结果     代次  事件 / 说明
--  ----  ----  -------  ----  ----------
0   1     -     -              [seed] 初始化同一起点：甲机第六代已通过第一次试启但未烧桥；乙、丙机运行第五代。
0   2     M1    pass     6     [trial_pass] 甲机第六代第一次试启自检通过，已登记接班；回旧版的桥仍在。
0   3     M2    pass     5     [boot_pass] 第 5 代在 a 槽自检通过（连续合格 1 次）。
0   4     M2    -              [sync_rejected] 对时件被拒（UNKNOWN_EPOCH）：纪元 'epoch-6' 不在 sync-v5 已知纪元 ['epoch-5']
0   5     M2    -              [sync_rejected] 对时件被拒（SYNC_VERSION_UNSUPPORTED）：实启第 5 代组件无法辨认 sync-v6；旧证不能作为当前校准
0   6     M1    -              [sync_ingested] 对时件 SYNC-M1-9-9-3 生效：参考拍 9，本地 9，每拍真实时长 [1/1,1/1]（exact）。
0   7     M1    -              [archive_released] 交确定可读件 BOX-1042：可能时拍 [9/1,9/1] 全在许可 [9,11] 内；依据 time_certificate SYNC-M1-9-9-3。
0   8     M1    -              [sync_ingested] 对时件 SYNC-M1-9-9-4 生效：参考拍 9，本地 9，每拍真实时长 [1/1,3/2]（slow_legal）。
0   9     M1    -              [archive_released] 交确定可读件 BOX-3001：可能时拍 [10/1,21/2] 全在许可 [10,11] 内；依据 time_certificate SYNC-M1-9-9-4。
0   10    M1    -              [sync_ingested] 对时件 SYNC-M1-9-9-3 生效：参考拍 9，本地 9，每拍真实时长 [1/1,1/1]（exact）。
0   11    M1    -              [segment_voucher_issued] 时段券 TV-M1-0001 发柜 CAB-1042：覆盖本地 [9,10]，可放行至 10（保留 0 个边缘拍不用）；仅限已证整段，断网可续业。
0   12    M1    -              [archive_released] 交确定可读件 BOX-4000：可能时拍 [10/1,10/1] 全在许可 [9,11] 内；依据 segment_voucher TV-M1-0001。
0   13    M1    -              [sync_ingested] 对时件 SYNC-M1-9-9-5 生效：参考拍 9，本地 9，每拍真实时长 [1/1,3/2]（slow_legal）。
0   14    M1    -              [segment_voucher_issued] 时段券 TV-M1-0002 发柜 CAB-1042：覆盖本地 [9,13]，可放行至 12（保留 1 个边缘拍不用）；仅限已证整段，断网可续业。
0   15    M1    -              [sync_ingested] 对时件 SYNC-M1-9-9-3 生效：参考拍 9，本地 9，每拍真实时长 [1/1,1/1]（exact）。
0   16    M2    -              [install_verified] 安装单 TICKET-M2-G6-001 的字节、代次、组件清单和批准摘要核对通过。
0   17    M2    -              [slot_written] 第 6 代已写入 b 槽并逐文件复核；写文件不等于接班。
0   18    M2    -              [slot_switched] 启动选择器已设为 b 槽一次性试启；尚需开机自检回执。
0   19    M2    pass     6     [boot_pass] 第 6 代在 b 槽自检通过（连续合格 2 次）。
0   20    M2    -              [time_recalibrated_by_boot] 实启代次 5→6：时刻校准纪元推进，旧取时证/时段券不再为当前校准。
0   21    M2    -        6     [takeover_registered] 非现役 b 槽开机合格，已登记第 6 代接班；旧 a 槽保留为原地回退。
0   22    M2    -              [sync_ingested] 对时件 SYNC-M2-9-9-6 生效：参考拍 9，本地 9，每拍真实时长 [1/1,1/1]（exact）。
0   23    M2    -              [time_certificate_issued] 取时证 TC-M2-0001：基于 SYNC-M2-9-9-6（sync-v6/epoch-6），校准纪元 2。
0   24    M2    -              [segment_voucher_issued] 时段券 TV-M2-0001 发柜 CAB-2000：覆盖本地 [9,10]，可放行至 10（保留 0 个边缘拍不用）；仅限已证整段，断网可续业。
0   25    M2    -              [archive_released] 交确定可读件 BOX-5000：可能时拍 [9/1,9/1] 全在许可 [9,11] 内；依据 time_certificate SYNC-M2-9-9-6。
0   26    M2    fail     6     [boot_fail] 第 6 代在 b 槽自检失败；材料合格不等于可以登记接班。
0   27    M2    -              [time_recalibrated_by_boot] 实启代次 6→5：时刻校准纪元推进，旧取时证/时段券不再为当前校准。
0   28    M2    pass           [rollback_recovery] 满足有据可查的回退条件：已切回 a 槽第 5 代，恢复自检通过，服务保留。
0   29    M2    -              [install_verified] 安装单 TICKET-M2-G6-001 的字节、代次、组件清单和批准摘要核对通过。
0   30    M2    -              [slot_written] 第 6 代已写入 b 槽并逐文件复核；写文件不等于接班。
0   31    M2    -              [slot_switched] 启动选择器已设为 b 槽一次性试启；尚需开机自检回执。
0   32    M2    pass     6     [boot_pass] 第 6 代在 b 槽自检通过（连续合格 1 次）。
0   33    M2    -              [time_recalibrated_by_boot] 实启代次 5→6：时刻校准纪元推进，旧取时证/时段券不再为当前校准。
0   34    M2    -        6     [takeover_registered] 非现役 b 槽开机合格，已登记第 6 代接班；旧 a 槽保留为原地回退。
0   35    M2    -              [sync_ingested] 对时件 SYNC-M2-9-9-6 生效：参考拍 9，本地 9，每拍真实时长 [1/1,1/1]（exact）。
0   36    M2    -              [time_certificate_issued] 取时证 TC-M2-0002：基于 SYNC-M2-9-9-6（sync-v6/epoch-6），校准纪元 5。
0   37    M2    -              [sync_ingested] 对时件 SYNC-M2-12-12-7 生效：参考拍 12，本地 12，每拍真实时长 [1/1,1/1]（exact）。
0   38    M2    -              [archive_released] 交确定可读件 BOX-6001：可能时拍 [12/1,12/1] 全在许可 [12,14] 内；依据 time_certificate SYNC-M2-12-12-7。
0   39    M1    -              [sync_rejected] 倒拨：本地读数 8 低于上次 9：钟被倒拨
```
```
