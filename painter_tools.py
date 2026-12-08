from PIL import Image, ImageColor, ImageDraw, ImageFont

SIZE = 200

# The one shared canvas. Every tool draws on this.
canvas = Image.new("RGB", (SIZE, SIZE), "white")
draw = ImageDraw.Draw(canvas)


def _check_color(color: str) -> None:
    """Raise ValueError if Pillow does not understand this color.

    Pillow only validates a color when it actually paints with it, and some
    calls (e.g. a zero-size line) paint nothing. Testing the color up front
    gives every tool the same clear error message.
    """
    ImageColor.getrgb(color)


def _in_bounds(*coords: int) -> bool:
    """True if every coordinate is on the canvas (0..SIZE-1)."""
    return all(0 <= c < SIZE for c in coords)


def _clip_note(*coords: int) -> str:
    """A warning to append when a shape reaches past the canvas edge.

    Pillow silently clips anything outside 0..SIZE-1. The shape is still
    drawn (a sun half over the edge can be intentional), but the model is
    told, so it can decide whether that was what it meant.
    """
    if _in_bounds(*coords):
        return ""
    return f" Warning: part of it is outside the {SIZE}x{SIZE} canvas and was clipped."


def draw_circle(x: int, y: int, radius: int, color: str) -> str:
    """Draw a filled circle on the 200x200 canvas.

    Coordinates: (0,0) is the TOP-LEFT corner; x grows right, y grows DOWN.

    Args:
        x: Center x position (0-199).
        y: Center y position (0-199).
        radius: Radius in pixels (1-100).
        color: Color name like 'red' or hex code like '#FFAA00'.

    Returns:
        A short message describing what was drawn, or an error.
    """
    if radius < 1:
        return f"Error: radius must be at least 1, got {radius}."
    try:
        _check_color(color)
    except ValueError:
        return f"Error: unknown color '{color}'. Use names like 'red' or hex like '#FF0000'."
    draw.ellipse([x - radius, y - radius, x + radius, y + radius], fill=color)
    return (f"Drew {color} circle at ({x},{y}) with radius {radius}."
            + _clip_note(x - radius, y - radius, x + radius, y + radius))


def draw_rectangle(x1: int, y1: int, x2: int, y2: int, color: str) -> str:
    """Draw a filled rectangle on the 200x200 canvas.

    Coordinates: (0,0) is the TOP-LEFT corner; x grows right, y grows DOWN.
    The two corners may be given in any order; they are sorted so the
    rectangle is always well-formed.

    Args:
        x1: One corner's x position (0-199).
        y1: One corner's y position (0-199).
        x2: Opposite corner's x position (0-199).
        y2: Opposite corner's y position (0-199).
        color: Color name like 'blue' or hex code like '#00AAFF'.

    Returns:
        A short message describing what was drawn, or an error.
    """
    try:
        _check_color(color)
        left, right = sorted((x1, x2))
        top, bottom = sorted((y1, y2))
        draw.rectangle([left, top, right, bottom], fill=color)
        return (f"Drew {color} rectangle from ({left},{top}) to ({right},{bottom})."
                + _clip_note(left, top, right, bottom))
    except ValueError:
        return f"Error: unknown color '{color}'. Use names like 'blue' or hex like '#0000FF'."


def draw_line(x1: int, y1: int, x2: int, y2: int, color: str, width: int = 1) -> str:
    """Draw a straight line between two points on the 200x200 canvas.

    Coordinates: (0,0) is the TOP-LEFT corner; x grows right, y grows DOWN.

    Args:
        x1: Start x position (0-199).
        y1: Start y position (0-199).
        x2: End x position (0-199).
        y2: End y position (0-199).
        color: Color name like 'black' or hex code like '#333333'.
        width: Line thickness in pixels (1-50). Defaults to 1.

    Returns:
        A short message describing what was drawn, or an error.
    """
    if width < 1:
        return f"Error: width must be at least 1, got {width}."
    try:
        _check_color(color)
        draw.line([(x1, y1), (x2, y2)], fill=color, width=width)
        return (f"Drew {color} line from ({x1},{y1}) to ({x2},{y2}) with width {width}."
                + _clip_note(x1, y1, x2, y2))
    except ValueError:
        return f"Error: unknown color '{color}'. Use names like 'black' or hex like '#000000'."


def draw_triangle(x1: int, y1: int, x2: int, y2: int, x3: int, y3: int, color: str) -> str:
    """Draw a filled triangle through three points on the 200x200 canvas.

    Coordinates: (0,0) is the TOP-LEFT corner; x grows right, y grows DOWN.
    Useful for roofs, arrows, mountains and trees.

    Args:
        x1: First corner's x position (0-199).
        y1: First corner's y position (0-199).
        x2: Second corner's x position (0-199).
        y2: Second corner's y position (0-199).
        x3: Third corner's x position (0-199).
        y3: Third corner's y position (0-199).
        color: Color name like 'green' or hex code like '#228B22'.

    Returns:
        A short message describing what was drawn, or an error.
    """
    try:
        _check_color(color)
        draw.polygon([(x1, y1), (x2, y2), (x3, y3)], fill=color)
        return (f"Drew {color} triangle with corners ({x1},{y1}), ({x2},{y2}), ({x3},{y3})."
                + _clip_note(x1, y1, x2, y2, x3, y3))
    except ValueError:
        return f"Error: unknown color '{color}'. Use names like 'green' or hex like '#00FF00'."


