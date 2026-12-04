from collections.abc import Callable

from PySide6.QtCore import QEvent, QKeyCombination, QObject
from PySide6.QtGui import QKeyEvent


class ShortcutRemover(QObject):
    """Event filter that removes keyboard shortcuts from a widget."""

    def __init__(self, parent,
                 get_shortcuts: Callable[[], list[QKeyCombination]]):
        # A parent is required to avoid garbage collection.
        super().__init__(parent)
        # A function, so that shortcuts changed in the settings are picked up.
        self.get_shortcuts = get_shortcuts

    def eventFilter(self, _, event: QEvent) -> bool:
        if event.type() != QEvent.ShortcutOverride:
            return False
        event: QKeyEvent
        return event.keyCombination() in self.get_shortcuts()
