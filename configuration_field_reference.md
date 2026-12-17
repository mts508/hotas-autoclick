# Configuration Field Reference (`hotas_config.json`)

This document describes every top-level setting, binding field, and step option supported by `hotas_auto_clicker.py`.

## Root Settings

| Key | Type & Default | Purpose |
| :--- | :--- | :--- |
| `debounce_seconds` | `float` (`0.4`) | Minimum seconds between re-triggering the same binding. |
| `failsafe` | `bool` (`true`) | Aborts PyAutoGUI if the mouse cursor is slammed into a screen corner. |
| `bindings` | `list[dict]` *(required)* | List of HOTAS button bindings and their step sequences. |

## Binding Fields

| Key | Type & Default | Purpose |
| :--- | :--- | :--- |
| `name` | `str` | Label printed in console logs when the sequence runs. |
| `device_name_contains` | `str` *(required)* | Case-insensitive substring matched against connected controller names (useful when stick and throttle are separate devices). |
| `button` | `int` *(required)* | Button index reported by `--list-buttons`. |
| `enabled` | `bool` (`true`) | Set to `false` to disable a binding without deleting it. |
| `steps` | `list[dict]` *(required)* | Ordered list of actions executed when the binding triggers. |

## Step Actions

### `click_image`

| Key | Type & Default | Purpose |
| :--- | :--- | :--- |
| `template_path` | `str` *(required)* | Path to the button reference PNG/image. |
| `confidence` | `float` (`0.85`) | `TM_CCOEFF_NORMED` match threshold from `0.0` to `1.0`. |
| `click_all` | `bool` (`false`) | `true` clicks all non-overlapping matches; `false` clicks only the highest-scoring match. |
| `offset` | `[int, int]` (`[0, 0]`) | `[dx, dy]` pixel offset added to the matched template center. |
| `wait_timeout` | `float` (`0.0`) | Seconds to keep polling for the image before giving up (`0.0` checks once). |
| `poll_interval` | `float` (`0.15`) | Seconds between screen captures while waiting (`min 0.05`). |
| `post_delay` | `float` (`0.15`) | Pause after each click. |
| `required` | `bool` (`false`) | If `true` and no match is found, remaining steps in the binding are skipped. |
| `search_region` | `[x, y, w, h]` or `null` | Restricts screen capture to a bounding box; `null` searches the full capture area. |

### `key_press`

| Key | Type & Default | Purpose |
| :--- | :--- | :--- |
| `key` | `str` | Single key name to tap (or hold when `hold_seconds` is greater than `0`). |
| `hold_seconds` | `float` (`0.0`) | Duration in seconds to hold `key` down before releasing. |
| `keys` | `list[str]` | Ordered key list pressed as a shortcut/hotkey combination. |
| `post_delay` | `float` (`0.1`) | Pause after the key tap, hold, or hotkey finishes. |

### `sleep`

| Key | Type & Default | Purpose |
| :--- | :--- | :--- |
| `seconds` | `float` (`0.2`) | Explicit pause between steps. |