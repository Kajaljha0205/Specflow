"use client";

import * as React from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Circle,
  Loader2,
  ShieldCheck,
  Sparkles,
  Wrench,
  X,
} from "lucide-react";
import type { AgentPipelineState, AgentStepState } from "@/hooks/use-agent-stream";

export interface ActiveValidationInfo {
  module: "prd" | "mockup" | "tasks" | "slides";
  versionLabel: string | null;
  status: "idle" | "passed" | "warning";
  errors: string[];
  modelUsed?: string | null;
}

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
  if (state === "active") {
    return <Loader2 className="w-4 h-4 text-indigo-500 animate-spin shrink-0" />;
  }
  if (state === "done") {
    return <CheckCircle2 className="w-4 h-4 text-emerald-500 shrink-0" />;
  }
  if (state === "warning") {
    return <AlertTriangle className="w-4 h-4 text-amber-500 shrink-0" />;
  }
  return <Circle className="w-4 h-4 text-zinc-300 dark:text-zinc-600 shrink-0" />;
}

export function ValidationInspectorPanel({
  open,
  onClose,
  pipeline,
  validation,
  onSuggestFix,
}: {
  open: boolean;
  onClose: () => void;
  pipeline: AgentPipelineState;
  validation: ActiveValidationInfo;
  onSuggestFix?: (fixPrompt: string) => void;
}) {
  if (!open) return null;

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

  return (
    <aside className="hidden xl:flex w-[300px] shrink-0 border-l border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 flex-col overflow-y-auto">
      {/* Panel Header */}
      <div className="h-14 px-4 border-b border-zinc-200 dark:border-zinc-800 flex items-center justify-between shrink-0">
        <div className="flex items-center gap-2">
          <ShieldCheck className="w-4 h-4 text-indigo-500" />
          <span className="text-xs font-semibold tracking-tight">Agent &amp; Validation</span>
        </div>
        <button
          type="button"
          onClick={onClose}
          title="Collapse Validation Panel"
          className="p-1 rounded-md text-zinc-400 hover:text-zinc-700 dark:hover:text-zinc-200 hover:bg-zinc-100 dark:hover:bg-zinc-800"
        >
          <X className="w-3.5 h-3.5" />
        </button>
      </div>

      <div className="p-4 space-y-4">
        {/* 1. Live 3-Agent Pipeline Card */}
        <div className="p-3.5 rounded-xl bg-zinc-50 dark:bg-zinc-950 border border-zinc-200 dark:border-zinc-800">
          <div className="flex items-center justify-between mb-3">
            <span className="text-[10px] font-semibold uppercase tracking-wider text-zinc-500">
              3-Agent Pipeline
            </span>
            <span
              className={`px-2 py-0.5 rounded-full text-[10px] font-medium ${
                pipeline.running
                  ? "bg-indigo-50 dark:bg-indigo-500/15 text-indigo-700 dark:text-indigo-300"
                  : "bg-zinc-200/70 dark:bg-zinc-800 text-zinc-600 dark:text-zinc-400"
              }`}
            >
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
                <div className="font-medium text-zinc-900 dark:text-zinc-100">
                  1. Orchestrator Agent
                </div>
                <div className="text-[11px] text-zinc-500">
                  {orchState === "active"
                    ? "Assembling project & file context..."
                    : "Context routing & retry control"}
                </div>
              </div>
            </div>

            <div className="flex items-start gap-2.5">
              <StepIcon state={workerState} />
              <div>
                <div className="font-medium text-zinc-900 dark:text-zinc-100">
                  2. Worker Agent
                </div>
                <div className="text-[11px] text-zinc-500">
                  {pipeline.running && pipeline.modelLabel
                    ? `Generating via ${pipeline.modelLabel}`
                    : validation.modelUsed
                      ? `Last run: ${validation.modelUsed}`
                      : "Executes selected BYOK LLM"}
                </div>
              </div>
            </div>

            <div className="flex items-start gap-2.5">
              <StepIcon state={valState} />
              <div>
                <div className="font-medium text-zinc-900 dark:text-zinc-100">
                  3. Validation Agent
                </div>
                <div className="text-[11px] text-zinc-500">
                  {pipeline.running
                    ? pipeline.validationMessage
                    : validation.status === "passed"
                      ? "All checks passed"
                      : validation.status === "warning"
                        ? "Best-effort after 2 retries"
                        : "Audits output before display"}
                </div>
              </div>
            </div>
          </div>
        </div>

        {/* 2. Validation Result Card */}
        {validation.status === "passed" && (
          <div className="p-3.5 rounded-xl bg-emerald-50/80 dark:bg-emerald-500/10 border border-emerald-200 dark:border-emerald-500/25">
            <div className="flex items-center gap-2 text-emerald-700 dark:text-emerald-300 text-xs font-semibold">
              <CheckCircle2 className="w-4 h-4 shrink-0" />
              <span>Validated{validation.versionLabel ? ` • ${validation.versionLabel}` : ""}</span>
            </div>
            <p className="mt-1.5 text-[11px] text-emerald-800/80 dark:text-emerald-200/80 leading-relaxed">
              Output passed every automated schema and quality check on the Validation Agent.
            </p>
          </div>
        )}

        {validation.status === "warning" && (
          <div className="p-3.5 rounded-xl bg-amber-50 dark:bg-amber-500/10 border border-amber-300/80 dark:border-amber-500/30">
            <div className="flex items-center gap-2 text-amber-800 dark:text-amber-300 text-xs font-semibold">
              <AlertTriangle className="w-4 h-4 shrink-0" />
              <span>
                Best-Effort Output{validation.versionLabel ? ` • ${validation.versionLabel}` : ""}
              </span>
            </div>
            <p className="mt-1 text-[11px] text-amber-800/80 dark:text-amber-200/80">
              Validation flagged these items after 2 retries:
            </p>
            <ul className="mt-2 space-y-1.5 text-[11px] text-amber-900 dark:text-amber-200 list-disc pl-4">
              {validation.errors.map((err, idx) => (
                <li key={idx}>{err}</li>
              ))}
            </ul>
            {onSuggestFix && (
              <button
                type="button"
                onClick={() =>
                  onSuggestFix(
                    `Please fix the following validation issues: ${validation.errors.join("; ")}`
                  )
                }
                className="mt-3 w-full inline-flex items-center justify-center gap-1.5 px-3 py-1.5 rounded-lg text-[11px] font-semibold bg-amber-600 hover:bg-amber-700 text-white transition-colors"
              >
                <Wrench className="w-3 h-3" />
                Load Fix Prompt into Chat
              </button>
            )}
          </div>
        )}

        {/* 3. Active Module Quality Checklist */}
        <div className="p-3.5 rounded-xl bg-zinc-50 dark:bg-zinc-950 border border-zinc-200 dark:border-zinc-800">
          <div className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wider text-zinc-500 mb-2.5">
            <Sparkles className="w-3 h-3 text-indigo-500" />
            <span>Module Quality Rules</span>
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
    </aside>
  );
}
