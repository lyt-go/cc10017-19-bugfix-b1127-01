"""岩土工程勘察数据管理系统 后端服务入口。

启动：uvicorn app.main:app --host 127.0.0.1 --port 8000
健康检查：GET /api/health
"""
from __future__ import annotations

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.cross_module import cross_module_chain, cross_module_summary
from app.routers import ROUTERS
from app.services import ownership as ownership_flow
from app.services.soil_sample import SoilSampleService
from app.store import store

app = FastAPI(title="岩土工程勘察数据管理系统", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/api/health")
def health() -> dict[str, object]:
    """健康检查：确认服务已经监听、示例数据已经就绪。"""
    return {"ok": True, "app": settings.app_name, "modules": len(store.module_names())}


@app.get("/api/overview")
def overview() -> dict[str, object]:
    """运营概览：把各业务模块的待处理量汇总成看板卡片。"""
    return store.overview()


@app.get("/api/cross-module/chain")
def get_cross_module_chain(
    project_id: str = Query(default="", description="按项目编号过滤，为空则返回全部项目"),
) -> dict[str, object]:
    """跨模块数据流：按项目聚合完整勘察业务流程。"""
    return cross_module_chain(project_id)


@app.get("/api/cross-module/summary")
def get_cross_module_summary() -> dict[str, object]:
    """跨模块摘要：展示全部18个模块的数据完整性统计。"""
    return cross_module_summary()


# ---------------------------------------------------------------------------
# 归属核验工作台：按工程返回钻孔与“可凭此送检的土样”，并提供样品详情。
# 固定路径必须在资源路由之前注册，否则 /api/{module} 会把 ownership 当成模块名。
# ---------------------------------------------------------------------------
_soil_service = SoilSampleService()


def _register_ownership_routes() -> None:
    @app.get("/api/ownership/projects")
    def ownership_projects() -> dict[str, object]:
        """按工程列出钻孔与归属已核验的土样，同名孔号不会互相串数据。"""
        projects = []
        for project in store.rows("project_register"):
            project_id = str(project.get("项目编号", ""))
            boreholes = []
            for borehole in store.rows("borehole_record"):
                if str(borehole.get("所属项目", "")) != project_id:
                    continue
                hole_no = str(borehole.get("钻孔编号", ""))
                samples = [
                    ownership_flow.summary_of_sample(sample)
                    for sample in store.rows("soil_sample")
                    if ownership_flow.sample_belongs_to_borehole(
                        sample, project_id, hole_no)
                ]
                boreholes.append({
                    "钻孔编号": hole_no,
                    "归属钻孔键": f"{project_id}/{hole_no}",
                    "钻孔深度(m)": borehole.get("钻孔深度(m)", ""),
                    "status": borehole.get("status", ""),
                    "土样": samples,
                })
            projects.append({
                "项目编号": project_id,
                "项目名称": project.get("项目名称", ""),
                "钻孔": boreholes,
            })
        return {"projects": projects}


    @app.get("/api/ownership/samples/{entry_id}")
    def ownership_sample(entry_id: int) -> dict[str, object]:
        """样品详情：归属核验、回执与送检单，供试验室接件前核对。"""
        entry = _soil_service.get_entry(entry_id)
        if entry is None:
            raise HTTPException(status_code=404, detail=f"土样档案 {entry_id} 不存在或已归档")
        return entry


    @app.get("/api/ownership/old-hole/{hole_no}")
    def ownership_by_old_hole(hole_no: str) -> dict[str, object]:
        """按旧孔号原号调阅历史土样。

        只按旧孔号检索并明确标注“不能据此判定工程归属”，
        不会把同名孔号对应的任一工程写成已证明的来源。
        """
        items = []
        for sample in store.rows("soil_sample"):
            hole_fields = {
                str(sample.get("旧孔号", "")),
                str(sample.get("取样钻孔", "")),
            }
            if hole_no not in hole_fields:
                continue
            coverage = ownership_flow.resolve_ownership(sample)
            items.append({
                "样品ID": int(sample.get("id", 0)),
                "样品编号": sample.get("样品编号", ""),
                "旧孔号": str(sample.get("旧孔号", "")) or str(sample.get("取样钻孔", "")),
                "取样深度(m)": sample.get("取样深度(m)", ""),
                "归属状态": coverage["状态"],
                "所属项目": coverage["工程"],
                "归属钻孔键": coverage["归属钻孔键"],
                "归属说明": coverage["说明"],
                "可用于送检": coverage["状态"] == ownership_flow.SAMPLE_VERIFIED,
                "候选工程": coverage["候选工程"],
            })
        return {
            "查询孔号": hole_no,
            "matched_by": "旧孔号",
            "note": "同号孔可能存在于多个工程；未核验归属的样品不会归属于任一工程",
            "items": items,
            "total": len(items),
        }


    @app.get("/api/ownership/unverified")
    def ownership_unverified() -> dict[str, object]:
        """缺证/待核验样品清单：历史留样可原号调阅并发复核通知。"""
        items = []
        for sample in store.rows("soil_sample"):
            coverage = ownership_flow.resolve_ownership(sample)
            if coverage["状态"] == ownership_flow.SAMPLE_VERIFIED:
                continue
            items.append({
                "样品ID": int(sample.get("id", 0)),
                "样品编号": sample.get("样品编号", ""),
                "旧孔号": sample.get("旧孔号", ""),
                "取样钻孔": sample.get("取样钻孔", ""),
                "归属状态": coverage["状态"],
                "候选工程": coverage["候选工程"],
                "说明": coverage["说明"],
                "回执": ownership_flow.latest_receipt(int(sample.get("id", 0))),
            })
        return {"items": items, "total": len(items)}


_register_ownership_routes()

# 资源路由含 /api/{module}，必须在全部固定路径（health / overview /
# cross-module / ownership）之后注册，否则动态路径会抢先匹配。
for module in ROUTERS:
    app.include_router(module.router)
