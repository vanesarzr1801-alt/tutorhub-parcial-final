"""Sonda CLI para HEALTHCHECK de Docker Compose: falla con código != 0 si /health/ready != 200."""

import sys
import urllib.request

puerto = sys.argv[1] if len(sys.argv) > 1 else "8000"
urllib.request.urlopen(f"http://localhost:{puerto}/health/ready", timeout=2)
