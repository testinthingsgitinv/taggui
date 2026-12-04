from PySide6.QtCore import QModelIndex, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QFocusEvent
from PySide6.QtWidgets import (QDockWidget, QLabel, QPlainTextEdit,
                               QVBoxLayout, QWidget)

from models.image_list_model import ImageListModel
from models.proxy_image_list_model import ProxyImageListModel
from utils.image import Image, NL_CAPTION_FILE_SUFFIX

# How long to wait after the last keystroke before saving the caption.
SAVE_DELAY_MILLISECONDS = 800


class CaptionTextEdit(QPlainTextEdit):
    focus_lost = Signal()

    def focusOutEvent(self, event: QFocusEvent):
        super().focusOutEvent(event)
        self.focus_lost.emit()


class ImageCaptionEditor(QDockWidget):
    """
    Editor for the natural language caption of the current image, saved in
    `<image name>.caption.txt`, separately from the tags.

    The caption is saved shortly after typing stops, when the editor loses
    focus and when another image is selected. Each editing session of an
    image adds one entry to the undo history (Edit -> Undo); while typing,
    Ctrl+Z undoes inside the text box.
    """

    def __init__(self, proxy_image_list_model: ProxyImageListModel,
                 image_list_model: ImageListModel):
        super().__init__()
        self.proxy_image_list_model = proxy_image_list_model
        self.image_list_model = image_list_model
        # The image being edited. The image object is kept instead of its
        # index so that a pending edit is never saved to another image after
        # the directory is reloaded.
        self.image: Image | None = None
        self.is_loading = False
        self.has_unsaved_changes = False
        self.has_undo_entry = False

        # Each `QDockWidget` needs a unique object name for saving its state.
        self.setObjectName('image_caption_editor')
        self.setWindowTitle('Image Caption')
        self.setAllowedAreas(Qt.DockWidgetArea.LeftDockWidgetArea
                             | Qt.DockWidgetArea.RightDockWidgetArea)
        self.text_edit = CaptionTextEdit()
        self.text_edit.setPlaceholderText(
            'No caption. Type a natural language caption here or generate one '
            'with the Auto-Captioner (Save output to: Caption). It is saved '
            f'in a separate "{NL_CAPTION_FILE_SUFFIX}" file.')
        self.text_edit.setLineWrapMode(
            QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.text_edit.setDisabled(True)
        self.count_label = QLabel()
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.addWidget(self.text_edit)
        layout.addWidget(self.count_label)
        self.setWidget(container)

        self.save_timer = QTimer(self)
        self.save_timer.setSingleShot(True)
        self.save_timer.setInterval(SAVE_DELAY_MILLISECONDS)
        self.save_timer.timeout.connect(self.save_caption)
        self.text_edit.textChanged.connect(self.handle_text_changed)
        self.text_edit.focus_lost.connect(self.save_caption)
        self.update_count_label()

    @Slot()
    def handle_text_changed(self):
        self.update_count_label()
        if self.is_loading or self.image is None:
            return
        self.has_unsaved_changes = True
        self.save_timer.start()

    def update_count_label(self):
        text = self.text_edit.toPlainText()
        word_count = len(text.split())
        self.count_label.setText(f'{len(text)} characters, {word_count} '
                                 f'{"word" if word_count == 1 else "words"}')

    def find_image_index(self) -> QModelIndex | None:
        """The source index of the edited image, if it is still loaded."""
        for row, image in enumerate(self.image_list_model.images):
            if image is self.image:
                return self.image_list_model.index(row)
        return None

    @Slot()
    def save_caption(self):
        self.save_timer.stop()
        if not self.has_unsaved_changes or self.image is None:
            return
        self.has_unsaved_changes = False
        image_index = self.find_image_index()
        if image_index is None:
            return
        new_caption = self.text_edit.toPlainText().strip()
        if new_caption == self.image.nl_caption:
            return
        if not self.has_undo_entry:
            self.image_list_model.add_to_undo_stack(
                action_name='Edit Caption', should_ask_for_confirmation=False)
            self.has_undo_entry = True
        self.image_list_model.update_image_nl_caption(image_index, new_caption,
                                                      notify=False)

    def set_text(self, text: str):
        self.is_loading = True
        self.text_edit.setPlainText(text)
        self.is_loading = False
        self.update_count_label()

    @Slot(QModelIndex)
    def load_image_caption(self, proxy_image_index: QModelIndex):
        # Save the caption of the previous image first.
        self.save_caption()
        self.has_undo_entry = False
        if not proxy_image_index.isValid():
            self.image = None
            self.set_text('')
            self.text_edit.setDisabled(True)
            return
        self.image = self.proxy_image_list_model.data(
            proxy_image_index, Qt.ItemDataRole.UserRole)
        self.text_edit.setDisabled(False)
        self.set_text(self.image.nl_caption)

    @Slot(QModelIndex)
    def reload_if_changed(self, image_index: QModelIndex):
        """Reload the caption if it was changed elsewhere (undo, captioning)."""
        image: Image = self.image_list_model.data(image_index,
                                                  Qt.ItemDataRole.UserRole)
        if image is not self.image:
            return
        self.save_timer.stop()
        self.has_unsaved_changes = False
        # A later edit is a new action in the undo history.
        self.has_undo_entry = False
        self.set_text(image.nl_caption)
