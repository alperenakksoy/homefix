/**
 * /architecture — the live pipeline view.
 *
 * It does not run anything itself: it LISTENS to GET /rag/events (Server-Sent Events). Every RAG stage
 * the n8n workflow calls publishes its output there, so a question asked in the app (or below) is drawn
 * here stage by stage, as it happens. Language-model time = time between "compress" and "answer".
 *
 * Several people can ask at once: every event carries the run id and the asking browser's live id, the page
 * keeps the recent runs apart, and by default follows this browser's own questions ("Mine"), never jumping
 * to someone else's question halfway through yours.
 */
import { useEffect, useMemo, useState } from "react";
import { listCategories, liveId } from "../api/client";
import { ragStats } from "../api/rag";
import type { Candidate, IndexStats, RagState } from "../api/rag";
import type { Category, DiagnoseResponse } from "../api/types";
import Compare from "./Compare";
import Icon from "./Icon";
import Playground from "./Playground";

/* ------------------------------------------------------------------ events */
type EvStage = "image" | "understand" | "retrieve" | "rerank" | "compress" | "answer";
interface RunEvent { run_id: string; stage: EvStage; t: number; ms: number | null; client: string | null; data: any; replay?: boolean }
interface ImageResult { manual_id: string; brand?: string; model?: string; page_no: number; similarity: number; page_image_url: string }
interface AnswerData { response: DiagnoseResponse; llm_text: string | null; llm_error: string | null; llm_skipped: boolean; cached?: boolean }
interface Run { id: string; client: string | null; started: number; events: Partial<Record<EvStage, RunEvent>>; replay: boolean }
type Runs = Record<string, Run>;
const MAX_RUNS = 10;
const photoKey = (client: string | null) => `photo-${client || "anon"}`;

/** Same bookkeeping as the server (src/homefix/events.py): runs kept apart by run id. */
function reduceRuns(runs: Runs, ev: RunEvent): Runs {
  const next = { ...runs };
  const fresh = (id: string): Run => ({ id, client: ev.client, started: ev.t, events: {}, replay: !!ev.replay });
  if (ev.stage === "understand") {
    const pending = next[photoKey(ev.client)];                  // this browser's photo search, just before
    delete next[photoKey(ev.client)];
    next[ev.run_id] = pending && ev.t - pending.started < 180 ? { ...pending, id: ev.run_id } : fresh(ev.run_id);
  }
  const run = next[ev.run_id] ?? fresh(ev.run_id);
  next[ev.run_id] = { ...run, events: { ...run.events, [ev.stage]: ev }, replay: run.replay && !!ev.replay };
  const keep = Object.values(next).sort((a, b) => b.started - a.started).slice(0, MAX_RUNS);
  return Object.fromEntries(keep.map((r) => [r.id, r]));
}

/* ------------------------------------------------------------------ nodes */
type NodeId = "question" | "photo" | "understand" | "retrieve" | "rerank" | "compress" | "generate" | "verify" | "answer";
type Status = "idle" | "run" | "done" | "skip" | "warn";
type Kind = "io" | "rules" | "local" | "llm";
const KIND_LABEL: Record<Kind, string> = { io: "", rules: "Code", local: "Local model", llm: "Language model" };
const NODES: { id: NodeId; title: string; icon: string; kind: Kind; blurb: string }[] = [
  { id: "question", title: "Question", icon: "question", kind: "io", blurb: "What the user typed in the app, plus the category they picked." },
  { id: "photo", title: "Photo", icon: "image", kind: "local", blurb: "CLIP finds manual pages that look like the photo; a vision model reads the error code from it." },
  { id: "understand", title: "Understand", icon: "text", kind: "rules", blurb: "Rules read the question: error code, brand, model and appliance. No model involved." },
  { id: "retrieve", title: "Retrieve", icon: "database", kind: "local", blurb: "Three searches over the indexed chunks (keywords, meaning, exact error code), fused by rank." },
  { id: "rerank", title: "Rerank", icon: "bars", kind: "local", blurb: "A small cross-encoder reads question and chunk together and scores relevance from 0 to 1." },
  { id: "compress", title: "Compress", icon: "scissors", kind: "local", blurb: "Only the sentences that answer the question are kept, packed into a fixed token budget." },
  { id: "generate", title: "Generate", icon: "sparkle", kind: "llm", blurb: "The only language-model step: one call turns the numbered sources into steps." },
  { id: "verify", title: "Verify", icon: "shield", kind: "rules", blurb: "Code checks every step against its source and computes confidence from the retrieval scores." },
  { id: "answer", title: "Answer", icon: "answer", kind: "io", blurb: "What the app shows: diagnosis, cited steps, evidence." },
];

function ago(t: number): string {
  const s = Math.max(0, Math.round(Date.now() / 1000 - t));
  return s < 60 ? "just now" : s < 3600 ? `${Math.round(s / 60)} min ago` : `${Math.round(s / 3600)} h ago`;
}
const fmt = (n?: number | null) => (n ?? 0).toLocaleString("en-US");
const secs = (ms?: number | null) => (ms == null ? "" : ms >= 1000 ? `${(ms / 1000).toFixed(1)} s` : `${Math.round(ms)} ms`);
function label(c: { source?: string; brand?: string; model?: string; manual_id?: string; page_no?: number; title?: string }) {
  if (c.source === "forum") return `Community · ${(c.title ?? "").slice(0, 32)}`;
  return `${[c.brand, c.model].filter(Boolean).join(" ") || c.manual_id} · p.${c.page_no}`;
}

