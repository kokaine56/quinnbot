import logging
import asyncio
import time
import random
import config
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, ChatMember
from telegram.ext import (
    ApplicationBuilder, 
    ContextTypes, 
    MessageHandler, 
    CommandHandler, 
    ChatMemberHandler,
    CallbackQueryHandler,
    filters
)

# Setup logging
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s', 
    level=logging.INFO
)

# --- Data Storage ---
message_map = {} # {admin_msg_id: user_id}
user_to_admin_msg = {} # {user_id: {msg_id, name, username, text, is_media}}
last_replies = {} # {user_id: last_admin_reply_text}
admin_reply_mode = {} # {admin_user_id: {'target_id': int, 'status_msg_id': int}}
banned_users = set()
muted_users = {} 
user_spam_tracker = {} 
# Store bang mode per chat_id: {chat_id: bool}
bang_modes = {}

SPAM_THRESHOLD = 5 
SPAM_WINDOW = 10 
MUTE_DURATION = 300 

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Explains the rules of the game!"""
    help_text = (
        "♦️ **Harley's Guide to Chaos** ♦️\n\n"
        "**Admin Commands:**\n"
        "• `/bangon` - Turn on INSTANT KICK for newcomers in this group! 🔨\n"
        "• `/bangoff` - Let people join the fun again.\n"
        "• `/unban <id>` - Let someone back in manually.\n\n"
        "**Support Management (In Admin Group):**\n"
        "• Tap **[Reply]** to enter reply mode for a user.\n"
        "• Tap **[Fuck]** to abuse and permaban.\n"
        "• Tap **[Unban]** to forgive 'em instantly!"
    )
    await update.message.reply_text(help_text, parse_mode='Markdown')

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    welcome_text = "♦️ **Hiyah, puddin'!** ♦️\n\nI'm **Harley Quinn**! Send me a message and I'll toss it to the bosses! 🃏"
    await update.message.reply_text(welcome_text, parse_mode='Markdown')

def get_admin_keyboard(user_id):
    return InlineKeyboardMarkup([[
        InlineKeyboardButton("💬 Reply", callback_data=f"reply_{user_id}"),
        InlineKeyboardButton("🖕 Fuck", callback_data=f"fuck_{user_id}"),
        InlineKeyboardButton("🔓 Unban", callback_data=f"unban_{user_id}")
    ]])

def format_admin_message(user_name, user_id, username, message_text, last_reply=None):
    reply_line = f"\n⚡ {last_reply}" if last_reply else ""
    return (
        f"📩 <b>Incoming from {user_name}!</b>\n"
        f"👤 <b>User ID:</b> <code>{user_id}</code>\n"
        f"🏷 <b>Username:</b> @{username}\n\n"
        f"⏩ {message_text}\n"
        f"{reply_line}"
    )

async def handle_user_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    user_id = user.id

    if user_id in banned_users: return

    now = time.time()
    if user_id in muted_users and now < muted_users[user_id]:
        await update.message.reply_text("🤐 Zip it! You're still muted!")
        return

    if user_id not in user_spam_tracker: user_spam_tracker[user_id] = []
    user_spam_tracker[user_id] = [t for t in user_spam_tracker[user_id] if now - t < SPAM_WINDOW]
    user_spam_tracker[user_id].append(now)
    if len(user_spam_tracker[user_id]) > SPAM_THRESHOLD:
        muted_users[user_id] = now + MUTE_DURATION
        await update.message.reply_text("🚫 TOO FAST! Muted for 5 mins! 💥")
        return

    if user_id in last_replies:
        del last_replies[user_id]

    text_content = update.message.text or update.message.caption or "Attached File"
    header = format_admin_message(user.first_name, user_id, user.username or "None", text_content, None)
    
    try:
        if update.message.text:
            sent_msg = await context.bot.send_message(
                chat_id=config.ADMIN_GROUP_ID,
                text=header,
                reply_markup=get_admin_keyboard(user_id),
                parse_mode='HTML'
            )
        else:
            sent_msg = await context.bot.copy_message(
                chat_id=config.ADMIN_GROUP_ID,
                from_chat_id=update.effective_chat.id,
                message_id=update.message.message_id,
                caption=header,
                reply_markup=get_admin_keyboard(user_id),
                parse_mode='HTML'
            )

        message_map[sent_msg.message_id] = user_id
        user_to_admin_msg[user_id] = {
            'msg_id': sent_msg.message_id,
            'name': user.first_name,
            'username': user.username or "None",
            'text': text_content,
            'is_media': bool(not update.message.text)
        }

        conf_msg = await update.message.reply_text("🚀 **Sent!** The bosses are lookin' at it now! ♦️", parse_mode='Markdown')
        async def delete_msg(chat_id, msg_id):
            await asyncio.sleep(5)
            try: await context.bot.delete_message(chat_id, msg_id)
            except: pass
        asyncio.create_task(delete_msg(update.effective_chat.id, conf_msg.message_id))

    except Exception as e:
        logging.error(f"Forward error: {e}")

async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    data = query.data
    admin_id = update.effective_user.id
    await query.answer()

    user_id = int(data.split("_")[1])

    if data.startswith("fuck_"):
        banned_users.add(user_id)
        insults = ["Fuck you! 👉👌", "Motherfu*ker 🫵", "You son of a bitch 🦴","Beat it, ya lousy excuse for a human! 🖕💥", "Harley doesn't like being bored! Get lost! 🔨", "You're trash, puddin'! BANNED! 🃏"]
        try: await context.bot.send_message(user_id, f"♦️ HARLEY SAYS:\n{random.choice(insults)}")
        except: pass
        
        info = user_to_admin_msg.get(user_id)
        if info:
            new_text = format_admin_message(info['name'], user_id, info['username'], info['text'], last_replies.get(user_id))
            new_text += "\n\n🚫 <b>STATUS: BANNED</b>"
            try:
                if info['is_media']:
                    await query.edit_message_caption(caption=new_text, reply_markup=get_admin_keyboard(user_id), parse_mode='HTML')
                else:
                    await query.edit_message_text(text=new_text, reply_markup=get_admin_keyboard(user_id), parse_mode='HTML')
            except: pass

    elif data.startswith("unban_"):
        banned_users.discard(user_id)
        info = user_to_admin_msg.get(user_id)
        if info:
            new_text = format_admin_message(info['name'], user_id, info['username'], info['text'], last_replies.get(user_id))
            try:
                if info['is_media']:
                    await query.edit_message_caption(caption=new_text, reply_markup=get_admin_keyboard(user_id), parse_mode='HTML')
                else:
                    await query.edit_message_text(text=new_text, reply_markup=get_admin_keyboard(user_id), parse_mode='HTML')
            except: pass

    elif data.startswith("reply_"):
        reply_status = await context.bot.send_message(
            chat_id=config.ADMIN_GROUP_ID,
            text=f"🃏 Reply Mode Active!\nTarget: <code>{user_id}</code>\nNext message you send here goes to them!",
            parse_mode='HTML'
        )
        admin_reply_mode[admin_id] = {'target_id': user_id, 'status_msg_id': reply_status.message_id}

async def handle_admin_messages(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_chat.id != config.ADMIN_GROUP_ID: return
    
    admin_id = update.effective_user.id
    mode_data = admin_reply_mode.get(admin_id)

    if mode_data:
        target_user_id = mode_data['target_id']
        status_msg_id = mode_data['status_msg_id']
        
        try:
            await context.bot.copy_message(
                chat_id=target_user_id,
                from_chat_id=config.ADMIN_GROUP_ID,
                message_id=update.message.message_id
            )
            
            reply_text = update.message.text or update.message.caption or "Attached File"
            last_replies[target_user_id] = reply_text
            
            info = user_to_admin_msg.get(target_user_id)
            if info:
                new_text = format_admin_message(
                    info['name'], target_user_id, info['username'], info['text'], 
                    last_reply=reply_text
                )
                if target_user_id in banned_users:
                    new_text += "\n\n🚫 <b>STATUS: BANNED</b>"
                    
                try:
                    if info['is_media']:
                        await context.bot.edit_message_caption(
                            chat_id=config.ADMIN_GROUP_ID,
                            message_id=info['msg_id'],
                            caption=new_text,
                            reply_markup=get_admin_keyboard(target_user_id),
                            parse_mode='HTML'
                        )
                    else:
                        await context.bot.edit_message_text(
                            chat_id=config.ADMIN_GROUP_ID,
                            message_id=info['msg_id'],
                            text=new_text,
                            reply_markup=get_admin_keyboard(target_user_id),
                            parse_mode='HTML'
                        )
                except: pass

            try: 
                await update.message.delete()
                await context.bot.delete_message(config.ADMIN_GROUP_ID, status_msg_id)
            except: pass
            
        except Exception as e:
            await update.message.reply_text(f"❌ Failed: {e}")
        
        del admin_reply_mode[admin_id]

async def toggle_bang_mode(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Allows administrators of a chat to toggle Bang Mode via /bangon and /bangoff."""
    chat = update.effective_chat
    user_id = update.effective_user.id
    
    # Check if chat is private
    if chat.type == "private":
        await update.message.reply_text("🃏 Puddin', this command is for groups or channels!")
        return

    # Check if the user is an admin in the current chat
    member = await chat.get_member(user_id)
    if member.status not in [ChatMember.ADMINISTRATOR, ChatMember.OWNER]:
        if chat.id != config.ADMIN_GROUP_ID:
            return

    command = update.message.text.split('@')[0][1:].lower()
    
    if command == "bangon":
        bang_modes[chat.id] = True
        await update.message.reply_text(f"🚨 Bang Mode: ON in this chat!")
    elif command == "bangoff":
        bang_modes[chat.id] = False
        await update.message.reply_text(f"🎈 Bang Mode: OFF in this chat.")

