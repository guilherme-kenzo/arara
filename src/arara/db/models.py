from tortoise import fields
from tortoise.models import Model


class User(Model):
    id = fields.IntField(primary_key=True)
    telegram_id = fields.BigIntField(unique=True)
    created_at = fields.DatetimeField(auto_now_add=True)

    class Meta:
        table = "users"


class Conversation(Model):
    id = fields.IntField(primary_key=True)
    user = fields.ForeignKeyField("models.User", related_name="conversations")
    created_at = fields.DatetimeField(auto_now_add=True)

    class Meta:
        table = "conversations"


class Message(Model):
    id = fields.IntField(primary_key=True)
    conversation = fields.ForeignKeyField(
        "models.Conversation", related_name="messages"
    )
    role = fields.CharField(max_length=20)
    content = fields.TextField()
    metadata = fields.JSONField(null=True)
    created_at = fields.DatetimeField(auto_now_add=True)

    class Meta:
        table = "messages"


class Routine(Model):
    id = fields.IntField(primary_key=True)
    user = fields.ForeignKeyField("models.User", related_name="routines")
    name = fields.CharField(max_length=255)
    prompt = fields.TextField()
    schedule_type = fields.CharField(max_length=20)
    schedule_value = fields.CharField(max_length=255)
    reference_event = fields.CharField(max_length=255, null=True)
    enabled = fields.BooleanField(default=True)
    last_run_at = fields.DatetimeField(null=True)
    created_at = fields.DatetimeField(auto_now_add=True)

    class Meta:
        table = "routines"


class CommandAuditLog(Model):
    id = fields.IntField(primary_key=True)
    user = fields.ForeignKeyField("models.User", related_name="audit_logs")
    command = fields.TextField()
    approved = fields.BooleanField()
    output = fields.TextField(null=True)
    executed_at = fields.DatetimeField(auto_now_add=True)

    class Meta:
        table = "command_audit_log"
