## Development

1. Run `uv sync` and activate virtual environment.
2. Start a Postgres container, with `-e POSTGRES_PASSWORD=123456 -p 5432:5432`.
3. Run `litestar run --debug`.
