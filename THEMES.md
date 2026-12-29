# Make a color theme

A theme is a small text file with a name and four colors. It changes the colors in all three skins, and each profile can use a
different one.

## 1. Write the file

Copy this into a text editor, or download [ocean-night.json](themes/ocean-night.json), and save it with a name ending in `.json`:

```json
{
  "name": "Ocean Night",
  "background": "#0B1B2B",
  "accent": "#4FC3F7",
  "text": "#F2FAFF",
  "secondary": "#A9BCCB"
}
```

| Entry | What it colors |
|---|---|
| `name` | The name shown in the settings: 1 to 30 characters, without square brackets, and not one that StreamFlix already uses |
| `background` | The page, the menus, and the fade over the pictures |
| `accent` | What is selected: buttons, menu entries and the frame around a poster |
| `text` | Titles and names |
| `secondary` | Plots, years and other small text |

All five are needed. A color is `#` and six digits: two each for red, green and blue, from `00` to `FF`. Any color picker shows it.

Some colors do not change, so for a theme that is easy to read:

- Use a **dark background**. The sidebar icons and the titles drawn as pictures are always white, and disappear on a light one.
- Use a **bright accent**. The text on a selected button is always black.
- Use a **light `text`**, and a slightly darker `secondary`.

## 2. Install it

1. Copy the file to a USB stick, to the device, or to a network folder that Kodi can open.
2. In StreamFlix open **Settings** > **Color theme** > **Install from a file** and select it.

The theme is used at once in the current profile, and the others find it in the same list. The original file is no longer needed.

To change a theme, edit the file and install it again: one with the same name is replaced. **Remove a theme**, in the same menu,
deletes it, and the profiles that used it go back to the default colors. **Save a backup** includes the installed themes.

## If it is refused

| Message | What to check |
|---|---|
| This is not a theme file | Quotes around every name and color, a comma after each line except the last, and the braces at the start and at the end |
| ... must be a color like #1E88E5 | That entry is missing or is not `#` and six digits. Names such as `red` do not work |
| The name of the theme must have 1 to 30 characters | The name is missing or too long, or has square brackets |
| StreamFlix already has a theme with this name | Choose another name |

Nothing is changed when a file is refused.

## Share it

Send the file to whoever you like. To have it in this repository, add it to the [themes](themes) folder and open a pull request;
`python3 tests/test_themes.py` checks it.
