from tortoise import BaseDBAsyncClient

RUN_IN_TRANSACTION = True


async def upgrade(db: BaseDBAsyncClient) -> str:
    return """
        CREATE TABLE IF NOT EXISTS "users" (
    "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
    "telegram_id" BIGINT NOT NULL UNIQUE,
    "created_at" TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS "command_audit_log" (
    "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
    "command" TEXT NOT NULL,
    "approved" INT NOT NULL,
    "output" TEXT,
    "executed_at" TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "user_id" INT NOT NULL REFERENCES "users" ("id") ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS "conversations" (
    "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
    "created_at" TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "user_id" INT NOT NULL REFERENCES "users" ("id") ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS "messages" (
    "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
    "role" VARCHAR(20) NOT NULL,
    "content" TEXT NOT NULL,
    "metadata" JSON,
    "created_at" TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "conversation_id" INT NOT NULL REFERENCES "conversations" ("id") ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS "routines" (
    "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
    "name" VARCHAR(255) NOT NULL,
    "prompt" TEXT NOT NULL,
    "schedule_type" VARCHAR(20) NOT NULL,
    "schedule_value" VARCHAR(255) NOT NULL,
    "reference_event" VARCHAR(255),
    "enabled" INT NOT NULL DEFAULT 1,
    "last_run_at" TIMESTAMP,
    "created_at" TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "user_id" INT NOT NULL REFERENCES "users" ("id") ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS "aerich" (
    "id" INTEGER PRIMARY KEY AUTOINCREMENT NOT NULL,
    "version" VARCHAR(255) NOT NULL,
    "app" VARCHAR(100) NOT NULL,
    "content" JSON NOT NULL
);"""


async def downgrade(db: BaseDBAsyncClient) -> str:
    return """
        """


MODELS_STATE = (
    "eJztm11v4jgUhv8K4qoj7Y5aWkp374DSGXYKrCizO5rVKjKJCVETm3GcfmiW/7628+UkTo"
    "YwgJIqV6XH5yT2E5Pz+th8bzvYgLb7fogdByCj7xkWvcdm+/fW9zYCDmQf8lx+abXBZhM7"
    "cAMFS1vE6L6zBri3ZgfuS5cSoFPmsAK2C5nJgK5OrA21MGJW5Nk2N2KdOVrIjE0esr55UK"
    "PYhHQNCWv4519mtpABX6Ab/rt51FYWtI1E9y2D31vYNfq6EbYxonfCkd9tqenY9hwUO29e"
    "6RqjyNtClFtNiCABFPLLU+Lx7vPeBUMOR+T3NHbxuyjFGHAFPJtKw92RgY4R58d644oBmv"
    "wuv3YurnpXN5fXVzfMRfQksvS2/vDisfuBgsB00d6KdkCB7yEwxtyCR5iFt4AvOfSkkBRC"
    "1vE0whBYEcPQEEOMJ85hKBYgWoy+LHinHdf9ZnPD9K/+fPixPz+b9L+8Ey2vQcv9bPohdM"
    "dsivtfgunwfjYQlGOq7CtD8BNUYB1gbEOA1GTlsBTaJYurHdvBbHafYDsYp+F9ngxG87ML"
    "AZo5WRTK8zYmij268WiZaRpH7DVLg+9xNUAeZZKyYegeG78GFFxvGRlqOVDNNhWaAmwEse"
    "/DD9WcuG0CgTFD9mvwtIv4jyejh0V/8mfiIdz2FyPe0kk8gNB6dv0u+Qyii7T+Hi8+tvi/"
    "ra+z6UgQxC41ibhj7Lf42uZ9Ah7FGsLPGjCkBBNaQzCJR+u5kGilUqIU8eO8WJHnd4DUyP"
    "XE6lGZGTmRLMA7TKBlok/wVXAcsx4BpEMFt0BQfQ4uUz1+23AOhNZ4chHwHGkseWqw4bFB"
    "Qf8lPew/DPu3o7aAuAT64zMghpagyVtwB6cskW+2yek4aQtAwBTj56PgfY6UKnqCxAXBsB"
    "VKVmr/gYyNPd1GwtZOwrL3+H5pLBnZZLEmizVZrMlimSwmpRbouiwbuYp1XRB592kO7Sjn"
    "qGFO/KvUi+f2mLk8JKJI4xKs/AwuP5cmeVft9VSUvAm2YZbccA2IGl3oX5fKE5vzL5oNkU"
    "nXHNp5AaxwSd85T6XccLHfEU3JRTy7HYWoVGFECqkLxVOXRhxIAZ+yWax/PMymaqxyTFpK"
    "Wjpt/deyLXcXEVKpyhMfbzHeNMmUDuQXSONtFPsbVezySrqccldENgo+w/QASj5dFqkez1"
    "0VvWLKVKk+NccetZBS04ZNhZqW+E6Npq2dphV/S2ja0L8uaiylabvdXURtt5uvanlbUiFs"
    "CHY2pVRtHFEXjKcWta6+hoZnQ59MifmZCawL4WMvviIwT8D29kMaRdaU6TG+/ASuIIFMxW"
    "jwSbm2LSgPZENrsvt/Aq4Q8dGVPZQiRZ3wTEqU8it8JsUGLtWIh/ZYx6ZCD7CQrVTVoErr"
    "1nDYxQvXpiLxNisSzR5is4dYhT3EY1YaBFhFmSEEnl9j4ANqCgy1KzBQNvNMAhzli21gmb"
    "kMU4GHeb+diOZvnc7lZa9zfnl9073q9bo35xHWbFMR38H4A0ecyEhZcdcogjekCDLJbZfD"
    "HtGvWn7yuIfiJzXVe+C5xz7ytnd+GkpdtyGSpQqpSL8/DGk/oEYcjilp+pBY+lolaoKWQl"
    "kDYp9G19RI1/A3gnKXM7/gJ4U0FVT592dlIAbu9QR4cb5LXZ955QIUbTseq8o//5N/rKrc"
    "8Z9q7UQd7PxPCQl2+MSy/R88Rpzz"
)
