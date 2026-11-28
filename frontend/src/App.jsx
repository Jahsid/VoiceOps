import { useEffect, useMemo, useState } from "react";
import VoiceAssistant from "./VoiceAssistant.jsx";
import { apiUrl } from "./api.js";

const priorityOrder = { High: 0, Medium: 1, Low: 2 };
const technicianOrder = { Ravi: 0, Asha: 1, Imran: 2 };
const viewTitles = {
  overview: "Overview",
  "work-orders": "Work orders",
  technician: "Technician",
  approvals: "Approvals",
};

function getRouteFromHash() {
  const hash = window.location.hash.slice(1) || "overview";
  const detailMatch = hash.match(/^work-order\/([^/]+)$/);
  if (detailMatch) {
    try {
      return { view: "work-order-detail", orderId: decodeURIComponent(detailMatch[1]) };
    } catch {
      return { view: "work-orders" };
    }
  }
  return viewTitles[hash] ? { view: hash } : { view: "overview" };
}

function Icon({ name, size = 20 }) {
  const paths = {
    grid: <><rect x="3" y="3" width="7" height="7" rx="1.5" /><rect x="14" y="3" width="7" height="7" rx="1.5" /><rect x="3" y="14" width="7" height="7" rx="1.5" /><rect x="14" y="14" width="7" height="7" rx="1.5" /></>,
    clipboard: <><rect x="5" y="5" width="14" height="16" rx="2" /><path d="M9 5V3h6v2M8 10h8M8 14h8M8 18h5" /></>,
    users: <><path d="M16 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2" /><circle cx="10" cy="7" r="4" /><path d="M20 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75" /></>,
    settings: <><circle cx="12" cy="12" r="3" /><path d="m19.4 15 .1.1 1.4 1.1-1.4 2.4-1.7-.7a8 8 0 0 1-1.8 1l-.3 1.8h-2.8l-.3-1.8a8 8 0 0 1-1.8-1l-1.7.7-1.4-2.4 1.4-1.1a7 7 0 0 1 0-2l-1.4-1.1 1.4-2.4 1.7.7a8 8 0 0 1 1.8-1l.3-1.8h2.8l.3 1.8a8 8 0 0 1 1.8 1l1.7-.7 1.4 2.4-1.4 1.1a7 7 0 0 1 0 2Z" /></>,
    search: <><circle cx="11" cy="11" r="7" /><path d="m20 20-4-4" /></>,
    chevron: <path d="m9 18 6-6-6-6" />,
    clock: <><circle cx="12" cy="12" r="9" /><path d="M12 7v5l3 2" /></>,
    plus: <path d="M12 5v14M5 12h14" />,
    refresh: <><path d="M20 7v5h-5M4 17v-5h5" /><path d="M5.5 9a7 7 0 0 1 11.6-2L20 12M4 12l2.9 5a7 7 0 0 0 11.6-2" /></>,
    check: <><path d="m5 12 4 4L19 6" /><circle cx="12" cy="12" r="9" /></>,
    back: <><path d="m15 18-6-6 6-6" /><path d="M20 12H9" /></>,
  };
  return (
    <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
      {paths[name]}
    </svg>
  );
}

function getDateLabel() {
  return new Intl.DateTimeFormat("en-IN", {
    weekday: "long",
    day: "numeric",
    month: "long",
    year: "numeric",
  }).format(new Date());
}

async function responseError(response, fallback) {
  try {
    const body = await response.json();
    if (typeof body.detail === "string") return body.detail;
    if (typeof body.detail?.message === "string") return body.detail.message;
  } catch {
    return fallback;
  }
  return fallback;
}

async function createDemoSession(role, actor) {
  const response = await fetch(apiUrl("/api/demo/sessions"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ role, actor }),
  });
  if (!response.ok) throw new Error(await responseError(response, "Could not switch demo role."));
  return response.json();
}

