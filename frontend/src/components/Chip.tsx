import type { ReactNode } from "react";

interface ChipProps {
  active: boolean;
  onClick: () => void;
  /** A short explanation, shown on hover. */
  title?: string;
  children: ReactNode;
}

export function Chip({ active, onClick, title, children }: ChipProps) {
  return (
    <button
      type="button"
      aria-pressed={active}
      className={active ? "chip chip-active" : "chip"}
      title={title}
      onClick={onClick}
    >
      {children}
    </button>
  );
}
