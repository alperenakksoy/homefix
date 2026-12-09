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