/** Everything the page shows, derived from the events of one run. */
function derive(run: Run | null) {
  const e = run?.events ?? {};
  const s1 = e.understand?.data as (RagState & { gas?: boolean }) | undefined;
  const s2 = e.retrieve?.data as RagState | undefined;
  const s3 = e.rerank?.data as RagState | undefined;
  const s4 = e.compress?.data as RagState | undefined;
  const ans = e.answer?.data as AnswerData | undefined;
  const photo = e.image?.data?.results as ImageResult[] | undefined;
  const gas = !!s1?.gas;
  const enough = s4?.context?.enough_evidence;
  const llmMs = ans && e.compress && enough ? (e.answer!.t - e.compress.t) * 1000 - (e.answer!.ms ?? 0) : null;

  const st: Record<NodeId, Status> = { question: "idle", photo: "idle", understand: "idle", retrieve: "idle", rerank: "idle",
                                       compress: "idle", generate: "idle", verify: "idle", answer: "idle" };
  const ms: Partial<Record<NodeId, number | null>> = {};
  if (run) {
    st.question = "done";
    st.photo = photo ? (s1 ? "done" : "run") : "skip";
    const order: [NodeId, unknown, number | null | undefined][] = [
      ["understand", s1, e.understand?.ms], ["retrieve", s2, e.retrieve?.ms], ["rerank", s3, e.rerank?.ms], ["compress", s4, e.compress?.ms]];
    let prevDone = !photo || !!s1;
    for (const [id, data, m] of order) {
      if (gas && id !== "understand") { st[id] = "skip"; continue; }
      st[id] = data ? "done" : prevDone ? "run" : "idle";
      ms[id] = m ?? null;
      prevDone = !!data;
    }
    if (gas) { st.generate = "skip"; st.verify = "skip"; st.answer = "done"; }
    else if (s4) {
      st.generate = !enough ? "skip" : ans ? (ans.llm_error ? "warn" : "done") : "run";
      ms.generate = llmMs;
      st.verify = ans ? "done" : !enough ? "run" : "idle";
      ms.verify = e.answer?.ms ?? null;
      st.answer = ans ? "done" : "idle";
    }
  }
  return { s1, s2, s3, s4, ans, photo, gas, enough, llmMs, st, ms };
}

/* ------------------------------------------------------------------ page */
const TABS = [
  { id: "live", label: "Live pipeline", icon: "flow" },
  { id: "compare", label: "With and without RAG", icon: "layers" },
  { id: "playground", label: "Break the RAG", icon: "scissors" },
] as const;
type Tab = (typeof TABS)[number]["id"];
const tabFromUrl = (): Tab => TABS.find((t) => "#" + t.id === window.location.hash)?.id ?? "live";

