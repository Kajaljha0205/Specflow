"use client";

import * as React from "react";
import { ArrowLeft, ArrowRight, CheckCircle2, KeyRound, Sparkles, X } from "lucide-react";
import { BRAND_NAME } from "@/lib/brand";

export interface TourStep {
  id: string;
  target?: string; // matches [data-tour="<target>"]
  title: string;
  description: string;
  tip?: string;
}

const TOUR_STEPS: TourStep[] = [
  {
    id: "welcome",
    title: `Welcome to ${BRAND_NAME}`,
    description:
      "Turn a rough product idea into a structured PRD, clickable UI mockups, ready-to-build Jira tasks, and a stakeholder deck — all in one workspace.",
    tip: "This 30-second tour walks you through the 4 key areas. You can skip anytime.",
  },
  {
    id: "projects",
    target: "projects-section",
    title: "1. Start or Explore a Project",
    description:
      "Create a new project for your feature, or click Try Sample Project to explore a pre-built Checkout Flow example across all 4 modules right away.",
  },
  {
    id: "modules",
    target: "module-tabs",
    title: "2. Move Across the 4 PM Modules",
    description:
      "Switch seamlessly between PRD, Mockup, Task Manager, and Presentation. Each module carries context forward from the previous step.",
  },
  {
    id: "copilot",
    target: "copilot-toggle",
    title: "3. Side-by-Side Chat & Quality Checks",
    description:
      "Use the right panel to draft and iterate via Chat, and inspect automated quality checks in the Validation tab — without ever blocking your canvas.",
  },
  {
    id: "settings",
    target: "account-menu",
    title: "4. Add Your AI Key & Preferences",
    description:
      "Click your profile menu to open Settings and connect your Gemini, Claude, or GPT API key (plus optional Jira Cloud). Your keys stay encrypted and private.",
  },
];

interface OnboardingTourProps {
  open: boolean;
  hasAnyApiKey: boolean;
  onComplete: () => void;
  onOpenSettings: () => void;
}

interface TargetRect {
  top: number;
  left: number;
  width: number;
  height: number;
}

