"""Tunic Tint bridge core: color requests, current state, game outputs and the HTTP API (standard library only)."""
from .chat_rules import Action, ChatRules, Config, ConfigError, Message
from .colors import TUNICS, ColorError, color_request, normalize_hex
from .core import Core
from .http_api import make_handler
from .outputs import BASE, SAIL_PORT, RetroArch, Sail
from .state import State
