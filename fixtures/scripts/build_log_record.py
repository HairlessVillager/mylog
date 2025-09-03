# noqa: INP001
import hashlib
import json
import random
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from advanced_alchemy.types.password_hash.pwdlib import PwdlibHasher
from pwdlib.hashers.argon2 import Argon2Hasher as PwdlibArgon2Hasher
from uuid_utils import uuid7

password_backend = PwdlibHasher(hasher=PwdlibArgon2Hasher())


# 模拟项目ID列表
PROJECT_IDS = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]

# 日志级别
LOG_LEVELS = ["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]

# 模拟用户ID列表
USER_IDS = [f"user_{i:03d}" for i in range(1, 51)]

# 模拟API端点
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

# 模拟错误消息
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

# 模拟成功消息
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

    # 随机选择项目ID
    project_id = random.choice(PROJECT_IDS)  # noqa: S311

    # 随机选择日志级别
    log_level = random.choice(LOG_LEVELS)  # noqa: S311

    # 根据日志级别生成不同的内容
    if log_level in ["ERROR", "CRITICAL"]:
        message = random.choice(ERROR_MESSAGES)  # noqa: S311
        # 添加错误详情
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

        # 为DEBUG日志添加更多细节
        if log_level == "DEBUG":
            content["details"] = {
                "variables": {f"var_{i}": random.randint(1, 100) for i in range(3)},  # noqa: S311
                "processing_stage": random.choice(  # noqa: S311
                    ["initialization", "processing", "finalization"]
                ),
            }

    # 随机添加一些额外字段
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

        if i == 0:  # 最后一行是错误位置
            error_type = random.choice(  # noqa: S311
                ["ConnectionError", "ValueError", "TypeError", "TimeoutError"]
            )
            stack_trace.append(f"{error_type}: {random.choice(ERROR_MESSAGES)}")  # noqa: S311

    return "\n".join(stack_trace)


def generate_log_data(num_records: int = 1000) -> list[dict[str, Any]]:
    data = []
    for i in range(num_records):
        if i % 10000 == 0:
            print(i)
        data.append(generate_log_record())  # noqa: PERF401

    # 按时间戳排序
    data.sort(key=lambda x: x["timestamp"])

    return data


log_record_data = generate_log_data(1000_000)

with open("log_record.json", "w") as f:
    json.dump(log_record_data, f)
