from arara.db.models import (
    CommandAuditLog,
    Conversation,
    Message,
    Routine,
    User,
)


# --- Users ---


async def create_user(telegram_id: int) -> User:
    return await User.create(telegram_id=telegram_id)


async def get_user_by_id(user_id: int) -> User | None:
    return await User.get_or_none(id=user_id)


async def get_user_by_telegram_id(telegram_id: int) -> User | None:
    return await User.get_or_none(telegram_id=telegram_id)


async def get_or_create_user(telegram_id: int) -> User:
    user, _ = await User.get_or_create(telegram_id=telegram_id)
    return user


# --- Conversations ---


async def create_conversation(user_id: int) -> Conversation:
    return await Conversation.create(user_id=user_id)


async def get_conversation_by_id(conversation_id: int) -> Conversation | None:
    return await Conversation.get_or_none(id=conversation_id)


async def list_conversations_by_user(user_id: int) -> list[Conversation]:
    return await Conversation.filter(user_id=user_id).order_by("-created_at").all()


# --- Messages ---


async def create_message(
    conversation_id: int,
    role: str,
    content: str,
    metadata: dict | None = None,
) -> Message:
    return await Message.create(
        conversation_id=conversation_id,
        role=role,
        content=content,
        metadata=metadata,
    )


async def get_message_by_id(message_id: int) -> Message | None:
    return await Message.get_or_none(id=message_id)


async def count_messages_by_conversation(conversation_id: int) -> int:
    return await Message.filter(conversation_id=conversation_id).count()


async def list_messages_by_conversation(
    conversation_id: int, limit: int = 100
) -> list[Message]:
    count = await Message.filter(conversation_id=conversation_id).count()
    offset = max(0, count - limit)
    return (
        await Message.filter(conversation_id=conversation_id)
        .order_by("created_at")
        .offset(offset)
        .limit(limit)
        .all()
    )


# --- Routines ---


async def create_routine(
    user_id: int,
    name: str,
    prompt: str,
    schedule_type: str,
    schedule_value: str,
    reference_event: str | None = None,
) -> Routine:
    return await Routine.create(
        user_id=user_id,
        name=name,
        prompt=prompt,
        schedule_type=schedule_type,
        schedule_value=schedule_value,
        reference_event=reference_event,
    )


async def get_routine_by_id(routine_id: int) -> Routine | None:
    return await Routine.get_or_none(id=routine_id)


async def list_routines_by_user(user_id: int) -> list[Routine]:
    return await Routine.filter(user_id=user_id).order_by("-created_at").all()


# --- CommandAuditLog ---


async def create_audit_log(
    user_id: int,
    command: str,
    approved: bool,
    output: str | None = None,
) -> CommandAuditLog:
    return await CommandAuditLog.create(
        user_id=user_id,
        command=command,
        approved=approved,
        output=output,
    )


async def list_audit_logs_by_user(user_id: int) -> list[CommandAuditLog]:
    return (
        await CommandAuditLog.filter(user_id=user_id)
        .order_by("-executed_at")
        .all()
    )
