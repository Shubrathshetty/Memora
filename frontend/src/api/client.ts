import type {
  ApiErrorBody,
  ApiKeyInfo,
  ApiKeyRevokeResponse,
  CompactionDryRunResponse,
  CompactionRunResponse,
  Memory,
  MemoryCreateInput,
  MemoryListResponse,
  NamespaceStats,
  PointerCreateInput,
  PointerInfo,
  SearchMode,
  SearchResponse,
  SessionResponse,
} from "../types/api";

const API_BASE = import.meta.env.VITE_API_BASE ?? "";

export class ApiClientError extends Error {
  status: number;
  code: string;

  constructor(status: number, code: string, message: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const method = (init.method ?? "GET").toUpperCase();
  const headers = new Headers(init.headers);

  if (init.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (method === "POST" || method === "PATCH" || method === "PUT" || method === "DELETE") {
    headers.set("X-Requested-With", "XMLHttpRequest");
  }

  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    method,
    headers,
    credentials: "include",
  });

  if (res.status === 204) {
    return undefined as T;
  }

  const contentType = res.headers.get("content-type") ?? "";
  if (!res.ok) {
    if (contentType.includes("application/json")) {
      const data = (await res.json()) as ApiErrorBody;
      throw new ApiClientError(
        res.status,
        data.error?.code ?? "api_error",
        data.error?.message ?? `Request failed (${res.status})`,
      );
    }
    const text = await res.text();
    throw new ApiClientError(res.status, "api_error", text || `Request failed (${res.status})`);
  }

  if (contentType.includes("application/json")) {
    return (await res.json()) as T;
  }
  return (await res.text()) as unknown as T;
}

export const api = {
  createSession(apiKey: string): Promise<SessionResponse> {
    return request<SessionResponse>("/v1/session", {
      method: "POST",
      body: JSON.stringify({ api_key: apiKey }),
    });
  },

  deleteSession(): Promise<{ status: string }> {
    return request<{ status: string }>("/v1/session", { method: "DELETE" });
  },

  getStats(): Promise<NamespaceStats> {
    return request<NamespaceStats>("/v1/stats");
  },

  listMemories(params: {
    limit?: number;
    offset?: number;
    category?: string;
  } = {}): Promise<MemoryListResponse> {
    const qs = new URLSearchParams();
    if (params.limit !== undefined) qs.set("limit", String(params.limit));
    if (params.offset !== undefined) qs.set("offset", String(params.offset));
    if (params.category) qs.set("category", params.category);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<MemoryListResponse>(`/v1/memories${suffix}`);
  },

  createMemory(input: MemoryCreateInput): Promise<Memory> {
    return request<Memory>("/v1/memories", {
      method: "POST",
      body: JSON.stringify(input),
    });
  },

  deleteMemory(id: string): Promise<void> {
    return request<void>(`/v1/memories/${encodeURIComponent(id)}`, {
      method: "DELETE",
    });
  },

  searchMemories(params: {
    query: string;
    mode: SearchMode;
    limit?: number;
    category?: string;
    min_importance?: number;
  }): Promise<SearchResponse> {
    return request<SearchResponse>("/v1/memories/search", {
      method: "POST",
      body: JSON.stringify({
        query: params.query,
        mode: params.mode,
        limit: params.limit ?? 10,
        category: params.category || null,
        min_importance: params.min_importance ?? null,
      }),
    });
  },

  dryRunCompaction(): Promise<CompactionDryRunResponse> {
    return request<CompactionDryRunResponse>("/v1/compaction/dry-run", {
      method: "POST",
      body: JSON.stringify({}),
    });
  },

  runCompaction(): Promise<CompactionRunResponse> {
    return request<CompactionRunResponse>("/v1/compaction/run", {
      method: "POST",
      body: JSON.stringify({}),
    });
  },

  listKeys(): Promise<ApiKeyInfo[]> {
    return request<ApiKeyInfo[]>("/v1/keys");
  },

  revokeKey(keyId: string): Promise<ApiKeyRevokeResponse> {
    return request<ApiKeyRevokeResponse>(`/v1/keys/${encodeURIComponent(keyId)}/revoke`, {
      method: "POST",
    });
  },

  listPointers(): Promise<PointerInfo[]> {
    return request<PointerInfo[]>("/v1/pointers");
  },

  createPointer(input: PointerCreateInput): Promise<PointerInfo> {
    return request<PointerInfo>("/v1/pointers", {
      method: "POST",
      body: JSON.stringify(input),
    });
  },

  getPointerContent(id: string): Promise<string> {
    return request<string>(`/v1/pointers/${encodeURIComponent(id)}`);
  },

  deletePointer(id: string): Promise<void> {
    return request<void>(`/v1/pointers/${encodeURIComponent(id)}`, {
      method: "DELETE",
    });
  },
};
