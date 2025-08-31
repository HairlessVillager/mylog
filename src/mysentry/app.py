from __future__ import annotations

from advanced_alchemy.extensions.litestar import (
    SQLAlchemyPlugin,
)
from litestar import Litestar
from litestar.logging.config import LoggingConfig
from litestar.openapi.config import OpenAPIConfig
from litestar.openapi.plugins import ScalarRenderPlugin
from litestar.plugins.structlog import StructlogConfig, StructlogPlugin

from .config import sqlalchemy_config, struct_logging_config
from .controllers import LoggingController, LogQueryController, TokenController
from .utils import seed_database, seed_redis_bf, unify_logging

unify_logging()


app = Litestar(
    [LoggingController, LogQueryController, TokenController],
    on_startup=[seed_database, seed_redis_bf],
    plugins=[
        SQLAlchemyPlugin(config=sqlalchemy_config),
        StructlogPlugin(StructlogConfig(struct_logging_config)),
    ],
    logging_config=LoggingConfig(configure_root_logger=False),
    openapi_config=OpenAPIConfig(
        title="OpenAPI",
        version="latest",
        use_handler_docstrings=True,
        render_plugins=[ScalarRenderPlugin(version="latest")],
    ),
)
