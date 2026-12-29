import { useEffect, useMemo, useState } from 'react'
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom'
import { api, clearAuth, getProfile, getToken, setAuth } from './api'
import { clearAllDrafts, draftModules, usePersistedState } from './drafts'
import './App.css'

const NAV_GROUPS = [
  {
    title: '业务',
    links: [
      ['/', '首页', 'home'],
      ['/orders', '订单', 'orders'],
    ],
  },
  {
    title: '主数据',
    links: [
      ['/materials', '物料', 'materials'],
      ['/boms', 'BOM', 'boms'],
      ['/params', '参数字典', 'params'],
    ],
  },
  {
    title: '输出',
    links: [
      ['/customers', '客户/模板', 'customers'],
      ['/export-templates', '导出模板', 'exports'],
    ],
  },
]

function pageId(path) {
  if (path === '/') return 'home'
  if (/^\/orders\/\d+/.test(path)) return 'order-detail'
  if (path.startsWith('/orders')) return 'orders'
  if (path.startsWith('/materials')) return 'materials'
  if (path.startsWith('/boms')) return 'boms'
  if (path.startsWith('/params')) return 'params'
  if (path.startsWith('/customers')) return 'customers'
  if (path.startsWith('/export-templates')) return 'exports'
  return 'home'
}

function Shell({ children }) {
  const profile = getProfile()
  const location = useLocation()
  const path = location.pathname
  const [drafts, setDrafts] = useState(() => draftModules())
  useEffect(() => {
    const sync = () => setDrafts(draftModules())
    window.addEventListener('bom-draft', sync)
    return () => window.removeEventListener('bom-draft', sync)
  }, [])
  return (
    <div className="layout">
      <aside className="sidebar">
        <h1>BOM 物料需求</h1>
        <nav>
          {NAV_GROUPS.map((group) => (
            <div key={group.title} className="nav-group">
              <div className="nav-title">{group.title}</div>
              {group.links.map(([to, label, module]) => (
                <Link key={to} to={to} className={pageId(path) === pageId(to) ? 'active' : ''}>
                  <span>{label}</span>
                  {drafts.has(module) && <i className="draft-dot" title="有未保存内容" />}
                </Link>
              ))}
            </div>
          ))}
        </nav>
        <div className="sidebar-foot">
          <div className="who">{profile.display_name || profile.username} · {ROLE_LABEL[profile.role] || profile.role}</div>
          <button
            className="linkish"
            onClick={() => {
              clearAuth()
              clearAllDrafts()
              window.location.assign('/')
            }}
          >
            退出
          </button>
        </div>
      </aside>
      <main className="content">{children}</main>
    </div>
  )
}

function DraftNotice({ show, onDiscard }) {
  if (!show) return null
  return (
    <div className="draft-notice">
      <span>已恢复未保存的内容。切换模块或刷新后仍会保留，保存后才写入系统。</span>
      <button type="button" className="secondary" onClick={onDiscard}>放弃草稿</button>
    </div>
  )
}

function KeepAlive({ id, active, children }) {
  return (
    <div className="page-pane" hidden={active !== id} aria-hidden={active !== id}>
      {children}
    </div>
  )
}

const MATERIAL_HEADERS = [
  '代码', '名称', '全名', '规格型号', '辅助属性类别', '物料属性', '计量单位组', '基本计量单位',
  '采购计量单位', '销售计量单位', '库存计量单位', '默认仓库', '来源', '数量显示精度', '最低存量',
  '最高存量', '安全库存数量', '备注', '采购负责人', '毛利率(%)', '采购单价', '销售单价',
  '是否进行保质期管理', '保质期(天)', '是否采用业务批次管理', '是否自动产生批号', '计价方法',
  '计划单价', '单价显示精度', '存货科目代码', '销售收入科目代码', '销售成本科目代码', '税率(%)', 'kg', '库位备注',
]

const BOM_HEADERS = [
  '组别代码', 'BOM单号', '组件父阶', '物料名称', '规格型号', '物料类型', '单位', '用量',
  '使用状态', '发料仓库', '备注', '审核状态', '是否含下级',
]

const BOM_LINE_HEADERS = [
  '顺序号', '物料代码', '物料名称', '规格型号', '物料类型', '辅助属性', '基本单位', '基本用量',
  '单位', '用量', '损耗率', '使用状态', '发料仓库', '备注', '是否含下级',
]

const STATUS_LABEL = { draft: '草稿', active: '生效', changing: '变更', inactive: '停用', obsolete: '作废' }
const ROLE_LABEL = { master_data: '主数据', order_clerk: '接单', viewer: '只读' }
const MATERIAL_TYPE_LABEL = { finished: '成品', semi: '半成品', raw: '原材料', phantom: '虚拟件' }
const LINE_STATUS_LABEL = { pending: '待确认', invalid: '校验失败', success: '成功', failed: '失败', stale: '待重算' }
const ORDER_LIST_PRIMARY = ['订单号', '客户名称', 'HL物料号', '产品名称', '规格型号', '数量', '参数', '项目名称']
const ORDER_HEADER_KEYS = ['customer_order_no', 'order_date', 'customer_name', 'project_name']
const ORDER_LINE_PRIMARY = ['material_code', 'customer_material_code', 'product_name', 'spec', 'unit', 'quantity', 'delivery_date', 'param_raw', 'remark']
function blankText(value) {
  return !String(value ?? '').trim()
}
const ORDER_STATUS_LABEL = {
  draft_pending: '待确认',
  calculating: '计算中',
  calc_all_success: '全部成功',
  calc_partial: '部分成功',
  calc_all_failed: '全部失败',
  pending_recalc: '待重算',
}
const FLOW_STEPS = [
  ['login', '登录'],
  ['master', '核对主数据'],
  ['order', '录入订单'],
  ['confirm', '确认计算'],
  ['result', '查看需求'],
]

function downloadOrderFile(orderId, kind, filename, templateId = '', includeSemi = false) {
  const token = getToken()
  const params = new URLSearchParams()
  if (templateId) params.set('template_id', templateId)
  if (kind === 'summary') params.set('include_semi', includeSemi ? 'true' : 'false')
  const query = params.toString()
  return fetch(`/api/orders/${orderId}/export/${kind}${query ? `?${query}` : ''}`, { headers: { Authorization: `Bearer ${token}` } })
    .then(async (r) => {
      if (!r.ok) throw new Error(await r.text())
      return r.blob()
    })
    .then((b) => {
      const url = URL.createObjectURL(b)
      const a = document.createElement('a')
      a.href = url
      a.download = filename
      a.click()
    })
}

function defaultTemplateId(templates, dataset) {
  const rows = templates.filter((item) => item.dataset === dataset)
  return String((rows.find((item) => item.is_default) || rows[0] || {}).id || '')
}

function HomeRoute() {
  const [ready, setReady] = useState(0)
  if (!getToken()) return <HomePage key={`guest-${ready}`} onAuthed={() => setReady((n) => n + 1)} />
  return <RequireAuth><HomePage key={`user-${ready}`} /></RequireAuth>
}

