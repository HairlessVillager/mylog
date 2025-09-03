# noqa: INP001
import hashlib
import json
import random
from datetime import UTC, datetime, timedelta

from advanced_alchemy.types.password_hash.pwdlib import PwdlibHasher
from pwdlib.hashers.argon2 import Argon2Hasher as PwdlibArgon2Hasher

password_backend = PwdlibHasher(hasher=PwdlibArgon2Hasher())


def token_short_hash(plain_token: bytes) -> bytes:
    return hashlib.sha256(plain_token).digest()[:8]


def generate_random_bytes(length: int = 32) -> bytes:
    return bytes([random.randint(0, 255) for _ in range(length)])  # noqa: S311


project_data = [{"id": i + 1, "name": f"project-test-{i + 1}"} for i in range(100)]
with open("project.json", "w") as f:
    json.dump(project_data, f)
token_data = []
raw_token_data = []
for project_id_ in range(100):
    project_id = project_id_ + 1
    print(project_id)
    for idx in range(100):
        raw_token = generate_random_bytes(32)
        hashed_token = password_backend.hash(raw_token)
        short_hash = token_short_hash(raw_token)
        name = f"test-token-p{project_id:3}i{idx:3}"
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
with open("token.json", "w") as f:
    json.dump(token_data, f)
with open("raw_token.json", "w") as f:
    json.dump(raw_token_data, f)
