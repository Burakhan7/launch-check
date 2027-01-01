/** Logo işareti: tek renk kare içinde onay işareti (geçiş yok). Renk temadan gelir. */
export function LogoMark({ className = "h-8 w-8" }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" className={className} aria-hidden="true">
      <rect width="32" height="32" rx="8" fill="var(--brand)" />
      <path
        d="M9.5 16.5l4.2 4.2L22.8 11"
        fill="none"
        stroke="var(--brand-contrast)"
        strokeWidth="3"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}
