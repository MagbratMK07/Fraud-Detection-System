---
name: "FraudShield Design System"
description: "A calm, high-density, trustworthy multi-domain fraud detection console design system supporting Dark (default) and Light themes with strict semantic risk signaling."
---

## Overview

FraudShield is an internal AI-based multi-domain fraud detection console built for fintech fraud analysts and risk operations teams. The interface prioritizes **calmness under pressure, high information density, and immediate scannability**. Analysts review high-velocity transaction streams and account events across five domains (Payment & Card, Bank Transfer / UPI / Wallet, E-commerce Order, Account Takeover / Login, and Generic / Custom CSV), so the visual language avoids visual noise, decorative gradients, or alarming chrome.

The aesthetic follows a **Human-Engineered Internal Fintech Operations** style (inspired by Linear, Stripe Risk Radar, and Datadog): true neutral matte-black surfaces in Dark mode (default, zero blue-slate tint) and crisp neutral paper surfaces in Light mode, anchored by a single restrained blue accent strictly for primary actions and active tab underlines. Semantic risk colors (green, amber, red) are reserved strictly for risk verdicts (`Legitimate`, `Review`, `Block`) rendered as compact rectangular tags (`4px` radius) with subtle border and text label. Decorative KPI corner icons, gradients, rounded pill filters, and colorful icon badges are avoided in favor of flat underline tabs, a left `2px` active sidebar bar, and crisp `1px` hairline borders.

## Colors

The color system separates **true neutral structural surfaces**, **one restrained blue accent**, and **strictly semantic risk tokens**.

- **Primary Accent (Restrained Blue):** Used strictly for primary action buttons (`Score Event`, `Confirm`, `Save`) and active tab underlines. Never used for decorative fills or risk signaling.
- **Neutral Surfaces:** True matte-black neutrals in Dark mode (`#09090B` canvas, `#111113` cards/sidebar, `#18181B` elevated panels/inputs, `#1F1F23` hover fill, `#27272A` hairline borders) and crisp neutral surfaces in Light mode (`#FAFAFA` canvas, `#FFFFFF` cards, `#E4E4E7` borders).
- **Semantic Risk Colors (Strict):**
  - **Legitimate (Green):** Indicates cleared/low-risk events. Always paired with the `"Legitimate"` label.
  - **Review (Amber):** Indicates medium-risk or anomalous events requiring analyst triage. Always paired with the `"Review"` label.
  - **Block (Red):** Indicates high-confidence fraud or rule-triggered blocks. Always paired with the `"Block"` label.
- **Color Pairing Rule:** Always pair surface tokens with their matching `on-` foreground tokens to guarantee WCAG AA (4.5:1+) legibility across dense tables and badges.

```yaml
colors:
  accent: "#2563EB"
  on-accent: "#FFFFFF"
  light:
    primary: "#2563EB"
    on-primary: "#FFFFFF"
    primary-container: "#EFF6FF"
    on-primary-container: "#1E3A8A"
    secondary: "#52525B"
    on-secondary: "#FFFFFF"
    secondary-container: "#F4F4F5"
    on-secondary-container: "#09090B"
    background: "#FAFAFA"
    on-background: "#09090B"
    surface: "#FAFAFA"
    surface-container-lowest: "#FFFFFF"
    surface-container-low: "#F4F4F5"
    surface-container: "#E4E4E7"
    surface-container-high: "#D4D4D8"
    on-surface: "#09090B"
    on-surface-variant: "#52525B"
    outline: "#71717A"
    outline-variant: "#E4E4E7"
    legitimate: "#15803D"
    on-legitimate: "#FFFFFF"
    legitimate-container: "#DCFCE7"
    on-legitimate-container: "#14532D"
    review: "#B45309"
    on-review: "#FFFFFF"
    review-container: "#FEF3C7"
    on-review-container: "#78350F"
    block: "#B91C1C"
    on-block: "#FFFFFF"
    block-container: "#FEE2E2"
    on-block-container: "#7F1D1D"
    error: "#B91C1C"
    on-error: "#FFFFFF"
  dark:
    primary: "#3B82F6"
    on-primary: "#1E1E1E"
    primary-container: "#172554"
    on-primary-container: "#DBEAFE"
    secondary: "#A1A1AA"
    on-secondary: "#09090B"
    secondary-container: "#1F1F23"
    on-secondary-container: "#F4F4F5"
    background: "#09090B"
    on-background: "#F4F4F5"
    surface: "#09090B"
    surface-container-lowest: "#09090B"
    surface-container-low: "#111113"
    surface-container: "#18181B"
    surface-container-high: "#1F1F23"
    on-surface: "#F4F4F5"
    on-surface-variant: "#A1A1AA"
    outline: "#71717A"
    outline-variant: "#27272A"
    legitimate: "#4ADE80"
    on-legitimate: "#052E16"
    legitimate-container: "#0F2E1D"
    on-legitimate-container: "#86EFAC"
    review: "#FBBF24"
    on-review: "#451A03"
    review-container: "#33220A"
    on-review-container: "#FDE68A"
    block: "#F87171"
    on-block: "#450A0A"
    block-container: "#381216"
    on-block-container: "#FECACA"
    error: "#F87171"
    on-error: "#450A0A"
```

