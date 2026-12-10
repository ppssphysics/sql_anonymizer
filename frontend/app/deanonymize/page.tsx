import type { Metadata } from "next";
import { DeanonymizeView } from "@/components/DeanonymizeView";

export const metadata: Metadata = { title: "De-anonymize · SQL Anonymizer" };

export default function DeanonymizePage() {
  return <DeanonymizeView />;
}
