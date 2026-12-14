import { useEffect, useState } from "react";
import { diagnose, listAppliances, listCategories, listManuals, memoryNote, readPhoto, saveHistory } from "./api/client";
import type { Appliance, Category, DiagnoseResponse, HistoryEntry, Manual, PhotoFacts, PhotoRead } from "./api/types";
import CategoryPicker from "./components/CategoryPicker";
import ManualList from "./components/ManualList";
import ProblemForm from "./components/ProblemForm";
import PipelineSteps from "./components/PipelineSteps";
import DiagnosisCard from "./components/DiagnosisCard";
import EvidencePanel from "./components/EvidencePanel";
import HelpLinks from "./components/HelpLinks";
import HistoryView from "./components/HistoryView";
import MemoryView from "./components/MemoryView";
import Icon from "./components/Icon";
import AssemblyView from "./components/AssemblyView";
import KeyMenu from "./components/KeyMenu";
import PhotoConfirm from "./components/PhotoConfirm";

type View = "diagnose" | "assembly" | "history" | "memory";

const NAV: { id: View; label: string; icon: string }[] = [
  { id: "diagnose", label: "Diagnose", icon: "search" },
  { id: "assembly", label: "Assembly", icon: "hexkey" },
  { id: "history", label: "History", icon: "clock" },
  { id: "memory", label: "My appliances", icon: "house" },
];

/** Compact summary of an earlier case, sent with a follow-up question (kept short: tokens cost). */
function caseSummary(h: HistoryEntry): string {
  const steps = h.response.steps.map((s) => s.text).join(" / ");
  return `Earlier question: "${h.question}". Diagnosis then: ${h.diagnosis}. Steps already suggested: ${steps}`.slice(0, 700);
}

/**
 * LEARN (React): App owns the *state*; child components receive data via props
 * and report user actions via callbacks. State = things that change over time
 * and make the screen re-render (useState).
 */