function HomePage({ onAuthed }) {
  const loggedIn = Boolean(getToken())
  const profile = getProfile()
  const canEdit = profile.role === 'master_data' || profile.role === 'order_clerk'
  const isMaster = profile.role === 'master_data'
  const [username, setUsername] = useState('clerk')
  const [password, setPassword] = useState('clerk123')
  const [loginError, setLoginError] = useState('')
  const emptyHeader = { customer_order_no: '', customer_name: '', order_date: '', project_name: '' }
  const emptyLine = { material_code: '', quantity: 1, param_raw: '' }
  const [step, setStep, clearStep] = usePersistedState('home.step', loggedIn ? 'master' : 'login', { draft: false })
  const [overview, setOverview] = useState(null)
  const [pending, setPending] = useState([])
  const [orderKind, setOrderKind, clearOrderKind] = usePersistedState('home.orderKind', 'standard', { draft: false })
  const [header, setHeader, clearHeader, headerRestored] = usePersistedState('home.header', emptyHeader, {
    isBlank: (value) => Object.values(value || {}).every(blankText),
  })
  const [line, setLine, clearLine, lineRestored] = usePersistedState('home.line', emptyLine, {
    isBlank: (value) => blankText(value?.material_code) && blankText(value?.param_raw) && Number(value?.quantity || 1) === 1,
  })
  const homeDraft = headerRestored || lineRestored
  const [materialInfo, setMaterialInfo] = useState(null)
  const [bomInfo, setBomInfo] = useState(null)
  const [file, setFile] = useState(null)
  const [order, setOrder] = useState(null)
  const [details, setDetails] = useState([])
  const [summary, setSummary] = useState([])
  const [includeSemi, setIncludeSemi] = useState(false)
  const [exportTemplates, setExportTemplates] = useState([])
  const [detailTemplateId, setDetailTemplateId] = useState('')
  const [summaryTemplateId, setSummaryTemplateId] = useState('')
  const [error, setError] = useState('')
  const [msg, setMsg] = useState('')

  async function login(e) {
    e.preventDefault()
    setLoginError('')
    try {
      const data = await api.login(username, password)
      setAuth(data.access_token, data)
      onAuthed?.()
      setStep('master')
    } catch (err) {
      setLoginError(err.message)
    }
  }

  async function loadOverview() {
    const [materials, boms, params, lines] = await Promise.all([
      api.materials.page({}, 1, 1),
      api.boms.page({}, 1, 1),
      api.params.list({ status: 'active' }),
      api.orders.lines({ status: 'draft_pending,pending_recalc' }, 1, 8),
    ])
    setOverview({
      materials: materials.total || 0,
      boms: boms.total || 0,
      params: params.length || 0,
      paramNames: params.map((p) => p.name || p.code).filter(Boolean),
    })
    setPending(lines.items || [])
  }

  useEffect(() => {
    if (!loggedIn) return
    loadOverview().catch((e) => setError(e.message))
    api.exportTemplates.list().then((rows) => {
      setExportTemplates(rows)
      setDetailTemplateId(defaultTemplateId(rows, 'details'))
      setSummaryTemplateId(defaultTemplateId(rows, 'summary'))
    }).catch((e) => setError(e.message))
  }, [loggedIn])

  async function lookupMaterial(code = line.material_code) {
    const text = String(code || '').trim()
    setMaterialInfo(null)
    setBomInfo(null)
    if (!text) return
    const rows = await api.materials.list(text, 20)
    const hit = rows.find((row) => row.code === text) || null
    setMaterialInfo(hit)
    if (!hit) return
    try {
      setBomInfo(await api.boms.byMaterial(hit.id))
    } catch {
      setBomInfo(null)
    }
  }

  function fillStandardSample() {
    setOrderKind('standard')
    setHeader({ customer_order_no: 'TC-STD-01', customer_name: '测试客户', order_date: '', project_name: '普通订单测试' })
    setLine({ material_code: 'HL34073B', quantity: 2, param_raw: '' })
    lookupMaterial('HL34073B').catch((e) => setError(e.message))
  }

  function fillParamSample() {
    setOrderKind('param')
    setHeader({ customer_order_no: 'TC-PAR-01', customer_name: '测试客户', order_date: '', project_name: '参数订单测试' })
    setLine({ material_code: line.material_code || '', quantity: 2, param_raw: '长度：10 | 宽度：2 | 密度：0.5 | 材质：不锈钢' })
  }

  async function createOrder(e) {
    e.preventDefault()
    setError(''); setMsg('')
    if (!String(line.material_code || '').trim()) {
      setError('本公司料号不能缺失')
      return
    }
    if (orderKind === 'param' && !String(line.param_raw || '').trim()) {
      setError('参数订单需要填写参数列')
      return
    }
    try {
      const created = await api.orders.create({
        customer_order_no: header.customer_order_no,
        customer_name: header.customer_name,
        order_date: header.order_date,
        project_name: header.project_name,
        header_fields: {
          订单号: header.customer_order_no,
          客户名称: header.customer_name,
          日期: header.order_date,
          项目名称: header.project_name,
        },
        lines: [{
          line_no: 10,
          material_code: line.material_code.trim(),
          quantity: Number(line.quantity || 0),
          param_raw: line.param_raw || '',
          extra_fields: {
            HL物料号: line.material_code.trim(),
            数量: String(line.quantity || ''),
            参数: line.param_raw || '',
          },
        }],
      })
      setOrder(created)
      setDetails([])
      setSummary([])
      setMsg('订单已进入待确认')
      clearHeader(emptyHeader)
      clearLine(emptyLine)
      clearOrderKind('standard')
      setStep('confirm')
      await loadOverview()
    } catch (err) { setError(err.message) }
  }

  async function importOrder(e) {
    e.preventDefault()
    if (!file) return
    setError(''); setMsg('')
    try {
      const created = await api.orders.importFile(file, 'standard')
      setOrder(created)
      setDetails([])
      setSummary([])
      setMsg('导入完成，订单已进入待确认')
      setStep('confirm')
      await loadOverview()
    } catch (err) { setError(err.message) }
  }

  async function openPending(orderId) {
    setError(''); setMsg('')
    const current = await api.orders.get(orderId)
    setOrder(current)
    if (String(current.status || '').startsWith('calc_')) {
      setDetails(await api.orders.details(orderId))
      setSummary(await api.orders.summary(orderId, includeSemi))
      setStep('result')
    } else {
      setDetails([])
      setSummary([])
      setStep('confirm')
    }
  }

  async function confirmOrder() {
    if (!order) return
    setError(''); setMsg('')
    try {
      const calculated = await api.orders.confirm(order.id)
      setOrder(calculated)
      setDetails(await api.orders.details(order.id))
      setSummary(await api.orders.summary(order.id, includeSemi))
      setMsg('计算完成')
      setStep('result')
      await loadOverview()
    } catch (err) { setError(err.message) }
  }

  useEffect(() => {
    if (!order?.id || !String(order.status || '').startsWith('calc_')) return
    api.orders.summary(order.id, includeSemi).then(setSummary).catch((e) => setError(e.message))
  }, [includeSemi, order?.id, order?.status])

  const currentIndex = FLOW_STEPS.findIndex(([key]) => key === step)

  const flow = (
    <div className={loggedIn ? '' : 'home-guest'}>
      {loggedIn && (
        <DraftNotice
          show={homeDraft}
          onDiscard={() => {
            clearStep(loggedIn ? 'master' : 'login')
            clearHeader(emptyHeader)
            clearLine(emptyLine)
            clearOrderKind('standard')
          }}
        />
      )}
      <div className="card">
        <h2>一站式操作流程</h2>
        <p className="muted">登录后可在本页完成核对主数据、录入普通订单或参数订单、确认计算，并直接查看物料需求。</p>
        <ol className="flow-steps">
          {FLOW_STEPS.map(([key, label], index) => (
            <li key={key} className={index < currentIndex ? 'done' : index === currentIndex ? 'active' : ''}>
              <button type="button" className="flow-step" disabled={!loggedIn && key !== 'login'} onClick={() => loggedIn && setStep(key)}>
                <span>{index + 1}</span>{label}
              </button>
            </li>
          ))}
        </ol>
      </div>

      {!loggedIn && (
        <form className="card login-card home-login" onSubmit={login}>
          <h3>登录后开始操作</h3>
          <p className="muted">本地账号：admin/admin123 · clerk/clerk123 · viewer/viewer123</p>
          <div className="row">
            <label>用户名<input value={username} onChange={(e) => setUsername(e.target.value)} /></label>
            <label>密码<input type="password" value={password} onChange={(e) => setPassword(e.target.value)} /></label>
          </div>
          {loginError && <p className="error">{loginError}</p>}
          <p><button type="submit">登录并进入流程</button></p>
        </form>
      )}

      {loggedIn && error && <p className="error">{error}</p>}
      {loggedIn && msg && <p className="ok">{msg}</p>}

      {loggedIn && step === 'master' && (
        <div className="card">
          <h3>2. 核对主数据</h3>
          <p>当前账号：{profile.display_name || profile.username}（{ROLE_LABEL[profile.role] || profile.role}）</p>
          <div className="stat-row">
            <div className="stat"><strong>{overview?.materials ?? '-'}</strong><span>物料</span></div>
            <div className="stat"><strong>{overview?.boms ?? '-'}</strong><span>BOM</span></div>
            <div className="stat"><strong>{overview?.params ?? '-'}</strong><span>参数</span></div>
          </div>
          <p className="muted">普通订单按标准 BOM 固定用量展开。参数订单需要对应物料的 BOM 已设为参数化，并填写参数列，例如 长度：10 | 宽度：2 | 材质：不锈钢。</p>
          {overview?.paramNames?.length > 0 && <p className="muted">可用参数：{overview.paramNames.join('、')}</p>}
          <div className="row">
            {isMaster && <Link className="btn secondary" to="/materials">维护物料</Link>}
            {isMaster && <Link className="btn secondary" to="/boms">维护 BOM</Link>}
            {isMaster && <Link className="btn secondary" to="/params">维护参数</Link>}
            <button type="button" onClick={() => setStep('order')}>主数据已就绪，下一步</button>
          </div>
          {pending.length > 0 && (
            <div className="table-scroll compact">
              <table>
                <thead><tr><th>待处理订单</th><th>订单号</th><th>状态</th><th></th></tr></thead>
                <tbody>
                  {pending.map((item) => (
                    <tr key={item.id}>
                      <td>{item.order_no}</td>
                      <td>{item.customer_order_no}</td>
                      <td>{ORDER_STATUS_LABEL[item.status] || item.status}</td>
                      <td><button type="button" className="secondary" onClick={() => openPending(item.order_id).catch((e) => setError(e.message))}>继续处理</button></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {loggedIn && step === 'order' && (
        <div className="card">
          <h3>3. 录入订单</h3>
          {!canEdit && <p className="muted">当前为只读账号，可查看流程和结果，不能创建或确认订单。</p>}
          {canEdit && (
            <>
              <div className="row">
                <button type="button" className={orderKind === 'standard' ? '' : 'secondary'} onClick={() => setOrderKind('standard')}>普通订单</button>
                <button type="button" className={orderKind === 'param' ? '' : 'secondary'} onClick={() => setOrderKind('param')}>参数订单</button>
                <button type="button" className={orderKind === 'import' ? '' : 'secondary'} onClick={() => setOrderKind('import')}>Excel 导入</button>
                <button type="button" className="secondary" onClick={fillStandardSample}>填入普通订单示例</button>
                <button type="button" className="secondary" onClick={fillParamSample}>填入参数示例</button>
              </div>
              {orderKind !== 'import' && (
                <form onSubmit={createOrder}>
                  <div className="row">
                    <label>订单号<input value={header.customer_order_no} onChange={(e) => setHeader({ ...header, customer_order_no: e.target.value })} /></label>
                    <label>客户名称<input value={header.customer_name} onChange={(e) => setHeader({ ...header, customer_name: e.target.value })} /></label>
                    <label>日期<input value={header.order_date} onChange={(e) => setHeader({ ...header, order_date: e.target.value })} /></label>
                    <label>项目名称<input value={header.project_name} onChange={(e) => setHeader({ ...header, project_name: e.target.value })} /></label>
                  </div>
                  <div className="row">
                    <label>HL物料号 *<input value={line.material_code} onChange={(e) => setLine({ ...line, material_code: e.target.value })} onBlur={() => lookupMaterial().catch((err) => setError(err.message))} /></label>
                    <label>数量<input value={line.quantity} onChange={(e) => setLine({ ...line, quantity: e.target.value })} /></label>
                    <label>参数{orderKind === 'param' ? ' *' : ''}<input style={{ minWidth: 280 }} value={line.param_raw} onChange={(e) => setLine({ ...line, param_raw: e.target.value })} placeholder="长度：10 | 宽度：2 | 材质：不锈钢" /></label>
                    <button type="button" className="secondary" onClick={() => lookupMaterial().catch((err) => setError(err.message))}>核对料号</button>
                  </div>
                  {materialInfo && <p>已匹配：{materialInfo.code} {materialInfo.name} {materialInfo.spec || ''}</p>}
                  {line.material_code && !materialInfo && <p className="muted">尚未匹配到该本公司料号，确认前请先核对。</p>}
                  {bomInfo && <p className="muted">BOM：{bomInfo.version} · {bomInfo.is_parametric ? '参数化' : '标准'} · {bomInfo.status_label || bomInfo.status}</p>}
                  {materialInfo && !bomInfo && <p className="error">该物料没有可用的下级 BOM，确认计算可能失败。</p>}
                  {orderKind === 'param' && bomInfo && !bomInfo.is_parametric && <p className="error">当前 BOM 仍是标准 BOM。参数订单需要先把该 BOM 改为参数化。</p>}
                  {orderKind === 'standard' && bomInfo?.is_parametric && <p className="muted">该物料是参数化 BOM，建议改用参数订单并填写参数列。</p>}
                  <p><button type="submit">创建待确认订单</button></p>
                </form>
              )}
              {orderKind === 'import' && (
                <form className="row" onSubmit={importOrder}>
                  <label>订单文件<input type="file" accept=".xlsx,.xls" onChange={(e) => setFile(e.target.files?.[0] || null)} /></label>
                  <button type="submit">上传并进入待确认</button>
                </form>
              )}
            </>
          )}
        </div>
      )}

      {loggedIn && step === 'confirm' && (
        <div className="card">
          <h3>4. 确认计算</h3>
          {!order && <p className="muted">请先录入或选择一张待确认订单。</p>}
          {order && (
            <>
              <p>系统单号 {order.order_no} · 订单号 {order.customer_order_no || '-'} · 客户 {order.customer_name || '-'} · 状态 {ORDER_STATUS_LABEL[order.status] || order.status}</p>
              <div className="table-scroll compact">
                <table>
                  <thead><tr><th>行</th><th>HL物料号</th><th>数量</th><th>参数</th><th>状态</th><th>说明</th></tr></thead>
                  <tbody>
                    {order.lines.map((item) => (
                      <tr key={item.id}>
                        <td>{item.line_no}</td>
                        <td>{item.material_code}</td>
                        <td>{item.quantity}</td>
                        <td>{item.param_raw || '-'}</td>
                        <td>{LINE_STATUS_LABEL[item.status] || item.status}</td>
                        <td>{item.failure_reason || ''}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="row">
                {canEdit && <button type="button" onClick={confirmOrder}>确认并计算</button>}
                <Link className="btn secondary" to={`/orders/${order.id}`}>打开订单详情</Link>
                <button type="button" className="secondary" onClick={() => setStep('order')}>再录一张</button>
              </div>
            </>
          )}
        </div>
      )}

      {loggedIn && step === 'result' && (
        <div className="card">
          <h3>5. 查看需求</h3>
          {!order && <p className="muted">还没有计算结果。请先完成确认计算。</p>}
          {order && (
            <>
              <p>系统单号 {order.order_no} · 状态 {ORDER_STATUS_LABEL[order.status] || order.status}</p>
              <div className="row">
                <label>明细模板
                  <select value={detailTemplateId} onChange={(e) => setDetailTemplateId(e.target.value)}>
                    <option value="">系统默认列</option>
                    {exportTemplates.filter((item) => item.dataset === 'details').map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
                  </select>
                </label>
                <label>汇总模板
                  <select value={summaryTemplateId} onChange={(e) => setSummaryTemplateId(e.target.value)}>
                    <option value="">系统默认列</option>
                    {exportTemplates.filter((item) => item.dataset === 'summary').map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
                  </select>
                </label>
                <button type="button" className="secondary" onClick={() => downloadOrderFile(order.id, 'details', `${order.order_no}-details.xlsx`, detailTemplateId).catch((e) => setError(e.message))}>导出明细</button>
                <button type="button" className="secondary" onClick={() => downloadOrderFile(order.id, 'summary', `${order.order_no}-summary.xlsx`, summaryTemplateId, includeSemi).catch((e) => setError(e.message))}>导出汇总</button>
                <Link className="btn secondary" to="/export-templates">维护导出模板</Link>
                <label>汇总含半成品
                  <select value={String(includeSemi)} onChange={(e) => setIncludeSemi(e.target.value === 'true')}>
                    <option value="false">否</option>
                    <option value="true">是</option>
                  </select>
                </label>
                <button type="button" onClick={() => { setOrder(null); setDetails([]); setSummary([]); setStep('order') }}>继续下一单</button>
              </div>
              <h4>需求明细</h4>
              <div className="table-scroll">
                <table>
                  <thead><tr><th>层级</th><th>路径</th><th>物料</th><th>数量</th><th>跳过</th></tr></thead>
                  <tbody>
                    {details.map((item, index) => (
                      <tr key={index}>
                        <td>{item.level}</td>
                        <td>{item.path}</td>
                        <td>{item.material_code} {item.material_name}</td>
                        <td>{item.quantity}</td>
                        <td>{item.skipped ? 'Y' : ''}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <h4>需求汇总</h4>
              <table>
                <thead><tr><th>物料</th><th>名称</th><th>类型</th><th>单位</th><th>合计</th></tr></thead>
                <tbody>
                  {summary.map((item) => (
                    <tr key={item.material_code}>
                      <td>{item.material_code}</td>
                      <td>{item.material_name}</td>
                      <td>{MATERIAL_TYPE_LABEL[item.material_type] || item.material_type}</td>
                      <td>{item.unit}</td>
                      <td>{item.quantity}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </>
          )}
        </div>
      )}
    </div>
  )

  if (!loggedIn) return <div className="login-wrap home-wrap">{flow}</div>
  return flow
}

function fieldText(value) {
  if (value === null || value === undefined) return ''
  return String(value)
}

function Pager({ page, pageSize, total, onPage }) {
  const pages = Math.max(1, Math.ceil((total || 0) / pageSize))
  return (
    <div className="pager">
      <button type="button" className="secondary" disabled={page <= 1} onClick={() => onPage(page - 1)}>上一页</button>
      <span className="muted">第 {page} / {pages} 页，共 {total || 0} 条</span>
      <button type="button" className="secondary" disabled={page >= pages} onClick={() => onPage(page + 1)}>下一页</button>
    </div>
  )
}

function MaterialsPage() {
  const profile = getProfile()
  const canEdit = profile.role === 'master_data'
  const [rows, setRows] = useState([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const pageSize = 15
  const [error, setError] = useState('')
  const [msg, setMsg] = useState('')
  const emptyFilters = { q: '', code: '', name: '', spec: '', unit: '', material_type: '', status: '', material_attr: '', warehouse: '', source: '', include_in_summary: '' }
  const [filters, setFilters] = useState(emptyFilters)
  const [selected, setSelected] = useState([])
  const [batch, setBatch] = useState({ status: '', material_type: '', include_in_summary: '' })
  const [importFile, setImportFile] = useState(null)
  const [moreFilters, setMoreFilters] = useState(false)
  const [showSourceCols, setShowSourceCols] = useState(false)
  const empty = { code: '', name: '', unit: 'PCS', material_type: 'raw', include_in_summary: false, remark: '', spec: '', status: 'active', is_purchasable: true, source_fields: {} }
  const [editingId, setEditingId, clearEditingId, editingRestored] = usePersistedState('materials.editingId', null)
  const [editorOpen, setEditorOpen, clearEditorOpen, editorRestored] = usePersistedState('materials.editorOpen', false)
  const [form, setForm, clearForm, formRestored] = usePersistedState('materials.form', empty)
  const materialDraft = editingRestored || editorRestored || formRestored
  async function load(nextPage = page, nextFilters = filters) {
    const data = await api.materials.page(nextFilters, nextPage, pageSize)
    setRows(data.items || [])
    setTotal(data.total || 0)
    setPage(data.page || nextPage)
  }
  useEffect(() => { load(1, emptyFilters).catch((e) => setError(e.message)) }, [])
  function toggleOne(id) {
    setSelected((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]))
  }
  function togglePage() {
    const ids = rows.map((r) => r.id)
    const allOn = ids.length > 0 && ids.every((id) => selected.includes(id))
    setSelected((prev) => (allOn ? prev.filter((id) => !ids.includes(id)) : [...new Set([...prev, ...ids])]))
  }
  async function applyBatch(applyFiltered) {
    setError(''); setMsg('')
    const payload = {
      ids: selected,
      apply_filtered: applyFiltered,
      filters,
      status: batch.status || null,
      material_type: batch.material_type || null,
      include_in_summary: batch.include_in_summary === '' ? null : batch.include_in_summary === 'true',
    }
    if (!payload.status && !payload.material_type && payload.include_in_summary === null) {
      setError('请选择要批量修改的状态、类型或汇总方式')
      return
    }
    if (applyFiltered && !window.confirm(`确认按当前筛选条件批量修改 ${total} 条物料？`)) return
    if (!applyFiltered && !selected.length) {
      setError('请先勾选物料')
      return
    }
    try {
      const res = await api.materials.batchUpdate(payload)
      setMsg(`已批量更新 ${res.updated} 条物料`)
      setSelected([])
      await load(1)
    } catch (err) { setError(err.message) }
  }
  function setSource(key, value) {
    const source = { ...(form.source_fields || {}), [key]: value }
    const next = { ...form, source_fields: source }
    if (key === '代码') next.code = value
    if (key === '名称') next.name = value
    if (key === '规格型号') next.spec = value
    if (key === '基本计量单位') next.unit = value
    if (key === '备注') next.remark = value
    setForm(next)
  }
  async function save(e) {
    e.preventDefault()
    setError(''); setMsg('')
    try {
      const source = { ...(form.source_fields || {}) }
      source['代码'] = form.code
      source['名称'] = form.name
      source['规格型号'] = form.spec
      source['基本计量单位'] = form.unit
      source['备注'] = form.remark
      const payload = { ...form, source_fields: source }
      if (editingId) await api.materials.update(editingId, payload)
      else await api.materials.create(payload)
      clearForm(empty); clearEditingId(null); clearEditorOpen(false)
      setMsg(editingId ? '已更新物料' : '已新增物料')
      await load(page)
    } catch (err) { setError(err.message) }
  }
  function editRow(r) {
    setEditorOpen(true)
    setEditingId(r.id)
    setForm({
      code: r.code, name: r.name, unit: r.unit, material_type: r.material_type,
      include_in_summary: r.include_in_summary, remark: r.remark || '', spec: r.spec || '',
      status: r.status || 'active', is_purchasable: r.is_purchasable !== false,
      source_fields: { ...(r.display_fields || r.source_fields || {}) },
    })
  }
  async function removeRow(id) {
    if (!window.confirm('确认删除该物料？')) return
    try {
      await api.materials.remove(id)
      await load(page)
    } catch (err) { setError(err.message) }
  }
  async function doImport(e) {
    e.preventDefault()
    if (!importFile) return
    setError(''); setMsg('导入中，大文件可能需要几分钟…')
    try {
      const res = await api.master.importXlsx(importFile, true)
      setMsg(`导入完成：${JSON.stringify(res.stats)}`)
      await load(1)
    } catch (err) { setError(err.message); setMsg('') }
  }
  const primaryHeaders = ['代码', '名称', '规格型号', '基本计量单位', '备注']
  const extraHeaders = MATERIAL_HEADERS.filter((key) => !primaryHeaders.includes(key))
  const listHeaders = showSourceCols
    ? MATERIAL_HEADERS
    : (editorOpen && canEdit ? ['代码', '名称', '规格型号'] : ['代码', '名称', '规格型号', '基本计量单位'])

  return (
    <div className={`workbench ${editorOpen && canEdit ? 'editing' : ''}`}>
      <div className="work-main">
        <div className="page-head">
          <div>
            <h2>物料主数据</h2>
            <p className="muted">列表只显示日常维护列。新增或编辑在右侧完成，切换模块不会丢掉未保存内容。</p>
          </div>
          {canEdit && (
            <div className="page-actions">
              <button type="button" onClick={() => { clearForm(empty); clearEditingId(null); setEditorOpen(true) }}>新增物料</button>
            </div>
          )}
        </div>
        <DraftNotice
          show={materialDraft}
          onDiscard={() => { clearForm(empty); clearEditingId(null); clearEditorOpen(false) }}
        />
        <div className="card">
          <form className="row" onSubmit={(e) => { e.preventDefault(); setSelected([]); load(1, filters).catch((err) => setError(err.message)) }}>
            <label>综合搜索<input value={filters.q} onChange={(e) => setFilters({ ...filters, q: e.target.value })} placeholder="物料号/名称/规格" /></label>
            <label>代码<input value={filters.code} onChange={(e) => setFilters({ ...filters, code: e.target.value })} /></label>
            <label>名称<input value={filters.name} onChange={(e) => setFilters({ ...filters, name: e.target.value })} /></label>
            <label>状态
              <select value={filters.status} onChange={(e) => setFilters({ ...filters, status: e.target.value })}>
                <option value="">全部</option>
                <option value="active">启用</option>
                <option value="inactive">停用</option>
              </select>
            </label>
            <div className="toolbar-actions">
              <button type="submit" className="secondary">查询</button>
              <button type="button" className="secondary" onClick={() => { setFilters(emptyFilters); setSelected([]); load(1, emptyFilters).catch((err) => setError(err.message)) }}>重置</button>
              <button type="button" className="secondary" onClick={() => setMoreFilters((v) => !v)}>{moreFilters ? '收起条件' : '更多条件'}</button>
            </div>
          </form>
          {moreFilters && (
            <form className="row more-filters" onSubmit={(e) => { e.preventDefault(); setSelected([]); load(1, filters).catch((err) => setError(err.message)) }}>
              <label>规格型号<input value={filters.spec} onChange={(e) => setFilters({ ...filters, spec: e.target.value })} /></label>
              <label>基本计量单位<input value={filters.unit} onChange={(e) => setFilters({ ...filters, unit: e.target.value })} /></label>
              <label>物料属性
                <select value={filters.material_attr} onChange={(e) => setFilters({ ...filters, material_attr: e.target.value })}>
                  <option value="">全部</option>
                  <option value="外购">外购</option>
                  <option value="自制">自制</option>
                  <option value="组装件">组装件</option>
                </select>
              </label>
              <label>计算类型
                <select value={filters.material_type} onChange={(e) => setFilters({ ...filters, material_type: e.target.value })}>
                  <option value="">全部</option>
                  <option value="finished">成品</option>
                  <option value="semi">半成品</option>
                  <option value="raw">原材料</option>
                  <option value="phantom">虚拟件</option>
                </select>
              </label>
              <label>默认仓库<input value={filters.warehouse} onChange={(e) => setFilters({ ...filters, warehouse: e.target.value })} /></label>
              <label>来源<input value={filters.source} onChange={(e) => setFilters({ ...filters, source: e.target.value })} /></label>
              <label>参与汇总
                <select value={filters.include_in_summary} onChange={(e) => setFilters({ ...filters, include_in_summary: e.target.value })}>
                  <option value="">全部</option>
                  <option value="true">是</option>
                  <option value="false">否</option>
                </select>
              </label>
              <button type="submit" className="secondary">按更多条件查询</button>
            </form>
          )}
          {canEdit && (
            <div className="row batch-bar">
              <span className="batch-count">已选 {selected.length} 条</span>
              <label>批量状态
                <select value={batch.status} onChange={(e) => setBatch({ ...batch, status: e.target.value })}>
                  <option value="">不改</option>
                  <option value="active">启用</option>
                  <option value="inactive">停用</option>
                </select>
              </label>
              <label>批量类型
                <select value={batch.material_type} onChange={(e) => setBatch({ ...batch, material_type: e.target.value })}>
                  <option value="">不改</option>
                  <option value="finished">成品</option>
                  <option value="semi">半成品</option>
                  <option value="raw">原材料</option>
                  <option value="phantom">虚拟件</option>
                </select>
              </label>
              <label>批量汇总
                <select value={batch.include_in_summary} onChange={(e) => setBatch({ ...batch, include_in_summary: e.target.value })}>
                  <option value="">不改</option>
                  <option value="true">是</option>
                  <option value="false">否</option>
                </select>
              </label>
              <button type="button" className="edit" disabled={!selected.length} onClick={() => applyBatch(false)}>修改所选</button>
              <button type="button" className="secondary" onClick={() => applyBatch(true)}>按筛选结果修改</button>
              <button type="button" className="secondary" disabled={!selected.length} onClick={() => setSelected([])}>清空选择</button>
            </div>
          )}
          {canEdit && (
            <details className="import-box">
              <summary>Excel 整库导入</summary>
              <p className="muted">会覆盖现有物料/BOM/订单数据。导入后可在 BOM 页把需要的版本改成参数化并维护公式。</p>
              <form className="row" onSubmit={doImport}>
                <label>xlsx 文件<input type="file" accept=".xlsx,.xlsm" onChange={(e) => setImportFile(e.target.files?.[0] || null)} /></label>
                <button type="submit">导入主数据</button>
              </form>
            </details>
          )}
          {msg && <p className="ok">{msg}</p>}
          {error && <p className="error">{error}</p>}
        </div>
        <div className="card">
          <div className="table-tools">
            <span className="muted">本页 {rows.length} 条</span>
            <button type="button" className="secondary" onClick={() => setShowSourceCols((v) => !v)}>{showSourceCols ? '只看维护列' : '显示金蝶源表列'}</button>
          </div>
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  {canEdit && <th className="col-pin"><input type="checkbox" checked={rows.length > 0 && rows.every((r) => selected.includes(r.id))} onChange={togglePage} /></th>}
                  {listHeaders.map((key, index) => <th key={key} className={index === 0 ? (canEdit ? 'col-pin-2' : 'col-pin') : ''}>{key}</th>)}
                  {!(editorOpen && canEdit && !showSourceCols) && <th>计算类型</th>}
                  {!(editorOpen && canEdit && !showSourceCols) && <th>状态</th>}
                  {!(editorOpen && canEdit && !showSourceCols) && <th>汇总</th>}
                  <th className="col-actions">操作</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.id} className={editingId === r.id ? 'row-active' : ''}>
                    {canEdit && <td className="col-pin"><input type="checkbox" checked={selected.includes(r.id)} onChange={() => toggleOne(r.id)} /></td>}
                    {listHeaders.map((key, index) => (
                      <td key={key} className={`${index === 0 ? (canEdit ? 'col-pin-2' : 'col-pin') : ''} ${key === '名称' || key === '规格型号' ? 'cell-clip' : ''}`}>
                        {fieldText((r.display_fields || {})[key] ?? (key === '代码' ? r.code : key === '名称' ? r.name : key === '规格型号' ? r.spec : key === '基本计量单位' ? r.unit : ''))}
                      </td>
                    ))}
                    {!(editorOpen && canEdit && !showSourceCols) && <td>{MATERIAL_TYPE_LABEL[r.material_type] || r.material_type}</td>}
                    {!(editorOpen && canEdit && !showSourceCols) && <td>{r.status === 'inactive' ? '停用' : '启用'}</td>}
                    {!(editorOpen && canEdit && !showSourceCols) && <td>{r.include_in_summary ? '是' : '否'}</td>}
                    <td className="nowrap col-actions">
                      {canEdit && (
                        <>
                          <button type="button" className="edit" onClick={() => editRow(r)}>编辑</button>{' '}
                          <button type="button" className="danger" onClick={() => removeRow(r.id)}>删除</button>
                        </>
                      )}
                    </td>
                  </tr>
                ))}
                {rows.length === 0 && <tr><td colSpan={canEdit ? 8 : 7} className="muted">没有符合条件的物料</td></tr>}
              </tbody>
            </table>
          </div>
          <Pager page={page} pageSize={pageSize} total={total} onPage={(next) => load(next, filters).catch((e) => setError(e.message))} />
        </div>
      </div>
      {canEdit && editorOpen && (
        <aside className="editor-panel card">
          <h3>{editingId ? `编辑物料 #${editingId}` : '新增物料'}</h3>
          <form onSubmit={save}>
            <div className="row">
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
            </div>
            <div className="row source-grid">
              {primaryHeaders.map((key) => (
                <label key={key}>{key}
                  <input
                    value={fieldText(form.source_fields?.[key] ?? (key === '代码' ? form.code : key === '名称' ? form.name : key === '规格型号' ? form.spec : key === '基本计量单位' ? form.unit : key === '备注' ? form.remark : ''))}
                    disabled={key === '代码' && !!editingId}
                    onChange={(e) => setSource(key, e.target.value)}
                    required={key === '代码' || key === '名称'}
                  />
                </label>
              ))}
            </div>
            <details className="more-fields">
              <summary>更多源表字段</summary>
              <div className="row source-grid">
                {extraHeaders.map((key) => (
                  <label key={key}>{key}
                    <input
                      value={fieldText(form.source_fields?.[key] ?? '')}
                      onChange={(e) => setSource(key, e.target.value)}
                    />
                  </label>
                ))}
              </div>
            </details>
            <p className="row sticky-actions">
              <button type="submit" className="edit">{editingId ? '保存修改' : '新增'}</button>
              <button type="button" className="secondary" onClick={() => { clearForm(empty); clearEditingId(null); clearEditorOpen(false) }}>关闭</button>
            </p>
          </form>
        </aside>
      )}
    </div>
  )
}

const PARAM_TYPE_LABEL = { number: '数值', text: '文本', boolean: '布尔', enum: '枚举' }
const PARAM_STATUS_LABEL = { active: '启用', inactive: '停用' }
const emptyParamForm = {
  code: '', name: '', data_type: 'number', unit: '', required: false, enum_values: '', status: 'active', remark: '',
}
const emptyParamFilters = { q: '', code: '', name: '', data_type: '', status: '', required: '' }

function ParamsPage() {
  const profile = getProfile()
  const canEdit = profile.role === 'master_data'
  const [rows, setRows] = useState([])
  const [filters, setFilters] = useState(emptyParamFilters)
  const [form, setForm, clearForm, formRestored] = usePersistedState('params.form', emptyParamForm)
  const [editingId, setEditingId, clearEditingId, editingRestored] = usePersistedState('params.editingId', null)
  const [editorOpen, setEditorOpen, clearEditorOpen, editorRestored] = usePersistedState('params.editorOpen', false)
  const [viewing, setViewing] = useState(null)
  const [moreFilters, setMoreFilters] = useState(false)
  const paramDraft = formRestored || editingRestored || editorRestored
  const [error, setError] = useState('')
  const [msg, setMsg] = useState('')

  async function load(nextFilters = filters) {
    setRows(await api.params.list(nextFilters))
  }
  useEffect(() => { load(emptyParamFilters).catch((e) => setError(e.message)) }, [])

  function fillForm(row) {
    setForm({
      code: row.code || '',
      name: row.name || '',
      data_type: row.data_type || 'number',
      unit: row.unit || '',
      required: !!row.required,
      enum_values: row.enum_values || '',
      status: row.status || 'active',
      remark: row.remark || '',
    })
  }

  async function viewRow(row) {
    setError('')
    try {
      setViewing(await api.params.get(row.id))
    } catch (err) { setError(err.message) }
  }

  function editRow(row) {
    setEditorOpen(true)
    setEditingId(row.id)
    setViewing(row)
    fillForm(row)
    setMsg('')
    setError('')
  }

  async function save(e) {
    e.preventDefault()
    setError('')
    setMsg('')
    try {
      const payload = { ...form, required: !!form.required }
      if (editingId) {
        const saved = await api.params.update(editingId, payload)
        setMsg(`已保存参数 ${saved.code}`)
        setViewing(saved)
      } else {
        const saved = await api.params.create(payload)
        setMsg(`已新增参数 ${saved.code}`)
        setViewing(saved)
      }
      clearEditingId(null)
      clearForm(emptyParamForm)
      clearEditorOpen(false)
      await load()
    } catch (err) { setError(err.message) }
  }

  async function removeRow(row) {
    if (!window.confirm(`确认删除参数 ${row.code}？`)) return
    setError('')
    setMsg('')
    try {
      await api.params.remove(row.id)
      if (editingId === row.id) {
        clearEditingId(null)
        clearForm(emptyParamForm)
        clearEditorOpen(false)
      }
      if (viewing?.id === row.id) setViewing(null)
      setMsg(`已删除参数 ${row.code}`)
      await load()
    } catch (err) { setError(err.message) }
  }

  return (
    <div className={`workbench ${editorOpen && canEdit ? 'editing' : ''}`}>
      <div className="work-main">
        <div className="page-head">
          <div>
            <h2>全局参数字典</h2>
            <p className="muted">修改编码时，会同步更新已引用该参数的 BOM 公式和订单参数名。</p>
          </div>
          {canEdit && <button type="button" onClick={() => { clearForm(emptyParamForm); clearEditingId(null); setEditorOpen(true); setViewing(null) }}>新增参数</button>}
        </div>
        <DraftNotice show={paramDraft} onDiscard={() => { clearForm(emptyParamForm); clearEditingId(null); clearEditorOpen(false) }} />
        <div className="card">
          <form className="row" onSubmit={(e) => { e.preventDefault(); load(filters).catch((err) => setError(err.message)) }}>
            <label>关键字<input value={filters.q} onChange={(e) => setFilters({ ...filters, q: e.target.value })} placeholder="编码 / 名称 / 备注" /></label>
            <label>类型
              <select value={filters.data_type} onChange={(e) => setFilters({ ...filters, data_type: e.target.value })}>
                <option value="">全部</option>
                <option value="number">数值</option>
                <option value="text">文本</option>
                <option value="boolean">布尔</option>
                <option value="enum">枚举</option>
              </select>
            </label>
            <label>状态
              <select value={filters.status} onChange={(e) => setFilters({ ...filters, status: e.target.value })}>
                <option value="">全部</option>
                <option value="active">启用</option>
                <option value="inactive">停用</option>
              </select>
            </label>
            <div className="toolbar-actions">
              <button type="submit" className="secondary">查询</button>
              <button type="button" className="secondary" onClick={() => { setFilters(emptyParamFilters); load(emptyParamFilters).catch((err) => setError(err.message)) }}>重置</button>
              <button type="button" className="secondary" onClick={() => setMoreFilters((v) => !v)}>{moreFilters ? '收起条件' : '更多条件'}</button>
            </div>
          </form>
          {moreFilters && (
            <form className="row more-filters" onSubmit={(e) => { e.preventDefault(); load(filters).catch((err) => setError(err.message)) }}>
              <label>编码<input value={filters.code} onChange={(e) => setFilters({ ...filters, code: e.target.value })} /></label>
              <label>名称<input value={filters.name} onChange={(e) => setFilters({ ...filters, name: e.target.value })} /></label>
              <label>必填
                <select value={filters.required} onChange={(e) => setFilters({ ...filters, required: e.target.value })}>
                  <option value="">全部</option>
                  <option value="true">是</option>
                  <option value="false">否</option>
                </select>
              </label>
              <button type="submit" className="secondary">按更多条件查询</button>
            </form>
          )}
          {!canEdit && <p className="muted">当前账号可查询和查看参数，不能新增、修改或删除。</p>}
          {msg && <p className="ok">{msg}</p>}
          {error && <p className="error">{error}</p>}
        </div>
        {viewing && !editorOpen && (
          <div className="card">
            <h3>参数详情</h3>
            <div className="row">
              <span>编码：{viewing.code}</span>
              <span>名称：{viewing.name}</span>
              <span>类型：{PARAM_TYPE_LABEL[viewing.data_type] || viewing.data_type}</span>
              <span>单位：{viewing.unit || '-'}</span>
              <span>必填：{viewing.required ? '是' : '否'}</span>
              <span>状态：{PARAM_STATUS_LABEL[viewing.status] || viewing.status}</span>
              <span>枚举值：{viewing.enum_values || '-'}</span>
              <span>备注：{viewing.remark || '-'}</span>
            </div>
          </div>
        )}
        <div className="card">
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th className="col-pin">编码</th><th>名称</th><th>类型</th><th>单位</th><th>必填</th><th>状态</th><th>枚举值</th><th>备注</th><th className="col-actions">操作</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.id} className={editingId === r.id ? 'row-active' : ''}>
                    <td className="col-pin">{r.code}</td>
                    <td>{r.name}</td>
                    <td>{PARAM_TYPE_LABEL[r.data_type] || r.data_type}</td>
                    <td>{r.unit}</td>
                    <td>{r.required ? '是' : '否'}</td>
                    <td>{PARAM_STATUS_LABEL[r.status] || r.status}</td>
                    <td>{r.enum_values}</td>
                    <td className="cell-clip">{r.remark}</td>
                    <td className="nowrap col-actions">
                      <button type="button" className="secondary" onClick={() => viewRow(r)}>查看</button>{' '}
                      {canEdit && <button type="button" className="edit" onClick={() => editRow(r)}>编辑</button>}{' '}
                      {canEdit && <button type="button" className="danger" onClick={() => removeRow(r)}>删除</button>}
                    </td>
                  </tr>
                ))}
                {rows.length === 0 && <tr><td colSpan={9} className="muted">没有符合条件的参数</td></tr>}
              </tbody>
            </table>
          </div>
        </div>
      </div>
      {canEdit && editorOpen && (
        <aside className="editor-panel card">
          <h3>{editingId ? `编辑参数 #${editingId}` : '新增参数'}</h3>
          <form onSubmit={save}>
            <div className="row">
              <label>编码<input value={form.code} onChange={(e) => setForm({ ...form, code: e.target.value })} required /></label>
              <label>名称<input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required /></label>
              <label>类型
                <select value={form.data_type} onChange={(e) => setForm({ ...form, data_type: e.target.value })}>
                  <option value="number">数值</option>
                  <option value="text">文本</option>
                  <option value="boolean">布尔</option>
                  <option value="enum">枚举</option>
                </select>
              </label>
              <label>单位<input value={form.unit} onChange={(e) => setForm({ ...form, unit: e.target.value })} /></label>
              <label>必填
                <select value={String(form.required)} onChange={(e) => setForm({ ...form, required: e.target.value === 'true' })}>
                  <option value="false">否</option>
                  <option value="true">是</option>
                </select>
              </label>
              <label>状态
                <select value={form.status} onChange={(e) => setForm({ ...form, status: e.target.value })}>
                  <option value="active">启用</option>
                  <option value="inactive">停用</option>
                </select>
              </label>
              <label>枚举值<input value={form.enum_values} onChange={(e) => setForm({ ...form, enum_values: e.target.value })} placeholder="多个值用逗号分隔" /></label>
              <label>备注<input value={form.remark} onChange={(e) => setForm({ ...form, remark: e.target.value })} /></label>
            </div>
            <p className="row sticky-actions">
              <button type="submit" className="edit">{editingId ? '保存修改' : '新增'}</button>
              <button type="button" className="secondary" onClick={() => { clearEditingId(null); clearForm(emptyParamForm); clearEditorOpen(false) }}>关闭</button>
            </p>
          </form>
        </aside>
      )}
    </div>
  )
}

function emptyBomLine(lineNo = 10) {
  return { line_no: lineNo, child_material_id: '', child_code: '', qty_type: 'fixed', qty_fixed: 1, qty_formula: '', enable_formula: '', remark: '' }
}

const COMMON_FORMULAS = new Set(['IF', 'AND', 'OR', 'ROUND', 'MAX', 'MIN', 'IFS', 'IFERROR'])
const FORMULA_HINTS = [
  ['IF', 'IF(条件, 成立值, 否则值)', 'IF(材质="不锈钢", 2, 1)'],
  ['AND', 'AND(条件1, 条件2)', 'AND(长度>0, 宽度>0)'],
  ['OR', 'OR(条件1, 条件2)', 'OR(材质="铝", 材质="钢")'],
  ['NOT', 'NOT(条件)', 'NOT(厚度=0)'],
  ['ROUND', 'ROUND(数值, 小数位)', 'ROUND(长度*宽度, 2)'],
  ['ROUNDUP', 'ROUNDUP(数值, 小数位)', 'ROUNDUP(长度/3, 0)'],
  ['ROUNDDOWN', 'ROUNDDOWN(数值, 小数位)', 'ROUNDDOWN(长度/3, 0)'],
  ['CEILING', 'CEILING(数值, 基数)', 'CEILING(长度, 1)'],
  ['FLOOR', 'FLOOR(数值, 基数)', 'FLOOR(长度, 1)'],
  ['MAX', 'MAX(数值...)', 'MAX(长度, 宽度)'],
  ['MIN', 'MIN(数值...)', 'MIN(长度, 宽度)'],
  ['ABS', 'ABS(数值)', 'ABS(长度-宽度)'],
  ['SQRT', 'SQRT(数值)', 'SQRT(长度)'],
  ['POWER', 'POWER(底数, 指数)', 'POWER(长度, 2)'],
  ['VALUE', 'VALUE(文本)', 'VALUE(厚度)'],
  ['LEFT', 'LEFT(文本, 个数)', 'LEFT(材质, 2)'],
  ['RIGHT', 'RIGHT(文本, 个数)', 'RIGHT(材质, 2)'],
  ['MID', 'MID(文本, 起点, 个数)', 'MID(材质, 1, 2)'],
  ['LEN', 'LEN(文本)', 'LEN(材质)'],
  ['TRIM', 'TRIM(文本)', 'TRIM(材质)'],
  ['UPPER', 'UPPER(文本)', 'UPPER(材质)'],
  ['LOWER', 'LOWER(文本)', 'LOWER(材质)'],
  ['IFS', 'IFS(条件1, 结果1, 条件2, 结果2)', 'IFS(厚度>10, 2, 厚度>5, 1, TRUE, 0)'],
  ['IFERROR', 'IFERROR(公式, 出错时的值)', 'IFERROR(长度/宽度, 0)'],
  ['INT', 'INT(数值)', 'INT(长度)'],
  ['TRUNC', 'TRUNC(数值, 小数位)', 'TRUNC(长度, 1)'],
  ['MOD', 'MOD(被除数, 除数)', 'MOD(长度, 2)'],
  ['SIGN', 'SIGN(数值)', 'SIGN(长度-宽度)'],
  ['SUM', 'SUM(数值...)', 'SUM(长度, 宽度, 厚度)'],
  ['AVERAGE', 'AVERAGE(数值...)', 'AVERAGE(长度, 宽度)'],
  ['PRODUCT', 'PRODUCT(数值...)', 'PRODUCT(长度, 宽度)'],
  ['QUOTIENT', 'QUOTIENT(被除数, 除数)', 'QUOTIENT(长度, 2)'],
  ['EVEN', 'EVEN(数值)', 'EVEN(长度)'],
  ['ODD', 'ODD(数值)', 'ODD(长度)'],
  ['PI', 'PI()', 'PI()*长度'],
  ['SIN', 'SIN(弧度)', 'SIN(长度)'],
  ['COS', 'COS(弧度)', 'COS(长度)'],
  ['TAN', 'TAN(弧度)', 'TAN(长度)'],
  ['LN', 'LN(数值)', 'LN(长度)'],
  ['LOG', 'LOG(数值, 底数)', 'LOG(长度, 10)'],
  ['LOG10', 'LOG10(数值)', 'LOG10(长度)'],
  ['EXP', 'EXP(数值)', 'EXP(长度)'],
  ['CONCAT', 'CONCAT(文本...)', 'CONCAT(材质, "-", 厚度)'],
  ['CONCATENATE', 'CONCATENATE(文本...)', 'CONCATENATE(材质, 厚度)'],
  ['SUBSTITUTE', 'SUBSTITUTE(文本, 原文本, 新文本)', 'SUBSTITUTE(材质, "钢", "铝")'],
  ['REPLACE', 'REPLACE(文本, 起点, 个数, 新文本)', 'REPLACE(材质, 1, 1, "A")'],
  ['FIND', 'FIND(查找文本, 原文)', 'FIND("钢", 材质)'],
  ['SEARCH', 'SEARCH(查找文本, 原文)', 'SEARCH("钢", 材质)'],
  ['EXACT', 'EXACT(文本1, 文本2)', 'EXACT(材质, "不锈钢")'],
  ['ISNUMBER', 'ISNUMBER(值)', 'ISNUMBER(长度)'],
  ['ISTEXT', 'ISTEXT(值)', 'ISTEXT(材质)'],
  ['ISBLANK', 'ISBLANK(值)', 'ISBLANK(厚度)'],
]

function BomBranch({ line, depth, onError }) {
  const [open, setOpen] = useState(false)
  const [children, setChildren] = useState(null)
  const [loading, setLoading] = useState(false)
  async function toggle() {
    if (!line.has_children) return
    if (!open && children == null) {
      setLoading(true)
      try {
        const bom = line.child_bom_id ? await api.boms.get(line.child_bom_id) : await api.boms.byMaterial(line.child_material_id)
        setChildren(bom.lines || [])
      } catch (err) {
        onError?.(err.message)
      } finally {
        setLoading(false)
      }
    }
    setOpen((v) => !v)
  }
  const fields = line.display_fields || {}
  return (
    <>
      <tr>
        <td className="nowrap" style={{ paddingLeft: 8 + depth * 18 }}>
          {line.has_children ? (
            <button type="button" className="tree-toggle" onClick={() => toggle()} aria-expanded={open}>
              {loading ? '…' : open ? '▾' : '▸'}
            </button>
          ) : (
            <span className="tree-leaf">·</span>
          )}
          {line.child_material_code || fields['物料代码']}
        </td>
        {BOM_LINE_HEADERS.filter((key) => key !== '物料代码').map((key) => (
          <td key={key}>{fieldText(fields[key] ?? (key === '物料名称' ? line.child_material_name : key === '规格型号' ? line.child_material_spec : key === '用量' ? line.qty_fixed : ''))}</td>
        ))}
        <td>{line.qty_formula || ''}</td>
        <td>{line.enable_formula || ''}</td>
        <td>{line.has_children ? '有下级' : ''}</td>
      </tr>
      {open && (children || []).map((child) => (
        <BomBranch key={`${child.id}-${depth + 1}`} line={child} depth={depth + 1} onError={onError} />
      ))}
    </>
  )
}

function BomsPage() {
  const profile = getProfile()
  const canEdit = profile.role === 'master_data'
  const [rows, setRows] = useState([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const pageSize = 15
  const emptyBomFilters = {
    q: '', parent_code: '', parent_name: '', spec: '', version: '', status: '',
    is_parametric: '', is_default: '', use_status: '', audit_status: '', group_code: '', parent_type: '', warehouse: '',
  }
  const [filters, setFilters] = useState(emptyBomFilters)
  const [selected, setSelected] = useState([])
  const [batchStatus, setBatchStatus] = useState('changing')
  const [materials, setMaterials] = useState([])
  const [params, setParams] = useState([])
  const [error, setError] = useState('')
  const [msg, setMsg] = useState('')
  const [q] = useState('')
  const [childQ, setChildQ] = useState('')
  const emptyHeader = { parent_material_id: '', parent_code: '', is_parametric: false, version: 'V1', status: 'active', is_default: true, remark: '' }
  const [editingId, setEditingId, clearEditingId, editingRestored] = usePersistedState('boms.editingId', null)
  const [editorOpen, setEditorOpen, clearEditorOpen, editorRestored] = usePersistedState('boms.editorOpen', false)
  const [opened, setOpened] = useState(null)
  const [focusFormula, setFocusFormula] = useState({ idx: 0, field: 'qty_formula' })
  const [header, setHeader, clearHeader, headerRestored] = usePersistedState('boms.header', emptyHeader)
  const [lines, setLines, clearLines, linesRestored] = usePersistedState('boms.lines', () => [emptyBomLine(10)])
  const [trialFormula, setTrialFormula] = usePersistedState('boms.trialFormula', '长度*宽度', { draft: false })
  const [trialParams, setTrialParams] = usePersistedState('boms.trialParams', '长度:2 | 宽度:3', { draft: false })
  const [trialResult, setTrialResult] = useState('')
  const [moreFilters, setMoreFilters] = useState(false)
  const [showSourceCols, setShowSourceCols] = useState(false)
  const bomDraft = editingRestored || editorRestored || headerRestored || linesRestored

  async function load(nextPage = page, nextFilters = filters) {
    const data = await api.boms.page(nextFilters, nextPage, pageSize)
    setRows(data.items || [])
    setTotal(data.total || 0)
    setPage(data.page || nextPage)
    if (nextFilters.q || nextFilters.parent_code) {
      setMaterials(await api.materials.list(nextFilters.q || nextFilters.parent_code, 50))
    }
  }
  useEffect(() => {
    load(1, emptyBomFilters).catch((e) => setError(e.message))
    api.params.list({ status: 'active' }).then(setParams).catch(() => setParams([]))
  }, [])
  function toggleOne(id) {
    setSelected((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]))
  }
  function togglePage() {
    const ids = rows.map((r) => r.id)
    const allOn = ids.length > 0 && ids.every((id) => selected.includes(id))
    setSelected((prev) => (allOn ? prev.filter((id) => !ids.includes(id)) : [...new Set([...prev, ...ids])]))
  }
  async function applyBatchStatus(applyFiltered) {
    setError(''); setMsg('')
    if (!batchStatus) {
      setError('请选择要改成的 BOM 状态')
      return
    }
    if (applyFiltered && !window.confirm(`确认把当前筛选结果中的 ${total} 条 BOM 改为${STATUS_LABEL[batchStatus] || batchStatus}？`)) return
    if (!applyFiltered && !selected.length) {
      setError('请先勾选 BOM')
      return
    }
    try {
      const res = await api.boms.batchStatus({
        ids: selected,
        apply_filtered: applyFiltered,
        filters,
        status: batchStatus,
      })
      setMsg(`已批量修改 ${res.updated} 条 BOM 状态`)
      setSelected([])
      await load(1, filters)
    } catch (err) { setError(err.message) }
  }

  async function searchChildren() {
    setMaterials(await api.materials.list(childQ || q, 50))
  }

  async function openBom(id) {
    setError(''); setMsg('')
    const b = await api.boms.get(id)
    setOpened(b)
    setEditorOpen(true)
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
    clearEditingId(null)
    setOpened(null)
    setEditorOpen(true)
    clearHeader({ parent_material_id: '', parent_code: '', is_parametric: false, version: 'V1', status: 'draft', is_default: true, remark: '' })
    clearLines([emptyBomLine(10)])
  }

  function closeBomEditor() {
    clearEditingId(null)
    clearEditorOpen(false)
    clearHeader(emptyHeader)
    clearLines([emptyBomLine(10)])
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
      await load(1, header.parent_code ? { ...filters, q: header.parent_code } : filters)
      if (editingId) setOpened(await api.boms.get(editingId))
    } catch (err) { setError(err.message) }
  }

  async function removeBom(id) {
    if (!window.confirm('确认删除该 BOM？')) return
    try {
      await api.boms.remove(id)
      if (editingId === id) newBom()
      await load(page, filters)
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

  function insertFormula(text, wrap = false) {
    const idx = focusFormula.idx
    const field = focusFormula.field
    setLines((prev) => prev.map((line, i) => {
      if (i !== idx) return line
      const current = line[field] || ''
      const next = wrap ? `${text}(${current})` : `${current}${current && !current.endsWith('(') && !current.endsWith(',') && !current.endsWith(' ') ? '' : ''}${text}`
      return { ...line, [field]: next, qty_type: field === 'qty_formula' ? 'formula' : line.qty_type }
    }))
  }

  return (
    <div className="bom-page">
      <div className="page-head">
        <div>
          <h2>BOM 维护</h2>
          <p className="muted">先在列表中查找。新建或打开后，编辑区出现在列表上方；切换模块不会丢掉未保存内容。</p>
        </div>
        {canEdit && <button type="button" onClick={newBom}>新建 BOM</button>}
      </div>
      <DraftNotice show={bomDraft} onDiscard={closeBomEditor} />
      {canEdit && editorOpen && (
        <div className="card bom-editor">
          <div className="page-head">
            <h3>{editingId ? `编辑 BOM #${editingId}` : '新建 BOM'}</h3>
            <button type="button" className="secondary" onClick={closeBomEditor}>关闭</button>
          </div>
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
                  <option value="draft">草稿</option>
                  <option value="active">生效</option>
                  <option value="changing">变更</option>
                  <option value="inactive">停用</option>
                  <option value="obsolete">作废</option>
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
              <label>子件搜索<input value={childQ} onChange={(e) => setChildQ(e.target.value)} placeholder="物料号" /></label>
              <div className="toolbar-actions">
                <button type="button" className="secondary" onClick={() => searchChildren().catch((e) => setError(e.message))}>刷新子件候选</button>
                <button type="button" className="secondary" onClick={() => setLines((prev) => [...prev, emptyBomLine((prev.length + 1) * 10)])}>加行</button>
              </div>
            </div>
            {header.is_parametric && (
              <div className="formula-help">
                <strong>公式提示</strong>
                <p className="muted">先点要用公式的格子，再点函数或参数插入。函数可以嵌套，例如 IF(AND(长度&gt;0, 宽度&gt;0), ROUND(长度*宽度*密度, 2), 0)。参数名可直接写在公式里，例如 长度*宽度*密度。</p>
                <div className="chip-row">
                  {FORMULA_HINTS.filter(([name]) => COMMON_FORMULAS.has(name)).map(([name, syntax, example]) => (
                    <button
                      key={name}
                      type="button"
                      className="chip"
                      title={`${syntax}，例如 ${example}`}
                      onClick={() => insertFormula(`${name}()`)}
                    >
                      {name}
                    </button>
                  ))}
                </div>
                <details>
                  <summary>更多函数</summary>
                  <div className="chip-row">
                    {FORMULA_HINTS.filter(([name]) => !COMMON_FORMULAS.has(name)).map(([name, syntax, example]) => (
                      <button
                        key={name}
                        type="button"
                        className="chip"
                        title={`${syntax}，例如 ${example}`}
                        onClick={() => insertFormula(`${name}()`)}
                      >
                        {name}
                      </button>
                    ))}
                  </div>
                </details>
                <details>
                  <summary>查看函数说明</summary>
                  <p className="muted">
                    {FORMULA_HINTS.map(([name, syntax]) => `${name}：${syntax}`).join('；')}
                  </p>
                </details>
                <strong>参数选择</strong>
                <div className="chip-row">
                  {params.length === 0 && <span className="muted">暂无参数，请先在参数字典维护。</span>}
                  {params.map((p) => (
                    <button key={p.id} type="button" className="chip param" title={`${p.name} / ${p.data_type}${p.unit ? ` / ${p.unit}` : ''}`} onClick={() => insertFormula(p.code)}>
                      {p.code}{p.name && p.name !== p.code ? ` · ${p.name}` : ''}
                    </button>
                  ))}
                </div>
              </div>
            )}
            <div className="bom-lines">
              {lines.map((line, idx) => (
                <div className="bom-line" key={idx}>
                  <div className="row">
                    <label>行号<input value={line.line_no} onChange={(e) => updateLine(idx, { line_no: e.target.value })} /></label>
                    <label>子件物料号<input value={line.child_code} onChange={(e) => updateLine(idx, { child_code: e.target.value, child_material_id: '' })} /></label>
                    <label>候选
                      <select value={line.child_material_id} onChange={(e) => {
                        const m = materials.find((x) => String(x.id) === e.target.value)
                        updateLine(idx, { child_material_id: e.target.value, child_code: m?.code || line.child_code })
                      }}>
                        <option value="">候选</option>
                        {materials.map((m) => <option key={m.id} value={m.id}>{m.code}</option>)}
                      </select>
                    </label>
                    {header.is_parametric && (
                      <label>用量类型
                        <select value={line.qty_type} onChange={(e) => updateLine(idx, { qty_type: e.target.value })}>
                          <option value="fixed">固定</option>
                          <option value="formula">公式</option>
                        </select>
                      </label>
                    )}
                    <label>固定用量<input type="number" step="any" value={line.qty_fixed} onChange={(e) => updateLine(idx, { qty_fixed: e.target.value })} /></label>
                    <button type="button" className="danger" onClick={() => setLines((prev) => prev.filter((_, i) => i !== idx))}>删除</button>
                  </div>
                  {header.is_parametric && (
                    <div className="row">
                      <label>用量公式<input value={line.qty_formula} onFocus={() => setFocusFormula({ idx, field: 'qty_formula' })} onChange={(e) => updateLine(idx, { qty_formula: e.target.value, qty_type: 'formula' })} placeholder="如 长度*宽度" /></label>
                      <label>启用条件<input value={line.enable_formula} onFocus={() => setFocusFormula({ idx, field: 'enable_formula' })} onChange={(e) => updateLine(idx, { enable_formula: e.target.value })} placeholder="如 材质=&quot;不锈钢&quot;" /></label>
                    </div>
                  )}
                </div>
              ))}
            </div>
            <p className="row sticky-actions"><button type="submit" className="edit">保存 BOM</button></p>
          </form>
          <details>
            <summary>公式试算</summary>
            <form className="row" onSubmit={runTrial}>
              <label>公式<input value={trialFormula} onChange={(e) => setTrialFormula(e.target.value)} /></label>
              <label>参数<input style={{ minWidth: 260 }} value={trialParams} onChange={(e) => setTrialParams(e.target.value)} /></label>
              <button type="submit" className="secondary">试算</button>
            </form>
            {trialResult && <p className="muted">{trialResult}</p>}
          </details>
        </div>
      )}
      <div className="card">
        <form className="row" onSubmit={(e) => { e.preventDefault(); setSelected([]); load(1, filters).catch((err) => setError(err.message)) }}>
          <label>综合搜索<input value={filters.q} onChange={(e) => setFilters({ ...filters, q: e.target.value })} placeholder="如 HL34073B" /></label>
          <label>组件父阶<input value={filters.parent_code} onChange={(e) => setFilters({ ...filters, parent_code: e.target.value })} /></label>
          <label>状态
            <select value={filters.status} onChange={(e) => setFilters({ ...filters, status: e.target.value })}>
              <option value="">全部</option>
              <option value="active">生效</option>
              <option value="changing">变更</option>
              <option value="inactive">停用</option>
              <option value="draft">草稿</option>
              <option value="obsolete">作废</option>
              <option value="active,changing">生效或变更</option>
              <option value="inactive,obsolete">停用或作废</option>
            </select>
          </label>
          <div className="toolbar-actions">
            <button type="submit" className="secondary">查询</button>
            <button type="button" className="secondary" onClick={() => { setFilters(emptyBomFilters); setSelected([]); load(1, emptyBomFilters).catch((err) => setError(err.message)) }}>重置</button>
            <button type="button" className="secondary" onClick={() => setMoreFilters((v) => !v)}>{moreFilters ? '收起条件' : '更多条件'}</button>
          </div>
        </form>
        {moreFilters && (
          <form className="row more-filters" onSubmit={(e) => { e.preventDefault(); setSelected([]); load(1, filters).catch((err) => setError(err.message)) }}>
            <label>物料名称<input value={filters.parent_name} onChange={(e) => setFilters({ ...filters, parent_name: e.target.value })} /></label>
            <label>规格型号<input value={filters.spec} onChange={(e) => setFilters({ ...filters, spec: e.target.value })} /></label>
            <label>BOM单号<input value={filters.version} onChange={(e) => setFilters({ ...filters, version: e.target.value })} /></label>
            <label>组别代码<input value={filters.group_code} onChange={(e) => setFilters({ ...filters, group_code: e.target.value })} /></label>
            <label>类型
              <select value={filters.is_parametric} onChange={(e) => setFilters({ ...filters, is_parametric: e.target.value })}>
                <option value="">全部</option>
                <option value="false">标准</option>
                <option value="true">参数化</option>
              </select>
            </label>
            <label>默认
              <select value={filters.is_default} onChange={(e) => setFilters({ ...filters, is_default: e.target.value })}>
                <option value="">全部</option>
                <option value="true">是</option>
                <option value="false">否</option>
              </select>
            </label>
            <label>使用状态
              <select value={filters.use_status} onChange={(e) => setFilters({ ...filters, use_status: e.target.value })}>
                <option value="">全部</option>
                <option value="使用">使用</option>
                <option value="未使用">未使用</option>
              </select>
            </label>
            <label>审核状态
              <select value={filters.audit_status} onChange={(e) => setFilters({ ...filters, audit_status: e.target.value })}>
                <option value="">全部</option>
                <option value="已审核">已审核</option>
                <option value="未审核">未审核</option>
              </select>
            </label>
            <label>物料类型
              <select value={filters.parent_type} onChange={(e) => setFilters({ ...filters, parent_type: e.target.value })}>
                <option value="">全部</option>
                <option value="自制">自制</option>
                <option value="组装件">组装件</option>
                <option value="外购">外购</option>
              </select>
            </label>
            <label>发料仓库<input value={filters.warehouse} onChange={(e) => setFilters({ ...filters, warehouse: e.target.value })} /></label>
            <button type="submit" className="secondary">按更多条件查询</button>
          </form>
        )}
        {canEdit && (
          <div className="row batch-bar">
            <span className="batch-count">已选 {selected.length} 条</span>
            <label>批量状态
              <select value={batchStatus} onChange={(e) => setBatchStatus(e.target.value)}>
                <option value="draft">草稿</option>
                <option value="active">生效</option>
                <option value="changing">变更</option>
                <option value="inactive">停用</option>
                <option value="obsolete">作废</option>
              </select>
            </label>
            <button type="button" className="edit" disabled={!selected.length} onClick={() => applyBatchStatus(false)}>修改所选状态</button>
            <button type="button" className="secondary" onClick={() => applyBatchStatus(true)}>按筛选结果改状态</button>
            <button type="button" className="secondary" disabled={!selected.length} onClick={() => setSelected([])}>清空选择</button>
          </div>
        )}
        {error && <p className="error">{error}</p>}
        {msg && <p className="ok">{msg}</p>}
      </div>

      <div className="card">
        <div className="table-tools">
          <span className="muted">本页 {rows.length} 条</span>
          <button type="button" className="secondary" onClick={() => setShowSourceCols((v) => !v)}>{showSourceCols ? '只看维护列' : '显示金蝶源表列'}</button>
        </div>
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                {canEdit && <th className="col-pin"><input type="checkbox" checked={rows.length > 0 && rows.every((r) => selected.includes(r.id))} onChange={togglePage} /></th>}
                {(showSourceCols ? BOM_HEADERS : ['组件父阶', '物料名称', '规格型号', 'BOM单号']).map((key, index) => (
                  <th key={key} className={index === 0 ? (canEdit ? 'col-pin-2' : 'col-pin') : ''}>{key}</th>
                ))}
                <th>类型</th>
                <th>状态</th>
                <th>默认</th>
                <th className="col-actions">操作</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((b) => (
                <tr key={b.id} className={editingId === b.id ? 'row-active' : ''}>
                  {canEdit && <td className="col-pin"><input type="checkbox" checked={selected.includes(b.id)} onChange={() => toggleOne(b.id)} /></td>}
                  {(showSourceCols ? BOM_HEADERS : ['组件父阶', '物料名称', '规格型号', 'BOM单号']).map((key, index) => (
                    <td key={key} className={`${index === 0 ? (canEdit ? 'col-pin-2' : 'col-pin') : ''} ${key === '物料名称' || key === '规格型号' ? 'cell-clip' : ''}`}>
                      {fieldText((b.display_fields || {})[key] ?? (key === '组件父阶' ? b.parent_material_code : key === 'BOM单号' ? b.version : ''))}
                    </td>
                  ))}
                  <td>{b.is_parametric ? '参数化' : '标准'}</td>
                  <td><span className={`badge status-${b.status}`}>{b.status_label || STATUS_LABEL[b.status] || b.status}</span></td>
                  <td>{b.is_default ? '是' : '否'}</td>
                  <td className="nowrap col-actions">
                    <button type="button" className="edit" onClick={() => openBom(b.id).catch((e) => setError(e.message))}>打开</button>{' '}
                    {canEdit && <button type="button" className="danger" onClick={() => removeBom(b.id)}>删除</button>}
                  </td>
                </tr>
              ))}
              {rows.length === 0 && <tr><td colSpan={canEdit ? 9 : 8} className="muted">没有符合条件的 BOM</td></tr>}
            </tbody>
          </table>
        </div>
        <Pager page={page} pageSize={pageSize} total={total} onPage={(next) => load(next, filters).catch((e) => setError(e.message))} />
      </div>

      {opened && (
        <div className="card">
          <h3>BOM 展开：{opened.parent_material_code} / {opened.version}</h3>
          <p className="muted">子阶物料如果还有下级，点击左侧箭头继续展开。</p>
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>物料代码</th>
                  {BOM_LINE_HEADERS.filter((key) => key !== '物料代码').map((key) => <th key={key}>{key}</th>)}
                  <th>用量公式</th>
                  <th>启用条件</th>
                  <th>下级</th>
                </tr>
              </thead>
              <tbody>
                {(opened.lines || []).map((line) => (
                  <BomBranch key={line.id} line={line} depth={0} onError={setError} />
                ))}
              </tbody>
            </table>
          </div>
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
      <div className="page-head">
        <div>
          <h2>客户与导入模板</h2>
          <p className="muted">客户用于归类订单导入模板。日常建单和查询在「订单」页完成。</p>
        </div>
      </div>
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

function emptyOrderLine(fields) {
  const extra = {}
  fields.forEach((f) => { extra[f.label] = '' })
  return { material_code: '', param_raw: '', quantity: 1, extra }
}

function OrdersPage() {
  const profile = getProfile()
  const canEdit = profile.role === 'master_data' || profile.role === 'order_clerk'
  const [rows, setRows] = useState([])
  const [fields, setFields] = useState([])
  const [listFields, setListFields] = useState([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const emptyOrderFilters = {
    q: '', order_no: '', customer_order_no: '', customer_name: '', project_name: '',
    material_code: '', customer_material_code: '', product_name: '', spec: '', unit: '',
    param_raw: '', order_date: '', source_sheet: '', source: '', status: '', line_status: '',
  }
  const [filters, setFilters] = useState(emptyOrderFilters)
  const [selected, setSelected] = useState([])
  const pageSize = 20
  const [error, setError] = useState('')
  const [msg, setMsg] = useState('')
  const [file, setFile] = useState(null)
  const [mode, setMode] = useState('standard')
  const [templateId, setTemplateId] = useState('')
  const [templates, setTemplates] = useState([])
  const [newField, setNewField, clearNewField, fieldRestored] = usePersistedState('orders.newField', '', {
    isBlank: blankText,
  })
  const [header, setHeader, clearHeader, headerRestored] = usePersistedState('orders.header', {}, {
    isBlank: (value) => Object.values(value || {}).every(blankText),
  })
  const [lines, setLines, clearLines, linesRestored] = usePersistedState('orders.lines', [], {
    isBlank: (value) => !(value || []).some((line) => (
      !blankText(line.material_code) || !blankText(line.param_raw) || Number(line.quantity || 1) !== 1
      || Object.entries(line.extra || {}).some(([key, item]) => key !== '数量' && !blankText(item))
    )),
  })
  const [tab, setTab] = usePersistedState('orders.tab', 'list', { draft: false })
  const [moreFilters, setMoreFilters] = useState(false)
  const [showAllCols, setShowAllCols] = useState(false)
  const orderDraft = fieldRestored || headerRestored || linesRestored

  const formFields = fields.filter((f) => f.enabled && f.show_in_form)

  async function load(nextPage = page, nextFilters = filters) {
    const data = await api.orders.lines(nextFilters, nextPage, pageSize)
    setRows(data.items || [])
    setTotal(data.total || 0)
    setPage(data.page || nextPage)
    setListFields(data.fields || [])
    const defs = await api.orders.fields()
    setFields(defs)
    setTemplates(await api.templates.list())
    setLines((prev) => (prev.length ? prev : [emptyOrderLine(defs.filter((f) => f.enabled && f.show_in_form))]))
  }
  useEffect(() => { load(1, emptyOrderFilters).catch((e) => setError(e.message)) }, [])
  function toggleOne(id) {
    setSelected((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]))
  }
  function togglePage() {
    const ids = rows.map((r) => r.id)
    const allOn = ids.length > 0 && ids.every((id) => selected.includes(id))
    setSelected((prev) => (allOn ? prev.filter((id) => !ids.includes(id)) : [...new Set([...prev, ...ids])]))
  }
  async function applyBatch(action, applyFiltered) {
    setError(''); setMsg('')
    if (!applyFiltered && !selected.length) {
      setError('请先勾选订单行')
      return
    }
    const orderCount = applyFiltered ? total : new Set(rows.filter((r) => selected.includes(r.id)).map((r) => r.order_id)).size
    const label = action === 'delete' ? '删除' : '确认计算'
    if (!window.confirm(applyFiltered ? `确认按当前筛选结果批量${label}？当前筛选共 ${total} 行，会处理这些行所属的整张订单。` : `确认对所选记录批量${label}？会处理所选行所属的整张订单。`)) return
    try {
      const payload = { line_ids: selected, apply_filtered: applyFiltered, filters }
      const res = action === 'delete' ? await api.orders.batchDelete(payload) : await api.orders.batchConfirm(payload)
      if (action === 'delete') setMsg(`已批量删除 ${res.deleted} 张订单`)
      else setMsg(`已批量确认 ${res.confirmed} 张订单${res.failed?.length ? `，失败 ${res.failed.length} 张` : ''}`)
      setSelected([])
      await load(1, filters)
    } catch (err) { setError(err.message) }
    void orderCount
  }

  function setLineValue(index, field, value) {
    setLines((prev) => prev.map((line, i) => {
      if (i !== index) return line
      if (field.field_key === 'material_code') return { ...line, material_code: value, extra: { ...line.extra, [field.label]: value } }
      if (field.field_key === 'param_raw') return { ...line, param_raw: value, extra: { ...line.extra, [field.label]: value } }
      if (field.field_key === 'quantity') return { ...line, quantity: value, extra: { ...line.extra, [field.label]: value } }
      return { ...line, extra: { ...line.extra, [field.label]: value } }
    }))
  }

  async function createManual(e) {
    e.preventDefault()
    setError(''); setMsg('')
    try {
      const payloadLines = lines.map((line, idx) => ({
        line_no: (idx + 1) * 10,
        material_code: line.material_code || line.extra['HL物料号'] || line.extra['本公司物料号'] || '',
        quantity: Number(line.quantity || line.extra['数量'] || 1),
        param_raw: line.param_raw || line.extra['参数'] || '',
        customer_material_code: line.extra['客户物料号'] || '',
        product_name: line.extra['产品名称'] || '',
        spec: line.extra['规格型号'] || '',
        unit: line.extra['单位'] || '',
        extra_fields: line.extra,
      }))
      if (payloadLines.some((line) => !String(line.material_code || '').trim())) {
        setError('本公司料号不能缺失')
        return
      }
      await api.orders.create({
        customer_order_no: header['订单号'] || '',
        customer_name: header['客户名称'] || '',
        order_date: header['日期'] || '',
        project_name: header['项目名称'] || '',
        header_fields: header,
        lines: payloadLines,
      })
      setMsg('已创建待确认订单')
      clearLines([emptyOrderLine(formFields)])
      clearHeader({})
      setTab('list')
      await load(1, filters)
    } catch (err) { setError(err.message) }
  }

  async function doImport(e) {
    e.preventDefault()
    if (!file) return
    setError(''); setMsg('')
    try {
      await api.orders.importFile(file, mode, templateId || null)
      setMsg('导入完成，订单已进入待确认')
      await load(1, filters)
    } catch (err) { setError(err.message) }
  }

  async function addField(e) {
    e.preventDefault()
    if (!newField.trim()) return
    try {
      await api.orders.addField({ label: newField.trim() })
      setNewField('')
      await load(page, filters)
    } catch (err) { setError(err.message) }
  }

  async function removeField(field) {
    if (field.locked) {
      setError('参数列和本公司料号不能删除')
      return
    }
    try {
      await api.orders.removeField(field.id)
      await load(page, filters)
    } catch (err) { setError(err.message) }
  }

  async function restoreField(field) {
    try {
      await api.orders.updateField(field.id, { enabled: true, show_in_list: true, show_in_form: true })
      await load(page, filters)
    } catch (err) { setError(err.message) }
  }

  return (
    <div>
      <div className="page-head">
        <div>
          <h2>订单</h2>
          <p className="muted">列表用于查询和处理。建单、导入和字段设置分开。未保存的建单内容切换模块后仍会保留。</p>
        </div>
        {canEdit && (
          <div className="page-actions">
            <button type="button" onClick={() => setTab('create')}>手工建单</button>
            <button type="button" className="secondary" onClick={() => setTab('import')}>Excel 导入</button>
          </div>
        )}
      </div>
      <DraftNotice show={orderDraft} onDiscard={() => { clearHeader({}); clearLines([]); clearNewField(''); setTab('list') }} />
      <div className="seg">
        {[['list', '订单列表'], ...(canEdit ? [['create', '手工建单'], ['import', 'Excel 导入']] : []), ['fields', '字段设置']].map(([key, label]) => (
          <button key={key} type="button" className={tab === key ? 'active-tab' : ''} onClick={() => setTab(key)}>{label}</button>
        ))}
      </div>
      <div hidden={tab !== 'fields'}>
      <div className="card">
        <h2>订单字段</h2>
        <p className="muted">上传和创建订单时使用这些字段。可以增加或删除，参数列和本公司料号必须保留。</p>
        {canEdit && (
          <form className="row" onSubmit={addField}>
            <label>新增字段<input value={newField} onChange={(e) => setNewField(e.target.value)} placeholder="例如 工地名称" /></label>
            <button type="submit">增加字段</button>
          </form>
        )}
        <div className="chip-row">
          {fields.filter((f) => f.enabled).map((f) => (
            <span key={f.id} className="field-chip">
              {f.label}{f.locked ? '（必留）' : ''}
              {canEdit && !f.locked && <button type="button" className="danger" onClick={() => removeField(f)}>删除</button>}
            </span>
          ))}
        </div>
        {canEdit && fields.some((f) => !f.enabled) && (
          <div className="chip-row">
            {fields.filter((f) => !f.enabled).map((f) => (
              <button key={f.id} type="button" className="secondary" onClick={() => restoreField(f)}>恢复 {f.label}</button>
            ))}
          </div>
        )}
      </div>
      </div>
      {canEdit && (
        <div hidden={tab !== 'create'}>
        <div className="card">
          <h2>手工建单</h2>
          <form onSubmit={createManual}>
            <div className="row">
              {formFields.filter((f) => ['customer_order_no', 'order_date', 'customer_name', 'project_name'].includes(f.field_key)).map((f) => (
                <label key={f.id}>{f.label}
                  <input value={header[f.label] || ''} onChange={(e) => setHeader({ ...header, [f.label]: e.target.value })} />
                </label>
              ))}
            </div>
            {lines.map((line, index) => {
              const lineFields = formFields.filter((f) => !ORDER_HEADER_KEYS.includes(f.field_key))
              const primaryFields = lineFields.filter((f) => ORDER_LINE_PRIMARY.includes(f.field_key) || f.locked || String(f.field_key).startsWith('custom_'))
              const extraFields = lineFields.filter((f) => !primaryFields.includes(f))
              const renderField = (f) => (
                <label key={f.id}>{f.label}{f.locked ? ' *' : ''}
                  <input
                    value={f.field_key === 'material_code' ? line.material_code : f.field_key === 'param_raw' ? line.param_raw : f.field_key === 'quantity' ? line.quantity : (line.extra[f.label] || '')}
                    onChange={(e) => setLineValue(index, f, e.target.value)}
                    placeholder={f.field_key === 'param_raw' ? '长度：10 | 宽度：2' : ''}
                  />
                </label>
              )
              return (
                <div className="order-line-card" key={index}>
                  <h4>订单行 {index + 1}</h4>
                  <div className="row order-line-form">
                    {primaryFields.map(renderField)}
                    {lines.length > 1 && <button type="button" className="danger" onClick={() => setLines(lines.filter((_, i) => i !== index))}>删除行</button>}
                  </div>
                  {extraFields.length > 0 && (
                    <details className="more-fields">
                      <summary>更多字段（{extraFields.length}）</summary>
                      <div className="row">{extraFields.map(renderField)}</div>
                    </details>
                  )}
                </div>
              )
            })}
            <div className="row">
              <button type="button" className="secondary" onClick={() => setLines([...lines, emptyOrderLine(formFields)])}>增加行</button>
              <button type="submit">创建待确认订单</button>
            </div>
          </form>
        </div>
        </div>
      )}
      {canEdit && (
        <div hidden={tab !== 'import'}>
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
          <p className="muted">可导入客户订单明细。文件必须包含本公司料号列；参数列可以后补，字段配置中必须保留参数列和本公司料号。</p>
        </div>
        </div>
      )}
      {error && <p className="error">{error}</p>}
      {msg && <p className="ok">{msg}</p>}
      <div className="card" hidden={tab !== 'list'}>
        <h2>订单列表</h2>
        <form className="row" onSubmit={(e) => { e.preventDefault(); setSelected([]); load(1, filters).catch((err) => setError(err.message)) }}>
          <label>综合查询<input value={filters.q} onChange={(e) => setFilters({ ...filters, q: e.target.value })} placeholder="订单号/客户/物料/项目" /></label>
          <label>客户名称<input value={filters.customer_name} onChange={(e) => setFilters({ ...filters, customer_name: e.target.value })} /></label>
          <label>HL物料号<input value={filters.material_code} onChange={(e) => setFilters({ ...filters, material_code: e.target.value })} /></label>
          <label>订单状态
            <select value={filters.status} onChange={(e) => setFilters({ ...filters, status: e.target.value })}>
              <option value="">全部</option>
              <option value="draft_pending">待确认</option>
              <option value="calc_all_success">全部成功</option>
              <option value="calc_partial">部分成功</option>
              <option value="calc_all_failed">全部失败</option>
              <option value="pending_recalc">待重算</option>
              <option value="draft_pending,pending_recalc">待确认或待重算</option>
            </select>
          </label>
          <div className="toolbar-actions">
            <button type="submit" className="secondary">查询</button>
            <button type="button" className="secondary" onClick={() => { setFilters(emptyOrderFilters); setSelected([]); load(1, emptyOrderFilters).catch((err) => setError(err.message)) }}>重置</button>
            <button type="button" className="secondary" onClick={() => setMoreFilters((v) => !v)}>{moreFilters ? '收起条件' : '更多条件'}</button>
          </div>
        </form>
        {moreFilters && (
          <form className="row more-filters" onSubmit={(e) => { e.preventDefault(); setSelected([]); load(1, filters).catch((err) => setError(err.message)) }}>
            <label>系统单号<input value={filters.order_no} onChange={(e) => setFilters({ ...filters, order_no: e.target.value })} /></label>
            <label>订单号<input value={filters.customer_order_no} onChange={(e) => setFilters({ ...filters, customer_order_no: e.target.value })} /></label>
            <label>项目名称<input value={filters.project_name} onChange={(e) => setFilters({ ...filters, project_name: e.target.value })} /></label>
            <label>日期<input value={filters.order_date} onChange={(e) => setFilters({ ...filters, order_date: e.target.value })} /></label>
            <label>客户物料号<input value={filters.customer_material_code} onChange={(e) => setFilters({ ...filters, customer_material_code: e.target.value })} /></label>
            <label>产品名称<input value={filters.product_name} onChange={(e) => setFilters({ ...filters, product_name: e.target.value })} /></label>
            <label>规格型号<input value={filters.spec} onChange={(e) => setFilters({ ...filters, spec: e.target.value })} /></label>
            <label>单位<input value={filters.unit} onChange={(e) => setFilters({ ...filters, unit: e.target.value })} /></label>
            <label>参数<input value={filters.param_raw} onChange={(e) => setFilters({ ...filters, param_raw: e.target.value })} /></label>
            <label>来源表<input value={filters.source_sheet} onChange={(e) => setFilters({ ...filters, source_sheet: e.target.value })} /></label>
            <label>来源
              <select value={filters.source} onChange={(e) => setFilters({ ...filters, source: e.target.value })}>
                <option value="">全部</option>
                <option value="manual">手工</option>
                <option value="standard_import">标准导入</option>
                <option value="mapped_import">映射导入</option>
              </select>
            </label>
            <label>行状态
              <select value={filters.line_status} onChange={(e) => setFilters({ ...filters, line_status: e.target.value })}>
                <option value="">全部</option>
                <option value="pending">待确认</option>
                <option value="invalid">校验失败</option>
                <option value="success">成功</option>
                <option value="failed">失败</option>
                <option value="stale">待重算</option>
                <option value="failed,invalid">失败或校验失败</option>
              </select>
            </label>
            <button type="submit" className="secondary">按更多条件查询</button>
          </form>
        )}
        {canEdit && (
          <div className="row batch-bar">
            <span className="batch-count">已选 {selected.length} 行</span>
            <button type="button" className="edit" disabled={!selected.length} onClick={() => applyBatch('confirm', false)}>确认所选</button>
            <button type="button" className="secondary" onClick={() => applyBatch('confirm', true)}>按筛选结果确认</button>
            <button type="button" className="danger" disabled={!selected.length} onClick={() => applyBatch('delete', false)}>删除所选</button>
            <button type="button" className="danger" onClick={() => applyBatch('delete', true)}>按筛选结果删除</button>
            <button type="button" className="secondary" disabled={!selected.length} onClick={() => setSelected([])}>清空选择</button>
            <span className="muted">批量操作会处理所选行所属的整张订单</span>
          </div>
        )}
        <div className="table-tools">
          <span className="muted">本页 {rows.length} 行</span>
          <button type="button" className="secondary" onClick={() => setShowAllCols((v) => !v)}>{showAllCols ? '只看业务列' : '显示全部列'}</button>
        </div>
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                {canEdit && <th className="col-pin"><input type="checkbox" checked={rows.length > 0 && rows.every((r) => selected.includes(r.id))} onChange={togglePage} /></th>}
                <th className={canEdit ? 'col-pin-2' : 'col-pin'}>系统单号</th>
                {(showAllCols ? listFields : listFields.filter((f) => ORDER_LIST_PRIMARY.includes(f.label))).map((f) => <th key={f.key}>{f.label}</th>)}
                <th>状态</th>
                <th className="col-actions">操作</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((o) => (
                <tr key={o.id}>
                  {canEdit && <td className="col-pin"><input type="checkbox" checked={selected.includes(o.id)} onChange={() => toggleOne(o.id)} /></td>}
                  <td className={canEdit ? 'col-pin-2' : 'col-pin'}>{o.order_no}</td>
                  {(showAllCols ? listFields : listFields.filter((f) => ORDER_LIST_PRIMARY.includes(f.label))).map((f) => (
                    <td key={f.key} className={f.label === '产品名称' || f.label === '规格型号' || f.label === '参数' ? 'cell-clip' : ''}>{fieldText((o.display_fields || {})[f.label])}</td>
                  ))}
                  <td><span className={`badge ${String(o.status).includes('success') ? 'success' : String(o.status).includes('fail') ? 'failed' : 'pending'}`}>{ORDER_STATUS_LABEL[o.status] || o.status}</span></td>
                  <td className="col-actions"><Link className="btn secondary" to={`/orders/${o.order_id}`}>打开</Link></td>
                </tr>
              ))}
              {rows.length === 0 && <tr><td colSpan={canEdit ? 6 : 5} className="muted">没有符合条件的订单</td></tr>}
            </tbody>
          </table>
        </div>
        <Pager page={page} pageSize={pageSize} total={total} onPage={(next) => load(next, filters).catch((e) => setError(e.message))} />
      </div>
    </div>
  )
}

function OrderDetailPage({ id: idProp }) {
  const id = idProp
  const [order, setOrder] = useState(null)
  const [details, setDetails] = useState([])
  const [summary, setSummary] = useState([])
  const [includeSemi, setIncludeSemi] = useState(false)
  const [exportTemplates, setExportTemplates] = useState([])
  const [detailTemplateId, setDetailTemplateId] = useState('')
  const [summaryTemplateId, setSummaryTemplateId] = useState('')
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
    api.exportTemplates.list().then((rows) => {
      setExportTemplates(rows)
      setDetailTemplateId(defaultTemplateId(rows, 'details'))
      setSummaryTemplateId(defaultTemplateId(rows, 'summary'))
    }).catch((e) => setError(e.message))
  }, [])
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
        <div className="page-head">
          <div>
            <h2>订单 {order.order_no}</h2>
            <p className="muted">订单号：{order.customer_order_no || '-'} · 客户：{order.customer_name || '-'} · 日期：{order.order_date || '-'} · 项目：{order.project_name || '-'} · 来源表：{order.source_sheet || '-'} · 状态：{ORDER_STATUS_LABEL[order.status] || order.status}</p>
          </div>
          <Link className="btn secondary" to="/orders">返回列表</Link>
        </div>
        <div className="row">
          <button onClick={confirm}>确认并计算</button>
          <label>明细模板
            <select value={detailTemplateId} onChange={(e) => setDetailTemplateId(e.target.value)}>
              <option value="">系统默认列</option>
              {exportTemplates.filter((item) => item.dataset === 'details').map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
            </select>
          </label>
          <label>汇总模板
            <select value={summaryTemplateId} onChange={(e) => setSummaryTemplateId(e.target.value)}>
              <option value="">系统默认列</option>
              {exportTemplates.filter((item) => item.dataset === 'summary').map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
            </select>
          </label>
          <button type="button" className="secondary" onClick={() => downloadOrderFile(order.id, 'details', `${order.order_no}-details.xlsx`, detailTemplateId).catch((e) => setError(e.message))}>导出明细</button>
          <button type="button" className="secondary" onClick={() => downloadOrderFile(order.id, 'summary', `${order.order_no}-summary.xlsx`, summaryTemplateId, includeSemi).catch((e) => setError(e.message))}>导出汇总</button>
          <Link className="btn secondary" to="/export-templates">维护导出模板</Link>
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
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>行</th>
                {[...new Set(order.lines.flatMap((l) => Object.keys(l.display_fields || {})))].map((key) => <th key={key}>{key}</th>)}
                <th>状态</th>
                <th>失败原因</th>
              </tr>
            </thead>
            <tbody>
              {order.lines.map((l) => {
                const keys = [...new Set(order.lines.flatMap((item) => Object.keys(item.display_fields || {})))]
                return (
                  <tr key={l.id}>
                    <td>{l.line_no}</td>
                    {keys.map((key) => <td key={key}>{fieldText((l.display_fields || {})[key])}</td>)}
                    <td>{LINE_STATUS_LABEL[l.status] || l.status}</td>
                    <td>{l.failure_reason}</td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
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
                <td>{MATERIAL_TYPE_LABEL[s.material_type] || s.material_type}</td>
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

function emptyExportColumn(datasetFields) {
  const first = datasetFields[0] || { key: 'material_code', label: '物料号' }
  return { source_field: first.key, export_header: first.label, constant_value: '', enabled: true, sort_order: 0 }
}

function ExportTemplatesPage() {
  const profile = getProfile()
  const canEdit = profile.role === 'master_data' || profile.role === 'order_clerk'
  const [dataset, setDataset] = useState('summary')
  const [fields, setFields] = useState([])
  const [templates, setTemplates] = useState([])
  const emptyExportForm = { name: '', dataset: 'summary', is_default: false, remark: '', columns: [] }
  const [editingId, setEditingId, clearEditingId, editingRestored] = usePersistedState('exports.editingId', null)
  const [form, setForm, clearForm, formRestored] = usePersistedState('exports.form', emptyExportForm, {
    isBlank: (value) => blankText(value?.name) && blankText(value?.remark) && !value?.is_default,
  })
  const [error, setError] = useState('')
  const [msg, setMsg] = useState('')

  async function load(nextDataset = dataset) {
    const [fieldData, rows] = await Promise.all([
      api.exportTemplates.fields(nextDataset),
      api.exportTemplates.list(),
    ])
    setFields(fieldData.fields || [])
    setTemplates(rows)
    return fieldData
  }

  useEffect(() => {
    load(dataset).then((fieldData) => {
      if (canEdit && !formRestored && !editingRestored) startCreate(fieldData)
    }).catch((e) => setError(e.message))
  }, [dataset])

  function startCreate(fieldData = { fields, defaults: [] }) {
    const defaults = (fieldData.defaults || []).map((col, index) => ({ ...col, sort_order: index + 1 }))
    clearEditingId(null)
    clearForm({
      name: '',
      dataset,
      is_default: false,
      remark: '',
      columns: defaults.length ? defaults : [emptyExportColumn(fieldData.fields || fields)],
    })
  }

  function startEdit(item) {
    setEditingId(item.id)
    setDataset(item.dataset)
    setForm({
      name: item.name,
      dataset: item.dataset,
      is_default: item.is_default,
      remark: item.remark || '',
      columns: (item.columns || []).map((col) => ({ ...col })),
    })
  }

  function updateColumn(index, patch) {
    setForm((prev) => ({
      ...prev,
      columns: prev.columns.map((col, i) => (i === index ? { ...col, ...patch } : col)),
    }))
  }

  function moveColumn(index, offset) {
    setForm((prev) => {
      const next = [...prev.columns]
      const target = index + offset
      if (target < 0 || target >= next.length) return prev
      const current = next[index]
      next[index] = next[target]
      next[target] = current
      return { ...prev, columns: next.map((col, i) => ({ ...col, sort_order: i + 1 })) }
    })
  }

  async function save(e) {
    e.preventDefault()
    setError(''); setMsg('')
    const payload = {
      ...form,
      dataset,
      columns: form.columns.map((col, index) => ({ ...col, sort_order: index + 1 })),
    }
    try {
      if (editingId) await api.exportTemplates.update(editingId, payload)
      else await api.exportTemplates.create(payload)
      setMsg('导出模板已保存，后续导出可直接选用')
      clearEditingId(null)
      await load(dataset)
      startCreate(await api.exportTemplates.fields(dataset))
    } catch (err) { setError(err.message) }
  }

  async function remove(item) {
    if (!window.confirm(`确认删除导出模板 ${item.name}？`)) return
    try {
      await api.exportTemplates.remove(item.id)
      if (editingId === item.id) clearEditingId(null)
      await load(dataset)
    } catch (err) { setError(err.message) }
  }

  return (
    <div>
      <div className="page-head">
        <div>
          <h2>导出模板</h2>
          <p className="muted">把系统字段映射成其他系统需要的列名，保存后可反复使用。也可以增加固定值列，例如仓库编码。</p>
        </div>
      </div>
      <div className="card">
        <div className="row">
          <label>导出类型
            <select value={dataset} onChange={(e) => setDataset(e.target.value)}>
              <option value="summary">需求汇总</option>
              <option value="details">需求明细</option>
            </select>
          </label>
          {canEdit && <button type="button" onClick={() => api.exportTemplates.fields(dataset).then(startCreate).catch((err) => setError(err.message))}>新建模板</button>}
        </div>
        <DraftNotice show={formRestored || editingRestored} onDiscard={() => api.exportTemplates.fields(dataset).then(startCreate).catch((err) => setError(err.message))} />
        {error && <p className="error">{error}</p>}
        {msg && <p className="ok">{msg}</p>}
        <table>
          <thead><tr><th>名称</th><th>类型</th><th>默认</th><th>列数</th><th>说明</th><th></th></tr></thead>
          <tbody>
            {templates.filter((item) => item.dataset === dataset).map((item) => (
              <tr key={item.id}>
                <td>{item.name}</td>
                <td>{item.dataset === 'details' ? '需求明细' : '需求汇总'}</td>
                <td>{item.is_default ? '是' : ''}</td>
                <td>{(item.columns || []).filter((col) => col.enabled).length}</td>
                <td>{item.remark}</td>
                <td>
                  {canEdit && <button type="button" className="edit" onClick={() => startEdit(item)}>编辑</button>}
                  {canEdit && <button type="button" className="danger" onClick={() => remove(item)}>删除</button>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {canEdit && form.columns.length > 0 && (
        <div className="card">
          <h3>{editingId ? '编辑模板' : '新建或调整模板'}</h3>
          <form onSubmit={save}>
            <div className="row">
              <label>模板名称<input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="例如 金蝶入库导入" /></label>
              <label>说明<input value={form.remark} onChange={(e) => setForm({ ...form, remark: e.target.value })} /></label>
              <label>设为默认
                <select value={String(form.is_default)} onChange={(e) => setForm({ ...form, is_default: e.target.value === 'true' })}>
                  <option value="false">否</option>
                  <option value="true">是</option>
                </select>
              </label>
            </div>
            <div className="table-scroll">
              <table>
                <thead><tr><th>启用</th><th>系统字段</th><th>导出列名</th><th>固定值</th><th>顺序</th><th></th></tr></thead>
                <tbody>
                  {form.columns.map((col, index) => (
                    <tr key={index}>
                      <td><input type="checkbox" checked={col.enabled} onChange={(e) => updateColumn(index, { enabled: e.target.checked })} /></td>
                      <td>
                        <select value={col.source_field} onChange={(e) => updateColumn(index, { source_field: e.target.value })}>
                          {fields.map((field) => <option key={field.key} value={field.key}>{field.label}</option>)}
                          <option value="__constant__">固定值</option>
                        </select>
                      </td>
                      <td><input value={col.export_header} onChange={(e) => updateColumn(index, { export_header: e.target.value })} /></td>
                      <td><input value={col.constant_value || ''} onChange={(e) => updateColumn(index, { constant_value: e.target.value })} placeholder={col.source_field === '__constant__' ? '必填固定值' : '可选'} /></td>
                      <td className="nowrap">
                        <button type="button" className="secondary" onClick={() => moveColumn(index, -1)}>上移</button>
                        <button type="button" className="secondary" onClick={() => moveColumn(index, 1)}>下移</button>
                      </td>
                      <td><button type="button" className="danger" onClick={() => setForm({ ...form, columns: form.columns.filter((_, i) => i !== index) })}>删除</button></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="row">
              <button type="button" className="secondary" onClick={() => setForm({ ...form, columns: [...form.columns, emptyExportColumn(fields)] })}>增加一列</button>
              <button type="submit">保存模板</button>
            </div>
          </form>
        </div>
      )}
    </div>
  )
}

function Workspace() {
  const location = useLocation()
  const path = location.pathname
  const active = pageId(path)
  const orderId = path.match(/^\/orders\/(\d+)/)?.[1] || ''
  const [authTick, setAuthTick] = useState(0)
  const [mounted, setMounted] = useState(() => new Set([getToken() ? active : 'home']))

  useEffect(() => {
    setMounted((prev) => {
      if (prev.has(active)) return prev
      const next = new Set(prev)
      next.add(active)
      return next
    })
  }, [active])

  if (!getToken()) {
    if (path !== '/') return <Navigate to="/" replace />
    return <HomePage key={`guest-${authTick}`} onAuthed={() => setAuthTick((n) => n + 1)} />
  }

  return (
    <Shell>
      {mounted.has('home') && <KeepAlive id="home" active={active}><HomePage key={`user-${authTick}`} /></KeepAlive>}
      {mounted.has('orders') && <KeepAlive id="orders" active={active}><OrdersPage /></KeepAlive>}
      {mounted.has('order-detail') && orderId && (
        <KeepAlive id="order-detail" active={active}><OrderDetailPage key={orderId} id={orderId} /></KeepAlive>
      )}
      {mounted.has('materials') && <KeepAlive id="materials" active={active}><MaterialsPage /></KeepAlive>}
      {mounted.has('params') && <KeepAlive id="params" active={active}><ParamsPage /></KeepAlive>}
      {mounted.has('boms') && <KeepAlive id="boms" active={active}><BomsPage /></KeepAlive>}
      {mounted.has('customers') && <KeepAlive id="customers" active={active}><CustomersPage /></KeepAlive>}
      {mounted.has('exports') && <KeepAlive id="exports" active={active}><ExportTemplatesPage /></KeepAlive>}
    </Shell>
  )
}

export default function App() {
  return <Workspace />
}
