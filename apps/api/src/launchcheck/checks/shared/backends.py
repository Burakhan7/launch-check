"""Herkese açık backend işaretleri (Faz 1 meta + Faz 3 keşif). Saf düzenli ifadeler."""

import re

SUPABASE_URL_RE = re.compile(r"https://([a-z0-9]{20})\.supabase\.co")
FIREBASE_PROJECT_RE = re.compile(r"""projectId["']?\s*[:=]\s*["']([a-z0-9-]{4,40})["']""")
