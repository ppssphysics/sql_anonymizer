import type { Metadata } from "next";
import { AuditView } from "@/components/admin/audit-view";

export const metadata: Metadata = { title: "Audit log · SQL Anonymizer" };

export default function AuditPage() {
  return <AuditView />;
}
