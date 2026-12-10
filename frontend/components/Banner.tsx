import type { ReactNode } from "react";

type Props = { kind: "green" | "red" | "amber"; children: ReactNode };

export function Banner({ kind, children }: Props) {
  return (
    <div className={`banner ${kind}`} role={kind === "red" ? "alert" : undefined}>
      {children}
    </div>
  );
}
