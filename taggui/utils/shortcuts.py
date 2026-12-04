"""
Configurable keyboard shortcuts.

Every shortcut of the application is declared once in `SHORTCUT_DEFINITIONS`.
The widgets that own the `QAction` or `QShortcut` objects register them with
the `ShortcutManager`, which applies the user's key sequences (saved in the
settings under `shortcuts/<id>`) and re-applies them as soon as they are
changed in the settings dialog.
"""
import json
from dataclasses import dataclass

from PySide6.QtCore import QKeyCombination, QObject, Signal
from PySide6.QtGui import QAction, QKeySequence, QShortcut

from utils.settings import get_settings

# Each action can have up to this many key sequences (primary + alternative).
MAX_SEQUENCES_PER_SHORTCUT = 2
SETTINGS_GROUP = 'shortcuts'


@dataclass(frozen=True)
class ShortcutDefinition:
    id: str
    label: str
    category: str
    # Key sequences in `QKeySequence.PortableText` format.
    defaults: tuple[str, ...]


SHORTCUT_DEFINITIONS = (
    # File
    ShortcutDefinition('load_directory', 'Load Directory...', 'File',
                       ('Ctrl+L',)),
    ShortcutDefinition('reload_directory', 'Reload Directory', 'File',
                       ('Ctrl+Shift+L', 'F5')),
    ShortcutDefinition('settings', 'Settings...', 'File', ('Ctrl+Alt+S',)),
    ShortcutDefinition('exit', 'Exit', 'File', ('Ctrl+W',)),
    # Edit
    ShortcutDefinition('undo', 'Undo', 'Edit', ('Ctrl+Z',)),
    ShortcutDefinition('redo', 'Redo', 'Edit', ('Ctrl+Y',)),
    ShortcutDefinition('find_and_replace', 'Find and Replace...', 'Edit',
                       ('Ctrl+R',)),
    ShortcutDefinition('batch_reorder_tags', 'Batch Reorder Tags...', 'Edit',
                       ('Ctrl+B',)),
    ShortcutDefinition('remove_duplicate_tags', 'Remove Duplicate Tags',
                       'Edit', ('Ctrl+D',)),
    ShortcutDefinition('remove_empty_tags', 'Remove Empty Tags', 'Edit',
                       ('Ctrl+E',)),
    # Navigation
    ShortcutDefinition('previous_image', 'Previous image', 'Navigation',
                       ('Ctrl+Up',)),
    ShortcutDefinition('next_image', 'Next image', 'Navigation',
                       ('Ctrl+Down',)),
    ShortcutDefinition('jump_to_first_untagged_image',
                       'Jump to the first untagged image', 'Navigation',
                       ('Ctrl+J',)),
    ShortcutDefinition('focus_filter_images_box',
                       'Focus the Filter Images box', 'Navigation',
                       ('Alt+F',)),
    ShortcutDefinition('focus_add_tag_box', 'Focus the Add Tag box',
                       'Navigation', ('Alt+A',)),
    ShortcutDefinition('focus_image_tags_list', 'Focus the Image Tags list',
                       'Navigation', ('Alt+I',)),
    ShortcutDefinition('focus_search_tags_box', 'Focus the Search Tags box',
                       'Navigation', ('Alt+S',)),
    ShortcutDefinition('focus_auto_captioning_button',
                       'Focus the Start Auto-Captioning button', 'Navigation',
                       ('Alt+C',)),
    # Images pane
    ShortcutDefinition('select_all_images', 'Select All Images', 'Images',
                       ('Ctrl+A',)),
    ShortcutDefinition('invert_selection', 'Invert Selection', 'Images',
                       ('Ctrl+I',)),
    ShortcutDefinition('copy_tags', 'Copy Tags', 'Images', ('Ctrl+C',)),
    ShortcutDefinition('paste_tags', 'Paste Tags', 'Images', ('Ctrl+V',)),
    ShortcutDefinition('copy_file_names', 'Copy File Name', 'Images',
                       ('Ctrl+Alt+C',)),
    ShortcutDefinition('copy_paths', 'Copy Path', 'Images',
                       ('Ctrl+Shift+C',)),
    ShortcutDefinition('move_images', 'Move Images to...', 'Images',
                       ('Ctrl+M',)),
    ShortcutDefinition('copy_images', 'Copy Images to...', 'Images',
                       ('Ctrl+Shift+M',)),
    # `Del` alone would conflict with tag deletion.
    ShortcutDefinition('delete_images', 'Delete Images', 'Images',
                       ('Ctrl+Del',)),
    ShortcutDefinition('open_image', 'Open Image in Default App', 'Images',
                       ('Ctrl+O',)),
)

SHORTCUT_DEFINITIONS_BY_ID = {definition.id: definition
                              for definition in SHORTCUT_DEFINITIONS}


