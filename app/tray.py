"""Tray icon with Open, Open picker and Quit. pystray and Pillow are imported only when a tray is actually made."""


def _image():
    from PIL import Image, ImageDraw
    img = Image.new('RGBA', (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.polygon([(20, 6), (44, 6), (60, 22), (50, 32), (46, 28), (50, 58), (14, 58), (18, 28), (14, 32), (4, 22)],
              fill=(30, 105, 27, 255), outline=(255, 255, 255, 255))      # a Kokiri-green tunic
    return img


def make_icon(on_open, on_quit, on_picker=None):
    """A pystray Icon; run() blocks until stop()."""
    import pystray

    def quit_(icon, item):
        on_quit()
        icon.stop()

    items = [pystray.MenuItem('Open', lambda icon, item: on_open(), default=True)]
    if on_picker:
        items.append(pystray.MenuItem('Open picker', lambda icon, item: on_picker()))
    menu = pystray.Menu(*items, pystray.MenuItem('Quit', quit_))
    return pystray.Icon('TunicBridge', _image(), 'Tunic Bridge', menu)
