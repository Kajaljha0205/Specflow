"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import {
  BarChart3,
  ChevronsUpDown,
  Compass,
  FileText,
  LayoutGrid,
  ListTodo,
  LogOut,
  Menu,
  MessageSquare,
  Monitor,
  Pencil,
  Plus,
  Presentation,
  Settings,
  Sparkles,
  Trash2,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { ThemeToggleButton } from "@/components/theme-toggle";
import { ToastMessage, ToastStack } from "@/components/ui/toast";
import {
  ByokKeyModal,
  MODEL_CATALOG,
} from "@/components/workspace/model-selector";
import { MockupModule } from "@/components/workspace/mockup-module";
import { OnboardingTour } from "@/components/workspace/onboarding-tour";
import { PrdModule } from "@/components/workspace/prd-module";
import { ProjectModal } from "@/components/workspace/project-modals";
import { SettingsModal, type SettingsTab } from "@/components/workspace/settings-modal";
import { SlidesModule } from "@/components/workspace/slides-module";
import { TasksModule } from "@/components/workspace/tasks-module";
import { UsageBreakdownModal } from "@/components/workspace/usage-modal";
import { useAgentStream } from "@/hooks/use-agent-stream";
import { BRAND_MONOGRAM, BRAND_NAME } from "@/lib/brand";
import {
  type CredentialsSummary,
  type LLMProviderId,
  type ProjectItem,
  type UsageSummary,
  type UserProfile,
  createSampleProject,
  deleteProject,
  fetchCredentialsStatus,
  fetchCurrentUser,
  fetchUsageSummary,
  listProjects,
  logoutUser,
  updateUserPreferences,
} from "@/lib/api-client";

type ModuleKey = "prd" | "mockup" | "tasks" | "slides";

const MODULE_META: Record<ModuleKey, { label: string; badge: string; hint: string }> = {
  prd: {
    label: "PRD",
    badge: "P1 • Module 1",
    hint: "Generate and iterate immutable PRDs (v1, v2...) with local & Google Docs export. Built in Prompt 4.",
  },
  mockup: {
    label: "Mockup",
    badge: "P2 • Module 2",
    hint: "Generate live multi-screen HTML UI mockups inside a sandboxed iframe. Built in Prompt 5.",
  },
  tasks: {
    label: "Task Manager",
    badge: "P3 • Module 3",
    hint: "Break PRD + optional Mockup into Epics, Stories & Tasks with .xlsx export & Jira Cloud v3 sync. Built in Prompt 6.",
  },
  slides: {
    label: "Presentation",
    badge: "P4 • Module 4",
    hint: "Build executive slide decks with in-app preview, .pptx download & Google Slides upload. Built in Prompt 7.",
  },
};

const EMPTY_CREDENTIALS: CredentialsSummary = {
  llm: {
    gemini: { provider: "gemini", configured: false, masked_key: null },
    claude: { provider: "claude", configured: false, masked_key: null },
    gpt: { provider: "gpt", configured: false, masked_key: null },
  },
  jira: {
    connected: false,
    site_url: null,
    email: null,
    masked_token: null,
    last_project_key: null,
  },
};

const EMPTY_USAGE: UsageSummary = {
  range: "month",
  total_prompts: 0,
  total_input_tokens: 0,
  total_output_tokens: 0,
  total_cost_usd: 0,
  by_provider: {
    gemini: { provider: "gemini", prompts: 0, input_tokens: 0, output_tokens: 0, estimated_cost_usd: 0 },
    claude: { provider: "claude", prompts: 0, input_tokens: 0, output_tokens: 0, estimated_cost_usd: 0 },
    gpt: { provider: "gpt", prompts: 0, input_tokens: 0, output_tokens: 0, estimated_cost_usd: 0 },
  },
};

function formatTokens(total: number): string {
  if (total >= 1000) return `${(total / 1000).toFixed(1)}k`;
  return String(total);
}

