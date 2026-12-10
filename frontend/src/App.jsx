import { useEffect, useState } from 'react'
import { Link, Navigate, Route, Routes, useNavigate, useParams } from 'react-router-dom'
import { api, clearAuth, getProfile, getToken, setAuth } from './api'
import './App.css'

function Login() {
  const nav = useNavigate()
  const [username, setUsername] = useState('clerk')
  const [password, setPassword] = useState('clerk123')
  const [error, setError] = useState('')
  async function onSubmit(e) {
    e.preventDefault()
    setError('')
    try {
      const data = await api.login(username, password)
      setAuth(data.access_token, data)
      nav('/')
    } catch (err) {
      setError(err.message)
    }
  }
  return (
    <div className="login-wrap">
      <form className="card login-card" onSubmit={onSubmit}>
        <h2>订单 BOM 物料需求系统</h2>
        <p className="muted">本地账号：admin/admin123 · clerk/clerk123 · viewer/viewer123</p>
        <div className="row">
          <label>用户名<input value={username} onChange={(e) => setUsername(e.target.value)} /></label>
          <label>密码<input type="password" value={password} onChange={(e) => setPassword(e.target.value)} /></label>
        </div>
        {error && <p className="error">{error}</p>}
        <p><button type="submit">登录</button></p>
      </form>
    </div>
  )
}

function Shell({ children }) {
  const profile = getProfile()
  const nav = useNavigate()
  const path = location.pathname
  const links = [
    ['/', '订单'],
    ['/materials', '物料'],
    ['/params', '参数字典'],
    ['/boms', 'BOM'],
    ['/customers', '客户/模板'],
  ]
  return (
    <div className="layout">
      <aside className="sidebar">
        <h1>BOM 物料需求</h1>
        <nav>
          {links.map(([to, label]) => (
            <Link key={to} to={to} className={path === to || (to !== '/' && path.startsWith(to)) ? 'active' : ''}>
              {label}
            </Link>
          ))}
          <button
            className="linkish"
            onClick={() => {
              clearAuth()
              nav('/login')
            }}
          >
            退出 ({profile.username}/{profile.role})
          </button>
        </nav>
      </aside>
      <main className="content">{children}</main>
    </div>
  )
}

function RequireAuth({ children }) {
  if (!getToken()) return <Navigate to="/login" replace />
  return <Shell>{children}</Shell>
}

