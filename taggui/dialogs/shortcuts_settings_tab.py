from PySide6.QtCore import Slot
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (QComboBox, QFrame, QGridLayout, QHBoxLayout,
                               QKeySequenceEdit, QLabel, QMessageBox,
                               QPushButton, QScrollArea, QVBoxLayout, QWidget)

from utils.shortcuts import (MAX_SEQUENCES_PER_SHORTCUT, MOUSE_BUTTON_CHOICES,
                             MOUSE_SHORTCUT_DEFINITIONS,
                             SHORTCUT_DEFINITIONS, SHORTCUT_DEFINITIONS_BY_ID,
                             find_conflicts, get_mouse_choice, get_sequences,
                             get_shortcut_manager, set_mouse_choice)

PORTABLE_TEXT = QKeySequence.SequenceFormat.PortableText
NATIVE_TEXT = QKeySequence.SequenceFormat.NativeText
CONFLICT_STYLE_SHEET = 'background-color: #ffdddd;'


def to_native_text(sequence: str) -> str:
    return QKeySequence(sequence, PORTABLE_TEXT).toString(NATIVE_TEXT)


class ShortcutsSettingsTab(QWidget):
    """Settings tab for editing the keyboard shortcuts."""

    def __init__(self):
        super().__init__()
        self.shortcut_manager = get_shortcut_manager()
        # Set while the editors are filled in programmatically, so that this
        # does not save anything.
        self.is_populating = False
        self.editors: dict[str, list[QKeySequenceEdit]] = {}
        self.mouse_combo_boxes: dict[str, QComboBox] = {}

        layout = QVBoxLayout(self)
        info_label = QLabel(
            'Click a field and press the new key combination. Use the clear '
            'button to remove a shortcut. Changes are applied immediately.')
        info_label.setWordWrap(True)
        layout.addWidget(info_label)

        grid_container = QWidget()
        grid_layout = QGridLayout(grid_container)
        grid_layout.setColumnStretch(0, 1)
        header_labels = ['Action', 'Shortcut', 'Alternative']
        for column, text in enumerate(header_labels):
            header_label = QLabel(f'<b>{text}</b>')
            grid_layout.addWidget(header_label, 0, column)
        row = 1
        current_category = None
        for definition in SHORTCUT_DEFINITIONS:
            if definition.category != current_category:
                current_category = definition.category
                category_label = QLabel(f'<b>{current_category}</b>')
                category_label.setContentsMargins(0, 10, 0, 0)
                grid_layout.addWidget(category_label, row, 0, 1, 3)
                row += 1
            grid_layout.addWidget(QLabel(definition.label), row, 0)
            editors = []
            for column in range(1, MAX_SEQUENCES_PER_SHORTCUT + 1):
                editor = QKeySequenceEdit()
                # One key combination per shortcut (no multi-key chords).
                editor.setMaximumSequenceLength(1)
                editor.setClearButtonEnabled(True)
                editor.setMinimumWidth(180)
                editor.keySequenceChanged.connect(
                    lambda _, shortcut_id=definition.id:
                    self.save_shortcut(shortcut_id))
                grid_layout.addWidget(editor, row, column)
                editors.append(editor)
            self.editors[definition.id] = editors
            row += 1
        # Mouse shortcuts: a mouse button (with optional modifier keys) chosen
        # from a list, since mouse buttons cannot be typed into a key sequence
        # editor.
        mouse_category_label = QLabel('<b>Mouse</b>')
        mouse_category_label.setContentsMargins(0, 10, 0, 0)
        grid_layout.addWidget(mouse_category_label, row, 0, 1, 3)
        row += 1
        for definition in MOUSE_SHORTCUT_DEFINITIONS:
            grid_layout.addWidget(QLabel(definition.label), row, 0)
            combo_box = QComboBox()
            for choice_key, choice in MOUSE_BUTTON_CHOICES.items():
                combo_box.addItem(choice.label, userData=choice_key)
            combo_box.currentIndexChanged.connect(
                lambda _, shortcut_id=definition.id:
                self.save_mouse_shortcut(shortcut_id))
            grid_layout.addWidget(combo_box, row, 1, 1, 2)
            self.mouse_combo_boxes[definition.id] = combo_box
            row += 1
        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        scroll_area.setWidget(grid_container)
        scroll_area.setMinimumSize(
            grid_container.sizeHint().width()
            + scroll_area.verticalScrollBar().sizeHint().width(), 400)
        layout.addWidget(scroll_area)

        self.conflict_label = QLabel()
        self.conflict_label.setWordWrap(True)
        self.conflict_label.setStyleSheet('color: red;')
        layout.addWidget(self.conflict_label)
        buttons_layout = QHBoxLayout()
        buttons_layout.addStretch()
        reset_button = QPushButton('Reset All to Defaults')
        reset_button.clicked.connect(self.reset_all)
        buttons_layout.addWidget(reset_button)
        layout.addLayout(buttons_layout)

        self.populate_editors()

    def populate_editors(self):
        self.is_populating = True
        for shortcut_id, editors in self.editors.items():
            sequences = get_sequences(shortcut_id)
            for index, editor in enumerate(editors):
                sequence = (sequences[index] if index < len(sequences)
                            else '')
                editor.setKeySequence(QKeySequence(sequence, PORTABLE_TEXT))
        for shortcut_id, combo_box in self.mouse_combo_boxes.items():
            combo_box.setCurrentIndex(
                combo_box.findData(get_mouse_choice(shortcut_id)))
        self.is_populating = False
        self.update_conflicts()

    @Slot()
    def save_shortcut(self, shortcut_id: str):
        if self.is_populating:
            return
        sequences = [editor.keySequence().toString(PORTABLE_TEXT)
                     for editor in self.editors[shortcut_id]]
        self.shortcut_manager.set_sequences(shortcut_id, sequences)
        self.update_conflicts()

    @Slot()
    def save_mouse_shortcut(self, shortcut_id: str):
        if self.is_populating:
            return
        set_mouse_choice(shortcut_id,
                         self.mouse_combo_boxes[shortcut_id].currentData())

    def update_conflicts(self):
        sequences_by_id = {shortcut_id: get_sequences(shortcut_id)
                           for shortcut_id in self.editors}
        conflicts = find_conflicts(sequences_by_id)
        for editors in self.editors.values():
            for editor in editors:
                sequence = editor.keySequence().toString(PORTABLE_TEXT)
                editor.setStyleSheet(CONFLICT_STYLE_SHEET
                                     if sequence in conflicts else '')
        if not conflicts:
            self.conflict_label.clear()
            self.conflict_label.hide()
            return
        lines = []
        for sequence, shortcut_ids in sorted(conflicts.items()):
            labels = ', '.join(SHORTCUT_DEFINITIONS_BY_ID[shortcut_id].label
                               for shortcut_id in shortcut_ids)
            lines.append(f'{to_native_text(sequence)}: {labels}')
        self.conflict_label.setText(
            'Shortcuts used by more than one action will not work until the '
            'conflict is fixed:\n' + '\n'.join(lines))
        self.conflict_label.show()

    @Slot()
    def reset_all(self):
        reply = QMessageBox.question(
            self, 'Reset Shortcuts',
            'Reset all keyboard shortcuts to their defaults?',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        if reply != QMessageBox.StandardButton.Yes:
            return
        self.shortcut_manager.reset_all()
        self.populate_editors()
