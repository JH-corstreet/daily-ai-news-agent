from __future__ import annotations

from app.db import Repository


def test_subscription_and_briefing_lifecycle(repository: Repository):
    subscription = repository.create_subscription(
        {
            "name": "Grace",
            "email": None,
            "topics": ["hardware"],
            "keywords": ["chips"],
            "daily_time": "09:30",
            "timezone": "UTC",
            "delivery_channel": "none",
            "webhook_url": None,
            "active": True,
        }
    )
    updated = repository.update_subscription(subscription.id, {"name": "Grace Hopper", "active": False})
    assert updated is not None
    assert updated.name == "Grace Hopper"
    assert updated.active is False

    briefing = repository.create_briefing(subscription.id)
    assert briefing.status == "running"
    completed = repository.complete_briefing(
        briefing.id,
        "Chip briefing",
        "A short summary.",
        "# Content",
        [{"title": "Source", "url": "https://example.com"}],
        [{"name": "list_dir"}],
    )
    assert completed is not None
    assert completed.status == "completed"
    assert repository.list_briefings(subscription.id)[0].title == "Chip briefing"

    assert repository.delete_subscription(subscription.id) is True
    assert repository.get_subscription(subscription.id) is None
    assert repository.get_briefing(briefing.id) is None
