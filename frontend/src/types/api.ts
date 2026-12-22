export interface ApiErrorBody {
  error?: {
    code: string;
    message: string;
  };
}

export interface SessionResponse {
  namespace_id: string;
  key_id: string;
  expires_at: string;
}

export interface NamespaceStats {
  namespace_id: string;
  total_memories: number;
  summary_memories: number;
  active_pointers: number;
  active_api_keys: number;
  completed_compaction_runs: number;
  invalidated_compaction_runs: number;
}

export interface Memory {
  id: string;
  namespace_id: string;
  title: string;
  content: string;
  tags: string[];
  category: string | null;
  importance: number;
  metadata: Record<string, unknown> | null;
  source: string | null;
  is_summary: boolean;
  created_at: string;
  updated_at: string;
  expires_at: string | null;
}

export interface MemoryListResponse {
  items: Memory[];
  total: number;
  limit: number;
  offset: number;
}

export interface MemoryCreateInput {
  title: string;
  content: string;
  tags: string[];
  category: string | null;
  importance: number;
  source: string | null;
}

export type SearchMode = "hybrid" | "keyword" | "semantic";

export interface SearchResultItem extends Memory {
  relevance_score: number;
  keyword_rank: number | null;
  semantic_rank: number | null;
}

export interface SearchResponse {
  results: SearchResultItem[];
  total: number;
  query: string;
  mode: SearchMode;
}

export interface ApiKeyInfo {
  id: string;
  namespace_id: string;
  key_prefix: string;
  is_revoked: boolean;
  expires_at: string | null;
  created_at: string;
  last_used_at: string | null;
}

export interface ApiKeyRevokeResponse {
  id: string;
  namespace_id: string;
  is_revoked: boolean;
}

export interface PointerInfo {
  id: string;
  namespace_id: string;
  content_type: string;
  content_size: number;
  created_at: string;
  expires_at: string;
}

export interface PointerCreateInput {
  content: string;
  content_type: string;
  ttl_seconds: number;
}

export interface CompactionRunAudit {
  id: string;
  namespace_id: string;
  group_hash: string;
  summary_memory_id: string | null;
  status: string;
  source_count: number;
  created_at: string;
  completed_at: string | null;
  error: string | null;
}

export interface CompactionDryRunResponse {
  eligible_count: number;
  group_hash: string | null;
  already_compacted: boolean;
  eligible_memories: Memory[];
}

export interface CompactionRunResponse {
  run: CompactionRunAudit;
  summary_memory: Memory | null;
  idempotent_hit: boolean;
}
