import { useEffect, useState } from "react";

interface Props {
  text: string;
  onText: (t: string) => void;
  image: File | null;
  onImage: (f: File | null) => void;
  onSubmit: () => void;
  disabled: boolean;
  running: boolean;
}

export default function ProblemForm({ text, onText, image, onImage, onSubmit, disabled, running }: Props) {
  // Turn the chosen File into a temporary URL so we can preview it in <img>.
  const [preview, setPreview] = useState<string | null>(null);
  useEffect(() => {
    if (!image) { setPreview(null); return; }
    const url = URL.createObjectURL(image);
    setPreview(url);
    return () => URL.revokeObjectURL(url);   // cleanup: free memory when image changes
  }, [image]);

  return (
    <section className="card">
      <h2>2 · Describe the problem</h2>
      <label htmlFor="q">What is happening?</label>
      <textarea id="q" value={text} onChange={(e) => onText(e.target.value)} />

      <label htmlFor="photo">Photo of the issue or error code</label>
      {/* capture="environment" opens the rear camera on phones */}
      <input id="photo" type="file" accept="image/*" capture="environment"
             onChange={(e) => onImage(e.target.files?.[0] ?? null)} />
      {preview && <img className="photo" src={preview} alt="Your uploaded photo" />}

      <button className="btn" onClick={onSubmit} disabled={disabled || text.trim() === ""}>
        {running ? "Running…" : "Diagnose"}
      </button>
    </section>
  );
}
