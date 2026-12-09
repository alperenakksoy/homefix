import type { TraceStep } from "../api/types";
import Icon from "./Icon";

// While running we don't have the trace yet (it arrives with the result), so show friendly titles.
const PLACEHOLDER = ["Understanding your problem", "Searching your manual", "Checking community fixes", "Writing your step-by-step fix"];

interface Props {
  running: boolean;
  doneUpTo: number;            // steps with index <= doneUpTo-1 are done; doneUpTo is "running"
  trace?: TraceStep[];
}

/** While running: friendly progress. Afterwards: a collapsed "how we got this answer" box. */
export default function PipelineSteps({ running, doneUpTo, trace }: Props) {
  if (!running && !trace) {
    return (
      <section className="card empty-card">
        <h3>How it works</h3>
        <ol className="how">
          <li><b>Describe</b> the problem (and add a photo of the error code if you have one).</li>
          <li>We search your <b>official manual</b> and <b>real repair stories</b> from Reddit, iFixit and YouTube.</li>
          <li>You get <b>step-by-step instructions</b>, each with its source.</li>
        </ol>
      </section>
    );
  }

  if (running) {
    return (
      <section className="card" aria-live="polite">
        <h2>Working on it…</h2>
        <ul className="steps">
          {PLACEHOLDER.map((title, i) => {
            const state = i < doneUpTo ? "done" : i === doneUpTo ? "run" : "";
            return (
              <li key={title} className={state}>
                <span className="dot">{state === "done" ? <Icon name="check" size={12} /> : null}</span>
                <div><b>{title}</b></div>
              </li>
            );
          })}
        </ul>
      </section>
    );
  }

  return (
    <details className="card trace">
      <summary>How we got this answer</summary>
      <ul className="steps">
        {trace!.map((s, i) => (
          <li key={i} className="done">
            <span className="dot"><Icon name="check" size={12} /></span>
            <div><b>{s.title}</b>{s.detail && <small>{s.detail}</small>}</div>
          </li>
        ))}
      </ul>
    </details>
  );
}
