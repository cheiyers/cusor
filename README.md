# 订单 BOM 物料需求系统

基于 [一期 PRD](docs/PRD-订单BOM物料需求系统.md) 实现的可运行系统：维护物料/参数/BOM，导入或录入订单，确认后按标准或参数化多层 BOM 展开，输出需求明细与汇总。

## 技术栈

- 后端：FastAPI + SQLAlchemy + SQLite
- 前端：React (Vite)
- 公式：Excel 风格白名单引擎（见 PRD §7）

## 一键部署（本机 + 局域网）

**可以。** 用一键脚本把前端打进后端，监听 `0.0.0.0:8000`，同一局域网用 `http://你的电脑IP:8000` 访问。

项目目录已放入一次性运行所需内容：

- `vendor/runtime/python`：Windows 64 位便携 Python 3.12，不需要另外安装 Python
- `vendor/wheels`：后端离线依赖包，启动时直接使用，不访问网络
- `frontend/dist`：已经构建好的前端，运行时不需要安装 Node.js

一键部署会按这个顺序执行：

1. 优先使用项目目录里的便携 Python、离线依赖和前端产物
2. 只有这些内容缺失时，才检查本机 Python / Node.js，并在缺失时自动配置
3. 然后启动系统

自动配置规则：

- Windows 依次尝试 `py -3` / `python` / `python3`；若当前是 32 位且本机有 64 位 Python，会自动改用 64 位
- 缺少 Python 时，Windows 会尝试 winget 或官方安装包；Linux 在有管理员权限时尝试 apt；macOS 在已安装 Homebrew 时尝试安装
- 缺少 pip 时，先用当前 Python 自带的 `ensurepip` 修复
- 缺少 Node.js 18+ 或 npm 时，优先下载便携版到 `.deploy/runtime/node`，不要求管理员权限；下载会依次尝试国内镜像和官方地址，失败时再尝试 winget、Homebrew 或 apt
- Windows 会跳过 Microsoft Store 的 python 占位程序，并在常见安装目录中查找已安装的 Python；启动前如果缺少 Python 或 Node.js，都会先自动配置
- 登录令牌使用标准库实现，不再依赖需要编译的 `cryptography` 包，便于在 Windows 上直接安装预编译依赖

依赖策略：

- 已满足的运行环境和已安装的项目依赖会直接复用，不会每次重新下载
- 后端安装到 `backend/.venv`，只在首次或 `requirements.txt` 变更时下载
- 前端 `npm install` 只在首次或 `package.json` / lock 变更时执行
- 前端构建只在源码变更时重新执行
- 如需强制重装：`FORCE_INSTALL=1`

`check-env` 只检查、不安装、不启动：

- Windows：`check-env.bat`
- macOS / Linux：`./check-env.sh`

### Windows

双击或在项目根目录执行：

```bat
start.bat
```

### macOS / Linux

```bash
chmod +x start.sh check-env.sh
./start.sh
```

然后：

1. 本机打开：http://127.0.0.1:8000  
   首页可直接登录，并按「核对主数据 → 录入普通订单或参数订单 → 确认计算 → 查看需求」完成操作。  
2. 查本机 IP（Windows: `ipconfig`，Mac/Linux: `ifconfig` / `ip a`）  
3. 同事浏览器访问：`http://192.168.x.x:8000`  
4. 如无法访问：放行防火墙 TCP 8000 端口  
5. 8000 端口被占用时，会自动改用后面的空闲端口（如 8001），访问和放行防火墙都以窗口里显示的端口为准；同一文件夹的系统已在运行时，不会重复启动  

> 开发调试仍可用：后端 8000 + `frontend` 里 `npm run dev`（5173）。

### 默认账号

| 用户 | 密码 | 角色 |
|------|------|------|
| admin | admin123 | 主数据维护（物料/BOM/参数化/导入） |
| clerk | clerk123 | 接单确认 |
| viewer | viewer123 | 只读 |

### 主数据后续维护

已支持（`admin` 登录）：

- **物料**：页面按「基本物料」表头显示，分页浏览；可新增 / 编辑 / 删除，也可 Excel 整库导入  
- **BOM**：页面按「BOM单」表头显示，分页浏览；状态包括草稿、生效、变更、停用、作废。只有生效状态会参与需求计算  
- **BOM 展开**：子阶物料如果还有下级，可点击展开继续查看  
- **参数字典**：可按编码、名称、类型、状态查询；主数据账号可新增、查看、修改和删除已创建参数。修改编码时会同步更新已引用该参数的 BOM 公式  
- **参数化公式**：编辑时提供函数提示和参数选择，可插入到当前公式格子。函数可以嵌套书写，例如 `IF(AND(长度>0, 宽度>0), ROUND(长度*宽度, 2), 0)`  
- **BOM 维护**：页面新建/打开编辑；可切换 **标准 / 参数化**；支持加行/删行、公式试算  
- **导入**：物料页上传「基本物料+BOM单」xlsx（会覆盖物料/BOM/订单，请谨慎）
- 首次启动或本地只有演示物料时，会自动恢复此前导入的正式物料和 BOM，便于继续查询和编辑

## 种子样例

- 标准成品 `FG-STD-001`：多层 BOM → 半成品 `SEMI-001` → 钢材 `RAW-STEEL`，另含螺栓
- 参数化成品 `FG-PAR-001`：板材用量 `长度*宽度*密度`；按 `材质` 条件选用不锈钢/铝合金附件
- 客户 `C001` 及映射导入模板

首页提供一站式流程。完整订单列表、字段配置和批量处理仍在「订单」页。

导出时可选用已保存的模板。在「导出模板」页把系统字段映射成其他系统需要的列名，也可以增加固定值列；保存后，首页和订单详情导出都会沿用该模板。手工建单示例参数：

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
