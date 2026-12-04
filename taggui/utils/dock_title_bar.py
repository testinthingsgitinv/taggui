"""
Title bar for the dock widgets (panes) with a minimize button next to the
float and close buttons.

Qt cannot add buttons to the native dock title bar, so this replaces it. The
dock widget still handles dragging and double-clicking the title bar to float
it. Minimizing hides the contents of the pane and keeps only the title bar;
the minimized panes are saved in the settings and restored on the next start.
"""
from PySide6.QtCore import QSize, Qt, Slot
from PySide6.QtWidgets import (QDockWidget, QHBoxLayout, QLabel, QStyle,
                               QToolButton, QWidget)

from utils.settings import get_settings

MINIMIZED_DOCKS_SETTINGS_KEY = 'minimized_docks'
# `QWIDGETSIZE_MAX`, the default maximum size of a widget.
MAXIMUM_WIDGET_SIZE = 16777215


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


class DockTitleBar(QWidget):
    def __init__(self, dock_widget: QDockWidget):
        super().__init__(dock_widget)
        self.dock_widget = dock_widget
        self.is_minimized = False
        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 2, 2, 2)
        layout.setSpacing(0)
        self.title_label = QLabel(dock_widget.windowTitle())
        layout.addWidget(self.title_label, stretch=1)
        self.minimize_button = self.create_button(
            QStyle.StandardPixmap.SP_TitleBarMinButton, 'Minimize')
        self.float_button = self.create_button(
            QStyle.StandardPixmap.SP_TitleBarNormalButton, 'Float')
        self.close_button = self.create_button(
            QStyle.StandardPixmap.SP_TitleBarCloseButton, 'Close')
        for button in (self.minimize_button, self.float_button,
                       self.close_button):
            layout.addWidget(button)

        self.minimize_button.clicked.connect(self.toggle_minimized)
        self.float_button.clicked.connect(
            lambda: dock_widget.setFloating(not dock_widget.isFloating()))
        self.close_button.clicked.connect(dock_widget.close)
        dock_widget.windowTitleChanged.connect(self.title_label.setText)
        dock_widget.featuresChanged.connect(self.update_buttons)
        self.update_buttons()

    def create_button(self, standard_pixmap: QStyle.StandardPixmap,
                      tool_tip: str) -> QToolButton:
        button = QToolButton(self)
        button.setIcon(self.style().standardIcon(standard_pixmap))
        button.setIconSize(QSize(12, 12))
        button.setAutoRaise(True)
        button.setToolTip(tool_tip)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        return button

    @Slot()
    def update_buttons(self):
        features = self.dock_widget.features()
        self.float_button.setVisible(
            bool(features & QDockWidget.DockWidgetFeature.DockWidgetFloatable))
        self.close_button.setVisible(
            bool(features & QDockWidget.DockWidgetFeature.DockWidgetClosable))

    def set_minimized(self, is_minimized: bool):
        self.is_minimized = is_minimized
        contents = self.dock_widget.widget()
        if contents is not None:
            contents.setVisible(not is_minimized)
        if is_minimized:
            # Keep only the title bar, so that the other panes get the space.
            self.dock_widget.setMaximumHeight(self.sizeHint().height())
            # A different icon from the float button, which uses the
            # "normal" icon.
            icon = QStyle.StandardPixmap.SP_TitleBarUnshadeButton
            tool_tip = 'Restore'
        else:
            self.dock_widget.setMaximumHeight(MAXIMUM_WIDGET_SIZE)
            icon = QStyle.StandardPixmap.SP_TitleBarMinButton
            tool_tip = 'Minimize'
        self.minimize_button.setIcon(self.style().standardIcon(icon))
        self.minimize_button.setToolTip(tool_tip)
        save_minimized_dock_name(self.dock_widget.objectName(), is_minimized)

    @Slot()
    def toggle_minimized(self):
        self.set_minimized(not self.is_minimized)


def install_dock_title_bar(dock_widget: QDockWidget) -> DockTitleBar:
    """Replace the title bar of a dock widget and restore its minimized state."""
    title_bar = DockTitleBar(dock_widget)
    dock_widget.setTitleBarWidget(title_bar)
    if dock_widget.objectName() in get_minimized_dock_names():
        title_bar.set_minimized(True)
    return title_bar