function MaterialsPage() {
  const [rows, setRows] = useState([])
  const [error, setError] = useState('')
  const [q, setQ] = useState('')
  const [form, setForm] = useState({
    code: '', name: '', unit: 'PCS', material_type: 'raw', include_in_summary: false, remark: '',
  })
  async function load(keyword = q) {
    setRows(await api.materials.list(keyword, 100))
  }
  useEffect(() => { load().catch((e) => setError(e.message)) }, [])
  async function create(e) {
    e.preventDefault()
    try {
      await api.materials.create(form)
      setForm({ code: '', name: '', unit: 'PCS', material_type: 'raw', include_in_summary: false, remark: '' })
      await load()
    } catch (err) { setError(err.message) }
  }
  return (
    <div>
      <div className="card">
        <h2>物料主数据</h2>
        <form className="row" onSubmit={(e) => { e.preventDefault(); load().catch((err) => setError(err.message)) }}>
          <label>搜索<input value={q} onChange={(e) => setQ(e.target.value)} placeholder="物料号/名称" /></label>
          <button type="submit" className="secondary">查询</button>
        </form>
        <form className="row" onSubmit={create}>
          <label>物料号<input value={form.code} onChange={(e) => setForm({ ...form, code: e.target.value })} required /></label>
          <label>名称<input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required /></label>
          <label>单位<input value={form.unit} onChange={(e) => setForm({ ...form, unit: e.target.value })} /></label>
          <label>类型
            <select value={form.material_type} onChange={(e) => setForm({ ...form, material_type: e.target.value })}>
              <option value="finished">成品</option>
              <option value="semi">半成品</option>
              <option value="raw">原材料</option>
              <option value="phantom">虚拟件</option>
            </select>
          </label>
          <label>半成品参与汇总
            <select value={String(form.include_in_summary)} onChange={(e) => setForm({ ...form, include_in_summary: e.target.value === 'true' })}>
              <option value="false">否</option>
              <option value="true">是</option>
            </select>
          </label>
          <button type="submit">新增</button>
        </form>
        {error && <p className="error">{error}</p>}
      </div>
      <div className="card">
        <table>
          <thead><tr><th>物料号</th><th>名称</th><th>类型</th><th>单位</th><th>汇总</th></tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id}><td>{r.code}</td><td>{r.name}</td><td>{r.material_type}</td><td>{r.unit}</td><td>{r.include_in_summary ? 'Y' : ''}</td></tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

function ParamsPage() {
  const [rows, setRows] = useState([])
  const [form, setForm] = useState({ code: '', name: '', data_type: 'number', unit: '' })
  const [error, setError] = useState('')
  async function load() { setRows(await api.params.list()) }
  useEffect(() => { load().catch((e) => setError(e.message)) }, [])
  async function create(e) {
    e.preventDefault()
    try {
      await api.params.create(form)
      setForm({ code: '', name: '', data_type: 'number', unit: '' })
      await load()
    } catch (err) { setError(err.message) }
  }
  return (
    <div className="card">
      <h2>全局参数字典</h2>
      <form className="row" onSubmit={create}>
        <label>编码<input value={form.code} onChange={(e) => setForm({ ...form, code: e.target.value })} required /></label>
        <label>名称<input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required /></label>
        <label>类型
          <select value={form.data_type} onChange={(e) => setForm({ ...form, data_type: e.target.value })}>
            <option value="number">number</option>
            <option value="text">text</option>
            <option value="boolean">boolean</option>
          </select>
        </label>
        <label>单位<input value={form.unit} onChange={(e) => setForm({ ...form, unit: e.target.value })} /></label>
        <button type="submit">新增</button>
      </form>
      {error && <p className="error">{error}</p>}
      <table>
        <thead><tr><th>编码</th><th>名称</th><th>类型</th><th>单位</th></tr></thead>
        <tbody>{rows.map((r) => <tr key={r.id}><td>{r.code}</td><td>{r.name}</td><td>{r.data_type}</td><td>{r.unit}</td></tr>)}</tbody>
      </table>
    </div>
  )
}

function BomsPage() {
  const [rows, setRows] = useState([])
  const [selected, setSelected] = useState(null)
  const [materials, setMaterials] = useState([])
  const [error, setError] = useState('')
  const [q, setQ] = useState('HL34073B')
  const [form, setForm] = useState({
    parent_material_id: '',
    is_parametric: false,
    version: 'V1',
    status: 'active',
    is_default: true,
    child_material_id: '',
    qty_type: 'fixed',
    qty_fixed: 1,
    qty_formula: '',
    enable_formula: '',
  })
  async function load(keyword = q) {
    setRows(await api.boms.list(keyword, 50, false))
    setMaterials(await api.materials.list(keyword, 50))
    setSelected(null)
  }
  useEffect(() => { load().catch((e) => setError(e.message)) }, [])
  async function openBom(id) {
    try {
      setSelected(await api.boms.get(id))
    } catch (err) { setError(err.message) }
  }
  async function create(e) {
    e.preventDefault()
    try {
      await api.boms.create({
        parent_material_id: Number(form.parent_material_id),
        is_parametric: form.is_parametric,
        version: form.version,
        status: form.status,
        is_default: form.is_default,
        lines: [
          {
            line_no: 10,
            child_material_id: Number(form.child_material_id),
            qty_type: form.qty_type,
            qty_fixed: Number(form.qty_fixed),
            qty_formula: form.qty_formula,
            enable_formula: form.enable_formula,
          },
        ],
      })
      await load()
    } catch (err) { setError(err.message) }
  }
  return (
    <div>
      <div className="card">
        <h2>BOM 维护</h2>
        <form className="row" onSubmit={(e) => { e.preventDefault(); load().catch((err) => setError(err.message)) }}>
          <label>搜索母件/版本<input value={q} onChange={(e) => setQ(e.target.value)} placeholder="如 HL34073B / BOM000009" /></label>
          <button type="submit" className="secondary">查询</button>
        </form>
        <p className="muted">已导入正式标准 BOM；下方可快速新增单行 BOM。</p>
        <form className="row" onSubmit={create}>
          <label>母件
            <select value={form.parent_material_id} onChange={(e) => setForm({ ...form, parent_material_id: e.target.value })} required>
              <option value="">选择</option>
              {materials.map((m) => <option key={m.id} value={m.id}>{m.code} {m.name}</option>)}
            </select>
          </label>
          <label>参数化
            <select value={String(form.is_parametric)} onChange={(e) => setForm({ ...form, is_parametric: e.target.value === 'true' })}>
              <option value="false">标准</option>
              <option value="true">参数化</option>
            </select>
          </label>
          <label>子件
            <select value={form.child_material_id} onChange={(e) => setForm({ ...form, child_material_id: e.target.value })} required>
              <option value="">选择</option>
              {materials.map((m) => <option key={m.id} value={m.id}>{m.code} {m.name}</option>)}
            </select>
          </label>
          <label>用量类型
            <select value={form.qty_type} onChange={(e) => setForm({ ...form, qty_type: e.target.value })}>
              <option value="fixed">固定</option>
              <option value="formula">公式</option>
            </select>
          </label>
          <label>固定用量<input type="number" step="any" value={form.qty_fixed} onChange={(e) => setForm({ ...form, qty_fixed: e.target.value })} /></label>
          <label>用量公式<input value={form.qty_formula} onChange={(e) => setForm({ ...form, qty_formula: e.target.value })} /></label>
          <label>启用条件<input value={form.enable_formula} onChange={(e) => setForm({ ...form, enable_formula: e.target.value })} /></label>
          <button type="submit">创建 BOM</button>
        </form>
        {error && <p className="error">{error}</p>}
      </div>
      <div className="card">
        <table>
          <thead><tr><th>母件</th><th>版本</th><th>类型</th><th>状态</th><th>默认</th><th></th></tr></thead>
          <tbody>
            {rows.map((b) => (
              <tr key={b.id}>
                <td>{b.parent_material_code}</td>
                <td>{b.version}</td>
                <td>{b.is_parametric ? '参数化' : '标准'}</td>
                <td>{b.status}</td>
                <td>{b.is_default ? 'Y' : ''}</td>
                <td><button type="button" className="secondary" onClick={() => openBom(b.id)}>查看行</button></td>
              </tr>
            ))}
          </tbody>
        </table>
        {selected && (
          <div style={{ marginTop: 16 }}>
            <strong>{selected.parent_material_code}</strong> · {selected.version} · 共 {selected.lines.length} 行
            <table>
              <thead><tr><th>行</th><th>子件</th><th>类型</th><th>用量</th><th>公式</th><th>条件</th></tr></thead>
              <tbody>
                {selected.lines.map((l) => (
                  <tr key={l.id}>
                    <td>{l.line_no}</td>
                    <td>{l.child_material_code} {l.child_material_name}</td>
                    <td>{l.qty_type}</td>
                    <td>{l.qty_fixed}</td>
                    <td>{l.qty_formula}</td>
                    <td>{l.enable_formula}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  )
}

function CustomersPage() {
  const [customers, setCustomers] = useState([])
  const [templates, setTemplates] = useState([])
  const [error, setError] = useState('')
  const [cform, setCform] = useState({ code: '', name: '' })
  useEffect(() => {
    Promise.all([api.customers.list(), api.templates.list()])
      .then(([c, t]) => { setCustomers(c); setTemplates(t) })
      .catch((e) => setError(e.message))
  }, [])
  async function createCustomer(e) {
    e.preventDefault()
    try {
      await api.customers.create({ ...cform, status: 'active' })
      setCustomers(await api.customers.list())
      setCform({ code: '', name: '' })
    } catch (err) { setError(err.message) }
  }
  return (
    <div>
      <div className="card">
        <h2>客户</h2>
        <form className="row" onSubmit={createCustomer}>
          <label>编码<input value={cform.code} onChange={(e) => setCform({ ...cform, code: e.target.value })} required /></label>
          <label>名称<input value={cform.name} onChange={(e) => setCform({ ...cform, name: e.target.value })} required /></label>
          <button type="submit">新增客户</button>
        </form>
        {error && <p className="error">{error}</p>}
        <table>
          <thead><tr><th>编码</th><th>名称</th><th>默认模板ID</th></tr></thead>
          <tbody>{customers.map((c) => <tr key={c.id}><td>{c.code}</td><td>{c.name}</td><td>{c.default_template_id || ''}</td></tr>)}</tbody>
        </table>
      </div>
      <div className="card">
        <h2>导入模板</h2>
        <table>
          <thead><tr><th>ID</th><th>名称</th><th>客户ID</th><th>字段数</th></tr></thead>
          <tbody>{templates.map((t) => <tr key={t.id}><td>{t.id}</td><td>{t.name}</td><td>{t.customer_id}</td><td>{t.fields?.length || 0}</td></tr>)}</tbody>
        </table>
      </div>
    </div>
  )
}

function OrdersPage() {
  const [rows, setRows] = useState([])
  const [error, setError] = useState('')
  const [file, setFile] = useState(null)
  const [mode, setMode] = useState('standard')
  const [templateId, setTemplateId] = useState('')
  const [templates, setTemplates] = useState([])
  const [manual, setManual] = useState({
    material_code: 'FG-STD-001', quantity: 1, param_raw: '', customer_order_no: 'PO-DEMO',
  })
  async function load() {
    setRows(await api.orders.list())
    setTemplates(await api.templates.list())
  }
  useEffect(() => { load().catch((e) => setError(e.message)) }, [])

  async function createManual(e) {
    e.preventDefault()
    try {
      await api.orders.create({
        customer_order_no: manual.customer_order_no,
        lines: [{
          line_no: 10,
          material_code: manual.material_code,
          quantity: Number(manual.quantity),
          param_raw: manual.param_raw,
        }],
      })
      await load()
    } catch (err) { setError(err.message) }
  }

  async function doImport(e) {
    e.preventDefault()
    if (!file) return
    try {
      await api.orders.importFile(file, mode, templateId || null)
      await load()
    } catch (err) { setError(err.message) }
  }

  return (
    <div>
      <div className="card">
        <h2>手工建单</h2>
        <form className="row" onSubmit={createManual}>
          <label>销售订单号<input value={manual.customer_order_no} onChange={(e) => setManual({ ...manual, customer_order_no: e.target.value })} /></label>
          <label>本公司物料号<input value={manual.material_code} onChange={(e) => setManual({ ...manual, material_code: e.target.value })} /></label>
          <label>数量<input type="number" step="any" value={manual.quantity} onChange={(e) => setManual({ ...manual, quantity: e.target.value })} /></label>
          <label>参数列<input style={{ minWidth: 280 }} value={manual.param_raw} onChange={(e) => setManual({ ...manual, param_raw: e.target.value })} placeholder="长度：10 | 宽度：2 | 密度：0.5 | 材质：不锈钢" /></label>
          <button type="submit">创建待确认订单</button>
        </form>
      </div>
      <div className="card">
        <h2>Excel 导入</h2>
        <form className="row" onSubmit={doImport}>
          <label>模式
            <select value={mode} onChange={(e) => setMode(e.target.value)}>
              <option value="standard">标准模板</option>
              <option value="mapped">客户映射</option>
            </select>
          </label>
          <label>模板
            <select value={templateId} onChange={(e) => setTemplateId(e.target.value)}>
              <option value="">无</option>
              {templates.map((t) => <option key={t.id} value={t.id}>{t.id} - {t.name}</option>)}
            </select>
          </label>
          <label>文件<input type="file" accept=".xlsx,.xls" onChange={(e) => setFile(e.target.files?.[0] || null)} /></label>
          <button type="submit">上传导入</button>
        </form>
        <p className="muted">标准列：客户名称/客户编码、销售订单号、本公司物料号、客户物料号、数量、客户交期、参数</p>
      </div>
      {error && <p className="error">{error}</p>}
      <div className="card">
        <h2>订单列表</h2>
        <table>
          <thead><tr><th>系统单号</th><th>销售单号</th><th>来源</th><th>状态</th><th>行数</th><th></th></tr></thead>
          <tbody>
            {rows.map((o) => (
              <tr key={o.id}>
                <td>{o.order_no}</td>
                <td>{o.customer_order_no}</td>
                <td>{o.source}</td>
                <td><span className={`badge ${o.status.includes('success') ? 'success' : o.status.includes('fail') ? 'failed' : 'pending'}`}>{o.status}</span></td>
                <td>{o.lines?.length || 0}</td>
                <td><Link to={`/orders/${o.id}`}>打开</Link></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

function OrderDetailPage() {
  const { id } = useParams()
  const [order, setOrder] = useState(null)
  const [details, setDetails] = useState([])
  const [summary, setSummary] = useState([])
  const [includeSemi, setIncludeSemi] = useState(false)
  const [error, setError] = useState('')
  const [msg, setMsg] = useState('')

  async function load() {
    const o = await api.orders.get(id)
    setOrder(o)
    if (o.status.startsWith('calc_')) {
      setDetails(await api.orders.details(id))
      setSummary(await api.orders.summary(id, includeSemi))
    } else {
      setDetails([])
      setSummary([])
    }
  }
  useEffect(() => { load().catch((e) => setError(e.message)) }, [id])
  useEffect(() => {
    if (!order?.status?.startsWith('calc_')) return
    api.orders.summary(id, includeSemi).then(setSummary).catch((e) => setError(e.message))
  }, [includeSemi, id, order?.status])

  async function confirm() {
    setError(''); setMsg('')
    try {
      await api.orders.confirm(id)
      setMsg('计算完成')
      await load()
    } catch (err) { setError(err.message) }
  }

  if (!order) return <div className="card">加载中…</div>
  return (
    <div>
      <div className="card">
        <h2>订单 {order.order_no}</h2>
        <p>销售单号：{order.customer_order_no} · 状态：{order.status} · 来源：{order.source}</p>
        <div className="row">
          <button onClick={confirm}>确认并计算</button>
          <a className="btn secondary" href={`/api/orders/${id}/export/details`} onClick={(e) => {
            e.preventDefault()
            const token = getToken()
            fetch(`/api/orders/${id}/export/details`, { headers: { Authorization: `Bearer ${token}` } })
              .then((r) => r.blob()).then((b) => {
                const url = URL.createObjectURL(b)
                const a = document.createElement('a'); a.href = url; a.download = `${order.order_no}-details.xlsx`; a.click()
              })
          }}>导出明细</a>
          <label>汇总含半成品
            <select value={String(includeSemi)} onChange={(e) => setIncludeSemi(e.target.value === 'true')}>
              <option value="false">否</option>
              <option value="true">是</option>
            </select>
          </label>
        </div>
        {msg && <p className="ok">{msg}</p>}
        {error && <p className="error">{error}</p>}
      </div>
      <div className="card">
        <h3>订单行</h3>
        <table>
          <thead><tr><th>行</th><th>物料</th><th>数量</th><th>参数</th><th>状态</th><th>失败原因</th></tr></thead>
          <tbody>
            {order.lines.map((l) => (
              <tr key={l.id}>
                <td>{l.line_no}</td>
                <td>{l.material_code}</td>
                <td>{l.quantity}</td>
                <td>{l.param_raw || l.params?.map((p) => `${p.param_code}:${p.param_value}`).join(' | ')}</td>
                <td>{l.status}</td>
                <td>{l.failure_reason}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="card">
        <h3>需求明细</h3>
        <table>
          <thead><tr><th>层级</th><th>路径</th><th>物料</th><th>数量</th><th>用量</th><th>跳过</th><th>公式</th></tr></thead>
          <tbody>
            {details.map((d, i) => (
              <tr key={i}>
                <td>{d.level}</td>
                <td>{d.path}</td>
                <td>{d.material_code} {d.material_name}</td>
                <td>{d.quantity}</td>
                <td>{d.qty_per}</td>
                <td>{d.skipped ? 'Y' : ''}</td>
                <td>{d.qty_formula || d.enable_formula}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="card">
        <h3>需求汇总</h3>
        <table>
          <thead><tr><th>物料</th><th>名称</th><th>类型</th><th>单位</th><th>合计</th></tr></thead>
          <tbody>
            {summary.map((s) => (
              <tr key={s.material_code}>
                <td>{s.material_code}</td>
                <td>{s.material_name}</td>
                <td>{s.material_type}</td>
                <td>{s.unit}</td>
                <td>{s.quantity}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route path="/" element={<RequireAuth><OrdersPage /></RequireAuth>} />
      <Route path="/orders/:id" element={<RequireAuth><OrderDetailPage /></RequireAuth>} />
      <Route path="/materials" element={<RequireAuth><MaterialsPage /></RequireAuth>} />
      <Route path="/params" element={<RequireAuth><ParamsPage /></RequireAuth>} />
      <Route path="/boms" element={<RequireAuth><BomsPage /></RequireAuth>} />
      <Route path="/customers" element={<RequireAuth><CustomersPage /></RequireAuth>} />
    </Routes>
  )
}
