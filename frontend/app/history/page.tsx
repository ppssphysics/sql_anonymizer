import type { Metadata } from "next";
import { HistoryView } from "@/components/history/history-view";

export const metadata: Metadata = { title: "History · SQL Anonymizer" };

export default function HistoryPage() {
  return <HistoryView />;
}
