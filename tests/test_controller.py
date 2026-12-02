from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from museum_update import controller
from museum_update import timekeep
from museum_update.errors import PowerCut, VerificationError
from museum_update.store import Store

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = ROOT / "packages" / "gen6"


class ControllerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.state_dir = Path(self.tmp.name) / "state"
        self.store = Store(self.state_dir)
        self.state = controller.initialize_state(self.store, force=True, package_dir=PACKAGE)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def reload(self):
        self.state = self.store.load()
        return self.state

    def order(self, machine="M2", package=PACKAGE):
        return {
            "order_id": f"TICKET-{machine}",
            "package_order_id": "ORD-G6-001",
            "machine": machine,
            "package": str(package),
            "target_slot": "b",
        }

    def test_seed_matches_requested_start(self):
        m1 = self.state["machines"]["M1"]
        self.assertEqual(m1["state"], "gen6_active_uncommitted")
        self.assertEqual(m1["active_slot"], "b")
        self.assertEqual(m1["min_boot_generation"], 5)
        self.assertFalse(m1["bridge_burned"])
        self.assertEqual(len(m1["receipts"]), 1)
        self.assertEqual(self.state["clock"]["deadline_shift"], 3)

    def test_tampered_component_stops_before_slot_switch(self):
        bad_pkg = Path(self.tmp.name) / "bad-package"
        shutil.copytree(PACKAGE, bad_pkg)
        component = bad_pkg / "files" / "components" / "reader.pack"
        component.write_bytes(component.read_bytes() + b"tampered\n")

        with self.assertRaises(VerificationError):
            controller.install_order(self.store, self.state, self.order("M2", bad_pkg))

        state = self.reload()
        m2 = state["machines"]["M2"]
        self.assertNotIn("b", m2["slots"])
        self.assertIsNone(m2["trial_slot"])
        self.assertEqual(m2["active_slot"], "a")
        self.assertEqual(state["orders"]["TICKET-M2"]["phase"], "rejected")

    def test_failed_trial_with_qualified_material_does_not_take_over(self):
        controller.install_order(self.store, self.state, self.order("M3"))
        outcome = controller.boot_machine(self.store, self.state, "M3", "fail", note="injected")
        self.assertTrue(outcome["rolled_back"])

        m3 = self.reload()["machines"]["M3"]
        self.assertEqual(m3["active_slot"], "a")
        self.assertIsNone(m3["trial_slot"])
        self.assertEqual(m3["state"], "rolled_back_gen5")
        self.assertEqual(m3["last_boot"]["generation"], 5)
        self.assertEqual(m3["slots"]["b"]["status"], "failed")

    def test_early_burn_then_next_failure_loses_rollback(self):
        controller.burn_bridge(
            self.store,
            self.state,
            "M1",
            by="test",
            reason="early",
            accept_early_risk=True,
        )
        controller.advance_shift(self.store, self.state, 1)
        outcome = controller.boot_machine(self.store, self.state, "M1", "fail")
        self.assertTrue(outcome.get("disabled"))

        m1 = self.reload()["machines"]["M1"]
        self.assertEqual(m1["min_boot_generation"], 6)
        self.assertTrue(m1["bridge_burned"])
        self.assertEqual(m1["state"], "disabled_repair_required")

        blocked = controller.boot_machine(self.store, self.state, "M1", "pass", slot="a")
        self.assertTrue(blocked["blocked"])

    def test_waiting_allows_rollback_before_deadline_but_old_blocked_after(self):
        controller.advance_shift(self.store, self.state, 1)
        outcome = controller.boot_machine(self.store, self.state, "M1", "fail")
        self.assertTrue(outcome["rolled_back"])
        m1 = self.reload()["machines"]["M1"]
        self.assertEqual(m1["state"], "rolled_back_gen5")

        controller.advance_shift(self.store, self.state, 2)  # reaches shift 3
        blocked = controller.boot_machine(self.store, self.state, "M1", "pass")
        self.assertTrue(blocked["blocked"])
        self.assertEqual(self.reload()["machines"]["M1"]["state"], "retired_stopped")

    def test_power_cut_after_write_resumes(self):
        with self.assertRaises(PowerCut):
            controller.install_order(
                self.store,
                self.state,
                self.order("M2"),
                power_loss_after="written",
            )

        fresh_store = Store(self.state_dir)
        state = fresh_store.load()
        self.assertEqual(state["orders"]["TICKET-M2"]["phase"], "written")
        controller.resume_pending(fresh_store, state, "M2")

        state = fresh_store.load()
        self.assertEqual(state["orders"]["TICKET-M2"]["status"], "awaiting_boot")
        self.assertEqual(state["machines"]["M2"]["trial_slot"], "b")

        outcome = controller.boot_machine(fresh_store, state, "M2", "pass")
        self.assertFalse(outcome["blocked"])
        self.assertEqual(fresh_store.load()["machines"]["M2"]["last_boot"]["generation"], 6)

    def test_deadline_reconcile_promotes_healthy_trial(self):
        controller.install_order(self.store, self.state, self.order("M2"))
        controller.boot_machine(self.store, self.state, "M2", "pass")
        controller.advance_shift(self.store, self.state, 3)
        results = controller.reconcile_deadline(self.store, self.state)
        actions = {r["machine"]: r["action"] for r in results}
        self.assertEqual(actions["M2"], "deadline_commit")
        m2 = self.reload()["machines"]["M2"]
        self.assertTrue(m2["bridge_burned"])
        self.assertEqual(m2["min_boot_generation"], 6)

    def test_receipt_signature_is_verified(self):
        controller.install_order(self.store, self.state, self.order("M2"))
        controller.boot_machine(self.store, self.state, "M2", "pass")
        state = self.reload()
        receipt = dict(state["machines"]["M2"]["receipts"][-1])
        receipt["result"] = "fail"  # mutate without re-signing
        with self.assertRaises(VerificationError):
            controller.verify_external_receipt(state, "M2", receipt)