export default function App() {
  const [view, setView] = useState<View>("diagnose");
  const [categories, setCategories] = useState<Category[]>([]);
  const [category, setCategory] = useState<string | null>(null);
  const [manuals, setManuals] = useState<Manual[]>([]);
  const [appliances, setAppliances] = useState<Appliance[]>([]);
  const [useMemory, setUseMemory] = useState(true);
  const [followUp, setFollowUp] = useState<HistoryEntry | null>(null);   // case being followed up
  const [text, setText] = useState("");
  const [image, setImage] = useState<File | null>(null);

  const [running, setRunning] = useState(false);
  const [doneSteps, setDoneSteps] = useState(-1);      // index of last finished pipeline step
  const [result, setResult] = useState<DiagnoseResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  // A photo is read first and shown for confirmation; only then is anything searched.
  const [photoRead, setPhotoRead] = useState<PhotoRead | null>(null);
  const [reading, setReading] = useState(false);
  const [photoUrl, setPhotoUrl] = useState<string | null>(null);
  useEffect(() => {
    setPhotoRead(null);
    if (!image) { setPhotoUrl(null); return; }
    const url = URL.createObjectURL(image);
    setPhotoUrl(url);
    return () => URL.revokeObjectURL(url);
  }, [image, category]);

  // Load categories + manuals. Called on first load and after an upload.
  async function refresh(selectCategory?: string) {
    try {
      const [c, m] = await Promise.all([listCategories(), listManuals()]);
      setCategories(c);
      setManuals(m);
      if (selectCategory) setCategory(selectCategory);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }
  const refreshMemory = () => listAppliances().then(setAppliances).catch(() => { /* memory is optional */ });
  // useEffect with [] = run once when the page first loads
  useEffect(() => { refresh(); refreshMemory(); }, []);

  const current = categories.find((c) => c.id === category) ?? null;
  const categoryManuals = manuals.filter((m) => m.appliance_type === category);
  const note = useMemory ? memoryNote(appliances, category) : "";

  async function checkPhoto() {
    if (!image) return;
    setReading(true); setResult(null); setError(null); setPhotoRead(null);
    try {
      setPhotoRead(await readPhoto(image, category, text));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setReading(false);
    }
  }

  /** confirmed: the photo's facts as the user checked them · usePhoto=false: ignore the photo */
  async function run(confirmed: PhotoFacts | null = null, usePhoto = true) {
    if (image && usePhoto && !confirmed) { await checkPhoto(); return; }   // read + confirm first
    setRunning(true); setResult(null); setError(null); setDoneSteps(-1); setPhotoRead(null);
    try {
      const res = await diagnose({ text, image: usePhoto ? image : null, confirmed_photo: usePhoto ? confirmed : null,
                                   category, manual_ids: categoryManuals.map((m) => m.id),
                                   memory: note || undefined, follow_up: followUp ? caseSummary(followUp) : undefined }, setDoneSteps);
      setDoneSteps(res.trace.length);
      setResult(res);
      // Save to history (and let the backend learn the appliance). Failures here must not hide the answer.
      if (res.diagnosis && res.confidence > 0) {
        saveHistory({ question: text, response: res, category, had_photo: !!image && usePhoto, follow_up_of: followUp?.id ?? null })
          .then(refreshMemory).catch(() => {});
      }
      setFollowUp(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setRunning(false);
    }
  }

  function openFromHistory(h: HistoryEntry) {
    setCategory(h.category ?? null); setText(h.question); setResult(h.response); setFollowUp(null); setView("diagnose");
  }
  function followUpFromHistory(h: HistoryEntry) {
    setCategory(h.category ?? null); setResult(h.response); setFollowUp(h); setText(""); setImage(null); setView("diagnose");
  }

  return (
    <>
      <header className="topbar">
        <div className="topbar-inner">
          <button className="wordmark" onClick={() => setView("diagnose")} aria-label="HomeFix home">
            <Icon name="wrench" size={18} /> HomeFix
          </button>
          <nav className="segmented" aria-label="Sections">
            {NAV.map((n) => (
              <button key={n.id} className={view === n.id ? "on" : ""} onClick={() => setView(n.id)} aria-current={view === n.id ? "page" : undefined}>
                <Icon name={n.icon} size={16} /><span>{n.label}</span>{n.id === "assembly" && <i className="new-dot">New</i>}
              </button>
            ))}
            <a href="/architecture" target="_blank" rel="noopener noreferrer" title="Opens the live pipeline view in a new tab">
              <Icon name="flow" size={16} /><span>How it works</span>
            </a>
          </nav>
          <KeyMenu />
        </div>
      </header>

      {view === "assembly" && (
        <main className="wide-main"><AssemblyView onAsk={(q) => { setCategory("furniture"); setText(q); setResult(null); setView("diagnose"); }} /></main>
      )}
      {view === "history" && (
        <main className="single"><HistoryView categories={categories} onOpen={openFromHistory} onFollowUp={followUpFromHistory} /></main>
      )}
      {view === "memory" && (
        <main className="single"><MemoryView categories={categories} onChange={refreshMemory} /></main>
      )}
      {view === "diagnose" && (
        <>
        <div className="page-title">
          <h1>What's wrong with your appliance?</h1>
          <p>Answers come from the official manual, with every step linked to its page.</p>
        </div>
        <main className="grid">
          <div>
            <CategoryPicker categories={categories} selected={category} onSelect={setCategory}
                            onCreated={(m) => refresh(m.appliance_type)} />
            <ManualList category={current} manuals={categoryManuals} onUploaded={(m) => refresh(m.appliance_type)} />
            {followUp && (
              <div className="card followup">
                <div className="row-icon"><Icon name="reply" size={18} /><b>Following up on:</b> {followUp.question}</div>
                <div className="meta">The assistant knows what was already suggested and will look for the next likely cause.</div>
                <button className="link" onClick={() => setFollowUp(null)}>Cancel follow-up</button>
              </div>
            )}
            {memoryNote(appliances, category) && (
              <label className="memory-chip">
                <input type="checkbox" checked={useMemory} onChange={(e) => setUseMemory(e.target.checked)} />
                <Icon name="house" size={16} /> Using your saved appliance: <b>{memoryNote(appliances, category).replace(/^The user's [^:]+: /, "")}</b>
              </label>
            )}
            <ProblemForm text={text} onText={setText} image={image} onImage={setImage}
                         onSubmit={() => run()} disabled={running || reading} running={running || reading}
                         busyLabel={reading ? "Reading the photo…" : undefined}
                         placeholder={followUp ? "What happened after trying those steps? e.g. still not draining" : undefined}
                         category={category} onCategory={setCategory} />
          </div>
          <div>
            {error && <div className="card error" role="alert">Something went wrong: {error}</div>}
            {photoRead && !running && !result && (
              <PhotoConfirm key={photoUrl ?? ""} photo={photoUrl} read={photoRead} busy={reading}
                            onConfirm={(f) => run(f)} onWithoutPhoto={() => run(null, false)} onRetry={checkPhoto} />
            )}
            {!photoRead && (running || !result) && <PipelineSteps running={running} doneUpTo={doneSteps} />}
            {result && !running && (
              <>
                <DiagnosisCard result={result} />
                <HelpLinks links={result.help_links} />
                <EvidencePanel result={result} />
                <PipelineSteps running={false} doneUpTo={doneSteps} trace={result.trace} />
              </>
            )}
          </div>
        </main>
        </>
      )}
    </>
  );
}
