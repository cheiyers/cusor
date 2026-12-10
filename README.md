# 订单 BOM 物料需求系统

基于 [一期 PRD](docs/PRD-订单BOM物料需求系统.md) 实现的可运行系统：维护物料/参数/BOM，导入或录入订单，确认后按标准或参数化多层 BOM 展开，输出需求明细与汇总。

## 技术栈

- 后端：FastAPI + SQLAlchemy + SQLite
- 前端：React (Vite)
- 公式：Excel 风格白名单引擎（见 PRD §7）

## 快速启动

### 1. 后端

```bash
cd backend
python3 -m pip install -r requirements.txt
PYTHONPATH=. python3 -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

启动时会自动建库并写入种子数据。

### 2. 前端

```bash
cd frontend
npm install
npm run dev
```

浏览器打开 http://127.0.0.1:5173

### 默认账号

| 用户 | 密码 | 角色 |
|------|------|------|
| admin | admin123 | 主数据维护 |
| clerk | clerk123 | 接单确认 |
| viewer | viewer123 | 只读 |

## 种子样例

- 标准成品 `FG-STD-001`：多层 BOM → 半成品 `SEMI-001` → 钢材 `RAW-STEEL`，另含螺栓
- 参数化成品 `FG-PAR-001`：板材用量 `长度*宽度*密度`；按 `材质` 条件选用不锈钢/铝合金附件
- 客户 `C001` 及映射导入模板

手工建单示例参数：

```text
长度：10 | 宽度：2 | 密度：0.5 | 材质：不锈钢
```

## 从金蝶导出 Excel 导入主数据

将「基本物料」+「BOM单」导入为**标准 BOM**（`is_parametric=false`）：

```bash
cd backend
# 先停掉占用 sqlite 的 API 进程，再执行：
PYTHONPATH=. python3 scripts/import_material_bom_xlsx.py /path/to/物料基本属性&BOM.xlsx
```

导入结果（当前环境已导入）：物料约 18552，BOM 头 6453（默认头 6245），BOM 行 104637。

## 测试

```bash
cd backend
PYTHONPATH=. python3 -m pytest tests/ -q
```

## 业务缺省（未确认前的实现约定）

- 半成品默认**不**参与汇总，除非物料勾选「参与汇总」；界面可再开「含半成品」
- 登录：本地账号 JWT（非 AD/企微）
- 客户导入：支持客户编码或客户名称匹配
- 金样例数值：以种子数据与单测为准，正式金样例待业务补齐

## 文档

- [PRD](docs/PRD-订单BOM物料需求系统.md)
