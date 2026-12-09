import { useEffect, useState } from "react";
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
}

// One click fills the box: helps first-time users see what a good question looks like.
const EXAMPLES = [
  "My Bosch washer shows E18 and there is still water inside",
  "My Samsung fridge is warm but the freezer still works",
  "My dishwasher won't drain and smells bad",
];

export default function ProblemForm({ text, onText, image, onImage, onSubmit, disabled, running, placeholder }: Props) {
  // Turn the chosen File into a temporary URL so we can preview it in <img>.
  const [preview, setPreview] = useState<string | null>(null);
  useEffect(() => {
    if (!image) { setPreview(null); return; }
    const url = URL.createObjectURL(image);
    setPreview(url);
    return () => URL.revokeObjectURL(url);   // cleanup: free memory when image changes
  }, [image]);

  const canSubmit = !disabled && text.trim() !== "";

  return (
    <section className="card">
      <h2><span className="step-n">2</span>Describe the problem</h2>
      <label htmlFor="q">What is happening? Mention the brand and any error code on the display.</label>
      <textarea id="q" value={text} onChange={(e) => onText(e.target.value)}
                placeholder={placeholder ?? "e.g. My Bosch washer shows E18 and there is still water inside"}
                onKeyDown={(e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey) && canSubmit) onSubmit(); }} />

      <div className="chips" aria-label="Example questions">
        <span className="meta">Examples</span>
        {EXAMPLES.map((ex) => (
          <button key={ex} type="button" className="chip" onClick={() => onText(ex)}>{ex}</button>
        ))}
      </div>

      {/* capture="environment" opens the rear camera on phones */}
      <label className="photo-pick" htmlFor="photo">
        <Icon name="camera" size={18} />
        <span>{image ? "Change photo" : "Add a photo of the display"} <span className="muted">optional</span></span>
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
        {running ? "Looking for a fix…" : "Find a fix"}
      </button>
      <div className="meta hint center">Press ⌘ Return to send</div>
    </section>
  );
}
