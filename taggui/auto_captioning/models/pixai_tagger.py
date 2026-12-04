"""
PixAI Tagger v1.0 (https://huggingface.co/pixai-labs/pixai-tagger-v1.0).

The model ships its own inference code (`cls_vitdet`), so it is loaded through
the official Transformers pipeline with `trust_remote_code=True`. The pipeline
handles the preprocessing (resize and pad to 1008x1008) and returns the tags
grouped by category, already filtered by the thresholds passed to it.
"""
import re
from datetime import datetime

from PIL import Image as PilImage
from transformers import pipeline

import auto_captioning.captioning_thread as captioning_thread
from auto_captioning.auto_captioning_model import AutoCaptioningModel
from utils.image import Image

# Categories returned by the model, in the order the tags are written to the
# caption. Booru-style training captions usually put the character, the
# source and the artist before the general tags.
CATEGORIES = ('character', 'copyright', 'style', 'general', 'meta', 'rating')

# Recommended per-category thresholds from the model card (the per-category
# macro-F1 thresholds of the full-vocabulary evaluation).
DEFAULT_THRESHOLDS = {
    'general': 0.17,
    'character': 0.27,
    'style': 0.15,
    'copyright': 0.24,
    'meta': 0.17,
    'rating': 0.41,
}

# Categories that are written to the caption by default.
DEFAULT_ENABLED_CATEGORIES = {'character', 'copyright', 'general'}

CATEGORY_LABELS = {
    'character': 'Character',
    'copyright': 'Copyright',
    'style': 'Style (artist)',
    'general': 'General',
    'meta': 'Meta',
    'rating': 'Rating',
}

KAOMOJIS = {'0_0', '(o)_(o)', '+_+', '+_-', '._.', '<o>_<o>', '<|>_<|>', '=_=',
            '>_<', '3_3', '6_9', '>_o', '@_@', '^_^', 'o_o', 'u_u', 'x_x',
            '|_|', '||_||'}


def get_tags_to_exclude(tags_to_exclude_string: str) -> set[str]:
    if not tags_to_exclude_string.strip():
        return set()
    tags = re.split(r'(?<!\\),', tags_to_exclude_string)
    tags = (tag.strip().replace(r'\,', ',') for tag in tags)
    # Match both the underscore and the space versions of each tag.
    return {variant.lower() for tag in tags if tag
            for variant in (tag, tag.replace(' ', '_'), tag.replace('_', ' '))}


def format_tag(tag: str, replace_underscores: bool) -> str:
    if replace_underscores and tag not in KAOMOJIS:
        return tag.replace('_', ' ')
    return tag


def get_category_scores(results: dict, category: str) -> list[tuple[str, float]]:
    """Return the `(tag, score)` pairs of a category, highest score first."""
    scores = results.get(category) or {}
    if isinstance(scores, dict):
        pairs = scores.items()
    else:
        # Be lenient in case the pipeline returns a list of pairs or dicts.
        pairs = [(item['label'], item['score']) if isinstance(item, dict)
                 else tuple(item) for item in scores]
    pairs = [(str(tag), float(score)) for tag, score in pairs]
    pairs.sort(key=lambda pair: pair[1], reverse=True)
    return pairs


def select_tags(results: dict, settings: dict) -> list[tuple[str, float]]:
    """
    Turn the pipeline results into the ordered list of `(tag, score)` pairs to
    write to the caption, applying the category toggles, the thresholds, the
    exclusion list and the maximum number of general tags.
    """
    tags_to_exclude = get_tags_to_exclude(settings['tags_to_exclude'])
    replace_underscores = settings['replace_underscores']
    selected_tags = []
    for category in CATEGORIES:
        category_settings = settings['categories'][category]
        if not category_settings['enabled']:
            continue
        threshold = category_settings['threshold']
        category_tags = []
        for tag, score in get_category_scores(results, category):
            if score < threshold or tag.lower() in tags_to_exclude:
                continue
            category_tags.append((format_tag(tag, replace_underscores),
                                  score))
        if category == 'general':
            category_tags = category_tags[:settings['max_general_tags']]
        selected_tags.extend(category_tags)
    return selected_tags


class PixaiTagger(AutoCaptioningModel):
    image_mode = 'RGBA'
    is_tagger = True

    def __init__(self,
                 captioning_thread_: 'captioning_thread.CaptioningThread',
                 caption_settings: dict):
        super().__init__(captioning_thread_, caption_settings)
        self.tagger_settings = self.caption_settings['pixai_tagger_settings']
        self.show_probabilities = self.tagger_settings['show_probabilities']
        # The tagger is small enough to run unquantized.
        self.load_in_4_bit = False

    def get_error_message(self) -> str | None:
        categories = self.tagger_settings['categories']
        if not any(settings['enabled'] for settings in categories.values()):
            return 'Select at least one tag category to generate.'
        return None

    def get_processor(self):
        return None

    def get_model(self):
        # The model runs in float32: its custom code expects the
        # classification head and the inputs to have the same dtype, and the
        # model is small enough (~2 GB) for this not to matter.
        return pipeline(model=self.model_id, image_processor=self.model_id,
                        trust_remote_code=True, device=self.device)

    def get_captioning_message(self, are_multiple_images_selected: bool,
                               captioning_start_datetime: datetime) -> str:
        if are_multiple_images_selected:
            captioning_start_datetime_string = (
                self.get_captioning_start_datetime_string(
                    captioning_start_datetime))
            return (f'Generating tags... (device: {self.device}, start time: '
                    f'{captioning_start_datetime_string})')
        return f'Generating tags... (device: {self.device})'

    def get_image_prompt(self, image: Image) -> str | None:
        return None

    def get_model_inputs(self, image_prompt: str, image: Image) -> PilImage:
        pil_image = self.load_image(image)
        # Put transparent areas on a white background, as in the model's own
        # preprocessing.
        canvas = PilImage.new('RGBA', pil_image.size, (255, 255, 255, 255))
        canvas.alpha_composite(pil_image)
        return canvas.convert('RGB')

    def generate_caption(self, model_inputs: PilImage,
                         image_prompt: str) -> tuple[str, str]:
        thresholds = {
            category: settings['threshold'] for category, settings
            in self.tagger_settings['categories'].items()
        }
        results = self.model(model_inputs, threshold=thresholds)['results']
        tags_and_scores = select_tags(results, self.tagger_settings)
        tags = [tag for tag, _ in tags_and_scores]
        caption = self.thread.tag_separator.join(tags)
        if self.show_probabilities:
            console_output_caption = self.thread.tag_separator.join(
                f'{tag} ({score:.2f})' for tag, score in tags_and_scores)
        else:
            console_output_caption = caption
        return caption, console_output_caption
