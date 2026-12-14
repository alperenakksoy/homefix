import { useEffect, useState } from "react";
import { suggest } from "../api/client";
import type { CoverageNote, Suggestion } from "../api/types";
import Icon from "./Icon";

interface Props {
  text: string;
  onText: (t: string) => void;
  image: File | null;
  onImage: (f: File | null) => void;
  onSubmit: () => void;
  disabled: boolean;
  running: boolean;
  placeholder?: string;
  busyLabel?: string;           // button text while busy (default "Looking for a fix…")
  category: string | null;
  onCategory: (id: string) => void;
}

const NOTE_ICON: Record<CoverageNote["level"], string> = { ok: "check", info: "database", warn: "warning", missing: "warning" };

export default function ProblemForm({ text, onText, image, onImage, onSubmit, disabled, running, placeholder, busyLabel, category, onCategory }: Props) {
  // Turn the chosen File into a temporary URL so we can preview it in <img>.
  const [preview, setPreview] = useState<string | null>(null);
  useEffect(() => {
    if (!image) { setPreview(null); return; }
    const url = URL.createObjectURL(image);
    setPreview(url);
    return () => URL.revokeObjectURL(url);   // cleanup: free memory when image changes
  }, [image]);

  // Live suggestions + coverage, 180 ms after the user stops typing (older requests are cancelled).
  const [suggestions, setSuggestions] = useState<Suggestion[]>([]);
  const [notes, setNotes] = useState<CoverageNote[]>([]);
  useEffect(() => {
    const ctl = new AbortController();
    const t = setTimeout(() => {
      suggest(text, category, ctl.signal)
        .then((r) => { setSuggestions(r.suggestions); setNotes(r.coverage); })
        .catch(() => { /* aborted or offline: keep the last ones */ });
    }, 180);
    return () => { clearTimeout(t); ctl.abort(); };
  }, [text, category]);

  const canSubmit = !disabled && (text.trim() !== "" || image !== null);
  const typing = text.trim().length > 0;
  const pick = (s: Suggestion) => {
    const brand = s.brands.length === 1 ? `${s.brands[0]} ` : "";
    onText(`${brand}${s.text}`.trim());
    if (!category) onCategory(s.appliance_type);
  };

  return (
    <section className="card">
      <h2><span className="step-n">2</span>Describe the problem</h2>
      <label htmlFor="q">What is happening? Mention the brand and any error code on the display.</label>
      <textarea id="q" value={text} onChange={(e) => onText(e.target.value)}
                placeholder={placeholder ?? "e.g. My Bosch dishwasher shows E:21-30"}
                onKeyDown={(e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey) && canSubmit) onSubmit(); }} />

      {notes.length > 0 && (
        <ul className="coverage" aria-live="polite">
          {notes.map((n) => (
            <li key={n.text} className={"cov " + n.level}>
              <Icon name={NOTE_ICON[n.level]} size={15} />
              <span>{n.text}</span>
              {n.action && <button type="button" className="link" onClick={() => onCategory(n.action!.category)}>Switch</button>}
            </li>
          ))}
        </ul>
      )}

      {suggestions.length > 0 && (
        <div className="suggest">
          <div className="meta">{typing ? "Matching problems in your manuals" : category ? "Questions your manuals can answer" : "Try one of these"}</div>
          <div className="suggest-list">
            {suggestions.map((s) => (
              <button key={s.text} type="button" className="suggestion" onClick={() => pick(s)}>
                <Icon name="search" size={14} />
                <span>{s.text}</span>
                <small>{s.brands.slice(0, 2).join(", ")}{s.manuals > 1 ? ` · ${s.manuals} manuals` : ""}</small>
              </button>
            ))}
          </div>
        </div>
      )}

      {/* capture="environment" opens the rear camera on phones */}
      <label className="photo-pick" htmlFor="photo">
        <Icon name="camera" size={18} />
        <span>{image ? "Change photo" : "Add a photo of the display or the damage"} <span className="muted">optional</span></span>
        <input id="photo" type="file" accept="image/*" capture="environment"
               onChange={(e) => onImage(e.target.files?.[0] ?? null)} />
      </label>
      {preview && (
        <div className="photo-wrap">
          <img className="photo" src={preview} alt="Your uploaded photo" />
          <button type="button" className="link" onClick={() => onImage(null)}>Remove photo</button>
        </div>
      )}

      <button className="btn" onClick={onSubmit} disabled={!canSubmit}>
        {running ? (busyLabel ?? "Looking for a fix…") : image ? "Read photo" : "Find a fix"}
      </button>
      <div className="meta hint center">Press ⌘ Return to send</div>
    </section>
  );
}
