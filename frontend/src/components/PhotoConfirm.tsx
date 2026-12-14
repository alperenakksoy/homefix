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
  const [message, setMessage] = useState(read.read.message ?? "");
  const found = read.read.damage ?? [];
  const [kept, setKept] = useState(found.map((d) => d.sure));        // unsure damage starts unticked
  const [hint, setHint] = useState<string | null>(null);
  const matches = read.matches ?? [];
  const damage = found.filter((_, i) => kept[i]);
  const danger = damage.find((d) => d.advice?.danger);
  const known = read.known_codes ?? [];
  const typed = code.trim().toUpperCase().replace(/[\s:-]/g, "");
  const unknown = typed !== "" && known.length > 0 && !known.includes(typed);
  const nothing = !read.read.error_code && !read.read.brand && !read.read.model && !read.read.message && !found.length;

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
      <h2><Icon name="camera" size={18} /> {nothing ? "Nothing readable on the photo" : read.read.error_code ? "Is this what your display shows?" : "Is this what your photo shows?"}</h2>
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
          {read.read.message && (
            <>
              <label htmlFor="pc-msg">Message on the display</label>
              <input id="pc-msg" className="input" value={message} onChange={(e) => setMessage(e.target.value)} autoComplete="off" />
              {read.read.message_en && read.read.message_en.toLowerCase() !== read.read.message.toLowerCase() &&
                <small className="meta">In English: {read.read.message_en}</small>}
            </>
          )}
          <label htmlFor="pc-brand">Brand</label>
          <input id="pc-brand" className="input" value={brand} onChange={(e) => setBrand(e.target.value)}
                 placeholder="not visible" autoComplete="off" />
          {read.read.description && <p className="meta">{read.read.description}</p>}
        </div>
      </div>
      {found.length > 0 && (
        <fieldset className="pc-damage">
          <legend>Damage I can see. Untick what's wrong.</legend>
          {found.map((d, i) => (
            <label key={i}>
              <input type="checkbox" checked={kept[i]} onChange={() => setKept(kept.map((k, j) => (j === i ? !k : k)))} />
              <span><b>{d.label}</b>{!d.sure && " (not sure)"}{d.detail && <small className="meta">{d.detail}</small>}</span>
            </label>
          ))}
        </fieldset>
      )}
      {danger && <div className="safety" role="alert"><Icon name="warning" size={18} /><div><b>Not safe.</b> {danger.advice!.text}</div></div>}
      {matches.length > 0 && !danger && (
        <fieldset className="pc-damage">
          <legend>Your manuals mention this message. Pick one if it fits.</legend>
          {matches.map((m) => (
            <label key={m.cite}>
              <input type="radio" name="pc-match" checked={hint === m.text} onChange={() => setHint(m.text)} />
              <span>{m.text}<small className="meta"><a href={m.page_image_url} target="_blank" rel="noopener noreferrer">{m.manual_name}, page {m.page}</a></small></span>
            </label>
          ))}
        </fieldset>
      )}
      {read.read.message && !matches.length && !danger && <p className="meta">None of these manuals contain this message. You can still search with it.</p>}
      {read.notes.length > 0 && <ul className="coverage">{read.notes.map((n) => <Note key={n.text} n={n} />)}</ul>}
      <div className="row-btns">
        <button className="btn" disabled={busy}
                onClick={() => onConfirm({ error_code: code.trim() || null, brand: brand.trim() || null,
                                           model: read.read.model, description: read.read.description ?? null,
                                           message: message.trim() || null, manual_hint: hint, damage,
                                           // an edited message makes the model's translation wrong
                                           message_en: message === read.read.message ? read.read.message_en ?? null : null })}>
          {danger ? "Yes, what now?" : nothing && !code.trim() && !brand.trim() ? "Search with my description" : "Yes, find a fix"}
        </button>
        <button className="btn ghost" onClick={onWithoutPhoto} disabled={busy}>Ignore photo</button>
      </div>
    </section>
  );
}

function Note({ n }: { n: CoverageNote }) {
  return <li className={"cov " + n.level}><Icon name={NOTE_ICON[n.level]} size={15} /><span>{n.text}</span></li>;
}
