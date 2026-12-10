import type { Metadata } from "next";
import { PasswordView } from "@/components/PasswordView";

export const metadata: Metadata = { title: "Change password · SQL Anonymizer" };

export default function PasswordPage() {
  return <PasswordView />;
}
