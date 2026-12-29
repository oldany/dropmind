# DropMind

![Docker](https://img.shields.io/badge/Docker-ready-blue)
![Multi-Arch](https://img.shields.io/badge/arch-amd64%20%7C%20arm64-success)
![License](https://img.shields.io/badge/license-AGPL--3.0-red) ![Self
Hosted](https://img.shields.io/badge/self--hosted-yes-green) ![GitHub
stars](https://img.shields.io/github/stars/oldany/dropmind)

## Stop losing things between devices.

DropMind is a **self-hosted capture inbox** for links, notes,
screenshots and files.

No folders. No decisions. No friction.

Just drop it --- and deal with it later.

------------------------------------------------------------------------

Most tools focus on organizing information.\
DropMind focuses on **capturing it instantly**, before it's lost.

👉 Phone → drop\
👉 DropMind → holds it\
👉 Desktop → process it

⚡ **Capture anything instantly --- no friction, no decisions.**

------------------------------------------------------------------------

## ⚡ See it in action (10 seconds)

Select text → save it\
No selection → save the page + optional note

Smart capture, no decisions.

![DropMind Demo](docs/demo_dropmind.gif)

------------------------------------------------------------------------

## 🌐 Works everywhere

Capture from any device, instantly:

-   iOS → via Shortcuts\
-   Android → via Share system\
-   Desktop → via bookmarklet

Same backend. Same flow. No friction.

------------------------------------------------------------------------

📖 **Documentation:** https://github.com/oldany/dropmind/wiki

------------------------------------------------------------------------

💬 **How are people using DropMind?**

I'm curious how others are integrating DropMind into their workflows.

If you're trying it or already using it, feel free to share your setup
or ideas in the discussion:

👉 [Join the
discussion](https://github.com/oldany/dropmind/discussions/3)

------------------------------------------------------------------------

## ✨ What you can capture

Quickly drop anything you don't want to lose:

-   links to read later\
-   screenshots from mobile\
-   files between devices\
-   quick notes\
-   ideas or reminders

### Core capabilities

-   simple message-style interface
-   send **text, links, images and files**
-   **multi-clipboard organization**
-   global search
-   **light and dark mode**
-   installable **PWA** (mobile & desktop)
-   **Android share support**
-   **Apple Shortcut support for instant sharing**
-   extremely lightweight
-   **Docker deployment**

### DropMind 2.0

DropMind 2.0 introduces a more modular frontend architecture, light/dark
mode, improved multi-selection and usability, and incremental background
detection of newly captured messages.

------------------------------------------------------------------------

💡 **Ideas or feedback welcome**

DropMind is intentionally minimal and focused on doing one thing well:
capturing things quickly.

If you have ideas, workflow suggestions, or integrations that could make
it more useful, feel free to open an issue or join the discussion.

👉 [Join the
discussion](https://github.com/oldany/dropmind/discussions/3)

------------------------------------------------------------------------

## 📸 Screenshots

### Desktop

![Desktop UI](docs/desktop.png)

### Mobile

![Mobile UI](docs/mobile.png)

------------------------------------------------------------------------

## 🍎 Apple Shortcut

DropMind can integrate with **Apple Shortcuts** to quickly send:

-   links
-   text
-   images
-   files

directly from **iOS and iPadOS**.

This makes DropMind behave like a **personal cross-device inbox**.

### Install the Shortcut

👉 **Download here:**\
[Add DropMind
Shortcut](https://www.icloud.com/shortcuts/bd25a3abcce048cea61ad8da6673dc95)

After installation:

1.  Open the Shortcut once to grant permissions\
2.  Set your DropMind server URL\
3.  Insert your API token\
4.  Choose your default clipboard (see "Find your Clipboard ID" in wiki
    under sharing section)

You're ready.

Fully local. Fully yours.

------------------------------------------------------------------------

## 🤖 Android Share

On Android you can send content directly to DropMind using the system
share menu.

Examples:

-   links from a browser
-   images
-   selected text

Select:

Share → DropMind

------------------------------------------------------------------------

## 🌐 Universal Capture (Bookmarklet)

Capture anything from any browser in one click.

-   Select text → save instantly\
-   No selection → save page (title + URL)\
-   Add a quick note → optional

👉 Works everywhere: desktop, mobile browsers, any OS\
👉 No extensions. No accounts.

------------------------------------------------------------------------

⚡ Quick setup

1.  Create a new bookmark\
2.  Paste the code into the URL field\
3.  Edit URL and token directly in the bookmark

------------------------------------------------------------------------

👉 Full instructions and troubleshooting:\
[📖 Bookmarklet
setup](https://github.com/oldany/dropmind/wiki/Sharing%E2%80%90to%E2%80%90DropMind)

------------------------------------------------------------------------

## 💡 Typical Workflow

1.  Find something interesting on your phone\
2.  **Drop it into DropMind**\
3.  Later open it on your computer\
4.  Keep it, move it elsewhere, or delete it

DropMind is **not a note-taking system**.

It is a **temporary capture space** for your digital thoughts.

Use it as the **front door for your ideas and resources**.

------------------------------------------------------------------------

## 🚀 Quick Start

Clone the repository:

``` bash
git clone https://github.com/oldany/dropmind
cd dropmind
```

Create your local frontend configuration from the template **before** starting the stack (the Compose file bind-mounts it read-only; if the file is missing, Docker may create a directory at that path):

``` bash
cp frontend/config.example.js frontend/config.js
```

Edit `frontend/config.js` and set a strong `API_TOKEN`:

``` js
window.DM_CONFIG = {
  API_TOKEN: "your-secure-token"
};
```

Set the **same token** as `DROPMIND_API_TOKEN` in `docker-compose.yml` (replace `your-api-token-here`). Both values must match. `config.js` is excluded from Git and from Docker images; it is mounted read-only into the frontend container by the Compose file. Do not commit it. `API_BASE_URL` is not used by the frontend (the UI calls `/api` on the same origin).

Start the stack:

``` bash
docker compose up -d
```

Open your browser:

    http://localhost:8080

That's it.

------------------------------------------------------------------------

## 🐳 Deploy with Prebuilt Docker Images (Recommended)

DropMind provides official multi-architecture Docker images (amd64 +
arm64) published on GitHub Container Registry.

This is the recommended way to deploy in production.

### Backend

``` bash
docker pull ghcr.io/oldany/dropmind-backend:latest
```

### Frontend

``` bash
docker pull ghcr.io/oldany/dropmind-frontend:latest
```

------------------------------------------------------------------------

### Example docker-compose (Production)

``` yaml
version: "3.9"

services:
  backend:
    image: ghcr.io/oldany/dropmind-backend:latest
    container_name: dropmind_backend
    volumes:
      - ./data/db:/data/db
      - ./data/attachments:/data/attachments
      - ./data/thumbs:/data/thumbs
      - ./data/previews:/data/previews
    ports:
      - "8000:8000"
    environment:
      - DROPMIND_API_TOKEN=your-secure-token
    restart: unless-stopped

  frontend:
    image: ghcr.io/oldany/dropmind-frontend:latest
    container_name: dropmind_frontend
    volumes:
      # REQUIRED with the prebuilt image: without this mount, config.js is
      # missing and every /api call returns 401. Not needed only if you
      # bind-mount the whole frontend/ folder from the host.
      - ./frontend/config.js:/usr/share/nginx/html/config.js:ro
    ports:
      - "8080:80"
    depends_on:
      - backend
    restart: unless-stopped
```

Create `frontend/config.js` from `frontend/config.example.js` as shown in the Quick Start and use the same token in `DROPMIND_API_TOKEN` and `API_TOKEN`.

------------------------------------------------------------------------

### 🔐 config.js Example

Create a `config.js` file inside the `frontend` folder:

``` js
window.DM_CONFIG = {
  API_TOKEN: "your-secure-token"
};
```

`API_BASE_URL` is not used by the frontend (the UI uses `/api` on the same origin). Keep `config.js` local and never commit it.

------------------------------------------------------------------------

## 🔐 Security, limits and data (2.0.2)

DropMind 2.0.2 includes backend and frontend security hardening. It remains a lightweight, single-user self-hosted inbox: no additional infrastructure is required for local/LAN use.

### Token and access

- `DROPMIND_API_TOKEN` is a single shared API token checked by the backend. The frontend receives the same token through `config.js`, which is served to browsers.
- **The client-side token is not user authentication.** Anyone who can reach the frontend can read `config.js` and use the API. Use DropMind on a trusted network, or add your own access control (for example TLS/authentication at a reverse proxy) if you expose it to untrusted networks or the Internet. Do not expose the backend port `8000` directly to the Internet.
- Port `8000` is published by the historical Compose file for compatibility with existing integrations (Shortcuts, bookmarklets, direct API clients). The UI and `/share` can be used through the frontend on port `8080`. If you do not need direct API access from other devices, restrict port `8000` at the host/firewall.
- `/docs`, `/redoc` and `/openapi.json` are disabled by default. Set `DROPMIND_ENABLE_DOCS=1` only if you need them.

### Uploads, file validation and abuse limits

- Supported `/share` file types: `.jpg`, `.jpeg`, `.png`, `.gif`, `.webp`, `.pdf`, `.txt`. Ordinary UI uploads block active/executable extensions (HTML, SVG, XML, JavaScript, PHP, executables, scripts, etc.).
- Default limits: `/share` file 25 MiB; UI upload 100 MiB; direct body upload 25 MiB; Nginx body limits 2 MiB (default API), 26 MiB (`/share` and direct upload), 101 MiB (`/api/messages/file`).
- Files are validated with magic-byte checks for known formats, stored under random UUID names, and served with `X-Content-Type-Options: nosniff` and safe `Content-Disposition` (inline only for safe image/PDF types; everything else is an attachment).
- Rate limits and quotas are in-memory per client IP: `/share` 10 requests/minute and 60/hour, daily share quota 200 MiB/IP, uploads 30/minute, and at least 200 MB free disk space are required. These limits reset on restart and are configurable through the `DROPMIND_*` environment variables in `backend/main.py` (`DROPMIND_MAX_SHARE_BYTES`, `DROPMIND_MAX_UPLOAD_BYTES`, `DROPMIND_MAX_DIRECT_BYTES`, `DROPMIND_RATE_SHARE_PER_MIN`, `DROPMIND_RATE_SHARE_PER_HOUR`, `DROPMIND_RATE_UPLOAD_PER_MIN`, `DROPMIND_SHARE_DAILY_QUOTA_BYTES`, `DROPMIND_MIN_FREE_DISK_MB`).
- `DROPMIND_TRUSTED_PROXIES` is empty by default. In that mode the backend ignores `X-Forwarded-For` and uses the direct peer address (behind Nginx, all clients share the frontend container bucket, which is more restrictive). If you run a trusted reverse proxy in front of DropMind, set it to the proxy source IP/CIDR; the frontend Nginx config also sends `X-Forwarded-For: $remote_addr` to the backend. Do not add ranges you do not control.
- The `/share` endpoint is intentionally anonymous (for Android/PWA share) and writes into the `main` clipboard within the limits above. If you do not use it, restrict access to DropMind at your network/reverse proxy.

### Frontend safety

- User-provided text, clipboard names, filenames, link labels and shared content are rendered as text/DOM nodes rather than raw HTML; external links accept only `http:` and `https:` and open with `noopener,noreferrer`; shared text is pre-filled and never auto-sent.

### Data, backup and restore

- The repository Compose persists data in named volumes: `dropmind_db` (`/data/db`), `dropmind_attachments` (`/data/attachments`), `dropmind_thumbs` (`/data/thumbs`) and `dropmind_previews` (`/data/previews`). The prebuilt example uses bind-mounted `./data/...` directories instead.
- To back up, stop the stack and copy the data directories or volumes (`docker compose down` is safe; it does not remove named volumes). To restore, put the files back into the same volumes/directories and start the stack with `docker compose up -d`.
- Upgrading preserves existing `dropmind_db` and `dropmind_attachments` volumes; missing thumbnails/previews are regenerated from attachments at startup when Pillow is available.

------------------------------------------------------------------------

⭐ If DropMind fits your workflow, consider starring the repo.

------------------------------------------------------------------------

## 🧠 Philosophy

Your thoughts are personal.\
Your memory system should be too.

Many people use:

-   Telegram "Saved Messages"
-   email
-   cloud notes

to move things between devices.

DropMind provides a **self‑hosted alternative focused on quick
capture**.

Simple. Private. Always available.

------------------------------------------------------------------------

## 🤖 Human + AI Development

DropMind was created by a human with the assistance of AI tools.

AI helped accelerate development, but the **idea, direction and design
decisions were human‑driven**.

------------------------------------------------------------------------

## 🛣 Roadmap

DropMind is developed in my free time, primarily to solve my own
personal workflow needs.

Because of this, there are no fixed timelines or guaranteed features.
Development happens when time and ideas align.

Current areas I may explore in future releases:

### Capture & workflow improvements

-   Temporary clipboards with automatic expiration
-   Improved link parsing and smart cards

### Integrations

-   API / webhook ingestion for external tools
-   Automation integrations (Shortcuts, scripts, etc.)

### UI & usability

-   Drag & drop support for desktop uploads
-   Live drop / quick file capture
-   Further small UX improvements

### Architecture

-   ~~Frontend refactoring and modularization~~ --- Done

The frontend has been modularized as part of DropMind 2.0. Future
architectural changes will focus on maintainability and reusability,
without adding unnecessary complexity.

------------------------------------------------------------------------

## Why AGPL?

To ensure that DropMind remains open if modified and offered as a public
service. To prevent closed commercial forks of DropMind while keeping
the project fully open.

------------------------------------------------------------------------

## 📜 License

DropMind is licensed under the GNU Affero General Public License v3.0
(AGPL-3.0).

You are free to use, modify and self-host it.

If you modify DropMind and deploy it publicly, you must release your
changes under the same license.

------------------------------------------------------------------------

## Support

DropMind is developed in spare time.

If you find it useful, you can support development:

☕ https://ko-fi.com/oldany

------------------------------------------------------------------------

## 🌊 Drop it. Own it. Move on.
