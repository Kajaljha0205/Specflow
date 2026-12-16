"use client";

import * as React from "react";
import {
  Check,
  ChevronLeft,
  ChevronRight,
  Copy,
  Download,
  Maximize2,
  Monitor,
  Smartphone,
  X,
} from "lucide-react";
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

/**
 * Inject a lightweight postMessage listener into sandboxed HTML so the outer
 * Gemini-style "< 1 of N >" pager can switch screens cleanly inside the iframe.
 */
function injectScreenBridge(html: string): string {
  const bridgeScript = `<script>
window.addEventListener("message", function (e) {
  if (!e.data || e.data.type !== "specflow-show-screen") return;
  var screens = Array.prototype.slice.call(document.querySelectorAll("[data-screen-id]"));
  if (!screens.length) return;
  var idx = Math.max(0, Math.min(screens.length - 1, Number(e.data.index) || 0));
  var targetId = screens[idx].getAttribute("data-screen-id");
  screens.forEach(function (el, i) {
    if (i === idx) {
      el.classList.remove("hidden");
      el.style.display = "";
      el.setAttribute("data-active", "true");
    } else {
      el.classList.add("hidden");
      el.style.display = "none";
      el.removeAttribute("data-active");
    }
  });
  var navBtns = document.querySelectorAll("[data-target-screen], [data-screen-target]");
  navBtns.forEach(function (btn) {
    var attr = btn.getAttribute("data-target-screen") || btn.getAttribute("data-screen-target");
    if (attr === targetId) btn.click();
  });
});
</script>`;
  if (html.includes("</body>")) {
    return html.replace("</body>", `${bridgeScript}</body>`);
  }
  return `${html}${bridgeScript}`;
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
  const [activeScreenIdx, setActiveScreenIdx] = React.useState(0);
  const fileInputRef = React.useRef<HTMLInputElement>(null);
  const iframeRef = React.useRef<HTMLIFrameElement>(null);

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
            <select
              aria-label="Select Mockup Version"
              value={activeMockup.version_number}
              onChange={(e) => {
                setActiveMockupNum(Number(e.target.value));
                setActiveScreenIdx(0);
              }}
              className="px-2.5 py-1.5 rounded-lg text-xs font-medium bg-white dark:bg-zinc-950 border border-zinc-200 dark:border-zinc-700"
            >
              {mockups.map((m) => (
                <option key={m.mockup_id} value={m.version_number}>
                  Mockup v{m.version_number} ({m.screen_list_json.length} Screens)
                </option>
              ))}
            </select>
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
      </div>

      {/* Gemini-Style Elevated Interactive Preview Card */}
      <div className="flex-1 overflow-auto p-2.5 sm:p-6 bg-zinc-100/80 dark:bg-zinc-950 flex flex-col items-center">
        {activeMockup ? (
          <div className="w-full max-w-5xl flex-1 min-h-[420px] flex flex-col rounded-2xl bg-white dark:bg-[#16171b] border border-zinc-200/90 dark:border-zinc-800 shadow-lg overflow-hidden">
            {/* Card Header (Title + Export / Copy / Fullscreen) */}
            <div className="px-3 sm:px-5 py-2.5 sm:py-3 border-b border-zinc-100 dark:border-zinc-800/80 flex items-center justify-between gap-2 sm:gap-3 shrink-0">
              <div className="flex items-center gap-2 min-w-0">
                <h2 className="text-xs sm:text-sm font-semibold text-zinc-900 dark:text-zinc-100 truncate">
                  {project.name}
                </h2>
                <span className="hidden sm:inline-flex px-2 py-0.5 rounded-md text-[10px] font-medium bg-zinc-100 dark:bg-zinc-800 text-zinc-500 dark:text-zinc-400 shrink-0">
                  v{activeMockup.version_number}
                </span>
              </div>

              <div className="flex items-center gap-1 sm:gap-1.5 shrink-0">
                <div className="relative inline-flex items-center">
                  <Download className="w-3.5 h-3.5 text-zinc-500 dark:text-zinc-400 pointer-events-none absolute left-2" />
                  <select
                    aria-label="Export Mockup"
                    value=""
                    disabled={exportingPng}
                    onChange={(e) => {
                      const val = e.target.value;
                      if (val === "html") {
                        window.location.href = getMockupHtmlExportUrl(
                          project.project_id,
                          activeMockup.version_number
                        );
                        onToast(`Downloaded standalone HTML mockup (v${activeMockup.version_number})`);
                      } else if (val === "png") {
                        handleDownloadPng();
                      }
                    }}
                    className="h-8 w-[96px] sm:w-auto pl-6 sm:pl-7 pr-2 rounded-lg text-xs font-medium bg-zinc-100/90 dark:bg-zinc-800/90 hover:bg-zinc-200/70 dark:hover:bg-zinc-700/80 text-zinc-800 dark:text-zinc-100 border border-zinc-200/70 dark:border-zinc-700/70 cursor-pointer transition-colors"
                  >
                    <option value="">{exportingPng ? "..." : "Export ▾"}</option>
                    <option value="html">Download HTML (.html)</option>
                    <option value="png">Download PNG (.png)</option>
                  </select>
                </div>

                <button
                  type="button"
                  onClick={async () => {
                    await navigator.clipboard.writeText(activeMockup.html_content);
                    setCopiedHtml(true);
                    onToast(`Copied Mockup v${activeMockup.version_number} HTML`);
                    setTimeout(() => setCopiedHtml(false), 1800);
                  }}
                  title="Copy HTML Source"
                  aria-label="Copy HTML Source"
                  className="h-8 w-8 inline-flex items-center justify-center rounded-lg text-zinc-500 hover:text-zinc-900 dark:hover:text-white hover:bg-zinc-100 dark:hover:bg-zinc-800 transition-colors"
                >
                  {copiedHtml ? (
                    <Check className="w-4 h-4 text-emerald-500" />
                  ) : (
                    <Copy className="w-4 h-4" />
                  )}
                </button>

                <button
                  type="button"
                  onClick={() => setFullscreen(true)}
                  title="Fullscreen Preview"
                  aria-label="Fullscreen Preview"
                  className="h-8 w-8 inline-flex items-center justify-center rounded-lg text-zinc-500 hover:text-zinc-900 dark:hover:text-white hover:bg-zinc-100 dark:hover:bg-zinc-800 transition-colors"
                >
                  <Maximize2 className="w-4 h-4" />
                </button>
              </div>
            </div>

            {/* Sub-bar: Gemini-style "< 1 of N >" Screen Pager + Viewport Toggle */}
            <div className="px-3 sm:px-5 py-2 flex items-center justify-between gap-2 shrink-0">
              {activeMockup.screen_list_json.length > 0 ? (
                <div className="inline-flex items-center gap-1 px-2 py-1 rounded-full bg-zinc-100 dark:bg-zinc-800/90 border border-zinc-200/80 dark:border-zinc-700/70 text-xs">
                  <button
                    type="button"
                    disabled={activeScreenIdx <= 0}
                    onClick={() => {
                      const next = Math.max(0, activeScreenIdx - 1);
                      setActiveScreenIdx(next);
                      iframeRef.current?.contentWindow?.postMessage(
                        { type: "specflow-show-screen", index: next },
                        "*"
                      );
                    }}
                    aria-label="Previous Screen"
                    className="p-0.5 rounded-full text-zinc-600 dark:text-zinc-300 hover:bg-zinc-200/80 dark:hover:bg-zinc-700 disabled:opacity-35 transition-colors"
                  >
                    <ChevronLeft className="w-3.5 h-3.5" />
                  </button>
                  <span className="px-1.5 font-medium text-zinc-700 dark:text-zinc-200 tabular-nums">
                    {Math.min(activeScreenIdx + 1, activeMockup.screen_list_json.length)} of{" "}
                    {activeMockup.screen_list_json.length}
                  </span>
                  {activeMockup.screen_list_json[activeScreenIdx] && (
                    <span className="hidden sm:inline text-[11px] text-zinc-500 dark:text-zinc-400 max-w-[180px] truncate pr-1">
                      • {activeMockup.screen_list_json[activeScreenIdx].title}
                    </span>
                  )}
                  <button
                    type="button"
                    disabled={activeScreenIdx >= activeMockup.screen_list_json.length - 1}
                    onClick={() => {
                      const next = Math.min(
                        activeMockup.screen_list_json.length - 1,
                        activeScreenIdx + 1
                      );
                      setActiveScreenIdx(next);
                      iframeRef.current?.contentWindow?.postMessage(
                        { type: "specflow-show-screen", index: next },
                        "*"
                      );
                    }}
                    aria-label="Next Screen"
                    className="p-0.5 rounded-full text-zinc-600 dark:text-zinc-300 hover:bg-zinc-200/80 dark:hover:bg-zinc-700 disabled:opacity-35 transition-colors"
                  >
                    <ChevronRight className="w-3.5 h-3.5" />
                  </button>
                </div>
              ) : (
                <div />
              )}

              <div className="inline-flex items-center rounded-full bg-zinc-100 dark:bg-zinc-800/90 p-0.5 border border-zinc-200/80 dark:border-zinc-700/70">
                <button
                  type="button"
                  onClick={() => setViewport("desktop")}
                  title="Desktop View"
                  aria-label="Desktop View"
                  className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-[11px] font-medium transition-colors ${
                    viewport === "desktop"
                      ? "bg-white dark:bg-zinc-700 text-zinc-900 dark:text-white shadow-sm"
                      : "text-zinc-500 hover:text-zinc-800 dark:hover:text-zinc-200"
                  }`}
                >
                  <Monitor className="w-3.5 h-3.5" />
                  <span className="hidden sm:inline">Desktop</span>
                </button>
                <button
                  type="button"
                  onClick={() => setViewport("mobile")}
                  title="Mobile View"
                  aria-label="Mobile View"
                  className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-[11px] font-medium transition-colors ${
                    viewport === "mobile"
                      ? "bg-white dark:bg-zinc-700 text-zinc-900 dark:text-white shadow-sm"
                      : "text-zinc-500 hover:text-zinc-800 dark:hover:text-zinc-200"
                  }`}
                >
                  <Smartphone className="w-3.5 h-3.5" />
                  <span className="hidden sm:inline">Mobile</span>
                </button>
              </div>
            </div>

            {/* Framed Interactive Viewport */}
            <div className="flex-1 min-h-0 px-2.5 sm:px-6 pb-3 sm:pb-5 flex justify-center">
              <div
                className={`${
                  viewport === "mobile" ? "w-full max-w-[390px]" : "w-full"
                } h-full min-h-[340px] bg-white rounded-xl border border-zinc-200 dark:border-zinc-800 shadow-sm overflow-hidden transition-all duration-200`}
              >
                <iframe
                  ref={iframeRef}
                  sandbox="allow-scripts"
                  className="w-full h-full border-0"
                  title="Interactive UI Mockup Preview"
                  srcDoc={injectScreenBridge(activeMockup.sandboxed_html)}
                  onLoad={() => {
                    if (activeScreenIdx > 0) {
                      iframeRef.current?.contentWindow?.postMessage(
                        { type: "specflow-show-screen", index: activeScreenIdx },
                        "*"
                      );
                    }
                  }}
                />
              </div>
            </div>
          </div>
        ) : (
          <div className="max-w-md mx-auto text-center py-16">
            <div className="w-12 h-12 rounded-2xl bg-indigo-50 dark:bg-indigo-500/15 text-indigo-600 dark:text-indigo-400 flex items-center justify-center mx-auto mb-4 font-bold">
              UI
            </div>
            <h3 className="text-sm font-semibold">Generate an Interactive UI Mockup</h3>
            <p className="text-xs text-zinc-500 mt-1.5">
              Select a PRD in the chat panel on the right and describe any style or layout
              preferences — or click Generate directly to build a clickable multi-screen prototype.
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
