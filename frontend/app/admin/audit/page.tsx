import type { Metadata } from "next";
import { AuditView } from "@/components/AuditView";

export const metadata: Metadata = { title: "Audit log · SQL Anonymizer" };

export default function AuditPage() {
  return <AuditView />;
}