async def on_user_join_or_leave(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Kicks newcomers if Bang Mode is on for that specific chat."""
    chat = update.effective_chat
    
    # 1. Delete Service Message
    try: await update.message.delete()
    except: pass

    # 2. Check Bang Mode for this specific chat
    if not bang_modes.get(chat.id, False): 
        return
    
    result = update.chat_member
    if result:
        if result.new_chat_member.status == ChatMember.MEMBER:
            user = result.new_chat_member.user
            if result.new_chat_member.status in [ChatMember.ADMINISTRATOR, ChatMember.OWNER]:
                return
            
            try:
                await chat.ban_member(user.id)
                await chat.unban_member(user.id)
                await context.bot.send_message(
                    chat_id=config.ADMIN_GROUP_ID, 
                    text=f"🔨 BANG! Kicked from <i>{chat.title}</i>: {user.first_name} (<code>{user.id}</code>)", 
                    parse_mode='HTML'
                )
            except Exception as e:
                logging.error(f"Bang Kick Error in {chat.id}: {e}")

async def post_init(application):
    await application.bot.delete_webhook(drop_pending_updates=True)

if __name__ == '__main__':
    application = ApplicationBuilder().token(config.BOT_TOKEN).post_init(post_init).build()
    
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("help", help_command))
    # Register both new commands
    application.add_handler(CommandHandler(["bangon", "bangoff"], toggle_bang_mode))
    
    application.add_handler(ChatMemberHandler(on_user_join_or_leave, ChatMemberHandler.CHAT_MEMBER))
    application.add_handler(MessageHandler(filters.StatusUpdate.ALL, on_user_join_or_leave))
    
    application.add_handler(CallbackQueryHandler(button_callback))
    application.add_handler(MessageHandler(filters.ChatType.PRIVATE & (~filters.COMMAND), handle_user_message))
    application.add_handler(MessageHandler(filters.Chat(config.ADMIN_GROUP_ID) & (~filters.COMMAND), handle_admin_messages))
    
    application.run_polling(allowed_updates=Update.ALL_TYPES)
