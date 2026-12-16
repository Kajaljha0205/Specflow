"use client";

import * as React from "react";
import { Check, Copy, Maximize2, ShieldCheck, X } from "lucide-react";
import { type ChatThreadItem } from "@/components/workspace/chat-composer";
import { RightCopilotPanel } from "@/components/workspace/right-copilot-panel";
import { type ActiveValidationInfo } from "@/components/workspace/validation-panel";
import type { AgentPipelineState } from "@/hooks/use-agent-stream";
import {
  type LLMKeyStatus,
  type LLMProviderId,
  type MockupVersionItem,
  type PRDVersionItem,
  type ProjectItem,
  downloadMockupPngBundle,
  getMockupHtmlExportUrl,
  listMockupVersions,
  listPrdVersions,
  uploadPrdForMockup,
} from "@/lib/api-client";

interface MockupCompletePayload {
  version: MockupVersionItem;
  validation_passed: boolean;
  best_effort_warning: boolean;
  validation_errors: string[];
  retries_used: number;
}

export function MockupModule({
  project,
  initialPrdVersion,
  selectedModel,
  llmKeys,
  pipeline,
  copilotOpen,
  onToggleCopilot,
  onSelectModel,
  onRequireKey,
  runStream,
  onUsageRefresh,
  onGoToPrd,
  onHandoffToTasks,
  onToast,
}: {
  project: ProjectItem | null;
  initialPrdVersion: number | null;
  selectedModel: LLMProviderId;
  llmKeys: Record<LLMProviderId, LLMKeyStatus>;
  pipeline: AgentPipelineState;
  copilotOpen: boolean;
  onToggleCopilot: () => void;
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
  onGoToPrd: () => void;
  onHandoffToTasks: (prdVersion: number | null, mockupVersion: number) => void;
  onToast: (message: string, variant?: "success" | "info" | "warn" | "error") => void;
}) {
  const isGenerating = pipeline.running;
  const [prds, setPrds] = React.useState<PRDVersionItem[]>([]);
  const [sourcePrdVersion, setSourcePrdVersion] = React.useState<number | null>(initialPrdVersion);
  const [uploadedPrd, setUploadedPrd] = React.useState<{
    filename: string;
    extracted_text: string;
  } | null>(null);

  const [mockups, setMockups] = React.useState<MockupVersionItem[]>([]);
  const [activeMockupNum, setActiveMockupNum] = React.useState<number | null>(null);
  const [viewport, setViewport] = React.useState<"desktop" | "mobile">("desktop");
  const [prompt, setPrompt] = React.useState("");
  const [thread, setThread] = React.useState<ChatThreadItem[]>([]);
  const [exportingPng, setExportingPng] = React.useState(false);
  const [fullscreen, setFullscreen] = React.useState(false);
  const [copiedHtml, setCopiedHtml] = React.useState(false);
  const fileInputRef = React.useRef<HTMLInputElement>(null);

  React.useEffect(() => {
    if (!fullscreen) return;
    const onEsc = (e: KeyboardEvent) => {
      if (e.key === "Escape") setFullscreen(false);
    };
    window.addEventListener("keydown", onEsc);
    return () => window.removeEventListener("keydown", onEsc);
  }, [fullscreen]);

  React.useEffect(() => {
    if (initialPrdVersion !== null) setSourcePrdVersion(initialPrdVersion);
  }, [initialPrdVersion]);

  React.useEffect(() => {
    if (!project) {
      setPrds([]);
      setMockups([]);
      setActiveMockupNum(null);
      setThread([]);
      return;
    }
    let mounted = true;
    Promise.all([listPrdVersions(project.project_id), listMockupVersions(project.project_id)])
      .then(([prdList, mockupList]) => {
        if (!mounted) return;
        setPrds(prdList);
        setSourcePrdVersion((prev) => {
          if (initialPrdVersion && prdList.some((p) => p.version_number === initialPrdVersion)) {
            return initialPrdVersion;
          }
          if (prev && prdList.some((p) => p.version_number === prev)) return prev;
          return prdList.length > 0 ? prdList[0].version_number : null;
        });
        setMockups(mockupList);
        const latest = mockupList[0] || null;
        setActiveMockupNum(latest ? latest.version_number : null);
        setThread(
          (latest?.chat_history || []).map((h, i) => ({
            id: `mock-hist-${i}-${h.version ?? i}`,
            prompt: h.prompt || "Generated interactive HTML mockup",
            model: h.model,
            version: h.version,
            status: h.validation_passed === false ? "warning" : "done",
            resultSummary:
              h.validation_passed === false
                ? `Generated Mockup v${h.version ?? ""} (Best-Effort — see Validation panel)`
                : `Generated Mockup v${h.version ?? ""} via ${h.model || "BYOK"} — Validated ✓`,
          }))
        );
      })
      .catch(() => {
        if (mounted) onToast("Failed to load project mockups", "error");
      });
    return () => {
      mounted = false;
    };
  }, [project, initialPrdVersion, onToast]);

  const activeMockup =
    mockups.find((m) => m.version_number === activeMockupNum) || mockups[0] || null;
  const lastEntry =
    activeMockup && activeMockup.chat_history.length > 0
      ? activeMockup.chat_history[activeMockup.chat_history.length - 1]
      : null;
  const activeErrors = React.useMemo(
    () =>
      lastEntry && lastEntry.validation_passed === false ? lastEntry.validation_errors || [] : [],
    [lastEntry]
  );

  const validationInfo: ActiveValidationInfo = activeMockup
    ? {
        module: "mockup",
        versionLabel: `Mockup v${activeMockup.version_number}`,
        status: activeErrors.length > 0 ? "warning" : "passed",
        errors: activeErrors,
        modelUsed: activeMockup.model_used,
      }
    : { module: "mockup", versionLabel: null, status: "idle", errors: [] };

  const handleUploadPrd = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file || !project) return;
    try {
      const res = await uploadPrdForMockup(project.project_id, file);
      setUploadedPrd({ filename: res.filename, extracted_text: res.extracted_text });
      onToast(`Uploaded ${res.filename} for Mockup generation`, "info");
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Failed to upload PRD", "error");
    }
  };

  const handleGenerate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!project || isGenerating) return;

    if (!llmKeys[selectedModel]?.configured) {
      onRequireKey(selectedModel);
      return;
    }

    const trimmed = prompt.trim();
    if (!trimmed && !sourcePrdVersion && !uploadedPrd && !activeMockup) {
      onToast("Select a PRD, upload a PRD file, or enter layout instructions first.", "warn");
      return;
    }

    const displayPrompt =
      trimmed || `Generate interactive multi-screen HTML mockup from ${uploadedPrd ? uploadedPrd.filename : `PRD v${sourcePrdVersion}`}`;
    const tempId = `mock-run-${Date.now()}`;
    setThread((prev) => [
      ...prev,
      { id: tempId, prompt: displayPrompt, referenceFilename: uploadedPrd?.filename, status: "running" },
    ]);
    setPrompt("");

    await runStream<MockupCompletePayload>(
      `/api/projects/${project.project_id}/mockups/generate`,
      {
        prompt: trimmed,
        provider: selectedModel,
        prd_version_number: uploadedPrd ? null : sourcePrdVersion,
        uploaded_filename: uploadedPrd?.filename || null,
        uploaded_prd_text: uploadedPrd?.extracted_text || null,
        parent_mockup_version: activeMockup ? activeMockup.version_number : null,
      },
      {
        onComplete: async (payload) => {
          setMockups((prev) => [payload.version, ...prev]);
          setActiveMockupNum(payload.version.version_number);
          setThread((prev) =>
            prev.map((item) =>
              item.id === tempId
                ? {
                    ...item,
                    version: payload.version.version_number,
                    model: payload.version.model_used,
                    status: payload.best_effort_warning ? "warning" : "done",
                    resultSummary: payload.best_effort_warning
                      ? `Generated Mockup v${payload.version.version_number} (Best-Effort after ${payload.retries_used} retries)`
                      : `Generated Mockup v${payload.version.version_number} (${payload.version.screen_list_json.length} screens) — Validated ✓`,
                  }
                : item
            )
          );
          await onUsageRefresh();
          onToast(
            payload.best_effort_warning
              ? `Generated Mockup v${payload.version.version_number} (best-effort — see Validation panel)`
              : `Generated Mockup v${payload.version.version_number} (${payload.version.screen_list_json.length} screens)`,
            payload.best_effort_warning ? "warn" : "success"
          );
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

  const handleDownloadPng = async () => {
    if (!project || !activeMockup || exportingPng) return;
    setExportingPng(true);
    try {
      await downloadMockupPngBundle(project.project_id, activeMockup.version_number);
      onToast(`Downloaded PNG capture for Mockup v${activeMockup.version_number}`);
    } catch (err) {
      onToast(err instanceof Error ? err.message : "PNG export failed", "error");
    } finally {
      setExportingPng(false);
    }
  };

  if (!project) {
    return (
      <div className="flex-1 flex items-center justify-center p-6 text-xs text-zinc-500">
        Create or select a project from the left sidebar to generate HTML mockups.
      </div>
    );
  }

  return (
    <div className="flex-1 flex min-h-0 overflow-hidden">
      <div className="flex-1 flex flex-col min-w-0 min-h-0 overflow-hidden">
      {/* Context Source Bar */}
      {/* Unified Top Toolbar */}
      <div className="px-4 py-2.5 border-b border-zinc-200 dark:border-zinc-800 bg-white/70 dark:bg-zinc-900/60 flex flex-wrap items-center justify-between gap-2 shrink-0">
        <div className="flex items-center gap-2 flex-wrap">
          {activeMockup ? (
            <>
              <select
                aria-label="Select Mockup Version"
                value={activeMockup.version_number}
                onChange={(e) => setActiveMockupNum(Number(e.target.value))}
                className="px-2.5 py-1.5 rounded-lg text-xs font-medium bg-white dark:bg-zinc-950 border border-zinc-200 dark:border-zinc-700"
              >
                {mockups.map((m) => (
                  <option key={m.mockup_id} value={m.version_number}>
                    Mockup v{m.version_number} ({m.screen_list_json.length} Screens)
                  </option>
                ))}
              </select>

              <div className="inline-flex rounded-lg bg-zinc-100 dark:bg-zinc-800 p-0.5 border border-zinc-200 dark:border-zinc-700">
                <button
                  type="button"
                  onClick={() => setViewport("desktop")}
                  className={`px-2 py-1 text-[11px] font-medium rounded-md ${
                    viewport === "desktop" ? "bg-white dark:bg-zinc-900 shadow-sm" : "text-zinc-500"
                  }`}
                >
                  Desktop
                </button>
                <button
                  type="button"
                  onClick={() => setViewport("mobile")}
                  className={`px-2 py-1 text-[11px] font-medium rounded-md ${
                    viewport === "mobile" ? "bg-white dark:bg-zinc-900 shadow-sm" : "text-zinc-500"
                  }`}
                >
                  Mobile
                </button>
              </div>
            </>
          ) : (
            <span className="text-xs text-zinc-500">No UI mockup generated yet</span>
          )}

          <input
            ref={fileInputRef}
            type="file"
            accept=".pdf,.docx,.md,.txt"
            className="hidden"
            onChange={handleUploadPrd}
          />
        </div>

        <div className="flex items-center gap-2 flex-wrap">
          {activeMockup && (
            <>
              <button
                type="button"
                onClick={async () => {
                  await navigator.clipboard.writeText(activeMockup.html_content);
                  setCopiedHtml(true);
                  onToast(`Copied Mockup v${activeMockup.version_number} HTML`);
                  setTimeout(() => setCopiedHtml(false), 1800);
                }}
                title="Copy HTML Source"
                className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-xs font-medium border border-zinc-200 dark:border-zinc-700 bg-white dark:bg-zinc-950 hover:bg-zinc-50 dark:hover:bg-zinc-800"
              >
                {copiedHtml ? <Check className="w-3.5 h-3.5 text-emerald-500" /> : <Copy className="w-3.5 h-3.5" />}
                <span>{copiedHtml ? "Copied" : "Copy HTML"}</span>
              </button>

              <button
                type="button"
                onClick={() => setFullscreen(true)}
                title="Fullscreen Interactive Preview"
                className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-xs font-medium border border-zinc-200 dark:border-zinc-700 bg-white dark:bg-zinc-950 hover:bg-zinc-50 dark:hover:bg-zinc-800"
              >
                <Maximize2 className="w-3.5 h-3.5" />
                <span>Fullscreen</span>
              </button>

              <button
                type="button"
                onClick={() => {
                  window.location.href = getMockupHtmlExportUrl(
                    project.project_id,
                    activeMockup.version_number
                  );
                  onToast(`Downloaded standalone HTML mockup (v${activeMockup.version_number})`);
                }}
                className="px-3 py-1.5 rounded-lg text-xs font-medium border border-zinc-200 dark:border-zinc-700 bg-white dark:bg-zinc-950 hover:bg-zinc-50 dark:hover:bg-zinc-800"
              >
                Download HTML
              </button>

              <button
                type="button"
                disabled={exportingPng}
                onClick={handleDownloadPng}
                className="px-3 py-1.5 rounded-lg text-xs font-medium border border-zinc-200 dark:border-zinc-700 bg-white dark:bg-zinc-950 hover:bg-zinc-50 dark:hover:bg-zinc-800 disabled:opacity-50"
              >
                {exportingPng ? "Capturing PNG..." : "Download PNG"}
              </button>

              <button
                type="button"
                onClick={() => onHandoffToTasks(sourcePrdVersion, activeMockup.version_number)}
                className="px-3 py-1.5 rounded-lg text-xs font-medium bg-zinc-900 dark:bg-white text-white dark:text-zinc-900 hover:opacity-90"
              >
                Create Task →
              </button>
            </>
          )}
        </div>
      </div>

      {/* Live Sandboxed HTML Preview */}
      <div className="flex-1 overflow-auto p-4 bg-zinc-100/80 dark:bg-zinc-950 flex flex-col items-center">
        {activeMockup ? (
          <div
            className={`${
              viewport === "mobile" ? "w-[390px]" : "w-full max-w-4xl"
            } flex-1 min-h-[420px] bg-white rounded-2xl border border-zinc-300 dark:border-zinc-700 shadow-md overflow-hidden transition-all duration-200`}
          >
            <iframe
              sandbox="allow-scripts"
              className="w-full h-full border-0"
              title="Sandboxed HTML Mockup Preview"
              srcDoc={activeMockup.sandboxed_html}
            />
          </div>
        ) : (
          <div className="max-w-md mx-auto text-center py-16">
            <div className="w-12 h-12 rounded-2xl bg-indigo-50 dark:bg-indigo-500/15 text-indigo-600 dark:text-indigo-400 flex items-center justify-center mx-auto mb-4 font-bold">
              UI
            </div>
            <h3 className="text-sm font-semibold">Generate an Interactive HTML Mockup</h3>
            <p className="text-xs text-zinc-500 mt-1.5">
              Enter optional layout or visual style instructions below (or click Generate Mockup
              directly) to create a live multi-screen HTML prototype from your PRD.
            </p>
          </div>
        )}
      </div>

      </div>

      <RightCopilotPanel
        open={copilotOpen}
        onToggleOpen={onToggleCopilot}
        pipeline={pipeline}
        validation={validationInfo}
        thread={thread}
        prompt={prompt}
        onPromptChange={setPrompt}
        onSubmit={handleGenerate}
        placeholder={
          activeMockup
            ? "Iterate on mockup (e.g., Make CTA emerald green, add dark mode toggle, or add a promo code box)..."
            : "Optional layout/style direction (e.g., Clean fintech aesthetic with 3 screens) — or click Generate directly..."
        }
        submitLabel={activeMockup ? "Iterate" : "Generate"}
        isGenerating={isGenerating}
        selectedModel={selectedModel}
        llmKeys={llmKeys}
        onSelectModel={onSelectModel}
        onRequireKey={onRequireKey}
        onAttachClick={() => fileInputRef.current?.click()}
        attachedFilename={uploadedPrd?.filename || null}
        onRemoveAttachment={() => setUploadedPrd(null)}
        contextBar={
          <>
            <span className="font-medium text-zinc-500">PRD:</span>
            <select
              aria-label="Select PRD Source for Mockup"
              value={sourcePrdVersion ?? ""}
              onChange={(e) => {
                setUploadedPrd(null);
                setSourcePrdVersion(e.target.value ? Number(e.target.value) : null);
              }}
              className="px-2 py-0.5 rounded-md bg-white dark:bg-zinc-900 border border-zinc-200 dark:border-zinc-700 text-[11px] font-medium text-zinc-800 dark:text-zinc-200"
            >
              {prds.length > 0 ? (
                prds.map((p) => (
                  <option key={p.version_id} value={p.version_number}>
                    PRD v{p.version_number}
                  </option>
                ))
              ) : (
                <option value="">No PRDs yet</option>
              )}
            </select>
            {prds.length === 0 && (
              <button
                type="button"
                onClick={onGoToPrd}
                className="text-indigo-600 dark:text-indigo-400 hover:underline font-medium"
              >
                Create PRD →
              </button>
            )}
          </>
        }
      />

      {/* Fullscreen Interactive Sandboxed Preview Overlay */}
      {fullscreen && activeMockup && (
        <div className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm p-4 sm:p-6 flex flex-col">
          <div className="flex items-center justify-between mb-3 text-white">
            <div className="flex items-center gap-3">
              <span className="text-sm font-semibold">
                {project.name} — Mockup v{activeMockup.version_number}
              </span>
              <div className="inline-flex rounded-lg bg-zinc-800 p-0.5 border border-zinc-700">
                <button
                  type="button"
                  onClick={() => setViewport("desktop")}
                  className={`px-2.5 py-1 text-xs font-medium rounded-md ${
                    viewport === "desktop" ? "bg-indigo-600 text-white" : "text-zinc-300"
                  }`}
                >
                  Desktop
                </button>
                <button
                  type="button"
                  onClick={() => setViewport("mobile")}
                  className={`px-2.5 py-1 text-xs font-medium rounded-md ${
                    viewport === "mobile" ? "bg-indigo-600 text-white" : "text-zinc-300"
                  }`}
                >
                  Mobile (390px)
                </button>
              </div>
            </div>
            <button
              type="button"
              onClick={() => setFullscreen(false)}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-zinc-800 hover:bg-zinc-700 text-xs font-medium text-white"
            >
              <X className="w-4 h-4" />
              Close (Esc)
            </button>
          </div>
          <div className="flex-1 flex justify-center overflow-hidden">
            <div
              className={`${
                viewport === "mobile" ? "w-[390px]" : "w-full max-w-6xl"
              } h-full bg-white rounded-2xl overflow-hidden shadow-2xl transition-all`}
            >
              <iframe
                sandbox="allow-scripts"
                className="w-full h-full border-0"
                title="Fullscreen Sandboxed HTML Mockup"
                srcDoc={activeMockup.sandboxed_html}
              />
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
