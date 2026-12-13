"""Every mock gym is reachable by slug or by the brand a user types (agent/track.py), even when
the caller imported only adapters.irongym (as agent/runtime.py does)."""
import pytest

from adapters import base, irongym  # noqa: F401  (same imports as agent/runtime.py)
from agent.track import adapter_for
from mocksites.variants import SITES


@pytest.mark.parametrize("slug", list(SITES))
def test_brand_and_slug_find_the_same_adapter(slug):
    site = SITES[slug]
    by_brand = base.get(adapter_for(site.name))          # what track.py stores on the subscription
    assert by_brand is base.get(slug) and by_brand.name == slug
    assert by_brand.has_online_route == site.has_online_route
    assert by_brand.billing_url.endswith(f"/{slug}/billing")


def test_unknown_service_is_a_clear_error():
    with pytest.raises(KeyError, match="no site adapter"):
        base.get(adapter_for("Netflix"))