def draw_text(x: int, y: int, text: str, color: str = "black") -> str:
    """Write a short piece of text on the 200x200 canvas.

    Coordinates: (0,0) is the TOP-LEFT corner; x grows right, y grows DOWN.
    (x, y) is the top-left corner of the text. The built-in font is small
    (about 6x11 pixels per character), so keep the text short.

    Args:
        x: Left edge of the text (0-199).
        y: Top edge of the text (0-199).
        text: The text to write (1-30 characters recommended).
        color: Color name like 'black' or hex code like '#000000'. Defaults to black.

    Returns:
        A short message describing what was drawn, or an error.
    """
    if not text:
        return "Error: text must not be empty."
    try:
        _check_color(color)
        draw.text((x, y), text, fill=color, font=ImageFont.load_default())
        return f"Wrote '{text}' in {color} at ({x},{y})." + _clip_note(x, y)
    except ValueError:
        return f"Error: unknown color '{color}'. Use names like 'black' or hex like '#000000'."


def fill_background(color: str) -> str:
    """Paint the whole 200x200 canvas one color, erasing everything drawn so far.

    Call this FIRST when a picture needs a sky, a wall or a night background,
    because anything drawn before it is covered.

    Args:
        color: Color name like 'skyblue' or hex code like '#87CEEB'.

    Returns:
        A short message describing what was done, or an error.
    """
    try:
        _check_color(color)
        draw.rectangle([0, 0, SIZE - 1, SIZE - 1], fill=color)
        return f"Filled the whole canvas with {color}."
    except ValueError:
        return f"Error: unknown color '{color}'. Use names like 'skyblue' or hex like '#87CEEB'."


# ---------- Inspection tools for the Critic (read-only: they never change the canvas) ----------

# Every color name Pillow knows, as (name, (r, g, b)). Built once, used to name colors.
# The standard list has no plain "dark brown", so without it #5D4037 would be
# named "darkolivegreen". One common extra name fixes that.
_NAMED_COLORS = [(name, ImageColor.getrgb(name)) for name in sorted(ImageColor.colormap)]
_NAMED_COLORS.append(("dark brown", (0x65, 0x43, 0x21)))


def _color_name(rgb: tuple) -> str:
    """Describe an (r, g, b) color in words: 'sienna' or '#8B5A2B (closest name: sienna)'.

    A vision model names colors loosely (it called a saddlebrown door 'maroon').
    Giving the exact hex AND the nearest named color removes the guesswork.
    """
    hex_code = "#{:02X}{:02X}{:02X}".format(*rgb)
    name, best = min(_NAMED_COLORS,
                     key=lambda nc: sum((a - b) ** 2 for a, b in zip(nc[1], rgb)))
    if best == rgb:
        return f"{name} {hex_code}"
    return f"{hex_code} (closest name: {name})"


def _runs(pixels: list, start: int) -> str:
    """Group neighbouring pixels of the same color into (first, last, color) runs."""
    parts = []
    run_start, run_color = start, pixels[0]
    for i, color in enumerate(pixels[1:], start=start + 1):
        if color != run_color:
            parts.append((run_start, i - 1, run_color))
            run_start, run_color = i, color
    parts.append((run_start, start + len(pixels) - 1, run_color))
    return parts


def get_pixel_color(x: int, y: int) -> str:
    """Report the exact color at one point of the 200x200 canvas. Read-only.

    Use it to CHECK a color you are unsure about, e.g. whether a door is really
    saddlebrown or maroon. Coordinates: (0,0) is the TOP-LEFT corner; x grows
    right, y grows DOWN.

    Args:
        x: x position to inspect (0-199).
        y: y position to inspect (0-199).

    Returns:
        The color name and hex code, or an error if the point is off the canvas.
    """
    if not _in_bounds(x, y):
        return f"Error: ({x},{y}) is outside the canvas. Use 0-{SIZE - 1} for both x and y."
    return f"Pixel at ({x},{y}) is {_color_name(canvas.getpixel((x, y)))}."


def scan_row(y: int, x1: int, x2: int) -> str:
    """Scan one horizontal line and list the colors along it, left to right. Read-only.

    Use it to MEASURE horizontal gaps exactly, e.g. how many pixels of wall are
    between the window and the door. Each run of one color is listed with its
    first and last x, so a gap 'x 81-89 sienna' is 9 pixels wide.

    Args:
        y: The row to scan (0-199).
        x1: Start x (0-199).
        x2: End x (0-199). The two ends may be given in any order.

    Returns:
        The color runs along the row, or an error.
    """
    if not _in_bounds(y, x1, x2):
        return f"Error: coordinates must be 0-{SIZE - 1}."
    left, right = sorted((x1, x2))
    pixels = [canvas.getpixel((x, y)) for x in range(left, right + 1)]
    runs = _runs(pixels, left)
    return f"Row y={y}: " + " | ".join(
        f"x {a}-{b} ({b - a + 1} px) {_color_name(c)}" for a, b, c in runs)


