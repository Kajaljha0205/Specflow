"use client";

import * as React from "react";
import { ArrowUp, ChevronDown, ChevronUp, Loader2, MessageSquare, Paperclip, Sparkles, X } from "lucide-react";
import { ModelSelector } from "@/components/workspace/model-selector";
import { type LLMKeyStatus, type LLMProviderId } from "@/lib/api-client";

export interface ChatThreadItem {
  id: string;
  prompt: string;
  model?: string;
  version?: number;
  referenceFilename?: string | null;
  status: "running" | "done" | "warning" | "error";
  resultSummary?: string;
}

export function ChatComposerPanel({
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
}: {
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
}) {
  const [threadOpen, setThreadOpen] = React.useState(false);
  const threadEndRef = React.useRef<HTMLDivElement>(null);
  const prevGeneratingRef = React.useRef(false);

  // Auto-open thread while running; auto-collapse once a new artifact version finishes so the full canvas is visible
  React.useEffect(() => {
    if (isGenerating) {
      setThreadOpen(true);
    } else if (prevGeneratingRef.current) {
      const latest = thread[thread.length - 1];
      if (latest && latest.version !== undefined && latest.status !== "error") {
        const timer = setTimeout(() => setThreadOpen(false), 600);
        prevGeneratingRef.current = isGenerating;
        return () => clearTimeout(timer);
      }
    }
    prevGeneratingRef.current = isGenerating;
  }, [isGenerating, thread]);

  React.useEffect(() => {
    if (threadOpen) {
      threadEndRef.current?.scrollIntoView({ behavior: "smooth" });
    }
  }, [thread, threadOpen]);

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      if (!isGenerating) {
        onSubmit(e as unknown as React.FormEvent);
      }
    }
  };

  return (
    <div className="border-t border-zinc-200 dark:border-zinc-800 bg-zinc-50/90 dark:bg-zinc-950/90 backdrop-blur-sm shrink-0">
      {/* ChatGPT-style Conversation History Strip */}
      {thread.length > 0 && (
        <div className="max-w-4xl mx-auto px-4 pt-2.5">
          <button
            type="button"
            onClick={() => setThreadOpen((o) => !o)}
            className="w-full flex items-center justify-between px-3 py-1.5 rounded-lg text-[11px] font-medium text-zinc-600 dark:text-zinc-400 hover:bg-zinc-200/60 dark:hover:bg-zinc-800/70 transition-colors"
          >
            <span className="inline-flex items-center gap-1.5">
              <MessageSquare className="w-3.5 h-3.5 text-indigo-500" />
              Chat History ({thread.length} {thread.length === 1 ? "prompt" : "prompts"})
              {isGenerating && (
                <span className="ml-1 inline-flex items-center gap-1 text-indigo-600 dark:text-indigo-400">
                  <Loader2 className="w-3 h-3 animate-spin" />
                  Generating...
                </span>
              )}
            </span>
            {threadOpen ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronUp className="w-3.5 h-3.5" />}
          </button>

          {threadOpen && (
            <div className="mt-2 max-h-48 overflow-y-auto space-y-3 px-1 pb-2">
              {thread.map((item) => (
                <div key={item.id} className="space-y-2">
                  {/* User Prompt Bubble (Right-aligned, ChatGPT style) */}
                  <div className="flex justify-end">
                    <div className="max-w-[85%] rounded-2xl rounded-br-sm px-4 py-2.5 bg-indigo-600 text-white text-xs leading-relaxed shadow-sm">
                      {item.referenceFilename && (
                        <div className="mb-1 text-[10px] text-indigo-100 font-medium">
                          📎 {item.referenceFilename}
                        </div>
                      )}
                      <div className="whitespace-pre-wrap break-words">{item.prompt}</div>
                    </div>
                  </div>

                  {/* Assistant Status / Result Bubble (Left-aligned) */}
                  <div className="flex items-start gap-2.5">
                    <div className="w-6 h-6 rounded-full bg-zinc-900 dark:bg-white text-white dark:text-zinc-900 text-[10px] font-bold flex items-center justify-center shrink-0 mt-0.5">
                      <Sparkles className="w-3 h-3" />
                    </div>
                    <div className="max-w-[85%] rounded-2xl rounded-tl-sm px-3.5 py-2 bg-white dark:bg-zinc-900 border border-zinc-200 dark:border-zinc-800 text-xs text-zinc-700 dark:text-zinc-300 shadow-xs">
                      {item.status === "running" ? (
                        <span className="inline-flex items-center gap-2 text-indigo-600 dark:text-indigo-400 font-medium">
                          <Loader2 className="w-3.5 h-3.5 animate-spin" />
                          Running Orchestrator → Worker → Validation...
                        </span>
                      ) : item.status === "error" ? (
                        <span className="text-red-600 dark:text-red-400">
                          {item.resultSummary || "Generation failed."}
                        </span>
                      ) : item.status === "warning" ? (
                        <span className="text-amber-700 dark:text-amber-300">
                          {item.resultSummary ||
                            `Generated v${item.version ?? ""} (Best-Effort — check Validation panel on right).`}
                        </span>
                      ) : (
                        <span>
                          {item.resultSummary ||
                            `Generated v${item.version ?? ""}${item.model ? ` via ${item.model}` : ""} — Validated ✓`}
                        </span>
                      )}
                    </div>
                  </div>
                </div>
              ))}
              <div ref={threadEndRef} />
            </div>
          )}
        </div>
      )}

      {/* Elevated ChatGPT-style Multi-line Composer */}
      <div className="max-w-4xl mx-auto px-4 py-3">
        <form
          onSubmit={onSubmit}
          className="rounded-2xl border-2 border-zinc-200 dark:border-zinc-700/90 focus-within:border-indigo-500 dark:focus-within:border-indigo-400 bg-white dark:bg-zinc-900 shadow-md transition-colors overflow-hidden"
        >
          {attachedFilename && (
            <div className="px-3.5 pt-2.5">
              <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-indigo-50 dark:bg-indigo-500/15 text-indigo-700 dark:text-indigo-300 text-xs border border-indigo-200 dark:border-indigo-500/30">
                <span>📎 {attachedFilename}</span>
                {onRemoveAttachment && (
                  <button
                    type="button"
                    onClick={onRemoveAttachment}
                    aria-label="Remove attachment"
                    className="hover:text-red-500"
                  >
                    <X className="w-3.5 h-3.5" />
                  </button>
                )}
              </span>
            </div>
          )}

          <textarea
            rows={2}
            value={prompt}
            disabled={isGenerating}
            onChange={(e) => onPromptChange(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder={placeholder}
            className="w-full resize-none px-4 pt-3 pb-2 text-sm bg-transparent text-zinc-900 dark:text-zinc-100 placeholder:text-zinc-400 focus:outline-none disabled:opacity-60 leading-relaxed"
          />

          <div className="px-3 pb-2.5 pt-1 flex flex-wrap items-center justify-between gap-2 border-t border-zinc-100 dark:border-zinc-800/80 bg-zinc-50/50 dark:bg-zinc-950/30">
            <div className="flex items-center gap-2">
              {onAttachClick && (
                <button
                  type="button"
                  disabled={attaching || isGenerating}
                  onClick={onAttachClick}
                  title="Attach reference file (.pdf, .docx, .txt, .md)"
                  className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-medium text-zinc-600 dark:text-zinc-300 hover:bg-zinc-200/70 dark:hover:bg-zinc-800 transition-colors disabled:opacity-50"
                >
                  <Paperclip className="w-3.5 h-3.5" />
                  <span>{attaching ? "Uploading..." : "Attach file"}</span>
                </button>
              )}
              <span className="hidden sm:inline text-[11px] text-zinc-400">
                Enter to run • Shift+Enter for new line
              </span>
            </div>

            <div className="flex items-center gap-2">
              <ModelSelector
                selectedModel={selectedModel}
                llmKeys={llmKeys}
                onSelectModel={onSelectModel}
                onRequireKey={onRequireKey}
              />
              <button
                type="submit"
                disabled={isGenerating}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl text-xs font-semibold bg-indigo-600 hover:bg-indigo-700 text-white shadow-sm transition-colors disabled:opacity-50"
              >
                {isGenerating ? (
                  <>
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                    <span>Running...</span>
                  </>
                ) : (
                  <>
                    <span>{submitLabel}</span>
                    <ArrowUp className="w-3.5 h-3.5" />
                  </>
                )}
              </button>
            </div>
          </div>
        </form>
      </div>
    </div>
  );
}
