"""Tunic colors in Ocarina of Time 3D, written into a running Azahar."""


class NotSupported(Exception):
    """The game cannot take tunic colors yet; the message is shown to the user (HTTP 501)."""


class OoT3DTunicWriter:
    """The one place that knows where OoT3D keeps its tunic colors. That is not known yet.

    To fill it in: replace write() with calls to azahar.write_memory(address, bytes) (azahar.read_memory
    is there to check the game and version first), and raise NotSupported for a game it does not know.
    Then add 'azahar' to TwitchService.live_target so chat can use it too."""

    def write(self, azahar, colors):
        """colors: {tunic: 'rrggbb'} from bridge.colors (hex digits in either case)."""
        raise NotSupported('Tunic colors for Ocarina of Time 3D (Azahar) are not supported yet')
