"use client";

import * as React from "react";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { MODEL_CATALOG } from "@/components/workspace/model-selector";
import { type LLMProviderId, type UsageSummary } from "@/lib/api-client";

export function UsageBreakdownModal({
  open,
  onOpenChange,
  usage,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  usage: UsageSummary;
}) {
  const providers: LLMProviderId[] = ["gemini", "claude", "gpt"];

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-lg">
        <DialogHeader>
          <DialogTitle>
            BYOK Token &amp; Spend Breakdown ({usage.range === "month" ? "This Month" : "All Time"})
          </DialogTitle>
        </DialogHeader>

        <table className="w-full text-left">
          <thead>
            <tr className="text-[11px] text-zinc-400 uppercase">
              <th className="pb-2">Provider</th>
              <th className="pb-2 text-right">Input</th>
              <th className="pb-2 text-right">Output</th>
              <th className="pb-2 text-right">Est. USD</th>
            </tr>
          </thead>
          <tbody>
            {providers.map((id) => {
              const row = usage.by_provider[id] || {
                input_tokens: 0,
                output_tokens: 0,
                estimated_cost_usd: 0,
              };
              return (
                <tr key={id} className="border-t border-zinc-200 dark:border-zinc-800 text-xs">
                  <td className="py-2.5 font-medium">{MODEL_CATALOG[id].label}</td>
                  <td className="py-2.5 text-right text-zinc-500">
                    {row.input_tokens.toLocaleString()}
                  </td>
                  <td className="py-2.5 text-right text-zinc-500">
                    {row.output_tokens.toLocaleString()}
                  </td>
                  <td className="py-2.5 text-right font-semibold">
                    ${row.estimated_cost_usd.toFixed(2)}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>

        <div className="mt-4 pt-3 border-t border-zinc-200 dark:border-zinc-800 flex justify-between text-xs">
          <span className="text-zinc-500">
            Total Prompts Executed: <strong>{usage.total_prompts}</strong>
          </span>
          <button
            type="button"
            onClick={() => onOpenChange(false)}
            className="text-indigo-600 dark:text-indigo-400 font-medium"
          >
            Done
          </button>
        </div>
      </DialogContent>
    </Dialog>
  );
}
