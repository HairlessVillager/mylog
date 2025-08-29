from dotenv import load_dotenv


def unify_logging():
    import logging  # noqa: F401

    all_logger_names = [
        *logging.root.manager.loggerDict.keys(),
    ]
    has_handler_logger_names = [
        "uvicorn.access",
        "uvicorn",
        "sqlalchemy.engine.Engine",
    ]

    for logger_name in all_logger_names + has_handler_logger_names:
        logger = logging.getLogger(logger_name)
        logger.handlers.clear()
        logger.propagate = True

    def patched_addHandler(*args, **kwargs):
        return None

    for logger_name in has_handler_logger_names:
        logger = logging.getLogger(logger_name)
        logger.addHandler = patched_addHandler


__all__ = ["load_dotenv", "unify_logging"]
