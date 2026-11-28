"""土样归属核验测试：同名 ZK-A1 不得跨工程串样品，缺证留样不得被直接领用。"""
from __future__ import annotations

import json
import threading

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import ownership as own
from app.store import store

client = TestClient(app)


def _reset_flow_tables() -> None:
    """每个用例开始前清掉流程运行数据，保持相互独立。"""
    for table in ("ownership_receipt", "test_delivery"):
        store.aux(table).clear()
    store.aux("sampling_record")[:] = [
        row for row in store.aux("sampling_record")
        if not str(row.get("记录编号", "")).startswith(("CY-BU-", "CY-CON-", "CY-T-"))
    ]
    for sample in store.rows("soil_sample"):
        sample.pop("复核通知时间", None)
        sample.pop("归属状态", None)


@pytest.fixture(autouse=True)
def _clean_flow() -> None:
    _reset_flow_tables()
    yield
    _reset_flow_tables()


def act(sample_id: int, action: str, values: dict | None = None) -> dict:
    response = client.post(
        f"/api/soil_sample/{sample_id}/actions",
        json={"action": action, "values": values or {}},
    )
    assert response.status_code == 200
    return response.json()


def detail(sample_id: int) -> dict:
    response = client.get(f"/api/ownership/samples/{sample_id}")
    assert response.status_code == 200
    return response.json()


def project_samples(project_id: str) -> list[str]:
    data = client.get("/api/ownership/projects").json()
    project = next(p for p in data["projects"] if p["项目编号"] == project_id)
    return [
        sample["样品编号"]
        for borehole in project["钻孔"]
        for sample in borehole["土样"]
    ]


class TestSameHoleNumberAcrossProjects:
    """两个工程各登记 ZK-A1 后，样品列表必须按可核关系区分工程。"""

    def test_borehole_number_is_not_globally_unique(self):
        holes = [
            row for row in store.rows("borehole_record")
            if row.get("钻孔编号") == "ZK-A1"
        ]
        assert {row["所属项目"] for row in holes} == {"PROJ-0001", "PROJ-0002"}

    def test_project_one_does_not_gain_project_two_sample(self):
        samples = project_samples("PROJ-0001")
        assert "TY-A1-01" in samples
        assert "TY-B2-A1-01" not in samples
        assert "TY-LS-01" not in samples

    def test_project_two_borehole_holds_its_own_sample(self):
        data = client.get("/api/ownership/projects").json()
        project = next(p for p in data["projects"] if p["项目编号"] == "PROJ-0002")
        hole = next(b for b in project["钻孔"] if b["钻孔编号"] == "ZK-A1")
        assert hole["归属钻孔键"] == "PROJ-0002/ZK-A1"
        assert [s["样品编号"] for s in hole["土样"]] == ["TY-B2-A1-01"]

    def test_cross_module_chain_uses_ownership_not_hole_number(self):
        chain_a = client.get(
            "/api/cross-module/chain?project_id=PROJ-0001").json()["chains"][0]
        chain_b = client.get(
            "/api/cross-module/chain?project_id=PROJ-0002").json()["chains"][0]
        samples_a = {
            s["样品编号"]
            for bh in chain_a["boreholes"] for s in bh["soil_samples"]
        }
        samples_b = {
            s["样品编号"]
            for bh in chain_b["boreholes"] for s in bh["soil_samples"]
        }
        assert "TY-B2-A1-01" not in samples_a
        assert "TY-B2-A1-01" in samples_b
        assert "TY-A1-01" not in samples_b

    def test_lab_tests_follow_verified_ownership(self):
        chain_b = client.get(
            "/api/cross-module/chain?project_id=PROJ-0002").json()["chains"][0]
        assert {t["试验编号"] for t in chain_b["lab_tests"]} == {"SY-B1-01"}

    def test_list_filter_by_project_is_attribution_aware(self):
        data = client.get("/api/soil_sample?所属项目=PROJ-0002").json()
        assert {item["样品编号"] for item in data["items"]} == {
            "TY-B1-01", "TY-B2-A1-01"}

    def test_child_records_do_not_cross_projects_by_hole_number(self):
        chain_b = client.get(
            "/api/cross-module/chain?project_id=PROJ-0002").json()["chains"][0]
        zk_a1 = next(
            b for b in chain_b["boreholes"] if b["钻孔归属键"] == "PROJ-0002/ZK-A1")
        # 项目二的 ZK-A1 没有登记地层/原位测试等子记录，
        # 不能因为孔号同名就把项目一的子记录挂过来。
        assert zk_a1["strata"] == []
        assert zk_a1["in_situ_tests"] == []
        assert zk_a1["groundwater_obs"] == []
        assert zk_a1["drilling_logs"] == []
        assert zk_a1["rock_samples"] == []

    def test_project_one_still_keeps_its_own_child_records(self):
        chain_a = client.get(
            "/api/cross-module/chain?project_id=PROJ-0001").json()["chains"][0]
        zk_a1 = next(
            b for b in chain_a["boreholes"] if b["钻孔归属键"] == "PROJ-0001/ZK-A1")
        assert len(zk_a1["strata"]) >= 4
        assert len(zk_a1["in_situ_tests"]) == 2

    def test_sample_detail_exposes_real_project_source(self):
        row = detail(6)
        assert row["所属项目"] == "PROJ-0002"
        assert row["归属钻孔键"] == "PROJ-0002/ZK-A1"
        assert row["归属状态"] == "已核验"


