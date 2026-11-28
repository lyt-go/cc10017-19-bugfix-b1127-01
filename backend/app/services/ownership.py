"""土样归属核验：把“孔号”升级为可核验的“工程 + 钻孔”取样关系。

设计要点
--------
1. 钻孔编号只在单个工程内唯一。``ZK-A1`` 允许同时存在于多个工程，
   因此任何跨模块关联都必须使用 ``(工程编号, 钻孔编号)`` 这个复合键，
   不能只用孔号。
2. 土样的工程归属只能来自可核的采样关系（``sampling_record`` 中登记的
   原始采样记录 / 交接单，且对应的工程与钻孔真实存在）。
   土样行上的 ``所属项目`` 只是核验后的缓存，不能作为归属依据；
   只有旧孔号、没有凭据的历史留样保持“缺证”，不会被任何工程直接领取。
3. 归属核对回执（``ownership_receipt``）与送检单（``test_delivery``）
   共同保证：一件样品任一时刻最多只有一笔有效接件。
"""
from __future__ import annotations

import threading
from datetime import datetime
from typing import Any

from app.store import store

# FastAPI 的同步接口在线程池里执行；所有会改变回执/送检单的动作都必须串行化，
# 否则两个并发“送检登记”会各自认为自己是第一笔。
OWNERSHIP_LOCK = threading.RLock()

SAMPLE_VERIFIED = "已核验"
SAMPLE_UNVERIFIED = "未核验"
SAMPLE_MISSING = "缺证"
SAMPLE_DISPUTED = "争议"

ACTIVE_DELIVERY_STATES = ("待接件",)
CLOSED_DELIVERY_STATES = ("已接件", "已拒绝", "已失效")


def now_text() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _next_id(rows: list[dict[str, Any]]) -> int:
    return max((int(row.get("id", 0)) for row in rows), default=0) + 1


def _code(prefix: str, value: int) -> str:
    return f"{prefix}-{value:04d}"


def boreholes_of(project_id: str, hole_no: str = "") -> list[dict[str, Any]]:
    """返回工程下真实存在的钻孔记录；hole_no 为空时返回该工程全部钻孔。"""
    rows = store.rows("borehole_record")
    return [
        row for row in rows
        if str(row.get("所属项目", "")) == str(project_id)
        and (not hole_no or str(row.get("钻孔编号", "")) == str(hole_no))
    ]


def borehole_exists(project_id: str, hole_no: str) -> bool:
    return bool(boreholes_of(project_id, hole_no))


def hole_projects(hole_no: str) -> list[str]:
    """返回登记过该孔号的工程；长度大于 1 说明孔号跨工程重名。"""
    projects: list[str] = []
    for row in store.rows("borehole_record"):
        if str(row.get("钻孔编号", "")) != str(hole_no):
            continue
        project = str(row.get("所属项目", ""))
        if project and project not in projects:
            projects.append(project)
    return projects


def child_record_belongs(
    row: dict[str, Any], project_id: str, hole_no: str
) -> bool:
    """判断只带孔号的子记录（地层/原位测试等）能否挂到该工程的钻孔上。

    - 子记录自身写明工程时，必须与工程一致；
    - 未写工程时，只有孔号全局唯一才允许挂载；
      孔号跨工程重名时无法证明来源，宁可留空也不串项目。
    """
    if str(row.get("钻孔编号") or row.get("所属钻孔") or row.get("测试钻孔")
           or row.get("取样钻孔", "")) != str(hole_no):
        return False
    # 首选物理钻孔记录 ID：孔号重名时它是唯一可靠的锚点。
    record_id = row.get("钻孔记录ID")
    if record_id not in (None, ""):
        for borehole in store.rows("borehole_record"):
            if int(borehole.get("id", 0)) == int(record_id):
                return (
                    str(borehole.get("所属项目", "")) == str(project_id)
                    and str(borehole.get("钻孔编号", "")) == str(hole_no)
                )
        return False
    explicit = str(row.get("所属项目") or row.get("项目编号") or "")
    if explicit:
        return explicit == str(project_id)
    return len(hole_projects(hole_no)) <= 1


