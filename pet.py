"""Pet: the animated Turnip Head that lives on your taskbar."""
import ctypes
from ctypes import wintypes
import os
import random
import time
import tkinter as tk

import numpy as np
from PIL import Image, ImageChops, ImageFilter, ImageOps, ImageSequence, ImageTk

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
GIF_PATHS = {
    "idle": os.path.join(BASE_DIR, "turnip_idle.gif"),
    "listening": os.path.join(BASE_DIR, "turnip_listen.gif"),
    "thinking": os.path.join(BASE_DIR, "turnip_think.gif"),
    "speaking": os.path.join(BASE_DIR, "turnip_speak.gif"),
    "falling": os.path.join(BASE_DIR, "turnip_fall.gif"),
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

  def __init__(self):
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
    self.hops_remaining = 0
    self.next_action_time = time.time() + 3.0

    # Assistant state ("idle", "listening", "thinking", "speaking")
    self.state = "idle"
    self.visual_state = "falling"
    self.frame_idx = 0
    self.hidden = False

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
      raise FileNotFoundError("No turnip_*.gif files found next to pet.py")

    crop = shared_crop(animations)
    scale = SPRITE_HEIGHT / (crop[3] - crop[1])
    self.w = round((crop[2] - crop[0]) * scale)
    self.h = SPRITE_HEIGHT

    self.anims = {}
    for state, frames in animations.items():
      right, left, delays = [], [], []
      for frame, delay in frames:
        small = frame.crop(crop).resize((self.w, self.h), Image.Resampling.LANCZOS)
        clean = remove_background(small)
        right.append(ImageTk.PhotoImage(clean))
        left.append(ImageTk.PhotoImage(ImageOps.mirror(clean)))
        delays.append(delay)
      self.anims[state] = {"right": right, "left": left, "delays": delays}

    # A missing GIF borrows the first one that loaded
    fallback = next(iter(self.anims.values()))
    for state in GIF_PATHS:
      self.anims.setdefault(state, fallback)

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

  def end_drag(self, event):
    self.dragging = False
    self.vy = 0.0

  def set_state(self, state):
    """Safe to call from the voice thread."""

    def apply():
      self.state = state
      if state != "idle":
        self.hops_remaining = 0
        self.vx = 0.0
      else:
        self.next_action_time = time.time() + random.uniform(3.0, 6.0)
      if self.on_ground and not self.dragging:
        self._show(state)

    self.root.after(0, apply)

  def hide(self):
    """Hides the pet window while keeping Piper running in the background."""

    def apply():
      self.hidden = True
      self.dragging = False
      self.hops_remaining = 0
      self.vx = self.vy = 0.0
      self.root.withdraw()

    self.root.after(0, apply)

  def show(self, drop_in=True):
    """Brings the pet window back onto the screen."""

    def apply():
      if not self.hidden:
        return
      self.hidden = False
      if drop_in:
        self.y = float(-self.h)
        self.vx = self.vy = 0.0
        self.on_ground = False
        self._show("falling")
      self.root.geometry(f"{self.w}x{self.h}+{int(self.x)}+{int(self.y)}")
      self.root.deiconify()
      self.root.attributes("-topmost", True)

    self.root.after(0, apply)

  def animate(self):
    if self.hidden:
      self.root.after(150, self.animate)
      return
    animation = self.anims[self.visual_state]
    frames = animation[self.facing]
    self.frame_idx %= len(frames)
    self.label.config(image=frames[self.frame_idx])
    delay = animation["delays"][self.frame_idx]
    self.frame_idx += 1
    self.root.after(delay, self.animate)

  def update_physics(self):
    if self.hidden:
      self.root.after(150, self.update_physics)
      return
    if not self.dragging:
      self._fall()
      self._stay_on_screen()
      if self.on_ground and self.state == "idle":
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
        self.on_ground = True
        self._show(self.state)

  def _stay_on_screen(self):
    if self.x < 10:
      self.x, self.vx, self.facing = 10.0, abs(self.vx), "right"
    elif self.x > self.screen_w - self.w - 10:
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
