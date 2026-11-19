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

export interface DiagnoseRequest {
  text: string;
  image?: File | null;       // phone photo of the error / appliance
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
  page_image_url?: string;   // later: ColPali page image
}

/** Community evidence: a similar forum case. */
export interface ForumEvidence {
  id: string;                // "forum:r1"
  source: "reddit" | "ifixit" | "forum";
  url: string;
  excerpt: string;
  resolved: boolean;
  score: number;             // upvotes
  similarity: number;        // 0..1
}

export interface DiagnoseResponse {
  diagnosis: string;
  confidence: number;        // 0..1
  extracted: { error_code?: string; brand?: string; appliance_type?: string };
  steps: FixStep[];
  safety_note?: string;
  manual_evidence: ManualEvidence[];
  forum_evidence: ForumEvidence[];
  trace: TraceStep[];
}
