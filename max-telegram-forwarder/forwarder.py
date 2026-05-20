import logging
from io import BytesIO

import aiohttp
from aiogram import Bot as TgBot
from aiogram.types import BufferedInputFile, InputMediaPhoto

from maxapi import Bot as MaxBot, Dispatcher, F
from maxapi.types.attachments.audio import Audio
from maxapi.types.attachments.file import File
from maxapi.types.attachments.image import Image
from maxapi.types.attachments.sticker import Sticker
from maxapi.types.attachments.video import Video
from maxapi.types.updates.message_created import MessageCreated

from config import Config

log = logging.getLogger(__name__)

# Telegram's max file size for bots via upload (50 MB)
TG_MAX_BYTES = 50 * 1024 * 1024


def setup_dispatcher(dp: Dispatcher, tg_bot: TgBot, cfg: Config) -> None:
    async def on_message(event: MessageCreated) -> None:
        sender = event.message.sender
        if sender and sender.is_bot:
            return
        # Filter by configured MAX chat ID if specified
        if cfg.max_chat_id:
            recipient = event.message.recipient
            if recipient and recipient.chat_id != cfg.max_chat_id:
                return
        await _forward(event, tg_bot, cfg)

    dp.message_created()(on_message)


async def _forward(event: MessageCreated, tg_bot: TgBot, cfg: Config) -> None:
    sender = event.message.sender
    sender_name = sender.name if sender else "Unknown"

    body = event.message.body
    text = (body.text or "") if body else ""
    attachments = (body.attachments if body else None) or []

    caption = f"<b>{sender_name}</b>:\n{text}" if text else f"<b>{sender_name}</b>"

    if not attachments:
        await _safe_send(tg_bot.send_message(cfg.telegram_chat_id, caption, parse_mode="HTML"))
        return

    async with aiohttp.ClientSession() as session:
        images = [a for a in attachments if isinstance(a, Image)]

        # Send multiple photos as a media group for cleaner presentation
        if len(images) > 1:
            await _send_image_group(session, tg_bot, cfg.telegram_chat_id, images, caption)
        else:
            for attachment in attachments:
                await _send_attachment(session, tg_bot, cfg.telegram_chat_id, attachment, caption)
                caption = ""  # Only add caption to the first item


async def _send_image_group(
    session: aiohttp.ClientSession,
    tg_bot: TgBot,
    chat_id: int,
    images: list[Image],
    caption: str,
) -> None:
    media_group: list[InputMediaPhoto] = []
    for i, img in enumerate(images[:10]):  # Telegram allows max 10 in a group
        url = img.payload.url if img.payload else None
        if not url:
            continue
        data = await _download(session, url)
        if data is None:
            continue
        file = BufferedInputFile(data, f"image_{i}.jpg")
        media_group.append(InputMediaPhoto(
            media=file,
            caption=caption if i == 0 else None,
            parse_mode="HTML" if i == 0 else None,
        ))

    if media_group:
        await _safe_send(tg_bot.send_media_group(chat_id, media_group))
    else:
        await _safe_send(tg_bot.send_message(chat_id, caption + "\n[фото]", parse_mode="HTML"))