export default function ArchitecturePage() {
  const [tab, setTab] = useState<Tab>(tabFromUrl);              // in the URL, so a tab can be linked to
  useEffect(() => {
    const onHash = () => setTab(tabFromUrl());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);
  const [stats, setStats] = useState<IndexStats | null>(null);
  const [categories, setCategories] = useState<Category[]>([]);
  const [runs, setRuns] = useState<Runs>({});
  const [mode, setMode] = useState<"mine" | "all">("mine");
  const [pinned, setPinned] = useState<string | null>(null);   // a run the user clicked: stop following
  const [conn, setConn] = useState<"connecting" | "live" | "down">("connecting");
  const [focus, setFocus] = useState<NodeId>("understand");
  const [follow, setFollow] = useState(true);
  const [hover, setHover] = useState<string | null>(null);
  const [text, setText] = useState("");
  const [cat, setCat] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const [askError, setAskError] = useState<string | null>(null);

  useEffect(() => {
    document.title = "HomeFix · Architecture";
    ragStats().then(setStats).catch(() => {});
    listCategories().then(setCategories).catch(() => {});
    // Live updates: Server-Sent Events, or polling when a proxy (e.g. a Cloudflare tunnel) holds the stream back.
    let last = 0, gotData = false, poll: number | undefined, stopped = false;
    const onEvent = (ev: RunEvent) => {
      gotData = true;
      last = Math.max(last, ev.t);
      setRuns((r) => reduceRuns(r, ev));
    };
    const es = new EventSource("/rag/events");
    es.onopen = () => setConn("live");
    es.onerror = () => { if (!poll) setConn("down"); };
    es.onmessage = (m) => onEvent(JSON.parse(m.data) as RunEvent);
    const startPolling = async () => {
      es.close();
      let first = true;
      const tick = async () => {
        try {
          const r = await fetch(`/rag/events/poll?since=${last}`);
          const evs = (await r.json()) as RunEvent[];
          evs.forEach((ev) => onEvent(first ? { ...ev, replay: true } : ev));
          first = false;
          setConn("live");
        } catch { setConn("down"); }
        if (!stopped) poll = window.setTimeout(tick, 1000);
      };
      tick();
    };
    // Replayed events arrive at once on a direct connection; nothing after 4 s = a buffering proxy.
    const probe = window.setTimeout(() => { if (!gotData) startPolling(); }, 4000);
    return () => { stopped = true; es.close(); clearTimeout(probe); if (poll) clearTimeout(poll); };
  }, []);

  const me = useMemo(() => liveId(), []);
  const ordered = useMemo(() => Object.values(runs).filter((r) => r.events.understand || r.events.image)
                                      .sort((a, b) => b.started - a.started), [runs]);
  const mine = ordered.filter((r) => r.client === me);
  // Which run to show: the one the user clicked, else the newest of mine (or of everyone).
  const shown = (pinned && runs[pinned]) || (mode === "mine" ? mine[0] ?? ordered[0] : ordered[0]) || null;
  const run = shown;
  const runId = run?.id;
  useEffect(() => { setFollow(true); }, [runId]);           // a new run to show: follow its stages again
  const d = useMemo(() => derive(run), [run]);

  // Follow the action: focus the stage that is running (or just finished).
  useEffect(() => {
    if (!follow || !run) return;
    const order: NodeId[] = ["photo", "understand", "retrieve", "rerank", "compress", "generate", "verify"];
    const running = order.find((id) => d.st[id] === "run");
    const lastDone = [...order].reverse().find((id) => d.st[id] === "done" || d.st[id] === "warn");
    const next = running ?? lastDone;
    if (next) setFocus(next);
  }, [d, follow, run]);

  async function ask() {
    setSending(true); setAskError(null);
    try {
      const form = new FormData();
      form.append("text", text);
      form.append("client_id", me);
      if (cat) form.append("appliance_type", cat);
      setPinned(null);
      const r = await fetch("/api/diagnose", { method: "POST", body: form });
      if (!r.ok) throw new Error(`n8n answered HTTP ${r.status}. Is workflow 04 active?`);
      await r.json();
    } catch (e) {
      setAskError(e instanceof Error ? e.message : String(e));
    } finally {
      setSending(false);
    }
  }

  const question = d.s1?.query.question ?? (run ? "…" : "");
  const sys = stats?.system_prompt_tokens ?? 0;

  return (
    <div className="ap">
      <header className="topbar">
        <div className="topbar-inner wide">
          <a className="wordmark" href="/"><Icon name="wrench" size={18} /> HomeFix</a>
          <span className="crumb">Architecture</span>
          <span className={"live " + conn}><i />{conn === "live" ? "Live" : conn === "connecting" ? "Connecting…" : "Reconnecting…"}</span>
          <a className="button subtle" href="/" target="_blank" rel="noopener noreferrer"><span>Open the app</span> <Icon name="external" size={14} /></a>
        </div>
      </header>

      <div className="ap-wrap">
        <nav className="segmented ap-tabs" aria-label="Views">
          {TABS.map((t) => (
            <button key={t.id} className={tab === t.id ? "on" : ""} aria-current={tab === t.id ? "page" : undefined}
                    onClick={() => { window.location.hash = t.id; }}><Icon name={t.icon} size={15} /><span>{t.label}</span></button>
          ))}
        </nav>
        {/* Compare stays mounted: its answers cost model calls, so switching tabs must not lose them */}
        <div hidden={tab !== "compare"}><Compare categories={categories} /></div>
        {tab === "playground" && <Playground categories={categories} />}
        <div hidden={tab !== "live"}>
        <section className="ap-hero">
          <h1>Watch a question become an answer.</h1>
          <p className="lede">Ask something in the app and this page draws every step as it happens: what the retrieval found, how much
            text it kept, and the one moment a language model is used.</p>
          <div className="ap-ask">
            <input className="field" value={text} onChange={(e) => setText(e.target.value)} placeholder="Or ask here, e.g. My Bosch dishwasher shows E:21-30"
                   onKeyDown={(e) => { if (e.key === "Enter" && text.trim() && !sending) ask(); }} aria-label="Question" />
            <select className="field select" value={cat ?? ""} onChange={(e) => setCat(e.target.value || null)} aria-label="Category">
              <option value="">Any appliance</option>
              {categories.filter((c) => c.builtin).map((c) => <option key={c.id} value={c.id}>{c.label}</option>)}
            </select>
            <button className="button primary" onClick={ask} disabled={sending || !text.trim()}>{sending ? "Running…" : "Ask"}</button>
          </div>
          {askError && <p className="notice">{askError}</p>}
          <div className="legend">
            {(["rules", "local", "llm"] as Kind[]).map((k) => <span key={k} className={"legend-item k-" + k}><i />{KIND_LABEL[k]}</span>)}
          </div>
        </section>

        {ordered.length > 0 && (
          <section className="runs-bar">
            <div className="runs-head">
              <b>Recent questions</b>
              <nav className="segmented small" aria-label="Follow">
                <button className={mode === "mine" ? "on" : ""} onClick={() => { setMode("mine"); setPinned(null); }}>Mine</button>
                <button className={mode === "all" ? "on" : ""} onClick={() => { setMode("all"); setPinned(null); }}>Everyone</button>
              </nav>
              {pinned && <button className="link" onClick={() => setPinned(null)}>Follow the newest again</button>}
            </div>
            <div className="runs">
              {(mode === "mine" && mine.length ? mine : ordered).map((r) => {
                const rd = derive(r);
                const stage = NODES.find((n) => rd.st[n.id] === "run");
                const q = (r.events.understand?.data as RagState | undefined)?.query.question ?? "Reading the photo…";
                return (
                  <button key={r.id} className={"run-chip" + (r.id === run?.id ? " on" : "") + (stage ? " active" : "")}
                          onClick={() => setPinned(r.id)}>
                    <span className="who">{r.client === me ? "You" : "Someone else"}</span>
                    <span className="rq">{q}</span>
                    <span className="rs">{stage ? <><span className="spinner" /> {stage.title}</>
                      : rd.ans ? `${Math.round(rd.ans.response.confidence * 100)}% · ${ago(r.started)}` : rd.gas ? "safety answer" : ago(r.started)}</span>
                  </button>
                );
              })}
            </div>
            {mode === "mine" && !mine.length && <p className="meta">You haven't asked anything yet: showing everyone's questions.</p>}
          </section>
        )}

        {/* ------------------------------ the diagram ------------------------------ */}
        <section className="canvas-card">
          <div className="canvas-head">
            <div>
              <p className="eyebrow">{run ? `${run.client === me ? "Your question" : "Someone else's question"} · ${run.replay ? "earlier" : "live"}` : "Waiting"}</p>
              <h2 className="q-title">{question || "Ask a question in the app to see it flow through here."}</h2>
            </div>
            {d.llmMs != null && <span className="chip-static">language model: {secs(d.llmMs)}</span>}
          </div>
          <div className="canvas">
            <div className="pipeline">
              {NODES.map((n, i) => {
                if (n.id === "photo" && !d.photo) return null;
                const status = d.st[n.id];
                const nextNode = NODES.slice(i + 1).find((x) => x.id !== "photo" || d.photo);
                return (
                  <div key={n.id} className="pipe-step">
                    <button className={`pnode k-${n.kind} s-${status}` + (focus === n.id ? " focus" : "")}
                            onClick={() => { setFocus(n.id); setFollow(false); }}>
                      <span className="pnode-top">
                        <span className="pnode-icon"><Icon name={n.icon} size={18} /></span>
                        <span className="pnode-time">{status === "skip" ? "skipped" : status === "run" ? <span className="spinner" /> : secs(d.ms[n.id])}</span>
                      </span>
                      <b>{n.title}</b>
                      {n.kind !== "io" && <small>{KIND_LABEL[n.kind]}</small>}
                      <Mini id={n.id} d={d} sys={sys} question={question} min={stats?.settings.min_relevance ?? 0.2} />
                    </button>
                    {nextNode && <Edge from={n.id} to={nextNode.id} d={d} sys={sys} />}
                    {n.id === "retrieve" && (
                      <div className={"db-node" + (status === "run" ? " active" : "")}>
                        <Icon name="database" size={16} />
                        <span><b>Qdrant</b>{stats ? ` ${fmt(stats.collections.manuals.points)} chunks` : ""}</span>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          </div>

          <div className="detail">
            <div className="detail-main">
              <NodeHeader id={focus} />
              {focus === "question" && <QuestionPanel s={d.s1} />}
              {focus === "photo" && <PhotoPanel photo={d.photo} s={d.s1} />}
              {focus === "understand" && <Understand s={d.s1} gas={d.gas} />}
              {focus === "retrieve" && <Retrieve s={d.s2} hover={hover} onHover={setHover} />}
              {focus === "rerank" && <Rerank s={d.s3} min={stats?.settings.min_relevance ?? 0.2} hover={hover} onHover={setHover} />}
              {focus === "compress" && <Compress s={d.s4} budget={stats?.settings.context_tokens ?? 600} sys={sys} />}
              {focus === "generate" && <Generate status={d.st.generate} s={d.s4} sys={sys} ans={d.ans} llmMs={d.llmMs} model={stats?.models.llm} />}
              {(focus === "verify" || focus === "answer") && <Ground ans={d.ans} gas={d.gas} />}
            </div>
            <TokenLedger ctx={d.s4?.context} sys={sys} status={d.st.generate} />
          </div>
        </section>

        {stats && <IndexSection stats={stats} />}
        </div>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ diagram pieces */
function Mini({ id, d, sys, question, min }: { id: NodeId; d: ReturnType<typeof derive>; sys: number; question: string; min: number }) {
  switch (id) {
    case "question":
      return question ? <span className="mini-text">{question}</span> : null;
    case "photo":
      return d.photo ? <span className="mini-text">{d.photo.length} similar pages{d.s1?.input?.photo ? ` · read ${(d.s1.input.photo as any).error_code ?? "no code"}` : ""}</span> : null;
    case "understand": {
      const q = d.s1?.query;
      if (!q) return null;
      const chips = [...q.error_codes, q.brand, q.appliance_type].filter(Boolean) as string[];
      return <span className="mini-chips">{chips.length ? chips.map((c) => <i key={c}>{c}</i>) : <em>no code or brand</em>}</span>;
    }
    case "retrieve": {
      const l = d.s2?.retrieval?.lanes;
      if (!l) return null;
      return (
        <span className="mini-lanes">
          {[["K", "bm25"], ["M", "dense"], ["E", "code"]].map(([k, id]) => (
            <span key={id}><i className={"lm lm-" + id}>{k}</i><b style={{ width: `${((l[id] ?? 0) / 20) * 100}%` }} /></span>
          ))}
        </span>
      );
    }
    case "rerank": {
      const c = d.s3?.candidates?.manual.slice(0, 12);
      if (!c) return null;
      return (
        <span className="mini-spark">
          {c.map((x, i) => <i key={i} className={(x.relevance ?? 0) < min ? "low" : ""} style={{ height: `${Math.max(4, (x.relevance ?? 0) * 100)}%` }} />)}
          <b style={{ bottom: `${min * 100}%` }} />
        </span>
      );
    }
    case "compress": {
      const t = d.s4?.context?.tokens;
      if (!t) return null;
      return (
        <span className="mini-funnel">
          <span><i style={{ width: "100%" }} /><em>{fmt(t.retrieved)}</em></span>
          <span><i className="kept" style={{ width: `${Math.max(3, (t.context / Math.max(t.retrieved, 1)) * 100)}%` }} /><em>{fmt(t.context)} kept</em></span>
        </span>
      );
    }
    case "generate":
      if (d.st.generate === "skip") return <span className="mini-text">no call · 0 tokens</span>;
      return d.s4?.context ? <span className="mini-text strong">{fmt(d.s4.context.tokens.prompt + sys)} tokens in</span> : null;
    case "verify":
      if (!d.ans) return null;
      return <span className="mini-ring" style={{ ["--p" as string]: Math.round(d.ans.response.confidence * 100) }}><b>{Math.round(d.ans.response.confidence * 100)}</b></span>;
    case "answer":
      if (d.gas) return <span className="mini-text">fixed safety advice</span>;
      return d.ans ? <span className="mini-text">{d.ans.response.steps.length} cited steps</span> : null;
    default:
      return null;
  }
}

function Edge({ from, to, d, sys }: { from: NodeId; to: NodeId; d: ReturnType<typeof derive>; sys: number }) {
  const target = d.st[to];
  // [value, unit], stacked so it fits the gap between two nodes
  const labels: Partial<Record<NodeId, [string, string] | null>> = {
    question: d.s1 ? ["text", ""] : null,
    photo: d.photo ? ["code", "read"] : null,
    understand: d.s1 ? ["query", ""] : null,
    retrieve: d.s2?.candidates ? [String(d.s2.candidates.manual.length), "chunks"] : null,
    rerank: d.s3?.candidates ? [String(d.s3.candidates.manual.filter((c) => (c.relevance ?? 0) >= 0.2).length), "pass"] : null,
    compress: d.s4?.context ? (d.enough ? [fmt(d.s4.context.tokens.prompt + sys), "tokens"] : ["0", "tokens"]) : null,
    generate: d.ans && d.st.generate !== "skip" ? [String(d.ans.response.steps.length), "steps"] : null,
    verify: d.ans ? [`${Math.round(d.ans.response.confidence * 100)}%`, "sure"] : null,
  };
  const cls = target === "run" ? "flow" : target === "done" || target === "warn" ? "done" : target === "skip" ? "skip" : "";
  return (
    <div className={"edge " + cls + (to === "generate" || from === "generate" ? " llm" : "")}>
      <span className="edge-line" />
      {labels[from] && <span className="edge-label"><b>{labels[from]![0]}</b>{labels[from]![1] && <small>{labels[from]![1]}</small>}</span>}
    </div>
  );
}

function NodeHeader({ id }: { id: NodeId }) {
  const n = NODES.find((x) => x.id === id)!;
  return (
    <div className="stage-head">
      {n.kind !== "io" && <span className={"kind-tag k-" + n.kind}>{KIND_LABEL[n.kind]}</span>}
      <h3>{n.title}</h3>
      <p>{n.blurb}</p>
    </div>
  );
}

const Waiting = () => <p className="waiting">Waiting for this step. Ask a question in the app or above.</p>;

/* ------------------------------------------------------------------ detail panels */
function QuestionPanel({ s }: { s?: RagState }) {
  if (!s) return <Waiting />;
  const inp = s.input as Record<string, string | null>;
  return (
    <div className="fields">
      <div className="fieldbox wide"><span>Question</span><b className="wrap">{s.query.question}</b></div>
      <div className="fieldbox"><span>Category</span><b>{inp.category ?? "—"}</b></div>
      <div className="fieldbox"><span>Saved appliance</span><b className="wrap small">{inp.memory ? String(inp.memory).replace(/^The user's [^:]+: /, "") : "—"}</b></div>
      <div className="fieldbox"><span>Follow-up</span><b>{inp.follow_up ? "yes" : "no"}</b></div>
      <div className="fieldbox"><span>Photo</span><b>{inp.photo ? "yes" : "no"}</b></div>
    </div>
  );
}

function PhotoPanel({ photo, s }: { photo?: ImageResult[]; s?: RagState }) {
  if (!photo) return <p className="waiting">No photo with this question.</p>;
  const read = (s?.input?.photo ?? null) as Record<string, string | boolean | null> | null;
  return (
    <>
      <div className="thumbs">
        {photo.map((p) => (
          <a key={p.manual_id + p.page_no} href={p.page_image_url} target="_blank" rel="noopener noreferrer" className="thumb">
            <img src={p.page_image_url} alt={`Manual page ${p.page_no}`} />
            <span>{label({ ...p })}</span><small>CLIP similarity {p.similarity}</small>
          </a>
        ))}
      </div>
      {read ? (
        <div className="fields" style={{ marginTop: 12 }}>
          <div className="fieldbox"><span>Code read</span><b>{String(read.error_code ?? "—")}</b><small>vision model</small></div>
          <div className="fieldbox"><span>Brand</span><b>{String(read.brand ?? "—")}</b></div>
          <div className="fieldbox wide"><span>What it saw</span><b className="wrap small">{String(read.description ?? read.error ?? "—")}</b></div>
        </div>
      ) : <p className="waiting">The vision model is reading the photo…</p>}
    </>
  );
}

function Understand({ s, gas }: { s?: RagState; gas: boolean }) {
  if (!s) return <Waiting />;
  const q = s.query;
  const fields: [string, string | null, string | undefined][] = [
    ["Error code", q.error_codes.join(", ") || null, q.origin.error_code], ["Brand", q.brand, q.origin.brand],
    ["Model", q.model, q.origin.model], ["Appliance", q.appliance_type, q.origin.appliance_type]];
  return (
    <>
      {gas && <div className="callout warn"><Icon name="warning" /><div><b>Gas mentioned.</b> The workflow stops here and returns fixed
        safety advice: no retrieval, no language model.</div></div>}
      <div className="fields">
        {fields.map(([k, v, o]) => (
          <div key={k} className={"fieldbox" + (v ? "" : " empty")}><span>{k}</span><b>{v ?? "—"}</b>{o && <small>from {o}</small>}</div>
        ))}
        <div className="fieldbox wide"><span>Keyword query · BM25</span><code>{q.search_text}</code></div>
        <div className="fieldbox wide"><span>Meaning query · dense vector</span><code>{q.semantic_text}</code></div>
      </div>
    </>
  );
}

function Row({ c, hover, onHover, children }: { c: Candidate; hover: string | null; onHover: (k: string | null) => void; children: React.ReactNode }) {
  return <li className={"row" + (hover === c.cite ? " hl" : "")} onMouseEnter={() => onHover(c.cite)} onMouseLeave={() => onHover(null)}>{children}</li>;
}

const LANES = [{ id: "bm25", title: "Keywords", hint: "BM25" }, { id: "dense", title: "Meaning", hint: "bge-small" }, { id: "code", title: "Error code", hint: "exact match" }];

function Retrieve({ s, hover, onHover }: { s?: RagState; hover: string | null; onHover: (k: string | null) => void }) {
  if (!s?.candidates) return <Waiting />;
  const man = s.candidates.manual;
  const maxRrf = Math.max(...man.map((c) => c.rrf), 1e-9);
  return (
    <>
      <div className="chips-line">
        <span className="chip-static">Filter: {s.retrieval?.filter}</span>
        <span className="chip-static">{s.retrieval?.duplicates_merged} duplicate chunks merged</span>
        <span className="chip-static">{man.length} candidates kept</span>
      </div>
      <div className="lanes">
        {LANES.map((lane) => {
          const list = man.filter((c) => c.lanes[lane.id]).sort((a, b) => a.lanes[lane.id] - b.lanes[lane.id]).slice(0, 5);
          return (
            <div key={lane.id} className="lane">
              <div className="lane-head"><b>{lane.title}</b><span>{lane.hint} · {s.retrieval?.lanes[lane.id] ?? 0} hits</span></div>
              {list.length === 0 ? <p className="waiting small">No hits (no error code in the question).</p> : (
                <ol>{list.map((c) => (
                  <Row key={c.point_id + lane.id} c={c} hover={hover} onHover={onHover}>
                    <span className="rank">{c.lanes[lane.id]}</span><span className="name">{label(c)}</span>
                  </Row>))}
                </ol>)}
            </div>
          );
        })}
      </div>
      <div className="fused">
        <div className="lane-head"><b>Fused with Reciprocal Rank Fusion</b><span>score = Σ weight ÷ (60 + rank) · error-code lane weighs 2×</span></div>
        <ol>
          {man.slice(0, 6).map((c, i) => (
            <Row key={c.point_id + "f"} c={c} hover={hover} onHover={onHover}>
              <span className="rank">{i + 1}</span>
              <span className="name">{label(c)}{c.also_in?.length ? <em> +{c.also_in.length} identical</em> : null}</span>
              <span className="lanes-mini">{Object.keys(c.lanes).map((l) => <i key={l} className={"lm lm-" + l}>{l === "bm25" ? "K" : l === "dense" ? "M" : "E"}</i>)}</span>
              <span className="bar"><i style={{ width: `${(c.rrf / maxRrf) * 100}%` }} /></span>
              <span className="num">{c.rrf.toFixed(4)}</span>
            </Row>
          ))}
        </ol>
      </div>
    </>
  );
}

function Rerank({ s, min, hover, onHover }: { s?: RagState; min: number; hover: string | null; onHover: (k: string | null) => void }) {
  if (!s?.candidates) return <Waiting />;
  return (
    <div className="fused">
      <div className="lane-head"><b>Relevance from the cross-encoder</b><span>below {min.toFixed(2)} is not evidence · order = retrieval rank fused with rerank rank</span></div>
      <ol>
        {s.candidates.manual.slice(0, 10).map((c, i) => {
          const low = (c.relevance ?? 0) < min;
          return (
            <Row key={c.point_id + "r"} c={c} hover={hover} onHover={onHover}>
              <span className="rank">{i + 1}</span>
              <span className={"name" + (low ? " dim" : "")}>{label(c)}<em> retrieval #{c.retrieval_rank} · cross-encoder #{c.rerank_rank}</em></span>
              <span className={"bar rel" + (low ? " low" : "")}><i style={{ width: `${(c.relevance ?? 0) * 100}%` }} /><b className="threshold" style={{ left: `${min * 100}%` }} /></span>
              <span className="num">{(c.relevance ?? 0).toFixed(2)}</span>
            </Row>
          );
        })}
      </ol>
    </div>
  );
}

function Compress({ s, budget, sys }: { s?: RagState; budget: number; sys: number }) {
  const ctx = s?.context;
  if (!ctx) return <Waiting />;
  return (
    <>
      <div className="meter-block">
        <div className="meter-head"><span>Token budget</span><b>{fmt(ctx.tokens.context)} / {fmt(budget)}</b></div>
        <div className="meter"><i style={{ width: `${Math.min(100, (ctx.tokens.context / budget) * 100)}%` }} /></div>
      </div>
      {ctx.sources.length === 0 ? (
        <p className="waiting">Nothing passed the relevance threshold, so there is nothing to send, and no language-model call.</p>
      ) : (
        <div className="sources">
          {ctx.sources.map((src) => (
            <article key={src.sid} className={"source" + (src.source === "forum" ? " forum" : "")}>
              <header><span className="sid">{src.sid}</span><b>{label(src)}</b><span className="tag">{src.how}</span><span className="num">{src.tokens} tokens</span></header>
              <p>{src.passage}</p>
              {src.also_in?.length ? <small>Same text in {src.also_in.length} other manual{src.also_in.length > 1 ? "s" : ""}, sent once.</small> : null}
            </article>
          ))}
        </div>
      )}
      <details className="prompt">
        <summary>Exact prompt sent to the language model · {fmt(ctx.tokens.prompt)} tokens + {fmt(sys)} system</summary>
        <pre>{ctx.prompt}</pre>
      </details>
    </>
  );
}

function Generate({ status, s, sys, ans, llmMs, model }: { status: Status; s?: RagState; sys: number; ans?: AnswerData; llmMs: number | null; model?: string }) {
  if (status === "skip" && ans?.response.answer_mode === "danger") return <div className="callout warn"><Icon name="warning" /><div><b>No
    language-model call.</b> The photo shows dangerous damage, so a fixed safety rule answered. Tokens used: 0.</div></div>;
  if (status === "skip") return <div className="callout"><Icon name="check" /><div><b>No language-model call.</b> Retrieval found no relevant
    evidence, so the pipeline answered "not found" by itself. Tokens used: 0.</div></div>;
  if (status === "run") return <p className="waiting"><span className="spinner" /> The language model is writing the answer…</p>;
  if (!ans || !s?.context) return <Waiting />;
  if (ans.cached) return (
    <>
      <div className="callout"><Icon name="check" /><div><b>Answer cache: no language-model call.</b> The same appliance, error
        code and exactly the same evidence passages were answered before, so that answer was reused (0 tokens, no wait for Groq).
        It still goes through the grounding check below, like a fresh answer.</div></div>
      <div className="raw"><span>Reused model output, before verification</span><pre>{ans.llm_text}</pre></div>
    </>
  );
  return (
    <>
      <div className="fields">
        <div className="fieldbox"><span>Calls</span><b>1</b></div>
        <div className="fieldbox"><span>Input tokens</span><b>{fmt(s.context.tokens.prompt + sys)}</b><small>prompt + system</small></div>
        <div className="fieldbox"><span>Time</span><b>{secs(llmMs)}</b><small>in n8n, incl. network</small></div>
        <div className="fieldbox"><span>Mode</span><b>{ans.response.answer_mode ?? "llm"}</b></div>
        <div className="fieldbox wide"><span>Model</span><code>{model}</code></div>
      </div>
      {ans.llm_error ? (
        <div className="callout warn"><Icon name="warning" /><div><b>The model call failed:</b> {ans.llm_error}. The answer was built from
          the manual's own sentences instead (extractive mode).</div></div>
      ) : (
        <div className="raw"><span>Raw model output, before verification</span><pre>{ans.llm_text}</pre></div>
      )}
    </>
  );
}

function citeName(a: DiagnoseResponse, id: string): string {
  const m = a.manual_evidence.find((e) => e.id === id);
  if (m) return `${m.manual_name} · p.${m.page}`;
  const f = a.forum_evidence.find((e) => e.id === id);
  return f ? `Community · ${f.title || f.source}` : id;
}

function Ground({ ans, gas }: { ans?: AnswerData; gas: boolean }) {
  if (gas) return <p className="waiting">Gas questions get a fixed safety answer from the workflow: nothing to verify.</p>;
  if (!ans) return <Waiting />;
  const a = ans.response;
  const g = a.trace.find((t) => t.title.startsWith("6."));
  const pct = Math.round(a.confidence * 100);
  return (
    <>
      <div className="ground-top">
        <div className="ring" style={{ ["--p" as string]: pct }}><b>{pct}%</b><span>confidence</span></div>
        <div><p className="g-diag">{a.diagnosis}</p><p className="meta">{g?.detail}</p></div>
      </div>
      <ol className="final-steps">
        {a.steps.map((st, i) => (
          <li key={i}><span className="rank">{i + 1}</span><div>{st.text}
            <div className="cites">{st.citations.map((c) => <span key={c} className="cite-chip">{citeName(a, c)}</span>)}</div></div></li>
        ))}
      </ol>
    </>
  );
}

function TokenLedger({ ctx, sys, status }: { ctx?: RagState["context"]; sys: number; status: Status }) {
  if (!ctx) return <aside className="ledger"><p className="eyebrow">Tokens</p><p className="waiting small">Counts appear after the compress step.</p></aside>;
  const skip = status === "skip";
  const sent = skip ? 0 : ctx.tokens.prompt + sys;
  const naive = ctx.tokens.naive_top5_chunks + sys;
  const rows = [
    { k: "Retrieved, never sent", v: ctx.tokens.retrieved, cls: "r" },
    { k: "Typical RAG: top-5 whole chunks", v: naive, cls: "n" },
    { k: "HomeFix sends to the model", v: sent, cls: "s" },
  ];
  const max = Math.max(...rows.map((r) => r.v), 1);
  return (
    <aside className="ledger">
      <p className="eyebrow">Tokens</p>
      {rows.map((r) => (
        <div key={r.k} className={"ledger-row " + r.cls}>
          <div className="ledger-label"><span>{r.k}</span><b>{fmt(r.v)}</b></div>
          <div className="ledger-bar"><i style={{ width: `${(r.v / max) * 100}%` }} /></div>
        </div>
      ))}
      <div className="ledger-big"><b>{skip ? 0 : 1}</b><span>language-model call{skip ? "s" : ""}</span></div>
      <div className="ledger-big"><b>{skip ? 100 : Math.max(0, Math.round(100 * (1 - sent / naive)))}%</b><span>fewer tokens than typical RAG</span></div>
      <p className="foot">Counted with tiktoken cl100k. The provider adds ~70 tokens of its own per call.</p>
    </aside>
  );
}

/* ------------------------------------------------------------------ the index */
function IndexSection({ stats }: { stats: IndexStats }) {
  const max = Math.max(...stats.chunk_tokens.histogram.map((h) => h.count), 1);
  return (
    <section className="panel">
      <div className="panel-head"><div><p className="eyebrow">Offline · done once</p><h2>Where the answers come from</h2></div><span className="sub">scripts/reindex.py</span></div>
      <div className="flow">
        {[
          { icon: "doc", t: "PDF manuals", d: `${stats.manuals} manuals` },
          { icon: "text", t: "Blocks", d: "headings · paragraphs · tables" },
          { icon: "layers", t: "Chunks", d: `${fmt(stats.collections.manuals.points)} · ≤ ${stats.settings.chunk_tokens} tokens, whole sentences` },
          { icon: "cpu", t: "Vectors", d: "BM25 keywords + 384-d meaning" },
          { icon: "database", t: "Qdrant", d: `${stats.error_codes} error codes as exact filters` },
        ].map((n, i, all) => (
          <div key={n.t} className="flow-item">
            <div className="flow-node"><Icon name={n.icon} size={22} /><b>{n.t}</b><small>{n.d}</small></div>
            {i < all.length - 1 && <div className="flow-arrow"><Icon name="arrow" size={16} /></div>}
          </div>
        ))}
      </div>
      <div className="index-grid">
        <div className="stat-row">
          <div className="stat"><b>{fmt(stats.collections.manuals.points)}</b><span>manual chunks</span></div>
          <div className="stat"><b>{fmt(stats.collections.pages.points)}</b><span>page images (CLIP)</span></div>
          <div className="stat"><b>{fmt(stats.chunk_tokens.median)}</b><span>median tokens per chunk</span></div>
          <div className="stat"><b>{fmt(stats.chunk_tokens.total)}</b><span>tokens in the whole index</span></div>
        </div>
        <figure className="hist">
          <figcaption>Chunk size in tokens <span className="sub">cut before {stats.settings.chunk_tokens} tokens, at a sentence</span></figcaption>
          <div className="hist-bars">
            {stats.chunk_tokens.histogram.map((h) => (
              <div key={h.from} className={"hist-col" + (h.to === null ? " over" : "")} title={`${fmt(h.count)} chunks`}>
                <span className="hist-count">{fmt(h.count)}</span><i style={{ height: `${(h.count / max) * 100}%` }} />
                <span className="hist-label">{h.to === null ? `${h.from}+` : h.from}</span>
              </div>
            ))}
          </div>
          <p className="foot">The whole index is {fmt(stats.chunk_tokens.total)} tokens; a question sends a few hundred. Tables are never split,
            so a few chunks are larger (max {fmt(stats.chunk_tokens.max)}).</p>
        </figure>
      </div>
    </section>
  );
}
