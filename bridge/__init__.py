"""Tunic Tuner bridge core: color requests, current state, game outputs and the HTTP API (standard library only)."""
from .chat_rules import Action, ChatRules, Config, ConfigError, Message
from .colors import TUNICS, VANILLA, ColorError, color_request, normalize_hex
from .core import Core
from .http_api import make_handler, clean_origin, origins_from_env
from .oot3d import NotSupported, OoT3DTunicWriter
from .outputs import AZAHAR_PORT, BASE, PJ64_PORT, SAIL_PORT, Azahar, Pj64, RetroArch, Sail
from .state import State
from .twitch_auth import AuthError, TokenStore, TwitchAuth, default_config_dir
from .twitch_chat import TwitchChat, clean_channel
from .twitch_service import TwitchService
