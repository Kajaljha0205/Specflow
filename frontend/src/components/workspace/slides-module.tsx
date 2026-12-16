"use client";

import * as React from "react";
import { Download } from "lucide-react";
import { type ChatThreadItem } from "@/components/workspace/chat-composer";
import { RightCopilotPanel } from "@/components/workspace/right-copilot-panel";
import { type ActiveValidationInfo } from "@/components/workspace/validation-panel";
import type { AgentPipelineState } from "@/hooks/use-agent-stream";
import {
  type LLMKeyStatus,
  type LLMProviderId,
  type PRDVersionItem,
  type PresentationVersionItem,
  type ProjectItem,
  type SlideItem,
  exportSlidesGoogleSlides,
  getSlidesPptxExportUrl,
  listPrdVersions,
  listPresentations,
  uploadPrdForSlides,
} from "@/lib/api-client";

interface SlidesCompletePayload {
  version: PresentationVersionItem;
  validation_passed: boolean;
  best_effort_warning: boolean;
  validation_errors: string[];
  retries_used: number;
}

function SlideStageBody({ slide }: { slide: SlideItem }) {
  if (slide.type === "title") {
    return (
      <>
        <div>
          <span className="text-[11px] font-bold tracking-wider text-indigo-600 dark:text-indigo-400">
            {slide.tag || "EXECUTIVE BRIEF"}
          </span>
          <h2 className="text-2xl sm:text-4xl font-bold mt-3 tracking-tight">{slide.title}</h2>
          {slide.subtitle && (
            <p className="text-sm sm:text-base text-zinc-500 dark:text-zinc-400 mt-2 max-w-xl">
              {slide.subtitle}
            </p>
          )}
        </div>
        <div className="grid grid-cols-3 gap-4 pt-6 border-t border-zinc-200 dark:border-zinc-800">
          {(slide.metrics || []).slice(0, 3).map((m, idx) => (
            <div key={idx}>
              <div className="text-xl sm:text-2xl font-bold text-indigo-600 dark:text-indigo-400">
                {m.value}
              </div>
              <div className="text-[11px] text-zinc-500 mt-0.5">{m.label}</div>
            </div>
          ))}
        </div>
      </>
    );
  }

  if (slide.type === "problem") {
    return (
      <>
        <div>
          <span className="text-[11px] font-bold tracking-wider text-indigo-600 dark:text-indigo-400">
            {slide.tag || "PROBLEM STATEMENT"}
          </span>
          <h2 className="text-xl sm:text-2xl font-bold mt-1.5">{slide.title}</h2>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-6 items-center my-auto">
          <ul className="sm:col-span-2 space-y-2.5 text-xs sm:text-sm text-zinc-600 dark:text-zinc-300 list-disc pl-4">
            {(slide.bullets || []).map((b, idx) => (
              <li key={idx}>{b}</li>
            ))}
          </ul>
          {slide.callout && (
            <div className="p-5 rounded-2xl bg-red-50 dark:bg-red-500/10 border border-red-200 dark:border-red-500/20 text-center">
              <div className="text-3xl font-bold text-red-600 dark:text-red-400">
                {slide.callout.value}
              </div>
              <div className="text-[11px] text-red-700 dark:text-red-300 mt-1">
                {slide.callout.label}
              </div>
            </div>
          )}
        </div>
        <div className="text-[10px] text-zinc-400">Specflow • Executive Deck Preview</div>
      </>
    );
  }

  if (slide.type === "solution") {
    return (
      <>
        <div>
          <span className="text-[11px] font-bold tracking-wider text-indigo-600 dark:text-indigo-400">
            {slide.tag || "PROPOSED SOLUTION"}
          </span>
          <h2 className="text-xl sm:text-2xl font-bold mt-1.5">{slide.title}</h2>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 my-auto">
          {(slide.cards || []).slice(0, 3).map((c, idx) => (
            <div
              key={idx}
              className="p-4 rounded-xl bg-zinc-50 dark:bg-zinc-950 border border-zinc-200 dark:border-zinc-800"
            >
              <div className="text-xs font-bold text-indigo-600 dark:text-indigo-400 mb-1.5">
                {c.title}
              </div>
              <p className="text-[11px] text-zinc-600 dark:text-zinc-400 leading-relaxed">
                {c.desc}
              </p>
            </div>
          ))}
        </div>
        <div className="text-[10px] text-zinc-400">Specflow • Executive Deck Preview</div>
      </>
    );
  }

  if (slide.type === "roadmap") {
    return (
      <>
        <div>
          <span className="text-[11px] font-bold tracking-wider text-indigo-600 dark:text-indigo-400">
            {slide.tag || "DELIVERY ROADMAP"}
          </span>
          <h2 className="text-xl sm:text-2xl font-bold mt-1.5">{slide.title}</h2>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 my-auto">
          {(slide.phases || []).slice(0, 3).map((p, idx) => (
            <div
              key={idx}
              className="p-4 rounded-xl bg-zinc-50 dark:bg-zinc-950 border border-zinc-200 dark:border-zinc-800"
            >
              <div className="text-[10px] font-bold uppercase text-indigo-600 dark:text-indigo-400">
                {p.phase}
              </div>
              <div className="text-xs font-bold mt-1">{p.title}</div>
              <p className="text-[11px] text-zinc-500 mt-1.5 leading-relaxed">{p.desc}</p>
            </div>
          ))}
        </div>
        <div className="text-[10px] text-zinc-400">Specflow • Executive Deck Preview</div>
      </>
    );
  }

  if (slide.type === "risks") {
    return (
      <>
        <div>
          <span className="text-[11px] font-bold tracking-wider text-indigo-600 dark:text-indigo-400">
            {slide.tag || "RISKS & LEADERSHIP ASK"}
          </span>
          <h2 className="text-xl sm:text-2xl font-bold mt-1.5">{slide.title}</h2>
        </div>
        <div className="space-y-2.5 my-auto">
          {(slide.risks || []).slice(0, 4).map((r, idx) => (
            <div
              key={idx}
              className="grid grid-cols-2 gap-3 p-3 rounded-xl bg-zinc-50 dark:bg-zinc-950 border border-zinc-200 dark:border-zinc-800 text-xs"
            >
              <div>
                <strong className="text-red-600 dark:text-red-400">Risk:</strong> {r.risk}
              </div>
              <div>
                <strong className="text-emerald-600 dark:text-emerald-400">Mitigation:</strong>{" "}
                {r.mitigation}
              </div>
            </div>
          ))}
          {slide.ask && (
            <div className="p-3 rounded-xl bg-indigo-50 dark:bg-indigo-500/15 border border-indigo-200 dark:border-indigo-500/30 text-xs font-semibold text-indigo-800 dark:text-indigo-200">
              {slide.ask}
            </div>
          )}
        </div>
        <div className="text-[10px] text-zinc-400">Specflow • Executive Deck Preview</div>
      </>
    );
  }

  return (
    <>
      <div>
        <span className="text-[11px] font-bold tracking-wider text-emerald-600 dark:text-emerald-400">
          {slide.tag || "EXECUTIVE SUMMARY"}
        </span>
        <h2 className="text-xl sm:text-2xl font-bold mt-1.5">{slide.title}</h2>
      </div>
      <ul className="space-y-2.5 text-xs sm:text-sm text-zinc-600 dark:text-zinc-300 list-disc pl-5 my-auto">
        {(slide.bullets || []).map((b, idx) => (
          <li key={idx}>{b}</li>
        ))}
      </ul>
      <div className="text-[10px] text-zinc-400">Specflow • Executive Deck Preview</div>
    </>
  );
}

