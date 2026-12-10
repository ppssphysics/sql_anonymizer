import { AlertTriangle, CheckCircle2, CircleDashed, Clock, ShieldAlert, Sparkles } from "lucide-react";
import type { WorkItemStatus } from "@/lib/api";
import { Chip, type Tone } from "../ui/chip";

const META: Record<WorkItemStatus, { label: string; tone: Tone; icon: typeof CheckCircle2; hint: string }> = {
  draft: { label: "Draft", tone: "neutral", icon: CircleDashed, hint: "Nothing anonymized yet" },
  anonymized: { label: "Anonymized", tone: "accent", icon: Sparkles, hint: "Waiting for the AI's answer" },
  blocked: { label: "Blocked", tone: "danger", icon: ShieldAlert, hint: "The leak check failed" },
  restored: { label: "Restored", tone: "ok", icon: CheckCircle2, hint: "Real names put back" },
  needs_review: { label: "Needs review", tone: "warn", icon: AlertTriangle, hint: "The AI changed some placeholders" },
  expired: { label: "Expired", tone: "neutral", icon: Clock, hint: "Stored content was deleted" },
};

export function JobStatus({ status }: { status: WorkItemStatus }) {
  const m = META[status];
  return (
    <Chip tone={m.tone} icon={m.icon} title={m.hint}>
      {m.label}
    </Chip>
  );
}

export function statusHint(status: WorkItemStatus): string {
  return META[status].hint;
}
