from pathlib import Path

from PySide6.QtCore import (QFileSystemWatcher, QModelIndex, QTimer, QUrl, Qt,
                            Slot)
from PySide6.QtGui import (QAction, QCloseEvent, QDesktopServices, QIcon,
                           QPixmap, QShortcut)
from PySide6.QtWidgets import (QApplication, QFileDialog, QMainWindow,
                               QMessageBox, QStackedWidget, QVBoxLayout,
                               QWidget)
from transformers import AutoTokenizer

from dialogs.batch_reorder_tags_dialog import BatchReorderTagsDialog
from dialogs.export_dataset_dialog import ExportDatasetDialog
from dialogs.find_and_replace_dialog import FindAndReplaceDialog
from dialogs.settings_dialog import SettingsDialog
from models.image_list_model import ImageListModel
from models.image_tag_list_model import ImageTagListModel
from models.proxy_image_list_model import ProxyImageListModel
from models.tag_counter_model import TagCounterModel
from utils.big_widgets import BigPushButton
from utils.dock_title_bar import install_dock_title_bar
from utils.image import Image
from utils.key_press_forwarder import KeyPressForwarder
from utils.settings import DEFAULT_SETTINGS, get_settings, get_tag_separator
from utils.shortcut_remover import ShortcutRemover
from utils.shortcuts import get_shortcut_manager
from utils.utils import get_resource_path, pluralize
from widgets.all_tags_editor import AllTagsEditor
from widgets.auto_captioner import AutoCaptioner
from widgets.image_caption_editor import ImageCaptionEditor
from widgets.image_list import ImageList
from widgets.image_tags_editor import ImageTagsEditor
from widgets.image_viewer import ImageViewer

ICON_PATH = Path('images/icon.ico')
GITHUB_REPOSITORY_URL = 'https://github.com/jhc13/taggui'
TOKENIZER_DIRECTORY_PATH = Path('clip-vit-base-patch32')
DIRECTORY_SYNC_DELAY_MILLISECONDS = 700


