import { createElement } from "react";
import type { IconData } from "@/lib/icons";

/** A Lucide glyph (see src/lib/icons.ts), drawn inline at the size and stroke of affectUI's own icons */
export function Icon({ icon, size = 16, className }: { icon: IconData; size?: number; className?: string }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" aria-hidden focusable="false" className={className}>
      {icon.map(([tag, { key, ...attrs }], i) => createElement(tag, { ...attrs, strokeWidth: 1.75, key: String(key ?? i) }))}
    </svg>
  );
}
