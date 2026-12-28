"""Pytest hooks: run async tests even when pytest-asyncio is not installed."""

import asyncio
import inspect


def pytest_configure(config):
    config.addinivalue_line("markers", "asyncio: run test in an event loop")
    config._free_llm_async_hook = not config.pluginmanager.hasplugin("asyncio")


def pytest_pyfunc_call(pyfuncitem):
    if not getattr(pyfuncitem.config, "_free_llm_async_hook", False):
        return None
    testfunction = pyfuncitem.obj
    if inspect.iscoroutinefunction(testfunction):
        kwargs = {
            name: pyfuncitem.funcargs[name]
            for name in pyfuncitem._fixtureinfo.argnames
        }
        asyncio.run(testfunction(**kwargs))
        return True
    return None
