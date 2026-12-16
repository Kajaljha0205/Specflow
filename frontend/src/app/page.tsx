"use client";

import * as React from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { ThemeToggleButton, useTheme } from "@/components/theme-toggle";
import { ToastMessage, ToastStack } from "@/components/ui/toast";
import { BRAND_MONOGRAM, BRAND_NAME } from "@/lib/brand";
import {
  devLogin,
  fetchAuthConfig,
  fetchCurrentUser,
  getGoogleLoginUrl,
} from "@/lib/api-client";

const WORKFLOW_CARDS = [
  {
    step: "01 • PRD",
    badgeCls: "bg-zinc-100 dark:bg-zinc-800 text-zinc-700 dark:text-zinc-300",
    title: "Structured PRDs",
    desc: "Draft and refine PRDs through chat with automatic version history. Export to Google Docs, Word, or PDF in one click.",
  },
  {
    step: "02 • Mockup",
    badgeCls: "bg-indigo-50 dark:bg-indigo-500/15 text-indigo-700 dark:text-indigo-300",
    title: "UI Mockups",
    desc: "Turn your PRD into clickable, multi-screen prototypes you can preview right in the app and share as images or code.",
  },
  {
    step: "03 • Tasks",
    badgeCls: "bg-emerald-50 dark:bg-emerald-500/15 text-emerald-700 dark:text-emerald-300",
    title: "Task Manager",
    desc: "Automatically break your PRD and mockups into ready-to-build Epics, Stories, and Tasks. Export to Excel or sync straight to Jira.",
  },
  {
    step: "04 • Slides",
    badgeCls: "bg-amber-50 dark:bg-amber-500/15 text-amber-700 dark:text-amber-300",
    title: "Leadership Decks",
    desc: "Generate stakeholder-ready decks and polish them with chat. Export directly to PowerPoint or Google Slides.",
  },
];

function GoogleGIcon() {
  return (
    <svg className="w-5 h-5" viewBox="0 0 24 24" aria-hidden="true">
      <path
        fill="#4285F4"
        d="M23.745 12.27c0-.79-.07-1.54-.19-2.27h-11.3v4.51h6.47c-.29 1.48-1.14 2.73-2.4 3.58v3h3.86c2.26-2.09 3.56-5.17 3.56-8.82z"
      />
      <path
        fill="#34A853"
        d="M12.255 24c3.24 0 5.95-1.08 7.93-2.91l-3.86-3c-1.08.72-2.45 1.16-4.07 1.16-3.13 0-5.78-2.11-6.73-4.96h-3.98v3.09C3.515 21.3 7.565 24 12.255 24z"
      />
      <path
        fill="#FBBC05"
        d="M5.525 14.29c-.25-.72-.38-1.49-.38-2.29s.14-1.57.38-2.29V6.62h-3.98a11.86 11.86 0 0 0 0 10.76l3.98-3.09z"
      />
      <path
        fill="#EA4335"
        d="M12.255 4.75c1.77 0 3.35.61 4.6 1.8l3.42-3.42C18.205 1.19 15.495 0 12.255 0c-4.69 0-8.74 2.7-10.71 6.62l3.98 3.09c.95-2.85 3.6-4.96 6.73-4.96z"
      />
    </svg>
  );
}

function LandingContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const { theme, toggleTheme } = useTheme();

  const [isSigningIn, setIsSigningIn] = React.useState(false);
  const [devBypassAvailable, setDevBypassAvailable] = React.useState(false);
  const [googleConfigured, setGoogleConfigured] = React.useState(true);
  const [toasts, setToasts] = React.useState<ToastMessage[]>([]);

  const pushToast = React.useCallback((message: string, variant: ToastMessage["variant"] = "info") => {
    const id = `${Date.now()}-${Math.random()}`;
    setToasts((prev) => [...prev, { id, message, variant }]);
    setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 4000);
  }, []);

  React.useEffect(() => {
    const authError = searchParams.get("auth_error");
    if (authError) {
      pushToast(`Google sign-in was cancelled or failed (${authError}). Please try again.`, "error");
    }
  }, [searchParams, pushToast]);

  React.useEffect(() => {
    let active = true;
    fetchCurrentUser()
      .then(() => {
        if (active) router.replace("/workspace");
      })
      .catch(() => {
        // Not signed in — remain on Landing Page
      });

    fetchAuthConfig()
      .then((cfg) => {
        if (!active) return;
        setGoogleConfigured(cfg.google_oauth_configured);
        setDevBypassAvailable(cfg.dev_auth_bypass_enabled);
      })
      .catch(() => {
        // Backend offline during static preview
      });

    return () => {
      active = false;
    };
  }, [router]);

  const handleGoogleSignIn = async () => {
    setIsSigningIn(true);
    if (!googleConfigured && devBypassAvailable) {
      try {
        await devLogin();
        router.push("/workspace");
        return;
      } catch {
        setIsSigningIn(false);
        pushToast("Unable to start local dev session. Check that the backend is running.", "error");
        return;
      }
    }
    window.location.href = getGoogleLoginUrl();
  };

  return (
    <div className="min-h-screen flex flex-col justify-between bg-zinc-50 dark:bg-zinc-950 text-zinc-900 dark:text-zinc-100">
      {/* Sticky Top Nav */}
      <header className="w-full border-b border-zinc-200/80 dark:border-zinc-800/80 bg-white/80 dark:bg-zinc-950/80 backdrop-blur-md sticky top-0 z-20">
        <div className="max-w-6xl mx-auto px-4 sm:px-6 h-16 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-indigo-600 to-violet-600 flex items-center justify-center text-white font-bold text-sm shadow-sm">
              {BRAND_MONOGRAM}
            </div>
            <span className="font-bold tracking-tight text-xl sm:text-2xl text-zinc-900 dark:text-white">
              {BRAND_NAME}
            </span>
            <span className="hidden sm:inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-medium bg-indigo-50 text-indigo-700 dark:bg-indigo-500/10 dark:text-indigo-300 border border-indigo-200/60 dark:border-indigo-500/20">
              Beta
            </span>
          </div>
          <div className="flex items-center gap-3">
            <ThemeToggleButton theme={theme} onToggle={toggleTheme} />
            <button
              type="button"
              disabled={isSigningIn}
              onClick={handleGoogleSignIn}
              className="px-3.5 py-2 rounded-lg bg-zinc-900 dark:bg-white text-white dark:text-zinc-900 text-xs font-medium hover:opacity-90 transition-opacity shadow-sm disabled:opacity-50"
            >
              {isSigningIn ? "Signing in..." : "Sign in"}
            </button>
          </div>
        </div>
      </header>

      {/* Hero Content */}
      <main className="max-w-5xl mx-auto px-4 sm:px-6 py-14 sm:py-20 text-center">
        <h1 className="text-4xl sm:text-5xl md:text-6xl font-bold tracking-tight text-zinc-900 dark:text-white leading-[1.1] max-w-3xl mx-auto">
          <span className="bg-gradient-to-r from-indigo-600 to-violet-500 dark:from-indigo-400 dark:to-violet-400 bg-clip-text text-transparent">
            {BRAND_NAME}:
          </span>{" "}
          From raw product idea to PRDs, live mockups, Jira &amp; decks.
        </h1>

        <p className="mt-5 text-base sm:text-lg text-zinc-600 dark:text-zinc-400 max-w-2xl mx-auto leading-relaxed">
          An AI-powered workspace for Product Managers. Draft versioned PRDs, generate interactive
          multi-screen UI mockups, convert specs into structured Jira Cloud tasks, and build
          executive presentations—powered by your own Gemini, Claude, or GPT API keys.
        </p>

        {/* Primary Google OAuth CTA */}
        <div className="mt-9 flex flex-col sm:flex-row items-center justify-center gap-3">
          <button
            type="button"
            disabled={isSigningIn}
            onClick={handleGoogleSignIn}
            className="w-full sm:w-auto inline-flex items-center justify-center gap-3 px-6 py-3.5 rounded-xl bg-white dark:bg-zinc-900 text-zinc-900 dark:text-white font-medium text-sm border border-zinc-300 dark:border-zinc-700 hover:bg-zinc-50 dark:hover:bg-zinc-800/80 shadow-sm hover:shadow transition-all disabled:opacity-60"
          >
            <GoogleGIcon />
            {isSigningIn ? "Redirecting to Google..." : "Sign in with Google"}
          </button>
        </div>

        {/* 4-Step Workflow Preview Cards */}
        <div className="mt-14 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 text-left">
          {WORKFLOW_CARDS.map((card) => (
            <div
              key={card.step}
              className="p-5 rounded-xl bg-white dark:bg-zinc-900/70 border border-zinc-200 dark:border-zinc-800 shadow-sm"
            >
              <div className="flex items-center mb-3">
                <span className={`text-xs font-semibold px-2 py-0.5 rounded-md ${card.badgeCls}`}>
                  {card.step}
                </span>
              </div>
              <h3 className="font-semibold text-sm text-zinc-900 dark:text-zinc-100">
                {card.title}
              </h3>
              <p className="mt-1.5 text-xs text-zinc-500 dark:text-zinc-400 leading-relaxed">
                {card.desc}
              </p>
            </div>
          ))}
        </div>
      </main>

      {/* Footer */}
      <footer className="border-t border-zinc-200/80 dark:border-zinc-800/80 py-5 text-center text-xs text-zinc-500">
        {BRAND_NAME} • AI Workspace for Product Managers • Your API keys stay encrypted and private
      </footer>

      <ToastStack
        toasts={toasts}
        onDismiss={(id) => setToasts((prev) => prev.filter((t) => t.id !== id))}
      />
    </div>
  );
}

export default function LandingPage() {
  return (
    <React.Suspense fallback={<div className="min-h-screen bg-zinc-50 dark:bg-zinc-950" />}>
      <LandingContent />
    </React.Suspense>
  );
}
