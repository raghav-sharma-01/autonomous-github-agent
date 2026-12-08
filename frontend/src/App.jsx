import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  Activity, AlertCircle, ArrowDownRight, ArrowRight, ArrowUpRight, Bell, BookOpen,
  Check, CheckCheck, ChevronDown, CircleHelp, Clock3, Code2, Command, ExternalLink,
  FileCode2, Github, GitPullRequest, LayoutDashboard, ListFilter, LoaderCircle,
  LockKeyhole, Menu, MoreHorizontal, RefreshCw, Search, Settings2, ShieldCheck,
  Sparkles, Workflow, X,
} from 'lucide-react';
import {
  Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis,
} from 'recharts';
import { api } from './api.js';

const NAV = [
  { id: 'overview', label: 'Overview', icon: LayoutDashboard, group: 'Workspace' },
  { id: 'issues', label: 'Issues', icon: Code2, group: 'Workspace' },
  { id: 'activity', label: 'Agent activity', icon: Activity, group: 'Workspace' },
  { id: 'approvals', label: 'Plan approvals', icon: CheckCheck, group: 'Workspace' },
  { id: 'connections', label: 'Connections', icon: Github, group: 'Manage' },
  { id: 'settings', label: 'Settings', icon: Settings2, group: 'Manage' },
];

const initialData = { health: null, github: null, agent: null, issues: [], executions: [], repositories: [], errors: {} };

function dateLabel(value, options = { month: 'short', day: 'numeric' }) {
  if (!value) return '—';
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? '—' : date.toLocaleDateString(undefined, options);
}