class TestOldSampleRetrieval:
    """历史土样只有旧孔号时要能原号调阅，但不得伪造工程关系。"""

    def test_old_hole_lookup_returns_missing_evidence_sample_without_owner(self):
        data = client.get("/api/ownership/old-hole/ZK-A1").json()
        legacy = next(item for item in data["items"] if item["样品编号"] == "TY-LS-01")
        assert legacy["归属状态"] == "缺证"
        assert legacy["所属项目"] == ""
        assert legacy["可用于送检"] is False

    def test_legacy_sample_is_not_attached_to_either_project(self):
        assert "TY-LS-01" not in project_samples("PROJ-0001")
        assert "TY-LS-01" not in project_samples("PROJ-0002")

    def test_unverified_list_includes_legacy_sample(self):
        data = client.get("/api/ownership/unverified").json()
        assert "TY-LS-01" in {item["样品编号"] for item in data["items"]}


class TestMissingEvidenceDelivery:
    """缺证留样发起送检，接单过程中补原始采样记录。"""

    def test_delivery_cannot_be_accepted_before_evidence(self):
        result = act(7, "送检登记", {"申请工程": "PROJ-0002", "申请方": "试验室"})
        assert "暂不能接件" in result["message"]
        delivery = detail(7)["送检单列表"][0]
        assert delivery["状态"] == "待接件"
        assert delivery["可接件"] is False

        rejected = act(7, "接收样品", {})
        assert "不可接件" in rejected["message"]
        assert detail(7)["status"] != "已送检"

    def test_receipt_reports_actual_verified_project_and_acceptability(self):
        act(7, "归属核对", {"申请工程": "PROJ-0002", "申请方": "试验室"})
        receipt = detail(7)["回执"]
        assert receipt["核验状态"] == "待核验"
        assert receipt["核验工程"] == ""
        assert receipt["是否可办理"] is False

    def test_recheck_notice_available_for_missing_evidence_sample(self):
        result = act(7, "复核通知", {"申请方": "试验室"})
        assert "复核通知" in result["message"]
        assert result["entry"]["回执"]["申请类型"] == "复核通知"

    def test_supplement_with_wrong_project_rejects_open_receipt(self):
        act(7, "复核通知", {"申请方": "试验室"})
        act(7, "送检登记", {"申请工程": "PROJ-0001", "申请方": "试验室"})
        act(7, "补采样记录", {
            "项目编号": "PROJ-0002", "钻孔编号": "ZK-A1",
            "记录编号": "CY-BU-102",
        })
        row = detail(7)
        assert row["所属项目"] == "PROJ-0002"
        assert row["回执"]["核验状态"] == "已拒绝"
        assert row["回执"]["是否可续办"] is False
        assert row["回执"]["核验工程"] == "PROJ-0002"
        assert row["送检单列表"][0]["状态"] == "已拒绝"

    def test_continuation_after_supplement_requires_new_receipt(self):
        act(7, "复核通知", {"申请方": "试验室"})
        act(7, "送检登记", {"申请工程": "PROJ-0001", "申请方": "试验室"})
        old_receipt = detail(7)["回执"]["回执编号"]
        act(7, "补采样记录", {
            "项目编号": "PROJ-0002", "钻孔编号": "ZK-A1",
            "记录编号": "CY-BU-103",
        })
        # 原回执已拒绝且不可续办；重新送检必须开新回执，不能悄悄复用旧的。
        second = act(7, "送检登记", {"申请工程": "PROJ-0002", "申请方": "试验室"})
        assert "可以接件" in second["message"]
        assert second["entry"]["回执"]["核验状态"] == "已核验"
        assert second["entry"]["回执"]["回执编号"] != old_receipt
        receipts = own.receipts_of(7)
        rejected = [r for r in receipts if r["回执编号"] == old_receipt]
        assert len(rejected) == 1
        assert rejected[0]["核验状态"] == "已拒绝"
        assert rejected[0]["是否可续办"] is False
        # 只有一笔正式接件，且能在回执里查到。
        deliveries = detail(7)["送检单列表"]
        formal = [d for d in deliveries if d["正式接件"] and d["可接件"]]
        assert len(formal) == 1
        assert formal[0]["核验工程"] == "PROJ-0002"
        assert second["entry"]["回执"]["正式接件送检编号"] == formal[0]["送检编号"]

    def test_supplement_continues_receipt_and_marks_single_formal_delivery(self):
        act(7, "送检登记", {"申请工程": "PROJ-0002", "申请方": "试验室"})
        act(7, "补采样记录", {
            "项目编号": "PROJ-0002", "钻孔编号": "ZK-A1",
            "记录编号": "CY-BU-101",
        })
        row = detail(7)
        assert row["所属项目"] == "PROJ-0002"
        assert row["归属钻孔键"] == "PROJ-0002/ZK-A1"
        assert row["回执"]["核验状态"] == "已核验"
        assert row["回执"]["是否可续办"] is True
        assert row["回执"]["是否可办理"] is True
        assert row["回执"]["正式接件送检编号"] == row["送检单列表"][0]["送检编号"]

        accepted = act(7, "接收样品", {})
        assert "已接件" in accepted["message"]
        final = detail(7)
        assert final["status"] == "已送检"
        assert final["回执"]["正式接件送检编号"] == row["回执"]["正式接件送检编号"]
        assert final["回执"]["是否可办理"] is False
        assert final["回执"]["是否可续办"] is False

    def test_project_lists_reflect_supplemented_ownership(self):
        act(7, "送检登记", {"申请工程": "PROJ-0002"})
        act(7, "补采样记录", {
            "项目编号": "PROJ-0002", "钻孔编号": "ZK-A1",
            "记录编号": "CY-BU-104",
        })
        assert "TY-LS-01" in project_samples("PROJ-0002")
        assert "TY-LS-01" not in project_samples("PROJ-0001")

    def test_supplement_with_nonexistent_borehole_is_refused(self):
        result = act(7, "补采样记录", {"项目编号": "PROJ-0001", "钻孔编号": "ZK-X9"})
        assert "不存在钻孔" in result["message"]
        assert detail(7)["归属状态"] == "缺证"

    def test_receive_after_accept_is_not_repeatable(self):
        act(7, "补采样记录", {
            "项目编号": "PROJ-0002", "钻孔编号": "ZK-A1",
            "记录编号": "CY-BU-105",
        })
        act(7, "送检登记", {"申请工程": "PROJ-0002"})
        assert "已接件" in act(7, "接收样品", {})["message"]
        assert "没有可接收的送检单" in act(7, "接收样品", {})["message"]


