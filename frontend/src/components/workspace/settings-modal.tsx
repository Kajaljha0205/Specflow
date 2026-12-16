"use client";

import * as React from "react";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { MODEL_CATALOG } from "@/components/workspace/model-selector";
import {
  type CredentialsSummary,
  type LLMProviderId,
  type UserProfile,
  disconnectJira,
  removeLlmKey,
} from "@/lib/api-client";

export type SettingsTab = "keys" | "jira" | "oauth" | "preferences";

export function SettingsModal({
  open,
  activeTab,
  onTabChange,
  onOpenChange,
  credentials,
  user,
  theme,
  onToggleTheme,
  onOpenKeyModal,
  onCredentialsChanged,
  onToast,
}: {
  open: boolean;
  activeTab: SettingsTab;
  onTabChange: (tab: SettingsTab) => void;
  onOpenChange: (open: boolean) => void;
  credentials: CredentialsSummary;
  user: UserProfile;
  theme: "light" | "dark";
  onToggleTheme: () => void;
  onOpenKeyModal: (provider: LLMProviderId) => void;
  onCredentialsChanged: () => Promise<void>;
  onToast: (message: string, variant?: "success" | "info" | "warn" | "error") => void;
}) {
  const [busy, setBusy] = React.useState(false);

  const handleRemoveKey = async (provider: LLMProviderId) => {
    setBusy(true);
    try {
      await removeLlmKey(provider);
      await onCredentialsChanged();
      onToast(`Removed ${MODEL_CATALOG[provider].providerName} API key`, "info");
    } finally {
      setBusy(false);
    }
  };

  const handleDisconnectJira = async () => {
    setBusy(true);
    try {
      await disconnectJira();
      await onCredentialsChanged();
      onToast("Jira Cloud credentials cleared — next upload will prompt first-time setup", "info");
    } finally {
      setBusy(false);
    }
  };

  const tabButton = (id: SettingsTab, label: string) => (
    <button
      key={id}
      type="button"
      onClick={() => onTabChange(id)}
      className={`px-3 py-1.5 text-xs font-medium rounded-lg transition-colors ${
        activeTab === id
          ? "bg-zinc-900 dark:bg-white text-white dark:text-zinc-900"
          : "text-zinc-500 hover:bg-zinc-100 dark:hover:bg-zinc-800"
      }`}
    >
      {label}
    </button>
  );

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-lg">
        <DialogHeader>
          <DialogTitle>Workspace Settings</DialogTitle>
        </DialogHeader>

        <div className="flex flex-wrap items-center gap-1.5 mb-4 pb-3 border-b border-zinc-200 dark:border-zinc-800">
          {tabButton("keys", "BYOK API Keys")}
          {tabButton("jira", "Jira Cloud")}
          {tabButton("oauth", "Google OAuth")}
          {tabButton("preferences", "Preferences")}
        </div>

        {activeTab === "keys" && (
          <div>
            <div className="flex items-center justify-between mb-3">
              <span className="text-xs text-zinc-500">Bring-Your-Own-Key (BYOK) LLM Providers</span>
              <span className="px-2 py-0.5 rounded-full text-[10px] font-medium bg-emerald-50 dark:bg-emerald-500/10 text-emerald-700 dark:text-emerald-400 border border-emerald-200 dark:border-emerald-500/20">
                Encrypted at rest (AES-256-GCM)
              </span>
            </div>
            <div className="space-y-2.5">
              {Object.values(MODEL_CATALOG).map((m) => {
                const status = credentials.llm[m.id];
                const saved = status?.configured;
                return (
                  <div
                    key={m.id}
                    className="p-3 rounded-xl border border-zinc-200 dark:border-zinc-800 bg-zinc-50/70 dark:bg-zinc-950 flex items-center justify-between gap-2"
                  >
                    <div>
                      <div className="text-xs font-semibold flex items-center gap-1.5">
                        <span
                          className={`w-2 h-2 rounded-full ${
                            saved ? "bg-emerald-500" : "bg-amber-400"
                          }`}
                        />
                        {m.label}
                      </div>
                      <div className="text-[11px] font-mono text-zinc-500 mt-0.5">
                        {saved ? status.masked_key : "Not configured"}
                      </div>
                    </div>
                    <div className="flex items-center gap-1.5">
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        disabled={busy}
                        onClick={() => onOpenKeyModal(m.id)}
                      >
                        {saved ? "Update" : "Add Key"}
                      </Button>
                      {saved && (
                        <Button
                          type="button"
                          size="sm"
                          variant="destructive"
                          disabled={busy}
                          onClick={() => handleRemoveKey(m.id)}
                        >
                          Remove
                        </Button>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        )}

        {activeTab === "jira" && (
          <div className="p-4 rounded-xl border border-zinc-200 dark:border-zinc-800 bg-zinc-50/70 dark:bg-zinc-950">
            <div className="flex items-center justify-between mb-2">
              <span className="text-xs font-semibold">Jira Cloud REST API v3 (Per-User Cache)</span>
              <span
                className={`px-2 py-0.5 rounded-full text-[10px] font-medium ${
                  credentials.jira.connected
                    ? "bg-emerald-50 dark:bg-emerald-500/15 text-emerald-700 dark:text-emerald-400"
                    : "bg-zinc-200 dark:bg-zinc-800 text-zinc-600 dark:text-zinc-400"
                }`}
              >
                {credentials.jira.connected ? "Connected" : "Not Connected"}
              </span>
            </div>
            {credentials.jira.connected ? (
              <>
                <div className="space-y-1 text-xs text-zinc-600 dark:text-zinc-400 mt-2">
                  <div>
                    <strong>Site:</strong> {credentials.jira.site_url}
                  </div>
                  <div>
                    <strong>Email:</strong> {credentials.jira.email}
                  </div>
                  <div>
                    <strong>API Token:</strong>{" "}
                    <span className="font-mono">{credentials.jira.masked_token}</span>
                  </div>
                </div>
                <div className="mt-4 flex justify-end">
                  <Button
                    type="button"
                    size="sm"
                    variant="destructive"
                    disabled={busy}
                    onClick={handleDisconnectJira}
                  >
                    Disconnect / Reset
                  </Button>
                </div>
              </>
            ) : (
              <p className="text-xs text-zinc-500 mt-1">
                No Jira Cloud credentials cached yet. Click <strong>Upload to Jira</strong> in the
                Task Manager to connect once and reuse across all projects.
              </p>
            )}
          </div>
        )}

        {activeTab === "oauth" && (
          <div className="space-y-2">
            <div className="p-3 rounded-xl border border-zinc-200 dark:border-zinc-800 flex items-center justify-between text-xs">
              <span>
                Google Profile &amp; Email (<code>openid, email, profile</code>)
              </span>
              <span className="px-2 py-0.5 rounded-full text-[10px] font-medium bg-emerald-50 dark:bg-emerald-500/15 text-emerald-700 dark:text-emerald-400">
                Granted
              </span>
            </div>
            <div className="p-3 rounded-xl border border-zinc-200 dark:border-zinc-800 flex items-center justify-between text-xs">
              <span>Google Docs Write Access</span>
              <span
                className={`px-2 py-0.5 rounded-full text-[10px] font-medium ${
                  user.has_google_docs_scope
                    ? "bg-emerald-50 dark:bg-emerald-500/15 text-emerald-700 dark:text-emerald-400"
                    : "bg-zinc-100 dark:bg-zinc-800 text-zinc-500"
                }`}
              >
                {user.has_google_docs_scope ? "Granted" : "Not yet requested"}
              </span>
            </div>
            <div className="p-3 rounded-xl border border-zinc-200 dark:border-zinc-800 flex items-center justify-between text-xs">
              <span>Google Slides Write Access</span>
              <span
                className={`px-2 py-0.5 rounded-full text-[10px] font-medium ${
                  user.has_google_slides_scope
                    ? "bg-emerald-50 dark:bg-emerald-500/15 text-emerald-700 dark:text-emerald-400"
                    : "bg-zinc-100 dark:bg-zinc-800 text-zinc-500"
                }`}
              >
                {user.has_google_slides_scope ? "Granted" : "Not yet requested"}
              </span>
            </div>
          </div>
        )}

        {activeTab === "preferences" && (
          <div className="p-4 rounded-xl border border-zinc-200 dark:border-zinc-800 bg-zinc-50/70 dark:bg-zinc-950 flex items-center justify-between">
            <div>
              <div className="text-xs font-semibold">Workspace Appearance</div>
              <div className="text-[11px] text-zinc-500 mt-0.5">
                Persisted per user across sessions (current: {theme}).
              </div>
            </div>
            <Button type="button" size="sm" variant="outline" onClick={onToggleTheme}>
              Switch to {theme === "dark" ? "Light" : "Dark"} Mode
            </Button>
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}