export default function WorkspacePage() {
  const router = useRouter();

  const [loading, setLoading] = React.useState(true);
  const [user, setUser] = React.useState<UserProfile | null>(null);
  const [theme, setTheme] = React.useState<"light" | "dark">("light");
  const [mobileSidebarOpen, setMobileSidebarOpen] = React.useState(false);

  const [projects, setProjects] = React.useState<ProjectItem[]>([]);
  const [activeProjectId, setActiveProjectId] = React.useState<string | null>(null);
  const [activeModule, setActiveModule] = React.useState<ModuleKey>("prd");
  const [handoffPrdVersion, setHandoffPrdVersion] = React.useState<number | null>(null);
  const [handoffMockupVersion, setHandoffMockupVersion] = React.useState<number | null>(null);
  const [copilotOpen, setCopilotOpen] = React.useState(true);

  // On small mobile screens, start with the canvas visible and chat drawer closed
  React.useEffect(() => {
    if (typeof window !== "undefined" && window.innerWidth < 768) {
      setCopilotOpen(false);
    }
  }, []);
  const prdStream = useAgentStream();
  const mockupStream = useAgentStream();
  const tasksStream = useAgentStream();
  const slidesStream = useAgentStream();
  const runningByModule: Record<ModuleKey, boolean> = {
    prd: prdStream.pipeline.running,
    mockup: mockupStream.pipeline.running,
    tasks: tasksStream.pipeline.running,
    slides: slidesStream.pipeline.running,
  };

  const [credentials, setCredentials] = React.useState<CredentialsSummary>(EMPTY_CREDENTIALS);
  const [selectedModel, setSelectedModel] = React.useState<LLMProviderId>("gemini");

  const [usageRange, setUsageRange] = React.useState<"month" | "all">("month");
  const [usage, setUsage] = React.useState<UsageSummary>(EMPTY_USAGE);

  // Modals
  const [settingsOpen, setSettingsOpen] = React.useState(false);
  const [settingsTab, setSettingsTab] = React.useState<SettingsTab>("keys");
  const [usageModalOpen, setUsageModalOpen] = React.useState(false);
  const [keyModalProvider, setKeyModalProvider] = React.useState<LLMProviderId | null>(null);
  const [keyModalOpen, setKeyModalOpen] = React.useState(false);
  const [projectModalOpen, setProjectModalOpen] = React.useState(false);
  const [projectModalMode, setProjectModalMode] = React.useState<"create" | "rename">("create");
  const [projectModalTarget, setProjectModalTarget] = React.useState<ProjectItem | null>(null);
  const [deleteTarget, setDeleteTarget] = React.useState<ProjectItem | null>(null);
  const [deletingProject, setDeletingProject] = React.useState(false);
  const [creatingSample, setCreatingSample] = React.useState(false);
  const [accountMenuOpen, setAccountMenuOpen] = React.useState(false);
  const [logoutConfirmOpen, setLogoutConfirmOpen] = React.useState(false);
  const [loggingOut, setLoggingOut] = React.useState(false);
  const [tourOpen, setTourOpen] = React.useState(false);
  const [mobileNoticeOpen, setMobileNoticeOpen] = React.useState(false);
  const accountMenuRef = React.useRef<HTMLDivElement>(null);

  React.useEffect(() => {
    if (!accountMenuOpen) return;
    const handleOutside = (e: MouseEvent) => {
      if (accountMenuRef.current && !accountMenuRef.current.contains(e.target as Node)) {
        setAccountMenuOpen(false);
      }
    };
    document.addEventListener("mousedown", handleOutside);
    return () => document.removeEventListener("mousedown", handleOutside);
  }, [accountMenuOpen]);

  // Toasts
  const [toasts, setToasts] = React.useState<ToastMessage[]>([]);
  const pushToast = React.useCallback(
    (message: string, variant: ToastMessage["variant"] = "success") => {
      const id = `${Date.now()}-${Math.random()}`;
      setToasts((prev) => [...prev, { id, message, variant }]);
      setTimeout(() => {
        setToasts((prev) => prev.filter((t) => t.id !== id));
      }, variant === "error" ? 9000 : 3400);
    },
    []
  );

  const refreshCredentials = React.useCallback(async () => {
    const creds = await fetchCredentialsStatus();
    setCredentials(creds);
    setSelectedModel((prev) => {
      if (creds.llm[prev]?.configured) return prev;
      const firstConfigured = (["gemini", "claude", "gpt"] as LLMProviderId[]).find(
        (id) => creds.llm[id]?.configured
      );
      return firstConfigured || prev;
    });
  }, []);

  const refreshUsage = React.useCallback(async (range: "month" | "all") => {
    const data = await fetchUsageSummary(range);
    setUsage(data);
  }, []);

  React.useEffect(() => {
    let mounted = true;
    async function bootstrap() {
      try {
        const [me, projList, creds, initialUsage] = await Promise.all([
          fetchCurrentUser(),
          listProjects(),
          fetchCredentialsStatus(),
          fetchUsageSummary("month"),
        ]);
        if (!mounted) return;
        setUser(me);
        const initialTheme = me.theme_preference === "dark" ? "dark" : "light";
        setTheme(initialTheme);
        document.documentElement.classList.toggle("dark", initialTheme === "dark");
        window.localStorage.setItem("pm_harness_theme", initialTheme);

        setProjects(projList);
        if (projList.length > 0) setActiveProjectId(projList[0].project_id);
        setCredentials(creds);
        const firstConfigured = (["gemini", "claude", "gpt"] as LLMProviderId[]).find(
          (id) => creds.llm[id]?.configured
        );
        if (firstConfigured) setSelectedModel(firstConfigured);
        setUsage(initialUsage);
        setLoading(false);

        // Auto-launch interactive walkthrough only once for brand-new users
        const tourKey = `specflow_tour_done_${me.user_id}`;
        const isMobile = typeof window !== "undefined" && window.innerWidth < 768;
        const mobileNoticeSeen =
          typeof window !== "undefined" &&
          window.sessionStorage.getItem("specflow_mobile_notice_seen") === "1";

        if (!window.localStorage.getItem(tourKey)) {
          setTimeout(() => {
            if (mounted) setTourOpen(true);
          }, 350);
        } else if (isMobile && !mobileNoticeSeen) {
          setTimeout(() => {
            if (mounted) setMobileNoticeOpen(true);
          }, 300);
        }
      } catch {
        if (mounted) router.replace("/");
      }
    }
    bootstrap();
    return () => {
      mounted = false;
    };
  }, [router]);

  const handleToggleTheme = async () => {
    const next: "light" | "dark" = theme === "light" ? "dark" : "light";
    setTheme(next);
    document.documentElement.classList.toggle("dark", next === "dark");
    window.localStorage.setItem("pm_harness_theme", next);
    try {
      const updated = await updateUserPreferences(next);
      setUser(updated);
    } catch {
      pushToast("Could not persist theme preference", "warn");
    }
  };

  const handleUsageRangeChange = async (range: "month" | "all") => {
    setUsageRange(range);
    try {
      await refreshUsage(range);
    } catch {
      pushToast("Failed to refresh usage metrics", "error");
    }
  };

  const handleLoadSampleProject = async () => {
    setCreatingSample(true);
    try {
      const sample = await createSampleProject();
      setProjects((prev) => [sample, ...prev]);
      setActiveProjectId(sample.project_id);
      setActiveModule("prd");
      pushToast(`Loaded "${sample.name}" across all 4 modules!`);
    } catch {
      pushToast("Failed to load sample project", "error");
    } finally {
      setCreatingSample(false);
    }
  };

  const handleConfirmDeleteProject = async () => {
    if (!deleteTarget) return;
    setDeletingProject(true);
    try {
      await deleteProject(deleteTarget.project_id);
      const remaining = projects.filter((p) => p.project_id !== deleteTarget.project_id);
      setProjects(remaining);
      if (activeProjectId === deleteTarget.project_id) {
        setActiveProjectId(remaining.length > 0 ? remaining[0].project_id : null);
      }
      pushToast(`Deleted project "${deleteTarget.name}"`, "info");
      setDeleteTarget(null);
    } catch {
      pushToast("Failed to delete project", "error");
    } finally {
      setDeletingProject(false);
    }
  };

  const handleCompleteTour = React.useCallback(() => {
    if (user) {
      window.localStorage.setItem(`specflow_tour_done_${user.user_id}`, "1");
    }
    setTourOpen(false);
    if (
      typeof window !== "undefined" &&
      window.innerWidth < 768 &&
      window.sessionStorage.getItem("specflow_mobile_notice_seen") !== "1"
    ) {
      setMobileNoticeOpen(true);
    }
  }, [user]);

  const handleDismissMobileNotice = React.useCallback(() => {
    if (typeof window !== "undefined") {
      window.sessionStorage.setItem("specflow_mobile_notice_seen", "1");
    }
    setMobileNoticeOpen(false);
  }, []);

  const handleConfirmLogout = async () => {
    setLoggingOut(true);
    try {
      await logoutUser();
      router.replace("/");
    } finally {
      setLoggingOut(false);
      setLogoutConfirmOpen(false);
    }
  };

  const activeProject = projects.find((p) => p.project_id === activeProjectId) || null;
  const totalTokens = usage.total_input_tokens + usage.total_output_tokens;
  const initials = (user?.display_name || "PM")
    .split(" ")
    .map((part) => part[0])
    .join("")
    .slice(0, 2)
    .toUpperCase();

  if (loading || !user) {
    return (
      <div className="h-[100dvh] w-screen flex items-center justify-center bg-zinc-50 dark:bg-zinc-950 text-xs text-zinc-500">
        Loading workspace...
      </div>
    );
  }

  return (
    <div className="h-[100dvh] w-screen overflow-hidden flex bg-zinc-50 dark:bg-zinc-950 text-zinc-900 dark:text-zinc-100">
      {/* Mobile Sidebar Backdrop */}
      {mobileSidebarOpen && (
        <div
          onClick={() => setMobileSidebarOpen(false)}
          className="fixed inset-0 bg-black/40 z-30 lg:hidden"
        />
      )}

      {/* LEFT PANEL (Navigation Sidebar) */}
      <aside
        className={`fixed lg:static inset-y-0 left-0 z-40 w-[232px] shrink-0 bg-white dark:bg-zinc-900 border-r border-zinc-200 dark:border-zinc-800 flex flex-col transform transition-transform duration-200 ${
          mobileSidebarOpen ? "translate-x-0" : "-translate-x-full lg:translate-x-0"
        }`}
      >
        {/* Sidebar Top: Brand + Theme Toggle */}
        <div className="h-14 px-4 border-b border-zinc-200 dark:border-zinc-800 flex items-center justify-between shrink-0">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-lg bg-gradient-to-br from-indigo-600 to-violet-600 flex items-center justify-center text-white font-bold text-xs shadow-sm">
              {BRAND_MONOGRAM}
            </div>
            <span className="font-bold text-lg tracking-tight text-zinc-900 dark:text-white">
              {BRAND_NAME}
            </span>
          </div>
          <ThemeToggleButton theme={theme} onToggle={handleToggleTheme} />
        </div>

        {/* Sidebar Middle: Projects List */}
        <div
          data-tour="projects-section"
          className="flex-1 overflow-y-auto p-3 flex flex-col gap-1"
        >
          <div className="flex items-center justify-between px-2 py-1.5">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-zinc-500 dark:text-zinc-400">
              Projects
            </span>
            <button
              type="button"
              onClick={() => {
                setProjectModalMode("create");
                setProjectModalTarget(null);
                setProjectModalOpen(true);
              }}
              className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-medium bg-zinc-100 dark:bg-zinc-800 hover:bg-zinc-200 dark:hover:bg-zinc-700 text-zinc-700 dark:text-zinc-200 transition-colors"
            >
              <Plus className="w-3 h-3" />
              New
            </button>
          </div>

          <div className="space-y-0.5">
            {projects.length === 0 ? (
              <div className="px-2.5 py-4 text-center rounded-xl border border-dashed border-zinc-200 dark:border-zinc-800 text-xs text-zinc-500 space-y-2.5">
                <div>
                  No projects yet. Click <strong>+ New</strong> or explore a pre-built demo:
                </div>
                <button
                  type="button"
                  disabled={creatingSample}
                  onClick={handleLoadSampleProject}
                  className="w-full inline-flex items-center justify-center gap-1.5 px-2.5 py-1.5 rounded-lg text-[11px] font-semibold bg-indigo-600 hover:bg-indigo-700 text-white transition-colors disabled:opacity-50"
                >
                  <Sparkles className="w-3 h-3" />
                  {creatingSample ? "Loading Demo..." : "Load Sample Project"}
                </button>
              </div>
            ) : (
              <>
                {projects.map((p) => {
                  const isActive = p.project_id === activeProjectId;
                  return (
                    <div
                      key={p.project_id}
                      onClick={() => {
                        setActiveProjectId(p.project_id);
                        setMobileSidebarOpen(false);
                      }}
                      className={`group flex items-center justify-between px-2.5 py-2 rounded-lg text-xs cursor-pointer transition-colors ${
                        isActive
                          ? "bg-indigo-50 dark:bg-indigo-500/15 text-indigo-700 dark:text-indigo-300 font-semibold"
                          : "text-zinc-700 dark:text-zinc-300 hover:bg-zinc-100 dark:hover:bg-zinc-800"
                      }`}
                    >
                      <div className="flex items-center gap-2 min-w-0">
                        <span
                          className={`w-1.5 h-1.5 rounded-full shrink-0 ${
                            isActive ? "bg-indigo-500" : "bg-zinc-300 dark:bg-zinc-600"
                          }`}
                        />
                        <span className="truncate">{p.name}</span>
                      </div>
                      <div className="flex items-center gap-0.5 opacity-0 group-hover:opacity-100 transition-opacity shrink-0">
                        <button
                          type="button"
                          title="Rename Project"
                          onClick={(e) => {
                            e.stopPropagation();
                            setProjectModalMode("rename");
                            setProjectModalTarget(p);
                            setProjectModalOpen(true);
                          }}
                          className="p-1 rounded hover:bg-zinc-200 dark:hover:bg-zinc-700 text-zinc-500"
                        >
                          <Pencil className="w-3 h-3" />
                        </button>
                        <button
                          type="button"
                          title="Delete Project"
                          onClick={(e) => {
                            e.stopPropagation();
                            setDeleteTarget(p);
                          }}
                          className="p-1 rounded hover:bg-red-100 dark:hover:bg-red-950/60 text-zinc-400 hover:text-red-600 dark:hover:text-red-400"
                        >
                          <Trash2 className="w-3 h-3" />
                        </button>
                      </div>
                    </div>
                  );
                })}
                <button
                  type="button"
                  disabled={creatingSample}
                  onClick={handleLoadSampleProject}
                  className="mt-2 w-full inline-flex items-center justify-center gap-1.5 px-2.5 py-1.5 rounded-lg text-[11px] font-medium text-indigo-600 dark:text-indigo-400 bg-indigo-50/60 dark:bg-indigo-500/10 hover:bg-indigo-100/70 dark:hover:bg-indigo-500/20 border border-indigo-200/60 dark:border-indigo-500/20 transition-colors disabled:opacity-50"
                >
                  <Sparkles className="w-3 h-3" />
                  {creatingSample ? "Loading Demo..." : "Try Sample Project"}
                </button>
              </>
            )}
          </div>
        </div>

        {/* Sidebar Bottom: Live Usage Card + ChatGPT-style Account Menu */}
        <div className="p-3 border-t border-zinc-200 dark:border-zinc-800 space-y-2.5 shrink-0 bg-zinc-50/60 dark:bg-zinc-900/80">
          {/* BYOK Usage Summary Card */}
          <div className="p-2.5 rounded-xl bg-white dark:bg-zinc-950 border border-zinc-200 dark:border-zinc-800 shadow-sm">
            <div className="flex items-center justify-between mb-2">
              <span className="text-[10px] font-semibold uppercase tracking-wider text-zinc-400">
                BYOK Usage
              </span>
              <div className="inline-flex rounded-md bg-zinc-100 dark:bg-zinc-900 p-0.5 border border-zinc-200 dark:border-zinc-800">
                <button
                  type="button"
                  onClick={() => handleUsageRangeChange("month")}
                  className={`px-1.5 py-0.5 text-[10px] font-medium rounded ${
                    usageRange === "month"
                      ? "bg-white dark:bg-zinc-800 text-zinc-900 dark:text-zinc-100 shadow-sm"
                      : "text-zinc-500 dark:text-zinc-400"
                  }`}
                >
                  This Month
                </button>
                <button
                  type="button"
                  onClick={() => handleUsageRangeChange("all")}
                  className={`px-1.5 py-0.5 text-[10px] font-medium rounded ${
                    usageRange === "all"
                      ? "bg-white dark:bg-zinc-800 text-zinc-900 dark:text-zinc-100 shadow-sm"
                      : "text-zinc-500 dark:text-zinc-400"
                  }`}
                >
                  All Time
                </button>
              </div>
            </div>

            <button
              type="button"
              onClick={() => setUsageModalOpen(true)}
              className="w-full text-left p-2 rounded-lg bg-zinc-50 dark:bg-zinc-900/70 hover:bg-zinc-100 dark:hover:bg-zinc-800/80 border border-zinc-200/70 dark:border-zinc-800 transition-colors"
            >
              <div className="flex items-center justify-between text-xs">
                <span className="text-zinc-500 dark:text-zinc-400">Prompts</span>
                <span className="font-semibold text-zinc-900 dark:text-zinc-100">
                  {usage.total_prompts}
                </span>
              </div>
              <div className="flex items-center justify-between text-xs mt-1">
                <span className="text-zinc-500 dark:text-zinc-400">Tokens (In/Out)</span>
                <span className="font-medium text-zinc-700 dark:text-zinc-300">
                  {formatTokens(totalTokens)}
                </span>
              </div>
              <div className="flex items-center justify-between text-xs mt-1 pt-1 border-t border-zinc-200/70 dark:border-zinc-800">
                <span className="text-zinc-500 dark:text-zinc-400">Est. Spend</span>
                <span className="font-semibold text-emerald-600 dark:text-emerald-400">
                  ${usage.total_cost_usd.toFixed(2)}
                </span>
              </div>
            </button>
          </div>

          {/* ChatGPT-style Clickable Profile Row + Upward Account Popover */}
          <div ref={accountMenuRef} className="relative">
            {accountMenuOpen && (
              <div className="absolute bottom-full left-0 right-0 mb-2 rounded-xl border border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 shadow-xl py-1.5 z-50">
                <div className="px-3 py-2 border-b border-zinc-100 dark:border-zinc-800">
                  <div className="text-xs font-semibold truncate">{user.display_name}</div>
                  <div className="text-[11px] text-zinc-500 truncate">{user.email}</div>
                </div>
                <div className="p-1 space-y-0.5">
                  <button
                    type="button"
                    onClick={() => {
                      setAccountMenuOpen(false);
                      setSettingsTab("keys");
                      setSettingsOpen(true);
                    }}
                    className="w-full flex items-center gap-2.5 px-2.5 py-2 rounded-lg text-xs text-zinc-700 dark:text-zinc-200 hover:bg-zinc-100 dark:hover:bg-zinc-800 transition-colors"
                  >
                    <Settings className="w-3.5 h-3.5 text-zinc-500" />
                    <span>Settings</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setAccountMenuOpen(false);
                      setUsageModalOpen(true);
                    }}
                    className="w-full flex items-center gap-2.5 px-2.5 py-2 rounded-lg text-xs text-zinc-700 dark:text-zinc-200 hover:bg-zinc-100 dark:hover:bg-zinc-800 transition-colors"
                  >
                    <BarChart3 className="w-3.5 h-3.5 text-zinc-500" />
                    <span>Usage &amp; Spend</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      setAccountMenuOpen(false);
                      setTourOpen(true);
                    }}
                    className="w-full flex items-center gap-2.5 px-2.5 py-2 rounded-lg text-xs text-zinc-700 dark:text-zinc-200 hover:bg-zinc-100 dark:hover:bg-zinc-800 transition-colors"
                  >
                    <Compass className="w-3.5 h-3.5 text-zinc-500" />
                    <span>Product Tour</span>
                  </button>
                </div>
                <div className="p-1 border-t border-zinc-100 dark:border-zinc-800">
                  <button
                    type="button"
                    onClick={() => {
                      setAccountMenuOpen(false);
                      setLogoutConfirmOpen(true);
                    }}
                    className="w-full flex items-center gap-2.5 px-2.5 py-2 rounded-lg text-xs font-medium text-red-600 dark:text-red-400 hover:bg-red-50 dark:hover:bg-red-950/40 transition-colors"
                  >
                    <LogOut className="w-3.5 h-3.5" />
                    <span>Log out</span>
                  </button>
                </div>
              </div>
            )}

            <button
              type="button"
              data-tour="account-menu"
              onClick={() => setAccountMenuOpen((o) => !o)}
              className="w-full flex items-center justify-between gap-2 p-2 rounded-xl bg-white dark:bg-zinc-950 hover:bg-zinc-100 dark:hover:bg-zinc-800/80 border border-zinc-200 dark:border-zinc-800 transition-colors text-left"
            >
              <div className="flex items-center gap-2.5 min-w-0">
                <div className="w-7 h-7 rounded-full bg-indigo-600 text-white text-xs font-semibold flex items-center justify-center shrink-0">
                  {initials}
                </div>
                <div className="min-w-0">
                  <div className="text-xs font-semibold truncate">{user.display_name}</div>
                  <div className="text-[10px] text-zinc-500 truncate">{user.email}</div>
                </div>
              </div>
              <ChevronsUpDown className="w-3.5 h-3.5 text-zinc-400 shrink-0" />
            </button>
          </div>
        </div>
      </aside>

      {/* RIGHT PANE (Active Workspace) */}
      <div className="flex-1 flex flex-col min-w-0 h-full overflow-hidden">
        {/* Top Bar: Breadcrumb + 4-Module Toggler (Desktop) + Chat Button (Mobile) */}
        <header className="h-14 px-3 sm:px-4 border-b border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 flex items-center justify-between gap-2 sm:gap-3 shrink-0">
          <div className="flex items-center gap-2 min-w-0">
            <button
              type="button"
              onClick={() => setMobileSidebarOpen(true)}
              aria-label="Open Projects Sidebar"
              className="lg:hidden p-1.5 rounded-lg hover:bg-zinc-100 dark:hover:bg-zinc-800 text-zinc-600 dark:text-zinc-300 shrink-0"
            >
              <Menu className="w-5 h-5" />
            </button>
            <span className="text-xs text-zinc-400 hidden sm:inline">Project /</span>
            <span className="text-sm font-semibold truncate">
              {activeProject ? activeProject.name : "No Project Selected"}
            </span>
          </div>

          {/* Desktop Segmented 4-Tab Module Toggler */}
          <nav
            data-tour="module-tabs"
            className="hidden md:inline-flex items-center p-1 rounded-lg bg-zinc-100 dark:bg-zinc-950 border border-zinc-200 dark:border-zinc-800 overflow-x-auto"
          >
            {(["prd", "mockup", "tasks", "slides"] as ModuleKey[]).map((key) => {
              const isActive = activeModule === key;
              return (
                <button
                  key={key}
                  type="button"
                  onClick={() => setActiveModule(key)}
                  className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-md text-xs font-medium transition-all whitespace-nowrap ${
                    isActive
                      ? "bg-white dark:bg-zinc-800 text-zinc-900 dark:text-white shadow-sm"
                      : "text-zinc-500 dark:text-zinc-400 hover:text-zinc-900 dark:hover:text-zinc-200"
                  }`}
                >
                  <span>{MODULE_META[key].label}</span>
                  {runningByModule[key] && (
                    <span
                      title="Generating in background..."
                      className="w-1.5 h-1.5 rounded-full bg-indigo-500 animate-pulse"
                    />
                  )}
                </button>
              );
            })}
          </nav>

          {/* Mobile Chat Drawer Trigger */}
          <button
            type="button"
            onClick={() => setCopilotOpen((o) => !o)}
            className="md:hidden inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold bg-indigo-600 hover:bg-indigo-700 text-white shadow-sm shrink-0"
          >
            <MessageSquare className="w-3.5 h-3.5" />
            <span>Chat</span>
            {runningByModule[activeModule] && (
              <span className="w-1.5 h-1.5 rounded-full bg-white animate-pulse" />
            )}
          </button>

          <div className="hidden md:block w-24 shrink-0" />
        </header>

        {/* Active Module Workspace Canvas — Keep all 4 mounted so chat & generation persist across tab switches */}
        <main className="flex-1 flex flex-col min-h-0 overflow-hidden">
          <div className={activeModule === "prd" ? "flex-1 flex min-h-0 overflow-hidden" : "hidden"}>
            <PrdModule
              project={activeProject}
              selectedModel={selectedModel}
              llmKeys={credentials.llm}
              pipeline={prdStream.pipeline}
              copilotOpen={copilotOpen}
              onToggleCopilot={() => setCopilotOpen((o) => !o)}
              onOpenCopilot={() => setCopilotOpen(true)}
              onSelectModel={(provider) => {
                setSelectedModel(provider);
                pushToast(`Switched model to ${MODEL_CATALOG[provider].label}`, "info");
              }}
              onRequireKey={(provider) => {
                setKeyModalProvider(provider);
                setKeyModalOpen(true);
              }}
              runStream={prdStream.runStream}
              onUsageRefresh={() => refreshUsage(usageRange)}
              onHandoffToMockup={(prdVersion) => {
                setHandoffPrdVersion(prdVersion);
                setActiveModule("mockup");
                pushToast(`PRD v${prdVersion} pre-selected for Mockup`, "info");
              }}
              onHandoffToTasks={(prdVersion) => {
                setHandoffPrdVersion(prdVersion);
                setActiveModule("tasks");
                pushToast(`PRD v${prdVersion} ready in Task Manager`, "info");
              }}
              onToast={pushToast}
            />
          </div>

          <div className={activeModule === "mockup" ? "flex-1 flex min-h-0 overflow-hidden" : "hidden"}>
            <MockupModule
              project={activeProject}
              initialPrdVersion={handoffPrdVersion}
              selectedModel={selectedModel}
              llmKeys={credentials.llm}
              pipeline={mockupStream.pipeline}
              copilotOpen={copilotOpen}
              onToggleCopilot={() => setCopilotOpen((o) => !o)}
              onSelectModel={(provider) => {
                setSelectedModel(provider);
                pushToast(`Switched model to ${MODEL_CATALOG[provider].label}`, "info");
              }}
              onRequireKey={(provider) => {
                setKeyModalProvider(provider);
                setKeyModalOpen(true);
              }}
              runStream={mockupStream.runStream}
              onUsageRefresh={() => refreshUsage(usageRange)}
              onGoToPrd={() => setActiveModule("prd")}
              onHandoffToTasks={(prdVersion, mockupVersion) => {
                setHandoffPrdVersion(prdVersion);
                setHandoffMockupVersion(mockupVersion);
                setActiveModule("tasks");
                pushToast(
                  `Pre-selected ${prdVersion ? `PRD v${prdVersion} + ` : ""}Mockup v${mockupVersion} in Task Manager`,
                  "info"
                );
              }}
              onToast={pushToast}
            />
          </div>

          <div className={activeModule === "tasks" ? "flex-1 flex min-h-0 overflow-hidden" : "hidden"}>
            <TasksModule
              project={activeProject}
              initialPrdVersion={handoffPrdVersion}
              initialMockupVersion={handoffMockupVersion}
              selectedModel={selectedModel}
              llmKeys={credentials.llm}
              jiraStatus={credentials.jira}
              pipeline={tasksStream.pipeline}
              copilotOpen={copilotOpen}
              onToggleCopilot={() => setCopilotOpen((o) => !o)}
              onSelectModel={(provider) => {
                setSelectedModel(provider);
                pushToast(`Switched model to ${MODEL_CATALOG[provider].label}`, "info");
              }}
              onRequireKey={(provider) => {
                setKeyModalProvider(provider);
                setKeyModalOpen(true);
              }}
              onOpenJiraSettings={() => {
                setSettingsTab("jira");
                setSettingsOpen(true);
              }}
              onCredentialsUpdated={refreshCredentials}
              runStream={tasksStream.runStream}
              onUsageRefresh={() => refreshUsage(usageRange)}
              onGoToPrd={() => setActiveModule("prd")}
              onToast={pushToast}
            />
          </div>

          <div className={activeModule === "slides" ? "flex-1 flex min-h-0 overflow-hidden" : "hidden"}>
            <SlidesModule
              project={activeProject}
              selectedModel={selectedModel}
              llmKeys={credentials.llm}
              pipeline={slidesStream.pipeline}
              copilotOpen={copilotOpen}
              onToggleCopilot={() => setCopilotOpen((o) => !o)}
              onSelectModel={(provider) => {
                setSelectedModel(provider);
                pushToast(`Switched model to ${MODEL_CATALOG[provider].label}`, "info");
              }}
              onRequireKey={(provider) => {
                setKeyModalProvider(provider);
                setKeyModalOpen(true);
              }}
              runStream={slidesStream.runStream}
              onUsageRefresh={() => refreshUsage(usageRange)}
              onGoToPrd={() => setActiveModule("prd")}
              onToast={pushToast}
            />
          </div>
        </main>

        {/* Mobile Bottom Navigation Bar */}
        <nav
          aria-label="Mobile Module Navigation"
          className="md:hidden shrink-0 border-t border-zinc-200 dark:border-zinc-800 bg-white dark:bg-zinc-900 grid grid-cols-4 px-1 py-1.5"
        >
          {(
            [
              { key: "prd" as ModuleKey, label: "PRD", Icon: FileText },
              { key: "mockup" as ModuleKey, label: "Mockup", Icon: LayoutGrid },
              { key: "tasks" as ModuleKey, label: "Tasks", Icon: ListTodo },
              { key: "slides" as ModuleKey, label: "Slides", Icon: Presentation },
            ] as const
          ).map(({ key, label, Icon }) => {
            const isActive = activeModule === key;
            return (
              <button
                key={key}
                type="button"
                onClick={() => setActiveModule(key)}
                className={`relative flex flex-col items-center justify-center gap-0.5 py-1.5 rounded-lg text-[11px] font-medium transition-colors ${
                  isActive
                    ? "text-indigo-600 dark:text-indigo-400 bg-indigo-50/70 dark:bg-indigo-500/10"
                    : "text-zinc-500 dark:text-zinc-400"
                }`}
              >
                <Icon className="w-4 h-4" />
                <span>{label}</span>
                {runningByModule[key] && (
                  <span className="absolute top-1 right-4 w-1.5 h-1.5 rounded-full bg-indigo-500 animate-pulse" />
                )}
              </button>
            );
          })}
        </nav>
      </div>

      {/* Modals */}
      <ByokKeyModal
        providerId={keyModalProvider}
        open={keyModalOpen}
        onOpenChange={setKeyModalOpen}
        onSaved={async (saved) => {
          await refreshCredentials();
          setSelectedModel(saved.provider);
          pushToast(`${MODEL_CATALOG[saved.provider].providerName} key encrypted & saved`);
        }}
      />

      <SettingsModal
        open={settingsOpen}
        activeTab={settingsTab}
        onTabChange={setSettingsTab}
        onOpenChange={setSettingsOpen}
        credentials={credentials}
        user={user}
        theme={theme}
        onToggleTheme={handleToggleTheme}
        onOpenKeyModal={(provider) => {
          setKeyModalProvider(provider);
          setKeyModalOpen(true);
        }}
        onCredentialsChanged={refreshCredentials}
        onToast={pushToast}
      />

      <UsageBreakdownModal
        open={usageModalOpen}
        onOpenChange={setUsageModalOpen}
        usage={usage}
      />

      <ProjectModal
        mode={projectModalMode}
        targetProject={projectModalTarget}
        open={projectModalOpen}
        onOpenChange={setProjectModalOpen}
        onSaved={(saved) => {
          if (projectModalMode === "create") {
            setProjects((prev) => [saved, ...prev]);
            setActiveProjectId(saved.project_id);
            setActiveModule("prd");
            pushToast(`Created project "${saved.name}"`);
          } else {
            setProjects((prev) =>
              prev.map((p) => (p.project_id === saved.project_id ? saved : p))
            );
            pushToast("Project renamed");
          }
        }}
      />

      {/* Delete Project Confirmation Dialog */}
      <Dialog open={Boolean(deleteTarget)} onOpenChange={(o) => !o && setDeleteTarget(null)}>
        <DialogContent className="max-w-sm">
          <DialogHeader>
            <DialogTitle>Delete &ldquo;{deleteTarget?.name}&rdquo;?</DialogTitle>
            <DialogDescription>
              This permanently removes this project and all of its PRDs, mockups, task batches, and
              presentations. This action cannot be undone.
            </DialogDescription>
          </DialogHeader>
          <div className="flex justify-end gap-2 pt-2">
            <Button
              type="button"
              variant="ghost"
              disabled={deletingProject}
              onClick={() => setDeleteTarget(null)}
            >
              Cancel
            </Button>
            <Button
              type="button"
              variant="destructive"
              disabled={deletingProject}
              onClick={handleConfirmDeleteProject}
            >
              {deletingProject ? "Deleting..." : "Delete Project"}
            </Button>
          </div>
        </DialogContent>
      </Dialog>

      {/* ChatGPT-style Log Out Confirmation Dialog */}
      <Dialog open={logoutConfirmOpen} onOpenChange={setLogoutConfirmOpen}>
        <DialogContent className="max-w-sm">
          <DialogHeader>
            <DialogTitle>Log out of {BRAND_NAME}?</DialogTitle>
            <DialogDescription>
              You are signed in as <strong>{user.email}</strong>. Your projects and encrypted keys
              remain safely saved for when you sign back in.
            </DialogDescription>
          </DialogHeader>
          <div className="flex justify-end gap-2 pt-2">
            <Button
              type="button"
              variant="ghost"
              disabled={loggingOut}
              onClick={() => setLogoutConfirmOpen(false)}
            >
              Cancel
            </Button>
            <Button
              type="button"
              variant="destructive"
              disabled={loggingOut}
              onClick={handleConfirmLogout}
            >
              {loggingOut ? "Logging out..." : "Log out"}
            </Button>
          </div>
        </DialogContent>
      </Dialog>

      {/* Mobile View Notice Popup */}
      <Dialog
        open={mobileNoticeOpen}
        onOpenChange={(o) => {
          if (!o) handleDismissMobileNotice();
        }}
      >
        <DialogContent className="max-w-sm">
          <DialogHeader>
            <div className="flex items-center gap-2.5 mb-1">
              <div className="w-8 h-8 rounded-lg bg-amber-50 dark:bg-amber-500/15 text-amber-600 dark:text-amber-400 flex items-center justify-center shrink-0">
                <Monitor className="w-4 h-4" />
              </div>
              <DialogTitle>Best Experienced on Desktop</DialogTitle>
            </div>
            <DialogDescription className="pt-1 leading-relaxed">
              You&apos;re using <strong>{BRAND_NAME}</strong> on mobile. A few things might look
              tight or break in mobile view — for the best experience, switch to desktop web view.
            </DialogDescription>
          </DialogHeader>
          <div className="flex justify-end pt-2">
            <Button type="button" onClick={handleDismissMobileNotice}>
              Continue on Mobile
            </Button>
          </div>
        </DialogContent>
      </Dialog>

      <OnboardingTour
        open={tourOpen}
        hasAnyApiKey={Boolean(
          credentials.llm.gemini.configured ||
            credentials.llm.claude.configured ||
            credentials.llm.gpt.configured
        )}
        onComplete={handleCompleteTour}
        onOpenSettings={() => {
          setSettingsTab("keys");
          setSettingsOpen(true);
        }}
      />

      <ToastStack
        toasts={toasts}
        onDismiss={(id) => setToasts((prev) => prev.filter((t) => t.id !== id))}
      />
    </div>
  );
}
