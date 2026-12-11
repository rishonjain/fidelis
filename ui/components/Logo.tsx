/** The Fidelis mark: a document "F" with a verification tick. Same drawing as app/icon.svg. */
export default function Logo({ size = 28 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 64 64" role="img" aria-label="Fidelis" className="logo">
      <rect width="64" height="64" rx="15" fill="var(--accent)" />
      <g fill="#fff">
        <rect x="17" y="14" width="9" height="36" rx="2.5" />
        <rect x="17" y="14" width="29" height="9" rx="2.5" />
        <rect x="17" y="28" width="21" height="8" rx="2.5" />
      </g>
      <circle cx="45" cy="44" r="11.5" fill="var(--accent)" />
      <circle cx="45" cy="44" r="9" fill="#5fb4d6" />
      <path d="M40.3 44.3l3.4 3.4 6.2-6.7" fill="none" stroke="#fff" strokeWidth="2.9" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
