import { useEffect, useRef, useState } from "react";
import type { DiagnoseResponse, FixStep } from "../api/types";
import HelpLinks from "./HelpLinks";
import Icon from "./Icon";

interface Props {
  result: DiagnoseResponse;
  /** Ask for the next likely cause, given every step already tried. */
  findNext: (tried: string[]) => Promise<DiagnoseResponse>;
  /** A new cause was found and is being worked on: show it on the page behind, too. */
  onNewCause: (res: DiagnoseResponse) => void;
  onClose: () => void;
}
type Phase = "safety" | "step" | "searching" | "fixed" | "exhausted";

const words = (t: string) => new Set((t.toLowerCase().match(/[a-z]{4,}/g) ?? []).map((w) => w.replace(/(ing|ed|es|s)$/, "")));
/** The model is told not to repeat steps; this makes sure. True when most of a step's words were in a tried one. */
function alreadyTried(step: string, tried: string[]): boolean {
  const a = words(step);
  if (!a.size) return false;
  return tried.some((t) => { const b = words(t); return [...a].filter((w) => b.has(w)).length / a.size >= 0.6; });
}

/**
 * Is this really another cause of THIS problem? Pushed for "the next cause", the model may borrow one from a
 * neighbouring table row (seen: rinse aid for E21). With an error code, a step only counts when a passage it
 * cites mentions that code; without one, the answer must at least reach medium confidence.
 */
function newSteps(next: DiagnoseResponse, code: string | undefined, tried: string[]): FixStep[] {
  const [, letters, digits] = code?.match(/^([A-Z]+)(\d+)$/i) ?? [];
  const names = letters ? new RegExp(`\\b${letters}[\\s:-]?${digits}(?!\\d)`, "i") : null;
  if (next.answer_mode === "no_evidence" || (!names && next.confidence < 0.45)) return [];
  return next.steps.filter((s) => !alreadyTried(s.text, tried) &&
    (!names || next.manual_evidence.some((e) => s.citations.includes(e.id) && names.test(e.text ?? ""))));
}

/** One step at a time, full screen, with the manual page next to it. Only "find another cause" asks the server. */
export default function GuidedRepair({ result, findNext, onNewCause, onClose }: Props) {
  const [cur, setCur] = useState(result);
  const [steps, setSteps] = useState<FixStep[]>(result.steps);
  const [i, setI] = useState(0);
  const [phase, setPhase] = useState<Phase>("safety");
  const [tried, setTried] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);
  const box = useRef<HTMLDivElement>(null);
  const close = useRef(onClose);
  close.current = onClose;

  useEffect(() => {
    const before = document.activeElement as HTMLElement | null;
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";                  // the page behind must not scroll
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") close.current();
      if (e.key !== "Tab" || !box.current) return;            // keep keyboard focus inside the dialog
      const f = [...box.current.querySelectorAll<HTMLElement>("button:not(:disabled),a[href]")];
      const [first, last] = [f[0], f[f.length - 1]];
      if (e.shiftKey && (document.activeElement === first || document.activeElement === box.current)) { e.preventDefault(); last?.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first?.focus(); }
    };
    window.addEventListener("keydown", onKey);
    return () => { document.body.style.overflow = overflow; window.removeEventListener("keydown", onKey); before?.focus(); };
  }, []);
  // A new screen: start at its top, and let screen readers announce it
  useEffect(() => { box.current?.focus(); box.current?.scrollTo(0, 0); }, [phase, i]);

  async function notYet() {
    if (i + 1 < steps.length) { setI(i + 1); return; }
    const all = [...tried, ...steps.map((s) => s.text)];
    setPhase("searching"); setError(null);
    try {
      const next = await findNext(all);
      const fresh = newSteps(next, result.extracted.error_code, all);
      setTried(all);
      if (!fresh.length) { setPhase("exhausted"); return; }
      setCur(next); setSteps(fresh); setI(0); setPhase("safety");
      onNewCause(next);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setPhase("step");
    }
  }

  const step = steps[i];
  const pages = cur.manual_evidence.filter((e) => step?.citations.includes(e.id) && e.page_image_url);
  const last = i === steps.length - 1;

  return (
    <div className="guided" role="dialog" aria-modal="true" aria-label="Guided repair" ref={box} tabIndex={-1}>
      <header className="g-head">
        <button className="g-close" onClick={onClose}>Close</button>
        {phase === "step" && <span>Step {i + 1} of {steps.length}</span>}
      </header>
      {phase === "step" && <div className="g-bar" aria-hidden="true">{steps.map((_, j) => <i key={j} className={j <= i ? "on" : ""} />)}</div>}

      <div className={"g-body" + (phase === "step" && pages.length ? " with-page" : "")}>
        {phase === "safety" && (
          <div className="g-center">
            <p className="meta">{tried.length ? "Next likely cause" : "Likely cause"}</p>
            <h2>{cur.diagnosis}</h2>
            <div className="safety"><Icon name="warning" size={20} /><div><b>Before you start</b> {cur.safety_note || "Unplug the appliance before opening any panel."}</div></div>
          </div>
        )}
        {phase === "step" && step && (
          <>
            <div className="g-step">
              <h2>{step.text}</h2>
              {!pages.length && step.citations.some((c) => c.startsWith("forum")) && <p className="meta">Reported by other users, not from the official manual.</p>}
              {error && <p className="notice">{error}</p>}
            </div>
            {pages[0] && (
              <a className="g-page" href={pages[0].page_image_url} target="_blank" rel="noopener noreferrer">
                <img src={pages[0].page_image_url} alt={`Manual page ${pages[0].page}`} />
                <span>{pages[0].manual_name}, page {pages[0].page} <Icon name="external" size={13} /></span>
              </a>
            )}
          </>
        )}
        {phase === "searching" && <div className="g-center"><p className="waiting"><span className="spinner" /> Looking for the next likely cause in your manuals…</p></div>}
        {phase === "fixed" && <div className="g-center"><span className="g-done"><Icon name="check" size={40} /></span><h2>Fixed. Nice work.</h2>
          <p className="meta">The diagnosis stays in your History in case the problem comes back.</p></div>}
        {phase === "exhausted" && (
          <div className="g-center"><h2>I found no other cause in the manuals.</h2>
            <p>You tried {tried.length} step{tried.length === 1 ? "" : "s"}. The next stop is the manufacturer's service or a technician. Tell them what you already did:</p>
            <ul className="g-tried">{tried.map((t) => <li key={t}>{t}</li>)}</ul>
            <HelpLinks links={cur.help_links} /></div>
        )}
      </div>

      <footer className="g-foot">
        {phase === "safety" && <button className="btn" onClick={() => setPhase("step")}>It's safe, start</button>}
        {phase === "step" && (
          <>
            <b className="g-q">Did that fix it?</b>
            <div className="row-btns">
              <button className="btn" onClick={notYet}>{last ? "No, find another cause" : "Not yet, next step"}</button>
              <button className="btn yes" onClick={() => setPhase("fixed")}>Yes, fixed</button>
            </div>
            <button className="link" onClick={() => (i ? setI(i - 1) : setPhase("safety"))}>Back</button>
          </>
        )}
        {(phase === "fixed" || phase === "exhausted") && <button className="btn" onClick={onClose}>Done</button>}
      </footer>
    </div>
  );
}
