#!/usr/bin/env bash
# =============================================================================
#  setup.sh — EduMind OS v3.7
#  One-shot setup script: venv, dependencies, Ollama check, PWA icons.
#
#  Usage:
#    chmod +x setup.sh
#    ./setup.sh            # full setup
#    ./setup.sh --skip-test  # skip pytest at the end
# =============================================================================

set -euo pipefail

# ── Colours ───────────────────────────────────────────────────────────────────
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
CYAN='\033[0;36m'
BOLD='\033[1m'
RESET='\033[0m'

ok()   { echo -e "${GREEN}✔${RESET}  $*"; }
info() { echo -e "${BLUE}ℹ${RESET}  $*"; }
warn() { echo -e "${YELLOW}⚠${RESET}  $*"; }
fail() { echo -e "${RED}✘${RESET}  $*"; }
step() { echo -e "\n${BOLD}${CYAN}══ $* ══${RESET}"; }

# ── Args ──────────────────────────────────────────────────────────────────────
SKIP_TEST=false
for arg in "$@"; do
    [[ "$arg" == "--skip-test" ]] && SKIP_TEST=true
done

# ── Directories ───────────────────────────────────────────────────────────────
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="${SCRIPT_DIR}/.venv"
DATA_DIR="${SCRIPT_DIR}/data"
STATIC_DIR="${SCRIPT_DIR}/static"
ICONS_DIR="${STATIC_DIR}/icons"

echo -e "${BOLD}"
echo "  ╔════════════════════════════════════════╗"
echo "  ║       EduMind OS v3.7  — Setup        ║"
echo "  ╚════════════════════════════════════════╝"
echo -e "${RESET}"

# ── 0. Pre-flight checks ──────────────────────────────────────────────────────
step "Pre-flight checks"

if ! command -v python3 &>/dev/null; then
    fail "python3 not found. Please install Python 3.10+."
    exit 1
fi