def scan_column(x: int, y1: int, y2: int) -> str:
    """Scan one vertical line and list the colors along it, top to bottom. Read-only.

    Use it to MEASURE vertical gaps exactly, e.g. how many pixels of wall are
    between the roof and the window. Each run of one color is listed with its
    first and last y.

    Args:
        x: The column to scan (0-199).
        y1: Start y (0-199).
        y2: End y (0-199). The two ends may be given in any order.

    Returns:
        The color runs along the column, or an error.
    """
    if not _in_bounds(x, y1, y2):
        return f"Error: coordinates must be 0-{SIZE - 1}."
    top, bottom = sorted((y1, y2))
    pixels = [canvas.getpixel((x, y)) for y in range(top, bottom + 1)]
    runs = _runs(pixels, top)
    return f"Column x={x}: " + " | ".join(
        f"y {a}-{b} ({b - a + 1} px) {_color_name(c)}" for a, b, c in runs)


def save_canvas(filename: str = "painting.png") -> str:
    """Save the current 200x200 canvas to a PNG file.

    NOT a Painter tool. The harness calls this after every Painter turn
    (round_001.png, round_002.png, ...) so no round is missed, misnamed or
    written to an odd path. The model never chooses when or where to save.

    Args:
        filename: File name to save to. Should end in '.png'. Defaults to 'painting.png'.

    Returns:
        A short message naming the saved file, or an error.
    """
    if not filename.lower().endswith(".png"):
        return f"Error: filename must end in .png, got '{filename}'."
    try:
        canvas.save(filename)
        return f"Saved the canvas to {filename}."
    except OSError as e:
        return f"Error: could not save '{filename}': {e}"


# The functions each agent is given. Everything else in this file is
# harness or test code and stays out of the models' reach on purpose.
PAINTER_TOOLS = [
    fill_background,
    draw_rectangle,
    draw_circle,
    draw_triangle,
    draw_line,
]

# The Critic can LOOK closer, but never draw: all three only read the canvas.
CRITIC_TOOLS = [
    get_pixel_color,
    scan_row,
    scan_column,
]


## ---- Test without AI ----
if __name__ == "__main__":
    # Error and edge cases first. Nothing here should crash.
    print(draw_circle(50, 50, 10, "not-a-color"))   # error: unknown color
    print(draw_circle(50, 50, -10, "red"))          # error: bad radius, NOT "unknown color"
    print(draw_circle(190, 100, 30, "orange"))      # drawn, with a clipping warning
    print(draw_rectangle(0, 0, 10, 10, "nope"))     # error, not crash
    print(draw_triangle(0, 0, 1, 1, 2, 2, "nope"))  # error, not crash
    print(draw_line(0, 0, 10, 10, "black", 0))      # error: bad width
    print(draw_line(0, 0, 10, 10, "nope"))          # error, not crash
    print(draw_text(5, 20, "", "black"))            # error: empty text
    print(draw_text(5, 20, "x", "nope"))            # error, not crash
    print(get_pixel_color(250, 40))                 # error: off canvas
    print(save_canvas("test_canvas.jpg"))           # error: not png

    # Now the picture. fill_background erases the scribbles above.
    print(fill_background("skyblue"))                               # sky
    print(draw_rectangle(0, 170, 199, 199, "forestgreen"))          # ground, everything below the house
    print(draw_circle(160, 40, 25, "yellow"))                       # sun
    print(draw_rectangle(60, 110, 140, 175, "sienna"))              # house body
    print(draw_rectangle(140, 175, 60, 110, "sienna"))              # reversed corners: same box
    print(draw_triangle(50, 110, 150, 110, 100, 60, "firebrick"))   # roof
    print(draw_rectangle(90, 140, 110, 175, "saddlebrown"))         # door
    print(draw_rectangle(68, 120, 84, 136, "lightcyan"))            # window
    print(draw_line(76, 120, 76, 136, "sienna"))                    # window cross
    print(draw_line(68, 128, 84, 128, "sienna"))
    print(draw_rectangle(22, 140, 30, 175, "saddlebrown"))          # tree trunk
    print(draw_circle(26, 125, 18, "darkgreen"))                    # tree canopy
    print(draw_circle(16, 135, 11, "darkgreen"))
    print(draw_circle(37, 135, 11, "darkgreen"))
    print(draw_text(5, 5, "my house"))
    print(get_pixel_color(160, 40))                                 # expect yellow #FFFF00
    print(get_pixel_color(100, 190))                                # expect forestgreen #228B22
    print(scan_row(130, 55, 115))                                   # wall | window | wall | door
    print(scan_column(76, 100, 145))                                # wall | window | cross | ... | grass
    print(scan_row(130, 300, 10))                                   # error: off canvas
    print(save_canvas("test_canvas.png"))
    print("Painter tools:", [t.__name__ for t in PAINTER_TOOLS])
    print("Critic tools: ", [t.__name__ for t in CRITIC_TOOLS])