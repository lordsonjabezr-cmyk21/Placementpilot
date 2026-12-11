import React, { useEffect, useMemo, useState } from 'react'
import { createRoot } from 'react-dom/client'
import {
  LayoutDashboard,
  FolderInput,
  FileUp,
  CheckSquare,
  ClipboardList,
  Activity,
  CalendarDays,
  Mail,
  UserRound,
  History,
  Settings as SettingsIcon,
  Search,
  Bell,
  CheckCircle2,
  AlertTriangle,
  Clock3,
  ArrowUpRight,
  Sparkles,
  Menu,
  X,
  UploadCloud,
  FileText,
  Download,
  Save,
  RefreshCw,
  CircleHelp,
  ChevronRight,
  ShieldCheck,
  Send,
  Play,
  Layers,
  Trash2,
  Plus,
  Gauge,
  LogOut,
  Lock,
} from 'lucide-react'
import './style.css'

const API = import.meta.env.VITE_API_URL || 'http://localhost:8000'
const nav = [
  ['Dashboard', LayoutDashboard],
  ['Placement Inbox', FolderInput],
  ['Upload & Extraction', FileUp],
  ['Eligibility Analysis', CheckSquare],
  ['Application Tracker', ClipboardList],
  ['Agent Activity & Trace', Activity],
  ['Reminders & Calendar', CalendarDays],
  ['Email Approval Center', Mail],
  ['Student Profile & Memory', UserRound],
  ['Automation History', History],
  ['Settings & Integrations', SettingsIcon],
]

async function request(path, options = {}, apiToken = '', authToken = '', onUnauthorized = null) {
  const headers = { ...(options.headers || {}) }
  if (authToken) headers['Authorization'] = `Bearer ${authToken}`
  if (apiToken) headers['X-API-Key'] = apiToken
  const res = await fetch(`${API}${path}`, { ...options, headers })
  if (res.status === 401 && onUnauthorized) {
    onUnauthorized()
  }
  if (!res.ok) {
    let msg = `Request failed (${res.status})`
    try {
      const d = await res.json()
      msg = d.detail?.message || d.detail || msg
    } catch {}
    throw new Error(typeof msg === 'string' ? msg : JSON.stringify(msg))
  }
  const type = res.headers.get('content-type') || ''
  return type.includes('application/json') ? res.json() : res
}

function downloadFromApi(path, filename, onError, authToken = '', apiToken = '') {
  const headers = {}
  if (authToken) headers['Authorization'] = `Bearer ${authToken}`
  if (apiToken) headers['X-API-Key'] = apiToken
  fetch(`${API}${path}`, { headers })
    .then((res) => {
      if (!res.ok) throw new Error('Download failed')
      return res.blob()
    })
    .then((blob) => {
      const url = URL.createObjectURL(blob)
      const a = document.createElement('a')
      a.href = url
      a.download = filename
      a.click()
      URL.revokeObjectURL(url)
    })
    .catch((e) => onError(e.message))
}

