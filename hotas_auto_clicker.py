import argparse
import json
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np
import pyautogui
import pygame


DEFAULT_CONFIG_PATH = "hotas_config.json"


def load_config(config_path: Path) -> Dict[str, Any]:
    """Load and validate JSON configuration from disk."""
    if not config_path.exists():
        raise FileNotFoundError(f"Config JSON not found: {config_path.resolve()}")
    with config_path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict) or "bindings" not in data:
        raise ValueError("Config JSON must be an object containing a 'bindings' list.")
    return data


def init_all_joysticks() -> Dict[int, Tuple[str, pygame.joystick.Joystick]]:
    """Initialize pygame and all connected joysticks, keyed by pygame device_index."""
    pygame.init()
    pygame.joystick.init()

    count = pygame.joystick.get_count()
    if count == 0:
        raise RuntimeError("No joystick/HOTAS devices detected.")

    devices: Dict[int, Tuple[str, pygame.joystick.Joystick]] = {}
    for idx in range(count):
        joy = pygame.joystick.Joystick(idx)
        joy.init()
        name = joy.get_name()
        devices[idx] = (name, joy)
        print(f"[{idx}] Connected: '{name}' (Buttons: {joy.get_numbuttons()})")
    return devices


def list_devices_and_buttons(devices: Dict[int, Tuple[str, pygame.joystick.Joystick]]) -> None:
    """Print connected devices and stream button presses with device name & index."""
    print("\nPress any button on your stick or throttle to inspect its device name and button ID.")
    print("Press Ctrl+C to exit.\n")
    try:
        while True:
            for event in pygame.event.get():
                if event.type == pygame.JOYBUTTONDOWN:
                    dev_name, _ = devices.get(event.instance_id, ("Unknown", None))
                    matched_name = getattr(event, "device_name", None) or dev_name
                    for idx, (name, joy) in devices.items():
                        if joy.get_instance_id() == event.instance_id or idx == getattr(event, "device_index", -1):
                            matched_name = name
                            break
                    print(f"Device: '{matched_name}' | Button: {event.button}")
            time.sleep(0.015)
    except KeyboardInterrupt:
        print("\nStopped button listener.")


def resolve_binding_devices(
    bindings: List[Dict[str, Any]],
    devices: Dict[int, Tuple[str, pygame.joystick.Joystick]],
) -> Dict[Tuple[int, int], List[Dict[str, Any]]]:
    """
    Map (instance_id, button) -> list of active bindings matching device_name_contains.
    Matching is case-insensitive substring matching so minor firmware/driver naming quirks work cleanly.
    """
    route_map: Dict[Tuple[int, int], List[Dict[str, Any]]] = {}

    for binding in bindings:
        if not binding.get("enabled", True):
            continue

        target_substr = str(binding.get("device_name_contains", "")).strip().lower()
        button = int(binding["button"])
        if not target_substr:
            raise ValueError(f"Binding '{binding.get('name', 'unnamed')}' is missing 'device_name_contains'.")

        matched_joysticks = [
            (name, joy)
            for _, (name, joy) in devices.items()
            if target_substr in name.lower()
        ]

        if not matched_joysticks:
            available = [name for name, _ in devices.values()]
            print(
                f"WARNING: Binding '{binding.get('name', 'unnamed')}' could not match "
                f"'{binding.get('device_name_contains')}'. Available devices: {available}"
            )
            continue

        for name, joy in matched_joysticks:
            key = (joy.get_instance_id(), button)
            route_map.setdefault(key, []).append(binding)
            print(f"Bound '{binding.get('name', 'unnamed')}' -> '{name}' (instance={joy.get_instance_id()}), button {button}")

    return route_map


def load_template(path_str: str, cache: Dict[str, np.ndarray]) -> np.ndarray:
    """Load and cache a BGR template image from disk."""
    if path_str in cache:
        return cache[path_str]

    path = Path(path_str)
    if not path.exists():
        raise FileNotFoundError(f"Template image not found: {path.resolve()}")
    template = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if template is None:
        raise ValueError(f"Failed to read image file: {path.resolve()}")

    cache[path_str] = template
    return template


def capture_screen_bgr(
    region: Optional[Tuple[int, int, int, int]] = None,
) -> Tuple[np.ndarray, int, int]:
    """Capture screen (or sub-region) and return (bgr_image, origin_x, origin_y)."""
    screenshot = pyautogui.screenshot(region=region)
    rgb = np.array(screenshot)
    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    origin_x = int(region[0]) if region else 0
    origin_y = int(region[1]) if region else 0
    return bgr, origin_x, origin_y