function timeAgo(value) {
  if (!value) return 'Not run yet';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '—';
  const seconds = Math.max(0, Math.floor((Date.now() - date.getTime()) / 1000));
  if (seconds < 60) return 'Just now';
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)}h ago`;
  return `${Math.floor(seconds / 86400)}d ago`;
}

function statusTone(status) {
  if (['plan_approved', 'completed', 'passed', 'ok'].includes(status)) return 'green';
  if (['awaiting_plan_approval', 'queued', 'running', 'analyzing', 'awaiting_approval'].includes(status)) return 'amber';
  if (['failed', 'rejected', 'needs_human', 'degraded'].includes(status)) return 'red';
  return 'slate';
}

function humanStatus(value) {
  return (value || 'unknown').replaceAll('_', ' ');
}

function Badge({ children, tone = 'slate', dot = false }) {
  return <span className={`badge badge-${tone}`}>{dot && <i />}{children}</span>;
}

function IconButton({ title, onClick, children, disabled = false, className = '' }) {
  return <button title={title} aria-label={title} disabled={disabled} onClick={onClick} className={`icon-button ${className}`}>{children}</button>;
}

function Panel({ title, subtitle, action, children, className = '' }) {
  return <section className={`panel ${className}`}>
    {(title || action) && <div className="panel-heading">
      <div>{title && <h2>{title}</h2>}{subtitle && <p>{subtitle}</p>}</div>{action}
    </div>}
    {children}
  </section>;
}

function EmptyState({ icon: Icon = CircleHelp, title, body, action }) {
  return <div className="empty-state">
    <div className="empty-icon"><Icon size={19} /></div>
    <h3>{title}</h3><p>{body}</p>{action}
  </div>;
}

function SectionTitle({ eyebrow, title, description, action, githubArtwork = false }) {
  return <div className="section-title">
    <div><div className="eyebrow">{eyebrow}</div><h1>{title}</h1><p>{description}</p></div>
    {action && <div className="section-action">{action}</div>}
    {githubArtwork && <div className="hero-art" aria-hidden="true"><div className="hero-orbit orbit-one" /><div className="hero-orbit orbit-two" /><div className="hero-glow" /><div className="hero-github-mark"><Github size={39} strokeWidth={1.5} /></div><span className="hero-spark spark-one" /><span className="hero-spark spark-two" /><span className="hero-spark spark-three" /></div>}
  </div>;
}

function IssueTable({ issues, onSelect, compact = false }) {
  if (!issues.length) return <EmptyState icon={Code2} title="No issues found" body="The selected repositories don’t have any discovered open issues yet. Run discovery to check GitHub." />;
  return <div className="table-wrap"><table>
    <thead><tr><th>Issue</th><th>Repository</th><th>Labels</th><th>Status</th><th>Created</th>{!compact && <th />}</tr></thead>
    <tbody>{issues.map(issue => <tr key={issue.id} onClick={() => onSelect?.(issue)} className={onSelect ? 'clickable-row' : ''}>
      <td><div className="issue-title"><span className="issue-number">#{issue.number}</span><strong>{issue.title}</strong></div></td>
      <td><span className="repo-cell"><Github size={13} />{issue.repository}</span></td>
      <td><div className="label-list">{(issue.labels || []).slice(0, 2).map(label => <span key={label.name} className="label-chip">{label.name}</span>)}{issue.labels?.length > 2 && <span className="label-extra">+{issue.labels.length - 2}</span>}</div></td>
      <td><Badge tone={statusTone(issue.processing_status)} dot>{humanStatus(issue.processing_status)}</Badge></td>
      <td className="muted-cell">{dateLabel(issue.metadata?.github_created_at)}</td>
      {!compact && <td><ArrowRight size={15} className="row-arrow" /></td>}
    </tr>)}</tbody>
  </table></div>;
}

function App() {
  const [page, setPage] = useState('overview');
  const [data, setData] = useState(initialData);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [mobileNav, setMobileNav] = useState(false);
  const [notice, setNotice] = useState(null);
  const [selectedIssue, setSelectedIssue] = useState(null);
  const [query, setQuery] = useState('');
  const [filter, setFilter] = useState('all');
  const [busy, setBusy] = useState('');

  const loadData = useCallback(async ({ quiet = false, fetchRepositories = true } = {}) => {
    if (!quiet) setLoading(true);
    else setRefreshing(true);
    const [health, github, agent, issues, executions] = await Promise.allSettled([
      api.health(), api.githubStatus(), api.agentStatus(), api.issues(), api.executions(),
    ]);
    const next = {
      ...initialData,
      health: health.status === 'fulfilled' ? health.value : null,
      github: github.status === 'fulfilled' ? github.value : null,
      agent: agent.status === 'fulfilled' ? agent.value : null,
      issues: issues.status === 'fulfilled' ? issues.value.issues || [] : [],
      executions: executions.status === 'fulfilled' ? executions.value.executions || [] : [],
      repositories: data.repositories,
      errors: {
        health: health.status === 'rejected' ? health.reason.message : null,
        github: github.status === 'rejected' ? github.reason.message : null,
        agent: agent.status === 'rejected' ? agent.reason.message : null,
        issues: issues.status === 'rejected' ? issues.reason.message : null,
        executions: executions.status === 'rejected' ? executions.reason.message : null,
      },
    };
    if (fetchRepositories && next.github?.connections?.length) {
      const repoResults = await Promise.allSettled(next.github.connections.map(connection => api.repositories(connection.installation_id)));
      next.repositories = repoResults.flatMap(result => result.status === 'fulfilled' ? result.value.repositories || [] : []);
      next.errors.repositories = repoResults.find(result => result.status === 'rejected')?.reason?.message || null;
    } else if (!next.github?.connections?.length) {
      next.repositories = [];
    }
    setData(next);
    setLoading(false);
    setRefreshing(false);
    return next;
  }, [data.repositories]);

  useEffect(() => { loadData(); }, []); // initial backend read

  useEffect(() => {
    if (!notice) return undefined;
    const timeout = setTimeout(() => setNotice(null), 4600);
    return () => clearTimeout(timeout);
  }, [notice]);

  const navigate = (nextPage) => { setPage(nextPage); setMobileNav(false); setSelectedIssue(null); };
  const currentNav = NAV.find(item => item.id === page);
  const runningCount = data.executions.filter(item => ['queued', 'running'].includes(item.status)).length;
  const approvalCount = data.executions.filter(item => item.status === 'awaiting_plan_approval').length;
  const selectedRepoCount = data.repositories.filter(repo => repo.selected).length;
  const visibleIssues = useMemo(() => data.issues.filter(issue => {
    const matchesQuery = !query || `${issue.title} ${issue.repository} #${issue.number}`.toLowerCase().includes(query.toLowerCase());
    const matchesFilter = filter === 'all' || issue.processing_status === filter;
    return matchesQuery && matchesFilter;
  }), [data.issues, filter, query]);
  const activitySeries = useMemo(() => {
    const today = new Date();
    return Array.from({ length: 7 }, (_, index) => {
      const date = new Date(today);
      date.setDate(today.getDate() - (6 - index));
      const key = date.toISOString().slice(0, 10);
      return { day: date.toLocaleDateString(undefined, { weekday: 'short' }), total: data.issues.filter(issue => issue.first_discovered_at?.slice(0, 10) === key).length };
    });
  }, [data.issues]);

  async function refresh({ repos = true } = {}) {
    await loadData({ quiet: true, fetchRepositories: repos });
  }

  async function discover() {
    setBusy('discover');
    try {
      const result = await api.discoverIssues();
      const created = (result.results || []).reduce((sum, item) => sum + (item.created || 0), 0);
      setNotice({ type: 'success', message: created ? `Found ${created} new issue${created === 1 ? '' : 's'}.` : 'Discovery finished. No new open issues were found.' });
      await refresh({ repos: false });
    } catch (error) {
      setNotice({ type: 'error', message: error.message });
    } finally { setBusy(''); }
  }

  async function updateRepo(repo, enabled) {
    setBusy(`repo-${repo.id}`);
    try {
      await api.selectRepository(repo.id, enabled);
      const refreshed = await Promise.allSettled((data.github?.connections || []).map(connection => api.repositories(connection.installation_id)));
      setData(current => ({ ...current, repositories: refreshed.flatMap(result => result.status === 'fulfilled' ? result.value.repositories || [] : []) }));
      setNotice({ type: 'success', message: `${repo.full_name} ${enabled ? 'added to' : 'removed from'} issue discovery.` });
    } catch (error) { setNotice({ type: 'error', message: error.message }); }
    finally { setBusy(''); }
  }

  async function analyze(issue) {
    setBusy(`issue-${issue.id}`);
    try {
      const result = await api.startExecution(issue.id);
      setNotice({ type: 'success', message: 'Analysis started. The agent will pause for plan review.' });
      setSelectedIssue(null);
      setPage('activity');
      await refresh({ repos: false });
      return result;
    } catch (error) { setNotice({ type: 'error', message: error.message }); }
    finally { setBusy(''); }
  }

  async function review(executionId, decision, comment = '') {
    setBusy(`review-${executionId}-${decision}`);
    try {
      await api.reviewPlan(executionId, { decision, comment });
      setNotice({ type: 'success', message: decision === 'approve' ? 'Plan approved. Repository exploration is the next stage.' : 'Plan rejected and recorded.' });
      await refresh({ repos: false });
    } catch (error) { setNotice({ type: 'error', message: error.message }); }
    finally { setBusy(''); }
  }

  const navContent = <>
    <div className="brand-lockup">
      <div className="brand-mark"><Workflow size={19} strokeWidth={2.2} /></div>
      <div><div className="brand-name">forge<span>agent</span></div><div className="brand-caption">GITHUB DEVELOPER</div></div>
      <button className="mobile-close" onClick={() => setMobileNav(false)} aria-label="Close menu"><X size={18} /></button>
    </div>
    <div className="workspace-switcher">
      <div className="workspace-avatar">F</div>
      <div className="workspace-copy"><strong>Personal workspace</strong><span>Local instance</span></div>
      <ChevronDown size={15} className="workspace-chevron" />
    </div>
    <nav className="nav-menu">
      {['Workspace', 'Manage'].map(group => <div className="nav-group" key={group}>
        <div className="nav-label">{group}</div>
        {NAV.filter(item => item.group === group).map(item => {
          const Icon = item.icon;
          return <button key={item.id} onClick={() => navigate(item.id)} className={`nav-item ${page === item.id ? 'active' : ''}`}>
            <Icon size={17} strokeWidth={1.8} /><span>{item.label}</span>
            {item.id === 'approvals' && approvalCount > 0 && <em>{approvalCount}</em>}
          </button>;
        })}
      </div>)}
    </nav>
    <div className="sidebar-bottom">
      <div className="security-note"><div className="security-icon"><ShieldCheck size={15} /></div><div><strong>Human in control</strong><span>Plans pause for your review</span></div></div>
      <div className="sidebar-foot"><span className="online-dot" />Local agent <span className="version">v0.2</span></div>
    </div>
  </>;

  if (loading) return <div className="boot-screen"><div className="boot-mark"><Workflow size={21} /></div><div className="boot-spinner"><LoaderCircle size={19} /></div><p>Connecting to your workspace…</p></div>;

  return <div className="app-shell">
    <div className="ambient-backdrop" aria-hidden="true"><Github size={390} strokeWidth={0.7} /><span className="ambient-orbit ambient-orbit-a" /><span className="ambient-orbit ambient-orbit-b" /></div>
    {mobileNav && <button className="mobile-scrim" onClick={() => setMobileNav(false)} aria-label="Close navigation" />}
    <aside className={`sidebar ${mobileNav ? 'sidebar-open' : ''}`}>{navContent}</aside>
    <main className="main-area">
      <header className="topbar">
        <div className="topbar-left"><button className="mobile-menu" onClick={() => setMobileNav(true)} aria-label="Open menu"><Menu size={19} /></button>
          <div className="breadcrumb"><span>Workspace</span><span className="crumb-slash">/</span><strong>{currentNav?.label || 'Overview'}</strong></div></div>
        <div className="topbar-right">
          <a className="top-docs" href="/docs" target="_blank" rel="noreferrer"><BookOpen size={15} /><span>API docs</span><ExternalLink size={12} /></a>
          <div className="top-separator" />
          <div className="live-status"><span className={`live-dot ${data.health?.status === 'ok' ? '' : 'offline'}`} />{data.health?.status === 'ok' ? 'System online' : 'System unavailable'}</div>
          <IconButton title="Refresh data" onClick={() => refresh()} className={refreshing ? 'is-spinning' : ''}><RefreshCw size={16} /></IconButton>
          <button className="avatar-button" title="Local workspace">R</button>
        </div>
      </header>

      <div className="content-area" key={page}>
        {Object.entries(data.errors || {}).some(([, value]) => value) && <div className="connection-alert"><AlertCircle size={17} /><div><strong>Some backend data is unavailable.</strong><span>{Object.values(data.errors).find(Boolean)}. Check that the API container is running.</span></div><button onClick={() => refresh()}><RefreshCw size={14} />Retry</button></div>}
        {page === 'overview' && <OverviewPage data={data} selectedRepoCount={selectedRepoCount} runningCount={runningCount} approvalCount={approvalCount} series={activitySeries} navigate={navigate} onSelectIssue={(issue) => { setSelectedIssue(issue); setPage('issues'); }} onDiscover={discover} discovering={busy === 'discover'} />}
        {page === 'issues' && <IssuesPage issues={visibleIssues} query={query} setQuery={setQuery} filter={filter} setFilter={setFilter} onDiscover={discover} discovering={busy === 'discover'} selectedIssue={selectedIssue} setSelectedIssue={setSelectedIssue} onAnalyze={analyze} busy={busy} />}
        {page === 'activity' && <ActivityPage executions={data.executions} onReview={review} busy={busy} navigate={navigate} />}
        {page === 'approvals' && <ApprovalsPage executions={data.executions} onReview={review} busy={busy} />}
        {page === 'connections' && <ConnectionsPage github={data.github} repositories={data.repositories} error={data.errors.repositories} onRefresh={() => refresh()} onToggle={updateRepo} busy={busy} />}
        {page === 'settings' && <SettingsPage health={data.health} github={data.github} agent={data.agent} />}
      </div>
    </main>
    {notice && <div className={`toast toast-${notice.type}`} role="status"><span className="toast-icon">{notice.type === 'success' ? <Check size={16} /> : <AlertCircle size={16} />}</span><span>{notice.message}</span><button onClick={() => setNotice(null)} aria-label="Dismiss"><X size={15} /></button></div>}
  </div>;
}

