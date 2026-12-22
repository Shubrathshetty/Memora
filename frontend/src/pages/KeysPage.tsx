import React, { useCallback, useEffect, useState } from "react";
import { api, ApiClientError } from "../api/client";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { StatusBanner } from "../components/StatusBanner";
import type { ApiKeyInfo } from "../types/api";

interface KeysPageProps {
  currentKeyId: string | null;
  onUnauthorized: () => void;
}

export const KeysPage: React.FC<KeysPageProps> = ({ currentKeyId, onUnauthorized }) => {
  const [keys, setKeys] = useState<ApiKeyInfo[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const [revokeTarget, setRevokeTarget] = useState<ApiKeyInfo | null>(null);
  const [revoking, setRevoking] = useState(false);

  const loadKeys = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await api.listKeys();
      setKeys(data);
    } catch (err) {
      if (err instanceof ApiClientError && err.status === 401) {
        onUnauthorized();
        return;
      }
      setError(err instanceof Error ? err.message : "Failed to load API keys");
    } finally {
      setLoading(false);
    }
  }, [onUnauthorized]);

  useEffect(() => {
    void loadKeys();
  }, [loadKeys]);

  const handleConfirmRevoke = async () => {
    if (!revokeTarget) return;
    setRevoking(true);
    setError(null);
    setSuccess(null);
    try {
      await api.revokeKey(revokeTarget.id);
      const revokedSelf = revokeTarget.id === currentKeyId;
      setRevokeTarget(null);
      if (revokedSelf) {
        onUnauthorized();
        return;
      }
      setSuccess("API key revoked.");
      await loadKeys();
    } catch (err) {
      if (err instanceof ApiClientError && err.status === 401) {
        onUnauthorized();
        return;
      }
      setError(err instanceof Error ? err.message : "Failed to revoke API key");
    } finally {
      setRevoking(false);
    }
  };

  return (
    <div className="page-stack">
      {error ? <StatusBanner kind="error" message={error} onDismiss={() => setError(null)} /> : null}
      {success ? (
        <StatusBanner kind="success" message={success} onDismiss={() => setSuccess(null)} />
      ) : null}

      <section className="panel">
        <div className="panel-header">
          <h2>Namespace API Keys ({keys.length})</h2>
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => void loadKeys()}
            disabled={loading}
          >
            {loading ? "Loading..." : "Refresh"}
          </button>
        </div>

        {loading ? (
          <p className="muted">Loading keys...</p>
        ) : keys.length === 0 ? (
          <p className="muted">No API keys found in this namespace.</p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Prefix</th>
                  <th>Status</th>
                  <th>Created</th>
                  <th>Last Used</th>
                  <th>Expires</th>
                  <th>Action</th>
                </tr>
              </thead>
              <tbody>
                {keys.map((k) => (
                  <tr key={k.id}>
                    <td>
                      <code>{k.key_prefix}...</code>
                      {k.id === currentKeyId ? <span className="badge">Current</span> : null}
                    </td>
                    <td>{k.is_revoked ? "Revoked" : "Active"}</td>
                    <td>{new Date(k.created_at).toLocaleString()}</td>
                    <td>{k.last_used_at ? new Date(k.last_used_at).toLocaleString() : "Never"}</td>
                    <td>{k.expires_at ? new Date(k.expires_at).toLocaleString() : "Never"}</td>
                    <td>
                      <button
                        type="button"
                        className="btn btn-danger btn-sm"
                        disabled={k.is_revoked}
                        onClick={() => setRevokeTarget(k)}
                      >
                        {k.is_revoked ? "Revoked" : "Revoke"}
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
        open={revokeTarget !== null}
        title="Revoke API key?"
        message={
          revokeTarget
            ? `Revoking key "${revokeTarget.key_prefix}..." immediately blocks all requests using it.${
                revokeTarget.id === currentKeyId
                  ? " This is your current session key and will sign you out."
                  : ""
              }`
            : ""
        }
        confirmLabel="Revoke Key"
        busy={revoking}
        onCancel={() => setRevokeTarget(null)}
        onConfirm={() => void handleConfirmRevoke()}
      />
    </div>
  );
};
