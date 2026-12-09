import { useEffect, useMemo, useRef, useState } from "react";
import { getAssembly, identifyLabel, listAssembly, matchAssembly } from "../api/assembly";
import type { AssemblyManual, AssemblySummary, PageMatch } from "../api/assembly";
import Icon from "./Icon";

type Mode = "build" | "apart";

/** Furniture assembly: IKEA instructions from the article number on the label. */
export default function AssemblyView() {
  const [ref, setRef] = useState("");
  const [recent, setRecent] = useState<AssemblySummary[]>([]);
  const [manual, setManual] = useState<AssemblyManual | null>(null);
  const [busy, setBusy] = useState<null | "label" | "fetch">(null);
  const [error, setError] = useState<string | null>(null);
  const [labelNote, setLabelNote] = useState<string | null>(null);

  const refreshRecent = () => listAssembly().then(setRecent).catch(() => {});
  useEffect(() => { refreshRecent(); }, []);

  async function open(r: string) {
    setBusy("fetch"); setError(null);
    try {
      const m = await getAssembly(r);
      setManual(m); setRef(m.article_display); refreshRecent();
      window.scrollTo({ top: 0, behavior: "smooth" });
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(null);
    }
  }

  async function fromLabel(file: File) {
    setBusy("label"); setError(null); setLabelNote(null);
    try {
      const r = await identifyLabel(file);
      if (!r.article) { setError("Couldn't read an article number on that photo. Try closer, in good light, or type the number."); return; }
      setLabelNote(`Read ${r.product_name ? r.product_name + " · " : ""}${r.article}`);
      setBusy(null);
      await open(r.article);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="asm">
      {!manual && (
        <>
          <div className="page-title asm-title">
            <p className="eyebrow accent">Furniture assembly</p>
            <h1>Lost the manual?<br />Rebuild it anyway.</h1>
            <p>Every IKEA piece carries a small white label with an 8-digit article number. Type it or photograph it, and HomeFix
              fetches the official instructions, ready to assemble, or to take apart when you move.</p>
          </div>

          <section className="card asm-find">
            <div className="asm-find-main">
              <label htmlFor="art">Article number</label>
              <div className="asm-row">
                <input id="art" className="field mono" value={ref} onChange={(e) => setRef(e.target.value)} placeholder="002.638.50"
                       onKeyDown={(e) => { if (e.key === "Enter" && ref.trim() && !busy) open(ref); }} autoComplete="off" />
                <button className="button primary" onClick={() => open(ref)} disabled={!ref.trim() || !!busy}>
                  {busy === "fetch" ? "Fetching…" : "Find instructions"}
                </button>
              </div>
              <div className="asm-or"><span>or</span></div>
              <label className="photo-pick big" htmlFor="label-photo">
                <Icon name="camera" size={20} />
                <span>{busy === "label" ? "Reading the label…" : "Photograph the label"}<small>One vision-model call reads the number for you</small></span>
                <input id="label-photo" type="file" accept="image/*" capture="environment" disabled={!!busy}
                       onChange={(e) => { const f = e.target.files?.[0]; if (f) fromLabel(f); e.target.value = ""; }} />
              </label>
              {labelNote && <p className="meta ok-note"><Icon name="check" size={14} /> {labelNote}</p>}
              {busy === "fetch" && <p className="meta"><span className="spinner" /> Downloading the official PDF from ikea.com and indexing its pages. First time only, about 10 seconds.</p>}
              {error && <p className="form-error">{error}</p>}
            </div>
            <LabelSketch />
          </section>

          {recent.length > 0 && (
            <section className="asm-recent">
              <h2>Opened on this computer</h2>
              <div className="asm-cards">
                {recent.map((m) => (
                  <button key={m.id} className="asm-card" onClick={() => open(m.article)} disabled={!!busy}>
                    <span className="asm-card-img">{m.image ? <img src={m.image} alt="" loading="lazy" /> : <Icon name="shelf" size={32} />}</span>
                    <b>{m.title.split(",")[0]}</b>
                    <small>{m.title.split(",").slice(1).join(",").trim()}</small>
                    <span className="mono meta">{m.article_display} · {m.step_pages} pages</span>
                  </button>
                ))}
              </div>
            </section>
          )}
        </>
      )}

      {manual && <ManualViewer m={manual} onClose={() => { setManual(null); setLabelNote(null); }} />}
    </div>
  );
}

/** A drawing of the label people are looking for. */
function LabelSketch() {
  return (
    <figure className="label-sketch" aria-label="Example of an IKEA product label">
      <div className="sticker">
        <b>BILLY</b>
        <span>Bookcase</span>
        <em className="mono">002.638.50</em>
        <i className="barcode" />
      </div>
      <figcaption>Look on the back or underside of a large panel, or on the box. The number has the form
        <span className="mono"> 000.000.00</span>.</figcaption>
    </figure>
  );
}

function ManualViewer({ m, onClose }: { m: AssemblyManual; onClose: () => void }) {
  const steps = useMemo(() => m.pages.filter((p) => p.kind === "step"), [m]);
  const [mode, setMode] = useState<Mode>("build");
  const order = mode === "build" ? steps : [...steps].reverse();
  const [i, setI] = useState(0);
  const [matches, setMatches] = useState<PageMatch[] | null>(null);
  const [matching, setMatching] = useState(false);
  const [matchError, setMatchError] = useState<string | null>(null);
  const strip = useRef<HTMLDivElement>(null);
  const page = order[Math.min(i, order.length - 1)];
  const safety = m.pages.filter((p) => p.kind === "safety");

  useEffect(() => { setI(0); }, [mode]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement)?.tagName === "INPUT") return;
      if (e.key === "ArrowRight") setI((x) => Math.min(order.length - 1, x + 1));
      if (e.key === "ArrowLeft") setI((x) => Math.max(0, x - 1));
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [order.length]);
  useEffect(() => {
    strip.current?.querySelector(".thumb-step.on")?.scrollIntoView({ behavior: "smooth", inline: "center", block: "nearest" });
  }, [i, mode]);

  const goTo = (n: number) => { const k = order.findIndex((p) => p.n === n); if (k >= 0) setI(k); };

  async function findPlace(f: File) {
    setMatching(true); setMatchError(null); setMatches(null);
    try {
      const r = await matchAssembly(m.article, f);
      setMatches(r);
      if (r[0]) goTo(r[0].n);
    } catch (e) {
      setMatchError(e instanceof Error ? e.message : String(e));
    } finally {
      setMatching(false);
    }
  }

  return (
    <div className="viewer">
      <div className="viewer-head">
        <button className="link back" onClick={onClose}><Icon name="chevron" size={14} className="flip" /> Another product</button>
        <div className="product">
          {m.image && <img src={m.image} alt="" />}
          <div>
            <h1>{m.title.split(",")[0]}</h1>
            <p>{m.title.split(",").slice(1).join(",").trim()} · <span className="mono">{m.article_display}</span></p>
            <div className="product-links">
              <a href={m.url} target="_blank" rel="noopener noreferrer">Product page <Icon name="external" size={12} /></a>
              {m.pdfs.map((u, k) => <a key={u} href={u} target="_blank" rel="noopener noreferrer">Official PDF{m.pdfs.length > 1 ? ` ${k + 1}` : ""} <Icon name="external" size={12} /></a>)}
            </div>
          </div>
        </div>
        <nav className="segmented mode" aria-label="Direction">
          <button className={mode === "build" ? "on" : ""} onClick={() => setMode("build")}><Icon name="hexkey" size={16} /><span>Assemble</span></button>
          <button className={mode === "apart" ? "on" : ""} onClick={() => setMode("apart")}><Icon name="reply" size={16} /><span>Take apart</span></button>
        </nav>
      </div>

      {mode === "apart" && (
        <div className="callout tip"><Icon name="reply" /><div><b>Taking it apart for a move?</b> These are the assembly pages in reverse order:
          undo each one from the last to the first. Bag and label the screws of each page, and you'll rebuild it with the same pages the other way round.</div></div>
      )}

      <div className="viewer-grid">
        <section className="stage-card">
          <div className="stage-bar">
            <button className="round" onClick={() => setI((x) => Math.max(0, x - 1))} disabled={i === 0} aria-label="Previous page">
              <Icon name="chevron" size={18} className="flip" />
            </button>
            <span className="stage-count"><b>{i + 1}</b> of {order.length}<small>PDF page {page?.n}</small></span>
            <button className="round" onClick={() => setI((x) => Math.min(order.length - 1, x + 1))} disabled={i >= order.length - 1} aria-label="Next page">
              <Icon name="chevron" size={18} />
            </button>
          </div>
          {page && <img key={page.n} className="sheet" src={page.image_url} alt={`Instruction page ${page.n}`} />}
          <div className="progress"><i style={{ width: `${((i + 1) / order.length) * 100}%` }} /></div>
        </section>

        <aside className="side">
          <section className="card">
            <h2><Icon name="camera" size={18} /> Where am I?</h2>
            <p className="meta">Halfway through and lost? Take a photo of the piece as it is now. HomeFix compares it with every drawing
              in this manual and shows the closest pages.</p>
            <label className="photo-pick" htmlFor="where-photo">
              <Icon name="image" size={18} /><span>{matching ? "Comparing…" : "Upload a photo"}</span>
              <input id="where-photo" type="file" accept="image/*" capture="environment" disabled={matching}
                     onChange={(e) => { const f = e.target.files?.[0]; if (f) findPlace(f); e.target.value = ""; }} />
            </label>
            {matchError && <p className="form-error">{matchError}</p>}
            {matches && (
              <>
                <div className="match-list">
                  {matches.map((x, k) => (
                    <button key={x.n} className={"match" + (page?.n === x.n ? " on" : "")} onClick={() => goTo(x.n)}>
                      <img src={x.image_url} alt="" /><span>{k === 0 ? "Closest" : `#${k + 1}`}<small>page {x.n} · {Math.round(x.similarity * 100)}%</small></span>
                    </button>
                  ))}
                </div>
                <p className="foot">Photos and line drawings look very different to a computer: check all three suggestions.</p>
              </>
            )}
          </section>
          <section className="card why">
            <h2><Icon name="flow" size={18} /> Why this needs images</h2>
            <p className="meta">IKEA instructions are wordless: the {m.step_pages} step pages of this manual contain {m.text_chars_on_step_pages} characters of text
              in total. Text search finds nothing, so HomeFix indexes every page as an image (CLIP) and matches your photo against the drawings.</p>
          </section>
          {safety.length > 0 && (
            <a className="link" href={safety[0].image_url} target="_blank" rel="noopener noreferrer"><Icon name="warning" size={14} /> Safety information (wall anchoring)</a>
          )}
        </aside>
      </div>

      <div className="strip" ref={strip}>
        {order.map((p, k) => (
          <button key={p.n} className={"thumb-step" + (k === i ? " on" : "") + (matches?.some((x) => x.n === p.n) ? " hit" : "")} onClick={() => setI(k)}>
            <img src={p.image_url} alt="" loading="lazy" /><span>{k + 1}</span>
          </button>
        ))}
      </div>
    </div>
  );
}
