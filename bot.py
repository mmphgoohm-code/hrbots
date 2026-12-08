import os

from highrise import BaseBot
from highrise.models import SessionMetadata, User


class Bot(BaseBot):
    """Small, safe starter bot with a few opt-in room commands."""

    async def on_start(self, session_metadata: SessionMetadata) -> None:
        print(f"Connected to Highrise room {session_metadata.room_id}", flush=True)

    async def on_user_join(self, user: User, position) -> None:
        if os.getenv("HRBOTS_WELCOME", "0") == "1":
            text = os.getenv("HRBOTS_WELCOME_TEXT", "أهلًا بك في الغرفة! ✨")
            await self.highrise.chat(f"{user.username}، {text}")

    async def on_chat(self, user: User, message: str) -> None:
        if os.getenv("HRBOTS_COMMANDS", "1") != "1" or not message.startswith("!"):
            return
        command = message.split(maxsplit=1)[0].lower()
        if command == "!ping":
            await self.highrise.send_whisper(user.id, "Pong! البوت متصل ✅")
        elif command == "!help":
            await self.highrise.send_whisper(user.id, "الأوامر المتاحة: !help، !ping، !rules")
        elif command == "!rules":
            rules = os.getenv("HRBOTS_RULES_TEXT", "يرجى احترام الجميع واتباع قوانين الغرفة.")
            await self.highrise.send_whisper(user.id, rules)
