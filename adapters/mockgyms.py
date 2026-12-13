"""Adapters for every mock-site variant (T037/T038). Owner: sumanthvelagala.

All mock gyms share the same markers, so one generic adapter per site is enough:
    from adapters import base, mockgyms
    a = base.get("zenflow")
"""

from adapters.base import REGISTRY, alias, register
from adapters.irongym import MockGymAdapter
from mocksites.variants import SITES

for _site in SITES.values():
    if _site.slug not in REGISTRY:
        register(MockGymAdapter(_site.slug, has_online_route=_site.has_online_route))
    alias(_site.name, REGISTRY[_site.slug])      # "ZenFlow Yoga" as typed in chat -> zenflow