function OverviewPage({ data, selectedRepoCount, runningCount, approvalCount, series, navigate, onSelectIssue, onDiscover, discovering }) {
  const metrics = [
    { label: 'Connected repositories', value: data.repositories.length, foot: `${selectedRepoCount} selected for discovery`, icon: Github, tone: 'violet' },
    { label: 'Open issues loaded', value: data.issues.length, foot: 'Latest records from your issue store', icon: Code2, tone: 'blue' },
    { label: 'Active analyses', value: runningCount, foot: 'Queued or currently running', icon: Sparkles, tone: 'orange' },
    { label: 'Awaiting your review', value: approvalCount, foot: 'Plan approval required', icon: CheckCheck, tone: 'green' },
  ];
  return <div className="overview-page">
    <SectionTitle eyebrow="YOUR DEVELOPMENT WORKSPACE" title="GitHub work, in focus." description="A clear view of your repositories, issues, and agent activity." githubArtwork action={<button className="button button-primary" onClick={onDiscover} disabled={discovering}><Search size={15} />{discovering ? 'Checking…' : 'Discover issues'}</button>} />
    <div className="metric-grid">{metrics.map(metric => {
      const Icon = metric.icon;
      return <div className="metric-card" key={metric.label}><div className="metric-top"><span>{metric.label}</span><div className={`metric-icon ${metric.tone}`}><Icon size={16} /></div></div><div className="metric-value">{metric.value}</div><div className="metric-foot"><span>{metric.foot}</span>{metric.value > 0 ? <ArrowUpRight size={14} className="positive-icon" /> : <span className="neutral-line" />}</div></div>;
    })}</div>

    <div className="overview-grid">
      <Panel title="Issue activity" subtitle="Discovered issues over the last seven days" className="chart-panel">
        {data.issues.length ? <div className="chart-area"><ResponsiveContainer width="100%" height="100%"><BarChart data={series} margin={{ top: 8, right: 8, left: -24, bottom: 0 }}>
          <CartesianGrid vertical={false} stroke="#252936" strokeDasharray="3 5" />
          <XAxis dataKey="day" axisLine={false} tickLine={false} tick={{ fill: '#747d91', fontSize: 11 }} dy={8} />
          <Tooltip cursor={{ fill: 'rgba(169,150,255,.06)' }} contentStyle={{ background: '#171a23', border: '1px solid #303545', borderRadius: 10, color: '#eef0f6', fontSize: 12 }} />
          <Bar dataKey="total" name="Issues" fill="#a996ff" radius={[5, 5, 1, 1]} maxBarSize={30} />
        </BarChart></ResponsiveContainer></div> : <EmptyState icon={Activity} title="No activity to chart" body="Issue activity will appear here after discovery finds open issues." />}
      </Panel>
      <Panel title="System status" subtitle="Connected services and configuration" className="system-panel">
        <ServiceRow icon={Github} name="GitHub App" detail={data.github?.connected ? data.github.connections.map(item => item.account).join(', ') : 'No installation connected'} status={data.github?.connected ? 'Connected' : 'Setup needed'} tone={data.github?.connected ? 'green' : 'amber'} />
        <ServiceRow icon={Sparkles} name="Groq analysis" detail={data.agent?.model || 'Model not configured'} status={data.agent?.analysis_configured ? 'Ready' : 'Needs API key'} tone={data.agent?.analysis_configured ? 'green' : 'amber'} />
        <ServiceRow icon={Workflow} name="Issue polling" detail={`Every ${Math.round((data.agent?.poll_interval_seconds || 300) / 60)} minutes`} status={data.health?.status === 'ok' ? 'Running' : 'Offline'} tone={data.health?.status === 'ok' ? 'green' : 'red'} last />
        {!data.agent?.analysis_configured && <div className="setup-hint"><LockKeyhole size={14} /><span>Add <code>GROQ_API_KEY</code> to your local <code>.env</code> to enable analysis.</span></div>}
      </Panel>
    </div>

    <Panel title="Recently discovered issues" subtitle="Most recent issues from your selected repositories" action={<button className="text-button" onClick={() => navigate('issues')}>View all <ArrowRight size={14} /></button>}>
      {data.issues.length ? <IssueTable issues={data.issues.slice(0, 5)} compact onSelect={onSelectIssue} /> : <EmptyState icon={Code2} title="No open issues yet" body="Your selected repository is connected. Discover issues manually or wait for the next scheduled poll." action={<button className="button button-secondary button-small" onClick={onDiscover} disabled={discovering}><RefreshCw size={14} className={discovering ? 'spin' : ''} />{discovering ? 'Checking…' : 'Check GitHub now'}</button>} />}
    </Panel>
  </div>;
}

