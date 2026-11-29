"""SSRF kanarya dinleyicisi (ayrı, küçük servis). Çalıştırma:

    uvicorn launchcheck.canary.app:app --host 0.0.0.0 --port 8090 --proxy-headers

Caddy `*.oob.<alan>` isteklerini buraya yönlendirir (ana uygulamadan ayrı origin ve port).
"""
