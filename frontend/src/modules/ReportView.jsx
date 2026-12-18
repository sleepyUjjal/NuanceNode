import { useCallback, useState } from "react";

import { API, downloadAuthenticatedFile } from "./api.js";
import ConfidenceMeter from "./ConfidenceMeter.jsx";
import ContextTree from "./ContextTree.jsx";
import { renderNodeValue, verdictColor } from "./uiUtils.jsx";

export default function ReportView({ report, token }) {
  const { id, claim, report: data, pdf_download_link } = report;
  const [downloadError, setDownloadError] = useState("");
  const [downloading, setDownloading] = useState(false);
  const [shareState, setShareState] = useState("idle"); // idle | copied | error
  const vColor = verdictColor(data?.verdict);
  const diagnostics = Array.isArray(data?.meta?.diagnostics) ? data.meta.diagnostics.filter(Boolean) : [];
  const rationale = (data?.verdict_rationale || "").trim();
  const considerations = Array.isArray(data?.verdict_considerations)
    ? data.verdict_considerations.filter(Boolean)
    : [];

  const handleDownload = useCallback(async () => {
    setDownloadError("");
    setDownloading(true);

    try {
      const safeClaim = (claim || "report")
        .replace(/[^a-z0-9]+/gi, "_")
        .replace(/^_+|_+$/g, "")
        .slice(0, 40) || "report";
      await downloadAuthenticatedFile(pdf_download_link, token, `NuanceNode_Report_${safeClaim}.pdf`);
    } catch (err) {
      setDownloadError(err.message);
    } finally {
      setDownloading(false);
    }
  }, [claim, pdf_download_link, token]);

  const nodes = [
    { label: "Facts Node", icon: "◎", key: "facts" },
    { label: "Sources Node", icon: "◉", key: "sources" },
    { label: "Logic & Fallacies", icon: "◈", key: "logic_analysis" },
    { label: "Anatomy of Belief", icon: "◇", key: "anatomy_of_belief" },
  ];

  return (
    <div style={{ maxWidth: 900, margin: "0 auto", padding: "32px 24px" }}>
      <div
        className="fade-up"
        style={{
          background: `${vColor}0f`,
          border: `1px solid ${vColor}33`,
          borderRadius: 12,
          padding: "24px 28px",
          marginBottom: 28,
          position: "relative",
          overflow: "hidden",
        }}
      >
        <div style={{ position: "absolute", right: -20, top: -20, width: 120, height: 120, borderRadius: "50%", background: `${vColor}08` }} />
        <div
          style={{
            fontFamily: "var(--mono)",
            fontSize: 11,
            color: "var(--text-faint)",
            letterSpacing: "0.15em",
            textTransform: "uppercase",
            marginBottom: 10,
          }}
        >
          Analysis #{id} — Verdict
        </div>
        <div style={{ fontFamily: "var(--serif)", fontSize: 30, fontWeight: 900, color: vColor, marginBottom: 12, lineHeight: 1.2 }}>
          {data?.verdict || "Unknown"}
        </div>
        <div style={{ fontFamily: "var(--body)", fontSize: 14, color: "var(--text-dim)", fontStyle: "italic", marginBottom: 16, lineHeight: 1.7 }}>
          "{claim}"
        </div>
        {rationale && (
          <div style={{ marginBottom: 16 }}>
            <div
              style={{
                fontFamily: "var(--mono)",
                fontSize: 11,
                color: "var(--text-faint)",
                letterSpacing: "0.12em",
                textTransform: "uppercase",
                marginBottom: 6,
              }}
            >
              Verdict rationale
            </div>
            <div style={{ fontFamily: "var(--body)", fontSize: 14, color: "var(--text)", lineHeight: 1.7 }}>
              {rationale}
            </div>
            {considerations.length > 0 && (
              <div style={{ marginTop: 10, display: "grid", gap: 6 }}>
                {considerations.map((item, index) => (
                  <div
                    key={`consideration-${index}`}
                    style={{ display: "flex", gap: 10, fontFamily: "var(--body)", fontSize: 13, color: "var(--text-dim)", lineHeight: 1.6 }}
                  >
                    <span style={{ color: "var(--gold)", flexShrink: 0 }}>▹</span>
                    <span>{item}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
        <ConfidenceMeter score={data?.confidence_score || 0} />
        <div style={{ marginTop: 16, display: "flex", flexWrap: "wrap", gap: 10 }}>
          <button
            type="button"
            onClick={handleDownload}
            disabled={downloading}
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: 8,
              fontFamily: "var(--mono)",
              fontSize: 12,
              color: "var(--gold)",
              textDecoration: "none",
              padding: "8px 16px",
              border: "1px solid var(--gold-dim)",
              borderRadius: 6,
              background: "rgba(122, 97, 48, 0.27)",
              transition: "all 0.2s",
              cursor: downloading ? "wait" : "pointer",
            }}
            onMouseEnter={(event) => {
              event.currentTarget.style.background = "rgba(201, 168, 76, 0.13)";
            }}
            onMouseLeave={(event) => {
              event.currentTarget.style.background = "rgba(122, 97, 48, 0.27)";
            }}
          >
            {downloading ? "Preparing PDF…" : "↓ Download PDF Report"}
          </button>
          <button
            type="button"
            onClick={() => {
              try {
                const shareUrl = `${API}/share/${id}`;
                navigator.clipboard.writeText(shareUrl).then(() => {
                  setShareState("copied");
                  setTimeout(() => setShareState("idle"), 2500);
                }).catch(() => {
                  setShareState("error");
                  setTimeout(() => setShareState("idle"), 2500);
                });
              } catch {
                setShareState("error");
                setTimeout(() => setShareState("idle"), 2500);
              }
            }}
            style={{
              display: "inline-flex",
              alignItems: "center",
              gap: 8,
              fontFamily: "var(--mono)",
              fontSize: 12,
              color: shareState === "copied" ? "#2db36d" : "var(--text-dim)",
              padding: "8px 16px",
              border: `1px solid ${shareState === "copied" ? "rgba(45,179,109,0.4)" : "var(--border)"}`,
              borderRadius: 6,
              background: shareState === "copied" ? "rgba(45,179,109,0.1)" : "var(--surface)",
              transition: "all 0.25s",
              cursor: "pointer",
            }}
            onMouseEnter={(event) => {
              if (shareState === "idle") event.currentTarget.style.borderColor = "var(--text-faint)";
            }}
            onMouseLeave={(event) => {
              if (shareState === "idle") event.currentTarget.style.borderColor = "var(--border)";
            }}
          >
            {shareState === "copied" ? "✓ Link Copied!" : shareState === "error" ? "✕ Copy Failed" : "⎘ Share Link"}
          </button>
        </div>
        {downloadError && (
          <div
            style={{
              marginTop: 12,
              fontFamily: "var(--mono)",
              fontSize: 12,
              color: "var(--red)",
              padding: "8px 14px",
              background: "var(--red-dim)",
              borderRadius: 6,
              borderLeft: "3px solid var(--red)",
            }}
          >
            ✕ {downloadError}
          </div>
        )}
        {diagnostics.length > 0 && (
          <div
            style={{
              marginTop: 12,
              display: "grid",
              gap: 8,
              padding: "12px 14px",
              background: "rgba(230, 126, 34, 0.12)",
              border: "1px solid rgba(230, 126, 34, 0.32)",
              borderRadius: 8,
            }}
          >
            <div
              style={{
                fontFamily: "var(--mono)",
                fontSize: 11,
                letterSpacing: "0.08em",
                textTransform: "uppercase",
                color: "var(--amber)",
              }}
            >
              Diagnostics
            </div>
            {diagnostics.map((item, index) => (
              <div key={`${id}-diag-${index}`} style={{ fontSize: 13, color: "var(--text-dim)", lineHeight: 1.6 }}>
                {item}
              </div>
            ))}
          </div>
        )}
      </div>

      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 16, marginBottom: 28 }}>
        {nodes.map(({ label, icon, key }, index) => (
          <div
            key={key}
            className={`fade-up-${index + 1}`}
            style={{
              background: "var(--surface)",
              border: "1px solid var(--border)",
              borderRadius: 10,
              padding: 20,
            }}
          >
            <div
              style={{
                fontFamily: "var(--mono)",
                fontSize: 11,
                color: "var(--gold)",
                letterSpacing: "0.15em",
                textTransform: "uppercase",
                marginBottom: 12,
              }}
            >
              {icon} {label}
            </div>
            <div style={{ fontSize: 13.5, color: "var(--text-dim)", lineHeight: 1.7 }}>
              {renderNodeValue(data?.[key], key) || "No data available."}
            </div>
          </div>
        ))}
      </div>

      <ContextTree tree={data?.context_tree} />
    </div>
  );
}
