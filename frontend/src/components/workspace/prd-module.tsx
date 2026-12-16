"use client";

import * as React from "react";
import { AlertTriangle, Check, Copy, Download, GitCompare, ShieldCheck } from "lucide-react";
import { type ChatThreadItem } from "@/components/workspace/chat-composer";
import { MarkdownRenderer } from "@/components/workspace/markdown-renderer";
import { RightCopilotPanel } from "@/components/workspace/right-copilot-panel";
import { type ActiveValidationInfo } from "@/components/workspace/validation-panel";
import type { AgentPipelineState } from "@/hooks/use-agent-stream";
import {
  type LLMKeyStatus,
  type LLMProviderId,
  type PRDVersionItem,
  type ProjectItem,
  type ReferenceUploadResult,
  exportPrdGoogleDocs,
  getPrdLocalExportUrl,
  listPrdVersions,
  uploadPrdReference,
} from "@/lib/api-client";

type PrdTemplateId = "standard" | "lean" | "prfaq" | "ai_ml";

const PRD_TEMPLATE_OPTIONS: Array<{
  id: PrdTemplateId;
  label: string;
  shortLabel: string;
  desc: string;
}> = [
  {
    id: "standard",
    label: "Standard Feature PRD",
    shortLabel: "Standard PRD",
    desc: "7-section engineering-ready spec: Problem, KPIs, Flows, User Stories, NFRs & Risks.",
  },
  {
    id: "lean",
    label: "Lean 1-Pager Brief",
    shortLabel: "Lean 1-Pager",
    desc: "Fast discovery brief: Problem, Hypothesis, Metrics, In/Out Scope & Next Steps.",
  },
  {
    id: "prfaq",
    label: "Amazon PR/FAQ",
    shortLabel: "Amazon PR/FAQ",
    desc: "Working Backwards future Press Release + Customer & Internal Stakeholder FAQs.",
  },
  {
    id: "ai_ml",
    label: "AI / ML Product PRD",
    shortLabel: "AI / ML PRD",
    desc: "Agent/model architecture, evals, hallucination guardrails, fallbacks & PII security.",
  },
];

interface PrdStreamCompletePayload {
  version: PRDVersionItem;
  validation_passed: boolean;
  best_effort_warning: boolean;
  validation_errors: string[];
  retries_used: number;
}

function computeLineDiff(
  oldText: string,
  newText: string
): Array<{ type: "same" | "added" | "removed"; line: string }> {
  const oldLines = oldText.split("\n");
  const newLines = newText.split("\n");
  const oldSet = new Set(oldLines.map((l) => l.trim()).filter(Boolean));
  const newSet = new Set(newLines.map((l) => l.trim()).filter(Boolean));

  const diff: Array<{ type: "same" | "added" | "removed"; line: string }> = [];
  for (const line of oldLines) {
    const t = line.trim();
    if (t && !newSet.has(t)) {
      diff.push({ type: "removed", line });
    }
  }
  for (const line of newLines) {
    const t = line.trim();
    if (!t) continue;
    if (!oldSet.has(t)) {
      diff.push({ type: "added", line });
    } else {
      diff.push({ type: "same", line });
    }
  }
  return diff;
}

