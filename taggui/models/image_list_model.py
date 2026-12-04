import bisect
import random
import re
import sys
from collections import Counter, deque
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

import exifread
import imagesize
from PySide6.QtCore import (QAbstractListModel, QModelIndex, QSize, Qt, Signal,
                            Slot)
from PySide6.QtGui import QIcon, QImageReader, QPixmap
from PySide6.QtWidgets import QMessageBox

from utils.image import (Image, get_file_signature, get_nl_caption_file_path,
                         get_tags_file_path, is_nl_caption_file)
from utils.settings import DEFAULT_SETTINGS, get_settings
from utils.utils import get_confirmation_dialog_reply, pluralize

UNDO_STACK_SIZE = 32


def get_file_paths(directory_path: Path) -> set[Path]:
    """
    Recursively get all file paths in a directory, including those in
    subdirectories.
    """
    file_paths = set()
    for path in directory_path.iterdir():
        if path.is_file():
            file_paths.add(path)
        elif path.is_dir():
            file_paths.update(get_file_paths(path))
    return file_paths


@dataclass
class HistoryItem:
    action_name: str
    tags: list[list[str]]
    should_ask_for_confirmation: bool
    # The natural language captions of the images, in the same order.
    nl_captions: list[str] | None = None


class Scope(str, Enum):
    ALL_IMAGES = 'All images'
    FILTERED_IMAGES = 'Filtered images'
    SELECTED_IMAGES = 'Selected images'