export function SlidesModule({
  project,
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
  onToast,
}: {
  project: ProjectItem | null;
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
  onToast: (message: string, variant?: "success" | "info" | "warn" | "error") => void;
}) {
  const isGenerating = pipeline.running;
  const [prds, setPrds] = React.useState<PRDVersionItem[]>([]);
  const [decks, setDecks] = React.useState<PresentationVersionItem[]>([]);
  const [sourcePrdVersion, setSourcePrdVersion] = React.useState<number | null>(null);
  const [uploadedPrd, setUploadedPrd] = React.useState<{
    filename: string;
    extracted_text: string;
  } | null>(null);

  const [activeDeckNum, setActiveDeckNum] = React.useState<number | null>(null);
  const [activeSlideIdx, setActiveSlideIdx] = React.useState(0);
  const [prompt, setPrompt] = React.useState("");
  const [thread, setThread] = React.useState<ChatThreadItem[]>([]);
  const fileInputRef = React.useRef<HTMLInputElement>(null);

  React.useEffect(() => {
    if (!project) {
      setPrds([]);
      setDecks([]);
      setActiveDeckNum(null);
      setThread([]);
      return;
    }
    let mounted = true;
    Promise.all([listPrdVersions(project.project_id), listPresentations(project.project_id)])
      .then(([prdList, deckList]) => {
        if (!mounted) return;
        setPrds(prdList);
        setSourcePrdVersion(prdList.length > 0 ? prdList[0].version_number : null);
        setDecks(deckList);
        const latest = deckList[0] || null;
        setActiveDeckNum(latest ? latest.version_number : null);
        setActiveSlideIdx(0);
        setThread(
          (latest?.chat_history || []).map((h, i) => ({
            id: `slide-hist-${i}-${h.version ?? i}`,
            prompt: h.prompt || "Generated executive slide deck",
            model: h.model,
            version: h.version,
            status: h.validation_passed === false ? "warning" : "done",
            resultSummary:
              h.validation_passed === false
                ? `Generated Deck v${h.version ?? ""} (Best-Effort — see Validation panel)`
                : `Generated Deck v${h.version ?? ""} via ${h.model || "BYOK"} — Validated ✓`,
          }))
        );
      })
      .catch(() => {
        if (mounted) onToast("Failed to load presentations", "error");
      });
    return () => {
      mounted = false;
    };
  }, [project, onToast]);

  const activeDeck = decks.find((d) => d.version_number === activeDeckNum) || decks[0] || null;
  const slides = activeDeck?.slides_json || [];
  const safeSlideIdx = slides.length > 0 ? Math.min(activeSlideIdx, slides.length - 1) : 0;
  const activeSlide = slides[safeSlideIdx] || null;

  React.useEffect(() => {
    if (slides.length <= 1) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (
        document.activeElement?.tagName === "INPUT" ||
        document.activeElement?.tagName === "TEXTAREA"
      ) {
        return;
      }
      if (e.key === "ArrowRight") setActiveSlideIdx((i) => (i + 1) % slides.length);
      else if (e.key === "ArrowLeft") setActiveSlideIdx((i) => (i - 1 + slides.length) % slides.length);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [slides.length]);

  const lastEntry =
    activeDeck && activeDeck.chat_history.length > 0
      ? activeDeck.chat_history[activeDeck.chat_history.length - 1]
      : null;
  const activeErrors = React.useMemo(
    () =>
      lastEntry && lastEntry.validation_passed === false ? lastEntry.validation_errors || [] : [],
    [lastEntry]
  );

  const validationInfo: ActiveValidationInfo = activeDeck
    ? {
        module: "slides",
        versionLabel: `Deck v${activeDeck.version_number}`,
        status: activeErrors.length > 0 ? "warning" : "passed",
        errors: activeErrors,
        modelUsed: activeDeck.model_used,
      }
    : { module: "slides", versionLabel: null, status: "idle", errors: [] };

  const handleUploadPrd = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file || !project) return;
    try {
      const res = await uploadPrdForSlides(project.project_id, file);
      setUploadedPrd({ filename: res.filename, extracted_text: res.extracted_text });
      onToast(`Uploaded ${res.filename} for Leadership Deck`, "info");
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
    if (!trimmed && !sourcePrdVersion && !uploadedPrd && !activeDeck) {
      onToast("Select a PRD, upload a PRD, or add executive framing notes first.", "warn");
      return;
    }

    const displayPrompt =
      trimmed ||
      `Generate executive leadership deck from ${uploadedPrd ? uploadedPrd.filename : `PRD v${sourcePrdVersion}`}`;
    const tempId = `slide-run-${Date.now()}`;
    setThread((prev) => [
      ...prev,
      { id: tempId, prompt: displayPrompt, referenceFilename: uploadedPrd?.filename, status: "running" },
    ]);
    setPrompt("");

    await runStream<SlidesCompletePayload>(
      `/api/projects/${project.project_id}/presentations/generate`,
      {
        prompt: trimmed,
        provider: selectedModel,
        prd_version_number: uploadedPrd ? null : sourcePrdVersion,
        uploaded_filename: uploadedPrd?.filename || null,
        uploaded_prd_text: uploadedPrd?.extracted_text || null,
        parent_deck_version: activeDeck ? activeDeck.version_number : null,
      },
      {
        onComplete: async (payload) => {
          setDecks((prev) => [payload.version, ...prev]);
          setActiveDeckNum(payload.version.version_number);
          setActiveSlideIdx(0);
          setThread((prev) =>
            prev.map((item) =>
              item.id === tempId
                ? {
                    ...item,
                    version: payload.version.version_number,
                    model: payload.version.model_used,
                    status: payload.best_effort_warning ? "warning" : "done",
                    resultSummary: payload.best_effort_warning
                      ? `Generated Deck v${payload.version.version_number} (Best-Effort after ${payload.retries_used} retries)`
                      : `Generated Deck v${payload.version.version_number} (${payload.version.slides_json.length} slides) — Validated ✓`,
                  }
                : item
            )
          );
          await onUsageRefresh();
          onToast(
            payload.best_effort_warning
              ? `Generated Deck v${payload.version.version_number} (best-effort — see Validation panel)`
              : `Generated Deck v${payload.version.version_number} (${payload.version.slides_json.length} slides)`,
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

  const handleGoogleSlides = async () => {
    if (!project || !activeDeck) return;
    try {
      const res = await exportSlidesGoogleSlides(project.project_id, activeDeck.version_number);
      if (res.requires_oauth && res.consent_url) {
        onToast("Requesting incremental Google Slides permission...", "info");
        window.location.href = res.consent_url;
        return;
      }
      if (res.slides_url) {
        window.open(res.slides_url, "_blank", "noopener,noreferrer");
        onToast(`Uploaded Deck v${activeDeck.version_number} to Google Slides`);
      }
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Google Slides export failed", "error");
    }
  };

  if (!project) {
    return (
      <div className="flex-1 flex items-center justify-center p-6 text-xs text-zinc-500">
        Create or select a project from the left sidebar to build leadership presentations.
      </div>
    );
  }

  return (
    <div className="flex-1 flex min-h-0 overflow-hidden">
      <div className="flex-1 flex flex-col min-w-0 min-h-0 overflow-hidden">
      {/* Unified Top Toolbar */}
      <div className="px-4 py-2.5 border-b border-zinc-200 dark:border-zinc-800 bg-white/70 dark:bg-zinc-900/60 flex flex-wrap items-center justify-between gap-2 shrink-0">
        <div className="flex items-center gap-2 flex-wrap text-xs">
          {activeDeck ? (
            <select
              aria-label="Select Presentation Version"
              value={activeDeck.version_number}
              onChange={(e) => {
                setActiveDeckNum(Number(e.target.value));
                setActiveSlideIdx(0);
              }}
              className="px-2.5 py-1.5 rounded-lg text-xs font-medium bg-white dark:bg-zinc-950 border border-zinc-200 dark:border-zinc-700"
            >
              {decks.map((d) => (
                <option key={d.presentation_id} value={d.version_number}>
                  Deck v{d.version_number} ({d.slides_json.length} Slides)
                </option>
              ))}
            </select>
          ) : (
            <span className="text-zinc-500">No presentation generated yet</span>
          )}

          <input
            ref={fileInputRef}
            type="file"
            accept=".pdf,.docx,.md,.txt"
            className="hidden"
            onChange={handleUploadPrd}
          />
        </div>

        <div className="flex items-center gap-2">
          {activeDeck && (
            <div className="relative inline-flex items-center">
              <Download className="w-3.5 h-3.5 text-zinc-500 dark:text-zinc-400 pointer-events-none absolute left-2.5" />
              <select
                aria-label="Export Presentation"
                value=""
                onChange={(e) => {
                  const val = e.target.value;
                  if (val === "pptx") {
                    window.location.href = getSlidesPptxExportUrl(
                      project.project_id,
                      activeDeck.version_number
                    );
                    onToast(`Downloading editable PowerPoint (v${activeDeck.version_number}.pptx)`);
                  } else if (val === "gslides") {
                    handleGoogleSlides();
                  }
                }}
                className="h-8 pl-7 pr-2.5 rounded-lg text-xs font-medium bg-zinc-100/90 dark:bg-zinc-800/90 hover:bg-zinc-200/70 dark:hover:bg-zinc-700/80 text-zinc-800 dark:text-zinc-100 border border-zinc-200/70 dark:border-zinc-700/70 cursor-pointer transition-colors"
              >
                <option value="">Export ▾</option>
                <option value="pptx">Download Local (.pptx)</option>
                <option value="gslides">Upload to Google Slides</option>
              </select>
            </div>
          )}
        </div>
      </div>

      {/* Main Area: Filmstrip (Bottom on Mobile, Left on Desktop) + 16:9 Stage */}
      <div className="flex-1 flex flex-col-reverse md:flex-row min-h-0 overflow-hidden bg-zinc-100/80 dark:bg-zinc-950">
        {activeDeck && activeSlide ? (
          <>
            <div className="w-full md:w-44 border-t md:border-t-0 md:border-r border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 overflow-x-auto md:overflow-x-hidden md:overflow-y-auto p-2 sm:p-2.5 flex md:flex-col gap-2 shrink-0">
              {slides.map((sl, idx) => (
                <button
                  key={idx}
                  type="button"
                  onClick={() => setActiveSlideIdx(idx)}
                  className={`w-36 md:w-full shrink-0 text-left p-2 sm:p-2.5 rounded-xl border transition-all ${
                    idx === safeSlideIdx
                      ? "border-indigo-500 bg-indigo-50/70 dark:bg-indigo-500/15 ring-1 ring-indigo-500"
                      : "border-zinc-200 dark:border-zinc-800 hover:bg-zinc-50 dark:hover:bg-zinc-800"
                  }`}
                >
                  <div className="text-[10px] font-semibold text-zinc-400">SLIDE {idx + 1}</div>
                  <div className="text-[11px] font-semibold mt-0.5 line-clamp-2 text-zinc-800 dark:text-zinc-200">
                    {sl.title}
                  </div>
                </button>
              ))}
            </div>

            <div className="flex-1 flex flex-col items-center justify-center p-3 sm:p-6 overflow-y-auto min-h-0">
              <div className="w-full max-w-3xl aspect-video bg-white dark:bg-zinc-900 border border-zinc-200 dark:border-zinc-800 rounded-xl sm:rounded-2xl shadow-lg p-4 sm:p-9 flex flex-col justify-between overflow-hidden">
                <SlideStageBody slide={activeSlide} />
              </div>

              <div className="mt-4 flex items-center gap-3">
                <button
                  type="button"
                  onClick={() =>
                    setActiveSlideIdx((i) => (i - 1 + slides.length) % slides.length)
                  }
                  className="px-3 py-1.5 rounded-lg text-xs font-medium bg-white dark:bg-zinc-900 border border-zinc-200 dark:border-zinc-700 hover:bg-zinc-50 dark:hover:bg-zinc-800"
                >
                  ← Prev
                </button>
                <span className="text-xs font-medium text-zinc-500">
                  Slide {safeSlideIdx + 1} of {slides.length}
                </span>
                <button
                  type="button"
                  onClick={() => setActiveSlideIdx((i) => (i + 1) % slides.length)}
                  className="px-3 py-1.5 rounded-lg text-xs font-medium bg-white dark:bg-zinc-900 border border-zinc-200 dark:border-zinc-700 hover:bg-zinc-50 dark:hover:bg-zinc-800"
                >
                  Next →
                </button>
              </div>
            </div>
          </>
        ) : (
          <div className="flex-1 flex items-center justify-center p-6">
            <div className="max-w-md text-center">
              <div className="w-12 h-12 rounded-2xl bg-amber-50 dark:bg-amber-500/15 text-amber-600 dark:text-amber-400 flex items-center justify-center mx-auto mb-4 font-bold">
                PPT
              </div>
              <h3 className="text-sm font-semibold">Generate a Leadership Presentation</h3>
              <p className="text-xs text-zinc-500 mt-1.5">
                Enter optional executive framing below (or click Generate Deck directly) to build an
                editable slide deck from your PRD.
              </p>
            </div>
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
          activeDeck
            ? "Edit or add slides via chat (e.g., Add an ROI projection slide for VP review)..."
            : "Optional executive framing (e.g., Focus on Q1 ROI and engineering ask) — or click Generate Deck..."
        }
        submitLabel={activeDeck ? "Update" : "Generate"}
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
              aria-label="PRD Source for Presentation"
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
                <option value="">None</option>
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
    </div>
  );
}