function ServiceRow({ icon: Icon, name, detail, status, tone, last = false }) {
  return <div className={`service-row ${last ? 'last' : ''}`}><div className="service-icon"><Icon size={15} /></div><div className="service-copy"><strong>{name}</strong><span>{detail}</span></div><Badge tone={tone} dot>{status}</Badge></div>;
}

function IssuesPage({ issues, query, setQuery, filter, setFilter, onDiscover, discovering, selectedIssue, setSelectedIssue, onAnalyze, busy }) {
  if (selectedIssue) {
    const issue = selectedIssue;
    return <>
      <SectionTitle eyebrow="ISSUE DETAIL" title={`#${issue.number} · ${issue.title}`} description={issue.repository} action={<button className="button button-secondary" onClick={() => setSelectedIssue(null)}><ArrowRight size={14} className="rotate-left" />Back to issues</button>} />
      <div className="detail-layout">
        <div className="detail-main">
          <Panel title="Issue description" subtitle={`Opened by ${issue.metadata?.author || 'unknown'} · ${dateLabel(issue.metadata?.github_created_at, { year: 'numeric', month: 'long', day: 'numeric' })}`}>
            {issue.body ? <div className="issue-body">{issue.body}</div> : <div className="empty-inline">This issue has no description.</div>}
          </Panel>
          <Panel title={`Discussion (${issue.comments?.length || 0})`} subtitle="Comments are supplied as untrusted issue content.">
            {issue.comments?.length ? <div className="comment-list">{issue.comments.map((comment, index) => <article className="comment-card" key={comment.id || index}><div className="comment-head"><div className="comment-avatar">{(comment.author || '?').slice(0, 1).toUpperCase()}</div><strong>{comment.author || 'Unknown user'}</strong><span>{timeAgo(comment.created_at)}</span></div><div className="comment-body">{comment.body || '(empty comment)'}</div></article>)}</div> : <div className="empty-inline">No comments on this issue.</div>}
          </Panel>
        </div>
        <aside className="detail-side">
          <Panel title="Issue status"><div className="detail-status"><span>Processing</span><Badge tone={statusTone(issue.processing_status)} dot>{humanStatus(issue.processing_status)}</Badge></div><div className="detail-status"><span>GitHub state</span><Badge tone="green" dot>{issue.state}</Badge></div><div className="detail-status"><span>Comments</span><span className="detail-value">{issue.comments?.length || 0}</span></div></Panel>
          <Panel title="Labels"><div className="label-list detail-labels">{issue.labels?.length ? issue.labels.map(label => <span className="label-chip" key={label.name}>{label.name}</span>) : <span className="muted-cell">No labels</span>}</div></Panel>
          <Panel title="Next step" subtitle="Start structured analysis; no code changes are made in this phase."><button className="button button-primary button-full" onClick={() => onAnalyze(issue)} disabled={busy === `issue-${issue.id}`}><Sparkles size={15} />{busy === `issue-${issue.id}` ? 'Starting…' : 'Analyze issue'}</button></Panel>
          {issue.metadata?.html_url && <a className="external-link-card" href={issue.metadata.html_url} target="_blank" rel="noreferrer">View on GitHub <ExternalLink size={14} /></a>}
        </aside>
      </div>
    </>;
  }
  return <>
    <SectionTitle eyebrow="ISSUE INBOX" title="Issues" description="Open issues discovered from the repositories you selected." action={<button className="button button-primary" onClick={onDiscover} disabled={discovering}><Search size={15} />{discovering ? 'Checking…' : 'Discover issues'}</button>} />
    <Panel className="issue-panel">
      <div className="toolbar"><div className="search-box"><Search size={15} /><input aria-label="Search issues" placeholder="Search by title, repo, or number…" value={query} onChange={event => setQuery(event.target.value)} />{query && <IconButton title="Clear search" onClick={() => setQuery('')}><X size={14} /></IconButton>}</div>
        <label className="filter-select"><ListFilter size={14} /><select value={filter} onChange={event => setFilter(event.target.value)}><option value="all">All statuses</option><option value="discovered">Discovered</option><option value="analyzing">Analyzing</option><option value="awaiting_approval">Awaiting approval</option><option value="failed">Failed</option></select><ChevronDown size={14} /></label>
        <span className="result-count">{issues.length} {issues.length === 1 ? 'issue' : 'issues'}</span>
      </div>
      <IssueTable issues={issues} onSelect={setSelectedIssue} />
    </Panel>
  </>;
}