class TimekeepingTests(unittest.TestCase):
    """Offline preservation-time authentication (保全时刻认证)."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "state")
        # M1 is seeded on gen 6; M2 runs gen 5.
        self.state = controller.initialize_state(self.store, force=True, package_dir=PACKAGE)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def reload(self):
        self.state = self.store.load()
        return self.state

    def sync(self, machine, *, version="sync-v6", epoch="epoch-6", reading=9, reference=9,
             tick_min="1", tick_max="1", cfrom=9, cuntil=11, sync_id=None):
        art = timekeep.make_sync_artifact(
            self.state, machine=machine, version=version, epoch=epoch,
            reference_tick=reference, local_reading=reading,
            tick_min=tick_min, tick_max=tick_max,
            certified_from=cfrom, certified_until=cuntil, sync_id=sync_id,
        )
        return timekeep.ingest_sync(self.store, self.state, machine, art)

    def case(self, case_id="CASE-1", *, permit=(9, 11), item="BOX-1042", machine="M1"):
        return timekeep.open_case(
            self.state, case_id=case_id, cabinet="CAB-1", item=item,
            permit_start=permit[0], permit_end=permit[1], borrower="staff-lin",
            site="reading-room-3", seal="seal-8821", machine=machine,
        )

    def review(self, reading, *, case_id="CASE-1", machine="M1", method="near",
               site="reading-room-3", seal="seal-8821", near_sync=None):
        return timekeep.review_cabinet(
            self.store, self.state, machine_id=machine, case_id=case_id,
            reading=reading, site=site, seal=seal, method=method, near_sync=near_sync,
        )

    # -- trust derived from what actually booted -- ---------------------------------

    def test_gen6_trusts_v6_only_from_real_boot_(self):
        tc = timekeep.trust_context(self.store, self.state, "M1")
        self.assertTrue(tc["trust_ok"])
        self.assertEqual(tc["booted_generation"], 6)
        self.assertEqual(tc["allowed_versions"], ["sync-v6"])
        self.assertIn("epoch-6", tc["allowed_epochs"])

    def test_gen5_without_boot_receipt_has_no_time_trust(self):
        tc = timekeep.trust_context(self.store, self.state, "M2")
        self.assertFalse(tc["trust_ok"])
        self.assertEqual(tc["allowed_versions"], [])

    def test_gen5_boot_trusts_v5_and_rejects_unknown_epoch(self):
        controller.boot_machine(self.store, self.state, "M2", "pass", slot="a")
        self.reload()
        tc = timekeep.trust_context(self.store, self.state, "M2")
        self.assertEqual(tc["allowed_versions"], ["sync-v5"])
        bad = timekeep.make_sync_artifact(
            self.state, machine="M2", version="sync-v5", epoch="epoch-6",
            reference_tick=9, local_reading=9, tick_min=1, tick_max=1,
            certified_from=9, certified_until=10,
        )
        r = timekeep.ingest_sync(self.store, self.state, "M2", bad)
        self.assertFalse(r["ok"])
        self.assertEqual(r["fault"], "UNKNOWN_EPOCH")

    def test_newer_sync_version_unsupported_on_gen5_component(self):
        controller.boot_machine(self.store, self.state, "M2", "pass", slot="a")
        self.reload()
        art = timekeep.make_sync_artifact(
            self.state, machine="M2", version="sync-v6", epoch="epoch-6",
            reference_tick=9, local_reading=9, tick_min=1, tick_max=1,
            certified_from=9, certified_until=10,
        )
        r = timekeep.ingest_sync(self.store, self.state, "M2", art)
        self.assertFalse(r["ok"])
        self.assertEqual(r["fault"], "SYNC_VERSION_UNSUPPORTED")
        self.assertIn("无法辨认", r["detail"])

    def test_reversal_is_distinct_from_slow_clock(self):
        self.assertTrue(self.sync("M1", reading=10, reference=10)["ok"])
        # A later sync whose local reading went backward is a reversal.
        r = self.sync("M1", reading=9, reference=9, sync_id="REV-1")
        self.assertFalse(r["ok"])
        self.assertEqual(r["fault"], "REVERSAL")
        # A legal slow clock (tick_max > 1) is accepted, not flagged.
        self.state = self.store.load()
        art = timekeep.make_sync_artifact(
            self.state, machine="M1", version="sync-v6", epoch="epoch-6",
            reference_tick=11, local_reading=11, tick_min="1", tick_max="3/2",
            certified_from=10, certified_until=20, sync_id="SLOW-OK",
        )
        r = timekeep.ingest_sync(self.store, self.state, "M1", art)
        self.assertTrue(r["ok"])
        self.assertEqual(r["anchor"]["clock_rate"], "slow_legal")

    # -- release decision: all compatible ticks within permit & segment --------------

    def test_release_when_whole_interval_inside_permit(self):
        self.sync("M1", cuntil=11)
        self.case(permit=(9, 11))
        self.store.save(self.state)
        r = self.review(9)
        self.assertTrue(r["ok"])
        self.assertEqual(r["reason_code"], "RELEASED")
        self.assertEqual(r["interval"]["low"], "9/1")
        self.assertEqual(r["interval"]["high"], "9/1")
        # Pre-rollback signed case is retained.
        self.reload()
        self.assertEqual(len(self.state["timekeeping"]["releases"]), 1)

    def test_slow_clock_early_and_expired_edges_hold(self):
        self.sync("M1", tick_min="1", tick_max="2", cfrom=8, cuntil=20, sync_id="SLOW")
        # Reading 10 -> possible [10,11]; permit 9..10 has high=11 > 10 => expired edge.
        self.case(case_id="C-EXP", permit=(9, 10))
        self.store.save(self.state)
        r = self.review(10, case_id="C-EXP")
        self.assertEqual(r["action"], "hold")
        self.assertEqual(r["reason_code"], "EXPIRED")
        # Same reading, permit 11..20 => low=10 < 11 => early edge.
        self.case(case_id="C-EARLY", permit=(11, 20))
        self.store.save(self.state)
        r = self.review(10, case_id="C-EARLY")
        self.assertEqual(r["action"], "hold")
        self.assertEqual(r["reason_code"], "EARLY")
        # Permit covering the whole interval releases.
        self.case(case_id="C-OK", permit=(10, 20))
        self.store.save(self.state)
        r = self.review(10, case_id="C-OK")
        self.assertTrue(r["ok"])
        self.assertEqual(r["interval"]["high"], "11/1")

    def test_edge_tick_needs_verifiable_near_sync(self):
        self.sync("M1", cfrom=9, cuntil=10)
        self.case(case_id="C-EDGE", permit=(9, 12))
        self.store.save(self.state)
        r = self.review(11, case_id="C-EDGE")
        self.assertEqual(r["reason_code"], "NEEDS_NEAR_SYNC")
        near = timekeep.make_sync_artifact(
            self.state, machine="M1", version="sync-v6", epoch="epoch-6",
            reference_tick=11, local_reading=11, tick_min=1, tick_max=1,
            certified_from=10, certified_until=12, sync_id="NEAR-11",
        )
        r = self.review(11, case_id="C-EDGE", near_sync=near)
        self.assertTrue(r["ok"])
        self.assertEqual(r["based_on_document"], "NEAR-11")

    def test_site_and_seal_must_match_and_clock_face_is_not_enough(self):
        self.sync("M1")
        self.case(permit=(9, 11))
        self.store.save(self.state)
        self.assertEqual(self.review(9, seal="wrong-seal")["reason_code"], "SEAL_MISMATCH")
        self.assertEqual(self.review(9, site="wrong-room")["reason_code"], "SITE_MISMATCH")
        # A reading whose interval falls outside the permit cannot release.
        self.case(case_id="C-EARLY2", permit=(10, 11))
        self.store.save(self.state)
        self.assertEqual(self.review(9, case_id="C-EARLY2")["reason_code"], "EARLY")

    # -- rollback invalidates current calibration but retains old docs ---------------

    def test_rollback_to_gen5_retains_certificate_but_blocks_current_use(self):
        controller.boot_machine(self.store, self.state, "M2", "pass", slot="a")
        self.reload()
        order = {
            "order_id": "T-M2", "package_order_id": "ORD-G6-001", "machine": "M2",
            "package": str(PACKAGE), "target_slot": "b",
        }
        controller.install_order(self.store, self.state, order)
        controller.boot_machine(self.store, self.state, "M2", "pass", note="gen6 trial")
        self.reload()
        self.sync("M2", cuntil=11)
        self.case(case_id="CASE-OLD", machine="M2")
        self.store.save(self.state)
        cert = timekeep.issue_certificate(self.store, self.state, "M2", "CASE-OLD")
        self.assertEqual(cert["version"], "sync-v6")
        r = self.review(10, case_id="CASE-OLD", machine="M2", site="reading-room-3", seal="seal-8821")
        self.assertTrue(r["ok"])

        # Genuine rollback: the trial self-check fails and the old component runs again.
        controller.boot_machine(self.store, self.state, "M2", "fail", note="real rollback")
        self.reload()
        self.assertEqual(self.state["machines"]["M2"]["slots"]["a"]["generation"], 5)
        tc = timekeep.trust_context(self.store, self.state, "M2")
        self.assertEqual(tc["allowed_versions"], ["sync-v5"])
        self.case(case_id="CASE-NEW", machine="M2")
        self.store.save(self.state)
        r = self.review(10, case_id="CASE-NEW", machine="M2")
        self.assertEqual(r["action"], "hold")
        self.assertEqual(r["reason_code"], "VERSION_UNSUPPORTED_BY_COMPONENT")
        # Old signed certificate is retained for audit.
        rec = timekeep.reconstruct(self.state, "M2")
        old = next(c for c in rec["cases"] if c["case"]["case_id"] == "CASE-OLD")
        self.assertEqual(old["certificates"][0]["status"], "retained")

    def test_voucher_offline_release_then_stale_after_recalibration(self):
        self.sync("M1", cuntil=11)
        self.case(case_id="CASE-V", permit=(9, 11))
        self.store.save(self.state)
        v = timekeep.issue_voucher(self.store, self.state, "M1", "CASE-V")
        self.assertEqual(v["local_range"][0], 9)
        r = self.review(10, case_id="CASE-V", method="voucher")
        self.assertTrue(r["ok"])
        self.assertEqual(r["based_on_document"], "TV-M1-0001")
        # Re-sync advances calibration; the old voucher is no longer current.
        self.sync("M1", reading=12, reference=12, cfrom=9, cuntil=20, sync_id="RESYNC")
        self.case(case_id="CASE-V2", permit=(9, 11))
        self.store.save(self.state)
        r = self.review(12, case_id="CASE-V2", method="voucher")
        self.assertEqual(r["reason_code"], "VOUCHER_STALE_OR_MISSING")

    def test_voucher_edge_keeps_guard_ticks(self):
        # Slow clock 1..3/2 certified 9..13: full proven span reaches local 11,
        # but one edge tick is reserved, so only 9..10 may be released.
        self.sync("M1", tick_min="1", tick_max="3/2", cfrom=9, cuntil=13, sync_id="SLOW-V")
        self.case(case_id="CASE-G", permit=(9, 13))
        self.store.save(self.state)
        v = timekeep.issue_voucher(self.store, self.state, "M1", "CASE-G")
        self.assertEqual(v["local_range"], [9, 11])
        self.assertEqual(v["usable_local_until"], 10)
        self.assertEqual(v["edge_guard_ticks"], 1)
        r = self.review(10, case_id="CASE-G", method="voucher")
        self.assertTrue(r["ok"])

        # Separate cases/vouchers exercise the reserved-edge and out-of-span guards.
        self.case(case_id="CASE-G2", permit=(9, 13))
        self.store.save(self.state)
        timekeep.issue_voucher(self.store, self.state, "M1", "CASE-G2")
        r = self.review(11, case_id="CASE-G2", method="voucher")
        self.assertEqual(r["reason_code"], "EDGE_TICK_NEEDS_RECAL")
        self.case(case_id="CASE-G3", permit=(9, 13))
        self.store.save(self.state)
        timekeep.issue_voucher(self.store, self.state, "M1", "CASE-G3")
        r = self.review(12, case_id="CASE-G3", method="voucher")
        self.assertEqual(r["reason_code"], "OUTSIDE_VOUCHER")

    def test_reconstruct_shows_both_cases_after_resync(self):
        self.sync("M1", cuntil=11)
        self.case(case_id="CASE-A", item="BOX-A", permit=(9, 11))
        self.store.save(self.state)
        self.assertTrue(self.review(9, case_id="CASE-A")["ok"])
        self.sync("M1", reading=12, reference=12, cfrom=9, cuntil=14, sync_id="RESYNC2")
        self.case(case_id="CASE-B", item="BOX-B", permit=(9, 14))
        self.store.save(self.state)
        self.assertTrue(self.review(12, case_id="CASE-B")["ok"])
        rec = timekeep.reconstruct(self.state, "M1")
        ids = {c["case"]["case_id"] for c in rec["cases"]}
        self.assertEqual(ids, {"CASE-A", "CASE-B"})
        for c in rec["cases"]:
            self.assertEqual(len(c["releases"]), 1)
            self.assertEqual(c["releases"][0]["case_id"], c["case"]["case_id"])


if __name__ == "__main__":
    unittest.main()
