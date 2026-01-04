"""Message bus for event-driven communication."""

import asyncio
from collections import defaultdict
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

from .protocol import Message


class MessageBus:
    """
    Event-driven message bus for pub/sub communication.

    Features:
    - Subscribe to events
    - Publish events
    - Message history
    - Async event handlers
    """

    def __init__(self, max_history: int = 1000):
        """
        Initialize message bus.

        Args:
            max_history: Maximum number of messages to keep in history
        """
        self.subscribers: Dict[str, List[Callable]] = defaultdict(list)
        self.message_history: List[Message] = []
        self.max_history = max_history
        self._lock = asyncio.Lock()

    def subscribe(self, event: str, handler: Callable) -> None:
        """
        Subscribe to an event.

        Args:
            event: Event type to subscribe to (e.g., "agent.started")
            handler: Async function to call when event occurs
        """
        if handler not in self.subscribers[event]:
            self.subscribers[event].append(handler)

    def unsubscribe(self, event: str, handler: Callable) -> None:
        """
        Unsubscribe from an event.

        Args:
            event: Event type
            handler: Handler to remove
        """
        if handler in self.subscribers[event]:
            self.subscribers[event].remove(handler)

    def subscribe_all(self, handler: Callable) -> None:
        """
        Subscribe to all events (wildcard subscription).

        Args:
            handler: Handler to call for all events
        """
        self.subscribe("*", handler)

    async def publish(
        self,
        event: str,
        data: Any,
        sender: str = "system",
        correlation_id: Optional[str] = None,
    ) -> None:
        """
        Publish an event.

        Args:
            event: Event type
            data: Event payload
            sender: Who is publishing the event
            correlation_id: Optional correlation ID for tracking
        """
        message = Message(
            event=event,
            data=data,
            sender=sender,
            timestamp=datetime.now(),
            correlation_id=correlation_id,
        )

        # Add to history
        async with self._lock:
            self.message_history.append(message)
            if len(self.message_history) > self.max_history:
                self.message_history.pop(0)

        # Notify subscribers
        await self._notify_subscribers(message)

    async def _notify_subscribers(self, message: Message) -> None:
        """
        Notify all subscribers of an event.

        Args:
            message: Message to send to subscribers
        """
        # Get handlers for this specific event
        handlers = self.subscribers.get(message.event, [])

        # Add wildcard handlers
        handlers.extend(self.subscribers.get("*", []))

        if not handlers:
            return

        # Call all handlers concurrently
        tasks = []
        for handler in handlers:
            try:
                # Check if handler is a coroutine
                if asyncio.iscoroutinefunction(handler):
                    tasks.append(handler(message))
                else:
                    # Wrap sync function in coroutine
                    tasks.append(asyncio.to_thread(handler, message))
            except Exception as e:
                print(f"Error creating task for handler {handler}: {e}")

        # Execute all handler tasks
        if tasks:
            results = await asyncio.gather(*tasks, return_exceptions=True)

            # Log any exceptions
            for i, result in enumerate(results):
                if isinstance(result, Exception):
                    print(f"Error in event handler for {message.event}: {result}")

    def get_history(
        self, event: Optional[str] = None, limit: int = 100
    ) -> List[Message]:
        """
        Get message history.

        Args:
            event: Optional event type to filter by
            limit: Maximum number of messages to return

        Returns:
            List of messages
        """
        if event:
            messages = [m for m in self.message_history if m.event == event]
        else:
            messages = self.message_history.copy()

        return messages[-limit:]

    def get_correlated_messages(self, correlation_id: str) -> List[Message]:
        """
        Get all messages with a specific correlation ID.

        Args:
            correlation_id: Correlation ID to filter by

        Returns:
            List of correlated messages
        """
        return [m for m in self.message_history if m.correlation_id == correlation_id]

    def clear_history(self) -> None:
        """Clear message history."""
        self.message_history.clear()

    def get_subscriber_count(self, event: Optional[str] = None) -> int:
        """
        Get number of subscribers.

        Args:
            event: Optional event type to check

        Returns:
            Number of subscribers
        """
        if event:
            return len(self.subscribers.get(event, []))
        else:
            return sum(len(handlers) for handlers in self.subscribers.values())

    def get_events(self) -> List[str]:
        """
        Get list of all event types that have subscribers.

        Returns:
            List of event types
        """
        return list(self.subscribers.keys())
