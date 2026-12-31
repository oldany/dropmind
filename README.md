# DropMind

![Docker](https://img.shields.io/badge/Docker-ready-blue)
![Multi-Arch](https://img.shields.io/badge/arch-amd64%20%7C%20arm64-success)
![License](https://img.shields.io/badge/license-AGPL--3.0-red)
![Self Hosted](https://img.shields.io/badge/self--hosted-yes-green)
![GitHub stars](https://img.shields.io/github/stars/oldany/dropmind)
[![Website](https://img.shields.io/badge/website-dropmind.eu-blue)](https://dropmind.eu)

**Your personal, self-hosted capture inbox.**

Capture links, notes, screenshots and files from your devices. Keep everything in one place and decide what to do with it later.

🌐 [Explore the official website → https://dropmind.eu](https://dropmind.eu)

✨ *Something new is taking shape: a new way to connect DropMind with your own AI agents. More on this below.*

No folders. No decisions. No friction.

**Drop it. Own it. Move on.**

---

## ⚡ See DropMind in action

Select text → save it.

No selection → save the page, with an optional note.

Smart capture, no decisions.

![DropMind Demo](docs/demo_dropmind.gif)

---

## ✨ What you can capture

Quickly drop anything you don't want to lose:

- Links to read later.
- Screenshots and images from mobile.
- Files between devices.
- Quick notes.
- Ideas and reminders.

### Core capabilities

- Simple message-style interface.
- Text, links, images and file uploads.
- Multi-clipboard organization.
- Global search.
- Light and dark themes.
- Installable PWA for mobile and desktop.
- Android system share support.
- Apple Shortcuts integration.
- Universal browser bookmarklet.
- Lightweight self-hosted architecture.
- Docker deployment.

## 📱 Capture from anywhere

### Apple Shortcut

Send links, text, images and files directly from iOS and iPadOS.

👉 [Add DropMind Shortcut](https://www.icloud.com/shortcuts/bd25a3abcce048cea61ad8da6673dc95)

After installation:

1. Open the Shortcut once to grant permissions.
2. Set your DropMind server URL.
3. Insert your API token.
4. Choose your default clipboard. See the wiki for instructions.

### Android Share

Send content directly from the Android system share menu.

Examples include links, images and selected text.

Select:

`Share → DropMind`

### Universal Capture — Bookmarklet

Capture content from practically any browser, without installing an extension.

- Select text → save it instantly.
- No selection → save the page title and URL.
- Add an optional quick note.

👉 [Bookmarklet setup and instructions](https://github.com/oldany/dropmind/wiki/Sharing%E2%80%90to%E2%80%90DropMind)

---

## 📸 Screenshots

### Desktop

![Desktop UI](docs/desktop.png)

### Mobile

![Mobile UI](docs/mobile.png)

---

## 💡 The DropMind workflow

1. Find something interesting on your phone.
2. Drop it into DropMind.
3. Open it later on your computer.
4. Keep it, move it elsewhere, or delete it.

DropMind is **not a note-taking system**.

It is a temporary capture space for your digital thoughts: the front door for your ideas and resources.

---

## 🚀 Quick Start

Clone the repository:

```bash
git clone https://github.com/oldany/dropmind
cd dropmind
```

Create your local frontend configuration from the template before starting the stack:

```bash
cp frontend/config.example.js frontend/config.js
```

Edit `frontend/config.js` and set a strong API token:

```js
window.DM_CONFIG = {
  API_TOKEN: "your-secure-token"
};
```

Set the same token as `DROPMIND_API_TOKEN` in `docker-compose.yml`, replacing the example value.

Both values must match.

`config.js` is excluded from Git and Docker images. Do not commit it.

Start the stack:

```bash
docker compose up -d
```

Open:

```text
http://localhost:8080
```

That's it.

## 🐳 Prebuilt Docker Images

Official multi-architecture images (amd64 and arm64) are published on GitHub Container Registry.

**Backend**

```bash
docker pull ghcr.io/oldany/dropmind-backend:latest
```

**Frontend**

```bash
docker pull ghcr.io/oldany/dropmind-frontend:latest
```

### Example docker-compose (Prebuilt Images)

Create `frontend/config.js` from `frontend/config.example.js` as shown in the Quick Start before starting the stack, and use the same token for `API_TOKEN` in `config.js` and `DROPMIND_API_TOKEN` in the Compose file. The frontend requires the read-only `config.js` mount; without it, API calls return 401. Keep `config.js` local and never commit it.

```yaml
version: "3.9"

services:
  backend:
    image: ghcr.io/oldany/dropmind-backend:latest
    container_name: dropmind-backend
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
    container_name: dropmind-frontend
    volumes:
      - ./frontend/config.js:/usr/share/nginx/html/config.js:ro
    ports:
      - "8080:80"
    depends_on:
      - backend
    restart: unless-stopped
```

For additional configuration details, see the [project wiki](https://github.com/oldany/dropmind/wiki).

---

## 🔐 Security, limits and data

DropMind is designed as a lightweight, single-user self-hosted inbox. No additional infrastructure is required for trusted local or LAN use.

### Token and access

- `DROPMIND_API_TOKEN` is a single shared API token checked by the backend. The frontend receives the same token through `config.js`, which is served to browsers.
- **The client-side token is not user authentication.** Anyone who can reach the frontend can read `config.js` and use the API.
- Use DropMind on a trusted network, or add your own access control (for example TLS and authentication at a reverse proxy) when exposing it to untrusted networks or the Internet.
- Port `8000` is published by the historical Compose configuration for compatibility with existing integrations such as Shortcuts, bookmarklets and direct API clients; the UI and `/share` can be used through the frontend on port `8080`. Do not expose port `8000` directly to the Internet; if direct API access is not needed, restrict it at the host or firewall.
- `/docs`, `/redoc` and `/openapi.json` are disabled by default. Set `DROPMIND_ENABLE_DOCS=1` only if you need them.
- Leave `DROPMIND_TRUSTED_PROXIES` empty unless DropMind runs behind a trusted reverse proxy; if needed, set it to the proxy source IP/CIDR. The frontend Nginx configuration sends `X-Forwarded-For: $remote_addr` to the backend, and with the default empty value the backend uses the direct peer address.

### Uploads, file validation and limits

- Supported `/share` file types: `.jpg`, `.jpeg`, `.png`, `.gif`, `.webp`, `.pdf`, `.txt`. Ordinary UI uploads block active and executable extensions (HTML, SVG, XML, JavaScript, PHP, executables, scripts, etc.).
- Default limits: `/share` file 25 MiB; UI upload 100 MiB; direct body upload 25 MiB; Nginx body limits 2 MiB (default API), 26 MiB (`/share` and direct upload), 101 MiB (`/api/messages/file`).
- Files are validated with magic-byte checks for known formats, stored under random UUID names, and served with `X-Content-Type-Options: nosniff` and safe `Content-Disposition` (inline only for safe image/PDF types; everything else is an attachment).
- Rate limits and quotas are in-memory per client IP: `/share` 10 requests/minute and 60/hour, daily share quota 200 MiB/IP, uploads 30/minute, and at least 200 MB free disk space are required. These limits reset on restart and are configurable through the `DROPMIND_*` environment variables in `backend/main.py`.
- The `/share` endpoint is intentionally anonymous for Android/PWA sharing and writes into the `main` clipboard within the limits above. If you do not use it, restrict access to DropMind at your network or reverse proxy.

### Frontend safety

- User-provided text, clipboard names, filenames, link labels and shared content are rendered as text/DOM nodes rather than raw HTML; external links accept only `http:` and `https:` and open with `noopener,noreferrer`; shared text is pre-filled and never auto-sent.

### Data, backup and restore

The repository Compose configuration persists data in named volumes:

- `dropmind_db` (`/data/db`)
- `dropmind_attachments` (`/data/attachments`)
- `dropmind_thumbs` (`/data/thumbs`)
- `dropmind_previews` (`/data/previews`)

The prebuilt example uses bind-mounted `./data/db`, `./data/attachments`, `./data/thumbs` and `./data/previews` directories instead.

**Backup and restore with bind-mounted `./data` directories**

Stop the stack first so the SQLite database is consistent, then archive the `data` directory:

```bash
docker compose down
tar czf "dropmind-backup-$(date +%F).tar.gz" data/
```

Restore the archive into the same project directory and start the stack:

```bash
docker compose down
tar xzf dropmind-backup-YYYY-MM-DD.tar.gz
docker compose up -d
```

**Backup and restore with named volumes**

With the repository Compose file, the named volumes are project-prefixed. With the default Compose project name (`dropmind`), they are `dropmind_dropmind_db`, `dropmind_dropmind_attachments`, `dropmind_dropmind_thumbs` and `dropmind_dropmind_previews`; check `docker volume ls` if you use a different project name. Stop the stack and archive the four volumes with a temporary helper container:

```bash
docker compose down
docker run --rm \
  -v dropmind_dropmind_db:/data/db:ro \
  -v dropmind_dropmind_attachments:/data/attachments:ro \
  -v dropmind_dropmind_thumbs:/data/thumbs:ro \
  -v dropmind_dropmind_previews:/data/previews:ro \
  -v "$PWD":/backup \
  alpine tar czf /backup/dropmind-backup.tar.gz -C /data db attachments thumbs previews
```

Restore the archive into the same volumes and restart:

```bash
docker compose down
docker run --rm \
  -v dropmind_dropmind_db:/data/db \
  -v dropmind_dropmind_attachments:/data/attachments \
  -v dropmind_dropmind_thumbs:/data/thumbs \
  -v dropmind_dropmind_previews:/data/previews \
  -v "$PWD":/backup \
  alpine tar xzf /backup/dropmind-backup.tar.gz -C /data
docker compose up -d
```

`docker compose down` stops and removes containers and the network but keeps named volumes and host bind directories. Adding `-v` (`docker compose down -v`) also removes the named volumes and their data permanently; host bind directories are not removed by Compose. Upgrading preserves existing `dropmind_db` and `dropmind_attachments` volumes; missing thumbnails and previews are regenerated from attachments at startup when Pillow is available.

---

## 🤖 Introducing DropMind MCP

### Connect AI tools to your personal DropMind workspace.

DropMind MCP is a separate, optional commercial product currently in development.

It is a standalone MCP server that connects compatible AI clients to your own DropMind instance. It communicates with DropMind exclusively through DropMind's HTTP API: it does not access DropMind's SQLite database or filesystem directly.

The goal is simple: make the content you capture in DropMind accessible to your AI tools, while keeping your personal workspace under your control.

**What it brings:**

- 7 MCP tools: 5 for reading content (including attachments) and 2 for creating messages and clipboards.
- STDIO and Streamable HTTP transports.
- Credential and permission management.
- Integrated administration interface.
- Standalone and Docker deployment.

**Development status:** In development.

**Indicative pricing:** €15+ minimum, €20 suggested. One-time payment, no subscription.

No payment or purchase commitment is required to join the waiting list. There is currently no promised release date.

👉 **[Join the DropMind MCP waiting list](https://tally.so/r/EqLaMA)**

Learn more on the [official DropMind website](https://dropmind.eu/#mcp).

*DropMind remains free and open source under AGPL-3.0. DropMind MCP is a separate commercial product.*

---

## 📖 Documentation and community

- **[Official website](https://dropmind.eu)**
- **[Project wiki](https://github.com/oldany/dropmind/wiki)**
- **[GitHub Discussions](https://github.com/oldany/dropmind/discussions)**
- **[Report an issue](https://github.com/oldany/dropmind/issues)**

Have an interesting workflow, idea or integration? Share it in Discussions.

👉 [Join the conversation](https://github.com/oldany/dropmind/discussions/3)

---

## 📦 Latest release

**DropMind 2.0.2**

The latest release includes security hardening, improved upload validation and limits, and frontend safety improvements.

DropMind continues to evolve incrementally, with a focus on reliability, usability and keeping the project lightweight.

See the [GitHub releases](https://github.com/oldany/dropmind/releases) for release history.

---

## 🧠 Philosophy

Your thoughts are personal.

Your capture space should be too.

Many people use messaging apps, email or cloud notes to move things between devices. DropMind offers a self-hosted alternative focused on quick capture and personal control.

Simple. Private. Always available.

---

## Human + AI Development

DropMind was created by a human with the assistance of AI tools.

AI helped accelerate development, while the idea, direction and design decisions remained human-driven.

---

## 🛣 Roadmap

DropMind is developed in spare time, primarily to solve real personal workflow needs.

There are no fixed timelines or guaranteed features. Development happens when time and ideas align.

Areas that may evolve:

- Temporary clipboards and automatic expiration.
- Improved link parsing and smart cards.
- API and webhook ingestion.
- Automation integrations.
- Drag and drop support.
- Further usability improvements.

---

## 📜 License

DropMind is licensed under the **GNU Affero General Public License v3.0 (AGPL-3.0)**.

You are free to use, modify and self-host it.

If you modify DropMind and deploy it publicly, you must release your changes under the same license.

---

## ☕ Support

DropMind is an independent project developed in spare time.

If you find it useful, you can support its development:

[Ko-fi — support DropMind](https://ko-fi.com/oldany)

---

**Drop it. Own it. Move on.**
