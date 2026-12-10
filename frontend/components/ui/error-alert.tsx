import { Crosshair } from "lucide-react";
import { ApiError, errorPosition } from "@/lib/api";
import { Alert } from "./alert";
import { Button } from "./button";

/** An API error, with its position in the SQL and a jump-to action when there is one. */
export function ErrorAlert({ error, onReveal }: { error: unknown; onReveal?: (line: number, col: number) => void }) {
  if (!error) return null;
  const message = error instanceof Error ? error.message : "Unexpected error.";
  const where = errorPosition(error);
  const canReveal = onReveal && error instanceof ApiError && error.line != null;
  return (
    <Alert
      tone="danger"
      title={message}
      actions={
        canReveal ? (
          <Button
            size="sm"
            icon={Crosshair}
            onClick={() => onReveal((error as ApiError).line!, (error as ApiError).col ?? 1)}
          >
            Show in editor
          </Button>
        ) : undefined
      }
    >
      {where ? <span className="font-numeric text-xs">At {where}.</span> : undefined}
    </Alert>
  );
}
