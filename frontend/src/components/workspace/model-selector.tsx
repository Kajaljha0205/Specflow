"use client";

import * as React from "react";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import {
  type LLMKeyStatus,
  type LLMProviderId,
  saveLlmKey,
} from "@/lib/api-client";

export const MODEL_CATALOG: Record<
  LLMProviderId,
  { id: LLMProviderId; label: string; providerName: string; placeholder: string }
> = {
  gemini: {
    id: "gemini",
    label: "Gemini 3.5 Flash",
    providerName: "Google Gemini",
    placeholder: "AIzaSy... or AQ.A...",
  },
  claude: {
    id: "claude",
    label: "Claude 3.7 Sonnet",
    providerName: "Anthropic Claude",
    placeholder: "sk-ant-api03-...",
  },
  gpt: {
    id: "gpt",
    label: "GPT-4o",
    providerName: "OpenAI GPT",
    placeholder: "sk-proj-...",
  },
};

export function ByokKeyModal({
  providerId,
  open,
  onOpenChange,
  onSaved,
}: {
  providerId: LLMProviderId | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onSaved: (status: LLMKeyStatus) => void;
}) {
  const [rawKey, setRawKey] = React.useState("");
  const [error, setError] = React.useState<string | null>(null);
  const [saving, setSaving] = React.useState(false);

  React.useEffect(() => {
    if (open) {
      setRawKey("");
      setError(null);
    }
  }, [open, providerId]);

  if (!providerId) return null;
  const meta = MODEL_CATALOG[providerId];

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = rawKey.trim();
    if (trimmed.length < 6) {
      setError("Please enter a valid API key (at least 6 characters).");
      return;
    }
    setSaving(true);
    setError(null);
    try {
      const updated = await saveLlmKey(providerId, trimmed);
      onSaved(updated);
      onOpenChange(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save encrypted key.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <div className="flex items-center justify-between pr-6">
            <DialogTitle>Enter {meta.providerName} API Key</DialogTitle>
            <span className="px-2 py-0.5 rounded-full text-[10px] font-medium bg-emerald-50 dark:bg-emerald-500/10 text-emerald-700 dark:text-emerald-400 border border-emerald-200 dark:border-emerald-500/20">
              AES-256-GCM
            </span>
          </div>
          <DialogDescription>
            No API key is saved for <strong>{meta.label}</strong> yet. Enter your key once—future
            switches to this model will happen silently without a popup.
          </DialogDescription>
        </DialogHeader>

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label className="block text-xs font-medium mb-1.5">API Key</label>
            <Input
              type="password"
              autoFocus
              value={rawKey}
              onChange={(e) => setRawKey(e.target.value)}
              placeholder={meta.placeholder}
            />
            {error && <p className="mt-1.5 text-[11px] text-red-600 dark:text-red-400">{error}</p>}
          </div>

          <div className="flex items-center justify-end gap-2">
            <Button type="button" variant="ghost" onClick={() => onOpenChange(false)}>
              Cancel
            </Button>
            <Button type="submit" disabled={saving}>
              {saving ? "Encrypting..." : "Save Encrypted Key"}
            </Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}

/**
 * Universal BYOK Model Selector (reused across all 4 modules).
 * Enforces Key Modal Trigger Rule:
 * - If key is saved -> switch silently with NO popup.
 * - If key is NOT saved -> open BYOK modal; Cancel keeps previous selection.
 */
export function ModelSelector({
  selectedModel,
  llmKeys,
  onSelectModel,
  onRequireKey,
}: {
  selectedModel: LLMProviderId;
  llmKeys: Record<LLMProviderId, LLMKeyStatus>;
  onSelectModel: (provider: LLMProviderId) => void;
  onRequireKey: (provider: LLMProviderId) => void;
}) {
  const handleChange = (e: React.ChangeEvent<HTMLSelectElement>) => {
    const next = e.target.value as LLMProviderId;
    if (llmKeys[next]?.configured) {
      onSelectModel(next);
    } else {
      onRequireKey(next);
    }
  };

  return (
    <select
      aria-label="Select BYOK LLM Provider"
      title="Select BYOK LLM Provider"
      value={selectedModel}
      onChange={handleChange}
      className="h-7 px-2 rounded-lg text-[11px] font-medium bg-zinc-100/90 dark:bg-zinc-800/90 hover:bg-zinc-200/70 dark:hover:bg-zinc-700/80 border border-zinc-200/70 dark:border-zinc-700/70 text-zinc-700 dark:text-zinc-200 max-w-[155px] truncate focus:outline-none focus:ring-2 focus:ring-indigo-500/40 cursor-pointer transition-colors"
    >
      {Object.values(MODEL_CATALOG).map((m) => {
        const dot = llmKeys[m.id]?.configured ? "🟢" : "🟠";
        return (
          <option key={m.id} value={m.id}>
            {dot} {m.label}
          </option>
        );
      })}
    </select>
  );
}
