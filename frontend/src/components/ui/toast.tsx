"use client";

import * as React from "react";
import { cn } from "@/lib/utils";

export type ToastVariant = "success" | "info" | "warn" | "error";

export interface ToastMessage {
  id: string;
  message: string;
  variant: ToastVariant;
}

const variantClasses: Record<ToastVariant, string> = {
  success:
    "bg-zinc-900 dark:bg-zinc-100 text-white dark:text-zinc-900 border-zinc-800 dark:border-zinc-200",
  info: "bg-indigo-600 text-white border-indigo-500",
  warn: "bg-amber-600 text-white border-amber-500",
  error: "bg-red-600 text-white border-red-500",
};

export function ToastStack({
  toasts,
  onDismiss,
}: {
  toasts: ToastMessage[];
  onDismiss: (id: string) => void;
}) {
  return (
    <div className="fixed bottom-4 right-4 z-50 flex flex-col gap-2 pointer-events-none">
      {toasts.map((t) => (
        <div
          key={t.id}
          role="status"
          onClick={() => onDismiss(t.id)}
          className={cn(
            "pointer-events-auto cursor-pointer px-4 py-2.5 rounded-xl border shadow-lg text-xs font-medium flex items-center gap-2",
            variantClasses[t.variant]
          )}
        >
          <span>{t.variant === "success" ? "✓" : t.variant === "error" ? "!" : "ℹ"}</span>
          <span>{t.message}</span>
        </div>
      ))}
    </div>
  );
}
