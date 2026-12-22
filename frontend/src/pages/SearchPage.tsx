import React, { useState } from "react";
import { api, ApiClientError } from "../api/client";
import { StatusBanner } from "../components/StatusBanner";
import type { SearchMode, SearchResultItem } from "../types/api";

interface SearchPageProps {
  onUnauthorized: () => void;
}

export const SearchPage: React.FC<SearchPageProps> = ({ onUnauthorized }) => {
  const [query, setQuery] = useState("");
  const [mode, setMode] = useState<SearchMode>("hybrid");
  const [limit, setLimit] = useState("10");
  const [category, setCategory] = useState("");
  const [minImportance, setMinImportance] = useState("");

  const [results, setResults] = useState<SearchResultItem[] | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!query.trim()) return;
    setLoading(true);
    setError(null);
    try {
      const res = await api.searchMemories({
        query: query.trim(),
        mode,
        limit: Number(limit),
        category: category.trim() || undefined,
        min_importance: minImportance ? Number(minImportance) : undefined,
      });
      setResults(res.results);
    } catch (err) {
      if (err instanceof ApiClientError && err.status === 401) {
        onUnauthorized();
        return;
      }
      setError(err instanceof Error ? err.message : "Search failed");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="page-stack">
      {error ? <StatusBanner kind="error" message={error} onDismiss={() => setError(null)} /> : null}

      <section className="panel">
        <h2>Hybrid Search</h2>
        <form className="form-grid" onSubmit={(e) => void handleSearch(e)}>
          <label className="field field-wide">
            <span>Query</span>
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              required
              placeholder="e.g. which database engine did we pick?"
            />
          </label>
          <label className="field">
            <span>Mode</span>
            <select value={mode} onChange={(e) => setMode(e.target.value as SearchMode)}>
              <option value="hybrid">Hybrid (RRF k=60)</option>
              <option value="semantic">Semantic (pgvector)</option>
              <option value="keyword">Keyword (tsvector)</option>
            </select>
          </label>
          <label className="field">
            <span>Limit (1 - 20)</span>
            <input
              type="number"
              min="1"
              max="20"
              value={limit}
              onChange={(e) => setLimit(e.target.value)}
            />
          </label>
          <label className="field">
            <span>Category filter</span>
            <input
              type="text"
              value={category}
              onChange={(e) => setCategory(e.target.value)}
              placeholder="optional"
            />
          </label>
          <label className="field">
            <span>Min importance</span>
            <input
              type="number"
              min="0"
              max="1"
              step="0.05"
              value={minImportance}
              onChange={(e) => setMinImportance(e.target.value)}
              placeholder="optional"
            />
          </label>
          <div className="form-actions">
            <button type="submit" className="btn btn-primary" disabled={loading}>
              {loading ? "Searching..." : "Search"}
            </button>
          </div>
        </form>
      </section>

      <section className="panel">
        <h2>Results {results ? `(${results.length})` : ""}</h2>
        {loading ? (
          <p className="muted">Running retrieval...</p>
        ) : results === null ? (
          <p className="muted">Enter a query above to search this namespace.</p>
        ) : results.length === 0 ? (
          <p className="muted">No matching memories found.</p>
        ) : (
          <div className="card-list">
            {results.map((item) => (
              <article key={item.id} className="item-card">
                <div className="item-header">
                  <div>
                    <h3>{item.title}</h3>
                    <div className="meta-row">
                      <span className="chip">score: {item.relevance_score.toFixed(4)}</span>
                      {item.keyword_rank !== null ? (
                        <span className="muted">kw #{item.keyword_rank}</span>
                      ) : null}
                      {item.semantic_rank !== null ? (
                        <span className="muted">sem #{item.semantic_rank}</span>
                      ) : null}
                      {item.category ? <span className="muted">{item.category}</span> : null}
                    </div>
                  </div>
                </div>
                <p className="item-body">{item.content}</p>
              </article>
            ))}
          </div>
        )}
      </section>
    </div>
  );
};
