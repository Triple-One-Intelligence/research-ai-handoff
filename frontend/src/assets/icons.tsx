// This program has been developed by students from the bachelor Computer Science at Utrecht
// University within the Software Project course.
// © Copyright Utrecht University (Department of Information and Computing Sciences)

import type { ReactNode, SVGProps } from "react";

type IconSize = 12 | 14 | 16 | 20;

/** Glyph size for all icons inside a yellow circular badge. */
const BADGE_GLYPH_SIZE: IconSize = 16;

type IconProps = {
  className?: string;
};

function IconBadge({
  className,
  children,
}: {
  className?: string;
  children: ReactNode;
}) {
  const classes = ["icon-badge", className].filter(Boolean).join(" ");
  return <span className={classes}>{children}</span>;
}

function IconSvg({
  className,
  size,
  strokeWidth,
  children,
  dimensionsFromCss = false,
}: {
  className?: string;
  size: IconSize;
  strokeWidth: number;
  children: ReactNode;
  dimensionsFromCss?: boolean;
}) {
  const svgProps: SVGProps<SVGSVGElement> = {
    className,
    viewBox: "0 0 24 24",
    fill: "none",
    stroke: "currentColor",
    strokeWidth,
    strokeLinecap: "round",
    strokeLinejoin: "round",
    "aria-hidden": true,
  };
  if (!dimensionsFromCss) {
    svgProps.width = `${size}px`;
    svgProps.height = `${size}px`;
  }
  return <svg {...svgProps}>{children}</svg>;
}

function icon(
  size: IconSize,
  strokeWidth: number,
  paths: ReactNode,
  { badge = true }: { badge?: boolean } = {},
) {
  return function Icon({ className }: IconProps) {
    if (!badge) {
      return (
        <IconSvg className={className} size={size} strokeWidth={strokeWidth}>
          {paths}
        </IconSvg>
      );
    }
    return (
      <IconBadge className={className}>
        <IconSvg
          size={BADGE_GLYPH_SIZE}
          strokeWidth={strokeWidth}
          dimensionsFromCss
        >
          {paths}
        </IconSvg>
      </IconBadge>
    );
  };
}

/** Small inline SVG icon that represents a person in the connections panel. */
export const IconPerson = icon(16, 2, (
  <>
    <path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2" />
    <circle cx="12" cy="7" r="4" />
  </>
));

/** Small inline SVG icon that represents an organization or institution in the connections panel. */
export const IconOrganization = icon(16, 2, (
  <>
    <path d="M3 21h18" />
    <path d="M5 21V7l8-4v18" />
    <path d="M19 21V11l-6-4" />
    <path d="M9 9v0" />
    <path d="M9 12v0" />
    <path d="M9 15v0" />
    <path d="M9 18v0" />
  </>
));

/** Small inline SVG icon that represents a publication or academic paper in the connections panel. */
export const IconPublication = icon(16, 2, (
  <>
    <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
    <polyline points="14 2 14 8 20 8" />
    <line x1="8" y1="13" x2="16" y2="13" />
    <line x1="8" y1="17" x2="16" y2="17" />
    <line x1="8" y1="9" x2="10" y2="9" />
  </>
));

/** Small inline SVG icon used next to links that open an external DOI page in a new tab. */
export const IconExternalLink = icon(
  14,
  2,
  (
    <>
      <path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6" />
      <polyline points="15 3 21 3 21 9" />
      <line x1="10" y1="14" x2="21" y2="3" />
    </>
  ),
  { badge: false },
);

/** Small inline SVG icon used for the button that copies a DOI value to the clipboard. */
export const IconCopy = icon(
  14,
  2,
  (
    <>
      <rect x="9" y="9" width="13" height="13" rx="2" ry="2" />
      <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1" />
    </>
  ),
  { badge: false },
);

/** Small inline SVG icon used for search functionality. */
export const IconSearch = icon(
  16,
  2,
  (
    <>
      <circle cx="11" cy="11" r="8" />
      <path d="m21 21-4.35-4.35" />
    </>
  ),
  { badge: false },
);

/** Search icon for prompt category cards (yellow badge). */
export const IconSearchPrompt = icon(20, 1.75, (
  <>
    <circle cx="11" cy="11" r="8" />
    <path d="m21 21-4.35-4.35" />
  </>
));

/** Document/page icon for Executive Summary prompt. */
export const IconDocument = icon(20, 1.75, (
  <>
    <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
    <polyline points="14 2 14 8 20 8" />
    <line x1="16" y1="13" x2="8" y2="13" />
    <line x1="16" y1="17" x2="8" y2="17" />
    <polyline points="10 9 9 9 8 9" />
  </>
));

/** People/group icon for collaborators prompt. */
export const IconPeople = icon(20, 1.75, (
  <>
    <path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2" />
    <circle cx="9" cy="7" r="4" />
    <path d="M23 21v-2a4 4 0 0 0-3-3.87" />
    <path d="M16 3.13a4 4 0 0 1 0 7.75" />
  </>
));

/** Open-book icon for publication-related prompts. */
export const IconPublicationPrompt = icon(20, 1.75, (
  <>
    <path d="M2 3h6a4 4 0 0 1 4 4v14a3 3 0 0 0-3-3H2z" />
    <path d="M22 3h-6a4 4 0 0 0-4 4v14a3 3 0 0 1 3-3h7z" />
  </>
));

/** Arrow right icon for card navigation. */
export const IconArrowRight = icon(
  20,
  2,
  (
    <>
      <line x1="5" y1="12" x2="19" y2="12" />
      <polyline points="12 5 19 12 12 19" />
    </>
  ),
  { badge: false },
);

/** Chevron right icon for list items. */
export const IconChevronRight = icon(
  16,
  2,
  <polyline points="9 18 15 12 9 6" />,
  { badge: false },
);

/** Chevron left icon for back navigation. */
export const IconChevronLeft = icon(
  16,
  2,
  <polyline points="15 18 9 12 15 6" />,
  { badge: false },
);

/** Help circle icon for documentation links. */
export const IconHelpCircle = icon(
  14,
  2,
  (
    <>
      <circle cx="12" cy="12" r="10" />
      <path d="M9.09 9a3 3 0 0 1 5.83 1c0 2-3 3-3 3" />
      <line x1="12" y1="17" x2="12.01" y2="17" />
    </>
  ),
  { badge: false },
);

/** Home icon for breadcrumb navigation. */
export const IconHome = icon(
  16,
  2,
  (
    <>
      <path d="M3 9l9-7 9 7v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" />
      <polyline points="9 22 9 12 15 12 15 22" />
    </>
  ),
  { badge: false },
);

/** Close / X icon. */
export const IconClose = icon(16, 2, (
  <>
    <line x1="18" y1="6" x2="6" y2="18" />
    <line x1="6" y1="6" x2="18" y2="18" />
  </>
), { badge: false });
