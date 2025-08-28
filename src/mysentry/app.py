from __future__ import annotations

from advanced_alchemy.extensions.litestar import (
    SQLAlchemyPlugin,
)
from litestar import Litestar
from litestar.logging.config import LoggingConfig
from litestar.openapi.config import OpenAPIConfig
from litestar.openapi.plugins import ScalarRenderPlugin

from .config import sqlalchemy_config
from .controllers import LogController, TokenController
from .fixture import seed_database

app = Litestar(
    [LogController, TokenController],
    on_startup=[seed_database],
    plugins=[SQLAlchemyPlugin(config=sqlalchemy_config)],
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