def sampling_evidence(sample: dict[str, Any]) -> list[dict[str, Any]]:
    """返回该样品可核的采样关系凭据。

    仅按样品编号关联是不够的，还要逐条确认凭据指向的工程/钻孔确实存在，
    否则一张手填的“交接单”就能伪造工程关系。
    """
    sample_no = str(sample.get("样品编号", ""))
    if not sample_no:
        return []
    evidence: list[dict[str, Any]] = []
    for record in store.aux("sampling_record"):
        if not record.get("有效", True):
            continue
        if str(record.get("样品编号", "")) != sample_no:
            continue
        if not borehole_exists(
            str(record.get("项目编号", "")), str(record.get("钻孔编号", ""))
        ):
            continue
        evidence.append(record)
    return evidence


def resolve_ownership(sample: dict[str, Any]) -> dict[str, Any]:
    """纯函数式地判定样品归属，绝不写入或臆造工程关系。"""
    evidence = sampling_evidence(sample)
    projects = {str(item.get("项目编号", "")) for item in evidence}
    projects.discard("")

    candidate: list[str] = []
    for hole in {str(sample.get("取样钻孔", "")), str(sample.get("旧孔号", ""))}:
        if not hole:
            continue
        for row in store.rows("borehole_record"):
            if str(row.get("钻孔编号", "")) == hole:
                project = str(row.get("所属项目", ""))
                if project and project not in candidate:
                    candidate.append(project)

    if len(projects) == 1:
        project = next(iter(projects))
        record = next(
            item for item in evidence if str(item.get("项目编号", "")) == project
        )
        hole = str(record.get("钻孔编号", ""))
        return {
            "状态": SAMPLE_VERIFIED,
            "工程": project,
            "钻孔": hole,
            "归属钻孔键": f"{project}/{hole}",
            "证据": evidence,
            "证据类型": str(record.get("记录类型", "")),
            "证据编号": str(record.get("记录编号", "")),
            "候选工程": candidate,
            "说明": "归属来自可核的原始采样关系",
            "project": project,
            "borehole": hole,
            "verified": True,
        }

    if len(projects) > 1:
        return {
            "状态": SAMPLE_DISPUTED,
            "工程": "",
            "钻孔": "",
            "归属钻孔键": "",
            "证据": evidence,
            "证据类型": "",
            "证据编号": "",
            "候选工程": candidate,
            "说明": "凭据指向多个工程，归属存在争议，不能凭此送检",
            "project": "",
            "borehole": "",
            "verified": False,
        }

    historical = bool(str(sample.get("旧孔号", "")).strip())
    return {
        "状态": SAMPLE_MISSING if historical else SAMPLE_UNVERIFIED,
        "工程": "",
        "钻孔": "",
        "归属钻孔键": "",
        "证据": [],
        "证据类型": "",
        "证据编号": "",
        "候选工程": candidate,
        "说明": "仅有旧孔号，缺少可核的采样关系，不得直接归属任一工程"
        if historical else "尚无原始采样关系凭据",
        "project": "",
        "borehole": "",
        "verified": False,
    }


def sample_belongs_to_project(sample: dict[str, Any], project_id: str) -> bool:
    ownership = resolve_ownership(sample)
    return ownership["状态"] == SAMPLE_VERIFIED and ownership["工程"] == project_id


def sample_belongs_to_borehole(
    sample: dict[str, Any], project_id: str, hole_no: str
) -> bool:
    ownership = resolve_ownership(sample)
    return (
        ownership["状态"] == SAMPLE_VERIFIED
        and ownership["工程"] == project_id
        and ownership["钻孔"] == hole_no
    )


def receipts_of(sample_id: int) -> list[dict[str, Any]]:
    return [
        row for row in store.aux("ownership_receipt")
        if int(row.get("样品ID", 0)) == int(sample_id)
    ]


def latest_receipt(sample_id: int) -> dict[str, Any] | None:
    rows = receipts_of(sample_id)
    if not rows:
        return None
    return max(rows, key=lambda row: int(row.get("id", 0)))


def deliveries_of(sample_id: int) -> list[dict[str, Any]]:
    return [
        row for row in store.aux("test_delivery")
        if int(row.get("样品ID", 0)) == int(sample_id)
    ]


def active_delivery(sample_id: int) -> dict[str, Any] | None:
    for row in deliveries_of(sample_id):
        if row.get("状态") in ACTIVE_DELIVERY_STATES:
            return row
    return None


def latest_delivery(sample_id: int) -> dict[str, Any] | None:
    rows = deliveries_of(sample_id)
    if not rows:
        return None
    return max(rows, key=lambda row: int(row.get("id", 0)))