## Typography

FraudShield uses a monochrome, high-legibility two-font technical pairing from Google Fonts:
- **Inter** for headings, KPI numerals, navigation labels, body copy, and table descriptions — crisp neutrality and clean geometry for dense operational scanning.
- **JetBrains Mono** for masked entity IDs, timestamps, risk scores, monetary amounts, keyboard shortcuts (`⌘K`, `J`/`K`), and rule codes — ensuring strict column alignment.

All numeric metrics, currency amounts, percentages, timestamps, and scores must apply `tabular-nums`.

```yaml
typography:
  display-md:
    fontFamily: "Inter"
    fontSize: 28px
    fontWeight: 600
    lineHeight: 34px
    letterSpacing: -0.5px
  headline-lg:
    fontFamily: "Inter"
    fontSize: 22px
    fontWeight: 600
    lineHeight: 28px
    letterSpacing: -0.3px
  headline-md:
    fontFamily: "Inter"
    fontSize: 18px
    fontWeight: 600
    lineHeight: 24px
    letterSpacing: -0.2px
  title-md:
    fontFamily: "Inter"
    fontSize: 15px
    fontWeight: 600
    lineHeight: 20px
    letterSpacing: -0.1px
  body-md:
    fontFamily: "Inter"
    fontSize: 14px
    fontWeight: 400
    lineHeight: 20px
    letterSpacing: 0px
  body-sm:
    fontFamily: "Inter"
    fontSize: 13px
    fontWeight: 400
    lineHeight: 18px
    letterSpacing: 0px
  label-lg:
    fontFamily: "Inter"
    fontSize: 13px
    fontWeight: 500
    lineHeight: 18px
    letterSpacing: 0px
  label-md:
    fontFamily: "Inter"
    fontSize: 12px
    fontWeight: 500
    lineHeight: 16px
    letterSpacing: 0.1px
  label-sm:
    fontFamily: "Inter"
    fontSize: 12px
    fontWeight: 600
    lineHeight: 14px
    letterSpacing: 0.2px
  mono-md:
    fontFamily: "JetBrains Mono"
    fontSize: 13px
    fontWeight: 500
    lineHeight: 18px
    letterSpacing: 0px
  mono-sm:
    fontFamily: "JetBrains Mono"
    fontSize: 12px
    fontWeight: 400
    lineHeight: 16px
    letterSpacing: 0px
```

## Layout & Spacing

The console is designed primarily for desktop viewports (`1440x900`) with responsive collapse to tablet and mobile (`sm:`, `md:`, `lg:`, `xl:`).
- **Application Shell:** A collapsible left navigation sidebar (`240px` expanded, `64px` collapsed) paired with a `56px` sticky top utility bar and fluid main workspace.
- **Density:** Built on a strict `4px` base grid. Cards and panels use `16px` (`gutter-md`) internal padding and `16px` grid gaps. High-density data tables use `8px` vertical cell padding and `12px` horizontal cell padding so 10–14 rows fit comfortably above the fold without crowding.

