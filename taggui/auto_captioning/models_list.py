from auto_captioning.auto_captioning_model import AutoCaptioningModel
from auto_captioning.models.joycaption import Joycaption
from auto_captioning.models.pixai_tagger import PixaiTagger

MODELS = [
    'pixai-labs/pixai-tagger-v1.0',
    'fancyfeast/llama-joycaption-beta-one-hf-llava',
]


def get_model_class(model_id: str) -> type[AutoCaptioningModel]:
    lowercase_model_id = model_id.lower()
    if 'pixai' in lowercase_model_id and 'tagger' in lowercase_model_id:
        return PixaiTagger
    if 'joycaption' in lowercase_model_id:
        return Joycaption
    return AutoCaptioningModel
