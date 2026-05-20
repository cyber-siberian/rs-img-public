import os


class Config:
    def __init__(self) -> None:
        self.max_bot_token: str = self._require("MAX_BOT_TOKEN")
        self.max_chat_id: str | None = os.environ.get("MAX_CHAT_ID")
        self.telegram_bot_token: str = self._require("TELEGRAM_BOT_TOKEN")
        self.telegram_chat_id: int = int(self._require("TELEGRAM_CHAT_ID"))
        self.forward_sender_name: bool = os.environ.get("FORWARD_SENDER_NAME", "true").lower() == "true"

    @staticmethod
    def _require(key: str) -> str:
        value = os.environ.get(key)
        if not value:
            raise RuntimeError(f"Environment variable {key!r} is required but not set")
        return value