class TestWrongProjectClaim:
    """没有证据的同名条目不得被另一工程直接领取。"""

    def test_verified_sample_cannot_be_claimed_by_other_project(self):
        result = act(6, "送检登记", {"申请工程": "PROJ-0001", "申请方": "试验室"})
        assert "已拒绝" in result["message"]
        row = detail(6)
        assert row["回执"]["核验状态"] == "已拒绝"
        assert row["回执"]["是否可办理"] is False
        assert all(d["状态"] != "待接件" for d in row["送检单列表"])

    def test_claimant_project_can_deliver_and_accept(self):
        result = act(6, "送检登记", {"申请工程": "PROJ-0002", "申请方": "试验室"})
        assert "可以接件" in result["message"]
        accepted = act(6, "接收样品", {})
        assert "已接件" in accepted["message"]
        assert detail(6)["status"] == "已送检"

    def test_rejected_receipt_is_not_flipped_by_second_claim(self):
        act(6, "送检登记", {"申请工程": "PROJ-0001"})
        rejected = [r for r in own.receipts_of(6) if r["核验状态"] == "已拒绝"]
        assert len(rejected) == 1
        second = act(6, "送检登记", {"申请工程": "PROJ-0002"})
        assert "可以接件" in second["message"]
        # 错工程那张回执保持拒绝，新回执才是可办理的那一张。
        assert rejected[0]["核验状态"] == "已拒绝"
        assert rejected[0]["是否可办理"] is False
        assert second["entry"]["回执"]["回执编号"] != rejected[0]["回执编号"]
        assert second["entry"]["回执"]["核验状态"] == "已核验"


