import { useState } from "react";
import type { CoverageNote, PhotoFacts, PhotoRead } from "../api/types";
import Icon from "./Icon";

interface Props {
  photo: string | null;              // preview URL of the user's photo
  read: PhotoRead;
  busy: boolean;
  onConfirm: (facts: PhotoFacts) => void;   // search with these facts (no second photo read)
  onWithoutPhoto: () => void;               // search with the text only
  onRetry: () => void;                      // read the photo again (after a failed read)
}

const NOTE_ICON: Record<CoverageNote["level"], string> = { ok: "check", info: "database", warn: "warning", missing: "warning" };

/**
 * The vision model can misread a display, and a wrong code sends retrieval to the wrong page.
 * So the user sees what was read and confirms or corrects it BEFORE anything is searched.
 */
export default function PhotoConfirm({ photo, read, busy, onConfirm, onWithoutPhoto, onRetry }: Props) {
  const [code, setCode] = useState(read.read.error_code ?? "");
  const [brand, setBrand] = useState(read.read.brand ?? "");
  const known = read.known_codes ?? [];
  const typed = code.trim().toUpperCase().replace(/[\s:-]/g, "");
  const unknown = typed !== "" && known.length > 0 && !known.includes(typed);
  const nothing = !read.read.error_code && !read.read.brand && !read.read.model;

  if (!read.readable) {
    return (
      <section className="card photo-confirm">
        <h2><Icon name="camera" size={18} /> The photo couldn't be read</h2>
        <ul className="coverage">{read.notes.map((n) => <Note key={n.text} n={n} />)}</ul>
        <div className="row-btns">
          <button className="btn" onClick={onRetry} disabled={busy}>Read it again</button>
          <button className="btn ghost" onClick={onWithoutPhoto} disabled={busy}>Search without it</button>
        </div>
      </section>
    );
  }

  return (
    <section className="card photo-confirm">
      <h2><Icon name="camera" size={18} /> {nothing ? "Nothing readable on the photo" : "Is this what your display shows?"}</h2>
      <div className="pc-body">
        {photo && <img src={photo} alt="Your photo" />}
        <div className="pc-fields">
          <label htmlFor="pc-code">Error code</label>
          <input id="pc-code" className="input" value={code} onChange={(e) => setCode(e.target.value)}
                 placeholder="none" list="pc-known" autoComplete="off" spellCheck={false} />
          <datalist id="pc-known">{known.map((c) => <option key={c} value={c} />)}</datalist>
          {read.read.raw_code && read.read.raw_code !== read.read.error_code && (
            <small className="meta">Read as “{read.read.raw_code}”{read.read.error_code ? `, closest code in your manuals: ${read.read.error_code}` : ""}</small>
          )}
          {unknown && <small className="meta warn-text">{typed} isn't in these manuals. Check the display, or search anyway.</small>}
          <label htmlFor="pc-brand">Brand</label>
          <input id="pc-brand" className="input" value={brand} onChange={(e) => setBrand(e.target.value)}
                 placeholder="not visible" autoComplete="off" />
          {read.read.description && <p className="meta">{read.read.description}</p>}
        </div>
      </div>
      {read.notes.length > 0 && <ul className="coverage">{read.notes.map((n) => <Note key={n.text} n={n} />)}</ul>}
      <div className="row-btns">
        <button className="btn" disabled={busy}
                onClick={() => onConfirm({ error_code: code.trim() || null, brand: brand.trim() || null,
                                           model: read.read.model, description: read.read.description ?? null })}>
          {nothing && !code.trim() && !brand.trim() ? "Search with my description" : "Yes, find a fix"}
        </button>
        <button className="btn ghost" onClick={onWithoutPhoto} disabled={busy}>Ignore photo</button>
      </div>
    </section>
  );
}

function Note({ n }: { n: CoverageNote }) {
  return <li className={"cov " + n.level}><Icon name={NOTE_ICON[n.level]} size={15} /><span>{n.text}</span></li>;
}
