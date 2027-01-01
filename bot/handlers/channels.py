"""Channel management commands (/channels, /latest, main & anime channel mapping)."""

from __future__ import annotations

from pyrogram import Client, filters
from pyrogram.types import InlineKeyboardMarkup, Message

from bot.context import AppContext
from bot.database.models import Permission, normalize_anime_name, quality_sort_key
from bot.handlers.common import verify_bot_channel_admin
from bot.templates.file_store import render_anime_channel_saved
from bot.templates.keyboards import anime_saved_keyboard, back_home_close_row
from bot.utils.formatting import esc, handle_to_url, make_button
from bot.utils.permissions import has_permission


async def _deny_channel_perm(ctx: AppContext, message: Message) -> bool:
    uid = message.from_user.id if message.from_user else 0
    if await has_permission(uid, ctx.config.owner_id, ctx.repos, Permission.MANAGE_CHANNELS):
        return False
    await message.reply_text(
        f"<blockquote>⚠ You do not have permission (<code>MANAGE_CHANNELS</code>).\n"
        f"Your ID: <code>{uid}</code></blockquote>"
    )
    return True


async def render_latest_text(ctx: AppContext, limit: int = 10) -> tuple[str, InlineKeyboardMarkup]:
    posts = await ctx.repos.main_posts.list_latest(limit=limit)
    if not posts:
        return (
            "<blockquote>❖ <b>LATEST RELEASES</b></blockquote>\n\n"
            "<blockquote>No episodes have been published yet. Check back soon!</blockquote>",
            InlineKeyboardMarkup([back_home_close_row("nav:home")]),
        )

    lines = ["<blockquote>❖ <b>LATEST AVAILABLE EPISODES</b></blockquote>\n"]
    buttons = []
    for p in posts:
        title = p.get("anime_name", "Anime")
        season = int(p.get("season", 1))
        episode = int(p.get("episode", 1))
        q_map = p.get("qualities") or {}
        ordered_q = sorted(q_map.keys(), key=quality_sort_key)
        q_list = ", ".join(ordered_q) if ordered_q else "Soon"
        lines.append(
            f"▸ <b>{esc(title)}</b> — S{season:02d}E{episode:02d} [{esc(q_list)}]"
        )
        if ordered_q and ctx.bot_username:
            best_q = ordered_q[-1]
            token = q_map[best_q]
            buttons.append(
                [
                    make_button(
                        f"▸ {title[:26]} E{episode:02d} ({best_q})",
                        url=f"https://t.me/{ctx.bot_username}?start={token}",
                    )
                ]
            )
    buttons.append(
        [
            make_button("◀ HOME", callback_data="nav:home", style="primary"),
            make_button("✖ CLOSE", callback_data="nav:close", style="danger"),
        ]
    )
    return "\n".join(lines), InlineKeyboardMarkup(buttons)


async def render_public_channels_text(ctx: AppContext) -> tuple[str, InlineKeyboardMarkup]:
    channels = await ctx.repos.anime_channels.list_all(enabled_only=True)
    if not channels:
        return (
            "<blockquote>❖ <b>ANIME CHANNELS</b></blockquote>\n\n"
            "<blockquote>No anime channels are listed yet.</blockquote>",
            InlineKeyboardMarkup(
                [[make_button("◀ HOME", callback_data="nav:home"), make_button("✖ CLOSE", callback_data="nav:close", style="danger")]]
            ),
        )
    lines = ["<blockquote>❖ <b>AVAILABLE ANIME CHANNELS</b></blockquote>\n"]
    rows = []
    for ch in channels[:20]:
        name = ch.get("anime_name", "Anime")
        link = ch.get("invite_link")
        lines.append(f"▸ <b>{esc(name)}</b>")
        if link:
            url = handle_to_url(link)
            if url:
                rows.append([make_button(f"▸ {name[:32]}", url=url)])
    rows.append(
        [
            make_button("◀ HOME", callback_data="nav:home", style="primary"),
            make_button("✖ CLOSE", callback_data="nav:close", style="danger"),
        ]
    )
    return "\n".join(lines), InlineKeyboardMarkup(rows)


