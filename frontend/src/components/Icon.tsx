import type { CSSProperties } from 'react';

type Name =
  | 'mail'
  | 'lock'
  | 'eye'
  | 'eyeOff'
  | 'shield'
  | 'grid'
  | 'report'
  | 'user'
  | 'logout'
  | 'refresh'
  | 'wallet'
  | 'check'
  | 'clock'
  | 'help'
  | 'robot'
  | 'close'
  | 'send';

const paths: Record<Name, string> = {
  mail: 'M4 5h16v14H4z M4 6l8 6 8-6',
  lock: 'M6 10h12v10H6z M8 10V7a4 4 0 0 1 8 0v3 M12 14v2',
  eye: 'M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12 M15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0',
  eyeOff:
    'M3 3l18 18 M10 5a12 12 0 0 1 12 7 17 17 0 0 1-4 5 M6 6a17 17 0 0 0-4 6s4 7 10 7a12 12 0 0 0 4-1 M10 10a3 3 0 0 0 4 4',
  shield: 'M12 3l8 3v6c0 5-8 9-8 9s-8-4-8-9V6z M8 12l3 3 5-6',
  grid: 'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
  report: 'M6 3h8l4 4v14H6z M14 3v5h4 M9 12h6 M9 16h6',
  user: 'M16 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0 M4 21v-3a8 8 0 0 1 16 0v3',
  logout: 'M10 4H4v16h6 M13 8l4 4-4 4 M8 12h13',
  refresh: 'M20 11a8 8 0 0 0-14-5L3 9 M3 3v6h6 M4 13a8 8 0 0 0 14 5l3-3 M15 15h6v6',
  wallet: 'M3 6h17v14H3z M3 6l13-3v3 M15 11h6v5h-6z',
  check: 'M5 12l4 4L19 6',
  clock: 'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0 M12 7v5l3 2',
  help: 'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0 M9 9a3 3 0 0 1 6 0c0 2-3 2-3 4 M12 16h.01',
  robot: 'M12 3v3 M10 3h4 M5 7h14v13H5z M2 11v5 M22 11v5 M9 11v2 M15 11v2 M9 16h6',
  close: 'M6 6l12 12 M6 18L18 6',
  send: 'M21 3L3 10l7 3 3 8 8-18 M10 13L21 3',
};

export function Icon({
  name,
  size = 20,
  style,
}: {
  name: Name;
  size?: number;
  style?: CSSProperties;
}) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      style={style}
    >
      <path d={paths[name]} />
    </svg>
  );
}

export function Brand({ light = false }: { light?: boolean }) {
  return (
    <span className={`brand ${light ? 'brand-light' : ''}`}>
      <span className="brand-symbol" aria-hidden="true">
        <i />
        <i />
        <i />
      </span>
      <span>
        flow<span className="brand-period">.</span>
      </span>
    </span>
  );
}
