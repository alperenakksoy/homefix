import { useEffect, useState } from "react";
import type { DiagnoseResponse } from "../api/types";
import Icon from "./Icon";

/** "manual:<manual_id>:p31" (or "manual:p31") -> "Manual p.31" ; "forum:r1" -> "Community #r1" */
function citeLabel(id: string): { label: string; forum: boolean } {
  const parts = id.split(":");
  const last = parts[parts.length - 1];
  return parts[0] === "manual"
    ? { label: `Manual ${last.replace(/^p/, "p.")}`, forum: false }
    : { label: `Community #${last}`, forum: true };
}

/** Numbers mean little to most people; say it in words. */
function confidenceWords(c: number): { text: string; cls: string } {
  if (c >= 0.75) return { text: "High confidence", cls: "ok" };
  if (c >= 0.45) return { text: "Medium confidence", cls: "warn" };
  return { text: "Low confidence – check with a technician", cls: "bad" };
}

/** Scroll to the evidence card a citation points at, and flash it. */
function jumpTo(id: string) {
  const el = document.getElementById(id);
  if (!el) return;
  el.scrollIntoView({ behavior: "smooth", block: "center" });
  el.classList.add("flash");
  setTimeout(() => el.classList.remove("flash"), 1200);
}

export default function DiagnosisCard({ result, onGuide }: { result: DiagnoseResponse; onGuide?: () => void }) {
  const { extracted: x } = result;
  const conf = confidenceWords(result.confidence);
  // Which steps the user has ticked off. Reset when a new result arrives.
  const [done, setDone] = useState<boolean[]>([]);
  useEffect(() => setDone(result.steps.map(() => false)), [result]);
  const toggle = (i: number) => setDone((d) => d.map((v, j) => (j === i ? !v : v)));
  const found = [x.brand, x.appliance_type, x.error_code && `error ${x.error_code}`, x.message && `“${x.message}”`, ...(x.damage ?? [])].filter(Boolean).join(" · ");

  return (
    <section className="card">
      <h2>Diagnosis</h2>
      {result.coverage && result.coverage.length > 0 && (
        <ul className="coverage answer-cov">
          {result.coverage.map((n) => (
            <li key={n.text} className={"cov " + n.level}><Icon name="warning" size={15} /><span>{n.text}</span></li>
          ))}
        </ul>
      )}
      {result.safety_note && <div className="safety" role="note"><Icon name="warning" size={18} /><div><b>Safety first</b> {result.safety_note}</div></div>}
      <div className="summary">
        <h3>{result.diagnosis}</h3>
      </div>
      <div className="summary">
        <span className={"pill " + conf.cls} title={`${Math.round(result.confidence * 100)}%`}>{conf.text}</span>
        {result.manual_evidence.length > 0 && <span className="pill ok">{result.manual_evidence.length} manual page{result.manual_evidence.length > 1 ? "s" : ""}</span>}
        {result.forum_evidence.length > 0 && <span className="pill forum">{result.forum_evidence.length} community fix{result.forum_evidence.length > 1 ? "es" : ""}</span>}
      </div>
      {found && <div className="meta">We understood: <b>{found}</b></div>}

      {result.steps.length > 0 && (
        <>
          <h4 className="sub">What to do <span className="meta">({done.filter(Boolean).length}/{result.steps.length} done)</span></h4>
          <ol className="fix checklist">
            {result.steps.map((s, i) => (
              <li key={i} className={done[i] ? "done" : ""}>
                <label>
                  <input type="checkbox" checked={!!done[i]} onChange={() => toggle(i)} />
                  <span>
                    {s.text}{" "}
                    {s.citations.map((c) => {
                      const { label, forum } = citeLabel(c);
                      return (
                        <button key={c} type="button" className={"cite" + (forum ? " f" : "")}
                                title="Show the source" onClick={(e) => { e.preventDefault(); jumpTo(c); }}>
                          {label}
                        </button>
                      );
                    })}
                  </span>
                </label>
              </li>
            ))}
          </ol>
          {onGuide && <button className="btn" onClick={onGuide}>Guide me step by step</button>}
        </>
      )}
    </section>
  );
}
