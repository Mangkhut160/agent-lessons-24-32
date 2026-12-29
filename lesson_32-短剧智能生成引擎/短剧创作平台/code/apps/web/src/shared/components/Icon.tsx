import type { ReactNode } from 'react';

export type IconName =
  | 'script'
  | 'characters'
  | 'storyboard'
  | 'video'
  | 'canvas'
  | 'settings'
  | 'assets'
  | 'folder'
  | 'plus'
  | 'close'
  | 'chevron-left'
  | 'chevron-right'
  | 'chevron-down'
  | 'check'
  | 'alert'
  | 'refresh'
  | 'trash'
  | 'lock'
  | 'unlock'
  | 'play'
  | 'upload'
  | 'undo';

const icons: Record<IconName, ReactNode> = {
  script: (
    <>
      <path d="M7 3.75h7l3 3V20.25H7a2 2 0 0 1-2-2V5.75a2 2 0 0 1 2-2Z" />
      <path d="M14 3.75v3h3M8.5 11h6M8.5 14.5h6M8.5 18h3.5" />
    </>
  ),
  characters: (
    <>
      <circle cx="9" cy="8" r="3" />
      <path d="M3.75 19.5c.4-3 2.25-4.75 5.25-4.75s4.85 1.75 5.25 4.75" />
      <path d="M15.5 5.6a2.75 2.75 0 0 1 0 5.3M16.5 14.9c2.1.45 3.4 2 3.75 4.35" />
    </>
  ),
  storyboard: (
    <>
      <rect x="3.75" y="4.75" width="16.5" height="14.5" rx="2" />
      <path d="M3.75 9.5h16.5M9.5 9.5v9.75M15 9.5v9.75" />
    </>
  ),
  video: (
    <>
      <rect x="3.5" y="5.5" width="12.5" height="13" rx="2" />
      <path d="m16 10 4.5-2.5v9L16 14" />
    </>
  ),
  canvas: (
    <>
      <rect x="3.75" y="4.75" width="6" height="4.5" rx="1.25" />
      <rect x="14.25" y="14.75" width="6" height="4.5" rx="1.25" />
      <rect x="14.25" y="4.75" width="6" height="4.5" rx="1.25" />
      <path d="M9.75 7h4.5M6.75 9.25v5.5a2 2 0 0 0 2 2h5.5" />
    </>
  ),
  settings: (
    <>
      <circle cx="12" cy="12" r="3" />
      <path d="M19.4 13.5a7.8 7.8 0 0 0 0-3l1.6-1.25-1.7-2.95-1.9.75a7.6 7.6 0 0 0-2.6-1.5L14.5 3.5h-5l-.3 2.05a7.6 7.6 0 0 0-2.6 1.5l-1.9-.75L3 9.25 4.6 10.5a7.8 7.8 0 0 0 0 3L3 14.75l1.7 2.95 1.9-.75a7.6 7.6 0 0 0 2.6 1.5l.3 2.05h5l.3-2.05a7.6 7.6 0 0 0 2.6-1.5l1.9.75 1.7-2.95-1.6-1.25Z" />
    </>
  ),
  assets: (
    <>
      <path d="M3.75 7.5h6l1.75 2h8.75v8.75a2 2 0 0 1-2 2H5.75a2 2 0 0 1-2-2V7.5Z" />
      <path d="M3.75 7.5V5.75a2 2 0 0 1 2-2h4.5l1.75 2h6.5a2 2 0 0 1 2 2V9.5" />
    </>
  ),
  folder: (
    <>
      <path d="M3.5 7.5a2 2 0 0 1 2-2h4.25l2 2.25h6.75a2 2 0 0 1 2 2v7.5a2 2 0 0 1-2 2H5.5a2 2 0 0 1-2-2V7.5Z" />
    </>
  ),
  plus: <path d="M12 5v14M5 12h14" />,
  close: <path d="m6 6 12 12M18 6 6 18" />,
  'chevron-left': <path d="m14.5 6-6 6 6 6" />,
  'chevron-right': <path d="m9.5 6 6 6-6 6" />,
  'chevron-down': <path d="m6 9.5 6 6 6-6" />,
  check: <path d="m5 12.5 4.25 4L19 7" />,
  alert: (
    <>
      <path d="M10.3 4.2 2.8 17.3A2 2 0 0 0 4.5 20.3h15a2 2 0 0 0 1.7-3L13.7 4.2a2 2 0 0 0-3.4 0Z" />
      <path d="M12 9v4.5M12 16.5h.01" />
    </>
  ),
  refresh: (
    <>
      <path d="M20 7v5h-5" />
      <path d="M18.2 16.5a8 8 0 1 1 .5-8.7L20 12" />
    </>
  ),
  trash: (
    <>
      <path d="M4.5 7.5h15M9 7.5V5.25h6V7.5M7 7.5l.75 12h8.5L17 7.5" />
      <path d="M10 11v5M14 11v5" />
    </>
  ),
  lock: (
    <>
      <rect x="5" y="10" width="14" height="10" rx="2" />
      <path d="M8 10V7.5a4 4 0 0 1 8 0V10" />
    </>
  ),
  unlock: (
    <>
      <rect x="5" y="10" width="14" height="10" rx="2" />
      <path d="M8 10V7.5a4 4 0 0 1 7.5-1.8" />
    </>
  ),
  play: <path d="m8 5 11 7-11 7V5Z" />,
  upload: (
    <>
      <path d="M12 16V4M7.5 8.5 12 4l4.5 4.5" />
      <path d="M5 15.5v3A1.5 1.5 0 0 0 6.5 20h11a1.5 1.5 0 0 0 1.5-1.5v-3" />
    </>
  ),
  undo: (
    <>
      <path d="M9 7 4 12l5 5" />
      <path d="M5 12h8a6 6 0 0 1 6 6" />
    </>
  ),
};

interface IconProps {
  name: IconName;
  className?: string;
}

export function Icon({ name, className = 'h-5 w-5' }: IconProps) {
  return (
    <svg
      aria-hidden="true"
      className={className}
      fill="none"
      viewBox="0 0 24 24"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      {icons[name]}
    </svg>
  );
}