PY_VER=$(python3 -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')")
PY_MAJOR=$(echo "$PY_VER" | cut -d. -f1)
PY_MINOR=$(echo "$PY_VER" | cut -d. -f2)

if [[ "$PY_MAJOR" -lt 3 ]] || { [[ "$PY_MAJOR" -eq 3 ]] && [[ "$PY_MINOR" -lt 10 ]]; }; then
    fail "Python 3.10+ required (found $PY_VER)."
    exit 1
fi
ok "Python $PY_VER detected."

# ── 1. Create virtual environment ─────────────────────────────────────────────
step "Python virtual environment"

if [[ -d "$VENV_DIR" ]]; then
    info "Existing venv found at .venv — reusing."
else
    python3 -m venv "$VENV_DIR"
    ok "Virtual environment created at .venv"
fi

# Activate
source "${VENV_DIR}/bin/activate"
ok "Virtual environment activated."

# ── 2. Upgrade pip silently ───────────────────────────────────────────────────
pip install --quiet --upgrade pip
ok "pip upgraded."

# ── 3. Install Python dependencies ───────────────────────────────────────────
step "Installing Python dependencies"

if [[ -f "${SCRIPT_DIR}/requirements.txt" ]]; then
    info "Installing packages from requirements.txt (this may take a few minutes on first run)…"
    pip install --quiet -r "${SCRIPT_DIR}/requirements.txt"
    ok "All Python packages installed."
else
    fail "requirements.txt not found!"
    exit 1
fi

# ── 4. Create required directories ───────────────────────────────────────────
step "Creating directories"

mkdir -p "${DATA_DIR}"
mkdir -p "${ICONS_DIR}"
ok "data/  static/icons/  created."

# ── 5. Download embedding model (cache warm-up) ───────────────────────────────
step "Embedding model warm-up"

info "Pre-loading sentence-transformers/all-MiniLM-L6-v2 …"
python3 - <<'PYEOF'
from sentence_transformers import SentenceTransformer
model = SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2")
# Quick sanity-check inference
_ = model.encode(["EduMind OS ready."])
print("  Model loaded OK.")
PYEOF
ok "Embedding model cached and verified."

# ── 6. Generate PWA icons ─────────────────────────────────────────────────────
step "Generating PWA icons"

python3 - <<'PYEOF'
import sys, os
from pathlib import Path

icons_dir = Path(__file__.rsplit("/setup.sh", 1)[0]) / "static" / "icons"

# Resolve relative to CWD (bash heredoc runs in script's dir)
icons_dir = Path(os.environ.get("ICONS_DIR", "static/icons"))
icons_dir.mkdir(parents=True, exist_ok=True)

sizes = [192, 512]

try:
    from PIL import Image, ImageDraw, ImageFont

    BG_COLOR   = (37, 99, 235)   # Tailwind blue-600
    TEXT_COLOR = (255, 255, 255)

    for size in sizes:
        out = icons_dir / f"icon-{size}x{size}.png"
        if out.exists():
            print(f"  {out.name} already exists — skipping.")
            continue

        img  = Image.new("RGB", (size, size), BG_COLOR)
        draw = ImageDraw.Draw(img)

        # Draw centred "EM" text (scale font to ~40% of icon size)
        font_size = int(size * 0.40)
        try:
            font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", font_size)
        except Exception:
            try:
                font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", font_size)
            except Exception:
                font = ImageFont.load_default()

        text = "EM"
        bbox = draw.textbbox((0, 0), text, font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        draw.text(((size - tw) / 2, (size - th) / 2), text, fill=TEXT_COLOR, font=font)
        img.save(str(out), "PNG")
        print(f"  Generated {out.name} ({size}×{size}).")

    print("  Icons generated with Pillow ✔")

except ImportError:
    # Fallback: minimal 1×1 placeholder PNG (valid file, installable PWA)
    import base64
    # Tiny blue 1×1 PNG (base64)
    TINY_PNG_B64 = (
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhf"
        "DwAChwGA60e6kgAAAABJRU5ErkJggg=="
    )
    for size in sizes:
        out = icons_dir / f"icon-{size}x{size}.png"
        if out.exists():
            continue
        out.write_bytes(base64.b64decode(TINY_PNG_B64))
        print(f"  Created placeholder {out.name} (Pillow not available).")
    print("  NOTE: Install Pillow for proper icons: pip install Pillow")

PYEOF
ok "PWA icons ready in static/icons/."

# ── 6b. Download frontend libraries (CDN fallback to local) ─────────────────
step "Downloading frontend libraries (Tailwind, Chart.js, Lucide)"
python3 download.py
ok "Frontend libraries downloaded to static/js/lib/"

# ── 7. Write manifest.json ────────────────────────────────────────────────────
step "PWA manifest.json"

MANIFEST_PATH="${STATIC_DIR}/manifest.json"

if [[ -f "$MANIFEST_PATH" ]]; then
    info "manifest.json already exists — skipping."
else
    cat > "$MANIFEST_PATH" <<'JSON'
{
  "name": "EduMind OS",
  "short_name": "EduMind",
  "description": "Personal AI study assistant — RAG Q&A, quizzes, spaced repetition.",
  "start_url": "/",
  "display": "standalone",
  "background_color": "#ffffff",
  "theme_color": "#2563eb",
  "orientation": "any",
  "icons": [
    {
      "src": "/static/icons/icon-192x192.png",
      "sizes": "192x192",
      "type": "image/png",
      "purpose": "any maskable"
    },
    {
      "src": "/static/icons/icon-512x512.png",
      "sizes": "512x512",
      "type": "image/png",
      "purpose": "any maskable"
    }
  ]
}
JSON
    ok "manifest.json written."
fi

# ── 8. Write service-worker.js ────────────────────────────────────────────────
step "PWA service-worker.js"

SW_PATH="${STATIC_DIR}/service-worker.js"

if [[ -f "$SW_PATH" ]]; then
    info "service-worker.js already exists — skipping."
else
    cat > "$SW_PATH" <<'JS'
// service-worker.js — EduMind OS v3.7
// Cache strategy:
//   • Static assets  → Cache First (fast loads, offline support)
//   • API calls      → Network First (fresh data when online)

const CACHE_NAME = 'edumind-v3.7.0';

const STATIC_ASSETS = [
  '/',
  '/static/manifest.json',
  '/static/icons/icon-192x192.png',
  '/static/icons/icon-512x512.png',
];

// ── Install: pre-cache static assets ─────────────────────────────────────────
self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => {
      console.log('[SW] Pre-caching static assets');
      return cache.addAll(STATIC_ASSETS.filter(Boolean));
    })
  );
  self.skipWaiting();
});

