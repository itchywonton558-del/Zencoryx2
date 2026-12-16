"""Pure fail-closed predicate for enabling authenticated Kalshi demo orders."""
from urllib.parse import urlsplit


DEMO_HOSTS = {"external-api.demo.kalshi.co", "demo-api.kalshi.co"}


def demo_ordering_enabled(config_toggle: bool, client) -> bool:
    """Require the strategy toggle, signing credentials, and an HTTPS demo URL."""
    parsed = urlsplit(getattr(client, "base_url", ""))
    return bool(
        config_toggle
        and getattr(client, "api_key_id", "")
        and getattr(client, "private_key", None) is not None
        and parsed.scheme == "https"
        and parsed.hostname in DEMO_HOSTS
        and parsed.path.rstrip("/").endswith("/trade-api/v2")
    )
