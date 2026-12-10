import { errorPosition } from "@/lib/api";
import { Banner } from "./Banner";

export function ErrorBanner({ error }: { error: unknown }) {
  if (!error) return null;
  const message = error instanceof Error ? error.message : "Unexpected error.";
  const where = errorPosition(error);
  return (
    <Banner kind="red">
      {message}
      {where && <> (at {where})</>}
    </Banner>
  );
}