// ── Activate: clean up old caches ────────────────────────────────────────────
self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(
        keys
          .filter((k) => k !== CACHE_NAME)
          .map((k) => {
            console.log('[SW] Deleting old cache:', k);
            return caches.delete(k);
          })
      )
    )
  );
  self.clients.claim();
});

// ── Fetch: route requests ─────────────────────────────────────────────────────
self.addEventListener('fetch', (event) => {
  const { request } = event;
  const url = new URL(request.url);

  // Never cache non-GET requests or cross-origin requests
  if (request.method !== 'GET' || url.origin !== self.location.origin) {
    return;
  }

  // API calls → Network First
  if (url.pathname.startsWith('/health') ||
      url.pathname.startsWith('/documents') ||
      url.pathname.startsWith('/qa') ||
      url.pathname.startsWith('/quiz') ||
      url.pathname.startsWith('/review') ||
      url.pathname.startsWith('/tasks') ||
      url.pathname.startsWith('/status') ||
      url.pathname.startsWith('/concepts')) {
    event.respondWith(networkFirst(request));
    return;
  }

  // Static assets → Cache First
  event.respondWith(cacheFirst(request));
});

// ── Strategies ────────────────────────────────────────────────────────────────

async function cacheFirst(request) {
  const cached = await caches.match(request);
  if (cached) return cached;
  try {
    const response = await fetch(request);
    if (response.ok) {
      const cache = await caches.open(CACHE_NAME);
      cache.put(request, response.clone());
    }
    return response;
  } catch {
    return new Response('Offline — resource not cached.', { status: 503 });
  }
}

async function networkFirst(request) {
  try {
    const response = await fetch(request);
    return response;
  } catch {
    const cached = await caches.match(request);
    if (cached) return cached;
    return new Response(
      JSON.stringify({ detail: 'Offline — no cached response available.' }),
      { status: 503, headers: { 'Content-Type': 'application/json' } }
    );
  }
}
JS
    ok "service-worker.js written."
fi

# ── 9. Write minimal index.html placeholder ───────────────────────────────────
step "Frontend placeholder"

INDEX_PATH="${STATIC_DIR}/index.html"

if [[ -f "$INDEX_PATH" ]]; then
    info "index.html already exists — skipping."