async def _send_attachment(
    session: aiohttp.ClientSession,
    tg_bot: TgBot,
    chat_id: int,
    attachment: object,
    caption: str,
) -> None:
    try:
        if isinstance(attachment, Image):
            url = attachment.payload.url if attachment.payload else None
            if not url:
                await _safe_send(tg_bot.send_message(chat_id, caption + "\n[фото]", parse_mode="HTML"))
                return
            data = await _download(session, url)
            if data:
                await _safe_send(tg_bot.send_photo(
                    chat_id, BufferedInputFile(data, "image.jpg"),
                    caption=caption or None, parse_mode="HTML",
                ))
            else:
                await _safe_send(tg_bot.send_message(chat_id, caption + "\n[фото]", parse_mode="HTML"))

        elif isinstance(attachment, Video):
            urls = attachment.urls
            url = None
            if urls:
                url = (urls.mp4_1080 or urls.mp4_720 or urls.mp4_480
                       or urls.mp4_360 or urls.mp4_240 or urls.mp4_144)
            if not url:
                await _safe_send(tg_bot.send_message(chat_id, caption + "\n[видео]", parse_mode="HTML"))
                return
            data = await _download(session, url, max_size=TG_MAX_BYTES)
            if data:
                await _safe_send(tg_bot.send_video(
                    chat_id, BufferedInputFile(data, "video.mp4"),
                    caption=caption or None, parse_mode="HTML",
                ))
            else:
                # File too large or download failed — send link as text
                msg = caption + f"\n[видео — размер превышает лимит Telegram]\n{url}"
                await _safe_send(tg_bot.send_message(chat_id, msg, parse_mode="HTML"))

        elif isinstance(attachment, Audio):
            url = attachment.payload.url if attachment.payload else None
            if not url:
                await _safe_send(tg_bot.send_message(chat_id, caption + "\n[аудио]", parse_mode="HTML"))
                return
            data = await _download(session, url, max_size=TG_MAX_BYTES)
            if data:
                await _safe_send(tg_bot.send_audio(
                    chat_id, BufferedInputFile(data, "audio.mp3"),
                    caption=caption or None, parse_mode="HTML",
                ))
            else:
                await _safe_send(tg_bot.send_message(chat_id, caption + "\n[аудио]", parse_mode="HTML"))

        elif isinstance(attachment, File):
            url = attachment.payload.url if attachment.payload else None
            filename = attachment.filename or "file"
            if not url:
                await _safe_send(tg_bot.send_message(
                    chat_id, caption + f"\n[файл: {filename}]", parse_mode="HTML",
                ))
                return
            data = await _download(session, url, max_size=TG_MAX_BYTES)
            if data:
                await _safe_send(tg_bot.send_document(
                    chat_id, BufferedInputFile(data, filename),
                    caption=caption or None, parse_mode="HTML",
                ))
            else:
                await _safe_send(tg_bot.send_message(
                    chat_id, caption + f"\n[файл: {filename} — слишком большой]", parse_mode="HTML",
                ))

        elif isinstance(attachment, Sticker):
            url = attachment.payload.url if attachment.payload else None
            if url:
                data = await _download(session, url)
                if data:
                    # Send as photo because MAX stickers are typically PNG/JPG
                    await _safe_send(tg_bot.send_photo(chat_id, BufferedInputFile(data, "sticker.png")))
                    if caption:
                        await _safe_send(tg_bot.send_message(chat_id, caption, parse_mode="HTML"))
                    return
            if caption:
                await _safe_send(tg_bot.send_message(chat_id, caption + "\n[стикер]", parse_mode="HTML"))

        else:
            if caption:
                await _safe_send(tg_bot.send_message(chat_id, caption + "\n[вложение]", parse_mode="HTML"))

    except Exception:
        log.exception("Failed to send attachment to Telegram")
        fallback = (caption + "\n[ошибка пересылки вложения]") if caption else "[ошибка пересылки вложения]"
        await _safe_send(tg_bot.send_message(chat_id, fallback, parse_mode="HTML"))


async def _download(
    session: aiohttp.ClientSession,
    url: str,
    max_size: int | None = None,
) -> bytes | None:
    try:
        async with session.get(url) as resp:
            resp.raise_for_status()
            if max_size and int(resp.headers.get("Content-Length", 0)) > max_size:
                log.warning("File at %s exceeds max_size (%d bytes), skipping download", url, max_size)
                return None
            buf = BytesIO()
            async for chunk in resp.content.iter_chunked(64 * 1024):
                buf.write(chunk)
                if max_size and buf.tell() > max_size:
                    log.warning("Download of %s exceeded max_size mid-stream, aborting", url)
                    return None
            return buf.getvalue()
    except Exception:
        log.exception("Failed to download %s", url)
        return None


async def _safe_send(coro) -> None:
    try:
        await coro
    except Exception:
        log.exception("Telegram send failed")
