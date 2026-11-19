import type { TraceStep } from "../api/types";

// While running we don't have the trace yet (it arrives with the result), so show generic titles.
const PLACEHOLDER = ["Reading photo", "Routing", "Searching manual", "Searching forum", "Synthesising"];

interface Props {
  active: boolean;
  doneUpTo: number;            // steps with index <= doneUpTo-1 are done; doneUpTo is "running"
  trace?: TraceStep[];
}

export default function PipelineSteps({ active, doneUpTo, trace }: Props) {
  const steps = trace ?? PLACEHOLDER.map((title) => ({ title, detail: "" }));
  return (
    <section className="card">
      <h2>Agent pipeline</h2>
      {!active ? (
        <div className="empty">Press <b>Diagnose</b> to run the agent.</div>
      ) : (
        <ul className="steps">
          {steps.map((s, i) => {
            const state = i < doneUpTo ? "done" : i === doneUpTo ? "run" : "";
            return (
              <li key={s.title} className={state}>
                <span className="dot">{state === "done" ? "✓" : ""}</span>
                <div><b>{s.title}</b>{s.detail && <small>{s.detail}</small>}</div>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
