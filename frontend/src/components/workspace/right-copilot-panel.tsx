"use client";

import * as React from "react";
import {
  AlertTriangle,
  ArrowUp,
  CheckCircle2,
  Circle,
  Loader2,
  MessageSquare,
  PanelRightClose,
  PanelRightOpen,
  Paperclip,
  ShieldCheck,
  Sparkles,
  Wrench,
  X,
} from "lucide-react";
import { type ChatThreadItem } from "@/components/workspace/chat-composer";
import { ModelSelector } from "@/components/workspace/model-selector";
import { type ActiveValidationInfo } from "@/components/workspace/validation-panel";
import type { AgentPipelineState, AgentStepState } from "@/hooks/use-agent-stream";
import { type LLMKeyStatus, type LLMProviderId } from "@/lib/api-client";

const MODULE_RULES: Record<ActiveValidationInfo["module"], string[]> = {
  prd: [
    "All required template sections present & non-empty",
    "Zero placeholder stubs (TBD, TODO, Lorem ipsum)",
    "Revisions demonstrably update prior version",
  ],
  mockup: [
    "Self-contained HTML/CSS/JS (zero external URLs)",
    "Declared screen containers (data-screen-id)",
    "Working screen switcher + strict CSP sandbox",
  ],
  tasks: [
    "Valid Jira JSON schema (all 8 required fields)",
    "Zero orphans (Epic → Story → Task intact)",
    "Non-empty Summary, Description & Acceptance Criteria",
  ],
  slides: [
    "Valid slide deck schema (title + narrative arc)",
    "Executive scannability (<= 5 concise bullets/slide)",
    "Factual alignment with source PRD",
  ],
};

function StepIcon({ state }: { state: AgentStepState }) {
  if (state === "active") return <Loader2 className="w-4 h-4 text-indigo-500 animate-spin shrink-0" />;
  if (state === "done") return <CheckCircle2 className="w-4 h-4 text-emerald-500 shrink-0" />;
  if (state === "warning") return <AlertTriangle className="w-4 h-4 text-amber-500 shrink-0" />;
  return <Circle className="w-4 h-4 text-zinc-300 dark:text-zinc-600 shrink-0" />;
}