else
    cat > "$INDEX_PATH" <<'HTML'
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>EduMind OS</title>
  <link rel="manifest" href="/static/manifest.json" />
  <meta name="theme-color" content="#2563eb" />
  <style>
    *{box-sizing:border-box;margin:0;padding:0}
    body{
      font-family:system-ui,sans-serif;
      background:#0f172a;color:#e2e8f0;
      min-height:100vh;display:flex;
      align-items:center;justify-content:center;
      flex-direction:column;gap:1rem;text-align:center;padding:2rem
    }
    h1{font-size:2rem;color:#2563eb}
    p{color:#94a3b8;max-width:40ch}
    a{color:#60a5fa;text-decoration:none}
    .badge{
      background:#1e3a5f;padding:.4rem 1rem;border-radius:9999px;
      font-size:.85rem;color:#93c5fd;margin:.25rem
    }
  </style>
</head>
<body>
  <h1>🧠 EduMind OS</h1>
  <p>Backend is running. Full dashboard coming soon.</p>
  <div>
    <span class="badge">v3.7.0</span>
    <span class="badge" id="status-badge">checking…</span>
  </div>
  <p><a href="/docs">API Docs (Swagger)</a> &nbsp;·&nbsp; <a href="/health">Health</a></p>

  <script>
    // Service-worker registration
    if ('serviceWorker' in navigator) {
      navigator.serviceWorker.register('/static/service-worker.js')
        .then(() => console.log('[EduMind] Service worker registered.'))
        .catch((err) => console.warn('[EduMind] SW registration failed:', err));
    }

    // Live health badge
    async function checkHealth() {
      const badge = document.getElementById('status-badge');
      try {
        const r = await fetch('/health');
        const d = await r.json();
        badge.textContent = `Status: ${d.status}`;
        badge.style.background = d.status === 'ok' ? '#14532d' : '#7c2d12';
        badge.style.color = d.status === 'ok' ? '#86efac' : '#fca5a5';
      } catch {
        badge.textContent = 'offline';
        badge.style.background = '#7c2d12';
        badge.style.color = '#fca5a5';
      }
    }
    checkHealth();
    setInterval(checkHealth, 30_000);
  </script>
</body>
</html>
HTML
    ok "index.html placeholder written."
fi

# ── 10. Check Ollama ──────────────────────────────────────────────────────────
step "Ollama check"

OLLAMA_RUNNING=false

if command -v ollama &>/dev/null; then
    ok "ollama CLI found."
    # Check if daemon is reachable
    if curl -sf "http://localhost:11434/api/tags" &>/dev/null; then
        ok "Ollama daemon is running."
        OLLAMA_RUNNING=true
    else
        warn "Ollama is installed but daemon is not running."
        info "Starting Ollama daemon in background…"
        ollama serve &>/dev/null &
        OLLAMA_PID=$!
        sleep 3
        if curl -sf "http://localhost:11434/api/tags" &>/dev/null; then
            ok "Ollama daemon started (PID $OLLAMA_PID)."
            OLLAMA_RUNNING=true
        else
            warn "Could not start Ollama automatically."
        fi
    fi
else
    warn "Ollama not found on PATH."
    echo ""
    info "Install Ollama:"
    echo "   macOS / Linux:  curl -fsSL https://ollama.ai/install.sh | sh"
    echo "   Windows:        https://ollama.ai/download"
    echo ""
fi

if $OLLAMA_RUNNING; then
    step "Pulling qwen2.5 model"
    if ollama list 2>/dev/null | grep -q "qwen2.5"; then
        ok "qwen2.5 already pulled — skipping download."
    else
        info "Pulling qwen2.5 (≈4.7 GB — please wait)…"
        ollama pull qwen2.5
        ok "qwen2.5 pulled successfully."
    fi
else
    warn "Skipping qwen2.5 pull — start Ollama and run: ollama pull qwen2.5"
fi

# ── 11. Run tests (optional) ──────────────────────────────────────────────────
if $SKIP_TEST; then
    warn "Skipping pytest (--skip-test flag)."
else
    step "Running pytest"
    if [[ -d "${SCRIPT_DIR}/tests" ]]; then
        python3 -m pytest "${SCRIPT_DIR}/tests" -v --tb=short || {
            warn "Some tests failed — check output above."
        }
    else
        info "No tests/ directory yet — skipping pytest."
    fi
fi

# ── Done ──────────────────────────────────────────────────────────────────────
echo ""
echo -e "${BOLD}${GREEN}"
echo "  ╔════════════════════════════════════════╗"
echo "  ║         Setup Complete! 🎉             ║"
echo "  ╚════════════════════════════════════════╝"
echo -e "${RESET}"
echo -e "  Start the server:"
echo -e "    ${CYAN}source .venv/bin/activate${RESET}"
echo -e "    ${CYAN}python main.py${RESET}"
echo ""
echo -e "  Then open:  ${BLUE}http://localhost:8000${RESET}"
echo -e "  API docs:   ${BLUE}http://localhost:8000/docs${RESET}"
echo -e "  Health:     ${BLUE}http://localhost:8000/health${RESET}"
echo ""
