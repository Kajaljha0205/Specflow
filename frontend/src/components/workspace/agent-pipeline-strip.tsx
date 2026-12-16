"use client";

import * as React from "react";
import type { AgentPipelineState, AgentStepState } from "@/hooks/use-agent-stream";

function stepClasses(state: AgentStepState): { text: string; dot: string } {
  if (state === "active") {
    return {
      text: "text-indigo-700 dark:text-indigo-300 font-semibold",
      dot: "bg-indigo-500 animate-pulse",
    };
  }
  if (state === "done") {
    return {
      text: "text-emerald-600 dark:text-emerald-400",
      dot: "bg-emerald-500",
    };
  }
  if (state === "warning") {
    return {
      text: "text-amber-600 dark:text-amber-400 font-medium",
      dot: "bg-amber-500",
    };
  }
  return {
    text: "text-zinc-400 dark:text-zinc-500",
    dot: "bg-zinc-300 dark:bg-zinc-600",
  };
}

export function AgentPipelineStrip({ pipeline }: { pipeline: AgentPipelineState }) {
  if (!pipeline.visible) return null;

  const s1 = stepClasses(pipeline.orchestrator);
  const s2 = stepClasses(pipeline.worker);
  const s3 = stepClasses(pipeline.validation);

  return (
    <div className="px-4 py-2.5 bg-indigo-50/90 dark:bg-indigo-950/50 border-b border-indigo-200 dark:border-indigo-500/30 shrink-0">
      <div className="max-w-5xl mx-auto flex flex-wrap items-center justify-between gap-2 text-xs">
        <div className="flex items-center gap-2 sm:gap-4 flex-wrap">
          <div className={`flex items-center gap-1.5 ${s1.text}`}>
            <span className={`w-2 h-2 rounded-full ${s1.dot}`} />
            <span className="font-medium">1. Orchestrator Agent</span>
            <span className="hidden sm:inline text-[11px] opacity-80">(Assembling context)</span>
          </div>
          <span className="text-zinc-400">→</span>

          <div className={`flex items-center gap-1.5 ${s2.text}`}>
            <span className={`w-2 h-2 rounded-full ${s2.dot}`} />
            <span className="font-medium">2. Worker Agent</span>
            <span className="hidden sm:inline text-[11px] opacity-80">
              {pipeline.modelLabel ? `(${pipeline.modelLabel})` : "(Generating...)"}
            </span>
          </div>
          <span className="text-zinc-400">→</span>

          <div className={`flex items-center gap-1.5 ${s3.text}`}>
            <span className={`w-2 h-2 rounded-full ${s3.dot}`} />
            <span className="font-medium">3. Validation Agent</span>
            <span className="hidden sm:inline text-[11px] opacity-80">
              ({pipeline.validationMessage})
            </span>
          </div>
        </div>

        <span className="text-[11px] font-medium text-indigo-600 dark:text-indigo-300">
          {pipeline.retryCount > 0
            ? `Retry ${pipeline.retryCount}/${pipeline.maxRetries}`
            : `Max ${pipeline.maxRetries} retries`}
        </span>
      </div>
    </div>
  );
}
