"""
Title bar for the dock widgets (panes) with minimize and close buttons.

Qt cannot add buttons to the native dock title bar, so this replaces it. The
panes can still be dragged by their title bar to another dock area, but they
cannot float as separate windows.

Minimizing swaps the contents of a pane for an empty placeholder with no
height, so that only the title bar remains; the minimized panes are saved in
the settings and restored on the next start. The contents are swapped instead
of hidden because Qt gives a dock widget with hidden contents a maximum width
of zero, which locks the width of its whole column and removes the handle that
resizes it.
"""
from enum import Enum

from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, QTimer, Slot
from PySide6.QtGui import QColor, QIcon, QPainter, QPalette, QPen, QPixmap
from PySide6.QtWidgets import (QDockWidget, QHBoxLayout, QLabel, QMainWindow,
                               QSizePolicy, QToolButton, QWidget)

from utils.settings import get_settings

MINIMIZED_DOCKS_SETTINGS_KEY = 'minimized_docks'
ICON_SIZE = 14
# Panes can be moved and closed, but not floated.
DOCK_FEATURES = (QDockWidget.DockWidgetFeature.DockWidgetClosable
                 | QDockWidget.DockWidgetFeature.DockWidgetMovable)
BUTTON_STYLE_SHEET = '''
QToolButton {
    border: none;
    border-radius: 3px;
    padding: 2px;
}
QToolButton:hover {
    background-color: rgba(128, 128, 128, 90);
}
QToolButton:pressed {
    background-color: rgba(128, 128, 128, 150);
}
'''


class TitleBarIcon(str, Enum):
    MINIMIZE = 'minimize'
    RESTORE = 'restore'
    CLOSE = 'close'


def get_minimized_dock_names() -> set[str]:
    value = get_settings().value(MINIMIZED_DOCKS_SETTINGS_KEY, [])
    if isinstance(value, str):
        # A list with a single item can be read back as a string.
        value = [value] if value else []
    return set(value or [])


def save_minimized_dock_name(dock_name: str, is_minimized: bool):
    dock_names = get_minimized_dock_names()
    if is_minimized:
        dock_names.add(dock_name)
    else:
        dock_names.discard(dock_name)
    get_settings().setValue(MINIMIZED_DOCKS_SETTINGS_KEY, sorted(dock_names))


def create_title_bar_icon(icon: TitleBarIcon, color: QColor,
                          device_pixel_ratio: float) -> QIcon:
    """
    Draw a title bar icon in the given color, so that it is visible with both
    light and dark themes (the style's standard icons can be almost the color
    of the background).
    """
    pixmap = QPixmap(QSize(ICON_SIZE, ICON_SIZE) * device_pixel_ratio)
    pixmap.setDevicePixelRatio(device_pixel_ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(color, 1.6)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(pen)
    low, high = 2.5, ICON_SIZE - 2.5
    if icon == TitleBarIcon.MINIMIZE:
        painter.drawLine(QPointF(low, high - 1), QPointF(high, high - 1))
    elif icon == TitleBarIcon.RESTORE:
        painter.drawRect(QRectF(low, low, high - low, high - low))
    elif icon == TitleBarIcon.CLOSE:
        painter.drawLine(QPointF(low, low), QPointF(high, high))
        painter.drawLine(QPointF(low, high), QPointF(high, low))
    painter.end()
    return QIcon(pixmap)


class DockTitleBar(QWidget):
    def __init__(self, dock_widget: QDockWidget):
        super().__init__(dock_widget)
        self.dock_widget = dock_widget
        self.is_minimized = False
        # The height of the pane before it was minimized, to restore it.
        self.restore_height: int | None = None
        # The contents of the pane while it is minimized.
        self.contents: QWidget | None = None
        # Shown in place of the contents while the pane is minimized. It has
        # no height but no width limit, so the column can still be resized.
        self.placeholder = QWidget(dock_widget)
        self.placeholder.setSizePolicy(QSizePolicy.Policy.Preferred,
                                       QSizePolicy.Policy.Fixed)
        self.placeholder.setFixedHeight(0)
        self.placeholder.hide()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 2, 2, 2)
        layout.setSpacing(2)
        self.title_label = QLabel(dock_widget.windowTitle())
        layout.addWidget(self.title_label, stretch=1)
        self.minimize_button = self.create_button('Minimize')
        self.close_button = self.create_button('Close')
        layout.addWidget(self.minimize_button)
        layout.addWidget(self.close_button)
        self.update_icons()

        self.minimize_button.clicked.connect(self.toggle_minimized)
        self.close_button.clicked.connect(dock_widget.close)
        dock_widget.windowTitleChanged.connect(self.title_label.setText)

    def create_button(self, tool_tip: str) -> QToolButton:
        button = QToolButton(self)
        button.setIconSize(QSize(ICON_SIZE, ICON_SIZE))
        button.setAutoRaise(True)
        button.setToolTip(tool_tip)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        button.setStyleSheet(BUTTON_STYLE_SHEET)
        return button

    def update_icons(self):
        color = self.palette().color(QPalette.ColorRole.WindowText)
        ratio = self.devicePixelRatioF()
        minimize_icon = (TitleBarIcon.RESTORE if self.is_minimized
                         else TitleBarIcon.MINIMIZE)
        self.minimize_button.setIcon(
            create_title_bar_icon(minimize_icon, color, ratio))
        self.close_button.setIcon(
            create_title_bar_icon(TitleBarIcon.CLOSE, color, ratio))

    def changeEvent(self, event: QEvent):
        super().changeEvent(event)
        # Redraw the icons in the new text color when the theme changes.
        if event.type() == QEvent.Type.PaletteChange:
            self.update_icons()

    def resize_dock_height(self, height: int):
        main_window = self.dock_widget.parentWidget()
        if isinstance(main_window, QMainWindow):
            main_window.resizeDocks([self.dock_widget], [height],
                                    Qt.Orientation.Vertical)

    def set_minimized(self, is_minimized: bool):
        if is_minimized == self.is_minimized:
            return
        self.is_minimized = is_minimized
        if is_minimized:
            self.restore_height = self.dock_widget.height()
            self.contents = self.dock_widget.widget()
            # `setWidget()` does not delete or hide the previous widget.
            self.dock_widget.setWidget(self.placeholder)
            self.placeholder.show()
            if self.contents is not None:
                self.contents.hide()
            tool_tip = 'Restore'
        else:
            if self.contents is not None:
                self.dock_widget.setWidget(self.contents)
                self.contents.show()
                self.contents = None
            self.placeholder.hide()
            if self.restore_height:
                restore_height = self.restore_height
                # Resize after the layout has processed the restored contents.
                QTimer.singleShot(
                    0, lambda: self.resize_dock_height(restore_height))
            tool_tip = 'Minimize'
        self.minimize_button.setToolTip(tool_tip)
        self.update_icons()
        save_minimized_dock_name(self.dock_widget.objectName(), is_minimized)

    @Slot()
    def toggle_minimized(self):
        self.set_minimized(not self.is_minimized)


def install_dock_title_bar(dock_widget: QDockWidget) -> DockTitleBar:
    """
    Replace the title bar of a dock widget, disable floating and restore its
    minimized state.
    """
    dock_widget.setFeatures(DOCK_FEATURES)
    title_bar = DockTitleBar(dock_widget)
    dock_widget.setTitleBarWidget(title_bar)
    if dock_widget.objectName() in get_minimized_dock_names():
        title_bar.set_minimized(True)
    return title_bar