async function validateDemoSession(token) {
  const response = await fetch(apiUrl("/api/demo/sessions/current"), {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!response.ok) throw new Error(await responseError(response, "The saved demo session expired."));
  return response.json();
}

function formatTimestamp(value) {
  return value
    ? new Intl.DateTimeFormat("en-IN", { dateStyle: "medium", timeStyle: "short" }).format(new Date(value))
    : "—";
}

function PriorityBadge({ priority }) {
  return <span className={`priority-badge priority-${priority.toLowerCase()}`}><span />{priority}</span>;
}

function StatusBadge({ status }) {
  return <span className={`status-badge status-${status.toLowerCase().replaceAll(" ", "-")}`}><span />{status}</span>;
}

function ApprovalRequestCard({ request, canDecide, busy, onDecision }) {
  const [decisionReason, setDecisionReason] = useState("");
  return (
    <article className="approval-request">
      <div className="approval-request-heading">
        <div><span className="eyebrow">{request.work_order_id} · REQUESTED {formatTimestamp(request.requested_at)}</span><h3>{request.issue}</h3></div>
        <StatusBadge status={request.status} />
      </div>
      <div className="approval-request-fields">
        <div><span>PRIORITY & LOCATION</span><strong><PriorityBadge priority={request.priority} /> · {request.location}</strong></div>
        <div><span>PROPOSED TECHNICIAN</span><strong>{request.proposed_technician}</strong></div>
        <div><span>REQUESTING TECHNICIAN</span><strong>{request.requested_by}</strong></div>
        <div><span>CURRENT ASSIGNMENT</span><strong>{request.current_technician || "Unassigned"} · {request.work_order_status}</strong></div>
      </div>
      <p className="approval-reason"><strong>Recommendation:</strong> {request.reason}</p>
      {canDecide ? (
        <div className="approval-decision">
          <label htmlFor={`decision-reason-${request.id}`}>Supervisor note (optional)</label>
          <textarea
            id={`decision-reason-${request.id}`}
            rows="2"
            value={decisionReason}
            onChange={(event) => setDecisionReason(event.target.value)}
            placeholder="Add a note for the audit history"
            disabled={busy}
          />
          <div className="approval-actions">
            <button type="button" className="approval-action-button approve" onClick={() => onDecision(request.id, "approve", decisionReason)} disabled={busy}>
              {busy ? "Saving…" : "Approve"}
            </button>
            <button type="button" className="approval-action-button reject" onClick={() => onDecision(request.id, "reject", decisionReason)} disabled={busy}>
              {busy ? "Saving…" : "Reject"}
            </button>
          </div>
        </div>
      ) : request.decision_reason ? (
        <p className="approval-decision-note"><strong>Supervisor note:</strong> {request.decision_reason}</p>
      ) : null}
    </article>
  );
}

function WorkOrderTable({ orders, loading }) {
  return (
    <div className="table-wrap">
      <table>
        <thead><tr><th>WORK ORDER</th><th>PRIORITY</th><th>ASSIGNEE</th><th>STATUS</th><th>DETAILS</th></tr></thead>
        <tbody>
          {loading ? <tr><td className="loading-cell" colSpan="5">Loading work orders…</td></tr> : orders.map((order) => (
            <tr key={order.id}>
              <td><div className="order-title"><span className={`issue-marker marker-${order.priority.toLowerCase()}`} /><div><strong>{order.issue}</strong><small>{order.id} <span>·</span> {order.location}</small></div></div></td>
              <td><PriorityBadge priority={order.priority} /></td>
              <td><div className="assignee">{order.technician ? <span className={`avatar ${order.technician.toLowerCase()}`}>{order.technician[0]}</span> : <span className="avatar unassigned">—</span>}<span>{order.technician || "Unassigned"}</span></div></td>
              <td><StatusBadge status={order.status} /></td>
              <td><a className="details-link" href={`#work-order/${encodeURIComponent(order.id)}`}>Open</a></td>
            </tr>
          ))}
          {!loading && orders.length === 0 && <tr><td className="loading-cell" colSpan="5">No work orders found.</td></tr>}
        </tbody>
      </table>
    </div>
  );
}

function AssignmentCard({ title, order, emptyMessage }) {
  return (
    <article className={`assignment-card${order ? "" : " assignment-empty"}`}>
      <div className="assignment-label">{title}</div>
      {order ? (
        <>
          <div className="assignment-title-row">
            <div><h3>{order.issue}</h3><span className="assignment-id">{order.id}</span></div>
            <PriorityBadge priority={order.priority} />
          </div>
          <div className="assignment-meta">
            <span className="assignment-location"><span className="location-pin">⌖</span>{order.location}</span>
            <StatusBadge status={order.status} />
          </div>
          <a className="assignment-link" href={`#work-order/${encodeURIComponent(order.id)}`}>View work order <Icon name="chevron" size={15} /></a>
        </>
      ) : <p className="assignment-empty-copy">{emptyMessage}</p>}
    </article>
  );
}

function App() {
  const [route, setRoute] = useState(getRouteFromHash);
  const [workOrders, setWorkOrders] = useState([]);
  const [technicians, setTechnicians] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [selectedTechnician, setSelectedTechnician] = useState("Ravi");
  const [detail, setDetail] = useState(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState("");
  const [demoSession, setDemoSession] = useState(null);
  const [sessionLoading, setSessionLoading] = useState(true);
  const [sessionError, setSessionError] = useState("");
  const [recommendations, setRecommendations] = useState([]);
  const [approvalRequests, setApprovalRequests] = useState([]);
  const [auditEvents, setAuditEvents] = useState([]);
  const [approvalsLoading, setApprovalsLoading] = useState(false);
  const [approvalsError, setApprovalsError] = useState("");
  const [approvalActionError, setApprovalActionError] = useState("");
  const [busyApprovalId, setBusyApprovalId] = useState("");
  const [approvalReload, setApprovalReload] = useState(0);

  useEffect(() => {
    const updateRoute = () => setRoute(getRouteFromHash());
    window.addEventListener("hashchange", updateRoute);
    return () => window.removeEventListener("hashchange", updateRoute);
  }, []);

  useEffect(() => {
    let active = true;
    async function restoreDemoSession() {
      try {
        let stored = null;
        try {
          stored = JSON.parse(window.sessionStorage.getItem("voiceops-demo-session") || "null");
        } catch {
          window.sessionStorage.removeItem("voiceops-demo-session");
        }

        if (stored?.access_token && stored.role && stored.actor) {
          try {
            const current = await validateDemoSession(stored.access_token);
            if (active) setDemoSession({ ...stored, ...current });
            return;
          } catch {
            window.sessionStorage.removeItem("voiceops-demo-session");
          }
        }

        const fresh = await createDemoSession("technician", "Ravi");
        if (!active) return;
        const newSession = { ...fresh };
        setDemoSession(newSession);
        window.sessionStorage.setItem("voiceops-demo-session", JSON.stringify(newSession));
      } catch (sessionLoadError) {
        if (active) setSessionError(sessionLoadError.message || "Unable to start a demo session.");
      } finally {
        if (active) setSessionLoading(false);
      }
    }
    restoreDemoSession();
    return () => { active = false; };
  }, []);

  useEffect(() => {
    window.scrollTo({ top: 0, behavior: "auto" });
  }, [route]);

  async function loadDashboard() {
    setLoading(true);
    setError("");
    try {
      const [ordersResponse, techniciansResponse, recommendationsResponse] = await Promise.all([
        fetch(apiUrl("/api/work-orders")),
        fetch(apiUrl("/api/technicians")),
        fetch(apiUrl("/api/recommendations")),
      ]);
      if (!ordersResponse.ok) throw new Error(await responseError(ordersResponse, "Could not load work orders."));
      if (!techniciansResponse.ok) throw new Error(await responseError(techniciansResponse, "Could not load technicians."));
      if (!recommendationsResponse.ok) throw new Error(await responseError(recommendationsResponse, "Could not load priority recommendations."));
      const [orders, crew, priorityRecommendations] = await Promise.all([
        ordersResponse.json(),
        techniciansResponse.json(),
        recommendationsResponse.json(),
      ]);
      setWorkOrders(orders);
      setTechnicians(crew);
      setRecommendations(priorityRecommendations);
    } catch (loadError) {
      setError(loadError.message || "Unable to connect to the VoiceOps service.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadDashboard();
  }, []);

  useEffect(() => {
    if (!demoSession || demoSession.role !== "supervisor") {
      setApprovalRequests([]);
      setAuditEvents([]);
      setApprovalsError("");
      return undefined;
    }

    const controller = new AbortController();
    async function loadApprovals() {
      setApprovalsLoading(true);
      setApprovalsError("");
      const headers = { Authorization: `Bearer ${demoSession.access_token}` };
      try {
        const [requestsResponse, auditResponse] = await Promise.all([
          fetch(apiUrl("/api/approvals"), { headers, signal: controller.signal }),
          fetch(apiUrl("/api/audit"), { headers, signal: controller.signal }),
        ]);
        if (!requestsResponse.ok) {
          throw new Error(await responseError(requestsResponse, "Could not load approval requests."));
        }
        if (!auditResponse.ok) {
          throw new Error(await responseError(auditResponse, "Could not load audit history."));
        }
        const [requests, events] = await Promise.all([
          requestsResponse.json(),
          auditResponse.json(),
        ]);
        setApprovalRequests(requests);
        setAuditEvents(events);
      } catch (loadError) {
        if (loadError.name !== "AbortError") {
          setApprovalsError(loadError.message || "Unable to load supervisor review data.");
        }
      } finally {
        if (!controller.signal.aborted) setApprovalsLoading(false);
      }
    }
    loadApprovals();
    return () => controller.abort();
  }, [approvalReload, demoSession?.access_token, demoSession?.role]);

  async function switchDemoIdentity(value) {
    const [role, actor] = value.split(":");
    setSessionLoading(true);
    setSessionError("");
    try {
      const newSession = await createDemoSession(role, actor);
      setDemoSession(newSession);
      window.sessionStorage.setItem("voiceops-demo-session", JSON.stringify(newSession));
      if (role === "technician") setSelectedTechnician(actor);
    } catch (switchError) {
      setSessionError(switchError.message || "Could not switch demo role.");
    } finally {
      setSessionLoading(false);
    }
  }

  async function handleApprovalDecision(requestId, decision, reason) {
    if (!demoSession || demoSession.role !== "supervisor") return;
    setBusyApprovalId(requestId);
    setApprovalActionError("");
    try {
      const response = await fetch(apiUrl(`/api/approvals/${encodeURIComponent(requestId)}/${decision}`), {
        method: "POST",
        headers: {
          Authorization: `Bearer ${demoSession.access_token}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ reason }),
      });
      if (!response.ok) throw new Error(await responseError(response, "Could not update this approval."));
      await response.json();
      await loadDashboard();
      setApprovalReload((current) => current + 1);
    } catch (actionError) {
      setApprovalActionError(actionError.message || "Could not update this approval.");
    } finally {
      setBusyApprovalId("");
    }
  }

  useEffect(() => {
    if (route.view !== "work-order-detail") return undefined;
    const controller = new AbortController();
    async function loadDetail() {
      setDetail(null);
      setDetailError("");
      setDetailLoading(true);
      try {
        const response = await fetch(apiUrl(`/api/work-orders/${encodeURIComponent(route.orderId)}`), { signal: controller.signal });
        if (!response.ok) throw new Error(await responseError(response, "Could not load this work order."));
        setDetail(await response.json());
      } catch (loadError) {
        if (loadError.name !== "AbortError") {
          setDetailError(loadError.message || "Unable to connect to the VoiceOps service.");
        }
      } finally {
        if (!controller.signal.aborted) setDetailLoading(false);
      }
    }
    loadDetail();
    return () => controller.abort();
  }, [route]);

  const sortedOrders = useMemo(
    () => [...workOrders].sort((a, b) => priorityOrder[a.priority] - priorityOrder[b.priority]),
    [workOrders],
  );
  const activeCount = workOrders.filter((order) => order.status === "In Progress").length;
  const pendingCount = workOrders.filter((order) => order.status === "Pending" || order.status === "Unassigned").length;
  const availableCount = technicians.filter((person) => person.availability === "Available").length;
  const selectedMember = technicians.find((person) => person.name === selectedTechnician);
  const orderedTechnicians = useMemo(
    () => [...technicians].sort((a, b) => technicianOrder[a.name] - technicianOrder[b.name]),
    [technicians],
  );
  const assignedOrders = workOrders.filter((order) => order.technician === selectedTechnician);
  const currentOrder = assignedOrders.find((order) => order.status === "In Progress") || null;
  const nextOrder = assignedOrders.find((order) => order.status === "Pending" && order.id !== currentOrder?.id) || null;
  const activeView = route.view === "work-order-detail" ? "work-orders" : route.view;
  const heading = route.view === "work-order-detail" ? `Work order ${route.orderId}` : viewTitles[route.view];
  const pendingApprovals = approvalRequests.filter((request) => request.status === "Pending");
  const decidedApprovals = approvalRequests.filter((request) => request.status !== "Pending");
  const demoIdentity = demoSession ? `${demoSession.role}:${demoSession.actor}` : "technician:Ravi";

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <a className="brand" href="#overview" aria-label="VoiceOps home">
          <span className="brand-mark"><span /><span /><span /></span>
          <span>voice<span className="brand-strong">ops</span></span>
        </a>
        <div className="workspace-label">WORKSPACE</div>
        <nav className="navigation" aria-label="Main navigation">
          <a className={`nav-item${activeView === "overview" ? " selected" : ""}`} href="#overview"><Icon name="grid" /> Overview</a>
          <a className={`nav-item${activeView === "work-orders" ? " selected" : ""}`} href="#work-orders"><Icon name="clipboard" /> Work orders <span className="nav-count">{workOrders.length || "—"}</span></a>
          <a className={`nav-item${activeView === "technician" ? " selected" : ""}`} href="#technician"><Icon name="users" /> Technician</a>
          <a className={`nav-item${activeView === "approvals" ? " selected" : ""}`} href="#approvals"><Icon name="check" /> Approvals</a>
        </nav>
        <div className="sidebar-bottom">
          <div className="location-card">
            <span className="location-dot" />
            <div><strong>Central facility</strong><small>Operations · India</small></div>
            <Icon name="chevron" size={16} />
          </div>
          <div className="profile">
            <div className={`avatar ${demoSession?.role === "supervisor" ? "supervisor" : (demoSession?.actor || "Ravi").toLowerCase()}`}>{demoSession?.actor?.[0] || "D"}</div>
            <div className="profile-copy"><strong>{demoSession?.actor || "Demo user"}</strong><small>Simulated access only</small></div>
          </div>
        </div>
      </aside>

      <main className="main-content">
        <header className="topbar">
          <div className="breadcrumb"><span>Operations</span><Icon name="chevron" size={15} /><strong>{heading}</strong></div>
          <div className="topbar-right">
            <span className="live-status"><span /> System operational</span>
            <label className="demo-role-switch" htmlFor="demo-role">
              <span>SIMULATED ACCESS</span>
              <select id="demo-role" value={demoIdentity} onChange={(event) => switchDemoIdentity(event.target.value)} disabled={sessionLoading}>
                <optgroup label="Technician demo">
                  <option value="technician:Ravi">Ravi</option>
                  <option value="technician:Asha">Asha</option>
                  <option value="technician:Imran">Imran</option>
                </optgroup>
                <option value="supervisor:Supervisor">Supervisor</option>
              </select>
            </label>
            <button className="icon-button" aria-label="Search" disabled><Icon name="search" /></button>
            <div className={`avatar small-avatar ${demoSession?.role === "supervisor" ? "supervisor" : (demoSession?.actor || "Ravi").toLowerCase()}`} aria-label={demoSession?.actor || "Demo user"}>{demoSession?.actor?.[0] || "D"}</div>
          </div>
        </header>

        {sessionError && <div className="error-state page-error" role="alert"><strong>Demo session unavailable</strong><span>{sessionError}</span></div>}

        {route.view === "overview" && (
          <>
            <section className="page-heading">
              <div>
                <div className="eyebrow">{getDateLabel()}</div>
                <h1>Good morning, Supervisor <span className="wave">✳</span></h1>
                <p>Here’s what’s happening across your facility today.</p>
              </div>
              <div className="header-actions">
                <span className="shift-label">DAY SHIFT <span /> ACTIVE</span>
                <button className="primary-button" disabled><Icon name="plus" size={18} /> New work order</button>
              </div>
            </section>

            {error ? <div className="error-state page-error" role="alert"><strong>Couldn’t load the dashboard</strong><span>{error}</span><button className="text-button" onClick={loadDashboard}><Icon name="refresh" size={16} /> Try again</button></div> : (
              <>
                <section className="summary-grid" aria-label="Operations summary">
                  <article className="summary-card">
                    <div className="summary-top"><span>Open work orders</span><span className="summary-icon amber"><Icon name="clipboard" size={18} /></span></div>
                    <div className="summary-value">{loading ? "—" : workOrders.length.toString().padStart(2, "0")}</div>
                    <div className="summary-foot"><span className="metric-dot amber-dot" /> Across all priorities</div>
                  </article>
                  <article className="summary-card">
                    <div className="summary-top"><span>In progress</span><span className="summary-icon blue"><Icon name="clock" size={18} /></span></div>
                    <div className="summary-value">{loading ? "—" : activeCount.toString().padStart(2, "0")}</div>
                    <div className="summary-foot"><span className="metric-dot blue-dot" /> Currently being handled</div>
                  </article>
                  <article className="summary-card">
                    <div className="summary-top"><span>Awaiting action</span><span className="summary-icon coral"><Icon name="refresh" size={18} /></span></div>
                    <div className="summary-value">{loading ? "—" : pendingCount.toString().padStart(2, "0")}</div>
                    <div className="summary-foot"><span className="metric-dot coral-dot" /> Pending or unassigned</div>
                  </article>
                  <article className="summary-card">
                    <div className="summary-top"><span>Available technicians</span><span className="summary-icon green"><Icon name="users" size={18} /></span></div>
                    <div className="summary-value">{loading ? "—" : availableCount.toString().padStart(2, "0")}<span className="value-unit"> / {technicians.length.toString().padStart(2, "0")}</span></div>
                    <div className="summary-foot"><span className="metric-dot green-dot" /> Ready for assignment</div>
                  </article>
                </section>

                <section className="content-grid">
                  <article className="panel orders-panel">
                    <div className="panel-heading">
                      <div><h2>Work orders</h2><p>Keep an eye on active maintenance requests.</p></div>
                      <a className="text-button" href="#work-orders">View all <Icon name="chevron" size={15} /></a>
                    </div>
                    <WorkOrderTable orders={sortedOrders} loading={loading} />
                    <div className="panel-footer"><span>Showing <strong>{loading ? "—" : sortedOrders.length}</strong> work orders</span><a className="footer-link" href="#work-orders">View all <Icon name="chevron" size={15} /></a></div>
                  </article>

                  <article className="panel team-panel">
                    <div className="panel-heading team-heading"><div><h2>Technician availability</h2><p>Your on-shift maintenance team.</p></div><a className="team-total" href="#technician">Open view</a></div>
                    <div className="team-list">
                      {loading ? <div className="team-loading">Loading team…</div> : technicians.map((person) => (
                        <div className="team-member" key={person.name}>
                          <div className={`avatar ${person.name.toLowerCase()}`}>{person.name[0]}</div>
                          <div className="member-info"><strong>{person.name}</strong><small>Maintenance technician</small></div>
                          <span className={`availability ${person.availability.toLowerCase()}`}><span />{person.availability}</span>
                        </div>
                      ))}
                    </div>
                    <div className="team-note"><span className="note-icon">i</span><span>Availability updates as work orders are assigned.</span></div>
                  </article>
                </section>

                <section className="panel recommendations-panel">
                  <div className="panel-heading">
                    <div><h2>Priority recommendations</h2><p>High-priority tasks first; recommendations use current availability and assignments.</p></div>
                    <span className="team-total">DETERMINISTIC</span>
                  </div>
                  <div className="recommendation-list">
                    {recommendations.map((recommendation) => (
                      <article className="recommendation-row" key={recommendation.work_order_id}>
                        <div className="recommendation-main">
                          <PriorityBadge priority={recommendation.priority} />
                          <div><strong>{recommendation.issue}</strong><small>{recommendation.work_order_id} · {recommendation.location} · {recommendation.status}</small></div>
                        </div>
                        <div className="recommendation-detail">
                          <strong>{recommendation.recommended_technician || (recommendation.eligible_technicians.length ? "Choose explicitly" : "Supervisor review")}</strong>
                          <small>{recommendation.reason}</small>
                        </div>
                      </article>
                    ))}
                    {!loading && recommendations.length === 0 && <div className="inline-empty">No priority recommendations are available.</div>}
                  </div>
                </section>

                <section className="panel approval-preview">
                  <div className="panel-heading">
                    <div><h2>Pending reassignment approvals</h2><p>Supervisor review is required before assignments change.</p></div>
                    <a className="text-button" href="#approvals">Open approvals <Icon name="chevron" size={15} /></a>
                  </div>
                  {demoSession?.role === "supervisor" && pendingApprovals.length > 0
                    ? <div className="approval-empty compact-empty"><span className="approval-count">{pendingApprovals.length}</span><div><strong>{pendingApprovals.length} request{pendingApprovals.length === 1 ? "" : "s"} awaiting review</strong><small>Open the Supervisor Approvals view to decide.</small></div></div>
                    : <div className="approval-empty compact-empty"><span className="approval-check"><Icon name="check" size={17} /></span><div><strong>{demoSession?.role === "supervisor" ? "No requests awaiting review" : "Supervisor review is simulated"}</strong><small>{demoSession?.role === "supervisor" ? "New reassignment requests will appear here." : "Switch to the simulated Supervisor role to review requests."}</small></div></div>}
                </section>
              </>
            )}
          </>
        )}

        {route.view === "technician" && (
          <>
            <section className="page-heading">
              <div><div className="eyebrow">FRONTLINE WORKSPACE</div><h1>Technician view</h1><p>Check assignments and get ready for the next task.</p></div>
              <span className="availability technician-availability"><span />{selectedMember?.availability || "Availability unknown"}</span>
            </section>
            {error ? <div className="error-state page-error" role="alert"><strong>Couldn’t load technician data</strong><span>{error}</span><button className="text-button" onClick={loadDashboard}><Icon name="refresh" size={16} /> Try again</button></div> : (
              <section className="technician-workspace">
                <article className="panel technician-panel">
                  <div className="technician-panel-heading"><div><span className="eyebrow">DEMO TECHNICIAN</span><h2>Who’s on this device?</h2></div><span className="team-total">{technicians.length} technicians</span></div>
                  <div className="technician-switcher" role="group" aria-label="Choose a technician">
                    {orderedTechnicians.map((person) => (
                      <button key={person.name} className={`technician-option${selectedTechnician === person.name ? " active" : ""}`} onClick={() => switchDemoIdentity(`technician:${person.name}`)} aria-pressed={selectedTechnician === person.name} disabled={sessionLoading}>
                        <span className={`avatar ${person.name.toLowerCase()}`}>{person.name[0]}</span><span>{person.name}</span>
                      </button>
                    ))}
                    {!loading && technicians.length === 0 && <div className="inline-empty">No technicians available.</div>}
                  </div>
                  <div className="technician-selected">
                    <div className={`avatar ${selectedTechnician.toLowerCase()} selected-avatar`}>{selectedTechnician[0]}</div>
                    <div><span className="eyebrow">SIGNED IN AS</span><h2>{selectedTechnician}</h2><p>Maintenance technician · Central facility</p></div>
                    <span className={`availability ${selectedMember?.availability.toLowerCase() || "unknown"}`}><span />{selectedMember?.availability || "Unknown"}</span>
                  </div>
                </article>

                {loading ? <div className="panel assignment-loading">Loading assignments…</div> : (
                  <div className="assignment-grid">
                    <AssignmentCard title="CURRENT ASSIGNED WORK ORDER" order={currentOrder} emptyMessage="No work order is currently in progress." />
                    <AssignmentCard title="NEXT PENDING ASSIGNMENT" order={nextOrder} emptyMessage="There are no other pending assignments for this technician." />
                  </div>
                )}

                {demoSession
                  ? <VoiceAssistant key={`${selectedTechnician}:${demoSession.access_token}`} technician={selectedTechnician} sessionToken={demoSession.access_token} />
                  : <div className="panel assignment-loading">{sessionLoading ? "Starting the simulated technician session…" : "Voice requests are unavailable until a demo session is active."}</div>}
              </section>
            )}
          </>
        )}

        {route.view === "work-orders" && (
          <>
            <section className="page-heading">
              <div><div className="eyebrow">SUPERVISOR WORKSPACE</div><h1>Work orders</h1><p>Review task details and current assignments.</p></div>
              <span className="team-total">{loading ? "—" : `${workOrders.length} total`}</span>
            </section>
            {error ? <div className="error-state page-error" role="alert"><strong>Couldn’t load work orders</strong><span>{error}</span><button className="text-button" onClick={loadDashboard}><Icon name="refresh" size={16} /> Try again</button></div> : (
              <article className="panel standalone-panel">
                <div className="panel-heading"><div><h2>All work orders</h2><p>Select a work order to inspect its details.</p></div><button className="text-button" onClick={loadDashboard} disabled={loading}><Icon name="refresh" size={16} /> Refresh</button></div>
                <WorkOrderTable orders={sortedOrders} loading={loading} />
                <div className="panel-footer"><span>Showing <strong>{loading ? "—" : sortedOrders.length}</strong> work orders</span></div>
              </article>
            )}
          </>
        )}

        {route.view === "work-order-detail" && (
          <section className="detail-view">
            <a className="back-link" href="#work-orders"><Icon name="back" size={17} /> Back to work orders</a>
            <div className="page-heading detail-heading"><div><div className="eyebrow">SUPERVISOR WORKSPACE</div><h1>Work order details</h1><p>Review the request and its current assignment.</p></div></div>
            {detailLoading ? <article className="panel detail-loading">Loading work order details…</article> : detailError ? (
              <div className="error-state page-error" role="alert"><strong>Couldn’t load work order</strong><span>{detailError}</span><a className="text-button" href="#work-orders"><Icon name="back" size={16} /> Back to work orders</a></div>
            ) : detail && (
              <article className="panel detail-panel">
                <div className="detail-panel-top"><div><span className="eyebrow">WORK ORDER</span><h2>{detail.id}</h2></div><StatusBadge status={detail.status} /></div>
                <div className="detail-issue"><span className={`issue-marker marker-${detail.priority.toLowerCase()}`} /><div><span className="eyebrow">ISSUE DESCRIPTION</span><h3>{detail.issue}</h3></div></div>
                <div className="detail-fields">
                  <div className="detail-field"><span>LOCATION</span><strong>{detail.location}</strong></div>
                  <div className="detail-field"><span>PRIORITY</span><strong><PriorityBadge priority={detail.priority} /></strong></div>
                  <div className="detail-field"><span>ASSIGNED TECHNICIAN</span><strong>{detail.technician ? <span className="detail-assignee"><span className={`avatar ${detail.technician.toLowerCase()}`}>{detail.technician[0]}</span>{detail.technician}</span> : "Unassigned"}</strong></div>
                  <div className="detail-field"><span>CURRENT STATUS</span><strong><StatusBadge status={detail.status} /></strong></div>
                </div>
                <div className="detail-panel-footer"><span>Assignment changes require supervisor approval.</span><a className="text-button" href="#approvals">View approvals <Icon name="chevron" size={15} /></a></div>
              </article>
            )}
          </section>
        )}

        {route.view === "approvals" && (
          <>
            <section className="page-heading">
              <div><div className="eyebrow">SUPERVISOR WORKSPACE · SIMULATED ROLE</div><h1>Reassignment approvals</h1><p>Review proposed changes before any assignment is updated.</p></div>
              <span className="team-total">{demoSession?.role === "supervisor" ? `${pendingApprovals.length} awaiting review` : "Supervisor role required"}</span>
            </section>
            {demoSession?.role !== "supervisor" ? (
              <article className="panel simulated-role-notice">
                <strong>Supervisor role required</strong>
                <p>Switch to the simulated Supervisor role in the header to review approval requests. Demo role switching is not production authentication.</p>
              </article>
            ) : (
              <>
                {approvalsError && <div className="error-state page-error" role="alert"><strong>Couldn’t load supervisor review data</strong><span>{approvalsError}</span><button className="text-button" onClick={() => setApprovalReload((current) => current + 1)}><Icon name="refresh" size={16} /> Try again</button></div>}
                {approvalActionError && <div className="approval-action-error" role="alert">{approvalActionError}</div>}
                <article className="panel standalone-panel approvals-panel">
                  <div className="panel-heading"><div><h2>Pending requests</h2><p>Only the simulated supervisor session can approve or reject.</p></div></div>
                  {approvalsLoading ? <div className="detail-loading">Loading approval requests…</div> : pendingApprovals.length
                    ? <div className="approval-request-list">{pendingApprovals.map((request) => <ApprovalRequestCard key={request.id} request={request} canDecide busy={busyApprovalId === request.id} onDecision={handleApprovalDecision} />)}</div>
                    : <div className="approval-empty"><span className="approval-check"><Icon name="check" size={19} /></span><div><strong>No reassignment requests awaiting review</strong><small>Confirmed technician requests will appear here for supervisor review.</small></div></div>}
                </article>

                <article className="panel standalone-panel approvals-panel">
                  <div className="panel-heading"><div><h2>Decided requests</h2><p>Final outcomes and supervisor notes remain visible for review.</p></div></div>
                  {decidedApprovals.length
                    ? <div className="approval-request-list">{decidedApprovals.map((request) => <ApprovalRequestCard key={request.id} request={request} canDecide={false} busy={false} onDecision={handleApprovalDecision} />)}</div>
                    : <div className="approval-empty compact-empty"><span className="approval-check"><Icon name="check" size={17} /></span><div><strong>No decisions recorded yet</strong><small>Approved and rejected requests will be listed here.</small></div></div>}
                </article>

                <article className="panel standalone-panel audit-panel">
                  <div className="panel-heading"><div><h2>Audit history</h2><p>Request creation, cancellations, and supervisor decisions.</p></div></div>
                  {auditEvents.length
                    ? <div className="audit-event-list">{auditEvents.map((event) => (
                      <div className="audit-event" key={event.id}>
                        <div><strong>{event.event_type.replaceAll("_", " ")}</strong><small>{event.entity_type} {event.entity_id} · {event.actor}</small></div>
                        <time>{formatTimestamp(event.created_at)}</time>
                      </div>
                    ))}</div>
                    : <div className="approval-empty compact-empty"><span className="approval-check"><Icon name="check" size={17} /></span><div><strong>No audit events yet</strong><small>Workflow events will be recorded here.</small></div></div>}
                </article>
              </>
            )}
          </>
        )}

        <footer className="page-footer"><span><span className="footer-pulse" /> All systems running smoothly</span><span>VoiceOps prototype <b>·</b> Stage 4</span></footer>
      </main>
    </div>
  );
}

export default App;
