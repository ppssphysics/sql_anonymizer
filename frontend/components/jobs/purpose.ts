import { BookOpen, Bug, Database, FileSearch, Gauge, HelpCircle, Shuffle, type LucideIcon } from "lucide-react";
import type { Purpose } from "@/lib/api";

export const PURPOSES: { value: Purpose; label: string; icon: LucideIcon }[] = [
  { value: "optimization", label: "Code optimisation", icon: Gauge },
  { value: "data_modeling", label: "Data modelling", icon: Database },
  { value: "debugging", label: "Debugging", icon: Bug },
  { value: "review", label: "Code review", icon: FileSearch },
  { value: "documentation", label: "Documentation", icon: BookOpen },
  { value: "migration", label: "Migration", icon: Shuffle },
  { value: "other", label: "Other", icon: HelpCircle },
];

export function purposeMeta(p: Purpose) {
  return PURPOSES.find((x) => x.value === p) ?? PURPOSES[PURPOSES.length - 1]!;
}