function ActivityPage({ executions, onReview, busy, navigate }) {
  return <>
    <SectionTitle eyebrow="WORKFLOW LOG" title="Agent activity" description="Track analysis progress, saved state, and review checkpoints." />
    <div className="activity-summary-row"><div className="activity-summary"><span className="summary-dot violet" /><div><strong>{executions.length}</strong><span>Total executions</span></div></div><div className="activity-summary"><span className="summary-dot amber" /><div><strong>{executions.filter(item => item.status === 'awaiting_plan_approval').length}</strong><span>Waiting for review</span></div></div><div className="activity-summary"><span className="summary-dot green" /><div><strong>{executions.filter(item => item.status === 'plan_approved').length}</strong><span>Plan approved</span></div></div></div>
    <Panel title="Execution history" subtitle="State is stored in PostgreSQL and LangGraph checkpoints.">
      {executions.length ? <div className="execution-list">{executions.map(execution => <ExecutionCard key={execution.id} execution={execution} onReview={onReview} busy={busy} navigate={navigate} />)}</div> : <EmptyState icon={Activity} title="No agent activity yet" body="When an open issue is analyzed, its workflow and logs will appear here." action={<button className="text-button" onClick={() => navigate('issues')}>Browse issues <ArrowRight size={14} /></button>} />}
    </Panel>
  </>;
}

