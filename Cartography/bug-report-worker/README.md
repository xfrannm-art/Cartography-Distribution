# Cartography private submissions worker

This Worker receives bug reports and Community map submissions from the
desktop app. It creates private issues and stores Community ZIPs as draft
release assets in `xfrannm-art/Cartography-Bug-Reports`. Community packages
remain private and are not published to the public catalog automatically.
GitHub credentials stay in Cloudflare Worker secrets and are never included
in the app.

## Deploy

Use Node.js 22.12 or later with Wrangler 4.172.0.

1. Create a Cloudflare account and sign in from this directory:

   ```powershell
   npx --yes wrangler@4.172.0 login
   ```

2. Create a fine-grained GitHub token restricted to
   `xfrannm-art/Cartography-Bug-Reports`, with **Issues: Read and write**,
   **Contents: Read and write**, and **Metadata: Read-only** permissions.
3. Store the token as a Worker secret. Do not put it in this repository or the
   Cartography app:

   ```powershell
   npx --yes wrangler@4.172.0 secret put GITHUB_TOKEN
   ```

4. Deploy the Worker:

   ```powershell
   npx --yes wrangler@4.172.0 deploy
   ```

5. Set `BUG_REPORT_ENDPOINT` in `bug_reports.py` to the deployed HTTPS URL plus
   `/report`. Community submissions use the same Worker URL with
   `/community-submission`; they can also be overridden with the
   `CARTOGRAPHY_COMMUNITY_SUBMISSION_ENDPOINT` environment variable. Rebuild
   Cartography after configuring the endpoint. The endpoint URL is public
   configuration; the GitHub token remains a Cloudflare secret.

The Worker rate-limits requests, validates report, attachment, and package
sizes, stores report attachments and Community packages privately, and creates
an issue containing an internal UUID. The app only displays the UUID; it never
provides an issue link or submission-history view. Users review and submit
reports and maps explicitly. A moderator must approve a Community submission
before adding it to the public catalog.