class MainWindow(QMainWindow):
    def __init__(self, app: QApplication):
        super().__init__()
        self.app = app
        self.settings = get_settings()
        # The path of the currently loaded directory. This is set later when a
        # directory is loaded.
        self.directory_path = None
        image_list_image_width = self.settings.value(
            'image_list_image_width',
            defaultValue=DEFAULT_SETTINGS['image_list_image_width'], type=int)
        tag_separator = get_tag_separator()
        self.image_list_model = ImageListModel(image_list_image_width,
                                               tag_separator)
        tokenizer = AutoTokenizer.from_pretrained(
            get_resource_path(TOKENIZER_DIRECTORY_PATH))
        self.proxy_image_list_model = ProxyImageListModel(
            self.image_list_model, tokenizer, tag_separator)
        self.image_list_model.proxy_image_list_model = (
            self.proxy_image_list_model)
        self.tag_counter_model = TagCounterModel()
        # Watches the loaded directory and its subdirectories, so that images
        # added or deleted outside TagGUI appear in or disappear from the list.
        self.directory_watcher = QFileSystemWatcher(self)
        self.directory_watcher.directoryChanged.connect(
            self.schedule_directory_sync)
        # Waits for a burst of file system changes (e.g., copying many images)
        # to end before syncing once.
        self.directory_sync_timer = QTimer(self)
        self.directory_sync_timer.setSingleShot(True)
        self.directory_sync_timer.setInterval(DIRECTORY_SYNC_DELAY_MILLISECONDS)
        self.directory_sync_timer.timeout.connect(self.sync_directory)
        # The directory watcher may not report files that are only modified
        # (e.g., an image cropped and saved in an image editor), so also sync
        # when TagGUI becomes active again.
        self.app.applicationStateChanged.connect(
            self.sync_directory_when_activated)
        self.image_tag_list_model = ImageTagListModel()

        self.setWindowIcon(QIcon(QPixmap(get_resource_path(ICON_PATH))))
        # Not setting this results in some ugly colors.
        self.setPalette(self.app.style().standardPalette())
        # The font size must be set before creating the widgets to ensure that
        # everything has the correct font size.
        self.set_font_size()
        self.image_viewer = ImageViewer(self.proxy_image_list_model)
        self.create_central_widget()
        self.image_list = ImageList(self.proxy_image_list_model,
                                    tag_separator, image_list_image_width)
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea,
                           self.image_list)
        self.image_tags_editor = ImageTagsEditor(
            self.proxy_image_list_model, self.tag_counter_model,
            self.image_tag_list_model, self.image_list, tokenizer,
            tag_separator)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea,
                           self.image_tags_editor)
        self.image_caption_editor = ImageCaptionEditor(
            self.proxy_image_list_model, self.image_list_model)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea,
                           self.image_caption_editor)
        # Put the caption editor below the image tags editor.
        self.splitDockWidget(self.image_tags_editor, self.image_caption_editor,
                             Qt.Orientation.Vertical)
        self.all_tags_editor = AllTagsEditor(self.tag_counter_model)
        self.tag_counter_model.all_tags_list = (self.all_tags_editor
                                                .all_tags_list)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea,
                           self.all_tags_editor)
        self.auto_captioner = AutoCaptioner(self.image_list_model,
                                            self.image_list)
        self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea,
                           self.auto_captioner)
        self.tabifyDockWidget(self.all_tags_editor, self.auto_captioner)
        self.all_tags_editor.raise_()
        # Title bars with minimize and close buttons. Panes cannot float.
        self.dock_widgets = (self.image_list, self.image_tags_editor,
                             self.image_caption_editor, self.all_tags_editor,
                             self.auto_captioner)
        self.dock_title_bars = [install_dock_title_bar(dock_widget)
                                for dock_widget in self.dock_widgets]
        # Set default widths for the dock widgets.
        # Temporarily set a size for the window so that the dock widgets can be
        # expanded to their default widths. If the window geometry was
        # previously saved, it will be restored later.
        self.resize(image_list_image_width * 8,
                    int(image_list_image_width * 4.5))
        self.resizeDocks([self.image_list, self.image_tags_editor,
                          self.all_tags_editor],
                         [int(image_list_image_width * 2.5)] * 3,
                         Qt.Orientation.Horizontal)
        # Disable some widgets until a directory is loaded.
        self.image_tags_editor.tag_input_box.setDisabled(True)
        self.auto_captioner.start_cancel_button.setDisabled(True)
        self.reload_directory_action = QAction('Reload Directory', parent=self)
        self.reload_directory_action.setDisabled(True)
        self.undo_action = QAction('Undo', parent=self)
        self.redo_action = QAction('Redo', parent=self)
        self.toggle_image_list_action = QAction('Images', parent=self)
        self.toggle_image_tags_editor_action = QAction('Image Tags',
                                                       parent=self)
        self.toggle_image_caption_editor_action = QAction('Image Caption',
                                                          parent=self)
        self.toggle_all_tags_editor_action = QAction('All Tags', parent=self)
        self.toggle_auto_captioner_action = QAction('Auto-Captioner',
                                                    parent=self)
        self.create_menus()

        self.image_list_selection_model = (self.image_list.list_view
                                           .selectionModel())
        self.image_list_model.image_list_selection_model = (
            self.image_list_selection_model)
        self.connect_image_list_signals()
        self.connect_image_tags_editor_signals()
        self.connect_image_caption_editor_signals()
        self.connect_all_tags_editor_signals()
        self.connect_auto_captioner_signals()
        # Forward any unhandled image changing key presses to the image list.
        key_press_forwarder = KeyPressForwarder(
            parent=self, target=self.image_list.list_view,
            keys_to_forward=(Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_PageUp,
                             Qt.Key.Key_PageDown, Qt.Key.Key_Home,
                             Qt.Key.Key_End))
        self.installEventFilter(key_press_forwarder)
        shortcut_manager = get_shortcut_manager()
        # Remove the undo and redo shortcuts from text input boxes to prevent
        # them from conflicting with the undo and redo actions.
        shortcut_remover = ShortcutRemover(
            parent=self,
            get_shortcuts=lambda: shortcut_manager.get_key_combinations(
                ('undo', 'redo')))
        self.image_list.filter_line_edit.installEventFilter(shortcut_remover)
        self.image_tags_editor.tag_input_box.installEventFilter(
            shortcut_remover)
        self.all_tags_editor.filter_line_edit.installEventFilter(
            shortcut_remover)
        # Set keyboard shortcuts. The key sequences are configurable in the
        # settings dialog.
        shortcut_slots = {
            'focus_filter_images_box': (
                self.image_list.raise_,
                self.image_list.filter_line_edit.setFocus),
            'focus_add_tag_box': (
                self.image_tags_editor.raise_,
                self.image_tags_editor.tag_input_box.setFocus),
            'focus_image_tags_list': (
                self.image_tags_editor.raise_,
                self.image_tags_editor.image_tags_list.setFocus,
                self.image_tags_editor.select_first_tag),
            'focus_search_tags_box': (
                self.all_tags_editor.raise_,
                self.all_tags_editor.filter_line_edit.setFocus),
            'focus_image_caption': (
                self.image_caption_editor.raise_,
                self.image_caption_editor.text_edit.setFocus),
            'focus_auto_captioning_button': (
                self.auto_captioner.raise_,
                self.auto_captioner.start_cancel_button.setFocus),
            'previous_image': (self.image_list.go_to_previous_image,),
            'next_image': (self.image_list.go_to_next_image,),
            'jump_to_first_untagged_image': (
                self.image_list.jump_to_first_untagged_image,),
        }
        for shortcut_id, slots in shortcut_slots.items():
            shortcut = QShortcut(self)
            for slot in slots:
                shortcut.activated.connect(slot)
            shortcut_manager.register(shortcut_id, shortcut)
        # The default arrangement of the panes, for View -> Reset Layout. It
        # is saved before the user's layout is restored.
        self.default_window_state = self.saveState()
        self.restore()
        self.image_tags_editor.tag_input_box.setFocus()

    def closeEvent(self, event: QCloseEvent):
        """Save the window geometry and state before closing."""
        self.image_caption_editor.save_caption()
        self.settings.setValue('geometry', self.saveGeometry())
        self.settings.setValue('window_state', self.saveState())
        super().closeEvent(event)

    def set_font_size(self):
        font = self.app.font()
        font_size = self.settings.value(
            'font_size', defaultValue=DEFAULT_SETTINGS['font_size'], type=int)
        font.setPointSize(font_size)
        self.app.setFont(font)

    def create_central_widget(self):
        central_widget = QStackedWidget()
        # Put the button inside a widget so that it will not fill up the entire
        # space.
        load_directory_widget = QWidget()
        load_directory_button = BigPushButton('Load Directory...')
        load_directory_button.clicked.connect(self.select_and_load_directory)
        QVBoxLayout(load_directory_widget).addWidget(
            load_directory_button, alignment=Qt.AlignmentFlag.AlignCenter)
        central_widget.addWidget(load_directory_widget)
        central_widget.addWidget(self.image_viewer)
        self.setCentralWidget(central_widget)

    def load_directory(self, path: Path, select_index: int = 0,
                       save_path_to_settings: bool = False):
        # Save a caption that is still being edited before the images are
        # reloaded.
        self.image_caption_editor.save_caption()
        self.directory_path = path.resolve()
        if save_path_to_settings:
            self.settings.setValue('directory_path', str(self.directory_path))
        self.setWindowTitle(path.name)
        self.image_list_model.load_directory(path)
        self.watch_directory()
        self.image_list.filter_line_edit.clear()
        self.all_tags_editor.filter_line_edit.clear()
        # Clear the current index first to make sure that the `currentChanged`
        # signal is emitted even if the image at the index is already selected.
        self.image_list_selection_model.clearCurrentIndex()
        self.image_list.list_view.setCurrentIndex(
            self.proxy_image_list_model.index(select_index, 0))
        self.centralWidget().setCurrentWidget(self.image_viewer)
        self.reload_directory_action.setDisabled(False)
        self.export_dataset_action.setDisabled(False)
        self.image_tags_editor.tag_input_box.setDisabled(False)
        self.auto_captioner.start_cancel_button.setDisabled(False)

    def watch_directory(self):
        """Watch the loaded directory and all of its subdirectories."""
        watched_paths = self.directory_watcher.directories()
        if watched_paths:
            self.directory_watcher.removePaths(watched_paths)
        if self.directory_path is None or not self.directory_path.is_dir():
            return
        directory_paths = [str(self.directory_path)]
        try:
            directory_paths.extend(str(path) for path
                                   in self.directory_path.rglob('*')
                                   if path.is_dir())
        except OSError as exception:
            print(f'Failed to list the subdirectories of '
                  f'{self.directory_path}: {exception}')
        self.directory_watcher.addPaths(directory_paths)

    @Slot()
    def schedule_directory_sync(self):
        self.directory_sync_timer.start()

    @Slot(Qt.ApplicationState)
    def sync_directory_when_activated(self, state: Qt.ApplicationState):
        if state == Qt.ApplicationState.ApplicationActive:
            self.directory_sync_timer.start()

    @Slot()
    def sync_directory(self):
        """
        Add the images that were added to the directory and remove the ones
        that were deleted, without reloading the whole directory.
        """
        if self.directory_path is None:
            return
        # Auto-captioning refers to the images by their position in the list,
        # so wait until it finishes.
        if self.auto_captioner.is_captioning:
            self.directory_sync_timer.start()
            return
        # A caption being edited is saved first, in case its image was
        # removed.
        self.image_caption_editor.save_caption()
        try:
            added_paths, removed_paths, modified_paths = (
                self.image_list_model.sync_with_directory(self.directory_path))
        except OSError as exception:
            # For example, the directory is being moved or deleted.
            print(f'Failed to sync the directory {self.directory_path}: '
                  f'{exception}')
            return
        # New subdirectories also have to be watched.
        self.watch_directory()
        if modified_paths:
            # Lay out the list again for the new thumbnail sizes.
            self.image_list.list_view.doItemsLayout()
            # Reload the displayed image if it was changed (e.g., cropped).
            current_index = self.image_list.list_view.currentIndex()
            if current_index.isValid():
                current_image: Image = self.proxy_image_list_model.data(
                    current_index, Qt.ItemDataRole.UserRole)
                if current_image.path in modified_paths:
                    self.image_viewer.load_image(current_index)
        if not added_paths and not removed_paths and not modified_paths:
            return
        print(f'Directory changed: {len(added_paths)} '
              f'{pluralize("image", len(added_paths))} added, '
              f'{len(removed_paths)} '
              f'{pluralize("image", len(removed_paths))} removed, '
              f'{len(modified_paths)} '
              f'{pluralize("image", len(modified_paths))} modified.')
        # Select an image if the list had none selected.
        if (not self.image_list.list_view.currentIndex().isValid()
                and self.proxy_image_list_model.rowCount() > 0):
            self.image_list.list_view.setCurrentIndex(
                self.proxy_image_list_model.index(0, 0))

    @Slot()
    def select_and_load_directory(self):
        initial_directory = (str(self.directory_path)
                             if self.directory_path else '')
        load_directory_path = QFileDialog.getExistingDirectory(
            parent=self, caption='Select directory to load images from',
            dir=initial_directory)
        if not load_directory_path:
            return
        self.load_directory(Path(load_directory_path),
                            save_path_to_settings=True)

    @Slot()
    def reload_directory(self):
        # Save the filter text and the index of the selected image to restore
        # them after reloading the directory.
        filter_text = self.image_list.filter_line_edit.text()
        select_index_key = ('image_index'
                            if self.proxy_image_list_model.filter is None
                            else 'filtered_image_index')
        select_index = self.settings.value(select_index_key, type=int) or 0
        self.load_directory(self.directory_path)
        self.image_list.filter_line_edit.setText(filter_text)
        # If the selected image index is out of bounds due to images being
        # deleted, select the last image.
        if select_index >= self.proxy_image_list_model.rowCount():
            select_index = self.proxy_image_list_model.rowCount() - 1
        self.image_list.list_view.setCurrentIndex(
            self.proxy_image_list_model.index(select_index, 0))

    @Slot()
    def show_settings_dialog(self):
        settings_dialog = SettingsDialog(parent=self)
        settings_dialog.exec()

    @Slot()
    def show_find_and_replace_dialog(self):
        find_and_replace_dialog = FindAndReplaceDialog(
            parent=self, image_list_model=self.image_list_model)
        find_and_replace_dialog.exec()

    @Slot()
    def show_batch_reorder_tags_dialog(self):
        batch_reorder_tags_dialog = BatchReorderTagsDialog(
            parent=self, image_list_model=self.image_list_model,
            tag_counter_model=self.tag_counter_model)
        batch_reorder_tags_dialog.exec()

    @Slot()
    def remove_duplicate_tags(self):
        removed_tag_count = self.image_list_model.remove_duplicate_tags()
        message_box = QMessageBox()
        message_box.setWindowTitle('Remove Duplicate Tags')
        message_box.setIcon(QMessageBox.Icon.Information)
        if not removed_tag_count:
            text = 'No duplicate tags were found.'
        else:
            text = (f'Removed {removed_tag_count} duplicate '
                    f'{pluralize("tag", removed_tag_count)}.')
        message_box.setText(text)
        message_box.exec()

    @Slot()
    def remove_empty_tags(self):
        removed_tag_count = self.image_list_model.remove_empty_tags()
        message_box = QMessageBox()
        message_box.setWindowTitle('Remove Empty Tags')
        message_box.setIcon(QMessageBox.Icon.Information)
        if not removed_tag_count:
            text = 'No empty tags were found.'
        else:
            text = (f'Removed {removed_tag_count} empty '
                    f'{pluralize("tag", removed_tag_count)}.')
        message_box.setText(text)
        message_box.exec()

    def create_menus(self):
        menu_bar = self.menuBar()

        file_menu = menu_bar.addMenu('File')
        load_directory_action = QAction('Load Directory...', parent=self)
        shortcut_manager = get_shortcut_manager()
        shortcut_manager.register('load_directory', load_directory_action)
        load_directory_action.triggered.connect(self.select_and_load_directory)
        file_menu.addAction(load_directory_action)
        shortcut_manager.register('reload_directory',
                                  self.reload_directory_action)
        self.reload_directory_action.triggered.connect(self.reload_directory)
        file_menu.addAction(self.reload_directory_action)
        self.export_dataset_action = QAction('Export Dataset...', parent=self)
        shortcut_manager.register('export_dataset', self.export_dataset_action)
        self.export_dataset_action.triggered.connect(
            self.show_export_dataset_dialog)
        self.export_dataset_action.setDisabled(True)
        file_menu.addAction(self.export_dataset_action)
        settings_action = QAction('Settings...', parent=self)
        shortcut_manager.register('settings', settings_action)
        settings_action.triggered.connect(self.show_settings_dialog)
        file_menu.addAction(settings_action)
        exit_action = QAction('Exit', parent=self)
        shortcut_manager.register('exit', exit_action)
        exit_action.triggered.connect(self.close)
        file_menu.addAction(exit_action)

        edit_menu = menu_bar.addMenu('Edit')
        shortcut_manager.register('undo', self.undo_action)
        self.undo_action.triggered.connect(self.image_list_model.undo)
        self.undo_action.setDisabled(True)
        edit_menu.addAction(self.undo_action)
        shortcut_manager.register('redo', self.redo_action)
        self.redo_action.triggered.connect(self.image_list_model.redo)
        self.redo_action.setDisabled(True)
        edit_menu.addAction(self.redo_action)
        find_and_replace_action = QAction('Find and Replace...', parent=self)
        shortcut_manager.register('find_and_replace',
                                  find_and_replace_action)
        find_and_replace_action.triggered.connect(
            self.show_find_and_replace_dialog)
        edit_menu.addAction(find_and_replace_action)
        batch_reorder_tags_action = QAction('Batch Reorder Tags...',
                                            parent=self)
        shortcut_manager.register('batch_reorder_tags',
                                  batch_reorder_tags_action)
        batch_reorder_tags_action.triggered.connect(
            self.show_batch_reorder_tags_dialog)
        edit_menu.addAction(batch_reorder_tags_action)
        remove_duplicate_tags_action = QAction('Remove Duplicate Tags',
                                               parent=self)
        shortcut_manager.register('remove_duplicate_tags',
                                  remove_duplicate_tags_action)
        remove_duplicate_tags_action.triggered.connect(
            self.remove_duplicate_tags)
        edit_menu.addAction(remove_duplicate_tags_action)
        remove_empty_tags_action = QAction('Remove Empty Tags', parent=self)
        shortcut_manager.register('remove_empty_tags',
                                  remove_empty_tags_action)
        remove_empty_tags_action.triggered.connect(
            self.remove_empty_tags)
        edit_menu.addAction(remove_empty_tags_action)
        edit_menu.addSeparator()
        move_tags_to_caption_action = QAction(
            'Move Tags of Selected Images to Caption', parent=self)
        shortcut_manager.register('move_tags_to_caption',
                                  move_tags_to_caption_action)
        move_tags_to_caption_action.triggered.connect(
            self.move_tags_to_caption)
        edit_menu.addAction(move_tags_to_caption_action)

        view_menu = menu_bar.addMenu('View')
        self.toggle_image_list_action.setCheckable(True)
        self.toggle_image_tags_editor_action.setCheckable(True)
        self.toggle_image_caption_editor_action.setCheckable(True)
        self.toggle_all_tags_editor_action.setCheckable(True)
        self.toggle_auto_captioner_action.setCheckable(True)
        self.toggle_image_list_action.triggered.connect(
            lambda is_checked: self.image_list.setVisible(is_checked))
        self.toggle_image_tags_editor_action.triggered.connect(
            lambda is_checked: self.image_tags_editor.setVisible(is_checked))
        self.toggle_image_caption_editor_action.triggered.connect(
            lambda is_checked: self.image_caption_editor.setVisible(
                is_checked))
        self.toggle_all_tags_editor_action.triggered.connect(
            lambda is_checked: self.all_tags_editor.setVisible(is_checked))
        self.toggle_auto_captioner_action.triggered.connect(
            lambda is_checked: self.auto_captioner.setVisible(is_checked))
        view_menu.addAction(self.toggle_image_list_action)
        view_menu.addAction(self.toggle_image_tags_editor_action)
        view_menu.addAction(self.toggle_image_caption_editor_action)
        view_menu.addAction(self.toggle_all_tags_editor_action)
        view_menu.addAction(self.toggle_auto_captioner_action)
        view_menu.addSeparator()
        reset_layout_action = QAction('Reset Layout', parent=self)
        reset_layout_action.triggered.connect(self.reset_layout)
        view_menu.addAction(reset_layout_action)

        help_menu = menu_bar.addMenu('Help')
        open_github_repository_action = QAction('GitHub', parent=self)
        open_github_repository_action.triggered.connect(
            lambda: QDesktopServices.openUrl(QUrl(GITHUB_REPOSITORY_URL)))
        help_menu.addAction(open_github_repository_action)

    @Slot()
    def reset_layout(self):
        """Restore every pane and go back to the default arrangement."""
        for title_bar in self.dock_title_bars:
            title_bar.set_minimized(False)
        for dock_widget in self.dock_widgets:
            dock_widget.show()
        self.restoreState(self.default_window_state)
        image_list_image_width = self.settings.value(
            'image_list_image_width',
            defaultValue=DEFAULT_SETTINGS['image_list_image_width'], type=int)
        self.resizeDocks([self.image_list, self.image_tags_editor,
                          self.all_tags_editor],
                         [int(image_list_image_width * 2.5)] * 3,
                         Qt.Orientation.Horizontal)
        self.all_tags_editor.raise_()

    @Slot()
    def show_export_dataset_dialog(self):
        # Save a caption that is still being edited so that it is exported.
        self.image_caption_editor.save_caption()
        ExportDatasetDialog(parent=self,
                            image_list_model=self.image_list_model).exec()

    @Slot()
    def move_tags_to_caption(self):
        """
        Move the text of the tags of the selected images to their natural
        language captions, for captions that were generated into the tags.
        """
        self.image_caption_editor.save_caption()
        image_indices = self.image_list.get_selected_image_indices()
        images_with_tags = [
            index for index in image_indices
            if self.image_list_model.data(index, Qt.ItemDataRole.UserRole).tags]
        if not images_with_tags:
            QMessageBox.information(self, 'Move Tags to Caption',
                                    'The selected images have no tags.')
            return
        count = len(images_with_tags)
        reply = QMessageBox.question(
            self, 'Move Tags to Caption',
            f'Move the tags of {count} selected '
            f'{pluralize("image", count)} to '
            f'{"its" if count == 1 else "their"} '
            f'{pluralize("caption", count)} and clear the tags? The text is '
            f'added after any existing caption. This can be undone.')
        if reply != QMessageBox.StandardButton.Yes:
            return
        self.image_list_model.move_tags_to_nl_caption(images_with_tags,
                                                      overwrite=False)

    @Slot()
    def update_undo_and_redo_actions(self):
        if self.image_list_model.undo_stack:
            undo_action_name = self.image_list_model.undo_stack[-1].action_name
            self.undo_action.setText(f'Undo "{undo_action_name}"')
            self.undo_action.setDisabled(False)
        else:
            self.undo_action.setText('Undo')
            self.undo_action.setDisabled(True)
        if self.image_list_model.redo_stack:
            redo_action_name = self.image_list_model.redo_stack[-1].action_name
            self.redo_action.setText(f'Redo "{redo_action_name}"')
            self.redo_action.setDisabled(False)
        else:
            self.redo_action.setText('Redo')
            self.redo_action.setDisabled(True)

    @Slot()
    def set_image_list_filter(self):
        filter_ = self.image_list.filter_line_edit.parse_filter_text()
        self.proxy_image_list_model.filter = filter_
        # Apply the new filter.
        self.proxy_image_list_model.invalidateFilter()
        if filter_ is None:
            all_tags_list_selection_model = (self.all_tags_editor
                                             .all_tags_list.selectionModel())
            all_tags_list_selection_model.clearSelection()
            # Clear the current index.
            self.all_tags_editor.all_tags_list.setCurrentIndex(QModelIndex())
            # Select the previously selected image in the unfiltered image
            # list.
            select_index = self.settings.value('image_index', type=int) or 0
            self.image_list.list_view.setCurrentIndex(
                self.proxy_image_list_model.index(select_index, 0))
        else:
            # Select the first image.
            self.image_list.list_view.setCurrentIndex(
                self.proxy_image_list_model.index(0, 0))

    @Slot()
    def save_image_index(self, proxy_image_index: QModelIndex):
        """Save the index of the currently selected image."""
        settings_key = ('image_index'
                        if self.proxy_image_list_model.filter is None
                        else 'filtered_image_index')
        self.settings.setValue(settings_key, proxy_image_index.row())

    def connect_image_list_signals(self):
        self.image_list.filter_line_edit.textChanged.connect(
            self.set_image_list_filter)
        self.image_list_selection_model.currentChanged.connect(
            self.save_image_index)
        self.image_list_selection_model.currentChanged.connect(
            self.image_list.update_image_index_label)
        self.image_list_selection_model.currentChanged.connect(
            self.image_viewer.load_image)
        self.image_list_selection_model.currentChanged.connect(
            self.image_tags_editor.load_image_tags)
        self.image_list_model.modelReset.connect(
            lambda: self.tag_counter_model.count_tags(
                self.image_list_model.images))
        # Images added or removed when the directory changes on disk.
        self.image_list_model.rowsInserted.connect(
            lambda: self.tag_counter_model.count_tags(
                self.image_list_model.images))
        self.image_list_model.rowsRemoved.connect(
            lambda: self.tag_counter_model.count_tags(
                self.image_list_model.images))
        self.image_list_model.dataChanged.connect(
            lambda: self.tag_counter_model.count_tags(
                self.image_list_model.images))
        self.image_list_model.dataChanged.connect(
            self.image_tags_editor.reload_image_tags_if_changed)
        self.image_list_model.update_undo_and_redo_actions_requested.connect(
            self.update_undo_and_redo_actions)
        # Rows are inserted or removed from the proxy image list model when the
        # filter is changed.
        self.proxy_image_list_model.rowsInserted.connect(
            lambda: self.image_list.update_image_index_label(
                self.image_list.list_view.currentIndex()))
        self.proxy_image_list_model.rowsRemoved.connect(
            lambda: self.image_list.update_image_index_label(
                self.image_list.list_view.currentIndex()))
        self.image_list.list_view.directory_reload_requested.connect(
            self.reload_directory)
        self.image_list.list_view.tags_paste_requested.connect(
            self.image_list_model.add_tags)
        # Connecting the signal directly without `isVisible()` causes the menu
        # item to be unchecked when the widget is an inactive tab.
        self.image_list.visibilityChanged.connect(
            lambda: self.toggle_image_list_action.setChecked(
                self.image_list.isVisible()))

    @Slot()
    def update_image_tags(self):
        image_index = self.image_tags_editor.image_index
        if not image_index.isValid():
            # The image was removed from the directory.
            return
        image: Image = self.image_list_model.data(image_index,
                                                  Qt.ItemDataRole.UserRole)
        old_tags = image.tags
        new_tags = self.image_tag_list_model.stringList()
        if old_tags == new_tags:
            return
        old_tags_count = len(old_tags)
        new_tags_count = len(new_tags)
        if new_tags_count > old_tags_count:
            self.image_list_model.add_to_undo_stack(
                action_name='Add Tag', should_ask_for_confirmation=False)
        elif new_tags_count == old_tags_count:
            if set(new_tags) == set(old_tags):
                self.image_list_model.add_to_undo_stack(
                    action_name='Reorder Tags',
                    should_ask_for_confirmation=False)
            else:
                self.image_list_model.add_to_undo_stack(
                    action_name='Rename Tag',
                    should_ask_for_confirmation=False)
        elif old_tags_count - new_tags_count == 1:
            self.image_list_model.add_to_undo_stack(
                action_name='Delete Tag', should_ask_for_confirmation=False)
        else:
            self.image_list_model.add_to_undo_stack(
                action_name='Delete Tags', should_ask_for_confirmation=False)
        self.image_list_model.update_image_tags(image_index, new_tags)

    def connect_image_tags_editor_signals(self):
        # `rowsInserted` does not have to be connected because `dataChanged`
        # is emitted when a tag is added.
        self.image_tag_list_model.modelReset.connect(self.update_image_tags)
        self.image_tag_list_model.dataChanged.connect(self.update_image_tags)
        self.image_tag_list_model.rowsMoved.connect(self.update_image_tags)
        self.image_tags_editor.visibilityChanged.connect(
            lambda: self.toggle_image_tags_editor_action.setChecked(
                self.image_tags_editor.isVisible()))
        self.image_tags_editor.tag_input_box.tags_addition_requested.connect(
            self.image_list_model.add_tags)

    def connect_image_caption_editor_signals(self):
        self.image_list_selection_model.currentChanged.connect(
            self.image_caption_editor.load_image_caption)
        self.image_list_model.nl_caption_changed.connect(
            self.image_caption_editor.reload_if_changed)
        self.image_caption_editor.visibilityChanged.connect(
            lambda: self.toggle_image_caption_editor_action.setChecked(
                self.image_caption_editor.isVisible()))

    @Slot()
    def set_image_list_filter_text(self, selected_tag: str):
        """
        Construct and set the image list filter text from the selected tag in
        the all tags list.
        """
        escaped_selected_tag = (selected_tag.replace('\\', '\\\\')
                                .replace('"', r'\"').replace("'", r"\'"))
        self.image_list.filter_line_edit.setText(
            f'tag:"{escaped_selected_tag}"')

    @Slot(str)
    def add_tag_to_selected_images(self, tag: str):
        selected_image_indices = self.image_list.get_selected_image_indices()
        self.image_list_model.add_tags([tag], selected_image_indices)
        self.image_tags_editor.select_last_tag()

    def connect_all_tags_editor_signals(self):
        self.all_tags_editor.clear_filter_button.clicked.connect(
            self.image_list.filter_line_edit.clear)
        self.tag_counter_model.tags_renaming_requested.connect(
            self.image_list_model.rename_tags)
        self.tag_counter_model.tags_renaming_requested.connect(
            self.image_list.filter_line_edit.clear)
        self.all_tags_editor.all_tags_list.image_list_filter_requested.connect(
            self.set_image_list_filter_text)
        self.all_tags_editor.all_tags_list.tag_addition_requested.connect(
            self.add_tag_to_selected_images)
        self.all_tags_editor.all_tags_list.tags_deletion_requested.connect(
            self.image_list_model.delete_tags)
        self.all_tags_editor.all_tags_list.tags_deletion_requested.connect(
            self.image_list.filter_line_edit.clear)
        self.all_tags_editor.visibilityChanged.connect(
            lambda: self.toggle_all_tags_editor_action.setChecked(
                self.all_tags_editor.isVisible()))

    def connect_auto_captioner_signals(self):
        self.auto_captioner.nl_caption_generated.connect(
            self.image_list_model.update_image_nl_caption)
        self.auto_captioner.caption_generated.connect(
            lambda image_index, _, tags:
            self.image_list_model.update_image_tags(image_index, tags))
        self.auto_captioner.caption_generated.connect(
            lambda image_index, *_:
            self.image_tags_editor.reload_image_tags_if_changed(image_index,
                                                                image_index))
        self.auto_captioner.visibilityChanged.connect(
            lambda: self.toggle_auto_captioner_action.setChecked(
                self.auto_captioner.isVisible()))

    def restore(self):
        # Restore the window geometry and state.
        if self.settings.contains('geometry'):
            self.restoreGeometry(self.settings.value('geometry', type=bytes))
        else:
            self.showMaximized()
        self.restoreState(self.settings.value('window_state', type=bytes))
        # A pane saved as a floating window goes back into the main window,
        # since floating is disabled.
        for dock_widget in self.dock_widgets:
            if dock_widget.isFloating():
                dock_widget.setFloating(False)
        # Get the last index of the last selected image.
        if self.settings.contains('image_index'):
            image_index = self.settings.value('image_index', type=int)
        else:
            image_index = 0
        # Load the last loaded directory.
        if self.settings.contains('directory_path'):
            directory_path = Path(self.settings.value('directory_path',
                                                      type=str))
            if directory_path.is_dir():
                self.load_directory(directory_path, select_index=image_index)
