# StruvoCivil Windows download

Visitors should be able to download the Windows desktop app from the existing StruvoCivil landing page. Keep the page familiar and make the smallest change that gives visitors a clear way to download it.

## In scope

- Keep the current landing page design and content.
- Show **Download for Windows** in both the website header and the main landing section. Use the finished button design from the first preview, with no “Coming Soon” or beta label.
- Keep the existing web app and walkthrough actions.
- Require sign-in before downloading. Visitors who use either button return to the Windows download after a successful sign-in.
- Keep the landing page exclusive to the website. The desktop app still opens to Projects.

## Local preview

Use the existing [StruvoCivil 0.1.1 Windows installer](../desktop/dist/StruvoCivil-Setup-0.1.1-x64.exe) for local testing. This version predates the latest web app changes. No desktop rebuild is needed.

Both buttons open sign-in with [the Windows download page](../frontend/app/download/windows/page.tsx) as the return destination. The [download handler](../frontend/app/download/windows/file/route.ts) checks the session with the local API before opening the installer. Missing, expired or unverifiable sessions cannot download the file, even with a direct link.

To change the preview version, update the installer filename in the handler. Keep it outside the website’s public folder because the [desktop packaging script](../desktop/scripts/build-workspace.cjs) copies that folder into each desktop build.

## Local verification

- Checked the landing page at 11 widths from 320 to 1440 pixels and opened and closed Walkthrough.
- Checked the header, main section, mobile menu and direct download page while signed out. All led to sign-in without starting a file download.
- Verified that a simulated signed-in session received an exact copy of the original installer by SHA-256. The tests used no personal account.
- Confirmed that the preview rejects requests for other paths and cross-site downloads. A simulated missing installer returned an error message without a download.
- Kept the tests local with no deployment or staging database access.

## Public release

The existing installer is unsigned and the [desktop build](../desktop/package.json) does not publish it. Before launch, sign and test a fresh build and keep the file in private storage. The production download must verify sign-in before granting access.