def register_channel_handlers(app: Client, ctx: AppContext) -> None:
    @app.on_message(filters.command("latest") & filters.private)
    async def cmd_latest(_client: Client, message: Message) -> None:
        if message.from_user:
            await ctx.repos.users.upsert(
                message.from_user.id, message.from_user.first_name, message.from_user.username
            )
        text, kb = await render_latest_text(ctx)
        await message.reply_text(text, reply_markup=kb, disable_web_page_preview=True)

    @app.on_message(filters.command("channels") & filters.private)
    async def cmd_channels(_client: Client, message: Message) -> None:
        if message.from_user:
            await ctx.repos.users.upsert(
                message.from_user.id, message.from_user.first_name, message.from_user.username
            )
        text, kb = await render_public_channels_text(ctx)
        await message.reply_text(text, reply_markup=kb, disable_web_page_preview=True)

    @app.on_message(filters.command("set_main") & filters.private)
    async def cmd_set_main(_client: Client, message: Message) -> None:
        if await _deny_channel_perm(ctx, message):
            return
        uid = message.from_user.id if message.from_user else 0
        parts = message.text.split(maxsplit=1) if message.text else []
        if len(parts) < 2:
            ctx.states.set(uid, "set_main_channel", "await_channel")
            await message.reply_text(
                "<blockquote>❖ <b>SET MAIN CHANNEL</b></blockquote>\n\n"
                "1. Add this bot as <b>Admin</b> (Post &amp; Edit Messages).\n"
                "2. Then send ANY one of:\n"
                "▸ <b>Forward a post</b> from the main channel <i>(best for private channels)</i>\n"
                "▸ Post link: <code>https://t.me/c/1234567890/1</code>\n"
                "▸ <code>@username</code> or <code>-100xxxxxxxxxx</code>",
                reply_markup=InlineKeyboardMarkup([[make_button("✖ Cancel", callback_data="wiz:cancel:adm:main", style="danger")]]),
            )
            return
        from bot.handlers.common import extract_channel_ref_detailed

        fake_msg = message
        fake_msg.text = parts[1].strip()
        cid, title, username, err = await extract_channel_ref_detailed(ctx.client, fake_msg)
        if not cid:
            await message.reply_text(f"<blockquote>❌ {esc(err)}</blockquote>")
            return
        ok, msg = await verify_bot_channel_admin(ctx.client, cid, require_post=True, require_edit=True)
        if not ok:
            await message.reply_text(f"<blockquote>❌ <b>{esc(title)}</b> (<code>{cid}</code>)\n\n{esc(msg)}</blockquote>")
            return
        await _save_main_channel(ctx, cid, title, username, uid)
        await message.reply_text(
            f"<blockquote>✓ <b>MAIN CHANNEL SAVED</b></blockquote>\n\n"
            f"<blockquote>▸ <b>Channel :</b> {esc(title)}\n"
            f"▸ <b>ID :</b> <code>{cid}</code>\n"
            f"▸ <b>Status :</b> Verified ✓</blockquote>"
        )

    @app.on_message(filters.command("set_storage") & filters.private)
    async def cmd_set_storage(_client: Client, message: Message) -> None:
        uid = message.from_user.id if message.from_user else 0
        if not await has_permission(uid, ctx.config.owner_id, ctx.repos, Permission.MANAGE_FILE_STORE):
            await message.reply_text(
                f"<blockquote>⚠ Permission required (<code>MANAGE_FILE_STORE</code>).\n"
                f"Your ID: <code>{uid}</code></blockquote>"
            )
            return
        parts = message.text.split(maxsplit=1) if message.text else []
        if len(parts) < 2:
            ctx.states.set(uid, "set_storage_channel", "await_channel")
            await message.reply_text(
                "<blockquote>❖ <b>SET STORAGE CHANNEL</b></blockquote>\n\n"
                "1. Add this bot as <b>Admin</b> (Post Messages).\n"
                "2. Then send ANY one of:\n"
                "▸ <b>Forward a post</b> from your private storage channel <i>(best!)</i>\n"
                "▸ Post link: <code>https://t.me/c/1234567890/1</code>\n"
                "▸ <code>@username</code> or <code>-100xxxxxxxxxx</code>",
                reply_markup=InlineKeyboardMarkup([[make_button("✖ Cancel", callback_data="wiz:cancel:adm:store", style="danger")]]),
            )
            return
        from bot.handlers.common import extract_channel_ref_detailed

        fake_msg = message
        fake_msg.text = parts[1].strip()
        cid, title, _, err = await extract_channel_ref_detailed(ctx.client, fake_msg)
        if not cid:
            await message.reply_text(f"<blockquote>❌ {esc(err)}</blockquote>")
            return
        ok, msg = await verify_bot_channel_admin(ctx.client, cid, require_post=True, require_edit=False)
        if not ok:
            await message.reply_text(f"<blockquote>❌ <b>{esc(title)}</b> (<code>{cid}</code>)\n\n{esc(msg)}</blockquote>")
            return
        await ctx.repos.settings.update_many(
            {"file_store_channel_id": cid, "file_store_channel_title": title}
        )
        await ctx.repos.activity_logs.log("SET_STORAGE_CHANNEL", uid, f"{title} ({cid})")
        ctx.queue_worker.notify()
        await message.reply_text(
            f"<blockquote>✓ <b>FILE STORE CHANNEL SAVED</b></blockquote>\n\n"
            f"<blockquote>▸ <b>Channel :</b> {esc(title)}\n"
            f"▸ <b>ID :</b> <code>{cid}</code>\n"
            f"▸ <b>Status :</b> Verified ✓</blockquote>"
        )

    @app.on_message(filters.command("get_main") & filters.private)
    async def cmd_get_main(_client: Client, message: Message) -> None:
        if await _deny_channel_perm(ctx, message):
            return
        settings = await ctx.repos.settings.get_all()
        cid = settings.get("main_channel_id")
        if not cid:
            await message.reply_text("<blockquote>ℹ No main channel is configured yet. Use /set_main.</blockquote>")
            return
        title = settings.get("main_channel_title") or str(cid)
        extra = settings.get("main_channels") or []
        extra_lines = ""
        if len(extra) > 1:
            extra_lines = "\n\n<b>Saved Main Channels:</b>\n" + "\n".join(
                f"• {'⭐ ' if c.get('is_default') else ''}{esc(c.get('title'))} (<code>{c.get('chat_id')}</code>)"
                for c in extra
            )
        await message.reply_text(
            f"<blockquote>❖ <b>MAIN CHANNEL</b></blockquote>\n\n"
            f"<blockquote>▸ <b>Title :</b> {esc(title)}\n"
            f"▸ <b>ID :</b> <code>{cid}</code>{extra_lines}</blockquote>"
        )

    @app.on_message(filters.command("remove_main") & filters.private)
    async def cmd_remove_main(_client: Client, message: Message) -> None:
        if await _deny_channel_perm(ctx, message):
            return
        uid = message.from_user.id if message.from_user else 0
        await ctx.repos.settings.update_many(
            {"main_channel_id": None, "main_channel_title": None}
        )
        await ctx.repos.activity_logs.log("REMOVE_MAIN_CHANNEL", uid)
        await message.reply_text("<blockquote>✓ Default main channel removed.</blockquote>")

    @app.on_message(filters.command("setchannel") & filters.private)
    async def cmd_setchannel(_client: Client, message: Message) -> None:
        if await _deny_channel_perm(ctx, message):
            return
        uid = message.from_user.id if message.from_user else 0
        parts = message.text.split(maxsplit=1) if message.text else []
        if len(parts) < 2 or "|" not in parts[1]:
            ctx.states.set(uid, "add_anime_channel", "await_name")
            await message.reply_text(
                "<blockquote>❖ <b>ADD ANIME CHANNEL</b></blockquote>\n\n"
                "▸ Send Anime Name:"
            )
            return
        chunks = [c.strip() for c in parts[1].split("|")]
        if len(chunks) < 2:
            await message.reply_text(
                "Usage: <code>/setchannel Anime Name | -100xxxx | alias1, alias2</code>"
            )
            return
        anime_name = chunks[0]
        raw_cid = chunks[1]
        aliases = [a.strip() for a in chunks[2].split(",") if a.strip()] if len(chunks) >= 3 else []
        target = int(raw_cid) if raw_cid.lstrip("-").isdigit() else raw_cid
        try:
            chat = await ctx.client.get_chat(target)
        except Exception as exc:
            await message.reply_text(
                f"<blockquote>❌ Could not access channel: {esc(exc)}\n"
                "Tip: Add bot as admin and forward a message from the channel using /setchannel.</blockquote>"
            )
            return
        ok, msg = await verify_bot_channel_admin(ctx.client, chat.id, require_post=True, require_edit=False)
        if not ok:
            await message.reply_text(f"<blockquote>❌ {esc(msg)}</blockquote>")
            return
        await ctx.repos.anime_channels.add(
            anime_name=anime_name,
            channel_id=chat.id,
            channel_title=chat.title or anime_name,
            aliases=aliases,
        )
        resumed = await ctx.repos.jobs.assign_channel_to_unmapped(anime_name, chat.id, aliases=aliases)
        if resumed:
            ctx.queue_worker.notify()
        await ctx.repos.activity_logs.log("ADD_ANIME_CHANNEL", uid, f"{anime_name} -> {chat.id}")
        saved_text = render_anime_channel_saved(
            anime_name=anime_name,
            channel_title=chat.title or str(chat.id),
            active=True,
            aliases=aliases,
        )
        if resumed:
            saved_text += f"\n\n<blockquote>▶ Auto-resumed <b>{resumed}</b> unmapped job(s).</blockquote>"
        await message.reply_text(saved_text, reply_markup=anime_saved_keyboard())

    @app.on_message(filters.command("listchannels") & filters.private)
    async def cmd_listchannels(_client: Client, message: Message) -> None:
        if await _deny_channel_perm(ctx, message):
            return
        items = await ctx.repos.anime_channels.list_all()
        if not items:
            await message.reply_text("<blockquote>ℹ No anime channel mappings saved yet.</blockquote>")
            return
        header = "<blockquote>❖ <b>SAVED ANIME CHANNELS</b></blockquote>\n"
        chunk = header
        for doc in items:
            status = "🟢" if doc.get("enabled", True) else "🔴"
            aliases = ", ".join(doc.get("aliases") or [])
            alias_str = f"\n   <i>Aliases:</i> {esc(aliases)}" if aliases else ""
            entry = f"\n{status} <b>{esc(doc['anime_name'])}</b> → <code>{doc['channel_id']}</code>{alias_str}"
            if len(chunk) + len(entry) > 3800:
                await message.reply_text(chunk)
                chunk = entry.lstrip()
            else:
                chunk += entry
        if chunk.strip():
            await message.reply_text(chunk)

    @app.on_message(filters.command("delchannel") & filters.private)
    async def cmd_delchannel(_client: Client, message: Message) -> None:
        if await _deny_channel_perm(ctx, message):
            return
        uid = message.from_user.id if message.from_user else 0
        parts = message.text.split(maxsplit=1) if message.text else []
        if len(parts) < 2:
            ctx.states.set(uid, "del_anime_channel", "await_name")
            await message.reply_text("Send the anime name to remove (or use <code>/delchannel Anime Name</code>):")
            return
        deleted = await ctx.repos.anime_channels.delete(parts[1].strip())
        if deleted:
            await ctx.repos.activity_logs.log("DEL_ANIME_CHANNEL", uid, parts[1].strip())
            await message.reply_text(f"<blockquote>✓ Removed mapping for <b>{esc(parts[1].strip())}</b>.</blockquote>")
        else:
            await message.reply_text("<blockquote>⚠ No matching anime channel found.</blockquote>")

    @app.on_message(filters.command("invite") & filters.private)
    async def cmd_invite(_client: Client, message: Message) -> None:
        if await _deny_channel_perm(ctx, message):
            return
        parts = message.text.split(maxsplit=1) if message.text else []
        if len(parts) < 2 or "|" not in parts[1]:
            await message.reply_text("Usage: <code>/invite Anime Name | https://t.me/+xxxx</code>")
            return
        name, link = (p.strip() for p in parts[1].split("|", 1))
        ok = await ctx.repos.anime_channels.update_field(
            normalize_anime_name(name), {"invite_link": link}
        )
        if ok:
            await message.reply_text(f"<blockquote>✓ Updated invite link for <b>{esc(name)}</b>.</blockquote>")
        else:
            await message.reply_text("<blockquote>⚠ Anime channel not found.</blockquote>")

    @app.on_message(filters.command("unmapped") & filters.private)
    async def cmd_unmapped(_client: Client, message: Message) -> None:
        if await _deny_channel_perm(ctx, message):
            return
        items = await ctx.repos.unmapped.list_unresolved()
        if not items:
            await message.reply_text("<blockquote>✓ No unmapped anime jobs pending.</blockquote>")
            return
        lines = ["<blockquote>❖ <b>UNMAPPED ANIME QUEUE</b></blockquote>\n"]
        rows = []
        for item in items[:10]:
            jid = item["job_id"]
            lines.append(
                f"▸ <b>{esc(item['anime_name'])}</b> S{item['season']:02d}E{item['episode']:02d} "
                f"[{esc(item['quality'])}]\n   <code>{esc(jid)}</code>"
            )
            rows.append(
                [
                    make_button(f"Map {item['anime_name'][:18]}", callback_data=f"unmap:pick:{jid}", style="primary"),
                    make_button("✖", callback_data=f"job:cancel:{jid}", style="danger"),
                ]
            )
        rows.append(back_home_close_row("adm:anime"))
        await message.reply_text("\n".join(lines), reply_markup=InlineKeyboardMarkup(rows))

    @app.on_message(filters.command("clearunmapped") & filters.private)
    async def cmd_clearunmapped(_client: Client, message: Message) -> None:
        if await _deny_channel_perm(ctx, message):
            return
        count = await ctx.repos.unmapped.clear_all()
        await message.reply_text(f"<blockquote>✓ Cleared {count} unmapped entry(ies).</blockquote>")


async def _save_main_channel(
    ctx: AppContext,
    channel_id: int,
    title: str,
    username: str | None,
    actor_id: int,
) -> None:
    settings = await ctx.repos.settings.get_all()
    channels: list[dict] = list(settings.get("main_channels") or [])
    found = False
    for ch in channels:
        if int(ch.get("chat_id", 0)) == int(channel_id):
            ch["title"] = title
            ch["username"] = username
            ch["is_default"] = True
            found = True
        else:
            ch["is_default"] = False
    if not found:
        channels.append(
            {
                "chat_id": int(channel_id),
                "title": title,
                "username": username,
                "is_default": True,
            }
        )
    await ctx.repos.settings.update_many(
        {
            "main_channel_id": int(channel_id),
            "main_channel_title": title,
            "main_channels": channels,
        }
    )
    await ctx.repos.activity_logs.log("SET_MAIN_CHANNEL", actor_id, f"{title} ({channel_id})")
