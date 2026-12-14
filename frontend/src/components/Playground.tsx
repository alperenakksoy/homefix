import { useEffect, useRef, useState } from "react";
import type { PlayQuestion, PlayRun, PlaySwitches } from "../api/rag";
import { playground, playQuestions } from "../api/rag";
import type { Category } from "../api/types";
import Icon from "./Icon";

const ALL_ON: PlaySwitches = { bm25: true, dense: true, code: true, rerank: true, compress: true };
const PARTS: { id: keyof PlaySwitches; title: string; job: string; icon: string; lane?: boolean }[] = [
  { id: "bm25", title: "Keywords", job: "BM25: finds the exact words", icon: "text", lane: true },
  { id: "dense", title: "Meaning", job: "Embeddings: finds the same idea in other words", icon: "bubble", lane: true },
  { id: "code", title: "Exact code", job: "Finds pages that list the error code", icon: "key", lane: true },
  { id: "rerank", title: "Reranker", job: "Scores relevance and rejects what isn't evidence", icon: "bars" },
  { id: "compress", title: "Compression", job: "Keeps the useful sentences only", icon: "scissors" },
];

/** "Break the RAG": the production pipeline next to the same pipeline with parts switched off. No LLM call. */
export default function Playground({ categories }: { categories: Category[] }) {
  const [questions, setQuestions] = useState<PlayQuestion[]>([]);
  const [picked, setPicked] = useState<string | null>(null);
  const [text, setText] = useState("");
  const [cat, setCat] = useState("");
  const [asked, setAsked] = useState<{ question_id?: string; text?: string; category?: string } | null>(null);
  const [sw, setSw] = useState<PlaySwitches>(ALL_ON);
  const [res, setRes] = useState<{ full: PlayRun; yours: PlayRun; has_gold: boolean; question: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const latest = useRef(0);                       // a slow older reply must not overwrite a newer one

  useEffect(() => {
    playQuestions().then((qs) => {
      setQuestions(qs);
      if (qs[0]) { setPicked(qs[0].id); setAsked({ question_id: qs[0].id }); }
    }).catch((e) => setError(String(e.message ?? e)));
  }, []);

  useEffect(() => {
    if (!asked) return;
    const n = ++latest.current;
    setBusy(true); setError(null);
    playground({ ...asked, ...sw })
      .then((r) => { if (n === latest.current) setRes(r); })
      .catch((e) => { if (n === latest.current) setError(String(e.message ?? e)); })
      .finally(() => { if (n === latest.current) setBusy(false); });
  }, [asked, sw]);

  const pick = (q: PlayQuestion) => { setPicked(q.id); setSw(ALL_ON); setAsked({ question_id: q.id }); };
  const askOwn = () => { if (text.trim()) { setPicked(null); setAsked({ text: text.trim(), category: cat || undefined }); } };
  const lanesOn = [sw.bm25, sw.dense, sw.code].filter(Boolean).length;
  const changed = PARTS.some((p) => !sw[p.id]);
  const tip = questions.find((q) => q.id === picked)?.try;

  return (
    <>
      <section className="ap-hero">
        <h1>Break the RAG.</h1>
        <p className="lede">Switch a part off and see what it was for. This runs the real retrieval code on the real manuals,
          without calling a language model.</p>
        <div className="examples">
          {questions.map((q) => (
            <button key={q.id} className={"example" + (picked === q.id ? " on" : "")} aria-pressed={picked === q.id} onClick={() => pick(q)}>{q.text}</button>
          ))}
        </div>
        <div className="ap-ask">
          <input className="field" value={text} onChange={(e) => setText(e.target.value)} placeholder="Or type your own question" aria-label="Your own question"
                 onKeyDown={(e) => { if (e.key === "Enter") askOwn(); }} />
          <select className="field select" value={cat} onChange={(e) => setCat(e.target.value)} aria-label="Category">
            <option value="">Any appliance</option>
            {categories.filter((c) => c.builtin).map((c) => <option key={c.id} value={c.id}>{c.label}</option>)}
          </select>
          <button className="button primary" onClick={askOwn} disabled={!text.trim()}>Search</button>
        </div>
      </section>

      <section className="canvas-card">
        <h2 className="q-title">{res?.question ?? "…"}</h2>
        {tip && <p className="meta">Try this: <b>{tip}</b></p>}
        <div className="pg-switches">
          {PARTS.map((p) => {
            const last = p.lane && sw[p.id] && lanesOn === 1;       // at least one search must stay on
            return (
              <button key={p.id} type="button" role="switch" aria-checked={sw[p.id]} disabled={last}
                      title={last ? "At least one search must stay on" : undefined}
                      className={"pg-switch" + (sw[p.id] ? " on" : "")} onClick={() => setSw({ ...sw, [p.id]: !sw[p.id] })}>
                <span className="pg-top"><Icon name={p.icon} size={17} /><i className="toggle" /></span>
                <b>{p.title}</b><small>{p.job}</small>
              </button>
            );
          })}
        </div>
        {changed && <button className="link" onClick={() => setSw(ALL_ON)}>Switch everything back on</button>}
        {error && <p className="notice">{error}</p>}
        {res && (
          <div className={"vs" + (busy ? " busy" : "")} aria-busy={busy}>
            <Column title="Full pipeline" r={res.full} gold={res.has_gold} base={res.full} />
            <Column title={changed ? "Your version" : "Your version (nothing switched off)"} r={res.yours} gold={res.has_gold} base={res.full} />
          </div>
        )}
        {res && <p className="meta pg-foot">{res.has_gold
          ? "Correct pages are computed from the manuals: every page that lists the error code, or contains the wording of that troubleshooting entry. The evaluation uses the same rule."
          : picked ? "The manuals have no answer to this question, so the right result is to stop before the language model."
          : "Your own question has no known correct page, so results can't be marked right or wrong."}</p>}
      </section>
    </>
  );
}

function Column({ title, r, gold, base }: { title: string; r: PlayRun; gold: boolean; base: PlayRun }) {
  const worseRank = gold && (r.gold_rank ?? 99) > (base.gold_rank ?? 99);
  const worseTokens = r.tokens > base.tokens * 1.5 && r.tokens - base.tokens > 60;
  const worseGate = r.calls_llm !== base.calls_llm;
  return (
    <div className="vs-col">
      <h3>{title}</h3>
      <div className="fields pg-fields">
        {gold && <div className={"fieldbox" + (worseRank ? " bad" : "")}><span>Correct page</span>
          <b>{r.gold_rank ? `#${r.gold_rank}` : "Not found"}</b><small>{r.gold_rank === 1 ? "first result" : "in the ranking"}</small></div>}
        <div className={"fieldbox" + (worseGate ? " bad" : "")}><span>Language model</span><b>{r.calls_llm ? "Called" : "Not called"}</b>
          <small>{r.calls_llm ? `${r.sent_passages} passage${r.sent_passages === 1 ? "" : "s"}` : "no evidence"}</small></div>
        <div className={"fieldbox" + (worseTokens ? " bad" : "")}><span>Evidence tokens</span><b>{r.tokens.toLocaleString("en-US")}</b><small>would be sent</small></div>
      </div>
      <ol className="pg-results">
        {r.results.length === 0 && <li className="meta">Nothing found.</li>}
        {r.results.map((x) => (
          <li key={x.rank} className={x.correct ? "hit" : ""}>
            <span className="pg-rank">{x.rank}</span>
            <div><b>{[x.brand, x.model].filter(Boolean).join(" ")} · p.{x.page_no}</b>
              {x.correct && <span className="pill ok"><Icon name="check" size={12} /> correct page</span>}
              <p>{x.text}</p>
              <small className="meta">{Object.entries(x.lanes).map(([l, n]) => `${LANE[l] ?? l} #${n}`).join(" · ")}
                {x.relevance != null && ` · relevance ${x.relevance.toFixed(2)}`}</small></div>
          </li>
        ))}
      </ol>
    </div>
  );
}
const LANE: Record<string, string> = { bm25: "keywords", dense: "meaning", code: "exact code" };
