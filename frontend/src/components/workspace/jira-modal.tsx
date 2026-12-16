"use client";

import * as React from "react";
import { RefreshCw } from "lucide-react";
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
  type JiraCredentialStatus,
  type JiraProjectOption,
  connectJiraAccount,
  fetchCachedJiraProjects,
  syncTasksToJira,
} from "@/lib/api-client";

export function JiraUploadModal({
  open,
  onOpenChange,
  projectId,
  batchVersion,
  jiraStatus,
  onOpenJiraSettings,
  onSynced,
  onCredentialsUpdated,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  projectId: string;
  batchVersion: number;
  jiraStatus: JiraCredentialStatus;
  onOpenJiraSettings: () => void;
  onSynced: (result: { project_key: string; created_count: number; failed_count: number }) => void;
  onCredentialsUpdated: () => Promise<void>;
}) {
  const [step, setStep] = React.useState<"credentials" | "project">("credentials");
  const [siteUrl, setSiteUrl] = React.useState("");
  const [email, setEmail] = React.useState("");
  const [apiToken, setApiToken] = React.useState("");
  const [jiraProjects, setJiraProjects] = React.useState<JiraProjectOption[]>([]);
  const [selectedKey, setSelectedKey] = React.useState("");
  const [loading, setLoading] = React.useState(false);
  const [refreshing, setRefreshing] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);

  const loadJiraProjects = React.useCallback(async (isManualRefresh = false) => {
    if (isManualRefresh) setRefreshing(true);
    else setLoading(true);
    setError(null);
    try {
      const res = await fetchCachedJiraProjects();
      setJiraProjects(res.projects);
      setSelectedKey((prev) => {
        if (prev && res.projects.some((p) => p.key === prev)) return prev;
        if (
          res.last_project_key &&
          res.projects.some((p) => p.key === res.last_project_key)
        ) {
          return res.last_project_key;
        }
        return res.projects[0]?.key || "";
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load Jira projects.");
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  React.useEffect(() => {
    if (!open) return;
    setError(null);
    if (jiraStatus.connected) {
      setStep("project");
      loadJiraProjects(false);
    } else {
      setStep("credentials");
      setSiteUrl("");
      setEmail("");
      setApiToken("");
      setJiraProjects([]);
      setSelectedKey("");
    }
  }, [open, jiraStatus.connected, loadJiraProjects]);

  const handleVerifyAndLoad = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setError(null);
    try {
      const res = await connectJiraAccount({
        site_url: siteUrl.trim(),
        email: email.trim(),
        api_token: apiToken.trim(),
      });
      setJiraProjects(res.projects);
      setSelectedKey(res.projects[0]?.key || "");
      await onCredentialsUpdated();
      setStep("project");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to verify Jira Cloud credentials.");
    } finally {
      setLoading(false);
    }
  };

  const handleUpload = async () => {
    if (!selectedKey) {
      setError("Please select a target Jira project.");
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const res = await syncTasksToJira(projectId, batchVersion, selectedKey);
      if (res.created_count === 0 && res.failed_count > 0) {
        setError(
          res.errors?.[0]
            ? `Jira rejected the upload: ${res.errors[0]}`
            : `Jira upload failed for all ${res.failed_count} issues.`
        );
        return;
      }
      onSynced(res);
      onOpenChange(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Jira sync failed.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        {step === "credentials" ? (
          <>
            <DialogHeader>
              <div className="flex items-center justify-between pr-6">
                <DialogTitle>Connect Jira Cloud (First-Time Setup)</DialogTitle>
                <span className="px-2 py-0.5 rounded-full text-[10px] font-medium bg-blue-50 dark:bg-blue-500/15 text-blue-600 dark:text-blue-400">
                  REST API v3
                </span>
              </div>
              <DialogDescription>
                Credentials are encrypted with AES-256-GCM and cached at the <strong>User</strong>{" "}
                level so you can reuse them across all projects.
              </DialogDescription>
            </DialogHeader>

            <form onSubmit={handleVerifyAndLoad} className="space-y-3">
              <div>
                <label className="block text-[11px] font-medium mb-1">Jira Site URL</label>
                <Input
                  required
                  value={siteUrl}
                  onChange={(e) => setSiteUrl(e.target.value)}
                  placeholder="https://your-company.atlassian.net"
                />
              </div>
              <div>
                <label className="block text-[11px] font-medium mb-1">Jira Email</label>
                <Input
                  required
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="you@company.com"
                />
              </div>
              <div>
                <label className="block text-[11px] font-medium mb-1">Jira API Token</label>
                <Input
                  required
                  type="password"
                  value={apiToken}
                  onChange={(e) => setApiToken(e.target.value)}
                  placeholder="ATATT3x..."
                />
              </div>

              {error && <p className="text-[11px] text-red-600 dark:text-red-400">{error}</p>}

              <div className="flex justify-end gap-2 pt-2">
                <Button type="button" variant="ghost" onClick={() => onOpenChange(false)}>
                  Cancel
                </Button>
                <Button type="submit" disabled={loading}>
                  {loading ? "Verifying..." : "Verify & Load Projects →"}
                </Button>
              </div>
            </form>
          </>
        ) : (
          <>
            <DialogHeader>
              <DialogTitle>Select Jira Project</DialogTitle>
              <DialogDescription>
                Using cached Jira Cloud connection:{" "}
                <strong>{jiraStatus.site_url || siteUrl}</strong>
              </DialogDescription>
            </DialogHeader>

            <div className="space-y-3">
              <div>
                <div className="flex items-center justify-between mb-1.5">
                  <label className="block text-[11px] font-medium">Target Jira Project</label>
                  <button
                    type="button"
                    disabled={loading || refreshing}
                    onClick={() => loadJiraProjects(true)}
                    title="Refresh Jira projects list"
                    className="inline-flex items-center gap-1 text-[11px] font-medium text-indigo-600 dark:text-indigo-400 hover:underline disabled:opacity-50"
                  >
                    <RefreshCw className={`w-3 h-3 ${refreshing ? "animate-spin" : ""}`} />
                    <span>{refreshing ? "Refreshing..." : "Refresh"}</span>
                  </button>
                </div>
                <select
                  aria-label="Target Jira Project"
                  disabled={loading || refreshing}
                  value={selectedKey}
                  onChange={(e) => setSelectedKey(e.target.value)}
                  className="w-full px-3 py-2 rounded-lg text-xs bg-zinc-50 dark:bg-zinc-950 border border-zinc-300 dark:border-zinc-700"
                >
                  {jiraProjects.length === 0 ? (
                    <option value="">
                      {loading ? "Loading Jira projects..." : "No projects found"}
                    </option>
                  ) : (
                    jiraProjects.map((p) => (
                      <option key={p.key} value={p.key}>
                        {p.key} — {p.name}
                      </option>
                    ))
                  )}
                </select>
              </div>

              <button
                type="button"
                onClick={() => {
                  onOpenChange(false);
                  onOpenJiraSettings();
                }}
                className="text-[11px] text-indigo-600 dark:text-indigo-400 hover:underline inline-block"
              >
                Update Jira credentials in Settings
              </button>

              {error && <p className="text-[11px] text-red-600 dark:text-red-400">{error}</p>}

              <div className="flex justify-end gap-2 pt-2">
                <Button type="button" variant="ghost" onClick={() => onOpenChange(false)}>
                  Cancel
                </Button>
                <Button type="button" disabled={loading || !selectedKey} onClick={handleUpload}>
                  {loading ? "Uploading to Jira..." : "Upload Tasks"}
                </Button>
              </div>
            </div>
          </>
        )}
      </DialogContent>
    </Dialog>
  );
}
