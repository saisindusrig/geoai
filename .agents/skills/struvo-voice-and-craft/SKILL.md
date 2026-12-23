---
name: struvo-voice-and-craft
description: StruvoCivil public website writing, visual craft, and responsive QA rules. Use whenever creating, editing, or reviewing StruvoCivil public pre-login pages (/, /about, /walkthrough, /help-center, /privacy, /terms, /security, /contact, /formats, /changelog), shared header or footer copy, marketing metadata, or landing-page UI.
---

# StruvoCivil Voice & Craft

Keep StruvoCivil's public website looking and reading like real civil and structural engineering software built by people, not a generated template.

## Copy & Punctuation Rules

1. **No em dashes or en dashes in prose:** Never use `—` or `–` in headlines, descriptions, bullets, badges, or metadata. Use normal hyphens `-`, colons (`Term: Description`), commas, parentheses, or short separate sentences.
2. **No AI buzzwords or template phrasing:** Avoid *calm workspace*, *seamless*, *effortless*, *unlock*, *elevate*, *supercharge*, *empower*, *cutting-edge*, *next-gen*, *holistic*, *leverage*, *streamline*, or repeated *plain-English* qualifiers. Write directly about terrain, spans, layers, cutaways, BOQs, exports, and engineering checks.
3. **No defensive meta-commentary:** Never explain what the page is *not* fabricating (for example, do not write *"zero invented dates or placeholder version numbers"* or *"does not display certification badges"*). State facts plainly: *"An overview of current features, grouped by area."* or *"Third-party audit certifications depend on your deployment agreement."*
4. **No repeated eyebrow pill suffixes:** Do not append `· No sign-in required` onto every hero pill badge. Keep open-access notes only where visitors genuinely expect an account wall (Help Center and Privacy).
5. **No fabricated details:** Never invent emails, phone numbers, addresses, jurisdictions, SLAs, version numbers, past release dates, or SOC 2 / ISO badges. Read optional contact emails via `NEXT_PUBLIC_CONTACT_EMAIL` and omit social links until real URLs are provided.

## Visual & Responsive Standards

1. **Light theme & full-width desktop:** Every public pre-login route belongs in `PUBLIC_APP_PATHS` (`frontend/lib/auth-routes.ts`), `MARKETING_LIGHT_PATHS` (`frontend/lib/theme.ts`), and the standalone bypass in `frontend/components/layout/DashboardShell.tsx`. Use `max-width: 100%` with responsive edge gutters (`clamp(16px, 4vw, 64px)`) while keeping readable prose line lengths (`60ch` to `68ch`).
2. **Automatic mobile switching:** Support `<= 760px`, `<= 460px`, and `360px` viewports via CSS media queries (no redirects, no user-agent sniffing). Keep interactive touch targets `>= 44px`, prevent iOS input zoom (`font-size: 16px`), keep horizontal table scrolling inside `.sc-doc-table-wrap` / `.privacy-table-wrap`, and guarantee `0` page horizontal overflow.
3. **Clean visual hierarchy:**
   - Default brand accent is teal (`#0f766e` / `#115e59`); avoid unrequested secondary accent overrides.
   - No visible section/tab/stage numbering (`01`, `02`, `Stage 1 of 4`) on public subpages.
   - Transparent `/` mobile hero and `#intelligence` text layers over the 3D terrain backdrop (no heavy opaque cards).
   - Keep `PublicSiteHeader` uncluttered (7 links max; pass `active={null}` on footer-only pages).
   - Keep `PublicSiteFooter` balanced: Brand + `Product`, `Resources`, `Company` + `© {year} StruvoCivil · Privacy · Terms` legal bar (no `Systems` column; keep `Download for Windows` single-line at `360px` and `390px`).
4. **Honest engineering limits:** Keep the disclaimer that engineering outputs require licensed professional verification before construction, and distinguish conceptual/preliminary outputs from engineer-approved deliverables.

## Verification Checklist

Before finishing any public website edit:
- Scan touched public files for `—`, `–`, and flagged buzzwords (expect `0` hits).
- Run matching Vitest tests and `npx tsc --noEmit` inside `frontend/`.
- Run `e2e/public-pages.spec.ts` or inspect desktop (`1440×900`) and mobile (`390×844` / `360×740`) renders for overflow, console errors, and dock/footer overlap.
