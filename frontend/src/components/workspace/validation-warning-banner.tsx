"use client";

import * as React from "react";
import { AlertTriangle, X } from "lucide-react";

/**
 * Non-blocking warning banner displayed when the Validation Agent exhausts its
 * hard 2-retry cap and returns best-effort output (Spec Section 4 / Gap GR-02).
 */
export function ValidationWarningBanner({
  errors,
  onDismiss,
}: {
  errors: string[];
  onDismiss?: () => void;
}) {
  if (!errors || errors.length === 0) return null;

  return (
    <div
      role="alert"
      className="mb-4 p-3.5 rounded-xl bg-amber-50 dark:bg-amber-500/10 border border-amber-300/80 dark:border-amber-500/30 text-xs text-amber-900 dark:text-amber-200 flex items-start justify-between gap-3"
    >
      <div className="flex items-start gap-2.5">
        <AlertTriangle className="w-4 h-4 text-amber-600 dark:text-amber-400 shrink-0 mt-0.5" />
        <div>
          <div className="font-semibold">
            Best-Effort Output — Validation checks did not fully pass after 2 retries
          </div>
          <ul className="mt-1 list-disc pl-4 space-y-0.5 text-[11px] opacity-90">
            {errors.map((err, idx) => (
              <li key={idx}>{err}</li>
            ))}
          </ul>
          <p className="mt-1.5 text-[11px] opacity-80">
            You can still inspect or export this output, or send a follow-up chat prompt to refine it.
          </p>
        </div>
      </div>
      {onDismiss && (
        <button
          type="button"
          onClick={onDismiss}
          aria-label="Dismiss validation warning"
          className="p-1 rounded hover:bg-amber-200/50 dark:hover:bg-amber-500/20 text-amber-700 dark:text-amber-300"
        >
          <X className="w-3.5 h-3.5" />
        </button>
      )}
    </div>
  );
}
