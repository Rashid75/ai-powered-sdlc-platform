"""Public interface of the notifications module."""

from app.modules.notifications.service import dispatch_pending, notify

__all__ = ["dispatch_pending", "notify"]
