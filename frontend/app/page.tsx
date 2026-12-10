import type { Metadata } from "next";
import { MyListView } from "@/components/jobs/my-list-view";

export const metadata: Metadata = { title: "My List · SQL Anonymizer" };

export default function MyListPage() {
  return <MyListView />;
}
