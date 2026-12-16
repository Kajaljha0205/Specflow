"use client";

import * as React from "react";
import { getStoredSessionToken } from "@/lib/api-client";

export type AgentStepState = "idle" | "active" | "done" | "warning";

export interface AgentPipelineState {
  visible: boolean;
  running: boolean;
  orchestrator: AgentStepState;
  worker: AgentStepState;
  validation: AgentStepState;
  modelLabel: string;
  retryCount: number;
  maxRetries: number;
  validationMessage: string;
}

export const INITIAL_PIPELINE_STATE: AgentPipelineState = {
  visible: false,
  running: false,
  orchestrator: "idle",
  worker: "idle",
  validation: "idle",
  modelLabel: "",
  retryCount: 0,
  maxRetries: 2,
  validationMessage: "Checking schema & rules",
};

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export function useAgentStream() {
  const [pipeline, setPipeline] = React.useState<AgentPipelineState>(INITIAL_PIPELINE_STATE);

  const runStream = React.useCallback(
    async <TComplete,>(
      path: string,
      body: Record<string, unknown>,
      callbacks: {
        onComplete: (payload: TComplete) => void;
        onChatReply?: (message: string) => void;
        onError: (message: string) => void;
      }
    ) => {
      setPipeline({
        visible: true,
        running: true,
        orchestrator: "active",
        worker: "idle",
        validation: "idle",
        modelLabel: "",
        retryCount: 0,
        maxRetries: 2,
        validationMessage: "Checking schema & rules",
      });

      try {
        const headers: Record<string, string> = { "Content-Type": "application/json" };
        const token = getStoredSessionToken();
        if (token) headers["Authorization"] = `Bearer ${token}`;

        const resp = await fetch(`${API_BASE_URL}${path}`, {
          method: "POST",
          headers,
          credentials: "include",
          body: JSON.stringify(body),
        });

        if (!resp.ok) {
          let detail = `Generation failed (${resp.status})`;
          try {
            const errJson = (await resp.json()) as { detail?: string; title?: string };
            detail = errJson.detail || errJson.title || detail;
          } catch {
            // ignore non-json
          }
          setPipeline((p) => ({ ...p, running: false, visible: false }));
          callbacks.onError(detail);
          return;
        }

        const reader = resp.body?.getReader();
        if (!reader) {
          setPipeline((p) => ({ ...p, running: false, visible: false }));
          callbacks.onError("Streaming response unavailable.");
          return;
        }

        const decoder = new TextDecoder();
        let buffer = "";

        while (true) {
          const { done, value } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });

          const chunks = buffer.split("\n\n");
          buffer = chunks.pop() || "";

          for (const chunk of chunks) {
            let eventName = "message";
            let dataStr = "";
            for (const line of chunk.split("\n")) {
              if (line.startsWith("event:")) eventName = line.slice(6).trim();
              else if (line.startsWith("data:")) dataStr += line.slice(5).trim();
            }
            if (!dataStr) continue;
            const parsed = JSON.parse(dataStr) as Record<string, unknown>;

            if (eventName === "stage") {
              const stage = String(parsed.stage || "");
              const status = String(parsed.status || "active");
              const modelLabel = String(parsed.model_label || "");
              const retryCount = Number(parsed.retry_count || 0);
              const maxRetries = Number(parsed.max_retries || 2);
              const msg = String(parsed.message || "");

              setPipeline((prev) => {
                if (stage === "orchestrator") {
                  return {
                    ...prev,
                    orchestrator: "active",
                    worker: "idle",
                    validation: "idle",
                    modelLabel: modelLabel || prev.modelLabel,
                    retryCount,
                    maxRetries,
                  };
                }
                if (stage === "worker") {
                  return {
                    ...prev,
                    orchestrator: "done",
                    worker: "active",
                    validation: "idle",
                    modelLabel: modelLabel || prev.modelLabel,
                    retryCount,
                    maxRetries,
                  };
                }
                if (stage === "validation") {
                  return {
                    ...prev,
                    orchestrator: "done",
                    worker: "done",
                    validation: status === "done" ? "done" : status === "warning" ? "warning" : "active",
                    modelLabel: modelLabel || prev.modelLabel,
                    retryCount,
                    maxRetries,
                    validationMessage: msg || prev.validationMessage,
                  };
                }
                return prev;
              });
            } else if (eventName === "retry") {
              const retryCount = Number(parsed.retry_count || 1);
              const maxRetries = Number(parsed.max_retries || 2);
              setPipeline((prev) => ({
                ...prev,
                orchestrator: "active",
                worker: "idle",
                validation: "idle",
                retryCount,
                maxRetries,
                validationMessage: `Retry ${retryCount}/${maxRetries} — fixing validation feedback`,
              }));
            } else if (eventName === "chat_reply") {
              setPipeline((prev) => ({ ...prev, running: false, visible: false }));
              callbacks.onChatReply?.(String(parsed.message || ""));
            } else if (eventName === "complete") {
              setPipeline((prev) => ({ ...prev, running: false }));
              callbacks.onComplete(parsed as TComplete);
              setTimeout(() => {
                setPipeline((prev) => (prev.running ? prev : { ...prev, visible: false }));
              }, 1400);
            } else if (eventName === "error") {
              setPipeline((prev) => ({ ...prev, running: false, visible: false }));
              callbacks.onError(String(parsed.detail || "Agent pipeline failed."));
            }
          }
        }
      } catch (err) {
        setPipeline((prev) => ({ ...prev, running: false, visible: false }));
        callbacks.onError(err instanceof Error ? err.message : "Network error during generation.");
      }
    },
    []
  );

  return { pipeline, runStream };
}
