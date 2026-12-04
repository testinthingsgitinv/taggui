from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtGui import QIcon

# The tags of an image are stored in `<image name>.txt` and its natural language
# caption in `<image name>.caption.txt`, next to the image.
TAGS_FILE_SUFFIX = '.txt'
NL_CAPTION_FILE_SUFFIX = '.caption.txt'


def get_tags_file_path(image_path: Path) -> Path:
    return image_path.with_suffix(TAGS_FILE_SUFFIX)


def get_nl_caption_file_path(image_path: Path) -> Path:
    return image_path.with_suffix(NL_CAPTION_FILE_SUFFIX)


def is_nl_caption_file(path: Path) -> bool:
    return path.name.lower().endswith(NL_CAPTION_FILE_SUFFIX)


def get_file_signature(path: Path) -> tuple[int, int] | None:
    """
    The modification time and size of a file, to detect when it is changed
    outside TagGUI (e.g., cropped in an image editor).
    """
    try:
        stat_result = path.stat()
    except OSError:
        return None
    return stat_result.st_mtime_ns, stat_result.st_size


@dataclass
class Image:
    path: Path
    dimensions: tuple[int, int] | None
    tags: list[str] = field(default_factory=list)
    # Natural language caption, separate from the tags.
    nl_caption: str = ''
    thumbnail: QIcon | None = None
    # The modification time and size of the image file when it was loaded.
    file_signature: tuple[int, int] | None = None

    def get_sidecar_file_paths(self) -> list[Path]:
        """The existing text files that belong to the image."""
        return [path for path in (get_tags_file_path(self.path),
                                  get_nl_caption_file_path(self.path))
                if path.exists()]
