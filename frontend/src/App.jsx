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
  const profile = getProfile()
  const canEdit = profile.role === 'master_data'
  const [rows, setRows] = useState([])
  const [error, setError] = useState('')
  const [msg, setMsg] = useState('')
  const [q, setQ] = useState('')
  const [editingId, setEditingId] = useState(null)
  const [importFile, setImportFile] = useState(null)
  const empty = { code: '', name: '', unit: 'PCS', material_type: 'raw', include_in_summary: false, remark: '', spec: '', status: 'active', is_purchasable: true }
  const [form, setForm] = useState(empty)
  async function load(keyword = q) {
    setRows(await api.materials.list(keyword, 100))
  }
  useEffect(() => { load().catch((e) => setError(e.message)) }, [])
  async function save(e) {
    e.preventDefault()
    setError(''); setMsg('')
    try {
      if (editingId) await api.materials.update(editingId, form)
      else await api.materials.create(form)
      setForm(empty); setEditingId(null)
      setMsg(editingId ? '已更新物料' : '已新增物料')
      await load()
    } catch (err) { setError(err.message) }
  }
  function editRow(r) {
    setEditingId(r.id)
    setForm({
      code: r.code, name: r.name, unit: r.unit, material_type: r.material_type,
      include_in_summary: r.include_in_summary, remark: r.remark || '', spec: r.spec || '',
      status: r.status || 'active', is_purchasable: r.is_purchasable !== false,
    })
  }
  async function removeRow(id) {
    if (!window.confirm('确认删除该物料？')) return
    try {
      await api.materials.remove(id)
      await load()
    } catch (err) { setError(err.message) }
  }
  async function doImport(e) {
    e.preventDefault()
    if (!importFile) return
    setError(''); setMsg('导入中，大文件可能需要几分钟…')
    try {
      const res = await api.master.importXlsx(importFile, true)
      setMsg(`导入完成：${JSON.stringify(res.stats)}`)
      await load()
    } catch (err) { setError(err.message); setMsg('') }
  }
  return (
    <div>
      <div className="card">
        <h2>物料主数据</h2>
        <form className="row" onSubmit={(e) => { e.preventDefault(); load().catch((err) => setError(err.message)) }}>
          <label>搜索<input value={q} onChange={(e) => setQ(e.target.value)} placeholder="物料号/名称" /></label>
          <button type="submit" className="secondary">查询</button>
        </form>
        {canEdit && (
          <>
            <h3>{editingId ? `编辑 #${editingId}` : '新增/编辑物料'}</h3>
            <form className="row" onSubmit={save}>
              <label>物料号<input value={form.code} onChange={(e) => setForm({ ...form, code: e.target.value })} required disabled={!!editingId} /></label>
              <label>名称<input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required /></label>
              <label>规格<input value={form.spec} onChange={(e) => setForm({ ...form, spec: e.target.value })} /></label>
              <label>单位<input value={form.unit} onChange={(e) => setForm({ ...form, unit: e.target.value })} /></label>
              <label>类型
                <select value={form.material_type} onChange={(e) => setForm({ ...form, material_type: e.target.value })}>
                  <option value="finished">成品</option>
                  <option value="semi">半成品</option>
                  <option value="raw">原材料</option>
                  <option value="phantom">虚拟件</option>
                </select>
              </label>
              <label>参与汇总
                <select value={String(form.include_in_summary)} onChange={(e) => setForm({ ...form, include_in_summary: e.target.value === 'true' })}>
                  <option value="false">否</option>
                  <option value="true">是</option>
                </select>
              </label>
              <button type="submit">{editingId ? '保存修改' : '新增'}</button>
              {editingId && <button type="button" className="secondary" onClick={() => { setEditingId(null); setForm(empty) }}>取消</button>}
            </form>
            <h3>Excel 整库导入（基本物料+BOM单）</h3>
            <p className="muted">会覆盖现有物料/BOM/订单数据。导入后可在 BOM 页把需要的版本改成参数化并维护公式。</p>
            <form className="row" onSubmit={doImport}>
              <label>xlsx 文件<input type="file" accept=".xlsx,.xlsm" onChange={(e) => setImportFile(e.target.files?.[0] || null)} /></label>
              <button type="submit">导入主数据</button>
            </form>
          </>
        )}
        {msg && <p className="ok">{msg}</p>}
        {error && <p className="error">{error}</p>}
      </div>
      <div className="card">
        <table>
          <thead><tr><th>物料号</th><th>名称</th><th>类型</th><th>单位</th><th>汇总</th><th></th></tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id}>
                <td>{r.code}</td><td>{r.name}</td><td>{r.material_type}</td><td>{r.unit}</td><td>{r.include_in_summary ? 'Y' : ''}</td>
                <td>
                  {canEdit && (
                    <>
                      <button type="button" className="secondary" onClick={() => editRow(r)}>编辑</button>{' '}
                      <button type="button" className="danger" onClick={() => removeRow(r.id)}>删除</button>
                    </>
                  )}
                </td>
              </tr>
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

