/**
 * Types for the RAG stages and their live events (used by the /architecture page).
 * Each stage returns the state the previous one produced plus its own additions (see src/homefix/api.py).
 */

export interface RagQuery {
  question: string;
  search_text: string;
  semantic_text: string;
  error_codes: string[];
  brand: string | null;
  model: string | null;
  appliance_type: string | null;
  origin: Record<string, string>;
}

export interface Candidate {
  point_id: string;
  cite: string;
  source: "manual" | "forum";
  manual_id?: string;
  brand?: string;
  model?: string;
  page_no?: number;
  kind?: string;
  text?: string;
  title?: string;
  lanes: Record<string, number>;      // lane -> rank (1 = best)
  rrf: number;
  exact_code?: boolean;
  also_in?: string[];
  relevance?: number;                 // after rerank (0..1)
  retrieval_rank?: number;
  rerank_rank?: number;
  score?: number;
}

export interface Source {
  sid: string;
  cite: string;
  source: "manual" | "forum";
  brand?: string;
  model?: string;
  page_no?: number;
  passage: string;
  how: string;
  relevance?: number;
  tokens: number;
  also_in?: string[];
}

export interface RagContext {
  sources: Source[];
  context: string;
  prompt: string;
  tokens: { context: number; prompt: number; naive_top5_chunks: number; retrieved: number; saved_pct: number };
  enough_evidence: boolean;
}

export interface RagState {
  input: Record<string, unknown>;
  query: RagQuery;
  trace: { title: string; detail: string }[];
  candidates?: { manual: Candidate[]; forum: Candidate[] };
  retrieval?: { filter: string; lanes: Record<string, number>; duplicates_merged: number };
  context?: RagContext;
}

export interface IndexStats {
  collections: Record<"manuals" | "forum" | "pages", { name: string; points: number }>;
  manuals: number;
  error_codes: number;
  kinds: Record<string, number>;
  chunk_tokens: { median: number; max: number; total: number; histogram: { from: number; to: number | null; count: number }[] };
  settings: { chunk_tokens: number; chunk_overlap_tokens: number; context_tokens: number; min_relevance: number;
              rrf_k: number; lane_weights: Record<string, number>; max_sources: number; naive_top_k: number };
  models: Record<string, string>;
  system_prompt_tokens: number;
}

export const ragStats = async (): Promise<IndexStats> => {
  const r = await fetch("/rag/stats");
  if (!r.ok) throw new Error(`Index statistics unavailable (HTTP ${r.status}). Is the HomeFix API running?`);
  return r.json();
};

/* ---------- "Break the RAG" and "With and without RAG" ---------- */
async function post<T>(url: string, body: unknown): Promise<T> {
  const r = await fetch(url, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
  if (!r.ok) throw new Error((await r.json().catch(() => null))?.detail ?? `The HomeFix API answered HTTP ${r.status}.`);
  return r.json();
}

export interface PlaySwitches { bm25: boolean; dense: boolean; code: boolean; rerank: boolean; compress: boolean }
export interface PlayQuestion { id: string; text: string; category: string | null; try: string; in_manuals: boolean }
export interface PlayRun {
  results: { rank: number; cite: string; brand?: string; model?: string; page_no: number; text: string; lanes: Record<string, number>;
             relevance: number | null; exact_code: boolean; correct: boolean | null }[];
  gold_rank: number | null;          // rank of the first correct page, null = not in the top 10
  tokens: number;
  calls_llm: boolean;
  sent_passages: number;
  ms: number;
}
export const playQuestions = async (): Promise<PlayQuestion[]> => {
  const r = await fetch("/rag/playground/questions");
  if (!r.ok) throw new Error(`Example questions unavailable (HTTP ${r.status}). Is the HomeFix API running?`);
  return r.json();
};
export const playground = (body: { question_id?: string; text?: string; category?: string } & PlaySwitches) =>
  post<{ question: string; has_gold: boolean; full: PlayRun; yours: PlayRun }>("/rag/playground", body);

/** The language model alone (n8n workflow 06): no retrieval. */
export interface PlainAnswer { text: string | null; error: string | null; tokens?: { input?: number; output?: number } }
export async function plainAnswer(text: string, category: string): Promise<PlainAnswer> {
  const form = new FormData();
  form.append("text", text);
  if (category) form.append("appliance_type", category);
  const r = await fetch("/api/plain-llm", { method: "POST", body: form });
  if (!r.ok) throw new Error(`The plain model did not answer (HTTP ${r.status}). Is workflow 06 active?`);
  return r.json();
}
export interface PlainCheck { diagnosis: string; steps: { text: string; support: number | null }[]; rag_support: (number | null)[] }
export const compareCheck = (plain_text: string, rag_steps: string[], passages: string[]) =>
  post<PlainCheck>("/rag/compare_check", { plain_text, rag_steps, passages });
