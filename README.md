# 岩土工程勘察数据管理系统

岩土工程师、钻探技师和试验员共同管理勘察钻孔数据，记录岩土样品试验结果，核验地层分层后按勘察规范编制报告。

这是一个前后端分离的管理平台：前端 Vue 3 + Vite + TypeScript，后端 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/views/OwnershipView.vue      土样归属核验工作台
│   ├── src/views/SoilSampleDetail.vue   土样详情 / 回执 / 送检接件
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   ├── app/services/ownership.py 归属核验、回执与送检单领域逻辑
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 项目登记 | `project_register` | 勘察项目 | 项目编号、项目名称、工程地点 |
| 钻孔记录 | `borehole_record` | 钻孔档案 | 钻孔编号、所属项目、钻孔深度 |
| 地层划分 | `stratum_layer` | 地层记录 | 所属钻孔、层序编号、层底深度 |
| 土样采集 | `soil_sample` | 土样档案 | 样品编号、取样钻孔、取样深度 |
| 室内试验 | `lab_test` | 试验记录 | 试验编号、样品编号、试验项目 |
| 原位测试 | `in_situ_test` | 测试记录 | 测试编号、测试钻孔、测试类型 |
| 岩样鉴定 | `rock_sample` | 岩样档案 | 岩样编号、取样钻孔、岩石名称 |
| 水文观测 | `groundwater_obs` | 水文记录 | 钻孔编号、初见水位、稳定水位 |
| 钻探日志 | `drilling_log` | 钻探记录 | 钻孔编号、钻进回次、进尺深度 |
| 测绘布点 | `survey_point` | 测点档案 | 测点编号、所属项目、坐标X |
| 剖面图编绘 | `profile_section` | 剖面资料 | 剖面编号、所属项目、剖面起点 |
| 承载力分析 | `bearing_capacity` | 分析结果 | 分析对象、持力层深度、承载力特征值 |
| 物探测试 | `seismic_survey` | 物探数据 | 测线编号、测试方法、测线长度 |
| 参数统计 | `parameter_stat` | 统计成果 | 统计范围、参数名称、样本数量 |
| 勘察报告 | `survey_report` | 报告编制 | 报告编号、所属项目、报告章节 |
| 质量审查 | `quality_check` | 审查记录 | 审查对象、审查类型、审查标准 |
| 仪器标定 | `equipment_calib` | 标定记录 | 仪器名称、仪器编号、标定日期 |
| 数据归档 | `data_archive` | 归档档案 | 归档对象、归档类型、数据量 |

## 土样归属核验与送检接件

钻孔编号只在单个工程内唯一：两个工程可以各自登记 `ZK-A1`。因此土样、试验、
地层等跨模块关联一律使用 `工程编号 + 钻孔编号`（`归属钻孔键`，如 `PROJ-0002/ZK-A1`），
不能只按孔号关联。

- 归属只来自可核的取样关系：`sampling_record` 中登记、且指向真实工程/钻孔的
  原始采样记录或样品交接单。土样行上的“所属项目”只是核验后的展示缓存。
- 只有旧孔号、没有凭据的历史留样标记为“缺证”，可原号调阅（
  `GET /api/ownership/unverified`），但不会被任一工程直接领取，也不会伪造工程关系。
- `ownership_receipt`（归属核对回执）记录实际核验的工程、该笔接件是否仍可办理、
  补证后原回执是否可续办，以及唯一正式接件对应的送检编号。
- `test_delivery`（送检单）每件样品任一时刻最多一笔有效接件；并发送检/接件由
  `OWNERSHIP_LOCK` 串行化，重复请求只会有第一笔成功。

相关接口：

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/ownership/projects` | 按工程列出钻孔与已核验归属的土样 |
| GET | `/api/ownership/samples/{id}` | 样品详情：归属、回执、送检单 |
| GET | `/api/ownership/unverified` | 缺证/待核验样品清单 |
| GET | `/api/ownership/old-hole/{hole_no}` | 按旧孔号原号调阅，不判定归属 |
| POST | `/api/soil_sample/{id}/actions` | 动作：`归属核对`、`复核通知`、`送检登记`、`接收样品`、`补采样记录` |

送检动作的 `values` 可带 `申请工程`（申请方声称的工程）。若与实际核验工程不一致，
回执直接拒绝，且该回执不会被下一笔送检复用。

## 约定

- 全部模块共享前端工作台和一套资源路由。各模块的业务规则位于 `backend/app/services/`。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message, entry }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
