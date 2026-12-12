# Minglanilla Public Market UI Design Guide

## Intent

Provide a clear, consistent interface for vendors and market staff to manage stalls, leases, bills, payments, applications, and reports. This guide supplements the **UI layout guidelines** in `README.md`; both documents are project requirements.

## Foundations

- Use the shared CSS variables in `css/base.css`, `css/system.css`, and `css/portal.css` before introducing component-specific values.
- Use the existing civic palette, readable sans-serif typography, and light, matte surfaces.
- Conventional action buttons must have a 40px minimum height, 13px text, 16px horizontal padding, and pill corners. Color may distinguish primary, secondary, and destructive actions; size and shape stay consistent.
- Icon-only actions must have a 40 x 40px target and an accessible name.
- Inputs, selects, and buttons in one control group must share a baseline and compatible height. Selects must use the shared surface, border, radius, and chevron styling.
- Focus indicators must remain visible. Disabled controls must be distinguishable and not appear interactive.

## Layout and spacing

- Keep at least 12px between adjacent interactive controls, including buttons in toolbars, table action cells, modal footers, and filter rows.
- Keep at least 16px between a control group and nearby content. Give cards, sections, and repeated rows a consistent grid and spacing rhythm.
- Use flex or grid gaps for spacing. Never rely on whitespace between inline elements or negative margins to separate buttons.
- Align section titles, form labels, field edges, tables, and action groups consistently. Buttons and selects in a row must align vertically.
- Let action groups wrap cleanly when space is limited. Wrapping must not overlap neighboring controls or truncate their labels.
- On small screens, reflow headers and toolbars into clear rows; form controls should shrink within their container, while important actions remain reachable without horizontal page overflow.
- Market maps and information panels may use a deliberate wider map column, but both must remain usable at narrow widths.

## Button and control appearance

- Buttons and selects must be flat and matte. Do not use metallic, embossed, beveled, glossy, or browser-default chrome styling.
- Do not use gradients, heavy shadows, or hover effects that lift, scale, or shift a control. Hover and active states may adjust color, border, or text contrast.
- Preserve a visible keyboard focus ring and sufficient contrast across normal, hover, focus, and disabled states.
- Purpose-built map markers, stall tiles, zoom controls, and input accessory icons may have distinct shapes only when their grouping is intentional and they remain separated from unrelated content.

## Responsive review and acceptance checks

Before completing a UI change, inspect the affected page and its shared components at desktop and mobile widths. Confirm:

1. No buttons, selects, fields, labels, or cards touch, overlap, clip, or sit on inconsistent baselines.
2. Neighboring controls have at least 12px of visible separation, including after wrapping.
3. Repeated button variants retain the same size and shape; icon-only controls have at least a 40 x 40px hit area.
4. Controls use the flat matte style and no native metallic select chrome, hover lift, or heavy button shadow remains.
5. Headers, toolbars, filters, tables, and dialogs reflow without horizontal page overflow at narrow widths.
6. Keyboard focus remains visible and controls can be reached and operated by keyboard.

Update `README.md` and this guide together whenever a recurring project-wide UI rule changes.

When changing the portal stylesheets, increment their query version in `html/portal.html` so connected devices fetch the current styles rather than a cached file.

- Long navigation button rows stay on one line and support horizontal touch swiping and trackpad/keyboard scrolling. Keep each button reachable and prevent page-level horizontal overflow.

- Bundle interface icon assets locally so dashboards retain their icons offline. Profile menus contain Profile and Sign out, use an accessible icon-only trigger, and close on Escape or outside click.
