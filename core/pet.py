"""Pet: the animated Turnip Head that lives on your taskbar."""
import ctypes
from ctypes import wintypes
import math
import os
import queue
import random
import time
import tkinter as tk

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps, ImageSequence, ImageTk

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS_DIR = os.path.join(ROOT_DIR, "assets")
GIF_PATHS = {
    "idle": os.path.join(ASSETS_DIR, "animations", "turnip_idle.gif"),
    "listening": os.path.join(ASSETS_DIR, "animations", "turnip_listen.gif"),
    "thinking": os.path.join(ASSETS_DIR, "animations", "turnip_think.gif"),
    "speaking": os.path.join(ASSETS_DIR, "animations", "turnip_speak.gif"),
    "falling": os.path.join(ASSETS_DIR, "animations", "turnip_fall.gif"),
    "poof": os.path.join(ASSETS_DIR, "expressions", "turnip_poof.png"),
    "yay": os.path.join(ASSETS_DIR, "expressions", "turnip_yay.png"),
    "mouth_open": os.path.join(ASSETS_DIR, "mouths", "turnip_mouth_open.png"),
    "mouth_o": os.path.join(ASSETS_DIR, "mouths", "turnip_mouth_o.png"),
}

SPRITE_HEIGHT = 110  # Make Turnip Head bigger or smaller here
CLEAR = "#000001"  # This exact colour is shown as see-through
MIN_GAP_PIXELS = 30  # Smaller pale spots (eyes, teeth) are left alone


def read_gif(path):
  """Returns [(frame, delay_ms), ...] for one GIF, or [] if it is missing."""
  if not os.path.exists(path):
    return []
  with Image.open(path) as gif:
    return [
        (frame.convert("RGB"), max(frame.info.get("duration", 80), 30))
        for frame in ImageSequence.Iterator(gif)
    ]


def character_box(frame):
  """Finds the area that differs from the background, ignoring faint shadows."""
  background = Image.new("RGB", frame.size, frame.getpixel((0, 0)))
  difference = ImageChops.difference(frame, background).convert("L")
  return difference.point(lambda p: 255 if p > 30 else 0).getbbox()


def shared_crop(animations):
  """One crop for every GIF, so he stays the same size in every mood."""
  boxes = [
      box
      for frames in animations.values()
      for frame, _ in frames
      if (box := character_box(frame))
  ]
  left, top, right, bottom = zip(*boxes)
  return min(left), min(top), max(right), max(bottom)


def spread(reached, allowed):
  """Grows the reached area sideways through every unbroken run of allowed pixels."""
  # A blocked first column stops a run from wrapping onto the next row
  padded = np.pad(allowed, ((0, 0), (1, 0)))
  runs = np.cumsum(~padded.ravel()).reshape(padded.shape)[:, 1:]
  hit = np.zeros(padded.size + 1, dtype=bool)
  hit[runs[reached]] = True
  return allowed & hit[runs]


def flood(seed, allowed):
  """Everything in `allowed` that is connected to `seed`."""
  reached = seed & allowed
  while True:
    grown = spread(reached, allowed)
    grown = spread(grown.T, allowed.T).T
    if grown.sum() == reached.sum():
      return grown
    reached = grown


def remove_background(frame):
  """Clears the backdrop, keeping his white face and gloves solid."""
  pixels = np.asarray(frame, dtype=np.int16)
  difference = np.abs(pixels - pixels[0, 0]).sum(axis=2)

  # 1. Background connected to the edge of the picture
  like_backdrop = np.pad(difference <= 32, 1, constant_values=True)
  edge = np.zeros_like(like_backdrop)
  edge[0, :] = edge[-1, :] = edge[:, 0] = edge[:, -1] = True
  outside = flood(edge, like_backdrop)[1:-1, 1:-1]

  # 2. Gaps enclosed by his arms: large patches that match the backdrop closely
  remaining = (difference <= 10) & ~outside
  while remaining.any():
    seed = np.zeros_like(remaining)
    seed.flat[remaining.argmax()] = True
    patch = flood(seed, remaining)
    remaining &= ~patch
    if patch.sum() >= MIN_GAP_PIXELS:
      outside |= flood(patch, (difference <= 32))

  alpha = Image.fromarray(np.where(outside, 0, 255).astype(np.uint8))
  image = frame.convert("RGBA")
  image.putalpha(alpha.filter(ImageFilter.MinFilter(3)))  # Trims the pale outline
  return image


