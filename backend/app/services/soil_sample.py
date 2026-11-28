"""土样采集领域服务。

除了通用登记/流转，这里实现样品归属核对与送检接件流程：

  归属核对  →  ownership_receipt（待核验/已核验）
  送检登记  →  test_delivery（待接件，可接件/不可接件）
  接收样品  →  唯一一笔有效接件落地

所有归属判定都由 :mod:`app.services.ownership` 完成，服务层只负责流程约束。
"""
from __future__ import annotations

from typing import Any

from app.services import ownership as own
from app.services.base import BaseModuleService
from app.store import store

OWNERSHIP_ACTIONS = ("归属核对", "复核通知", "送检登记", "接收样品", "补采样记录")


class SoilSampleService(BaseModuleService):
    MODULE = "soil_sample"
    ENTITY = "土样档案"
    LIST_FIELDS = ["样品编号", "取样钻孔", "取样深度(m)", "样品类型", "取样方法", "取样人", "取样日期", "备注说明", "旧孔号"]
    REQUIRED_FIELDS = ["样品编号", "取样钻孔", "取样深度(m)"]
    STATUS_ORDER = ["待取样", "已取样", "已送检", "检测完成"]
    ACTION_RULES = {
        "登记样品": "已取样",
        "送检登记": "已送检",
        "确认结果": "检测完成",
    }
    NEGATIVE_ACTIONS = []
    EXTRA_FILTER_FIELDS = ["所属项目", "工程", "归属状态", "旧孔号", "归属钻孔键"]

    # ---- 只读视图 -----------------------------------------------------

    # 列表可按工程/归属状态/旧孔号过滤：这些都不是土样表上的原始列，
    # 必须走归属核验，不能用取样钻孔直接匹配，否则同名孔号会串项目。
    RELATION_FILTERS = ("所属项目", "工程", "归属状态", "旧孔号", "归属钻孔键")

    def list_entries(self, **kwargs: Any) -> tuple[list[dict[str, Any]], int]:
        filters = dict(kwargs.pop("filters", None) or {})
        relation_filters = {
            key: filters.pop(key) for key in list(filters) if key in self.RELATION_FILTERS
        }
        if relation_filters:
            rows = list(store.rows(self.MODULE))
            rows = self._apply_relation_filters(rows, relation_filters)
            keyword = kwargs.get("keyword")
            if keyword:
                rows = [
                    row for row in rows
                    if keyword.casefold() in str(row.get("样品编号", "")).casefold()
                ]
            status = kwargs.get("status")
            if status:
                rows = [row for row in rows if row.get("status") == status]
            page = int(kwargs.get("page", 1))
            size = int(kwargs.get("size", 20))
            total = len(rows)
            start = (page - 1) * size
            return (
                [own.enrich_sample(row, with_relations=False) for row in rows[start:start + size]],
                total,
            )
        rows, total = super().list_entries(filters=filters, **kwargs)
        return [own.enrich_sample(row, with_relations=False) for row in rows], total

    def _apply_relation_filters(
        self, rows: list[dict[str, Any]], filters: dict[str, str]
    ) -> list[dict[str, Any]]:
        result = rows
        for key, expected in filters.items():
            expected_cf = expected.casefold()
            if key in ("所属项目", "工程"):
                result = [
                    row for row in result
                    if own.resolve_ownership(row)["状态"] == own.SAMPLE_VERIFIED
                    and own.resolve_ownership(row)["工程"].casefold() == expected_cf
                ]
            elif key == "归属状态":
                result = [
                    row for row in result
                    if own.resolve_ownership(row)["状态"].casefold() == expected_cf
                ]
            elif key == "归属钻孔键":
                result = [
                    row for row in result
                    if own.resolve_ownership(row)["归属钻孔键"].casefold() == expected_cf
                ]
            elif key == "旧孔号":
                result = [
                    row for row in result
                    if expected_cf in str(
                        row.get("旧孔号") or row.get("取样钻孔", "")
                    ).casefold()
                ]
        return result

    def get_entry(self, entry_id: int) -> dict[str, Any] | None:
        row = store.find(self.MODULE, entry_id)
        if row is None:
            return None
        return own.enrich_sample(row, with_relations=True)

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        entry, missing = super().create_entry(values)
        if entry is None:
            return None, missing
        # 登记时填写的旧孔号只作为检索线索，不转化为工程归属。
        entry["旧孔号"] = str(values.get("旧孔号") or "").strip()
        return own.enrich_sample(entry, with_relations=True), []

    # ---- 动作 ---------------------------------------------------------

    def run_action(
        self,
        entry_id: int,
        action: str,
        values: dict[str, Any] | None = None,
        remark: str | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        sample = store.find(self.MODULE, entry_id)
        if sample is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        values = values or {}

        handler = {
            "归属核对": self._verify_ownership,
            "复核通知": self._send_recheck_notice,
            "送检登记": self._register_delivery,
            "接收样品": self._receive_delivery,
            "补采样记录": self._supplement_sampling,
        }.get(action)
        if handler is not None:
            entry, message = handler(sample, values, remark)
            return entry, message

        if action not in self.ACTION_RULES:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"
        entry, message = super().run_action(entry_id, action, values, remark)
        return entry, message

    # ---- 归属核对 -----------------------------------------------------

    def _claim_project(self, values: dict[str, Any]) -> str:
        return str(
            values.get("申请工程")
            or values.get("所属项目")
            or values.get("项目编号")
            or ""
        ).strip()

    def _verify_ownership(
        self, sample: dict[str, Any], values: dict[str, Any], remark: str | None
    ) -> tuple[dict[str, Any], str]:
        with own.OWNERSHIP_LOCK:
            claim = self._claim_project(values)
            coverage = own.resolve_ownership(sample)
            receipt = own.open_receipt(int(sample["id"]), "归属核对")
            if receipt is None:
                receipt = own.create_receipt(
                    sample,
                    applicant=str(values.get("申请方") or "试验室"),
                    claim_project=claim,
                    receipt_type="归属核对",
                    note=remark or "",
                )
            else:
                receipt["申请工程"] = claim or str(receipt.get("申请工程", ""))
                if remark:
                    receipt["说明"] = remark
            own.refresh_receipt_after_evidence(sample, receipt)
            own.reconcile_sample_receipts(sample)
            message = self._receipt_message(receipt, coverage)
        return own.enrich_sample(sample, with_relations=True), message

    def _receipt_message(
        self, receipt: dict[str, Any], coverage: dict[str, Any]
    ) -> str:
        status = str(receipt.get("核验状态", ""))
        if status == "已核验":
            return (
                f"回执{receipt['回执编号']}核验通过：归属工程 {receipt['核验工程']}，"
                f"钻孔键 {receipt['归属钻孔键']}；"
                f"该笔接件{'仍可办理' if receipt.get('是否可办理') else '不可办理'}"
            )
        if status == "已拒绝":
            return f"回执{receipt['回执编号']}核验未通过：{receipt.get('说明', '')}"
        return (
            f"回执{receipt['回执编号']}待核验：{coverage.get('说明', '')}；"
            "取得可核的原始采样记录后可续办"
        )

    def _send_recheck_notice(
        self, sample: dict[str, Any], values: dict[str, Any], remark: str | None
    ) -> tuple[dict[str, Any], str]:
        with own.OWNERSHIP_LOCK:
            coverage = own.resolve_ownership(sample)
            if coverage["状态"] == own.SAMPLE_VERIFIED:
                return (
                    own.enrich_sample(sample, with_relations=True),
                    "该样品归属已核验，无需再发复核通知",
                )
            receipt = own.open_receipt(int(sample["id"]), "复核通知")
            if receipt is None:
                receipt = own.create_receipt(
                    sample,
                    applicant=str(values.get("申请方") or "试验室"),
                    claim_project=self._claim_project(values),
                    receipt_type="复核通知",
                    note=remark or "缺证历史留样，向采样单位请求补充原始采样记录",
                )
            sample["复核通知时间"] = own.now_text()
            sample["归属状态"] = coverage["状态"]
        return (
            own.enrich_sample(sample, with_relations=True),
            f"已登记复核通知，回执{receipt['回执编号']}等待补充凭据",
        )

    # ---- 送检与接件 ---------------------------------------------------

    def _receipt_for_delivery(
        self, sample: dict[str, Any], values: dict[str, Any]
    ) -> dict[str, Any] | None:
        receipt_code = str(values.get("回执编号") or "").strip()
        if receipt_code:
            for row in store.aux("ownership_receipt"):
                if row.get("回执编号") == receipt_code:
                    if int(row.get("样品ID", 0)) != int(sample["id"]):
                        return None
                    return row
            return None
        # 未指定回执时，只复用仍有效的核对（待核验/已核验）。
        # 已拒绝的回执不能被下一笔送检悄悄复用，否则错工程的领用会“复活”。
        open_receipt = own.open_receipt(int(sample["id"]), "归属核对")
        if open_receipt is not None:
            return open_receipt
        latest = own.latest_receipt(int(sample["id"]))
        if latest is not None and latest.get("核验状态") == "已核验":
            return latest
        return None

    def _register_delivery(
        self, sample: dict[str, Any], values: dict[str, Any], remark: str | None
    ) -> tuple[dict[str, Any], str]:
        with own.OWNERSHIP_LOCK:
            sample_id = int(sample["id"])
            if own.active_delivery(sample_id) is not None:
                return (
                    own.enrich_sample(sample, with_relations=True),
                    "该样品已有待接件的送检单，每件样品只允许一笔有效接收",
                )
            if any(
                row.get("状态") == "已接件"
                and row.get("正式接件")
                for row in own.deliveries_of(sample_id)
            ):
                return (
                    own.enrich_sample(sample, with_relations=True),
                    "该样品已有一笔正式接件，不能重复送检",
                )

            receipt = self._receipt_for_delivery(sample, values)
            if receipt is None:
                receipt = own.create_receipt(
                    sample,
                    applicant=str(values.get("申请方") or "试验室"),
                    claim_project=self._claim_project(values),
                    receipt_type="归属核对",
                )
                own.refresh_receipt_after_evidence(sample, receipt)
            if receipt.get("核验状态") == "已拒绝":
                return (
                    own.enrich_sample(sample, with_relations=True),
                    f"回执{receipt['回执编号']}已拒绝，不能据此送检",
                )

            claim = self._claim_project(values) or str(receipt.get("申请工程", ""))
            delivery = own.create_delivery(
                sample,
                applicant=str(values.get("申请方") or "试验室"),
                claim_project=claim,
                receipt=receipt,
            )
            receipt["关联送检编号"] = delivery["送检编号"]
            own.refresh_deliveries_after_evidence(sample)
            own.reconcile_sample_receipts(sample)

            if delivery.get("可接件"):
                receipt["是否可办理"] = True
                message = (
                    f"送检单{delivery['送检编号']}已登记，回执核验工程 "
                    f"{delivery.get('核验工程', '')}，试验室可以接件"
                )
            elif delivery.get("状态") == "已拒绝":
                receipt["是否可办理"] = False
                message = (
                    f"送检单{delivery['送检编号']}已拒绝：{delivery.get('说明', '')}"
                )
            else:
                receipt["是否可办理"] = False
                message = (
                    f"送检单{delivery['送检编号']}已登记，但归属凭据不足，"
                    "试验室暂不能接件；补充原始采样记录后可续办"
                )
                sample["归属状态"] = own.resolve_ownership(sample)["状态"]
        return own.enrich_sample(sample, with_relations=True), message

    def _receive_delivery(
        self, sample: dict[str, Any], values: dict[str, Any], remark: str | None
    ) -> tuple[dict[str, Any], str]:
        with own.OWNERSHIP_LOCK:
            sample_id = int(sample["id"])
            delivery_code = str(values.get("送检编号") or "").strip()
            delivery = None
            for row in own.deliveries_of(sample_id):
                if delivery_code and row.get("送检编号") == delivery_code:
                    delivery = row
                    break
            if delivery is None and not delivery_code:
                delivery = own.active_delivery(sample_id)
            if delivery is None:
                return (
                    own.enrich_sample(sample, with_relations=True),
                    "没有可接收的送检单",
                )
            if delivery.get("状态") == "已接件":
                return (
                    own.enrich_sample(sample, with_relations=True),
                    f"送检单{delivery['送检编号']}已经接件，不能重复接收",
                )
            if delivery.get("状态") != "待接件" or not delivery.get("可接件"):
                return (
                    own.enrich_sample(sample, with_relations=True),
                    f"送检单{delivery['送检编号']}当前不可接件："
                    f"{delivery.get('说明') or '归属凭据未核验'}",
                )
            if any(
                row is not delivery
                and row.get("状态") == "已接件"
                and row.get("正式接件")
                for row in own.deliveries_of(sample_id)
            ):
                return (
                    own.enrich_sample(sample, with_relations=True),
                    "该样品已有一笔正式接件，每件样品只允许一笔有效接收",
                )

            delivery["状态"] = "已接件"
            delivery["正式接件"] = True
            delivery["接件时间"] = own.now_text()
            delivery["说明"] = remark or "试验室已接收样品"
            sample["status"] = "已送检"
            sample["pending"] = True
            own.reconcile_sample_receipts(sample)
        return (
            own.enrich_sample(sample, with_relations=True),
            f"试验室已接件：{delivery['送检编号']}（工程 {delivery.get('核验工程', '')}）",
        )

    # ---- 补证 ---------------------------------------------------------

    def _supplement_sampling(
        self, sample: dict[str, Any], values: dict[str, Any], remark: str | None
    ) -> tuple[dict[str, Any], str]:
        project = str(values.get("项目编号") or values.get("所属项目") or "").strip()
        hole = str(values.get("钻孔编号") or values.get("取样钻孔") or "").strip()
        if not project or not hole:
            return (
                own.enrich_sample(sample, with_relations=True),
                "补充原始采样记录必须同时给出项目编号与钻孔编号",
            )
        if not own.borehole_exists(project, hole):
            return (
                own.enrich_sample(sample, with_relations=True),
                f"工程 {project} 下不存在钻孔 {hole}，不能据此建立采样关系",
            )

        records = store.aux("sampling_record")
        next_id = max((int(row.get("id", 0)) for row in records), default=0) + 1
        record = {
            "id": next_id,
            "记录编号": str(values.get("记录编号") or f"CY-{next_id:04d}"),
            "记录类型": str(values.get("记录类型") or "原始采样记录"),
            "样品编号": str(sample.get("样品编号", "")),
            "项目编号": project,
            "钻孔编号": hole,
            "取样深度(m)": str(values.get("取样深度(m)") or sample.get("取样深度(m)", "")),
            "记录人": str(values.get("记录人") or ""),
            "记录日期": str(values.get("记录日期") or own.now_text()[:10]),
            "有效": True,
            "备注说明": remark or str(values.get("备注说明") or "接单过程中补充的原始采样记录"),
        }
        records.append(record)

        # 只续接本来就在等待凭据的回执与送检单，不新开流程。
        receipts = [
            row for row in own.receipts_of(int(sample["id"]))
            if row.get("核验状态") == "待核验"
        ]
        receipts.sort(key=lambda row: int(row.get("id", 0)))
        for receipt in receipts:
            own.refresh_receipt_after_evidence(sample, receipt)
        own.refresh_deliveries_after_evidence(sample)
        own.reconcile_sample_receipts(sample)

        coverage = own.resolve_ownership(sample)
        sample["归属状态"] = coverage["状态"]
        receipt = receipts[-1] if receipts else own.latest_receipt(int(sample["id"]))
        delivery = own.latest_delivery(int(sample["id"]))
        parts = [f"已补录采样记录 {record['记录编号']}（{project}/{hole}）"]
        if receipt is not None:
            parts.append(
                f"原回执{receipt['回执编号']}核验状态 {receipt['核验状态']}，"
                f"{'可以续办' if receipt.get('是否可续办') else '不可续办'}"
            )
        if delivery is not None:
            if delivery.get("正式接件") and delivery.get("可接件"):
                parts.append(f"唯一正式接件为 {delivery['送检编号']}")
            elif delivery.get("状态") == "已失效":
                parts.append(f"送检单{delivery['送检编号']}已失效，请使用正式接件")
            elif delivery.get("状态") == "已拒绝":
                parts.append(
                    f"送检单{delivery['送检编号']}已拒绝，需按核验工程重新登记送检"
                )
            else:
                parts.append(f"送检单{delivery['送检编号']}状态 {delivery['状态']}")
        elif receipt is not None and receipt.get("是否可续办"):
            parts.append("尚无正式接件，请重新登记送检")
        return own.enrich_sample(sample, with_relations=True), "；".join(parts)
