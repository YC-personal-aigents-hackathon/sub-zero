"""Every mock gym is reachable by slug or brand, even when the caller imported only
adapters.irongym (as agent/runtime.py did before lazy registration)."""
import pytest

from adapters import base, irongym  # noqa: F401  (same imports as agent/runtime.py)
from agent.track import adapter_for
from mocksites.variants import SITES


@pytest.mark.parametrize("slug", list(SITES))
def test_brand_and_slug_find_the_same_adapter(slug):
    site = SITES[slug]
    by_brand = base.get(site.name)
    by_slug = base.get(slug)
    by_tracked_name = base.get(adapter_for(site.name))
    assert by_brand is by_slug is by_tracked_name and by_brand.name == slug
    assert by_brand.has_online_route == site.has_online_route
    assert by_brand.billing_url.endswith(f"/{slug}/billing")


def test_unknown_service_is_a_clear_error():
    with pytest.raises(KeyError, match="no site adapter"):
        base.get(adapter_for("Netflix"))
