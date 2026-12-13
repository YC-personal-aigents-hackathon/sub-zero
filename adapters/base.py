"""Site adapter interface (owner: sumanthvelagala). See contracts/site-adapter.md."""
from typing import Protocol


class SiteAdapter(Protocol):
    domain: str

    def find_cancel_path(self, observation: str) -> str: ...
    def renewal_is_off(self, observation: str) -> bool: ...