class TurnipPet:

  def __init__(self, on_dismiss=None):
    self.on_dismiss = on_dismiss
    self.root = tk.Tk()
    self.root.overrideredirect(True)
    self.root.attributes("-topmost", True)
    self.root.attributes("-transparentcolor", CLEAR)
    self.root.config(bg=CLEAR)
    self._load_animations()
    self.screen_w = self.root.winfo_screenwidth()
    self.floor_y = self._taskbar_floor_y()

    # Movement state
    self.x = float(self.screen_w - self.w - 140)
    self.y = float(-self.h)  # Drops from the top of the screen on startup
    self.vx = 0.0
    self.vy = 0.0
    self.gravity = 1.25
    self.on_ground = False
    self.facing = "right"
    self.dragging = False
    self.thrown = False
    self.hops_remaining = 0
    self.next_action_time = time.time() + 3.0

    # Assistant state ("idle", "listening", "thinking", "speaking", "yay", "poof")
    self.state = "idle"
    self.visual_state = "falling"
    self.frame_idx = 0
    self.hidden = False
    self.poof_frames = None
    self.poof_idx = 0
    self.poof_on_done = None
    self.lip_timeline = None
    self.lip_step_ms = 45
    self.lip_started = 0.0
    self.celebrate_hops = 0
    self._ui_queue = queue.Queue()

    self.label = tk.Label(self.root, bg=CLEAR, bd=0, cursor="hand2")
    self.label.pack(fill="both", expand=True)

    # Left-drag picks him up; right-click shows the Quit menu
    menu = tk.Menu(self.root, tearoff=0)
    menu.add_command(label="Quit Piper", command=self.root.destroy)
    self.label.bind("<Button-3>", lambda e: menu.tk_popup(e.x_root, e.y_root))
    self.label.bind("<Button-1>", self.start_drag)
    self.label.bind("<B1-Motion>", self.do_drag)
    self.label.bind("<ButtonRelease-1>", self.end_drag)

    self.root.geometry(f"{self.w}x{self.h}+{int(self.x)}+{int(self.y)}")
    self.animate()
    self.update_physics()

  def _load_animations(self):
    animations = {state: read_gif(path) for state, path in GIF_PATHS.items()}
    animations = {state: frames for state, frames in animations.items() if frames}
    if not animations:
      raise FileNotFoundError("No turnip_*.gif files found in assets/animations/")

    # Trim frames 24-29 from turnip_idle.gif (those frames contain the listening pose)
    if "idle" in animations and len(animations["idle"]) > 24:
      animations["idle"] = animations["idle"][:24]

    crop = shared_crop(animations)
    scale = SPRITE_HEIGHT / (crop[3] - crop[1])
    self.w = round((crop[2] - crop[0]) * scale)
    self.h = SPRITE_HEIGHT

    self.anims = {}
    self._idle_base_rgba = None
    self._poof_base_rgba = None
    for state, frames in animations.items():
      right, left, delays = [], [], []
      for frame, delay in frames:
        small = frame.crop(crop).resize((self.w, self.h), Image.Resampling.LANCZOS)
        clean = remove_background(small)
        if state == "idle" and self._idle_base_rgba is None:
          self._idle_base_rgba = clean
        if state == "poof" and self._poof_base_rgba is None:
          self._poof_base_rgba = clean
        right.append(ImageTk.PhotoImage(clean))
        left.append(ImageTk.PhotoImage(ImageOps.mirror(clean)))
        delays.append(delay)
      self.anims[state] = {"right": right, "left": left, "delays": delays}

    # A missing GIF borrows the first one that loaded
    fallback = next(iter(self.anims.values()))
    for state in GIF_PATHS:
      self.anims.setdefault(state, fallback)

    self._build_speaking_mouth_variants(animations, crop)
    self._build_poof_animations()

  def _find_head_shift(self, ref_arr, frame_arr):
    """Finds small (dx, dy) head shift in a speak frame relative to the idle reference."""
    # Match the upper face / eye region (y: 95..118, x: 290..356)
    tpl = ref_arr[95:118, 290:356]
    best_score = float("inf")
    best_dx, best_dy = 0, 0
    for dy in range(-8, 9, 2):
      for dx in range(-8, 9, 2):
        patch = frame_arr[95 + dy : 118 + dy, 290 + dx : 356 + dx]
        score = float(np.abs(patch - tpl).mean())
        if score < best_score:
          best_score, best_dx, best_dy = score, dx, dy
    # Refine +/-1 pixel around the best coarse match
    for dy in range(best_dy - 1, best_dy + 2):
      for dx in range(best_dx - 1, best_dx + 2):
        patch = frame_arr[95 + dy : 118 + dy, 290 + dx : 356 + dx]
        score = float(np.abs(patch - tpl).mean())
        if score < best_score:
          best_score, best_dx, best_dy = score, dx, dy
    return best_dx, best_dy

  def _build_speaking_mouth_variants(self, animations, crop):
    """Pre-renders mouth-only overlays onto smooth turnip_speak.gif frames."""
    self.speak_variants = {}
    if "speaking" not in animations or "idle" not in animations:
      return

    ref_img = animations["idle"][0][0]
    ref_arr = np.asarray(ref_img, dtype=np.int16)
    mouth_box = (296, 118, 349, 141)
    mw, mh = mouth_box[2] - mouth_box[0], mouth_box[3] - mouth_box[1]

    # Soft oval mask so the mouth patch blends smoothly into his cream face
    mask = Image.new("L", (mw, mh), 0)
    ImageDraw.Draw(mask).ellipse((1, 1, mw - 2, mh - 2), fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(1.2))

    sources = {"closed": ref_img}
    if "mouth_open" in animations:
      sources["open"] = animations["mouth_open"][0][0]
    if "mouth_o" in animations:
      sources["o"] = animations["mouth_o"][0][0]

    patches = {k: img.crop(mouth_box) for k, img in sources.items()}
    self.speak_variants["speak"] = self.anims["speaking"]

    for shape in patches:
      self.speak_variants[shape] = {"right": [], "left": [], "delays": []}

    for frame, delay in animations["speaking"]:
      dx, dy = self._find_head_shift(ref_arr, np.asarray(frame, dtype=np.int16))
      paste_pos = (mouth_box[0] + dx, mouth_box[1] + dy)
      for shape, patch in patches.items():
        merged = frame.copy()
        merged.paste(patch, paste_pos, mask)
        small = merged.crop(crop).resize((self.w, self.h), Image.Resampling.LANCZOS)
        clean = remove_background(small)
        self.speak_variants[shape]["right"].append(ImageTk.PhotoImage(clean))
        self.speak_variants[shape]["left"].append(
            ImageTk.PhotoImage(ImageOps.mirror(clean))
        )
        self.speak_variants[shape]["delays"].append(delay)

  def _draw_sparkle(self, draw, cx, cy, size, fill):
    """Draws a crisp 4-point Ghibli-style star sparkle."""
    if size < 2:
      return
    inner = max(1, size * 0.28)
    points = [
        (cx, cy - size),
        (cx + inner, cy - inner),
        (cx + size, cy),
        (cx + inner, cy + inner),
        (cx, cy + size),
        (cx - inner, cy + inner),
        (cx - size, cy),
        (cx - inner, cy - inner),
    ]
    draw.polygon(points, fill=fill)

  def _render_poof_frame(self, progress, sprite_rgba=None):
    """Renders one cel-shaded Ghibli magic cloud poof frame (progress 0.0 -> 1.0)."""
    img = (
        sprite_rgba.copy()
        if sprite_rgba is not None
        else Image.new("RGBA", (self.w, self.h), (0, 0, 0, 0))
    )
    draw = ImageDraw.Draw(img)
    cx, cy = self.w * 0.5, self.h * 0.55
    base_r = min(self.w, self.h) * 0.34

    # Puff lobes: (angle_deg, distance_factor, size_factor, drift_up)
    lobes = [
        (0, 0.0, 1.15, 0.2),
        (25, 0.52, 0.78, 0.45),
        (80, 0.58, 0.72, 0.65),
        (145, 0.55, 0.80, 0.55),
        (205, 0.52, 0.74, 0.35),
        (265, 0.48, 0.70, 0.25),
        (325, 0.50, 0.76, 0.40),
    ]

    # Grow fast to peak at t=0.35, then separate and shrink into wisps
    if progress < 0.35:
      scale = 0.25 + 0.95 * math.sin((progress / 0.35) * (math.pi / 2))
      spread_f = 0.25 + 0.75 * (progress / 0.35)
    else:
      fade = (progress - 0.35) / 0.65
      scale = max(0.0, 1.2 * (1.0 - fade) ** 1.15)
      spread_f = 1.0 + 0.55 * fade

    rise = progress * self.h * 0.16

    # 1. Soft ink outline + lavender-grey shadow underside (Ghibli cel-shading)
    if scale > 0.08:
      for angle_deg, dist_f, size_f, drift_f in lobes:
        rad = math.radians(angle_deg)
        px = cx + math.cos(rad) * base_r * dist_f * spread_f
        py = cy + math.sin(rad) * base_r * dist_f * spread_f - rise * drift_f
        r = base_r * size_f * scale
        if r < 2:
          continue
        # Outline
        draw.ellipse(
            (px - r - 1.5, py - r - 1.5, px + r + 1.5, py + r + 1.5),
            fill=(123, 116, 140, 255),
        )
      for angle_deg, dist_f, size_f, drift_f in lobes:
        rad = math.radians(angle_deg)
        px = cx + math.cos(rad) * base_r * dist_f * spread_f
        py = cy + math.sin(rad) * base_r * dist_f * spread_f - rise * drift_f
        r = base_r * size_f * scale
        if r < 2:
          continue
        # Soft lavender shadow base
        draw.ellipse((px - r, py - r, px + r, py + r), fill=(214, 210, 232, 255))
      for angle_deg, dist_f, size_f, drift_f in lobes:
        rad = math.radians(angle_deg)
        px = cx + math.cos(rad) * base_r * dist_f * spread_f
        py = cy + math.sin(rad) * base_r * dist_f * spread_f - rise * drift_f
        r = base_r * size_f * scale
        if r < 2:
          continue
        # Warm ivory/cream highlight shifted slightly up-left
        hr = r * 0.86
        draw.ellipse(
            (px - hr - r * 0.08, py - hr - r * 0.14, px + hr - r * 0.08, py + hr - r * 0.14),
            fill=(255, 253, 244, 255),
        )

    # 2. Golden magic sparkles radiating outward
    sparkles = [
        (35, 0.95, 0.15, 0.85),
        (120, 1.05, 0.22, 0.92),
        (210, 0.90, 0.10, 0.80),
        (295, 1.00, 0.25, 0.95),
        (70, 0.78, 0.30, 1.00),
    ]
    for angle_deg, dist_f, start_t, end_t in sparkles:
      if start_t <= progress <= end_t:
        local = (progress - start_t) / (end_t - start_t)
        rad = math.radians(angle_deg)
        sx = cx + math.cos(rad) * base_r * dist_f * (0.55 + 0.75 * local)
        sy = cy + math.sin(rad) * base_r * dist_f * (0.55 + 0.75 * local) - rise * 0.7
        star_r = 7.5 * math.sin(local * math.pi)
        color = (255, 232, 130, 255) if local < 0.6 else (255, 248, 200, 255)
        self._draw_sparkle(draw, sx, sy, star_r, color)

    return ImageTk.PhotoImage(img)

  def _build_poof_animations(self):
    """Pre-renders disappear and appear cloud poof animations for both facings."""
    total = 13
    base_right = self._idle_base_rgba
    base_left = ImageOps.mirror(base_right) if base_right is not None else None
    poof_right = self._poof_base_rgba or base_right
    poof_left = ImageOps.mirror(poof_right) if poof_right is not None else None
    self.poof_hide = {"right": [], "left": []}
    self.poof_show = {"right": [], "left": []}

    for i in range(total):
      t = i / (total - 1)
      # Disappear: Turnip Head tips his hat & winks as the cloud swells, then gone
      hide_r = poof_right if i < 4 else None
      hide_l = poof_left if i < 4 else None
      self.poof_hide["right"].append(self._render_poof_frame(t, hide_r))
      self.poof_hide["left"].append(self._render_poof_frame(t, hide_l))

      # Appear: Cloud pops open first, then clears away to reveal Turnip Head
      show_r = base_right if i >= 4 else None
      show_l = base_left if i >= 4 else None
      self.poof_show["right"].append(self._render_poof_frame(t, show_r))
      self.poof_show["left"].append(self._render_poof_frame(t, show_l))

  def _taskbar_floor_y(self):
    """The Y position where he stands right on top of the Windows taskbar."""
    rect = wintypes.RECT()
    SPI_GETWORKAREA = 0x0030
    if ctypes.windll.user32.SystemParametersInfoW(
        SPI_GETWORKAREA, 0, ctypes.byref(rect), 0
    ):
      return rect.bottom - self.h
    return self.root.winfo_screenheight() - self.h - 48

  def _show(self, visual_state):
    if visual_state != self.visual_state:
      self.visual_state = visual_state
      self.frame_idx = 0

  def start_drag(self, event):
    self.dragging = True
    self.thrown = False
    self.on_ground = False
    self.vx = self.vy = 0.0
    self.hops_remaining = 0
    self.drag_offset_x = event.x
    self.drag_offset_y = event.y
    self.last_drag_x = self.x
    self._show("falling")

  def do_drag(self, event):
    new_x = self.root.winfo_x() + (event.x - self.drag_offset_x)
    new_y = self.root.winfo_y() + (event.y - self.drag_offset_y)
    self.vx = max(min((new_x - self.last_drag_x) * 0.45, 14.0), -14.0)
    self.last_drag_x = new_x
    self.x, self.y = float(new_x), float(new_y)
    if abs(self.vx) > 0.5:
      self.facing = "right" if self.vx > 0 else "left"
    self.root.geometry(f"+{int(self.x)}+{int(self.y)}")

  def _dismiss_to_background(self):
    """Poofs Turnip Head off-screen and notifies Piper to announce it."""
    self.thrown = False
    self.dragging = False
    self.vx = self.vy = 0.0
    # Keep cloud poof visible at the edge as he vanishes
    self.x = max(0.0, min(self.x, float(self.screen_w - self.w)))
    self.root.geometry(f"+{int(self.x)}+{int(self.y)}")
    self.hide()
    if self.on_dismiss:
      self.on_dismiss()

  def end_drag(self, event):
    self.dragging = False
    self.vy = 0.0
    at_left = self.x <= 8
    at_right = self.x >= self.screen_w - self.w - 8
    if at_left or at_right:
      self._dismiss_to_background()
    elif abs(self.vx) >= 5.5:
      self.thrown = True

  def _enqueue(self, fn):
    """Queues UI updates safely from background threads."""
    self._ui_queue.put(fn)

  def _drain_ui_queue(self):
    while True:
      try:
        fn = self._ui_queue.get_nowait()
      except queue.Empty:
        break
      try:
        fn()
      except Exception:
        pass

  def set_state(self, state):
    """Safe to call from the voice thread."""

    def apply():
      self.state = state
      if state != "speaking":
        self.lip_timeline = None
      if state != "yay":
        self.celebrate_hops = 0
      if state != "idle":
        self.hops_remaining = 0
        self.vx = 0.0
      else:
        self.next_action_time = time.time() + random.uniform(3.0, 6.0)
      if self.on_ground and not self.dragging:
        self._show(state)

    self._enqueue(apply)

  def sync_speech(self, timeline, step_ms=45):
    """Drives mouth shapes in real time from Piper's WAV audio timeline."""

    def apply():
      if not timeline:
        return
      self.lip_timeline = timeline
      self.lip_step_ms = step_ms
      self.lip_started = time.monotonic()

    self._enqueue(apply)

  def pose_poof(self):
    """Shows Turnip Head's cheeky hat-tip wink right before vanishing."""
    self.set_state("poof")

  def celebrate(self, hops=3):
    """Shows Turnip Head's cheering 'Yay!' pose with joyful hops."""

    def apply():
      self.state = "yay"
      self.lip_timeline = None
      self.hops_remaining = 0
      self.vx = 0.0
      self.celebrate_hops = hops
      if self.on_ground and not self.dragging:
        self._show("yay")

    self._enqueue(apply)

  def hide(self):
    """Poofs Turnip Head away in a magical cloud while Piper stays running."""

    def apply():
      if self.hidden or self.poof_frames is not None:
        return
      self.dragging = False
      self.hops_remaining = 0
      self.vx = self.vy = 0.0

      def finish_hide():
        self.hidden = True
        self.root.withdraw()

      self.poof_frames = self.poof_hide[self.facing]
      self.poof_idx = 0
      self.poof_on_done = finish_hide

    self._enqueue(apply)

  def show(self):
    """Poofs Turnip Head back right on the taskbar (no falling)."""

    def apply():
      if not self.hidden and self.poof_frames is None:
        return
      self.hidden = False
      self.dragging = False
      self.thrown = False
      self.hops_remaining = 0
      self.vx = self.vy = 0.0
      self.x = max(60.0, min(self.x, float(self.screen_w - self.w - 60)))
      self.y = float(self.floor_y)
      self.on_ground = True
      self._show(self.state)
      self.root.geometry(f"{self.w}x{self.h}+{int(self.x)}+{int(self.y)}")
      self.root.deiconify()
      self.root.attributes("-topmost", True)
      self.poof_frames = self.poof_show[self.facing]
      self.poof_idx = 0
      self.poof_on_done = None

    self._enqueue(apply)

  def animate(self):
    if self.poof_frames is not None:
      if self.poof_idx < len(self.poof_frames):
        self.label.config(image=self.poof_frames[self.poof_idx])
        self.poof_idx += 1
        self.root.after(45, self.animate)
        return
      callback = self.poof_on_done
      self.poof_frames = None
      self.poof_on_done = None
      if callback:
        callback()
        self.root.after(150, self.animate)
        return

    if self.hidden:
      self.root.after(150, self.animate)
      return

    # Smooth speaking animation with mouth-only audio lip-sync
    if (
        self.lip_timeline is not None
        and self.state == "speaking"
        and self.on_ground
        and not self.dragging
    ):
      elapsed_ms = (time.monotonic() - self.lip_started) * 1000.0
      idx = int(elapsed_ms // self.lip_step_ms)
      if idx < len(self.lip_timeline):
        shape = self.lip_timeline[idx]
        variant = self.speak_variants.get(shape, self.anims["speaking"])
        frames = variant[self.facing]
        self.frame_idx %= len(frames)
        self.label.config(image=frames[self.frame_idx])
        delay = variant["delays"][self.frame_idx]
        self.frame_idx += 1
        self.root.after(delay, self.animate)
        return
      self.lip_timeline = None

    animation = self.anims[self.visual_state]
    frames = animation[self.facing]
    self.frame_idx %= len(frames)
    self.label.config(image=frames[self.frame_idx])
    delay = animation["delays"][self.frame_idx]
    self.frame_idx += 1
    self.root.after(delay, self.animate)

  def update_physics(self):
    self._drain_ui_queue()
    if self.hidden or self.poof_frames is not None:
      self.root.after(100, self.update_physics)
      return
    if not self.dragging:
      self._fall()
      self._stay_on_screen()
      if self.on_ground and self.celebrate_hops > 0:
        self.celebrate_hops -= 1
        self.vy = -9.5
        self.vx = 0.0
        self.on_ground = False
        self._show("yay")
      elif self.on_ground and self.state == "idle":
        self._wander()
      self.root.geometry(f"+{int(self.x)}+{int(self.y)}")
    self.root.after(20, self.update_physics)  # 50 times a second

  def _fall(self):
    if self.on_ground:
      return
    self.vy += self.gravity
    self.x += self.vx
    self.y += self.vy

    # Play the falling animation only when dropping from high up
    if self.y < self.floor_y - 90:
      self._show("falling")

    if self.y >= self.floor_y:
      self.y = float(self.floor_y)
      if self.vy > 7.5:  # Small bounce
        self.vy *= -0.25
        self.vx *= 0.6
      else:
        self.vx = self.vy = 0.0
        self.thrown = False
        self.on_ground = True
        self._show(self.state)

  def _stay_on_screen(self):
    if self.x < 10:
      if self.thrown:
        self._dismiss_to_background()
        return
      self.x, self.vx, self.facing = 10.0, abs(self.vx), "right"
    elif self.x > self.screen_w - self.w - 10:
      if self.thrown:
        self._dismiss_to_background()
        return
      self.x = float(self.screen_w - self.w - 10)
      self.vx, self.facing = -abs(self.vx), "left"

  def _wander(self):
    """While idle he hops around or turns to look the other way."""
    now = time.time()
    self._show("idle")
    if self.hops_remaining > 0:
      self.hops_remaining -= 1
      self.vy = -random.uniform(8.5, 11.0)
      self.vx = 3.5 if self.facing == "right" else -3.5
      self.on_ground = False
    elif now >= self.next_action_time:
      if random.random() < 2 / 3:
        if self.x < 160:
          self.facing = "right"
        elif self.x > self.screen_w - 260:
          self.facing = "left"
        else:
          self.facing = random.choice(["left", "right"])
        self.hops_remaining = random.randint(2, 4)
        self.next_action_time = now + random.uniform(5.0, 10.0)
      else:
        self.facing = "left" if self.facing == "right" else "right"
        self.next_action_time = now + random.uniform(3.0, 6.0)