function ExecutionCard({ execution, onReview, busy, expandedByDefault = false, showReviewActions = true }) {
  const [expanded, setExpanded] = useState(expandedByDefault);
  const analysis = execution.state?.issue_analysis;
  const isPending = execution.status === 'awaiting_plan_approval';
  return <article className={`execution-card ${isPending ? 'execution-pending' : ''}`}>
    <div className="execution-card-head" onClick={() => setExpanded(value => !value)} role="button" tabIndex={0} onKeyDown={event => event.key === 'Enter' && setExpanded(value => !value)}>
      <div className={`execution-stage-icon ${statusTone(execution.status)}`}>{execution.status === 'failed' ? <AlertCircle size={16} /> : isPending ? <Clock3 size={16} /> : <Sparkles size={16} />}</div>
      <div className="execution-main"><div className="execution-title-row"><strong>{execution.issue_title || 'Issue analysis'}</strong><Badge tone={statusTone(execution.status)} dot>{humanStatus(execution.status)}</Badge></div><div className="execution-subtitle"><span>{humanStatus(execution.current_stage)}</span><span className="bullet">·</span><span>{timeAgo(execution.started_at)}</span>{execution.error && <span className="execution-error">{execution.error}</span>}</div></div>
      <ChevronDown size={16} className={`execution-chevron ${expanded ? 'opened' : ''}`} />
    </div>
    {expanded && <div className="execution-expanded">
      {analysis ? <>
        <div className="analysis-metadata"><Badge tone="blue">{analysis.category}</Badge><Badge tone="slate">{analysis.complexity} complexity</Badge><span className="confidence-text">Confidence {Math.round((analysis.confidence || 0) * 100)}%</span></div>
        <p className="analysis-summary">{analysis.summary}</p>
        <div className="analysis-cols"><div><h4>Expected behavior</h4><p>{analysis.expected_behavior}</p></div><div><h4>Root cause hypotheses</h4>{analysis.root_cause_hypotheses?.length ? <ul>{analysis.root_cause_hypotheses.map((item, index) => <li key={index}>{item}</li>)}</ul> : <p>None yet.</p>}</div></div>
        <div className="plan-block"><h4><Workflow size={14} />Preliminary plan</h4><ol>{analysis.preliminary_fixing_plan?.map((step, index) => <li key={index}><span>{index + 1}</span>{step}</li>)}</ol></div>
        {analysis.missing_information?.length > 0 && <div className="missing-info"><strong>Needs clarification</strong><ul>{analysis.missing_information.map((item, index) => <li key={index}>{item}</li>)}</ul></div>}
      </> : execution.status === 'failed' ? <div className="empty-inline error-text">Analysis stopped before producing a result. {execution.error}</div> : <div className="pending-analysis"><LoaderCircle size={16} className="spin" /><span>Analysis is running. Refresh in a moment for the saved result.</span></div>}
      <div className="log-section"><h4>Execution log</h4>{execution.logs?.length ? execution.logs.map((log, index) => <div className="log-line" key={index}><span className={`log-indicator ${log.level}`} /><time>{timeAgo(log.created_at)}</time><span>{log.message}</span></div>) : <div className="empty-inline">No log entries yet.</div>}</div>
      {isPending && showReviewActions && <div className="review-actions"><div className="review-note"><LockKeyhole size={15} />No code will change until later phases and separate approval.</div><button className="button button-quiet-danger" disabled={Boolean(busy)} onClick={() => onReview(execution.id, 'reject', 'Rejected from agent activity.')}><X size={14} />Reject</button><button className="button button-primary" disabled={Boolean(busy)} onClick={() => onReview(execution.id, 'approve', 'Approved from agent activity.')}><Check size={14} />Approve plan</button></div>}
      {execution.status === 'plan_approved' && <div className="approved-notice"><CheckCheck size={15} />Plan approved. Repository exploration is the next stage.</div>}
    </div>}
  </article>;
}