export function OnboardingTour({
  open,
  hasAnyApiKey,
  onComplete,
  onOpenSettings,
}: OnboardingTourProps) {
  const [stepIndex, setStepIndex] = React.useState(0);
  const [rect, setRect] = React.useState<TargetRect | null>(null);

  const step = TOUR_STEPS[stepIndex];
  const isFirst = stepIndex === 0;
  const isLast = stepIndex === TOUR_STEPS.length - 1;

  // Reset to step 0 whenever reopened
  React.useEffect(() => {
    if (open) setStepIndex(0);
  }, [open]);

  // Measure target element bounding box (desktop spotlight only; centered modal on mobile)
  React.useEffect(() => {
    if (!open) return;

    const measure = () => {
      if (typeof window === "undefined" || window.innerWidth < 768) {
        setRect(null);
        return;
      }
      if (!step.target) {
        setRect(null);
        return;
      }
      const el = document.querySelector<HTMLElement>(`[data-tour="${step.target}"]`);
      if (!el) {
        setRect(null);
        return;
      }
      const r = el.getBoundingClientRect();
      const isOnScreen =
        r.width > 0 &&
        r.height > 0 &&
        r.right > 0 &&
        r.left < window.innerWidth &&
        r.bottom > 0 &&
        r.top < window.innerHeight;
      if (!isOnScreen) {
        setRect(null);
        return;
      }
      const pad = 6;
      setRect({
        top: Math.max(4, r.top - pad),
        left: Math.max(4, r.left - pad),
        width: r.width + pad * 2,
        height: r.height + pad * 2,
      });
    };

    measure();
    window.addEventListener("resize", measure);
    window.addEventListener("scroll", measure, true);
    return () => {
      window.removeEventListener("resize", measure);
      window.removeEventListener("scroll", measure, true);
    };
  }, [open, step]);

  // Keyboard navigation
  React.useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        onComplete();
      } else if (e.key === "ArrowRight" || e.key === "Enter") {
        e.preventDefault();
        if (isLast) onComplete();
        else setStepIndex((i) => Math.min(TOUR_STEPS.length - 1, i + 1));
      } else if (e.key === "ArrowLeft") {
        e.preventDefault();
        setStepIndex((i) => Math.max(0, i - 1));
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, isLast, onComplete]);

  if (!open) return null;

  // Compute smart popover coordinates relative to highlighted rect
  const getPopoverStyle = (): React.CSSProperties => {
    if (!rect || typeof window === "undefined") {
      return {
        top: "50%",
        left: "50%",
        transform: "translate(-50%, -50%)",
      };
    }

    const cardWidth = 352;
    const cardHeight = 230;
    const gap = 16;
    const vw = window.innerWidth;
    const vh = window.innerHeight;

    // Prefer right of sidebar elements
    if (rect.left < 280 && rect.left + rect.width + gap + cardWidth < vw - 16) {
      const top = Math.min(Math.max(16, rect.top), vh - cardHeight - 16);
      return {
        top,
        left: rect.left + rect.width + gap,
      };
    }

    // Prefer below top-bar elements
    if (rect.top + rect.height + gap + cardHeight < vh - 16) {
      const centeredLeft = rect.left + rect.width / 2 - cardWidth / 2;
      const left = Math.min(Math.max(16, centeredLeft), vw - cardWidth - 16);
      return {
        top: rect.top + rect.height + gap,
        left,
      };
    }

    // Fallback: above target
    const centeredLeft = rect.left + rect.width / 2 - cardWidth / 2;
    const left = Math.min(Math.max(16, centeredLeft), vw - cardWidth - 16);
    return {
      top: Math.max(16, rect.top - cardHeight - gap),
      left,
    };
  };

  return (
    <div
      className="fixed inset-0 z-[100]"
      role="dialog"
      aria-modal="true"
      aria-label="Workspace Walkthrough"
    >
      {/* Backdrop */}
      {!rect ? (
        <div
          className="fixed inset-0 bg-black/55 backdrop-blur-[2px] transition-opacity"
          onClick={onComplete}
        />
      ) : (
        <>
          {/* Clickable dimmer layer */}
          <div className="fixed inset-0" onClick={onComplete} />
          {/* Spotlight cutout using huge box-shadow */}
          <div
            className="fixed rounded-xl ring-2 ring-indigo-500 dark:ring-indigo-400 pointer-events-none transition-all duration-300 ease-out"
            style={{
              top: rect.top,
              left: rect.left,
              width: rect.width,
              height: rect.height,
              boxShadow: "0 0 0 9999px rgba(9, 9, 11, 0.62)",
            }}
          />
        </>
      )}

      {/* Popover Card */}
      <div
        style={getPopoverStyle()}
        className="fixed z-[101] w-[352px] max-w-[calc(100vw-32px)] max-h-[85dvh] overflow-y-auto rounded-2xl bg-white dark:bg-zinc-900 border border-zinc-200 dark:border-zinc-700 shadow-2xl p-5 transition-all duration-300 ease-out"
      >
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-2">
            <div className="w-7 h-7 rounded-lg bg-indigo-50 dark:bg-indigo-500/15 text-indigo-600 dark:text-indigo-400 flex items-center justify-center shrink-0">
              {isLast ? <CheckCircle2 className="w-4 h-4" /> : <Sparkles className="w-4 h-4" />}
            </div>
            <span className="text-[11px] font-semibold uppercase tracking-wider text-indigo-600 dark:text-indigo-400">
              Step {stepIndex + 1} of {TOUR_STEPS.length}
            </span>
          </div>
          <button
            type="button"
            onClick={onComplete}
            aria-label="Skip walkthrough"
            className="p-1 rounded-md text-zinc-400 hover:text-zinc-600 dark:hover:text-zinc-200 hover:bg-zinc-100 dark:hover:bg-zinc-800 transition-colors"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <h3 className="mt-3 text-base font-bold text-zinc-900 dark:text-white tracking-tight">
          {step.title}
        </h3>
        <p className="mt-1.5 text-xs leading-relaxed text-zinc-600 dark:text-zinc-300">
          {step.description}
        </p>

        {step.tip && (
          <p className="mt-2.5 text-[11px] text-zinc-500 dark:text-zinc-400 bg-zinc-50 dark:bg-zinc-950/70 border border-zinc-200/80 dark:border-zinc-800 rounded-lg px-2.5 py-2">
            {step.tip}
          </p>
        )}

        {/* Progress dots */}
        <div className="mt-4 flex items-center gap-1.5">
          {TOUR_STEPS.map((s, idx) => (
            <button
              key={s.id}
              type="button"
              aria-label={`Go to step ${idx + 1}`}
              onClick={() => setStepIndex(idx)}
              className={`h-1.5 rounded-full transition-all ${
                idx === stepIndex
                  ? "w-5 bg-indigo-600 dark:bg-indigo-400"
                  : "w-1.5 bg-zinc-200 dark:bg-zinc-700 hover:bg-zinc-300 dark:hover:bg-zinc-600"
              }`}
            />
          ))}
        </div>

        {/* Footer Actions */}
        <div className="mt-4 pt-3 border-t border-zinc-100 dark:border-zinc-800 flex items-center justify-between gap-2">
          <button
            type="button"
            onClick={onComplete}
            className="text-xs font-medium text-zinc-500 hover:text-zinc-800 dark:hover:text-zinc-200 transition-colors"
          >
            Skip tour
          </button>

          <div className="flex items-center gap-2">
            {!isFirst && (
              <button
                type="button"
                onClick={() => setStepIndex((i) => Math.max(0, i - 1))}
                className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-xs font-medium border border-zinc-200 dark:border-zinc-700 text-zinc-700 dark:text-zinc-200 hover:bg-zinc-100 dark:hover:bg-zinc-800 transition-colors"
              >
                <ArrowLeft className="w-3.5 h-3.5" />
                Back
              </button>
            )}

            {isLast ? (
              <>
                {!hasAnyApiKey && (
                  <button
                    type="button"
                    onClick={() => {
                      onComplete();
                      onOpenSettings();
                    }}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold bg-indigo-600 hover:bg-indigo-700 text-white shadow-sm transition-colors"
                  >
                    <KeyRound className="w-3.5 h-3.5" />
                    Add API Key
                  </button>
                )}
                <button
                  type="button"
                  onClick={onComplete}
                  className={`inline-flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs font-semibold transition-colors ${
                    hasAnyApiKey
                      ? "bg-indigo-600 hover:bg-indigo-700 text-white shadow-sm"
                      : "border border-zinc-200 dark:border-zinc-700 text-zinc-700 dark:text-zinc-200 hover:bg-zinc-100 dark:hover:bg-zinc-800"
                  }`}
                >
                  Done
                </button>
              </>
            ) : (
              <button
                type="button"
                onClick={() => setStepIndex((i) => Math.min(TOUR_STEPS.length - 1, i + 1))}
                className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs font-semibold bg-indigo-600 hover:bg-indigo-700 text-white shadow-sm transition-colors"
              >
                Next
                <ArrowRight className="w-3.5 h-3.5" />
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
