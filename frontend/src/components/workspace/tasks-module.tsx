"use client";

import * as React from "react";
import { Download } from "lucide-react";
import { type ChatThreadItem } from "@/components/workspace/chat-composer";
import { JiraUploadModal } from "@/components/workspace/jira-modal";
import { RightCopilotPanel } from "@/components/workspace/right-copilot-panel";
import { type ActiveValidationInfo } from "@/components/workspace/validation-panel";
import type { AgentPipelineState } from "@/hooks/use-agent-stream";
import {
  type JiraCredentialStatus,
  type LLMKeyStatus,
  type LLMProviderId,
  type MockupVersionItem,
  type PRDVersionItem,
  type ProjectItem,
  type TaskBatchSummaryItem,
  getTasksXlsxExportUrl,
  listMockupVersions,
  listPrdVersions,
  listTaskBatches,
  uploadPrdForTasks,
} from "@/lib/api-client";

interface TaskCompletePayload {
  version: TaskBatchSummaryItem;
  validation_passed: boolean;
  best_effort_warning: boolean;
  validation_errors: string[];
  retries_used: number;
}

export function TasksModule({
  project,
  initialPrdVersion,
  initialMockupVersion,
  selectedModel,
  llmKeys,
  jiraStatus,
  pipeline,
  copilotOpen,
  onToggleCopilot,
  onSelectModel,
  onRequireKey,
  onOpenJiraSettings,
  onCredentialsUpdated,
  runStream,
  onUsageRefresh,
  onGoToPrd,
  onToast,
}: {
  project: ProjectItem | null;
  initialPrdVersion: number | null;
  initialMockupVersion: number | null;
  selectedModel: LLMProviderId;
  llmKeys: Record<LLMProviderId, LLMKeyStatus>;
  jiraStatus: JiraCredentialStatus;
  pipeline: AgentPipelineState;
  copilotOpen: boolean;
  onToggleCopilot: () => void;
  onSelectModel: (p: LLMProviderId) => void;
  onRequireKey: (p: LLMProviderId) => void;
  onOpenJiraSettings: () => void;
  onCredentialsUpdated: () => Promise<void>;
  runStream: <T,>(
    path: string,
    body: Record<string, unknown>,
    callbacks: {
      onComplete: (payload: T) => void;
      onChatReply?: (message: string) => void;
      onError: (msg: string) => void;
    }
  ) => Promise<void>;
  onUsageRefresh: () => Promise<void>;
  onGoToPrd: () => void;
  onToast: (message: string, variant?: "success" | "info" | "warn" | "error") => void;
}) {
  const isGenerating = pipeline.running;
  const [prds, setPrds] = React.useState<PRDVersionItem[]>([]);
  const [mockups, setMockups] = React.useState<MockupVersionItem[]>([]);
  const [batches, setBatches] = React.useState<TaskBatchSummaryItem[]>([]);

  const [sourcePrdVersion, setSourcePrdVersion] = React.useState<number | null>(initialPrdVersion);
  const [sourceMockupVersion, setSourceMockupVersion] = React.useState<number | null>(
    initialMockupVersion
  );
  const [uploadedPrd, setUploadedPrd] = React.useState<{
    filename: string;
    extracted_text: string;
  } | null>(null);

  const [activeBatchNum, setActiveBatchNum] = React.useState<number | null>(null);
  const [prompt, setPrompt] = React.useState("");
  const [thread, setThread] = React.useState<ChatThreadItem[]>([]);
  const [jiraModalOpen, setJiraModalOpen] = React.useState(false);
  const fileInputRef = React.useRef<HTMLInputElement>(null);

  React.useEffect(() => {
    if (initialPrdVersion !== null) setSourcePrdVersion(initialPrdVersion);
    if (initialMockupVersion !== null) setSourceMockupVersion(initialMockupVersion);
  }, [initialPrdVersion, initialMockupVersion]);

  React.useEffect(() => {
    if (!project) {
      setPrds([]);
      setMockups([]);
      setBatches([]);
      setActiveBatchNum(null);
      setThread([]);
      return;
    }
    let mounted = true;
    Promise.all([
      listPrdVersions(project.project_id),
      listMockupVersions(project.project_id),
      listTaskBatches(project.project_id),
    ])
      .then(([prdList, mockupList, batchList]) => {
        if (!mounted) return;
        setPrds(prdList);
        setMockups(mockupList);
        setBatches(batchList);
        const latest = batchList[0] || null;
        setActiveBatchNum(latest ? latest.version_number : null);
        setThread(
          (latest?.chat_history || []).map((h, i) => ({
            id: `task-hist-${i}-${h.version ?? i}`,
            prompt: h.prompt || "Generated Jira Task Batch",
            model: h.model,
            version: h.version,
            status: h.validation_passed === false ? "warning" : "done",
            resultSummary:
              h.validation_passed === false
                ? `Generated Task Batch v${h.version ?? ""} (Best-Effort — see Validation panel)`
                : `Generated Task Batch v${h.version ?? ""} via ${h.model || "BYOK"} — Validated ✓`,
          }))
        );
        setSourcePrdVersion((prev) => {
          if (initialPrdVersion && prdList.some((p) => p.version_number === initialPrdVersion)) {
            return initialPrdVersion;
          }
          if (prev && prdList.some((p) => p.version_number === prev)) return prev;
          return prdList.length > 0 ? prdList[0].version_number : null;
        });
        setSourceMockupVersion((prev) => {
          if (
            initialMockupVersion &&
            mockupList.some((m) => m.version_number === initialMockupVersion)
          ) {
            return initialMockupVersion;
          }
          if (prev && mockupList.some((m) => m.version_number === prev)) return prev;
          return null;
        });
      })
      .catch(() => {
        if (mounted) onToast("Failed to load task batches", "error");
      });
    return () => {
      mounted = false;
    };
  }, [project, initialPrdVersion, initialMockupVersion, onToast]);

  const activeBatch =
    batches.find((b) => b.version_number === activeBatchNum) || batches[0] || null;
  const lastEntry =
    activeBatch && activeBatch.chat_history.length > 0
      ? activeBatch.chat_history[activeBatch.chat_history.length - 1]
      : null;
  const activeErrors = React.useMemo(
    () =>
      lastEntry && lastEntry.validation_passed === false ? lastEntry.validation_errors || [] : [],
    [lastEntry]
  );

  const validationInfo: ActiveValidationInfo = activeBatch
    ? {
        module: "tasks",
        versionLabel: `Batch v${activeBatch.version_number}`,
        status: activeErrors.length > 0 ? "warning" : "passed",
        errors: activeErrors,
        modelUsed: activeBatch.model_used,
      }
    : { module: "tasks", versionLabel: null, status: "idle", errors: [] };

  const handleUploadPrd = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file || !project) return;
    try {
      const res = await uploadPrdForTasks(project.project_id, file);
      setUploadedPrd({ filename: res.filename, extracted_text: res.extracted_text });
      onToast(`Uploaded ${res.filename} for Task Manager`, "info");
    } catch (err) {
      onToast(err instanceof Error ? err.message : "Failed to upload PRD", "error");
    }
  };

  const handleGenerate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!project || isGenerating) return;
    if (!llmKeys[selectedModel]?.configured) {
      onRequireKey(selectedModel);
      return;
    }

    const trimmed = prompt.trim();
    if (!trimmed && !sourcePrdVersion && !uploadedPrd && !activeBatch) {
      onToast("Select a PRD, upload a PRD, or add scope instructions first.", "warn");
      return;
    }

    const displayPrompt =
      trimmed ||
      `Generate Epic → Story → Task backlog from ${uploadedPrd ? uploadedPrd.filename : `PRD v${sourcePrdVersion}`}${sourceMockupVersion ? ` + Mockup v${sourceMockupVersion}` : ""}`;
    const tempId = `task-run-${Date.now()}`;
    setThread((prev) => [
      ...prev,
      { id: tempId, prompt: displayPrompt, referenceFilename: uploadedPrd?.filename, status: "running" },
    ]);
    setPrompt("");

    await runStream<TaskCompletePayload>(
      `/api/projects/${project.project_id}/tasks/generate`,
      {
        prompt: trimmed,
        provider: selectedModel,
        prd_version_number: uploadedPrd ? null : sourcePrdVersion,
        mockup_version_number: sourceMockupVersion,
        uploaded_filename: uploadedPrd?.filename || null,
        uploaded_prd_text: uploadedPrd?.extracted_text || null,
        parent_batch_version: activeBatch ? activeBatch.version_number : null,
      },
      {
        onComplete: async (payload) => {
          setBatches((prev) => [payload.version, ...prev]);
          setActiveBatchNum(payload.version.version_number);
          setThread((prev) =>
            prev.map((item) =>
              item.id === tempId
                ? {
                    ...item,
                    version: payload.version.version_number,
                    model: payload.version.model_used,
                    status: payload.best_effort_warning ? "warning" : "done",
                    resultSummary: payload.best_effort_warning
                      ? `Generated Batch v${payload.version.version_number} (Best-Effort after ${payload.retries_used} retries)`
                      : `Generated Batch v${payload.version.version_number} (${payload.version.summary.total_epics} Epics, ${payload.version.summary.total_stories} Stories, ${payload.version.summary.total_tasks} Tasks) — Validated ✓`,
                  }
                : item
            )
          );
          await onUsageRefresh();
          onToast(
            payload.best_effort_warning
              ? `Generated Task Batch v${payload.version.version_number} (best-effort — see Validation panel)`
              : `Generated Task Batch v${payload.version.version_number}`,
            payload.best_effort_warning ? "warn" : "success"
          );
        },
        onChatReply: (reply) => {
          setThread((prev) =>
            prev.map((item) =>
              item.id === tempId ? { ...item, status: "done", resultSummary: reply } : item
            )
          );
        },
        onError: (msg) => {
          setThread((prev) =>
            prev.map((item) =>
              item.id === tempId ? { ...item, status: "error", resultSummary: msg } : item
            )
          );
          onToast(msg, "error");
        },
      }
    );
  };

  if (!project) {
    return (
      <div className="flex-1 flex items-center justify-center p-6 text-xs text-zinc-500">
        Create or select a project from the left sidebar to generate Jira tasks.
      </div>
    );
  }

  const sourceLabel = `${
    uploadedPrd ? uploadedPrd.filename : sourcePrdVersion ? `PRD v${sourcePrdVersion}` : "Prompt Only"
  }${sourceMockupVersion ? ` + Mockup v${sourceMockupVersion}` : ""}`;

  return (
    <div className="flex-1 flex min-h-0 overflow-hidden">
      <div className="flex-1 flex flex-col min-w-0 min-h-0 overflow-hidden">
      {/* Unified Top Toolbar (No self-versioning; always displays latest generated backlog) */}
      <div className="px-3 sm:px-4 py-2 sm:py-2.5 border-b border-zinc-200 dark:border-zinc-800 bg-white/70 dark:bg-zinc-900/60 flex flex-wrap items-center justify-between gap-2 shrink-0">
        <div className="flex items-center gap-2 flex-wrap text-xs">
          {activeBatch ? (
            <span className="font-semibold text-zinc-800 dark:text-zinc-100">
              Engineering Backlog
            </span>
          ) : (
            <span className="text-zinc-500">No task backlog generated yet</span>
          )}

          <input
            ref={fileInputRef}
            type="file"
            accept=".pdf,.docx,.md,.txt"
            className="hidden"
            onChange={handleUploadPrd}
          />

          {activeBatch?.jira_sync_metadata?.project_key && (
            <span className="px-2 py-0.5 rounded-full text-[11px] font-medium bg-emerald-50 dark:bg-emerald-500/15 text-emerald-700 dark:text-emerald-400">
              ✓ Synced to Jira ({activeBatch.jira_sync_metadata.project_key})
            </span>
          )}
        </div>

        <div className="flex items-center gap-2">
          {activeBatch && (
            <>
              <div className="relative inline-flex items-center">
                <Download className="w-3.5 h-3.5 text-zinc-500 dark:text-zinc-400 pointer-events-none absolute left-2.5" />
                <select
                  aria-label="Export Tasks"
                  value=""
                  onChange={(e) => {
                    if (e.target.value === "xlsx") {
                      window.location.href = getTasksXlsxExportUrl(
                        project.project_id,
                        activeBatch.version_number
                      );
                      onToast(
                        `Exporting full Excel payload (${activeBatch.summary.total_epics} Epics, ${activeBatch.summary.total_stories} Stories, ${activeBatch.summary.total_tasks} Tasks)`
                      );
                    }
                  }}
                  className="h-8 pl-7 pr-2.5 rounded-lg text-xs font-medium bg-zinc-100/90 dark:bg-zinc-800/90 hover:bg-zinc-200/70 dark:hover:bg-zinc-700/80 text-zinc-800 dark:text-zinc-100 border border-zinc-200/70 dark:border-zinc-700/70 cursor-pointer transition-colors"
                >
                  <option value="">Export ▾</option>
                  <option value="xlsx">Download Local (.xlsx)</option>
                </select>
              </div>
              <button
                type="button"
                onClick={() => setJiraModalOpen(true)}
                className="h-8 px-3.5 rounded-lg text-xs font-medium bg-blue-600 hover:bg-blue-700 text-white shadow-sm"
              >
                Upload to Jira
              </button>
            </>
          )}
        </div>
      </div>

      {/* Main Area: Summary-Only UI View */}
      <div className="flex-1 overflow-y-auto p-4 sm:p-6">
        {activeBatch ? (
          <div className="max-w-4xl mx-auto space-y-4">
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
              <div className="p-3.5 rounded-xl bg-white dark:bg-zinc-900 border border-zinc-200 dark:border-zinc-800">
                <div className="text-[11px] text-zinc-500">Epics</div>
                <div className="text-xl font-bold mt-0.5">{activeBatch.summary.total_epics}</div>
              </div>
              <div className="p-3.5 rounded-xl bg-white dark:bg-zinc-900 border border-zinc-200 dark:border-zinc-800">
                <div className="text-[11px] text-zinc-500">Stories</div>
                <div className="text-xl font-bold mt-0.5">{activeBatch.summary.total_stories}</div>
              </div>
              <div className="p-3.5 rounded-xl bg-white dark:bg-zinc-900 border border-zinc-200 dark:border-zinc-800">
                <div className="text-[11px] text-zinc-500">Granular Tasks</div>
                <div className="text-xl font-bold mt-0.5 text-indigo-600 dark:text-indigo-400">
                  {activeBatch.summary.total_tasks}
                </div>
              </div>
              <div className="p-3.5 rounded-xl bg-white dark:bg-zinc-900 border border-zinc-200 dark:border-zinc-800">
                <div className="text-[11px] text-zinc-500">Total Story Points</div>
                <div className="text-xl font-bold mt-0.5">{activeBatch.summary.total_points}</div>
              </div>
            </div>

            <div className="p-3 rounded-xl bg-amber-50/80 dark:bg-amber-500/10 border border-amber-200/80 dark:border-amber-500/20 text-xs text-amber-800 dark:text-amber-200">
              <strong>Summary View:</strong> Showing Epics, Stories, and Task counts only. Full
              granular task descriptions, Acceptance Criteria, Labels, and Story Points are included
              in <strong>Excel Export (.xlsx)</strong> and <strong>Jira Cloud Upload</strong>.
            </div>

            <div className="space-y-3">
              {activeBatch.summary.epics.map((ep) => (
                <div
                  key={ep.id}
                  className="rounded-xl bg-white dark:bg-zinc-900 border border-zinc-200 dark:border-zinc-800 overflow-hidden"
                >
                  <div className="px-4 py-3 bg-zinc-50/80 dark:bg-zinc-950/60 border-b border-zinc-200 dark:border-zinc-800 flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="px-2 py-0.5 rounded text-[10px] font-bold bg-purple-100 dark:bg-purple-500/20 text-purple-700 dark:text-purple-300">
                        EPIC {ep.id}
                      </span>
                      <h4 className="text-xs sm:text-sm font-semibold">{ep.title}</h4>
                    </div>
                    <span className="text-[11px] text-zinc-500">
                      {ep.stories_count} Stories • {ep.tasks_count} Tasks
                    </span>
                  </div>

                  <div className="divide-y divide-zinc-100 dark:divide-zinc-800/80">
                    {ep.stories.map((st) => (
                      <div key={st.id} className="px-4 py-3">
                        <div className="flex items-center gap-2 flex-wrap">
                          <span className="text-[11px] font-mono text-zinc-400">{st.id}</span>
                          <span className="text-xs font-medium">{st.title}</span>
                          <span
                            className={`px-1.5 py-0.5 rounded text-[10px] font-medium ${
                              st.priority === "Critical"
                                ? "bg-red-50 dark:bg-red-500/15 text-red-600 dark:text-red-400"
                                : st.priority === "High"
                                  ? "bg-amber-50 dark:bg-amber-500/15 text-amber-700 dark:text-amber-400"
                                  : "bg-zinc-100 dark:bg-zinc-800 text-zinc-600 dark:text-zinc-400"
                            }`}
                          >
                            {st.priority}
                          </span>
                          <span className="px-1.5 py-0.5 rounded text-[10px] font-medium bg-indigo-50 dark:bg-indigo-500/15 text-indigo-700 dark:text-indigo-300">
                            {st.points} pts
                          </span>
                          <span className="px-1.5 py-0.5 rounded text-[10px] font-medium bg-zinc-100 dark:bg-zinc-800 text-zinc-600 dark:text-zinc-300">
                            {st.tag}
                          </span>
                        </div>
                        <div className="mt-1 text-[11px] text-zinc-500 dark:text-zinc-400">
                          <span className="font-medium text-zinc-700 dark:text-zinc-300">
                            Tasks summary:
                          </span>{" "}
                          {st.task_summary}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </div>
        ) : (
          <div className="max-w-md mx-auto text-center py-16">
            <div className="w-12 h-12 rounded-2xl bg-emerald-50 dark:bg-emerald-500/15 text-emerald-600 dark:text-emerald-400 flex items-center justify-center mx-auto mb-4 font-bold">
              JIRA
            </div>
            <h3 className="text-sm font-semibold">Generate Structured Jira Tasks</h3>
            <p className="text-xs text-zinc-500 mt-1.5">
              Add optional sprint constraints below (or click Generate Tasks directly) to break your
              PRD and optional Mockup into Epics, Stories, and Tasks.
            </p>
          </div>
        )}
      </div>

      </div>

      <RightCopilotPanel
        open={copilotOpen}
        onToggleOpen={onToggleCopilot}
        pipeline={pipeline}
        validation={validationInfo}
        thread={thread}
        prompt={prompt}
        onPromptChange={setPrompt}
        onSubmit={handleGenerate}
        placeholder="Add sprint limits, team splits, or refine tasks (e.g., Split UI & Backend into Sprint 1 and Sprint 2)..."
        submitLabel={activeBatch ? "Refine" : "Generate"}
        isGenerating={isGenerating}
        selectedModel={selectedModel}
        llmKeys={llmKeys}
        onSelectModel={onSelectModel}
        onRequireKey={onRequireKey}
        onAttachClick={() => fileInputRef.current?.click()}
        attachedFilename={uploadedPrd?.filename || null}
        onRemoveAttachment={() => setUploadedPrd(null)}
        contextBar={
          <>
            <div className="inline-flex items-center gap-1">
              <span className="font-medium text-zinc-500">PRD:</span>
              <select
                aria-label="PRD Source for Task Manager"
                value={sourcePrdVersion ?? ""}
                onChange={(e) => {
                  setUploadedPrd(null);
                  setSourcePrdVersion(e.target.value ? Number(e.target.value) : null);
                }}
                className="px-2 py-0.5 rounded-md bg-white dark:bg-zinc-900 border border-zinc-200 dark:border-zinc-700 text-[11px] font-medium text-zinc-800 dark:text-zinc-200"
              >
                {prds.length > 0 ? (
                  prds.map((p) => (
                    <option key={p.version_id} value={p.version_number}>
                      PRD v{p.version_number}
                    </option>
                  ))
                ) : (
                  <option value="">None</option>
                )}
              </select>
            </div>
            <div className="inline-flex items-center gap-1">
              <span className="font-medium text-zinc-500">Mockup:</span>
              <select
                aria-label="Optional Mockup Source"
                value={sourceMockupVersion ?? ""}
                onChange={(e) =>
                  setSourceMockupVersion(e.target.value ? Number(e.target.value) : null)
                }
                className="px-2 py-0.5 rounded-md bg-white dark:bg-zinc-900 border border-zinc-200 dark:border-zinc-700 text-[11px] font-medium text-zinc-800 dark:text-zinc-200"
              >
                <option value="">None</option>
                {mockups.map((m) => (
                  <option key={m.mockup_id} value={m.version_number}>
                    Mockup v{m.version_number}
                  </option>
                ))}
              </select>
            </div>
            {prds.length === 0 && (
              <button
                type="button"
                onClick={onGoToPrd}
                className="text-indigo-600 dark:text-indigo-400 hover:underline font-medium"
              >
                Create PRD →
              </button>
            )}
          </>
        }
      />

      {activeBatch && (
        <JiraUploadModal
          open={jiraModalOpen}
          onOpenChange={setJiraModalOpen}
          projectId={project.project_id}
          batchVersion={activeBatch.version_number}
          jiraStatus={jiraStatus}
          onOpenJiraSettings={onOpenJiraSettings}
          onCredentialsUpdated={onCredentialsUpdated}
          onSynced={(res) => {
            setBatches((prev) =>
              prev.map((b) =>
                b.version_number === activeBatch.version_number
                  ? { ...b, jira_sync_metadata: res }
                  : b
              )
            );
            onToast(
              `Synced ${res.created_count} issues to Jira project ${res.project_key}${
                res.failed_count ? ` (${res.failed_count} failed)` : ""
              }`
            );
          }}
        />
      )}
    </div>
  );
}