```yaml
spacing:
  gutter-2xs: 4px
  gutter-xs: 8px
  gutter-sm: 12px
  gutter-md: 16px
  gutter-lg: 24px
  gutter-xl: 32px
  section: 24px
  page-margin: 24px
```

## Elevation & Depth

FraudShield uses **tonal layering paired with crisp 1px hairline borders** (`outline-variant`). Drop shadows are avoided on dashboard cards and tables to maintain a flat, precision-engineered instrument feel. Modals, dropdowns, and the Login card may use a subtle ambient shadow to separate from the backdrop, never combined with heavy borders.

## Shapes

Corners are crisp and restrained (`4px`–`6px`) to reinforce analytical precision. Cards, panels, buttons, and inputs use `6px` (`sm` / `DEFAULT`), and status/risk badges use `4px` (`xs`) compact rectangular tags. Domain filters use flat underline tabs rather than rounded pills.

```yaml
rounded:
  xs: 4px
  sm: 6px
  DEFAULT: 6px
  md: 6px
  lg: 8px
  full: 9999px
```

## Motion & Micro-interaction

Motion is brisk and functional. Hover and active state transitions resolve within `120ms` (`state-change`). Stream row insertions and panel disclosures decelerate smoothly over `200ms` (`surface-enter`). Only the Live Monitor stream status indicator pulses gently when active; no decorative animations are permitted. Honor `prefers-reduced-motion`.

```yaml
motion:
  state-change:
    duration: 120ms
    delay: 0ms
    timingFunction: ease-out
  surface-enter:
    duration: 200ms
    delay: 0ms
    timingFunction: cubic-bezier(0.2, 0, 0, 1)
  surface-exit:
    duration: 150ms
    delay: 0ms
    timingFunction: cubic-bezier(0.3, 0, 1, 1)
```

## Voice & Content Strategy

- **Tone:** Calm, factual, and operational. Never sensationalize risk ("CRITICAL DANGER!") — state the score, rule trigger, and recommended action ("Block · Score 0.94 · Velocity + Geo Mismatch").
- **Simulated Data Label:** Every screen displays a subtle, persistent `"Simulated Data"` indicator (compact rectangular tag in the top bar and/or footer note on Login) so analysts never mistake synthetic replay data for live production traffic.
- **Capitalisation:** Sentence case for table headers, helper text, and empty states; Title Case for navigation items, domain names, and risk verdicts (`Legitimate`, `Review`, `Block`).
- **States:**
  - *Loading:* Skeleton rows matching table column widths.
  - *Empty:* Clear factual message with a reset action ("No events match the active domain filter. Reset filters to view all streams.").
  - *Error:* Calm inline banner explaining what failed and a retry action ("Unable to load model metrics. Retry connection.").
- **Formatting:** Timestamps in `HH:MM:SS` (`JetBrains Mono`), currency with explicit symbol and two decimals (`$1,420.00`), masked entity IDs (`CARD •••• 4821`, `UPI ••••@okaxis`, `USR-98412`), and scores to two decimals (`0.91`).

## Components

Component implementations live as individual HTML sticker sheet files in
`components/`. Each file contains the canonical, styled HTML components with
`<!-- COMPONENT: name -->` comment markers. Read each file before use.

- **Badge** → `@components/badge.html` — `badge-numeric`, `badge-dot`
- **Button** → `@components/button.html` — `button-primary`, `button-icon`, `button-with-icon`
- **Card** → `@components/card.html` — `card-elevated`, `card-action`, `card-interactive`, `card-interactive-2`
- **Input Field** → `@components/input-field.html` — `input-field-text`, `input-field-icon`
- **Table** → `@components/table.html` — `table-standard`, `table-interactive`, `table-selectable`
- **Typography** → `@components/typography.html` — `typography-display`, `typography-body`, `typography-label`
