Authorized five-package Ubuntu acquisition — PASS

Downloaded exactly 5 distinct approved DEB files; 5 fully verified. No additional dependency DEB was downloaded and no package was installed.

- libunwind8 1.6.2-3build1.1 (amd64): 55254 bytes, SHA-256 825cb8724bb6b3389587e30c03ab3381f56a2422cafe3b1945f37e055c65e942
- python3-pip-whl 24.0+dfsg-1ubuntu1.3 (all): 1706638 bytes, SHA-256 4b7c50db8f261b208c1d9cde8db148c1f682cc516957b986ada5088cfcee1359
- python3-setuptools-whl 68.1.2-2ubuntu1.2 (all): 716284 bytes, SHA-256 edfa94cc1f6a33af99cfaf6ebfe35dbcd9c4bdd8555b90c0d8e78479faf5c8f0
- python3.12-venv 3.12.3-1ubuntu0.17 (amd64): 5684 bytes, SHA-256 b8d4bfea3df63945b6a202bd0773caf7727dde86d2df91df6e88a8ccf7c18b7e
- strace 6.8-0ubuntu2 (amd64): 584172 bytes, SHA-256 d588810ae26b06fee6678dc81e5b54f6efcde8e718e4589adb4d11d254b9820b

Both official Ubuntu archive keys were checked against full fingerprints independently published by Ubuntu Security FAQ: 790BC7277767219C42C86F933B4FE6ACC0B21F32 and F6ECB3762474EDA9D21B7022871920D1991BC93C. Certificate-verified HTTPS retrieved public key material and official archive metadata. gpgv authenticated noble and noble-updates InRelease with the 2018 archive key; Origin/Label Ubuntu, suite/codename, amd64 architecture and main/universe components were checked. All three compressed indexes and available uncompressed hash records matched signed SHA256 sections. Every exact pin, filename, size and hash matched both the authenticated index and local plan BEFORE DEB downloads began.

Noble-updates signed Date was 2026-10-28T14:14:15Z; no Valid-Until field was published. The explicit freshness rule enforced Date no more than 10 minutes ahead and at most 7 days old for updates when no expiry is published. Immutable noble base Date was 2024-04-25T15:10:33Z, also without Valid-Until; its age was not treated as an expired updates pocket. Actual fetch/verification time and signed metadata digests are in repository-verification.json. No explicit expiry was ignored and no insecure TLS/signature/hash option was used.

Archive inspection validated ar framing and lengths, exactly debian-binary/control.tar/data.tar members, Debian version 2.0, safely bounded tar decompression, exact control identities, regular/directory/link member types, duplicate/traversal/escaping-link rejection. Package content was read in memory only, never extracted or executed. Installed existing libzstd decoded Zstandard members; its binary hash is recorded. No decoder installation occurred. Initial tool-only path/agent/decoder limitations were corrected without accepting an unverifiable file or bypassing an integrity check; no remaining package mismatch, unavailable version or authentication concern was observed.

Fresh staging ACL: inheritance disabled, owner/current Windows user only, FullControl inherited to children. See windows-permissions.json. Only isolated public signing key material was used; no real credentials or production/customer data read. Historical package archives and qualification reports/manifests were preserved. Earlier missing-artifact reports are historical; acquired-packages.json and supplemental-transfer-manifest.json now record actual verified files. Nothing has been transferred or installed.

Transfer readiness: the five-package supplement is ready for a separately authorized transfer alongside the existing verified offline packet. This does NOT establish Ubuntu installed-state dependency compatibility or whole-graph installation readiness. Candidate Linux environment status remains PENDING_NATIVE_VALIDATION. See remaining-blockers.md for exact installed-state requirements, genuine Linux tests, containment and separate owner authorizations. Public launch and engineering certification remain blocked.
