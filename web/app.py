"""Compatibility shim for ``web.app``; use ``free_llm_api.web.app`` instead."""

from free_llm_api.web.app import (  # noqa: F401
    app,
    create_app,
    get_api,
    initialize_api,
    main,
)

if __name__ == "__main__":
    main()