def create_receipt(
    sample: dict[str, Any],
    *,
    applicant: str,
    claim_project: str,
    receipt_type: str,
    note: str = "",
) -> dict[str, Any]:
    rows = store.aux("ownership_receipt")
    receipt_id = _next_id(rows)
    ownership = resolve_ownership(sample)
    receipt = {
        "id": receipt_id,
        "回执编号": _code("HZ", receipt_id),
        "样品ID": int(sample.get("id", 0)),
        "样品编号": str(sample.get("样品编号", "")),
        "申请方": applicant,
        "申请工程": claim_project,
        "申请类型": receipt_type,
        "核验状态": "待核验",
        "核验工程": "",
        "核验钻孔": "",
        "归属钻孔键": "",
        "证据类型": "",
        "证据编号": "",
        "是否可办理": False,
        "是否可续办": None,
        "正式接件送检编号": "",
        "关联送检编号": "",
        "说明": note,
        "申请时间": now_text(),
        "核验时间": "",
        "候选工程": ownership["候选工程"],
    }
    rows.append(receipt)
    return receipt


def open_receipt(sample_id: int, receipt_type: str) -> dict[str, Any] | None:
    for row in sorted(
        receipts_of(sample_id), key=lambda item: int(item.get("id", 0)), reverse=True
    ):
        if row.get("申请类型") == receipt_type and row.get("核验状态") == "待核验":
            return row
    return None


def create_delivery(
    sample: dict[str, Any],
    *,
    applicant: str,
    claim_project: str,
    receipt: dict[str, Any],
) -> dict[str, Any]:
    rows = store.aux("test_delivery")
    delivery_id = _next_id(rows)
    delivery = {
        "id": delivery_id,
        "送检编号": _code("SJ", delivery_id),
        "样品ID": int(sample.get("id", 0)),
        "样品编号": str(sample.get("样品编号", "")),
        "申请方": applicant,
        "申请工程": claim_project,
        "回执ID": int(receipt.get("id", 0)),
        "回执编号": str(receipt.get("回执编号", "")),
        "状态": "待接件",
        "可接件": False,
        "正式接件": False,
        "核验工程": "",
        "送检时间": now_text(),
        "接件时间": "",
        "说明": "",
    }
    rows.append(delivery)
    return delivery


def refresh_receipt_after_evidence(
    sample: dict[str, Any], receipt: dict[str, Any]
) -> dict[str, Any]:
    """把补充凭据的核验结果写回原回执，并判断原回执能否续办。"""
    ownership = resolve_ownership(sample)
    receipt["核验时间"] = now_text()
    receipt["候选工程"] = ownership["候选工程"]

    if ownership["状态"] == SAMPLE_VERIFIED:
        receipt["核验工程"] = ownership["工程"]
        receipt["核验钻孔"] = ownership["钻孔"]
        receipt["归属钻孔键"] = ownership["归属钻孔键"]
        receipt["证据类型"] = ownership["证据类型"]
        receipt["证据编号"] = ownership["证据编号"]
        claim = str(receipt.get("申请工程", ""))
        if claim and claim != ownership["工程"]:
            receipt["核验状态"] = "已拒绝"
            receipt["是否可办理"] = False
            receipt["是否可续办"] = False
            receipt["说明"] = (
                f"补充凭据核验为 {ownership['工程']}，与申请工程 {claim} 不一致，"
                "原回执不可续办"
            )
        else:
            receipt["核验状态"] = "已核验"
            receipt["是否可续办"] = True
            receipt["是否可办理"] = bool(
                active_delivery(int(sample.get("id", 0)))
            )
            receipt["说明"] = "补充凭据已核验，原回执可以续办"
    elif ownership["状态"] == SAMPLE_DISPUTED:
        receipt["核验状态"] = "已拒绝"
        receipt["是否可办理"] = False
        receipt["是否可续办"] = False
        receipt["说明"] = "补充凭据指向多个工程，原回执不可续办"
    else:
        receipt["核验状态"] = "待核验"
        receipt["是否可办理"] = False
        receipt["是否可续办"] = None
        receipt["说明"] = "凭据仍不足，回执继续等待补证"
    return receipt