def find_matches(
    screen_bgr: np.ndarray,
    template_bgr: np.ndarray,
    confidence: float,
    click_all: bool,
) -> List[Tuple[int, int, float]]:
    """Find matching center coordinates (x, y, score) relative to screen_bgr."""
    t_h, t_w = template_bgr.shape[:2]
    s_h, s_w = screen_bgr.shape[:2]
    if t_h > s_h or t_w > s_w:
        return []

    result = cv2.matchTemplate(screen_bgr, template_bgr, cv2.TM_CCOEFF_NORMED)

    if not click_all:
        _, max_val, _, max_loc = cv2.minMaxLoc(result)
        if max_val >= confidence:
            return [(max_loc[0] + t_w // 2, max_loc[1] + t_h // 2, float(max_val))]
        return []

    ys, xs = np.where(result >= confidence)
    candidates: List[Tuple[int, int, int, int, float]] = [
        (int(x), int(y), int(x + t_w), int(y + t_h), float(result[y, x]))
        for y, x in zip(ys, xs)
    ]
    candidates.sort(key=lambda box: box[4], reverse=True)

    selected: List[Tuple[int, int, int, int, float]] = []
    for box in candidates:
        x1, y1, x2, y2, _ = box
        overlaps = False
        for sx1, sy1, sx2, sy2, _ in selected:
            ix1, iy1 = max(x1, sx1), max(y1, sy1)
            ix2, iy2 = min(x2, sx2), min(y2, sy2)
            if ix2 > ix1 and iy2 > iy1:
                inter_area = (ix2 - ix1) * (iy2 - iy1)
                box_area = (x2 - x1) * (y2 - y1)
                if box_area > 0 and (inter_area / box_area) > 0.4:
                    overlaps = True
                    break
        if not overlaps:
            selected.append(box)

    return [((x1 + x2) // 2, (y1 + y2) // 2, score) for x1, y1, x2, y2, score in selected]


def run_click_image_step(step: Dict[str, Any], template_cache: Dict[str, np.ndarray]) -> bool:
    """
    Execute a 'click_image' step, optionally polling up to 'wait_timeout' seconds.
    Returns True if at least one match was found and clicked, False otherwise.
    """
    template = load_template(step["template_path"], template_cache)
    confidence = float(step.get("confidence", 0.85))
    click_all = bool(step.get("click_all", False))
    offset = step.get("offset", [0, 0])
    dx, dy = int(offset[0]), int(offset[1])
    wait_timeout = float(step.get("wait_timeout", 0.0))
    poll_interval = max(0.05, float(step.get("poll_interval", 0.15)))
    post_delay = float(step.get("post_delay", 0.15))
    required = bool(step.get("required", False))

    raw_region = step.get("search_region")
    region: Optional[Tuple[int, int, int, int]] = (
        tuple(int(v) for v in raw_region) if raw_region is not None else None  # type: ignore[arg-type]
    )

    deadline = time.monotonic() + max(0.0, wait_timeout)
    matches: List[Tuple[int, int, float]] = []
    origin_x = 0
    origin_y = 0

    while True:
        screen_bgr, origin_x, origin_y = capture_screen_bgr(region=region)
        matches = find_matches(
            screen_bgr=screen_bgr,
            template_bgr=template,
            confidence=confidence,
            click_all=click_all,
        )
        if matches or time.monotonic() >= deadline:
            break
        time.sleep(poll_interval)

    if not matches:
        msg = f"    [click_image] No match for '{step['template_path']}' (conf >= {confidence:.2f})"
        if required:
            print(f"{msg} -> REQUIRED step failed; aborting remaining steps in binding.")
        else:
            print(f"{msg} -> skipped.")
        return False

    for cx, cy, score in matches:
        click_x = origin_x + cx + dx
        click_y = origin_y + cy + dy
        print(f"    [click_image] '{step['template_path']}' ({score:.2f}) -> click ({click_x}, {click_y})")
        pyautogui.click(click_x, click_y)
        if post_delay > 0:
            time.sleep(post_delay)

    return True


def run_key_press_step(step: Dict[str, Any]) -> None:
    """
    Execute a 'key_press' step using PyAutoGUI.
    Supports:
      - "keys": ["ctrl", "c"] -> hotkey combination
      - "key": "space" with optional "hold_seconds": 0.25 -> press/hold/release (or tap)
    """
    post_delay = float(step.get("post_delay", 0.1))
    raw_keys = step.get("keys")

    if raw_keys is not None:
        if not isinstance(raw_keys, list) or not raw_keys:
            raise ValueError("'keys' in a 'key_press' step must be a non-empty list of key names.")
        key_list = [str(k) for k in raw_keys]
        print(f"    [key_press] hotkey {key_list}")
        pyautogui.hotkey(*key_list)
    else:
        key = step.get("key")
        if not key or not isinstance(key, str):
            raise ValueError("'key_press' step requires a non-empty 'key' string or 'keys' list.")
        hold_seconds = float(step.get("hold_seconds", 0.0))
        if hold_seconds > 0:
            print(f"    [key_press] hold '{key}' for {hold_seconds:.2f}s")
            pyautogui.keyDown(key)
            try:
                time.sleep(hold_seconds)
            finally:
                pyautogui.keyUp(key)
        else:
            print(f"    [key_press] press '{key}'")
            pyautogui.press(key)

    if post_delay > 0:
        time.sleep(post_delay)


def execute_binding(binding: Dict[str, Any], template_cache: Dict[str, np.ndarray]) -> None:
    """Run all sequential steps inside a matched button binding."""
    b_name = binding.get("name", "Unnamed Binding")
    steps = binding.get("steps", [])
    print(f"\nExecuting binding '{b_name}' ({len(steps)} step(s))...")

    for idx, step in enumerate(steps, start=1):
        action = step.get("action")
        print(f"  Step {idx}/{len(steps)}: action='{action}'")

        if action == "click_image":
            matched = run_click_image_step(step, template_cache)
            if not matched and bool(step.get("required", False)):
                break
        elif action == "key_press":
            run_key_press_step(step)
        elif action == "sleep":
            duration = float(step.get("seconds", 0.2))
            print(f"    [sleep] Waiting {duration:.2f}s")
            time.sleep(max(0.0, duration))
        else:
            raise ValueError(f"Unsupported step action '{action}' in binding '{b_name}'.")


def preload_templates(bindings: List[Dict[str, Any]], template_cache: Dict[str, np.ndarray]) -> None:
    """Validate all referenced template images at startup."""
    for binding in bindings:
        if not binding.get("enabled", True):
            continue
        for step in binding.get("steps", []):
            if step.get("action") == "click_image":
                load_template(step["template_path"], template_cache)


def main() -> None:
    parser = argparse.ArgumentParser(description="JSON-configured HOTAS image auto-clicker.")
    parser.add_argument(
        "--config",
        default=DEFAULT_CONFIG_PATH,
        help=f"Path to JSON configuration file (default: {DEFAULT_CONFIG_PATH})",
    )
    parser.add_argument(
        "--list-buttons",
        action="store_true",
        help="Print detected device names and button indices on press, then exit on Ctrl+C.",
    )
    args = parser.parse_args()

    devices = init_all_joysticks()
    try:
        if args.list_buttons:
            list_devices_and_buttons(devices)
            return

        config = load_config(Path(args.config))
        pyautogui.FAILSAFE = bool(config.get("failsafe", True))
        pyautogui.PAUSE = 0.05

        template_cache: Dict[str, np.ndarray] = {}
        bindings = config.get("bindings", [])
        preload_templates(bindings, template_cache)
        route_map = resolve_binding_devices(bindings, devices)

        debounce = float(config.get("debounce_seconds", 0.4))
        last_fired: Dict[Tuple[int, int, int], float] = {}

        print("\nReady. Listening for configured HOTAS button presses. Press Ctrl+C to quit.")
        while True:
            for event in pygame.event.get():
                if event.type == pygame.JOYBUTTONDOWN:
                    key = (event.instance_id, event.button)
                    matched_bindings = route_map.get(key)
                    if not matched_bindings:
                        continue

                    for b_idx, binding in enumerate(matched_bindings):
                        debounce_key = (event.instance_id, event.button, b_idx)
                        now = time.monotonic()
                        if now - last_fired.get(debounce_key, -999.0) >= debounce:
                            last_fired[debounce_key] = now
                            execute_binding(binding, template_cache)
            time.sleep(0.015)
    except KeyboardInterrupt:
        print("\nExiting auto-clicker.")
    finally:
        pygame.quit()


if __name__ == "__main__":
    main()
