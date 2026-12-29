from __future__ import annotations

import json
from typing import Any

MATERIAL_HEADERS = [
    "代码",
    "名称",
    "全名",
    "规格型号",
    "辅助属性类别",
    "物料属性",
    "计量单位组",
    "基本计量单位",
    "采购计量单位",
    "销售计量单位",
    "库存计量单位",
    "默认仓库",
    "来源",
    "数量显示精度",
    "最低存量",
    "最高存量",
    "安全库存数量",
    "备注",
    "采购负责人",
    "毛利率(%)",
    "采购单价",
    "销售单价",
    "是否进行保质期管理",
    "保质期(天)",
    "是否采用业务批次管理",
    "是否自动产生批号",
    "计价方法",
    "计划单价",
    "单价显示精度",
    "存货科目代码",
    "销售收入科目代码",
    "销售成本科目代码",
    "税率(%)",
    "kg",
    "库位备注",
]

BOM_HEADER_HEADERS = [
    "组别代码",
    "BOM单号",
    "组件父阶",
    "物料名称",
    "规格型号",
    "物料类型",
    "单位",
    "用量",
    "使用状态",
    "发料仓库",
    "备注",
    "审核状态",
    "是否含下级",
]

BOM_LINE_HEADERS = [
    "顺序号",
    "物料代码",
    "物料名称",
    "规格型号",
    "物料类型",
    "辅助属性",
    "基本单位",
    "基本用量",
    "单位",
    "用量",
    "损耗率",
    "使用状态",
    "发料仓库",
    "备注",
    "是否含下级",
]

BOM_STATUSES = {
    "draft": "草稿",
    "active": "生效",
    "changing": "变更",
    "inactive": "停用",
    "obsolete": "作废",
}


def parse_fields(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def dump_fields(data: dict[str, Any] | None) -> str:
    if not data:
        return ""
    return json.dumps(data, ensure_ascii=False)


def cell_text(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def material_display(material) -> dict[str, Any]:
    fields = parse_fields(getattr(material, "source_fields", "") or "")
    fallback = {
        "代码": material.code,
        "名称": material.name,
        "规格型号": material.spec or "",
        "基本计量单位": material.unit or "",
        "备注": material.remark or "",
        "物料属性": {"raw": "外购", "finished": "自制", "semi": "组装件", "phantom": "虚拟件"}.get(
            material.material_type, material.material_type
        ),
    }
    for key, value in fallback.items():
        fields.setdefault(key, value)
    return fields


def bom_header_display(header) -> dict[str, Any]:
    fields = parse_fields(getattr(header, "source_fields", "") or "")
    parent = header.parent_material
    fallback = {
        "BOM单号": header.version,
        "组件父阶": parent.code if parent else "",
        "物料名称": parent.name if parent else "",
        "规格型号": parent.spec if parent else "",
        "单位": parent.unit if parent else "",
        "备注": header.remark or "",
        "使用状态": BOM_STATUSES.get(header.status, header.status),
    }
    for key, value in fallback.items():
        fields.setdefault(key, value)
    return fields


def bom_line_display(line) -> dict[str, Any]:
    fields = parse_fields(getattr(line, "source_fields", "") or "")
    child = line.child_material
    fallback = {
        "顺序号": line.line_no,
        "物料代码": child.code if child else "",
        "物料名称": child.name if child else "",
        "规格型号": child.spec if child else "",
        "单位": child.unit if child else "",
        "用量": line.qty_fixed,
        "备注": line.remark or "",
    }
    for key, value in fallback.items():
        fields.setdefault(key, value)
    return fields
