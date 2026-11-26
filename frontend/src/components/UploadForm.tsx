import { useState } from "react";
import { uploadManual } from "../api/client";
import type { Manual } from "../api/types";

interface Props {
  /** Upload into this existing category… */
  category?: string;
  /** …or ask for a new category name (the "Create a category" form). */
  createCategory?: boolean;
  onDone: (m: Manual) => void;
  onCancel?: () => void;
}

/** PDF upload. Used for "add a manual to this category" and "create a new category". */
export default function UploadForm({ category, createCategory, onDone, onCancel }: Props) {
  const [name, setName] = useState("");
  const [brand, setBrand] = useState("");
  const [model, setModel] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const ready = !!file && (!createCategory || name.trim() !== "") && !busy;

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!file) return;
    setBusy(true); setError(null);
    try {
      const m = await uploadManual({ file, brand, model, category, new_category: createCategory ? name : undefined });
      onDone(m);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="upload" onSubmit={submit}>
      {createCategory && (
        <>
          <label htmlFor="cat-name">Category name</label>
          <input id="cat-name" className="input" value={name} onChange={(e) => setName(e.target.value)}
                 placeholder="e.g. Coffee machine, Boiler, Microwave" maxLength={40} />
        </>
      )}
      <div className="row2">
        <div>
          <label htmlFor="up-brand">Brand</label>
          <input id="up-brand" className="input" value={brand} onChange={(e) => setBrand(e.target.value)} placeholder="e.g. De'Longhi" />
        </div>
        <div>
          <label htmlFor="up-model">Model <span className="muted">(optional)</span></label>
          <input id="up-model" className="input" value={model} onChange={(e) => setModel(e.target.value)} placeholder="e.g. ECAM22" />
        </div>
      </div>
      <label htmlFor="up-file">Manual (PDF)</label>
      <input id="up-file" type="file" accept="application/pdf,.pdf" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
      <div className="meta hint">Use the official manual from the manufacturer's website. Scanned PDFs without text won't work.</div>
      {error && <div className="form-error" role="alert">{error}</div>}
      <div className="row-btns">
        <button className="btn" type="submit" disabled={!ready}>
          {busy ? "Reading the manual… (up to a minute)" : createCategory ? "Create category" : "Add manual"}
        </button>
        {onCancel && <button type="button" className="btn ghost" onClick={onCancel} disabled={busy}>Cancel</button>}
      </div>
    </form>
  );
}
