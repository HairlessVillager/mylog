from __future__ import annotations

from advanced_alchemy.extensions.litestar import (
    SQLAlchemyPlugin,
)
from litestar import Litestar
from litestar.logging.config import LoggingConfig
from litestar.openapi.config import OpenAPIConfig
from litestar.openapi.plugins import ScalarRenderPlugin
from litestar.plugins.structlog import StructlogPlugin

from .config import sqlalchemy_config
from .controllers import LogController, TokenController
from .fixture import seed_database


def unify_logging():
    import logging  # noqa: F401

    all_loggers = [
        *(logging.getLogger(name) for name in logging.root.manager.loggerDict),
        logging.getLogger("sqlalchemy.engine.Engine"),
    ]
    for logger in all_loggers:
        print(logger.name, len(logger.handlers), logger.propagate)
        logger.handlers.clear()
        logger.propagate = True


app = Litestar(
    [LogController, TokenController],
    on_startup=[seed_database, unify_logging],
    plugins=[SQLAlchemyPlugin(config=sqlalchemy_config), StructlogPlugin()],
    logging_config=LoggingConfig(configure_root_logger=False),
    openapi_config=OpenAPIConfig(
        title="OpenAPI",
        version="latest",
        # components=[oauth2_project_auth.openapi_components],
        # security=[oauth2_project_auth.security_requirement],
        use_handler_docstrings=True,
        render_plugins=[ScalarRenderPlugin(version="latest")],
    ),
)
