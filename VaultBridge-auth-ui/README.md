# VaultBridge — Authentication UI

Sign In / Register front end for **VaultBridge**, a privacy-first cloud storage gateway with client-side (zero-knowledge) encryption. This is the Phase 1 UI only: no backend is connected yet, so `onSignIn` / `onRegister` are the hooks for the FastAPI backend and the client-side key derivation (Argon2id). Registration requires a 12+ character password.

Built on the licensed Imperial Emerald component (see LICENSE; do not publish this source in a public repository).

---

## Original component notes

A luxury split-screen Sign In & Register authentication component built with **React 19**, **TypeScript**, and **Tailwind CSS v4**. Styled in **Alabaster (`#f8f7f4`)**, **Porcelain (`#fdfcf9`)**, **Deep Emerald (`#022c22`–`#047857`)**, and **Brushed Gold (`#f6e6b4`–`#a87f24`)** with `Playfair Display` + `Plus Jakarta Sans` typography.

---

## Features

- **Desktop opposing diagonal curtains (`> 720px`):** Synchronized `.curved-shape` & `.curved-shape2` spring transitions (`0.95s cubic-bezier(0.77, 0, 0.175, 1)`) paired with staggered `--D` / `--S` field reveals.
- **Luxury mobile layout (`<= 720px`):** Centered emerald-and-gold header with a diagonal brushed-gold SVG divider, segmented `Sign In` / `Register` pill switcher, and smooth `240ms` reveal down to `320px`.
- **Modular TypeScript components:** Split into `VaultBridgePortal`, `FloatingField`, `EmeraldCurtainInfo`, `Icons`, `validation`, and `types`.
- **Client-side validation & password toggles:** Dirty-on-input tracking, `blur` validation, live error clearing, focus-first-invalid on submit, and `aria-pressed` show/hide password buttons.
- **Accessibility-conscious behavior:** `inert` + `aria-hidden` locking on inactive panes/info panels, safe focus transfer on mode switch, `aria-live="polite"` toast notices, and `prefers-reduced-motion: reduce` fallback.
- **Zero extra runtime dependencies:** React, TypeScript, Tailwind CSS v4, and inline SVGs only.

---

## Important Boundaries (Front-End UI Only)

This package provides the **front-end authentication interface only**. Unless you pass `onSignIn` or `onRegister` handlers, form submissions display `"Demo preview:"` toast notices locally:

- No backend authentication, session cookies, or JWT handling
- No database persistence or account creation

---

## Tested Dependencies

Matched to `package.json` and `package-lock.json`:

- `react` `^19.3.1` (tested `19.3.1`)
- `react-dom` `^19.3.1` (tested `19.3.1`)
- `tailwindcss` `^4.3.5` + `@tailwindcss/vite` `^4.3.5` (tested `4.3.5`)
- `typescript` `^7.0.2` (tested `7.0.2`)
- `vite` `^8.4.0` (tested `8.4.0`)

---

## Folder Structure

```text
VaultBridge-auth-ui/
├── index.html
├── package.json
├── tsconfig.json
├── vite.config.ts
├── README.md
├── LICENSE
├── CHANGELOG.md
├── TESTING.md
└── src/
    ├── App.tsx
    ├── index.css
    ├── main.tsx
    ├── vite-env.d.ts
    └── components/
        └── VaultBridgePortal/
            ├── EmeraldCurtainInfo.tsx
            ├── FloatingField.tsx
            ├── Icons.tsx
            ├── VaultBridgePortal.tsx
            ├── index.ts
            ├── types.ts
            └── validation.ts
```

---

## Quick Start (Local Demo)

```bash
npm install
npm run dev
```

Build and typecheck:

```bash
npm run typecheck
npm run build
```

---

## Drop-In Integration

1. Copy `src/components/VaultBridgePortal/` into your React + TypeScript project.
2. Copy the CSS tokens and `.border-shell` / `.auth-card` styles from `src/index.css` into your stylesheet (after `@import "tailwindcss";`).
3. Include Google Fonts (`Playfair Display` and `Plus Jakarta Sans`) in your `index.html` or root layout.
4. Render the component:

```tsx
import { VaultBridgePortal } from './components/VaultBridgePortal';

export function AuthPage() {
  return (
    <div className="ie-stage-shell">
      <VaultBridgePortal
        initialMode="login"
        onSignIn={async ({ username, password }) => {
          // Connect your sign-in endpoint here
        }}
        onRegister={async ({ username, email, password }) => {
          // Connect your registration endpoint here
        }}
      />
    </div>
  );
}
```

---

## Props API (`VaultBridgePortalProps`)

| Prop | Type | Default | Description |
| --- | --- | --- | --- |
| `initialMode` | `'login' \| 'register'` | `'login'` | Initial active form mode on mount |
| `onSignIn` | `(values: LoginValues) => void \| Promise<void>` | `undefined` | Called after Sign In passes validation |
| `onRegister` | `(values: RegisterValues) => void \| Promise<void>` | `undefined` | Called after Register passes validation |
| `className` | `string` | `undefined` | Optional class appended to `.border-shell` |

---

## Customization

All surface, emerald, brushed-gold, error, typography, and easing tokens live in `:root` inside `src/index.css`:

- `--alabaster`, `--porcelain`, `--ink`, `--ink-muted`
- `--emerald-950`, `--emerald-900`, `--emerald-800`, `--emerald-700`
- `--gold-light`, `--gold-mid`, `--gold-deep`
- `--error-crimson`, `--ease-spring`, `--font-display`, `--font-sans`

---

## Browser Support & Notes

- Verified in modern Chromium via CDP (`1280×800`, `768×1024`, `375×812`, `320×640`) and live manual testing.
- Safari and Firefox have not yet been formally tested.
- Uses `"use client"` on `VaultBridgePortal.tsx` for React Server Component / Next.js App Router compatibility.

---

## License

Licensed under the Code & Craft Standard Component License — see [LICENSE](./LICENSE).