class TestConcurrentDelivery:
    """归属核对返回后并发办理送检时，每件只允许一笔有效接收。"""

    def test_concurrent_deliveries_leave_single_active_receipt(self):
        created = client.post("/api/soil_sample", json={"values": {
            "样品编号": "TY-CON-01", "取样钻孔": "ZK-A1", "取样深度(m)": "1.0-1.5",
        }}).json()
        sample_id = created["entry"]["id"]
        act(sample_id, "补采样记录", {
            "项目编号": "PROJ-0001", "钻孔编号": "ZK-A1", "记录编号": "CY-CON-01",
        })

        messages: list[str] = []
        barrier = threading.Barrier(8)

        def deliver() -> None:
            barrier.wait()
            messages.append(act(sample_id, "送检登记", {"申请工程": "PROJ-0001"})["message"])

        threads = [threading.Thread(target=deliver) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        active = [d for d in own.deliveries_of(sample_id) if d["状态"] == "待接件"]
        assert len(active) == 1
        assert sum(1 for d in active if d["正式接件"]) == 1
        assert sum(1 for message in messages if "可以接件" in message) == 1

    def test_concurrent_accepts_land_exactly_one(self):
        created = client.post("/api/soil_sample", json={"values": {
            "样品编号": "TY-CON-02", "取样钻孔": "ZK-A1", "取样深度(m)": "2.0-2.5",
        }}).json()
        sample_id = created["entry"]["id"]
        act(sample_id, "补采样记录", {
            "项目编号": "PROJ-0001", "钻孔编号": "ZK-A1", "记录编号": "CY-CON-02",
        })
        act(sample_id, "送检登记", {"申请工程": "PROJ-0001"})

        messages: list[str] = []
        barrier = threading.Barrier(6)

        def receive() -> None:
            barrier.wait()
            messages.append(act(sample_id, "接收样品", {})["message"])

        threads = [threading.Thread(target=receive) for _ in range(6)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        accepted = [d for d in own.deliveries_of(sample_id) if d["状态"] == "已接件"]
        assert len(accepted) == 1
        assert sum(1 for message in messages if "已接件" in message) == 1
