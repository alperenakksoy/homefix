import { useState } from "react";
import { liveId } from "../api/client";
import { compareCheck, plainAnswer } from "../api/rag";
import type { PlainAnswer, PlainCheck } from "../api/rag";
import type { Category, DiagnoseResponse } from "../api/types";
import Icon from "./Icon";

const EXAMPLES = [
  { text: "My Bosch dishwasher shows E:21-30 alternately", category: "dishwasher" },
  { text: "Midea front loader shows E30 and won't start", category: "washer" },
  { text: "Error E:61 on the dishwasher, water is not pumped out", category: "dishwasher" },
];

async function ragAnswer(text: string, category: string): Promise<DiagnoseResponse> {
  const form = new FormData();
  form.append("text", text);
  if (category) form.append("appliance_type", category);
  form.append("client_id", liveId());
  const r = await fetch("/api/diagnose", { method: "POST", body: form });
  if (!r.ok) throw new Error(`HomeFix did not answer (HTTP ${r.status}). Is workflow 04 active?`);
  return r.json();
}

/** The same question, the same model: once from memory, once with the manual pages retrieval found. */
export default function Compare({ categories }: { categories: Category[] }) {
  const [text, setText] = useState(EXAMPLES[0].text);
  const [cat, setCat] = useState(EXAMPLES[0].category);
  const [busy, setBusy] = useState(false);
  const [shown, setShown] = useState<string | null>(null);
  const [plain, setPlain] = useState<PlainAnswer | null>(null);
  const [check, setCheck] = useState<PlainCheck | null>(null);
  const [rag, setRag] = useState<DiagnoseResponse | null>(null);
  const [ragError, setRagError] = useState<string | null>(null);

  async function go(q = text, c = cat) {
    if (!q.trim() || busy) return;
    setBusy(true); setShown(q.trim()); setPlain(null); setCheck(null); setRag(null); setRagError(null);
    const [p, r] = await Promise.all([
      plainAnswer(q, c).catch((e): PlainAnswer => ({ text: null, error: String(e.message ?? e) })).then((a) => { setPlain(a); return a; }),
      ragAnswer(q, c).then((a) => { setRag(a); return a; }).catch((e) => { setRagError(String(e.message ?? e)); return null; }),
    ]);
    if (p.text) {
      const passages = (r?.manual_evidence ?? []).map((e) => e.text ?? "").filter(Boolean);
      await compareCheck(p.text, (r?.steps ?? []).map((s) => s.text), passages).then(setCheck).catch(() => {});
    }
    setBusy(false);
  }

  return (
    <>
      <section className="ap-hero">
        <h1>With and without RAG.</h1>
        <p className="lede">The same question goes to the same language model twice. First it answers from memory. Then it
          gets the manual pages HomeFix retrieved, and code checks every step.</p>
        <div className="examples">
          {EXAMPLES.map((e) => (
            <button key={e.text} className={"example" + (shown === e.text ? " on" : "")} disabled={busy}
                    onClick={() => { setText(e.text); setCat(e.category); go(e.text, e.category); }}>{e.text}</button>
          ))}
        </div>
        <div className="ap-ask">
          <input className="field" value={text} maxLength={400} onChange={(e) => setText(e.target.value)} aria-label="Question"
                 onKeyDown={(e) => { if (e.key === "Enter") go(); }} />
          <select className="field select" value={cat} onChange={(e) => setCat(e.target.value)} aria-label="Category">
            <option value="">Any appliance</option>
            {categories.filter((c) => c.builtin).map((c) => <option key={c.id} value={c.id}>{c.label}</option>)}
          </select>
          <button className="button primary" onClick={() => go()} disabled={busy || !text.trim()}>{busy ? "Asking both…" : "Compare"}</button>
        </div>
      </section>

      {shown && (
        <section className="canvas-card">
          <h2 className="q-title">{shown}</h2>
          <div className="vs">
            <div className="vs-col">
              <h3><Icon name="sparkle" size={17} /> Language model alone</h3>
              {!plain ? <p className="waiting"><span className="spinner" /> Answering from memory…</p>
                : plain.error ? <p className="notice">{plain.error}</p>
                : check ? (
                  <>
                    <p className="vs-diag">{/NOT_FOUND/i.test(check.diagnosis) ? "It said it doesn't know." : check.diagnosis || plain.text}</p>
                    <ol className="vs-steps">{check.steps.map((s, i) => (
                      <li key={i}>{s.text}<Support v={s.support} /></li>))}</ol>
                  </>
                ) : <p className="vs-raw">{plain.text}</p>}
              {plain && !plain.error && <ul className="vs-facts">
                <li><Icon name="warning" size={15} /> No source: nothing to open or check</li>
                <li><Icon name="database" size={15} /> 0 manual pages read</li>
                <li><Icon name="cpu" size={15} /> {plain.tokens?.input ?? "?"} tokens in, {plain.tokens?.output ?? "?"} out</li>
              </ul>}
            </div>
            <div className="vs-col rag">
              <h3><Icon name="doc" size={17} /> HomeFix: retrieval + the same model</h3>
              {ragError ? <p className="notice">{ragError}</p> : !rag ? <p className="waiting"><span className="spinner" /> Reading the manuals…</p> : (
                <>
                  <p className="vs-diag">{rag.diagnosis}</p>
                  <ol className="vs-steps">{rag.steps.map((s, i) => (
                    <li key={i}>{s.text}{s.citations.map((c) => {
                      const ev = rag.manual_evidence.find((e) => e.id === c);
                      return ev ? <a key={c} className="pill ok" href={ev.page_image_url} target="_blank" rel="noopener noreferrer">{ev.manual_name} p.{ev.page}</a>
                                : <span key={c} className="pill forum">community</span>;
                    })}{check && <Support v={check.rag_support[i]} />}</li>))}</ol>
                  <ul className="vs-facts">
                    <li><Icon name="check" size={15} /> {rag.steps.length ? "Every step cites a page you can open and check" : "No evidence, so no steps were made up"}</li>
                    <li><Icon name="database" size={15} /> {rag.manual_evidence.length} manual page{rag.manual_evidence.length === 1 ? "" : "s"} used</li>
                    <li><Icon name="cpu" size={15} /> {rag.answer_mode === "no_evidence" ? "The model was not called"
                      : rag.answer_mode === "extractive" ? "Model unavailable: the manual's own sentences"
                      : rag.cached ? "Reused answer: 0 tokens" : `${rag.tokens?.context ?? "?"} of the tokens sent are manual text`}</li>
                  </ul>
                  {rag.manual_evidence[0]?.text && <blockquote className="vs-quote"><small>What the manual says ({rag.manual_evidence[0].manual_name}, p.{rag.manual_evidence[0].page})</small>{rag.manual_evidence[0].text}</blockquote>}
                </>
              )}
            </div>
          </div>
          {check && check.steps.some((s) => s.support != null) && <p className="meta pg-foot">The percentage only compares words. A low value means the step's wording is
            not in these manual passages, not that it is wrong. Read the quoted manual text and judge for yourself.</p>}
        </section>
      )}
    </>
  );
}

/** The same measure on both sides: how much of a step's wording is in the manual passages. */
function Support({ v }: { v: number | null | undefined }) {
  if (v == null) return <span className="pill plain">no manual text to compare with</span>;
  return <span className={"pill " + (v >= 0.5 ? "ok" : "warn")}>{Math.round(v * 100)}% of its words are in the manual passages</span>;
}
