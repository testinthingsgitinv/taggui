# TagGUI

<img src='images/icon.png' alt='TagGUI icon' width='128'>

Cross-platform desktop application for quickly adding and editing image tags
and captions, aimed towards creators of image datasets for generative AI
models.

<img src='images/screenshot-v1.25.0.png' alt='TagGUI screenshot' width='100%'>

## Features

- Keyboard-friendly interface for fast tagging
- Tag autocomplete based on your own most-used tags
- Integrated token counter (for Stable Diffusion)
- Automatic caption and tag generation
- Batch tag operations for renaming, deleting, and sorting tags
- Advanced image list filtering

## Installation

The easiest way to use the application is to download the latest release from
the [releases page](https://www.github.com/jhc13/taggui/releases).
Choose the appropriate file for your operating system, extract it wherever you
want, and run the executable file inside.
You may have to install [7-Zip](https://www.7-zip.org/download.html) to
extract the files if you don't have it on your system.

- macOS users: There is no macOS release because it requires a device running
  the OS, and I do not have one. You can still install and run the program
  manually (see below).
- Linux users: You may need to install `libxcb-cursor0`.
  (See [this Stack Overflow answer](https://stackoverflow.com/a/75941575).)

Alternatively, you can install manually by cloning this repository and
installing the dependencies in `requirements.txt`.
Run `taggui/run_gui.py` to start the program.
Python 3.12 is recommended, but Python 3.11 should also work.

## Usage

Load the directory containing your images by clicking the `Load Directory`
button in the center of the window (or `File` -> `Load Directory`).
Tags are loaded from `.txt` files in the directory with the same names as the
images.
Any changes you make to the tags are also automatically saved to these `.txt`
files.

## Tags and Captions

Each image can have tags and a natural language caption, kept in separate
files next to the image:

- `image.txt`: the tags, separated by the tag separator (`, ` by default).
  They are edited in the `Image Tags` and `All Tags` panes.
- `image.caption.txt`: the natural language caption, edited as free text in
  the `Image Caption` pane (`View` -> `Image Caption`, focus with `Alt+D`).
  It is saved automatically shortly after you stop typing, and each editing
  session can be undone with `Edit` -> `Undo`.

Moving, copying and deleting images also moves, copies and deletes both files.

The image list follows the loaded directory and its subdirectories: images
added or deleted outside TagGUI (e.g., in the file explorer) appear in or
disappear from the list automatically, without reloading the directory, so the
selection, the filter and the undo history are kept. Images changed outside
TagGUI (e.g., cropped and saved in an image editor) get a new thumbnail, and
the image viewer shows the new version; their tags and captions are not
changed. The list is also checked when the TagGUI window becomes active again.
While auto-captioning is running, the update waits until it finishes.

To convert captions that were previously generated into the tags, select the
images and use `Edit` -> `Move Tags of Selected Images to Caption`.

### Export Dataset

Trainers such as AI Toolkit, diffusion-pipe and kohya read a single `.txt` file
per image. `File` -> `Export Dataset...` copies the images to another folder
with `.txt` files made from:

- the tags only, or the caption only;
- the tags and then the caption, or the caption and then the tags, joined with
  a new line, a comma or a period (turn off tag shuffling in the trainer for
  these formats);
- the tags and the caption in separate `tags` and `caption` subfolders, each
  with a copy of the images, to add both as datasets and train on both
  versions of every image.

The source files are never changed, and the export folder cannot be a folder
that contains the source images.

## Automatic Captioning

<img src='images/auto-captioner-v1.18.0.png' alt='Auto-captioner screenshot' width='100%'>

In addition to manual tagging, you can automatically generate captions or tags
for your images inside TagGUI.

This fork ships two models:

- [PixAI Tagger v1.0](https://huggingface.co/pixai-labs/pixai-tagger-v1.0)
  (`pixai-labs/pixai-tagger-v1.0`): Danbooru-style tags in six categories
  (character, copyright, style/artist, general, meta and rating). The model
  code is loaded from its Hugging Face repository (`trust_remote_code`).
- [JoyCaption Beta One](https://huggingface.co/fancyfeast/llama-joycaption-beta-one-hf-llava)
  (`fancyfeast/llama-joycaption-beta-one-hf-llava`): natural language
  captions.

Support for the older models of upstream TagGUI (WD Tagger, Florence-2, LLaVA,
Moondream, Phi-3-Vision, Kosmos-2, BLIP-2, ...) was removed.
GPU generation requires a compatible NVIDIA GPU, and CPU generation is also
supported.

To use the feature, select the images you want to caption in the image list,
then select the captioning model you want to use in the Auto-Captioner pane.
If you have a local directory containing previously downloaded models, you can
set it in `File` -> `Settings` to include the models in the model list.
Click the `Start Auto-Captioning` button to start captioning.
You can select multiple images to batch generate captions for all of them.
It can take up to several minutes to download and load a model when you first
use it, but subsequent generations will be much faster.

### Captioning parameters

`Prompt`: Instructions given to the captioning model.
Prompt formats are handled automatically based on the selected model.
You can use the following template variables to dynamically insert information
about each image into the prompt:

- `{tags}`: The tags of the image, separated by commas.
- `{name}`: The file name of the image without the extension.
- `{directory}` or `{folder}`: The name of the directory containing the image.
- `{caption}`: The natural language caption of the image.

An example prompt using a template variable could be
`Describe the image using the following tags as context: {tags}`.
With this prompt, `{tags}` would be replaced with the existing tags of each
image before the prompt is sent to the model.

`Start caption with`: Generated captions will start with this text.

`Save output to` (captioning models): `Caption (.caption.txt)` saves the
generated text as the natural language caption of the image, and
`Tags (.txt)` adds it to the tags, as in the original TagGUI. The PixAI Tagger
always saves to the tags.

`Existing caption` (when saving to the caption): overwrite the existing
caption, append to it, or skip images that already have a caption (useful to
resume a batch).

A useful combination is to tag the images with the PixAI Tagger first and then
caption them with JoyCaption using a prompt with `{tags}`, so that the caption
uses the tags as context.

`Remove tag separators in caption` (when saving to the tags): If checked, tag
separators (commas by default) will be removed from the generated captions.

`Discourage from caption`: Words or phrases that should not be present in the
generated captions.
You can separate multiple words or phrases with commas (`,`).
For example, you can put `appears,seems,possibly` to prevent the model from
using an uncertain tone in the captions.
The words may still be generated due to limitations related to tokenization.

### PixAI Tagger parameters

`Categories`: Which tag categories are written to the caption, and the minimum
probability of each one.
The defaults are the thresholds recommended by the model card (general 0.17,
character 0.27, style 0.15, copyright 0.24, meta 0.17, rating 0.41).
By default, the character, copyright and general tags are included.
The tags are written in the order character, copyright, style, general, meta,
rating.

`Maximum general tags`: The maximum number of general tags per image, keeping
the most probable ones.

`Replace underscores with spaces`: Writes `long hair` instead of `long_hair`.
Kaomoji tags such as `^_^` are left unchanged.

`Tags to exclude`: Tags that should not be generated, separated by commas.

Many of the other generation parameters are described in the
[Hugging Face documentation](https://huggingface.co/docs/transformers/main/en/main_classes/text_generation#transformers.GenerationConfig).

## Advanced Image List Filtering

The basic functionality of filtering for images that contain a certain tag is
available by clicking on the tag in the `All Tags` pane.
In addition to this, you can construct more complex filters in
the `Filter Images` box at the top of the `Images` pane.

<details>
<summary>
Click here to see the full documentation for the filter syntax.
</summary>

### Filter criteria

These are the prefixes you can use to specify the filter criteria you want to
apply:

- `tag:`: Images that have the filter term as a tag
    - `tag:cat` will match images with the tag `cat`.
- `caption`: Images that contain the filter term in the caption
    - The caption is the list of tags as a single string, as it appears in the
      `.txt` file.
    - `caption:cat` will match images that have `cat` anywhere in the
      caption. For example, images with the tag `orange cat` or the
      tag `catastrophe`.
- `nl`: Images that contain the filter term in the natural language caption,
  ignoring case
    - `nl:"yellow dress"` will match images whose caption mentions a yellow
      dress.
- `name`: Images that contain the filter term in the file name
    - `name:cat` will match images such as `cat-1.jpg` or `large_cat.png`.
- `path`: Images that contain the filter term in the full file path
    - `path:cat` will match images such as `C:\Users\cats\dog.jpg` or
      `/home/dogs/cat.jpg`.
- You can also use a filter term with no prefix to filter for images that
  contain the term in either the caption or the file path.
    - `cat` will match images containing `cat` in the caption or file path.

The following are prefixes for numeric filters. The operators `=` (`==` also
works), `!=`, `<`, `>`, `<=`, and `>=` are used to specify the type of
comparison.

- `tags`: Images that have the specified number of tags
    - `tags:=13` will match images that have exactly 13 tags.
    - `tags:!=7` will match images that do not have exactly 7 tags (images with
      less than 7 tags or more than 7 tags).
- `chars`: Images that have the specified number of characters in the caption
    - `chars:<100` will match images that have less than 100 characters in the
      caption.
    - `chars:>=30` will match images that have 30 or more characters in the
      caption.
- `tokens`: Images that have the specified number of tokens in the caption
    - `tokens:>75` will match images that have more than 75 tokens in the
      caption.
    - `tokens:<=50` will match images that have 50 or fewer tokens in the
      caption.

### Spaces and quotes

If the filter term contains spaces, you must enclose it in quotes (either
single or double quotes).
For example, to find images with the tag `orange cat`, you must
use `tag:"orange cat"` or `tag:'orange cat'`.
If you have both spaces and quotes in the filter term, you can escape the
quotes with backslashes.
For example, you can use `tag:"orange \"cat\""` for the tag `orange "cat"`.
An alternative is to use different types of quotes for the outer and inner
quotes, like so: `tag:'orange "cat"'`.

### Wildcards

You can use the `*` character as a wildcard to match any number of any
characters, and the `?` character to match any single character.
For example, `tag:*cat` will match images with tags like `orange cat`,
`large cat`, and `cat`.

### Combining filters

Logical operators can be used to combine multiple filters:

- `NOT`: Images that do not match the filter
    - `NOT tag:cat` will match images that do not have the tag `cat`.
- `AND`: Images that match both filters before and after the operator
    - `tag:cat AND tag:orange` will match images that have both the tag `cat`
      and the tag `orange`.
- `OR`: Images that match either filter before or after the operator
    - `tag:cat OR tag:dog` will match images that have either the tag `cat` or
      the tag `dog`, or both.

The lowercase versions of these operators will also work: `not`, `and`,
and `or`.

The operator precedence is `NOT` > `AND` > `OR`, so by default, `NOT` will be
evaluated first, then `AND`, then `OR`.
You can use parentheses to change this order.
For example, in `tag:cat AND (tag:orange OR tag:white)`, the `OR` will be
evaluated first, matching images that have the tag `cat` and either the
tag `orange` or the tag `white`.
You can nest parentheses and operators to create arbitrarily complex filters.
</details>

## Controls

The shortcuts below are the defaults. All the menu, navigation and image list
shortcuts can be changed in `File` -> `Settings...` -> `Shortcuts`, where each
action can have a main and an alternative key combination. Changes apply
immediately, shortcuts used by more than one action are highlighted, and
`Reset All to Defaults` restores the original keys.

- Minimize a pane: the `_` button in its title bar, next to the close button.
  A minimized pane keeps only its title bar, and the same button (now a
  square) restores it. Minimized panes stay minimized after restarting TagGUI.
  Panes can be dragged by their title bar to another side of the window, but
  they cannot float as separate windows. `View` -> `Reset Layout` restores
  every pane and the default arrangement.
- Open the image in the default app: middle click (scroll wheel) on the image
  viewer or on an image in the `Images` pane. The mouse button can be changed
  in the `Mouse` section of the `Shortcuts` tab.

- ⭐ Previous / next image: `Ctrl`+`Up` / `Down` (just `Up` / `Down` also works
  in some cases)
- Jump to the first untagged image: `Ctrl`+`J`
- Focus the `Filter Images` box: `Alt`+`F`
- Focus the `Add Tag` box: `Alt`+`A`
- Focus the `Image Tags` list: `Alt`+`I`
- Focus the `Search Tags` box: `Alt`+`S`
- Focus the `Start Auto-Captioning` button: `Alt`+`C`

### Images pane

- First / last image: `Home` / `End`
- Select multiple images: Hold `Ctrl` or `Shift` and click the images
- Select all images: `Ctrl`+`A`
- Invert selection: `Ctrl`+`I`
- Right-clicking on an image will bring up the context menu, which includes
  actions such as copying and pasting tags and moving or copying selected
  images to another directory.

### Image Tags pane

- Add a tag: Type the tag into the `Add Tag` box and press `Enter`
- ⭐ Add the first tag suggested by autocomplete: `Ctrl`+`Enter`
- Add a tag to multiple images: Select the images in the image list add
  the tag
- Delete a tag: Select the tag and press `Delete`
- Rename a tag: Double-click the tag, or select the tag and press `F2`
- Reorder tags: Drag and drop the tags
- Select multiple tags: Hold `Ctrl` or `Shift` and click the tags

### All Tags pane

- Show all images containing a tag: Select the tag (When `Tag click action` is
  set to `Filter images for tag`)
- Add a tag to selected images: Click the tag (When `Tag click action` is set
  to `Add tag to selected images`)
- Delete all instances of a tag: Select the tag and press `Delete`
- Rename all instances of a tag: Double-click the tag, or select the tag and
  press `F2`

The `Edit` menu contains additional features for batch tag operations, such as
`Find and Replace` (`Ctrl`+`R`) and `Batch Reorder Tags` (`Ctrl`+`B`).
