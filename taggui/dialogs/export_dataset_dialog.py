from pathlib import Path

from PySide6.QtCore import Qt, Slot
from PySide6.QtWidgets import (QDialog, QFileDialog, QGridLayout, QHBoxLayout,
                               QLabel, QMessageBox, QProgressDialog,
                               QPushButton, QVBoxLayout)

from models.image_list_model import ImageListModel, Scope
from utils.dataset_export import (ExportFormat, ExportJoiner, export_image,
                                  find_name_conflicts, get_export_directories)
from utils.image import Image
from utils.settings import get_tag_separator
from utils.settings_widgets import (SettingsBigCheckBox, SettingsComboBox,
                                    SettingsLineEdit)
from utils.utils import get_confirmation_dialog_reply, pluralize

COMBINED_FORMATS = (ExportFormat.TAGS_THEN_NL_CAPTION,
                    ExportFormat.NL_CAPTION_THEN_TAGS)


class ExportDatasetDialog(QDialog):
    """
    Copy images to a folder with `.txt` files made from their tags, their
    natural language captions or both, ready for a trainer.
    """

    def __init__(self, parent, image_list_model: ImageListModel):
        super().__init__(parent)
        self.image_list_model = image_list_model
        self.setWindowTitle('Export Dataset')
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(20)
        description_label = QLabel(
            'Copies the images to a folder with a ".txt" file per image, as '
            'read by trainers such as AI Toolkit, diffusion-pipe and kohya. '
            'The text comes from the tags, the caption or both. The source '
            'files are not changed.')
        description_label.setWordWrap(True)
        layout.addWidget(description_label)

        grid_layout = QGridLayout()
        labels = ['Export folder', 'Images', 'Text', 'Join tags and caption '
                  'with', 'Skip images with empty text']
        for row, text in enumerate(labels):
            grid_layout.addWidget(QLabel(text), row, 0,
                                  Qt.AlignmentFlag.AlignRight)
        directory_layout = QHBoxLayout()
        self.directory_line_edit = SettingsLineEdit(key='export_directory')
        self.directory_line_edit.setMinimumWidth(400)
        directory_layout.addWidget(self.directory_line_edit)
        browse_button = QPushButton('Browse...')
        browse_button.clicked.connect(self.browse_directory)
        directory_layout.addWidget(browse_button)
        grid_layout.addLayout(directory_layout, 0, 1)
        self.scope_combo_box = SettingsComboBox(key='export_scope')
        self.scope_combo_box.addItems(list(Scope))
        grid_layout.addWidget(self.scope_combo_box, 1, 1)
        self.format_combo_box = SettingsComboBox(key='export_format')
        self.format_combo_box.addItems(list(ExportFormat))
        grid_layout.addWidget(self.format_combo_box, 2, 1)
        self.joiner_combo_box = SettingsComboBox(key='export_joiner')
        self.joiner_combo_box.addItems(list(ExportJoiner))
        grid_layout.addWidget(self.joiner_combo_box, 3, 1)
        self.skip_empty_check_box = SettingsBigCheckBox(
            key='export_skip_empty', default=True)
        grid_layout.addWidget(self.skip_empty_check_box, 4, 1)
        layout.addLayout(grid_layout)
        self.format_description_label = QLabel()
        self.format_description_label.setWordWrap(True)
        layout.addWidget(self.format_description_label)

        buttons_layout = QHBoxLayout()
        buttons_layout.addStretch()
        export_button = QPushButton('Export')
        export_button.setDefault(True)
        export_button.clicked.connect(self.export)
        buttons_layout.addWidget(export_button)
        cancel_button = QPushButton('Cancel')
        cancel_button.clicked.connect(self.reject)
        buttons_layout.addWidget(cancel_button)
        layout.addLayout(buttons_layout)

        self.format_combo_box.currentTextChanged.connect(
            self.update_format_widgets)
        self.update_format_widgets(self.format_combo_box.currentText())

    @Slot(str)
    def update_format_widgets(self, export_format: str):
        self.joiner_combo_box.setEnabled(export_format in COMBINED_FORMATS)
        if export_format == ExportFormat.SEPARATE_DIRECTORIES:
            text = ('Creates "tags" and "caption" subfolders, each with a copy '
                    'of the images. Add both folders as datasets in the '
                    'trainer to train on both versions of every image.')
        elif export_format in COMBINED_FORMATS:
            text = ('Writes the tags and the caption in the same ".txt" file. '
                    'Turn off tag shuffling in the trainer, or it will also '
                    'shuffle the parts of the caption.')
        else:
            text = ''
        self.format_description_label.setText(text)
        self.format_description_label.setVisible(bool(text))

    @Slot()
    def browse_directory(self):
        directory = QFileDialog.getExistingDirectory(
            parent=self, caption='Select the folder to export the dataset to',
            dir=self.directory_line_edit.text())
        if directory:
            self.directory_line_edit.setText(directory)

    def get_images_in_scope(self) -> list[Image]:
        scope = self.scope_combo_box.currentText()
        return [image for image_index, image
                in enumerate(self.image_list_model.images)
                if self.image_list_model.is_image_in_scope(scope, image_index,
                                                           image)]

    @Slot()
    def export(self):
        directory_text = self.directory_line_edit.text().strip()
        if not directory_text:
            QMessageBox.warning(self, 'Export Dataset',
                                'Select a folder to export to.')
            return
        export_directory = Path(directory_text).resolve()
        images = self.get_images_in_scope()
        if not images:
            QMessageBox.information(self, 'Export Dataset',
                                    'There are no images to export.')
            return
        export_format = self.format_combo_box.currentText()
        export_directories = get_export_directories(export_directory,
                                                    export_format)
        # Writing into a folder that holds the source images would replace
        # their tag files.
        image_directories = {image.path.parent.resolve() for image in images}
        if any(directory in image_directories
               for directory in export_directories):
            QMessageBox.critical(
                self, 'Export Dataset',
                'The export folder contains the source images. Choose another '
                'folder so that their tag files are not replaced.')
            return
        name_conflicts = find_name_conflicts(images)
        if name_conflicts:
            examples = ', '.join(name_conflicts[:5])
            reply = get_confirmation_dialog_reply(
                title='Export Dataset',
                question=f'{len(name_conflicts)} file '
                         f'{pluralize("name", len(name_conflicts))} '
                         f'{"is" if len(name_conflicts) == 1 else "are"} used '
                         f'by more than one image (e.g., {examples}), so some '
                         f'files will overwrite others. Export anyway?')
            if reply != QMessageBox.StandardButton.Yes:
                return
        if any(directory.exists() and any(directory.iterdir())
               for directory in export_directories):
            reply = get_confirmation_dialog_reply(
                title='Export Dataset',
                question='The export folder is not empty. Files with the same '
                         'names will be replaced. Continue?')
            if reply != QMessageBox.StandardButton.Yes:
                return

        tag_separator = get_tag_separator()
        joiner = self.joiner_combo_box.currentText()
        skip_empty = self.skip_empty_check_box.isChecked()
        progress_dialog = QProgressDialog('Exporting images...', 'Cancel', 0,
                                          len(images), self)
        progress_dialog.setWindowTitle('Export Dataset')
        progress_dialog.setWindowModality(Qt.WindowModality.WindowModal)
        progress_dialog.setMinimumDuration(500)
        exported_count = 0
        skipped_count = 0
        errors = []
        for index, image in enumerate(images):
            if progress_dialog.wasCanceled():
                break
            progress_dialog.setValue(index)
            try:
                written_count = export_image(image, export_directory,
                                             export_format, tag_separator,
                                             joiner, skip_empty)
            except OSError as exception:
                errors.append(f'{image.path.name}: {exception}')
                continue
            if written_count:
                exported_count += 1
            else:
                skipped_count += 1
        was_canceled = progress_dialog.wasCanceled()
        progress_dialog.setValue(len(images))
        message = (f'Exported {exported_count} '
                   f'{pluralize("image", exported_count)} to '
                   f'{export_directory}.')
        if skipped_count:
            message += (f'\nSkipped {skipped_count} '
                        f'{pluralize("image", skipped_count)} with empty '
                        f'text.')
        if was_canceled:
            message += '\nThe export was canceled.'
        if errors:
            message += (f'\n{len(errors)} {pluralize("error", len(errors))}:\n'
                        + '\n'.join(errors[:10]))
            QMessageBox.warning(self, 'Export Dataset', message)
        else:
            QMessageBox.information(self, 'Export Dataset', message)
        if not was_canceled:
            self.accept()
