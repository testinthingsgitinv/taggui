"""
Export a training dataset: copy the images and write the `.txt` files that
trainers read (AI Toolkit, diffusion-pipe, kohya, ...), built from the tags, the
natural language caption or both.
"""
import shutil
from enum import Enum
from pathlib import Path

from utils.image import Image

TAGS_SUBDIRECTORY_NAME = 'tags'
NL_CAPTION_SUBDIRECTORY_NAME = 'caption'


class ExportFormat(str, Enum):
    TAGS = 'Tags only'
    NL_CAPTION = 'Caption only'
    TAGS_THEN_NL_CAPTION = 'Tags, then caption'
    NL_CAPTION_THEN_TAGS = 'Caption, then tags'
    SEPARATE_DIRECTORIES = 'Tags and caption in separate folders'


class ExportJoiner(str, Enum):
    """How the tags and the caption are joined in the combined formats."""
    NEW_LINE = 'New line'
    COMMA = 'Comma (, )'
    PERIOD = 'Period (. )'


JOINER_STRINGS = {
    ExportJoiner.NEW_LINE: '\n',
    ExportJoiner.COMMA: ', ',
    ExportJoiner.PERIOD: '. ',
}


def join_texts(first: str, second: str, joiner: str) -> str:
    """Join two texts, skipping empty ones and doubled periods."""
    first, second = first.strip(), second.strip()
    if not first or not second:
        return first or second
    if joiner == '. ' and first.endswith('.'):
        return f'{first} {second}'
    return f'{first}{joiner}{second}'


def get_export_texts(image: Image, export_format: ExportFormat | str,
                     tag_separator: str,
                     joiner: ExportJoiner | str = ExportJoiner.NEW_LINE
                     ) -> dict[str, str]:
    """
    The text of each `.txt` file to write for an image, keyed by the
    subdirectory name ('' for the export directory itself).
    """
    tags_text = tag_separator.join(image.tags).strip()
    nl_caption = image.nl_caption.strip()
    joiner_string = JOINER_STRINGS[ExportJoiner(joiner)]
    export_format = ExportFormat(export_format)
    if export_format == ExportFormat.TAGS:
        return {'': tags_text}
    if export_format == ExportFormat.NL_CAPTION:
        return {'': nl_caption}
    if export_format == ExportFormat.TAGS_THEN_NL_CAPTION:
        return {'': join_texts(tags_text, nl_caption, joiner_string)}
    if export_format == ExportFormat.NL_CAPTION_THEN_TAGS:
        return {'': join_texts(nl_caption, tags_text, joiner_string)}
    return {TAGS_SUBDIRECTORY_NAME: tags_text,
            NL_CAPTION_SUBDIRECTORY_NAME: nl_caption}


def get_export_directories(export_directory: Path,
                           export_format: ExportFormat | str) -> list[Path]:
    if ExportFormat(export_format) == ExportFormat.SEPARATE_DIRECTORIES:
        return [export_directory / TAGS_SUBDIRECTORY_NAME,
                export_directory / NL_CAPTION_SUBDIRECTORY_NAME]
    return [export_directory]


def export_image(image: Image, export_directory: Path,
                 export_format: ExportFormat | str, tag_separator: str,
                 joiner: ExportJoiner | str, skip_empty: bool) -> int:
    """
    Copy an image and write its text files. Return the number of copies
    written (0 if the image was skipped because its text is empty).
    """
    written_count = 0
    texts = get_export_texts(image, export_format, tag_separator, joiner)
    for subdirectory_name, text in texts.items():
        if skip_empty and not text:
            continue
        directory = export_directory / subdirectory_name
        directory.mkdir(parents=True, exist_ok=True)
        shutil.copy2(image.path, directory / image.path.name)
        text_path = (directory / image.path.name).with_suffix('.txt')
        text_path.write_text(text, encoding='utf-8', errors='replace')
        written_count += 1
    return written_count


def find_name_conflicts(images: list[Image]) -> list[str]:
    """
    File stems shared by more than one image (e.g., from subdirectories),
    which would overwrite each other in a flat export directory.
    """
    seen_stems: set[str] = set()
    conflicts: list[str] = []
    for image in images:
        stem = image.path.stem.lower()
        if stem in seen_stems and stem not in conflicts:
            conflicts.append(stem)
        seen_stems.add(stem)
    return conflicts
