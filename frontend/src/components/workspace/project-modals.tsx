"use client";

import * as React from "react";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { type ProjectItem, createProject, renameProject } from "@/lib/api-client";

export function ProjectModal({
  mode,
  targetProject,
  open,
  onOpenChange,
  onSaved,
}: {
  mode: "create" | "rename";
  targetProject: ProjectItem | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onSaved: (project: ProjectItem) => void;
}) {
  const [name, setName] = React.useState("");
  const [error, setError] = React.useState<string | null>(null);
  const [saving, setSaving] = React.useState(false);

  React.useEffect(() => {
    if (open) {
      setName(mode === "rename" && targetProject ? targetProject.name : "");
      setError(null);
    }
  }, [open, mode, targetProject]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = name.trim();
    if (!trimmed) {
      setError("Please enter a project name.");
      return;
    }
    setSaving(true);
    setError(null);
    try {
      const saved =
        mode === "create"
          ? await createProject(trimmed)
          : await renameProject(targetProject!.project_id, trimmed);
      onSaved(saved);
      onOpenChange(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save project.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{mode === "create" ? "Create New Project" : "Rename Project"}</DialogTitle>
        </DialogHeader>
        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <Input
              autoFocus
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g., Mobile Onboarding v3"
            />
            {error && <p className="mt-1.5 text-[11px] text-red-600 dark:text-red-400">{error}</p>}
          </div>
          <div className="flex justify-end gap-2">
            <Button type="button" variant="ghost" onClick={() => onOpenChange(false)}>
              Cancel
            </Button>
            <Button type="submit" disabled={saving}>
              {saving ? "Saving..." : mode === "create" ? "Create Project" : "Save"}
            </Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}