function emptyBomLine(lineNo = 10) {
  return { line_no: lineNo, child_material_id: '', child_code: '', qty_type: 'fixed', qty_fixed: 1, qty_formula: '', enable_formula: '', remark: '' }
}

function BomsPage() {
  const profile = getProfile()
  const canEdit = profile.role === 'master_data'
  const [rows, setRows] = useState([])
  const [materials, setMaterials] = useState([])
  const [error, setError] = useState('')
  const [msg, setMsg] = useState('')
  const [q, setQ] = useState('')
  const [childQ, setChildQ] = useState('')
  const [editingId, setEditingId] = useState(null)
  const [header, setHeader] = useState({
    parent_material_id: '', parent_code: '', is_parametric: false, version: 'V1', status: 'active', is_default: true, remark: '',
  })
  const [lines, setLines] = useState([emptyBomLine(10)])
  const [trialFormula, setTrialFormula] = useState('长度*宽度')
  const [trialParams, setTrialParams] = useState('长度:2 | 宽度:3')
  const [trialResult, setTrialResult] = useState('')

  async function load(keyword = q) {
    setRows(await api.boms.list(keyword, 50, false))
    if (keyword) setMaterials(await api.materials.list(keyword, 50))
  }
  useEffect(() => { load().catch((e) => setError(e.message)) }, [])

  async function searchChildren() {
    setMaterials(await api.materials.list(childQ || q, 50))
  }

  async function openBom(id) {
    setError(''); setMsg('')
    const b = await api.boms.get(id)
    setEditingId(b.id)
    setHeader({
      parent_material_id: String(b.parent_material_id),
      parent_code: b.parent_material_code,
      is_parametric: b.is_parametric,
      version: b.version,
      status: b.status,
      is_default: b.is_default,
      remark: b.remark || '',
    })
    setLines(
      b.lines.length
        ? b.lines.map((l) => ({
            line_no: l.line_no,
            child_material_id: String(l.child_material_id),
            child_code: l.child_material_code,
            qty_type: l.qty_type,
            qty_fixed: l.qty_fixed,
            qty_formula: l.qty_formula || '',
            enable_formula: l.enable_formula || '',
            remark: l.remark || '',
          }))
        : [emptyBomLine(10)],
    )
    const codes = b.lines.map((l) => l.child_material_code).filter(Boolean)
    if (codes[0]) setMaterials(await api.materials.list(codes[0], 50))
  }

  function newBom() {
    setEditingId(null)
    setHeader({ parent_material_id: '', parent_code: '', is_parametric: false, version: 'V1', status: 'active', is_default: true, remark: '' })
    setLines([emptyBomLine(10)])
  }

  async function resolveParent() {
    const list = await api.materials.list(header.parent_code, 20)
    setMaterials(list)
    const hit = list.find((m) => m.code === header.parent_code)
    if (!hit) throw new Error(`找不到母件物料号: ${header.parent_code}`)
    return hit
  }

  async function resolveChildId(line) {
    if (line.child_material_id) return Number(line.child_material_id)
    if (!line.child_code) throw new Error('子件物料号不能为空')
    const list = await api.materials.list(line.child_code, 20)
    const hit = list.find((m) => m.code === line.child_code)
    if (!hit) throw new Error(`找不到子件: ${line.child_code}`)
    return hit.id
  }

  async function save(e) {
    e.preventDefault()
    if (!canEdit) return
    setError(''); setMsg('')
    try {
      const parent = await resolveParent()
      const payloadLines = []
      for (const line of lines) {
        const childId = await resolveChildId(line)
        payloadLines.push({
          line_no: Number(line.line_no) || 10,
          child_material_id: childId,
          qty_type: header.is_parametric ? line.qty_type : 'fixed',
          qty_fixed: Number(line.qty_fixed) || 0,
          qty_formula: header.is_parametric ? (line.qty_formula || '') : '',
          enable_formula: header.is_parametric ? (line.enable_formula || '') : '',
          remark: line.remark || '',
        })
      }
      const payload = {
        parent_material_id: parent.id,
        is_parametric: header.is_parametric,
        version: header.version,
        status: header.status,
        is_default: header.is_default,
        remark: header.remark,
        lines: payloadLines,
      }
      if (editingId) await api.boms.update(editingId, payload)
      else {
        const created = await api.boms.create(payload)
        setEditingId(created.id)
      }
      setMsg('BOM 已保存')
      await load(header.parent_code || q)
    } catch (err) { setError(err.message) }
  }

  async function removeBom(id) {
    if (!window.confirm('确认删除该 BOM？')) return
    try {
      await api.boms.remove(id)
      if (editingId === id) newBom()
      await load()
    } catch (err) { setError(err.message) }
  }

  async function runTrial(e) {
    e.preventDefault()
    setTrialResult('')
    try {
      const parsed = {}
      trialParams.split('|').forEach((part) => {
        const p = part.trim()
        if (!p) return
        const sep = p.includes('：') ? '：' : ':'
        const [k, ...rest] = p.split(sep)
        parsed[k.trim()] = rest.join(sep).trim()
      })
      const res = await api.boms.trial(trialFormula, parsed)
      setTrialResult(`结果=${res.value}；作为启用条件=${res.truthy_as_enable}`)
    } catch (err) { setTrialResult(`失败: ${err.message}`) }
  }

  function updateLine(idx, patch) {
    setLines((prev) => prev.map((l, i) => (i === idx ? { ...l, ...patch } : l)))
  }

  return (
    <div>
      <div className="card">
        <h2>BOM 维护（标准 / 参数化）</h2>
        <form className="row" onSubmit={(e) => { e.preventDefault(); load().catch((err) => setError(err.message)) }}>
          <label>搜索母件/版本<input value={q} onChange={(e) => setQ(e.target.value)} placeholder="如 HL34073B" /></label>
          <button type="submit" className="secondary">查询</button>
          {canEdit && <button type="button" onClick={newBom}>新建 BOM</button>}
        </form>
        <p className="muted">标准 BOM 只能填固定用量；参数化 BOM 可维护用量公式与启用条件。</p>
        {error && <p className="error">{error}</p>}
        {msg && <p className="ok">{msg}</p>}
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
                <td>
                  <button type="button" className="secondary" onClick={() => openBom(b.id).catch((e) => setError(e.message))}>打开</button>{' '}
                  {canEdit && <button type="button" className="danger" onClick={() => removeBom(b.id)}>删除</button>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {canEdit && (
        <div className="card">
          <h3>{editingId ? `编辑 BOM #${editingId}` : '新建 BOM'}</h3>
          <form onSubmit={save}>
            <div className="row">
              <label>母件物料号<input value={header.parent_code} onChange={(e) => setHeader({ ...header, parent_code: e.target.value })} required /></label>
              <label>版本<input value={header.version} onChange={(e) => setHeader({ ...header, version: e.target.value })} required /></label>
              <label>类型
                <select value={String(header.is_parametric)} onChange={(e) => setHeader({ ...header, is_parametric: e.target.value === 'true' })}>
                  <option value="false">标准</option>
                  <option value="true">参数化</option>
                </select>
              </label>
              <label>状态
                <select value={header.status} onChange={(e) => setHeader({ ...header, status: e.target.value })}>
                  <option value="active">生效</option>
                  <option value="draft">草稿</option>
                  <option value="inactive">停用</option>
                </select>
              </label>
              <label>默认
                <select value={String(header.is_default)} onChange={(e) => setHeader({ ...header, is_default: e.target.value === 'true' })}>
                  <option value="true">是</option>
                  <option value="false">否</option>
                </select>
              </label>
              <label>备注<input value={header.remark} onChange={(e) => setHeader({ ...header, remark: e.target.value })} /></label>
            </div>
            <div className="row" style={{ marginTop: 8 }}>
              <label>子件搜索<input value={childQ} onChange={(e) => setChildQ(e.target.value)} /></label>
              <button type="button" className="secondary" onClick={() => searchChildren().catch((e) => setError(e.message))}>刷新子件候选</button>
              <button type="button" className="secondary" onClick={() => setLines((prev) => [...prev, emptyBomLine((prev.length + 1) * 10)])}>加行</button>
            </div>
            <table>
              <thead>
                <tr>
                  <th>行号</th><th>子件物料号</th><th>候选</th><th>用量类型</th><th>固定用量</th><th>用量公式</th><th>启用条件</th><th></th>
                </tr>
              </thead>
              <tbody>
                {lines.map((line, idx) => (
                  <tr key={idx}>
                    <td><input style={{ minWidth: 60 }} value={line.line_no} onChange={(e) => updateLine(idx, { line_no: e.target.value })} /></td>
                    <td><input value={line.child_code} onChange={(e) => updateLine(idx, { child_code: e.target.value, child_material_id: '' })} /></td>
                    <td>
                      <select value={line.child_material_id} onChange={(e) => {
                        const m = materials.find((x) => String(x.id) === e.target.value)
                        updateLine(idx, { child_material_id: e.target.value, child_code: m?.code || line.child_code })
                      }}>
                        <option value="">候选</option>
                        {materials.map((m) => <option key={m.id} value={m.id}>{m.code}</option>)}
                      </select>
                    </td>
                    <td>
                      <select value={line.qty_type} disabled={!header.is_parametric} onChange={(e) => updateLine(idx, { qty_type: e.target.value })}>
                        <option value="fixed">固定</option>
                        <option value="formula">公式</option>
                      </select>
                    </td>
                    <td><input style={{ minWidth: 80 }} type="number" step="any" value={line.qty_fixed} onChange={(e) => updateLine(idx, { qty_fixed: e.target.value })} /></td>
                    <td><input style={{ minWidth: 160 }} disabled={!header.is_parametric} value={line.qty_formula} onChange={(e) => updateLine(idx, { qty_formula: e.target.value, qty_type: 'formula' })} /></td>
                    <td><input style={{ minWidth: 160 }} disabled={!header.is_parametric} value={line.enable_formula} onChange={(e) => updateLine(idx, { enable_formula: e.target.value })} /></td>
                    <td><button type="button" className="danger" onClick={() => setLines((prev) => prev.filter((_, i) => i !== idx))}>删</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p style={{ marginTop: 12 }}><button type="submit">保存 BOM</button></p>
          </form>
          <h3>公式试算</h3>
          <form className="row" onSubmit={runTrial}>
            <label>公式<input value={trialFormula} onChange={(e) => setTrialFormula(e.target.value)} /></label>
            <label>参数<input style={{ minWidth: 260 }} value={trialParams} onChange={(e) => setTrialParams(e.target.value)} /></label>
            <button type="submit" className="secondary">试算</button>
          </form>
          {trialResult && <p className="muted">{trialResult}</p>}
        </div>
      )}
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
    material_code: 'HL34073B', quantity: 1, param_raw: '', customer_order_no: 'PO-DEMO',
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
