from channels import photon


def _msg(handle="+15550100"):
    return {"id": "m1", "platform": "imessage", "sentBy": {"kind": "human", "handle": handle},
            "content": {"type": "text", "text": "Status"}, "space": {"id": "s1"}, "receivedBy": {"id": "agent1"}}


def test_default_keeps_the_sender_handle(monkeypatch):
    monkeypatch.delenv("PHOTON_DEMO_USER", raising=False)
    assert photon.parse_inbound(_msg()).user_id == "+15550100"


def test_demo_user_maps_phone_to_dashboard_user_and_keeps_route(monkeypatch):
    monkeypatch.setenv("PHOTON_DEMO_USER", "demo-user")
    inbound = photon.parse_inbound(_msg())
    assert inbound.user_id == "demo-user" and (inbound.space_id, inbound.sender_id) == ("s1", "agent1")
