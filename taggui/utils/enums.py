from enum import Enum


# `StrEnum` is a Python 3.11 feature that can be used here.
class AllTagsSortBy(str, Enum):
    FREQUENCY = 'Frequency'
    NAME = 'Name'
    LENGTH = 'Length'


class SortOrder(str, Enum):
    ASCENDING = 'Ascending'
    DESCENDING = 'Descending'


class CaptionPosition(str, Enum):
    BEFORE_FIRST_TAG = 'Insert before first tag'
    AFTER_LAST_TAG = 'Insert after last tag'
    OVERWRITE_FIRST_TAG = 'Overwrite first tag'
    OVERWRITE_ALL_TAGS = 'Overwrite all tags'
    DO_NOT_ADD = 'Do not add to tags'


class CaptionDevice(str, Enum):
    GPU = 'GPU if available'
    CPU = 'CPU'


class CaptionOutputTarget(str, Enum):
    """Where the output of a captioning model (not a tagger) is saved."""
    NL_CAPTION = 'Caption (.caption.txt)'
    TAGS = 'Tags (.txt)'


class NlCaptionMode(str, Enum):
    """What to do with an existing caption when saving to the caption."""
    OVERWRITE = 'Overwrite caption'
    APPEND = 'Append to caption'
    SKIP = 'Skip images that have a caption'
