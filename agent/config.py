"""Environment-only config; launchers load credentials explicitly."""
import os


REQUIRED = ["OPENAI_API_KEY", "SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY", "NOTTE_API_KEY", "TRACEROOT_API_KEY"]


def get(name: str, default: str | None = None) -> str:
    v = os.getenv(name, default)
    if v is None or v == "":
        raise RuntimeError(f"missing env var {name} (see .env.example)")
    return v


def missing() -> list[str]:
    return [k for k in REQUIRED if not os.getenv(k)]


if __name__ == "__main__":
    print("missing:", missing() or "none")


def known_credentials() -> tuple[str, ...]:
    """Process secrets for leak detection; never return these through an API."""
    return tuple(os.environ[name] for name in ("OPENAI_API_KEY", "SUPABASE_SERVICE_ROLE_KEY", "NOTTE_API_KEY", "TRACEROOT_API_KEY", "PHOTON_API_KEY") if os.environ.get(name))