class ImageListModel(QAbstractListModel):
    update_undo_and_redo_actions_requested = Signal()
    # Emitted with the source index of an image whose natural language
    # caption changed outside the caption editor (undo, auto-captioning...).
    nl_caption_changed = Signal(QModelIndex)

    def __init__(self, image_list_image_width: int, tag_separator: str):
        super().__init__()
        self.image_list_image_width = image_list_image_width
        self.tag_separator = tag_separator
        self.images: list[Image] = []
        self.undo_stack = deque(maxlen=UNDO_STACK_SIZE)
        self.redo_stack = []
        self.proxy_image_list_model = None
        self.image_list_selection_model = None

    def rowCount(self, parent=None) -> int:
        return len(self.images)

    def data(self, index, role=None) -> Image | str | QIcon | QSize:
        image = self.images[index.row()]
        if role == Qt.ItemDataRole.UserRole:
            return image
        if role == Qt.ItemDataRole.DisplayRole:
            # The text shown next to the thumbnail in the image list.
            text = image.path.name
            if image.tags:
                caption = self.tag_separator.join(image.tags)
                text += f'\n{caption}'
            return text
        if role == Qt.ItemDataRole.DecorationRole:
            # The thumbnail. If the image already has a thumbnail stored, use
            # it. Otherwise, generate a thumbnail and save it to the image.
            if image.thumbnail:
                return image.thumbnail
            image_reader = QImageReader(str(image.path))
            # Rotate the image based on the orientation tag.
            image_reader.setAutoTransform(True)
            pixmap = QPixmap.fromImageReader(image_reader).scaledToWidth(
                self.image_list_image_width,
                Qt.TransformationMode.SmoothTransformation)
            thumbnail = QIcon(pixmap)
            image.thumbnail = thumbnail
            return thumbnail
        if role == Qt.ItemDataRole.SizeHintRole:
            if image.thumbnail:
                return image.thumbnail.availableSizes()[0]
            dimensions = image.dimensions
            if not dimensions:
                return QSize(self.image_list_image_width,
                             self.image_list_image_width)
            width, height = dimensions
            # Scale the dimensions to the image width.
            return QSize(self.image_list_image_width,
                         int(self.image_list_image_width * height / width))

    @staticmethod
    def get_image_paths(file_paths: set[Path]) -> set[Path]:
        """The paths of the files that have one of the image list formats."""
        settings = get_settings()
        image_suffixes_string = settings.value(
            'image_list_file_formats',
            defaultValue=DEFAULT_SETTINGS['image_list_file_formats'], type=str)
        image_suffixes = []
        for suffix in image_suffixes_string.split(','):
            suffix = suffix.strip().lower()
            if not suffix.startswith('.'):
                suffix = '.' + suffix
            image_suffixes.append(suffix)
        return {path for path in file_paths
                if path.suffix.lower() in image_suffixes}

    @staticmethod
    def read_image_dimensions(image_path: Path) -> tuple[int, int] | None:
        """The dimensions of an image, rotated by its Exif orientation."""
        try:
            dimensions = imagesize.get(image_path)
            # Check the Exif orientation tag and rotate the dimensions if
            # necessary.
            with open(image_path, 'rb') as image_file:
                try:
                    exif_tags = exifread.process_file(
                        image_file, details=False,
                        stop_tag='Image Orientation')
                    if 'Image Orientation' in exif_tags:
                        orientations = (exif_tags['Image Orientation']
                                        .values)
                        if any(value in orientations
                               for value in (5, 6, 7, 8)):
                            dimensions = (dimensions[1], dimensions[0])
                except Exception as exception:
                    print(f'Failed to get Exif tags for {image_path}: '
                          f'{exception}', file=sys.stderr)
        except (ValueError, OSError) as exception:
            print(f'Failed to get dimensions for {image_path}: '
                  f'{exception}', file=sys.stderr)
            dimensions = None
        return dimensions

    def create_image(self, image_path: Path, has_tags_file: bool,
                     has_nl_caption_file: bool) -> Image:
        """Read the dimensions, tags and caption of an image."""
        file_signature = get_file_signature(image_path)
        dimensions = self.read_image_dimensions(image_path)
        tags = []
        if has_tags_file:
            # `errors='replace'` inserts a replacement marker such as '?'
            # when there is malformed data.
            caption = get_tags_file_path(image_path).read_text(
                encoding='utf-8', errors='replace')
            if caption:
                tags = caption.split(self.tag_separator)
                tags = [tag.strip() for tag in tags]
                tags = [tag for tag in tags if tag]
        nl_caption = ''
        if has_nl_caption_file:
            nl_caption = get_nl_caption_file_path(image_path).read_text(
                encoding='utf-8', errors='replace').strip()
        return Image(image_path, dimensions, tags, nl_caption,
                     file_signature=file_signature)

    def load_directory(self, directory_path: Path):
        self.images.clear()
        self.undo_stack.clear()
        self.redo_stack.clear()
        self.update_undo_and_redo_actions_requested.emit()
        file_paths = get_file_paths(directory_path)
        image_paths = self.get_image_paths(file_paths)
        # Comparing paths is slow on some systems, so convert the paths to
        # strings.
        text_file_path_strings = {str(path) for path in file_paths
                                  if path.suffix == '.txt'
                                  and not is_nl_caption_file(path)}
        nl_caption_file_path_strings = {str(path) for path in file_paths
                                        if is_nl_caption_file(path)}
        for image_path in image_paths:
            image = self.create_image(
                image_path,
                has_tags_file=(str(get_tags_file_path(image_path))
                               in text_file_path_strings),
                has_nl_caption_file=(str(get_nl_caption_file_path(image_path))
                                     in nl_caption_file_path_strings))
            self.images.append(image)
        self.images.sort(key=lambda image_: image_.path)
        self.modelReset.emit()

    def get_history_items(self) -> list[HistoryItem]:
        return list(self.undo_stack) + self.redo_stack

    def sync_with_directory(self, directory_path: Path
                            ) -> tuple[list[Path], list[Path], list[Path]]:
        """
        Add the images that appeared in the directory, remove the ones that
        disappeared and refresh the ones whose files changed (e.g., cropped),
        keeping the other images, the selection and the undo history. Return
        the added, the removed and the modified image paths.
        """
        if not directory_path.is_dir():
            return [], [], []
        image_paths = self.get_image_paths(get_file_paths(directory_path))
        loaded_paths = {image.path for image in self.images}
        removed_rows = [row for row, image in enumerate(self.images)
                        if image.path not in image_paths]
        removed_paths = [self.images[row].path for row in removed_rows]
        added_paths = sorted(image_paths - loaded_paths)
        modified_paths = self.refresh_modified_images(image_paths)
        history_items = self.get_history_items()
        # Remove from the end so that the rows of the others do not change.
        for row in reversed(removed_rows):
            self.beginRemoveRows(QModelIndex(), row, row)
            del self.images[row]
            for history_item in history_items:
                del history_item.tags[row]
                if history_item.nl_captions is not None:
                    del history_item.nl_captions[row]
            self.endRemoveRows()
        for image_path in added_paths:
            image = self.create_image(
                image_path,
                has_tags_file=get_tags_file_path(image_path).is_file(),
                has_nl_caption_file=get_nl_caption_file_path(
                    image_path).is_file())
            row = bisect.bisect(self.images, image.path,
                                key=lambda image_: image_.path)
            self.beginInsertRows(QModelIndex(), row, row)
            self.images.insert(row, image)
            # The undo history keeps the current text of the new image, so
            # undoing an earlier action does not change it.
            for history_item in history_items:
                history_item.tags.insert(row, image.tags.copy())
                if history_item.nl_captions is not None:
                    history_item.nl_captions.insert(row, image.nl_caption)
            self.endInsertRows()
        return added_paths, removed_paths, modified_paths

    def refresh_modified_images(self, image_paths: set[Path]) -> list[Path]:
        """
        Reload the dimensions and thumbnail of the images whose files changed
        on disk. The tags and caption are not changed.
        """
        modified_paths = []
        for row, image in enumerate(self.images):
            if image.path not in image_paths:
                continue
            file_signature = get_file_signature(image.path)
            if file_signature is None or file_signature == image.file_signature:
                continue
            image.file_signature = file_signature
            image.dimensions = self.read_image_dimensions(image.path)
            # The thumbnail is generated again when the list needs it.
            image.thumbnail = None
            modified_paths.append(image.path)
            index = self.index(row)
            self.dataChanged.emit(index, index)
        return modified_paths

    def add_to_undo_stack(self, action_name: str,
                          should_ask_for_confirmation: bool):
        """
        Add the current state of the image tags and natural language captions
        to the undo stack.
        """
        tags = [image.tags.copy() for image in self.images]
        nl_captions = [image.nl_caption for image in self.images]
        self.undo_stack.append(HistoryItem(action_name, tags,
                                           should_ask_for_confirmation,
                                           nl_captions))
        self.redo_stack.clear()
        self.update_undo_and_redo_actions_requested.emit()

    def write_image_tags_to_disk(self, image: Image):
        try:
            get_tags_file_path(image.path).write_text(
                self.tag_separator.join(image.tags), encoding='utf-8',
                errors='replace')
        except OSError:
            error_message_box = QMessageBox()
            error_message_box.setWindowTitle('Error')
            error_message_box.setIcon(QMessageBox.Icon.Critical)
            error_message_box.setText(f'Failed to save tags for {image.path}.')
            error_message_box.exec()

    @staticmethod
    def write_image_nl_caption_to_disk(image: Image):
        """
        Save the natural language caption of an image. An empty caption removes
        the caption file instead of leaving an empty file.
        """
        nl_caption_file_path = get_nl_caption_file_path(image.path)
        try:
            if image.nl_caption:
                nl_caption_file_path.write_text(image.nl_caption,
                                                encoding='utf-8',
                                                errors='replace')
            elif nl_caption_file_path.exists():
                nl_caption_file_path.unlink()
        except OSError:
            error_message_box = QMessageBox()
            error_message_box.setWindowTitle('Error')
            error_message_box.setIcon(QMessageBox.Icon.Critical)
            error_message_box.setText(
                f'Failed to save the caption for {image.path}.')
            error_message_box.exec()

    def restore_history_tags(self, is_undo: bool):
        if is_undo:
            source_stack = self.undo_stack
            destination_stack = self.redo_stack
        else:
            # Redo.
            source_stack = self.redo_stack
            destination_stack = self.undo_stack
        if not source_stack:
            return
        history_item = source_stack[-1]
        if history_item.should_ask_for_confirmation:
            undo_or_redo_string = 'Undo' if is_undo else 'Redo'
            reply = get_confirmation_dialog_reply(
                title=undo_or_redo_string,
                question=f'{undo_or_redo_string} '
                         f'"{history_item.action_name}"?')
            if reply != QMessageBox.StandardButton.Yes:
                return
        source_stack.pop()
        tags = [image.tags for image in self.images]
        nl_captions = [image.nl_caption for image in self.images]
        destination_stack.append(HistoryItem(
            history_item.action_name, tags,
            history_item.should_ask_for_confirmation, nl_captions))
        history_nl_captions = history_item.nl_captions or nl_captions
        changed_image_indices = []
        for image_index, (image, history_image_tags,
                          history_image_nl_caption) in enumerate(
                zip(self.images, history_item.tags, history_nl_captions)):
            is_changed = False
            if image.tags != history_image_tags:
                image.tags = history_image_tags
                self.write_image_tags_to_disk(image)
                is_changed = True
            if image.nl_caption != history_image_nl_caption:
                image.nl_caption = history_image_nl_caption
                self.write_image_nl_caption_to_disk(image)
                self.nl_caption_changed.emit(self.index(image_index))
                is_changed = True
            if is_changed:
                changed_image_indices.append(image_index)
        if changed_image_indices:
            self.dataChanged.emit(self.index(changed_image_indices[0]),
                                  self.index(changed_image_indices[-1]))
        self.update_undo_and_redo_actions_requested.emit()

    @Slot()
    def undo(self):
        """Undo the last action."""
        self.restore_history_tags(is_undo=True)

    @Slot()
    def redo(self):
        """Redo the last undone action."""
        self.restore_history_tags(is_undo=False)

    def is_image_in_scope(self, scope: Scope | str, image_index: int,
                          image: Image) -> bool:
        if scope == Scope.ALL_IMAGES:
            return True
        if scope == Scope.FILTERED_IMAGES:
            return self.proxy_image_list_model.is_image_in_filtered_images(
                image)
        if scope == Scope.SELECTED_IMAGES:
            proxy_index = self.proxy_image_list_model.mapFromSource(
                self.index(image_index))
            return self.image_list_selection_model.isSelected(proxy_index)

    def get_text_match_count(self, text: str, scope: Scope | str,
                             whole_tags_only: bool, use_regex: bool) -> int:
        """Get the number of instances of a text in all captions."""
        match_count = 0
        for image_index, image in enumerate(self.images):
            if not self.is_image_in_scope(scope, image_index, image):
                continue
            if whole_tags_only:
                if use_regex:
                    match_count += len([
                        tag for tag in image.tags
                        if re.fullmatch(pattern=text, string=tag)
                    ])
                else:
                    match_count += image.tags.count(text)
            else:
                caption = self.tag_separator.join(image.tags)
                if use_regex:
                    match_count += len(re.findall(pattern=text,
                                                  string=caption))
                else:
                    match_count += caption.count(text)
        return match_count

    def find_and_replace(self, find_text: str, replace_text: str,
                         scope: Scope | str, use_regex: bool):
        """
        Find and replace arbitrary text in captions, within and across tag
        boundaries.
        """
        if not find_text:
            return
        self.add_to_undo_stack(action_name='Find and Replace',
                               should_ask_for_confirmation=True)
        changed_image_indices = []
        for image_index, image in enumerate(self.images):
            if not self.is_image_in_scope(scope, image_index, image):
                continue
            caption = self.tag_separator.join(image.tags)
            if use_regex:
                if not re.search(pattern=find_text, string=caption):
                    continue
                caption = re.sub(pattern=find_text, repl=replace_text,
                                 string=caption)
            else:
                if find_text not in caption:
                    continue
                caption = caption.replace(find_text, replace_text)
            changed_image_indices.append(image_index)
            image.tags = caption.split(self.tag_separator)
            self.write_image_tags_to_disk(image)
        if changed_image_indices:
            self.dataChanged.emit(self.index(changed_image_indices[0]),
                                  self.index(changed_image_indices[-1]))

    def sort_tags_alphabetically(self, do_not_reorder_first_tag: bool):
        """Sort the tags for each image in alphabetical order."""
        self.add_to_undo_stack(action_name='Sort Tags',
                               should_ask_for_confirmation=True)
        changed_image_indices = []
        for image_index, image in enumerate(self.images):
            if len(image.tags) < 2:
                continue
            old_caption = self.tag_separator.join(image.tags)
            if do_not_reorder_first_tag:
                first_tag = image.tags[0]
                image.tags = [first_tag] + sorted(image.tags[1:])
            else:
                image.tags.sort()
            new_caption = self.tag_separator.join(image.tags)
            if new_caption != old_caption:
                changed_image_indices.append(image_index)
                self.write_image_tags_to_disk(image)
        if changed_image_indices:
            self.dataChanged.emit(self.index(changed_image_indices[0]),
                                  self.index(changed_image_indices[-1]))

    def sort_tags_by_frequency(self, tag_counter: Counter,
                               do_not_reorder_first_tag: bool):
        """
        Sort the tags for each image by the total number of times a tag appears
        across all images.
        """
        self.add_to_undo_stack(action_name='Sort Tags',
                               should_ask_for_confirmation=True)
        changed_image_indices = []
        for image_index, image in enumerate(self.images):
            if len(image.tags) < 2:
                continue
            old_caption = self.tag_separator.join(image.tags)
            if do_not_reorder_first_tag:
                first_tag = image.tags[0]
                image.tags = [first_tag] + sorted(
                    image.tags[1:], key=lambda tag: tag_counter[tag],
                    reverse=True)
            else:
                image.tags.sort(key=lambda tag: tag_counter[tag], reverse=True)
            new_caption = self.tag_separator.join(image.tags)
            if new_caption != old_caption:
                changed_image_indices.append(image_index)
                self.write_image_tags_to_disk(image)
        if changed_image_indices:
            self.dataChanged.emit(self.index(changed_image_indices[0]),
                                  self.index(changed_image_indices[-1]))

    def reverse_tags_order(self, do_not_reorder_first_tag: bool):
        """Reverse the order of the tags for each image."""
        self.add_to_undo_stack(action_name='Reverse Order of Tags',
                               should_ask_for_confirmation=True)
        changed_image_indices = []
        for image_index, image in enumerate(self.images):
            if len(image.tags) < 2:
                continue
            changed_image_indices.append(image_index)
            if do_not_reorder_first_tag:
                image.tags = [image.tags[0]] + list(reversed(image.tags[1:]))
            else:
                image.tags = list(reversed(image.tags))
            self.write_image_tags_to_disk(image)
        if changed_image_indices:
            self.dataChanged.emit(self.index(changed_image_indices[0]),
                                  self.index(changed_image_indices[-1]))

    def shuffle_tags(self, do_not_reorder_first_tag: bool):
        """Shuffle the tags for each image randomly."""
        self.add_to_undo_stack(action_name='Shuffle Tags',
                               should_ask_for_confirmation=True)
        changed_image_indices = []
        for image_index, image in enumerate(self.images):
            if len(image.tags) < 2:
                continue
            changed_image_indices.append(image_index)
            if do_not_reorder_first_tag:
                first_tag, *remaining_tags = image.tags
                random.shuffle(remaining_tags)
                image.tags = [first_tag] + remaining_tags
            else:
                random.shuffle(image.tags)
            self.write_image_tags_to_disk(image)
        if changed_image_indices:
            self.dataChanged.emit(self.index(changed_image_indices[0]),
                                  self.index(changed_image_indices[-1]))

    def move_tags_to_front(self, tags_to_move: list[str]):
        """
        Move one or more tags to the front of the tags list for each image.
        """
        self.add_to_undo_stack(action_name='Move Tags to Front',
                               should_ask_for_confirmation=True)
        changed_image_indices = []
        for image_index, image in enumerate(self.images):
            if not any(tag in image.tags for tag in tags_to_move):
                continue
            old_caption = self.tag_separator.join(image.tags)
            moved_tags = []
            for tag in tags_to_move:
                tag_count = image.tags.count(tag)
                moved_tags.extend([tag] * tag_count)
            unmoved_tags = [tag for tag in image.tags if tag not in moved_tags]
            image.tags = moved_tags + unmoved_tags
            new_caption = self.tag_separator.join(image.tags)
            if new_caption != old_caption:
                changed_image_indices.append(image_index)
                self.write_image_tags_to_disk(image)
        if changed_image_indices:
            self.dataChanged.emit(self.index(changed_image_indices[0]),
                                  self.index(changed_image_indices[-1]))

    def remove_duplicate_tags(self) -> int:
        """
        Remove duplicate tags for each image. Return the number of removed
        tags.
        """
        self.add_to_undo_stack(action_name='Remove Duplicate Tags',
                               should_ask_for_confirmation=True)
        changed_image_indices = []
        removed_tag_count = 0
        for image_index, image in enumerate(self.images):
            tag_count = len(image.tags)
            unique_tag_count = len(set(image.tags))
            if tag_count == unique_tag_count:
                continue
            changed_image_indices.append(image_index)
            removed_tag_count += tag_count - unique_tag_count
            # Use a dictionary instead of a set to preserve the order.
            image.tags = list(dict.fromkeys(image.tags))
            self.write_image_tags_to_disk(image)
        if changed_image_indices:
            self.dataChanged.emit(self.index(changed_image_indices[0]),
                                  self.index(changed_image_indices[-1]))
        return removed_tag_count

    def remove_empty_tags(self) -> int:
        """
        Remove empty tags (tags that are empty strings or only contain
        whitespace) for each image. Return the number of removed tags.
        """
        self.add_to_undo_stack(action_name='Remove Empty Tags',
                               should_ask_for_confirmation=True)
        changed_image_indices = []
        removed_tag_count = 0
        for image_index, image in enumerate(self.images):
            old_tag_count = len(image.tags)
            image.tags = [tag for tag in image.tags if tag.strip()]
            new_tag_count = len(image.tags)
            if old_tag_count == new_tag_count:
                continue
            changed_image_indices.append(image_index)
            removed_tag_count += old_tag_count - new_tag_count
            self.write_image_tags_to_disk(image)
        if changed_image_indices:
            self.dataChanged.emit(self.index(changed_image_indices[0]),
                                  self.index(changed_image_indices[-1]))
        return removed_tag_count

    def update_image_tags(self, image_index: QModelIndex, tags: list[str]):
        image: Image = self.data(image_index, Qt.ItemDataRole.UserRole)
        if image.tags == tags:
            return
        image.tags = tags
        self.dataChanged.emit(image_index, image_index)
        self.write_image_tags_to_disk(image)

    def update_image_nl_caption(self, image_index: QModelIndex,
                                nl_caption: str, notify: bool = True):
        """
        Set the natural language caption of an image and save it. `notify`
        emits `nl_caption_changed`, so that the caption editor reloads it; the
        editor itself saves with `notify=False`.
        """
        image: Image = self.data(image_index, Qt.ItemDataRole.UserRole)
        nl_caption = nl_caption.strip()
        if image.nl_caption == nl_caption:
            return
        image.nl_caption = nl_caption
        self.write_image_nl_caption_to_disk(image)
        self.dataChanged.emit(image_index, image_index)
        if notify:
            self.nl_caption_changed.emit(image_index)

    def move_tags_to_nl_caption(self, image_indices: list[QModelIndex],
                                overwrite: bool) -> int:
        """
        Move the text of the tags of the images to their natural language
        captions and clear the tags. This converts captions that were saved as
        tags (e.g., by a captioning model) into natural language captions.
        Return the number of changed images.
        """
        image_indices = [index for index in image_indices
                         if self.data(index, Qt.ItemDataRole.UserRole).tags]
        if not image_indices:
            return 0
        self.add_to_undo_stack(action_name='Move Tags to Caption',
                               should_ask_for_confirmation=True)
        for image_index in image_indices:
            image: Image = self.data(image_index, Qt.ItemDataRole.UserRole)
            text = self.tag_separator.join(image.tags)
            if image.nl_caption and not overwrite:
                text = f'{image.nl_caption}\n{text}'
            image.nl_caption = text.strip()
            image.tags = []
            self.write_image_tags_to_disk(image)
            self.write_image_nl_caption_to_disk(image)
            self.nl_caption_changed.emit(image_index)
        min_image_index = min(image_indices, key=lambda index: index.row())
        max_image_index = max(image_indices, key=lambda index: index.row())
        self.dataChanged.emit(min_image_index, max_image_index)
        return len(image_indices)

    @Slot(list, list)
    def add_tags(self, tags: list[str], image_indices: list[QModelIndex]):
        """Add one or more tags to one or more images."""
        if not image_indices:
            return
        action_name = f'Add {pluralize("Tag", len(tags))}'
        should_ask_for_confirmation = len(image_indices) > 1
        self.add_to_undo_stack(action_name, should_ask_for_confirmation)
        for image_index in image_indices:
            image: Image = self.data(image_index, Qt.ItemDataRole.UserRole)
            image.tags.extend(tags)
            self.write_image_tags_to_disk(image)
        min_image_index = min(image_indices, key=lambda index: index.row())
        max_image_index = max(image_indices, key=lambda index: index.row())
        self.dataChanged.emit(min_image_index, max_image_index)

    @Slot(list, str)
    def rename_tags(self, old_tags: list[str], new_tag: str,
                    scope: Scope | str = Scope.ALL_IMAGES,
                    use_regex: bool = False):
        self.add_to_undo_stack(
            action_name=f'Rename {pluralize("Tag", len(old_tags))}',
            should_ask_for_confirmation=True)
        changed_image_indices = []
        for image_index, image in enumerate(self.images):
            if not self.is_image_in_scope(scope, image_index, image):
                continue
            if use_regex:
                pattern = old_tags[0]
                if not any(re.fullmatch(pattern=pattern, string=image_tag)
                           for image_tag in image.tags):
                    continue
                image.tags = [new_tag if re.fullmatch(pattern=pattern,
                                                      string=image_tag)
                              else image_tag for image_tag in image.tags]
            else:
                if not any(old_tag in image.tags for old_tag in old_tags):
                    continue
                image.tags = [new_tag if image_tag in old_tags else image_tag
                              for image_tag in image.tags]
            changed_image_indices.append(image_index)
            self.write_image_tags_to_disk(image)
        if changed_image_indices:
            self.dataChanged.emit(self.index(changed_image_indices[0]),
                                  self.index(changed_image_indices[-1]))

    @Slot(list)
    def delete_tags(self, tags: list[str],
                    scope: Scope | str = Scope.ALL_IMAGES,
                    use_regex: bool = False):
        self.add_to_undo_stack(
            action_name=f'Delete {pluralize("Tag", len(tags))}',
            should_ask_for_confirmation=True)
        changed_image_indices = []
        for image_index, image in enumerate(self.images):
            if not self.is_image_in_scope(scope, image_index, image):
                continue
            if use_regex:
                pattern = tags[0]
                if not any(re.fullmatch(pattern=pattern, string=image_tag)
                           for image_tag in image.tags):
                    continue
                image.tags = [image_tag for image_tag in image.tags
                              if not re.fullmatch(pattern=pattern,
                                                  string=image_tag)]
            else:
                if not any(tag in image.tags for tag in tags):
                    continue
                image.tags = [image_tag for image_tag in image.tags
                              if image_tag not in tags]
            changed_image_indices.append(image_index)
            self.write_image_tags_to_disk(image)
        if changed_image_indices:
            self.dataChanged.emit(self.index(changed_image_indices[0]),
                                  self.index(changed_image_indices[-1]))