function App() {
  const [page, setPage] = useState('Dashboard')
  const [menu, setMenu] = useState(false)
  const [loading, setLoading] = useState(false)
  const [authReady, setAuthReady] = useState(false)
  const [authMode, setAuthMode] = useState('login')
  const [authForm, setAuthForm] = useState({ name: '', email: '', password: '' })
  const [authError, setAuthError] = useState('')
  const [user, setUser] = useState(null)
  const [authToken, setAuthToken] = useState(() => localStorage.getItem('pp_auth_token') || '')
  const [toast, setToast] = useState('')
  const [apiToken, setApiToken] = useState(() => localStorage.getItem('pp_api_token') || '')
  const [dashboard, setDashboard] = useState(null)
  const [autopilot, setAutopilot] = useState(null)
  const [sysSettings, setSysSettings] = useState(null)
  const [baseline, setBaseline] = useState(null)
  const [benchmark, setBenchmark] = useState(null)
  const [opps, setOpps] = useState([])
  const [selectedOppHistory, setSelectedOppHistory] = useState(null)
  const [reminders, setReminders] = useState([])
  const [emails, setEmails] = useState([])
  const [memories, setMemories] = useState([])
  const [history, setHistory] = useState([])
  const [profile, setProfile] = useState(null)
  const [search, setSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState('All')
  const [notice, setNotice] = useState('')
  const [file, setFile] = useState(null)
  const [result, setResult] = useState(null)
  const [emailEdit, setEmailEdit] = useState(null)
  const [newMemory, setNewMemory] = useState({ memory_type: 'user_decision', key: '', value: '' })

  const flash = (s) => {
    setToast(s)
    setTimeout(() => setToast(''), 4200)
  }

  const clearSessionState = () => {
    localStorage.removeItem('pp_auth_token')
    setAuthToken('')
    setUser(null)
    setDashboard(null)
    setAutopilot(null)
    setSysSettings(null)
    setOpps([])
    setReminders([])
    setEmails([])
    setMemories([])
    setHistory([])
    setProfile(null)
    setResult(null)
    setEmailEdit(null)
  }

  const apiCall = (path, options = {}, tokenOverride = authToken) =>
    request(path, options, apiToken, tokenOverride, () => {
      clearSessionState()
    })

  const refresh = async (tokenOverride = authToken) => {
    if (!tokenOverride && !apiToken) return
    try {
      const [d, a, s, b, bm, o, r, e, m, h, p] = await Promise.all([
        apiCall('/api/dashboard', {}, tokenOverride),
        apiCall('/api/autopilot/status', {}, tokenOverride),
        apiCall('/api/settings', {}, tokenOverride),
        apiCall('/api/baseline', {}, tokenOverride),
        apiCall('/api/benchmark/latest', {}, tokenOverride),
        apiCall('/api/opportunities', {}, tokenOverride),
        apiCall('/api/reminders', {}, tokenOverride),
        apiCall('/api/emails', {}, tokenOverride),
        apiCall('/api/memory', {}, tokenOverride),
        apiCall('/api/history', {}, tokenOverride),
        apiCall('/api/profile', {}, tokenOverride),
      ])
      setDashboard(d)
      setAutopilot(a)
      setSysSettings(s)
      setBaseline(b)
      setBenchmark(bm)
      setOpps(o)
      setReminders(r)
      setEmails(e)
      setMemories(m)
      setHistory(h)
      setProfile(p)
    } catch (err) {
      flash(err.message)
    }
  }

  useEffect(() => {
    ;(async () => {
      try {
        const st = await request('/api/auth/status')
        if (!st.has_users) setAuthMode('register')
        if (authToken) {
          const me = await request('/api/auth/me', {}, apiToken, authToken)
          setUser(me)
          await refresh(authToken)
        }
      } catch {
        clearSessionState()
      } finally {
        setAuthReady(true)
      }
    })()
  }, [])

  const submitAuth = async (ev) => {
    ev.preventDefault()
    setAuthError('')
    setLoading(true)
    try {
      const endpoint = authMode === 'register' ? '/api/auth/register' : '/api/auth/login'
      const body =
        authMode === 'register'
          ? { name: authForm.name, email: authForm.email, password: authForm.password }
          : { email: authForm.email, password: authForm.password }
      const data = await request(endpoint, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      })
      localStorage.setItem('pp_auth_token', data.token)
      setAuthToken(data.token)
      setUser(data.user)
      setAuthForm({ name: '', email: '', password: '' })
      setPage('Dashboard')
      await refresh(data.token)
      flash(authMode === 'register' ? `Welcome to PlacementPilot, ${data.user.name}!` : `Signed in as ${data.user.name}.`)
    } catch (err) {
      setAuthError(err.message)
    } finally {
      setLoading(false)
    }
  }

  const signOut = async () => {
    try {
      if (authToken) {
        await request('/api/auth/logout', { method: 'POST' }, apiToken, authToken)
      }
    } catch {
      // Clear local session even if server token was already expired
    } finally {
      clearSessionState()
      setAuthMode('login')
      flash('Signed out successfully.')
    }
  }

  const processNotice = async () => {
    setLoading(true)
    setResult(null)
    try {
      let data
      if (file) {
        const fd = new FormData()
        fd.append('file', file)
        data = await apiCall('/api/process/upload', { method: 'POST', body: fd })
      } else {
        data = await apiCall('/api/process/text', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ text: notice, source_name: 'Pasted placement notice' }),
        })
      }
      setResult(data)
      await refresh()
      flash('Autopilot workflow completed.')
    } catch (err) {
      flash(err.message)
    } finally {
      setLoading(false)
    }
  }

  const scanInbox = async () => {
    setLoading(true)
    try {
      const res = await apiCall('/api/autopilot/scan', { method: 'POST' })
      await refresh()
      flash(`Inbox scan: ${res.processed} processed, ${res.duplicates_skipped} duplicates skipped, ${res.failed} failed.`)
    } catch (err) {
      flash(err.message)
    } finally {
      setLoading(false)
    }
  }

  const runDemoBatch = async () => {
    setLoading(true)
    try {
      const res = await apiCall('/api/autopilot/demo-batch', { method: 'POST' })
      await refresh()
      flash(`3-notice demo complete: ${res.processed} processed, ${res.duplicates_skipped} duplicate(s) skipped.`)
    } catch (err) {
      flash(err.message)
    } finally {
      setLoading(false)
    }
  }

  const runBenchmark = async () => {
    setLoading(true)
    try {
      const res = await apiCall('/api/benchmark/run', { method: 'POST' })
      setBenchmark({ available: true, ...res })
      await refresh()
      flash(`10-notice benchmark complete in ${res.measured_total_seconds}s.`)
    } catch (err) {
      flash(err.message)
    } finally {
      setLoading(false)
    }
  }

  const saveProfile = async () => {
    setLoading(true)
    try {
      const payload = {
        ...profile,
        active_backlogs: Number(profile.active_backlogs || 0),
        technical_skills: toList(profile.technical_skills),
        preferred_roles: toList(profile.preferred_roles),
        preferred_locations: toList(profile.preferred_locations),
      }
      await apiCall('/api/profile', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) })
      flash('Student profile & preferences saved to memory.')
      await refresh()
    } catch (err) {
      flash(err.message)
    } finally {
      setLoading(false)
    }
  }

  const addMemory = async () => {
    if (!newMemory.key.trim() || !newMemory.value.trim()) return
    try {
      await apiCall('/api/memory', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(newMemory) })
      setNewMemory({ memory_type: 'user_decision', key: '', value: '' })
      await refresh()
      flash('Memory record stored.')
    } catch (err) {
      flash(err.message)
    }
  }

  const deleteMemory = async (id) => {
    try {
      await apiCall(`/api/memory/${id}`, { method: 'DELETE' })
      await refresh()
      flash('Memory record deleted.')
    } catch (err) {
      flash(err.message)
    }
  }

  const updateStatus = async (id, application_status) => {
    try {
      await apiCall(`/api/opportunities/${id}`, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ application_status }) })
      await refresh()
      flash('Application status updated and CSV synced.')
    } catch (err) {
      flash(err.message)
    }
  }

  const editNotes = async (o) => {
    const notes = window.prompt(`Notes for ${o.company} — ${o.role}`, o.notes || '')
    if (notes === null) return
    try {
      await apiCall(`/api/opportunities/${o.id}`, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ notes }) })
      await refresh()
      flash('Tracker notes saved.')
    } catch (err) {
      flash(err.message)
    }
  }

  const loadOppHistory = async (o) => {
    try {
      const events = await apiCall(`/api/opportunities/${o.id}/history`, {})
      setSelectedOppHistory({ company: o.company, role: o.role, events })
    } catch (err) {
      flash(err.message)
    }
  }

  const completeReminder = async (id) => {
    try {
      await apiCall(`/api/reminders/${id}`, { method: 'PATCH' })
      await refresh()
      flash('Reminder marked complete.')
    } catch (err) {
      flash(err.message)
    }
  }

  const saveEmail = async () => {
    if (!emailEdit) return
    try {
      await apiCall(`/api/emails/${emailEdit.id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          recipient_email: emailEdit.recipient_email || '',
          subject: emailEdit.subject,
          body: emailEdit.body,
        }),
      })
      setEmailEdit(null)
      await refresh()
      flash('Draft updated. Previous approval (if any) was invalidated.')
    } catch (err) {
      flash(err.message)
    }
  }

  const approveEmail = async (e) => {
    try {
      await apiCall(`/api/emails/${e.id}/approve`, { method: 'POST' })
      await refresh()
      flash(`Draft #${e.id} v${e.version} approved.`)
    } catch (err) {
      flash(err.message)
    }
  }

  const dispatchEmail = async (e) => {
    if (!window.confirm(`Dispatch approved email #${e.id} v${e.version} (${sysSettings?.smtp_configured ? 'SMTP send' : 'Export .eml'})?`)) return
    setLoading(true)
    try {
      const res = await apiCall(`/api/emails/${e.id}/send`, { method: 'POST' })
      await refresh()
      flash(res.delivery_status === 'SENT' ? `Sent via SMTP to ${res.recipient}.` : `Exported .eml file (not sent externally).`)
    } catch (err) {
      flash(err.message)
    } finally {
      setLoading(false)
    }
  }

  const saveBaseline = async () => {
    if (!baseline) return
    setLoading(true)
    try {
      const updated = await apiCall('/api/baseline', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(baseline) })
      setBaseline(updated)
      await refresh()
      flash('Manual baseline timings saved.')
    } catch (err) {
      flash(err.message)
    } finally {
      setLoading(false)
    }
  }

  const filtered = useMemo(
    () =>
      opps.filter(
        (o) =>
          (!search || `${o.company} ${o.role}`.toLowerCase().includes(search.toLowerCase())) &&
          (statusFilter === 'All' || o.application_status === statusFilter)
      ),
    [opps, search, statusFilter]
  )

  const go = (p) => {
    setPage(p)
    setMenu(false)
  }
  const vm = dashboard?.value_metrics || {}
  const dl = (path, filename) => downloadFromApi(path, filename, flash, authToken, apiToken)

  if (!authReady) {
    return (
      <div className="auth-shell">
        <div className="auth-card">
          <div className="brand-mark"><Sparkles size={20} /></div>
          <h2>Checking session…</h2>
        </div>
      </div>
    )
  }

  if (!user) {
    return (
      <div className="auth-shell">
        <form className="auth-card" onSubmit={submitAuth}>
          <div className="auth-head">
            <div className="brand-mark"><Sparkles size={20} /></div>
            <div>
              <b>PlacementPilot</b>
              <small>AUTONOMOUS PLACEMENT AUTOPILOT</small>
            </div>
          </div>
          <div className="auth-tabs">
            <button type="button" className={authMode === 'login' ? 'active' : ''} onClick={() => { setAuthMode('login'); setAuthError('') }}>
              Sign In
            </button>
            <button type="button" className={authMode === 'register' ? 'active' : ''} onClick={() => { setAuthMode('register'); setAuthError('') }}>
              Create Account
            </button>
          </div>
          <h1>{authMode === 'register' ? 'Create your workspace account' : 'Sign in to PlacementPilot'}</h1>
          <p className="auth-sub">
            {authMode === 'register'
              ? 'Register with PBKDF2-hashed credentials and a revocable server session.'
              : 'Access your placement inbox, eligibility pipeline, calendar, and email approval center.'}
          </p>
          {authError && <div className="safety-banner" style={{ borderColor: '#6d303c', background: '#371d25', color: '#f18a9d', marginBottom: 12 }}><AlertTriangle size={14} /> {authError}</div>}
          {authMode === 'register' && (
            <label>Full name
              <input required minLength={2} value={authForm.name} onChange={(e) => setAuthForm({ ...authForm, name: e.target.value })} placeholder="Alex Kumar" />
            </label>
          )}
          <label>Email address
            <input required type="email" value={authForm.email} onChange={(e) => setAuthForm({ ...authForm, email: e.target.value })} placeholder="alex@college.edu" />
          </label>
          <label>Password {authMode === 'register' && <small>(min 8 characters)</small>}
            <input required type="password" minLength={authMode === 'register' ? 8 : 1} value={authForm.password} onChange={(e) => setAuthForm({ ...authForm, password: e.target.value })} placeholder="••••••••" />
          </label>
          <button className="primary" style={{ width: '100%', marginTop: 6 }} disabled={loading} type="submit">
            <Lock size={15} /> {loading ? 'Please wait…' : authMode === 'register' ? 'Create Account & Enter' : 'Sign In'}
          </button>
        </form>
        {toast && <div className="toast"><AlertTriangle size={16} />{toast}</div>}
      </div>
    )
  }

  return (
    <div className="shell">
      <aside className={`sidebar ${menu ? 'open' : ''}`}>
        <div className="brand">
          <div className="brand-mark">
            <Sparkles size={20} />
          </div>
          <div>
            <b>PlacementPilot</b>
            <small>AUTONOMOUS AGENT</small>
          </div>
          <button className="mobile-close" onClick={() => setMenu(false)}>
            <X />
          </button>
        </div>
        <div className="workspace">
          <span className="workspace-dot" /> {autopilot?.worker?.running ? 'Autopilot Running' : 'Autopilot Standby'}
        </div>
        <div className="nav-label">OPERATIONS</div>
        <div className="nav-scroll">
          {nav.map(([label, Icon]) => (
            <button key={label} className={`nav-item ${page === label ? 'active' : ''}`} onClick={() => go(label)}>
              <Icon size={17} />
              <span>{label}</span>
              {label === 'Placement Inbox' && (autopilot?.pending_inbox_files?.length || 0) > 0 && (
                <i>{autopilot.pending_inbox_files.length}</i>
              )}
              {label === 'Reminders & Calendar' && reminders.filter((r) => !r.completed).length > 0 && (
                <i>{reminders.filter((r) => !r.completed).length}</i>
              )}
              {label === 'Email Approval Center' && (dashboard?.pending_approvals || 0) > 0 && (
                <i>{dashboard.pending_approvals}</i>
              )}
            </button>
          ))}
        </div>
        <div className="sidebar-bottom">
          <div className="secure-card">
            <div className="secure-icon">
              <ShieldCheck size={17} />
            </div>
            <b>Explicit approval boundary</b>
            <p>Tools enforce risk tiers. External email dispatch requires version-bound approval.</p>
          </div>
          <div className="profile-mini">
            <div className="avatar">{(user?.name || 'S')[0].toUpperCase()}</div>
            <div style={{ minWidth: 0 }}>
              <b style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{user?.name}</b>
              <small style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', display: 'block' }}>{user?.email}</small>
            </div>
            <button onClick={signOut} title="Sign out">
              <LogOut size={16} />
            </button>
          </div>
        </div>
      </aside>
      {menu && <div className="scrim" onClick={() => setMenu(false)} />}
      <main className="main">
        <header className="topbar">
          <button className="mobile-menu" onClick={() => setMenu(true)}>
            <Menu />
          </button>
          <div className="crumb">
            PlacementPilot <ChevronRight size={14} /> <b>{page}</b>
          </div>
          <div className="top-actions">
            <span className="system-status">
              <span /> Worker: {autopilot?.worker?.running ? 'Active' : 'Idle'} · Last scan:{' '}
              {autopilot?.worker?.last_inbox_scan_at ? new Date(autopilot.worker.last_inbox_scan_at).toLocaleTimeString() : '—'}
            </span>
            <button className="icon-button" onClick={() => go('Reminders & Calendar')} title="Reminders">
              <Bell size={18} />
            </button>
            <button className="secondary small" onClick={signOut} title="Sign out">
              <LogOut size={13} /> Sign out
            </button>
            <div className="avatar" title={user?.email}>{(user?.name || 'S')[0].toUpperCase()}</div>
          </div>
        </header>

        <div className="content">
          {page === 'Dashboard' && (
            <>
              <div className="page-heading">
                <div>
                  <div className="eyebrow">OBSERVE → UNDERSTAND → PLAN → ACT → VERIFY → REMEMBER → REPORT</div>
                  <h1>Placement Autopilot Dashboard</h1>
                  <p>Real execution metrics across background inbox runs, interactive intake, and human approvals.</p>
                </div>
                <div className="action-cluster">
                  <button className="secondary" disabled={loading} onClick={runDemoBatch}>
                    <Play size={15} /> Run 3-Notice Demo
                  </button>
                  <button className="secondary" disabled={loading} onClick={runBenchmark}>
                    <Gauge size={15} /> Run 10-Notice Benchmark
                  </button>
                  <button className="primary" onClick={() => go('Upload & Extraction')}>
                    <FileUp size={16} /> Process Notice
                  </button>
                </div>
              </div>

              <div className="stats-grid">
                <Stat icon={ClipboardList} label="Total opportunities" value={dashboard?.total_opportunities ?? '—'} hint={`${vm.duplicates_prevented ?? 0} duplicate(s) prevented`} />
                <Stat icon={CheckCircle2} label="Eligible / Verify / Ineligible" value={`${dashboard?.eligible_opportunities ?? 0} / ${dashboard?.needs_verification ?? 0} / ${dashboard?.not_eligible ?? 0}`} hint="Deterministic criteria checks" tone="green" />
                <Stat icon={Clock3} label="Upcoming deadlines (7d)" value={dashboard?.upcoming_deadlines ?? '—'} hint={`${vm.calendar_events_created ?? 0} .ics event(s) written`} tone="amber" />
                <Stat icon={Mail} label="Pending approvals / Applied" value={`${dashboard?.pending_approvals ?? 0} / ${dashboard?.applications_submitted ?? 0}`} hint={`${vm.emails_sent ?? 0} SMTP sent · ${vm.emails_exported ?? 0} .eml exported`} />
              </div>

              <section className="panel proof-panel">
                <div className="panel-head">
                  <div>
                    <h2>Background Worker & Queue</h2>
                    <p>Real-time autonomous daemon status, scan metrics, and pending work.</p>
                  </div>
                  <span className={`status-pill ${autopilot?.worker?.running ? 'success' : 'warning'}`}>
                    {autopilot?.worker?.running ? 'Worker Active' : 'Worker Standby'}
                  </span>
                </div>
                <div className="result-stats proof-stats worker-stats">
                  <div><b>{autopilot?.worker?.last_inbox_scan_at ? new Date(autopilot.worker.last_inbox_scan_at).toLocaleTimeString() : 'Never'}</b><span>Last scan</span></div>
                  <div><b>{autopilot?.worker?.last_files_detected ?? 0}</b><span>Files detected</span></div>
                  <div><b>{autopilot?.worker?.autonomous_processed_count ?? 0}</b><span>Processed OK</span></div>
                  <div><b>{autopilot?.worker?.autonomous_failed_count ?? 0}</b><span>Failed files</span></div>
                  <div><b>{(autopilot?.pending_inbox_files?.length ?? 0) + (dashboard?.pending_approvals ?? 0)}</b><span>Pending work</span></div>
                </div>
              </section>

              <section className="panel proof-panel">
                <div className="panel-head">
                  <div>
                    <h2>Cumulative Measured Metrics vs. Manual Baseline</h2>
                    <p>Measured runtime and artifacts produced by the coordinator (never fabricated).</p>
                  </div>
                  <div className="action-cluster">
                    <button className="secondary small" onClick={() => dl('/api/tracker/export.csv', 'placement_tracker.csv')}>
                      <Download size={14} /> CSV Tracker
                    </button>
                    <button className="secondary small" onClick={() => dl('/api/calendar/feed.ics', 'placementpilot-deadlines.ics')}>
                      <CalendarDays size={14} /> Calendar Feed (.ics)
                    </button>
                  </div>
                </div>
                <div className="result-stats proof-stats">
                  <div><b>{vm.completed_runs ?? 0}</b><span>Completed runs ({vm.autonomous_runs ?? 0} auto)</span></div>
                  <div><b>{vm.files_moved ?? 0}</b><span>Inbox files archived</span></div>
                  <div><b>{vm.reminders_scheduled ?? 0}</b><span>Reminders scheduled</span></div>
                  <div><b>{vm.total_compute_seconds ?? 0}s</b><span>Measured total compute</span></div>
                  <div><b>{vm.manual_reference_minutes ?? 0}m</b><span>Manual baseline ref*</span></div>
                </div>
                <div className="proof-foot">
                  <span>*Manual baseline ({vm.manual_baseline?.total_minutes ?? 8} min/notice) is user-configurable in Settings & Integrations.</span>
                  <span>Failed runs recorded: {vm.failed_runs ?? 0} · Avg notice runtime: {vm.avg_processing_seconds ?? 0}s</span>
                </div>
              </section>

              <div className="dashboard-grid">
                <section className="panel">
                  <div className="panel-head">
                    <div><h2>Upcoming deadlines</h2><p>Canonical deadlines sorted chronologically.</p></div>
                    <button className="text-button" onClick={() => go('Reminders & Calendar')}>Reminders <ArrowUpRight size={14} /></button>
                  </div>
                  {dashboard?.next_deadlines?.length ? (
                    dashboard.next_deadlines.map((o) => (
                      <div className="deadline-row" key={o.id}>
                        <div className="date-tile">
                          <b>{new Date(`${o.deadline}T00:00:00`).getDate()}</b>
                          <small>{new Date(`${o.deadline}T00:00:00`).toLocaleString('en', { month: 'short' })}</small>
                        </div>
                        <div className="deadline-info"><b>{o.company}</b><span>{o.role}</span></div>
                        <span className="deadline-date">{o.deadline}</span>
                      </div>
                    ))
                  ) : (
                    <Empty icon={CalendarDays} title="No upcoming deadlines" body="Process a notice or run the benchmark to populate deadlines." action={() => go('Placement Inbox')} />
                  )}
                </section>
                <section className="panel">
                  <div className="panel-head">
                    <div><h2>Recent agent activity</h2><p>Live execution records from SQLite.</p></div>
                    <button className="text-button" onClick={() => go('Agent Activity & Trace')}>Inspect trace <ArrowUpRight size={14} /></button>
                  </div>
                  {history.slice(0, 5).length ? (
                    history.slice(0, 5).map((h) => (
                      <div className="activity-row" key={h.id}>
                        <div className="activity-icon"><Activity size={16} /></div>
                        <div>
                          <b>{h.source_name}</b>
                          <span>{h.trigger} · {h.decision_summary || `${h.actions?.length || 0} actions`} · {h.duration_seconds}s</span>
                        </div>
                        <span className={`status-pill ${h.status === 'completed' ? 'success' : 'danger'}`}>{h.status}</span>
                      </div>
                    ))
                  ) : (
                    <Empty icon={History} title="No runs yet" body="Execution traces appear here after processing." />
                  )}
                </section>
              </div>
            </>
          )}

          {page === 'Placement Inbox' && (
            <>
              <PageTitle eyebrow="AUTONOMOUS BACKGROUND WATCHER" title="Placement Inbox" desc="Drop PDF, DOCX, TXT, or EML files into the watched folder for automatic claiming, routing, and archival." />
              <section className="panel inbox-bar">
                <div className="inbox-bar-main">
                  <div className="mail-icon"><FolderInput size={18} /></div>
                  <div>
                    <b>Watched Inbox: <code>{autopilot?.inbox_dir || 'data/inbox'}</code></b>
                    <span>
                      Pending: {autopilot?.pending_inbox_files?.length || 0} · Archive: {autopilot?.archive_counts?.eligible || 0} eligible,{' '}
                      {autopilot?.archive_counts?.needs_verification || 0} verify, {autopilot?.archive_counts?.not_eligible || 0} ineligible,{' '}
                      {autopilot?.archive_counts?.duplicates || 0} duplicates, {autopilot?.archive_counts?.failed || 0} failed
                    </span>
                  </div>
                </div>
                <div className="action-cluster">
                  <button className="secondary small" disabled={loading} onClick={scanInbox}><RefreshCw size={14} /> Scan Now</button>
                  <button className="secondary small" disabled={loading} onClick={runDemoBatch}><Play size={14} /> 3-Notice Demo</button>
                  <button className="primary small" disabled={loading} onClick={runBenchmark}><Gauge size={14} /> 10-Notice Benchmark</button>
                </div>
              </section>
              <div className="dashboard-grid">
                <section className="panel">
                  <div className="panel-head"><div><h2>Pending Inbox Queue</h2><p>Files waiting for next scan cycle.</p></div></div>
                  {autopilot?.pending_inbox_files?.length ? (
                    autopilot.pending_inbox_files.map((fn) => <div className="deadline-row" key={fn}><b>{fn}</b></div>)
                  ) : (
                    <Empty icon={FolderInput} title="Inbox queue is clear" body="All dropped files have been processed and archived." />
                  )}
                </section>
                <section className="panel">
                  <div className="panel-head"><div><h2>Recent Notifications</h2><p>Dispatched to DB Notification table & outbox.jsonl.</p></div></div>
                  {autopilot?.recent_notifications?.length ? (
                    autopilot.recent_notifications.slice(0, 6).map((n, i) => (
                      <div className="activity-row" key={n.id || i}>
                        <div className="activity-icon"><Bell size={15} /></div>
                        <div><b>{n.title}</b><span>{n.message}</span></div>
                        <span className={`status-pill ${n.level === 'high' ? 'success' : n.level === 'low' ? 'danger' : 'warning'}`}>{n.level}</span>
                      </div>
                    ))
                  ) : (
                    <Empty icon={Bell} title="No notifications yet" body="Notifications appear when notices or due reminders are processed." />
                  )}
                </section>
              </div>
            </>
          )}

          {page === 'Upload & Extraction' && (
            <>
              <PageTitle eyebrow="INTERACTIVE INTAKE" title="Upload & Extraction" desc="Upload PDF, DOCX, TXT, or EML, or paste raw text. Untrusted content is validated and scanned." />
              <div className="process-grid">
                <section className="panel intake-panel">
                  <div className="panel-head"><div><h2>Notice Input</h2><p>Magic-byte & size validated (max 10 MB)</p></div><span className="step-tag">UNTRUSTED INPUT</span></div>
                  <label className="dropzone">
                    <input type="file" accept=".pdf,.docx,.txt,.eml" onChange={(e) => { setFile(e.target.files[0]); setNotice('') }} />
                    <UploadCloud size={27} />
                    <b>{file ? file.name : 'Drop PDF, DOCX, TXT, or EML here'}</b>
                    <span>{file ? `${(file.size / 1024).toFixed(1)} KB · Ready` : 'Click to browse'}</span>
                  </label>
                  <div className="or-divider"><span>OR PASTE NOTICE TEXT</span></div>
                  <textarea value={notice} onChange={(e) => { setNotice(e.target.value); setFile(null) }} placeholder={'Company: Example Technologies\nJob Role: Graduate Engineer\nMinimum CGPA: 7.0\nBacklogs Allowed: 0\n...'} rows="9" />
                  <div className="form-foot">
                    <span><CircleHelp size={14} /> Contradictions, SSRF URLs & prompt injections are flagged.</span>
                    <button className="primary" disabled={loading || (!file && notice.trim().length < 20)} onClick={processNotice}>
                      {loading ? <RefreshCw className="spin" size={16} /> : <Sparkles size={16} />} {loading ? 'Executing…' : 'Run Autopilot'}
                    </button>
                  </div>
                </section>
                <section className="panel flow-panel">
                  <div className="panel-head"><div><h2>Pipeline Stages</h2><p>Shared validated coordinator.</p></div></div>
                  <div className="flow-list">
                    {[
                      ['01', 'Normalize & hash', 'Validate file magic bytes, extract text, compute SHA-256.'],
                      ['02', 'Extract & sanitize', 'Parse fields + backlog rules + contradictions + SSRF check.'],
                      ['03', 'Recall memory & evaluate', 'Deterministic eligibility + evidence completeness + skill gaps.'],
                      ['04', 'Plan & execute tools', 'Typed ToolRegistry enforces permissions & logs executions.'],
                      ['05', 'Approval boundary', 'Drafts stop at AWAITING_APPROVAL until you approve.'],
                    ].map(([n, t, d]) => (
                      <div className="flow-step" key={n}><div>{n}</div><section><b>{t}</b><span>{d}</span></section></div>
                    ))}
                  </div>
                </section>
              </div>
              {result && (
                <section className="panel result-panel">
                  <div className="result-title">
                    <div>
                      <span className="eyebrow">RUN #{result.report.run_id} · PLANNER: {result.report.metrics.planner_mode}</span>
                      <h2>{result.opportunity.company} — {result.opportunity.role}</h2>
                    </div>
                    <span className={`status-pill ${result.opportunity.eligibility_status === 'Eligible' ? 'success' : result.opportunity.eligibility_status === 'Not eligible' ? 'danger' : 'warning'}`}>{result.opportunity.eligibility_status}</span>
                  </div>
                  <div className="result-stats">
                    <div><b>{result.opportunity.match_score}%</b><span>Match score</span></div>
                    <div><b>{Math.round((result.opportunity.evidence_completeness || 0) * 100)}%</b><span>Evidence completeness</span></div>
                    <div><b>{result.report.metrics.calendar_created || 0}</b><span>.ics written</span></div>
                    <div><b>{result.report.metrics.reminders_generated}</b><span>Reminders</span></div>
                    <div><b>{result.report.processing_seconds}s</b><span>Measured runtime</span></div>
                  </div>
                  {result.report.safety_flags?.length > 0 && (
                    <div className="safety-banner"><ShieldCheck size={14} /> {result.report.safety_flags.join(' | ')}</div>
                  )}
                  <div className="routing-grid" style={{ marginTop: 12 }}>
                    <div className="routing-card"><b>Extracted Criteria</b><span>Batch: {result.opportunity.graduation_batch ?? '—'} · Min CGPA: {result.opportunity.minimum_cgpa ?? '—'} · Backlogs: {result.opportunity.backlog_restriction ?? '—'}</span></div>
                    <div className="routing-card"><b>Routing & Contact</b><span>Recruiter: {result.opportunity.recruiter_email || 'Unspecified'} · Location: {result.opportunity.location || 'Unspecified'}</span></div>
                    <div className="routing-card"><b>Contradictions</b><span>{result.opportunity.contradictions?.length ? result.opportunity.contradictions.join(' | ') : 'None detected'}</span></div>
                  </div>
                  <div className="report-actions">
                    {result.report.actions.map((a, i) => <div key={i}><CheckCircle2 size={15} />{a}</div>)}
                  </div>
                </section>
              )}
            </>
          )}

          {page === 'Eligibility Analysis' && (
            <>
              <PageTitle eyebrow="DETERMINISTIC REASONING" title="Eligibility Analysis" desc="Explainable criteria breakdown, backlog checks, skill gaps, evidence completeness, and source snippets." />
              {opps.length ? opps.map((o) => (
                <section className="panel email-card" key={o.id}>
                  <div className="email-card-head">
                    <div><b>{o.company} · {o.role}</b><span>Match {o.match_score}% · Evidence completeness {Math.round((o.evidence_completeness || 0) * 100)}% · Route: {o.routed_bucket}</span></div>
                    <span className={`status-pill ${o.eligibility_status === 'Eligible' ? 'success' : o.eligibility_status === 'Not eligible' ? 'danger' : 'warning'}`}>{o.eligibility_status}</span>
                  </div>
                  <div className="routing-grid" style={{ marginTop: 12 }}>
                    <div className="routing-card"><b>Matched Criteria</b><span>{o.matched_criteria?.length ? o.matched_criteria.join(' | ') : 'None'}</span></div>
                    <div className="routing-card"><b>Failed Criteria</b><span style={{ color: '#f18a9d' }}>{o.failed_criteria?.length ? o.failed_criteria.join(' | ') : 'None'}</span></div>
                    <div className="routing-card"><b>Missing / Contradictory</b><span style={{ color: '#f0bd6b' }}>{(o.missing_criteria || []).concat(o.contradictions || []).join(' | ') || 'None'}</span></div>
                    <div className="routing-card"><b>Skill Gaps</b><span>{o.skill_gaps?.length ? o.skill_gaps.join(', ') : 'All matched'}</span></div>
                  </div>
                  {o.source_references?.length > 0 && (
                    <div className="proof-foot" style={{ marginTop: 10 }}>
                      <span>Source evidence: {o.source_references.slice(0, 3).join(' · ')}</span>
                    </div>
                  )}
                </section>
              )) : <section className="panel"><Empty icon={CheckSquare} title="No analyses yet" body="Process a notice to inspect deterministic eligibility details." action={() => go('Upload & Extraction')} /></section>}
            </>
          )}

          {page === 'Application Tracker' && (
            <>
              <PageTitle eyebrow="CANONICAL PIPELINE" title="Application Tracker" desc="SQLite canonical records synchronized to placement_tracker.csv." />
              <section className="panel">
                <div className="tracker-tools">
                  <div className="searchbox"><Search size={17} /><input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search company or role" /></div>
                  <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
                    <option>All</option>
                    {['New', 'Eligible', 'Applied', 'Assessment Pending', 'Interview', 'Selected', 'Rejected', 'Deadline Missed'].map((x) => <option key={x}>{x}</option>)}
                  </select>
                  <button className="secondary" onClick={() => dl('/api/tracker/export.csv', 'placement_tracker.csv')}><Download size={15} /> CSV</button>
                  <button className="secondary" onClick={refresh}><RefreshCw size={15} /> Refresh</button>
                </div>
                <div className="table-wrap">
                  <table>
                    <thead><tr><th>COMPANY / ROLE</th><th>ELIGIBILITY</th><th>MATCH / GAPS</th><th>DEADLINE</th><th>STATUS</th><th>ACTIONS</th><th>LINK</th></tr></thead>
                    <tbody>
                      {filtered.map((o) => (
                        <tr key={o.id}>
                          <td><b>{o.company}</b><span>{o.role}</span></td>
                          <td><span className={`status-pill ${o.eligibility_status === 'Eligible' ? 'success' : o.eligibility_status === 'Not eligible' ? 'danger' : 'warning'}`}>{o.eligibility_status}</span></td>
                          <td><b>{o.match_score}%</b><span>{o.skill_gaps?.length ? `Missing: ${o.skill_gaps.join(', ')}` : 'Aligned'}</span></td>
                          <td>{o.deadline || 'Unspecified'}</td>
                          <td>
                            <select className="status-select" value={o.application_status} onChange={(e) => updateStatus(o.id, e.target.value)}>
                              {['New', 'Eligible', 'Applied', 'Assessment Pending', 'Interview', 'Selected', 'Rejected', 'Deadline Missed'].map((x) => <option key={x}>{x}</option>)}
                            </select>
                          </td>
                          <td>
                            <button className="text-button" onClick={() => editNotes(o)}>Notes</button> ·{' '}
                            <button className="text-button" onClick={() => loadOppHistory(o)}>History</button>
                          </td>
                          <td>{o.application_url ? <a href={o.application_url} target="_blank" rel="noreferrer">Open <ArrowUpRight size={13} /></a> : '—'}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  {!filtered.length && <Empty icon={ClipboardList} title="No matching opportunities" body="Process notices or run the demo batch." action={() => go('Placement Inbox')} />}
                </div>
              </section>
              {selectedOppHistory && (
                <section className="panel result-panel">
                  <div className="panel-head">
                    <div><h2>History: {selectedOppHistory.company} · {selectedOppHistory.role}</h2></div>
                    <button className="secondary small" onClick={() => setSelectedOppHistory(null)}>Close</button>
                  </div>
                  {selectedOppHistory.events.map((ev) => (
                    <div className="activity-row" key={ev.id}>
                      <div className="activity-icon"><History size={15} /></div>
                      <div><b>{ev.event_type}</b><span>{ev.details} · {new Date(ev.created_at).toLocaleString()}</span></div>
                      <span className="status-pill success">{ev.actor}</span>
                    </div>
                  ))}
                </section>
              )}
            </>
          )}

          {page === 'Agent Activity & Trace' && (
            <>
              <PageTitle eyebrow="EXECUTION INSPECTOR" title="Agent Activity & Execution Trace" desc="Inspect observations, understanding, decisions, planned steps, tool results, failures, and approval gates." />
              {history.length ? history.map((h) => {
                const requiresApproval = (h.plan || []).some((p) => p.tool === 'prepare_email_draft' || p.tool === 'send_external_email')
                return (
                <section className="panel email-card" key={h.id}>
                  <div className="email-card-head">
                    <div><b>Run #{h.id} · {h.source_name}</b><span>{h.trigger} · Planner: {h.metrics?.planner_mode || 'n/a'} · {h.duration_seconds}s</span></div>
                    <div className="action-cluster">
                      <span className={`status-pill ${requiresApproval ? 'warning' : 'success'}`}>
                        {requiresApproval ? 'Approval Required (Email)' : 'Autonomous Local Actions'}
                      </span>
                      <span className={`status-pill ${h.status === 'completed' ? 'success' : 'danger'}`}>{h.status}</span>
                    </div>
                  </div>
                  <div className="routing-grid" style={{ marginTop: 12 }}>
                    <div className="routing-card"><b>1. Observed</b><span>{h.observed_summary || '—'}</span></div>
                    <div className="routing-card"><b>2. Understood</b><span>{h.understood_summary || '—'}</span></div>
                    <div className="routing-card"><b>3. Decided</b><span>{h.decision_summary || '—'}</span></div>
                  </div>
                  {h.plan?.length > 0 && (
                    <div className="subblock">
                      <h3>4. Execution Plan ({h.plan.length} steps)</h3>
                      <div className="tool-pills">
                        {h.plan.map((st, i) => (
                          <span key={i} className="tool-pill"><b>#{st.step} {st.tool}</b> [{st.risk_tier}] — {st.rationale}</span>
                        ))}
                      </div>
                    </div>
                  )}
                  {h.routing_decisions?.length > 0 && (
                    <div className="subblock">
                      <h3>5. Routing Decisions</h3>
                      <div className="routing-grid">
                        {h.routing_decisions.map((rd, i) => (
                          <div className="routing-card" key={i}><b>{rd.artifact}</b><span>To: {rd.recipient}</span><small>{rd.destination} · {rd.reason}</small></div>
                        ))}
                      </div>
                    </div>
                  )}
                  {h.tool_calls?.length > 0 && (
                    <div className="subblock">
                      <h3>6. Tool Invocations & Results</h3>
                      <div className="tool-pills">
                        {h.tool_calls.map((tc, i) => (
                          <span key={i} className={`tool-pill ${tc.status}`}><Layers size={12} /> <b>{tc.tool}</b> [{tc.risk_tier}] · {tc.status} ({tc.duration_ms}ms) → {tc.summary}</span>
                        ))}
                      </div>
                    </div>
                  )}
                  {h.failures?.length > 0 && <div className="safety-banner" style={{ borderColor: '#6d303c', background: '#371d25', color: '#f18a9d' }}><AlertTriangle size={14} /> Failures: {h.failures.join(' | ')}</div>}
                  {h.safety_flags?.length > 0 && <div className="safety-banner"><ShieldCheck size={14} /> {h.safety_flags.join(' | ')}</div>}
                </section>
                )
              }) : <section className="panel"><Empty icon={Activity} title="No execution traces" body="Run a workflow to inspect full step-by-step traces." /></section>}
            </>
          )}

          {page === 'Reminders & Calendar' && (
            <>
              <PageTitle eyebrow="DEADLINE MANAGEMENT" title="Reminders & Calendar" desc="Persistent reminders with retry tracking plus RFC 5545 .ics calendar generation." />
              <div className="reminder-banner">
                <CalendarDays size={20} />
                <div><b>Combined Calendar Feed</b><p>Export all Eligible & Verify deadlines into Google Calendar, Outlook, or Apple Calendar.</p></div>
                <button className="secondary small" onClick={() => dl('/api/calendar/feed.ics', 'placementpilot-deadlines.ics')}><Download size={14} /> Full Feed (.ics)</button>
              </div>
              <section className="panel">
                <div className="panel-head"><div><h2>Scheduled Reminders</h2></div><span className="count-label">{reminders.length} total</span></div>
                {reminders.length ? reminders.map((r) => (
                  <div className="reminder-row" key={r.id}>
                    <div className="reminder-symbol"><Bell size={17} /></div>
                    <div className="reminder-main"><b>{r.company} · {r.role}</b><span>{r.label} {r.notified ? '· Notified' : ''} {r.retry_count ? `· Retries: ${r.retry_count}` : ''}</span></div>
                    <div className="reminder-date">{r.remind_on}</div>
                    <span className={`status-pill ${r.completed ? 'success' : 'warning'}`}>{r.completed ? 'Completed' : 'Pending'}</span>
                    {!r.completed && <button className="secondary small" onClick={() => completeReminder(r.id)}><CheckCircle2 size={14} /> Done</button>}
                    {r.deadline && <button className="secondary small" onClick={() => dl(`/api/opportunities/${r.opportunity_id}/calendar`, `placement-${r.opportunity_id}.ics`)}><Download size={14} /> .ics</button>}
                  </div>
                )) : <Empty icon={CalendarDays} title="No reminders" body="Process an Eligible or Verify notice with a deadline." />}
              </section>
            </>
          )}

          {page === 'Email Approval Center' && (
            <>
              <PageTitle eyebrow="HUMAN APPROVAL GATE" title="Email Approval Center" desc="State machine: AWAITING_APPROVAL → APPROVED → SENT (SMTP) or EXPORTED (.eml). Editing invalidates approval." />
              {emailEdit ? (
                <section className="panel editor-panel">
                  <div className="panel-head"><div><h2>Edit Draft #{emailEdit.id} (v{emailEdit.version})</h2><p>Saving increments version and revokes any prior approval.</p></div><button className="secondary" onClick={() => setEmailEdit(null)}>Cancel</button></div>
                  <label>Recipient email<input value={emailEdit.recipient_email || ''} onChange={(e) => setEmailEdit({ ...emailEdit, recipient_email: e.target.value })} /></label>
                  <label>Subject<input value={emailEdit.subject} onChange={(e) => setEmailEdit({ ...emailEdit, subject: e.target.value })} /></label>
                  <label>Message<textarea rows="12" value={emailEdit.body} onChange={(e) => setEmailEdit({ ...emailEdit, body: e.target.value })} /></label>
                  <button className="primary" onClick={saveEmail}><Save size={16} /> Save New Version</button>
                </section>
              ) : emails.length ? emails.map((e) => (
                <section className="panel email-card" key={e.id}>
                  <div className="email-card-head">
                    <div className="mail-icon"><Mail size={18} /></div>
                    <div><b>{e.company} · {e.role}</b><span>To: {e.recipient_email || 'Add recruiter email'} · Draft #{e.id} v{e.version}</span></div>
                    <span className={`status-pill state-${(e.delivery_status || 'AWAITING_APPROVAL').toLowerCase()}`}>{emailStateLabel(e.delivery_status)}</span>
                  </div>
                  <div className="email-subject"><small>SUBJECT</small><b>{e.subject}</b></div>
                  <pre>{e.body}</pre>
                  {e.approvals?.length > 0 && (
                    <div className="proof-foot" style={{ marginBottom: 10 }}>
                      <span>Approval log: {e.approvals.map((a) => `v${a.draft_version} ${a.decision}${a.invalidated_at ? ' (revoked on edit)' : ''}`).join(' · ')}</span>
                    </div>
                  )}
                  {e.last_error && <div className="safety-banner"><AlertTriangle size={14} /> {e.last_error}</div>}
                  <div className="email-actions">
                    {!['SENT', 'EXPORTED', 'SENDING'].includes(e.delivery_status) && <button className="secondary" onClick={() => setEmailEdit(e)}><FileText size={15} /> Edit</button>}
                    {['DRAFT', 'AWAITING_APPROVAL', 'FAILED'].includes(e.delivery_status) && <button className="secondary" onClick={() => approveEmail(e)}><CheckCircle2 size={15} /> {e.delivery_status === 'FAILED' ? `Re-approve v${e.version}` : `Approve v${e.version}`}</button>}
                    {e.delivery_status === 'APPROVED' && (
                      <button className="primary" disabled={loading} onClick={() => dispatchEmail(e)}>
                        <Send size={15} /> {sysSettings?.smtp_configured ? 'Send via SMTP' : 'Export .eml (SMTP off)'}
                      </button>
                    )}
                    {e.delivery_status === 'EXPORTED' && (
                      <button className="secondary" onClick={() => dl(`/api/emails/${e.id}/eml`, `draft-${e.id}.eml`)}>
                        <Download size={15} /> Download .eml
                      </button>
                    )}
                  </div>
                </section>
              )) : <section className="panel"><Empty icon={Mail} title="No drafts awaiting review" body="Process Eligible or Verify notices to generate drafts." /></section>}
            </>
          )}

          {page === 'Student Profile & Memory' && profile && (
            <>
              <PageTitle eyebrow="LONG-TERM MEMORY" title="Student Profile & Memory Store" desc="Manage your academic criteria, backlogs, skills, preferences, and inspectable MemoryRecords." />
              <section className="panel profile-form" style={{ marginBottom: 18 }}>
                <div className="form-grid">
                  <Field label="Degree" value={profile.degree} onChange={(v) => setProfile({ ...profile, degree: v })} placeholder="B.Tech" />
                  <Field label="Department" value={profile.department} onChange={(v) => setProfile({ ...profile, department: v })} placeholder="Information Technology" />
                  <Field label="Graduation year" value={profile.graduation_year ?? ''} onChange={(v) => setProfile({ ...profile, graduation_year: v ? Number(v) : null })} placeholder="2027" type="number" />
                  <Field label="CGPA (out of 10)" value={profile.cgpa ?? ''} onChange={(v) => setProfile({ ...profile, cgpa: v === '' ? null : Number(v) })} placeholder="8.0" type="number" />
                  <Field label="Active backlogs" value={profile.active_backlogs ?? 0} onChange={(v) => setProfile({ ...profile, active_backlogs: v === '' ? 0 : Number(v) })} placeholder="0" type="number" />
                  <Field label="Technical skills" value={listToString(profile.technical_skills)} onChange={(v) => setProfile({ ...profile, technical_skills: v })} placeholder="Python, Java, SQL, Linux" />
                  <Field label="Preferred roles" value={listToString(profile.preferred_roles)} onChange={(v) => setProfile({ ...profile, preferred_roles: v })} placeholder="Software Engineer, AppSec" />
                  <Field label="Preferred locations" value={listToString(profile.preferred_locations)} onChange={(v) => setProfile({ ...profile, preferred_locations: v })} placeholder="Chennai, Bengaluru" />
                </div>
                <button className="primary" disabled={loading} onClick={saveProfile}><Save size={16} /> Save Profile</button>
              </section>

              <section className="panel">
                <div className="panel-head"><div><h2>Persistent Memory Records ({memories.length})</h2><p>Stored facts, company history, skill insights, and user decisions.</p></div></div>
                <div className="tracker-tools">
                  <select value={newMemory.memory_type} onChange={(e) => setNewMemory({ ...newMemory, memory_type: e.target.value })}>
                    <option value="user_decision">user_decision</option>
                    <option value="preference">preference</option>
                    <option value="skill_insight">skill_insight</option>
                  </select>
                  <div className="searchbox"><input value={newMemory.key} onChange={(e) => setNewMemory({ ...newMemory, key: e.target.value })} placeholder="Memory key (e.g. target_company:northstar)" /></div>
                  <div className="searchbox"><input value={newMemory.value} onChange={(e) => setNewMemory({ ...newMemory, value: e.target.value })} placeholder="Value / decision note" /></div>
                  <button className="secondary" onClick={addMemory}><Plus size={15} /> Add Memory</button>
                </div>
                {memories.map((m) => (
                  <div className="reminder-row" key={m.id}>
                    <div className="reminder-main">
                      <b>[{m.memory_type}] {m.key}</b>
                      <span>{m.value} · Provenance: {m.provenance}</span>
                    </div>
                    <button className="secondary small" onClick={() => deleteMemory(m.id)}><Trash2 size={13} /></button>
                  </div>
                ))}
              </section>
            </>
          )}

          {page === 'Automation History' && (
            <>
              <PageTitle eyebrow="AUDIT LOG" title="Automation History" desc="Complete record of autonomous inbox scans, manual runs, retries, and failures." />
              <section className="panel">
                <div className="panel-head"><div><h2>Workflow Executions ({history.length})</h2></div><button className="secondary" onClick={refresh}><RefreshCw size={15} /> Refresh</button></div>
                {history.length ? history.map((h) => (
                  <div className="history-card" key={h.id}>
                    <div className="history-top">
                      <div><b>Run #{h.id} · {h.source_name}</b><span>{h.trigger} · {new Date(h.created_at).toLocaleString()} · {h.duration_seconds}s</span></div>
                      <span className={`status-pill ${h.status === 'completed' ? 'success' : 'danger'}`}>{h.status}</span>
                    </div>
                    <div className="history-metrics">
                      {h.actions.map((a, i) => <span key={i}><CheckCircle2 size={14} />{a}</span>)}
                      {h.failures.map((f, i) => <span className="failure" key={`f${i}`}><AlertTriangle size={14} />{f}</span>)}
                    </div>
                  </div>
                )) : <Empty icon={History} title="No history yet" body="Runs are logged automatically." />}
              </section>
            </>
          )}

          {page === 'Settings & Integrations' && (
            <>
              <PageTitle eyebrow="CONFIGURATION & BENCHMARK" title="Settings & Integrations" desc="Sanitized runtime status, manual baseline calibration, and 10-notice benchmark results." />
              <div className="dashboard-grid" style={{ marginBottom: 16 }}>
                <section className="panel">
                  <div className="panel-head"><div><h2>Runtime & Integrations</h2><p>Secrets remain strictly on the backend.</p></div></div>
                  <div className="routing-grid">
                    <div className="routing-card"><b>LLM Mode</b><span>{sysSettings?.llm_provider} ({sysSettings?.active_model})</span></div>
                    <div className="routing-card"><b>SMTP Outbound</b><span>{sysSettings?.smtp_configured ? 'Configured' : 'Off (.eml export mode)'}</span></div>
                    <div className="routing-card"><b>IMAP Poller</b><span>{sysSettings?.imap_configured ? 'Configured (TLS)' : 'Off (Filesystem inbox active)'}</span></div>
                    <div className="routing-card"><b>API Auth</b><span>{sysSettings?.auth_enabled ? 'Enabled' : 'Local demo mode'}</span></div>
                  </div>
                  <div className="editor-panel" style={{ marginTop: 14 }}>
                    <label>Optional API Token (saved locally in browser if backend auth enabled)
                      <input type="password" value={apiToken} onChange={(e) => { setApiToken(e.target.value); localStorage.setItem('pp_api_token', e.target.value) }} placeholder="X-API-Key token" />
                    </label>
                  </div>
                </section>

                <section className="panel">
                  <div className="panel-head"><div><h2>Manual Baseline Calibration</h2><p>User-entered minutes per notice for before/after comparison.</p></div></div>
                  {baseline && (
                    <div className="form-grid">
                      <Field label="Read (min)" type="number" value={baseline.read_minutes} onChange={(v) => setBaseline({ ...baseline, read_minutes: Number(v) })} />
                      <Field label="Extract (min)" type="number" value={baseline.extract_minutes} onChange={(v) => setBaseline({ ...baseline, extract_minutes: Number(v) })} />
                      <Field label="Eligibility (min)" type="number" value={baseline.eligibility_minutes} onChange={(v) => setBaseline({ ...baseline, eligibility_minutes: Number(v) })} />
                      <Field label="Tracker (min)" type="number" value={baseline.tracker_minutes} onChange={(v) => setBaseline({ ...baseline, tracker_minutes: Number(v) })} />
                      <Field label="Reminders (min)" type="number" value={baseline.reminder_minutes} onChange={(v) => setBaseline({ ...baseline, reminder_minutes: Number(v) })} />
                      <Field label="Email draft (min)" type="number" value={baseline.email_minutes} onChange={(v) => setBaseline({ ...baseline, email_minutes: Number(v) })} />
                    </div>
                  )}
                  <button className="primary" disabled={loading} onClick={saveBaseline}><Save size={15} /> Save Baseline</button>
                </section>
              </div>

              <section className="panel">
                <div className="panel-head">
                  <div><h2>10-Notice Benchmark Report</h2><p>Deterministic repeatable test across Eligible, Verify, Ineligible, Duplicate, Malformed, Injection, and SSRF cases.</p></div>
                  <button className="primary small" disabled={loading} onClick={runBenchmark}><Gauge size={14} /> Run 10-Notice Benchmark</button>
                </div>
                {benchmark?.available ? (
                  <div className="result-stats">
                    <div><b>{benchmark.processed_success}/{benchmark.total_staged}</b><span>Processed OK</span></div>
                    <div><b>{benchmark.duplicates_skipped}</b><span>Duplicates skipped</span></div>
                    <div><b>{benchmark.malformed_quarantined}</b><span>Malformed quarantined</span></div>
                    <div><b>{benchmark.safety_flags_triggered}</b><span>Safety flags caught</span></div>
                    <div><b>{benchmark.measured_total_seconds}s</b><span>Measured batch time</span></div>
                  </div>
                ) : (
                  <Empty icon={Gauge} title="No benchmark report yet" body="Click Run 10-Notice Benchmark to generate benchmark_report.json." />
                )}
              </section>
            </>
          )}
        </div>
      </main>
      {toast && <div className="toast"><AlertTriangle size={16} />{toast}</div>}
    </div>
  )
}

function Stat({ icon: Icon, label, value, hint, tone }) {
  return <div className="stat-card"><div className={`stat-icon ${tone || ''}`}><Icon size={18} /></div><span>{label}</span><b>{value}</b><small>{hint}</small></div>
}
function PageTitle({ eyebrow, title, desc }) {
  return <div className="page-heading compact"><div><div className="eyebrow">{eyebrow}</div><h1>{title}</h1><p>{desc}</p></div></div>
}
function Empty({ icon: Icon, title, body, action }) {
  return <div className="empty"><div><Icon size={22} /></div><b>{title}</b><p>{body}</p>{action && <button className="text-button" onClick={action}>Get started <ArrowUpRight size={14} /></button>}</div>
}
function Field({ label, value, onChange, placeholder, type = 'text' }) {
  return <label>{label}<input type={type} value={value} placeholder={placeholder} onChange={(e) => onChange(e.target.value)} /></label>
}
function listToString(v) {
  return Array.isArray(v) ? v.join(', ') : v || ''
}
function emailStateLabel(status) {
  return {
    DRAFT: 'Draft',
    AWAITING_APPROVAL: 'Awaiting approval',
    APPROVED: 'Approved',
    SENDING: 'Sending…',
    SENT: 'Sent (SMTP)',
    FAILED: 'Failed',
    EXPORTED: 'Exported (.eml)',
  }[status] || status
}
function toList(v) {
  return Array.isArray(v) ? v : String(v || '').split(',').map((x) => x.trim()).filter(Boolean)
}

createRoot(document.getElementById('root')).render(<App />)