def refresh_deliveries_after_evidence(sample: dict[str, Any]) -> None:
    """补证后只保留一笔可接件的正式送检单，其余待接件单失效。"""
    ownership = resolve_ownership(sample)
    pending = [
        row for row in deliveries_of(int(sample.get("id", 0)))
        if row.get("状态") == "待接件"
    ]
    if not pending:
        return
    pending.sort(key=lambda row: int(row.get("id", 0)), reverse=True)
    formal = pending[0]
    for index, delivery in enumerate(pending):
        claim = str(delivery.get("申请工程", ""))
        if ownership["状态"] == SAMPLE_VERIFIED:
            if claim and claim != ownership["工程"]:
                delivery["状态"] = "已拒绝"
                delivery["可接件"] = False
                delivery["正式接件"] = False
                delivery["说明"] = (
                    f"凭据核验为 {ownership['工程']}，与申请工程 {claim} 不一致"
                )
            elif index == 0:
                delivery["可接件"] = True
                delivery["正式接件"] = True
                delivery["核验工程"] = ownership["工程"]
                delivery["说明"] = "凭据已核验，这是本样品唯一的正式接件"
            else:
                delivery["状态"] = "已失效"
                delivery["可接件"] = False
                delivery["正式接件"] = False
                delivery["说明"] = "已有更新的正式接件，本笔失效"
        elif ownership["状态"] == SAMPLE_DISPUTED:
            delivery["状态"] = "已拒绝"
            delivery["可接件"] = False
            delivery["正式接件"] = False
            delivery["说明"] = "归属存在争议，不能接件"
        else:
            delivery["可接件"] = False
            delivery["正式接件"] = False

    receipt = latest_receipt(int(sample.get("id", 0)))
    if receipt is not None:
        formal_no = (
            str(formal.get("送检编号", ""))
            if ownership["状态"] == SAMPLE_VERIFIED
            and formal.get("状态") == "待接件"
            else ""
        )
        receipt["正式接件送检编号"] = formal_no
        if not formal_no:
            receipt["是否可办理"] = False


def reconcile_sample_receipts(sample: dict[str, Any]) -> None:
    """把样品当前的送检单事实回写到回执的“是否可办理/正式接件”字段。"""
    sample_id = int(sample.get("id", 0))
    delivery_rows = deliveries_of(sample_id)
    active = next(
        (row for row in delivery_rows if row.get("状态") == "待接件"), None)
    formal = next(
        (row for row in delivery_rows
         if row.get("状态") == "已接件" and row.get("正式接件")), None)
    for receipt in receipts_of(sample_id):
        if receipt.get("核验状态") != "已核验":
            receipt["是否可办理"] = False
            continue
        pending_formal = next(
            (row for row in delivery_rows
             if row.get("状态") == "待接件" and row.get("正式接件")), None)
        receipt["是否可办理"] = pending_formal is not None and bool(pending_formal.get("可接件"))
        if formal is not None:
            receipt["正式接件送检编号"] = str(formal.get("送检编号", ""))
            receipt["是否可续办"] = False
        elif pending_formal is not None:
            receipt["正式接件送检编号"] = str(pending_formal.get("送检编号", ""))


def enrich_sample(
    sample: dict[str, Any],
    *,
    with_relations: bool = True,
) -> dict[str, Any]:
    """返回列表/详情使用的样品视图；归属字段全部由核验结果计算。"""
    row = dict(sample)
    ownership = resolve_ownership(sample)
    row["旧孔号"] = str(sample.get("旧孔号", ""))
    row["归属状态"] = ownership["状态"]
    row["所属项目"] = ownership["工程"]
    row["归属钻孔键"] = ownership["归属钻孔键"]
    row["可送检"] = ownership["状态"] == SAMPLE_VERIFIED
    row["归属"] = ownership
    if with_relations:
        reconcile_sample_receipts(sample)
        row["回执"] = latest_receipt(int(sample.get("id", 0)))
        row["送检单列表"] = deliveries_of(int(sample.get("id", 0)))
    return row


def summary_of_sample(sample: dict[str, Any]) -> dict[str, Any]:
    ownership = resolve_ownership(sample)
    return {
        "样品ID": int(sample.get("id", 0)),
        "样品编号": str(sample.get("样品编号", "")),
        "归属状态": ownership["状态"],
        "所属项目": ownership["工程"],
        "归属钻孔键": ownership["归属钻孔键"],
        "可送检": ownership["状态"] == SAMPLE_VERIFIED,
        "候选工程": ownership["候选工程"],
        "回执": latest_receipt(int(sample.get("id", 0))),
        "送检单": latest_delivery(int(sample.get("id", 0))),
    }
