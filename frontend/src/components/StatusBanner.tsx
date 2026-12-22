import React from "react";

interface StatusBannerProps {
  kind: "error" | "success" | "info";
  message: string;
  onDismiss?: () => void;
}

export const StatusBanner: React.FC<StatusBannerProps> = ({ kind, message, onDismiss }) => {
  return (
    <div className={`banner banner-${kind}`} role={kind === "error" ? "alert" : "status"}>
      <span>{message}</span>
      {onDismiss ? (
        <button type="button" className="banner-close" onClick={onDismiss} aria-label="Dismiss">
          x
        </button>
      ) : null}
    </div>
  );
};