def normalize_sequence(sequence: str) -> str:
    """Return the canonical portable text of a key sequence ('' if empty)."""
    return QKeySequence(
        sequence, QKeySequence.SequenceFormat.PortableText).toString(
        QKeySequence.SequenceFormat.PortableText)


def parse_stored_sequences(value) -> list[str] | None:
    """
    Parse the value saved in the settings. Return `None` if it is missing or
    invalid, so that the default sequences are used.
    """
    if value is None or value == '':
        return None
    try:
        sequences = json.loads(value) if isinstance(value, str) else value
    except json.JSONDecodeError:
        return None
    if not isinstance(sequences, list):
        return None
    return [str(sequence) for sequence in sequences
            if isinstance(sequence, str) and sequence]


def get_sequences(shortcut_id: str) -> list[str]:
    """The key sequences currently assigned to a shortcut."""
    definition = SHORTCUT_DEFINITIONS_BY_ID[shortcut_id]
    value = get_settings().value(f'{SETTINGS_GROUP}/{shortcut_id}', None)
    sequences = parse_stored_sequences(value)
    if sequences is None:
        return list(definition.defaults)
    return sequences[:MAX_SEQUENCES_PER_SHORTCUT]


def find_conflicts(sequences_by_id: dict[str, list[str]]) -> dict[str, list[str]]:
    """
    Map each key sequence that is assigned to more than one shortcut to the
    IDs of those shortcuts.
    """
    ids_by_sequence: dict[str, list[str]] = {}
    for shortcut_id, sequences in sequences_by_id.items():
        for sequence in set(sequences):
            if sequence:
                ids_by_sequence.setdefault(sequence, []).append(shortcut_id)
    return {sequence: ids for sequence, ids in ids_by_sequence.items()
            if len(ids) > 1}


class ShortcutManager(QObject):
    """Applies the configured key sequences to the registered objects."""
    shortcuts_changed = Signal()

    def __init__(self):
        super().__init__()
        self.targets: dict[str, list[QAction | QShortcut]] = {}

    def register(self, shortcut_id: str, target: QAction | QShortcut):
        if shortcut_id not in SHORTCUT_DEFINITIONS_BY_ID:
            raise KeyError(f'Unknown shortcut ID: {shortcut_id}')
        self.targets.setdefault(shortcut_id, []).append(target)
        self.apply(shortcut_id)

    def apply(self, shortcut_id: str):
        key_sequences = [QKeySequence(sequence,
                                      QKeySequence.SequenceFormat.PortableText)
                         for sequence in get_sequences(shortcut_id)]
        alive_targets = []
        for target in self.targets.get(shortcut_id, []):
            try:
                if isinstance(target, QShortcut):
                    target.setKeys(key_sequences)
                else:
                    target.setShortcuts(key_sequences)
            except RuntimeError:
                # The underlying C++ object was deleted.
                continue
            alive_targets.append(target)
        self.targets[shortcut_id] = alive_targets

    def set_sequences(self, shortcut_id: str, sequences: list[str]):
        definition = SHORTCUT_DEFINITIONS_BY_ID[shortcut_id]
        sequences = [normalize_sequence(sequence) for sequence in sequences]
        sequences = [sequence for sequence in sequences if sequence]
        # Remove duplicates while keeping the order.
        sequences = list(dict.fromkeys(sequences))[:MAX_SEQUENCES_PER_SHORTCUT]
        settings = get_settings()
        key = f'{SETTINGS_GROUP}/{shortcut_id}'
        if sequences == list(definition.defaults):
            settings.remove(key)
        else:
            # Saved as JSON so that an empty list (no shortcut) and a single
            # sequence are stored the same way on every platform.
            settings.setValue(key, json.dumps(sequences))
        self.apply(shortcut_id)
        self.shortcuts_changed.emit()

    def reset_all(self):
        get_settings().remove(SETTINGS_GROUP)
        for shortcut_id in SHORTCUT_DEFINITIONS_BY_ID:
            self.apply(shortcut_id)
        self.shortcuts_changed.emit()

    @staticmethod
    def get_key_combinations(shortcut_ids: tuple[str, ...]
                             ) -> list[QKeyCombination]:
        """The first key combination of every sequence of the shortcuts."""
        combinations = []
        for shortcut_id in shortcut_ids:
            for sequence in get_sequences(shortcut_id):
                key_sequence = QKeySequence(
                    sequence, QKeySequence.SequenceFormat.PortableText)
                if key_sequence.count():
                    combinations.append(key_sequence[0])
        return combinations


_shortcut_manager: ShortcutManager | None = None


def get_shortcut_manager() -> ShortcutManager:
    global _shortcut_manager
    if _shortcut_manager is None:
        _shortcut_manager = ShortcutManager()
    return _shortcut_manager
