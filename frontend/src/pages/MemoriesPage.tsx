import React, { useCallback, useEffect, useState } from "react";
import { api, ApiClientError } from "../api/client";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { StatusBanner } from "../components/StatusBanner";
import type { Memory, NamespaceStats } from "../types/api";

interface MemoriesPageProps {
  onUnauthorized: () => void;
}

export const MemoriesPage: React.FC<MemoriesPageProps> = ({ onUnauthorized }) => {
  const [memories, setMemories] = useState<Memory[]>([]);
  const [total, setTotal] = useState(0);
  const [stats, setStats] = useState<NamespaceStats | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const [tagsText, setTagsText] = useState("");
  const [category, setCategory] = useState("");
  const [importance, setImportance] = useState("0.5");
  const [source, setSource] = useState("");
  const [creating, setCreating] = useState(false);
  const [compacting, setCompacting] = useState(false);

  const [deleteTarget, setDeleteTarget] = useState<Memory | null>(null);
  const [deleting, setDeleting] = useState(false);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [listRes, statsRes] = await Promise.all([
        api.listMemories({ limit: 50, offset: 0 }),
        api.getStats(),
      ]);
      setMemories(listRes.items);
      setTotal(listRes.total);
      setStats(statsRes);
    } catch (err) {
      if (err instanceof ApiClientError && err.status === 401) {
        onUnauthorized();
        return;
      }
      setError(err instanceof Error ? err.message : "Failed to load memories");
    } finally {
      setLoading(false);
    }
  }, [onUnauthorized]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setCreating(true);
    setError(null);
    setSuccess(null);
    try {
      const tags = tagsText
        .split(",")
        .map((t) => t.trim())
        .filter(Boolean);
      await api.createMemory({
        title: title.trim(),
        content: content.trim(),
        tags,
        category: category.trim() || null,
        importance: Number(importance),
        source: source.trim() || null,
      });
      setTitle("");
      setContent("");
      setTagsText("");
      setCategory("");
      setImportance("0.5");
      setSource("");
      setSuccess("Memory stored.");
      await loadData();
    } catch (err) {
      if (err instanceof ApiClientError && err.status === 401) {
        onUnauthorized();
        return;
      }
      setError(err instanceof Error ? err.message : "Failed to create memory");
    } finally {
      setCreating(false);
    }
  };

  const handleRunCompaction = async () => {
    setCompacting(true);
    setError(null);
    setSuccess(null);
    try {
      const res = await api.runCompaction();
      setSuccess(
        res.idempotent_hit
          ? "Compaction already up to date (idempotent hit)."
          : `Compacted ${res.run.source_count} memories into summary.`,
      );
      await loadData();
    } catch (err) {
      if (err instanceof ApiClientError && err.status === 401) {
        onUnauthorized();
        return;
      }
      setError(err instanceof Error ? err.message : "Compaction failed");
    } finally {
      setCompacting(false);
    }
  };

  const handleConfirmDelete = async () => {
    if (!deleteTarget) return;
    setDeleting(true);
    setError(null);
    setSuccess(null);
    try {
      await api.deleteMemory(deleteTarget.id);
      setDeleteTarget(null);
      setSuccess("Memory permanently deleted (and any derived summaries invalidated).");
      await loadData();
    } catch (err) {
      if (err instanceof ApiClientError && err.status === 401) {
        onUnauthorized();
        return;
      }
      setError(err instanceof Error ? err.message : "Failed to delete memory");
    } finally {
      setDeleting(false);
    }
  };

  return (
    <div className="page-stack">
      <section className="stats-strip" aria-label="Namespace statistics">
        <div className="stat-card">
          <span className="stat-label">Memories</span>
          <strong className="stat-value">{stats ? stats.total_memories : "-"}</strong>
        </div>
        <div className="stat-card">
          <span className="stat-label">Summaries</span>
          <strong className="stat-value">{stats ? stats.summary_memories : "-"}</strong>
        </div>
        <div className="stat-card">
          <span className="stat-label">Active Pointers</span>
          <strong className="stat-value">{stats ? stats.active_pointers : "-"}</strong>
        </div>
        <div className="stat-card">
          <span className="stat-label">Active Keys</span>
          <strong className="stat-value">{stats ? stats.active_api_keys : "-"}</strong>
        </div>
        <div className="stat-card">
          <span className="stat-label">Compactions</span>
          <strong className="stat-value">{stats ? stats.completed_compaction_runs : "-"}</strong>
        </div>
      </section>

      {error ? <StatusBanner kind="error" message={error} onDismiss={() => setError(null)} /> : null}
      {success ? (
        <StatusBanner kind="success" message={success} onDismiss={() => setSuccess(null)} />
      ) : null}

      <section className="panel">
        <div className="panel-header">
          <h2>Store Memory</h2>
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => void handleRunCompaction()}
            disabled={compacting}
          >
            {compacting ? "Compacting..." : "Compact Eligible Memories"}
          </button>
        </div>
        <form className="form-grid" onSubmit={(e) => void handleCreate(e)}>
          <label className="field">
            <span>Title</span>
            <input
              type="text"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              maxLength={255}
              required
              placeholder="e.g. Database engine decision"
            />
          </label>
          <label className="field">
            <span>Category</span>
            <input
              type="text"
              value={category}
              onChange={(e) => setCategory(e.target.value)}
              maxLength={100}
              placeholder="e.g. decision"
            />
          </label>
          <label className="field field-wide">
            <span>Content (max 2000 chars)</span>
            <textarea
              rows={3}
              value={content}
              onChange={(e) => setContent(e.target.value)}
              maxLength={2000}
              required
              placeholder="Plain text memory content..."
            />
          </label>
          <label className="field">
            <span>Tags (comma-separated)</span>
            <input
              type="text"
              value={tagsText}
              onChange={(e) => setTagsText(e.target.value)}
              placeholder="postgres, architecture"
            />
          </label>
          <label className="field">
            <span>Importance (0.0 - 1.0)</span>
            <input
              type="number"
              min="0"
              max="1"
              step="0.05"
              value={importance}
              onChange={(e) => setImportance(e.target.value)}
            />
          </label>
          <label className="field">
            <span>Source</span>
            <input
              type="text"
              value={source}
              onChange={(e) => setSource(e.target.value)}
              maxLength={500}
              placeholder="meeting-notes"
            />
          </label>
          <div className="form-actions">
            <button type="submit" className="btn btn-primary" disabled={creating}>
              {creating ? "Saving..." : "Create Memory"}
            </button>
          </div>
        </form>
      </section>

      <section className="panel">
        <div className="panel-header">
          <h2>Memories ({total})</h2>
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => void loadData()}
            disabled={loading}
          >
            {loading ? "Loading..." : "Refresh"}
          </button>
        </div>

        {loading ? (
          <p className="muted">Loading memories...</p>
        ) : memories.length === 0 ? (
          <p className="muted">No memories in this namespace yet.</p>
        ) : (
          <div className="card-list">
            {memories.map((mem) => (
              <article key={mem.id} className="item-card">
                <div className="item-header">
                  <div>
                    <h3>
                      {mem.title} {mem.is_summary ? <span className="badge">Summary</span> : null}
                    </h3>
                    <div className="meta-row">
                      {mem.category ? <span className="chip">{mem.category}</span> : null}
                      <span className="muted">importance: {mem.importance.toFixed(2)}</span>
                      <span className="muted">
                        created: {new Date(mem.created_at).toLocaleString()}
                      </span>
                    </div>
                  </div>
                  <button
                    type="button"
                    className="btn btn-danger btn-sm"
                    onClick={() => setDeleteTarget(mem)}
                  >
                    Delete
                  </button>
                </div>
                <p className="item-body">{mem.content}</p>
                {mem.tags.length > 0 ? (
                  <div className="tag-row">
                    {mem.tags.map((tag) => (
                      <span key={tag} className="tag">
                        {tag}
                      </span>
                    ))}
                  </div>
                ) : null}
              </article>
            ))}
          </div>
        )}
      </section>

      <ConfirmDialog
        open={deleteTarget !== null}
        title="Delete memory permanently?"
        message={
          deleteTarget
            ? `This will hard-delete "${deleteTarget.title}" and cascade-delete any compaction summaries derived from it.`
            : ""
        }
        confirmLabel="Hard Delete"
        busy={deleting}
        onCancel={() => setDeleteTarget(null)}
        onConfirm={() => void handleConfirmDelete()}
      />
    </div>
  );
};