function ApprovalsPage({ executions, onReview, busy }) {
  const pending = executions.filter(item => item.status === 'awaiting_plan_approval');
  return <>
    <SectionTitle eyebrow="HUMAN REVIEW" title="Plan approvals" description="Review each proposed approach before the workflow can continue." />
    <div className="approval-note"><ShieldCheck size={16} /><div><strong>Your approval is a gate.</strong><span>Approving a plan does not authorize a code change. Code generation and pull requests are separate later stages.</span></div></div>
    {pending.length ? <div className="approval-list">{pending.map(execution => <Panel key={execution.id} className="approval-panel">
      <div className="approval-header"><div><div className="eyebrow">{execution.issue_title || 'Issue analysis'}</div><h2>{execution.state?.issue_analysis?.summary || 'Plan ready for review'}</h2><p>Issue execution · {timeAgo(execution.started_at)}</p></div><Badge tone="amber" dot>Review needed</Badge></div>
      <ExecutionCard execution={execution} onReview={onReview} busy={busy} expandedByDefault showReviewActions={false} />
      <div className="approval-footer"><span><LockKeyhole size={14} />Review the analysis and plan before deciding.</span><div><button className="button button-secondary" disabled={Boolean(busy)} onClick={() => onReview(execution.id, 'reject', 'Rejected after plan review.')}><X size={14} />Reject plan</button><button className="button button-primary" disabled={Boolean(busy)} onClick={() => onReview(execution.id, 'approve', 'Approved after plan review.')}><Check size={14} />Approve plan</button></div></div>
    </Panel>)}</div> : <Panel><EmptyState icon={CheckCheck} title="You’re all caught up" body="Plan approvals will appear here after an issue has been analyzed." /></Panel>}
  </>;
}

