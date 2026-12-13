"""IronGym adapter (T014), the baseline mock site. Owner: sumanthvelagala.

Base URL comes from MOCKSITE_URL (default http://localhost:8001; set it to the public tunnel
URL when the cloud browser is used). All parsing is inherited from SiteAdapter: the mock
site's data-testid markers are the same on every variant.
"""

import os

from adapters.base import SiteAdapter, host_of, register


class MockGymAdapter(SiteAdapter):
    def __init__(self, slug: str, has_online_route: bool = True, base_url: str = "") -> None:
        super().__init__()
        base = (base_url or os.getenv("MOCKSITE_URL", "http://localhost:8001")).rstrip("/")
        root = f"{base}/{slug}"
        self.name = slug
        self.domain = host_of(base)
        self.login_url = f"{root}/login"
        self.start_url = f"{root}/account"
        self.billing_url = f"{root}/billing"
        self.confirm_url = f"{root}/cancel/confirm"
        self.route_url = f"{root}/cancel/route"
        self.has_online_route = has_online_route


IRONGYM = register(MockGymAdapter("irongym"))
