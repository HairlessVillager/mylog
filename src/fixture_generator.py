import json
import random
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from uuid_utils import uuid7

from src.mysentry.config import password_backend
from src.mysentry.utils import token_short_hash

fixtures_path = Path(__file__).parent.parent / "fixtures"

# region log_record

PROJECT_IDS = list(range(100))

LOG_LEVELS = ["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]

USER_IDS = [f"user_{i:03d}" for i in range(1, 51)]

API_ENDPOINTS = [
    "/api/v1/users",
    "/api/v1/products",
    "/api/v1/orders",
    "/api/v1/auth/login",
    "/api/v1/auth/register",
    "/api/v1/payments",
    "/api/v1/settings",
    "/api/v1/reports",
]

ERROR_MESSAGES = [
    "Database connection failed",
    "Timeout while processing request",
    "Invalid input parameters",
    "Resource not found",
    "Permission denied",
    "Authentication failed",
    "External service unavailable",
    "Memory allocation error",
]

SUCCESS_MESSAGES = [
    "Request processed successfully",
    "User created successfully",
    "Data retrieved successfully",
    "Operation completed",
    "File uploaded successfully",
]


def generate_log_record() -> dict[str, Any]:
    timestamp = datetime.now(UTC) - timedelta(
        days=random.randint(0, 30),  # noqa: S311
        hours=random.randint(0, 23),  # noqa: S311
        minutes=random.randint(0, 59),  # noqa: S311
        seconds=random.randint(0, 59),  # noqa: S311
    )

    project_id = random.choice(PROJECT_IDS)  # noqa: S311

    log_level = random.choice(LOG_LEVELS)  # noqa: S311

    if log_level in ["ERROR", "CRITICAL"]:
        message = random.choice(ERROR_MESSAGES)  # noqa: S311
        content = {
            "level": log_level,
            "message": message,
            "timestamp": timestamp.isoformat(),
            "user_id": random.choice(USER_IDS) if random.random() > 0.3 else None,  # noqa: PLR2004,  S311
            "endpoint": random.choice(API_ENDPOINTS) if random.random() > 0.4 else None,  # noqa:  PLR2004, S311
            "error_code": f"ERR_{random.randint(1000, 9999)}",  # noqa: S311
            "stack_trace": generate_stack_trace() if random.random() > 0.7 else None,  # noqa: PLR2004, S311
            "request_id": str(uuid.uuid4()),
            "duration_ms": random.randint(100, 5000),  # noqa: S311
        }
    else:
        message = random.choice(SUCCESS_MESSAGES) if log_level == "INFO" else "Debug information"  # noqa: S311
        content = {
            "level": log_level,
            "message": message,
            "timestamp": timestamp.isoformat(),
            "user_id": random.choice(USER_IDS) if random.random() > 0.5 else None,  # noqa: PLR2004, S311
            "endpoint": random.choice(API_ENDPOINTS) if random.random() > 0.6 else None,  # noqa: PLR2004, S311
            "request_id": str(uuid.uuid4()),
            "duration_ms": random.randint(10, 1000),  # noqa: S311
        }

        if log_level == "DEBUG":
            content["details"] = {
                "variables": {f"var_{i}": random.randint(1, 100) for i in range(3)},  # noqa: S311
                "processing_stage": random.choice(  # noqa: S311
                    ["initialization", "processing", "finalization"]
                ),
            }

    if random.random() > 0.7:  # noqa: PLR2004, S311
        content["metadata"] = {
            "host": f"server-{random.randint(1, 20)}",  # noqa: S311
            "environment": random.choice(["production", "staging", "development"]),  # noqa: S311
            "version": f"v{random.randint(1, 3)}.{random.randint(0, 9)}.{random.randint(0, 9)}",  # noqa: S311
        }

    return {
        "id": uuid7().hex,
        "timestamp": timestamp.isoformat(),
        "content": json.dumps(content),
        "project_id": project_id,
    }


def generate_stack_trace() -> str:
    modules = ["database", "auth", "payment", "user", "product", "order"]
    files = [f"{module}/service.py" for module in modules] + ["app/main.py", "utils/helpers.py"]

    stack_trace = []
    for i in range(random.randint(3, 8)):  # noqa: S311
        file = random.choice(files)  # noqa: S311
        line = random.randint(1, 200)  # noqa: S311
        func = random.choice(  # noqa: S311
            ["process_request", "handle_data", "validate_input", "execute_query"]
        )
        stack_trace.append(f'  File "{file}", line {line}, in {func}')

        if i == 0:
            error_type = random.choice(  # noqa: S311
                ["ConnectionError", "ValueError", "TypeError", "TimeoutError"]
            )
            stack_trace.append(f"{error_type}: {random.choice(ERROR_MESSAGES)}")  # noqa: S311

    return "\n".join(stack_trace)


def generate_log_data(num_records: int = 1000) -> list[dict[str, Any]]:
    return [generate_log_record() for _ in range(num_records)]


log_record_data = generate_log_data(1000_000)

with (fixtures_path / "log_record.json").open("w") as f:
    json.dump(log_record_data, f)


# region project

project_data = [{"id": i + 1, "name": f"project-test-{i + 1}"} for i in range(100)]
with (fixtures_path / "project.json").open("w") as f:
    json.dump(project_data, f)

# region token


def generate_random_bytes(length: int = 32) -> bytes:
    return bytes([random.randint(0, 255) for _ in range(length)])  # noqa: S311


token_data = []
raw_token_data = []
for project_id_ in range(100):
    project_id = project_id_ + 1
    for idx in range(10):
        raw_token = generate_random_bytes(32)
        hashed_token = password_backend.hash(raw_token)
        short_hash = token_short_hash(raw_token)
        name = f"test-token-p{project_id:03d}i{idx:03d}"
        now = datetime.now(UTC)
        created_at = now
        expires_at = now + timedelta(days=30)
        token_data.append(
            {
                "hashed_token": hashed_token,
                "short_hash": short_hash.hex(),
                "name": name,
                "created_at": created_at.isoformat(),
                "expires_at": expires_at.isoformat(),
                "project_id": project_id,
            }
        )
        raw_token_data.append(
            {
                "name": name,
                "raw_token": raw_token.hex(),
                "project_id": project_id,
            }
        )
with (fixtures_path / "token.json").open("w") as f:
    json.dump(token_data, f)
with (fixtures_path / "raw_token.json").open("w") as f:
    json.dump(raw_token_data, f)
