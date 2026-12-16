// Inline icons for concept b2. All decorative: the button around each carries the label.
import React from 'react';

const Svg = ({ size = 18, stroke = 'currentColor', width = 1.8, children, viewBox = '0 0 24 24' }) => (
  <svg
    aria-hidden="true"
    focusable="false"
    width={size}
    height={size}
    viewBox={viewBox}
    fill="none"
    stroke={stroke}
    strokeWidth={width}
    strokeLinecap="round"
    strokeLinejoin="round"
  >
    {children}
  </svg>
);

export const Chevron = ({ up, size = 14 }) => (
  <Svg size={size} width={2.2}>
    <path d={up ? 'M6 15l6-6 6 6' : 'M6 9l6 6 6-6'} />
  </Svg>
);

export const Check = ({ size = 16 }) => (
  <Svg size={size} width={2.6}>
    <path d="M5 12.5l4.2 4L19 7" />
  </Svg>
);

export const Plus = ({ size = 14 }) => (
  <Svg size={size} width={2.4}>
    <path d="M12 5v14M5 12h14" />
  </Svg>
);

export const EyeOff = ({ size = 20 }) => (
  <Svg size={size} width={1.7}>
    <path d="M3 3l18 18" />
    <path d="M10.6 6.1A9.8 9.8 0 0 1 12 6c5 0 8.5 4.5 9.5 6-.5.8-1.6 2.2-3.2 3.5M6.4 7.6C4.6 8.9 3.2 10.7 2.5 12c1 1.5 4.5 6 9.5 6 1.5 0 2.9-.4 4.1-1" />
    <path d="M9.9 10a3 3 0 0 0 4.1 4.1" />
  </Svg>
);

export const Swap = ({ size = 18 }) => (
  <Svg size={size}>
    <path d="M4 8h15l-3.5-3.5M20 16H5l3.5 3.5" />
  </Svg>
);

export const Stack = ({ size = 18 }) => (
  <Svg size={size}>
    <path d="M5 6h14M5 10h14M5 15h14M5 19h14" />
  </Svg>
);

export const SideBySide = ({ size = 18 }) => (
  <Svg size={size}>
    <path d="M4 6h6.5M4 10h6.5M4 14h6.5M4 18h6.5M13.5 6H20M13.5 10H20M13.5 14H20M13.5 18H20" />
  </Svg>
);

export const Paragraph = ({ size = 18 }) => (
  <Svg size={size}>
    <path d="M4 6h16M4 10h16M4 14h16M4 18h10" />
  </Svg>
);

export const Segments = ({ size = 18 }) => (
  <Svg size={size}>
    <path d="M4 5h16M4 8.5h11M4 13h16M4 16.5h9" />
  </Svg>
);

export const Logo = ({ size = 10 }) => (
  <svg aria-hidden="true" focusable="false" width={size} height={(size * 24) / 20} viewBox="0 0 20 24">
    <path d="M3 6.5V14a7 7 0 0 0 14 0V6.5a3 3 0 0 0-3-3H7" fill="none" stroke="#18345D" strokeWidth="4" />
  </svg>
);
