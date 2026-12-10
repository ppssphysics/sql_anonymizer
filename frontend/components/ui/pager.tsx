import { ChevronLeft, ChevronRight } from "lucide-react";
import { Button } from "./button";

export function Pager({ page, pages, onPage }: { page: number; pages: number; onPage: (p: number) => void }) {
  if (pages <= 1) return null;
  return (
    <div className="flex items-center justify-end gap-2 border-t border-border-soft px-4 py-3 text-sm">
      <span className="font-numeric text-xs text-muted">
        Page {page} of {pages}
      </span>
      <Button size="sm" icon={ChevronLeft} disabled={page <= 1} onClick={() => onPage(page - 1)} aria-label="Previous page" />
      <Button size="sm" icon={ChevronRight} disabled={page >= pages} onClick={() => onPage(page + 1)} aria-label="Next page" />
    </div>
  );
}
