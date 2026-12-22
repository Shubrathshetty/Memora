import React, { useCallback, useEffect, useState } from "react";
import { api, ApiClientError } from "../api/client";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { StatusBanner } from "../components/StatusBanner";
import type { PointerInfo } from "../types/api";

interface PointersPageProps {
  onUnauthorized: () => void;
}

export const PointersPage: React.FC<PointersPageProps> = ({ onUnauthorized }) => {
  const [pointers, setPointers] = useState<PointerInfo[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const [content, setContent] = useState("");
  const [contentType, setContentType] = useState("text/plain");
  const [ttlSeconds, setTtlSeconds] = useState("3600");
  const [creating, setCreating] = useState(false);

  const [viewedId, setViewedId] = useState<string | null>(null);
  const [viewedContent, setViewedContent] = useState<string | null>(null);

  const [deleteTarget, setDeleteTarget] = useState<PointerInfo | null>(null);
  const [deleting, setDeleting] = useState(false);

  const loadPointers = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await api.listPointers();
      setPointers(data);
    } catch (err) {
      if (err instanceof ApiClientError && err.status === 401) {
        onUnauthorized();
        return;
      }
      setError(err instanceof Error ? err.message : "Failed to load pointers");
    } finally {
      setLoading(false);
    }
  }, [onUnauthorized]);

  useEffect(() => {
    void loadPointers();
  }, [loadPointers]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setCreating(true);
    setError(null);
    setSuccess(null);
    try {
      const created = await api.createPointer({
        content,
        content_type: contentType.trim() || "text/plain",
        ttl_seconds: Number(ttlSeconds),
      });
      setContent("");
      setSuccess(`Pointer ${created.id} created.`);
      await loadPointers();
    } catch (err) {
      if (err instanceof ApiClientError && err.status === 401) {
        onUnauthorized();
        return;
      }
      setError(err instanceof Error ? err.message : "Failed to create pointer");
    } finally {
      setCreating(false);
    }
  };

  const handleView = async (id: string) => {
    setError(null);
    try {
      const text = await api.getPointerContent(id);
      setViewedId(id);
      setViewedContent(text);
    } catch (err) {
      if (err instanceof ApiClientError && err.status === 401) {
        onUnauthorized();
        return;
      }
      setError(err instanceof Error ? err.message : "Failed to fetch pointer content");
      await loadPointers();
    }
  };

  const handleConfirmDelete = async () => {
    if (!deleteTarget) return;
    setDeleting(true);
    setError(null);
    setSuccess(null);
    try {
      await api.deletePointer(deleteTarget.id);
      if (viewedId === deleteTarget.id) {
        setViewedId(null);
        setViewedContent(null);
      }
      setDeleteTarget(null);
      setSuccess("Pointer permanently deleted.");
      await loadPointers();
    } catch (err) {
      if (err instanceof ApiClientError && err.status === 401) {
        onUnauthorized();
        return;
      }
      setError(err instanceof Error ? err.message : "Failed to delete pointer");
    } finally {
      setDeleting(false);
    }
  };

  return (
    <div className="page-stack">
      {error ? <StatusBanner kind="error" message={error} onDismiss={() => setError(null)} /> : null}
      {success ? (
        <StatusBanner kind="success" message={success} onDismiss={() => setSuccess(null)} />
      ) : null}

      <section className="panel">
        <h2>Create Short-Lived Pointer</h2>
        <form className="form-grid" onSubmit={(e) => void handleCreate(e)}>
          <label className="field field-wide">
            <span>Payload Content</span>
            <textarea
              rows={3}
              value={content}
              onChange={(e) => setContent(e.target.value)}
              required
              placeholder="Large artifact or temporary payload..."
            />
          </label>
          <label className="field">
            <span>Content-Type</span>
            <input
              type="text"
              value={contentType}
              onChange={(e) => setContentType(e.target.value)}
              required
            />
          </label>
          <label className="field">
            <span>TTL (seconds)</span>
            <input
              type="number"
              min="1"
              max="2592000"
              value={ttlSeconds}
              onChange={(e) => setTtlSeconds(e.target.value)}
              required
            />
          </label>
          <div className="form-actions">
            <button type="submit" className="btn btn-primary" disabled={creating}>
              {creating ? "Creating..." : "Create Pointer"}
            </button>
          </div>
        </form>
      </section>

      {viewedId !== null && viewedContent !== null ? (
        <section className="panel">
          <div className="panel-header">
            <h2>Payload Preview: {viewedId}</h2>
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => {
                setViewedId(null);
                setViewedContent(null);
              }}
            >
              Close
            </button>
          </div>
          <pre className="code-preview">{viewedContent}</pre>
        </section>
      ) : null}

      <section className="panel">
        <div className="panel-header">
          <h2>Active Pointers ({pointers.length})</h2>
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => void loadPointers()}
            disabled={loading}
          >
            {loading ? "Loading..." : "Refresh"}
          </button>
        </div>

        {loading ? (
          <p className="muted">Loading pointers...</p>
        ) : pointers.length === 0 ? (
          <p className="muted">No active pointers in this namespace.</p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>ID</th>
                  <th>Content-Type</th>
                  <th>Size</th>
                  <th>Expires</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {pointers.map((ptr) => (
                  <tr key={ptr.id}>
                    <td>
                      <code>{ptr.id}</code>
                    </td>
                    <td>{ptr.content_type}</td>
                    <td>{ptr.content_size} B</td>
                    <td>{new Date(ptr.expires_at).toLocaleString()}</td>
                    <td className="action-cell">
                      <button
                        type="button"
                        className="btn btn-secondary btn-sm"
                        onClick={() => void handleView(ptr.id)}
                      >
                        View
                      </button>
                      <button
                        type="button"
                        className="btn btn-danger btn-sm"
                        onClick={() => setDeleteTarget(ptr)}
                      >
                        Delete
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <ConfirmDialog
        open={deleteTarget !== null}
        title="Delete pointer permanently?"
        message={
          deleteTarget
            ? `This will hard-delete pointer "${deleteTarget.id}" (${deleteTarget.content_size} bytes).`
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
