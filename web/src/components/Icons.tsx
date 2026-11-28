import type { SVGProps } from 'react'

type IconProps = SVGProps<SVGSVGElement> & { size?: number }

function base({ size = 18, ...props }: IconProps) {
  return {
    width: size,
    height: size,
    viewBox: '0 0 24 24',
    fill: 'none',
    stroke: 'currentColor',
    strokeWidth: 1.5,
    strokeLinecap: 'round' as const,
    strokeLinejoin: 'round' as const,
    'aria-hidden': true,
    ...props,
  }
}

export function LogoMark({ size = 30, ...props }: IconProps) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" fill="none" aria-hidden {...props}>
      <path d="M4 8.5h15.5" stroke="currentColor" strokeWidth="2.4" />
      <path d="M4 15.75h21.5" stroke="currentColor" strokeWidth="2.4" />
      <path d="M4 23h11.5" stroke="currentColor" strokeWidth="2.4" />
      <rect x="23" y="20.4" width="5" height="5" fill="#E9562F" />
    </svg>
  )
}

export function OverviewIcon(props: IconProps) {
  return (
    <svg {...base(props)}>
      <rect x="3.5" y="3.5" width="7" height="7" />
      <rect x="13.5" y="3.5" width="7" height="7" />
      <rect x="3.5" y="13.5" width="7" height="7" />
      <path d="M13.5 17h7M17 13.5v7" />
    </svg>
  )
}

export function AtlasIcon(props: IconProps) {
  return (
    <svg {...base(props)}>
      <circle cx="5" cy="6" r="1.7" />
      <circle cx="19" cy="5.5" r="1.7" />
      <circle cx="12" cy="18.5" r="1.7" />
      <path d="M6.6 6.4 17.4 5.7M6 7.4l4.8 9.7M17.8 6.8l-4.9 10.1" />
    </svg>
  )
}

export function FindingsIcon(props: IconProps) {
  return (
    <svg {...base(props)}>
      <path d="M4 6.5h9M11 17.5h9M4 17.5h3M19 6.5h1" />
      <circle cx="16.5" cy="6.5" r="2.2" />
      <circle cx="8.5" cy="17.5" r="2.2" />
    </svg>
  )
}

export function EvolutionIcon(props: IconProps) {
  return (
    <svg {...base(props)}>
      <path d="M5 19V7.5M5 12h6a5 5 0 0 1 5 5v2M19 19v-3.5M5 7.5A2.5 2.5 0 1 0 5 2.5a2.5 2.5 0 0 0 0 5Z" />
      <circle cx="19" cy="9" r="2.5" />
    </svg>
  )
}

export function SearchIcon(props: IconProps) {
  return (
    <svg {...base(props)}>
      <circle cx="10.8" cy="10.8" r="6.3" />
      <path d="m15.5 15.5 4.2 4.2" />
    </svg>
  )
}

export function ChevronDownIcon(props: IconProps) {
  return (
    <svg {...base(props)}>
      <path d="m7 9.5 5 5 5-5" />
    </svg>
  )
}

export function ArrowUpRightIcon(props: IconProps) {
  return (
    <svg {...base(props)}>
      <path d="M7 17 17 7M8 7h9v9" />
    </svg>
  )
}

export function ArrowRightIcon(props: IconProps) {
  return (
    <svg {...base(props)}>
      <path d="M4 12h15M13 6l6 6-6 6" />
    </svg>
  )
}

export function ArrowLeftIcon(props: IconProps) {
  return (
    <svg {...base(props)}>
      <path d="M20 12H5M11 18l-6-6 6-6" />
    </svg>
  )
}

export function CloseIcon(props: IconProps) {
  return (
    <svg {...base(props)}>
      <path d="m6 6 12 12M18 6 6 18" />
    </svg>
  )
}

export function PlusIcon(props: IconProps) {
  return (
    <svg {...base(props)}>
      <path d="M12 5v14M5 12h14" />
    </svg>
  )
}

export function MinusIcon(props: IconProps) {
  return (
    <svg {...base(props)}>
      <path d="M5 12h14" />
    </svg>
  )
}

export function InfoIcon(props: IconProps) {
  return (
    <svg {...base(props)}>
      <circle cx="12" cy="12" r="8.5" />
      <path d="M12 11v5M12 8h.01" />
    </svg>
  )
}

export function CopyIcon(props: IconProps) {
  return (
    <svg {...base(props)}>
      <rect x="8.5" y="8.5" width="10" height="10" />
      <path d="M15.5 5.5h-11v11" />
    </svg>
  )
}

export function CheckIcon(props: IconProps) {
  return (
    <svg {...base(props)}>
      <path d="m5 12.5 4.4 4.4L19 6.8" />
    </svg>
  )
}

export function ExternalIcon(props: IconProps) {
  return (
    <svg {...base(props)}>
      <path d="M13.5 5H19v5.5M19 5l-8.5 8.5" />
      <path d="M17 13.5V18a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1V8a1 1 0 0 1 1-1h4.5" />
    </svg>
  )
}

export function FileIcon(props: IconProps) {
  return (
    <svg {...base(props)}>
      <path d="M6 3.5h8l4 4V20.5H6z" />
      <path d="M14 3.5v4h4" />
    </svg>
  )
}

export function BranchIcon(props: IconProps) {
  return (
    <svg {...base(props)}>
      <circle cx="6" cy="5" r="2" />
      <circle cx="6" cy="19" r="2" />
      <circle cx="18" cy="9" r="2" />
      <path d="M6 7v10M6 13c0-4 4-2 8-4 2.5-1.2 4-1 4 0" />
    </svg>
  )
}

export function CycleIcon(props: IconProps) {
  return (
    <svg {...base(props)}>
      <path d="M18.5 8.5A7 7 0 1 0 19 14" />
      <path d="M18.5 4v4.5H14" />
    </svg>
  )
}

export function LayersIcon(props: IconProps) {
  return (
    <svg {...base(props)}>
      <path d="m12 3.5 8.5 4.5L12 12.5 3.5 8z" />
      <path d="m4.5 12.4 7.5 4 7.5-4M4.5 16.4l7.5 4 7.5-4" />
    </svg>
  )
}

export function SparkIcon(props: IconProps) {
  return (
    <svg {...base(props)}>
      <path d="M12 3.5v5M12 15.5v5M3.5 12h5M15.5 12h5M6 6l3 3M15 15l3 3M18 6l-3 3M9 15l-3 3" />
    </svg>
  )
}

export function CommandIcon(props: IconProps) {
  return (
    <svg {...base(props)}>
      <path d="M9 6.5a2.5 2.5 0 1 0-2.5 2.5H9V6.5ZM15 9V6.5A2.5 2.5 0 1 1 17.5 9H15ZM9 15v2.5A2.5 2.5 0 1 1 6.5 15H9ZM15 15h2.5a2.5 2.5 0 1 1-2.5 2.5V15ZM9 9h6v6H9z" />
    </svg>
  )
}