export function PrdModule({
  project,
  selectedModel,
  llmKeys,
  pipeline,
  copilotOpen,
  onToggleCopilot,
  onOpenCopilot,
  onSelectModel,
  onRequireKey,
  runStream,
  onUsageRefresh,
  onHandoffToMockup,
  onHandoffToTasks,
  onToast,
}: {
  project: ProjectItem | null;
  selectedModel: LLMProviderId;
  llmKeys: Record<LLMProviderId, LLMKeyStatus>;
  pipeline: AgentPipelineState;
  copilotOpen: boolean;
  onToggleCopilot: () => void;
  onOpenCopilot?: () => void;
  onSelectModel: (p: LLMProviderId) => void;
  onRequireKey: (p: LLMProviderId) => void;
  runStream: <T,>(
    path: string,
    body: Record<string, unknown>,
    callbacks: {
      onComplete: (payload: T) => void;
      onChatReply?: (message: string) => void;
      onError: (msg: string) => void;
    }
  ) => Promise<void>;
  onUsageRefresh: () => Promise<void>;
  onHandoffToMockup: (prdVersion: number) => void;
  onHandoffToTasks: (prdVersion: number) => void;
  onToast: (message: string, variant?: "success" | "info" | "warn" | "error") => void;
}) {
  const isGenerating = pipeline.running;
  const [versions, setVersions] = React.useState<PRDVersionItem[]>([]);
  const [activeVersionNum, setActiveVersionNum] = React.useState<number | null>(null);
  const [loadingVersions, setLoadingVersions] = React.useState(false);

  const [prompt, setPrompt] = React.useState("");
  const [template, setTemplate] = React.useState<PrdTemplateId>("standard");
  const [thread, setThread] = React.useState<ChatThreadItem[]>([]);
  const [copied, setCopied] = React.useState(false);
  const [showDiff, setShowDiff] = React.useState(false);
  const [copilotTab, setCopilotTab] = React.useState<"chat" | "validation">("chat");
  const [attachedRef, setAttachedRef] = React.useState<ReferenceUploadResult | null>(null);
  const [uploadingFile, setUploadingFile] = React.useState(false);
  const fileInputRef = React.useRef<HTMLInputElement>(null);

  React.useEffect(() => {
    if (!project) {
      setVersions([]);
      setActiveVersionNum(null);
      setThread([]);
      return;
    }
    let mounted = true;
    setLoadingVersions(true);
    listPrdVersions(project.project_id)
      .then((list) => {
        if (!mounted) return;
        setVersions(list);
        const latest = list[0] || null;
        setActiveVersionNum(latest ? latest.version_number : null);
        setThread(
          (latest?.chat_history || []).map((h, i) => ({
            id: `hist-${i}-${h.version ?? i}`,
            prompt: h.prompt || "Generated PRD",
            model: h.model,
            version: h.version,
            referenceFilename: h.reference_filename,
            status: h.validation_passed === false ? "warning" : "done",
            resultSummary:
              h.validation_passed === false
                ? `Generated PRD v${h.version ?? ""} (Best-Effort — see Validation panel)`
                : `Generated PRD v${h.version ?? ""} via ${h.model || "BYOK"} — Validated ✓`,
          }))
        );
      })
      .catch(() => {
        if (mounted) onToast("Failed to load PRD versions", "error");
      })
      .finally(() => {
        if (mounted) setLoadingVersions(false);
      });
    return () => {
      mounted = false;
    };
  }, [project, onToast]);

  const activePrd =
    versions.find((v) => v.version_number === activeVersionNum) || versions[0] || null;
  const previousPrd = activePrd
    ? versions.find((v) => v.version_number === activePrd.version_number - 1) || null
    : null;
  const latestVersionNum = versions.length > 0 ? versions[0].version_number : null;

  const handleCopyMarkdown = async () => {
    if (!activePrd) return;
    try {
      await navigator.clipboard.writeText(activePrd.content_markdown);
      setCopied(true);
      onToast(`Copied PRD v${activePrd.version_number} Markdown to clipboard`);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      onToast("Clipboard copy failed", "error");
    }
  };

  const lastEntry =
    activePrd && activePrd.chat_history.length > 0
      ? activePrd.chat_history[activePrd.chat_history.length - 1]
      : null;
  const activeValidationErrors = React.useMemo(
    () =>
      lastEntry && lastEntry.validation_passed === false ? lastEntry.validation_errors || [] : [],
    [lastEntry]
  );

  const validationInfo: ActiveValidationInfo = activePrd
    ? {
        module: "prd",
        versionLabel: `PRD v${activePrd.version_number}`,
        status: activeValidationErrors.length > 0 ? "warning" : "passed",
        errors: activeValidationErrors,
        modelUsed: activePrd.model_used,
      }
    : { module: "prd", versionLabel: null, status: "idle", errors: [] };

  const handleFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file || !project) return;

    setUploadingFile(true);
    try {
      const result = await uploadPrdReference(project.project_id, file);
      setAttachedRef(result);
      onToast(`Attached ${result.filename} (${result.char_count.toLocaleString()} chars)`, "info");
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Failed to attach file", "error");
    } finally {
      setUploadingFile(false);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!project || isGenerating) return;
    const trimmed = prompt.trim();
    if (!trimmed) return;

    if (!llmKeys[selectedModel]?.configured) {
      onRequireKey(selectedModel);
      return;
    }

    const tempId = `run-${Date.now()}`;
    setThread((prev) => [
      ...prev,
      {
        id: tempId,
        prompt: trimmed,
        referenceFilename: attachedRef?.filename || null,
        status: "running",
      },
    ]);
    setPrompt("");

    await runStream<PrdStreamCompletePayload>(
      `/api/projects/${project.project_id}/prds/generate`,
      {
        prompt: trimmed,
        provider: selectedModel,
        template,
        parent_version: activePrd ? activePrd.version_number : null,
        reference_filename: attachedRef?.filename || null,
        reference_text: attachedRef?.extracted_text || null,
      },
      {
        onComplete: async (payload) => {
          setVersions((prev) => [payload.version, ...prev]);
          setActiveVersionNum(payload.version.version_number);
          setAttachedRef(null);
          setThread((prev) =>
            prev.map((item) =>
              item.id === tempId
                ? {
                    ...item,
                    version: payload.version.version_number,
                    model: payload.version.model_used,
                    status: payload.best_effort_warning ? "warning" : "done",
                    resultSummary: payload.best_effort_warning
                      ? `Generated PRD v${payload.version.version_number} (Best-Effort after ${payload.retries_used} retries)`
                      : `Generated PRD v${payload.version.version_number} via ${payload.version.model_used} — Validated ✓`,
                  }
                : item
            )
          );
          await onUsageRefresh();
          if (payload.best_effort_warning) {
            onToast(
              `Generated PRD v${payload.version.version_number} (best-effort — see Validation panel)`,
              "warn"
            );
          } else {
            onToast(`Generated PRD v${payload.version.version_number} via ${payload.version.model_used}`);
          }
        },
        onChatReply: (reply) => {
          setThread((prev) =>
            prev.map((item) =>
              item.id === tempId ? { ...item, status: "done", resultSummary: reply } : item
            )
          );
        },
        onError: (msg) => {
          setThread((prev) =>
            prev.map((item) =>
              item.id === tempId ? { ...item, status: "error", resultSummary: msg } : item
            )
          );
          onToast(msg, "error");
        },
      }
    );
  };

  const handleExport = async (fmt: string) => {
    if (!project || !activePrd || !fmt) return;
    if (fmt === "md" || fmt === "docx" || fmt === "pdf") {
      window.location.href = getPrdLocalExportUrl(
        project.project_id,
        activePrd.version_number,
        fmt
      );
      onToast(`Exporting PRD v${activePrd.version_number} as .${fmt}`);
      return;
    }
    if (fmt === "gdocs") {
      try {
        const res = await exportPrdGoogleDocs(project.project_id, activePrd.version_number);
        if (res.requires_oauth && res.consent_url) {
          onToast("Requesting incremental Google Docs permission...", "info");
          window.location.href = res.consent_url;
          return;
        }
        if (res.doc_url) {
          window.open(res.doc_url, "_blank", "noopener,noreferrer");
          onToast(`Exported PRD v${activePrd.version_number} to Google Docs`);
        }
      } catch (err) {
        onToast(err instanceof Error ? err.message : "Google Docs export failed", "error");
      }
    }
  };

  if (!project) {
    return (
      <div className="flex-1 flex items-center justify-center p-6 text-xs text-zinc-500">
        Create or select a project from the left sidebar to start drafting PRDs.
      </div>
    );
  }

  const handleOpenValidationResults = () => {
    setCopilotTab("validation");
    if (!copilotOpen) {
      onOpenCopilot?.();
    }
  };

  return (
    <div className="flex-1 flex min-h-0 overflow-hidden">
      {/* LEFT/CENTER: FULL-HEIGHT PRD CANVAS */}
      <div className="flex-1 flex flex-col min-w-0 min-h-0 overflow-hidden">
      {/* Sub-header Toolbar */}
      <div className="px-4 py-2.5 border-b border-zinc-200 dark:border-zinc-800 bg-white/70 dark:bg-zinc-900/60 flex flex-wrap items-center justify-between gap-2 shrink-0">
        <div className="flex items-center gap-2 flex-wrap">
          {activePrd ? (
            <>
              <select
                aria-label="Select PRD Version"
                value={activePrd.version_number}
                onChange={(e) => setActiveVersionNum(Number(e.target.value))}
                className="px-2.5 py-1.5 rounded-lg text-xs font-medium bg-white dark:bg-zinc-950 border border-zinc-200 dark:border-zinc-700"
              >
                {versions.map((v) => (
                  <option key={v.version_id} value={v.version_number}>
                    PRD v{v.version_number}
                    {v.version_number === latestVersionNum ? " (Latest)" : ""} • {v.model_used}
                  </option>
                ))}
              </select>
              <span className="hidden md:inline-flex items-center px-2 py-1 rounded-md text-[11px] bg-zinc-100 dark:bg-zinc-800 text-zinc-500 dark:text-zinc-400">
                Auto-versioned
              </span>
            </>
          ) : (
            <span className="text-xs text-zinc-500">
              {loadingVersions ? "Loading PRD versions..." : "No PRD versions yet"}
            </span>
          )}
        </div>

        <div className="flex items-center gap-2 flex-wrap">
          {activePrd && (
            <>
              {previousPrd && (
                <button
                  type="button"
                  onClick={() => setShowDiff((d) => !d)}
                  className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-medium border transition-colors ${
                    showDiff
                      ? "bg-indigo-600 text-white border-indigo-600"
                      : "bg-white dark:bg-zinc-950 border-zinc-200 dark:border-zinc-700 hover:bg-zinc-50 dark:hover:bg-zinc-800"
                  }`}
                >
                  <GitCompare className="w-3.5 h-3.5" />
                  <span>{showDiff ? "Exit Diff" : `Compare v${previousPrd.version_number}`}</span>
                </button>
              )}

              <button
                type="button"
                onClick={() => onHandoffToMockup(activePrd.version_number)}
                className="px-3 py-1.5 rounded-lg text-xs font-medium bg-indigo-50 dark:bg-indigo-500/15 text-indigo-700 dark:text-indigo-300 border border-indigo-200 dark:border-indigo-500/30 hover:bg-indigo-100 dark:hover:bg-indigo-500/25 transition-colors"
              >
                Create Mockup →
              </button>

              <button
                type="button"
                onClick={() => onHandoffToTasks(activePrd.version_number)}
                className="px-3 py-1.5 rounded-lg text-xs font-medium bg-zinc-900 dark:bg-white text-white dark:text-zinc-900 hover:opacity-90 transition-opacity"
              >
                Create Task →
              </button>
            </>
          )}
        </div>
      </div>

      {/* Main PRD Canvas */}
      <div className="flex-1 overflow-y-auto p-4 sm:p-6">
        {activePrd ? (
          <div className="max-w-3xl mx-auto bg-white dark:bg-zinc-900 border border-zinc-200 dark:border-zinc-800 rounded-2xl p-6 sm:p-8 shadow-sm">
            <div className="flex flex-wrap items-start justify-between gap-4 pb-5 mb-6 border-b border-zinc-200 dark:border-zinc-800">
              <div>
                <div className="text-[11px] font-semibold uppercase tracking-wider text-indigo-600 dark:text-indigo-400">
                  Product Requirements Document • v{activePrd.version_number}
                </div>
                <h2 className="text-xl font-bold mt-1">{project.name}</h2>
                <p className="text-xs text-zinc-500 mt-1">
                  Generated {new Date(activePrd.created_at).toLocaleString()} via{" "}
                  {activePrd.model_used}
                </p>
              </div>
              <div className="flex items-center gap-2 flex-wrap">
                <button
                  type="button"
                  onClick={handleOpenValidationResults}
                  title="View validation results"
                  className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-medium border transition-all cursor-pointer ${
                    activeValidationErrors.length > 0
                      ? "bg-amber-50 dark:bg-amber-500/15 text-amber-700 dark:text-amber-400 border-amber-200 dark:border-amber-500/20 hover:bg-amber-100 dark:hover:bg-amber-500/25"
                      : "bg-emerald-50 dark:bg-emerald-500/15 text-emerald-700 dark:text-emerald-400 border-emerald-200 dark:border-emerald-500/20 hover:bg-emerald-100 dark:hover:bg-emerald-500/25"
                  }`}
                >
                  {activeValidationErrors.length > 0 ? (
                    <AlertTriangle className="w-3.5 h-3.5" />
                  ) : (
                    <ShieldCheck className="w-3.5 h-3.5" />
                  )}
                  <span>{activeValidationErrors.length > 0 ? "Best-Effort" : "Validated"}</span>
                </button>

                <button
                  type="button"
                  onClick={handleCopyMarkdown}
                  title="Copy PRD Markdown"
                  className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-medium bg-zinc-50 dark:bg-zinc-950 text-zinc-700 dark:text-zinc-200 border border-zinc-200 dark:border-zinc-700 hover:bg-zinc-100 dark:hover:bg-zinc-800 transition-colors"
                >
                  {copied ? (
                    <Check className="w-3.5 h-3.5 text-emerald-500" />
                  ) : (
                    <Copy className="w-3.5 h-3.5" />
                  )}
                  <span>{copied ? "Copied" : "Copy"}</span>
                </button>

                <div className="relative inline-flex items-center">
                  <Download className="w-3.5 h-3.5 text-zinc-500 pointer-events-none absolute left-2.5" />
                  <select
                    aria-label="Download or Export PRD"
                    value=""
                    onChange={(e) => handleExport(e.target.value)}
                    className="pl-7 pr-2.5 py-1.5 rounded-lg text-xs font-medium bg-zinc-50 dark:bg-zinc-950 text-zinc-700 dark:text-zinc-200 border border-zinc-200 dark:border-zinc-700 hover:bg-zinc-100 dark:hover:bg-zinc-800 cursor-pointer transition-colors"
                  >
                    <option value="">Download ▾</option>
                    <option value="md">Markdown (.md)</option>
                    <option value="docx">Word (.docx)</option>
                    <option value="pdf">PDF (.pdf)</option>
                    <option value="gdocs">Google Docs</option>
                  </select>
                </div>
              </div>
            </div>

            {showDiff && previousPrd ? (
              <div className="space-y-1.5 font-mono text-xs">
                <div className="mb-3 text-[11px] font-sans text-zinc-500">
                  Showing changes from <strong>v{previousPrd.version_number}</strong> →{" "}
                  <strong>v{activePrd.version_number}</strong> (green = added/updated, red =
                  removed)
                </div>
                {computeLineDiff(previousPrd.content_markdown, activePrd.content_markdown).map(
                  (row, idx) => (
                    <div
                      key={idx}
                      className={`px-2.5 py-1 rounded ${
                        row.type === "added"
                          ? "bg-emerald-50 dark:bg-emerald-500/15 text-emerald-800 dark:text-emerald-200 border-l-2 border-emerald-500"
                          : row.type === "removed"
                            ? "bg-red-50 dark:bg-red-500/15 text-red-700 dark:text-red-300 border-l-2 border-red-500 line-through opacity-80"
                            : "text-zinc-600 dark:text-zinc-400"
                      }`}
                    >
                      <span className="mr-2 select-none font-bold">
                        {row.type === "added" ? "+" : row.type === "removed" ? "−" : " "}
                      </span>
                      {row.line}
                    </div>
                  )
                )}
              </div>
            ) : (
              <MarkdownRenderer content={activePrd.content_markdown} />
            )}
          </div>
        ) : (
          <div className="max-w-2xl mx-auto py-10">
            <div className="text-center mb-6">
              <div className="w-12 h-12 rounded-2xl bg-indigo-50 dark:bg-indigo-500/15 text-indigo-600 dark:text-indigo-400 flex items-center justify-center mx-auto mb-3 font-bold">
                PRD
              </div>
              <h3 className="text-base font-semibold">Choose a PRD format &amp; start drafting</h3>
              <p className="text-xs text-zinc-500 mt-1">
                Pick a template below, then describe your product idea in the Specflow Copilot panel on the right.
              </p>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              {PRD_TEMPLATE_OPTIONS.map((opt) => {
                const selected = template === opt.id;
                return (
                  <button
                    key={opt.id}
                    type="button"
                    onClick={() => setTemplate(opt.id)}
                    className={`text-left p-4 rounded-xl border transition-all ${
                      selected
                        ? "border-indigo-500 bg-indigo-50/70 dark:bg-indigo-500/10 ring-1 ring-indigo-500"
                        : "border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 hover:border-zinc-300 dark:hover:border-zinc-700"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-semibold text-zinc-900 dark:text-zinc-100">
                        {opt.label}
                      </span>
                      {selected && (
                        <span className="px-1.5 py-0.5 rounded text-[10px] font-semibold bg-indigo-600 text-white">
                          Selected
                        </span>
                      )}
                    </div>
                    <p className="mt-1.5 text-[11px] text-zinc-500 dark:text-zinc-400 leading-relaxed">
                      {opt.desc}
                    </p>
                  </button>
                );
              })}
            </div>
          </div>
        )}
      </div>

      <input
        ref={fileInputRef}
        type="file"
        accept=".pdf,.docx,.txt,.md"
        className="hidden"
        onChange={handleFileChange}
      />
      </div>

      {/* RIGHT: SIDE-BY-SIDE CHAT & VALIDATION PANEL */}
      <RightCopilotPanel
        open={copilotOpen}
        onToggleOpen={onToggleCopilot}
        activeTab={copilotTab}
        onTabChange={setCopilotTab}
        pipeline={pipeline}
        validation={validationInfo}
        thread={thread}
        prompt={prompt}
        onPromptChange={setPrompt}
        onSubmit={handleSubmit}
        placeholder={
          activePrd
            ? "Ask to revise PRD (e.g., Add GDPR compliance, offline edge cases, or KPI targets)..."
            : "Describe your product idea, target users, and goals to draft PRD v1..."
        }
        submitLabel={activePrd ? "Revise" : "Generate"}
        isGenerating={isGenerating}
        selectedModel={selectedModel}
        llmKeys={llmKeys}
        onSelectModel={onSelectModel}
        onRequireKey={onRequireKey}
        onAttachClick={() => fileInputRef.current?.click()}
        attachedFilename={attachedRef?.filename || null}
        onRemoveAttachment={() => setAttachedRef(null)}
        attaching={uploadingFile}
      />
    </div>
  );
}
