/**
 * THE API CONTRACT between frontend and backend.
 *
 * LEARN: agreeing on these types FIRST lets two people work in parallel. The
 * frontend uses a mock that returns this shape; the backend (FastAPI) must
 * return exactly this shape. Keep docs/API_CONTRACT.md in sync with this file.
 */

export interface Manual {
  id: string;
  name: string;
  pages: number;
  brand: string;
  appliance_type: string;
}

/** What needs fixing. id = the appliance_type stored on manuals ("washer", "tv", or a custom slug). */
export interface Category {
  id: string;
  label: string;
  icon: string;
  builtin: boolean;     // false = created by a user under "Others"
  manuals: number;      // how many manuals are indexed for it
}

/** POST /manuals (multipart). Set `new_category` to create a category with this upload. */
export interface UploadManualRequest {
  file: File;
  brand: string;
  model: string;
  category?: string;
  new_category?: string;
}

export interface DiagnoseRequest {
  text: string;
  category?: string | null;  // chosen category id; sent as appliance_type
  memory?: string;           // short note about the user's remembered appliance
  follow_up?: string;        // summary of an earlier case this question follows up on
  image?: File | null;       // phone photo of the error / appliance
  confirmed_photo?: PhotoFacts | null;  // what the photo shows, checked by the user: sent instead of the image
  manual_ids: string[];      // which manuals the user selected
}

/** One line in the "agent pipeline" panel (what the agent did). */
export interface TraceStep {
  title: string;
  detail: string;
}

/** A fix step. `citations` are ids that point into the evidence lists. */
export interface FixStep {
  text: string;
  citations: string[];       // e.g. ["manual:p31", "forum:r1"]
}

/** Official evidence: a retrieved region of a manual page. */
export interface ManualEvidence {
  id: string;                // "manual:p31"
  manual_name: string;
  page: number;
  section: string;
  kind: "table" | "paragraph" | "figure";
  // for tables: rows[0] is the header. highlight_row = index of the matching row.
  table?: { rows: string[][]; highlight_row?: number };
  text?: string;
  page_image_url?: string;   // rendered page (served by the API at /pages/...)
  matched_by?: "text" | "image" | "text+image";  // image = found by CLIP image search
}

/** Community evidence: a similar forum case or repair video. */
export interface ForumEvidence {
  id: string;                // "forum:r1" | "forum:y1"
  source: "reddit" | "ifixit" | "youtube" | "forum";
  url: string;
  title?: string;
  excerpt: string;
  resolved: boolean;
  score: number;             // upvotes
  similarity: number;        // 0..1
}

/** A ready-made search link ("Search Reddit for Bosch washer E18"). Always valid, no API needed. */
export interface HelpLink {
  kind: "reddit" | "youtube" | "ifixit";
  label: string;
  url: string;
}

export interface DiagnoseResponse {
  diagnosis: string;
  confidence: number;        // 0..1
  extracted: { error_code?: string; brand?: string; appliance_type?: string; message?: string; damage?: string[] };
  steps: FixStep[];
  safety_note?: string;
  manual_evidence: ManualEvidence[];
  forum_evidence: ForumEvidence[];
  trace: TraceStep[];
  help_links?: HelpLink[];
  /** llm = written by the model · extractive = model unavailable, manual sentences used · no_evidence = no model call */
  answer_mode?: "llm" | "extractive" | "no_evidence" | "danger";   // danger = fixed safety advice, no steps
  /** Device, brand or error code not covered by the indexed manuals (shown above the answer). */
  coverage?: CoverageNote[];
  tokens?: { context: number; prompt: number; naive_top5_chunks: number; retrieved?: number; saved_pct: number };
  /** true = the same problem with the same evidence was answered before: reused, no LLM call */
  cached?: boolean;
}

/** What the vision model read on a photo (after the code was checked against the manuals). */
export interface PhotoFacts {
  error_code: string | null;
  brand: string | null;
  model: string | null;
  description?: string | null;
  message?: string | null;           // words on the display, when it shows no code
  message_en?: string | null;        // the same in English (the manuals are English)
  manual_hint?: string | null;       // the manual sentence the user picked as matching
  damage?: Damage[];
}

/** Visible damage: described by the vision model, judged by rules (src/homefix/damage.py). */
export interface Damage {
  type: string;
  part: string;
  detail: string;
  sure: boolean;
  label?: string;
  advice?: { danger: boolean; text: string } | null;
}

/** A manual sentence that contains the message on the display. */
export interface MessageMatch { text: string; cite: string; manual_name: string; page: number; page_image_url: string }

/** Answer of the "read the photo first" request (workflow 04 with read_only=1). */
export interface PhotoRead {
  read: PhotoFacts & { raw_code: string | null; appliance_type: string | null };
  readable: boolean;                 // false = the vision call failed (e.g. per-minute limit)
  quality: { issues: string[]; advice: string[] } | null;
  notes: CoverageNote[];
  matches?: MessageMatch[];
  known_codes: string[];             // codes in this appliance's manuals (for the code field's suggestions)
}

/** One saved diagnosis (History). */
export interface HistoryItem {
  id: string;
  created_at: number;        // unix seconds
  category?: string | null;
  question: string;
  had_photo: boolean;
  diagnosis: string;
  confidence: number;
  follow_up_of?: string | null;
}

export interface HistoryEntry extends HistoryItem {
  response: DiagnoseResponse;
}

/** Memory: an appliance the user owns (added by hand or learned from a diagnosis). */
export interface Appliance {
  id: string;
  category: string;
  brand: string;
  model: string;
  nickname: string;
  notes: string;
  learned: boolean;
}

/** "Searching 8 dishwasher manuals" / "No LG dishwasher manual here" (GET /suggest, and on answers). */
export interface CoverageNote {
  level: "ok" | "info" | "warn" | "missing";
  text: string;
  action?: { category: string };
}

/** A problem listed in the troubleshooting section of an indexed manual. */
export interface Suggestion {
  text: string;
  appliance_type: string;
  brands: string[];
  manuals: number;
}
