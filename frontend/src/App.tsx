import { useEffect, useState } from "react";
import { diagnose, listManuals } from "./api/client";
import type { DiagnoseResponse, Manual } from "./api/types";
import ManualList from "./components/ManualList";
import ProblemForm from "./components/ProblemForm";
import PipelineSteps from "./components/PipelineSteps";
import DiagnosisCard from "./components/DiagnosisCard";
import EvidencePanel from "./components/EvidencePanel";

/**
 * LEARN (React): App owns the *state*; child components receive data via props
 * and report user actions via callbacks. State = things that change over time
 * and make the screen re-render (useState).
 */
export default function App() {
  const [manuals, setManuals] = useState<Manual[]>([]);
  const [selected, setSelected] = useState<string[]>([]);
  const [text, setText] = useState("My washer stopped mid-cycle, there is still water in the drum and the display shows an error.");
  const [image, setImage] = useState<File | null>(null);

  const [running, setRunning] = useState(false);
  const [doneSteps, setDoneSteps] = useState(-1);      // index of last finished pipeline step
  const [result, setResult] = useState<DiagnoseResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  // useEffect with [] = run once when the page first loads
  useEffect(() => {
    listManuals()
      .then((m) => { setManuals(m); setSelected(m.slice(0, 1).map((x) => x.id)); })
      .catch((e) => setError(String(e)));
  }, []);

  async function run() {
    setRunning(true); setResult(null); setError(null); setDoneSteps(-1);
    try {
      const res = await diagnose({ text, image, manual_ids: selected }, setDoneSteps);
      setDoneSteps(res.trace.length);
      setResult(res);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setRunning(false);
    }
  }

  return (
    <>
      <header>
        <div className="logo">Home<span>Fix</span></div>
        <span className="badge">{import.meta.env.VITE_API_MODE === "real" ? "LIVE API" : "MOCK DATA"}</span>
      </header>
      <main className="grid">
        <div>
          <ManualList manuals={manuals} selected={selected} onChange={setSelected} />
          <ProblemForm text={text} onText={setText} image={image} onImage={setImage}
                       onSubmit={run} disabled={running || selected.length === 0} running={running} />
        </div>
        <div>
          {error && <div className="card error" role="alert">Something went wrong: {error}</div>}
          <PipelineSteps active={running || result !== null} doneUpTo={doneSteps} trace={result?.trace} />
          {result && (
            <>
              <DiagnosisCard result={result} />
              <EvidencePanel result={result} />
            </>
          )}
        </div>
      </main>
    </>
  );
}