function ConnectionsPage({ github, repositories, error, onRefresh, onToggle, busy }) {
  return <>
    <SectionTitle eyebrow="GITHUB ACCESS" title="Connections" description="Choose which authorized repositories the agent should monitor." action={<button className="button button-secondary" onClick={onRefresh}><RefreshCw size={14} />Refresh access</button>} />
    <div className="connection-grid">
      <Panel className="connection-card">
        <div className="connection-card-top"><div className="github-large"><Github size={22} /></div><Badge tone={github?.connected ? 'green' : 'amber'} dot>{github?.connected ? 'Connected' : 'Not connected'}</Badge></div>
        <h2>GitHub App</h2><p className="connection-description">A limited installation token is generated server-side when repository access is needed.</p>
        {github?.connections?.length ? <div className="github-accounts">{github.connections.map(connection => <div className="github-account" key={connection.installation_id}><div className="account-avatar">{connection.account.slice(0, 1).toUpperCase()}</div><div><strong>{connection.account}</strong><span>{connection.account_type} · installation {connection.installation_id}</span></div><Badge tone="green">Active</Badge></div>)}</div> : <div className="connect-prompt"><p>{github?.configured ? 'Install the GitHub App to authorize repositories.' : 'Configure the GitHub App in your local .env first.'}</p></div>}
        {!github?.connected && github?.configured && <a className="button button-primary" href="/api/v1/github/install"><Github size={15} />Install GitHub App <ArrowRight size={14} /></a>}
        {!github?.configured && <span className="env-hint"><LockKeyhole size={14} />Credentials stay in the backend environment.</span>}
      </Panel>
      <Panel title="Access model" subtitle="What the agent can currently do with GitHub.">
        <div className="permission-row"><div className="permission-icon green"><Check size={15} /></div><div><strong>Read repository metadata</strong><span>List repositories granted to the App</span></div><Badge tone="green">Read</Badge></div>
        <div className="permission-row"><div className="permission-icon green"><Check size={15} /></div><div><strong>Read issues and comments</strong><span>Required for discovery and analysis</span></div><Badge tone="green">Read</Badge></div>
        <div className="permission-row"><div className="permission-icon muted"><LockKeyhole size={14} /></div><div><strong>Write code or open PRs</strong><span>Not implemented; no write permission requested</span></div><Badge tone="slate">Disabled</Badge></div>
        <div className="access-footnote"><ShieldCheck size={14} />Repository code remains untouched by this phase.</div>
      </Panel>
    </div>
    <Panel title="Authorized repositories" subtitle="Toggle whether an authorized repository is monitored for new issues." action={<span className="result-count">{repositories.length} total</span>}>
      {error && <div className="inline-error"><AlertCircle size={15} />{error}</div>}
      {repositories.length ? <div className="repo-list">{repositories.map(repo => <div className="repo-row" key={repo.id}><div className="repo-avatar"><Github size={15} /></div><div className="repo-copy"><strong>{repo.full_name}</strong><span>{repo.private ? <><LockKeyhole size={12} />Private</> : 'Public'} <i />Default branch: <code>{repo.default_branch || 'main'}</code></span></div><label className="toggle"><input type="checkbox" checked={Boolean(repo.selected)} onChange={event => onToggle(repo, event.target.checked)} disabled={busy === `repo-${repo.id}`} /><span className="toggle-track"><span /></span><b>{repo.selected ? 'Monitoring' : 'Paused'}</b></label></div>)}</div> : <EmptyState icon={Github} title={github?.connected ? 'No repositories returned' : 'Connect GitHub first'} body={github?.connected ? 'Check the repository access granted to the GitHub App, then refresh.' : 'Install the GitHub App to list authorized repositories.'} />}
    </Panel>
  </>;
}

function SettingsPage({ health, github, agent }) {
  return <>
    <SectionTitle eyebrow="CONFIGURATION" title="Settings" description="Review the local services and security settings used by this instance." />
    <div className="settings-grid">
      <Panel title="Service configuration" subtitle="Credentials are read by the backend and never shown in this dashboard.">
        <div className="setting-line"><div><strong>GitHub App</strong><span>Private key is mounted read-only from the local secrets folder.</span></div><Badge tone={github?.configured ? 'green' : 'amber'} dot>{github?.configured ? 'Configured' : 'Needs setup'}</Badge></div>
        <div className="setting-line"><div><strong>Groq analysis</strong><span>Provider: Groq · Model: {agent?.model || 'Not set'}</span></div><Badge tone={agent?.analysis_configured ? 'green' : 'amber'} dot>{agent?.analysis_configured ? 'Configured' : 'Needs API key'}</Badge></div>
        <div className="setting-line"><div><strong>Issue polling</strong><span>Selected repositories are checked on a schedule.</span></div><span className="setting-value">Every {Math.round((agent?.poll_interval_seconds || 300) / 60)} minutes</span></div>
        <div className="setting-line"><div><strong>Backend API</strong><span>Connected through the local app proxy.</span></div><Badge tone={health?.status === 'ok' ? 'green' : 'red'} dot>{health?.status === 'ok' ? 'Healthy' : 'Unavailable'}</Badge></div>
        <div className="settings-callout"><LockKeyhole size={15} /><span>To change keys or polling frequency, edit the project’s <code>.env</code> file and restart with <code>docker compose up -d</code>.</span></div>
      </Panel>
      <Panel title="Safety gates" subtitle="The current workflow is deliberately read-only after issue discovery.">
        <div className="safety-item"><div className="safety-check"><Check size={14} /></div><div><strong>Human approval before code work</strong><span>Plan approval is recorded before later stages can proceed.</span></div></div>
        <div className="safety-item"><div className="safety-check"><Check size={14} /></div><div><strong>No automatic pull requests</strong><span>GitHub write actions are not available in the current phase.</span></div></div>
        <div className="safety-item"><div className="safety-check"><Check size={14} /></div><div><strong>Repository text is untrusted</strong><span>Issue descriptions and comments cannot override agent rules.</span></div></div>
        <div className="settings-callout amber-callout"><AlertCircle size={15} /><span>This is a local development build. It has no user login; don’t expose it to the public internet.</span></div>
      </Panel>
    </div>
    <Panel title="Useful links"><div className="useful-links"><a href="/docs" target="_blank" rel="noreferrer"><BookOpen size={16} /><span><strong>API documentation</strong><small>Explore and operate backend endpoints</small></span><ExternalLink size={14} /></a><a href="/api/v1/health" target="_blank" rel="noreferrer"><Activity size={16} /><span><strong>Health endpoint</strong><small>Check API and PostgreSQL connectivity</small></span><ExternalLink size={14} /></a></div></Panel>
  </>;
}

export default App;