export function RightCopilotPanel({
  open,
  onToggleOpen,
  activeTab,
  onTabChange,
  pipeline,
  validation,
  thread,
  prompt,
  onPromptChange,
  onSubmit,
  placeholder,
  submitLabel,
  isGenerating,
  selectedModel,
  llmKeys,
  onSelectModel,
  onRequireKey,
  onAttachClick,
  attachedFilename,
  onRemoveAttachment,
  attaching,
  contextBar,
}: {
  open: boolean;
  onToggleOpen?: () => void;
  activeTab?: "chat" | "validation";
  onTabChange?: (tab: "chat" | "validation") => void;
  pipeline: AgentPipelineState;
  validation: ActiveValidationInfo;
  thread: ChatThreadItem[];
  prompt: string;
  onPromptChange: (val: string) => void;
  onSubmit: (e: React.FormEvent) => void;
  placeholder: string;
  submitLabel: string;
  isGenerating: boolean;
  selectedModel: LLMProviderId;
  llmKeys: Record<LLMProviderId, LLMKeyStatus>;
  onSelectModel: (p: LLMProviderId) => void;
  onRequireKey: (p: LLMProviderId) => void;
  onAttachClick?: () => void;
  attachedFilename?: string | null;
  onRemoveAttachment?: () => void;
  attaching?: boolean;
  contextBar?: React.ReactNode;
}) {
  const [internalTab, setInternalTab] = React.useState<"chat" | "validation">("chat");
  const tab = activeTab ?? internalTab;
  const setTab = React.useCallback(
    (next: "chat" | "validation") => {
      setInternalTab(next);
      onTabChange?.(next);
    },
    [onTabChange]
  );
  const threadEndRef = React.useRef<HTMLDivElement>(null);

  React.useEffect(() => {
    if (tab === "chat") {
      threadEndRef.current?.scrollIntoView({ behavior: "smooth" });
    }
  }, [thread, tab]);

  if (!open) {
    return (
      <aside
        data-tour="copilot-toggle"
        className="hidden md:flex w-11 shrink-0 border-l border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 flex-col items-center py-2.5 gap-2"
      >
        <button
          type="button"
          onClick={onToggleOpen}
          title="Show Chat & Validation"
          aria-label="Show Chat & Validation"
          className="p-2 rounded-lg text-zinc-500 hover:text-zinc-900 dark:hover:text-white hover:bg-zinc-100 dark:hover:bg-zinc-800 transition-colors"
        >
          <PanelRightOpen className="w-4 h-4" />
        </button>
        <div className="w-5 h-px bg-zinc-200 dark:bg-zinc-800" />
        <button
          type="button"
          onClick={() => {
            setTab("chat");
            onToggleOpen?.();
          }}
          title="Open Chat"
          aria-label="Open Chat"
          className="p-2 rounded-lg text-indigo-600 dark:text-indigo-400 hover:bg-indigo-50 dark:hover:bg-indigo-500/15 transition-colors"
        >
          <MessageSquare className="w-4 h-4" />
        </button>
        <button
          type="button"
          onClick={() => {
            setTab("validation");
            onToggleOpen?.();
          }}
          title="Open Validation"
          aria-label="Open Validation"
          className="relative p-2 rounded-lg text-zinc-500 hover:text-indigo-600 dark:hover:text-indigo-400 hover:bg-zinc-100 dark:hover:bg-zinc-800 transition-colors"
        >
          <ShieldCheck className="w-4 h-4" />
          <span
            className={`absolute top-1.5 right-1.5 w-1.5 h-1.5 rounded-full ${
              pipeline.running
                ? "bg-indigo-500 animate-pulse"
                : validation.status === "warning"
                  ? "bg-amber-500"
                  : validation.status === "passed"
                    ? "bg-emerald-500"
                    : "bg-zinc-300 dark:bg-zinc-600"
            }`}
          />
        </button>
      </aside>
    );
  }

  const rules = MODULE_RULES[validation.module];
  const orchState: AgentStepState = pipeline.running
    ? pipeline.orchestrator
    : validation.status === "idle"
      ? "idle"
      : "done";
  const workerState: AgentStepState = pipeline.running
    ? pipeline.worker
    : validation.status === "idle"
      ? "idle"
      : "done";
  const valState: AgentStepState = pipeline.running
    ? pipeline.validation
    : validation.status === "passed"
      ? "done"
      : validation.status === "warning"
        ? "warning"
        : "idle";

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      if (!isGenerating) onSubmit(e as unknown as React.FormEvent);
    }
  };

  return (
    <aside className="fixed inset-0 z-50 md:static md:inset-auto md:z-auto w-full md:w-[340px] lg:w-[360px] shrink-0 md:border-l border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 flex flex-col min-h-0 overflow-hidden">
      {/* Top Segmented Tabs: Chat | Validation */}
      <div className="px-3 py-2.5 border-b border-zinc-200 dark:border-zinc-800 bg-zinc-50/70 dark:bg-zinc-950/60 flex items-center gap-1.5 shrink-0">
        <button
          type="button"
          onClick={() => setTab("chat")}
          className={`flex-1 inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium transition-colors ${
            tab === "chat"
              ? "bg-white dark:bg-zinc-800 text-zinc-900 dark:text-white shadow-sm border border-zinc-200 dark:border-zinc-700"
              : "text-zinc-500 hover:text-zinc-900 dark:hover:text-zinc-200"
          }`}
        >
          <MessageSquare className="w-3.5 h-3.5 text-indigo-500" />
          <span>Chat</span>
          {thread.length > 0 && (
            <span className="px-1.5 py-0.2 rounded-full text-[10px] bg-zinc-100 dark:bg-zinc-900 text-zinc-500">
              {thread.length}
            </span>
          )}
        </button>

        <button
          type="button"
          onClick={() => setTab("validation")}
          className={`flex-1 inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium transition-colors ${
            tab === "validation"
              ? "bg-white dark:bg-zinc-800 text-zinc-900 dark:text-white shadow-sm border border-zinc-200 dark:border-zinc-700"
              : "text-zinc-500 hover:text-zinc-900 dark:hover:text-zinc-200"
          }`}
        >
          <ShieldCheck className="w-3.5 h-3.5 text-indigo-500" />
          <span>Validation</span>
          <span
            className={`w-2 h-2 rounded-full ${
              pipeline.running
                ? "bg-indigo-500 animate-pulse"
                : validation.status === "warning"
                  ? "bg-amber-500"
                  : validation.status === "passed"
                    ? "bg-emerald-500"
                    : "bg-zinc-300 dark:bg-zinc-600"
            }`}
          />
        </button>

        {onToggleOpen && (
          <button
            type="button"
            data-tour="copilot-toggle"
            onClick={onToggleOpen}
            title="Hide Chat & Validation"
            aria-label="Hide Chat & Validation"
            className="p-1.5 rounded-lg text-zinc-500 hover:text-zinc-900 dark:hover:text-white hover:bg-zinc-200/70 dark:hover:bg-zinc-800 transition-colors shrink-0"
          >
            <PanelRightClose className="w-4 h-4 hidden md:block" />
            <X className="w-4 h-4 md:hidden" />
          </button>
        )}
      </div>

      {/* TAB 1: FULL-HEIGHT CHATGPT-STYLE CONVERSATION + COMPOSER */}
      {tab === "chat" ? (
        <div className="flex-1 flex flex-col min-h-0 overflow-hidden">
          {/* Scrollable Messages */}
          <div className="flex-1 overflow-y-auto p-3.5 space-y-3.5">
            {thread.length === 0 ? (
              <div className="h-full flex flex-col items-center justify-center text-center px-4 py-10">
                <div className="w-10 h-10 rounded-xl bg-indigo-50 dark:bg-indigo-500/15 text-indigo-600 dark:text-indigo-400 flex items-center justify-center mb-3">
                  <Sparkles className="w-5 h-5" />
                </div>
                <div className="text-xs font-semibold text-zinc-900 dark:text-zinc-100">
                  Specflow Copilot
                </div>
                <p className="mt-1 text-[11px] text-zinc-500 leading-relaxed">
                  Type a prompt below to generate or iteratively refine your artifact. Your full
                  conversation stays here while the main canvas stays unobstructed.
                </p>
              </div>
            ) : (
              thread.map((item) => (
                <div key={item.id} className="space-y-2">
                  {/* User Prompt Bubble */}
                  <div className="flex justify-end">
                    <div className="max-w-[90%] rounded-2xl rounded-br-sm px-3.5 py-2.5 bg-indigo-600 text-white text-xs leading-relaxed shadow-sm">
                      {item.referenceFilename && (
                        <div className="mb-1 text-[10px] text-indigo-100 font-medium">
                          📎 {item.referenceFilename}
                        </div>
                      )}
                      <div className="whitespace-pre-wrap break-words">{item.prompt}</div>
                    </div>
                  </div>

                  {/* Assistant Bubble */}
                  <div className="flex items-start gap-2">
                    <div className="w-6 h-6 rounded-full bg-zinc-900 dark:bg-white text-white dark:text-zinc-900 flex items-center justify-center shrink-0 mt-0.5">
                      <Sparkles className="w-3 h-3" />
                    </div>
                    <div className="max-w-[88%] rounded-2xl rounded-tl-sm px-3 py-2 bg-zinc-50 dark:bg-zinc-950 border border-zinc-200 dark:border-zinc-800 text-xs text-zinc-700 dark:text-zinc-300 leading-relaxed">
                      {item.status === "running" ? (
                        <span className="inline-flex items-center gap-2 text-indigo-600 dark:text-indigo-400 font-medium">
                          <Loader2 className="w-3.5 h-3.5 animate-spin shrink-0" />
                          <span>
                            {pipeline.worker === "active"
                              ? `Worker generating via ${pipeline.modelLabel || "BYOK"}...`
                              : pipeline.validation === "active"
                                ? "Validation Agent auditing output..."
                                : "Orchestrator assembling context..."}
                          </span>
                        </span>
                      ) : item.status === "error" ? (
                        <span className="text-red-600 dark:text-red-400">
                          {item.resultSummary || "Generation failed."}
                        </span>
                      ) : item.status === "warning" ? (
                        <div>
                          <span className="text-amber-700 dark:text-amber-300">
                            {item.resultSummary}
                          </span>
                          <button
                            type="button"
                            onClick={() => setTab("validation")}
                            className="block mt-1 text-[11px] font-semibold text-indigo-600 dark:text-indigo-400 hover:underline"
                          >
                            View Validation Report →
                          </button>
                        </div>
                      ) : (
                        <span>{item.resultSummary}</span>
                      )}
                    </div>
                  </div>
                </div>
              ))
            )}
            <div ref={threadEndRef} />
          </div>

          {/* Pinned ChatGPT-style Composer */}
          <div className="p-3 border-t border-zinc-200 dark:border-zinc-800 bg-zinc-50/70 dark:bg-zinc-950/70 shrink-0">
            <form
              onSubmit={onSubmit}
              className="rounded-2xl border border-zinc-200 dark:border-zinc-700/80 focus-within:border-indigo-500 dark:focus-within:border-indigo-400 focus-within:ring-2 focus-within:ring-indigo-500/15 bg-white dark:bg-zinc-900 shadow-sm transition-all overflow-hidden"
            >
              {contextBar && (
                <div className="px-3 py-1.5 border-b border-zinc-100 dark:border-zinc-800/80 bg-zinc-50/80 dark:bg-zinc-950/50 flex flex-wrap items-center gap-2 text-[11px]">
                  {contextBar}
                </div>
              )}

              {attachedFilename && (
                <div className="px-3 pt-2">
                  <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-md bg-indigo-50 dark:bg-indigo-500/15 text-indigo-700 dark:text-indigo-300 text-[11px] border border-indigo-200 dark:border-indigo-500/30">
                    <span>📎 {attachedFilename}</span>
                    {onRemoveAttachment && (
                      <button type="button" onClick={onRemoveAttachment} aria-label="Remove attachment">
                        <X className="w-3 h-3" />
                      </button>
                    )}
                  </span>
                </div>
              )}

              <textarea
                rows={3}
                value={prompt}
                disabled={isGenerating}
                onChange={(e) => onPromptChange(e.target.value)}
                onKeyDown={handleKeyDown}
                placeholder={placeholder}
                className="w-full resize-none px-3 pt-2.5 pb-2 text-xs bg-transparent text-zinc-900 dark:text-zinc-100 placeholder:text-zinc-400 focus:outline-none disabled:opacity-60 leading-relaxed"
              />

              <div className="px-2.5 py-2 flex items-center justify-between gap-2 border-t border-zinc-100 dark:border-zinc-800/80 bg-zinc-50/40 dark:bg-zinc-950/30">
                <div className="flex items-center gap-1.5 min-w-0">
                  {onAttachClick && (
                    <button
                      type="button"
                      disabled={attaching || isGenerating}
                      onClick={onAttachClick}
                      title="Attach reference file (.pdf, .docx, .txt, .md)"
                      className="h-7 w-7 inline-flex items-center justify-center rounded-lg text-zinc-500 hover:text-zinc-900 dark:hover:text-zinc-100 hover:bg-zinc-200/70 dark:hover:bg-zinc-800 transition-colors shrink-0 disabled:opacity-50"
                    >
                      <Paperclip className="w-3.5 h-3.5" />
                    </button>
                  )}
                  <ModelSelector
                    selectedModel={selectedModel}
                    llmKeys={llmKeys}
                    onSelectModel={onSelectModel}
                    onRequireKey={onRequireKey}
                  />
                </div>

                <button
                  type="submit"
                  disabled={isGenerating}
                  className="h-7 inline-flex items-center gap-1 px-3 rounded-lg text-[11px] font-semibold bg-indigo-600 hover:bg-indigo-700 text-white shadow-sm transition-colors shrink-0 disabled:opacity-50"
                >
                  {isGenerating ? (
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  ) : (
                    <>
                      <span>{submitLabel}</span>
                      <ArrowUp className="w-3 h-3" />
                    </>
                  )}
                </button>
              </div>
            </form>
          </div>
        </div>
      ) : (
        /* TAB 2: 3-AGENT PIPELINE & VALIDATION INSPECTOR */
        <div className="flex-1 overflow-y-auto p-3.5 space-y-3.5">
          <div className="p-3.5 rounded-xl bg-zinc-50 dark:bg-zinc-950 border border-zinc-200 dark:border-zinc-800">
            <div className="flex items-center justify-between mb-3">
              <span className="text-[10px] font-semibold uppercase tracking-wider text-zinc-500">
                3-Agent Pipeline
              </span>
              <span className="px-2 py-0.5 rounded-full text-[10px] font-medium bg-zinc-200/70 dark:bg-zinc-800 text-zinc-600 dark:text-zinc-400">
                {pipeline.running
                  ? pipeline.retryCount > 0
                    ? `Retry ${pipeline.retryCount}/${pipeline.maxRetries}`
                    : "Running"
                  : "Max 2 retries"}
              </span>
            </div>

            <div className="space-y-3 text-xs">
              <div className="flex items-start gap-2.5">
                <StepIcon state={orchState} />
                <div>
                  <div className="font-medium">1. Orchestrator Agent</div>
                  <div className="text-[11px] text-zinc-500">Context routing &amp; retry control</div>
                </div>
              </div>
              <div className="flex items-start gap-2.5">
                <StepIcon state={workerState} />
                <div>
                  <div className="font-medium">2. Worker Agent</div>
                  <div className="text-[11px] text-zinc-500">
                    {validation.modelUsed ? `Last run: ${validation.modelUsed}` : "Executes BYOK LLM"}
                  </div>
                </div>
              </div>
              <div className="flex items-start gap-2.5">
                <StepIcon state={valState} />
                <div>
                  <div className="font-medium">3. Validation Agent</div>
                  <div className="text-[11px] text-zinc-500">
                    {validation.status === "passed"
                      ? "All checks passed"
                      : validation.status === "warning"
                        ? "Best-effort after 2 retries"
                        : "Audits output before display"}
                  </div>
                </div>
              </div>
            </div>
          </div>

          {validation.status === "passed" && (
            <div className="p-3.5 rounded-xl bg-emerald-50/80 dark:bg-emerald-500/10 border border-emerald-200 dark:border-emerald-500/25">
              <div className="flex items-center gap-2 text-emerald-700 dark:text-emerald-300 text-xs font-semibold">
                <CheckCircle2 className="w-4 h-4 shrink-0" />
                <span>Validated{validation.versionLabel ? ` • ${validation.versionLabel}` : ""}</span>
              </div>
              <p className="mt-1.5 text-[11px] text-emerald-800/80 dark:text-emerald-200/80">
                Passed every automated schema and quality rule.
              </p>
            </div>
          )}

          {validation.status === "warning" && (
            <div className="p-3.5 rounded-xl bg-amber-50 dark:bg-amber-500/10 border border-amber-300/80 dark:border-amber-500/30">
              <div className="flex items-center gap-2 text-amber-800 dark:text-amber-300 text-xs font-semibold">
                <AlertTriangle className="w-4 h-4 shrink-0" />
                <span>Best-Effort{validation.versionLabel ? ` • ${validation.versionLabel}` : ""}</span>
              </div>
              <ul className="mt-2 space-y-1 text-[11px] text-amber-900 dark:text-amber-200 list-disc pl-4">
                {validation.errors.map((err, idx) => (
                  <li key={idx}>{err}</li>
                ))}
              </ul>
              <button
                type="button"
                onClick={() => {
                  onPromptChange(
                    `Please fix these validation issues: ${validation.errors.join("; ")}`
                  );
                  setTab("chat");
                }}
                className="mt-3 w-full inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-lg text-[11px] font-semibold bg-amber-600 hover:bg-amber-700 text-white"
              >
                <Wrench className="w-3 h-3" />
                Load Fix Prompt into Chat
              </button>
            </div>
          )}

          <div className="p-3.5 rounded-xl bg-zinc-50 dark:bg-zinc-950 border border-zinc-200 dark:border-zinc-800">
            <div className="text-[10px] font-semibold uppercase tracking-wider text-zinc-500 mb-2">
              Module Quality Rules
            </div>
            <ul className="space-y-2 text-[11px] text-zinc-600 dark:text-zinc-400">
              {rules.map((rule, idx) => (
                <li key={idx} className="flex items-start gap-2">
                  <span
                    className={`mt-1 w-1.5 h-1.5 rounded-full shrink-0 ${
                      validation.status === "passed"
                        ? "bg-emerald-500"
                        : validation.status === "warning"
                          ? "bg-amber-500"
                          : "bg-zinc-400"
                    }`}
                  />
                  <span>{rule}</span>
                </li>
              ))}
            </ul>
          </div>
        </div>
      )}
    </aside>
  );
}
